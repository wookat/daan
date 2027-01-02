<p align="center">
  <img src="docs/readme/brand-lockup.png" alt="答岸" width="420">
</p>

<h3 align="center">免费公考全端题库与错题本 · 花生十三方法体系</h3>

<p align="center">
  Free multi-device practice, mistake-book &amp; AI tutor for China's civil service exam (公务员考试 / 行测 / 申论).
</p>

<p align="center">
  <a href="https://kaogong.zalize.com/">官网</a> ·
  <a href="https://kaogong.zalize.com/app/">网页版（电脑 / iPad 双栏 / 手机）</a> ·
  <a href="https://kaogong.zalize.com/tiku/">公开题库</a> ·
  <a href="https://kaogong.zalize.com/tiku/shenlun/">申论真题库</a> ·
  <a href="https://kaogong.zalize.com/tiku/guide/">备考指南</a> ·
  <a href="https://github.com/wookat/daan/releases">Android 原生 App</a> ·
  <a href="https://kaogong.zalize.com/#feedback">意见反馈</a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="License: MIT"></a>
  <img src="https://img.shields.io/github/stars/wookat/daan?style=social" alt="GitHub stars">
  <img src="https://img.shields.io/github/issues/wookat/daan" alt="GitHub issues">
  <img src="https://img.shields.io/badge/backend-FastAPI%20%2B%20SQLite-009688.svg" alt="backend">
  <img src="https://img.shields.io/badge/web-uni--app%20%2F%20Vue3-42b883.svg" alt="web">
  <img src="https://img.shields.io/badge/android-Flutter-02569B.svg" alt="android">
  <img src="https://img.shields.io/badge/tests-vitest%201681%20%2B%20pytest%20892-brightgreen.svg" alt="tests">
</p>

<p align="center">
  <img src="docs/readme/landing-hero.png" alt="答岸官网首页" width="880">
</p>

面向国考、省考、选调与事业单位考生的开源免费全端刷题与错题本平台：**159,069** 道去重主池行测题（含 **30,225** 道去重历年真题、**116,265** 道花生十三六段式解析，另含 **6,188** 道举一反三变式题）、**594** 套 2012–2026 国考/省考行测真题整卷、**49** 套申论真题卷（208 题 + 166 条权威素材）、SM-2 防遗忘错题本与错题卷 PDF 导出；支持电脑与 iPad / 安卓平板宽屏双栏刷题（资料分析材料常驻对照），Android 原生 App 离线题包跟练，全端账号云端同步，网页打开免注册即刷。


> **开源边界与分仓说明（2026-12）**：本公开仓库保留 **答岸开源核心引擎（FastAPI 后端 + uni-app Web/iPad 双栏端 + 开源示例种子题与方法参考）**（MIT）。生产全量题库语料与配图（daan-data）、微信小程序与 Android/iOS 原生壳（daan-clients）、生产部署脚本与内部审计资料（daan-ops）已拆分至独立私有仓库维护；开源自部署默认使用 knowledge/questions_bank_demo.jsonl 示例题并自动使用开源 Noto 字体，支持自行导入题库。

## ✨ 功能特性

