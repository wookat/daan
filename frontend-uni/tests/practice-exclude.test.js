// Task 5 前端回归测试：答题时「已会 / 排除此题」移出题组、撤销恢复与管理入口源锁
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { removeSessionItem, restoreSessionItem } from '../src/practice/exclude-item.js';

const read = (rel) => readFileSync(new URL(rel, import.meta.url), 'utf8');

describe('Task 5.1: exclude-item.js 会话移出与撤销恢复纯逻辑', () => {
  it('移出中间题时保持 idx 指向下一题，移出末题时自动前移或进入结算态', () => {
    const items = [{ id: 10 }, { id: 20 }, { id: 30 }];

    const r1 = removeSessionItem(items, 1);
    expect(r1.removed).toEqual({ id: 20 });
    expect(r1.items.map((x) => x.id)).toEqual([10, 30]);
    expect(r1.nextIdx).toBe(1);
    expect(r1.finished).toBe(false);

    // 移出末题（还有前面未完的题 → 前移到最后一个下标，或当仅剩 1 题移出后 finished=true）
    const rLast = removeSessionItem([{ id: 10 }, { id: 20 }], 1);
    expect(rLast.items.map((x) => x.id)).toEqual([10]);
    expect(rLast.nextIdx).toBe(0);
    expect(rLast.finished).toBe(false);

    const rEmpty = removeSessionItem([{ id: 10 }], 0);
    expect(rEmpty.items).toEqual([]);
    expect(rEmpty.nextIdx).toBe(0);
    expect(rEmpty.finished).toBe(true);
  });

  it('restoreSessionItem 原位插回题目并回到该题下标', () => {
    const r = restoreSessionItem([{ id: 10 }, { id: 30 }], 1, { id: 20 });
    expect(r.items.map((x) => x.id)).toEqual([10, 20, 30]);
    expect(r.idx).toBe(1);
  });
});

describe('Task 5.2: practice.vue 与 profile.vue 接入已会排除、撤销条与恢复管理', () => {
  it('practice.vue 有已会排除按钮、快捷键触发与 kg-undo-bar 撤销', () => {
    const prac = read('../src/pages/practice/practice.vue');
    expect(prac).toContain('excludeCurrentQuestion');
    expect(prac).toContain('removeSessionItem');
    expect(prac).toContain('showUndoToast');
    expect(prac).toContain('<kg-undo-bar');
    expect(prac).toContain("act === 'exclude'");
  });

  it('profile.vue 提供已排除题目查看与恢复入口', () => {
    const prof = read('../src/pages/profile/profile.vue');
    expect(prof).toContain('fetchExcludedQuestions');
    expect(prof).toContain('unexcludeQuestion');
    expect(prof).toContain('已排除');
  });
});
