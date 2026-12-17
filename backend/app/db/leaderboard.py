"""py 拆分之 leaderboard 域：全站每日 / 每周学习排行榜（合并刷题 + 复习，含用时统计与单题防挂机钳制）。"""
from __future__ import annotations

import threading
import time

import app.db as db

__all__ = [
    "LEADERBOARD_CACHE_TTL",
    "MAX_Q_SECS",
    "MIN_N_FOR_ACC",
    "VALID_LEADERBOARD_METRICS",
    "VALID_LEADERBOARD_PERIODS",
    "_clear_leaderboard_cache",
    "_ensure_leaderboard_indexes",
    "cn_week_start",
    "study_leaderboard",
]

MAX_Q_SECS = 300
MIN_N_FOR_ACC = {"day": 10, "week": 30}
VALID_LEADERBOARD_PERIODS = ("day", "week")
VALID_LEADERBOARD_METRICS = ("count", "time", "accuracy")
LEADERBOARD_CACHE_TTL = 60.0

_LB_LOCK = threading.Lock()
_LB_CACHE: dict[tuple[str, str, int], tuple[float, list[dict]]] = {}


def _clear_leaderboard_cache() -> None:
    with _LB_LOCK:
        _LB_CACHE.clear()


def cn_week_start(ts: float | None = None) -> float:
    """东八区（UTC+8）ts 所在自然周（周一 00:00:00）的 Unix 时间戳。"""
    day0 = db.cn_day_start(ts)
    wday = time.gmtime(day0 + 8 * 3600).tm_wday  # 0=周一 .. 6=周日
    return float(day0 - wday * 86400)


def _period_window(period: str, now: float | None = None) -> tuple[float, str]:
    t = time.time() if now is None else now
    day0 = db.cn_day_start(t)
    if period == "day":
        label = "今日 " + time.strftime("%m-%d", time.gmtime(day0 + 8 * 3600))
        return day0, label
    week0 = cn_week_start(t)
    s0 = time.strftime("%m-%d", time.gmtime(week0 + 8 * 3600))
    s1 = time.strftime("%m-%d", time.gmtime(day0 + 8 * 3600))
    return week0, f"本周 {s0} ~ {s1}"


def _ensure_leaderboard_indexes(conn) -> None:
    if db._is_ensured(conn, "leaderboard_indexes"):
        return
    db._ensure_answer_log(conn)
    db._ensure_review_log(conn)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_answer_log_created_probe ON answer_log(created_at, probe)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_review_log_created_probe ON review_log(created_at, probe)"
    )
    conn.commit()
    db._mark_ensured(conn, "leaderboard_indexes")


def _secs_clamp_sql(col: str = "secs") -> str:
    return f"CASE WHEN {col} IS NULL OR {col} < 0 THEN 0 WHEN {col} > {MAX_Q_SECS} THEN {MAX_Q_SECS} ELSE {col} END"


