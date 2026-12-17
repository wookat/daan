// 题目配图多图兼容工具与 [图] 占位符友好降级文案

export function questionImages(q) {
  if (!q || typeof q !== 'object') return [];
  const out = [];
  const seen = new Set();
  const push = (v) => {
    const s = typeof v === 'string' ? v.trim() : '';
    if (s && !seen.has(s)) {
      seen.add(s);
      out.push(s);
    }
  };
  if (Array.isArray(q.images)) {
    q.images.forEach(push);
  }
  push(q.image);
  return out;
}

export function optionImages(q, key) {
  if (!q || !q.option_imgs) return [];
  let oi = q.option_imgs;
  if (typeof oi === 'string') {
    try {
      oi = JSON.parse(oi);
    } catch (e) {
      return [];
    }
  }
  if (!oi || typeof oi !== 'object') return [];
  const raw = oi[key];
  if (Array.isArray(raw)) return raw.filter((x) => typeof x === 'string' && x.trim());
  return typeof raw === 'string' && raw.trim() ? [raw.trim()] : [];
}

export function hasTuPlaceholder(text) {
  return typeof text === 'string' && text.includes('[图]');
}

export function sanitizeTuDisplay(text) {
  if (!text || typeof text !== 'string') return '';
  if (!text.includes('[图]')) return text;
  return text.replace(/\[图\]/g, '（公式）');
}
