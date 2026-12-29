// 全站每日 / 每周学习排行榜格式化与摘要文案（对齐 H5 stats/leaderboard.js）
import type { LeaderboardMe, LeaderboardMetric, LeaderboardPeriod, LeaderboardResp, LeaderboardRow } from '../api/grow';

export function formatStudyDuration(secs: number | null | undefined): string {
  const n = Math.round(Number(secs) || 0);
  if (n <= 0) return '0分钟';
  if (n < 60) return `${n}秒`;
  const totalMins = Math.floor(n / 60);
  if (totalMins < 60) return `${totalMins}分钟`;
  const h = Math.floor(totalMins / 60);
  const m = totalMins % 60;
  return m ? `${h}小时${m}分` : `${h}小时`;
}

export function formatAvgSecs(avgSecs: number | null | undefined): string {
  const n = Number(avgSecs);
  if (!Number.isFinite(n) || n <= 0) return '—';
  if (n < 60) return `${Math.round(n)}秒/题`;
  return `${(n / 60).toFixed(1)}分/题`;
}

export function leaderboardBeatText(me: LeaderboardMe | null | undefined, rankedCount: number): string {
  if (!me || me.rank == null) return '';
  if (me.beat_pct != null) return `超越 ${me.beat_pct}% 考友`;
  if (rankedCount === 1) return '当前首位上榜考友';
  return '';
}

export function leaderboardGapText(
  me: LeaderboardMe | null | undefined,
  metric: LeaderboardMetric = 'count',
  period: LeaderboardPeriod = 'week'
): string {
  if (!me) return '';
  const periodLabel = period === 'day' ? '今日' : '本周';
  if (metric === 'accuracy' && !me.qualified_acc) {
    const need = Math.max(1, Number(me.need_for_acc) || 0);
    return `再刷 ${need} 题即可登上${periodLabel}正确率榜`;
  }
  if (me.rank == null) {
    return `${periodLabel}暂未上榜，刷 1 题即可参与排行`;
  }
  if (me.rank === 1) {
    return '当前位列第 1 名，继续保持领先！';
  }
  if (me.gap_to_prev == null) return '';
  if (metric === 'count') {
    return me.gap_to_prev === 0
      ? '与上一名题量持平，再对 1 题即可反超'
      : `距上一名仅差 ${me.gap_to_prev} 题`;
  }
  if (metric === 'time') {
    return me.gap_to_prev === 0
      ? '与上一名用时持平，继续专注即可反超'
      : `距上一名仅差 ${formatStudyDuration(me.gap_to_prev)}`;
  }
  return me.gap_to_prev === 0
    ? '与上一名正确率持平，保持手感即可反超'
    : `距上一名仅差 ${me.gap_to_prev} 个百分点`;
}

export interface LeaderboardPreview {
  headline: string;
  subline: string;
  top3: LeaderboardRow[];
}

export function leaderboardPreviewSummary(data: LeaderboardResp | null | undefined): LeaderboardPreview {
  if (!data || typeof data !== 'object') {
    return {
      headline: '查看每日 / 每周全站排行与用时统计',
      subline: '与同期考友比拼题量、学习用时与正确率',
      top3: [],
    };
  }
  const participants = Number(data.participants) || 0;
  const me = data.me || null;
  const summary = data.summary || { avg_answered: 0, avg_study_secs: 0 };
  const top3 = Array.isArray(data.items) ? data.items.slice(0, 3) : [];
  if (me && me.rank != null) {
    const beat = me.beat_pct != null ? ` · 超越 ${me.beat_pct}%` : '';
    return {
      headline: `本周第 ${me.rank} 名${beat}`,
      subline: `本周 ${me.answered} 题 · 用时 ${formatStudyDuration(me.study_secs)} · ${participants} 人参与`,
      top3,
    };
  }
  if (participants > 0) {
    return {
      headline: `本周已有 ${participants} 位考友上榜`,
      subline: `人均 ${summary.avg_answered || 0} 题 · 人均用时 ${formatStudyDuration(summary.avg_study_secs)}`,
      top3,
    };
  }
  return {
    headline: '每日 / 每周全站排行榜',
    subline: '刷 1 题即可上榜，看看大家今天练了多少',
    top3: [],
  };
}
