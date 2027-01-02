<template>
  <view :class="rootClass">
    <view class="sai-hd">
      <view class="sai-hl">
        <l-icon v-if="variant === 'card'" name="sparkles" :size="16" tone="brand" />
        <text v-if="variant === 'card'" class="sai-t">AI 助教</text>
        <kg-tag :tone="revealed ? 'ok' : 'info'">{{ revealed ? '结合解析追问' : '审题不剧透' }}</kg-tag>
      </view>
      <kg-button v-if="messages.length" variant="text" size="sm" @click="$emit('clear')">清空</kg-button>
    </view>

    <kg-banner
      v-if="offline"
      class="sai-banner"
      tone="warn"
      icon="plane"
      text="离线题包模式暂不支持 AI 问答，联网后可用"
      :closable="false"
    />

    <text v-if="!revealed && hasImages && !offline" class="sai-img-note">本题含配图，侧栏仅读文字，暂不识图；可问概念或作答后看解析追问</text>

    <view ref="listRef" class="sai-list" :class="{ 'is-empty': !messages.length }">
      <view v-if="!messages.length" class="sai-empty">
        <text class="sai-tip">{{ emptyTip }}</text>
        <view class="sai-chips">
          <view
            v-for="p in quickPrompts"
            :key="p"
            class="sai-chip"
            :class="{ dis: offline || isStreaming }"
            role="button"
            :aria-disabled="offline || isStreaming ? 'true' : 'false'"
            @click="tapQuick(p)"
          >
            <text class="sai-chip-t">{{ p }}</text>
            <l-icon name="chevron-right" :size="14" tone="faint" />
          </view>
        </view>
      </view>

      <template v-else>
        <view v-for="m in messages" :key="m.id" class="sai-msg" :class="m.role === 'user' ? 'is-user' : 'is-ai'">
          <view v-if="m.role === 'user'" class="sai-bub sai-bub--user">
            <text class="sai-ut q-text">{{ m.content }}</text>
          </view>
          <view v-else class="sai-bub sai-bub--ai">
            <rich-text v-if="m.html" class="sai-md q-text" :nodes="m.html" />
            <text v-else-if="m.streaming" class="sai-spin">{{ m.thinkSecs ? thinkingText(m.thinkSecs) : '思考中…' }}</text>
            <text v-if="m.streaming && m.html" class="sai-stream-dot">生成中…</text>
            <view v-if="m.error" class="sai-err-box">
              <text class="sai-err">{{ m.error }}</text>
              <kg-button variant="ghost" size="sm" :disabled="offline || isStreaming" @click="$emit('retry', m.id)">重试</kg-button>
            </view>
          </view>
        </view>
      </template>
    </view>

    <view class="sai-foot">
      <view ref="compRef" class="sai-comp kg-input" :class="{ dis: offline }">
        <textarea
          :key="taKey"
          class="sai-inp"
          :value="draft"
          :placeholder="inputPlaceholder"
          placeholder-style="color: var(--ink-4)"
          :disabled="offline || isStreaming"
          :maxlength="500"
          :auto-height="true"
          :adjust-position="false"
          confirm-type="send"
          @input="onInput"
        />
        <view
          v-if="isStreaming"
          class="sai-send is-stop"
          role="button"
          aria-label="停止生成"
          @click="$emit('stop')"
        >
          <l-icon name="x" :size="16" tone="bad-strong" />
        </view>
        <view
          v-else
          class="sai-send"
          :class="{ dis: offline || !canSend }"
          role="button"
          aria-label="发送提问"
          :aria-disabled="offline || !canSend ? 'true' : 'false'"
          @click="submitInput"
        >
          <l-icon name="send" :size="16" :tone="offline || !canSend ? 'muted' : 'on-brand'" />
        </view>
      </view>
      <view
        v-if="revealed && canDeepExplain && !offline"
        class="sai-deep"
        role="button"
        @click="$emit('deep-explain')"
      >
        <text class="sai-deep-t">需要完整花生十三分步拆解？去详解 ›</text>
      </view>
    </view>
  </view>
</template>

<script>
import { thinkingLabel } from '../../ask/ask-link.js';
import { hasQuestionVisuals, sideAiQuickPrompts, sideAiPlaceholder } from '../../practice/side-ai.js';

