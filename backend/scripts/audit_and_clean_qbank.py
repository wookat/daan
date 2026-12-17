"""题库脏数据审计与安全清洗 CLI（共享 app.services.qbank_integrity 引擎）。

用法:
  python scripts/audit_and_clean_qbank.py --db /data/data.db --dry-run --samples 10
  python scripts/audit_and_clean_qbank.py --db /data/data.db --apply --resolve-reports

设计原则:
1. 所有规范化与质检规则均来自 `app.services.qbank_integrity`，本脚本不维护独立副本。
2. 默认 dry-run，不修改数据库；显式传入 --apply 才落库。
3. 落库前先在库内创建 `qbank_fix_backup_20261218` 备份受影响行的完整原始字段，可一键回滚。
4. 全五模块对称扫描（`changshi / ziliao / yanyu / panduan / shuliang`）：
   - R14：题干缺百分数/增长率（下架）
   - R15：资料分析/数量缺图缺表缺材料（下架）
   - R16：全五模块跨模块错分归正、无关阅读前缀剥离、错拼下架
   - R22：言语逻辑填空单空格缺横线补全（自动规避 UNIQUE 冲突）
   - R23：逻辑翻译解析 `[图]` 箭头还原
   - R18 / R19：记录解析残留 `[图]` 公式与单图多表疑似缺失统计指标
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sqlite3
import sys
import time
from collections import defaultdict
from typing import Any

# 允许直接 `python scripts/audit_and_clean_qbank.py` 或通过 stdin 管道在容器内运行
for _cand in (
    os.path.abspath(os.path.join(os.path.dirname(__file__), "..")) if "__file__" in globals() else "",
    "/app/backend",
    os.getcwd(),
):
    if _cand and os.path.isdir(os.path.join(_cand, "app")) and _cand not in sys.path:
        sys.path.insert(0, _cand)

from app.services.qbank_integrity import (  # noqa: E402
    VALID_MODULES,
    classify_changshi_defect,
    detect_canonical_module,
    is_missing_pct_in_stem,
    is_multi_chart_suspect,
    is_ziliao_missing_material,
    normalize_logic_fill_blanks,
    restore_logic_arrows_in_explanation,
    strip_spliced_material_prefix,
)

__all__ = [
    "BACKUP_TABLE",
    "classify_changshi_defect",
    "is_missing_pct_in_stem",
    "is_ziliao_missing_material",
    "restore_logic_arrows_in_explanation",
    "run_cleanup",
    "strip_spliced_material_prefix",
]

BACKUP_TABLE = "qbank_fix_backup_20261218"

# 已逐题人工复核的 2026-11-26 ~ 2026-12-17 专项闭环清单（幂等保留，供历史回放）
MANUAL_DISABLES: dict[int, str] = {
    246418: "该真题（2025国考）缺少一拖五公共材料题干无法作答，已下架该题",
    246360: "B/C选项在原导入时混入了下一题题干且缺少完整B项内容，已下架该题",
    274953: "题干缺少2014年基期数据且解析为空，无法计算年均增速，已下架该题",
    296403: "选项设置存在多选歧义（A/B/C/D均属法定工伤或视同工伤情形），已下架该题",
    413166: "题目选项A/C/D均与原文相符、存在多解错误，已下架该题",
    319692: "题目选项A/B/D均与原文相符、存在多解错误，已下架该题",
    6580735: "资料分析缺少A股前10二级行业市值统计表，无法计算，已下架该题",
    6579378: "资料分析缺少图2（2016-2021年汽油出口金额），无法计算，已下架该题",
    6598725: "资料分析缺少表2（山东省十七地市主要污染物排放量），无法计算，已下架该题",
    6603962: "题干错拼了两道无关题目（应届生分组+汽车碰撞）且错分在类比推理，已下架该题",
}

MANUAL_FIXES: dict[int, dict[str, Any]] = {
    296743: {
        "question": (
            "根据2019年全国房地产开发投资相关统计数据：2019年全国房地产开发投资132194亿元，"
            "比上年增长9.9%，增速比上年加快0.4个百分点；2018年全国房地产开发投资120264亿元。"
            "2018年全国房地产开发投资比上年增长多少？"
        ),
        "note": "已在题干补全缺失条件“增速比上年加快0.4个百分点”，与解析及答案C（9.5%）对齐",
    },
    6598679: {
        "module": "shuliang",
        "submodule": "计算问题",
        "tag3": None,
        "explanation": (
            "【正确率 53%】\n"
            "最终转会费为2900万欧元，减去基本转会费2000万欧元，剩余900万欧元为加付总金额。"
            "设该球员本赛季出场 x 次（0≤x≤38，x为整数），获得名次加付的金额为 y 万欧元"
            "（y 可取 600、500、400、300 或 0），则有 30x + y = 900。\n"
            "因为 30x 和 900 均能被 30 整除，所以 y 也必须能被 30 整除：\n"
            "① 当 y = 600 时，x = 10；\n"
            "② 当 y = 300 时，x = 20；\n"
            "③ 当 y = 0 时，x = 30。\n"
            "均不超过总场次 38 场，共3种符合题意的情况。\n"
            "故正确答案为C。"
        ),
        "note": "本题为纯文字数量关系题无需配图，已归正至数量关系-计算问题并还原解析中的公式占位符",
    },
    6596791: {
        "question": (
            "他的新著可以归入“灿烂的书”之列。他用自己的性情和心智，________先贤的思想，"
            "不仅________出文化的基本框架，还________了文化的核心问题，"
            "对文化的几个比较复杂的问题，有几番精彩阐述。依次填入画横线部分最恰当的一项是："
        ),
        "note": "已为题干三处空缺补全下划线（________）",
    },
    6595731: {
        "question": (
            "①那时处处都是歌声和________的胡琴声，圆润的喉咙，确实是很少的。"
            "②逛南京像逛古董铺子，到处都有些时代侵蚀的遗痕。你可以摩挲，可以凭吊，可以________遐想。"
            "③一座依山傍水的江南宅院。在这个现代气息无所不在的时代里，它带着几分________，"
            "想必此处已许久无人造访。填入划横线部分最恰当的一项是："
        ),
        "note": "已为题干三处空缺补全下划线（________）",
    },
    6582592: {
        "explanation": (
            "【正确率 68%｜考点：两期比重】\n"
            "根据题干“2022年······的占比较去年约”，结合选项为“上升/下降了+百分点”，"
            "可判定本题为两期比重问题。定位文字材料第一段可得：2022年，我国国内废钢资源总供应量"
            "2.62亿吨（B=26200万吨），同比下降3.28%（b=-3.28%）；其中，加工废钢约5423.61万吨（A），"
            "同比下降12.48%（a=-12.48%）。\n"
            "根据两期比重差公式：(A/B)×(a-b)/(1+a)，则题干所求为 "
            "(5423.61/26200)×(-12.48%-(-3.28%))/(1-12.48%) ≈ 20.7%×(-9.2%)/0.8752 ≈ -2.18%，"
            "即较去年约下降了2.2个百分点。\n"
            "故正确答案为D。\n"
            "考点两期比重综合资料"
        ),
        "note": "已核验2022年数据与答案D（下降约2.2个百分点）无误，并将解析中 [图] 占位符还原为完整两期比重算式",
    },
    412397: {
        "question": (
            "（2019年国考行测真题（省级） 第80题）下图为同样大小的正方体堆叠而成的多面体正视图和后视图。"
            "该多面体可拆分为①、②、③和④共 4 个多面体，问下列哪一项能填入问号处？"
        ),
        "note": "已补全题干末尾截断句并核验立体拼合答案D（6个小立方体）无误",
    },
    412408: {
        "question": (
            "（2020年国考行测真题（省级） 第81题）左图给定的是由相同正方体堆叠而成多面体的正视图和后视图。"
            "该多面体可以由①、②和③三个多面体组合而成，以下哪一项能填入问号处？"
        ),
        "note": "已补全题干末尾截断句并核验立体拼合答案D无误",
    },
}

VERIFIED_OK_REPORTS: dict[int, tuple[str, str]] = {
    6590098: (
        "dismissed",
        "已核验：依据《人民警察法》第19条，人民警察非工作时间遇危急情形仍负法定救助制止义务，答案C与解析无误",
    ),
    166720: (
        "dismissed",
        "已核验：2024年69家、2023年46家，增长率=23/46=50%，题干数据与答案B无误",
    ),
    444807: (
        "fixed",
        "已核验题干图形 /qimg/tuxing_sd2020_48.png 完整有效，并已修复错题本复习模式不显示题图的缺陷",
    ),
    442885: (
        "fixed",
        "已核验题干图形 /qimg/tuxing_gk2016_83.png 完整有效，答案A与解析无误，并已修复错题本复习图片展示",
    ),
    6598229: (
        "dismissed",
        "已核验：题干6图均为三种元素，元素个数呈(2,2,2)/(3,2,1)交替规律，答案C与解析无误",
    ),
    6570760: (
        "dismissed",
        "已核验：题干各图交点数依次为1、2、3、4、5，应选交点数为6的C项，解析与答案C无误",
    ),
}


def _ensure_backup_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        f"""CREATE TABLE IF NOT EXISTS {BACKUP_TABLE} (
            qid INTEGER PRIMARY KEY,
            reason TEXT,
            backed_up_at REAL,
            old_module TEXT,
            old_submodule TEXT,
            old_tag3 TEXT,
            old_disabled INTEGER,
            old_question TEXT,
            old_explanation TEXT
        )"""
    )


def _backup_row(conn: sqlite3.Connection, row: sqlite3.Row, reason: str, now_ts: float) -> None:
    conn.execute(
        f"""INSERT OR IGNORE INTO {BACKUP_TABLE}
            (qid, reason, backed_up_at, old_module, old_submodule, old_tag3, old_disabled, old_question, old_explanation)
            VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            row["id"],
            reason,
            now_ts,
            row["module"],
            row["submodule"],
            row["tag3"],
            row["disabled"],
            row["question"],
            row["explanation"],
        ),
    )


