#!/usr/bin/env python3
"""Gov4 深度去重与模板变式治理管线（Stage 0 错拼剥离/隔离 + P0 真重复软折叠 + P1 original 换壳模板分层 + 索引重建）。

安全与内存保证：
1. 零硬删（绝不 DELETE questions / exam_papers）；所有真重复折叠为 disabled=1 + canonical_id；
   所有换壳模板克隆移入 pool_tier='variant' + variant_group_id（专供「举一反三」，不进主刷题流与主池计数）。
2. Stage 0 精准识别 szt 跨科粘连（前段为无关言语阅读篇章 + `\n问题：` + 后段真题干）：
   - 剥离后仍含硬伤（如缺公式/缺数值）→ 软下架 disabled=1；
   - 剥离后干净 → 还原题干并进入 Stage 1 参与去重（若与库内已有干净题重复则自动折叠，绝不撞 UNIQUE 约束）。
3. 选项调序 & OCR 微差无关答案裁定：对比「标准答案对应选项正文」（兼容 1–2 字 OCR 错别字），
   调序或微差真重复可安全折叠，真答案冲突入 dup_clusters(status='conflict') 绝不盲折。
4. 全程流式扫描 + 8B/16B 哈希索引，仅对候选簇按 900 批量回表，峰值内存 < 200 MB（安全适配 3.7 GiB VPS）。
5. 全量修改前快照幂等写入 gov4_backup_20270102，支持 --dry-run（只读 URI）完整审计与二次重跑幂等。

用法：
    python backend/scripts/gov4_deep_dedup_and_tier.py --db /path/to/data.db --qimg-dir /path/to/qimg --dry-run --report-out /tmp/gov4_report.json
    python backend/scripts/gov4_deep_dedup_and_tier.py --db /path/to/data.db --qimg-dir /path/to/qimg --apply --report-out /tmp/gov4_apply.json
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from difflib import SequenceMatcher
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from typing import Any

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services import qbank_integrity
from app.services import quality
from app.services import similarity

_NON_WORD_RE = re.compile(r"[^\u4e00-\u9fffA-Za-z0-9]+")
_NUM_RE = re.compile(r"\d+(?:\.\d+)?[%％]?")
_NUM_EXTRACT_RE = re.compile(r"\d+(?:\.\d+)?")
_OPT_LEAD_RE = re.compile(r"^[A-Ha-h]\s*[.、．\)）:：]\s*")
_TRIVIAL_OPT_RE = re.compile(r"^(?:见?图?[a-d]|[a-d]|[①②③④⑤⑥]+)$")
_WENTI_SPLIT_RE = re.compile(r"\n\s*问题\s*[：:]\s*")
_WEEKDAY_RE = re.compile(r"星期[一二三四五六日天]")
_MEASURE_RE = re.compile(r"(?<=#)[杯份碗瓶袋盒箱件台套支个根串张条只辆项把架枚车批晚天次岁年人户亩吨克米]")

_LEAD_NOISE_RE = re.compile(
    r"^(?:"
    r"材料\s*(?:根据|阅读)以下(?:材料|资料)[，,]\s*回答(?:下列)?\s*(?:\d+\s*[-~～—－到至]\s*\d+|\d+)\s*题[。．.\s]*"
    r"|(?:根据|阅读)以下(?:材料|资料)[，,]\s*回答(?:下列)?\s*(?:\d+\s*[-~～—－到至]\s*\d+|\d+)\s*题[。．.\s]*"
    r"|回答\s*\d+\s*[-~～—－到至]\s*\d+\s*题[。．.\s]*"
    r"|[（(]\s*(?:19|20)\d{2}[^）)]{0,35}[）)]\s*"
    r"|[（(]\s*(?:单选|单选题|多选|多选题|不定项|真题|例\d*|第?\d+题)\s*[）)]\s*"
    r"|【\s*(?:(?:19|20)\d{2}[^】]{0,28}|资料|材料\s*\d*|单选|单选题|多选|多选题|真题)\s*】\s*"
    r"|\(材料\s*\d+\)\s*|（材料\s*\d+）\s*|材料\s*[①②③④⑤⑥⑦⑧⑨⑩1-9]?\s*"
    r"|\d{1,4}\s*[.、．\)）]\s*"
    r")+"
)
_IMG_NOTE_RE = re.compile(r"\[图\d*\]|\[图片\d*\]|[（(]图\d*[）)]|[（(]题干与选项见图[）)]")

# 剥离公考固定提问套话尾句，只保留核心情境骨架供 original 模板聚类
_PROMPT_BOILERPLATE_RE = re.compile(
    r"(?:"
    r"(?:以下|下列)(?:哪项|各项|说法|表述|选项)?(?:如果为真)?[，,]?(?:最能|不能|无法)?(?:加强|支持|削弱|质疑|反驳|解释|说明|体现|推出|作为|成为|符合|不符合|构成)[^。\n]{0,26}[：:？?]?$"
    r"|根据(?:上述|以上)?(?:定义|材料|资料|这段文字|文段|统计|通报)[，,]?(?:下列|以下)[^。\n]{0,30}[：:？?]?$"
    r"|(?:依次)?填入[画划]横线部分最恰当的一项是[：:？?]?$"
    r"|这段文字(?:主要|意在|旨在|重在|主要想)?(?:说明|强调|介绍|表达|概括|告诉我们|谈论|讨论)(?:的是)?[：:？?]?$"
    r"|上述(?:事实|论证|推理|材料)(?:最能)?(?:支持|加强|削弱|反驳|推出)[^。\n]{0,24}[：:？?]?$"
    r"|由此(?:可以|能够|不能|无法)?推出[：:？?]?$"
    r")+"
)

# 纯通用提问骨架禁入尾锚（防误聚完全不同的逻辑/言语题）
_GENERIC_TAIL_RE = re.compile(
    r"^(?:以下哪项|下列哪项|根据上述|这段文字|下列说法|关于我国|关于下列|下列说法正确|下列说法错误)"
)


def _h8(s: str) -> bytes:
    return hashlib.blake2b(s.encode("utf-8"), digest_size=8).digest()


def _h16(s: str) -> bytes:
    return hashlib.blake2b(s.encode("utf-8"), digest_size=16).digest()


def _norm_ans_letters(raw: Any) -> str:
    return "".join(sorted({ch for ch in str(raw or "").strip().upper() if "A" <= ch <= "H"}))


def _strip_lead(q: str) -> str:
    s = _IMG_NOTE_RE.sub("", (q or "").strip())
    return _LEAD_NOISE_RE.sub("", s).strip()


def _norm_stem(q: str) -> str:
    return _NON_WORD_RE.sub("", _strip_lead(q)).lower()


def _norm_opts_tuple(opts_raw: Any) -> tuple[str, ...]:
    d = qbank_integrity._parse_options_dict(opts_raw)
    vals = []
    for v in d.values():
        sv = _OPT_LEAD_RE.sub("", str(v or "").strip())
        nv = _NON_WORD_RE.sub("", sv).lower()
        if nv:
            vals.append(nv)
    return tuple(sorted(vals))


def _grams3(s: str) -> set[str]:
    if len(s) < 3:
        return {s} if s else set()
    return {s[i : i + 3] for i in range(len(s) - 2)}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / (len(a) + len(b) - inter)


class _DSU:
    def __init__(self) -> None:
        self.p: dict[int, int] = {}

    def find(self, x: int) -> int:
        p = self.p
        while p.setdefault(x, x) != x:
            p[x] = p[p[x]]
            x = p[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.p[rb] = ra
            else:
                self.p[ra] = rb


def _ensure_schema(conn: sqlite3.Connection) -> None:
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
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_q_variant_counts ON questions(module, submodule, tag3) "
        "WHERE disabled=0 AND pool_tier='variant'"
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS question_dedupe_index (
            qid INTEGER PRIMARY KEY,
            dk TEXT NOT NULL,
            updated_at REAL
        )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_qdi_dk ON question_dedupe_index(dk)")
    similarity.ensure_tables(conn)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS gov4_backup_20270102 (
            table_name TEXT NOT NULL,
            row_id INTEGER NOT NULL,
            phase TEXT NOT NULL,
            reason TEXT NOT NULL,
            before_json TEXT NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (table_name, row_id, phase)
        )"""
    )


