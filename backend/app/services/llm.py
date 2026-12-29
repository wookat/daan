"""LLM 客户端：OpenAI 兼容中转，支持图片（base64）与文本。"""
import asyncio
import json
import logging
import os
import time
import weakref
from collections import deque
from collections.abc import AsyncIterator
from typing import Literal, overload

import httpx

_ORIG_ASYNC_CLIENT = httpx.AsyncClient
_CLIENT_POOL: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient] = weakref.WeakKeyDictionary()


class _PooledClientCtx:
    """Reuse a keep-alive AsyncClient per running event loop when httpx isn't monkeypatched."""

    __slots__ = ("_inner", "_close")

    def __init__(self, inner: httpx.AsyncClient, close: bool):
        self._inner = inner
        self._close = close

    async def __aenter__(self) -> httpx.AsyncClient:
        return self._inner

    async def __aexit__(self, *args) -> None:
        if self._close:
            await self._inner.aclose()


def _async_client():
    if httpx.AsyncClient is not _ORIG_ASYNC_CLIENT:
        return httpx.AsyncClient(timeout=TIMEOUT)
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return _PooledClientCtx(httpx.AsyncClient(timeout=TIMEOUT), True)
    client = _CLIENT_POOL.get(loop)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(
            timeout=TIMEOUT,
            limits=httpx.Limits(max_connections=32, max_keepalive_connections=16, keepalive_expiry=60.0),
        )
        _CLIENT_POOL[loop] = client
    return _PooledClientCtx(client, False)

log = logging.getLogger("kg.llm")

BASE_URL = os.environ.get("LLM_BASE_URL", "").rstrip("/")
API_KEY = os.environ.get("LLM_API_KEY", "")
MODEL = os.environ.get("LLM_MODEL", "gpt-5.5")

# 纯文本请求可走单独的文本模型（如 deepseek）；含图请求始终走视觉模型。
TEXT_BASE_URL = os.environ.get("LLM_TEXT_BASE_URL", "").rstrip("/") or BASE_URL
TEXT_API_KEY = os.environ.get("LLM_TEXT_API_KEY", "") or API_KEY
TEXT_MODEL = os.environ.get("LLM_TEXT_MODEL", "") or MODEL

# 主模型不可用（5xx）时的后备模型（同一中继）
FALLBACK_MODEL = os.environ.get("LLM_FALLBACK_MODEL", "")

# 中继整体不可用（额度耗尽 402/403/429 或持续 5xx）时的备用端点；
# 含图请求同样允许回落——要求备用模型支持视觉（当前生产配置 deepseek-flash 支持）
RESCUE_BASE_URL = os.environ.get("LLM_RESCUE_BASE_URL", "").rstrip("/")
RESCUE_API_KEY = os.environ.get("LLM_RESCUE_API_KEY", "")
RESCUE_MODEL = os.environ.get("LLM_RESCUE_MODEL", "deepseek-chat")

_QUOTA_CODES = (402, 403, 429)


def _rescue_ok(messages: list) -> bool:
    return bool(RESCUE_BASE_URL and RESCUE_API_KEY)


def _main_only() -> bool:
    """LLM_MAIN_ONLY=1：批量生成等离线任务强制只用主模型——429/5xx 退避重试，不降级 rescue。"""
    return os.environ.get("LLM_MAIN_ONLY") == "1"

TIMEOUT = httpx.Timeout(float(os.environ.get("LLM_TIMEOUT") or "180"), connect=15.0)
# 主通道在存在可用备用端点（fallback/rescue）时的快速故障切换阈值（秒）：
# 避免中转站偶发挂起时用户白等 60–180s；仅主通道且有后备时生效，LLM_MAIN_ONLY=1 或无后备时仍走 TIMEOUT。
PRIMARY_CHAT_TIMEOUT = float(os.environ.get("LLM_PRIMARY_CHAT_TIMEOUT") or "12")
PRIMARY_STREAM_TIMEOUT = float(os.environ.get("LLM_PRIMARY_STREAM_TIMEOUT") or "9")

