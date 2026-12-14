// Zalize 统一账号中心站换票纯工具（无 uni-app 条件编译指令，供 client.js 与单测共用）
export const ACCOUNT_TOKEN_URL = 'https://account.zalize.com/api/auth/token';

/**
 * 浏览器直向中心站换取短命 EdDSA JWT（遵循 account.zalize.com 官方接入协议，credentials:'include'）。
 * 返回值语义：
 * - 非空字符串：中心站已登录，拿到 JWT
 * - null：中心站明确 401/403 或无 token（未登录统一账号）
 * - undefined：网络/跨域/超时异常，调用方可回退服务端 Cookie 换票
 */
export async function fetchCentralSsoToken(timeoutMs = 6000) {
  if (typeof fetch !== 'function') return undefined;
  const ctrl = typeof AbortController === 'function' ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
  try {
    const res = await fetch(ACCOUNT_TOKEN_URL, {
      method: 'GET',
      credentials: 'include',
      headers: { Accept: 'application/json' },
      signal: ctrl ? ctrl.signal : undefined,
    });
    if (res.status === 401 || res.status === 403) return null;
    if (!res.ok) return undefined;
    const data = await res.json().catch(() => null);
    const tok = data && typeof data.token === 'string' ? data.token.trim() : '';
    return tok || null;
  } catch (e) {
    return undefined;
  } finally {
    if (timer) clearTimeout(timer);
  }
}
