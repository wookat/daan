<script>
// #ifdef H5
import { initReminderLoop } from './services/reminder.js'
import { installSheetHistory } from './utils/sheet-history.js'
import { flushH5TabBarIcons } from './utils/tabbar-icons.js'
import { trySilentCentralSso } from './api/client.js'
import daanLogoUrl from './static/brand/daan.svg'
import daanWordmarkUrl from './static/brand/daan-wordmark.svg'
// #endif
import { applyTheme, watchSystemTheme } from './services/theme.js'
import { flushOfflineQueue, watchNetwork } from './services/offline.js'

export default {
  onLaunch: function () {
    try { uni.setLocale('zh-Hans') } catch (e) { /* 旧基础库不支持时忽略 */ }
    // #ifdef H5
    const h = window.location.hash || ''
    const m = h.match(/^#\/pages\/(exam|shenlun|user)\//)
    if (m) window.location.replace(window.location.pathname + h.replace('#/pages/', '#/pkgA/'))
    const router = this.$router
    const redirectUnknownHash = () => {
      try {
        const rawHash = window.location.hash || ''
        if (!rawHash || rawHash === '#' || rawHash === '#/') return
        const path = rawHash.replace(/^#/, '').split('?')[0]
        if (!path || path === '/') return
        const routeSet = new Set()
        if (router && typeof router.getRoutes === 'function') {
          for (const r of router.getRoutes()) {
            if (r && r.path) routeSet.add(r.path)
            if (r && r.alias) {
              if (Array.isArray(r.alias)) r.alias.forEach((a) => routeSet.add(a))
              else routeSet.add(r.alias)
            }
          }
        }
        if (Array.isArray(window.__uniRoutes)) {
          for (const r of window.__uniRoutes) {
            if (r && r.path) routeSet.add(r.path)
            if (r && r.alias) routeSet.add(r.alias)
          }
        }
        if (routeSet.size && !routeSet.has(path)) {
          uni.switchTab({ url: '/pages/home/home', fail: () => uni.reLaunch({ url: '/pages/home/home' }) })
        }
      } catch (e) { /* 兜底失败保持原状 */ }
    }
    setTimeout(redirectUnknownHash, 0)
    window.addEventListener('hashchange', redirectUnknownHash)
    initReminderLoop()
    installSheetHistory(this.$router)
    // 统一账号自动衔接：已在 account.zalize.com 登录时进入答岸直接同步登录态，不阻断首屏渲染
    trySilentCentralSso()
    const TAB_ORDER = ['/pages/home/home', '/pages/book/book', '/pages/ask/ask', '/pages/stats/stats', '/pages/profile/profile']
    const syncDesktopRail = (bar, rawPath) => {
      if (!bar) return
      if (!bar.querySelector('.kg-rail-brand')) {
        const brand = document.createElement('div')
        brand.className = 'kg-rail-brand'
        brand.setAttribute('role', 'button')
        brand.setAttribute('tabindex', '0')
        brand.setAttribute('aria-label', '答岸 首页')
        const mark = document.createElement('span')
        mark.className = 'kg-rail-brand__mark'
        const img = document.createElement('img')
        img.src = daanLogoUrl
        img.alt = ''
        img.setAttribute('aria-hidden', 'true')
        img.className = 'kg-rail-brand__img'
        mark.appendChild(img)
        const txt = document.createElement('span')
        txt.className = 'kg-rail-brand__txt'
        const wm = document.createElement('img')
        wm.src = daanWordmarkUrl
        wm.alt = '答岸'
        wm.className = 'kg-rail-brand__wordmark'
        const sub = document.createElement('span')
        sub.className = 'kg-rail-brand__sub'
        sub.textContent = '全端免费刷题工作台'
        txt.appendChild(wm)
        txt.appendChild(sub)
        brand.appendChild(mark)
        brand.appendChild(txt)
        const goHome = () => uni.switchTab({ url: '/pages/home/home' })
        brand.addEventListener('click', goHome)
        brand.addEventListener('keydown', (e) => {
          if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); goHome() }
        })
        bar.prepend(brand)
      }
      const p = String(
        rawPath ||
          (router && router.currentRoute && router.currentRoute.value && router.currentRoute.value.path) ||
          (window.location.hash || '').replace(/^#/, '').split('?')[0] ||
          '/'
      )
      const idx = p === '/' ? 0 : TAB_ORDER.indexOf(p)
      bar.querySelectorAll('.uni-tabbar__item').forEach((item, i) => {
        item.classList.toggle('kg-tab-active', idx === i)
      })
    }
    // 无障碍：uni 运行时生成的页面结构无 main landmark，给当前页 uni-page-body 挂 role="main"
    const markMain = () => {
      const bodies = document.querySelectorAll('uni-page-body')
      bodies.forEach((el, i) => {
        if (i === bodies.length - 1) el.setAttribute('role', 'main')
        else el.removeAttribute('role')
      })
      // 页头/tabbar 挂 landmark，页头标题镜像为 sr-only h1（uni 编译产物无任何 heading）
      const heads = document.querySelectorAll('uni-page-head')
      heads.forEach((el, i) => {
        if (i === heads.length - 1) el.setAttribute('role', 'banner')
        else el.removeAttribute('role')
      })
      const bar = document.querySelector('.uni-tabbar')
      if (bar) {
        if (!bar.getAttribute('role')) {
          bar.setAttribute('role', 'navigation')
          bar.setAttribute('aria-label', '主导航')
        }
        syncDesktopRail(bar)
      }
      const cur = bodies[bodies.length - 1]
      if (cur && !cur.querySelector('h1')) {
        const headTitle = heads.length ? (heads[heads.length - 1].querySelector('.uni-page-head__title') || {}).textContent : ''
        const h1 = document.createElement('h1')
        h1.setAttribute('data-a11y', '1')
        h1.style.cssText = 'position:absolute;width:1px;height:1px;margin:-1px;padding:0;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0'
        h1.textContent = (headTitle || document.title || '').trim() || '答岸'
        cur.prepend(h1)
      }
      // tabbar 图标为装饰图（文字 label 承载语义），uni 生成的 img 无 alt
      document.querySelectorAll('.uni-tabbar__icon img').forEach((el) => el.setAttribute('aria-hidden', 'true'))
      // uni 编译后的真实 input/textarea 无 label，把 placeholder 镜像为 aria-label
      document.querySelectorAll('uni-input input:not([aria-label]), uni-textarea textarea:not([aria-label])').forEach((el) => {
        const host = el.closest('uni-input, uni-textarea')
        const ph = el.getAttribute('placeholder') || (host && (host.querySelector('.uni-input-placeholder, .uni-textarea-placeholder') || {}).textContent) || ''
        if (ph.trim()) el.setAttribute('aria-label', ph.trim())
      })
      // 离线直入未缓存路由时，uni 内置 async-error 文案（连接服务器超时）误导且无自动恢复；
      // 仅离线时替换文案并在网络恢复后自动触发其点击重试，在线时保持 uni 原生语义
      document.querySelectorAll('.uni-async-error').forEach((el) => {
        if (navigator.onLine || el.dataset.kgOffline) return
        el.dataset.kgOffline = '1'
        el.textContent = '当前无网络，该页面尚未缓存到本机；网络恢复后将自动重试'
        window.addEventListener('online', () => { if (el.isConnected) el.click() }, { once: true })
      })
    }
    markMain()
    let a11yTimer = 0
    const scheduleMarkMain = (muts) => {
      if (muts) {
        let hasElem = false
        for (let i = 0; i < muts.length && !hasElem; i++) {
          const added = muts[i].addedNodes
          for (let j = 0; j < added.length; j++) {
            if (added[j].nodeType === 1) { hasElem = true; break }
          }
        }
        if (!hasElem) return
      }
      if (a11yTimer) clearTimeout(a11yTimer)
      a11yTimer = setTimeout(() => {
        a11yTimer = 0
        window.requestAnimationFrame(markMain)
      }, 160)
    }
    new MutationObserver(scheduleMarkMain).observe(document.body, { childList: true, subtree: true })
    // 空闲期后台预热其余 4 个主 Tab 的异步路由分包（不抢占首屏 LCP，消除首次切 Tab ~1s 停顿）
    if (router && typeof router.afterEach === 'function') {
      router.afterEach((to) => {
        if (to && to.meta && to.meta.isTabBar) {
          flushH5TabBarIcons()
          syncDesktopRail(document.querySelector('.uni-tabbar'), to.path)
        }
      })
    }
    if (router && typeof router.getRoutes === 'function') {
      const TAB_PATHS = new Set(['/pages/home/home', '/pages/book/book', '/pages/ask/ask', '/pages/stats/stats', '/pages/profile/profile'])
      const warmTabs = () => {
        for (const r of router.getRoutes()) {
          if (!TAB_PATHS.has(r.path)) continue
          const loader = r.components && r.components.default
          if (typeof loader === 'function') {
            try { Promise.resolve(loader()).catch(() => {}) } catch (e) { /* 静默忽略 */ }
          }
        }
      }
      const scheduleWarm = () => {
        if (typeof window.requestIdleCallback === 'function') window.requestIdleCallback(warmTabs, { timeout: 3000 })
        else setTimeout(warmTabs, 1500)
      }
      if (document.readyState === 'complete') scheduleWarm()
      else window.addEventListener('load', scheduleWarm, { once: true })
    }
    // #endif
    applyTheme()
    watchSystemTheme()
    watchNetwork()
  },
  onShow: function () {
    flushOfflineQueue()
  },
  onHide: function () {},
  onPageNotFound: function () {
    uni.switchTab({ url: '/pages/home/home', fail: () => uni.reLaunch({ url: '/pages/home/home' }) })
  },
}
</script>

<style>
/* 设计 token：唯一来源 tools/design-tokens/tokens.json，改完跑 node tools/design-tokens/build.mjs。
   生成文件含 semantic/scale/component/module 变量、深色映射（.theme-dark uni-page-body）、
   wot-design-uni 主题变量、deprecated 别名与 .num/.q-text/.safe-b 工具类。回滚 = 删下面这一行。 */
@import './styles/tokens.generated.css';

page {
  background: var(--bg);
  color: var(--ink);
  font-family: var(--font-sans);
}

/* wd-segmented 项视觉高 28/32/24（wot 默认，无高度变量），命中区同 KgButton sm/md 用 ::after 上下扩到 --hit-min；
   选中底块是兄弟 .wd-segmented__item--active，不受影响 */
.wd-segmented__item::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  top: 50%;
  height: var(--hit-min);
  transform: translateY(-50%);
}
/* wd-search 「取消」高 30 / 清空 ✕ 约 28：同法扩到 --hit-min（外层 wd-search 上下 padding 10 本就留了位） */
.wd-search__cancel {
  position: relative;
}
.wd-search__cancel::after,
.wd-search__clear::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  top: 50%;
  height: var(--hit-min);
  transform: translateY(-50%);
}

