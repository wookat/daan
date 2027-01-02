# iPad / 平板手写笔草稿本升级设计（Approach A）

**日期**: 2027-01-02  
**分支**: `feat/ipad-pencil-scratchpad`（基于 `main` @ `7c07bb37`）  
**适用页面**: `frontend-uni/src/pages/practice/practice.vue`、`frontend-uni/src/pkgA/exam/exam.vue`（H5 / 平板浏览器共用 `q-scratchpad` 组件）

---

## 1. 意图与背景（Intent & Why）

答岸定位「电脑与 iPad 平板双栏无纸化刷题」。现有透明草稿本（`q-scratchpad.vue` + `scratchpad.js`）虽已基于 `PointerEvent`，但仍存在 4 个平板真机硬伤：

1. **笔手未分流**：开启草稿时，Apple Pencil、手指、手掌都会被全屏画布截住并落墨；每次点选项或滚页面都要手动切「穿透答题」，手掌贴屏易误触画脏线。
2. **伪压感与低采样折角**：`pressureWidth` 只在 `pointerdown` 算一次整笔固定宽，无逐点笔锋；且未读取 `getCoalescedEvents()`，快写小数与括号时出现折角。
3. **笔迹不随题目滚动**：画布固定在 `position: fixed` 视口坐标，在资料分析/长言语题上手指一滑页面，之前圈画的关键词立即与文字错位。
4. **工具偏基础**：缺不遮黑字的荧光笔，橡皮仅支持像素擦除（擦错一根长线慢），未利用笔尾橡皮与悬停光标。

本升级目标：让 iPad（Apple Pencil）及华为 M-Pencil / 小米笔 / 三星 S-Pen / Surface Pen 用户获得接近 GoodNotes / 粉笔平板版的无感刷题体验——**拿笔直接写、伸手直接滑和点答案、手掌贴屏不误触、笔迹牢牢贴合题目滚动**，同时保持手机端与电脑鼠标用户的零破坏兼容。

---

## 2. 目标、非目标与反目标（Goals / Non-Goals / Anti-Goals）

### Goals
- **笔手分流与防手掌误触**：在「仅笔书写」模式下，画布 `pointer-events: none` 使手指/鼠标 100% 原生穿透（选答案、滚页、长按排除选项、用 AI 助教、双指缩放）；仅手写笔落笔时拦截浏览器滚动/选字并落墨。
- **默认开启「提笔即写」（可一键关闭）**：在练习页和模考页，即便未点击底部草稿按钮，拿起手写笔落到题面/空白处即自动唤醒草稿本并切入「仅笔书写」模式，且不丢失第一笔起点。
- **文档坐标锚定（防 iPad 爆内存）**：保持 `<canvas>` 为视口尺寸，但将笔迹存为相对题卡锚点（`.kg-q`）的文档坐标，随滚动与窗口变化实时平移重绘，笔迹粘在题干/选项上同步滚动。
- **自然笔锋与高刷采样**：接入 `getCoalescedEvents()`（自动降级），实现逐点压感 + 速度衰减的变宽轮廓绘制（零第三方依赖），以及离屏已提交层缓存保障 120Hz 流畅度与荧光笔零叠加暗斑。
- **刷题专用工具**：画笔（圆珠/钢笔）、半透明荧光笔（不遮黑字，支持倾角 `tilt` 调宽）、橡皮擦（默认「整笔擦除」+ 可切「局部擦除」，支持笔尾橡皮瞬切）、M2+ iPad/Surface 悬停预览圆点。
- **全端兼容**：练习页与模考页共享全部能力；手机/鼠标端仍保留点击画笔开启「手笔同画」+「穿透答题」工作流；兼容已有 `sessionStorage` 旧笔迹与全部存量单测。

