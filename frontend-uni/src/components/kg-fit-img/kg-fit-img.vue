<template>
  <view v-if="failed" class="kg-fit-err" role="button" @click.stop="retry">
    <text class="kg-fit-err__t">图片加载失败，点击重试</text>
  </view>
  <view v-else class="kg-fit-wrap">
    <view v-if="loading && showLoading" class="kg-fit-loading" role="status" @click.stop>
      <text class="kg-fit-loading__t">{{ autoRetries > 0 ? '网络较慢，正在重试加载图片…' : '图片加载中…' }}</text>
    </view>
    <image
      :key="retryKey"
      :src="renderSrc"
      :mode="mode"
      :style="fitStyle"
      class="kg-fit"
      :class="{ 'kg-fit--pending': loading }"
      @load="onLoad"
      @error="onError"
      @click="$emit('click', $event)"
    />
  </view>
</template>

<script>
import { appendRetryParam } from '../../utils/q-imgs.js';

const LOADING_SHOW_MS = 180;
const FIRST_TIMEOUT_MS = 8000;
const RETRY_TIMEOUT_MS = 10000;
const ERROR_RETRY_DELAY_MS = 600;
const MAX_AUTO_RETRIES = 1;

/**
 * KgFitImg：按图片原始尺寸渲染，仅超出容器时才缩到 max-width: 100%。
 * 1) 始终提供浅色画布底板（--on-brand），确保暗黑模式下透明底黑线图推/公式图清晰可见；
 * 2) 仅在加载拿到真实宽高后绑定宽高比 + height: auto，避免加载期 uni-image 塌成 0px 空白；
 * 3) 慢网/挂起时 180ms 后显式展示「图片加载中…」，8s 超时或首错自动带参重试一次，仍失败提供点击重试兜底。
 */
export default {
  name: 'KgFitImg',
  props: {
    src: { type: String, required: true },
    mode: { type: String, default: 'widthFix' },
  },
  emits: ['click'],
  data() {
    return {
      nw: 0,
      nh: 0,
      loading: true,
      showLoading: false,
      failed: false,
      retryKey: 0,
      autoRetries: 0,
    };
  },
  watch: {
    src() {
      this.resetAndStart();
    },
  },
  mounted() {
    this.startTimers(FIRST_TIMEOUT_MS);
  },
  beforeUnmount() {
    this.clearTimers();
  },
  computed: {
    renderSrc() {
      return appendRetryParam(this.src, this.retryKey);
    },
    fitStyle() {
      if (this.loading || !this.nw) return null;
      if (this.nh && this.mode === 'widthFix') {
        return { width: `${this.nw}px`, aspectRatio: `${this.nw} / ${this.nh}`, height: 'auto' };
      }
      return { width: `${this.nw}px` };
    },
  },
  methods: {
    clearTimers() {
      if (this._showT) { clearTimeout(this._showT); this._showT = null; }
      if (this._loadT) { clearTimeout(this._loadT); this._loadT = null; }
      if (this._errT) { clearTimeout(this._errT); this._errT = null; }
    },
    startTimers(timeoutMs) {
      this.clearTimers();
      this._showT = setTimeout(() => {
        this._showT = null;
        if (this.loading && !this.failed) this.showLoading = true;
      }, LOADING_SHOW_MS);
      this._loadT = setTimeout(() => {
        this._loadT = null;
        if (!this.loading || this.failed) return;
        if (this.autoRetries < MAX_AUTO_RETRIES) {
          this.autoRetries += 1;
          this.showLoading = true;
          this.retryKey += 1;
          this.startTimers(RETRY_TIMEOUT_MS);
        } else {
          this.loading = false;
          this.showLoading = false;
          this.failed = true;
        }
      }, timeoutMs);
    },
    resetAndStart() {
      this.nw = 0;
      this.nh = 0;
      this.loading = true;
      this.showLoading = false;
      this.failed = false;
      this.retryKey = 0;
      this.autoRetries = 0;
      this.startTimers(FIRST_TIMEOUT_MS);
    },
    onLoad(e) {
      this.clearTimers();
      this.loading = false;
      this.showLoading = false;
      this.failed = false;
      const w = e && e.detail && e.detail.width;
      const h = e && e.detail && e.detail.height;
      if (w) this.nw = w;
      if (h) this.nh = h;
    },
    onError() {
      this.clearTimers();
      if (this.autoRetries < MAX_AUTO_RETRIES) {
        this.autoRetries += 1;
        this.showLoading = true;
        this._errT = setTimeout(() => {
          this._errT = null;
          if (!this.loading || this.failed) return;
          this.retryKey += 1;
          this.startTimers(RETRY_TIMEOUT_MS);
        }, ERROR_RETRY_DELAY_MS);
        return;
      }
      this.loading = false;
      this.showLoading = false;
      this.failed = true;
    },
    retry() {
      this.clearTimers();
      this.failed = false;
      this.loading = true;
      this.showLoading = true;
      this.nw = 0;
      this.nh = 0;
      this.retryKey += 1;
      this.startTimers(RETRY_TIMEOUT_MS);
    },
  },
};
</script>

<style scoped>
.kg-fit-wrap {
  display: inline-block;
  position: relative;
  max-width: 100%;
  vertical-align: middle;
}
.kg-fit {
  display: inline-block;
  max-width: 100%;
  vertical-align: middle;
  background: var(--on-brand);
  border-radius: var(--r-xs);
  box-sizing: border-box;
}
.kg-fit--pending {
  position: absolute;
  left: 0;
  top: 0;
  width: 1px;
  height: 1px;
  opacity: 0;
  pointer-events: none;
  overflow: hidden;
}
.kg-fit-loading,
.kg-fit-err {
  display: inline-flex;
  align-items: center;
  min-height: var(--hit-min);
  padding: 0 var(--sp-12);
  border-radius: var(--r-sm);
  background: var(--fill);
  border: 1px solid var(--line);
}
.kg-fit-loading__t,
.kg-fit-err__t {
  font-size: var(--fs-caption);
  color: var(--ink-3);
}
</style>
