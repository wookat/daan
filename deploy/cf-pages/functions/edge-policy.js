// 边缘决策纯函数：与 [[path]].js 的 IO 编排分离，可被 vitest 直接单测。

// /tiku* 为纯公开 SEO 页族（不随登录态/UA 变化），在边缘缓存 5 分钟，
// 避免每个请求（含爬虫抓取）穿透到共享 origin 产生长尾 TTFB；
// /tiku/q/* 单题静态化程度高，边缘缓存 1 小时以吸收突发爬虫与长尾请求。
export const EDGE_CACHE_TTL = 300;
export const TIKU_Q_EDGE_CACHE_TTL = 3600;

// uid 无关的公开只读 API（响应确定、不随登录态变化），短 TTL 边缘缓存，
// 屏蔽共享 origin 的长尾抖动；带 Authorization/uid 的请求一律绕过。
export const API_EDGE_CACHE_TTL = 60;

// 题目配图（/qimg/*）：按 hash/题号静态落盘，边缘缓存 24h
export const QIMG_EDGE_CACHE_TTL = 86400;

export const API_CACHE_ALLOWLIST = new Set([
  "/api/announcement",
  "/api/question_counts",
  "/api/daily_set",
  "/api/submodules",
  "/api/real_filters",
  "/api/papers",
  "/api/comments/plaza",
  "/api/search",
  "/api/shenlun/questions",
  "/api/shenlun/filters",
  "/api/shenlun/materials",
  "/api/shenlun/hotspots",
  "/api/shizheng/daily",
  "/api/exam/templates",
  "/api/access_info",
  "/api/push/pubkey",
]);

// uid 无关公开 GET 的路径参数型端点（严格限定纯数字 ID，避免未来个人子路径被误缓存）
export const API_CACHE_PREFIXES = ["/api/search/question/", "/api/shenlun/questions/"];
const API_CACHE_PATTERNS = [/^\/api\/search\/question\/\d+$/, /^\/api\/shenlun\/questions\/\d+$/];

// app 壳静态件（构建产物直出，uid 无关）：短 TTL 缓存，争用/重启窗口有
// stale 副本可退；sw.js 新版生效延迟被 TTL 上界约束（浏览器对 SW 主脚本的
// 更新检查默认绕过浏览器 HTTP 缓存，但不绕过 CDN）。
export const SHELL_CACHE_ALLOWLIST = new Set(["/sw.js", "/precache.json"]);

// 无获客价值的商业 SEO 爬虫与 AI 训练抓取器：每条 /tiku/q/* URL 各异使边缘缓存失效，
// 全部穿透共享 origin SSR；在边缘直接 403，但放行极少数强缓存的高密度知识总纲页
// （/robots.txt、/llms.txt、/llms-full.txt、/tiku/guide/*），兼顾 GEO AI 引用与源站抗压。
// 保留 Googlebot / Bingbot / Baiduspider / Sogou / Yisou / OAI-SearchBot / PerplexityBot / Google-Extended 全站搜索索引。
const BLOCKED_BOT_UA = /awariobot|semrushbot|ahrefsbot|mj12bot|dotbot|petalbot|gptbot|reflectionbot|claudebot|bytespider|ccbot|amazonbot|meta-externalagent/i;
const AI_HUB_PATHS = new Set(["/robots.txt", "/llms.txt", "/llms-full.txt"]);

export function isBlockedBot(pathname, ua) {
  if (
    AI_HUB_PATHS.has(pathname) ||
    pathname.startsWith("/tiku/guide/") ||
    pathname.startsWith("/tiku/shenlun/")
  ) {
    return false;
  }
  return BLOCKED_BOT_UA.test(ua || "");
}

export function isEdgeCacheable(method, pathname, hasAuth, hasUid, hasOrigin = false) {
  if (method !== "GET") return false;
  if (pathname.startsWith("/tiku")) return true;
  // /s/* 分享落地页：输出仅依赖 sid（OG + 跳 SPA），动态内容都在 SPA 内走 API
  if (pathname.startsWith("/s/")) return true;
  if (pathname.startsWith("/p/")) return true;
  if (pathname.startsWith("/sitemap") || pathname === "/robots.txt" || pathname === "/llms.txt" || pathname === "/llms-full.txt") return true;
  if (SHELL_CACHE_ALLOWLIST.has(pathname)) return true;
  if (pathname.startsWith("/qimg/")) return true;
  // 跨源请求（如 Capacitor App 带 Origin 头）绕过公共 caches.default，避免无 CORS 头缓存污染
  if (hasAuth || hasUid || hasOrigin) return false;
  return API_CACHE_ALLOWLIST.has(pathname) || API_CACHE_PATTERNS.some((re) => re.test(pathname));
}

