#!/usr/bin/env python3
"""真题卷库元数据修复与存量缺题回挂排查脚本（幂等）。

功能：
1. 修复国考卷 region 为空/NULL 的分裂问题（统一设为 '国考'）；
2. 盘点所有不完整真题卷（n < 100 或缺任一行测五模块）与 >160 题混装合卷；
3. 检查 questions 表中是否存在同 source（is_real=1 AND disabled=0）但尚未挂入卷内 question_ids
   的存量真题（尤其是资料分析/图推题），--apply --reattach 可按标准模块序幂等补挂。

用法：
    python backend/scripts/fix_zhenti_metadata.py --plan
    python backend/scripts/fix_zhenti_metadata.py --apply
    python backend/scripts/fix_zhenti_metadata.py --apply --reattach
"""
import argparse
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import db
from app.services import qbank_integrity

# 五元组防跨卷挂题门禁：防止 A 卷/邻省题混入 C 卷/他省卷
_VARIANT_PATTERNS = (
    ("A卷", re.compile(r"(?:[（(]|\b|[^A-Za-z])A[类卷](?:[）)]|\b|$)")),
    ("B卷", re.compile(r"(?:[（(]|\b|[^A-Za-z])B[类卷](?:[）)]|\b|$)")),
    ("C卷", re.compile(r"(?:[（(]|\b|[^A-Za-z])C[类卷](?:[）)]|\b|$)")),
    ("副省级", re.compile(r"副省级|省级以上")),
    ("地市级", re.compile(r"地市级|市地级")),
    ("行政执法", re.compile(r"行政执法")),
    ("县级", re.compile(r"县级|县乡")),
    ("乡镇", re.compile(r"乡镇")),
    ("公安", re.compile(r"公安")),
    ("选调", re.compile(r"选调")),
)

_MODULE_CAPS = {
    "changshi": 35,
    "yanyu": 45,
    "shuliang": 25,
    "panduan": 45,
    "ziliao": 25,
}
_PAPER_MAX_TOTAL = 145
_TITLE_NOISE_RE = re.compile(
    r"[\s《》〈〉（）()\[\]【】·\-—_,.，。、:：]|行测|行政职业能力测验|真题|试卷|试题|考试|公务员|省考|国考|联考|回忆版|网友回忆版|通用卷|省|市|区"
)


def _norm_region(reg: str | None) -> str:
    s = (reg or "").strip()
    if s in ("国家", "中央", "国考", "国家公务员"):
        return "国考"
    return re.sub(r"(?:省|市|自治区|壮族自治区|回族自治区|维吾尔自治区)$", "", s)


def _extract_variants(text: str | None) -> set[str]:
    t = text or ""
    return {label for label, pat in _VARIANT_PATTERNS if pat.search(t)}


def _norm_title_stem(text: str | None) -> str:
    return _TITLE_NOISE_RE.sub("", (text or "").strip())


_YEAR_IN_TEXT_RE = re.compile(r"((?:19|20)\d{2})")
_REGION_IN_TEXT_RE = re.compile(
    r"国考|国家|中央|联考|黑龙江|内蒙古|新疆兵团|新疆|西藏|宁夏|广西|青海|甘肃|陕西|云南|贵州|四川|重庆|海南|广东|湖南|湖北|河南|山东|江西|福建|安徽|浙江|江苏|上海|吉林|辽宁|山西|河北|天津|北京|深圳|广州"
)


def _infer_year(val, fallback_text: str | None) -> int | None:
    if val:
        try:
            return int(val)
        except (TypeError, ValueError):
            pass
    m = _YEAR_IN_TEXT_RE.search(fallback_text or "")
    return int(m.group(1)) if m else None


def _infer_region(val: str | None, fallback_text: str | None) -> str:
    r = _norm_region(val)
    if r:
        return r
    m = _REGION_IN_TEXT_RE.search(fallback_text or "")
    return _norm_region(m.group(0)) if m else ""


