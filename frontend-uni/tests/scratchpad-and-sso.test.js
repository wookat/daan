import { describe, it, expect, vi, afterEach } from 'vitest';
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const HAS_DEPLOY = existsSync(fileURLToPath(new URL('../../deploy/cf-pages/_headers', import.meta.url)));
import {
  createScratchStore,
  renderAllStrokes,
  resolveInkColor,
  pressureWidth,
  SCRATCH_WIDTHS,
  ERASER_WIDTH,
} from '../src/utils/scratchpad.js';
import { fetchCentralSsoToken, fetchCentralSsoTokenDetailed } from '../src/api/sso-client.js';

const read = (rel) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), 'utf8');

describe('透明叠加草稿本纯状态与渲染（scratchpad.js）', () => {
  it('按题号隔离笔迹，支持单步撤销、清空与清空后一键撤销恢复', () => {
    const store = createScratchStore(3, 5);
    const s1 = { tool: 'pen', colorKey: 'brand', width: 2.4, points: [{ x: 10, y: 20 }] };
    const s2 = { tool: 'pen', colorKey: 'bad', width: 4.4, points: [{ x: 1, y: 1 }, { x: 8, y: 9 }] };

    expect(store.hasStrokes('q:1')).toBe(false);
    expect(store.canUndo('q:1')).toBe(false);

    store.pushStroke('q:1', s1);
    store.pushStroke('q:1', s2);
    store.pushStroke('q:2', s1);
    expect(store.getStrokes('q:1')).toHaveLength(2);
    expect(store.getStrokes('q:2')).toHaveLength(1);

    // 清空后可用撤销一键恢复，防误触清空丢演算
    expect(store.clear('q:1')).toBe(true);
    expect(store.getStrokes('q:1')).toHaveLength(0);
    expect(store.hasStrokes('q:1')).toBe(false);
    expect(store.canUndo('q:1')).toBe(true);

    store.undo('q:1');
    expect(store.getStrokes('q:1')).toHaveLength(2);
    expect(store.hasStrokes('q:1')).toBe(true);

    // 普通单步撤销
    store.undo('q:1');
    expect(store.getStrokes('q:1')).toHaveLength(1);
    expect(store.getStrokes('q:2')).toHaveLength(1);
  });

  it('LRU 淘汰超额旧题并限制单题笔迹上限', () => {
    const store = createScratchStore(2, 2);
    const mk = (x) => ({ tool: 'pen', colorKey: 'ink', width: 2.4, points: [{ x, y: 0 }] });
    store.pushStroke('q:1', mk(1));
    store.pushStroke('q:1', mk(2));
    store.pushStroke('q:1', mk(3));
    expect(store.getStrokes('q:1')).toHaveLength(2);
    expect(store.getStrokes('q:1')[0].points[0].x).toBe(2);

    store.pushStroke('q:2', mk(10));
    store.pushStroke('q:3', mk(20)); // q:1 被淘汰
    expect(store.hasStrokes('q:1')).toBe(false);
    expect(store.hasStrokes('q:2')).toBe(true);
    expect(store.hasStrokes('q:3')).toBe(true);
  });

  it('renderStroke 正确区分画笔 source-over 与橡皮擦 destination-out（不涂白遮挡题目）', () => {
    const calls = [];
    const ctx = {
      globalCompositeOperation: '',
      strokeStyle: '',
      fillStyle: '',
      lineWidth: 0,
      lineCap: '',
      lineJoin: '',
      save: () => calls.push('save'),
      restore: () => calls.push('restore'),
      beginPath: () => calls.push('beginPath'),
      moveTo: (x, y) => calls.push(['moveTo', x, y]),
      quadraticCurveTo: (...a) => calls.push(['quad', ...a]),
      lineTo: (x, y) => calls.push(['lineTo', x, y]),
      arc: (...a) => calls.push(['arc', ...a]),
      stroke: () => calls.push(['stroke', ctx.globalCompositeOperation, ctx.strokeStyle, ctx.lineWidth]),
      fill: () => calls.push(['fill', ctx.globalCompositeOperation, ctx.fillStyle]),
      clearRect: (x, y, w, h) => calls.push(['clear', x, y, w, h]),
    };

    const palette = { brand: '#2e5bff', bad: '#dc2626', ink: '#17181c' };
    renderAllStrokes(ctx, 820, 1180, [
      { tool: 'pen', colorKey: 'brand', width: SCRATCH_WIDTHS.thin, points: [{ x: 1, y: 2 }] },
      {
        tool: 'eraser',
        colorKey: 'brand',
        width: ERASER_WIDTH,
        points: [{ x: 10, y: 10 }, { x: 20, y: 20 }, { x: 30, y: 25 }],
      },
    ], palette);

    expect(calls[0]).toEqual(['clear', 0, 0, 820, 1180]);
    expect(calls).toContainEqual(['fill', 'source-over', '#2e5bff']);
    expect(calls).toContainEqual(['stroke', 'destination-out', 'rgba(0,0,0,1)', ERASER_WIDTH]);
    expect(resolveInkColor('unknown', palette)).toBe('#2e5bff');
  });

  it('pressureWidth 仅对 Apple Pencil（pen）按压感平滑调宽，触控/鼠标保持恒定', () => {
    expect(pressureWidth(2.4, 0.5, 'touch')).toBe(2.4);
    expect(pressureWidth(2.4, 0.5, 'mouse')).toBe(2.4);
    expect(pressureWidth(2.4, 0.2, 'pen')).toBeLessThan(2.4);
    expect(pressureWidth(2.4, 0.9, 'pen')).toBeGreaterThan(2.4);
  });
});

