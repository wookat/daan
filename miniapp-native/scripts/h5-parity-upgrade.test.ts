// 小程序与 H5 核心功能对齐回归测试：多图/选项图/[图]降级/填空下划线、左右滑翻题、透明草稿本、
// 错题本复习配图与上下题导航、已会排除与恢复、排行榜、流式追问与紧凑复习快照。
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import {
  _resetPreloadCacheForTest,
  formatDisplayStem,
  optionImages,
  preloadQuestionImages,
  questionImages,
  sanitizeTuDisplay,
} from '../miniprogram/utils/q-imgs';
import { createSwipeTracker } from '../miniprogram/utils/swipe-nav';
import { splitMaterial } from '../miniprogram/utils/material';
import {
  formatAvgSecs,
  formatStudyDuration,
  leaderboardBeatText,
  leaderboardGapText,
  leaderboardPreviewSummary,
} from '../miniprogram/utils/leaderboard';
import { createScratchStore } from '../miniprogram/utils/scratchpad';
import { buildCompactRemoteSnap, buildReviewSnap } from '../miniprogram/utils/review-snap';

const read = (p: string) => readFileSync(fileURLToPath(new URL(p, import.meta.url)), 'utf8');

describe('q-imgs 工具：多图、选项图、[图] 友好降级与逻辑填空下划线', () => {
  it('questionImages 合并去重 images / image / extra_imgs（数组或 JSON 串）', () => {
    expect(
      questionImages({
        image: '/qimg/a.png',
        images: ['/qimg/a.png', '/qimg/b.png'],
        extra_imgs: '["/qimg/b.png","/qimg/c.png"]',
      })
    ).toEqual(['/qimg/a.png', '/qimg/b.png', '/qimg/c.png']);
  });

  it('optionImages 兼容对象、JSON 字符串、单字符串与数组', () => {
    expect(optionImages({ option_imgs: { A: '/qimg/a.png', B: ['/qimg/b1.png', '/qimg/b2.png'] } }, 'B')).toEqual([
      '/qimg/b1.png',
      '/qimg/b2.png',
    ]);
    expect(optionImages({ option_imgs: '{"A":"/qimg/x.png"}' }, 'A')).toEqual(['/qimg/x.png']);
    expect(optionImages({ option_imgs: 'invalid' }, 'A')).toEqual([]);
  });

  it('sanitizeTuDisplay 替换 [图] 为（公式）', () => {
    expect(sanitizeTuDisplay('根据公式 [图] 可得 [图]')).toBe('根据公式 （公式） 可得 （公式）');
    expect(sanitizeTuDisplay('普通解析')).toBe('普通解析');
  });

  it('formatDisplayStem 为丢下划线的言语逻辑填空补齐横线，不误伤引导句', () => {
    const raw = '古建筑其实是了解中国文化的窗口，比如文庙， 着儒家文化。 依次填入画横线部分最恰当的一项是：';
    const out = formatDisplayStem(raw, 'yanyu');
    expect(out).toContain('文庙， ____ 着儒家文化');
    expect(out).not.toContain('____ 依次填入');
  });

  it('preloadQuestionImages 收集并去重后续题目的主图与选项图', () => {
    _resetPreloadCacheForTest();
    const queued = preloadQuestionImages(
      [
        { image: '/qimg/1.png' },
        { image: '/qimg/2.png', option_imgs: { A: ['/qimg/2a.png'] } },
        { images: ['/qimg/2.png', '/qimg/3.png'] },
      ],
      1,
      (u) => 'https://example.com' + u,
      2
    );
    expect(queued).toEqual([
      'https://example.com/qimg/2.png',
      'https://example.com/qimg/2a.png',
      'https://example.com/qimg/3.png',
    ]);
  });
});

