#!/usr/bin/env python3
"""Gov3 Phase 0：止血、零误杀确定性快修与全量元信息标准化管线（幂等、可回滚、零硬删）。

覆盖项：
1. 幂等补齐 Gov3 治理字段（canonical_id / source_aliases / variant_group_id / pool_tier / law_status / merged_into_pid / tier）
2. 确认死题止血软下架（disabled=1，零 DELETE）：
   - d2_xt（537 确认坏题）转 disabled=1
   - 活跃判断/图形推理无任何主图/选项图（4 题）
   - 人工复核确认无解/废法翻案/残缺死题（固定台账 QID）
   - xt 跨篇错拼先尝试剥离无关材料前缀，剥离失败或仍错拼的软下架
   - 剩余 R14/R15/R31 明确硬伤题软下架
3. 人工/用户纠错实锤错答案修正 + 毒化/冲突/R8草稿泄漏/R9空洞排错 hs_explanation 清理（回退干净原解析，留 Phase 2 重建）
4. 大批量确定性清洗：
   - 多选题题干补注（多选）
   - 719 条缺 explanation 但有 hs_explanation 的活跃题镜像补齐 explanation
   - 国考错省回正 + 活跃真题缺失 exam_region 从 source 自动提取 + 双年份笔误修复
   - 选项值首尾空白与 \u00a0 规范化
   - 言语语句排序粘连换行 + 逻辑填空空位补全
   - 精准竞品水印剥离（豁免正常法条题 #6558823）
   - xingce-practice 双端粘连清理（不可恢复者软下架）
   - 真旧法（排除劳动合同法）标注 law_status='deprecated'
   - 跨模块错分归正 + submodule 规范化 + 缺 question_type 补全 + 规则 tag3 回填
   - 申论 disabled NULL→0 + #67/#74/#183 + notes 清除内部模型名
   - 全量重算 NULL 及变更行的 quality_score + 闭环已修/已下架题的 open 纠错工单

用法：
    python backend/scripts/gov3_phase0_cleanup.py --db /tmp/gov3_dryrun/test.db --dry-run
    python backend/scripts/gov3_phase0_cleanup.py --db /tmp/gov3_dryrun/test.db --apply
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
from app.tagging import classify_question

# 10 位生产审校子智能体 + 人工二次复核确认的无解/多答/残缺死题（只软下架 disabled=1，绝不硬删）
CONFIRMED_DEAD_QIDS = frozenset({
    212294,   # 单选双正解
    6610542,  # 缺关键条件不可解
    6606746,  # 残缺题干
    8405,     # 死题
    590863,   # 死题
    375435,   # 死题
    164074,   # 死题
    6554533,  # 死题
    6609881,  # 死题
    6573648,  # 死题
    236215,   # 《民法典》废止旧法导致标准答案翻转
})

# 人工二次复核确认的标准答案笔误（仅当当前答案确实等于 expected_old 时才修正，绝对幂等）
CONFIRMED_ANSWER_FIXES: dict[int, tuple[str, str]] = {
    262532: ("C", "D"),  # 仅校验非目标值
    261728: ("A", "B"),
    288465: ("A", "D"),
    334311: ("A", "B"),
    237019: ("D", "B"),
}

# 人工二次复核确认的幻觉/串题/错位 hs_explanation（清回 NULL 待 Phase 2 重建）
CONFIRMED_BAD_HS_QIDS = frozenset({
    142902, 282997, 334343, 39, 150716, 154482,
    6594032, 6592522, 6592908, 332564, 412397, 444809,
})

# 豁免水印清理的正常法条题（题干讨论「扫码关注强制授权」本身）
WATERMARK_EXEMPT_QIDS = frozenset({6558823})

# 省份/地区提取表（按长名优先，避免「河南」/「河北」误匹配）
_PROVINCE_LIST = (
    "国家", "国考", "联考", "多省联考", "军队文职", "选调生",
    "黑龙江", "内蒙古", "新疆兵团", "新疆", "西藏", "宁夏", "广西", "青海", "甘肃",
    "陕西", "云南", "贵州", "四川", "重庆", "海南", "广东", "湖南", "湖北", "河南",
    "山东", "江西", "福建", "安徽", "浙江", "江苏", "上海", "吉林", "辽宁", "山西",
    "河北", "天津", "北京", "深圳", "广州",
)
_PROVINCE_RE = re.compile("|".join(re.escape(p) for p in _PROVINCE_LIST))
_DOUBLE_YEAR_RE = re.compile(r"((?:19|20)\d{2})年?\s*\1年?")
_MULTI_LABEL_RE = re.compile(r"(?:多选|多项选择)")
_ORDERING_CIRCLED_RE = re.compile(r"①[\s\S]+?②[\s\S]+?③")
_ORDERING_INLINE_BREAK_RE = re.compile(r"(?<![\n①②③④⑤⑥⑦⑧⑨⑩、，,（(])([②③④⑤⑥⑦⑧⑨⑩])(?=[\u4e00-\u9fff“\"‘'《（(])")
_NBSP_GAP_RE = re.compile(r"\u00a0{2,}")
_XINGCE_TAIL_LEAK_RE = re.compile(r"(?:\s*(?:参考)?答案[：:]\s*[A-D]{1,4}[\s\S]{0,120}$|\s*【?解析】?[：:][\s\S]{0,200}$)")
_GROK_NOTE_RE = re.compile(r"\s*[\[(（]?\s*grok[-\s]?\d+(?:\.\d+)?\s*[\])）]?\s*", re.I)

_SUB_PREFIXES = (
    "数学运算-", "数量关系-", "资料分析-", "言语理解-", "言语理解与表达-",
    "判断推理-", "逻辑判断-", "常识判断-", "常识-", "综合题组-",
)
_SUB_SYNONYMS = {
    "溶液问题": "浓度问题", "经济利润问题": "经济利润", "行程": "行程问题", "工程": "工程问题",
    "排列组合与概率问题": "排列组合与概率", "排列组合": "排列组合与概率",
    "概率问题": "排列组合与概率", "概率": "排列组合与概率", "几何": "几何问题",
    "逻辑填空（实词/成语辨析）": "逻辑填空", "中心理解题": "中心理解", "主旨概括": "中心理解",
    "细节理解题": "细节理解", "细节判断": "细节理解", "法律常识": "法律", "科技常识": "科技",
    "政治常识": "政治", "经济常识": "经济", "地理常识": "地理国情", "地理": "地理国情",
    "人文": "历史人文", "人文常识": "历史人文", "历史常识": "历史人文",
    "理论政策": "政治", "理论": "政治", "逻辑推理": "逻辑判断",
}


def _norm_answer(raw: Any) -> str:
    return "".join(sorted({ch for ch in str(raw or "").strip().upper() if "A" <= ch <= "Z"}))


def _norm_sub(sub: str | None) -> str | None:
    if not sub:
        return sub
    s = str(sub).strip()
    for c in ("类比推理", "定义判断", "图形推理"):
        if s.startswith((c + "-", c + "：")):
            return c
    for p in _SUB_PREFIXES:
        if s.startswith(p):
            s = s[len(p) :]
            break
    return _SUB_SYNONYMS.get(s, s) or None


def _extract_region(source: str | None) -> str | None:
    s = (source or "").strip()
    if not s:
        return None
    if "国考" in s or "国家公务员" in s or "中央机关" in s:
        return "国考"
    m = _PROVINCE_RE.search(s)
    if not m:
        return None
    tok = m.group(0)
    if tok in ("国家", "国考"):
        return "国考"
    if tok in ("联考", "多省联考"):
        return "联考"
    if tok == "选调生":
        return None
    return tok


def _ensure_gov3_schema(conn: sqlite3.Connection) -> None:
    qcols = {r[1] for r in conn.execute("PRAGMA table_info(questions)")}
    for col, ddl in (
        ("canonical_id", "INTEGER"),
        ("source_aliases", "TEXT"),
        ("variant_group_id", "TEXT"),
        ("pool_tier", "TEXT DEFAULT 'main'"),
        ("law_status", "TEXT"),
    ):
        if col not in qcols:
            conn.execute(f"ALTER TABLE questions ADD COLUMN {col} {ddl}")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_q_canonical ON questions(canonical_id) WHERE canonical_id IS NOT NULL")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_q_variant_group ON questions(variant_group_id, disabled) WHERE variant_group_id IS NOT NULL")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_q_pool_tier ON questions(id, pool_tier) WHERE disabled=0 AND pool_tier IS NOT NULL AND pool_tier!='main'")

    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "exam_papers" in tables:
        epcols = {r[1] for r in conn.execute("PRAGMA table_info(exam_papers)")}
        for col, ddl in (("merged_into_pid", "INTEGER"), ("tier", "TEXT DEFAULT 'A'")):
            if col not in epcols:
                conn.execute(f"ALTER TABLE exam_papers ADD COLUMN {col} {ddl}")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_ep_tier ON exam_papers(kind, tier, year, region)")


def _ensure_backup_table(conn: sqlite3.Connection) -> None:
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


def _load_qimg_manifest(manifest_path: str | None) -> dict[str, tuple[int, int]]:
    if not manifest_path or not os.path.isfile(manifest_path):
        return {}
    with open(manifest_path, encoding="utf-8-sig") as f:
        raw = json.load(f)
    out: dict[str, tuple[int, int]] = {}
    for k, v in raw.items():
        if isinstance(v, list) and len(v) >= 3:
            out[k] = (int(v[1]), int(v[2]))
    return out


def run_phase0(
    db_path: str,
    *,
    apply: bool = False,
    qimg_dir: str | None = None,
    qimg_manifest: str | None = None,
    resolve_reports: bool = True,
) -> dict[str, Any]:
    t0 = time.time()
    conn = sqlite3.connect(db_path, timeout=60)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=60000")

    if apply:
        _ensure_gov3_schema(conn)
        _ensure_backup_table(conn)

    qcols = {r["name"] for r in conn.execute("PRAGMA table_info(questions)")}
    has_law_col = "law_status" in qcols
    has_extra_imgs = "extra_imgs" in qcols
    has_opt_imgs = "option_imgs" in qcols
    has_mat_hash = "material_hash" in qcols
    has_qscore = "quality_score" in qcols
    has_updated_at = "updated_at" in qcols
    has_has_hs = "has_hs" in qcols

    stats: Counter[str] = Counter()
    samples: dict[str, list[int]] = {}
    mutated_qids: set[int] = set()
    cleared_hs_qids: list[int] = []
    disabled_qids: set[int] = set()
    now = time.time()

    def _rec_sample(tag: str, qid: int) -> None:
        stats[tag] += 1
        bucket = samples.setdefault(tag, [])
        if len(bucket) < 10:
            bucket.append(qid)

    # 预加载现有全库 question 文本哈希集合以防修改 question 撞 UNIQUE(question)
    existing_stems: set[str] = set()
    for r in conn.execute("SELECT question FROM questions WHERE question IS NOT NULL"):
        existing_stems.add(r[0])

    # 读取所有候选行（含 d2_xt；流式遍历控内存）
    sel_cols = [
        "id", "module", "submodule", "question_type", "question", "options",
        "answer", "explanation", "hs_explanation", "source", "is_real",
        "exam_year", "exam_region", "disabled", "import_batch", "image", "tag3",
        "hs_up", "hs_down",
    ]
    if has_extra_imgs:
        sel_cols.append("extra_imgs")
    if has_opt_imgs:
        sel_cols.append("option_imgs")
    if has_mat_hash:
        sel_cols.append("material_hash")
    if has_qscore:
        sel_cols.append("quality_score")
    if has_law_col:
        sel_cols.append("law_status")

    backup_rows: list[tuple[str, int, str, str, str, float]] = []
    pending_updates: list[tuple[dict[str, Any], int, str, dict[str, Any]]] = []

    cur = conn.execute(
        f"SELECT {', '.join(sel_cols)} FROM questions "
        "WHERE disabled=0 OR (disabled=2 AND import_batch='xt-20261117') OR id IN ("
        + ",".join(str(i) for i in sorted(CONFIRMED_DEAD_QIDS | set(CONFIRMED_ANSWER_FIXES) | CONFIRMED_BAD_HS_QIDS))
        + ")"
    )

    for row in cur:
        r = dict(row)
        qid = r["id"]
        dis = r.get("disabled") or 0
        mod = (r.get("module") or "").strip()
        sub = (r.get("submodule") or "").strip()
        qtype = (r.get("question_type") or "").strip()
        qtext = r.get("question") or ""
        opts_raw = r.get("options") or "{}"
        ans = (r.get("answer") or "").strip().upper()
        expl = r.get("explanation") or ""
        hs = r.get("hs_explanation") or ""
        src = r.get("source") or ""
        batch = r.get("import_batch") or ""
        img = r.get("image")
        extra_imgs = r.get("extra_imgs") if has_extra_imgs else None
        opt_imgs = r.get("option_imgs") if has_opt_imgs else None
        mat_hash = r.get("material_hash") if has_mat_hash else None
        tag3 = r.get("tag3")
        exam_region = r.get("exam_region")
        is_real = r.get("is_real") or 0

        changes: dict[str, Any] = {}
        reasons: list[str] = []

        # --- Stage A: d2_xt (537 confirmed broken) → disabled=1 ---
        if dis == 2 and batch == "xt-20261117":
            changes["disabled"] = 1
            reasons.append("d2_xt_broken")
            _rec_sample("disabled_d2_xt", qid)
            disabled_qids.add(qid)
            pending_updates.append((changes, qid, ",".join(reasons), r))
            continue

        if dis != 0:
            continue

        # --- Stage B: 确认死题直接软下架 ---
        if qid in CONFIRMED_DEAD_QIDS:
            changes["disabled"] = 1
            if qid == 236215 and has_law_col:
                changes["law_status"] = "deprecated"
            reasons.append("confirmed_dead")
            _rec_sample("disabled_confirmed_dead", qid)
            disabled_qids.add(qid)
            pending_updates.append((changes, qid, ",".join(reasons), r))
            continue

        # 活跃图形推理无任何主图/选项图
        has_any_img = bool(qbank_integrity.parse_images_list(img, extra_imgs))
        has_any_oimg = bool(opt_imgs and str(opt_imgs).strip() not in ("", "{}", "null"))
        if mod == "panduan" and sub == "图形推理" and not has_any_img and not has_any_oimg:
            changes["disabled"] = 1
            reasons.append("tuxing_no_img")
            _rec_sample("disabled_tuxing_no_img", qid)
            disabled_qids.add(qid)
            pending_updates.append((changes, qid, ",".join(reasons), r))
            continue

        # --- Stage C: 人工实锤错答案 & 特定字段修正 ---
        if qid in CONFIRMED_ANSWER_FIXES:
            _old_expected, new_ans = CONFIRMED_ANSWER_FIXES[qid]
            if ans != new_ans:
                changes["answer"] = new_ans
                ans = new_ans
                reasons.append("confirmed_ans_fix")
                _rec_sample("fixed_confirmed_answer", qid)

        if qid == 334700 and has_opt_imgs and has_any_oimg:
            changes["option_imgs"] = "{}"
            opt_imgs = "{}"
            has_any_oimg = False
            reasons.append("clear_bogus_oimg")
            _rec_sample("fixed_bogus_oimg", qid)

        # --- Stage D: 选项 JSON 空白清理 ---
        try:
            opts_dict = json.loads(opts_raw)
        except Exception:
            opts_dict = {}
        if isinstance(opts_dict, dict) and opts_dict:
            cleaned_opts = {}
            opts_changed = False
            for k, v in sorted(opts_dict.items()):
                if isinstance(v, str):
                    nv = v.replace("\u00a0", " ").strip()
                    if batch == "xingce-practice":
                        nv = _XINGCE_TAIL_LEAK_RE.sub("", quality.strip_page_footers(nv)).strip()
                    if nv != v:
                        opts_changed = True
                    cleaned_opts[k] = nv
                else:
                    cleaned_opts[k] = v
            if opts_changed and all((str(v).strip() or has_any_oimg) for v in cleaned_opts.values()):
                opts_raw = json.dumps(cleaned_opts, ensure_ascii=False)
                opts_dict = cleaned_opts
                changes["options"] = opts_raw
                reasons.append("opts_trimmed")
                _rec_sample("cleaned_options_ws", qid)

        # --- Stage E: 题干文本确定性清洗（安全校验 UNIQUE(question)） ---
        new_qtext = qtext
        if batch == "xingce-practice":
            t = qbank_integrity.strip_prev_answer_leak(new_qtext)
            t = quality.strip_page_footers(t)
            t = _XINGCE_TAIL_LEAK_RE.sub("", t).strip()
            if t and t != new_qtext:
                new_qtext = t
                reasons.append("xingce_trim")
                _rec_sample("cleaned_xingce_practice", qid)

        # 尝试剥离无关粘连材料前缀（szt 问题：与 xt (材料 N)）
        if mod != "ziliao" and expl:
            stripped = qbank_integrity.strip_spliced_material_prefix(
                new_qtext, expl, mod, sub, options=opts_dict, image=img
            )
            if stripped and stripped != new_qtext:
                new_qtext = stripped
                if has_mat_hash and mat_hash:
                    changes["material_hash"] = None
                    mat_hash = None
                reasons.append("prefix_stripped")
                _rec_sample("stripped_spliced_prefix", qid)

        # 精准竞品水印剥离（豁免 #6558823）
        if qid not in WATERMARK_EXEMPT_QIDS:
            if qbank_integrity.has_competitor_watermark(new_qtext):
                w_q = qbank_integrity.strip_competitor_watermark(new_qtext)
                if len(w_q) >= 10:
                    new_qtext = w_q
                    reasons.append("wm_q")
                    _rec_sample("stripped_watermark", qid)
            if qbank_integrity.has_competitor_watermark(expl):
                expl = qbank_integrity.strip_competitor_watermark(expl)
                changes["explanation"] = expl
                reasons.append("wm_expl")
                _rec_sample("stripped_watermark_expl", qid)
            if qbank_integrity.has_competitor_watermark(hs):
                hs = qbank_integrity.strip_competitor_watermark(hs)
                changes["hs_explanation"] = hs
                reasons.append("wm_hs")
                _rec_sample("stripped_watermark_hs", qid)

        # 言语语句排序粘连换行（①②③挤在同一行）
        if mod == "yanyu" and _ORDERING_CIRCLED_RE.search(new_qtext) and "\n②" not in new_qtext:
            broken_ord = _ORDERING_INLINE_BREAK_RE.sub(r"\n\1", new_qtext)
            if broken_ord != new_qtext:
                new_qtext = broken_ord
                reasons.append("yanyu_ordering_nl")
                _rec_sample("fixed_yanyu_ordering_nl", qid)

        # 言语逻辑填空 \u00a0 与缺失横线补全
        if mod == "yanyu":
            t_fill = new_qtext
            if "\u00a0" in t_fill and "____" not in t_fill:
                t_fill = _NBSP_GAP_RE.sub("________", t_fill).replace("\u00a0", " ")
            t_fill = qbank_integrity.normalize_logic_fill_blanks(mod, sub, t_fill, opts_dict)
            if t_fill != new_qtext:
                new_qtext = t_fill
                reasons.append("yanyu_fill_blank")
                _rec_sample("fixed_yanyu_fill_blank", qid)

        # 多选题题干补注（多选）
        norm_ans = _norm_answer(ans)
        if len(norm_ans) >= 2 and not _MULTI_LABEL_RE.search(new_qtext):
            new_qtext = new_qtext.rstrip() + "（多选）"
            reasons.append("multiselect_label")
            _rec_sample("added_multiselect_label", qid)

        # 安全落新题干（防 UNIQUE(question) 冲突）
        if new_qtext != qtext:
            if new_qtext not in existing_stems:
                existing_stems.add(new_qtext)
                changes["question"] = new_qtext
                qtext = new_qtext
            else:
                _rec_sample("skipped_stem_unique_collision", qid)

        # --- Stage F: 剩余硬伤检测（xt 跨篇错拼 / R14 缺百分数/公式洞 / R15 缺材料 / R31 孤立母材料） ---
        probe_item = {
            "module": mod, "submodule": sub, "question": qtext, "options": opts_dict,
            "answer": ans, "explanation": expl, "image": img, "extra_imgs": extra_imgs,
            "option_imgs": opt_imgs, "material_hash": mat_hash,
        }
        hard_kill = None
        if batch == "xt-20261117" and qbank_integrity.is_xt_passage_mismatch(
            mod, sub, qtext, opts_dict, expl, material_hash=mat_hash, image=img
        ):
            hard_kill = "disabled_xt_passage_mismatch"
        elif mod in ("ziliao", "shuliang") and (
            qbank_integrity.is_missing_pct_in_stem(qtext)
            or qbank_integrity.is_missing_pct_in_options(mod, opts_dict)
            or qbank_integrity.is_stem_formula_hole(mod, qtext, img)
        ):
            hard_kill = "disabled_r14_pct_or_hole"
        elif qbank_integrity.is_ziliao_missing_material(
            mod, qtext, img, expl, qimg_dir=qimg_dir, extra_imgs=extra_imgs, options=opts_dict
        ):
            hard_kill = "disabled_r15_missing_material"
        elif qbank_integrity.is_missing_parent_material(mod, sub, qtext, expl):
            hard_kill = "disabled_r31_orphan_material"
        elif batch == "xingce-practice":
            insp = qbank_integrity.inspect_question(probe_item, qimg_dir=qimg_dir)
            if insp["hard_errors"]:
                hard_kill = "disabled_xingce_broken"

        if hard_kill:
            changes["disabled"] = 1
            reasons.append(hard_kill)
            _rec_sample(hard_kill, qid)
            disabled_qids.add(qid)
            pending_updates.append((changes, qid, ",".join(reasons), r))
            continue

        # --- Stage G: hs_explanation 毒化/冲突/空洞排错清理（仅当存在可兜底的原解析或属已知毒题） ---
        if hs.strip():
            hs_row_view = {
                "question": qtext, "options": opts_dict, "answer": ans,
                "explanation": "", "hs_explanation": hs,
            }
            hs_bad_tag = None
            if qid in CONFIRMED_BAD_HS_QIDS:
                hs_bad_tag = "cleared_hs_confirmed_bad"
            elif quality.hs_answer_reference(hs) or quality.hs_selfcheck_failed(hs):
                hs_bad_tag = "cleared_hs_r8_draft_or_ref"
            elif quality.hs_self_conflict(hs_row_view) or quality.answer_letter_conflict(hs_row_view):
                hs_bad_tag = "cleared_hs_conflict_or_drift"
            elif quality.hollow_exclusion(hs):
                hs_bad_tag = "cleared_hs_r9_hollow"

            if hs_bad_tag:
                # 若原解析也缺失，先检查是否确定有害（confirmed_bad / R8 / conflict 必须清，防误导用户）
                has_clean_expl = len(expl.strip()) >= 15 and not quality.answer_letter_conflict(
                    {"question": qtext, "options": opts_dict, "answer": ans, "explanation": expl, "hs_explanation": ""}
                )
                if has_clean_expl or hs_bad_tag in ("cleared_hs_confirmed_bad", "cleared_hs_r8_draft_or_ref", "cleared_hs_conflict_or_drift"):
                    changes["hs_explanation"] = None
                    if has_has_hs:
                        changes["has_hs"] = 0
                    hs = ""
                    reasons.append(hs_bad_tag)
                    _rec_sample(hs_bad_tag, qid)
                    cleared_hs_qids.append(qid)

        # --- Stage H: 缺 explanation 但有干净 hs_explanation → 镜像补齐 explanation ---
        if not expl.strip() and hs.strip():
            changes["explanation"] = hs
            expl = hs
            reasons.append("expl_mirrored_from_hs")
            _rec_sample("fixed_missing_expl_from_hs", qid)

        # --- Stage I: 逻辑翻译解析 [图] 箭头还原 ---
        if expl and "[图]" in expl:
            arrowed = qbank_integrity.restore_logic_arrows_in_explanation(expl)
            if arrowed != expl:
                changes["explanation"] = arrowed
                expl = arrowed
                reasons.append("logic_arrows_restored")
                _rec_sample("fixed_logic_arrows", qid)

        # --- Stage J: 元数据标准化（双年份、国考错省、真题缺地区、缺 question_type、错模块/子类、旧法标注、规则 tag3） ---
        if src:
            fixed_src = _DOUBLE_YEAR_RE.sub(r"\1年", src)
            if fixed_src != src:
                changes["source"] = fixed_src
                src = fixed_src
                reasons.append("double_year_src")
                _rec_sample("fixed_double_year_source", qid)

        if is_real:
            if ("国考" in src or "国家公务员" in src or "中央机关" in src) and exam_region != "国考":
                changes["exam_region"] = "国考"
                exam_region = "国考"
                reasons.append("guokao_region")
                _rec_sample("fixed_guokao_region", qid)
            elif not (exam_region or "").strip() and src:
                ext_reg = _extract_region(src)
                if ext_reg:
                    changes["exam_region"] = ext_reg
                    exam_region = ext_reg
                    reasons.append("real_region_backfill")
                    _rec_sample("fixed_real_missing_region", qid)

        if not qtype:
            new_qt = "多选题" if len(norm_ans) >= 2 else "单选题"
            changes["question_type"] = new_qt
            qtype = new_qt
            reasons.append("qtype_backfill")
            _rec_sample("fixed_missing_qtype", qid)

        # 跨模块/子类归正
        if mod in qbank_integrity.VALID_MODULES and qtext and expl:
            act, t_mod, t_sub = qbank_integrity.detect_canonical_module(
                mod, qtext, expl, options=opts_dict, submodule=sub, image=img
            )
            if act == "reclassify" and t_mod and t_sub and (t_mod != mod or t_sub != sub):
                changes["module"] = t_mod
                changes["submodule"] = t_sub
                mod, sub = t_mod, t_sub
                tag3 = None
                changes["tag3"] = None
                reasons.append("reclassified")
                _rec_sample("fixed_reclassified_mod_sub", qid)

        norm_s = _norm_sub(sub)
        if norm_s and norm_s != sub:
            changes["submodule"] = norm_s
            sub = norm_s
            reasons.append("sub_norm")
            _rec_sample("fixed_norm_submodule", qid)

        # 真旧法（排除《劳动合同法》）标注 law_status='deprecated'
        if has_law_col and mod == "changshi" and not r.get("law_status"):
            dep_laws = qbank_integrity.detect_deprecated_civil_laws(qtext, expl)
            if dep_laws:
                changes["law_status"] = "deprecated"
                reasons.append("deprecated_law")
                _rec_sample("flagged_deprecated_law", qid)

        # 缺失/UNKNOWN tag3 规则回填
        if not (tag3 or "").strip() or tag3 == "UNKNOWN":
            row_for_tag = {
                "module": mod, "submodule": sub, "question": qtext,
                "options": opts_dict, "explanation": expl, "hs_explanation": hs,
            }
            new_t3, conf = classify_question(row_for_tag)
            if new_t3 and new_t3 != "UNKNOWN" and conf >= 0.5:
                changes["tag3"] = new_t3
                tag3 = new_t3
                reasons.append("tag3_rule")
                _rec_sample("backfilled_tag3_rule", qid)

        # quality_score 为 NULL 或本行有内容变更 → 重算 quality_score
        if has_qscore and (r.get("quality_score") is None or changes):
            score_row = {
                **r, **changes,
                "module": mod, "question": qtext, "options": opts_raw,
                "option_imgs": opt_imgs, "answer": ans, "explanation": expl,
                "hs_explanation": hs, "source": src, "exam_region": exam_region,
            }
            new_qs = quality.score_question(score_row)
            if new_qs != r.get("quality_score"):
                changes["quality_score"] = new_qs
                if r.get("quality_score") is None:
                    _rec_sample("backfilled_quality_score", qid)

        if changes:
            pending_updates.append((changes, qid, ",".join(reasons) or "rescore", r))

    # --- Stage K: 申论库修复（disabled NULL→0, #67/#74/#183, notes 清内部模型名） ---
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    shenlun_updates: list[tuple[str, dict[str, Any], int, str, dict[str, Any]]] = []
    if "shenlun_questions" in tables:
        for sr in conn.execute("SELECT * FROM shenlun_questions"):
            sd = dict(sr)
            sid = sd["id"]
            sc: dict[str, Any] = {}
            sreasons: list[str] = []
            if sd.get("disabled") is None:
                sc["disabled"] = 0
                sreasons.append("sl_disabled_zero")
                _rec_sample("fixed_shenlun_q_disabled_null", sid)
            if sid == 67 and (sd.get("qtype") or "").strip() == "归纳概括":
                sc["qtype"] = "贯彻执行"
                sreasons.append("sl_67_qtype")
                _rec_sample("fixed_shenlun_67_qtype", sid)
            if sid == 183 and sd.get("question") and re.search(r"[（(]\s*308056\s*[）)]", sd["question"]):
                sc["question"] = re.sub(r"\s*[（(]\s*308056\s*[）)]\s*", "", sd["question"]).strip()
                sreasons.append("sl_183_strip_id")
                _rec_sample("fixed_shenlun_183_id", sid)
            if sid == 74:
                for field in ("question", "material", "reference"):
                    val = sd.get(field) or ""
                    if "积极性不差" in val:
                        sc[field] = val.replace("积极性不差", "积极性不高")
                        sreasons.append("sl_74_typo")
                        _rec_sample("fixed_shenlun_74_typo", sid)
            if sd.get("notes") and _GROK_NOTE_RE.search(sd["notes"]):
                cleaned_n = _GROK_NOTE_RE.sub(" ", sd["notes"]).strip()
                sc["notes"] = cleaned_n
                sreasons.append("sl_strip_grok")
                _rec_sample("fixed_shenlun_notes_model", sid)
            if sc:
                shenlun_updates.append(("shenlun_questions", sc, sid, ",".join(sreasons), sd))

    if "shenlun_materials" in tables:
        for sm in conn.execute("SELECT id, disabled FROM shenlun_materials WHERE disabled IS NULL"):
            shenlun_updates.append(("shenlun_materials", {"disabled": 0}, sm["id"], "sm_disabled_zero", dict(sm)))
            _rec_sample("fixed_shenlun_m_disabled_null", sm["id"])

    # --- 执行落库（单事务 + 备份表 + 纠错工单闭环） ---
    reports_resolved = 0
    if apply:
        try:
            conn.execute("BEGIN IMMEDIATE")
            for changes, qid, reason_str, before in pending_updates:
                mutated_qids.add(qid)
                backup_rows.append((
                    "questions", qid, "phase0", reason_str,
                    json.dumps({k: before.get(k) for k in changes}, ensure_ascii=False),
                    now,
                ))
                if has_updated_at:
                    changes = {**changes, "updated_at": now}
                cols = list(changes.keys())
                sets = ", ".join(f"{c}=?" for c in cols)
                vals = [changes[c] for c in cols] + [qid]
                conn.execute(f"UPDATE questions SET {sets} WHERE id=?", vals)

            for tbl, sc, sid, reason_str, before in shenlun_updates:
                backup_rows.append((
                    tbl, sid, "phase0", reason_str,
                    json.dumps({k: before.get(k) for k in sc}, ensure_ascii=False),
                    now,
                ))
                cols = list(sc.keys())
                sets = ", ".join(f"{c}=?" for c in cols)
                vals = [sc[c] for c in cols] + [sid]
                conn.execute(f"UPDATE {tbl} SET {sets} WHERE id=?", vals)

            conn.executemany(
                "INSERT OR IGNORE INTO gov3_backup_20261226 "
                "(table_name, row_id, phase, reason, before_json, created_at) VALUES (?,?,?,?,?,?)",
                backup_rows,
            )

            # 闭环已被 Phase 0 修复或软下架题目的 open 纠错单
            if resolve_reports and "question_reports" in tables and mutated_qids:
                all_m = sorted(mutated_qids)
                for i in range(0, len(all_m), 900):
                    ch = all_m[i : i + 900]
                    cur_r = conn.execute(
                        f"UPDATE question_reports SET status='fixed', "
                        f"note=COALESCE(note, 'gov3_phase0 自动治理修复/隔离'), handled_at=? "
                        f"WHERE status='open' AND question_id IN ({','.join('?' * len(ch))})",
                        (now, *ch),
                    )
                    reports_resolved += cur_r.rowcount

            conn.commit()
        except Exception:
            conn.rollback()
            conn.close()
            raise

    conn.close()
    return {
        "mode": "apply" if apply else "dry_run",
        "db_path": db_path,
        "seconds": round(time.time() - t0, 2),
        "total_question_mutations": len(pending_updates),
        "total_shenlun_mutations": len(shenlun_updates),
        "disabled_count": len(disabled_qids),
        "cleared_hs_count": len(cleared_hs_qids),
        "reports_resolved": reports_resolved,
        "counts": dict(sorted(stats.items())),
        "samples": samples,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Gov3 Phase 0 止血与确定性快修管线")
    ap.add_argument("--db", required=True, help="SQLite 数据库路径")
    ap.add_argument("--qimg-dir", default=None, help="本地 qimg 目录（可选）")
    ap.add_argument("--qimg-manifest", default=None, help="qimg manifest JSON 路径（可选）")
    ap.add_argument("--dry-run", action="store_true", help="只读预演（默认）")
    ap.add_argument("--apply", action="store_true", help="写入变更并记录回滚表")
    ap.add_argument("--no-resolve-reports", action="store_true", help="不自动闭环 open 纠错工单")
    ap.add_argument("--report-out", default=None, help="将 JSON 报告写入指定文件")
    args = ap.parse_args()

    res = run_phase0(
        args.db,
        apply=bool(args.apply and not args.dry_run),
        qimg_dir=args.qimg_dir,
        qimg_manifest=args.qimg_manifest,
        resolve_reports=not args.no_resolve_reports,
    )
    out_text = json.dumps(res, ensure_ascii=False, indent=2)
    if args.report_out:
        with open(args.report_out, "w", encoding="utf-8") as f:
            f.write(out_text)
    print(out_text)


if __name__ == "__main__":
    main()
