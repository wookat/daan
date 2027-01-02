import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import {
  isPracticeAiRevealed,
  practiceAiQuestionKey,
  hasQuestionVisuals,
  buildSideAiContext,
  sideAiQuickPrompts,
  sideAiPlaceholder,
  extractSelectionTerm,
  buildFollowupHistory,
} from '../src/practice/side-ai.js';
import { buildFollowupBody } from '../src/api/api-policy.js';

const AI_API_SRC = readFileSync(new URL('../src/api/ai.js', import.meta.url), 'utf8');

describe('practice/side-ai pure logic', () => {
  it('isPracticeAiRevealed handles normal, beiMode, deferMode, and examMode', () => {
    expect(isPracticeAiRevealed({ examMode: true, picked: 'A', beiMode: true })).toBe(false);
    expect(isPracticeAiRevealed({ examMode: false, beiMode: true, picked: '' })).toBe(true);
    expect(isPracticeAiRevealed({ examMode: false, deferMode: false, picked: '' })).toBe(false);
    expect(isPracticeAiRevealed({ examMode: false, deferMode: false, picked: 'A' })).toBe(true);
    expect(isPracticeAiRevealed({ examMode: false, deferMode: true, resultSent: false, picked: 'A' })).toBe(false);
    expect(isPracticeAiRevealed({ examMode: false, deferMode: true, resultSent: true, picked: 'A' })).toBe(true);
  });

  it('practiceAiQuestionKey prefers positive id and falls back to idx', () => {
    expect(practiceAiQuestionKey({ id: 42 }, 3)).toBe('q:42');
    expect(practiceAiQuestionKey({ id: 'sz-2027-01' }, 2)).toBe('q:sz-2027-01');
    expect(practiceAiQuestionKey({ question: 'no id' }, 3)).toBe('idx:3');
    expect(practiceAiQuestionKey(null, 0)).toBe('idx:0');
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
    expect(hidden.questionText).toContain('A.自始无效');
    expect(hidden.explanation).toBe('');
    expect(hidden.correctAnswer).toBe('');
    expect(hidden.userAnswer).toBe('');
    expect(hidden.moduleName).toBe('常识判断');
    expect(hidden.hasImages).toBe(false);

    const shown = buildSideAiContext(q, { reveal: true, picked: 'A', beiMode: false, moduleName: '常识判断' });
    expect(shown.correctAnswer).toBe('B');
    expect(shown.userAnswer).toBe('A');
    expect(shown.explanation).toContain('善意取得制度');
    expect(shown.explanation).toContain('注意登记要件');

    const bei = buildSideAiContext(q, { reveal: true, picked: 'A', beiMode: true, moduleName: '常识判断' });
    expect(bei.userAnswer).toBe('');
    expect(bei.correctAnswer).toBe('B');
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
    const pBei = sideAiQuickPrompts({ reveal: true, picked: '', answer: 'B', beiMode: true });
    expect(pUnrev.some((s) => s.includes('专业名词'))).toBe(true);
    expect(pImg.some((s) => s.includes('图形/图表'))).toBe(true);
    expect(pWrong.some((s) => s.includes('为什么我选的项不对'))).toBe(true);
    expect(pRight.some((s) => s.includes('秒杀'))).toBe(true);
    expect(pBei.some((s) => s.includes('秒杀'))).toBe(true);
  });

  it('sideAiPlaceholder adapts to module instead of hardcoding legal term across all modules', () => {
    expect(sideAiPlaceholder({ offline: true })).toBe('离线模式暂不可用');
    expect(sideAiPlaceholder({ revealed: true })).toBe('追问本题解析、易混点…');
    expect(sideAiPlaceholder({ revealed: false, module: 'ziliao' })).toContain('基期');
    expect(sideAiPlaceholder({ revealed: false, module: 'yanyu' })).toContain('成语');
    expect(sideAiPlaceholder({ revealed: false, module: 'changshi' })).not.toContain('善意');
  });

  it('extractSelectionTerm filters noise and formats valid terms', () => {
    expect(extractSelectionTerm('  “善意”  ')).toEqual({
      term: '善意',
      query: '这道题里的「善意」是什么意思？',
    });
    expect(extractSelectionTerm('善意取得制度。')).toEqual({
      term: '善意取得制度',
      query: '这道题里的「善意取得制度」是什么意思？',
    });
    expect(extractSelectionTerm('')).toBeNull();
    expect(extractSelectionTerm('A.')).toBeNull();
    expect(extractSelectionTerm('6')).toBeNull();
    expect(extractSelectionTerm('12')).toBeNull();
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

describe('api/ai.js streamFollowup payload options', () => {
  it('buildFollowupBody serializes reveal=false, user_answer, correct_answer, module_name and omits them for legacy callers', () => {
    const b0 = buildFollowupBody({
      uid: 'u_test_1',
      questionText: '题干',
      explanation: '',
      history: [],
      query: '善意是什么',
      reveal: false,
      moduleName: '常识判断',
    });
    const b1 = buildFollowupBody({
      uid: 'u_test_1',
      questionText: '题干',
      explanation: '解析',
      history: [],
      query: '为什么选B',
      reveal: true,
      userAnswer: 'A',
      correctAnswer: 'B',
      moduleName: '常识判断',
    });
    const b2 = buildFollowupBody({
      uid: 'u_test_1',
      questionText: '旧调用',
      explanation: '旧解析',
      history: [],
      query: '追问',
    });

    expect(b0).toMatchObject({ uid: 'u_test_1', reveal: false, module_name: '常识判断' });
    expect(b0.user_answer).toBeUndefined();
    expect(b0.correct_answer).toBeUndefined();
    expect(b1).toMatchObject({ reveal: true, user_answer: 'A', correct_answer: 'B', module_name: '常识判断' });
    expect(b2.reveal).toBeUndefined();
    expect(b2.user_answer).toBeUndefined();
    expect(b2.correct_answer).toBeUndefined();
    expect(b2.module_name).toBeUndefined();
  });

  it('both H5 and non-H5 streamFollowup branches in api/ai.js delegate to buildFollowupBody', () => {
    expect((AI_API_SRC.match(/buildFollowupBody\(\{/g) || []).length).toBe(2);
    expect(AI_API_SRC).toMatch(/export async function streamFollowup\(\{[\s\S]*?reveal,[\s\S]*?userAnswer,[\s\S]*?correctAnswer,[\s\S]*?moduleName,/);
  });
});
