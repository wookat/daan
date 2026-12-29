// API transport 层：BASE_URL/请求封装/登录态/访问码/快照兜底/GET 合并缓存/埋点可靠投递。
// 端点按域分在 api/{social,daily,export,ai,play}.js；src/api.js 只做 barrel 重导出，调用侧 import 不变。
import { isTimeoutMsg, isNetMsg, netFailMessage, classifyHttpError, snapCacheable, snapFresh, snapPushIndex, isStaleUidResponse, isStaleUidErr, isPublicCacheablePath, trackRetryable, trackQueuePush, trackReplayPayload, detectTrackPlatform } from './api-policy';
import { createGetCache, getTtl, isTrackPath } from './api-get-cache';
import { fetchCentralSsoToken, fetchCentralSsoTokenDetailed } from './sso-client';

export { isStaleUidErr, isPublicCacheablePath, detectTrackPlatform, fetchCentralSsoToken, fetchCentralSsoTokenDetailed };

const REMOTE_BASE = 'https://kaogong.zalize.com';

// #ifdef H5
export const BASE_URL = import.meta.env.VITE_API_BASE || '';
// #endif
// #ifndef H5
export const BASE_URL = import.meta.env.VITE_API_BASE || REMOTE_BASE;
// #endif

/** 相对路径静态资源（/qimg/* 等）补全域名；非 H5 补远端域，H5 补同源 origin——
 * uni-image 会把 /path 解析到应用 base（/app/）下，必须给完整 URL 才能透传。 */
export function imgUrl(p) {
  if (!p) return '';
  if (/^https?:/.test(p)) return p;
  const base = BASE_URL || (typeof location !== 'undefined' ? location.origin : '');
  return base + (p.charAt(0) === '/' ? p : '/' + p);
}

export function getAccessCode() {
  return uni.getStorageSync('accessCode') || '';
}

// ---------- 账号登录态 ----------

export function getToken() {
  return uni.getStorageSync('authToken') || '';
}

export function getAuthUser() {
  try {
    const u = uni.getStorageSync('authUser');
    return u && u.uid ? u : null;
  } catch (e) {
    return null;
  }
}

// 登录：保留本机匿名 uid 以便合并，并把当前 uid 切到账号稳定 uid；opts.silent=true 时由调用方合并后再发 authChanged
export function setAuth(token, user, opts = {}) {
  const cur = uni.getStorageSync('anonUid');
  if (cur && cur !== user.uid && !uni.getStorageSync('deviceAnonUid')) {
    uni.setStorageSync('deviceAnonUid', cur);
  }
  // 做题记录服务端已合并，本机按 uid 隔离的时政完成态也一并迁移到账号 uid
  if (cur && cur !== user.uid && !uni.getStorageSync('szDaily:' + user.uid)) {
    const sz = uni.getStorageSync('szDaily:' + cur);
    if (sz) uni.setStorageSync('szDaily:' + user.uid, sz);
  }
  uni.setStorageSync('authToken', token);
  uni.setStorageSync('authUser', user);
  uni.setStorageSync('anonUid', user.uid);
  if (!opts || !opts.silent) uni.$emit('authChanged');
}

// 退出/401：清登录态，回到本机匿名 uid
export function clearAuth() {
  uni.removeStorageSync('authToken');
  uni.removeStorageSync('authUser');
  const dev = uni.getStorageSync('deviceAnonUid');
  if (dev) uni.setStorageSync('anonUid', dev);
  else uni.removeStorageSync('anonUid');
  uni.$emit('authChanged');
}

export function authHeader() {
  const t = getToken();
  return t ? { Authorization: 'Bearer ' + t } : {};
}

export function authRegister(email, password, code, nickname) {
  return request('/api/auth/register', { method: 'POST', data: { email, password, code, nickname: nickname || null } });
}

export function authLogin(email, password) {
  return request('/api/auth/login', { method: 'POST', data: { email, password } });
}

export function authSso(centralToken) {
  // Zalize 统一账号一键登录：优先提交浏览器直换的中心站 EdDSA JWT，后端离线 JWKS 验签；缺省时回退同域 Cookie 换票
  const opts = { method: 'POST' };
  if (centralToken) opts.data = { token: centralToken };
  return request('/api/auth/sso', opts);
}

// #ifdef H5
let _silentSsoInflight = null;

/**
 * 静默尝试统一账号登录（仅在 *.zalize.com、未登录且未主动退出时触发）：
 * 用户在 account.zalize.com 登录后进入答岸时，免二次输入密码直接同步登录态并合并本机匿名记录。
 */
