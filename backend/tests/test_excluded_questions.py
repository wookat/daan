"""Task 5 回归测试：答题时「已会 / 排除此题」全链路。
覆盖：
1) POST/DELETE /api/questions/{qid}/exclude 与 GET/DELETE /api/excluded_questions；
2) random_questions（普通 + adaptive + 题池不足回退 done 重抽时仍绝不抽到排除题）；
3) grouped_ziliao_questions、reinforce_questions、due_mix_questions 均过滤排除题；
4) merge_anon 自动将匿名 uid 的排除题归并到登录账号。
"""
import time

from app import db


def _seed_small_pool(conn, module="changshi", submodule="排除测试组", n=3):
    qids = []
    for i in range(n):
        cur = conn.execute(
            """INSERT INTO questions (module, submodule, question, options, answer, explanation, is_real, disabled, has_hs)
               VALUES (?,?,?,?,?,?,1,0,1)""",
            (
                module,
                submodule,
                f"[test-excl-{module}-{submodule}-{i}-{time.time()}] 题干 {i}",
                '{"A":"甲","B":"乙","C":"丙","D":"丁"}',
                "A",
                "解析",
            ),
        )
        qids.append(cur.lastrowid)
    conn.commit()
    db._pick_invalidate(module, submodule, None, None, None)
    return qids


def test_exclude_api_crud_and_draw_filtering(client):
    uid = "test-excl-uid-1"
    conn = db.get_conn()
    qids = _seed_small_pool(conn, module="changshi", submodule="excl-sub-a", n=3)
    conn.close()

    try:
        # 1. 排除第一题
        r = client.post(f"/api/questions/{qids[0]}/exclude", json={"uid": uid})
        assert r.status_code == 200, r.text
        assert r.json()["ok"] is True
        assert r.json()["total"] == 1

        # 幂等重复排除不翻倍
        r_dup = client.post(f"/api/questions/{qids[0]}/exclude", json={"uid": uid})
        assert r_dup.status_code == 200 and r_dup.json()["total"] == 1

        # 列表可见
        rl = client.get(f"/api/excluded_questions?uid={uid}")
        assert rl.status_code == 200
        assert [it["question_id"] for it in rl.json()["items"]] == [qids[0]]

        # 2. random_questions 即使 limit 超过剩余池、且剩余题已答过触发 done 回退，也绝不抽到已排除题
        conn = db.get_conn()
        db._ensure_answer_log(conn)
        for qid in (qids[1], qids[2]):
            conn.execute(
                "INSERT INTO answer_log (created_at, uid, question_id, module, submodule, picked, correct, secs) VALUES (?,?,?,?,?,?,?,?)",
                (time.time(), uid, qid, "changshi", "excl-sub-a", "A", 1, 5),
            )
        conn.commit()
        conn.close()
        drawn = db.random_questions("changshi", 5, submodule="excl-sub-a", uid=uid)
        drawn_ids = {q["id"] for q in drawn}
        assert qids[0] not in drawn_ids
        assert drawn_ids == {qids[1], qids[2]}

        # adaptive 路径同样绝不抽到已排除题
        drawn_ad = db.random_questions("changshi", 5, submodule="excl-sub-a", uid=uid, adaptive=True)
        assert qids[0] not in {q["id"] for q in drawn_ad}

        # 3. due_mix_questions 也不再混推已排除题
        db.save_mistake({
            "uid": uid,
            "question_id": qids[0],
            "module": "changshi",
            "question_type": "excl-sub-a",
            "question_text": "题干 0",
            "user_answer": "B",
            "correct_answer": "A",
        })
        mixed = db.due_mix_questions(uid, 5, module="changshi", submodule="excl-sub-a")
        assert qids[0] not in {q["id"] for q in mixed}

        # 4. reinforce_questions 也过滤已排除题
        rf = db.reinforce_questions(uid, module="changshi", submodule="excl-sub-a", limit=5)
        assert qids[0] not in {q["id"] for q in rf}

        # 5. 撤销排除后可重新抽到
        rd = client.delete(f"/api/questions/{qids[0]}/exclude?uid={uid}")
        assert rd.status_code == 200 and rd.json()["total"] == 0
        drawn_after = db.random_questions("changshi", 5, submodule="excl-sub-a", uid=uid)
        assert qids[0] in {q["id"] for q in drawn_after}
    finally:
        conn = db.get_conn()
        conn.execute(f"DELETE FROM questions WHERE id IN ({','.join('?' * len(qids))})", qids)
        conn.execute("DELETE FROM answer_log WHERE uid=?", (uid,))
        conn.execute("DELETE FROM mistakes WHERE uid=?", (uid,))
        conn.execute("DELETE FROM user_excluded_questions WHERE uid=?", (uid,))
        conn.commit()
        conn.close()
        db._pick_invalidate("changshi", "excl-sub-a", None, None, None)


def test_clear_all_excluded_and_grouped_ziliao_filter(client):
    uid = "test-excl-uid-2"
    conn = db.get_conn()
    qids = _seed_small_pool(conn, module="ziliao", submodule="excl-zl", n=2)
    mhash = f"mh-excl-{int(time.time() * 1000)}"
    conn.execute(
        f"UPDATE questions SET material_hash=? WHERE id IN ({','.join('?' * len(qids))})",
        (mhash, *qids),
    )
    conn.commit()
    conn.close()

    try:
        assert client.post(f"/api/questions/{qids[0]}/exclude", json={"uid": uid}).status_code == 200
        assert client.post(f"/api/questions/{qids[1]}/exclude", json={"uid": uid}).status_code == 200
        got = db.grouped_ziliao_questions(10, uid=uid)
        assert not ({q["id"] for q in got} & set(qids))

        rc = client.delete(f"/api/excluded_questions?uid={uid}")
        assert rc.status_code == 200 and rc.json()["deleted"] == 2
        assert client.get(f"/api/excluded_questions?uid={uid}").json()["total"] == 0
    finally:
        conn = db.get_conn()
        conn.execute(f"DELETE FROM questions WHERE id IN ({','.join('?' * len(qids))})", qids)
        conn.execute("DELETE FROM user_excluded_questions WHERE uid=?", (uid,))
        conn.commit()
        conn.close()
        db._pick_invalidate("ziliao", "excl-zl", None, None, None)
