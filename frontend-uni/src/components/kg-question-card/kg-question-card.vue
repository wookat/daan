<template>
  <kg-card variant="flat" class="kg-q">
    <view v-if="showMeta && hasMeta" class="kg-q__meta">
      <kg-tag v-if="showModule && q.module" tone="module" :module="q.module">{{ modLabel }}</kg-tag>
      <kg-tag v-if="q.multiple" tone="brand">多选题</kg-tag>
      <text v-if="q.tag3" class="kg-q__kp" role="button" @click="$emit('tag', q.tag3)">{{ q.tag3 }}</text>
      <text v-if="stars && !q.difficultyLabel" class="kg-q__stars" aria-label="难度">{{ stars }}</text>
      <kg-tag v-if="q.difficultyLabel" :tone="diffTone">难度·{{ q.difficultyLabel }}</kg-tag>
      <text v-if="accText" class="kg-q__acc num">{{ accText }}</text>
      <kg-tag v-if="q.isReal" tone="warn">真题</kg-tag>
      <kg-tag v-if="q.dueMix" tone="info">曾错题 · 到期复习</kg-tag>
    </view>
    <view v-else-if="q.multiple" class="kg-q__meta">
      <kg-tag tone="brand">多选题</kg-tag>
    </view>
    <view v-if="q.material" class="kg-q__mat" :class="{ 'is-open': matOpen }">
      <view class="kg-q__mat-hd" role="button" :aria-expanded="matOpen ? 'true' : 'false'" @click="matOpen = !matOpen">
        <kg-tag v-if="q.groupSeq" tone="neutral">同材料题组 {{ q.groupSeq }}</kg-tag>
        <text class="kg-q__mat-t">材料</text>
        <l-icon class="kg-q__mat-ico" :class="{ 'is-open': matOpen }" name="chevron-right" :size="16" tone="muted" />
      </view>
      <kg-collapse :open="matOpen">
        <text class="kg-q__mat-b q-text">{{ q.material }}</text>
      </kg-collapse>
    </view>
    <kg-banner
      v-if="isDeprecatedLaw"
      class="kg-q__law"
      tone="warn"
      icon="triangle-alert"
      text="提示：本题涉及《民法典》施行前旧法条文，现行口径请以《民法典》为准，仅供历年真题对照"
      :closable="false"
    />
    <view class="kg-q__stem q-text" :style="{ fontSize: stemSize }">
      <text v-if="total" class="kg-q__idx num">{{ index + 1 }}.</text>
      <slot name="stem"><text>{{ displayStem }}</text></slot>
    </view>
    <view v-if="q.images && q.images.length" class="kg-q__imgs">
      <kg-fit-img v-for="(src, i) in q.images" :key="src + '-' + i" :src="src" class="kg-q__img" @click="preview(i)" />
    </view>
    <slot />
  </kg-card>
</template>

<script>
import { moduleLabel } from '../../utils/module-meta.js';
import { fontSizes } from '../../services/font-size.js';

/**
 * KgQuestionCard（COMPONENTS §2.1）：meta 行 + 材料折叠 + 题干 + 图片。选项/解析是独立组件（模考不显解析、分享页选项只读）。
 * q: {id, module, tag3, stem, material?, images?, difficulty?(1-5), difficultyLabel?, accuracy?(0-100), attemptCount?, isReal?, dueMix?, groupSeq?}
 */
