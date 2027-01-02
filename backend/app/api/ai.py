"""AI 能力面：拍照/文字解析、追问、教练建议、错题分析（LLM 调用统一友好降级）。"""
import asyncio
import base64
import json
import time

from fastapi import APIRouter, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from app import db
from app.services import engine
from app.services import kb
from app.services import llm
from app.services import sse
from app.db.analytics import record_llm
from app.api.deps import cache_key, check_access, friendly_ai_err, rl

router = APIRouter()

# 推理模型 reasoning 阶段向客户端发进度心跳的最小间隔（秒）
THINKING_TICK_SEC = sse.THINKING_TICK_SEC

# 错题分析同 uid 飞行中合并：同一 uid 并发到达的请求共用一次 LLM 调用，结束即移除（成功/失败都不缓存）
_ANALYSIS_INFLIGHT: dict[str, asyncio.Future] = {}

MAX_IMAGES = 4
MAX_IMAGE_BYTES = 8 * 1024 * 1024


async def _collect_images(
    files: list[UploadFile] | None, images_b64: str | None
) -> list[tuple[str, str]]:
    """收齐识题图片：multipart 可重复传 'image' 字段（H5 多选），
    images_b64 为 JSON [{data,mime}]（小程序多图/无 File 对象的重做路径）。
    返回 [(b64, mime), ...]，最多 MAX_IMAGES 张。"""
    imgs: list[tuple[str, str]] = []
    for f in files or []:
        raw = await f.read()
        if len(raw) > MAX_IMAGE_BYTES:
            raise HTTPException(400, "单张图片过大（限 8MB）")
        imgs.append((base64.b64encode(raw).decode(), f.content_type or "image/jpeg"))
        if len(imgs) >= MAX_IMAGES:
            return imgs
    if images_b64:
        try:
            extra = json.loads(images_b64)
        except ValueError:
            extra = None
        if isinstance(extra, list):
            for item in extra:
                if len(imgs) >= MAX_IMAGES:
                    break
                if not isinstance(item, dict):
                    continue
                b64 = str(item.get("data") or "")
                if b64.startswith("data:"):
                    b64 = b64.split(",", 1)[-1]
                mime = str(item.get("mime") or "image/jpeg")[:32]
                if b64:
                    if len(b64) * 3 // 4 > MAX_IMAGE_BYTES:
                        raise HTTPException(400, "单张图片超过 8MB，请压缩后重试")
                    imgs.append((b64, mime))
    return imgs


async def _shared_mistake_analysis(uid: str, prompt: str) -> str:
    fut = _ANALYSIS_INFLIGHT.get(uid)
    if fut is None:
        fut = asyncio.ensure_future(llm.chat([{"role": "user", "content": prompt}], temperature=0.4, max_tokens=900))
        _ANALYSIS_INFLIGHT[uid] = fut
        fut.add_done_callback(lambda _f: _ANALYSIS_INFLIGHT.pop(uid, None))
    return await asyncio.shield(fut)


def _cache_matches_qid(hit: dict | None, question_id: int | None) -> bool:
    """当请求明确携带 question_id > 0 时，前置裸缓存（qid 为空或与目标 qid 不一致）不得直接命中，
    以确保走题库 _linked() 并施加 known_answer 约束。"""
    if not hit:
        return False
    if question_id and question_id > 0:
        return hit.get("qid") == question_id
    return True


def _linked_qbank(imgs: list, text: str | None, question_id: int | None) -> dict | None:
    if imgs or not text or not question_id or question_id <= 0:
        return None
    rows = db.questions_by_ids([question_id])
    return engine.extract_from_qbank(rows[0] if rows else None, text)