describe('swipe-nav 左右滑动翻题追踪器', () => {
  it('左滑触发 next，右滑触发 prev，竖滑与短滑不误触发', () => {
    const tr = createSwipeTracker({ minDx: 56, maxSlope: 0.72, maxMs: 900 });
    tr.start({ touches: [{ clientX: 220, clientY: 300 }] });
    expect(tr.end({ changedTouches: [{ clientX: 120, clientY: 310 }] })).toBe('next');

    tr.start({ touches: [{ clientX: 100, clientY: 300 }] });
    expect(tr.end({ changedTouches: [{ clientX: 200, clientY: 305 }] })).toBe('prev');

    // 竖滑优先：|dy| > |dx| * maxSlope
    tr.start({ touches: [{ clientX: 200, clientY: 100 }] });
    expect(tr.end({ changedTouches: [{ clientX: 130, clientY: 220 }] })).toBeNull();

    // 禁用态（如草稿本打开）不触发
    tr.start({ touches: [{ clientX: 220, clientY: 300 }] }, true);
    expect(tr.end({ changedTouches: [{ clientX: 100, clientY: 300 }] }, true)).toBeNull();
  });
});

describe('material 资料分析材料切分', () => {
  it('切分 (材料 N) 长文段与单行小题干', () => {
    const mat = '(材料 2)' + '2023年全国茶叶产量与产值统计数据如下：'.repeat(8);
    const full = `${mat}\n以下各项能够从上述资料中推出的是：`;
    const res = splitMaterial(full, true);
    expect(res).not.toBeNull();
    expect(res!.material).toBe(mat);
    expect(res!.stem).toBe('以下各项能够从上述资料中推出的是：');
  });
});

describe('scratchpad 按题隔离草稿存储与撤销/清空恢复', () => {
  it('按题号隔离，支持撤销单笔和清空后一键撤销恢复', () => {
    const st = createScratchStore(10, 20);
    const s1 = { tool: 'pen' as const, colorKey: 'brand' as const, width: 2.4, points: [{ x: 1, y: 2 }, { x: 10, y: 12 }] };
    const s2 = { tool: 'pen' as const, colorKey: 'bad' as const, width: 4.4, points: [{ x: 3, y: 4 }] };
    st.pushStroke('q:1', s1);
    st.pushStroke('q:1', s2);
    st.pushStroke('q:2', s1);
    expect(st.hasStrokes('q:1')).toBe(true);
    expect(st.getStrokes('q:1')).toHaveLength(2);
    st.undo('q:1');
    expect(st.getStrokes('q:1')).toHaveLength(1);
    st.clear('q:1');
    expect(st.getStrokes('q:1')).toHaveLength(0);
    expect(st.canUndo('q:1')).toBe(true);
    st.undo('q:1');
    expect(st.getStrokes('q:1')).toHaveLength(1);
    expect(st.getStrokes('q:2')).toHaveLength(1);
  });
});

describe('leaderboard 格式化与摘要', () => {
  it('时长与题均耗时格式化准确', () => {
    expect(formatStudyDuration(45)).toBe('45秒');
    expect(formatStudyDuration(750)).toBe('12分钟');
    expect(formatStudyDuration(3720)).toBe('1小时2分');
    expect(formatAvgSecs(52)).toBe('52秒/题');
    expect(formatAvgSecs(90)).toBe('1.5分/题');
  });

  it('排名击败文案、差距提示与统计页预览摘要正确', () => {
    const me = { rank: 3, answered: 40, correct: 32, acc: 80, study_secs: 1800, avg_secs: 45, beat_pct: 85, gap_to_prev: 5, qualified_acc: true };
    expect(leaderboardBeatText(me, 20)).toBe('超越 85% 考友');
    expect(leaderboardGapText(me, 'count', 'week')).toBe('距上一名仅差 5 题');
    const preview = leaderboardPreviewSummary({
      period: 'week',
      metric: 'count',
      participants: 20,
      ranked_count: 20,
      me,
      items: [{ rank: 1, name: '榜一', answered: 100, correct: 90, acc: 90, study_secs: 3600, avg_secs: 36 }],
    });
    expect(preview.headline).toContain('本周第 3 名');
    expect(preview.top3).toHaveLength(1);
  });
});

