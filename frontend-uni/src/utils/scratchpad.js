// 透明叠加草稿本纯状态与笔迹渲染工具（按题号隔离、支持单步/整笔擦除批次/清空撤销、双锚点与变宽笔锋）

import {
  HIGHLIGHTER_ALPHA,
  buildStrokeOutline,
  resolveStrokeAnchor,
} from './scratchpad-ink.js';

export const SCRATCH_COLORS = ['brand', 'bad', 'ink'];
export const SCRATCH_WIDTHS = { thin: 2.4, thick: 4.4 };
export const ERASER_WIDTH = 22;

const DEFAULT_PALETTE = {
  brand: '#2e5bff',
  bad: '#dc2626',
  ink: '#17181c',
  warn: '#d97706',
};

const SESSION_SALT = Date.now().toString(36) + '_' + Math.random().toString(36).slice(2, 6);
let strokeSeq = 0;
function ensureStrokeId(stroke) {
  if (stroke && !stroke.id) {
    stroke.id = 's_' + SESSION_SALT + '_' + (++strokeSeq);
  }
  return stroke;
}

export function resolveInkColor(colorKey, palette) {
  const p = palette || DEFAULT_PALETTE;
  return p[colorKey] || DEFAULT_PALETTE[colorKey] || p.brand || DEFAULT_PALETTE.brand;
}

/**
 * 按题号管理草稿笔迹的会话级内存存储（LRU 限容防长卷模考内存膨胀）。
 * 支持：落笔记录、逐步撤销、整笔擦除原子批次撤销、清空后一键撤销恢复。
 */
export function createScratchStore(maxQuestions = 80, maxStrokes = 120) {
  /** @type {Map<string, { strokes: Array, undoStack: Array }>} */
  const map = new Map();

  function keyOf(raw) {
    return String(raw == null ? 'default' : raw);
  }

  function ensure(raw) {
    const k = keyOf(raw);
    let entry = map.get(k);
    if (!entry) {
      entry = { strokes: [], undoStack: [] };
      map.set(k, entry);
      if (map.size > maxQuestions) {
        const oldest = map.keys().next().value;
        if (oldest !== undefined) map.delete(oldest);
      }
    } else {
      // 刷新 LRU 顺序
      map.delete(k);
      map.set(k, entry);
    }
    return entry;
  }

  function pushUndo(entry, op) {
    entry.undoStack.push(op);
    if (entry.undoStack.length > maxStrokes) {
      entry.undoStack.splice(0, entry.undoStack.length - maxStrokes);
    }
  }

  return {
    getStrokes(raw) {
      const entry = map.get(keyOf(raw));
      return entry ? entry.strokes : [];
    },
    hasStrokes(raw) {
      const entry = map.get(keyOf(raw));
      return !!(entry && entry.strokes.length > 0);
    },
    canUndo(raw) {
      const entry = map.get(keyOf(raw));
      if (!entry) return false;
      return entry.strokes.length > 0 || entry.undoStack.length > 0;
    },
    pushStroke(raw, stroke) {
      if (!stroke || !Array.isArray(stroke.points) || !stroke.points.length) return 0;
      const entry = ensure(raw);
      ensureStrokeId(stroke);
      entry.strokes.push(stroke);
      pushUndo(entry, { type: 'push', id: stroke.id });
      if (entry.strokes.length > maxStrokes) {
        entry.strokes.splice(0, entry.strokes.length - maxStrokes);
      }
      return entry.strokes.length;
    },
    eraseStrokes(raw, ids) {
      const entry = map.get(keyOf(raw));
      if (!entry || !entry.strokes.length || !Array.isArray(ids) || !ids.length) return 0;
      const idSet = new Set(ids);
      const removed = [];
      const kept = [];
      for (let i = 0; i < entry.strokes.length; i++) {
        const s = entry.strokes[i];
        if (s && idSet.has(s.id)) removed.push({ idx: i, stroke: s });
        else kept.push(s);
      }
      if (!removed.length) return 0;
      entry.strokes = kept;
      pushUndo(entry, { type: 'erase', items: removed });
      return removed.length;
    },
    undo(raw) {
      const entry = map.get(keyOf(raw));
      if (!entry) return [];
      const op = entry.undoStack.pop();
      if (!op) {
        if (entry.strokes.length > 0) entry.strokes.pop();
        return entry.strokes;
      }
      if (op.type === 'push') {
        let idx = -1;
        for (let i = entry.strokes.length - 1; i >= 0; i--) {
          if (entry.strokes[i] && entry.strokes[i].id === op.id) {
            idx = i;
            break;
          }
        }
        if (idx >= 0) entry.strokes.splice(idx, 1);
        else if (entry.strokes.length > 0) entry.strokes.pop();
      } else if (op.type === 'clear') {
        entry.strokes = op.snapshot.slice();
      } else if (op.type === 'erase' && Array.isArray(op.items)) {
        const sorted = op.items.slice().sort((a, b) => a.idx - b.idx);
        for (let i = 0; i < sorted.length; i++) {
          const item = sorted[i];
          const pos = Math.min(Math.max(0, item.idx), entry.strokes.length);
          entry.strokes.splice(pos, 0, item.stroke);
        }
      }
      return entry.strokes;
    },
    clear(raw) {
      const entry = map.get(keyOf(raw));
      if (!entry || !entry.strokes.length) return false;
      pushUndo(entry, { type: 'clear', snapshot: entry.strokes.slice() });
      entry.strokes = [];
      return true;
    },
    resetAll() {
      map.clear();
    },
    keysWithStrokes() {
      const out = [];
      for (const [k, v] of map.entries()) {
        if (v.strokes.length > 0) out.push(k);
      }
      return out;
    },
    exportStrokes(maxPersistQuestions = 20) {
      const entries = [];
      for (const [k, v] of map.entries()) {
        if (v.strokes.length > 0) entries.push([k, v.strokes]);
      }
      const kept = entries.slice(-Math.max(1, maxPersistQuestions | 0));
      const out = {};
      for (const [k, strokes] of kept) out[k] = strokes;
      return out;
    },
    importStrokes(data) {
      if (!data || typeof data !== 'object' || Array.isArray(data)) return 0;
      let n = 0;
      for (const [k, arr] of Object.entries(data)) {
        if (!Array.isArray(arr) || !arr.length) continue;
        const seenIds = new Set();
        const valid = arr
          .filter((s) => s && Array.isArray(s.points) && s.points.length)
          .slice(-maxStrokes)
          .map((s) => {
            const copy = { ...s };
            if (!copy.id || seenIds.has(copy.id)) copy.id = '';
            ensureStrokeId(copy);
            seenIds.add(copy.id);
            return copy;
          });
        if (!valid.length) continue;
        const entry = ensure(k);
        entry.strokes = valid;
        entry.undoStack = [];
        n++;
      }
      return n;
    },
  };
}

