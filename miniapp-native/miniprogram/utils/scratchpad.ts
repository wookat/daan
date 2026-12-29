// 透明叠加草稿本纯状态与笔迹渲染工具（按题号隔离、支持单步撤销与清空撤销、无 DOM 依赖便于单测）

export type ScratchColorKey = 'brand' | 'bad' | 'ink';
export type ScratchTool = 'pen' | 'eraser';
export type ScratchSize = 'thin' | 'thick';

export interface ScratchPoint {
  x: number;
  y: number;
}

export interface ScratchStroke {
  tool: ScratchTool;
  colorKey: ScratchColorKey;
  width: number;
  points: ScratchPoint[];
}

export interface ScratchPalette {
  brand: string;
  bad: string;
  ink: string;
}

export const SCRATCH_COLORS: ScratchColorKey[] = ['brand', 'bad', 'ink'];
export const SCRATCH_WIDTHS: Record<ScratchSize, number> = { thin: 2.4, thick: 4.4 };
export const ERASER_WIDTH = 22;

const LIGHT_PALETTE: ScratchPalette = {
  brand: '#2e5bff',
  bad: '#dc2626',
  ink: '#17181c',
};

const DARK_PALETTE: ScratchPalette = {
  brand: '#5c82ff',
  bad: '#f87171',
  ink: '#f2f3f7',
};

export function resolveScratchPalette(isDark = false): ScratchPalette {
  return isDark ? DARK_PALETTE : LIGHT_PALETTE;
}

export function resolveInkColor(colorKey: ScratchColorKey, palette?: ScratchPalette | null): string {
  const p = palette || LIGHT_PALETTE;
  return p[colorKey] || p.brand || LIGHT_PALETTE.brand;
}

interface Entry {
  strokes: ScratchStroke[];
  clearedSnapshot: ScratchStroke[] | null;
}

export interface ScratchStore {
  getStrokes(raw: string | number | null | undefined): ScratchStroke[];
  hasStrokes(raw: string | number | null | undefined): boolean;
  canUndo(raw: string | number | null | undefined): boolean;
  pushStroke(raw: string | number | null | undefined, stroke: ScratchStroke): number;
  undo(raw: string | number | null | undefined): ScratchStroke[];
  clear(raw: string | number | null | undefined): boolean;
  resetAll(): void;
  exportStrokes(maxPersistQuestions?: number): Record<string, ScratchStroke[]>;
  importStrokes(data: unknown): number;
}

export function createScratchStore(maxQuestions = 80, maxStrokes = 80): ScratchStore {
  const map = new Map<string, Entry>();

  function keyOf(raw: string | number | null | undefined): string {
    return String(raw == null ? 'default' : raw);
  }

  function ensure(raw: string | number | null | undefined): Entry {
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
    exportStrokes(maxPersistQuestions = 20) {
      const entries: Array<[string, ScratchStroke[]]> = [];
      for (const [k, v] of map.entries()) {
        if (v.strokes.length > 0) entries.push([k, v.strokes]);
      }
      const kept = entries.slice(-Math.max(1, maxPersistQuestions | 0));
      const out: Record<string, ScratchStroke[]> = {};
      for (const [k, strokes] of kept) out[k] = strokes;
      return out;
    },
    importStrokes(data) {
      if (!data || typeof data !== 'object' || Array.isArray(data)) return 0;
      let n = 0;
      for (const [k, arr] of Object.entries(data as Record<string, unknown>)) {
        if (!Array.isArray(arr) || !arr.length) continue;
        const valid = arr
          .filter((s): s is ScratchStroke => !!(s && typeof s === 'object' && Array.isArray((s as ScratchStroke).points) && (s as ScratchStroke).points.length))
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

export function loadPersistedScratch(storageKey = 'kgScratchpad'): Record<string, ScratchStroke[]> | null {
  try {
    if (typeof wx !== 'undefined' && typeof wx.getStorageSync === 'function') {
      const v = wx.getStorageSync(storageKey);
      if (v && typeof v === 'object') return v as Record<string, ScratchStroke[]>;
      if (typeof v === 'string' && v) return JSON.parse(v) as Record<string, ScratchStroke[]>;
    }
  } catch (e) {
    return null;
  }
  return null;
}

export function savePersistedScratch(storageKey = 'kgScratchpad', data?: Record<string, ScratchStroke[]> | null): void {
  const hasAny = data && typeof data === 'object' && Object.keys(data).length > 0;
  if (!hasAny) {
    clearPersistedScratch(storageKey);
    return;
  }
  try {
    if (typeof wx !== 'undefined' && typeof wx.setStorageSync === 'function') {
      wx.setStorageSync(storageKey, data);
    }
  } catch (e) {
    /* ignore quota errors */
  }
}

export function clearPersistedScratch(storageKey = 'kgScratchpad'): void {
  try {
    if (typeof wx !== 'undefined' && typeof wx.removeStorageSync === 'function') {
      wx.removeStorageSync(storageKey);
    }
  } catch (e) {
    /* ignore */
  }
}

export interface Canvas2DLike {
  save(): void;
  restore(): void;
  beginPath(): void;
  arc(x: number, y: number, r: number, s: number, e: number): void;
  fill(): void;
  moveTo(x: number, y: number): void;
  quadraticCurveTo(cpx: number, cpy: number, x: number, y: number): void;
  lineTo(x: number, y: number): void;
  stroke(): void;
  clearRect(x: number, y: number, w: number, h: number): void;
  lineCap: string;
  lineJoin: string;
  lineWidth: number;
  strokeStyle: string;
  fillStyle: string;
  globalCompositeOperation: string;
}

export function renderStroke(ctx: Canvas2DLike | null, stroke: ScratchStroke | null, palette?: ScratchPalette | null): void {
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

export function renderAllStrokes(
  ctx: Canvas2DLike | null,
  width: number,
  height: number,
  strokes: ScratchStroke[],
  palette?: ScratchPalette | null
): void {
  if (!ctx) return;
  ctx.clearRect(0, 0, width, height);
  for (let i = 0; i < (strokes || []).length; i++) {
    renderStroke(ctx, strokes[i], palette);
  }
}
