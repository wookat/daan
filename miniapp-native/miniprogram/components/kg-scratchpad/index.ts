// KgScratchpad 小程序版：原生 Canvas 2D 透明叠加草稿本（不覆盖原题，直接上方勾画，支持三色画笔/粗细/橡皮擦/撤销/清空/穿透答题与按题持久保存）
import {
  clearPersistedScratch,
  createScratchStore,
  ERASER_WIDTH,
  loadPersistedScratch,
  renderAllStrokes,
  renderStroke,
  resolveScratchPalette,
  savePersistedScratch,
  SCRATCH_WIDTHS,
} from '../../utils/scratchpad';
import type {
  Canvas2DLike,
  ScratchColorKey,
  ScratchPalette,
  ScratchSize,
  ScratchStore,
  ScratchStroke,
  ScratchTool,
} from '../../utils/scratchpad';

const COLOR_OPTS: Array<{ key: ScratchColorKey; label: string }> = [
  { key: 'brand', label: '蓝色画笔' },
  { key: 'bad', label: '红色画笔' },
  { key: 'ink', label: '深色画笔' },
];

function detectDarkTheme(): boolean {
  try {
    const mode = wx.getStorageSync('themeMode');
    if (mode === 'dark') return true;
    if (mode === 'light') return false;
    const info = typeof wx.getAppBaseInfo === 'function' ? wx.getAppBaseInfo() : null;
    if (info && info.theme === 'dark') return true;
  } catch (e) {
    /* ignore */
  }
  return false;
}

interface ScratchRuntime {
  store: ScratchStore;
  ctx: Canvas2DLike | null;
  width: number;
  height: number;
  rectLeft: number;
  rectTop: number;
  drawing: boolean;
  curStroke: ScratchStroke | null;
  persistTimer: ReturnType<typeof setTimeout> | null;
  palette: ScratchPalette;
  initSeq: number;
}