export default {
  name: 'KgQuestionCard',
  props: {
    q: { type: Object, required: true, validator: (q) => typeof q.stem === 'string' },
    index: { type: Number, default: 0 },
    total: { type: Number, default: 0 },
    fontLevel: { type: Number, default: 1 },
    showMeta: { type: Boolean, default: true },
    showModule: { type: Boolean, default: true },
    lawStatus: { type: String, default: '' },
  },
  emits: ['tag'],
  data() { return { matOpen: true }; },
  computed: {
    hasMeta() {
      const q = this.q || {};
      return !!(
        (this.showModule && q.module) ||
        q.multiple ||
        q.tag3 ||
        this.stars ||
        q.difficultyLabel ||
        this.accText ||
        q.isReal ||
        q.dueMix
      );
    },
    isDeprecatedLaw() {
      const s = this.lawStatus || (this.q && (this.q.lawStatus || this.q.law_status)) || '';
      return s === 'deprecated';
    },
    modLabel() { return moduleLabel(this.q.module); },
    stars() {
      const d = this.q.difficulty;
      return d >= 1 && d <= 5 ? '★'.repeat(Math.round(d)) : '';
    },
    accText() {
      const c = this.q.attemptCount;
      if (this.q.accuracy == null || (c != null && c < 5)) return '';
      return `全站正确率 ${this.q.accuracy}%`;
    },
    // B3：校准难度档标签的色调（与小程序 q-stat.ts difficultyTag 同映射）
    diffTone() {
      const d = this.q.difficulty;
      return d >= 5 ? 'bad' : d === 4 ? 'warn' : d === 3 ? 'neutral' : 'info';
    },
    stemSize() { return fontSizes(this.fontLevel).q; },
    displayStem() {
      const raw = String((this.q && this.q.stem) || '');
      const blankRe = /([^\s])(?:[ \t\u00a0]{3,}|\u3000{2,})([^\s])/g;
      let out = raw.replace(blankRe, '$1 ____ $2').replace(blankRe, '$1 ____ $2');
      // 逻辑填空原数据常因导入丢掉下划线，只剩中文/标点之间的单个空格（如“心智， 先贤的思想，不仅 出”）
      const isFill = (this.q && this.q.module === 'yanyu') && /(?:画横线|划横线|依次填入|填入.*最恰当)/.test(out);
      if (isFill && !/_{2,}|（\s*）|\(\s*\)|【\s*】/.test(out)) {
        const cjkSpaceRe = /([\u4e00-\u9fff，、；：“”‘’《》])([ \t\u00a0\u3000]{1,2})([\u4e00-\u9fff])/g;
        out = out.replace(cjkSpaceRe, (m, a, _sp, b, off, full) => {
          // 跳过问题引导句前后的自然分隔（如“。 依次填入画横线部分…”）
          if (full.slice(off + m.length - 1).startsWith('依次填入') || full.slice(off + m.length - 1).startsWith('填入')) {
            return m;
          }
          return `${a} ____ ${b}`;
        });
      }
      return out;
    },
  },
  methods: {
    preview(i) { uni.previewImage({ current: i, urls: this.q.images }); },
  },
};
</script>

<style scoped>
.kg-q__meta { display: flex; align-items: center; flex-wrap: wrap; gap: var(--sp-8); margin-bottom: var(--sp-12); font-size: var(--fs-sub); color: var(--ink-3); }
.kg-q__kp { color: var(--ink-3); }
.kg-q__stars { color: var(--warn); letter-spacing: 1px; }
.kg-q__mat { background: var(--fill); border-radius: var(--r-sm); padding: var(--sp-8) var(--sp-12); margin-bottom: var(--sp-12); }
.kg-q__mat-hd { display: flex; align-items: center; gap: var(--sp-8); min-height: 28px; }
.kg-q__mat-t { flex: 1; font-size: var(--fs-sub); color: var(--ink-3); }
.kg-q__mat-ico { transition: transform var(--dur-fast) var(--ease-standard); }
.kg-q__mat-ico.is-open { transform: rotate(90deg); }
.kg-q__kp { transition: color var(--dur-fast) var(--ease-standard); }
/* #ifdef H5 */
.kg-q__mat-hd, .kg-q__kp { cursor: pointer; }
@media (hover: hover) and (pointer: fine) {
  .kg-q__kp:hover { color: var(--brand-text); text-decoration: underline; }
}
/* #endif */
.kg-q__mat-b { display: block; margin-top: var(--sp-8); font-size: var(--fs-sub); color: var(--ink-2); line-height: var(--lh-question); }
.kg-q__law { margin-bottom: var(--sp-12); }
.kg-q__stem { color: var(--ink); line-height: var(--lh-question); }
.kg-q__stem:not(:last-child) { margin-bottom: var(--sp-16); }
.kg-q__idx { color: var(--ink-3); margin-right: var(--sp-4); }
.kg-q__imgs { margin-top: var(--sp-12); display: flex; flex-direction: column; gap: var(--sp-8); }
.kg-q__imgs:not(:last-child) { margin-bottom: var(--sp-16); }
.kg-q__img { border-radius: var(--r-sm); }
</style>
