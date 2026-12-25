"""全五模块对称分类纠偏、无关材料前缀剥离与错拼检测规则（R16/R20/R21/R29）。"""

from __future__ import annotations

import re
from typing import Any

from .media import _CHANGSHI_EXPL_RE, _TUXING_PROMPT_RE
from .text_rules import _parse_options_dict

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
    "两溶液混合": ("shuliang", "浓度问题"),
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
_PROBLEM_SPLIT_RE = re.compile(r"(?:\n|\s{1,})问题[：:]\s*")
_XT_GLUED_MAT_RE = re.compile(r"^\(材料\s*\d+\)([\s\S]+?)\n([^\n]{12,})$")
_SZT_GLUED_LEAD_RE = re.compile(r"^(?:材料[①一1]|资料[①一1])")
_BACKREF_TO_MATERIAL_RE = re.compile(
    r"(?:上述材料|根据材料|材料中|根据上文|上文|该文|这段文字|上述文字|文中|文章|短文|第[一二三四五1-5]段)"
)
_EXPL_USES_MATERIAL_RE = re.compile(
    r"(?:定位(?:文字|表格|图形)?(?:材料|资料|图\s*\d|表\s*\d)|根据(?:文字|表格|图形)?(?:材料|资料)|由(?:材料|资料|表格)可知)"
)
_SPLICE_SKIP_SUBS = frozenset({"图形推理", "数字推理", "语句表达", "语句排序", "逻辑填空", "标题填入", "定义判断"})
_ACTOR_SINGLE_CHARS = tuple("甲乙丙丁戊己庚辛")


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
    options: Any = None,
    *,
    image: str | None = None,
) -> str | None:
    """剥离两类无关阅读材料粘连前缀：
    1) `szt` 错拼结构：`无关阅读文章\\n问题：完整真题`（或 `材料①... 问题：完整真题`）
    2) `xt-20261117` 解析器未清空 material 导致的 `(材料 N)<无关文章>\\n<独立真题>`。
    """
    if target_mod == "ziliao" or not question or not explanation:
        return None
    if _EXPL_USES_MATERIAL_RE.search(explanation):
        return None
    q = str(question).strip()

    candidates: list[tuple[str, str, bool]] = []
    matches = list(_PROBLEM_SPLIT_RE.finditer(q))
    if matches:
        m = matches[-1]
        pref = q[: m.start()].strip()
        tail = q[m.end() :].strip()
        sep_text = m.group(0)
        if "\n" in sep_text or len(sep_text) >= 5 or _SZT_GLUED_LEAD_RE.match(pref):
            candidates.append((pref, tail, False))

    if re.match(r"^[（(]材料\s*\d+[）)]", q) and "\n" in q:
        lines = q.split("\n")
        seen_tails: set[str] = set()
        for k in range(len(lines) - 1, 0, -1):
            pref = "\n".join(lines[:k]).strip()
            tail = "\n".join(lines[k:]).strip()
            if pref and tail and tail not in seen_tails:
                seen_tails.add(tail)
                candidates.append((pref, tail, True))

    if not candidates:
        return None

    e_body = _EXPL_STRIP_HEADER_RE.sub("", (explanation or "").strip())
    e_body = _EXPL_STRIP_FOOTER_RE.sub("", e_body)
    e_grams = _extract_bigrams(e_body)
    e_nums = set(_NUM_TOKEN_RE.findall(e_body))

    for prefix, actual_q, is_xt_mat in candidates:
        min_pref_len = 20 if is_xt_mat else 40
        min_q_len = 4 if (is_xt_mat and target_sub == "类比推理" and ("：" in actual_q or ":" in actual_q)) else 12
        if len(prefix) < min_pref_len or len(actual_q) < min_q_len:
            continue
        if _BACKREF_TO_MATERIAL_RE.search(actual_q):
            continue
        if is_xt_mat and re.match(r"^[②③④⑤⑥⑦⑧⑨⑩（(][2-9一二三四五]|[②③④⑤⑥⑦⑧⑨⑩]", actual_q):
            continue

        p_grams = _extract_bigrams(prefix)
        a_grams = _extract_bigrams(actual_q)
        opt_grams = (
            _extract_bigrams(" ".join(_parse_options_dict(options).values())) if options else set()
        )
        ref_grams = e_grams | opt_grams
        actual_overlap = (a_grams | opt_grams) & e_grams
        prefix_only_overlap = (p_grams - a_grams - opt_grams) & ref_grams
        prefix_stem_overlap = p_grams & a_grams
        p_nums = set(_NUM_TOKEN_RE.findall(prefix)) - set(_NUM_TOKEN_RE.findall(actual_q))
        prefix_num_overlap = (p_nums & e_nums) - {"1", "2", "3", "4", "5", "6", "7", "8", "9", "10"}

        if (
            is_xt_mat
            and target_mod == "panduan"
            and target_sub == "图形推理"
            and image
            and _TUXING_PROMPT_RE.search(actual_q)
            and "\n" not in actual_q
            and len(prefix_only_overlap) == 0
            and len(prefix_stem_overlap) == 0
            and len(prefix_num_overlap) == 0
        ):
            return actual_q

        if not _stem_expl_coherent(actual_q, explanation, target_mod, target_sub, options=options):
            continue

        if is_xt_mat:
            if len(prefix_stem_overlap) > 0:
                continue
            if len(p_grams & ref_grams) > 0 or len(prefix_num_overlap) > 0:
                continue
            if target_mod in ("yanyu", "changshi") and len(a_grams & e_grams) < 3:
                continue
            return actual_q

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


