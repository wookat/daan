"""应用装配层：中间件、路由挂载、静态资源与后台预热线程（业务路由见各域模块）。"""
import hashlib
import json
import logging
import mimetypes
import os
import threading
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect

from app.api import admin as admin_api
from app.api import ai as ai_api
from app.api import auth
from app import db
from app.db import analytics as db_analytics
from app.api import exam as exam_api
from app.services import insights
from app.services import interview
from app.db import migrate
from app.services import mock_event
from app.services import monitor
from app.services import pk
from app.api import push as push_api
from app.api import qbank as qbank_api
from app.services import report
from app import seo
from app.api import shenlun as shenlun_api
from app.services import social
from app.api import study as study_api
from app.services import team
from app.api import zalize_sso
from app.api.deps import ACCESS_CODE, rl
from app.services.storm_guard import ErrorStormGuard

_DOCS_OFF = os.environ.get("DISABLE_API_DOCS") == "1"
app = FastAPI(
    title="答岸",
    docs_url=None if _DOCS_OFF else "/docs",
    redoc_url=None if _DOCS_OFF else "/redoc",
    openapi_url=None if _DOCS_OFF else "/openapi.json",
)
# Android App（Capacitor WebView，origin 为 https://localhost）跨域访问 API
# CORSMiddleware 在所有 @app.middleware("http") 之后注册，确保位于最外层（OPTIONS 预检与 403/429 响应均带 CORS 头）
APP_ORIGINS = os.environ.get(
    "APP_CORS_ORIGINS", "https://localhost,capacitor://localhost,http://localhost"
).split(",")


@app.exception_handler(RequestValidationError)
async def _validation_handler(request: Request, exc: RequestValidationError):
    """公开 HTML 页族的畸形参数（如 ?page=abc、/tiku/q/abc/）返回品牌 404，
    而非 FastAPI 原始 JSON 422；/api 契约保持默认 JSON 422 不变。"""
    if request.url.path.startswith(("/tiku", "/s/", "/p/")):
        return seo._not_found("页面不存在")
    return await request_validation_exception_handler(request, exc)


@app.exception_handler(OverflowError)
@app.exception_handler(ValueError)
@app.exception_handler(TypeError)
async def _bad_param_handler(request: Request, exc: Exception):
    """/api 端点内残余裸 int()/float() 遇畸形参数统一 JSON 400（与 deps.as_int 同文案），
    非 /api 路径保留原 500 语义供监控上报。

    OverflowError 来自 pydantic 放行的任意精度 int 绑定 SQLite INTEGER（>2^63−1 的
    year/id）：/api 同 400；公开 HTML 页族按「不存在」回品牌 404。"""
    path = request.url.path
    if path.startswith("/api/"):
        if isinstance(exc, TypeError):
            logging.getLogger("kg.api").warning("bad_param TypeError on %s %s: %s", request.method, path, exc)
        return JSONResponse({"detail": "参数格式错误"}, status_code=400)
    if isinstance(exc, OverflowError) and path.startswith(("/tiku", "/s/", "/p/")):
        return seo._not_found("页面不存在")
    raise exc


_ETAG_TYPES = ("text/html", "xml", "text/plain")


@app.middleware("http")
async def etag_conditional(request, call_next):
    """公开小文本响应（SSR/sitemap/robots）补内容指纹 ETag，命中 If-None-Match 回 304。

    仅缓冲 GET 200 的 html/xml/plain 小文本；/api JSON 不参与，
    静态文件由 StaticFiles 自带 ETag/304。md5 仅作缓存验证器非安全用途。
    """
    response = await call_next(request)
    ct = response.headers.get("content-type") or ""
    if (
        request.method != "GET"
        or response.status_code != 200
        or request.url.path.startswith("/api/")
        or not any(t in ct for t in _ETAG_TYPES)
        or "etag" in response.headers
        or not hasattr(response, "body_iterator")
    ):
        return response
    chunks = []
    async for chunk in response.body_iterator:
        chunks.append(chunk)
    body = b"".join(chunks)
    # 强 ETag：Cloudflare 会剥离弱 ETag（W/ 前缀），强 ETag 经其压缩后至多被弱化，
    # 比较时剥 W/ 前缀做弱比较即可兼容
    etag = f'"{hashlib.md5(body).hexdigest()}"'
    inm = request.headers.get("if-none-match")
    headers = dict(response.headers)
    headers["etag"] = etag

    def _weak(v):
        v = v.strip()
        return v.removeprefix("W/")

    if inm == "*" or (inm and _weak(etag) in [_weak(v) for v in inm.split(",")]):
        headers.pop("content-length", None)
        return Response(status_code=304, headers=headers)
    return Response(content=body, status_code=200, headers=headers)


