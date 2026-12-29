"""申论域：题库/素材/收藏 + 申论批改 2.0（真实材料切片、结构化报告、SSE流式、手写OCR、立意速审、自由题、套卷估分）。"""
import json
import time

from fastapi import APIRouter, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from app import db
from app.api.ai import _collect_images
from app.api.deps import check_access, check_import_token, friendly_ai_err, rl
from app.services import shenlun_grader as grader
from app.services import sse

router = APIRouter()


@router.post("/api/shenlun/import")
def api_shenlun_import(body: dict, x_import_token: str | None = Header(None)):
    check_import_token(x_import_token)
    batch = "sl" + time.strftime("%Y%m%d%H%M%S")
    return db.import_shenlun(body.get("questions") or [], body.get("materials") or [], batch)


@router.get("/api/shenlun/questions")
def api_shenlun_questions(
    qtype: str | None = None,
    year: int | None = None,
    region: str | None = None,
    limit: int = 20,
    offset: int = 0,
    paper: str | None = None,
):
    return db.shenlun_questions(qtype, year, region, limit, offset, paper)


@router.get("/api/shenlun/filters")
def api_shenlun_filters():
    return db.shenlun_filters()


@router.get("/api/shenlun/questions/{qid}")
def api_shenlun_question(qid: int):
    item = db.shenlun_question(qid)
    if not item:
        raise HTTPException(404, "题目不存在")
    return {"item": item}


async def _prepare_grade_inputs(body: dict):
    qid = body.get("qid")
    answer = (body.get("answer") or "").strip()
    if not qid or not answer:
        raise HTTPException(400, "缺少题目或作答内容")
    if len(answer) > 3500:
        raise HTTPException(400, "作答内容过长（限 3500 字内）")
    q = await run_in_threadpool(db.shenlun_question, int(qid))
    if not q:
        raise HTTPException(404, "题目不存在")
    err = grader.validate_answer_input(answer, q.get("qtype"))
    if err:
        raise HTTPException(400, err)
    uid = (body.get("uid") or "").strip()[:64]
    parent_id = body.get("parent_id")
    prev_attempt = None
    if uid and parent_id:
        try:
            prev_attempt = await run_in_threadpool(db.shenlun_answer_by_id, uid, int(parent_id))
            if prev_attempt and prev_attempt.get("qid") != int(qid):
                prev_attempt = None
        except (TypeError, ValueError):
            prev_attempt = None
    return int(qid), answer, q, uid, prev_attempt


@router.post("/api/shenlun/grade")
async def api_shenlun_grade(body: dict, request: Request, x_access_code: str | None = Header(None)):
    check_access(x_access_code)
    rl(request, "ai_shenlun_grade", 10, 600, body.get("uid"))
    qid, answer, q, uid, prev_attempt = await _prepare_grade_inputs(body)
    rubric = q.get("rubric")
    try:
        report, result_md = await grader.grade_shenlun(
            question_text=q["question"],
            material_text=q.get("material") or "",
            reference_text=q.get("reference") or "",
            answer=answer,
            qtype=q.get("qtype"),
            rubric=rubric,
            prev_attempt=prev_attempt,
        )
    except Exception as e:
        raise HTTPException(502, f"批改失败：{friendly_ai_err(e)}") from e

    kws = grader.extract_topic_keywords(q["question"], rubric, report)
    rec_mats = await run_in_threadpool(db.shenlun_recommend_materials, kws, 3)
    report["recommended_materials"] = rec_mats

    answer_id = None
    if uid:
        mode = "rewrite" if prev_attempt else "standard"
        is_fallback = bool(report.get("fallback_raw"))
        answer_id = await run_in_threadpool(
            db.save_shenlun_answer,
            uid,
            qid,
            answer,
            result_md,
            score=None if is_fallback else report.get("score"),
            max_score=None if is_fallback else report.get("max_score"),
            hit_rate=None if is_fallback else report.get("hit_rate"),
            band=None if is_fallback else report.get("band"),
            report=report,
            mode=mode,
            parent_id=prev_attempt["id"] if prev_attempt else None,
        )
    return {
        "result": result_md,
        "essay": bool(report.get("is_essay")),
        "report": report,
        "answer_id": answer_id,
        "score_delta": report.get("score_delta"),
        "recommended_materials": rec_mats,
    }


