"""申论批改 2.0 全面单测：材料精准切片、确定性体检、五题型结构化报告、SSE、OCR、提纲速审、自由题、二改提分与套卷估分。"""
import asyncio
import base64
import json

import pytest

from app import db
from app.api import shenlun as shenlun_api
from app.services import llm
from app.services import shenlun_grader as grader
from app.services import sse

PFX = "test-slv2-"


@pytest.fixture(autouse=True)
def _bypass_shenlun_rl(monkeypatch):
    """隔离单测同 IP 频控计数，避免多组申论接口测试连跑触发 429。"""
    monkeypatch.setattr(shenlun_api, "rl", lambda *a, **k: None)


def _cleanup():
    conn = db.get_conn()
    db._ensure_shenlun_answers(conn)
    conn.execute("DELETE FROM shenlun_answers WHERE uid LIKE ?", (PFX + "%",))
    conn.execute("DELETE FROM shenlun_questions WHERE paper LIKE ?", (PFX + "%",))
    conn.execute("DELETE FROM shenlun_materials WHERE topic LIKE ?", (PFX + "%",))
    conn.execute("DELETE FROM shenlun_notes WHERE uid LIKE ?", (PFX + "%",))
    conn.commit()
    conn.close()


def _seed_questions():
    conn = db.get_conn()
    db._ensure_shenlun_answers(conn)
    mat = (
        "材料1(308056)\n某市推进老旧小区改造，通过加装电梯、增设停车位、引入专业物业显著改善人居环境。\n\n"
        "材料2(308057)\nA县推进政务服务“一网通办”，精简审批环节50%，推行跨省通办和“办不成事”反映窗口。\n\n"
        "材料3(308058)\n绿水青山就是金山银山。该厂区种植5000多株乡土阔叶树，建设垂直绿墙，屋顶光伏年发电91万千瓦时。"
    )
    rubric_q1 = {
        "version": 1,
        "max_score": 20,
        "word_min": 0,
        "word_max": 250,
        "material_refs": [3],
        "doc_type": "",
        "format_spec": {"style": "none", "need_title": False, "need_salutation": False, "need_sign": False, "need_date": False, "format_weight": 0, "role": ""},
        "logic_weight": 2.0,
        "points": [
            {"id": "P1", "category": "环境绿", "summary": "厂区绿化与生态景观", "keywords": ["5000多株", "乡土阔叶树", "垂直绿墙"], "weight": 9.0, "material_no": 3, "source_quote": "该厂区种植5000多株乡土阔叶树，建设垂直绿墙"},
            {"id": "P2", "category": "能源绿", "summary": "屋顶光伏清洁发电", "keywords": ["屋顶光伏", "91万千瓦时"], "weight": 9.0, "material_no": 3, "source_quote": "屋顶光伏年发电91万千瓦时"},
        ],
        "essay_spec": {"core_thesis": "", "must_anchor": [], "off_topic_traps": [], "sub_theses": [], "structure_hint": ""},
        "sample_answer": "一、环境绿：种植5000多株乡土阔叶树，建设垂直绿墙。二、能源绿：屋顶光伏年发电91万千瓦时。",
        "topic_tags": [PFX + "绿色发展"],
    }
    rubric_q2 = {
        "version": 1,
        "max_score": 40,
        "word_min": 800,
        "word_max": 1000,
        "material_refs": [1, 2, 3],
        "doc_type": "",
        "format_spec": {"style": "none", "need_title": False, "need_salutation": False, "need_sign": False, "need_date": False, "format_weight": 0, "role": ""},
        "logic_weight": 0,
        "points": [],
        "essay_spec": {
            "core_thesis": "以精细治理与绿色创新共绘高质量发展新图景",
            "must_anchor": ["精细治理", "绿色发展"],
            "off_topic_traps": ["只谈环保忽视民生治理"],
            "sub_theses": ["民生温度体现治理精度", "数字赋能提升服务效能", "绿色转型厚植发展底色"],
            "structure_hint": "五段三分式",
            "band_thresholds": {"一类文": "34-40", "二类文": "27-33", "三类文": "20-26", "四类文": "0-19"},
        },
        "sample_answer": "标题：以精细治理与绿色转型共绘高质量发展画卷……",
        "topic_tags": [PFX + "绿色发展"],
    }
    cur = conn.execute(
        "INSERT INTO shenlun_questions (exam_year, exam_region, paper, qtype, material, question, reference, notes, import_batch, disabled, rubric_json) "
        "VALUES (2025, '国考', ?, '归纳概括', ?, '1.根据“给定资料3”，概括该厂区绿色发展的具体做法。（20分）不超过250字。', '1.环境绿：种植5000多株乡土阔叶树，建设垂直绿墙。2.能源绿：屋顶光伏发电91万千瓦时。', '', 'test', 0, ?)",
        (PFX + "2025测试卷", mat, json.dumps(rubric_q1, ensure_ascii=False)),
    )
    q1 = cur.lastrowid
    cur2 = conn.execute(
        "INSERT INTO shenlun_questions (exam_year, exam_region, paper, qtype, material, question, reference, notes, import_batch, disabled, rubric_json) "
        "VALUES (2025, '国考', ?, '大作文', ?, '2.结合给定资料，围绕“治理与绿色共生”写一篇议论文。（40分）800-1000字。', '中心论点：统筹精细治理与绿色发展。', '', 'test', 0, ?)",
        (PFX + "2025测试卷", mat, json.dumps(rubric_q2, ensure_ascii=False)),
    )
    q2 = cur2.lastrowid
    conn.execute(
        "INSERT OR IGNORE INTO shenlun_materials (type, topic, content, source, import_batch, disabled) VALUES (?,?,?,?,?,0)",
        ("金句", PFX + "绿色发展", "绿水青山就是金山银山，绿色是高质量发展的底色。", "测试库", "test"),
    )
    conn.commit()
    conn.close()
    return q1, q2