def can_reattach_question(paper: dict, candidate: dict, mod_cnt: Counter, cur_total: int) -> tuple[bool, str]:
    """五元组防跨卷回挂闸门：(year, region, variant, title_norm, module_cap)。"""
    p_year = _infer_year(paper.get("year"), paper.get("title"))
    c_year = _infer_year(candidate.get("exam_year"), candidate.get("source"))
    if not p_year or not c_year or p_year != c_year:
        return False, "year_mismatch"

    p_reg = _infer_region(paper.get("region"), paper.get("title"))
    c_reg = _infer_region(candidate.get("exam_region"), candidate.get("source"))
    if not p_reg or not c_reg or p_reg != c_reg:
        return False, "region_mismatch"

    p_vars = _extract_variants(paper.get("title"))
    c_vars = _extract_variants(candidate.get("source"))
    if p_vars and c_vars and p_vars != c_vars:
        return False, "variant_mismatch"
    if (p_vars and not c_vars) or (c_vars and not p_vars):
        # 任一方带 A/B/C 或 副省级/地市级/执法/选调 区分标志而另一方没有 → 保守拒挂防串卷
        return False, "variant_asymmetric"

    p_stem = _norm_title_stem(paper.get("title"))
    c_stem = _norm_title_stem(candidate.get("source"))
    if p_stem and c_stem and p_stem != c_stem and p_stem not in c_stem and c_stem not in p_stem:
        return False, "title_stem_mismatch"

    mod = (candidate.get("module") or "").strip()
    if cur_total + 1 > _PAPER_MAX_TOTAL:
        return False, "paper_total_cap"
    if mod in _MODULE_CAPS and mod_cnt.get(mod, 0) + 1 > _MODULE_CAPS[mod]:
        return False, f"module_cap:{mod}"

    return True, "ok"


