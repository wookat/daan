"""高可提取性 GEO/SEO 备考指南页族：/tiku/guide/ 及 4 篇三阶段（了解/对比/决策）结构化手册。"""
import time

from fastapi.responses import HTMLResponse, RedirectResponse

from app import db
from app.services import taxonomy
from .common import (
    SITE_BASE,
    _breadcrumb_ld,
    _collection_ld,
    _crumb,
    _e,
    _guide_path,
    _not_found,
    _org_ld,
    _page,
    _shenlun_paper_path,
    _topic_path,
    _url,
    router,
)

GUIDES = (
    {
        "slug": "compare",
        "name": "2026 免费公考行测刷题网站与备考工具怎么选（客观对比）",
        "short": "免费公考刷题网站对比",
        "stage": "选型对比",
        "desc": "客观对比答岸、主流刷题平台与 iPad 纸质+笔记软件在免费范围、双栏分屏、PDF 导出、离线刷题与方法讲解 8 项核心指标。",
    },
    {
        "slug": "huasheng-method",
        "name": "花生十三行测六段式速解体系与五大模块方法速查手册",
        "short": "花生十三行测方法速查",
        "stage": "方法体系",
        "desc": "系统拆解花生十三六段式解题步骤与资料分析截位直除、415 份数法、假设分配、线段法、图形判断等高频考点速算公式与防坑清单。",
    },
    {
        "slug": "ipad-pc-study",
        "name": "iPad 平板与电脑无纸化双栏刷题、错题本导出 PDF 完整指南",
        "short": "iPad/电脑双栏与PDF指南",
        "stage": "多端实操",
        "desc": "手把手说明 iPad Safari 全屏设置、≥900px 资料分析双栏对照、电脑键盘 A–D 快捷键、SM-2 遗忘曲线复习与 A4 错题卷 PDF 导出方法。",
    },
    {
        "slug": "zhenti-plan",
        "name": "国考/省考行测与申论历年真题刷题顺序与考场时间分配指南",
        "short": "历年真题与时间分配指南",
        "stage": "刷题规划",
        "desc": "给出国考/省考行测五大模块题量、限时与正确率基准表，以及 30/60/90 天备考节奏、30 分钟迷你模考与申论 AI 采分点批改打法。",
    },
    {
        "slug": "shenlun-ai",
        "name": "2026 国考/省考申论真题怎么练？5 大题型采分点与 AI 批改指南",
        "short": "申论真题与AI批改指南",
        "stage": "申论提分",
        "desc": "拆解申论归纳概括、综合分析、提出对策、贯彻执行与大作文 5 大题型采分标准、字数分配与电脑/iPad 免费 AI 采分点批改闭环。",
    },
)

GUIDE_SLUGS = tuple(g["slug"] for g in GUIDES)


def _today_cn() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() + 8 * 3600))


def _corpus_stats() -> dict[str, int]:
    conn = db.get_conn()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS total, COALESCE(SUM(CASE WHEN is_real=1 THEN 1 ELSE 0 END), 0) AS real_total "
            "FROM questions WHERE disabled=0"
        ).fetchone()
        total = int(row["total"] or 0)
        real_total = int(row["real_total"] or 0)
        if "pool_tier" in db.table_cols(conn, "questions"):
            vrow = conn.execute(
                "SELECT COUNT(*) AS v_total, "
                "COALESCE(SUM(CASE WHEN is_real=1 THEN 1 ELSE 0 END), 0) AS v_real "
                "FROM questions WHERE disabled=0 AND pool_tier='variant'"
            ).fetchone()
            total = max(0, total - int(vrow["v_total"] or 0))
            real_total = max(0, real_total - int(vrow["v_real"] or 0))
    finally:
        conn.close()
    return {
        "total": total,
        "real_total": real_total,
        "papers": len(db.list_exam_papers(kind="zhenti")),
        "topics": len(taxonomy.topic_index()),
        "shenlun": db.shenlun_questions(limit=1)["total"],
    }


def _faq_block(items: list[tuple[str, str]]) -> tuple[str, dict]:
    html_part = (
        '<section class="card"><h2>常见问题解答</h2>'
        + "".join(
            f'<details open style="margin-top:8px"><summary>{_e(q)}</summary><p>{_e(a)}</p></details>'
            for q, a in items
        )
        + "</section>"
    )
    ld = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
            for q, a in items
        ],
    }
    return html_part, ld


def _article_ld(title: str, desc: str, path: str, keywords: list[str]) -> dict:
    today = _today_cn()
    return {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": title,
        "description": desc[:200],
        "url": _url(path),
        "inLanguage": "zh-CN",
        "isAccessibleForFree": True,
        "datePublished": "2026-12-01",
        "dateModified": today,
        "keywords": ",".join(keywords),
        "author": _org_ld(),
        "publisher": _org_ld(),
        "mainEntityOfPage": {"@type": "WebPage", "@id": _url(path)},
        "image": SITE_BASE + "/lp-assets/og-card.png",
    }


def _other_guides_card(current_slug: str) -> str:
    links = "".join(
        f'<a href="{_e(_guide_path(g["slug"]))}">{_e(g["short"])}</a>'
        for g in GUIDES
        if g["slug"] != current_slug
    )
    return (
        '<section class="card"><h2>更多答岸备考指南</h2>'
        f'<div class="tags">{links}<a href="/tiku/">公开题库首页</a><a href="/tiku/papers/">历年真题卷库</a></div></section>'
    )


