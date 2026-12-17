<template>
  <view v-if="failed" class="kg-fit-err" role="button" @click.stop="retry">
    <text class="kg-fit-err__t">图片加载失败，点击重试</text>
  </view>
  <image
    v-else
    :key="retryKey"
    :src="src"
    :mode="mode"
    :style="fitStyle"
    class="kg-fit"
    @load="onLoad"
    @error="onError"
    @click="$emit('click', $event)"
  />
</template>

<script>
/**
 * KgFitImg：按图片原始尺寸渲染，仅超出容器时才缩到 max-width: 100%。
 * 1) 始终提供浅色画布底板（--on-brand），确保暗黑模式下透明底黑线图推/公式图清晰可见；
 * 2) 绑定真实宽高比 + height: auto，防止宽图/高表在折叠容器或窄屏内被裁切显示不全；
 * 3) 加载失败提供点击重试兜底，不再留白。
 */
export default {
  name: 'KgFitImg',
  props: {
    src: { type: String, required: true },
    mode: { type: String, default: 'widthFix' },
  },
  emits: ['click'],
  data() { return { nw: 0, nh: 0, failed: false, retryKey: 0 }; },
  watch: {
    src() { this.nw = 0; this.nh = 0; this.failed = false; },
  },
  computed: {
    fitStyle() {
      if (!this.nw) return null;
      if (this.nh && this.mode === 'widthFix') {
        return { width: `${this.nw}px`, aspectRatio: `${this.nw} / ${this.nh}`, height: 'auto' };
      }
      return { width: `${this.nw}px` };
    },
  },
  methods: {
    onLoad(e) {
      this.failed = false;
      const w = e && e.detail && e.detail.width;
      const h = e && e.detail && e.detail.height;
      if (w) this.nw = w;
      if (h) this.nh = h;
    },
    onError() {
      this.failed = true;
    },
    retry() {
      this.failed = false;
      this.nw = 0;
      this.nh = 0;
      this.retryKey += 1;
    },
  },
};
</script>

<style scoped>
.kg-fit {
  display: inline-block;
  max-width: 100%;
  height: auto;
  vertical-align: middle;
  background: var(--on-brand);
  border-radius: var(--r-xs);
  box-sizing: border-box;
}
.kg-fit-err {
  display: inline-flex;
  align-items: center;
  min-height: var(--hit-min);
  padding: 0 var(--sp-12);
  border-radius: var(--r-sm);
  background: var(--fill);
  border: 1px solid var(--line);
}
.kg-fit-err__t {
  font-size: var(--fs-caption);
  color: var(--ink-3);
}
</style>
