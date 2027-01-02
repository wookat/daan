"""题目 / hs 讲解入库批次门禁（w12c-content-human.md §4 R8–R13）。

路由层前置过滤：只拦新批次，不重写存量，不改 db.import_* 与表结构。
- R8 hs 引用答题参考 → 逐条 hard 拒收
- R9 伪排错句 / R10 批内整段复用壳 → 软标；同批 ≥BATCH_SOFT_MAX 条 → 整批拒收
- R11 算式复算 / R12 合成题族 / R13 克隆题 → 只软标
- R12 只看新题自身指纹组合；R13 对比库内同 submodule source='original' 行，只读 SELECT
- 门禁自身任何异常 → batch_rejected（fail-closed），绝不放行
"""
import logging

from app import db
from app.services import qbank_integrity
from app.services import quality

log = logging.getLogger(__name__)

BATCH_SOFT_MAX = 3
# 库内对比样本上限（同 submodule 的 original 行，按 id 倒序取最近的）
_STORED_LIMIT = 2000
# 5号红线门禁：单批 >=20 道 original 单选题时，A/B/C/D 任一字母占比不得偏出 [15%, 35%]
ORIG_SKEW_MIN_BATCH = 20
ORIG_SKEW_MIN_RATIO = 0.15
ORIG_SKEW_MAX_RATIO = 0.35


def _receipt(rejected=None, flagged=None, batch_rejected=False, reason=None) -> dict:
    return {
        "rejected": rejected or [],
        "flagged": flagged or [],
        "batch_rejected": batch_rejected,
        "reason": reason,
    }


def _flag(flags: dict, key, rule: str):
    flags.setdefault(key, [])
    if rule not in flags[key]:
        flags[key].append(rule)


def _pairwise_hits(sigs: list, similar) -> set:
    """两两比对，返回至少与另一条互相命中的下标集合。"""
    hit = set()
    for i in range(len(sigs)):
        for j in range(i + 1, len(sigs)):
            if similar(sigs[i], sigs[j]):
                hit.add(i)
                hit.add(j)
    return hit


