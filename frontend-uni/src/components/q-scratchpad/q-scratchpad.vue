<template>
  <!-- #ifdef H5 -->
  <view
    v-if="modelValue"
    class="qsp-layer"
    :class="{ 'is-pass': canvasPassthrough }"
    role="region"
    aria-label="透明叠加草稿本"
  >
    <view
      ref="host"
      class="qsp-host"
      :class="{ 'is-eraser': tool === 'eraser', 'is-pass': canvasPassthrough }"
    />

    <!-- 底部悬浮区：轻提示 + 工具条（不遮挡顶部计时栏与题干，窄屏自动两行居中不裁切） -->
    <view class="qsp-dock">
      <view v-if="!passthrough" class="qsp-badge" aria-live="polite">
        <l-icon :name="tool === 'highlighter' ? 'highlighter' : 'pen-line'" :size="14" tone="brand-text" />
        <text class="qsp-badge-t">{{ badgeText }}</text>
        <view
          v-if="inputMode === 'pen' || seenPen"
          class="qsp-wake-chip"
          :class="{ on: wakeOnPen }"
          role="button"
          :aria-label="wakeOnPen ? '关闭提笔即写' : '开启提笔即写'"
          :aria-pressed="wakeOnPen ? 'true' : 'false'"
          @click.stop="toggleWakeOnPen"
        >
          <text class="qsp-wake-t">提笔即写:{{ wakeOnPen ? '开' : '关' }}</text>
        </view>
      </view>

      <view class="qsp-bar" role="toolbar" aria-label="草稿本工具栏">
        <view class="qsp-group">
          <view
            class="qsp-btn"
            :class="{ on: !passthrough && tool === 'pen' }"
            role="button"
            aria-label="画笔"
            :aria-pressed="!passthrough && tool === 'pen' ? 'true' : 'false'"
            @click="selectPen"
          >
            <l-icon name="pen-line" :size="18" :tone="!passthrough && tool === 'pen' ? 'brand-text' : 'ink-2'" />
          </view>

          <view
            class="qsp-btn"
            :class="{ on: !passthrough && tool === 'highlighter' }"
            role="button"
            aria-label="荧光笔"
            :aria-pressed="!passthrough && tool === 'highlighter' ? 'true' : 'false'"
            @click="selectHighlighter"
          >
            <l-icon name="highlighter" :size="18" :tone="!passthrough && tool === 'highlighter' ? 'brand-text' : 'ink-2'" />
          </view>

          <view
            class="qsp-btn"
            :class="{ on: !passthrough && tool === 'eraser' }"
            role="button"
            aria-label="橡皮擦"
            :aria-pressed="!passthrough && tool === 'eraser' ? 'true' : 'false'"
            @click="selectEraser"
          >
            <l-icon name="eraser" :size="18" :tone="!passthrough && tool === 'eraser' ? 'brand-text' : 'ink-2'" />
          </view>

          <view class="qsp-sep" />

          <view class="qsp-colors" role="radiogroup" :aria-label="tool === 'highlighter' ? '荧光笔颜色' : '画笔颜色'">
            <view
              v-for="c in activeColorOpts"
              :key="c.key"
              class="qsp-swatch-hit"
              :class="{ on: (tool === 'pen' || tool === 'highlighter') && !passthrough && activeColorKey === c.key }"
              role="radio"
              :aria-label="c.label"
              :aria-checked="activeColorKey === c.key ? 'true' : 'false'"
              @click="pickColor(c.key)"
            >
              <view class="qsp-swatch" :class="'is-' + c.key" />
            </view>
          </view>

          <view
            v-if="tool === 'eraser'"
            class="qsp-chip"
            :class="{ on: eraserMode === 'stroke' }"
            role="button"
            :aria-label="eraserMode === 'stroke' ? '切换局部擦除' : '切换整笔擦除'"
            @click="toggleEraserMode"
          >
            <text class="qsp-chip-t">{{ eraserMode === 'stroke' ? '整笔' : '局部' }}</text>
          </view>
          <view
            v-else
            class="qsp-chip"
            :class="{ on: strokeSize === 'thick' }"
            role="button"
            :aria-label="strokeSize === 'thick' ? '切换细笔' : '切换粗笔'"
            @click="toggleSize"
          >
            <text class="qsp-chip-t">{{ strokeSize === 'thick' ? '粗' : '细' }}</text>
          </view>
        </view>

        <view class="qsp-sep qsp-sep-mid" />

        <view class="qsp-group">
          <view
            class="qsp-btn"
            :class="{ dis: !canUndoNow }"
            role="button"
            aria-label="撤销"
            :aria-disabled="!canUndoNow ? 'true' : 'false'"
            @click="undo"
          >
            <l-icon name="undo-2" :size="18" tone="ink-2" />
          </view>

          <view
            class="qsp-btn"
            :class="{ dis: strokeCount === 0 }"
            role="button"
            aria-label="清空本页草稿"
            :aria-disabled="strokeCount === 0 ? 'true' : 'false'"
            @click="clear"
          >
            <l-icon name="trash-2" :size="18" tone="ink-2" />
          </view>

          <view class="qsp-sep" />

          <view
            class="qsp-chip qsp-pen-chip"
            :class="{ on: inputMode === 'pen' }"
            role="button"
            :aria-label="inputMode === 'pen' ? '切换手笔同画' : '切换仅笔书写（防手掌误触）'"
            :aria-pressed="inputMode === 'pen' ? 'true' : 'false'"
            @click="toggleInputMode"
          >
            <text class="qsp-chip-t">{{ inputMode === 'pen' ? '仅笔' : '手笔' }}</text>
          </view>

          <view
            class="qsp-mode"
            :class="{ on: passthrough }"
            role="button"
            :aria-label="passthrough ? '继续勾画' : '穿透答题'"
            :aria-pressed="passthrough ? 'true' : 'false'"
            @click="togglePassthrough"
          >
            <l-icon :name="passthrough ? 'pen-line' : 'hand'" :size="16" :tone="passthrough ? 'on-brand' : 'ink-2'" />
            <text class="qsp-mode-t">{{ passthrough ? '继续勾画' : '穿透答题' }}</text>
          </view>

          <view
            class="qsp-btn qsp-close"
            role="button"
            aria-label="收起草稿本"
            @click="close"
          >
            <l-icon name="x" :size="18" tone="ink-2" />
          </view>
        </view>
      </view>
    </view>
  </view>
  <!-- #endif -->
