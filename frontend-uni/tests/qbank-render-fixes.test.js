import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import {
  questionImages,
  optionImages,
  hasTuPlaceholder,
  sanitizeTuDisplay,
  appendRetryParam,
  collectQuestionImageUrls,
  preloadQuestionImages,
  _resetPreloadCacheForTest,
} from '../src/utils/q-imgs.js';

const read = (rel) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), 'utf8');

describe('q-imgs multi-image & [图] display helpers', () => {
  it('merges images[] and single image without duplicates', () => {
    expect(questionImages(null)).toEqual([]);
    expect(questionImages({ image: '/qimg/a.png' })).toEqual(['/qimg/a.png']);
    expect(questionImages({ image: '/qimg/a.png', images: ['/qimg/a.png', '/qimg/b.png'] })).toEqual([
      '/qimg/a.png',
      '/qimg/b.png',
    ]);
  });

  it('extracts optionImages from dict or JSON string', () => {
    expect(optionImages({ option_imgs: { A: ['/qimg/oa.png'] } }, 'A')).toEqual(['/qimg/oa.png']);
    expect(optionImages({ option_imgs: '{"B":"/qimg/ob.png"}' }, 'B')).toEqual(['/qimg/ob.png']);
    expect(optionImages({ option_imgs: '{}' }, 'C')).toEqual([]);
  });

  it('detects and sanitizes [图] placeholder cleanly', () => {
    expect(hasTuPlaceholder('根据公式[图]计算')).toBe(true);
    expect(hasTuPlaceholder('干净解析')).toBe(false);
    expect(sanitizeTuDisplay('年均增长量[图]，可得[图]')).toBe('年均增长量（公式），可得（公式）');
  });

  it('appends cache-busting retry param cleanly without touching data/blob URLs', () => {
    expect(appendRetryParam('/qimg/a.png', 0)).toBe('/qimg/a.png');
    expect(appendRetryParam('/qimg/a.png', 1)).toBe('/qimg/a.png?_r=1');
    expect(appendRetryParam('/qimg/a.png?v=2', 2)).toBe('/qimg/a.png?v=2&_r=2');
    expect(appendRetryParam('/qimg/a.png?_r=1', 2)).toBe('/qimg/a.png?_r=2');
    expect(appendRetryParam('data:image/png;base64,abc', 2)).toBe('data:image/png;base64,abc');
  });

  it('preloads upcoming question stem and option images with deduplication', () => {
    _resetPreloadCacheForTest();
    const items = [
      { image: '/qimg/1.png' },
      { image: '/qimg/2.png', images: ['/qimg/2.png', '/qimg/2b.png'], option_imgs: { A: ['/qimg/2a.png'] } },
      { image: '/qimg/3.png' },
    ];
    expect(collectQuestionImageUrls(items[1], (p) => 'https://example.com' + p)).toEqual([
      'https://example.com/qimg/2.png',
      'https://example.com/qimg/2b.png',
      'https://example.com/qimg/2a.png',
    ]);
    const queued = preloadQuestionImages(items, 1, (p) => 'https://example.com' + p, 2);
    expect(queued).toEqual([
      'https://example.com/qimg/2.png',
      'https://example.com/qimg/2b.png',
      'https://example.com/qimg/2a.png',
      'https://example.com/qimg/3.png',
    ]);
    // Second call for same window skips already-preloaded URLs
    expect(preloadQuestionImages(items, 1, (p) => 'https://example.com' + p, 2)).toEqual([]);
  });
});

describe('root-cause frontend image & explanation rendering contracts', () => {
  it('kg-fit-img provides light canvas, loading indicator, timeout auto-retry, and error retry', () => {
    const src = read('../src/components/kg-fit-img/kg-fit-img.vue');
    expect(src).toContain('background: var(--on-brand)');
    expect(src).toContain('图片加载中…');
    expect(src).toContain('网络较慢，正在重试加载图片…');
    expect(src).toContain('appendRetryParam');
    expect(src).toContain('beforeUnmount');
    expect(src).toContain('@error="onError"');
    expect(src).toContain('点击重试');
  });

  it('practice.vue hides per-question 图源 credit and preloads upcoming images', () => {
    const src = read('../src/pages/practice/practice.vue');
    expect(src).not.toContain('图源：');
    expect(src).toContain('preloadQuestionImages');
    expect(src).toContain('schedulePreloadImages');
  });

  it('kg-question-card and kg-option-group key kg-fit-img by src', () => {
    expect(read('../src/components/kg-question-card/kg-question-card.vue')).toContain(':key="src + \'-\' + i"');
    expect(read('../src/components/kg-option-group/kg-option-group.vue')).toContain(':key="src + \'-\' + si"');
  });

  it('kg-analysis-card replaces [图] and shows AI explain guidance note', () => {
    const src = read('../src/components/kg-analysis-card/kg-analysis-card.vue');
    expect(src).toContain('hasTuPlaceholder');
    expect(src).toContain('sanitizeTuDisplay');
    expect(src).toContain('AI 详解本题');
  });

  it('favorites.vue and discuss.vue render question images and option_imgs', () => {
    const fav = read('../src/pkgA/social/favorites.vue');
    expect(fav).toContain('qImgs(it)');
    expect(fav).toContain('oImgs(it, k)');
    expect(fav).toContain('<kg-fit-img');

    const disc = read('../src/pkgA/social/discuss.vue');
    expect(disc).toContain('qImgs');
    expect(disc).toContain('oImgs(k)');
    expect(disc).toContain('<kg-fit-img');
  });

  it('all primary question views wire multi-image questionImages and book.vue shows source_disabled badge', () => {
    for (const rel of [
      '../src/pages/practice/practice.vue',
      '../src/pkgA/exam/exam.vue',
      '../src/pkgA/exam/report.vue',
      '../src/pkgA/pk/pk.vue',
      '../src/pkgA/share/share-q.vue',
      '../src/pkgA/search/search.vue',
      '../src/pkgA/stats/practice-history.vue',
    ]) {
      expect(read(rel), rel).toContain('questionImages');
    }
    const book = read('../src/pages/book/book.vue');
    expect(book).toContain('m.source_disabled');
    expect(book).toContain('原题已勘误');
    expect(book).toContain('cur.images');
    expect(book).toContain('m.images');
  });
});
