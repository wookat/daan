<template>
  <view class="kg-abar" :class="[`kg-abar--${layout}`]" role="toolbar">
    <template v-if="layout === 'actions'">
      <kg-button v-if="secondaryText" variant="ghost" size="lg" @click="$emit('secondary')">{{ secondaryText }}</kg-button>
      <kg-button variant="primary" size="lg" :block="!secondaryText" :disabled="disabled" :loading="loading" @click="$emit('primary')">{{ primaryText }}</kg-button>
    </template>
    <template v-else-if="layout === 'answer'">
      <view class="kg-abar__prog">
        <slot name="left">
          <text class="kg-abar__n num">{{ index + 1 }}/{{ total }}</text>
          <kg-progress :value="index + 1" :max="total" class="kg-abar__pb" />
        </slot>
      </view>
      <view class="kg-abar__tools"><slot name="tools" /></view>
      <kg-button variant="primary" size="lg" :disabled="disabled" :loading="loading" @click="$emit('primary')">{{ primaryText }}</kg-button>
    </template>
    <template v-else>
      <slot />
    </template>
  </view>
</template>

<script>
/**
 * KgActionBar（COMPONENTS §1.7）：固定底栏，三变体 actions / answer / input。
 * 页面内容底部留 padding-bottom: calc(88px + env(safe-area-inset-bottom))（全局 .has-bar）。≥1024 不再 fixed（随主列 sticky）。
 */
export const ACTION_BAR_LAYOUTS = ['actions', 'answer', 'input'];

export default {
  name: 'KgActionBar',
  props: {
    layout: { type: String, default: 'actions', validator: (v) => ACTION_BAR_LAYOUTS.includes(v) },
    primaryText: { type: String, default: '确定' },
    secondaryText: { type: String, default: '' },
    index: { type: Number, default: 0 },
    total: { type: Number, default: 0 },
    disabled: Boolean,
    loading: Boolean,
  },
  emits: ['primary', 'secondary'],
};
</script>

<style scoped>
.kg-abar {
  position: fixed; left: 0; right: 0; bottom: 0; z-index: var(--z-bar);
  display: flex; align-items: center; gap: var(--sp-12);
  padding: var(--sp-12) var(--page-x) calc(var(--sp-12) + env(safe-area-inset-bottom, 0px));
  background: var(--card); border-top: 1px solid var(--line);
  box-sizing: border-box; max-width: 100%;
  animation: kg-abar-in var(--dur-base) var(--ease-decel);
}
.kg-abar--actions :deep(.kg-btn) { flex: 1; }
.kg-abar__prog { display: flex; flex-direction: column; gap: var(--sp-4); min-width: 56px; }
.kg-abar__n { font-size: var(--fs-sub); color: var(--ink-2); white-space: nowrap; }
.kg-abar__tools { flex: 1; display: flex; justify-content: center; gap: var(--sp-8); min-width: 0; }
.kg-abar__tools :deep(.kg-tool) { width: var(--hit-min); height: var(--hit-min); display: flex; align-items: center; justify-content: center; border-radius: var(--r-full); transition: background-color var(--dur-fast) var(--ease-standard), transform var(--dur-fast) var(--ease-spring-snappy); }
.kg-abar__tools :deep(.kg-tool:active) { transform: scale(0.9); background: var(--fill); }
.kg-abar--answer :deep(.kg-btn) { flex-shrink: 0; white-space: nowrap; }
@keyframes kg-abar-in { from { transform: translateY(100%); } to { transform: translateY(0); } }
@media (max-width: 560px) {
  .kg-abar { gap: var(--sp-8); padding-left: var(--sp-12); padding-right: var(--sp-12); }
  .kg-abar__prog { min-width: 44px; flex-shrink: 1; }
  .kg-abar__tools { gap: var(--sp-4); }
  .kg-abar__tools :deep(.kg-tool) { width: 36px; flex-shrink: 0; }
}
@media (max-width: 419.9px) {
  .kg-abar { gap: var(--sp-4); padding-left: var(--sp-12); padding-right: var(--sp-12); }
  .kg-abar__prog { min-width: 36px; flex-shrink: 1; }
  .kg-abar__n { font-size: var(--fs-caption); }
  .kg-abar__tools { gap: 0; flex: 0 1 auto; margin-left: auto; }
  .kg-abar__tools :deep(.kg-tool) { width: 32px; flex-shrink: 0; position: relative; }
  .kg-abar__tools :deep(.kg-tool)::after { content: ''; position: absolute; left: -4px; right: -4px; top: 0; bottom: 0; }
  .kg-abar__tools :deep(.kg-tool--narrow-hide) { display: none; }
  .kg-abar--answer :deep(.kg-btn) { flex-shrink: 0; padding-left: var(--sp-12); padding-right: var(--sp-12); white-space: nowrap; }
}
@media (max-width: 390px) {
  .kg-abar { gap: 4px; padding-left: var(--sp-12); padding-right: var(--sp-12); }
  .kg-abar__prog { min-width: 32px; }
  .kg-abar__tools :deep(.kg-tool) { width: 30px; }
  .kg-abar--answer :deep(.kg-btn) { padding-left: 10px; padding-right: 10px; font-size: var(--fs-sub); }
}
@media (min-width: 768px) and (max-width: 899.9px) {
  .kg-abar {
    padding-left: max(var(--page-x), calc((100% - 720px) / 2 + var(--page-x)));
    padding-right: max(var(--page-x), calc((100% - 720px) / 2 + var(--page-x)));
  }
}
@media (min-width: 900px) {
  .kg-abar {
    position: sticky;
    margin-top: var(--card-gap);
    border: 1px solid var(--line);
    border-radius: var(--r-md);
  }
  /* 仅移动端的工具（如答题卡：≥900 双栏起由右栏常驻卡承担） */
  .kg-abar__tools :deep(.kg-tool--m) { display: none; }
}
</style>