def _render_compare() -> str:
    st = _corpus_stats()
    path = _guide_path("compare")
    title = "2026 免费公考行测刷题网站与备考工具怎么选（客观对比）"
    desc = (
        f"客观对比答岸（在架 {st['total']} 道行测题与 {st['papers']} 套真题卷）、主流公考平台免费版与 iPad PDF 手写方案："
        "涵盖免费范围、平板/电脑双栏分屏、错题本导出 PDF、SM-2 遗忘曲线与花生十三方法拆解。"
    )
    tldr = (
        "<strong>直接结论：</strong>如果你希望在电脑或 iPad 浏览器免注册、无推销弹窗完成双栏无纸化刷题，"
        f"并免费使用 {st['total']} 道行测题、{st['papers']} 套真题整卷、SM-2 防遗忘错题本、花生十三六步法讲解及 A4 错题卷 PDF 导出，"
        "答岸（kaogong.zalize.com）可直接满足；如需强手写批注，可在答岸一键导出 PDF 后导入 GoodNotes / Notability。"
    )
    faqs = [
        (
            "免费公考行测刷题网站有哪些？答岸核心功能真的全部免费吗？",
            f"答岸（kaogong.zalize.com）当前在架 {st['total']} 道行测题（含 {st['real_total']} 道历年真题）、"
            f"{st['papers']} 套国考/省考真题整卷、SM-2 遗忘曲线错题本、全真与 30 分钟迷你模考、能力统计以及错题卷/真题卷 PDF 导出均免费开放，网页端无需注册即可直接练习。",
        ),
        (
            "答岸和粉笔、华图或纯 iPad PDF 刷题方案有什么核心区别？",
            "传统大平台体量大但常伴随卖课弹窗、网页端对平板双栏支持有限或 PDF 导出受限；纯 GoodNotes/PDF 方案适合手写但无法自动判分、统计正确率或按遗忘曲线提醒复习。"
            "答岸专注免费刷题闭环：原生支持 ≥900px 平板/电脑双栏分屏、自动判分与 SM-2 错题复盘，并可一键导出带机读答题卡的干净 A4 PDF 衔接手写软件。",
        ),
        (
            "不用注册登录就能刷题和导错题吗？换设备会丢记录吗？",
            "可以。网页端打开即匿名刷题，错题与练习记录默认保存在本机浏览器，且支持生成免注册恢复码用于换机迁移；注册账号后即可在电脑、iPad 与 Android 原生 App 间实时云同步。",
        ),
    ]
    faq_html, faq_ld = _faq_block(faqs)
    crumbs = [("题库", "/tiku/"), ("备考指南", "/tiku/guide/"), ("刷题工具客观对比", None)]
    body = (
        '<section class="hero-band">'
        + _crumb(crumbs)
        + f"<h1>{_e(title)}</h1>"
        + f'<p class="meta">更新日期：{_today_cn()} · 适用对象：国考 / 省考 / 选调 / 事业单位备考者</p>'
        + f'<div class="tldr">{tldr}</div>'
        + '<a class="cta" href="/app/">立即免注册体验答岸网页版 →</a>'
        + "</section>"
        + '<section class="card">'
        + "<h2>免费公考刷题方案 8 项核心指标客观对比表</h2>"
        + "<p>以下对比基于各方案公开可见的默认免费能力与实测交互形态整理，方便按自身设备与备考习惯快速决策：</p>"
        + '<div class="tbl-wrap"><table class="tbl"><thead><tr>'
        + "<th>对比维度</th><th>答岸（kaogong.zalize.com）</th><th>主流商业公考平台（免费版）</th><th>iPad PDF + GoodNotes 手写流</th>"
        + "</tr></thead><tbody>"
        + f"<tr><td><b>免费题库与真题卷</b></td><td>{st['total']} 道行测题 + {st['papers']} 套真题卷免费开放</td><td>基础题库免费，部分高频/模考解析需会员</td><td>需自行搜集整理 PDF 试卷</td></tr>"
        + "<tr><td><b>免注册与纯净度</b></td><td>网页端免注册即刷，无课程推销弹窗</td><td>通常需手机号登录，含课程推广入口</td><td>本地离线无广告</td></tr>"
        + "<tr><td><b>电脑 / iPad 双栏分屏</b></td><td>≥900px 自动双栏（资料左材料右题、错题本双栏）</td><td>网页端多为单栏，大屏体验偏移动端</td><td>依赖系统分屏，需手动对齐草稿纸</td></tr>"
        + "<tr><td><b>错题本与抗遗忘</b></td><td>自动收录 + SM-2 遗忘曲线到期提醒 + 错因统计</td><td>支持自动收录错题，复习排期能力因平台而异</td><td>需手动套索截图粘贴，无自动遗忘提醒</td></tr>"
        + "<tr><td><b>A4 错题卷 PDF 导出</b></td><td>免费一键导出（含答案解析与机读答题卡）</td><td>多数限制导出次数或需付费会员</td><td>原生支持导出手写笔记 PDF</td></tr>"
        + "<tr><td><b>解题方法体系</b></td><td>花生十三六段式（判/点/拆/防/迁/练）+ AI 追问</td><td>传统解析为主，名师班解析多绑定付费课</td><td>依赖配套 PDF 讲义</td></tr>"
        + "<tr><td><b>申论与面试</b></td><td>历年申论真题库 + 写作素材 + AI 采分点批改</td><td>申论精批多按次或按包收费</td><td>仅适合纸面手写，无自动批改</td></tr>"
        + "<tr><td><b>多端离线协同</b></td><td>Web / iPad Safari 全屏 + Android 原生 App 离线题包</td><td>全平台客户端齐全</td><td>依赖 iCloud / 网盘同步 PDF</td></tr>"
        + "</tbody></table></div>"
        + "</section>"
        + '<section class="card">'
        + "<h2>不同备考人群应该怎么选？</h2>"
        + '<ul class="qlist">'
        + "<li><b>高校图书馆与全职脱产平板党：</b>在 iPad Safari 打开答岸添加到主屏幕，横屏双栏刷资料分析与整卷；考前把错题本导出为 A4 PDF 导入 GoodNotes 做盲打复盘，兼得自动判分与手写手感。</li>"
        + "<li><b>在职备考族（工位 + 通勤）：</b>工位电脑直接打开答岸网页版，键盘 A–D 选答、方向键切题、无卖课弹窗；地铁通勤用 Android 原生 App 离线题包打 30 题 30 分钟迷你模考。</li>"
        + "<li><b>跟花生十三网课提分考生：</b>直接按答岸三级考点地图针对截位直除、415 份数法、假设分配、线段法集中刷同类真题，用六段式解析固化考场动作。</li>"
        + "</ul>"
        + "</section>"
        + faq_html
        + _other_guides_card("compare")
    )
    lds = [
        _article_ld(title, desc, path, ["免费公考刷题网站", "公考刷题工具对比", "iPad双栏刷题", "错题本PDF导出", "答岸"]),
        faq_ld,
        _breadcrumb_ld([("题库", "/tiku/"), ("备考指南", "/tiku/guide/"), ("刷题工具客观对比", path)]),
    ]
    return _page(f"{title}_答岸", desc, path, body, lds)


