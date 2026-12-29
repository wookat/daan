// 离线做题：题包下载到本地 storage，无网时可作答并本地判分；
// 作答记录（answer_log / 错题）进入本地队列，恢复网络后自动同步（按 key 去重）。
// 小程序 storage 上限 10MB → 小包（20 题/包）；H5/App 用 50 题/包。
import { request, anonUid, isNetErr } from '../api/api.js';

let packSize = 50;
// #ifdef MP-WEIXIN
packSize = 20;
// #endif
export const PACK_SIZE = packSize;

export const PACK_MODULES = [
  { module: 'ziliao', name: '资料分析' },
  { module: 'shuliang', name: '数量关系' },
  { module: 'yanyu', name: '言语理解' },
  { module: 'panduan', name: '判断推理' },
  { module: 'changshi', name: '常识判断' },
];

const IDX_KEY = 'offlinePacks';
const QUEUE_KEY = 'offlineQueue';
const QUARANTINE_KEY = 'offlineQueueQuarantine';
const packKey = (module) => 'offlinePack:' + module;

// ---------- 题包 ----------

export function listPacks() {
  return uni.getStorageSync(IDX_KEY) || [];
}

export function getPack(module) {
  return uni.getStorageSync(packKey(module)) || null;
}

export async function downloadPack(module) {
  const uid = anonUid();
  const d = await request(
    '/api/questions?limit=' + PACK_SIZE + '&module=' + module + '&uid=' + encodeURIComponent(uid)
  );
  const items = (d.items || []).filter((q) => q.question && q.options && q.answer);
  if (!items.length) throw new Error('该模块暂无题目');
  const pack = { module, ts: Date.now(), items };
  uni.setStorageSync(packKey(module), pack);
  const idx = listPacks().filter((p) => p.module !== module);
  idx.push({ module, count: items.length, ts: pack.ts, size: JSON.stringify(pack).length });
  uni.setStorageSync(IDX_KEY, idx);
  return pack;
}

export function removePack(module) {
  uni.removeStorageSync(packKey(module));
  uni.setStorageSync(IDX_KEY, listPacks().filter((p) => p.module !== module));
}

export function packUsageBytes() {
  return listPacks().reduce((a, p) => a + (p.size || 0), 0);
}

