"""文本结构清洗、百分数/公式缺失检测、水印/旧法/去重键与填空/箭头规范化规则。"""

from __future__ import annotations

import hashlib
import html
import json
import re
from typing import Any

VALID_MODULES = frozenset({"ziliao", "shuliang", "yanyu", "panduan", "changshi"})

# ---------------------------------------------------------------------------
# 1. R14：题干与选项关键百分数 / 增长率数值丢失检测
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

_MISSING_PCT_OPTION_RE = re.compile(
    r"(?:的|了|约|超过|低于|高于|大于|小于|达|占|增长|下降|上升|提高|降低)\s*"
    r"(?:以上|以下|以内|不到|左右|个百分点)(?:$|[，。；、）)])"
)

# ---------------------------------------------------------------------------
# 2. 选项解析与结构基础检查
# ---------------------------------------------------------------------------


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


def is_missing_pct_in_stem(question: str | None) -> bool:
    """检测题干/材料中是否存在导入丢失百分数或关键数值的痕迹。"""
    if not question:
        return False
    text = str(question)
    for pat in _MISSING_PCT_PATTERNS:
        if pat.search(text):
            return True
    return False


def is_missing_pct_in_options(module: str | None, options: Any) -> bool:
    """检测资料分析/数量关系选项中丢失百分数或关键数值的痕迹（如“占总磷的以下”“增长了不到”）。"""
    if (module or "").strip() not in ("ziliao", "shuliang"):
        return False
    opts = _parse_options_dict(options)
    if not opts:
        return False
    return any(bool(_MISSING_PCT_OPTION_RE.search(v)) for v in opts.values())


# ---------------------------------------------------------------------------
# 3. R27 / R30：HTML 实体、上题尾句泄漏、题干内嵌选项、去重键与选项哈希
# ---------------------------------------------------------------------------

_HTML_ENTITY_RE = re.compile(r"&(?:lt|gt|amp|quot|nbsp|#\d+|#x[0-9a-fA-F]+);")
_PREV_ANS_LEAK_HEAD_RE = re.compile(
    r"^[^\n]{0,160}?(?:因此[，,]?\s*(?:本题)?(?:正确)?答案为\s*[A-D](?:\s*选项)?|故(?:本题)?选\s*[A-D](?:\s*选项)?|所以(?:本题)?(?:正确)?答案为\s*[A-D](?:\s*选项)?|本题(?:正确)?答案为\s*[A-D](?:\s*选项)?)\s*[。\.，,、；;：:\s]+"
)
_EXPLANATION_HEAD_RE = re.compile(r"^(?:【?(?:解法|方法|解析|思路)[一二三四五1-5]】?[：:\s]*|拓展[：:\s])")
_EMBEDDED_OPTS_TAIL_RE = re.compile(
    r"\s+A[.、．]\s*(.+?)\s+B[.、．]\s*(.+?)\s+C[.、．]\s*(.+?)\s+D[.、．]\s*(.+?)\s*$"
)
_DEDUPE_LEAD_NOISE_RE = re.compile(
    r"^(?:"
    r"材料\s*(?:根据|阅读)以下(?:材料|资料)[，,]\s*回答(?:下列)?\s*(?:\d+\s*[-~～—－到至]\s*\d+|\d+)\s*题[。．.\s]*"
    r"|(?:根据|阅读)以下(?:材料|资料)[，,]\s*回答(?:下列)?\s*(?:\d+\s*[-~～—－到至]\s*\d+|\d+)\s*题[。．.\s]*"
    r"|回答\s*\d+\s*[-~～—－到至]\s*\d+\s*题[。．.\s]*"
    r"|[（(]\s*(?:19|20)\d{2}[^）)]{0,35}[）)]\s*"
    r"|[（(]\s*(?:单选|单选题|多选|多选题|不定项|真题|例\d*|第?\d+题)\s*[）)]\s*"
    r"|【\s*(?:(?:19|20)\d{2}[^】]{0,28}|资料|材料\s*\d*|单选|单选题|多选|多选题|真题)\s*】\s*"
    r"|\(材料\s*\d+\)\s*|（材料\s*\d+）\s*|材料\s*[①②③④⑤⑥⑦⑧⑨⑩1-9]?\s*"
    r"|\d{1,4}\s*[.、．\)）]\s*"
    r")+"
)
_DEDUPE_IMG_NOTE_RE = re.compile(r"\[图\d*\]|\[图片\d*\]|[（(]图\d*[）)]|[（(]题干与选项见图[）)]")
_OPT_LEAD_PREFIX_RE = re.compile(r"^[A-Ha-h]\s*[.、．\)）:：]\s*")
_DEDUPE_NON_WORD_RE = re.compile(r"[^\u4e00-\u9fffA-Za-z0-9]+")
_TRIVIAL_OPT_RE = re.compile(r"^(?:见?图?[A-D]|[A-D]|[①②③④⑤⑥，,、]+)$")
_FIGURE_STEM_RE = re.compile(
    r"(?:下图|如图|左图|右图|见图|上面图形|六个图形|立体图形|图形|左边|右边|左侧|右侧|折叠而成|展开图|俯视图|左视图|主视图|正视图)"
)


