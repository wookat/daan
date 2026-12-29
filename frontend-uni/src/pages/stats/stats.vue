<template>
  <view class="wrap stats" :class="{ 'is-locked': !hasData }">
    <kg-banner v-if="offlineView" tone="warn" icon="plane" :text="offlineText" action-text="重试" :closable="false" class="offbar" @action="refreshAccountData" />
    <!-- 未登录：横幅（不占首屏大块） -->
    <view v-if="!authUser" class="strip">
      <kg-banner tone="info" icon="user-round" text="登录后错题与记录多端同步" action-text="登录 / 注册" :closable="false" @action="goLogin" />
    </view>

    <!-- 0 数据：整页折叠为 1 张解锁卡 -->
    <template v-if="!hasData">
      <kg-hero-card
        class="unlock-card"
        variant="plain"
        :label="'再答 ' + unlockLeft + ' 题解锁学习统计'"
        :value="totalDone"
        :total="UNLOCK_N"
        unit="题"
        :progress="unlockPct"
        :primary="{ text: '去刷 10 题' }"
        :secondary="{ text: '学习日历' }"
        @primary="goPractice('')"
        @secondary="goCalendar"
      >
        <text class="unlock-s">答满 {{ UNLOCK_N }} 题后，这里会出现学习热力图、五模块能力雷达、错题分布与考点掌握度地图</text>
      </kg-hero-card>
      <view v-if="loadErr" class="err-row">
        <kg-empty-state compact icon="wifi-off" title="统计加载失败" :desc="loadErr" cta-text="重试" @cta="load" />
      </view>
      <kg-card class="sec unlock-lb" clickable chevron @click="goLeaderboard">
        <view class="km-entry">
          <view class="todo-ico is-warn"><l-icon name="trophy" :size="20" tone="on-brand" /></view>
          <view class="grow">
            <view class="lb-head-line">
              <text class="km-entry-t">学习排行榜</text>
              <kg-tag tone="brand">日/周榜</kg-tag>
            </view>
            <text class="km-entry-s">{{ lbPreview.headline }} · {{ lbPreview.subline }}</text>
          </view>
        </view>
      </kg-card>
    </template>

    <kg-two-col v-else>
      <template #main>
        <kg-hero-card variant="plain" label="累计刷题（含模考）" :value="totalDone" unit="题" :streak="streakDays" :secondary="wideScreen ? null : { text: '学习日历' }" @secondary="goCalendar">
          <kg-stat-row :items="heroStats" />
        </kg-hero-card>

        <predict-card ref="predict" :prefetched="statsPredData" />

        <!-- 今日待办 -->
        <kg-card v-if="(reco && reco.items.length) || dueN" class="sec">
          <kg-section-header title="今日待办" />
          <view v-if="dueN" class="todo-row">
            <view class="todo-ico is-warn"><l-icon name="book-open" :size="20" tone="on-brand" /></view>
            <view class="todo-main">
              <text class="todo-name">错题到期复习</text>
              <text class="todo-meta">{{ dueSynced ? dueN + ' 题今日待复习' : offlineView ? '到期数需网络恢复后同步' : '正在同步到期数…' }}</text>
            </view>
            <kg-button variant="primary" size="sm" @click="goBook">去复习</kg-button>
          </view>
          <view v-for="(r, i) in (reco ? reco.items : [])" :key="i" class="todo-row">
            <view class="todo-ico"><l-icon name="target" :size="20" tone="on-brand" /></view>
            <view class="todo-main">
              <text class="todo-name">{{ r.label || r.submodule }}</text>
              <text class="todo-meta">{{ r.reason }} · 正确率 {{ Math.round(r.acc * 100) }}%（{{ r.n }}题）</text>
            </view>
            <kg-button variant="primary" size="sm" @click="goSub(r.module, r.submodule, r.tag3, 'reco')">练10题</kg-button>
          </view>
          <text class="note">基于你的做题历史（正确率/近期趋势/遗忘曲线/考频）自动推荐</text>
        </kg-card>

        <!-- 热力图 -->
        <kg-card class="sec">
          <kg-section-header title="学习热力图 · 近 12 周">
            <template #right><text class="hm-total">学习 {{ hmTotal }} 次(含复习)</text></template>
          </kg-section-header>
          <view class="hm-body">
            <view class="hm-ylab">
              <text v-for="(w, wi) in ['一', '', '三', '', '五', '', '日']" :key="wi" class="hm-yl">{{ w }}</text>
            </view>
            <view class="hm-grid">
              <view v-for="(col, ci) in hmCols" :key="ci" class="hm-col">
                <view v-for="(c, ri) in col" :key="ri" class="hm-c" :class="'lv' + c.lv + (c.future ? ' fut' : '')" :title="c.future ? '' : c.key + ' · ' + c.n + ' 题'" />
              </view>
            </view>
          </view>
          <view class="hm-legend">
            <text class="hm-note">统计练习/模考/复习作答</text>
            <text class="hm-lt">少</text>
            <view v-for="i in [0, 1, 2, 3, 4]" :key="'lg' + i" class="hm-c" :class="'lv' + i" />
            <text class="hm-lt">多</text>
          </view>
        </kg-card>

        <!-- 雷达 -->
        <kg-card class="sec">
          <kg-section-header title="五模块能力雷达" />
          <kg-empty-state v-if="!hasRadar" compact icon="chart-column" title="还没有能力数据" desc="刷几题就能生成你的五模块能力画像" cta-text="去刷题" @cta="goPractice('')" />
          <view v-else class="radar-flex">
            <view class="radar-box">
              <kg-echart :option="statsRadarOption" :height="200" />
            </view>
            <view class="radar-side">
              <text v-if="weakAxes.length" class="rs-t">{{ weakTitle }}</text>
              <view v-for="a in weakAxes" :key="a.key" class="rs-row">
                <text class="rs-name">{{ a.name }}</text>
                <text class="rs-pct num">{{ a.pct }}%</text>
              </view>
              <kg-button v-if="weakAxes.length" variant="secondary" size="lg" block @click="goPractice(weakAxes[0].key, 'weak')">{{ weakAxes.length >= 2 ? '去补弱' : '继续练' }}</kg-button>
            </view>
          </view>
        </kg-card>

        <!-- 近 7 日 -->
        <kg-card v-if="trendHas" class="sec">
          <kg-section-header title="近 7 日正确率" />
          <kg-echart :option="trend7Option" :height="170" />
        </kg-card>

        <!-- 成长轨迹 -->
        <kg-card v-if="growth && growth.weeks.length >= 2" class="sec">
          <kg-section-header title="成长轨迹（周正确率）" />
          <kg-chip-row v-model="gwMod" :options="gwOptions" size="sm" />
          <view class="gw-row" v-for="w in growthRows" :key="w.week">
            <text class="gw-wk">{{ w.label }}</text>
            <view class="bar thin">
              <view class="fill is-ok" :class="{ 'is-bad': w.pct < 60, 'is-warn': w.pct >= 60 && w.pct < 80 }" :style="{ transform: 'scaleX(' + (Math.max(0, Math.min(100, w.pct)) / 100) + ')' }" />
            </view>
            <text class="gw-pct num">{{ w.pct }}%<text class="gw-n">（{{ w.n }}题）</text></text>
          </view>
          <text v-if="growthDelta !== null" class="gw-delta" :class="{ 'is-up': growthDelta >= 0 }">
            {{ growthDeltaLabel }}{{ growthDelta >= 0 ? '提升' : '下降' }} {{ Math.abs(growthDelta) }} 个百分点
          </text>
        </kg-card>

        <!-- 模考趋势 -->
        <kg-card v-if="examTrendD" class="sec">
          <kg-section-header :title="'模考成绩趋势（近 ' + examTrendD.points.length + ' 次）'" />
          <kg-echart :option="examOption" :height="200" @select="onExamBar" />
          <view class="trend-x">
            <text>旧</text>
            <text>最好 {{ examTrendD.best }} 分 · 最近 {{ examTrendD.latest }} 分</text>
            <text>新</text>
          </view>
          <text class="note">点柱查看单次报告 · 不同卷难度不同，仅供参考</text>
        </kg-card>

        <!-- 正确率趋势 -->
        <kg-card v-if="history.length >= 3" class="sec">
          <kg-section-header :title="'正确率趋势（近 ' + trendData.length + ' 次）'" />
          <kg-echart :option="accOption" :height="170" />
          <view class="trend-x">
            <text>旧</text>
            <text>近 {{ trendData.length }} 次平均 {{ trendAvg }}%</text>
            <text>新</text>
          </view>
        </kg-card>

        <!-- 速度趋势 -->
        <kg-card v-if="speedData.length >= 3" class="sec">
          <kg-section-header title="做题速度趋势（平均每题用时）" />
          <kg-echart :option="speedOption" :height="170" />
          <view class="trend-x">
            <text>旧</text>
            <text>近 {{ speedData.length }} 次平均 {{ speedAvg }}s/题（越快越稳）</text>
            <text>新</text>
          </view>
        </kg-card>

        <!-- 练习记录 -->
        <kg-card v-if="history.length" class="sec">
          <kg-section-header title="练习记录" more="逐题回看" @more="goPracticeHistory" />
          <view v-for="(h, i) in history.slice(0, showAllHist ? 30 : 6)" :key="i" class="hist-row">
            <text class="hist-time num">{{ fmtHist(h.t) }}</text>
            <text class="hist-mod" :class="{ 'is-exam': h.exam }">{{ h.exam ? (h.exam === 'full' ? '全真模考' : '迷你模考') : h.module ? modName(h.module) : h.n >= 100 ? '全真模考' : '混合' }}</text>
            <text class="hist-n num">{{ h.correct }}/{{ h.n }}</text>
            <text class="hist-pct num" :class="{ 'is-bad': h.n && Math.round((h.correct / h.n) * 100) < 60 }">{{ h.n ? Math.round((h.correct / h.n) * 100) : 0 }}%</text>
          </view>
          <view v-if="history.length > 6" class="more" role="button" @click="showAllHist = !showAllHist">{{ showAllHist ? '收起' : '展开全部 ' + Math.min(history.length, 30) + ' 条' }}</view>
        </kg-card>

        <!-- 考点地图 -->
        <kg-card v-if="subMap.length" class="sec">
          <kg-section-header title="考点地图" />
          <view v-for="g in subMap" :key="g.module" class="km-group">
            <text class="km-mod">{{ g.name }}</text>
            <view class="km-items">
              <view v-for="s in g.subs" :key="s.sub" class="km-chip" :class="'is-' + s.lv" role="button" @click="goSub(g.module, s.sub)">
                <text class="km-name">{{ s.sub }}</text>
                <text class="km-pct num">{{ s.pct }}% · {{ s.done }}题</text>
              </view>
            </view>
          </view>
          <view class="km-legend">
            <kg-tag tone="bad">&lt;60% 薄弱</kg-tag>
            <kg-tag tone="warn">60–80%</kg-tag>
            <kg-tag tone="ok">&gt;80% 掌握</kg-tag>
            <text class="note">点考点直达专项练习</text>
          </view>
        </kg-card>
      </template>

      <template #aside>
        <!-- 成就勋章 -->
        <kg-card class="sec">
          <kg-section-header title="成就勋章">
            <template #right><text class="hm-total num">已获 {{ medals.filter((m) => m.got).length }}/{{ medals.length }}</text></template>
          </kg-section-header>
          <view class="medals">
            <view v-for="md in medals" :key="md.name" class="medal" :class="{ 'is-got': md.got }">
              <kg-progress shape="ring" :size="48" :value="md.got ? 100 : (md.pct || 0)" :tone="md.got ? 'warn' : 'muted'" class="m-ring" :aria-label="md.name + (md.got ? ' 已达成' : '')">
                <l-icon :name="md.icon" :size="20" :tone="md.got ? 'warn' : 'faint'" />
              </kg-progress>
              <text class="m-name">{{ md.name }}</text>
              <text class="m-sub">{{ md.got ? '已达成' : md.progress }}</text>
            </view>
          </view>
        </kg-card>

        <!-- 学习排行榜入口 -->
        <kg-card class="sec" clickable chevron @click="goLeaderboard">
          <view class="km-entry">
            <view class="todo-ico is-warn"><l-icon name="trophy" :size="20" tone="on-brand" /></view>
            <view class="grow">
              <view class="lb-head-line">
                <text class="km-entry-t">学习排行榜</text>
                <kg-tag tone="brand">日/周榜</kg-tag>
              </view>
              <text class="km-entry-s">{{ lbPreview.headline }}</text>
              <text class="km-entry-s num">{{ lbPreview.subline }}</text>
            </view>
          </view>
          <view v-if="lbPreview.top3.length" class="lb-mini">
            <view v-for="row in lbPreview.top3" :key="row.rank + '-' + row.name" class="lb-mini-row">
              <text class="lb-mini-r num" :class="'is-r' + row.rank">{{ row.rank }}</text>
              <text class="lb-mini-n">{{ row.name }}</text>
              <text class="lb-mini-v num">{{ row.answered }}题 · {{ fmtLbDur(row.study_secs) }}</text>
            </view>
          </view>
        </kg-card>

        <kg-card class="sec" clickable chevron @click="goCalendar">
          <view class="km-entry">
            <view class="todo-ico"><l-icon name="calendar-check" :size="20" tone="on-brand" /></view>
            <view class="grow">
              <text class="km-entry-t">学习日历</text>
              <text class="km-entry-s">连续打卡 {{ streakDays }} 天 · 里程碑与打卡海报</text>
            </view>
          </view>
        </kg-card>

        <kg-card class="sec" clickable chevron @click="goPomo">
          <view class="km-entry">
            <view class="todo-ico"><l-icon name="clock" :size="20" tone="on-brand" /></view>
            <view class="grow">
              <text class="km-entry-t">番茄专注</text>
              <text class="km-entry-s">25 分钟专注 + 5 分钟休息，今日番茄数本地累计</text>
            </view>
          </view>
        </kg-card>

        <kg-card class="sec" clickable chevron @click="goPlanSetup">
          <view class="km-entry">
            <view class="todo-ico"><l-icon name="calendar" :size="20" tone="on-brand" /></view>
            <view class="grow">
              <text class="km-entry-t">学习计划</text>
              <text class="km-entry-s">报考画像与每日任务，可随时重新制定</text>
            </view>
          </view>
        </kg-card>

        <!-- 掌握度地图入口 -->
        <kg-card class="sec" clickable chevron @click="goMasteryMap">
          <view class="km-entry">
            <kg-progress shape="ring" :size="48" :value="kmCov || 0" class="km-ring" aria-label="考点覆盖率">
              <text class="km-cov-t num">{{ kmCov != null ? kmCov + '%' : '--' }}</text>
            </kg-progress>
            <view class="grow">
              <text class="km-entry-t">考点掌握度地图</text>
              <text class="km-entry-s">按一级到三级考点看清每处掌握度{{ kmCov != null ? '，已覆盖 ' + kmCov + '% 考点' : '' }}</text>
            </view>
          </view>
        </kg-card>

        <!-- 错题模块分布 -->
        <kg-card class="sec">
          <kg-section-header title="错题模块分布" />
          <kg-empty-state v-if="loadErr && !byModule.length" compact icon="wifi-off" title="加载失败" :desc="loadErr" cta-text="重试" @cta="load" />
          <kg-empty-state v-else-if="!byModule.length" compact icon="inbox" title="暂无错题" desc="答错的题会汇集到这里，按模块统计" />
          <view v-for="m in shownModules" :key="m.module" class="mrow" role="button" @click="goPractice(m.module)">
            <view class="mrow-main">
              <view class="blabel">
                <text>{{ modName(m.module) }}</text>
                <text class="bn num">×{{ m.n }}</text>
              </view>
              <kg-progress :value="m.n" :max="total" :module="m.module" />
            </view>
            <l-icon name="chevron-right" :size="20" tone="faint" />
          </view>
          <view v-if="byModule.length > 3" class="more" role="button" @click="modOpen = !modOpen">{{ modOpen ? '收起' : '展开全部 ' + byModule.length + ' 个模块' }}</view>
        </kg-card>

        <!-- 高频错题型 -->
        <kg-card class="sec">
          <kg-section-header title="高频错题型 TOP10" />
          <kg-empty-state v-if="loadErr && !byType.length" compact icon="wifi-off" title="加载失败" :desc="loadErr" cta-text="重试" @cta="load" />
          <kg-empty-state v-else-if="!byType.length" compact icon="inbox" title="暂无数据" desc="错题积累后会按题型聚合" />
          <view v-else class="top-chips">
            <view v-for="t in shownTypes" :key="t.question_type" class="top-chip" role="button" @click="goType(t)">
              <text class="tc-name">{{ typeName(t.question_type) }}</text>
              <text class="tc-n num">×{{ t.n }}</text>
            </view>
            <view v-if="byType.length > 5" class="top-chip is-more" role="button" @click="topOpen = !topOpen">{{ topOpen ? '收起' : '+' + (byType.length - 5) }}</view>
          </view>
        </kg-card>

        <!-- 错因分布 -->
        <kg-card v-if="byReason.length" class="sec">
          <kg-section-header title="错因分布" />
          <view
            v-for="r in byReason"
            :key="r.error_reason"
            class="brow brow-link"
            role="button"
            :aria-label="'查看' + r.error_reason + '错题'"
            @click="goReasonBook(r.error_reason)"
          >
            <view class="blabel">
              <text>{{ r.error_reason }}</text>
              <text class="bn num">×{{ r.n }} ›</text>
            </view>
            <view class="bar"><view class="fill is-warn" :style="{ transform: 'scaleX(' + (reasonTotal ? Math.min(1, r.n / reasonTotal) : 0) + ')' }" /></view>
          </view>
        </kg-card>

        <!-- 申论 -->
        <kg-card v-if="slStats && slStats.total" class="sec">
          <kg-section-header title="申论学习" more="作答记录" @more="goShenlun" />
          <view class="sl-row">
            <kg-number :value="slStats.total" class="sl-num" />
            <text class="sl-lab">次 AI 批改</text>
            <text v-if="slStats.last_at" class="sl-last">最近 {{ slLast }}</text>
          </view>
          <view v-if="slStats.avg_pct != null || slStats.rewrite_gain != null" class="sl-kpis">
            <view v-if="slStats.avg_pct != null" class="sl-kpi">
              <text class="sl-kpi-k">平均得分率</text>
              <text class="sl-kpi-v num">{{ slStats.avg_pct }}%</text>
            </view>
            <view v-if="slStats.rewrite_gain != null" class="sl-kpi">
              <text class="sl-kpi-k">二改平均涨分</text>
              <text class="sl-kpi-v num" :class="slStats.rewrite_gain > 0 ? 'is-gain' : 'is-flat'">{{ slStats.rewrite_gain > 0 ? '+' + slStats.rewrite_gain : slStats.rewrite_gain }} 分</text>
            </view>
          </view>
          <view class="sl-types">
            <kg-tag v-for="t in slStats.by_type" :key="t.qtype" tone="brand">
              {{ t.qtype }} ×{{ t.n }}<template v-if="t.avg_score != null"> · 均分 {{ t.avg_score }}</template><template v-if="t.avg_pct != null"> · {{ t.avg_pct }}%</template>
            </kg-tag>
          </view>
          <view v-if="slStats.trend && slStats.trend.length >= 2" class="sl-trend">
            <text class="sl-trend-t">近 {{ Math.min(slStats.trend.length, 12) }} 次申论得分率趋势</text>
            <kg-echart :option="slTrendOption" :height="170" />
          </view>
          <template v-if="slStats.issues && slStats.issues.length">
            <view class="sl-ih" role="button" @click="slIssuesOpen = !slIssuesOpen">
              <text>近期问题点（{{ slStats.issues.length }}）</text>
              <l-icon name="chevron-down" :size="16" tone="muted" class="chev" :class="{ 'is-open': slIssuesOpen }" />
            </view>
            <kg-collapse :open="slIssuesOpen">
              <view v-for="(it, i) in slStats.issues" :key="i" class="sl-issue">
                <kg-tag :tone="it.kind === '提升建议' ? 'warn' : 'bad'">{{ it.kind === '提升建议' ? '建议' : '遗漏' }}</kg-tag>
                <text class="sl-it">{{ it.text }}</text>
              </view>
              <text class="note">来自你最近的 AI 批改结果，供针对性强化</text>
            </kg-collapse>
          </template>
        </kg-card>
      </template>
    </kg-two-col>
  </view>
