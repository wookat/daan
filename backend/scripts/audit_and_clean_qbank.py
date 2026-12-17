"""题库脏数据审计与安全清洗脚本（Task 6）。

用法:
  python scripts/audit_and_clean_qbank.py --db /data/data.db --dry-run --samples 10
  python scripts/audit_and_clean_qbank.py --db /data/data.db --apply --resolve-reports

设计原则:
1. 默认 dry-run，不修改数据库；显式传入 --apply 才落库。
2. 落库前先在库内创建 `qbank_fix_backup_20261218` 备份受影响行的完整原始字段，可一键回滚。
3. 精准区分四类系统性缺陷：
   - 题干关键百分数/增长率缺失（disabled=1）
   - 资料分析/数量缺图缺表缺材料（disabled=1）
   - 常识模块混入判断/数量/资料/言语题：区分“题干与解析错拼”（disabled=1）与“题干解析一致但分类错误”（归正 module/submodule 并清空错配 tag3）
   - 逻辑翻译解析中的 [图] 箭头占位符还原（仅作用于翻译推理类解析）
4. 对 2026-11-26 ~ 2026-12-17 期间核验过的 67 道站内未处理纠错题做定向修复/下架/核验闭环。
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sqlite3
import time
from collections import defaultdict
from typing import Any

BACKUP_TABLE = "qbank_fix_backup_20261218"

# ---------------------------------------------------------------------------
# 1. 题干关键百分数/增长率缺失检测
# ---------------------------------------------------------------------------

_MISSING_PCT_PATTERNS = [
    # 逗号/分号/冒号后紧跟 同比/环比/比上年 + 增长/下降 + 标点或括号（缺数值）
    # 注意：排除“304种产品产量同比增长。”、“财政科技支出比上年下降。”这类无前置逗号的定性概述句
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
# 2. 资料分析 / 数量缺图缺表缺材料检测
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
    r"(?<!\d)(?!19\d\d年|20\d\d年)\d+(?:\.\d+)?"
    r"(?:%|％|亿立方米|万立方米|立方米|平方公里|万公顷|公顷|万亩|亩|亿千瓦时|万千瓦时|千瓦时|万千瓦|千瓦|"
    r"亿元|万元|亿吨|万吨|吨|亿人次|万人次|人次|万户|亿件|万件|万辆|亿辆|万株|万台|万套|万张|万个|万家|万项|万人|万名|"
    r"家|个|元|倍|个百分点|百分点)"
)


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

    # 若解析明显是误归入 ziliao 的常识题（如法律/政治常识），绝不按“缺资料分析材料”下架
    if re.search(r"本题考查(?:政治|法律|人文|科技|经济|地理|管理|管理学|时事政治|公文|马克思主义|新思想|毛中特|理论与政策)", e):
        return None

    if _TRUNCATED_GROWTH_BEFORE_Q.search(q):
        return "ziliao_missing_text_material"

    # 解析明确要求查统计图/统计表，但题干无配图且无内嵌纯文本表格
    if _EXPL_NEEDS_TABLE_OR_CHART.search(e) and not _has_inline_text_table(q):
        return "ziliao_missing_table_or_chart"

    # 题干短且直接引用表/图
    if len(q) < 120 and _STEM_REFS_TABLE_OR_CHART.search(q) and not _has_inline_text_table(q):
        return "ziliao_missing_table_or_chart"

    # 题干以“以下信息可从资料中推出 / 根据上述资料”等回指句开头，前面没有任何材料正文
    if _STEM_REF_ONLY_PREFIX.search(q):
        return "ziliao_missing_text_material"

    n_metrics = len(_NON_YEAR_NUM_RE.findall(q))

    # 题干无文字材料正文（自带量化指标不足2个），且解析引用文字材料段落
    if len(q) < 120 and n_metrics < 2 and _EXPL_NEEDS_TEXT_MATERIAL.search(e):
        return "ziliao_missing_text_material"

    # 超短无图资料题（< 90 字且不足 2 个非年份指标数，必然缺失材料正文）
    if len(q) < 90 and n_metrics < 2:
        return "ziliao_missing_text_material"

    return None


# ---------------------------------------------------------------------------
# 3. 常识模块错分与错拼分类器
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
    "的是", "是指", "意思", "含义", "词语", "词义", "成语", "关系", "填入", "画横",
    "横线", "部分", "恰当", "依次", "一段", "文字", "文段", "作者", "意图", "观点",
    "正确", "故正", "确答", "案为", "步：", "项：", "项错", "项正", "一步", "二步",
    "三步", "逐一", "代入", "判断", "关键", "找出", "确定", "题意", "可知", "可得",
    "计算", "公式", "分别", "数值", "数据", "比例", "比重", "增长", "下降", "同比",
    "环比", "平均", "总量", "数量", "时间", "程度", "范围", "内容", "形式", "性质",
}

_KAODIAN_RE = re.compile(r"考点：([^】\n]+)")
_EXPL_STRIP_HEADER_RE = re.compile(r"^【[^】]*】\s*")
_EXPL_STRIP_FOOTER_RE = re.compile(r"\n?考点[^\n]*$")
_CHINESE_RUN_RE = re.compile(r"[\u4e00-\u9fff]{2,}")
_NUM_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?")


def _extract_bigrams(text: str) -> set[str]:
    grams: set[str] = set()
    for run in _CHINESE_RUN_RE.findall(text):
        for i in range(len(run) - 1):
            bg = run[i : i + 2]
            if bg not in _STOP_BIGRAMS:
                grams.add(bg)
    return grams


def _stem_expl_coherent(question: str, explanation: str, target_mod: str, target_sub: str) -> bool:
    """判断非常识题干与解析是否来自同一道题（而非导入时错拼了两道无关题）。"""
    q = (question or "").strip()
    e_body = _EXPL_STRIP_HEADER_RE.sub("", (explanation or "").strip())
    e_body = _EXPL_STRIP_FOOTER_RE.sub("", e_body)
    if not q or not e_body:
        return True

    # 类比推理题干极短（如 "亭台楼阁：建筑" 或 "柳絮才高 对于 （ ） 相当于 （ ） 对于 惊才风逸"）
    if target_sub == "类比推理":
        q_clean = re.sub(r"[（）()：:、，,。？?对于相当于\s]", "", q)
        if len(q_clean) >= 2:
            hit_chars = sum(1 for ch in set(q_clean) if ch in e_body)
            return hit_chars >= max(2, int(len(set(q_clean)) * 0.5))

    # 定义判断：题干开头的被定义词通常会出现在解析里（故事类除外，故事类也应与解析有词汇交集）
    q_grams = _extract_bigrams(q)
    e_grams = _extract_bigrams(e_body)
    overlap = q_grams & e_grams
    q_nums = set(_NUM_TOKEN_RE.findall(q))
    e_nums = set(_NUM_TOKEN_RE.findall(e_body))
    # 过滤掉常见序号 1,2,3,4
    meaningful_nums = (q_nums & e_nums) - {"1", "2", "3", "4", "5", "6", "7", "8", "9", "10"}

    # 显著错拼特征：题干以 "材料①" 或长科普/新闻段落开头，但解析是完全不同的主题
    if len(overlap) >= 3:
        return True
    if len(overlap) >= 2 and (len(meaningful_nums) >= 1 or len(q) < 120):
        return True
    if target_mod in ("shuliang", "ziliao") and len(meaningful_nums) >= 2 and len(overlap) >= 1:
        return True
    # 极短题干（如 20 字以内的纯定义/短句），1 个实词 bigram + 高字面重合也放行
    if len(q) <= 35 and len(overlap) >= 1:
        return True
    return False


def _detect_non_changshi_target(question: str, explanation: str) -> tuple[str, str] | None:
    """从解析的【考点】或结构特征识别混入常识的非常识目标模块与子模块。"""
    e = (explanation or "").strip()
    if not e:
        return None

    m = _KAODIAN_RE.search(e)
    if m:
        raw = m.group(1).strip()
        if raw in _KAODIAN_MAP:
            return _KAODIAN_MAP[raw]
        # 复合考点（空格分隔，如 "一般增长率 文字资料"）
        for part in raw.split():
            if part in _KAODIAN_MAP:
                return _KAODIAN_MAP[part]

    # 无匹配考点标签时，依靠强结构性解析句式识别（绝不触碰 "本题考查xx常识"）
    if re.search(r"本题考查(?:政治|法律|人文|科技|经济|地理|管理|管理学|时事政治|公文|马克思主义|新思想|毛中特|理论与政策)", e):
        return None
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


_PROBLEM_SPLIT_RE = re.compile(r"(?:\n|\s{2,})问题[：:]\s*")
_BACKREF_TO_MATERIAL_RE = re.compile(r"(?:上述材料|根据材料|材料中|根据上文|上文|该文|这段文字|上述文字|文中|文章|短文)")


def strip_spliced_material_prefix(
    question: str | None,
    explanation: str | None,
    target_mod: str,
    target_sub: str,
) -> str | None:
    """当题干包含 `无关阅读文章\\n问题：完整真题` 错拼结构时，安全剥离无关前缀并返回纯题干。

    仅在满足以下全部条件时返回剥离后的 `actual_q`：
    1. 目标模块不是 ziliao（资料分析材料本来就应在 `问题：` 之前）；
    2. 存在 `问题：` 分隔，且前缀 >= 60 字、后段 >= 15 字；
    3. 后段不回指前缀材料，且后段本身与解析高度一致；
    4. 前缀与解析几乎零重合（重合实词 bigram <= 1 且无有意义共享数字）。
    """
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

    # 后段必须本身与解析一致
    if not _stem_expl_coherent(actual_q, explanation, target_mod, target_sub):
        return None

    # 前缀必须与解析无关（防止把组合排列的真实材料误剥掉）
    e_body = _EXPL_STRIP_HEADER_RE.sub("", (explanation or "").strip())
    e_body = _EXPL_STRIP_FOOTER_RE.sub("", e_body)
    p_grams = _extract_bigrams(prefix)
    e_grams = _extract_bigrams(e_body)
    a_grams = _extract_bigrams(actual_q)
    actual_overlap = a_grams & e_grams
    # 剔除 actual_q 已包含的词后，看 prefix 是否还有独立命中解析的实词
    prefix_only_overlap = (p_grams - a_grams) & e_grams
    p_nums = set(_NUM_TOKEN_RE.findall(prefix)) - set(_NUM_TOKEN_RE.findall(actual_q))
    e_nums = set(_NUM_TOKEN_RE.findall(e_body))
    prefix_num_overlap = (p_nums & e_nums) - {"1", "2", "3", "4", "5", "6", "7", "8", "9", "10"}

    if len(prefix_only_overlap) <= 1 and len(prefix_num_overlap) == 0:
        return actual_q
    # 超长无关文章前缀（>=200字）可能偶然撞上 2~3 个泛词，按重合密度与后段主导度判别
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


def classify_changshi_defect(
    question: str | None,
    explanation: str | None,
) -> tuple[str, str | None, str | None]:
    """对 module='changshi' 的题目判别：
    - ('keep', None, None): 正常常识题，保持不变
    - ('reclassify', target_mod, target_sub): 题干解析一致，归正分类
    - ('disable_mismatch', None, None): 题干与解析错拼，下架
    """
    q = (question or "").strip()
    e = (explanation or "").strip()
    if not q or not e:
        return ("keep", None, None)

    target = _detect_non_changshi_target(q, e)
    if target is None:
        # 即使解析标了常识考点，若题干强行拼了“材料①/材料根据下图”长段且与解析核心实体完全无关，亦判错拼
        if re.match(r"^(?:材料①|材料根据下图|材料因)", q) and len(q) >= 80:
            if not _stem_expl_coherent(q, e, "changshi", ""):
                return ("disable_mismatch", None, None)
        return ("keep", None, None)

    target_mod, target_sub = target
    if not _stem_expl_coherent(q, e, target_mod, target_sub):
        return ("disable_mismatch", None, None)
    return ("reclassify", target_mod, target_sub)


# ---------------------------------------------------------------------------
# 4. 逻辑翻译解析中的 [图] 箭头还原
# ---------------------------------------------------------------------------

_LOGIC_TRANSLATION_RE = re.compile(
    r"(?:考点：(?:常规翻译|翻译推理|集合推理|推理形式|逆否等价|假言命题|联言选言)|第一步：翻译|翻译题干|逆否等价|肯前必肯后|否后必否前)"
)
_MATH_GUARD_RE = re.compile(r"考点：(?:简单加减计算|方程|计算|增长|比重|平均数|倍数|基期|现期|工程|行程|几何|浓度)")


def restore_logic_arrows_in_explanation(explanation: str | None) -> str:
    """仅对逻辑翻译解析还原 [图] 占位符为推出箭头 →（必要时还原前置否定 ¬）。"""
    if not explanation or "[图]" not in explanation:
        return explanation or ""
    if not _LOGIC_TRANSLATION_RE.search(explanation):
        return explanation
    if _MATH_GUARD_RE.search(explanation):
        return explanation

    out = explanation
    # 1) 双 [图] 位于命题之间：A[图][图]B → A → ¬B
    out = re.sub(
        r"([^\s①②③④⑤⑥⑦⑧⑨⑩（(）)：:、；;，,\n])\[图\]\[图\]([^\s；;，,。\n])",
        r"\1 → ¬\2",
        out,
    )
    # 2) 单 [图] 位于命题之间：A[图]B → A → B（支持右端带 - 或 ¬）
    out = re.sub(
        r"([^\s①②③④⑤⑥⑦⑧⑨⑩（(）)：:、；;，,\n])\[图\]([^\s；;，,。\n])",
        r"\1 → \2",
        out,
    )
    # 3) 位于序号/括号/标点之后紧跟命题的 [图]：如 ①[图]参加 / （3）[图]丙 → ¬
    out = re.sub(
        r"([①②③④⑤⑥⑦⑧⑨⑩（(）)：:、；;，,\n]\s*)\[图\](?=[\u4e00-\u9fffA-Za-z])",
        r"\1¬",
        out,
    )
    return out


# ---------------------------------------------------------------------------
# 5. 已逐题人工复核的 2026-11-26 ~ 2026-12-17 专项闭环清单
# ---------------------------------------------------------------------------

MANUAL_DISABLES: dict[int, str] = {
    246418: "该真题（2025国考）缺少一拖五公共材料题干无法作答，已下架该题",
    246360: "B/C选项在原导入时混入了下一题题干且缺少完整B项内容，已下架该题",
    274953: "题干缺少2014年基期数据且解析为空，无法计算年均增速，已下架该题",
    296403: "选项设置存在多选歧义（A/B/C/D均属法定工伤或视同工伤情形），已下架该题",
    413166: "题目选项A/C/D均与原文相符、存在多解错误，已下架该题",
    319692: "题目选项A/B/D均与原文相符、存在多解错误，已下架该题",
    6580735: "资料分析缺少A股前10二级行业市值统计表，无法计算，已下架该题",
    6579378: "资料分析缺少图2（2016-2021年汽油出口金额），无法计算，已下架该题",
    6598725: "资料分析缺少表2（山东省十七地市主要污染物排放量），无法计算，已下架该题",
    6603962: "题干错拼了两道无关题目（应届生分组+汽车碰撞）且错分在类比推理，已下架该题",
}

MANUAL_FIXES: dict[int, dict[str, Any]] = {
    296743: {
        "question": (
            "根据2019年全国房地产开发投资相关统计数据：2019年全国房地产开发投资132194亿元，"
            "比上年增长9.9%，增速比上年加快0.4个百分点；2018年全国房地产开发投资120264亿元。"
            "2018年全国房地产开发投资比上年增长多少？"
        ),
        "note": "已在题干补全缺失条件“增速比上年加快0.4个百分点”，与解析及答案C（9.5%）对齐",
    },
    6598679: {
        "module": "shuliang",
        "submodule": "计算问题",
        "tag3": None,
        "explanation": (
            "【正确率 53%】\n"
            "最终转会费为2900万欧元，减去基本转会费2000万欧元，剩余900万欧元为加付总金额。"
            "设该球员本赛季出场 x 次（0≤x≤38，x为整数），获得名次加付的金额为 y 万欧元"
            "（y 可取 600、500、400、300 或 0），则有 30x + y = 900。\n"
            "因为 30x 和 900 均能被 30 整除，所以 y 也必须能被 30 整除：\n"
            "① 当 y = 600 时，x = 10；\n"
            "② 当 y = 300 时，x = 20；\n"
            "③ 当 y = 0 时，x = 30。\n"
            "均不超过总场次 38 场，共3种符合题意的情况。\n"
            "故正确答案为C。"
        ),
        "note": "本题为纯文字数量关系题无需配图，已归正至数量关系-计算问题并还原解析中的公式占位符",
    },
    6596791: {
        "question": (
            "他的新著可以归入“灿烂的书”之列。他用自己的性情和心智，________先贤的思想，"
            "不仅________出文化的基本框架，还________了文化的核心问题，"
            "对文化的几个比较复杂的问题，有几番精彩阐述。依次填入画横线部分最恰当的一项是："
        ),
        "note": "已为题干三处空缺补全下划线（________）",
    },
    6595731: {
        "question": (
            "①那时处处都是歌声和________的胡琴声，圆润的喉咙，确实是很少的。"
            "②逛南京像逛古董铺子，到处都有些时代侵蚀的遗痕。你可以摩挲，可以凭吊，可以________遐想。"
            "③一座依山傍水的江南宅院。在这个现代气息无所不在的时代里，它带着几分________，"
            "想必此处已许久无人造访。填入划横线部分最恰当的一项是："
        ),
        "note": "已为题干三处空缺补全下划线（________）",
    },
    6582592: {
        "explanation": (
            "【正确率 68%｜考点：两期比重】\n"
            "根据题干“2022年······的占比较去年约”，结合选项为“上升/下降了+百分点”，"
            "可判定本题为两期比重问题。定位文字材料第一段可得：2022年，我国国内废钢资源总供应量"
            "2.62亿吨（B=26200万吨），同比下降3.28%（b=-3.28%）；其中，加工废钢约5423.61万吨（A），"
            "同比下降12.48%（a=-12.48%）。\n"
            "根据两期比重差公式：(A/B)×(a-b)/(1+a)，则题干所求为 "
            "(5423.61/26200)×(-12.48%-(-3.28%))/(1-12.48%) ≈ 20.7%×(-9.2%)/0.8752 ≈ -2.18%，"
            "即较去年约下降了2.2个百分点。\n"
            "故正确答案为D。\n"
            "考点两期比重综合资料"
        ),
        "note": "已核验2022年数据与答案D（下降约2.2个百分点）无误，并将解析中 [图] 占位符还原为完整两期比重算式",
    },
    412397: {
        "question": (
            "（2019年国考行测真题（省级） 第80题）下图为同样大小的正方体堆叠而成的多面体正视图和后视图。"
            "该多面体可拆分为①、②、③和④共 4 个多面体，问下列哪一项能填入问号处？"
        ),
        "note": "已补全题干末尾截断句并核验立体拼合答案D（6个小立方体）无误",
    },
    412408: {
        "question": (
            "（2020年国考行测真题（省级） 第81题）左图给定的是由相同正方体堆叠而成多面体的正视图和后视图。"
            "该多面体可以由①、②和③三个多面体组合而成，以下哪一项能填入问号处？"
        ),
        "note": "已补全题干末尾截断句并核验立体拼合答案D无误",
    },
}

VERIFIED_OK_REPORTS: dict[int, tuple[str, str]] = {
    6590098: (
        "dismissed",
        "已核验：依据《人民警察法》第19条，人民警察非工作时间遇危急情形仍负法定救助制止义务，答案C与解析无误",
    ),
    166720: (
        "dismissed",
        "已核验：2024年69家、2023年46家，增长率=23/46=50%，题干数据与答案B无误",
    ),
    444807: (
        "fixed",
        "已核验题干图形 /qimg/tuxing_sd2020_48.png 完整有效，并已修复错题本复习模式不显示题图的缺陷",
    ),
    442885: (
        "fixed",
        "已核验题干图形 /qimg/tuxing_gk2016_83.png 完整有效，答案A与解析无误，并已修复错题本复习图片展示",
    ),
    6598229: (
        "dismissed",
        "已核验：题干6图均为三种元素，元素个数呈(2,2,2)/(3,2,1)交替规律，答案C与解析无误",
    ),
    6570760: (
        "dismissed",
        "已核验：题干各图交点数依次为1、2、3、4、5，应选交点数为6的C项，解析与答案C无误",
    ),
}


# ---------------------------------------------------------------------------
# 6. 主流程：审计 + 备份 + 落库 + 纠错闭环
# ---------------------------------------------------------------------------

def _ensure_backup_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        f"""CREATE TABLE IF NOT EXISTS {BACKUP_TABLE} (
            qid INTEGER PRIMARY KEY,
            reason TEXT,
            backed_up_at REAL,
            old_module TEXT,
            old_submodule TEXT,
            old_tag3 TEXT,
            old_disabled INTEGER,
            old_question TEXT,
            old_explanation TEXT
        )"""
    )


def _backup_row(conn: sqlite3.Connection, row: sqlite3.Row, reason: str, now_ts: float) -> None:
    conn.execute(
        f"""INSERT OR IGNORE INTO {BACKUP_TABLE}
            (qid, reason, backed_up_at, old_module, old_submodule, old_tag3, old_disabled, old_question, old_explanation)
            VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            row["id"],
            reason,
            now_ts,
            row["module"],
            row["submodule"],
            row["tag3"],
            row["disabled"],
            row["question"],
            row["explanation"],
        ),
    )


