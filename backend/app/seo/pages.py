"""行测 SSR 页族：/tiku 首页、search、daily、discuss、papers、q、year、topic。"""
import json
import re
import time
from functools import lru_cache
from urllib.parse import quote

from fastapi import HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

from app import db
from app.services import quality
from app.services import taxonomy
from .common import PAGE_SIZE, SITE_BASE, _breadcrumb_ld, _collection_ld, _crumb, _e, _guide_path, _module_name, _not_found, _org_ld, _page, _pager, _pager_links, _q_items, _shenlun_sucai_path, _sub_path, _topic_path, _url, _year_path, router
from .guides import GUIDES
from .shenlun import _render_shenlun_year


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def tiku_index():
    counts = {r["module"]: r["n"] for r in db.question_counts()}
    t3counts = db.tag3_counts()
    ycounts = db.year_module_counts()
    sections = []
    for m in taxonomy.tree()["modules"]:
        key, name = m["key"], m["name"]
        if not counts.get(key):
            continue
        subs = db.submodule_counts(key)
        sub_links = "".join(
            f'<a href="{_e(_sub_path(key, s["submodule"]))}">{_e(s["submodule"])}（{s["n"]}）</a>'
            for s in subs
        )
        topic_links = []
        for g in m["groups"]:
            for t in g["topics"]:
                if t3counts.get(t["code"]):
                    topic_links.append(
                        f'<a href="{_e(_topic_path(t["code"]))}">{_e(t["name"])}</a>'
                    )
        topics = "".join(topic_links[:12])
        if len(topic_links) > 12:
            topics += f'<a href="/tiku/{_e(key)}/">全部 {len(topic_links)} 个考点 →</a>'
        years = "".join(
            f'<a href="{_e(_year_path(y, key))}">{y}年（{n}）</a>'
            for (y, m), (n, _mu) in sorted(ycounts.items(), reverse=True)
            if m == key
        )
        sections.append(
            f'<section class="card" id="mod-{_e(key)}"><h2>'
            f'<span class="mdot" style="background:var(--mod-{_e(key)})"></span>'
            f'<a href="/tiku/{_e(key)}/">{_e(name)}</a>'
            f'<span class="meta">（{counts[key]} 题）</span></h2>'
            f'<div class="tags">{sub_links}</div>'
            + (f'<p class="meta">按考点刷题：</p><div class="tags">{topics}</div>' if topics else "")
            + (f'<p class="meta">按年份刷真题：</p><div class="tags">{years}</div>' if years else "")
            + "</section>"
        )
    sl_total = db.shenlun_questions(limit=1)["total"]
    if sl_total:
        sl_mats = db.shenlun_material_type_counts()
        sl_mat_line = ""
        if sl_mats:
            sl_mat_total = sum(n for _, n in sl_mats)
            sl_mat_types = "、".join(
                f'<a href="{_e(_shenlun_sucai_path(t))}">{_e(t)}（{n} 条）</a>' for t, n in sl_mats
            )
            sl_mat_line = f'<p class="meta">另收录申论写作素材 {sl_mat_total} 条：{sl_mat_types}。</p>'
        sl_qtypes = "".join(
            f'<a href="{_e(_sub_path("shenlun", t))}">{_e(t)}（{n}）</a>'
            for t, n in db.shenlun_qtype_counts()
        )
        sl_years = "".join(
            f'<a href="{_e(_year_path(y, "shenlun"))}">{y}年（{n}）</a>'
            for y, n in db.shenlun_year_counts()
        )
        sections.append(
            '<section class="card" id="mod-shenlun"><h2>'
            '<span class="mdot" style="background:var(--mod-shenlun)"></span>'
            '<a href="/tiku/shenlun/">申论</a>'
            f'<span class="meta">（{sl_total} 道真题）</span></h2>'
            '<p class="meta">历年申论真题与参考解析，可在 <a href="/tiku/shenlun/">申论真题库</a> '
            "按套卷（含给定资料与参考解析）、年份、题型浏览。</p>"
            + (f'<p class="meta">按题型刷题：</p><div class="tags">{sl_qtypes}</div>' if sl_qtypes else "")
            + (f'<p class="meta">按年份刷真题：</p><div class="tags">{sl_years}</div>' if sl_years else "")
            + sl_mat_line
            + "</section>"
        )
    total = sum(counts.values())
    papers_n = len(db.list_exam_papers(kind="zhenti"))
    jump_links = [
        f'<a href="#mod-{_e(m["key"])}"><span class="mdot" style="background:var(--mod-{_e(m["key"])})"></span>{_e(m["name"])}</a>'
        for m in taxonomy.tree()["modules"]
        if counts.get(m["key"])
    ]
    if sl_total:
        jump_links.append('<a href="#mod-shenlun"><span class="mdot" style="background:var(--mod-shenlun)"></span>申论</a>')
    jump_links.extend([
        f'<a href="/tiku/papers/">历年真题卷（{papers_n} 套）</a>',
        '<a href="/tiku/daily/">今日每日一练 →</a>',
        '<a href="/tiku/guide/">备考指南与选型 →</a>',
        '<a href="/tiku/discuss/">考友热议题目 →</a>',
    ])
    mod_methods = {
        "ziliao": "截位直除、415 份数法、假设分配、混合增长率",
        "panduan": "对称/笔画扫描、另有他因削弱、翻译逆否、二级辨析",
        "yanyu": "转折/对策主题句定位、语境对应与高频成语辨析",
        "shuliang": "赋值法、线段法、比例倍数特性、可选排除数字推理",
        "changshi": "政治理论、最新时政、法律原则与人文科技速记",
    }
    mod_table_rows = "".join(
        f'<tr><td><a href="/tiku/{_e(m["key"])}/">{_e(m["name"])}</a></td>'
        f'<td>{counts.get(m["key"], 0)} 题</td>'
        f'<td>{_e(mod_methods.get(m["key"], ""))}</td></tr>'
        for m in taxonomy.tree()["modules"]
        if counts.get(m["key"])
    )
    guide_chips = "".join(
        f'<a href="{_e(_guide_path(g["slug"]))}">{_e(g["short"])}</a>'
        for g in GUIDES
    )
    overview_card = (
        '<section class="card">'
        '<h2>答岸公考题库核心说明</h2>'
        f'<div class="tldr"><strong>核心结论：</strong>答岸免费提供 {total} 道行测题目（覆盖资料分析、数量关系、言语理解、判断推理、常识判断）与 '
        f'<a href="/tiku/papers/">{papers_n} 套国考/省考历年真题卷</a>；'
        '支持电脑与 iPad/平板浏览器免注册双栏刷题、<a href="/tiku/daily/">全站同题每日一练</a>与 Android 原生 App 云端同步，'
        '结合花生十三六段式解题方法、SM-2 遗忘曲线错题本与考友热议，可在<a href="/app/">主站网页版</a>一键导出错题卷 PDF。</div>'
        + (
            '<div class="tbl-wrap"><table class="tbl"><thead><tr>'
            '<th>行测模块</th><th>在架题量</th><th>核心高频方法</th></tr></thead>'
            f'<tbody>{mod_table_rows}</tbody></table></div>'
            if mod_table_rows
            else ""
        )
        + f'<p class="meta">备考手册与工具对比：</p><div class="tags">{guide_chips}</div>'
        + '</section>'
    )
    body = (
        '<section class="hero-band">'
        "<h1>公务员考试题库</h1>"
        f"<p>收录 {total} 道行测题目（含历年真题），按模块、题型、考点与年份分类，支持电脑 / iPad 平板与手机全端免费刷题并查看花生十三方法讲解。</p>"
        f'<div class="qjump">{"".join(jump_links)}</div>'
        "</section>"
        + overview_card
        + "".join(sections)
        + f'<a class="cta" href="{_e(SITE_BASE)}/app/">进入刷题主站 →</a>'
    )
    col_ld = _collection_ld(
        "公务员考试题库",
        f"免费公务员考试题库，收录 {total} 道行测题目与历年真题，附答案解析。",
        "/tiku/",
        [("题库", "/tiku/")],
    )
    col_ld["mainEntity"] = {
        "@type": "ItemList",
        "itemListElement": [
            {"@type": "ListItem", "position": i, "name": m["name"] + "题库", "url": _url(f'/tiku/{m["key"]}/')}
            for i, m in enumerate(
                [x for x in taxonomy.tree()["modules"] if counts.get(x["key"])], 1
            )
        ],
    }
    return _page(
        "公务员考试题库_行测真题在线刷题_答岸",
        f"免费公务员考试题库，收录 {total} 道行测题目与历年真题，覆盖资料分析、数量关系、言语理解、判断推理、常识判断，附答案解析。",
        "/tiku/",
        body,
        [
            col_ld,
            {
                "@context": "https://schema.org",
                "@type": "WebSite",
                "name": "答岸",
                "url": SITE_BASE + "/",
                "inLanguage": "zh-CN",
                "publisher": _org_ld(),
                "potentialAction": {
                    "@type": "SearchAction",
                    "target": {
                        "@type": "EntryPoint",
                        "urlTemplate": SITE_BASE + "/tiku/search?q={search_term_string}",
                    },
                    "query-input": "required name=search_term_string",
                },
            },
        ],
    )


