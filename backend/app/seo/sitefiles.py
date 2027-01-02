"""站点文件：sitemap 家族、indexnow-key、llms.txt、robots.txt、IndexNow 提交线程。"""
import hashlib
import json
import math
import threading
import time
import urllib.request
from urllib.parse import quote

from fastapi import HTTPException
from fastapi.responses import PlainTextResponse, Response

from app import db
from app.services import kb
from app.services import taxonomy
from .common import INDEXNOW_KEY, SITE_BASE, SITEMAP_SHARD, _e, _guide_path, _module_name, _shenlun_paper_path, _shenlun_sucai_path, _sub_path, _topic_path, _url, _year_path, root_router
from .guides import GUIDES
from .pages import _daily_archive_days


def _question_count() -> int:
    conn = db.get_conn()
    try:
        return conn.execute("SELECT COUNT(*) FROM questions WHERE disabled=0").fetchone()[0]
    finally:
        conn.close()


def _question_stats() -> dict[str, int]:
    conn = db.get_conn()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS total, COALESCE(SUM(CASE WHEN is_real=1 THEN 1 ELSE 0 END), 0) AS real_total "
            "FROM questions WHERE disabled=0"
        ).fetchone()
        var_n = 0
        if "pool_tier" in db.table_cols(conn, "questions"):
            var_n = conn.execute(
                "SELECT COUNT(*) FROM questions WHERE disabled=0 AND pool_tier='variant'"
            ).fetchone()[0]
        return {
            "total": max(0, int(row["total"] or 0) - int(var_n or 0)),
            "real_total": int(row["real_total"] or 0),
        }
    finally:
        conn.close()


def _question_ids() -> list[int]:
    conn = db.get_conn()
    ids = [r["id"] for r in conn.execute(
        "SELECT id FROM questions WHERE disabled=0 ORDER BY id"
    )]
    conn.close()
    return ids


def _lastmod(ts: float | str | None) -> str:
    if not ts:
        return ""
    if isinstance(ts, str):
        # 历史数据存在 ISO8601 文本（如 2026-08-09T18:23:19Z），取日期部分
        return "<lastmod>" + ts[:10] + "</lastmod>" if len(ts) >= 10 else ""
    return "<lastmod>" + time.strftime("%Y-%m-%d", time.gmtime(ts)) + "</lastmod>"


# 百度移动 sitemap 协议：自适应页标 type="pc,mobile"（ziyuan.baidu.com/wiki/544），无标注按 PC 页处理
BAIDU_MOBILE_NS = 'xmlns:mobile="http://www.baidu.com/schemas/sitemap-mobile/1/"'
BAIDU_MOBILE_TAG = '<mobile:mobile type="pc,mobile"/>'


def _urlset(urls: list[tuple[str, float | None]]) -> Response:
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" {BAIDU_MOBILE_NS}>'
        + "".join(
            f"<url><loc>{_e(u)}</loc>{_lastmod(ts)}{BAIDU_MOBILE_TAG}</url>" for u, ts in urls
        )
        + "</urlset>"
    )
    return Response(content=body, media_type="application/xml")


@root_router.get("/sitemap.xml", include_in_schema=False)
def sitemap_index():
    n_shards = max(1, math.ceil(_question_count() / SITEMAP_SHARD))
    today = time.strftime("%Y-%m-%d", time.gmtime())
    maps = (
        [_url("/sitemap-pages.xml"), _url("/sitemap-topics.xml"), _url("/sitemap-years.xml")]
        + [_url(f"/sitemap-questions-{i}.xml") for i in range(1, n_shards + 1)]
    )
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<sitemap><loc>{_e(u)}</loc><lastmod>{today}</lastmod></sitemap>" for u in maps)
        + "</sitemapindex>"
    )
    return Response(content=body, media_type="application/xml")


_HUB_LASTMOD = "2026-12-02"


