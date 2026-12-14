import {
  isBlockedBot,
  isEdgeCacheable,
  isUpstreamCacheable,
  edgeTtl,
  cacheFreshness,
  isCacheableContentType,
  serveMode,
  notModified,
  carryLastModified,
  shouldRetryOrigin,
  shouldServeOutage,
} from "./edge-policy.js";

const ORIGIN = "https://kaogong-origin.zalize.com";

export const SECURITY_HEADERS = {
  "Strict-Transport-Security": "max-age=31536000",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "X-Frame-Options": "SAMEORIGIN",
  "Permissions-Policy": "camera=(self), microphone=(), geolocation=(), payment=()",
  "Content-Security-Policy":
    "default-src 'self'; script-src 'self' 'unsafe-inline' https://static.cloudflareinsights.com; " +
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://cdn.dcloud.net.cn; " +
    "font-src 'self' data: https://at.alicdn.com; connect-src 'self' https://cloudflareinsights.com https://account.zalize.com; " +
    "object-src 'none'; base-uri 'self'; frame-ancestors 'self'; form-action 'self'",
};

// 缓存副本在边缘长存 24h：TTL 过期后先回陈旧副本并后台刷新（stale-while-revalidate），
// 后台刷新失败/5xx 时保留旧副本继续兜底（stale-if-error）。
// caches.default 按机房独立、不跨机房复制：副本年龄 = 本机房上次回源至今，
// 部署/预热/purge 只作用于发起请求的那个机房。
const STALE_KEEP = 86400;

// 副本自身 Cache-Control 为长存值，对外输出时改回逻辑 TTL，避免下游/浏览器长缓存
function fromCache(hit, ttl, label, request) {
  // 副本带 origin 内容指纹 ETag：命中条件请求直接 304 空 body，不重传 SSR HTML
  if (
    request &&
    notModified(
      request.headers.get("If-None-Match"),
      request.headers.get("If-Modified-Since"),
      hit.headers.get("ETag"),
      hit.headers.get("Last-Modified")
    )
  ) {
    const h = new Headers();
    for (const k of ["ETag", "Last-Modified"]) {
      const v = hit.headers.get(k);
      if (v) h.set(k, v);
    }
    h.set("Cache-Control", `public, max-age=${ttl}`);
    h.set("X-Edge-Cache", label);
    return new Response(null, { status: 304, headers: h });
  }
  const resp = new Response(hit.body, hit);
  resp.headers.set("Cache-Control", `public, max-age=${ttl}`);
  resp.headers.delete("X-Kg-Cached-At");
  resp.headers.set("X-Edge-Cache", label);
  return resp;
}

// 安全头 + robots 语义：前台直出与后台刷新入缓存的副本共用，保证两条路径逐字节同构
function decorate(resp, pathname) {
  for (const [k, v] of Object.entries(SECURITY_HEADERS)) resp.headers.set(k, v);
  if (pathname.startsWith("/admin") || pathname.startsWith("/api/")) {
    resp.headers.set("X-Robots-Tag", "noindex, nofollow");
  } else {
    resp.headers.delete("X-Robots-Tag");
  }
  return resp;
}

// 长存副本：Cache-Control 为 STALE_KEEP，对外新鲜度由 X-Kg-Cached-At + TTL 判定
function toCacheCopy(body, resp) {
  const copy = new Response(body, resp);
  copy.headers.set("Cache-Control", `public, max-age=${STALE_KEEP}`);
  copy.headers.set("X-Kg-Cached-At", String(Math.floor(Date.now() / 1000)));
  copy.headers.delete("Set-Cookie");
  return copy;
}

// HTML 的 ETag 会被 Cloudflare 前端（Email Obfuscation 内容改写）剥离，
// Last-Modified 是其唯一对客验证器：内容指纹未变时沿用旧副本的 Last-Modified，
// 保证验证器跨副本刷新稳定（If-Modified-Since 不被 TTL 周期性清零）
function stampLastModified(resp, prev) {
  if (!resp.headers.get("Last-Modified")) {
    resp.headers.set(
      "Last-Modified",
      carryLastModified(
        prev && prev.headers.get("ETag"),
        prev && prev.headers.get("Last-Modified"),
        resp.headers.get("ETag"),
        Date.now()
      )
    );
  }
  return resp;
}

// 后台回源刷新副本：200 且 content-type 合法才覆盖，失败保留旧副本（stale-if-error）
async function revalidate(req, cacheKey, pathname, isApi, prev) {
  let upstream;
  try {
    upstream = await fetch(req);
  } catch {
    return;
  }
  const resp = decorate(new Response(upstream.body, upstream), pathname);
  // 内容已下架（404/410 为 origin 确定性答复）：清除旧副本，避免陈旧 200 永久外泄
  if (resp.status === 404 || resp.status === 410) {
    await caches.default.delete(cacheKey);
    return;
  }
  const ctOk = isCacheableContentType(pathname, isApi, resp.headers.get("content-type"));
  const ccOk = isUpstreamCacheable(resp.headers.get("cache-control"), resp.headers.get("vary"));
  if (resp.status !== 200 || !ctOk || !ccOk) return;
  await caches.default.put(cacheKey, toCacheCopy(resp.body, stampLastModified(resp, prev)));
}