// 尊重上游显式私有/禁缓存声明（private / no-store 或 Vary: Cookie / Authorization 不入公共缓存）
export function isUpstreamCacheable(cacheControl, vary) {
  if (/\b(private|no-store)\b/i.test(cacheControl || "")) return false;
  if (/\b(cookie|authorization)\b/i.test(vary || "")) return false;
  return true;
}

export function edgeTtl(pathname) {
  if (pathname.startsWith("/qimg/")) return QIMG_EDGE_CACHE_TTL;
  if (pathname.startsWith("/tiku/q/")) return TIKU_Q_EDGE_CACHE_TTL;
  return pathname.startsWith("/api/") || SHELL_CACHE_ALLOWLIST.has(pathname)
    ? API_EDGE_CACHE_TTL
    : EDGE_CACHE_TTL;
}

// 副本按 STALE_KEEP 长存，逻辑新鲜度由 X-Kg-Cached-At 判定：
// TTL 内 'hit'；过期 'stale'（回源，origin 5xx/不可达时才回退该陈旧副本）。
export function cacheFreshness(cachedAt, nowSec, ttl) {
  return nowSec - Number(cachedAt || 0) <= ttl ? "hit" : "stale";
}

// stale-while-revalidate：有副本且 TTL 内直接 HIT；过期先回陈旧副本并后台回源刷新（swr）；
// 无副本才同步回源（fetch）。
export function serveMode(hasCopy, freshness) {
  if (!hasCopy) return "fetch";
  return freshness === "hit" ? "hit" : "swr";
}

// 条件请求评估（RFC 9110）：If-None-Match 优先于 If-Modified-Since；
// ETag 弱比较（忽略 W/ 前缀），支持逗号列表与 `*`。
export function notModified(ifNoneMatch, ifModifiedSince, etag, lastModified) {
  const weak = (v) => (v || "").trim().replace(/^W\//, "");
  if (ifNoneMatch) {
    if (!etag) return false;
    if (ifNoneMatch.trim() === "*") return true;
    return ifNoneMatch.split(",").some((v) => weak(v) === weak(etag));
  }
  if (!ifModifiedSince || !lastModified) return false;
  const ims = Date.parse(ifModifiedSince);
  const lm = Date.parse(lastModified);
  return Number.isFinite(ims) && Number.isFinite(lm) && lm <= ims;
}

// 副本刷新时的 Last-Modified 延续：内容指纹（origin ETag）未变则沿用旧副本的
// Last-Modified，保证验证器跨刷新稳定（HTML 的 ETag 被 CF 前端剥离，
// If-Modified-Since 是其唯一对客验证器）；指纹变化或缺失则取本次回源时刻。
export function carryLastModified(prevEtag, prevLm, newEtag, now) {
  const weak = (v) => (v || "").trim().replace(/^W\//, "");
  if (prevEtag && prevLm && newEtag && weak(prevEtag) === weak(newEtag)) return prevLm;
  return new Date(now).toUTCString();
}

// 无副本 MISS 同步回源时的单次重试判定：origin 容器重启窗口（秒级）内
// fetch 异常（status 传 0）或 502/503/504 直漏给客户端/爬虫；有陈旧副本
// 走 stale-if-error 不重试。仅 GET/HEAD（无副作用）且首次尝试才重试。
export function shouldRetryOrigin(method, status, hasStale, attempt) {
  if (attempt !== 0 || hasStale) return false;
  if (method !== "GET" && method !== "HEAD") return false;
  return status === 0 || (status >= 502 && status <= 504);
}

// 重试耗尽后的临时不可用判定：无副本可退的页面请求（非 /api）在 origin
// 重启窗口内不透传裸 5xx，改由边缘出品牌 503 + Retry-After（对爬虫是
// 正确的临时不可用语义，对用户给自动重试出路）。/api 保持 JSON 契约透传。
export function shouldServeOutage(method, pathname, status, hasStale) {
  if (method !== "GET" && method !== "HEAD") return false;
  if (pathname.startsWith("/api/")) return false;
  if (hasStale) return false;
  return status === 0 || (status >= 502 && status <= 504);
}

export function isCacheableContentType(pathname, isApi, contentType) {
  const ct = contentType || "";
  if (pathname.startsWith("/qimg/")) return ct.startsWith("image/");
  if (pathname === "/sw.js") return ct.includes("javascript");
  if (pathname === "/precache.json") return ct.includes("json");
  if (pathname.startsWith("/sitemap") || pathname === "/robots.txt" || pathname === "/llms.txt" || pathname === "/llms-full.txt") {
    return ct.includes("xml") || ct.includes("text/plain") || ct.includes("text/markdown");
  }
  return ct.includes(isApi ? "application/json" : "text/html");
}