def _stored_original(submodule: str | None, cols: str) -> list:
    """同 submodule 的 source='original' 存量行，只读。submodule 为空时按 NULL 匹配。"""
    conn = db.get_conn()
    try:
        if submodule:
            rows = conn.execute(
                f"SELECT {cols} FROM questions WHERE source='original' AND submodule=? ORDER BY id DESC LIMIT ?",
                (submodule, _STORED_LIMIT),
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT {cols} FROM questions WHERE source='original' AND submodule IS NULL ORDER BY id DESC LIMIT ?",
                (_STORED_LIMIT,),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def _gate_hs(items: list[dict], *, strict_answer: bool = False) -> tuple[list[dict], dict]:
    rejected: list[dict] = []
    flags: dict = {}
    kept: list[dict] = []
    # 预先读取目标题目的题面/选项/答案/配图，用于四方一致校验 + 含图题 VLM 红线门禁
    q_meta: dict[int, dict] = {}
    req_ids = [int(it["id"]) for it in items if str(it.get("id") or "").isdigit()]
    if req_ids:
        conn = db.get_conn()
        try:
            for start in range(0, len(req_ids), 900):
                chunk = req_ids[start : start + 900]
                for r in conn.execute(
                    f"SELECT id, module, submodule, question, options, answer, image, extra_imgs, option_imgs "
                    f"FROM questions WHERE id IN ({','.join('?' * len(chunk))})",
                    chunk,
                ):
                    q_meta[r["id"]] = dict(r)
        finally:
            conn.close()

    for it in items:
        qid = it.get("id")
        text = it.get("hs_explanation") or ""
        if quality.hs_answer_reference(text) or quality.hs_selfcheck_failed(text):
            rejected.append({"id": qid, "rule": "R8"})
            continue
        meta = q_meta.get(int(qid)) if str(qid or "").isdigit() else None
        if meta:
            has_img = bool(
                qbank_integrity.parse_images_list(meta.get("image"), meta.get("extra_imgs"))
                or (meta.get("option_imgs") and str(meta.get("option_imgs")).strip() not in ("", "{}"))
                or (meta.get("submodule") or "").strip() == "图形推理"
            )
            if has_img and not it.get("vlm_verified"):
                rejected.append({"id": qid, "rule": "R20_img_hs_needs_vlm"})
                continue
            check_row = {**meta, "hs_explanation": text}
            if quality.hs_self_conflict(check_row) or (
                (strict_answer or it.get("expected_answer")) and quality.answer_letter_conflict(check_row)
            ):
                rejected.append({"id": qid, "rule": "R17_hs_conflict"})
                continue
        if quality.hollow_exclusion(text):
            _flag(flags, qid, "R9")
        if quality.arith_suspect(text):
            _flag(flags, qid, "R11")
        kept.append(it)

    # R10：批内整段复用（含同批多条 + 与同 submodule 存量 hs 比对，存量只用于软标）
    sigs = [quality.shell_signature(it.get("hs_explanation")) for it in kept]
    dup_idx = _pairwise_hits(sigs, quality.shell_similar)
    for i in dup_idx:
        _flag(flags, kept[i].get("id"), "R10")
    if kept:
        ids = [int(it["id"]) for it in kept if str(it.get("id") or "").isdigit()]
        if ids:
            conn = db.get_conn()
            try:
                subs = conn.execute(
                    f"SELECT DISTINCT submodule FROM questions WHERE id IN ({','.join('?' * len(ids))})", ids
                ).fetchall()
                sub_list = [r["submodule"] for r in subs if r["submodule"]]
                stored = []
                if sub_list:
                    stored = conn.execute(
                        f"SELECT id, hs_explanation FROM questions WHERE has_hs=1 AND submodule IN ({','.join('?' * len(sub_list))}) "
                        f"AND id NOT IN ({','.join('?' * len(ids))}) ORDER BY id DESC LIMIT ?",
                        (*sub_list, *ids, _STORED_LIMIT),
                    ).fetchall()
            finally:
                conn.close()
            stored_sigs = [quality.shell_signature(r["hs_explanation"]) for r in stored]
            for i, sig in enumerate(sigs):
                if i in dup_idx or not sig:
                    continue
                if any(quality.shell_similar(sig, s) for s in stored_sigs):
                    _flag(flags, kept[i].get("id"), "R10")

    n_r9 = sum(1 for r in flags.values() if "R9" in r)
    reason = None
    if n_r9 >= BATCH_SOFT_MAX:
        reason = f"R9 hollow_exclusion x{n_r9} >= {BATCH_SOFT_MAX}"
    elif len(dup_idx) >= BATCH_SOFT_MAX:
        reason = f"R10 shell_dup x{len(dup_idx)} >= {BATCH_SOFT_MAX}"
    flagged = [{"id": k, "rules": v} for k, v in flags.items()]
    if reason:
        return [], _receipt(rejected, flagged, True, reason)
    return kept, _receipt(rejected, flagged)


def _gate_questions(items: list[dict], *, qimg_dir: str | None = None) -> tuple[list[dict], dict]:
    rejected: list[dict] = []
    flags: dict = {}
    kept: list[tuple] = []
    seen_dk: set[str] = set()
    for idx, raw_q in enumerate(items):
        key = raw_q.get("id") if raw_q.get("id") is not None else idx
        q, _norm_actions = qbank_integrity.normalize_question(raw_q)
        text = " ".join(str(q.get(k) or "") for k in ("explanation", "hs_explanation"))
        if quality.hs_answer_reference(text):
            rejected.append({"id": key, "rule": "R8"})
            continue
        insp = qbank_integrity.inspect_question(q, qimg_dir=qimg_dir)
        if insp["hard_errors"]:
            rejected.append({"id": key, "rule": insp["hard_errors"][0]})
            continue
        dk = qbank_integrity.normalized_dedupe_key(
            q.get("question"),
            q.get("options"),
            image=q.get("image"),
            option_imgs=q.get("option_imgs"),
            submodule=q.get("submodule"),
        )
        if dk and dk in seen_dk:
            _flag(flags, key, "R30_batch_dup")
        elif dk:
            seen_dk.add(dk)
        for sf in insp["soft_flags"]:
            _flag(flags, key, sf)
        if quality.hollow_exclusion(text):
            _flag(flags, key, "R9")
        if quality.arith_suspect(text):
            _flag(flags, key, "R11")
        kept.append((key, q))

    # R12/R13 只对 source='original' 的新题；R13 与同 submodule 存量 original 行 + 批内两两比对
    by_sub: dict = {}
    for key, q in kept:
        if (q.get("source") or "") == "original":
            by_sub.setdefault(db.normalize_submodule(q.get("submodule")), []).append((key, q))
    for sub, group in by_sub.items():
        stored = _stored_original(sub, "id, question, options")
        stored_clone = [quality.clone_key(r["question"], r["options"]) for r in stored]
        batch_clone = []
        for key, q in group:
            if quality.synthetic_family_key(q):
                _flag(flags, key, "R12")
            ck = quality.clone_key(q.get("question"), q.get("options"))
            batch_clone.append((key, ck))
            if any(quality.is_clone(ck, sc) for sc in stored_clone):
                _flag(flags, key, "R13")
        for i in range(len(batch_clone)):
            for j in range(i + 1, len(batch_clone)):
                if quality.is_clone(batch_clone[i][1], batch_clone[j][1]):
                    _flag(flags, batch_clone[i][0], "R13")
                    _flag(flags, batch_clone[j][0], "R13")

    # R10：批内 hs/explanation 整段复用壳
    sigs = [quality.shell_signature(q.get("hs_explanation") or q.get("explanation")) for _, q in kept]
    dup_idx = _pairwise_hits(sigs, quality.shell_similar)
    for i in dup_idx:
        _flag(flags, kept[i][0], "R10")

    # 5号红线门禁：单批 original 单选题 >=20 道时校验 A/B/C/D 选项均衡（15%-35%）
    orig_single_ans = [
        (q.get("answer") or "").strip().upper()
        for _, q in kept
        if (q.get("source") or "") == "original" and (q.get("answer") or "").strip().upper() in ("A", "B", "C", "D")
    ]
    orig_skew_reason = None
    if len(orig_single_ans) >= ORIG_SKEW_MIN_BATCH:
        n_orig = len(orig_single_ans)
        dist = {k: orig_single_ans.count(k) / n_orig for k in ("A", "B", "C", "D")}
        bad = [f"{k}={v:.0%}" for k, v in dist.items() if v < ORIG_SKEW_MIN_RATIO or v > ORIG_SKEW_MAX_RATIO]
        if bad:
            orig_skew_reason = f"R21_answer_skew original n={n_orig} ({', '.join(bad)})"

    n_r9 = sum(1 for r in flags.values() if "R9" in r)
    reason = None
    if n_r9 >= BATCH_SOFT_MAX:
        reason = f"R9 hollow_exclusion x{n_r9} >= {BATCH_SOFT_MAX}"
    elif len(dup_idx) >= BATCH_SOFT_MAX:
        reason = f"R10 shell_dup x{len(dup_idx)} >= {BATCH_SOFT_MAX}"
    elif orig_skew_reason:
        reason = orig_skew_reason
    flagged = [{"id": k, "rules": v} for k, v in flags.items()]
    if reason:
        return [], _receipt(rejected, flagged, True, reason)
    return [q for _, q in kept], _receipt(rejected, flagged)


def _fail_closed(fn, items):
    try:
        return fn(list(items or []))
    except Exception as e:
        log.exception("content_gate failed closed")
        return [], _receipt(batch_rejected=True, reason=f"gate_error: {type(e).__name__}: {e}")


def gate_hs(items: list[dict], *, strict_answer: bool = False) -> tuple[list[dict], dict]:
    """hs_import 批次门禁。返回 (放行 items, receipt)；batch_rejected 时放行为空。"""
    return _fail_closed(lambda xs: _gate_hs(xs, strict_answer=strict_answer), items)


def gate_questions(items: list[dict], *, qimg_dir: str | None = None) -> tuple[list[dict], dict]:
    """questions/import 批次门禁（R8–R19）。返回 (规范化且放行 items, receipt)；batch_rejected 时放行为空。"""
    return _fail_closed(lambda xs: _gate_questions(xs, qimg_dir=qimg_dir), items)
