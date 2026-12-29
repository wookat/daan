// 申论作答限字、考场倒计时、给定资料分段、原文高亮定位与二改逐句 Diff 工具

/** 贴近申论答题纸计字口径：去除换行与所有空白字符后计字（与后端 count_exam_chars 一致）。 */
export function countExamChars(s) {
  return String(s || '').replace(/\s+/g, '').length;
}

export function parseWordLimit(text) {
  const s = String(text || '');
  let m = s.match(/(?:不超过|不多于)\s*(\d+)\s*字/);
  if (m) return { label: '≤' + m[1] + '字', max: parseInt(m[1], 10) };
  m = s.match(/(\d+)\s*字以内/);
  if (m) return { label: '≤' + m[1] + '字', max: parseInt(m[1], 10) };
  m = s.match(/(\d+)\s*[～~—\-至]\s*(\d+)\s*字/);
  if (m) return { label: m[1] + '–' + m[2] + '字', max: parseInt(m[2], 10) };
  m = s.match(/(\d+)\s*字左右/);
  if (m) return { label: m[1] + '字左右', max: 0 };
  m = s.match(/不少于\s*(\d+)\s*字/);
  if (m) return { label: '≥' + m[1] + '字', max: 0 };
  return null;
}

/** 优先读取题目 rubric_meta 中的 word_min/word_max，无结构化元数据时退回题干正则解析。 */
export function resolveWordLimit(text, rubricMeta) {
  const wmin = Number(rubricMeta && rubricMeta.word_min) || 0;
  const wmax = Number(rubricMeta && rubricMeta.word_max) || 0;
  if (wmin > 0 && wmax > 0) {
    return { label: `${wmin}–${wmax}字`, min: wmin, max: wmax };
  }
  if (wmax > 0) {
    return { label: `≤${wmax}字`, min: 0, max: wmax };
  }
  if (wmin > 0) {
    return { label: `≥${wmin}字`, min: wmin, max: 0 };
  }
  const parsed = parseWordLimit(text);
  if (!parsed) return null;
  const s = String(text || '');
  const rangeM = s.match(/(\d+)\s*[～~—\-至]\s*(\d+)\s*字/);
  if (rangeM) return { ...parsed, min: parseInt(rangeM[1], 10) };
  const minM = s.match(/不少于\s*(\d+)\s*字/);
  if (minM) return { ...parsed, min: parseInt(minM[1], 10) };
  return parsed;
}

export function wordState(len, lim) {
  if (!lim) return '';
  if (lim.max && len > lim.max) return 'over';
  if (lim.min && len > 0 && len < lim.min) return 'under';
  if (lim.max && len >= lim.max * 0.9) return 'near';
  return '';
}

export function defaultTimerMinutes(qtype) {
  const qt = String(qtype || '');
  if (qt.includes('大作文')) return 60;
  if (qt.includes('贯彻执行')) return 35;
  if (qt.includes('综合分析') || qt.includes('提出对策')) return 25;
  return 20;
}

export function fmtCountdown(secs) {
  const s = Math.max(0, Math.floor(Number(secs) || 0));
  const mm = String(Math.floor(s / 60)).padStart(2, '0');
  const ss = String(s % 60).padStart(2, '0');
  return `${mm}:${ss}`;
}

const CN_MAP = { 一: 1, 二: 2, 三: 3, 四: 4, 五: 5, 六: 6, 七: 7, 八: 8, 九: 9, 十: 10 };

function cnToInt(tok) {
  if (/^\d+$/.test(tok)) return parseInt(tok, 10);
  if (CN_MAP[tok]) return CN_MAP[tok];
  if (tok.startsWith('十') && tok.length === 2 && CN_MAP[tok[1]]) return 10 + CN_MAP[tok[1]];
  return 0;
}

/** 将整篇给定资料按「材料1 / 给定资料1」拆成结构化片段，同时清洗抓取编号噪声如 材料1(308056)，严禁吞掉同行正文。 */
export function splitMaterialSections(raw) {
  const text = String(raw || '').trim();
  if (!text) return [];
  const re =
    /^[ \t]*(?:【(?:给定资料|资料|材料)[ \t]*([0-9]+|十[一二三四五六七八九]|[一二三四五六七八九十])(?:[（(]\d{4,}[)）])?】(?:[ \t]*[：:]?[ \t]*)|(?:给定资料|资料|材料)[ \t]*([0-9]+|十[一二三四五六七八九]|[一二三四五六七八九十])(?:[（(]\d{4,}[)）][ \t]*[：:]?[ \t]*|[ \t]*[：:][ \t]*|[ \t]+|(?=[ \t]*(?:\r?\n|$))))/gm;
  const matches = [];
  let m;
  while ((m = re.exec(text)) !== null) {
    const numTok = m[1] || m[2] || '';
    matches.push({ idx: m.index, len: m[0].length, no: cnToInt(numTok), head: m[0].trim() });
  }
  if (!matches.length) return [{ no: 0, title: '给定资料', body: text }];
  const out = [];
  if (matches[0].idx > 0) {
    const pre = text.slice(0, matches[0].idx).trim();
    if (pre) out.push({ no: 0, title: '背景说明', body: pre });
  }
  for (let i = 0; i < matches.length; i++) {
    const cur = matches[i];
    const end = i + 1 < matches.length ? matches[i + 1].idx : text.length;
    const body = text.slice(cur.idx + cur.len, end).trim();
    const title = cur.no > 0 ? `给定资料 ${cur.no}` : cur.head.replace(/[（(]\d{4,}[)）]/g, '');
    out.push({ no: cur.no, title, body });
  }
  return out;
}