# 主通道熔断器：连续失败或近期滑动窗口错误率过高（如 60% 间歇超时）时直接短路到高速备用通道，
# 避免每个用户都白等 9–12s 超时；冷却期结束后自动放行一次半开探测，若探测仍失败则指数退避拉长冷却（300→600→1200→1800s）。
BREAKER_FAIL_THRESHOLD = int(os.environ.get("LLM_BREAKER_FAIL_THRESHOLD") or "2")
BREAKER_COOLDOWN_S = float(os.environ.get("LLM_BREAKER_COOLDOWN_S") or "300")
BREAKER_MAX_COOLDOWN_S = float(os.environ.get("LLM_BREAKER_MAX_COOLDOWN_S") or "1800")
BREAKER_WINDOW_SIZE = int(os.environ.get("LLM_BREAKER_WINDOW_SIZE") or "8")
BREAKER_MIN_SAMPLES = int(os.environ.get("LLM_BREAKER_MIN_SAMPLES") or "4")
BREAKER_ERR_RATE = float(os.environ.get("LLM_BREAKER_ERR_RATE") or "0.5")
_BREAKER_STATE: dict[str, dict] = {}


def _breaker_key(base: str, model: str) -> str:
    return f"{base}|{model}"


def _breaker_is_open(base: str, model: str) -> bool:
    st = _BREAKER_STATE.get(_breaker_key(base, model))
    if not st:
        return False
    return time.monotonic() < st["open_until"]


def _breaker_record_ok(base: str, model: str) -> None:
    key = _breaker_key(base, model)
    st = _BREAKER_STATE.get(key)
    if not st:
        _BREAKER_STATE[key] = {"consec": 0, "open_until": 0.0, "trips": 0, "window": deque([True], maxlen=BREAKER_WINDOW_SIZE)}
        return
    # 冷却结束后的半开探测成功 → 彻底恢复健康态（清零退避次数）
    if st["open_until"] > 0 and time.monotonic() >= st["open_until"]:
        _BREAKER_STATE.pop(key, None)
        return
    st["consec"] = 0
    st["trips"] = 0
    st["window"].append(True)


def _breaker_record_fail(base: str, model: str) -> None:
    key = _breaker_key(base, model)
    now = time.monotonic()
    st = _BREAKER_STATE.get(key)
    if not st:
        st = {"consec": 0, "open_until": 0.0, "trips": 0, "window": deque(maxlen=BREAKER_WINDOW_SIZE)}
        _BREAKER_STATE[key] = st
    # 半开探测立即失败：不再多烧 1 个用户请求，直接以指数退避冷却期重新熔断
    half_open_fail = st["open_until"] > 0 and now >= st["open_until"]
    st["consec"] += 1
    st["window"].append(False)
    n = len(st["window"])
    fails_in_win = sum(1 for ok in st["window"] if not ok)
    err_rate = fails_in_win / n if n else 0.0
    tripped_consec = st["consec"] >= BREAKER_FAIL_THRESHOLD
    tripped_rate = n >= BREAKER_MIN_SAMPLES and err_rate >= BREAKER_ERR_RATE
    if half_open_fail or tripped_consec or tripped_rate:
        trips = int(st.get("trips", 0)) + 1
        st["trips"] = trips
        cap = max(BREAKER_MAX_COOLDOWN_S, BREAKER_COOLDOWN_S)
        cooldown = min(cap, BREAKER_COOLDOWN_S * (2 ** (trips - 1)))
        st["open_until"] = now + cooldown
        reason = (
            f"half-open probe failed (trip #{trips})"
            if half_open_fail
            else f"{st['consec']} consecutive failures"
            if tripped_consec
            else f"error rate {fails_in_win}/{n} ({err_rate:.0%})"
        )
        st["consec"] = 0
        st["window"].clear()
        log.warning("[llm] breaker OPEN for %s (%s, skip for %.0fs)", model, reason, cooldown)


def reset_breaker() -> None:
    """清空熔断状态（单测或人工重置使用）。"""
    _BREAKER_STATE.clear()


def _has_image(messages: list) -> bool:
    for m in messages:
        c = m.get("content")
        if isinstance(c, list) and any(p.get("type") == "image_url" for p in c):
            return True
    return False


class EmptyReply(RuntimeError):
    """HTTP 200 但 content 为空（如推理模型把 max_tokens 全耗在 reasoning 上、finish_reason=length）。"""


