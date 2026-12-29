// 每日 / 每周全站学习排行榜（对齐 H5 pkgA/stats/leaderboard.vue）
import {
  fetchLeaderboard,
  type LeaderboardMetric,
  type LeaderboardPeriod,
  type LeaderboardResp,
  type LeaderboardRow,
} from '../../api/grow';
import {
  formatAvgSecs,
  formatStudyDuration,
  leaderboardBeatText,
  leaderboardGapText,
} from '../../utils/leaderboard';

interface RowView extends LeaderboardRow {
  primaryText: string;
  secondaryText: string;
  durText: string;
  accText: string;
  avgText: string;
}

const PERIOD_OPTS = [
  { value: 'day', label: '今日榜' },
  { value: 'week', label: '本周榜' },
];

const METRIC_OPTS = [
  { value: 'count', label: '刷题量' },
  { value: 'time', label: '学习用时' },
  { value: 'accuracy', label: '正确率' },
];

function formatRow(r: LeaderboardRow, metric: LeaderboardMetric): RowView {
  const durText = formatStudyDuration(r.study_secs);
  const accText = r.acc != null ? `${r.acc}%` : '—';
  const avgText = formatAvgSecs(r.avg_secs);
  let primaryText = `${r.answered} 题`;
  let secondaryText = `用时 ${durText} · 正确率 ${accText}`;
  if (metric === 'time') {
    primaryText = durText;
    secondaryText = `${r.answered} 题 · 正确率 ${accText}`;
  } else if (metric === 'accuracy') {
    primaryText = accText;
    secondaryText = `${r.answered} 题 · 用时 ${durText}`;
  }
  return { ...r, primaryText, secondaryText, durText, accText, avgText };
}

Page({
  data: {
    period: 'week' as LeaderboardPeriod,
    metric: 'count' as LeaderboardMetric,
    periodOpts: PERIOD_OPTS,
    metricOpts: METRIC_OPTS,
    loading: true,
    loadErr: '',
    rangeLabel: '',
    participants: 0,
    minForAcc: 10,
    avgAnswered: 0,
    avgDurText: '0分钟',
    meRankText: '未上榜',
    meBeatText: '',
    meGapText: '',
    meAnswered: 0,
    meDurText: '0分钟',
    meAccText: '—',
    meAvgText: '—',
    hasMe: false,
    top3: [] as RowView[],
    rows: [] as RowView[],
  },
  _reqSeq: 0,

  onLoad(query: Record<string, string>) {
    const p = query.period === 'day' ? 'day' : 'week';
    const m = query.metric === 'time' || query.metric === 'accuracy' ? query.metric : 'count';
    this.setData({ period: p, metric: m });
    this.load();
  },

  onPullDownRefresh() {
    this.load().finally(() => wx.stopPullDownRefresh());
  },

  onPeriodChange(e: WechatMiniprogram.CustomEvent<{ value: string }>) {
    const p = e.detail.value === 'day' ? 'day' : 'week';
    if (p === this.data.period) return;
    this.setData({ period: p });
    this.load();
  },

  onMetricChange(e: WechatMiniprogram.CustomEvent<{ value: string }>) {
    const v = e.detail.value;
    const m: LeaderboardMetric = v === 'time' || v === 'accuracy' ? v : 'count';
    if (m === this.data.metric) return;
    this.setData({ metric: m });
    this.load();
  },

  async load() {
    const seq = ++this._reqSeq;
    const { period, metric } = this.data;
    this.setData({ loading: true, loadErr: '' });
    try {
      const d: LeaderboardResp = await fetchLeaderboard(period, metric, 50);
      if (seq !== this._reqSeq) return;
      const rows = (d.items || []).map((r) => formatRow(r, metric));
      const me = d.me;
      const summary = d.summary || { avg_answered: 0, avg_study_secs: 0 };
      this.setData({
        loading: false,
        loadErr: '',
        rangeLabel: d.range_label || (period === 'day' ? '今日' : '本周'),
        participants: Number(d.participants) || 0,
        minForAcc: Number(d.min_for_acc) || 10,
        avgAnswered: Number(summary.avg_answered) || 0,
        avgDurText: formatStudyDuration(summary.avg_study_secs),
        hasMe: !!me,
        meRankText: me && me.rank != null ? `第 ${me.rank} 名` : '暂未上榜',
        meBeatText: leaderboardBeatText(me, Number(d.ranked_count) || 0),
        meGapText: leaderboardGapText(me, metric, period),
        meAnswered: me ? me.answered : 0,
        meDurText: formatStudyDuration(me ? me.study_secs : 0),
        meAccText: me && me.acc != null ? `${me.acc}%` : '—',
        meAvgText: formatAvgSecs(me ? me.avg_secs : null),
        top3: rows.slice(0, 3),
        rows,
      });
    } catch (err) {
      if (seq !== this._reqSeq) return;
      this.setData({
        loading: false,
        loadErr: (err as Error).message || '排行榜加载失败',
      });
    }
  },

  onGoPractice() {
    wx.navigateTo({ url: '/pages/practice/practice' });
  },
});
