# Practice Side AI Assistant Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an inline, context-aware streaming AI assistant to the H5 practice page (`practice.vue`)—permanently docked in the right sidebar on desktop (`≥900px`, with keyboard shortcuts collapsed by default), accessible via bottom-bar drawer on mobile (`<900px`), supporting pre-answer no-spoiler concept Q&A, post-answer analysis follow-up, and desktop fine-pointer word-selection quick ask.

**Architecture:** Extend existing fast-streaming `/api/followup` & `/api/followup/stream` (`think=False`) with an optional `reveal` flag (default `True` for 100% backward compatibility) and server-side spoiler stripping when `reveal=False`. Keep pure context/prompt/selection logic in `frontend-uni/src/practice/side-ai.js`, lift per-question thread & stream-abort state into `practice.vue` via `frontend-uni/src/practice/side-ai-ops.js` (so desktop card, mobile sheet, and post-settlement「逐题回顾」share one source of truth), and render through one reusable component `frontend-uni/src/components/practice-side-ai/practice-side-ai.vue`.

**Tech Stack:** FastAPI + Python pytest (backend), Vue 3 + uni-app H5 + Vitest + ESLint + design-token linter (frontend).

**Spec:** `docs/superpowers/specs/2027-01-02-practice-side-ai-design.md`

## Global Constraints

- Only semantic CSS variables from `frontend-uni/src/styles/tokens.generated.css` may be used in `.vue` `<style>` blocks: no bare `#hex`, `rgb()`, `rgba()`, `font-size: ...rpx`, `<12px` font sizes, `font-weight: 700/800/bold`, `word-break: break-all`, layout-property transitions, bare durations/easings, gradients, or unannotated `box-shadow` (floating overlays must include `/* kg-allow */` on the `box-shadow` line).
- `frontend-uni/tests/practice-r465-audit.test.js` must stay green: keep `.top-mod`, `.icon-btn`, `.rz`, `<kg-sheet v-model="(?:cardOpen|toolsOpen|reportOpen)"` count = 3, and all font sizes `>= 12px` in `practice.vue`.
- `backend/tests/test_track_whitelist_sync.py` must stay green: every `trackEvent('...')` literal added under `frontend-uni/src/` must be registered in `backend/app/services/team.py`.
- `POST /api/followup` and `POST /api/followup/stream` must remain 100% backward compatible for `pages/ask/ask.vue` (`reveal` omitted defaults to `True`, `think=False`, `with_thinking=True`).
- `examMode` must hide all Side AI entrypoints (desktop card, mobile toolbar button, drawer, and selection pill).
- `offline === true` must disable sending/quick prompts and display a clear offline notice.
- Existing `practice.vue`「用花生十三方法详解这道题」(`deepExplain`) navigation to `pages/ask/ask` must remain intact.

## Review Focus

1. **Client sends `explanation`/`correct_answer`/`user_answer` while `reveal: false`**: Backend must enforce a server-side firewall and omit all answer/explanation fields from LLM messages (covered in Task 1).
2. **Question switch mid-stream & settlement page (`!cur`) →「逐题回顾」/ `deferMode` post-submit review**: Background stream finishes into its origin question bucket without polluting the active question; entering `!cur` closes drawer/pill and aborts in-flight streams while preserving `threads`, whereas starting a new practice set or leaving wipes `threads` (covered in Task 3 & Task 4).
3. **Desktop mouse-drag text selection inside an unrevealed option**: Must not trigger `kg-option-group` `pick(k)`, and touch devices must keep 350ms `@longpress` option exclusion untouched (covered in Task 4).
4. **Chinese IME composition Enter (`isComposing`) & practice shortcut isolation**: Pressing Enter during IME composition must not send a partial query, and typing in Side AI input must not trigger `practice.vue` shortcuts (`A-D`, `Enter`, `←/→`, `G`, `X`) (covered in Task 3 & Task 4).
5. **Image-dependent questions (图形推理 / chart-image 资料分析) & empty `explanation` when `reveal=true`**: Context injects the anti-hallucination image note and selects image-aware pre-reveal quick prompts; backend omits empty `讲解：` sections cleanly (covered in Task 1 & Task 2).

---

### Task 1: Backend No-Spoiler Follow-Up Mode & Telemetry Whitelist

**Files:**
- Modify: `backend/app/services/engine.py:216-246`
- Modify: `backend/app/api/ai.py:415-455`
- Modify: `backend/app/services/team.py:570-590`
- Test: `backend/tests/test_practice_side_ai_followup.py`

