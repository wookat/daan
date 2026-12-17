// 移动端/平板左右滑翻题手势追踪器（纯工具：防竖滑误触、多指缩放、草稿本、横向滚动表格与文本选中）

export function isInHorizontalScroller(target) {
  let el = target;
  for (let hop = 0; el && hop < 6; hop++) {
    const sw = Number(el.scrollWidth) || 0;
    const cw = Number(el.clientWidth) || 0;
    if (sw > cw + 4) {
      let ox = (el.style && el.style.overflowX) || '';
      if (!ox && typeof window !== 'undefined' && typeof window.getComputedStyle === 'function') {
        try {
          ox = window.getComputedStyle(el).overflowX || '';
        } catch (e) { /* ignore */ }
      }
      if (ox === 'auto' || ox === 'scroll') return true;
    }
    el = el.parentElement || null;
  }
  return false;
}

function hasActiveSelection() {
  if (typeof window === 'undefined' || typeof window.getSelection !== 'function') return false;
  try {
    return String(window.getSelection() || '').trim().length > 0;
  } catch (e) {
    return false;
  }
}

export function createSwipeTracker({ minDx = 60, maxSlope = 0.75, maxMs = 900 } = {}) {
  let active = false;
  let sx = 0;
  let sy = 0;
  let st = 0;

  return {
    start(e, disabled = false) {
      active = false;
      if (disabled || !e) return;
      if (e.touches && e.touches.length > 1) return;
      if (isInHorizontalScroller(e.target)) return;
      const t = (e.touches && e.touches[0]) || (e.changedTouches && e.changedTouches[0]);
      if (!t) return;
      sx = Number(t.clientX) || 0;
      sy = Number(t.clientY) || 0;
      st = Date.now();
      active = true;
    },
    end(e, disabled = false) {
      const wasActive = active;
      active = false;
      if (!wasActive || disabled || !e || hasActiveSelection()) return null;
      const t = e.changedTouches && e.changedTouches[0];
      if (!t) return null;
      if (maxMs > 0 && Date.now() - st > maxMs) return null;
      const dx = (Number(t.clientX) || 0) - sx;
      const dy = (Number(t.clientY) || 0) - sy;
      if (Math.abs(dx) < minDx) return null;
      if (Math.abs(dy) > Math.abs(dx) * maxSlope) return null;
      return dx < 0 ? 'next' : 'prev';
    },
  };
}