export function trySilentCentralSso() {
  if (_silentSsoInflight) return _silentSsoInflight;
  if (typeof window === 'undefined' || typeof location === 'undefined') return Promise.resolve(false);
  if (getToken()) return Promise.resolve(false);
  const host = String(location.hostname || '').toLowerCase();
  if (host !== 'zalize.com' && !host.endsWith('.zalize.com')) return Promise.resolve(false);
  try {
    if (window.sessionStorage && window.sessionStorage.getItem('kgExplicitLogout') === '1') {
      return Promise.resolve(false);
    }
  } catch (e) { /* 隐私模式禁用 sessionStorage 时继续 */ }
  _silentSsoInflight = (async () => {
    try {
      const tok = await fetchCentralSsoToken(5000);
      if (!tok) return false;
      if (getToken()) return false;
      const anon = uni.getStorageSync('anonUid') || '';
      const r = await authSso(tok);
      if (!r || !r.token || !r.user) return false;
      const shouldMerge = !!(anon && anon !== r.user.uid && !/^u\d+$/.test(anon));
      setAuth(r.token, r.user, { silent: shouldMerge });
      if (shouldMerge) {
        try { await mergeAnon(anon); } catch (e) { /* 静默合并失败不阻断登录 */ }
        clearApiSnapCache();
        uni.$emit('authChanged');
      }
      return true;
    } catch (e) {
      return false;
    } finally {
      _silentSsoInflight = null;
    }
  })();
  return _silentSsoInflight;
}
// #endif

export function authLogout() {
  return request('/api/auth/logout', { method: 'POST' }).catch(() => {});
}

export function authMe() {
  return request('/api/auth/me');
}

export function mergeAnon(anonUidVal) {
  return request('/api/auth/merge_anon', { method: 'POST', data: { anon_uid: anonUidVal } });
}


// ---------- 访问码（内测功能） ----------

function askCode() {
  return new Promise((resolve) => {
    uni.showModal({
      title: '需要访问码（内测功能）',
      editable: true,
      placeholderText: '请输入访问码，可联系管理员获取',
      confirmText: '确定',
      cancelText: '取消',
      success: (res) => {
        if (res.confirm && res.content) {
          uni.setStorageSync('accessCode', res.content.trim());
          resolve(true);
        } else resolve(false);
      },
      fail: () => resolve(false),
    });
  });
}

export function promptAccessCode() {
  return askCode();
}

export function hasAccessCode() {
  return !!getAccessCode();
}

// 后端是否开启访问码（新增只读接口，旧后端 404 时按未开启处理）
export function fetchAccessInfo() {
  return rawRequest('/api/access_info').catch(() => ({ required: false }));
}

export async function withAuthRetry(fn) {
  try {
    return await fn();
  } catch (e) {
    if (String(e.message).includes('访问码')) {
      uni.removeStorageSync('accessCode');
      const ok = await askCode();
      if (ok) return fn();
      throw new Error('该功能需访问码，已取消（已输入的内容未丢失）');
    }
    throw e;
  }
}


// ---------- 会话与平台维度（产品分析） ----------
// 平台在构建期注入（h5/mp-weixin/app），埋点与后端平台拆分共用；
// 会话 id 随每个请求经 X-Kg-Session 上送：30 分钟无活动自动轮换，
// 用于管理端会话时长/深度聚合。持久化节流 30s 一次（重启续接精度可接受）。
const TRACK_PLATFORM = detectTrackPlatform(
  typeof process !== 'undefined' && process.env && process.env.UNI_PLATFORM,
);
const SESS_IDLE_MS = 30 * 60 * 1000;
let _sessId = null;
let _sessAt = 0;
let _sessSavedAt = 0;

export function sessionId() {
  const now = Date.now();
  if (_sessId && now - _sessAt <= SESS_IDLE_MS) {
    _sessAt = now;
    if (now - _sessSavedAt > 30000) {
      _sessSavedAt = now;
      try { uni.setStorageSync('kgSess', { id: _sessId, at: now }); } catch (e) { /* 尽力而为 */ }
    }
    return _sessId;
  }
  if (!_sessId) {
    try {
      const s = uni.getStorageSync('kgSess');
      if (s && s.id && now - (s.at || 0) <= SESS_IDLE_MS) {
        _sessId = s.id;
        _sessAt = now;
        _sessSavedAt = now;
        return _sessId;
      }
    } catch (e) { /* ignore */ }
  }
  _sessId = 's' + now.toString(36) + Math.random().toString(36).slice(2, 8);
  _sessAt = now;
  _sessSavedAt = now;
  try { uni.setStorageSync('kgSess', { id: _sessId, at: now }); } catch (e) { /* 尽力而为 */ }
  return _sessId;
}