@router.get("/search", include_in_schema=False)
def tiku_search(q: str = ""):
    q = q.strip()[:64]
    dest = "/app/#/pkgA/search/search" + (f"?q={quote(q)}" if q else "")
    return RedirectResponse(dest, status_code=302)


@router.get("/search/", include_in_schema=False)
def tiku_search_slash(q: str = ""):
    q = q.strip()[:64]
    dest = "/tiku/search" + (f"?q={quote(q)}" if q else "")
    return RedirectResponse(dest, status_code=301)


@router.get("/daily", include_in_schema=False)
def tiku_daily_noslash():
    return RedirectResponse("/tiku/daily/", status_code=301)


def _daily_archive_days(n: int = 7) -> list[str]:
    now = time.time() + 8 * 3600
    return [time.strftime("%Y-%m-%d", time.gmtime(now - i * 86400)) for i in range(1, n + 1)]


def _render_daily(day: str, archived: bool):
    items = db.daily_set_questions(day)
    stats = db.daily_set_stats(day)
    cards = []
    for i, q in enumerate(items, 1):
        raw_stem = (q.get("question") or "").strip().replace("\n", " ")
        stem = raw_stem[:70] + ("…" if len(raw_stem) > 70 else "")
        mod = _module_name(q.get("module") or "") or "综合"
        cards.append(
            '<section class="card">'
            f'<h2>{i}. <a href="/tiku/q/{q["id"]}">{_e(stem)}</a></h2>'
            f'<p class="meta">{_e(mod)}{" · 真题" if q.get("is_real") else ""}</p>'
            "</section>"
        )
    n = stats.get("participants") or 0
    if archived:
        part = f"当日 {n} 人完成" if n else "当日题组可随时补练"
    else:
        part = f"今天已有 {n} 人完成" if n else "来做今天第 1 位完成者"
    board = db.daily_set_board(day, 10)
    board_html = ""
    if board:
        rows = "".join(
            f'<p class="meta">{r["rank"]}. {_e(r["name"])} · 答对 {r["right"]}/{r["total"]}'
            + (f' · 用时 {int(r["secs"])}"' if r.get("secs") else "")
            + "</p>"
            for r in board
        )
        label = "当日排行榜" if archived else "今日排行榜"
        board_html = f'<section class="card"><h2>{label}（前 {len(board)} 名）</h2>{rows}</section>'
    if archived:
        cta = (
            f'<a class="cta" href="{_e(SITE_BASE)}/app/#/pages/practice/practice?daily=1&amp;date={_e(day)}&amp;src=seo">'
            "去主站补练这期同题（免费）→</a>"
        )
        archive_html = '<p class="meta"><a href="/tiku/daily/">← 回今日每日一练</a></p>'
    else:
        cta = f'<a class="cta" href="{_e(SITE_BASE)}/app/#/pages/practice/practice?daily=1&amp;src=seo">去主站作答今日同题（免费）→</a>'
        links = " · ".join(f'<a href="/tiku/daily/{d}/">{d}</a>' for d in _daily_archive_days())
        archive_html = f'<section class="card"><h2>往期每日一练</h2><p class="meta">{links}</p></section>'
    path = f"/tiku/daily/{day}/" if archived else "/tiku/daily/"
    title_tag = "往期补练" if archived else "全站同题刷题"
    crumbs = [("题库", "/tiku/"), ("每日一练", "/tiku/daily/" if archived else None)]
    if archived:
        crumbs.append((day, None))
    body = (
        '<section class="hero-band">'
        + _crumb(crumbs)
        + f"<h1>每日一练（{_e(day)}）</h1>"
        + f'<p class="meta">全站同题 · 五大模块各 2 题共 10 题 · {_e(part)}，完成后可查看击败全站百分比</p>'
        + cta
        + "</section>"
        + ("".join(cards) if cards else '<section class="card"><p>本期每日一练暂未生成，请前往题库自由练题。</p></section>')
        + board_html
        + archive_html
    )
    return _page(
        f"每日一练{day}_公务员考试{title_tag}_答岸",
        f"{day} 公务员考试每日一练：全站同题 10 道行测真题（五大模块各 2 题），在线作答查看解析，完成后可比较全站排名。",
        path,
        body,
        _collection_ld(
            f"每日一练（{day}）",
            "公务员考试每日一练，全站同题 10 道行测题目，附答案解析。",
            path,
            [("题库", "/tiku/"), ("每日一练", "/tiku/daily/")] + ([(day, path)] if archived else []),
        ),
    )