</template>

<script>
import {
  SCRATCH_WIDTHS,
  ERASER_WIDTH,
  createScratchStore,
  resolveInkColor,
  renderStroke,
  renderAllStrokes,
  loadPersistedScratch,
  savePersistedScratch,
  clearPersistedScratch,
} from '../../utils/scratchpad.js';
import {
  HIGHLIGHTER_WIDTHS,
  extractCoalescedEvents,
  smoothPressure,
  highlighterWidth,
  resolveMainAnchorOrigin,
  resolveAsideAnchorOrigin,
  toAnchorPoint,
  hitTestStroke,
} from '../../utils/scratchpad-ink.js';
import {
  SCRATCH_PREF_KEYS,
  isExcludedTarget,
  resolveInitialInputMode,
  shouldAcceptPointerDown,
  shouldPreventTouchScroll,
  readScratchPrefs,
  writeScratchPref,
} from '../../utils/scratchpad-input.js';

const PEN_COLOR_OPTS = [
  { key: 'brand', label: '蓝色画笔' },
  { key: 'bad', label: '红色画笔' },
  { key: 'ink', label: '深色画笔' },
];

const HL_COLOR_OPTS = [
  { key: 'warn', label: '荧光黄' },
  { key: 'brand', label: '荧光蓝' },
  { key: 'bad', label: '荧光粉' },
];

