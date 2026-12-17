# 题库入库源头全面重构 + 全站每日/每周学习排行榜 — 设计与实施规划

> 日期：2026-12-18  
> 策略：最优默认方案（不打零散补丁，建立单一事实来源与可演进架构）

---

## 项目一：题库入库源头与质量门禁全面重构

### 1. 根因诊断
当前仓库存在 **4 条割裂的入库路径**，且质量规则分散：
1. `POST /api/questions/import`：`content_gate.py` 仅校验 AI 合成题规则（`R8–R13`），未校验题干缺百分数、资料分析缺图表/缺正文、五模块跨模块错分、题干与解析错拼、解析结论与标准答案冲突、配图文件缺失、解析 `[图]` 占位符。
2. `backend/app/db/seed.py`（启动种子导入与 `import_questions`）：绕过规范化与结构质检。
3. `scripts/merge_bank.py`（合批到 `knowledge/questions_bank.jsonl`）：仅做 7 个基础字段存在性检查。
4. `backend/scripts/xt_zhenti_apply.py`（真题仓库批量导入）：直写 `INSERT INTO questions`（`disabled=0, tag3=NULL, quality_score=NULL`），完全绕过门禁与 `_enrich_new_question`。
5. 存量审计脚本 `backend/scripts/audit_and_clean_qbank.py` 曾独立维护一份规则副本，管理台 `governance_scan()` 也看不到 `[图]` 占位符与多图疑似缺失指标。

### 2. 目标架构（Single Source of Truth）
1. **新建共享核心引擎 `backend/app/services/qbank_integrity.py`**（纯函数、无 DB 依赖、前后端入库/治理/CLI 统一调用）：
   - **Stage 1：确定性规范化 `normalize_question(item: dict) -> tuple[dict, list[str]]`**
     - 清理抓取源统计前缀/广告句与冗余汉字间空格（复用 `quality.sanitize_explanation` / `normalize_cjk_spaces`）。
     - 逻辑填空单空格缺横线自动补齐 `________`（仅当无 `_`/`（`/`(`、属 `yanyu/逻辑填空` 或含画/划横线提问、且空格数与选项词数精确匹配时执行，杜绝误改）。
     - 无关阅读文章前缀剥离（跨全部非 `ziliao` 模块通用，基于后段主导度 + 前缀重合密度阈值）。
     - 逻辑翻译解析中的 `[图]` 无损还原为 `→` / `¬`。
     - **全五模块对称纠偏**（`changshi ↔ panduan ↔ shuliang ↔ ziliao ↔ yanyu`）：覆盖 `ziliao` 中的法律/政治/逻辑/数量、`yanyu` 中的逻辑/法律以及 `changshi` 中的非常识题；仅在题干与解析一致时归正 `module/submodule` 并清空错配 `tag3`，不一致直接判 `R16_splice_mismatch`。
   - **Stage 2：结构与内容门禁 `inspect_question(item: dict, *, qimg_dir: str | None = None) -> dict`**
     - **Hard Reject（新入库拒收 / 存量下架）**：
       - `R14_missing_pct`：题干/材料缺失关键增长率/百分比数值（排除定性概述句误判）。
       - `R15_missing_material`：资料分析（及错分数量的资料题）缺失统计图表或文字材料正文，或声明的 `image`/`option_imgs` 在 `qimg_dir` 下不存在。
       - `R16_splice_mismatch`：题干与解析错拼自两道无关题目。
       - `R17_structural_broken`：模块非法、空题干、答案缺失/越界、选项重复/缺失、解析结论与标准答案冲突（`quality.answer_letter_conflict`）。
     - **Soft Flags（新入库转 `disabled=2` 待审 / 存量打标统计，不盲目腰斩题库）**：
       - `R18_expl_placeholder_tu`：还原逻辑箭头后解析仍含 `[图]` 公式占位符（新入库默认进待审 `disabled=2`，存量保留并由后台治理大盘追踪，便于后续批量 AI 重写）。
       - `R19_multi_chart_suspect`：单图资料题但解析引用 `图2/表2/第二张表`（标出供视觉复核）。
2. **全入口统一收口**：
   - `backend/app/services/content_gate.py`：`gate_questions()` 集成 `qbank_integrity.normalize_question` + `inspect_question`（兼容既有 `R8–R13` 全部单测，新增 `R14–R19` 拒收/软标规则与归一化回执）。
   - `backend/app/db/seed.py`：`import_questions()` 接入统一规范化 + `R18` 待审隔离 + `_enrich_new_question`；`_seed_questions_file` 接入 `normalize_question` 与结构检查。
   - `scripts/merge_bank.py`：引入 `qbank_integrity`，在合并入 `questions_bank.jsonl` 之前执行规范化与 `R14–R17` 拦截。
   - `backend/scripts/xt_zhenti_apply.py`：写入前强制经由 `qbank_integrity.normalize_question` + `inspect_question` + `db._enrich_new_question`，不再裸插 `disabled=0, tag3=NULL`。
   - `backend/app/db/admin.py`：`governance_scan()` 新增 `integrity_summary`（实时统计 `expl_placeholder_tu`、`multi_chart_suspect`、`missing_pct`、`missing_material`、`cross_module_mismatch`、`missing_fill_blanks`）。
   - `backend/scripts/audit_and_clean_qbank.py`：重构为调用 `app.services.qbank_integrity` 的薄 CLI，支持五模块全量扫描、逻辑填空补横线与安全回滚备份表。