export function loadPersistedScratch(storageKey = 'kgScratchpad') {
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      const raw = window.sessionStorage.getItem(storageKey);
      if (raw) return JSON.parse(raw);
    }
  } catch (e) { /* ignore */ }
  try {
    if (typeof uni !== 'undefined' && uni.getStorageSync) {
      const v = uni.getStorageSync(storageKey);
      if (v && typeof v === 'object') return v;
      if (typeof v === 'string' && v) return JSON.parse(v);
    }
  } catch (e) { /* ignore */ }
  return null;
}

export function savePersistedScratch(storageKey = 'kgScratchpad', data) {
  const hasAny = data && typeof data === 'object' && Object.keys(data).length > 0;
  if (!hasAny) {
    clearPersistedScratch(storageKey);
    return;
  }
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      window.sessionStorage.setItem(storageKey, JSON.stringify(data));
      return;
    }
  } catch (e) { /* ignore */ }
  try {
    if (typeof uni !== 'undefined' && uni.setStorageSync) {
      uni.setStorageSync(storageKey, data);
    }
  } catch (e) { /* ignore */ }
}

export function clearPersistedScratch(storageKey = 'kgScratchpad') {
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      window.sessionStorage.removeItem(storageKey);
    }
  } catch (e) { /* ignore */ }
  try {
    if (typeof uni !== 'undefined' && uni.removeStorageSync) {
      uni.removeStorageSync(storageKey);
    }
  } catch (e) { /* ignore */ }
}

function drawQuadraticStroke(ctx, pts) {
  ctx.beginPath();
  ctx.moveTo(pts[0].x, pts[0].y);
  for (let i = 1; i < pts.length - 1; i++) {
    const midX = (pts[i].x + pts[i + 1].x) / 2;
    const midY = (pts[i].y + pts[i + 1].y) / 2;
    ctx.quadraticCurveTo(pts[i].x, pts[i].y, midX, midY);
  }
  const last = pts[pts.length - 1];
  ctx.lineTo(last.x, last.y);
  ctx.stroke();
}