class TruncatedReply(EmptyReply):
    """HTTP 200、content 非空但 finish_reason=length：推理模型 reasoning 吃掉大半预算后正文被截断。"""


def _is_reasoning_exhausted(data: dict) -> bool:
    """判断 HTTP 200 空正文是否源于推理模型把全部 max_tokens 耗尽在长思考（≥500 字）上。"""
    choices = data.get("choices") if isinstance(data, dict) else None
    if not choices or not isinstance(choices, list):
        return False
    choice = choices[0] or {}
    if choice.get("finish_reason") != "length":
        return False
    msg = choice.get("message") or {}
    if (msg.get("content") or "").strip():
        return False
    reasoning = msg.get("reasoning_content") or msg.get("reasoning") or ""
    return len(str(reasoning)) >= 500


def _content(data: dict, reject_truncated: bool = False) -> str:
    choices = data.get("choices") if isinstance(data, dict) else None
    if not choices or not isinstance(choices, list):
        raise EmptyReply("AI 未返回内容，请稍后再试")
    choice = choices[0] or {}
    msg = choice.get("message") or {}
    text = msg.get("content") or ""
    if not text.strip():
        raise EmptyReply("AI 未返回内容，请稍后再试")
    if choice.get("finish_reason") == "length":
        if reject_truncated:
            raise TruncatedReply(f"AI 回复被截断（{len(text)} 字）")
        log.warning("[llm] finish_reason=length, content %d chars returned as-is", len(text))
    return text


def _require_configured(base: str, key: str) -> None:
    """未配置 LLM 时立即失败，让调用方友好降级，而不是等待连接超时拖长响应。"""
    if not base or not key:
        raise RuntimeError("AI 服务未配置")


NO_THINK = {"thinking": {"type": "disabled"}}


def _body(model: str, messages: list, temperature: float, max_tokens: int, think: bool = True) -> dict:
    body = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
    if not think:
        body.update(NO_THINK)
    return body


def _endpoint(messages: list) -> tuple[str, str, str]:
    if _has_image(messages):
        return BASE_URL, API_KEY, MODEL
    return TEXT_BASE_URL, TEXT_API_KEY, TEXT_MODEL