def is_same_module_splice_mismatch(
    module: str | None,
    submodule: str | None,
    question: str | None,
    options: Any,
    explanation: str | None,
    image: str | None = None,
) -> bool:
    """R29：跨/同模块题干与解析完全错拼（高置信零误杀版本）。"""
    if image:
        return False
    mod = (module or "").strip()
    sub = (submodule or "").strip()
    if sub in _SPLICE_SKIP_SUBS:
        return False
    q = (question or "").strip()
    e_body = _EXPL_STRIP_HEADER_RE.sub("", (explanation or "").strip())
    e_body = _EXPL_STRIP_FOOTER_RE.sub("", e_body)
    if len(q) < 40 or len(e_body) < 40:
        return False
    opts = _parse_options_dict(options)
    opt_text = " ".join(opts.values())
    qt = _extract_bigrams(q)
    ot = _extract_bigrams(opt_text)
    et = _extract_bigrams(e_body)
    if len(qt) < 10 or len(et) < 12:
        return False
    ov_qe = len(qt & et)
    ov_qo = len(qt & ot)
    ov_oe = len(ot & et)

    q_nums = set(_NUM_TOKEN_RE.findall(q))
    e_nums = set(_NUM_TOKEN_RE.findall(e_body))
    meaningful_nums = (q_nums & e_nums) - {"1", "2", "3", "4", "5", "6", "7", "8", "9", "10"}
    shared_actors = sum(1 for ch in _ACTOR_SINGLE_CHARS if ch in q and ch in e_body)

    if (
        ov_qe == 0
        and ov_oe == 0
        and len(ot) >= 4
        and len(e_body) >= 65
        and "[图]" not in e_body
        and not meaningful_nums
        and shared_actors < 2
        and (ov_qo <= 1 or "设总工程量" in e_body or "第一步：判断题干词语间逻辑关系" in e_body)
    ):
        return True

    is_mat_lead = q.startswith(("(材料", "（材料", "材料"))
    min_len = 60 if is_mat_lead else (140 if mod == "changshi" else 110)
    if len(q) >= min_len and ov_qe <= (1 if len(q) >= 150 or is_mat_lead else 0) and ov_qo <= 1 and ov_oe >= 4 and not meaningful_nums:
        return True
    return False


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
    if re.search(r"第一步：判断题干词语间的?逻辑关系", e):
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
    *,
    submodule: str | None = None,
    image: str | None = None,
) -> tuple[str, str | None, str | None]:
    """全五模块对称分类校验（含判断推理无图误入图形推理的子类归正）。"""
    cur_mod = (module or "").strip()
    cur_sub = (submodule or "").strip()
    q = (question or "").strip()
    e = (explanation or "").strip()
    if not q or not e:
        return ("keep", None, None)

    target = _detect_target_from_explanation(e)
    if target is None or target[0] == cur_mod:
        if (
            target is not None
            and cur_mod == "panduan"
            and cur_sub == "图形推理"
            and not (image and str(image).strip())
            and target[1] != "图形推理"
        ):
            if _stem_expl_coherent(q, e, target[0], target[1], options=options):
                return ("reclassify", target[0], target[1])
            return ("disable_mismatch", None, None)
        if re.match(r"^(?:材料①|材料根据下图|材料因)", q) and len(q) >= 80:
            if not _stem_expl_coherent(q, e, cur_mod or "changshi", "", options=options):
                return ("disable_mismatch", None, None)
        return ("keep", None, None)

    target_mod, target_sub = target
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
