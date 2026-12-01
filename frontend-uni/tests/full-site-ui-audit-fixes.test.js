// 全站 UI/UX 体检修复回归锁（P0 返回键层级、/tiku/* 卡片与题号、kg-card 箭头留白、错题本浮钮与 P1 共享组件）
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const REPO = join(ROOT, '..');
const read = (rel) => readFileSync(join(ROOT, rel), 'utf8');
const readRepo = (rel) => readFileSync(join(REPO, rel), 'utf8');

describe('P0：桌面子页返回按钮、/tiku/* 卡片排版、kg-card 箭头与错题本浮钮', () => {
  it('App.vue 保护 .uni-page-head-hd 层级与热区，且 .uni-page-head-bd pointer-events:none 避让宽屏居中标题层', () => {
    const app = read('src/App.vue');
    expect(app).toContain('.uni-page-head-hd,\n.uni-page-head-ft');
    expect(app).toMatch(/\.uni-page-head-hd[\s\S]*?z-index:\s*2/);
    expect(app).toMatch(/\.uni-page-head-bd\s*\{\s*pointer-events:\s*none;/);
    expect(app).toContain('.uni-page-head-hd .uni-page-head-btn');
    expect(app).toContain('calc((100vw - 1064px) / 2 + 56px)');
    expect(app).toContain('calc((100vw - 208px - 1064px) / 2 - 68px)');
    expect(app).toContain('.kg-card .kg-empty.is-compact');
    expect(app).toContain('.kg-card > .kg-sec:first-child');
  });

  it('kg-card 与 kg-module-card 为 chevron 预留 36px 右内边距，杜绝箭头压字', () => {
    const card = read('src/components/kg-card/kg-card.vue');
    const mod = read('src/components/kg-module-card/kg-module-card.vue');
    expect(card).toContain("'kg-card--chev': clickable && chevron");
    expect(card).toMatch(/\.kg-card--chev\s*\{\s*padding-right:\s*36px;\s*\}/);
    expect(mod).toMatch(/\.kg-mod--row\.kg-card--chev\s*\{\s*padding-right:\s*36px;\s*\}/);
  });

  it('backend/app/seo/common.py 修复 /tiku/daily 题号换行与卡片底边距膨胀', () => {
    const css = readRepo('backend/app/seo/common.py');
    expect(css).toContain('.card>:first-child{margin-top:0}.card>:last-child{margin-bottom:0}');
    expect(css).not.toMatch(/h2\{[^}]*display:flex/);
    expect(css).toContain('h2 .mdot{vertical-align:middle;margin-right:8px;margin-top:-2px}');
  });

  it('book.vue 修复移动端主辅栏之间 .fabspace 空白缝与折叠复盘卡对称间距', () => {
    const book = read('src/pages/book/book.vue');
    expect(book).toContain(".recap:not(.is-open) :deep(.kg-sec) { margin-bottom: 0; }");
    expect(book).toContain('.wrap.book :deep(.kg-two__main) .fabspace { height: 0; }');
    expect(book).toContain('.wrap.book :deep(.kg-two__aside) { padding-bottom: 92px; }');
  });
});

describe('P1/P2：共享组件与核心页面排版修复锁', () => {
  it('kg-action-bar 900px 切 sticky 并隐藏移动端答题卡图标；kg-two-col 为侧栏阴影留出负边距缓冲', () => {
    const abar = read('src/components/kg-action-bar/kg-action-bar.vue');
    const two = read('src/components/kg-two-col/kg-two-col.vue');
    expect(abar).toContain('@media (min-width: 900px)');
    expect(abar).not.toContain('@media (min-width: 1024px)');
    expect(two).toContain('margin: -8px -12px 0;');
    expect(two).toContain('padding: 8px 12px var(--sp-16);');
  });

  it('reminders.vue 使用官方答岸旗帜 Logo，不再手画单字「岸」方块', () => {
    const rem = read('src/pkgA/settings/reminders.vue');
    expect(rem).toContain('/static/brand/daan.svg');
    expect(rem).not.toContain('<text class="appico">岸</text>');
  });

  it('ask.vue 桌面空态隐藏冗余底部输入条并为拖拽区补齐内边距；exam/list 900-1199px 单列排卷卡', () => {
    const ask = read('src/pages/ask/ask.vue');
    const examList = read('src/pkgA/exam/list.vue');
    expect(ask).toContain('.wrap.ask.is-empty .askbar');
    expect(ask).toContain('padding: var(--sp-24) var(--sp-20);');
    expect(examList).toContain('@media (min-width: 900px) and (max-width: 1199px)');
  });
});
