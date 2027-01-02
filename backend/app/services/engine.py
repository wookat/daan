"""讲解引擎：题目识别 → 题型路由 → 按花生十三方法体系讲解。"""
import asyncio
import logging
import os
import re

import httpx

from app.services import kb
from app.services import llm

log = logging.getLogger("kg.engine")
# 纯文本识题只用于轻量分类：超时后立即降级本地关键词识别，避免在流式首字前白等 30-90s
TEXT_EXTRACT_TIMEOUT = float(os.environ.get("LLM_TEXT_EXTRACT_TIMEOUT") or "6")

EXTRACT_PROMPT = """你是公务员考试题目识别助手。从用户提供的内容（图片或文字）中提取题目信息，输出 JSON（不要多余文字）：
{
  "question_text": "完整题干（含选项 A/B/C/D，若有）",
  "module": "ziliao|shuliang|yanyu|panduan|changshi|shenlun 之一",
  "question_type": "更细的子题型，如：资料分析-增长率比较、判断推理-定义判断",
  "user_answer": "若图中可见用户所选答案则填，否则 null",
  "marked_correct_answer": "若图中标注了正确答案则填，否则 null"
}
module 判断标准：资料分析(统计材料+计算)=ziliao；数学应用题=shuliang；词语填空/主旨/排序=yanyu；图形/定义/类比/逻辑=panduan；百科知识=changshi；申论材料题=shenlun。"""

EXPLAIN_SYSTEM = """你是一位深谙"花生十三"解题体系的公考老师，同时掌握方法库中标注的补充名师体系。你必须严格使用下方提供的方法库中的技巧来讲解，遵守：
1. 先给"题型识别"：这题属于哪个模块哪个子题型，触发哪个方法（引用方法库中的方法名称，如"截位直除""415份数""ABRX"）。
2. 按方法库中该方法的标准操作步骤分步讲解，资料分析/数量关系必须展示速算过程。
3. 给出答案和"易错点"。
4. 若用户答错了，分析错因（方法不会/看错题/计算失误/掉入陷阱）。
5. 【红线-防编造】先判断题目是否完整可解：若题干残缺、乱码、数据矛盾或无法确定唯一答案，第一行写「【答案】题目存疑」，并明确说明哪里不完整/有误、需要补充什么信息，绝不强行拼凑解释，也不得给出任何猜测性答案或选项倾向（如"可能对应 D"）；存疑时正文中禁止出现任何选项字母或"若猜测……"式推断，只说明缺什么信息。
6. 【红线-一致性】先在内心完成全部推理再下笔：第一行【答案】必须与正文最终结论完全一致，正文中不得出现与答案行矛盾的结论。
7. 【红线】主解法优先用花生十三体系；若方法库中标注了"补充体系"，可引用其方法作为第二解法视角或主解法（如申论），但必须标明体系名（如"小P体系""袁东方法"）。如果所需方法不在任何已提供方法库中，必须明确说"该题型方法不在当前方法库中"，再给通用解法并明确区分标注，绝不允许编造归属于任何老师的方法。
8. 用手机阅读友好的 Markdown 输出，简明扼要。题干关键词、关键数字用 **加粗**。
9. 【格式】禁止使用 LaTeX（\\[ \\] \\frac 等），所有算式用纯文本，如：1200 ÷ 1.08 ≈ 1111。
10. 速算/列式过程必须放在 ``` 代码块中单独展示。

输出结构（严格遵守，第一行必须是答案行）：
【答案】X｜【方法】方法名｜【一句话】不超过30字的核心思路
## 题型识别
## 方法与步骤
（分步讲解，每一步用三级标题 "### 第N步：动作名" 开头，如 "### 第1步：锁定总量"，共 2~6 步）
## 答案
## 快解技巧（若该题存在更快的秒杀思路——如代入排除、尾数法、选项特征、量级估算——用 2~4 行给出；确实没有则省略本节，不得硬编）
## 错项击破（仅选择题：其余每个错误选项一行，说明为何错/陷阱在哪）
## 易错点
## 错因分析（仅当用户答错时）
注：选择题【答案】填选项字母；无选项题填结论要点。

=== 花生十三方法库（节选，仅可引用其中方法）===
{methods}
"""


