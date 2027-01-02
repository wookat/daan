import { describe, it, expect, vi, afterEach } from 'vitest';
import { readFileSync } from 'node:fs';
import { FOCUS_CSS } from '../src/a11y/a11y-focus.js';

const OPT_SRC = readFileSync(new URL('../src/components/kg-option-group/kg-option-group.vue', import.meta.url), 'utf8');
const QCARD_SRC = readFileSync(new URL('../src/components/kg-question-card/kg-question-card.vue', import.meta.url), 'utf8');
const ABAR_SRC = readFileSync(new URL('../src/components/kg-action-bar/kg-action-bar.vue', import.meta.url), 'utf8');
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

  it('pick(k, e) skips selection inside clicked option but still selects when lingering selection is elsewhere', () => {
    expect(OPT_SRC).toContain('@click="pick(o.key, $event)"');
    const body = extractMethodBody(OPT_SRC, /pick\(k,\s*e\)\s*\{/);
    expect(body).toContain('getSelection');
    const fn = new Function('nextPicked', 'k', 'e', body);
    const emitted = [];
    const ctx = {
      ctx: () => ({}),
      $emit: (ev, val) => emitted.push([ev, val]),
    };

    const optNode = { id: 'opt-text' };
    const stemNode = { id: 'stem-text' };
    const optEl = { contains: (n) => n === optNode };

    // Selection inside the clicked option -> skip
    globalThis.window = {
      getSelection: () => ({ toString: () => '善意', anchorNode: optNode, focusNode: optNode }),
    };
    fn.call(ctx, () => 'A', 'A', { currentTarget: optEl });
    expect(emitted).toEqual([]);

    // Lingering selection in stem outside clicked option -> MUST NOT swallow option click
    globalThis.window = {
      getSelection: () => ({ toString: () => '善意', anchorNode: stemNode, focusNode: stemNode }),
    };
    fn.call(ctx, () => 'A', 'A', { currentTarget: optEl });
    expect(emitted).toEqual([
      ['update:modelValue', 'A'],
      ['select', 'A'],
    ]);
  });
});

