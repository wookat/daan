#!/usr/bin/env python3
"""Gov3 Phase 2 子智能体产出统一门禁校验与安全落库工具（零硬删、全量备份、幂等）。

支持 task 类型（--task）：
- conflict_adjudication: 53 组答案冲突重复簇裁决（修错答/软折叠重复/保持独立）
- tier_c_papers: 2 套超长合卷拆分或分级处理
- image_hs_audit: 245 道含图题多模态视觉审校与重写（仅接受视觉复核通过项）
- thin_strip_ocr: 638 张细长公式条（覆盖 1,302 题）分类与纯公式文本化 / 冗余图清理
- oimg_ocr: 553 道选项图 OCR 补齐缺失选项文本（保留原 option_imgs）
- tag3_d0: 活跃题缺失 tag3 批量回填（严格校验合法 taxonomy code）
- tag3_d2_rescue: 待审池 d2 归类+可解性复核（合法干净题升活 disabled=0，确认残缺退回 disabled=1）
- hs_backfill: 真题 hs_explanation 盲解补全（严格过 R8/R9/R11/R17 四方一致门禁）
- tu_rebuild: 安全 [图]/丢公式解析重写（同步更新 explanation 与 hs_explanation）

用法：
    python backend/scripts/gov3_apply_subagent_results.py --db /data/data.db --task conflict_adjudication --input results.jsonl --apply
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import os
import re
import sqlite3
import sys
import time
from typing import Any

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services import qbank_integrity
from app.services import quality
from app.services import taxonomy


def _norm_ans(raw: Any) -> str:
    return "".join(sorted({c for c in str(raw or "").strip().upper() if "A" <= c <= "Z"}))


def _ensure_backup(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS gov3_backup_20261226 (
            table_name TEXT NOT NULL,
            row_id INTEGER NOT NULL,
            phase TEXT NOT NULL,
            reason TEXT NOT NULL,
            before_json TEXT NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (table_name, row_id)
        )"""
    )


def _normalize_hs_newlines(hs: str) -> str:
    return re.sub(r"\\n(?![a-zA-Z])", "\n", hs or "")


def _validate_hs(row: dict[str, Any], hs: str, solved_ans: str | None = None, *, is_vlm: bool = False) -> tuple[bool, str]:
    hs_clean = quality.sanitize_hs(_normalize_hs_newlines(hs))
    if not hs_clean or len(hs_clean) < 30:
        return False, "too_short_or_selfcheck"
    ans = _norm_ans(row.get("answer"))
    if solved_ans:
        s_ans = _norm_ans(solved_ans)
        if ans and s_ans and s_ans != ans:
            return False, f"blind_solve_mismatch:{s_ans}!={ans}"
    if quality.hs_answer_reference(hs_clean) or quality.hs_selfcheck_failed(hs_clean):
        return False, "r8_leak"
    if quality.hollow_exclusion(hs_clean):
        return False, "r9_hollow"
    if not is_vlm and quality.arith_suspect(hs_clean):
        return False, "r11_arith"
    chk = {**row, "explanation": "", "hs_explanation": hs_clean}
    if quality.answer_letter_conflict(chk) or quality.hs_self_conflict(chk):
        return False, "r17_conflict"
    return True, "ok"