@app.middleware("http")
async def head_as_get(request, call_next):
    """HEAD 请求按 GET 路由处理，仅返回状态与响应头（RFC 9110 HEAD 语义）。

    FastAPI 的 @router.get() 只注册 GET，不自动附加 HEAD；爬虫/链接检查器/
    社交卡片抓取普遍以 HEAD 预检，404 会被判定为死链。
    """
    if request.method != "HEAD":
        return await call_next(request)
    request.scope["method"] = "GET"
    response = await call_next(request)
    if hasattr(response, "body_iterator"):
        async for _ in response.body_iterator:
            pass
    return Response(status_code=response.status_code, headers=dict(response.headers))


_storm_guard = ErrorStormGuard()


@app.middleware("http")
async def error_storm_middleware(request, call_next):
    """错误风暴防护：单 IP 短窗口内 /api 错误响应超阈值后临时 429，不落线程池/SQLite。

    IP 取边缘透传的 X-Kg-Ip（真实客户端 IP），回退 socket 对端；
    /api/health 豁免封禁（容器 healthcheck/watchdog 不受影响）。
    错误响应附带 X-Kg-Guard 头外显守卫窗口计数，由 origin 访问日志持久化，
    供事后逐请求审计守卫实际看到的计数轨迹（2xx/3xx 不加头）。
    """
    path = request.url.path
    if not path.startswith("/api/"):
        return await call_next(request)
    ip = request.headers.get("x-kg-ip") or (request.client.host if request.client else "")
    now = time.time()
    if path != "/api/health" and _storm_guard.blocked(ip, now):
        return JSONResponse(
            {"detail": "请求过于频繁，请稍后重试"},
            status_code=429,
            headers={"Retry-After": "60", "X-Kg-Guard": "blocked"},
        )
    response = await call_next(request)
    n = _storm_guard.record(ip, response.status_code, now)
    if response.status_code >= 400:
        response.headers["X-Kg-Guard"] = str(n)
    return response


@app.middleware("http")
async def report_5xx(request, call_next):
    """集中式错误监控（审计 P1-7）：后端 5xx 与未捕获异常转发中心收集器；探针触发的标 internal 不计入告警。"""
    try:
        response = await call_next(request)
    except Exception as exc:
        monitor.report("5xx", f"{type(exc).__name__}: {exc}",
                       url=str(request.url), status=500,
                       internal=auth.probe_request(request))
        raise
    if response.status_code >= 500:
        monitor.report("5xx",
                       f"HTTP {response.status_code} {request.method} {request.url.path}",
                       url=str(request.url), status=response.status_code,
                       internal=auth.probe_request(request))
    return response


@app.post("/api/monitor/report")
async def monitor_report(request: Request):
    """前端未捕获 JS 错误同源上报，由后端转发中心收集器（不向浏览器暴露中心 key）。"""
    rl(request, "monitor", 30, 60)
    raw = await request.body()
    if len(raw) > 16384:
        raise HTTPException(status_code=413, detail="payload_too_large")
    try:
        body = json.loads(raw or b"")
    except Exception:
        raise HTTPException(status_code=400, detail="bad_json")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="bad_json")
    monitor.report(
        "js",
        str(body.get("message") or "(no message)"),
        stack=str(body.get("stack")) if body.get("stack") else None,
        url=str(body.get("url")) if body.get("url") else None,
        ua=auth.client_ua(request),
        internal=auth.probe_request(request),
    )
    return {"ok": True}


@app.middleware("http")
async def log_slow_requests(request, call_next):
    """慢请求留痕：>3s 打点路径与耗时，用于定位生产间歇性长尾。"""
    if request.url.path != "/api/health":
        note_request()
    t0 = time.monotonic()
    response = await call_next(request)
    dt = time.monotonic() - t0
    if dt >= 3.0:
        q = ("?" + request.url.query) if request.url.query else ""
        print(f"[slow-req] {dt:.1f}s {request.method} {request.url.path}{q}", flush=True)
    return response