export default {
  name: 'PracticeSideAi',
  props: {
    variant: {
      type: String,
      default: 'card',
      validator: (v) => v === 'card' || v === 'sheet',
    },
    question: { type: Object, default: null },
    questionKey: { type: String, default: '' },
    moduleName: { type: String, default: '' },
    revealed: Boolean,
    picked: { type: String, default: '' },
    beiMode: Boolean,
    offline: Boolean,
    messages: { type: Array, default: () => [] },
    draft: { type: String, default: '' },
    canDeepExplain: Boolean,
  },
  emits: ['update:draft', 'send', 'stop', 'retry', 'clear', 'deep-explain'],
  data() {
    return {
      taKey: 0,
    };
  },
  computed: {
    rootClass() {
      return this.variant === 'card' ? 'sai sai--card' : 'sai sai--sheet';
    },
    hasImages() {
      return hasQuestionVisuals(this.question);
    },
    isStreaming() {
      return this.messages.some((m) => m && m.streaming);
    },
    canSend() {
      return !this.offline && !this.isStreaming && !!String(this.draft || '').trim();
    },
    quickPrompts() {
      return sideAiQuickPrompts({
        reveal: this.revealed,
        picked: this.picked,
        answer: (this.question && this.question.answer) || '',
        beiMode: this.beiMode,
        hasImages: this.hasImages,
      });
    },
    emptyTip() {
      if (this.revealed) return '解析没看懂或对选项有疑问？随时就地追问';
      if (this.variant === 'card') return '选中题干词语或直接问不懂的概念，绝不剧透答案';
      return '读题遇到生僻概念？直接提问，绝不剧透答案';
    },
    inputPlaceholder() {
      return sideAiPlaceholder({
        revealed: this.revealed,
        offline: this.offline,
        module: (this.question && this.question.module) || '',
      });
    },
    scrollSignature() {
      const len = this.messages.length;
      const last = len ? this.messages[len - 1] : null;
      return `${this.questionKey}:${len}:${last ? (last.content || '').length + ':' + (last.error ? 1 : 0) : 0}`;
    },
  },
  watch: {
    scrollSignature() {
      this.$nextTick(() => this.scrollToBottom());
    },
    inputPlaceholder() {
      this.$nextTick(() => this.syncTextareaAria());
    },
  },
  mounted() {
    this.$nextTick(() => {
      this.scrollToBottom();
      this.syncTextareaAria();
    });
    // #ifdef H5
    this.bindNativeKeydown();
    // #endif
  },
  beforeUnmount() {
    // #ifdef H5
    this.unbindNativeKeydown();
    // #endif
  },
  methods: {
    // #ifdef H5
    nativeTextarea() {
      const r = this.$refs.compRef;
      const el = (r && r.$el) || r;
      return el && el.querySelector ? el.querySelector('textarea') : null;
    },
    syncTextareaAria() {
      // #ifdef H5
      const ta = this.nativeTextarea();
      if (ta && this.inputPlaceholder) ta.setAttribute('aria-label', this.inputPlaceholder);
      // #endif
    },
    bindNativeKeydown() {
      const r = this.$refs.compRef;
      const el = (r && r.$el) || r;
      if (!el || !el.addEventListener || this._nativeHost === el) return;
      this.unbindNativeKeydown();
      this._nativeHost = el;
      this._nativeKd = (e) => {
        if (!e || !e.target || e.target.tagName !== 'TEXTAREA') return;
        this.onKeydown(e);
      };
      this._nativeMd = (e) => {
        if (this.offline || this.isStreaming) return;
        if (!e || !e.target || e.target.tagName === 'TEXTAREA') return;
        if (e.target.closest && e.target.closest('.sai-send')) return;
        const ta = this.nativeTextarea();
        if (ta && typeof ta.focus === 'function') {
          e.preventDefault();
          ta.focus();
        }
      };
      el.addEventListener('keydown', this._nativeKd, true);
      el.addEventListener('mousedown', this._nativeMd);
    },
    unbindNativeKeydown() {
      if (this._nativeHost && this._nativeKd) {
        this._nativeHost.removeEventListener('keydown', this._nativeKd, true);
      }
      if (this._nativeHost && this._nativeMd) {
        this._nativeHost.removeEventListener('mousedown', this._nativeMd);
      }
      this._nativeHost = null;
      this._nativeKd = null;
      this._nativeMd = null;
    },
    // #endif
    thinkingText(secs) {
      return thinkingLabel(secs);
    },
    onInput(e) {
      if (this.isStreaming || (this._justSubmittedAt && Date.now() - this._justSubmittedAt < 250)) {
        return;
      }
      const v = e && e.detail && typeof e.detail.value === 'string'
        ? e.detail.value
        : e && e.target && typeof e.target.value === 'string'
        ? e.target.value
        : '';
      this.$emit('update:draft', v);
    },
    onKeydown(e) {
      if (!e || e.key !== 'Enter') return;
      if (e.isComposing || e.keyCode === 229 || e.shiftKey) return;
      if (typeof e.preventDefault === 'function') e.preventDefault();
      const liveVal = e.target && typeof e.target.value === 'string' ? e.target.value : this.draft;
      this.submitInput(liveVal, e.target);
    },
    submitInput(overrideText, nativeEl) {
      if (this.offline || this.isStreaming) return;
      let raw = overrideText != null ? overrideText : this.draft;
      // #ifdef H5
      const ta = nativeEl || (this.nativeTextarea && this.nativeTextarea());
      if (overrideText == null && ta && typeof ta.value === 'string' && ta.value.trim()) {
        raw = ta.value;
      }
      // #endif
      const q = String(raw || '').trim();
      if (!q) return;
      this._justSubmittedAt = Date.now();
      this.$emit('update:draft', '');
      this.taKey++;
      // #ifdef H5
      if (ta && typeof ta.value === 'string') ta.value = '';
      this.$nextTick(() => this.syncTextareaAria());
      // #endif
      this.$emit('send', q, 'input');
    },
    tapQuick(prompt) {
      if (this.offline || this.isStreaming || !prompt) return;
      this.$emit('send', prompt, 'quick');
    },
    scrollToBottom() {
      // #ifdef H5
      const r = this.$refs.listRef;
      const el = (r && r.$el) || r;
      if (el && typeof el.scrollTop === 'number') {
        el.scrollTop = el.scrollHeight;
      }
      // #endif
    },
  },
};
</script>