/* wot 未开放变量的硬编码底色（wd-popup #fff / picker roller rgba(245,245,245)）：写在 scoped 选择器上，只能提权覆盖到语义 token */
.wd-popup-wrapper .wd-popup {
  background: var(--card) !important;
}
/* 兜底：防 wd-transition 动画竞态把移动端底部抽屉卡在 translate3d(0, 100%, 0)（y=100vh 视口外）；拖拽中让位给手势位移 */
.wd-popup-wrapper .wd-popup--bottom.kg-sheet.is-settled:not(.is-dragging) {
  top: auto !important;
  bottom: 0 !important;
  left: 0 !important;
  right: 0 !important;
  transform: translate3d(0, 0, 0) !important;
}
/* 统一 wot 弹窗/抽屉与分段滑块的苹果物理曲线 */
.wd-popup-wrapper .wd-slide-up-enter-active {
  transition-timing-function: var(--ease-decel) !important;
}
.wd-popup-wrapper .wd-slide-up-leave-active {
  transition-timing-function: var(--ease-accel) !important;
  transition-duration: var(--dur-fast) !important;
}
.wd-popup-wrapper .wd-zoom-in-enter-active {
  transition-timing-function: var(--ease-spring-snappy) !important;
}
.wd-popup-wrapper .wd-zoom-in-leave-active,
.wd-popup-wrapper .wd-fade-enter-active,
.wd-popup-wrapper .wd-fade-leave-active {
  transition-timing-function: var(--ease-standard) !important;
}
.wd-segmented .wd-segmented__item--active {
  transition: transform var(--dur-base) var(--ease-spring-snappy) !important;
}
.wd-picker-view .wd-picker-view__roller {
  background: var(--fill) !important;
}
/* wot 1.14 的 $-picker-mask 是空格分隔的双 gradient（缺逗号），整条 background 无效，滚轮上下渐隐一直没渲染；这里按上/下半区各铺一层 */
.wd-picker-view .wd-picker-view__mask {
  background:
    linear-gradient(180deg, var(--card-fade), var(--card-fade-2)) top / 100% 50% no-repeat,
    linear-gradient(0deg, var(--card-fade), var(--card-fade-2)) bottom / 100% 50% no-repeat !important;
}

