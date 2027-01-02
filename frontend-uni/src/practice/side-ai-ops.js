// 刷题页侧边 AI 问答页面级控制器（practice.vue 混入，桌面侧栏卡与移动抽屉共用同一份状态）

import { streamFollowup, hasAccessCode, fetchAccessInfo, promptAccessCode, trackEvent } from '../api/api.js';
import { failBannerText } from '../api/api-policy.js';
import { thinkingSecs } from '../ask/ask-link.js';
import { md } from '../utils/md.js';
import {
  isPracticeAiRevealed,
  practiceAiQuestionKey,
  buildSideAiContext,
  buildFollowupHistory,
} from './side-ai.js';

let _msgSeq = 1;

function stripStopTokens(s) {
  return String(s || '').replace(/<\|[a-z_]+\|>/gi, '').trimEnd();
}

function pruneStreamingList(list) {
  if (!Array.isArray(list) || !list.length) return list;
  const dropIds = new Set();
  for (let i = 0; i < list.length; i++) {
    const m = list[i];
    if (!m || !m.streaming) continue;
    m.streaming = false;
    m.thinkSecs = 0;
    if (!String(m.content || '').trim()) {
      dropIds.add(m.id);
      const prev = i > 0 ? list[i - 1] : null;
      if (prev && prev.role === 'user' && (!m.retryQuery || prev.content === m.retryQuery)) {
        dropIds.add(prev.id);
      }
    }
  }
  return dropIds.size ? list.filter((m) => !dropIds.has(m.id)) : list;
}