describe('practice-side-ai.vue Enter, IME, throttle & retry guards', () => {
  it('onKeydown ignores IME isComposing, keyCode 229, and Shift+Enter, and submits live e.target.value on plain Enter', () => {
    const body = extractMethodBody(SIDE_AI_COMP_SRC, /onKeydown\(e\)\s*\{/);
    const fn = new Function('e', body);
    const submitInput = vi.fn();
    const vm = { submitInput };

    const eComp = { key: 'Enter', isComposing: true, preventDefault: vi.fn(), target: { value: '善意' } };
    fn.call(vm, eComp);
    expect(submitInput).not.toHaveBeenCalled();

    const e229 = { key: 'Enter', keyCode: 229, preventDefault: vi.fn(), target: { value: '善意' } };
    fn.call(vm, e229);
    expect(submitInput).not.toHaveBeenCalled();

    const eShift = { key: 'Enter', shiftKey: true, preventDefault: vi.fn(), target: { value: '善意' } };
    fn.call(vm, eShift);
    expect(submitInput).not.toHaveBeenCalled();

    const ePlain = { key: 'Enter', isComposing: false, shiftKey: false, preventDefault: vi.fn(), target: { value: '法律里的善意' } };
    fn.call(vm, ePlain);
    expect(ePlain.preventDefault).toHaveBeenCalledTimes(1);
    expect(submitInput).toHaveBeenCalledWith('法律里的善意', ePlain.target);
  });

  it('binds native H5 keydown on inner textarea in capture phase, resets textarea via taKey on submit, guards late throttled onInput, disables retry when busy/offline, and uses module-aware placeholder & calm chat typography', () => {
    expect(SIDE_AI_COMP_SRC).toContain("querySelector('textarea')");
    expect(SIDE_AI_COMP_SRC).toContain("addEventListener('keydown', this._nativeKd, true)");
    expect(SIDE_AI_COMP_SRC).toContain(':key="taKey"');
    expect(SIDE_AI_COMP_SRC).toContain('this.taKey++');
    expect(SIDE_AI_COMP_SRC).toContain('_justSubmittedAt');
    expect(SIDE_AI_COMP_SRC).toMatch(/<kg-button[^>]*:disabled="offline \|\| isStreaming"[^>]*@click="\$emit\('retry', m\.id\)"/);
    expect(SIDE_AI_COMP_SRC).toContain('sideAiPlaceholder');
    expect(SIDE_AI_COMP_SRC).not.toContain('善意');
    // Calm bold color & compact bubble typography + aligned composer
    expect(SIDE_AI_COMP_SRC).toMatch(/\.sai-md\s*:deep\(b\)/);
    expect(SIDE_AI_COMP_SRC).toMatch(/\.sai-comp\s*\{[^}]*align-items:\s*center/);
    expect(SIDE_AI_COMP_SRC).toMatch(/\.sai-chip\s*\{[^}]*box-sizing:\s*border-box/);
    expect(SIDE_AI_COMP_SRC).toMatch(/\.sai-chip\s*\{[^}]*background:\s*var\(--card\)/);
  });

  it('marks .sai-comp as .kg-input so a11y-focus moves the focus ring to the outer pill and suppresses the inner uni-textarea box', () => {
    expect(SIDE_AI_COMP_SRC).toMatch(/<view[^>]*class="sai-comp kg-input"/);
    expect(SIDE_AI_COMP_SRC).not.toMatch(/<view[^>]*class="sai-comp[^"]*"[^>]*@click/);
    expect(SIDE_AI_COMP_SRC).toMatch(/\.sai-comp:focus-within\s*\{[^}]*background:\s*var\(--card\)/);
    expect(FOCUS_CSS).toContain('.kg-input:focus-within');
    expect(FOCUS_CSS).toContain('.kg-input uni-textarea:focus-within');
  });
});

describe('practice UX polish: deduplicated module tag, banner/stem spacing, tablet bar alignment', () => {
  it('hides duplicate module tag inside kg-question-card on practice.vue (topbar already shows cur.module) while defaulting showModule=true elsewhere', () => {
    expect(QCARD_SRC).toMatch(/showModule:\s*\{\s*type:\s*Boolean,\s*default:\s*true\s*\}/);
    expect(QCARD_SRC).toContain('v-if="showModule && q.module"');
    expect(PRACTICE_SRC).toMatch(/<kg-question-card[\s\S]*?:show-module="false"/);
  });

  it('adds vertical breathing room below practice top banners (.lead-tag/.top-banner) and below .kg-q__stem before options', () => {
    expect(PRACTICE_SRC).toMatch(/\.lead-tag\s*:deep\(\.kg-banner-clip\)/);
    expect(PRACTICE_SRC).toMatch(/padding-bottom:\s*var\(--card-gap\)/);
    expect(QCARD_SRC).toMatch(/\.kg-q__stem:not\(:last-child\)\s*\{[^}]*margin-bottom:\s*var\(--sp-16\)/);
  });

  it('aligns tablet 768-899px fixed action bar with the 720px centered column and gives mobile/tablet AI button distinct styling', () => {
    expect(ABAR_SRC).toMatch(/@media\s*\(min-width:\s*768px\)\s*and\s*\(max-width:\s*899\.9px\)/);
    expect(PRACTICE_SRC).toContain('kg-tool--ai');
  });
});

describe('kg-action-bar mobile 420-540px non-wrapping contract', () => {
  it('prevents primary CTA wrap below 900px and adapts 420-560px tool layout', () => {
    expect(ABAR_SRC).toMatch(/\.kg-abar--answer\s*:deep\(\.kg-btn\)\s*\{[^}]*white-space:\s*nowrap/);
    expect(ABAR_SRC).toMatch(/@media\s*\(max-width:\s*560px\)/);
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
    expect(PRACTICE_SRC).toMatch(/class="kg-tool kg-tool--m kg-tool--ai qsp-trig"[\s\S]*?aria-label="AI 助教"/);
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

  it('enables text selection strictly inside desktop fine-pointer media query (including .side-mat-body) and dismisses pill on capture-phase scroll', () => {
    const style = PRACTICE_SRC.slice(PRACTICE_SRC.indexOf('<style'));
    const fineBlockIdx = style.indexOf('@media (hover: hover) and (pointer: fine)');
    const userSelectIdx = style.indexOf('user-select: text');
    expect(fineBlockIdx).toBeGreaterThan(-1);
    expect(userSelectIdx).toBeGreaterThan(fineBlockIdx);
    expect(style.slice(fineBlockIdx)).toContain('.side-mat-body');
    expect(PRACTICE_SRC).toContain("closest('.kg-q, .kg-ana, .xp-card, .side-mat')");
    expect(PRACTICE_SRC).toMatch(/addEventListener\('scroll',\s*this\._selDismiss,\s*\{\s*passive:\s*true,\s*capture:\s*true\s*\}\)/);
    expect(PRACTICE_SRC).toMatch(/removeEventListener\('scroll',\s*this\._selDismiss,\s*true\)/);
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