/* 卡内首位区块标题不吃外用上边距：kg-sec 的 margin-top 是给卡片之间的间隔用的，
   作为 kg-card 首子元素时会渲染成卡内标题上方的异常空白 */
.kg-card > .kg-sec:first-child {
  margin-top: 0;
}

/* wd-cell 库默认 align-items:flex-start：标题与右侧 value 行高不同时两条视觉中线错位，
   列表项整体偏上；统一改居中（is--vertical 变体是 block 不受影响；
   库内选择器带 data-v attr 同级权重且后加载，须 !important，同 wd-picker 覆盖惯例） */
.wd-cell .wd-cell__wrapper {
  align-items: center !important;
}

/* wd-cell__title 盒高 32px 而行高 24px：块内文字行顶锚，墨迹视觉中心偏上 4px
   （图标块/ value 各居其位，唯独标题墨迹上浮）；内容在盒内垂直居中修正，
   用 align-content 保 display:block 不破坏省略号截断 */
.wd-cell .wd-cell__title {
  align-content: center;
}

/* #ifdef H5 */
/* uni-h5 壳：page-head/tabbar 998、原生 toast/modal 999；遮罩+sheet 走 --z-overlay 压过壳，原生反馈层再抬到 --z-toast */
uni-toast,
uni-modal,
uni-actionsheet .uni-mask,
uni-actionsheet .uni-actionsheet {
  z-index: var(--z-toast) !important;
}
/* 隐藏浏览器默认滚动条：滚动功能保留、条体不渲染，对齐小程序无滚动条体感 */
html,
body,
* {
  scrollbar-width: none;
  -ms-overflow-style: none;
}
html::-webkit-scrollbar,
body::-webkit-scrollbar,
*::-webkit-scrollbar {
  display: none;
  width: 0;
  height: 0;
}
body {
  background: var(--bg);
  /* uni-modal/uni-toast/uni-actionsheet 挂在 uni-page 之外，page 选择器的字体规则覆盖不到 */
  font-family: var(--font-sans);
}
body::after {
  /* 禁用 uni-h5 的 shadow-preload：本产品不用 page-head shadow，避免向 dcloud CDN 发第三方请求 */
  animation: none !important;
}
html.theme-dark body {
  background: var(--bg);
}
/* #endif */

