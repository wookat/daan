// Task 3：自定义快捷键系统（预设切换、单键录制冲突交换、大小写/方向键规范化、三页接线源锁）
import { describe, it, expect, beforeEach } from 'vitest';
import { readFileSync } from 'node:fs';
import {
  SHORTCUT_PRESETS,
  SHORTCUT_ACTIONS,
  normalizeKey,
  formatKeyLabel,
  normalizeShortcutMap,
  bindShortcutKey,
  matchShortcut,
  detectPreset,
  loadShortcuts,
  saveShortcuts,
} from '../src/services/shortcuts.js';

const read = (rel) => readFileSync(new URL(rel, import.meta.url), 'utf8');

describe('Task 3.1: shortcuts.js 纯逻辑与预设', () => {
  beforeEach(() => {
    const store = {};
    globalThis.uni = {
      getStorageSync: (k) => store[k],
      setStorageSync: (k, v) => { store[k] = v; },
    };
  });

  it('内置左手单手预设（1234 选答 + A/D 切题）与默认预设准确匹配事件', () => {
    const lh = SHORTCUT_PRESETS.leftHand.map;
    expect(matchShortcut({ key: '1' }, lh)).toBe('optA');
    expect(matchShortcut({ key: '2' }, lh)).toBe('optB');
    expect(matchShortcut({ key: '3' }, lh)).toBe('optC');
    expect(matchShortcut({ key: '4' }, lh)).toBe('optD');
    expect(matchShortcut({ key: 'a' }, lh)).toBe('prev');
    expect(matchShortcut({ key: 'A' }, lh)).toBe('prev');
    expect(matchShortcut({ key: 'd' }, lh)).toBe('next');
    expect(matchShortcut({ key: 'D' }, lh)).toBe('next');
    expect(matchShortcut({ key: 'Enter' }, lh)).toBe('confirm');
    expect(matchShortcut({ key: 'w' }, lh)).toBe('scratch');
    expect(detectPreset(lh)).toBe('leftHand');

    // 修饰键按下时不误触发
    expect(matchShortcut({ key: '1', ctrlKey: true }, lh)).toBeNull();
    expect(matchShortcut({ key: 'a', metaKey: true }, lh)).toBeNull();
  });

  it('bindShortcutKey 拦截保留键并在键位冲突时自动互换而非留空', () => {
    const base = normalizeShortcutMap(SHORTCUT_PRESETS.default.map);
    expect(bindShortcutKey(base, 'optA', 'Escape').ok).toBe(false);
    expect(bindShortcutKey(base, 'optA', 'Tab').ok).toBe(false);
    expect(bindShortcutKey(base, 'optA', '?').ok).toBe(false);

    // 把 prev 绑定为 A（原本 optA 占用 A）→ 互换，prev=a 且 optA=ArrowLeft
    const res = bindShortcutKey(base, 'prev', 'A');
    expect(res.ok).toBe(true);
    expect(res.swappedWith).toBe('optA');
    expect(res.map.prev).toBe('a');
    expect(res.map.optA).toBe('ArrowLeft');
    expect(detectPreset(res.map)).toBe('custom');
  });

  it('saveShortcuts 与 loadShortcuts 持久往返并对损坏存储安全回退默认', () => {
    saveShortcuts(SHORTCUT_PRESETS.leftHand.map);
    expect(loadShortcuts()).toEqual(SHORTCUT_PRESETS.leftHand.map);

    globalThis.uni.setStorageSync('kgShortcuts', 'corrupted');
    expect(loadShortcuts()).toEqual(SHORTCUT_PRESETS.default.map);
  });

  it('formatKeyLabel 与 normalizeKey 输出友好展示文案', () => {
    expect(normalizeKey('B')).toBe('b');
    expect(normalizeKey('ArrowLeft')).toBe('ArrowLeft');
    expect(formatKeyLabel('ArrowLeft')).toBe('←');
    expect(formatKeyLabel('ArrowRight')).toBe('→');
    expect(formatKeyLabel(' ')).toBe('Space');
    expect(formatKeyLabel('a')).toBe('A');
    expect(SHORTCUT_ACTIONS.length).toBeGreaterThanOrEqual(8);
  });
});

describe('Task 3.2: 练习/模考/错题复习均接入自定义快捷键且不封杀 iPad 竖屏外接键盘', () => {
  it('practice.vue、book.vue、exam.vue 全部调用 matchShortcut 且放开 innerWidth < 1024 限制', () => {
    const prac = read('../src/pages/practice/practice.vue');
    const book = read('../src/pages/book/book.vue');
    const exam = read('../src/pkgA/exam/exam.vue');

    for (const [name, src] of [['practice', prac], ['book', book], ['exam', exam]]) {
      expect(src, name).toContain('matchShortcut');
      expect(src, name).toContain('loadShortcuts');
    }
    expect(prac).toContain('<kg-shortcut-sheet');
    expect(book).toContain('<kg-shortcut-sheet');
    // 放开 iPad 竖屏（768px）外接键盘限制
    expect(prac.slice(prac.indexOf('onPKeydown(e)'), prac.indexOf('onPKeydown(e)') + 400)).not.toContain('innerWidth < 1024');
    expect(exam.slice(exam.indexOf('onExKeydown(e)'), exam.indexOf('onExKeydown(e)') + 400)).not.toContain('innerWidth < 1024');
    expect(book.slice(book.indexOf('onKeydown(e)'), book.indexOf('onKeydown(e)') + 400)).not.toContain('innerWidth < 1024');
  });
});