@router.post("/api/explain")
async def api_explain(
    request: Request,
    image: list[UploadFile] | None = File(None),
    text: str | None = Form(None),
    user_answer: str | None = Form(None),
    question_id: int | None = Form(None),
    images_b64: str | None = Form(None),
    x_access_code: str | None = Header(None),
):
    check_access(x_access_code)
    rl(request, "ai_explain", 20, 300)
    imgs = await _collect_images(image, images_b64)
    if not imgs and not text:
        raise HTTPException(400, "需要图片或题目文字")
    pre_hit = None
    if text and not imgs:
        raw_key = cache_key(text, user_answer)
        pre_hit = await run_in_threadpool(db.get_explain_cache, raw_key)
        if pre_hit and _cache_matches_qid(pre_hit, question_id):
            record_llm("feat:explain_cache", None, True, 0, False, False)
            return {
                "module": pre_hit.get("module"),
                "module_name": kb.MODULES.get(pre_hit.get("module") or "", {}).get("name"),
                "question_type": pre_hit.get("question_type"),
                "question_text": pre_hit.get("question_text"),
                "user_answer": pre_hit.get("user_answer") or user_answer,
                "explain_key": raw_key,
                "cached": True,
                "qid": _cached_qid(pre_hit, question_id),
                "explanation": pre_hit["explanation"],
            }
    try:
        extracted = await run_in_threadpool(_linked_qbank, imgs, text, question_id)
        if extracted is None and pre_hit and pre_hit.get("qid"):
            # 传入了无效/错配的 question_id（题库未命中）但前置缓存本身已有权威 qid，直接复用缓存
            record_llm("feat:explain_cache", None, True, 0, False, False)
            return {
                "module": pre_hit.get("module"),
                "module_name": kb.MODULES.get(pre_hit.get("module") or "", {}).get("name"),
                "question_type": pre_hit.get("question_type"),
                "question_text": pre_hit.get("question_text"),
                "user_answer": pre_hit.get("user_answer") or user_answer,
                "explain_key": cache_key(text, user_answer),
                "cached": True,
                "qid": _cached_qid(pre_hit, question_id),
                "explanation": pre_hit["explanation"],
            }
        if extracted is None:
            extracted = await engine.extract_question(imgs, None, text)
        ua = user_answer or extracted.get("user_answer")
        key = cache_key(extracted.get("question_text"), ua)
        raw_key = cache_key(text, ua) if text else None
        cached = await run_in_threadpool(_explain_cached, key, raw_key)
        if cached and extracted.get("qid") and cached.get("qid") != extracted.get("qid"):
            cached = None
        if cached:
            record_llm("feat:explain_cache", None, True, 0, bool(imgs), False)
            explanation = cached["explanation"]
        else:
            record_llm("feat:explain_gen", None, True, 0, bool(imgs), False)
            explanation = await engine.explain(extracted, user_answer)
    except Exception as e:
        raise HTTPException(502, f"解析失败：{friendly_ai_err(e)}") from e
    suspect = engine.is_suspect(extracted.get("question_text", ""))
    meta = {
        "module": None if suspect else extracted.get("module"),
        "module_name": None if suspect else kb.MODULES.get(extracted.get("module") or "", {}).get("name"),
        "question_type": None if suspect else extracted.get("question_type"),
        "question_text": extracted.get("question_text"),
        "user_answer": ua,
        "explain_key": key,
        "cached": bool(cached),
        "qid": extracted.get("qid"),
    }
    if not cached and not suspect:
        await run_in_threadpool(_save_explain, key, raw_key, meta, explanation)
    return {**meta, "explanation": explanation}


def _explain_cached(key: str, raw_key: str | None) -> dict | None:
    return db.get_explain_cache(key) or (db.get_explain_cache(raw_key) if raw_key else None)


def _save_explain(key: str, raw_key: str | None, meta: dict, explanation: str) -> None:
    db.save_explain_cache(key, meta, explanation)
    if raw_key and raw_key != key:
        db.save_explain_cache(raw_key, meta, explanation)


def _cached_qid(hit: dict, question_id: int | None) -> int | None:
    """缓存命中时的题号：落库的 qid 优先，其次请求带的深链 qid；都没有回 None（客户端保留本地值）。"""
    q = hit.get("qid")
    if isinstance(q, int) and q > 0:
        return q
    if isinstance(question_id, int) and question_id > 0:
        return question_id
    return None