</template>

<script>
import { request, snapPeek, anonUid, getAuthUser, fetchCheckinSummary, trackEvent, isStaleUidErr } from '../../api/api.js';
import { checkinStreak, cnWeekKey } from '../../home/checkin.js';
import { examTrend } from '../../exam/exam-trend.js';
import { snapshotViewMixin } from '../../practice/snapshot-view.js';
import { setBookBadge } from '../../utils/tabbar-badge.js';
import { visColors } from '../../utils/vis-colors.js';
import { motionDuration } from '../../a11y/a11y-motion.js';
import { formatStudyDuration, leaderboardPreviewSummary } from '../../stats/leaderboard.js';
import { loadUidPStats } from '../../services/offline.js';

// 统一柱状图底座：带坐标虚线、悬停提示与数值标签
function barOption(c, data, { yMax = 100, labels = null, markY = null, markLabel = '', unit = '', showLabel = false } = {}) {
  return {
    animationDuration: motionDuration(360),
    tooltip: {
      trigger: 'axis',
      confine: true,
      backgroundColor: c.card,
      borderColor: c.line,
      borderWidth: 1,
      textStyle: { color: c.ink, fontSize: 12 },
      valueFormatter: (v) => (unit ? `${v}${unit}` : String(v)),
    },
    grid: { left: 4, right: 4, top: markY != null || showLabel ? 22 : 8, bottom: labels ? 2 : 4, containLabel: !!labels },
    xAxis: {
      type: 'category',
      data: labels || data.map((d, i) => i + 1),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: labels ? { color: c.ink3, fontSize: 11 } : { show: false },
    },
    yAxis: {
      type: 'value',
      max: yMax,
      splitNumber: 2,
      axisLabel: { show: false },
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { show: true, lineStyle: { color: c.line, type: 'dashed' } },
    },
    series: [{
      type: 'bar',
      data,
      barMaxWidth: 28,
      barMinHeight: 4,
      barCategoryGap: '35%',
      itemStyle: { borderRadius: [4, 4, 0, 0] },
      label: showLabel
        ? {
            show: true,
            position: 'top',
            color: c.ink2,
            fontSize: 11,
            formatter: (p) => (p.value > 0 ? `${p.value}${unit}` : ''),
          }
        : { show: false },
      emphasis: { itemStyle: { opacity: 0.75 } },
      ...(markY != null
        ? {
            markLine: {
              symbol: 'none',
              silent: true,
              lineStyle: { color: c.warn, type: 'dashed', width: 1 },
              label: { position: 'insideEndTop', color: c.warn, fontSize: 11, formatter: markLabel },
              data: [{ yAxis: markY }],
            },
          }
        : {}),
    }],
  };
}