export default {
  name: 'QScratchpad',
  props: {
    modelValue: { type: Boolean, default: false },
    questionKey: { type: [String, Number], default: 'default' },
    storageKey: { type: String, default: 'kgScratchpad' },
    blocked: { type: Boolean, default: false },
    anchorSelector: { type: String, default: '.kg-q' },
    asideAnchorSelector: { type: String, default: '.side-mat-body, .side-mat' },
  },
  emits: ['update:modelValue', 'stroke-change'],
  data() {
    const prefs = readScratchPrefs();
    return {
      tool: 'pen',
      penColorKey: 'brand',
      hlColorKey: 'warn',
      strokeSize: 'thin',
      eraserMode: 'stroke',
      inputMode: resolveInitialInputMode(prefs),
      seenPen: prefs.seenPen,
      wakeOnPen: prefs.wakeOnPen,
      passthrough: false,
      strokeCount: 0,
      canUndoNow: false,
    };
  },
  computed: {
    activeColorOpts() {
      return this.tool === 'highlighter' ? HL_COLOR_OPTS : PEN_COLOR_OPTS;
    },
    activeColorKey() {
      return this.tool === 'highlighter' ? this.hlColorKey : this.penColorKey;
    },
    canvasPassthrough() {
      return this.passthrough || this.inputMode === 'pen' || this.blocked;
    },
    badgeText() {
      if (this.inputMode === 'pen') return '仅笔书写 · 手指直接点选项与滚动';
      return '草稿模式 · 直接勾画，点「穿透答题」选答案';
    },
  },
  created() {
    this._store = createScratchStore(80, 120);
    const saved = loadPersistedScratch(this.storageKey);
    if (saved) this._store.importStrokes(saved);
    this._persistTimer = null;
    this._drawing = false;
    this._activePointerId = null;
    this._activePenDown = false;
    this._tempEraser = false;
    this._curStroke = null;
    this._strokeKey = null;
    this._strokeStartTs = 0;
    this._lastPressure = 0.5;
    this._erasedInDrag = [];
    this._erasedInDragSet = new Set();
    this._hoverPt = null;
    this._lastPenUpAt = 0;
    this._lastPenUpPt = null;
    this._canvas = null;
    this._ctx = null;
    this._backingCanvas = null;
    this._backingCtx = null;
    this._w = 0;
    this._h = 0;
    this._dpr = 1;
    this._palette = null;
    this._anchors = null;
    this._rafId = 0;
    this._needBacking = false;
    this._ro = null;
  },
  watch: {
    modelValue(open) {
      // #ifdef H5
      if (open) {
        this.passthrough = false;
        this.$nextTick(() => {
          this.mountCanvas();
          this.bindOpenListeners();
        });
      } else {
        this.finishPointer();
        this._hoverPt = null;
        this.unmountCanvas();
        this.unbindOpenListeners();
      }
      // #endif
    },
    questionKey(newKey, oldKey) {
      // #ifdef H5
      this.finishPointer(oldKey);
      this._hoverPt = null;
      this.syncStats();
      if (this.modelValue) {
        this.$nextTick(() => {
          this.observeAnchors();
          this.redraw();
        });
      }
      // #endif
    },
    canvasPassthrough() {
      // #ifdef H5
      this.syncCanvasInteractive();
      // #endif
    },
    blocked(b) {
      // #ifdef H5
      if (b) {
        this.cancelPointer();
        this._hoverPt = null;
        this.scheduleFrame(false);
      }
      // #endif
    },
  },
  mounted() {
    // #ifdef H5
    this.syncStats();
    this.bindGlobalListeners();
    if (this.modelValue) {
      this.$nextTick(() => {
        this.mountCanvas();
        this.bindOpenListeners();
      });
    }
    // #endif
  },
  beforeUnmount() {
    // #ifdef H5
    this.cancelPointer();
    this.flushPersist();
    this.cancelRaf();
    this.unmountCanvas();
    this.unbindOpenListeners();
    this.unbindGlobalListeners();
    // #endif
  },
  methods: {
    // #ifdef H5
    hostEl() {
      const ref = this.$refs.host;
      if (!ref) return null;
      return ref.$el || ref;
    },
    isDarkTheme() {
      if (typeof document === 'undefined' || !document.documentElement) return false;
      return document.documentElement.classList.contains('theme-dark');
    },
    readPalette() {
      if (typeof window === 'undefined' || typeof document === 'undefined') return null;
      const cs = window.getComputedStyle(document.documentElement);
      const read = (v, fb) => (cs.getPropertyValue(v) || '').trim() || fb;
      return {
        brand: read('--brand', '#2e5bff'),
        bad: read('--bad', '#dc2626'),
        ink: read('--ink', '#17181c'),
        warn: read('--warn', '#d97706'),
        muted: read('--ink-3', '#6b7280'),
      };
    },
    pageRoot() {
      if (typeof document === 'undefined') return null;
      const node = this.hostEl() || (this.$el && (this.$el.nodeType === 1 ? this.$el : this.$el.parentElement));
      if (node && typeof node.closest === 'function') {
        const pg = node.closest('uni-page') || node.closest('.page');
        if (pg) return pg;
      }
      return document;
    },
    isPageActive() {
      const root = this.pageRoot();
      if (!root || typeof document === 'undefined' || root === document) return true;
      return typeof root.getClientRects === 'function' ? root.getClientRects().length > 0 : true;
    },
    findMainAnchorEl() {
      const root = this.pageRoot();
      if (!root || typeof root.querySelector !== 'function') return null;
      return (
        root.querySelector(this.anchorSelector) ||
        root.querySelector('.kg-two') ||
        (root !== document && root.classList && root.classList.contains('page') ? root : root.querySelector('.page')) ||
        document.documentElement
      );
    },
    findAsideAnchorEl() {
      const root = this.pageRoot();
      if (!root || typeof root.querySelector !== 'function' || !this.asideAnchorSelector) return null;
      return root.querySelector(this.asideAnchorSelector);
    },
    readAnchors() {
      if (typeof window === 'undefined') return { main: { originX: 0, originY: 0, clipRect: null }, aside: null };
      const mainEl = this.findMainAnchorEl();
      const asideEl = this.findAsideAnchorEl();
      return {
        main: resolveMainAnchorOrigin(mainEl, window),
        aside: resolveAsideAnchorOrigin(asideEl),
      };
    },
    pickStrokeAnchor(target, clientX, clientY) {
      if (!this._anchors || !this._anchors.aside || !this.asideAnchorSelector) return 'main';
      const clip = this._anchors.aside.clipRect;
      if (
        clip &&
        typeof clientX === 'number' &&
        typeof clientY === 'number' &&
        clientX >= clip.x &&
        clientX <= clip.x + clip.w &&
        clientY >= clip.y &&
        clientY <= clip.y + clip.h
      ) {
        return 'aside';
      }
      if (!target) return 'main';
      const el = target.nodeType === 3 ? target.parentElement : target;
      if (el && typeof el.closest === 'function' && el.closest(this.asideAnchorSelector)) {
        return 'aside';
      }
      return 'main';
    },
    mountCanvas() {
      const host = this.hostEl();
      if (!host || typeof document === 'undefined') return;
      if (!this._canvas) {
        const cv = document.createElement('canvas');
        cv.setAttribute('data-scratchpad-canvas', '1');
        cv.style.cssText = 'display:block;width:100%;height:100%;touch-action:none;user-select:none;-webkit-user-select:none;background:transparent;';
        this._canvas = cv;
      }
      if (!this._backingCanvas) {
        this._backingCanvas = document.createElement('canvas');
      }
      if (this._canvas.parentNode !== host) {
        host.innerHTML = '';
        host.appendChild(this._canvas);
      }
      this.syncCanvasInteractive();
      this.resizeCanvas();
      this.observeAnchors();
    },
    unmountCanvas() {
      this.disconnectAnchors();
      if (this._canvas && this._canvas.parentNode) {
        this._canvas.parentNode.removeChild(this._canvas);
      }
      this._canvas = null;
      this._ctx = null;
      this._backingCanvas = null;
      this._backingCtx = null;
    },
    syncCanvasInteractive() {
      if (!this._canvas) return;
      this._canvas.style.pointerEvents = this.canvasPassthrough ? 'none' : 'auto';
    },
    resizeCanvas() {
      const cv = this._canvas;
      if (!cv || typeof window === 'undefined') return;
      const w = window.innerWidth || document.documentElement.clientWidth || 375;
      const h = window.innerHeight || document.documentElement.clientHeight || 667;
      const dpr = Math.min(window.devicePixelRatio || 1, 3);
      cv.width = Math.round(w * dpr);
      cv.height = Math.round(h * dpr);
      cv.style.width = w + 'px';
      cv.style.height = h + 'px';
      const ctx = cv.getContext('2d');
      if (!ctx) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      this._ctx = ctx;

      if (this._backingCanvas) {
        this._backingCanvas.width = cv.width;
        this._backingCanvas.height = cv.height;
        const bctx = this._backingCanvas.getContext('2d');
        if (bctx) {
          bctx.setTransform(dpr, 0, 0, dpr, 0, 0);
          this._backingCtx = bctx;
        }
      }

      this._w = w;
      this._h = h;
      this._dpr = dpr;
      this._palette = this.readPalette();
      this._anchors = this.readAnchors();
      this.redraw();
    },
    observeAnchors() {
      this.disconnectAnchors();
      if (typeof window === 'undefined' || typeof window.ResizeObserver !== 'function') return;
      this._ro = new window.ResizeObserver(() => {
        if (this.modelValue) this.scheduleFrame(true);
      });
      const mainEl = this.findMainAnchorEl();
      const asideEl = this.findAsideAnchorEl();
      if (mainEl) {
        this._ro.observe(mainEl);
        const mainWrap = mainEl.closest && (mainEl.closest('.kg-two__main') || mainEl.closest('.page'));
        if (mainWrap && mainWrap !== mainEl) this._ro.observe(mainWrap);
      }
      if (asideEl) this._ro.observe(asideEl);
    },
    disconnectAnchors() {
      if (this._ro) {
        this._ro.disconnect();
        this._ro = null;
      }
    },
    rebuildBacking() {
      if (!this._backingCtx) return;
      this._palette = this.readPalette();
      this._anchors = this.readAnchors();
      const all = this._store.getStrokes(this.questionKey);
      const visible = this._erasedInDragSet.size
        ? all.filter((s) => s && !this._erasedInDragSet.has(s.id))
        : all;
      renderAllStrokes(this._backingCtx, this._w, this._h, visible, this._palette, {
        anchors: this._anchors,
        isDark: this.isDarkTheme(),
      });
    },
    drawHoverCursor(ctx) {
      if (!ctx || !this._hoverPt || this._drawing || this.passthrough || this.blocked) return;
      const pt = this._hoverPt;
      const activeTool = this._tempEraser ? 'eraser' : this.tool;
      const r = activeTool === 'eraser'
        ? Math.max(8, ERASER_WIDTH * 0.45)
        : activeTool === 'highlighter'
          ? Math.max(6, HIGHLIGHTER_WIDTHS[this.strokeSize] / 2)
          : Math.max(3, SCRATCH_WIDTHS[this.strokeSize]);
      const col = activeTool === 'eraser'
        ? (this._palette && this._palette.muted) || '#6b7280'
        : resolveInkColor(this.activeColorKey, this._palette);
      ctx.save();
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, r, 0, Math.PI * 2);
      ctx.strokeStyle = col;
      ctx.lineWidth = 1.5;
      ctx.globalAlpha = activeTool === 'highlighter' ? 0.55 : 0.75;
      ctx.stroke();
      ctx.restore();
    },
    presentFrame() {
      if (!this._ctx) return;
      this._ctx.clearRect(0, 0, this._w, this._h);
      if (this._backingCanvas) {
        this._ctx.drawImage(this._backingCanvas, 0, 0, this._w, this._h);
      }
      if (this._curStroke) {
        renderStroke(this._ctx, this._curStroke, this._palette, {
          anchors: this._anchors,
          isDark: this.isDarkTheme(),
        });
      }
      if (this._hoverPt && !this._drawing) {
        this.drawHoverCursor(this._ctx);
      }
    },
    scheduleFrame(rebuildBacking = false) {
      if (rebuildBacking) this._needBacking = true;
      if (this._rafId || typeof window === 'undefined') return;
      const raf = window.requestAnimationFrame || ((cb) => setTimeout(cb, 16));
      this._rafId = raf(() => {
        this._rafId = 0;
        if (!this.modelValue || !this._ctx) return;
        if (this._needBacking) {
          this._needBacking = false;
          this.rebuildBacking();
        }
        this.presentFrame();
      });
    },
    cancelRaf() {
      if (this._rafId && typeof window !== 'undefined' && typeof window.cancelAnimationFrame === 'function') {
        window.cancelAnimationFrame(this._rafId);
      }
      this._rafId = 0;
      this._needBacking = false;
    },
    redraw() {
      this.syncStats();
      if (!this._ctx) return;
      this.rebuildBacking();
      this.presentFrame();
    },
    bindGlobalListeners() {
      if (typeof window === 'undefined' || this._globalBound) return;
      this._globalBound = true;
      this._onWinDown = (e) => this.onWindowPointerDown(e);
      this._onWinMove = (e) => this.onWindowPointerMove(e);
      this._onWinUp = (e) => this.onWindowPointerUp(e);
      this._onWinCancel = (e) => this.onWindowPointerCancel(e);
      this._onTouchGuard = (e) => this.onTouchGuard(e);
      this._onWinClick = (e) => this.onWindowClickGuard(e);
      this._onWinBlur = () => this.cancelPointer();
      this._onVisChange = () => {
        if (typeof document !== 'undefined' && document.hidden) this.cancelPointer();
      };
      this._onDocLeave = () => {
        if (this._hoverPt) {
          this._hoverPt = null;
          this.scheduleFrame(false);
        }
      };
      window.addEventListener('pointerdown', this._onWinDown, { passive: false, capture: true });
      window.addEventListener('pointermove', this._onWinMove, { passive: false, capture: true });
      window.addEventListener('pointerup', this._onWinUp, true);
      window.addEventListener('pointercancel', this._onWinCancel, true);
      window.addEventListener('touchstart', this._onTouchGuard, { passive: false, capture: true });
      window.addEventListener('touchmove', this._onTouchGuard, { passive: false, capture: true });
      window.addEventListener('click', this._onWinClick, true);
      window.addEventListener('blur', this._onWinBlur);
      if (typeof document !== 'undefined') {
        document.addEventListener('pointerleave', this._onDocLeave);
        document.addEventListener('visibilitychange', this._onVisChange);
      }
    },
    unbindGlobalListeners() {
      if (typeof window === 'undefined' || !this._globalBound) return;
      this._globalBound = false;
      window.removeEventListener('pointerdown', this._onWinDown, true);
      window.removeEventListener('pointermove', this._onWinMove, true);
      window.removeEventListener('pointerup', this._onWinUp, true);
      window.removeEventListener('pointercancel', this._onWinCancel, true);
      window.removeEventListener('touchstart', this._onTouchGuard, true);
      window.removeEventListener('touchmove', this._onTouchGuard, true);
      window.removeEventListener('click', this._onWinClick, true);
      window.removeEventListener('blur', this._onWinBlur);
      if (typeof document !== 'undefined') {
        if (this._onDocLeave) document.removeEventListener('pointerleave', this._onDocLeave);
        if (this._onVisChange) document.removeEventListener('visibilitychange', this._onVisChange);
      }
    },
    bindOpenListeners() {
      if (typeof window === 'undefined' || this._openBound) return;
      this._openBound = true;
      this._onResize = () => {
        if (this.modelValue) this.resizeCanvas();
      };
      this._onScroll = () => {
        if (this.modelValue) this.scheduleFrame(true);
      };
      this._onEsc = (e) => {
        if (e.key === 'Escape' && this.modelValue && !this.blocked && !e.defaultPrevented) {
          e.preventDefault();
          e.stopPropagation();
          this.close();
        }
      };
      window.addEventListener('resize', this._onResize);
      window.addEventListener('scroll', this._onScroll, { passive: true, capture: true });
      window.addEventListener('keydown', this._onEsc, true);
    },
    unbindOpenListeners() {
      if (typeof window === 'undefined' || !this._openBound) return;
      this._openBound = false;
      window.removeEventListener('resize', this._onResize);
      window.removeEventListener('scroll', this._onScroll, true);
      window.removeEventListener('keydown', this._onEsc, true);
    },
    markSeenPen() {
      if (!this.seenPen) {
        this.seenPen = true;
        writeScratchPref(null, SCRATCH_PREF_KEYS.seenPen, '1');
      }
    },
    onTouchGuard(e) {
      if (!e) return;
      const lock = shouldPreventTouchScroll({
        touches: e.touches,
        changedTouches: e.changedTouches,
        target: e.target,
        open: this.modelValue,
        passthrough: this.passthrough,
        inputMode: this.inputMode,
        wakeOnPen: this.wakeOnPen,
        blocked: this.blocked || !this.isPageActive(),
        activePenDown: this._activePenDown,
      });
      if (lock) {
        if (typeof e.preventDefault === 'function') e.preventDefault();
        if (typeof e.stopPropagation === 'function') e.stopPropagation();
      }
    },
    onWindowClickGuard(e) {
      if (!e || !this._lastPenUpAt || isExcludedTarget(e.target)) return;
      if (e.pointerType === 'touch' || e.pointerType === 'mouse') return;
      const dt = Date.now() - this._lastPenUpAt;
      const maxDt = e.pointerType === 'pen' ? 350 : 180;
      if (dt > maxDt) return;
      if (this._lastPenUpPt && typeof e.clientX === 'number' && typeof e.clientY === 'number') {
        if (Math.hypot(e.clientX - this._lastPenUpPt.x, e.clientY - this._lastPenUpPt.y) > 28) return;
      }
      this._lastPenUpAt = 0;
      if (typeof e.preventDefault === 'function') e.preventDefault();
      if (typeof e.stopPropagation === 'function') e.stopPropagation();
    },
    onWindowPointerDown(e) {
      if (!e || this._drawing || this._pendingWakeDown) return;
      const dec = shouldAcceptPointerDown({
        pointerType: e.pointerType,
        button: e.button,
        buttons: e.buttons,
        target: e.target,
        open: this.modelValue,
        passthrough: this.passthrough,
        inputMode: this.inputMode,
        wakeOnPen: this.wakeOnPen,
        blocked: this.blocked || !this.isPageActive(),
      });
      if (!dec.accept) return;

      if (e.pointerType === 'pen') this.markSeenPen();
      if (typeof e.preventDefault === 'function') e.preventDefault();
      if (dec.wake || this.inputMode === 'pen') {
        if (typeof e.stopPropagation === 'function') e.stopPropagation();
      }

      if (dec.wake) {
        this.inputMode = 'pen';
        this.passthrough = false;
        this.$emit('update:modelValue', true);
        // 同步起笔：等待 DOM 宿主挂载后立即补绘，或直接进入状态收集后续点
        this._pendingWakeDown = {
          pointerId: e.pointerId != null ? e.pointerId : null,
          tempEraser: dec.tempEraser,
          target: e.target || null,
          downEvent: {
            clientX: e.clientX || 0,
            clientY: e.clientY || 0,
            pressure: typeof e.pressure === 'number' ? e.pressure : 0.5,
            tiltX: typeof e.tiltX === 'number' ? e.tiltX : 0,
            tiltY: typeof e.tiltY === 'number' ? e.tiltY : 0,
            pointerType: e.pointerType || 'pen',
            pointerId: e.pointerId,
            timeStamp: typeof e.timeStamp === 'number' ? e.timeStamp : Date.now(),
          },
          moves: [],
          finished: false,
          cancelled: false,
        };
        this._activePenDown = true;
        this._activePointerId = this._pendingWakeDown.pointerId;
        this.$nextTick(() => {
          const buf = this._pendingWakeDown;
          this._pendingWakeDown = null;
          if (buf) this.adoptWakeStroke(buf);
        });
        return;
      }

      if (!this._ctx) this.mountCanvas();
      if (!this._ctx) return;
      this.beginStroke(e, { target: e.target, tempEraser: dec.tempEraser });
    },
    adoptWakeStroke(buf) {
      if (!buf || !buf.downEvent) return;
      if (this.blocked || buf.cancelled || !this.isPageActive()) {
        this._activePenDown = false;
        this._activePointerId = null;
        return;
      }
      this.markSeenPen();
      this.inputMode = 'pen';
      this.passthrough = false;
      if (!this._ctx) {
        this.mountCanvas();
        this.bindOpenListeners();
      }
      if (!this._ctx) {
        this._activePenDown = false;
        this._activePointerId = null;
        return;
      }
      if (buf.upAt) {
        this._lastPenUpAt = buf.upAt;
        this._lastPenUpPt = buf.upPt || null;
      }
      this.beginStroke(buf.downEvent, { target: buf.target, tempEraser: !!buf.tempEraser });
      const moves = Array.isArray(buf.moves) ? buf.moves : [];
      for (let i = 0; i < moves.length; i++) {
        this.appendMoveSample(moves[i]);
      }
      if (buf.finished) {
        this.finishPointer();
      } else {
        this.scheduleFrame(false);
      }
    },
    beginStroke(e, { target = null, tempEraser = false } = {}) {
      this._drawing = true;
      this._strokeKey = this.questionKey;
      this._activePointerId = e.pointerId != null ? e.pointerId : null;
      this._activePenDown = e.pointerType === 'pen';
      this._tempEraser = !!tempEraser;
      this._hoverPt = null;
      this._anchors = this.readAnchors();
      this._palette = this.readPalette();
      this._strokeStartTs = typeof e.timeStamp === 'number' ? e.timeStamp : Date.now();
      this._lastPressure = typeof e.pressure === 'number' && e.pressure > 0 ? e.pressure : 0.5;
      this._erasedInDrag = [];
      this._erasedInDragSet.clear();

      const activeTool = this._tempEraser ? 'eraser' : this.tool;
      if (activeTool === 'eraser' && this.eraserMode === 'stroke') {
        this._curStroke = null;
        this.eraseAtViewportPoint(e.clientX || 0, e.clientY || 0);
        return;
      }

      const anchorKey = this.pickStrokeAnchor(target || e.target, e.clientX || 0, e.clientY || 0);
      const pt = toAnchorPoint(e.clientX || 0, e.clientY || 0, anchorKey, this._anchors);
      const width = activeTool === 'eraser'
        ? ERASER_WIDTH
        : activeTool === 'highlighter'
          ? highlighterWidth(HIGHLIGHTER_WIDTHS[this.strokeSize], e.tiltX, e.tiltY, e.pointerType)
          : SCRATCH_WIDTHS[this.strokeSize];

      this._curStroke = {
        tool: activeTool,
        colorKey: activeTool === 'highlighter' ? this.hlColorKey : this.penColorKey,
        width,
        pointerType: e.pointerType || 'mouse',
        space: 'anchor',
        anchor: anchorKey,
        points: [{ x: pt.x, y: pt.y, p: this._lastPressure, t: 0 }],
      };
      this.scheduleFrame(false);
    },
    eraseAtViewportPoint(vx, vy) {
      const all = this._store.getStrokes(this.questionKey);
      const radius = ERASER_WIDTH * 0.65;
      let hitAny = false;
      for (let i = 0; i < all.length; i++) {
        const s = all[i];
        if (!s || this._erasedInDragSet.has(s.id)) continue;
        if (hitTestStroke(s, { x: vx, y: vy }, radius, this._anchors)) {
          this._erasedInDrag.push(s.id);
          this._erasedInDragSet.add(s.id);
          hitAny = true;
        }
      }
      if (hitAny) this.scheduleFrame(true);
    },
    appendMoveSample(sample) {
      const activeTool = this._tempEraser ? 'eraser' : this.tool;
      if (activeTool === 'eraser' && this.eraserMode === 'stroke') {
        this.eraseAtViewportPoint(sample.clientX || 0, sample.clientY || 0);
        return;
      }
      if (!this._curStroke) return;
      const pt = toAnchorPoint(sample.clientX || 0, sample.clientY || 0, this._curStroke.anchor || 'main', this._anchors);
      const pts = this._curStroke.points;
      const prev = pts[pts.length - 1];
      if (prev && Math.hypot(pt.x - prev.x, pt.y - prev.y) < 1.2) return;
      const rawP = typeof sample.pressure === 'number' && sample.pressure > 0 ? sample.pressure : this._lastPressure;
      this._lastPressure = smoothPressure(this._lastPressure, rawP);
      const ts = typeof sample.timeStamp === 'number' ? sample.timeStamp : Date.now();
      const dt = Math.max(0, Math.round(ts - this._strokeStartTs));
      pts.push({ x: pt.x, y: pt.y, p: this._lastPressure, t: dt });
      if (this._curStroke.tool === 'highlighter' && sample.pointerType === 'pen') {
        const nextW = highlighterWidth(HIGHLIGHTER_WIDTHS[this.strokeSize], sample.tiltX, sample.tiltY, 'pen');
        if (nextW > this._curStroke.width) this._curStroke.width = nextW;
      }
    },
    onWindowPointerMove(e) {
      if (!e) return;
      // 预唤醒等待挂载期间，缓冲首笔移动点
      if (this._pendingWakeDown) {
        if (this._activePointerId != null && e.pointerId != null && e.pointerId !== this._activePointerId) return;
        if (typeof e.preventDefault === 'function') e.preventDefault();
        const samples = extractCoalescedEvents(e);
        for (let i = 0; i < samples.length; i++) {
          const s = samples[i];
          this._pendingWakeDown.moves.push({
            clientX: s.clientX || 0,
            clientY: s.clientY || 0,
            pressure: typeof s.pressure === 'number' ? s.pressure : 0.5,
            tiltX: typeof s.tiltX === 'number' ? s.tiltX : 0,
            tiltY: typeof s.tiltY === 'number' ? s.tiltY : 0,
            pointerType: s.pointerType || 'pen',
            timeStamp: typeof s.timeStamp === 'number' ? s.timeStamp : Date.now(),
          });
        }
        return;
      }

      if (!this._drawing) {
        // M2+ iPad / Surface 笔尖悬停预览圆环
        if (this.modelValue && !this.passthrough && !this.blocked && this.isPageActive() && e.pointerType === 'pen' && !e.buttons) {
          if (isExcludedTarget(e.target)) {
            if (this._hoverPt) {
              this._hoverPt = null;
              this.scheduleFrame(false);
            }
          } else {
            this._hoverPt = { x: e.clientX || 0, y: e.clientY || 0 };
            this.scheduleFrame(false);
          }
        }
        return;
      }

      if (this._activePointerId != null && e.pointerId != null && e.pointerId !== this._activePointerId) return;
      if (
        (e.pointerType === 'mouse' && e.buttons === 0) ||
        (e.pointerType === 'pen' && e.buttons === 0 && !(e.pressure > 0))
      ) {
        this.finishPointer();
        return;
      }
      if (typeof e.preventDefault === 'function') e.preventDefault();
      const samples = extractCoalescedEvents(e);
      for (let i = 0; i < samples.length; i++) {
        this.appendMoveSample(samples[i]);
      }
      this.scheduleFrame(false);
    },
    onWindowPointerUp(e) {
      if (this._pendingWakeDown) {
        if (e && this._activePointerId != null && e.pointerId != null && e.pointerId !== this._activePointerId) return;
        this._pendingWakeDown.finished = true;
        this._activePenDown = false;
        if (e) {
          const now = Date.now();
          const pt = { x: e.clientX || 0, y: e.clientY || 0 };
          this._pendingWakeDown.upAt = now;
          this._pendingWakeDown.upPt = pt;
          this._lastPenUpAt = now;
          this._lastPenUpPt = pt;
        }
        return;
      }
      if (!this._drawing) return;
      if (e && this._activePointerId != null && e.pointerId != null && e.pointerId !== this._activePointerId) return;
      if (this._activePenDown && e) {
        this._lastPenUpAt = Date.now();
        this._lastPenUpPt = { x: e.clientX || 0, y: e.clientY || 0 };
      }
      this.finishPointer();
    },
    onWindowPointerCancel(e) {
      if (this._pendingWakeDown) {
        if (e && this._activePointerId != null && e.pointerId != null && e.pointerId !== this._activePointerId) return;
        this._pendingWakeDown.finished = true;
        this._pendingWakeDown.cancelled = true;
        this._activePenDown = false;
        return;
      }
      if (!this._drawing) return;
      if (e && this._activePointerId != null && e.pointerId != null && e.pointerId !== this._activePointerId) return;
      this.cancelPointer();
    },
    cancelPointer() {
      this._pendingWakeDown = null;
      this._drawing = false;
      this._strokeKey = null;
      this._activePointerId = null;
      this._activePenDown = false;
      this._tempEraser = false;
      this._curStroke = null;
      if (this._erasedInDrag.length) {
        this._erasedInDrag = [];
        this._erasedInDragSet.clear();
        this.scheduleFrame(true);
      } else {
        this.scheduleFrame(false);
      }
    },
    finishPointer(targetKey) {
      if (!this._drawing && !this._activePenDown && !this._tempEraser && !this._pendingWakeDown) return;
      const commitKey = targetKey != null ? targetKey : (this._strokeKey != null ? this._strokeKey : this.questionKey);
      const wasErasing = this._erasedInDrag.length > 0;
      const erasedIds = wasErasing ? this._erasedInDrag.slice() : null;
      const stroke = this._curStroke;

      this._pendingWakeDown = null;
      this._drawing = false;
      this._strokeKey = null;
      this._activePointerId = null;
      this._activePenDown = false;
      this._tempEraser = false;
      this._curStroke = null;
      this._erasedInDrag = [];
      this._erasedInDragSet.clear();

      if (erasedIds && erasedIds.length) {
        this._store.eraseStrokes(commitKey, erasedIds);
        this.schedulePersist();
      } else if (stroke && stroke.points.length) {
        this._store.pushStroke(commitKey, stroke);
        this.schedulePersist();
      }
      this.redraw();
    },
    // #endif
    schedulePersist() {
      if (this._persistTimer) clearTimeout(this._persistTimer);
      this._persistTimer = setTimeout(() => {
        this._persistTimer = null;
        savePersistedScratch(this.storageKey, this._store.exportStrokes(20));
      }, 400);
    },
    flushPersist() {
      if (!this._persistTimer) return;
      clearTimeout(this._persistTimer);
      this._persistTimer = null;
      savePersistedScratch(this.storageKey, this._store.exportStrokes(20));
    },
    syncStats() {
      const strokes = this._store.getStrokes(this.questionKey);
      this.strokeCount = strokes.length;
      this.canUndoNow = this._store.canUndo(this.questionKey);
      this.$emit('stroke-change', {
        key: String(this.questionKey),
        count: this.strokeCount,
        hasStrokes: this.strokeCount > 0,
      });
    },
    selectPen() {
      this.tool = 'pen';
      this.passthrough = false;
    },
    selectHighlighter() {
      this.tool = 'highlighter';
      this.passthrough = false;
    },
    selectEraser() {
      this.tool = 'eraser';
      this.passthrough = false;
    },
    pickColor(k) {
      if (this.tool === 'highlighter') {
        this.hlColorKey = k;
      } else {
        this.penColorKey = k;
        this.tool = 'pen';
      }
      this.passthrough = false;
    },
    toggleSize() {
      this.strokeSize = this.strokeSize === 'thin' ? 'thick' : 'thin';
      if (this.tool === 'eraser') this.tool = 'pen';
      this.passthrough = false;
    },
    toggleEraserMode() {
      this.eraserMode = this.eraserMode === 'stroke' ? 'pixel' : 'stroke';
      this.tool = 'eraser';
      this.passthrough = false;
    },
    toggleInputMode() {
      this.inputMode = this.inputMode === 'pen' ? 'all' : 'pen';
      writeScratchPref(null, SCRATCH_PREF_KEYS.inputMode, this.inputMode);
      this.passthrough = false;
    },
    toggleWakeOnPen() {
      this.wakeOnPen = !this.wakeOnPen;
      writeScratchPref(null, SCRATCH_PREF_KEYS.wakePen, this.wakeOnPen ? '1' : '0');
    },
    togglePassthrough() {
      this.passthrough = !this.passthrough;
    },
    undo() {
      if (!this.canUndoNow) return;
      this._store.undo(this.questionKey);
      this.schedulePersist();
      // #ifdef H5
      this.redraw();
      // #endif
    },
    clear() {
      if (this.strokeCount === 0) return;
      this._store.clear(this.questionKey);
      this.schedulePersist();
      // #ifdef H5
      this.redraw();
      // #endif
    },
    close() {
      this.$emit('update:modelValue', false);
    },
    hasStrokesFor(key) {
      return this._store.hasStrokes(key);
    },
    resetAll() {
      if (this._persistTimer) {
        clearTimeout(this._persistTimer);
        this._persistTimer = null;
      }
      this._store.resetAll();
      clearPersistedScratch(this.storageKey);
      // #ifdef H5
      this.redraw();
      // #endif
    },
  },
};
</script>

