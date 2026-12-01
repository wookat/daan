"""模块/子题型兜底路由：必须最后注册，避免吞掉具体路径。"""
from urllib.parse import quote

from fastapi import HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

from app import db
from app.services import taxonomy
from .common import _EMPTY_MODULE_OUTLET, SITE_BASE, _collection_ld, _count_questions, _crumb, _e, _list_questions, _module_name, _not_found, _page, _pager, _pager_links, _q_items, _sub_path, _topic_path, _year_path, root_router, router
from .shenlun import _render_shenlun_qtype, _tiku_shenlun


@router.get("/{module}/", response_class=HTMLResponse, include_in_schema=False)
def tiku_module(module: str, page: int = 1):
    name = _module_name(module)
    if not name:
        return _not_found("模块不存在")
    page = max(1, page)
    if module == "shenlun":
        return _tiku_shenlun(page)
    total = _count_questions(module)
    if not total:
        outlet = _EMPTY_MODULE_OUTLET.get(module, "")
        return _not_found("该模块暂无题目", outlet)
    rows = _list_questions(module, None, page)
    if not rows and page > 1:
        return _not_found("页码超出范围")
    subs = db.submodule_counts(module)
    sub_links = "".join(
        f'<a href="{_e(_sub_path(module, s["submodule"]))}">{_e(s["submodule"])}（{s["n"]}）</a>' for s in subs
    )
    t3counts = db.tag3_counts()
    topic_links = "".join(
        f'<a href="{_e(_topic_path(t["code"]))}">{_e(t["name"])}（{t3counts[t["code"]]}）</a>'
        for m in taxonomy.tree()["modules"]
        if m["key"] == module
        for g in m["groups"]
        for t in g["topics"]
        if t3counts.get(t["code"])
    )
    year_links = "".join(
        f'<a href="{_e(_year_path(y, module))}">{y}年（{n}）</a>'
        for (y, mk), (n, _mu) in sorted(db.year_module_counts().items(), reverse=True)
        if mk == module
    )
    body = (
        '<section class="hero-band">'
        + _crumb([("题库", "/tiku/"), (name, None)])
        + f'<h1><span class="mdot" style="background:var(--mod-{_e(module)});margin-right:8px;vertical-align:middle"></span>{_e(name)}题库（{total} 题）</h1>'
        + f'<p class="meta">收录 {_e(name)} 模块 {total} 道真题与专项练习，按题型、三级考点与年份整理，支持电脑 / iPad 双栏免费刷题</p>'
        + f'<a class="cta" href="{_e(SITE_BASE)}/app/#/pages/practice/practice?module={quote(module)}&amp;source=seo">进入主站刷{_e(name)} →</a>'
        + "</section>"
        + (f'<div class="card"><h2>按题型刷题</h2><div class="tags">{sub_links}</div></div>' if sub_links else "")
        + (f'<div class="card"><h2>按考点刷题</h2><div class="tags">{topic_links}</div></div>' if topic_links else "")
        + (f'<div class="card"><h2>按年份刷真题</h2><div class="tags">{year_links}</div></div>' if year_links else "")
        + '<div class="card">'
        + _q_items(rows)
        + "</div>"
        + _pager(f"/tiku/{module}/", page, total)
    )
    suffix = f"（第{page}页）" if page > 1 else ""
    page_path = f"/tiku/{module}/" + (f"?page={page}" if page > 1 else "")
    prev_p, next_p = _pager_links(f"/tiku/{module}/", page, total)
    return _page(
        f"{name}题库{suffix}_行测{name}真题及答案解析_答岸",
        f"{name}题库共 {total} 题（含历年真题），按题型分类，附答案与花生十三方法解析，支持在线刷题。{suffix}",
        page_path,
        body,
        _collection_ld(
            f"{name}题库",
            f"{name}题库共 {total} 题（含历年真题），按题型分类，附答案与解析。",
            page_path,
            [("题库", "/tiku/"), (name, f"/tiku/{module}/")],
        ),
        prev_path=prev_p,
        next_path=next_p,
    )