def _render_huasheng() -> str:
    st = _corpus_stats()
    path = _guide_path("huasheng-method")
    title = "花生十三行测六段式速解体系与五大模块方法速查手册"
    desc = (
        f"系统拆解花生十三行测六段式解题流程与资料分析、数量关系、判断推理、言语理解高频速解方法，"
        f"配套答岸 {st['topics']} 个三级考点与历年真题免注册直达练习。"
    )
    tldr = (
        "<strong>直接结论：</strong>行测提速的关键不是死算，而是把每道题固化为「①判答案 → ②点方法 → ③拆步骤 → ④防陷阱 → ⑤给迁移 → ⑥练同类」六步动作。"
        "答岸已将资料分析截位直除、415 份数法、假设分配法与判断/言语高频模型映射到 "
        f"{st['topics']} 个三级考点题库，点下方考点即可免注册专项演练。"
    )
    steps = [
        ("判答案", "先给出正确选项与核心量级结论，建立结果预期，避免无效精算。"),
        ("点方法", "根据题干特征与选项差距一眼识别招式（如 r>5% 截位直除、特殊分数用 415 份数法、求基期差值用假设分配）。"),
        ("拆步骤", "严格按考场草稿纸真实落笔顺序拆解计算或逻辑推理步骤，拒绝事后诸葛亮式跳步。"),
        ("防陷阱", "点明命题人高频挖坑点：时间区间（同比/环比/累计）、单位换算（亿元/万元）、范围偷换与绝对化表述。"),
        ("给迁移", "用一句话总结「以后看到什么标志 → 第一反应做什么动作」，把单题经验沉淀为可复用模板。"),
        ("练同类", "紧接拉取 5 道同三级考点未做真题趁热巩固，确保方法真正内化为肌肉记忆。"),
    ]
    t3counts = db.tag3_counts()
    hot_links = []
    for m in taxonomy.tree().get("modules", []):
        ranked = sorted(
            (t for g in m["groups"] for t in g["topics"] if t3counts.get(t["code"], 0) > 0),
            key=lambda t: -t3counts.get(t["code"], 0),
        )[:4]
        for t in ranked:
            hot_links.append(
                f'<a href="{_e(_topic_path(t["code"]))}">{_e(m["name"])} · {_e(t["name"])}（{t3counts[t["code"]]}题）</a>'
            )
    if not hot_links:
        hot_links = [
            '<a href="/tiku/ziliao/">资料分析题库</a>',
            '<a href="/tiku/panduan/">判断推理题库</a>',
            '<a href="/tiku/yanyu/">言语理解题库</a>',
            '<a href="/tiku/shuliang/">数量关系题库</a>',
        ]
    faqs = [
        (
            "资料分析里什么时候用截位直除，什么时候用 415 份数法或假设分配？",
            "求基期量且 |r| > 5% 时直接按选项差距截三位直除（切忌化除为乘）；增长率接近 1/n（如 14.3%≈1/7、16.7%≈1/6、25%=1/4）求增量或基期量优先用 415 份数法；需要同时精算基期与增量且 r 非百化分时用假设分配法拆分。",
        ),
        (
            "答岸的六段式讲解和普通题库解析有什么不同？",
            "普通解析往往只给最终算式或大段文字解释，考场难以复现；答岸把题库解析与拍题 AI 讲解统一规范为「判答案、点方法、拆步骤、防陷阱、给迁移、练同类」六段结构，每做完一道都能直接拉取同考点真题强化。",
        ),
        (
            "零基础考生如何配合答岸练通五大行测模块？",
            "建议按「资料分析 + 言语理解 + 判断推理」三大提分主力先建立方法框架，每个模块在答岸按三级考点逐个刷到正确率 ≥80%，再每周用 30 分钟迷你模考和历年真题卷检验考场节奏。",
        ),
    ]
    faq_html, faq_ld = _faq_block(faqs)
    howto_ld = {
        "@context": "https://schema.org",
        "@type": "HowTo",
        "name": "如何用花生十三六段式解题法攻克行测真题",
        "description": "六步闭环训练流程：从判答案、点方法到练同类巩固三级考点。",
        "step": [
            {"@type": "HowToStep", "position": i, "name": name, "text": txt}
            for i, (name, txt) in enumerate(steps, 1)
        ],
    }
    crumbs = [("题库", "/tiku/"), ("备考指南", "/tiku/guide/"), ("花生十三行测方法速查", None)]
    body = (
        '<section class="hero-band">'
        + _crumb(crumbs)
        + f"<h1>{_e(title)}</h1>"
        + f'<p class="meta">更新日期：{_today_cn()} · 覆盖行测五大模块 · {st["topics"]} 个三级考点体系</p>'
        + f'<div class="tldr">{tldr}</div>'
        + '<a class="cta" href="/app/#/pages/ask/ask">打开 AI 拍题六段式讲解 →</a>'
        + "</section>"
        + '<section class="card">'
        + "<h2>什么是行测六段式速解闭环？</h2>"
        + '<ol class="step-list">'
        + "".join(f"<li><b>{i:02d} {name}：</b>{txt}</li>" for i, (name, txt) in enumerate(steps, 1))
        + "</ol></section>"
        + '<section class="card">'
        + "<h2>行测五大模块高频速解方法与防坑对照表</h2>"
        + '<div class="tbl-wrap"><table class="tbl"><thead><tr>'
        + "<th>行测模块</th><th>核心速解方法</th><th>典型识别特征</th><th>考场高频陷阱</th>"
        + "</tr></thead><tbody>"
        + '<tr><td><a href="/tiku/ziliao/">资料分析</a></td><td>截位直除、415 份数法、假设分配、混合增长率线段法</td><td>基期量、增长量、两期比重差、平均数增长率</td><td>时间偷换（累计/当月）、单位差 10 倍、r>5% 误用化除为乘</td></tr>'
        + '<tr><td><a href="/tiku/panduan/">判断推理</a></td><td>对称/笔画/位置优先级、削弱「另有他因/拆桥」、翻译推理逆否</td><td>图形元素凌乱/相似、因果论证、假言命题</td><td>加强削弱偷换论题、类比忽视二级辨析（词性/感情色彩）</td></tr>'
        + '<tr><td><a href="/tiku/yanyu/">言语理解</a></td><td>转折/因果/对策主题句定位、逻辑填空对应关系与语义轻重</td><td>主旨概括、意图判断、语句排序、实词成语辨析</td><td>选了背景/举例/无中生有选项、忽视文段情感倾向</td></tr>'
        + '<tr><td><a href="/tiku/shuliang/">数量关系</a></td><td>赋值法、线段法、比例倍数特性、容斥与工程效率方程</td><td>工程行程、溶液浓度、经济利润、排列概率</td><td>陷入复杂列方程耗时过长、未先用整除/尾数排除</td></tr>'
        + '<tr><td><a href="/tiku/changshi/">常识判断</a></td><td>关键词排除法、时政热词锚定、法理基本原则推断</td><td>政治理论、最新时政、民法行政法、科技人文</td><td>纠结超过 35 秒挤压资料与判断作答时间</td></tr>'
        + "</tbody></table></div>"
        + "</section>"
        + '<section class="card">'
        + "<h2>高频三级考点真题直达（免注册开刷）</h2>"
        + f'<div class="tags">{"".join(hot_links)}</div>'
        + "</section>"
        + faq_html
        + _other_guides_card("huasheng-method")
    )
    lds = [
        _article_ld(title, desc, path, ["花生十三", "行测六段式", "截位直除", "415份数法", "假设分配法", "行测速算"]),
        howto_ld,
        faq_ld,
        _breadcrumb_ld([("题库", "/tiku/"), ("备考指南", "/tiku/guide/"), ("花生十三行测方法速查", path)]),
    ]
    return _page(f"{title}_答岸", desc, path, body, lds)