describe('review-snap 紧凑远端快照', () => {
  it('buildCompactRemoteSnap 剥离大段题干与解析，只保留恢复所需的引用元数据', () => {
    const snap = buildReviewSnap(
      {
        rItems: [
          {
            id: 42,
            question_id: 1001,
            question_text: '很长的题干文本'.repeat(40),
            explanation: '很长的解析文本'.repeat(40),
            error_reason: '概念不清',
            _picked: 'A',
          },
        ],
        rIdx: 0,
        picked: 'A',
        answered: true,
        wasCorrect: true,
        nextDays: 3,
      },
      'u123',
      1700000000
    );
    expect(snap).not.toBeNull();
    const compact = buildCompactRemoteSnap(snap) as { items: Array<Record<string, unknown>> };
    expect(compact.items[0]).toEqual({
      id: 42,
      _ref: 1,
      question_id: 1001,
      error_reason: '概念不清',
      _picked: 'A',
    });
  });
});

describe('小程序核心页面功能迁移接线契约', () => {
  it('practice 页：透明草稿本、多图与选项图、隐藏图源、多选题标签、左右滑、已会排除与撤销', () => {
    const wxml = read('../miniprogram/pages/practice/practice.wxml');
    const ts = read('../miniprogram/pages/practice/practice.ts');
    expect(wxml).toContain('<kg-scratchpad');
    expect(wxml).not.toContain('图源：');
    expect(wxml).toContain('curImgs');
    expect(wxml).toContain('onPreviewOptImg');
    expect(wxml).toContain('多选题');
    expect(wxml).toContain('onExcludeCurrent');
    expect(wxml).toContain('onUndoExclude');
    expect(wxml).toContain('bind:touchstart="onSwipeStart"');
    expect(ts).toContain('preloadQuestionImages');
    expect(ts).toContain('sanitizeTuDisplay');
  });

  it('book 页：复习与错题卡配图、上一题/下一题导航、左右滑翻题、紧凑远端快照', () => {
    const wxml = read('../miniprogram/pages/book/book.wxml');
    const ts = read('../miniprogram/pages/book/book.ts');
    expect(wxml).toContain('rImgs');
    expect(wxml).toContain('onPreviewReviewImg');
    expect(wxml).toContain('onPreviewListImg');
    expect(wxml).toContain('onPrevReview');
    expect(wxml).toContain('bind:touchstart="onReviewSwipeStart"');
    expect(ts).toContain('buildCompactRemoteSnap');
    expect(ts).toContain('preloadQuestionImages');
  });

  it('exam 页：接入透明草稿本与多图/选项图', () => {
    const wxml = read('../miniprogram/pkgExam/exam/exam.wxml');
    const ts = read('../miniprogram/pkgExam/exam/exam.ts');
    expect(wxml).toContain('<kg-scratchpad');
    expect(wxml).toContain('images="{{curImgs}}"');
    expect(ts).toContain('optionImages');
    expect(ts).toContain('createSwipeTracker');
  });

  it('ask 页升级流式追问，profile 页含已排除题管理，stats 页与 app.json 接入排行榜', () => {
    const askTs = read('../miniprogram/pkgSocial/ask/ask.ts');
    const profWxml = read('../miniprogram/pages/profile/profile.wxml');
    const statsWxml = read('../miniprogram/pages/stats/stats.wxml');
    const appJson = read('../miniprogram/app.json');
    expect(askTs).toContain('streamFollowup');
    expect(profWxml).toContain('已排除的题');
    expect(profWxml).toContain('onRestoreExcluded');
    expect(statsWxml).toContain('onGoLeaderboard');
    expect(appJson).toContain('leaderboard/leaderboard');
  });
});
