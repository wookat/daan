"""全栈原生多图支持（extra_imgs -> images[]）、[图] 解析抽题降权与错题源题下架标记回归测试。"""
import json
import time

from app import db


def test_multi_image_flows_through_import_api_mistakes_and_ssr(client):
    conn = db.get_conn()
    qtext = "2024年某省工业增加值与利润总额双图表测试题，问增速差？"
    conn.execute("DELETE FROM questions WHERE question=?", (qtext,))
    conn.execute("DELETE FROM mistakes WHERE uid='ummulti01'")
    conn.commit()
    conn.close()

    res = db.import_questions(
        [
            {
                "module": "ziliao",
                "submodule": "增长率",
                "question": qtext,
                "options": {"A": "1.2%", "B": "2.4%", "C": "3.6%", "D": "4.8%"},
                "answer": "B",
                "explanation": "定位图2可知2024年利润增速为8.4%，定位图1可知工业增加值增速为6.0%，差值为2.4个百分点。",
                "image": "/qimg/multi_c1.png",
                "extra_imgs": ["/qimg/multi_c2.png"],
                "source": "2024多图测试卷",
            }
        ]
    )
    assert res["inserted"] == 1

    conn = db.get_conn()
    row = conn.execute("SELECT id, disabled, extra_imgs FROM questions WHERE question=?", (qtext,)).fetchone()
    assert row is not None
    qid = row["id"]
    # 双图齐全后不再触发 R19_multi_chart_suspect，直接上架
    assert row["disabled"] == 0
    assert json.loads(row["extra_imgs"]) == ["/qimg/multi_c2.png"]
    conn.close()

    # 1) questions_by_ids & /api/search/question/{qid} 返回完整 images 数组
    items = db.questions_by_ids([qid])
    assert items[0]["image"] == "/qimg/multi_c1.png"
    assert items[0]["images"] == ["/qimg/multi_c1.png", "/qimg/multi_c2.png"]

    r_search = client.get(f"/api/search/question/{qid}")
    assert r_search.status_code == 200
    assert r_search.json()["images"] == ["/qimg/multi_c1.png", "/qimg/multi_c2.png"]

    # 2) SSR /tiku/q/{qid} 渲染全部两张图
    r_ssr = client.get(f"/tiku/q/{qid}")
    assert r_ssr.status_code == 200
    assert "/qimg/multi_c1.png" in r_ssr.text
    assert "/qimg/multi_c2.png" in r_ssr.text

    # 3) 错题本与复习接口携带 images 数组，且源题下架时标出 source_disabled=True
    mid = db.save_mistake(
        {
            "uid": "ummulti01",
            "question_id": qid,
            "module": "ziliao",
            "question_type": "增长率",
            "question_text": qtext,
            "user_answer": "A",
            "correct_answer": "B",
            "explanation": "解析",
        }
    )
    ms = db.list_mistakes(uid="ummulti01")
    hit = next(m for m in ms if m["id"] == mid)
    assert hit["images"] == ["/qimg/multi_c1.png", "/qimg/multi_c2.png"]
    assert hit["source_disabled"] is False

    conn = db.get_conn()
    conn.execute("UPDATE questions SET disabled=2 WHERE id=?", (qid,))
    conn.commit()
    conn.close()

    ms2 = db.list_mistakes(uid="ummulti01")
    hit2 = next(m for m in ms2 if m["id"] == mid)
    assert hit2["source_disabled"] is True

    # 清理
    conn = db.get_conn()
    conn.execute("DELETE FROM mistakes WHERE id=?", (mid,))
    conn.execute("DELETE FROM questions WHERE id=?", (qid,))
    conn.commit()
    conn.close()


def test_picker_deprioritizes_tu_placeholder_explanations_to_last_tier():
    conn = db.get_conn()
    sub = "测试降权题型_tu"
    conn.execute("DELETE FROM questions WHERE submodule=?", (sub,))
    opts = json.dumps({"A": "1", "B": "2", "C": "3", "D": "4"}, ensure_ascii=False)
    now = time.time()
    # 1) 有花生十三解析（最高优）
    c1 = conn.execute(
        "INSERT INTO questions (module, submodule, question, options, answer, explanation, hs_explanation, has_hs, is_real, disabled, updated_at) "
        "VALUES ('ziliao', ?, '降权测试题1_hs', ?, 'A', '原解析含[图]', '干净的花生十三方法解析', 1, 1, 0, ?)",
        (sub, opts, now),
    ).lastrowid
    # 2) 无花生十三解析但原解析干净（次优）
    c2 = conn.execute(
        "INSERT INTO questions (module, submodule, question, options, answer, explanation, hs_explanation, has_hs, is_real, disabled, updated_at) "
        "VALUES ('ziliao', ?, '降权测试题2_clean', ?, 'A', '干净的原解析无占位符', NULL, 0, 1, 0, ?)",
        (sub, opts, now),
    ).lastrowid
    # 3) 无花生十三解析且原解析含 [图]（最低优，兜底）
    c3 = conn.execute(
        "INSERT INTO questions (module, submodule, question, options, answer, explanation, hs_explanation, has_hs, is_real, disabled, updated_at) "
        "VALUES ('ziliao', ?, '降权测试题3_tu', ?, 'A', '根据公式[图]可得结果[图]', NULL, 0, 1, 0, ?)",
        (sub, opts, now),
    ).lastrowid
    conn.commit()
    conn.close()
    db._pick_invalidate("ziliao", sub, None, None, None, ())

    try:
        # 多次抽 2 题：绝不能抽到含 [图] 的 c3，必须优先给出 c1 与 c2
        for _ in range(8):
            picked = db.random_questions(module="ziliao", submodule=sub, limit=2, real_only=True)
            ids = {q["id"] for q in picked}
            assert ids == {c1, c2}, f"期望优先抽干净题 {(c1, c2)}，实际抽到 {ids}"

        # 抽满 3 题时 c3 仍可作为兜底被抽出（保留题池完整性）
        picked3 = db.random_questions(module="ziliao", submodule=sub, limit=3, real_only=True)
        assert {q["id"] for q in picked3} == {c1, c2, c3}
    finally:
        conn = db.get_conn()
        conn.execute("DELETE FROM questions WHERE id IN (?,?,?)", (c1, c2, c3))
        conn.commit()
        conn.close()
        db._pick_invalidate("ziliao", sub, None, None, None, ())