<style scoped>
/* #ifdef H5 */
.qsp-layer {
  position: fixed;
  inset: 0;
  z-index: var(--z-overlay);
  pointer-events: auto;
  background: transparent;
}
.qsp-layer.is-pass {
  pointer-events: none;
}
.qsp-host {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  background: transparent;
  cursor: crosshair;
}
.qsp-host.is-eraser {
  cursor: cell;
}
.qsp-host.is-pass {
  pointer-events: none;
  cursor: default;
}

.qsp-dock {
  position: fixed;
  left: 50%;
  bottom: calc(var(--bar-h) + var(--sp-16) + env(safe-area-inset-bottom, 0px));
  transform: translateX(-50%);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--sp-8);
  max-width: calc(100vw - var(--sp-16));
  pointer-events: none;
  animation: kg-fade-in var(--dur-fast) var(--ease-decel) both;
}

.qsp-badge {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-8);
  max-width: 100%;
  padding: var(--sp-4) var(--sp-12);
  border-radius: var(--r-full);
  background: var(--card);
  border: 1px solid var(--line);
  box-shadow: var(--sh-1); /* kg-allow */
  pointer-events: auto;
}
.qsp-badge-t {
  font-size: var(--fs-caption);
  color: var(--ink-2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.qsp-wake-chip {
  height: 22px;
  padding: 0 var(--sp-8);
  border-radius: var(--r-full);
  background: var(--fill);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  cursor: pointer;
  transition: background-color var(--dur-fast) var(--ease-standard);
}
.qsp-wake-chip.on {
  background: var(--brand-soft);
}
.qsp-wake-t {
  font-size: var(--fs-caption);
  font-weight: 600;
  color: var(--ink-3);
  white-space: nowrap;
}
.qsp-wake-chip.on .qsp-wake-t {
  color: var(--brand-text);
}

.qsp-bar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--sp-4);
  max-width: 100%;
  padding: var(--sp-4) var(--sp-8);
  border-radius: var(--r-full);
  background: var(--card);
  border: 1px solid var(--line-strong);
  box-shadow: var(--sh-2); /* kg-allow */
  pointer-events: auto;
  box-sizing: border-box;
}
.qsp-group {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-4);
  flex-shrink: 0;
}