@router.get("/daily/", response_class=HTMLResponse, include_in_schema=False)
def tiku_daily():
    return _render_daily(db.cn_day(), archived=False)


@router.get("/daily/{day}", include_in_schema=False)
def tiku_daily_archive_noslash(day: str):
    return RedirectResponse(f"/tiku/daily/{quote(day)}/", status_code=301)


@router.get("/daily/{day}/", response_class=HTMLResponse, include_in_schema=False)
def tiku_daily_archive(day: str):
    valid = db.daily_archive_day(day)
    if not valid:
        return RedirectResponse("/tiku/daily/", status_code=301)
    return _render_daily(valid, archived=True)


@router.get("/discuss", include_in_schema=False)
def tiku_discuss_noslash():
    return RedirectResponse("/tiku/discuss/", status_code=301)


@router.get("/discuss/", response_class=HTMLResponse, include_in_schema=False)
def tiku_discuss():
    conn = db.get_conn()
    rows = conn.execute(
        """SELECT g.question_id, g.cnt, c.nickname, c.content, q.id AS q_id, q.question, q.module
           FROM (SELECT question_id, COUNT(*) AS cnt, MAX(created_at) AS last_at
                 FROM question_comments WHERE status='ok'
                 GROUP BY question_id ORDER BY last_at DESC LIMIT 30) g
           LEFT JOIN question_comments c ON c.id = (
               SELECT id FROM question_comments
               WHERE question_id = g.question_id AND status='ok'
               ORDER BY created_at DESC, id DESC LIMIT 1)
           LEFT JOIN questions q ON q.id = g.question_id AND q.disabled=0
           ORDER BY g.last_at DESC"""
    ).fetchall()
    cards = []
    for r in rows:
        if r["q_id"] is None:
            continue
        raw_stem = (r["question"] or "").strip().replace("\n", " ")
        stem = raw_stem[:70] + ("…" if len(raw_stem) > 70 else "")
        mod = _module_name(r["module"]) or "综合"
        nick = (r["nickname"] or "考友").strip()[:20]
        cards.append(
            '<section class="card">'
            f'<h2><a href="/tiku/q/{r["question_id"]}">{_e(stem)}</a></h2>'
            f'<p class="meta">{_e(mod)} · {r["cnt"]} 条讨论</p>'
            f'<p><b>{_e(nick)}：</b>{_e(r["content"] or "")}</p>'
            "</section>"
        )
    conn.close()
    if cards:
        listing = "".join(cards)
    else:
        listing = '<section class="card"><p>还没有讨论，去刷题时对题目发表评论，这里会聚合全站热议。</p></section>'
    body = (
        '<section class="hero-band">'
        + _crumb([("题库", "/tiku/"), ("考友热议", None)])
        + f"<h1>考友热议题目（{len(cards)} 题）</h1>"
        + '<p class="meta">全站正在讨论的题目，按最近活跃排序，点题干看题目解析与全部讨论</p>'
        + f'<a class="cta" href="{_e(SITE_BASE)}/app/#/pkgA/social/plaza">进入讨论广场参与互动（免费）→</a>'
        + "</section>"
        + listing
    )
    return _page(
        "考友热议题目_公务员考试题目讨论区_答岸",
        "公务员考试题库热议题目聚合：考友们正在讨论的行测题目与解法交流，可在线查看解析并参与讨论。",
        "/tiku/discuss/",
        body,
        _collection_ld(
            "考友热议题目",
            "公务员考试题库热议题目聚合，考友讨论与解法交流。",
            "/tiku/discuss/",
            [("题库", "/tiku/"), ("考友热议", "/tiku/discuss/")],
        ),
    )


@router.get("/papers", include_in_schema=False)
def tiku_papers_noslash():
    return RedirectResponse("/tiku/papers/", status_code=301)


@router.get("/papers/", response_class=HTMLResponse, include_in_schema=False)
def tiku_papers():
    papers = db.list_exam_papers(kind="zhenti")
    filters = db.exam_paper_filters()
    year_chips = "".join(
        f'<a href="/app/#/pkgA/exam/list?year={f["y"]}">{f["y"]}年（{f["n"]}）</a>'
        for f in filters["years"]
    )
    region_chips = "".join(
        f'<a href="/app/#/pkgA/exam/list?region={quote(f["r"])}">{_e(f["r"])}（{f["n"]}）</a>'
        for f in filters["regions"]
    )
    lis = "".join(
        f'<li><a href="/tiku/papers/{p["id"]}">{_e(p["title"])}</a>'
        f'<div class="meta">{_e(p["year"] or "")} {_e(p["region"] or "")} · {p["n"]} 题'
        + (" · 限时 " + str(p["duration_min"]) + " 分钟" if p["duration_min"] else "")
        + (f' · 已有 {p["takers"]} 人模考 · 平均 {p["avg_score"]} 分' if p["takers"] else "")
        + "</div></li>"
        for p in papers
    )
    mod_counts = {r["module"]: r["n"] for r in db.question_counts()}
    mod_chips = "".join(
        f'<a href="/tiku/{quote(m["key"])}/">{_e(m["name"])}（{mod_counts[m["key"]]}）</a>'
        for m in taxonomy.tree().get("modules", [])
        if mod_counts.get(m["key"])
    )
    body = (
        '<section class="hero-band">'
        + _crumb([("题库", "/tiku/"), ("真题卷", None)])
        + f"<h1>历年公务员考试真题卷（{len(papers)} 套）</h1>"
        + "<p>覆盖 2012–2026 国考、联考与各省考历年行测真题卷，支持在线全真限时模考、电脑 / iPad 双栏作答与导出 PDF 打印；"
        + '不知如何排期可先看<a href="/tiku/guide/zhenti-plan/">真题三轮复习排期指南</a>。</p>'
        + f'<a class="cta" href="{_e(SITE_BASE)}/app/#/pkgA/exam/list">进入主站全真模考 →</a>'
        + "</section>"
        + (f'<div class="card"><h2>按年份筛卷</h2><div class="tags">{year_chips}</div></div>' if year_chips else "")
        + (f'<div class="card"><h2>按地区筛卷</h2><div class="tags">{region_chips}</div></div>' if region_chips else "")
        + (f'<div class="card"><h2>按模块刷历年真题</h2><div class="tags">{mod_chips}</div></div>' if mod_chips else "")
        + (f'<div class="card"><ul class="qlist">{lis}</ul></div>' if lis else "")
    )
    col_ld = _collection_ld(
        "历年公务员考试真题卷",
        f"{len(papers)} 套历年国考/省考行测真题卷，在线全真模考，附逐题答案解析。",
        "/tiku/papers/",
        [("题库", "/tiku/"), ("真题卷", "/tiku/papers/")],
    )
    if papers:
        col_ld["mainEntity"] = {
            "@type": "ItemList",
            "numberOfItems": len(papers),
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": i,
                    "name": p["title"],
                    "url": _url(f'/tiku/papers/{p["id"]}'),
                }
                for i, p in enumerate(papers[:15], 1)
            ],
        }
    return _page(
        "历年公务员考试真题卷_国考省考真题在线模考_答岸",
        f"免费提供 {len(papers)} 套 2012–2026 国考、联考与各省考历年行测真题卷，支持在线全真限时模考、电脑 / iPad 双栏作答、导出 PDF 打印并查看逐题解析。",
        "/tiku/papers/",
        body,
        col_ld,
    )


