import { describe, it, expect, vi } from 'vitest';
import { readFileSync } from 'node:fs';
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
import {
  HIGHLIGHTER_WIDTHS,
  HIGHLIGHTER_COLORS,
  HIGHLIGHTER_ALPHA,
  extractCoalescedEvents,
  smoothPressure,
  computePointRadius,
  highlighterWidth,
  buildStrokeOutline,
  pointToSegmentDist,
  resolveMainAnchorOrigin,
  resolveAsideAnchorOrigin,
  toAnchorPoint,
  hitTestStroke,
} from '../src/utils/scratchpad-ink.js';
import {
  createScratchStore,
  renderAllStrokes,
  resolveInkColor,
  SCRATCH_WIDTHS,
} from '../src/utils/scratchpad.js';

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

describe('scratchpad-ink.js & scratchpad.js: 压感轮廓、荧光笔、双锚点与整笔撤销', () => {
  it('extractCoalescedEvents 提取高刷合并采样点并在缺失/空数组时安全回退', () => {
    const e1 = { clientX: 1, getCoalescedEvents: () => [{ clientX: 1 }, { clientX: 2 }, { clientX: 3 }] };
    expect(extractCoalescedEvents(e1)).toHaveLength(3);

    const eEmpty = { clientX: 5, getCoalescedEvents: () => [] };
    expect(extractCoalescedEvents(eEmpty)).toEqual([eEmpty]);

    const eNoFn = { clientX: 9 };
    expect(extractCoalescedEvents(eNoFn)).toEqual([eNoFn]);
  });

  it('smoothPressure、computePointRadius 与 highlighterWidth 准确反映压感、速度与倾角', () => {
    expect(smoothPressure(0.5, 0.9)).toBeCloseTo(0.64, 2);

    const prev = { x: 0, y: 0, p: 0.5, t: 0 };
    const rLightSlow = computePointRadius(2.4, { x: 4, y: 0, p: 0.15, t: 16 }, prev, 'pen', false);
    const rHeavySlow = computePointRadius(2.4, { x: 4, y: 0, p: 0.9, t: 16 }, prev, 'pen', false);
    const rHeavyFast = computePointRadius(2.4, { x: 60, y: 0, p: 0.9, t: 8 }, prev, 'pen', false);
    expect(rHeavySlow).toBeGreaterThan(rLightSlow);
    expect(rHeavyFast).toBeLessThan(rHeavySlow);

    expect(HIGHLIGHTER_WIDTHS).toEqual({ thin: 14, thick: 22 });
    expect(HIGHLIGHTER_COLORS).toEqual(['warn', 'brand', 'bad']);
    expect(HIGHLIGHTER_ALPHA).toEqual({ light: 0.28, dark: 0.24 });

    expect(highlighterWidth(14, 10, 10, 'pen')).toBe(14);
    expect(highlighterWidth(14, 60, 0, 'pen')).toBeGreaterThan(14);
    expect(highlighterWidth(14, 90, 90, 'pen')).toBeLessThanOrEqual(Number((14 * 1.35).toFixed(2)) + 0.05);
    expect(highlighterWidth(14, 60, 0, 'touch')).toBe(14);
  });

  it('buildStrokeOutline 为变宽手写笔生成对称左右轮廓且中段比起收笔更宽', () => {
    const pts = [
      { x: 0, y: 0, p: 0.15, t: 0 },
      { x: 10, y: 0, p: 0.5, t: 16 },
      { x: 20, y: 0, p: 0.9, t: 32 },
      { x: 30, y: 0, p: 0.2, t: 48 },
    ];
    const out = buildStrokeOutline(pts, 3.0, 'pen');
    expect(out.left).toHaveLength(4);
    expect(out.right).toHaveLength(4);
    expect(out.radii[2]).toBeGreaterThan(out.radii[0]);
    expect(out.radii[2]).toBeGreaterThan(out.radii[3]);
    expect(pointToSegmentDist(5, 3, 0, 0, 10, 0)).toBeCloseTo(3, 5);
  });

  it('双锚点原点计算忽略 CSS transform 并支持右侧材料内部滚动与裁剪命中', () => {
    const parent = { offsetLeft: 100, offsetTop: 60, offsetParent: null };
    const card = { offsetLeft: 20, offsetTop: 80, offsetParent: parent };
    const main = resolveMainAnchorOrigin(card, { scrollX: 0, scrollY: 40 });
    expect(main).toEqual({ originX: 120, originY: 100, clipRect: null });

    const asideEl = {
      getBoundingClientRect: () => ({ left: 820, top: 72, width: 340, height: 300 }),
      scrollLeft: 0,
      scrollTop: 50,
    };
    const aside = resolveAsideAnchorOrigin(asideEl);
    expect(aside).toEqual({
      originX: 820,
      originY: 22,
      clipRect: { x: 820, y: 72, w: 340, h: 300 },
    });

    const anchors = { main, aside };
    expect(toAnchorPoint(150, 130, 'main', anchors)).toEqual({ x: 30, y: 30 });
    expect(toAnchorPoint(850, 102, 'aside', anchors)).toEqual({ x: 30, y: 80 });

    const mainStroke = {
      id: 'm1', tool: 'pen', colorKey: 'brand', width: 2.4, space: 'anchor', anchor: 'main',
      points: [{ x: 10, y: 10 }, { x: 60, y: 10 }],
    };
    expect(hitTestStroke(mainStroke, { x: 150, y: 112 }, 10, anchors)).toBe(true);
    expect(hitTestStroke(mainStroke, { x: 150, y: 160 }, 10, anchors)).toBe(false);

    const asideStroke = {
      id: 'a1', tool: 'highlighter', colorKey: 'warn', width: 14, space: 'anchor', anchor: 'aside',
      points: [{ x: 20, y: 80 }, { x: 100, y: 80 }],
    };
    // 视口 y = 22 + 80 = 102（在 clipRect [72, 372] 内）命中
    expect(hitTestStroke(asideStroke, { x: 860, y: 102 }, 8, anchors)).toBe(true);
    // 视口 y = 50（在 clipRect 之外）不可命中
    expect(hitTestStroke(asideStroke, { x: 860, y: 50 }, 8, anchors)).toBe(false);

    // 旧版无 space 笔迹（视口坐标）也可命中；eraser 笔迹永远不可命中
    const legacyStroke = { tool: 'pen', colorKey: 'brand', width: 2.4, points: [{ x: 10, y: 10 }, { x: 40, y: 10 }] };
    expect(hitTestStroke(legacyStroke, { x: 25, y: 11 }, 6, anchors)).toBe(true);
    const eraserStroke = { id: 'e1', tool: 'eraser', colorKey: 'brand', width: 22, points: [{ x: 10, y: 10 }, { x: 40, y: 10 }] };
    expect(hitTestStroke(eraserStroke, { x: 25, y: 11 }, 10, anchors)).toBe(false);
  });

  it('createScratchStore.eraseStrokes 原子批量擦除 3 条笔迹并单次 undo 按原顺序恢复（含无 id 旧笔迹）', () => {
    const store = createScratchStore(10, 120);
    store.importStrokes({
      'q:1': [
        { tool: 'pen', colorKey: 'brand', width: 2.4, points: [{ x: 1, y: 1 }] },
        { tool: 'pen', colorKey: 'bad', width: 2.4, points: [{ x: 2, y: 2 }] },
      ],
    });
    store.pushStroke('q:1', { id: 's3', tool: 'highlighter', colorKey: 'warn', width: 14, points: [{ x: 3, y: 3 }] });
    store.pushStroke('q:1', { id: 's4', tool: 'pen', colorKey: 'ink', width: 2.4, points: [{ x: 4, y: 4 }] });

    const before = store.getStrokes('q:1');
    expect(before).toHaveLength(4);
    expect(before[0].id).toBeTruthy();
    expect(before[1].id).toBeTruthy();

    const erased = store.eraseStrokes('q:1', [before[0].id, before[2].id, before[3].id]);
    expect(erased).toBe(3);
    expect(store.getStrokes('q:1').map((s) => s.points[0].x)).toEqual([2]);

    // 一次撤销恢复全部 3 条笔迹，保持原有 z-order [1, 2, 3, 4]
    store.undo('q:1');
    expect(store.getStrokes('q:1').map((s) => s.points[0].x)).toEqual([1, 2, 3, 4]);
  });

  it('renderAllStrokes 支持荧光笔统一透明度、双锚点平移/裁剪、压感轮廓填充与旧版视口笔迹共存', () => {
    const calls = [];
    const ctx = {
      globalCompositeOperation: '',
      globalAlpha: 1,
      strokeStyle: '',
      fillStyle: '',
      lineWidth: 0,
      lineCap: '',
      lineJoin: '',
      save: () => calls.push('save'),
      restore: () => calls.push('restore'),
      translate: (x, y) => calls.push(['translate', x, y]),
      rect: (x, y, w, h) => calls.push(['rect', x, y, w, h]),
      clip: () => calls.push('clip'),
      beginPath: () => calls.push('beginPath'),
      closePath: () => calls.push('closePath'),
      moveTo: (x, y) => calls.push(['moveTo', x, y]),
      quadraticCurveTo: (...a) => calls.push(['quad', ...a]),
      lineTo: (x, y) => calls.push(['lineTo', x, y]),
      arc: (...a) => calls.push(['arc', ...a]),
      stroke: () => calls.push(['stroke', ctx.globalCompositeOperation, ctx.strokeStyle, ctx.globalAlpha, ctx.lineWidth]),
      fill: () => calls.push(['fill', ctx.globalCompositeOperation, ctx.fillStyle, ctx.globalAlpha]),
      clearRect: (x, y, w, h) => calls.push(['clear', x, y, w, h]),
    };

    const palette = { brand: '#2e5bff', bad: '#dc2626', ink: '#17181c', warn: '#d97706' };
    expect(resolveInkColor('warn', palette)).toBe('#d97706');

    const anchors = {
      main: { originX: 100, originY: 80, clipRect: null },
      aside: { originX: 700, originY: 40, clipRect: { x: 700, y: 60, w: 320, h: 280 } },
    };

    renderAllStrokes(
      ctx,
      1200,
      800,
      [
        {
          id: 'hl1', tool: 'highlighter', colorKey: 'warn', width: 14, space: 'anchor', anchor: 'aside',
          points: [{ x: 10, y: 30 }, { x: 40, y: 30 }, { x: 80, y: 32 }],
        },
        {
          id: 'pen1', tool: 'pen', colorKey: 'brand', width: SCRATCH_WIDTHS.thin, pointerType: 'pen', space: 'anchor', anchor: 'main',
          points: [{ x: 0, y: 0, p: 0.2, t: 0 }, { x: 12, y: 4, p: 0.8, t: 16 }, { x: 24, y: 8, p: 0.3, t: 32 }],
        },
        {
          tool: 'pen', colorKey: 'ink', width: 2.4,
          points: [{ x: 5, y: 5 }, { x: 15, y: 15 }],
        },
      ],
      palette,
      { anchors, isDark: false }
    );

    expect(calls).toContainEqual(['rect', 700, 60, 320, 280]);
    expect(calls).toContain('clip');
    expect(calls).toContainEqual(['translate', 700, 40]);
    expect(calls).toContainEqual(['stroke', 'source-over', '#d97706', 0.28, 14]);
    expect(calls).toContainEqual(['translate', 100, 80]);
    expect(calls).toContainEqual(['fill', 'source-over', '#2e5bff', 1]);
  });
});

