"""刷题页侧边 AI 问答后端回归测试：
1) reveal=False 服务端防剧透硬隔离（忽略 explanation / correct_answer / user_answer，使用概念助教提示词）；
2) reveal=True 向后兼容并支持标准答案 / 用户所选 / 模块语境，空解析不输出空白讲解段；
3) /api/followup 与 /api/followup/stream 双端行为一致且保持 think=False；
4) 侧边 AI 埋点白名单注册。
"""
import json

from app.api import ai as ai_api
from app.services import engine, llm


def test_followup_messages_unrevealed_strips_spoiler_fields():
    msgs = engine._followup_messages(
        question_text="“夫妻一方擅自出售共有房屋”给善意第三人的后果是：\nA.无效 B.善意取得",
        explanation="正确答案 B，依据民法典物权编善意取得制度。",
        history=[
            {"role": "user", "content": "什么是共有房屋"},
            {"role": "assistant", "content": "夫妻共同拥有的房产"},
        ],
        query="法律里的善意是什么意思？",
        reveal=False,
        user_answer="A",
        correct_answer="B",
        module_name="常识判断",
    )
    assert msgs[0]["role"] == "system"
    assert msgs[0]["content"] == engine.FOLLOWUP_CONCEPT_SYSTEM
    assert "严禁" in msgs[0]["content"]
    ctx = msgs[1]["content"]
    assert "常识判断" in ctx
    assert "善意第三人" in ctx
    assert "正确答案 B" not in ctx
    assert "民法典物权编" not in ctx
    assert "用户所选" not in ctx
    assert "标准答案" not in ctx
    assert msgs[-1] == {"role": "user", "content": "法律里的善意是什么意思？"}


def test_followup_messages_revealed_includes_answer_and_handles_empty_explanation():
    msgs = engine._followup_messages(
        question_text="题干内容",
        explanation="   ",
        history=[],
        query="为什么选 B",
        reveal=True,
        user_answer="A",
        correct_answer="B",
        module_name="常识判断",
    )
    assert msgs[0]["content"] == engine.FOLLOWUP_SYSTEM
    ctx = msgs[1]["content"]
    assert "模块：常识判断" in ctx
    assert "标准答案：B" in ctx
    assert "用户所选：A" in ctx
    assert "讲解：" not in ctx


def test_api_followup_stream_unrevealed_firewall(client, monkeypatch):
    captured: dict = {}

    def _fake_stream(messages, temperature=0.2, max_tokens=1500, with_thinking=False, think=True):
        captured["messages"] = messages
        captured["think"] = think
        captured["with_thinking"] = with_thinking

        async def gen():
            yield "民法中的善意指不知情且无重大过失。"

        return gen()

    monkeypatch.setattr(llm, "chat_stream", _fake_stream)
    monkeypatch.setattr(ai_api, "THINKING_TICK_SEC", 0.0)
    r = client.post(
        "/api/followup/stream",
        json={
            "uid": "u_side_ai_1",
            "question_text": "夫妻一方擅自出售共有房屋给善意第三人",
            "explanation": "SECRET_EXPLANATION_B",
            "correct_answer": "B",
            "user_answer": "A",
            "module_name": "常识判断",
            "reveal": False,
            "history": [],
            "query": "善意是什么意思",
        },
    )
    assert r.status_code == 200
    assert captured["think"] is False
    assert captured["with_thinking"] is True
    joined = json.dumps(captured["messages"], ensure_ascii=False)
    assert "SECRET_EXPLANATION_B" not in joined
    assert "标准答案" not in joined
    assert "用户所选" not in joined
    assert "善意指不知情" in r.text


def test_api_followup_non_stream_passes_reveal_and_answers(client, monkeypatch):
    captured: dict = {}

    async def _fake_fast(messages, temperature=0.2, max_tokens=1500, think=False):
        captured["messages"] = messages
        captured["think"] = think
        return "因为 A 忽略了善意取得要件。"

    monkeypatch.setattr(llm, "chat_fast", _fake_fast)
    r = client.post(
        "/api/followup",
        json={
            "uid": "u_side_ai_2",
            "question_text": "题干",
            "explanation": "解析内容",
            "correct_answer": "B",
            "user_answer": "A",
            "module_name": "常识判断",
            "reveal": True,
            "history": [],
            "query": "为什么 A 不对",
        },
    )
    assert r.status_code == 200
    assert r.json()["answer"] == "因为 A 忽略了善意取得要件。"
    assert captured["think"] is False
    ctx = captured["messages"][1]["content"]
    assert "标准答案：B" in ctx
    assert "用户所选：A" in ctx
    assert "解析内容" in ctx


def test_api_followup_non_stream_unrevealed_firewall(client, monkeypatch):
    captured: dict = {}

    async def _fake_fast(messages, temperature=0.2, max_tokens=1500, think=False):
        captured["messages"] = messages
        return "善意是指不知情。"

    monkeypatch.setattr(llm, "chat_fast", _fake_fast)
    r = client.post(
        "/api/followup",
        json={
            "uid": "u_side_ai_3",
            "question_text": "题干",
            "explanation": "LEAK_GUARD",
            "correct_answer": "B",
            "user_answer": "A",
            "reveal": False,
            "history": [],
            "query": "善意是什么",
        },
    )
    assert r.status_code == 200
    joined = json.dumps(captured["messages"], ensure_ascii=False)
    assert "LEAK_GUARD" not in joined
    assert "标准答案" not in joined
    assert "用户所选" not in joined


def test_practice_ai_track_events_whitelisted(client):
    for ev in ("practice_ai_send", "practice_ai_select", "practice_ai_open"):
        r = client.post("/api/track", json={"event": ev, "uid": f"ut_{ev}"})
        assert r.status_code == 200, f"{ev}: {r.text}"
