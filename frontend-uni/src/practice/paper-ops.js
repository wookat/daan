// 按卷练习、计时交卷、整组作答统一判分与错题入库（practice.vue 抽离，方法 this 仍指组件实例）

import { request, anonUid } from '../api/api.js';
import { humanErrorText, toastInfo } from '../utils/toast.js';
import { enqueueMistake, saveUidPStats } from '../services/offline.js';
import { paperContinuePlan, paperQuery, paperWrongPlan, paperWrongLaunch } from '../exam/paper-continue.js';
import { normAnswerLetters } from '../review/review-opts.js';

function isPickRight(picked, answer) {
  if (!picked) return false;
  const p = normAnswerLetters(picked);
  const a = normAnswerLetters(answer);
  return a ? p === a : picked === answer;
}

export const paperOps = {
    async startPaper(p, untimed = false, wantWrong = false) {
      if (this._starting) return;
      this._starting = true;
      if (this.beiMode) {
        this.beiMode = false;
        uni.setStorageSync('beiMode', '');
      }
      uni.showLoading({ title: '加载试卷…', mask: true });
      try {
        const d = await request('/api/paper_questions?' + paperQuery(p, untimed, anonUid()));
        uni.hideLoading();
        let items = d.items || [];
        let wrongOnly = false;
        if (items.length < 20) {
          uni.showToast({ title: '试卷题目不足，换一张试试', icon: 'none' });
          return;
        }
        const direct = untimed ? paperWrongLaunch(items, wantWrong) : null;
        if (direct) {
          items = direct;
          wrongOnly = true;
        } else if (untimed) {
          const plan = paperContinuePlan(items);
          if (plan.doneN > 0 && plan.remaining.length === 0) {
            const wrong = paperWrongPlan(items);
            if (wrong.length) {
              const pick = await new Promise((resolve) => uni.showActionSheet({
                title: `本卷 ${items.length} 题已全部练过，上次答错 ${wrong.length} 题`,
                itemList: [`只练错题（${wrong.length} 题）`, '重新练一遍'],
                success: (r) => resolve(r.tapIndex),
                fail: () => resolve(-1),
              }));
              if (pick !== 0 && pick !== 1) return;
              if (pick === 0) {
                items = wrong;
                wrongOnly = true;
              }
            } else {
              const again = await new Promise((resolve) => uni.showModal({
                title: '本卷已练完',
                content: `本卷 ${items.length} 题已全部练过，重新练一遍？`,
                confirmText: '重新练', cancelText: '不用了',
                success: (r) => resolve(!!r.confirm),
                fail: () => resolve(false),
              }));
              if (!again) return;
            }
          }
          if (plan.doneN > 0 && plan.remaining.length > 0) {
            const cont = await new Promise((resolve) => uni.showModal({
              title: '继续上次进度？',
              content: `本卷已练过 ${plan.doneN} 题，只练剩下的 ${plan.remaining.length} 题？`,
              confirmText: '只练剩余', cancelText: '从头练',
              success: (r) => resolve(!!r.confirm),
              fail: () => resolve(false),
            }));
            if (cont) items = plan.remaining;
          }
        }
        this._source = untimed ? (p.source || null) : null;
        this._ptitle = untimed ? (p.title || null) : null;
        this._reinforce = null;
        this.items = items;
        this.idx = 0;
        this.picked = '';
        this.multiSel = [];
        this.right = 0;
        this.streak = 0;
        this.bestStreak = 0;
        this.autoSaved = false;
        this.resultSent = false;
        this.percentile = null;
        this.lastModule = null;
        this.lastSubmodule = null;
        this.session = true;
        if (untimed) {
          this.examMode = false;
          if (this.examTimer) clearInterval(this.examTimer);
          this.startQTimer();
          this.saveSession();
          uni.showToast({ title: wrongOnly ? '只练本卷上次答错的题' : p.title + ' 开始：不计时逐题练', icon: 'none', duration: 1800 });
        } else {
          this.examMode = true;
          this.examLeft = 120 * 60;
          this.startQTimer();
          if (this.examTimer) clearInterval(this.examTimer);
          this.examTimer = setInterval(() => {
            this.examLeft--;
            if (this.examLeft <= 0) {
              uni.showToast({ title: '时间到，自动交卷', icon: 'none' });
              this.finishExam();
            }
          }, 1000);
          uni.showToast({ title: p.title + ' 开始：交卷后统一判分', icon: 'none', duration: 1800 });
        }
      } catch (e) {
        uni.hideLoading();
        uni.showToast({ title: '加载失败：' + humanErrorText(e, '请稍后重试'), icon: 'none' });
      } finally {
        this._starting = false;
      }
    },
    confirmFinishExam() {
      if (this.flushPendingMulti) this.flushPendingMulti();
      const left = this.items.filter((q) => !q._picked).length;
      if (!left) {
        this.finishExam();
        return;
      }
      this.finishSheet = 'exam';
    },
    finishExam() {
      if (!this.examMode) return;
      if (this.flushPendingMulti) this.flushPendingMulti();
      this._wasExam = true;
      this.examMode = false;
      if (this.examTimer) {
        clearInterval(this.examTimer);
        this.examTimer = null;
      }
      this.cardOpen = false;
      this.stopQTimer();
      this.right = this.items.filter((q) => isPickRight(q._picked, q.answer)).length;
      this.items.forEach((q) => {
        if (q._picked && !isPickRight(q._picked, q.answer)) this.saveExamWrong(q);
      });
      this.idx = this.items.length;
      this.picked = '';
      this.multiSel = [];
      this.submitResult();
    },
    // 整组作答（先做题后看解析）：未答完先确认，提交后按 _picked 统一判分进结算页逐题复盘
    confirmFinishDefer() {
      if (this.flushPendingMulti) this.flushPendingMulti();
      const left = this.items.filter((q) => !q._picked).length;
      if (!left) {
        this.finishDefer();
        return;
      }
      this.finishSheet = 'defer';
    },
    jumpFirstUnanswered() {
      this.finishSheet = '';
      const un = this.items.findIndex((q) => !q._picked);
      if (un >= 0) this.jumpTo(un);
    },
    onFinishConfirm() {
      const kind = this.finishSheet;
      this.finishSheet = '';
      if (kind === 'exam') this.finishExam();
      else if (kind === 'defer') this.finishDefer();
    },
    finishDefer() {
      if (!this.deferMode) return;
      if (this.flushPendingMulti) this.flushPendingMulti();
      this.cardOpen = false;
      this.stopQTimer();
      // 统一判分：计分已在作答时静默累计，这里补错题入库与最高连对
      let st = 0;
      let best = 0;
      this.items.forEach((q) => {
        const ok = isPickRight(q._picked, q.answer);
        if (ok) {
          st++;
          if (st > best) best = st;
        } else {
          st = 0;
        }
        if (q._picked && !ok) this.saveExamWrong(q);
      });
      if (best > this.bestStreak) this.bestStreak = best;
      if (best > ((this.pstats && this.pstats.bestStreak) || 0)) {
        this.pstats.bestStreak = best;
        saveUidPStats(anonUid(), this.pstats);
      }
      this.idx = this.items.length;
      this.picked = '';
      this.multiSel = [];
      // 与 next() 收尾同序：每日一练/时政的完成标记与成绩上报不能因延后判分被跳过
      this.markDailyDone();
      this.markShizhengDone();
      this.submitResult();
    },
    toggleDefer() {
      this.deferMode = !this.deferMode;
      uni.setStorageSync('deferMode', this.deferMode ? '1' : '');
      if (this.deferMode && this.beiMode) {
        this.beiMode = false;
        uni.setStorageSync('beiMode', '');
      }
      uni.showToast({
        title: this.deferMode ? '整组作答：做完统一判分看解析' : '已切回即做即判',
        icon: 'none',
        duration: 1500,
      });
    },
    async saveExamWrong(q) {
      if (q._saved) return;
      const optText = Object.entries(q.options).map(([k, v]) => `${k}.${v}`).join(' ');
      try {
        const res = await request('/api/mistakes', {
          method: 'POST',
          data: {
            uid: anonUid(),
            question_id: q._sz ? null : q.id || null,
            module: q.module,
            question_type: q.question_type || q.submodule,
            question_text: q.question + '\n' + optText,
            user_answer: q._picked,
            correct_answer: q.answer,
            explanation: q.hs_explanation || q.explanation || '',
          },
        });
        q._mid = res.id;
        q._saved = true;
        this.autoSaved = true;
      } catch (e) {
        enqueueMistake({
          uid: anonUid(),
          question_id: q._sz ? null : q.id || null,
          module: q.module,
          question_type: q.question_type || q.submodule,
          question_text: q.question + '\n' + optText,
          user_answer: q._picked,
          correct_answer: q.answer,
          explanation: q.hs_explanation || q.explanation || '',
        });
        q._saved = true;
        this.autoSaved = true;
      }
    },
    dismissExclHint() {
      this.exclHintDone = true;
      uni.setStorageSync('exclHintDone', '1');
    },
    goBadgePoster() {
      const days = this.unlockedBadge && this.unlockedBadge.days;
      if (days) uni.navigateTo({ url: '/pkgA/social/poster?badge=' + days });
    },
    setFontLv(lv) {
      this.fontLv = lv;
      uni.setStorageSync('fontLv', lv);
      toastInfo('字号：' + ['小', '标准', '大'][lv]);
    },
};