@app.middleware("http")
async def guard_account_uid(request, call_next):
    """账号态 uid（u<id>）可被枚举，统一要求携带本人 Bearer token 才可按该 uid 读写。

    匿名随机 uid 不受影响（其本身即凭据）。同时校验 query 与 JSON body 两处 uid，防止
    query 传入本人 uid 遮蔽 body 中他人 uid 的越权。OPTIONS 预检直接放行。
    表单体（multipart/urlencoded）不在此解析，Form(uid) 端点自行校验 owns_uid。
    """
    if request.method == "OPTIONS":
        return await call_next(request)
    q_uid = request.query_params.get("uid")
    body_uid = None
    body = b""
    ct = (request.headers.get("content-type") or "").lower()
    if (
        request.method in ("POST", "PATCH", "PUT", "DELETE")
        and not ct.startswith(("multipart/form-data", "application/x-www-form-urlencoded"))
    ):
        try:
            body = await request.body()
        except ClientDisconnect:
            return Response(status_code=499)
        try:
            parsed = json.loads(body or b"{}")
            body_uid = parsed.get("uid") if isinstance(parsed, dict) else None
        except (ValueError, TypeError):
            body_uid = None
        if body_uid is not None and not isinstance(body_uid, str):
            return JSONResponse({"detail": "uid 格式错误"}, status_code=400)
    auth_hdr = request.headers.get("authorization")
    for candidate in (q_uid, body_uid):
        if (
            candidate
            and auth.is_account_uid(candidate)
            and not await run_in_threadpool(auth.owns_uid, candidate, auth_hdr)
        ):
            return JSONResponse({"detail": "无权访问该账号数据，请重新登录"}, status_code=403)
    if (
        q_uid is not None
        and body_uid is not None
        and q_uid.strip()
        and body_uid.strip()
        and q_uid.strip() != body_uid.strip()
    ):
        return JSONResponse({"detail": "uid 参数不一致"}, status_code=400)
    if body:
        async def _receive():
            return {"type": "http.request", "body": body, "more_body": False}

        request = Request(request.scope, _receive)
    return await call_next(request)


# 最外层注册 CORSMiddleware（FastAPI user_middleware 按 LIFO 包装），保证 OPTIONS 预检
# 及 guard_account_uid / error_storm_middleware 的 403/429 早退响应都带合法 CORS 头
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in APP_ORIGINS if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Paper-Code"],
)


app.include_router(auth.router)
app.include_router(zalize_sso.router)
app.include_router(insights.router)
app.include_router(social.router)
app.include_router(interview.router)
app.include_router(pk.router)
app.include_router(mock_event.router)
app.include_router(mock_event.admin_router)
app.include_router(report.router)
app.include_router(team.router)
app.include_router(push_api.router)
app.include_router(seo.router)
app.include_router(seo.root_router)
app.include_router(ai_api.router)
app.include_router(qbank_api.router)
app.include_router(study_api.router)
app.include_router(exam_api.router)
app.include_router(shenlun_api.router)
app.include_router(admin_api.router)


def _build_rev() -> str:
    """部署脚本写入的代码版本戳（backend/BUILD_REV），用于校验线上容器实际运行的代码版本。"""
    try:
        p = os.path.join(os.path.dirname(__file__), "..", "BUILD_REV")
        with open(p, encoding="utf-8") as f:
            return f.read().strip() or "dev"
    except OSError:
        return "dev"


BUILD_REV = _build_rev()


@app.get("/api/health")
def api_health():
    """存活探针：走完整请求链路（事件循环→线程池→SQLite 读），供容器 healthcheck 判定假死。"""
    db.get_conn().execute("SELECT 1").fetchone()
    return {"ok": True, "rev": BUILD_REV}


@app.get("/api/access_info")
def api_access_info():
    """客户端进入 AI 功能前查询是否需要访问码（不泄露访问码本身）。"""
    return {"required": bool(ACCESS_CODE)}