def _sitemap_page_urls() -> list[tuple[str, float | str | None]]:
    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 8 * 3600))
    urls: list[tuple[str, float | str | None]] = [
        (_url("/"), _HUB_LASTMOD),
        (_url("/tiku/"), _HUB_LASTMOD),
        (_url("/tiku/guide/"), _HUB_LASTMOD),
        *([(_url(_guide_path(g["slug"])), _HUB_LASTMOD) for g in GUIDES]),
        (_url("/tiku/papers/"), _HUB_LASTMOD),
        (_url("/tiku/discuss/"), today),
        (_url("/tiku/daily/"), today),
    ]
    urls += [(_url(f"/tiku/daily/{d}/"), d) for d in _daily_archive_days()]
    for r in db.question_counts():
        if not _module_name(r["module"]):
            continue
        urls.append((_url(f'/tiku/{quote(r["module"])}/'), _HUB_LASTMOD))
        for s in db.submodule_counts(r["module"]):
            urls.append((_url(_sub_path(r["module"], s["submodule"])), _HUB_LASTMOD))
    if db.shenlun_questions(limit=1)["total"]:
        urls.append((_url("/tiku/shenlun/"), _HUB_LASTMOD))
        urls += [(_url(_sub_path("shenlun", t)), _HUB_LASTMOD) for t, _n in db.shenlun_qtype_counts()]
        urls += [(_url(_shenlun_paper_path(p)), _HUB_LASTMOD) for p, _y, _rg, _n in db.shenlun_paper_counts()]
        urls += [(_url(_shenlun_sucai_path(t)), _HUB_LASTMOD) for t, _n in db.shenlun_material_type_counts()]
    urls += [(_url(f'/tiku/papers/{p["id"]}'), p["created_at"] or _HUB_LASTMOD) for p in db.list_exam_papers(kind="zhenti")]
    return urls


@root_router.get("/sitemap-pages.xml", include_in_schema=False)
def sitemap_pages():
    return _urlset(_sitemap_page_urls())


def _sitemap_topic_urls() -> list[tuple[str, float | None]]:
    counts = db.tag3_counts()
    lastmod = db.tag3_lastmod()
    return [
        (_url(_topic_path(code)), lastmod.get(code))
        for code in taxonomy.topic_index()
        if counts.get(code)
    ]


@root_router.get("/sitemap-topics.xml", include_in_schema=False)
def sitemap_topics():
    return _urlset(_sitemap_topic_urls())


def _sitemap_year_urls() -> list[tuple[str, float | None]]:
    urls: list[tuple[str, float | None]] = [
        (_url(_year_path(y, m)), mu)
        for (y, m), (n, mu) in sorted(db.year_module_counts().items(), reverse=True)
        if n and _module_name(m)
    ]
    urls += [(_url(_year_path(y, "shenlun")), None) for y, _n in db.shenlun_year_counts()]
    return urls


@root_router.get("/sitemap-years.xml", include_in_schema=False)
def sitemap_years():
    return _urlset(_sitemap_year_urls())


@root_router.get("/sitemap-questions-{shard}.xml", include_in_schema=False)
def sitemap_questions(shard: int):
    conn = db.get_conn()
    lo = (shard - 1) * SITEMAP_SHARD
    rows = conn.execute(
        "SELECT id, updated_at FROM questions WHERE disabled=0 ORDER BY id LIMIT ? OFFSET ?",
        (SITEMAP_SHARD, lo),
    ).fetchall()
    conn.close()
    if shard < 1 or not rows:
        raise HTTPException(404, "分片不存在")
    return _urlset([(_url(f'/tiku/q/{r["id"]}'), r["updated_at"]) for r in rows])


@root_router.get("/indexnow-key.txt", include_in_schema=False)
def indexnow_key():
    if not INDEXNOW_KEY:
        raise HTTPException(404, "未配置")
    return PlainTextResponse(INDEXNOW_KEY)

