<template>
  <kg-sheet class="kg-shortcut-sheet" :model-value="modelValue" title="自定义快捷键" @update:model-value="$emit('update:modelValue', $event)">
    <text class="ks-sec">快捷预设</text>
    <view class="ks-presets">
      <view
        v-for="p in presets"
        :key="p.id"
        class="ks-preset"
        :class="{ on: activePreset === p.id }"
        role="button"
        :aria-pressed="activePreset === p.id ? 'true' : 'false'"
        @click="applyPreset(p.id)"
      >
        <text class="ks-pt">{{ p.label }}</text>
        <text class="ks-pd">{{ p.desc }}</text>
      </view>
    </view>

    <text class="ks-sec">逐项绑定（点右侧按键后按键盘录入）</text>
    <view class="ks-list">
      <view v-for="act in actions" :key="act.key" class="ks-row">
        <text class="ks-lb">{{ act.label }}</text>
        <view
          class="ks-key"
          :class="{ rec: recording === act.key }"
          role="button"
          tabindex="0"
          :aria-label="act.label + ' 快捷键：' + keyLabel(localMap[act.key]) + '，点击修改'"
          @click="startRecord(act.key)"
          @keydown.enter.prevent="startRecord(act.key)"
        >
          <text class="ks-key-t num">{{ recording === act.key ? '请按键…' : keyLabel(localMap[act.key]) }}</text>
        </view>
      </view>
    </view>
    <text v-if="tip" class="ks-tip" role="status">{{ tip }}</text>

    <template #footer>
      <view class="ks-foot">
        <kg-button variant="ghost" size="md" @click="resetDefault">恢复默认</kg-button>
        <kg-button variant="primary" size="md" @click="close">完成</kg-button>
      </view>
    </template>
  </kg-sheet>
</template>

<script>
import {
  SHORTCUT_ACTIONS,
  SHORTCUT_PRESETS,
  bindShortcutKey,
  detectPreset,
  formatKeyLabel,
  normalizeShortcutMap,
  saveShortcuts,
} from '../../services/shortcuts.js';

/** KgShortcutSheet：H5 物理键盘自定义快捷键设置面板（支持一键左手模式与单键录制交换）。 */
export default {
  name: 'KgShortcutSheet',
  props: {
    modelValue: { type: Boolean, default: false },
    shortcuts: { type: Object, required: true },
  },
  emits: ['update:modelValue', 'change'],
  data() {
    return {
      actions: SHORTCUT_ACTIONS,
      presets: Object.values(SHORTCUT_PRESETS),
      localMap: normalizeShortcutMap(this.shortcuts),
      recording: '',
      tip: '',
    };
  },
  computed: {
    activePreset() {
      return detectPreset(this.localMap);
    },
  },
  watch: {
    shortcuts: {
      deep: true,
      handler(v) {
        this.localMap = normalizeShortcutMap(v);
      },
    },
    modelValue(open) {
      if (open) {
        this.localMap = normalizeShortcutMap(this.shortcuts);
        this.recording = '';
        this.tip = '';
      } else {
        this.stopRecord();
      }
    },
  },
  beforeUnmount() {
    this.stopRecord();
  },
  methods: {
    keyLabel: formatKeyLabel,
    applyPreset(id) {
      this.stopRecord();
      const preset = SHORTCUT_PRESETS[id];
      if (!preset) return;
      this.localMap = saveShortcuts(preset.map);
      this.tip = `已切换「${preset.label}」预设`;
      this.$emit('change', { ...this.localMap });
    },
    resetDefault() {
      this.applyPreset('default');
    },
    startRecord(action) {
      if (this.recording === action) {
        this.stopRecord();
        return;
      }
      this.stopRecord();
      this.recording = action;
      this.tip = '请直接按下想绑定的键盘按键（Esc 取消）';
      // #ifdef H5
      if (typeof window !== 'undefined') {
        this._recHandler = (e) => {
          if (e.metaKey || e.ctrlKey || e.altKey) return;
          e.preventDefault();
          e.stopPropagation();
          if (e.key === 'Escape') {
            this.stopRecord();
            this.tip = '已取消录入';
            return;
          }
          const res = bindShortcutKey(this.localMap, this.recording, e.key);
          if (!res.ok) {
            this.tip = '该按键为系统保留键，请换一个按键';
            return;
          }
          this.localMap = saveShortcuts(res.map);
          const swapAct = res.swappedWith && SHORTCUT_ACTIONS.find((a) => a.key === res.swappedWith);
          this.tip = swapAct
            ? `已绑定为 ${formatKeyLabel(res.map[this.recording])}（与「${swapAct.label}」互换）`
            : `已绑定为 ${formatKeyLabel(res.map[this.recording])}`;
          this.$emit('change', { ...this.localMap });
          this.stopRecord();
        };
        window.addEventListener('keydown', this._recHandler, true);
      }
      // #endif
    },
    stopRecord() {
      this.recording = '';
      // #ifdef H5
      if (typeof window !== 'undefined' && this._recHandler) {
        window.removeEventListener('keydown', this._recHandler, true);
        this._recHandler = null;
      }
      // #endif
    },
    close() {
      this.stopRecord();
      this.$emit('update:modelValue', false);
    },
  },
};
</script>

<style scoped>
.ks-sec { display: block; font-size: var(--fs-caption); font-weight: 600; color: var(--ink-3); margin: var(--sp-12) 0 var(--sp-8); }
.ks-sec:first-child { margin-top: 0; }
.ks-presets { display: grid; grid-template-columns: repeat(3, 1fr); gap: var(--sp-8); }
.ks-preset { display: flex; flex-direction: column; gap: var(--sp-4); padding: var(--sp-8) var(--sp-12); border: 1px solid var(--line); border-radius: var(--r-sm); background: var(--card); cursor: pointer; transition: border-color var(--dur-fast) var(--ease-standard), background-color var(--dur-fast) var(--ease-standard); }
.ks-preset.on { border-color: var(--brand); background: var(--brand-soft); }
.ks-pt { font-size: var(--fs-sub); font-weight: 600; color: var(--ink); }
.ks-preset.on .ks-pt { color: var(--brand-text); }
.ks-pd { font-size: var(--fs-caption); color: var(--ink-3); line-height: var(--lh-sub); }
.ks-list { display: flex; flex-direction: column; }
.ks-row { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-12); min-height: 44px; padding: var(--sp-4) 0; border-bottom: 1px solid var(--line); }
.ks-row:last-child { border-bottom: none; }
.ks-lb { font-size: var(--fs-sub); color: var(--ink); }
.ks-key { min-width: 72px; min-height: 32px; padding: 0 var(--sp-12); border-radius: var(--r-xs); border: 1px solid var(--line-strong); background: var(--fill); display: inline-flex; align-items: center; justify-content: center; cursor: pointer; transition: border-color var(--dur-fast) var(--ease-standard), background-color var(--dur-fast) var(--ease-standard); }
.ks-key.rec { border-color: var(--brand); background: var(--brand-soft); }
.ks-key-t { font-size: var(--fs-sub); font-weight: 600; color: var(--ink); }
.ks-key.rec .ks-key-t { color: var(--brand-text); }
.ks-tip { display: block; margin-top: var(--sp-8); font-size: var(--fs-caption); color: var(--brand-text); }
.ks-foot { display: flex; justify-content: space-between; align-items: center; gap: var(--sp-12); }
</style>
