"""2026-12-26 Track B2 全量审计修复回归测试（覆盖 11 项核心改造）。"""
import asyncio
import base64
import io
import json
import time
from pathlib import Path
from urllib.parse import quote

from fastapi import HTTPException
from pypdf import PdfReader  # pyright: ignore[reportMissingImports]

from app import db
from app.api import ai as ai_api
from app.api import auth as auth_mod
from app.services import engine
from app.services import interview
from app.services import kb
from app.services import llm
from app.services import report
from app.services import sse
from tests.conftest import seed_questions

ROOT = Path(__file__).resolve().parents[2]


def _sse_events(body: str) -> list[tuple[str, dict]]:
    out = []
    for block in body.split("\n\n"):
        if not block.strip():
            continue
        ev, data = "message", None
        for line in block.split("\n"):
            if line.startswith("event:"):
                ev = line[6:].strip()
            elif line.startswith("data:"):
                data = json.loads(line[5:].strip())
        out.append((ev, data))
    return out


# ---------- 1. Alembic 0006 & schema sync ----------

def test_schema_0006_tables_and_columns_present():
    conn = db.get_conn()
    try:
        sz_cols = db.table_cols(conn, "shizheng_questions")
        assert {"topic_id", "topic"} <= sz_cols
        assert db.table_exists(conn, "shizheng_daily_entries")
        sde_cols = db.table_cols(conn, "shizheng_daily_entries")
        assert {"day", "uid", "right", "total", "picks_json", "secs_json", "created_at"} <= sde_cols
        ivs_cols = db.table_cols(conn, "interview_sessions")
        assert "summary" in ivs_cols
    finally:
        conn.close()

    # 验证 alembic 0006 文件头与 revision 链
    mig = (ROOT / "backend" / "alembic" / "versions" / "0006_shizheng_interview_upgrade.py").read_text(encoding="utf-8")
    assert 'revision = "0006_shizheng_interview_upgrade"' in mig
    assert 'down_revision = "0005_shenlun_grading_upgrade"' in mig


# ---------- 2. AI 面试全字段透出 + summary 持久化 + 示范稿清洗 ----------

def test_interview_bank_demo_transcripts_cleaned():
    b = interview.bank()
    assert len(b["questions"]) == 100
    for q in b["questions"]:
        dt = q.get("demo_transcript") or ""
        assert dt.strip(), f"empty demo_transcript for qid={q['id']}"
        assert dt.count("：") <= 1, f"double colon in qid={q['id']}: {dt}"
        assert "落脚在落脚" not in dt
        assert "联系岗位：" not in dt
        assert "：对策：" not in dt
        assert "确保可持续，确保" not in dt


def test_interview_full_fields_summary_and_non_stream_regen(client, monkeypatch):
    uid = "test-b2-itv-uid"
    # 抽题返回 tags 与 framework
    r_draw = client.get(f"/api/interview/question?uid={uid}")
    assert r_draw.status_code == 200
    dq = r_draw.json()["question"]
    assert "tags" in dq and "framework" in dq
    assert isinstance(dq["framework"], list) and len(dq["framework"]) > 0

    # _review_prompt 注入 framework
    q0 = interview.question_by_id(dq["id"])
    msgs = interview._review_prompt(q0, "考生作答正文" * 10, {d: 7 for d in interview.DIMENSIONS}, "总评测试")
    assert "标准答题框架" in msgs[1]["content"]
    assert q0["framework"][0] in msgs[1]["content"]

    async def fake_chat_json(messages, fast=False, **kw):
        return {"scores": {d: 8 for d in interview.DIMENSIONS}, "summary": "结构清晰、落点扎实"}

    review_body = "【点评】" + "内容扎实逻辑清楚。" * 45

    def fake_stream(messages, **kw):
        async def gen():
            yield review_body
        return gen()

    async def fake_chat(messages, **kw):
        return review_body

    monkeypatch.setattr(llm, "chat_json", fake_chat_json)
    monkeypatch.setattr(llm, "chat_stream", fake_stream)
    monkeypatch.setattr(llm, "chat", fake_chat)
    monkeypatch.setattr(sse, "THINKING_TICK_SEC", 0.0)

    ans = "各位考官，我认为应立足实际、分层施策，做好群众工作与长效机制建设。"
    # 流式回答：done 事件包含 framework/tags/follow_up/demo_transcript/summary 且持久化 summary
    r_st = client.post("/api/interview/answer/stream", json={"uid": uid, "question_id": q0["id"], "answer": ans})
    assert r_st.status_code == 200
    evs = _sse_events(r_st.text)
    done_data = evs[-1][1]
    sid = done_data["session_id"]
    assert done_data["summary"] == "结构清晰、落点扎实"
    assert done_data["framework"] == q0["framework"]
    assert done_data["tags"] == q0["tags"]
    assert done_data["follow_up"] == q0["follow_up"]
    assert done_data["demo_transcript"] == q0["demo_transcript"]

    # 会话详情读出 summary + 题库扩展字段
    r_det = client.get(f"/api/interview/sessions/{sid}?uid={uid}")
    assert r_det.status_code == 200
    sess = r_det.json()["session"]
    assert sess["summary"] == "结构清晰、落点扎实"
    assert sess["framework"] == q0["framework"]
    assert sess["tags"] == q0["tags"]
    assert sess["follow_up"] == q0["follow_up"]
    assert sess["demo_transcript"] == q0["demo_transcript"]

    # 非流式回答接口同样返回完整字段
    r_ns = client.post("/api/interview/answer", json={"uid": uid, "question_id": q0["id"], "answer": ans})
    assert r_ns.status_code == 200
    ns = r_ns.json()
    assert ns["summary"] == "结构清晰、落点扎实"
    assert ns["framework"] == q0["framework"] and ns["demo_transcript"] == q0["demo_transcript"]

    # 非流式重新生成点评 POST /api/interview/sessions/{sid}/review
    sid_empty = interview._save_session(uid, q0, ans, 60, {d: 7 for d in interview.DIMENSIONS}, 70, "", "旧总评")
    r_reg = client.post(f"/api/interview/sessions/{sid_empty}/review", json={"uid": uid})
    assert r_reg.status_code == 200, r_reg.text
    rg = r_reg.json()
    assert rg["review"] == review_body
    assert rg["summary"] == "旧总评"
    assert rg["framework"] == q0["framework"]