### Non-Goals
- 不引入第三方大体积手写库（如 `perfect-freehand` / `fabric.js`），全部算法以零依赖纯 JS 实现在 `frontend-uni/src/utils/`，便于 Vitest 单测。
- 不做 Apple Pencil 私有硬件手势（二代双击 / Pro 轻捏——iPadOS Safari Web API 未开放）。
- 不做独立可拖拽白纸草稿面板（留待后续视反馈评估）。
- 不将笔迹同步到后端云端（维持现有会话级 LRU + `sessionStorage` 持久化语义）；小程序端（`#ifndef H5`）不在本期范围。

### Anti-Goals（技术成功但产品失败的红线）
- **绝不阻断手指答题与滚动**：在「仅笔书写」模式下，若手指滚动卡顿、点不了选项、或手掌贴屏画出一道黑线，即视为失败。
- **绝不拦截交互 UI 控件**：用 Apple Pencil 点击工具栏、底栏按钮（上一题/下一题/收藏/AI）、顶部返回、答题卡题号、AI 助教卡片、或任何已打开的弹层/抽屉时，必须正常触发点击，绝不能在按钮上画线或把弹层盖住。
- **绝不触发 iPad Safari 大画布黑屏**：严禁把 `<canvas>` 高度撑成整页 `scrollHeight`。
- **绝不破坏存量测试契约**：保留 `scratchpad.js` 已有导出签名、`q-scratchpad`「穿透答题」语义与 `exam.vue` / `practice.vue` 现有测试断言。

---

## 3. 备选方案对比（Approaches）

| 方案 | 核心做法 | 权衡 | 结论 |
|---|---|---|---|
| **方案 A（已选定）** | 视口 `<canvas>` + 题卡文档坐标锚定 + 笔手分流/提笔即写 + 逐点压感笔锋 + 荧光笔/整笔擦 | 兼顾笔迹跟题滚动、iPad 内存安全与无感手写体验；需处理 Safari `touchType === 'stylus'` 与 Chromium `pointerdown` 双路径 | **用户已确认采用** |
| 方案 B | 保持 `position: fixed` 视口坐标，只升级笔手分流与笔锋 | 改动最小，但长言语/资料分析题一滚动，圈画笔迹与题干立刻错位 | 舍弃 |
| 方案 C | 方案 A + 独立可拉出半屏白纸草稿区 | 适合超长竖式，但与平板双栏（题卡 + 材料/答题卡/AI 助教）严重抢空间，复杂度翻倍 | 留作后续迭代 |

---

## 4. 系统设计与交互契约

### 4.1 输入模式状态机与平台分流（纯逻辑模块 `scratchpad-input.js`）

将输入判定与 UI 排除规则抽离为纯函数模块 `frontend-uni/src/utils/scratchpad-input.js`，无全局副作用，可直接单测。

1. **两种输入模式 `inputMode`**：
   - `'pen'`（仅笔书写）：
     - 画布与宿主保持 `pointer-events: none`；
     - 仅响应 `pointerType === 'pen'` 的绘制事件，**完全忽略 `touch` 与 `mouse`**；
     - 手指/鼠标 100% 原生穿透到页面（选答案、滚页、长按排除选项、操作侧边 AI 助教）。
   - `'all'`（手笔同画）：
     - 当 `!passthrough` 时，画布 `pointer-events: auto; touch-action: none;`，响应 `pen` / `touch` / `mouse`；
     - 当 `passthrough === true` 时，画布 `pointer-events: none`，全部穿透（等同现有「穿透答题」）。
