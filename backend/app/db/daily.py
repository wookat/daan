"""py 拆分之 daily 域：按职责抽出，跨模块调用经 db.<name>()（保 get_conn monkeypatch）。"""
import hashlib
import json
import re
import time
from datetime import date, timedelta

import app.db as db

__all__ = ["_daily_pool", "_ensure_daily_set", "_ensure_shizheng_daily", "daily_archive_day", "daily_set_board", "daily_set_ids", "daily_set_questions", "daily_set_stats", "daily_set_submit", "shizheng_count", "shizheng_daily", "shizheng_daily_status", "shizheng_daily_submit"]


def _ym_months(raw: str | None) -> int | None:
    m = re.match(r"^(\d{4})-(\d{2})", str(raw or "").strip())
    if not m:
        return None
    return int(m.group(1)) * 12 + int(m.group(2))


def shizheng_daily(day: str, n: int = 10, month: str | None = None) -> list[dict]:
    """按日期取每日一组时政题：
    - 未来日期钳制为今日（东八区）；
    - 支持可选 month（YYYY-MM）筛选；
    - 采用 md5(f"{day}:{qid}") 确定性排序 + 近期月份适度加权 + 同 topic_id 每专题最多 1 题去重（不足 n 题二轮补齐）。
    """
    today = db.cn_day()
    day = (day or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) or day > today:
        day = today
    m_filter = (month or "").strip()
    if m_filter and not re.fullmatch(r"\d{4}-\d{2}", m_filter):
        m_filter = ""

    conn = db.get_conn()
    has_topic = "topic_id" in db.table_cols(conn, "shizheng_questions")
    if m_filter:
        rows = conn.execute(
            "SELECT * FROM shizheng_questions WHERE date LIKE ? || '%' ORDER BY id",
            (m_filter,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM shizheng_questions ORDER BY id").fetchall()
    conn.close()
    if not rows:
        return []

    ym_vals = [_ym_months(r["date"]) for r in rows]
    max_ym = max((v for v in ym_vals if v is not None), default=None)

    def _rank_key(r) -> tuple[float, int]:
        qid = r["id"]
        h = int(hashlib.md5(f"{day}:{qid}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
        penalty = 0.0
        if not m_filter and max_ym is not None:
            ym = _ym_months(r["date"])
            months_ago = max(0, max_ym - ym) if ym is not None else 6
            penalty = min(months_ago, 12) * 0.04
        return (h + penalty, qid)

    ordered = sorted(rows, key=_rank_key)
    picked = []
    overflow = []
    seen_topics: set[str] = set()
    for r in ordered:
        tid = (r["topic_id"] if has_topic else None) or ""
        tid = str(tid).strip()
        if tid:
            if tid in seen_topics:
                overflow.append(r)
                continue
            seen_topics.add(tid)
        picked.append(r)
        if len(picked) >= n:
            break
    if len(picked) < n and overflow:
        picked.extend(overflow[: n - len(picked)])

    items = []
    for r in picked:
        try:
            options = json.loads(r["options"] or "{}")
        except json.JSONDecodeError:
            options = {}
        items.append({
            "id": r["id"],
            "date": r["date"],
            "topic_id": r["topic_id"] if has_topic else None,
            "topic": r["topic"] if has_topic else None,
            "question": r["question"],
            "options": options,
            "answer": r["answer"],
            "explanation": r["explanation"],
            "source_note": r["source_note"],
            "module": "时政",
            "question_type": "单选",
        })
    return items


def shizheng_count(month: str | None = None) -> int:
    conn = db.get_conn()
    m_filter = (month or "").strip()
    if m_filter and re.fullmatch(r"\d{4}-\d{2}", m_filter):
        n = conn.execute(
            "SELECT COUNT(*) FROM shizheng_questions WHERE date LIKE ? || '%'",
            (m_filter,),
        ).fetchone()[0]
    else:
        n = conn.execute("SELECT COUNT(*) FROM shizheng_questions").fetchone()[0]
    conn.close()
    return n


def _ensure_shizheng_daily(conn):
    if db._is_ensured(conn, "shizheng_daily_entries"):
        return
    conn.execute(
        """CREATE TABLE IF NOT EXISTS shizheng_daily_entries (
            day TEXT NOT NULL,
            uid TEXT NOT NULL,
            right INTEGER DEFAULT 0,
            total INTEGER DEFAULT 0,
            picks_json TEXT,
            secs_json TEXT,
            created_at REAL,
            PRIMARY KEY (day, uid)
        )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sde_uid_day ON shizheng_daily_entries(uid, day)")
    db._mark_ensured(conn, "shizheng_daily_entries")


def _norm_shizheng_picks(raw) -> dict | list:
    """支持按 question_id 映射 {[qid]: picked}，同时兼容旧数组格式。"""
    if isinstance(raw, dict):
        out: dict[str, str] = {}
        for k, v in list(raw.items())[:50]:
            ks = str(k).strip()[:32]
            if ks:
                out[ks] = db.normalize_answer(v) or str(v or "").strip().upper()[:8]
        return out
    if isinstance(raw, list):
        return [db.normalize_answer(v) or str(v or "").strip().upper()[:8] for v in raw[:50]]
    return {}


def _norm_shizheng_secs(raw) -> dict | list | float | int:
    if isinstance(raw, dict):
        out: dict[str, int] = {}
        for k, v in list(raw.items())[:50]:
            try:
                out[str(k).strip()[:32]] = max(0, min(int(v or 0), 86400))
            except (TypeError, ValueError):
                continue
        return out
    if isinstance(raw, list):
        out_l: list[int] = []
        for v in raw[:50]:
            try:
                out_l.append(max(0, min(int(v or 0), 86400)))
            except (TypeError, ValueError):
                out_l.append(0)
        return out_l
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return max(0, min(int(raw), 86400))
    return {}


def shizheng_daily_submit(
    uid: str,
    day: str,
    right: int,
    total: int,
    picks=None,
    secs=None,
) -> dict:
    today = db.cn_day()
    day = (day or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) or day > today:
        day = today
    picks_norm = _norm_shizheng_picks(picks)
    secs_norm = _norm_shizheng_secs(secs)
    right_i = max(0, min(int(right or 0), 50))
    total_i = max(0, min(int(total or 0), 50))
    if total_i:
        right_i = min(right_i, total_i)
    conn = db.get_conn()
    _ensure_shizheng_daily(conn)
    conn.execute(
        """INSERT INTO shizheng_daily_entries (day, uid, right, total, picks_json, secs_json, created_at)
           VALUES (?,?,?,?,?,?,?)
           ON CONFLICT(day, uid) DO UPDATE SET
             right=excluded.right, total=excluded.total,
             picks_json=excluded.picks_json, secs_json=excluded.secs_json,
             created_at=excluded.created_at""",
        (
            day,
            uid,
            right_i,
            total_i,
            json.dumps(picks_norm, ensure_ascii=False),
            json.dumps(secs_norm, ensure_ascii=False),
            time.time(),
        ),
    )
    conn.commit()
    conn.close()
    return {
        "done": True,
        "day": day,
        "right": right_i,
        "total": total_i,
        "picks": picks_norm,
        "secs": secs_norm,
    }


def shizheng_daily_status(uid: str, day: str) -> dict:
    today = db.cn_day()
    day = (day or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) or day > today:
        day = today
    conn = db.get_conn()
    _ensure_shizheng_daily(conn)
    row = conn.execute(
        "SELECT right, total, picks_json, secs_json FROM shizheng_daily_entries WHERE day=? AND uid=?",
        (day, uid),
    ).fetchone()
    conn.close()
    if not row:
        return {"done": False, "right": 0, "total": 0, "picks": {}, "secs": {}}
    try:
        picks = json.loads(row["picks_json"] or "{}")
    except (ValueError, TypeError):
        picks = {}
    try:
        secs = json.loads(row["secs_json"] or "{}")
    except (ValueError, TypeError):
        secs = {}
    return {
        "done": True,
        "right": row["right"] or 0,
        "total": row["total"] or 0,
        "picks": picks,
        "secs": secs,
    }


def _ensure_daily_set(conn):
    if db._is_ensured(conn, "daily_set_entries"):
        return
    conn.execute(
        """CREATE TABLE IF NOT EXISTS daily_set_entries (
            day TEXT NOT NULL,
            uid TEXT NOT NULL,
            right INTEGER NOT NULL,
            total INTEGER NOT NULL,
            secs REAL,
            created_at REAL NOT NULL,
            PRIMARY KEY (day, uid)
        )"""
    )
    db.add_column_if_missing(conn, "daily_set_entries", "nickname", "TEXT")
    # 探针成绩（服务端三路判定）不进「N 人完成 / 排行榜 / 击败 X%」全站池；本人成绩对本人始终可见
    db.add_column_if_missing(conn, "daily_set_entries", "probe", "INTEGER")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_dse_uid_day ON daily_set_entries(uid, day)")
    db._mark_ensured(conn, "daily_set_entries")


def _daily_pool(uid: str | None) -> tuple[str, list]:
    if uid:
        return f"({db.REAL_TRAFFIC} OR uid=?)", [uid]
    return db.REAL_TRAFFIC, []


def daily_archive_day(date: str | None) -> str | None:
    """校验往期每日一练日期：仅接受今天之前 7 天内的 ISO 日期，否则 None。"""
    if not date:
        return None
    try:
        d = time.strptime(str(date)[:10], "%Y-%m-%d")
    except ValueError:
        return None
    day = time.strftime("%Y-%m-%d", d)
    today = db.cn_day()
    if day >= today:
        return None
    earliest = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 8 * 3600 - 7 * 86400))
    return day if day >= earliest else None


def daily_set_ids(day: str) -> list[int]:
    """全站同题每日一练选题：每模块 2 题共 10 题，md5(day:qid) 最小者优先。

    哈希选择对题库增删稳定（新增题最多顶掉一题），重启重算结果一致。
    """
    with db._daily_set_lock:
        if day in db._daily_set_cache:
            return db._daily_set_cache[day]
        conn = db.get_conn()
        pt_cond = " AND COALESCE(pool_tier,'main')!='variant'" if "pool_tier" in db.table_cols(conn, "questions") else ""
        ids: list[int] = []
        for mod in db._DAILY_SET_MODULES:
            pool = [
                r["id"]
                for r in conn.execute(
                    f"SELECT id FROM questions INDEXED BY idx_q_pick WHERE module=? AND disabled=0 AND is_real=1{pt_cond}",
                    (mod,),
                )
            ]
            if len(pool) < 2:
                pool = [
                    r["id"]
                    for r in conn.execute(
                        f"SELECT id FROM questions INDEXED BY idx_q_pick WHERE module=? AND disabled=0{pt_cond}",
                        (mod,),
                    )
                ]
            pool.sort(key=lambda q: hashlib.md5(f"{day}:{q}".encode()).hexdigest())
            ids.extend(pool[:2])
        conn.close()
        if len(db._daily_set_cache) >= 16:
            db._daily_set_cache.clear()
        db._daily_set_cache[day] = ids
        return ids


def daily_set_questions(day: str) -> list[dict]:
    ids = daily_set_ids(day)
    if not ids:
        return []
    conn = db.get_conn()
    rows = conn.execute(
        f"SELECT * FROM questions WHERE id IN ({','.join('?' * len(ids))}) AND disabled=0",
        ids,
    ).fetchall()
    conn.close()
    by_id = {}
    for r in rows:
        d = dict(r)
        d["options"] = json.loads(d.get("options") or "{}")
        d["option_imgs"] = json.loads(d.get("option_imgs") or "{}")
        db.attach_question_images(d)
        by_id[d["id"]] = d
    return [by_id[i] for i in ids if i in by_id]


def daily_set_stats(day: str) -> dict:
    conn = db.get_conn()
    _ensure_daily_set(conn)
    row = conn.execute(
        f"SELECT COUNT(*) n, AVG(right) a FROM daily_set_entries WHERE day=? AND {db.REAL_TRAFFIC}", (day,)
    ).fetchone()
    conn.close()
    return {"participants": row["n"] or 0, "avg_right": round(row["a"], 1) if row["a"] is not None else None}


def daily_set_submit(
    day: str,
    uid: str,
    right: int,
    total: int,
    secs: float | None,
    nickname: str | None = None,
    probe: int = 0,
) -> dict:
    conn = db.get_conn()
    _ensure_daily_set(conn)
    cur = conn.execute(
        "INSERT OR IGNORE INTO daily_set_entries(day, uid, right, total, secs, nickname, created_at, probe)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (day, uid, right, total, secs, nickname, time.time(), 1 if probe else 0),
    )
    already = cur.rowcount == 0
    conn.commit()
    mine = conn.execute(
        "SELECT right FROM daily_set_entries WHERE day=? AND uid=?", (day, uid)
    ).fetchone()
    my_right = mine["right"] if mine else right
    pool, pool_args = _daily_pool(uid)
    row = conn.execute(
        "SELECT COUNT(*) n, SUM(CASE WHEN right < ? THEN 1 ELSE 0 END) b, "
        f"SUM(CASE WHEN right > ? THEN 1 ELSE 0 END) a FROM daily_set_entries WHERE day=? AND {pool}",
        (my_right, my_right, day, *pool_args),
    ).fetchone()
    days = {
        r["day"]
        for r in conn.execute(
            "SELECT day FROM daily_set_entries WHERE uid=? ORDER BY day DESC LIMIT 60", (uid,)
        ).fetchall()
    }
    conn.close()
    streak = 0
    d = date.fromisoformat(day)
    while d.isoformat() in days:
        streak += 1
        d -= timedelta(days=1)
    participants = row["n"] or 0
    beat_pct = round(100 * (row["b"] or 0) / (participants - 1)) if participants > 1 else None
    # 名次只按答对数（比我分高的人数 + 1），同分并列不计用时
    my_rank = (row["a"] or 0) + 1 if participants else None
    return {
        "participants": participants,
        "beat_pct": beat_pct,
        "my_right": my_right,
        "my_rank": my_rank,
        "already": already,
        "streak": streak,
    }


def daily_set_board(day: str, limit: int = 20, uid: str | None = None) -> list[dict]:
    conn = db.get_conn()
    _ensure_daily_set(conn)
    pool, pool_args = _daily_pool(uid)
    rows = conn.execute(
        f"SELECT uid, nickname, right, total, secs FROM daily_set_entries WHERE day=? AND {pool} "
        "ORDER BY right DESC, COALESCE(secs, 9e9) ASC, created_at ASC LIMIT ?",
        (day, *pool_args, limit),
    ).fetchall()
    conn.close()
    return [
        {
            "rank": i + 1,
            "name": db.display_alias(r["uid"], r["nickname"]),
            "right": r["right"],
            "total": r["total"],
            "secs": r["secs"],
        }
        for i, r in enumerate(rows)
    ]