@router.post("/api/shenlun/grade/stream")
async def api_shenlun_grade_stream(body: dict, request: Request, x_access_code: str | None = Header(None)):
    """SSE 流式申论批改：首包 50ms 内先下发确定性前置体检（字数/公文格式/结构），再推心跳与最终结构化报告。"""
    check_access(x_access_code)
    rl(request, "ai_shenlun_grade", 10, 600, body.get("uid"))
    qid, answer, q, uid, prev_attempt = await _prepare_grade_inputs(body)
    rubric = q.get("rubric")
    prechecks = grader.run_prechecks(q["question"], answer, q.get("qtype"), rubric)

    async def gen():
        try:
            yield "event: precheck\ndata: " + json.dumps(prechecks, ensure_ascii=False) + "\n\n"
            box: list[tuple[dict, str]] = []
            coro = grader.grade_shenlun(
                question_text=q["question"],
                material_text=q.get("material") or "",
                reference_text=q.get("reference") or "",
                answer=answer,
                qtype=q.get("qtype"),
                rubric=rubric,
                prev_attempt=prev_attempt,
            )
            async for ping in sse.pump_keepalive(coro, box, interval=3.0, emit_thinking=True):
                yield ping
            report, result_md = box[0]
            kws = grader.extract_topic_keywords(q["question"], rubric, report)
            rec_mats = await run_in_threadpool(db.shenlun_recommend_materials, kws, 3)
            report["recommended_materials"] = rec_mats

            answer_id = None
            if uid:
                mode = "rewrite" if prev_attempt else "standard"
                is_fallback = bool(report.get("fallback_raw"))
                answer_id = await run_in_threadpool(
                    db.save_shenlun_answer,
                    uid,
                    qid,
                    answer,
                    result_md,
                    score=None if is_fallback else report.get("score"),
                    max_score=None if is_fallback else report.get("max_score"),
                    hit_rate=None if is_fallback else report.get("hit_rate"),
                    band=None if is_fallback else report.get("band"),
                    report=report,
                    mode=mode,
                    parent_id=prev_attempt["id"] if prev_attempt else None,
                )
            payload = {
                "result": result_md,
                "essay": bool(report.get("is_essay")),
                "report": report,
                "answer_id": answer_id,
                "score_delta": report.get("score_delta"),
                "recommended_materials": rec_mats,
            }
            yield "event: report\ndata: " + json.dumps(payload, ensure_ascii=False) + "\n\n"
            yield "event: done\ndata: {}\n\n"
        except Exception as e:
            yield "event: error\ndata: " + json.dumps({"message": friendly_ai_err(e)}, ensure_ascii=False) + "\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/api/shenlun/ocr")
async def api_shenlun_ocr(
    request: Request,
    image: list[UploadFile] | None = File(None),
    images_b64: str | None = Form(None),
    uid: str | None = Form(None),
    x_access_code: str | None = Header(None),
):
    """拍照识别手写申论答题纸（1~4张图），返回可编辑正文 + 疑难字提示 + 卷面简评。"""
    check_access(x_access_code)
    rl(request, "ai_shenlun_ocr", 12, 600, uid)
    imgs = await _collect_images(image, images_b64)
    if not imgs:
        raise HTTPException(400, "请先选择或拍摄手写答题纸照片")
    try:
        return await grader.ocr_handwriting_images(imgs)
    except Exception as e:
        raise HTTPException(502, f"手写识别失败：{friendly_ai_err(e)}") from e


@router.post("/api/shenlun/outline_check")
async def api_shenlun_outline_check(body: dict, request: Request, x_access_code: str | None = Header(None)):
    """大作文立意与提纲速审（动笔前 5 秒查跑题/分论点结构）。"""
    check_access(x_access_code)
    rl(request, "ai_shenlun_outline", 15, 600, body.get("uid"))
    qid = body.get("qid")
    title = str(body.get("title") or "").strip()[:80]
    thesis = str(body.get("thesis") or "").strip()[:300]
    raw_subs = body.get("sub_theses") or []
    sub_theses = [str(s).strip()[:200] for s in raw_subs if str(s).strip()][:5]
    if not qid or (not thesis and not sub_theses):
        raise HTTPException(400, "请至少填写总论点或分论点后再提交速审")
    q = await run_in_threadpool(db.shenlun_question, int(qid))
    if not q:
        raise HTTPException(404, "题目不存在")
    rubric = q.get("rubric")
    try:
        res = await grader.check_essay_outline(
            question_text=q["question"],
            material_text=q.get("material") or "",
            reference_text=q.get("reference") or "",
            title=title,
            thesis=thesis,
            sub_theses=sub_theses,
            rubric=rubric,
        )
    except Exception as e:
        raise HTTPException(502, f"提纲速审失败：{friendly_ai_err(e)}") from e
    kws = grader.extract_topic_keywords(q["question"], rubric)
    rec_mats = await run_in_threadpool(db.shenlun_recommend_materials, kws, 3)
    res["recommended_materials"] = rec_mats
    return res