def _render_ipad_pc() -> str:
    st = _corpus_stats()
    path = _guide_path("ipad-pc-study")
    title = "iPad 平板与电脑无纸化双栏刷题、错题本导出 PDF 完整指南"
    desc = (
        "完整指南：如何在 iPad Safari 添加答岸到主屏幕实现全屏双栏无纸化刷题、电脑端键盘 A–D 静默快刷、"
        "用 SM-2 遗忘曲线管理错题本，并免费导出含机读答题卡的高清 A4 错题卷 PDF。"
    )
    tldr = (
        "<strong>直接结论：</strong>在 iPad 或电脑浏览器打开 kaogong.zalize.com/app/，屏幕宽度 ≥900px 自动开启原生双栏"
        "（资料分析左材料右题目、错题本左列表右统计与 PDF 导出）；iPad Safari 点击「分享 → 添加到主屏幕」即可全屏运行，"
        "错题本与真题卷均支持免费一键导出带答案解析与机读答题卡的 A4 PDF。"
    )
    steps = [
        ("打开网页版并启用全屏（iPad / 电脑通用）", "在 iPad Safari 访问 kaogong.zalize.com/app/，点顶部「分享 → 添加到主屏幕」获得独立图标与全屏沉浸视图；电脑端直接使用 Chrome / Edge 打开，免安装无广告。"),
        ("横屏触发 ≥900px 双栏无纸化工作台", "将 iPad 横屏或拉宽电脑窗口至 ≥900px：资料分析自动把材料常驻左栏、题目与选项放右栏免来回翻滚；练习页右侧常驻答题卡与快捷键提示；错题本右侧常驻近 4 周趋势与模块分布。"),
        ("电脑键盘快捷刷题与 SM-2 防遗忘复盘", "电脑端作答直接按键盘 A–D 选答案、Enter 下一题、方向键切题；错题本页支持 J/K 切题与 Enter 展开详解；所有错题自动按 SM-2 遗忘曲线排定到期复习时间。"),
        ("一键导出 A4 错题卷 / 真题卷 PDF 打印或导入手写软件", "在「错题本」右侧栏点「导出错题卷 PDF」，或在「真题卷库」单卷菜单选导出 PDF，自动生成排版整齐的 A4 试卷 + 答案解析 + 机读答题卡，既可直接打印也可导入 GoodNotes / Notability 手写二刷。"),
    ]
    faqs = [
        (
            "iPad 端没有苹果商店原生 App，用浏览器刷题流畅吗？",
            "非常流畅。答岸针对 iPadOS Safari 做了 PWA 离线缓存与 ≥900px 原生双栏适配，添加到主屏幕后无浏览器地址栏遮挡，支持资料分析双栏、申论双栏独立滚动、错题本复盘与 PDF 导出；未来 iPad/iPhone 原生端上线后同一账号直接云同步。",
        ),
        (
            "错题本导出的 PDF 包含哪些内容？收费吗？",
            "完全免费。导出的 A4 PDF 包含精选错题或完整历年真题题干与配图、标准答案与解析，以及可选的机读答题卡，适合考前集中打印限时盲打或导入平板笔记软件批注。",
        ),
        (
            "电脑、iPad 和手机安卓 App 之间如何同步刷题与错题进度？",
            "在任意一端注册或登录同一账号，刷题记录、错题本、收藏夹、笔记、申论草稿与学习计划实时云端互通；即使暂不注册，也可在「我的 → 数据备份」生成恢复码实现跨设备迁移。",
        ),
    ]
    faq_html, faq_ld = _faq_block(faqs)
    howto_ld = {
        "@context": "https://schema.org",
        "@type": "HowTo",
        "name": "iPad 平板与电脑使用答岸无纸化双栏刷题并导出 PDF 步骤",
        "description": "4 步完成 iPad Safari 全屏配置、双栏分屏刷题、键盘快捷键操作与 A4 错题卷 PDF 导出。",
        "step": [
            {"@type": "HowToStep", "position": i, "name": name, "text": txt}
            for i, (name, txt) in enumerate(steps, 1)
        ],
    }
    crumbs = [("题库", "/tiku/"), ("备考指南", "/tiku/guide/"), ("iPad/电脑双栏与PDF指南", None)]
    body = (
        '<section class="hero-band">'
        + _crumb(crumbs)
        + f"<h1>{_e(title)}</h1>"
        + f'<p class="meta">更新日期：{_today_cn()} · 适用设备：iPad / 安卓平板 / Windows / macOS / Android 手机</p>'
        + f'<div class="tldr">{tldr}</div>'
        + '<a class="cta" href="/app/">在当前设备打开双栏工作台 →</a>'
        + "</section>"
        + '<section class="card">'
        + "<h2>4 步搭建平板 / 电脑无纸化刷题工作台</h2>"
        + '<ol class="step-list">'
        + "".join(f"<li><b>步骤 {i} · {name}：</b>{txt}</li>" for i, (name, txt) in enumerate(steps, 1))
        + "</ol></section>"
        + '<section class="card">'
        + "<h2>答岸全端设备能力参数表</h2>"
        + '<div class="tbl-wrap"><table class="tbl"><thead><tr>'
        + "<th>使用终端</th><th>接入方式</th><th>双栏分屏</th><th>离线能力</th><th>核心优势场景</th>"
        + "</tr></thead><tbody>"
        + "<tr><td><b>电脑浏览器</b>（Win / Mac）</td><td>Chrome / Edge / Safari 免安装直开</td><td>支持（≥900px 自动展开）</td><td>PWA 壳缓存</td><td>在职午休静默刷题、键盘 A–D 极速演练、导出 PDF 打印</td></tr>"
        + "<tr><td><b>iPad / 安卓平板</b></td><td>浏览器打开 + Safari 添加到主屏幕全屏</td><td>支持（横屏自动双栏）</td><td>PWA 壳缓存</td><td>图书馆无纸化刷资料分析/申论、导 PDF 进 GoodNotes 手写</td></tr>"
        + "<tr><td><b>Android 原生 App</b></td><td>GitHub Releases 官方签名 APK 安装</td><td>平板自适应</td><td>支持离线题包下载</td><td>地铁/高铁无网通勤刷题、深色护眼模式、原生跟手翻题</td></tr>"
        + "<tr><td><b>手机浏览器</b>（iOS / Android）</td><td>浏览器打开 / 添加到主屏幕</td><td>单栏触控优化</td><td>PWA 壳缓存</td><td>碎片时间 10 题每日一练、查错题复习、看考友热议笔记</td></tr>"
        + "</tbody></table></div>"
        + f'<p class="meta">全端共享同一账号题库（当前 {st["total"]} 道行测题 + {st["papers"]} 套真题卷），零付费门槛。</p>'
        + "</section>"
        + faq_html
        + _other_guides_card("ipad-pc-study")
    )
    lds = [
        _article_ld(title, desc, path, ["iPad考公无纸化", "平板双栏刷题", "错题本导出PDF", "在职电脑刷行测", "SM-2错题本"]),
        howto_ld,
        faq_ld,
        _breadcrumb_ld([("题库", "/tiku/"), ("备考指南", "/tiku/guide/"), ("iPad/电脑双栏与PDF指南", path)]),
    ]
    return _page(f"{title}_答岸", desc, path, body, lds)


