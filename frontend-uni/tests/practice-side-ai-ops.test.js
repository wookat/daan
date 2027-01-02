import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { reactive, computed } from 'vue';

const mockApi = vi.hoisted(() => ({
  streamFollowup: vi.fn(),
  hasAccessCode: vi.fn(() => true),
  fetchAccessInfo: vi.fn(async () => ({ required: false })),
  promptAccessCode: vi.fn(async () => true),
  trackEvent: vi.fn(),
}));

vi.mock('../src/api/api.js', () => mockApi);

import { sideAiOps } from '../src/practice/side-ai-ops.js';

function makeVm(overrides = {}) {
  const q1 = {
    id: 101,
    module: 'changshi',
    question: '“夫妻一方擅自出售共有房屋”给善意第三人的后果是：',
    options: { A: '自始无效', B: '善意取得' },
    answer: 'B',
    hs_explanation: '依据民法典善意取得制度选B。',
  };
  const q2 = {
    id: 102,
    module: 'yanyu',
    question: '下列填入画横线处最恰当的一项是：',
    options: { A: '相得益彰', B: '相辅相成' },
    answer: 'A',
    explanation: '相得益彰强调配合后效果更好。',
  };
  const vm = {
    session: true,
    items: [q1, q2],
    idx: 0,
    picked: '',
    examMode: false,
    deferMode: false,
    resultSent: false,
    beiMode: false,
    offline: false,
    sideAiOpen: false,
    sideAiThreads: {},
    sideAiDrafts: {},
    sideAiSelPill: null,
    get cur() {
      return this.items[this.idx] || null;
    },
    modName(m) {
      return m === 'changshi' ? '常识判断' : m === 'yanyu' ? '言语理解' : m || '';
    },
    ...overrides,
  };
  Object.assign(vm, sideAiOps);
  return vm;
}