async def chat(
    messages: list,
    temperature: float = 0.2,
    max_tokens: int = 4000,
    think: bool = True,
    timeout: float | None = None,
) -> str:
    """think=False：抽取/分类类任务关闭推理模型的 thinking 阶段（网关不识别该字段时无副作用）。
    timeout：可选主通道单次等待上限（秒）；默认使用 PRIMARY_CHAT_TIMEOUT，长文本任务（如申论批改）可显式传更大值避免误触发熔断。"""
    base, key, model = _endpoint(messages)
    img = _has_image(messages)
    channel = "main" if img else "text"
    used_model = model
    if (not base or not key) and _rescue_ok(messages):
        base, key, model = RESCUE_BASE_URL, RESCUE_API_KEY, RESCUE_MODEL
        channel, used_model = "rescue", RESCUE_MODEL
    elif not _main_only() and _rescue_ok(messages) and _breaker_is_open(base, model):
        base, key, model = RESCUE_BASE_URL, RESCUE_API_KEY, RESCUE_MODEL
        channel, used_model = "rescue", RESCUE_MODEL
    _require_configured(base, key)
    primary_timeout = float(timeout) if timeout is not None else PRIMARY_CHAT_TIMEOUT
    t0 = time.perf_counter()
    ok = False
    try:
        async with _async_client() as client:
            max_attempts = 12 if _main_only() else 3
            for attempt in range(max_attempts):
                has_rescue = not _main_only() and _rescue_ok(messages) and channel != "rescue"
                try:
                    post_coro = client.post(
                        f"{base}/v1/chat/completions",
                        headers={"Authorization": f"Bearer {key}"},
                        json=_body(model, messages, temperature, max_tokens, think),
                    )
                    if has_rescue:
                        resp = await asyncio.wait_for(post_coro, timeout=primary_timeout)
                    elif timeout is not None:
                        resp = await asyncio.wait_for(post_coro, timeout=float(timeout))
                    else:
                        resp = await post_coro
                except (httpx.HTTPError, asyncio.TimeoutError) as e:
                    # 中转站偶发"挂起不回"：批量模式退避重试；普通模式网络/超时异常立即回落 rescue
                    if _main_only() and attempt < max_attempts - 1:
                        wait = min(60.0, 5.0 * (attempt + 1))
                        log.warning("[llm] %s %s, main-only retry %d/%d in %.0fs", model, type(e).__name__, attempt + 1, max_attempts, wait)
                        await asyncio.sleep(wait)
                        continue
                    if has_rescue:
                        _breaker_record_fail(base, model)
                        log.warning("[llm] main %s %s, fallback to rescue %s", model, type(e).__name__, RESCUE_MODEL)
                        channel, used_model = "rescue", RESCUE_MODEL
                        resp = await client.post(
                            f"{RESCUE_BASE_URL}/v1/chat/completions",
                            headers={"Authorization": f"Bearer {RESCUE_API_KEY}"},
                            json=_body(RESCUE_MODEL, messages, temperature, max_tokens, think),
                        )
                        resp.raise_for_status()
                        text = _content(resp.json())
                        ok = True
                        return text
                    raise
                if _main_only():
                    if (resp.status_code >= 500 or resp.status_code in _QUOTA_CODES) and attempt < max_attempts - 1:
                        wait = min(60.0, 5.0 * (attempt + 1))
                        log.warning("[llm] %s status=%s, main-only retry %d/%d in %.0fs", model, resp.status_code, attempt + 1, max_attempts, wait)
                        await asyncio.sleep(wait)
                        continue
                    resp.raise_for_status()
                    text = _content(resp.json())
                    ok = True
                    return text
                if resp.status_code >= 500 and attempt < 2 and not has_rescue:
                    await asyncio.sleep(2 * (attempt + 1))
                    continue
                if resp.status_code >= 500 and FALLBACK_MODEL and model != FALLBACK_MODEL:
                    channel, used_model = "fallback", FALLBACK_MODEL
                    resp = await client.post(
                        f"{base}/v1/chat/completions",
                        headers={"Authorization": f"Bearer {key}"},
                        json=_body(FALLBACK_MODEL, messages, temperature, max_tokens, think),
                    )
                if (resp.status_code in _QUOTA_CODES or resp.status_code >= 500) and _rescue_ok(messages):
                    _breaker_record_fail(base, model)
                    channel, used_model = "rescue", RESCUE_MODEL
                    log.warning("[llm] main %s status=%s, fallback to rescue %s", model, resp.status_code, RESCUE_MODEL)
                    resp = await client.post(
                        f"{RESCUE_BASE_URL}/v1/chat/completions",
                        headers={"Authorization": f"Bearer {RESCUE_API_KEY}"},
                        json=_body(RESCUE_MODEL, messages, temperature, max_tokens, think),
                    )
                resp.raise_for_status()
                payload = resp.json()
                try:
                    text = _content(payload)
                except EmptyReply:
                    # 主通道空回复（推理耗尽 max_tokens 等）按失败处理：
                    # 还有 rescue 时换端点重试一次；若已在最终通道且确属长思考耗尽预算，则关闭思考重试一次
                    if _rescue_ok(messages) and channel != "rescue":
                        _breaker_record_fail(base, model)
                        log.warning("[llm] %s empty reply, fallback to rescue %s", model, RESCUE_MODEL)
                        channel, used_model = "rescue", RESCUE_MODEL
                        resp = await client.post(
                            f"{RESCUE_BASE_URL}/v1/chat/completions",
                            headers={"Authorization": f"Bearer {RESCUE_API_KEY}"},
                            json=_body(RESCUE_MODEL, messages, temperature, max_tokens, think),
                        )
                        resp.raise_for_status()
                        payload = resp.json()
                        try:
                            text = _content(payload)
                        except EmptyReply:
                            if think and _is_reasoning_exhausted(payload):
                                log.warning("[llm] rescue %s exhausted reasoning, retrying with think=False", RESCUE_MODEL)
                                resp = await client.post(
                                    f"{RESCUE_BASE_URL}/v1/chat/completions",
                                    headers={"Authorization": f"Bearer {RESCUE_API_KEY}"},
                                    json=_body(RESCUE_MODEL, messages, temperature, max_tokens, False),
                                )
                                resp.raise_for_status()
                                text = _content(resp.json())
                            else:
                                raise
                    elif think and _is_reasoning_exhausted(payload):
                        log.warning("[llm] %s exhausted reasoning, retrying with think=False", used_model)
                        retry_base = RESCUE_BASE_URL if channel == "rescue" else base
                        retry_key = RESCUE_API_KEY if channel == "rescue" else key
                        resp = await client.post(
                            f"{retry_base}/v1/chat/completions",
                            headers={"Authorization": f"Bearer {retry_key}"},
                            json=_body(used_model, messages, temperature, max_tokens, False),
                        )
                        resp.raise_for_status()
                        text = _content(resp.json())
                    else:
                        raise
                if channel in ("main", "text"):
                    _breaker_record_ok(base, model)
                ok = True
                return text
        raise RuntimeError("LLM 请求重试耗尽")
    finally:
        from app.db.analytics import record_llm
        record_llm(channel, used_model, ok, (time.perf_counter() - t0) * 1000, img, False)


