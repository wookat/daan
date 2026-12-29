"""周学习报告：每周一 0 点（东八区）后可看上一周，首次访问惰性聚合并冻结快照。

数据全部来自既有 answer_log / review_log / exam_attempts / mistakes / mock_event_entries；
上周无任何学习行为返回 {status:"empty"}；快照只保留最近 12 周（惰性清理）。
"""
import calendar
import json
import re
import time

from fastapi import APIRouter, HTTPException

from app import db
from app.services.insights import _week_start
from app.services.mock_event import ensure_weekly_event

router = APIRouter(prefix="/api/report")

TZ = 8 * 3600
KEEP_WEEKS = 12
MOD_NAMES = {
    "ziliao": "资料分析", "shuliang": "数量关系", "yanyu": "言语理解",
    "panduan": "判断推理", "changshi": "常识判断",
}


def init_report_db():
    conn = db.get_conn()
    conn.execute(
        """CREATE TABLE IF NOT EXISTS weekly_reports (
            uid TEXT NOT NULL,
            week_start REAL NOT NULL,
            payload TEXT NOT NULL,
            created_at REAL NOT NULL,
            read_at REAL,
            PRIMARY KEY (uid, week_start)
        )"""
    )
    conn.commit()
    conn.close()


def _clean_uid(uid) -> str:
    u = db.clean_uid(uid)
    if not u:
        raise HTTPException(400, "缺少 uid")
    return u


def _week_of(param: str | None, allow_unfinished: bool = False) -> float:
    """week 参数（YYYY-MM-DD，属于该周任一天）→ 周一 0 点时间戳；默认上一周。"""
    now = time.time()
    if param:
        try:
            # 日期按东八区当天中午取时间戳，避免时区边界歧义
            ts = calendar.timegm(time.strptime(param, "%Y-%m-%d")) - TZ + 12 * 3600
        except ValueError:
            raise HTTPException(400, "week 参数格式应为 YYYY-MM-DD")
        ws = _week_start(ts)
    else:
        ws = _week_start(now) - 7 * 86400
    if not allow_unfinished and ws + 7 * 86400 > now:
        raise HTTPException(400, "该周尚未结束，周一之后可查看")
    return ws


def _fmt_day(ts: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ts + TZ))


def _week_answer_rows(conn, uid: str, ws: float) -> list[dict]:
    db._ensure_answer_log(conn)
    return [dict(r) for r in conn.execute(
        "SELECT created_at, module, submodule, correct, secs FROM answer_log"
        " WHERE uid=? AND created_at>=? AND created_at<?",
        (uid, ws, ws + 7 * 86400),
    ).fetchall()]


