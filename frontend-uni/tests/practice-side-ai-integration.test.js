import { describe, it, expect, vi, afterEach } from 'vitest';
import { readFileSync } from 'node:fs';

const OPT_SRC = readFileSync(new URL('../src/components/kg-option-group/kg-option-group.vue', import.meta.url), 'utf8');
const PRACTICE_SRC = readFileSync(new URL('../src/pages/practice/practice.vue', import.meta.url), 'utf8');
const SIDE_AI_COMP_SRC = readFileSync(
  new URL('../src/components/practice-side-ai/practice-side-ai.vue', import.meta.url),
  'utf8'
);

function extractMethodBody(src, sigRegex) {
  const m = sigRegex.exec(src);
  if (!m) throw new Error('Method not found: ' + sigRegex);
  let i = m.index + m[0].length - 1;
  let depth = 0;
  for (; i < src.length; i++) {
    if (src[i] === '{') depth++;
    else if (src[i] === '}') {
      depth--;
      if (depth === 0) return src.slice(m.index + m[0].length, i);
    }
  }
  throw new Error('Unbalanced braces for ' + sigRegex);
}

describe('kg-option-group desktop mouse-drag selection guard', () => {
  const origWindow = globalThis.window;

  afterEach(() => {
    globalThis.window = origWindow;
  });

  it('pick(k) skips option selection when H5 window.getSelection() has non-empty text', () => {
    const body = extractMethodBody(OPT_SRC, /pick\(k\)\s*\{/);
    expect(body).toContain('getSelection');
    const fn = new Function('nextPicked', 'k', body);
    const emitted = [];
    const ctx = {
      ctx: () => ({}),
      $emit: (ev, val) => emitted.push([ev, val]),
    };

    globalThis.window = { getSelection: () => ({ toString: () => '善意' }) };
    fn.call(ctx, () => 'A', 'A');
    expect(emitted).toEqual([]);

    globalThis.window = { getSelection: () => ({ toString: () => '   ' }) };
    fn.call(ctx, () => 'A', 'A');
    expect(emitted).toEqual([
      ['update:modelValue', 'A'],
      ['select', 'A'],
    ]);
  });
});

describe('practice-side-ai.vue Enter & IME composition guard', () => {
  it('onKeydown ignores IME isComposing, keyCode 229, and Shift+Enter, and submits plain Enter', () => {
    const body = extractMethodBody(SIDE_AI_COMP_SRC, /onKeydown\(e\)\s*\{/);
    const fn = new Function('e', body);
    const submitInput = vi.fn();
    const vm = { submitInput };

    const eComp = { key: 'Enter', isComposing: true, preventDefault: vi.fn() };
    fn.call(vm, eComp);
    expect(submitInput).not.toHaveBeenCalled();

    const e229 = { key: 'Enter', keyCode: 229, preventDefault: vi.fn() };
    fn.call(vm, e229);
    expect(submitInput).not.toHaveBeenCalled();

    const eShift = { key: 'Enter', shiftKey: true, preventDefault: vi.fn() };
    fn.call(vm, eShift);
    expect(submitInput).not.toHaveBeenCalled();

    const ePlain = { key: 'Enter', isComposing: false, shiftKey: false, preventDefault: vi.fn() };
    fn.call(vm, ePlain);
    expect(ePlain.preventDefault).toHaveBeenCalledTimes(1);
    expect(submitInput).toHaveBeenCalledTimes(1);
  });
});

describe('practice.vue Side AI integration contracts', () => {
  it('mounts desktop sidebar card gated by !examMode and collapses shortcuts by default while keeping 自定义', () => {
    const aside = PRACTICE_SRC.slice(PRACTICE_SRC.indexOf('<template #aside>'), PRACTICE_SRC.indexOf('</template>\n      <!-- #endif -->'));
    expect(aside).toMatch(/<kg-card v-if="!examMode" class="side-card side-ai-card">[\s\S]*?<practice-side-ai[\s\S]*?variant="card"/);
    expect(aside).toContain('kbdExpanded');
    expect(aside).toContain('@click="kbdOpen = true">自定义');
    expect(PRACTICE_SRC).toMatch(/kbdExpanded:\s*!!uni\.getStorageSync\('practiceKbdOpen'\)/);
  });

  it('mounts mobile toolbar AI trigger and kg-sheet drawer sharing practice-side-ai component', () => {
    expect(PRACTICE_SRC).toMatch(/class="kg-tool kg-tool--m qsp-trig"[\s\S]*?aria-label="AI 助教"/);
    expect(PRACTICE_SRC).toMatch(/<kg-sheet v-model="sideAiOpen" title="AI 助教">[\s\S]*?<practice-side-ai[\s\S]*?variant="sheet"/);
  });

  it('guards keyboard shortcuts, swipe nav, and native back button when sideAiOpen is true', () => {
    const kbdBody = extractMethodBody(PRACTICE_SRC, /onPKeydown\(e\)\s*\{/);
    expect(kbdBody).toContain('this.sideAiOpen');
    const swipeStart = extractMethodBody(PRACTICE_SRC, /onSwipeStart\(e\)\s*\{/);
    const swipeEnd = extractMethodBody(PRACTICE_SRC, /onSwipeEnd\(e\)\s*\{/);
    expect(swipeStart).toContain('this.sideAiOpen');
    expect(swipeEnd).toContain('this.sideAiOpen');
    expect(PRACTICE_SRC).toMatch(/if \(this\.sideAiOpen\) \{ this\.sideAiOpen = false; return true; \}/);
  });

  it('enables text selection strictly inside desktop fine-pointer media query and renders selection ask pill', () => {
    const style = PRACTICE_SRC.slice(PRACTICE_SRC.indexOf('<style'));
    const fineBlockIdx = style.indexOf('@media (hover: hover) and (pointer: fine)');
    const userSelectIdx = style.indexOf('user-select: text');
    expect(fineBlockIdx).toBeGreaterThan(-1);
    expect(userSelectIdx).toBeGreaterThan(fineBlockIdx);
    expect(PRACTICE_SRC).toContain('sideAiSelPill');
    expect(PRACTICE_SRC).toContain("trackEvent('practice_ai_select'");
    expect(PRACTICE_SRC).toContain("trackEvent('practice_ai_open'");
  });

  it('preserves threads on settlement (!cur) and exclude/undo, and resets on new session / leave / onUnload', () => {
    const curWatch = extractMethodBody(PRACTICE_SRC, /cur:\s*\{\s*handler\(v\)\s*\{/);
    expect(curWatch).toContain('this.abortAllSideAiStreams()');
    expect(curWatch).not.toContain('this.resetSideAi()');

    const exclBody = extractMethodBody(PRACTICE_SRC, /excludeCurrentQuestion\(\)\s*\{/);
    expect((exclBody.match(/this\._keepSideAiOnce\s*=\s*true/g) || []).length).toBeGreaterThanOrEqual(2);

    const leaveBody = extractMethodBody(PRACTICE_SRC, /leave\(keep\)\s*\{/);
    expect(leaveBody).toContain('this.resetSideAi()');

    const unloadBody = extractMethodBody(PRACTICE_SRC, /onUnload\(\)\s*\{/);
    expect(unloadBody).toContain('this.resetSideAi()');
  });
});
