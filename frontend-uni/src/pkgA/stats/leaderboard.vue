<template>
  <view class="wrap lb-page">
    <!-- 顶部周期与维度切换 -->
    <kg-card class="sec ctrl-card">
      <view class="ctrl-top">
        <view class="period-tabs" role="tablist" aria-label="排行榜周期">
          <view
            v-for="p in periodOptions"
            :key="p.value"
            class="period-tab"
            :class="{ 'is-on': period === p.value }"
            role="tab"
            :aria-selected="period === p.value ? 'true' : 'false'"
            @click="setPeriod(p.value)"
          >
            <text>{{ p.label }}</text>
          </view>
        </view>
        <view v-if="data" class="ctrl-meta">
          <text class="ctrl-range num">{{ data.range_label }}</text>
          <text class="ctrl-part num">{{ data.participants }} 人参与</text>
        </view>
      </view>
      <view class="metric-row">
        <kg-chip-row v-model="metric" :options="metricOptions" />
      </view>
      <view v-if="data && data.me" class="ctrl-me">
        <view class="ctrl-me-main">
          <text class="ctrl-me-rank num">{{ data.me.rank != null ? '我的排名 #' + data.me.rank : '本周期暂未上榜' }}</text>
          <text class="ctrl-me-sub num">{{ data.me.answered }} 题 · {{ fmtDur(data.me.study_secs) }}{{ data.me.acc != null ? ' · ' + data.me.acc + '%' : '' }}</text>
        </view>
        <kg-tag v-if="beatText" tone="ok">{{ beatText }}</kg-tag>
      </view>
    </kg-card>

    <view v-if="loading && !data" class="skel" aria-busy="true">
      <kg-skeleton preset="hero" />
      <kg-skeleton preset="cards" />
    </view>

    <kg-empty-state
      v-else-if="loadErr && !data"
      icon="wifi-off"
      title="排行榜加载失败"
      :desc="loadErr"
      cta-text="重试"
      @cta="load(true)"
    />

    <kg-two-col v-else-if="data" tablet>
      <template #main>
        <!-- 前三名领奖台 -->
        <kg-card v-if="podium.length >= 3" class="sec podium-card">
          <view class="podium">
            <view
              v-for="slot in podiumSlots"
              :key="slot.rank"
              class="pod-item"
              :class="['is-r' + slot.rank, { 'is-me': slot.row.is_me }]"
            >
              <view class="pod-badge" :class="'is-r' + slot.rank">
                <l-icon :name="slot.rank === 1 ? 'crown' : 'medal'" :size="16" :tone="slot.rank === 1 ? 'warn' : 'brand-text'" />
                <text class="num">NO.{{ slot.rank }}</text>
              </view>
              <text class="pod-name">{{ slot.row.name }}</text>
              <text class="pod-val num">{{ primaryValue(slot.row) }}</text>
              <text class="pod-sub num">{{ secondaryValue(slot.row) }}</text>
            </view>
          </view>
        </kg-card>

        <!-- 完整榜单 -->
        <kg-card class="sec list-card">
          <kg-section-header :title="listTitle">
            <template #right>
              <text v-if="metric === 'accuracy'" class="min-hint">门槛 ≥ {{ data.min_n_for_acc }} 题</text>
              <text v-else class="min-hint num">共 {{ data.ranked_count }} 人上榜</text>
            </template>
          </kg-section-header>

          <kg-empty-state
            v-if="!data.items.length"
            compact
            icon="trophy"
            :title="metric === 'accuracy' ? '暂无人达到正确率榜门槛' : '本周期暂无上榜记录'"
            :desc="metric === 'accuracy' ? '完成至少 ' + data.min_n_for_acc + ' 题即可登上正确率榜' : '抢先刷几题，成为本周期第一位榜首'"
            cta-text="去刷题"
            @cta="goPractice"
          />

          <view v-else class="rank-list">
            <view
              v-for="row in data.items"
              :key="row.rank + '-' + row.name"
              class="r-row"
              :class="{ 'is-me': row.is_me }"
            >
              <view class="r-rank" :class="row.rank <= 3 ? 'is-top' + row.rank : ''">
                <text class="num">{{ row.rank }}</text>
              </view>
              <view class="r-main">
                <view class="r-name-line">
                  <text class="r-name">{{ row.name }}</text>
                  <kg-tag v-if="row.is_me" tone="brand">我</kg-tag>
                </view>
                <text class="r-meta num">{{ rowBreakdown(row) }}</text>
              </view>
              <view class="r-val-col">
                <text class="r-primary num">{{ primaryValue(row) }}</text>
                <text class="r-secondary num">{{ secondaryValue(row) }}</text>
              </view>
            </view>
          </view>
        </kg-card>
      </template>

      <template #aside>
        <!-- 我的排名与用时战绩 -->
        <kg-card v-if="data.me" class="sec me-card">
          <kg-section-header :title="period === 'day' ? '我的今日战绩' : '我的本周战绩'">
            <template #right>
              <kg-tag v-if="beatText" tone="ok">{{ beatText }}</kg-tag>
            </template>
          </kg-section-header>

          <view class="me-head">
            <view class="me-rank-box">
              <text class="me-rank-val num">{{ data.me.rank != null ? '#' + data.me.rank : '未上榜' }}</text>
              <text class="me-rank-lab">{{ metricLabel }}排名</text>
            </view>
            <view class="me-pace-box">
              <text class="me-pace-val num">{{ fmtAvg(data.me.avg_secs) }}</text>
              <text class="me-pace-lab">单题平均用时</text>
            </view>
          </view>

          <kg-stat-row :items="meStats" class="me-stats" />

          <text v-if="gapText" class="me-gap">{{ gapText }}</text>

          <kg-button variant="primary" size="lg" block class="me-cta" @click="goPractice">
            去刷题冲榜
          </kg-button>
        </kg-card>

        <!-- 全站竞争概览 -->
        <kg-card class="sec sum-card">
          <kg-section-header :title="period === 'day' ? '今日全站竞争情况' : '本周全站竞争情况'" />
          <view class="sum-grid">
            <view class="sum-cell">
              <text class="sum-v num">{{ data.participants }}</text>
              <text class="sum-l">参与考友</text>
            </view>
            <view class="sum-cell">
              <text class="sum-v num">{{ data.summary.avg_answered }} 题</text>
              <text class="sum-l">人均题量</text>
            </view>
            <view class="sum-cell">
              <text class="sum-v num">{{ fmtDur(data.summary.avg_study_secs) }}</text>
              <text class="sum-l">人均用时</text>
            </view>
            <view class="sum-cell">
              <text class="sum-v num">{{ data.summary.avg_acc != null ? data.summary.avg_acc + '%' : '—' }}</text>
              <text class="sum-l">全站正确率</text>
            </view>
          </view>
          <view class="sum-foot">
            <text class="sum-foot-line num">
              全站累计 {{ data.summary.total_answered }} 题 · 总投入 {{ fmtDur(data.summary.total_study_secs) }} · 均速 {{ fmtAvg(data.summary.avg_secs) }}
            </text>
            <text class="sum-note">
              统计口径：合并刷题、模考与错题复习；为防挂机刷时长，单题有效用时上限 5 分钟；按东八区每日/自然周自动重置，昵称脱敏展示。
            </text>
          </view>
        </kg-card>
      </template>
    </kg-two-col>
  </view>