def audit_and_fix(apply: bool = False, reattach: bool = False) -> dict:
    db.init_db()
    conn = db.get_conn()
    has_table = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='exam_papers'"
    ).fetchone()
    if not has_table:
        if not apply:
            conn.close()
            return {
                "total_zhenti": 0, "untagged_guokao": 0, "incomplete_count": 0,
                "merged_count": 0, "reattach_candidates": 0,
                "reattached_papers": 0, "reattached_questions": 0,
                "sample_reattach": [], "merged_papers": [],
            }
        db._ensure_exam_tables(conn)

    # 1. 国考 region 分裂排查/回填（--plan 严格只读，不在统计前触发自动回填）
    untagged_guokao = conn.execute(
        "SELECT id, title, year FROM exam_papers "
        "WHERE (region IS NULL OR region='') AND (title LIKE '%国考%' OR title LIKE '%国家%')"
    ).fetchall()
    if apply and untagged_guokao:
        conn.execute(
            "UPDATE exam_papers SET region='国考' "
            "WHERE (region IS NULL OR region='') AND (title LIKE '%国考%' OR title LIKE '%国家%')"
        )
        conn.commit()
        db._papers_cache.clear()

    # 2. 盘点全部 zhenti 卷的完整度、缺失模块与可回挂存量题
    papers = conn.execute(
        "SELECT id, title, year, region, question_ids FROM exam_papers WHERE kind='zhenti' ORDER BY year DESC, id DESC"
    ).fetchall()
    mod_rank = {m: i for i, m in enumerate(db.MODULE_ORDER)}

    incomplete = []
    merged = []
    reattach_plan = []
    reattached_papers = 0
    reattached_qs = 0

    for p in papers:
        qids = json.loads(p["question_ids"] or "[]")
        if not qids:
            incomplete.append({"id": p["id"], "title": p["title"], "n": 0, "missing": list(db.MODULE_ORDER)})
            continue
        qrows = conn.execute(
            f"SELECT id, module, source, exam_year, exam_region, question, options, image, option_imgs, submodule "
            f"FROM questions WHERE disabled=0 AND id IN ({','.join('?' * len(qids))})",
            qids,
        ).fetchall()
        active_set = {r["id"] for r in qrows}
        active_qids = [i for i in qids if i in active_set]
        seen_dkeys = {
            dk
            for r in qrows
            if (
                dk := qbank_integrity.normalized_dedupe_key(
                    r["question"],
                    r["options"],
                    image=r["image"],
                    option_imgs=r["option_imgs"],
                    submodule=r["submodule"],
                )
            )
        }
        mod_cnt = Counter(r["module"] for r in qrows if r["module"] in mod_rank)
        missing = [m for m in db.MODULE_ORDER if mod_cnt.get(m, 0) == 0]
        n = len(active_qids)
        if n > 160:
            merged.append({"id": p["id"], "title": p["title"], "n": n, "mods": dict(mod_cnt)})
        if n < 100 or missing:
            incomplete.append({"id": p["id"], "title": p["title"], "n": n, "missing": missing, "mods": dict(mod_cnt)})
            # 同主导 source 下查找未挂载的活跃真题（必须通过五元组防跨卷闸门 + 卷内指纹去重）
            src_cnt = Counter(r["source"] for r in qrows if r["source"])
            if src_cnt:
                dom_src, dom_n = src_cnt.most_common(1)[0]
                if dom_n >= 20:
                    extras = conn.execute(
                        "SELECT id, module, source, exam_year, exam_region, question, options, image, option_imgs, submodule "
                        "FROM questions WHERE is_real=1 AND disabled=0 AND source=? ORDER BY id",
                        (dom_src,),
                    ).fetchall()
                    p_dict = dict(p)
                    sim_mod_cnt = Counter(mod_cnt)
                    sim_total = n
                    extra_rows = []
                    for r in extras:
                        if r["id"] in active_set or r["module"] not in mod_rank:
                            continue
                        dk = qbank_integrity.normalized_dedupe_key(
                            r["question"],
                            r["options"],
                            image=r["image"],
                            option_imgs=r["option_imgs"],
                            submodule=r["submodule"],
                        )
                        if dk and dk in seen_dkeys:
                            continue
                        ok, _why = can_reattach_question(p_dict, dict(r), sim_mod_cnt, sim_total)
                        if not ok:
                            continue
                        extra_rows.append(r)
                        if dk:
                            seen_dkeys.add(dk)
                        sim_mod_cnt[r["module"]] += 1
                        sim_total += 1
                    if extra_rows:
                        reattach_plan.append({
                            "id": p["id"],
                            "title": p["title"],
                            "before": n,
                            "add": len(extra_rows),
                            "add_mods": dict(Counter(r["module"] for r in extra_rows)),
                        })
                        if apply and reattach:
                            by_id_mod = {r["id"]: r["module"] for r in qrows}
                            for r in extra_rows:
                                by_id_mod[r["id"]] = r["module"]
                            combined = active_qids + [r["id"] for r in extra_rows]
                            combined.sort(key=lambda qid: (mod_rank.get(by_id_mod.get(qid, ""), 99), qid))
                            conn.execute(
                                "UPDATE exam_papers SET question_ids=? WHERE id=?",
                                (json.dumps(combined), p["id"]),
                            )
                            reattached_papers += 1
                            reattached_qs += len(extra_rows)

    if apply and reattach and reattached_papers:
        conn.commit()
        db._papers_cache.clear()
    conn.close()

    return {
        "total_zhenti": len(papers),
        "untagged_guokao": len(untagged_guokao),
        "incomplete_count": len(incomplete),
        "merged_count": len(merged),
        "reattach_candidates": len(reattach_plan),
        "reattached_papers": reattached_papers,
        "reattached_questions": reattached_qs,
        "sample_reattach": reattach_plan[:15],
        "merged_papers": merged[:10],
    }


def main():
    ap = argparse.ArgumentParser(description="真题卷库元数据修复与存量补挂排查")
    ap.add_argument("--plan", action="store_true", help="只读排查并输出报告")
    ap.add_argument("--apply", action="store_true", help="写入修复（默认修复国考 region）")
    ap.add_argument("--reattach", action="store_true", help="配合 --apply 回挂同 source 存量漏挂真题")
    args = ap.parse_args()
    res = audit_and_fix(apply=args.apply, reattach=args.reattach)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