function drawVariableRibbon(ctx, pts, baseWidth, pointerType) {
  const { left, right, radii } = buildStrokeOutline(pts, baseWidth, pointerType);
  const n = left.length;
  if (n < 2) return;

  ctx.beginPath();
  ctx.moveTo(left[0].x, left[0].y);
  for (let i = 1; i < n - 1; i++) {
    const mx = (left[i].x + left[i + 1].x) / 2;
    const my = (left[i].y + left[i + 1].y) / 2;
    ctx.quadraticCurveTo(left[i].x, left[i].y, mx, my);
  }
  ctx.lineTo(left[n - 1].x, left[n - 1].y);
  ctx.lineTo(right[n - 1].x, right[n - 1].y);
  for (let i = n - 2; i > 0; i--) {
    const mx = (right[i].x + right[i - 1].x) / 2;
    const my = (right[i].y + right[i - 1].y) / 2;
    ctx.quadraticCurveTo(right[i].x, right[i].y, mx, my);
  }
  ctx.lineTo(right[0].x, right[0].y);
  ctx.closePath();
  ctx.fill();

  // 起笔与收笔圆帽，消除端点斜切棱角
  ctx.beginPath();
  ctx.arc(pts[0].x, pts[0].y, radii[0], 0, Math.PI * 2);
  ctx.fill();
  ctx.beginPath();
  ctx.arc(pts[n - 1].x, pts[n - 1].y, radii[n - 1], 0, Math.PI * 2);
  ctx.fill();
}

/**
 * 将单条笔迹绘制到 2D Canvas 上下文：
 * - 支持双锚点平移与裁剪（legacy 笔迹直接按视口坐标兼容）；
 * - 荧光笔整笔一次渲染（统一低透明度无叠加暗斑）；
 * - 手写笔支持逐点压感与速度变宽轮廓填充；
 * - 像素橡皮擦使用 destination-out 透明擦除。
 */
export function renderStroke(ctx, stroke, palette, opts = {}) {
  if (!ctx || !stroke || !Array.isArray(stroke.points) || !stroke.points.length) return;
  const pts = stroke.points;
  const isEraser = stroke.tool === 'eraser';
  const isHighlighter = stroke.tool === 'highlighter';
  const anchors = opts && opts.anchors;
  const isDark = !!(opts && opts.isDark);

  ctx.save();
  if (stroke.space === 'anchor' && anchors) {
    const anchor = resolveStrokeAnchor(stroke, anchors);
    if (anchor.clipRect && typeof ctx.rect === 'function' && typeof ctx.clip === 'function') {
      ctx.beginPath();
      ctx.rect(anchor.clipRect.x, anchor.clipRect.y, anchor.clipRect.w, anchor.clipRect.h);
      ctx.clip();
    }
    if (typeof ctx.translate === 'function' && (anchor.originX || anchor.originY)) {
      ctx.translate(anchor.originX, anchor.originY);
    }
  }

  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  if (isEraser) {
    ctx.globalCompositeOperation = 'destination-out';
    ctx.globalAlpha = 1;
    ctx.strokeStyle = 'rgba(0,0,0,1)';
    ctx.fillStyle = 'rgba(0,0,0,1)';
    ctx.lineWidth = stroke.width || ERASER_WIDTH;
  } else if (isHighlighter) {
    ctx.globalCompositeOperation = 'source-over';
    ctx.globalAlpha = isDark ? HIGHLIGHTER_ALPHA.dark : HIGHLIGHTER_ALPHA.light;
    const col = resolveInkColor(stroke.colorKey || 'warn', palette);
    ctx.strokeStyle = col;
    ctx.fillStyle = col;
    ctx.lineWidth = stroke.width || 14;
  } else {
    ctx.globalCompositeOperation = 'source-over';
    ctx.globalAlpha = 1;
    const col = resolveInkColor(stroke.colorKey, palette);
    ctx.strokeStyle = col;
    ctx.fillStyle = col;
    ctx.lineWidth = stroke.width || SCRATCH_WIDTHS.thin;
  }

  if (pts.length === 1) {
    ctx.beginPath();
    ctx.arc(pts[0].x, pts[0].y, ctx.lineWidth / 2, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
    return;
  }

  if (!isEraser && !isHighlighter && stroke.pointerType === 'pen' && typeof ctx.closePath === 'function') {
    drawVariableRibbon(ctx, pts, stroke.width || SCRATCH_WIDTHS.thin, 'pen');
    ctx.restore();
    return;
  }

  drawQuadraticStroke(ctx, pts);
  ctx.restore();
}

export function renderAllStrokes(ctx, width, height, strokes, palette, opts = {}) {
  if (!ctx) return;
  ctx.clearRect(0, 0, width, height);
  for (let i = 0; i < (strokes || []).length; i++) {
    renderStroke(ctx, strokes[i], palette, opts);
  }
}

/** 根据 Apple Pencil / 手指压感微调笔宽（保留清晰可读性，不过细也不过粗） */
export function pressureWidth(baseWidth, pressure, pointerType) {
  if (pointerType !== 'pen' || typeof pressure !== 'number' || pressure <= 0) return baseWidth;
  const clamped = Math.max(0.15, Math.min(1, pressure));
  return Number((baseWidth * (0.72 + clamped * 0.56)).toFixed(2));
}