</template>

<script>
import { request, snapPeek, anonUid } from '../../api/api.js';
import {
  formatStudyDuration,
  formatAvgSecs,
  leaderboardGapText,
  leaderboardBeatText,
} from '../../stats/leaderboard.js';

const PERIOD_OPTIONS = [
  { label: '今日榜', value: 'day' },
  { label: '本周榜', value: 'week' },
];

const METRIC_OPTIONS = [
  { label: '刷题榜', value: 'count', icon: 'flame' },
  { label: '用时榜', value: 'time', icon: 'clock' },
  { label: '正确率榜', value: 'accuracy', icon: 'target' },
];

export default {
  data() {
    return {
      periodOptions: PERIOD_OPTIONS,
      metricOptions: METRIC_OPTIONS,
      period: 'week',
      metric: 'count',
      loading: true,
      loadErr: '',
      data: null,
    };
  },
  computed: {
    metricLabel() {
      const m = METRIC_OPTIONS.find((x) => x.value === this.metric);
      return m ? m.label : '刷题榜';
    },
    listTitle() {
      const p = this.period === 'day' ? '今日' : '本周';
      return `${p}${this.metricLabel} TOP30`;
    },
    podium() {
      return (this.data && Array.isArray(this.data.items) && this.data.items.slice(0, 3)) || [];
    },
    podiumSlots() {
      if (this.podium.length < 3) return [];
      // 视觉上 2 - 1 - 3 领奖台顺序
      return [
        { rank: 2, row: this.podium[1] },
        { rank: 1, row: this.podium[0] },
        { rank: 3, row: this.podium[2] },
      ];
    },
    meStats() {
      const me = this.data && this.data.me;
      if (!me) return [];
      return [
        { label: '作答题量', value: me.answered, unit: '题', tone: 'brand' },
        { label: '学习用时', value: formatStudyDuration(me.study_secs) },
        { label: '正确率', value: me.acc != null ? me.acc + '%' : '—', tone: 'ok' },
      ];
    },
    beatText() {
      if (!this.data || !this.data.me) return '';
      return leaderboardBeatText(this.data.me, this.data.ranked_count);
    },
    gapText() {
      if (!this.data || !this.data.me) return '';
      return leaderboardGapText(this.data.me, this.metric, this.period);
    },
  },
  watch: {
    metric() {
      this.load(false);
    },
  },
  onLoad(opt) {
    const o = opt || {};
    if (o.period === 'day' || o.period === 'week') this.period = o.period;
    if (o.metric === 'count' || o.metric === 'time' || o.metric === 'accuracy') this.metric = o.metric;
    this.load(false);
  },
  onShow() {
    if (this._shownOnce) this.load(true);
    this._shownOnce = true;
  },
  methods: {
    fmtDur(secs) {
      return formatStudyDuration(secs);
    },
    fmtAvg(secs) {
      return formatAvgSecs(secs);
    },
    setPeriod(p) {
      if (this.period === p) return;
      this.period = p;
      this.load(false);
    },
    primaryValue(row) {
      if (this.metric === 'time') return formatStudyDuration(row.study_secs);
      if (this.metric === 'accuracy') return `${row.acc}%`;
      return `${row.answered} 题`;
    },
    secondaryValue(row) {
      if (this.metric === 'time') return `${row.answered} 题 · ${row.acc}%`;
      if (this.metric === 'accuracy') return `${row.answered} 题 · ${formatAvgSecs(row.avg_secs)}`;
      return `${formatStudyDuration(row.study_secs)} · ${row.acc}%`;
    },
    rowBreakdown(row) {
      const parts = [];
      if (row.review_n > 0) parts.push(`刷题 ${row.practice_n} · 复习 ${row.review_n}`);
      else parts.push(`正确率 ${row.acc}%`);
      if (row.avg_secs != null) parts.push(`均速 ${formatAvgSecs(row.avg_secs)}`);
      return parts.join(' · ');
    },
    async load(silent) {
      this.loadErr = '';
      const uid = anonUid();
      const url = `/api/leaderboard?period=${encodeURIComponent(this.period)}&metric=${encodeURIComponent(this.metric)}&uid=${encodeURIComponent(uid)}&limit=30`;
      const snap = snapPeek(url);
      if (snap) {
        this.data = snap;
        this.loading = false;
      } else if (!silent) {
        this.loading = true;
      }
      try {
        const d = await request(url);
        this.data = d;
      } catch (e) {
        if (!this.data) this.loadErr = (e && e.message) || '网络异常，请稍后重试';
      } finally {
        this.loading = false;
      }
    },
    goPractice() {
      uni.navigateTo({ url: '/pages/practice/practice' });
    },
  },
};
</script>

