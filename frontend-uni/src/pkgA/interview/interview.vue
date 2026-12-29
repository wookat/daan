<template>
  <view class="page">
    <kg-skeleton v-if="sessionLoading" preset="cards" />

    <!-- 第一步：选分类 -->
    <kg-two-col v-else-if="step === 'pick'" aside-first tablet>
      <template #aside>
        <kg-hero-card
          label="AI 结构化面试陪练 · 已练"
          :value="doneTotal"
          unit="题"
          :primary="{ text: '随机抽一题' }"
          class="hero"
          @primary="draw('')"
        >
          <text class="hero-s">抽题作答 · 考官级五维打分 · 逐段点评 · <text class="num">{{ bankTotal }}</text> 道真题/经典题（来源公开资料）</text>
        </kg-hero-card>
      </template>
      <template #main>
        <kg-section-header title="选择题型分类" more="练习记录" to="/pkgA/interview/history" />
        <kg-skeleton v-if="!categories.length && catLoading" preset="lines" />
        <wd-cell-group v-else custom-class="cellcard" border>
          <wd-cell
            v-for="c in categories"
            :key="c.name"
            :title="c.name"
            :label="'共 ' + c.total + ' 题 · 已练 ' + c.done"
            is-link
            clickable
            @click="draw(c.name)"
          />
        </wd-cell-group>
        <kg-empty-state
          v-if="!categories.length && !catLoading"
          compact
          icon="mic"
          title="题库暂时没有加载出来"
          desc="检查网络后重试，或直接随机抽一题"
          cta-text="重试"
          @cta="loadCategories"
        />
      </template>
    </kg-two-col>

    <!-- 第二步：作答 -->
    <kg-two-col v-else-if="step === 'answer'" aside-first tablet class="ans-two">
      <template #aside>
        <kg-card class="q-card">
          <view class="q-meta">
            <kg-tag tone="brand">{{ question.category }}</kg-tag>
            <text class="q-src">{{ question.source }}</text>
          </view>
          <view v-if="qTags.length" class="q-tags">
            <kg-tag v-for="t in qTags" :key="t" tone="neutral">{{ t }}</kg-tag>
          </view>
          <text class="q-text stem">{{ question.question }}</text>
        </kg-card>
        <kg-card v-if="qFramework.length" variant="soft" class="fw-card">
          <view class="fw-hd" role="button" :aria-expanded="fwOpen ? 'true' : 'false'" @click="fwOpen = !fwOpen">
            <text class="fw-t">审题破题框架（点击{{ fwOpen ? '收起' : '查看提示' }}）</text>
            <l-icon name="chevron-down" :size="16" tone="muted" class="chev" :class="{ 'is-open': fwOpen }" />
          </view>
          <kg-collapse :open="fwOpen">
            <view class="fw-list">
              <text v-for="(step, si) in qFramework" :key="si" class="pt">{{ si + 1 }}. {{ step }}</text>
            </view>
          </kg-collapse>
        </kg-card>
        <view class="timer-row">
          <view class="timer"><l-icon name="timer" :size="16" tone="ink-2" /><text class="num">{{ fmtDur(elapsed) }}</text></view>
          <view class="timer-acts">
            <kg-button variant="text" size="sm" @click="backToPick">换题型</kg-button>
            <kg-button variant="text" size="sm" icon="shuffle" @click="draw(pickedCategory, question.id)">换一题</kg-button>
          </view>
        </view>
      </template>
      <template #main>
        <kg-card :padding="12" class="ans-card">
          <textarea
            v-model="answer"
            class="ans-box"
            :maxlength="5000"
            placeholder="像面试现场一样组织语言作答（建议 200 字以上）…草稿自动保存在本机"
            placeholder-style="color: var(--ink-4)"
            @input="saveDraft"
          />
        </kg-card>
        <text class="cnt"><text v-if="answer" class="cnt-save">已自动保存 · </text><text class="num">{{ answer.length }}</text> / 5000</text>
        <view class="btn-row">
          <kg-button variant="primary" size="lg" class="grow" :disabled="answer.trim().length < 20 || submitting" :loading="submitting" @click="submit">
            {{ submitting ? '考官点评中…' : '提交作答' }}
          </kg-button>
        </view>
      </template>
    </kg-two-col>

    <!-- 第三步：点评报告 -->
    <template v-else>
      <kg-hero-card :label="'结构化面试 · ' + report.category + ' · 得分'" :value="report.total" :total="100" class="hero">
        <text class="hero-s">作答 <text class="num">{{ fmtDur(report.duration) }}</text> · <text class="num">{{ report.answerLen }}</text> 字</text>
        <text v-if="report.summary" class="hero-sum">{{ report.summary }}</text>
      </kg-hero-card>

      <kg-two-col aside-first tablet>
        <template #aside>
          <kg-card class="card">
            <text class="card-t">五维评分</text>
            <view v-for="(v, k) in report.scores" :key="k" class="dim-row">
              <text class="dim-l">{{ k }}</text>
              <kg-progress :value="v * 10" :thickness="8" :aria-label="k + ' 评分'" class="dim-bar" />
              <text class="dim-v num">{{ v }}</text>
            </view>
          </kg-card>

          <kg-section-header title="题目" />
          <kg-card class="q-card"><text class="q-text stem">{{ question.question }}</text></kg-card>

          <kg-card v-if="qFramework.length" class="card">
            <text class="card-t">参考答题框架</text>
            <text v-for="(step, i) in qFramework" :key="i" class="pt">{{ i + 1 }}. {{ step }}</text>
          </kg-card>

          <kg-card v-if="points.length" class="card">
            <text class="card-t">参考思路要点</text>
            <text v-for="(p, i) in points" :key="i" class="pt">{{ i + 1 }}. {{ p }}</text>
          </kg-card>
        </template>
        <template #main>
          <kg-section-header :title="'考官点评' + (streaming ? '（生成中…）' : '')" />
          <kg-card class="review">
            <rich-text v-if="reviewHtml" :nodes="reviewHtml" />
            <view v-if="reviewMissing && !streaming" class="regen">
              <text class="regen-tip">{{ review ? '点评可能不完整（生成被中断）' : '上次点评生成被中断，评分已保留' }}</text>
              <kg-button variant="secondary" size="md" icon="rotate-ccw" @click="regenReview">重新生成点评</kg-button>
            </view>
            <view v-if="!reviewHtml && (!reviewMissing || streaming)" class="loading" aria-busy="true">
              <kg-skeleton preset="lines" />
              <text class="loading-t">{{ loadingLabel }}</text>
            </view>
          </kg-card>

          <kg-card v-if="qDemo" class="card">
            <view class="fw-hd" role="button" :aria-expanded="demoOpen ? 'true' : 'false'" @click="demoOpen = !demoOpen">
              <text class="card-t card-t--inline">考场高分示范稿（可跟读）</text>
              <text class="fw-act">{{ demoOpen ? '收起' : '展开跟读' }}</text>
            </view>
            <kg-collapse :open="demoOpen">
              <text class="demo-t q-text">{{ qDemo }}</text>
            </kg-collapse>
          </kg-card>

          <kg-card v-if="qFollowUps.length" class="card">
            <text class="card-t">考官追问自测</text>
            <view v-for="(fu, fi) in qFollowUps" :key="fi" class="fu-item">
              <view class="fu-hd" role="button" :aria-expanded="followOpen[fi] ? 'true' : 'false'" @click="toggleFollow(fi)">
                <text class="fu-q">追问 {{ fi + 1 }}：{{ fu.q }}</text>
                <l-icon name="chevron-down" :size="16" tone="muted" class="chev" :class="{ 'is-open': !!followOpen[fi] }" />
              </view>
              <kg-collapse :open="!!followOpen[fi]">
                <view class="fu-body">
                  <text v-if="fu.tip" class="fu-tip">{{ fu.tip }}</text>
                  <template v-else-if="points.length">
                    <text class="fu-tip-k">可紧扣本题核心要点作答：</text>
                    <text v-for="(p, pi) in points" :key="pi" class="pt">{{ pi + 1 }}. {{ p }}</text>
                  </template>
                  <text v-else class="fu-tip">建议结合岗位职责、落地难点与长效机制分层次作答</text>
                </view>
              </kg-collapse>
            </view>
          </kg-card>

          <view class="btn-row">
            <kg-button variant="ghost" size="lg" :disabled="streaming" @click="retry">重答本题</kg-button>
            <kg-button variant="primary" size="lg" class="grow" :disabled="streaming" @click="draw(pickedCategory, question.id)">再练一题</kg-button>
          </view>
          <kg-button variant="text" size="md" block icon="chevron-right" class="hist-link" @click="goHistory">练习记录</kg-button>
        </template>
      </kg-two-col>
    </template>
  </view>