**Interfaces:**
- Consumes: `app.services.llm.chat_fast`, `app.services.llm.chat_stream`, `app.services.sse.relay`
- Produces:
  - `engine.FOLLOWUP_CONCEPT_SYSTEM: str`
  - `engine.followup(question_text: str, explanation: str, history: list, query: str, *, reveal: bool = True, user_answer: str | None = None, correct_answer: str | None = None, module_name: str | None = None) -> str`
  - `engine.followup_stream(question_text: str, explanation: str, history: list, query: str, with_thinking: bool = False, *, reveal: bool = True, user_answer: str | None = None, correct_answer: str | None = None, module_name: str | None = None)`
  - `POST /api/followup` and `POST /api/followup/stream` accepting optional JSON fields `reveal: bool = True`, `user_answer: str`, `correct_answer: str`, `module_name: str`
  - `/api/track` whitelist entries: `"practice_ai_send"`, `"practice_ai_select"`, `"practice_ai_open"`

- [ ] **Step 1: Write failing backend tests in `backend/tests/test_practice_side_ai_followup.py`**

```python
import json
from app.api import ai as ai_api
from app.services import engine, llm


def test_followup_messages_unrevealed_strips_spoiler_fields():
    msgs = engine._followup_messages(
        question_text="夫妻一方擅自出售共有房屋给善意第三人的后果是：\nA.无效 B.善意取得",
        explanation="正确答案 B，依据民法典物权编善意取得制度。",
        history=[{"role": "user", "content": "什么是共有房屋"}, {"role": "assistant", "content": "夫妻共同拥有的房产"}],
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
        question_text="题干",
        explanation="",
        history=[],
        query="为什么选 B",
        reveal=True,
        user_answer="A",
        correct_answer="B",
        module_name="常识判断",
    )
    assert msgs[0]["content"] == engine.FOLLOWUP_SYSTEM
    ctx = msgs[1]["content"]
    assert "标准答案：B" in ctx
    assert "用户所选：A" in ctx
    assert "讲解：\n" not in ctx


def test_api_followup_stream_unrevealed_firewall(client, monkeypatch):
    captured = {}

    def _fake_stream(messages, temperature=0.2, max_tokens=1500, with_thinking=False, think=True):
        captured["messages"] = messages
        captured["think"] = think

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
    joined = json.dumps(captured["messages"], ensure_ascii=False)
    assert "SECRET_EXPLANATION_B" not in joined
    assert "标准答案" not in joined
    assert "用户所选" not in joined
    assert "善意指不知情" in r.text


def test_api_followup_non_stream_passes_reveal_and_answers(client, monkeypatch):
    captured = {}

    async def _fake_fast(messages, temperature=0.2, max_tokens=1500, think=False):
        captured["messages"] = messages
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
            "reveal": True,
            "history": [],
            "query": "为什么 A 不对",
        },
    )
    assert r.status_code == 200
    assert r.json()["answer"] == "因为 A 忽略了善意取得要件。"
    ctx = captured["messages"][1]["content"]
    assert "标准答案：B" in ctx and "用户所选：A" in ctx and "解析内容" in ctx


def test_practice_ai_track_events_whitelisted(client):
    for ev in ("practice_ai_send", "practice_ai_select", "practice_ai_open"):
        r = client.post("/api/track", json={"event": ev, "uid": f"ut_{ev}"})
        assert r.status_code == 200, f"{ev}: {r.text}"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest backend/tests/test_practice_side_ai_followup.py -v`
Expected: FAIL (`FOLLOWUP_CONCEPT_SYSTEM` missing, unexpected keyword argument `reveal`, 400 on `/api/track`).

- [ ] **Step 3: Implement backend changes in `engine.py`, `ai.py`, and `team.py`**