def run_cleanup(
    db_path: str,
    *,
    apply: bool = False,
    resolve_reports: bool = False,
    samples: int = 0,
    seed: int = 42,
) -> dict[str, Any]:
    """执行全库审计；仅当 apply=True 时修改数据库并写回备份表。"""
    uri = f"file:{db_path}?mode=ro" if not apply else None
    conn = sqlite3.connect(uri, uri=True, timeout=30.0) if uri else sqlite3.connect(db_path, timeout=30.0)
    conn.execute("PRAGMA busy_timeout=30000")
    conn.row_factory = sqlite3.Row

    # 计划变更集合：qid -> dict(action=..., reason=..., updates=..., report_status=..., report_note=...)
    plan: dict[int, dict[str, Any]] = {}
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)

    rows = conn.execute(
        """SELECT id, module, submodule, question, options, answer, explanation,
                  image, disabled, import_batch, tag3
           FROM questions
           WHERE disabled = 0"""
    ).fetchall()
    row_by_id = {int(r["id"]): r for r in rows}
    # 收集全表已有题干（含 disabled=1），防止剥离无关前缀或手工修复时触发 questions.question 唯一约束冲突
    all_existing_questions: dict[str, int] = {
        r["question"]: int(r["id"])
        for r in conn.execute("SELECT id, question FROM questions WHERE question IS NOT NULL")
    }
    planned_new_questions: set[str] = set()

    # Step A: 人工核验清单优先（避免通用规则误覆盖定向修复）
    for qid, note in MANUAL_DISABLES.items():
        r = row_by_id.get(qid)
        if not r:
            continue
        plan[qid] = {
            "bucket": "disabled_manual",
            "updates": {"disabled": 1},
            "report_status": "fixed",
            "report_note": note,
        }
        buckets["disabled_manual"].append({"id": qid, "module": r["module"], "q": (r["question"] or "")[:80]})

    for qid, spec in MANUAL_FIXES.items():
        r = row_by_id.get(qid)
        if not r:
            continue
        updates = {k: v for k, v in spec.items() if k != "note"}
        new_q = updates.get("question")
        if new_q is not None:
            dup_owner = all_existing_questions.get(new_q)
            if (dup_owner is not None and dup_owner != qid) or (new_q in planned_new_questions):
                plan[qid] = {
                    "bucket": "disabled_manual",
                    "updates": {"disabled": 1},
                    "report_status": "fixed",
                    "report_note": f"修复后与库内已有完整题目 #{dup_owner} 完全重复，已下架重复受损副本",
                }
                buckets["disabled_manual"].append({"id": qid, "module": r["module"], "dup_of": dup_owner, "q": (r["question"] or "")[:80]})
                continue
            planned_new_questions.add(new_q)
        plan[qid] = {
            "bucket": "fixed_manual",
            "updates": updates,
            "report_status": "fixed",
            "report_note": spec["note"],
        }
        buckets["fixed_manual"].append({"id": qid, "module": r["module"], "q": (r["question"] or "")[:80]})

    # Step B: 系统性扫描所有 active 题目
    for r in rows:
        qid = int(r["id"])
        if qid in plan:
            continue

        mod = r["module"] or ""
        sub = r["submodule"] or ""
        q_text = r["question"] or ""
        e_text = r["explanation"] or ""
        img = r["image"]

        # B1. 题干关键百分数/增长率缺失（主要在 ziliao / shuliang）
        if mod in ("ziliao", "shuliang") and is_missing_pct_in_stem(q_text):
            plan[qid] = {
                "bucket": "disabled_missing_pct",
                "updates": {"disabled": 1},
                "report_status": "fixed",
                "report_note": "题干/材料在原导入时丢失关键增长率或百分比数据导致无法计算，已下架该题",
            }
            buckets["disabled_missing_pct"].append(
                {"id": qid, "module": mod, "batch": r["import_batch"], "q": q_text[:90]}
            )
            continue

        # B2. 资料分析（及错分进数量的资料题）缺失必需图表或文字材料
        miss_reason = is_ziliao_missing_material(mod, q_text, img, e_text)
        if miss_reason:
            note_map = {
                "ziliao_missing_table_or_chart": "资料分析缺少作答必需的统计图/统计表配图，已下架该题",
                "ziliao_missing_text_material": "资料分析缺少完整文字材料正文无法作答，已下架该题",
                "shuliang_missing_chart": "题目实为缺失统计表/统计图配图的资料分析题，已下架该题",
            }
            plan[qid] = {
                "bucket": "disabled_missing_material",
                "updates": {"disabled": 1},
                "report_status": "fixed",
                "report_note": note_map[miss_reason],
            }
            buckets["disabled_missing_material"].append(
                {"id": qid, "module": mod, "batch": r["import_batch"], "kind": miss_reason, "q": q_text[:90]}
            )
            continue

        # B3. 常识模块错分与错拼检测
        if mod == "changshi":
            act, target_mod, target_sub = classify_changshi_defect(q_text, e_text)
            if act == "disable_mismatch":
                plan[qid] = {
                    "bucket": "disabled_changshi_mismatch",
                    "updates": {"disabled": 1},
                    "report_status": "fixed",
                    "report_note": "题干与解析错拼自两道不同题目且错分在常识模块，已下架该题",
                }
                buckets["disabled_changshi_mismatch"].append(
                    {
                        "id": qid,
                        "sub": sub,
                        "batch": r["import_batch"],
                        "q": q_text[:70],
                        "e": e_text[:90],
                    }
                )
                continue
            if act == "reclassify" and target_mod and target_sub:
                stripped_q = strip_spliced_material_prefix(q_text, e_text, target_mod, target_sub)
                effective_q = stripped_q if stripped_q is not None else q_text

                # 归正前二次安检：如果归正到 ziliao/shuliang 后本身缺材料或缺百分数，直接下架而不是搬运坏题
                if target_mod in ("ziliao", "shuliang") and (
                    is_missing_pct_in_stem(effective_q)
                    or is_ziliao_missing_material(target_mod, effective_q, img, e_text)
                ):
                    plan[qid] = {
                        "bucket": "disabled_changshi_broken_ziliao",
                        "updates": {"disabled": 1},
                        "report_status": "fixed",
                        "report_note": "原错分在常识模块的资料/数量题同时缺失关键材料或数据，已下架该题",
                    }
                    buckets["disabled_changshi_broken_ziliao"].append(
                        {"id": qid, "target": f"{target_mod}/{target_sub}", "q": effective_q[:80]}
                    )
                    continue

                updates: dict[str, Any] = {
                    "module": target_mod,
                    "submodule": target_sub,
                    "tag3": None,
                }
                if stripped_q is not None:
                    dup_owner = all_existing_questions.get(stripped_q)
                    if (dup_owner is not None and dup_owner != qid) or (stripped_q in planned_new_questions):
                        plan[qid] = {
                            "bucket": "disabled_changshi_duplicate_after_strip",
                            "updates": {"disabled": 1},
                            "report_status": "fixed",
                            "report_note": "题干错拼无关前缀，剥离后与库内已有题目重复，已下架重复错拼题",
                        }
                        buckets["disabled_changshi_duplicate_after_strip"].append(
                            {
                                "id": qid,
                                "dup_of": dup_owner,
                                "target": f"{target_mod}/{target_sub}",
                                "q": stripped_q[:80],
                            }
                        )
                        continue
                    planned_new_questions.add(stripped_q)
                    updates["question"] = stripped_q
                fixed_e = restore_logic_arrows_in_explanation(e_text)
                if fixed_e != e_text:
                    updates["explanation"] = fixed_e
                bucket_name = (
                    "reclassified_and_stripped_from_changshi"
                    if stripped_q is not None
                    else "reclassified_from_changshi"
                )
                plan[qid] = {
                    "bucket": bucket_name,
                    "updates": updates,
                    "report_status": "fixed",
                    "report_note": (
                        f"已剥离错拼的无关前缀材料并归正至 {target_mod}/{target_sub}"
                        if stripped_q is not None
                        else f"已将错分在常识模块的题目归正至 {target_mod}/{target_sub}"
                    ),
                }
                buckets[bucket_name].append(
                    {
                        "id": qid,
                        "from": f"changshi/{sub}",
                        "to": f"{target_mod}/{target_sub}",
                        "q": effective_q[:80],
                        "e": e_text[:80],
                    }
                )
                continue

        # B4. 逻辑翻译解析中的 [图] 占位符还原
        if "[图]" in e_text:
            fixed_e = restore_logic_arrows_in_explanation(e_text)
            if fixed_e != e_text:
                plan[qid] = {
                    "bucket": "fixed_logic_arrows",
                    "updates": {"explanation": fixed_e},
                    "report_status": "fixed",
                    "report_note": "已将解析中的逻辑推出箭头占位符 [图] 还原为可读符号（→ / ¬）",
                }
                buckets["fixed_logic_arrows"].append(
                    {"id": qid, "module": mod, "before": e_text[:90], "after": fixed_e[:90]}
                )

    # Step C: 检查 open question_reports 覆盖情况
    open_reports = conn.execute(
        "SELECT id, question_id, reason, detail FROM question_reports WHERE status='open'"
    ).fetchall()
    report_updates: list[tuple[int, str, str]] = []
    unhandled_open_qids: set[int] = set()
    for rep in open_reports:
        rid = int(rep["id"])
        qid = rep["question_id"]
        if qid is None:
            continue
        qid = int(qid)
        if qid in plan:
            report_updates.append((rid, plan[qid]["report_status"], plan[qid]["report_note"]))
        elif qid in VERIFIED_OK_REPORTS:
            st, nt = VERIFIED_OK_REPORTS[qid]
            report_updates.append((rid, st, nt))
        else:
            # 若题目早已被下架，也同步关闭遗留 open 纠错
            qrow = conn.execute("SELECT disabled FROM questions WHERE id=?", (qid,)).fetchone()
            if qrow and int(qrow["disabled"] or 0) == 1:
                report_updates.append((rid, "fixed", "题目已下架，同步关闭纠错单"))
            else:
                unhandled_open_qids.add(qid)

    # Step D: 应用落库
    if apply:
        now_ts = time.time()
        with conn:
            _ensure_backup_table(conn)
            for qid, item in plan.items():
                r = row_by_id[qid]
                _backup_row(conn, r, item["bucket"], now_ts)
                cols = list(item["updates"].keys())
                vals = [item["updates"][c] for c in cols]
                set_sql = ", ".join(f"{c}=?" for c in cols)
                conn.execute(f"UPDATE questions SET {set_sql} WHERE id=?", (*vals, qid))

            if resolve_reports and report_updates:
                for rid, st, nt in report_updates:
                    conn.execute(
                        "UPDATE question_reports SET status=?, note=?, handled_at=? WHERE id=? AND status='open'",
                        (st, nt, now_ts, rid),
                    )

    conn.close()

    rng = random.Random(seed)
    sample_out: dict[str, list[dict[str, Any]]] = {}
    if samples > 0:
        for bname, items in buckets.items():
            if len(items) <= samples:
                sample_out[bname] = items
            else:
                sample_out[bname] = rng.sample(items, samples)

    summary = {
        "apply": apply,
        "resolve_reports": resolve_reports,
        "total_active_scanned": len(rows),
        "total_planned_mutations": len(plan),
        "disabled_missing_pct": len(buckets["disabled_missing_pct"]),
        "disabled_missing_material": len(buckets["disabled_missing_material"]),
        "disabled_changshi_mismatch": len(buckets["disabled_changshi_mismatch"]),
        "disabled_changshi_broken_ziliao": len(buckets["disabled_changshi_broken_ziliao"]),
        "disabled_changshi_duplicate_after_strip": len(buckets["disabled_changshi_duplicate_after_strip"]),
        "disabled_manual": len(buckets["disabled_manual"]),
        "reclassified_from_changshi": len(buckets["reclassified_from_changshi"]),
        "reclassified_and_stripped_from_changshi": len(buckets["reclassified_and_stripped_from_changshi"]),
        "fixed_manual": len(buckets["fixed_manual"]),
        "fixed_logic_arrows": len(buckets["fixed_logic_arrows"]),
        "open_reports_total": len(open_reports),
        "open_reports_resolved": len(report_updates),
        "unhandled_open_qids": sorted(unhandled_open_qids),
    }
    if samples > 0:
        summary["samples"] = sample_out
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="题库脏数据审计与安全清洗脚本")
    parser.add_argument("--db", required=True, help="SQLite 数据库路径")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="仅审计不落库（默认）")
    mode.add_argument("--apply", action="store_true", help="写入备份表并落库")
    parser.add_argument("--resolve-reports", action="store_true", help="同步闭环对应的 open question_reports")
    parser.add_argument("--samples", type=int, default=0, help="每个变更桶随机抽样数量")
    args = parser.parse_args()

    result = run_cleanup(
        args.db,
        apply=bool(args.apply),
        resolve_reports=bool(args.resolve_reports),
        samples=args.samples,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
