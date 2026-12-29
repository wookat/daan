import { authLogout, fetchCheckinBadges, fetchGrowth, fetchReminders } from '../../api/index';
import {
  clearExcludedQuestions,
  fetchExcludedQuestions,
  unexcludeQuestion,
  type ExcludedQuestionItem,
} from '../../api/learn';
import { fetchCommentInbox, pkMine } from '../../api/social';
import type { CheckinBadgesResp } from '../../api/types';
import { anonUid, clearAuth, getAuthUser, getToken } from '../../utils/auth';
import { subscribeAvailable } from '../../utils/config';
import { THEME_ACCENTS, THEME_MODES, themeAccent, themeMode, setThemeAccent, setThemeMode, type ThemeAccent, type ThemeMode } from '../../utils/theme';
import { buildMedals, type Medal } from '../../utils/kg-medals';
import { listPacks } from '../../utils/offline-pack';
import { loadPStats, modName, streakDays } from '../../utils/stats';
import { syncTabBar } from '../../utils/tabbar';
import { confirmDanger, toastInfo, toastOk } from '../../utils/toast';

Page({
  data: {
    user: null as { uid: string; phone?: string; nickname?: string | null } | null,
    avatarChar: '游',
    uid: '',
    badgeInfo: null as CheckinBadgesResp | null,
    nextMilestone: null as { days: number; left: number; pct: number } | null,
    medals: [] as Medal[],
    medalsGot: 0,
    reminderOn: false,
    remindAvail: false,
    inboxUnread: 0,
    pkN: 0,
    totalDone: 0,
    streakN: 0,
    bestStreak: 0,
    mastered: 0,
    mistakeN: 0,
    offlineN: 0,
    excludedN: 0,
    exclOpen: false,
    exclLoading: false,
    exclBusy: false,
    exclList: [] as Array<ExcludedQuestionItem & { modLabel: string; snippet: string }>,
    version: '',
    themeModes: THEME_MODES.map((m) => ({ value: m.key, label: m.label })),
    themeAccents: THEME_ACCENTS,
    modeKey: 'system' as ThemeMode,
    accKey: 'default' as ThemeAccent,
  },
  onShow() {
    syncTabBar(this, 4);
    this.refresh();
  },
  // 按当前登录态/uid 重拉全部页面数据：onShow 与退出登录后共用
  refresh() {
    const user = getAuthUser();
    const avatarChar = user ? (user.nickname || user.phone || '用').slice(0, 1) : '游';
    const s = loadPStats();
    let totalDone = 0;
    for (const k of Object.keys(s.byModule)) totalDone += s.byModule[k].done;
    const acc = wx.getAccountInfoSync();
    this.setData({
      user,
      avatarChar,
      uid: anonUid(),
      totalDone,
      streakN: streakDays(),
      bestStreak: s.bestStreak || 0,
      offlineN: listPacks().length,
      remindAvail: subscribeAvailable(),
      version: acc.miniProgram.version || '开发版',
      modeKey: themeMode(),
      accKey: themeAccent(),
    });
    this.recomputeMedals();
    this.loadExcludedCount();
    this.loadBadges();
    this.loadGrowth();
    this.loadReminder();
    this.loadSocial();
  },
  async loadExcludedCount() {
    try {
      const d = await fetchExcludedQuestions(100);
      this.setData({ excludedN: Number(d.total ?? (d.items || []).length) || 0 });
    } catch (e) {
      /* 非关键路径 */
    }
  },
  async onOpenExcluded() {
    this.setData({ exclOpen: true, exclLoading: true });
    try {
      const d = await fetchExcludedQuestions(100);
      const list = (d.items || []).map((it) => ({
        ...it,
        modLabel: modName(it.module || ''),
        snippet: String(it.question || '题目 #' + it.question_id).replace(/\s+/g, ' ').slice(0, 60),
      }));
      this.setData({ exclList: list, excludedN: Number(d.total ?? list.length) || list.length });
    } catch (e) {
      toastInfo('加载失败，请稍后重试');
    } finally {
      this.setData({ exclLoading: false });
    }
  },
  onCloseExcluded() {
    this.setData({ exclOpen: false });
  },
  async onRestoreExcluded(e: WechatMiniprogram.TouchEvent) {
    const qid = Number(e.currentTarget.dataset.qid);
    if (!qid || this.data.exclBusy) return;
    this.setData({ exclBusy: true });
    try {
      await unexcludeQuestion(qid);
      const next = this.data.exclList.filter((x) => x.question_id !== qid);
      this.setData({ exclList: next, excludedN: Math.max(0, this.data.excludedN - 1) });
      toastOk('已恢复出题');
    } catch (err) {
      toastInfo('恢复失败：' + (err as Error).message);
    } finally {
      this.setData({ exclBusy: false });
    }
  },
  async onClearExcluded() {
    if (!this.data.exclList.length || this.data.exclBusy) return;
    const ok = await confirmDanger({
      title: '全部恢复出题？',
      content: `将恢复全部 ${this.data.excludedN} 道已排除题目，它们会重新进入随机刷题`,
      confirmText: '全部恢复',
    });
    if (!ok) return;
    this.setData({ exclBusy: true });
    try {
      await clearExcludedQuestions();
      this.setData({ exclList: [], excludedN: 0, exclOpen: false });
      toastOk('已全部恢复');
    } catch (err) {
      toastInfo('恢复失败：' + (err as Error).message);
    } finally {
      this.setData({ exclBusy: false });
    }
  },
  // 成就勋章：本机 bestStreak + 服务端累计/连签/已斩错题，任一数据回来即重算
  recomputeMedals() {
    const d = this.data;
    const medals = buildMedals({
      totalDone: d.totalDone,
      streak: d.streakN,
      bestStreak: d.bestStreak,
      mastered: d.mastered,
    });
    this.setData({ medals, medalsGot: medals.filter((m) => m.got).length });
  },
  // 我的页 Social 角标：讨论未读数（需登录）/ PK 战绩数（对齐 H5 profile 入口）
  async loadSocial() {
    try {
      const m = await pkMine();
      this.setData({ pkN: (m.items || []).length });
    } catch (e) {
      /* 非关键路径 */
    }
    if (!getToken()) {
      this.setData({ inboxUnread: 0 });
      return;
    }
    try {
      const d = await fetchCommentInbox();
      this.setData({ inboxUnread: d.unread || 0 });
    } catch (e) {
      /* 非关键路径 */
    }
  },
  onInbox() {
    if (!getToken()) {
      wx.navigateTo({ url: '/pages/login/login' });
      return;
    }
    wx.navigateTo({ url: '/pkgSocial/inbox/inbox' });
  },
  onFavorites() {
    wx.navigateTo({ url: '/pkgSocial/favorites/favorites' });
  },
  onInterviewHistory() {
    wx.navigateTo({ url: '/pkgSocial/history/history' });
  },
  onPk() {
    wx.navigateTo({ url: '/pkgSocial/pk/pk' });
  },
  // 累计刷题 + 错题计数：服务端 /api/growth 口径（与统计页/H5 同源），失败保留本机 pstats
  async loadGrowth() {
    try {
      const g = await fetchGrowth();
      const patch: { totalDone?: number; mistakeN?: number; mastered?: number } = {};
      if (g.total && g.total.n != null) patch.totalDone = g.total.n;
      if (g.mistakes) {
        patch.mistakeN = g.mistakes.total;
        patch.mastered = g.mistakes.mastered;
      }
      if (Object.keys(patch).length) {
        this.setData(patch);
        this.recomputeMedals();
      }
    } catch (e) {
      /* 离线：沿用本机 pstats */
    }
  },
  async loadReminder() {
    try {
      const d = await fetchReminders();
      const r = (d.items || []).find((x) => x.channel === 'wxsub');
      this.setData({ reminderOn: !!(r && r.enabled) });
    } catch (e) {
      /* 非关键路径 */
    }
  },
  onReminder() {
    wx.navigateTo({ url: '/pkgSocial/reminders/reminders' });
  },
  // 打卡徽章：连击口径以服务端 /api/checkin/badges 为准
  async loadBadges() {
    try {
      const badgeInfo = await fetchCheckinBadges();
      const ms = (badgeInfo.badges || []).map((b) => b.days);
      const s = badgeInfo.streak || 0;
      const next = ms.find((m) => m > s);
      let nextMilestone: { days: number; left: number; pct: number } | null = null;
      if (next) {
        let prev = 0;
        for (const m of ms) {
          if (m <= s) prev = m;
        }
        nextMilestone = {
          days: next,
          left: next - s,
          pct: Math.round(((s - prev) / (next - prev)) * 100),
        };
      }
      this.setData({
        badgeInfo,
        nextMilestone,
        streakN: s || this.data.streakN,
      });
      this.recomputeMedals();
    } catch (e) {
      /* 非关键路径 */
    }
  },
  onTapBadge(e: WechatMiniprogram.TouchEvent) {
    const days = Number(e.currentTarget.dataset.days) || 0;
    const unlocked = !!e.currentTarget.dataset.unlocked;
    if (unlocked) {
      wx.navigateTo({ url: '/pages/social/poster?badge=' + days });
    } else {
      wx.showToast({ title: `连续打卡 ${days} 天即可解锁`, icon: 'none' });
    }
  },
  onThemeMode(e: WechatMiniprogram.CustomEvent) {
    const v = (e.detail as { value?: string }).value;
    if (v !== 'system' && v !== 'light' && v !== 'dark') return;
    setThemeMode(v);
    this.setData({ modeKey: v });
  },
  onThemeAcc(e: WechatMiniprogram.TouchEvent) {
    const v = (e.currentTarget.dataset as { key?: string }).key;
    if (v !== 'default' && v !== 'forest' && v !== 'sunset') return;
    setThemeAccent(v);
    this.setData({ accKey: v });
  },
  onTeam() {
    wx.navigateTo({ url: '/pages/team/team' });
  },
  onPracticeHistory() {
    wx.navigateTo({ url: '/pkgLearn/practice-history/practice-history' });
  },
  onOffline() {
    wx.navigateTo({ url: '/pkgLearn/offline/offline' });
  },
  onExamList() {
    wx.navigateTo({ url: '/pkgExam/list/list?view=history' });
  },
  onShenlun() {
    wx.navigateTo({ url: '/pkgExam/shenlun/shenlun' });
  },
  onCalendar() {
    wx.navigateTo({ url: '/pkgGrow/calendar/calendar' });
  },
  onMistakes() {
    wx.switchTab({ url: '/pages/book/book' });
  },
  onCopyUid() {
    if (!this.data.user) {
      this.onLogin();
      return;
    }
    toastInfo('云端同步已开启，更换设备登录即可恢复');
  },
  onLogin() {
    wx.navigateTo({ url: '/pages/login/login' });
  },
  async onLogout() {
    const res = await confirmDanger({
      title: '退出登录？',
      content: '退出后回到本机匿名记录，账号数据仍保留在云端',
      confirmText: '退出登录',
    });
    if (!res) return;
    await authLogout();
    clearAuth();
    this.setData({ badgeInfo: null, nextMilestone: null, inboxUnread: 0, pkN: 0, mistakeN: 0, mastered: 0 });
    this.refresh();
    toastOk('已退出登录');
  },
});