def _prepare_free_grade_inputs(body: dict) -> tuple[str, str, str, str, str, dict | None]:
    qtype = str(body.get("qtype") or "归纳概括").strip()[:20]
    question_text = str(body.get("question") or "").strip()
    material_text = str(body.get("material") or "").strip()[:12000]
    reference_text = str(body.get("reference") or "").strip()[:2000]
    answer = str(body.get("answer") or "").strip()
    if not question_text or not answer:
        raise HTTPException(400, "请填写题目要求与你的作答内容")
    if len(question_text) > 1500:
        raise HTTPException(400, "题干过长（限 1500 字）")
    if len(answer) > 3500:
        raise HTTPException(400, "作答内容过长（限 3500 字）")
    err = grader.validate_answer_input(answer, qtype)
    if err:
        raise HTTPException(400, err)

    rubric: dict | None = None
    max_sc = body.get("max_score")
    word_lim = body.get("word_limit")
    word_min_raw = body.get("word_min")
    if max_sc or word_lim or word_min_raw:
        wmin = int(word_min_raw) if word_min_raw else 0
        wmax = int(word_lim) if word_lim else 0
        # 大作文用户仅填 word_limit（无下限，如 1000）时友好理解为 [900, 1200]，避免 1150 字误判超字
        if "大作文" in qtype and wmax >= 600 and not wmin:
            wmin = int(round(wmax * 0.90))
            wmax = int(round(wmax * 1.20))
        rubric = {
            "max_score": float(max_sc) if max_sc else None,
            "word_max": wmax,
            "word_min": wmin,
        }
    return qtype, question_text, material_text, reference_text, answer, rubric


@router.post("/api/shenlun/grade_free")
async def api_shenlun_grade_free(body: dict, request: Request, x_access_code: str | None = Header(None)):
    """自由题/外部模考题批改：用户粘贴题干、给定材料（可选）与作答，复用同款五题型结构化引擎。"""
    check_access(x_access_code)
    rl(request, "ai_shenlun_grade", 10, 600, body.get("uid"))
    qtype, question_text, material_text, reference_text, answer, rubric = _prepare_free_grade_inputs(body)
    try:
        report, result_md = await grader.grade_shenlun(
            question_text=question_text,
            material_text=material_text,
            reference_text=reference_text,
            answer=answer,
            qtype=qtype,
            rubric=rubric,
        )
    except Exception as e:
        raise HTTPException(502, f"批改失败：{friendly_ai_err(e)}") from e

    kws = grader.extract_topic_keywords(question_text, rubric, report)
    rec_mats = await run_in_threadpool(db.shenlun_recommend_materials, kws, 3)
    report["recommended_materials"] = rec_mats
    return {
        "result": result_md,
        "essay": bool(report.get("is_essay")),
        "report": report,
        "recommended_materials": rec_mats,
    }


@router.post("/api/shenlun/grade_free/stream")
async def api_shenlun_grade_free_stream(body: dict, request: Request, x_access_code: str | None = Header(None)):
    """自由题/外部模考题 SSE 流式批改：与 /grade/stream 协议完全一致（precheck -> thinking -> report -> done）。"""
    check_access(x_access_code)
    rl(request, "ai_shenlun_grade", 10, 600, body.get("uid"))
    qtype, question_text, material_text, reference_text, answer, rubric = _prepare_free_grade_inputs(body)
    prechecks = grader.run_prechecks(question_text, answer, qtype, rubric)

    async def gen():
        try:
            yield "event: precheck\ndata: " + json.dumps(prechecks, ensure_ascii=False) + "\n\n"
            box: list[tuple[dict, str]] = []
            coro = grader.grade_shenlun(
                question_text=question_text,
                material_text=material_text,
                reference_text=reference_text,
                answer=answer,
                qtype=qtype,
                rubric=rubric,
            )
            async for ping in sse.pump_keepalive(coro, box, interval=3.0, emit_thinking=True):
                yield ping
            report, result_md = box[0]
            kws = grader.extract_topic_keywords(question_text, rubric, report)
            rec_mats = await run_in_threadpool(db.shenlun_recommend_materials, kws, 3)
            report["recommended_materials"] = rec_mats
            payload = {
                "result": result_md,
                "essay": bool(report.get("is_essay")),
                "report": report,
                "recommended_materials": rec_mats,
            }
            yield "event: report\ndata: " + json.dumps(payload, ensure_ascii=False) + "\n\n"
            yield "event: done\ndata: {}\n\n"
        except Exception as e:
            yield "event: error\ndata: " + json.dumps({"message": friendly_ai_err(e)}, ensure_ascii=False) + "\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/api/shenlun/paper_summary")
def api_shenlun_paper_summary(uid: str, paper: str):
    uid = uid.strip()[:64]
    paper = paper.strip()[:100]
    if not paper:
        raise HTTPException(400, "缺少套卷名称")
    return db.shenlun_paper_progress(uid, paper)