def _android_release_info() -> dict:
    return {
        "version": os.environ.get("KG_ANDROID_VERSION", "1.2.0"),
        "version_code": int(os.environ.get("KG_ANDROID_VERSION_CODE", "10200") or 10200),
        "min_version_code": int(os.environ.get("KG_ANDROID_MIN_VERSION_CODE", "1") or 1),
        "download_url": os.environ.get(
            "KG_ANDROID_DOWNLOAD_URL",
            "https://daan-dl.zalize.com/daan-android-v1.2.0.apk",
        ),
        "fallback_url": "https://github.com/wookat/daan/releases/latest",
        "notes": os.environ.get(
            "KG_ANDROID_RELEASE_NOTES",
            "新增原生深浅色状态栏/导航栏同步、实体返回键优先关闭草稿本与弹窗、原生触感反馈、我的页手动检查更新与系统浏览器直链下载，并合入首页启动提速与全站高频解析修复。",
        ),
    }


@app.get("/api/app/version")
def api_app_version():
    """Android App 版本元数据（供原生壳检查更新与官网下载入口读取）。"""
    return {"android": _android_release_info()}


@app.get("/download/android")
def download_android_apk():
    """永久下载短链，302 跳转至当前最新签名 Android APK（R2 边缘直出）。"""
    url = _android_release_info()["download_url"]
    return RedirectResponse(url=url, status_code=302, headers={"Cache-Control": "no-cache"})


db.init_db()
auth.init_auth_db()
social.init_social_db()
interview.init_interview_db()
pk.init_pk_db()
mock_event.init_mock_event_db()
report.init_report_db()
team.init_team_db()
db_analytics.init_analytics_db()
# 迁移必须在各模块建表（特别是 answer_log 等）之后执行，确保 0002 等索引迁移在新库正常落地
migrate.run_migrations()


_HOT_UID_TABLES = (
    "answer_log", "review_log", "user_profile", "question_favs", "fav_folders",
    "question_notes", "question_comments", "comment_likes", "growth_events",
    "mistakes", "pk_matches", "interview_sessions", "shenlun_answers",
)


# 冷启动后的静默期：管理台全表扫描/题目统计刷新等重任务推迟到此之后，避免启动瞬间叠加数百 MB 峰值；
# 宿主内存紧张引发的重启循环（间隔 < 静默期）内永不触发。
BOOT_TS = time.time()
BOOT_QUIET_S = float(os.environ.get("KG_BOOT_QUIET_S", "600") or 0)


def boot_quiet_elapsed(now: float | None = None) -> bool:
    return (time.time() if now is None else now) - BOOT_TS >= BOOT_QUIET_S


# 空闲门控：全表扫描/统计刷新在冷页缓存上是数百 MB 磁盘读（题目统计刷新还持写锁），与在线用户的
# 写请求抢同一块盘会让 POST 集体排队；只在最近 IDLE_GATE_S 内无用户请求时执行，最多推迟 IDLE_MAX_DEFER_S。
IDLE_GATE_S = float(os.environ.get("KG_IDLE_GATE_S", "60") or 0)
IDLE_MAX_DEFER_S = float(os.environ.get("KG_IDLE_MAX_DEFER_S", str(2 * 3600)) or 0)
_last_request_ts = 0.0


def note_request(now: float | None = None) -> None:
    global _last_request_ts
    _last_request_ts = time.time() if now is None else now


def heavy_task_allowed(now: float | None = None) -> bool:
    """静默期已过，且（最近 IDLE_GATE_S 无请求 或 已推迟满 IDLE_MAX_DEFER_S）。"""
    t = time.time() if now is None else now
    if not boot_quiet_elapsed(t):
        return False
    if t - _last_request_ts >= IDLE_GATE_S:
        return True
    return t - BOOT_TS >= BOOT_QUIET_S + IDLE_MAX_DEFER_S


def _wait_heavy_task_slot(poll_s: float = 15.0) -> None:
    while not heavy_task_allowed():
        time.sleep(poll_s)


def _prime_admin_caches():
    """预热管理台重查询 SWR 缓存，首个管理员请求不承担秒级冷 miss。"""
    for fn in (db.admin_stats, db.admin_dashboard, db.governance_scan):
        try:
            fn()
        except Exception:
            pass


