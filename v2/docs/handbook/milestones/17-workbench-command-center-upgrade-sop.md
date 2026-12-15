# 17 · 第七阶段施工 SOP：今日工作台单页总控台重构与全站联动（包 `W0–W4` → `v2.8-workbench-cockpit`）

> **文档角色**：第七阶段「今日工作台（`/?view=workspace`）」单页总控台重构施工与验收 SOP（已获用户拍板：收敛单页 + 手风琴折叠 + 右侧抽屉 + 个人自选池 + 全站 6 方向整体打包，暂不做盘后日记）。  
> **建立日期**：2026-12-16（基于 `v2.7-quant-ai` 源码、`qdc_market.sqlite` 9 域实表、`quant_lake/` 8 风格缓存与前端 `components/ui/` 原语实盘核验）  
> **实时进度与逐包验收流水**：施工完成后仅记入 [05-status-and-gaps.md](../05-status-and-gaps.md) 与 [closeout-ledger.md](closeout-ledger.md)，本 SOP 不堆叠日期流水。

---

## 一、核心目标与拍板边界

将 `/?view=workspace` 从 `v2.3` 时代的“单域静态简报 + 三重影二级导航”彻底升级为 **Serendipity V2 全站单页投研总控台（Command Center）**：

1. **单页收敛与渐进披露**：取消工作台顶部重复的 `今日总览 / 市场状态 / 领域观察` 二级 Tab（`sectionOptions.workspace = []`，同时兼容旧 URL `?view=workspace&section=market|domain`），首屏坚持 **30 秒全局态势 + 全站待办总闸**，深度明细全部收进全新 **可访问平滑手风琴（`Accordion`）** 与 **右侧深读抽屉（`SlideOverDrawer`）**。
2. **全站数据与双翼联通（零重复造轮子）**：
   - 激活已在 `qdc_market.sqlite` 落库但长期隐身的 **9 大核心宽基指数（`index_daily`）** 与 **隔夜海外宏观/大宗期货（`overseas_market_daily`）**；
   - 单向只读联通量化工作坊（`quant_lake/` **Lite-Barra 8 风格风口**、Q6E **因果前向滤波 HMM 双状态印证**、Tab 6 **活跃盘后模拟盘快览**），严守 [ADR-05](../04-decisions-and-glossary.md) 与 [ADR-16](../04-decisions-and-glossary.md)，绝不污染主观评分、绝不把重型回测或自动下单塞入工作台；
   - 聚合全站 5 项每日盘后只读待办脉冲（QDC 水位 / 新闻收件箱 / 研究待结算 / 模拟盘待记账 / 单 Agent 待审批与未结项），一键直达对应模块。
3. **以我为中心的个人资产视图**：新增轻量可分组 **个人自选跟踪池（Watchlist）**（`user_watchlist_item_v1`），自动富集 QDC 5 域 `stock_fact_rule_v3`、1D/5D 涨跌、主力资金与冻结新闻命中角标，并支持跨领域全景横向对比。
4. **明确不做的范围（严格控边）**：不做个人盘后日记文本录入；不开启任何后台自动调度（`scheduler_runtime_v2.enabled=False`）；不在页面加载时自动触发任何付费 LLM（`llm_calls=0`）；不写入 `D:/个人知识库`（Obsidian 完整日报严格纯前端剪贴板，遵循 [ADR-10](../04-decisions-and-glossary.md)）。

---

## 二、不可触碰的工程红线与授权关口

