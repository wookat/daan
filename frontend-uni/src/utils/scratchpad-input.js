// 平板手写笔与手触分流状态机、跨平台滚动锁（iPadOS Safari stylus + Chromium pen）与预挂载提笔即写接力

export const SCRATCH_PREF_KEYS = {
  seenPen: 'kgScratchSeenPen',
  inputMode: 'kgScratchInputMode',
  wakePen: 'kgScratchWakePen',
};

export const EXCLUDED_TARGET_SELECTOR = [
  '.qsp-bar',
  '.qsp-badge',
  '.kg-abar',
  '.kg-sheet',
  '.wd-popup',
  '.wd-overlay',
  '.mask',
  'uni-modal',
  'uni-actionsheet',
  '[role="dialog"]',
  '.topbar',
  'uni-page-head',
  '.modechips',
  '.side-ai-card',
  '.sai-sel-pill',
  '.acard-grid',
  '.autonext-row',
  'input',
  'textarea',
  'select',
  'button',
  'a',
  '.kg-btn',
  '.kg-sw',
].join(', ');

export function isExcludedTarget(target) {
  if (!target) return false;
  const el = target.nodeType === 3 ? target.parentElement : target;
  if (!el || typeof el.closest !== 'function') return false;
  return !!el.closest(EXCLUDED_TARGET_SELECTOR);
}

export function isTailEraserEvent(e) {
  if (!e || e.pointerType !== 'pen') return false;
  return e.button === 5 || ((e.buttons || 0) & 32) !== 0;
}

export function hasStylusTouch(touchEvent) {
  if (!touchEvent) return false;
  const lists = [touchEvent.changedTouches, touchEvent.touches];
  for (let i = 0; i < lists.length; i++) {
    const list = lists[i];
    if (!list || !list.length) continue;
    for (let j = 0; j < list.length; j++) {
      if (list[j] && list[j].touchType === 'stylus') return true;
    }
  }
  return false;
}

export function resolveInitialInputMode({ seenPen = false, savedMode = '' } = {}) {
  if (savedMode === 'pen' || savedMode === 'all') return savedMode;
  return seenPen ? 'pen' : 'all';
}

export function shouldAcceptPointerDown({
  pointerType = '',
  button = 0,
  buttons = 1,
  target = null,
  open = false,
  passthrough = false,
  inputMode = 'all',
  wakeOnPen = true,
  blocked = false,
} = {}) {
  const reject = { accept: false, wake: false, tempEraser: false };
  if (blocked) return reject;
  const isPen = pointerType === 'pen';
  const tempEraser = isTailEraserEvent({ pointerType, button, buttons });
  if (button && button !== 0 && !tempEraser) return reject;
  if (isExcludedTarget(target)) return reject;

  if (!open) {
    if (isPen && wakeOnPen) return { accept: true, wake: true, tempEraser };
    return reject;
  }

  if (passthrough) return reject;
  if (inputMode === 'pen') {
    if (!isPen) return reject;
    return { accept: true, wake: false, tempEraser };
  }
  return { accept: true, wake: false, tempEraser };
}

export function shouldPreventTouchScroll({
  touches = null,
  changedTouches = null,
  target = null,
  open = false,
  passthrough = false,
  inputMode = 'all',
  wakeOnPen = true,
  blocked = false,
  activePenDown = false,
} = {}) {
  if (blocked || passthrough) return false;
  if (isExcludedTarget(target)) return false;

  const stylus = hasStylusTouch({ touches, changedTouches });
  if (!open) {
    return wakeOnPen && (stylus || activePenDown);
  }
  if (inputMode === 'pen') {
    return stylus || activePenDown;
  }
  // 手笔同画模式非穿透时由画布 touch-action: none 与 pointerdown 接管
  return stylus || activePenDown;
}

function defaultStorage() {
  if (typeof uni !== 'undefined' && uni.getStorageSync) return uni;
  return null;
}

export function readScratchPrefs(storage) {
  const s = storage || defaultStorage();
  if (!s || typeof s.getStorageSync !== 'function') {
    return { seenPen: false, savedMode: '', wakeOnPen: true };
  }
  try {
    const seen = s.getStorageSync(SCRATCH_PREF_KEYS.seenPen);
    const mode = s.getStorageSync(SCRATCH_PREF_KEYS.inputMode);
    const wake = s.getStorageSync(SCRATCH_PREF_KEYS.wakePen);
    return {
      seenPen: seen === '1' || seen === true,
      savedMode: mode === 'pen' || mode === 'all' ? mode : '',
      wakeOnPen: wake !== '0' && wake !== false,
    };
  } catch (e) {
    return { seenPen: false, savedMode: '', wakeOnPen: true };
  }
}