@router.get("/papers/page/{page}", include_in_schema=False)
@router.get("/papers/page/{page}/", include_in_schema=False)
def tiku_papers_page_redirect(page: int):
    target = f"/tiku/papers/?page={page}" if page > 1 else "/tiku/papers/"
    return RedirectResponse(target, status_code=301)


def _exam_list_query(p: dict) -> str:
    parts = []
    if p.get("id"):
        parts.append(f'pid={p["id"]}')
    if p.get("year"):
        parts.append(f'year={p["year"]}')
    if p.get("region"):
        parts.append(f'region={quote(p["region"])}')
    return "?" + "&".join(parts) if parts else ""


@router.get("/papers/{pid}/", include_in_schema=False)
def tiku_paper_detail_slash(pid: int):
    return RedirectResponse(f"/tiku/papers/{pid}", status_code=301)


@router.get("/papers/{pid}", response_class=HTMLResponse, include_in_schema=False)
def tiku_paper_detail(pid: int):
    p = db.get_exam_paper(pid)
    if not p:
        return _not_found("试卷不存在")
    merged_to = p.get("merged_into_pid")
    if merged_to and int(merged_to) != pid:
        target = db.get_exam_paper(int(merged_to))
        if target and target.get("kind") == "zhenti":
            return RedirectResponse(f"/tiku/papers/{int(merged_to)}", status_code=301)
    if p.get("kind") != "zhenti":
        return _not_found("试卷不存在")
    qids = p["question_ids"]
    rows = []
    if qids:
        conn = db.get_conn()
        placeholders = ",".join("?" * len(qids))
        got = {
            r["id"]: r
            for r in conn.execute(
                f"SELECT id, question, module, submodule, is_real, exam_year, exam_region FROM questions "
                f"WHERE id IN ({placeholders}) AND disabled=0",
                qids,
            )
        }
        conn.close()
        rows = [got[i] for i in qids if i in got]
    title = p["title"]
    social = db.exam_paper_social(pid)
    social_text = (
        f" · 已有 {social['n']} 人模考 · 平均 {social['avg']} 分" if social["n"] else ""
    )
    mod_dist: dict[str, int] = {}
    for r in rows:
        if _module_name(r["module"]):
            mod_dist[r["module"]] = mod_dist.get(r["module"], 0) + 1
    dist_links = "".join(
        f'<a href="/tiku/{quote(m)}/">{_e(_module_name(m))} {n} 题</a>'
        for m, n in sorted(mod_dist.items(), key=lambda kv: -kv[1])
    )
    dist_text = "、".join(
        f"{_module_name(m)}{n}题" for m, n in sorted(mod_dist.items(), key=lambda kv: -kv[1])
    )
    siblings = [
        sp for sp in db.list_exam_papers(kind="zhenti", year=p["year"]) if sp["id"] != pid
    ][:10] if p["year"] else []
    sib_links = "".join(
        f'<a href="/tiku/papers/{sp["id"]}">{_e(sp["title"])}</a>' for sp in siblings
    )
    year_links = "".join(
        f'<a href="{_e(_year_path(p["year"], m))}">{p["year"]}年{_e(_module_name(m))}真题</a>'
        for m in mod_dist
        if db.year_module_counts().get((p["year"], m))
    ) if p["year"] else ""
    body = (
        '<section class="hero-band">'
        + _crumb([("题库", "/tiku/"), ("真题卷", "/tiku/papers/"), (title, None)])
        + f"<h1>{_e(title)}</h1>"
        + f'<p class="meta">{_e(p["year"] or "")} {_e(p["region"] or "")} · 共 {len(rows)} 题'
        + (f' · 限时 {p["duration_min"]} 分钟' if p["duration_min"] else "")
        + _e(social_text)
        + "</p>"
        + f'<a class="cta" href="{_e(SITE_BASE)}/app/#/pkgA/exam/list{_e(_exam_list_query(p))}">在线模考本卷 →</a>'
        + "</section>"
        + (f'<div class="card"><h2>模块分布</h2><div class="tags">{dist_links}</div></div>' if dist_links else "")
        + '<div class="card">'
        + _q_items(rows)
        + "</div>"
        + (f'<div class="card"><h2>按模块刷{p["year"]}年真题</h2><div class="tags">{year_links}</div></div>' if year_links else "")
        + (f'<div class="card"><h2>{p["year"]}年其他真题卷</h2><div class="tags">{sib_links}</div></div>' if sib_links else "")
    )
    jsonld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": title,
        "description": f"{title}，共 {len(rows)} 题{social_text}，在线全真模考并查看逐题答案解析。",
        "url": _url(f"/tiku/papers/{pid}"),
        "inLanguage": "zh-CN",
        "isAccessibleForFree": True,
        "educationalLevel": "公务员考试",
        "numberOfItems": len(rows),
        "publisher": _org_ld(),
        "isPartOf": {"@type": "WebSite", "name": "答岸", "url": SITE_BASE},
        "breadcrumb": {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "题库", "item": _url("/tiku/")},
                {"@type": "ListItem", "position": 2, "name": "真题卷", "item": _url("/tiku/papers/")},
                {"@type": "ListItem", "position": 3, "name": title, "item": _url(f"/tiku/papers/{pid}")},
            ],
        },
    }
    return _page(
        f"{title}_真题卷在线模考_答岸",
        f"{title}，共 {len(rows)} 题（{dist_text}），在线全真模考并生成成绩报告，附逐题答案解析。" if dist_text
        else f"{title}，共 {len(rows)} 题，在线全真模考并查看逐题答案解析。",
        f"/tiku/papers/{pid}",
        body,
        jsonld,
    )


@router.get("/q/{qid}/", include_in_schema=False)
def tiku_question_slash(qid: int):
    return RedirectResponse(f"/tiku/q/{qid}", status_code=301)


@router.get("/q/{qid}", response_class=HTMLResponse, include_in_schema=False)
def tiku_question(qid: int):
    ver, canonical_id = _question_meta_for_route(qid)
    if canonical_id and canonical_id != qid:
        return RedirectResponse(f"/tiku/q/{canonical_id}", status_code=301)
    try:
        html = _render_question(qid, ver)
    except HTTPException:
        return _not_found("题目不存在")
    return HTMLResponse(html.replace("<!--QCOMMENTS-->", _render_q_comments(qid)))


