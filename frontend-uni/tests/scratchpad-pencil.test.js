import { describe, it, expect, vi } from 'vitest';
import {
  SCRATCH_PREF_KEYS,
  EXCLUDED_TARGET_SELECTOR,
  isExcludedTarget,
  isTailEraserEvent,
  hasStylusTouch,
  resolveInitialInputMode,
  shouldAcceptPointerDown,
  shouldPreventTouchScroll,
  readScratchPrefs,
  writeScratchPref,
  installWakeOnPen,
} from '../src/utils/scratchpad-input.js';

function mkTarget(matchedSelectors = []) {
  return {
    closest(sel) {
      const parts = String(sel).split(',').map((s) => s.trim());
      for (const m of matchedSelectors) {
        if (parts.includes(m)) return { matched: m };
      }
      return null;
    },
  };
}

function mkEventTarget() {
  const map = new Map();
  return {
    addEventListener(type, fn, opts) {
      const capture = typeof opts === 'boolean' ? opts : !!(opts && opts.capture);
      if (!map.has(type)) map.set(type, []);
      map.get(type).push({ fn, capture });
    },
    removeEventListener(type, fn, opts) {
      const capture = typeof opts === 'boolean' ? opts : !!(opts && opts.capture);
      const list = map.get(type);
      if (!list) return;
      const idx = list.findIndex((x) => x.fn === fn && x.capture === capture);
      if (idx >= 0) list.splice(idx, 1);
    },
    dispatch(type, evt) {
      const list = (map.get(type) || []).slice();
      for (const h of list) h.fn(evt);
    },
    listenerCount(type) {
      return (map.get(type) || []).length;
    },
  };
}