def test_material_slicer_and_prechecks():
    mat = "材料1(308056)\n第一则内容。\n\n材料2(308057)\n第二则内容。\n\n材料3(308058)\n第三则核心内容。"
    sliced, refs = grader.extract_relevant_materials(mat, "根据“给定资料3”，概括做法。（15分）", "归纳概括")
    assert refs == [3]
    assert "第三则核心内容" in sliced
    assert "第一则内容" not in sliced
    assert "(308058)" not in sliced

    # 无效短答拦截
    assert grader.validate_answer_input("牛", "归纳概括") is not None
    assert grader.validate_answer_input("啊啊啊啊啊啊啊啊啊啊啊啊啊啊啊", "归纳概括") is not None
    assert grader.validate_answer_input("简短几十字的大作文开头测试", "大作文") is not None
    assert grader.validate_answer_input("一、种植乡土阔叶树建设垂直绿墙；二、屋顶光伏发电并网。", "归纳概括") is None

    # 字数核验
    wc_over = grader.check_word_count("字" * 280, "归纳概括", 0, 250)
    assert wc_over["status"] == "over" and wc_over["deduction"] >= 1.0
    wc_opt = grader.check_word_count("字" * 220, "归纳概括", 0, 250)
    assert wc_opt["status"] == "optimal" and wc_opt["deduction"] == 0.0

    # 公文全格式核验
    spec = grader.detect_doc_format("请拟写一份关于垃圾分类的倡议书。（25分）", "贯彻执行")
    assert spec["applicable"] and spec["style"] == "full" and spec["need_sign"] and spec["need_date"]
    fc_bad = grader.check_doc_format("我们应该做好垃圾分类，保护环境。", spec)
    assert fc_bad["deduction"] > 0
    fc_ok = grader.check_doc_format(
        "关于推进垃圾分类的倡议书\n\n广大市民朋友：\n  一、分类投放。\n  二、绿色生活。\n\nXX社区居委会\n2025年5月1日",
        spec,
    )
    assert fc_ok["deduction"] == 0.0