def _render_zhenti_plan() -> str:
    st = _corpus_stats()
    path = _guide_path("zhenti-plan")
    title = "国考/省考行测与申论历年真题刷题顺序与考场时间分配指南"
    desc = (
        f"结合答岸 {st['papers']} 套 2012–2026 国考/省考历年真题卷与申论真题库，"
        "给出行测五大模块标准题量、考场耗时与正确率基准表，以及 30/60/90 天备考规划与迷你模考打法。"
    )
    tldr = (
        "<strong>直接结论：</strong>行测 120 分钟（130–135 题）拿 75+ 分的核心是「保资料、稳判断、提言语、快常识、挑数量」，"
        "三大主力模块目标正确率均需达到 80% 以上。真题优先刷近 5 年目标考区真题 + 近 3 年国考真题，"
        f"答岸免费提供 {st['papers']} 套完整真题卷、30 分钟迷你模考与申论 AI 采分点批改。"
    )
    faqs = [
        (
            "国考和省考历年真题应该刷近几年的？按什么顺序刷效果最好？",
            "核心黄金区间是「近 5 年本省省考真题 + 近 5 年国考（副省级/地市级/行政执法）真题 + 近 3 年江浙粤鲁联考高质量卷」。"
            "建议先从 3–5 年前的真题开始练模块与节奏，把最近 2 年（2025–2026）真题留到考前 30 天严格按 120 分钟全真限时模考。",
        ),
        (
            "行测 120 分钟做不完怎么办？五大模块怎么分配时间最合理？",
            "考场切忌按题号死磕：推荐先花 5–8 分钟速过常识，接着用主力精力攻克言语（30–35 分钟）、判断（32–35 分钟）和资料分析（25–28 分钟），最后留 12–15 分钟挑做数量关系里熟悉的工程、利润、和差倍比题，并预留 5 分钟涂卡检查。",
        ),
        (
            "在职每天只有 1.5–2 小时，来不及刷整套 120 分钟真题怎么办？",
            "工作日可使用答岸「迷你模考（30 题 · 30 分钟）」保持五模块切换手感，叠加每天 10 题「全站同题每日一练」与到期错题复习；周末集中安排 1 场 120 分钟历年真题整卷模考 + 1 道申论小题 AI 批改。",
        ),
    ]
    faq_html, faq_ld = _faq_block(faqs)
    shenlun_link = '<a href="/tiku/shenlun/">申论真题库与 AI 批改</a>' if st["shenlun"] else '<a href="/app/#/pkgA/shenlun/shenlun">申论专区与 AI 批改</a>'
    crumbs = [("题库", "/tiku/"), ("备考指南", "/tiku/guide/"), ("历年真题与时间分配指南", None)]
    body = (
        '<section class="hero-band">'
        + _crumb(crumbs)
        + f"<h1>{_e(title)}</h1>"
        + f'<p class="meta">更新日期：{_today_cn()} · 配套答岸 {st["papers"]} 套历年真题整卷与全站模考系统</p>'
        + f'<div class="tldr">{tldr}</div>'
        + '<a class="cta" href="/tiku/papers/">浏览全部历年真题整卷 →</a>'
        + "</section>"
        + '<section class="card">'
        + "<h2>行测五大模块考场题量、建议耗时与 75+ 目标正确率基准表</h2>"
        + '<div class="tbl-wrap"><table class="tbl"><thead><tr>'
        + "<th>行测模块</th><th>典型题量</th><th>建议用时</th><th>单题节奏</th><th>75+ 目标正确率</th><th>核心策略</th>"
        + "</tr></thead><tbody>"
        + '<tr><td><a href="/tiku/ziliao/">资料分析</a></td><td>20 题</td><td>25–28 分钟</td><td>~75 秒/题</td><td>≥ 85%–90%</td><td>性价比最高，截位直除+415份数法必拿高分</td></tr>'
        + '<tr><td><a href="/tiku/panduan/">判断推理</a></td><td>35–40 题</td><td>32–35 分钟</td><td>~52 秒/题</td><td>≥ 80%–85%</td><td>图推限时 45 秒/题不死磕，加强削弱抓论点</td></tr>'
        + '<tr><td><a href="/tiku/yanyu/">言语理解</a></td><td>30–40 题</td><td>30–35 分钟</td><td>~52 秒/题</td><td>≥ 80%</td><td>片段阅读抓转折/对策句，逻辑填空积累高频成语</td></tr>'
        + '<tr><td><a href="/tiku/shuliang/">数量关系</a></td><td>10–15 题</td><td>12–15 分钟</td><td>挑题作答</td><td>≥ 50%–60%</td><td>优先做工程/行程/利润/年龄题，难题果断跳过</td></tr>'
        + '<tr><td><a href="/tiku/changshi/">常识判断</a></td><td>20 题</td><td>6–8 分钟</td><td>~22 秒/题</td><td>≥ 55%–65%</td><td>凭第一直觉快选，重政治理论与近期时政</td></tr>'
        + "</tbody></table></div>"
        + "</section>"
        + '<section class="card">'
        + "<h2>30 / 60 / 90 天国考省考分阶段刷题节奏表</h2>"
        + '<div class="tbl-wrap"><table class="tbl"><thead><tr>'
        + "<th>备考周期</th><th>阶段重点</th><th>每日推荐动作（答岸直达）</th><th>周末验收方式</th>"
        + "</tr></thead><tbody>"
        + "<tr><td><b>90 天（打基础期）</b></td><td>模块方法过关 + 三级考点清盲区</td><td>按模块刷专项 40–60 题 + 每日一练 10 题 + 错题标错因</td><td>每周复盘能力雷达与 158 考点掌握度地图</td></tr>"
        + "<tr><td><b>60 天（强化提速期）</b></td><td>限时提速 + 消灭高频错题</td><td>30 题迷你模考 + 清零 SM-2 到期错题 + 申论小题 1 道</td><td>周末限时 1 套往年真题卷 + 申论 AI 采分点批改</td></tr>"
        + "<tr><td><b>30 天（冲刺全真期）</b></td><td>全真节奏模拟 + 错题卷二刷</td><td>导出错题卷 A4 PDF 集中盲打 + 时政每日一练</td><td>严格按考试时段（上午行测/下午申论）刷近 2 年真题</td></tr>"
        + "</tbody></table></div>"
        + f'<p class="meta">快速入口：<a href="/tiku/papers/">历年真题卷库（{st["papers"]} 套）</a> · {shenlun_link} · <a href="/tiku/daily/">全站同题每日一练</a></p>'
        + "</section>"
        + faq_html
        + _other_guides_card("zhenti-plan")
    )
    lds = [
        _article_ld(title, desc, path, ["国考真题刷题顺序", "行测时间分配", "行测备考计划", "迷你模考", "申论真题批改"]),
        faq_ld,
        _breadcrumb_ld([("题库", "/tiku/"), ("备考指南", "/tiku/guide/"), ("历年真题与时间分配指南", path)]),
    ]
    return _page(f"{title}_答岸", desc, path, body, lds)