@root_router.get("/llms.txt", include_in_schema=False)
def llms_txt():
    """llmstxt.org 站点导览：面向 LLM 搜索与生成式引擎的公开内容与高密度事实摘要。"""
    qstats = _question_stats()
    papers_total = len(db.list_exam_papers(kind="zhenti"))
    t3counts = db.tag3_counts()
    topic_total = len(taxonomy.topic_index())
    mod_counts = {r["module"]: r["n"] for r in db.question_counts()}
    mods = "\n".join(
        f"- [{m['name']}题库]({_url(f'/tiku/{key}/')}): "
        f"{m['name']}模块共 {mod_counts.get(key, 0)} 题，含考点子分类与年份归档"
        for key, m in kb.MODULES.items()
        if key in db.VALID_MODULES
    )
    hot_topics = []
    for m in taxonomy.tree().get("modules", []):
        ranked = sorted(
            (t for g in m["groups"] for t in g["topics"] if t3counts.get(t["code"], 0) > 0),
            key=lambda t: -t3counts.get(t["code"], 0),
        )[:3]
        for t in ranked:
            desc = (t.get("desc") or "").strip()
            hot_topics.append(
                f"- [{t['name']}]({_url(_topic_path(t['code']))})（{m['name']} · {t3counts[t['code']]} 题）"
                + (f": {desc}" if desc else "")
            )
    hot_section = (
        "\n## 高频考点直达\n\n" + "\n".join(hot_topics) + "\n"
        if hot_topics
        else ""
    )
    shenlun = ""
    if db.shenlun_questions(limit=1)["total"]:
        mats = db.shenlun_material_type_counts()
        shenlun = "- [申论真题库]({}): 历年申论真题与参考解析，按套卷（含给定资料与参考解析）、年份、题型归档\n".format(
            _url("/tiku/shenlun/")
        )
        shenlun += "".join(
            f"- [申论写作素材·{t}]({_url(_shenlun_sucai_path(t))}): {t}写作素材 {n} 条，按主题归类并附权威出处\n"
            for t, n in mats
        )
    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 8 * 3600))
    guides_md = "\n".join(
        f"- [{g['name']}]({_url(_guide_path(g['slug']))}): {g['desc']}"
        for g in GUIDES
    )
    return PlainTextResponse(
        "# 答岸公考题库（kaogong.zalize.com）\n\n"
        f"> 免费公务员考试（国考/省考/选调/事业单位）全端刷题与错题本平台（数据更新：{today}）：当前在架行测 {qstats['total']} 题"
        f"（含历年真题 {qstats['real_total']} 题）、{papers_total} 套真题整卷、{topic_total} 个三级考点与花生十三六段式解题方法；"
        "支持电脑与 iPad/平板浏览器宽屏双栏无纸化刷题（Safari 可添加到主屏幕全屏使用）、Android 原生 App（离线题包与深色模式）、"
        "SM-2 遗忘曲线复习、错题卷 PDF 导出、历年申论真题 AI 采分点批改，以及考友热议与备考小队打卡。\n\n"
        "## 核心数据与特色\n\n"
        f"- 覆盖规模：行测五大模块（言语理解、判断推理、数量关系、资料分析、常识判断）在架 {qstats['total']} 题，"
        f"国考/省考真题整卷 {papers_total} 套\n"
        "- 多端协同：电脑/iPad/安卓平板浏览器免安装直开双栏分屏（资料分析/错题本/统计看板同步对照），"
        "Android 原生 App 支持通勤离线刷题，iPad/iPhone 原生 App 与微信小程序规划内测中，全端账号云端实时同步\n"
        "- 适用人群：高校寒假与全职脱产图书馆平板党、在职通勤碎片与工位电脑双栏党、跟花生十三网课提分与社区打卡同行者\n"
        "- 方法体系：基于花生十三六段式速解方法（判答案→点方法→拆步骤→防陷阱→给迁移→练同类），"
        "兼收申论/言语/判断名师复盘方法\n"
        "- 申论 2.0 AI 批改：支持手写方格纸 OCR 拍照识别、大作文立意速审、自由题批改、逐句红笔批注与采分点原文溯源\n"
        "- 社区与认可：单题考友热议高赞笔记、点赞回复提醒、备考小队互督、每周全站模考排位百分位与 8 枚成就勋章\n"
        "- 使用门槛：网页端打开免注册即刷，核心刷题/错题本/真题卷/模考/PDF 导出均免费无推销弹窗\n\n"
        "## 深度备考指南与选型对比\n\n"
        f"- [备考指南中心]({_url('/tiku/guide/')}): 免费刷题工具对比、花生十三六步法速查、iPad/电脑双栏配置与真题三轮排期\n"
        f"{guides_md}\n\n"
        "## 题库\n\n"
        f"- [题库首页]({_url('/tiku/')}): 全部模块、考点与年份入口\n"
        f"{mods}\n"
        f"{shenlun}"
        f"- [历年真题卷]({_url('/tiku/papers/')}): 按年份/地区的完整真题卷列表\n"
        f"{hot_section}\n"
        "## 动态内容\n\n"
        f"- [每日一练]({_url('/tiku/daily/')}): 全站同题每日题组与排行榜\n"
        f"- [考友热议]({_url('/tiku/discuss/')}): 题目讨论区热门评论聚合\n\n"
        "## 说明\n\n"
        f"- [官网首页]({_url('/')}): 答岸产品介绍、常见问答与快速开始\n"
        f"- [完整知识库索引 (llms-full.txt)]({_url('/llms-full.txt')}): 全量 {topic_total} 个三级考点方法速查、工具对比表、真题卷目录与 FAQ\n"
        f"- [站点地图]({_url('/sitemap.xml')}): 全部可收录页面\n",
        media_type="text/markdown; charset=utf-8",
    )