function pctColor(c, pct) {
  return pct < 60 ? c.bad : pct < 80 ? c.warn : c.brand;
}

const MODS = [
  { key: 'ziliao', name: '资料' },
  { key: 'shuliang', name: '数量' },
  { key: 'yanyu', name: '言语' },
  { key: 'panduan', name: '判断' },
  { key: 'changshi', name: '常识' },
];

/** 0 数据折叠阈值：答满该题数前整页只显示解锁卡 */
const UNLOCK_N = 10;

export default {
  mixins: [snapshotViewMixin({ noun: '统计', reload: 'refreshAccountData' })],
  data() {
    const ww = (uni.getSystemInfoSync && uni.getSystemInfoSync().windowWidth) || 0;
    return { UNLOCK_N, wideScreen: ww >= 1024, authUser: getAuthUser(), loadErr: '', byModule: [], byType: [], byReason: [], pstats: { byModule: {}, days: {} }, kmCov: null, history: [], showAllHist: false, growth: null, reco: null, dueN: 0, dueSynced: false, gwMod: '', slStats: null, slIssuesOpen: false, modOpen: false, topOpen: false, hmDays: null, svStreak: null, examAttempts: null, examTarget: null, statsPredData: null, lbData: null, themeTick: 0 };
  },
  computed: {
    hasData() {
      return this.totalDone >= UNLOCK_N || this.hmTotal >= UNLOCK_N || !!(this.slStats && this.slStats.total > 0);
    },
    unlockLeft() {
      return Math.max(UNLOCK_N - this.totalDone, 1);
    },
    unlockPct() {
      return Math.min(100, Math.round((this.totalDone / UNLOCK_N) * 100));
    },
    heroStats() {
      return [
        { label: '总正确率', value: this.totalDone ? this.accPct + '%' : '—', tone: 'ok' },
        { label: '连续打卡', value: this.streakDays, unit: '天', tone: 'brand' },
        { label: '近 12 周学习', value: this.hmTotal, unit: '次' },
      ];
    },
    gwOptions() {
      return [{ label: '整体', value: '' }].concat(this.gwMods.map((m) => ({ label: m.name, value: m.key })));
    },
    shownModules() {
      return this.modOpen ? this.byModule : this.byModule.slice(0, 3);
    },
    shownTypes() {
      return this.topOpen ? this.byType : this.byType.slice(0, 5);
    },
    lbPreview() {
      return leaderboardPreviewSummary(this.lbData);
    },
    weakAxes() {
      // 有作答（n>0）即有数据；全错模块 pct=0 仍是最薄弱
      return this.axes
        .filter((a) => a.n > 0)
        .sort((a, b) => a.pct - b.pct)
        .slice(0, 2);
    },
    weakTitle() {
      // 仅 1 个模块有作答时无从比较「最薄弱」
      return this.weakAxes.length >= 2 ? '最薄弱' : '已练模块';
    },
    slLast() {
      if (!this.slStats || !this.slStats.last_at) return '';
      const d = new Date(this.slStats.last_at * 1000);
      const p = (n) => (n < 10 ? '0' + n : n);
      return p(d.getMonth() + 1) + '-' + p(d.getDate());
    },
    slTrendOption() {
      void this.themeTick;
      const list = (this.slStats && Array.isArray(this.slStats.trend) ? this.slStats.trend : []).slice(-12);
      if (list.length < 2) return {};
      const c = visColors();
      return {
        animationDuration: motionDuration(360),
        tooltip: {
          trigger: 'axis',
          confine: true,
          backgroundColor: c.card,
          borderColor: c.line,
          borderWidth: 1,
          textStyle: { color: c.ink, fontSize: 12 },
          formatter: (params) => {
            const p = Array.isArray(params) ? params[0] : params;
            const it = list[p && p.dataIndex];
            if (!it) return '';
            const sc = it.score != null && it.max_score ? ` ${it.score}/${it.max_score}分` : '';
            return `${it.qtype || '申论'}${sc}（${it.pct}%）`;
          },
        },
        grid: { left: 32, right: 12, top: 20, bottom: 22 },
        xAxis: {
          type: 'category',
          data: list.map((_, i) => `第${i + 1}次`),
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: { color: c.ink3, fontSize: 11 },
        },
        yAxis: {
          type: 'value',
          min: 0,
          max: 100,
          splitNumber: 2,
          axisLabel: { color: c.ink3, fontSize: 11, formatter: '{value}%' },
          axisLine: { show: false },
          axisTick: { show: false },
          splitLine: { show: true, lineStyle: { color: c.line, type: 'dashed' } },
        },
        series: [{
          type: 'line',
          smooth: true,
          symbolSize: 6,
          data: list.map((t) => Number(t.pct) || 0),
          lineStyle: { color: c.brand, width: 2 },
          itemStyle: { color: c.brand },
          areaStyle: { color: c.brand, opacity: 0.14 },
        }],
      };
    },
    examTrendD() {
      return examTrend(this.examAttempts, this.examTarget);
    },
    speedData() {
      return this.history
        .filter((h) => h.n && h.secs)
        .slice(0, 14)
        .reverse()
        .map((h) => Math.round(h.secs / h.n));
    },
    speedAvg() {
      const d = this.speedData;
      return d.length ? Math.round(d.reduce((a, b) => a + b, 0) / d.length) : 0;
    },
    gwMods() {
      if (!this.growth) return [];
      const seen = new Set();
      this.growth.weeks.forEach((w) => Object.keys(w.modules || {}).forEach((k) => seen.add(k)));
      return MODS.filter((m) => seen.has(m.key));
    },
    growthRows() {
      if (!this.growth) return [];
      const rows = this.growth.weeks.slice(-8).map((w) => {
        const [y, wk] = w.week.split('-');
        const src = this.gwMod ? (w.modules || {})[this.gwMod] || { n: 0, c: 0 } : w;
        return {
          week: w.week,
          label: y.slice(2) + '年第' + Number(wk) + '周',
          n: src.n,
          pct: src.n ? Math.round((src.c / src.n) * 100) : 0,
        };
      });
      return this.gwMod ? rows.filter((x) => x.n > 0) : rows;
    },
    growthDelta() {
      const r = this.growthRows;
      if (r.length < 2) return null;
      return r[r.length - 1].pct - r[r.length - 2].pct;
    },
    growthDeltaLabel() {
      // 服务端 weeks 只含有作答的周：末两行是「本周 / 上周」才这么叫，否则点名两周
      const r = this.growthRows;
      if (r.length < 2) return '';
      const last = r[r.length - 1];
      const prev = r[r.length - 2];
      const today = this.cnToday;
      const lastWeek = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 7);
      if (last.week === cnWeekKey(today) && prev.week === cnWeekKey(lastWeek)) return '本周比上周';
      return last.label + '比' + prev.label;
    },
    trendData() {
      return this.history
        .slice(0, 14)
        .reverse()
        .map((h) => (h.n ? Math.round((h.correct / h.n) * 100) : 0));
    },
    trendAvg() {
      if (!this.trendData.length) return 0;
      return Math.round(this.trendData.reduce((a, b) => a + b, 0) / this.trendData.length);
    },
    total() {
      return this.byModule.reduce((s, m) => s + m.n, 0) || 1;
    },
    totalDone() {
      // 服务端 answer_log 全量口径优先（含时政，与热力图/掌握度地图同源），离线降级本地 pstats
      const sv = this.growth && this.growth.total;
      if (sv) return sv.n || 0;
      return Object.values(this.pstats.byModule).reduce((s, m) => s + m.done, 0);
    },
    accPct() {
      const done = this.totalDone;
      if (!done) return 0;
      const sv = this.growth && this.growth.total;
      const c = sv
        ? sv.c || 0
        : Object.values(this.pstats.byModule).reduce((s, m) => s + m.correct, 0);
      return Math.round((c / done) * 100);
    },
    hmDayMap() {
      // 服务端 answer_log（按 uid）优先，未返回时降级本地 pstats
      if (this.hmDays) {
        const m = {};
        for (const [k, v] of Object.entries(this.hmDays)) m[k] = (v && v.n) || 0;
        return m;
      }
      return (this.pstats && this.pstats.days) || {};
    },
    // 服务端 days 按东八区日界计日，网格/合计同样用东八区“今天”，避免跨时区设备当日作答不落图
    cnToday() {
      const now = new Date();
      return new Date(now.getTime() + (now.getTimezoneOffset() + 8 * 60) * 60000);
    },
    hmCols() {
      const days = this.hmDayMap;
      const today = this.cnToday;
      const dow = (today.getDay() + 6) % 7; // 周一=0
      const cols = [];
      // 本周周一往前推 11 周，共 12 列
      const start = new Date(today.getFullYear(), today.getMonth(), today.getDate() - dow - 77);
      for (let w = 0; w < 12; w++) {
        const col = [];
        for (let r = 0; r < 7; r++) {
          const d = new Date(start.getFullYear(), start.getMonth(), start.getDate() + w * 7 + r);
          const future = d > today;
          const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
          const n = days[key] || 0;
          let lv = 0;
          if (n >= 30) lv = 4;
          else if (n >= 15) lv = 3;
          else if (n >= 5) lv = 2;
          else if (n > 0) lv = 1;
          col.push({ lv, future, key, n });
        }
        cols.push(col);
      }
      return cols;
    },
    hmTotal() {
      const days = this.hmDayMap;
      const today = this.cnToday;
      const dow = (today.getDay() + 6) % 7;
      const from = new Date(today.getFullYear(), today.getMonth(), today.getDate() - dow - 77);
      let s = 0;
      for (const [k, n] of Object.entries(days)) {
        const d = new Date(k + 'T00:00:00');
        if (d >= from && d <= today) s += n;
      }
      return s;
    },
    streakDays() {
      if (this.svStreak != null) return this.svStreak;
      return checkinStreak(this.pstats);
    },
    masteredCount() {
      // 已掌握道数取 /api/growth 聚合字段（loadGrowth 已先铺快照），不再为一个数字拉错题全表
      const m = this.growth && this.growth.mistakes;
      return m ? m.mastered || 0 : 0;
    },
    medals() {
      const done = this.totalDone;
      const streak = this.streakDays;
      const best = this.pstats.bestStreak || 0;
      const zhan = this.masteredCount;
      const m = (icon, name, cur, target, unit) => ({ icon, name, got: cur >= target, progress: cur + '/' + target + ' ' + unit, pct: Math.min(100, Math.round((cur / target) * 100)) });
      return [
        m('sprout', '初战告捷', done, 10, '题'),
        m('dumbbell', '小有所成', done, 100, '题'),
        m('trophy', '刷题大师', done, 500, '题'),
        m('flame', '三日不辍', streak, 3, '天'),
        m('zap', '七日连环', streak, 7, '天'),
        m('target', '十连对', best, 10, '连对'),
        m('swords', '斩题十道', zhan, 10, '道'),
        m('crown', '百题斩', zhan, 100, '道'),
      ];
    },
    trend() {
      const svDays = this.hmDays;
      const days = this.pstats.days || {};
      const dc = this.pstats.daysCorrect || {};
      const today = this.cnToday;
      const out = [];
      for (let i = 6; i >= 0; i--) {
        const d = new Date(today.getFullYear(), today.getMonth(), today.getDate() - i);
        const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
        let done = 0;
        let correct = 0;
        if (svDays && svDays[key]) {
          done = svDays[key].n || 0;
          correct = svDays[key].correct || 0;
        } else if (!svDays) {
          done = days[key] || 0;
          correct = dc[key] || 0;
        }
        out.push({
          key,
          label: i === 0 ? '今天' : `${d.getMonth() + 1}/${d.getDate()}`,
          done,
          pct: done ? Math.round((correct / done) * 100) : 0,
        });
      }
      return out;
    },
    trendHas() {
      return this.trend.some((t) => t.done > 0);
    },
    trend7Option() {
      void this.themeTick;
      const c = visColors();
      return barOption(
        c,
        this.trend.map((t) => ({
          value: t.done ? (t.pct > 0 ? t.pct : 2) : 0,
          itemStyle: { color: !t.done ? c.fill : t.pct < 60 ? c.warn : c.brand },
          label: { show: t.done > 0, position: 'top', color: c.ink2, fontSize: 11, formatter: () => `${t.pct}%` },
        })),
        { labels: this.trend.map((t) => t.label), unit: '%', showLabel: true }
      );
    },
    examOption() {
      void this.themeTick;
      const c = visColors();
      const d = this.examTrendD;
      if (!d) return {};
      const max = d.scaleMax || 100;
      return barOption(
        c,
        d.points.map((p) => ({
          value: p.score,
          itemStyle: { color: p.score < max * 0.6 ? c.bad : p.score < max * 0.8 ? c.warn : c.brand },
        })),
        { yMax: max, markY: d.target != null ? d.target : null, markLabel: d.target != null ? '目标 ' + d.target : '', unit: '分', showLabel: true }
      );
    },
    accOption() {
      void this.themeTick;
      const c = visColors();
      return barOption(
        c,
        this.trendData.map((p) => ({ value: p, itemStyle: { color: pctColor(c, p) } })),
        { unit: '%' }
      );
    },
    speedOption() {
      void this.themeTick;
      const c = visColors();
      return barOption(
        c,
        this.speedData.map((s) => ({
          value: s,
          itemStyle: { color: s > 90 ? c.bad : s > 60 ? c.warn : c.brand },
        })),
        { yMax: 120, unit: 's' }
      );
    },
    reasonTotal() {
      return this.byReason.reduce((s, r) => s + r.n, 0) || 1;
    },
    axes() {
      // 服务端 answer_log 全量分模块（按 uid）优先，与掌握度地图/预测卡同口径；离线降级本地 pstats
      const sv = this.growth && this.growth.modules;
      return MODS.map((m) => {
        if (sv) {
          const s = sv[m.key] || { n: 0, c: 0 };
          const n = s.n || 0;
          return { ...m, n, pct: n ? Math.round(((s.c || 0) / n) * 100) : 0 };
        }
        const s = this.pstats.byModule[m.key] || { done: 0, correct: 0 };
        const n = s.done || 0;
        return { ...m, n, pct: n ? Math.round(((s.correct || 0) / n) * 100) : 0 };
      });
    },
    hasRadar() {
      return this.axes.some((a) => a.n > 0);
    },
    subMap() {
      const NAMES = { ziliao: '资料分析', shuliang: '数量关系', yanyu: '言语理解', panduan: '判断推理', changshi: '常识判断' };
      const bySub = this.pstats.bySub || {};
      const groups = {};
      for (const [key, s] of Object.entries(bySub)) {
        const [mod, sub] = key.split('|');
        if (!sub || s.done < 3) continue;
        const pct = Math.round((s.correct / s.done) * 100);
        if (!groups[mod]) groups[mod] = [];
        groups[mod].push({ sub, done: s.done, pct, lv: pct < 60 ? 'lo' : pct <= 80 ? 'mid' : 'hi' });
      }
      return Object.entries(groups).map(([m, subs]) => ({
        module: m,
        name: NAMES[m] || m,
        subs: subs.sort((a, b) => a.pct - b.pct),
      }));
    },
    statsRadarOption() {
      void this.themeTick;
      const c = visColors();
      return {
        animationDuration: motionDuration(360),
        radar: {
          indicator: this.axes.map((a) => ({ name: `${a.name} ${a.n ? a.pct + '%' : '未练'}`, max: 100 })),
          radius: '60%',
          center: ['50%', '52%'],
          splitNumber: 2,
          axisName: { color: c.ink2, fontSize: 11 },
          splitArea: { areaStyle: { color: [c.fill, c.card] } },
          splitLine: { lineStyle: { color: c.line } },
          axisLine: { lineStyle: { color: c.line } },
        },
        series: [{
          type: 'radar',
          symbolSize: 4,
          data: [{
            value: this.axes.map((a) => a.pct),
            lineStyle: { color: c.brand, width: 2 },
            itemStyle: { color: c.brand },
            areaStyle: { color: c.brand, opacity: 0.25 },
          }],
        }],
      };
    },
  },
  onLoad() {
    this._onAuth = () => {
      const u = getAuthUser();
      if ((u ? u.uid : null) === (this.authUser ? this.authUser.uid : null)) return;
      this.resetAccountState();
    };
    this._onTheme = () => { this.themeTick += 1; };
    uni.$on('authChanged', this._onAuth);
    uni.$on('themeChanged', this._onTheme);
  },
  onUnload() {
    if (this._onAuth) uni.$off('authChanged', this._onAuth);
    if (this._onTheme) uni.$off('themeChanged', this._onTheme);
    this.unbindNet();
  },
  onShow() {
    this.refreshAccountData();
  },
  onResize(res) {
    const w = (res && res.size && res.size.windowWidth) || ((uni.getSystemInfoSync && uni.getSystemInfoSync().windowWidth) || 0);
    this.wideScreen = w >= 1024;
  },
  watch: {
    // 解锁卡 → 完整页切换后 predict-card 才挂载，仅无预取时补一次加载
    hasData(v) {
      if (v) this.$nextTick(() => this.$refs.predict && !this.statsPredData && this.$refs.predict.load());
    },
  },
  methods: {
    refreshAccountData() {
      this.beginSnapshotRound();
      this.authUser = getAuthUser();
      this.pstats = loadUidPStats(anonUid());
      this.history = this.loadHist();
      this.loadLeaderboardPreview();
      this.loadBundle().then((ok) => {
        if (ok) return;
        this.loadHeatmap();
        if (this.$refs.predict) this.$refs.predict.load();
        this.loadGrowth();
        this.loadReco();
        this.loadSlStats();
        this.loadMastery();
        this.loadExamTrend();
        this.load();
      });
    },
    applyBundle(d, isSnap = false) {
      if (!d || typeof d !== 'object') return false;
      const stale = isSnap ? true : !!this.noteSnapshot(d);
      if (d.summary) {
        this.hmDays = d.summary.days || {};
        if (d.summary.streak != null) this.svStreak = d.summary.streak;
        if (!this._hmTracked && !isSnap) {
          this._hmTracked = true;
          trackEvent('heatmap_view', 'stats');
        }
      }
      if (d.growth) this.growth = d.growth;
      if (d.recommend) this.reco = d.recommend;
      if (d.due_total != null) {
        this.dueN = d.due_total || 0;
        if (!stale) {
          this.dueSynced = true;
          setBookBadge(this.dueN);
        } else {
          this.dueSynced = false;
        }
      }
      if (d.shenlun_stats) this.slStats = d.shenlun_stats;
      if ('mastery_cov' in d) this.kmCov = d.mastery_cov;
      if (d.exam_attempts) this.examAttempts = d.exam_attempts;
      if ('target_score' in d) this.examTarget = d.target_score;
      if (d.predict) this.statsPredData = d.predict;
      if (d.stats) {
        this.paintStats(d.stats);
        if (!isSnap && !stale) this.settleSnapshotRound();
      }
      return true;
    },
    async loadBundle() {
      this.loadErr = '';
      const bp = '/api/stats_bundle?uid=' + encodeURIComponent(anonUid());
      const snap = snapPeek(bp);
      if (snap) this.applyBundle(snap, true);
      try {
        const d = await request(bp);
        this.applyBundle(d, false);
        return true;
      } catch (e) {
        if (isStaleUidErr(e)) return true;
        return false;
      }
    },
    resetAccountState() {
      this.hmDays = null;
      this.svStreak = null;
      this.kmCov = null;
      this.examAttempts = null;
      this.examTarget = null;
      this.statsPredData = null;
      this.growth = null;
      this.reco = null;
      this.dueN = 0;
      this.dueSynced = false;
      this.slStats = null;
      this.byModule = [];
      this.byType = [];
      this.byReason = [];
      this.lbData = null;
      this.loadErr = '';
      if (this.$refs.predict && this.$refs.predict.reset) this.$refs.predict.reset();
      this.refreshAccountData();
    },
    loadHist() {
      // 本地练习记录按当前身份隔离；无 uid 的历史记录一次性归属到当前身份（升级前设备默认单身份）
      try {
        const uid = anonUid();
        let hist = uni.getStorageSync('practiceHistory') || [];
        if (hist.some((h) => !h.uid)) {
          hist = hist.map((h) => (h.uid ? h : { ...h, uid }));
          uni.setStorageSync('practiceHistory', hist);
        }
        return hist.filter((h) => h.uid === uid);
      } catch (e) {
        return [];
      }
    },
    async loadExamTrend() {
      try {
        const uid = encodeURIComponent(anonUid());
        const [att, prof] = await Promise.all([
          request('/api/exam/attempts?uid=' + uid + '&limit=20'),
          request('/api/profile?uid=' + uid)
        ]);
        this.noteSnapshot(att);
        this.noteSnapshot(prof);
        this.examAttempts = att.items || [];
        this.examTarget = prof.profile && prof.profile.target_score != null ? prof.profile.target_score : null;
      } catch (e) {
        /* 非关键路径：失败不渲染 */
      }
    },
    goExamReport(id) {
      uni.navigateTo({ url: '/pkgA/exam/report?attempt_id=' + id });
    },
    onExamBar(p) {
      const pt = this.examTrendD && this.examTrendD.points[p.dataIndex];
      if (pt) this.goExamReport(pt.id);
    },
    async loadHeatmap() {
      try {
        const d = await fetchCheckinSummary();
        this.noteSnapshot(d);
        this.hmDays = d.days || {};
        if (d.streak != null) this.svStreak = d.streak;
        if (!this._hmTracked) {
          this._hmTracked = true;
          trackEvent('heatmap_view', 'stats');
        }
      } catch (e) { /* 降级用本地 pstats */ }
    },
    goCalendar() {
      uni.navigateTo({ url: '/pages/stats/calendar' });
    },
    goLeaderboard() {
      uni.navigateTo({ url: '/pkgA/stats/leaderboard' });
    },
    fmtLbDur(secs) {
      return formatStudyDuration(secs);
    },
    async loadLeaderboardPreview() {
      const p = '/api/leaderboard?period=week&metric=count&uid=' + encodeURIComponent(anonUid()) + '&limit=3';
      const snap = snapPeek(p);
      if (snap) this.lbData = snap;
      try {
        const d = await request(p);
        this.noteSnapshot(d);
        this.lbData = d;
      } catch (e) { /* 非关键路径 */ }
    },
    goPomo() {
      uni.navigateTo({ url: '/pages/stats/pomo' });
    },
    goPlanSetup() {
      uni.setStorageSync('openPlanSetup', '1');
      uni.switchTab({ url: '/pages/home/home' });
    },
    goLogin() {
      uni.navigateTo({ url: '/pkgA/user/login' });
    },
    fmtHist(t) {
      const d = new Date(t);
      const p = (x) => (x < 10 ? '0' + x : x);
      return `${d.getMonth() + 1}/${d.getDate()} ${p(d.getHours())}:${p(d.getMinutes())}`;
    },
    typeName(t) {
      if (!t) return '未分类';
      return String(t).replace(/^(数量关系|数学运算|资料分析|言语理解(与表达)?|判断推理|逻辑判断|常识判断|常识)[-－·：:]/, '');
    },
    modName(m) {
      const NAMES = { ziliao: '资料分析', shuliang: '数量关系', yanyu: '言语理解', panduan: '判断推理', changshi: '常识判断' };
      return NAMES[m] || m || '未分类';
    },
    goPractice(mod, source) {
      const KEY = { '资料分析': 'ziliao', '数量关系': 'shuliang', '言语理解': 'yanyu', '判断推理': 'panduan', '常识判断': 'changshi' };
      const k = KEY[mod] || (Object.values(KEY).includes(mod) ? mod : '');
      if (k) uni.setStorageSync('practiceLaunch', { kind: 'start', module: k, source: source || null });
      uni.navigateTo({ url: '/pages/practice/practice' });
    },
    goType(t) {
      const raw = String((t && t.question_type) || '');
      const m = /^(数量关系|数学运算|资料分析|言语理解(?:与表达)?|判断推理|逻辑判断|常识判断|常识)[-－·：:]/.exec(raw);
      const MAP = { 数量关系: 'shuliang', 数学运算: 'shuliang', 资料分析: 'ziliao', 言语理解: 'yanyu', 言语理解与表达: 'yanyu', 判断推理: 'panduan', 逻辑判断: 'panduan', 常识判断: 'changshi', 常识: 'changshi' };
      const mod = (t && t.module) || (m ? MAP[m[1]] : '');
      this.goPractice(mod || '');
    },
    goBook() {
      uni.setStorageSync('autoStartReview', 1);
      uni.switchTab({ url: '/pages/book/book' });
    },
    goReasonBook(reason) {
      if (reason) uni.setStorageSync('bookRzIntent', reason);
      uni.switchTab({ url: '/pages/book/book' });
    },
    async loadMastery() {
      const p = '/api/mastery/map?uid=' + encodeURIComponent(anonUid());
      const snap = snapPeek(p);
      if (snap) this.kmCov = snap.cold ? null : (snap.coverage && snap.coverage.pct) || null;
      try {
        const d = await request(p);
        this.noteSnapshot(d);
        this.kmCov = d.cold ? null : (d.coverage && d.coverage.pct) || null;
      } catch (e) { /* 非关键路径 */ }
    },
    goMasteryMap() {
      uni.navigateTo({ url: '/pkgA/stats/mastery-map' });
    },
    goPracticeHistory() {
      uni.navigateTo({ url: '/pkgA/stats/practice-history' });
    },
    goSub(module, sub, tag3, source) {
      uni.setStorageSync('practicePreset', { module, submodule: sub, count: 10, adaptive: true, tag3: tag3 || null, source: source || null });
      uni.navigateTo({ url: '/pages/practice/practice' });
    },
    async loadSlStats() {
      const uid = uni.getStorageSync('anonUid');
      if (!uid) return;
      const p = '/api/shenlun/stats?uid=' + encodeURIComponent(uid);
      const snap = snapPeek(p);
      if (snap) this.slStats = snap;
      try {
        const d = await request(p);
        this.noteSnapshot(d);
        this.slStats = d;
      } catch (e) { /* 非关键路径 */ }
    },
    goShenlun() {
      uni.navigateTo({ url: '/pkgA/shenlun/shenlun?tab=r' });
    },
    async loadGrowth() {
      const uid = uni.getStorageSync('anonUid');
      if (!uid) return;
      const p = '/api/growth?uid=' + encodeURIComponent(uid);
      const snap = snapPeek(p);
      if (snap) this.growth = snap;
      try {
        const d = await request(p);
        this.noteSnapshot(d);
        this.growth = d;
      } catch (e) { /* 非关键路径 */ }
    },
    async loadReco() {
      const uid = uni.getStorageSync('anonUid');
      if (!uid) return;
      const rp = '/api/recommend?uid=' + encodeURIComponent(uid);
      const rSnap = snapPeek(rp);
      if (rSnap) this.reco = rSnap;
      const vp = '/api/review?uid=' + encodeURIComponent(anonUid());
      const vSnap = snapPeek(vp);
      if (vSnap) this.dueN = vSnap.total || 0;
      // 两个端点互不依赖：并发发出，到期行不等推荐回包（非关键路径，各自失败只影响自身）
      await Promise.all([
        (async () => {
          try {
            const d = await request(rp);
            this.noteSnapshot(d);
            this.reco = d;
          } catch (e) { /* 非关键路径 */ }
        })(),
        (async () => {
          try {
            const d = await request(vp);
            // 旧快照的到期数不当「今日待复习」陈述（与错题本 R571 同口径）：保留快照/上轮值撑行，dueSynced 置 false
            if (!this.noteSnapshot(d)) {
              this.dueN = d.total || 0;
              this.dueSynced = true;
            } else {
              this.dueSynced = false;
            }
            if (this.dueSynced) setBookBadge(this.dueN);
          } catch (e) { /* 非关键路径 */ }
        })(),
      ]);
    },
    paintStats(d) {
      this.byModule = d.by_module;
      this.byType = d.by_type;
      this.byReason = d.by_reason || [];
    },
    /** 真实 request 回包（snapPeek 铺屏走 paintStats）：登记快照态，主回包真实才 settle 本轮 */
    applyStats(d) {
      this.paintStats(d);
      if (!this.noteSnapshot(d)) this.settleSnapshotRound();
    },
    async load() {
      this.loadErr = '';
      const sp = '/api/stats?uid=' + encodeURIComponent(anonUid());
      // 快照即显：先用最近成功快照铺屏，真实响应到达后覆盖，避免 origin 长尾下长时间空白
      const sSnap = snapPeek(sp);
      if (sSnap) this.paintStats(sSnap);
      try {
        this.applyStats(await request(sp));
      } catch (e) {
        if (isStaleUidErr(e)) return;
        this.loadErr = e.message || '网络异常';
        uni.showToast({ title: '加载失败：' + e.message, icon: 'none' });
      }
    },
  },
};
</script>

