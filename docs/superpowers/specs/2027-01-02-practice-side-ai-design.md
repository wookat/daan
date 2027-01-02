# 刷题页侧边 AI 问答设计方案

- **日期**：2027-01-02
- **范围**：答岸 H5 刷题页（`frontend-uni/src/pages/practice/practice.vue`）+ 复用并扩展后端追问接口（`backend/app/api/ai.py`、`backend/app/services/engine.py`、`backend/app/services/team.py`）

---

## 1. 背景与意图

新人刷题时，经常在读题或看解析过程中卡在专业术语/基础概念上（例如常识判断法律题里的“善意 / 善意取得”）。当前刷题页只有解析底部的「用花生十三方法详解这道题」，点击后会 `switchTab` 跳转到独立问答 Tab（`pages/ask/ask`），中断刷题节奏；未作答前更没有任何站内求助入口，用户只能切出去截图问外部 AI（豆包等）。

本需求的目标是把**轻量、就地、结合当前题上下文的 AI 助教**直接放进刷题页：桌面端利用右侧 `#aside` 的现有留白常驻展示，移动端通过底栏工具拉起抽屉，让用户不离页、不打断节奏就能秒问概念与解析细节。

---

## 2. 目标、非目标与反目标

### 目标（Goals）
1. **桌面端（H5 `≥900px`）右侧常驻**：在 `practice.vue` 右栏 `答题卡` 下方直接展示 `AI 助教` 卡片；`键盘快捷键` 卡片默认折叠成单行可展开条（仍保留「自定义」按钮），把首屏右栏主空间留给 AI 问答。
2. **移动端（H5 `<900px`）一套组件复用**：底栏 `kg-action-bar` 工具区新增 AI 图标按钮（`≥900px` 自动隐藏，与移动端答题卡按钮口径一致），点击拉起 `kg-sheet` 抽屉展示同一 `AI 助教` 组件。
3. **作答前 / 后双模式（用户已确认方案 A）**：
   - **未揭晓态（作答前，或 `deferMode` 整组未提交前）**：允许提问，但走「审题不剧透」模式——服务端强制忽略解析与答案字段，只解释专业名词、背景知识与审题思路，严禁透露或暗示选项答案。
   - **已揭晓态（已作答出解析、背题模式 `beiMode`、`deferMode` 提交后）**：自动切换「结合解析追问」模式，上下文带上题干、标准答案、已有解析和用户所选，针对性解释错因与考点细节。
   - **模考态（`examMode`）**：完全隐藏侧栏 AI 卡片、移动端 AI 按钮及划词浮钮，维护模考真实性。
4. **桌面端 H5 划词即问**：在桌面精细指针设备（`hover: hover` 且 `pointer: fine`）上，在题干、材料、选项文字或解析中用鼠标选中 1–40 字词语（如“善意”），在选区附近弹出轻量浮钮「问 AI『善意』」，点击直接发送「这道题里的『善意』是什么意思？」。移动端/触摸屏保留原有「长按选项排除」手势与底栏 AI 抽屉，不做触摸划词，避免与 `@longpress` 及系统复制菜单冲突。
5. **按题隔离、本场保留（含结算页逐题回顾）**：会话状态提升至 `practice.vue` 页面级内存存储（桌面卡片与移动抽屉共享同一份状态），按当前题键隔离；切到下一题自动切上下文，切回上一题或从结算页点「逐题回顾」（含 `deferMode` 提交后回看）仍保留本场对话；仅在开启新一组练习、`leave()` 或 `onUnload()` 时清空并中止全部在途请求。
6. **快速流式输出、门禁一致与配图题防编造**：复用现有 `POST /api/followup/stream`（`think=False`，首字快）及非 H5 `/api/followup` 降级，沿用 `ensureAccess()` 访问码校验与服务端限速；含配图题目（图形推理、图表型资料分析）首版继续走纯文本快通道，并在前端提示“侧栏暂不看图”且在上下文注入防编造约束，避免模型臆造图像内容。