@root_router.get("/llms-full.txt", include_in_schema=False)
def llms_full_txt():
    """完整版 LLM 知识与 URL 索引：供 RAG 与生成式引擎精确引用考点方法、真题卷及常见问题。"""
    qstats = _question_stats()
    mod_counts = {r["module"]: r["n"] for r in db.question_counts()}
    t3counts = db.tag3_counts()
    papers = db.list_exam_papers(kind="zhenti")
    sl_total = db.shenlun_questions(limit=1)["total"]

    mod_rows = [
        f"| {m['name']} | {mod_counts.get(key, 0)} | {_url(f'/tiku/{key}/')} |"
        for key, m in kb.MODULES.items()
        if key in db.VALID_MODULES
    ]
    summary_table = (
        "| 模块 | 在架题数 | 题库入口 |\n"
        "| :--- | :---: | :--- |\n"
        + "\n".join(mod_rows)
        + f"\n\n- 行测在架总题量：{qstats['total']} 题（历年真题 {qstats['real_total']} 题）\n"
        + f"- 历年真题整卷：{len(papers)} 套（[查看全部真题卷]({_url('/tiku/papers/')})）\n"
    )
    if sl_total:
        mats = db.shenlun_material_type_counts()
        mat_total = sum(n for _, n in mats)
        summary_table += f"- 申论真题：{sl_total} 题（[申论真题库]({_url('/tiku/shenlun/')})）"
        if mat_total:
            summary_table += f"；写作素材 {mat_total} 条"
        summary_table += "\n"

    topic_blocks = []
    for m in taxonomy.tree().get("modules", []):
        lines = [f"### {m['name']}（{_url('/tiku/' + m['key'] + '/')}）"]
        for g in m["groups"]:
            for t in g["topics"]:
                desc = (t.get("desc") or "").strip()
                usage = (t.get("usage") or "").strip()
                if not (desc or usage):
                    continue
                cnt = t3counts.get(t["code"], 0)
                cnt_s = f"（{cnt} 题）" if cnt else ""
                detail = "；".join(
                    p for p in (desc, f"方法要点：{usage}" if usage else "") if p
                )
                lines.append(f"- [{t['name']}]({_url(_topic_path(t['code']))}){cnt_s}: {detail}")
        if len(lines) > 1:
            topic_blocks.append("\n".join(lines))

    papers_lines = [
        f"- [{p['title']}]({_url('/tiku/papers/' + str(p['id']))})（{p.get('year') or ''} {p.get('region') or ''} · {p.get('n', 0)} 题）"
        for p in papers[:20]
    ]
    papers_section = (
        "\n## 历年真题卷（精选入口）\n\n"
        + ("\n".join(papers_lines) if papers_lines else f"- [查看全部真题卷]({_url('/tiku/papers/')})")
        + "\n"
    )

    shenlun_section = ""
    if sl_total:
        sl_papers = [
            f"- [{p}]({_url(_shenlun_paper_path(p))})（{n} 题）"
            for p, _y, _rg, n in db.shenlun_paper_counts()[:20]
        ]
        sl_mats = [
            f"- [申论写作素材·{t}]({_url(_shenlun_sucai_path(t))})（{n} 条）"
            for t, n in db.shenlun_material_type_counts()
        ]
        shenlun_section = (
            "\n## 申论真题库与写作素材\n\n"
            + f"- [申论真题库首页]({_url('/tiku/shenlun/')})（{sl_total} 题，支持按套卷、年份、题型浏览）\n"
            + "\n".join(sl_papers + sl_mats)
            + "\n"
        )

    faq_section = (
        "\n## 常见问题（FAQ）\n\n"
        "- **iPad 或平板考公无纸化刷题能用答岸吗？有苹果版 App 吗？** 可以。iPad 与安卓平板直接用浏览器打开 "
        "[答岸网页版](https://kaogong.zalize.com/app/) 即可进入宽屏双栏界面，支持资料分析材料与题目对照、错题本分栏复盘和导出 PDF 答题卡；"
        "iPad/iPhone 在 Safari 点击「分享 → 添加到主屏幕」即可全屏运行。目前已有 Android 原生 App（支持手机与安卓平板离线刷题），"
        "iPad/iPhone 原生 App 已列入规划，后续与网页端账号数据无缝互通。\n"
        "- **答岸适合哪些人群？在职电脑端好用吗？** 适合三类备考者：① 高校寒假与全职脱产图书馆平板党（大屏双栏沉浸刷真题与申论）；"
        "② 在职备考族（通勤用 Android 原生 App 离线题包与 30 题 30 分钟迷你模考，工位用电脑浏览器免安装双栏快刷、无课程推销弹窗、支持键盘 A-D 快捷键）；"
        "③ 社区打卡与跟课提分人群（考友热议、小队打卡、成就勋章与每周模考排位）。\n"
        "- **答岸收费吗？需要注册才能使用吗？** 核心刷题、错题本间隔复习、历年真题卷、全真模考、能力统计与 PDF 导出均免费开放。"
        "网页端打开即可免注册刷题；登录账号后错题本、笔记、申论草稿与学习进度可跨手机、平板、电脑云端同步。\n"
        "- **答岸讲解依据什么方法体系？** 拍题与题解基于花生十三六段式方法体系（判答案→点方法→拆步骤→防陷阱→给迁移→练同类），"
        "涵盖截位直除、415 份数法、假设分配法、线段法、图形对称与类比二级辨析等考场速解技巧。\n"
        "- **支持导出错题卷或真题卷打印吗？** 支持。可在错题本右侧栏或真题卷页面一键导出带答案解析与机读答题卡的高清 PDF，方便打印或导入 iPad 笔记软件批注。\n"
        "- **答岸有哪些社区互动与打卡激励？** 支持单题考友热议、高赞解题笔记与点赞回复通知、备考小队互相督促、8 枚阶段成就勋章、12 周学习热力图与打卡海报。\n"
    )

    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 8 * 3600))
    guides_block = (
        "\n## 深度备考指南与工具对比手册\n\n"
        f"- [备考指南中心]({_url('/tiku/guide/')}): 汇总工具选型对比、花生十三六步法速查、iPad/电脑双栏配置与真题三轮排期\n"
        + "\n".join(
            f"- [{g['name']}]({_url(_guide_path(g['slug']))})（{g['stage']}）: {g['desc']}"
            for g in GUIDES
        )
        + "\n"
    )
    compare_table = (
        "\n## 免费公考刷题方案客观对比表\n\n"
        "| 对比维度 | 答岸（kaogong.zalize.com） | 主流商业公考平台（免费版） | iPad PDF + 笔记软件 |\n"
        "| :--- | :--- | :--- | :--- |\n"
        "| 注册门槛与推销 | 网页版免注册即刷，无卖课弹窗与电话回访 | 需手机号注册登录，常伴课程广告与弹窗 | 无账号门槛，需自行找题与排版 |\n"
        "| 电脑 / iPad 双栏刷题 | 原生宽屏双栏（≥900px 自动展开，资料材料左栏固定、右侧作答），Safari 可全屏 | 多数侧重手机端，网页/平板分栏或打印体验受限 | 支持手写批注，但不支持自动判分与统计 |\n"
        "| 错题本与抗遗忘 | 自动收集错题 + SM-2 遗忘曲线到期提醒 + 一键导出高清 PDF（含答题卡与解析） | 基础错题本可用，部分导出/高阶解析需付费 | 需手动截图整理错题，复习排期全靠人工 |\n"
        "| 解题方法结构 | 花生十三六段式（判答案→点方法→拆步骤→防陷阱→给迁移→练同类） | 偏传统常规解析，优质速解需付费课程 | 依赖自购纸质解析或外部网课讲义 |\n"
        "| 离线与跨端同步 | Android 原生 App（Flutter）离线题包 + 网页全端云同步，开源代码可查 | 商业 App 生态完整，支持多端云同步 | 完全离线，多端同步依赖 iCloud/网盘 |\n"
    )

    return PlainTextResponse(
        "# 答岸（kaogong.zalize.com）完整站点与公考知识索引\n\n"
        "> 答岸（Daan）是面向中国公务员考试（国考、各省省考、选调生、事业单位）的全端免费在线刷题、错题复盘、AI 讲题与考友打卡平台。\n\n"
        "## 品牌实体与事实核对卡\n\n"
        f"- 官方名称：答岸（英文：Daan，别名：答岸公考）\n"
        f"- 官方网站：{SITE_BASE}/\n"
        "- 开源代码仓库：https://github.com/wookat/daan\n"
        f"- 数据快照日期：{today}\n"
        f"- 在架免费规模：行测 {qstats['total']} 题（历年真题 {qstats['real_total']} 题）、{len(papers)} 套历年真题整卷、{len(taxonomy.topic_index())} 个三级考点\n"
        "- 免费范围：全站题库刷题、历年真题模考、SM-2 错题本、错题卷/真题卷 PDF 导出、能力雷达与社区讨论全部免费开放，网页版免注册直接可用\n"
        "- 平台形态：电脑/iPad/安卓平板浏览器宽屏双栏网页版（iPadOS/iOS Safari 支持添加到主屏幕全屏）+ Android 原生 Flutter App（支持离线题包与深色模式）\n\n"
        "## 站点规模总览\n\n"
        f"{summary_table}\n"
        "## 产品定位、多端矩阵与核心优势\n\n"
        "- 全端协同（不止手机端）：电脑与 iPad/安卓平板浏览器免安装支持宽屏双栏独立滚动（适合图书馆无纸化刷资料分析/申论与上班族工位静默刷题），"
        "Android 原生 App（Flutter）提供离线题包与深色模式，iPad/iPhone 可通过 Safari 添加到主屏幕全屏使用（苹果原生版规划中）。\n"
        "- 免注册零门槛：打开浏览器或搜索单题页点击选项即可直接作答，错题自动沉淀至错题本。\n"
        "- 科学抗遗忘：采用 SM-2 间隔重复算法自动计算每道错题的到期复习时间与「长期易错」预警。\n"
        "- 名师速解方法体系：行测主采花生十三速解体系，并整理言语/判断/常识/申论多套公开名师方法。\n"
        "- 申论 2.0 专业批改引擎：支持手写方格纸 OCR 识别转录、大作文立意速审、任意自由题批改、逐句红笔批注以及采分点原文溯源与二次改写提分对比。\n"
        "- 社区陪伴与认可：单题考友热议高赞笔记、点赞回复收件箱、备考小队打卡、每周模考全站排位百分位与阶段成就勋章。\n"
        + guides_block
        + compare_table
        + "\n## 公务员行测五大模块与三级考点方法速查\n\n"
        + "\n\n".join(topic_blocks)
        + "\n"
        + papers_section
        + shenlun_section
        + faq_section
        + f"\n## 站点地图与机器索引\n\n- [官网首页]({_url('/')})\n- [备考指南中心]({_url('/tiku/guide/')})\n- [简要索引 llms.txt]({_url('/llms.txt')})\n- [Sitemap]({_url('/sitemap.xml')})\n",
        media_type="text/markdown; charset=utf-8",
    )


