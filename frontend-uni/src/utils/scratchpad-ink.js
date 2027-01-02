// 零依赖笔迹几何引擎：高刷采样归一化、逐点压感与速度变宽轮廓、荧光笔倾角、双锚点换算与整笔命中检测

export const HIGHLIGHTER_WIDTHS = { thin: 14, thick: 22 };
export const HIGHLIGHTER_COLORS = ['warn', 'brand', 'bad'];
export const HIGHLIGHTER_ALPHA = { light: 0.28, dark: 0.24 };

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

export function extractCoalescedEvents(e) {
  if (!e) return [];
  if (typeof e.getCoalescedEvents === 'function') {
    const list = e.getCoalescedEvents();
    if (list && list.length) return Array.from(list);
  }
  return [e];
}

export function smoothPressure(prevP, rawP, alpha = 0.35) {
  const prev = typeof prevP === 'number' && prevP > 0 ? prevP : 0.5;
  const raw = typeof rawP === 'number' && rawP > 0 ? rawP : prev;
  return Number((prev * (1 - alpha) + raw * alpha).toFixed(3));
}

export function computePointRadius(baseWidth, pt, prevPt, pointerType, isLast) {
  const base = Math.max(0.8, Number(baseWidth) || 2.4);
  let speed = 0;
  if (prevPt && pt) {
    const dist = Math.hypot((pt.x || 0) - (prevPt.x || 0), (pt.y || 0) - (prevPt.y || 0));
    const dt = typeof pt.t === 'number' && typeof prevPt.t === 'number' ? Math.max(1, pt.t - prevPt.t) : 16;
    speed = dist / dt; // px / ms
  }

  let scale = 1;
  if (pointerType === 'pen') {
    const rawP = pt && typeof pt.p === 'number' && pt.p > 0 ? pt.p : 0.5;
    const pFactor = 0.55 + clamp(rawP, 0.08, 1) * 0.8;
    const vFactor = 1 - clamp(speed / 3.5, 0, 0.22);
    scale = pFactor * vFactor;
    if (isLast && speed > 1.2) scale *= 0.82;
  } else {
    const vFactor = 1 - clamp(speed / 5, 0, 0.12);
    scale = vFactor;
  }

  return Number(((base * scale) / 2).toFixed(3));
}

export function highlighterWidth(baseWidth, tiltX, tiltY, pointerType) {
  const base = Math.max(4, Number(baseWidth) || HIGHLIGHTER_WIDTHS.thin);
  if (pointerType !== 'pen') return base;
  const tilt = Math.hypot(Number(tiltX) || 0, Number(tiltY) || 0);
  if (tilt <= 25) return base;
  const extra = clamp((tilt - 25) / 55, 0, 1) * 0.35;
  return Number((base * (1 + extra)).toFixed(2));
}

export function buildStrokeOutline(points, baseWidth, pointerType) {
  const pts = Array.isArray(points) ? points : [];
  const n = pts.length;
  const left = [];
  const right = [];
  const radii = [];
  if (!n) return { left, right, radii };

  let lastTx = 1;
  let lastTy = 0;

  for (let i = 0; i < n; i++) {
    const cur = pts[i];
    const prev = i > 0 ? pts[i - 1] : null;
    const next = i < n - 1 ? pts[i + 1] : null;
    const r = computePointRadius(baseWidth, cur, prev, pointerType, i === n - 1);
    radii.push(r);

    let dx = 0;
    let dy = 0;
    if (prev && next) {
      dx = next.x - prev.x;
      dy = next.y - prev.y;
    } else if (next) {
      dx = next.x - cur.x;
      dy = next.y - cur.y;
    } else if (prev) {
      dx = cur.x - prev.x;
      dy = cur.y - prev.y;
    }

    const len = Math.hypot(dx, dy);
    if (len > 1e-4) {
      lastTx = dx / len;
      lastTy = dy / len;
    }

    const nx = -lastTy;
    const ny = lastTx;
    left.push({ x: cur.x + nx * r, y: cur.y + ny * r });
    right.push({ x: cur.x - nx * r, y: cur.y - ny * r });
  }

  return { left, right, radii };
}

export function pointToSegmentDist(px, py, ax, ay, bx, by) {
  const abx = bx - ax;
  const aby = by - ay;
  const lenSq = abx * abx + aby * aby;
  if (lenSq <= 1e-8) return Math.hypot(px - ax, py - ay);
  const t = clamp(((px - ax) * abx + (py - ay) * aby) / lenSq, 0, 1);
  return Math.hypot(px - (ax + t * abx), py - (ay + t * aby));
}