<style scoped>
.wrap { padding: var(--sp-16) var(--page-x) calc(var(--sp-40) + env(safe-area-inset-bottom)); }
.sec { margin-bottom: var(--card-gap); }
.skel { display: flex; flex-direction: column; gap: var(--card-gap); }

/* 顶部切换 */
.ctrl-top { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-12); flex-wrap: wrap; }
.period-tabs { display: inline-flex; background: var(--fill); border-radius: var(--r-full); padding: 3px; gap: 3px; }
.period-tab {
  min-height: var(--hit-min); padding: 0 var(--sp-16); border-radius: var(--r-full);
  display: inline-flex; align-items: center; justify-content: center;
  font-size: var(--fs-sub); font-weight: 600; color: var(--ink-2);
  transition: background-color var(--dur-fast) var(--ease-standard), color var(--dur-fast) var(--ease-standard);
  cursor: pointer;
}
.period-tab.is-on { background: var(--brand); color: var(--on-brand); }
.ctrl-meta { display: flex; align-items: center; gap: var(--sp-8); flex-wrap: wrap; }
.ctrl-range { font-size: var(--fs-caption); color: var(--ink-2); background: var(--fill); padding: 4px var(--sp-8); border-radius: var(--r-xs); }
.ctrl-part { font-size: var(--fs-caption); color: var(--ink-3); }
.metric-row { margin-top: var(--sp-12); }
.ctrl-me {
  margin-top: var(--sp-12); padding: var(--sp-8) var(--sp-12);
  border-radius: var(--r-sm); background: var(--brand-soft);
  display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8);
}
.ctrl-me-main { min-width: 0; }
.ctrl-me-rank { display: block; font-size: var(--fs-sub); font-weight: 600; color: var(--brand-text); }
.ctrl-me-sub { display: block; font-size: var(--fs-caption); color: var(--ink-2); margin-top: 2px; }