export function writeScratchPref(storage, key, value) {
  const s = storage || defaultStorage();
  if (!s || typeof s.setStorageSync !== 'function') return;
  try {
    s.setStorageSync(key, value);
  } catch (e) { /* ignore storage quota/private mode errors */ }
}

function snapshotPointerEvent(e) {
  return {
    clientX: e.clientX || 0,
    clientY: e.clientY || 0,
    pressure: typeof e.pressure === 'number' ? e.pressure : 0.5,
    tiltX: typeof e.tiltX === 'number' ? e.tiltX : 0,
    tiltY: typeof e.tiltY === 'number' ? e.tiltY : 0,
    pointerType: e.pointerType || 'pen',
    pointerId: e.pointerId,
    button: e.button || 0,
    buttons: e.buttons || 0,
    timeStamp: typeof e.timeStamp === 'number' ? e.timeStamp : Date.now(),
  };
}

/**
 * 在延迟挂载 <q-scratchpad>（如练习页 scratchEverOpen=false）之前，
 * 轻量监听首次手写笔落笔并缓冲当前这一笔，待组件挂载后无缝接力，不丢首笔起点。
 */
export function installWakeOnPen({
  win = typeof window !== 'undefined' ? window : null,
  isBlocked = () => false,
  isWakeEnabled = () => true,
  onWakeStroke = () => {},
} = {}) {
  if (!win || typeof win.addEventListener !== 'function') return () => {};

  let activePenDown = false;
  let activePointerId = null;
  let currentBuf = null;

  const onPointerDown = (e) => {
    if (!e || activePenDown) return;
    const dec = shouldAcceptPointerDown({
      pointerType: e.pointerType,
      button: e.button,
      buttons: e.buttons,
      target: e.target,
      open: false,
      passthrough: false,
      inputMode: 'pen',
      wakeOnPen: !!isWakeEnabled(),
      blocked: !!isBlocked(),
    });
    if (!dec.accept || !dec.wake) return;
    if (typeof e.preventDefault === 'function') e.preventDefault();
    activePenDown = true;
    activePointerId = e.pointerId != null ? e.pointerId : null;
    currentBuf = {
      pointerId: activePointerId,
      tempEraser: dec.tempEraser,
      target: e.target || null,
      downEvent: snapshotPointerEvent(e),
      moves: [],
      finished: false,
      cancelled: false,
    };
    onWakeStroke(currentBuf);
  };

  const onPointerMove = (e) => {
    if (!activePenDown || !currentBuf || !e) return;
    if (activePointerId != null && e.pointerId != null && e.pointerId !== activePointerId) return;
    if (typeof e.preventDefault === 'function') e.preventDefault();
    const list = typeof e.getCoalescedEvents === 'function' ? e.getCoalescedEvents() : null;
    const events = list && list.length ? list : [e];
    for (let i = 0; i < events.length; i++) {
      currentBuf.moves.push(snapshotPointerEvent(events[i]));
    }
  };

  const finish = (e, cancelled) => {
    if (!activePenDown) return;
    if (e && activePointerId != null && e.pointerId != null && e.pointerId !== activePointerId) return;
    if (currentBuf) {
      currentBuf.finished = true;
      currentBuf.cancelled = !!cancelled;
    }
    activePenDown = false;
    activePointerId = null;
    currentBuf = null;
  };

  const onPointerUp = (e) => finish(e, false);
  const onPointerCancel = (e) => finish(e, true);

  const onTouchGuard = (e) => {
    if (!e) return;
    const lock = shouldPreventTouchScroll({
      touches: e.touches,
      changedTouches: e.changedTouches,
      target: e.target,
      open: false,
      passthrough: false,
      inputMode: 'pen',
      wakeOnPen: !!isWakeEnabled(),
      blocked: !!isBlocked(),
      activePenDown,
    });
    if (lock && typeof e.preventDefault === 'function') e.preventDefault();
  };

  win.addEventListener('pointerdown', onPointerDown, { passive: false, capture: true });
  win.addEventListener('pointermove', onPointerMove, { passive: false, capture: true });
  win.addEventListener('pointerup', onPointerUp, true);
  win.addEventListener('pointercancel', onPointerCancel, true);
  win.addEventListener('touchstart', onTouchGuard, { passive: false, capture: true });
  win.addEventListener('touchmove', onTouchGuard, { passive: false, capture: true });

  return () => {
    activePenDown = false;
    activePointerId = null;
    currentBuf = null;
    win.removeEventListener('pointerdown', onPointerDown, true);
    win.removeEventListener('pointermove', onPointerMove, true);
    win.removeEventListener('pointerup', onPointerUp, true);
    win.removeEventListener('pointercancel', onPointerCancel, true);
    win.removeEventListener('touchstart', onTouchGuard, true);
    win.removeEventListener('touchmove', onTouchGuard, true);
  };
}
