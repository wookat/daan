"""申论批改 2.0 核心引擎：给定资料精准切片 + 确定性前置体检 + 五题型专属评分 + 手写OCR + 立意提纲速审。

设计原则：
1. 彻底根治盲批：所有批改与提纲速审均基于题干指定的「给定资料原文切片」+ 结构化 Rubric + 参考要点。
2. 确定性优先：无效短文本拦截、精确字数核验、17种公文格式预检、采分点加总核算均由 Python 确定性完成，杜绝模型算术漂移与空字消耗额度。
3. 严格向后兼容：输出完整结构化 `report` JSON，同时渲染高可读 Markdown 文本作为 `result`，老客户端零破坏升级。
"""
from __future__ import annotations

import json
import re
from typing import Any

from app.services import llm

CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
MAT_HDR_RE = re.compile(
    r"(?m)^[ \t]*(?:【?(?:给定资料|资料|材料))\s*([0-9一二三四五六七八九十]+)(?:[（(]\d+[)）])?[^\n]{0,24}"
)

# 对标 knowledge/shenlun-mingshi/gongwen-gezhi.md 17种高频公文格式规则
DOC_FORMAT_CATALOG: tuple[tuple[str, str, bool, bool, bool, bool, float], ...] = (
    # (关键词, style, title, salutation, sign, date, format_weight)
    ("倡议书", "full", True, True, True, True, 3.0),
    ("公开信", "full", True, True, True, True, 3.0),
    ("建议书", "full", True, True, True, True, 3.0),
    ("感谢信", "full", True, True, True, True, 3.0),
    ("慰问信", "full", True, True, True, True, 3.0),
    ("通知", "full", True, True, True, True, 3.0),
    ("通报", "full", True, True, True, True, 3.0),
    ("回信", "full", True, True, True, True, 3.0),
    ("讲话稿", "half", True, True, False, False, 2.0),
    ("发言稿", "half", True, True, False, False, 2.0),
    ("演讲稿", "half", True, True, False, False, 2.0),
    ("推介词", "half", True, True, False, False, 2.0),
    ("主持词", "half", True, True, False, False, 2.0),
    ("致辞", "half", True, True, False, False, 2.0),
    ("工作方案", "article", True, False, True, True, 2.0),
    ("宣传稿", "article", True, False, True, True, 2.0),
    ("调研报告", "article", True, False, False, False, 1.5),
    ("简报", "article", True, False, False, False, 1.5),
    ("短评", "article", True, False, False, False, 1.5),
    ("新闻稿", "article", True, False, False, False, 1.5),
    ("编者按", "article", True, False, False, False, 1.0),
    ("提纲", "article", True, False, False, False, 1.0),
    ("汇报", "article", True, False, False, False, 1.5),
    ("导言", "article", True, False, False, False, 1.0),
    ("解说词", "article", True, False, False, False, 1.0),
    ("推介材料", "article", True, False, False, False, 1.0),
    ("情况反映", "article", True, False, False, False, 1.0),
)

_SALUTATION_RE = re.compile(r"^([^：:\n]{1,32})[：:]")
_NUMBERED_PREFIX_RE = re.compile(
    r"^[（(【\[]?\s*(?:[一二三四五六七八九十百]+|[0-9]+|[A-Za-z]|[①②③④⑤⑥⑦⑧⑨⑩])\s*[、.．)）\]】]"
)
_NON_SALUTATION_PREFIX_RE = re.compile(
    r"^(?:"
    r"[（(【\[]?\s*(?:[一二三四五六七八九十百]+|[0-9]+|[A-Za-z]|[①②③④⑤⑥⑦⑧⑨⑩])\s*[、.．)）\]】\s]"
    r"|第[一二三四五六七八九十\d]+[、，,.\s]?"
    r"|其[一二三四五六七八九十]"
    r"|[一二三四五六七八九十]是"
    r"|(?:首先|其次|再次|最后|另外|此外|总之|综上)"
    r"|(?:标题|副标题|主题|主旨|背景|现状|问题|存在问题|主要问题|原因|影响|意义|目的|目标|做法|主要做法|举措|措施|对策|建议|方案|要点|核心|结论|总结|小结|摘要|导语|引言|前言|编者按|按语?|注|备注|说明|附|附件|提示|提醒|注意|参考|来源|时间|地点|人物|事件|主题词|关键词|正文|开头|结尾|分论点|总论点|据统计|研究表明|调查显示|专家指出|会议强调|文件指出|通知要求|正如)"
    r")"
)
_NON_SALUTATION_TAIL_RE = re.compile(
    r"(?:指出|强调|表示|认为|提到|提出|要求|显示|表明|如下|说道?|介绍道?|问道?|答道?)$"
)
_SALUTATION_CUE_RE = re.compile(
    r"(?:各位|尊敬|亲爱|敬爱|广大|全体|各级|各有关|各相关|各部门|各单位|各县|各区|各市|各省|各镇|各乡|各村|各社区"
    r"|市民|居民|村民|群众|朋友|同志|领导|代表|委员|评委|老师|同学|青年|家长|游客|读者|网友|企业|商户|同仁|战友"
    r"|先生|女士|局长|书记|主任|县长|市长|镇长|乡长|村长|经理|部长|厅长"
    r"|政府|党委|党组|委员会|办公室|管理局|社区|村委会|居委会|党支部|团委|妇联|工会|协会|学会|中心|公司"
    r"|[局厅委办院会社]$)"
)
_SALUTATION_GREETING_RE = re.compile(
    r"^(?:大家好|您好|你好|你们好|上午好|下午好|晚上好|新年好|感谢|欢迎|展信佳|见字如面)"
)

_DATE_Y = r"(?:\d{2,4}|[Xx×x○〇O0某]{1,4}|[一二三四五六七八九十〇○零]{2,4})"
_DATE_M = r"(?:\d{1,2}|[Xx×x○〇O某]{1,2}|[一二三四五六七八九十]{1,2})"
_DATE_D = r"(?:\d{1,2}|[Xx×x○〇O某]{1,2}|[一二三四五六七八九十]{1,3})"
_DATE_RE = re.compile(
    rf"(?:{_DATE_Y}\s*年\s*{_DATE_M}\s*月(?:\s*{_DATE_D}\s*[日号])?"
    rf"|{_DATE_M}\s*月\s*{_DATE_D}\s*[日号]"
    rf"|(?:\d{{2,4}}|[Xx×○〇]{{2,4}})\s*[-./]\s*(?:\d{{1,2}}|[Xx×○〇]{{1,2}})\s*[-./]\s*(?:\d{{1,2}}|[Xx×○〇]{{1,2}})"
    rf"|(?:\d{{4}}|[Xx×○〇]{{4}})\s*[-./]\s*(?:\d{{1,2}}|[Xx×○〇]{{1,2}}))"
)
_CLOSING_PHRASE_RE = re.compile(
    r"^(?:此致|敬礼|此致[，,、\s]*敬礼"
    r"|特此(?:倡议|通知|报告|通报|说明|公告|函告|声明|致谢|敬告|汇报|申请|建议|呈报|呼吁)"
    r"|谢谢(?:大家|各位)?|感谢(?:大家|各位|聆听)?"
    r"|(?:顺祝|顺颂|谨祝|敬祝|预祝).{1,10}"
    r"|妥否[，,、]?请(?:批示|审阅|指正)"
    r"|以上(?:报告|汇报|意见)[，,、]?请(?:审阅|批示|审议)"
    r"|我的(?:发言|汇报|演讲)(?:到此)?结束"
    r"|敬上|谨上)[！!。.\s]*$"
)
_INLINE_DATE_PROSE_PREFIX_RE = re.compile(r"(?:为|于|至|到|在|自|从|是|的|日期|时间)$")
_TITLE_MAX_LEN = 38


def _to_int(tok: str) -> int:
    return int(tok) if tok.isdigit() else CN_NUM.get(tok, 0)


def split_materials(material_text: str | None) -> dict[int, str]:
    """将完整给定资料按「材料1 / 给定资料1」切分为编号字典。"""
    text = (material_text or "").strip()
    if not text:
        return {}
    matches = list(MAT_HDR_RE.finditer(text))
    if not matches:
        return {0: text}
    sections: dict[int, str] = {}
    for i, m in enumerate(matches):
        num = _to_int(m.group(1))
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        # 清洗题库偶发的抓取编号噪声，如 材料1(308056) -> 材料1
        body = re.sub(r"^(材料|资料|给定资料)(\s*[0-9一二三四五六七八九十]+)[（(]\d{4,}[)）]", r"\1\2", body)
        if num > 0:
            sections[num] = body
    return sections or {0: text}