2. **默认模式与记忆策略**：
   - 持久化两个轻量本地偏好：
     - `kgScratchSeenPen`: `'1'`（本设备曾检测到 `pointerType === 'pen'` 或 `touchType === 'stylus'`）；
     - `kgScratchInputMode`: `'pen' | 'all'`（用户手动切换后记忆）；
     - `kgScratchWakePen`: `'1' | '0'`（默认开启，即 `!== '0'` 时启用「提笔即写」）。
   - 手动点击底栏草稿按钮打开时：若用户保存过 `kgScratchInputMode` 则用该值；否则若 `kgScratchSeenPen === '1'` 默认 `'pen'`，否则默认 `'all'`。
   - 由「提笔即写」自动唤醒时：写入 `kgScratchSeenPen = '1'`，强制进入 `inputMode = 'pen'` 且 `passthrough = false`（不覆盖用户手动切过的 `kgScratchInputMode` 以外，若此前未显式选 `'all'` 则自然留在 `'pen'`）。
3. **跨平台事件拦截（彻底区分笔与手）**：
   - 在 `window` 捕获阶段注册：
     - `pointerdown` / `pointermove` / `pointerup` / `pointercancel`（`passive: false` 仅用于需要阻止默认行为的 pen 事件）；
     - `touchstart` / `touchmove`（`passive: false, capture: true`）作为平台滚动/选字锁：
       - **iPadOS Safari 路径**：检查 `e.touches` / `e.changedTouches` 是否存在 `touch.touchType === 'stylus'`。只有命中 `stylus` 且不在排除区、未暂停穿透、且（草稿已开或允许提笔即写）时调用 `e.preventDefault()`；所有 `touchType === 'direct'`（手指/手掌）**绝不调用 `preventDefault()`**。
       - **Android Chrome / Edge / HarmonyOS / Surface 路径**：Chromium 保证 `pointerdown(pointerType='pen')` 早于兼容 `touchstart` 触发。`pointerdown` 命中合法的笔写区域时立即置 `_activePenDown = true`（并在 `pointerup` / `pointercancel` / 安全超时复位），紧随其后的 `touchstart`/`touchmove` 见 `_activePenDown === true` 才调用 `e.preventDefault()` 锁定该次笔写不触发滚动；纯手指滑动时 `_activePenDown` 为 `false`，原生滚动零延迟。
4. **交互 UI 排除白名单（`isExcludedTarget(target)`）**：
   - 以下容器及其子孙元素上的落笔，**一律不拦截、不唤醒提笔即写、不落墨**，保证手写笔也能直接点按钮与弹层：
     - `.qsp-bar`, `.qsp-badge`（草稿自身工具条与状态条）
     - `.kg-abar`, `.kg-sheet`, `.wd-popup`, `.wd-overlay`, `.mask`, `uni-modal`, `uni-actionsheet`, `[role="dialog"]`（底栏与所有弹窗/抽屉）
     - `.topbar`, `uni-page-head`, `.modechips`（顶部导航与状态栏）
     - `.side-ai-card`, `.sai-sel-pill`, `.acard-grid`, `.autonext-row`（侧边 AI 助教、划词气泡、答题卡题号网格、自动下一题开关）
     - `input`, `textarea`, `select`, `button`, `a`, `.kg-btn`, `.kg-sw`（表单与标准按钮）
   - 相反，落笔在 **`.kg-q`（题干/选项/图片）、`.side-mat`（材料对照）、`.kg-ana` / `.xp-card`（解析卡）、以及页面空白处** 时，在 `仅笔书写` 或 `提笔即写` 下直接落墨标注！
   - 额外门禁：当页面传入 `:blocked="true"`（例如练习页的 `cardOpen || toolsOpen || reportOpen || quitOpen || resumeOpen || kbdOpen || sideAiOpen`，或模考页的 `cardOpen || toolsOpen || submitOpen || kbdOpen || !!terminalErrMsg`）时，完全暂停「提笔即写」与 `window` 捕获，避免穿透画在弹层后面。