@router.post("/api/explain/stream")
async def api_explain_stream(
    request: Request,
    image: list[UploadFile] | None = File(None),
    text: str | None = Form(None),
    user_answer: str | None = Form(None),
    question_id: int | None = Form(None),
    images_b64: str | None = Form(None),
    x_access_code: str | None = Header(None),
):
    check_access(x_access_code)
    rl(request, "ai_explain", 20, 300)
    imgs = await _collect_images(image, images_b64)
    if not imgs and not text:
        raise HTTPException(400, "需要图片或题目文字")

    def _linked() -> dict | None:
        return _linked_qbank(imgs, text, question_id)

    async def gen():
        try:
            pre_hit = None
            pre_rk = None
            if text and not imgs:
                pre_rk = cache_key(text, user_answer)
                pre_hit = await run_in_threadpool(db.get_explain_cache, pre_rk)
                if pre_hit and _cache_matches_qid(pre_hit, question_id):
                    record_llm("feat:explain_cache", None, True, 0, False, True)
                    meta0 = {
                        "module": pre_hit.get("module"),
                        "module_name": kb.MODULES.get(pre_hit.get("module") or "", {}).get("name"),
                        "question_type": pre_hit.get("question_type"),
                        "question_text": pre_hit.get("question_text"),
                        "user_answer": pre_hit.get("user_answer") or user_answer,
                        "explain_key": pre_rk,
                        "cached": True,
                        "qid": _cached_qid(pre_hit, question_id),
                    }
                    yield "event: meta\ndata: " + json.dumps(meta0, ensure_ascii=False) + "\n\n"
                    yield "data: " + json.dumps({"d": pre_hit["explanation"]}, ensure_ascii=False) + "\n\n"
                    yield "event: done\ndata: {}\n\n"
                    return
            extracted = await run_in_threadpool(_linked)
            if extracted is None and pre_hit and pre_hit.get("qid"):
                record_llm("feat:explain_cache", None, True, 0, False, True)
                meta0 = {
                    "module": pre_hit.get("module"),
                    "module_name": kb.MODULES.get(pre_hit.get("module") or "", {}).get("name"),
                    "question_type": pre_hit.get("question_type"),
                    "question_text": pre_hit.get("question_text"),
                    "user_answer": pre_hit.get("user_answer") or user_answer,
                    "explain_key": pre_rk,
                    "cached": True,
                    "qid": _cached_qid(pre_hit, question_id),
                }
                yield "event: meta\ndata: " + json.dumps(meta0, ensure_ascii=False) + "\n\n"
                yield "data: " + json.dumps({"d": pre_hit["explanation"]}, ensure_ascii=False) + "\n\n"
                yield "event: done\ndata: {}\n\n"
                return
            if extracted is None:
                ex_box: list[dict] = []
                async for ping in sse.pump_keepalive(engine.extract_question(imgs, None, text), ex_box):
                    yield ping
                extracted = ex_box[0]
            ua = user_answer or extracted.get("user_answer")
            key = cache_key(extracted.get("question_text"), ua)
            raw_key = cache_key(text, ua) if text else None
            cached = await run_in_threadpool(_explain_cached, key, raw_key)
            if cached and extracted.get("qid") and cached.get("qid") != extracted.get("qid"):
                cached = None
            suspect = engine.is_suspect(extracted.get("question_text", ""))
            meta = {
                "module": None if suspect else extracted.get("module"),
                "module_name": None if suspect else kb.MODULES.get(extracted.get("module") or "", {}).get("name"),
                "question_type": None if suspect else extracted.get("question_type"),
                "question_text": extracted.get("question_text"),
                "user_answer": ua,
                "explain_key": key,
                "cached": bool(cached),
                "qid": extracted.get("qid"),
            }
            yield "event: meta\ndata: " + json.dumps(meta, ensure_ascii=False) + "\n\n"
            if cached:
                record_llm("feat:explain_cache", None, True, 0, bool(imgs), True)
                yield "data: " + json.dumps({"d": cached["explanation"]}, ensure_ascii=False) + "\n\n"
            else:
                record_llm("feat:explain_gen", None, True, 0, bool(imgs), True)
                parts: list[str] = []
                async for line in sse.relay(
                    engine.explain_stream(extracted, user_answer, with_thinking=True), parts, THINKING_TICK_SEC
                ):
                    yield line
                full = "".join(parts)
                if full.strip() and not suspect:
                    await run_in_threadpool(_save_explain, key, raw_key, meta, full)
            yield "event: done\ndata: {}\n\n"
        except Exception as e:
            yield "event: error\ndata: " + json.dumps({"message": friendly_ai_err(e)}, ensure_ascii=False) + "\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/api/ask/sessions")
def api_ask_sessions_list(uid: str = ""):
    uid = uid.strip()[:64]
    if not uid:
        raise HTTPException(400, "缺少 uid")
    return {"items": db.list_ask_sessions(uid)}


