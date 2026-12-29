"""申论 SSR 页族：hub、年份、题型、套卷详情、单题落地页。"""
import json
from urllib.parse import quote

from fastapi import HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

from app import db
from .common import _EMPTY_MODULE_OUTLET, PAGE_SIZE, SITE_BASE, _breadcrumb_ld, _collection_ld, _crumb, _e, _guide_path, _not_found, _org_ld, _page, _pager, _pager_links, _shenlun_paper_path, _shenlun_sucai_path, _sub_path, _url, _year_path, router

_QTYPE_TIPS = {
    "归纳概括": "紧扣给定资料逐段提炼关键词，分条总括、忠于原文，按点给分",
    "概括归纳": "紧扣给定资料逐段提炼关键词，分条总括、忠于原文，按点给分",
    "综合分析": "亮明观点（本质/态度）→ 多维原因/影响拆解 → 对策落脚，逻辑闭环",
    "提出对策": "先定问题主体与根源，再给可落地、分主体的具体举措，切忌空喊口号",
    "贯彻执行": "先定公文格式（标题/称谓/落款）与身份立场，再按「背景→主体→呼吁」成文",
    "大作文": "紧扣题干立意与材料核心案例，总分总三段式分论点展开，避免脱离材料自说自话",
}


def _shenlun_q_path(qid: int) -> str:
    return f"/tiku/shenlun/q/{qid}"


