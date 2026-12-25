import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { APP_VERSION, APP_VERSION_CODE, shouldPromptUpdate } from '../src/services/app-update-policy.js';

const read = (p) => readFileSync(new URL(p, import.meta.url), 'utf8');

describe('Capacitor Android 原生壳发布契约', () => {
  it('shouldPromptUpdate 仅在远端 versionCode 严格大于本地时返回 true', () => {
    expect(APP_VERSION).toBe('1.2.0');
    expect(APP_VERSION_CODE).toBe(10200);
    expect(shouldPromptUpdate(10200, 10300)).toBe(true);
    expect(shouldPromptUpdate(10200, 10200)).toBe(false);
    expect(shouldPromptUpdate(10200, 10100)).toBe(false);
    expect(shouldPromptUpdate(0, 10200)).toBe(false);
    expect(shouldPromptUpdate(10200, null)).toBe(false);
  });

  it('login.vue 在 Capacitor 原生壳内隐藏外部 SSO 跳转并引导直登', () => {
    const src = read('../src/pkgA/user/login.vue');
    expect(src).toContain("import { isNativeApp } from '../../services/native.js';");
    expect(src).toContain('v-if="!isNative"');
    expect(src).toContain('直接输入相同邮箱和密码登录');
  });

  it('Android build.gradle 与 MainActivity 配置正式签名、v1.2.0、状态栏同步、触感与分层返回键', () => {
    const gradle = read('../android/app/build.gradle');
    const mainAct = read('../android/app/src/main/java/com/zalize/kaogong/MainActivity.java');
    const manifest = read('../android/app/src/main/AndroidManifest.xml');
    expect(gradle).toContain('versionCode 10200');
    expect(gradle).toContain('versionName "1.2.0"');
    expect(gradle).toContain('keystore.properties');
    expect(mainAct).toContain('OnBackPressedCallback');
    expect(mainAct).toContain('__daanConsumeBack');
    expect(mainAct).toContain('DaanNative');
    expect(mainAct).toContain('setSystemBars');
    expect(mainAct).toContain('openExternalUrl');
    expect(mainAct).toContain('performHapticFeedback');
    expect(mainAct).toContain('再按一次退出答岸');
    expect(manifest).toContain('android:usesCleartextTraffic="false"');
  });

  it('前端原生桥接接入：深浅色同步系统栏、练习页返回键优先关草稿本/弹窗、我的页支持手动检查更新', () => {
    const theme = read('../src/services/theme.js');
    const update = read('../src/services/app-update.js');
    const practice = read('../src/pages/practice/practice.vue');
    const profile = read('../src/pages/profile/profile.vue');
    expect(theme).toContain('syncNativeSystemBars(dark, bgHex)');
    expect(update).toContain('openExternalUrlNative(url)');
    expect(update).toContain('manual');
    expect(practice).toContain('registerNativeBackHandler');
    expect(practice).toContain('hapticNative(');
    expect(profile).toContain('checkAppUpdate');
    expect(profile).toContain('openExternalUrlNative(url)');
  });
});
