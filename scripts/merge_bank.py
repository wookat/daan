#!/usr/bin/env python3
"""合并题库批次到 knowledge/questions_bank.jsonl：共享质量门禁（qbank_integrity）规范化 + 结构拦截 + 按题干去重。

用法: merge_bank.py file1.jsonl [file2 ...]
"""
import collections
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BACKEND_DIR = os.path.join(ROOT, "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.services import qbank_integrity  # noqa: E402

BANK = os.path.join(ROOT, "knowledge", "questions_bank.jsonl")
MODS = set(qbank_integrity.VALID_MODULES)


def merge_files(file_paths: list[str], bank_path: str = BANK) -> dict:
    existing = [json.loads(line) for line in open(bank_path, encoding="utf-8") if line.strip()]
    seen = {q["question"] for q in existing}
    merged = list(existing)
    bad = dup = incoming = normalized = 0
    reject_reasons: collections.Counter = collections.Counter()

    for f in file_paths:
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    raw = json.loads(line)
                except json.JSONDecodeError:
                    bad += 1
                    reject_reasons["json_decode_error"] += 1
                    continue
                incoming += 1
                if "\\frac" in line:
                    bad += 1
                    reject_reasons["raw_latex_frac"] += 1
                    continue
                q, actions = qbank_integrity.normalize_question(raw)
                if actions:
                    normalized += 1
                ok_basic = (
                    q.get("module") in MODS
                    and q.get("question")
                    and isinstance(q.get("options"), dict)
                    and set(q["options"]) >= {"A", "B", "C", "D"}
                    and q.get("answer") in q["options"]
                    and q.get("source")
                    and q.get("explanation")
                )
                if not ok_basic:
                    bad += 1
                    reject_reasons["basic_schema"] += 1
                    continue
                insp = qbank_integrity.inspect_question(q)
                if insp["hard_errors"]:
                    bad += 1
                    reject_reasons[insp["hard_errors"][0]] += 1
                    continue
                if q["question"] in seen:
                    dup += 1
                    continue
                seen.add(q["question"])
                merged.append(q)

    with open(bank_path, "w", encoding="utf-8") as out:
        for q in merged:
            out.write(json.dumps(q, ensure_ascii=False) + "\n")
    return {
        "incoming": incoming,
        "bad": bad,
        "dup": dup,
        "normalized": normalized,
        "total": len(merged),
        "reject_reasons": dict(reject_reasons),
        "modules": dict(collections.Counter(q["module"] for q in merged)),
    }


def main() -> None:
    res = merge_files(sys.argv[1:])
    print(
        f"incoming={res['incoming']} bad={res['bad']} dup={res['dup']} "
        f"normalized={res['normalized']} total={res['total']}"
    )
    if res["reject_reasons"]:
        print("reject_reasons:", res["reject_reasons"])
    print(res["modules"])


if __name__ == "__main__":
    main()