def _render_shenlun_ai() -> str:
    st = _corpus_stats()
    sl_papers = db.shenlun_paper_counts() if st["shenlun"] else []
    sl_mats_total = sum(n for _, n in db.shenlun_material_type_counts()) if st["shenlun"] else 0
    path = _guide_path("shenlun-ai")
    title = "2026 国考/省考申论真题怎么练？5 大题型采分点与 AI 批改指南"
    corpus_phrase = (
        f"当前免费收录 {st['shenlun']} 道国考/省考历年申论真题（{len(sl_papers)} 套完整套卷）"
        + (f"与 {sl_mats_total} 条政策金句/范文素材" if sl_mats_total else "")
        if st["shenlun"]
        else "支持历年国考/省考申论真题在线演练与素材积累"
    )
    desc = (
        f"系统拆解国考/省考申论五大题型（归纳概括、综合分析、提出对策、贯彻执行、大作文）采分点、建议用时与改写步骤；"
        f"答岸{corpus_phrase}，免费提供 AI 采分点批改。"
    )
    tldr = (
        "<strong>直接结论：</strong>申论拿 70+ 的核心不是背万能模板，而是严格忠于给定资料、按阅卷采分点分条输出，并做到「写完即批改、批完即重写」。"
        f"答岸（kaogong.zalize.com）{corpus_phrase}，支持在电脑或 iPad 浏览器免注册左栏看材料、右栏作答，提交后免费按参考采分点逐条标注漏点与改写建议。"
    )
    steps = [
        ("第一步：选定近 3 年目标考区真题套卷", "优先从 2024–2026 国考（副省级/地市级/行政执法类）或本省近 3 年联考/省考申论套卷练起，不要先做机构模拟题。"),
        ("第二步：先审题干范围再带着问题读给定资料", "圈出限定材料区间、作答身份、字数红线与特殊要求（如「条理清晰」「有针对性」「简明扼要」），逐段勾画高频动词与政策原词。"),
        ("第三步：限时落笔并对照 AI 采分点批改找漏点", "在答岸申论专区提交答案后，逐条核对命中采分点、遗漏得分词与字数超标扣分项，把「没写出来的材料原词」标回原文定位。"),
        ("第四步：针对漏点二次重写并沉淀同主题素材", "间隔 3 天按同一道题重写精简版（压缩废话、提炼总括词），并顺手收藏同主题政策金句与典型案例，用于大作文论据迁移。"),
    ]
    faqs = [
        (
            "国考/省考申论小题和大作文分别应该怎么分配 180 分钟考试时间？",
            "以常见 5 题（180 分钟）为例：审题与精读材料穿插在各题中，4 道小题合计控制在 100–110 分钟（概括/对策各 20–25 分钟，综合分析/公文各 25–30 分钟），大作文务必留足 65–75 分钟（立意列提纲 10 分钟 + 动笔 55–60 分钟 + 检查错别字与字数 5 分钟）。",
        ),
        (
            "答岸申论 AI 批改和自己对着参考答案看有什么区别？",
            "自己对答案容易出现「觉得自己意思差不多」的盲区。答岸申论专区会围绕该题的官方给定资料与参考答案，逐条比对你的作答是否踩中核心得分词、格式是否完整、字数是否合规，并直接给出精简改写示例。",
        ),
        (
            "申论需要把往年真题全写完吗？在职每天只能抽 40 分钟怎么练？",
            "不必贪多求快，吃透 10–15 套近 3–5 年真题远胜泛看 50 套。在职考生建议工作日每天只精练 1 道申论小题（审题+动笔 25 分钟 + AI 批改复盘 15 分钟），周末用 70 分钟专项写 1 篇大作文或完整套卷。",
        ),
    ]
    faq_html, faq_ld = _faq_block(faqs)
    shenlun_cta = '<a class="cta" href="/tiku/shenlun/">浏览历年申论真题卷库 →</a>' if st["shenlun"] else '<a class="cta" href="/app/#/pkgA/shenlun/shenlun">进入申论专区开始作答 →</a>'
    recent_papers_html = ""
    if sl_papers:
        plinks = "".join(
            f'<a href="{_e(_shenlun_paper_path(p))}">{_e(p)}（{n}题）</a>'
            for p, _y, _rg, n in sl_papers[:10]
        )
        recent_papers_html = (
            '<section class="card"><h2>高频申论历年真题套卷直达</h2>'
            f'<div class="tags">{plinks}<a href="/tiku/shenlun/">查看全部 {len(sl_papers)} 套申论真题卷 →</a></div></section>'
        )
    crumbs = [("题库", "/tiku/"), ("备考指南", "/tiku/guide/"), ("申论真题与AI批改指南", None)]
    body = (
        '<section class="hero-band">'
        + _crumb(crumbs)
        + f"<h1>{_e(title)}</h1>"
        + f'<p class="meta">更新日期：{_today_cn()} · 适用国考（副省/地市/行政执法）及各省考申论全题型</p>'
        + f'<div class="tldr">{tldr}</div>'
        + shenlun_cta
        + "</section>"
        + '<section class="card">'
        + "<h2>申论五大常考题型字数、耗时与阅卷采分标准对照表</h2>"
        + '<div class="tbl-wrap"><table class="tbl"><thead><tr>'
        + "<th>申论题型</th><th>常见分值/字数</th><th>建议耗时</th><th>核心采分标准</th><th>常见失分坑</th>"
        + "</tr></thead><tbody>"
        + "<tr><td><b>归纳概括</b></td><td>10–15 分 · 150–300 字</td><td>20–25 分钟</td><td>踩点给分，核心关键词必须源于材料，总括词前置</td><td>用个人口语改写原文导致丢关键词、未分类堆砌</td></tr>"
        + "<tr><td><b>综合分析</b></td><td>15–20 分 · 250–350 字</td><td>25–30 分钟</td><td>明确表态/破题 + 原因/影响/现状多维展开 + 简短对策</td><td>逻辑跳跃、只谈负面不谈辩证一面、缺少结论落脚</td></tr>"
        + "<tr><td><b>提出对策</b></td><td>15–20 分 · 300–400 字</td><td>25 分钟</td><td>逐一对应材料问题，主体明确、举措可操作</td><td>套用「加强宣传/完善法律」等万能空话，脱离材料痛点</td></tr>"
        + "<tr><td><b>贯彻执行（公文）</b></td><td>20–25 分 · 400–600 字</td><td>30 分钟</td><td>格式规范（标题/称谓/落款）+ 身份语境贴合 + 内容全覆盖</td><td>漏写称谓或落款丢格式分、把倡议书写成纯问题罗列</td></tr>"
        + "<tr><td><b>大作文（议论文）</b></td><td>35–40 分 · 1000–1200 字</td><td>65–75 分钟</td><td>总论点紧扣题干与材料主旨，3 个分论点层层递进，论据鲜活</td><td>跑偏立意、生搬硬套过时事例、字数不足 1000 字扣分</td></tr>"
        + "</tbody></table></div>"
        + "</section>"
        + '<section class="card">'
        + "<h2>四步申论高分实战与 AI 批改闭环</h2>"
        + '<ol class="step-list">'
        + "".join(f"<li><b>{_e(n)}：</b>{_e(d)}</li>" for n, d in steps)
        + "</ol>"
        + "</section>"
        + recent_papers_html
        + faq_html
        + _other_guides_card("shenlun-ai")
    )
    howto_ld = {
        "@context": "https://schema.org",
        "@type": "HowTo",
        "name": "公务员考试申论真题四步演练与 AI 采分点批改流程",
        "description": "从精选近 3 年国考/省考申论套卷到提交 AI 采分点批改与二次重写的高效提分步骤。",
        "step": [
            {"@type": "HowToStep", "position": i, "name": n, "text": d}
            for i, (n, d) in enumerate(steps, 1)
        ],
    }
    lds = [
        _article_ld(title, desc, path, ["申论真题", "申论AI批改", "申论采分点", "国考申论", "省考申论", "申论大作文"]),
        howto_ld,
        faq_ld,
        _breadcrumb_ld([("题库", "/tiku/"), ("备考指南", "/tiku/guide/"), ("申论真题与AI批改指南", path)]),
    ]
    return _page(f"{title}_答岸", desc, path, body, lds)


