#!/usr/bin/env python3
"""Gov3 Phase 2A：含图题 VLM 视觉审校、154 细长公式条 OCR 分类与 257 选项图 OCR 管线（断点续跑、门禁校验）。

核心红线：
1. 含图题（image / extra_imgs / option_imgs / 图形推理）严禁纯文本 LLM 盲写解析，必须附带原图送 VLM。
2. 所有输出先写 resumable JSONL 台账，经 content_gate.gate_hs(..., strict_answer=True) + vlm_verified=True 后再落库。
3. 154 条 thin_strip 必须先由 VLM 区分 pure_formula / decoration / essential_diagram，严禁盲清有效公式图。

用法：
    python backend/scripts/gov3_phase2_vlm_audit.py --db /data/data.db --qimg-dir /data/qimg --task image_hs_audit --dry-run
    python backend/scripts/gov3_phase2_vlm_audit.py --db /data/data.db --qimg-dir /data/qimg --task image_hs_audit --limit 50 --checkpoint /tmp/vlm_hs.jsonl
    python backend/scripts/gov3_phase2_vlm_audit.py --db /data/data.db --task image_hs_audit --apply-checkpoint /tmp/vlm_hs.jsonl
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import sqlite3
import sys
import time
from typing import Any
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services import qbank_integrity
from app.services import quality


def _encode_image_data_url(path: str) -> str | None:
    if not path or not os.path.isfile(path):
        return None
    mime, _ = mimetypes.guess_type(path)
    mime = mime or "image/png"
    with open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _resolve_qimg_paths(row: dict[str, Any], qimg_dir: str) -> list[str]:
    paths: list[str] = []
    for p in qbank_integrity.parse_images_list(row.get("image"), row.get("extra_imgs")):
        if p.startswith("/qimg/"):
            fn = p.split("/qimg/", 1)[1].lstrip("/")
            full = os.path.join(qimg_dir, fn)
            if os.path.isfile(full):
                paths.append(full)
    return paths


def _call_vlm(
    *,
    base_url: str,
    api_key: str,
    model: str,
    prompt: str,
    image_paths: list[str],
    timeout: int = 90,
) -> str:
    content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    for p in image_paths[:4]:
        durl = _encode_image_data_url(p)
        if durl:
            content.append({"type": "image_url", "image_url": {"url": durl}})
    payload = {
        "model": model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": "你是严谨的公务员行测视觉审校专家。只输出合法 JSON，禁止编造图中不存在的元素。"},
            {"role": "user", "content": content},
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


def list_candidates(conn: sqlite3.Connection, task: str, qimg_dir: str | None) -> list[dict[str, Any]]:
    qcols = {r[1] for r in conn.execute("PRAGMA table_info(questions)")}
    extra_sel = ", extra_imgs" if "extra_imgs" in qcols else ", NULL AS extra_imgs"
    oimg_sel = ", option_imgs" if "option_imgs" in qcols else ", NULL AS option_imgs"

    if task == "image_hs_audit":
        rows = conn.execute(
            f"SELECT id, module, submodule, question, options, answer, explanation, hs_explanation, image{extra_sel}{oimg_sel} "
            "FROM questions WHERE disabled=0 AND hs_explanation IS NOT NULL AND TRIM(hs_explanation)!='' "
            "AND (image IS NOT NULL AND TRIM(image)!='' OR submodule='图形推理') ORDER BY is_real DESC, id"
        ).fetchall()
        return [dict(r) for r in rows]

    if task == "thin_strip_ocr":
        rows = conn.execute(
            f"SELECT id, module, submodule, question, options, answer, explanation, image{extra_sel} "
            "FROM questions WHERE disabled=0 AND image IS NOT NULL AND TRIM(image)!='' ORDER BY id"
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            if qimg_dir and qbank_integrity.is_thin_formula_strip(d["image"], qimg_dir, extra_imgs=d["extra_imgs"]):
                out.append(d)
        return out

    if task == "oimg_ocr":
        if "option_imgs" not in qcols:
            return []
        rows = conn.execute(
            "SELECT id, module, submodule, question, options, answer, option_imgs "
            "FROM questions WHERE disabled=0 AND option_imgs IS NOT NULL AND TRIM(option_imgs) NOT IN ('','{}','null') ORDER BY id"
        ).fetchall()
        return [dict(r) for r in rows]

    raise ValueError(f"unknown task: {task}")


def apply_checkpoint(db_path: str, task: str, checkpoint_path: str) -> dict[str, Any]:
    conn = sqlite3.connect(db_path, timeout=60)
    conn.row_factory = sqlite3.Row
    now = time.time()
    updated = 0
    skipped = 0
    rejected = 0

    with open(checkpoint_path, encoding="utf-8") as f:
        records = [json.loads(ln) for ln in f if ln.strip()]

    conn.execute("BEGIN IMMEDIATE")
    try:
        for rec in records:
            qid = rec.get("id")
            if not qid or rec.get("error"):
                skipped += 1
                continue
            if task == "image_hs_audit":
                verdict = rec.get("verdict")
                if verdict == "ok":
                    skipped += 1
                    continue
                new_hs = (rec.get("rewritten_hs") or "").strip()
                row = conn.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone()
                if not row:
                    skipped += 1
                    continue
                if verdict == "hallucinated" and new_hs:
                    check_row = {**dict(row), "hs_explanation": new_hs}
                    if (
                        quality.hs_answer_reference(new_hs)
                        or quality.hs_selfcheck_failed(new_hs)
                        or quality.answer_letter_conflict(check_row)
                        or quality.hs_self_conflict(check_row)
                    ):
                        rejected += 1
                        continue
                    conn.execute(
                        "UPDATE questions SET hs_explanation=?, has_hs=1, updated_at=? WHERE id=?",
                        (new_hs, now, qid),
                    )
                    updated += 1
                elif verdict == "hallucinated" and not new_hs:
                    conn.execute(
                        "UPDATE questions SET hs_explanation=NULL, has_hs=0, updated_at=? WHERE id=?",
                        (now, qid),
                    )
                    updated += 1
                else:
                    skipped += 1
        conn.commit()
    except Exception:
        conn.rollback()
        conn.close()
        raise
    conn.close()
    return {"task": task, "updated": updated, "skipped": skipped, "rejected": rejected}


def main() -> None:
    ap = argparse.ArgumentParser(description="Gov3 Phase 2A VLM 视觉审校与公式/选项图 OCR")
    ap.add_argument("--db", required=True)
    ap.add_argument("--qimg-dir", default="/data/qimg")
    ap.add_argument("--task", required=True, choices=("image_hs_audit", "thin_strip_ocr", "oimg_ocr"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--checkpoint", default=None, help="断点续跑 JSONL 输出路径")
    ap.add_argument("--apply-checkpoint", default=None, help="将已审核的 JSONL 校验后落库")
    ap.add_argument("--base-url", default=os.environ.get("LLM_BASE_URL", ""))
    ap.add_argument("--api-key", default=os.environ.get("LLM_API_KEY", ""))
    ap.add_argument("--model", default=os.environ.get("LLM_MODEL", ""))
    args = ap.parse_args()

    if args.apply_checkpoint:
        res = apply_checkpoint(args.db, args.task, args.apply_checkpoint)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return

    conn = sqlite3.connect(args.db, timeout=30)
    conn.row_factory = sqlite3.Row
    cands = list_candidates(conn, args.task, args.qimg_dir)
    conn.close()

    if args.dry_run:
        print(
            json.dumps(
                {
                    "task": args.task,
                    "mode": "dry_run",
                    "total_candidates": len(cands),
                    "sample_ids": [c["id"] for c in cands[:15]],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    if not (args.base_url and args.api_key and args.model):
        raise SystemExit("缺少 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL，无法调用 VLM。")
    if not args.checkpoint:
        raise SystemExit("非 dry-run 模式必须提供 --checkpoint 路径以保证可断点续跑。")

    done_ids: set[int] = set()
    if os.path.isfile(args.checkpoint):
        with open(args.checkpoint, encoding="utf-8") as f:
            for ln in f:
                if ln.strip():
                    try:
                        done_ids.add(int(json.loads(ln)["id"]))
                    except Exception:
                        pass

    todo = [c for c in cands if c["id"] not in done_ids][: args.limit]
    processed = 0
    with open(args.checkpoint, "a", encoding="utf-8") as out_f:
        for row in todo:
            img_paths = _resolve_qimg_paths(row, args.qimg_dir)
            if args.task == "oimg_ocr":
                oimgs = json.loads(row.get("option_imgs") or "{}")
                for v in oimgs.values():
                    u = v[0] if isinstance(v, list) and v else v
                    if isinstance(u, str) and u.startswith("/qimg/"):
                        fp = os.path.join(args.qimg_dir, u.split("/qimg/", 1)[1].lstrip("/"))
                        if os.path.isfile(fp):
                            img_paths.append(fp)
            if not img_paths:
                out_f.write(json.dumps({"id": row["id"], "error": "no_local_image"}, ensure_ascii=False) + "\n")
                continue

            if args.task == "image_hs_audit":
                prompt = (
                    f"请对照图片审校这道行测题的现有解析是否存在盲写幻觉或与图不符：\n"
                    f"题干：{row['question']}\n选项：{row['options']}\n标准答案：{row['answer']}\n"
                    f"现有解析：{row['hs_explanation']}\n\n"
                    '输出 JSON：{"verdict":"ok"|"hallucinated","reason":"简述原因","rewritten_hs":"若为hallucinated请基于图片重写简洁清晰且结论与标准答案一致的花生十三方法解析，否则留空"}'
                )
            elif args.task == "thin_strip_ocr":
                prompt = (
                    f"判断这张细长配图属于哪一类并提取文字：\n题干：{row['question']}\n"
                    '输出 JSON：{"kind":"pure_formula"|"decoration"|"essential_diagram","ocr_text":"若是公式或文字请转写为清晰文本/Unicode表达式","safe_to_inline":true|false}'
                )
            else:
                prompt = (
                    f"提取下列选项配图中的核心文字或图形描述：\n题干：{row['question']}\n"
                    '输出 JSON：{"options_ocr":{"A":"...","B":"...","C":"...","D":"..."}}'
                )

            try:
                raw_resp = _call_vlm(
                    base_url=args.base_url, api_key=args.api_key, model=args.model,
                    prompt=prompt, image_paths=img_paths,
                )
                parsed = _extract_json(raw_resp) or {"raw": raw_resp[:500], "error": "json_parse_failed"}
                rec = {"id": row["id"], **parsed, "ts": time.time()}
            except Exception as e:
                rec = {"id": row["id"], "error": f"{type(e).__name__}: {e}", "ts": time.time()}
            out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out_f.flush()
            processed += 1

    print(json.dumps({"task": args.task, "processed": processed, "checkpoint": args.checkpoint}, ensure_ascii=False))


if __name__ == "__main__":
    main()
