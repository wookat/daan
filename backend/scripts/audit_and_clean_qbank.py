"""题库脏数据审计与安全清洗 CLI（共享 app.services.qbank_integrity 引擎）。

用法:
  python scripts/audit_and_clean_qbank.py --db /data/data.db --qimg /data/qimg --dry-run --samples 8
  python scripts/audit_and_clean_qbank.py --db /data/data.db --qimg /data/qimg --apply --resolve-reports

设计原则:
1. 所有规范化与质检规则均来自 `app.services.qbank_integrity`，本脚本不维护独立副本。
2. 默认 dry-run，不修改数据库；显式传入 --apply 才落库。
3. 落库前先在库内创建 `qbank_fix_backup_20261218`（含 old_image）备份受影响行，可一键回滚。
4. 全五模块深度治本扫描（`changshi / ziliao / yanyu / panduan / shuliang`）：
   - Pass 0：同 `material_hash` 资料分析兄弟题缺失配图无损回填
   - Pass 1：
     * R14：题干缺百分数/增长率（下架）
     * R15：缺图表/缺文字材料/配图文件缺失（下架）
     * R26（R19 升级）：仅存 1 张图但解析强依赖图2/表2（隔离 `disabled=2`）
     * R25：微缩行内公式小图（≤80×60px）被误作题干主图导致数值挖空或挤掉统计图（隔离 `disabled=2`）
     * R17：选项文本完全重复（无图选项）/解析结论与标准答案冲突/题干夹带完整答案解析块（隔离 `disabled=2`）
     * R16 / R20 / R21 / R24：跨模块纠偏、跨/同模块错拼隔离、粘连材料前缀（szt `问题：` & xt `(材料 N)`）无损剥离
     * R27：HTML 实体解码、上题尾句答案泄漏剥离、题干末尾重复选项剥离
     * R22 / R28：言语逻辑填空缺横线补全（兼容年份括号、全角 `＿`、多空格与单空格）
     * R23：逻辑翻译解析 `[图]` 箭头还原
   - Pass 2（R30）：全局近似重复在库题按质量择优保留 1 份，其余隔离 `disabled=2`（保护 `exam_papers` 真题卷引用）
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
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
    if _cand and os.path.isdir(os.path.join(_cand, "app")):
        if _cand not in sys.path:
            sys.path.insert(0, _cand)
        break

from app.services.qbank_integrity import (  # noqa: E402
    VALID_MODULES,
    _DEDUPE_NON_WORD_RE,
    _FIGURE_STEM_RE,
    _PREV_ANS_LEAK_HEAD_RE,
    _bad_options_structural,
    _parse_options_dict,
    _stem_expl_coherent,
    classify_changshi_defect,
    detect_canonical_module,
    inspect_image_dimensions,
    is_missing_parent_material,
    is_missing_pct_in_options,
    is_missing_pct_in_stem,
    is_missing_required_figure,
    is_multi_chart_suspect,
    is_same_module_splice_mismatch,
    is_synthetic_leibi_expl_mismatch,
    is_thin_formula_strip,
    is_tiny_formula_stem_hole,
    is_tiny_image,
    is_ziliao_missing_material,
    missing_image_files,
    normalize_logic_fill_blanks,
    normalized_dedupe_key,
    restore_logic_arrows_in_explanation,
    strict_answer_conflict,
    strip_embedded_options_in_stem,
    strip_prev_answer_leak,
    strip_spliced_material_prefix,
    unescape_html_entities,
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
_ANSWER_DUMP_IN_STEM_RE = re.compile(r"答\s*案\s*[：:]\s*[A-D]\s*解\s*析\s*[：:]|【\s*解\s*析\s*】")

# 已逐题人工复核的专项闭环清单（幂等保留，供历史回放）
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
    333604: {
        "question": (
            "全面依法治国，必须从我国________出发，突出中国特色、实践精神、时代特色，"
            "既不能罔顾国情、超越阶段，也不能因循守旧、________。"
        ),
        "note": "已清理“超越 阶段”多余空格并补全逻辑填空两处画横线（________）",
    },
    297077: {
        "question": (
            "钢化玻璃属于安全玻璃，通常使用化学或物理的方法，提高玻璃的承载能力，"
            "增加玻璃自身抗压性、寒暑性、冲击性等。下列关于钢化玻璃，描述不正确的是："
        ),
        "note": "已将题干设问由“描述正确的是”修正为“描述不正确的是”，与选非题解析及答案C一致",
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
    265247: (
        "dismissed",
        "已核验（2010国考真题）：两月均分用水10吨最省钱共100元，余8元买1吨共21吨；若单月不用水则另一月全落入8元/吨档仅17.25吨，答案A无误",
    ),
    237003: (
        "dismissed",
        "已核验：马文·明斯基为现代人工智能之父，答案A与解析无误",
    ),
    295888: (
        "dismissed",
        "已核验：甜柠檬效应指将无法改变的不利结果合理化以自我安慰，C项符合定义，答案C与解析无误",
    ),
    6578365: (
        "dismissed",
        "已核验：本题为纯文字资料分析，文字材料第四段已完整给出美、东盟、欧、韩进出口额及增速数据，无需配图，答案D无误",
    ),
    6603056: (
        "fixed",
        "已核验（2016上海B类真题）：本题为材料多选题，答案ABD无误；已在刷题、模考与错题复习页醒目标注「多选题」标签",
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
            old_explanation TEXT,
            old_image TEXT
        )"""
    )
    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({BACKUP_TABLE})")}
    if "old_image" not in cols:
        conn.execute(f"ALTER TABLE {BACKUP_TABLE} ADD COLUMN old_image TEXT")


