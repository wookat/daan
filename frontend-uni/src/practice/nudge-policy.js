// 完成页登录/推送引导的展示频控：单次曝光后冷却 7 天，避免每次交卷反复打扰同一用户。
export const NUDGE_COOLDOWN_MS = 7 * 24 * 3600 * 1000;

export function isNudgeCoolingDown(lastShownAt, now = Date.now(), cooldownMs = NUDGE_COOLDOWN_MS) {
  const ts = Number(lastShownAt || 0);
  if (!Number.isFinite(ts) || ts <= 0) return false;
  const diff = now - ts;
  return diff >= 0 && diff < cooldownMs;
}