### 非目标（Non-Goals）
- **不把「用花生十三方法详解这道题」迁入侧栏**：解析区底部的深度详解按钮及其跳转 `pages/ask/ask`、`curAskSeen` / `openSeenAsk` 逻辑保持原样。
- **不写入云端/本地独立问答历史**：侧栏问答定位为“随手问”的临时辅助，不落库到 `/api/ask/sessions` 或 `askSessions`，避免污染独立 AI 问答页会话列表。
- **本期不改微信小程序与 Flutter 客户端**：聚焦 H5 刷题页及共享后端 API（后端接口保持多端兼容，后续客户端可直接接入）。
- **本期不扩展到模考页（`pkgA/exam/exam`）与错题本页（`pages/book/book`）**。
- **首版不做侧栏多模态看图**：含配图题目（图形推理/图片型资料分析）不走视觉模型（避免拉高延迟与成本），仅传文字并在界面与上下文中显式告知“未附带图片、禁止臆造图中信息”（作答出文字解析后仍可围绕解析追问规律）。（*实施方默认决定，可按需调整*）

### 反目标（Anti-Goals）
- **剧透翻车**：未作答或整组未提交时，AI 绝不能直接/间接报出正确选项字母或逐项判对错。
- **模考透题**：`examMode` 下任何入口都不能露出或触发 AI。
- **键盘快捷键串扰**：在 AI 输入框打字或按 Enter 时绝不能触发刷题快捷键（`A–D`、`Enter` 下一题、`←/→`、`G`、`X`）；焦点离开输入框后原有快捷键必须正常恢复。
- **破坏既有设计系统与测试锁**：不得引入未登记的硬编码色值、`<12px` 字号、`700/800` 字重、深色模式适配缺失、或破坏 `practice-r465-audit.test.js` / `test_track_whitelist_sync.py` / `kg-sheet` 历史返回行为。
- **360px/375px 底栏挤压变形**：移动端底栏新增 AI 图标后，进度条、工具图标区与主按钮仍需单行排布、无换行无裁切。

---

## 3. 约束与现有机制

- **样式与深色模式**：必须只使用 `frontend-uni/src/styles/tokens.generated.css` 语义变量（`--card`、`--fill`、`--line`、`--ink*`、`--brand*`、`--ok*`、`--bad*`、`--info*`、`--fs-*`、`--sp-*`、`--r-*`），字号 ≥12px（`--fs-caption`），字重仅 `400/500/600`，自动兼容 `.theme-dark`。
- **右栏布局约束**：`KgTwoCol`（`tablet` 模式）在 `≥900px` 显示 `#aside`（宽 `336px / 344px / 368px`，资料分析带材料时 `392–444px`），`position: sticky; max-height: calc(100vh - var(--window-top, 0px) - var(--sp-16)); overflow-y: auto`。
- **现有测试锁**：
  - `frontend-uni/tests/practice-r465-audit.test.js`：禁止 `practice.vue` 样式出现 `<12px` / `<24rpx`；锁定 `.top-mod` / `.icon-btn` / `.rz` / 既有 3 个 `kg-sheet`（`cardOpen`/`toolsOpen`/`reportOpen`）正则匹配。
  - `backend/tests/test_track_whitelist_sync.py`：前端源码中所有 `trackEvent('...')` 事件名必须在 `backend/app/services/team.py` 白名单中同步登记。
  - `backend/tests/test_user_feedback_sso_ai_speed.py`：锁定 `/api/followup/stream` 默认 `think=False, with_thinking=True` 及 SSE `data: {"d":...}` / `event: done` 协议，新参数必须完全向后兼容。
- **离线题包态**：`practice.vue` 存在 `offline === true` 模式；离线时禁止发起 AI 请求并在卡片/抽屉内明确提示「离线题包模式暂不支持 AI 问答，联网后可用」。
- **单页多入口兼容**：`practice.vue` 会在不重载页面的情况下同页开下一场（`retryGroup`、`retryWrong`、`reinforceWeak`、`startVariantItems`、每日一练、时政题 `_sz`），会话重置必须绑定到新题组启动或离页，不能只靠组件 `onLoad`/`onUnload`。

---

## 4. 方案对比与选型

| 方案 | 做法 | 权衡 | 结论 |
|---|---|---|---|
| **方案 1（已选）** | 右栏在答题卡下方常驻 `AI 助教` 卡片 + `键盘快捷键` 默认折叠为单行 + H5 划词即问 + 移动端底栏拉起同组件 `kg-sheet` | 零点击成本、新手一眼看到输入框且不遮挡答题卡；后端增量极小；75 题长卷或资料分析带长材料时右栏需局部滚动 | **采用** |
| **方案 2** | 右栏顶部用双 Tab 切换 `[答题卡 \| AI 助教]` | AI 对话纵向阅读高度最大；但初次进入看不到 AI 输入框，新人发现成本高，且与答题卡互斥 | 放弃 |
| **方案 3** | 在方案 1 基础上把「用花生十三方法详解这道题」也内联到侧栏跑 `/api/explain/stream` | 彻底不离页；但深度详解走长思考模型（首字 20–40s）且输出结构极重，350px 窄栏拥挤且与 `ask.vue` 重复建设 | 放弃 |

