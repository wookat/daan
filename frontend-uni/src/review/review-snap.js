// 复习会话本机快照（fail-closed 纯函数）：中断/刷新后可恢复本轮复习

const TTL_S = 2 * 3600;
const MAX_BYTES = 200 * 1024;
const MAX_ITEMS = 80;

function validItems(items) {
  return (
    Array.isArray(items) &&
    items.length > 0 &&
    items.length <= MAX_ITEMS &&
    items.every((x) => x && typeof x === 'object' && typeof x.question_text === 'string' && x.question_text)
  );
}

/** 仅保留跨设备恢复所需的紧凑元数据（去重除错题大段文本与解析），大幅降低 POST /api/review/cur 体积与写锁时长。 */
export function buildCompactRemoteSnap(snap) {
  if (!snap || typeof snap !== 'object' || !Array.isArray(snap.items) || !snap.items.length) return null;
  const compactItems = snap.items.map((x) => {
    if (!x || typeof x !== 'object') return x;
    if (x.id && !x._extra) {
      const lite = { id: x.id, _ref: 1 };
      if (x.question_id) lite.question_id = x.question_id;
      if (x.error_reason) lite.error_reason = x.error_reason;
      if (x._streak != null) lite._streak = x._streak;
      if (x._appended) lite._appended = x._appended;
      if (x._picked) lite._picked = x._picked;
      return lite;
    }
    const { html, open, ...rest } = x;
    void html;
    void open;
    return rest;
  });
  return { ...snap, items: compactItems };
}

/** 复习内存态 → 可持久化快照；无有效条目/超大返回 null。 */
export function buildReviewSnap(state, uid, now) {
  if (!state || typeof state !== 'object' || !uid) return null;
  const items = (state.rItems || []).map((x) => {
    const { open, html, ...rest } = x || {};
    void open;
    void html;
    return rest;
  });
  if (!validItems(items)) return null;
  const rIdx = Number(state.rIdx);
  if (!Number.isInteger(rIdx) || rIdx < 0 || rIdx >= items.length) return null;
  const snap = {
    v: 1,
    uid: String(uid),
    ts: Math.floor(Number(now) || 0),
    rIdx,
    items,
    picked: typeof state.picked === 'string' ? state.picked : null,
    answered: state.answered === true,
    wasCorrect: state.wasCorrect === true,
    nextDays: Number(state.nextDays) || 0,
  };
  try {
    if (JSON.stringify(snap).length > MAX_BYTES) return null;
  } catch (e) {
    return null;
  }
  return snap;
}

/** storage 原始值 → 恢复态；uid 不符/过期/形状非法一律 null。 */
export function parseReviewSnap(raw, uid, now) {
  let s = raw;
  if (typeof s === 'string') {
    try {
      s = JSON.parse(s);
    } catch (e) {
      return null;
    }
  }
  if (!s || typeof s !== 'object' || s.v !== 1 || !uid || s.uid !== String(uid)) return null;
  const ts = Number(s.ts);
  const t = Math.floor(Number(now) || 0);
  if (!Number.isInteger(ts) || ts <= 0 || t - ts > TTL_S || ts > t + 60) return null;
  if (!validItems(s.items)) return null;
  const rIdx = Number(s.rIdx);
  if (!Number.isInteger(rIdx) || rIdx < 0 || rIdx >= s.items.length) return null;
  return {
    rIdx,
    items: s.items,
    picked: typeof s.picked === 'string' ? s.picked : null,
    answered: s.answered === true,
    wasCorrect: s.wasCorrect === true,
    nextDays: Number(s.nextDays) || 0,
  };
}

// 单题作答用时（秒）：从题目展示到判定；无起点/异常时钟回 undefined（不上送），上限 1h 防挂机
export const REVIEW_SECS_MAX = 3600;
export function reviewElapsedSecs(startMs, nowMs) {
  if (!(startMs > 0) || !(nowMs >= startMs)) return undefined;
  return Math.min(REVIEW_SECS_MAX, Math.max(1, Math.round((nowMs - startMs) / 1000)));
}