// 自包含品牌 503：origin 重启窗口内无副本可退时的临时不可用页，
// Retry-After + meta refresh 自动重试，不入任何缓存
function outageResponse() {
  const html =
    '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">' +
    '<meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<meta name="color-scheme" content="light dark">' +
    '<meta name="robots" content="noindex">' +
    '<meta http-equiv="refresh" content="30"><title>服务暂时不可用 - 答岸</title>' +
    '<link rel="icon" type="image/svg+xml" href="/lp-assets/logo.svg">' +
    "<style>:root{--bg:#ffffff;--bg-soft:#f5f8fd;--border:rgba(15,23,42,.08);--text:#0f172a;--ink-2:#475569;--brand:#2e5bff;--brand-h:#1e44d9}" +
    "@media(prefers-color-scheme:dark){:root{--bg:#0d111a;--bg-soft:#131926;--border:rgba(238,242,250,.09);--text:#eef2fa;--ink-2:#b4bfd4;--brand:#4f7aff;--brand-h:#6d91ff}.wm{filter:brightness(0) invert(1)}}" +
    "*{box-sizing:border-box}body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;padding:24px;" +
    "font-family:Inter,-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',system-ui,sans-serif;background:var(--bg);color:var(--text)}" +
    ".box{width:100%;max-width:460px;padding:38px 30px;border-radius:24px;background:var(--bg-soft);border:1px solid var(--border);text-align:center}" +
    ".brand{display:inline-flex;align-items:center;gap:10px;text-decoration:none;margin-bottom:22px}" +
    ".logo{width:34px;height:28px;object-fit:contain;display:block}.wm{height:22px;width:auto;display:block;margin-top:2px}" +
    ".code{font-size:13px;font-weight:600;letter-spacing:.08em;color:var(--brand);margin:0 0 8px}" +
    "h1{font-size:22px;font-weight:600;margin:0 0 10px}p{margin:0 0 24px;font-size:14.5px;line-height:1.65;color:var(--ink-2)}" +
    ".acts{display:flex;flex-wrap:wrap;gap:10px;justify-content:center}" +
    ".btn{display:inline-flex;align-items:center;justify-content:center;padding:10px 22px;border-radius:999px;font-size:14.5px;font-weight:500;text-decoration:none}" +
    ".btn-p{background:var(--brand);color:#fff}.btn-p:hover{background:var(--brand-h)}" +
    ".btn-s{background:var(--bg);color:var(--text);border:1px solid var(--border)}</style>" +
    '</head><body><main class="box">' +
    '<a class="brand" href="/" aria-label="答岸 首页">' +
    '<img class="logo" src="/lp-assets/logo.svg" width="34" height="28" alt="" aria-hidden="true">' +
    '<img class="wm" src="/lp-assets/daan-wordmark.svg" width="40" height="22" alt="答岸"></a>' +
    '<p class="code">503</p><h1>服务暂时不可用</h1>' +
    "<p>服务正在更新恢复中，页面将在 30 秒后自动重试。</p>" +
    '<div class="acts"><a class="btn btn-p" href="/">回到官网首页</a>' +
    '<a class="btn btn-s" href="/app/">打开答岸刷题</a></div></main></body></html>';
  const resp = new Response(html, {
    status: 503,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Retry-After": "30",
      "Cache-Control": "no-store",
      "X-Edge-Outage": "1",
    },
  });
  for (const [k, v] of Object.entries(SECURITY_HEADERS)) resp.headers.set(k, v);
  return resp;
}

function apiOutageResponse() {
  const resp = new Response(JSON.stringify({ detail: "服务暂时不可用，请稍后重试" }), {
    status: 503,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Retry-After": "5",
      "Cache-Control": "no-store",
      "X-Edge-Outage": "1",
      "X-Robots-Tag": "noindex, nofollow",
    },
  });
  for (const [k, v] of Object.entries(SECURITY_HEADERS)) resp.headers.set(k, v);
  return resp;
}

