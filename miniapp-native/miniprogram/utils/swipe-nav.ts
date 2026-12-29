// 小程序左右滑动翻题手势追踪器（防竖滑误触、多指缩放与草稿本冲突，对齐 H5 swipe-nav.js）

export type SwipeDirection = 'next' | 'prev' | null;

export interface TouchLike {
  clientX?: number;
  clientY?: number;
  pageX?: number;
  pageY?: number;
}

export interface SwipeEventLike {
  touches?: ReadonlyArray<TouchLike>;
  changedTouches?: ReadonlyArray<TouchLike>;
}

export interface SwipeTrackerOptions {
  minDx?: number;
  maxSlope?: number;
  maxMs?: number;
}

export interface SwipeTracker {
  start(e: SwipeEventLike | null | undefined, disabled?: boolean): void;
  end(e: SwipeEventLike | null | undefined, disabled?: boolean): SwipeDirection;
}

function pointOf(t: TouchLike | undefined): { x: number; y: number } | null {
  if (!t) return null;
  const x = t.clientX != null ? Number(t.clientX) : Number(t.pageX);
  const y = t.clientY != null ? Number(t.clientY) : Number(t.pageY);
  if (!Number.isFinite(x) || !Number.isFinite(y)) return null;
  return { x, y };
}

export function createSwipeTracker(opts: SwipeTrackerOptions = {}): SwipeTracker {
  const minDx = opts.minDx ?? 56;
  const maxSlope = opts.maxSlope ?? 0.72;
  const maxMs = opts.maxMs ?? 900;
  let active = false;
  let sx = 0;
  let sy = 0;
  let st = 0;

  return {
    start(e, disabled = false) {
      active = false;
      if (disabled || !e) return;
      if (e.touches && e.touches.length > 1) return;
      const p = pointOf((e.touches && e.touches[0]) || (e.changedTouches && e.changedTouches[0]));
      if (!p) return;
      sx = p.x;
      sy = p.y;
      st = Date.now();
      active = true;
    },
    end(e, disabled = false) {
      const wasActive = active;
      active = false;
      if (!wasActive || disabled || !e) return null;
      const p = pointOf(e.changedTouches && e.changedTouches[0]);
      if (!p) return null;
      if (maxMs > 0 && Date.now() - st > maxMs) return null;
      const dx = p.x - sx;
      const dy = p.y - sy;
      if (Math.abs(dx) < minDx) return null;
      if (Math.abs(dy) > Math.abs(dx) * maxSlope) return null;
      return dx < 0 ? 'next' : 'prev';
    },
  };
}
