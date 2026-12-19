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

export function appendRetryParam(src, retryCount) {
  const s = typeof src === 'string' ? src.trim() : '';
  if (!s || !retryCount || retryCount <= 0) return s;
  if (/^(?:data|blob):/i.test(s)) return s;
  const cleaned = s.replace(/([?&])_r=\d+(?:&|$)/, (_, sep) => (sep === '?' ? '?' : '&')).replace(/[?&]$/, '');
  const sep = cleaned.includes('?') ? '&' : '?';
  return `${cleaned}${sep}_r=${retryCount}`;
}

const _preloaded = new Set();
const _PRELOAD_MAX = 240;

export function collectQuestionImageUrls(q, toUrl = (u) => u) {
  if (!q || typeof q !== 'object') return [];
  const out = [];
  const seen = new Set();
  const add = (raw) => {
    const u = typeof toUrl === 'function' ? toUrl(raw) : raw;
    if (typeof u === 'string' && u && !seen.has(u)) {
      seen.add(u);
      out.push(u);
    }
  };
  questionImages(q).forEach(add);
  let oi = q.option_imgs;
  if (typeof oi === 'string') {
    try {
      oi = JSON.parse(oi);
    } catch (e) {
      oi = null;
    }
  }
  if (oi && typeof oi === 'object') {
    Object.values(oi).forEach((v) => {
      if (Array.isArray(v)) v.forEach((x) => { if (typeof x === 'string' && x.trim()) add(x.trim()); });
      else if (typeof v === 'string' && v.trim()) add(v.trim());
    });
  }
  return out;
}

/**
 * 预热后续若干道题的题干/选项配图到浏览器 HTTP 缓存（H5 端），
 * 让图推/资料分析翻题瞬开，并降低单次网络抖动导致翻到下一题时图加载卡住的概率。
 */
export function preloadQuestionImages(items, fromIdx = 0, toUrl = (u) => u, count = 4) {
  if (!Array.isArray(items) || !items.length || count <= 0) return [];
  const start = Math.max(0, fromIdx | 0);
  const end = Math.min(items.length, start + count);
  const queued = [];
  for (let i = start; i < end; i++) {
    const urls = collectQuestionImageUrls(items[i], toUrl);
    for (const u of urls) {
      if (_preloaded.has(u)) continue;
      if (_preloaded.size >= _PRELOAD_MAX) _preloaded.clear();
      _preloaded.add(u);
      queued.push(u);
      if (typeof Image !== 'undefined') {
        try {
          const img = new Image();
          img.decoding = 'async';
          img.src = u;
        } catch (e) { /* 静默忽略非浏览器环境 */ }
      }
    }
  }
  return queued;
}

export function _resetPreloadCacheForTest() {
  _preloaded.clear();
}
