<template>
  <view class="page">
    <view class="auth-shell">
      <view class="hero">
        <view class="hero-brand">
          <image class="hero-logo-g" src="/static/brand/daan.svg" mode="aspectFit" aria-hidden="true" />
          <image class="hero-wordmark" src="/static/brand/daan-wordmark.svg" mode="aspectFit" aria-label="答岸" />
        </view>
        <text class="hero-s">登录后错题、做题记录多端同步，本机记录自动合并</text>
        <view class="hero-pts">
          <view class="hero-pt"><l-icon name="circle-check" :size="16" tone="brand" /><text class="hero-pt-t">15.9 万+ 去重行测题 · 594 套历年真题整卷</text></view>
          <view class="hero-pt"><l-icon name="circle-check" :size="16" tone="brand" /><text class="hero-pt-t">电脑 / iPad 双栏与手机全端实时同步</text></view>
          <view class="hero-pt"><l-icon name="circle-check" :size="16" tone="brand" /><text class="hero-pt-t">花生十三六步法讲解与防遗忘错题本</text></view>
        </view>
      </view>

      <kg-card class="card auth-card">
        <wd-segmented ref="seg" :value="modeLabel" :options="modeOpts" class="seg" @change="onModeChange" />

        <view class="field">
          <wd-input
            v-model="email"
            label="邮箱"
            label-width="72px"
            type="text"
            inputmode="email"
            maxlength="128"
            placeholder="请输入邮箱"
            clearable
            :error="!!fieldErr.email"
            @blur="checkEmail"
            @input="fieldErr.email = ''"
          />
          <text v-if="fieldErr.email" class="ferr" role="alert">{{ fieldErr.email }}</text>
        </view>
        <view class="field">
          <wd-input
            v-model="password"
            label="密码"
            label-width="72px"
            show-password
            maxlength="64"
            placeholder="6-64 位密码"
            :error="!!fieldErr.password"
            @blur="checkPassword"
            @input="fieldErr.password = ''"
            @confirm="mode === 'login' && submit()"
          />
          <text v-if="fieldErr.password" class="ferr" role="alert">{{ fieldErr.password }}</text>
        </view>
        <view v-if="mode === 'register'" class="field">
          <wd-input
            v-model="password2"
            label="确认密码"
            label-width="72px"
            show-password
            maxlength="64"
            placeholder="再次输入密码"
            :error="!!fieldErr.password2"
            @blur="checkPassword2"
            @input="fieldErr.password2 = ''"
            @confirm="submit"
          />
          <text v-if="fieldErr.password2" class="ferr" role="alert">{{ fieldErr.password2 }}</text>
        </view>
        <view v-if="mode === 'register'" class="field">
          <wd-input v-model="nickname" label="昵称" label-width="72px" maxlength="20" placeholder="选填，给自己起个名字" clearable />
        </view>

        <kg-button variant="primary" size="lg" block :disabled="busy" :loading="busy" class="primary" @click="submit">
          {{ mode === 'login' ? '登录' : '注册并合并本机记录' }}
        </kg-button>
        <!-- #ifdef H5 -->
        <kg-button v-if="!isNative" variant="secondary" size="lg" block :disabled="busy" class="sso" @click="ssoLogin(false)">统一账号一键登录</kg-button>
        <text v-if="!isNative" class="note">已在 account.zalize.com 注册？请直接点「统一账号一键登录」，本机记录自动合并</text>
        <text v-else class="note">已在 account.zalize.com 注册？直接输入相同邮箱和密码登录，即可云端同步全端记录</text>
        <!-- #endif -->
        <view v-if="err" :key="errKey" class="errbox kg-nudge-box">
          <text class="err" role="alert">{{ err }}</text>
          <kg-button v-if="errSwitchLogin" variant="text" size="sm" @click="switchToLogin">直接用此邮箱登录 ›</kg-button>
          <!-- #ifdef H5 -->
          <kg-button v-if="errSwitchSso && !isNative" variant="text" size="sm" @click="ssoLogin(false)">立即使用统一账号一键登录 ›</kg-button>
          <!-- #endif -->
        </view>
      </kg-card>
    </view>
  </view>
</template>