/* 深色模式（三档设置见 theme.js；.theme-dark 挂在 html 上，H5/App 生效）
   深色 token 值在 tokens.generated.css（page + :root 镜像），uni 运行时壳（tabbar/page-head）在 uni-page-body 之外，靠 :root 镜像读 token */
/* #ifdef H5 */
.theme-dark uni-page-body {
  background: var(--bg);
  /* wot 深色微调（其余 wot 变量已在生成文件里指向语义 token，自动跟随） */
  --wot-cell-tap-bg: rgba(255, 255, 255, 0.06);
  --wot-button-plain-bg-color: transparent;
}
.theme-dark .hero-wordmark {
  filter: brightness(0) invert(1);
}
/* 底部 TabBar 质感统一：顶边走语义 --line（替代 uni 默认 rgba(0,0,0,.33) 生硬黑线），移动端加轻微顶层阴影 */
uni-tabbar .uni-tabbar {
  background: var(--card) !important;
  box-shadow: 0 -1px 8px rgba(0, 0, 0, 0.04);
}
uni-tabbar .uni-tabbar-border {
  background-color: var(--line) !important;
}
.theme-dark uni-tabbar .uni-tabbar {
  background: var(--card) !important;
  box-shadow: none;
}
.theme-dark uni-tabbar .uni-tabbar-border {
  background-color: var(--line) !important;
}
/* tabbar 文字色兜底覆盖（兼顾静态配置与 setTabBarStyle，深色下保留三套主题皮肤激活态字色） */
.theme-dark uni-tabbar .uni-tabbar__label[style*='rgb(107, 114, 128)'],
.theme-dark uni-tabbar .uni-tabbar__label[style*='rgb(138, 142, 160)'] {
  color: var(--ink-3) !important;
}
.theme-dark uni-tabbar .uni-tabbar__label[style*='rgb(46, 91, 255)'],
.theme-dark uni-tabbar .uni-tabbar__label[style*='rgb(143, 168, 255)'],
.theme-dark uni-tabbar .uni-tabbar__label[style*='rgb(74, 222, 128)'],
.theme-dark uni-tabbar .uni-tabbar__label[style*='rgb(251, 146, 60)'] {
  color: var(--brand-text) !important;
}
/* 仅对静态 PNG 回退图施加滤镜；内联 SVG data:URI 已原生输出目标浅/深/主题色，不叠加滤镜 */
.theme-dark uni-tabbar .uni-tabbar__icon img:not([src^='data:']) {
  filter: brightness(1.25);
}
.theme-dark uni-tabbar .uni-tabbar__icon img[src*='-on']:not([src^='data:']) {
  filter: saturate(0.6) brightness(1.45);
}
uni-tabbar .uni-tabbar__label[style*='rgb(46, 91, 255)'] {
  color: var(--brand-text) !important;
}
.acc-forest uni-tabbar .uni-tabbar__icon img[src*='-on']:not([src^='data:']) {
  filter: hue-rotate(277deg);
}
.acc-sunset uni-tabbar .uni-tabbar__icon img[src*='-on']:not([src^='data:']) {
  filter: hue-rotate(156deg);
}
.theme-dark.acc-forest uni-tabbar .uni-tabbar__icon img[src*='-on']:not([src^='data:']) {
  filter: hue-rotate(277deg) saturate(0.6) brightness(1.45);
}
.theme-dark.acc-sunset uni-tabbar .uni-tabbar__icon img[src*='-on']:not([src^='data:']) {
  filter: hue-rotate(156deg) saturate(0.6) brightness(1.45);
}
.theme-dark uni-page-head .uni-page-head {
  background: var(--bg) !important;
  color: var(--ink);
}
.theme-dark uni-page-head .uni-page-head__title {
  color: var(--ink) !important;
}
.theme-dark uni-page-head .uni-page-head-btn path {
  fill: var(--ink);
}
.theme-dark input,
.theme-dark textarea {
  color: var(--ink);
  caret-color: var(--ink);
}
.theme-dark .uni-input-placeholder,
.theme-dark .uni-textarea-placeholder {
  color: var(--ink-4) !important;
}
/* 原生 uni.showModal 皮肤对齐设计系统：uni-h5 默认 3px 小圆角白盒 + #999 正文 + iOS 分割线按钮，
   与 KgSheet（--card 面板/--r-lg 圆角/token 字色）是两套语言；同选择器名改成 token 皮肤统一视觉。
   结构见 uni-h5/style/api/modal.css；按钮色是内联 style 须 !important */