def test_grade_and_rewrite_and_stream_and_paper_summary(client, monkeypatch):
    _cleanup()
    q1, q2 = _seed_questions()
    uid = PFX + "u1"

    # 1. 短答被硬拦截（不调 LLM）
    r_short = client.post("/api/shenlun/grade", json={"qid": q1, "answer": "牛", "uid": uid})
    assert r_short.status_code == 400

    # 2. 首次作答 + 结构化批改 + 真实材料传入校验
    seen_prompts = []

    async def fake_chat(messages, **kw):
        seen_prompts.append(messages[-1]["content"])
        if len(seen_prompts) == 1:
            return json.dumps({
                "score": 11.0,
                "max_score": 20,
                "band": "中等",
                "summary": "命中环境绿要点，但完全遗漏能源绿屋顶光伏。",
                "dimensions": [
                    {"name": "采分点覆盖", "score": 9.0, "max": 18, "comment": "漏P2能源绿"},
                    {"name": "条理与规范", "score": 2.0, "max": 2, "comment": "条理清楚"},
                ],
                "point_hits": [
                    {"id": "P1", "category": "环境绿", "summary": "厂区绿化与生态景观", "status": "hit", "earned": 9.0, "weight": 9.0, "matched_keywords": ["乡土阔叶树", "垂直绿墙"], "missing_keywords": ["5000多株"], "material_no": 3, "source_quote": "该厂区种植5000多株乡土阔叶树，建设垂直绿墙", "comment": "准确命中"},
                    {"id": "P2", "category": "能源绿", "summary": "屋顶光伏清洁发电", "status": "miss", "earned": 0.0, "weight": 9.0, "matched_keywords": [], "missing_keywords": ["屋顶光伏", "91万千瓦时"], "material_no": 3, "source_quote": "屋顶光伏年发电91万千瓦时", "comment": "完全遗漏"},
                ],
                "sentence_annotations": [
                    {"text": "1.厂区种植乡土阔叶树并建垂直绿墙。", "mark": "ok", "label": "踩点", "note": "命中P1，可补“5000多株”", "point_id": "P1"},
                ],
                "upgraded_answer": "一、环境绿：种植5000多株乡土阔叶树，建设垂直绿墙。\n二、能源绿：推进屋顶光伏发电，年发电91万千瓦时。",
                "top_fixes": ["补充材料3中屋顶光伏年发电91万千瓦时要点（+9分）"],
            }, ensure_ascii=False)
        return json.dumps({
            "score": 19.0,
            "max_score": 20,
            "band": "优秀",
            "summary": "二改成功补全能源绿核心要点，两项全中！",
            "dimensions": [
                {"name": "采分点覆盖", "score": 17.5, "max": 18, "comment": "全覆盖"},
                {"name": "条理与规范", "score": 1.5, "max": 2, "comment": "规范简明"},
            ],
            "point_hits": [
                {"id": "P1", "category": "环境绿", "summary": "厂区绿化", "status": "hit", "earned": 9.0, "weight": 9.0, "matched_keywords": ["5000多株", "垂直绿墙"], "missing_keywords": [], "material_no": 3, "source_quote": "该厂区种植5000多株乡土阔叶树，建设垂直绿墙", "comment": "全中"},
                {"id": "P2", "category": "能源绿", "summary": "屋顶光伏", "status": "hit", "earned": 8.5, "weight": 9.0, "matched_keywords": ["屋顶光伏", "91万千瓦时"], "missing_keywords": [], "material_no": 3, "source_quote": "屋顶光伏年发电91万千瓦时", "comment": "精准补齐"},
            ],
            "sentence_annotations": [],
            "upgraded_answer": "一、环境绿：种植5000多株乡土阔叶树，建垂直绿墙。二、能源绿：屋顶光伏年发电91万千瓦时。",
            "top_fixes": ["保持材料原词习惯"],
        }, ensure_ascii=False)

    monkeypatch.setattr(llm, "chat", fake_chat)

    r1 = client.post("/api/shenlun/grade", json={
        "qid": q1,
        "answer": "1.厂区种植乡土阔叶树并建垂直绿墙，美化降温改善环境。",
        "uid": uid,
    })
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["report"]["score"] == 11.0
    assert d1["report"]["hit_rate"] == 0.5
    assert "【参考得分】" in d1["result"]
    assert d1["recommended_materials"] and d1["recommended_materials"][0]["topic"] == PFX + "绿色发展"
    # 核心断言：真实材料3已进入 prompt，而无关材料1未混入！
    assert "屋顶光伏年发电91万千瓦时" in seen_prompts[0]
    assert "老旧小区改造" not in seen_prompts[0]

    # 3. 二改重批：传 parent_id 计算 score_delta
    r2 = client.post("/api/shenlun/grade", json={
        "qid": q1,
        "answer": "1.环境绿：厂区种植5000多株乡土阔叶树，建设垂直绿墙。2.能源绿：屋顶光伏年发电91万千瓦时。",
        "uid": uid,
        "parent_id": d1["answer_id"],
    })
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["score_delta"] == 8.0
    assert d2["report"]["prev_score"] == 11.0

    # 4. 统计接口验证趋势与二改均涨幅
    st = client.get("/api/shenlun/stats", params={"uid": uid}).json()
    assert st["total"] == 2
    assert st["rewrite_gain"] == 8.0
    assert len(st["trend"]) == 2
    assert st["by_type"][0]["avg_score"] == 15.0

    # 5. SSE 流式批改验证 precheck -> report -> done
    with client.stream("POST", "/api/shenlun/grade/stream", json={
        "qid": q1,
        "answer": "1.环境绿：种植5000多株乡土阔叶树建垂直绿墙。2.能源绿：屋顶光伏年发电91万千瓦时。",
        "uid": uid,
    }) as resp:
        assert resp.status_code == 200
        body = "".join(resp.iter_text())
    assert "event: precheck" in body
    assert "event: report" in body
    assert "event: done" in body

    # 6. 套卷估分汇总验证
    ps = client.get("/api/shenlun/paper_summary", params={"uid": uid, "paper": PFX + "2025测试卷"}).json()
    assert ps["total_questions"] == 2
    assert ps["done_questions"] == 1
    assert ps["paper_max"] == 60.0
    assert ps["earned_score"] == 19.0
    assert ps["estimated_total"] == 57.0

    _cleanup()