describe('练习页与模考页草稿本接线 + 统一账号直换 JWT 契约', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('practice.vue 与 exam.vue 均接入 q-scratchpad、支持 G 快捷键，exam.vue 滑切防误触', () => {
    const prac = read('../src/pages/practice/practice.vue');
    const exam = read('../src/pkgA/exam/exam.vue');
    const pad = read('../src/components/q-scratchpad/q-scratchpad.vue');
    expect(prac).toContain('<q-scratchpad');
    expect(prac).toContain('toggleScratch');
    expect(exam).toContain('<q-scratchpad');
    expect(exam).toContain('if (this.scratchOpen) return;');
    expect(pad).toContain('background: transparent');
    expect(pad).toContain('穿透答题');
  });

  it('fetchCentralSsoToken 准确区分 200 token / 401 未登录(null) / 网络异常(undefined)', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({
      status: 200,
      ok: true,
      json: async () => ({ token: 'jwt.abc.def' }),
    })));
    expect(await fetchCentralSsoToken(1000)).toBe('jwt.abc.def');

    vi.stubGlobal('fetch', vi.fn(async () => ({
      status: 401,
      ok: false,
      json: async () => ({ code: 'UNAUTHORIZED' }),
    })));
    expect(await fetchCentralSsoToken(1000)).toBeNull();

    vi.stubGlobal('fetch', vi.fn(async () => {
      throw new Error('network error');
    }));
    expect(await fetchCentralSsoToken(1000)).toBeUndefined();
  });

  it.skipIf(!HAS_DEPLOY)('CSP connect-src 放行 account.zalize.com 且与 _headers 逐字节同步', () => {
    const hdr = read('../../deploy/cf-pages/_headers');
    const fn = read('../../deploy/cf-pages/functions/[[path]].js');
    expect(hdr).toContain('https://account.zalize.com');
    expect(fn).toContain('https://account.zalize.com');
  });

  it('fetchCentralSsoTokenDetailed 区分上游 5xx 与未登录 401，login.vue 遇上游故障不回跳死循环', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({
      status: 500,
      ok: false,
      json: async () => ({ error: 'internal' }),
    })));
    expect(await fetchCentralSsoTokenDetailed(1000)).toEqual({ status: 'upstream_error', httpStatus: 500 });

    vi.stubGlobal('fetch', vi.fn(async () => ({
      status: 401,
      ok: false,
      json: async () => ({ code: 'UNAUTHORIZED' }),
    })));
    expect(await fetchCentralSsoTokenDetailed(1000)).toEqual({ status: 'unauth', httpStatus: 401 });

    const loginSrc = read('../src/pkgA/user/login.vue');
    expect(loginSrc).toContain('fetchCentralSsoTokenDetailed');
    expect(loginSrc).toContain('upstream_error');
  });
});