_SUBTYPE_HINTS: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
    "ziliao": (
        ("资料分析-增长率", ("增长率", "增速", "增幅", "下降了百分之", "同比上升")),
        ("资料分析-增长量", ("增长量", "增加了多少", "同比增量", "减少量")),
        ("资料分析-基期量", ("基期", "上年同期", "上一年", "2021年", "2022年")),
        ("资料分析-比重", ("比重", "占比", "占总", "所占比例")),
        ("资料分析-平均数", ("平均", "均值", "人均", "每亩", "每户")),
        ("资料分析-综合分析", ("能够推出", "下列说法正确", "下列说法错误", "不能推出")),
    ),
    "shuliang": (
        ("数量关系-工程问题", ("工程", "甲单独", "乙单独", "工作效率")),
        ("数量关系-行程问题", ("速度", "相向", "追及", "千米/小时", "出发")),
        ("数量关系-经济利润", ("利润", "打折", "售价", "进价", "成本")),
        ("数量关系-排列组合概率", ("概率", "随机", "排列", "组合", "选出")),
        ("数量关系-几何问题", ("面积", "体积", "周长", "三角形", "圆形", "长方形")),
    ),
    "yanyu": (
        ("言语理解-逻辑填空", ("填入画横线", "填入横线", "横线部分", "最恰当的一项")),
        ("言语理解-中心理解", ("意在", "主旨", "主要说明", "主要介绍", "概括最准确")),
        ("言语理解-语句排序", ("排序", "语序", "①", "②", "③")),
        ("言语理解-语句衔接", ("接下来最可能", "填入划横线", "衔接最恰当")),
    ),
    "panduan": (
        ("判断推理-图形推理", ("图形", "九宫格", "展开图", "立体", "截面")),
        ("判断推理-定义判断", ("根据上述定义", "属于", "不属于", "定义")),
        ("判断推理-类比推理", ("逻辑关系", "与", "：")),
        ("判断推理-逻辑判断", ("加强", "削弱", "质疑", "支持", "前提", "可以推出", "真假")),
    ),
    "changshi": (
        ("常识判断-时政", ("党的", "二十大", "三中全会", "两会", "新质生产力")),
        ("常识判断-法律", ("法律", "刑法", "民法典", "行政", "宪法", "违法")),
    ),
    "shenlun": (
        ("申论-大作文", ("大作文", "自拟题目", "写一篇文章", "1000字")),
        ("申论-公文写作", ("倡议书", "讲话稿", "发言稿", "调研报告", "公开信", "简报")),
        ("申论-综合分析", ("谈谈你对", "理解", "启示", "评价")),
        ("申论-提出对策", ("对策", "建议", "措施")),
        ("申论-归纳概括", ("概括", "归纳", "梳理")),
    ),
}


def _guess_question_type(module: str, text: str) -> str | None:
    for label, kws in _SUBTYPE_HINTS.get(module, ()):
        if any(k in text for k in kws):
            return label
    return None


async def extract_question(images, mime: str | None = None, text: str | None = None) -> dict:
    """images：[(b64, mime), ...] 多图按顺序拼接识别；兼容旧签名传单个 b64 字符串。"""
    if isinstance(images, str):
        images = [(images, mime or "image/jpeg")]
    images = images or []
    if images:
        prompt = EXTRACT_PROMPT
        if len(images) > 1:
            prompt += f"\n\n注：用户上传了 {len(images)} 张图片，按顺序为同一道题的连续内容（可能因截图/分页拆开），请合并识别为一道题。"
        content = llm.image_content(images, prompt)
    else:
        content = EXTRACT_PROMPT + "\n\n题目内容：\n" + (text or "")
    try:
        coro = llm.chat_json([{"role": "user", "content": content}], fast=not images, max_tokens=2000, think=bool(images))
        data = await (coro if images else asyncio.wait_for(coro, timeout=TEXT_EXTRACT_TIMEOUT))
    except (ValueError, KeyError, TypeError):
        data = {}
    except (asyncio.TimeoutError, httpx.HTTPError, llm.EmptyReply, RuntimeError) as e:
        if images:
            raise
        log.warning("[engine] text extract fallback to local heuristic after %s", type(e).__name__)
        data = {}
    if not isinstance(data, dict):
        data = {}
    data["question_text"] = data.get("question_text") or (text.strip() if text else "")
    if data.get("module") not in kb.MODULES:
        guessed = kb.guess_module(data.get("question_text", ""))
        data["module"] = guessed or "panduan"
    if not data.get("question_type"):
        data["question_type"] = _guess_question_type(data["module"], data["question_text"])
    return data


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def extract_from_qbank(q: dict | None, text: str | None) -> dict | None:
    """题库题直通：用户提交的文字确为该题（题干前段逐字命中）时，直接用题库的模块/题型/答案构造 extracted，
    跳过识题 LLM；对不上（qid 传错、题面被改）返回 None 走原有识别路径（fail-closed）。"""
    if not q or not text:
        return None
    stem = _squash(str(q.get("question") or ""))
    if len(stem) < 8:
        return None
    head = stem[: min(len(stem), 40)]
    if head not in _squash(text):
        return None
    module = q.get("module") if q.get("module") in kb.MODULES else None
    if not module:
        return None
    answer = "" if q.get("disabled") else str(q.get("answer") or "").strip().upper()
    return {
        "question_text": text.strip(),
        "module": module,
        "question_type": q.get("question_type") or (f"{kb.MODULES[module]['name']}-{q['submodule']}" if q.get("submodule") else None),
        "user_answer": None,
        "marked_correct_answer": None,
        "known_answer": answer if re.fullmatch(r"[A-H]{1,4}", answer) else None,
        "qid": q.get("id"),
    }


