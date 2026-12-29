import { describe, it, expect } from 'vitest';
import {
  countExamChars,
  parseWordLimit,
  resolveWordLimit,
  wordState,
  defaultTimerMinutes,
  fmtCountdown,
  splitMaterialSections,
  parseMaterialRefsFromQuestion,
  buildHighlightParts,
  missedPointsOf,
  diffSentences,
} from '../src/shenlun/shenlun-words.js';

describe('shenlun-words countExamChars', () => {
  it('去空白与换行计字（与后端 count_exam_chars 一致）', () => {
    expect(countExamChars('一、绿色转型。\n  加快  发展\t123')).toBe(14);
    expect(countExamChars('  \n\t ')).toBe(0);
    expect(countExamChars(null)).toBe(0);
  });
});

describe('shenlun-words parseWordLimit & resolveWordLimit', () => {
  it('不超过N字 与 N字以内', () => {
    expect(parseWordLimit('要求：不超过 300 字。')).toEqual({ label: '≤300字', max: 300 });
    expect(parseWordLimit('要求：300字以内。')).toEqual({ label: '≤300字', max: 300 });
  });
  it('区间：全角～/半角-/至', () => {
    expect(parseWordLimit('字数1000～1200字')).toEqual({ label: '1000–1200字', max: 1200 });
    expect(parseWordLimit('800-1000字')).toEqual({ label: '800–1000字', max: 1000 });
    expect(parseWordLimit('500至600字')).toEqual({ label: '500–600字', max: 600 });
  });
  it('N字左右：只展示不判色', () => {
    expect(parseWordLimit('200字左右')).toEqual({ label: '200字左右', max: 0 });
  });
  it('不少于N字：只展示不判色', () => {
    expect(parseWordLimit('不少于800字')).toEqual({ label: '≥800字', max: 0 });
  });
  it('无字数要求返回 null', () => {
    expect(parseWordLimit('谈谈你的理解。')).toBeNull();
    expect(parseWordLimit('')).toBeNull();
    expect(parseWordLimit(null)).toBeNull();
  });
  it('resolveWordLimit 优先采用 rubric_meta 中的 word_min/word_max', () => {
    expect(resolveWordLimit('不超过200字', { word_min: 1000, word_max: 1200 })).toEqual({
      label: '1000–1200字',
      min: 1000,
      max: 1200,
    });
    expect(resolveWordLimit('谈谈看法', { word_min: 0, word_max: 300 })).toEqual({
      label: '≤300字',
      min: 0,
      max: 300,
    });
    expect(resolveWordLimit('要求：300字以内', null)).toEqual({ label: '≤300字', max: 300 });
    expect(resolveWordLimit('不少于800字', null)).toEqual({ label: '≥800字', max: 0, min: 800 });
  });
});

describe('shenlun-words wordState', () => {
  const lim = { label: '≤300字', max: 300 };
  it('over/near/under/空 边界', () => {
    expect(wordState(301, lim)).toBe('over');
    expect(wordState(300, lim)).toBe('near');
    expect(wordState(270, lim)).toBe('near');
    expect(wordState(269, lim)).toBe('');
    expect(wordState(500, { label: '1000–1200字', min: 1000, max: 1200 })).toBe('under');
    expect(wordState(0, { label: '1000–1200字', min: 1000, max: 1200 })).toBe('');
  });
  it('无显式上限不判色', () => {
    expect(wordState(9999, { label: '200字左右', max: 0 })).toBe('');
    expect(wordState(10, null)).toBe('');
  });
});

describe('shenlun 2.0 考场工具函数', () => {
  it('题型默认倒计时与格式化', () => {
    expect(defaultTimerMinutes('大作文')).toBe(60);
    expect(defaultTimerMinutes('贯彻执行')).toBe(35);
    expect(defaultTimerMinutes('提出对策')).toBe(25);
    expect(defaultTimerMinutes('归纳概括')).toBe(20);
    expect(fmtCountdown(125)).toBe('02:05');
    expect(fmtCountdown(0)).toBe('00:00');
  });

  it('给定资料分段与噪声编号清洗', () => {
    const secs = splitMaterialSections('材料1(308056)\n内容一。\n\n材料2(308057)\n内容二。');
    expect(secs).toHaveLength(2);
    expect(secs[0]).toEqual({ no: 1, title: '给定资料 1', body: '内容一。' });
    expect(secs[1]).toEqual({ no: 2, title: '给定资料 2', body: '内容二。' });
  });

  it('P0-4 同行冒号正文 100% 保留，不吞首段前 20 字且不误切段内引用', () => {
    const raw =
      '材料1：近年来我省大力推进制造业绿色转型升级，加快构建绿色制造体系。\n材料1中提到传统工厂改造经验。\n\n【给定资料2】：某市坚持数字赋能基层治理。';
    const secs = splitMaterialSections(raw);
    expect(secs).toHaveLength(2);
    expect(secs[0].no).toBe(1);
    expect(secs[0].body).toBe(
      '近年来我省大力推进制造业绿色转型升级，加快构建绿色制造体系。\n材料1中提到传统工厂改造经验。',
    );
    expect(secs[1]).toEqual({ no: 2, title: '给定资料 2', body: '某市坚持数字赋能基层治理。' });
  });

  it('parseMaterialRefsFromQuestion 兜底解析题干材料编号', () => {
    expect(parseMaterialRefsFromQuestion('根据给定资料1，概括主要做法。')).toEqual([1]);
    expect(parseMaterialRefsFromQuestion('结合给定资料2-4和资料六，谈谈理解。')).toEqual([2, 3, 4, 6]);
    expect(parseMaterialRefsFromQuestion('结合材料一、三写一篇文章。')).toEqual([1, 3]);
    expect(parseMaterialRefsFromQuestion('谈谈你的看法。')).toEqual([]);
  });

  it('原文引文标黄定位（精确命中 + 最长子句容错）', () => {
    const p1 = buildHighlightParts('厂区种植5000多株乡土阔叶树，建设垂直绿墙。', '建设垂直绿墙');
    expect(p1.some((x) => x.hit && x.text === '建设垂直绿墙')).toBe(true);
    const p2 = buildHighlightParts('屋顶光伏年发电91万千瓦时，实现余电上网。', '屋顶光伏年发电91万千瓦时；另有其他');
    expect(p2.some((x) => x.hit && x.text === '屋顶光伏年发电91万千瓦时')).toBe(true);
  });

  it('提取遗漏与部分命中采分点供二改模式使用', () => {
    const missed = missedPointsOf({
      point_hits: [
        { id: 'P1', status: 'hit', category: '环境绿' },
        { id: 'P2', status: 'partial', category: '能源绿' },
        { id: 'P3', status: 'miss', category: '办公绿' },
      ],
    });
    expect(missed.map((x) => x.id)).toEqual(['P2', 'P3']);
  });

  it('diffSentences 轻量句级增删对比', () => {
    const rows = diffSentences('一、推进绿色改造。二、降低能耗。', '一、推进绿色改造。二、建设屋顶光伏实现余电上网。三、推广无纸化办公。');
    expect(rows).toEqual([
      { type: 'same', text: '一、推进绿色改造。' },
      { type: 'del', text: '二、降低能耗。' },
      { type: 'add', text: '二、建设屋顶光伏实现余电上网。' },
      { type: 'add', text: '三、推广无纸化办公。' },
    ]);
  });
});