</template>

<script>
import { fmtDur as fmtDurShared } from '../../utils/fmt.js';
import { request, anonUid, interviewCategories, interviewDraw, interviewSession, streamInterview } from '../../api/api.js';
// #ifdef H5
import { streamInterviewReviewRegen } from '../../api/api.js';
// #endif
import { md } from '../../utils/md.js';
import { reviewThinkingLabel, thinkingSecs } from '../../ask/ask-link.js';

export default {
  data() {
    return {
      step: 'pick',
      sessionLoading: false,
      categories: [],
      catLoading: false,
      bankTotal: 0,
      pickedCategory: '',
      question: {},
      answer: '',
      elapsed: 0,
      drawing: false,
      submitting: false,
      streaming: false,
      report: { scores: {}, total: 0, summary: '', duration: 0, answerLen: 0, category: '' },
      review: '',
      reviewMissing: false,
      thinkSecs: 0,
      points: [],
      framework: [],
      demoTranscript: '',
      followUps: [],
      fwOpen: false,
      demoOpen: false,
      followOpen: {},
    };
  },
  created() {
    this._timer = null;
  },
  computed: {
    doneTotal() {
      return this.categories.reduce((n, c) => n + (Number(c.done) || 0), 0);
    },
    qTags() {
      const t = this.question && this.question.tags;
      return Array.isArray(t) ? t.filter((x) => typeof x === 'string' && x.trim()) : [];
    },
    qFramework() {
      const f = this.framework.length ? this.framework : (this.question && this.question.framework);
      if (Array.isArray(f)) return f.filter((x) => typeof x === 'string' && x.trim());
      return typeof f === 'string' && f.trim() ? [f.trim()] : [];
    },
    qDemo() {
      return String(this.demoTranscript || (this.question && this.question.demo_transcript) || '').trim();
    },
    qFollowUps() {
      const raw = this.followUps.length ? this.followUps : (this.question && this.question.follow_up);
      if (!Array.isArray(raw)) return [];
      return raw
        .map((item) => {
          if (typeof item === 'string' && item.trim()) return { q: item.trim(), tip: '' };
          if (item && typeof item === 'object') {
            const q = String(item.question || item.q || '').trim();
            const tip = Array.isArray(item.points)
              ? item.points.join('；')
              : String(item.tip || item.hint || item.answer || '').trim();
            return q ? { q, tip } : null;
          }
          return null;
        })
        .filter(Boolean);
    },
    reviewHtml() {
      return this.review ? md(this.review) : '';
    },
    loadingLabel() {
      return reviewThinkingLabel(this.thinkSecs);
    },
  },
  onLoad(opts) {
    if (opts && opts.session_id) this.loadSession(opts.session_id);
    else if (!this.restoreDraft()) this.loadCategories();
  },
  onUnload() {
    this.stopTimer();
    if (this._streamAc) {
      this._streamAc.abort();
      this._streamAc = null;
    }
  },
  methods: {
    fmtDur(s) {
      return fmtDurShared(s);
    },
    async loadCategories() {
      this.catLoading = true;
      try {
        const d = await interviewCategories();
        this.categories = d.categories || [];
        this.bankTotal = d.total || 0;
      } catch (e) {
        uni.showToast({ title: e.message || '加载失败', icon: 'none' });
      }
      this.catLoading = false;
    },
    async draw(category, excludeId) {
      if (this.drawing) return;
      this.drawing = true;
      this.pickedCategory = category || '';
      try {
        const d = await interviewDraw(category, excludeId);
        this.question = d.question;
        this.answer = '';
        this.review = '';
        this.reviewMissing = false;
        this._sid = null;
        this.points = [];
        this.framework = Array.isArray(d.question && d.question.framework) ? d.question.framework : [];
        this.demoTranscript = (d.question && d.question.demo_transcript) || '';
        this.followUps = Array.isArray(d.question && d.question.follow_up) ? d.question.follow_up : [];
        this.fwOpen = false;
        this.demoOpen = false;
        this.followOpen = {};
        uni.removeStorageSync('ivDraft');
        this.step = 'answer';
        this.startTimer();
      } catch (e) {
        uni.showToast({ title: e.message || '抽题失败', icon: 'none' });
      } finally {
        this.drawing = false;
      }
    },
    backToPick() {
      this.stopTimer();
      this.step = 'pick';
      if (!this.categories.length && !this.catLoading) this.loadCategories();
    },
    startTimer() {
      this.stopTimer();
      this.elapsed = 0;
      this._timer = setInterval(() => { this.elapsed += 1; }, 1000);
    },
    stopTimer() {
      if (this._timer) { clearInterval(this._timer); this._timer = null; }
    },
    saveDraft() {
      if (!this.question.id) return;
      if (this.answer) uni.setStorageSync('ivDraft', { q: this.question, cat: this.pickedCategory, answer: this.answer });
      else uni.removeStorageSync('ivDraft');
    },
    restoreDraft() {
      const d = uni.getStorageSync('ivDraft');
      if (!d || !d.q || !d.q.id || !(d.answer || '').trim()) return false;
      this.question = d.q;
      this.pickedCategory = d.cat || '';
      this.answer = d.answer;
      this.step = 'answer';
      this.startTimer();
      uni.showToast({ title: '已恢复上次未提交的作答', icon: 'none' });
      this.loadCategories();
      return true;
    },
    async submit() {
      if (this.submitting) return;
      this.submitting = true;
      this.stopTimer();
      const duration = this.elapsed;
      const ans = this.answer.trim();
      try {
        this.report = { scores: {}, total: 0, summary: '', duration, answerLen: ans.length, category: this.question.category };
        this.review = '';
        this.reviewMissing = false;
        this.thinkSecs = 0;
        this.streaming = true;
        // #ifdef H5
        if (this._streamAc) this._streamAc.abort();
        this._streamAc = typeof AbortController !== 'undefined' ? new AbortController() : null;
        // #endif
        const res = await streamInterview({
          questionId: this.question.id,
          answer: ans,
          durationSec: duration,
          signal: this._streamAc ? this._streamAc.signal : undefined,
          onMeta: (m) => {
            if (m && m.session_id) this._sid = m.session_id;
            this.report = { ...this.report, scores: m.scores || {}, total: m.total || 0, summary: m.summary || '' };
            this.step = 'report';
          },
          onDelta: (full) => { this.review = full; },
          onThinking: (t) => { this.thinkSecs = thinkingSecs(t); },
        });
        this.review = res.review || this.review;
        this.reviewMissing = this.review.trim().length < 300;
        uni.removeStorageSync('ivDraft');
        if (res.session_id) {
          this._sid = res.session_id;
          this.loadPoints(res.session_id);
        }
      } catch (e) {
        if (e && e.name === 'AbortError') return;
        uni.showToast({ title: e.message || '点评失败，请重试', icon: 'none' });
        if (this.step === 'report') {
          uni.removeStorageSync('ivDraft');
          if (this._sid) this.loadPoints(this._sid);
          if (this.review.trim().length < 300) this.reviewMissing = true;
        } else {
          this.startTimer();
        }
      } finally {
        this._streamAc = null;
        this.submitting = false;
        this.streaming = false;
      }
    },
    toggleFollow(idx) {
      this.followOpen = { ...this.followOpen, [idx]: !this.followOpen[idx] };
    },
    async loadPoints(sid) {
      try {
        const d = await interviewSession(sid);
        const s = (d && d.session) || {};
        this.points = s.points || [];
        if (Array.isArray(s.framework) && s.framework.length) this.framework = s.framework;
        if (s.demo_transcript) this.demoTranscript = s.demo_transcript;
        if (Array.isArray(s.follow_up) && s.follow_up.length) this.followUps = s.follow_up;
        if (!this.report.summary && s.summary) this.report = { ...this.report, summary: s.summary };
      } catch (e) { /* 非关键路径 */ }
    },
    async loadSession(sid) {
      this.sessionLoading = true;
      try {
        const d = await interviewSession(sid);
        this._sid = sid;
        const s = d.session;
        this.question = {
          id: s.question_id,
          category: s.category,
          question: s.question_text,
          source: s.source,
          tags: s.tags || [],
          framework: s.framework || [],
          demo_transcript: s.demo_transcript || '',
          follow_up: s.follow_up || [],
        };
        this.answer = s.answer_text || '';
        this.report = {
          scores: s.scores || {},
          total: s.total || 0,
          summary: s.summary || '',
          duration: s.duration_sec || 0,
          answerLen: (s.answer_text || '').length,
          category: s.category,
        };
        this.review = s.review || '';
        this.reviewMissing = this.review.trim().length < 300;
        this.points = s.points || [];
        this.framework = Array.isArray(s.framework) ? s.framework : [];
        this.demoTranscript = s.demo_transcript || '';
        this.followUps = Array.isArray(s.follow_up) ? s.follow_up : [];
        this.demoOpen = false;
        this.followOpen = {};
        this.step = 'report';
      } catch (e) {
        uni.showToast({ title: e.message || '记录加载失败', icon: 'none' });
        this.loadCategories();
      } finally {
        this.sessionLoading = false;
      }
    },
    async regenReview() {
      if (this.streaming) return;
      if (!this._sid) {
        this.submit();
        return;
      }
      this.streaming = true;
      this.review = '';
      this.reviewMissing = false;
      this.thinkSecs = 0;
      const sid = this._sid;
      // #ifdef H5
      if (this._streamAc) this._streamAc.abort();
      this._streamAc = typeof AbortController !== 'undefined' ? new AbortController() : null;
      try {
        await streamInterviewReviewRegen({
          sessionId: sid,
          signal: this._streamAc ? this._streamAc.signal : undefined,
          onDelta: (full) => { this.review = full; },
          onThinking: (t) => { this.thinkSecs = thinkingSecs(t); },
        });
        this.reviewMissing = this.review.trim().length < 300;
      } catch (e) {
        if (e && e.name === 'AbortError') return;
        uni.showToast({ title: e.message || '点评生成失败，请重试', icon: 'none' });
      } finally {
        this._streamAc = null;
        this.streaming = false;
      }
      // #endif
      // #ifndef H5
      try {
        const d = await request('/api/interview/sessions/' + sid + '/review', {
          method: 'POST',
          data: { uid: anonUid() },
        });
        this.review = (d && d.review) || '';
        this.reviewMissing = this.review.trim().length < 300;
      } catch (e) {
        uni.showToast({ title: e.message || '点评生成失败，请重试', icon: 'none' });
      } finally {
        this.streaming = false;
      }
      // #endif
    },
    retry() {
      this.answer = '';
      this.review = '';
      this.reviewMissing = false;
      this._sid = null;
      this.points = [];
      uni.removeStorageSync('ivDraft');
      this.step = 'answer';
      this.startTimer();
    },
    goHistory() {
      uni.navigateTo({ url: '/pkgA/interview/history' });
    },
  },
};
</script>