describe('q-scratchpad.vue: 双层缓存、荧光笔、整笔擦、提笔即写与无泄漏清理', () => {
  const PATHS_SRC = readFileSync(new URL('../src/components/l-icon/paths.js', import.meta.url), 'utf8');
  const PAD_SRC = readFileSync(new URL('../src/components/q-scratchpad/q-scratchpad.vue', import.meta.url), 'utf8');

  it('l-icon/paths.js 已收录 highlighter 图标', () => {
    expect(PATHS_SRC).toContain('"highlighter"');
  });

  it('q-scratchpad.vue 暴露 blocked / 双锚点 prop 与 adoptWakeStroke，并集成笔手分流、离屏缓存、捕获滚动、悬停环与工具切换', () => {
    expect(PAD_SRC).toContain('blocked:');
    expect(PAD_SRC).toContain('anchorSelector:');
    expect(PAD_SRC).toContain('asideAnchorSelector:');
    expect(PAD_SRC).toContain('adoptWakeStroke(');
    expect(PAD_SRC).toContain('shouldAcceptPointerDown');
    expect(PAD_SRC).toContain('shouldPreventTouchScroll');
    expect(PAD_SRC).toContain('extractCoalescedEvents');
    expect(PAD_SRC).toContain('hitTestStroke');
    expect(PAD_SRC).toContain('_backingCanvas');
    expect(PAD_SRC).toContain("addEventListener('scroll', this._onScroll, { passive: true, capture: true })");
    expect(PAD_SRC).toContain('requestAnimationFrame');
    expect(PAD_SRC).toContain('drawHoverCursor');
    expect(PAD_SRC).toContain('_tempEraser');
    expect(PAD_SRC).toContain('仅笔');
    expect(PAD_SRC).toContain('整笔');
    expect(PAD_SRC).toContain('局部');
    expect(PAD_SRC).toContain('提笔即写');
    expect(PAD_SRC).toContain('穿透答题');
    expect(PAD_SRC).toContain('background: transparent');
  });

  it('finishPointer 与 questionKey 切题时必然复位 _activePenDown 与 _tempEraser，防取消/切题后锁死手指滚动', () => {
    expect(PAD_SRC).toMatch(/finishPointer\([\s\S]*?this\._activePenDown\s*=\s*false/);
    expect(PAD_SRC).toMatch(/finishPointer\([\s\S]*?this\._tempEraser\s*=\s*false/);
    expect(PAD_SRC).toMatch(/questionKey\([^)]*\)\s*\{[\s\S]*?this\.finishPointer\(/);
  });
});

describe('practice.vue & exam.vue: 提笔即写接力与弹层 blocked 守卫', () => {
  const PRAC_SRC = readFileSync(new URL('../src/pages/practice/practice.vue', import.meta.url), 'utf8');
  const EXAM_SRC = readFileSync(new URL('../src/pkgA/exam/exam.vue', import.meta.url), 'utf8');

  it('practice.vue 保留 scratchEverOpen 延迟挂载，透传 :blocked="scratchBlocked" 并通过 installWakeOnPen/adoptWakeStroke 接力首笔', () => {
    expect(PRAC_SRC).toContain('v-if="session && cur && (scratchOpen || scratchEverOpen)"');
    expect(PRAC_SRC).toContain(':blocked="scratchBlocked"');
    expect(PRAC_SRC).toMatch(/scratchBlocked\(\)\s*\{[\s\S]*?cardOpen[\s\S]*?toolsOpen[\s\S]*?quitOpen[\s\S]*?resumeOpen[\s\S]*?reportOpen[\s\S]*?sideAiOpen[\s\S]*?kbdOpen/);
    expect(PRAC_SRC).toContain('installWakeOnPen');
    expect(PRAC_SRC).toContain('adoptWakeStroke');
    expect(PRAC_SRC).toMatch(/onUnload\(\)\s*\{[\s\S]*?unbindPreWakePen/);
  });

  it('exam.vue 透传 :blocked="scratchBlocked" 覆盖所有弹层并保留滑切防误触守卫', () => {
    expect(EXAM_SRC).toContain(':blocked="scratchBlocked"');
    expect(EXAM_SRC).toMatch(/scratchBlocked\(\)\s*\{[\s\S]*?cardOpen[\s\S]*?resumeOpen[\s\S]*?submitConfirmOpen[\s\S]*?kbdOpen[\s\S]*?terminalErrMsg/);
    expect(EXAM_SRC).toContain('if (this.scratchOpen) return;');
  });
});

describe('Whole-branch review fixes (Critical #1-#4 & Important #5-#10)', () => {
  const PAD_SRC = readFileSync(new URL('../src/components/q-scratchpad/q-scratchpad.vue', import.meta.url), 'utf8');
  const PRAC_SRC = readFileSync(new URL('../src/pages/practice/practice.vue', import.meta.url), 'utf8');
  const EXAM_SRC = readFileSync(new URL('../src/pkgA/exam/exam.vue', import.meta.url), 'utf8');

  it('C1: 重载后导入已有 s_1/s_2 笔迹再新画笔迹时 ID 绝不冲突，undo 删除新笔而非旧笔，整笔擦除不误删旧笔', () => {
    const store = createScratchStore(10, 120);
    // 模拟上次会话持久化下来的 s_1/s_2，以及同批导入中出现重复 ID 的坏数据
    store.importStrokes({
      'q:1': [
        { id: 's_1', tool: 'pen', colorKey: 'brand', width: 2.4, points: [{ x: 1, y: 1 }] },
        { id: 's_2', tool: 'pen', colorKey: 'bad', width: 2.4, points: [{ x: 2, y: 2 }] },
        { id: 's_1', tool: 'pen', colorKey: 'ink', width: 2.4, points: [{ x: 3, y: 3 }] },
      ],
    });
    const imported = store.getStrokes('q:1');
    expect(new Set(imported.map((s) => s.id)).size).toBe(3);

    // 新画一条无 ID 笔迹（新 ID 必须带会话盐，不与 s_1/s_2 冲突）
    store.pushStroke('q:1', { tool: 'pen', colorKey: 'brand', width: 2.4, points: [{ x: 99, y: 99 }] });
    const afterPush = store.getStrokes('q:1');
    expect(afterPush).toHaveLength(4);
    expect(new Set(afterPush.map((s) => s.id)).size).toBe(4);
    expect(afterPush[3].id).not.toBe('s_1');

    // undo 必须撤掉最后一条新笔（x=99），绝不能撤掉第一条旧笔（x=1）
    store.undo('q:1');
    expect(store.getStrokes('q:1').map((s) => s.points[0].x)).toEqual([1, 2, 3]);
  });

  it('C2: pickStrokeAnchor 在「手笔同画」模式下（e.target 为 canvas）通过 clipRect 几何包含仍能识别 aside 粘性材料锚点', () => {
    expect(PAD_SRC).toMatch(/pickStrokeAnchor\(target,\s*clientX,\s*clientY\)/);
    expect(PAD_SRC).toMatch(/this\.pickStrokeAnchor\(target \|\| e\.target,\s*e\.clientX \|\| 0,\s*e\.clientY \|\| 0\)/);
    expect(PAD_SRC).toContain('clip.x + clip.w');
  });

  it('C3: 锚点查询限定在当前页面容器 pageRoot()，且隐藏栈页（onHide / pageActive=false）彻底屏蔽提笔即写与捕获', () => {
    expect(PAD_SRC).toContain('pageRoot()');
    expect(PAD_SRC).toContain('isPageActive()');
    expect(PAD_SRC).not.toContain('document.querySelector(this.anchorSelector)');
    expect(PAD_SRC).not.toContain('document.querySelector(this.asideAnchorSelector)');
    expect(PRAC_SRC).toContain('pageActive:');
    expect(PRAC_SRC).toMatch(/scratchBlocked\(\)\s*\{[\s\S]*?!this\.pageActive/);
    expect(EXAM_SRC).toContain('pageActive:');
    expect(EXAM_SRC).toMatch(/scratchBlocked\(\)\s*\{[\s\S]*?!this\.pageActive/);
  });

  it('C4: 窗口 blur / 页面 hidden 及鼠标窗口外松开（buttons===0）自动复位 _drawing 与 activePenDown，永不锁死滚动', () => {
    const win = mkEventTarget();
    const doc = mkEventTarget();
    doc.hidden = false;
    const qTarget = mkTarget(['.kg-q']);
    const teardown = installWakeOnPen({
      win,
      doc,
      isBlocked: () => false,
      isWakeEnabled: () => true,
      onWakeStroke: () => {},
    });

    win.dispatch('pointerdown', {
      pointerType: 'pen', pointerId: 21, button: 0, buttons: 1,
      clientX: 40, clientY: 50, pressure: 0.5, target: qTarget, preventDefault: vi.fn(),
    });
    // 模拟系统手势切走丢失 pointercancel，仅触发 window blur
    win.dispatch('blur', {});
    const fingerTouch = { touches: [{}], changedTouches: [{}], target: qTarget, preventDefault: vi.fn(), stopPropagation: vi.fn() };
    win.dispatch('touchstart', fingerTouch);
    expect(fingerTouch.preventDefault).not.toHaveBeenCalled();

    // 模拟 visibilitychange hidden
    win.dispatch('pointerdown', {
      pointerType: 'pen', pointerId: 22, button: 0, buttons: 1,
      clientX: 40, clientY: 50, pressure: 0.5, target: qTarget, preventDefault: vi.fn(),
    });
    doc.hidden = true;
    doc.dispatch('visibilitychange', {});
    const fingerTouch2 = { touches: [{}], changedTouches: [{}], target: qTarget, preventDefault: vi.fn(), stopPropagation: vi.fn() };
    win.dispatch('touchstart', fingerTouch2);
    expect(fingerTouch2.preventDefault).not.toHaveBeenCalled();

    teardown();
    expect(win.listenerCount('blur')).toBe(0);
    expect(doc.listenerCount('visibilitychange')).toBe(0);

    expect(PAD_SRC).toContain("addEventListener('blur', this._onWinBlur)");
    expect(PAD_SRC).toContain("addEventListener('visibilitychange', this._onVisChange)");
    expect(PAD_SRC).toMatch(/e\.pointerType === 'mouse' && e\.buttons === 0/);
  });

  it('I5: 写到一半切题时 finishPointer(oldKey) 把当前笔迹提交给旧题号 _strokeKey，绝不落到新题上', () => {
    expect(PAD_SRC).toContain('this._strokeKey = this.questionKey');
    expect(PAD_SRC).toMatch(/questionKey\(newKey,\s*oldKey\)\s*\{[\s\S]*?this\.finishPointer\(oldKey\)/);
    expect(PAD_SRC).toMatch(/finishPointer\(targetKey\)/);
  });

  it('I6: Escape 仅在 !this.blocked && !e.defaultPrevented 时关草稿；canvasPassthrough 含 blocked；补齐 finishSheet 与 submitting', () => {
    expect(PAD_SRC).toMatch(/e\.key === 'Escape' && this\.modelValue && !this\.blocked && !e\.defaultPrevented/);
    expect(PAD_SRC).toMatch(/canvasPassthrough\(\)\s*\{[\s\S]*?this\.blocked/);
    expect(PAD_SRC).toMatch(/adoptWakeStroke\(buf\)\s*\{[\s\S]*?this\.blocked \|\| buf\.cancelled/);
    expect(PRAC_SRC).toMatch(/scratchBlocked\(\)\s*\{[\s\S]*?this\.finishSheet/);
    expect(EXAM_SRC).toMatch(/scratchBlocked\(\)\s*\{[\s\S]*?this\.submitting/);
  });

  it('I7: 锁定手写笔 touchstart/touchmove 时同时 stopPropagation，防止 uni-h5 initLongPress 350ms 误划掉选项', () => {
    const win = mkEventTarget();
    const qTarget = mkTarget(['.kg-q']);
    const teardown = installWakeOnPen({
      win,
      isBlocked: () => false,
      isWakeEnabled: () => true,
      onWakeStroke: () => {},
    });
    const stylusTouch = {
      touches: [{ touchType: 'stylus' }],
      changedTouches: [{ touchType: 'stylus' }],
      target: qTarget,
      preventDefault: vi.fn(),
      stopPropagation: vi.fn(),
    };
    win.dispatch('touchstart', stylusTouch);
    expect(stylusTouch.preventDefault).toHaveBeenCalledTimes(1);
    expect(stylusTouch.stopPropagation).toHaveBeenCalledTimes(1);
    teardown();

    expect(PAD_SRC).toMatch(/onTouchGuard\(e\)\s*\{[\s\S]*?e\.stopPropagation\(\)/);
  });

  it('I8: observeAnchors 同时监听主列容器（.kg-two__main / .page），上方横幅出现或收起导致位移时自动重绘', () => {
    expect(PAD_SRC).toMatch(/observeAnchors\(\)\s*\{[\s\S]*?\.kg-two__main/);
  });

  it('I9: 提笔即写极快轻点在挂载前抬笔时仍记录 upAt/upPt 并拦截后续误触发的选项 click', () => {
    const win = mkEventTarget();
    const qTarget = mkTarget(['.kg-q']);
    const woke = [];
    const teardown = installWakeOnPen({
      win,
      isBlocked: () => false,
      isWakeEnabled: () => true,
      onWakeStroke: (buf) => woke.push(buf),
    });
    win.dispatch('pointerdown', {
      pointerType: 'pen', pointerId: 31, button: 0, buttons: 1,
      clientX: 120, clientY: 160, pressure: 0.5, target: qTarget, preventDefault: vi.fn(),
    });
    win.dispatch('pointerup', {
      pointerType: 'pen', pointerId: 31, clientX: 121, clientY: 161, pressure: 0.2, target: qTarget,
    });
    expect(woke[0].upAt).toBeGreaterThan(0);
    expect(woke[0].upPt).toEqual({ x: 121, y: 161 });

    // 模拟挂载前瞬间触发的合成笔点击必须被拦截，但手指点击不被拦截
    const penClick = { pointerType: 'pen', clientX: 121, clientY: 161, target: qTarget, preventDefault: vi.fn(), stopPropagation: vi.fn() };
    win.dispatch('click', penClick);
    expect(penClick.preventDefault).toHaveBeenCalledTimes(1);
    expect(penClick.stopPropagation).toHaveBeenCalledTimes(1);

    const touchClick = { pointerType: 'touch', clientX: 121, clientY: 161, target: qTarget, preventDefault: vi.fn(), stopPropagation: vi.fn() };
    win.dispatch('click', touchClick);
    expect(touchClick.preventDefault).not.toHaveBeenCalled();

    teardown();
    expect(PAD_SRC).toContain('buf.upAt');
    expect(PAD_SRC).toContain("e.pointerType === 'pen' ? 350 : 180");
  });

  it('I10: EXCLUDED_TARGET_SELECTOR 补齐图片预览浮层、撤销条、横幅关闭键、快捷键折叠卡、社交栏、移动端材料折头与 uni-button', () => {
    for (const sel of ['#u-a-p', '.kg-undo-wrap', '.kg-banner__x', '.side-kbd-card', '.qsb', '.kg-q__mat-hd', 'uni-button']) {
      expect(EXCLUDED_TARGET_SELECTOR, sel).toContain(sel);
      expect(isExcludedTarget(mkTarget([sel])), sel).toBe(true);
    }
  });
});