/**
 * 左侧题卡主锚点：沿 offsetParent 累加静态布局位置并减滚动量，
 * 天然忽略切题 160ms CSS translate3d 动画偏移。
 */
export function resolveMainAnchorOrigin(el, win) {
  const scrollX = win ? (win.scrollX ?? win.pageXOffset ?? 0) : 0;
  const scrollY = win ? (win.scrollY ?? win.pageYOffset ?? 0) : 0;
  if (!el) return { originX: -scrollX, originY: -scrollY, clipRect: null };
  let docX = 0;
  let docY = 0;
  let cur = el;
  let guard = 0;
  while (cur && guard++ < 40) {
    docX += cur.offsetLeft || 0;
    docY += cur.offsetTop || 0;
    cur = cur.offsetParent || null;
  }
  return {
    originX: Number((docX - scrollX).toFixed(1)),
    originY: Number((docY - scrollY).toFixed(1)),
    clipRect: null,
  };
}

/**
 * 右侧粘性材料锚点（.side-mat-body / .side-mat）：结合可视 rect 与内部滚动偏移，
 * 并输出裁剪框防止材料区笔迹滚动后溢出卡片边界。
 */
export function resolveAsideAnchorOrigin(el) {
  if (!el || typeof el.getBoundingClientRect !== 'function') return null;
  const rect = el.getBoundingClientRect();
  if (!rect || (rect.width <= 0 && rect.height <= 0)) return null;
  const sx = el.scrollLeft || 0;
  const sy = el.scrollTop || 0;
  return {
    originX: Number((rect.left - sx).toFixed(1)),
    originY: Number((rect.top - sy).toFixed(1)),
    clipRect: {
      x: Number(rect.left.toFixed(1)),
      y: Number(rect.top.toFixed(1)),
      w: Number(rect.width.toFixed(1)),
      h: Number(rect.height.toFixed(1)),
    },
  };
}

export function resolveStrokeAnchor(stroke, anchors) {
  if (!stroke || stroke.space !== 'anchor' || !anchors) {
    return { originX: 0, originY: 0, clipRect: null };
  }
  const key = stroke.anchor === 'aside' ? 'aside' : 'main';
  return anchors[key] || { originX: 0, originY: 0, clipRect: null };
}

export function toAnchorPoint(clientX, clientY, anchorKey, anchors) {
  const info = anchors && anchors[anchorKey];
  const ox = info ? info.originX : 0;
  const oy = info ? info.originY : 0;
  return {
    x: Number(((clientX || 0) - ox).toFixed(1)),
    y: Number(((clientY || 0) - oy).toFixed(1)),
  };
}

export function hitTestStroke(stroke, ptViewport, radius, anchors) {
  if (!stroke || stroke.tool === 'eraser') return false;
  const pts = stroke.points;
  if (!Array.isArray(pts) || !pts.length || !ptViewport) return false;

  const anchor = resolveStrokeAnchor(stroke, anchors);
  const clip = anchor.clipRect;
  if (clip) {
    if (
      ptViewport.x < clip.x ||
      ptViewport.x > clip.x + clip.w ||
      ptViewport.y < clip.y ||
      ptViewport.y > clip.y + clip.h
    ) {
      return false;
    }
  }

  const px = ptViewport.x - anchor.originX;
  const py = ptViewport.y - anchor.originY;
  const pad = Math.max(2, Number(radius) || 10) + (Number(stroke.width) || 2.4) / 2;

  // AABB 快速剔除
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (let i = 0; i < pts.length; i++) {
    const x = pts[i].x;
    const y = pts[i].y;
    if (x < minX) minX = x;
    if (x > maxX) maxX = x;
    if (y < minY) minY = y;
    if (y > maxY) maxY = y;
  }
  if (px < minX - pad || px > maxX + pad || py < minY - pad || py > maxY + pad) return false;

  if (pts.length === 1) {
    return Math.hypot(px - pts[0].x, py - pts[0].y) <= pad;
  }
  for (let i = 0; i < pts.length - 1; i++) {
    if (pointToSegmentDist(px, py, pts[i].x, pts[i].y, pts[i + 1].x, pts[i + 1].y) <= pad) {
      return true;
    }
  }
  return false;
}