5. **与 `practice.vue` / `exam.vue` 快捷键、划词问 AI、左右滑翻题的协作（设计裁决）**：
   - `practice.vue` 现有 `onSwipeStart/End` 与 `exam.vue` 现有 `touchStart/End` 保留 `scratchOpen` 守卫（满足存量单测 `swipe-nav.test.js` 和 `scratchpad-and-sso.test.js`），防手掌横向误滑翻题。
   - **快捷键行为（保持现状，不新增阻塞）**：现网 `practice.vue` 的 `onPKeydown` 与 `exam.vue` 的 `onExKeydown` 本就不因 `scratchOpen` 屏蔽快捷键（仅在模态抽屉打开时屏蔽）。因此无论是「仅笔书写」还是「手笔同画」，外接键盘/桌面端快捷键（`A/B/C/D`、`Enter`、`←/→`、`G`）继续正常可用，`Escape` 仍关闭草稿本；无需额外向宿主页面同步 `scratchMode`。
   - `practice.vue` 现有 `bindSelectionAsk` 保持 `this.scratchOpen` 守卫（草稿本开启时不弹划词气泡），避免手写笔勾画触发选字气泡。
6. **冷启动延迟挂载兼容（`practice.vue` 的 `scratchEverOpen` 契约，设计裁决）**：
   - `frontend-uni/tests/perf-and-ui-fixes.test.js` 锁定了练习页用 `scratchEverOpen` 延迟挂载 `<q-scratchpad>`，以减轻非手写用户的首屏开销。
   - 因此保留 `practice.vue` 的 `v-if="session && cur && (scratchOpen || scratchEverOpen)"`：在 `scratchEverOpen === false` 期间，由 `practice.vue` 调用 `scratchpad-input.js` 提供的轻量辅助函数 `installWakeOnPen(...)` 监听首次 `pen` / Safari `stylus` 落笔，将这一笔的前几个采样点暂存并在 `$nextTick` 挂载 `<q-scratchpad>` 后通过 `adoptWakeStroke(buf)` 无缝接力（不丢首笔起点），挂载完成后立即解绑预监听，后续由 `<q-scratchpad>` 自身接管；`exam.vue` 原先已直接挂载 `<q-scratchpad v-if="!loading && items.length">`，直接由组件内部待命即可。

### 4.2 双锚点文档坐标系与零闪屏渲染（Dual-Anchor Scrollable Viewport Canvas，设计裁决）

1. **双锚点解析（覆盖左栏题卡 + 右栏粘性材料框）**：
   - 在 `≥900px` 平板横屏/桌面双栏布局中，左侧 `.kg-q` 随主页面滚动，而右侧 `.side-mat` 位于 `position: sticky` 的 `.kg-two__aside` 内（且 `.side-mat-body` 支持内部独立滚动）。若仅单锚点在 `.kg-q`，主页面滚动时画在右侧材料上的圈画会漂移错位。
   - 因此采用 **双锚点坐标系**（每条笔迹记录 `anchor: 'main' | 'aside'`，依然按 `questionKey` 隔离存储）：
     - **`anchor: 'aside'`**：`pointerdown` 命中 `.side-mat-body`（或 `.side-mat`）时使用。坐标原点取 `asideEl.getBoundingClientRect()` 并补偿内部滚动：
       `originX = rect.left - asideEl.scrollLeft`，`originY = rect.top - asideEl.scrollTop`，并记录可见裁剪框 `clipRect = { x: rect.left, y: rect.top, w: rect.width, h: rect.height }`。渲染时先 `ctx.clip()` 到材料可视区域再平移绘制，无论滚主页面还是滚材料框内部，笔迹都 100% 粘在材料文字上且绝不溢出卡片边界。
     - **`anchor: 'main'`**：其余所有落笔区域使用，默认锚定 `.kg-q`（缺失降级 `.kg-two` → `.page` → `document.documentElement`）。原点使用静态布局偏移函数 `getLayoutOrigin(el)`（沿 `offsetParent` 累加 `offsetLeft/offsetTop` 后减去 `window.scrollX/scrollY`），天然忽略切题时 160ms 的 `kg-q-enter-next/prev` CSS `translate3d` 入场动画，杜绝动画期间锚偏 18px。
