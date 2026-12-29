"""用户反馈三连修复回归测试：
1) Zalize 统一账号 SSO：前端直传 EdDSA JWT 离线 JWKS 验签、已验证邮箱合并本地号、未验证不劫持、本地登录引导统一账号；
2) AI 问答加速：主通道挂起快速切换 rescue、纯文本识题超时本地降级、按题型裁剪方法库、/api/followup/stream 流式追问。
"""
import asyncio
import json
import os
import time

import jwt as pyjwt
from cryptography.hazmat.primitives.asymmetric import ed25519

from app.api import ai as ai_api
from app.api import zalize_sso
from app.services import engine, kb, llm


def _ed25519_pair():
    priv = ed25519.Ed25519PrivateKey.generate()
    pub = priv.public_key()

    class _FakeKey:
        def __init__(self, key):
            self.key = key

    class _FakeJwks:
        def get_signing_key_from_jwt(self, _tok):
            return _FakeKey(pub)

    def sign(claims: dict) -> str:
        payload = {
            "iss": zalize_sso.JWT_ISSUER,
            "aud": zalize_sso.JWT_AUDIENCE,
            "exp": int(time.time()) + 300,
            **claims,
        }
        return pyjwt.encode(payload, priv, algorithm="EdDSA")

    return _FakeJwks(), sign


# ---------- 1. Zalize SSO & 本地登录引导 ----------


def test_sso_direct_jwt_body_signs_in_without_upstream_token_exchange(client, monkeypatch):
    fake_jwks, sign = _ed25519_pair()
    monkeypatch.setattr(zalize_sso, "_jwks_client", lambda: fake_jwks)

    def _no_httpx(*_a, **_k):
        raise AssertionError("直传 JWT 时不应再回源调 /api/auth/token")

    monkeypatch.setattr(zalize_sso.httpx, "get", _no_httpx)
    tok = sign({"email": "cosmos.sso@test.dev", "email_verified": True})
    r = client.post("/api/auth/sso", json={"token": tok})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["token"] and d["user"]["uid"].startswith("u")
    assert d["user"]["phone"] is None

    # 二次同邮箱 SSO 命中同一 uid
    r2 = client.post("/api/auth/sso", json={"token": tok})
    assert r2.status_code == 200
    assert r2.json()["user"]["uid"] == d["user"]["uid"]


def test_sso_verified_email_links_existing_local_account(client, monkeypatch):
    fake_jwks, sign = _ed25519_pair()
    monkeypatch.setattr(zalize_sso, "_jwks_client", lambda: fake_jwks)

    reg = client.post("/api/auth/register", json={"email": "both@test.dev", "password": "pw123456", "nickname": "本地老用户"})
    assert reg.status_code == 200
    local_uid = reg.json()["user"]["uid"]

    tok = sign({"email": "BOTH@test.dev", "email_verified": True})
    r = client.post("/api/auth/sso", json={"token": tok})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["uid"] == local_uid


def test_sso_unverified_email_does_not_takeover_local_account(client, monkeypatch):
    fake_jwks, sign = _ed25519_pair()
    monkeypatch.setattr(zalize_sso, "_jwks_client", lambda: fake_jwks)

    reg = client.post("/api/auth/register", json={"email": "victim@test.dev", "password": "pw123456"})
    assert reg.status_code == 200
    local_uid = reg.json()["user"]["uid"]

    tok = sign({"email": "victim@test.dev", "email_verified": False})
    r = client.post("/api/auth/sso", json={"token": tok})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["uid"] != local_uid


def test_local_login_guides_sso_only_email(client, monkeypatch):
    fake_jwks, sign = _ed25519_pair()
    monkeypatch.setattr(zalize_sso, "_jwks_client", lambda: fake_jwks)
    tok = sign({"email": "sso.only@test.dev", "email_verified": True})
    assert client.post("/api/auth/sso", json={"token": tok}).status_code == 200

    r = client.post("/api/auth/login", json={"email": "sso.only@test.dev", "password": "anypassword"})
    assert r.status_code == 401
    assert "统一账号" in r.json()["detail"]


