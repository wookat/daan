#!/usr/bin/env python3
"""Gov3 Phase 1：全库去重融合（L0–L5 零硬删）、609套真题卷重整分级、d2_szt 精准抢救、original 分层与同步选项均衡。

内存保护：全程流式处理 + 16B blake2b 摘要，峰值内存 <250MB（适配 3.7 GiB / 0 Swap VPS）。
安全保证：
1. 零硬删（绝不 DELETE questions / exam_papers）；所有重复折叠走 disabled=1 + canonical_id；退役卷走 kind='retired' + merged_into_pid/tier='C'。
2. 所有修改前快照写入 gov3_backup_20261226 表（幂等 INSERT OR IGNORE）。
3. 答案冲突集群（d0 vs d0 不同答案且无法由单边严格解析裁定）绝不盲目折叠，写入 dup_clusters(status='conflict') 待人审。
4. 选项均衡仅对能 100% 同步改写 explanation/hs_explanation 且通过四方一致自检的 original 题执行，失败即回退不改该题。

用法：
    python backend/scripts/gov3_phase1_dedup_papers_tier.py --db /tmp/gov3_dryrun/test.db --dry-run
    python backend/scripts/gov3_phase1_dedup_papers_tier.py --db /tmp/gov3_dryrun/test.db --apply
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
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
from app.services import similarity
from app.tagging import classify_question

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

# 人工复核确认的重复试卷对 (保留主卷 pid, 退役并入副卷 pid)
VERIFIED_DUP_PAPER_PAIRS: tuple[tuple[int, int], ...] = (
    (81, 698),
    (807, 76),
    (848, 64),
    (806, 61),
    (724, 389),
    (855, 32),
    (940, 72),
)

# 人工复核确认的严重残缺卷（退回 retired / tier='C'，绝不硬删）
VERIFIED_FRAGMENT_PIDS = frozenset({312, 314, 91, 89, 30, 1099, 1105})

_SHORT_LEGIT_PAPER_RE = re.compile(r"(?:选调|公安|专项|单科|精简|半卷|深圳|广州)")
_COMPOUND_OPT_REF_RE = re.compile(
    r"(?:上述|以上|以下|均不|都对|都不对|均正确|均错误|全对|全错|"
    r"[A-D]\s*[、和与及]\s*[A-D]|选\s*[A-D]\s*[、和与]\s*[A-D]|第\s*[一二三四1-4]\s*项)"
)
_OPT_LETTER_SELF_RE = re.compile(r"^(?:见?图?[A-D]|[A-D]|选项\s*[A-D])$")
_NUM_ONLY_OPT_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*(%|％|亿元|万元|万人|万|亿|元|人|个|倍|天|小时|分钟|秒|米|千米|公里|吨|升|岁|次|件|台|年|月|日|个百分点)?\s*$")
_DEDUPE_NON_WORD_RE = re.compile(r"[^\u4e00-\u9fffA-Za-z0-9]+")
_DEDUPE_LEAD_NOISE_RE = re.compile(
    r"^(?:[（(](?:19|20)\d{2}[^）)]{0,28}[）)]\s*|\(材料\s*\d+\)\s*|（材料\s*\d+）\s*|材料\s*[①②③④⑤1-9]?\s*|\d+[.、．]\s*)+"
)
_STEM_NUM_MASK_RE = re.compile(r"\d+(?:\.\d+)?[%％]?")
_MOD_ORDER = ("changshi", "yanyu", "shuliang", "panduan", "ziliao")
_MOD_RANK = {m: i for i, m in enumerate(_MOD_ORDER)}


def _blake16(s: str) -> bytes:
    return hashlib.blake2b(s.encode("utf-8"), digest_size=16).digest()


def _norm_ans(raw: Any) -> str:
    return "".join(sorted({ch for ch in str(raw or "").strip().upper() if "A" <= ch <= "Z"}))


def _ensure_tables_and_cols(conn: sqlite3.Connection) -> None:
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

    similarity.ensure_tables(conn)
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


def _norm_stem_stripped(q: str) -> str:
    s = _DEDUPE_LEAD_NOISE_RE.sub("", (q or "").strip())
    return _DEDUPE_NON_WORD_RE.sub("", s).lower()


def _last_sentence_sig(q: str) -> str:
    s = (q or "").strip()
    parts = re.split(r"[\n。？！?!]", s)
    tail = next((p.strip() for p in reversed(parts) if len(p.strip()) >= 4), s[-30:])
    return _DEDUPE_NON_WORD_RE.sub("", tail).lower()[-24:]


def _template_family_sig(row: dict[str, Any]) -> str | None:
    """对 source='original' 提取结构模板族键（数字→#，供 Strategy A 分组变式）。"""
    if (row.get("source") or "") != "original":
        return None
    fam = quality.synthetic_family_key(row)
    if fam:
        return f"zl_synth:{fam}"
    q = (row.get("question") or "").strip()
    if len(q) < 18:
        return None
    masked = _DEDUPE_NON_WORD_RE.sub("", _STEM_NUM_MASK_RE.sub("#", q)).lower()
    if len(masked) < 12 or "#" not in masked:
        return None
    mod = (row.get("module") or "").strip()
    sub = (row.get("submodule") or "").strip()
    return f"tpl:{mod}:{sub}:{masked[:120]}"