/* 前三名领奖台 */
.podium { display: flex; align-items: flex-end; gap: var(--sp-8); }
.pod-item {
  flex: 1; min-width: 0; display: flex; flex-direction: column; align-items: center; text-align: center;
  background: var(--fill); border: 1px solid var(--line); border-radius: var(--r-md);
  padding: var(--sp-12) var(--sp-8);
}
.pod-item.is-r1 {
  background: var(--warn-soft); border-color: var(--warn); padding-top: var(--sp-16); padding-bottom: var(--sp-16);
}
.pod-item.is-me { border-color: var(--brand); }
.pod-badge {
  display: inline-flex; align-items: center; gap: 4px;
  font-size: var(--fs-caption); font-weight: 600; color: var(--brand-text);
  margin-bottom: var(--sp-4);
}
.pod-badge.is-r1 { color: var(--warn-strong); }
.pod-name {
  display: block; width: 100%; font-size: var(--fs-sub); font-weight: 600; color: var(--ink);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.pod-val { display: block; font-size: var(--fs-h3); font-weight: 600; color: var(--ink); margin-top: var(--sp-4); }
.pod-item.is-r1 .pod-val { color: var(--warn-strong); }
.pod-sub { display: block; font-size: var(--fs-caption); color: var(--ink-3); margin-top: 2px; }

/* 完整榜单 */
.min-hint { font-size: var(--fs-caption); color: var(--ink-3); }
.rank-list { display: flex; flex-direction: column; }
.r-row {
  display: flex; align-items: center; gap: var(--sp-12); min-height: 56px;
  padding: var(--sp-8) var(--sp-8); border-bottom: 1px solid var(--line);
}
.r-row:last-child { border-bottom: none; }
.r-row.is-me { background: var(--brand-soft); border-radius: var(--r-sm); border-bottom-color: transparent; }
.r-rank {
  width: 30px; height: 30px; border-radius: var(--r-full);
  background: var(--fill); color: var(--ink-2);
  display: flex; align-items: center; justify-content: center; flex-shrink: 0;
  font-size: var(--fs-sub); font-weight: 600;
}
.r-rank.is-top1 { background: var(--warn); color: var(--on-brand); }
.r-rank.is-top2 { background: var(--brand); color: var(--on-brand); }
.r-rank.is-top3 { background: var(--brand-soft-2); color: var(--brand-text); }
.r-main { flex: 1; min-width: 0; }
.r-name-line { display: flex; align-items: center; gap: var(--sp-4); }
.r-name {
  font-size: var(--fs-body); font-weight: 600; color: var(--ink);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.r-meta { display: block; font-size: var(--fs-caption); color: var(--ink-3); margin-top: 2px; }
.r-val-col { text-align: right; flex-shrink: 0; }
.r-primary { display: block; font-size: var(--fs-body); font-weight: 600; color: var(--ink); }
.r-secondary { display: block; font-size: var(--fs-caption); color: var(--ink-3); margin-top: 2px; }

/* 我的战绩 */
.me-head {
  display: flex; align-items: stretch; gap: var(--sp-8);
  margin: var(--sp-8) 0 var(--sp-12);
}
.me-rank-box, .me-pace-box {
  flex: 1; background: var(--fill); border-radius: var(--r-sm); padding: var(--sp-12);
  display: flex; flex-direction: column; align-items: center; text-align: center;
}
.me-rank-val { font-size: var(--fs-h1); font-weight: 600; color: var(--brand-text); line-height: var(--lh-h1); }
.me-pace-val { font-size: var(--fs-h2); font-weight: 600; color: var(--ink); line-height: var(--lh-h1); }
.me-rank-lab, .me-pace-lab { font-size: var(--fs-caption); color: var(--ink-3); margin-top: var(--sp-4); }
.me-stats { margin-bottom: var(--sp-12); }
.me-gap {
  display: block; font-size: var(--fs-sub); color: var(--brand-text);
  background: var(--brand-soft); border-radius: var(--r-sm);
  padding: var(--sp-8) var(--sp-12); margin-bottom: var(--sp-12); line-height: var(--lh-sub);
}

/* 全站竞争概览 */
.sum-grid { display: flex; flex-wrap: wrap; gap: var(--sp-8); margin-top: var(--sp-8); }
.sum-cell {
  width: calc(50% - var(--sp-4)); box-sizing: border-box;
  background: var(--fill); border-radius: var(--r-sm); padding: var(--sp-12);
  display: flex; flex-direction: column; gap: 2px;
}
.sum-v { font-size: var(--fs-h3); font-weight: 600; color: var(--ink); }
.sum-l { font-size: var(--fs-caption); color: var(--ink-3); }
.sum-foot { margin-top: var(--sp-12); padding-top: var(--sp-12); border-top: 1px solid var(--line); }
.sum-foot-line { display: block; font-size: var(--fs-caption); color: var(--ink-2); line-height: var(--lh-caption); }
.sum-note { display: block; font-size: var(--fs-caption); color: var(--ink-3); line-height: var(--lh-caption); margin-top: var(--sp-8); }

/* #ifdef H5 */
@media (min-width: 768px) {
  .ctrl-me { display: none; }
}
@media (min-width: 1024px) {
  .wrap.lb-page { max-width: 1064px; padding-top: var(--sp-24); }
}
/* #endif */
</style>