uni-modal .uni-mask {
  background: var(--mask);
}
uni-modal .uni-modal {
  background: var(--card);
  color: var(--ink);
  border-radius: var(--r-lg);
  max-width: 340px;
  box-shadow: var(--sh-2);
}
uni-modal .uni-modal__title {
  font-weight: 600;
  font-size: var(--fs-h3);
  color: var(--ink);
}
uni-modal .uni-modal__bd {
  color: var(--ink-2);
  font-size: var(--fs-body);
  line-height: 1.6;
}
uni-modal .uni-modal__textarea {
  background: var(--fill);
  color: var(--ink);
  border-radius: var(--r-xs);
}
uni-modal .uni-modal__ft {
  font-size: var(--fs-body);
}
uni-modal .uni-modal__ft::after,
uni-modal .uni-modal__btn::after {
  border-color: var(--line);
}
uni-modal .uni-modal__btn {
  color: var(--ink) !important;
}
uni-modal .uni-modal__btn:active {
  background: var(--fill);
}
uni-modal .uni-modal__btn_primary:not([style*='220, 38, 38']):not([style*='#dc2626']) {
  color: var(--brand-text) !important;
  font-weight: 600;
}
/* 深色在上述皮肤之上再按 .theme-dark 覆盖（值与 token 一致时仅保留按钮内联色压制） */
.theme-dark uni-modal .uni-modal__bd {
  color: var(--ink-2);
}
.theme-dark uni-modal .uni-modal__textarea {
  background: var(--fill);
  color: var(--ink);
}
.theme-dark uni-modal .uni-modal__ft::after,
.theme-dark uni-modal .uni-modal__btn::after {
  border-color: var(--line);
}
.theme-dark uni-modal .uni-modal__btn {
  color: var(--ink) !important;
  border-color: var(--line);
}
.theme-dark uni-modal .uni-modal__btn:active {
  background: var(--fill);
}
.theme-dark uni-modal .uni-modal__btn_primary:not([style*='220, 38, 38']):not([style*='#dc2626']) {
  color: var(--brand-text) !important;
}
/* #endif */