def _backup_row(conn: sqlite3.Connection, row: dict[str, Any], reason: str, now_ts: float) -> None:
    conn.execute(
        f"""INSERT OR IGNORE INTO {BACKUP_TABLE}
            (qid, reason, backed_up_at, old_module, old_submodule, old_tag3, old_disabled, old_question, old_explanation, old_image)
            VALUES (?,?,?,?,?,?,?,?,?,?)""",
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
            row.get("image"),
        ),
    )


def _is_non_tiny_img(img: str | None, qimg_dir: str | None) -> bool:
    if not img or not str(img).strip():
        return False
    if not qimg_dir or not str(img).strip().startswith("/qimg/"):
        return True
    fn = str(img).strip().split("/qimg/", 1)[1].lstrip("/")
    dims = inspect_image_dimensions(os.path.join(qimg_dir, fn))
    if not dims:
        return False
    w, h = dims
    return not (0 < w <= 80 and 0 < h <= 60)


def _is_real_chart_img(img: str | None, qimg_dir: str | None) -> bool:
    """资料分析兄弟题回填配图门禁：必须是完整统计图表（≥200×100px），绝不回填行内公式小图。"""
    if not img or not str(img).strip():
        return False
    if not qimg_dir or not str(img).strip().startswith("/qimg/"):
        return True
    fn = str(img).strip().split("/qimg/", 1)[1].lstrip("/")
    dims = inspect_image_dimensions(os.path.join(qimg_dir, fn))
    if not dims:
        return False
    w, h = dims
    return w >= 200 and h >= 100


def _normalized_opt_sig(options: Any) -> str:
    od = _parse_options_dict(options)
    return "|".join(sorted(_DEDUPE_NON_WORD_RE.sub("", str(v)).lower() for v in od.values() if str(v).strip()))