<script>
import { authLogin, authRegister, authSso, clearApiSnapCache, getToken, mergeAnon, setAuth, trackEvent } from '../../api/api.js';
// #ifdef H5
import { fetchCentralSsoToken, fetchCentralSsoTokenDetailed } from '../../api/client.js';
// #endif
import { flushOfflineQueue, migrateLocalProgressUid, migrateOfflineUid } from '../../services/offline.js';
import { isNativeApp } from '../../services/native.js';
import { segResizeMixin } from '../../utils/seg-resize.js';
import { toastOk, humanErrorText } from '../../utils/toast.js';
const MERGE_FAIL_TIP = '已登录，但本机记录合并失败；退出后重新登录会再次合并';

const MODE_OPTS = [
  { label: '登录', value: 'login' },
  { label: '注册', value: 'register' },
];

export default {
  mixins: [segResizeMixin],
  data() {
    return {
      mode: 'login',
      email: '',
      password: '',
      password2: '',
      nickname: '',
      busy: false,
      err: '',
      errKey: 0,
      errSwitchLogin: false,
      errSwitchSso: false,
      fieldErr: { email: '', password: '', password2: '' },
    };
  },
  computed: {
    isNative() {
      return isNativeApp();
    },
    modeOpts() {
      return MODE_OPTS.map((o) => o.label);
    },
    modeLabel() {
      return (MODE_OPTS.find((o) => o.value === this.mode) || MODE_OPTS[0]).label;
    },
  },
  onLoad(opts) {
    // 统一账号回流：ssoLogin 未登录时跳 account.zalize.com?redirect=回本页带 sso=1，回来后仅自动重试一次（防 cookie 被禁陷入死循环）
    if (opts && opts.sso === '1') {
      this.ssoLogin(true);
      return;
    }
    // #ifdef H5
    // 已在中心站登录后进入答岸登录页时，自动检测并完成免密单点登录，不再让用户重复输入账号密码
    this.probeExistingSso();
    // #endif
  },
  // #ifdef H5
  onReady() {
    this.$nextTick(() => this.patchInputAttrs());
  },
  // #endif
  onUnload() {
    if (this._leaveTimer) { clearTimeout(this._leaveTimer); this._leaveTimer = null; }
  },
  methods: {
    leave() {
      // H5 的 navigateBack 只是 history.go(-1) 且永不 fail：深链/刷新直达（页面栈仅 1 页）时会停在登录页
      if (getCurrentPages().length > 1) uni.navigateBack({ fail: () => uni.switchTab({ url: '/pages/home/home' }) });
      else uni.switchTab({ url: '/pages/home/home' });
    },
    onModeChange(opt) {
      const o = MODE_OPTS.find((x) => x.label === (opt && opt.value));
      if (o) {
        this.mode = o.value;
        this.err = '';
        this.errSwitchLogin = false;
        this.errSwitchSso = false;
        this.fieldErr = { email: '', password: '', password2: '' };
        // #ifdef H5
        this.$nextTick(() => this.patchInputAttrs());
        // #endif
      }
    },
    switchToLogin() {
      this.mode = 'login';
      this.err = '';
      this.errSwitchLogin = false;
      this.errSwitchSso = false;
      this.fieldErr = { email: '', password: '', password2: '' };
      // #ifdef H5
      this.$nextTick(() => this.patchInputAttrs());
      // #endif
    },
    setErr(msg, switchLogin = false, switchSso = false) {
      this.err = msg;
      this.errSwitchLogin = switchLogin;
      this.errSwitchSso = switchSso;
      this.errKey += 1;
    },
    // #ifdef H5
    patchInputAttrs() {
      // iPadOS / iOS Safari 会对默认 type="text" 启用首字母大写与自动更正，易导致邮箱或明文密码校验失败
      if (typeof document === 'undefined') return;
      const inputs = document.querySelectorAll('.auth-card input');
      inputs.forEach((el, i) => {
        el.setAttribute('autocapitalize', 'off');
        el.setAttribute('autocorrect', 'off');
        el.setAttribute('spellcheck', 'false');
        if (i === 0) el.setAttribute('autocomplete', 'email');
        else if (i === 1) el.setAttribute('autocomplete', this.mode === 'register' ? 'new-password' : 'current-password');
        else if (i === 2 && this.mode === 'register') el.setAttribute('autocomplete', 'new-password');
      });
    },
    async probeExistingSso() {
      if (typeof window === 'undefined' || typeof location === 'undefined') return;
      if (getToken()) return;
      const host = String(location.hostname || '').toLowerCase();
      if (host !== 'zalize.com' && !host.endsWith('.zalize.com')) return;
      try {
        if (window.sessionStorage && window.sessionStorage.getItem('kgExplicitLogout') === '1') return;
      } catch (e) { /* ignore */ }
      const tok = await fetchCentralSsoToken(5000);
      if (tok && !this.busy && !getToken()) this.ssoLogin(true, tok);
    },
    // #endif
    checkEmail() {
      const mail = (this.email || '').trim();
      if (mail !== this.email) this.email = mail;
      this.fieldErr.email = /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(mail) ? '' : '请输入正确的邮箱地址';
      return !this.fieldErr.email;
    },
    checkPassword() {
      this.fieldErr.password = this.password.length < 6 ? '密码至少 6 位' : '';
      return !this.fieldErr.password;
    },
    checkPassword2() {
      this.fieldErr.password2 = this.password2 === this.password ? '' : '两次输入的密码不一致';
      return !this.fieldErr.password2;
    },
    async ssoLogin(fromCallback = false, prefetchedToken = '') {
      const isCallback = fromCallback === true;
      this.err = '';
      this.errSwitchSso = false;
      this.busy = true;
      // #ifdef H5
      try { window.sessionStorage && window.sessionStorage.removeItem('kgExplicitLogout'); } catch (e) { /* ignore */ }
      // #endif
      try {
        const anon = uni.getStorageSync('anonUid') || '';
        let centralToken = typeof prefetchedToken === 'string' ? prefetchedToken : '';
        // #ifdef H5
        if (!centralToken) {
          const res = await fetchCentralSsoTokenDetailed();
          if (res.status === 'unauth') throw new Error('未登录 Zalize 统一账号');
          if (res.status === 'upstream_error') throw new Error('统一账号服务暂不可用，请稍后重试或直接使用邮箱密码登录');
          if (res.status === 'ok' && res.token) centralToken = res.token;
        }
        // #endif
        const r = await authSso(centralToken || undefined);
        const shouldMerge = !!(anon && anon !== r.user.uid && !/^u\d+$/.test(anon));
        setAuth(r.token, r.user, { silent: true });
        if (shouldMerge) {
          migrateOfflineUid(anon, r.user.uid);
          migrateLocalProgressUid(anon, r.user.uid);
          try {
            await mergeAnon(anon);
            uni.showToast({ title: '本机记录已合并到账号', icon: 'success', duration: 2000 });
          } catch (e) {
            uni.showToast({ title: MERGE_FAIL_TIP, icon: 'none', duration: 2500 });
          }
        } else {
          uni.showToast({ title: '登录成功', icon: 'success' });
        }
        clearApiSnapCache();
        uni.$emit('authChanged');
        flushOfflineQueue();
        this._leaveTimer = setTimeout(() => this.leave(), 1200);
      } catch (e) {
        if (e.message === '未登录 Zalize 统一账号') {
          if (isCallback) {
            this.setErr('统一账号未生效，请检查浏览器是否允许 Zalize Cookie 或改用邮箱登录');
            return;
          }
          // #ifdef H5
          // 中心站 ?redirect= 登录后回跳（中心站校验 *.zalize.com）；回本页带 sso=1 自动重试 SSO
          const back = location.origin + location.pathname + '#/pkgA/user/login?sso=1';
          location.href = 'https://account.zalize.com/?redirect=' + encodeURIComponent(back) + '&app=Kaogong';
          return;
          // #endif
        }
        this.setErr(humanErrorText(e, '登录失败，请稍后重试'));
      } finally {
        this.busy = false;
      }
    },
    async submit() {
      this.err = '';
      this.errSwitchLogin = false;
      this.errSwitchSso = false;
      const okMail = this.checkEmail();
      const okPwd = this.checkPassword();
      const okPwd2 = this.mode !== 'register' || this.checkPassword2();
      if (!okMail || !okPwd || !okPwd2) {
        this.errKey += 1;
        return;
      }
      this.busy = true;
      // #ifdef H5
      try { window.sessionStorage && window.sessionStorage.removeItem('kgExplicitLogout'); } catch (e) { /* ignore */ }
      // #endif
      try {
        const anon = uni.getStorageSync('anonUid') || '';
        const mail = this.email.trim().toLowerCase();
        this.email = mail;
        const r =
          this.mode === 'login'
            ? await authLogin(mail, this.password)
            : await authRegister(mail, this.password, '', this.nickname.trim());
        const shouldMerge = !!(anon && anon !== r.user.uid && !/^u\d+$/.test(anon));
        setAuth(r.token, r.user, { silent: true });
        if (this.mode === 'register') {
          const src = uni.getStorageSync('regSource');
          if (src) {
            trackEvent('register', src);
            uni.removeStorageSync('regSource');
          }
        }
        if (shouldMerge) {
          migrateOfflineUid(anon, r.user.uid);
          migrateLocalProgressUid(anon, r.user.uid);
          try {
            await mergeAnon(anon);
            uni.showToast({ title: '本机记录已合并到账号', icon: 'success', duration: 2000 });
          } catch (e) {
            uni.showToast({ title: MERGE_FAIL_TIP, icon: 'none', duration: 2500 });
          }
        } else {
          toastOk(this.mode === 'login' ? '登录成功' : '注册成功');
        }
        clearApiSnapCache();
        uni.$emit('authChanged');
        flushOfflineQueue();
        this._leaveTimer = setTimeout(() => this.leave(), 1200);
      } catch (e) {
        const msg = humanErrorText(e, '操作失败，请稍后重试');
        const rawMsg = String((e && e.message) || msg);
        const exists = this.mode === 'register' && (/409|已注册|存在/.test(rawMsg));
        const useSso = this.mode === 'login' && (/统一账号|Zalize/.test(rawMsg));
        this.setErr(exists ? '该邮箱已经注册过账号' : msg, exists, useSso);
      } finally {
        this.busy = false;
      }
    },
  },
};
</script>