/* 全局 Cell 组卡片容器：全尺寸统一圆角与边框；相邻兄弟自画分割线，规避 Wot 动态 v-if 排序错位导致顶部双线/漏线 */
.cellcard,
.cellcard .wd-cell-group__body {
  border-radius: var(--r-md);
  overflow: hidden;
  background: var(--card);
}
.cellcard {
  display: block;
  border: 1px solid var(--line);
  box-sizing: border-box;
}
.cellcard .wd-cell.is-border .wd-cell__wrapper::after,
.wd-cell-group.cellcard .wd-cell-group__body .wd-cell.is-border .wd-cell__wrapper::after {
  display: none;
  content: none;
}
.cellcard .wd-cell + .wd-cell .wd-cell__wrapper {
  border-top: 1px solid var(--line);
}

/* 桌面/宽屏适配：内容居中限宽 + Suzhe UI 字体连字防误伤与平板竖屏呼吸感 */
/* #ifdef H5 */
html *,
html *::before,
html *::after {
  font-feature-settings: "calt" 0 !important;
}
h1, h2, h3 {
  text-wrap: balance;
}
@media (min-width: 700px) {
  uni-page-body .wrap {
    max-width: 680px;
    margin: 0 auto;
  }
  uni-page-body {
    font-size: 15px;
  }
}

/* 宽屏（≥768px）：细描边，不叠阴影 */
@media (min-width: 768px) {
  uni-page-body .wrap.home .searchbar {
    border: 1px solid var(--line);
    box-shadow: none;
  }
}
@media (hover: hover) and (pointer: fine) {
  uni-page-body .wrap.home .searchbar:hover {
    border-color: var(--brand-text);
    cursor: pointer;
  }
}

/* 移动端底栏隐藏桌面侧栏品牌头 */
.kg-rail-brand {
  display: none;
}

/* 桌面端：底部 tabbar 变左侧贴边侧栏（始终贴齐 left: 0）；208px 让位只给 tab 页（uni-page[type="tabBar"]），
   非 tab 页无侧栏不留空栏；右侧工作区在任意宽屏（1280/1440/1920+）自适应居中 */