1. **只读源与双库隔离**：`D:\数据\QDCData`、`data/serendipity_v2.db` 与 `qdc_market.sqlite` 全程只读（`?mode=ro` + `PRAGMA query_only=ON`）；`qdc_market.sqlite` 保持 0 写入、0 新增表；所有单测与浏览器写验收必须在 `_tmp/<tag>/` 隔离副本执行并在提交前删净。
2. **Schema 与路由纪律**：仅在 `v2/db/schema_app_core.sql` 新增 1 张轻量核心表 `user_watchlist_item_v1`（核心表 `83 -> 84`），永不执行 `DROP TABLE`；全站活跃路由净增 `7` 条（`299 -> 306`）；封存多 Agent 默认保持 `0` 导入 `0` 挂载。
3. **时间、缺失与因果铁律**：严禁使用 `datetime.utcnow()`（必须 `datetime.now(timezone.utc)`）；海外宏观严格标示各自来源观测日 `trade_day` 且不计入 A 股评分（ADR-01）；东财板块轮动严守 ADR-02（`expected_member_count=NULL, member_ranking_ready=False`）；因果 HMM 仅用前向滤波 `P(S_t | x_{1:t})` 并附带 ADR-19 短样本徽标；任何缺失字段保持 `null` 不填 0。
4. **前端体积、渲染与无障碍红线**：`api/client.ts` 与 `styles.css` 保持薄出口；新增 `api/workspace.ts` 与工作台组件 **`0` 处 `: any`**；图表全量使用纯 SVG（页面 **`0 <canvas>`**）；主包 `index-*.js < 500 KB`；完整适配 `dark`/`light` 双主题与 `prefers-reduced-motion`。
5. **不碰研究 `.venv`、不改写黄金标签、不读 `.env` 密钥**；不引入新 Python 依赖或重型前端库（`Accordion` 直接复用既有 `motion/react` + `lucide-react` 实现）。
6. **正式库关口 WG1**：仅在包 `W4` 全部隔离单测与双主题浏览器总验收通过后，对正式 `D:\数据\SerendipityDATAbase\serendipity_app.sqlite` 执行幂等 `CREATE TABLE IF NOT EXISTS user_watchlist_item_v1 (...)`，并只读核验新增表 `0` 行零污染与 `PRAGMA quick_check = ok`。

---

## 三、分包施工蓝图（5 个原子包：`W0–W4`）

