// 刷题会话「已会 / 排除此题」移出与撤销恢复纯逻辑

/** 从当前题组移出下标 idx 的题目，返回新数组、下一个焦点下标及是否已清空。 */
export function removeSessionItem(items, idx) {
  const list = Array.isArray(items) ? items : [];
  const i = Number(idx);
  if (!list.length || !Number.isInteger(i) || i < 0 || i >= list.length) {
    return { items: [...list], removed: null, nextIdx: Math.max(0, Math.min(i || 0, Math.max(0, list.length - 1))), finished: list.length === 0 };
  }
  const next = list.slice();
  const [removed] = next.splice(i, 1);
  if (!next.length) {
    return { items: [], removed, nextIdx: 0, finished: true };
  }
  const nextIdx = i < next.length ? i : next.length - 1;
  return { items: next, removed, nextIdx, finished: false };
}

/** 撤销排除：把原题插回原下标并定位回该题。 */
export function restoreSessionItem(items, origIdx, item) {
  const list = Array.isArray(items) ? items.slice() : [];
  if (!item) return { items: list, idx: Math.max(0, Math.min(origIdx || 0, Math.max(0, list.length - 1))) };
  const pos = Math.max(0, Math.min(Number(origIdx) || 0, list.length));
  list.splice(pos, 0, item);
  return { items: list, idx: pos };
}