def _warmup():
    """周期预热抽题 id 池、热点索引页与 uid 热表（总量 <1MB），消除缓存被换出后的冷启动分钟级长尾。"""
    primed = False
    while True:
        if not primed and heavy_task_allowed():
            _prime_admin_caches()
            primed = True
        try:
            for m in (None, "yanyu", "changshi", "panduan", "shuliang", "ziliao"):
                db.random_questions(m, 1)
            db.daily_set_ids(db.cn_day())
            db.daily_set_ids(
                time.strftime("%Y-%m-%d", time.gmtime(time.time() + 8 * 3600 + 86400))
            )
            conn = db.get_conn()
            try:
                for t in _HOT_UID_TABLES:
                    try:
                        # 仅预热页缓存与 B-tree 索引，不再全表 SELECT * 装入 Python 堆内存
                        conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()
                    except Exception:
                        pass
            finally:
                conn.close()
        except Exception:
            pass
        time.sleep(300)


threading.Thread(target=_warmup, daemon=True).start()


def _stats_refresher():
    time.sleep(BOOT_QUIET_S)
    while True:
        _wait_heavy_task_slot()
        try:
            db.refresh_question_stats()
            db.refresh_material_hash()
        except Exception:
            pass
        time.sleep(6 * 3600)


threading.Thread(target=_stats_refresher, daemon=True).start()


def _fts_backfiller():
    """搜索索引后台分批回填（首次建表 13.5 万题避免阻塞启动，支持事件立即唤醒）。"""
    while True:
        try:
            if insights.fts_backfill() == 0:
                insights.FTS_WAKE.wait(timeout=120)
                insights.FTS_WAKE.clear()
                continue
        except Exception:
            time.sleep(600)
            continue
        time.sleep(2)


threading.Thread(target=_fts_backfiller, daemon=True).start()

push_api.start_push_thread()

_ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
_H5_DIR = os.path.join(_ROOT, "frontend-uni", "dist", "build", "h5")
_LP_ASSETS_DIR = os.path.join(_ROOT, "landing", "lp-assets")
FRONTEND_DIR = _H5_DIR if os.path.isdir(_H5_DIR) else os.path.join(_ROOT, "frontend")

app.mount("/admin/static", StaticFiles(directory=admin_api.ADMIN_DIR), name="admin_static")


_SW_RETIRE_JS = """// H5 已迁 /app/：根作用域 SW 退役脚本（自注销 + 清旧壳缓存）
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys()
      .then((ks) => Promise.all(ks.filter((k) => k.startsWith('kg-shell')).map((k) => caches.delete(k))))
      .then(() => self.registration.unregister())
  );
});
"""


@app.get("/sw.js", include_in_schema=False)
def api_sw_js():
    """根 /sw.js 只发退役脚本：旧版 SW 作用域是 '/'，浏览器回源拿到此文件即自注销清缓存；
    真正的离线壳在 /app/sw.js（Pages 静态层），作用域 '/app/'。"""
    return Response(
        _SW_RETIRE_JS,
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache"},
    )