def _question_meta_for_route(qid: int) -> tuple[float | None, int | None]:
    """一次轻量主键查询同时拿渲染缓存版本号 updated_at 与软折叠主题 canonical_id（SEO 301 重定向防 404）。"""
    conn = db.get_conn()
    try:
        has_canon = "canonical_id" in db.table_cols(conn, "questions")
        if has_canon:
            r = conn.execute(
                "SELECT updated_at, disabled, canonical_id FROM questions WHERE id=?", (qid,)
            ).fetchone()
            if not r:
                return None, None
            cid = r["canonical_id"]
            if cid and int(cid) != qid:
                tgt = conn.execute(
                    "SELECT id FROM questions WHERE id=? AND disabled=0", (int(cid),)
                ).fetchone()
                if tgt:
                    return r["updated_at"], int(cid)
            return r["updated_at"], None
        r = conn.execute("SELECT updated_at FROM questions WHERE id=?", (qid,)).fetchone()
        return (r["updated_at"] if r else None), None
    finally:
        conn.close()


def _question_version(qid: int) -> float | None:
    """渲染缓存键的一部分：题目行 updated_at 变了（隔离/还原/清洗脚本写库）就重新渲染，不必重启进程。"""
    return _question_meta_for_route(qid)[0]


def _render_q_comments(qid: int) -> str:
    conn = db.get_conn()
    total = conn.execute(
        "SELECT COUNT(*) FROM question_comments WHERE question_id=? AND status='ok'", (qid,)
    ).fetchone()[0]
    if not total:
        conn.close()
        return ""
    rows = conn.execute(
        "SELECT nickname, content, likes FROM question_comments "
        "WHERE question_id=? AND status='ok' AND parent_id IS NULL "
        "ORDER BY likes DESC, created_at DESC LIMIT 5",
        (qid,),
    ).fetchall()
    conn.close()
    if not rows:
        return ""
    items = "".join(
        '<li><b>'
        + _e((r["nickname"] or "考友").strip()[:20] or "考友")
        + (f' \u00b7 \U0001f44d {r["likes"]}' if r["likes"] else "")
        + "：</b>"
        + _e(r["content"])
        + "</li>"
        for r in rows
    )
    cta = (
        f'<a class="cta" href="{_e(SITE_BASE)}/app/#/pkgA/social/discuss?qid={qid}">参与讨论（免费）→</a>'
    )
    return f'<section class="card noprint"><h2>考友讨论（{total} 条）</h2><ul class="qlist">{items}</ul>{cta}</section>'


@router.get("/y/{year}/{module}", include_in_schema=False)
def tiku_year_noslash(year: int, module: str):
    if module == "shenlun":
        if not dict(db.shenlun_year_counts()).get(year):
            return _not_found("页面不存在")
        return RedirectResponse(_year_path(year, module), status_code=301)
    if not _module_name(module) or not db.year_module_counts().get((year, module), (0, None))[0]:
        return _not_found("页面不存在")
    return RedirectResponse(_year_path(year, module), status_code=301)


@router.get("/y/{year}/{module}/", response_class=HTMLResponse, include_in_schema=False)
def tiku_year(year: int, module: str, page: int = 1):
    try:
        if module == "shenlun":
            return HTMLResponse(_render_shenlun_year(year, max(1, page)))
        return HTMLResponse(_render_year(year, module, max(1, page), _year_version(year, module)))
    except HTTPException as e:
        return _not_found(e.detail)


def _year_version(year: int, module: str) -> tuple:
    """列表页缓存版本键：（在架数, 最新 updated_at）取自 5 分钟 TTL 缓存——下架/隔离/还原后最迟 5 分钟重渲染，与 sitemap lastmod 同源。"""
    return db.year_module_counts().get((year, module), (0, None))


@lru_cache(maxsize=512)
def _render_year(year: int, module: str, page: int, version: tuple = (0, None)) -> str:
    mod_name = _module_name(module)
    total = db.year_module_counts().get((year, module), (0, None))[0]
    if not mod_name or not total:
        raise HTTPException(404, "页面不存在")
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT id, question, submodule, is_real, exam_year, exam_region FROM questions "
        "WHERE module=? AND is_real=1 AND exam_year=? AND disabled=0 ORDER BY id DESC LIMIT ? OFFSET ?",
        (module, year, PAGE_SIZE, (page - 1) * PAGE_SIZE),
    ).fetchall()
    conn.close()
    if not rows and page > 1:
        raise HTTPException(404, "页码超出范围")
    counts = db.year_module_counts()
    other_years = "".join(
        f'<a href="{_e(_year_path(y, module))}">{y}年（{n}）</a>'
        for (y, m), (n, _mu) in sorted(counts.items(), reverse=True)
        if m == module and y != year
    )
    cta = (
        f'<a class="cta" href="{_e(SITE_BASE)}/app/#/pages/practice/practice?module={quote(module)}'
        f'&amp;real=1&amp;year={year}&amp;source=seo">在线刷{year}年{_e(mod_name)}真题（免费）→</a>'
    )
    body = (
        '<section class="hero-band">'
        + _crumb([("题库", "/tiku/"), (mod_name, f"/tiku/{module}/"), (f"{year}年真题", None)])
        + f'<h1><span class="mdot" style="background:var(--mod-{_e(module)});margin-right:8px;vertical-align:middle"></span>{year}年{_e(mod_name)}真题题库（{total} 题）</h1>'
        + f'<p class="meta">{year}年国考/省考{_e(mod_name)}模块历年真题，附答案解析与花生十三方法讲解，支持电脑 / iPad 双栏刷题</p>'
        + cta
        + "</section>"
        + '<div class="card">'
        + _q_items(rows)
        + "</div>"
        + _pager(_year_path(year, module), page, total)
        + (f'<div class="card"><h2>其他年份{_e(mod_name)}真题</h2><div class="tags">{other_years}</div></div>' if other_years else "")
    )
    suffix = f"（第{page}页）" if page > 1 else ""
    page_path = _year_path(year, module) + (f"?page={page}" if page > 1 else "")
    prev_p, next_p = _pager_links(_year_path(year, module), page, total)
    jsonld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": f"{year}年{mod_name}真题题库",
        "description": f"{year}年公务员考试{mod_name}模块真题 {total} 题，附答案解析。",
        "url": _url(page_path),
        "inLanguage": "zh-CN",
        "isAccessibleForFree": True,
        "publisher": _org_ld(),
        "isPartOf": {"@type": "WebSite", "name": "答岸", "url": SITE_BASE},
        "breadcrumb": {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "题库", "item": _url("/tiku/")},
                {"@type": "ListItem", "position": 2, "name": mod_name, "item": _url(f"/tiku/{module}/")},
                {"@type": "ListItem", "position": 3, "name": f"{year}年真题", "item": _url(_year_path(year, module))},
            ],
        },
    }
    return _page(
        f"{year}年{mod_name}真题题库{suffix}_{year}年公务员考试{mod_name}真题及答案解析_答岸",
        f"{year}年公务员考试{mod_name}模块真题共 {total} 题，附答案与花生十三方法讲解，可在线按年份刷真题。{suffix}",
        _year_path(year, module) + (f"?page={page}" if page > 1 else ""),
        body,
        jsonld,
        prev_path=prev_p,
        next_path=next_p,
    )


