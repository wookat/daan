// 用户反馈修复（Task 1）：
// 1) 错题本复习模式渲染题干图 cur.image 与选项图 option_imgs，支持点击放大预览；
// 2) 错题列表/复习图片不裁切（kg-fit-img 保持宽高比 + kg-collapse 展开解除 layout containment）；
// 3) 错题复习支持上一题/下一题切换（保留已作答题状态、末题未答不误交卷）；
// 4) 言语逻辑填空单空格缺横线兜底（kg-question-card）。
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { reviewOptions, reviewOptionsFull } from '../src/review/review-opts.js';
import { restoreReviewState, resolveReviewStep } from '../src/review/review-nav.js';

const read = (rel) => readFileSync(new URL(rel, import.meta.url), 'utf8');
const BOOK = read('../src/pages/book/book.vue');
const OPS = read('../src/pages/book/review-ops.js');
const FIT_IMG = read('../src/components/kg-fit-img/kg-fit-img.vue');
const COLLAPSE = read('../src/components/kg-collapse/kg-collapse.vue');
const QCARD = read('../src/components/kg-question-card/kg-question-card.vue');

describe('Task 1.1: reviewOptions 支持选项图 option_imgs 且兼容旧纯文本契约', () => {
  it('纯图片选项（options 文本为空但 option_imgs 有图）返回带 imgs 的完整选项', () => {
    const opts = reviewOptions({
      options: { A: '', B: '', C: '', D: '' },
      option_imgs: {
        A: ['/qimg/opt_a.png'],
        B: ['/qimg/opt_b.png'],
        C: ['/qimg/opt_c.png'],
        D: ['/qimg/opt_d.png'],
      },
    });
    expect(opts).toEqual([
      { k: 'A', t: '', imgs: ['/qimg/opt_a.png'] },
      { k: 'B', t: '', imgs: ['/qimg/opt_b.png'] },
      { k: 'C', t: '', imgs: ['/qimg/opt_c.png'] },
      { k: 'D', t: '', imgs: ['/qimg/opt_d.png'] },
    ]);
    expect(reviewOptionsFull(opts)).toBe(true);
  });

  it('图文混排选项同时保留 t 与 imgs', () => {
    const opts = reviewOptions({
      options: { A: '图1', B: '图2' },
      option_imgs: { A: ['/qimg/a.png'] },
    });
    expect(opts).toEqual([
      { k: 'A', t: '图1', imgs: ['/qimg/a.png'] },
      { k: 'B', t: '图2' },
    ]);
    expect(reviewOptionsFull(opts)).toBe(true);
  });
});

describe('Task 1.2: 错题复习模式图片渲染 & 列表防裁切/放大预览', () => {
  it('book.vue 复习区渲染 cur.image 与选项图 o.imgs 并绑定预览点击', () => {
    const revBlock = BOOK.slice(BOOK.indexOf('<!-- 复习模式 -->'), BOOK.indexOf('<!-- 复习清零庆祝态 -->'));
    expect(revBlock).toContain('cur.image');
    expect(revBlock).toContain('kg-fit-img');
    expect(revBlock).toContain('o.imgs');
    expect(revBlock).toContain('previewImg');
  });

  it('book.vue 错题列表图片支持点击放大预览', () => {
    const listBlock = BOOK.slice(BOOK.indexOf('<!-- 列表模式 -->'));
    expect(listBlock).toMatch(/<kg-fit-img[^>]*m\.image[^>]*@click\.stop="previewImg\(m\.image\)"/);
  });

  it('kg-fit-img 按原始宽高比自适应防裁切，kg-collapse 展开态解除 layout containment', () => {
    expect(FIT_IMG).toContain('aspectRatio');
    expect(FIT_IMG).toContain('e.detail.height');
    expect(COLLAPSE).toMatch(/\.kg-col\.is-open\s*>\s*\.kg-col__in[\s\S]*contain:\s*none/);
  });
});

describe('Task 1.3: 错题复习上一题 / 下一题纯逻辑与页面接入', () => {
  it('restoreReviewState 还原已作答题与未作答题状态', () => {
    const answered = restoreReviewState({
      id: 1,
      _answered: true,
      _picked: 'C',
      _res: true,
      _nextDays: 3,
      _streak: 2,
    });
    expect(answered).toEqual({
      picked: 'C',
      answered: true,
      wasCorrect: true,
      nextDays: 3,
      streak: 2,
    });

    const fresh = restoreReviewState({ id: 2 });
    expect(fresh).toEqual({
      picked: null,
      answered: false,
      wasCorrect: false,
      nextDays: 0,
      streak: 0,
    });
  });

  it('resolveReviewStep 支持前后翻题且末题未答不误结束复习', () => {
    expect(resolveReviewStep(0, 3, -1, false)).toEqual({ action: 'noop', idx: 0 });
    expect(resolveReviewStep(1, 3, -1, false)).toEqual({ action: 'goto', idx: 0, dir: 'prev' });
    expect(resolveReviewStep(0, 3, 1, false)).toEqual({ action: 'goto', idx: 1, dir: 'next' });
    expect(resolveReviewStep(2, 3, 1, false)).toEqual({ action: 'noop', idx: 2 });
    expect(resolveReviewStep(2, 3, 1, true)).toEqual({ action: 'finish', idx: 2 });
  });

  it('review-ops.js 记录 _answered/_picked 并接入 prevReview/gotoReview/stepNextReview', () => {
    expect(OPS).toContain('prevReview()');
    expect(OPS).toContain('gotoReview(');
    expect(OPS).toContain('stepNextReview(');
    expect(OPS).toContain('this.cur._answered = true');
    expect(OPS).toContain('this.cur._picked = this.picked');
  });
});

describe('Task 1.4: kg-question-card 逻辑填空单空格缺横线兜底', () => {
  it('言语逻辑填空题干中中文间单空格补齐为可见横线且保留普通英文/数字空格', () => {
    const fnMatch = QCARD.match(/displayStem\(\)\s*\{([\s\S]*?)\n\s{4}\},/);
    expect(fnMatch).toBeTruthy();
    const run = new Function('q', fnMatch[1].replace(/this\.q/g, 'q'));
    const filled = run({
      module: 'yanyu',
      stem: '他用自己的性情和心智， 先贤的思想，不仅 出文化的基本框架，还 了文化的核心问题。依次填入画横线部分最恰当的一项是：',
    });
    expect(filled).toContain('， ____ 先贤的思想');
    expect(filled).toContain('不仅 ____ 出文化的基本框架');
    expect(filled).toContain('还 ____ 了文化的核心问题');

    // 非填空普通题不误把日期/英文单词间空格变横线
    const normal = run({
      module: 'changshi',
      stem: '2025 年 GDP 同比提升，AI 技术高速发展。',
    });
    expect(normal).not.toContain('____');
  });
});