class Thinking:
    """推理模型 reasoning 阶段的进度标记（chat_stream(with_thinking=True) 时产出）：chars 为累计推理字数。"""

    __slots__ = ("chars",)

    def __init__(self, chars: int):
        self.chars = chars


@overload
def chat_stream(messages: list, temperature: float = ..., max_tokens: int = ..., with_thinking: Literal[False] = ..., think: bool = ...) -> AsyncIterator[str]: ...
@overload
def chat_stream(messages: list, temperature: float = ..., max_tokens: int = ..., *, with_thinking: bool, think: bool = ...) -> AsyncIterator["str | Thinking"]: ...


async def chat_stream(messages: list, temperature: float = 0.2, max_tokens: int = 4000, with_thinking: bool = False, think: bool = True):  # type: ignore[misc]
    """逐段产出模型输出文本。with_thinking=True 时在正文之前额外产出 Thinking 进度（推理模型 reasoning_content 不落正文，
    默认被丢弃，正文首字前调用方拿不到任何信号）。think=False 关闭推理阶段（网关不识别该字段时无副作用，
    此时 with_thinking=True 仍能把实际发生的 reasoning 透出为进度）。"""
    base, key, model = _endpoint(messages)
    img = _has_image(messages)
    tries = []
    if base and key:
        if not (_rescue_ok(messages) and _breaker_is_open(base, model)):
            tries.append(("main" if img else "text", base, key, model))
        if FALLBACK_MODEL and FALLBACK_MODEL != model and not (_rescue_ok(messages) and _breaker_is_open(base, FALLBACK_MODEL)):
            tries.append(("fallback", base, key, FALLBACK_MODEL))
    if _rescue_ok(messages):
        tries.append(("rescue", RESCUE_BASE_URL, RESCUE_API_KEY, RESCUE_MODEL))
    if not tries:
        _require_configured(base, key)
    async with _async_client() as client:
        for i, (ch, b, k, m) in enumerate(tries):
            t0 = time.perf_counter()
            attempt_ok = False
            has_next = i < len(tries) - 1
            now_mono = time.monotonic()
            first_deadline = (now_mono + PRIMARY_STREAM_TIMEOUT) if has_next else None
            content_deadline = (now_mono + PRIMARY_STREAM_TIMEOUT * 2) if has_next else None
            try:
                cur_think = think
                retried_no_think = False
                while True:
                    stream_cm = client.stream(
                        "POST",
                        f"{b}/v1/chat/completions",
                        headers={"Authorization": f"Bearer {k}"},
                        json={**_body(m, messages, temperature, max_tokens, cur_think), "stream": True},
                    )
                    resp = await (
                        asyncio.wait_for(stream_cm.__aenter__(), timeout=PRIMARY_STREAM_TIMEOUT)
                        if has_next
                        else stream_cm.__aenter__()
                    )
                    try:
                        if (resp.status_code >= 500 or resp.status_code in _QUOTA_CODES) and has_next:
                            _breaker_record_fail(b, m)
                            break
                        resp.raise_for_status()
                        thinking_chars = content_chars = 0
                        finish = None
                        line_iter = resp.aiter_lines().__aiter__()
                        while True:
                            if first_deadline is not None and content_chars == 0:
                                deadline = first_deadline if thinking_chars == 0 else content_deadline
                                rem = (deadline or first_deadline) - time.monotonic()
                                if rem <= 0:
                                    raise asyncio.TimeoutError("primary stream first-content timeout")
                                try:
                                    line = await asyncio.wait_for(line_iter.__anext__(), timeout=rem)
                                except StopAsyncIteration:
                                    break
                            else:
                                try:
                                    line = await line_iter.__anext__()
                                except StopAsyncIteration:
                                    break
                            if not line.startswith("data:"):
                                continue
                            payload = line[5:].strip()
                            if payload == "[DONE]":
                                break
                            try:
                                choice = json.loads(payload)["choices"][0]
                                d = choice["delta"]
                            except (json.JSONDecodeError, KeyError, IndexError, TypeError):
                                continue
                            if not isinstance(d, dict):
                                continue
                            finish = choice.get("finish_reason") or finish
                            delta = d.get("content")
                            if delta:
                                content_chars += len(delta)
                                yield delta
                            elif with_thinking:
                                reasoning = d.get("reasoning_content") or d.get("reasoning")
                                if reasoning:
                                    thinking_chars += len(reasoning)
                                    yield Thinking(thinking_chars)
                        if finish == "length" or not content_chars:
                            log.warning(
                                "[llm] stream %s finish=%s content=%d reasoning_chars=%d max_tokens=%d",
                                m, finish, content_chars, thinking_chars, max_tokens,
                            )
                        if not content_chars and has_next:
                            _breaker_record_fail(b, m)
                            break
                        # 最终通道（如 rescue/deepseek-flash）长思考耗尽预算导致正文为空：关闭思考自动重试一次
                        if not content_chars and not has_next and cur_think and not retried_no_think and thinking_chars >= 500:
                            log.warning(
                                "[llm] stream %s exhausted reasoning (%d chars), retrying once with think=False",
                                m, thinking_chars,
                            )
                            cur_think = False
                            retried_no_think = True
                            continue
                        attempt_ok = bool(content_chars)
                        if attempt_ok and ch in ("main", "text", "fallback"):
                            _breaker_record_ok(b, m)
                        return
                    finally:
                        await stream_cm.__aexit__(None, None, None)
                continue
            except (httpx.HTTPError, asyncio.TimeoutError) as e:
                if has_next:
                    _breaker_record_fail(b, m)
                    log.warning("[llm] stream %s %s, fallback to next channel", m, type(e).__name__)
                    continue
                raise
            finally:
                from app.db.analytics import record_llm
                record_llm(ch, m, attempt_ok, (time.perf_counter() - t0) * 1000, img, True)