def test_sso_cookie_fallback_sends_origin_and_logs_only_cookie_names(client, monkeypatch, caplog):
    seen_headers: dict = {}

    class _Resp:
        status_code = 401

        def json(self):
            return {"code": "UNAUTHORIZED"}

    def _fake_get(url, headers=None, timeout=None):
        seen_headers.update(headers or {})
        return _Resp()

    monkeypatch.setattr(zalize_sso.httpx, "get", _fake_get)
    with caplog.at_level("WARNING", logger=zalize_sso.logger.name):
        r = client.post("/api/auth/sso", headers={"cookie": "__Secure-better-auth.session_token=SECRET_VAL_XYZ; other=1"})
    assert r.status_code == 401
    assert seen_headers.get("origin") == "https://kaogong.zalize.com"
    assert any("__Secure-better-auth.session_token" in rec.message for rec in caplog.records)
    assert all("SECRET_VAL_XYZ" not in rec.message for rec in caplog.records)


def test_sso_cookie_fallback_upstream_5xx_returns_502_not_401(client, monkeypatch):
    class _Resp500:
        status_code = 500

        def json(self):
            return {"error": "internal"}

    monkeypatch.setattr(zalize_sso.httpx, "get", lambda *_a, **_k: _Resp500())
    r = client.post("/api/auth/sso", headers={"cookie": "__Secure-better-auth.session_token=abc"})
    assert r.status_code == 502
    assert "暂不可用" in r.json()["detail"]


def test_sso_jwks_connection_error_returns_502_not_401(client, monkeypatch):
    class _BrokenJwks:
        def get_signing_key_from_jwt(self, _tok):
            raise pyjwt.PyJWKClientConnectionError("upstream timeout")

    monkeypatch.setattr(zalize_sso, "_jwks_client", lambda: _BrokenJwks())
    r = client.post("/api/auth/sso", json={"token": "eyJhbGciOiJFZERTQSJ9.eyJlbWFpbCI6ImFAYi5jIn0.sig"})
    assert r.status_code == 502
    assert "暂不可用" in r.json()["detail"]


# ---------- 2. AI 问答延迟优化 ----------


def test_chat_primary_timeout_fast_failover_to_rescue(monkeypatch):
    llm.reset_breaker()
    monkeypatch.setattr(llm, "TEXT_BASE_URL", "http://slow.test")
    monkeypatch.setattr(llm, "TEXT_API_KEY", "k")
    monkeypatch.setattr(llm, "RESCUE_BASE_URL", "http://fast.test")
    monkeypatch.setattr(llm, "RESCUE_API_KEY", "k")
    monkeypatch.setattr(llm, "RESCUE_MODEL", "deepseek-flash")
    monkeypatch.setattr(llm, "PRIMARY_CHAT_TIMEOUT", 0.05)

    calls: list[str] = []

    class _OkResp:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"finish_reason": "stop", "message": {"content": "快通道答复"}}]}

    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, *a, **k):
            calls.append(url)
            if url.startswith("http://slow.test"):
                await asyncio.sleep(0.5)
            return _OkResp()

    monkeypatch.setattr(llm.httpx, "AsyncClient", _Client)
    out = asyncio.run(llm.chat([{"role": "user", "content": "hi"}], think=False))
    assert out == "快通道答复"
    assert [u.split("/v1")[0] for u in calls] == ["http://slow.test", "http://fast.test"]


def test_chat_stream_stalled_primary_fails_over_to_rescue(monkeypatch):
    llm.reset_breaker()
    monkeypatch.setattr(llm, "TEXT_BASE_URL", "http://slow.test")
    monkeypatch.setattr(llm, "TEXT_API_KEY", "k")
    monkeypatch.setattr(llm, "FALLBACK_MODEL", "")
    monkeypatch.setattr(llm, "RESCUE_BASE_URL", "http://fast.test")
    monkeypatch.setattr(llm, "RESCUE_API_KEY", "k")
    monkeypatch.setattr(llm, "RESCUE_MODEL", "deepseek-flash")
    monkeypatch.setattr(llm, "PRIMARY_STREAM_TIMEOUT", 0.05)

    class _SlowStream:
        status_code = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def raise_for_status(self):
            return None

        async def aiter_lines(self):
            await asyncio.sleep(0.5)
            yield "data: [DONE]"

    class _FastStream:
        status_code = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def raise_for_status(self):
            return None

        async def aiter_lines(self):
            yield 'data: {"choices":[{"delta":{"content":"秒回解析"},"finish_reason":"stop"}]}'
            yield "data: [DONE]"

    hosts: list[str] = []

    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def stream(self, method, url, headers=None, json=None):
            hosts.append(url.split("/v1")[0])
            return _SlowStream() if url.startswith("http://slow.test") else _FastStream()

    monkeypatch.setattr(llm.httpx, "AsyncClient", _Client)

    async def run():
        return [x async for x in llm.chat_stream([{"role": "user", "content": "q"}], think=False)]

    assert asyncio.run(run()) == ["秒回解析"]
    assert hosts == ["http://slow.test", "http://fast.test"]