def _parse_rubric(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    if not raw or not isinstance(raw, str):
        return {}
    try:
        v = json.loads(raw)
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def _rubrics_by_ids(qids: list[int]) -> dict[int, dict]:
    if not qids:
        return {}
    conn = db.get_conn()
    try:
        if "rubric_json" not in db.table_cols(conn, "shenlun_questions"):
            return {}
        ph = ",".join("?" * len(qids))
        rows = conn.execute(
            f"SELECT id, rubric_json FROM shenlun_questions WHERE id IN ({ph})",
            qids,
        ).fetchall()
        return {r["id"]: _parse_rubric(r["rubric_json"]) for r in rows}
    finally:
        conn.close()


def _format_material_ref(ref) -> str:
    s = str(ref or "").strip()
    if not s:
        return ""
    return s if ("资料" in s or "材料" in s) else f"给定资料{s}"


def _rubric_summary(rubric: dict) -> dict:
    """从 rubric_json 提取用于 SSR 卡片与 JSON-LD keywords 的结构化摘要。"""
    if not rubric:
        return {"parts": [], "tags": [], "keywords": [], "points": []}
    parts: list[str] = []
    keywords: list[str] = []
    ms = rubric.get("max_score")
    if isinstance(ms, (int, float)) and not isinstance(ms, bool) and ms > 0:
        ms_s = str(int(ms)) if float(ms).is_integer() else f"{float(ms):.1f}"
        parts.append(f"满分 {ms_s} 分")
    wmin = rubric.get("word_min") or 0
    wmax = rubric.get("word_max") or 0
    if wmin and wmax:
        parts.append(f"字数 {int(wmin)}–{int(wmax)} 字")
    elif wmax:
        parts.append(f"不超过 {int(wmax)} 字")
    elif wmin:
        parts.append(f"不少于 {int(wmin)} 字")
    mrefs = [_format_material_ref(x) for x in (rubric.get("material_refs") or []) if str(x or "").strip()]
    if mrefs:
        parts.append("依据" + "、".join(mrefs))
    doc_type = str(rubric.get("doc_type") or "").strip()
    if doc_type:
        parts.append(f"文种：{doc_type}")
        keywords.append(doc_type)
    points = rubric.get("points") or []
    if isinstance(points, list) and points:
        parts.append(f"采分点 {len(points)} 项")
    tags = [str(t).strip() for t in (rubric.get("topic_tags") or []) if str(t or "").strip()]
    keywords.extend(tags)
    return {"parts": parts, "tags": tags, "keywords": keywords, "points": points if isinstance(points, list) else []}


def _rubric_html(info: dict) -> str:
    parts = info.get("parts") or []
    tags = info.get("tags") or []
    bits = []
    if parts:
        bits.append(f'<p class="meta">{" · ".join(_e(p) for p in parts)}</p>')
    if tags:
        bits.append(
            '<div class="tags">'
            + "".join(f'<span class="gstage">{_e(t)}</span>' for t in tags[:8])
            + "</div>"
        )
    return "".join(bits)


def _shenlun_q_items(items) -> str:
    lis = []
    for it in items:
        text = (it["question"] or "").strip().replace("\n", " ")
        if len(text) > 80:
            text = text[:80] + "…"
        meta = " · ".join(
            s for s in (
                f'{it["exam_year"]}年' if it["exam_year"] else "",
                it["exam_region"] or "",
                it["qtype"] or "",
            ) if s
        )
        paper_link = (
            f'<a href="{_e(_shenlun_paper_path(it["paper"]))}">{_e(it["paper"])}</a> '
            if it["paper"] else ""
        )
        lis.append(
            f'<li><span class="meta">【{_e(meta)}】</span>{paper_link}'
            f'<a href="{_e(_shenlun_q_path(it["id"]))}">{_e(text)}</a> '
            f'<a href="/app/#/pkgA/shenlun/shenlun?id={it["id"]}">去作答 →</a></li>'
        )
    return "".join(lis)


def _render_shenlun_paper(paper: str) -> str:
    """申论按套卷详情页：给定资料一次呈现 + 全部小题与参考解析（含 rubric_json 结构化元数据）；未知套卷回落 404。"""
    items = db.shenlun_paper_questions(paper)
    if not items:
        raise HTTPException(404, "套卷不存在")
    first = items[0]
    rubrics = _rubrics_by_ids([q["id"] for q in items])
    rinfo_by_id = {q["id"]: _rubric_summary(rubrics.get(q["id"]) or {}) for q in items}
    material_html = _e((first["material"] or "").strip()).replace("\n", "<br>")
    q_cards = "".join(
        f'<div class="card" id="q{i}"><h2>第{i}题{(" · " + _e(q["qtype"])) if q["qtype"] else ""}</h2>'
        + _rubric_html(rinfo_by_id[q["id"]])
        + f'<p>{_e((q["question"] or "").strip()).replace(chr(10), "<br>")}</p>'
        + (
            '<details class="ans"><summary>参考解析</summary>'
            f'<p>{_e((q["reference"] or "").strip()).replace(chr(10), "<br>")}</p></details>'
            if (q["reference"] or "").strip() else ""
        )
        + f'<p><a href="{_e(_shenlun_q_path(q["id"]))}">单题详情与采分要点</a> · '
        + f'<a href="/app/#/pkgA/shenlun/shenlun?id={q["id"]}">去作答本题 →</a></p></div>'
        for i, q in enumerate(items, 1)
    )
    qtype_list = list(dict.fromkeys(q["qtype"] for q in items if q["qtype"]))
    qtype_summary = "、".join(qtype_list) if qtype_list else "综合申论小题"
    overview_rows = "".join(
        f'<tr><td><a href="#q{i}">第 {i} 题</a></td>'
        f'<td>{_e(q["qtype"] or "申论小题")}</td>'
        f'<td>{_e(((q["question"] or "").strip().replace(chr(10), " "))[:56])}{"…" if len((q["question"] or "").strip()) > 56 else ""}'
        + (f'<div class="meta">{" · ".join(_e(p) for p in rinfo_by_id[q["id"]]["parts"])}</div>' if rinfo_by_id[q["id"]]["parts"] else "")
        + "</td>"
        f'<td><a href="{_e(_shenlun_q_path(q["id"]))}">详情</a> · <a href="/app/#/pkgA/shenlun/shenlun?id={q["id"]}">在线作答</a></td></tr>'
        for i, q in enumerate(items, 1)
    )
    overview_table = (
        '<section class="card"><h2>本卷小题速览与采分结构</h2>'
        '<div class="tbl-wrap"><table class="tbl"><thead><tr>'
        '<th>题号</th><th>题型</th><th>题干与作答要求摘要</th><th>快捷入口</th>'
        f'</tr></thead><tbody>{overview_rows}</tbody></table></div>'
        f'<p class="meta">不会抓采分点？查看<a href="{_e(_guide_path("shenlun-ai"))}">申论五大题型采分点与 AI 批改指南 →</a></p></section>'
    )
    other_papers = [pc for pc in db.shenlun_paper_counts() if pc[0] != paper]
    other_papers.sort(key=lambda pc: (pc[1] != first["exam_year"], -(pc[1] or 0)))
    others = "".join(
        f'<a href="{_e(_shenlun_paper_path(p))}">{_e(p)}（{n}）</a>'
        for p, _y, _rg, n in other_papers[:12]
    )
    meta = " · ".join(
        s for s in (
            f'{first["exam_year"]}年' if first["exam_year"] else "",
            first["exam_region"] or "",
        ) if s
    )
    all_keywords: list[str] = []
    for k in [*qtype_list, *(kw for q in items for kw in rinfo_by_id[q["id"]]["keywords"])]:
        if k and k not in all_keywords:
            all_keywords.append(k)
    body = (
        '<section class="hero-band">'
        + _crumb([("题库", "/tiku/"), ("申论", "/tiku/shenlun/"), (paper, None)])
        + f'<h1><span class="mdot" style="background:var(--mod-shenlun);margin-right:8px;vertical-align:middle"></span>{_e(paper)}申论真题（{len(items)} 题）</h1>'
        + f'<p class="meta">{_e(meta)} · 给定资料 + {len(items)} 道小题，附参考解析，支持电脑 / iPad 网页版与 App 在线作答</p>'
        + f'<div class="tldr"><strong>试卷核心概览：</strong>{_e(paper)}共收录 {len(items)} 道申论真题，涵盖 {_e(qtype_summary)}。'
        + '本页已整理完整给定资料与逐题参考解析，可直接点击下方小题锚点定位，或在答岸申论专区免费提交作答获取 AI 逐条采分点批改。</div>'
        + f'<a class="cta" href="/app/#/pkgA/shenlun/shenlun?paper={quote(paper)}">进入申论专区在线作答本套真题 →</a>'
        + "</section>"
        + overview_table
        + f'<div class="card"><h2>给定资料</h2><p>{material_html}</p></div>'
        + q_cards
        + (f'<div class="card"><h2>其他套卷申论真题</h2><div class="tags">{others}</div></div>' if others else "")
    )
    paper_ld = _collection_ld(
        f"{paper}申论真题",
        f"{paper}申论真题 {len(items)} 题，含给定资料与参考解析。",
        _shenlun_paper_path(paper),
        [("题库", "/tiku/"), ("申论", "/tiku/shenlun/"), (paper, _shenlun_paper_path(paper))],
    )
    paper_ld["educationalLevel"] = "公务员考试"
    paper_ld["numberOfItems"] = len(items)
    if all_keywords:
        paper_ld["keywords"] = all_keywords
    paper_ld["mainEntity"] = {
        "@type": "ItemList",
        "numberOfItems": len(items),
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": i,
                "name": f'第{i}题 {q["qtype"] or ""}：{(q["question"] or "").strip()[:48]}',
                "url": _url(_shenlun_q_path(q["id"])),
            }
            for i, q in enumerate(items, 1)
        ],
    }
    return _page(
        f"{paper}申论真题_给定资料与参考解析_答岸",
        f"{paper}申论真题共 {len(items)} 题（含{qtype_summary}），附完整给定资料与逐题参考解析，支持电脑/iPad 在线作答与 AI 采分点批改。",
        _shenlun_paper_path(paper),
        body,
        paper_ld,
    )