# ---------- 3. 变式题池增强 + pool_tier='variant' 漏排修复 ----------

def test_variant_questions_difficulty_uid_filter_and_pool_exclusion(client):
    uid = "test-b2-var-uid"
    conn = db.get_conn()
    db._ensure_answer_log(conn)
    vg = "VG-B2-TEST-01"
    mhash = "mhash-b2-variant-test"
    opts = json.dumps({"A": "10", "B": "20", "C": "30", "D": "40"})
    qids = []
    for i in range(4):
        tier = "main" if i == 0 else "variant"
        cur = conn.execute(
            "INSERT INTO questions (module, submodule, question_type, question, options, answer, explanation, "
            "is_real, disabled, variant_group_id, pool_tier, material_hash, correct_ratio, attempt_count) "
            "VALUES ('ziliao','基期与现期','单选题',?,?, 'A', '解析', 1, 0, ?, ?, ?, 60, 50)",
            (f"B2 变式测试题 {i}：" + "给定资料内容" * 10, opts, vg, tier, mhash),
        )
        qids.append(cur.lastrowid)
    # 用户答对了 qids[1]，手动排除了 qids[2]
    conn.execute(
        "INSERT INTO answer_log (uid, created_at, question_id, module, correct, secs) VALUES (?,?,?,'ziliao',1,20)",
        (uid, time.time(), qids[1]),
    )
    conn.commit()
    conn.close()
    db.exclude_question(uid, qids[2])

    try:
        # 不带 uid：返回 3 道变式题且含 difficulty / difficulty_label
        r_all = client.get(f"/api/questions/{qids[0]}/variants?limit=5")
        assert r_all.status_code == 200
        items_all = r_all.json()["items"]
        assert {q["id"] for q in items_all} == {qids[1], qids[2], qids[3]}
        assert all("difficulty" in q and "difficulty_label" in q for q in items_all)
        assert items_all[0]["difficulty"] is not None

        # 带 uid：排除已答对 qids[1] 与已排除 qids[2]，仅剩 qids[3]
        r_u = client.get(f"/api/questions/{qids[0]}/variants?limit=5&uid={uid}")
        assert r_u.status_code == 200
        assert [q["id"] for q in r_u.json()["items"]] == [qids[3]]

        # grouped_ziliao_questions / daily_set_ids / _compose_paper 均排除 pool_tier='variant'
        variant_set = {qids[1], qids[2], qids[3]}
        db._daily_set_cache.clear()
        d_ids = set(db.daily_set_ids(db.cn_day()))
        assert d_ids.isdisjoint(variant_set)

        gz = db.grouped_ziliao_questions(limit=20)
        assert {q["id"] for q in gz}.isdisjoint(variant_set)

        pid = db._compose_paper("B2变式隔离", {"ziliao": 10}, 10, 15)
        p = db.get_exam_paper(pid)
        assert set(p["question_ids"]).isdisjoint(variant_set)
    finally:
        conn = db.get_conn()
        conn.execute(f"DELETE FROM questions WHERE id IN ({','.join('?' * len(qids))})", qids)
        conn.execute("DELETE FROM answer_log WHERE uid=?", (uid,))
        conn.execute("DELETE FROM user_excluded_questions WHERE uid=?", (uid,))
        conn.commit()
        conn.close()


# ---------- 4. 退役真题卷与 merged_into_pid 拦截 + canonical_id 对齐 ----------