@router.get("/{module}/{submodule}/", response_class=HTMLResponse, include_in_schema=False)
def tiku_submodule(module: str, submodule: str, page: int = 1):
    name = _module_name(module)
    if not name:
        return _not_found("模块不存在")
    page = max(1, page)
    if module == "shenlun":
        try:
            return HTMLResponse(_render_shenlun_qtype(submodule, page))
        except HTTPException as e:
            return _not_found(e.detail)
    total = _count_questions(module, submodule)
    if not total:
        return _not_found("题型不存在")
    rows = _list_questions(module, submodule, page)
    if not rows and page > 1:
        return _not_found("页码超出范围")
    t3counts = db.tag3_counts()
    cand_topics = [
        t for t in taxonomy.candidate_topics(module, submodule) if t3counts.get(t["code"], 0) > 0
    ]
    topic_html = "".join(
        f'<li><a href="{_e(_topic_path(t["code"]))}">{_e(t["name"])}（{t3counts[t["code"]]} 题）</a>'
        + (f'<div class="meta">{_e((t.get("usage") or t.get("desc") or "")[:90])}</div>' if (t.get("usage") or t.get("desc")) else "")
        + "</li>"
        for t in cand_topics[:10]
    )
    sibling_subs = "".join(
        f'<a href="{_e(_sub_path(module, s["submodule"]))}">{_e(s["submodule"])}（{s["n"]}）</a>'
        for s in db.submodule_counts(module)
        if s["submodule"] != submodule
    )
    year_items = [
        item for item in sorted(db.year_module_counts().items(), reverse=True) if item[0][1] == module
    ][:8]
    year_links = "".join(
        f'<a href="{_e(_year_path(y, module))}">{y}年{_e(name)}（{n}）</a>'
        for (y, _mk), (n, _mu) in year_items
    )
    body = (
        '<section class="hero-band">'
        + _crumb([("题库", "/tiku/"), (name, f"/tiku/{module}/"), (submodule, None)])
        + f'<h1><span class="mdot" style="background:var(--mod-{_e(module)});margin-right:8px;vertical-align:middle"></span>{_e(name)}·{_e(submodule)}题库（{total} 题）</h1>'
        + f'<p class="meta">{_e(name)} · {_e(submodule)} 专项题库，附答案解析与花生十三速解思路，免注册打开即练</p>'
        + f'<a class="cta" href="{_e(SITE_BASE)}/app/#/pages/practice/practice?module={quote(module)}&amp;submodule={quote(submodule)}&amp;source=seo">进入主站刷{_e(submodule)} →</a>'
        + "</section>"
        + (f'<div class="card"><h2>本题型高频考点</h2><ul class="qlist">{topic_html}</ul></div>' if topic_html else "")
        + '<div class="card">'
        + _q_items(rows)
        + "</div>"
        + _pager(_sub_path(module, submodule), page, total)
        + (f'<div class="card"><h2>同模块其他题型</h2><div class="tags">{sibling_subs}</div></div>' if sibling_subs else "")
        + (f'<div class="card"><h2>按年份刷{_e(name)}真题</h2><div class="tags">{year_links}</div></div>' if year_links else "")
    )
    suffix = f"（第{page}页）" if page > 1 else ""
    page_path = _sub_path(module, submodule) + (f"?page={page}" if page > 1 else "")
    prev_p, next_p = _pager_links(_sub_path(module, submodule), page, total)
    return _page(
        f"{submodule}题库{suffix}_{name}{submodule}真题及答案解析_答岸",
        f"{name}{submodule}专项题库共 {total} 题（含历年真题），附答案与解析，在线刷题提升正确率。{suffix}",
        page_path,
        body,
        _collection_ld(
            f"{name}·{submodule}题库",
            f"{name}{submodule}专项题库共 {total} 题（含历年真题），附答案与解析。",
            page_path,
            [("题库", "/tiku/"), (name, f"/tiku/{module}/"), (submodule, _sub_path(module, submodule))],
        ),
        prev_path=prev_p,
        next_path=next_p,
    )


@root_router.get("/tiku", include_in_schema=False)
def tiku_index_noslash():
    return RedirectResponse("/tiku/", status_code=301)


@router.get("/{module}", include_in_schema=False)
def tiku_module_noslash(module: str):
    if not _module_name(module):
        return _not_found("模块不存在")
    return RedirectResponse(f"/tiku/{quote(module)}/", status_code=301)


@router.get("/{module}/{submodule}", include_in_schema=False)
def tiku_submodule_noslash(module: str, submodule: str):
    if not _module_name(module):
        return _not_found("模块不存在")
    if module == "shenlun" and not dict(db.shenlun_qtype_counts()).get(submodule):
        return _not_found("题型不存在")
    return RedirectResponse(_sub_path(module, submodule), status_code=301)


# ---------- sitemap / robots ----------
