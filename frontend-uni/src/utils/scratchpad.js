// 透明叠加草稿本纯状态与笔迹渲染工具（按题号隔离、支持单步撤销与清空撤销、无 DOM 依赖便于单测）

export const SCRATCH_COLORS = ['brand', 'bad', 'ink'];
export const SCRATCH_WIDTHS = { thin: 2.4, thick: 4.4 };
export const ERASER_WIDTH = 22;

const DEFAULT_PALETTE = {
  brand: '#2e5bff',
  bad: '#dc2626',
  ink: '#17181c',
};

export function resolveInkColor(colorKey, palette) {
  const p = palette || DEFAULT_PALETTE;
  return p[colorKey] || p.brand || DEFAULT_PALETTE.brand;
}

/**
 * 按题号管理草稿笔迹的会话级内存存储（LRU 限容防长卷模考内存膨胀）。
 * 支持：落笔记录、逐步撤销、清空后可一键撤销恢复。
 */
export function createScratchStore(maxQuestions = 80, maxStrokes = 80) {
  /** @type {Map<string, { strokes: Array, clearedSnapshot: Array | null }>} */
  const map = new Map();

  function keyOf(raw) {
    return String(raw == null ? 'default' : raw);
  }

  function ensure(raw) {
    const k = keyOf(raw);
    let entry = map.get(k);
    if (!entry) {
      entry = { strokes: [], clearedSnapshot: null };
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
      return entry.strokes.length > 0 || !!(entry.clearedSnapshot && entry.clearedSnapshot.length > 0);
    },
    pushStroke(raw, stroke) {
      if (!stroke || !Array.isArray(stroke.points) || !stroke.points.length) return 0;
      const entry = ensure(raw);
      entry.clearedSnapshot = null;
      entry.strokes.push(stroke);
      if (entry.strokes.length > maxStrokes) {
        entry.strokes.splice(0, entry.strokes.length - maxStrokes);
      }
      return entry.strokes.length;
    },
    undo(raw) {
      const entry = map.get(keyOf(raw));
      if (!entry) return [];
      if (entry.strokes.length > 0) {
        entry.strokes.pop();
      } else if (entry.clearedSnapshot && entry.clearedSnapshot.length > 0) {
        entry.strokes = entry.clearedSnapshot;
        entry.clearedSnapshot = null;
      }
      return entry.strokes;
    },
    clear(raw) {
      const entry = map.get(keyOf(raw));
      if (!entry || !entry.strokes.length) return false;
      entry.clearedSnapshot = entry.strokes.slice();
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
        const valid = arr
          .filter((s) => s && Array.isArray(s.points) && s.points.length)
          .slice(-maxStrokes);
        if (!valid.length) continue;
        const entry = ensure(k);
        entry.strokes = valid;
        entry.clearedSnapshot = null;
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

/**
 * 将单条笔迹绘制到 2D Canvas 上下文（中点二次贝塞尔平滑 + 橡皮擦透明擦除 destination-out）。
 */
export function renderStroke(ctx, stroke, palette) {
  if (!ctx || !stroke || !Array.isArray(stroke.points) || !stroke.points.length) return;
  const pts = stroke.points;
  const isEraser = stroke.tool === 'eraser';
  ctx.save();
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  if (isEraser) {
    ctx.globalCompositeOperation = 'destination-out';
    ctx.strokeStyle = 'rgba(0,0,0,1)';
    ctx.fillStyle = 'rgba(0,0,0,1)';
    ctx.lineWidth = stroke.width || ERASER_WIDTH;
  } else {
    ctx.globalCompositeOperation = 'source-over';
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
  ctx.restore();
}

export function renderAllStrokes(ctx, width, height, strokes, palette) {
  if (!ctx) return;
  ctx.clearRect(0, 0, width, height);
  for (let i = 0; i < (strokes || []).length; i++) {
    renderStroke(ctx, strokes[i], palette);
  }
}

/** 根据 Apple Pencil / 手指压感微调笔宽（保留清晰可读性，不过细也不过粗） */
export function pressureWidth(baseWidth, pressure, pointerType) {
  if (pointerType !== 'pen' || typeof pressure !== 'number' || pressure <= 0) return baseWidth;
  const clamped = Math.max(0.15, Math.min(1, pressure));
  return Number((baseWidth * (0.72 + clamped * 0.56)).toFixed(2));
}
