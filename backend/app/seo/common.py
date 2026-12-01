"""SEO 题库落地页：服务端渲染 HTML（/tiku/*）+ sitemap/robots，承接搜索长尾流量导流主站。"""
import html
import json
import math
import os
from urllib.parse import quote

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app import db
from app.services import kb

SITE_BASE = os.environ.get("SITE_BASE_URL", "https://kaogong.zalize.com").rstrip("/")
INDEXNOW_KEY = os.environ.get("INDEXNOW_KEY", "")
PAGE_SIZE = 50
SITEMAP_SHARD = 10000
BRAND = "#2E5BFF"

router = APIRouter(prefix="/tiku")
root_router = APIRouter()


def _e(s) -> str:
    return html.escape(str(s or ""))


def _url(path: str) -> str:
    return SITE_BASE + path


def _sub_path(module: str, submodule: str) -> str:
    return f"/tiku/{quote(module)}/{quote(submodule)}/"


def _topic_path(code: str) -> str:
    return f"/tiku/t/{quote(code)}/"


def _year_path(year: int, module: str) -> str:
    return f"/tiku/y/{year}/{quote(module)}/"


def _shenlun_paper_path(paper: str) -> str:
    return f"/tiku/shenlun/p/{quote(paper)}/"


def _shenlun_sucai_path(mtype: str) -> str:
    return f"/tiku/shenlun/sucai/{quote(mtype)}/"