<style scoped>
.sai { display: flex; flex-direction: column; min-width: 0; }
.sai--sheet { height: 58vh; max-height: 520px; min-height: 320px; }
.sai-hd { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); margin-bottom: var(--sp-8); }
.sai-hl { display: flex; align-items: center; gap: var(--sp-8); min-width: 0; flex-wrap: wrap; }
.sai-t { font-size: var(--fs-h3); font-weight: 600; color: var(--ink); }
.sai-banner { margin-bottom: var(--sp-8); }
.sai-img-note { display: block; font-size: var(--fs-caption); color: var(--ink-3); line-height: 1.5; margin-bottom: var(--sp-8); }

.sai-list {
  display: flex; flex-direction: column; gap: var(--sp-8);
  overflow-y: auto; overscroll-behavior: contain;
  padding: var(--sp-4) 0;
}
.sai--card .sai-list { min-height: 120px; max-height: 320px; }
.sai--sheet .sai-list { flex: 1; min-height: 0; }

.sai-empty { display: flex; flex-direction: column; gap: var(--sp-8); }
.sai-tip { font-size: var(--fs-caption); color: var(--ink-3); line-height: 1.5; }
.sai-chips { display: flex; flex-direction: column; gap: var(--sp-8); }
.sai-chip {
  display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8);
  box-sizing: border-box; min-height: 36px; padding: var(--sp-8) var(--sp-12);
  border-radius: var(--r-sm); background: var(--card); border: 1px solid var(--line);
  transition: background-color var(--dur-fast) var(--ease-standard), border-color var(--dur-fast) var(--ease-standard), transform var(--dur-fast) var(--ease-spring-snappy);
}
.sai-chip:active:not(.dis) { transform: scale(0.985); }
.sai-chip.dis { opacity: 0.45; pointer-events: none; }
.sai-chip-t { flex: 1; min-width: 0; font-size: var(--fs-sub); color: var(--ink-2); line-height: 1.4; }

