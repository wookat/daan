// 每日一练 / 时政每日答 / 同考点强化启动器（practice.vue 抽离，方法 this 仍指组件实例）

import { request, anonUid, trackEvent, fetchShizhengStatus } from '../api/api.js';
import { humanErrorText } from '../utils/toast.js';
import { dayKey, saveSzDaily } from '../home/checkin.js';
import { dailyPendingFor, shizhengPendingFor, cnDayOf } from './practice-progress.js';

export const launchOps = {
    async startDaily(archiveDate, src) {
      trackEvent('daily_open', src || 'app', archiveDate ? 'archive:' + archiveDate : '');
      this._daily = true;
      if (this.beiMode) {
        this.beiMode = false;
        uni.setStorageSync('beiMode', '');
        uni.showToast({ title: '每日一练按做题模式进行', icon: 'none', duration: 1200 });
      }
      if (this._starting) return;
      const cnDay = cnDayOf(Date.now());
      // 同一天的题组本机已有未做完快照时接着做，不重拉同一组从第 1 题覆盖进度
      const rawPend = uni.getStorageSync('pendingSession');
      const pend = rawPend && rawPend.uid && rawPend.uid !== anonUid() ? null : rawPend;
      if (!this.session && dailyPendingFor(pend, archiveDate || cnDay, Date.now())) {
        this.adoptLocalPending(pend);
        return;
      }
      this._starting = true;
      let fallback = false;
      uni.showLoading({ title: '出题中…', mask: true });
      try {
        // 首页预取的题组按日确定，date 匹配当日即可复用（秒开，不再等网络）
        const past = archiveDate && archiveDate !== cnDay;
        const cached = uni.getStorageSync('dailySet');
        const d = past
          ? await request('/api/daily_set?date=' + encodeURIComponent(archiveDate))
          : cached && cached.date === cnDay && (cached.items || []).length ? cached : await request('/api/daily_set');
        uni.hideLoading();
        if (!d.items || !d.items.length) throw new Error('empty');
        this._dailyDate = d.date;
        this._dailyPast = d.date !== cnDay;
        this.items = d.items.map((q) => ({ ...q, _saved: false }));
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
        this._source = 'daily';
        this._ptitle = null;
        this._reinforce = null;
        this._redoItems = null;
        this._reviewed = [];
        this.session = true;
        this.startQTimer();
        this.saveSession();
        uni.showToast({ title: this._dailyPast ? '往期每日一练 · ' + d.date : '每日一练 · 今日全站同题', icon: 'none' });
      } catch (e) {
        // 接口异常回退随机抽题，每日一练不因后端故障不可用；start() 有 _starting 互斥，须在 finally 复位后再回退
        uni.hideLoading();
        this._dailyDate = '';
        this._dailyPast = false;
        fallback = true;
      } finally {
        this._starting = false;
      }
      if (fallback) this.start(this.dailyModule);
    },
    async startShizheng(archiveDate) {
      if (this._starting) return;
      const targetDay = archiveDate || dayKey();
      const pend = uni.getStorageSync('pendingSession');
      if (!this.session && shizhengPendingFor(pend, targetDay, Date.now(), anonUid())) {
        this.adoptLocalPending(pend);
        return;
      }
      this._starting = true;
      uni.showLoading({ title: '出题中…', mask: true });
      if (this.beiMode) {
        this.beiMode = false;
        uni.setStorageSync('beiMode', '');
      }
      try {
        const past = archiveDate && archiveDate !== dayKey();
        const d = await request(past ? '/api/shizheng/daily?date=' + encodeURIComponent(archiveDate) : '/api/shizheng/daily');
        uni.hideLoading();
        if (!d.items || !d.items.length) {
          uni.showToast({ title: '时政题库准备中，敬请期待', icon: 'none' });
          return;
        }
        this._shizheng = true;
        this._szPast = !!past;
        this._szDate = d.date || targetDay;
        this._daily = false;
        this._dailyDate = '';
        this._dailyPast = false;
        this._source = 'shizheng';
        this._ptitle = null;
        this._redoItems = null;
        this._reinforce = void 0;
        this.lastModule = '时政';
        this.lastSubmodule = null;
        this.items = d.items.map((q) => this._mapShizheng(q));
        this.idx = 0;
        this.picked = '';
        this.multiSel = [];
        this.right = 0;
        this.streak = 0;
        this.bestStreak = 0;
        this.autoSaved = false;
        this.resultSent = false;
        this.percentile = null;
        this.session = true;
        this.startQTimer();
        this.saveSession();
      } catch (e) {
        uni.hideLoading();
        uni.showToast({ title: '加载失败：' + humanErrorText(e, '请稍后重试'), icon: 'none' });
      } finally {
        this._starting = false;
      }
    },
    async reviewShizheng() {
      const day = dayKey();
      let rec = this.szDaily && this.szDaily.days && this.szDaily.days[day];
      if (!rec) {
        try {
          const st = await fetchShizhengStatus(anonUid(), day);
          if (st && (st.done || st.completed || st.record)) {
            rec = st.record || { right: st.right || 0, best: st.best || 0, picks: st.picks || {}, secs: st.secs || {} };
            if (!this.szDaily.days) this.szDaily.days = {};
            this.szDaily.days[day] = rec;
            saveSzDaily(anonUid(), this.szDaily);
          }
        } catch (e) { /* 离线或后端未开启则按未完成开练 */ }
      }
      if (!rec) {
        this.startShizheng();
        return;
      }
      uni.showLoading({ title: '加载回顾…', mask: true });
      try {
        const d = await request('/api/shizheng/daily');
        uni.hideLoading();
        this._shizheng = false;
        this.lastModule = '时政';
        const pickOf = (q, i) => {
          if (!rec.picks) return '';
          if (Array.isArray(rec.picks)) return rec.picks[i] || '';
          const id = q && q.id != null ? String(q.id) : '';
          return (id && (rec.picks[q.id] || rec.picks[id])) || rec.picks[String(i)] || '';
        };
        const secsOf = (q, i) => {
          if (!rec.secs) return 0;
          if (Array.isArray(rec.secs)) return rec.secs[i] || 0;
          const id = q && q.id != null ? String(q.id) : '';
          return Number((id && (rec.secs[q.id] || rec.secs[id])) || rec.secs[String(i)] || 0);
        };
        this.items = (d.items || []).map((q, i) => ({
          ...this._mapShizheng(q),
          _picked: pickOf(q, i),
          _secs: secsOf(q, i),
          _logged: true,
          _saved: true,
        }));
        this.right = rec.right || 0;
        this.bestStreak = rec.best || 0;
        this.idx = this.items.length;
        this.picked = '';
        this.multiSel = [];
        this.resultSent = true;
        this.session = true;
        this.stopQTimer();
      } catch (e) {
        uni.hideLoading();
        uni.showToast({ title: '加载失败：' + humanErrorText(e, '请稍后重试'), icon: 'none' });
      }
    },
    async startReinforce(launch) {
      if (this._starting) return;
      this._starting = true;
      this._source = launch.source || 'reinforce';
      this._ptitle = null;
      uni.showLoading({ title: '组题中…', mask: true });
      if (this.beiMode) {
        this.beiMode = false;
        uni.setStorageSync('beiMode', '');
      }
      const uid = anonUid();
      const q =
        '/api/questions?mode=reinforce&limit=' + (launch.count || 5) +
        '&uid=' + encodeURIComponent(uid) +
        (launch.module ? '&module=' + launch.module : '') +
        (launch.submodule ? '&submodule=' + encodeURIComponent(launch.submodule) : '') +
        (launch.tag3 ? '&tag3=' + encodeURIComponent(launch.tag3) : '');
      try {
        const d = await request(q);
        uni.hideLoading();
        if (!d.items || !d.items.length) {
          uni.showToast({ title: '该考点暂无新题，换个考点试试', icon: 'none' });
          return;
        }
        this._reinforce = { tag3: launch.tag3 || null, mastery: launch.mastery };
        this.lastModule = launch.module || null;
        this.lastSubmodule = launch.submodule || null;
        this.items = d.items.map((it) => ({ ...it, _saved: false }));
        this.idx = 0;
        this.picked = '';
        this.multiSel = [];
        this.right = 0;
        this.streak = 0;
        this.bestStreak = 0;
        this.autoSaved = false;
        this.resultSent = false;
        this.percentile = null;
        this.session = true;
        this.startQTimer();
        uni.showToast({ title: '同考点强化开始：均为未做过的新题', icon: 'none', duration: 1500 });
      } catch (e) {
        uni.hideLoading();
        uni.showToast({ title: '组题失败：' + e.message, icon: 'none' });
      } finally {
        this._starting = false;
      }
    },
};