def test_outline_check_ocr_and_free_grade(client, monkeypatch):
    _cleanup()
    _, q2 = _seed_questions()
    uid = PFX + "u2"

    async def fake_chat(messages, **kw):
        content = messages[-1]["content"]
        if isinstance(content, list):
            return json.dumps({
                "text": "一、加强绿色低碳转型。\n二、优化基层治理效能。",
                "uncertain_spans": [{"word": "效能", "suggestion": "请核对是否为“效力”"}],
                "neatness_score": 4,
                "neatness_note": "字迹工整，分段清晰，涂改较少。",
            }, ensure_ascii=False)
        if "立意审定专家" in (messages[0]["content"] if messages else ""):
            return json.dumps({
                "verdict": "准确深刻",
                "predicted_band": "一类文潜力",
                "title_comment": "标题对仗工整",
                "thesis_comment": "紧扣精细治理与绿色共生双核心",
                "sub_theses_feedback": [{"index": 1, "original": "精细治理厚植民生底色", "status": "ok", "comment": "切题"}],
                "logic_structure": "并列清晰",
                "improved_outline": {"title": "以精细治理绘就绿色共生画卷", "thesis": "统筹精细治理与绿色发展", "sub_theses": ["分1", "分2", "分3"]},
                "writing_tips": ["结合材料3光伏案例展开论证"],
            }, ensure_ascii=False)
        return json.dumps({
            "score": 13.0,
            "max_score": 15,
            "band": "优秀",
            "summary": "自由题批改准确，要点覆盖全面。",
            "dimensions": [{"name": "采分点", "score": 13.0, "max": 15, "comment": "准确"}],
            "point_hits": [{"id": "P1", "category": "数字治理", "summary": "一网通办减环节", "status": "hit", "earned": 13.0, "weight": 15.0, "matched_keywords": ["一网通办"], "missing_keywords": [], "material_no": 1, "source_quote": "推行一网通办", "comment": "命中"}],
            "sentence_annotations": [],
            "upgraded_answer": "推行一网通办，精简审批环节50%。",
            "top_fixes": ["补充跨省通办细节"],
        }, ensure_ascii=False)

    monkeypatch.setattr(llm, "chat", fake_chat)

    # 1. 大作文提纲速审
    ro = client.post("/api/shenlun/outline_check", json={
        "qid": q2,
        "title": "治理与绿色共生",
        "thesis": "以精细治理和绿色发展共绘高质量发展图景",
        "sub_theses": ["精细治理厚植民生底色", "绿色创新赋能产业升级"],
        "uid": uid,
    })
    assert ro.status_code == 200
    assert ro.json()["verdict"] == "准确深刻"

    # 2. 手写拍照 OCR
    b64 = base64.b64encode(b"\xff\xd8\xff\xe0fakejpeg").decode()
    r_ocr = client.post("/api/shenlun/ocr", data={
        "images_b64": json.dumps([{"data": b64, "mime": "image/jpeg"}]),
        "uid": uid,
    })
    assert r_ocr.status_code == 200
    assert "绿色低碳转型" in r_ocr.json()["text"]
    assert r_ocr.json()["neatness_score"] == 4

    # 3. 自由粘贴模考题批改
    rf = client.post("/api/shenlun/grade_free", json={
        "qtype": "归纳概括",
        "question": "请概括A县优化政务服务的做法。（15分）不超过150字。",
        "material": "材料1：A县推行一网通办，精简审批环节50%，设立办不成事反映窗口。",
        "answer": "A县推行一网通办，精简审批环节一半，并设立办不成事反映窗口解决群众难题。",
        "max_score": 15,
        "word_limit": 150,
        "uid": uid,
    })
    assert rf.status_code == 200
    assert rf.json()["report"]["score"] == 13.0

    _cleanup()