def test_extract_question_text_timeout_falls_back_locally(monkeypatch):
    monkeypatch.setattr(engine, "TEXT_EXTRACT_TIMEOUT", 0.05)

    async def _slow_json(*_a, **_k):
        await asyncio.sleep(0.5)
        return {}

    monkeypatch.setattr(llm, "chat_json", _slow_json)
    q = "2023年某市GDP为1200亿元，同比增长10%，求基期量？A.1091 B.1100"
    res = asyncio.run(engine.extract_question(None, None, q))
    assert res["question_text"] == q
    assert res["module"] == "ziliao"
    assert res["question_type"] and "资料分析" in res["question_type"]


def test_kb_load_method_text_for_trims_and_prioritizes_subtype():
    full_panduan = kb.load_method_text("panduan")
    focused_tuxing = kb.load_method_text_for("panduan", "从所给的四个图形中选择最合适的一个填入九宫格问号处", "判断推理-图形推理")
    assert len(focused_tuxing) < len(full_panduan)
    assert len(focused_tuxing) <= 13500
    assert "panduan-tuxing.md" in focused_tuxing[:100]

    full_shenlun = kb.load_method_text("shenlun")
    focused_gw = kb.load_method_text_for("shenlun", "请起草一份关于社区养老服务的公开信/倡议书", "申论-公文写作")
    assert len(focused_gw) <= 13500
    if os.path.exists(os.path.join(kb._KNOW, "shenlun-mingshi", "gongwen-xiezuo.md")):
        assert len(focused_gw) < len(full_shenlun)
        assert "gongwen-xiezuo.md" in focused_gw


def test_followup_stream_sse_disables_thinking(client, monkeypatch):
    seen: dict = {}

    def _fake_stream(messages, temperature=0.2, max_tokens=1500, with_thinking=False, think=True):
        seen["think"] = think
        seen["with_thinking"] = with_thinking

        async def gen():
            yield "第一步："
            yield "截位直除即可"

        return gen()

    monkeypatch.setattr(llm, "chat_stream", _fake_stream)
    monkeypatch.setattr(ai_api, "THINKING_TICK_SEC", 0.0)
    r = client.post(
        "/api/followup/stream",
        json={"question_text": "1200/1.08", "explanation": "截位直除", "history": [], "query": "为什么截三位"},
    )
    assert r.status_code == 200
    assert seen == {"think": False, "with_thinking": True}
    blocks = [b for b in r.text.split("\n\n") if b.strip()]
    deltas = []
    saw_done = False
    for b in blocks:
        ev = "message"
        data = None
        for ln in b.split("\n"):
            if ln.startswith("event:"):
                ev = ln[6:].strip()
            elif ln.startswith("data:"):
                data = json.loads(ln[5:].strip())
        if ev == "message" and data:
            deltas.append(data["d"])
        elif ev == "done":
            saw_done = True
    assert "".join(deltas) == "第一步：截位直除即可"
    assert saw_done