def test_retired_paper_redirect_cycle_guard_and_canonical_counts(client):
    qids = seed_questions(6, modules=("yanyu",))
    conn = db.get_conn()
    db._ensure_exam_tables(conn)
    # 制造一道软折叠题 pointing -> qids[0]，并给 qids[0] 设置 law_status
    conn.execute("UPDATE questions SET law_status='deprecated' WHERE id=?", (qids[0],))
    cur = conn.execute(
        "INSERT INTO questions (module, submodule, question_type, question, options, answer, explanation, "
        "is_real, disabled, canonical_id) VALUES ('yanyu','中心理解','单选题','B2 折叠题干',?, 'A','解析',1,1,?)",
        (json.dumps({"A": "1", "B": "2"}), qids[0]),
    )
    folded_id = cur.lastrowid
    conn.commit()
    conn.close()

    # 有效 A 级目标卷（含折叠题 folded_id 与 qids[1..5]，应去重解析为 6 题）
    pid_target = db.upsert_exam_paper("B2 目标有效卷", "zhenti", 2025, "国考", [folded_id, *qids[1:6]], 120)
    pid_retired_ok = db.upsert_exam_paper("B2 退役合并卷", "retired", 2025, "国考", qids[:5], 120)
    pid_retired_dead = db.upsert_exam_paper("B2 退役无去向卷", "retired", 2020, "国考", qids[:5], 120)
    pid_tier_c = db.upsert_exam_paper("B2 C级残卷", "mokao", 2024, "国考", qids[:5], 120)
    pid_cyc_a = db.upsert_exam_paper("B2 环卷A", "retired", 2021, "国考", qids[:5], 120)
    pid_cyc_b = db.upsert_exam_paper("B2 环卷B", "retired", 2021, "国考", qids[:5], 120)

    conn = db.get_conn()
    conn.execute("UPDATE exam_papers SET merged_into_pid=?, tier='C' WHERE id=?", (pid_target, pid_retired_ok))
    conn.execute("UPDATE exam_papers SET tier='C' WHERE id IN (?,?)", (pid_retired_dead, pid_tier_c))
    conn.execute("UPDATE exam_papers SET merged_into_pid=? WHERE id=?", (pid_cyc_b, pid_cyc_a))
    conn.execute("UPDATE exam_papers SET merged_into_pid=? WHERE id=?", (pid_cyc_a, pid_cyc_b))
    conn.commit()
    conn.close()
    db._papers_cache.clear()

    # resolve_exam_paper 跟随合并 + 拦退役无目标/C级/循环
    assert db.resolve_exam_paper(pid_retired_ok)["id"] == pid_target
    assert db.resolve_exam_paper(pid_retired_dead) is None
    assert db.resolve_exam_paper(pid_tier_c) is None
    assert db.resolve_exam_paper(pid_cyc_a) is None

    # 列表过滤 tier C 且 canonical_id 题数对齐（6 题含 folded_id -> qids[0]）
    z_list = db.list_exam_papers(kind="zhenti")
    p_entry = next(p for p in z_list if p["id"] == pid_target)
    assert p_entry["n"] == 6 and p_entry["mods"].get("yanyu") == 6
    m_list = db.list_exam_papers(kind="mokao")
    assert all(p["id"] != pid_tier_c for p in m_list)

    # 搜索接口不返回 retired 与 tier=C 卷；单题搜索透出 law_status
    r_srch = client.get("/api/search?q=B2&type=paper")
    srch_pids = {p["id"] for p in r_srch.json()["papers"]}
    assert pid_target in srch_pids
    assert pid_retired_ok not in srch_pids and pid_tier_c not in srch_pids
    r_sq = client.get(f"/api/search/question/{qids[0]}")
    assert r_sq.status_code == 200 and r_sq.json()["law_status"] == "deprecated"

    # 试卷详情 / 开考 / 按卷练习统一走 resolve_exam_paper；下发题带 law_status
    r_det = client.get(f"/api/exam/papers/{pid_retired_ok}")
    assert r_det.status_code == 200 and r_det.json()["paper"]["id"] == pid_target
    assert client.get(f"/api/exam/papers/{pid_retired_dead}").status_code == 404
    assert client.get(f"/api/exam/papers/{pid_tier_c}").status_code == 404

    uid = "test-b2-exam-uid"
    r_start = client.post("/api/exam/start", json={"uid": uid, "paper_id": pid_retired_ok})
    assert r_start.status_code == 200
    assert r_start.json()["paper"]["id"] == pid_target
    assert any(it["id"] == qids[0] and it.get("law_status") == "deprecated" for it in r_start.json()["items"])
    assert client.post("/api/exam/start", json={"uid": uid, "paper_id": pid_retired_dead}).status_code == 404

    r_pq = client.get(f"/api/paper_questions?src=x&pid={pid_retired_ok}")
    assert r_pq.status_code == 200 and any(it["id"] == qids[0] for it in r_pq.json()["items"])
    assert client.get(f"/api/paper_questions?src=x&pid={pid_retired_dead}").status_code == 404

    # 交卷后 report / attempts 透出 merged_into_pid 与 tier
    aid = r_start.json()["attempt_id"]
    r_sub = client.post("/api/exam/submit", json={"uid": uid, "attempt_id": aid, "picks": {"1": "A"}})
    assert r_sub.status_code == 200
    r_rep = client.get(f"/api/exam/report/{aid}?uid={uid}")
    assert r_rep.status_code == 200
    assert "merged_into_pid" in r_rep.json()["paper"] and r_rep.json()["paper"]["tier"] == "A"
    att = db.get_exam_attempt(aid)
    assert "merged_into_pid" in att and att["tier"] == "A"
    atts = db.list_exam_attempts(uid)
    assert any(a["id"] == aid and a["tier"] == "A" and "merged_into_pid" in a for a in atts)