export async function onRequest({ request, env, waitUntil }) {
  const url = new URL(request.url);
  if (isBlockedBot(url.pathname, request.headers.get("User-Agent"))) {
    return new Response("Forbidden", { status: 403 });
  }
  const cacheable = isEdgeCacheable(
    request.method,
    url.pathname,
    request.headers.has("Authorization"),
    url.searchParams.has("uid"),
    request.headers.has("Origin")
  );
  const isApi = url.pathname.startsWith("/api/");
  const ttl = edgeTtl(url.pathname);
  // 副本按 STALE_KEEP 长存，逻辑新鲜度由 X-Kg-Cached-At 判定：
  // TTL 内直接 HIT；过期且有副本先回陈旧副本并后台刷新（swr）；无副本才同步回源。
  let stale = null;
  let mode = "fetch";
  if (cacheable) {
    const hit = await caches.default.match(request.url);
    const cachedAt = hit && hit.headers.get("X-Kg-Cached-At");
    mode = serveMode(!!hit, cacheFreshness(cachedAt, Date.now() / 1000, ttl));
    if (mode === "hit") return fromCache(hit, ttl, "HIT", request);
    stale = hit;
  }
  const req = new Request(ORIGIN + url.pathname + url.search, request);
  req.headers.set("X-Forwarded-Host", url.hostname);
  // 回源模式头：origin 访问日志据此区分用户可见回源（miss/pass/retry）与
  // 后台刷新（swr，失败无用户影响），供事后审计 5xx 是否真实外泄
  req.headers.set("X-Kg-Fetch", cacheable ? "miss" : "pass");
  if (cacheable) {
    // 仅可缓存路径剥离条件头与个人凭证：确保拿到无个性化 200 全量建立副本；
    // 非缓存路径（如 /admin/static/*、/api/* 非白名单）保留条件头让 origin 正常返 304
    req.headers.delete("If-None-Match");
    req.headers.delete("If-Modified-Since");
    req.headers.delete("Cookie");
    req.headers.delete("Authorization");
  }
  // 显式透传真实客户端 IP/UA：Workers 出网会重写 CF-Connecting-IP，
  // 自定义头不受影响，供 origin 访问日志与 slow_load 归因使用
  const clientIp = request.headers.get("CF-Connecting-IP");
  if (clientIp) req.headers.set("X-Kg-Ip", clientIp);
  const clientUa = request.headers.get("User-Agent");
  if (clientUa) req.headers.set("X-Kg-Ua", clientUa);
  // 共享密钥头：origin Caddy 只放行带此头的请求，拒绝绕过边缘缓存的直连爬虫
  if (env.KG_EDGE_KEY) req.headers.set("X-Kg-Edge", env.KG_EDGE_KEY);
  // stale-while-revalidate：立即回陈旧副本，后台回源刷新，用户不等待 origin 长尾
  if (mode === "swr") {
    req.headers.set("X-Kg-Fetch", "swr");
    waitUntil(revalidate(req, request.url, url.pathname, isApi, stale));
    return fromCache(stale, ttl, "REVALIDATE", request);
  }
  // 无副本 MISS 且 origin 处于容器重启窗口（fetch 异常/502–504）时单次退避重试：
  // 深页无边缘副本可退，不重试则 5xx 直漏给用户/爬虫
  let upstream = null;
  for (let attempt = 0; ; attempt++) {
    let status = 0;
    try {
      const r = attempt === 0 ? req : new Request(req);
      if (attempt > 0) r.headers.set("X-Kg-Fetch", "retry");
      upstream = await fetch(r);
      status = upstream.status;
    } catch (e) {
      if (stale) return fromCache(stale, ttl, "STALE", request);
      if (!shouldRetryOrigin(request.method, 0, !!stale, attempt)) {
        if (shouldServeOutage(request.method, url.pathname, 0, !!stale)) return outageResponse();
        if (isApi) return apiOutageResponse();
        throw e;
      }
      upstream = null;
    }
    if (upstream && stale && status >= 500) return fromCache(stale, ttl, "STALE", request);
    if (upstream && !shouldRetryOrigin(request.method, status, !!stale, attempt)) {
      if (shouldServeOutage(request.method, url.pathname, status, !!stale)) {
        if (upstream.body) waitUntil(upstream.body.cancel().catch(() => {}));
        return outageResponse();
      }
      break;
    }
    if (upstream && upstream.body) waitUntil(upstream.body.cancel().catch(() => {}));
    await new Promise((r) => setTimeout(r, 1200));
  }
  const resp = decorate(new Response(upstream.body, upstream), url.pathname);
  const ctOk = isCacheableContentType(url.pathname, isApi, resp.headers.get("content-type"));
  const ccOk = isUpstreamCacheable(resp.headers.get("cache-control"), resp.headers.get("vary"));
  if (cacheable && resp.status === 200 && ctOk && ccOk) {
    stampLastModified(resp, stale);
    const [body, cacheBody] = resp.body.tee();
    waitUntil(caches.default.put(request.url, toCacheCopy(cacheBody, resp)));
    // 无副本但 origin 新鲜响应指纹与客户端持有一致：仍可 304（body 已 tee 入缓存）
    if (
      notModified(
        request.headers.get("If-None-Match"),
        request.headers.get("If-Modified-Since"),
        resp.headers.get("ETag"),
        resp.headers.get("Last-Modified")
      )
    ) {
      const h = new Headers();
      for (const k of ["ETag", "Last-Modified"]) {
        const v = resp.headers.get(k);
        if (v) h.set(k, v);
      }
      h.set("Cache-Control", `public, max-age=${ttl}`);
      h.set("X-Edge-Cache", "MISS");
      waitUntil(body.pipeTo(new WritableStream()));
      return new Response(null, { status: 304, headers: h });
    }
    const out = new Response(body, resp);
    out.headers.set("Cache-Control", `public, max-age=${ttl}`);
    out.headers.set("X-Edge-Cache", "MISS");
    return out;
  }
  return resp;
}