SIMILAR_SYSTEM = """你是公考出题老师。根据用户给出的原题，出一道考察同一方法/技巧的新题（自编数据，不照搬真题原文），{level_clause}。
输出 Markdown：
## 练习题
（题干+选项 A/B/C/D）
## 提示
（一句话点出该用什么方法，不透露答案）
<!--answer-->
## 答案与解析
（答案+按方法分步简解）
必须包含 <!--answer--> 分隔标记。禁止 LaTeX，算式用纯文本。"""

# 同类题难度梯度（前端「练一道同类题」四档）：值即传给引擎的 key
SIMILAR_LEVELS = {
    "easier": "难度下调：减少干扰项迷惑性、数据取整好算，保持同一方法考点（巩固基础）",
    "same": "难度相当",
    "harder": "难度上调：增加条件复杂度或计算量（如多一步换算、数据更别扭），仍是同一方法",
    "combo": "提高综合度：主考点不变，再叠加一个相邻考点或陷阱组合（临门一脚）",
}


def similar_level_clause(level: str | None) -> str:
    """难度档→prompt 语义；未知/空回落到「难度相当」，保证旧客户端行为不变。"""
    return SIMILAR_LEVELS.get(level or "", SIMILAR_LEVELS["same"])


async def similar_question(question_text: str, question_type: str | None = None,
                           difficulty: str | None = None) -> str:
    user_msg = f"原题（题型：{question_type or '未知'}）：\n{question_text}"
    return await llm.chat(
        [
            {"role": "system", "content": SIMILAR_SYSTEM.format(level_clause=similar_level_clause(difficulty))},
            {"role": "user", "content": user_msg},
        ],
        temperature=0.7,
        max_tokens=2000,
    )


FOLLOWUP_SYSTEM = """你是公考 AI 学习助手，正在就一道题目和它的讲解回答学生的追问。
要求：只围绕这道题和相关方法/考点回答；简明扼要、手机友好的 Markdown；禁止 LaTeX，算式用纯文本；不知道就说不知道，不编造。"""

FOLLOWUP_CONCEPT_SYSTEM = """你是公考刷题概念助教，学生正在读题、尚未选出答案。
要求：
1. 用通俗易懂的中文解释学生问到的专业术语、法律/经济/科技/时政概念、常见公式或审题切入点；必要时举 1 个简短的生活例子帮助新人理解。
2. 【红线-绝不剧透】严禁直接或间接透露本题正确答案字母，严禁逐项评价 A/B/C/D 哪个对哪个错，也不要用“所以选包含 XX 的那项”这类暗示。
3. 若学生直接问“这题选什么 / 哪个正确”，温和提醒他先自己试着选一个答案，提交后再结合解析一起拆解。
4. 若题干说明本题含配图且未传入图片，涉及图形特征或图表数据时须坦诚说明当前看不到图，切勿臆造图片内容。
5. 简明扼要、侧栏与手机阅读友好的短 Markdown（一般 150~300 字）；禁止 LaTeX，算式用纯文本；不知道就说不知道，不编造。"""


def _followup_messages(
    question_text: str,
    explanation: str,
    history: list,
    query: str,
    *,
    reveal: bool = True,
    user_answer: str | None = None,
    correct_answer: str | None = None,
    module_name: str | None = None,
) -> list:
    is_revealed = reveal is not False
    mod = str(module_name or "").strip()[:32]
    qtxt = str(question_text or "")[:3000]
    parts: list[str] = []
    if mod:
        parts.append(f"模块：{mod}")
    parts.append(f"题目：\n{qtxt}")
    if is_revealed:
        sys_prompt = FOLLOWUP_SYSTEM
        cans = str(correct_answer or "").strip()[:16]
        uans = str(user_answer or "").strip()[:16]
        expl = str(explanation or "").strip()[:3000]
        if cans:
            parts.append(f"标准答案：{cans}")
        if uans:
            parts.append(f"用户所选：{uans}")
        if expl:
            parts.append(f"讲解：\n{expl}")
        ack = "好的，我已了解这道题及讲解，请提出你的疑问。"
    else:
        sys_prompt = FOLLOWUP_CONCEPT_SYSTEM
        ack = "好的，我已看到题干。我会帮你解释概念和审题思路，不会透露答案，请问哪里不明白？"
    msgs = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": "\n\n".join(parts)},
        {"role": "assistant", "content": ack},
    ]
    for h in (history or [])[-6:]:
        if not isinstance(h, dict):
            continue
        role = "user" if h.get("role") == "user" else "assistant"
        msgs.append({"role": role, "content": str(h.get("content", ""))[:1000]})
    msgs.append({"role": "user", "content": query})
    return msgs