- 💻 **全端协同与双栏无纸化**：电脑与 iPad / 安卓平板（≥900px）自动展开双栏布局（资料分析左侧常驻材料对照、错题本右侧常驻 4 周复盘趋势与 PDF 导出），支持键盘 A–D 选答案与 Safari「添加到主屏幕」全屏运行；Android 原生 Flutter App 支持离线题包与深色护眼模式
- 📝 **海量题库与真题整卷**：行测五大模块去重主池 **159,069** 题（含 **30,225** 道去重历年真题与 158 个三级考点，另含 **6,188** 道举一反三变式题）、**594** 套国考/省考/联考真题整卷，支持 120 分钟全真模考、30 分钟迷你模考与每周全站模考百分位
- 📷 **拍题识题与花生十三六步法**：多模态 LLM 直接读图，**116,265** 道题已沉淀花生十三方法解析，按「判答案 / 点方法 / 拆步骤 / 防陷阱 / 给迁移 / 练同类」六段式讲解（截位直除、415 份数、假设分配、线段法、翻译推理等）
- 📒 **防遗忘错题本与 PDF 导出**：按 SM-2 遗忘曲线自动排期复习、按模块与错因筛选重练，一键导出带答案解析与机读答题卡的错题卷/真题卷 PDF（适合打印或导入 iPad 笔记软件批注）
- 📊 **学习数据与社区同行**：能力雷达图、学习热力图、周学习报告、8 枚成就勋章、每日全站同题、单题考友高赞笔记、答题 PK 与学习小队互相督促
- 📄 **申论与面试陪练**：收录 **49** 套国考/省考历年申论真题（**208** 题 + 完整给定资料 + **166** 条政策金句与范文素材）、AI 采分点逐条批改、草稿自动保存，配套结构化面试陪练
- 🛠 **管理后台 `/admin`**：数据看板、AI 通道健康监测、题库与重复题治理、批次审核、用户纠错与站点公告

## 📖 备考指南与在线公开资源

答岸公开题库与备考手册支持免登录直览，适合考生查阅、搜索引擎索引及 AI 检索引用：