def _week_summary(rows: list[dict]) -> dict:
    n = len(rows)
    correct = sum(1 for r in rows if r["correct"])
    secs = sum(r["secs"] or 0 for r in rows)
    days = len({int((r["created_at"] + TZ) // 86400) for r in rows})
    return {
        "n": n,
        "correct": correct,
        "acc": round(correct / n, 3) if n else 0,
        "secs": secs,
        "days": days,
    }


def _sub_acc(rows: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for r in rows:
        sub = r.get("submodule")
        if not sub:
            continue
        d = out.setdefault(sub, {"n": 0, "c": 0, "module": r.get("module")})
        d["n"] += 1
        if r["correct"]:
            d["c"] += 1
    return out


def _build(uid: str, ws: float) -> dict | None:
    we = ws + 7 * 86400
    conn = db.get_conn()
    try:
        rows = _week_answer_rows(conn, uid, ws)
        db._ensure_review_log(conn)
        reviews = conn.execute(
            "SELECT COUNT(*) n FROM review_log WHERE uid=? AND created_at>=? AND created_at<?",
            (uid, ws, we),
        ).fetchone()["n"]
        db._ensure_exam_tables(conn)
        exams = [dict(r) for r in conn.execute(
            "SELECT id, paper_id, score, submitted_at FROM exam_attempts"
            " WHERE uid=? AND submitted_at>=? AND submitted_at<?",
            (uid, ws, we),
        ).fetchall()]
        db._ensure_shenlun_answers(conn)
        sl_rows = [dict(r) for r in conn.execute(
            """SELECT a.id, a.qid, a.score, a.max_score, a.hit_rate, a.band, a.report_json, a.result, a.parent_id, a.created_at,
                      COALESCE(NULLIF(q.qtype,''), '申论') AS qtype
               FROM shenlun_answers a LEFT JOIN shenlun_questions q ON q.id=a.qid
               WHERE a.uid=? AND a.created_at>=? AND a.created_at<?
               ORDER BY a.id DESC""",
            (uid, ws, we),
        ).fetchall()]
        if not rows and not reviews and not exams and not sl_rows:
            return None

        # 本周申论进展聚合（含与上周均分对比、改写提分、按题型统计与高频失分点）
        prev_sl_rows = conn.execute(
            "SELECT score, max_score FROM shenlun_answers "
            "WHERE uid=? AND created_at>=? AND created_at<? AND score IS NOT NULL AND max_score>0",
            (uid, ws - 7 * 86400, ws),
        ).fetchall()
        prev_sl_pcts = [float(r["score"]) * 100.0 / float(r["max_score"]) for r in prev_sl_rows]
        prev_sl_avg_pct = round(sum(prev_sl_pcts) / len(prev_sl_pcts), 1) if prev_sl_pcts else None

        sl_graded_rows = [r for r in sl_rows if r.get("score") is not None and (r.get("max_score") or 0) > 0]
        sl_pcts = [float(r["score"]) * 100.0 / float(r["max_score"]) for r in sl_graded_rows]
        sl_avg_pct = round(sum(sl_pcts) / len(sl_pcts), 1) if sl_pcts else None
        sl_delta_pct = (
            round(sl_avg_pct - prev_sl_avg_pct, 1)
            if (sl_avg_pct is not None and prev_sl_avg_pct is not None)
            else None
        )
        parent_ids = list({int(r["parent_id"]) for r in sl_graded_rows if r.get("parent_id")})
        parent_scores: dict[int, float] = {}
        if parent_ids:
            ph = ",".join("?" * len(parent_ids))
            for pr in conn.execute(
                f"SELECT id, score FROM shenlun_answers WHERE uid=? AND id IN ({ph}) AND score IS NOT NULL",
                (uid, *parent_ids),
            ):
                parent_scores[int(pr["id"])] = float(pr["score"])
        gains = [
            float(r["score"]) - parent_scores[int(r["parent_id"])]
            for r in sl_graded_rows
            if r.get("parent_id") and int(r["parent_id"]) in parent_scores
        ]
        sl_rewrite_gain = round(sum(gains) / len(gains), 1) if gains else None

        sl_type_agg: dict[str, dict] = {}
        for r in sl_rows:
            qt = r["qtype"] or "申论"
            entry = sl_type_agg.setdefault(qt, {"qtype": qt, "count": 0, "graded": 0, "_pcts": []})
            entry["count"] += 1
            if r.get("score") is not None and (r.get("max_score") or 0) > 0:
                entry["graded"] += 1
                entry["_pcts"].append(float(r["score"]) * 100.0 / float(r["max_score"]))
        sl_by_type = []
        for entry in sorted(sl_type_agg.values(), key=lambda x: (-x["count"], x["qtype"])):
            pcts = entry.pop("_pcts")
            entry["avg_pct"] = round(sum(pcts) / len(pcts), 1) if pcts else None
            sl_by_type.append(entry)

        sl_issues: list[str] = []
        seen_issues: set[str] = set()
        for r in sl_rows:
            if len(sl_issues) >= 5:
                break
            rep = None
            if r.get("report_json"):
                try:
                    parsed = json.loads(r["report_json"])
                    if isinstance(parsed, dict):
                        rep = parsed
                except Exception:
                    rep = None
            if rep:
                for p in (rep.get("point_hits") or []):
                    if p.get("status") == "miss":
                        txt = (p.get("summary") or p.get("category") or "").strip()[:60]
                        if txt and txt not in seen_issues:
                            seen_issues.add(txt)
                            sl_issues.append(txt)
                            if len(sl_issues) >= 5:
                                break
                for fix in (rep.get("top_fixes") or [])[:2]:
                    if len(sl_issues) >= 5:
                        break
                    txt = str(fix).strip()[:60]
                    if txt and txt not in seen_issues:
                        seen_issues.add(txt)
                        sl_issues.append(txt)
            elif r.get("result"):
                for sec in ("遗漏要点", "提升建议"):
                    for ln in db._shenlun_issue_lines(r["result"], sec, 2):
                        if ln not in seen_issues:
                            seen_issues.add(ln)
                            sl_issues.append(ln)
                            if len(sl_issues) >= 5:
                                break
                    if len(sl_issues) >= 5:
                        break

        shenlun = {
            "count": len(sl_rows),
            "graded": len(sl_graded_rows),
            "avg_pct": sl_avg_pct,
            "prev_avg_pct": prev_sl_avg_pct,
            "delta_avg_pct": sl_delta_pct,
            "rewrite_gain": sl_rewrite_gain,
            "by_type": sl_by_type,
            "top_issues": sl_issues[:5],
        }

        cur = _week_summary(rows)
        prev_rows = _week_answer_rows(conn, uid, ws - 7 * 86400)
        prev = _week_summary(prev_rows)

        # 掌握度升降：两周都有 >=3 题样本的二级题型
        cur_sub, prev_sub = _sub_acc(rows), _sub_acc(prev_rows)
        changes = []
        for sub, d in cur_sub.items():
            p = prev_sub.get(sub)
            if not p or d["n"] < 3 or p["n"] < 3:
                continue
            delta = d["c"] / d["n"] - p["c"] / p["n"]
            changes.append({
                "submodule": sub,
                "module": d.get("module"),
                "acc": round(d["c"] / d["n"], 3),
                "prev_acc": round(p["c"] / p["n"], 3),
                "delta": round(delta, 3),
            })
        ups = sorted([c for c in changes if c["delta"] > 0.02], key=lambda x: -x["delta"])[:3]
        downs = sorted([c for c in changes if c["delta"] < -0.02], key=lambda x: x["delta"])[:3]

        # 错因分布（本周新增错题 vs 上周）
        db._ensure_mistake_uid(conn)
        def reasons(a, b):
            rs = conn.execute(
                "SELECT COALESCE(NULLIF(error_reason,''),'未标注') k, COUNT(*) n FROM mistakes"
                " WHERE uid=? AND created_at>=? AND created_at<? GROUP BY k ORDER BY n DESC",
                (uid, a, b),
            ).fetchall()
            return [{"reason": r["k"], "n": r["n"]} for r in rs]
        cur_reasons = reasons(ws, we)
        prev_reasons = {r["reason"]: r["n"] for r in reasons(ws - 7 * 86400, ws)}
        for r in cur_reasons:
            r["prev_n"] = prev_reasons.get(r["reason"], 0)

        # 本周模考/比赛回顾
        mock = None
        best = max(exams, key=lambda e: e["score"] or 0) if exams else None
        if best:
            mock = {"attempt_id": best["id"], "score": best["score"], "n_exams": len(exams)}
            ev = conn.execute(
                """SELECT e.event_id, e.rank, ev.title,
                          (SELECT COUNT(*) FROM mock_event_entries x
                           WHERE x.event_id=e.event_id AND x.score IS NOT NULL) total,
                          (SELECT COUNT(*) FROM mock_event_entries x
                           WHERE x.event_id=e.event_id AND x.score IS NOT NULL AND x.score<e.score) below
                   FROM mock_event_entries e JOIN mock_events ev ON ev.id=e.event_id
                   WHERE e.uid=? AND e.score IS NOT NULL AND ev.open_at>=? AND ev.close_at<=?
                   ORDER BY e.score DESC LIMIT 1""",
                (uid, ws, we),
            ).fetchone()
            if ev:
                mock["event_title"] = ev["title"]
                mock["rank"] = ev["rank"]
                mock["pct"] = round(100 * ev["below"] / ev["total"]) if ev["total"] > 1 else 100

        # 徽章（规则版，至多 3 枚）
        badges = []
        if cur["days"] >= 7:
            badges.append({"key": "streak7", "title": "全勤一周", "desc": "七天一天没落"})
        if cur["n"] >= 30 and cur["acc"] > (prev["acc"] or 0) and prev["n"] >= 10:
            badges.append({"key": "acc_up", "title": "正确率提升", "desc": f"比上周高了 {round((cur['acc'] - prev['acc']) * 100)} 个百分点"})
        if mock:
            badges.append({"key": "mock_done", "title": "完成模考", "desc": f"最高 {mock['score']} 分" + (f"，一周做了 {mock['n_exams']} 套" if mock["n_exams"] > 1 else "")})
        if ups and len(badges) < 3:
            badges.append({"key": "mastery_up", "title": "考点进步", "desc": f"{ups[0]['submodule']}正确率从 {round(ups[0]['prev_acc'] * 100)}% 到 {round(ups[0]['acc'] * 100)}%"})
        badges = badges[:3]

        # 下周行动
        due = db.due_review_count(uid)
        weak = db.recommend_stats(uid, top=3)["items"]
        actions = []
        if due:
            actions.append({"type": "review", "title": f"先把 {due} 道到期错题复习掉", "url": "/pages/book/book"})
        for w in weak[:2]:
            tag = w.get("tag3")
            actions.append({
                "type": "practice",
                "title": f"{w.get('label') or w.get('submodule')}：{w.get('reason') or '巩固提升'}，多练几组",
                "url": ("/pages/practice/practice?tag3=" + tag) if tag else
                       ("/pages/practice/practice?module=" + (w.get("module") or "") + "&submodule=" + (w.get("submodule") or "")),
            })
        if not mock:
            actions.append({"type": "mock", "title": "这周没模考，周六九点来一套", "url": "/pkgA/exam/contest"})

        # 典型错题：本周新增错题里最具代表性的 3 条——优先命中本人薄弱考点（weak_tag3s），
        # 其余按新增时间倒序；前端点击回错题本详情。
        wrows = conn.execute(
            """SELECT m.id mid, m.question_id qid, m.error_reason, m.created_at,
                      q.module, q.submodule, q.tag3, q.question
               FROM mistakes m LEFT JOIN questions q ON q.id=m.question_id
               WHERE m.uid=? AND m.created_at>=? AND m.created_at<?
               ORDER BY m.created_at DESC LIMIT 50""",
            (uid, ws, we),
        ).fetchall()
        weak_set = db.weak_tag3s(uid) if wrows else set()
        wrows = sorted(
            wrows,
            key=lambda r: (0 if (r["tag3"] or "") in weak_set else 1, -r["created_at"]),
        )[:3]
        typical = [
            {
                "mid": r["mid"],
                "qid": r["qid"],
                "module": MOD_NAMES.get(r["module"], r["module"] or ""),
                "tag3": r["tag3"] or "",
                "reason": r["error_reason"] or "",
                "stem": re.sub(r"\s+", "", r["question"] or "")[:48],
            }
            for r in wrows
        ]

        # 下周计划：actions 之外的结构化段——聚焦考点（薄弱前三）+ 目标量（沿用本周量级作基线）
        plan = {
            "focus": [
                (w.get("label") or w.get("submodule") or "") for w in weak[:3]
            ],
            "items": actions,
            "target_n": max(20, cur["n"]),
        }

        return {
            "status": "ok",
            "week_start": ws,
            "week_end": we,
            "range": f"{_fmt_day(ws)} ~ {_fmt_day(we - 86400)}",
            "summary": {**cur, "reviews": reviews, "n_exams": len(exams)},
            "prev": prev,
            "badges": badges,
            "compare": {
                "n": [cur["n"], prev["n"]],
                "acc": [cur["acc"], prev["acc"]],
                "secs": [cur["secs"], prev["secs"]],
                "days": [cur["days"], prev["days"]],
            },
            "mastery": {"up": ups, "down": downs},
            "reasons": cur_reasons,
            "typical": typical,
            "mock": mock,
            "shenlun": shenlun,
            "actions": actions,
            "plan": plan,
        }
    finally:
        conn.close()


def _cleanup(conn, uid: str):
    cutoff = _week_start(time.time()) - KEEP_WEEKS * 7 * 86400
    conn.execute("DELETE FROM weekly_reports WHERE uid=? AND week_start<?", (uid, cutoff))


@router.get("/weekly")
def api_weekly(uid: str = "", week: str | None = None):
    uid = _clean_uid(uid)
    ws = _week_of(week, allow_unfinished=True)
    if ws + 7 * 86400 > time.time():
        return {
            "status": "pending",
            "week_start": ws,
            "range": f"{_fmt_day(ws)} ~ {_fmt_day(ws + 6 * 86400)}",
            "prev_week": _fmt_day(ws - 7 * 86400),
        }
    conn = db.get_conn()
    try:
        row = conn.execute(
            "SELECT payload FROM weekly_reports WHERE uid=? AND week_start=?", (uid, ws)
        ).fetchone()
        if row:
            return json.loads(row["payload"])
    finally:
        conn.close()
    data = _build(uid, ws)
    if data is None:
        return {"status": "empty", "week_start": ws, "range": f"{_fmt_day(ws)} ~ {_fmt_day(ws + 6 * 86400)}"}
    conn = db.get_conn()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO weekly_reports(uid, week_start, payload, created_at)"
            " VALUES(?,?,?,?)",
            (uid, ws, json.dumps(data, ensure_ascii=False), time.time()),
        )
        _cleanup(conn, uid)
        conn.commit()
    finally:
        conn.close()
    return data


@router.get("/weekly/list")
def api_weekly_list(uid: str = ""):
    uid = _clean_uid(uid)
    now = time.time()
    last_ws = _week_start(now) - 7 * 86400
    conn = db.get_conn()
    try:
        rows = conn.execute(
            "SELECT week_start, payload, read_at FROM weekly_reports WHERE uid=?"
            " ORDER BY week_start DESC LIMIT ?",
            (uid, KEEP_WEEKS),
        ).fetchall()
        by_ws = {r["week_start"]: r for r in rows}
        items = []
        for i in range(KEEP_WEEKS):
            ws = last_ws - i * 7 * 86400
            r = by_ws.get(ws)
            it = {
                "week_start": ws,
                "range": f"{_fmt_day(ws)} ~ {_fmt_day(ws + 6 * 86400)}",
                "generated": bool(r),
                "read": bool(r and r["read_at"]),
            }
            if r:
                p = json.loads(r["payload"])
                it["n"] = (p.get("summary") or {}).get("n", 0)
                it["acc"] = (p.get("summary") or {}).get("acc", 0)
            items.append(it)
        return {"items": items}
    finally:
        conn.close()


@router.post("/weekly/read")
def api_weekly_read(body: dict):
    uid = _clean_uid(body.get("uid"))
    ws = _week_of(str(body.get("week") or "") or None)
    conn = db.get_conn()
    try:
        conn.execute(
            "UPDATE weekly_reports SET read_at=? WHERE uid=? AND week_start=? AND read_at IS NULL",
            (time.time(), uid, ws),
        )
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@router.get("/weekly/next_event")
def api_next_event():
    """周报「下周行动」里的下一场比赛预告。"""
    ensure_weekly_event()
    now = time.time()
    conn = db.get_conn()
    try:
        row = conn.execute(
            "SELECT id, title, open_at, close_at FROM mock_events WHERE close_at>? ORDER BY open_at LIMIT 1",
            (now,),
        ).fetchone()
        return {"event": dict(row) if row else None}
    finally:
        conn.close()