def _render_shenlun_question(qid: int) -> str:
    """申论单题 SSR 落地页：完整材料、题干、rubric 结构化要求与参考采分要点，附 LearningResource JSON-LD。"""
    q = db.shenlun_question(qid)
    if not q:
        raise HTTPException(404, "申论题目不存在")
    rubric = q.get("rubric") or _parse_rubric(q.get("rubric_json"))
    rinfo = _rubric_summary(rubric)
    paper = (q.get("paper") or "").strip()
    qtype = (q.get("qtype") or "").strip()
    stem = (q.get("question") or "").strip()
    material = (q.get("material") or "").strip()
    reference = (q.get("reference") or "").strip()
    short_stem = stem.replace("\n", " ")[:48] + ("…" if len(stem) > 48 else "")
    title_prefix = " · ".join(s for s in (paper, qtype) if s) or f"申论真题 #{qid}"
    meta = " · ".join(
        s for s in (
            f'{q["exam_year"]}年' if q.get("exam_year") else "",
            q.get("exam_region") or "",
            qtype,
        ) if s
    )
    crumbs: list[tuple[str, str | None]] = [("题库", "/tiku/"), ("申论", "/tiku/shenlun/")]
    if paper:
        crumbs.append((paper, _shenlun_paper_path(paper)))
    crumbs.append((f"申论真题 #{qid}", None))

    points_html = ""
    pts = rinfo.get("points") or []
    if pts:
        pt_lis = []
        for p in pts:
            if isinstance(p, dict):
                cat = str(p.get("category") or p.get("dimension") or "").strip()
                txt = str(p.get("summary") or p.get("text") or p.get("point") or "").strip()
                sc = p.get("score")
                sc_s = f"（{sc}分）" if isinstance(sc, (int, float)) and sc > 0 else ""
                label = f"<b>{_e(cat)}</b>：" if cat else ""
                if txt or cat:
                    pt_lis.append(f"<li>{label}{_e(txt)}{_e(sc_s)}</li>")
            elif str(p or "").strip():
                pt_lis.append(f"<li>{_e(str(p).strip())}</li>")
        if pt_lis:
            points_html = (
                '<section class="card"><h2>参考采分要点（'
                f'{len(pt_lis)} 项）</h2><ol class="step-list">{"".join(pt_lis)}</ol></section>'
            )

    ref_html = (
        '<section class="card"><details class="ans" open><summary>参考解析与范例答案</summary>'
        f'<p>{_e(reference).replace(chr(10), "<br>")}</p></details></section>'
        if reference
        else ""
    )
    mat_html = (
        f'<section class="card"><h2>给定资料</h2><p>{_e(material).replace(chr(10), "<br>")}</p></section>'
        if material
        else ""
    )
    paper_back = (
        f'<p class="meta">所属套卷：<a href="{_e(_shenlun_paper_path(paper))}">{_e(paper)} 完整真题 →</a></p>'
        if paper
        else ""
    )
    body = (
        '<section class="hero-band">'
        + _crumb(crumbs)
        + f'<h1><span class="mdot" style="background:var(--mod-shenlun);margin-right:8px;vertical-align:middle"></span>{_e(title_prefix)}</h1>'
        + (f'<p class="meta">{_e(meta)}</p>' if meta else "")
        + _rubric_html(rinfo)
        + paper_back
        + f'<a class="cta" href="/app/#/pkgA/shenlun/shenlun?id={qid}">进入申论专区在线作答与 AI 逐句批改 →</a>'
        + "</section>"
        + f'<section class="card"><h2>作答要求</h2><p>{_e(stem).replace(chr(10), "<br>")}</p></section>'
        + mat_html
        + points_html
        + ref_html
    )
    keywords = list(dict.fromkeys([k for k in [qtype, paper, *rinfo["keywords"]] if k]))
    path = _shenlun_q_path(qid)
    lr_ld: dict = {
        "@context": "https://schema.org",
        "@type": "LearningResource",
        "name": f"{title_prefix}：{short_stem}",
        "description": f"{title_prefix}申论真题，含给定资料、作答要求与参考采分要点，支持在线作答与 AI 批改。",
        "url": _url(path),
        "inLanguage": "zh-CN",
        "isAccessibleForFree": True,
        "educationalLevel": "公务员考试",
        "learningResourceType": qtype or "申论真题",
        "publisher": _org_ld(),
        "isPartOf": {"@type": "WebSite", "name": "答岸", "url": SITE_BASE + "/"},
    }
    if keywords:
        lr_ld["keywords"] = keywords
    ld_crumbs = [(n, h if h else path) for n, h in crumbs]
    return _page(
        f"{title_prefix}_{short_stem}_申论真题及参考解析_答岸",
        f"{title_prefix}申论真题：{short_stem}。附完整给定资料、采分要点与参考解析，支持在线作答与 AI 逐句红笔批注。",
        path,
        body,
        [lr_ld, _breadcrumb_ld(ld_crumbs)],
    )


