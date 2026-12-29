// 复习会话快照（对应 H5 review-snap.js，fail-closed 纯函数）：中断后可恢复本轮复习；本地 storage + /api/review/cur 双写
import type { ReviewSnap } from '../api/learn';

const TTL_S = 2 * 3600;
const MAX_BYTES = 200 * 1024;
const MAX_ITEMS = 80;

export const REVIEW_SNAP_KEY = 'reviewSnap';

export interface ReviewState {
  rItems: Array<Record<string, unknown> & { question_text: string }>;
  rIdx: number;
  picked: string;
  answered: boolean;
  wasCorrect: boolean;
  nextDays: number;
}

export interface ReviewResume {
  rIdx: number;
  items: ReviewSnap['items'];
  picked: string | null;
  answered: boolean;
  wasCorrect: boolean;
  nextDays: number;
}

function validItems(items: unknown): items is ReviewSnap['items'] {
  return (
    Array.isArray(items) &&
    items.length > 0 &&
    items.length <= MAX_ITEMS &&
    items.every(
      (x) => x && typeof x === 'object' && typeof (x as { question_text?: unknown }).question_text === 'string' && (x as { question_text: string }).question_text
    )
  );
}

/** 仅保留跨设备恢复所需的紧凑元数据（去重除错题大段文本与解析），大幅降低 POST /api/review/cur 体积与写锁时长。 */
export function buildCompactRemoteSnap(snap: ReviewSnap | null | undefined): Record<string, unknown> | null {
  if (!snap || typeof snap !== 'object' || !Array.isArray(snap.items) || !snap.items.length) return null;
  const compactItems = snap.items.map((x) => {
    if (!x || typeof x !== 'object') return x;
    if (x.id && !x._extra) {
      const lite: Record<string, unknown> = { id: x.id, _ref: 1 };
      if (x.question_id) lite.question_id = x.question_id;
      if (x.error_reason) lite.error_reason = x.error_reason;
      if (x._streak != null) lite._streak = x._streak;
      if (x._appended) lite._appended = x._appended;
      if (x._picked) lite._picked = x._picked;
      return lite;
    }
    const { html, open, ...rest } = x as Record<string, unknown> & { html?: unknown; open?: unknown };
    void html;
    void open;
    return rest;
  });
  return { ...snap, items: compactItems };
}

export function buildReviewSnap(state: ReviewState, uid: string, now: number): ReviewSnap | null {
  if (!uid) return null;
  const items = (state.rItems || []).map((x) => {
    const { open, html, ...rest } = x as Record<string, unknown> & { question_text: string; open?: unknown; html?: unknown };
    void open;
    void html;
    return rest;
  });
  if (!validItems(items)) return null;
  const rIdx = Number(state.rIdx);
  if (!Number.isInteger(rIdx) || rIdx < 0 || rIdx >= items.length) return null;
  const snap: ReviewSnap = {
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

export function parseReviewSnap(raw: unknown, uid: string, now: number): ReviewResume | null {
  let s = raw;
  if (typeof s === 'string') {
    try {
      s = JSON.parse(s);
    } catch (e) {
      return null;
    }
  }
  if (!s || typeof s !== 'object') return null;
  const o = s as Partial<ReviewSnap>;
  if (o.v !== 1 || !uid || o.uid !== String(uid)) return null;
  const ts = Number(o.ts);
  const t = Math.floor(Number(now) || 0);
  if (!Number.isInteger(ts) || ts <= 0 || t - ts > TTL_S || ts > t + 60) return null;
  if (!validItems(o.items)) return null;
  const rIdx = Number(o.rIdx);
  if (!Number.isInteger(rIdx) || rIdx < 0 || rIdx >= o.items.length) return null;
  return {
    rIdx,
    items: o.items,
    picked: typeof o.picked === 'string' ? o.picked : null,
    answered: o.answered === true,
    wasCorrect: o.wasCorrect === true,
    nextDays: Number(o.nextDays) || 0,
  };
}

// 单题作答用时（秒，与 H5 reviewElapsedSecs 同口径）：无起点/异常时钟回 undefined，上限 1h
export const REVIEW_SECS_MAX = 3600;
export function reviewElapsedSecs(startMs: number | undefined, nowMs: number): number | undefined {
  if (!startMs || !(startMs > 0) || !(nowMs >= startMs)) return undefined;
  return Math.min(REVIEW_SECS_MAX, Math.max(1, Math.round((nowMs - startMs) / 1000)));
}
