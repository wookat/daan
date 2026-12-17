// 错题复习模式前后切题与状态还原（纯函数，供 review-ops.js 与单测共用）

/** 根据当前题目对象还原复习卡片交互态（已答回看 vs 未答重置）。 */
export function restoreReviewState(item) {
  const answered = Boolean(item && (item._answered === true || typeof item._res === 'boolean'));
  if (!answered) {
    return {
      picked: null,
      answered: false,
      wasCorrect: false,
      nextDays: 0,
      streak: 0,
    };
  }
  return {
    picked: typeof item._picked === 'string' ? item._picked : null,
    answered: true,
    wasCorrect: item._res === true,
    nextDays: Number(item._nextDays) || 0,
    streak: Number(item._streak) || 0,
  };
}

/**
 * 解析复习模式翻题动作：
 * - dir < 0（上一题）：rIdx > 0 则退到 rIdx - 1，否则 noop；
 * - dir > 0（下一题）：非末题则进到 rIdx + 1；末题仅在 allowFinish 为 true（已答完主动结束）时返回 finish。
 */
export function resolveReviewStep(rIdx, total, dir, allowFinish = false) {
  const n = Number(total) || 0;
  const i = Number(rIdx) || 0;
  if (n <= 0) return { action: 'noop', idx: 0 };
  if (dir < 0) {
    if (i > 0) return { action: 'goto', idx: i - 1, dir: 'prev' };
    return { action: 'noop', idx: i };
  }
  if (dir > 0) {
    if (i + 1 < n) return { action: 'goto', idx: i + 1, dir: 'next' };
    if (allowFinish) return { action: 'finish', idx: i };
    return { action: 'noop', idx: i };
  }
  return { action: 'noop', idx: i };
}