.sai-msg { display: flex; width: 100%; }
.sai-msg.is-user { justify-content: flex-end; }
.sai-msg.is-ai { justify-content: flex-start; }
.sai-bub {
  max-width: 92%; padding: var(--sp-8) var(--sp-12); box-sizing: border-box;
  font-size: var(--fs-sub); line-height: 1.6;
}
.sai-bub--user {
  background: var(--brand-soft); color: var(--brand-text);
  border-radius: var(--r-md) var(--r-md) var(--r-xs) var(--r-md);
}
.sai-bub--ai {
  width: 100%; max-width: 100%;
  background: var(--fill); color: var(--ink);
  border-radius: var(--r-md) var(--r-md) var(--r-md) var(--r-xs);
}
.sai-ut { font-size: var(--fs-sub); color: var(--brand-text); white-space: pre-wrap; }
.sai-md { display: block; font-size: var(--fs-sub); color: var(--ink); line-height: 1.6; }
.sai-md :deep(p),
.sai-md :deep(li) { font-size: var(--fs-sub) !important; line-height: 1.65 !important; }
.sai-md :deep(b),
.sai-md :deep(strong) { color: var(--ink) !important; font-weight: 600; }
.sai-md :deep(ul),
.sai-md :deep(ol) { margin: var(--sp-4) 0; padding-left: var(--sp-16) !important; }
.sai-md :deep(p:first-child),
.sai-md :deep(ul:first-child),
.sai-md :deep(ol:first-child) { margin-top: 0 !important; }
.sai-md :deep(p:last-child),
.sai-md :deep(ul:last-child),
.sai-md :deep(ol:last-child) { margin-bottom: 0 !important; }
.sai-spin { display: block; font-size: var(--fs-caption); color: var(--ink-3); }
.sai-stream-dot { display: block; margin-top: var(--sp-4); font-size: var(--fs-caption); color: var(--ink-3); }
.sai-err-box { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); margin-top: var(--sp-4); }
.sai-err { flex: 1; min-width: 0; font-size: var(--fs-caption); color: var(--bad-strong); line-height: 1.5; }

.sai-foot { margin-top: var(--sp-8); padding-top: var(--sp-8); border-top: 1px solid var(--line); }
.sai-comp {
  display: flex; align-items: center; gap: var(--sp-8);
  padding: 6px var(--sp-8) 6px var(--sp-12); border-radius: var(--r-md);
  background: var(--fill); border: 1px solid var(--line);
  transition: background-color var(--dur-fast) var(--ease-standard), border-color var(--dur-fast) var(--ease-standard);
}
.sai-comp:focus-within { background: var(--card); border-color: var(--brand); }
.sai-comp.dis { opacity: 0.6; }
.sai-inp {
  flex: 1; min-width: 0; min-height: 24px; max-height: 84px;
  font-size: var(--fs-sub); line-height: 24px; color: var(--ink);
  caret-color: var(--brand); background: transparent; overflow-y: auto;
}
.sai-send {
  width: 36px; height: 36px; flex-shrink: 0; border-radius: var(--r-full);
  display: flex; align-items: center; justify-content: center;
  background: var(--brand);
  transition: opacity var(--dur-fast) var(--ease-standard), transform var(--dur-fast) var(--ease-spring-snappy);
}
.sai-send:active:not(.dis) { transform: scale(0.92); }
.sai-send.dis { background: var(--line); pointer-events: none; }
.sai-send.is-stop { background: var(--bad-soft); }

.sai-deep { display: flex; justify-content: center; padding-top: var(--sp-8); }
.sai-deep-t { font-size: var(--fs-caption); color: var(--brand-text); }

/* #ifdef H5 */
.sai-chip, .sai-send, .sai-deep { cursor: pointer; }
.sai-comp:not(.dis) { cursor: text; }
@media (hover: hover) and (pointer: fine) {
  .sai-chip:hover:not(.dis) { background: var(--brand-soft); border-color: var(--brand-soft-2); }
  .sai-chip:hover:not(.dis) .sai-chip-t { color: var(--brand-text); }
  .sai-deep:hover .sai-deep-t { text-decoration: underline; }
}
/* #endif */
</style>