def test_p0_1_essay_truncation_salvage_and_fallback_raw_isolation(client, monkeypatch):
    """P0-1：大作文 max_tokens=4800 / 小题 3200 + 截断 JSON 抢救 + fallback_raw 不落假分且不污染统计与套卷估分。"""
    _cleanup()
    q1, q2 = _seed_questions()
    uid = PFX + "fallback-u"
    seen_calls: list[dict] = []

    # 1. 大作文截断 JSON（mid sentence_annotations）能被无损抢救，且大作文 prompt 明确要求 ≤6 条 / ≤45 字
    async def fake_chat_truncated(messages, **kw):
        seen_calls.append({"messages": messages, **kw})
        return (
            '{"score": 31.5, "max_score": 40, "band": "二类文", '
            '"summary": "立意切题且结合材料充分。", '
            '"dimensions": ['
            '{"name": "立意与切题", "score": 11.5, "max": 14, "comment": "切题"}, '
            '{"name": "结构与逻辑", "score": 6.5, "max": 8, "comment": "清晰"}, '
            '{"name": "论证与材料", "score": 7.5, "max": 10, "comment": "结合案例"}, '
            '{"name": "语言与字数", "score": 6.0, "max": 8, "comment": "流畅"}], '
            '"point_hits": [{"id": "P1", "category": "中心立意", "summary": "精细治理与绿色发展", '
            '"status": "hit", "earned": 11.5, "weight": 14.0, "matched_keywords": ["精细治理"], '
            '"missing_keywords": [], "material_no": 1, "source_quote": "改善人居环境", "comment": "准"}], '
            '"sentence_annotations": [{"text": "绿色转型厚植发展底色", "mark": "ok", "label": "立意准确", '
            '"note": "紧扣主题"}, {"text": "半截被截断的句子'
        )

    monkeypatch.setattr(llm, "chat", fake_chat_truncated)
    essay_text = "以精细治理绘就绿色共生画卷\n\n" + ("精细治理与绿色发展相辅相成，推动高质量发展落地见效。" * 38)
    r_salvage = client.post("/api/shenlun/grade", json={"qid": q2, "answer": essay_text, "uid": uid})
    assert r_salvage.status_code == 200
    rep = r_salvage.json()["report"]
    assert not rep.get("fallback_raw")
    assert rep["score"] == 31.5 and rep["band"] == "二类文"
    assert len(rep["dimensions"]) == 4
    # 验证大作文 max_tokens=4800、timeout>=60 及 prompt 精简指令
    assert seen_calls[-1]["max_tokens"] == 4800
    assert seen_calls[-1]["timeout"] >= 60.0
    sys_msg = seen_calls[-1]["messages"][0]["content"]
    assert "≤6" in sys_msg and "45" in sys_msg

    # 2. 小题完全无法解析为 JSON（纯散文评语）-> fallback_raw=True，score/max_score/hit_rate/band 均为 None
    async def fake_chat_plain(messages, **kw):
        seen_calls.append({"messages": messages, **kw})
        return "考生整体概括较完整，建议进一步提炼材料中的原词表述。"

    monkeypatch.setattr(llm, "chat", fake_chat_plain)
    uid_fb = PFX + "fallback-only"
    r_fb = client.post("/api/shenlun/grade", json={
        "qid": q1,
        "answer": "厂区种植乡土阔叶树建设垂直绿墙并推进屋顶光伏发电。",
        "uid": uid_fb,
    })
    assert r_fb.status_code == 200
    assert seen_calls[-1]["max_tokens"] == 3200
    d_fb = r_fb.json()
    assert d_fb["report"]["fallback_raw"] is True
    assert d_fb["report"]["score"] is None
    assert d_fb["report"]["max_score"] is None
    assert d_fb["report"]["hit_rate"] is None
    assert d_fb["report"]["band"] is None
    assert "提炼材料中的原词" in d_fb["result"]

    # 校验数据库与统计 / 套卷估分均不被假分污染
    conn = db.get_conn()
    row = conn.execute(
        "SELECT score, max_score, hit_rate, band FROM shenlun_answers WHERE id=?",
        (d_fb["answer_id"],),
    ).fetchone()
    conn.close()
    assert row["score"] is None and row["max_score"] is None and row["hit_rate"] is None and row["band"] is None

    st = client.get("/api/shenlun/stats", params={"uid": uid_fb}).json()
    assert st["total"] == 1
    assert st["trend"] == []
    assert st["avg_pct"] is None
    assert "avg_score" not in st["by_type"][0]

    ps = client.get("/api/shenlun/paper_summary", params={"uid": uid_fb, "paper": PFX + "2025测试卷"}).json()
    assert ps["done_questions"] == 0
    assert ps["estimated_total"] is None
    assert ps["earned_score"] == 0.0

    # 3. 已有有效分后再出现 fallback_raw，不覆盖既有有效套卷得分
    r_fb2 = client.post("/api/shenlun/grade", json={"qid": q2, "answer": essay_text, "uid": uid})
    assert r_fb2.status_code == 200 and r_fb2.json()["report"]["fallback_raw"] is True
    ps2 = client.get("/api/shenlun/paper_summary", params={"uid": uid, "paper": PFX + "2025测试卷"}).json()
    assert ps2["done_questions"] == 1
    assert ps2["earned_score"] == 31.5

    _cleanup()


def test_p0_2_essay_under_severe_band_and_dimensions_calibration():
    """P0-2：大作文触发 under_severe 钳制分时，band 强制降档与得分对齐，dimensions 按比例校准，并注明字数原因。"""
    rubric = {
        "max_score": 40,
        "word_min": 800,
        "word_max": 1000,
        "essay_spec": {
            "band_thresholds": {"一类文": "34-40", "二类文": "27-33", "三类文": "20-26", "四类文": "0-19"},
        },
    }
    short_essay = "论精细治理与绿色共生\n\n" + ("精细治理是城市现代化的基石，绿色发展是高质量发展的底色。" * 10)
    prechecks = grader.run_prechecks("写一篇议论文。（40分）800-1000字。", short_essay, "大作文", rubric)
    assert prechecks["word_check"]["status"] == "under_severe"

    raw_rep = {
        "score": 35.0,
        "max_score": 40,
        "band": "一类文",
        "summary": "立意高远，论证贴合材料。",
        "dimensions": [
            {"name": "立意与切题", "score": 12.0, "max": 14, "comment": "切题"},
            {"name": "结构与逻辑", "score": 7.0, "max": 8, "comment": "清晰"},
            {"name": "论证与材料", "score": 9.0, "max": 10, "comment": "案例充实"},
            {"name": "语言与字数", "score": 7.0, "max": 8, "comment": "流畅"},
        ],
        "point_hits": [],
        "sentence_annotations": [],
        "upgraded_answer": "",
        "top_fixes": ["补充更多基层治理案例"],
    }
    rep = grader.calibrate_report(raw_rep, prechecks, rubric=rubric)
    assert rep["score"] == 19.0
    assert rep["band"] == "四类文"  # 绝不允许 19/40 · 一类文
    assert round(sum(d["score"] for d in rep["dimensions"]), 1) == 19.0
    assert "字数" in rep["summary"]
    assert any("字数" in x for x in rep["top_fixes"])

    # 无 rubric band_thresholds 时按默认比例阈值（>=82% / >=68% / >=52% / <52%）向下校准
    normal_essay = "论精细治理\n\n" + ("治理与绿色发展并行推进，赋能基层治理提质增效。" * 42)
    pre_ok = grader.run_prechecks("写一篇议论文。（40分）800-1000字。", normal_essay, "大作文", None)
    rep_def = grader.calibrate_report(
        {"score": 22.0, "max_score": 40, "band": "一类文", "summary": "一般", "dimensions": [], "point_hits": [], "sentence_annotations": [], "top_fixes": []},
        pre_ok,
        rubric=None,
    )
    assert rep_def["score"] == 22.0
    assert rep_def["band"] == "三类文"


