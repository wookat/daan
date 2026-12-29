<template>
  <!-- #ifdef H5 -->
  <view
    v-if="modelValue"
    class="qsp-layer"
    :class="{ 'is-pass': passthrough }"
    role="region"
    aria-label="透明叠加草稿本"
  >
    <view ref="host" class="qsp-host" :class="{ 'is-eraser': tool === 'eraser', 'is-pass': passthrough }" />

    <!-- 底部悬浮区：轻提示 + 工具条（不遮挡顶部计时栏与题干，窄屏自动两行居中不裁切） -->
    <view class="qsp-dock">
      <view v-if="!passthrough" class="qsp-badge" aria-live="polite">
        <l-icon name="pen-line" :size="14" tone="brand-text" />
        <text class="qsp-badge-t">草稿模式 · 直接勾画，点「穿透答题」选答案</text>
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
            :class="{ on: !passthrough && tool === 'eraser' }"
            role="button"
            aria-label="橡皮擦"
            :aria-pressed="!passthrough && tool === 'eraser' ? 'true' : 'false'"
            @click="selectEraser"
          >
            <l-icon name="eraser" :size="18" :tone="!passthrough && tool === 'eraser' ? 'brand-text' : 'ink-2'" />
          </view>

          <view class="qsp-sep" />

          <view class="qsp-colors" role="radiogroup" aria-label="画笔颜色">
            <view
              v-for="c in colorOpts"
              :key="c.key"
              class="qsp-swatch-hit"
              :class="{ on: tool === 'pen' && !passthrough && colorKey === c.key }"
              role="radio"
              :aria-label="c.label"
              :aria-checked="colorKey === c.key ? 'true' : 'false'"
              @click="pickColor(c.key)"
            >
              <view class="qsp-swatch" :class="'is-' + c.key" />
            </view>
          </view>

          <view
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
  renderStroke,
  renderAllStrokes,
  pressureWidth,
  loadPersistedScratch,
  savePersistedScratch,
  clearPersistedScratch,
} from '../../utils/scratchpad.js';

const COLOR_OPTS = [
  { key: 'brand', label: '蓝色画笔' },
  { key: 'bad', label: '红色画笔' },
  { key: 'ink', label: '深色画笔' },
];