# ---------- 5. 错题本写侧、重练、PDF 导出、快照全链路 canonical_id ----------

def test_mistakes_canonical_full_pipeline_and_pdf_export(client):
    uid = "test-b2-canon-uid"
    conn = db.get_conn()
    db._ensure_mistake_uid(conn)
    db._ensure_answer_log(conn)
    opts = json.dumps({"A": "甲", "B": "乙", "C": "丙", "D": "丁"}, ensure_ascii=False)
    c1 = conn.execute(
        "INSERT INTO questions (module, submodule, tag3, question_type, question, options, answer, explanation, disabled) "
        "VALUES ('panduan','逻辑判断','PD-LJ-01','单选题','B2 规范主题干',?,'A','规范解析',0)",
        (opts,),
    ).lastrowid
    c_folded = conn.execute(
        "INSERT INTO questions (module, submodule, tag3, question_type, question, options, answer, explanation, disabled, canonical_id) "
        "VALUES ('panduan','旧题型','OLD-TAG','单选题','B2 折叠副题干',?,'A','副解析',1,?)",
        (opts, c1),
    ).lastrowid
    c_dead = conn.execute(
        "INSERT INTO questions (module, submodule, question_type, question, options, answer, explanation, disabled) "
        "VALUES ('panduan','逻辑判断','单选题','B2 彻底下架题',?,'A','无',1)",
        (opts,),
    ).lastrowid
    conn.commit()

    # resolve_canonical_qid / resolve_canonical_qids
    assert db.resolve_canonical_qid(conn, c_folded) == c1
    assert db.resolve_canonical_qids(conn, [c_folded, c1, c_dead]) == {c_folded: c1, c1: c1, c_dead: c_dead}
    conn.close()

    # 1) 写侧自动归一至 c1
    mid_new = db.save_mistake({
        "uid": uid, "question_id": c_folded, "module": "panduan",
        "question_text": "B2 折叠副题干", "user_answer": "B", "correct_answer": "A",
    })
    conn = db.get_conn()
    assert conn.execute("SELECT question_id FROM mistakes WHERE id=?", (mid_new,)).fetchone()["question_id"] == c1

    # 2) 人为塞一条历史遗留错题（指向 c_folded，未掌握）并将 mid_new 标为已掌握 → list_mistakes 去重保留未掌握那条且给 canonical_qid=c1
    conn.execute("UPDATE mistakes SET mastered=1 WHERE id=?", (mid_new,))
    mid_legacy = conn.execute(
        "INSERT INTO mistakes (created_at, module, question_type, question_text, user_answer, correct_answer, uid, question_id, mastered) "
        "VALUES (?,'panduan','逻辑判断','B2 折叠副题干旧文案','C','A',?,?,0)",
        (time.time() - 100, uid, c_folded),
    ).lastrowid
    conn.commit()
    conn.close()

    lst = db.list_mistakes(uid=uid)
    assert len(lst) == 1 and lst[0]["id"] == mid_legacy and lst[0]["canonical_qid"] == c1
    assert lst[0]["source_disabled"] is False

    # 3) due_reviews 返回 canonical_qid 且不重复
    due = db.due_reviews(uid=uid)
    assert len(due) == 1 and due[0]["canonical_qid"] == c1

    # 4) mistakes_redo 按 tag3/sub 兼容 canonical_id，并按规范 d['id'] 去重
    redo = db.mistakes_redo(uid=uid, tag3="PD-LJ-01")
    assert [q["id"] for q in redo["items"]] == [c1]

    # 5) _hydrate_review_snap 对折叠错题行不再误标 source_disabled=True
    snap = {"v": 1, "uid": uid, "ts": int(time.time()), "rIdx": 0, "items": [{"_ref": 1, "id": mid_legacy}]}
    db.save_review_cur(uid, json.dumps(snap))
    cur = db.get_review_cur(uid)
    assert cur and cur["snap"]["items"][0]["source_disabled"] is False
    assert cur["snap"]["items"][0]["canonical_qid"] == c1

    # 6) due_mix_questions 近 30 分钟答过规范题 c1 后不再混出折叠错题 mid_legacy
    db.save_answer_log(uid, [{"question_id": c1, "module": "panduan", "correct": False, "secs": 10}])
    assert db.due_mix_questions(uid, limit=5, module="panduan") == []

    # 7) api_export_pdf 归一 canonical_id + 去重保序 + 过滤 disabled!=0 + 映射 mistakes 批注 key
    r_pdf = client.post(
        "/api/export/pdf",
        json={
            "uid": uid,
            "question_ids": [c_folded, c1, c_dead],
            "mistakes": {str(c_folded): {"picked": "C", "reason": "概念不清"}},
            "answer_sheet": False,
        },
    )
    assert r_pdf.status_code == 200, r_pdf.text
    code = r_pdf.headers["X-Paper-Code"]
    exp = db.get_paper_export(code)
    assert exp["question_ids"] == [c1]
    txt = "".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(r_pdf.content)).pages)
    flat = "".join(txt.split())
    assert "B2规范主题干" in flat and "B2彻底下架题" not in flat
    assert "我的错答C" in flat and "错因：概念不清" in flat