_NON_OPT_ENTITY_RE = re.compile(
    r"(?<![A-Za-z])[A-D]\s*[+\-×÷=＝<>≥≤/]"
    r"|[+\-×÷=＝<>≥≤/]\s*[A-D](?![A-Za-z])"
    r"|(?:点|角|边|线|段|面|图|表|卷|类|型|级|维生素|血型|甲|乙|丙|丁)\s*[A-D](?![A-Za-z])"
    r"|(?<![A-Za-z])[A-D]\s*(?:地|市|省|县|乡|镇|村|区|国|洲|校|班|队|组|厂|店|企|商|户|人|某|股|超|型|级|类|等|波|"
    r"号|栋|楼|座|室|馆|站|港|管|池|盒|袋|箱|瓶|杯|桶|车|船|机|路|道|桥|塔|柱|杆|绳|球|砖|木|板|纸|布|液|剂|药|物|品|货|款|件|套|台|种|"
    r"项目|工程|方案|计划|措施|产品|商品|材料|原料|溶液|金属|元素|物质|病毒|细菌|基因|蛋白|酸|碱|盐)"
)
_STANDALONE_OPT_LETTER_RE = re.compile(r"(?<![A-Za-z0-9_])([A-D])(?![A-Za-z0-9_])")


def _remap_letter_in_text(text: str, perm: dict[str, str]) -> str:
    """用占位符一次性原子替换解析文本中的所有独立选项字母（A/B/C/D），覆盖「排除 A、B」「A 凝华」「C说法错误」「故选 D」等全部句式，绝不串位。"""
    if not text or all(k == v for k, v in perm.items()):
        return text
    staged = _STANDALONE_OPT_LETTER_RE.sub(lambda m: f"\x00OPT{m.group(1)}\x00", text)
    for old_k, new_k in perm.items():
        staged = staged.replace(f"\x00OPT{old_k}\x00", new_k)
    return staged


def try_rebalance_options(row: dict[str, Any], target_ans: str) -> dict[str, Any] | None:
    """尝试把 original 单选题的正确答案安全重排到 target_ans，并同步改写 explanation/hs_explanation。
    任一安全门禁或自检不通过立即返回 None（保持原题完全不动）。"""
    old_ans = _norm_ans(row.get("answer"))
    if old_ans not in ("A", "B", "C", "D") or old_ans == target_ans:
        return None
    if row.get("option_imgs") and str(row.get("option_imgs")).strip() not in ("", "{}", "null"):
        return None
    try:
        opts = json.loads(row.get("options") or "{}")
    except Exception:
        return None
    if not isinstance(opts, dict) or set(opts.keys()) != {"A", "B", "C", "D"}:
        return None

    qtext = row.get("question") or ""
    expl = row.get("explanation") or ""
    hs = row.get("hs_explanation") or ""

    # 排除题干/选项含字母指代、复选表述、或本身选项值是字母
    if _COMPOUND_OPT_REF_RE.search(qtext) or any(
        _COMPOUND_OPT_REF_RE.search(str(v)) or _OPT_LETTER_SELF_RE.match(str(v).strip())
        for v in opts.values()
    ):
        return None
    # 排除题干/选项/解析里把 A/B/C/D 当实体变量/数学未知数/维生素A/A股等（避免误改非选项字母）
    all_blob = qtext + "\n" + " ".join(str(v) for v in opts.values()) + "\n" + expl + "\n" + hs
    if _NON_OPT_ENTITY_RE.search(all_blob):
        return None
    # 排除题干本身含独立 A/B/C/D 字母（如逻辑推理/几何点名），宁保守不误改
    if _STANDALONE_OPT_LETTER_RE.search(qtext):
        return None
    # 若原解析已经存在冲突或无法识别，不做自动重排
    if quality.answer_letter_conflict(row) or quality.hs_self_conflict(row):
        return None

    # 构造置换：对调 old_ans <-> target_ans
    perm = {"A": "A", "B": "B", "C": "C", "D": "D"}
    perm[old_ans] = target_ans
    perm[target_ans] = old_ans

    new_opts = {perm[k]: opts[k] for k in ("A", "B", "C", "D")}
    new_opts = {k: new_opts[k] for k in ("A", "B", "C", "D")}
    new_opts_json = json.dumps(new_opts, ensure_ascii=False)
    new_expl = _remap_letter_in_text(expl, perm) if expl else expl
    new_hs = _remap_letter_in_text(hs, perm) if hs else hs

    # 强自检：正确选项文本完全不变 + 新解析无冲突/无自相矛盾/无引文贴错/无“排除<新答案>”
    if new_opts[target_ans] != opts[old_ans]:
        return None
    new_row = {
        **row,
        "options": new_opts_json,
        "answer": target_ans,
        "explanation": new_expl,
        "hs_explanation": new_hs,
    }
    if quality.answer_letter_conflict(new_row) or quality.hs_self_conflict(new_row):
        return None
    if quality.option_quote_mislabel(new_row, new_expl) or quality.option_quote_mislabel(new_row, new_hs):
        return None
    # 检查“排除”子句不能把新的正确答案排除掉
    excl_self_pat = re.compile(rf"排除\s*[：:]?\s*(?:[A-D]\s*[、,，与和]\s*)*{target_ans}(?![A-Za-z])")
    if excl_self_pat.search(new_expl) or excl_self_pat.search(new_hs):
        return None
    # 若原解析含结论字母，重排后结论字母必须准确变为 target_ans
    if expl and quality.concluded_letter(expl) == old_ans and quality.concluded_letter(new_expl) != target_ans:
        return None
    if hs and quality.concluded_letter(hs) == old_ans and quality.concluded_letter(new_hs) != target_ans:
        return None

    return {
        "options": new_opts_json,
        "answer": target_ans,
        "explanation": new_expl,
        "hs_explanation": new_hs,
    }


