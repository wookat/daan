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

export const sideAiOps = {
  sideAiKeyForCur() {
    return practiceAiQuestionKey(this.cur, this.idx);
  },

  async ensureSideAiAccess() {
    if (hasAccessCode()) return true;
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
    if (this._sideAiAcs[originKey]) return false;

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
      const allowed = await this.ensureSideAiAccess();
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

    const nextList = prevList.concat([userMsg, aiMsg]);
    this.sideAiThreads = { ...this.sideAiThreads, [originKey]: nextList };

    const ac = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const gen = (this._sideAiGens[originKey] || 0) + 1;
    this._sideAiGens[originKey] = gen;
    if (ac) this._sideAiAcs[originKey] = ac;
    else this._sideAiAcs[originKey] = { abort() {} };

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
          aiMsg.thinkSecs = thinkingSecs(t);
        },
        onDelta: (full) => {
          if (isStale()) return;
          const clean = stripStopTokens(full);
          aiMsg.thinkSecs = 0;
          aiMsg.content = clean;
          aiMsg.html = md(clean);
        },
      });
      if (!isStale()) {
        if (!aiMsg.content && res && res.answer) {
          const clean = stripStopTokens(res.answer);
          aiMsg.content = clean;
          aiMsg.html = md(clean);
        }
        aiMsg.streaming = false;
        aiMsg.thinkSecs = 0;
      }
      return true;
    } catch (e) {
      if (!isStale()) {
        aiMsg.streaming = false;
        aiMsg.thinkSecs = 0;
        if (e && e.name === 'AbortError') {
          if (!aiMsg.content.trim()) {
            const curArr = this.sideAiThreads[originKey] || [];
            this.sideAiThreads = {
              ...this.sideAiThreads,
              [originKey]: curArr.filter((m) => m.id !== aiMsg.id),
            };
          }
        } else {
          aiMsg.error = failBannerText((e && e.message) || '追问失败');
        }
      }
      return false;
    } finally {
      if (this._sideAiAcs && this._sideAiAcs[originKey] === ac) {
        delete this._sideAiAcs[originKey];
      } else if (this._sideAiAcs && !ac) {
        delete this._sideAiAcs[originKey];
      }
    }
  },

  stopSideAi(qkey) {
    const key = qkey || this.sideAiKeyForCur();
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
      list.forEach((m) => {
        if (m && m.streaming) {
          m.streaming = false;
          m.thinkSecs = 0;
        }
      });
    }
  },

  retrySideAi(msgId) {
    const key = this.sideAiKeyForCur();
    const list = Array.isArray(this.sideAiThreads[key]) ? this.sideAiThreads[key] : [];
    const idx = list.findIndex((m) => m && m.id === msgId);
    if (idx < 0) return false;
    const target = list[idx];
    const prev = idx > 0 ? list[idx - 1] : null;
    const query = target.retryQuery || (prev && prev.role === 'user' ? prev.content : '');
    if (!query) return false;
    const dropIds = new Set([target.id]);
    if (prev && prev.role === 'user' && prev.content === query) dropIds.add(prev.id);
    this.sideAiThreads = {
      ...this.sideAiThreads,
      [key]: list.filter((m) => !dropIds.has(m.id)),
    };
    return this.sendSideAi(query, 'retry');
  },

  clearSideAiThread(qkey) {
    const key = qkey || this.sideAiKeyForCur();
    this.stopSideAi(key);
    this._sideAiGens = this._sideAiGens || {};
    this._sideAiGens[key] = (this._sideAiGens[key] || 0) + 1;
    const next = { ...this.sideAiThreads };
    delete next[key];
    this.sideAiThreads = next;
  },

  abortAllSideAiStreams() {
    const acs = this._sideAiAcs || {};
    this._sideAiAcs = {};
    Object.keys(acs).forEach((k) => {
      try {
        acs[k] && acs[k].abort && acs[k].abort();
      } catch (e) {
        /* ignore */
      }
    });
    const threads = this.sideAiThreads || {};
    Object.keys(threads).forEach((k) => {
      const list = threads[k];
      if (!Array.isArray(list)) return;
      list.forEach((m) => {
        if (m && m.streaming) {
          m.streaming = false;
          m.thinkSecs = 0;
        }
      });
    });
  },

  resetSideAi() {
    this._sideAiResetEpoch = (this._sideAiResetEpoch || 0) + 1;
    this.abortAllSideAiStreams();
    this._sideAiGens = {};
    this.sideAiThreads = {};
    this.sideAiDrafts = {};
    this.sideAiOpen = false;
    this.sideAiSelPill = null;
  },
};