def run_cleanup(
    db_path: str,
    *,
    qimg_dir: str | None = None,
    apply: bool = False,
    resolve_reports: bool = False,
    samples: int = 0,
    seed: int = 42,
) -> dict[str, Any]:
    """执行全五模块深度根因清洗；仅当 apply=True 时写库并记录备份表。"""
    uri = f"file:{db_path}?mode=ro" if not apply else None
    conn = sqlite3.connect(uri, uri=True, timeout=30.0) if uri else sqlite3.connect(db_path, timeout=30.0)
    conn.execute("PRAGMA busy_timeout=30000")
    conn.row_factory = sqlite3.Row

    qcols = {r["name"] for r in conn.execute("PRAGMA table_info(questions)")}
    has_mat_hash = "material_hash" in qcols
    has_opt_imgs = "option_imgs" in qcols
    has_extra_imgs = "extra_imgs" in qcols
    has_is_real = "is_real" in qcols
    has_hs = "hs_explanation" in qcols

    select_cols = [
        "id",
        "module",
        "submodule",
        "question",
        "options",
        "answer",
        "explanation",
        "image",
        "disabled",
        "import_batch",
        "tag3",
        (
            "CASE WHEN hs_explanation IS NOT NULL AND hs_explanation != '' AND instr(hs_explanation, '[图]') = 0 THEN 1 ELSE 0 END AS has_clean_hs"
            if has_hs
            else "0 AS has_clean_hs"
        ),
        "material_hash" if has_mat_hash else "NULL AS material_hash",
        "option_imgs" if has_opt_imgs else "NULL AS option_imgs",
        "extra_imgs" if has_extra_imgs else "NULL AS extra_imgs",
        "is_real" if has_is_real else "0 AS is_real",
    ]
    raw_rows = conn.execute(
        f"SELECT {', '.join(select_cols)} FROM questions WHERE disabled = 0"
    ).fetchall()
    rows = [dict(r) for r in raw_rows]
    del raw_rows
    row_by_id = {int(r["id"]): r for r in rows}

    # 读取真题卷引用集合（去重时绝不把已被真题卷引用的唯一题号删掉）
    exam_paper_qids: set[int] = set()
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='exam_papers'").fetchone():
        for er in conn.execute("SELECT question_ids FROM exam_papers"):
            try:
                for qid in json.loads(er["question_ids"] or "[]"):
                    exam_paper_qids.add(int(qid))
            except Exception:
                pass

    planned_new_questions: dict[str, dict[str, Any]] = {}

    def _lookup_existing_question(q_str: str) -> dict[str, Any] | None:
        hit = planned_new_questions.get(q_str)
        if hit is not None:
            return hit
        er = conn.execute(
            "SELECT id, options, image, disabled FROM questions WHERE question = ? LIMIT 1",
            (q_str,),
        ).fetchone()
        if not er:
            return None
        return {
            "id": int(er["id"]),
            "opt_sig": _normalized_opt_sig(er["options"]),
            "image": (er["image"] or "").strip(),
            "disabled": int(er["disabled"] or 0),
        }

    plan: dict[int, dict[str, Any]] = {}
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)

    def _plan_stem_update(
        qid: int,
        new_q: str,
        dup_bucket: str,
        dup_note: str,
        *,
        row_meta: dict[str, Any] | None = None,
    ) -> tuple[bool, str | None, int | None]:
        """检查修改 question 后是否与现有或计划题干冲突：
        - 若目标题干属于同选项、非不同图示的活跃真重复题：隔离本行，返回 (False, None, dup_owner)
        - 若目标题干属于不同选项/不同图示的独立真题（或冲突行已停用）：加洁净短标识消歧，绝不误删独立好题！
        """
        my_opt = _normalized_opt_sig(row_meta.get("options")) if row_meta else ""
        my_img = ((row_meta.get("image") or "").strip()) if row_meta else ""
        my_sub = ((row_meta.get("submodule") or "").strip()) if row_meta else ""

        owner_info = _lookup_existing_question(new_q)
        if owner_info and owner_info["id"] != qid:
            same_opts = (not my_opt) or (not owner_info["opt_sig"]) or (my_opt == owner_info["opt_sig"])
            is_distinct_figure = (
                (my_sub == "图形推理" or bool(_FIGURE_STEM_RE.search(new_q)))
                and bool(my_img)
                and bool(owner_info["image"])
                and my_img != owner_info["image"]
            )
            if owner_info["disabled"] == 0 and same_opts and not is_distinct_figure:
                dup_owner = owner_info["id"]
                plan[qid] = {
                    "bucket": dup_bucket,
                    "updates": {
                        "disabled": 1
                        if dup_bucket.startswith("disabled_changshi")
                        or dup_bucket in ("disabled_manual", "disabled_yanyu_blank_duplicate")
                        else 2
                    },
                    "report_status": "fixed",
                    "report_note": dup_note.format(dup_owner=dup_owner),
                }
                buckets[dup_bucket].append({"id": qid, "dup_of": dup_owner, "q": new_q[:80]})
                return False, None, dup_owner

            # 独立好题仅因 UNIQUE(question) 撞通用短问句（如“下列各项中，有语病的一项是：”）：用子类标签无损消歧
            tag_label = my_sub or "真题"
            cand = f"（{tag_label}）{new_q}"
            if _lookup_existing_question(cand) is not None:
                cand = f"（{tag_label}·{qid}）{new_q}"
            new_q = cand

        planned_new_questions[new_q] = {
            "id": qid,
            "opt_sig": my_opt,
            "image": my_img,
            "disabled": 0,
        }
        return True, new_q, None

    # ------------------------------------------------------------------
    # Pass 0: 同 material_hash 资料分析兄弟题缺失配图无损回填（严格限定 ≥200×100px 完整图表且文解一致）
    # ------------------------------------------------------------------
    sibling_img_fill: dict[int, str] = {}
    if has_mat_hash:
        mh_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in rows:
            mh = r.get("material_hash")
            if r["module"] == "ziliao" and mh and mh != "-":
                mh_groups[mh].append(r)
        for mh, members in mh_groups.items():
            good_imgs = {
                str(m["image"]).strip()
                for m in members
                if m.get("image") and _is_real_chart_img(m.get("image"), qimg_dir)
            }
            if len(good_imgs) == 1:
                only_img = next(iter(good_imgs))
                for m in members:
                    if not (m.get("image") and str(m["image"]).strip()):
                        if _stem_expl_coherent(
                            m.get("question") or "",
                            m.get("explanation") or "",
                            "ziliao",
                            m.get("submodule") or "",
                            options=m.get("options"),
                        ):
                            sibling_img_fill[int(m["id"])] = only_img

    # Step A: 人工核验清单优先（幂等）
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
        if all(r.get(k) == v for k, v in updates.items()):
            continue
        new_q = updates.get("question")
        if new_q is not None and new_q != r["question"]:
            ok, final_q, _ = _plan_stem_update(
                qid,
                new_q,
                "disabled_manual",
                "修复后与库内已有完整题目 #{dup_owner} 完全重复，已下架重复受损副本",
                row_meta=r,
            )
            if not ok:
                continue
            updates["question"] = final_q
        plan[qid] = {
            "bucket": "fixed_manual",
            "updates": updates,
            "report_status": "fixed",
            "report_note": spec["note"],
        }
        buckets["fixed_manual"].append({"id": qid, "module": r["module"], "q": (r["question"] or "")[:80]})

    telemetry_r18_tu = 0
    telemetry_r19_multi_chart = 0

    # 统计跨多模块重复串挂的细长小条（如同一张 95×20 碎片被误挂到数量+判断+言语），用于安全清空
    thin_img_modules: dict[str, set[str]] = defaultdict(set)
    if qimg_dir:
        for r in rows:
            im = (r.get("image") or "").strip()
            if im.startswith("/qimg/") and is_thin_formula_strip(im, qimg_dir, max_width=200, max_height=30):
                thin_img_modules[im].add(r["module"] or "")

    # ------------------------------------------------------------------
    # Pass 1: 全五模块逐题根因规则扫描
    # ------------------------------------------------------------------
    for r in rows:
        qid = int(r["id"])
        if qid in plan:
            continue

        mod = r["module"] or ""
        sub = r["submodule"] or ""
        q_text = r["question"] or ""
        e_text = r["explanation"] or ""
        opts = r["options"]
        opt_imgs = r.get("option_imgs")
        extra_imgs = r.get("extra_imgs")
        img = sibling_img_fill.get(qid) or r.get("image")
        updates: dict[str, Any] = {}
        if qid in sibling_img_fill:
            updates["image"] = sibling_img_fill[qid]

        if "[图]" in e_text:
            telemetry_r18_tu += 1
        if is_multi_chart_suspect(mod, img, e_text, extra_imgs=extra_imgs):
            telemetry_r19_multi_chart += 1

        # 1.1) 题干夹带完整答案解析块（如 #6586405）直接隔离
        if _ANSWER_DUMP_IN_STEM_RE.search(q_text):
            plan[qid] = {
                "bucket": "disabled_stem_answer_dump",
                "updates": {"disabled": 2},
                "report_status": "fixed",
                "report_note": "题干导入时混入完整选项、答案与解析正文，已隔离下架",
            }
            buckets["disabled_stem_answer_dump"].append({"id": qid, "module": mod, "q": q_text[:90]})
            continue

        # 1.2) R14：题干或选项关键百分数/增长率缺失
        if mod in ("ziliao", "shuliang") and (is_missing_pct_in_stem(q_text) or is_missing_pct_in_options(mod, opts)):
            plan[qid] = {
                "bucket": "disabled_missing_pct",
                "updates": {"disabled": 1},
                "report_status": "fixed",
                "report_note": "题干、材料或选项在原导入时丢失关键增长率或百分比数据导致无法计算，已下架该题",
            }
            buckets["disabled_missing_pct"].append(
                {"id": qid, "module": mod, "batch": r["import_batch"], "q": q_text[:90]}
            )
            continue

        # 1.3) R15：资料分析/数量缺图缺材料 + 声明配图文件缺失（含细长公式条、单选项图/趋势图挤掉统计表）
        miss_reason = is_ziliao_missing_material(
            mod, q_text, img, e_text, qimg_dir=qimg_dir, extra_imgs=extra_imgs, options=opts
        )
        if miss_reason or missing_image_files(img, opt_imgs, qimg_dir, extra_imgs=extra_imgs):
            plan[qid] = {
                "bucket": "disabled_missing_material",
                "updates": {"disabled": 1},
                "report_status": "fixed",
                "report_note": "资料分析/配图题缺少必需的统计图表或文字材料正文，已下架该题",
            }
            buckets["disabled_missing_material"].append(
                {"id": qid, "module": mod, "batch": r["import_batch"], "kind": miss_reason or "missing_file", "q": q_text[:90]}
            )
            continue

        # 1.3b) R31：孤立母材料缺失（言语篇章阅读 / 判断推理一拖五）
        parent_miss = is_missing_parent_material(mod, sub, q_text, e_text)
        if parent_miss:
            plan[qid] = {
                "bucket": "disabled_missing_parent_material",
                "updates": {"disabled": 2},
                "report_status": "fixed",
                "report_note": "该题属于篇章阅读或一拖五题组但缺失公共材料正文，已隔离下架",
            }
            buckets["disabled_missing_parent_material"].append(
                {"id": qid, "module": f"{mod}/{sub}", "kind": parent_miss, "q": q_text[:90]}
            )
            continue

        # 1.3c) R32：合成类比推理题解析与选项脱节
        if is_synthetic_leibi_expl_mismatch(mod, sub, q_text, opts, e_text):
            plan[qid] = {
                "bucket": "disabled_leibi_expl_mismatch",
                "updates": {"disabled": 2},
                "report_status": "fixed",
                "report_note": "该类比推理题的选项与解析对应关系脱节（原库改写未同步解析），已隔离下架",
            }
            buckets["disabled_leibi_expl_mismatch"].append(
                {"id": qid, "module": f"{mod}/{sub}", "q": q_text[:90], "e": e_text[:90]}
            )
            continue

        # 1.4) R26：仅存 1 张图的资料分析但解析明确引用图2/表2（实图验证缺第二张图不可解）
        if is_multi_chart_suspect(mod, img, e_text, extra_imgs=extra_imgs):
            plan[qid] = {
                "bucket": "disabled_multi_chart_missing",
                "updates": {"disabled": 2},
                "report_status": "fixed",
                "report_note": "资料分析为双图/双表题但原批次仅入库图1，缺失图2/表2导致无法作答，已隔离待补图",
            }
            buckets["disabled_multi_chart_missing"].append(
                {"id": qid, "module": mod, "batch": r["import_batch"], "img": img, "q": q_text[:80], "e": e_text[:80]}
            )
            continue

        # 1.5) R17：选项文本完全重复（且无选项图）或高置信标准答案冲突
        opts_dict = _parse_options_dict(opts)
        has_oimg = False
        if opt_imgs:
            try:
                od = json.loads(opt_imgs) if isinstance(opt_imgs, str) else opt_imgs
                has_oimg = bool(isinstance(od, dict) and any(od.values()))
            except Exception:
                has_oimg = False
        if opts_dict and not has_oimg and _bad_options_structural(opts_dict) == "options_duplicate_value":
            plan[qid] = {
                "bucket": "disabled_duplicate_options",
                "updates": {"disabled": 2},
                "report_status": "fixed",
                "report_note": "题目存在两个及以上完全相同的选项文本，已隔离待核修",
            }
            buckets["disabled_duplicate_options"].append(
                {"id": qid, "module": mod, "batch": r["import_batch"], "opts": str(opts_dict)[:90]}
            )
            continue

        if strict_answer_conflict(r):
            plan[qid] = {
                "bucket": "disabled_answer_conflict",
                "updates": {"disabled": 2},
                "report_status": "fixed",
                "report_note": "题目解析最终结论与标准答案字母矛盾，已隔离待核校",
            }
            buckets["disabled_answer_conflict"].append(
                {"id": qid, "module": mod, "ans": r["answer"], "q": q_text[:70], "e": e_text[-90:]}
            )
            continue

        # 1.6) R16 / R20 / R21 / R24：全五模块对称分类纠偏 + 错拼隔离 + 无关粘连材料剥离（先剥离再判缺图/微缩图，避免误杀好题！）
        if mod in VALID_MODULES:
            act, target_mod, target_sub = detect_canonical_module(
                mod, q_text, e_text, options=opts, submodule=sub, image=img
            )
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
                stripped_q = strip_spliced_material_prefix(
                    q_text, e_text, target_mod, target_sub, options=opts, image=img
                )
                effective_q = stripped_q if stripped_q is not None else q_text
                if (
                    target_mod in ("ziliao", "shuliang")
                    and (
                        is_missing_pct_in_stem(effective_q)
                        or is_ziliao_missing_material(target_mod, effective_q, img, e_text)
                    )
                ) or is_missing_required_figure(
                    target_mod,
                    target_sub,
                    effective_q,
                    opts,
                    img,
                    option_imgs=opt_imgs,
                    extra_imgs=extra_imgs,
                    qimg_dir=qimg_dir,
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
                if is_tiny_formula_stem_hole(
                    target_mod,
                    effective_q,
                    img,
                    qimg_dir,
                    extra_imgs=extra_imgs,
                    require_hole_signal=(stripped_q is not None and target_mod == "shuliang"),
                ):
                    plan[qid] = {
                        "bucket": "disabled_tiny_formula_stem_hole",
                        "updates": {"disabled": 2},
                        "report_status": "fixed",
                        "report_note": "题干行内公式图片被导入器剥离导致关键数值空缺或主图被挤占，已隔离待修复",
                    }
                    buckets["disabled_tiny_formula_stem_hole"].append(
                        {"id": qid, "module": target_mod, "batch": r["import_batch"], "img": img, "q": effective_q[:90]}
                    )
                    continue

                updates.update({"module": target_mod, "submodule": target_sub, "tag3": None})
                if is_tiny_image(img, qimg_dir, extra_imgs=extra_imgs):
                    updates["image"] = None
                if stripped_q is not None:
                    ok, final_q, _ = _plan_stem_update(
                        qid,
                        stripped_q,
                        "disabled_changshi_duplicate_after_strip",
                        "题干错拼无关前缀，剥离后与库内已有题目 #{dup_owner} 重复，已下架重复错拼题",
                        row_meta={**r, "submodule": target_sub, "image": updates.get("image", img)},
                    )
                    if not ok:
                        continue
                    updates["question"] = final_q
                fixed_e = restore_logic_arrows_in_explanation(e_text)
                if fixed_e != e_text:
                    updates["explanation"] = fixed_e
                bucket_name = (
                    "reclassified_and_stripped_from_changshi"
                    if mod == "changshi" and stripped_q is not None
                    else ("reclassified_from_changshi" if mod == "changshi" else "reclassified_cross_module")
                )
                plan[qid] = {
                    "bucket": bucket_name,
                    "updates": updates,
                    "report_status": "fixed",
                    "report_note": f"已将题目归正至 {target_mod}/{target_sub}",
                }
                buckets[bucket_name].append(
                    {"id": qid, "from": f"{mod}/{sub}", "to": f"{target_mod}/{target_sub}", "q": effective_q[:80]}
                )
                continue

            # 同模块下先剥离粘连无关材料前缀（szt `材料①... 问题：` & xt `(材料 N)`）与 R27 残留
            eff_q = q_text
            eff_e = e_text
            eff_img = img
            fix_tags: list[str] = []

            stripped_same = strip_spliced_material_prefix(eff_q, eff_e, mod, sub, options=opts, image=eff_img)
            if stripped_same is not None and stripped_same != eff_q:
                eff_q = stripped_same
                fix_tags.append("glued_material")

            # R27：HTML 实体解码、上题答案尾句剥离、题干末尾重复选项剥离
            q_unesc = unescape_html_entities(eff_q)
            if q_unesc != eff_q:
                eff_q = q_unesc
                fix_tags.append("html_entity")
            e_unesc = unescape_html_entities(eff_e)
            if e_unesc != eff_e:
                eff_e = e_unesc
                fix_tags.append("html_entity")

            q_noleak = strip_prev_answer_leak(eff_q)
            if q_noleak != eff_q:
                eff_q = q_noleak
                fix_tags.append("prev_ans_leak")
            elif _PREV_ANS_LEAK_HEAD_RE.match(eff_q):
                # 无法安全剥离出正常新题（剩余内容仍为“解法二/方法二”纯解析块），直接隔离
                plan[qid] = {
                    "bucket": "disabled_stem_answer_dump",
                    "updates": {"disabled": 2},
                    "report_status": "fixed",
                    "report_note": "题干导入时混入上题多段解法正文且缺失本题真实题干，已隔离下架",
                }
                buckets["disabled_stem_answer_dump"].append({"id": qid, "module": mod, "q": eff_q[:90]})
                continue

            q_noopt = strip_embedded_options_in_stem(eff_q, opts)
            if q_noopt != eff_q:
                eff_q = q_noopt
                fix_tags.append("embedded_opts")

            # R25：微缩行内公式小图（≤80×60px）与细长公式条（高 ≤55px、宽 <360px）检查
            if is_tiny_image(eff_img, qimg_dir, extra_imgs=extra_imgs):
                if sub == "图形推理" or is_tiny_formula_stem_hole(
                    mod,
                    eff_q,
                    eff_img,
                    qimg_dir,
                    extra_imgs=extra_imgs,
                    require_hole_signal=("glued_material" in fix_tags and mod == "shuliang"),
                ):
                    plan[qid] = {
                        "bucket": "disabled_tiny_formula_stem_hole",
                        "updates": {"disabled": 2},
                        "report_status": "fixed",
                        "report_note": "题干行内公式图片被导入器剥离导致关键数值空缺或主图被挤占，已隔离待修复",
                    }
                    buckets["disabled_tiny_formula_stem_hole"].append(
                        {"id": qid, "module": mod, "batch": r["import_batch"], "img": eff_img, "q": eff_q[:90]}
                    )
                    continue
                # 题干本身完整（例如粘连材料遗留小图、空白下划线图、无损化学符号图）：清空冗余微缩主图即可！
                eff_img = None
                updates["image"] = None
                fix_tags.append("tiny_bogus_img")
            elif is_thin_formula_strip(eff_img, qimg_dir, extra_imgs=extra_imgs):
                if is_tiny_formula_stem_hole(mod, eff_q, eff_img, qimg_dir, extra_imgs=extra_imgs):
                    plan[qid] = {
                        "bucket": "disabled_tiny_formula_stem_hole",
                        "updates": {"disabled": 2},
                        "report_status": "fixed",
                        "report_note": "题干细长公式条挤占配图或存在多处公式挖空导致无法作答，已隔离待修复",
                    }
                    buckets["disabled_tiny_formula_stem_hole"].append(
                        {"id": qid, "module": mod, "batch": r["import_batch"], "img": eff_img, "q": eff_q[:90]}
                    )
                    continue
                is_cross_mod_stray = len(thin_img_modules.get((eff_img or "").strip(), set())) >= 2
                is_yanyu_stray = (
                    mod == "yanyu"
                    and is_thin_formula_strip(eff_img, qimg_dir, extra_imgs=extra_imgs, max_width=150, max_height=28)
                    and "公式" not in eff_q
                    and "反应" not in eff_q
                )
                if is_cross_mod_stray or is_yanyu_stray:
                    eff_img = None
                    updates["image"] = None
                    fix_tags.append("tiny_bogus_img")

            # R15 全模块必配图/表缺失检查（必须在剥离无关粘连材料前缀并清理冗余微缩图之后执行）
            miss_fig = is_missing_required_figure(
                mod, sub, eff_q, opts, eff_img, option_imgs=opt_imgs, extra_imgs=extra_imgs, qimg_dir=qimg_dir
            )
            if miss_fig:
                plan[qid] = {
                    "bucket": "disabled_missing_figure",
                    "updates": {"disabled": 2},
                    "report_status": "fixed",
                    "report_note": "题干明确依赖配图或统计表但未入库对应图片/表格，已隔离待补图",
                }
                buckets["disabled_missing_figure"].append(
                    {"id": qid, "module": f"{mod}/{sub}", "kind": miss_fig, "q": eff_q[:90]}
                )
                continue

            # R29：剥离/清图后检查是否仍是同模块三边失联/张冠李戴错拼（细长公式条不屏蔽错拼检测）
            splice_img = None if is_thin_formula_strip(eff_img, qimg_dir, extra_imgs=extra_imgs, max_width=260, max_height=55) else eff_img
            if is_same_module_splice_mismatch(mod, sub, eff_q, opts, eff_e, splice_img):
                plan[qid] = {
                    "bucket": "disabled_same_module_splice",
                    "updates": {"disabled": 2},
                    "report_status": "fixed",
                    "report_note": "题干与选项/解析错拼自两道无关题目，已隔离下架",
                }
                buckets["disabled_same_module_splice"].append(
                    {"id": qid, "module": f"{mod}/{sub}", "batch": r["import_batch"], "q": eff_q[:80], "e": eff_e[:80]}
                )
                continue

            # R22 / R28：言语逻辑填空缺横线补全
            if mod == "yanyu" and eff_q:
                filled_q = normalize_logic_fill_blanks(mod, sub, eff_q, opts)
                if filled_q != eff_q:
                    eff_q = filled_q
                    fix_tags.append("yanyu_blanks")

            # R23：逻辑翻译解析箭头还原
            if "[图]" in eff_e:
                arrowed = restore_logic_arrows_in_explanation(eff_e)
                if arrowed != eff_e:
                    eff_e = arrowed
                    fix_tags.append("logic_arrows")

            if eff_q != q_text:
                dup_b = (
                    "disabled_yanyu_blank_duplicate"
                    if fix_tags == ["yanyu_blanks"]
                    else "disabled_duplicate_after_clean"
                )
                ok, final_q, _ = _plan_stem_update(
                    qid,
                    eff_q,
                    dup_b,
                    "题干修复规范化后与库内完整题 #{dup_owner} 重复，已下架重复受损副本",
                    row_meta={**r, "image": eff_img},
                )
                if not ok:
                    continue
                eff_q = final_q or eff_q
                updates["question"] = eff_q
            if eff_e != e_text:
                updates["explanation"] = eff_e

            if updates:
                if "glued_material" in fix_tags:
                    bname = "fixed_glued_material_stripped"
                    note = "已剥离题干头部粘连的无关阅读材料前缀，恢复完整原题"
                elif "prev_ans_leak" in fix_tags or "embedded_opts" in fix_tags or "html_entity" in fix_tags:
                    bname = "fixed_stem_clean_r27"
                    note = "已清理题干/解析中的上题答案残留、重复选项或 HTML 实体"
                elif "yanyu_blanks" in fix_tags:
                    bname = "fixed_yanyu_blanks"
                    note = "已自动补全逻辑填空缺失的画横线占位符（________）"
                elif "logic_arrows" in fix_tags:
                    bname = "fixed_logic_arrows"
                    note = "已将解析中的逻辑推出箭头占位符 [图] 还原为可读符号（→ / ¬）"
                elif "tiny_bogus_img" in fix_tags:
                    bname = "fixed_tiny_bogus_image_cleared"
                    note = "已清除题干误挂的冗余行内微缩图标，恢复纯文本题面"
                else:
                    bname = "fixed_ziliao_sibling_image"
                    note = "已从同材料兄弟题无损回填缺失的资料分析统计图表"
                plan[qid] = {
                    "bucket": bname,
                    "updates": updates,
                    "report_status": "fixed",
                    "report_note": note,
                }
                buckets[bname].append(
                    {"id": qid, "module": f"{mod}/{sub}", "tags": fix_tags, "before": q_text[:70], "after": eff_q[:70]}
                )

    # ------------------------------------------------------------------
    # Pass 2 (R30): 全局近似重复在库题择优保留 1 份，其余隔离 disabled=2
    # ------------------------------------------------------------------
    dedupe_groups: dict[bytes, list[int]] = defaultdict(list)
    for r in rows:
        qid = int(r["id"])
        p = plan.get(qid)
        if p and p["updates"].get("disabled", 0) != 0:
            continue
        eff_q = (p["updates"].get("question") if p else None) or r["question"] or ""
        eff_img = p["updates"]["image"] if (p and "image" in p["updates"]) else r.get("image")
        k = normalized_dedupe_key(
            eff_q,
            r["options"],
            image=eff_img,
            option_imgs=r.get("option_imgs"),
            submodule=(p["updates"].get("submodule") if p else None) or r.get("submodule"),
        )
        if k:
            dedupe_groups[hashlib.blake2b(k.encode("utf-8"), digest_size=12).digest()].append(qid)

    def _keeper_score(qid: int) -> tuple:
        r = row_by_id[qid]
        has_clean_hs = int(r.get("has_clean_hs") or 0)
        expl = (r.get("explanation") or "").strip()
        return (
            1 if qid in exam_paper_qids else 0,
            has_clean_hs,
            0 if ("[图]" in expl and not has_clean_hs) else 1,
            1 if r.get("is_real") else 0,
            1 if _is_non_tiny_img(r.get("image"), qimg_dir) else 0,
            1 if r.get("tag3") else 0,
            min(len(expl), 400),
            -qid,
        )

    for _, member_ids in dedupe_groups.items():
        if len(member_ids) < 2:
            continue
        ordered = sorted(member_ids, key=_keeper_score, reverse=True)
        keeper_id = ordered[0]
        for dqid in ordered[1:]:
            # 若该副本被真题卷引用，跳过下架以免导致真题卷缺题
            if dqid in exam_paper_qids:
                continue
            dup = row_by_id[dqid]
            plan[dqid] = {
                "bucket": "disabled_near_duplicate",
                "updates": {"disabled": 2},
                "report_status": "fixed",
                "report_note": f"与库内更优质同题 #{keeper_id} 近似重复，已隔离去重",
            }
            buckets["disabled_near_duplicate"].append(
                {"id": dqid, "keep": keeper_id, "module": dup["module"], "batch": dup["import_batch"], "q": (dup["question"] or "")[:75]}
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
            if qrow and int(qrow["disabled"] or 0) != 0:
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
        "disabled_missing_parent_material": len(buckets["disabled_missing_parent_material"]),
        "disabled_leibi_expl_mismatch": len(buckets["disabled_leibi_expl_mismatch"]),
        "disabled_missing_figure": len(buckets["disabled_missing_figure"]),
        "disabled_multi_chart_missing": len(buckets["disabled_multi_chart_missing"]),
        "disabled_tiny_formula_stem_hole": len(buckets["disabled_tiny_formula_stem_hole"]),
        "disabled_duplicate_options": len(buckets["disabled_duplicate_options"]),
        "disabled_answer_conflict": len(buckets["disabled_answer_conflict"]),
        "disabled_stem_answer_dump": len(buckets["disabled_stem_answer_dump"]),
        "disabled_changshi_mismatch": len(buckets["disabled_changshi_mismatch"]),
        "disabled_cross_module_mismatch": len(buckets["disabled_cross_module_mismatch"]),
        "disabled_same_module_splice": len(buckets["disabled_same_module_splice"]),
        "disabled_changshi_broken_ziliao": len(buckets["disabled_changshi_broken_ziliao"]),
        "disabled_changshi_duplicate_after_strip": len(buckets["disabled_changshi_duplicate_after_strip"]),
        "disabled_duplicate_after_clean": len(buckets["disabled_duplicate_after_clean"]),
        "disabled_yanyu_blank_duplicate": len(buckets["disabled_yanyu_blank_duplicate"]),
        "disabled_near_duplicate": len(buckets["disabled_near_duplicate"]),
        "disabled_manual": len(buckets["disabled_manual"]),
        "reclassified_from_changshi": len(buckets["reclassified_from_changshi"]),
        "reclassified_and_stripped_from_changshi": len(buckets["reclassified_and_stripped_from_changshi"]),
        "reclassified_cross_module": len(buckets["reclassified_cross_module"]),
        "fixed_ziliao_sibling_image": len(buckets["fixed_ziliao_sibling_image"]),
        "fixed_glued_material_stripped": len(buckets["fixed_glued_material_stripped"]),
        "fixed_stem_clean_r27": len(buckets["fixed_stem_clean_r27"]),
        "fixed_yanyu_blanks": len(buckets["fixed_yanyu_blanks"]),
        "fixed_tiny_bogus_image_cleared": len(buckets["fixed_tiny_bogus_image_cleared"]),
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
    parser.add_argument("--qimg", default=None, help="本地 /data/qimg 目录（用于校验配图文件存在与微缩公式图检测）")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="仅审计不落库（默认）")
    mode.add_argument("--apply", action="store_true", help="写入备份表并落库")
    parser.add_argument("--resolve-reports", action="store_true", help="同步闭环对应的 open question_reports")
    parser.add_argument("--samples", type=int, default=0, help="每个变更桶随机抽样数量")
    args = parser.parse_args()

    result = run_cleanup(
        args.db,
        qimg_dir=args.qimg,
        apply=bool(args.apply),
        resolve_reports=bool(args.resolve_reports),
        samples=args.samples,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
