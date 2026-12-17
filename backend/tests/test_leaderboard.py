"""全站每日 / 每周学习排行榜（含用时统计与防挂机钳制）回归测试。"""
import time

from app import db
from app.api import auth


def _seed_user(conn, uid: str, nickname: str | None = None) -> dict[str, str]:
    if uid.startswith("u") and not uid.startswith("um") and uid[1:].isdigit():
        num = int(uid[1:])
        conn.execute(
            "INSERT OR IGNORE INTO users (id, phone, password_hash, nickname, created_at) VALUES (?,?,?,?,?)",
            (num, f"1390000{num:04d}", "test-hash", nickname, time.time()),
        )
        tok = auth._issue_token(conn, num)
        return {"Authorization": f"Bearer {tok}"}
    return {}


def test_leaderboard_combines_practice_and_review_with_time_cap_and_filters(client):
    conn = db.get_conn()
    db._ensure_answer_log(conn)
    db._ensure_review_log(conn)
    now = time.time()
    day0 = db.cn_day_start(now)
    in_today = max(day0 + 60, now - 30)

    # 清理潜在残留
    for u in ("u9001", "u9002", "u9003", "umlb0004", "test-lb-probe"):
        conn.execute("DELETE FROM answer_log WHERE uid=?", (u,))
        conn.execute("DELETE FROM review_log WHERE uid=?", (u,))
        conn.execute("DELETE FROM mistakes WHERE uid=?", (u,))
    h9001 = _seed_user(conn, "u9001", "卷王小明")
    h9002 = _seed_user(conn, "u9002", "速度达人")
    h9003 = _seed_user(conn, "u9003", "两题战神")

    # u9001: 12 道刷题 (9 对, 每题 40s) + 3 道复习 (3 对, 每题 50s) => 总 15 题, 12 对 (80%), 630s
    for i in range(12):
        conn.execute(
            "INSERT INTO answer_log (uid, created_at, question_id, module, submodule, correct, secs, probe) VALUES (?,?,?,?,?,?,?,0)",
            ("u9001", in_today - i, 100 + i, "ziliao", "增长率", 1 if i < 9 else 0, 40),
        )
    conn.execute(
        "INSERT INTO mistakes (id, uid, question_id, module, question_text, correct_answer, created_at) VALUES (99001, 'u9001', 100, 'ziliao', 'q', 'A', ?)",
        (in_today,),
    )
    for i in range(3):
        conn.execute(
            "INSERT INTO review_log (uid, mistake_id, correct, created_at, secs, via, probe) VALUES (?,99001,1,?,50,'review',0)",
            ("u9001", in_today - i),
        )

    # u9002: 10 道刷题 (9 对, 90%), 其中 1 题挂机 7200s 必须被钳制为 300s，其余 9 题 10s => 总 390s
    for i in range(10):
        sec = 7200 if i == 0 else 10
        conn.execute(
            "INSERT INTO answer_log (uid, created_at, question_id, module, submodule, correct, secs, probe) VALUES (?,?,?,?,?,?,?,0)",
            ("u9002", in_today - i, 200 + i, "panduan", "逻辑判断", 1 if i < 9 else 0, sec),
        )

    # u9003: 仅 2 题全对 (100%, 20s) — 正确率榜未达今日 10 题门槛不得上正确率榜
    for i in range(2):
        conn.execute(
            "INSERT INTO answer_log (uid, created_at, question_id, module, submodule, correct, secs, probe) VALUES (?,?,?,?,?,?,?,0)",
            ("u9003", in_today - i, 300 + i, "yanyu", "中心理解", 1, 10),
        )

    # 匿名用户 umlB0004: 5 题, 500s (单题 100s) — 昵称应脱敏为考友代号
    for i in range(5):
        conn.execute(
            "INSERT INTO answer_log (uid, created_at, question_id, module, submodule, correct, secs, probe) VALUES (?,?,?,?,?,?,?,0)",
            ("umlb0004", in_today - i, 400 + i, "changshi", "法律", 1, 100),
        )

    # 探针与 test- 用户必须被过滤，不污染榜单
    conn.execute(
        "INSERT INTO answer_log (uid, created_at, question_id, module, submodule, correct, secs, probe) VALUES ('u9001', ?, 999, 'ziliao', '比重', 1, 200, 1)",
        (in_today,),
    )
    conn.execute(
        "INSERT INTO answer_log (uid, created_at, question_id, module, submodule, correct, secs, probe) VALUES ('test-lb-probe', ?, 998, 'ziliao', '比重', 1, 200, 0)",
        (in_today,),
    )
    conn.commit()
    conn.close()
    db._clear_leaderboard_cache()

    # 0) 账号所有权守卫：未携带本人 token 不允许按他人账号 uid 查询
    assert client.get("/api/leaderboard?period=day&metric=count&uid=u9002").status_code == 403

    # 1) 今日刷题榜 (metric=count)
    r = client.get("/api/leaderboard?period=day&metric=count&uid=u9002&limit=20", headers=h9002)
    assert r.status_code == 200
    d = r.json()
    assert d["period"] == "day" and d["metric"] == "count"
    names = [x["name"] for x in d["items"]]
    assert "卷王小明" in names and "速度达人" in names
    assert all("test-lb-probe" not in n and "@" not in n for n in names)

    by_name = {x["name"]: x for x in d["items"]}
    assert by_name["卷王小明"]["answered"] == 15
    assert by_name["卷王小明"]["practice_n"] == 12
    assert by_name["卷王小明"]["review_n"] == 3
    assert by_name["卷王小明"]["study_secs"] == 630
    assert by_name["速度达人"]["answered"] == 10
    # 7200s 挂机已被单题 300s 上限钳制：300 + 9*10 = 390s
    assert by_name["速度达人"]["study_secs"] == 390
    assert by_name["卷王小明"]["rank"] < by_name["速度达人"]["rank"]
    # 匿名用户已脱敏
    anon_rows = [x for x in d["items"] if x["answered"] == 5 and x["study_secs"] == 500]
    assert len(anon_rows) == 1 and anon_rows[0]["name"].startswith("考友")
    # me 口径正确
    assert d["me"]["is_me"] is True
    assert d["me"]["answered"] == 10
    assert d["me"]["study_secs"] == 390
    assert d["me"]["gap_to_prev"] == 5  # 15 - 10 = 5 题

    # 2) 今日用时榜 (metric=time)：卷王小明 630s > 匿名 500s > 速度达人 390s
    r_time = client.get("/api/leaderboard?period=day&metric=time&uid=u9002&limit=20", headers=h9002)
    assert r_time.status_code == 200
    dt = r_time.json()
    t_names = [x["name"] for x in dt["items"]]
    assert t_names.index("卷王小明") < t_names.index("速度达人")
    assert dt["me"]["gap_to_prev"] == 110  # 500 - 390 = 110s

    # 3) 今日正确率榜 (metric=accuracy)：最低门槛 10 题，速度达人 90% > 卷王小明 80%，两题战神(2题)不得上榜
    r_acc = client.get("/api/leaderboard?period=day&metric=accuracy&uid=u9003&limit=20", headers=h9003)
    assert r_acc.status_code == 200
    da = r_acc.json()
    assert da["min_n_for_acc"] == 10
    a_names = [x["name"] for x in da["items"]]
    assert "两题战神" not in a_names
    assert a_names.index("速度达人") < a_names.index("卷王小明")
    assert da["me"]["qualified_acc"] is False

    # 4) 周榜接口正常返回摘要与区间文案
    r_wk = client.get("/api/leaderboard?period=week&metric=count&uid=u9001&limit=10", headers=h9001)
    assert r_wk.status_code == 200
    dw = r_wk.json()
    assert dw["period"] == "week"
    assert dw["range_label"].startswith("本周")
    assert dw["participants"] >= 4
    assert dw["summary"]["total_answered"] >= 32
    assert dw["summary"]["total_study_secs"] >= 1540

    # 清理测试写入
    conn = db.get_conn()
    for u in ("u9001", "u9002", "u9003", "umlb0004", "test-lb-probe"):
        conn.execute("DELETE FROM answer_log WHERE uid=?", (u,))
        conn.execute("DELETE FROM review_log WHERE uid=?", (u,))
        conn.execute("DELETE FROM mistakes WHERE uid=?", (u,))
    conn.commit()
    conn.close()
    db._clear_leaderboard_cache()


