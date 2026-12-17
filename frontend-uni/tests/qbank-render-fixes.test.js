import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import {
  questionImages,
  optionImages,
  hasTuPlaceholder,
  sanitizeTuDisplay,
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
});

describe('root-cause frontend image & explanation rendering contracts', () => {
  it('kg-fit-img provides light canvas for dark-mode transparent PNGs and error retry', () => {
    const src = read('../src/components/kg-fit-img/kg-fit-img.vue');
    expect(src).toContain('background: var(--on-brand)');
    expect(src).toContain('@error="onError"');
    expect(src).toContain('点击重试');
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