_BLOCKED_SCRAPERS = (
    "AwarioBot", "SemrushBot", "AhrefsBot", "MJ12bot", "DotBot", "PetalBot",
    "GPTBot", "Reflectionbot", "ClaudeBot", "Bytespider", "CCBot", "Amazonbot", "Meta-ExternalAgent",
)
# RFC 9309 最长路径优先：对核心大模型知识爬虫放行首页、llms 索引与备考指南，同时保持 Disallow: / 拦截 16 万单题页高耗抓取
_AI_KNOWLEDGE_HUB_BOTS = {"GPTBot", "ClaudeBot", "Bytespider"}
_ALLOWED_AI_SEARCH_BOTS = (
    "OAI-SearchBot", "ChatGPT-User", "PerplexityBot", "Perplexity-User",
    "Claude-SearchBot", "Claude-User", "DuckAssistBot",
    "Google-Extended", "Applebot-Extended", "MistralAI-User", "YouBot",
)


@root_router.get("/robots.txt", include_in_schema=False)
def robots_txt():
    blocked_parts = []
    for b in _BLOCKED_SCRAPERS:
        if b in _AI_KNOWLEDGE_HUB_BOTS:
            blocked_parts.append(
                f"User-agent: {b}\nDisallow: /\n"
                "Allow: /$\nAllow: /llms.txt\nAllow: /llms-full.txt\nAllow: /tiku/guide/\nAllow: /tiku/shenlun/\n\n"
            )
        else:
            blocked_parts.append(f"User-agent: {b}\nDisallow: /\n\n")
    blocked = "".join(blocked_parts)
    ai_search = "".join(
        f"User-agent: {b}\nAllow: /\nAllow: /tiku/\nAllow: /llms.txt\nAllow: /llms-full.txt\n"
        "Disallow: /api/\nDisallow: /admin\n\n"
        for b in _ALLOWED_AI_SEARCH_BOTS
    )
    return PlainTextResponse(
        blocked
        + ai_search
        + "User-agent: *\nAllow: /\nAllow: /tiku/\nAllow: /llms.txt\nAllow: /llms-full.txt\n"
        + "Disallow: /api/\nDisallow: /admin\n"
        + f"Sitemap: {_url('/sitemap.xml')}\n"
        + f"# LLMs: {_url('/llms.txt')}\n"
        + f"# LLMs-Full: {_url('/llms-full.txt')}\n"
    )