@router.get("/t/{code}", include_in_schema=False)
def tiku_topic_noslash(code: str):
    if code not in taxonomy.topic_index() or not db.tag3_counts().get(code, 0):
        return _not_found("页面不存在")
    return RedirectResponse(_topic_path(code), status_code=301)


@router.get("/t/{code}/", response_class=HTMLResponse, include_in_schema=False)
def tiku_topic(code: str, page: int = 1):
    try:
        return HTMLResponse(_render_topic(code, max(1, page), _topic_version(code)))
    except HTTPException as e:
        return _not_found(e.detail)


def _topic_version(code: str) -> tuple:
    return (db.tag3_counts().get(code, 0), db.tag3_lastmod().get(code))


def _sibling_topics(code: str, topic: dict) -> str:
    counts = db.tag3_counts()
    links = "".join(
        f'<a href="{_e(_topic_path(c))}">{_e(t["name"])}（{counts[c]}）</a>'
        for c, t in taxonomy.topic_index().items()
        if t["group_code"] == topic["group_code"] and c != code and counts.get(c)
    )
    if not links:
        return ""
    return f'<div class="card"><h2>同类考点（{_e(topic["group_name"])}）</h2><div class="tags">{links}</div></div>'


@lru_cache(maxsize=1024)
def _render_topic(code: str, page: int, version: tuple = (0, None)) -> str:
    topic = taxonomy.topic_index().get(code)
    total = db.tag3_counts().get(code, 0)
    if not topic or not total:
        raise HTTPException(404, "考点不存在")
    conn = db.get_conn()
    try:
        tier_cond = (
            " AND COALESCE(pool_tier,'main')!='variant'"
            if "pool_tier" in db.table_cols(conn, "questions")
            else ""
        )
        rows = conn.execute(
            "SELECT id, question, submodule, is_real, exam_year, exam_region FROM questions "
            f"WHERE tag3=? AND disabled=0{tier_cond} ORDER BY id DESC LIMIT ? OFFSET ?",
            (code, PAGE_SIZE, (page - 1) * PAGE_SIZE),
        ).fetchall()
    finally:
        conn.close()
    if not rows and page > 1:
        raise HTTPException(404, "页码超出范围")
    name = topic["name"]
    mod_key, mod_name = topic["module"], topic["module_name"]
    intro = "".join(
        filter(
            None,
            [
                f'<p>{_e(topic["desc"])}</p>' if topic["desc"] else "",
                f'<p><b>方法要点：</b>{_e(topic["usage"])}</p>' if topic["usage"] else "",
            ],
        )
    )
    cta = (
        f'<a class="cta" href="{_e(SITE_BASE)}/app/#/pages/practice/practice?tag3={quote(code)}'
        f'&amp;module={quote(mod_key)}&amp;source=seo">在线练习「{_e(name)}」（免费）→</a>'
    )
    faq_items = [
        (
            f"什么是{name}？",
            (topic["desc"] or "").strip() or f"{name}是公务员考试{mod_name}模块的重要高频考点。",
        ),
        (
            f"{name}怎么快速解题？",
            (topic["usage"] or "").strip() or f"建议结合{mod_name}基础方法梳理题干关键词，并用同类真题集中巩固。",
        ),
        (
            f"如何免费刷{name}历年真题？",
            f"在答岸题库（kaogong.zalize.com）打开本考点页或点击「在线练习」，无需注册即可免费练全站 {total} 道「{name}」题目，错题会自动加入 SM-2 间隔复习队列并支持导出 PDF。",
        ),
    ]
    faq_html = (
        '<div class="card"><h2>常见考点问答</h2>'
        + "".join(
            f'<details open style="margin-top:8px"><summary>{_e(q)}</summary><p>{_e(a)}</p></details>'
            for q, a in faq_items
        )
        + "</div>"
    )
    year_items = [
        item for item in sorted(db.year_module_counts().items(), reverse=True) if item[0][1] == mod_key
    ][:8]
    year_links = "".join(
        f'<a href="{_e(_year_path(y, mod_key))}">{y}年{_e(mod_name)}（{n}）</a>'
        for (y, _mk), (n, _mu) in year_items
    )
    body = (
        '<section class="hero-band">'
        + _crumb([("题库", "/tiku/"), (mod_name, f"/tiku/{mod_key}/"), (name, None)])
        + f'<h1><span class="mdot" style="background:var(--mod-{_e(mod_key)});margin-right:8px;vertical-align:middle"></span>{_e(name)}考点题库（{total} 题）</h1>'
        + f'<p class="meta">{_e(mod_name)} · {_e(topic["group_name"])} · 考点代码 {_e(code)}</p>'
        + cta
        + "</section>"
        + (f'<div class="card"><h2>考点介绍</h2>{intro}</div>' if intro else "")
        + faq_html
        + '<div class="card">'
        + _q_items(rows)
        + "</div>"
        + _pager(_topic_path(code), page, total)
        + _sibling_topics(code, topic)
        + (f'<div class="card"><h2>按年份刷{_e(mod_name)}真题</h2><div class="tags">{year_links}</div></div>' if year_links else "")
    )
    suffix = f"（第{page}页）" if page > 1 else ""
    page_path = _topic_path(code) + (f"?page={page}" if page > 1 else "")
    prev_p, next_p = _pager_links(_topic_path(code), page, total)
    jsonld = [
        _collection_ld(
            f"{name}考点题库",
            (topic["desc"] or f"{mod_name}{name}考点真题练习")[:200],
            page_path,
            [("题库", "/tiku/"), (mod_name, f"/tiku/{mod_key}/"), (name, _topic_path(code))],
        ),
        {
            "@context": "https://schema.org",
            "@type": "DefinedTerm",
            "name": name,
            "termCode": code,
            "description": (topic["desc"] or topic["usage"] or f"{mod_name}{name}考点")[:200],
            "url": _url(_topic_path(code)),
            "inDefinedTermSet": {
                "@type": "DefinedTermSet",
                "name": f"答岸公考{mod_name}三级考点体系",
                "url": _url(f"/tiku/{mod_key}/"),
            },
        },
        {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
                for q, a in faq_items
            ],
        },
    ]
    return _page(
        f"{name}考点题库{suffix}_{mod_name}{name}真题及解题方法_答岸",
        f"{name}考点专项题库共 {total} 题：{(topic['desc'] or '')[:60]}附答案解析与花生十三方法讲解，可在线按考点刷题。{suffix}",
        _topic_path(code) + (f"?page={page}" if page > 1 else ""),
        body,
        jsonld,
        prev_path=prev_p,
        next_path=next_p,
    )