用户明确选择 **方案 1** 并确认采用 **作答前/后双模式（A）**。

---

## 5. 架构与行为设计

### 5.1 后端接口扩展（向后兼容）

涉及文件：`backend/app/api/ai.py`、`backend/app/services/engine.py`、`backend/app/services/team.py`。

1. **接口入参扩展**（`POST /api/followup` 与 `POST /api/followup/stream`）：
   - 原有字段不变：`uid`、`question_text`、`explanation`、`history`、`query`。
   - 新增可选字段：
     - `reveal: bool = True`：缺省为 `True`，确保现有 `ask.vue` 及旧客户端行为零变化；仅当显式传入 `False`（布尔 `False`）时进入「审题不剧透」模式。
     - `user_answer: str | None = None`：用户所选答案（截断至 16 字符），仅在 `reveal=True` 时生效。
     - `correct_answer: str | None = None`：题库标准答案（截断至 16 字符），仅在 `reveal=True` 时生效。
     - `module_name: str | None = None`：模块名（截断至 32 字符，如「常识判断」），用于帮助模型定位学科语境。
2. **服务端防剧透硬边界**（`engine.py`）：
   - 当 `reveal=False` 时，**强制清空** `explanation`、`correct_answer`、`user_answer`，绝不拼入任何 LLM prompt 消息，避免客户端误传或旧状态残留导致泄题。
   - 新增 `FOLLOWUP_CONCEPT_SYSTEM`：
     - 定位：公考刷题概念助教（学生正在审题，尚未作答）。
     - 规则：用通俗中文解释学生提问的专业术语、法律/经济/科技概念、常见公式或审题切入点（必要时举 1 个简短生活例子）；**严禁**透露或暗示本题正确答案字母、严禁逐项评价 A/B/C/D 对错；若学生直接索要答案，礼貌提示「先试着选一个答案，提交后我再结合解析帮你逐项拆解」；简明扼要、窄栏阅读友好的 Markdown；禁止 LaTeX，算式用纯文本；不编造。
   - 当 `reveal=True` 时，沿用 `FOLLOWUP_SYSTEM`；构造上下文消息时按需拼接 `模块`、`题目`、`标准答案`、`用户所选`、`已有解析`（若解析为空则不输出空白“讲解：”段落）。
   - 仍走 `think=False`、`max_tokens=1500`、现有 `rl(request, "ai_followup", 30, 300, uid)` 与 `check_access(x_access_code)`。
3. **埋点白名单**（`backend/app/services/team.py`）：
   - 白名单新增：`"practice_ai_send"`、`"practice_ai_select"`、`"practice_ai_open"`。

### 5.2 前端纯逻辑层（`frontend-uni/src/practice/side-ai.js`）

抽离无副作用纯函数，便于 Vitest 直接覆盖所有状态机边界：
- `isPracticeAiRevealed({ examMode, deferMode, resultSent, beiMode, picked })`：
  - `examMode` 为真 → `false`（且整个功能隐藏）。
  - `beiMode` 为真 → `true`。
  - `picked && (!deferMode || resultSent)` → `true`。
  - 其余 → `false`。
- `practiceAiQuestionKey(q, idx)`：`q && q.id ? 'q:' + q.id : 'idx:' + idx`（兼容时政题 `_sz` 与无 id 离线题）。
- `buildSideAiContext(q, { reveal, picked, beiMode, moduleName })`：
  - `questionText`：复用 `askPrefill(q.question, q.options)`（若题干已含材料则自然包含，单次上限 2400 字符防过长）。若 `questionImages(q).length > 0` 或任意选项含 `optionImages(q, k).length > 0`，追加明确提示段：`[注：本题包含配图/图示，当前问答未传入图片，请勿猜测或编造图中图形或数据内容；若问题依赖看图，请如实说明]`。
  - `hasImages`：布尔值，供 UI 在含配图且未揭晓时展示轻量提示。
  - `reveal === true` 时：组装 `explanation`（按 `hs_explanation` → `explanation` → `xp_explanation` 去重拼接，上限 2500 字符）、`correctAnswer = q.answer || ''`、`userAnswer = beiMode ? '' : (picked || '')`。
  - `reveal === false` 时：`explanation = ''`、`correctAnswer = ''`、`userAnswer = ''`。