def run_cleanup(
    db_path: str,
    *,
    apply: bool = False,
    resolve_reports: bool = False,
    samples: int = 0,
    seed: int = 42,
) -> dict[str, Any]:
    """执行全五模块统一质检与清洗；仅当 apply=True 时写库并记录备份表。"""
    uri = f"file:{db_path}?mode=ro" if not apply else None
    conn = sqlite3.connect(uri, uri=True, timeout=30.0) if uri else sqlite3.connect(db_path, timeout=30.0)
    conn.execute("PRAGMA busy_timeout=30000")
    conn.row_factory = sqlite3.Row

    plan: dict[int, dict[str, Any]] = {}
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)

    rows = conn.execute(
        """SELECT id, module, submodule, question, options, answer, explanation,
                  image, disabled, import_batch, tag3
           FROM questions
           WHERE disabled = 0"""
    ).fetchall()
    row_by_id = {int(r["id"]): r for r in rows}
    all_existing_questions: dict[str, int] = {
        r["question"]: int(r["id"])
        for r in conn.execute("SELECT id, question FROM questions WHERE question IS NOT NULL")
    }
    planned_new_questions: set[str] = set()

    # Step A: 人工核验清单优先（仅在行内容尚未修复时触发，保证多次运行幂等）
    for qid, note in MANUAL_DISABLES.items():
        r = row_by_id.get(qid)
        if not r:
            continue
        plan[qid] = {
            "bucket": "disabled_manual",
            "updates": {"disabled": 1},
            "report_status": "fixed",
            "report_note": note,
        }
        buckets["disabled_manual"].append({"id": qid, "module": r["module"], "q": (r["question"] or "")[:80]})

    for qid, spec in MANUAL_FIXES.items():
        r = row_by_id.get(qid)
        if not r:
            continue
        updates = {k: v for k, v in spec.items() if k != "note"}
        # 若行内容已完全匹配目标值则跳过（幂等）
        if all(r[k] == v for k, v in updates.items()):
            continue
        new_q = updates.get("question")
        if new_q is not None and new_q != r["question"]:
            dup_owner = all_existing_questions.get(new_q)
            if (dup_owner is not None and dup_owner != qid) or (new_q in planned_new_questions):
                plan[qid] = {
                    "bucket": "disabled_manual",
                    "updates": {"disabled": 1},
                    "report_status": "fixed",
                    "report_note": f"修复后与库内已有完整题目 #{dup_owner} 完全重复，已下架重复受损副本",
                }
                buckets["disabled_manual"].append({"id": qid, "module": r["module"], "dup_of": dup_owner, "q": (r["question"] or "")[:80]})
                continue
            planned_new_questions.add(new_q)
        plan[qid] = {
            "bucket": "fixed_manual",
            "updates": updates,
            "report_status": "fixed",
            "report_note": spec["note"],
        }
        buckets["fixed_manual"].append({"id": qid, "module": r["module"], "q": (r["question"] or "")[:80]})

    telemetry_r18_tu = 0
    telemetry_r19_multi_chart = 0

    # Step B: 全五模块统一规则扫描
    for r in rows:
        qid = int(r["id"])
        if qid in plan:
            continue

        mod = r["module"] or ""
        sub = r["submodule"] or ""
        q_text = r["question"] or ""
        e_text = r["explanation"] or ""
        opts = r["options"]
        img = r["image"]

        if "[图]" in e_text:
            telemetry_r18_tu += 1
        if is_multi_chart_suspect(mod, img, e_text):
            telemetry_r19_multi_chart += 1

        # B1. 题干关键百分数/增长率缺失（R14）
        if mod in ("ziliao", "shuliang") and is_missing_pct_in_stem(q_text):
            plan[qid] = {
                "bucket": "disabled_missing_pct",
                "updates": {"disabled": 1},
                "report_status": "fixed",
                "report_note": "题干/材料在原导入时丢失关键增长率或百分比数据导致无法计算，已下架该题",
            }
            buckets["disabled_missing_pct"].append(
                {"id": qid, "module": mod, "batch": r["import_batch"], "q": q_text[:90]}
            )
            continue

        # B2. 资料分析（及错分进数量的资料题）缺失必需图表或文字材料（R15）
        miss_reason = is_ziliao_missing_material(mod, q_text, img, e_text)
        if miss_reason:
            note_map = {
                "ziliao_missing_table_or_chart": "资料分析缺少作答必需的统计图/统计表配图，已下架该题",
                "ziliao_missing_text_material": "资料分析缺少完整文字材料正文无法作答，已下架该题",
                "shuliang_missing_chart": "题目实为缺失统计表/统计图配图的资料分析题，已下架该题",
            }
            plan[qid] = {
                "bucket": "disabled_missing_material",
                "updates": {"disabled": 1},
                "report_status": "fixed",
                "report_note": note_map[miss_reason],
            }
            buckets["disabled_missing_material"].append(
                {"id": qid, "module": mod, "batch": r["import_batch"], "kind": miss_reason, "q": q_text[:90]}
            )
            continue

        # B3. 全五模块对称分类纠偏 + 错拼检测 + 无关前缀剥离（R16 / R20 / R21）
        if mod in VALID_MODULES:
            act, target_mod, target_sub = detect_canonical_module(mod, q_text, e_text, options=opts)
            if act == "disable_mismatch":
                bucket_name = "disabled_changshi_mismatch" if mod == "changshi" else "disabled_cross_module_mismatch"
                plan[qid] = {
                    "bucket": bucket_name,
                    "updates": {"disabled": 1},
                    "report_status": "fixed",
                    "report_note": "题干与解析错拼自两道不同题目，已下架该题",
                }
                buckets[bucket_name].append(
                    {"id": qid, "from": f"{mod}/{sub}", "batch": r["import_batch"], "q": q_text[:70], "e": e_text[:90]}
                )
                continue

            if act == "reclassify" and target_mod and target_sub:
                stripped_q = strip_spliced_material_prefix(q_text, e_text, target_mod, target_sub)
                effective_q = stripped_q if stripped_q is not None else q_text

                if target_mod in ("ziliao", "shuliang") and (
                    is_missing_pct_in_stem(effective_q)
                    or is_ziliao_missing_material(target_mod, effective_q, img, e_text)
                ):
                    plan[qid] = {
                        "bucket": "disabled_changshi_broken_ziliao",
                        "updates": {"disabled": 1},
                        "report_status": "fixed",
                        "report_note": "错分模块中的资料/数量题同时缺失关键材料或数据，已下架该题",
                    }
                    buckets["disabled_changshi_broken_ziliao"].append(
                        {"id": qid, "from": f"{mod}/{sub}", "target": f"{target_mod}/{target_sub}", "q": effective_q[:80]}
                    )
                    continue

                updates: dict[str, Any] = {
                    "module": target_mod,
                    "submodule": target_sub,
                    "tag3": None,
                }
                if stripped_q is not None:
                    dup_owner = all_existing_questions.get(stripped_q)
                    if (dup_owner is not None and dup_owner != qid) or (stripped_q in planned_new_questions):
                        plan[qid] = {
                            "bucket": "disabled_changshi_duplicate_after_strip",
                            "updates": {"disabled": 1},
                            "report_status": "fixed",
                            "report_note": "题干错拼无关前缀，剥离后与库内已有题目重复，已下架重复错拼题",
                        }
                        buckets["disabled_changshi_duplicate_after_strip"].append(
                            {"id": qid, "dup_of": dup_owner, "target": f"{target_mod}/{target_sub}", "q": stripped_q[:80]}
                        )
                        continue
                    planned_new_questions.add(stripped_q)
                    updates["question"] = stripped_q

                fixed_e = restore_logic_arrows_in_explanation(e_text)
                if fixed_e != e_text:
                    updates["explanation"] = fixed_e

                if mod == "changshi":
                    bucket_name = (
                        "reclassified_and_stripped_from_changshi"
                        if stripped_q is not None
                        else "reclassified_from_changshi"
                    )
                else:
                    bucket_name = "reclassified_cross_module"

                plan[qid] = {
                    "bucket": bucket_name,
                    "updates": updates,
                    "report_status": "fixed",
                    "report_note": (
                        f"已剥离错拼的无关前缀材料并归正至 {target_mod}/{target_sub}"
                        if stripped_q is not None
                        else f"已将错分在 {mod} 模块的题目归正至 {target_mod}/{target_sub}"
                    ),
                }
                buckets[bucket_name].append(
                    {"id": qid, "from": f"{mod}/{sub}", "to": f"{target_mod}/{target_sub}", "q": effective_q[:80], "e": e_text[:80]}
                )
                continue

        # B4. 言语逻辑填空单空格缺横线补全（R22）
        if mod == "yanyu" and q_text:
            filled_q = normalize_logic_fill_blanks(mod, sub, q_text, opts)
            if filled_q != q_text:
                dup_owner = all_existing_questions.get(filled_q)
                if (dup_owner is not None and dup_owner != qid) or (filled_q in planned_new_questions):
                    plan[qid] = {
                        "bucket": "disabled_yanyu_blank_duplicate",
                        "updates": {"disabled": 1},
                        "report_status": "fixed",
                        "report_note": f"逻辑填空缺横线副本，补齐后与库内完整题 #{dup_owner} 重复，已下架重复题",
                    }
                    buckets["disabled_yanyu_blank_duplicate"].append(
                        {"id": qid, "dup_of": dup_owner, "q": filled_q[:80]}
                    )
                    continue
                planned_new_questions.add(filled_q)
                plan[qid] = {
                    "bucket": "fixed_yanyu_blanks",
                    "updates": {"question": filled_q},
                    "report_status": "fixed",
                    "report_note": "已自动补全逻辑填空缺失的画横线占位符（________）",
                }
                buckets["fixed_yanyu_blanks"].append(
                    {"id": qid, "before": q_text[:80], "after": filled_q[:80]}
                )
                continue

        # B5. 逻辑翻译解析中的 [图] 占位符还原（R23）
        if "[图]" in e_text:
            fixed_e = restore_logic_arrows_in_explanation(e_text)
            if fixed_e != e_text:
                plan[qid] = {
                    "bucket": "fixed_logic_arrows",
                    "updates": {"explanation": fixed_e},
                    "report_status": "fixed",
                    "report_note": "已将解析中的逻辑推出箭头占位符 [图] 还原为可读符号（→ / ¬）",
                }
                buckets["fixed_logic_arrows"].append(
                    {"id": qid, "module": mod, "before": e_text[:90], "after": fixed_e[:90]}
                )

    # Step C: 检查 open question_reports 覆盖情况
    open_reports = conn.execute(
        "SELECT id, question_id, reason, detail FROM question_reports WHERE status='open'"
    ).fetchall()
    report_updates: list[tuple[int, str, str]] = []
    unhandled_open_qids: set[int] = set()
    for rep in open_reports:
        rid = int(rep["id"])
        qid = rep["question_id"]
        if qid is None:
            continue
        qid = int(qid)
        if qid in plan:
            report_updates.append((rid, plan[qid]["report_status"], plan[qid]["report_note"]))
        elif qid in VERIFIED_OK_REPORTS:
            st, nt = VERIFIED_OK_REPORTS[qid]
            report_updates.append((rid, st, nt))
        else:
            qrow = conn.execute("SELECT disabled FROM questions WHERE id=?", (qid,)).fetchone()
            if qrow and int(qrow["disabled"] or 0) == 1:
                report_updates.append((rid, "fixed", "题目已下架，同步关闭纠错单"))
            else:
                unhandled_open_qids.add(qid)

    # Step D: 应用落库
    if apply:
        now_ts = time.time()
        with conn:
            _ensure_backup_table(conn)
            for qid, item in plan.items():
                r = row_by_id[qid]
                _backup_row(conn, r, item["bucket"], now_ts)
                cols = list(item["updates"].keys())
                vals = [item["updates"][c] for c in cols]
                set_sql = ", ".join(f"{c}=?" for c in cols)
                conn.execute(f"UPDATE questions SET {set_sql} WHERE id=?", (*vals, qid))

            if resolve_reports and report_updates:
                for rid, st, nt in report_updates:
                    conn.execute(
                        "UPDATE question_reports SET status=?, note=?, handled_at=? WHERE id=? AND status='open'",
                        (st, nt, now_ts, rid),
                    )

    conn.close()

    rng = random.Random(seed)
    sample_out: dict[str, list[dict[str, Any]]] = {}
    if samples > 0:
        for bname, items in buckets.items():
            sample_out[bname] = items if len(items) <= samples else rng.sample(items, samples)

    summary = {
        "apply": apply,
        "resolve_reports": resolve_reports,
        "total_active_scanned": len(rows),
        "total_planned_mutations": len(plan),
        "disabled_missing_pct": len(buckets["disabled_missing_pct"]),
        "disabled_missing_material": len(buckets["disabled_missing_material"]),
        "disabled_changshi_mismatch": len(buckets["disabled_changshi_mismatch"]),
        "disabled_cross_module_mismatch": len(buckets["disabled_cross_module_mismatch"]),
        "disabled_changshi_broken_ziliao": len(buckets["disabled_changshi_broken_ziliao"]),
        "disabled_changshi_duplicate_after_strip": len(buckets["disabled_changshi_duplicate_after_strip"]),
        "disabled_yanyu_blank_duplicate": len(buckets["disabled_yanyu_blank_duplicate"]),
        "disabled_manual": len(buckets["disabled_manual"]),
        "reclassified_from_changshi": len(buckets["reclassified_from_changshi"]),
        "reclassified_and_stripped_from_changshi": len(buckets["reclassified_and_stripped_from_changshi"]),
        "reclassified_cross_module": len(buckets["reclassified_cross_module"]),
        "fixed_yanyu_blanks": len(buckets["fixed_yanyu_blanks"]),
        "fixed_manual": len(buckets["fixed_manual"]),
        "fixed_logic_arrows": len(buckets["fixed_logic_arrows"]),
        "telemetry_r18_expl_placeholder_tu": telemetry_r18_tu,
        "telemetry_r19_multi_chart_suspect": telemetry_r19_multi_chart,
        "open_reports_total": len(open_reports),
        "open_reports_resolved": len(report_updates),
        "unhandled_open_qids": sorted(unhandled_open_qids),
    }
    if samples > 0:
        summary["samples"] = sample_out
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="题库脏数据审计与安全清洗脚本（共享 qbank_integrity 引擎）")
    parser.add_argument("--db", required=True, help="SQLite 数据库路径")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="仅审计不落库（默认）")
    mode.add_argument("--apply", action="store_true", help="写入备份表并落库")
    parser.add_argument("--resolve-reports", action="store_true", help="同步闭环对应的 open question_reports")
    parser.add_argument("--samples", type=int, default=0, help="每个变更桶随机抽样数量")
    args = parser.parse_args()

    result = run_cleanup(
        args.db,
        apply=bool(args.apply),
        resolve_reports=bool(args.resolve_reports),
        samples=args.samples,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