@media (min-width: 768px) {
  .uni-tabbar {
    top: 0 !important;
    bottom: 0 !important;
    right: auto !important;
    left: 0 !important;
    width: 208px !important;
    height: 100% !important;
    flex-direction: column !important;
    justify-content: flex-start !important;
    padding: 0 0 var(--sp-16);
    border-right: 1px solid var(--line);
    box-shadow: none;
    box-sizing: border-box;
  }
  .kg-rail-brand {
    display: flex;
    align-items: center;
    gap: var(--sp-12);
    width: 100%;
    padding: var(--sp-20) var(--sp-16) var(--sp-16);
    margin-bottom: var(--sp-8);
    border-bottom: 1px solid var(--line);
    box-sizing: border-box;
    cursor: pointer;
    text-align: left;
  }
  .kg-rail-brand__mark {
    width: 30px;
    height: 25px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
  }
  .kg-rail-brand__img {
    width: 28px;
    height: 23px;
    object-fit: contain;
    display: block;
  }
  .kg-rail-brand__txt {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    min-width: 0;
  }
  .kg-rail-brand__wordmark {
    height: 17px;
    width: auto;
    display: block;
  }
  .theme-dark .kg-rail-brand__wordmark {
    filter: brightness(0) invert(1);
  }
  .kg-rail-brand__sub {
    font-size: var(--fs-caption);
    color: var(--ink-3);
    line-height: 1.3;
    margin-top: 3px;
  }
  .uni-tabbar .uni-tabbar-border {
    display: none !important;
  }
  .uni-tabbar .uni-tabbar__item {
    flex: none !important;
    width: 100%;
    height: 48px;
    padding: 2px 10px;
    box-sizing: border-box;
  }
  .uni-tabbar .uni-tabbar__bd {
    width: 100%;
    flex-direction: row !important;
    justify-content: flex-start;
    align-items: center;
    padding: 0 14px;
    gap: 10px;
    height: 44px !important;
    border-radius: var(--r-sm);
    box-sizing: border-box;
    transition: background-color var(--dur-fast) var(--ease-standard), transform var(--dur-instant) var(--ease-standard);
  }
  .uni-tabbar .uni-tabbar__bd:active {
    transform: scale(0.985);
  }
  .uni-tabbar .uni-tabbar__item.kg-tab-active .uni-tabbar__bd {
    background: var(--brand-soft);
  }
  .uni-tabbar .uni-tabbar__item.kg-tab-active .uni-tabbar__label {
    font-weight: 600;
  }
  .uni-tabbar .uni-tabbar__icon {
    margin-top: 0 !important;
    flex-shrink: 0;
  }
  .uni-tabbar .uni-tabbar__label {
    margin-top: 0 !important;
    font-size: 15px !important;
    line-height: 44px !important;
  }
  /* 桌面侧栏角标收在菜单行内右侧垂直居中，修复 uni-h5 默认 right:0 translate(40%) 压到侧栏右边框线 */
  .uni-tabbar .uni-tabbar__reddot {
    top: 50% !important;
    right: 12px !important;
    transform: translateY(-50%) !important;
  }
  .uni-tabbar .uni-tabbar__badge {
    min-width: 20px;
    height: 20px;
    line-height: 20px;
    padding: 0 6px;
    border-radius: var(--r-full);
    font-size: var(--fs-caption);
    font-weight: 600;
  }
  uni-page[type="tabBar"] uni-page-wrapper {
    padding-left: 208px;
    box-sizing: border-box;
  }
  uni-tabbar + .uni-placeholder {
    display: none;
  }
  uni-page[type="tabBar"] uni-page-body .mask {
    left: 208px !important;
    right: 0 !important;
  }
  uni-page[type="tabBar"] uni-page-body .inputbar,
  uni-page[type="tabBar"] uni-page-body .batchbar {
    left: calc(208px + var(--page-x)) !important;
    right: var(--page-x) !important;
  }
}

/* 子页导航栏：防止绝对定位的居中标题层（.uni-page-head-bd）在宽屏居中后遮挡左侧返回按钮，并扩大返回键点击热区 */
.uni-page-head-hd,
.uni-page-head-ft {
  position: relative;
  z-index: 2;
}
.uni-page-head-bd {
  pointer-events: none;
}
.uni-page-head-hd .uni-page-head-btn {
  min-width: 36px;
  min-height: 36px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--r-full);
  transition: background-color var(--dur-fast) var(--ease-standard);
}
@media (hover: hover) and (pointer: fine) {
  .uni-page-head-hd .uni-page-head-btn:hover {
    background: var(--fill);
  }
}

/* 大桌面（≥1280px）：侧栏保持贴紧视口最左 left:0；非 tab 子页顶栏返回键与居中内容列对齐，
   tab 页悬浮按钮落在居中内容列右侧留白槽内，既不漂到 1920px 远端边缘也不遮挡辅栏卡片 */