- In `backend/app/services/engine.py`:
  - Add `FOLLOWUP_CONCEPT_SYSTEM`: instructs the model it is a 公考刷题概念助教 helping a student who has NOT answered yet; explain terminology/concepts/formulas/reading angles plainly (with a short everyday example when helpful); **严禁** revealing/hinting the correct option letter or judging A/B/C/D options; if the student directly asks for the answer, politely invite them to pick an option first and review afterward; concise Markdown, no LaTeX, never fabricate image details when images aren't provided.
  - Extend `_followup_messages(question_text, explanation, history, query, *, reveal=True, user_answer=None, correct_answer=None, module_name=None)`:
    - Normalize `is_revealed = reveal is not False`.
    - When `is_revealed` is `False`, use `FOLLOWUP_CONCEPT_SYSTEM`, omit `explanation`, `correct_answer`, and `user_answer`, and build context from optional `模块：{module_name}` + `题目：\n{question_text[:3000]}` with assistant ack `"好的，我已看到题干。我会帮你解释概念和审题思路，不会透露答案，请问哪里不明白？"`.
    - When `is_revealed` is `True`, use `FOLLOWUP_SYSTEM`, build context from optional `模块：{module_name}`, `题目：\n{question_text[:3000]}`, optional `标准答案：{correct_answer}`, optional `用户所选：{user_answer}`, and optional `讲解：\n{explanation[:3000]}` (only when `explanation.strip()` is non-empty).
  - Forward `reveal`, `user_answer`, `correct_answer`, `module_name` through `followup()` and `followup_stream()` (keeping `think=False`, `max_tokens=1500`).
- In `backend/app/api/ai.py`:
  - Add helper `_followup_opts(body: dict) -> dict` extracting:
    - `reveal = False if body.get("reveal") is False else True`
    - `user_answer = str(body.get("user_answer") or "").strip()[:16] if reveal else None`
    - `correct_answer = str(body.get("correct_answer") or "").strip()[:16] if reveal else None`
    - `module_name = str(body.get("module_name") or "").strip()[:32] or None`
  - Pass `explanation="" if not opts["reveal"] else (body.get("explanation") or "")` and `**opts` in both `api_followup` and `api_followup_stream`.
- In `backend/app/services/team.py`:
  - Add `"practice_ai_send"`, `"practice_ai_select"`, `"practice_ai_open"` to the `/api/track` event whitelist.

- [ ] **Step 4: Run backend tests to verify pass + no regression**

Run: `pytest backend/tests/test_practice_side_ai_followup.py backend/tests/test_user_feedback_sso_ai_speed.py backend/tests/test_track_whitelist_sync.py -v`
Expected: All PASS.

- [ ] **Step 5: Commit Task 1**

```bash
git add backend/app/services/engine.py backend/app/api/ai.py backend/app/services/team.py backend/tests/test_practice_side_ai_followup.py
git commit -m "feat(ai): support no-spoiler concept mode on followup endpoints"
```

---

### Task 2: Frontend Pure Logic (`side-ai.js`) & `streamFollowup` Payload Extension

**Files:**
- Create: `frontend-uni/src/practice/side-ai.js`
- Modify: `frontend-uni/src/api/ai.js:40-75,150-168`
- Test: `frontend-uni/tests/practice-side-ai-logic.test.js`

**Interfaces:**
- Consumes: `askPrefill` (`../ask/ask-prefill.js`), `isExplanationCovered` (`./exp-dup.js`), `questionImages` & `optionImages` (`../utils/q-imgs.js`), `normAnswerLetters` (`../review/review-opts.js`)
- Produces (`frontend-uni/src/practice/side-ai.js`):
  - `isPracticeAiRevealed({ examMode, deferMode, resultSent, beiMode, picked }): boolean`
  - `practiceAiQuestionKey(q, idx): string`
  - `hasQuestionVisuals(q): boolean`
  - `buildSideAiContext(q, { reveal, picked, beiMode, moduleName }): { questionText: string, explanation: string, userAnswer: string, correctAnswer: string, moduleName: string, hasImages: boolean }`
  - `sideAiQuickPrompts({ reveal, picked, answer, beiMode, hasImages }): string[]`
  - `extractSelectionTerm(rawText): { term: string, query: string } | null`
  - `buildFollowupHistory(messages, maxTurns = 6): Array<{ role: 'user' | 'assistant', content: string }>`
- Produces (`frontend-uni/src/api/ai.js`):
  - `streamFollowup({ questionText, explanation, history, query, reveal, userAnswer, correctAnswer, moduleName, onDelta, onThinking, signal })`

- [ ] **Step 1: Write failing unit tests in `frontend-uni/tests/practice-side-ai-logic.test.js`**