def parse_material_refs(question_text: str | None, available: list[int]) -> list[int]:
    q = question_text or ""
    avail_set = set(available)
    refs: set[int] = set()
    for m in re.finditer(
        r"(?:给定资料|资料|材料)\s*[“\"「]?([0-9一二三四五六七八九十]+)\s*[-—～~至]\s*([0-9一二三四五六七八九十]+)",
        q,
    ):
        a, b = _to_int(m.group(1)), _to_int(m.group(2))
        if 1 <= a <= b <= 15:
            refs.update(n for n in range(a, b + 1) if n in avail_set)
    for m in re.finditer(
        r"(?:给定资料|资料|材料)\s*[“\"「]?([0-9一二三四五六七八九十]+(?:[、，,和与][0-9一二三四五六七八九十]+)*)",
        q,
    ):
        for tok in re.findall(r"[0-9]+|[一二三四五六七八九十]", m.group(1)):
            n = _to_int(tok)
            if n in avail_set:
                refs.add(n)
    return sorted(refs)


def extract_relevant_materials(
    material_text: str | None,
    question_text: str | None,
    qtype: str | None = None,
    rubric: dict[str, Any] | None = None,
    max_chars: int = 6200,
) -> tuple[str, list[int]]:
    """精准切片本题依据的给定资料，避免盲批并控制上下文开销。"""
    secs = split_materials(material_text)
    if not secs:
        return "", []
    avail = sorted(k for k in secs if k > 0)
    if not avail:
        return secs.get(0, "")[:max_chars], []

    refs: list[int] = []
    if rubric and isinstance(rubric.get("material_refs"), list):
        refs = [int(x) for x in rubric["material_refs"] if isinstance(x, int) and x in secs]
    if not refs:
        refs = parse_material_refs(question_text, avail)

    is_essay = "大作文" in (qtype or "")
    if not refs or (is_essay and len(refs) == len(avail)):
        # 全篇资料按段均衡截断，确保每则材料首尾核心观点都进入上下文
        if sum(len(secs[n]) for n in avail) <= max_chars:
            return "\n\n".join(secs[n] for n in avail), avail
        per = max(500, max_chars // max(1, len(avail)))
        parts = []
        for n in avail:
            s = secs[n]
            if len(s) <= per:
                parts.append(s)
            else:
                head = int(per * 0.65)
                tail = per - head
                parts.append(f"{s[:head]}\n……（中略）……\n{s[-tail:]}")
        return "\n\n".join(parts)[:max_chars], avail

    sliced = "\n\n".join(secs[n] for n in refs if n in secs)
    return sliced[:max_chars], refs


def parse_word_requirement(
    question_text: str | None,
    qtype: str | None = None,
    rubric: dict[str, Any] | None = None,
) -> tuple[int, int]:
    """解析题干字数上下限（优先使用结构化 rubric）。"""
    wmin = int((rubric or {}).get("word_min") or 0)
    wmax = int((rubric or {}).get("word_max") or 0)
    if wmin or wmax:
        return wmin, wmax

    q = question_text or ""
    m = re.search(r"(\d+)\s*[～~—–\-至到]\s*(\d+)\s*字", q)
    if m:
        return int(m.group(1)), int(m.group(2))

    lo_m = re.search(r"(?:不少于|不低于|至少)\s*(\d+)\s*字|(\d+)\s*字以上", q)
    hi_m = re.search(r"(?:不超过|不高于|至多|最多|限于|限)\s*(\d+)\s*字|(\d+)\s*字(?:以内|以下|之内)", q)
    around_m = re.search(r"(\d+)\s*字左右", q)

    lo = int(lo_m.group(1) or lo_m.group(2)) if lo_m else 0
    hi = int(hi_m.group(1) or hi_m.group(2)) if hi_m else 0

    if lo and hi:
        return lo, hi
    if hi:
        return 0, hi
    if around_m:
        n = int(around_m.group(1))
        return int(round(n * 0.90)), int(round(n * 1.15))
    if lo:
        return lo, int(round(lo * 1.25))
    return 0, 0


def parse_score_and_words(question_text: str | None, qtype: str | None, rubric: dict[str, Any] | None = None) -> tuple[float, int, int]:
    """解析题干满分与字数上下限（优先使用结构化 rubric）。"""
    q = question_text or ""
    is_essay = "大作文" in (qtype or "")
    max_score = float(rubric["max_score"]) if rubric and rubric.get("max_score") else 0.0
    if max_score <= 0:
        ms = re.findall(r"(\d+)\s*分", q)
        max_score = float(ms[-1]) if ms else (40.0 if is_essay else 20.0)

    wmin, wmax = parse_word_requirement(q, qtype, rubric)
    return max_score, wmin, wmax


def count_exam_chars(text: str) -> int:
    """贴近申论答题纸计字口径：去除换行和纯空白后计数（含标点与数字）。"""
    return len(re.sub(r"\s+", "", text or ""))


def validate_answer_input(answer: str, qtype: str | None, *, mode: str = "standard") -> str | None:
    """无效作答前置硬拦截，返回错误文案；通过返回 None。"""
    clean = re.sub(r"\s+", "", answer or "")
    n = len(clean)
    if n == 0:
        return "作答内容不能为空"
    if len(set(clean)) <= 3 and n < 80:
        return "作答内容疑似无效重复字符，请认真写出要点后再提交批改"
    is_essay = "大作文" in (qtype or "")
    if mode != "outline":
        if is_essay and n < 120:
            return f"大作文当前仅 {n} 字，建议至少写出完整开头与分论点（≥120字），或先使用「立意提纲速审」"
        if not is_essay and n < 15:
            return f"作答内容过短（当前仅 {n} 字），请至少写出核心要点后再提交批改"
    return None


def check_word_count(answer: str, qtype: str | None, wmin: int, wmax: int) -> dict[str, Any]:
    """确定性字数核验：按申论真实阅卷规则判定字数区间与扣分提示。"""
    n = count_exam_chars(answer)
    is_essay = "大作文" in (qtype or "")
    status = "ok"
    deduction = 0.0
    label = f"{n} 字"
    tip = "字数控制合理"

    if wmax > 0 and wmin > 0:
        label = f"{n} / {wmin}–{wmax} 字"
    elif wmax > 0:
        label = f"{n} / ≤{wmax} 字"
    elif wmin > 0:
        label = f"{n} / ≥{wmin} 字"

    if is_essay:
        floor = wmin or 1000
        if n < max(600, int(floor * 0.7)):
            status = "under_severe"
            deduction = 8.0
            tip = f"严重不足字数（仅 {n} 字，远低于 {floor} 字要求），实考将直接降档并大幅扣分"
        elif n < floor:
            short_by = floor - n
            status = "short"
            deduction = min(6.0, round((short_by / 50.0) * 1.0, 1))
            tip = f"字数偏少（距 {floor} 字少 {short_by} 字），实考按每少 50 字扣 1 分处理"
        elif wmax > 0 and n > int(round(wmax * 1.05)):
            status = "over"
            deduction = 1.0
            tip = f"字数超出上限 {n - wmax} 字，答题卡格子可能写不下"
        else:
            status = "optimal"
            tip = "字数处于高分理想区间"
    else:
        if wmax > 0:
            if n > wmax:
                over = n - wmax
                status = "over"
                deduction = 1.0 if over <= max(20, int(wmax * 0.1)) else 2.0
                tip = f"超出字数上限 {over} 字（限 {wmax} 字），实考超格内容无法写入且可能扣分"
            elif n >= int(wmax * 0.80):
                status = "optimal"
                tip = f"字数处于 80%–100% 黄金踩点区间（{n}/{wmax} 字）"
            elif n < max(30, int(wmax * 0.45)):
                status = "short"
                tip = f"字数明显偏少（仅 {n}/{wmax} 字），存在大面积遗漏采分点风险"
            else:
                status = "ok"
                tip = f"字数合规（{n}/{wmax} 字），若仍有空间可补足细节原词"
        elif wmin > 0 and n < wmin:
            status = "short"
            tip = f"低于建议下限 {wmin} 字，建议补充要点展开"

    return {
        "char_count": n,
        "word_min": wmin,
        "word_max": wmax,
        "label": label,
        "status": status,
        "deduction": deduction,
        "tip": tip,
    }


def detect_doc_format(question_text: str | None, qtype: str | None, rubric: dict[str, Any] | None = None) -> dict[str, Any]:
    """识别贯彻执行题的公文文种与格式要求。"""
    if "贯彻执行" not in (qtype or ""):
        return {"applicable": False, "doc_type": "", "style": "none", "format_weight": 0.0}
    if rubric and isinstance(rubric.get("format_spec"), dict) and rubric["format_spec"].get("style") not in (None, "", "none"):
        fs = rubric["format_spec"]
        return {
            "applicable": True,
            "doc_type": rubric.get("doc_type") or "公文",
            "style": fs.get("style", "article"),
            "need_title": bool(fs.get("need_title")),
            "need_salutation": bool(fs.get("need_salutation")),
            "need_sign": bool(fs.get("need_sign")),
            "need_date": bool(fs.get("need_date")),
            "format_weight": float(fs.get("format_weight") or 2.0),
            "role": str(fs.get("role") or ""),
        }
    q = question_text or ""
    # 题干明确注明"不考虑格式/不必考虑行文格式"时免格式分
    if re.search(r"不(?:必|用|需)?考虑(?:行文)?格式", q):
        return {"applicable": False, "doc_type": "", "style": "none", "format_weight": 0.0}
    for kw, style, need_t, need_s, need_sign, need_d, fw in DOC_FORMAT_CATALOG:
        if kw in q:
            return {
                "applicable": True,
                "doc_type": kw,
                "style": style,
                "need_title": need_t,
                "need_salutation": need_s,
                "need_sign": need_sign,
                "need_date": need_d,
                "format_weight": fw,
                "role": "",
            }
    return {"applicable": False, "doc_type": "", "style": "none", "format_weight": 0.0}


def _is_pure_date_line(ln: str) -> bool:
    s = (ln or "").strip().strip("（）() ")
    return bool(s and len(s) <= 24 and _DATE_RE.fullmatch(s))


def _match_salutation(ln: str) -> bool:
    s = (ln or "").strip()
    if not s:
        return False
    m = _SALUTATION_RE.match(s)
    if not m:
        return False
    prefix = m.group(1).strip()
    if not prefix or any(p in prefix for p in ("。", "！", "？", "；")):
        return False
    if _NON_SALUTATION_PREFIX_RE.match(prefix) or _NON_SALUTATION_TAIL_RE.search(prefix):
        return False
    after = s[m.end():].strip()
    if not after:
        return True
    return bool(_SALUTATION_CUE_RE.search(prefix) or _SALUTATION_GREETING_RE.match(after))


def _is_valid_sign_line(ln: str) -> bool:
    s = (ln or "").strip()
    if not (2 <= len(s) <= 24):
        return False
    if _is_pure_date_line(s) or _DATE_RE.search(s):
        return False
    if _CLOSING_PHRASE_RE.match(s):
        return False
    if s.endswith(("。", "！", "？", "；", "：", ":", "，", ",", "、")):
        return False
    if _NUMBERED_PREFIX_RE.match(s):
        return False
    if _match_salutation(s):
        return False
    return True


def check_doc_format(answer: str, spec: dict[str, Any]) -> dict[str, Any]:
    """确定性检查公文四要素（标题、称谓、落款、日期）。"""
    if not spec.get("applicable"):
        return {"applicable": False, "doc_type": "", "style": "none", "checks": [], "deduction": 0.0, "max_format_score": 0.0}

    lines = [ln.strip() for ln in (answer or "").splitlines() if ln.strip()]
    first = lines[0] if lines else ""

    has_title = bool(
        first
        and len(first) <= _TITLE_MAX_LEN
        and not first.endswith(("。", "！", "？", "；", "：", ":"))
        and not _NUMBERED_PREFIX_RE.match(first)
    )

    # 称谓检查：仅在首部合理位置检查（有标题时看第2行，仅当第2行为副标题时再看第3行；无标题时看第1行），
    # 允许行首称谓后紧跟正文（如“各位领导：大家好！”），同时排除序号小标题。
    sal_candidates: list[int] = []
    if has_title:
        if len(lines) >= 2:
            sal_candidates.append(1)
        if len(lines) >= 3:
            ln1 = lines[1]
            if (
                len(ln1) <= 36
                and not ln1.endswith(("。", "！", "？"))
                and not _NUMBERED_PREFIX_RE.match(ln1)
                and (ln1.startswith(("—", "-", "（", "(")) or "——" in ln1)
            ):
                sal_candidates.append(2)
    elif lines:
        sal_candidates.append(0)

    salutation_idx: int | None = None
    for idx in sal_candidates:
        if _match_salutation(lines[idx]):
            salutation_idx = idx
            break
    has_salutation = salutation_idx is not None

    # 确定正文起始与落款最早合法行号（落款不得早于正文首行之后，避免把单行正文误判为落款）
    body_start = (salutation_idx + 1) if salutation_idx is not None else (1 if has_title else 0)
    min_sign_idx = body_start + 1

    # 日期与落款检查：检查末尾若干非空行
    tail_start = max(1, len(lines) - 4)
    pure_date_idx: int | None = None
    for idx in range(len(lines) - 1, max(tail_start - 1, 0), -1):
        if _is_pure_date_line(lines[idx]):
            pure_date_idx = idx
            break

    has_date = pure_date_idx is not None
    has_sign = False
    sign_date_same_line = False
    date_before_sign = False

    if pure_date_idx is not None:
        # 在纯日期行之前查找独立落款行，遇到敬语套话（此致/敬礼/特此倡议等）即停止回溯
        for idx in range(pure_date_idx - 1, max(min_sign_idx - 1, pure_date_idx - 3, 0), -1):
            ln = lines[idx]
            if _CLOSING_PHRASE_RE.match(ln):
                break
            if _is_valid_sign_line(ln):
                has_sign = True
                break
        if not has_sign and pure_date_idx < len(lines) - 1:
            # 检测日期写在落款上方的倒置情况
            for idx in range(pure_date_idx + 1, len(lines)):
                if idx >= min_sign_idx and _is_valid_sign_line(lines[idx]):
                    date_before_sign = True
                    break
    else:
        # 检查末尾 1~2 行是否存在“落款 + 日期写在同一行”或单独末尾落款/日期
        for idx in range(len(lines) - 1, max(tail_start - 1, 0), -1):
            ln = lines[idx]
            matches = list(_DATE_RE.finditer(ln))
            if matches and len(ln) <= 40:
                m = matches[-1]
                trailing = ln[m.end():].strip(" ）)")
                if not trailing and not ln.endswith(("。", "！", "？", "；")):
                    prefix = ln[:m.start()].strip(" （(，,、-—\t\u3000")
                    if not prefix:
                        has_date = True
                        break
                    if not _INLINE_DATE_PROSE_PREFIX_RE.search(prefix):
                        if _CLOSING_PHRASE_RE.match(prefix):
                            has_date = True
                            break
                        if idx >= min_sign_idx and _is_valid_sign_line(prefix):
                            has_date = True
                            sign_date_same_line = True
                            break
        if not has_date and len(lines) >= 3:
            last_idx = len(lines) - 1
            if last_idx >= min_sign_idx and _is_valid_sign_line(lines[last_idx]):
                has_sign = True

    sign_tip_miss = "文末右下方补全发文机关/倡议单位名称"
    date_tip_ok = "格式完整"
    if sign_date_same_line:
        sign_tip_miss = "检测到落款单位与成文日期写在同一行，规范公文应分行书写（落款单位在上，成文日期另起一行在下）"
        date_tip_ok = "已写日期，但与落款同行，建议另起一行置于落款下方"
    elif date_before_sign:
        sign_tip_miss = "落款单位与成文日期顺序倒置，应将落款单位写在成文日期上方"

    checks: list[dict[str, Any]] = []
    missing_n = 0
    required_n = 0
    for key, label, ok_val, tip_ok, tip_miss in (
        ("need_title", "标题", has_title, "格式完整", "首行应居中/独立写明规范标题（不含句号）"),
        ("need_salutation", "称谓/发文对象", has_salutation, "格式完整", "标题下一行顶格写明称呼并加冒号（如“各位代表：”“广大市民朋友：”）"),
        ("need_sign", "落款单位", has_sign, "格式完整", sign_tip_miss),
        ("need_date", "成文日期", has_date, date_tip_ok, "落款下方补全日期（可用“XXXX年XX月XX日”）"),
    ):
        if spec.get(key):
            required_n += 1
            if not ok_val:
                missing_n += 1
            checks.append({"item": label, "ok": ok_val, "tip": tip_ok if ok_val else tip_miss})

    fw = float(spec.get("format_weight") or 0.0)
    deduction = round(fw * (missing_n / max(1, required_n)), 1) if required_n else 0.0
    return {
        "applicable": True,
        "doc_type": spec.get("doc_type") or "公文",
        "style": spec.get("style") or "article",
        "role": spec.get("role") or "",
        "checks": checks,
        "max_format_score": fw,
        "deduction": deduction,
    }


def check_essay_structure(answer: str, qtype: str | None) -> dict[str, Any]:
    """大作文段落与标题结构体检。"""
    if "大作文" not in (qtype or ""):
        return {"applicable": False}
    lines = [ln.strip() for ln in (answer or "").splitlines() if ln.strip()]
    has_title = bool(lines and len(lines[0]) <= 36 and not lines[0].endswith(("。", "！", "？", "；")))
    body_paras = lines[1:] if has_title else lines
    para_count = len(body_paras)
    warnings = []
    if not has_title:
        warnings.append("首行未检测到独立标题（大作文缺标题实考通常扣 2 分）")
    if para_count < 4:
        warnings.append(f"正文仅 {para_count} 段，建议采用“五段三分式”（开头+3个分论点段+结尾），避免段落堆砌")
    elif para_count > 8:
        warnings.append(f"正文分段过多（{para_count} 段），结构易显零散")
    return {
        "applicable": True,
        "has_title": has_title,
        "paragraph_count": para_count,
        "warnings": warnings,
    }


def run_prechecks(
    question_text: str,
    answer: str,
    qtype: str | None,
    rubric: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """一次性执行全部确定性前置检查（<2ms，可直接作为 SSE 首事件下发）。"""
    max_score, wmin, wmax = parse_score_and_words(question_text, qtype, rubric)
    word_check = check_word_count(answer, qtype, wmin, wmax)
    fmt_spec = detect_doc_format(question_text, qtype, rubric)
    format_check = check_doc_format(answer, fmt_spec)
    essay_struct = check_essay_structure(answer, qtype)
    return {
        "qtype": qtype or "申论",
        "is_essay": "大作文" in (qtype or ""),
        "max_score": max_score,
        "word_check": word_check,
        "format_check": format_check,
        "essay_structure": essay_struct,
    }


def _rubric_section_for_prompt(rubric: dict[str, Any] | None, qtype: str | None) -> str:
    if not rubric:
        return "（本题暂无预置结构化细则，请先依据【给定资料原文】和【参考要点】拆出子项级采分点，再逐条核对打分。）"
    if "大作文" in (qtype or ""):
        es = rubric.get("essay_spec") or {}
        return json.dumps(
            {
                "max_score": rubric.get("max_score"),
                "core_thesis": es.get("core_thesis"),
                "must_anchor": es.get("must_anchor"),
                "off_topic_traps": es.get("off_topic_traps"),
                "sub_theses": es.get("sub_theses"),
                "structure_hint": es.get("structure_hint"),
                "band_thresholds": es.get("band_thresholds"),
            },
            ensure_ascii=False,
        )
    return json.dumps(
        {
            "max_score": rubric.get("max_score"),
            "doc_type": rubric.get("doc_type"),
            "format_spec": rubric.get("format_spec"),
            "logic_weight": rubric.get("logic_weight"),
            "points": rubric.get("points") or [],
        },
        ensure_ascii=False,
    )


def _type_specific_rules(qtype: str | None) -> str:
    qt = qtype or ""
    if "大作文" in qt:
        return (
            "【大作文阅卷铁律】\n"
            "1. 四维评分权重：立意与切题(35%)、结构与逻辑(20%)、论证与材料结合(25%)、语言规范与字数卷面(20%)。\n"
            "2. 必须逐一对照中心立意基准与跑题陷阱：若偏题/跑题须直接定为三类文下限或四类文并给出明确立意纠偏。\n"
            "3. 分论点诊断：逐一点评标题、开头、各分论点（是否并列/递进清晰、有无空喊口号而脱离材料）、结尾升华。\n"
            "4. `band` 严格填 `一类文` / `二类文` / `三类文` / `四类文`；`point_hits` 填核心立意与各关键论证维度（3~5条）的命中状态；`upgraded_answer` 给出「基于考生当前立意与框架的升格优化版提纲+开头/关键分论点改写示范」（350~550字，直观示范怎么把原稿抬高一档）。"
        )
    if "贯彻执行" in qt:
        return (
            "【贯彻执行（公文写作）阅卷铁律】\n"
            "1. 采用“格式分 + 角色语气 + 采分点覆盖”三维评分：格式扣分直接采信前置体检结果，不重复扣分。\n"
            "2. 核查身份与对象契合度（如向群众发倡议须亲和号召、向领导汇报须简明务实、大会发言须有开场与结尾）。\n"
            "3. 采分点逐条按「命中(hit, 满分)/部分命中(partial, 一半)/遗漏(miss, 0分)」判定，允许同义材料原词，严禁因为考生用了材料原文里有、但简版参考要点略写的合法要点而错扣！\n"
            "4. `upgraded_answer` 在保留考生合理框架基础上补齐格式四要素与漏掉的原词，严格控制在字数上限 85%–95%。"
        )
    if "综合分析" in qt:
        return (
            "【综合分析阅卷铁律】\n"
            "1. 重点核查“总括表态/本质揭示（是什么）→ 多维剖析（为什么/影响/表现）→ 落实收尾（怎么办）”的逻辑闭环（What-Why-How 逻辑序）。\n"
            "2. 缺总括句/亮明观点句可在条理逻辑维酌情扣 1 分；其余得分严格遵循材料采分点踩点加分制。\n"
            "3. 严禁要求考生脱离材料自由发挥，所有缺失点必须给出给定资料中的原文依据。\n"
            "4. `upgraded_answer` 必须以精准总括句开头，全用材料原词，严格控制在字数上限 85%–95%。"
        )
    if "提出对策" in qt:
        return (
            "【提出对策阅卷铁律】\n"
            "1. 核查三类来源是否答全：材料现成做法 + 借鉴经验转化 + 针对材料问题的反推对策。\n"
            "2. 重点评判对策的“针对性、可行性、可操作性”——空泛口号（如“加强监管、高度重视”而无主体/抓手/举措）只能判 `partial` 或 `miss`。\n"
            "3. 若题干同时要求“概括问题+提出对策”，核查问题与对策是否一一对应。\n"
            "4. `upgraded_answer` 采用“动词短语+具体对象+手段/目的”规范句式，去水词，控字数 85%–95%。"
        )
    return (
        "【归纳概括阅卷铁律】\n"
        "1. 严格执行“子项级采分点覆盖法”（踩点加分制，无倒扣）：全中(hit, ≥80%关键原词, 满分)、部分命中(partial, 40–80%, 给一半)、未命中(miss, <40%, 0分)。\n"
        "2. 归纳概括题不因未写总括句扣分；要点顺序不影响踩分点得分，仅在条理分微调；口语化不单独扣分，仅看是否丢失材料核心原词。\n"
        "3. 优先核对【给定资料原文】：考生写了材料原词即便参考要点表述略不同，只要确属材料有效得分点也应给分；编造材料无依据内容标 `err`（不得分且浪费字数）。\n"
        "4. `upgraded_answer` 基于考生原稿骨架去水补词，全用材料原词、单条简洁，严控在字数上限 85%–95%。"
    )


def build_grade_messages(
    question_text: str,
    material_slice: str,
    reference_text: str,
    answer: str,
    qtype: str | None,
    rubric: dict[str, Any] | None,
    prechecks: dict[str, Any],
    prev_attempt: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """组装五题型专属结构化批改消息。"""
    is_essay = "大作文" in (qtype or "")
    max_score = prechecks["max_score"]
    ann_text_spec = (
        "最关键的高光/失分句（精简至≤6条，每条text≤45字，切勿整段照抄）"
        if is_essay
        else "考生原句（保持原文，按自然句或分条切分，最多12条）"
    )
    essay_discipline = (
        "- 大作文 `sentence_annotations` 务必精简：仅挑最关键的高光/失分句（≤6 条），每条 `text` 严格控制在 45 字以内，防止输出过长截断。\n"
        if is_essay
        else ""
    )
    sys_prompt = (
        "你是国家级公务员申论资深阅卷组长（精通小马哥“材料原词踩点法”、白鹭“逻辑层次法”与公考真实踩点阅卷标准）。\n"
        "你的所有评判必须严格依据【给定资料原文】与【结构化评分细则】，做到客观、精准、有原文出处、可落地改分。\n"
        + _type_specific_rules(qtype)
        + "\n\n你必须仅输出一个合法的 JSON 对象（不要加任何前后说明或代码块外文字），字段严格如下：\n"
        "{\n"
        f'  "score": 数值(0到{max_score}，保留0.5分精度),\n'
        f'  "max_score": {max_score},\n'
        '  "band": "一类文|二类文|三类文|四类文（大作文）或 优秀|良好|中等|待提升（小题）",\n'
        '  "summary": "60~110字一句总评：先肯定最准确亮点，再直指最要命失分原因",\n'
        '  "dimensions": [\n'
        '    {"name": "维度名", "score": 数值, "max": 数值, "comment": "15~45字精炼评价"}\n'
        '  ],\n'
        '  "point_hits": [\n'
        '    {\n'
        '      "id": "P1",\n'
        '      "category": "要点简称/维度",\n'
        '      "summary": "该采分点核心内容",\n'
        '      "status": "hit|partial|miss",\n'
        '      "earned": 实得数值,\n'
        '      "weight": 该点满分数值,\n'
        '      "matched_keywords": ["考生命中的原词"],\n'
        '      "missing_keywords": ["考生遗漏的关键原词"],\n'
        '      "material_no": 材料编号整数,\n'
        '      "source_quote": "从【给定资料原文】中精准摘录的12~50字原句（严禁编造！）",\n'
        '      "comment": "10~35字具体判定理由"\n'
        '    }\n'
        '  ],\n'
        '  "sentence_annotations": [\n'
        '    {\n'
        f'      "text": "{ann_text_spec}",\n'
        '      "mark": "ok|warn|err",\n'
        '      "label": "踩点|部分命中|漏原词|表述口语|无依据|冗余|格式问题|立意准确|论证乏力",\n'
        '      "note": "具体修改意见（如把XX替换为材料原词YY）",\n'
        '      "point_id": "对应P1或空字符串"\n'
        '    }\n'
        '  ],\n'
        '  "upgraded_answer": "基于考生当前原稿最小改动后的升格示范版（补齐漏词+去水词+规范格式，严控字数）",\n'
        '  "top_fixes": ["按提分优先级排序的3条最具体可执行改法（每条20~55字）"]\n'
        "}\n"
        "硬性纪律：\n"
        + essay_discipline
        + "- 所有 `point_hits` 必须与评分细则逐条对齐（小题 4~10 条，大作文 3~5 个关键评估项）。\n"
        "- `dimensions` 各维度 `max` 之和须等于 `max_score`；`score` 须与各维度得分扣减逻辑自洽。\n"
        "- `source_quote` 必须真实出自下方【给定资料原文】，切勿杜撰。\n"
        "- 严禁输出空洞废话（如“语言还可以再精炼一些”），必须指出具体哪句怎么改、补哪个材料原词。"
    )

    rewrite_ctx = ""
    if prev_attempt:
        prev_sc = prev_attempt.get("score")
        prev_ans = (prev_attempt.get("answer") or "")[:1200]
        rewrite_ctx = (
            f"\n\n【上一次作答（考生本次为二改重批，上次得分：{prev_sc if prev_sc is not None else '未知'}）】\n"
            f"{prev_ans}\n请在 summary 中顺带肯定本次相比上次补齐了哪些要点，并指出仍残留的扣分项。"
        )

    user_prompt = (
        f"【题型】{qtype or '申论'}\n"
        f"【题目/作答要求】\n{question_text}\n\n"
        f"【系统确定性前置体检（已精确核验，直接参考勿重算）】\n"
        f"{json.dumps(prechecks, ensure_ascii=False)}\n\n"
        f"【结构化评分细则（Rubric）】\n{_rubric_section_for_prompt(rubric, qtype)}\n\n"
        f"【参考要点】\n{reference_text or '（无）'}\n\n"
        f"【给定资料原文】\n{material_slice or '（未提供原文，请仅依据参考要点谨慎判分）'}\n\n"
        f"【考生本次作答（共 {prechecks['word_check']['char_count']} 字）】\n{answer}"
        f"{rewrite_ctx}\n\n"
        + ("请严格按大作文四维标准输出完整 JSON 批改报告。" if is_essay else "请严格按子项采分点覆盖法输出完整 JSON 批改报告。")
    )
    return [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": user_prompt},
    ]


def _strip_code_fence(raw: str) -> str:
    text = (raw or "").strip()
    if "```" in text:
        m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.I)
        if m:
            return m.group(1).strip()
        # 处理未闭合的 ```json 围栏（max_tokens 截断常见场景）
        m2 = re.match(r"^```(?:json)?\s*([\s\S]*)$", text, re.I)
        if m2:
            return m2.group(1).strip()
    return text


def _unescape_json_str(s: str) -> str:
    """安全解码 JSON 字符串字面量中的转义序列（\\n、\\t、\\\"、\\\\、\\uXXXX）。"""
    def _rep(m: re.Match) -> str:
        tok = m.group(1)
        if tok == "n":
            return "\n"
        if tok == "r":
            return ""
        if tok == "t":
            return "\t"
        if tok in ('"', "\\", "/"):
            return tok
        if tok.startswith("u") and len(tok) == 5:
            try:
                return chr(int(tok[1:], 16))
            except ValueError:
                return m.group(0)
        return m.group(0)

    return re.sub(r'\\(n|r|t|"|\\|/|u[0-9a-fA-F]{4})', _rep, s)


def _repair_truncated_json(raw: str) -> dict[str, Any] | None:
    """截断 JSON 容错抢救：状态机追踪未闭合引号与括号栈，优先保留最长有效前缀并自动补齐尾括号。"""
    text = _strip_code_fence(raw)
    lbrace = text.find("{")
    if lbrace < 0:
        return None
    body = text[lbrace:]

    in_str = False
    esc = False
    stack: list[str] = []
    safe_cuts: list[tuple[int, list[str]]] = []

    for i, ch in enumerate(body):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append(ch)
        elif ch in "}]":
            if stack and ((ch == "}" and stack[-1] == "{") or (ch == "]" and stack[-1] == "[")):
                stack.pop()
                safe_cuts.append((i + 1, list(stack)))
                if not stack:
                    break
        elif ch == ",":
            safe_cuts.append((i, list(stack)))

    def _try_close(prefix: str, open_stack: list[str], close_quote: bool) -> dict[str, Any] | None:
        seg = prefix.rstrip()
        if close_quote:
            # 去掉末尾奇数个反斜杠，避免转义掉补上的引号
            bs = 0
            for c in reversed(seg):
                if c == "\\":
                    bs += 1
                else:
                    break
            if bs % 2 == 1:
                seg = seg[:-1]
            seg += '"'
        else:
            seg = seg.rstrip(", \t\r\n")
        closers = "".join("}" if b == "{" else "]" for b in reversed(open_stack))
        cand = re.sub(r",\s*([}\]])", r"\1", seg + closers)
        try:
            v = json.loads(cand)
            if isinstance(v, dict):
                return v
        except Exception:
            return None
        return None

    # 1. 先尝试在末尾直接闭合（覆盖截断在字符串值末尾的场景）
    repaired = _try_close(body, stack, in_str)
    if repaired is not None:
        return repaired

    # 2. 从后往前回溯到最近的安全分隔位（逗号或完整子结构末尾）补齐尾括号
    for pos, cut_stack in reversed(safe_cuts[-40:]):
        repaired = _try_close(body[:pos], cut_stack, False)
        if repaired is not None:
            return repaired
    return None


def _salvage_grade_json(raw: str) -> dict[str, Any] | None:
    """大作文/小题 JSON 截断或轻微语法异常抢救：优先补括号，其次正则提取核心字段。"""
    repaired = _repair_truncated_json(raw)
    if repaired is not None:
        has_score = isinstance(repaired.get("score"), (int, float))
        has_dims = isinstance(repaired.get("dimensions"), list) and len(repaired["dimensions"]) > 0
        has_hits = isinstance(repaired.get("point_hits"), list) and len(repaired["point_hits"]) > 0
        if has_score or has_dims or has_hits:
            return repaired

    text = _strip_code_fence(raw)
    out: dict[str, Any] = {}
    m_sc = re.search(r'"score"\s*:\s*(\d+(?:\.\d+)?)', text)
    if m_sc:
        out["score"] = float(m_sc.group(1))
    m_max = re.search(r'"max_score"\s*:\s*(\d+(?:\.\d+)?)', text)
    if m_max:
        out["max_score"] = float(m_max.group(1))
    m_band = re.search(r'"band"\s*:\s*"([^"\n]{1,12})"', text)
    if m_band:
        out["band"] = m_band.group(1).strip()
    m_sum = re.search(r'"summary"\s*:\s*"((?:\\.|[^"\\])*)"', text)
    if m_sum:
        out["summary"] = _unescape_json_str(m_sum.group(1)).strip()
    m_dims = re.search(r'"dimensions"\s*:\s*(\[[\s\S]*?\])', text)
    if m_dims:
        try:
            d_val = json.loads(re.sub(r",\s*([}\]])", r"\1", m_dims.group(1)))
            if isinstance(d_val, list):
                out["dimensions"] = d_val
        except Exception:
            pass
    m_fixes = re.search(r'"top_fixes"\s*:\s*(\[[\s\S]*?\])', text)
    if m_fixes:
        try:
            f_val = json.loads(re.sub(r",\s*([}\]])", r"\1", m_fixes.group(1)))
            if isinstance(f_val, list):
                out["top_fixes"] = f_val
        except Exception:
            pass
    if "score" in out or (isinstance(out.get("dimensions"), list) and out["dimensions"]):
        return out
    return None


def parse_llm_json(raw: str) -> dict[str, Any]:
    """容错解析模型返回的 JSON（处理 ```json 围栏与前后杂文本）。"""
    text = _strip_code_fence(raw)
    if not text:
        raise ValueError("empty LLM reply")
    try:
        v = json.loads(text)
        if isinstance(v, dict):
            return v
    except json.JSONDecodeError:
        pass
    # 提取最外层花括号
    lbrace = text.find("{")
    rbrace = text.rfind("}")
    if lbrace >= 0 and rbrace > lbrace:
        cand = text[lbrace : rbrace + 1]
        # 容错清理尾逗号
        cand = re.sub(r",\s*([}\]])", r"\1", cand)
        v = json.loads(cand)
        if isinstance(v, dict):
            return v
    raise ValueError("invalid JSON from LLM")


def _default_band(score: float, max_score: float, is_essay: bool) -> str:
    pct = (score / max_score) if max_score > 0 else 0.0
    if is_essay:
        if pct >= 0.82:
            return "一类文"
        if pct >= 0.68:
            return "二类文"
        if pct >= 0.52:
            return "三类文"
        return "四类文"
    if pct >= 0.82:
        return "优秀"
    if pct >= 0.66:
        return "良好"
    if pct >= 0.50:
        return "中等"
    return "待提升"


def _band_from_score(
    score: float,
    max_score: float,
    is_essay: bool,
    rubric: dict[str, Any] | None = None,
) -> str:
    """依据 rubric['essay_spec']['band_thresholds']（或默认比例阈值）确定与最终得分一致的档位。"""
    if is_essay and isinstance(rubric, dict):
        es = rubric.get("essay_spec")
        bt = es.get("band_thresholds") if isinstance(es, dict) else None
        if isinstance(bt, dict):
            lowers: dict[str, float] = {}
            for bname in ("一类文", "二类文", "三类文", "四类文"):
                val = bt.get(bname)
                if isinstance(val, (int, float)):
                    lowers[bname] = float(val)
                elif isinstance(val, (list, tuple)) and len(val) >= 1 and isinstance(val[0], (int, float)):
                    lowers[bname] = float(min(val[0], val[-1])) if len(val) >= 2 and isinstance(val[-1], (int, float)) else float(val[0])
                elif isinstance(val, str):
                    m_rng = re.search(r"(\d+(?:\.\d+)?)\s*[-–—~～至]\s*(\d+(?:\.\d+)?)", val)
                    if m_rng:
                        lowers[bname] = min(float(m_rng.group(1)), float(m_rng.group(2)))
                    else:
                        m_one = re.search(r"(\d+(?:\.\d+)?)", val)
                        if m_one:
                            lowers[bname] = float(m_one.group(1))
            if (
                "一类文" in lowers
                and "二类文" in lowers
                and "三类文" in lowers
                and lowers["一类文"] > lowers["二类文"] > lowers["三类文"]
            ):
                if score >= lowers["一类文"]:
                    return "一类文"
                if score >= lowers["二类文"]:
                    return "二类文"
                if score >= lowers["三类文"]:
                    return "三类文"
                return "四类文"
    return _default_band(score, max_score, is_essay)


def _round_half(x: float) -> float:
    return round(float(x) * 2.0) / 2.0


def _scale_dimensions_to_score(dims: list[dict[str, Any]], target_score: float) -> None:
    """当总分触发硬钳制（如大作文严重不足字数压分）时，按比例校准各维度分，确保分项之和等于总分。"""
    if not dims:
        return
    cur_sum = sum(d["score"] for d in dims)
    if cur_sum <= 0:
        return
    ratio = target_score / cur_sum
    for d in dims:
        d["score"] = max(0.0, min(d["max"], _round_half(d["score"] * ratio)))
    diff = _round_half(target_score - sum(d["score"] for d in dims))
    step = 0.5 if diff > 0 else -0.5
    guard = 0
    while abs(diff) >= 0.5 and guard < 100:
        guard += 1
        progressed = False
        order = sorted(
            range(len(dims)),
            key=lambda idx: (dims[idx]["max"] - dims[idx]["score"]) if step > 0 else dims[idx]["score"],
            reverse=True,
        )
        for idx in order:
            cand = _round_half(dims[idx]["score"] + step)
            if 0.0 <= cand <= dims[idx]["max"]:
                dims[idx]["score"] = cand
                diff = _round_half(target_score - sum(d["score"] for d in dims))
                progressed = True
                if abs(diff) < 0.5:
                    break
        if not progressed:
            break


def calibrate_report(
    raw_rep: dict[str, Any],
    prechecks: dict[str, Any],
    rubric: dict[str, Any] | None = None,
    prev_attempt: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """后处理核验：算术一致、区间钳制、档位严格对齐、命中率、提分差值、标答示范注入。"""
    max_score = float(prechecks["max_score"])
    is_essay = bool(prechecks["is_essay"])

    # 1. 清洗 point_hits
    raw_hits = raw_rep.get("point_hits") or []
    point_hits: list[dict[str, Any]] = []
    for i, p in enumerate(raw_hits):
        if not isinstance(p, dict):
            continue
        status = str(p.get("status") or "miss").strip().lower()
        if status not in ("hit", "partial", "miss"):
            status = "miss"
        weight = max(0.0, _round_half(float(p.get("weight") or 0)))
        earned = float(p.get("earned") or 0)
        if status == "hit" and earned <= 0 and weight > 0:
            earned = weight
        elif status == "partial" and weight > 0 and (earned <= 0 or earned >= weight):
            earned = _round_half(weight * 0.5)
        elif status == "miss":
            earned = 0.0
        earned = max(0.0, min(weight if weight > 0 else max_score, _round_half(earned)))
        point_hits.append({
            "id": str(p.get("id") or f"P{i+1}"),
            "category": str(p.get("category") or f"要点{i+1}").strip()[:28],
            "summary": str(p.get("summary") or "").strip()[:100],
            "status": status,
            "earned": earned,
            "weight": weight,
            "matched_keywords": [str(k).strip() for k in (p.get("matched_keywords") or []) if str(k).strip()][:6],
            "missing_keywords": [str(k).strip() for k in (p.get("missing_keywords") or []) if str(k).strip()][:6],
            "material_no": int(p.get("material_no") or 0),
            "source_quote": str(p.get("source_quote") or "").strip()[:140],
            "comment": str(p.get("comment") or "").strip()[:120],
        })

    # 2. 清洗 dimensions
    dims: list[dict[str, Any]] = []
    for d in (raw_rep.get("dimensions") or []):
        if not isinstance(d, dict):
            continue
        dmax = max(0.5, _round_half(float(d.get("max") or 0)))
        dsc = max(0.0, min(dmax, _round_half(float(d.get("score") or 0))))
        dims.append({
            "name": str(d.get("name") or "综合").strip()[:20],
            "score": dsc,
            "max": dmax,
            "comment": str(d.get("comment") or "").strip()[:120],
        })

    # 3. 核验总分：优先以维度总和或采分点总和为锚防止算术幻觉
    raw_score = float(raw_rep.get("score") or 0)
    if dims and abs(sum(d["max"] for d in dims) - max_score) <= 1.0:
        dim_sum = _round_half(sum(d["score"] for d in dims))
        if abs(raw_score - dim_sum) > 1.5:
            raw_score = dim_sum
    elif not is_essay and point_hits:
        w_sum = sum(p["weight"] for p in point_hits)
        e_sum = sum(p["earned"] for p in point_hits)
        fmt_max = float((prechecks.get("format_check") or {}).get("max_format_score") or 0)
        fmt_ded = float((prechecks.get("format_check") or {}).get("deduction") or 0)
        logic_w = max(0.0, max_score - w_sum - fmt_max)
        if w_sum > 0 and raw_score > e_sum + logic_w + (fmt_max - fmt_ded) + 1.0:
            raw_score = _round_half(e_sum + (fmt_max - fmt_ded) + logic_w * (e_sum / w_sum))

    pre_clamp_score = raw_score
    word_clamped = False

    # 硬性字数严重不足兜底上限（大作文 < 600字不允许进二类文/三类文）
    wc = prechecks["word_check"]
    if is_essay and wc.get("status") == "under_severe":
        cap = _round_half(max_score * 0.48)
        if raw_score > cap:
            raw_score = cap
            word_clamped = True

    score = max(0.0, min(max_score, _round_half(raw_score)))
    score_clamped = word_clamped or (score < _round_half(pre_clamp_score) - 0.5)

    # 4. 命中率
    hit_rate: float | None = None
    if point_hits:
        tot_w = sum(p["weight"] for p in point_hits)
        if tot_w > 0:
            hit_rate = round(sum(p["earned"] for p in point_hits) / tot_w, 3)
        else:
            hit_n = sum(1.0 if p["status"] == "hit" else (0.5 if p["status"] == "partial" else 0.0) for p in point_hits)
            hit_rate = round(hit_n / len(point_hits), 3)

    # 5. 档位与最终得分严格对齐（绝不允许出现 19/40 · 一类文 等高档低分矛盾）
    band = str(raw_rep.get("band") or "").strip()
    valid_bands = ("一类文", "二类文", "三类文", "四类文") if is_essay else ("优秀", "良好", "中等", "待提升")
    expected_band = _band_from_score(score, max_score, is_essay, rubric)
    if band not in valid_bands:
        band = expected_band
    elif is_essay:
        rank = {b: i for i, b in enumerate(valid_bands)}
        if score_clamped or rank[band] < rank[expected_band]:
            band = expected_band

    # 6. 钳制后若维度分之和与最终总分偏差明显，按比例校准各维度分以保持账面一致
    if dims:
        dim_sum = sum(d["score"] for d in dims)
        if abs(dim_sum - score) > 1.5 and (score_clamped or abs(sum(d["max"] for d in dims) - max_score) <= 1.0):
            _scale_dimensions_to_score(dims, score)
            if word_clamped:
                for d in dims:
                    if any(k in d["name"] for k in ("字数", "语言", "卷面")) and "字数" not in d["comment"]:
                        d["comment"] = (d["comment"] + "（因字数严重不足按实考压分）")[:120]

    # 7. 逐句批注清洗
    anns: list[dict[str, Any]] = []
    for a in (raw_rep.get("sentence_annotations") or [])[:16]:
        if not isinstance(a, dict):
            continue
        txt = str(a.get("text") or "").strip()
        if not txt:
            continue
        mk = str(a.get("mark") or "ok").strip().lower()
        if mk not in ("ok", "warn", "err"):
            mk = "ok"
        anns.append({
            "text": txt[:260],
            "mark": mk,
            "label": str(a.get("label") or ("踩点" if mk == "ok" else "待改进")).strip()[:16],
            "note": str(a.get("note") or "").strip()[:160],
            "point_id": str(a.get("point_id") or "").strip()[:12],
        })

    summary = str(raw_rep.get("summary") or "").strip()[:240]
    top_fixes = [str(x).strip()[:140] for x in (raw_rep.get("top_fixes") or []) if str(x).strip()][:4]

    # 触发大作文严重不足字数降档压分时，在总评与提分建议中清晰注明扣分原因
    if is_essay and wc.get("status") == "under_severe":
        wc_note = f"因字数严重不足（仅 {wc['char_count']} 字），按实考标准降档压分至 {score:g}/{max_score:g} 分（{band}）。"
        if "字数" not in summary:
            summary = (wc_note + summary)[:240]
        if not any("字数" in x for x in top_fixes):
            top_fixes = ([f"首要补足字数至要求区间（当前仅 {wc['char_count']} 字，严重不足触发直接降档压分）"] + top_fixes)[:4]

    upgraded = str(raw_rep.get("upgraded_answer") or "").strip()
    sample_answer = str((rubric or {}).get("sample_answer") or "").strip()

    score_delta: float | None = None
    prev_score: float | None = None
    if prev_attempt and prev_attempt.get("score") is not None:
        prev_score = float(prev_attempt["score"])
        score_delta = round(score - prev_score, 1)

    return {
        "version": 2,
        "qtype": prechecks["qtype"],
        "is_essay": is_essay,
        "score": score,
        "max_score": max_score,
        "pct": round(score * 100.0 / max_score, 1) if max_score > 0 else 0.0,
        "band": band,
        "hit_rate": hit_rate,
        "prev_score": prev_score,
        "score_delta": score_delta,
        "summary": summary,
        "word_check": wc,
        "format_check": prechecks["format_check"],
        "essay_structure": prechecks["essay_structure"],
        "dimensions": dims,
        "point_hits": point_hits,
        "sentence_annotations": anns,
        "upgraded_answer": upgraded,
        "sample_answer": sample_answer,
        "top_fixes": top_fixes,
    }


def render_report_markdown(rep: dict[str, Any]) -> str:
    """将结构化报告渲染为清晰可读文本，确保旧版小程序/Flutter 与历史记录完美兼容。"""
    lines: list[str] = []
    if rep.get("score") is not None and rep.get("max_score"):
        sc_str = f"{rep['score']:g}/{rep['max_score']:g} 分"
        delta_str = ""
        if rep.get("score_delta") is not None:
            d = rep["score_delta"]
            delta_str = f"（较上次 {'+' if d >= 0 else ''}{d:g} 分）"
        band_str = f" · {rep['band']}" if rep.get("band") else ""
        lines.append(f"【参考得分】{sc_str}{band_str}{delta_str}（AI 参照采分点估算，仅供参考）")
    if rep.get("summary"):
        lines.append(f"【综合总评】\n{rep['summary']}")

    wc = rep.get("word_check") or {}
    if wc.get("label"):
        lines.append(f"【字数核验】{wc['label']} — {wc.get('tip') or ''}")

    fc = rep.get("format_check") or {}
    if fc.get("applicable") and fc.get("checks"):
        f_items = "、".join(f"{c['item']}{'✓' if c['ok'] else '✗'}" for c in fc["checks"])
        lines.append(f"【公文格式（{fc.get('doc_type') or '公文'}）】{f_items}")

    hits = [p for p in (rep.get("point_hits") or []) if p["status"] == "hit"]
    parts = [p for p in (rep.get("point_hits") or []) if p["status"] == "partial"]
    misses = [p for p in (rep.get("point_hits") or []) if p["status"] == "miss"]
    if hits or parts:
        lines.append("【命中要点】")
        for p in hits + parts:
            tag = "全中" if p["status"] == "hit" else "部分"
            lines.append(f"- [{tag} {p['earned']:g}/{p['weight']:g}] {p['category']}：{p['summary']}（{p['comment']}）")
    if misses:
        lines.append("【遗漏要点】")
        for p in misses:
            src = f"｜材料{p['material_no']}：“{p['source_quote']}”" if p.get("source_quote") else ""
            lines.append(f"- [漏 {p['weight']:g}分] {p['category']}：{p['summary']}{src}")

    if rep.get("top_fixes"):
        lines.append("【提升建议】")
        for i, fix in enumerate(rep["top_fixes"], 1):
            lines.append(f"{i}. {fix}")

    if rep.get("upgraded_answer"):
        lines.append(f"【原稿升格示范】\n{rep['upgraded_answer']}")

    return "\n\n".join(lines)


def extract_topic_keywords(question_text: str, rubric: dict[str, Any] | None = None, report: dict[str, Any] | None = None) -> list[str]:
    """提取用于联动站内申论素材库的主题关键词。"""
    kws: list[str] = []
    if rubric and isinstance(rubric.get("topic_tags"), list):
        kws.extend(str(t).strip() for t in rubric["topic_tags"] if str(t).strip())
    if report:
        for p in (report.get("point_hits") or []):
            if p.get("status") == "miss" and p.get("category"):
                kws.append(str(p["category"]).strip())
    # 从题干引号里抓核心主题词兜底
    for m in re.findall(r"[“\"「]([^”\"」]{2,14})[”\"」]", question_text or ""):
        if "给定资料" not in m and "材料" not in m:
            kws.append(m.strip())
    seen: set[str] = set()
    out: list[str] = []
    for k in kws:
        if k and k not in seen and len(k) >= 2:
            seen.add(k)
            out.append(k)
    return out[:6]


async def grade_shenlun(
    *,
    question_text: str,
    material_text: str,
    reference_text: str,
    answer: str,
    qtype: str | None,
    rubric: dict[str, Any] | None = None,
    prev_attempt: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str]:
    """执行完整结构化批改，返回 (report_dict, markdown_result)。"""
    prechecks = run_prechecks(question_text, answer, qtype, rubric)
    mat_slice, used_refs = extract_relevant_materials(material_text, question_text, qtype, rubric)
    prechecks["material_refs_used"] = used_refs
    messages = build_grade_messages(
        question_text=question_text,
        material_slice=mat_slice,
        reference_text=reference_text,
        answer=answer,
        qtype=qtype,
        rubric=rubric,
        prechecks=prechecks,
        prev_attempt=prev_attempt,
    )
    is_essay = prechecks["is_essay"]
    raw = await llm.chat(
        messages,
        temperature=0.2,
        max_tokens=4800 if is_essay else 3200,
        think=False,
        timeout=75.0 if is_essay else 60.0,
    )
    parsed: dict[str, Any] | None = None
    try:
        parsed = parse_llm_json(raw)
    except Exception:
        parsed = _salvage_grade_json(raw)

    if parsed is not None:
        report = calibrate_report(parsed, prechecks, rubric=rubric, prev_attempt=prev_attempt)
        md = render_report_markdown(report)
        return report, md

    # 彻底无法解析为结构化报告时：仅保留纯文本评语，绝不写入假分数（避免污染统计与套卷估分）
    prev_score = (
        float(prev_attempt["score"])
        if prev_attempt and prev_attempt.get("score") is not None
        else None
    )
    fallback_rep = {
        "version": 2,
        "qtype": prechecks["qtype"],
        "is_essay": is_essay,
        "score": None,
        "max_score": None,
        "pct": None,
        "band": None,
        "hit_rate": None,
        "prev_score": prev_score,
        "score_delta": None,
        "summary": "模型未按结构化格式返回，已保留完整评语正文（本次不计入得分统计）。",
        "word_check": prechecks["word_check"],
        "format_check": prechecks["format_check"],
        "essay_structure": prechecks["essay_structure"],
        "dimensions": [],
        "point_hits": [],
        "sentence_annotations": [],
        "upgraded_answer": "",
        "sample_answer": str((rubric or {}).get("sample_answer") or "").strip(),
        "top_fixes": [],
        "fallback_raw": True,
    }
    return fallback_rep, (raw or "").strip()


async def check_essay_outline(
    *,
    question_text: str,
    material_text: str,
    reference_text: str,
    title: str,
    thesis: str,
    sub_theses: list[str],
    rubric: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """大作文「先审立意提纲，再写全文」5 秒防跑题速审。"""
    mat_slice, _ = extract_relevant_materials(material_text, question_text, "大作文", rubric, max_chars=5200)
    rubric_txt = _rubric_section_for_prompt(rubric, "大作文")
    sys_prompt = (
        "你是申论大作文阅卷组立意审定专家。考生动笔前提交了标题、总论点和分论点提纲，请你依据【给定资料原文】和【立意评分细则】做快速精准审定。\n"
        "仅输出合法 JSON 对象：\n"
        "{\n"
        '  "verdict": "准确深刻|基本切题|偏题风险|严重跑题",\n'
        '  "predicted_band": "一类文潜力|二类文稳妥|三类文风险|四类文预警",\n'
        '  "title_comment": "对标题的简评与1个升格拟题建议",\n'
        '  "thesis_comment": "总论点是否紧扣材料主旨、是否遗漏核心关键词",\n'
        '  "sub_theses_feedback": [\n'
        '    {"index": 1, "original": "考生分论点", "status": "ok|warn|err", "comment": "逻辑关系/材料契合度评价与修改建议"}\n'
        '  ],\n'
        '  "logic_structure": "评价各分论点之间是否并列/递进清晰、有无交叉重复",\n'
        '  "improved_outline": {\n'
        '    "title": "优化后标题",\n'
        '    "thesis": "优化后总论点",\n'
        '    "sub_theses": ["优化分论点1（含材料切入点）", "优化分论点2", "优化分论点3"]\n'
        '  },\n'
        '  "writing_tips": ["动笔前最需要注意的2~3条提醒"]\n'
        "}"
    )
    user_prompt = (
        f"【大作文题目】\n{question_text}\n\n"
        f"【立意细则】\n{rubric_txt}\n\n"
        f"【参考要点】\n{reference_text or '（无）'}\n\n"
        f"【给定资料】\n{mat_slice}\n\n"
        f"【考生提纲】\n标题：{title or '（未拟）'}\n总论点：{thesis}\n"
        f"分论点：\n" + "\n".join(f"{i+1}. {s}" for i, s in enumerate(sub_theses) if s.strip())
    )
    raw = await llm.chat(
        [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_prompt}],
        temperature=0.2,
        max_tokens=1600,
        think=False,
        timeout=45.0,
    )
    return parse_llm_json(raw)


def _extract_ocr_fallback_text(raw: str) -> str:
    """当 OCR 返回残缺 JSON 时安全提取正文文本，绝不把 `{"text": "...` 裸塞回作答框。"""
    cleaned = _strip_code_fence(raw)
    if not cleaned:
        return ""
    # 1. 优先匹配完整闭合的 "text": "..."（到下一个已知字段或结束括号）
    m_full = re.search(
        r'"text"\s*:\s*"([\s\S]*?)"\s*(?:,\s*"(?:uncertain_spans|neatness_score|neatness_note)"|\s*\})',
        cleaned,
    )
    if m_full:
        return _unescape_json_str(m_full.group(1)).strip()

    # 2. 匹配被截断在 "text" 值内部的场景
    m_trunc = re.search(r'"text"\s*:\s*"([\s\S]*)', cleaned)
    if m_trunc:
        body = m_trunc.group(1)
        # 裁掉尾部可能残留的半截后续 JSON 字段或孤立闭合符
        body = re.sub(
            r'"\s*,\s*"(?:uncertain_spans|neatness_score|neatness_note)[\s\S]*$',
            "",
            body,
        )
        if body.endswith("\\") and not body.endswith("\\\\"):
            body = body[:-1]
        body = re.sub(r'(?<!\\)["\s}]+$', "", body)
        return _unescape_json_str(body).strip()

    # 3. 以 { 开头但形似残缺 JSON（无合法 text 键）时剥离 JSON 外壳
    if cleaned.startswith("{"):
        stripped = re.sub(r'^\{+\s*(?:"[^"]*"\s*:\s*"?)?', "", cleaned)
        stripped = re.sub(r'"\s*,\s*"[a-zA-Z0-9_]+"\s*:[\s\S]*$', "", stripped)
        stripped = re.sub(r'["}\]\s]*$', "", stripped)
        return _unescape_json_str(stripped).strip()

    return cleaned.strip()


async def ocr_handwriting_images(images: list[tuple[str, str]]) -> dict[str, Any]:
    """识别 1~4 张手写申论方格纸照片，返回纯文本、疑似模糊字词与卷面简评。"""
    prompt = (
        "你是公务员申论手写答题纸高精度 OCR 识别助手。请将图片中的考生手写中文完整、逐字准确转写出来。\n"
        "严格要求：\n"
        "1. 保留自然段落换行、序号（如一、1.）与标点；忽略方格纸边框、题号印刷字与字数标记（如300字、500字）。\n"
        "2. 被划掉/涂改废除的字不要转写，只转写最终有效正文。\n"
        "3. 若个别字迹潦草难以 100% 确定，请在正文中填入最可能的汉字，并把该字词列入 `uncertain_spans` 提醒考生人工核对。\n"
        "4. 仅输出合法 JSON：\n"
        "{\n"
        '  "text": "完整转写正文",\n'
        '  "uncertain_spans": [{"word": "疑似难认词", "suggestion": "可能备选字/提示"}],\n'
        '  "neatness_score": 1到5整数,\n'
        '  "neatness_note": "20~50字手写卷面与涂改度简评（贴合申论阅卷卷面印象）"\n'
        "}"
    )
    content = llm.image_content(images, prompt)
    raw = await llm.chat(
        [{"role": "user", "content": content}],
        temperature=0.1,
        max_tokens=3600,
        think=False,
        timeout=60.0,
    )
    parsed: dict[str, Any] | None = None
    try:
        parsed = parse_llm_json(raw)
    except Exception:
        repaired = _repair_truncated_json(raw)
        if isinstance(repaired, dict) and str(repaired.get("text") or "").strip():
            parsed = repaired

    if parsed is not None:
        txt = str(parsed.get("text") or "").strip()
        spans = parsed.get("uncertain_spans") or []
        clean_spans = [
            {"word": str(s.get("word") or "")[:20], "suggestion": str(s.get("suggestion") or "")[:40]}
            for s in spans
            if isinstance(s, dict) and str(s.get("word") or "").strip()
        ][:12]
        return {
            "text": txt,
            "char_count": count_exam_chars(txt),
            "uncertain_spans": clean_spans,
            "neatness_score": max(1, min(5, int(parsed.get("neatness_score") or 3))),
            "neatness_note": str(parsed.get("neatness_note") or "").strip()[:120],
        }

    txt = _extract_ocr_fallback_text(raw)
    return {
        "text": txt,
        "char_count": count_exam_chars(txt),
        "uncertain_spans": [],
        "neatness_score": 3,
        "neatness_note": "已完成文字识别，建议提交前核对标点与专有名词。",
    }
