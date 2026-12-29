// 题目多图兼容、选项图解析、[图] 占位友好降级、逻辑填空下划线兜底与预热缓存（对齐 H5 q-imgs.js + kg-question-card.vue）

export interface QuestionLike {
  image?: string | null;
  images?: string[] | null;
  extra_imgs?: string[] | string | null;
  option_imgs?: Record<string, string | string[]> | string | null;
  module?: string | null;
  question?: string | null;
}

export function questionImages(q: QuestionLike | null | undefined): string[] {
  if (!q || typeof q !== 'object') return [];
  const out: string[] = [];
  const seen = new Set<string>();
  const push = (v: unknown) => {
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
  let extra = q.extra_imgs;
  if (typeof extra === 'string' && extra.trim().startsWith('[')) {
    try {
      extra = JSON.parse(extra);
    } catch (e) {
      extra = null;
    }
  }
  if (Array.isArray(extra)) {
    extra.forEach(push);
  } else if (typeof extra === 'string') {
    push(extra);
  }
  return out;
}

export function optionImages(q: QuestionLike | null | undefined, key: string): string[] {
  if (!q || !q.option_imgs) return [];
  let oi: unknown = q.option_imgs;
  if (typeof oi === 'string') {
    try {
      oi = JSON.parse(oi);
    } catch (e) {
      return [];
    }
  }
  if (!oi || typeof oi !== 'object') return [];
  const raw = (oi as Record<string, unknown>)[key];
  if (Array.isArray(raw)) {
    return raw.filter((x): x is string => typeof x === 'string' && x.trim().length > 0).map((x) => x.trim());
  }
  return typeof raw === 'string' && raw.trim() ? [raw.trim()] : [];
}

export function sanitizeTuDisplay(text: string | null | undefined): string {
  if (!text || typeof text !== 'string') return '';
  if (!text.includes('[图]')) return text;
  return text.replace(/\[图\]/g, '（公式）');
}

/** 逻辑填空题导入丢下划线时，将连续空白或夹在中文/标点间的孤立空格还原为 ` ____ `。 */
export function formatDisplayStem(stem: string | null | undefined, mod?: string | null): string {
  const raw = String(stem || '');
  const blankRe = /([^\s])(?:[ \t\u00a0]{3,}|\u3000{2,})([^\s])/g;
  let out = raw.replace(blankRe, '$1 ____ $2').replace(blankRe, '$1 ____ $2');
  const isFill = mod === 'yanyu' && /(?:画横线|划横线|依次填入|填入.*最恰当)/.test(out);
  if (isFill && !/_{2,}|（\s*）|\(\s*\)|【\s*】/.test(out)) {
    const cjkSpaceRe = /([\u4e00-\u9fff，、；：“”‘’《》])([ \t\u00a0\u3000]{1,2})([\u4e00-\u9fff])/g;
    out = out.replace(cjkSpaceRe, (m, a: string, _sp: string, b: string, off: number, full: string) => {
      if (full.slice(off + m.length - 1).startsWith('依次填入') || full.slice(off + m.length - 1).startsWith('填入')) {
        return m;
      }
      return `${a} ____ ${b}`;
    });
  }
  return out;
}

export function collectQuestionImageUrls(
  q: QuestionLike | null | undefined,
  toUrl: (u: string) => string = (u) => u
): string[] {
  if (!q || typeof q !== 'object') return [];
  const out: string[] = [];
  const seen = new Set<string>();
  const add = (raw: string) => {
    const u = toUrl(raw);
    if (u && !seen.has(u)) {
      seen.add(u);
      out.push(u);
    }
  };
  questionImages(q).forEach(add);
  let oi: unknown = q.option_imgs;
  if (typeof oi === 'string') {
    try {
      oi = JSON.parse(oi);
    } catch (e) {
      oi = null;
    }
  }
  if (oi && typeof oi === 'object') {
    Object.values(oi as Record<string, unknown>).forEach((v) => {
      if (Array.isArray(v)) {
        v.forEach((x) => {
          if (typeof x === 'string' && x.trim()) add(x.trim());
        });
      } else if (typeof v === 'string' && v.trim()) {
        add(v.trim());
      }
    });
  }
  return out;
}

const _preloaded = new Set<string>();
const _PRELOAD_MAX = 240;

/** 预热后续若干道题的题干与选项配图到小程序本地缓存，翻到图推/资料题时瞬开。 */
export function preloadQuestionImages(
  items: ReadonlyArray<QuestionLike> | null | undefined,
  fromIdx = 0,
  toUrl: (u: string) => string = (u) => u,
  count = 3
): string[] {
  if (!Array.isArray(items) || !items.length || count <= 0) return [];
  const start = Math.max(0, fromIdx | 0);
  const end = Math.min(items.length, start + count);
  const queued: string[] = [];
  for (let i = start; i < end; i++) {
    const urls = collectQuestionImageUrls(items[i], toUrl);
    for (const u of urls) {
      if (_preloaded.has(u)) continue;
      if (_preloaded.size >= _PRELOAD_MAX) _preloaded.clear();
      _preloaded.add(u);
      queued.push(u);
      if (typeof wx !== 'undefined' && typeof wx.getImageInfo === 'function') {
        wx.getImageInfo({ src: u, fail: () => undefined });
      }
    }
  }
  return queued;
}

export function _resetPreloadCacheForTest(): void {
  _preloaded.clear();
}