- `sideAiQuickPrompts({ reveal, picked, answer, beiMode, hasImages })`：
  - 未揭晓且含图（`!reveal && hasImages`）：`['这类图形/图表题一般从哪入手？', '解释题干里的专业名词', '常见解题口诀有哪些？（别剧透）']`。
  - 未揭晓纯文字：`['解释题干里的专业名词', '这道题在考什么考点？', '给点审题思路（别剧透）']`。
  - 已揭晓且答错：`['为什么我选的项不对？', '用大白话讲讲核心概念', '这道题陷阱在哪？']`。
  - 已揭晓且答对 / 背题态：`['用大白话讲讲核心概念', '有更快的秒杀思路吗？', '常考易混点有哪些？']`。
- `extractSelectionTerm(rawText)`：
  - 折叠空白、去掉首尾标点/引号/括号；长度需在 `1..40` 字符内，排除纯标点或单个阿拉伯数字/单个选项字母（避免误触 `A.`、`6.`）。
  - 返回 `{ term, query: '这道题里的「' + term + '」是什么意思？' }` 或 `null`。

### 5.3 前端 API 扩展（`frontend-uni/src/api/ai.js`）

`streamFollowup`（H5 与非 H5 两个分支）新增透传可选字段：
- `reveal`（仅显式传入布尔值时写入 body，默认缺省保持向后兼容）
- `userAnswer` → `user_answer`
- `correctAnswer` → `correct_answer`
- `moduleName` → `module_name`

### 5.4 可复用组件（`frontend-uni/src/components/practice-side-ai/practice-side-ai.vue`）

同时支持桌面侧栏卡片（`variant="card"`）和移动端抽屉内容（`variant="sheet"`）：
- **顶栏**（`card` 态显示完整头；`sheet` 态因 `kg-sheet` 已有标题，仅显示状态行与清空按钮）：
  - 标题「AI 助教」+ 语义标签：未揭晓时 `<kg-tag tone="info">审题不剧透</kg-tag>`；已揭晓时 `<kg-tag tone="ok">结合解析追问</kg-tag>`。
  - 有对话记录时右侧显示「清空」文字按钮（仅清空当前题对话，并中止当前题在途流）。
- **空态与快捷问题**：
  - 当前题尚无消息时，显示一句轻量引导（未揭晓：「选中题干任意词，或直接问概念，绝不剧透答案」；含配图且未揭晓补充「本题含配图，侧栏仅读取文字，暂不识图」；已揭晓：「没看懂解析或选项？直接追问」）+ 3 个可一键发送的快捷提问 chips。
  - 离线态（`offline === true`）展示 `<kg-banner tone="warn">` 提示并禁用快捷提问与输入。
- **消息流与流式渲染**：
  - 用户气泡右对齐（`--brand-soft` / `--brand-text`），AI 气泡左对齐（`--fill` / `--ink`），用 `md()` + `<rich-text>` 渲染 Markdown。
  - 思考/首字前显示状态文案（复用 `thinkingLabel` /「思考中…」）；流式过程中发送按钮切换为「停止」按钮（中止当前题 `AbortController`）。
  - 失败时在 AI 气泡内展示友好错误文案（复用 `failBannerText`）和「重试」按钮。
  - 对话列表在 `card` 模式下设置合理高度上限并独立纵向滚动（`overscroll-behavior: contain`），流式吐字时平滑跟底。
- **页面级状态提升与多题隔离**（*实施方架构决定*）：
  - `threads` 字典与对应 `AbortController` 提升到 `practice.vue`（由独立纯控制器/mixin 管理，传入 `<practice-side-ai>`），避免桌面卡片与移动抽屉状态割裂，也避免进入结算页（`!cur`）时因 `v-if="session && cur"` 卸载组件导致对话丢失。
  - 切换到下一题时：界面立即切到新题线程；原题若仍在流式接收，允许后台静默落入原题线程（不滚屏、不串入新题），切回原题时完整可见。
  - 同一题内若用户**先在未揭晓态问过概念，随后作答（或 `deferMode` 交卷后从「逐题回顾」点回本题）进入已揭晓态**，保留之前的对话，下一条提问自动以 `reveal=true` 携带解析与既往多轮历史继续追问。
- **输入栏与访问码**：
  - 底部紧凑输入行 + 发送按钮（H5 支持 `Enter` 发送、`Shift+Enter` 换行，兼容中文输入法 `isComposing` 守卫）。
  - 发送前调用与 `ask.vue` 一致的访问码检查（`hasAccessCode / fetchAccessInfo / promptAccessCode`），用户取消时不清空已输入文字。
  - 已揭晓且非时政题时，底部可保留一行极轻量文字链「需要完整分步拆解？去花生十三详解 ›」，触发 `deep-explain` 事件调用原 `deepExplain()`。