@router.get("/shenlun/q/{qid}/", include_in_schema=False)
def tiku_shenlun_question_slash(qid: int):
    if not db.shenlun_question(qid):
        return _not_found("申论题目不存在")
    return RedirectResponse(_shenlun_q_path(qid), status_code=301)


@router.get("/shenlun/q/{qid}", response_class=HTMLResponse, include_in_schema=False)
def tiku_shenlun_question(qid: int):
    try:
        return HTMLResponse(_render_shenlun_question(qid))
    except HTTPException as e:
        return _not_found(e.detail)


def _render_shenlun_year(year: int, page: int) -> str:
    """申论按年份真题页：与行测 /y/{year}/{module}/ 同 URL 家族；该年份无语料回落 404。"""
    counts = db.shenlun_year_counts()
    total = dict(counts).get(year, 0)
    if not total:
        raise HTTPException(404, "页面不存在")
    res = db.shenlun_questions(year=year, limit=PAGE_SIZE, offset=(page - 1) * PAGE_SIZE)
    items = res["items"]
    if not items and page > 1:
        raise HTTPException(404, "页码超出范围")
    other_years = "".join(
        f'<a href="{_e(_year_path(y, "shenlun"))}">{y}年（{n}）</a>'
        for y, n in counts if y != year
    )
    body = (
        '<section class="hero-band">'
        + _crumb([("题库", "/tiku/"), ("申论", "/tiku/shenlun/"), (f"{year}年真题", None)])
        + f'<h1><span class="mdot" style="background:var(--mod-shenlun);margin-right:8px;vertical-align:middle"></span>{year}年申论真题（{total} 题）</h1>'
        + f'<p class="meta">{year}年国考/省考申论真题（概括、对策、公文、大作文等题型），附参考解析与在线批改</p>'
        + f'<a class="cta" href="/app/#/pkgA/shenlun/shenlun?year={year}">进入申论专区在线作答{year}年申论真题 →</a>'
        + "</section>"
        + '<div class="card"><ul class="qlist">'
        + _shenlun_q_items(items)
        + "</ul></div>"
        + _pager(_year_path(year, "shenlun"), page, total)
        + (f'<div class="card"><h2>其他年份申论真题</h2><div class="tags">{other_years}</div></div>' if other_years else "")
    )
    suffix = f"（第{page}页）" if page > 1 else ""
    page_path = _year_path(year, "shenlun") + (f"?page={page}" if page > 1 else "")
    prev_p, next_p = _pager_links(_year_path(year, "shenlun"), page, total)
    return _page(
        f"{year}年申论真题{suffix}_{year}年公务员考试申论真题及参考解析_答岸",
        f"{year}年公务员考试申论真题共 {total} 题，覆盖概括、对策、公文、大作文等题型，附参考解析，可在线作答。{suffix}",
        page_path,
        body,
        _collection_ld(
            f"{year}年申论真题",
            f"{year}年公务员考试申论真题 {total} 题，附参考解析。",
            page_path,
            [("题库", "/tiku/"), ("申论", "/tiku/shenlun/"), (f"{year}年真题", _year_path(year, "shenlun"))],
        ),
        prev_path=prev_p,
        next_path=next_p,
    )


