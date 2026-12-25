// 做题统计、徽章打卡检测、分享成绩、题目纠错与追问跳转（practice.vue 抽离，方法 this 仍指组件实例）

import { request, anonUid, fetchCheckinBadges, trackEvent } from '../api/api.js';
import { toastOk, toastErrFrom } from '../utils/toast.js';
import { dayKey } from '../home/checkin.js';
import { dailySetShareTail, percentileShareTail } from '../exam/exam-copy.js';
import { paperShareText } from '../exam/paper-continue.js';
import { askPrefill, askAnswerLetter } from '../ask/ask-prefill.js';
import { askQid } from '../ask/ask-link.js';

export const feedbackOps = {
    recordStat(module, correct, submodule) {
      const s = this.pstats;
      if (!s.byModule[module]) s.byModule[module] = { done: 0, correct: 0 };
      s.byModule[module].done++;
      if (correct) s.byModule[module].correct++;
      if (submodule) {
        if (!s.bySub) s.bySub = {};
        const key = module + '|' + submodule;
        if (!s.bySub[key]) s.bySub[key] = { done: 0, correct: 0 };
        s.bySub[key].done++;
        if (correct) s.bySub[key].correct++;
      }
      const day = dayKey();
      s.days[day] = (s.days[day] || 0) + 1;
      if (!s.daysCorrect) s.daysCorrect = {};
      if (correct) s.daysCorrect[day] = (s.daysCorrect[day] || 0) + 1;
      uni.setStorageSync('pstats', s);
      this.checkBadgeMilestone();
    },
    async checkBadgeMilestone() {
      // 本地连击只做「疑似达标」预检；解锁与展示以服务端 /api/checkin/badges 的 streak 为准
      const MILESTONES = [3, 7, 14, 30, 60, 100];
      const days = this.pstats.days || {};
      let localStreak = 0;
      const d = new Date();
      while (days[dayKey(d)]) {
        localStreak++;
        d.setDate(d.getDate() - 1);
      }
      const seen = Number(uni.getStorageSync('badgeSeenMax') || 0);
      if (!MILESTONES.some((m) => localStreak >= m && m > seen) || this._badgeChecking) return;
      this._badgeChecking = true;
      try {
        const b = await fetchCheckinBadges();
        const srvStreak = b.streak || 0;
        const hit = MILESTONES.filter(
          (m) => srvStreak >= m && m > seen && (b.badges || []).some((x) => x.days === m && x.unlocked)
        ).pop();
        if (hit) {
          uni.setStorageSync('badgeSeenMax', hit);
          trackEvent('badge_unlock', 'badge', String(hit));
          this.unlockedBadge = { days: hit, streak: srvStreak };
          toastOk(`解锁 ${hit} 天连续打卡徽章`);
        }
      } catch (e) { /* 非关键路径 */ }
      this._badgeChecking = false;
    },
    shareResult() {
      if (this._dailyDoneDate && (this.dailyStats || this.dailyErr)) {
        const ds = this.dailyStats || {};
        let txt = '我完成了答岸 ' + this._dailyDoneDate + ' 每日一练（全站同题 ' + this.items.length + ' 题），答对 ' + this.right + ' 题';
        txt += dailySetShareTail(ds);
        if (ds.streak >= 2) txt += '，已连续参与 ' + ds.streak + ' 天';
        txt += '！同题挑战我：https://kaogong.zalize.com/app/#/pages/practice/practice?daily=1&src=share';
        trackEvent('share_result_copy', 'practice', 'daily');
        uni.setClipboardData({
          data: txt,
          success: () => uni.showToast({ title: '成绩已复制，去粘贴给考友吧', icon: 'none', duration: 1600 }),
        });
        return;
      }
      const pct = Math.round((this.right / this.items.length) * 100);
      const paperBase = paperShareText(this._ptitle, this.items.length, pct);
      let txt =
        paperBase ||
        '我在答岸刷了 ' + this.items.length + ' 道' + (this.lastModule ? this.modName(this.lastModule) : '行测') + '题，正确率 ' + pct + '%';
      if (this.bestStreak >= 3) txt += '，最高连对 ' + this.bestStreak + ' 题';
      txt += percentileShareTail(this.percentile);
      txt += paperBase ? '！也来练这套卷：https://kaogong.zalize.com/app/#/pkgA/exam/list' : '！一起来刷：https://kaogong.zalize.com';
      trackEvent('share_result_copy', 'practice', paperBase ? 'paper' : this.lastModule || null);
      uni.setClipboardData({
        data: txt,
        success: () => uni.showToast({ title: '成绩已复制，去粘贴给考友吧', icon: 'none', duration: 1600 }),
      });
    },
    reportQuestion() {
      const q = this.cur;
      if (!q || !q.id) return;
      this.reportType = '';
      this.reportDetail = '';
      this.reportOpen = true;
    },
    async submitReport() {
      const q = this.cur;
      if (!q || !this.reportType || this.reportBusy) return;
      this.reportBusy = true;
      try {
        await request('/api/question_report', {
          method: 'POST',
          data: { question_id: q.id, uid: anonUid(), type: this.reportType, detail: this.reportDetail.slice(0, 500) },
        });
        q._reported = true;
        this.reportOpen = false;
        toastOk('感谢反馈，我们会尽快核查');
      } catch (e) {
        toastErrFrom(e, '提交纠错失败，请稍后重试');
      } finally {
        this.reportBusy = false;
      }
    },
    openSeenAsk() {
      if (!this.curAskSeen) return;
      if (this.curAskSeen.sid > 0) uni.setStorageSync('askOpenSid', this.curAskSeen.sid);
      uni.switchTab({ url: '/pages/ask/ask' });
    },
    deepExplain() {
      const q = this.cur;
      const text = askPrefill(q.question, q.options);
      if (!text) return;
      uni.setStorageSync('redoQuestion', text);
      const qid = q._sz ? 0 : askQid(q.id);
      if (qid) uni.setStorageSync('redoQid', qid);
      else uni.removeStorageSync('redoQid');
      const ans = askAnswerLetter(this.picked);
      if (ans) uni.setStorageSync('redoAnswer', ans);
      else uni.removeStorageSync('redoAnswer');
      trackEvent('practice_ask_click', q.module || '', q._sz ? 'sz' : String(qid || ''));
      uni.switchTab({ url: '/pages/ask/ask' });
    },
};
