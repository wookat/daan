"""分享落地页：/s/{sid} 分享卡、/p/{rid} PK 战绩短链。"""

from urllib.parse import quote

from fastapi.responses import HTMLResponse, RedirectResponse

from app import db
from .common import SITE_BASE, _e, _module_name, _url, root_router


_HANDOFF_CSS = (
    ":root{--bg:#ffffff;--bg-soft:#f5f8fd;--border:rgba(15,23,42,.08);--text:#0f172a;--ink-2:#475569;--brand:#2e5bff;--brand-h:#1e44d9}"
    "@media(prefers-color-scheme:dark){:root{--bg:#0d111a;--bg-soft:#131926;--border:rgba(238,242,250,.09);--text:#eef2fa;--ink-2:#b4bfd4;--brand:#4f7aff;--brand-h:#6d91ff}.wm{filter:brightness(0) invert(1)}}"
    "*{box-sizing:border-box}"
    "body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;padding:24px;font-family:Inter,-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',system-ui,sans-serif;background:var(--bg);color:var(--text)}"
    ".box{width:100%;max-width:440px;padding:36px 28px;border-radius:22px;background:var(--bg-soft);border:1px solid var(--border);text-align:center}"
    ".brand{display:inline-flex;align-items:center;gap:9px;margin-bottom:20px}"
    ".logo{width:30px;height:25px;object-fit:contain;display:block}.wm{height:20px;width:auto;display:block;margin-top:2px}"
    "h1{font-size:18px;font-weight:600;line-height:1.45;margin:0 0 8px}"
    "p{margin:0 0 22px;font-size:14px;line-height:1.65;color:var(--ink-2)}"
    ".btn{display:inline-flex;align-items:center;justify-content:center;padding:10px 24px;border-radius:999px;background:var(--brand);color:#fff;font-size:14.5px;font-weight:500;text-decoration:none}"
    ".btn:hover{background:var(--brand-h)}"
)


def _handoff_html(title: str, summary: str, page_url: str, spa: str, hint: str) -> HTMLResponse:
    return HTMLResponse(
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="light dark">'
        '<meta name="robots" content="noindex">'
        f"<title>{_e(title)}</title>"
        f'<meta name="description" content="{_e(summary)}">'
        '<meta property="og:type" content="website">'
        '<meta property="og:site_name" content="答岸">'
        '<meta property="og:locale" content="zh_CN">'
        f'<meta property="og:title" content="{_e(title)}">'
        f'<meta property="og:description" content="{_e(summary)}">'
        f'<meta property="og:url" content="{_e(page_url)}">'
        f'<meta property="og:image" content="{_e(SITE_BASE)}/lp-assets/og-card.png">'
        '<meta property="og:image:width" content="1200">'
        '<meta property="og:image:height" content="630">'
        '<meta name="twitter:card" content="summary_large_image">'
        f'<meta name="twitter:title" content="{_e(title)}">'
        f'<meta name="twitter:description" content="{_e(summary)}">'
        f'<meta name="twitter:image" content="{_e(SITE_BASE)}/lp-assets/og-card.png">'
        '<link rel="icon" type="image/svg+xml" href="/lp-assets/logo.svg">'
        f'<meta http-equiv="refresh" content="0;url={_e(spa)}">'
        f"<style>{_HANDOFF_CSS}</style>"
        f'<script>location.replace("{spa}"+location.search.replace("?","&"))</script>'
        "</head><body><main class=\"box\">"
        '<div class="brand">'
        '<img class="logo" src="/lp-assets/logo.svg" width="30" height="25" alt="" aria-hidden="true">'
        '<img class="wm" src="/lp-assets/daan-wordmark.svg" width="36" height="20" alt="答岸"></div>'
        f"<h1>{_e(title)}</h1>"
        f"<p>{_e(hint)}</p>"
        f'<a class="btn" href="{_e(spa)}">立即打开 →</a>'
        "</main></body></html>"
    )


@root_router.get("/s/{sid}", response_class=HTMLResponse, include_in_schema=False)
def share_landing(sid: str):
    """分享落地页：服务端输出动态 OG（题干摘要作 og:description）后跳转 SPA 分享页。

    社交爬虫（微信/QQ/微博/Telegram 等）抓 head 里的 OG；真实用户被 JS 立即带去
    /app/#/pkgA/share/share-q。不含答案/解析，noindex 避免瘦内容进索引。
    """
    sid = sid.strip()[:16]
    conn = db.get_conn()
    try:
        s = conn.execute(
            "SELECT question_id, from_name FROM shared_questions WHERE sid=?", (sid,)
        ).fetchone()
        q = conn.execute(
            "SELECT question, module FROM questions WHERE id=? AND disabled=0", (s["question_id"],)
        ).fetchone() if s else None
    except db.sqlite3.OperationalError:
        s = q = None
    finally:
        conn.close()
    if not s or not q:
        return RedirectResponse(SITE_BASE + "/", status_code=302)
    mod = _module_name(q["module"]) or "行测"
    summary = " ".join((q["question"] or "").split())
    if len(summary) > 90:
        summary = summary[:90] + "…"
    from_name = (s["from_name"] or "考友").strip()[:20]
    title = f"{from_name}分享了一道{mod}题，敢来挑战吗？"
    spa = f"/app/#/pkgA/share/share-q?sid={quote(sid)}"
    page_url = _url(f"/s/{quote(sid)}")
    return _handoff_html(title, summary, page_url, spa, "正在前往答岸打开分享题目，无需注册即可作答…")


@root_router.get("/p/{rid}", response_class=HTMLResponse, include_in_schema=False)
def pk_landing(rid: str):
    """PK 战绩短链落地页：服务端输出动态 OG 后跳转 SPA 战绩页。

    短链路径不含 # / ?，聊天应用链接识别不会截断 rid。noindex 避免瘦内容进索引。
    """
    code = rid.strip().upper()[:12]
    conn = db.get_conn()
    try:
        m = conn.execute(
            "SELECT creator_name, opponent_name, creator_score, opponent_score, module, status "
            "FROM pk_matches WHERE code=?",
            (code,),
        ).fetchone()
    except db.sqlite3.OperationalError:
        m = None
    finally:
        conn.close()
    if not m or m["status"] != "finished":
        return RedirectResponse(SITE_BASE + "/", status_code=302)
    creator = (m["creator_name"] or "匿名考友").strip()[:20]
    opponent = (m["opponent_name"] or "匿名考友").strip()[:20]
    mod = _module_name(m["module"]) or "行测"
    title = f"{creator} {m['creator_score']} : {m['opponent_score']} {opponent}｜答题PK战绩，不服来战！"
    summary = f"答岸答题 PK（{mod}）实时对局战绩，免注册打开即可应战。"
    spa = f"/app/#/pkgA/share/pk-result?rid={quote(code)}"
    page_url = _url(f"/p/{quote(code)}")
    return _handoff_html(title, summary, page_url, spa, "正在打开 PK 对局战绩，免注册即可应战…")