def _master_score(m: dict[str, Any], paper_qids: set[int]) -> tuple:
    """重复簇母题打分（高者胜出；同分保小 ID 护既有 SEO URL）。"""
    score = 0
    if m["dis"] == 0:
        score += 1000
    if m["is_real"]:
        score += 200
    if m["has_hs"]:
        score += 150
    if m["id"] in paper_qids:
        score += 100
    if m["expl_len"] >= 40 and not m["expl_tu"]:
        score += 60
    if m["has_tag3"]:
        score += 30
    if m["year"] and m["region"]:
        score += 20
    score += int((m["qs"] or 0) // 2)
    return (score, -m["id"])


def _compute_image_hashes(
    conn: sqlite3.Connection, qimg_dir: str | None
) -> tuple[dict[str, str], dict[str, int]]:
    """返回 (basename -> md5, basename -> size_bytes)，仅读取活跃题引用的本地图片。"""
    if not qimg_dir or not os.path.isdir(qimg_dir):
        return {}, {}
    md5_map: dict[str, str] = {}
    size_map: dict[str, int] = {}
    for r in conn.execute(
        "SELECT DISTINCT image FROM questions WHERE disabled IN (0, 2) AND image IS NOT NULL AND image!=''"
    ):
        bn = os.path.basename(str(r[0]).strip())
        if not bn or bn in md5_map:
            continue
        fp = os.path.join(qimg_dir, bn)
        if os.path.isfile(fp):
            try:
                data = open(fp, "rb").read()
                md5_map[bn] = hashlib.md5(data).hexdigest()
                size_map[bn] = len(data)
            except OSError:
                pass
    return md5_map, size_map


def _detect_and_plan_spliced_yanyu_prefix(
    conn: sqlite3.Connection,
) -> tuple[dict[int, str], dict[int, str]]:
    """Stage 0: 精准识别 szt/外部库中把无关言语阅读长文段粘连到 shuliang/panduan/changshi 题干前面的错拼行。

    返回 (spliced_strip_map: qid -> cleaned_question, spliced_quarantine_map: qid -> reason)：
    - 若题干前段命中在架言语题（>=80 字）且存在 `\\n问题：` 分隔，且后段与前段词面几乎无关（bigram 重叠 < 0.08）：
      - 剥离前段后经 qbank_integrity 检验无硬伤（无公式挖空/缺数值）→ 写入 spliced_strip_map 还原干净题干（后续 Stage 1 自动与库内既有同题去重折叠）；
      - 剥离前段后仍有硬伤（或无 `\\n问题：` 纯粹错拼了选项）→ 写入 spliced_quarantine_map 软下架 disabled=1。
    """
    yanyu_heads: set[bytes] = set()
    for r in conn.execute("SELECT question FROM questions WHERE disabled=0 AND module='yanyu'"):
        sn = _norm_stem(r[0] or "")
        if len(sn) >= 60:
            yanyu_heads.add(_h8(sn[:80]))

    strip_map: dict[int, str] = {}
    quarantine_map: dict[int, str] = {}

    for r in conn.execute(
        "SELECT id, module, submodule, question, options, answer, explanation, image, import_batch "
        "FROM questions WHERE disabled=0 AND module IN ('shuliang', 'panduan', 'changshi')"
    ):
        qid = r["id"]
        q = r["question"] or ""
        sn = _norm_stem(q)
        if len(sn) < 80 or _h8(sn[:80]) not in yanyu_heads:
            continue

        parts = _WENTI_SPLIT_RE.split(q, maxsplit=1)
        if len(parts) == 2:
            head_part, tail_part = parts[0].strip(), parts[1].strip()
            # 验证前段（言语文章）与后段（实际题目）确实毫不相干：bigram 重叠 < 0.08 且后段本身像完整独立题
            if len(head_part) >= 80 and len(tail_part) >= 12:
                h_bg = _grams3(_norm_stem(head_part))
                t_bg = _grams3(_norm_stem(tail_part))
                ov = (len(h_bg & t_bg) / min(len(h_bg), len(t_bg))) if (h_bg and t_bg) else 1.0
                if ov < 0.08:
                    # 剥离后做结构完整性检查：有公式挖空/缺数值/残缺则软下架，否则还原题干！
                    test_q = {
                        "module": r["module"],
                        "submodule": r["submodule"],
                        "question": tail_part,
                        "options": r["options"],
                        "answer": r["answer"],
                        "explanation": r["explanation"],
                        "image": r["image"],
                    }
                    insp = qbank_integrity.inspect_question(test_q)
                    if insp["hard_errors"] or qbank_integrity.is_stem_formula_hole(r["module"], tail_part):
                        quarantine_map[qid] = f"yanyu_prefix_splice_and_broken:{','.join(insp['hard_errors'] or ['formula_hole'])}"
                    else:
                        strip_map[qid] = tail_part
            continue

        # 无 `\n问题：` 分隔，但 shuliang 题干前 80 字直接是言语阅读文章且选项全数字 → 彻底错拼，软下架
        if r["module"] == "shuliang":
            opts = qbank_integrity._parse_options_dict(r["options"])
            vals = [str(v).strip() for v in opts.values() if str(v).strip()]
            if len(vals) >= 3 and all(re.match(r"^\s*[+-]?\d+(?:\.\d+)?\s*[%％万亿千元人个天米秒小时分钟]*\s*$", v) for v in vals):
                quarantine_map[qid] = "shuliang_yanyu_stem_no_tail_splice"

    return strip_map, quarantine_map


def _answers_consistent(ans_texts: dict[int, str], raw_letters: dict[int, str]) -> bool:
    """判断簇内所有活跃题答案是否一致（支持选项调序 + 1–2 字 OCR 微差）。"""
    items = [(qid, ans_texts[qid], raw_letters[qid]) for qid in ans_texts if ans_texts[qid]]
    if len(items) <= 1:
        return True
    base_q, base_txt, base_let = items[0]
    for _qid, txt, let in items[1:]:
        if txt == base_txt:
            continue
        # 若均为单字母平凡选项（图推），必须字母相等
        if len(txt) <= 2 or len(base_txt) <= 2:
            if let != base_let or txt != base_txt:
                return False
            continue
        # 长选项正文：允许 1–2 字 OCR 错别字/标点差异（SequenceMatcher >= 0.85）
        if SequenceMatcher(None, base_txt, txt).ratio() < 0.85:
            return False
    return True


def _core_body_for_template(q: str) -> str:
    """剥离前导噪声与末尾固定提问套话，保留题干情境骨架（数字→#，星期→星期W，常见量词→U）。"""
    s = _strip_lead(q)
    for _ in range(2):
        s2 = _PROMPT_BOILERPLATE_RE.sub("", s).strip()
        if s2 == s:
            break
        s = s2
    masked = _WEEKDAY_RE.sub("星期W", s)
    masked = _NUM_RE.sub("#", masked)
    masked = _MEASURE_RE.sub("U", masked)
    return _NON_WORD_RE.sub("", masked).lower()


def _same_number_multiset(q_a: str, q_b: str) -> bool:
    """数量/资料防误并闸：剥离年份/题号前缀后的数值多重集必须一致。"""
    na = Counter(_NUM_EXTRACT_RE.findall(_strip_lead(q_a)))
    nb = Counter(_NUM_EXTRACT_RE.findall(_strip_lead(q_b)))
    return na == nb


def run_gov4(
    db_path: str,
    *,
    qimg_dir: str | None = None,
    apply: bool = False,
    rebuild_simhash: bool = False,
    run_stage0_splice: bool = True,
    run_stage1_dedup: bool = True,
    run_stage2_original_tier: bool = True,
) -> dict[str, Any]:
    t0 = time.time()
    if apply:
        conn = sqlite3.connect(db_path, timeout=60)
    else:
        ro_uri = Path(db_path).resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(ro_uri, uri=True, timeout=60)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=60000")

    if apply:
        _ensure_schema(conn)

    qcols = {r["name"] for r in conn.execute("PRAGMA table_info(questions)")}
    has_canon = "canonical_id" in qcols
    has_aliases = "source_aliases" in qcols
    has_vg = "variant_group_id" in qcols
    has_pt = "pool_tier" in qcols
    has_opt_imgs = "option_imgs" in qcols
    has_qscore = "quality_score" in qcols
    has_updated_at = "updated_at" in qcols
    has_has_hs = "has_hs" in qcols
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    has_ep = "exam_papers" in tables
    has_simhash = "question_simhash" in tables
    has_dup_clusters = "dup_clusters" in tables

    stats: Counter[str] = Counter()
    now = time.time()

    before_active = dict(
        conn.execute("SELECT module, COUNT(*) FROM questions WHERE disabled=0 GROUP BY module").fetchall()
    )
    before_main = dict(
        conn.execute(
            "SELECT module, COUNT(*) FROM questions WHERE disabled=0 "
            + ("AND COALESCE(pool_tier,'main')!='variant' " if has_pt else "")
            + "GROUP BY module"
        ).fetchall()
    )

    paper_qids: set[int] = set()
    if has_ep:
        for pr in conn.execute("SELECT question_ids FROM exam_papers WHERE kind IN ('zhenti','mokao','mock')"):
            for i in json.loads(pr["question_ids"] or "[]"):
                paper_qids.add(int(i))

    # =========================================================================
    # Stage 0: 跨科言语篇章粘连剥离（还原干净题干）+ 不可恢复错拼题软下架
    # =========================================================================
    spliced_strip_map: dict[int, str] = {}
    spliced_quarantine_map: dict[int, str] = {}
    if run_stage0_splice:
        spliced_strip_map, spliced_quarantine_map = _detect_and_plan_spliced_yanyu_prefix(conn)
        stats["stage0_spliced_stripped_clean"] = len(spliced_strip_map)
        stats["stage0_spliced_quarantined"] = len(spliced_quarantine_map)

    # =========================================================================
    # Stage 1 (P0): 高精度真重复软折叠（升级精确指纹 + 多锚点准精确 + 同图MD5 + 历史残留簇）
    # =========================================================================
    img_md5_map, img_size_map = _compute_image_hashes(conn, qimg_dir)

    meta: dict[int, dict[str, Any]] = {}
    canonical_map: dict[int, int] = {}
    keeper_fusion: dict[int, dict[str, Any]] = {}
    conflict_clusters: list[list[int]] = []
    resolved_clusters: list[tuple[int, list[int]]] = []
    sample_p0_folds_real: list[dict[str, Any]] = []
    sample_p0_folds_orig: list[dict[str, Any]] = []
    sample_p0_conflicts: list[dict[str, Any]] = []

    if run_stage1_dedup:
        dk_groups: dict[bytes, list[int]] = defaultdict(list)
        idx_stem: dict[bytes, list[int]] = defaultdict(list)
        idx_opt: dict[bytes, list[int]] = defaultdict(list)
        idx_anchor: dict[bytes, list[int]] = defaultdict(list)
        tuxing_img_groups: dict[tuple[str, str], list[int]] = defaultdict(list)

        sel_cols = [
            "id", "disabled", "module", "submodule", "question", "options", "answer",
            "explanation", "hs_explanation", "source", "is_real", "exam_year", "exam_region",
            "image", "tag3", "import_batch",
        ]
        if has_opt_imgs:
            sel_cols.append("option_imgs")
        if has_qscore:
            sel_cols.append("quality_score")

        for r in conn.execute(f"SELECT {', '.join(sel_cols)} FROM questions WHERE disabled IN (0, 2)"):
            qid = r["id"]
            if qid in spliced_quarantine_map:
                continue
            # 若该题在 Stage 0 被剥离了无关言语篇章前缀，直接用剥离后的干净题干参与 Stage 1 去重！
            q = spliced_strip_map.get(qid, r["question"] or "")
            opts = r["options"] or "{}"
            expl = r["explanation"] or ""
            hs = r["hs_explanation"] or ""
            img = (r["image"] or "").strip()
            oimg = (r["option_imgs"] or "").strip() if has_opt_imgs else ""
            has_oimg = bool(oimg and oimg not in ("{}", "[]", "null"))
            has_img = bool(img or has_oimg)
            mod = (r["module"] or "").strip()
            sub = (r["submodule"] or "").strip()
            src = (r["source"] or "").strip()

            bn = os.path.basename(img) if img else ""
            im_hash = img_md5_map.get(bn) if bn else None
            im_size = img_size_map.get(bn, 0) if bn else 0

            meta[qid] = {
                "id": qid,
                "dis": r["disabled"] or 0,
                "mod": mod,
                "sub": sub,
                "ans": _norm_ans_letters(r["answer"]),
                "is_real": int(r["is_real"] or 0),
                "has_hs": 1 if hs.strip() else 0,
                "expl_len": len(expl.strip()),
                "expl_tu": "[图]" in expl,
                "has_tag3": bool((r["tag3"] or "").strip() and r["tag3"] != "UNKNOWN"),
                "year": r["exam_year"],
                "region": r["exam_region"],
                "qs": r["quality_score"] if has_qscore else 60,
                "src": src,
                "batch": r["import_batch"] or "",
                "has_img": has_img,
                "im_hash": im_hash,
                "im_size": im_size,
            }

            eff_img_hash = im_hash if (im_hash and im_size >= 2500) else None
            dk = qbank_integrity.normalized_dedupe_key(
                q, opts, image=img or None, option_imgs=oimg if has_oimg else None,
                submodule=sub, image_hash=eff_img_hash,
            )
            if dk:
                dk_groups[_h16(dk)].append(qid)

            sn = _norm_stem(q)
            ov = _norm_opts_tuple(opts)
            okey = "|".join(ov)
            triv_o = (not ov) or all(_TRIVIAL_OPT_RE.match(x) or len(x) <= 1 for x in ov)
            if (
                mod == "panduan"
                and eff_img_hash
                and not has_oimg
                and (sub == "图形推理" or triv_o)
                and len(sn) <= 75
                and "材料" not in q
                and not re.search(r"回答\s*\d+\s*[-~～]\s*\d+", q)
            ):
                tuxing_img_groups[(eff_img_hash, okey if not triv_o else "TRIV")].append(qid)

            if not has_img:
                if len(sn) >= 12:
                    idx_stem[_h8(sn)].append(qid)
                if len(okey) >= 14 and not triv_o:
                    idx_opt[_h8(f"{mod}##{okey}")].append(qid)
                if len(sn) >= 28:
                    L = len(sn)
                    a1 = sn[min(8, L - 20) : min(8, L - 20) + 20]
                    a2 = sn[L // 2 - 10 : L // 2 + 10]
                    a3 = sn[max(0, L - 24) : max(0, L - 24) + 20]
                    for tag, seg in (("1", a1), ("2", a2), ("3", a3)):
                        if len(seg) == 20:
                            idx_anchor[_h8(f"{mod}:{tag}:{seg}")].append(qid)

        dsu = _DSU()
        exact_merged_pairs = 0
        for grp in dk_groups.values():
            if len(grp) >= 2:
                head = grp[0]
                for x in grp[1:]:
                    dsu.union(head, x)
                    exact_merged_pairs += 1
        for grp in tuxing_img_groups.values():
            if len(grp) >= 2:
                head = grp[0]
                for x in grp[1:]:
                    dsu.union(head, x)
                    exact_merged_pairs += 1
        del dk_groups
        del tuxing_img_groups

        cand_pairs: set[tuple[int, int]] = set()

        def _collect_buckets(bmap: dict[bytes, list[int]], cap: int) -> None:
            for mems in bmap.values():
                if len(mems) < 2 or len(mems) > cap:
                    continue
                n = len(mems)
                for i in range(n):
                    a = mems[i]
                    for k in range(i + 1, n):
                        b = mems[k]
                        cand_pairs.add((a, b) if a < b else (b, a))

        _collect_buckets(idx_stem, 80)
        _collect_buckets(idx_opt, 60)
        _collect_buckets(idx_anchor, 40)
        del idx_stem, idx_opt, idx_anchor

        if has_simhash:
            sh_map: dict[int, int] = {}
            sh_buckets = [defaultdict(list) for _ in range(4)]
            for r in conn.execute("SELECT qid, simhash, b0, b1, b2, b3 FROM question_simhash"):
                qid = r[0]
                if qid not in meta or meta[qid]["has_img"]:
                    continue
                sh_map[qid] = r[1]
                sh_buckets[0][r[2]].append(qid)
                sh_buckets[1][r[3]].append(qid)
                sh_buckets[2][r[4]].append(qid)
                sh_buckets[3][r[5]].append(qid)
            mask64 = (1 << 64) - 1
            for bm in sh_buckets:
                for mems in bm.values():
                    if len(mems) < 2:
                        continue
                    if len(mems) > 300:
                        mems = mems[:300]
                    n = len(mems)
                    for i in range(n):
                        a = mems[i]
                        sa = sh_map[a]
                        for k in range(i + 1, n):
                            b = mems[k]
                            if ((sa ^ sh_map[b]) & mask64).bit_count() <= 8:
                                cand_pairs.add((a, b) if a < b else (b, a))
            del sh_map, sh_buckets

        if has_dup_clusters:
            stale_resolved: dict[int, list[int]] = defaultdict(list)
            for r in conn.execute(
                "SELECT d.cluster_id, d.qid FROM dup_clusters d JOIN questions q ON q.id=d.qid "
                "WHERE d.status='resolved' AND q.disabled=0"
            ):
                if r[1] in meta and not meta[r[1]]["has_img"]:
                    stale_resolved[r[0]].append(r[1])
            for mems in stale_resolved.values():
                if 2 <= len(mems) <= 20:
                    for i in range(len(mems)):
                        for k in range(i + 1, len(mems)):
                            a, b = mems[i], mems[k]
                            cand_pairs.add((a, b) if a < b else (b, a))

        verify_pairs = [(a, b) for a, b in cand_pairs if dsu.find(a) != dsu.find(b)]
        del cand_pairs
        stats["p0_verify_pairs"] = len(verify_pairs)

        need_qids = sorted({q for p in verify_pairs for q in p})
        qtext_cache: dict[int, tuple[str, str, tuple[str, ...]]] = {}
        for s_idx in range(0, len(need_qids), 900):
            ch = need_qids[s_idx : s_idx + 900]
            for r in conn.execute(
                f"SELECT id, question, options FROM questions WHERE id IN ({','.join('?' * len(ch))})",
                ch,
            ):
                q_raw = spliced_strip_map.get(r["id"], r["question"] or "")
                qtext_cache[r["id"]] = (q_raw, _norm_stem(q_raw), _norm_opts_tuple(r["options"]))

        g_cache: dict[int, set[str]] = {}

        def _get_g(qid: int) -> set[str]:
            g = g_cache.get(qid)
            if g is None:
                g = _grams3(qtext_cache[qid][1])
                g_cache[qid] = g
            return g

        near_merged_pairs = 0
        for a, b in verify_pairs:
            ma, mb = meta[a], meta[b]
            if ma["has_img"] or mb["has_img"]:
                continue
            qa_raw, sa, oa = qtext_cache[a]
            qb_raw, sb, ob = qtext_cache[b]
            if not sa or not sb:
                continue

            if ma["mod"] in ("shuliang", "ziliao") or mb["mod"] in ("shuliang", "ziliao"):
                if not _same_number_multiset(qa_raw, qb_raw):
                    continue

            oj_a, oj_b = "".join(oa), "".join(ob)
            opt_exact_inter = len(set(oa) & set(ob))
            opt_j = _jaccard(_grams3(oj_a), _grams3(oj_b))
            short_opts = len(oj_a) < 8 or len(oj_b) < 8
            if short_opts:
                if oa != ob:
                    continue
            else:
                if not ((opt_exact_inter >= 3 and opt_j >= 0.85) or opt_j >= 0.90):
                    continue

            ga, gb = _get_g(a), _get_g(b)
            js = _jaccard(ga, gb)
            min_len = min(len(sa), len(sb))
            cont = (len(ga & gb) / min(len(ga), len(gb))) if (ga and gb and min_len >= 20) else 0.0
            char_sim = 0.0
            if not short_opts and js < 0.85 and min_len >= 12 and (opt_exact_inter >= 3 or opt_j >= 0.90):
                sm = SequenceMatcher(None, sa, sb)
                if sm.real_quick_ratio() >= 0.88 and sm.quick_ratio() >= 0.88:
                    char_sim = sm.ratio()

            tail_j = 1.0
            if max(len(sa), len(sb)) > 80:
                tail_j = _jaccard(_grams3(sa[-45:]), _grams3(sb[-45:]))
                if tail_j < 0.78 and char_sim >= 0.88:
                    tail_j = max(tail_j, SequenceMatcher(None, sa[-45:], sb[-45:]).ratio())
                is_mat = (
                    ma["mod"] == "ziliao"
                    or mb["mod"] == "ziliao"
                    or "材料" in qa_raw[:15]
                    or "材料" in qb_raw[:15]
                    or "资料" in qa_raw[:15]
                    or "资料" in qb_raw[:15]
                )
                if tail_j < (0.78 if is_mat else 0.72):
                    continue

            both_orig = ma["src"] == "original" and mb["src"] == "original"
            if short_opts:
                ok = js >= 0.90 and (not both_orig or js >= 0.94)
            elif both_orig:
                ok = (js >= 0.90 or char_sim >= 0.94) and opt_j >= 0.90
            else:
                ok = js >= 0.85 or char_sim >= 0.88 or (cont >= 0.93 and tail_j >= 0.78)

            if ok:
                dsu.union(a, b)
                near_merged_pairs += 1

        del qtext_cache, g_cache, verify_pairs
        stats["p0_exact_pairs"] = exact_merged_pairs
        stats["p0_near_pairs"] = near_merged_pairs

        raw_clusters: dict[int, list[int]] = defaultdict(list)
        for qid in meta:
            raw_clusters[dsu.find(qid)].append(qid)
        dup_clusters_list = [sorted(mems) for mems in raw_clusters.values() if len(mems) >= 2]
        del raw_clusters

        cluster_qids = [q for mems in dup_clusters_list for q in mems]
        cluster_rows: dict[int, dict[str, Any]] = {}
        for s_idx in range(0, len(cluster_qids), 900):
            ch = cluster_qids[s_idx : s_idx + 900]
            for r in conn.execute(
                f"SELECT * FROM questions WHERE id IN ({','.join('?' * len(ch))})", ch
            ):
                d = dict(r)
                if r["id"] in spliced_strip_map:
                    d["question"] = spliced_strip_map[r["id"]]
                cluster_rows[r["id"]] = d

        for mems in dup_clusters_list:
            d0_mems = [q for q in mems if meta[q]["dis"] == 0]
            if len(d0_mems) <= 1 and len(mems) <= 1:
                continue

            ans_text_by_q: dict[int, str] = {}
            raw_let_by_q: dict[int, str] = {}
            for q in d0_mems:
                row = cluster_rows[q]
                raw_let_by_q[q] = meta[q]["ans"]
                atxt = qbank_integrity.normalize_answer_text(row.get("answer"), row.get("options"))
                if meta[q]["has_img"] and (meta[q]["sub"] == "图形推理" or len(atxt) <= 1):
                    atxt = meta[q]["ans"]
                ans_text_by_q[q] = atxt or meta[q]["ans"]

            if not _answers_consistent(ans_text_by_q, raw_let_by_q):
                # 仅当唯一一方解析无自相矛盾/无答案冲突时采信该方，否则留 conflict 不盲折
                clean_camps: list[tuple[str, list[int]]] = []
                for q in d0_mems:
                    row = cluster_rows[q]
                    if not quality.answer_letter_conflict(row) and not qbank_integrity.strict_answer_conflict(row):
                        atxt = ans_text_by_q[q]
                        placed = False
                        for c_txt, c_qids in clean_camps:
                            if atxt == c_txt or (len(atxt) >= 6 and len(c_txt) >= 6 and SequenceMatcher(None, atxt, c_txt).ratio() >= 0.85):
                                c_qids.append(q)
                                placed = True
                                break
                        if not placed:
                            clean_camps.append((atxt, [q]))
                if len(clean_camps) != 1:
                    conflict_clusters.append(mems)
                    stats["p0_conflict_clusters_held"] += 1
                    if len(sample_p0_conflicts) < 15:
                        sample_p0_conflicts.append({
                            "qids": mems[:4],
                            "module": meta[mems[0]]["mod"],
                            "answers": {q: meta[q]["ans"] for q in d0_mems[:4]},
                            "stems": {q: (cluster_rows[q].get("question") or "")[:90] for q in d0_mems[:2]},
                        })
                    continue
                valid_qset = set(clean_camps[0][1])
                scored = sorted(
                    mems,
                    key=lambda q: (1 if q in valid_qset else 0, _master_score(meta[q], paper_qids)),
                    reverse=True,
                )
            else:
                scored = sorted(mems, key=lambda q: _master_score(meta[q], paper_qids), reverse=True)

            keeper_id = scored[0]
            k_row = cluster_rows[keeper_id]
            k_ans = _norm_ans_letters(k_row.get("answer"))
            k_opts_dict = qbank_integrity._parse_options_dict(k_row.get("options"))
            k_opts_norm = {k: _OPT_LEAD_RE.sub("", v.strip()) for k, v in k_opts_dict.items()}
            fusion: dict[str, Any] = {}

            aliases: list[str] = []
            existing_aliases = k_row.get("source_aliases") if has_aliases else None
            if existing_aliases:
                try:
                    aliases.extend(json.loads(existing_aliases))
                except Exception:
                    pass
            for q in mems:
                s_val = (cluster_rows[q].get("source") or "").strip()
                if s_val and s_val != "original" and s_val not in aliases:
                    aliases.append(s_val)
            if has_aliases and aliases:
                new_al = json.dumps(aliases[:12], ensure_ascii=False)
                if new_al != existing_aliases:
                    fusion["source_aliases"] = new_al

            if not (k_row.get("hs_explanation") or "").strip():
                for dup_id in scored[1:]:
                    d_row = cluster_rows[dup_id]
                    d_hs = (d_row.get("hs_explanation") or "").strip()
                    if not d_hs or quality.hs_answer_reference(d_hs) or quality.hs_selfcheck_failed(d_hs):
                        continue
                    d_opts_dict = qbank_integrity._parse_options_dict(d_row.get("options"))
                    d_opts_norm = {k: _OPT_LEAD_RE.sub("", v.strip()) for k, v in d_opts_dict.items()}
                    if _norm_ans_letters(d_row.get("answer")) == k_ans and d_opts_norm == k_opts_norm:
                        test_row = {**k_row, "hs_explanation": d_hs}
                        if not quality.answer_letter_conflict(test_row) and not quality.hs_self_conflict(test_row):
                            fusion["hs_explanation"] = d_hs
                            if has_has_hs:
                                fusion["has_hs"] = 1
                            stats["p0_inherited_hs"] += 1
                            break

            for dup_id in scored[1:]:
                d_row = cluster_rows[dup_id]
                if not k_row.get("is_real") and d_row.get("is_real"):
                    fusion.setdefault("is_real", 1)
                if not k_row.get("exam_year") and d_row.get("exam_year"):
                    fusion.setdefault("exam_year", d_row["exam_year"])
                if not k_row.get("exam_region") and d_row.get("exam_region"):
                    fusion.setdefault("exam_region", d_row["exam_region"])
                if (not (k_row.get("tag3") or "").strip() or k_row.get("tag3") == "UNKNOWN") and (
                    (d_row.get("tag3") or "").strip() and d_row.get("tag3") != "UNKNOWN"
                ):
                    fusion.setdefault("tag3", d_row["tag3"])
                if (
                    "[图]" in (k_row.get("explanation") or "")
                    and d_row.get("explanation")
                    and "[图]" not in d_row["explanation"]
                    and len(d_row["explanation"]) >= 30
                ):
                    d_opts_dict = qbank_integrity._parse_options_dict(d_row.get("options"))
                    d_opts_norm = {k: _OPT_LEAD_RE.sub("", v.strip()) for k, v in d_opts_dict.items()}
                    if _norm_ans_letters(d_row.get("answer")) == k_ans and d_opts_norm == k_opts_norm:
                        fusion.setdefault("explanation", d_row["explanation"])
                        stats["p0_inherited_clean_expl"] += 1

            if fusion:
                keeper_fusion[keeper_id] = fusion

            for dup_id in scored[1:]:
                canonical_map[dup_id] = keeper_id
                # 被折叠的题不需要再单独做 Stage 0 题干改写（避免撞 UNIQUE 约束）
                spliced_strip_map.pop(dup_id, None)
                if meta[dup_id]["dis"] == 0:
                    stats["p0_folded_d0"] += 1
                    stats[f"p0_folded_mod_{meta[dup_id]['mod']}"] += 1
                    if meta[dup_id]["is_real"]:
                        stats["p0_folded_d0_real"] += 1
                else:
                    stats["p0_folded_d2"] += 1
                meta[dup_id]["dis"] = 1

            resolved_clusters.append((keeper_id, scored))
            stats["p0_clusters_resolved"] += 1
            sample_item = {
                "keeper": keeper_id,
                "folded": scored[1:4],
                "mod": meta[keeper_id]["mod"],
                "real": meta[keeper_id]["is_real"],
                "k_src": (k_row.get("source") or "")[:30],
                "d_src": (cluster_rows[scored[1]].get("source") or "")[:30],
                "k_stem": (k_row.get("question") or "")[:85],
                "d_stem": (cluster_rows[scored[1]].get("question") or "")[:85],
            }
            if meta[keeper_id]["is_real"] and len(sample_p0_folds_real) < 15:
                sample_p0_folds_real.append(sample_item)
            elif not meta[keeper_id]["is_real"] and len(sample_p0_folds_orig) < 10:
                sample_p0_folds_orig.append(sample_item)

        del cluster_rows

    # 防 UNIQUE(question) 冲突：若 Stage 0 待剥离还原的题干恰好与库里任意行（含历史 disabled=1）逐字碰撞，改为直接软折叠或跳过还原
    if spliced_strip_map:
        strip_targets = list(spliced_strip_map.items())
        seen_new_stems: dict[str, int] = {}
        for qid, new_q in strip_targets:
            if new_q in seen_new_stems:
                canonical_map[qid] = seen_new_stems[new_q]
                spliced_strip_map.pop(qid, None)
                stats["stage0_strip_folded_unique"] += 1
                continue
            hit = conn.execute("SELECT id, disabled FROM questions WHERE question=? AND id!=?", (new_q, qid)).fetchone()
            if hit:
                if hit["disabled"] == 0:
                    canonical_map[qid] = int(hit["id"])
                    stats["stage0_strip_folded_unique"] += 1
                else:
                    # 若碰撞的仅是历史已下架题，跳过改写保持原状避免 UNIQUE 错误
                    spliced_quarantine_map[qid] = "yanyu_prefix_splice_dup_of_disabled"
                    stats["stage0_spliced_quarantined"] += 1
                spliced_strip_map.pop(qid, None)
                continue
            seen_new_stems[new_q] = qid

    # 真题/模考卷重映射 canonical_id + 卷内去重 + 清理 Stage 0 不可恢复错拼题
    paper_updates: dict[int, dict[str, Any]] = {}
    paper_before: dict[int, dict[str, Any]] = {}
    if has_ep and (canonical_map or spliced_quarantine_map):
        for pr in conn.execute("SELECT id, question_ids FROM exam_papers WHERE kind IN ('zhenti','mokao','mock')"):
            pid = pr["id"]
            orig_ids = [int(i) for i in json.loads(pr["question_ids"] or "[]")]
            seen: set[int] = set()
            new_ids: list[int] = []
            for raw_id in orig_ids:
                if raw_id in spliced_quarantine_map:
                    stats["paper_spliced_removed"] += 1
                    continue
                tid = canonical_map.get(raw_id, raw_id)
                if tid != raw_id:
                    stats["paper_qids_remapped"] += 1
                if tid in seen:
                    stats["paper_inpaper_dups_removed"] += 1
                    continue
                seen.add(tid)
                new_ids.append(tid)
            new_json = json.dumps(new_ids)
            if new_json != (pr["question_ids"] or "[]"):
                paper_updates[pid] = {"question_ids": new_json}
                paper_before[pid] = {"question_ids": pr["question_ids"]}

    # =========================================================================
    # Stage 2 (P1): source='original' 换壳模板克隆识别 → warm_up (保留1-2道) / variant (移出主池)
    # =========================================================================
    orig_tier_updates: dict[int, dict[str, Any]] = {}
    orig_before: dict[int, dict[str, Any]] = {}
    sample_p1_families: list[dict[str, Any]] = []

    if run_stage2_original_tier and has_vg and has_pt:
        orig_meta: dict[int, dict[str, Any]] = {}
        orig_dsu = _DSU()

        t1_exact_masked: dict[bytes, list[int]] = defaultdict(list)
        t2_tail_skel: dict[tuple[str, str], list[int]] = defaultdict(list)
        t3_same_opts: dict[tuple[str, str], list[int]] = defaultdict(list)
        orig_cores: dict[int, str] = {}

        for r in conn.execute(
            "SELECT id, module, submodule, question, options, has_hs, quality_score, pool_tier, variant_group_id "
            "FROM questions WHERE disabled=0 AND source='original'"
        ):
            qid = r["id"]
            if qid in canonical_map or qid in spliced_quarantine_map:
                continue
            mod = (r["module"] or "").strip()
            sub = (r["submodule"] or "").strip()
            q = r["question"] or ""
            opts = r["options"] or "{}"

            orig_meta[qid] = {
                "id": qid,
                "mod": mod,
                "sub": sub,
                "has_hs": int(r["has_hs"] or 0),
                "qs": int(r["quality_score"] or 0),
                "pool_tier": r["pool_tier"] or "main",
                "vg": r["variant_group_id"],
                "sample": q[:85],
            }

            if r["variant_group_id"]:
                t1_exact_masked[_h16(f"existing_vg:{r['variant_group_id']}")].append(qid)

            fam = quality.synthetic_family_key({"source": "original", "question": q})
            if fam:
                t1_exact_masked[_h16(f"zl_synth:{fam}")].append(qid)

            core = _core_body_for_template(q)
            orig_cores[qid] = core
            full_masked = _NON_WORD_RE.sub("", _NUM_RE.sub("#", q)).lower()
            if len(full_masked) >= 12 and "#" in full_masked:
                t1_exact_masked[_h16(f"t1:{mod}:{sub}:{full_masked[:140]}")].append(qid)

            # T2: 核心尾骨架（含数量/资料/常识数值模板 16 字 + 判断逻辑骨架 22 字，不按 submodule 切碎同壳）
            if mod in ("shuliang", "ziliao", "changshi") and len(core) >= 18:
                tail16 = core[-16:]
                if "#" in tail16 and not _GENERIC_TAIL_RE.match(tail16):
                    if tail16.count("#") >= 2 or len(tail16) >= 16:
                        t2_tail_skel[(mod, tail16)].append(qid)
            elif mod == "panduan" and len(core) >= 22:
                tail22 = core[-22:]
                if not _GENERIC_TAIL_RE.match(tail22):
                    t2_tail_skel[(mod, tail22)].append(qid)

            # T3: 同排序选项集合（非平凡）
            ov = _norm_opts_tuple(opts)
            okey = "|".join(ov)
            triv_o = (not ov) or all(_TRIVIAL_OPT_RE.match(x) or len(x) <= 1 for x in ov)
            min_opt_len = 12 if mod in ("shuliang", "ziliao") else 8
            if not triv_o and len(ov) >= 3 and len(okey) >= min_opt_len:
                t3_same_opts[(mod, okey)].append(qid)

        for grp in t1_exact_masked.values():
            if len(grp) >= 3:
                h = grp[0]
                for x in grp[1:]:
                    orig_dsu.union(h, x)
        for grp in t2_tail_skel.values():
            if len(grp) >= 3:
                h = grp[0]
                for x in grp[1:]:
                    orig_dsu.union(h, x)
        del t1_exact_masked, t2_tail_skel

        # T3：贪心中心点聚合（O(N*K)，不按 submodule 切碎同壳；仅核心体 Jaccard 达标才合簇）
        for (mod, _okey), grp in t3_same_opts.items():
            if len(grp) < 2:
                continue
            thresh = 0.45 if mod in ("shuliang", "panduan", "ziliao") else 0.50
            centroids: list[tuple[int, set[str]]] = []
            for qid in grp:
                gq = _grams3(orig_cores[qid])
                if not gq:
                    continue
                matched = False
                for rep_id, g_rep in centroids:
                    if _jaccard(gq, g_rep) >= thresh:
                        orig_dsu.union(rep_id, qid)
                        matched = True
                        break
                if not matched and len(centroids) < 80:
                    centroids.append((qid, gq))
        del t3_same_opts, orig_cores

        orig_families: dict[int, list[int]] = defaultdict(list)
        for qid in orig_meta:
            orig_families[orig_dsu.find(qid)].append(qid)

        big_families = [sorted(mems) for mems in orig_families.values() if len(mems) >= 2]
        big_families.sort(key=lambda m: (-len(m), m[0]))

        for mems in big_families:
            existing_vgs = sorted({orig_meta[q]["vg"] for q in mems if orig_meta[q]["vg"]})
            if existing_vgs:
                vgid = existing_vgs[0]
            else:
                vg_seed = f"gov4:{orig_meta[mems[0]]['mod']}:{mems[0]}"
                vgid = "vg4_" + hashlib.blake2b(vg_seed.encode("utf-8"), digest_size=6).hexdigest()

            ranked = sorted(
                mems,
                key=lambda q: (-orig_meta[q]["has_hs"], -orig_meta[q]["qs"], q),
            )
            keep_n = 1 if len(ranked) == 2 else 2
            mod = orig_meta[ranked[0]]["mod"]
            for idx, qid in enumerate(ranked):
                target_tier = "warm_up" if idx < keep_n else "variant"
                cur_m = orig_meta[qid]
                upd: dict[str, Any] = {}
                if cur_m["vg"] != vgid:
                    upd["variant_group_id"] = vgid
                if cur_m["pool_tier"] != target_tier:
                    upd["pool_tier"] = target_tier
                if upd:
                    orig_tier_updates[qid] = upd
                    orig_before[qid] = {
                        "pool_tier": cur_m["pool_tier"],
                        "variant_group_id": cur_m["vg"],
                    }
                if target_tier == "variant" and cur_m["pool_tier"] != "variant":
                    stats["p1_newly_moved_to_variant"] += 1
                    stats[f"p1_variant_mod_{mod}"] += 1
                elif target_tier == "warm_up" and cur_m["pool_tier"] != "warm_up":
                    stats["p1_newly_marked_warm_up"] += 1

            stats["p1_families_total"] += 1
            if len(sample_p1_families) < 25:
                sample_p1_families.append({
                    "vgid": vgid,
                    "mod": mod,
                    "sub": orig_meta[ranked[0]]["sub"],
                    "size": len(ranked),
                    "keep_n": keep_n,
                    "samples": [orig_meta[q]["sample"] for q in ranked[:2]],
                })

    # 预估处理后净主池计数
    quarantined_by_mod: Counter[str] = Counter()
    for qid in spliced_quarantine_map:
        r = conn.execute("SELECT module FROM questions WHERE id=?", (qid,)).fetchone()
        if r:
            quarantined_by_mod[r[0]] += 1
    after_main = dict(before_main)
    for mod in list(after_main):
        after_main[mod] -= stats.get(f"p0_folded_mod_{mod}", 0)
        after_main[mod] -= stats.get(f"p1_variant_mod_{mod}", 0)
        after_main[mod] -= quarantined_by_mod.get(mod, 0)

    # =========================================================================
    # Stage 3: 事务落库 + 备份表 + 重建 question_dedupe_index + 同步 dup_clusters
    # =========================================================================
    dedupe_index_count = 0
    simhash_count = 0
    if apply:
        try:
            conn.execute("BEGIN IMMEDIATE")
            backup_rows: list[tuple] = []

            # 3.1 Stage 0 不可恢复错拼题软下架 + 可恢复题干剥离无关言语前缀
            for qid, reason in spliced_quarantine_map.items():
                before = dict(conn.execute("SELECT id, disabled FROM questions WHERE id=?", (qid,)).fetchone())
                backup_rows.append((
                    "questions", qid, "gov4_stage0_quarantine", reason,
                    json.dumps(before, ensure_ascii=False), now,
                ))
                if has_updated_at:
                    conn.execute("UPDATE questions SET disabled=1, updated_at=? WHERE id=?", (now, qid))
                else:
                    conn.execute("UPDATE questions SET disabled=1 WHERE id=?", (qid,))

            for qid, cleaned_q in spliced_strip_map.items():
                before = dict(conn.execute("SELECT id, question FROM questions WHERE id=?", (qid,)).fetchone())
                backup_rows.append((
                    "questions", qid, "gov4_stage0_strip", "strip_spliced_yanyu_prefix",
                    json.dumps(before, ensure_ascii=False), now,
                ))
                if has_updated_at:
                    conn.execute("UPDATE questions SET question=?, updated_at=? WHERE id=?", (cleaned_q, now, qid))
                else:
                    conn.execute("UPDATE questions SET question=? WHERE id=?", (cleaned_q, qid))

            # 3.2 Stage 1 母题融合
            for keeper_id, fus in keeper_fusion.items():
                before = dict(conn.execute("SELECT * FROM questions WHERE id=?", (keeper_id,)).fetchone())
                backup_rows.append((
                    "questions", keeper_id, "gov4_p0_fusion", "dedup_keeper_inherit",
                    json.dumps({k: before.get(k) for k in fus}, ensure_ascii=False), now,
                ))
                upd = {**fus, "updated_at": now} if has_updated_at else dict(fus)
                sets = ", ".join(f"{k}=?" for k in upd)
                conn.execute(f"UPDATE questions SET {sets} WHERE id=?", (*upd.values(), keeper_id))

            # 3.3 Stage 1 软折叠真重复（disabled=1, canonical_id=keeper_id）
            for dup_id, keeper_id in canonical_map.items():
                before = dict(
                    conn.execute("SELECT id, disabled, canonical_id FROM questions WHERE id=?", (dup_id,)).fetchone()
                )
                backup_rows.append((
                    "questions", dup_id, "gov4_p0_dedup", f"folded_to:{keeper_id}",
                    json.dumps(before, ensure_ascii=False), now,
                ))
                if has_canon:
                    if has_updated_at:
                        conn.execute(
                            "UPDATE questions SET disabled=1, canonical_id=?, updated_at=? WHERE id=?",
                            (keeper_id, now, dup_id),
                        )
                    else:
                        conn.execute(
                            "UPDATE questions SET disabled=1, canonical_id=? WHERE id=?",
                            (keeper_id, dup_id),
                        )
                else:
                    conn.execute("UPDATE questions SET disabled=1 WHERE id=?", (dup_id,))

            # 3.3b 扁平化已有两跳 canonical_id
            if has_canon and canonical_map:
                folded_keys = list(canonical_map.keys())
                for s_idx in range(0, len(folded_keys), 900):
                    ch = folded_keys[s_idx : s_idx + 900]
                    for r in conn.execute(
                        f"SELECT id, canonical_id FROM questions WHERE canonical_id IN ({','.join('?' * len(ch))})",
                        ch,
                    ):
                        new_k = canonical_map.get(int(r["canonical_id"]))
                        if new_k and new_k != r["id"]:
                            conn.execute(
                                "UPDATE questions SET canonical_id=? WHERE id=?",
                                (new_k, r["id"]),
                            )
                            stats["p0_canonical_chains_flattened"] += 1

            # 3.4 试卷 question_ids 重映射与去重
            for pid, upd in paper_updates.items():
                backup_rows.append((
                    "exam_papers", pid, "gov4_p0_papers", "remap_canonical_and_dedup",
                    json.dumps(paper_before[pid], ensure_ascii=False), now,
                ))
                conn.execute(
                    "UPDATE exam_papers SET question_ids=? WHERE id=?",
                    (upd["question_ids"], pid),
                )

            # 3.5 Stage 2 original 模板分层（warm_up / variant）
            for qid, upd in orig_tier_updates.items():
                backup_rows.append((
                    "questions", qid, "gov4_p1_tier", "template_family_tier",
                    json.dumps(orig_before[qid], ensure_ascii=False), now,
                ))
                upd2 = {**upd, "updated_at": now} if has_updated_at else dict(upd)
                sets = ", ".join(f"{k}=?" for k in upd2)
                conn.execute(f"UPDATE questions SET {sets} WHERE id=?", (*upd2.values(), qid))

            # 3.6 同步 dup_clusters
            conn.execute("DELETE FROM dup_clusters WHERE status IN ('open', 'conflict')")
            next_cid = (conn.execute("SELECT COALESCE(MAX(cluster_id),0) FROM dup_clusters").fetchone()[0] or 0) + 1
            for mems in conflict_clusters:
                for qid in mems:
                    conn.execute(
                        "INSERT OR REPLACE INTO dup_clusters (cluster_id, qid, similarity, status) VALUES (?,?,1.0,'conflict')",
                        (next_cid, qid),
                    )
                next_cid += 1
            for _keeper_id, mems in resolved_clusters:
                for qid in mems:
                    conn.execute(
                        "INSERT OR REPLACE INTO dup_clusters (cluster_id, qid, similarity, status) VALUES (?,?,1.0,'resolved')",
                        (next_cid, qid),
                    )
                next_cid += 1
            conn.execute(
                "INSERT OR REPLACE INTO sim_meta (key, value) VALUES ('clusters_built_at', ?)",
                (str(now),),
            )

            # 3.7 写入备份快照
            conn.executemany(
                "INSERT OR IGNORE INTO gov4_backup_20270102 "
                "(table_name, row_id, phase, reason, before_json, created_at) VALUES (?,?,?,?,?,?)",
                backup_rows,
            )

            # 3.8 重建 question_dedupe_index（供 import_questions O(log N) 去重）
            conn.execute("DELETE FROM question_dedupe_index")
            oimg_sel = "option_imgs" if has_opt_imgs else "NULL AS option_imgs"
            dk_batch: list[tuple[int, str, float]] = []
            for r in conn.execute(
                f"SELECT id, question, options, image, {oimg_sel}, submodule FROM questions WHERE disabled IN (0, 2)"
            ):
                dk = qbank_integrity.normalized_dedupe_key(
                    r["question"], r["options"], image=r["image"], option_imgs=r["option_imgs"], submodule=r["submodule"]
                )
                if dk:
                    dk_batch.append((r["id"], dk, now))
                    if len(dk_batch) >= 5000:
                        conn.executemany(
                            "INSERT OR REPLACE INTO question_dedupe_index (qid, dk, updated_at) VALUES (?,?,?)",
                            dk_batch,
                        )
                        dedupe_index_count += len(dk_batch)
                        dk_batch.clear()
            if dk_batch:
                conn.executemany(
                    "INSERT OR REPLACE INTO question_dedupe_index (qid, dk, updated_at) VALUES (?,?,?)",
                    dk_batch,
                )
                dedupe_index_count += len(dk_batch)
                dk_batch.clear()

            # 3.9 清理或重建 question_simhash
            if rebuild_simhash:
                conn.execute("DELETE FROM question_simhash")
                sh_batch: list[tuple] = []
                for r in conn.execute("SELECT id, question, options FROM questions WHERE disabled=0"):
                    sh = similarity.simhash64(similarity.ngrams(similarity.normalize(r["question"], r["options"])))
                    b = similarity.bands(sh)
                    sh_batch.append((r["id"], similarity.to_signed(sh), *b, now))
                    if len(sh_batch) >= 5000:
                        conn.executemany(
                            "INSERT OR REPLACE INTO question_simhash (qid, simhash, b0, b1, b2, b3, built_at) VALUES (?,?,?,?,?,?,?)",
                            sh_batch,
                        )
                        simhash_count += len(sh_batch)
                        sh_batch.clear()
                if sh_batch:
                    conn.executemany(
                        "INSERT OR REPLACE INTO question_simhash (qid, simhash, b0, b1, b2, b3, built_at) VALUES (?,?,?,?,?,?,?)",
                        sh_batch,
                    )
                    simhash_count += len(sh_batch)
                conn.execute(
                    "INSERT OR REPLACE INTO sim_meta (key, value) VALUES ('index_built_at', ?)",
                    (str(now),),
                )
            elif has_simhash and (canonical_map or spliced_quarantine_map):
                del_ids = sorted(set(canonical_map.keys()) | set(spliced_quarantine_map.keys()))
                for s_idx in range(0, len(del_ids), 900):
                    ch = del_ids[s_idx : s_idx + 900]
                    conn.execute(f"DELETE FROM question_simhash WHERE qid IN ({','.join('?' * len(ch))})", ch)

            conn.commit()
        except Exception:
            conn.rollback()
            conn.close()
            raise

        after_main = dict(
            conn.execute(
                "SELECT module, COUNT(*) FROM questions WHERE disabled=0 "
                + ("AND COALESCE(pool_tier,'main')!='variant' " if has_pt else "")
                + "GROUP BY module"
            ).fetchall()
        )

    conn.close()
    return {
        "mode": "apply" if apply else "dry_run",
        "db_path": db_path,
        "seconds": round(time.time() - t0, 2),
        "before_active_total": sum(before_active.values()),
        "before_main_total": sum(before_main.values()),
        "before_main_by_mod": before_main,
        "after_main_total": sum(after_main.values()),
        "after_main_by_mod": after_main,
        "stage0_spliced_stripped": len(spliced_strip_map),
        "stage0_spliced_quarantined": len(spliced_quarantine_map),
        "p0_folded_total": len(canonical_map),
        "p0_conflict_clusters": len(conflict_clusters),
        "p0_paper_updates": len(paper_updates),
        "p1_orig_tier_updates": len(orig_tier_updates),
        "dedupe_index_count": dedupe_index_count,
        "simhash_count": simhash_count,
        "counts": dict(sorted(stats.items())),
        "samples": {
            "stage0_stripped": [
                {"qid": k, "cleaned": v[:85]} for k, v in list(spliced_strip_map.items())[:8]
            ],
            "stage0_quarantined": list(spliced_quarantine_map.items())[:8],
            "p0_folds_real": sample_p0_folds_real,
            "p0_folds_orig": sample_p0_folds_orig,
            "p0_conflicts": sample_p0_conflicts,
            "p1_families": sample_p1_families,
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Gov4 深度去重、错拼剥离与 original 换壳模板分层管线")
    ap.add_argument("--db", required=True, help="SQLite 数据库路径")
    ap.add_argument("--qimg-dir", default=None, help="本地题图目录（用于图片内容 MD5 去重）")
    ap.add_argument("--dry-run", action="store_true", help="只读预演（默认）")
    ap.add_argument("--apply", action="store_true", help="落库并写回滚快照")
    ap.add_argument("--rebuild-simhash", action="store_true", help="全量重建 question_simhash（默认仅剔除被折叠行）")
    ap.add_argument("--report-out", default=None, help="输出 JSON 审计报告路径")
    args = ap.parse_args()

    res = run_gov4(
        args.db,
        qimg_dir=args.qimg_dir,
        apply=bool(args.apply and not args.dry_run),
        rebuild_simhash=bool(args.rebuild_simhash),
    )
    out = json.dumps(res, ensure_ascii=False, indent=2)
    if args.report_out:
        with open(args.report_out, "w", encoding="utf-8") as f:
            f.write(out)
    print(out)


if __name__ == "__main__":
    main()