# ---------- 6. 多选题练习进度 ----------

def test_practice_progress_accepts_multichoice(client):
    qids = seed_questions(3, modules=("changshi",))
    uid = "test-b2-multi-prog"
    r = client.post(
        "/api/practice/progress",
        json={"uid": uid, "qids": qids, "picks": {str(qids[0]): "DB", str(qids[1]): "ACD", str(qids[2]): "A"}},
    )
    assert r.status_code == 200, r.text
    res = client.get(f"/api/practice/resume?uid={uid}").json()
    assert res["picks"] == {str(qids[0]): "BD", str(qids[1]): "ACD", str(qids[2]): "A"}
    # 非法字符仍 400
    assert client.post("/api/practice/progress", json={"uid": uid, "qids": qids, "picks": {str(qids[0]): "AE"}}).status_code == 400
    assert client.post("/api/practice/progress", json={"uid": uid, "qids": qids, "picks": {str(qids[0]): ""}}).status_code == 400


# ---------- 7. merge_uid_rows 去重合并与保留较新状态 ----------

def test_merge_uid_rows_dedupes_mistakes_and_keeps_newer_state():
    qids = seed_questions(2, modules=("yanyu",))
    anon = "test-b2-merge-anon"
    target = "test-b2-merge-target"
    conn = db.get_conn()
    db._ensure_mistake_uid(conn)
    db._ensure_practice_progress(conn)
    db._ensure_review_cur(conn)
    db._ensure_user_profile(conn)
    now = time.time()
    # 同 question_id 错题：target times=2 wrc=1 next=now+5000；anon times=3 wrc=2 next=now+1000
    conn.execute(
        "INSERT INTO mistakes (created_at, uid, question_id, question_text, times, wrong_review_count, next_review, mastered) "
        "VALUES (?,?,?,?,2,1,?,0)",
        (now - 500, target, qids[0], "题A", now + 5000),
    )
    conn.execute(
        "INSERT INTO mistakes (created_at, uid, question_id, question_text, times, wrong_review_count, next_review, mastered) "
        "VALUES (?,?,?,?,3,2,?,0)",
        (now - 100, anon, qids[0], "题A", now + 1000),
    )
    # 仅按 question_text 匹配的手录错题
    conn.execute(
        "INSERT INTO mistakes (created_at, uid, question_id, question_text, times, wrong_review_count, next_review, mastered) "
        "VALUES (?,?,NULL,'手录同题干',1,0,?,0)",
        (now - 400, target, now + 3000),
    )
    conn.execute(
        "INSERT INTO mistakes (created_at, uid, question_id, question_text, times, wrong_review_count, next_review, mastered) "
        "VALUES (?,?,NULL,'手录同题干',2,1,?,0)",
        (now - 50, anon, now + 500),
    )
    # practice_progress: anon 较新 → 覆盖 target
    conn.execute(
        "INSERT OR REPLACE INTO practice_progress (uid, qids, picks, idx, updated_at) VALUES (?,?,?,?,?)",
        (target, json.dumps([qids[0]]), "{}", 0, now - 300),
    )
    conn.execute(
        "INSERT OR REPLACE INTO practice_progress (uid, qids, picks, idx, updated_at) VALUES (?,?,?,?,?)",
        (anon, json.dumps(qids), json.dumps({str(qids[0]): "A"}), 1, now),
    )
    # review_cur: target 较新 → 保留 target
    conn.execute(
        "INSERT OR REPLACE INTO review_cur (uid, snap, updated_at) VALUES (?,?,?)",
        (target, '{"v":1,"keep":"target"}', now),
    )
    conn.execute(
        "INSERT OR REPLACE INTO review_cur (uid, snap, updated_at) VALUES (?,?,?)",
        (anon, '{"v":1,"keep":"anon"}', now - 200),
    )
    # user_profile: anon 较新且仅改了 daily_goal，应覆盖 daily_goal 同时保留 target 已有 exam_type
    conn.execute(
        "INSERT OR REPLACE INTO user_profile (uid, exam_type, daily_goal, updated_at) VALUES (?,?,?,?)",
        (target, "国考", 20, now - 400),
    )
    conn.execute(
        "INSERT OR REPLACE INTO user_profile (uid, exam_type, daily_goal, updated_at) VALUES (?,?,?,?)",
        (anon, None, 50, now),
    )
    conn.commit()

    auth_mod.merge_uid_rows(conn, anon, target)
    conn.commit()

    m_qid = conn.execute("SELECT * FROM mistakes WHERE uid=? AND question_id=?", (target, qids[0])).fetchall()
    assert len(m_qid) == 1
    assert m_qid[0]["times"] == 5 and m_qid[0]["wrong_review_count"] == 3
    assert abs(m_qid[0]["next_review"] - (now + 1000)) < 1
    m_txt = conn.execute("SELECT * FROM mistakes WHERE uid=? AND question_text='手录同题干'", (target,)).fetchall()
    assert len(m_txt) == 1 and m_txt[0]["times"] == 3 and m_txt[0]["wrong_review_count"] == 1
    assert conn.execute("SELECT COUNT(*) FROM mistakes WHERE uid=?", (anon,)).fetchone()[0] == 0

    pp = conn.execute("SELECT idx, picks FROM practice_progress WHERE uid=?", (target,)).fetchone()
    assert pp["idx"] == 1 and json.loads(pp["picks"]) == {str(qids[0]): "A"}
    rc = conn.execute("SELECT snap FROM review_cur WHERE uid=?", (target,)).fetchone()
    assert "target" in rc["snap"]
    up = conn.execute("SELECT exam_type, daily_goal FROM user_profile WHERE uid=?", (target,)).fetchone()
    assert up["daily_goal"] == 50 and up["exam_type"] == "国考"
    conn.close()