def _render_shenlun_qtype(qtype: str, page: int) -> str:
    """申论按题型真题页：与行测 /tiku/{module}/{子题型}/ 同 URL 家族；未知题型/清空回落 404。"""
    counts = db.shenlun_qtype_counts()
    total = dict(counts).get(qtype, 0)
    if not total:
        raise HTTPException(404, "题型不存在")
    res = db.shenlun_questions(qtype=qtype, limit=PAGE_SIZE, offset=(page - 1) * PAGE_SIZE)
    items = res["items"]
    if not items and page > 1:
        raise HTTPException(404, "页码超出范围")
    other_types = "".join(
        f'<a href="{_e(_sub_path("shenlun", t))}">{_e(t)}（{n}）</a>'
        for t, n in counts if t != qtype
    )
    body = (
        '<section class="hero-band">'
        + _crumb([("题库", "/tiku/"), ("申论", "/tiku/shenlun/"), (qtype, None)])
        + f'<h1><span class="mdot" style="background:var(--mod-shenlun);margin-right:8px;vertical-align:middle"></span>申论·{_e(qtype)}真题（{total} 题）</h1>'
        + f'<p class="meta">历年国考/省考申论{_e(qtype)}题型真题，附参考解析与 AI 采分点批改</p>'
        + f'<a class="cta" href="/app/#/pkgA/shenlun/shenlun?qtype={quote(qtype)}">进入申论专区在线作答{_e(qtype)}真题 →</a>'
        + "</section>"
        + '<div class="card"><ul class="qlist">'
        + _shenlun_q_items(items)
        + "</ul></div>"
        + _pager(_sub_path("shenlun", qtype), page, total)
        + (f'<div class="card"><h2>其他题型申论真题</h2><div class="tags">{other_types}</div></div>' if other_types else "")
    )
    suffix = f"（第{page}页）" if page > 1 else ""
    page_path = _sub_path("shenlun", qtype) + (f"?page={page}" if page > 1 else "")
    prev_p, next_p = _pager_links(_sub_path("shenlun", qtype), page, total)
    return _page(
        f"申论{qtype}真题{suffix}_历年申论{qtype}题型真题及参考解析_答岸",
        f"申论{qtype}题型真题共 {total} 题，附参考解析，可在线作答。{suffix}",
        page_path,
        body,
        _collection_ld(
            f"申论·{qtype}真题",
            f"历年申论{qtype}题型真题 {total} 题，附参考解析。",
            page_path,
            [("题库", "/tiku/"), ("申论", "/tiku/shenlun/"), (qtype, _sub_path("shenlun", qtype))],
        ),
        prev_path=prev_p,
        next_path=next_p,
    )


