"""标准答案冲突检测（R17）、孤立母材料缺失（R31）、类比解析脱节（R32）与 xt 跨篇错拼检测。"""

from __future__ import annotations

import re
from typing import Any

from .splice_rules import (
    _EXPL_STRIP_FOOTER_RE,
    _EXPL_STRIP_HEADER_RE,
    _NUM_TOKEN_RE,
    _PROBLEM_SPLIT_RE,
    _extract_bigrams,
)
from .text_rules import _parse_options_dict

_STRICT_FINAL_ANS_RE = re.compile(
    r"(?:故(?:本题)?正确答案为|因此[，,]?\s*(?:本题)?选择|故(?:本题)?选|所以(?:本题)?选择|因此[，,]?\s*本题答案为|本题(?:正确)?答案为)\s*[：:]?\s*[（(]?\s*([A-Da-d])\s*[）)]?(?:\s*(?:项|选项))?(?![A-Za-z])"
)
_STRICT_MULTI_FINAL_ANS_RE = re.compile(
    r"(?:故(?:本题)?正确答案为|本题(?:正确)?答案为|因此[，,]?\s*(?:本题)?(?:正确)?答案为)\s*[：:]?\s*([A-D]{2,4})(?![A-Za-z])"
)
_STRICT_OPT_DANGXUAN_RE = re.compile(
    r"(?:^|[。；！？\n])\s*([A-D])\s*项"
    r"(?!\s*[和及、])"
    r"(?:(?![A-D]\s*项)[^。！？\n]){0,220}?[，,；]当选(?=[。；！？\n\s【]|$)"
)
_DISPUTED_EXPL_RE = re.compile(
    r"(?:解析二|思路二|方法二|解法二|争议题|粉笔倾向|粉笔建议|两种规律|二种解法|存在歧义|在[^\n，。]{1,8}卷中此题|按此思路答案|本题不严谨|若理解为)"
)


def strict_answer_conflict(row: dict) -> str | None:
    """高置信度标准答案冲突检测（专用于自动隔离，零误杀选非题与争议题）。

    仅检查原始 explanation（不看 hs_explanation 中的反例/提醒句），
    支持三类高置信冲突：
    1) 单选答案却在解析终局明确给出多选答案（如 ans=A 但解析写 `故正确答案为 ABD`）；
    2) 解析终局结论句（`故正确答案为 X` / `因此，选择 X 选项` 等）与标准答案不一致；
    3) 无终局结论句时，唯一明确以 `X项...，当选` 收束的选项与标准答案不一致且标准答案未被认可。
    """
    ans = (row.get("answer") or "").strip().upper()
    if len(ans) != 1 or ans not in "ABCD":
        return None
    expl = (row.get("explanation") or "").strip()
    if not expl or _DISPUTED_EXPL_RE.search(expl):
        return None

    m_multi = _STRICT_MULTI_FINAL_ANS_RE.search(expl)
    if m_multi:
        return m_multi.group(1).upper()

    matches = [m.group(1).upper() for m in _STRICT_FINAL_ANS_RE.finditer(expl)]
    if matches:
        if ans in matches:
            return None
        return matches[-1]

    dx = {m.group(1).upper() for m in _STRICT_OPT_DANGXUAN_RE.finditer(expl)}
    if len(dx) == 1:
        pick = next(iter(dx))
        if pick != ans:
            if re.search(rf"(?:正确答案为|答案为|故选|应选|选择)\s*[（(]?\s*{ans}(?![A-Za-z])", expl):
                return None
            if re.search(rf"(?:^|[。；！？\n])\s*{ans}\s*项(?:(?![A-D]\s*项)[^。！？\n]){{0,240}}?当选", expl):
                return None
            return pick
    return None


_YANYU_ORPHAN_REF_RE = re.compile(
    r"(?:上文|文中|第\s*[1-9一二三四五]\s*段|这篇文章|本篇文章|短文|以上文字|原文中独立的一段"
    r"|作者(?:特别|主要)?强调|作者(?:主要)?认为|作者的(?:态度|观点|意图)是)"
)
_PANDUAN_SELF_CONTAINED_RE = re.compile(
    r"(?:（\s*1\s*）|\(\s*1\s*\)|①|已知|说的是真话|说的是假话|只有一[个人]|只有两[个人]?|只有一个|由此可以推出|据此可以推出)"
)
_PANDUAN_EXPL_MULTI_COND_RE = re.compile(
    r"(?:第一步[：:，,]\s*(?:分析|整理)题干条件)"
    r"|(?:第一步[：:，,][\s\S]{0,60}(?:条件\s*[（(][1-4][）)]|（1）[^。]{2,60}（2）|\(1\)[^。]{2,60}\(2\)))"
)


