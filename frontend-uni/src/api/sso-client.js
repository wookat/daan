// Zalize 统一账号中心站换票纯工具（无 uni-app 条件编译指令，供 client.js 与单测共用）
export const ACCOUNT_TOKEN_URL = 'https://account.zalize.com/api/auth/token';

/**
 * 带细分状态的中心站换票结果：
 * - { status: 'ok', token }：已登录且拿到 JWT
 * - { status: 'unauth', httpStatus }：明确未登录（401/403 或 200 空 token）
 * - { status: 'upstream_error', httpStatus }：中心站 5xx 等服务端故障，不应触发跳转死循环
 * - { status: 'network_error' }：网络/CORS/超时异常，调用方可回退服务端 Cookie 换票
 */
export async function fetchCentralSsoTokenDetailed(timeoutMs = 6000) {
  if (typeof fetch !== 'function') return { status: 'network_error' };
  const ctrl = typeof AbortController === 'function' ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
  try {
    const res = await fetch(ACCOUNT_TOKEN_URL, {
      method: 'GET',
      credentials: 'include',
      headers: { Accept: 'application/json' },
      signal: ctrl ? ctrl.signal : undefined,
    });
    if (res.status === 401 || res.status === 403) return { status: 'unauth', httpStatus: res.status };
    if (res.status >= 500) return { status: 'upstream_error', httpStatus: res.status };
    if (!res.ok) return { status: 'network_error', httpStatus: res.status };
    const data = await res.json().catch(() => null);
    const tok = data && typeof data.token === 'string' ? data.token.trim() : '';
    return tok ? { status: 'ok', token: tok } : { status: 'unauth', httpStatus: res.status };
  } catch (e) {
    return { status: 'network_error' };
  } finally {
    if (timer) clearTimeout(timer);
  }
}

/**
 * 浏览器直向中心站换取短命 EdDSA JWT（遵循 account.zalize.com 官方接入协议，credentials:'include'）。
 * 返回值语义（向后兼容）：
 * - 非空字符串：中心站已登录，拿到 JWT
 * - null：中心站明确 401/403 或无 token（未登录统一账号）
 * - undefined：网络/跨域/超时/5xx 异常，调用方可回退服务端 Cookie 换票
 */
export async function fetchCentralSsoToken(timeoutMs = 6000) {
  const r = await fetchCentralSsoTokenDetailed(timeoutMs);
  if (r.status === 'ok') return r.token;
  if (r.status === 'unauth') return null;
  return undefined;
}