@router.post("/api/ask/sessions")
def api_ask_sessions_save(body: dict, request: Request):
    uid = str(body.get("uid") or "").strip()[:64]
    if not uid:
        raise HTTPException(400, "缺少 uid")
    rl(request, "asksess", 60, 3600, uid)
    sid = body.get("sid")
    ts = body.get("ts")
    if not isinstance(sid, int) or isinstance(sid, bool) or sid <= 0:
        raise HTTPException(400, "无效的会话")
    if not isinstance(ts, int) or isinstance(ts, bool) or ts <= 0:
        raise HTTPException(400, "无效的会话")
    title = str(body.get("title") or "").strip()[:60] or "问答会话"
    n = body.get("n")
    if isinstance(n, bool) or not isinstance(n, int) or not (1 <= n <= 50):
        raise HTTPException(400, "无效的会话")
    items = body.get("items")
    if not isinstance(items, list) or not items or len(items) > 50 or not all(isinstance(x, dict) for x in items):
        raise HTTPException(400, "无效的会话")
    items_json = json.dumps(items, ensure_ascii=False)
    if len(items_json) > 200_000:
        raise HTTPException(400, "会话过大")
    db.save_ask_session(uid, sid, ts, title, n, items_json)
    return {"ok": True}


@router.delete("/api/ask/sessions/{sid}")
def api_ask_sessions_delete(sid: int, uid: str = ""):
    uid = uid.strip()[:64]
    if not uid:
        raise HTTPException(400, "缺少 uid")
    db.delete_ask_session(uid, sid)
    return {"ok": True}


@router.post("/api/ask/cur")
def api_ask_cur_save(body: dict, request: Request):
    uid = str(body.get("uid") or "").strip()[:64]
    if not uid:
        raise HTTPException(400, "缺少 uid")
    rl(request, "askcur", 120, 3600, uid)
    items = body.get("items")
    if not isinstance(items, list) or len(items) > 50 or not all(isinstance(x, dict) for x in items):
        raise HTTPException(400, "无效的会话")
    if not items:
        db.clear_ask_cur(uid)
        return {"ok": True}
    sid = body.get("sid")
    if sid is None:
        sid = 0
    if isinstance(sid, bool) or not isinstance(sid, int) or sid < 0:
        raise HTTPException(400, "无效的会话")
    ts = body.get("ts")
    if isinstance(ts, bool) or not isinstance(ts, int) or ts <= 0:
        raise HTTPException(400, "无效的会话")
    items_json = json.dumps(items, ensure_ascii=False)
    if len(items_json) > 200_000:
        raise HTTPException(400, "会话过大")
    db.save_ask_cur(uid, sid, ts, items_json)
    return {"ok": True}


@router.get("/api/ask/cur")
def api_ask_cur_get(uid: str = ""):
    uid = uid.strip()[:64]
    if not uid:
        raise HTTPException(400, "缺少 uid")
    d = db.get_ask_cur(uid)
    if not d or time.time() - d["updated_at"] > 7 * 24 * 3600:
        return {}
    return {"sid": d["sid"], "ts": d["ts"], "items": d["items"]}


@router.post("/api/similar")
async def api_similar(body: dict, request: Request, x_access_code: str | None = Header(None)):
    check_access(x_access_code)
    rl(request, "ai_similar", 30, 300, body.get("uid"))
    qt = body.get("question_text")
    if not qt:
        raise HTTPException(400, "缺少 question_text")
    difficulty = (body.get("difficulty") or "").strip().lower()[:16]
    if difficulty and difficulty not in engine.SIMILAR_LEVELS:
        raise HTTPException(400, "无效的 difficulty")
    try:
        content = await engine.similar_question(qt, body.get("question_type"), difficulty or None)
    except Exception as e:
        raise HTTPException(502, friendly_ai_err(e)) from e
    return {"content": content}


@router.post("/api/rate")
def api_rate(body: dict, request: Request):
    rl(request, "rate", 60, 600)
    up = bool(body.get("up"))
    if body.get("key"):
        db.rate_explain(str(body["key"]), up)
    elif body.get("question_id"):
        db.rate_question_hs(int(body["question_id"]), up)
    else:
        raise HTTPException(400, "缺少 key 或 question_id")
    return {"ok": True}