2. **坐标换算、滚动同步与旧数据兼容**：
   - 落笔/移动点换算：
     `x = Number((clientX - origin.x).toFixed(1))`
     `y = Number((clientY - origin.y).toFixed(1))`
   - 渲染时：带 `space === 'anchor'` 的笔迹按 `stroke.anchor`（默认 `'main'`）选取对应锚点平移（`'aside'` 额外加 `clipRect`）；无 `space` 字段的旧版 `sessionStorage` 笔迹按视口 `(0, 0)` 直接绘制，100% 向后兼容。
   - 在 `window` **捕获阶段**注册 `scroll`（`{ passive: true, capture: true }`）——因 `scroll` 不冒泡，捕获阶段可同时监听主页面滚动与 `.side-mat-body` 内部滚动，连同 `resize` 与 `ResizeObserver` 合并到单帧 `requestAnimationFrame` 重绘 `_backingCanvas`。
   - 整笔擦除 `hitTestStroke` 同样接收当前帧的锚点映射表，将擦除点的视口坐标按每条笔迹的 `anchor` 分别转换后再做距离判定，保证左右两栏笔迹都能精准擦除。

### 4.3 高刷采样、逐点压感笔锋与荧光笔/橡皮引擎（`scratchpad-ink.js` + `scratchpad.js`）

1. **数据结构扩展（向后兼容）**：
   ```js
   {
     id: 's_1700000_1',       // 唯一笔迹 ID，便于整笔擦除与历史回溯
     tool: 'pen' | 'highlighter' | 'eraser',
     colorKey: 'brand' | 'bad' | 'ink' | 'warn',
     width: 2.4,              // 基准线宽
     pointerType: 'pen' | 'touch' | 'mouse',
     space: 'anchor',         // 缺省按旧版 viewport 坐标兼容
     anchor: 'main' | 'aside',// main=.kg-q 文档锚点，aside=.side-mat-body 粘性材料锚点
     tiltFactor: 1,           // 荧光笔侧锋系数（1.0 ~ 1.35）
     points: [
       { x, y, p, t }         // x/y: 相对锚点 0.1px 精度; p: 压感 0..1; t: 距起笔毫秒数
     ]
   }
   ```
   - 持久化裁剪：保留现有 `maxQuestions=80`（内存）/ `20`（`sessionStorage`）、`maxStrokes=120`（从 80 适度放宽到 120 以容纳精细算草），导出时对点坐标保留 1 位小数控制体积。

2. **高刷采样与防抖平滑**：
   - `pointermove` 中优先调用 `e.getCoalescedEvents()` 提取全部合并采样点（不支持或返回空数组时回退 `[e]`）。
   - 过滤距离 `< 1.2px` 的冗余点；对压感 `p` 做指数滑动平均 `pSmooth = prevP * 0.65 + rawP * 0.35`。

3. **逐点动态压感 + 速度笔锋算法（零依赖纯 JS）**：
   - `computePointRadius(baseWidth, point, prevPoint, pointerType, isLast)`：
     - `pen`：综合压感权重 `0.55 + clamp(p, 0.08, 1) * 0.80` 与速度轻微收窄 `1 - clamp(speed / 3.5, 0, 0.22)`，得到柔和自然的起笔、行笔与收笔笔锋。
     - `mouse` / `touch`：固定压感 0.5，仅保留轻微速度衰减（`0.88 ~ 1.0`），避免突兀粗细跳变。
   - 轮廓生成 `buildStrokeOutline(points, baseWidth, pointerType)`：
     - 对相邻点计算切线与法向量，按每个点的 `r_i` 生成左岸点列与右岸点列，首尾用半圆弧连接，形成闭合多边形并用 `ctx.fill()` 一次填满（单点画实心圆）。
     - **保持 `scratchpad.js` 旧接口兼容**：`renderStroke(ctx, stroke, palette)` 自动分派——
       - `tool === 'eraser'`（像素擦）：走 `destination-out` 二次贝塞尔 `stroke()`（与存量测试完全兼容）；
       - `tool === 'highlighter'`：使用 `globalAlpha = isDark ? 0.24 : 0.28`、`lineCap = 'round'`、`lineJoin = 'round'`、单次 `beginPath()` + 二次贝塞尔 `stroke()`（整笔一次绘制，绝无叠加暗斑！）；
       - `tool === 'pen'` 且带多点压感/变宽信息（且 `ctx` 支持完整填充路径）：走逐点轮廓 `fill()`；若为无 `t`/旧格式测试 stub 或极短 2 点，平滑回退到二次贝塞尔路径且确保 `source-over` 渲染，使 `tests/scratchpad-and-sso.test.js` 全量通过。