### 包 `W0` · 工作台总控后端服务、市场脉搏查询与自选池 API
- **目标**：建立全站只读聚合总控层与轻量个人自选池持久化接口，全部只读接口满足 `llm_calls=0`、`writes_performed=False`。
- **关键改动**：
  1. **Schema（`v2/db/schema_app_core.sql`）**：新增核心表 `user_watchlist_item_v1`（`item_id TEXT PRIMARY KEY`, `group_name TEXT NOT NULL DEFAULT '核心关注'`, `stock_code TEXT NOT NULL`, `stock_name TEXT`, `note TEXT NOT NULL DEFAULT ''`, `pinned INTEGER NOT NULL DEFAULT 0`, `sort_order INTEGER NOT NULL DEFAULT 0`, `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL`, `UNIQUE(group_name, stock_code)`）及索引 `idx_user_watchlist_group_sort`。
  2. **QDC 只读市场脉搏（`v2/backend/app/platform_data/queries/market_pulse.py`）**：
     - 读取 `index_daily` 9 大核心宽基（`000001.XSHG` 上证指数、`399001.XSHE` 深证成指、`399006.XSHE` 创业板指、`000300.XSHG` 沪深300、`000905.XSHG` 中证500、`000852.XSHG` 中证1000、`000688.XSHG` 科创50、`000016.XSHG` 上证50、`000510.XSHG` 中证A500）的当日涨跌、5D 涨跌、收盘价与近 10 日迷你收盘序列，计算 **大小盘剪刀差**（`000300.XSHG - 000852.XSHG` 1D/5D）与 **大盘价值 vs 科创成长剪刀差**（`000016.XSHG - 000688.XSHG` 1D/5D）；
     - 读取 `overseas_market_daily` 最新观测值与单日涨跌：外盘股指（`global_index`: `GSPC/IXIC/DJI/HSI/N225/GDAXI`）与核心商品期货（`us_futures`: `GC/CL/BZ/HG/NG`），逐项带各自 `trade_day` 与 `source_calendar="source_observed"`、`formal_score_impact=False` 声明。
  3. **总控台聚合服务（`v2/backend/app/workspace/cockpit_service.py`）**：
     - `get_command_strip()`：5 项只读待办脉冲——① QDC 数据水位（对比 `qdc_market.sqlite` `stock_daily` 水位与 `D:\数据\QDCData` 最新分区元数据，纯轻量元数据探测 `<50ms`、缺目录优雅降级）；② 新闻收件箱近 7 日未轻导航条数；③ 研究跟踪已到期未结算篮子数；④ 量化模拟盘活跃数与当日待推进 EOD 记账数；⑤ 单 Agent 实验室 `awaiting_approval` 与未结项（`closed=false`）会话数（纯只读元数据查询，绝不拉起 `.venv` 子进程）；
     - `get_cross_domain_pulse(trade_date)`：枚举全部已建领域，聚合各自当前有效 `config_hash` 下的头部题材分、升温/降温题材数、优先动作数、近 7 日冻结文本引用数；
     - `get_quant_pulse(trade_date)`：独立容错只读聚合——① 从 `quant_lake/factors/style_*/v1.parquet` + `pit_panels/*.parquet` 计算当日 & 近 5 日 Lite-Barra 8 风格 Top-Bottom 分位强弱（带进程内 mtime 缓存，缺湖时优雅返回 `status="unavailable"`）；② 复用 `regime_hmm.py` 提供缓存版因果前向滤波 HMM 最新隐状态概率与 `sample_adequacy` 徽标；③ 聚合活跃 `quant_paper_portfolio_v1` 的最新净值、当日收益/超额、最大回撤、是否待记账与最新建议调仓单笔数。
  4. **个人自选池服务（`v2/backend/app/workspace/watchlist_service.py`）**：
     - 实现分组列表、添加/更新（幂等按 `(group_name, stock_code)` upsert）、置顶/备注更新与删除；
     - 读时实时只读富集：`qdc_market.sqlite` 最新收盘/1D/5D 涨跌/当日主力资金净流入、`stock_fact_rule_v3` 总分与评级（单标容错，缺失为 `null`）、近 7 日冻结新闻命中次数与最新标题。
  5. **路由挂载（`v2/backend/app/api/workspace_cockpit.py` + `app/main.py`）**：挂载 `/api/v2/workspace` 下 7 条路由：
     - `GET /api/v2/workspace/command-strip`
     - `GET /api/v2/workspace/market-pulse`
     - `GET /api/v2/workspace/cross-domain-pulse`
     - `GET /api/v2/workspace/quant-pulse`
     - `GET /api/v2/workspace/watchlist`
     - `POST /api/v2/workspace/watchlist`
     - `DELETE /api/v2/workspace/watchlist/{item_id}`
- **验收标准**：新增 `v2/backend/tests/test_workspace_cockpit.py`（`@pytest.mark.core`）全部通过；全站活跃路由精确 `306` 条；`pytest -m core` 全绿；`0` 处 `datetime.utcnow()`；`llm_calls=0`。

---

