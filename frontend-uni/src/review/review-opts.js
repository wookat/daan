// 复习作答卡选项行（fail-closed 纯函数）：/api/review 联查题库时 question_text 只剩规范题干、
// 选项在结构化 options 里，作答卡必须把选项文本铺出来；无结构化选项（手录/加练/时政）退回裸字母。

const LETTERS = ['A', 'B', 'C', 'D'];

/** 复习条目 → [{ k, t, imgs? }]；无图时保持 { k, t } 兼容旧契约，有 option_imgs 时附带 imgs。 */
export function reviewOptions(cur) {
  const o = cur && typeof cur === 'object' ? cur.options : null;
  const oi = cur && typeof cur === 'object' && cur.option_imgs && typeof cur.option_imgs === 'object' && !Array.isArray(cur.option_imgs)
    ? cur.option_imgs
    : null;
  const imgsOf = (k) => {
    const arr = oi && Array.isArray(oi[k]) ? oi[k].filter((x) => typeof x === 'string' && x.trim()) : [];
    return arr.length ? arr : null;
  };
  const validObj = o && typeof o === 'object' && !Array.isArray(o);
  const keySet = new Set();
  if (validObj) {
    for (const k of Object.keys(o)) {
      if (/^[A-Z]$/.test(k) && typeof o[k] === 'string' && o[k].trim()) keySet.add(k);
    }
  }
  if (oi) {
    for (const k of Object.keys(oi)) {
      if (/^[A-Z]$/.test(k) && imgsOf(k)) keySet.add(k);
    }
  }
  const ks = [...keySet].sort();
  if (ks.length >= 2) {
    return ks.map((k) => {
      const t = validObj && typeof o[k] === 'string' ? o[k].trim() : '';
      const imgs = imgsOf(k);
      return imgs ? { k, t, imgs } : { k, t };
    });
  }
  return LETTERS.map((k) => {
    const imgs = imgsOf(k);
    return imgs ? { k, t: '', imgs } : { k, t: '' };
  });
}

/** 选项是否需要整行铺出（有任一非空文本或选项配图）。 */
export function reviewOptionsFull(opts) {
  return Array.isArray(opts) && opts.some((x) => x && (x.t || (Array.isArray(x.imgs) && x.imgs.length > 0)));
}

// 答案字母统一归一化：仅保留 A–D 大写字母、去重并按字母升序排列（空/无字母返回 ''）
export function normAnswerLetters(s) {
  const raw = String(s || '').toUpperCase().replace(/[^A-D]/g, '');
  return raw ? [...new Set(raw)].sort().join('') : '';
}

// 正确答案归一化：从字段文本提取 A–D 字母集（多选排序去重），无字母返回 null
export function extractLetter(s) {
  return normAnswerLetters(s) || null;
}
