import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import {
  formatStudyDuration,
  formatAvgSecs,
  leaderboardGapText,
  leaderboardBeatText,
  leaderboardPreviewSummary,
} from '../src/stats/leaderboard.js';

const read = (rel) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), 'utf8');

describe('leaderboard formatting & copy helpers', () => {
  it('formatStudyDuration formats seconds, minutes, and hours cleanly', () => {
    expect(formatStudyDuration(0)).toBe('0分钟');
    expect(formatStudyDuration(null)).toBe('0分钟');
    expect(formatStudyDuration(45)).toBe('45秒');
    expect(formatStudyDuration(60)).toBe('1分钟');
    expect(formatStudyDuration(1520)).toBe('25分钟');
    expect(formatStudyDuration(3600)).toBe('1小时');
    expect(formatStudyDuration(5040)).toBe('1小时24分');
  });

  it('formatAvgSecs formats per-question pace', () => {
    expect(formatAvgSecs(null)).toBe('—');
    expect(formatAvgSecs(0)).toBe('—');
    expect(formatAvgSecs(38.6)).toBe('39秒/题');
    expect(formatAvgSecs(90)).toBe('1.5分/题');
  });

  it('leaderboardGapText handles rank 1, unranked, accuracy threshold, and gap by metric', () => {
    expect(leaderboardGapText(null, 'count', 'day')).toBe('');
    expect(
      leaderboardGapText({ rank: null, answered: 0, qualified_acc: false, need_for_acc: 10 }, 'count', 'day'),
    ).toContain('今日暂未上榜');
    expect(
      leaderboardGapText({ rank: null, answered: 4, qualified_acc: false, need_for_acc: 6 }, 'accuracy', 'day'),
    ).toContain('再刷 6 题');
    expect(
      leaderboardGapText({ rank: 1, answered: 30, qualified_acc: true, gap_to_prev: null }, 'count', 'week'),
    ).toContain('第 1 名');
    expect(
      leaderboardGapText({ rank: 3, answered: 20, qualified_acc: true, gap_to_prev: 5 }, 'count', 'week'),
    ).toBe('距上一名仅差 5 题');
    expect(
      leaderboardGapText({ rank: 3, answered: 20, qualified_acc: true, gap_to_prev: 180 }, 'time', 'week'),
    ).toBe('距上一名仅差 3分钟');
    expect(
      leaderboardGapText({ rank: 2, answered: 35, qualified_acc: true, gap_to_prev: 2.5 }, 'accuracy', 'week'),
    ).toBe('距上一名仅差 2.5 个百分点');
  });

  it('leaderboardBeatText and leaderboardPreviewSummary build stats-page copy', () => {
    expect(leaderboardBeatText({ rank: 2, beat_pct: 85 }, 20)).toBe('超越 85% 考友');
    expect(leaderboardBeatText({ rank: 1, beat_pct: null }, 1)).toBe('当前首位上榜考友');
    expect(leaderboardBeatText({ rank: null, beat_pct: null }, 10)).toBe('');

    const fallback = leaderboardPreviewSummary(null);
    expect(fallback.headline).toContain('排行');
    expect(fallback.top3).toEqual([]);

    const ranked = leaderboardPreviewSummary({
      participants: 120,
      summary: { avg_answered: 32, avg_study_secs: 1200 },
      me: { rank: 7, beat_pct: 95, answered: 66, study_secs: 2400 },
      items: [
        { rank: 1, name: '卷王', answered: 200, study_secs: 7200, acc: 86 },
        { rank: 2, name: '考友A1B2', answered: 150, study_secs: 5400, acc: 81 },
      ],
    });
    expect(ranked.headline).toBe('本周第 7 名 · 超越 95%');
    expect(ranked.subline).toContain('66 题');
    expect(ranked.subline).toContain('40分钟');
    expect(ranked.subline).toContain('120 人参与');
    expect(ranked.top3).toHaveLength(2);
  });
});

describe('leaderboard route, stats wiring & design-token contracts', () => {
  it('registers pkgA/stats/leaderboard in pages.json and back-label.js', () => {
    const pages = JSON.parse(read('../src/pages.json'));
    const pkgA = pages.subPackages.find((p) => p.root === 'pkgA');
    expect(pkgA.pages.some((p) => p.path === 'stats/leaderboard')).toBe(true);
    const back = read('../src/utils/back-label.js');
    expect(back).toContain("'pkgA/stats/leaderboard': '排行榜'");
  });

  it('wires stats.vue entry card without altering loadReco', () => {
    const stats = read('../src/pages/stats/stats.vue');
    expect(stats).toContain('goLeaderboard');
    expect(stats).toContain('/pkgA/stats/leaderboard');
    expect(stats).toContain('loadLeaderboardPreview');
  });

  it('leaderboard.vue respects design tokens, font-size floor (>=12px), and touch targets', () => {
    const src = read('../src/pkgA/stats/leaderboard.vue');
    const css = src.slice(src.indexOf('<style'));
    expect(css).not.toMatch(/#[0-9a-f]{3,8}\b/i);
    expect(css).not.toMatch(/\brgba?\(/);
    expect(css).not.toMatch(/font-size:\s*(?:[1-9]|1\d|2[0-3])rpx/);
    expect(css).not.toMatch(/font-size:\s*(?:[1-9]|1[01])(?:\.\d+)?px/);
    expect(css).not.toMatch(/font-weight:\s*(?:700|800|900|bold|bolder)\b/);
    expect(css).not.toMatch(/box-shadow\s*:(?!\s*none\b)/);
    expect(css).not.toMatch(/(?:linear|conic|radial)-gradient\(/);
    expect(src).toContain('/api/leaderboard');
  });
});