### 包 `W1` · 通用 `Accordion` UI 原语、单页导航收敛与 `api/workspace.ts`
- **目标**：打造高质量、双主题、无障碍的手风琴原语并完成工作台单页收敛骨架，彻底消除二级 Tab 重影与无用旧组件引用。
- **关键改动**：
  1. **通用组件 `v2/frontend/src/components/ui/Accordion.tsx`**（并在 `components/ui/index.ts` 导出）：
     - 参考 BoardUI 手风琴交互体验，提供 `<Accordion>` 与 `<AccordionItem>`；
     - 支持 `type="multiple" | "single"`、受控/非受控、`persistKey`（折叠偏好自动写入 `localStorage`）、`icon` / `title` / `subtitle` / `badge` / `headerActions` 插槽、`motion/react` 平滑展开/收起（遵守 `prefers-reduced-motion`）、完整 `aria-expanded` / `aria-controls` / 键盘支持与 `dark`/`light` 双主题视觉层次。
  2. **导航与 URL 向后兼容（`v2/frontend/src/features/shell/navigation.tsx`）**：
     - 将 `sectionOptions.workspace = []`（去掉顶部重复的「今日总览 / 市场状态 / 领域观察」二级导航条）；
     - 保留对旧深链 `?view=workspace&section=market`（自动展开盘面/环境手风琴）与 `?view=workspace&section=domain`（自动展开跨领域手风琴）的兼容处理。
  3. **强类型前端 API 与状态 Hook**：
     - 新增 `v2/frontend/src/api/workspace.ts`（严格 TypeScript 类型，0 `: any`），封装全部 7 个 `/api/v2/workspace/*` 接口并在 `api/client.ts` 薄重导出；
     - 新增 `v2/frontend/src/features/workspace/useWorkspaceCockpitState.ts` 并行轻量拉取总控台数据（按 `tradeDate` 与 `selectedDomain` 响应刷新，各子块独立 loading/error 互不阻塞）。
  4. **清理遗产引用**：从 `v2/frontend/src/features/workspace/DailyBriefView.tsx` 移除未使用的旧 `NewsPolicyPanel` 透传；清理 `WorkspacePage.tsx` 重复分支，升级为单页总控容器。
- **验收标准**：`npm run build`（`tsc -b && vite build`）零错；新增代码 `0` 处 `: any`；工作台顶部二级导航重影彻底消除且旧 URL 参数无报错。

---

### 包 `W2` · 首屏 30 秒总控驾驶舱（指挥条 + 宽基/8 风格/双状态 + 自选池 & 模拟盘快览）
- **目标**：重塑工作台首屏 3 层黄金布局，让用户每天盘后 30 秒掌握全站待办、A 股全市场全景、个人自选异动与量化模拟盘动态。
- **关键改动**：
  1. **Layer 1 · `CommandStripBar.tsx`（全站每日指挥条）**：
     - 5 枚紧凑交互胶囊（QDC 水位 / 新闻待导航 / 研究待结算 / 模拟盘待记账 / 实验室待审批与未结项），带状态指示灯与数字计数，点击直接切换至对应视图/工具（`admin` / `news` / `research` / `quant` / `research-lab`）。
  2. **Layer 2 · 全市场 30 秒态势 Bento + `MarketIndicesAndStylesBar.tsx`**：
     - 保留现有 3 核心卡（情绪温度计 + 涨跌宽度分布 + 元口径成交额/QDC 水位）及防回弹快捷日期切换栏；
     - 在 `SentimentGaugeCard.tsx` 内嵌只读 **因果 HMM 双状态印证徽章**（展示 `risk_on_bull / choppy_neutral / risk_off_bear` 概率、与规则分共振/背离提示及 ADR-19 短样本标识）；
     - 新增 `MarketIndicesAndStylesBar.tsx`：左侧展示核心宽基当日涨跌 + 10 日纯 SVG 迷你折线 + 大小盘/价值成长剪刀差胶囊；右侧展示 Lite-Barra 8 风格当日/5 日切换双向 SVG 强弱条（`0 <canvas>`）。
  3. **Layer 3 · Top 5 新闻溯源 + 双翼快览并排区**：
     - 保留精简版 `DailyBriefTextEvidence`（Top 5 去重 Citations 胶囊 + 右侧完整抽屉按钮）；
     - 新增 `PersonalWatchlistCard.tsx`（左侧 7 列）：支持分组 Tab 切换、调用 `/api/v2/stocks/search` 联想添加自选股、增删/置顶/编辑简短备注；每行展示当日涨跌、5D 涨跌、`stock_fact_rule_v3` 分数、主力资金净流入与冻结新闻命中角标；提供一键跳个股 K 线、一键把当前分组送入「题材快检」或通过研究动作总线发往单 Agent/Obsidian；
     - 新增 `QuantPaperPulseCard.tsx`（右侧 5 列）：只读展示活跃模拟盘累计净值、当日收益/超额、待推进记账标记与次日建议调仓单笔数，点击直达 `/?view=quant` Tab 6。