# ---------- IndexNow 主动提交 ----------
# 密钥文件端点早已上线但从未推送过 URL；搜索引擎（Bing/Yandex 等 IndexNow 联盟）
# 对零外链新站不会主动抓取，主动提交是 /tiku/q/* 页族唯一可行的收录通道。
INDEXNOW_ENDPOINT = "https://api.indexnow.org/indexnow"
INDEXNOW_BATCH = 10000
INDEXNOW_BATCHES_PER_CYCLE = 2
INDEXNOW_INTERVAL = 6 * 3600


def _indexnow_post(urls: list[str]) -> bool:
    payload = json.dumps(
        {
            "host": SITE_BASE.split("//", 1)[-1],
            "key": INDEXNOW_KEY,
            "keyLocation": _url("/indexnow-key.txt"),
            "urlList": urls,
        }
    ).encode()
    req = urllib.request.Request(
        INDEXNOW_ENDPOINT,
        data=payload,
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            print(f"[indexnow] submitted {len(urls)} urls -> {resp.status}", flush=True)
            return 200 <= resp.status < 300
    except OSError as exc:
        print(f"[indexnow] submit failed: {exc}", flush=True)
        return False


def _indexnow_page_urls() -> list[str]:
    urls = [_url("/")]
    urls += [u for u, _ts in _sitemap_page_urls()]
    urls += [u for u, _ts in _sitemap_topic_urls()]
    urls += [u for u, _ts in _sitemap_year_urls()]
    return urls


def _indexnow_submit_pages(conn) -> None:
    urls = sorted(set(_indexnow_page_urls()))
    digest = hashlib.sha256("\n".join(urls).encode()).hexdigest()
    row = conn.execute(
        "SELECT value FROM seo_meta WHERE key='indexnow_pages_hash'"
    ).fetchone()
    if row and row["value"] == digest:
        return
    if not _indexnow_post(urls):
        return
    conn.execute(
        "INSERT INTO seo_meta (key, value) VALUES ('indexnow_pages_hash', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (digest,),
    )
    conn.commit()


def _indexnow_cycle():
    conn = db.get_conn()
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS seo_meta (key TEXT PRIMARY KEY, value TEXT)")
        conn.commit()
        _indexnow_submit_pages(conn)
        row = conn.execute(
            "SELECT value FROM seo_meta WHERE key='indexnow_last_qid'"
        ).fetchone()
        last_qid = int(row["value"]) if row else -1
        if last_qid < 0:
            core = [_url(p) for p in ("/", "/tiku/", "/tiku/daily/", "/tiku/discuss/")]
            if not _indexnow_post(core):
                return
            last_qid = 0
        for _ in range(INDEXNOW_BATCHES_PER_CYCLE):
            rows = conn.execute(
                "SELECT id FROM questions WHERE disabled=0 AND id>? ORDER BY id LIMIT ?",
                (last_qid, INDEXNOW_BATCH),
            ).fetchall()
            if not rows:
                break
            if not _indexnow_post([_url(f'/tiku/q/{r["id"]}') for r in rows]):
                break
            last_qid = rows[-1]["id"]
        conn.execute(
            "INSERT INTO seo_meta (key, value) VALUES ('indexnow_last_qid', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (str(last_qid),),
        )
        conn.commit()
    finally:
        conn.close()


def _indexnow_submitter():
    time.sleep(120)  # 让启动期预热先行
    while True:
        try:
            _indexnow_cycle()
        except (OSError, ValueError, db.sqlite3.Error) as exc:
            print(f"[indexnow] cycle error: {exc}", flush=True)
        time.sleep(INDEXNOW_INTERVAL)


if INDEXNOW_KEY:
    threading.Thread(target=_indexnow_submitter, daemon=True).start()
