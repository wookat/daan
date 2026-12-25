// Capacitor Android 原生壳轻量版本检查：每自然日静默请求一次 /api/app/version，
// 同时支持「我的」页手动触发（manual: true）；发现新版时弹窗经系统浏览器下载覆盖安装。
import { BASE_URL } from '../api/client.js';
import { isNativeApp, openExternalUrlNative } from './native.js';
import { APP_VERSION, APP_VERSION_CODE, shouldPromptUpdate } from './app-update-policy.js';

export { APP_VERSION, APP_VERSION_CODE, shouldPromptUpdate };

export async function checkNativeAppUpdate(opts = {}) {
  const manual = !!(opts && opts.manual);
  if (!isNativeApp() || typeof window === 'undefined') return false;
  try {
    const day = new Date(Date.now() + 8 * 3600e3).toISOString().slice(0, 10);
    if (!manual && localStorage.getItem('kg_app_upd_day') === day) return false;
    const resp = await fetch((BASE_URL || 'https://kaogong.zalize.com') + '/api/app/version', {
      cache: 'no-store',
    });
    if (!resp.ok) {
      if (manual) uni.showToast({ title: '检查更新失败，请稍后重试', icon: 'none' });
      return false;
    }
    const data = await resp.json();
    const info = data && data.android;
    localStorage.setItem('kg_app_upd_day', day);
    if (!info || !shouldPromptUpdate(APP_VERSION_CODE, info.version_code)) {
      if (manual) uni.showToast({ title: `当前已是最新版本 v${APP_VERSION}`, icon: 'none' });
      return false;
    }
    const url = info.download_url || info.fallback_url;
    if (!url) return false;
    const ver = info.version ? ` v${info.version}` : '';
    const notes = info.notes ? `\n\n更新内容：${info.notes}` : '';
    uni.showModal({
      title: `发现答岸新版本${ver}`,
      content: `当前版本 v${APP_VERSION}，建议下载新安装包覆盖更新（本地数据保留）。${notes}`,
      confirmText: '立即下载',
      cancelText: '稍后再说',
      success: (res) => {
        if (res && res.confirm) {
          openExternalUrlNative(url);
        }
      },
    });
    return true;
  } catch (e) {
    if (manual) uni.showToast({ title: '检查更新失败，请检查网络', icon: 'none' });
    return false;
  }
}