def test_p0_3_check_doc_format_regex_boundaries():
    """P0-3：公文格式检查 6 类正反边界（多格式日期、纯日期防误判落款、敬语排除、同行落款日期、称谓接正文、序号小标题排除）。"""
    spec = grader.detect_doc_format("请拟写一份关于垃圾分类的倡议书。（25分）", "贯彻执行")
    assert spec["applicable"] and spec["style"] == "full"

    def _by_item(res):
        return {c["item"]: c for c in res["checks"]}

    # 1. 各类合法日期格式 + 独立落款行均应满分通过
    for dt in (
        "2025年5月1日",
        "2025年5月",
        "XXXX年XX月XX日",
        "××年×月×日",
        "○年○月○日",
        "二〇二五年五月一日",
        "2025-05-01",
        "2025.5.1",
    ):
        ans = f"关于垃圾分类的倡议书\n广大市民朋友：\n一、积极参与分类投放。\nXX社区居委会\n{dt}"
        fc = grader.check_doc_format(ans, spec)
        assert fc["deduction"] == 0.0, f"failed for date={dt}: {fc}"

    # 2. 末尾只有纯日期行、无独立落款 -> 日期通过、落款缺失（绝不能把日期误判为落款）
    for dt in ("2025年5月1日", "××年×月×日", "○年○月○日"):
        ans = f"关于垃圾分类的倡议书\n广大市民朋友：\n一、积极参与分类投放。\n二、践行绿色生活。\n{dt}"
        checks = _by_item(grader.check_doc_format(ans, spec))
        assert checks["成文日期"]["ok"] is True, dt
        assert checks["落款单位"]["ok"] is False, dt

    # 3. 末尾只有敬语套话 + 日期，无单位落款 -> 落款必须判缺
    for closing in ("此致\n敬礼", "特此倡议", "特此通知", "特此报告", "谢谢大家"):
        ans = f"关于垃圾分类的倡议书\n广大市民朋友：\n一、积极参与分类投放。\n{closing}\n2025年5月1日"
        checks = _by_item(grader.check_doc_format(ans, spec))
        assert checks["成文日期"]["ok"] is True, closing
        assert checks["落款单位"]["ok"] is False, closing

    # 4. 落款与日期写在同一行 -> 明确判定不规范（不给 0 扣分，且提示分行）
    ans_inline = "关于垃圾分类的倡议书\n广大市民朋友：\n一、积极参与分类投放。\n二、共同守护家园。\nXX社区居委会 2025年5月1日"
    fc_inline = grader.check_doc_format(ans_inline, spec)
    checks_inline = _by_item(fc_inline)
    assert fc_inline["deduction"] > 0
    assert checks_inline["成文日期"]["ok"] is True
    assert checks_inline["落款单位"]["ok"] is False
    assert "同一行" in checks_inline["落款单位"]["tip"]

    # 5. 行首称谓后紧跟正文 -> 称谓识别为合法
    for sal_line in ("各位领导：大家好！今天我就垃圾分类作汇报。", "广大市民朋友们：近年来，随着城市发展加快……"):
        ans = f"关于垃圾分类的倡议书\n{sal_line}\n一、分类投放。\nXX社区居委会\n2025年5月1日"
        checks = _by_item(grader.check_doc_format(ans, spec))
        assert checks["称谓/发文对象"]["ok"] is True, sal_line

    # 6. 第 2/3 行序号小标题绝不能误判为称谓
    for heading in ("一、存在问题：", "（一）主要做法：", "1. 背景介绍：", "第一，主要问题："):
        ans = f"关于垃圾分类的倡议书\n{heading}\n当前群众分类意识不足。\nXX社区居委会\n2025年5月1日"
        checks = _by_item(grader.check_doc_format(ans, spec))
        assert checks["称谓/发文对象"]["ok"] is False, heading


def test_p0_6_word_requirement_parsing_and_free_essay_window(client, monkeypatch):
    """P0-6 + P2-4：300字以内/不超过300字、1000字左右收紧窗口、自由题大作文 word_limit=1000 友好区间。"""
    assert grader.parse_word_requirement("请概括问题，300字以内。", "归纳概括") == (0, 300)
    assert grader.parse_word_requirement("请概括做法，不超过300字。", "归纳概括") == (0, 300)
    assert grader.parse_word_requirement("请写一篇议论文，1000字左右。", "大作文") == (900, 1150)

    assert grader.check_word_count("字" * 860, "大作文", 900, 1150)["status"] == "short"
    assert grader.check_word_count("字" * 1050, "大作文", 900, 1150)["status"] == "optimal"
    assert grader.check_word_count("字" * 1280, "大作文", 900, 1150)["status"] == "over"

    # 自由题大作文仅填 word_limit=1000 -> 友好理解为 [900, 1200]，1150 字判 optimal 不判超字
    async def fake_chat(messages, **kw):
        return json.dumps({
            "score": 32.0, "max_score": 40, "band": "二类文",
            "summary": "结构完整。", "dimensions": [], "point_hits": [],
            "sentence_annotations": [], "upgraded_answer": "", "top_fixes": [],
        }, ensure_ascii=False)

    monkeypatch.setattr(llm, "chat", fake_chat)
    essay_1150 = "论基层治理现代化\n\n" + ("治理" * 571)
    r = client.post("/api/shenlun/grade_free", json={
        "qtype": "大作文",
        "question": "结合材料围绕基层治理写一篇议论文。（40分）",
        "answer": essay_1150,
        "max_score": 40,
        "word_limit": 1000,
    })
    assert r.status_code == 200
    wc = r.json()["report"]["word_check"]
    assert wc["word_min"] == 900 and wc["word_max"] == 1200
    assert wc["status"] == "optimal"