```js
import { describe, it, expect } from 'vitest';
import {
  isPracticeAiRevealed,
  practiceAiQuestionKey,
  hasQuestionVisuals,
  buildSideAiContext,
  sideAiQuickPrompts,
  extractSelectionTerm,
  buildFollowupHistory,
} from '../src/practice/side-ai.js';

describe('practice/side-ai pure logic', () => {
  it('isPracticeAiRevealed handles normal, beiMode, deferMode, and examMode', () => {
    expect(isPracticeAiRevealed({ examMode: true, picked: 'A', beiMode: true })).toBe(false);
    expect(isPracticeAiRevealed({ examMode: false, beiMode: true, picked: '' })).toBe(true);
    expect(isPracticeAiRevealed({ examMode: false, deferMode: false, picked: '' })).toBe(false);
    expect(isPracticeAiRevealed({ examMode: false, deferMode: false, picked: 'A' })).toBe(true);
    expect(isPracticeAiRevealed({ examMode: false, deferMode: true, resultSent: false, picked: 'A' })).toBe(false);
    expect(isPracticeAiRevealed({ examMode: false, deferMode: true, resultSent: true, picked: 'A' })).toBe(true);
  });

  it('practiceAiQuestionKey prefers numeric id and falls back to idx', () => {
    expect(practiceAiQuestionKey({ id: 42 }, 3)).toBe('q:42');
    expect(practiceAiQuestionKey({ question: 'no id' }, 3)).toBe('idx:3');
  });

  it('buildSideAiContext strips answer & explanation when reveal=false and keeps them when reveal=true', () => {
    const q = {
      id: 6,
      question: '“夫妻一方擅自出售共有房屋”给善意第三人的后果是：',
      options: { A: '自始无效', B: '善意取得' },
      answer: 'B',
      hs_explanation: '依据民法典善意取得制度选B。',
      explanation: '依据民法典善意取得制度选B。',
      xp_explanation: '补充视角：注意登记要件。',
    };
    const hidden = buildSideAiContext(q, { reveal: false, picked: 'A', beiMode: false, moduleName: '常识判断' });
    expect(hidden.questionText).toContain('善意第三人');
    expect(hidden.explanation).toBe('');
    expect(hidden.correctAnswer).toBe('');
    expect(hidden.userAnswer).toBe('');
    expect(hidden.hasImages).toBe(false);

    const shown = buildSideAiContext(q, { reveal: true, picked: 'A', beiMode: false, moduleName: '常识判断' });
    expect(shown.correctAnswer).toBe('B');
    expect(shown.userAnswer).toBe('A');
    expect(shown.explanation).toContain('善意取得制度');
    expect(shown.explanation).toContain('注意登记要件');
  });

  it('buildSideAiContext detects question/option images and injects anti-hallucination note', () => {
    const q = {
      id: 99,
      question: '从所给四个图形中选择最合适的一个填入问号处：',
      options: { A: '', B: '', C: '', D: '' },
      image: '/static/q/99.png',
      option_imgs: { A: '/static/q/99a.png' },
      answer: 'C',
    };
    expect(hasQuestionVisuals(q)).toBe(true);
    const ctx = buildSideAiContext(q, { reveal: false, picked: '', beiMode: false, moduleName: '判断推理' });
    expect(ctx.hasImages).toBe(true);
    expect(ctx.questionText).toContain('未传入图片');
  });

  it('sideAiQuickPrompts adapts across unrevealed-text, unrevealed-image, revealed-wrong, and revealed-right', () => {
    const pUnrev = sideAiQuickPrompts({ reveal: false, hasImages: false });
    const pImg = sideAiQuickPrompts({ reveal: false, hasImages: true });
    const pWrong = sideAiQuickPrompts({ reveal: true, picked: 'A', answer: 'B', beiMode: false });
    const pRight = sideAiQuickPrompts({ reveal: true, picked: 'B', answer: 'B', beiMode: false });
    expect(pUnrev.some((s) => s.includes('专业名词'))).toBe(true);
    expect(pImg.some((s) => s.includes('图形/图表'))).toBe(true);
    expect(pWrong.some((s) => s.includes('为什么我选的项不对'))).toBe(true);
    expect(pRight.some((s) => s.includes('秒杀'))).toBe(true);
  });

  it('extractSelectionTerm filters noise and formats valid terms', () => {
    expect(extractSelectionTerm('  “善意”  ')).toEqual({
      term: '善意',
      query: '这道题里的「善意」是什么意思？',
    });
    expect(extractSelectionTerm('')).toBeNull();
    expect(extractSelectionTerm('A.')).toBeNull();
    expect(extractSelectionTerm('6')).toBeNull();
    expect(extractSelectionTerm('，。！？')).toBeNull();
    expect(extractSelectionTerm('字'.repeat(41))).toBeNull();
  });

  it('buildFollowupHistory keeps last 6 completed user/ai messages and skips streaming/error', () => {
    const msgs = [
      { role: 'user', content: 'q1' },
      { role: 'ai', content: 'a1' },
      { role: 'user', content: 'q2' },
      { role: 'ai', content: '', error: '网络异常' },
      { role: 'user', content: 'q3' },
      { role: 'ai', content: 'a3', streaming: true },
    ];
    expect(buildFollowupHistory(msgs)).toEqual([
      { role: 'user', content: 'q1' },
      { role: 'assistant', content: 'a1' },
      { role: 'user', content: 'q2' },
      { role: 'user', content: 'q3' },
    ]);
  });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npx --prefix frontend-uni vitest run tests/practice-side-ai-logic.test.js`
