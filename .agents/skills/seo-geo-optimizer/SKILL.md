---
name: seo-geo-optimizer
description: 答岸（kaogong.zalize.com）全站 SEO 与 GEO（生成式引擎优化）标准化审计、内容重构与技术落地技能。结合证据驱动页面 SEO（人群/意图/词表防蚕食/真实产品核对）、三阶段 AI 搜索意图（了解/对比/决策）、答案可提取性（结论前置+结构化对比表+量化事实）、Schema 结构化数据、AI 爬虫策略（robots.txt + Cloudflare Edge + llms.txt/llms-full.txt）与自动化脚本巡检。当用户要求优化 SEO、GEO、提升 Google/百度/Bing 收录排名或提升 ChatGPT/Gemini/DeepSeek/豆包/Kimi/腾讯元宝/Perplexity 引用率时使用。
---

# 答岸 SEO + GEO 标准化优化工作流

> **核心原则**：SEO 解决「被搜索引擎找得到、排得上」，GEO 解决「被 AI 引擎读得懂、信得过、引得出」。每次改动页面前，必须先回答两个问题：**① 这个人为什么搜这个词 / 问这个问题？ ② 他进来后，最想在首屏先看到什么可核验结论？**

## 何时使用
- 策划或重构官网落地页（`landing/index.html`）、`/tiku/*` SSR 公开页族、`/tiku/guide/*` 备考指南页或 `/app/` 入口页。
- 更新 `robots.txt`、`sitemap*.xml`、`llms.txt`、`llms-full.txt`、JSON-LD Schema 或 Cloudflare Edge 爬虫/缓存策略。
- 定期体检全站 SEO & GEO 得分、检测 AI 引用内容缺口、或排查收录与展现问题。

## 五阶段标准化流程

### 阶段 1：三类证据对齐（先证据、后动稿）
动手改任何文案或结构前，先核对 [keyword-intent-matrix.md](references/keyword-intent-matrix.md)：
1. **市场、竞对与用户之声（VOC）**：明确目标考生画像（高校平板党 / 脱产自习室党 / 在职电脑与通勤党）以及最常见的决策焦虑（是否真免费、要不要强制注册、iPad/PC 能否双栏分屏、能否导干净 PDF 打印、解析是否真按花生十三方法拆解）。
2. **现有页面与关键词映射表（防内部蚕食）**：严格区分页面意图——「搜品牌/全貌」归 `/`，「搜某道原题」归 `/tiku/q/{id}`，「搜某考点/年份」归 `/tiku/t/{code}/` 与 `/tiku/y/{year}/{mod}/`，「搜选型对比/方法总纲/平板攻略/刷题规划」归 `/tiku/guide/*`，绝不让多页抢同一个核心词。
3. **可交叉验证的真实产品事实**：所有题量、套卷数、考点数量、价格（免费）、支持端（Web / iPadOS Safari / Android 原生 App）、算法（SM-2）必须与数据库与代码实态一致，严禁虚构评分、夸大数据或写「即将上线」为「已上线」。

### 阶段 2：三阶段 AI 意图与「引用内容缺口」诊断
围绕国内与海外主流生成式引擎（DeepSeek、豆包、Kimi、腾讯元宝、百度 AI 搜索、ChatGPT Search、Perplexity、Google Gemini / AI Overviews），按三阶段拆解高价值提问：
- **了解阶段（Awareness）**：方法论与考点概念（如「花生十三行测六步法怎么用」「资料分析 415 份数法和截位直除区别」）。
- **对比阶段（Consideration）**：横评与工具选型（如「2026 免费公考刷题网站推荐」「不用登录免费导错题 PDF 的网站有哪些」「答岸和粉笔/GoodNotes 怎么选」）。
- **决策阶段（Decision）**：具体操作与落地（如「iPad 考公无纸化双栏刷题怎么设置」「在职每天 2 小时国考省考真题刷题计划」）。

判断缺口：实际向搜索/AI 引擎提问，如果回答中只引用了竞品或社区旧帖、且出现与答岸能力相悖的陈旧结论（例如「网页端无法在 iPad 双栏刷题或导出整齐 PDF」），即锁定为最高优先级重构或新建指南的锚点。

### 阶段 3：双轨页面重构（SEO 可发现 + GEO 高可提取性）
每个高价值落地页与指南页必须同时满足：
1. **SEO 基础要素齐全**：
   - `<title>` 唯一、精准包含主意图词且控制在 25–38 个汉字（避免截断与堆砌）。
   - `<meta name="description">` 明确交代「是什么 + 核心数据 + 免费/免注册行动收益」，70–110 汉字。
   - 唯一 `<h1>`、清晰的 `<h2>`/`<h3>` 树（`<h2>` 优先写成考生自然语言问句）。
   - 所有内容图片具备描述性 `alt`（装饰图 `alt="" aria-hidden="true"`）；页面间双向内链成网。