/** 缺少 rubric_meta 时，从题干正则兜底解析「给定资料 X / 材料1-3 / 资料二、四」引用的材料编号。 */
export function parseMaterialRefsFromQuestion(questionText) {
  const q = String(questionText || '');
  if (!q) return [];
  const refs = new Set();
  const rangeRe =
    /(?:给定资料|资料|材料)\s*[“"「]?([0-9]+|十[一二三四五六七八九]|[一二三四五六七八九十])\s*[-—～~至]\s*([0-9]+|十[一二三四五六七八九]|[一二三四五六七八九十])/g;
  let m;
  while ((m = rangeRe.exec(q)) !== null) {
    const a = cnToInt(m[1]);
    const b = cnToInt(m[2]);
    if (a >= 1 && b >= a && b <= 15) {
      for (let n = a; n <= b; n++) refs.add(n);
    }
  }
  const listRe =
    /(?:给定资料|资料|材料)\s*[“"「]?((?:[0-9]+|十[一二三四五六七八九]|[一二三四五六七八九十])(?:[、，,和与](?:[0-9]+|十[一二三四五六七八九]|[一二三四五六七八九十]))*)/g;
  while ((m = listRe.exec(q)) !== null) {
    const toks = m[1].match(/[0-9]+|十[一二三四五六七八九]|[一二三四五六七八九十]/g) || [];
    for (const tok of toks) {
      const n = cnToInt(tok);
      if (n >= 1 && n <= 15) refs.add(n);
    }
  }
  return Array.from(refs).sort((a, b) => a - b);
}

/** 将文本按目标引文拆成高亮片段 [{ text, hit }]，用于左侧材料精准标黄溯源。 */
export function buildHighlightParts(text, quote) {
  const src = String(text || '');
  const q = String(quote || '').trim();
  if (!src || !q || q.length < 4) return [{ text: src, hit: false }];
  // 先尝试全文精确命中，再尝试取最长中文子句命中
  let needle = q;
  let pos = src.indexOf(needle);
  if (pos < 0) {
    const segs = q.split(/[，。；、：“”"…（）()\s]+/).filter((s) => s.length >= 4).sort((a, b) => b.length - a.length);
    for (const seg of segs) {
      const p = src.indexOf(seg);
      if (p >= 0) {
        needle = seg;
        pos = p;
        break;
      }
    }
  }
  if (pos < 0) return [{ text: src, hit: false }];
  const out = [];
  if (pos > 0) out.push({ text: src.slice(0, pos), hit: false });
  out.push({ text: src.slice(pos, pos + needle.length), hit: true });
  if (pos + needle.length < src.length) out.push({ text: src.slice(pos + needle.length), hit: false });
  return out;
}

/** 从批改报告提取所有遗漏或部分命中的采分点，供「二改提分」常驻提醒条使用。 */
export function missedPointsOf(report) {
  if (!report || !Array.isArray(report.point_hits)) return [];
  return report.point_hits.filter((p) => p && (p.status === 'miss' || p.status === 'partial'));
}

function splitDiffUnits(text) {
  const src = String(text || '').trim();
  if (!src) return [];
  const out = [];
  for (const line of src.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    const segs = trimmed.match(/[^。！？；]+[。！？；]?/g) || [trimmed];
    for (const s of segs) {
      const t = s.trim();
      if (t) out.push(t);
    }
  }
  return out;
}

/** 轻量句级 LCS Diff：用于二改记录对照一稿与二稿的增删改句。 */
export function diffSentences(prevText, nextText) {
  const a = splitDiffUnits(prevText);
  const b = splitDiffUnits(nextText);
  const n = a.length;
  const m = b.length;
  if (!n && !m) return [];
  if (!n) return b.map((text) => ({ type: 'add', text }));
  if (!m) return a.map((text) => ({ type: 'del', text }));

  const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      if (a[i] === b[j]) dp[i][j] = dp[i + 1][j + 1] + 1;
      else dp[i][j] = dp[i + 1][j] >= dp[i][j + 1] ? dp[i + 1][j] : dp[i][j + 1];
    }
  }
  const rows = [];
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    if (a[i] === b[j]) {
      rows.push({ type: 'same', text: a[i] });
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      rows.push({ type: 'del', text: a[i] });
      i++;
    } else {
      rows.push({ type: 'add', text: b[j] });
      j++;
    }
  }
  while (i < n) rows.push({ type: 'del', text: a[i++] });
  while (j < m) rows.push({ type: 'add', text: b[j++] });
  return rows;
}