def test_llm_circuit_breaker_skips_slow_primary_after_consecutive_failures(monkeypatch):
    llm.reset_breaker()
    monkeypatch.setattr(llm, "TEXT_BASE_URL", "http://slow-breaker.test")
    monkeypatch.setattr(llm, "TEXT_API_KEY", "k")
    monkeypatch.setattr(llm, "TEXT_MODEL", "grok-slow")
    monkeypatch.setattr(llm, "FALLBACK_MODEL", "")
    monkeypatch.setattr(llm, "RESCUE_BASE_URL", "http://fast-breaker.test")
    monkeypatch.setattr(llm, "RESCUE_API_KEY", "k")
    monkeypatch.setattr(llm, "RESCUE_MODEL", "deepseek-flash")
    monkeypatch.setattr(llm, "PRIMARY_CHAT_TIMEOUT", 0.03)
    monkeypatch.setattr(llm, "BREAKER_FAIL_THRESHOLD", 2)
    monkeypatch.setattr(llm, "BREAKER_COOLDOWN_S", 60.0)

    calls: list[str] = []

    class _OkResp:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}]}

    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, *a, **k):
            calls.append(url.split("/v1")[0])
            if url.startswith("http://slow-breaker.test"):
                await asyncio.sleep(0.5)
            return _OkResp()

    monkeypatch.setattr(llm.httpx, "AsyncClient", _Client)
    assert asyncio.run(llm.chat([{"role": "user", "content": "1"}], think=False)) == "ok"
    assert asyncio.run(llm.chat([{"role": "user", "content": "2"}], think=False)) == "ok"
    assert calls == [
        "http://slow-breaker.test", "http://fast-breaker.test",
        "http://slow-breaker.test", "http://fast-breaker.test",
    ]
    calls.clear()
    assert asyncio.run(llm.chat([{"role": "user", "content": "3"}], think=False)) == "ok"
    assert calls == ["http://fast-breaker.test"]
    llm.reset_breaker()


def test_guard_account_uid_swallows_client_disconnect():
    from starlette.requests import ClientDisconnect
    from starlette.responses import JSONResponse
    from app import main as app_main

    class _FakeReq:
        method = "POST"
        query_params = {}
        headers = {"content-type": "application/json"}
        scope = {}

        async def body(self):
            raise ClientDisconnect()

    async def _next(_req):
        return JSONResponse({"ok": True})

    resp = asyncio.run(app_main.guard_account_uid(_FakeReq(), _next))
    assert resp.status_code == 499


def test_chat_stream_exhausted_reasoning_retries_once_without_thinking(monkeypatch):
    llm.reset_breaker()
    monkeypatch.setattr(llm, "TEXT_BASE_URL", "")
    monkeypatch.setattr(llm, "TEXT_API_KEY", "")
    monkeypatch.setattr(llm, "FALLBACK_MODEL", "")
    monkeypatch.setattr(llm, "RESCUE_BASE_URL", "http://rescue-think.test")
    monkeypatch.setattr(llm, "RESCUE_API_KEY", "k")
    monkeypatch.setattr(llm, "RESCUE_MODEL", "deepseek-flash")

    payloads: list[dict] = []

    class _ExhaustedStream:
        status_code = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def raise_for_status(self):
            return None

        async def aiter_lines(self):
            yield 'data: {"choices":[{"delta":{"reasoning_content":"' + ("思" * 600) + '"},"finish_reason":null}]}'
            yield 'data: {"choices":[{"delta":{},"finish_reason":"length"}]}'
            yield "data: [DONE]"

    class _NoThinkStream:
        status_code = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def raise_for_status(self):
            return None

        async def aiter_lines(self):
            yield 'data: {"choices":[{"delta":{"content":"完整非思考解析"},"finish_reason":"stop"}]}'
            yield "data: [DONE]"

    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def stream(self, method, url, headers=None, json=None):
            payloads.append(dict(json or {}))
            if (json or {}).get("thinking", {}).get("type") == "disabled":
                return _NoThinkStream()
            return _ExhaustedStream()

    monkeypatch.setattr(llm.httpx, "AsyncClient", _Client)

    async def run():
        out = []
        async for chunk in llm.chat_stream([{"role": "user", "content": "q"}], with_thinking=True, think=True):
            if isinstance(chunk, str):
                out.append(chunk)
        return "".join(out)

    assert asyncio.run(run()) == "完整非思考解析"
    assert len(payloads) == 2
    assert "thinking" not in payloads[0]
    assert payloads[1]["thinking"] == {"type": "disabled"}