def _aggregate_period_uncached(start_ts: float) -> list[dict]:
    conn = db.get_conn()
    try:
        _ensure_leaderboard_indexes(conn)
        clamp = _secs_clamp_sql("secs")
        base_where = (
            f"created_at >= ? AND {db.REAL_TRAFFIC} "
            "AND uid IS NOT NULL AND uid != '' AND uid NOT LIKE 'test-%'"
        )
        p_rows = conn.execute(
            f"""SELECT uid,
                       COUNT(*) AS n,
                       COALESCE(SUM(CASE WHEN correct = 1 THEN 1 ELSE 0 END), 0) AS c,
                       COALESCE(SUM({clamp}), 0) AS secs,
                       COALESCE(SUM(CASE WHEN secs IS NOT NULL AND secs > 0 THEN 1 ELSE 0 END), 0) AS timed_n
                FROM answer_log
                WHERE {base_where}
                GROUP BY uid""",
            (start_ts,),
        ).fetchall()

        r_rows = conn.execute(
            f"""SELECT uid,
                       COUNT(*) AS n,
                       COALESCE(SUM(CASE WHEN correct = 1 THEN 1 ELSE 0 END), 0) AS c,
                       COALESCE(SUM({clamp}), 0) AS secs,
                       COALESCE(SUM(CASE WHEN secs IS NOT NULL AND secs > 0 THEN 1 ELSE 0 END), 0) AS timed_n
                FROM review_log
                WHERE {base_where}
                GROUP BY uid""",
            (start_ts,),
        ).fetchall()

        merged: dict[str, dict] = {}
        for r in p_rows:
            u = r["uid"]
            merged[u] = {
                "uid": u,
                "practice_n": int(r["n"] or 0),
                "review_n": 0,
                "correct": int(r["c"] or 0),
                "study_secs": int(round(float(r["secs"] or 0))),
                "timed_n": int(r["timed_n"] or 0),
            }
        for r in r_rows:
            u = r["uid"]
            cur = merged.get(u)
            if cur is None:
                cur = {
                    "uid": u,
                    "practice_n": 0,
                    "review_n": 0,
                    "correct": 0,
                    "study_secs": 0,
                    "timed_n": 0,
                }
                merged[u] = cur
            cur["review_n"] += int(r["n"] or 0)
            cur["correct"] += int(r["c"] or 0)
            cur["study_secs"] += int(round(float(r["secs"] or 0)))
            cur["timed_n"] += int(r["timed_n"] or 0)

        nick_by_uid: dict[str, str | None] = {}
        if merged and db.table_exists(conn, "users"):
            user_ids = [
                int(u[1:])
                for u in merged
                if u.startswith("u") and not u.startswith("um") and u[1:].isdigit()
            ]
            for i in range(0, len(user_ids), 500):
                chunk = user_ids[i : i + 500]
                placeholders = ",".join("?" * len(chunk))
                for ur in conn.execute(
                    f"SELECT id, nickname FROM users WHERE id IN ({placeholders})", chunk
                ):
                    nick_by_uid[f"u{ur['id']}"] = ur["nickname"]
    finally:
        conn.close()

    rows: list[dict] = []
    for u, rec in merged.items():
        answered = rec["practice_n"] + rec["review_n"]
        if answered <= 0:
            continue
        acc_exact = rec["correct"] / answered
        timed_n = rec["timed_n"]
        avg_secs = round(rec["study_secs"] / timed_n, 1) if timed_n > 0 else None
        rows.append(
            {
                "uid": u,
                "name": db.display_alias(u, nick_by_uid.get(u)),
                "answered": answered,
                "practice_n": rec["practice_n"],
                "review_n": rec["review_n"],
                "correct": rec["correct"],
                "acc": round(acc_exact * 100, 1),
                "_acc_exact": acc_exact,
                "study_secs": rec["study_secs"],
                "timed_n": timed_n,
                "avg_secs": avg_secs,
            }
        )
    return rows


def _aggregate_period(period: str, start_ts: float) -> list[dict]:
    path_key = str(db.DB_PATH)
    if path_key == ":memory:":
        return _aggregate_period_uncached(start_ts)
    cache_key = (path_key, period, int(start_ts))
    now = time.time()
    with _LB_LOCK:
        hit = _LB_CACHE.get(cache_key)
        if hit and now - hit[0] < LEADERBOARD_CACHE_TTL:
            return hit[1]
    rows = _aggregate_period_uncached(start_ts)
    with _LB_LOCK:
        if len(_LB_CACHE) >= 16:
            _LB_CACHE.clear()
        _LB_CACHE[cache_key] = (now, rows)
    return rows


def _public_row(row: dict, rank: int | None, is_me: bool, min_n: int) -> dict:
    return {
        "rank": rank,
        "name": row["name"],
        "answered": row["answered"],
        "practice_n": row["practice_n"],
        "review_n": row["review_n"],
        "correct": row["correct"],
        "acc": row["acc"],
        "study_secs": row["study_secs"],
        "avg_secs": row["avg_secs"],
        "qualified_acc": row["answered"] >= min_n,
        "is_me": is_me,
    }