<style scoped>
.wrap { padding: var(--sp-16) var(--page-x) calc(var(--sp-40) + var(--tab-h) + env(safe-area-inset-bottom)); }
.strip { margin-bottom: var(--card-gap); }
.strip :deep(.kg-banner) { min-height: var(--hit-min); }
.offbar { margin-bottom: var(--sp-12); }
.sec { margin-bottom: var(--card-gap); }
.unlock-s { display: block; font-size: var(--fs-sub); color: var(--ink-3); line-height: var(--lh-sub); }
.err-row { margin-top: var(--card-gap); }
.note { display: block; font-size: var(--fs-caption); color: var(--ink-3); line-height: var(--lh-caption); margin-top: var(--sp-8); }
.grow { flex: 1; min-width: 0; }
.more { text-align: center; font-size: var(--fs-sub); color: var(--brand-text); min-height: var(--hit-min); display: flex; align-items: center; justify-content: center; }

/* 热力图：4 档只用品牌色透明度，深色自动跟随；方格居中不拉扁 */
.hm-total { font-size: var(--fs-caption); color: var(--ink-3); }
.hm-body { display: flex; gap: var(--sp-8); margin-top: var(--sp-8); align-items: stretch; }
.hm-ylab { display: flex; flex-direction: column; justify-content: space-between; padding: 2px 0; }
.hm-yl { font-size: var(--fs-caption); color: var(--ink-3); height: 14px; line-height: 14px; }
.hm-grid { display: flex; gap: 4px; flex: 1; max-width: 300px; }
.hm-col { flex: 1; display: flex; flex-direction: column; gap: 4px; }
.hm-c { width: 100%; aspect-ratio: 1 / 1; max-width: 18px; border-radius: 3px; background: var(--fill); }
.hm-c.lv1 { background: var(--brand-soft-2); }
.hm-c.lv2 { background: var(--brand); opacity: 0.45; }
.hm-c.lv3 { background: var(--brand); opacity: 0.7; }
.hm-c.lv4 { background: var(--brand-press); }
.hm-c.fut { opacity: 0; }
.hm-legend { display: flex; align-items: center; gap: var(--sp-4); justify-content: flex-end; margin-top: var(--sp-8); }
.hm-legend .hm-c { width: 13px; height: 13px; max-width: 13px; flex: none; }
@media (min-width: 768px) {
  .hm-grid { max-width: 280px; gap: 5px; }
  .hm-col { gap: 5px; }
  .hm-yl { height: 18px; line-height: 18px; }
}
.hm-lt { font-size: var(--fs-caption); color: var(--ink-3); }
.hm-note { font-size: var(--fs-caption); color: var(--ink-3); margin-right: auto; }