_NOT_FOUND_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="robots" content="noindex">
<title>页面不存在（404）｜答岸</title>
<link rel="icon" type="image/svg+xml" href="/lp-assets/logo.svg">
<style>
:root{--bg:#ffffff;--bg-soft:#f5f8fd;--border:rgba(15,23,42,.08);--text:#0f172a;--ink-2:#475569;--brand:#2e5bff;--brand-h:#1e44d9;--brand-soft:#eef3ff;--brand-line:#d2e0ff}
@media (prefers-color-scheme:dark){:root{--bg:#0d111a;--bg-soft:#131926;--border:rgba(238,242,250,.09);--text:#eef2fa;--ink-2:#b4bfd4;--brand:#4f7aff;--brand-h:#6d91ff;--brand-soft:rgba(79,122,255,.16);--brand-line:rgba(79,122,255,.34)}.wordmark{filter:brightness(0) invert(1)}}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;padding:24px;font-family:Inter,-apple-system,BlinkMacSystemFont,"PingFang SC","HarmonyOS Sans","Microsoft YaHei",system-ui,sans-serif;background:var(--bg);color:var(--text);-webkit-font-smoothing:antialiased}
.card{width:100%;max-width:480px;padding:40px 32px;border-radius:24px;background:var(--bg-soft);border:1px solid var(--border);text-align:center}
.brand{display:inline-flex;align-items:center;gap:10px;text-decoration:none;margin-bottom:24px}
.logo{width:34px;height:28px;object-fit:contain;display:block}
.wordmark{height:22px;width:auto;display:block;margin-top:2px}
.code{font-size:13px;font-weight:600;letter-spacing:.08em;color:var(--brand);margin:0 0 8px}
h1{font-size:24px;font-weight:600;letter-spacing:-.02em;margin:0 0 10px}
p{margin:0 0 26px;font-size:15px;line-height:1.65;color:var(--ink-2)}
.acts{display:flex;flex-wrap:wrap;gap:10px;justify-content:center}
.btn{display:inline-flex;align-items:center;justify-content:center;padding:10px 22px;border-radius:999px;font-size:14.5px;font-weight:500;text-decoration:none;transition:background .16s ease,border-color .16s ease,color .16s ease}
.btn-primary{background:var(--brand);color:#fff}
.btn-primary:hover{background:var(--brand-h)}
.btn-soft{background:var(--bg);color:var(--text);border:1px solid var(--border)}
.btn-soft:hover{border-color:var(--brand-line);background:var(--brand-soft);color:var(--brand)}
</style>
</head>
<body>
<main class="card">
<a class="brand" href="/" aria-label="答岸 首页">
<img class="logo" src="/lp-assets/logo.svg" width="34" height="28" alt="" aria-hidden="true">
<img class="wordmark" src="/lp-assets/daan-wordmark.svg" width="40" height="22" alt="答岸">
</a>
<p class="code">404</p>
<h1>页面不存在或已更新</h1>
<p>你要找的页面不存在或已被移动，可以从下面任意入口继续备考。</p>
<div class="acts">
<a class="btn btn-primary" href="/app/">打开答岸刷题</a>
<a class="btn btn-soft" href="/">回到官网首页</a>
<a class="btn btn-soft" href="/tiku/">逛公开题库</a>
</div>
</main>
</body>
</html>
"""


class AssetStaticFiles(StaticFiles):
    """带 hash 的 /assets/* 长缓存；存在预压缩 .br 产物时优先返回（比 gzip 小约 15-20%）。"""

    _CACHE = "public, max-age=31536000, immutable"

    async def get_response(self, path: str, scope):
        is_asset = path.startswith("assets/")
        if is_asset and self.directory and "br" in Headers(scope=scope).get("accept-encoding", ""):
            br = os.path.join(self.directory, path + ".br")
            if os.path.isfile(br):
                media_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
                return FileResponse(
                    br,
                    media_type=media_type,
                    headers={
                        "Content-Encoding": "br",
                        "Vary": "Accept-Encoding",
                        "Cache-Control": self._CACHE,
                    },
                )
        try:
            resp = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code == 404 and "text/html" in Headers(scope=scope).get("accept", ""):
                return HTMLResponse(_NOT_FOUND_HTML, status_code=404, headers={"Cache-Control": "no-cache"})
            raise
        if is_asset and resp.status_code == 200:
            resp.headers["Cache-Control"] = self._CACHE
        elif resp.status_code == 200 and "text/html" in (resp.headers.get("content-type") or ""):
            # SPA 壳（index.html）每次回源协商（ETag 命中返 304），避免启发式缓存供给旧壳引用已下线的 hash chunk
            resp.headers["Cache-Control"] = "no-cache"
        return resp


class ImmutableStaticFiles(StaticFiles):
    """题目配图（/qimg/*）：内容按 hash/题号命名且不可变，响应带 1 年不可变缓存头。"""

    _CACHE = "public, max-age=31536000, immutable"

    async def get_response(self, path: str, scope):
        resp = await super().get_response(path, scope)
        if resp.status_code == 200:
            resp.headers["Cache-Control"] = self._CACHE
        return resp


app.mount("/qimg", ImmutableStaticFiles(directory=qbank_api.QIMG_DIR), name="qimg")
if os.path.isdir(_H5_DIR):
    app.mount("/app", AssetStaticFiles(directory=_H5_DIR, html=True), name="h5_app")
if os.path.isdir(_LP_ASSETS_DIR):
    app.mount("/lp-assets", StaticFiles(directory=_LP_ASSETS_DIR), name="lp_assets")
app.mount("/", AssetStaticFiles(directory=FRONTEND_DIR, html=True), name="static")
