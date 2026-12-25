#!/usr/bin/env python3
"""存量解析含 [图] 算式占位符的渐进式离线修复 CLI。

策略：
1. 仅扫描活跃题（disabled=0）且 `explanation`（或 `hs_explanation`）含 `[图]`。
2. 优先按热度排序（--hot-only：错题本出现次数 DESC、全站作答数 DESC），确保先消灭用户最高频碰到的 `[图]`。
3. 将原题干、本地材料/图形配图（多模态读图）、选项、标准答案与含 `[图]` 的原解析交由高速非思考通道重建为清晰纯文本算式与步骤：
   - 严禁编造题干/图片/原解析中未出现的数据（无法还原时返回 UNREPAIRABLE 跳过）；
   - 严格通过本地质量闸（无 `[图]`、无原始 LaTeX、无空泛公式复读、与标准答案无冲突）才落盘更新 `questions.explanation`，
     并同步刷新 `mistakes.explanation` 中已缓存的 `[图]` 副本，避免刷题/模考/PDF/SEO 详情页与存量错题本继续暴露 `[图]`。
4. 天然断点续跑：落盘后该题已不含 `[图]`，重跑自动跳过。

用法：
  python scripts/repair_tu_explanations.py --db /data/data.db --hot-only --dry-run --limit 20
  python scripts/repair_tu_explanations.py --db /data/data.db --hot-only --apply --workers 8
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import mimetypes
import os
import re
import sqlite3
import sys
import time
from typing import Any

for _cand in (
    os.path.abspath(os.path.join(os.path.dirname(__file__), "..")) if "__file__" in globals() else "",
    "/app/backend",
    os.getcwd(),
):
    if _cand and os.path.isdir(os.path.join(_cand, "app")):
        if _cand not in sys.path:
            sys.path.insert(0, _cand)
        break

import httpx  # noqa: E402

from app.services import llm, quality  # noqa: E402
from app.services.qbank_integrity import strict_answer_conflict  # noqa: E402

_LATEX_LEAK_RE = re.compile(r"\\(?:frac|times|div|sqrt|leq|geq|approx|cdot|pm)\b|\$\$")
_REJECT_MARKER_RE = re.compile(
    r"(?:UNREPAIRABLE|\[图\]|【图|题目存疑|无法计算|缺少(?:关键)?数据|缺失(?:关键)?数据|未给出(?:具体)?数据)"
)
_GENERIC_FORMULA_LOOP_RE = re.compile(r"现期量\s*[/÷]\s*\(?1\s*[+＋]\s*增长率")
_LEADING_META_RE = re.compile(r"^(?:【正确率[^】]{0,60}】\s*)+")
_TRAILING_KAODIAN_RE = re.compile(r"(?:(?:\n|\s)+考点[：:]?[\u4e00-\u9fa5A-Za-z0-9/、·\-]{2,40})+$")
_SYSTEM_PROMPT = (
    "你是严谨的中国公务员行测教研编辑。你会收到一道带标准答案的真题和它原本的解析，"
    "原解析中部分数学算式/分数/公式图片在入库时变成了 `[图]` 占位符。\n"
    "你的唯一任务：忠实依据题干、附带图表/图形图片（若有）、选项、标准答案和原解析已有数据，"
    "把所有 `[图]` 还原为清晰易读、代入真实数值的纯文本算式或符号，输出一份完整流畅的最终解析。\n"
    "硬性要求：\n"
    "1. 绝不允许保留 `[图]` 或任何图片占位符；绝不允许使用 LaTeX 语法（如 \\frac、\\times、$...$），"
    "一律用纯文本算式与常用符号（如 + - × ÷ / ≈ ≤ ≥ ² √ → ¬ %）。\n"
    "2. 若附带材料表格/图表/图形图片，请直接准确读取图中数据并代入具体数字列式；"
    "绝不允许把「现期量 / (1 + 增长率)」这类不含数字的空泛公式模板重复套写多次。\n"
    "3. 必须与给定的标准答案完全一致，保留原解析的核心思路与精确数值，不要编造题干、图片和原解析里完全没出现过的数值。\n"
    "4. 如果既无对应图表又无法从题干、选项和原解析数字反推出缺失的核心数据，直接只输出：UNREPAIRABLE\n"
    "5. 去掉开头「【正确率…｜考点：…】」和末尾「考点xxx」爬取尾注，直接输出干净的解析正文，不加客套前后缀。"
)


def _load_row_images(row: dict[str, Any], qimg_dir: str | None) -> list[tuple[str, str]]:
    """从本地 qimg 目录加载题干/材料配图，供多模态模型直接读表/读图。"""
    if not qimg_dir or not os.path.isdir(qimg_dir):
        return []
    paths: list[str] = []
    img = (row.get("image") or "").strip()
    if img.startswith("/qimg/"):
        paths.append(img)
    extra_raw = row.get("extra_imgs")
    if isinstance(extra_raw, list):
        extra_list = extra_raw
    elif isinstance(extra_raw, str) and extra_raw.strip():
        try:
            parsed = json.loads(extra_raw)
            extra_list = parsed if isinstance(parsed, list) else []
        except Exception:
            extra_list = []
    else:
        extra_list = []
    for item in extra_list:
        if isinstance(item, str) and item.strip().startswith("/qimg/") and item.strip() not in paths:
            paths.append(item.strip())

    out: list[tuple[str, str]] = []
    for p in paths[:4]:
        fn = p.split("/qimg/", 1)[1].lstrip("/")
        if not fn or "/" in fn or "\\" in fn or ".." in fn:
            continue
        fp = os.path.join(qimg_dir, fn)
        if not os.path.isfile(fp) or os.path.getsize(fp) > 2 * 1024 * 1024:
            continue
        mime = mimetypes.guess_type(fp)[0] or "image/png"
        try:
            with open(fp, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("ascii")
            out.append((b64, mime))
        except OSError:
            continue
    return out


def build_repair_messages(row: dict[str, Any], *, qimg_dir: str | None = None) -> list[dict[str, Any]]:
    opts_raw = row.get("options")
    opts_dict: dict[str, Any] = {}
    if isinstance(opts_raw, dict):
        opts_dict = opts_raw
    elif isinstance(opts_raw, str) and opts_raw.strip():
        try:
            parsed = json.loads(opts_raw)
            if isinstance(parsed, dict):
                opts_dict = parsed
        except Exception:
            opts_dict = {}
    opt_lines = "\n".join(f"{k}. {v}" for k, v in opts_dict.items() if str(v).strip())
    user_text = (
        f"【模块】{row.get('module') or ''} / {row.get('submodule') or ''}\n"
        f"【标准答案】{row.get('answer') or ''}\n"
        f"【题干】\n{(row.get('question') or '').strip()}\n"
        f"【选项】\n{opt_lines}\n"
        f"【含[图]原解析】\n{(row.get('explanation') or '').strip()}"
    )
    imgs = _load_row_images(row, qimg_dir)
    user_content: Any = llm.image_content(imgs, user_text) if imgs else user_text
    return [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]


def validate_repaired_explanation(row: dict[str, Any], raw_text: str | None) -> str | None:
    """严格质量门禁：清零 [图] / 拒绝 LaTeX 泄漏与空泛公式复读 / 剥离爬取尾注 / 校验答案一致性。"""
    if not raw_text:
        return None
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text).strip()
    text = _LEADING_META_RE.sub("", text).strip()
    text = _TRAILING_KAODIAN_RE.sub("", text).strip()
    if len(text) < 35:
        return None
    if _REJECT_MARKER_RE.search(text):
        return None
    if _LATEX_LEAK_RE.search(text):
        return None
    if len(_GENERIC_FORMULA_LOOP_RE.findall(text)) >= 2:
        return None
    if strict_answer_conflict({"answer": row.get("answer"), "explanation": text}):
        return None
    cleaned = quality.sanitize_hs(text)
    if not cleaned or len(cleaned) < 35 or "[图]" in cleaned:
        return None
    return cleaned


def select_candidates(
    conn: sqlite3.Connection,
    *,
    hot_only: bool = True,
    real_or_attempted: bool = False,
    limit: int = 0,
    module: str | None = None,
) -> list[dict[str, Any]]:
    where = [
        "q.disabled = 0",
        "instr(COALESCE(q.explanation, ''), '[图]') > 0",
    ]
    params: list[Any] = []
    if module:
        where.append("q.module = ?")
        params.append(module)
    if hot_only:
        where.append(
            "(q.attempt_count >= 3 OR EXISTS (SELECT 1 FROM mistakes m WHERE m.question_id = q.id))"
        )
    elif real_or_attempted:
        where.append(
            "(q.attempt_count >= 1 OR q.is_real = 1 OR EXISTS (SELECT 1 FROM mistakes m WHERE m.question_id = q.id))"
        )
    sql = f"""
        SELECT q.id, q.module, q.submodule, q.question, q.options, q.answer, q.explanation,
               q.image, q.extra_imgs, q.attempt_count, q.is_real,
               (SELECT COUNT(*) FROM mistakes m WHERE m.question_id = q.id) AS mistake_count
        FROM questions q
        WHERE {' AND '.join(where)}
        ORDER BY mistake_count DESC, q.attempt_count DESC, q.is_real DESC, q.id ASC
    """
    if limit and limit > 0:
        sql += " LIMIT ?"
        params.append(limit)
    conn.row_factory = sqlite3.Row
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


async def _call_repair_llm(
    client: httpx.AsyncClient,
    messages: list[dict[str, Any]],
    *,
    prefer_rescue: bool = True,
) -> str:
    has_img = llm._has_image(messages)
    channels: list[tuple[str, str, str]] = []
    if prefer_rescue and llm.RESCUE_BASE_URL and llm.RESCUE_API_KEY:
        channels.append((llm.RESCUE_BASE_URL, llm.RESCUE_API_KEY, llm.RESCUE_MODEL))
    if has_img and llm.BASE_URL and llm.API_KEY:
        channels.append((llm.BASE_URL, llm.API_KEY, llm.MODEL))
    elif llm.TEXT_BASE_URL and llm.TEXT_API_KEY:
        channels.append((llm.TEXT_BASE_URL, llm.TEXT_API_KEY, llm.TEXT_MODEL))
    if not channels:
        raise RuntimeError("LLM endpoint not configured")

    last_err: Exception | None = None
    for base, key, model in channels:
        try:
            resp = await client.post(
                f"{base}/v1/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json=llm._body(model, messages, temperature=0.1, max_tokens=2200, think=False),
            )
            resp.raise_for_status()
            out = llm._content(resp.json())
            if out and out.strip():
                return out
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            continue
    if last_err:
        raise last_err
    return ""


async def run_repair(
    db_path: str,
    *,
    hot_only: bool = True,
    real_or_attempted: bool = False,
    limit: int = 0,
    module: str | None = None,
    workers: int = 8,
    apply: bool = False,
    prefer_rescue: bool = True,
    qimg_dir: str | None = None,
) -> dict[str, Any]:
    uri = f"file:{db_path}?mode=ro" if not apply else None
    conn = sqlite3.connect(uri, uri=True, timeout=30.0) if uri else sqlite3.connect(db_path, timeout=30.0)
    conn.execute("PRAGMA busy_timeout=30000")
    resolved_qimg = qimg_dir or os.path.join(os.path.dirname(os.path.abspath(db_path)) or ".", "qimg")
    rows = select_candidates(
        conn, hot_only=hot_only, real_or_attempted=real_or_attempted, limit=limit, module=module
    )
    if not apply:
        conn.close()
        return {
            "apply": False,
            "hot_only": hot_only,
            "candidates": len(rows),
            "sample_ids": [r["id"] for r in rows[:15]],
        }

    sem = asyncio.Semaphore(max(1, workers))
    stats = {"candidates": len(rows), "repaired": 0, "skipped_invalid": 0, "errors": 0}
    t0 = time.time()

    async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=15.0)) as client:

        async def _process(row: dict[str, Any]) -> tuple[int, str | None, str]:
            async with sem:
                try:
                    raw = await asyncio.wait_for(
                        _call_repair_llm(
                            client,
                            build_repair_messages(row, qimg_dir=resolved_qimg),
                            prefer_rescue=prefer_rescue,
                        ),
                        timeout=95.0,
                    )
                    cleaned = validate_repaired_explanation(row, raw)
                    if cleaned:
                        return int(row["id"]), cleaned, "ok"
                    return int(row["id"]), None, "skipped"
                except Exception as exc:  # noqa: BLE001
                    print(f"[repair_tu] q{row['id']} err: {type(exc).__name__} {exc}", file=sys.stderr, flush=True)
                    return int(row["id"]), None, "error"

        batch_size = 30
        for i in range(0, len(rows), batch_size):
            batch = rows[i : i + batch_size]
            outcomes = await asyncio.gather(*(_process(r) for r in batch))
            now_ts = time.time()
            to_write: list[tuple[str, float, int]] = []
            for qid, cleaned, status in outcomes:
                if status == "ok" and cleaned:
                    to_write.append((cleaned, now_ts, qid))
                    stats["repaired"] += 1
                elif status == "skipped":
                    stats["skipped_invalid"] += 1
                else:
                    stats["errors"] += 1
            if to_write:
                with conn:
                    conn.executemany(
                        "UPDATE questions SET explanation=?, updated_at=? WHERE id=?",
                        to_write,
                    )
                    # 同步刷新用户错题本中已缓存的 [图] 副本，确保复习错题时立即生效
                    conn.executemany(
                        "UPDATE mistakes SET explanation=? WHERE question_id=? AND instr(COALESCE(explanation, ''), '[图]') > 0",
                        [(cleaned, qid) for cleaned, _ts, qid in to_write],
                    )
            print(
                f"[repair_tu] {min(i + batch_size, len(rows))}/{len(rows)} "
                f"repaired={stats['repaired']} skipped={stats['skipped_invalid']} err={stats['errors']} "
                f"elapsed={time.time() - t0:.1f}s",
                flush=True,
            )

    conn.close()
    stats["apply"] = True
    stats["elapsed_s"] = round(time.time() - t0, 1)
    return stats


def main() -> None:
    ap = argparse.ArgumentParser(description="存量含 [图] 解析渐进式离线修复工具")
    ap.add_argument("--db", required=True, help="SQLite 数据库路径")
    ap.add_argument("--hot-only", action="store_true", help="仅处理高频/错题本涉及的热门题")
    ap.add_argument("--real-or-attempted", action="store_true", help="处理所有被做过或历年真题中的含 [图] 题（按热度优先）")
    ap.add_argument("--module", default=None, help="可选按模块筛选（ziliao/shuliang/panduan/changshi/yanyu）")
    ap.add_argument("--limit", type=int, default=0, help="最多处理题数（0=全部候选）")
    ap.add_argument("--workers", type=int, default=8, help="并发数")
    ap.add_argument("--use-main", action="store_true", help="走主通道而非 rescue 高速非思考通道")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="仅统计候选，不调用 LLM 不落库（默认）")
    mode.add_argument("--apply", action="store_true", help="调用 LLM 并落盘写入 hs_explanation")
    args = ap.parse_args()

    res = asyncio.run(
        run_repair(
            args.db,
            hot_only=bool(args.hot_only),
            real_or_attempted=bool(args.real_or_attempted),
            limit=args.limit,
            module=args.module,
            workers=args.workers,
            apply=bool(args.apply),
            prefer_rescue=not args.use_main,
        )
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