export function rawRequest(path, { method = 'GET', data, header = {}, timeout = 180000 } = {}) {
  const skipAuth = method === 'GET' && isPublicCacheablePath(path);
  return new Promise((resolve, reject) => {
    uni.request({
      url: BASE_URL + path,
      method,
      data,
      header: {
        'X-Access-Code': getAccessCode(),
        'X-Kg-Session': sessionId(),
        ...(skipAuth ? {} : authHeader()),
        ...header,
      },
      timeout,
      success: (res) => {
        if (res.statusCode >= 200 && res.statusCode < 300) resolve(res.data);
        else {
          // detail 提取 / 登录态失效判定 / 对外文案统一，决策见 api-policy.classifyHttpError
          const { authExpired, message } = classifyHttpError({
            status: res.statusCode,
            detail: res.data && res.data.detail,
            path,
          });
          if (authExpired && (getToken() || res.statusCode === 403)) {
            clearAuth();
            uni.showToast({ title: '登录已过期，请重新登录', icon: 'none', duration: 2500 });
          }
          reject(new Error(message));
        }
      },
      fail: (err) => reject(new Error(netFailMessage(err && err.errMsg))),
    });
  });
}

const isTimeoutErr = (e) => isTimeoutMsg(e && e.message);
export const isNetErr = (e) => isNetMsg(e && e.message);

// ---------- GET 最近成功快照兜底 ----------
// uid 专属/随机端点无法进边缘缓存，共享 origin 长尾下双超时后调用方只能拿错误态；
// 快照按完整 path（含 query/uid）隔离，仅超时/网络错误回退，HTTP 业务错误照旧透出。
const SNAP_PREFIX = 'apiSnap:';
const SNAP_INDEX = 'apiSnapIndex';
const SNAP_MAX = 40;
const SNAP_TTL = 24 * 3600 * 1000;
const SNAP_MAX_BYTES = 64 * 1024;

function snapSave(path, data) {
  try {
    const body = JSON.stringify({ t: Date.now(), d: data });
    if (body.length > SNAP_MAX_BYTES) return;
    uni.setStorageSync(SNAP_PREFIX + path, body);
    const { idx, evict } = snapPushIndex(uni.getStorageSync(SNAP_INDEX) || [], path, SNAP_MAX);
    evict.forEach((p) => uni.removeStorageSync(SNAP_PREFIX + p));
    uni.setStorageSync(SNAP_INDEX, idx);
  } catch (e) {
    /* storage 满/序列化失败：兜底是尽力而为 */
  }
}

function snapLoad(path) {
  try {
    const body = uni.getStorageSync(SNAP_PREFIX + path);
    if (!body) return null;
    const snap = JSON.parse(body);
    return snapFresh(snap, Date.now(), SNAP_TTL) ? snap : null;
  } catch (e) {
    return null;
  }
}

// request() 以旧快照兜底时给返回值打标（按对象身份，不改数据本身），页面据此区分「真实回包」与「旧快照」：
// 到期数等时效字段不能把旧快照当已同步，且应向用户明示网络异常与快照时刻
const staleMarks = new WeakMap();
function markStale(data, t) {
  if (data && typeof data === 'object') staleMarks.set(data, t || Date.now());
  return data;
}
/** 该数据若来自旧快照兜底返回快照时刻（ms），真实回包返回 0 */
export function staleAt(data) {
  return (data && typeof data === 'object' && staleMarks.get(data)) || 0;
}

// 快照即显（客户端 stale-while-revalidate）：同步读取最近成功快照供页面先行渲染，
// 调用方随后照常 request()，真实响应到达后覆盖；无快照/超白名单返回 null
export function snapPeek(path) {
  if (!snapCacheable(path)) return null;
  const snap = snapLoad(path);
  return snap ? snap.d : null;
}

// 账号切换/合并后清掉旧身份的 apiSnap:* 快照与错题本离线缓存，避免首帧闪现旧账号数据
export function clearApiSnapCache() {
  try {
    const idx = uni.getStorageSync(SNAP_INDEX) || [];
    if (Array.isArray(idx)) idx.forEach((p) => uni.removeStorageSync(SNAP_PREFIX + p));
    uni.removeStorageSync(SNAP_INDEX);
    uni.removeStorageSync('mistakesCache');
    getCache.clear();
  } catch (e) { /* 清理尽力而为 */ }
}