def _render_shenlun_sucai(mtype: str) -> str:
    """申论素材按类型聚合页：正文与出处一次呈现；未知/清空类型回落 404。"""
    items = db.shenlun_materials_by_type(mtype)
    if not items:
        raise HTTPException(404, "素材类型不存在")
    cards = []
    topic = None
    for m in items:
        if m["topic"] != topic:
            topic = m["topic"]
            cards.append(f"<h2>{_e(topic or '其他')}</h2>")
        content = _e((m["content"] or "").strip()).replace("\n", "<br>")
        source = (m["source"] or "").strip()
        cards.append(
            f'<div class="card"><p>{content}</p>'
            + (f'<p class="meta">出处：{_e(source)}</p>' if source else "")
            + f'<p><a href="/app/#/pkgA/shenlun/shenlun?tab=m&amp;mid={m["id"]}&amp;mtype={quote(mtype)}">在申论专区查看/收藏 →</a></p></div>'
        )
    others = "".join(
        f'<a href="{_e(_shenlun_sucai_path(t))}">{_e(t)}（{n} 条）</a>'
        for t, n in db.shenlun_material_type_counts() if t != mtype
    )
    body = (
        '<section class="hero-band">'
        + _crumb([("题库", "/tiku/"), ("申论", "/tiku/shenlun/"), (f"{mtype}素材", None)])
        + f'<h1><span class="mdot" style="background:var(--mod-shenlun);margin-right:8px;vertical-align:middle"></span>申论写作素材·{_e(mtype)}（{len(items)} 条）</h1>'
        + f'<p class="meta">申论{_e(mtype)}写作素材，按主题归类并附权威出处，可在答岸申论专区浏览、收藏与分享</p>'
        + f'<a class="cta" href="/app/#/pkgA/shenlun/shenlun?tab=m&amp;mtype={quote(mtype)}">进入申论专区浏览{_e(mtype)}素材 →</a>'
        + "</section>"
        + "".join(cards)
        + (f'<div class="card"><h2>其他类型写作素材</h2><div class="tags">{others}</div></div>' if others else "")
    )
    return _page(
        f"申论{mtype}写作素材（{len(items)} 条）_申论素材库_答岸",
        f"申论{mtype}写作素材共 {len(items)} 条，按主题归类并附权威出处，可在 App 申论专区浏览、收藏与分享。",
        _shenlun_sucai_path(mtype),
        body,
        _collection_ld(
            f"申论写作素材·{mtype}",
            f"申论{mtype}写作素材 {len(items)} 条，按主题归类并附权威出处。",
            _shenlun_sucai_path(mtype),
            [("题库", "/tiku/"), ("申论", "/tiku/shenlun/"), (f"{mtype}素材", _shenlun_sucai_path(mtype))],
        ),
    )