/* 待办 */
.todo-row { display: flex; align-items: center; gap: var(--sp-12); min-height: 56px; border-bottom: 1px solid var(--line); }
.todo-row:last-of-type { border-bottom: none; }
/* 待办行图标块实心化：#fffbeb/#eef3ff 浅底贴在白卡上几乎不可见，图标改 on-brand 白 */
.todo-ico { width: 40px; height: 40px; border-radius: var(--r-sm); background: var(--brand); display: flex; align-items: center; justify-content: center; flex-shrink: 0; }
.todo-ico.is-warn { background: var(--warn); }
.todo-main { flex: 1; min-width: 0; }
.todo-name { display: block; font-size: var(--fs-body); font-weight: 600; color: var(--ink); }
.todo-meta { display: block; font-size: var(--fs-caption); color: var(--ink-3); margin-top: 2px; }

/* 雷达 */
.radar-flex { display: flex; align-items: center; gap: var(--sp-12); padding: var(--sp-16) 0 var(--sp-8); }
.radar-box { flex: 1; display: flex; justify-content: center; min-width: 0; width: 100%; }
.radar-side { width: 110px; flex-shrink: 0; }
/* #ifdef H5 */
@media (max-width: 413px) {
  .radar-flex { flex-direction: column; gap: var(--sp-16); }
  .radar-box { padding: var(--sp-8) 0; }
  .radar-side { width: 100%; }
}
/* #endif */
.rs-t { display: block; font-size: var(--fs-caption); color: var(--ink-3); margin-bottom: var(--sp-4); }
.rs-row { display: flex; justify-content: space-between; align-items: center; gap: var(--sp-8); margin-bottom: var(--sp-4); }
.rs-name { min-width: 4em; white-space: nowrap; font-size: var(--fs-sub); font-weight: 600; color: var(--ink); }
.rs-pct { flex-shrink: 0; white-space: nowrap; font-size: var(--fs-sub); color: var(--bad-strong); font-weight: 600; }
.radar-side :deep(.kg-btn) { margin-top: var(--sp-8); }