Component({
  properties: {
    visible: { type: Boolean, value: false },
    questionKey: { type: String, value: 'default' },
    storageKey: { type: String, value: 'kgScratchpad' },
  },
  data: {
    tool: 'pen' as ScratchTool,
    colorKey: 'brand' as ScratchColorKey,
    strokeSize: 'thin' as ScratchSize,
    passthrough: false,
    strokeCount: 0,
    canUndoNow: false,
    colorOpts: COLOR_OPTS,
  },
  lifetimes: {
    created() {
      const rt: ScratchRuntime = {
        store: createScratchStore(80, 80),
        ctx: null,
        width: 375,
        height: 667,
        rectLeft: 0,
        rectTop: 0,
        drawing: false,
        curStroke: null,
        persistTimer: null,
        palette: resolveScratchPalette(detectDarkTheme()),
        initSeq: 0,
      };
      (this as unknown as { _rt: ScratchRuntime })._rt = rt;
    },
    attached() {
      const rt = this._rt();
      const saved = loadPersistedScratch(this.data.storageKey);
      if (saved) rt.store.importStrokes(saved);
      this.syncStats();
      if (this.data.visible) {
        this.initCanvas();
      }
    },
    detached() {
      this.finishTouch();
      this.flushPersist();
      const rt = this._rt();
      rt.ctx = null;
    },
  },
  observers: {
    visible(open: boolean) {
      if (open) {
        this.setData({ passthrough: false });
        this.initCanvas();
      } else {
        this.finishTouch();
        this.flushPersist();
        const rt = this._rt();
        rt.ctx = null;
      }
    },
    questionKey() {
      this.finishTouch();
      this.syncStats();
      if (this.data.visible) {
        this.redraw();
      }
    },
  },
  methods: {
    _rt(): ScratchRuntime {
      return (this as unknown as { _rt: ScratchRuntime })._rt;
    },
    initCanvas() {
      const rt = this._rt();
      const seq = ++rt.initSeq;
      rt.palette = resolveScratchPalette(detectDarkTheme());
      wx.nextTick(() => {
        if (!this.data.visible || seq !== rt.initSeq) return;
        const q = this.createSelectorQuery();
        q.select('#kg-scratch-canvas')
          .fields({ node: true, size: true, rect: true })
          .exec((res) => {
            if (!this.data.visible || seq !== rt.initSeq) return;
            const item = res && res[0];
            if (!item || !item.node) return;
            const canvas = item.node as { width: number; height: number; getContext: (t: string) => Canvas2DLike | null };
            const ctx = canvas.getContext('2d');
            if (!ctx) return;
            const win = typeof wx.getWindowInfo === 'function' ? wx.getWindowInfo() : null;
            const dpr = Math.min((win && win.pixelRatio) || 2, 3);
            const w = item.width || (win && win.windowWidth) || 375;
            const h = item.height || (win && win.windowHeight) || 667;
            canvas.width = Math.round(w * dpr);
            canvas.height = Math.round(h * dpr);
            (ctx as unknown as { scale: (x: number, y: number) => void }).scale(dpr, dpr);
            rt.ctx = ctx;
            rt.width = w;
            rt.height = h;
            rt.rectLeft = item.left || 0;
            rt.rectTop = item.top || 0;
            this.redraw();
          });
      });
    },
    redraw() {
      this.syncStats();
      const rt = this._rt();
      if (!rt.ctx) return;
      rt.palette = resolveScratchPalette(detectDarkTheme());
      renderAllStrokes(rt.ctx, rt.width, rt.height, rt.store.getStrokes(this.data.questionKey), rt.palette);
    },
    pointFromTouch(e: WechatMiniprogram.TouchEvent): { x: number; y: number } | null {
      const rt = this._rt();
      const t = (e.touches && e.touches[0]) || (e.changedTouches && e.changedTouches[0]);
      if (!t) return null;
      const cx = t.clientX != null ? t.clientX : t.pageX;
      const cy = t.clientY != null ? t.clientY : t.pageY;
      return {
        x: Number((cx - rt.rectLeft).toFixed(1)),
        y: Number((cy - rt.rectTop).toFixed(1)),
      };
    },
    onTouchStart(e: WechatMiniprogram.TouchEvent) {
      if (this.data.passthrough) return;
      const rt = this._rt();
      if (!rt.ctx) return;
      const pt = this.pointFromTouch(e);
      if (!pt) return;
      rt.drawing = true;
      const isEraser = this.data.tool === 'eraser';
      rt.curStroke = {
        tool: this.data.tool,
        colorKey: this.data.colorKey,
        width: isEraser ? ERASER_WIDTH : SCRATCH_WIDTHS[this.data.strokeSize],
        points: [pt],
      };
      renderStroke(rt.ctx, rt.curStroke, rt.palette);
    },
    onTouchMove(e: WechatMiniprogram.TouchEvent) {
      const rt = this._rt();
      if (!rt.drawing || !rt.curStroke || !rt.ctx) return;
      const pt = this.pointFromTouch(e);
      if (!pt) return;
      const pts = rt.curStroke.points;
      const prev = pts[pts.length - 1];
      if (prev && Math.hypot(pt.x - prev.x, pt.y - prev.y) < 1.5) return;
      pts.push(pt);
      if (pts.length === 2) {
        renderStroke(rt.ctx, rt.curStroke, rt.palette);
      } else {
        renderStroke(
          rt.ctx,
          {
            tool: rt.curStroke.tool,
            colorKey: rt.curStroke.colorKey,
            width: rt.curStroke.width,
            points: pts.slice(-3),
          },
          rt.palette
        );
      }
    },
    onTouchEnd() {
      this.finishTouch();
    },
    finishTouch() {
      const rt = this._rt();
      if (!rt.drawing) return;
      rt.drawing = false;
      if (rt.curStroke && rt.curStroke.points.length) {
        rt.store.pushStroke(this.data.questionKey, rt.curStroke);
        this.schedulePersist();
      }
      rt.curStroke = null;
      this.redraw();
    },
    schedulePersist() {
      const rt = this._rt();
      if (rt.persistTimer) clearTimeout(rt.persistTimer);
      rt.persistTimer = setTimeout(() => {
        rt.persistTimer = null;
        savePersistedScratch(this.data.storageKey, rt.store.exportStrokes(20));
      }, 400);
    },
    flushPersist() {
      const rt = this._rt();
      if (!rt.persistTimer) return;
      clearTimeout(rt.persistTimer);
      rt.persistTimer = null;
      savePersistedScratch(this.data.storageKey, rt.store.exportStrokes(20));
    },
    syncStats() {
      const rt = this._rt();
      const key = String(this.data.questionKey || 'default');
      const count = rt.store.getStrokes(key).length;
      const canUndoNow = rt.store.canUndo(key);
      this.setData({ strokeCount: count, canUndoNow });
      this.triggerEvent('strokechange', { key, count, hasStrokes: count > 0 });
    },
    onSelectPen() {
      this.setData({ tool: 'pen', passthrough: false });
    },
    onSelectEraser() {
      this.setData({ tool: 'eraser', passthrough: false });
    },
    onPickColor(e: WechatMiniprogram.TouchEvent) {
      const k = String(e.currentTarget.dataset.key || 'brand') as ScratchColorKey;
      this.setData({ colorKey: k, tool: 'pen', passthrough: false });
    },
    onToggleSize() {
      const next: ScratchSize = this.data.strokeSize === 'thin' ? 'thick' : 'thin';
      this.setData({ strokeSize: next, tool: 'pen', passthrough: false });
    },
    onTogglePassthrough() {
      this.finishTouch();
      this.setData({ passthrough: !this.data.passthrough });
    },
    onUndo() {
      if (!this.data.canUndoNow) return;
      const rt = this._rt();
      rt.store.undo(this.data.questionKey);
      this.schedulePersist();
      this.redraw();
    },
    onClear() {
      if (this.data.strokeCount === 0) return;
      const rt = this._rt();
      rt.store.clear(this.data.questionKey);
      this.schedulePersist();
      this.redraw();
    },
    onClose() {
      this.finishTouch();
      this.triggerEvent('close');
    },
    hasStrokesFor(key: string): boolean {
      return this._rt().store.hasStrokes(key);
    },
    resetAll() {
      const rt = this._rt();
      if (rt.persistTimer) {
        clearTimeout(rt.persistTimer);
        rt.persistTimer = null;
      }
      rt.store.resetAll();
      clearPersistedScratch(this.data.storageKey);
      this.redraw();
    },
  },
});
