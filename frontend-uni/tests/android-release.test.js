import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { APP_VERSION, APP_VERSION_CODE, shouldPromptUpdate } from '../src/services/app-update-policy.js';

const read = (p) => readFileSync(new URL(p, import.meta.url), 'utf8');

describe('Capacitor Android 原生壳发布契约', () => {
  it('shouldPromptUpdate 仅在远端 versionCode 严格大于本地时返回 true', () => {
    expect(APP_VERSION).toMatch(/^\d+\.\d+\.\d+$/);
    expect(APP_VERSION_CODE).toBeGreaterThanOrEqual(10100);
    expect(shouldPromptUpdate(10100, 10200)).toBe(true);
    expect(shouldPromptUpdate(10100, 10100)).toBe(false);
    expect(shouldPromptUpdate(10100, 10000)).toBe(false);
    expect(shouldPromptUpdate(0, 10200)).toBe(false);
    expect(shouldPromptUpdate(10100, null)).toBe(false);
  });

  it('login.vue 在 Capacitor 原生壳内隐藏外部 SSO 跳转并引导直登', () => {
    const src = read('../src/pkgA/user/login.vue');
    expect(src).toContain("import { isNativeApp } from '../../services/native.js';");
    expect(src).toContain('v-if="!isNative"');
    expect(src).toContain('直接输入相同邮箱和密码登录');
  });

  it('Android build.gradle 与 MainActivity 配置正式签名钩子、版本号与返回键保护', () => {
    const gradle = read('../android/app/build.gradle');
    const mainAct = read('../android/app/src/main/java/com/zalize/kaogong/MainActivity.java');
    const manifest = read('../android/app/src/main/AndroidManifest.xml');
    expect(gradle).toContain('versionCode 10100');
    expect(gradle).toContain('versionName "1.1.0"');
    expect(gradle).toContain('keystore.properties');
    expect(mainAct).toContain('OnBackPressedCallback');
    expect(mainAct).toContain('再按一次退出答岸');
    expect(manifest).toContain('android:usesCleartextTraffic="false"');
  });
});