@router.get("/shenlun/sucai/{mtype}", include_in_schema=False)
def tiku_shenlun_sucai_noslash(mtype: str):
    if not db.shenlun_materials_by_type(mtype):
        return _not_found("素材类型不存在")
    return RedirectResponse(_shenlun_sucai_path(mtype), status_code=301)


@router.get("/shenlun/sucai/{mtype}/", response_class=HTMLResponse, include_in_schema=False)
def tiku_shenlun_sucai(mtype: str):
    try:
        return HTMLResponse(_render_shenlun_sucai(mtype))
    except HTTPException as e:
        return _not_found(e.detail)


@router.get("/shenlun/p/{paper}", include_in_schema=False)
def tiku_shenlun_paper_noslash(paper: str):
    if not db.shenlun_paper_questions(paper):
        return _not_found("套卷不存在")
    return RedirectResponse(_shenlun_paper_path(paper), status_code=301)


@router.get("/shenlun/p/{paper}/", response_class=HTMLResponse, include_in_schema=False)
def tiku_shenlun_paper(paper: str):
    try:
        return HTMLResponse(_render_shenlun_paper(paper))
    except HTTPException as e:
        return _not_found(e.detail)


def _tiku_shenlun(page: int):
    """申论真题 hub：以 shenlun_questions 真实语料呈现；语料清空时回落品牌 404。"""
    res = db.shenlun_questions(limit=PAGE_SIZE, offset=(page - 1) * PAGE_SIZE)
    total = res["total"]
    if not total:
        return _not_found("该模块暂无题目", _EMPTY_MODULE_OUTLET.get("shenlun", ""))
    items = res["items"]
    if not items and page > 1:
        return _not_found("页码超出范围")
    filters = db.shenlun_filters()
    year_chips = "".join(
        f'<a href="{_e(_year_path(y, "shenlun"))}">{y}年（{n}）</a>'
        for y, n in db.shenlun_year_counts()
    )
    region_chips = "".join(
        f'<a href="/app/#/pkgA/shenlun/shenlun?region={quote(r)}">{_e(r)}</a>'
        for r in filters["regions"][:12]
    )
    qtypes_all = db.shenlun_qtype_counts()
    qtype_chips = "".join(
        f'<a href="{_e(_sub_path("shenlun", t))}">{_e(t)}（{n}）</a>'
        for t, n in qtypes_all
    )
    papers_all = db.shenlun_paper_counts() if page == 1 else []
    paper_chips = "".join(
        f'<a href="{_e(_shenlun_paper_path(p))}">{_e(p)}（{n}）</a>'
        for p, _y, _rg, n in papers_all
    ) if page == 1 else ""
    hub_overview = ""
    if page == 1:
        qtype_rows = "".join(
            f'<tr><td><a href="{_e(_sub_path("shenlun", t))}">{_e(t)}</a></td>'
            f'<td>{n} 题</td>'
            f'<td>{_e(_QTYPE_TIPS.get(t, "紧扣给定资料分条作答，对照参考答案复盘采分点"))}</td></tr>'
            for t, n in qtypes_all
        )
        hub_overview = (
            '<section class="card"><h2>答岸申论真题库核心说明与题型采分对照</h2>'
            f'<div class="tldr"><strong>核心结论：</strong>答岸免费收录 {total} 道国考/省考历年申论真题（覆盖 {len(papers_all)} 套完整真题卷），'
            '每套真题均配完整给定资料与参考解析，支持电脑/iPad 宽屏对照阅读材料并在<a href="/app/#/pkgA/shenlun/shenlun">申论专区</a>'
            f'使用 AI 逐条对照采分点批改；新手入门可先读<a href="{_e(_guide_path("shenlun-ai"))}">申论五大题型采分点与 AI 批改指南</a>。</div>'
            + (
                '<div class="tbl-wrap"><table class="tbl"><thead><tr>'
                '<th>申论题型</th><th>收录题量</th><th>阅卷采分要点</th>'
                f'</tr></thead><tbody>{qtype_rows}</tbody></table></div>'
                if qtype_rows else ""
            )
            + "</section>"
        )
    mat_html = ""
    mat_desc = ""
    if page == 1:
        mat_counts = db.shenlun_material_type_counts()
        if mat_counts:
            mat_total = sum(n for _, n in mat_counts)
            mat_desc = f"另有写作素材 {mat_total} 条。"
            mat_links = "".join(
                f'<a href="{_e(_shenlun_sucai_path(t))}">{_e(t)}（{n} 条）</a> '
                for t, n in mat_counts
            )
            mat_html = (
                f'<div class="card"><h2>申论素材库（{mat_total} 条）</h2>'
                "<p>政策理论、金句、案例、范文等写作素材，按主题归类并附权威出处，可在答岸申论专区收藏与分享：</p>"
                f'<p class="tags">{mat_links}</p></div>'
            )
    body = (
        '<section class="hero-band">'
        + _crumb([("题库", "/tiku/"), ("申论", None)])
        + f'<h1><span class="mdot" style="background:var(--mod-shenlun);margin-right:8px;vertical-align:middle"></span>申论真题库（{total} 题）</h1>'
        + "<p>历年公务员考试申论真题（概括、对策、公文、大作文等题型），附参考解析与写作素材，可在答岸申论专区在线作答并获取 AI 采分点批改。</p>"
        + '<a class="cta" href="/app/#/pkgA/shenlun/shenlun">进入申论专区在线作答（真题 + 素材范文）→</a>'
        + "</section>"
        + hub_overview
        + (f'<div class="card"><h2>按题型刷题</h2><div class="tags">{qtype_chips}</div></div>' if qtype_chips else "")
        + (f'<div class="card"><h2>覆盖年份</h2><div class="tags">{year_chips}</div></div>' if year_chips else "")
        + (f'<div class="card"><h2>覆盖地区</h2><div class="tags">{region_chips}</div></div>' if region_chips else "")
        + (f'<div class="card"><h2>按套卷刷题（含给定资料与解析）</h2><div class="tags">{paper_chips}</div></div>' if paper_chips else "")
        + '<div class="card"><ul class="qlist">'
        + _shenlun_q_items(items)
        + "</ul></div>"
        + mat_html
        + _pager("/tiku/shenlun/", page, total)
    )
    suffix = f"（第{page}页）" if page > 1 else ""
    page_path = "/tiku/shenlun/" + (f"?page={page}" if page > 1 else "")
    prev_p, next_p = _pager_links("/tiku/shenlun/", page, total)
    col_ld = _collection_ld(
        "申论真题库",
        f"申论真题库共 {total} 题，覆盖概括、对策、公文、大作文等题型，附参考解析。{mat_desc}",
        page_path,
        [("题库", "/tiku/"), ("申论", "/tiku/shenlun/")],
    )
    if papers_all:
        col_ld["mainEntity"] = {
            "@type": "ItemList",
            "numberOfItems": len(papers_all),
            "itemListElement": [
                {"@type": "ListItem", "position": i, "name": p, "url": _url(_shenlun_paper_path(p))}
                for i, (p, _y, _rg, _n) in enumerate(papers_all[:15], 1)
            ],
        }
    return _page(
        f"申论真题库{suffix}_历年申论真题及参考解析_答岸",
        f"申论真题库共 {total} 题，覆盖概括、对策、公文、大作文等题型，附参考解析，可在线作答。{mat_desc}{suffix}",
        page_path,
        body,
        col_ld,
        prev_path=prev_p,
        next_path=next_p,
    )