def test_p1_5_and_p1_6_free_stream_thinking_and_chat_timeout(client, monkeypatch):
    """P1-5 + P1-6：/grade_free/stream SSE 协议、pump_keepalive(emit_thinking=True) 心跳、llm.chat(timeout) 避免误熔断。"""
    # 1. pump_keepalive emit_thinking=True vs False
    async def _slow_val():
        await asyncio.sleep(0.06)
        return "DONE"

    async def _collect(emit_thinking: bool):
        box = []
        chunks = [c async for c in sse.pump_keepalive(_slow_val(), box, interval=0.02, emit_thinking=emit_thinking)]
        return chunks, box[0]

    chunks_on, val_on = asyncio.run(_collect(True))
    assert val_on == "DONE"
    assert any(c == sse.KEEPALIVE_COMMENT for c in chunks_on)
    assert any(c.startswith("event: thinking\ndata: ") and '"secs":' in c for c in chunks_on)

    chunks_off, val_off = asyncio.run(_collect(False))
    assert val_off == "DONE"
    assert any(c == sse.KEEPALIVE_COMMENT for c in chunks_off)
    assert not any("event: thinking" in c for c in chunks_off)

    # 2. /api/shenlun/grade_free/stream 端到端验证 precheck -> thinking -> report -> done
    orig_pump = sse.pump_keepalive

    def _fast_pump(coro, out_box, interval=None, emit_thinking=False):
        return orig_pump(coro, out_box, interval=0.02, emit_thinking=emit_thinking)

    async def fake_slow_chat(messages, **kw):
        await asyncio.sleep(0.06)
        return json.dumps({
            "score": 14.0, "max_score": 15, "band": "优秀",
            "summary": "自由题流式批改精准。", "dimensions": [{"name": "采分点", "score": 14.0, "max": 15, "comment": "全中"}],
            "point_hits": [{"id": "P1", "category": "数字治理", "summary": "一网通办", "status": "hit", "earned": 14.0, "weight": 15.0, "matched_keywords": ["一网通办"], "missing_keywords": [], "material_no": 1, "source_quote": "推行一网通办", "comment": "准"}],
            "sentence_annotations": [], "upgraded_answer": "推行一网通办。", "top_fixes": ["保持简练"],
        }, ensure_ascii=False)

    monkeypatch.setattr(sse, "pump_keepalive", _fast_pump)
    monkeypatch.setattr(llm, "chat", fake_slow_chat)

    with client.stream("POST", "/api/shenlun/grade_free/stream", json={
        "qtype": "归纳概括",
        "question": "概括A县政务服务做法。（15分）不超过150字。",
        "material": "材料1：A县推行一网通办，精简审批环节50%。",
        "answer": "A县推行一网通办，精简审批环节一半，提高群众办事效率。",
        "max_score": 15,
        "word_limit": 150,
    }) as resp:
        assert resp.status_code == 200
        body = "".join(resp.iter_text())
    assert "event: precheck" in body
    assert "event: thinking" in body
    assert "event: report" in body
    assert "event: done" in body
    assert "自由题流式批改精准" in body

    # 3. llm.chat(timeout=0.3) 覆盖 PRIMARY_CHAT_TIMEOUT=0.03，不误触熔断器
    llm.reset_breaker()
    monkeypatch.setattr(llm, "TEXT_BASE_URL", "http://slow-ok.test")
    monkeypatch.setattr(llm, "TEXT_API_KEY", "k")
    monkeypatch.setattr(llm, "TEXT_MODEL", "main-long")
    monkeypatch.setattr(llm, "RESCUE_BASE_URL", "http://rescue-unused.test")
    monkeypatch.setattr(llm, "RESCUE_API_KEY", "k")
    monkeypatch.setattr(llm, "PRIMARY_CHAT_TIMEOUT", 0.03)
    hosts: list[str] = []

    class _OkResp:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"finish_reason": "stop", "message": {"content": "长文本主通道完成"}}]}

    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, *a, **k):
            hosts.append(url.split("/v1")[0])
            await asyncio.sleep(0.08)
            return _OkResp()

    monkeypatch.setattr(llm.httpx, "AsyncClient", _Client)
    # 恢复真实 llm.chat（上面 monkeypatch 覆盖了 llm.chat）
    monkeypatch.undo()
    llm.reset_breaker()
    monkeypatch.setattr(llm, "TEXT_BASE_URL", "http://slow-ok.test")
    monkeypatch.setattr(llm, "TEXT_API_KEY", "k")
    monkeypatch.setattr(llm, "TEXT_MODEL", "main-long")
    monkeypatch.setattr(llm, "RESCUE_BASE_URL", "http://rescue-unused.test")
    monkeypatch.setattr(llm, "RESCUE_API_KEY", "k")
    monkeypatch.setattr(llm, "PRIMARY_CHAT_TIMEOUT", 0.03)
    monkeypatch.setattr(llm.httpx, "AsyncClient", _Client)
    out = asyncio.run(llm.chat([{"role": "user", "content": "长申论"}], think=False, timeout=0.4))
    assert out == "长文本主通道完成"
    assert hosts == ["http://slow-ok.test"]
    assert not llm._breaker_is_open("http://slow-ok.test", "main-long")
    llm.reset_breaker()