def _master_score(m: dict[str, Any], paper_qids: set[int]) -> tuple:
    """重复簇主题打分（高者胜出；同分保小 ID 护老 SEO URL）。"""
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


def run_phase1(
    db_path: str,
    *,
    apply: bool = False,
    rebuild_simhash: bool = True,
    rebalance_original: bool = True,
) -> dict[str, Any]:
    t0 = time.time()
    conn = sqlite3.connect(db_path, timeout=60)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=60000")

    if apply:
        _ensure_tables_and_cols(conn)

    qcols = {r["name"] for r in conn.execute("PRAGMA table_info(questions)")}
    has_canon = "canonical_id" in qcols
    has_aliases = "source_aliases" in qcols
    has_vg = "variant_group_id" in qcols
    has_pt = "pool_tier" in qcols
    has_extra_imgs = "extra_imgs" in qcols
    has_opt_imgs = "option_imgs" in qcols
    has_qscore = "quality_score" in qcols
    has_updated_at = "updated_at" in qcols
    has_has_hs = "has_hs" in qcols

    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    has_ep = "exam_papers" in tables
    ep_cols = {r["name"] for r in conn.execute("PRAGMA table_info(exam_papers)")} if has_ep else set()

    stats: Counter[str] = Counter()
    now = time.time()

    # 读取所有在卷 qid（辅助主题打分）
    paper_qids: set[int] = set()
    if has_ep:
        for pr in conn.execute("SELECT question_ids FROM exam_papers WHERE kind='zhenti'"):
            for i in json.loads(pr["question_ids"] or "[]"):
                paper_qids.add(int(i))

    # =========================================================================
    # Stage 1: 流式扫描所有 d0 + d2，构建轻量摘要 + 精确/选项顺序无关簇 + 重建 simhash
    # =========================================================================
    meta: dict[int, dict[str, Any]] = {}
    dk_groups: dict[bytes, list[int]] = defaultdict(list)
    svk_groups: dict[bytes, list[int]] = defaultdict(list)
    simhash_batch: list[tuple] = []

    sel_cols = [
        "id", "disabled", "module", "submodule", "question", "options", "answer",
        "explanation", "hs_explanation", "source", "is_real", "exam_year", "exam_region",
        "image", "tag3", "import_batch",
    ]
    if has_extra_imgs:
        sel_cols.append("extra_imgs")
    if has_opt_imgs:
        sel_cols.append("option_imgs")
    if has_qscore:
        sel_cols.append("quality_score")

    for r in conn.execute(f"SELECT {', '.join(sel_cols)} FROM questions WHERE disabled IN (0, 2)"):
        qid = r["id"]
        q = r["question"] or ""
        opts = r["options"] or "{}"
        expl = r["explanation"] or ""
        hs = r["hs_explanation"] or ""
        img = r["image"]
        oimg = r["option_imgs"] if has_opt_imgs else None
        sub = (r["submodule"] or "").strip()
        ans = _norm_ans(r["answer"])
        src = (r["source"] or "").strip()

        meta[qid] = {
            "id": qid,
            "dis": r["disabled"] or 0,
            "mod": (r["module"] or "").strip(),
            "sub": sub,
            "ans": ans,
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
            "img": img or "",
        }

        dk = qbank_integrity.normalized_dedupe_key(
            q, opts, image=img, option_imgs=oimg, submodule=sub
        )
        if dk:
            dk_groups[_blake16(dk)].append(qid)

        # 选项顺序无关指纹（需题干≥20字且选项有效；含图题严格带图片签名防误并）
        stem_norm = _norm_stem_stripped(q)
        ovh = qbank_integrity.option_value_hash(opts)
        if len(stem_norm) >= 20 and ovh:
            img_sig = f"::{img or ''}::{oimg or ''}" if (img or oimg or sub == "图形推理") else ""
            svk_str = f"{stem_norm}##{ovh}{img_sig}"
            svk_groups[_blake16(svk_str)].append(qid)

        if apply and rebuild_simhash:
            sh = similarity.simhash64(similarity.ngrams(similarity.normalize(q, opts)))
            b = similarity.bands(sh)
            simhash_batch.append((qid, similarity.to_signed(sh), *b, now))

    # 合并 dk_groups 与 svk_groups → 精确/调序去重簇
    dsu = _DSU()
    for grp in dk_groups.values():
        if len(grp) >= 2:
            head = grp[0]
            for x in grp[1:]:
                dsu.union(head, x)
    for grp in svk_groups.values():
        if len(grp) >= 2:
            head = grp[0]
            for x in grp[1:]:
                dsu.union(head, x)
    del dk_groups
    del svk_groups

    raw_clusters: dict[int, list[int]] = defaultdict(list)
    for qid in meta:
        root = dsu.find(qid)
        raw_clusters[root].append(qid)
    dup_clusters_list = [sorted(mems) for mems in raw_clusters.values() if len(mems) >= 2]
    del raw_clusters

    # 按簇决出主题 keeper + 继承元信息 + 软折叠副本（零硬删）
    canonical_map: dict[int, int] = {}
    keeper_fusion: dict[int, dict[str, Any]] = {}
    conflict_clusters: list[list[int]] = []
    resolved_clusters: list[tuple[int, list[int]]] = []

    # 仅加载参与去重簇的完整行（内存 <30MB）
    cluster_qids = [q for mems in dup_clusters_list for q in mems]
    cluster_rows: dict[int, dict[str, Any]] = {}
    for s_idx in range(0, len(cluster_qids), 900):
        ch = cluster_qids[s_idx : s_idx + 900]
        for r in conn.execute(
            f"SELECT * FROM questions WHERE id IN ({','.join('?' * len(ch))})", ch
        ):
            cluster_rows[r["id"]] = dict(r)

    for mems in dup_clusters_list:
        d0_mems = [q for q in mems if meta[q]["dis"] == 0]
        d0_ans_set = {meta[q]["ans"] for q in d0_mems if meta[q]["ans"]}

        # 同簇多个活跃题答案冲突：除非有一边严格自证解析无冲突而另一边冲突，否则不盲目折叠，标 conflict 待人审
        if len(d0_ans_set) > 1:
            clean_ans: dict[str, list[int]] = defaultdict(list)
            for q in d0_mems:
                row = cluster_rows[q]
                if not quality.answer_letter_conflict(row) and not qbank_integrity.strict_answer_conflict(row):
                    clean_ans[meta[q]["ans"]].append(q)
            if len(clean_ans) != 1:
                conflict_clusters.append(mems)
                stats["dedup_conflict_clusters_held"] += 1
                continue
            # 只有唯一一边答案经解析自证无冲突 → 优先选该答案阵营做 keeper
            valid_ans = next(iter(clean_ans))
            scored = sorted(
                mems,
                key=lambda q: (1 if meta[q]["ans"] == valid_ans else 0, _master_score(meta[q], paper_qids)),
                reverse=True,
            )
        else:
            scored = sorted(mems, key=lambda q: _master_score(meta[q], paper_qids), reverse=True)

        keeper_id = scored[0]
        k_row = cluster_rows[keeper_id]
        k_ans = _norm_ans(k_row.get("answer"))
        k_opts_hash = qbank_integrity.option_value_hash(k_row.get("options"))
        fusion: dict[str, Any] = {}

        # 收集 source_aliases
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

        # 继承最优 hs_explanation（仅当副本选项字典与主题一致、且无冲突/无 R8 泄漏时继承！）
        if not (k_row.get("hs_explanation") or "").strip():
            for dup_id in scored[1:]:
                d_row = cluster_rows[dup_id]
                d_hs = (d_row.get("hs_explanation") or "").strip()
                if not d_hs:
                    continue
                if quality.hs_answer_reference(d_hs) or quality.hs_selfcheck_failed(d_hs):
                    continue
                # 仅在选项字母映射一致且结论字母与 keeper 答案一致时安全继承
                if (
                    _norm_ans(d_row.get("answer")) == k_ans
                    and qbank_integrity.option_value_hash(d_row.get("options")) == k_opts_hash
                    and json.loads(d_row.get("options") or "{}") == json.loads(k_row.get("options") or "{}")
                ):
                    test_row = {**k_row, "hs_explanation": d_hs}
                    if not quality.answer_letter_conflict(test_row) and not quality.hs_self_conflict(test_row):
                        fusion["hs_explanation"] = d_hs
                        if has_has_hs:
                            fusion["has_hs"] = 1
                        stats["dedup_inherited_hs"] += 1
                        break

        # 继承 is_real / exam_year / exam_region / tag3 / 干净无 [图] explanation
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
                and _norm_ans(d_row.get("answer")) == k_ans
                and json.loads(d_row.get("options") or "{}") == json.loads(k_row.get("options") or "{}")
            ):
                fusion.setdefault("explanation", d_row["explanation"])
                stats["dedup_inherited_clean_expl"] += 1

        if fusion:
            keeper_fusion[keeper_id] = fusion

        # 软折叠所有非主题副本
        for dup_id in scored[1:]:
            canonical_map[dup_id] = keeper_id
            if meta[dup_id]["dis"] == 0:
                stats["dedup_folded_d0"] += 1
            else:
                stats["dedup_folded_d2"] += 1
            meta[dup_id]["dis"] = 1

        resolved_clusters.append((keeper_id, scored))
        stats["dedup_clusters_resolved"] += 1

    del cluster_rows

    # =========================================================================
    # Stage 2: d2_szt 精准抢救（去除已被折叠的副本后，检视所有剩余 disabled=2）
    # =========================================================================
    d2_promoted: dict[int, dict[str, Any]] = {}
    d2_retired: set[int] = set()
    for r in conn.execute("SELECT * FROM questions WHERE disabled=2"):
        qid = r["id"]
        if qid in canonical_map:
            continue
        d = dict(r)
        norm_d, _acts = qbank_integrity.normalize_question(d)
        insp = qbank_integrity.inspect_question(norm_d)
        if insp["hard_errors"]:
            d2_retired.add(qid)
            stats["d2_retired_hard_error"] += 1
            continue
        mod = (norm_d.get("module") or "").strip()
        sub = (norm_d.get("submodule") or "").strip()
        tag3 = (norm_d.get("tag3") or "").strip()
        if not tag3 or tag3 == "UNKNOWN":
            t3, conf = classify_question(norm_d)
            if t3 and t3 != "UNKNOWN" and conf >= 0.5:
                tag3 = t3
        if mod in qbank_integrity.VALID_MODULES and tag3 and tag3 != "UNKNOWN":
            upd: dict[str, Any] = {"disabled": 0, "tag3": tag3}
            if norm_d.get("module") != d.get("module"):
                upd["module"] = norm_d["module"]
            if norm_d.get("submodule") != d.get("submodule"):
                upd["submodule"] = norm_d["submodule"]
            if not (d.get("question_type") or "").strip():
                upd["question_type"] = "多选题" if len(_norm_ans(d.get("answer"))) >= 2 else "单选题"
            if has_qscore:
                upd["quality_score"] = quality.score_question({**norm_d, **upd})
            d2_promoted[qid] = upd
            if qid in meta:
                meta[qid]["dis"] = 0
                meta[qid]["mod"] = mod
                meta[qid]["sub"] = sub
            stats["d2_promoted_active"] += 1
        else:
            stats["d2_kept_pending_llm"] += 1

    # 构建最终活跃状态集合（含已继承/已抢救，剔除已软折叠）
    final_active_qids = {qid for qid, m in meta.items() if m["dis"] == 0 and qid not in canonical_map}
    final_active_mod = {qid: meta[qid]["mod"] for qid in final_active_qids}

    # =========================================================================
    # Stage 3: 609 套真题卷重整（映射 canonical_id、去卷内重复、合并重复卷对、清 d1 死题、A/B/C 分级）
    # =========================================================================
    paper_updates: dict[int, dict[str, Any]] = {}
    paper_before: dict[int, dict[str, Any]] = {}
    if has_ep:
        all_papers = {
            r["id"]: dict(r)
            for r in conn.execute("SELECT * FROM exam_papers WHERE kind='zhenti'")
        }
        # 为全卷内活跃题预计算 normalized_dedupe_key 抓卷内「同题异 ID」重复
        all_ep_qids = list({
            canonical_map.get(int(i), int(i))
            for p in all_papers.values()
            for i in json.loads(p["question_ids"] or "[]")
        })
        ep_q_dk: dict[int, str] = {}
        for s_idx in range(0, len(all_ep_qids), 900):
            ch = all_ep_qids[s_idx : s_idx + 900]
            for qr in conn.execute(
                f"SELECT id, question, options, image, option_imgs, submodule FROM questions WHERE id IN ({','.join('?' * len(ch))})",
                ch,
            ):
                ep_q_dk[qr["id"]] = qbank_integrity.normalized_dedupe_key(
                    qr["question"], qr["options"], image=qr["image"],
                    option_imgs=qr["option_imgs"], submodule=qr["submodule"],
                )

        # 3a: 每套卷映射 canonical_id + 剔除死题 d1 + 剔除卷内重复（同 QID & 同题异 QID）
        cleaned_paper_qids: dict[int, list[int]] = {}
        for pid, p in all_papers.items():
            orig_qids = [int(i) for i in json.loads(p["question_ids"] or "[]")]
            seen_ids: set[int] = set()
            seen_dks: set[str] = set()
            new_qids: list[int] = []
            remapped = 0
            dropped_d1 = 0
            dropped_inpaper_dup = 0
            for raw_id in orig_qids:
                tid = canonical_map.get(raw_id, raw_id)
                if tid != raw_id:
                    remapped += 1
                if tid not in final_active_qids:
                    dropped_d1 += 1
                    continue
                if tid in seen_ids:
                    dropped_inpaper_dup += 1
                    continue
                dk = ep_q_dk.get(tid, "")
                if dk and dk in seen_dks:
                    dropped_inpaper_dup += 1
                    continue
                seen_ids.add(tid)
                if dk:
                    seen_dks.add(dk)
                new_qids.append(tid)
            cleaned_paper_qids[pid] = new_qids
            if remapped:
                stats["paper_qids_remapped_canonical"] += remapped
            if dropped_d1:
                stats["paper_dead_d1_pruned"] += dropped_d1
            if dropped_inpaper_dup:
                stats["paper_inpaper_dups_removed"] += dropped_inpaper_dup
                stats["papers_with_inpaper_dups_cleaned"] += 1

        # 3b: 合并确认重复试卷对（+ 自动发现高重合 ≥75% 同年同省同卷型重复对）
        retired_into: dict[int, int] = {}
        for keep_pid, drop_pid in VERIFIED_DUP_PAPER_PAIRS:
            if keep_pid in all_papers and drop_pid in all_papers and drop_pid not in retired_into:
                kp, dp = all_papers[keep_pid], all_papers[drop_pid]
                # 安全校验：年份与归属地区一致（或其中一方为空）
                same_y = (not kp["year"] or not dp["year"] or kp["year"] == dp["year"])
                same_r = (not kp["region"] or not dp["region"] or _norm_region(kp["region"]) == _norm_region(dp["region"]))
                if same_y and same_r:
                    k_list = list(cleaned_paper_qids[keep_pid])
                    k_set = set(k_list)
                    k_dks = {ep_q_dk.get(i, "") for i in k_list if ep_q_dk.get(i)}
                    added = 0
                    for qid in cleaned_paper_qids[drop_pid]:
                        if qid not in k_set and (not ep_q_dk.get(qid) or ep_q_dk[qid] not in k_dks) and len(k_list) < 145:
                            k_list.append(qid)
                            k_set.add(qid)
                            if ep_q_dk.get(qid):
                                k_dks.add(ep_q_dk[qid])
                            added += 1
                    if added:
                        k_list.sort(key=lambda x: (_MOD_RANK.get(final_active_mod.get(x, ""), 99), x))
                        cleaned_paper_qids[keep_pid] = k_list
                    retired_into[drop_pid] = keep_pid
                    stats["papers_dup_pair_merged"] += 1

        # 自动发现额外同 (year, norm_region, variant) 且 QID 重合 >=75% 的重复对
        by_yr_reg: dict[tuple, list[int]] = defaultdict(list)
        for pid, p in all_papers.items():
            if pid in retired_into or pid in VERIFIED_FRAGMENT_PIDS:
                continue
            key = (p["year"], _norm_region(p["region"]), tuple(sorted(_extract_variants(p["title"]))))
            by_yr_reg[key].append(pid)
        for pids in by_yr_reg.values():
            if len(pids) < 2:
                continue
            pids_sorted = sorted(pids, key=lambda x: (-len(cleaned_paper_qids[x]), x))
            for i in range(len(pids_sorted)):
                a = pids_sorted[i]
                if a in retired_into:
                    continue
                sa = set(cleaned_paper_qids[a])
                if len(sa) < 25:
                    continue
                for j in range(i + 1, len(pids_sorted)):
                    b = pids_sorted[j]
                    if b in retired_into:
                        continue
                    sb = set(cleaned_paper_qids[b])
                    if len(sb) < 25:
                        continue
                    ov = len(sa & sb) / min(len(sa), len(sb))
                    if ov >= 0.75 and _norm_title_stem(all_papers[a]["title"]) == _norm_title_stem(all_papers[b]["title"]):
                        retired_into[b] = a
                        stats["papers_auto_dup_merged"] += 1

        # 3c: 统一计算 tier（A / B / C）与 kind（zhenti / retired）
        for pid, p in all_papers.items():
            paper_before[pid] = p
            qids_new = cleaned_paper_qids[pid]
            n = len(qids_new)
            mods_present = {final_active_mod.get(i) for i in qids_new if final_active_mod.get(i) in _MOD_RANK}
            upd: dict[str, Any] = {}
            new_qjson = json.dumps(qids_new)
            if new_qjson != (p["question_ids"] or "[]"):
                upd["question_ids"] = new_qjson

            if pid in retired_into:
                upd["kind"] = "retired"
                if "merged_into_pid" in ep_cols:
                    upd["merged_into_pid"] = retired_into[pid]
                if "tier" in ep_cols:
                    upd["tier"] = "C"
                stats["papers_retired_merged"] += 1
            elif pid in VERIFIED_FRAGMENT_PIDS or n < 25:
                upd["kind"] = "retired"
                if "tier" in ep_cols:
                    upd["tier"] = "C"
                stats["papers_retired_fragment"] += 1
            elif n > 145:
                if "tier" in ep_cols:
                    upd["tier"] = "C"
                stats["papers_tier_c_overstuffed"] += 1
            elif n >= 90 and len(mods_present) == 5:
                if "tier" in ep_cols:
                    upd["tier"] = "A"
                stats["papers_tier_a"] += 1
            elif n >= 95 and len(mods_present) >= 4:
                if "tier" in ep_cols:
                    upd["tier"] = "A"
                stats["papers_tier_a"] += 1
            else:
                if "tier" in ep_cols:
                    upd["tier"] = "B"
                if _SHORT_LEGIT_PAPER_RE.search(p["title"] or ""):
                    stats["papers_tier_b_legit_short"] += 1
                else:
                    stats["papers_tier_b_partial"] += 1

            # 仅记录真正有字段变化的卷
            real_diff = {k: v for k, v in upd.items() if p.get(k) != v}
            if real_diff:
                paper_updates[pid] = real_diff

    # =========================================================================
    # Stage 4: Strategy A — original 模板族分级（variant / warm_up）+ 同步选项均衡
    # =========================================================================
    orig_tier_updates: dict[int, dict[str, Any]] = {}
    orig_rebalance_updates: dict[int, dict[str, Any]] = {}
    orig_before: dict[int, dict[str, Any]] = {}

    if has_vg and has_pt:
        orig_families: dict[str, list[dict[str, Any]]] = defaultdict(list)
        orig_main_candidates: list[dict[str, Any]] = []

        for r in conn.execute(
            "SELECT id, module, submodule, question, options, option_imgs, answer, explanation, "
            "hs_explanation, has_hs, quality_score, source, pool_tier, variant_group_id "
            "FROM questions WHERE disabled=0 AND source='original'"
        ):
            qid = r["id"]
            if qid in canonical_map:
                continue
            d = dict(r)
            fsig = _template_family_sig(d)
            if fsig:
                orig_families[fsig].append(d)
            else:
                orig_main_candidates.append(d)

        # 对模板族 size >= 4 执行 Strategy A 分层：保留前 2 道进 warm_up，其余入 variant 池（举一反三）
        retained_orig_for_rebalance: list[dict[str, Any]] = list(orig_main_candidates)
        for fsig, members in orig_families.items():
            if len(members) < 4 and not fsig.startswith("zl_synth:"):
                retained_orig_for_rebalance.extend(members)
                continue
            vgid = "vg_" + hashlib.blake2b(fsig.encode("utf-8"), digest_size=6).hexdigest()
            members.sort(key=lambda x: (-(x.get("has_hs") or 0), -(x.get("quality_score") or 0), x["id"]))
            keep_n = 2
            for idx, m in enumerate(members):
                qid = m["id"]
                target_tier = "warm_up" if idx < keep_n else "variant"
                upd = {}
                if m.get("variant_group_id") != vgid:
                    upd["variant_group_id"] = vgid
                if (m.get("pool_tier") or "main") != target_tier:
                    upd["pool_tier"] = target_tier
                if upd:
                    orig_tier_updates[qid] = upd
                    orig_before[qid] = m
                if target_tier == "variant":
                    stats["orig_moved_to_variant_pool"] += 1
                else:
                    stats["orig_kept_warm_up_rep"] += 1
                    retained_orig_for_rebalance.append(m)
            stats["orig_template_families_collapsed"] += 1

        # 对保留在 main / warm_up 的 original 单选题做同步选项均衡（把偏斜压回 ~25% ± 2%）
        if rebalance_original:
            by_mod: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for m in retained_orig_for_rebalance:
                ans = _norm_ans(m.get("answer"))
                if ans in ("A", "B", "C", "D"):
                    by_mod[(m.get("module") or "")].append(m)

            for _mod, items in by_mod.items():
                # 仅在模块存在偏斜（任一选项超出 [22%, 28%]）时触发均衡，做到幂等！
                n_mod = len(items)
                if n_mod < 20:
                    continue
                cur_cnt = Counter(_norm_ans(x.get("answer")) for x in items)
                if all(0.22 <= cur_cnt.get(k, 0) / n_mod <= 0.28 for k in ("A", "B", "C", "D")):
                    continue
                target_each = n_mod // 4
                surplus_letters = [k for k in ("A", "B", "C", "D") if cur_cnt[k] > target_each + 2]
                deficit_letters = [k for k in ("A", "B", "C", "D") if cur_cnt[k] < target_each - 2]
                if not surplus_letters or not deficit_letters:
                    continue
                # 确定性按 id 排序，从富余字母向稀缺字母安全对调
                items.sort(key=lambda x: x["id"])
                for m in items:
                    cur_a = _norm_ans(m.get("answer"))
                    if cur_cnt[cur_a] <= target_each:
                        continue
                    # 选当前最缺的字母
                    tgt = min(("A", "B", "C", "D"), key=lambda k: (cur_cnt[k], k))
                    if cur_cnt[tgt] >= target_each:
                        break
                    rebal = try_rebalance_options(m, tgt)
                    if rebal is None:
                        stats["orig_rebalance_skipped_unsafe"] += 1
                        continue
                    orig_rebalance_updates[m["id"]] = rebal
                    orig_before.setdefault(m["id"], m)
                    cur_cnt[cur_a] -= 1
                    cur_cnt[tgt] += 1
                    stats["orig_rebalanced_safe"] += 1

    # =========================================================================
    # Stage 5: 统一事务落库 + 备份表 + dup_clusters 同步
    # =========================================================================
    if apply:
        try:
            conn.execute("BEGIN IMMEDIATE")
            backup_rows: list[tuple] = []

            # 5.1 重建 question_simhash
            if rebuild_simhash and simhash_batch:
                conn.execute("DELETE FROM question_simhash")
                conn.executemany(
                    "INSERT OR REPLACE INTO question_simhash (qid, simhash, b0, b1, b2, b3, built_at) "
                    "VALUES (?,?,?,?,?,?,?)",
                    simhash_batch,
                )
                conn.execute(
                    "INSERT OR REPLACE INTO sim_meta (key, value) VALUES ('index_built_at', ?)",
                    (str(now),),
                )

            # 5.2 写入主题融合字段
            for keeper_id, fus in keeper_fusion.items():
                before = dict(conn.execute("SELECT * FROM questions WHERE id=?", (keeper_id,)).fetchone())
                backup_rows.append((
                    "questions", keeper_id, "phase1_fusion", "dedup_keeper_inherit",
                    json.dumps({k: before.get(k) for k in fus}, ensure_ascii=False), now,
                ))
                if has_updated_at:
                    fus = {**fus, "updated_at": now}
                sets = ", ".join(f"{k}=?" for k in fus)
                conn.execute(f"UPDATE questions SET {sets} WHERE id=?", (*fus.values(), keeper_id))

            # 5.3 软折叠所有重复副本（disabled=1, canonical_id=keeper_id）
            for dup_id, keeper_id in canonical_map.items():
                before = dict(conn.execute("SELECT id, disabled, canonical_id FROM questions WHERE id=?", (dup_id,)).fetchone())
                backup_rows.append((
                    "questions", dup_id, "phase1_dedup", f"folded_to:{keeper_id}",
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

            # 5.4 同步 dup_clusters（保留冲突簇 status='conflict'，记录已折叠簇 status='resolved'）
            conn.execute("DELETE FROM dup_clusters WHERE status IN ('open', 'conflict')")
            next_cid = (conn.execute("SELECT COALESCE(MAX(cluster_id),0) FROM dup_clusters").fetchone()[0] or 0) + 1
            for mems in conflict_clusters:
                for qid in mems:
                    conn.execute(
                        "INSERT OR REPLACE INTO dup_clusters (cluster_id, qid, similarity, status) VALUES (?,?,1.0,'conflict')",
                        (next_cid, qid),
                    )
                next_cid += 1
            for keeper_id, mems in resolved_clusters:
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

            # 5.5 d2_szt 抢救升活 & 坏题退回 d1
            for qid, upd in d2_promoted.items():
                before = dict(conn.execute("SELECT disabled, module, submodule, tag3, question_type FROM questions WHERE id=?", (qid,)).fetchone())
                backup_rows.append((
                    "questions", qid, "phase1_d2", "d2_rescued",
                    json.dumps(before, ensure_ascii=False), now,
                ))
                if has_updated_at:
                    upd = {**upd, "updated_at": now}
                sets = ", ".join(f"{k}=?" for k in upd)
                conn.execute(f"UPDATE questions SET {sets} WHERE id=?", (*upd.values(), qid))
            for qid in d2_retired:
                backup_rows.append((
                    "questions", qid, "phase1_d2", "d2_hard_error",
                    json.dumps({"disabled": 2}, ensure_ascii=False), now,
                ))
                if has_updated_at:
                    conn.execute("UPDATE questions SET disabled=1, updated_at=? WHERE id=?", (now, qid))
                else:
                    conn.execute("UPDATE questions SET disabled=1 WHERE id=?", (qid,))

            # 5.6 609 套真题卷更新
            for pid, upd in paper_updates.items():
                pb = paper_before[pid]
                backup_rows.append((
                    "exam_papers", pid, "phase1_papers", "paper_remediation",
                    json.dumps({k: pb.get(k) for k in upd}, ensure_ascii=False), now,
                ))
                sets = ", ".join(f"{k}=?" for k in upd)
                conn.execute(f"UPDATE exam_papers SET {sets} WHERE id=?", (*upd.values(), pid))

            # 5.7 Strategy A original 分层 & 同步选项均衡
            all_orig_mut_ids = set(orig_tier_updates) | set(orig_rebalance_updates)
            for qid in all_orig_mut_ids:
                upd = {}
                upd.update(orig_tier_updates.get(qid, {}))
                upd.update(orig_rebalance_updates.get(qid, {}))
                if not upd:
                    continue
                ob = orig_before[qid]
                backup_rows.append((
                    "questions", qid, "phase1_orig", "strategy_a_tier_or_rebalance",
                    json.dumps({k: ob.get(k) for k in upd}, ensure_ascii=False), now,
                ))
                if has_updated_at:
                    upd["updated_at"] = now
                sets = ", ".join(f"{k}=?" for k in upd)
                conn.execute(f"UPDATE questions SET {sets} WHERE id=?", (*upd.values(), qid))

            conn.executemany(
                "INSERT OR IGNORE INTO gov3_backup_20261226 "
                "(table_name, row_id, phase, reason, before_json, created_at) VALUES (?,?,?,?,?,?)",
                backup_rows,
            )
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
        "simhash_indexed": len(simhash_batch),
        "dedup_folded_total": len(canonical_map),
        "dedup_conflict_clusters": len(conflict_clusters),
        "sample_conflict_clusters": conflict_clusters[:10],
        "paper_updates_count": len(paper_updates),
        "orig_tier_updates_count": len(orig_tier_updates),
        "orig_rebalance_updates_count": len(orig_rebalance_updates),
        "counts": dict(sorted(stats.items())),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Gov3 Phase 1 全库去重融合、真题卷重整与分层均衡管线")
    ap.add_argument("--db", required=True, help="SQLite 数据库路径")
    ap.add_argument("--dry-run", action="store_true", help="只读预演（默认）")
    ap.add_argument("--apply", action="store_true", help="写入落库并备份变更前快照")
    ap.add_argument("--skip-simhash", action="store_true", help="跳过 question_simhash 全量重建")
    ap.add_argument("--skip-rebalance", action="store_true", help="跳过 original 选项均衡重排")
    ap.add_argument("--report-out", default=None, help="将 JSON 报告写入指定文件")
    args = ap.parse_args()

    res = run_phase1(
        args.db,
        apply=bool(args.apply and not args.dry_run),
        rebuild_simhash=not args.skip_simhash,
        rebalance_original=not args.skip_rebalance,
    )
    out = json.dumps(res, ensure_ascii=False, indent=2)
    if args.report_out:
        with open(args.report_out, "w", encoding="utf-8") as f:
            f.write(out)
    print(out)


if __name__ == "__main__":
    main()