def unescape_html_entities(text: str | None) -> str:
    if not text or "&" not in text:
        return text or ""
    if not _HTML_ENTITY_RE.search(text):
        return text
    return html.unescape(text).replace("\xa0", " ")


def strip_prev_answer_leak(question: str | None) -> str:
    """剥离上一题解析尾句泄漏到本题开头的残留（支持连续多解法尾句）。"""
    orig = question or ""
    q = orig.strip()
    if not q:
        return orig
    cur = q
    stripped_any = False
    for _ in range(3):
        m = _PREV_ANS_LEAK_HEAD_RE.match(cur)
        if not m:
            break
        nxt = cur[m.end() :].strip()
        if not nxt:
            break
        cur = nxt
        stripped_any = True
    if not stripped_any:
        return orig
    # 防误伤正常题干（如“正确答案为D项的题目有多少道”），且剥离后不得仍是残缺解析块（解法二/方法二）
    if len(cur) < 10 or cur[0] in "的是有中为":
        return orig
    if _EXPLANATION_HEAD_RE.match(cur) or _PREV_ANS_LEAK_HEAD_RE.search(cur[:200]):
        return orig
    if "答 案 ：" in cur or "【 解 析 】" in cur:
        return orig
    return cur


def strip_embedded_options_in_stem(question: str | None, options: Any) -> str:
    """当题干末尾把与 options 完全重复的 `A、... B、... C、... D、...` 拼进题干时安全剥离。"""
    orig = question or ""
    q = orig.strip()
    if not q:
        return orig
    opts = _parse_options_dict(options)
    if not all(k in opts for k in ("A", "B", "C", "D")):
        return orig
    m = _EMBEDDED_OPTS_TAIL_RE.search(q)
    if not m:
        return orig
    head = q[: m.start()].strip()
    if len(head) < 4:
        return orig
    matched = 0
    for idx, k in enumerate(("A", "B", "C", "D"), start=1):
        a = _DEDUPE_NON_WORD_RE.sub("", m.group(idx))
        b = _DEDUPE_NON_WORD_RE.sub("", opts[k])
        if a and b and (a == b or a in b or b in a):
            matched += 1
    return head if matched >= 3 else orig


def _clean_opt_val(val: Any) -> str:
    s = _OPT_LEAD_PREFIX_RE.sub("", str(val or "").strip())
    return _DEDUPE_NON_WORD_RE.sub("", s).lower()


def normalized_dedupe_key(
    question: str | None,
    options: Any = None,
    *,
    image: str | None = None,
    option_imgs: Any = None,
    submodule: str | None = None,
    image_hash: str | None = None,
) -> str:
    """R30：全库统一的近似重复题规范化指纹（始终纳入选项指纹，绝不误并不同配图/不同选项题目）。

    - 长题干（>=15 字）：归一化题干 + 排序选项值指纹；
    - 短题干（3–14 字，如类比推理/短常识）：无图且具 >=4 个非平凡选项（拼接 >=8 字）时同样产出指纹；
    - 含图题：优先用 `image_hash`（内容 MD5），否则用图片路径签名，避免跨图误并或同图异名漏并。
    """
    q = _DEDUPE_IMG_NOTE_RE.sub("", (question or "").strip())
    q = _DEDUPE_LEAD_NOISE_RE.sub("", q)
    q_norm = _DEDUPE_NON_WORD_RE.sub("", q).lower()
    if len(q_norm) < 3:
        return ""

    opts = _parse_options_dict(options)
    opt_vals = [str(v).strip() for v in opts.values() if str(v).strip()]
    norm_opt_vals = sorted(_clean_opt_val(v) for v in opt_vals if _clean_opt_val(v))
    opt_sig = "|".join(norm_opt_vals)

    has_opt_imgs = bool(option_imgs and str(option_imgs).strip() not in ("", "{}", "[]", "null"))
    has_img = bool((image and str(image).strip()) or has_opt_imgs)
    is_trivial_opts = (
        not opt_vals
        or all(_TRIVIAL_OPT_RE.match(v) or len(v) <= 2 for v in opt_vals)
        or (submodule or "").strip() == "图形推理"
    )

    if len(q_norm) < 15:
        if has_img or is_trivial_opts or len(norm_opt_vals) < 4 or len(opt_sig) < 8:
            return ""
        return f"{q_norm}##{opt_sig}"

    if has_img:
        # 图形推理 / 依赖图示的题目：仅当题干、选项、图片内容（或路径）一致时才视为重复，绝不跨图误并
        if is_trivial_opts or _FIGURE_STEM_RE.search(q):
            img_sig = (
                f"MD5:{image_hash}::{str(option_imgs or '').strip()}"
                if image_hash
                else f"{str(image or '').strip()}::{str(option_imgs or '').strip()}"
            )
            return f"{q_norm}##{opt_sig}##IMG:{img_sig}"

    return f"{q_norm}##{opt_sig}" if opt_sig else q_norm