4. **双层缓存渲染（120Hz 零闪烁）**：
   - 维护一块同尺寸离屏 `<canvas>`（`_backingCanvas`），存放当前题所有「已提交笔迹」；
   - `pointermove` 期间合并至 `requestAnimationFrame`：直接 `ctx.clearRect` → `ctx.drawImage(_backingCanvas, 0, 0)` → 在顶层绘制当前 `_curStroke`（+ 若有悬停则画悬停圆点）。
   - `pointerup` / `undo` / `clear` / `scroll` / `resize` / 切题时刷新 `_backingCanvas` 并同步到主画布。

5. **荧光笔配色与粗细**：
   - 线宽：`HIGHLIGHTER_WIDTHS = { thin: 14, thick: 22 }`，倾角 `tilt = Math.hypot(tiltX || 0, tiltY || 0)` 大于 25° 时线性放宽至 `1.35×`。
   - 配色：切到荧光笔时自动选用荧光黄（`warn`，使用语义 token `--warn` 配合低 alpha，深浅色模式皆可读），色板切换为 `[黄 warn, 蓝 brand, 红 bad]`；切回画笔自动恢复上次画笔颜色（默认 `brand`，色板 `[蓝 brand, 红 bad, 黑 ink]`）。

6. **橡皮擦升级（整笔擦 + 局部擦 + 笔尾瞬切）**：
   - **默认模式 `eraserMode = 'stroke'`（整笔擦除）**：
     - 纯几何命中检测 `hitTestStroke(stroke, pt, radius)`：先做包围盒 AABB 快速剔除，再算点到线段最小距离 `≤ radius + strokeWidth / 2`。
     - 一次擦除拖动手势中，每命中一条笔迹立刻从当前画布移除，抬笔后把本次手势擦掉的 1~N 条笔迹打包成**单条撤销记录**，点一次「撤销」即可一次性恢复。
     - `createScratchStore` 扩展统一撤销栈（支持 `push`、`clear`、`eraseBatch` 三类操作的可靠 `undo`，同时保持现有 `getStrokes / hasStrokes / canUndo / pushStroke / undo / clear / resetAll / exportStrokes / importStrokes` 全部 API 与行为 100% 兼容）。
   - **局部擦除 `eraserMode = 'pixel'`**：落下一条 `tool: 'eraser'` 的 `destination-out` 笔迹（原有行为）。
   - **笔尾橡皮瞬切**：`pointerdown` 检测到 `pointerType === 'pen'` 且 `(e.button === 5 || (e.buttons & 32) !== 0)` 时，本笔自动临时切为当前橡皮模式，抬笔自动恢复原画笔/荧光笔。

7. **悬停光标预览（Hover Cursor）**：
   - 当草稿开启、非穿透状态、且收到 `pointermove` 满足 `e.pointerType === 'pen' && e.buttons === 0`（且不在排除 UI 上）时，在主画布顶层绘制轻量化空心圆环（直径对应当前工具线宽，橡皮用 `--ink-3` 虚线/细环，画笔/荧光笔用对应色环）；`pointerleave` / `pointerdown` 时立即清除。