- **验收标准**：`npm run build` 零错；主包 `< 500 KB`；首屏全部组件纯 SVG（`0 <canvas>`）；暗/亮双主题对比度清晰，无横向滚动条溢出。

---

### 包 `W3` · 下半区 5 手风琴深度折叠矩阵 + 右侧快查抽屉 + Obsidian 完整日报卡片
- **目标**：用 `Accordion` + `SlideOverDrawer` 承载所有深度信息，消灭旧下层 4 个二级 Tab 与简陋静态板块表，补齐纯前端剪贴板 Obsidian 完整日报。
- **关键改动**：
  1. **下半区 5 手风琴矩阵（`WorkspaceDeepAccordions.tsx`，折叠态 `localStorage` 记忆）**：
     - **手风琴 1（默认展开）：`跨领域全景脉搏 & 当前领域核心信号`**——顶部横向对比全部已建领域卡片（点击直接切换当前聚焦领域），下方紧凑呈现今日变化 5 格、核心主线题材、产业链机会、优先动作与风险/研究事件；
     - **手风琴 2（默认折叠）：`东财主线板块多周期轮动（4 切片）`**——彻底替换原静态 HTML 表格，直接消费 `GET /api/v2/market-discovery/qdc-sector-rotation`，提供「今日领涨 / 5D 主线 / 主力净流入 / 今日退潮」4 切片 Top 8 + Top 3 领涨股，支持行内一键跳市场发现、一键生成反向候选或导入题材快检，显式保留 ADR-02 分母声明；
     - **手风琴 3（默认折叠）：`隔夜海外宏观与大宗商品脉搏`**——展示 `overseas_market_daily` 外盘股指与核心期货行情，逐项显示来源观测日 `trade_day` 与「来源日历 · 不计入 A 股正式评分」声明；
     - **手风琴 4（默认折叠）：`五维环境拆解、历史复盘与公共快照`**——收纳 `MarketEnvironmentPanel`、`MarketSnapshotPanel`（精简工程调试按钮至内部折叠）、`FactEvidencePanel`、T+N 历史复盘提示、核心题材复盘上下文与相似案例观察；
     - **手风琴 5（默认折叠）：`今日判断依据与 AI 辅助短评`**——收纳规则判断依据、证据溯源、研究篮子预览/创建，以及受控手动触发的「AI 辅助短评」。
  2. **右侧深读抽屉体系（`SlideOverDrawer`）**：
     - 保留并联动「全部新闻与宏观共享影响抽屉」；
     - 新增轻量「快查抽屉」：在自选股/轮动板块/优先动作行点击“快览”即可在右侧抽屉查看核心事实、新闻命中与 `<ResearchActionBar />` 快捷操作，无需频繁跳离工作台。
  3. **升级 Obsidian 完整日报卡片（`v2/frontend/src/utils/obsidianCard.ts`）**：
     - 新增纯前端格式化函数 `buildDailyWorkbenchObsidianMarkdown(...)` 并在工作台顶部动作栏提供 **「复制今日盘后完整日报（Obsidian）」** 按钮：汇总交易日 + 市场宽度/宽基/大小盘剪刀差/8 风格/因果 HMM 双状态 + 东财领涨 Top 5 + 跨领域主线 + Top 5 冻结新闻引用 + 个人自选异动 + 活跃模拟盘快览（不含盘后日记），纯剪贴板复制、零磁盘写入（ADR-10）。
- **验收标准**：`npm run build` 零错；所有 5 个手风琴在暗/亮双主题下平滑展开与折叠记忆正常；Obsidian 复制按钮输出完整 Markdown 且 `D:/个人知识库` 0 触碰。

---