/* 分布条 */
.mrow { display: flex; align-items: center; gap: var(--sp-8); min-height: 56px; border-bottom: 1px solid var(--line); cursor: pointer; }
.mrow:last-of-type { border-bottom: none; }
.mrow-main { flex: 1; min-width: 0; }
.brow { margin: var(--sp-8) 0; }
.brow-link { cursor: pointer; padding: var(--sp-4) 0; border-radius: var(--r-xs); transition: transform var(--dur-instant) var(--ease-standard), background-color var(--dur-fast) var(--ease-standard); }
.brow-link:active, .top-chip:active, .km-chip:active { transform: scale(0.985); }
.blabel { display: flex; justify-content: space-between; align-items: center; font-size: var(--fs-sub); color: var(--ink); margin-bottom: var(--sp-4); }
.bn { font-size: var(--fs-caption); color: var(--ink-3); }
.bar { background: var(--prog-track); border-radius: var(--r-full); height: 8px; position: relative; overflow: hidden; }
.bar.thin { height: 6px; flex: 1; }
.fill { position: absolute; left: 0; top: 0; bottom: 0; width: 100%; transform-origin: left center; will-change: transform; background: var(--brand); border-radius: var(--r-full); transition: transform var(--dur-slow) var(--ease-decel); }
.fill.is-ok { background: var(--ok); }
.fill.is-warn { background: var(--warn); }
.fill.is-bad { background: var(--bad); }
.top-chips { display: flex; flex-wrap: wrap; gap: var(--sp-8); }
.top-chip { display: flex; align-items: center; gap: var(--sp-4); background: var(--brand-soft); border-radius: var(--r-full); padding: 0 var(--sp-12); min-height: 32px; cursor: pointer; transition: transform var(--dur-instant) var(--ease-standard); }
.tc-name { font-size: var(--fs-sub); color: var(--brand-text); font-weight: 600; }
.tc-n { font-size: var(--fs-caption); color: var(--ink-3); }
.top-chip.is-more { background: var(--fill); color: var(--ink-2); font-size: var(--fs-sub); font-weight: 600; }