def study_leaderboard(
    period: str = "week",
    metric: str = "count",
    uid: str | None = None,
    limit: int = 30,
) -> dict:
    """全站每日 / 每周学习排行榜。"""
    if period not in VALID_LEADERBOARD_PERIODS:
        raise ValueError("无效周期，仅支持 day 或 week")
    if metric not in VALID_LEADERBOARD_METRICS:
        raise ValueError("无效维度，仅支持 count、time 或 accuracy")

    clean_u = db.clean_uid(uid) if uid else ""
    lim = max(1, min(int(limit or 30), 50))
    start_ts, range_label = _period_window(period)
    min_n = MIN_N_FOR_ACC[period]
    raw_rows = _aggregate_period(period, start_ts)

    participants = len(raw_rows)
    total_answered = sum(r["answered"] for r in raw_rows)
    total_correct = sum(r["correct"] for r in raw_rows)
    total_study_secs = sum(r["study_secs"] for r in raw_rows)
    total_timed_n = sum(r["timed_n"] for r in raw_rows)

    summary = {
        "total_answered": total_answered,
        "total_study_secs": total_study_secs,
        "avg_answered": round(total_answered / participants, 1) if participants else 0,
        "avg_study_secs": int(round(total_study_secs / participants)) if participants else 0,
        "avg_acc": round(total_correct / total_answered * 100, 1) if total_answered else None,
        "avg_secs": round(total_study_secs / total_timed_n, 1) if total_timed_n else None,
    }

    if metric == "count":
        ranked = sorted(
            raw_rows,
            key=lambda r: (-r["answered"], -r["correct"], -r["study_secs"], r["uid"]),
        )
    elif metric == "time":
        ranked = sorted(
            raw_rows,
            key=lambda r: (-r["study_secs"], -r["answered"], -r["correct"], r["uid"]),
        )
    else:
        ranked = sorted(
            (r for r in raw_rows if r["answered"] >= min_n),
            key=lambda r: (
                -r["_acc_exact"],
                -r["answered"],
                r["avg_secs"] if r["avg_secs"] is not None else 1e9,
                r["uid"],
            ),
        )

    ranked_count = len(ranked)
    items = [
        _public_row(r, idx + 1, bool(clean_u and r["uid"] == clean_u), min_n)
        for idx, r in enumerate(ranked[:lim])
    ]

    me = None
    if clean_u:
        my_raw = next((r for r in raw_rows if r["uid"] == clean_u), None)
        my_pos = next((i for i, r in enumerate(ranked) if r["uid"] == clean_u), None)
        if my_raw is not None:
            rank = (my_pos + 1) if my_pos is not None else None
            beat_pct = (
                round((ranked_count - rank) / (ranked_count - 1) * 100)
                if rank is not None and ranked_count > 1
                else None
            )
            gap_to_prev = None
            if my_pos is not None and my_pos > 0:
                prev = ranked[my_pos - 1]
                if metric == "count":
                    gap_to_prev = max(0, prev["answered"] - my_raw["answered"])
                elif metric == "time":
                    gap_to_prev = max(0, prev["study_secs"] - my_raw["study_secs"])
                else:
                    gap_to_prev = max(0.0, round(prev["acc"] - my_raw["acc"], 1))
            me = _public_row(my_raw, rank, True, min_n)
            me["beat_pct"] = beat_pct
            me["gap_to_prev"] = gap_to_prev
            me["need_for_acc"] = max(0, min_n - my_raw["answered"])
        else:
            my_nick = None
            if clean_u.startswith("u") and not clean_u.startswith("um") and clean_u[1:].isdigit():
                conn = db.get_conn()
                try:
                    if db.table_exists(conn, "users"):
                        ur = conn.execute(
                            "SELECT nickname FROM users WHERE id=?", (int(clean_u[1:]),)
                        ).fetchone()
                        if ur:
                            my_nick = ur["nickname"]
                finally:
                    conn.close()
            me = {
                "rank": None,
                "name": db.display_alias(clean_u, my_nick),
                "answered": 0,
                "practice_n": 0,
                "review_n": 0,
                "correct": 0,
                "acc": None,
                "study_secs": 0,
                "avg_secs": None,
                "qualified_acc": False,
                "is_me": True,
                "beat_pct": None,
                "gap_to_prev": None,
                "need_for_acc": min_n,
            }

    return {
        "period": period,
        "metric": metric,
        "range_label": range_label,
        "min_n_for_acc": min_n,
        "max_q_secs": MAX_Q_SECS,
        "participants": participants,
        "ranked_count": ranked_count,
        "summary": summary,
        "me": me,
        "items": items,
    }