def _followup_opts(body: dict) -> dict:
    reveal = False if body.get("reveal") is False else True
    return {
        "reveal": reveal,
        "user_answer": str(body.get("user_answer") or "").strip()[:16] if reveal else None,
        "correct_answer": str(body.get("correct_answer") or "").strip()[:16] if reveal else None,
        "module_name": str(body.get("module_name") or "").strip()[:32] or None,
    }


@router.post("/api/followup")
async def api_followup(body: dict, request: Request, x_access_code: str | None = Header(None)):
    check_access(x_access_code)
    rl(request, "ai_followup", 30, 300, body.get("uid"))
    query = (body.get("query") or "").strip()
    if not query:
        raise HTTPException(400, "缺少追问内容")
    opts = _followup_opts(body)
    expl = (body.get("explanation") or "") if opts["reveal"] else ""
    try:
        answer = await engine.followup(
            body.get("question_text") or "",
            expl,
            body.get("history") or [],
            query[:500],
            **opts,
        )
    except Exception as e:
        raise HTTPException(502, friendly_ai_err(e)) from e
    return {"answer": answer}


@router.post("/api/followup/stream")
async def api_followup_stream(body: dict, request: Request, x_access_code: str | None = Header(None)):
    check_access(x_access_code)
    rl(request, "ai_followup", 30, 300, body.get("uid"))
    query = (body.get("query") or "").strip()
    if not query:
        raise HTTPException(400, "缺少追问内容")
    opts = _followup_opts(body)
    qtext = body.get("question_text") or ""
    expl = (body.get("explanation") or "") if opts["reveal"] else ""
    hist = body.get("history") or []
    q = query[:500]

    async def gen():
        try:
            parts: list[str] = []
            async for line in sse.relay(
                engine.followup_stream(qtext, expl, hist, q, with_thinking=True, **opts), parts, THINKING_TICK_SEC
            ):
                yield line
            yield "event: done\ndata: {}\n\n"
        except Exception as e:
            yield "event: error\ndata: " + json.dumps({"message": friendly_ai_err(e)}, ensure_ascii=False) + "\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/api/coach")
async def api_coach(body: dict, request: Request, x_access_code: str | None = Header(None)):
    check_access(x_access_code)
    rl(request, "ai_coach", 20, 300, body.get("uid"))
    stats = body.get("stats")
    if not isinstance(stats, dict):
        raise HTTPException(400, "缺少学习数据")
    prompt = (
        "你是公务员行测备考教练。根据以下学习数据，用中文给出简短、具体、可执行的学习建议。"
        "格式：## 本周诊断（2-3 句）、## 建议行动（3-4 条带序号，每条一句话，具体到模块/题型/每天题量）、"
        "## 一句鼓励。总字数 250 字以内，不要空话套话。\n\n学习数据（JSON）：\n"
        + json.dumps(stats, ensure_ascii=False)[:3000]
    )
    try:
        advice = await llm.chat([{"role": "user", "content": prompt}], temperature=0.4, max_tokens=800)
    except Exception as e:
        raise HTTPException(502, friendly_ai_err(e)) from e
    return {"advice": advice}

@router.post("/api/mistakes/analysis")
async def api_mistake_analysis(body: dict, request: Request, x_access_code: str | None = Header(None)):
    check_access(x_access_code)
    rl(request, "ai_mistake_analysis", 10, 300, body.get("uid"))
    uid = (body.get("uid") or "").strip()
    if not uid:
        raise HTTPException(400, "缺少 uid")
    stats = await run_in_threadpool(db.mistake_analysis_stats, uid[:64])
    if not stats["mistake_types"]:
        return {"analysis": "错题本还没有待掌握的错题，先去刷题吧。"}
    prompt = (
        "你是公务员行测备考教练。根据用户的错题分布与近期作答数据，用中文生成一份简短错题分析。"
        "格式：## 错题画像（2-3 句，指出最集中的题型与错因）、## 薄弱点诊断（2-3 条带序号，"
        "结合正确率与做题速度）、## 复习建议（3 条带序号，具体到题型与做法）。"
        "总字数 300 字以内，不要空话套话。\n\n数据（JSON）：\n"
        + json.dumps(stats, ensure_ascii=False)[:3000]
    )
    try:
        analysis = await _shared_mistake_analysis(uid[:64], prompt)
    except Exception as e:
        raise HTTPException(502, friendly_ai_err(e)) from e
    return {"analysis": analysis, "stats": stats}