Expected: FAIL (module not found).

- [ ] **Step 3: Implement `frontend-uni/src/practice/side-ai.js` and extend `frontend-uni/src/api/ai.js`**

- Create `frontend-uni/src/practice/side-ai.js` implementing all exported pure functions matching the Interfaces block and spec §5.2 (`questionText` capped at 2400 chars before appending image note, `explanation` deduplicated with `isExplanationCovered` and capped at 2500 chars; `extractSelectionTerm` collapses whitespace, strips leading/trailing quotes/brackets/punctuation, rejects empty, `>40` chars, pure punctuation, single ASCII letter, or pure digits of length ≤2).
- Update `streamFollowup` in `frontend-uni/src/api/ai.js` (both `#ifdef H5` and `#ifndef H5` implementations) to include `reveal` (when `typeof reveal === 'boolean'`), `user_answer` (when `userAnswer`), `correct_answer` (when `correctAnswer`), and `module_name` (when `moduleName`) in the JSON body.

- [ ] **Step 4: Run vitest to verify pass**

Run: `npx --prefix frontend-uni vitest run tests/practice-side-ai-logic.test.js`
Expected: All PASS.

- [ ] **Step 5: Commit Task 2**

```bash
git add frontend-uni/src/practice/side-ai.js frontend-uni/src/api/ai.js frontend-uni/tests/practice-side-ai-logic.test.js
git commit -m "feat(practice): add side AI pure context logic and followup params"
```

---

### Task 3: Page-Scoped Side AI Controller (`side-ai-ops.js`) & Reusable Component (`practice-side-ai.vue`)

**Files:**
- Create: `frontend-uni/src/practice/side-ai-ops.js`
- Create: `frontend-uni/src/components/practice-side-ai/practice-side-ai.vue`
- Test: `frontend-uni/tests/practice-side-ai-ops.test.js`

**Interfaces:**
- Consumes:
  - `side-ai.js` (`isPracticeAiRevealed`, `practiceAiQuestionKey`, `buildSideAiContext`, `sideAiQuickPrompts`, `buildFollowupHistory`)
  - `api/api.js` (`streamFollowup`, `hasAccessCode`, `fetchAccessInfo`, `promptAccessCode`, `trackEvent`)
  - `api/api-policy.js` (`failBannerText`)
  - `ask/ask-link.js` (`thinkingLabel`, `thinkingSecs`)
  - `utils/md.js` (`md`)
