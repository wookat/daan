<template>
  <view class="gp-wrap">
    <!-- 阶段 0：批改失败持久提示条 + 一键重新批改 -->
    <view v-if="!grading && errorText" class="gp-err">
      <view class="gp-err-hd">
        <l-icon name="triangle-alert" :size="16" tone="bad" />
        <text class="gp-err-t">{{ errorText }}</text>
      </view>
      <kg-button variant="secondary" size="sm" @click="$emit('retry')">重新批改</kg-button>
    </view>

    <!-- 阶段 1：批改中前置确定性体检卡片（SSE 50ms 首包即显 + 实时耗时秒表） -->
    <view v-if="grading" class="gp-pre">
      <view class="gp-pre-hd">
        <text class="gp-pre-title">
          {{ precheck ? '系统初检已完成 · ' : '' }}AI 正在逐点比对采分点与材料依据<text v-if="thinkingSecs > 0" class="num"> · 已耗时 {{ thinkingSecs }}s</text>
        </text>
      </view>
      <view v-if="precheck && (precheck.word_check || (precheck.format_check && precheck.format_check.applicable))" class="gp-chips">
        <text v-if="precheck.word_check" class="gp-pill" :class="wordTone(precheck.word_check.status)">
          字数 {{ precheck.word_check.label }}
        </text>
        <text v-if="precheck.format_check && precheck.format_check.applicable" class="gp-pill tone-info">
          文种：{{ precheck.format_check.doc_type }}
        </text>
      </view>
      <view v-if="precheck && precheck.format_check && precheck.format_check.applicable && precheck.format_check.checks" class="gp-fmt-row">
        <text
          v-for="fc in precheck.format_check.checks"
          :key="fc.item"
          class="gp-fmt-item"
          :class="fc.ok ? 'is-ok' : 'is-bad'"
        >{{ fc.item }} {{ fc.ok ? '✓' : '✗' }}</text>
      </view>
    </view>

    <!-- 阶段 2：完整结构化批改报告 -->
    <template v-if="report && !report.fallback_raw">
      <!-- 得分总览英雄卡 -->
      <view class="gp-hero">
        <view class="gp-hero-top">
          <view class="gp-score-box">
            <text class="gp-score num">{{ fmtNum(report.score) }}</text>
            <text class="gp-max num"> / {{ fmtNum(report.max_score) }} 分</text>
          </view>
          <view class="gp-badges">
            <text class="gp-pill" :class="bandTone(report.band)">{{ report.band }}</text>
            <text v-if="report.score_delta !== null && report.score_delta !== undefined" class="gp-pill num" :class="report.score_delta >= 0 ? 'tone-ok' : 'tone-bad'">
              较上次 {{ report.score_delta >= 0 ? '+' : '' }}{{ fmtNum(report.score_delta) }} 分
            </text>
            <text v-if="report.hit_rate !== null && report.hit_rate !== undefined && !report.is_essay" class="gp-pill tone-brand num">
              采分点 {{ Math.round(report.hit_rate * 100) }}%
            </text>
          </view>
        </view>
        <text v-if="report.summary" class="gp-summary">{{ report.summary }}</text>
        <view class="gp-meta-row">
          <text v-if="report.word_check" class="gp-meta-chip" :class="wordTone(report.word_check.status)">
            字数 {{ report.word_check.label }} · {{ report.word_check.tip }}
          </text>
          <kg-button v-if="fullReportMarkdown" variant="text" size="sm" icon="copy" @click="copyFullReport">复制完整报告</kg-button>
        </view>
        <view v-if="report.format_check && report.format_check.applicable && report.format_check.checks.length" class="gp-fmt-box">
          <text class="gp-fmt-k">公文格式（{{ report.format_check.doc_type }}）：</text>
          <text
            v-for="fc in report.format_check.checks"
            :key="fc.item"
            class="gp-fmt-item"
            :class="fc.ok ? 'is-ok' : 'is-bad'"
          >{{ fc.item }} {{ fc.ok ? '✓' : '✗' }}</text>
        </view>
        <view v-if="report.essay_structure && report.essay_structure.warnings && report.essay_structure.warnings.length" class="gp-warn-list">
          <text v-for="(w, wi) in report.essay_structure.warnings" :key="wi" class="gp-warn-line">⚠ {{ w }}</text>
        </view>
      </view>

      <!-- 维度得分进度条 -->
      <view v-if="report.dimensions && report.dimensions.length" class="gp-sec">
        <text class="gp-sec-h">分项维度诊断</text>
        <view v-for="(d, di) in report.dimensions" :key="di" class="gp-dim">
          <view class="gp-dim-top">
            <text class="gp-dim-name">{{ d.name }}</text>
            <text class="gp-dim-val num">{{ fmtNum(d.score) }} / {{ fmtNum(d.max) }}</text>
          </view>
          <view class="gp-bar-bg">
            <view class="gp-bar-fill" :class="pctTone(d.score / (d.max || 1))" :style="{ width: Math.min(100, Math.round((d.score / (d.max || 1)) * 100)) + '%' }"></view>
          </view>
          <text v-if="d.comment" class="gp-dim-desc">{{ d.comment }}</text>
        </view>
      </view>

      <!-- 采分点覆盖矩阵 + 材料原文溯源 -->
      <view v-if="report.point_hits && report.point_hits.length" class="gp-sec">
        <view class="gp-sec-hd">
          <text class="gp-sec-h">{{ report.is_essay ? '立意与核心论证核验' : '采分点逐条核对' }}</text>
          <text class="gp-sec-sub num">全中 {{ hitCounts.hit }} · 部分 {{ hitCounts.partial }} · 遗漏 {{ hitCounts.miss }}</text>
        </view>
        <view v-for="(p, pi) in report.point_hits" :key="p.id || pi" class="gp-pt" :class="'pt-' + p.status">
          <view class="gp-pt-hd">
            <text class="gp-pt-st">{{ statusLabel(p.status) }}</text>
            <text class="gp-pt-cat">{{ p.category }}</text>
            <text class="gp-pt-sc num">{{ fmtNum(p.earned) }}/{{ fmtNum(p.weight) }}分</text>
          </view>
          <text v-if="p.summary" class="gp-pt-sum">{{ p.summary }}</text>
          <view v-if="(p.matched_keywords && p.matched_keywords.length) || (p.missing_keywords && p.missing_keywords.length)" class="gp-kw-row">
            <text v-for="(kw, ki) in (p.matched_keywords || [])" :key="'m' + ki" class="gp-kw kw-hit">✓ {{ kw }}</text>
            <text v-for="(kw, ki) in (p.missing_keywords || [])" :key="'x' + ki" class="gp-kw kw-miss">缺：{{ kw }}</text>
          </view>
          <text v-if="p.comment" class="gp-pt-cmt">{{ p.comment }}</text>
          <view
            v-if="p.source_quote && canLocateQuote"
            class="gp-quote-row"
            role="button"
            @click="$emit('locate-quote', { quote: p.source_quote, materialNo: p.material_no })"
          >
            <text class="gp-quote-t">材料{{ p.material_no || '' }}依据：“{{ p.source_quote }}”</text>
            <text class="gp-quote-go">定位原文 ›</text>
          </view>
          <view v-else-if="p.source_quote" class="gp-quote-row is-static">
            <text class="gp-quote-t">材料{{ p.material_no || '' }}依据：“{{ p.source_quote }}”</text>
          </view>
        </view>
      </view>

      <!-- 逐句红笔批注 -->
      <view v-if="report.sentence_annotations && report.sentence_annotations.length" class="gp-sec">
        <text class="gp-sec-h">逐句红笔批注</text>
        <view v-for="(s, si) in report.sentence_annotations" :key="si" class="gp-sent" :class="'mk-' + s.mark">
          <view class="gp-sent-top">
            <text class="gp-sent-lbl">{{ s.label }}</text>
            <text v-if="s.point_id" class="gp-sent-pid num">{{ s.point_id }}</text>
          </view>
          <text class="gp-sent-txt">{{ s.text }}</text>
          <text v-if="s.note" class="gp-sent-note">批注：{{ s.note }}</text>
        </view>
      </view>

      <!-- 双版本升格范文对照 -->
      <view v-if="report.upgraded_answer || report.sample_answer" class="gp-sec">
        <view class="gp-sec-hd">
          <text class="gp-sec-h">提分范文对照</text>
          <view class="gp-tabs">
            <text
              v-if="report.upgraded_answer"
              class="gp-tab"
              :class="{ active: ansTab === 'upgraded' }"
              role="button"
              @click="ansTab = 'upgraded'"
            >原稿升格版</text>
            <text
              v-if="report.sample_answer"
              class="gp-tab"
              :class="{ active: ansTab === 'sample' }"
              role="button"
              @click="ansTab = 'sample'"
            >答题卡满分版</text>
          </view>
        </view>
        <view class="gp-ans-box">
          <text class="gp-ans-txt">{{ shownSample }}</text>
          <view class="gp-ans-acts">
            <kg-button variant="text" size="sm" icon="copy" @click="copySample">复制范文</kg-button>
          </view>
        </view>
      </view>

      <!-- 3条最要命改进指令 + 原地二改入口 -->
      <view v-if="report.top_fixes && report.top_fixes.length" class="gp-sec">
        <text class="gp-sec-h">优先提分行动清单</text>
        <view v-for="(fix, fi) in report.top_fixes" :key="fi" class="gp-fix-row">
          <text class="gp-fix-num num">{{ fi + 1 }}</text>
          <text class="gp-fix-txt">{{ fix }}</text>
        </view>
        <kg-button v-if="allowRewrite" variant="secondary" size="md" block class="gp-rewrite-btn" @click="$emit('start-rewrite')">
          带着遗漏要点二次修改再批（追踪涨分）
        </kg-button>
      </view>

      <!-- 批改联动站内素材推荐（含防重存笔记 + 空态直达素材库） -->
      <view class="gp-sec">
        <text class="gp-sec-h">可顺手用进本题的站内金句/素材</text>
        <template v-if="recMats.length">
          <view v-for="m in recMats" :key="m.id" class="gp-mat-card">
            <view class="gp-mat-top">
              <text class="gp-mat-topic">{{ m.topic }} · {{ m.type }}</text>
              <kg-button
                variant="text"
                size="sm"
                :disabled="isMatSaved(m.id) || savingMatId === m.id"
                :loading="savingMatId === m.id"
                @click="!isMatSaved(m.id) && $emit('save-material-note', m)"
              >{{ isMatSaved(m.id) ? '已存入' : '存入我的笔记' }}</kg-button>
            </view>
            <text class="gp-mat-body">{{ m.content }}</text>
          </view>
        </template>
        <view v-else class="gp-mat-empty" role="button" @click="$emit('browse-materials')">
          <text class="gp-mat-empty-t">暂无精准命中素材 · 去素材库逛逛 ›</text>
        </view>
      </view>
    </template>

    <!-- 残缺 JSON 降级保护：不裸露原始 JSON 源码，提示重新批改 -->
    <view v-else-if="isBrokenJsonFallback" class="gp-err gp-err-warn">
      <view class="gp-err-hd">
        <l-icon name="triangle-alert" :size="16" tone="warn" />
        <text class="gp-err-t">本次模型输出格式中断，建议重新批改（不计入错误统计）</text>
      </view>
      <kg-button variant="secondary" size="sm" @click="$emit('retry')">重新批改</kg-button>
    </view>

    <!-- 兼容老版纯文本批改记录或正常 Markdown 文本降级兜底 -->
    <view v-else-if="fallbackText" class="gp-fallback">
      <view class="gp-sec-hd">
        <text class="gp-sec-h">批改结果<text class="gp-note">（AI 参考，非官方评分）</text></text>
        <view class="gp-fb-acts">
          <kg-button v-if="report && report.fallback_raw" variant="secondary" size="sm" @click="$emit('retry')">重新批改</kg-button>
          <kg-button variant="text" size="sm" icon="copy" @click="copyFullReport">复制完整报告</kg-button>
        </view>
      </view>
      <text class="gp-fb-body">{{ fallbackText }}</text>
    </view>
  </view>