def is_missing_parent_material(
    module: str | None,
    submodule: str | None,
    question: str | None,
    explanation: str | None,
) -> str | None:
    """R31：检测言语篇章阅读与判断推理一拖五缺失公共母材料的孤立子题。"""
    mod = (module or "").strip()
    sub = (submodule or "").strip()
    q = (question or "").strip()
    e = (explanation or "").strip()
    if not q:
        return None

    if mod == "yanyu" and len(q) < 75 and _YANYU_ORPHAN_REF_RE.search(q):
        return "yanyu_orphan_passage"

    if mod == "panduan" and sub in ("逻辑判断", "分析推理", "") and len(q) < 100:
        q_body = q[:-1] if q.endswith(("：", ":")) else q
        q_trim = q.rstrip("。？！?：: ")
        if "。" in q_trim:
            return None
        if q.count("，") + q.count(",") >= 4 and not any(k in q for k in ("如果", "上述", "以上")):
            return None
        if (
            not _PANDUAN_SELF_CONTAINED_RE.search(q)
            and "：" not in q_body
            and ":" not in q_body
            and _PANDUAN_EXPL_MULTI_COND_RE.search(e)
        ):
            return "panduan_orphan_material"

    return None


_LEIBI_DISTRACTOR_TRIPLE_RE = re.compile(
    r"[。；，,\s]([\u4e00-\u9fff]{1,8})、([\u4e00-\u9fff]{1,8})、([\u4e00-\u9fff]{1,8})均"
)
_LEIBI_META_TERMS = frozenset({
    "主谓", "动宾", "偏正", "并列", "种属", "组成", "交叉", "全同", "对应",
    "近义", "反义", "因果", "条件", "时间", "空间", "材料", "功能", "属性",
    "必然", "或然", "形容词", "名词", "动词", "成语", "主语", "谓语", "宾语",
    "贬义", "褒义", "中性", "具体", "抽象", "实体", "概念",
})


def _term_hits_text(term: str, text: str) -> bool:
    if not term or not text:
        return False
    if term in text:
        return True
    if len(term) >= 2:
        for i in range(len(term) - 1):
            if term[i : i + 2] in text:
                return True
    return False


def is_synthetic_leibi_expl_mismatch(
    module: str | None,
    submodule: str | None,
    question: str | None,
    options: Any,
    explanation: str | None,
) -> bool:
    """R32：检测合成类比推理题改写选项后未同步更新解析（解析点名的三项干扰词在题干与选项中均不存在）。"""
    if (module or "").strip() != "panduan":
        return False
    sub = (submodule or "").strip()
    q = (question or "").strip()
    if sub != "类比推理" and "与题干逻辑关系最为相似" not in q:
        return False
    if "与题干逻辑关系最为相似" not in q:
        return False
    e = (explanation or "").strip()
    if not e:
        return False
    m = _LEIBI_DISTRACTOR_TRIPLE_RE.search(e)
    if not m:
        return False
    terms = [m.group(1), m.group(2), m.group(3)]
    if any(t in _LEIBI_META_TERMS for t in terms):
        return False
    opts = _parse_options_dict(options)
    if len(opts) < 3:
        return False
    haystack = q + " " + " ".join(opts.values())
    return not any(_term_hits_text(t, haystack) for t in terms)


def is_xt_passage_mismatch(
    module: str | None,
    submodule: str | None,
    question: str | None,
    options: Any,
    explanation: str | None,
    *,
    material_hash: str | None = None,
    image: str | None = None,
) -> bool:
    """检测 xt-20261117 等带 material_hash/(材料 N) 前缀但文章与问题/选项/解析完全无关的跨篇错拼。"""
    if image:
        return False
    mod = (module or "").strip()
    sub = (submodule or "").strip()
    if mod == "ziliao" or sub in ("图形推理", "数字推理"):
        return False
    q = (question or "").strip()
    if not q or len(q) < 85:
        return False
    has_mat = bool(material_hash and str(material_hash).strip() not in ("", "-"))
    if not has_mat and not re.match(r"^[（(]材料\s*\d+[）)]", q):
        return False
    e_body = _EXPL_STRIP_HEADER_RE.sub("", (explanation or "").strip())
    e_body = _EXPL_STRIP_FOOTER_RE.sub("", e_body)
    opts = _parse_options_dict(options)
    opt_text = " ".join(opts.values())
    ref_text = f"{opt_text}\n{e_body}".strip()
    if len(ref_text) < 25:
        return False

    split_m = list(_PROBLEM_SPLIT_RE.finditer(q))
    if split_m:
        passage = q[: split_m[-1].start()].strip()
        tail_q = q[split_m[-1].end() :].strip()
    elif "\n" in q:
        idx = q.rfind("\n")
        passage = q[:idx].strip()
        tail_q = q[idx + 1 :].strip()
    else:
        return False
    if len(passage) < 55 or len(tail_q) < 6:
        return False

    p_grams = _extract_bigrams(passage)
    t_grams = _extract_bigrams(tail_q)
    ref_grams = _extract_bigrams(ref_text)
    if len(p_grams) < 12 or len(ref_grams) < 10:
        return False

    p_nums = set(_NUM_TOKEN_RE.findall(passage))
    r_nums = set(_NUM_TOKEN_RE.findall(ref_text))
    if (p_nums & r_nums) - {"1", "2", "3", "4", "5", "6", "7", "8", "9", "10"}:
        return False

    p_ref_ov = len((p_grams - t_grams) & ref_grams)
    p_tail_ov = len(p_grams & t_grams)
    if p_tail_ov == 0 and (p_ref_ov == 0 or (len(p_grams) >= 35 and p_ref_ov <= 1 and p_ref_ov / len(p_grams) <= 0.025)):
        return True
    return False