<style scoped>
/* 多端居中适应：移动端 440 单列垂直居中，桌面端 ≥1024px 880px 双栏展示，消除 44px 溢高与留白 */
.page { min-height: calc(100vh - var(--window-top, 0px)); display: flex; align-items: center; justify-content: center; background: var(--bg); padding: var(--sp-24) var(--page-x); box-sizing: border-box; }
.auth-shell { width: 100%; max-width: 440px; margin: 0 auto; display: flex; flex-direction: column; gap: var(--sp-24); }
.hero { padding: var(--sp-8) var(--sp-8) 0; text-align: center; display: flex; flex-direction: column; align-items: center; }
.hero-brand { display: inline-flex; align-items: center; gap: 12px; margin-bottom: var(--sp-12); }
.hero-logo-g { width: 42px; height: 35px; }
.hero-wordmark { height: 28px; width: 47px; }
.hero-s { margin-top: var(--sp-4); font-size: var(--fs-sub); color: var(--ink-2); max-width: 340px; line-height: var(--lh-sub); }
.hero-pts { display: none; margin-top: var(--sp-24); flex-direction: column; gap: var(--sp-12); }
.hero-pt { display: flex; align-items: center; gap: var(--sp-8); }
.hero-pt-t { font-size: var(--fs-body); color: var(--ink-2); }
.auth-card { width: 100%; box-sizing: border-box; }
.seg { margin-bottom: var(--sp-16); }
.field { margin-bottom: var(--sp-12); }
.ferr { display: block; margin-top: var(--sp-4); padding-left: var(--sp-12); font-size: var(--fs-sub); color: var(--bad-strong); animation: kg-fade-in var(--dur-fast) var(--ease-decel) both; }
.primary { margin-top: var(--sp-8); }
.sso { margin-top: var(--sp-12); }
.note { display: block; max-width: 340px; margin: var(--sp-12) auto 0; font-size: var(--fs-sub); line-height: var(--lh-sub); color: var(--ink-3); text-align: center; }
.errbox { display: flex; flex-direction: column; align-items: center; gap: var(--sp-4); margin-top: var(--sp-12); animation: kg-nudge var(--dur-base) var(--ease-standard) both; }
.err { display: block; font-size: var(--fs-sub); color: var(--bad-strong); text-align: center; }

/* #ifdef H5 */
@media (min-width: 900px) {
  .auth-shell { max-width: 880px; flex-direction: row; align-items: center; justify-content: space-between; gap: var(--sp-40); }
  .hero { flex: 1; text-align: left; align-items: flex-start; padding: 0; }
  .hero-pts { display: flex; }
  .auth-card { width: 420px; flex-shrink: 0; }
}
/* #endif */
</style>