// 带 uid 的 GET 回包到达时本机身份已变（退出/换号/401 清态）：回包属旧身份，作废不交给调用方
function guardStaleUid(path, data) {
  if (isStaleUidResponse(path, uni.getStorageSync('anonUid'))) {
    const e = new Error('账号已切换，已忽略旧身份数据');
    e.staleUid = true;
    throw e;
  }
  return data;
}

// 同 path（含 query）GET 在途合并 + 只读白名单 3s 内存缓存：一次 onShow 多组件各自拉 home_bundle/growth 只发一次；
// key 已含 uid，切号再由 uid 判定整体作废。opts.ttl 可覆盖（0 = 仅合并不缓存）
const getCache = createGetCache();

export function clearGetCache() {
  getCache.clear();
}

export function request(path, opts = {}) {
  const method = (opts.method || 'GET').toUpperCase();
  // 写请求让短缓存整体作废：答题/签到后紧接着读 today、growth 必须拿到新值；埋点 track 不动任何读模型，不作废。
  // 发起时与落地后各作废一次：写在途期间发出的 GET 读到的是写前快照，不能在写落地后继续当新值复用
  if (method !== 'GET') {
    if (isTrackPath(path)) return withAuthRetry(() => rawRequest(path, opts));
    getCache.clear();
    return withAuthRetry(() => rawRequest(path, opts)).finally(() => getCache.clear());
  }
  if (opts.timeout != null) return withAuthRetry(() => rawRequest(path, opts).then((d) => guardStaleUid(path, d)));
  const ttl = opts.ttl != null ? opts.ttl : getTtl(path);
  const key = opts.data == null ? path : path + '#' + JSON.stringify(opts.data);
  // GET 默认 12s 超时；超时自动重试一次（幂等安全）——共享 origin 长尾为单请求级，重试大概率命中热路径
  return withAuthRetry(() =>
    getCache
      .run(key, uni.getStorageSync('anonUid'), ttl, () =>
        rawRequest(path, { ...opts, timeout: 12000 })
          .catch((e) => {
            if (!isTimeoutErr(e)) throw e;
            return rawRequest(path, { ...opts, timeout: 20000 });
          })
          .then((data) => {
            guardStaleUid(path, data);
            if (snapCacheable(path)) snapSave(key, data);
            return data;
          })
      )
      .catch((e) => {
        // 最后一跳：仅超时/网络错误回退最近成功快照，HTTP 业务错误（401/422 等）必须透出
        if (!isNetErr(e) || !snapCacheable(path)) throw e;
        const snap = snapLoad(key);
        if (!snap) throw e;
        guardStaleUid(path, snap.d);
        trackEvent('stale_fallback', 'h5', path.slice(0, 120));
        return markStale(snap.d, snap.t);
      })
  );
}

export function anonUid() {
  let uid = uni.getStorageSync('anonUid');
  if (!uid) {
    uid = 'u' + Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
    uni.setStorageSync('anonUid', uid);
  }
  return uid;
}

// 埋点失败离线队列：瞬时失败（部署重启窗口/弱网）入队，下次成功上报后重放（决策见 api-policy）
const TRACK_Q_KEY = 'kgTrackQ';
let trackFlushing = false;

function trackQueueLoad() {
  const q = uni.getStorageSync(TRACK_Q_KEY);
  return Array.isArray(q) ? q : [];
}

function trackQueueSave(q) {
  if (q.length) uni.setStorageSync(TRACK_Q_KEY, q);
  else uni.removeStorageSync(TRACK_Q_KEY);
}

export function flushTrackQueue() {
  if (trackFlushing) return Promise.resolve();
  const q = trackQueueLoad();
  if (!q.length) return Promise.resolve();
  trackFlushing = true;
  trackQueueSave([]);
  const run = (i) => {
    if (i >= q.length) return Promise.resolve();
    return request('/api/track', { method: 'POST', data: trackReplayPayload(q[i], Date.now()) })
      .then(() => run(i + 1))
      .catch((e) => {
        if (trackRetryable(e && e.message)) {
          trackQueueSave(trackQueueLoad().concat(q.slice(i)));
          return Promise.resolve();
        }
        return run(i + 1);
      });
  };
  return run(0).finally(() => {
    trackFlushing = false;
  });
}

export function trackEvent(event, source, ref) {
  const data = { uid: anonUid(), event, source: source || null, ref: ref || null, platform: TRACK_PLATFORM, session_id: sessionId() };
  return request('/api/track', { method: 'POST', data })
    .then((d) => {
      flushTrackQueue();
      return d;
    })
    .catch((e) => {
      if (trackRetryable(e && e.message)) {
        trackQueueSave(trackQueuePush(trackQueueLoad(), { ...data, t: Date.now() }));
      }
    });
}