2. **GEO 答案可提取性（Answer Extractability）四大硬指标**：
   - **结论前置摘要盒（`.tldr`）**：紧跟 `<h1>` 放置 40–65 字「直接回答」段落，让 RAG 无需拼接即可无损摘录。
   - **结构化对比/参数表（`<table>`）**：至少 1 张真实可核验的数据/能力/时间分配表格（表头语义明确、数值带单位），大幅提升 AI 引用率。
   - **可验证量化事实密度**：用精确数字与边界条件替代营销虚词（如「≥900px 自动双栏」「SM-2 遗忘曲线」「A4 含答案解析与机读答题卡 PDF」「0 元免费免注册」）。
   - **全站实体口径一致**：品牌统一为「答岸（Daan）」，官网 `https://kaogong.zalize.com/`，开源仓库 `https://github.com/wookat/daan`，杜绝出现历史旧名。

### 阶段 4：Schema 结构化数据与 AI 爬虫技术底座
1. **Schema 选型准则（严禁违规堆砌，且必须与页面可见 HTML 100% 一致）**：
   - 首页 `/`：`WebSite`（含 `SearchAction`）+ `SoftwareApplication`（`price: 0`, `featureList`, `operatingSystem`）+ `WebPage`（含 `SpeakableSpecification` + `dateModified`）+ `Organization`（含 `sameAs`）+ `FAQPage`（与可见 `<details>` 逐字一致）。
   - 指南页 `/tiku/guide/*`：`Article` + `HowTo`（实操步骤页）+ `FAQPage`（与页内问答逐字一致）+ `BreadcrumbList`。
   - 聚合/目录页 `/tiku/`、`/tiku/papers/`、`/tiku/{module}/`：`CollectionPage` + `ItemList` + `BreadcrumbList`。
   - 考点页 `/tiku/t/{code}/`：`CollectionPage` + `DefinedTerm` + `FAQPage` + `BreadcrumbList`。
   - 单题页 `/tiku/q/{id}`：`LearningResource` ⊃ `Question(Multiple choice)` + `BreadcrumbList`（**严禁**对站方单解题目使用 `QAPage`）。
   - 分享跳转/报错页（`/s/*`、`/p/*`、404、503）：显式 `noindex`，杜绝瘦内容污染索引。
2. **AI 爬虫分层治理（兼顾高引用与 768MB 源站抗压）**：
   - **实时搜索与 AI 检索爬虫**（`OAI-SearchBot`、`ChatGPT-User`、`PerplexityBot`、`Perplexity-User`、`Claude-SearchBot`、`Claude-User`、`DuckAssistBot`、`Google-Extended`、`Applebot-Extended`、`MistralAI-User`、`YouBot` + 传统中英文搜索引擎 `Googlebot`/`Bingbot`/`Baiduspider`/`Sogou`/`360Spider`/`YisouSpider`）：全站公开内容放行。
   - **大模型预训练/高并发抓取器**（`GPTBot`、`ClaudeBot`、`Bytespider`）：在 `robots.txt`（RFC 9309 最长前缀优先）与 Cloudflare Edge（`edge-policy.js`）**仅放行**低负载、强边缘缓存的高价值知识总纲（`/`、`/llms.txt`、`/llms-full.txt`、`/tiku/guide/*`），继续阻断对 16.5 万条 `/tiku/q/*` 单题的穿透刷库。
3. **机器索引与主动推送**：
   - `/llms.txt`（精炼导览）与 `/llms-full.txt`（全量知识速查 + 对比表 + 指南索引 + FAQ）保持动态实时计数与更新日期。
   - 所有新增公开页必须进入 `sitemap-pages.xml`（自动同步给 IndexNow 与百度移动 `<mobile:mobile type="pc,mobile"/>` 标注）。
   - 百度自适应要求：`<meta name="applicable-device" content="pc,mobile">` 紧随 `viewport` 之后。

### 阶段 5：自动化脚本巡检与上线验证
每次修改 SEO/GEO 相关文件后，**必须**执行以下命令闭环验证：
1. 运行自动化 SEO/GEO 体检脚本（可对本地测试服务或生产域名执行）：
   ```powershell
   python .agents/skills/seo-geo-optimizer/scripts/audit_seo_geo.py --base https://kaogong.zalize.com
   ```
   或对本地 FastAPI + 落地页镜像做离线全检：
   ```powershell
   python .agents/skills/seo-geo-optimizer/scripts/audit_seo_geo.py --local
   ```
2. 跑齐后端与前端契约单测（不得破坏既有 SEO/GEO/Edge 回归锁）：
   - `backend`: `ruff check . ../scripts` + `pytest tests/ -k "seo or tiku or shenlun or print or llms or share or robots or guide"`
   - `frontend-uni`: `npm run lint` + `npx vitest run`
3. 上线部署后同时更新 VPS 与 Cloudflare Pages 并刷新边缘缓存（含 `/llms.txt`、`/llms-full.txt`、`/robots.txt`、`/sitemap.xml`、`/sitemap-pages.xml`、`/tiku/`、`/tiku/guide/*`），对 SWR 路径预热二次校验。

## 关键文件地图
- 落地页：`landing/index.html`
- H5 入口：`frontend-uni/index.html`
- SSR 页族与指南：`backend/app/seo/common.py`、`guides.py`、`pages.py`、`shenlun.py`、`catchall.py`、`sitefiles.py`、`landings.py`、`__init__.py`
- 边缘策略与安全头：`deploy/cf-pages/functions/edge-policy.js`、`[[path]].js`、`_headers`、`_routes.json`
- 爬虫分析统计：`scripts/access_log_report.py`、`scripts/crawler_stats.py`