def option_value_hash(options: Any) -> str:
    """规范化选项值集合指纹（忽略选项字母顺序与前导字母编号，识别调换 A/B/C/D 后的同题）。"""
    opts = _parse_options_dict(options)
    vals = sorted(_clean_opt_val(v) for v in opts.values() if _clean_opt_val(v))
    if len(vals) < 2:
        return ""
    return hashlib.sha1("|".join(vals).encode("utf-8")).hexdigest()[:16]


def normalize_answer_text(answer: Any, options: Any) -> str:
    """返回标准答案对应的归一化选项正文（选项调序无关，用于去重簇真冲突裁定）。"""
    ans_letters = sorted({ch for ch in str(answer or "").strip().upper() if "A" <= ch <= "H"})
    if not ans_letters:
        return ""
    opts = _parse_options_dict(options)
    if not opts:
        return "".join(ans_letters)
    parts = []
    for ch in ans_letters:
        val = opts.get(ch)
        if val is None:
            return ""
        cleaned = _clean_opt_val(val)
        if not cleaned:
            return ""
        parts.append(cleaned)
    return "|".join(sorted(parts))


# ---------------------------------------------------------------------------
# 4. 废止旧法检测、精准竞品水印、题干公式挖空
# ---------------------------------------------------------------------------

# 2021-01-01《民法典》施行后废止的民事单行法；负向回顾排除现行有效的《劳动合同法》
DEPRECATED_CIVIL_LAW_RE = re.compile(
    r"《?(?:(?<!劳动)合同法|物权法|担保法|侵权责任法|婚姻法|继承法|收养法|民法通则|民法总则)》?"
)
_HISTORICAL_LAW_CONTEXT_RE = re.compile(r"(?:废止|原《|已修订|民法典实施前|民法典施行前|历史沿革|已整合进民法典)")

# 精准竞品/引流推广水印（不含普通语义如“扫码关注后强制授权个人信息”）
COMPETITOR_WATERMARK_RE = re.compile(
    r"(?:gwyeasy|gwy288|公众号[：:]\s*樱有尽有|获取[^，。\n]{0,8}更新[，,]?\s*请关注公众号"
    r"|(?:粉笔|华图|中公|腰果|四海|超格)(?:公考|教育|网校|APP|模考|内部|讲义|课程|出品|版权|独家|题库|直播课)"
    r"|扫码(?:关注公众号|领课|看解析|加群|下载APP|听课))",
    re.I,
)

# 精确题干公式挖空（仅数量/资料，排除正常文字题与括号作答空位）
_STEM_FORMULA_HOLE_RE = re.compile(
    r"(?:(?:计算公式|表达式|函数|方程(?:式)?|关系式|通项公式)(?:为|是)[：:]?\s*[，。；、）)])"
    r"|(?:（\s*）\s*[+\-×÷=＝]\s*\d|\d\s*[+\-×÷=＝]\s*（\s*）)"
    r"|(?:\[\s*\]\s*[+\-×÷=＝]|[+\-×÷=＝]\s*\[\s*\])"
)


def detect_deprecated_civil_laws(question: str | None, explanation: str | None = None) -> list[str]:
    """检测《民法典》施行后已废止的旧民事单行法引用（排除《劳动合同法》及已作废止说明的题目）。"""
    blob = f"{question or ''}\n{explanation or ''}"
    if not blob.strip() or _HISTORICAL_LAW_CONTEXT_RE.search(blob):
        return []
    return sorted({m.group(0).strip("《》") for m in DEPRECATED_CIVIL_LAW_RE.finditer(blob)})


def has_competitor_watermark(text: str | None) -> bool:
    return bool(COMPETITOR_WATERMARK_RE.search(text or ""))