.qsp-btn {
  width: 36px;
  height: 36px;
  border-radius: var(--r-full);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  cursor: pointer;
  transition: background-color var(--dur-fast) var(--ease-standard), transform var(--dur-instant) var(--ease-standard);
}
.qsp-btn:active {
  transform: scale(0.92);
}
.qsp-btn.on {
  background: var(--brand-soft);
}
.qsp-btn.dis {
  opacity: 0.35;
  pointer-events: none;
}

.qsp-sep {
  width: 1px;
  height: 18px;
  background: var(--line);
  margin: 0 2px;
  flex-shrink: 0;
}

.qsp-colors {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  flex-shrink: 0;
}
.qsp-swatch-hit {
  width: 30px;
  height: 30px;
  border-radius: var(--r-full);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  border: 2px solid transparent;
  box-sizing: border-box;
  transition: border-color var(--dur-fast) var(--ease-standard), transform var(--dur-instant) var(--ease-standard);
}
.qsp-swatch-hit:active {
  transform: scale(0.9);
}
.qsp-swatch-hit.on {
  border-color: var(--brand);
  background: var(--brand-soft);
}
.qsp-swatch {
  width: 14px;
  height: 14px;
  border-radius: var(--r-full);
}
.qsp-swatch.is-brand {
  background: var(--brand);
}
.qsp-swatch.is-bad {
  background: var(--bad);
}
.qsp-swatch.is-ink {
  background: var(--ink);
}
.qsp-swatch.is-warn {
  background: var(--warn);
}