# ---------- 8. 周报接入申论进展 ----------

def test_weekly_report_includes_shenlun_and_not_empty():
    uid = "test-b2-weekly-sl"
    from app.services.insights import _week_start
    ws = _week_start(time.time()) - 7 * 86400
    conn = db.get_conn()
    db._ensure_shenlun_answers(conn)
    sq_id = conn.execute(
        "INSERT OR IGNORE INTO shenlun_questions (exam_year, exam_region, paper, qtype, material, question, reference, disabled) "
        "VALUES (2025,'国考','B2周报申论卷','归纳概括','给定资料','请概括主要举措。','参考',0)"
    ).lastrowid
    if not sq_id:
        sq_id = conn.execute("SELECT id FROM shenlun_questions WHERE paper='B2周报申论卷'").fetchone()["id"]
    # 上周 1 次（60% = 12/20）
    conn.execute(
        "INSERT INTO shenlun_answers (uid, qid, answer, result, created_at, score, max_score, hit_rate, band) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (uid, sq_id, "上周作答", "评语", ws - 3600, 12.0, 20.0, 0.6, "二类"),
    )
    # 本周首次（14/20 = 70%）+ 二次改写（17/20 = 85%，gain=+3.0），均分 77.5%，同比 +17.5%
    first_id = conn.execute(
        "INSERT INTO shenlun_answers (uid, qid, answer, result, created_at, score, max_score, hit_rate, band, report_json) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            uid, sq_id, "本周初稿", "", ws + 3600, 14.0, 20.0, 0.7, "二类",
            json.dumps({"point_hits": [{"status": "miss", "summary": "遗漏基层协同治理要点"}], "top_fixes": ["条理再分总概括"]}, ensure_ascii=False),
        ),
    ).lastrowid
    conn.execute(
        "INSERT INTO shenlun_answers (uid, qid, answer, result, created_at, score, max_score, hit_rate, band, parent_id) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (uid, sq_id, "本周改写稿", "", ws + 7200, 17.0, 20.0, 0.85, "一类", first_id),
    )
    conn.commit()
    conn.close()

    rep = report._build(uid, ws)
    assert rep is not None and rep["status"] == "ok"
    sl = rep["shenlun"]
    assert sl["count"] == 2 and sl["graded"] == 2
    assert sl["avg_pct"] == 77.5 and sl["prev_avg_pct"] == 60.0 and sl["delta_avg_pct"] == 17.5
    assert sl["rewrite_gain"] == 3.0
    assert sl["by_type"][0]["qtype"] == "归纳概括" and sl["by_type"][0]["count"] == 2
    assert "遗漏基层协同治理要点" in sl["top_issues"]


# ---------- 9. 每日时政全链路升级 ----------