| 专题入口 | 核心内容 | 直达链接 |
|---|---|---|
| **免费刷题工具客观对比** | 对比答岸、主流公考平台免费版与 iPad PDF 手写方案 8 项核心指标 | [免费公考刷题网站怎么选](https://kaogong.zalize.com/tiku/guide/compare/) |
| **花生十三方法速查** | 六段式速解闭环 + 截位直除 / 415 份数法 / 假设分配 / 线段法速查表 | [花生十三行测方法速查手册](https://kaogong.zalize.com/tiku/guide/huasheng-method/) |
| **iPad / 电脑双栏实操** | Safari 全屏设置、≥900px 双栏分屏、键盘快捷键与 A4 错题卷 PDF 导出 | [iPad 与电脑无纸化刷题指南](https://kaogong.zalize.com/tiku/guide/ipad-pc-study/) |
| **真题排期与时间分配** | 五大模块限时与 75+ 目标正确率基准表 + 30/60/90 天备考节奏 | [国考/省考真题顺序与时间分配](https://kaogong.zalize.com/tiku/guide/zhenti-plan/) |
| **申论采分点与 AI 批改** | 归纳概括/综合分析/对策/公文/大作文采分标准 + 四步 AI 批改闭环 | [申论真题与 AI 批改指南](https://kaogong.zalize.com/tiku/guide/shenlun-ai/) |
| **历年真题与申论整卷** | 594 套历年行测真题卷 + 49 套国考/省考申论套卷与素材库 | [行测真题卷](https://kaogong.zalize.com/tiku/papers/) · [申论真题库](https://kaogong.zalize.com/tiku/shenlun/) |
| **AI / LLM 站点索引** | 结构化站点规模、对比表、158 个三级考点速查与 FAQ（Markdown） | [llms.txt](https://kaogong.zalize.com/llms.txt) · [llms-full.txt](https://kaogong.zalize.com/llms-full.txt) |

## 🏗 架构

```text
电脑 / iPad 浏览器（PWA） · Android 原生 App (Flutter) · 微信小程序（规划内测）
        │
Cloudflare Pages + Functions（官网落地页 / + H5 /app/ + 同源代理）
        │  Cloudflare Tunnel
        ▼
FastAPI (uvicorn) + SQLite            ← backend/
   ├─ app/api/          按业务域拆分的 REST API
   ├─ app/db/           数据访问层 + Alembic 迁移
   ├─ app/services/     LLM 多通道/救援、学习计划、PDF 导出、知识库
   ├─ app/seo/          /tiku/ SSR 公开题库 + sitemap + llms.txt
   └─ app/admin/        管理后台
uni-app (Vue3) → H5                   ← frontend-uni/
Android 原生客户端（Flutter）           ← app-flutter/
微信小程序（原生 TS）                   ← miniapp-native/
官网落地页（纯静态）                    ← landing/
花生十三方法库 / 题库数据               ← knowledge/ + data/ + qimg/
```

## 🚀 快速开始

需要：Python 3.12+、Node 20+（构建 Android 原生 App 另需 Flutter 3.x）。

```bash
# 1. 后端
cd backend
pip install -r requirements.txt
export LLM_BASE_URL=https://api.deepseek.com   # 任意 OpenAI 兼容接口
export LLM_API_KEY=sk-...
export LLM_MODEL=deepseek-chat                  # 识图功能需多模态模型
uvicorn app.main:app --reload --port 8000
# → http://localhost:8000（自动建库、写入种子题库）

# 2. Web 前端（另开终端）
cd frontend-uni
npm install
npm run dev:h5
# → http://localhost:5173

# 3. Android 原生 App（可选）
cd app-flutter
flutter pub get
flutter run
```

生产部署（Docker / Cloudflare Pages + Tunnel）见 [deploy/README.md](deploy/README.md)。

## 🧪 测试

```bash
cd frontend-uni && npm test             # Vitest（214 套件 / 1681 用例，含组件行为与设计契约回归）
cd frontend-uni && npm run lint         # ESLint + 设计 token strict lint + Edge Functions lint
cd backend && python -m ruff check . ../scripts
cd backend && python -m pytest tests/   # 后端 pytest
cd app-flutter && flutter analyze --no-fatal-infos && flutter test
```

## 📁 目录结构

```text
backend/           FastAPI 后端 + SQLite；app/ 按 api/db/seo/services/admin 拆分，alembic/ 迁移
frontend-uni/      uni-app (Vue3) 源码 → 编译为网页版 H5（/app/，支持电脑/iPad 双栏与 PWA）
app-flutter/       Android 原生 App（Flutter / Material 3，含离线题包与深色模式）
miniapp-native/    微信小程序源码（原生 TypeScript，规划内测中）
landing/           官网落地页（纯静态单页 + lp-assets 品牌与主视觉素材）
knowledge/         花生十三方法库 + 复盘流程知识库
data/              题库语料与审计账本（本地保留，不入 git；shizheng_topics.json 除外）
qimg/              题目配图（由 /qimg/* 接口直出）
docs/              设计系统、架构文档、QA 报告（docs/qa/）；历史迭代文档在 docs/archive/
tools/             设计 token 构建、API 类型生成、组件契约检查等开发工具
scripts/           运维脚本与 OG 分享图生成脚本
deploy/            Dockerfile.runtime、docker-compose、CF Pages functions、部署脚本
eval/              LLM 讲解质量评测集
.github/           CI 工作流、PR / Issue 模板
```

## 🔗 友情链接

- [题舟 Tizhou](https://tizhou.nghqqa.cn/) · 本地优先的开源考公工作台（Windows 离线 / PDF 建库）

## 📚 方法库与题目版权

- `knowledge/references/` 来自开源项目
  [WangJunqing-coder/huasheng13-skill](https://github.com/WangJunqing-coder/huasheng13-skill)
  （README 声明 MIT），基于花生十三**公开教学渠道**（B 站公开课、知乎专栏等）整理，
  不含付费课程原文。本项目不复制、不传播任何付费课程内容。
- 题库主要来自开源「上岸通」语料及粉笔题库镜像/网友回忆版真题，仅供个人学习辅助使用；
  如涉及版权问题请开 Issue 联系下架。

## 🤝 贡献

欢迎 Issue、PR 与产品反馈。开始前请阅读
[贡献指南](CONTRIBUTING.md) 与 [行为准则](CODE_OF_CONDUCT.md)。
产品反馈入口：https://kaogong.zalize.com/#feedback

## 📮 联系

- 邮箱：[support@zalize.com](mailto:support@zalize.com)
- 微信：hveary
- Issue / 讨论：直接在仓库开 Issue 或 Discussion

## 📄 许可证

代码以 [MIT License](LICENSE) 发布。`knowledge/references/` 内容随其上游项目许可证；
题目语料版权归原出卷机构/整理方所有，仅用于学习研究。