def test_chat_long_reasoning_exhaustion_retries_once_without_thinking(monkeypatch):
    llm.reset_breaker()
    monkeypatch.setattr(llm, "TEXT_BASE_URL", "")
    monkeypatch.setattr(llm, "TEXT_API_KEY", "")
    monkeypatch.setattr(llm, "FALLBACK_MODEL", "")
    monkeypatch.setattr(llm, "RESCUE_BASE_URL", "http://rescue-chat.test")
    monkeypatch.setattr(llm, "RESCUE_API_KEY", "k")
    monkeypatch.setattr(llm, "RESCUE_MODEL", "deepseek-flash")

    payloads: list[dict] = []

    class _Resp:
        status_code = 200

        def __init__(self, data):
            self._data = data

        def raise_for_status(self):
            return None

        def json(self):
            return self._data

    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            payloads.append(dict(json or {}))
            if (json or {}).get("thinking", {}).get("type") == "disabled":
                return _Resp({"choices": [{"finish_reason": "stop", "message": {"content": "非思考恢复成功"}}]})
            return _Resp(
                {
                    "choices": [
                        {
                            "finish_reason": "length",
                            "message": {"content": "", "reasoning_content": "思" * 600},
                        }
                    ]
                }
            )

    monkeypatch.setattr(llm.httpx, "AsyncClient", _Client)
    assert asyncio.run(llm.chat([{"role": "user", "content": "q"}], think=True)) == "非思考恢复成功"
    assert len(payloads) == 2
    assert payloads[1]["thinking"] == {"type": "disabled"}


def test_llm_breaker_trips_on_alternating_50pct_error_rate():
    llm.reset_breaker()
    base, model = "http://flaky.test", "grok-flaky"
    # fail, ok, fail, ok -> 2/4 = 50% 在单次 ok 时不触发，再次 fail 达 3/5 = 60% 立刻熔断
    llm._breaker_record_fail(base, model)
    assert not llm._breaker_is_open(base, model)
    llm._breaker_record_ok(base, model)
    assert not llm._breaker_is_open(base, model)
    llm._breaker_record_fail(base, model)
    assert not llm._breaker_is_open(base, model)
    llm._breaker_record_ok(base, model)
    assert not llm._breaker_is_open(base, model)
    llm._breaker_record_fail(base, model)
    assert llm._breaker_is_open(base, model)
    llm.reset_breaker()


def test_llm_breaker_exponential_backoff_on_half_open_probe_fail(monkeypatch):
    llm.reset_breaker()
    now = [1000.0]
    monkeypatch.setattr(llm.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(llm, "BREAKER_COOLDOWN_S", 300.0)
    monkeypatch.setattr(llm, "BREAKER_MAX_COOLDOWN_S", 1800.0)
    monkeypatch.setattr(llm, "BREAKER_FAIL_THRESHOLD", 2)

    base, model = "http://dead.test", "grok-dead"
    llm._breaker_record_fail(base, model)
    llm._breaker_record_fail(base, model)
    assert llm._breaker_is_open(base, model)
    assert llm._BREAKER_STATE[llm._breaker_key(base, model)]["open_until"] == 1300.0

    # 300s 冷却结束进入半开态，单次探测失败立刻以 600s 重新熔断（无需再次连败 2 次）
    now[0] = 1301.0
    assert not llm._breaker_is_open(base, model)
    llm._breaker_record_fail(base, model)
    assert llm._breaker_is_open(base, model)
    assert llm._BREAKER_STATE[llm._breaker_key(base, model)]["open_until"] == 1901.0

    # 再次探测失败 → 1200s；再失败 → 封顶 1800s
    now[0] = 1902.0
    llm._breaker_record_fail(base, model)
    assert llm._BREAKER_STATE[llm._breaker_key(base, model)]["open_until"] == 3102.0
    now[0] = 3103.0
    llm._breaker_record_fail(base, model)
    assert llm._BREAKER_STATE[llm._breaker_key(base, model)]["open_until"] == 4903.0

    # 探测成功 → 彻底恢复，退避次数清零
    now[0] = 4904.0
    llm._breaker_record_ok(base, model)
    assert not llm._breaker_is_open(base, model)
    assert llm._breaker_key(base, model) not in llm._BREAKER_STATE
    llm.reset_breaker()