/* 勋章 */
.medals { display: flex; flex-wrap: wrap; }
.medal { width: 25%; box-sizing: border-box; text-align: center; padding: var(--sp-8) var(--sp-4); }
.medal .m-name { color: var(--ink-3); }
.medal.is-got .m-name { color: var(--ink); }
.m-ring { margin: 0 auto var(--sp-4); }
.m-name { display: block; font-size: var(--fs-caption); font-weight: 600; margin-top: var(--sp-4); }
.m-sub { display: block; font-size: var(--fs-caption); color: var(--ink-3); margin-top: 2px; }

/* 掌握度入口 / 考点地图 */
.km-entry { display: flex; align-items: center; gap: var(--sp-12); }
.km-entry-t { display: block; font-size: var(--fs-body); font-weight: 600; color: var(--ink); }
.km-entry-s { display: block; font-size: var(--fs-caption); color: var(--ink-3); margin-top: 2px; }
.lb-head-line { display: flex; align-items: center; gap: var(--sp-8); }
.lb-mini { margin-top: var(--sp-12); padding-top: var(--sp-8); border-top: 1px solid var(--line); display: flex; flex-direction: column; gap: var(--sp-4); }
.lb-mini-row { display: flex; align-items: center; gap: var(--sp-8); font-size: var(--fs-caption); }
.lb-mini-r { width: 20px; height: 20px; border-radius: var(--r-full); background: var(--fill); color: var(--ink-2); display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; font-weight: 600; }
.lb-mini-r.is-r1 { background: var(--warn); color: var(--on-brand); }
.lb-mini-r.is-r2 { background: var(--brand); color: var(--on-brand); }
.lb-mini-r.is-r3 { background: var(--brand-soft-2); color: var(--brand-text); }
.lb-mini-n { flex: 1; min-width: 0; color: var(--ink); font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.lb-mini-v { color: var(--ink-3); flex-shrink: 0; }
.unlock-lb { margin-top: var(--card-gap); }
.km-ring { flex-shrink: 0; }
.km-cov-t { font-size: var(--fs-caption); font-weight: 600; color: var(--brand-text); }
.km-group { margin-bottom: var(--sp-12); }
.km-mod { display: block; font-size: var(--fs-sub); font-weight: 600; color: var(--ink-2); margin-bottom: var(--sp-4); }
.km-items { display: flex; flex-wrap: wrap; gap: var(--sp-8); }
.km-chip { border-radius: var(--r-sm); padding: var(--sp-4) var(--sp-8); min-height: 36px; box-sizing: border-box; }
.km-chip.is-lo { background: var(--bad-soft); }
.km-chip.is-lo .km-name, .km-chip.is-lo .km-pct { color: var(--bad-strong); }
.km-chip.is-mid { background: var(--warn-soft); }
.km-chip.is-mid .km-name, .km-chip.is-mid .km-pct { color: var(--warn-strong); }
.km-chip.is-hi { background: var(--ok-soft); }
.km-chip.is-hi .km-name, .km-chip.is-hi .km-pct { color: var(--ok-strong); }
.km-name { display: block; font-size: var(--fs-sub); font-weight: 600; }
.km-pct { display: block; font-size: var(--fs-caption); margin-top: 1px; }
.km-legend { display: flex; gap: var(--sp-8); flex-wrap: wrap; align-items: center; margin-top: var(--sp-4); }
.km-legend .note { margin-top: 0; }

/* 记录 / 成长 / 申论 / 趋势 */
.hist-row { display: flex; align-items: center; gap: var(--sp-8); min-height: 40px; border-bottom: 1px solid var(--fill); }
.hist-time { font-size: var(--fs-caption); color: var(--ink-3); width: 84px; }
.hist-mod { font-size: var(--fs-sub); flex: 1; color: var(--ink); }
.hist-mod.is-exam { color: var(--warn-strong); font-weight: 600; }
.hist-n { font-size: var(--fs-sub); color: var(--ink-3); }
.hist-pct { font-size: var(--fs-sub); font-weight: 600; color: var(--ok-strong); width: 44px; text-align: right; }
.hist-pct.is-bad { color: var(--bad-strong); }
.gw-row { display: flex; align-items: center; gap: var(--sp-8); margin-bottom: var(--sp-8); }
.gw-wk { font-size: var(--fs-caption); color: var(--ink-3); width: 75px; flex-shrink: 0; white-space: nowrap; }
.gw-pct { font-size: var(--fs-caption); color: var(--ink); width: 90px; text-align: right; flex-shrink: 0; white-space: nowrap; }
.gw-n { color: var(--ink-3); }
.gw-delta { display: block; font-size: var(--fs-sub); color: var(--bad-strong); margin-top: var(--sp-4); }
.gw-delta.is-up { color: var(--ok-strong); }
.sec :deep(.kg-chips) { margin-bottom: var(--sp-8); }
.sl-row { display: flex; align-items: baseline; gap: var(--sp-4); margin: var(--sp-8) 0; }
.sl-num { font-size: var(--fs-h1); font-weight: 600; color: var(--brand-text); }
.sl-lab { font-size: var(--fs-sub); color: var(--ink-3); }
.sl-last { font-size: var(--fs-caption); color: var(--ink-3); margin-left: auto; }
.sl-kpis { display: flex; gap: var(--sp-12); margin-bottom: var(--sp-12); }
.sl-kpi { flex: 1; background: var(--fill); border-radius: var(--r-sm); padding: var(--sp-8) var(--sp-12); }
.sl-kpi-k { display: block; font-size: var(--fs-caption); color: var(--ink-3); }
.sl-kpi-v { display: block; font-size: var(--fs-h3); font-weight: 600; color: var(--ink); margin-top: 2px; }
.sl-kpi-v.is-gain { color: var(--ok-strong); }
.sl-kpi-v.is-flat { color: var(--ink-3); }
.sl-types { display: flex; flex-wrap: wrap; gap: var(--sp-8); }
.sl-trend { margin-top: var(--sp-12); padding-top: var(--sp-8); border-top: 1px solid var(--line); }
.sl-trend-t { display: block; font-size: var(--fs-caption); color: var(--ink-3); margin-bottom: var(--sp-4); }
.sl-ih { display: flex; align-items: center; justify-content: space-between; font-size: var(--fs-sub); color: var(--ink-2); margin-top: var(--sp-8); min-height: var(--hit-min); }
.chev { transition: transform var(--dur-instant) var(--ease-standard); }
.chev.is-open { transform: rotate(180deg); }
.sl-issue { display: flex; align-items: flex-start; gap: var(--sp-8); margin-bottom: var(--sp-8); }
.sl-it { flex: 1; font-size: var(--fs-sub); color: var(--ink); line-height: var(--lh-sub); }
.trend-x { display: flex; justify-content: space-between; font-size: var(--fs-caption); color: var(--ink-3); margin-top: var(--sp-4); }

/* #ifdef H5 */
@media (min-width: 768px) {
  .wrap.stats { padding-bottom: var(--sp-40); }
}
@media (min-width: 1024px) {
  .wrap.stats { max-width: 1064px; padding-top: var(--sp-24); }
  .wrap.stats.is-locked .strip { max-width: 560px; margin: 0 auto var(--card-gap); }
  .unlock-card, .unlock-lb { max-width: 560px; margin-left: auto; margin-right: auto; }
}
/* #endif */
</style>
