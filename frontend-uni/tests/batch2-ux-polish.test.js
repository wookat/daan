import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { isNudgeCoolingDown, NUDGE_COOLDOWN_MS } from '../src/practice/nudge-policy.js';

const read = (p) => readFileSync(new URL(p, import.meta.url), 'utf8');

describe('Batch 2 UX: 多选题醒目标签 + 完成页引导 7 天冷却频控', () => {
  it('isNudgeCoolingDown：未曝光 / 已过 7 天 / 异常值返回 false，7 天内返回 true', () => {
    const now = 1_766_800_000_000;
    expect(isNudgeCoolingDown(0, now)).toBe(false);
    expect(isNudgeCoolingDown('', now)).toBe(false);
    expect(isNudgeCoolingDown(null, now)).toBe(false);
    expect(isNudgeCoolingDown('bad', now)).toBe(false);
    expect(isNudgeCoolingDown(now - 1000, now)).toBe(true);
    expect(isNudgeCoolingDown(now - NUDGE_COOLDOWN_MS + 1000, now)).toBe(true);
    expect(isNudgeCoolingDown(now - NUDGE_COOLDOWN_MS, now)).toBe(false);
    expect(isNudgeCoolingDown(now - NUDGE_COOLDOWN_MS - 1000, now)).toBe(false);
    // 时钟回拨不永久锁死
    expect(isNudgeCoolingDown(now + 10000, now)).toBe(false);
  });

  it('practice.vue 登录与推送引导均接入 7 天冷却并记录曝光时间戳', () => {
    const src = read('../src/pages/practice/practice.vue');
    expect(src).toContain("import { isNudgeCoolingDown } from '../../practice/nudge-policy.js';");
    expect(src).toContain("isNudgeCoolingDown(uni.getStorageSync('loginNudgeShownAt'))");
    expect(src).toContain("uni.setStorageSync('loginNudgeShownAt', Date.now())");
    expect(src).toContain("isNudgeCoolingDown(uni.getStorageSync('pushNudgeShownAt'))");
    expect(src).toContain("uni.setStorageSync('pushNudgeShownAt', Date.now())");
  });

  it('kg-question-card / practice / exam / book 均在多选题上渲染醒目「多选题」标签', () => {
    const card = read('../src/components/kg-question-card/kg-question-card.vue');
    const practice = read('../src/pages/practice/practice.vue');
    const exam = read('../src/pkgA/exam/exam.vue');
    const book = read('../src/pages/book/book.vue');

    expect(card).toContain('<kg-tag v-if="q.multiple" tone="brand">多选题</kg-tag>');
    expect(card).toContain('<view v-else-if="q.multiple" class="kg-q__meta">');
    expect(practice).toContain('multiple: this.isMulti');
    expect(exam).toContain('multiple: !!q.multi');
    expect(book).toContain('<kg-tag v-if="curMulti" tone="brand">多选题</kg-tag>');
  });
});