<style scoped>
.page { padding: var(--sp-16) var(--page-x) var(--sp-48); }
.hero { margin-bottom: var(--card-gap); }
.hero-s { display: block; font-size: var(--fs-sub); line-height: var(--lh-sub); color: var(--on-brand-2); margin-bottom: var(--sp-8); }
.hero-sum { display: block; font-size: var(--fs-sub); line-height: var(--lh-sub); color: var(--on-brand); border-top: 1px solid var(--on-brand-2); padding-top: var(--sp-8); margin-bottom: var(--sp-4); opacity: 0.92; }

.q-card { margin-bottom: var(--sp-12); }
.q-meta { display: flex; align-items: center; gap: var(--sp-8); margin-bottom: var(--sp-8); }
.q-tags { display: flex; flex-wrap: wrap; gap: var(--sp-8); margin-bottom: var(--sp-8); }
.q-src { font-size: var(--fs-caption); color: var(--ink-2); }
.stem { display: block; font-size: var(--fs-body); line-height: var(--lh-question); color: var(--ink); }
.fw-card { margin-bottom: var(--sp-12); }
.fw-hd { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); min-height: var(--hit-min); cursor: pointer; }
.fw-t { font-size: var(--fs-sub); font-weight: 600; color: var(--ink-2); }
.fw-act { font-size: var(--fs-sub); color: var(--brand-text); flex-shrink: 0; }
.fw-list { padding-top: var(--sp-4); }
.chev { transition: transform var(--dur-fast) var(--ease-standard); flex-shrink: 0; }
.chev.is-open { transform: rotate(180deg); }
.card-t--inline { margin-bottom: 0; }
.demo-t { display: block; font-size: var(--fs-body); line-height: var(--lh-question); color: var(--ink-2); padding-top: var(--sp-8); white-space: pre-wrap; }
.fu-item { border-top: 1px solid var(--line); }
.fu-item:first-of-type { border-top: none; }
.fu-hd { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); min-height: var(--hit-min); padding: var(--sp-4) 0; cursor: pointer; }
.fu-q { flex: 1; font-size: var(--fs-sub); font-weight: 500; color: var(--ink); line-height: var(--lh-sub); }
.fu-body { padding: var(--sp-4) 0 var(--sp-8); }
.fu-tip-k { display: block; font-size: var(--fs-caption); color: var(--ink-3); margin-bottom: var(--sp-4); }
.fu-tip { display: block; font-size: var(--fs-sub); color: var(--ink-2); line-height: var(--lh-sub); }

