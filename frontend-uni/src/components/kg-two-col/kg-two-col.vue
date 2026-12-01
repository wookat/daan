<template>
  <view class="kg-two" :class="{ 'kg-two--aside-first': asideFirst, 'kg-two--tablet': tablet, 'kg-two--wide-aside': wideAside }">
    <view class="kg-two__main"><slot name="main" /></view>
    <view v-if="$slots.aside" class="kg-two__aside"><slot name="aside" /></view>
  </view>
</template>

<script>
/** KgTwoCol（PAGES §2）：≥1024 双栏 main/aside（tablet=true 时 ≥900 启双栏，适配 iPad 横屏/大平板），窄屏单列。 */
export default {
  name: 'KgTwoCol',
  props: {
    asideFirst: Boolean,
    tablet: Boolean,
    wideAside: Boolean,
  },
};
</script>

<style scoped>
.kg-two { display: flex; flex-direction: column; gap: var(--card-gap); }
.kg-two--aside-first { flex-direction: column-reverse; }
.kg-two__main { min-width: 0; flex: 1; }
.kg-two__aside:empty { display: none; }
/* 栏内末卡 margin-bottom 与次栏首卡 margin-top 均不得与列间 gap 叠加（防 26/32/40px 巨缝）：
   常规卡片衔接恒为 --card-gap（10px）；次栏若以 .kg-sec 起头则补足到 --sp-24（10+14=24px）与常规段距一致 */
:deep(.kg-two__main > :last-child),
:deep(.kg-two__aside > :last-child) { margin-bottom: 0 !important; }
.kg-two:not(.kg-two--aside-first) :deep(.kg-two__aside > :first-child),
.kg-two--aside-first :deep(.kg-two__main > :first-child) { margin-top: 0 !important; }
.kg-two:not(.kg-two--aside-first) :deep(.kg-two__aside > .kg-sec:first-child),
.kg-two--aside-first :deep(.kg-two__main > .kg-sec:first-child) { margin-top: calc(var(--sp-24) - var(--card-gap)) !important; }
@media (min-width: 900px) {
  .kg-two.kg-two--tablet, .kg-two--aside-first.kg-two--tablet { flex-direction: row; align-items: flex-start; gap: var(--sp-24); }
  .kg-two--tablet .kg-two__aside {
    width: 336px;
    flex-shrink: 0;
    position: sticky;
    top: calc(var(--window-top, 0px) + var(--sp-8));
    max-height: calc(100vh - var(--window-top, 0px) - var(--sp-16));
    overflow-y: auto;
    overscroll-behavior: contain;
    margin: -8px -12px 0;
    padding: 8px 12px var(--sp-16);
    box-sizing: border-box;
    scrollbar-width: none;
    -ms-overflow-style: none;
  }
  .kg-two--tablet .kg-two__aside::-webkit-scrollbar { display: none; width: 0; height: 0; }
  .kg-two--tablet.kg-two--wide-aside .kg-two__aside { width: 392px; }
  .kg-two--tablet :deep(.kg-two__aside > :first-child),
  .kg-two--tablet :deep(.kg-two__main > :first-child) { margin-top: 0 !important; }
}
@media (min-width: 1024px) {
  .kg-two, .kg-two--aside-first { flex-direction: row; align-items: flex-start; gap: var(--sp-24); }
  .kg-two__aside {
    width: 344px;
    flex-shrink: 0;
    position: sticky;
    top: calc(var(--window-top, 0px) + var(--sp-8));
    max-height: calc(100vh - var(--window-top, 0px) - var(--sp-16));
    overflow-y: auto;
    overscroll-behavior: contain;
    margin: -8px -12px 0;
    padding: 8px 12px var(--sp-16);
    box-sizing: border-box;
    scrollbar-width: none;
    -ms-overflow-style: none;
  }
  .kg-two__aside::-webkit-scrollbar { display: none; width: 0; height: 0; }
  .kg-two--wide-aside .kg-two__aside { width: 412px; }
  :deep(.kg-two__aside > :first-child),
  :deep(.kg-two__main > :first-child) { margin-top: 0 !important; }
}
@media (min-width: 1280px) {
  .kg-two__aside { width: 368px; }
  .kg-two--wide-aside .kg-two__aside { width: 444px; }
}
</style>