3. **生产库收口清洗**：
   - 热备后再跑升级版全五模块清洗：归正 `ziliao`/`yanyu` 残留跨模块题（~250 道）+ 安全补齐 `yanyu/逻辑填空` 缺失横线（~4,900 道，自动规避 `UNIQUE(question)` 冲突）。

---

## 项目二：全站每日 / 每周学习排行榜（含用时统计）

### 1. 产品口径与防刷设计
- **统计周期（东八区 CST）**：
  - `day`：今日 `00:00:00` 至今（`今日 MM-DD`）
  - `week`：本周一 `00:00:00` 至今（`本周 MM-DD ~ MM-DD`）
- **数据口径**：合并 `answer_log`（刷题 + 模考）与 `review_log`（错题复习），统一过滤 `COALESCE(probe, 0) = 0 AND uid NOT LIKE 'test-%'`。
- **防挂机/防刷口径**：
  - 单题有效用时钳制在 `[0, 300]` 秒（单题最多计 5 分钟），防止挂着网页不动刷榜。
  - **三大榜单维度**：
    1. `count`（**刷题榜**，默认）：按总作答数（刷题 + 复习）降序，同题量按答对数、有效用时破平。
    2. `time`（**用时榜**）：按有效学习总时长（秒）降序，同用时按总作答数破平。
    3. `accuracy`（**正确率榜**）：设最低门槛（今日 `>= 10` 题、本周 `>= 30` 题），按正确率降序、题量降序、平均单题用时升序。
- **隐私展示**：统一走 `db.display_alias(uid, nickname)`，登录用户显示昵称，未设昵称/游客显示匿名代号（`考友xxxx`），绝不暴露邮箱或真实 `uid`。

### 2. 后端设计
- **新建 `backend/app/db/leaderboard.py`**（由 `app/db/__init__.py` 重导出）：
  - `cn_week_start(now)`：东八区本周一零点时间戳。
  - `study_leaderboard(period='week', metric='count', uid=None, limit=30)`：
    - 返回 `period`, `metric`, `range_label`, `min_n_for_acc`, `participants`, `summary`（全站总题量、总时长、人均题量、人均用时、全站平均正确率、平均单题用时）, `me`（我的名次、超越百分比、刷题/复习数、正确率、学习时长、平均每题用时、距离上一名差距）, `items`（Top N）。
  - 60 秒内存快照缓存（按 `period` 缓存原始聚合表，再按 `metric` / `uid` 毫秒级排序切片，避免高峰重复全扫）；补齐 `answer_log(created_at, probe)` 与 `review_log(created_at, probe)` 索引。
- **路由 `backend/app/api/study.py`**：
  - `GET /api/leaderboard?period=day|week&metric=count|time|accuracy&uid=&limit=30`。

### 3. 前端设计
- **纯逻辑模块 `frontend-uni/src/stats/leaderboard.js`**（Vitest 单测全覆盖）：
  - `formatStudyDuration(secs)`、`formatAvgSecs(secs)`、`leaderboardGapText(me, items, metric)`、`leaderboardPreviewSummary(data)`。
- **统计页入口（[stats.vue](file:///d:/yotal/Documents/Projects/daan/frontend-uni/src/pages/stats/stats.vue)）**：
  - 右侧栏新增「学习排行榜」预览入口卡（展示本周我的排名、超越比例、学习用时与前三名简览，独立异步加载，不改动 `loadReco` 并发契约），点击进入完整榜页；0 数据解锁态也提供直达入口查看社区排行。
- **完整排行榜页 `frontend-uni/src/pkgA/stats/leaderboard.vue`**（注册至 `pages.json` 与 `back-label.js`）：
  - 顶部周期切换（今日榜 / 本周榜）+ 维度切换（刷题榜 / 用时榜 / 正确率榜）。
  - 个人战绩 + 全站竞争概览区（我的排名/超越%/总题量/总用时/单题均速/冲榜差距 + 全站人均题量与人均用时）。
  - 前三名领奖台 + 完整榜单列表（标红/高亮当前用户行，每行展示名次、昵称、题量、正确率、学习时长与单题均速）。
  - 严格遵守全站 Design Tokens（无硬编码色值、字号 `>= 12px`、热区 `>= 40px`、暗黑模式与 PC 双栏自适应）。

---

## 执行与验收门禁
1. 每个模块先写失败单测（TDD Red → Green），零回归。
2. 线上库二次收口清洗前独立热备 + `--dry-run` 抽检确认零误杀再 `--apply`。
3. 全量验证：`backend pytest` + `ruff`、`frontend vitest` + `npm run lint` + `npm run build:h5` + `kg-spec`。
4. 推送并部署后端容器 + Cloudflare Pages + 边缘缓存清理 + 线上新接口与页面实测验证。
