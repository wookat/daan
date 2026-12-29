"""申论与收藏域（自 db.py 拆出）：题目/材料/答案/热点/笔记 + mat_fav/qfav。
经 `from . import db` 调 db.get_conn()：测试对 db.get_conn/db.DB_PATH 的 monkeypatch 依然生效。"""
import json
import re
import time

import app.db as db

__all__ = ["SHENLUN_SEG_TYPES", "_ensure_mat_favs", "_ensure_qfavs", "_ensure_shenlun_answers", "_ensure_sl_drafts", "_shenlun_issue_lines", "import_shenlun", "mat_fav_ids", "mat_fav_items", "mat_fav_set", "qfav_ids", "qfav_items", "qfav_set", "save_shenlun_answer", "search_shenlun", "search_shenlun_materials", "shenlun_answer_by_id", "shenlun_answer_history", "shenlun_filters", "shenlun_hotspots", "shenlun_material_type_counts", "shenlun_materials", "shenlun_materials_by_type", "shenlun_note_del", "shenlun_note_save", "shenlun_notes_list", "shenlun_paper_counts", "shenlun_paper_progress", "shenlun_paper_questions", "shenlun_qtype_counts", "shenlun_question", "shenlun_questions", "shenlun_recommend_materials", "shenlun_stats", "shenlun_year_counts", "sl_draft_get", "sl_draft_set"]


def import_shenlun(questions: list[dict], materials: list[dict], batch: str) -> dict:
    """申论数据导入：进待审（disabled=2），按内容去重。"""
    conn = db.get_conn()
    qn = mn = 0
    for q in questions or []:
        qt = (q.get("qtype") or "").split("(")[0].split("（")[0] or None
        cur = conn.execute(
            """INSERT OR IGNORE INTO shenlun_questions
               (exam_year, exam_region, paper, qtype, material, question, reference, notes, import_batch, disabled)
               VALUES (?,?,?,?,?,?,?,?,?,2)""",
            (q.get("exam_year"), q.get("exam_region"), q.get("paper"), qt,
             q.get("material"), q.get("question"), q.get("reference"), q.get("notes"), batch),
        )
        qn += cur.rowcount
    for m in materials or []:
        cur = conn.execute(
            """INSERT OR IGNORE INTO shenlun_materials
               (type, topic, content, source, import_batch, disabled)
               VALUES (?,?,?,?,?,2)""",
            (m.get("type"), m.get("topic"), m.get("content"), m.get("source"), batch),
        )
        mn += cur.rowcount
    conn.commit()
    conn.close()
    return {"questions": qn, "materials": mn, "batch": batch}


def _parse_json_safe(raw: str | None) -> dict | None:
    if not raw:
        return None
    try:
        v = json.loads(raw)
        return v if isinstance(v, dict) else None
    except Exception:
        return None


def _rubric_meta(rubric: dict | None) -> dict | None:
    if not rubric:
        return None
    return {
        "max_score": rubric.get("max_score"),
        "word_min": rubric.get("word_min") or 0,
        "word_max": rubric.get("word_max") or 0,
        "material_refs": rubric.get("material_refs") or [],
        "doc_type": rubric.get("doc_type") or "",
        "format_spec": rubric.get("format_spec") or {},
        "topic_tags": rubric.get("topic_tags") or [],
        "points_count": len(rubric.get("points") or []),
    }


def shenlun_questions(qtype: str | None = None, year: int | None = None, region: str | None = None, limit: int = 20, offset: int = 0, paper: str | None = None) -> dict:
    conn = db.get_conn()
    where = ["(disabled IS NULL OR disabled=0)"]
    args: list = []
    if paper:
        where.append("paper=?")
        args.append(paper)
    if qtype:
        where.append("qtype LIKE ? || '%'")
        args.append(qtype)
    if year:
        where.append("exam_year=?")
        args.append(year)
    if region:
        where.append("exam_region=?")
        args.append(region)
    rows = conn.execute(
        f"""SELECT id, exam_year, exam_region, paper, qtype, question,
                   LENGTH(material) material_len, rubric_json
            FROM shenlun_questions WHERE {' AND '.join(where)}
            ORDER BY exam_year DESC, id LIMIT ? OFFSET ?""",
        (*args, min(max(limit, 0), 50), offset),
    ).fetchall()
    total = conn.execute(
        f"SELECT COUNT(*) FROM shenlun_questions WHERE {' AND '.join(where)}", args
    ).fetchone()[0]
    conn.close()
    items = []
    for r in rows:
        d = dict(r)
        d["rubric_meta"] = _rubric_meta(_parse_json_safe(d.get("rubric_json")))
        items.append(d)
    return {"items": items, "total": total}