def test_shizheng_topic_dedup_month_checkin_hydration_and_kb(client):
    # 1) 种子已同步 topic_id / topic（公开开源仓无私有 shizheng_bank.jsonl 时自动注入 10 道合成示例题）
    conn = db.get_conn()
    has_tid = conn.execute("SELECT COUNT(*) FROM shizheng_questions WHERE topic_id IS NOT NULL AND topic_id!=''").fetchone()[0]
    seeded_demo = False
    if has_tid == 0:
        seeded_demo = True
        now = time.time()
        for idx in range(1, 11):
            conn.execute(
                "INSERT INTO shizheng_questions (date, question, options, answer, explanation, source_note, created_at, topic_id, topic) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    f"2026-03-{idx:02d}",
                    f"开源示例时政题 {idx}：以下关于公共治理与数字服务的表述正确的是？",
                    json.dumps({"A": "坚持以人民为中心", "B": "选项B", "C": "选项C", "D": "选项D"}, ensure_ascii=False),
                    "A",
                    "开源示例解析：坚持以人民为中心的发展思想。",
                    "MIT开源示例",
                    now,
                    f"demo-sz-topic-{idx:02d}",
                    f"示例专题{idx}",
                ),
            )
        conn.commit()
        has_tid = conn.execute("SELECT COUNT(*) FROM shizheng_questions WHERE topic_id IS NOT NULL AND topic_id!=''").fetchone()[0]
    conn.close()
    assert has_tid > 0

    # 2) 未来日期钳制为今日 + 同专题去重（10 题应有 10 个不同 topic_id）+ 确定性
    today = db.cn_day()
    r1 = client.get("/api/shizheng/daily?date=2099-12-31&limit=10")
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["date"] == today and len(d1["items"]) == 10
    tids = [it["topic_id"] for it in d1["items"] if it.get("topic_id")]
    assert len(tids) == len(set(tids))
    r2 = client.get(f"/api/shizheng/daily?date={today}&limit=10")
    assert [it["id"] for it in r2.json()["items"]] == [it["id"] for it in d1["items"]]

    # 3) month 筛选
    rm = client.get("/api/shizheng/daily?month=2026-03&limit=10")
    assert rm.status_code == 200
    assert len(rm.json()["items"]) > 0
    assert all((it["date"] or "").startswith("2026-03") for it in rm.json()["items"])
    assert client.get("/api/shizheng/daily?month=bad-month").status_code == 400

    # 4) 云端打卡 submit / status（dict 按 qid 映射 & 兼容数组）
    uid = "test-b2-sz-checkin"
    assert client.get(f"/api/shizheng/status?uid={uid}").json()["done"] is False
    rs = client.post(
        "/api/shizheng/submit",
        json={"uid": uid, "right": 8, "total": 10, "picks": {"101": "a", "102": "C"}, "secs": {"101": 12}},
    )
    assert rs.status_code == 200 and rs.json()["done"] is True
    st = client.get(f"/api/shizheng/status?uid={uid}").json()
    assert st["done"] is True and st["right"] == 8 and st["total"] == 10
    assert st["picks"] == {"101": "A", "102": "C"} and st["secs"] == {"101": 12}

    # 5) 错题本水合还原真实时政题选项
    sz_q = d1["items"][0]
    mid = db.save_mistake({
        "uid": uid, "question_id": sz_q["id"], "module": "时政",
        "question_text": sz_q["question"] + "\nA.占位 B.占位",
        "user_answer": "A", "correct_answer": sz_q["answer"],
    })
    mlist = db.list_mistakes(uid=uid)
    m_sz = next(m for m in mlist if m["id"] == mid)
    assert m_sz["options"] == sz_q["options"]
    assert m_sz["question_text"] == sz_q["question"]

    # 6) kb.MODULES["时政"] 路由有效
    assert "时政" in kb.MODULES
    assert len(kb.load_method_text_for("时政", "中央一号文件乡村振兴")) > 0

    if seeded_demo:
        conn = db.get_conn()
        conn.execute("DELETE FROM shizheng_questions WHERE topic_id LIKE 'demo-sz-topic-%'")
        conn.commit()
        conn.close()


# ---------- 10. AI 拍题接口与缓存加固 ----------

def test_ai_explain_images_b64_limit_qid_cache_bypass_and_downvote_breaker(client, monkeypatch):
    # 1) images_b64 > 8MB 明确 400（HTTP 层受 Starlette 1MB 表单字段上限保护，业务层 _collect_images 另行拦截 >8MB）
    huge_b64 = base64.b64encode(b"\x00" * (8 * 1024 * 1024 + 32)).decode()
    payload_str = json.dumps([{"data": huge_b64, "mime": "image/png"}])
    r_big = client.post("/api/explain", data={"images_b64": payload_str})
    assert r_big.status_code == 400
    try:
        asyncio.run(ai_api._collect_images(None, payload_str))
        raise AssertionError("expected 400 HTTPException for >8MB images_b64")
    except HTTPException as exc:
        assert exc.status_code == 400 and "8MB" in str(exc.detail)

    # 2) get_explain_cache 踩数熔断（down>=3 and down>up）
    k_trip = "b2-trip-key"
    db.save_explain_cache(k_trip, {"module": "yanyu", "question_text": "熔断测试题"}, "旧错解析")
    assert db.get_explain_cache(k_trip) is not None
    for _ in range(3):
        db.rate_explain(k_trip, False)
    assert db.get_explain_cache(k_trip) is None
    # 获赞反超后不熔断
    for _ in range(3):
        db.rate_explain(k_trip, True)
    assert db.get_explain_cache(k_trip) is not None
    # 再次熔断后重新 save_explain_cache 会复位计数，新解析可再次命中
    db.rate_explain(k_trip, False)
    assert db.get_explain_cache(k_trip) is None
    db.save_explain_cache(k_trip, {"module": "yanyu", "question_text": "熔断测试题"}, "新正确解析")
    assert db.get_explain_cache(k_trip)["explanation"] == "新正确解析"

    # 3) api_explain 与 api_explain_stream 携带 question_id 时跳过前置裸缓存（qid=None），走题库 known_answer
    qid = seed_questions(1, modules=("ziliao",))[0]
    conn = db.get_conn()
    qrow = conn.execute("SELECT question, options FROM questions WHERE id=?", (qid,)).fetchone()
    conn.close()
    opts = json.loads(qrow["options"])
    text = qrow["question"] + "\n" + " ".join(f"{k}.{v}" for k, v in opts.items())

    from app.api.deps import cache_key
    rk = cache_key(text, "B")
    db.save_explain_cache(rk, {"module": "ziliao", "question_text": text, "user_answer": "B", "qid": None}, "裸缓存错误答案")

    seen: list[dict] = []

    def fake_explain_stream(extracted, user_answer=None, with_thinking=False):
        seen.append(extracted)
        async def gen():
            yield "【答案】A｜【方法】题库直通｜【一句话】按标准答案A讲解"
        return gen()

    async def fake_explain(extracted, user_answer=None):
        seen.append(extracted)
        return "【答案】A｜【方法】题库直通｜【一句话】非流式标准答案A"

    monkeypatch.setattr(engine, "explain_stream", fake_explain_stream)
    monkeypatch.setattr(engine, "explain", fake_explain)
    monkeypatch.setattr(ai_api, "check_access", lambda *_a, **_k: None)
    monkeypatch.setattr(ai_api, "rl", lambda *_a, **_k: None)

    r_stream = client.post("/api/explain/stream", data={"text": text, "user_answer": "B", "question_id": str(qid)})
    assert r_stream.status_code == 200
    evs = _sse_events(r_stream.text)
    assert evs[0][1]["cached"] is False and evs[0][1]["qid"] == qid
    assert seen and seen[-1]["known_answer"] == "A"

    # 再次请求同一 question_id 此时应命中已写回 qid 的缓存
    r_exp = client.post("/api/explain", data={"text": text, "user_answer": "B", "question_id": str(qid)})
    assert r_exp.status_code == 200
    assert r_exp.json()["cached"] is True and r_exp.json()["qid"] == qid