export const sideAiOps = {
  sideAiKeyForCur() {
    return practiceAiQuestionKey(this.cur, this.idx);
  },

  async ensureSideAiAccess() {
    if (hasAccessCode()) return true;
    if (this._sideAiAccessPromise) return this._sideAiAccessPromise;
    this._sideAiAccessPromise = (async () => {
      try {
        const info = await fetchAccessInfo();
        if (!info || !info.required) return true;
      } catch (e) {
        return true;
      }
      const ok = await promptAccessCode();
      if (!ok && typeof uni !== 'undefined' && uni.showToast) {
        uni.showToast({ title: '已取消，输入的内容已保留', icon: 'none' });
      }
      return !!ok;
    })();
    try {
      return await this._sideAiAccessPromise;
    } finally {
      this._sideAiAccessPromise = null;
    }
  },

  updateSideAiDraft(val) {
    const key = this.sideAiKeyForCur();
    this.sideAiDrafts = { ...this.sideAiDrafts, [key]: String(val == null ? '' : val) };
  },

  async sendSideAi(rawQuery, source = 'input') {
    if (this.examMode || this.offline || !this.cur) return false;
    const query = String(rawQuery || '').trim().slice(0, 500);
    if (!query) return false;

    const originQ = this.cur;
    const originKey = this.sideAiKeyForCur();
    this._sideAiAcs = this._sideAiAcs || {};
    this._sideAiGens = this._sideAiGens || {};
    this._sideAiPending = this._sideAiPending || {};
    if (this._sideAiAcs[originKey] || this._sideAiPending[originKey]) return false;

    const resetEpoch = this._sideAiResetEpoch || 0;
    const reveal = isPracticeAiRevealed({
      examMode: this.examMode,
      deferMode: this.deferMode,
      resultSent: this.resultSent,
      beiMode: this.beiMode,
      picked: this.picked,
    });
    const moduleName = typeof this.modName === 'function' ? this.modName(originQ.module) : originQ.module || '';
    const ctx = buildSideAiContext(originQ, {
      reveal,
      picked: this.picked,
      beiMode: this.beiMode,
      moduleName,
    });

    if (!hasAccessCode()) {
      this._sideAiPending[originKey] = true;
      let allowed = false;
      try {
        allowed = await this.ensureSideAiAccess();
      } finally {
        if (this._sideAiPending) delete this._sideAiPending[originKey];
      }
      if (!allowed) return false;
      if ((this._sideAiResetEpoch || 0) !== resetEpoch || this.examMode || this.offline) {
        return false;
      }
      if (this._sideAiAcs[originKey]) return false;
    }

    if (source === 'input' || (this.sideAiDrafts && this.sideAiDrafts[originKey] === query)) {
      this.sideAiDrafts = { ...this.sideAiDrafts, [originKey]: '' };
    }

    const prevList = Array.isArray(this.sideAiThreads[originKey]) ? this.sideAiThreads[originKey] : [];
    const history = buildFollowupHistory(prevList, 6);
    const userMsg = {
      id: ++_msgSeq,
      role: 'user',
      content: query,
    };
    const aiMsg = {
      id: ++_msgSeq,
      role: 'ai',
      content: '',
      html: '',
      streaming: true,
      thinkSecs: 0,
      error: '',
      retryQuery: query,
    };

    this.sideAiThreads = { ...this.sideAiThreads, [originKey]: prevList.concat([userMsg, aiMsg]) };
    // Vue 3 reactive() 下必须通过代理数组回取 liveAi，直接改原始对象不会触发视图更新
    const liveList = this.sideAiThreads[originKey];
    const liveAi = (liveList && liveList[liveList.length - 1]) || aiMsg;

    const ac = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const ctrl = ac || { abort() {} };
    const gen = (this._sideAiGens[originKey] || 0) + 1;
    this._sideAiGens[originKey] = gen;
    this._sideAiAcs[originKey] = ctrl;

    trackEvent('practice_ai_send', originQ.module || '', reveal ? 'revealed' : 'concept');

    const isStale = () =>
      (this._sideAiResetEpoch || 0) !== resetEpoch || (this._sideAiGens && this._sideAiGens[originKey] !== gen);

    try {
      const res = await streamFollowup({
        questionText: ctx.questionText,
        explanation: ctx.explanation,
        history,
        query,
        reveal,
        userAnswer: ctx.userAnswer,
        correctAnswer: ctx.correctAnswer,
        moduleName: ctx.moduleName,
        signal: ac ? ac.signal : undefined,
        onThinking: (t) => {
          if (isStale()) return;
          liveAi.thinkSecs = thinkingSecs(t);
        },
        onDelta: (full) => {
          if (isStale()) return;
          const clean = stripStopTokens(full);
          liveAi.thinkSecs = 0;
          liveAi.content = clean;
          liveAi.html = md(clean);
        },
      });
      if (!isStale()) {
        if (!liveAi.content && res && res.answer) {
          const clean = stripStopTokens(res.answer);
          liveAi.content = clean;
          liveAi.html = md(clean);
        }
        liveAi.streaming = false;
        liveAi.thinkSecs = 0;
      }
      return true;
    } catch (e) {
      if (!isStale()) {
        liveAi.streaming = false;
        liveAi.thinkSecs = 0;
        if (e && e.name === 'AbortError') {
          if (!String(liveAi.content || '').trim()) {
            const curArr = this.sideAiThreads[originKey] || [];
            this.sideAiThreads = {
              ...this.sideAiThreads,
              [originKey]: curArr.filter((m) => m.id !== liveAi.id && m.id !== userMsg.id),
            };
          }
        } else {
          liveAi.error = failBannerText((e && e.message) || '追问失败');
        }
      }
      return false;
    } finally {
      if (this._sideAiAcs && this._sideAiAcs[originKey] === ctrl) {
        delete this._sideAiAcs[originKey];
      }
    }
  },

  stopSideAi(qkey) {
    const key = qkey || this.sideAiKeyForCur();
    this._sideAiGens = this._sideAiGens || {};
    this._sideAiGens[key] = (this._sideAiGens[key] || 0) + 1;
    const ac = this._sideAiAcs && this._sideAiAcs[key];
    if (ac) {
      delete this._sideAiAcs[key];
      try {
        ac.abort();
      } catch (e) {
        /* ignore */
      }
    }
    const list = this.sideAiThreads && this.sideAiThreads[key];
    if (Array.isArray(list)) {
      const pruned = pruneStreamingList(list);
      if (pruned !== list) {
        this.sideAiThreads = { ...this.sideAiThreads, [key]: pruned };
      }
    }
  },

  async retrySideAi(msgId) {
    if (this.examMode || this.offline || !this.cur) return false;
    const key = this.sideAiKeyForCur();
    if ((this._sideAiAcs && this._sideAiAcs[key]) || (this._sideAiPending && this._sideAiPending[key])) return false;

    const list = Array.isArray(this.sideAiThreads[key]) ? this.sideAiThreads[key] : [];
    const idx = list.findIndex((m) => m && m.id === msgId);
    if (idx < 0) return false;
    const target = list[idx];
    const prev = idx > 0 ? list[idx - 1] : null;
    const query = target.retryQuery || (prev && prev.role === 'user' ? prev.content : '');
    if (!query) return false;

    const resetEpoch = this._sideAiResetEpoch || 0;
    this._sideAiPending = this._sideAiPending || {};
    this._sideAiPending[key] = true;
    try {
      if (!hasAccessCode()) {
        const allowed = await this.ensureSideAiAccess();
        if (!allowed) return false;
        if ((this._sideAiResetEpoch || 0) !== resetEpoch || this.examMode || this.offline || !this.cur) {
          return false;
        }
        if (this.sideAiKeyForCur() !== key || (this._sideAiAcs && this._sideAiAcs[key])) return false;
      }
    } finally {
      if (this._sideAiPending) delete this._sideAiPending[key];
    }

    const latest = Array.isArray(this.sideAiThreads[key]) ? this.sideAiThreads[key] : [];
    const dropIds = new Set([target.id]);
    if (prev && prev.role === 'user' && prev.content === query) dropIds.add(prev.id);
    this.sideAiThreads = {
      ...this.sideAiThreads,
      [key]: latest.filter((m) => !dropIds.has(m.id)),
    };
    return this.sendSideAi(query, 'retry');
  },

  clearSideAiThread(qkey) {
    const key = qkey || this.sideAiKeyForCur();
    this.stopSideAi(key);
    const next = { ...this.sideAiThreads };
    delete next[key];
    this.sideAiThreads = next;
  },

  abortAllSideAiStreams() {
    const acs = this._sideAiAcs || {};
    this._sideAiAcs = {};
    this._sideAiGens = this._sideAiGens || {};
    Object.keys(acs).forEach((k) => {
      this._sideAiGens[k] = (this._sideAiGens[k] || 0) + 1;
      try {
        acs[k] && acs[k].abort && acs[k].abort();
      } catch (e) {
        /* ignore */
      }
    });
    const threads = this.sideAiThreads || {};
    let changed = false;
    const nextThreads = { ...threads };
    Object.keys(threads).forEach((k) => {
      const list = threads[k];
      if (!Array.isArray(list)) return;
      const pruned = pruneStreamingList(list);
      if (pruned !== list) {
        nextThreads[k] = pruned;
        changed = true;
      }
    });
    if (changed) this.sideAiThreads = nextThreads;
  },

  resetSideAi() {
    this._sideAiResetEpoch = (this._sideAiResetEpoch || 0) + 1;
    this.abortAllSideAiStreams();
    this._sideAiGens = {};
    this._sideAiPending = {};
    this.sideAiThreads = {};
    this.sideAiDrafts = {};
    this.sideAiOpen = false;
    this.sideAiSelPill = null;
  },
};