def search_shenlun(q: str, limit: int = 5) -> list[dict]:
    conn = db.get_conn()
    rows = conn.execute(
        """SELECT id, exam_year, exam_region, paper, qtype, question
            FROM shenlun_questions
            WHERE (disabled IS NULL OR disabled=0)
              AND (question LIKE '%' || ? || '%' OR paper LIKE '%' || ? || '%')
            ORDER BY exam_year DESC, id LIMIT ?""",
        (q, q, min(max(limit, 1), 10)),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def search_shenlun_materials(q: str, limit: int = 5) -> list[dict]:
    conn = db.get_conn()
    rows = conn.execute(
        """SELECT id, type, topic, content, source
            FROM shenlun_materials
            WHERE (disabled IS NULL OR disabled=0)
              AND (topic LIKE '%' || ? || '%' OR content LIKE '%' || ? || '%' OR source LIKE '%' || ? || '%')
            ORDER BY id LIMIT ?""",
        (q, q, q, min(max(limit, 1), 10)),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def shenlun_filters() -> dict:
    conn = db.get_conn()
    years = [r[0] for r in conn.execute(
        "SELECT DISTINCT exam_year FROM shenlun_questions WHERE (disabled IS NULL OR disabled=0) AND exam_year IS NOT NULL ORDER BY exam_year DESC")]
    regions = [r[0] for r in conn.execute(
        "SELECT exam_region FROM shenlun_questions WHERE (disabled IS NULL OR disabled=0) AND exam_region IS NOT NULL "
        "GROUP BY exam_region ORDER BY COUNT(*) DESC")]
    conn.close()
    return {"years": years, "regions": regions}


def shenlun_year_counts() -> list[tuple[int, int]]:
    conn = db.get_conn()
    rows = conn.execute(
        """SELECT exam_year, COUNT(*) n FROM shenlun_questions
           WHERE (disabled IS NULL OR disabled=0) AND exam_year IS NOT NULL
           GROUP BY exam_year ORDER BY exam_year DESC"""
    ).fetchall()
    conn.close()
    return [(r["exam_year"], r["n"]) for r in rows]


def shenlun_qtype_counts() -> list[tuple[str, int]]:
    conn = db.get_conn()
    rows = conn.execute(
        """SELECT qtype, COUNT(*) n FROM shenlun_questions
           WHERE (disabled IS NULL OR disabled=0) AND qtype IS NOT NULL AND qtype != ''
           GROUP BY qtype ORDER BY n DESC"""
    ).fetchall()
    conn.close()
    return [(r["qtype"], r["n"]) for r in rows]


def shenlun_paper_counts() -> list[tuple[str, int | None, str | None, int]]:
    conn = db.get_conn()
    rows = conn.execute(
        """SELECT paper, MAX(exam_year) y, MAX(exam_region) rg, COUNT(*) n
           FROM shenlun_questions
           WHERE (disabled IS NULL OR disabled=0) AND paper IS NOT NULL AND paper != ''
           GROUP BY paper ORDER BY y DESC, paper"""
    ).fetchall()
    conn.close()
    return [(r["paper"], r["y"], r["rg"], r["n"]) for r in rows]


def shenlun_paper_questions(paper: str) -> list[dict]:
    conn = db.get_conn()
    rows = conn.execute(
        """SELECT id, exam_year, exam_region, paper, qtype, material, question, reference, rubric_json
           FROM shenlun_questions
           WHERE (disabled IS NULL OR disabled=0) AND paper=? ORDER BY id""",
        (paper,),
    ).fetchall()
    conn.close()
    items = []
    for r in rows:
        d = dict(r)
        d["rubric_meta"] = _rubric_meta(_parse_json_safe(d.get("rubric_json")))
        items.append(d)
    return items


def _ensure_shenlun_answers(conn):
    if db._is_ensured(conn, "shenlun_answers_v2"):
        return
    conn.execute(
        """CREATE TABLE IF NOT EXISTS shenlun_answers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid TEXT NOT NULL,
            qid INTEGER NOT NULL,
            answer TEXT NOT NULL,
            result TEXT,
            created_at REAL NOT NULL,
            score REAL,
            max_score REAL,
            hit_rate REAL,
            band TEXT,
            report_json TEXT,
            mode TEXT DEFAULT 'standard',
            parent_id INTEGER
        )"""
    )
    for col, ddl in (
        ("score", "REAL"),
        ("max_score", "REAL"),
        ("hit_rate", "REAL"),
        ("band", "TEXT"),
        ("report_json", "TEXT"),
        ("mode", "TEXT DEFAULT 'standard'"),
        ("parent_id", "INTEGER"),
    ):
        db.add_column_if_missing(conn, "shenlun_answers", col, ddl)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sa_uid ON shenlun_answers(uid, qid, id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sa_uid_created ON shenlun_answers(uid, created_at DESC)")
    db._mark_ensured(conn, "shenlun_answers")
    db._mark_ensured(conn, "shenlun_answers_v2")


def _ensure_mat_favs(conn):
    if db._is_ensured(conn, "shenlun_mat_favs"):
        return
    conn.execute(
        """CREATE TABLE IF NOT EXISTS shenlun_mat_favs (
            uid TEXT NOT NULL,
            mid INTEGER NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (uid, mid)
        )"""
    )
    db._mark_ensured(conn, "shenlun_mat_favs")


def mat_fav_ids(uid: str) -> list[int]:
    conn = db.get_conn()
    _ensure_mat_favs(conn)
    ids = [r[0] for r in conn.execute(
        "SELECT mid FROM shenlun_mat_favs WHERE uid=? ORDER BY created_at DESC", (uid,))]
    conn.close()
    return ids


def mat_fav_set(uid: str, mid: int, on: bool):
    conn = db.get_conn()
    _ensure_mat_favs(conn)
    if on:
        conn.execute(
            "INSERT OR IGNORE INTO shenlun_mat_favs (uid, mid, created_at) VALUES (?,?,?)",
            (uid, mid, time.time()))
    else:
        conn.execute("DELETE FROM shenlun_mat_favs WHERE uid=? AND mid=?", (uid, mid))
    conn.commit()
    conn.close()


def mat_fav_items(uid: str) -> list[dict]:
    conn = db.get_conn()
    _ensure_mat_favs(conn)
    rows = conn.execute(
        """SELECT m.* FROM shenlun_mat_favs f
           JOIN shenlun_materials m ON m.id=f.mid AND (m.disabled IS NULL OR m.disabled=0)
           WHERE f.uid=? ORDER BY f.created_at DESC LIMIT 200""",
        (uid,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def _ensure_qfavs(conn):
    if db._is_ensured(conn, "shenlun_qfavs"):
        return
    conn.execute(
        """CREATE TABLE IF NOT EXISTS shenlun_qfavs (
            uid TEXT NOT NULL,
            qid INTEGER NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (uid, qid)
        )"""
    )
    db._mark_ensured(conn, "shenlun_qfavs")


def qfav_ids(uid: str) -> list[int]:
    conn = db.get_conn()
    _ensure_qfavs(conn)
    ids = [r[0] for r in conn.execute(
        "SELECT qid FROM shenlun_qfavs WHERE uid=? ORDER BY created_at DESC", (uid,))]
    conn.close()
    return ids


def qfav_set(uid: str, qid: int, on: bool):
    conn = db.get_conn()
    _ensure_qfavs(conn)
    if on:
        conn.execute(
            "INSERT OR IGNORE INTO shenlun_qfavs (uid, qid, created_at) VALUES (?,?,?)",
            (uid, qid, time.time()))
    else:
        conn.execute("DELETE FROM shenlun_qfavs WHERE uid=? AND qid=?", (uid, qid))
    conn.commit()
    conn.close()


def qfav_items(uid: str) -> list[dict]:
    conn = db.get_conn()
    _ensure_qfavs(conn)
    rows = conn.execute(
        """SELECT q.id, q.qtype, q.paper, q.exam_year, q.exam_region, q.question
           FROM shenlun_qfavs f
           JOIN shenlun_questions q ON q.id=f.qid AND (q.disabled IS NULL OR q.disabled=0)
           WHERE f.uid=? ORDER BY f.created_at DESC LIMIT 200""",
        (uid,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def _ensure_sl_drafts(conn):
    if db._is_ensured(conn, "shenlun_drafts"):
        return
    conn.execute(
        """CREATE TABLE IF NOT EXISTS shenlun_drafts (
            uid TEXT NOT NULL,
            qid INTEGER NOT NULL,
            content TEXT NOT NULL,
            updated_at REAL NOT NULL,
            PRIMARY KEY (uid, qid)
        )"""
    )
    db._mark_ensured(conn, "shenlun_drafts")


def sl_draft_get(uid: str, qid: int) -> dict:
    conn = db.get_conn()
    _ensure_sl_drafts(conn)
    row = conn.execute(
        "SELECT content, updated_at FROM shenlun_drafts WHERE uid=? AND qid=?", (uid, qid)
    ).fetchone()
    conn.close()
    return {"content": row[0], "updated_at": row[1]} if row else {"content": "", "updated_at": 0}


def sl_draft_set(uid: str, qid: int, content: str):
    conn = db.get_conn()
    _ensure_sl_drafts(conn)
    if content:
        conn.execute(
            "INSERT INTO shenlun_drafts (uid, qid, content, updated_at) VALUES (?,?,?,?) "
            "ON CONFLICT(uid, qid) DO UPDATE SET content=excluded.content, updated_at=excluded.updated_at",
            (uid, qid, content, time.time()))
    else:
        conn.execute("DELETE FROM shenlun_drafts WHERE uid=? AND qid=?", (uid, qid))
    conn.commit()
    conn.close()


def save_shenlun_answer(
    uid: str,
    qid: int,
    answer: str,
    result: str,
    *,
    score: float | None = None,
    max_score: float | None = None,
    hit_rate: float | None = None,
    band: str | None = None,
    report: dict | None = None,
    mode: str = "standard",
    parent_id: int | None = None,
) -> int:
    conn = db.get_conn()
    _ensure_shenlun_answers(conn)
    # 降级纯文本评语不落假分，避免污染 shenlun_stats 趋势与 paper_summary 整卷估分
    if isinstance(report, dict) and report.get("fallback_raw"):
        score = None
        max_score = None
        hit_rate = None
        band = None
    rep_json = json.dumps(report, ensure_ascii=False) if isinstance(report, dict) else None
    cur = conn.execute(
        """INSERT INTO shenlun_answers
           (uid, qid, answer, result, created_at, score, max_score, hit_rate, band, report_json, mode, parent_id)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (uid, qid, answer, result, time.time(), score, max_score, hit_rate, band, rep_json, mode or "standard", parent_id),
    )
    conn.commit()
    rid = cur.lastrowid
    conn.close()
    return rid


def shenlun_answer_by_id(uid: str, aid: int) -> dict | None:
    conn = db.get_conn()
    _ensure_shenlun_answers(conn)
    row = conn.execute(
        """SELECT id, uid, qid, answer, result, created_at, score, max_score, hit_rate, band, report_json, mode, parent_id
           FROM shenlun_answers WHERE id=? AND uid=?""",
        (aid, uid),
    ).fetchone()
    conn.close()
    if not row:
        return None
    d = dict(row)
    d["report"] = _parse_json_safe(d.pop("report_json", None))
    return d


def shenlun_answer_history(uid: str, qid: int | None = None, limit: int = 20) -> list[dict]:
    conn = db.get_conn()
    _ensure_shenlun_answers(conn)
    where = "a.uid=?"
    args: list = [uid]
    if qid is not None:
        where += " AND a.qid=?"
        args.append(qid)
    rows = conn.execute(
        f"""SELECT a.id, a.qid, a.answer, a.result, a.created_at,
                   a.score, a.max_score, a.hit_rate, a.band, a.report_json, a.mode, a.parent_id,
                   q.qtype, q.question, q.paper
            FROM shenlun_answers a LEFT JOIN shenlun_questions q ON q.id=a.qid
            WHERE {where} ORDER BY a.id DESC LIMIT ?""",
        (*args, min(max(limit, 0), 50)),
    ).fetchall()
    conn.close()
    out = []
    for r in rows:
        d = dict(r)
        d["report"] = _parse_json_safe(d.pop("report_json", None))
        out.append(d)
    return out


def _shenlun_issue_lines(result: str, section: str, limit: int = 3) -> list[str]:
    m = re.search(rf"【{section}】(.*?)(?=【|$)", result or "", re.DOTALL)
    if not m:
        return []
    lines = []
    for ln in m.group(1).splitlines():
        ln = re.sub(r"^[\s\-•·*\d．．.、)）]+", "", ln).strip()
        if 4 <= len(ln) <= 60:
            lines.append(ln)
    return lines[:limit]


def shenlun_stats(uid: str) -> dict:
    conn = db.get_conn()
    _ensure_shenlun_answers(conn)
    total, last = conn.execute(
        "SELECT COUNT(*), MAX(created_at) FROM shenlun_answers WHERE uid=?", (uid,)
    ).fetchone()
    by_type = []
    for r in conn.execute(
        """SELECT q.qtype, COUNT(*) n,
                  SUM(CASE WHEN a.score IS NOT NULL AND a.max_score > 0 THEN 1 ELSE 0 END) graded_n,
                  AVG(CASE WHEN a.score IS NOT NULL AND a.max_score > 0 THEN a.score END) avg_score,
                  AVG(CASE WHEN a.score IS NOT NULL AND a.max_score > 0 THEN a.score * 100.0 / a.max_score END) avg_pct,
                  AVG(CASE WHEN a.score IS NOT NULL AND a.max_score > 0 AND a.hit_rate IS NOT NULL THEN a.hit_rate END) avg_hit_rate
           FROM shenlun_answers a
           LEFT JOIN shenlun_questions q ON q.id=a.qid
           WHERE a.uid=? GROUP BY q.qtype ORDER BY COUNT(*) DESC""",
        (uid,),
    ):
        item = {"qtype": r[0] or "其他", "n": r[1]}
        if r[2]:
            item["graded_n"] = r[2]
            item["avg_score"] = round(float(r[3]), 1)
            item["avg_pct"] = round(float(r[4]), 1)
            if r[5] is not None:
                item["avg_hit_rate"] = round(float(r[5]) * 100, 1)
        by_type.append(item)

    scored_rows = conn.execute(
        """SELECT a.id, a.qid, a.score, a.max_score, a.band, a.created_at, a.parent_id, q.qtype
           FROM shenlun_answers a LEFT JOIN shenlun_questions q ON q.id=a.qid
           WHERE a.uid=? AND a.score IS NOT NULL AND a.max_score > 0
           ORDER BY a.id DESC LIMIT 12""",
        (uid,),
    ).fetchall()
    trend = [
        {
            "id": r[0], "qid": r[1], "score": round(float(r[2]), 1), "max_score": round(float(r[3]), 1),
            "pct": round(float(r[2]) * 100.0 / float(r[3]), 1), "band": r[4],
            "created_at": r[5], "qtype": r[7] or "申论",
        }
        for r in reversed(scored_rows)
    ]
    avg_pct = round(sum(t["pct"] for t in trend) / len(trend), 1) if trend else None

    gains = conn.execute(
        """SELECT c.score - p.score
           FROM shenlun_answers c
           JOIN shenlun_answers p ON p.id = c.parent_id AND p.uid = c.uid
           WHERE c.uid=? AND c.score IS NOT NULL AND c.max_score > 0
             AND p.score IS NOT NULL AND p.max_score > 0""",
        (uid,),
    ).fetchall()
    rewrite_gain = round(sum(float(g[0]) for g in gains) / len(gains), 1) if gains else None

    issues = []
    for (res, rep_raw, qtype) in conn.execute(
        """SELECT a.result, a.report_json, q.qtype FROM shenlun_answers a
           LEFT JOIN shenlun_questions q ON q.id=a.qid
           WHERE a.uid=? AND (a.result IS NOT NULL OR a.report_json IS NOT NULL)
           ORDER BY a.id DESC LIMIT 10""",
        (uid,),
    ):
        rep = _parse_json_safe(rep_raw)
        if rep:
            for p in (rep.get("point_hits") or []):
                if p.get("status") == "miss":
                    txt = (p.get("summary") or p.get("category") or "").strip()
                    if txt:
                        issues.append({"qtype": qtype or "申论", "kind": "遗漏要点", "text": txt[:60]})
                        if len(issues) >= 8:
                            break
            for fix in (rep.get("top_fixes") or [])[:2]:
                if len(issues) >= 8:
                    break
                txt = str(fix).strip()
                if txt:
                    issues.append({"qtype": qtype or "申论", "kind": "提升建议", "text": txt[:60]})
        else:
            for sec in ("遗漏要点", "提升建议"):
                for ln in _shenlun_issue_lines(res, sec, 2):
                    issues.append({"qtype": qtype or "申论", "kind": sec, "text": ln})
        if len(issues) >= 8:
            break
    conn.close()
    return {
        "total": total,
        "last_at": last,
        "by_type": by_type,
        "issues": issues[:8],
        "avg_pct": avg_pct,
        "trend": trend,
        "rewrite_gain": rewrite_gain,
    }


def shenlun_question(qid: int) -> dict | None:
    conn = db.get_conn()
    r = conn.execute(
        "SELECT * FROM shenlun_questions WHERE id=? AND (disabled IS NULL OR disabled=0)", (qid,)
    ).fetchone()
    conn.close()
    if not r:
        return None
    d = dict(r)
    rubric = _parse_json_safe(d.get("rubric_json"))
    d["rubric"] = rubric
    d["rubric_meta"] = _rubric_meta(rubric)
    return d


def shenlun_paper_progress(uid: str, paper: str) -> dict:
    """套卷进度与模拟估分汇总：返回该卷全部题目的最新有效作答得分与整卷总分（自动忽略未计分 fallback_raw 记录）。"""
    conn = db.get_conn()
    _ensure_shenlun_answers(conn)
    qs = conn.execute(
        """SELECT id, qtype, question, rubric_json FROM shenlun_questions
           WHERE (disabled IS NULL OR disabled=0) AND paper=? ORDER BY id""",
        (paper,),
    ).fetchall()
    qids = [r["id"] for r in qs]
    latest_by_qid: dict[int, dict] = {}
    last_at_by_qid: dict[int, float] = {}
    attempts_by_qid: dict[int, int] = {}
    if qids and uid:
        ph = ",".join("?" for _ in qids)
        for row in conn.execute(
            f"""SELECT id, qid, score, max_score, hit_rate, band, created_at
                FROM shenlun_answers WHERE uid=? AND qid IN ({ph}) ORDER BY id DESC""",
            (uid, *qids),
        ):
            qid = row["qid"]
            attempts_by_qid[qid] = attempts_by_qid.get(qid, 0) + 1
            if qid not in last_at_by_qid:
                last_at_by_qid[qid] = row["created_at"]
            if (
                qid not in latest_by_qid
                and row["score"] is not None
                and row["max_score"] is not None
                and float(row["max_score"]) > 0
            ):
                latest_by_qid[qid] = dict(row)
    conn.close()
    items = []
    paper_max = 0.0
    earned_sum = 0.0
    graded_max = 0.0
    done_n = 0
    for q in qs:
        rubric = _parse_json_safe(q["rubric_json"])
        m_score = float(rubric["max_score"]) if rubric and rubric.get("max_score") else 0.0
        if not m_score:
            m = re.findall(r"(\d+)\s*分", q["question"] or "")
            m_score = float(m[-1]) if m else (40.0 if "大作文" in (q["qtype"] or "") else 20.0)
        paper_max += m_score
        lat = latest_by_qid.get(q["id"])
        sc = (
            float(lat["score"])
            if lat and lat.get("score") is not None and float(lat.get("max_score") or 0) > 0
            else None
        )
        if sc is not None:
            done_n += 1
            earned_sum += sc
            graded_max += float(lat.get("max_score") or m_score)
        items.append({
            "qid": q["id"],
            "qtype": q["qtype"] or "申论",
            "max_score": m_score,
            "score": round(sc, 1) if sc is not None else None,
            "band": lat.get("band") if lat else None,
            "attempts": attempts_by_qid.get(q["id"], 0),
            "last_at": lat.get("created_at") if lat else last_at_by_qid.get(q["id"]),
        })
    est_total = round(earned_sum * (paper_max / graded_max), 1) if graded_max > 0 and paper_max > 0 else None
    return {
        "paper": paper,
        "total_questions": len(qs),
        "done_questions": done_n,
        "paper_max": round(paper_max, 1),
        "earned_score": round(earned_sum, 1),
        "graded_max": round(graded_max, 1),
        "estimated_total": est_total,
        "items": items,
    }


_KW_SPLIT_RE = re.compile(r"[，,、；;。！？!?\s·—–\-/：:（）()“”\"「」《》的与和及中在对关于围绕以把将]+")


def _split_material_keywords(raw_kws: list[str]) -> list[str]:
    """将过长关键词拆为 2~6 字核心词，用于精确命中不足时的二次召回。"""
    seen = set(raw_kws)
    out: list[str] = []

    def _add(tok: str) -> None:
        t = tok.strip()
        if 2 <= len(t) <= 6 and t not in seen:
            seen.add(t)
            out.append(t)

    for kw in raw_kws:
        parts = [p.strip() for p in _KW_SPLIT_RE.split(kw) if len(p.strip()) >= 2]
        for p in parts:
            if len(p) <= 6:
                _add(p)
            else:
                # 过长短语拆 4 字与 2 字核心片断（覆盖如“推进基层治理现代化” -> “基层治理”“基层”“治理”）
                for step in (4, 2):
                    for i in range(0, len(p) - step + 1, 2):
                        _add(p[i : i + step])
                _add(p[-4:])
                _add(p[-2:])
        if len(out) >= 12:
            break
    return out[:12]


def _pick_materials_with_backfill(
    items: list[dict],
    limit: int,
    *,
    mark_fallback: bool = False,
) -> list[dict]:
    """第一轮按类型限流（同类型 ≤2）保障多样性，条数不足时第二轮放宽补齐至 limit。"""
    out: list[dict] = []
    picked_ids: set[int] = set()
    seen_types: dict[str, int] = {}
    for d in items:
        t = d.get("type") or ""
        if seen_types.get(t, 0) >= 2 and len(items) > limit:
            continue
        seen_types[t] = seen_types.get(t, 0) + 1
        item = {**d, "fallback": True} if mark_fallback else dict(d)
        out.append(item)
        picked_ids.add(d["id"])
        if len(out) >= limit:
            return out
    if len(out) < limit:
        for d in items:
            if d["id"] in picked_ids:
                continue
            item = {**d, "fallback": True} if mark_fallback else dict(d)
            out.append(item)
            picked_ids.add(d["id"])
            if len(out) >= limit:
                break
    return out


def shenlun_recommend_materials(keywords: list[str], limit: int = 4) -> list[dict]:
    """根据主题词/关键词从站内申论素材库匹配最相关金句、角度、案例。
    支持：1) 过长关键词自动拆词重试；2) 类型限流不足时二轮放宽补齐；3) 无命中时通用高频素材兜底（带 fallback=True）。"""
    if limit <= 0:
        return []
    raw_kws = [k.strip() for k in (keywords or []) if k and len(k.strip()) >= 2][:6]
    conn = db.get_conn()
    try:
        rows_by_id: dict[int, dict] = {}
        if raw_kws:
            clauses = ["(topic LIKE '%' || ? || '%' OR content LIKE '%' || ? || '%')" for _ in raw_kws]
            args: list = []
            for kw in raw_kws:
                args.extend([kw, kw])
            for r in conn.execute(
                f"""SELECT id, type, topic, content, source FROM shenlun_materials
                    WHERE (disabled IS NULL OR disabled=0) AND ({' OR '.join(clauses)})
                    LIMIT 60""",
                args,
            ):
                d = dict(r)
                rows_by_id[d["id"]] = d

        split_kws: list[str] = []
        if raw_kws and len(rows_by_id) < limit:
            split_kws = _split_material_keywords(raw_kws)
            if split_kws:
                clauses2 = ["(topic LIKE '%' || ? || '%' OR content LIKE '%' || ? || '%')" for _ in split_kws]
                args2: list = []
                for kw in split_kws:
                    args2.extend([kw, kw])
                for r in conn.execute(
                    f"""SELECT id, type, topic, content, source FROM shenlun_materials
                        WHERE (disabled IS NULL OR disabled=0) AND ({' OR '.join(clauses2)})
                        LIMIT 60""",
                    args2,
                ):
                    d = dict(r)
                    rows_by_id.setdefault(d["id"], d)

        if rows_by_id:
            scored: list[tuple[int, dict]] = []
            type_bonus = {"金句": 3, "角度": 2, "内涵": 2, "案例": 2, "政策理论": 1}
            for d in rows_by_id.values():
                hay_topic = d.get("topic") or ""
                hay_body = d.get("content") or ""
                sc = type_bonus.get(d.get("type") or "", 0)
                for kw in raw_kws:
                    if kw in hay_topic:
                        sc += 6
                    elif kw in hay_body:
                        sc += 2
                for kw in split_kws:
                    if kw in hay_topic:
                        sc += 4
                    elif kw in hay_body:
                        sc += 1
                scored.append((sc, d))
            scored.sort(key=lambda x: (-x[0], x[1]["id"]))
            return _pick_materials_with_backfill([d for _, d in scored], limit, mark_fallback=False)

        # 依然为空：按通用高频素材兜底返回（标记 fallback=True）
        fb_rows = conn.execute(
            """SELECT m.id, m.type, m.topic, m.content, m.source
               FROM shenlun_materials m
               WHERE (m.disabled IS NULL OR m.disabled=0)
               ORDER BY
                 CASE m.type
                   WHEN '金句' THEN 0
                   WHEN '角度' THEN 1
                   WHEN '内涵' THEN 2
                   WHEN '案例' THEN 3
                   WHEN '政策理论' THEN 4
                   ELSE 5
                 END,
                 (SELECT COUNT(*) FROM shenlun_materials m2
                  WHERE (m2.disabled IS NULL OR m2.disabled=0) AND m2.topic = m.topic) DESC,
                 m.id ASC
               LIMIT ?""",
            (max(limit * 3, 12),),
        ).fetchall()
        if not fb_rows:
            return []
        return _pick_materials_with_backfill([dict(r) for r in fb_rows], limit, mark_fallback=True)
    finally:
        conn.close()


def shenlun_material_type_counts() -> list[tuple[str, int]]:
    conn = db.get_conn()
    rows = conn.execute(
        """SELECT type, COUNT(*) n FROM shenlun_materials
           WHERE (disabled IS NULL OR disabled=0) AND type IS NOT NULL AND type<>''
           GROUP BY type ORDER BY n DESC"""
    ).fetchall()
    conn.close()
    return [(r["type"], r["n"]) for r in rows]


def shenlun_materials(topic: str | None = None, mtype: str | None = None, limit: int = 20, offset: int = 0,
                      mid: int | None = None) -> list[dict]:
    conn = db.get_conn()
    where = ["(disabled IS NULL OR disabled=0)"]
    args: list = []
    if mid is not None:
        where.append("id=?")
        args.append(mid)
    if topic:
        where.append("topic=?")
        args.append(topic)
    if mtype:
        where.append("type=?")
        args.append(mtype)
    rows = conn.execute(
        f"SELECT * FROM shenlun_materials WHERE {' AND '.join(where)} ORDER BY id LIMIT ? OFFSET ?",
        (*args, min(max(limit, 0), 50), offset),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def shenlun_materials_by_type(mtype: str) -> list[dict]:
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT id, type, topic, content, source FROM shenlun_materials"
        " WHERE (disabled IS NULL OR disabled=0) AND type=? ORDER BY id",
        (mtype,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


SHENLUN_SEG_TYPES = ("内涵", "角度", "金句")


def shenlun_hotspots(limit: int = 30, offset: int = 0) -> dict:
    """热点素材三段式聚合：按 topic 分组，组内按 内涵/角度/金句 分桶，其余类型进 others。

    三段式素材经 /api/shenlun/import 以 type∈{内涵,角度,金句}+topic=热点名 灌入；
    老数据（金句/案例/政策理论/范文等类型）仍归 others，不丢可见性。"""
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT id, type, topic, content, source FROM shenlun_materials"
        " WHERE (disabled IS NULL OR disabled=0) AND topic IS NOT NULL AND TRIM(topic)<>''"
        " ORDER BY topic, id"
    ).fetchall()
    conn.close()
    topics: dict[str, dict] = {}
    for r in rows:
        m = dict(r)
        g = topics.setdefault(
            m["topic"],
            {"topic": m["topic"], "segs": {k: [] for k in SHENLUN_SEG_TYPES}, "others": []},
        )
        item = {"id": m["id"], "type": m["type"], "content": m["content"], "source": m["source"]}
        seg = g["segs"].get(m["type"])
        (seg if seg is not None else g["others"]).append(item)
    ordered = sorted(
        topics.values(),
        key=lambda g: (-sum(len(g["segs"][k]) for k in SHENLUN_SEG_TYPES), -len(g["others"]), g["topic"]),
    )
    off = max(int(offset), 0)
    return {"total": len(ordered), "items": ordered[off: off + min(max(int(limit), 0), 50)]}


def shenlun_notes_list(uid: str) -> list[dict]:
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT id, topic, title, content, created_at, updated_at FROM shenlun_notes"
        " WHERE uid=? ORDER BY updated_at DESC LIMIT 200",
        (uid,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def shenlun_note_save(uid: str, nid: int | None, topic: str, title: str, content: str) -> dict:
    conn = db.get_conn()
    now = time.time()
    if nid:
        cur = conn.execute(
            "UPDATE shenlun_notes SET topic=?, title=?, content=?, updated_at=? WHERE id=? AND uid=?",
            (topic, title, content, now, nid, uid),
        )
        conn.commit()
        conn.close()
        return {"id": nid, "updated": bool(cur.rowcount)}
    dup = conn.execute(
        "SELECT id FROM shenlun_notes WHERE uid=? AND COALESCE(title,'')=? AND content=? ORDER BY id DESC LIMIT 1",
        (uid, title or "", content),
    ).fetchone()
    if dup:
        existing_id = dup[0]
        conn.execute(
            "UPDATE shenlun_notes SET updated_at=?, topic=CASE WHEN ?!='' THEN ? ELSE topic END WHERE id=? AND uid=?",
            (now, topic, topic, existing_id, uid),
        )
        conn.commit()
        conn.close()
        return {"id": existing_id, "updated": True, "duplicated": True}
    cur = conn.execute(
        "INSERT INTO shenlun_notes(uid, topic, title, content, created_at, updated_at)"
        " VALUES(?,?,?,?,?,?)",
        (uid, topic, title, content, now, now),
    )
    nid_new = cur.lastrowid
    conn.commit()
    conn.close()
    return {"id": nid_new, "updated": True, "duplicated": False}


def shenlun_note_del(uid: str, nid: int) -> bool:
    conn = db.get_conn()
    cur = conn.execute("DELETE FROM shenlun_notes WHERE id=? AND uid=?", (nid, uid))
    conn.commit()
    conn.close()
    return bool(cur.rowcount)