.qsp-chip {
  height: 28px;
  min-width: 28px;
  padding: 0 var(--sp-8);
  border-radius: var(--r-full);
  background: var(--fill);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  cursor: pointer;
  transition: background-color var(--dur-fast) var(--ease-standard), color var(--dur-fast) var(--ease-standard);
}
.qsp-chip.on {
  background: var(--brand-soft);
}
.qsp-chip-t {
  font-size: var(--fs-caption);
  font-weight: 600;
  color: var(--ink-2);
  white-space: nowrap;
}
.qsp-chip.on .qsp-chip-t {
  color: var(--brand-text);
}

.qsp-mode {
  height: 34px;
  padding: 0 var(--sp-12);
  border-radius: var(--r-full);
  background: var(--fill);
  display: inline-flex;
  align-items: center;
  gap: var(--sp-4);
  flex-shrink: 0;
  cursor: pointer;
  transition: background-color var(--dur-fast) var(--ease-standard), transform var(--dur-instant) var(--ease-standard);
}
.qsp-mode:active {
  transform: scale(0.95);
}
.qsp-mode.on {
  background: var(--brand);
}
.qsp-mode-t {
  font-size: var(--fs-caption);
  font-weight: 600;
  color: var(--ink-2);
  white-space: nowrap;
}
.qsp-mode.on .qsp-mode-t {
  color: var(--on-brand);
}

.qsp-close {
  margin-left: 2px;
}

@media (max-width: 599px) {
  .qsp-bar {
    flex-wrap: wrap;
    border-radius: var(--r-lg);
    padding: var(--sp-8) var(--sp-12);
    gap: var(--sp-4);
  }
  .qsp-sep-mid {
    display: none;
  }
}

@media (min-width: 900px) {
  .qsp-dock {
    bottom: var(--sp-24);
  }
}
/* #endif */
</style>