export default {
  name: 'QScratchpad',
  props: {
    modelValue: { type: Boolean, default: false },
    questionKey: { type: [String, Number], default: 'default' },
    storageKey: { type: String, default: 'kgScratchpad' },
  },
  emits: ['update:modelValue', 'stroke-change'],
  data() {
    return {
      tool: 'pen',
      colorKey: 'brand',
      strokeSize: 'thin',
      passthrough: false,
      strokeCount: 0,
      canUndoNow: false,
      colorOpts: COLOR_OPTS,
    };
  },
  created() {
    this._store = createScratchStore(80, 80);
    const saved = loadPersistedScratch(this.storageKey);
    if (saved) this._store.importStrokes(saved);
    this._persistTimer = null;
    this._drawing = false;
    this._activePointerId = null;
    this._curStroke = null;
    this._canvas = null;
    this._ctx = null;
    this._w = 0;
    this._h = 0;
    this._palette = null;
  },
  watch: {
    modelValue(open) {
      // #ifdef H5
      if (open) {
        this.passthrough = false;
        this.$nextTick(() => {
          this.mountCanvas();
          this.bindWindowEvents();
        });
      } else {
        this.finishPointer();
        this.unmountCanvas();
        this.unbindWindowEvents();
      }
      // #endif
    },
    questionKey() {
      // #ifdef H5
      this.finishPointer();
      this.syncStats();
      if (this.modelValue) {
        this.$nextTick(() => this.redraw());
      }
      // #endif
    },
    passthrough() {
      // #ifdef H5
      this.syncCanvasInteractive();
      // #endif
    },
  },
  mounted() {
    // #ifdef H5
    this.syncStats();
    if (this.modelValue) {
      this.$nextTick(() => {
        this.mountCanvas();
        this.bindWindowEvents();
      });
    }
    // #endif
  },
  beforeUnmount() {
    // #ifdef H5
    this.finishPointer();
    this.flushPersist();
    this.unmountCanvas();
    this.unbindWindowEvents();
    // #endif
  },
  methods: {
    // #ifdef H5
    hostEl() {
      const ref = this.$refs.host;
      if (!ref) return null;
      return ref.$el || ref;
    },
    readPalette() {
      if (typeof window === 'undefined' || typeof document === 'undefined') return null;
      const cs = window.getComputedStyle(document.documentElement);
      const read = (v, fb) => (cs.getPropertyValue(v) || '').trim() || fb;
      return {
        brand: read('--brand', '#2e5bff'),
        bad: read('--bad', '#dc2626'),
        ink: read('--ink', '#17181c'),
      };
    },
    mountCanvas() {
      const host = this.hostEl();
      if (!host || typeof document === 'undefined') return;
      if (!this._canvas) {
        const cv = document.createElement('canvas');
        cv.setAttribute('data-scratchpad-canvas', '1');
        cv.style.cssText = 'display:block;width:100%;height:100%;touch-action:none;user-select:none;-webkit-user-select:none;background:transparent;';
        this._onDown = (e) => this.onPointerDown(e);
        this._onMove = (e) => this.onPointerMove(e);
        this._onUp = (e) => this.onPointerUp(e);
        cv.addEventListener('pointerdown', this._onDown, { passive: false });
        cv.addEventListener('pointermove', this._onMove, { passive: false });
        cv.addEventListener('pointerup', this._onUp);
        cv.addEventListener('pointercancel', this._onUp);
        this._canvas = cv;
      }
      if (this._canvas.parentNode !== host) {
        host.innerHTML = '';
        host.appendChild(this._canvas);
      }
      this.syncCanvasInteractive();
      this.resizeCanvas();
    },
    unmountCanvas() {
      if (!this._canvas) return;
      this._canvas.removeEventListener('pointerdown', this._onDown);
      this._canvas.removeEventListener('pointermove', this._onMove);
      this._canvas.removeEventListener('pointerup', this._onUp);
      this._canvas.removeEventListener('pointercancel', this._onUp);
      if (this._canvas.parentNode) this._canvas.parentNode.removeChild(this._canvas);
      this._canvas = null;
      this._ctx = null;
    },
    syncCanvasInteractive() {
      if (!this._canvas) return;
      this._canvas.style.pointerEvents = this.passthrough ? 'none' : 'auto';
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
      this._w = w;
      this._h = h;
      this._palette = this.readPalette();
      this.redraw();
    },
    redraw() {
      this.syncStats();
      if (!this._ctx) return;
      this._palette = this.readPalette();
      renderAllStrokes(this._ctx, this._w, this._h, this._store.getStrokes(this.questionKey), this._palette);
    },
    bindWindowEvents() {
      if (typeof window === 'undefined') return;
      if (!this._onResize) {
        this._onResize = () => {
          if (this.modelValue) this.resizeCanvas();
        };
        window.addEventListener('resize', this._onResize);
      }
      if (!this._onEsc) {
        this._onEsc = (e) => {
          if (e.key === 'Escape' && this.modelValue) {
            e.preventDefault();
            e.stopPropagation();
            this.close();
          }
        };
        window.addEventListener('keydown', this._onEsc, true);
      }
    },
    unbindWindowEvents() {
      if (typeof window === 'undefined') return;
      if (this._onResize) {
        window.removeEventListener('resize', this._onResize);
        this._onResize = null;
      }
      if (this._onEsc) {
        window.removeEventListener('keydown', this._onEsc, true);
        this._onEsc = null;
      }
    },
    pointFromEvent(e) {
      const cv = this._canvas;
      if (!cv) return { x: e.clientX || 0, y: e.clientY || 0, p: e.pressure || 0.5 };
      const rect = cv.getBoundingClientRect();
      return {
        x: Number((e.clientX - rect.left).toFixed(1)),
        y: Number((e.clientY - rect.top).toFixed(1)),
        p: typeof e.pressure === 'number' ? e.pressure : 0.5,
      };
    },
    onPointerDown(e) {
      if (this.passthrough) return;
      if (e.button && e.button !== 0) return;
      if (this._drawing) return;
      if (!this._ctx) this.resizeCanvas();
      if (!this._ctx) return;
      e.preventDefault();
      if (this._canvas && typeof this._canvas.setPointerCapture === 'function' && e.pointerId != null) {
        try { this._canvas.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
      }
      this._drawing = true;
      this._activePointerId = e.pointerId;
      const baseW = this.tool === 'eraser' ? ERASER_WIDTH : SCRATCH_WIDTHS[this.strokeSize];
      const w = this.tool === 'eraser' ? baseW : pressureWidth(baseW, e.pressure, e.pointerType);
      const pt = this.pointFromEvent(e);
      this._curStroke = {
        tool: this.tool,
        colorKey: this.colorKey,
        width: w,
        points: [pt],
      };
      renderStroke(this._ctx, this._curStroke, this._palette);
    },
    onPointerMove(e) {
      if (!this._drawing || !this._curStroke) return;
      if (this._activePointerId != null && e.pointerId != null && e.pointerId !== this._activePointerId) return;
      e.preventDefault();
      const pt = this.pointFromEvent(e);
      const pts = this._curStroke.points;
      const prev = pts[pts.length - 1];
      if (prev && Math.hypot(pt.x - prev.x, pt.y - prev.y) < 1.2) return;
      pts.push(pt);
      if (pts.length === 2) {
        renderStroke(this._ctx, this._curStroke, this._palette);
      } else {
        const seg = {
          tool: this._curStroke.tool,
          colorKey: this._curStroke.colorKey,
          width: this._curStroke.width,
          points: pts.slice(-3),
        };
        renderStroke(this._ctx, seg, this._palette);
      }
    },
    onPointerUp(e) {
      if (!this._drawing) return;
      if (e && this._activePointerId != null && e.pointerId != null && e.pointerId !== this._activePointerId) return;
      this.finishPointer();
    },
    finishPointer() {
      if (!this._drawing) return;
      this._drawing = false;
      this._activePointerId = null;
      if (this._curStroke && this._curStroke.points.length) {
        this._store.pushStroke(this.questionKey, this._curStroke);
        this.schedulePersist();
      }
      this._curStroke = null;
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
    selectEraser() {
      this.tool = 'eraser';
      this.passthrough = false;
    },
    pickColor(k) {
      this.colorKey = k;
      this.tool = 'pen';
      this.passthrough = false;
    },
    toggleSize() {
      this.strokeSize = this.strokeSize === 'thin' ? 'thick' : 'thin';
      this.tool = 'pen';
      this.passthrough = false;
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
  gap: var(--sp-4);
  max-width: 100%;
  padding: var(--sp-4) var(--sp-12);
  border-radius: var(--r-full);
  background: var(--card);
  border: 1px solid var(--line);
  box-shadow: var(--sh-1); /* kg-allow */
  pointer-events: none;
}
.qsp-badge-t {
  font-size: var(--fs-caption);
  color: var(--ink-2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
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

@media (max-width: 519px) {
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