@router.get("/api/shenlun/recommend_materials")
def api_shenlun_recommend_materials(qid: int | None = None, keywords: str | None = None, limit: int = 4):
    kws: list[str] = []
    if qid:
        q = db.shenlun_question(int(qid))
        if q:
            kws.extend(grader.extract_topic_keywords(q["question"], q.get("rubric")))
    if keywords:
        kws.extend(k.strip() for k in keywords.split(",") if k.strip())
    return {"items": db.shenlun_recommend_materials(kws, min(max(limit, 1), 10))}


@router.get("/api/shenlun/history")
def api_shenlun_history(uid: str, qid: int | None = None, limit: int = 20):
    uid = uid.strip()
    if not uid:
        raise HTTPException(400, "缺少 uid")
    return {"items": db.shenlun_answer_history(uid[:64], qid, limit)}


@router.get("/api/shenlun/stats")
def api_shenlun_stats(uid: str):
    uid = uid.strip()
    if not uid:
        raise HTTPException(400, "缺少 uid")
    return db.shenlun_stats(uid[:64])


@router.get("/api/shenlun/mat_favs")
def api_shenlun_mat_favs(uid: str):
    uid = uid.strip()
    if not uid:
        raise HTTPException(400, "缺少 uid")
    return {"ids": db.mat_fav_ids(uid[:64]), "items": db.mat_fav_items(uid[:64])}


@router.post("/api/shenlun/mat_favs")
def api_shenlun_mat_fav_set(body: dict):
    uid = (body.get("uid") or "").strip()[:64]
    mid = body.get("mid")
    if not uid or not mid:
        raise HTTPException(400, "缺少 uid 或素材 id")
    db.mat_fav_set(uid, int(mid), bool(body.get("on")))
    return {"ok": True}


@router.get("/api/shenlun/qfavs")
def api_shenlun_qfavs(uid: str):
    uid = uid.strip()
    if not uid:
        raise HTTPException(400, "缺少 uid")
    return {"ids": db.qfav_ids(uid[:64]), "items": db.qfav_items(uid[:64])}


@router.post("/api/shenlun/qfavs")
def api_shenlun_qfav_set(body: dict):
    uid = (body.get("uid") or "").strip()[:64]
    qid = body.get("qid")
    if not uid or not qid:
        raise HTTPException(400, "缺少 uid 或题目 id")
    db.qfav_set(uid, int(qid), bool(body.get("on")))
    return {"ok": True}


@router.get("/api/shenlun/draft")
def api_shenlun_draft_get(uid: str, qid: int):
    uid = uid.strip()
    if not uid:
        raise HTTPException(400, "缺少 uid")
    return db.sl_draft_get(uid[:64], qid)


@router.post("/api/shenlun/draft")
def api_shenlun_draft_set(body: dict):
    uid = (body.get("uid") or "").strip()[:64]
    qid = body.get("qid")
    if not uid or not qid:
        raise HTTPException(400, "缺少 uid 或题目 id")
    content = str(body.get("content") or "")
    if len(content) > 3500:
        raise HTTPException(400, "草稿内容过长（限 3500 字内）")
    db.sl_draft_set(uid, int(qid), content)
    return {"ok": True}


@router.get("/api/shenlun/materials")
def api_shenlun_materials(
    topic: str | None = None,
    type: str | None = None,
    limit: int = 20,
    offset: int = 0,
    id: int | None = None,
):
    return {"items": db.shenlun_materials(topic, type, limit, offset, mid=id)}


@router.get("/api/shenlun/hotspots")
def api_shenlun_hotspots(limit: int = 30, offset: int = 0):
    """热点素材三段式聚合视图：topic → {内涵/角度/金句 分桶 + others}。"""
    return db.shenlun_hotspots(limit, offset)


@router.get("/api/shenlun/notes")
def api_shenlun_notes(uid: str):
    uid = uid.strip()
    if not uid:
        raise HTTPException(400, "缺少 uid")
    return {"items": db.shenlun_notes_list(uid[:64])}


@router.post("/api/shenlun/notes")
def api_shenlun_note_save(body: dict):
    uid = (body.get("uid") or "").strip()[:64]
    if not uid:
        raise HTTPException(400, "缺少 uid")
    content = str(body.get("content") or "").strip()
    if not content:
        raise HTTPException(400, "笔记内容为空")
    if len(content) > 3000:
        raise HTTPException(400, "笔记内容过长")
    nid = body.get("id")
    return db.shenlun_note_save(
        uid,
        int(nid) if nid else None,
        str(body.get("topic") or "")[:60],
        str(body.get("title") or "")[:60],
        content,
    )


@router.post("/api/shenlun/notes/delete")
def api_shenlun_note_del(body: dict):
    uid = (body.get("uid") or "").strip()[:64]
    nid = body.get("id")
    if not uid or not nid:
        raise HTTPException(400, "缺少 uid 或笔记 id")
    return {"ok": db.shenlun_note_del(uid, int(nid))}