# ---------- 11. 源站同构挂载 + 申论 SEO rubric_json & 单题页 + llms.txt + 边缘策略 ----------

def test_origin_mounts_shenlun_seo_rubric_llms_and_edge(client):
    # 1) /lp-assets 与 /app 源站同构挂载
    if (ROOT / "landing" / "lp-assets" / "logo.svg").exists():
        assert client.get("/lp-assets/logo.svg").status_code == 200
    if (ROOT / "frontend-uni" / "dist" / "build" / "h5" / "index.html").exists():
        assert client.get("/app/").status_code == 200

    # 2) 申论 SEO rubric_json 渲染 + 单题 SSR 页 /tiku/shenlun/q/{qid}
    rubric = {
        "max_score": 25,
        "word_min": 250,
        "word_max": 350,
        "material_refs": ["给定资料1", "给定资料2"],
        "doc_type": "倡议书",
        "topic_tags": ["数字乡村", "基层治理"],
        "points": [
            {"category": "背景意义", "summary": "数字赋能乡村产业振兴", "score": 10},
            {"category": "具体举措", "summary": "完善冷链物流与电商培训", "score": 15},
        ],
    }
    conn = db.get_conn()
    cur = conn.execute(
        "INSERT OR REPLACE INTO shenlun_questions "
        "(exam_year, exam_region, paper, qtype, material, question, reference, disabled, rubric_json) "
        "VALUES (2025,'国考','2025年B2申论测试卷','贯彻执行','给定资料1：数字乡村建设成效显著。',"
        "'请根据给定资料1-2草拟一份倡议书。','参考范文正文。',0,?)",
        (json.dumps(rubric, ensure_ascii=False),),
    )
    sq_id = cur.lastrowid
    conn.commit()
    conn.close()

    try:
        r_paper = client.get(f"/tiku/shenlun/p/{quote('2025年B2申论测试卷')}/")
        assert r_paper.status_code == 200
        for tok in ("满分 25 分", "250–350 字", "给定资料1、给定资料2", "文种：倡议书", "采分点 2 项", "数字乡村"):
            assert tok in r_paper.text
        assert '"keywords"' in r_paper.text

        r_q = client.get(f"/tiku/shenlun/q/{sq_id}")
        assert r_q.status_code == 200
        assert '"@type": "LearningResource"' in r_q.text
        assert "给定资料1：数字乡村建设成效显著" in r_q.text
        assert "数字赋能乡村产业振兴" in r_q.text
        assert f'/app/#/pkgA/shenlun/shenlun?id={sq_id}' in r_q.text
        # 带尾部斜杠 301 到规范路径，不存在 404
        r_slash = client.get(f"/tiku/shenlun/q/{sq_id}/", follow_redirects=False)
        assert r_slash.status_code == 301 and r_slash.headers["location"].endswith(f"/tiku/shenlun/q/{sq_id}")
        assert client.get("/tiku/shenlun/q/999999999").status_code == 404
    finally:
        conn = db.get_conn()
        conn.execute("DELETE FROM shenlun_questions WHERE id=?", (sq_id,))
        conn.commit()
        conn.close()

    # 3) llms.txt & llms-full.txt 含申论 2.0 卖点且不泄露 /tiku/时政/
    for path in ("/llms.txt", "/llms-full.txt"):
        txt = client.get(path).text
        assert "/tiku/时政/" not in txt
        for kw in ("手写方格纸 OCR", "大作文立意速审", "自由题批改", "逐句红笔批注", "采分点原文溯源"):
            assert kw in txt, f"{kw} missing from {path}"

    # 4) edge-policy.js & _headers 静态核验（私有 daan-ops 仓存在时校验）
    edge_path = ROOT / "deploy" / "cf-pages" / "functions" / "edge-policy.js"
    headers_path = ROOT / "deploy" / "cf-pages" / "_headers"
    if edge_path.exists():
        edge_js = edge_path.read_text(encoding="utf-8")
        assert '"/api/shenlun/recommend_materials"' in edge_js
    if headers_path.exists():
        headers_txt = headers_path.read_text(encoding="utf-8")
        assert "/app/precache.json" in headers_txt and "Cache-Control: no-cache" in headers_txt
