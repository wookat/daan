#!/usr/bin/env python3
"""Gov3 Phase 2B：纯文本盲解校验、花生十三解析补全、安全 [图]/公式重建与 tag3 兜底管线（断点续跑 + 门禁闭环）。

优先级队列（--queue）：
- p0_real_hs: 活跃无图真题缺失 hs_explanation（按年份倒序 + 在卷优先）
- p1_tu_rebuild: 活跃无图题含 [图] 占位或 formula_dropped 且题干条件完整（严禁缺数盲编）
- p2_tag3_backfill: 活跃题缺失或 UNKNOWN 的 tag3，限定从 taxonomy.json 合法编码中归类

硬红线：
1. 严禁向纯文本 LLM 发送任何含图题（image / extra_imgs / option_imgs / 图形推理）。
2. 解析生成采用「独立作答→比对标准答案→过 R8/R9/R11/四方一致门禁」闭环；与标准答案冲突的题目写入 conflict 台账，绝不硬编凑答案！
3. 全程断点续跑 JSONL，落库可二次复核与回滚。

用法：
    python backend/scripts/gov3_phase2_rebuild_hs.py --db /data/data.db --queue p0_real_hs --dry-run
    python backend/scripts/gov3_phase2_rebuild_hs.py --db /data/data.db --queue p0_real_hs --limit 100 --checkpoint /tmp/p0_hs.jsonl
    python backend/scripts/gov3_phase2_rebuild_hs.py --db /data/data.db --queue p0_real_hs --apply-checkpoint /tmp/p0_hs.jsonl
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import sqlite3
import sys
import time
from typing import Any
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services import qbank_integrity
from app.services import quality
from app.services import taxonomy


def _call_text_llm(
    *,
    base_url: str,
    api_key: str,
    model: str,
    system: str,
    user: str,
    timeout: int = 60,
) -> str:
    payload = {
        "model": model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    url = base_url.rstrip("/") + "/v1/chat/completions"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def _extract_json(text: str) -> dict[str, Any] | None:
    s = (text or "").strip()
    if s.startswith("```"):
        s = s.strip("`")
        if s.startswith("json"):
            s = s[4:].strip()
    lo, hi = s.find("{"), s.rfind("}")
    if lo < 0 or hi <= lo:
        return None
    try:
        obj = json.loads(s[lo : hi + 1])
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _no_image_where(qcols: set[str]) -> str:
    parts = [
        "(image IS NULL OR TRIM(image)='')",
        "COALESCE(submodule,'')!='图形推理'",
    ]
    if "extra_imgs" in qcols:
        parts.append("(extra_imgs IS NULL OR TRIM(extra_imgs) IN ('','[]'))")
    if "option_imgs" in qcols:
        parts.append("(option_imgs IS NULL OR TRIM(option_imgs) IN ('','{}','null'))")
    return " AND ".join(parts)


def list_queue(conn: sqlite3.Connection, queue: str) -> list[dict[str, Any]]:
    qcols = {r[1] for r in conn.execute("PRAGMA table_info(questions)")}
    no_img = _no_image_where(qcols)
    pt_cond = " AND COALESCE(pool_tier,'main')!='variant'" if "pool_tier" in qcols else ""

    if queue == "p0_real_hs":
        rows = conn.execute(
            f"SELECT id, module, submodule, question, options, answer, explanation, exam_year, exam_region "
            f"FROM questions WHERE disabled=0 AND is_real=1 AND COALESCE(has_hs,0)=0 AND {no_img}{pt_cond} "
            "ORDER BY COALESCE(exam_year,0) DESC, id DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    if queue == "p1_tu_rebuild":
        rows = conn.execute(
            f"SELECT id, module, submodule, question, options, answer, explanation, hs_explanation "
            f"FROM questions WHERE disabled=0 AND {no_img}{pt_cond} "
            "AND (explanation LIKE '%[图]%' OR module IN ('shuliang','ziliao')) ORDER BY is_real DESC, id"
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            if "[图]" not in (d["explanation"] or "") and not quality.formula_dropped(d):
                continue
            # 安全守卫：题干缺数或残缺的题严禁送纯文本 LLM 盲编！
            if qbank_integrity.is_missing_pct_in_stem(d["question"]) or qbank_integrity.is_stem_formula_hole(d["module"], d["question"]):
                continue
            out.append(d)
        return out

    if queue == "p2_tag3_backfill":
        rows = conn.execute(
            f"SELECT id, module, submodule, question, options, answer, explanation "
            f"FROM questions WHERE disabled=0 AND (tag3 IS NULL OR TRIM(tag3)='' OR tag3='UNKNOWN'){pt_cond} "
            "ORDER BY is_real DESC, id"
        ).fetchall()
        return [dict(r) for r in rows]

    raise ValueError(f"unknown queue: {queue}")


def _validate_generated_hs(row: dict[str, Any], solved_ans: str, hs_text: str) -> tuple[bool, str]:
    ans = "".join(sorted({c for c in (row.get("answer") or "").upper() if "A" <= c <= "Z"}))
    s_ans = "".join(sorted({c for c in (solved_ans or "").upper() if "A" <= c <= "Z"}))
    if not hs_text or len(hs_text.strip()) < 35:
        return False, "too_short"
    if ans and s_ans and s_ans != ans:
        return False, f"blind_solve_mismatch:{s_ans}!={ans}"
    if quality.hs_answer_reference(hs_text) or quality.hs_selfcheck_failed(hs_text):
        return False, "r8_leak"
    if quality.hollow_exclusion(hs_text):
        return False, "r9_hollow"
    if quality.arith_suspect(hs_text):
        return False, "r11_arith_suspect"
    chk = {**row, "explanation": "", "hs_explanation": hs_text}
    if quality.answer_letter_conflict(chk) or quality.hs_self_conflict(chk):
        return False, "r17_conflict"
    return True, "ok"


def _process_one(
    row: dict[str, Any],
    queue: str,
    *,
    base_url: str,
    api_key: str,
    model: str,
    valid_tag3_by_mod: dict[str, list[tuple[str, str]]],
) -> dict[str, Any]:
    qid = row["id"]
    try:
        if queue in ("p0_real_hs", "p1_tu_rebuild"):
            system = (
                "你是资深公务员行测教研老师（熟悉花生十三解题体系）。"
                "请先独立求解本题，再输出结构化方法解析。"
                "严禁出现「与题给答案一致」「官方解析」「参考答案」「标准答案」「算错了」「重新计算」「方法库」等字眼；"
                "严禁使用「A、B、D均不符」等空洞排错句，每个排除项须给具体理由；"
                "若题干缺关键条件无法独立求解，请将 solvable 设为 false。只输出严格 JSON。"
            )
            user = (
                f"模块：{row['module']} / {row.get('submodule') or ''}\n"
                f"题干：{row['question']}\n"
                f"选项：{row['options']}\n\n"
                '输出 JSON：{"solvable":true|false,"solved_answer":"A/B/C/D或AB等","hs_explanation":"【破题识别】...\\n【核心步骤】...\\n【排错要点】...\\n因此，故选X。"}'
            )
            raw = _call_text_llm(base_url=base_url, api_key=api_key, model=model, system=system, user=user)
            parsed = _extract_json(raw)
            if not parsed:
                return {"id": qid, "status": "error", "reason": "json_parse_failed", "ts": time.time()}
            if not parsed.get("solvable", True):
                return {"id": qid, "status": "unsolvable", "reason": "llm_marked_unsolvable", "ts": time.time()}
            solved = str(parsed.get("solved_answer") or "").strip().upper()
            hs = quality.sanitize_hs(parsed.get("hs_explanation") or "") or ""
            ok, why = _validate_generated_hs(row, solved, hs)
            return {
                "id": qid,
                "status": "ok" if ok else "rejected",
                "reason": why,
                "solved_answer": solved,
                "expected_answer": row.get("answer"),
                "hs_explanation": hs if ok else "",
                "ts": time.time(),
            }

        # p2_tag3_backfill
        mod = row["module"]
        choices = valid_tag3_by_mod.get(mod) or []
        choices_str = "\n".join(f"- {c}: {name}" for c, name in choices)
        system = "你是行测三级考点标注专家。只能从给定合法编码中选择最精准的一个 code，输出严格 JSON。"
        user = (
            f"模块：{mod} / {row.get('submodule') or ''}\n题干：{row['question'][:400]}\n"
            f"可选编码：\n{choices_str}\n\n"
            '输出 JSON：{"tag3":"合法code"}'
        )
        raw = _call_text_llm(base_url=base_url, api_key=api_key, model=model, system=system, user=user)
        parsed = _extract_json(raw) or {}
        code = str(parsed.get("tag3") or "").strip()
        valid_codes = {c for c, _ in choices}
        if code not in valid_codes:
            return {"id": qid, "status": "rejected", "reason": f"invalid_code:{code}", "ts": time.time()}
        return {"id": qid, "status": "ok", "tag3": code, "ts": time.time()}
    except Exception as e:
        return {"id": qid, "status": "error", "reason": f"{type(e).__name__}: {e}", "ts": time.time()}


def apply_checkpoint(db_path: str, queue: str, checkpoint_path: str) -> dict[str, Any]:
    conn = sqlite3.connect(db_path, timeout=60)
    conn.row_factory = sqlite3.Row
    now = time.time()
    updated = skipped = rejected = 0

    with open(checkpoint_path, encoding="utf-8") as f:
        records = [json.loads(ln) for ln in f if ln.strip()]

    valid_topic_idx = taxonomy.topic_index()
    conn.execute("BEGIN IMMEDIATE")
    try:
        for rec in records:
            if rec.get("status") != "ok":
                skipped += 1
                continue
            qid = rec.get("id")
            row = conn.execute("SELECT * FROM questions WHERE id=? AND disabled=0", (qid,)).fetchone()
            if not row:
                skipped += 1
                continue
            d = dict(row)
            if queue in ("p0_real_hs", "p1_tu_rebuild"):
                hs = (rec.get("hs_explanation") or "").strip()
                ok, _why = _validate_generated_hs(d, rec.get("solved_answer") or d["answer"], hs)
                if not ok:
                    rejected += 1
                    continue
                if queue == "p1_tu_rebuild" and ("[图]" in (d.get("explanation") or "") or quality.formula_dropped(d)):
                    # 同时更新干净 explanation + hs_explanation（原值在 gov3_backup 中可回溯）
                    new_qs = quality.score_question({**d, "explanation": hs, "hs_explanation": hs})
                    conn.execute(
                        "UPDATE questions SET explanation=?, hs_explanation=?, has_hs=1, quality_score=?, updated_at=? WHERE id=?",
                        (hs, hs, new_qs, now, qid),
                    )
                else:
                    new_qs = quality.score_question({**d, "hs_explanation": hs})
                    conn.execute(
                        "UPDATE questions SET hs_explanation=?, has_hs=1, quality_score=?, updated_at=? WHERE id=?",
                        (hs, new_qs, now, qid),
                    )
                updated += 1
            elif queue == "p2_tag3_backfill":
                code = rec.get("tag3")
                if code not in valid_topic_idx:
                    rejected += 1
                    continue
                conn.execute("UPDATE questions SET tag3=?, updated_at=? WHERE id=?", (code, now, qid))
                updated += 1
        conn.commit()
    except Exception:
        conn.rollback()
        conn.close()
        raise
    conn.close()
    return {"queue": queue, "updated": updated, "skipped": skipped, "rejected": rejected}


def main() -> None:
    ap = argparse.ArgumentParser(description="Gov3 Phase 2B 盲解校验 hs/公式重建/tag3 补齐管线")
    ap.add_argument("--db", required=True)
    ap.add_argument("--queue", required=True, choices=("p0_real_hs", "p1_tu_rebuild", "p2_tag3_backfill"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--checkpoint", default=None)
    ap.add_argument("--apply-checkpoint", default=None)
    ap.add_argument("--base-url", default=os.environ.get("LLM_RESCUE_BASE_URL") or os.environ.get("LLM_BASE_URL", ""))
    ap.add_argument("--api-key", default=os.environ.get("LLM_RESCUE_API_KEY") or os.environ.get("LLM_API_KEY", ""))
    ap.add_argument("--model", default=os.environ.get("LLM_RESCUE_MODEL") or os.environ.get("LLM_MODEL", ""))
    args = ap.parse_args()

    if args.apply_checkpoint:
        res = apply_checkpoint(args.db, args.queue, args.apply_checkpoint)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return

    conn = sqlite3.connect(args.db, timeout=30)
    conn.row_factory = sqlite3.Row
    items = list_queue(conn, args.queue)
    conn.close()

    if args.dry_run:
        print(
            json.dumps(
                {
                    "queue": args.queue,
                    "mode": "dry_run",
                    "total_candidates": len(items),
                    "sample_ids": [x["id"] for x in items[:15]],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    if not (args.base_url and args.api_key and args.model):
        raise SystemExit("缺少 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL。")
    if not args.checkpoint:
        raise SystemExit("非 dry-run 模式必须提供 --checkpoint 路径。")

    done_ids: set[int] = set()
    if os.path.isfile(args.checkpoint):
        with open(args.checkpoint, encoding="utf-8") as f:
            for ln in f:
                if ln.strip():
                    try:
                        done_ids.add(int(json.loads(ln)["id"]))
                    except Exception:
                        pass

    valid_tag3_by_mod: dict[str, list[tuple[str, str]]] = {}
    for code, info in taxonomy.topic_index().items():
        valid_tag3_by_mod.setdefault(info["module"], []).append((code, info["name"]))

    todo = [x for x in items if x["id"] not in done_ids][: args.limit]
    ok_n = rej_n = err_n = 0
    with open(args.checkpoint, "a", encoding="utf-8") as out_f:
        with ThreadPoolExecutor(max_workers=max(1, min(args.concurrency, 8))) as ex:
            futs = [
                ex.submit(
                    _process_one, row, args.queue,
                    base_url=args.base_url, api_key=args.api_key, model=args.model,
                    valid_tag3_by_mod=valid_tag3_by_mod,
                )
                for row in todo
            ]
            for fut in as_completed(futs):
                rec = fut.result()
                st = rec.get("status")
                if st == "ok":
                    ok_n += 1
                elif st in ("rejected", "unsolvable"):
                    rej_n += 1
                else:
                    err_n += 1
                out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                out_f.flush()

    print(
        json.dumps(
            {"queue": args.queue, "ok": ok_n, "rejected": rej_n, "error": err_n, "checkpoint": args.checkpoint},
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