def strip_competitor_watermark(text: str | None) -> str:
    if not text or not COMPETITOR_WATERMARK_RE.search(text):
        return text or ""
    cleaned = COMPETITOR_WATERMARK_RE.sub("", text)
    return re.sub(r"[ \t\u3000]{2,}", " ", cleaned).strip()


def is_stem_formula_hole(module: str | None, question: str | None, image: str | None = None) -> bool:
    if image or (module or "").strip() not in ("shuliang", "ziliao"):
        return False
    return bool(_STEM_FORMULA_HOLE_RE.search(question or ""))


# ---------------------------------------------------------------------------
# 5. 言语逻辑填空单空格缺横线自动补全 & 逻辑翻译 [图] 箭头还原
# ---------------------------------------------------------------------------

_FILL_PROMPT_TAIL_RE = re.compile(
    r"(?:依次)?填入[画划]?(?:横线|划线)部分最恰当的一项是[：:]?\s*(?:（\s*）|\(\s*\))?\s*$"
)
_EXISTING_BLANK_RE = re.compile(r"_{2,}|＿{2,}|[（(]\s*[)）]|【\s*】|\[\s*\]")
_SINGLE_FULLWIDTH_UNDER_RE = re.compile(r"(?<!＿)＿(?!＿)")
_MULTI_SPACE_GAP_RE = re.compile(
    r"(?<=[\u4e00-\u9fff，,；;：:、“”\"'‘’])[ \u3000]{2,}(?=[\u4e00-\u9fff，,。；;：:、”\"'’])"
)
# 匹配正文内汉字/中文标点之间的单/多空格，排除句末标点后紧接序号（如 “。 ②”）
_FILL_GAP_RE = re.compile(
    r"(?<=[\u4e00-\u9fff，,；;：:、“”\"'‘’])[ \u3000]+(?=[\u4e00-\u9fff，,。；;：:、”\"'’])"
)
_YEAR_PREFIX_RE = re.compile(r"^(?:[（(][^）)]{1,28}[）)]\s*)+")
_OPT_SPLIT_RE = re.compile(r"[\s、/]+")


def normalize_logic_fill_blanks(
    module: str | None,
    submodule: str | None,
    question: str | None,
    options: Any,
) -> str:
    """将言语逻辑填空导入时丢失横线的空格/全角单下划线安全还原为 `________`。"""
    q = question or ""
    if not q or (module or "").strip() != "yanyu":
        return q
    sub = (submodule or "").strip()
    is_fill = sub == "逻辑填空" or bool(_FILL_PROMPT_TAIL_RE.search(q))
    if not is_fill:
        return q

    m_tail = _FILL_PROMPT_TAIL_RE.search(q)
    body = q[: m_tail.start()] if m_tail else q
    tail = q[m_tail.start() :] if m_tail else ""

    # 1) 全角单下划线 ＿ → ________（如 #234888）
    if _SINGLE_FULLWIDTH_UNDER_RE.search(body) and not _EXISTING_BLANK_RE.search(body):
        return _SINGLE_FULLWIDTH_UNDER_RE.sub("________", body) + tail

    # 仅检查真正的空位标记（不因题头年份括号 `(2016国考)` 放弃修复！）
    if _EXISTING_BLANK_RE.search(body):
        return q

    opts = _parse_options_dict(options)
    if len(opts) < 3:
        return q
    counts = [len([w for w in _OPT_SPLIT_RE.split(v.strip()) if w]) for v in opts.values() if v.strip()]
    if len(counts) < 3:
        return q
    expected = max(set(counts), key=counts.count)
    if counts.count(expected) < 3 or not (1 <= expected <= 5):
        return q

    # 忽略题头年份/出处括号内与紧随其后的空格
    m_yr = _YEAR_PREFIX_RE.match(body)
    scan_start = m_yr.end() if m_yr else 0

    def _collect_gaps(regex: re.Pattern) -> list[re.Match]:
        cands: list[re.Match] = []
        for m in regex.finditer(body, scan_start):
            nxt = body[m.end() : m.end() + 1]
            if nxt in "①②③④⑤⑥⑦⑧⑨⑩":
                continue
            if body[m.end() :].startswith(("依次填入", "填入")):
                continue
            cands.append(m)
        return cands

    # 优先匹配明确的多空格空位（>=2 空格），若精确等于选项词数则优先还原；否则回退单空格精确匹配
    candidates = _collect_gaps(_MULTI_SPACE_GAP_RE)
    if len(candidates) != expected:
        candidates = _collect_gaps(_FILL_GAP_RE)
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