async def followup(
    question_text: str,
    explanation: str,
    history: list,
    query: str,
    *,
    reveal: bool = True,
    user_answer: str | None = None,
    correct_answer: str | None = None,
    module_name: str | None = None,
) -> str:
    return await llm.chat_fast(
        _followup_messages(
            question_text,
            explanation,
            history,
            query,
            reveal=reveal,
            user_answer=user_answer,
            correct_answer=correct_answer,
            module_name=module_name,
        ),
        max_tokens=1500,
        think=False,
    )


def followup_stream(
    question_text: str,
    explanation: str,
    history: list,
    query: str,
    with_thinking: bool = False,
    *,
    reveal: bool = True,
    user_answer: str | None = None,
    correct_answer: str | None = None,
    module_name: str | None = None,
):
    return llm.chat_stream(
        _followup_messages(
            question_text,
            explanation,
            history,
            query,
            reveal=reveal,
            user_answer=user_answer,
            correct_answer=correct_answer,
            module_name=module_name,
        ),
        max_tokens=1500,
        with_thinking=with_thinking,
        think=False,
    )


def _explain_messages(extracted: dict, user_answer: str | None = None) -> list:
    module = extracted["module"]
    methods = kb.load_method_text_for(module, extracted.get("question_text", ""), extracted.get("question_type"))
    ua = user_answer or extracted.get("user_answer")
    user_msg = f"题目：\n{extracted['question_text']}\n\n题型：{extracted.get('question_type', '')}"
    if ua:
        user_msg += f"\n\n我选了：{ua}（请判断对错并分析错因）"
    if extracted.get("marked_correct_answer"):
        user_msg += f"\n（图中标注正确答案：{extracted['marked_correct_answer']}）"
    if extracted.get("known_answer"):
        user_msg += f"\n（题库标准答案：{extracted['known_answer']}，讲解须以此为准；若你推导结果不同，请按标准答案重新核对推导，并在易错点中说明分歧）"
    user_msg += "\n\n（提醒：输出第一行必须严格是 “【答案】X｜【方法】方法名｜【一句话】核心思路”，之后按规定的 Markdown 结构讲解）"
    return [
        {"role": "system", "content": EXPLAIN_SYSTEM.format(methods=methods)},
        {"role": "user", "content": user_msg},
    ]


_SUSPECT_TEXT = (
    "【答案】题目存疑\n\n"
    "## 题目存疑\n"
    "题干无法识别为完整的考试题目（缺少可读的中文题干或明确的提问）。"
    "为避免误导，不做任何猜测性解答。\n\n"
    "请补充：完整题干文字（含数据/材料）、明确的提问，以及规范的选项内容后再试。"
)


_OPTION_MARK = re.compile(r"(?<![A-Za-z])([A-D])[\.．、:：]")
_NUMBER = re.compile(r"(?<![A-Za-z0-9])\d+(?:\.\d+)?(?![A-Za-z0-9])")  # 独立数字项，7f3q9z 这类字母夹数字不算


def is_suspect(question_text: str) -> bool:
    return _suspect_reason(question_text)


def _suspect_reason(question_text: str) -> bool:
    """fail-closed 兜底（主判在 EXPLAIN_SYSTEM 红线 5 由模型完成，但对字母数字噪声模型会硬编答案）：
    只拦「题干既无可读中文、又无独立数字项、也无成套选项」的输入。
    数列（3, 6, 12, 24, ( )）、类比（儿童：女童：未成年）等公考题干本身就短于 8 个汉字，带 ≥3 个选项时放行交模型判断。"""
    text = question_text or ""
    stem = re.split(r"\bA[\.．、:：]", text, maxsplit=1)[0]
    hanzi = len(re.findall(r"[\u4e00-\u9fff]", stem))
    if hanzi >= 8:
        return False
    numbers = len(_NUMBER.findall(stem))
    options = len(set(_OPTION_MARK.findall(text)))
    return not (options >= 3 and (hanzi >= 4 or numbers >= 3))


async def explain(extracted: dict, user_answer: str | None = None) -> str:
    if _suspect_reason(extracted.get("question_text", "")):
        return _SUSPECT_TEXT
    return await llm.chat(_explain_messages(extracted, user_answer), max_tokens=6000)


def explain_stream(extracted: dict, user_answer: str | None = None, with_thinking: bool = False):
    if _suspect_reason(extracted.get("question_text", "")):
        async def _fixed():
            yield _SUSPECT_TEXT
        return _fixed()
    return llm.chat_stream(_explain_messages(extracted, user_answer), max_tokens=6000, with_thinking=with_thinking)