### 5.5 刷题页集成（`frontend-uni/src/pages/practice/practice.vue`）

1. **右侧 `#aside`（H5 `≥900px`）**：
   - 顺序：`材料对照`（仅资料分析）→ `答题卡` → `<practice-side-ai v-if="!examMode" variant="card" ... />` → `键盘快捷键`（折叠卡）。
   - `键盘快捷键` 卡片默认收起（`kbdExpanded: false`，用户点「展开/收起」可切换并记入本机 `uni.getStorageSync('practiceKbdOpen')`），收起态为单行标题栏（含「键盘快捷键」+「自定义」+ 展开箭头），不丢任何现有能力。
2. **移动端（`<900px`）底栏与抽屉**：
   - `<kg-action-bar>` `#tools` 内新增 AI 按钮（`v-if="!examMode"`，`class="kg-tool kg-tool--m qsp-trig"`，`sparkles` 图标 + 当前题有消息时右上角品牌色小点），`≥900px` 自动隐藏。
   - 新增 `<kg-sheet v-model="sideAiOpen" title="AI 助教">` 承载 `<practice-side-ai variant="sheet" ... />`。
   - `onPKeydown`、`onSwipeStart/End`、`registerNativeBackHandler` 均接入 `sideAiOpen` 守卫。
   - `kg-action-bar` 在 `≤390px` 窄屏下微调图标间距/宽度（若 6 个图标紧促，把「上一题」以外非核心间距收紧或实测确认 360px 不挤断主按钮）。
3. **桌面端 H5 划词即问浮钮**（*实施方默认决定：仅限桌面精细指针，移动端保留长按排除与底栏抽屉*）：
   - 仅 H5 `@media (hover: hover) and (pointer: fine)`：为作答区正文（题干、材料、选项文字、解析正文）启用 `user-select: text`；同时在 `kg-option-group.vue` 的 `pick(k)` 中增加 H5 选区守卫（`window.getSelection()?.toString().trim()` 非空时忽略本次 `click`），防止鼠标拖选选项文字松手后误触发选答案。移动端触摸屏不启用选项文字划词，与既有 350ms `@longpress` 排除选项手势及系统复制栏零冲突。
   - 监听作答主列内 `mouseup` / `selectionchange`（轻量防抖，仅在精细指针设备生效），在 `!examMode && !offline && !scratchOpen && !anySheetOpen` 且 `extractSelectionTerm()` 命中时，在选区上方显示固定定位小药丸 `✨ 问 AI「善意」`（视口边界夹紧）。
   - 点击浮钮：清空选区、隐藏浮钮、发埋点 `practice_ai_select`、通过页面级 AI 控制器直接触发当前题发问（若在宽屏窄于 900px 的桌面窗口则同步打开 `sideAiOpen` 抽屉）。
   - 切题、滚动、点页面空白或按 Esc 时隐藏浮钮。
4. **会话生命周期联动**：
   - **进入结算页（`!cur`，如答完末题或 `finishDefer()` 交卷）**：关闭 `sideAiOpen`、隐藏划词浮钮、中止在途流，但**保留**本场 `threads`（供结算页点击「逐题回顾」查看或继续追问）。
   - **已会排除（`excludeCurrentQuestion`）及撤销恢复**：不清空其它题的 `threads`。
   - **显式开启新一组练习**（`start`、`startDaily`、`startShizheng`、`reviewShizheng`、`startPaper`、`startReinforce`、`startVariantItems`、`retryGroup`、`retryWrong`、`redoSet` 载入、`resumeNow`）或 **`leave()` / `onUnload()`**：清空全部 `threads`、关闭 `sideAiOpen`、隐藏划词浮钮并中止全部在途流。

---

## 6. 留给实施者的决定

- `practice-side-ai` 内部消息气泡圆角、间距、滚动条样式与动画微调（须遵守 `tokens.generated.css` 语义变量和 R465 ≥12px 字号/热区规范）。
- 划词监听的防抖毫秒数、选区浮钮偏移像素及点击外侧关闭事件绑定细节。
- 单元测试用例的具体组织方式与本地浏览器走查脚本（需覆盖 360/375/1440px 浅色与深色两套主题、未揭晓防剧透与已揭晓追问、切题隔离、划词发问、快捷键不串扰、模考隐藏及既有全量回归）。