// 无网启动练习：从题包随机抽一组
export function drawOffline(module, count) {
  const pack = getPack(module);
  if (!pack || !pack.items.length) return null;
  const arr = pack.items.slice();
  for (let i = arr.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr.slice(0, Math.min(count || 10, arr.length));
}

// ---------- 离线作答队列（联网后自动同步，按 key 去重） ----------

function getQueue() {
  return uni.getStorageSync(QUEUE_KEY) || { answers: [], mistakes: [] };
}
function setQueue(q) {
  uni.setStorageSync(QUEUE_KEY, q);
}

export function pendingCount() {
  const q = getQueue();
  return q.answers.length + q.mistakes.length;
}

// items: answer_log 条目；key = uid|qid|时间戳 防重复入队/重复上传
export function enqueueAnswers(uid, items) {
  const q = getQueue();
  const seen = new Set(q.answers.map((a) => a.key));
  for (const it of items) {
    const key = uid + '|' + (it.qid || 'x') + '|' + (it.t || Date.now());
    if (seen.has(key)) continue;
    seen.add(key);
    q.answers.push({ key, uid, item: it });
  }
  setQueue(q);
}

export function enqueueMistake(data) {
  const q = getQueue();
  const key = data.uid + '|' + (data.question_id || data.question_text || '');
  if (q.mistakes.some((m) => m.key === key)) return;
  q.mistakes.push({ key, data });
  setQueue(q);
}

// 匿名登录/注册合并：将离线队列内属于 fromUid 的条目改挂到 toUid，避免合并后 403 归属失效
export function migrateOfflineUid(fromUid, toUid) {
  if (!fromUid || !toUid || fromUid === toUid) return 0;
  const q = getQueue();
  let moved = 0;
  const ansSeen = new Set();
  const nextAns = [];
  for (const a of q.answers || []) {
    let item = a;
    if (a && a.uid === fromUid) {
      const rest = String(a.key || '').startsWith(fromUid + '|') ? String(a.key).slice(fromUid.length + 1) : String(a.key || '');
      item = { ...a, uid: toUid, key: toUid + '|' + rest };
      moved++;
    }
    if (item && !ansSeen.has(item.key)) {
      ansSeen.add(item.key);
      nextAns.push(item);
    }
  }
  const misSeen = new Set();
  const nextMis = [];
  for (const m of q.mistakes || []) {
    let item = m;
    if (m && m.data && m.data.uid === fromUid) {
      const rest = String(m.key || '').startsWith(fromUid + '|') ? String(m.key).slice(fromUid.length + 1) : String(m.key || '');
      item = { ...m, key: toUid + '|' + rest, data: { ...m.data, uid: toUid } };
      moved++;
    }
    if (item && !misSeen.has(item.key)) {
      misSeen.add(item.key);
      nextMis.push(item);
    }
  }
  if (moved) setQueue({ answers: nextAns, mistakes: nextMis });
  return moved;
}

// 本机进度（pendingSession / examProgress / pstats / szDaily）随匿名账号合并迁移到新 uid
export function migrateLocalProgressUid(fromUid, toUid) {
  if (!fromUid || !toUid || fromUid === toUid) return;
  try {
    const pend = uni.getStorageSync('pendingSession');
    if (pend && typeof pend === 'object' && (!pend.uid || pend.uid === fromUid)) {
      uni.setStorageSync('pendingSession', { ...pend, uid: toUid });
    }
  } catch (e) { /* ignore */ }
  try {
    const ep = uni.getStorageSync('examProgress');
    if (ep && typeof ep === 'object' && (!ep.uid || ep.uid === fromUid)) {
      uni.setStorageSync('examProgress', { ...ep, uid: toUid });
    }
  } catch (e) { /* ignore */ }
  try {
    const srcPs = uni.getStorageSync('pstats:' + fromUid) || (() => {
      const leg = uni.getStorageSync('pstats');
      return leg && (!leg.uid || leg.uid === fromUid) ? leg : null;
    })();
    if (srcPs) {
      const dstPs = uni.getStorageSync('pstats:' + toUid) || { byModule: {}, days: {}, daysCorrect: {}, bySub: {} };
      const merged = {
        uid: toUid,
        bestStreak: Math.max(Number(dstPs.bestStreak) || 0, Number(srcPs.bestStreak) || 0),
        byModule: { ...(dstPs.byModule || {}) },
        days: { ...(dstPs.days || {}) },
        daysCorrect: { ...(dstPs.daysCorrect || {}) },
        bySub: { ...(dstPs.bySub || {}) },
      };
      for (const [m, s] of Object.entries(srcPs.byModule || {})) {
        const prev = merged.byModule[m] || { done: 0, correct: 0 };
        merged.byModule[m] = { done: (prev.done || 0) + (s.done || 0), correct: (prev.correct || 0) + (s.correct || 0) };
      }
      for (const [d, n] of Object.entries(srcPs.days || {})) {
        merged.days[d] = (merged.days[d] || 0) + (n || 0);
      }
      for (const [d, n] of Object.entries(srcPs.daysCorrect || {})) {
        merged.daysCorrect[d] = (merged.daysCorrect[d] || 0) + (n || 0);
      }
      for (const [k, s] of Object.entries(srcPs.bySub || {})) {
        const prev = merged.bySub[k] || { done: 0, correct: 0 };
        merged.bySub[k] = { done: (prev.done || 0) + (s.done || 0), correct: (prev.correct || 0) + (s.correct || 0) };
      }
      saveUidPStats(toUid, merged);
    }
  } catch (e) { /* ignore */ }
  try {
    const srcSz = uni.getStorageSync('szDaily:' + fromUid);
    if (srcSz && srcSz.days) {
      const dstSz = uni.getStorageSync('szDaily:' + toUid) || { days: {} };
      uni.setStorageSync('szDaily:' + toUid, { days: { ...srcSz.days, ...(dstSz.days || {}) } });
    }
  } catch (e) { /* ignore */ }
}

// 按 uid 隔离本地 pstats（兼容无 uid 的旧全局键 pstats，防止同设备切换账号串数据）
export function loadUidPStats(uid) {
  const u = uid || anonUid();
  try {
    const scoped = uni.getStorageSync('pstats:' + u);
    if (scoped && typeof scoped === 'object') {
      return { byModule: {}, days: {}, ...scoped, uid: u };
    }
    const legacy = uni.getStorageSync('pstats');
    if (legacy && typeof legacy === 'object' && (!legacy.uid || legacy.uid === u)) {
      const out = { byModule: {}, days: {}, ...legacy, uid: u };
      uni.setStorageSync('pstats:' + u, out);
      return out;
    }
  } catch (e) { /* ignore */ }
  return { byModule: {}, days: {}, uid: u };
}

export function saveUidPStats(uid, s) {
  const u = uid || anonUid();
  const payload = { byModule: {}, days: {}, ...(s || {}), uid: u };
  try {
    uni.setStorageSync('pstats:' + u, payload);
    uni.setStorageSync('pstats', payload);
  } catch (e) { /* ignore */ }
  return payload;
}

function isOwnershipReject(err) {
  const msg = String((err && err.message) || '');
  return /403|无权访问|登录已过期|forbidden|归属/i.test(msg);
}

function quarantineEntries(kind, list, reason) {
  if (!Array.isArray(list) || !list.length) return;
  try {
    const prev = uni.getStorageSync(QUARANTINE_KEY) || [];
    const next = (Array.isArray(prev) ? prev : []).concat(
      list.map((entry) => ({ kind, ts: Date.now(), reason: String(reason || '').slice(0, 120), entry }))
    );
    uni.setStorageSync(QUARANTINE_KEY, next.slice(-50));
  } catch (e) { /* ignore */ }
}

let flushing = false;

export async function flushOfflineQueue() {
  if (flushing) return;
  const q = getQueue();
  if (!q.answers.length && !q.mistakes.length) return;
  flushing = true;
  let hadNetErr = false;
  try {
    // answer_log：按 uid 分组批量上传，成功后出队；403 归属失效条目隔离跳过，不阻塞整条队列
    const byUid = {};
    for (const a of q.answers) (byUid[a.uid] = byUid[a.uid] || []).push(a);
    for (const [uid, arr] of Object.entries(byUid)) {
      try {
        await request('/api/answer_log', {
          method: 'POST',
          data: { uid, items: arr.map((a) => a.item) },
        });
        const done = new Set(arr.map((a) => a.key));
        const cur = getQueue();
        cur.answers = cur.answers.filter((a) => !done.has(a.key));
        setQueue(cur);
      } catch (err) {
        if (isOwnershipReject(err)) {
          quarantineEntries('answers', arr, err && err.message);
          const drop = new Set(arr.map((a) => a.key));
          const cur = getQueue();
          cur.answers = cur.answers.filter((a) => !drop.has(a.key));
          setQueue(cur);
          continue;
        }
        if (isNetErr(err)) {
          hadNetErr = true;
          break;
        }
      }
    }
    // 错题：逐条补传（后端本身按 uid+question_text 合并，无重复风险）；403 归属失效同样隔离跳过
    if (!hadNetErr) {
      for (const m of q.mistakes.slice()) {
        try {
          await request('/api/mistakes', { method: 'POST', data: m.data });
          const cur = getQueue();
          cur.mistakes = cur.mistakes.filter((x) => x.key !== m.key);
          setQueue(cur);
        } catch (err) {
          if (isOwnershipReject(err)) {
            quarantineEntries('mistake', [m], err && err.message);
            const cur = getQueue();
            cur.mistakes = cur.mistakes.filter((x) => x.key !== m.key);
            setQueue(cur);
            continue;
          }
          if (isNetErr(err)) {
            hadNetErr = true;
            break;
          }
        }
      }
    }
    const left = pendingCount();
    if (!left && !hadNetErr) uni.showToast({ title: '离线作答已同步', icon: 'none' });
  } catch (e) {
    /* 仍无网络：下次联网/前台时再试 */
  } finally {
    flushing = false;
  }
}

export function watchNetwork() {
  try {
    uni.onNetworkStatusChange((res) => {
      if (res.isConnected) flushOfflineQueue();
    });
  } catch (e) { /* 端不支持则依赖 onShow 触发 */ }
}

// ---------- 错题本离线缓存 ----------

export function cacheMistakes(items, uid) {
  try {
    uni.setStorageSync('mistakesCache', { ts: Date.now(), uid: uid || '', items: (items || []).slice(0, 200) });
  } catch (e) { /* 存储满则跳过 */ }
}

export function getCachedMistakes(uid) {
  const c = uni.getStorageSync('mistakesCache') || null;
  if (c && uid && c.uid && c.uid !== uid) return null;
  return c;
}