def test_leaderboard_validates_params(client):
    assert client.get("/api/leaderboard?period=year").status_code == 400
    assert client.get("/api/leaderboard?metric=bogus").status_code == 400


def test_leaderboard_unranked_user_and_cn_week_start(client):
    # 2026-12-16 15:00 CST (Wednesday) -> 2026-12-14 00:00 CST (Monday)
    import datetime

    tz8 = datetime.timezone(datetime.timedelta(hours=8))
    wed = datetime.datetime(2026, 12, 16, 15, 0, 0, tzinfo=tz8).timestamp()
    mon = datetime.datetime(2026, 12, 14, 0, 0, 0, tzinfo=tz8).timestamp()
    assert db.cn_week_start(wed) == mon

    r = client.get("/api/leaderboard?period=day&metric=count&uid=umanon9999&limit=10")
    assert r.status_code == 200
    d = r.json()
    assert d["me"]["is_me"] is True
    assert d["me"]["rank"] is None
    assert d["me"]["answered"] == 0
    assert d["me"]["study_secs"] == 0
    assert d["me"]["need_for_acc"] == 10
    assert d["me"]["name"].startswith("考友")

    r_anon = client.get("/api/leaderboard?period=week&metric=time")
    assert r_anon.status_code == 200
    assert r_anon.json()["me"] is None