def apply_results(db_path: str, task: str, input_path: str, *, apply: bool = False) -> dict[str, Any]:
    with open(input_path, encoding="utf-8") as f:
        if input_path.endswith(".json"):
            raw = json.load(f)
            records = raw if isinstance(raw, list) else raw.get("items", [])
        else:
            records = [json.loads(ln) for ln in f if ln.strip()]

    conn = sqlite3.connect(db_path, timeout=60)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=60000")
    if apply:
        _ensure_backup(conn)

    valid_topics = taxonomy.topic_index()
    stats: Counter[str] = Counter()
    rejected_samples: list[dict[str, Any]] = []
    now = time.time()
    backups: list[tuple] = []

    def _rej(qid: Any, reason: str) -> None:
        stats[f"rej:{reason}"] += 1
        if len(rejected_samples) < 20:
            rejected_samples.append({"id": qid, "reason": reason})

    if apply:
        conn.execute("BEGIN IMMEDIATE")
    try:
        for rec in records:
            if task == "conflict_adjudication":
                cid = rec.get("cluster_id")
                verdict = rec.get("verdict")  # merge | separate | both_broken
                keeper_id = rec.get("keeper_id")
                correct_ans = _norm_ans(rec.get("correct_answer"))
                fold_ids = [int(x) for x in (rec.get("fold_ids") or []) if str(x).isdigit()]
                if verdict == "separate":
                    stats["conflict_kept_separate"] += 1
                    if apply and cid:
                        conn.execute("UPDATE dup_clusters SET status='ignored' WHERE cluster_id=?", (int(cid),))
                    continue
                if verdict == "both_broken":
                    for qid in [int(x) for x in (rec.get("all_ids") or []) if str(x).isdigit()]:
                        row = conn.execute("SELECT id, disabled FROM questions WHERE id=?", (qid,)).fetchone()
                        if row and row["disabled"] == 0:
                            stats["conflict_disabled_broken"] += 1
                            if apply:
                                backups.append(("questions", qid, "p2_conflict", "both_broken", json.dumps(dict(row)), now))
                                conn.execute("UPDATE questions SET disabled=1, updated_at=? WHERE id=?", (now, qid))
                    if apply and cid:
                        conn.execute("UPDATE dup_clusters SET status='resolved' WHERE cluster_id=?", (int(cid),))
                    continue
                if verdict == "merge" and keeper_id and correct_ans:
                    krow = conn.execute("SELECT id, answer, options, disabled FROM questions WHERE id=?", (int(keeper_id),)).fetchone()
                    if not krow:
                        _rej(keeper_id, "keeper_not_found")
                        continue
                    opts = json.loads(krow["options"] or "{}")
                    if any(ch not in opts for ch in correct_ans):
                        _rej(keeper_id, "ans_not_in_opts")
                        continue
                    stats["conflict_merged_clusters"] += 1
                    if apply:
                        if _norm_ans(krow["answer"]) != correct_ans:
                            backups.append(("questions", int(keeper_id), "p2_conflict", "ans_fix", json.dumps(dict(krow)), now))
                            conn.execute(
                                "UPDATE questions SET answer=?, hs_explanation=NULL, has_hs=0, updated_at=? WHERE id=?",
                                (correct_ans, now, int(keeper_id)),
                            )
                            stats["conflict_keeper_ans_fixed"] += 1
                        for fid in fold_ids:
                            if fid == int(keeper_id):
                                continue
                            frow = conn.execute("SELECT id, disabled, canonical_id FROM questions WHERE id=?", (fid,)).fetchone()
                            if frow:
                                backups.append(("questions", fid, "p2_conflict", f"folded_to:{keeper_id}", json.dumps(dict(frow)), now))
                                conn.execute(
                                    "UPDATE questions SET disabled=1, canonical_id=?, updated_at=? WHERE id=?",
                                    (int(keeper_id), now, fid),
                                )
                                stats["conflict_folded_dups"] += 1
                        if cid:
                            conn.execute("UPDATE dup_clusters SET status='resolved' WHERE cluster_id=?", (int(cid),))
                else:
                    _rej(cid, "invalid_verdict")

            elif task == "image_hs_audit":
                qid = rec.get("id")
                verdict = rec.get("verdict")  # ok | rewritten | clear_hs | disable_question
                row = conn.execute("SELECT * FROM questions WHERE id=? AND disabled=0", (qid,)).fetchone()
                if not row:
                    stats["skipped_inactive"] += 1
                    continue
                d = dict(row)
                if verdict == "ok":
                    stats["img_hs_verified_ok"] += 1
                elif verdict == "rewritten":
                    new_hs = (rec.get("rewritten_hs") or "").strip()
                    ok, why = _validate_hs(d, new_hs, rec.get("solved_answer"), is_vlm=True)
                    if not ok:
                        _rej(qid, why)
                        continue
                    stats["img_hs_rewritten"] += 1
                    if apply:
                        hs_clean = quality.sanitize_hs(_normalize_hs_newlines(new_hs))
                        backups.append(("questions", qid, "p2_vlm_hs", "vlm_rewrite", json.dumps({"hs_explanation": d["hs_explanation"]}, ensure_ascii=False), now))
                        qs = quality.score_question({**d, "hs_explanation": hs_clean})
                        conn.execute(
                            "UPDATE questions SET hs_explanation=?, has_hs=1, quality_score=?, updated_at=? WHERE id=?",
                            (hs_clean, qs, now, qid),
                        )
                elif verdict == "clear_hs":
                    stats["img_hs_cleared"] += 1
                    if apply:
                        backups.append(("questions", qid, "p2_vlm_hs", "vlm_clear_hallucination", json.dumps({"hs_explanation": d["hs_explanation"]}, ensure_ascii=False), now))
                        qs = quality.score_question({**d, "hs_explanation": ""})
                        conn.execute(
                            "UPDATE questions SET hs_explanation=NULL, has_hs=0, quality_score=?, updated_at=? WHERE id=?",
                            (qs, now, qid),
                        )
                elif verdict == "disable_question":
                    stats["img_hs_disabled_broken"] += 1
                    if apply:
                        backups.append(("questions", qid, "p2_vlm_hs", "vlm_broken_image_q", json.dumps({"disabled": d["disabled"]}), now))
                        conn.execute("UPDATE questions SET disabled=1, updated_at=? WHERE id=?", (now, qid))

            elif task == "thin_strip_ocr":
                kind = rec.get("kind")  # decoration_redundant | pure_formula | essential_diagram
                qids = [int(x) for x in (rec.get("qids") or []) if str(x).isdigit()]
                ocr_text = (rec.get("ocr_text") or "").strip()
                if kind == "essential_diagram":
                    stats["thin_kept_essential"] += len(qids)
                    continue
                if kind == "decoration_redundant":
                    for qid in qids:
                        row = conn.execute("SELECT id, image, question FROM questions WHERE id=? AND disabled=0", (qid,)).fetchone()
                        if not row or not row["image"]:
                            continue
                        stats["thin_cleared_decoration"] += 1
                        if apply:
                            backups.append(("questions", qid, "p2_thin", "clear_decoration", json.dumps({"image": row["image"]}), now))
                            conn.execute("UPDATE questions SET image=NULL, updated_at=? WHERE id=?", (now, qid))
                elif kind == "pure_formula":
                    # 保守策略：仅当 ocr_text 非空且无歧义时保留公式信息（若原题干已经包含该数字/符号则直接清冗余图，否则保留原图不冒进破坏公式显示）
                    for qid in qids:
                        row = conn.execute("SELECT id, image, question FROM questions WHERE id=? AND disabled=0", (qid,)).fetchone()
                        if not row or not row["image"]:
                            continue
                        norm_ocr = re.sub(r"\s+", "", ocr_text)
                        norm_q = re.sub(r"\s+", "", row["question"] or "")
                        if norm_ocr and len(norm_ocr) >= 2 and norm_ocr in norm_q:
                            stats["thin_cleared_already_in_stem"] += 1
                            if apply:
                                backups.append(("questions", qid, "p2_thin", "formula_already_in_stem", json.dumps({"image": row["image"]}), now))
                                conn.execute("UPDATE questions SET image=NULL, updated_at=? WHERE id=?", (now, qid))
                        else:
                            stats["thin_kept_formula_visual"] += 1

            elif task == "oimg_ocr":
                qid = rec.get("id")
                opts_ocr = rec.get("options_ocr") or {}
                if not isinstance(opts_ocr, dict) or not opts_ocr:
                    stats["oimg_skipped_empty"] += 1
                    continue
                row = conn.execute("SELECT * FROM questions WHERE id=? AND disabled=0", (qid,)).fetchone()
                if not row:
                    continue
                d = dict(row)
                # 图形推理严禁把视觉规律描述填进选项文本（避免剧透规律或遮挡选项图）
                if (d.get("submodule") or "").strip() == "图形推理":
                    stats["oimg_skipped_tuxing"] += 1
                    continue
                visual_desc_re = re.compile(
                    r"(?:饼图|折线|柱状|条形图|扇区|阴影|斜升|斜降|半圆|图案|对称|顺时针|逆时针|凹弧|凹谷|折凹|直线段|曲线)"
                )
                cur_opts = json.loads(d.get("options") or "{}")
                if not isinstance(cur_opts, dict):
                    cur_opts = {}
                changed = False
                for k, v in opts_ocr.items():
                    ku = str(k).strip().upper()
                    vs = str(v or "").strip()
                    if (
                        ku in ("A", "B", "C", "D")
                        and vs
                        and not visual_desc_re.search(vs)
                        and not str(cur_opts.get(ku) or "").strip()
                    ):
                        cur_opts[ku] = vs[:120]
                        changed = True
                if changed:
                    stats["oimg_opts_filled"] += 1
                    if apply:
                        new_oj = json.dumps({k: cur_opts[k] for k in sorted(cur_opts)}, ensure_ascii=False)
                        backups.append(("questions", qid, "p2_oimg", "oimg_ocr_fill", json.dumps({"options": d["options"]}, ensure_ascii=False), now))
                        qs = quality.score_question({**d, "options": new_oj})
                        conn.execute(
                            "UPDATE questions SET options=?, quality_score=?, updated_at=? WHERE id=?",
                            (new_oj, qs, now, qid),
                        )
                else:
                    stats["oimg_already_had_text"] += 1

            elif task == "tag3_d0":
                qid = rec.get("id")
                code = str(rec.get("tag3") or "").strip()
                if code not in valid_topics:
                    _rej(qid, f"invalid_tag3:{code}")
                    continue
                row = conn.execute("SELECT id, module, submodule, tag3 FROM questions WHERE id=? AND disabled=0", (qid,)).fetchone()
                if not row:
                    continue
                info = valid_topics[code]
                if info["module"] != row["module"]:
                    _rej(qid, f"mod_mismatch:{info['module']}!={row['module']}")
                    continue
                if row["tag3"] == code:
                    stats["tag3_d0_unchanged"] += 1
                    continue
                stats["tag3_d0_updated"] += 1
                if apply:
                    backups.append(("questions", qid, "p2_tag3_d0", "tag3_backfill", json.dumps({"tag3": row["tag3"], "submodule": row["submodule"]}, ensure_ascii=False), now))
                    sub_new = row["submodule"] or info["group_name"]
                    conn.execute(
                        "UPDATE questions SET tag3=?, submodule=?, updated_at=? WHERE id=?",
                        (code, sub_new, now, qid),
                    )

            elif task == "tag3_d2_rescue":
                qid = rec.get("id")
                verdict = rec.get("verdict") or "ok"  # ok | broken
                code = str(rec.get("tag3") or "").strip()
                row = conn.execute("SELECT * FROM questions WHERE id=? AND disabled=2", (qid,)).fetchone()
                if not row:
                    continue
                d = dict(row)
                if verdict == "broken":
                    stats["d2_subagent_retired_broken"] += 1
                    if apply:
                        backups.append(("questions", qid, "p2_d2_rescue", "broken_by_audit", json.dumps({"disabled": 2}), now))
                        conn.execute("UPDATE questions SET disabled=1, updated_at=? WHERE id=?", (now, qid))
                    continue
                if code not in valid_topics:
                    _rej(qid, f"invalid_tag3:{code}")
                    continue
                info = valid_topics[code]
                # 允许跨模块纠偏或同模块回填，但必须过 inspect_question 零 hard_errors
                norm_d = {**d, "module": info["module"], "submodule": info["group_name"], "tag3": code}
                insp = qbank_integrity.inspect_question(norm_d)
                if insp["hard_errors"]:
                    stats["d2_gate_retired_hard_err"] += 1
                    if apply:
                        backups.append(("questions", qid, "p2_d2_rescue", insp["hard_errors"][0], json.dumps({"disabled": 2}), now))
                        conn.execute("UPDATE questions SET disabled=1, updated_at=? WHERE id=?", (now, qid))
                    continue
                stats["d2_promoted_active"] += 1
                if apply:
                    qt = d.get("question_type") or ("多选题" if len(_norm_ans(d.get("answer"))) >= 2 else "单选题")
                    qs = quality.score_question(norm_d)
                    backups.append(("questions", qid, "p2_d2_rescue", "promoted_active", json.dumps({"disabled": 2, "module": d["module"], "submodule": d["submodule"], "tag3": d["tag3"]}, ensure_ascii=False), now))
                    conn.execute(
                        "UPDATE questions SET disabled=0, module=?, submodule=?, tag3=?, question_type=?, quality_score=?, updated_at=? WHERE id=?",
                        (info["module"], info["group_name"], code, qt, qs, now, qid),
                    )

            elif task in ("hs_backfill", "tu_rebuild"):
                qid = rec.get("id")
                solvable = rec.get("solvable", True)
                if not solvable:
                    stats["hs_marked_unsolvable"] += 1
                    continue
                row = conn.execute("SELECT * FROM questions WHERE id=? AND disabled=0", (qid,)).fetchone()
                if not row:
                    continue
                d = dict(row)
                # 严禁纯文本写入含图题
                has_img = bool(
                    qbank_integrity.parse_images_list(d.get("image"), d.get("extra_imgs"))
                    or (d.get("option_imgs") and str(d.get("option_imgs")).strip() not in ("", "{}", "null"))
                    or (d.get("submodule") or "").strip() == "图形推理"
                )
                if has_img:
                    _rej(qid, "has_img_blocked")
                    continue
                hs_raw = (rec.get("hs_explanation") or "").strip()
                ok, why = _validate_hs(d, hs_raw, rec.get("solved_answer"), is_vlm=False)
                if not ok:
                    _rej(qid, why)
                    continue
                hs_clean = quality.sanitize_hs(_normalize_hs_newlines(hs_raw))
                if task == "tu_rebuild" or ("[图]" in (d.get("explanation") or "") or quality.formula_dropped(d)):
                    stats["hs_and_tu_updated"] += 1
                    if apply:
                        backups.append(("questions", qid, f"p2_{task}", "hs_and_tu_rebuild", json.dumps({"explanation": d["explanation"], "hs_explanation": d["hs_explanation"]}, ensure_ascii=False), now))
                        qs = quality.score_question({**d, "explanation": hs_clean, "hs_explanation": hs_clean})
                        conn.execute(
                            "UPDATE questions SET explanation=?, hs_explanation=?, has_hs=1, quality_score=?, updated_at=? WHERE id=?",
                            (hs_clean, hs_clean, qs, now, qid),
                        )
                else:
                    stats["hs_backfilled"] += 1
                    if apply:
                        backups.append(("questions", qid, f"p2_{task}", "hs_backfill", json.dumps({"hs_explanation": d["hs_explanation"]}, ensure_ascii=False), now))
                        qs = quality.score_question({**d, "hs_explanation": hs_clean})
                        conn.execute(
                            "UPDATE questions SET hs_explanation=?, has_hs=1, quality_score=?, updated_at=? WHERE id=?",
                            (hs_clean, qs, now, qid),
                        )

            elif task == "tier_c_papers":
                # 支持对超长合卷执行 tier 升级（如真实 150-200 题综合卷标为 B）或拆分为子卷（不硬删旧卷）
                pid = int(rec["pid"])
                action = rec.get("action")  # keep_tier_b | split | retire
                prow = conn.execute("SELECT * FROM exam_papers WHERE id=?", (pid,)).fetchone()
                if not prow:
                    continue
                if action == "keep_tier_b":
                    stats["tier_c_promoted_b"] += 1
                    if apply:
                        backups.append(("exam_papers", pid, "p2_tier_c", "promote_b", json.dumps({"tier": prow["tier"]}), now))
                        conn.execute("UPDATE exam_papers SET tier='B' WHERE id=?", (pid,))
                elif action == "retire":
                    stats["tier_c_retired"] += 1
                    if apply:
                        backups.append(("exam_papers", pid, "p2_tier_c", "retire", json.dumps({"kind": prow["kind"], "tier": prow["tier"]}), now))
                        conn.execute("UPDATE exam_papers SET kind='retired', tier='C' WHERE id=?", (pid,))
                elif action == "trim_qids":
                    keep_qids = [int(x) for x in (rec.get("keep_qids") or [])]
                    if len(keep_qids) >= 60:
                        stats["tier_c_trimmed"] += 1
                        new_tier = rec.get("new_tier") or "A"
                        if apply:
                            backups.append(("exam_papers", pid, "p2_tier_c", "trim_qids", json.dumps({"question_ids": prow["question_ids"], "tier": prow["tier"]}), now))
                            conn.execute(
                                "UPDATE exam_papers SET question_ids=?, tier=? WHERE id=?",
                                (json.dumps(keep_qids), new_tier, pid),
                            )

        if apply:
            if backups:
                conn.executemany(
                    "INSERT OR IGNORE INTO gov3_backup_20261226 "
                    "(table_name, row_id, phase, reason, before_json, created_at) VALUES (?,?,?,?,?,?)",
                    backups,
                )
            conn.commit()
    except Exception:
        if apply:
            conn.rollback()
        conn.close()
        raise
    conn.close()
    return {
        "mode": "apply" if apply else "dry_run",
        "task": task,
        "input_records": len(records),
        "counts": dict(sorted(stats.items())),
        "rejected_samples": rejected_samples,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Gov3 Phase 2 子智能体产出统一门禁落库工具")
    ap.add_argument("--db", required=True)
    ap.add_argument(
        "--task",
        required=True,
        choices=(
            "conflict_adjudication", "tier_c_papers", "image_hs_audit",
            "thin_strip_ocr", "oimg_ocr", "tag3_d0", "tag3_d2_rescue",
            "hs_backfill", "tu_rebuild",
        ),
    )
    ap.add_argument("--input", required=True, help="JSON 或 JSONL 产出文件路径")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    res = apply_results(args.db, args.task, args.input, apply=args.apply)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