_CSS = (
    ":root{--bg:#f6f7fb;--surface:#fff;--border:#e7e9f0;--text:#17181c;--muted:#6b7280;"
    "--link:" + BRAND + ";--tag-bg:#eef3ff;--ans-bg:#ecfdf5;"
    "--shadow:0 1px 2px rgba(23,24,28,.05);--shadow-hover:0 4px 12px rgba(23,24,28,.1)}"
    "@media(prefers-color-scheme:dark){:root{--bg:#15161c;--surface:#1d1f28;--border:#2b2e3a;"
    "--text:#f2f3f7;--muted:#9ba0b0;--link:#8fa8ff;--tag-bg:#1e2a4a;--ans-bg:#0e2b1e;"
    "--shadow:0 1px 2px rgba(0,0,0,.4);--shadow-hover:0 4px 12px rgba(0,0,0,.5)}}"
    "*{box-sizing:border-box}"
    "html *,html *::before,html *::after{font-feature-settings:\"calt\" 0!important}"
    "html,body,*{scrollbar-width:none;-ms-overflow-style:none}"
    "html::-webkit-scrollbar,body::-webkit-scrollbar,*::-webkit-scrollbar{display:none;width:0;height:0}"
    "body{margin:0;font-family:-apple-system,BlinkMacSystemFont,'SF Pro Text',Inter,"
    "'PingFang SC','HarmonyOS Sans','Hiragino Sans GB','Microsoft YaHei','Noto Sans SC',system-ui,sans-serif;"
    "color:var(--text);background:var(--bg);line-height:1.7;font-size:16px;letter-spacing:0;overflow-wrap:anywhere}"
    "a{color:var(--link);text-decoration:none}a:hover{text-decoration:underline}"
    ".wrap{max-width:920px;margin:0 auto;padding:16px}"
    ".hdr{background:var(--surface);border-bottom:1px solid var(--border);padding:12px 0}"
    ".hdr .wrap{padding-top:0;padding-bottom:0;display:flex;align-items:center;justify-content:space-between}"
    ".hdr .brand{color:var(--link);font-weight:700;font-size:18px}.hdr .brand:hover{text-decoration:none}"
    ".hdr-cta{background:" + BRAND + ";color:#fff!important;border-radius:999px;padding:6px 18px;"
    "font-size:14px;font-weight:600}.hdr-cta:hover{text-decoration:none;opacity:.92}"
    ".hdr-s{flex:1;display:flex;margin:0 12px;min-width:0}"
    ".hdr-s input{flex:1;min-width:0;max-width:280px;margin-left:auto;font-size:14px;color:var(--text);"
    "background:var(--bg);border:1px solid var(--border);border-radius:999px;padding:6px 14px}"
    ".hdr-s input:focus{border-color:var(--link)}"
    ":focus-visible{outline:2px solid var(--link);outline-offset:2px}"
    ".hdr-s input:focus:not(:focus-visible){outline:none}"
    "@media(max-width:480px){.hdr .wrap{flex-wrap:wrap;gap:8px}.hdr .brand{font-size:16px;white-space:nowrap}.hdr-s{order:3;flex:1 0 100%;margin:0}.hdr-s input{max-width:none;width:100%;padding:8px 14px;font-size:16px}.hdr-cta{padding:6px 14px;font-size:13px;white-space:nowrap}}"
    ".card{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:18px;margin:12px 0;"
    "box-shadow:var(--shadow)}"
    ".crumb{font-size:13px;color:var(--muted);margin:10px 0}.crumb a{color:var(--muted)}"
    "h1{font-size:22px;margin:10px 0;word-break:keep-all;text-wrap:balance}h2{font-size:17px;margin:8px 0;word-break:keep-all;text-wrap:balance}"
    ".qlist{list-style:none;padding:0;margin:0}.qlist li{border-bottom:1px solid var(--border);padding:10px 0}"
    ".qlist li:last-child{border-bottom:none}"
    ".tags{display:flex;flex-wrap:wrap;gap:8px}.tags a{background:var(--tag-bg);border-radius:16px;padding:4px 12px;"
    "font-size:14px;white-space:nowrap;max-width:100%;overflow:hidden;text-overflow:ellipsis}"
    ".meta{color:var(--muted);font-size:13px}"
    ".meta a,.ftr a,h2 a,p a,.qlist li>a{text-decoration:underline}"
    "p a.cta,.crumb a{text-decoration:none}"
    ".opt{display:block;margin:6px 0;padding:10px 12px;min-height:44px;border:1px solid var(--border);border-radius:8px;"
    "color:var(--text)}a.opt:hover,a.opt:active{text-decoration:none;border-color:var(--link);background:var(--tag-bg)}"
    ".ans{background:var(--ans-bg);border-radius:8px;padding:12px;margin-top:10px}"
    ".cta{display:inline-block;background:" + BRAND + ";color:#fff!important;border-radius:999px;"
    "padding:10px 24px;font-weight:600;margin:14px 0}"
    ".cta-w{display:block;text-align:center;padding:13px 20px}"
    ".pager{display:flex;gap:8px;justify-content:center;flex-wrap:wrap;margin:16px 0}.pager a,.pager span{padding:6px 12px;"
    "background:var(--surface);border-radius:8px;border:1px solid var(--border)}"
    ".pager .gap{border:none;background:none;padding:6px 2px}"
    ".pager [aria-current]{background:" + BRAND + ";color:#fff;border-color:" + BRAND + "}"
    ".ftr{color:var(--muted);font-size:13px;text-align:center;padding:20px 0}"
    "details summary{cursor:pointer;font-weight:600}"
    "@media(min-width:768px){.card{transition:box-shadow .15s ease}"
    ".card:hover{box-shadow:var(--shadow-hover)}}"
    "@media(max-width:480px){.wrap{padding:12px}h1{font-size:19px}}"
    "@media print{:root{--bg:#fff;--surface:#fff;--text:#000;--muted:#444;--ans-bg:#fff}"
    ".hdr-cta,.hdr-s,.cta,.pager,.crumb,.tags,.ftr,.noprint{display:none!important}"
    "body{background:#fff}.card{border:none;box-shadow:none;break-inside:avoid;padding:8px 0}"
    ".ans{border:1px solid #999;padding:8px}a{color:#000}}"
)


# 百度自适应站点标注，紧随 viewport（搜索学堂《自适应对百度友好关键》）
BAIDU_ADAPT_META = '<meta name="applicable-device" content="pc,mobile">'


def _safe_jsonld(data) -> str:
    """转义可逃逸 <script> 标签的字符，防止题干/标题含 </script> 触发存储型 XSS。"""
    return (
        json.dumps(data, ensure_ascii=False)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )


def _page(
    title: str,
    description: str,
    canonical_path: str,
    body: str,
    jsonld: dict | list | None = None,
    noindex: bool = False,
    prev_path: str | None = None,
    next_path: str | None = None,
) -> str:
    ld = (
        '<script type="application/ld+json">' + _safe_jsonld(jsonld) + "</script>"
        if jsonld
        else ""
    )
    # 404 等错误态页不声明规范地址/og:url，并显式 noindex
    if noindex:
        head_meta = '<meta name="robots" content="noindex">'
    else:
        rel_links = (
            (f'<link rel="prev" href="{_e(_url(prev_path))}">' if prev_path else "")
            + (f'<link rel="next" href="{_e(_url(next_path))}">' if next_path else "")
        )
        head_meta = (
            '<meta name="robots" content="index,follow,max-image-preview:large,max-snippet:-1,max-video-preview:-1">'
            f'<link rel="canonical" href="{_e(_url(canonical_path))}">'
            f"{rel_links}"
            f'<meta property="og:url" content="{_e(_url(canonical_path))}">'
        )
    return (
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"{BAIDU_ADAPT_META}"
        '<meta name="color-scheme" content="light dark">'
        f"<title>{_e(title)}</title>"
        f'<meta name="description" content="{_e(description)}">'
        '<meta property="og:type" content="website">'
        '<meta property="og:site_name" content="答岸">'
        '<meta property="og:locale" content="zh_CN">'
        f'<meta property="og:title" content="{_e(title)}">'
        f'<meta property="og:description" content="{_e(description)}">'
        f'<meta property="og:image" content="{_e(SITE_BASE)}/lp-assets/og-card.png">'
        '<meta property="og:image:width" content="1200">'
        '<meta property="og:image:height" content="630">'
        '<meta name="twitter:card" content="summary_large_image">'
        f'<meta name="twitter:title" content="{_e(title)}">'
        f'<meta name="twitter:description" content="{_e(description)}">'
        f'<meta name="twitter:image" content="{_e(SITE_BASE)}/lp-assets/og-card.png">'
        '<link rel="icon" type="image/svg+xml" href="/lp-assets/logo.svg">'
        '<link rel="sitemap" type="application/xml" href="/sitemap.xml" title="站点地图">'
        '<link rel="alternate" type="text/markdown" href="/llms.txt" title="LLM 站点说明">'
        f"{head_meta}"
        f"<style>{_CSS}</style>{ld}</head><body>"
        f'<header class="hdr"><div class="wrap"><a class="brand" href="/tiku/">答岸 · 考公题库</a>'
        f'<form class="hdr-s" action="/tiku/search" method="get" role="search">'
        f'<input name="q" type="search" placeholder="搜题目/考点/卷" aria-label="搜索题库"></form>'
        f'<a class="hdr-cta" href="/app/">去刷题</a></div></header>'
        f'<main class="wrap">{body}</main>'
        f'<footer class="ftr"><a href="{_e(SITE_BASE)}/">答岸</a> · 16万+ 行测题 · 2.3万+ 历年真题'
        f' · <a href="/tiku/">题库</a>'
        f' · <a href="/tiku/papers/">真题卷</a>'
        f' · <a href="/tiku/daily/">每日一练</a>'
        f' · <a href="/tiku/discuss/">考友热议</a>'
        f' · <a href="/llms.txt">AI 索引</a>'
        f' · <a href="https://career.zalize.com/privacy/">隐私政策</a>'
        f' · <a href="https://career.zalize.com/terms/">服务条款</a>'
        f' · <a href="mailto:support@zalize.com">联系我们</a></footer></body></html>'
    )


# 题库无题但 App 内有对应专区的模块：404 页给专区直达出路，而非死胡同
_EMPTY_MODULE_OUTLET = {
    "shenlun": (
        '<p><a class="cta" href="/app/#/pkgA/shenlun/shenlun">'
        "申论请前往「申论专区」：历年真题 + 素材范文 + 在线作答 →</a></p>"
    ),
}


def _not_found(msg: str, cta_html: str = "") -> HTMLResponse:
    """页族品牌 404：失效链接（题目下架/外链拼错）给出壳+出路，而非裸 JSON 报文。"""
    body = (
        f"<h1>{_e(msg)}</h1>"
        f"{cta_html}"
        "<p>你访问的页面不存在或已下架，可从以下入口继续：</p>"
        '<p><a href="/tiku/">题库首页</a> · <a href="/tiku/papers/">真题卷</a>'
        ' · <a href="/tiku/daily/">每日一练</a> · <a href="/app/">去刷题</a></p>'
    )
    return HTMLResponse(
        _page(f"{msg}_答岸", "页面不存在或已下架。", "/tiku/", body, noindex=True),
        status_code=404,
    )