_WS_RE = re.compile(r"\s+")
_SNIPPET_BREAK_RE = re.compile(r"[\u3002\uff1f\uff01\uff1b\uff0c\u3001\uff1a\.?!;,:]")


def _snippet(text: str, limit: int) -> str:
    """description 用题干片断：空白/换行折成单空格；超长时退到 limit 内最后一个句读处截断（句读还不到一半则硬截），尾追“…”。"""
    s = _WS_RE.sub(" ", (text or "").strip())
    if len(s) <= limit:
        return s.rstrip(" ，、：,:;；")
    head = s[:limit]
    cut = max((m.end() for m in _SNIPPET_BREAK_RE.finditer(head)), default=0)
    if cut < limit // 2:
        cut = limit
    return head[:cut].rstrip(" \uff0c\u3001\uff1a,:;\uff1b") + "…"


def _question_description(r, mod_name: str, topic_name: str | None) -> str:
    src = f"{r['exam_year']}年" if r["exam_year"] else ""
    src += r["exam_region"] or ""
    head = mod_name + (f"·{r['submodule']}" if r["submodule"] else "")
    head += f"（{src}真题）" if r["is_real"] else "练习题"
    tail = f"考点“{topic_name}”，" if topic_name else ""
    return f"{head}：{_snippet(r['question'] or '', 70)} {tail}答案与解析在页内，点选项即可作答。"


def _similar_questions(conn, r, qid: int, limit: int = 8) -> list:
    """同考点相似题：同 tag3 优先、不足时同 module/submodule 回填；候选连同本题一起过 split_family，
    本题的同族题与候选内部同族题只留首见（与练习抽题同口径），仍不足时按原序回填被剔除项。"""
    cols = "id, question, options, module, submodule, material_hash, source"
    over = limit * 3
    cands: list = []
    if r["tag3"]:
        cands = conn.execute(
            f"SELECT {cols} FROM questions WHERE tag3=? AND id!=? AND disabled=0 ORDER BY id DESC LIMIT ?",
            (r["tag3"], qid, over),
        ).fetchall()
    if len(cands) < over:
        have = [qid] + [s["id"] for s in cands]
        placeholders = ",".join("?" * len(have))
        cands += conn.execute(
            f"SELECT {cols} FROM questions WHERE module=? AND submodule IS ? AND id NOT IN ({placeholders}) "
            f"AND disabled=0 ORDER BY id DESC LIMIT ?",
            [r["module"], r["submodule"], *have, over - len(cands)],
        ).fetchall()
    kept, dropped = quality.split_family([dict(r)] + [dict(c) for c in cands])
    kept = [c for c in kept if c["id"] != qid]
    return (kept + dropped)[:limit]


