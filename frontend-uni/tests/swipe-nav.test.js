// Task 4：移动端/平板左右滑翻题手势判定器与三页接线源锁
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { createSwipeTracker } from '../src/utils/swipe-nav.js';

const read = (rel) => readFileSync(new URL(rel, import.meta.url), 'utf8');

function touchEvt(x, y, extra = {}) {
  return {
    touches: extra.touches || [{ clientX: x, clientY: y }],
    changedTouches: [{ clientX: x, clientY: y }],
    target: extra.target || null,
  };
}

describe('Task 4.1: swipe-nav.js 手势判定器', () => {
  it('左滑 >= 60px 返回 next，右滑 >= 60px 返回 prev', () => {
    const sw = createSwipeTracker({ minDx: 60, maxSlope: 0.75 });
    sw.start(touchEvt(260, 200));
    expect(sw.end(touchEvt(180, 208))).toBe('next');

    sw.start(touchEvt(100, 200));
    expect(sw.end(touchEvt(185, 205))).toBe('prev');
  });

  it('短距离轻划、垂直滚动、多指缩放与草稿本开启态均不误触发切题', () => {
    const sw = createSwipeTracker({ minDx: 60, maxSlope: 0.75 });
    // 短距离
    sw.start(touchEvt(200, 200));
    expect(sw.end(touchEvt(160, 200))).toBeNull();

    // 垂直斜滑（dy 过大）
    sw.start(touchEvt(200, 200));
    expect(sw.end(touchEvt(120, 300))).toBeNull();

    // 多指缩放
    sw.start(touchEvt(200, 200, { touches: [{ clientX: 200, clientY: 200 }, { clientX: 250, clientY: 250 }] }));
    expect(sw.end(touchEvt(100, 200))).toBeNull();

    // disabled（草稿本开启）
    sw.start(touchEvt(260, 200), true);
    expect(sw.end(touchEvt(100, 200), false)).toBeNull();
    sw.start(touchEvt(260, 200), false);
    expect(sw.end(touchEvt(100, 200), true)).toBeNull();
  });

  it('在可横向滚动的容器（如解析宽表格）内滑动不误翻题', () => {
    const sw = createSwipeTracker();
    const scroller = {
      scrollWidth: 600,
      clientWidth: 320,
      style: { overflowX: 'auto' },
      parentElement: null,
    };
    const child = { scrollWidth: 100, clientWidth: 100, parentElement: scroller };
    sw.start(touchEvt(260, 200, { target: child }));
    expect(sw.end(touchEvt(120, 200, { target: child }))).toBeNull();
  });
});

describe('Task 4.2: practice / book / exam 三页均接入左右滑手势且受草稿本守卫', () => {
  it('practice.vue、book.vue、exam.vue 均引入 createSwipeTracker 并绑定 touchstart/touchend', () => {
    const prac = read('../src/pages/practice/practice.vue');
    const book = read('../src/pages/book/book.vue');
    const exam = read('../src/pkgA/exam/exam.vue');

    for (const [name, src] of [['practice', prac], ['book', book], ['exam', exam]]) {
      expect(src, name).toContain('createSwipeTracker');
      expect(src, name).toContain('@touchstart=');
      expect(src, name).toContain('@touchend=');
    }
    expect(prac).toContain('this.scratchOpen');
    expect(exam).toContain('if (this.scratchOpen) return;');
  });
});
