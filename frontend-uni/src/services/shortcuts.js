// 自定义键盘快捷键纯逻辑与持久化（练习 / 模考 / 错题复习共用）
const STORAGE_KEY = 'kgShortcuts';

export const SHORTCUT_ACTIONS = [
  { key: 'optA', label: '选择 A' },
  { key: 'optB', label: '选择 B' },
  { key: 'optC', label: '选择 C' },
  { key: 'optD', label: '选择 D' },
  { key: 'prev', label: '上一题' },
  { key: 'next', label: '下一题' },
  { key: 'confirm', label: '确认 / 下一题' },
  { key: 'scratch', label: '透明草稿本' },
  { key: 'exclude', label: '标为已会（排除）' },
];

export const SHORTCUT_PRESETS = {
  default: {
    id: 'default',
    label: '默认',
    desc: 'A–D 选答 · ←/→ 切题 · G 草稿本',
    map: {
      optA: 'a',
      optB: 'b',
      optC: 'c',
      optD: 'd',
      prev: 'ArrowLeft',
      next: 'ArrowRight',
      confirm: 'Enter',
      scratch: 'g',
      exclude: 'x',
    },
  },
  leftHand: {
    id: 'leftHand',
    label: '左手单手',
    desc: '1–4 选答 · A/D 切题 · W 草稿本',
    map: {
      optA: '1',
      optB: '2',
      optC: '3',
      optD: '4',
      prev: 'a',
      next: 'd',
      confirm: 'Enter',
      scratch: 'w',
      exclude: 'e',
    },
  },
  numpad: {
    id: 'numpad',
    label: '数字选答',
    desc: '1–4 选答 · ←/→ 切题 · G 草稿本',
    map: {
      optA: '1',
      optB: '2',
      optC: '3',
      optD: '4',
      prev: 'ArrowLeft',
      next: 'ArrowRight',
      confirm: 'Enter',
      scratch: 'g',
      exclude: 'x',
    },
  },
};

const RESERVED_KEYS = new Set([
  'Escape',
  'Tab',
  'Meta',
  'Control',
  'Alt',
  'Shift',
  'CapsLock',
  'Dead',
  'Process',
  'Unidentified',
  '?',
  '/',
]);

const SPECIAL_KEYS = new Set([
  'Enter',
  ' ',
  'ArrowLeft',
  'ArrowRight',
  'ArrowUp',
  'ArrowDown',
  'Backspace',
]);

export function normalizeKey(rawKey) {
  if (typeof rawKey !== 'string' || !rawKey) return '';
  if (RESERVED_KEYS.has(rawKey)) return '';
  if (SPECIAL_KEYS.has(rawKey)) return rawKey;
  if (rawKey.length === 1) {
    const ch = rawKey.toLowerCase();
    if (/^[a-z0-9[\];',.`\-=]$/.test(ch)) return ch;
  }
  return '';
}

export function formatKeyLabel(k) {
  if (!k) return '未设';
  const labels = {
    ArrowLeft: '←',
    ArrowRight: '→',
    ArrowUp: '↑',
    ArrowDown: '↓',
    ' ': 'Space',
    Enter: 'Enter',
    Backspace: '⌫',
  };
  if (labels[k]) return labels[k];
  return k.length === 1 ? k.toUpperCase() : k;
}

export function normalizeShortcutMap(raw) {
  const base = { ...SHORTCUT_PRESETS.default.map };
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return base;
  const used = new Set();
  const out = {};
  for (const { key } of SHORTCUT_ACTIONS) {
    const nk = normalizeKey(raw[key]);
    if (nk && !used.has(nk)) {
      out[key] = nk;
      used.add(nk);
    }
  }
  for (const { key } of SHORTCUT_ACTIONS) {
    if (!out[key]) {
      const fb = base[key];
      out[key] = used.has(fb) ? '' : fb;
      if (out[key]) used.add(out[key]);
    }
  }
  return out;
}

export function bindShortcutKey(currentMap, action, rawKey) {
  const map = normalizeShortcutMap(currentMap);
  if (!SHORTCUT_ACTIONS.some((a) => a.key === action)) {
    return { ok: false, reason: 'invalid_action', map };
  }
  const nk = normalizeKey(rawKey);
  if (!nk) {
    return { ok: false, reason: 'reserved_or_invalid', map };
  }
  const prevKey = map[action];
  if (prevKey === nk) return { ok: true, map, swappedWith: null };
  const conflict = SHORTCUT_ACTIONS.find((a) => a.key !== action && map[a.key] === nk);
  const next = { ...map, [action]: nk };
  if (conflict) {
    next[conflict.key] = prevKey || '';
  }
  return { ok: true, map: next, swappedWith: conflict ? conflict.key : null };
}

export function matchShortcut(event, currentMap) {
  if (!event || event.metaKey || event.ctrlKey || event.altKey) return null;
  const nk = normalizeKey(event.key);
  if (!nk) return null;
  const map = currentMap || SHORTCUT_PRESETS.default.map;
  for (const { key } of SHORTCUT_ACTIONS) {
    if (map[key] && map[key] === nk) return key;
  }
  return null;
}

export function detectPreset(currentMap) {
  const map = normalizeShortcutMap(currentMap);
  for (const preset of Object.values(SHORTCUT_PRESETS)) {
    const same = SHORTCUT_ACTIONS.every(({ key }) => map[key] === preset.map[key]);
    if (same) return preset.id;
  }
  return 'custom';
}

export function loadShortcuts() {
  try {
    if (typeof uni !== 'undefined' && typeof uni.getStorageSync === 'function') {
      const saved = uni.getStorageSync(STORAGE_KEY);
      if (saved && typeof saved === 'object') return normalizeShortcutMap(saved);
    }
  } catch (e) { /* ignore */ }
  return { ...SHORTCUT_PRESETS.default.map };
}

export function saveShortcuts(map) {
  const normalized = normalizeShortcutMap(map);
  try {
    if (typeof uni !== 'undefined' && typeof uni.setStorageSync === 'function') {
      uni.setStorageSync(STORAGE_KEY, normalized);
    }
  } catch (e) { /* ignore */ }
  return normalized;
}