def _collection_ld(name: str, description: str, path: str, crumbs: list[tuple[str, str]]) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": name,
        "description": description[:200],
        "url": _url(path),
        "inLanguage": "zh-CN",
        "isAccessibleForFree": True,
        "publisher": {"@type": "Organization", "name": "答岸", "url": SITE_BASE},
        "isPartOf": {"@type": "WebSite", "name": "答岸", "url": SITE_BASE},
        "breadcrumb": {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": i + 1, "name": n, "item": _url(h)}
                for i, (n, h) in enumerate(crumbs)
            ],
        },
    }


def _pager_links(base_path: str, page: int, total: int) -> tuple[str | None, str | None]:
    """返回分页列表的 (prev_path, next_path)，供 <head> rel=prev/next 输出。"""
    pages = max(1, math.ceil(total / PAGE_SIZE))
    prev_p = (base_path if page == 2 else f"{base_path}?page={page - 1}") if page > 1 else None
    next_p = f"{base_path}?page={page + 1}" if page < pages else None
    return prev_p, next_p


def _breadcrumb_ld(crumbs: list[tuple[str, str | None]]) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": n, **({"item": _url(h)} if h else {})}
            for i, (n, h) in enumerate(crumbs)
        ],
    }


def _crumb(items: list[tuple[str, str | None]]) -> str:
    parts = []
    for name, href in items:
        parts.append(f'<a href="{_e(href)}">{_e(name)}</a>' if href else _e(name))
    return '<nav class="crumb">' + " › ".join(parts) + "</nav>"


def _pager(base_path: str, page: int, total: int) -> str:
    pages = max(1, math.ceil(total / PAGE_SIZE))

    def href(p: int) -> str:
        return _e(base_path) if p == 1 else f"{_e(base_path)}?page={p}"

    out = []
    if page > 1:
        out.append(f'<a href="{href(page - 1)}" rel="prev">上一页</a>')
    lo, hi = max(1, page - 2), min(pages, page + 2)
    if lo > 1:
        out.append(f'<a href="{href(1)}">1</a>')
        if lo > 2:
            out.append('<span class="gap">…</span>')
    for p in range(lo, hi + 1):
        if p == page:
            out.append(f'<span aria-current="page">{p}</span>')
        else:
            out.append(f'<a href="{href(p)}">{p}</a>')
    if hi < pages:
        if hi < pages - 1:
            out.append('<span class="gap">…</span>')
        out.append(f'<a href="{href(pages)}">{pages}</a>')
    if page < pages:
        out.append(f'<a href="{href(page + 1)}" rel="next">下一页</a>')
    return '<nav class="pager" aria-label="分页">' + "".join(out) + "</nav>"


def _q_items(rows) -> str:
    lis = []
    for r in rows:
        text = (r["question"] or "").strip().replace("\n", " ")
        if len(text) > 80:
            text = text[:80] + "…"
        tag = "真题" if r["is_real"] else "练习"
        yr = f'{r["exam_year"]}年' if r["exam_year"] else ""
        lis.append(
            f'<li><a href="/tiku/q/{r["id"]}">{_e(text)}</a>'
            f'<div class="meta">{_e(yr)}{_e(r["exam_region"] or "")}{_e(tag)} · {_e(r["submodule"] or "")}</div></li>'
        )
    return '<ul class="qlist">' + "".join(lis) + "</ul>"


def _module_name(module: str) -> str | None:
    m = kb.MODULES.get(module)
    return m["name"] if m else None


def _count_questions(module: str, submodule: str | None = None) -> int:
    conn = db.get_conn()
    if submodule:
        n = conn.execute(
            "SELECT COUNT(*) FROM questions WHERE module=? AND submodule=? AND disabled=0",
            (module, submodule),
        ).fetchone()[0]
    else:
        n = conn.execute(
            "SELECT COUNT(*) FROM questions WHERE module=? AND disabled=0",
            (module,),
        ).fetchone()[0]
    conn.close()
    return n


def _list_questions(module: str, submodule: str | None, page: int) -> list:
    conn = db.get_conn()
    cond = "module=? AND disabled=0"
    args: list = [module]
    if submodule:
        cond += " AND submodule=?"
        args.append(submodule)
    rows = conn.execute(
        f"SELECT id, question, submodule, is_real, exam_year, exam_region FROM questions "
        f"WHERE {cond} ORDER BY id LIMIT ? OFFSET ?",
        args + [PAGE_SIZE, (page - 1) * PAGE_SIZE],
    ).fetchall()
    conn.close()
    return rows