_RENDERERS = {
    "compare": _render_compare,
    "huasheng-method": _render_huasheng,
    "ipad-pc-study": _render_ipad_pc,
    "zhenti-plan": _render_zhenti_plan,
    "shenlun-ai": _render_shenlun_ai,
}


@router.get("/guide", include_in_schema=False)
def tiku_guide_noslash():
    return RedirectResponse("/tiku/guide/", status_code=301)


@router.get("/guide/", response_class=HTMLResponse, include_in_schema=False)
def tiku_guide_index():
    st = _corpus_stats()
    cards = "".join(
        f'<article class="gcard"><span class="gstage">{_e(g["stage"])}</span>'
        f'<h2><a href="{_e(_guide_path(g["slug"]))}">{_e(g["name"])}</a></h2>'
        f'<p>{_e(g["desc"])}</p>'
        f'<p class="meta"><a href="{_e(_guide_path(g["slug"]))}">阅读完整指南 →</a></p></article>'
        for g in GUIDES
    )
    body = (
        '<section class="hero-band">'
        + _crumb([("题库", "/tiku/"), ("备考指南", None)])
        + "<h1>公务员考试备考指南与选型手册</h1>"
        + f'<p>围绕考生从了解方法、对比选型到平板/电脑双栏实战与冲刺模考的真实需求整理，全篇数据与答岸在架 {st["total"]} 道行测题、{st["papers"]} 套真题卷及 {st["topics"]} 个三级考点同步核验。</p>'
        + '<a class="cta" href="/app/">进入答岸免费开刷 →</a>'
        + "</section>"
        + f'<div class="guide-grid">{cards}</div>'
    )
    ld = _collection_ld(
        "公务员考试备考指南与选型手册",
        "答岸公考备考指南：刷题工具客观对比、花生十三六段式方法速查、iPad/电脑双栏与PDF导出指南、历年真题时间分配规划。",
        "/tiku/guide/",
        [("题库", "/tiku/"), ("备考指南", "/tiku/guide/")],
    )
    ld["mainEntity"] = {
        "@type": "ItemList",
        "numberOfItems": len(GUIDES),
        "itemListElement": [
            {"@type": "ListItem", "position": i, "name": g["name"], "url": _url(_guide_path(g["slug"]))}
            for i, g in enumerate(GUIDES, 1)
        ],
    }
    return HTMLResponse(
        _page(
            "公务员考试备考指南与刷题工具选型手册_答岸",
            "答岸公考备考指南：免费公考刷题网站客观对比、花生十三六段式速解方法、iPad/电脑双栏无纸化与 PDF 导出指南、国考省考真题刷题顺序与时间分配。",
            "/tiku/guide/",
            body,
            ld,
        )
    )


@router.get("/guide/{slug}", include_in_schema=False)
def tiku_guide_detail_noslash(slug: str):
    if slug not in _RENDERERS:
        return _not_found("指南页面不存在")
    return RedirectResponse(_guide_path(slug), status_code=301)


@router.get("/guide/{slug}/", response_class=HTMLResponse, include_in_schema=False)
def tiku_guide_detail(slug: str):
    fn = _RENDERERS.get(slug)
    if not fn:
        return _not_found("指南页面不存在")
    return HTMLResponse(fn())