### 4.4 工具栏与视觉交互设计（遵循设计系统 Token）

- 新增 1 个 Lucide v0.525.0 图标 `"highlighter"` 到 `frontend-uni/src/components/l-icon/paths.js`。
- 底部悬浮栏 `.qsp-bar` 保持紧凑双组胶囊布局（平板/桌面单行，窄手机 `<560px` 自动两行居中）：
  - **状态提示条 `.qsp-badge`**（仅非穿透态显示，且可点击切换提笔即写）：
    - `inputMode === 'pen'`：`仅笔书写 · 手指直接答题与滚动` + 轻按钮 `[提笔即写: 开/关]`
    - `inputMode === 'all'`：`草稿模式 · 直接勾画，点「穿透答题」选答案`（若本机曾检测到笔，可提示点「仅笔」切防误触）
  - **工具组 1**：`[画笔]` `[荧光笔]` `[橡皮]` `|` `[3 色圆点]` `[细/粗 或 整笔/局部]`
  - **操作组 2**：`[撤销]` `[清空]` `|` `[仅笔]` `[穿透答题]` `[收起]`
- 全部颜色、圆角、间距、动效严格走 `tokens.generated.css` 语义变量，`lint-pages --strict` 0 error。

---

## 5. 接线边界与文件清单

| 文件 | 变更角色 |
|---|---|
| `frontend-uni/src/utils/scratchpad-input.js` | **新建**：纯输入分流状态机、UI 排除区判定、跨平台 Safari `stylus` / Chromium `pen` 守卫、延迟挂载预唤醒接力 `installWakeOnPen`、偏好读写 |
| `frontend-uni/src/utils/scratchpad-ink.js` | **新建**：高刷 `getCoalescedEvents` 归一化、EMA 压感 + 速度变宽轮廓生成、荧光笔倾角宽度、双锚点整笔擦除几何命中检测 `hitTestStroke` |
| `frontend-uni/src/utils/scratchpad.js` | **更新**：兼容保留全部旧导出；`createScratchStore` 支持 `eraseStrokes` 批次撤销；`renderStroke / renderAllStrokes` 支持双锚点平移与裁剪、变宽轮廓、荧光笔单笔统一透明度 |
| `frontend-uni/src/components/l-icon/paths.js` | **更新**：新增 `"highlighter"` SVG path |
| `frontend-uni/src/components/q-scratchpad/q-scratchpad.vue` | **更新**：集成待命提笔即写与 `adoptWakeStroke` 接力、双层离屏缓存画布、双锚点跟随滚动（主列+粘性材料）、荧光笔/整笔擦/笔尾橡皮/悬停圆点、仅笔⇄手笔同画切换 |
| `frontend-uni/src/pages/practice/practice.vue` | **更新**：保留 `scratchEverOpen` 延迟挂载（兼容 `perf-and-ui-fixes.test.js`），未挂载前由 `installWakeOnPen` 接力首次落笔；传入 `:blocked`（抽屉/弹层开时暂停） |
| `frontend-uni/src/pkgA/exam/exam.vue` | **更新**：传入 `:blocked` 以防交卷弹窗/答题卡/续练抽屉开启时误唤醒草稿 |
| `frontend-uni/tests/scratchpad-pencil.test.js` | **新建**：覆盖输入分流、Safari/Android 滚动锁、排除区判定、逐点压感轮廓、倾角荧光笔、整笔擦除+批次撤销、锚点坐标换算与兼容旧笔迹的完整 TDD 单测 |

---

## 6. 留给实现阶段决定的细节（Left to the Builder）

- 压感/速度曲线的具体微调系数（在保证单测断言与视觉笔锋自然的前提下调优）。
- `ResizeObserver` 与 `scroll` 的 `rAF` 调度封装细节及事件清理顺序。
- 窄屏（`<560px`）工具栏两行折行的具体断点像素值。