- Produces (`frontend-uni/src/practice/side-ai-ops.js` mixin for `practice.vue`):
  - Data fields initialized in `practice.vue`: `sideAiOpen: false`, `sideAiThreads: {}`, `sideAiDrafts: {}`, `sideAiSelPill: null`
  - Methods:
    - `sideAiKeyForCur(): string`
    - `ensureSideAiAccess(): Promise<boolean>`
    - `sendSideAi(rawQuery, source = 'input'): Promise<boolean>` (returns `true` if sent; uses `originKey` closure so switching questions mid-stream appends tokens safely into `sideAiThreads[originKey]`; sets `this._sideAiAcs[originKey]` AbortController; tracks `practice_ai_send` with `this.cur.module || ''` and `reveal ? 'revealed' : 'concept'`)
    - `stopSideAi(qkey?): void` (aborts `this._sideAiAcs[key]` and marks streaming message `streaming = false`)
    - `retrySideAi(msgId): void` (resends the user query preceding failed AI bubble)
    - `clearSideAiThread(qkey?): void` (aborts key's stream and deletes `sideAiThreads[key]`)
    - `abortAllSideAiStreams(): void` (aborts every active `AbortController` and marks any streaming bubbles finished without deleting `sideAiThreads` — used on settlement `!cur`)
    - `resetSideAi(): void` (calls `abortAllSideAiStreams()`, resets `sideAiThreads = {}`, `sideAiDrafts = {}`, `sideAiOpen = false`, `sideAiSelPill = null` — used on new session / `leave` / `onUnload`)
- Produces (`frontend-uni/src/components/practice-side-ai/practice-side-ai.vue`):
  - Props: `variant` (`'card' | 'sheet'`), `question` (`Object`), `questionKey` (`String`), `moduleName` (`String`), `revealed` (`Boolean`), `picked` (`String`), `beiMode` (`Boolean`), `offline` (`Boolean`), `messages` (`Array`), `draft` (`String`), `canDeepExplain` (`Boolean`)
  - Emits: `update:draft`, `send` (`(text, source)`), `stop`, `retry` (`(msgId)`), `clear`, `deep-explain`

- [ ] **Step 1: Write failing controller tests in `frontend-uni/tests/practice-side-ai-ops.test.js`**

Write Vitest tests mocking `streamFollowup`, `hasAccessCode`, `fetchAccessInfo`, `promptAccessCode`, `trackEvent`, and `uni.showToast` to assert:
1. `sendSideAi` sends `reveal: false` before picking and `reveal: true` with `userAnswer` & `correctAnswer` after picking; transitions seamlessly in the same question thread while keeping earlier messages in `history`.
2. Switching `vm.idx` from Q0 to Q1 while Q0's stream is still pending writes subsequent `onDelta` chunks into `sideAiThreads['q:101']` without leaking into `sideAiThreads['q:102']`.
3. `abortAllSideAiStreams()` aborts active stream and marks `streaming: false` while preserving `sideAiThreads` (settlement page / 逐题回顾 invariant); `resetSideAi()` wipes `sideAiThreads` and closes `sideAiOpen`.
4. `stopSideAi()` aborts only the current question's controller without showing an error banner; network failure populates `error` on the AI bubble and `retrySideAi(msgId)` retries the matching query.
5. When `hasAccessCode()` is false, `fetchAccessInfo()` says `required: true`, and `promptAccessCode()` returns `false`, `sendSideAi` returns `false`, does NOT call `streamFollowup`, and preserves `sideAiDrafts[key]`.
6. When `offline === true` or `examMode === true`, `sendSideAi` returns `false` and does not call `streamFollowup`.

- [ ] **Step 2: Run test to verify it fails**

Run: `npx --prefix frontend-uni vitest run tests/practice-side-ai-ops.test.js`
Expected: FAIL (module not found).

- [ ] **Step 3: Implement `frontend-uni/src/practice/side-ai-ops.js` and `frontend-uni/src/components/practice-side-ai/practice-side-ai.vue`**

- Implement `side-ai-ops.js` matching the exact signatures above. Handle `AbortError` (`err && err.name === 'AbortError'`) gracefully (if user pressed Stop or navigated to settlement, leave any partial text intact or remove empty placeholder without setting `error`).
- Implement `practice-side-ai.vue`:
  - Uses `<kg-card class="side-card side-ai-card">` in `variant === 'card'` mode and bare flex container in `variant === 'sheet'` mode.
  - Header shows `sparkles` icon + `AI 助教` + `<kg-tag :tone="revealed ? 'ok' : 'info'">{{ revealed ? '结合解析追问' : '审题不剧透' }}</kg-tag>` + `清空` button when `messages.length > 0`.
  - Shows `<kg-banner v-if="offline" tone="warn" ... />` when offline.
  - Empty state shows concise guidance (mentioning image limitation when `!revealed && hasImages`) + 3 quick-prompt buttons (`sideAiQuickPrompts`).
  - Scrollable message area (`class="sai-list"`, `min-height: 120px; max-height: 320px;` in card mode, `flex: 1; min-height: 180px;` in sheet mode, `overflow-y: auto; overscroll-behavior: contain`) rendering user bubbles and AI `<rich-text :nodes="m.html" />` with `thinkingLabel(m.thinkSecs)` / `思考中…`, error block + `重试`, and auto-scroll to bottom on message/delta updates.
  - Input row uses `<textarea>` with `@keydown.enter="onEnterKey"` (`if (e.isComposing || e.keyCode === 229 || e.shiftKey) return; e.preventDefault(); submitInput();`), disabled when `offline || isStreaming`, plus primary Send button (switches to `停止` button while `isStreaming`).
  - Optional footer link `需要完整分步拆解？去花生十三详解 ›` when `revealed && canDeepExplain && !offline`.
  - Strictly semantic CSS tokens only, all font sizes `>= var(--fs-caption)` (12px), font weights `400/500/600`.

- [ ] **Step 4: Run vitest & token linter on new component**

Run: `npx --prefix frontend-uni vitest run tests/practice-side-ai-ops.test.js && node tools/design-tokens/lint-pages.mjs --strict --file=practice-side-ai`
Expected: All PASS, 0 lint errors.

- [ ] **Step 5: Commit Task 3**

```bash
git add frontend-uni/src/practice/side-ai-ops.js frontend-uni/src/components/practice-side-ai/practice-side-ai.vue frontend-uni/tests/practice-side-ai-ops.test.js
git commit -m "feat(practice): add reusable side AI assistant component and controller"
```

---

### Task 4: Practice Page Integration, Collapsible Shortcuts, Mobile Drawer & Desktop Word-Selection Ask

**Files:**
- Modify: `frontend-uni/src/components/kg-option-group/kg-option-group.vue:63-70`
- Modify: `frontend-uni/src/pages/practice/practice.vue`
- Test: `frontend-uni/tests/practice-side-ai-integration.test.js`

**Interfaces:**
- Consumes: `sideAiOps` (`../../practice/side-ai-ops.js`), `extractSelectionTerm` / `isPracticeAiRevealed` / `practiceAiQuestionKey` (`../../practice/side-ai.js`), `<practice-side-ai>` component
- Produces:
  - Desktop `#aside`: `材料对照` (optional) → `答题卡` → `<practice-side-ai v-if="!examMode" variant="card" ... />` → collapsible `键盘快捷键` card (collapsed by default, persisted via `uni.getStorageSync('practiceKbdOpen')`)
  - Mobile `<kg-action-bar>` `#tools`: `.kg-tool.kg-tool--m.qsp-trig` AI button (hidden when `examMode`, dot when current question has messages) + `<kg-sheet v-model="sideAiOpen" title="AI 助教">`
  - Desktop fine-pointer H5 selection floating pill `.sai-sel-pill` (`✨ 问 AI「…」`) with `/* kg-allow */` shadow on floating pill, `user-select: text` scoped strictly to `@media (hover: hover) and (pointer: fine)`
  - `kg-option-group.vue`: H5 `window.getSelection()` non-empty guard inside `pick(k)`
  - Session lifecycle hooks: `!cur` calls `abortAllSideAiStreams()` + closes `sideAiOpen` + clears `sideAiSelPill` (keeps `sideAiThreads`); `excludeCurrentQuestion` & undo set `this._keepSideAiOnce = true`; `items` watcher resets `sideAiThreads` unless `_keepSideAiOnce`; `leave()` and `onUnload()` call `resetSideAi()`

- [ ] **Step 1: Write failing integration tests in `frontend-uni/tests/practice-side-ai-integration.test.js`**

Write Vitest tests covering:
1. `kg-option-group.vue` source & runtime `pick(k)`: when H5 `window.getSelection().toString()` returns `'善意'`, `pick('A')` does NOT emit `select` or `update:modelValue`; when selection is empty, `pick('A')` emits normally.
2. `practice.vue` template/script/style contracts:
   - `#aside` mounts `<practice-side-ai` gated by `v-if="!examMode"`, and `键盘快捷键` card defaults `kbdExpanded` to `false` (unless `uni.getStorageSync('practiceKbdOpen')` is truthy) while keeping the「自定义」button accessible when collapsed.
   - Mobile `#tools` has the AI button (`class="kg-tool kg-tool--m qsp-trig"`, `v-if="!examMode"`, `aria-label="AI 助教"`), and `<kg-sheet v-model="sideAiOpen" title="AI 助教">` mounts `<practice-side-ai` with `variant="sheet"`.
   - `onPKeydown`, `onSwipeStart`, `onSwipeEnd`, and `registerNativeBackHandler` all check `sideAiOpen`.
   - `user-select: text` in `practice.vue` is strictly inside `@media (hover: hover) and (pointer: fine)`.
   - `cur` becoming null (`!cur`) invokes `abortAllSideAiStreams()` rather than `resetSideAi()`, while `leave()` and `onUnload()` invoke `resetSideAi()`, and `excludeCurrentQuestion` sets `_keepSideAiOnce = true`.
3. `practice-side-ai.vue` Enter key handler ignores `e.isComposing === true` and `e.shiftKey === true`.

- [ ] **Step 2: Run test to verify it fails**

Run: `npx --prefix frontend-uni vitest run tests/practice-side-ai-integration.test.js`
Expected: FAIL.

- [ ] **Step 3: Implement `kg-option-group.vue` selection guard and integrate into `practice.vue`**

- In `frontend-uni/src/components/kg-option-group/kg-option-group.vue`:
  - Inside `pick(k)`, add `#ifdef H5` check: if `typeof window !== 'undefined' && window.getSelection && String(window.getSelection()).trim()`, return immediately without emitting.
- In `frontend-uni/src/pages/practice/practice.vue`:
  - Import `sideAiOps` from `../../practice/side-ai-ops.js` and `isPracticeAiRevealed`, `practiceAiQuestionKey`, `extractSelectionTerm` from `../../practice/side-ai.js`.
  - Spread `...sideAiOps` into `methods`.
  - Add reactive data: `sideAiOpen: false`, `sideAiThreads: {}`, `sideAiDrafts: {}`, `sideAiSelPill: null`, `kbdExpanded: !!uni.getStorageSync('practiceKbdOpen')`.
  - Add computed properties: `sideAiKey`, `sideAiRevealed`, `curSideAiMessages`, `curSideAiDraft`, `curHasSideAi`, `sideAiModName`.
  - Wire `#aside` card (below `答题卡`, `v-if="!examMode"`), collapsible `键盘快捷键` card (single compact header when collapsed, `展开`/`收起` toggle button persisted to `practiceKbdOpen`, keeping `自定义` visible), mobile toolbar AI button + dot, and `<kg-sheet v-model="sideAiOpen" title="AI 助教">`.
  - Wire H5 desktop fine-pointer selection listener (`window.matchMedia('(hover: hover) and (pointer: fine)')`) inside `onShow` / cleaned up in `onHide` & `onUnload`: listens to `mouseup` / `selectionchange` (debounced ~120ms) and `scroll` / `Escape`; checks selection node is inside the practice main question/analysis wrapper (`ref="practiceMain"` or `.kg-two__main`), not inside `.side-ai-card` / inputs; computes clamped viewport coordinates for `.sai-sel-pill`; clicking pill clears selection, hides pill, calls `trackEvent('practice_ai_select', this.cur.module || '', this.sideAiRevealed ? 'revealed' : 'concept')`, opens `sideAiOpen = true` if `window.innerWidth < 900`, and calls `this.sendSideAi(pill.query, 'select')`.
  - Wire lifecycle:
    - `items` watcher: if `this._keepSideAiOnce`, clear flag and keep threads; else call `this.resetSideAi()`.
    - `idx` watcher: hide `sideAiSelPill`.
    - `cur` watcher when `!v`: `this.sideAiOpen = false; this.sideAiSelPill = null; this.abortAllSideAiStreams();` (keeps `sideAiThreads` for 逐题回顾!).
    - `excludeCurrentQuestion` and its undo callback: set `this._keepSideAiOnce = true` before assigning `this.items`.
    - `leave()` & `onUnload()`: call `this.resetSideAi()`.
    - `onPKeydown` & `onSwipeStart` / `onSwipeEnd` & `registerNativeBackHandler`: add `this.sideAiOpen` checks; `Escape` in `onPKeydown` dismisses `sideAiSelPill` if visible.
  - Ensure mobile `kg-action-bar` stays single-row at 360px/375px (check tool width/spacing).

- [ ] **Step 4: Run full frontend & backend test suites, linters, and H5 build**

Run:
1. `pytest backend/tests/test_practice_side_ai_followup.py backend/tests/test_track_whitelist_sync.py backend/tests/test_user_feedback_sso_ai_speed.py -v`
2. `npm --prefix frontend-uni run test`
3. `npm --prefix frontend-uni run lint`
4. `npm --prefix frontend-uni run build:h5`
Expected: All tests PASS, ESLint + token lint 0 errors, H5 build succeeds.

- [ ] **Step 5: Commit Task 4 & final live UI verification**

```bash
git add frontend-uni/src/components/kg-option-group/kg-option-group.vue frontend-uni/src/pages/practice/practice.vue frontend-uni/tests/practice-side-ai-integration.test.js
git commit -m "feat(practice): integrate sidebar AI assistant, mobile drawer, and word-selection ask"
```

Then verify live H5 rendering & interaction locally across desktop (1440px light/dark) and mobile (375px/360px):
- Unrevealed Q&A (no-spoiler badge & prompt), answering question transitions badge to「结合解析追问」while preserving prior thread, switching questions isolates threads and switching back restores them, desktop mouse-drag word selection shows floating pill without triggering option pick, collapsible shortcuts toggle works, mobile bottom-bar AI button opens sheet without crowding 360px action bar.