async def chat_fast(
    messages: list,
    temperature: float = 0.2,
    max_tokens: int = 2000,
    think: bool = True,
    timeout: float | None = None,
) -> str:
    """轻量任务（分类/抽取）：路由与 chat() 一致——主通道优先，备用端点仅在
    主通道 402/403/429 或 5xx 时接管（按成本优先调度：当前主通道单价远低于备用端点）。"""
    return await chat(messages, temperature=temperature, max_tokens=max_tokens, think=think, timeout=timeout)


def image_content(images, mime_or_text=None, text=None) -> list:
    """识题消息体：支持单图或多图。

    多图签名 image_content([(b64, mime), ...], text)；
    旧签名 image_content(b64, mime, text) 兼容保留。
    """
    if isinstance(images, str):
        images = [(images, mime_or_text or "image/jpeg")]
        text = text if text is not None else ""
    else:
        text = mime_or_text or ""
    return [{"type": "text", "text": text}] + [
        {"type": "image_url", "image_url": {"url": f"data:{m or 'image/jpeg'};base64,{b}"}}
        for b, m in images
    ]


async def chat_json(messages: list, fast: bool = False, **kw) -> dict:
    raw = await (chat_fast(messages, **kw) if fast else chat(messages, **kw))
    text = raw.strip()
    if text.startswith("```"):
        if "\n" in text:
            text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
        else:
            text = text.strip("`").strip()
            if text.lower().startswith("json"):
                text = text[4:].strip()
    return json.loads(text)