@lru_cache(maxsize=4096)
def _render_question(qid: int, version: float | None = None) -> str:
    conn = db.get_conn()
    has_law = "law_status" in db.table_cols(conn, "questions")
    law_sel = ", law_status" if has_law else ", NULL AS law_status"
    r = conn.execute(
        "SELECT id, module, submodule, tag3, question, options, option_imgs, answer, explanation, hs_explanation, "
        f"is_real, exam_year, exam_region, image, extra_imgs, image_credit, material_hash, source, updated_at{law_sel} "
        "FROM questions WHERE id=? AND disabled=0",
        (qid,),
    ).fetchone()
    if not r:
        conn.close()
        raise HTTPException(404, "题目不存在")
    group = []
    if r["module"] == "ziliao" and r["material_hash"] and r["material_hash"] != "-":
        # 不带 ORDER BY id：无统计信息时规划器会为免排序选 (disabled,id) 索引扫全表；一组 ≤ 几题，Python 排
        group = sorted(
            conn.execute(
                "SELECT id, question FROM questions WHERE material_hash=? AND disabled=0",
                (r["material_hash"],),
            ).fetchall(),
            key=lambda g: g["id"],
        )[:8]
        if len(group) < 2:
            group = []
    similar = _similar_questions(conn, r, qid)
    conn.close()

    mod_name = _module_name(r["module"]) or r["module"] or ""
    topic = taxonomy.topic_index().get(r["tag3"] or "")
    qtext = (r["question"] or "").strip()
    try:
        options = json.loads(r["options"] or "{}")
    except ValueError:
        options = {}
    try:
        opt_imgs = json.loads(r["option_imgs"] or "{}")
    except ValueError:
        opt_imgs = {}
    from app.services.qbank_integrity import parse_images_list

    img_html = ""
    all_imgs = parse_images_list(r["image"], r["extra_imgs"])
    if all_imgs:
        img_alt = _e(qtext[:40]) or "题目配图"
        img_tags = []
        for idx, im in enumerate(all_imgs):
            img_src = im if im.startswith("http") else _url(im)
            alt_i = img_alt if len(all_imgs) == 1 else f"{img_alt}（图{idx + 1}）"
            img_tags.append(
                f'<img src="{_e(img_src)}" alt="{alt_i}" style="max-width:100%;border-radius:8px;background:#fff;padding:4px;display:block;margin:8px 0" loading="lazy">'
            )
        img_html = "".join(img_tags)
        if r["image_credit"]:
            credit = _e(r["image_credit"])
            img_html += f'<p class="meta">图源：{credit}</p>'
    # 搜索访客的意图是「这道题」：选项本身可点（点即带着选择进练习页作答），答案不在首屏摊开
    practice_href = (
        f'{_e(SITE_BASE)}/app/#/pages/practice/practice?qid={qid}'
        f'{"&amp;tag3=" + quote(r["tag3"]) if r["tag3"] else ""}'
        f'{"&amp;module=" + quote(r["module"]) if r["module"] else ""}&amp;source=seo_q'
    )
    opt_parts = []
    for k, v in sorted(options.items()):
        oimgs = opt_imgs.get(k) if isinstance(opt_imgs, dict) else None
        if isinstance(oimgs, str):
            oimgs = [oimgs]
        oimg_html = "".join(
            f'<img src="{_e(u if u.startswith("http") else _url(u))}" alt="选项{_e(k)}配图" style="max-width:100%;max-height:140px;vertical-align:middle;margin-left:6px;border-radius:4px" loading="lazy">'
            for u in (oimgs or []) if isinstance(u, str) and u
        )
        opt_parts.append(
            f'<a class="opt" href="{practice_href}&amp;pick={_e(k)}" rel="nofollow">'
            f'<b>{_e(k)}.</b> {_e(v)}{oimg_html}</a>'
        )
    opts_html = "".join(opt_parts)
    cta_label = "做这道题，再来五道同考点 ›" if r["tag3"] else "去练习页做这道题 ›"
    cta_html = f'<a class="cta cta-w" href="{practice_href}">{cta_label}</a>'
    hs = (r["hs_explanation"] or "").strip()
    raw_exp = (r["explanation"] or "").strip()
    explanation = hs or raw_exp
    hs_html = _e(hs).replace("\n", "<br>")
    raw_html = _e(raw_exp).replace("\n", "<br>")
    # 与 H5 exp-dup.js isExplanationCovered 同口径：原解析（≥20 字）已被 hs 整段包含时不再复读
    if hs and raw_exp and not (len(raw_exp) >= 20 and raw_exp in hs):
        exp_html = f"<p><b>花生十三方法解析</b></p><p>{hs_html}</p><p><b>原解析</b></p><p>{raw_html}</p>"
    elif hs:
        exp_html = f"<p><b>花生十三方法解析</b></p><p>{hs_html}</p>"
    else:
        exp_html = f"<p>{raw_html or '暂无解析'}</p>"
    src = " ".join(filter(None, [f'{r["exam_year"]}年' if r["exam_year"] else "", r["exam_region"] or "", "真题" if r["is_real"] else "练习题"]))
    group_html = "".join(
        (
            f'<li><b>本题</b> {_e(_snippet(g["question"], 60))}</li>'
            if g["id"] == qid
            else f'<li><a href="/tiku/q/{g["id"]}">{_e(_snippet(g["question"], 60))}</a></li>'
        )
        for g in group
    )
    sim_html = "".join(
        f'<li><a href="/tiku/q/{s["id"]}">{_e(_snippet(s["question"], 60))}</a></li>'
        for s in similar
    )
    crumbs = [("题库", "/tiku/"), (mod_name, f'/tiku/{r["module"]}/')]
    topic_link = (
        f' · <a href="{_e(_topic_path(r["tag3"]))}">{_e(topic["name"])}</a>' if topic else ""
    )
    if r["submodule"]:
        crumbs.append((r["submodule"], _sub_path(r["module"], r["submodule"])))
    crumbs.append(("题目", None))
    topic_note_html = ""
    if topic and (topic.get("desc") or topic.get("usage")):
        note_parts = " ".join(p for p in ((topic.get("desc") or "").strip(), (topic.get("usage") or "").strip()) if p)
        topic_note_html = f'<p class="meta"><b>考点速记（{_e(topic["name"])}）：</b>{_e(note_parts)}</p>'
    law_notice_html = ""
    if r["law_status"] == "deprecated":
        law_notice_html = '<p class="meta">提示：本题涉及《民法典》施行前旧法条文，现行口径请以《民法典》为准，仅供历年真题对照。</p>'
    body = (
        _crumb(crumbs)
        + f'<article class="card"><h1>{_e(qtext[:40])}{"…" if len(qtext) > 40 else ""}</h1>'
        + f'<p class="meta">{_e(mod_name)}{" · " + _e(r["submodule"]) if r["submodule"] else ""}'
        + topic_link
        + f" · {_e(src)}</p>"
        + law_notice_html
        + f"<p>{_e(qtext)}</p>"
        + img_html
        + '<p class="meta">点选项就能作答，不用注册；做错的题会记进错题本。</p>'
        + opts_html
        + '<details class="ans"><summary>先想一想，再看答案与解析</summary>'
        + f'<p><b>正确答案：{_e(r["answer"] or "见解析")}</b></p>{exp_html}'
        + cta_html
        + "</details>"
        + topic_note_html
        + (
            f'<p><a href="{_e(_topic_path(r["tag3"]))}">更多「{_e(topic["name"])}」考点题目 ›</a></p>'
            if topic
            else ""
        )
        + "</article>"
        + (
            f'<section class="card"><h2>同材料题组（共 {len(group)} 题）</h2><ul class="qlist">{group_html}</ul></section>'
            if group_html
            else ""
        )
        + (
            f'<section class="card noprint"><h2>同考点相似题</h2><ul class="qlist">{sim_html}</ul>'
            + (
                f'<p><a href="{_e(_topic_path(r["tag3"]))}">查看「{_e(topic["name"])}」考点全部题目 →</a></p>'
                if topic
                else ""
            )
            + "</section>"
            if sim_html
            else ""
        )
        + "<!--QCOMMENTS-->"
    )
    title_head = qtext.replace("\n", " ")[:50].rstrip("_ ") or f"行测题 #{qid}"
    ua_raw = r["updated_at"]
    if isinstance(ua_raw, (int, float)) and ua_raw > 0:
        date_mod = time.strftime("%Y-%m-%d", time.gmtime(ua_raw))
    elif isinstance(ua_raw, str) and len(ua_raw) >= 10:
        date_mod = ua_raw[:10]
    else:
        date_mod = ""
    kw_list = list(
        dict.fromkeys(
            k for k in (mod_name, r["submodule"] or "", topic["name"] if topic else "", "公务员考试", "行测真题" if r["is_real"] else "行测题库")
            if k
        )
    )
    # 站方单一解析的练习题不是 Q&A 社区页（Google QAPage 内容准则明确列为无效用例），
    # 按 schema.org 教育资源建模：LearningResource ⊃ Question(选择题)，选项为 suggestedAnswer
    jsonld = {
        "@context": "https://schema.org",
        "@type": "LearningResource",
        "name": title_head,
        "url": _url(f"/tiku/q/{qid}"),
        "inLanguage": "zh-CN",
        "isAccessibleForFree": True,
        "learningResourceType": "真题" if r["is_real"] else "练习题",
        "educationalUse": "练习与真题解析",
        "educationalLevel": "公务员考试",
        "keywords": ",".join(kw_list),
        "about": {"@type": "Thing", "name": topic["name"] if topic else mod_name},
        "publisher": _org_ld(),
        "isPartOf": {"@type": "WebSite", "name": "答岸", "url": SITE_BASE},
        "hasPart": {
            "@type": "Question",
            "eduQuestionType": "Multiple choice",
            "name": title_head,
            "text": qtext,
            "suggestedAnswer": [
                {"@type": "Answer", "position": i + 1, "text": f"{k}. {v}"}
                for i, (k, v) in enumerate(sorted(options.items()))
            ],
            "acceptedAnswer": {
                "@type": "Answer",
                "text": f'正确答案：{r["answer"] or ""}。{explanation[:1500]}',
            },
        },
    }
    if date_mod:
        jsonld["dateModified"] = date_mod
    if topic and topic.get("desc"):
        jsonld["teaches"] = topic["desc"]
    src_prefix = (f'{r["exam_year"]}年' if r["exam_year"] else "") + (r["exam_region"] or "")
    page_title = (
        f"{title_head}_{src_prefix}{mod_name}真题及答案解析_答岸"
        if r["is_real"]
        else f"{title_head}_{mod_name}题库及解析_答岸"
    )
    return _page(
        page_title,
        _question_description(r, mod_name, topic["name"] if topic else None),
        f"/tiku/q/{qid}",
        body,
        [jsonld, _breadcrumb_ld(crumbs)],
    )