describe('scratchpad-input.js: 笔手分流、防误触与提笔即写', () => {
  it('resolveInitialInputMode 优先用户显式保存模式，否则按是否见过手写笔回退', () => {
    expect(resolveInitialInputMode({ seenPen: false, savedMode: 'pen' })).toBe('pen');
    expect(resolveInitialInputMode({ seenPen: true, savedMode: 'all' })).toBe('all');
    expect(resolveInitialInputMode({ seenPen: true, savedMode: '' })).toBe('pen');
    expect(resolveInitialInputMode({ seenPen: false, savedMode: '' })).toBe('all');
  });

  it('readScratchPrefs / writeScratchPref 读写偏好且默认启用提笔即写', () => {
    const bag = {};
    const storage = {
      getStorageSync: (k) => bag[k],
      setStorageSync: (k, v) => { bag[k] = v; },
    };
    expect(readScratchPrefs(storage)).toEqual({ seenPen: false, savedMode: '', wakeOnPen: true });

    writeScratchPref(storage, SCRATCH_PREF_KEYS.seenPen, '1');
    writeScratchPref(storage, SCRATCH_PREF_KEYS.inputMode, 'pen');
    writeScratchPref(storage, SCRATCH_PREF_KEYS.wakePen, '0');
    expect(readScratchPrefs(storage)).toEqual({ seenPen: true, savedMode: 'pen', wakeOnPen: false });
  });

  it('shouldAcceptPointerDown 严格区分 pen / touch / mouse、提笔即写、笔尾橡皮与 UI 排除区', () => {
    const qTarget = mkTarget(['.kg-q']);

    // 仅笔模式打开：pen 接收，touch/mouse 穿透忽略
    expect(shouldAcceptPointerDown({
      pointerType: 'pen', button: 0, buttons: 1, target: qTarget,
      open: true, passthrough: false, inputMode: 'pen', wakeOnPen: true, blocked: false,
    })).toEqual({ accept: true, wake: false, tempEraser: false });

    expect(shouldAcceptPointerDown({
      pointerType: 'touch', button: 0, buttons: 1, target: qTarget,
      open: true, passthrough: false, inputMode: 'pen', wakeOnPen: true, blocked: false,
    })).toEqual({ accept: false, wake: false, tempEraser: false });

    expect(shouldAcceptPointerDown({
      pointerType: 'mouse', button: 0, buttons: 1, target: qTarget,
      open: true, passthrough: false, inputMode: 'pen', wakeOnPen: true, blocked: false,
    })).toEqual({ accept: false, wake: false, tempEraser: false });

    // 手笔同画模式打开：touch 和 mouse 均可画，passthrough=true 时全部穿透
    expect(shouldAcceptPointerDown({
      pointerType: 'touch', button: 0, buttons: 1, target: qTarget,
      open: true, passthrough: false, inputMode: 'all', wakeOnPen: true, blocked: false,
    })).toEqual({ accept: true, wake: false, tempEraser: false });

    expect(shouldAcceptPointerDown({
      pointerType: 'pen', button: 0, buttons: 1, target: qTarget,
      open: true, passthrough: true, inputMode: 'pen', wakeOnPen: true, blocked: false,
    })).toEqual({ accept: false, wake: false, tempEraser: false });

    // 未开启草稿时：提笔即写唤醒仅响应 pen，且受 wakeOnPen 与 blocked 门控
    expect(shouldAcceptPointerDown({
      pointerType: 'pen', button: 0, buttons: 1, target: qTarget,
      open: false, passthrough: false, inputMode: 'all', wakeOnPen: true, blocked: false,
    })).toEqual({ accept: true, wake: true, tempEraser: false });

    expect(shouldAcceptPointerDown({
      pointerType: 'touch', button: 0, buttons: 1, target: qTarget,
      open: false, passthrough: false, inputMode: 'all', wakeOnPen: true, blocked: false,
    })).toEqual({ accept: false, wake: false, tempEraser: false });

    expect(shouldAcceptPointerDown({
      pointerType: 'pen', button: 0, buttons: 1, target: qTarget,
      open: false, passthrough: false, inputMode: 'pen', wakeOnPen: false, blocked: false,
    })).toEqual({ accept: false, wake: false, tempEraser: false });

    expect(shouldAcceptPointerDown({
      pointerType: 'pen', button: 0, buttons: 1, target: qTarget,
      open: false, passthrough: false, inputMode: 'pen', wakeOnPen: true, blocked: true,
    })).toEqual({ accept: false, wake: false, tempEraser: false });

    // 笔尾橡皮（button=5 或 buttons&32）即使 button!==0 也应接受并标记 tempEraser
    expect(isTailEraserEvent({ pointerType: 'pen', button: 5, buttons: 32 })).toBe(true);
    expect(isTailEraserEvent({ pointerType: 'pen', button: 0, buttons: 32 })).toBe(true);
    expect(isTailEraserEvent({ pointerType: 'mouse', button: 5, buttons: 32 })).toBe(false);
    expect(shouldAcceptPointerDown({
      pointerType: 'pen', button: 5, buttons: 32, target: qTarget,
      open: true, passthrough: false, inputMode: 'pen', wakeOnPen: true, blocked: false,
    })).toEqual({ accept: true, wake: false, tempEraser: true });

    // 排除 UI 控件：Apple Pencil 点工具条、底栏、AI 助教、答题卡、按钮、抽屉绝不拦截或唤醒
    for (const sel of ['.qsp-bar', '.kg-abar', '.side-ai-card', '.acard-grid', 'button', '.wd-popup', '.topbar']) {
      const uiTarget = mkTarget([sel]);
      expect(isExcludedTarget(uiTarget), sel).toBe(true);
      expect(shouldAcceptPointerDown({
        pointerType: 'pen', button: 0, buttons: 1, target: uiTarget,
        open: true, passthrough: false, inputMode: 'pen', wakeOnPen: true, blocked: false,
      }), sel).toEqual({ accept: false, wake: false, tempEraser: false });
      expect(shouldAcceptPointerDown({
        pointerType: 'pen', button: 0, buttons: 1, target: uiTarget,
        open: false, passthrough: false, inputMode: 'pen', wakeOnPen: true, blocked: false,
      }), sel).toEqual({ accept: false, wake: false, tempEraser: false });
    }
    expect(EXCLUDED_TARGET_SELECTOR).toContain('.qsp-bar');
    expect(EXCLUDED_TARGET_SELECTOR).toContain('.side-ai-card');
  });

  it('shouldPreventTouchScroll 实现 iPadOS Safari stylus 与 Chromium Android activePenDown 双路径滚动锁，放行手指滚动', () => {
    const qTarget = mkTarget(['.kg-q']);
    const uiTarget = mkTarget(['.kg-abar']);

    expect(hasStylusTouch({ changedTouches: [{ touchType: 'stylus' }] })).toBe(true);
    expect(hasStylusTouch({ touches: [{ touchType: 'direct' }] })).toBe(false);

    // iPadOS Safari：stylus 锁滚动，direct 手指完全放行
    expect(shouldPreventTouchScroll({
      touches: [{ touchType: 'stylus' }], changedTouches: [{ touchType: 'stylus' }],
      target: qTarget, open: true, passthrough: false, inputMode: 'pen', wakeOnPen: true, blocked: false, activePenDown: false,
    })).toBe(true);

    expect(shouldPreventTouchScroll({
      touches: [{ touchType: 'direct' }], changedTouches: [{ touchType: 'direct' }],
      target: qTarget, open: true, passthrough: false, inputMode: 'pen', wakeOnPen: true, blocked: false, activePenDown: false,
    })).toBe(false);

    // 未开启草稿但启用提笔即写：Safari stylus 首次落笔也立即锁滚动，手指不锁
    expect(shouldPreventTouchScroll({
      touches: [{ touchType: 'stylus' }], changedTouches: [{ touchType: 'stylus' }],
      target: qTarget, open: false, passthrough: false, inputMode: 'pen', wakeOnPen: true, blocked: false, activePenDown: false,
    })).toBe(true);

    // Chromium Android（无 touchType）：仅 activePenDown=true 时锁滚动
    expect(shouldPreventTouchScroll({
      touches: [{}], changedTouches: [{}],
      target: qTarget, open: true, passthrough: false, inputMode: 'pen', wakeOnPen: true, blocked: false, activePenDown: true,
    })).toBe(true);

    expect(shouldPreventTouchScroll({
      touches: [{}], changedTouches: [{}],
      target: qTarget, open: true, passthrough: false, inputMode: 'pen', wakeOnPen: true, blocked: false, activePenDown: false,
    })).toBe(false);

    // 排除区 / blocked / passthrough 绝不拦截滚动（哪怕是 stylus）
    expect(shouldPreventTouchScroll({
      touches: [{ touchType: 'stylus' }], changedTouches: [{ touchType: 'stylus' }],
      target: uiTarget, open: true, passthrough: false, inputMode: 'pen', wakeOnPen: true, blocked: false, activePenDown: true,
    })).toBe(false);

    expect(shouldPreventTouchScroll({
      touches: [{ touchType: 'stylus' }], changedTouches: [{ touchType: 'stylus' }],
      target: qTarget, open: true, passthrough: false, inputMode: 'pen', wakeOnPen: true, blocked: true, activePenDown: true,
    })).toBe(false);

    expect(shouldPreventTouchScroll({
      touches: [{ touchType: 'stylus' }], changedTouches: [{ touchType: 'stylus' }],
      target: qTarget, open: true, passthrough: true, inputMode: 'pen', wakeOnPen: true, blocked: false, activePenDown: true,
    })).toBe(false);
  });

  it('installWakeOnPen 捕获首笔并过滤并发手掌触控，pointercancel 复位防锁死滚动，清理函数完整解绑', () => {
    const win = mkEventTarget();
    const qTarget = mkTarget(['.kg-q']);
    const woke = [];
    let blocked = false;
    const teardown = installWakeOnPen({
      win,
      isBlocked: () => blocked,
      isWakeEnabled: () => true,
      onWakeStroke: (buf) => woke.push(buf),
    });

    // 手指触碰不唤醒也不 preventDefault
    const directTouch = { touches: [{ touchType: 'direct' }], changedTouches: [{ touchType: 'direct' }], target: qTarget, preventDefault: vi.fn() };
    win.dispatch('touchstart', directTouch);
    expect(directTouch.preventDefault).not.toHaveBeenCalled();

    // Apple Pencil 落笔唤醒并缓冲首笔（即使 pointerup 在挂载前完成）
    const pDown = { pointerType: 'pen', pointerId: 7, button: 0, buttons: 1, clientX: 100, clientY: 120, pressure: 0.5, target: qTarget, preventDefault: vi.fn() };
    win.dispatch('pointerdown', pDown);
    expect(pDown.preventDefault).toHaveBeenCalledTimes(1);
    expect(woke).toHaveLength(1);

    // 并发手掌 touch（不同 pointerId）必须被忽略且不覆盖缓冲
    const palmDown = { pointerType: 'touch', pointerId: 9, button: 0, buttons: 1, clientX: 300, clientY: 400, pressure: 0.5, target: qTarget, preventDefault: vi.fn() };
    win.dispatch('pointerdown', palmDown);
    win.dispatch('pointermove', { pointerType: 'touch', pointerId: 9, clientX: 310, clientY: 410, target: qTarget, preventDefault: vi.fn() });

    // 紧接着的笔移动和抬笔进入同一缓冲
    win.dispatch('pointermove', { pointerType: 'pen', pointerId: 7, clientX: 112, clientY: 126, pressure: 0.6, target: qTarget, preventDefault: vi.fn() });
    win.dispatch('pointerup', { pointerType: 'pen', pointerId: 7, clientX: 118, clientY: 130, pressure: 0.4, target: qTarget });

    expect(woke[0].pointerId).toBe(7);
    expect(woke[0].moves).toHaveLength(1);
    expect(woke[0].moves[0].clientX).toBe(112);
    expect(woke[0].finished).toBe(true);
    expect(woke[0].cancelled).toBe(false);

    // pointercancel 必须复位 activePenDown，使后续手指滚动不再被锁
    const pDown2 = { pointerType: 'pen', pointerId: 8, button: 0, buttons: 1, clientX: 50, clientY: 60, pressure: 0.5, target: qTarget, preventDefault: vi.fn() };
    win.dispatch('pointerdown', pDown2);
    win.dispatch('pointercancel', { pointerType: 'pen', pointerId: 8 });
    const afterTouch = { touches: [{}], changedTouches: [{}], target: qTarget, preventDefault: vi.fn() };
    win.dispatch('touchstart', afterTouch);
    expect(afterTouch.preventDefault).not.toHaveBeenCalled();

    // blocked=true 时不唤醒
    blocked = true;
    win.dispatch('pointerdown', { pointerType: 'pen', pointerId: 10, button: 0, buttons: 1, clientX: 50, clientY: 60, pressure: 0.5, target: qTarget, preventDefault: vi.fn() });
    expect(woke).toHaveLength(2);

    teardown();
    expect(win.listenerCount('pointerdown')).toBe(0);
    expect(win.listenerCount('touchstart')).toBe(0);
  });
});
