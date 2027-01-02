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


def _guide_path(slug: str = "") -> str:
    return f"/tiku/guide/{quote(slug)}/" if slug else "/tiku/guide/"


def _org_ld() -> dict:
    return {
        "@type": "Organization",
        "name": "答岸",
        "alternateName": ["Daan", "答岸公考"],
        "url": SITE_BASE + "/",
        "logo": SITE_BASE + "/lp-assets/logo.svg",
        "sameAs": ["https://github.com/wookat/daan"],
    }


_CSS = (
    ":root{--bg:#ffffff;--bg-soft:#f5f8fd;--bg-studio:#ecf2fc;--surface:#ffffff;"
    "--border:rgba(15,23,42,.08);--border-2:rgba(15,23,42,.14);"
    "--text:#0f172a;--ink-2:#475569;--muted:#64748b;"
    "--link:" + BRAND + ";--brand-h:#1e44d9;--brand-soft:#eef3ff;--brand-line:#d2e0ff;"
    "--tag-bg:#ffffff;--ans-bg:#ecfdf5;--ans-line:#bbf7d0;"
    "--mod-ziliao:#0d9488;--mod-shuliang:#0891b2;--mod-yanyu:#e11d48;"
    "--mod-panduan:#7c3aed;--mod-changshi:#d97706;--mod-shenlun:#2e5bff;"
    "--shadow:0 1px 2px rgba(15,23,42,.04);--shadow-hover:0 10px 28px -10px rgba(15,23,42,.10)}"
    "@media(prefers-color-scheme:dark){:root{--bg:#0d111a;--bg-soft:#131926;--bg-studio:#182033;"
    "--surface:#161c2a;--border:rgba(238,242,250,.09);--border-2:rgba(238,242,250,.16);"
    "--text:#eef2fa;--ink-2:#b4bfd4;--muted:#8693ac;"
    "--link:#4f7aff;--brand-h:#6d91ff;--brand-soft:rgba(79,122,255,.16);--brand-line:rgba(79,122,255,.34);"
    "--tag-bg:#161c2a;--ans-bg:#0e2b1e;--ans-line:#14532d;"
    "--shadow:none;--shadow-hover:0 10px 28px -10px rgba(0,0,0,.45)}"
    ".brand-wordmark{filter:brightness(0) invert(1)}}"
    "*{box-sizing:border-box}"
    "html *,html *::before,html *::after{font-feature-settings:\"calt\" 0!important}"
    "html,body,*{scrollbar-width:none;-ms-overflow-style:none}"
    "html::-webkit-scrollbar,body::-webkit-scrollbar,*::-webkit-scrollbar{display:none;width:0;height:0}"
    "body{margin:0;font-family:Inter,-apple-system,BlinkMacSystemFont,'PingFang SC','HarmonyOS Sans',"
    "'Hiragino Sans GB','Microsoft YaHei','Noto Sans SC',system-ui,sans-serif;"
    "color:var(--text);background:var(--bg);line-height:1.68;font-size:15.5px;letter-spacing:0;"
    "overflow-wrap:anywhere;-webkit-font-smoothing:antialiased}"
    "a{color:var(--link);text-decoration:none}a:hover{text-decoration:underline}"
    ".wrap{max-width:1040px;margin:0 auto;padding:24px}"
    ".hdr{position:sticky;top:0;z-index:40;background:color-mix(in srgb,var(--bg) 90%,transparent);"
    "backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border-bottom:1px solid var(--border)}"
    ".hdr .wrap{padding-top:12px;padding-bottom:12px;display:flex;align-items:center;gap:18px}"
    ".brand{display:inline-flex;align-items:center;gap:8px;flex-shrink:0;text-decoration:none}"
    ".brand:hover{text-decoration:none}"
    ".brand-logo{width:28px;height:23px;object-fit:contain;display:block}"
    ".brand-wordmark{height:18px;width:auto;display:block;margin-top:2px}"
    ".hdr-nav{display:flex;align-items:center;gap:20px;white-space:nowrap;overflow-x:auto}"
    ".hdr-nav a{color:var(--ink-2);font-size:14px;font-weight:500;padding:4px 0;text-decoration:none;"
    "transition:color .16s ease}"
    ".hdr-nav a:hover,.hdr-nav a[aria-current=page]{color:var(--link);text-decoration:none}"
    ".hdr-nav a[aria-current=page]{font-weight:600}"
    ".hdr-s{flex:1;display:flex;min-width:0;margin-left:auto}"
    ".hdr-s input{flex:1;min-width:0;max-width:240px;margin-left:auto;font-size:13.5px;color:var(--text);"
    "background:var(--bg-soft);border:1px solid var(--border);border-radius:999px;padding:7px 14px;"
    "transition:border-color .16s ease,background .16s ease}"
    ".hdr-s input:focus{border-color:var(--link);background:var(--surface)}"
    ":focus-visible{outline:2px solid var(--link);outline-offset:2px;border-radius:6px}"
    ".hdr-s input:focus:not(:focus-visible){outline:none}"
    ".hdr-cta{background:var(--link);color:#fff!important;border-radius:999px;padding:8px 18px;"
    "font-size:13.5px;font-weight:500;white-space:nowrap;flex-shrink:0;transition:background .16s ease}"
    ".hdr-cta:hover{text-decoration:none;background:var(--brand-h)}"
    "@media(max-width:860px){.hdr .wrap{flex-wrap:wrap;gap:10px 14px}"
    ".hdr-nav{order:3;flex:1 0 100%;padding-top:4px;border-top:1px solid var(--border);gap:18px}"
    ".hdr-s{order:2}.hdr-s input{max-width:200px}.hdr-cta{order:2}}"
    "@media(max-width:520px){.hdr-s{order:4;flex:1 0 100%;margin:0}.hdr-s input{max-width:none;width:100%;font-size:15px;padding:9px 14px}"
    ".hdr-nav{gap:12px}.hdr-nav a{font-size:13px}"
    ".hdr-cta{margin-left:auto;padding:7px 15px;font-size:13px}}"
    ".hero-band{background:linear-gradient(180deg,var(--bg-soft) 0%,var(--bg) 100%);"
    "border:1px solid var(--border);border-radius:20px;padding:28px 30px;margin:8px 0 22px}"
    ".hero-band h1{margin-top:0;font-size:clamp(24px,3vw,32px);line-height:1.25;letter-spacing:-.02em}"
    ".hero-band p{color:var(--ink-2);margin:10px 0 0;max-width:54rem}"
    ".hero-band .cta{margin:18px 0 0}"
    ".qjump{display:flex;flex-wrap:wrap;gap:8px;margin-top:18px}"
    ".qjump a{display:inline-flex;align-items:center;gap:7px;padding:7px 14px;border-radius:999px;"
    "background:var(--surface);border:1px solid var(--border);color:var(--text);font-size:13.5px;font-weight:500;"
    "text-decoration:none;transition:border-color .16s ease,background .16s ease,color .16s ease}"
    ".qjump a:hover{border-color:var(--brand-line);background:var(--brand-soft);color:var(--link);text-decoration:none}"
    ".mdot{width:8px;height:8px;border-radius:50%;display:inline-block;flex-shrink:0}"
    ".card{background:var(--bg-soft);border:1px solid var(--border);border-radius:18px;"
    "padding:24px 26px;margin:16px 0;box-shadow:var(--shadow)}"
    ".card>:first-child{margin-top:0}.card>:last-child{margin-bottom:0}"
    ".card p.meta{margin:12px 0 8px}.card p.meta:last-child{margin-bottom:0}"
    ".crumb{font-size:13px;color:var(--muted);margin:0 0 14px;display:flex;flex-wrap:wrap;gap:4px 6px;align-items:center}"
    ".crumb a{color:var(--muted);text-decoration:none}.crumb a:hover{color:var(--link);text-decoration:underline}"
    "h1{font-size:clamp(22px,2.8vw,30px);font-weight:600;margin:8px 0 12px;letter-spacing:-.02em;word-break:keep-all;text-wrap:balance}"
    "h2{font-size:18px;font-weight:600;margin:0 0 12px;letter-spacing:-.01em;word-break:keep-all;text-wrap:balance;line-height:1.45}"
    "h2 .mdot{vertical-align:middle;margin-right:8px;margin-top:-2px}"
    "h2 .meta{font-weight:400;margin-left:4px}"
    "h2 a{color:var(--text);text-decoration:none}h2 a:hover{color:var(--link);text-decoration:underline}"
    ".qlist{list-style:none;padding:0;margin:0}"
    ".qlist li{border-bottom:1px solid var(--border);padding:14px 8px;border-radius:10px;transition:background .16s ease}"
    ".qlist li:hover{background:var(--surface)}"
    ".qlist li:last-child{border-bottom:none}"
    ".tags{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}"
    ".tags a{background:var(--tag-bg);border:1px solid var(--border);border-radius:999px;padding:6px 14px;"
    "font-size:13.5px;color:var(--ink-2);white-space:nowrap;max-width:100%;overflow:hidden;text-overflow:ellipsis;"
    "text-decoration:none;transition:border-color .16s ease,background .16s ease,color .16s ease}"
    ".tags a:hover{border-color:var(--brand-line);background:var(--brand-soft);color:var(--link);text-decoration:none}"
    ".meta{color:var(--muted);font-size:13.5px}"
    ".meta a,p a,.qlist li>a{text-decoration:underline}"
    ".qlist li>a{color:var(--text);font-weight:500;text-decoration-color:rgba(46,91,255,.32);text-underline-offset:4px}"
    ".qlist li>a:hover{color:var(--link);text-decoration-color:var(--link)}"
    "p a.cta,.crumb a,.tags a,.qjump a,.hdr a,.ftr a{text-decoration:none}"
    ".opt{display:block;margin:8px 0;padding:12px 16px;min-height:46px;border:1px solid var(--border);"
    "border-radius:12px;background:var(--surface);color:var(--text);text-decoration:none;"
    "transition:border-color .16s ease,background .16s ease}"
    ".opt b{color:var(--link);margin-right:6px}"
    "a.opt:hover,a.opt:active{text-decoration:none;border-color:var(--link);background:var(--brand-soft)}"
    ".ans{background:var(--ans-bg);border:1px solid var(--ans-line);border-radius:14px;padding:14px 18px;margin-top:14px}"
    ".cta{display:inline-flex;align-items:center;justify-content:center;background:var(--link);color:#fff!important;"
    "border-radius:999px;padding:11px 26px;font-size:14.5px;font-weight:500;margin:18px 0;"
    "transition:background .16s ease}"
    ".cta:hover{text-decoration:none;background:var(--brand-h)}"
    ".cta-w{display:flex;width:100%;text-align:center;padding:13px 22px}"
    ".pager{display:flex;gap:8px;justify-content:center;flex-wrap:wrap;margin:22px 0}"
    ".pager a,.pager span{padding:7px 14px;background:var(--bg-soft);border-radius:999px;"
    "border:1px solid var(--border);font-size:13.5px;color:var(--ink-2);text-decoration:none}"
    ".pager a:hover{border-color:var(--brand-line);color:var(--link)}"
    ".pager .gap{border:none;background:none;padding:7px 4px}"
    ".pager [aria-current]{background:var(--link);color:#fff;border-color:var(--link)}"
    "details summary{cursor:pointer;font-weight:600;list-style:none;display:flex;align-items:center;justify-content:space-between;gap:12px}"
    "details summary::-webkit-details-marker{display:none}"
    "details summary::after{content:'+';font-size:20px;font-weight:300;color:var(--muted)}"
    "details[open] summary::after{content:'×';color:var(--link)}"
    ".tldr{margin:14px 0 6px;padding:14px 18px;border-radius:14px;background:var(--brand-soft);"
    "border:1px solid var(--brand-line);color:var(--text);font-size:14.5px;line-height:1.72}"
    ".tldr strong{color:var(--link)}"
    ".tbl-wrap{overflow-x:auto;margin:12px 0;border:1px solid var(--border);border-radius:14px;background:var(--surface)}"
    ".tbl{width:100%;border-collapse:collapse;font-size:14px;line-height:1.58;min-width:560px}"
    ".tbl th,.tbl td{padding:11px 14px;text-align:left;vertical-align:top;border-bottom:1px solid var(--border)}"
    ".tbl thead th{background:var(--bg-soft);color:var(--text);font-weight:600;white-space:nowrap}"
    ".tbl tbody tr:last-child td{border-bottom:none}"
    ".tbl td a{font-weight:500}"
    ".step-list{margin:10px 0 0;padding-left:20px;display:flex;flex-direction:column;gap:10px}"
    ".step-list li{color:var(--ink-2)}.step-list b{color:var(--text)}"
    ".guide-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin:16px 0}"
    ".gcard{background:var(--bg-soft);border:1px solid var(--border);border-radius:18px;padding:22px 24px;"
    "display:flex;flex-direction:column;gap:8px;box-shadow:var(--shadow)}"
    ".gcard h2{margin:0;font-size:17.5px;line-height:1.45}.gcard p{margin:0;color:var(--ink-2);font-size:14.5px}"
    ".gcard .meta{margin-top:auto;padding-top:6px}"
    ".gstage{display:inline-flex;align-self:flex-start;padding:3px 10px;border-radius:999px;"
    "background:var(--brand-soft);color:var(--link);font-size:12px;font-weight:600}"
    ".ftr{margin-top:48px;border-top:1px solid var(--border);background:var(--bg-soft);color:var(--muted);font-size:13px}"
    ".ftr .wrap{padding-top:32px;padding-bottom:32px}"
    ".ftr-top{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;"
    "padding-bottom:20px;border-bottom:1px solid var(--border)}"
    ".ftr-brand{display:inline-flex;align-items:center;gap:8px;font-weight:600;color:var(--text)}"
    ".ftr-cols{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:24px;padding:24px 0;border-bottom:1px solid var(--border)}"
    ".fcol{display:flex;flex-direction:column;gap:8px;min-width:0}"
    ".fcol b{color:var(--text);font-size:13px;font-weight:600;margin-bottom:2px}"
    ".fcol a{color:var(--ink-2)}.fcol a:hover{color:var(--link);text-decoration:underline}"
    ".ftr-btm{padding-top:16px;display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}"
    ".ftr-links{display:flex;gap:16px;flex-wrap:wrap}.ftr-links a{color:var(--ink-2)}.ftr-links a:hover{color:var(--link);text-decoration:underline}"
    "@media(max-width:734px){.wrap{padding:16px}.hero-band{padding:20px 18px}.card{padding:18px 16px}"
    ".guide-grid{grid-template-columns:1fr}.gcard{padding:18px 16px}"
    ".ftr-cols{grid-template-columns:repeat(2,minmax(0,1fr));gap:20px 14px}"
    ".ftr-btm{flex-direction:column;align-items:flex-start}}"
    "@media print{:root{--bg:#fff;--bg-soft:#fff;--surface:#fff;--text:#000;--ink-2:#222;--muted:#444;--ans-bg:#fff}"
    ".hdr-cta,.hdr-s,.cta,.pager,.crumb,.tags,.ftr,.noprint{display:none!important}"
    ".hdr-nav,.qjump{display:none!important}"
    "body{background:#fff}.card,.hero-band{border:none;box-shadow:none;break-inside:avoid;padding:8px 0}"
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
    p_cur = canonical_path or "/tiku/"
    has_shenlun = bool(db.shenlun_questions(limit=1)["total"])
    nav_items = [
        ("官网", "/"),
        ("公开题库", "/tiku/"),
        ("真题卷", "/tiku/papers/"),
        *( [("申论", "/tiku/shenlun/")] if has_shenlun else [] ),
        ("每日一练", "/tiku/daily/"),
        ("备考指南", "/tiku/guide/"),
        ("考友热议", "/tiku/discuss/"),
    ]
    nav_html = []
    for label, href in nav_items:
        is_cur = (
            (href == "/tiku/papers/" and p_cur.startswith("/tiku/papers"))
            or (href == "/tiku/shenlun/" and p_cur.startswith("/tiku/shenlun"))
            or (href == "/tiku/daily/" and p_cur.startswith("/tiku/daily"))
            or (href == "/tiku/guide/" and p_cur.startswith("/tiku/guide"))
            or (href == "/tiku/discuss/" and p_cur.startswith("/tiku/discuss"))
            or (
                href == "/tiku/"
                and p_cur.startswith("/tiku/")
                and not any(
                    p_cur.startswith(x)
                    for x in ("/tiku/papers", "/tiku/shenlun", "/tiku/daily", "/tiku/guide", "/tiku/discuss")
                )
            )
        )
        cur_attr = ' aria-current="page"' if is_cur else ""
        nav_html.append(f'<a href="{href}"{cur_attr}>{label}</a>')
    return (
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"{BAIDU_ADAPT_META}"
        '<meta name="color-scheme" content="light dark">'
        '<meta name="theme-color" content="#ffffff" media="(prefers-color-scheme: light)">'
        '<meta name="theme-color" content="#0d111a" media="(prefers-color-scheme: dark)">'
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
        '<link rel="alternate" type="text/markdown" href="/llms-full.txt" title="LLM 完整公考知识索引">'
        f"{head_meta}"
        f"<style>{_CSS}</style>{ld}</head><body>"
        '<header class="hdr"><div class="wrap">'
        '<a class="brand" href="/" aria-label="答岸 首页">'
        '<img class="brand-logo" src="/lp-assets/logo.svg" width="28" height="23" alt="" aria-hidden="true">'
        '<img class="brand-wordmark" src="/lp-assets/daan-wordmark.svg" width="32" height="18" alt="答岸"></a>'
        f'<nav class="hdr-nav" aria-label="题库导航">{"".join(nav_html)}</nav>'
        '<form class="hdr-s" action="/tiku/search" method="get" role="search">'
        '<input name="q" type="search" placeholder="搜题目 / 考点 / 试卷" aria-label="搜索题库"></form>'
        '<a class="hdr-cta" href="/app/">去刷题</a></div></header>'
        f'<main class="wrap">{body}</main>'
        '<footer class="ftr"><div class="wrap">'
        '<div class="ftr-top">'
        f'<a class="ftr-brand" href="{_e(SITE_BASE)}/" aria-label="答岸 首页">'
        '<img class="brand-logo" src="/lp-assets/logo.svg" width="24" height="20" alt="" aria-hidden="true">'
        '<img class="brand-wordmark" src="/lp-assets/daan-wordmark.svg" width="30" height="17" alt="答岸"></a>'
        '<span>15.9万+ 去重行测题 · 3万+ 历年真题 · 电脑 / iPad 双栏与 Android 原生 App 全端同步</span></div>'
        '<div class="ftr-cols">'
        '<div class="fcol"><b>产品入口</b>'
        '<a href="/">官网首页</a>'
        '<a href="/app/">网页版（电脑 / 平板 / 手机）</a>'
        '<a href="https://github.com/wookat/daan/releases" rel="noopener">Android 原生 App</a>'
        '<a href="/tiku/papers/">历年真题卷库</a></div>'
        '<div class="fcol"><b>行测模块</b>'
        '<a href="/tiku/ziliao/">资料分析</a>'
        '<a href="/tiku/shuliang/">数量关系</a>'
        '<a href="/tiku/yanyu/">言语理解</a>'
        '<a href="/tiku/panduan/">判断推理</a>'
        '<a href="/tiku/changshi/">常识判断</a></div>'
        '<div class="fcol"><b>指南与社区</b>'
        '<a href="/tiku/guide/">备考指南与工具对比</a>'
        + ('<a href="/tiku/shenlun/">申论真题与素材</a>' if has_shenlun else "")
        + '<a href="/tiku/daily/">每日一练</a>'
        '<a href="/tiku/discuss/">考友热议</a>'
        '<a href="/tiku/search">题库搜索</a></div>'
        '<div class="fcol"><b>索引与支持</b>'
        '<a href="/llms.txt">AI 索引 (llms.txt)</a>'
        '<a href="/llms-full.txt">完整知识索引 (llms-full)</a>'
        '<a href="/sitemap.xml">站点地图</a>'
        '<a href="https://github.com/wookat/daan" rel="noopener">GitHub 开源仓库</a>'
        '<a href="mailto:support@zalize.com">联系我们</a></div>'
        '</div>'
        '<div class="ftr-btm">'
        '<span>© 2026 答岸（Daan）</span>'
        '<div class="ftr-links">'
        '<a href="https://career.zalize.com/privacy/" rel="noopener">隐私政策</a>'
        '<a href="https://career.zalize.com/terms/" rel="noopener">服务条款</a>'
        '</div></div></div></footer></body></html>'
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
        '<section class="hero-band">'
        + _crumb([("题库", "/tiku/"), ("页面不存在", None)])
        + f"<h1>{_e(msg)}</h1>"
        + "<p>你访问的页面不存在、已更新或已下架，可以从以下入口继续备考：</p>"
        + f"{cta_html}"
        + '<div class="qjump">'
        + '<a href="/tiku/">公开题库首页</a>'
        + '<a href="/tiku/papers/">历年真题卷</a>'
        + '<a href="/tiku/daily/">今日每日一练</a>'
        + '<a href="/">回到官网首页</a>'
        + "</div>"
        + '<a class="cta" href="/app/">打开答岸刷题 →</a>'
        + "</section>"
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
        "publisher": _org_ld(),
        "isPartOf": {"@type": "WebSite", "name": "答岸", "url": SITE_BASE + "/"},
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
    try:
        has_tier = "pool_tier" in db.table_cols(conn, "questions")
        if submodule:
            n = conn.execute(
                "SELECT COUNT(*) FROM questions WHERE module=? AND submodule=? AND disabled=0",
                (module, submodule),
            ).fetchone()[0]
            if has_tier:
                v = conn.execute(
                    "SELECT COUNT(*) FROM questions WHERE module=? AND submodule=? AND disabled=0 AND pool_tier='variant'",
                    (module, submodule),
                ).fetchone()[0]
                n = max(0, int(n) - int(v))
        else:
            n = conn.execute(
                "SELECT COUNT(*) FROM questions WHERE module=? AND disabled=0",
                (module,),
            ).fetchone()[0]
            if has_tier:
                v = conn.execute(
                    "SELECT COUNT(*) FROM questions WHERE module=? AND disabled=0 AND pool_tier='variant'",
                    (module,),
                ).fetchone()[0]
                n = max(0, int(n) - int(v))
    finally:
        conn.close()
    return int(n)


def _list_questions(module: str, submodule: str | None, page: int) -> list:
    conn = db.get_conn()
    try:
        cond = "module=? AND disabled=0"
        if "pool_tier" in db.table_cols(conn, "questions"):
            cond += " AND COALESCE(pool_tier,'main')!='variant'"
        args: list = [module]
        if submodule:
            cond += " AND submodule=?"
            args.append(submodule)
        rows = conn.execute(
            f"SELECT id, question, submodule, is_real, exam_year, exam_region FROM questions "
            f"WHERE {cond} ORDER BY id LIMIT ? OFFSET ?",
            args + [PAGE_SIZE, (page - 1) * PAGE_SIZE],
        ).fetchall()
    finally:
        conn.close()
    return rows