.timer-row { display: flex; justify-content: space-between; align-items: center; margin-bottom: var(--sp-12); }
.timer-acts { display: flex; align-items: center; gap: var(--sp-8); }
.timer { display: flex; align-items: center; gap: var(--sp-4); font-size: var(--fs-sub); color: var(--ink-2); }
.ans-card { margin-bottom: var(--sp-4); }
.ans-box { width: 100%; box-sizing: border-box; min-height: 160px; background: transparent; color: var(--ink); font-size: var(--fs-body); line-height: var(--lh-body); }
.cnt { display: block; text-align: right; font-size: var(--fs-caption); color: var(--ink-2); margin: 0 var(--sp-4) var(--sp-12); }
.cnt-save { color: var(--ink-3); }

.btn-row { display: flex; gap: var(--sp-12); margin-top: var(--sp-4); }
.grow { flex: 1; }
.hist-link { margin-top: var(--sp-12); }

.card { margin-bottom: var(--card-gap); }
.card-t { display: block; font-size: var(--fs-h3); font-weight: 600; color: var(--ink); margin-bottom: var(--sp-8); }
.dim-row { display: flex; align-items: center; gap: var(--sp-12); padding: var(--sp-4) 0; }
.dim-l { width: 64px; font-size: var(--fs-caption); color: var(--ink-2); flex-shrink: 0; }
.dim-bar { flex: 1; }
.dim-v { width: 24px; text-align: right; font-size: var(--fs-sub); font-weight: 600; color: var(--ink); flex-shrink: 0; }
.pt { display: block; font-size: var(--fs-sub); color: var(--ink); line-height: var(--lh-sub); margin: var(--sp-4) 0; }
.review { font-size: var(--fs-body); line-height: var(--lh-body); color: var(--ink); margin-bottom: var(--card-gap); }
.loading { padding: var(--sp-8) 0; }
.loading-t { display: block; margin-top: var(--sp-8); font-size: var(--fs-sub); color: var(--ink-2); }
.regen { padding: var(--sp-8) 0; display: flex; flex-direction: column; align-items: flex-start; gap: var(--sp-12); }
.regen-tip { font-size: var(--fs-sub); color: var(--ink-2); }

/* #ifdef H5 */
@media (min-width: 768px) {
  .page { max-width: 720px; margin: 0 auto; }
}
@media (min-width: 900px) {
  .page { max-width: 1064px; margin: 0 auto; }
  .ans-two { flex-direction: row-reverse; }
  .ans-two :deep(.kg-two__aside) { width: 400px; }
  .ans-box { min-height: 320px; }
}
/* #endif */
</style>
