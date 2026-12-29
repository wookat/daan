#!/usr/bin/env python3
"""将子智能体生成的 208 题结构化 Rubric 安全写入 shenlun_questions.rubric_json（幂等、零硬删、自动校验）。"""
from __future__ import annotations

import argparse
import json
import sqlite3


def apply_rubrics(db_path: str, input_path: str, *, apply: bool = False) -> dict:
    with open(input_path, encoding="utf-8") as f:
        records = [json.loads(ln) for ln in f if ln.strip()]

    conn = sqlite3.connect(db_path, timeout=60)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=60000")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(shenlun_questions)").fetchall()}
    if "rubric_json" not in cols and apply:
        conn.execute("ALTER TABLE shenlun_questions ADD COLUMN rubric_json TEXT")

    updated = skipped = invalid = 0
    if apply:
        conn.execute("BEGIN IMMEDIATE")
    try:
        for rec in records:
            qid = rec.get("id")
            rubric = rec.get("rubric")
            if not qid or not isinstance(rubric, dict) or not rubric.get("max_score"):
                invalid += 1
                continue
            fs = rubric.get("format_spec") or {}
            if fs.get("style") == "none" or str(rubric.get("doc_type") or "").strip().lower() in ("none", "无", "无文种"):
                rubric["doc_type"] = ""
            row = conn.execute("SELECT id FROM shenlun_questions WHERE id=?", (int(qid),)).fetchone()
            if not row:
                skipped += 1
                continue
            if apply:
                conn.execute(
                    "UPDATE shenlun_questions SET rubric_json=? WHERE id=?",
                    (json.dumps(rubric, ensure_ascii=False), int(qid)),
                )
            updated += 1
        if apply:
            conn.commit()
    except Exception:
        if apply:
            conn.rollback()
        conn.close()
        raise
    conn.close()
    return {"mode": "apply" if apply else "dry_run", "input": len(records), "updated": updated, "skipped": skipped, "invalid": invalid}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--input", required=True)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    print(json.dumps(apply_rubrics(args.db, args.input, apply=args.apply), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