### 包 `W4` · 全量回归、隔离双主题浏览器总验收、WG1 正式建表与打标 `v2.8-workbench-cockpit`
- **目标**：全栈四级证据验收、正式库幂等补齐轻量自选表、全手册同步与里程碑打标。
- **验收步骤**：
  1. **后端全量核心回归**：在 `v2/backend` 独跑 `C:\veighna_studio\python.exe -m pytest -m core -q --basetemp ../../_tmp/pytest-w4` 并删净 `_tmp/pytest-w4`（要求全绿、0 `datetime.utcnow()`、活跃路由 `306`、封存多 Agent `0` 导入）。
  2. **前端构建审计**：`v2/frontend` 执行 `npm run build` 零错、主包 `index-*.js < 500 KB`、新增及修改文件 `0` 处 `: any`、`0 <canvas>`。
  3. **隔离双库 × 双主题浏览器总验收**：在 `_tmp/workbench-w4/` 复制双库与只读挂接 `quant_lake`，起隔离端口（如 `18760` / `15210`，禁用任何外部行情与付费 LLM）进行真浏览器端到端核验：
     - 确认工作台已收敛为单页（0 二级导航重影），旧 URL `?view=workspace&section=market` 兼容自动展开对应手风琴；
     - 核验指挥条 5 枚胶囊、情绪温度计 + 因果 HMM 双印证、9 宽基 + 8 风格 SVG 条、个人自选池完整 CRUD（添加 → 置顶/备注 → 刷新持久化 → 删除）、量化模拟盘快览；
     - 核验 5 个手风琴逐一展开/收起及刷新记忆（含东财 4 切片轮动、隔夜海外宏观、跨领域切换）、右侧抽屉滑出、Obsidian 完整日报纯剪贴板复制；
     - `dark` 与 `light` 双主题均满足 `0` 控制台报错、`0` HTTP >= 400、`0 <canvas>`、`llm_calls=0`、`0` 写盘 `D:/个人知识库`；验收结束关停隔离进程并删净 `_tmp/workbench-w4/`。
  4. **关口 WG1（正式库幂等补表与只读核验）**：仅对正式 `D:\数据\SerendipityDATAbase\serendipity_app.sqlite` 执行幂等 `CREATE TABLE IF NOT EXISTS user_watchlist_item_v1`（及索引），只读核验 `serendipity_app.sqlite`（`165` 表含 `sqlite_sequence`，`user_watchlist_item_v1` 为 `0` 行零污染，`quick_check=ok`）、`qdc_market.sqlite`（`21` 表零变更、`quick_check=ok`）与 `data/serendipity_v2.db` 零改动。
  5. **全手册同步与打标**：按 `serendipity-handbook-sync` 同步 `00/01/02/05/06/modules/01-market-tracking.md/milestones/closeout-ledger.md` 与 `AGENTS.md`（更新黄金标签列表），验证全套 29 份手册内链 `broken=0, abs_file=0`，原子提交并在 `main` 打附注里程碑标签 **`v2.8-workbench-cockpit`**。

---

## 四、建议 `/goal` 两阶段切分

| 阶段 | 包含分包 | 核心交付物 | 预计验收闭环 |
| :--- | :--- | :--- | :--- |
| **第一程** | **`W0` + `W1`** | `user_watchlist_item_v1` + 7 条 `/api/v2/workspace/*` 总控与自选后端接口 + `test_workspace_cockpit.py` + 通用 `Accordion` 原语 + 工作台单页导航收敛与 `api/workspace.ts` | `pytest -m core` 全绿 + `306` 路由核验 + `npm run build` 零错 |
| **第二程** | **`W2` + `W3` + `W4`** | 首屏指挥条/宽基/8 风格/HMM 双印证/自选池/模拟盘快览 + 下半区 5 手风琴矩阵 + 右侧快查抽屉 + Obsidian 完整日报卡片 + 隔离双主题浏览器总验收 + WG1 正式幂等建表 + 手册同步并打标 **`v2.8-workbench-cockpit`** | 全量回归 + 双主题真浏览器验收 + 三库只读核验 + `29` 份手册 `broken=0` + 打标 |