</template>

<script>
import { toastOk } from '../utils/toast.js';

export default {
  name: 'ShenlunGradePanel',
  props: {
    report: { type: Object, default: null },
    precheck: { type: Object, default: null },
    grading: { type: Boolean, default: false },
    thinkingSecs: { type: Number, default: 0 },
    errorText: { type: String, default: '' },
    fallbackText: { type: String, default: '' },
    recommendedMaterials: { type: Array, default: () => [] },
    allowRewrite: { type: Boolean, default: true },
    canLocateQuote: { type: Boolean, default: true },
    savedMatIds: { type: Array, default: () => [] },
    savingMatId: { type: [Number, String], default: 0 },
  },
  emits: ['locate-quote', 'start-rewrite', 'save-material-note', 'retry', 'browse-materials'],
  data() {
    return {
      ansTab: 'upgraded',
    };
  },
  watch: {
    report(val) {
      if (val) {
        this.ansTab = val.upgraded_answer ? 'upgraded' : 'sample';
      }
    },
  },
  computed: {
    isBrokenJsonFallback() {
      if (!this.report || !this.report.fallback_raw) return false;
      const raw = String(this.fallbackText || '').trim().replace(/^```(?:json)?\s*/i, '').trim();
      return !raw || raw.startsWith('{') || raw.startsWith('[');
    },
    hitCounts() {
      const pts = (this.report && this.report.point_hits) || [];
      return {
        hit: pts.filter((p) => p.status === 'hit').length,
        partial: pts.filter((p) => p.status === 'partial').length,
        miss: pts.filter((p) => p.status === 'miss').length,
      };
    },
    shownSample() {
      if (!this.report) return '';
      if (this.ansTab === 'sample' && this.report.sample_answer) return this.report.sample_answer;
      return this.report.upgraded_answer || this.report.sample_answer || '';
    },
    recMats() {
      if (this.recommendedMaterials && this.recommendedMaterials.length) return this.recommendedMaterials;
      return (this.report && this.report.recommended_materials) || [];
    },
    fullReportMarkdown() {
      if (this.isBrokenJsonFallback) return '';
      const fb = String(this.fallbackText || '').trim();
      if (fb) return fb;
      const rep = this.report;
      if (!rep) return '';
      const lines = [];
      lines.push(`【参考得分】${this.fmtNum(rep.score)}/${this.fmtNum(rep.max_score)} 分 · ${rep.band || ''}`);
      if (rep.summary) lines.push(`【综合总评】\n${rep.summary}`);
      if (Array.isArray(rep.point_hits) && rep.point_hits.length) {
        lines.push(
          '【采分点核对】\n' +
            rep.point_hits
              .map((p) => `- [${this.statusLabel(p.status)} ${this.fmtNum(p.earned)}/${this.fmtNum(p.weight)}分] ${p.category || ''}：${p.summary || ''}`)
              .join('\n'),
        );
      }
      if (Array.isArray(rep.top_fixes) && rep.top_fixes.length) {
        lines.push('【优先提分清单】\n' + rep.top_fixes.map((f, i) => `${i + 1}. ${f}`).join('\n'));
      }
      if (rep.upgraded_answer) lines.push(`【原稿升格版】\n${rep.upgraded_answer}`);
      return lines.join('\n\n');
    },
  },
  methods: {
    fmtNum(v) {
      const n = Number(v);
      if (!Number.isFinite(n)) return '0';
      return Number.isInteger(n) ? String(n) : n.toFixed(1);
    },
    statusLabel(st) {
      if (st === 'hit') return '✓ 全中';
      if (st === 'partial') return '△ 部分';
      return '✗ 遗漏';
    },
    bandTone(band) {
      if (band === '优秀' || band === '一类文') return 'tone-ok';
      if (band === '良好' || band === '二类文') return 'tone-brand';
      if (band === '中等' || band === '三类文') return 'tone-warn';
      return 'tone-bad';
    },
    wordTone(st) {
      if (st === 'optimal' || st === 'ok') return 'tone-ok';
      if (st === 'short') return 'tone-warn';
      return 'tone-bad';
    },
    pctTone(ratio) {
      if (ratio >= 0.8) return 'bar-ok';
      if (ratio >= 0.6) return 'bar-brand';
      if (ratio >= 0.45) return 'bar-warn';
      return 'bar-bad';
    },
    isMatSaved(id) {
      return id !== undefined && id !== null && Array.isArray(this.savedMatIds) && this.savedMatIds.includes(id);
    },
    copySample() {
      const text = this.shownSample;
      if (!text) return;
      uni.setClipboardData({ data: text, success: () => toastOk('已复制范文') });
    },
    copyFullReport() {
      const text = this.fullReportMarkdown;
      if (!text) return;
      uni.setClipboardData({ data: text, success: () => toastOk('已复制完整报告') });
    },
  },
};
</script>

<style scoped>
.gp-wrap { margin-top: var(--sp-12); display: flex; flex-direction: column; gap: var(--sp-12); }
.gp-err { padding: var(--sp-12); border-radius: var(--r-md); background: var(--bad-soft); border: 1px solid var(--bad-line); display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); flex-wrap: wrap; }
.gp-err-warn { background: var(--warn-soft); border-color: var(--warn-line); }
.gp-err-hd { display: flex; align-items: center; gap: var(--sp-8); flex: 1; min-width: 0; }
.gp-err-t { flex: 1; font-size: var(--fs-sub); line-height: var(--lh-sub); color: var(--bad-strong); }
.gp-err-warn .gp-err-t { color: var(--warn-strong); }
.gp-pre { padding: var(--sp-12); border-radius: var(--r-md); background: var(--info-soft); border: 1px solid var(--info-line); }
.gp-pre-title { display: block; font-size: var(--fs-sub); font-weight: var(--fw-semibold); color: var(--info-strong); }
.gp-chips { display: flex; flex-wrap: wrap; gap: var(--sp-8); margin-top: var(--sp-8); }

.gp-hero { padding: var(--sp-12); border-radius: var(--r-md); background: var(--bg); border: 1px solid var(--line); }
.gp-hero-top { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); flex-wrap: wrap; }
.gp-score-box { display: flex; align-items: baseline; }
.gp-score { font-size: var(--fs-display); font-weight: var(--fw-semibold); color: var(--brand-text); line-height: var(--lh-display); }
.gp-max { font-size: var(--fs-sub); color: var(--ink-3); }
.gp-badges { display: flex; flex-wrap: wrap; gap: var(--sp-4); }
.gp-pill { padding: var(--sp-4) var(--sp-8); border-radius: var(--r-full); font-size: var(--fs-caption); font-weight: var(--fw-medium); }
.tone-ok { background: var(--ok-soft); color: var(--ok-strong); }
.tone-brand { background: var(--brand-soft); color: var(--brand-text); }
.tone-warn { background: var(--warn-soft); color: var(--warn-strong); }
.tone-bad { background: var(--bad-soft); color: var(--bad-strong); }
.tone-info { background: var(--info-soft); color: var(--info-strong); }

.gp-summary { display: block; margin-top: var(--sp-8); font-size: var(--fs-body); line-height: var(--lh-body); color: var(--ink); }
.gp-meta-row { margin-top: var(--sp-8); display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); flex-wrap: wrap; }
.gp-meta-chip { display: inline-block; padding: var(--sp-4) var(--sp-8); border-radius: var(--r-xs); font-size: var(--fs-caption); line-height: var(--lh-caption); }

.gp-fmt-box, .gp-fmt-row { display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-8); margin-top: var(--sp-8); }
.gp-fmt-k { font-size: var(--fs-caption); color: var(--ink-2); font-weight: var(--fw-medium); }
.gp-fmt-item { padding: var(--sp-4) var(--sp-8); border-radius: var(--r-xs); font-size: var(--fs-caption); }
.gp-fmt-item.is-ok { background: var(--ok-soft); color: var(--ok-strong); }
.gp-fmt-item.is-bad { background: var(--bad-soft); color: var(--bad-strong); font-weight: var(--fw-semibold); }
.gp-warn-list { margin-top: var(--sp-8); display: flex; flex-direction: column; gap: var(--sp-4); }
.gp-warn-line { font-size: var(--fs-caption); color: var(--warn-strong); line-height: var(--lh-caption); }

.gp-sec { padding-top: var(--sp-8); border-top: 1px solid var(--line); }
.gp-sec-hd { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); flex-wrap: wrap; }
.gp-sec-h { display: block; font-size: var(--fs-h3); font-weight: var(--fw-semibold); color: var(--ink); }
.gp-sec-sub { font-size: var(--fs-caption); color: var(--ink-3); }
.gp-note { font-size: var(--fs-caption); font-weight: var(--fw-regular); color: var(--ink-3); }

.gp-dim { margin-top: var(--sp-8); }
.gp-dim-top { display: flex; justify-content: space-between; font-size: var(--fs-sub); color: var(--ink); }
.gp-dim-name { font-weight: var(--fw-medium); }
.gp-dim-val { color: var(--ink-2); }
.gp-bar-bg { height: 6px; border-radius: var(--r-full); background: var(--fill); overflow: hidden; margin-top: var(--sp-4); }
.gp-bar-fill { height: 100%; border-radius: var(--r-full); }
.bar-ok { background: var(--ok); }
.bar-brand { background: var(--brand); }
.bar-warn { background: var(--warn); }
.bar-bad { background: var(--bad); }
.gp-dim-desc { display: block; margin-top: var(--sp-4); font-size: var(--fs-caption); color: var(--ink-3); line-height: var(--lh-caption); }

.gp-pt { margin-top: var(--sp-8); padding: var(--sp-8) var(--sp-12); border-radius: var(--r-sm); border: 1px solid var(--line); background: var(--card); }
.pt-hit { border-left: 3px solid var(--ok); }
.pt-partial { border-left: 3px solid var(--warn); }
.pt-miss { border-left: 3px solid var(--bad); background: var(--bad-soft); }
.gp-pt-hd { display: flex; align-items: center; gap: var(--sp-8); }
.gp-pt-st { font-size: var(--fs-caption); font-weight: var(--fw-semibold); color: var(--ink); }
.pt-hit .gp-pt-st { color: var(--ok-strong); }
.pt-partial .gp-pt-st { color: var(--warn-strong); }
.pt-miss .gp-pt-st { color: var(--bad-strong); }
.gp-pt-cat { flex: 1; font-size: var(--fs-sub); font-weight: var(--fw-semibold); color: var(--ink); }
.gp-pt-sc { font-size: var(--fs-caption); color: var(--ink-2); }
.gp-pt-sum { display: block; margin-top: var(--sp-4); font-size: var(--fs-sub); color: var(--ink-2); line-height: var(--lh-sub); }
.gp-kw-row { display: flex; flex-wrap: wrap; gap: var(--sp-4); margin-top: var(--sp-4); }
.gp-kw { padding: 2px var(--sp-8); border-radius: var(--r-xs); font-size: var(--fs-caption); }
.kw-hit { background: var(--ok-soft); color: var(--ok-strong); }
.kw-miss { background: var(--bad-soft); color: var(--bad-strong); border: 1px solid var(--bad-line); }
.gp-pt-cmt { display: block; margin-top: var(--sp-4); font-size: var(--fs-caption); color: var(--ink-3); line-height: var(--lh-caption); }
.gp-quote-row { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); margin-top: var(--sp-8); padding: var(--sp-4) var(--sp-8); border-radius: var(--r-xs); background: var(--brand-soft); cursor: pointer; min-height: 32px; }
.gp-quote-row.is-static { cursor: default; background: var(--bg); }
.gp-quote-t { flex: 1; font-size: var(--fs-caption); color: var(--ink-2); line-height: var(--lh-caption); }
.gp-quote-go { flex-shrink: 0; font-size: var(--fs-caption); font-weight: var(--fw-semibold); color: var(--brand-text); }

.gp-sent { margin-top: var(--sp-8); padding: var(--sp-8) var(--sp-12); border-radius: var(--r-sm); background: var(--bg); border-left: 3px solid var(--line); }
.mk-ok { border-left-color: var(--ok); }
.mk-warn { border-left-color: var(--warn); background: var(--warn-soft); }
.mk-err { border-left-color: var(--bad); background: var(--bad-soft); }
.gp-sent-top { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); }
.gp-sent-lbl { font-size: var(--fs-caption); font-weight: var(--fw-semibold); color: var(--ink-2); }
.mk-ok .gp-sent-lbl { color: var(--ok-strong); }
.mk-warn .gp-sent-lbl { color: var(--warn-strong); }
.mk-err .gp-sent-lbl { color: var(--bad-strong); }
.gp-sent-pid { font-size: var(--fs-caption); color: var(--ink-3); }
.gp-sent-txt { display: block; margin-top: var(--sp-4); font-size: var(--fs-sub); color: var(--ink); line-height: var(--lh-sub); }
.gp-sent-note { display: block; margin-top: var(--sp-4); font-size: var(--fs-caption); color: var(--ink-2); line-height: var(--lh-caption); }

.gp-tabs { display: flex; gap: var(--sp-4); }
.gp-tab { padding: var(--sp-4) var(--sp-8); border-radius: var(--r-full); font-size: var(--fs-caption); color: var(--ink-2); background: var(--fill); cursor: pointer; }
.gp-tab.active { background: var(--brand-soft); color: var(--brand-text); font-weight: var(--fw-semibold); }
.gp-ans-box { margin-top: var(--sp-8); padding: var(--sp-12); border-radius: var(--r-sm); background: var(--bg); border: 1px solid var(--line); }
.gp-ans-txt { display: block; font-size: var(--fs-sub); line-height: var(--lh-body); color: var(--ink); white-space: pre-wrap; }
.gp-ans-acts { display: flex; justify-content: flex-end; margin-top: var(--sp-4); }

.gp-fix-row { display: flex; align-items: flex-start; gap: var(--sp-8); margin-top: var(--sp-8); }
.gp-fix-num { width: 20px; height: 20px; border-radius: var(--r-full); background: var(--brand-soft); color: var(--brand-text); font-size: var(--fs-caption); font-weight: var(--fw-semibold); display: flex; align-items: center; justify-content: center; flex-shrink: 0; }
.gp-fix-txt { flex: 1; font-size: var(--fs-sub); line-height: var(--lh-sub); color: var(--ink); }
.gp-rewrite-btn { margin-top: var(--sp-12); }

.gp-mat-card { margin-top: var(--sp-8); padding: var(--sp-8) var(--sp-12); border-radius: var(--r-sm); background: var(--bg); border: 1px solid var(--line); }
.gp-mat-top { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); }
.gp-mat-topic { font-size: var(--fs-caption); font-weight: var(--fw-semibold); color: var(--brand-text); }
.gp-mat-body { display: block; margin-top: var(--sp-4); font-size: var(--fs-sub); line-height: var(--lh-sub); color: var(--ink-2); white-space: pre-wrap; }
.gp-mat-empty { margin-top: var(--sp-8); padding: var(--sp-12); border-radius: var(--r-sm); background: var(--bg); border: 1px dashed var(--line-strong); cursor: pointer; text-align: center; }
.gp-mat-empty-t { font-size: var(--fs-sub); color: var(--brand-text); }

.gp-fb-acts { display: flex; align-items: center; gap: var(--sp-4); }
.gp-fb-body { display: block; margin-top: var(--sp-8); font-size: var(--fs-sub); line-height: var(--lh-body); color: var(--ink); white-space: pre-wrap; }
</style>