def test_p1_7_ocr_truncated_json_salvage(monkeypatch):
    """P1-7：ocr_handwriting_images 提高 max_tokens=3600，残缺/非标准 JSON 绝不裸塞 `{"text":` 回作答框。"""
    seen_kw: dict = {}

    async def fake_trunc(messages, **kw):
        seen_kw.update(kw)
        return '{"text": "一、推进生态治理。\\n二、优化营商环'

    monkeypatch.setattr(llm, "chat", fake_trunc)
    res1 = asyncio.run(grader.ocr_handwriting_images([("ZmFrZQ==", "image/jpeg")]))
    assert seen_kw["max_tokens"] == 3600
    assert res1["text"] == "一、推进生态治理。\n二、优化营商环"
    assert not res1["text"].startswith("{")

    # 含未转义双引号导致 JSON 彻底解析失败 -> 正则安全提取并解码转义换行
    async def fake_broken(messages, **kw):
        return '```json\n{"text": "一、落实"一网通办"改革。\\n二、提质增效。", "neatness_score": 4'

    monkeypatch.setattr(llm, "chat", fake_broken)
    res2 = asyncio.run(grader.ocr_handwriting_images([("ZmFrZQ==", "image/jpeg")]))
    assert res2["text"] == '一、落实"一网通办"改革。\n二、提质增效。'
    assert '"text"' not in res2["text"]


def test_p1_8_note_dedupe_material_backfill_and_seo_rubric_json(client):
    """P1-8：笔记去重 + 素材推荐拆词/二轮补齐/通用兜底 + SEO rubric_json 供数。"""
    _cleanup()
    q1, _ = _seed_questions()

    # 1. 笔记保存去重
    uid = PFX + "note-u"
    r1 = db.shenlun_note_save(uid, None, "绿色发展", "我的金句", "绿水青山就是金山银山")
    r2 = db.shenlun_note_save(uid, None, "绿色发展", "我的金句", "绿水青山就是金山银山")
    assert r1["id"] == r2["id"]
    assert r2["duplicated"] is True
    assert len(db.shenlun_notes_list(uid)) == 1

    # 2. 素材推荐：同类型二轮放宽补齐 + 长词拆词 + 无命中高频兜底
    conn = db.get_conn()
    for i in range(4):
        conn.execute(
            "INSERT OR IGNORE INTO shenlun_materials (type, topic, content, source, import_batch, disabled) VALUES (?,?,?,?,?,0)",
            ("金句", PFX + f"基层治理{i}", f"深化基层治理效能第{i}条经验。", "测试库", "test"),
        )
    conn.commit()
    conn.close()

    # 过长关键词自动拆出“基层治理”并命中，且 4 条同类型金句经二轮补齐返回满 4 条（不被截断在 2 条）
    recs = db.shenlun_recommend_materials(["全面推进基层治理现代化建设"], limit=4)
    assert len(recs) == 4
    assert all(not m.get("fallback") for m in recs)

    # 完全无关冷门词 -> 兜底返回通用高频素材并带 fallback=True
    fb = db.shenlun_recommend_materials(["完全不存在的冷门词xyz999"], limit=3)
    assert len(fb) >= 1
    assert all(m.get("fallback") is True for m in fb)

    # 3. SEO 供数：shenlun_paper_questions / shenlun_questions / shenlun_question 均查出 rubric_json 与 rubric_meta
    pqs = db.shenlun_paper_questions(PFX + "2025测试卷")
    assert len(pqs) == 2
    assert pqs[0]["rubric_json"] and pqs[0]["rubric_meta"]["max_score"] == 20
    assert pqs[0]["rubric_meta"]["word_max"] == 250
    assert pqs[0]["rubric_meta"]["material_refs"] == [3]

    ql = db.shenlun_questions(paper=PFX + "2025测试卷")
    assert ql["total"] == 2
    assert ql["items"][0]["rubric_json"] and ql["items"][0]["rubric_meta"]["max_score"] == 20

    q_detail = db.shenlun_question(q1)
    assert q_detail["rubric_json"] and q_detail["rubric"]["max_score"] == 20
    assert q_detail["rubric_meta"]["topic_tags"] == [PFX + "绿色发展"]

    _cleanup()