describe('practice/side-ai-ops controller', () => {
  const origUni = globalThis.uni;

  beforeEach(() => {
    vi.clearAllMocks();
    mockApi.hasAccessCode.mockReturnValue(true);
    mockApi.fetchAccessInfo.mockResolvedValue({ required: false });
    mockApi.promptAccessCode.mockResolvedValue(true);
    globalThis.uni = { showToast: vi.fn() };
  });

  afterEach(() => {
    globalThis.uni = origUni;
  });

  it('sends reveal=false before picking, then reveal=true with prior history after picking in the same thread', async () => {
    mockApi.streamFollowup.mockImplementation(async ({ onDelta }) => {
      onDelta('民法中善意指不知情。');
      return { answer: '民法中善意指不知情。' };
    });
    const vm = makeVm();

    const ok1 = await vm.sendSideAi('法律里的善意是什么意思？', 'input');
    expect(ok1).toBe(true);
    expect(mockApi.streamFollowup).toHaveBeenCalledTimes(1);
    const call1 = mockApi.streamFollowup.mock.calls[0][0];
    expect(call1.reveal).toBe(false);
    expect(call1.explanation).toBe('');
    expect(call1.correctAnswer).toBe('');
    expect(call1.userAnswer).toBe('');
    expect(call1.moduleName).toBe('常识判断');
    expect(mockApi.trackEvent).toHaveBeenCalledWith('practice_ai_send', 'changshi', 'concept');

    // Now user answers A (wrong) and asks follow-up on the same question
    vm.picked = 'A';
    mockApi.streamFollowup.mockImplementationOnce(async ({ onDelta }) => {
      onDelta('A 项忽略了善意取得构成要件。');
      return { answer: 'A 项忽略了善意取得构成要件。' };
    });

    const ok2 = await vm.sendSideAi('为什么我选的 A 不对？', 'quick');
    expect(ok2).toBe(true);
    const call2 = mockApi.streamFollowup.mock.calls[1][0];
    expect(call2.reveal).toBe(true);
    expect(call2.userAnswer).toBe('A');
    expect(call2.correctAnswer).toBe('B');
    expect(call2.explanation).toContain('善意取得制度');
    expect(call2.history).toEqual([
      { role: 'user', content: '法律里的善意是什么意思？' },
      { role: 'assistant', content: '民法中善意指不知情。' },
    ]);
    expect(mockApi.trackEvent).toHaveBeenLastCalledWith('practice_ai_send', 'changshi', 'revealed');
    expect(vm.sideAiThreads['q:101']).toHaveLength(4);
  });

  it('switching questions mid-stream delivers remaining chunks to originKey without leaking into new question', async () => {
    let emitDelta;
    let finishStream;
    mockApi.streamFollowup.mockImplementation(
      ({ onDelta }) =>
        new Promise((resolve) => {
          emitDelta = onDelta;
          finishStream = () => resolve({ answer: '第一题的完整回答' });
        })
    );
    const vm = makeVm();

    const p = vm.sendSideAi('什么是善意？');
    // Switch to Q2 while Q1 stream is in flight
    vm.idx = 1;
    emitDelta('第一题的');
    emitDelta('第一题的完整回答');
    finishStream();
    await p;

    expect(vm.sideAiThreads['q:101'][1].content).toBe('第一题的完整回答');
    expect(vm.sideAiThreads['q:101'][1].streaming).toBe(false);
    expect(vm.sideAiThreads['q:102']).toBeUndefined();
  });

  it('abortAllSideAiStreams preserves threads for 逐题回顾 while resetSideAi wipes threads and closes drawer', async () => {
    let capturedSignal;
    mockApi.streamFollowup.mockImplementation(
      ({ onDelta, signal }) =>
        new Promise((_resolve, reject) => {
          capturedSignal = signal;
          onDelta('部分输出');
          signal.addEventListener('abort', () => {
            const err = new Error('Aborted');
            err.name = 'AbortError';
            reject(err);
          });
        })
    );
    const vm = makeVm();
    vm.sideAiOpen = true;
    vm.sideAiSelPill = { term: '善意', query: 'q' };

    const p = vm.sendSideAi('什么是善意？');
    vm.abortAllSideAiStreams();
    await p;

    expect(capturedSignal.aborted).toBe(true);
    expect(vm.sideAiThreads['q:101']).toHaveLength(2);
    expect(vm.sideAiThreads['q:101'][1].streaming).toBe(false);
    expect(vm.sideAiThreads['q:101'][1].content).toBe('部分输出');
    expect(vm.sideAiThreads['q:101'][1].error).toBe('');

    vm.resetSideAi();
    expect(vm.sideAiThreads).toEqual({});
    expect(vm.sideAiDrafts).toEqual({});
    expect(vm.sideAiOpen).toBe(false);
    expect(vm.sideAiSelPill).toBeNull();
  });

  it('records error on failure and retries the failed prompt via retrySideAi', async () => {
    mockApi.streamFollowup.mockRejectedValueOnce(new Error('网络错误，请检查网络后重试'));
    const vm = makeVm();

    await vm.sendSideAi('善意取得是什么？');
    const aiMsg = vm.sideAiThreads['q:101'][1];
    expect(aiMsg.error).toContain('网络错误');
    expect(aiMsg.streaming).toBe(false);

    mockApi.streamFollowup.mockImplementationOnce(async ({ onDelta }) => {
      onDelta('重试后的清晰解释。');
      return { answer: '重试后的清晰解释。' };
    });

    await vm.retrySideAi(aiMsg.id);
    expect(vm.sideAiThreads['q:101']).toHaveLength(2);
    expect(vm.sideAiThreads['q:101'][1].error).toBe('');
    expect(vm.sideAiThreads['q:101'][1].content).toBe('重试后的清晰解释。');
  });

  it('canceling access code prompt preserves draft and skips streamFollowup', async () => {
    mockApi.hasAccessCode.mockReturnValue(false);
    mockApi.fetchAccessInfo.mockResolvedValue({ required: true });
    mockApi.promptAccessCode.mockResolvedValue(false);
    const vm = makeVm();
    vm.sideAiDrafts = { 'q:101': '法律里善意啥意思' };

    const ok = await vm.sendSideAi('法律里善意啥意思');
    expect(ok).toBe(false);
    expect(mockApi.streamFollowup).not.toHaveBeenCalled();
    expect(vm.sideAiDrafts['q:101']).toBe('法律里善意啥意思');
  });

  it('blocks sending when offline or examMode', async () => {
    const vmOff = makeVm({ offline: true });
    expect(await vmOff.sendSideAi('善意是什么')).toBe(false);
    const vmExam = makeVm({ examMode: true });
    expect(await vmExam.sendSideAi('善意是什么')).toBe(false);
    expect(mockApi.streamFollowup).not.toHaveBeenCalled();
  });

  it('Critical #1: reactive Vue 3 Proxy notifies computed consumers on streaming delta, thinking, completion, and error', async () => {
    let emitThinking;
    let emitDelta;
    let resolveStream;
    mockApi.streamFollowup.mockImplementationOnce(
      ({ onThinking, onDelta }) =>
        new Promise((resolve) => {
          emitThinking = onThinking;
          emitDelta = onDelta;
          resolveStream = resolve;
        })
    );
    const vm = reactive(makeVm());
    const snap = computed(() => {
      const list = vm.sideAiThreads['q:101'];
      const ai = list && list[1];
      return ai ? `${ai.thinkSecs}|${ai.content}|${ai.streaming}|${ai.error}` : 'none';
    });

    expect(snap.value).toBe('none');
    const p = vm.sendSideAi('什么是善意？');
    expect(snap.value).toBe('0||true|');

    emitThinking({ secs: 4 });
    expect(snap.value).toBe('4||true|');

    emitDelta('民法里的善意指不知情。');
    expect(snap.value).toBe('0|民法里的善意指不知情。|true|');

    resolveStream({ answer: '民法里的善意指不知情。' });
    await p;
    expect(snap.value).toBe('0|民法里的善意指不知情。|false|');
  });

  it('Important #4: retrySideAi preserves failed message pair when offline or access prompt is canceled', async () => {
    mockApi.streamFollowup.mockRejectedValueOnce(new Error('网络错误，请检查网络后重试'));
    const vm = reactive(makeVm());
    await vm.sendSideAi('善意是什么？');
    const failedId = vm.sideAiThreads['q:101'][1].id;
    expect(vm.sideAiThreads['q:101']).toHaveLength(2);

    vm.offline = true;
    expect(await vm.retrySideAi(failedId)).toBe(false);
    expect(vm.sideAiThreads['q:101']).toHaveLength(2);

    vm.offline = false;
    mockApi.hasAccessCode.mockReturnValue(false);
    mockApi.fetchAccessInfo.mockResolvedValue({ required: true });
    mockApi.promptAccessCode.mockResolvedValue(false);
    expect(await vm.retrySideAi(failedId)).toBe(false);
    expect(vm.sideAiThreads['q:101']).toHaveLength(2);
    expect(vm.sideAiThreads['q:101'][1].error).toContain('网络错误');
  });

  it('Important #5: stopping before first token prunes empty placeholder and orphan user bubble synchronously; rapid double send deduplicates access prompt', async () => {
    mockApi.streamFollowup.mockImplementationOnce(
      ({ signal }) =>
        new Promise((_resolve, reject) => {
          signal.addEventListener('abort', () => {
            const err = new Error('Aborted');
            err.name = 'AbortError';
            reject(err);
          });
        })
    );
    const vm = reactive(makeVm());
    const p1 = vm.sendSideAi('第一问');
    expect(vm.sideAiThreads['q:101']).toHaveLength(2);
    // Stop before any token arrives and immediately send a second prompt
    vm.stopSideAi();
    expect(vm.sideAiThreads['q:101']).toHaveLength(0);

    mockApi.streamFollowup.mockImplementationOnce(async ({ onDelta }) => {
      onDelta('第二问的回答');
      return { answer: '第二问的回答' };
    });
    await vm.sendSideAi('第二问');
    await p1;
    expect(vm.sideAiThreads['q:101']).toHaveLength(2);
    expect(vm.sideAiThreads['q:101'][0].content).toBe('第二问');
    expect(vm.sideAiThreads['q:101'][1].content).toBe('第二问的回答');

    // Concurrent access-code prompt guard on rapid double-click
    const vm2 = reactive(makeVm());
    mockApi.hasAccessCode.mockReturnValue(false);
    mockApi.fetchAccessInfo.mockResolvedValue({ required: true });
    let resolvePrompt;
    mockApi.promptAccessCode.mockImplementationOnce(
      () => new Promise((r) => { resolvePrompt = r; })
    );
    const d1 = vm2.sendSideAi('快速连点');
    const d2 = vm2.sendSideAi('快速连点');
    await Promise.resolve();
    await Promise.resolve();
    expect(mockApi.promptAccessCode).toHaveBeenCalledTimes(1);
    resolvePrompt(false);
    expect(await d1).toBe(false);
    expect(await d2).toBe(false);
  });
});
