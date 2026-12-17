"""共享题库入库规范化与质量门禁核心引擎（Single Source of Truth）。

供以下全部链路共用，杜绝重复规则与局部补丁：
- API 批次入库门禁：`app/services/content_gate.py`
- DB 种子与导入层：`app/db/seed.py`
- 题库合批脚本：`scripts/merge_bank.py`
- 真题仓库导入脚本：`backend/scripts/xt_zhenti_apply.py`
- 管理台治理巡检：`app/db/admin.py`（`governance_scan`）
- 存量全库审计清洗 CLI：`backend/scripts/audit_and_clean_qbank.py`
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

from app.services import quality
from app.services import taxonomy

VALID_MODULES = frozenset({"ziliao", "shuliang", "yanyu", "panduan", "changshi"})

# ---------------------------------------------------------------------------
# 1. R14：题干关键百分数 / 增长率数值丢失检测
# ---------------------------------------------------------------------------

_MISSING_PCT_PATTERNS = [
    # 逗号/分号/冒号后紧跟 同比/环比/比上年 + 增长/下降 + 标点或括号（缺数值）
    # 排除“304种产品产量同比增长。”、“财政科技支出比上年下降。”这类无前置逗号的定性概述句
    re.compile(
        r"[，,；;：:]\s*(?:同比|环比|比上年(?:同期)?|较上年(?:同期)?|比上年末|比上月|较上月|较去年(?:同期)?|比\d{4}年|较\d{4}年)"
        r"(?:实际|名义)?(?:增长|下降|上涨|下跌|上升|减少|提高|降低)(?:约|了)?\s*[，。；、）)（(]"
    ),
    # “同比实际增长（以下...）” / “环比名义下降，” 这类明确带“实际/名义”的定量表述缺数值
    re.compile(
        r"(?:同比|环比)(?:实际|名义)(?:增长|下降|上涨|下跌)(?:约|了)?\s*[，。；、）)（(]"
    ),
    # 句中紧跟逗号/分号/顿号的 同比/环比增长下降（如“招聘需求人数环比下降，求职申请”）
    re.compile(
        r"(?:同比|环比|比上年(?:同期)?|较上年(?:同期)?|比上年末|比上月|较上月|较去年(?:同期)?)"
        r"(?:增长|下降|上涨|下跌|上升|减少)(?:约|了)?\s*[，；、]"
    ),
    # 金额/数量单位后紧跟 增长/下降 + 标点（如 "8538元，增长，扣除价格因素"）
    re.compile(
        r"(?:亿元|万元|万吨|亿吨|万人次|万户|亿件|万件|万辆|亿辆|元|千瓦时|立方米|万场|万场次|万次)"
        r"[，,](?:实际|名义)?(?:增长|下降|上涨|下跌|上升|减少)(?:约|了)?\s*[，。；、）)]"
    ),
    # 依次增长、。 / 分别比2010年增长、，
    re.compile(
        r"(?:依次|分别)(?:比\d{4}年|比上年(?:同期)?)?(?:增长|下降|上涨|下跌)(?:了|约)?[、，。；]"
    ),
    # 调查占比数字丢失（如 "调查结果显示：的受访市民表示效果明显，的表示效果一般"）
    re.compile(
        r"[：:，,]\s*的(?:受访|市民|学生|群众|网友|企业|人|表示|认为|选择|支持|反对|男性|女性|老年|青年|农村|城镇|用户|消费者)"
    ),
    # 占...的； / 占比为， / 比重为， / 在...中占，
    re.compile(
        r"占(?:全部|总|全球|全国|该|全省|全市)?[^，。；\n]{0,14}(?:比重|比例|份额|GDP|总人口|贸易总额|总量|总数|收入|支出|产量|销量|金额|申诉量)?(?:为|达|约为|的)\s*[，。；、）)]"
    ),
    re.compile(r"在[^，。；\n]{1,16}中占\s*[，。；、]"),
    # 概率为。 / 反之为。 / 计算方法是：。
    re.compile(
        r"(?:概率为|反之为|计算方法是[：:]|计算公式(?:为|是)[：:]|比重为|占比为|增长率为|同比增速为|扣除价格因素[，,]实际(?:增长|下降))\s*[，。；、）)]"
    ),
    # 数学/行程/工程题中“速度提高，/效率降低，”丢失百分数或分数
    re.compile(
        r"(?:速度|效率|产量|价格|销量|收入|成本)(?:提高|降低|上涨|下跌)(?:了)?\s*[，。；、]"
    ),
]


def is_missing_pct_in_stem(question: str | None) -> bool:
    """检测题干/材料中是否存在导入丢失百分数或关键数值的痕迹。"""
    if not question:
        return False
    text = str(question)
    for pat in _MISSING_PCT_PATTERNS:
        if pat.search(text):
            return True
    return False


# ---------------------------------------------------------------------------
# 2. R15：资料分析 / 数量缺图缺表缺材料检测 & 配图文件存在校验
# ---------------------------------------------------------------------------

_EXPL_NEEDS_TABLE_OR_CHART = re.compile(
    r"(?:定位|查看)(?:材料)?(?:统计[图表]|(?:柱状|折线|饼状|条形|扇形|趋势)?图[123一二三]?|表格(?:材料)?[123一二三]?|第[一二三]张表格|表[123一二三](?:第|[，,：:\s]))"
)
_STEM_REFS_TABLE_OR_CHART = re.compile(
    r"(?:表[一二三123]中|表格中|上表中|下表中|统计表中|统计图中|柱状图中|折线图中|从上图|从下图|根据下图|根据上图)"
)
_EXPL_NEEDS_TEXT_MATERIAL = re.compile(
    r"(?:定位(?:文字)?材料第|定位材料[一二三四五1-5]|定位第[一二三四五]段|查找材料|根据材料(?:文字|内容))"
)
_STEM_REF_ONLY_PREFIX = re.compile(
    r"^\s*(?:以下信息[，,]?可从资料中推出|根据上述资料|能够从(?:上述)?资料中推出|关于[^，。]{1,24}[，,](?:能够从上述资料中推出|下列说法))"
)
_TRUNCATED_GROWTH_BEFORE_Q = re.compile(r"分别(?:增长|下降)[^，。；\n]{1,12}[，,]\s*【问题】")
_NON_YEAR_NUM_RE = re.compile(
    r"(?<!\d)(?!19\d\d\s*年|20\d\d\s*年)\d+(?:\.\d+)?\s*"
    r"(?:%|％|亿立方米|万立方米|立方米|平方公里|万公顷|公顷|万亩|亩|亿千瓦时|万千瓦时|千瓦时|万千瓦|千瓦|"
    r"亿元|万元|亿吨|万吨|吨|亿人次|万人次|人次|万户|亿件|万件|万辆|亿辆|万株|万台|万套|万张|万个|万家|万项|万人|万名|"
    r"家|个|元|倍|个百分点|百分点)"
)
_ZILIAO_QUERY_SIGNAL_RE = re.compile(
    r"(?:[？?:：]|（\s*）|\(\s*\)|多少|最高|最低|最快|最慢|最大|最小|占比|比重|增长|减少|同比|环比|倍|平均|20\d\d年|19\d\d年|上述|表中|图中)"
)
_CHANGSHI_EXPL_RE = re.compile(
    r"本题考查(?:政治常识|法律常识|人文常识|科技常识|经济常识|地理国情|管理常识|管理学常识|时事政治|公文写作|马克思主义|新思想|毛中特|理论与政策)"
)
_MULTI_CHART_REF_RE = re.compile(r"(?:定位|查看|由)(?:材料)?(?:图2|表2|图二|表二|第二张表|第二个图|图3|表3|图三|表三)")


def _has_inline_text_table(text: str) -> bool:
    if "\t" in text:
        return True
    if text.count("|") >= 6:
        return True
    return False


def is_ziliao_missing_material(
    module: str | None,
    question: str | None,
    image: str | None,
    explanation: str | None,
) -> str | None:
    """检测资料分析（及错分进数量的资料题）是否缺失必需图表或文字材料。"""
    has_img = bool(image and str(image).strip())
    if has_img:
        return None
    q = (question or "").strip()
    e = (explanation or "").strip()
    mod = (module or "").strip()

    if mod == "shuliang":
        if len(q) < 150 and _EXPL_NEEDS_TABLE_OR_CHART.search(e) and not _has_inline_text_table(q):
            return "shuliang_missing_chart"
        return None

    if mod != "ziliao":
        return None

    if _CHANGSHI_EXPL_RE.search(e):
        return None

    if _TRUNCATED_GROWTH_BEFORE_Q.search(q):
        return "ziliao_missing_text_material"

    if _EXPL_NEEDS_TABLE_OR_CHART.search(e) and not _has_inline_text_table(q):
        return "ziliao_missing_table_or_chart"

    if len(q) < 120 and _STEM_REFS_TABLE_OR_CHART.search(q) and not _has_inline_text_table(q):
        return "ziliao_missing_table_or_chart"

    if _STEM_REF_ONLY_PREFIX.search(q):
        return "ziliao_missing_text_material"

    n_metrics = len(_NON_YEAR_NUM_RE.findall(q))

    if len(q) < 120 and n_metrics < 2 and _EXPL_NEEDS_TEXT_MATERIAL.search(e):
        return "ziliao_missing_text_material"

    if len(q) < 90 and n_metrics < 2 and _ZILIAO_QUERY_SIGNAL_RE.search(q):
        return "ziliao_missing_text_material"

    return None


def is_multi_chart_suspect(module: str | None, image: str | None, explanation: str | None) -> bool:
    """单图资料题但解析引用图2/表2等次级图表，标记供人工或视觉核验（不直接盲杀）。"""
    if (module or "").strip() != "ziliao":
        return False
    if not (image and str(image).strip()):
        return False
    return bool(_MULTI_CHART_REF_RE.search(explanation or ""))


def missing_image_files(
    image: str | None,
    option_imgs: Any,
    qimg_dir: str | None,
) -> list[str]:
    """当提供 qimg_dir 时，校验 /qimg/ 本地配图文件真实存在。"""
    if not qimg_dir:
        return []
    paths: list[str] = []
    if image and str(image).strip().startswith("/qimg/"):
        paths.append(str(image).strip())
    if option_imgs:
        parsed = option_imgs
        if isinstance(option_imgs, str):
            try:
                parsed = json.loads(option_imgs)
            except Exception:
                parsed = None
        if isinstance(parsed, dict):
            for v in parsed.values():
                if isinstance(v, str) and v.strip().startswith("/qimg/"):
                    paths.append(v.strip())
                elif isinstance(v, list):
                    for item in v:
                        if isinstance(item, str) and item.strip().startswith("/qimg/"):
                            paths.append(item.strip())
    missing: list[str] = []
    for p in paths:
        fn = p.split("/qimg/", 1)[1].lstrip("/")
        if not fn or not os.path.exists(os.path.join(qimg_dir, fn)):
            missing.append(p)
    return missing


# ---------------------------------------------------------------------------
# 3. 言语逻辑填空单空格缺横线自动补全
# ---------------------------------------------------------------------------

_FILL_PROMPT_TAIL_RE = re.compile(
    r"(?:依次)?填入[画划]横线部分最恰当的一项是[：:]?\s*(?:（\s*）|\(\s*\))?\s*$"
)
# 匹配正文内汉字/中文标点之间的单/多空格，排除句末标点后紧接序号（如 “。 ②”）
_FILL_GAP_RE = re.compile(
    r"(?<=[\u4e00-\u9fff，,；;：:、“”\"'‘’])[ \u3000]+(?=[\u4e00-\u9fff，,。；;：:、”\"'’])"
)
_OPT_SPLIT_RE = re.compile(r"[\s、/]+")


def _parse_options_dict(options: Any) -> dict[str, str]:
    if isinstance(options, dict):
        return {str(k).strip().upper(): str(v) for k, v in options.items() if v is not None}
    if isinstance(options, str) and options.strip():
        try:
            d = json.loads(options)
            if isinstance(d, dict):
                return {str(k).strip().upper(): str(v) for k, v in d.items() if v is not None}
        except Exception:
            return {}
    return {}


def normalize_logic_fill_blanks(
    module: str | None,
    submodule: str | None,
    question: str | None,
    options: Any,
) -> str:
    """将言语逻辑填空导入时丢失横线的空格安全还原为 `________`（空格数与选项词数精确一致才改）。"""
    q = question or ""
    if not q or (module or "").strip() != "yanyu":
        return q
    sub = (submodule or "").strip()
    is_fill = sub == "逻辑填空" or bool(_FILL_PROMPT_TAIL_RE.search(q))
    if not is_fill:
        return q
    if any(ch in q for ch in ("_", "（", "(", "［", "[")):
        return q

    opts = _parse_options_dict(options)
    if len(opts) < 3:
        return q
    counts = [len([w for w in _OPT_SPLIT_RE.split(v.strip()) if w]) for v in opts.values() if v.strip()]
    if len(counts) < 3:
        return q
    # 至少 3 个选项词数一致，且为 1~5 空
    expected = max(set(counts), key=counts.count)
    if counts.count(expected) < 3 or not (1 <= expected <= 5):
        return q

    m_tail = _FILL_PROMPT_TAIL_RE.search(q)
    body = q[: m_tail.start()] if m_tail else q
    tail = q[m_tail.start() :] if m_tail else ""

    # 跳过带编号分句之间的空格（如 “。 ②”），仅统计候选空位
    candidates: list[re.Match] = []
    for m in _FILL_GAP_RE.finditer(body):
        nxt = body[m.end() : m.end() + 1]
        if nxt in "①②③④⑤⑥⑦⑧⑨⑩":
            continue
        candidates.append(m)

    if len(candidates) != expected:
        return q

    out_parts: list[str] = []
    pos = 0
    for m in candidates:
        out_parts.append(body[pos : m.start()])
        out_parts.append("________")
        pos = m.end()
    out_parts.append(body[pos:])
    return "".join(out_parts) + tail


# ---------------------------------------------------------------------------
# 4. 全五模块对称纠偏 + 无关前缀剥离 + 错拼检测（R16）
# ---------------------------------------------------------------------------

_KAODIAN_MAP: dict[str, tuple[str, str]] = {
    # 判断推理 - 定义判断
    "常规问法": ("panduan", "定义判断"),
    "主客体": ("panduan", "定义判断"),
    "拆词": ("panduan", "定义判断"),
    "故事类": ("panduan", "定义判断"),
    "多定义": ("panduan", "定义判断"),
    "单定义": ("panduan", "定义判断"),
    "方式目的": ("panduan", "定义判断"),
    "原因结果": ("panduan", "定义判断"),
    "条件结果": ("panduan", "定义判断"),
    "同构选项": ("panduan", "定义判断"),
    "列举排除": ("panduan", "定义判断"),
    "定义判断": ("panduan", "定义判断"),
    # 判断推理 - 逻辑判断
    "搭桥": ("panduan", "逻辑判断"),
    "常规翻译": ("panduan", "逻辑判断"),
    "组合排列-材料": ("panduan", "逻辑判断"),
    "组合排列": ("panduan", "逻辑判断"),
    "日常结论": ("panduan", "逻辑判断"),
    "必要条件": ("panduan", "逻辑判断"),
    "拆桥": ("panduan", "逻辑判断"),
    "从确定信息开始推": ("panduan", "逻辑判断"),
    "从最大信息开始推": ("panduan", "逻辑判断"),
    "原因解释": ("panduan", "逻辑判断"),
    "假设": ("panduan", "逻辑判断"),
    "只有一真/一假": ("panduan", "逻辑判断"),
    "两真两假": ("panduan", "逻辑判断"),
    "推理形式": ("panduan", "逻辑判断"),
    "框架题": ("panduan", "逻辑判断"),
    "代入法": ("panduan", "逻辑判断"),
    "集合推理": ("panduan", "逻辑判断"),
    "因果倒置": ("panduan", "逻辑判断"),
    "他因削弱": ("panduan", "逻辑判断"),
    "否定论点": ("panduan", "逻辑判断"),
    "直接否定论点": ("panduan", "逻辑判断"),
    "削弱论据": ("panduan", "逻辑判断"),
    "补充论据": ("panduan", "逻辑判断"),
    "对比实验": ("panduan", "逻辑判断"),
    "双观点": ("panduan", "逻辑判断"),
    "翻译推理": ("panduan", "逻辑判断"),
    "真假推理": ("panduan", "逻辑判断"),
    "平行结构": ("panduan", "逻辑判断"),
    "前提假设": ("panduan", "逻辑判断"),
    "加强论证": ("panduan", "逻辑判断"),
    "削弱论证": ("panduan", "逻辑判断"),
    "归因论证": ("panduan", "逻辑判断"),
    "逻辑错误": ("panduan", "逻辑判断"),
    # 判断推理 - 类比推理
    "语义关系-近义关系": ("panduan", "类比推理"),
    "语义关系-反义关系": ("panduan", "类比推理"),
    "语义关系-比喻象征义": ("panduan", "类比推理"),
    "语义-其他": ("panduan", "类比推理"),
    "拆分思维": ("panduan", "类比推理"),
    "语法关系": ("panduan", "类比推理"),
    "并列关系": ("panduan", "类比推理"),
    "包容关系": ("panduan", "类比推理"),
    "交叉关系": ("panduan", "类比推理"),
    "全同关系": ("panduan", "类比推理"),
    "种属关系": ("panduan", "类比推理"),
    "组成关系": ("panduan", "类比推理"),
    "对应关系": ("panduan", "类比推理"),
    "功能对应": ("panduan", "类比推理"),
    "材料对应": ("panduan", "类比推理"),
    "因果对应": ("panduan", "类比推理"),
    "时间顺承": ("panduan", "类比推理"),
    "属性对应": ("panduan", "类比推理"),
    "地点对应": ("panduan", "类比推理"),
    "职业对应": ("panduan", "类比推理"),
    "目的对应": ("panduan", "类比推理"),
    # 数量关系
    "相遇追及": ("shuliang", "行程问题"),
    "流水行船": ("shuliang", "行程问题"),
    "火车过桥": ("shuliang", "行程问题"),
    "环形追及": ("shuliang", "行程问题"),
    "比例行程": ("shuliang", "行程问题"),
    "平均速度": ("shuliang", "行程问题"),
    "行程问题": ("shuliang", "行程问题"),
    "三集合": ("shuliang", "容斥原理"),
    "两集合": ("shuliang", "容斥原理"),
    "容斥原理": ("shuliang", "容斥原理"),
    "给完工时间型": ("shuliang", "工程问题"),
    "给效率比例型": ("shuliang", "工程问题"),
    "给具体单位型": ("shuliang", "工程问题"),
    "工程问题": ("shuliang", "工程问题"),
    "最不利构造": ("shuliang", "最值问题"),
    "数列构造": ("shuliang", "最值问题"),
    "多集合反向构造": ("shuliang", "最值问题"),
    "最值问题": ("shuliang", "最值问题"),
    "相邻问题": ("shuliang", "排列组合与概率"),
    "不相邻问题": ("shuliang", "排列组合与概率"),
    "捆绑法": ("shuliang", "排列组合与概率"),
    "插空法": ("shuliang", "排列组合与概率"),
    "隔板法": ("shuliang", "排列组合与概率"),
    "分类分步": ("shuliang", "排列组合与概率"),
    "古典概率": ("shuliang", "排列组合与概率"),
    "概率问题": ("shuliang", "排列组合与概率"),
    "排列组合": ("shuliang", "排列组合与概率"),
    "经济利润": ("shuliang", "经济利润"),
    "分段计费": ("shuliang", "经济利润"),
    "利润率折扣": ("shuliang", "经济利润"),
    "几何问题": ("shuliang", "几何问题"),
    "几何计算": ("shuliang", "几何问题"),
    "几何特性": ("shuliang", "几何问题"),
    "浓度问题": ("shuliang", "浓度问题"),
    "溶液问题": ("shuliang", "浓度问题"),
    "年龄问题": ("shuliang", "年龄问题"),
    "星期日期": ("shuliang", "周期与日期"),
    "周期问题": ("shuliang", "周期与日期"),
    "方程法": ("shuliang", "计算问题"),
    "不定方程": ("shuliang", "计算问题"),
    "赋值法": ("shuliang", "计算问题"),
    "倍数特性": ("shuliang", "计算问题"),
    "牛吃草": ("shuliang", "计算问题"),
    "鸡兔同笼": ("shuliang", "计算问题"),
    "植树问题": ("shuliang", "植树与方阵"),
    "方阵问题": ("shuliang", "植树与方阵"),
    # 资料分析
    "综合分析": ("ziliao", "综合分析"),
    "综合资料": ("ziliao", "综合分析"),
    "比值计算": ("ziliao", "平均数与倍数"),
    "比值比较": ("ziliao", "平均数与倍数"),
    "现期平均数": ("ziliao", "平均数与倍数"),
    "基期平均数": ("ziliao", "平均数与倍数"),
    "两期平均数": ("ziliao", "平均数与倍数"),
    "现期倍数": ("ziliao", "平均数与倍数"),
    "基期倍数": ("ziliao", "平均数与倍数"),
    "直接找数": ("ziliao", "简单计算与读数"),
    "简单加减计算": ("ziliao", "简单计算与读数"),
    "排序类": ("ziliao", "简单计算与读数"),
    "现期计算": ("ziliao", "简单计算与读数"),
    "现期比重": ("ziliao", "比重"),
    "基期比重": ("ziliao", "比重"),
    "两期比重": ("ziliao", "比重"),
    "一般增长率": ("ziliao", "增长率"),
    "间隔增长率": ("ziliao", "增长率"),
    "混合增长率": ("ziliao", "增长率"),
    "年均增长率": ("ziliao", "增长率"),
    "增长率比较": ("ziliao", "增长率"),
    "增长量计算": ("ziliao", "增长量"),
    "增长量比较": ("ziliao", "增长量"),
    "年均增长量": ("ziliao", "增长量"),
    "基期计算": ("ziliao", "基期与现期"),
    "间隔基期": ("ziliao", "基期与现期"),
    "基期和差": ("ziliao", "基期与现期"),
    "基期比较": ("ziliao", "基期与现期"),
    "现期量计算": ("ziliao", "基期与现期"),
    # 言语理解
    "接语选择题": ("yanyu", "语句表达"),
    "语句排序": ("yanyu", "语句表达"),
    "语句填空": ("yanyu", "语句表达"),
    "主题词": ("yanyu", "中心理解"),
    "行文脉络": ("yanyu", "中心理解"),
    "转折关系": ("yanyu", "中心理解"),
    "因果关系": ("yanyu", "中心理解"),
    "词的辨析-搭配对象": ("yanyu", "逻辑填空"),
    "词的辨析-词义侧重": ("yanyu", "逻辑填空"),
    "实词填空": ("yanyu", "逻辑填空"),
    "成语辨析": ("yanyu", "逻辑填空"),
    "细节判断": ("yanyu", "细节理解"),
    "标题填入": ("yanyu", "标题填入"),
    # 常识判断（用于把误分进 ziliao/yanyu 等模块的常识题归正回来）
    "行政法": ("changshi", "法律"),
    "民法典": ("changshi", "法律"),
    "刑法": ("changshi", "法律"),
    "宪法": ("changshi", "法律"),
    "诉讼法": ("changshi", "法律"),
    "法理学": ("changshi", "法律"),
    "劳动法和经济法": ("changshi", "法律"),
    "其他法律法规": ("changshi", "法律"),
    "重要文件": ("changshi", "政治"),
    "重要会议讲话": ("changshi", "政治"),
    "时事政治": ("changshi", "政治"),
    "时政热点": ("changshi", "政治"),
    "政治常识": ("changshi", "政治"),
    "新思想总论": ("changshi", "政治"),
    "党的历史": ("changshi", "政治"),
    "党章党纪": ("changshi", "政治"),
    "唯物辩证法": ("changshi", "政治"),
    "唯物史观": ("changshi", "政治"),
    "唯物论": ("changshi", "政治"),
    "认识论": ("changshi", "政治"),
    "经济建设": ("changshi", "政治"),
    "社会建设": ("changshi", "政治"),
    "生态文明建设": ("changshi", "政治"),
    "文化建设": ("changshi", "政治"),
    "政治建设": ("changshi", "政治"),
    "宏观经济与调控政策": ("changshi", "经济"),
    "微观经济": ("changshi", "经济"),
    "市场经济": ("changshi", "经济"),
    "文化常识": ("changshi", "历史人文"),
    "文学常识": ("changshi", "历史人文"),
    "人文常识": ("changshi", "历史人文"),
    "中国历史": ("changshi", "历史人文"),
    "中国地理": ("changshi", "地理国情"),
    "自然地理": ("changshi", "地理国情"),
    "世界地理": ("changshi", "地理国情"),
    "科技常识": ("changshi", "科技"),
    "科技理论与成就": ("changshi", "科技"),
    "物理常识": ("changshi", "科技"),
    "化学常识": ("changshi", "科技"),
    "生物常识": ("changshi", "科技"),
    "生活常识": ("changshi", "科技"),
    "管理常识": ("changshi", "管理与公文"),
    "管理学常识": ("changshi", "管理与公文"),
    "公文写作与处理": ("changshi", "管理与公文"),
    "行政管理": ("changshi", "管理与公文"),
}

_STOP_BIGRAMS = {
    "以下", "哪项", "如果", "为真", "下列", "说法", "正确", "错误", "一项", "题干",
    "材料", "根据", "可以", "推出", "最能", "解释", "削弱", "加强", "关于", "属于",
    "上述", "定义", "选项", "本题", "考查", "第一", "第二", "第三", "第四", "答案",
    "可知", "因为", "所以", "因此", "但是", "然而", "那么", "或者", "并且", "以及",
    "其中", "分别", "同时", "通过", "进行", "使用", "出现", "表示", "认为", "指出",
    "说明", "表明", "情况", "问题", "方式", "方法", "过程", "结果", "影响", "作用",
    "发展", "变化", "分析", "对比", "比较", "排除", "保留", "当选", "符合", "题意",
    "文意", "语境", "对应", "关系", "逻辑", "特征", "规律", "条件", "信息", "结论",
    "论点", "论据", "前提", "假设", "矛盾", "不是", "不能", "不会", "没有", "一个",
    "一种", "这些", "那些", "他们", "我们", "自己", "这个", "那个", "什么", "如何",
    "主要", "重要", "可能", "一定", "必须", "应该", "需要", "已经", "开始", "成为",
    "具有", "存在", "由于", "对于", "而言", "之间", "之上", "之下", "前后", "左右",
    "的是", "是指", "意思", "含义", "词语", "词义", "成语", "填入", "画横",
    "横线", "部分", "恰当", "依次", "一段", "文字", "文段", "作者", "意图", "观点",
    "故正", "确答", "案为", "步：", "项：", "项错", "项正", "一步", "二步",
    "三步", "逐一", "代入", "判断", "关键", "找出", "确定", "可得",
    "计算", "公式", "数值", "数据", "比例", "比重", "增长", "下降", "同比",
    "环比", "平均", "总量", "数量", "时间", "程度", "范围", "内容", "形式", "性质",
}

_KAODIAN_RE = re.compile(r"考点：([^】\n]+)")
_EXPL_STRIP_HEADER_RE = re.compile(r"^【[^】]*】\s*")
_EXPL_STRIP_FOOTER_RE = re.compile(r"\n?考点[^\n]*$")
_CHINESE_RUN_RE = re.compile(r"[\u4e00-\u9fff]{2,}")
_NUM_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?")
_PROBLEM_SPLIT_RE = re.compile(r"(?:\n|\s{2,})问题[：:]\s*")
_BACKREF_TO_MATERIAL_RE = re.compile(r"(?:上述材料|根据材料|材料中|根据上文|上文|该文|这段文字|上述文字|文中|文章|短文)")


def _extract_bigrams(text: str) -> set[str]:
    grams: set[str] = set()
    for run in _CHINESE_RUN_RE.findall(text):
        for i in range(len(run) - 1):
            bg = run[i : i + 2]
            if bg not in _STOP_BIGRAMS:
                grams.add(bg)
    return grams


def _stem_expl_coherent(
    question: str,
    explanation: str,
    target_mod: str,
    target_sub: str,
    options: Any = None,
) -> bool:
    """判断题目文本与解析是否来自同一道题（而非导入时错拼两道无关题）。"""
    q = (question or "").strip()
    e_body = _EXPL_STRIP_HEADER_RE.sub("", (explanation or "").strip())
    e_body = _EXPL_STRIP_FOOTER_RE.sub("", e_body)
    if not q or not e_body:
        return True

    if target_sub == "类比推理":
        q_clean = re.sub(r"[（）()：:、，,。？?对于相当于\s]", "", q)
        if len(q_clean) >= 2:
            hit_chars = sum(1 for ch in set(q_clean) if ch in e_body)
            return hit_chars >= max(2, int(len(set(q_clean)) * 0.5))

    # 常识题短题干（如“下列说法错误的是：”）的核心实体常在选项中
    compare_q = q
    if target_mod == "changshi" and options:
        opts = _parse_options_dict(options)
        if opts:
            compare_q = q + "\n" + "\n".join(opts.values())

    q_grams = _extract_bigrams(compare_q)
    e_grams = _extract_bigrams(e_body)
    overlap = q_grams & e_grams
    q_nums = set(_NUM_TOKEN_RE.findall(compare_q))
    e_nums = set(_NUM_TOKEN_RE.findall(e_body))
    meaningful_nums = (q_nums & e_nums) - {"1", "2", "3", "4", "5", "6", "7", "8", "9", "10"}

    if len(overlap) >= 3:
        return True
    if len(overlap) >= 2 and (len(meaningful_nums) >= 1 or len(compare_q) < 120):
        return True
    if target_mod in ("shuliang", "ziliao") and len(meaningful_nums) >= 2 and len(overlap) >= 1:
        return True
    if len(compare_q) <= 35 and len(overlap) >= 1:
        return True
    return False


def strip_spliced_material_prefix(
    question: str | None,
    explanation: str | None,
    target_mod: str,
    target_sub: str,
) -> str | None:
    """当题干包含 `无关阅读文章\\n问题：完整真题` 错拼结构时，安全剥离无关前缀并返回纯题干。"""
    if target_mod == "ziliao" or not question or not explanation:
        return None
    q = str(question).strip()
    matches = list(_PROBLEM_SPLIT_RE.finditer(q))
    if not matches:
        return None
    m = matches[-1]
    prefix = q[: m.start()].strip()
    actual_q = q[m.end() :].strip()
    if len(prefix) < 60 or len(actual_q) < 15:
        return None
    if _BACKREF_TO_MATERIAL_RE.search(actual_q):
        return None

    if not _stem_expl_coherent(actual_q, explanation, target_mod, target_sub):
        return None

    e_body = _EXPL_STRIP_HEADER_RE.sub("", (explanation or "").strip())
    e_body = _EXPL_STRIP_FOOTER_RE.sub("", e_body)
    p_grams = _extract_bigrams(prefix)
    e_grams = _extract_bigrams(e_body)
    a_grams = _extract_bigrams(actual_q)
    actual_overlap = a_grams & e_grams
    prefix_only_overlap = (p_grams - a_grams) & e_grams
    p_nums = set(_NUM_TOKEN_RE.findall(prefix)) - set(_NUM_TOKEN_RE.findall(actual_q))
    e_nums = set(_NUM_TOKEN_RE.findall(e_body))
    prefix_num_overlap = (p_nums & e_nums) - {"1", "2", "3", "4", "5", "6", "7", "8", "9", "10"}

    if len(prefix_only_overlap) <= 1 and len(prefix_num_overlap) == 0:
        return actual_q
    prefix_density = len(prefix_only_overlap) / max(1, len(p_grams))
    if (
        len(prefix) >= 200
        and len(actual_overlap) >= 4
        and len(prefix_only_overlap) <= 4
        and prefix_density < 0.025
        and len(prefix_only_overlap) * 3 <= len(actual_overlap)
        and len(prefix_num_overlap) == 0
    ):
        return actual_q
    return None


def _detect_target_from_explanation(explanation: str) -> tuple[str, str] | None:
    """从解析【考点】或强结构句式推断题目真实所属 (module, submodule)。"""
    e = (explanation or "").strip()
    if not e:
        return None
    m = _KAODIAN_RE.search(e)
    if m:
        raw = m.group(1).strip()
        if raw in _KAODIAN_MAP:
            return _KAODIAN_MAP[raw]
        for part in raw.split():
            if part in _KAODIAN_MAP:
                return _KAODIAN_MAP[part]

    if _CHANGSHI_EXPL_RE.search(e):
        if "法律" in e[:80]:
            return ("changshi", "法律")
        if "政治" in e[:80] or "时事政治" in e[:80] or "马克思主义" in e[:80] or "新思想" in e[:80]:
            return ("changshi", "政治")
        if "经济" in e[:80]:
            return ("changshi", "经济")
        if "科技" in e[:80]:
            return ("changshi", "科技")
        if "地理" in e[:80]:
            return ("changshi", "地理国情")
        if "人文" in e[:80] or "历史" in e[:80]:
            return ("changshi", "历史人文")
        if "管理" in e[:80] or "公文" in e[:80]:
            return ("changshi", "管理与公文")
        return ("changshi", "政治")
    if "第一步：找出定义关键词" in e:
        return ("panduan", "定义判断")
    if "第一步：判断题干词语间逻辑关系" in e:
        return ("panduan", "类比推理")
    if re.search(r"第一步：(?:找出论点和论据|翻译题干|找出题干矛盾|分析题干条件|整理题干条件|分析题干推理形式)", e):
        return ("panduan", "逻辑判断")
    if "日常结论题，根据题干信息" in e:
        return ("panduan", "逻辑判断")
    if "本题为接语选择题" in e:
        return ("yanyu", "语句表达")
    return None


def detect_canonical_module(
    module: str | None,
    question: str | None,
    explanation: str | None,
    options: Any = None,
) -> tuple[str, str | None, str | None]:
    """全五模块对称分类校验：
    - ('keep', None, None): 分类与内容一致，保持不变
    - ('reclassify', target_mod, target_sub): 题干解析一致但错分模块，归正
    - ('disable_mismatch', None, None): 题干与解析错拼自两道不同题目
    """
    cur_mod = (module or "").strip()
    q = (question or "").strip()
    e = (explanation or "").strip()
    if not q or not e:
        return ("keep", None, None)

    target = _detect_target_from_explanation(e)
    if target is None or target[0] == cur_mod:
        if re.match(r"^(?:材料①|材料根据下图|材料因)", q) and len(q) >= 80:
            if not _stem_expl_coherent(q, e, cur_mod or "changshi", "", options=options):
                return ("disable_mismatch", None, None)
        return ("keep", None, None)

    target_mod, target_sub = target
    # 排除言语理解中“逻辑填空/中心理解”偶用“因果关系/转折关系”标签误判
    if cur_mod == "yanyu" and target_mod == "yanyu":
        return ("keep", None, None)
    if not _stem_expl_coherent(q, e, target_mod, target_sub, options=options):
        return ("disable_mismatch", None, None)
    return ("reclassify", target_mod, target_sub)


def classify_changshi_defect(
    question: str | None,
    explanation: str | None,
) -> tuple[str, str | None, str | None]:
    """兼容接口：等价于 detect_canonical_module('changshi', ...)。"""
    return detect_canonical_module("changshi", question, explanation)


# ---------------------------------------------------------------------------
# 5. 逻辑翻译解析中的 [图] 箭头还原
# ---------------------------------------------------------------------------

_LOGIC_TRANSLATION_RE = re.compile(
    r"(?:考点：(?:常规翻译|翻译推理|集合推理|推理形式|逆否等价|假言命题|联言选言)|第一步：翻译|翻译题干|逆否等价|肯前必肯后|否后必否前)"
)
_MATH_GUARD_RE = re.compile(r"考点：(?:简单加减计算|方程|计算|增长|比重|平均数|倍数|基期|现期|工程|行程|几何|浓度)")


def restore_logic_arrows_in_explanation(explanation: str | None) -> str:
    """仅对逻辑翻译解析还原 [图] 占位符为推出箭头 → 与前置否定 ¬。"""
    if not explanation or "[图]" not in explanation:
        return explanation or ""
    if not _LOGIC_TRANSLATION_RE.search(explanation):
        return explanation
    if _MATH_GUARD_RE.search(explanation):
        return explanation

    out = explanation
    out = re.sub(
        r"([^\s①②③④⑤⑥⑦⑧⑨⑩（(）)：:、；;，,\n有占为])\[图\]\[图\]([^\s；;，,。\n的个倍元万亿%])",
        r"\1 → ¬\2",
        out,
    )
    out = re.sub(
        r"([^\s①②③④⑤⑥⑦⑧⑨⑩（(）)：:、；;，,\n有占为])\[图\]([^\s；;，,。\n的个倍元万亿%])",
        r"\1 → \2",
        out,
    )
    out = re.sub(
        r"([①②③④⑤⑥⑦⑧⑨⑩（(）)：:、；;，,\n]\s*)\[图\](?=[\u4e00-\u9fffA-Za-z])",
        r"\1¬",
        out,
    )
    return out


# ---------------------------------------------------------------------------
# 6. 统一两阶段入口：normalize_question + inspect_question
# ---------------------------------------------------------------------------

def normalize_question(item: dict) -> tuple[dict, list[str]]:
    """无损、确定性的入库前规范化（不修改原字典，返回副本与命中动作码列表）。"""
    out = dict(item or {})
    actions: list[str] = []

    mod = (out.get("module") or "").strip()
    sub = (out.get("submodule") or "").strip() or None
    q_text = out.get("question") or ""
    e_text = out.get("explanation") or ""
    opts = out.get("options")

    # 1) 解析抓取源前缀/广告清洗（安全保底）
    if e_text:
        cleaned_e = quality.sanitize_explanation(e_text)
        if cleaned_e and cleaned_e != e_text:
            e_text = cleaned_e
            out["explanation"] = e_text
            actions.append("R24_expl_sanitized")

    # 2) 全五模块对称分类检测 + 无关前缀剥离
    if mod in VALID_MODULES and q_text and e_text:
        act, target_mod, target_sub = detect_canonical_module(mod, q_text, e_text, options=opts)
        if act == "reclassify" and target_mod and target_sub:
            mod = target_mod
            sub = target_sub
            out["module"] = mod
            out["submodule"] = sub
            if "tag3" in out:
                out["tag3"] = None
            actions.append("R20_reclassified")

        stripped = strip_spliced_material_prefix(q_text, e_text, mod, sub or "")
        if stripped is not None and stripped != q_text:
            q_text = stripped
            out["question"] = q_text
            actions.append("R21_prefix_stripped")

    # 3) 逻辑填空单空格补全横线
    if mod == "yanyu" and q_text:
        filled = normalize_logic_fill_blanks(mod, sub, q_text, opts)
        if filled != q_text:
            q_text = filled
            out["question"] = q_text
            actions.append("R22_blanks_filled")

    # 4) 逻辑翻译解析箭头还原
    if e_text and "[图]" in e_text:
        arrowed = restore_logic_arrows_in_explanation(e_text)
        if arrowed != e_text:
            e_text = arrowed
            out["explanation"] = e_text
            actions.append("R23_logic_arrows_restored")

    # 5) 规范二级题型名对齐 taxonomy.json
    if mod in VALID_MODULES and sub:
        canon_sub = taxonomy.group_name(mod, sub)
        if canon_sub and canon_sub != sub:
            out["submodule"] = canon_sub

    return out, actions


def _bad_options_structural(opts: dict[str, str]) -> str | None:
    if len(opts) < 2:
        return "options_too_few"
    vals = [str(v).strip() for v in opts.values()]
    if any(not v for v in vals):
        return "options_empty_value"
    # 纯图推题选项可能都是 "A"/"B"/"C"/"D"，但任意两项内容完全相同（如 B=C）说明错乱
    if len(set(vals)) < len(vals):
        return "options_duplicate_value"
    return None


def inspect_question(item: dict, *, qimg_dir: str | None = None) -> dict[str, list[str]]:
    """对（已规范化的）题目执行结构与内容完整性检查，返回 hard_errors 与 soft_flags。"""
    hard: list[str] = []
    soft: list[str] = []

    mod = (item.get("module") or "").strip()
    q_text = (item.get("question") or "").strip()
    e_text = (item.get("explanation") or "").strip()
    ans = (item.get("answer") or "").strip().upper()
    opts = _parse_options_dict(item.get("options"))
    img = item.get("image")
    opt_imgs = item.get("option_imgs")

    # R17 基础结构完整性
    if mod not in VALID_MODULES or not q_text or not ans:
        hard.append("R17_structural_broken")
    else:
        opt_err = _bad_options_structural(opts)
        if opt_err and not opt_imgs:
            hard.append("R17_structural_broken")
        elif opts:
            # 答案字母必须在选项键内（支持单选与多选）
            letters = [ch for ch in ans if ch in "ABCDEFGH"]
            if not letters or any(ch not in opts for ch in letters):
                hard.append("R17_structural_broken")

    # R17 解析结论与标准答案冲突（单选题）
    if quality.answer_letter_conflict(item):
        hard.append("R17_answer_conflict")

    # R14 题干丢失关键百分数/增长率
    if mod in ("ziliao", "shuliang") and is_missing_pct_in_stem(q_text):
        hard.append("R14_missing_pct")

    # R15 缺统计图表/文字材料，或声明配图文件不存在
    if is_ziliao_missing_material(mod, q_text, img, e_text):
        hard.append("R15_missing_material")
    if missing_image_files(img, opt_imgs, qimg_dir):
        hard.append("R15_missing_image_file")

    # R16 题干与解析错拼
    if mod in VALID_MODULES and q_text and e_text:
        act, _, _ = detect_canonical_module(mod, q_text, e_text, options=opts)
        if act == "disable_mismatch":
            hard.append("R16_splice_mismatch")

    # R18 解析残留 [图] 占位符（软标：新入库转待审，存量治理追踪）
    if "[图]" in e_text:
        soft.append("R18_expl_placeholder_tu")

    # R19 单图资料题但解析引用图2/表2（软标：供视觉复核）
    if is_multi_chart_suspect(mod, img, e_text):
        soft.append("R19_multi_chart_suspect")

    return {"hard_errors": hard, "soft_flags": soft}