@media (min-width: 1280px) {
  body {
    overflow-x: hidden;
  }
  .uni-page-head {
    padding-left: max(16px, calc((100vw - 1064px) / 2)) !important;
    padding-right: max(16px, calc((100vw - 1064px) / 2)) !important;
  }
  .uni-page-head-bd {
    left: max(70px, calc((100vw - 1064px) / 2 + 56px)) !important;
    right: max(70px, calc((100vw - 1064px) / 2 + 56px)) !important;
  }
  uni-page[type="tabBar"] uni-page-body .fabmenu {
    right: max(16px, calc((100vw - 208px - 1064px) / 2 - 68px)) !important;
  }
}
/* #endif */

/* 卡片间距唯一来源约定：
 * 1) 裸堆叠（无容器）：kg-card / kg-hero 自带兄弟边距生效（防 Hero 与下方 predict-card / sec 0px 贴死）；
 * 2) 列表/网格容器：挂 .kg-cards —— gap 提供间距并清零卡外边距，防双份；
 *    .kg-cards--grid 于 ≥768px 自动切两列网格。禁止再自写 gap + 卡 margin。
 * !important：各页面作用域样式里的 .item/.kg-card 边距会被编译成
 * 0,2,0~0,3,0 优先级，普通声明压不住，必须显式提升。 */
.kg-hero + .kg-card,
.kg-card + .kg-hero {
  margin-top: var(--card-gap);
}
.kg-cards {
  display: flex;
  flex-direction: column;
  gap: var(--card-gap);
}
.kg-cards .kg-card {
  margin-top: 0 !important;
  margin-bottom: 0 !important;
}
/* 空态嵌在卡片内时避免与卡片自身 padding 叠加形成双重臃肿留白 */
.kg-card .kg-empty.is-compact {
  padding: var(--sp-4) 0;
}
/* 区块标题位于卡片内部首项时清掉外置 24px 顶距，使卡片上下内边距对称 */
.kg-card > .kg-sec:first-child {
  margin-top: 0;
}
/* #ifdef H5 */
@media (hover: hover) and (pointer: fine) {
  .uni-tabbar .uni-tabbar__bd:hover {
    background: var(--fill);
  }
  .uni-tabbar .uni-tabbar__item.kg-tab-active .uni-tabbar__bd:hover {
    background: var(--brand-soft-2);
  }
}
@media (min-width: 768px) {
  .kg-cards--grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
/* 全局 Apple-grade 共享动效原语：切题方向入场、微衰减摆动、图标弹出、内容淡入 */
@keyframes kg-q-next {
  from { opacity: 0; transform: translate3d(18px, 0, 0); }
  to { opacity: 1; transform: translate3d(0, 0, 0); }
}
@keyframes kg-q-prev {
  from { opacity: 0; transform: translate3d(-18px, 0, 0); }
  to { opacity: 1; transform: translate3d(0, 0, 0); }
}
@keyframes kg-q-fade {
  from { opacity: 0; }
  to { opacity: 1; }
}
@keyframes kg-nudge {
  0%, 100% { transform: translate3d(0, 0, 0); }
  25% { transform: translate3d(-5px, 0, 0); }
  55% { transform: translate3d(4px, 0, 0); }
  80% { transform: translate3d(-2px, 0, 0); }
}
@keyframes kg-icon-pop {
  0% { transform: scale(0.76); opacity: 0.7; }
  60% { transform: scale(1.16); opacity: 1; }
  100% { transform: scale(1); opacity: 1; }
}
@keyframes kg-fade-in {
  from { opacity: 0; }
  to { opacity: 1; }
}
.kg-q-enter-next {
  animation: kg-q-next var(--dur-fast) var(--ease-decel) both;
}
.kg-q-enter-prev {
  animation: kg-q-prev var(--dur-fast) var(--ease-decel) both;
}
.kg-q-enter-fade {
  animation: kg-q-fade var(--dur-fast) var(--ease-decel) both;
}
.kg-icon-pop {
  animation: kg-icon-pop var(--dur-base) var(--ease-spring);
}
/* #endif */
</style>
