# 全站界面减负清理 & `04 个股验证 · 投资检验` 升级施工 SOP

- **文档版本**：v1.0（2026-12-30）
- **基线提交**：`main @ a5c6da3`（活跃 `/api/v2` 路由 `396`、`sealed=0`、核心表 `89`、核心单测 `339`、`index-*.js = 419.34 kB`）
- **核心目标**：
  1. **Wave 1（全站界面减负大扫除，包 `UD1`–`UD2`）**：系统性移除 `01 / 02 / 03 / 04 / 07` 中的历史遗留卡片、重复评分块、旧兼容入口与噪音展示，让每个一级工作区定位清晰、首屏更轻更快。
  2. **Wave 2（`04 个股验证 · 投资检验` 升级，包 `SV1`–`SV3`）**：将原「题材快检」正式升级更名为 **「投资检验」**，与 `05 量化工作坊`（全市场系统化因子策略）彻底区隔，围绕主观个股投资打造清晰双子模式——**① 主观组合情景验算**（自定义/市值/等权仓位 + 一键导入自选池/假设账本/主题龙头 + 单票收益贡献与回撤拆解）与 **② 假设账本兑现复盘**（自动统计历史个股假设 `T+5 / T+20 / T+60` 胜率、平均盈亏、跑赢基准比例与错题明细），并清理晦涩底层工程诊断条。

---

## 1. 强制红线与不变量

1. **零数据库结构变更**：严禁修改 `v2/db/schema_app_core.sql` 与 `schema_legacy_compat.sql`（核心表严格维持 `89`）；`backtest_position_v2`、`user_watchlist_item_v1`、`research_event_v2`、`research_basket_v2`、`research_basket_return_v2` 现有列已完全满足需求。
2. **数据只读与零费用**：
   - 新增接口 `GET /api/v2/backtests/hypothesis-review` 必须严格 `writes_performed=False`、`llm_calls=0`、`datetime.now(timezone.utc)`；
   - 严禁写入 D 盘正式双库（`D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite`）、`D:\数据\QDCData`、`market_cockpit.sqlite` 与 `quant_lake/`；严禁读取或打印 `.env`。
3. **路由精确变动与向后兼容**：
   - Wave 1 路由数严格守恒 **`396`**（`sealed=0`）；
   - Wave 2 仅在 `v2/backend/app/api/backtests.py` 新增 **1 条只读路由** `GET /api/v2/backtests/hypothesis-review`，全站活跃 `/api/v2` 路由 **`396 -> 397`**（`sealed=0`）；
   - `POST /api/v2/backtests/static` 与 `POST /api/v2/backtests/resolve-basket` 新增字段均为可选且带安全默认值，既有调用与历史回测记录 100% 向后兼容；
   - `05 量化工作坊`（第 7 项）本次**完全不动**；已封存多 Agent 资产（ADR-15）**严禁删改**。
4. **ADR 纪律**：
   - ADR-01（三时间分离，按真实交易日序列结算前向收益，无前视泄露）；
   - ADR-02（停牌/缺数/未满 `T+20/T+60` 交易日严格返回 `None` 与 `pending`，绝不补 0 充数）；
   - ADR-05（不修改主观研究总分）。
5. **前端硬指标**：
   - 零新增 npm 依赖、`npx tsc -b` 零错、`npm run build` 零错、**`index-*.js < 500 KB`**、修改与新增文件 **`0 ': any'`**；
   - 新图表统一采用 ECharts `renderer: 'svg'`（`0 <canvas>`）并包裹 `<ProChartFrame />`，完整支持 `dark / light` 双主题与 `prefers-reduced-motion`。
6. **Windows PowerShell 5.1 与 Git 纪律**：
   - 全部命令使用 `;` 与 `$LASTEXITCODE`（禁用 `&&`/`||`）；`pytest` 临时目录放 `_tmp/pytest-<tag>` 并在提交前删净；
   - 严禁 `git add -A`，必须按显式文件路径原子提交；严禁触碰工作区既有未跟踪/外部改动文件与 15 个黄金标签。

---

## 2. 分波分包施工蓝图

### Wave 1：全站界面减负大扫除（纯前端，包 `UD1`–`UD2`）

#### 包 `UD1`：`02 产业图谱` + `04 个股验证` + `07 系统管理` 冗余切除
1. **`02 产业图谱`**（[DomainPage.tsx](file:///c:/Users/hexi/Desktop/VScode/Serendipity/v2/frontend/src/features/domain/DomainPage.tsx)、[DomainResearchView.tsx](file:///c:/Users/hexi/Desktop/VScode/Serendipity/v2/frontend/src/features/domains/DomainResearchView.tsx)）：
   - 删除底部手风琴中 `id="fact-coverage"` 的「关联个股事实覆盖与市场源覆盖」折叠项（移除其中读取废弃旧事实表的 `<FactEvidencePanel title="市场源事实覆盖" />` 与旧覆盖率摘要）；
   - 同步清理 `DomainPageProps` 与 `DomainResearchView` 中不再使用的 `FactEvidencePanel` 传参与导入。
2. **`04 个股验证`**（[StockPanel.tsx](file:///c:/Users/hexi/Desktop/VScode/Serendipity/v2/frontend/src/features/research/StockPanel.tsx)）：
   - 移除 `!qdcDomains` 兜底渲染的旧 `<FactEvidencePanel />`；
   - 移除底部 `id="legacy-rules-reference"` 的「历史规则兼容参考」折叠块（含 3 套重复旧评分卡：「事实融合评分因子明细」「评分解释（保存证据链）」「研究适配分（L4 兼容规则）」），并清理对应的死导入（保持 `section === 'signals'` 交易可执行性、K 线、财务深度、筹码机构、ETF 被动流、QDC 4 维情报、热词可转债与 Obsidian 卡片完好）。
3. **`07 系统管理`**（[AdminWorkspaceNav.tsx](file:///c:/Users/hexi/Desktop/VScode/Serendipity/v2/frontend/src/components/admin/AdminWorkspaceNav.tsx)、[DataSourcesPanel.tsx](file:///c:/Users/hexi/Desktop/VScode/Serendipity/v2/frontend/src/features/admin/DataSourcesPanel.tsx)、[useAdminNavigation.ts](file:///c:/Users/hexi/Desktop/VScode/Serendipity/v2/frontend/src/hooks/useAdminNavigation.ts)）：
   - 移除左侧导航的 `optionalDiagnosticItems` 整组折叠块——下线「旧证据入口（兼容）」「全市场板块（Choice）」「口径对照」「海外事实」4 个入口；
   - 保留 3 个核心运维 Tab（`operations` 运行与闭环 / `routes` 任务路由与槽位体检 / `browser` 数据只读浏览）+「前往新闻情报中心 →」外链；
   - 移除 `DataSourcesPanel.tsx` 顶部的 `<DailyWorkflowLinks />` 冗余横条及已下线 4 个 Tab 的分支渲染；在 `useAdminNavigation.ts` 中对旧 URL 参数（如 `?admin_page=evidence|sectors|crosswalk|overseas`）自动优雅回落到 `'operations'`，不报错、不白屏。
   - **保留底线**：暂不物理删除后端 API 与旧组件源码文件（避免破坏既有后端契约或测试），仅从生产导航与主界面下线。

#### 包 `UD2`：`01 今日驾驶舱` + `03 新闻情报中心` 结构减负与 Wave 1 构建验收
1. **`01 今日驾驶舱`**（[WorkspacePage.tsx](file:///c:/Users/hexi/Desktop/VScode/Serendipity/v2/frontend/src/features/workspace/WorkspacePage.tsx)、[WorkspaceDeepAccordions.tsx](file:///c:/Users/hexi/Desktop/VScode/Serendipity/v2/frontend/src/features/workspace/WorkspaceDeepAccordions.tsx)）：
   - 将首屏中间偏重的旧版单领域简报 `<BriefPanel />`（`DailyResearchBriefPanel`）移入下方 `WorkspaceDeepAccordions` 的默认折叠手风琴项（`id="domain-legacy-brief"`，标题：`单领域每日简报（按需展开）`），使 `01 今日驾驶舱` 首屏紧致聚焦「全站每日指挥条 → 股债 ERP 与核心指数 8 风格对照 → 自选池/模拟盘双翼 → 深度折叠矩阵」；
   - 顺手清理 `WorkspacePageComponents` 中未被使用的死属性（如旧 `FactEvidencePanel` 透传）。
2. **`03 新闻情报中心`**（[NewsIntelligencePage.tsx](file:///c:/Users/hexi/Desktop/VScode/Serendipity/v2/frontend/src/features/news/NewsIntelligencePage.tsx)）：
   - 顶部 `FluidTabs` 从 4 项精简为 **3 项核心业务 Tab**：`四桶收件箱 & 深读` · `未入图实体线索` · `对象影响与传导`；
   - 将 `<StandardProcessingRecords />` 移至页面底部默认折叠的 `<Accordion>` 抽屉（标题：`底层处理流水排查（开发 / 核对用）`），**仅在用户点击展开时懒加载/挂载**，既不干扰日常阅读，排查卡单时又触手可及。
3. **Wave 1 验收门禁**：
   - `cd v2/frontend; npx tsc -b; npm run build` 零错，`index-*.js < 500 KB`、`0 ': any'`；
   - 按 `UD1` / `UD2` 显式路径原子提交到 `main`。

---

### Wave 2：`04 个股验证 · 投资检验` 前后端完整升级（包 `SV1`–`SV3`）

#### 包 `SV1`（后端）：自定义权重 + 单票归因 + 三源一键导入 + 假设账本 `T+5/20/60` 复盘
1. **升级 `v2/backend/app/api/backtests.py` 与 `v2/backend/app/backtests/static_executor.py`**：
   - `StaticBacktestRequest` 新增可选字段（100% 向后兼容旧请求）：
     - `weight_mode: Literal["equal", "custom", "market_cap"] = "equal"`
     - `custom_weights: dict[str, float] | None = None`（键为 6 位或带后缀股票代码，正数自动归一化为和为 `1.0`；若 `weight_mode="market_cap"` 则只读 `qdc_market.sqlite` 建仓日最近有效流通市值按市值加权，缺失流通市值按 ADR-02 回退等权并在 `provenance` 中标注）；
   - `static_executor.py` 计算并输出**单票级归因与风险拆解**（写入 `positions` 每条记录及 `summary.stock_contributions`，零改库表结构）：
     - `weight`（实际生效初始权重）
     - `return_pct`（该票区间涨跌幅 %）
     - `contribution_pct`（对组合总收益的贡献百分点 `weight * return_pct`）
     - `stock_max_drawdown_pct`（该票在回测区间内的自身最大回撤 %，基于后复权/原始收盘序列）
     - `excess_vs_benchmark_pct`（该票相对同期基准的超额收益率 %）
     - `summary` 同步补齐 `top_contributor`（最大正贡献票）、`worst_detractor`（最大拖累票）、`positive_stock_count` / `total_stock_count`（个股胜率）与 `weight_mode`。
2. **升级 `v2/backend/app/backtests/basket_resolver.py`**：
   - `ResolveBasketRequest.source_type` 扩展为 `Literal["eastmoney_board", "domain_theme", "watchlist_group", "research_event"]`，并新增可选 `watchlist_group: str | None = None`、`research_event_id: str | None = None`；
   - **`watchlist_group`**：只读查询 `user_watchlist_item_v1`（可按分组筛选或拉取全部自选），返回 `{symbols, items: [{stock_code, stock_name, group_name, note}], suggested_entry_date}`；
   - **`research_event`**：只读查询 `research_event_v2` + `research_basket_v2`，返回该历史假设记录的 `{symbols, weights, entry_date, title, user_note, items}`，实现一键带入原建仓日与原权重复验。
3. **新增只读接口 `GET /api/v2/backtests/hypothesis-review`**（新建 `v2/backend/app/backtests/hypothesis_review.py`，在 `v2/backend/app/api/backtests.py` 注册，活跃 `/api/v2` 路由 `396 -> 397`）：
   - 严格 `writes_performed=False`、`llm_calls=0`；
   - 只读读取 `research_event_v2` + `research_basket_v2` + `qdc_market.sqlite`（经 `platform_data/query_facade.py` 只读查询个股后复权日线与基准 `000300.XSHG`）；
   - 对每条历史个股/组合假设，以 `entry_trade_date`（缺失时取 `event_time[:10]` 当日或次一交易日）为起点，严格按交易日偏移计算 **`T+5 / T+20 / T+60`** 三个窗口的：
     - `return_pct`（组合/个股区间收益率 %，未满对应交易日数按 ADR-02 返 `None` + `status="pending"`）
     - `benchmark_return_pct`（同期基准涨跌幅 %）
     - `excess_return_pct`（相对基准超额 %）
     - `max_drawdown_pct`（区间最大回撤 %）
     - `is_mistake`（错题标记：已结算最主窗口收益 `< 0` 或跑输基准 `<= -5%`）
   - 顶部输出跨假设汇总指标（按 `T+5 / T+20 / T+60` 分别聚合）：
     - `total_hypotheses`、`settled_count`、`pending_count`、`win_rate_pct`（绝对正收益占比）、`beat_benchmark_rate_pct`（跑赢基准占比）、`avg_return_pct`、`avg_excess_pct`、`payoff_ratio`（平均盈利 / 平均亏损绝对值，无亏损或无样本按 ADR-02 返 `None`）、`mistake_count`。
4. **离线核心单测与路由守卫同步**：
   - 新建 `v2/backend/tests/core/test_stock_investment_validation_sv1.py`（`@pytest.mark.core`）：覆盖等权/自定义权重/市值加权归一化与单票贡献恒等式（`sum(contribution_pct) ≈ gross_return_pct`）、单票最大回撤、`watchlist_group` 与 `research_event` 三源解析、`GET /api/v2/backtests/hypothesis-review` 的 `T+5/20/60` 结算、ADR-02 未满期 `None`、`writes_performed=False`、`llm_calls=0` 及 `397` 路由守恒；
   - 同步更新既有核心单测里的活跃路由数守卫断言（`396 -> 397`）。

#### 包 `SV2`（前端）：「题材快检」更名「投资检验」+ 双子模式重构 + 工程噪音清理
1. **导航与命名升级**（[navigation.tsx](file:///c:/Users/hexi/Desktop/VScode/Serendipity/v2/frontend/src/features/shell/navigation.tsx)）：
   - `04 个股验证` 第 4 个子 Tab 从「题材快检」正式更名为 **「投资检验」**（`PRIMARY_ZONES` 描述同步更新为 `尽调 · 对比 · 假设 · 检验`），URL `view=backtest` 100% 保持兼容。
2. **强类型 API 扩展**（`v2/frontend/src/api/backtests.ts` 或 `api/client.ts` 对应域文件，`0 ': any'`）：
   - 补齐 `weight_mode`、`custom_weights`、`stock_contributions`、`watchlist_group`、`research_event`、`HypothesisReviewData` / `fetchHypothesisReview`。
3. **双子模式 UI 重构**（`BacktestPanel.tsx`、`BacktestBasketForm.tsx`、`BacktestResultSummary.tsx`、新建 `v2/frontend/src/features/backtest/HypothesisReviewTab.tsx`）：
   - 顶部双子模式切换（`<FluidTabs />`）：
     1. **`主观组合情景验算`（默认）**：
        - **一键导入条**：支持从「自选池分组（实时读取当前分组）」「历史假设账本（连同原建仓日与权重一起带入）」「产业链主题龙头」3 种来源一键填入标的；也支持直接手输/搜索增删个股；
        - **仓位权重编辑器**：一键切换 `等权` / `流通市值加权` / `自定义权重`，自定义模式下逐票显示权重输入框 + 一键归一化 + 合计 100% 校验提示；
        - **直观结果区**：顶部 4 张核心 KPI 卡（组合总收益 vs 基准超额 / 最大回撤 / 个股胜率 / 最大功臣 vs 最大拖累）、净值对比 SVG 曲线图、**单票收益贡献水平柱状图（ECharts `renderer: 'svg'` + `<ProChartFrame />`）** 与 **单票贡献与最大回撤明细表**（点股票名直达 `04 个股尽调`）；
        - **彻底清除工程噪音**：移除顶栏的 `qdc_native_all_a`、`carry_forward_last_close` 与页面上裸露的 `benchmarkCoverage / limitFactCoverage / orderSourceProbe` 诊断卡，仅在结果区底部放 1 个默认折叠的「口径与 A 股涨跌停撮合说明」。
     2. **`假设账本兑现复盘`**：
        - 窗口切换胶囊（`T+5` / `T+20` / `T+60`）+ 筛选胶囊（`全部` / `已兑现盈利` / `跑赢基准` / `错题复盘` / `待到期`）；
        - 顶部 4 张复盘 KPI 卡（总假设数与已结算数 / 绝对胜率 / 跑赢基准比例 / 平均超额与盈亏比）；
        - 历史假设明细表：展示假设标题与笔记、建仓日、标的列表、`T+5 / T+20 / T+60` 收益率与超额（未满期按 ADR-02 优雅显示 `待满期`）、最大回撤、状态标签（`跑赢` / `跑输` / `错题` / `待满期`），每行提供 **`带入情景验算 →`**（自动切回模式①并填好标的/建仓日/权重）与 **`看个股 K 线 →`**。

#### 包 `SV3`（收官总验收 + 37 份手册同步）
1. **产线构建与静态门禁**：`cd v2/frontend; npx tsc -b; npm run build` 零错，`index-*.js < 500 KB`、`0 ': any'`、`0 <canvas>`（新增图表全量 SVG）。
2. **隔离真浏览器多视口双主题总验收**（`_tmp/ui-declutter-sv-e2e/`，隔离端口 `8778 / 5228`，测 `1920×1080 dark + light`、`1440×900 dark`）：
   - `01 今日驾驶舱`：验证首屏不再有大块单领域旧简报，下方手风琴可展开；
   - `02 产业图谱`：验证无 `fact-coverage` 折叠项，切换领域零报错不白屏；
   - `03 新闻情报中心`：验证顶部为 3 个核心 Tab，底部默认折叠「底层处理流水排查」抽屉可正常展开；
   - `04 个股验证 · 个股尽调`：验证底部无「历史规则兼容参考」3 套重复评分卡；
   - `04 个股验证 · 投资检验`：验证子 Tab 名为「投资检验」，完成「一键导入自选池分组 → 切自定义权重修改权重 → 跑情景验算 → 核验单票贡献 SVG 柱图与明细表」；切「假设账本兑现复盘」验证 2 条真实历史假设的 KPI 卡与明细表展示、点击 `带入情景验算 →` 正常联动；
   - `07 系统管理`：验证左侧仅剩 3 个核心运维 Tab + 前往新闻情报中心入口，旧诊断组彻底消失；
   - 全程门禁：`0` Console Error、`0` PageError、`0` 意外 HTTP `>= 400`、`scrollWidth <= innerWidth`、可见 SVG `width > 0`。
3. **后端全量回归**：`cd v2/backend; pytest -m core --basetemp ../../_tmp/pytest-sv-final` 全绿（原 `339` + `SV1` 新增用例），核验活跃路由 `= 397`（`sealed=0`）、核心表 `= 89`；停服并删净 `_tmp/ui-declutter-sv-e2e` 与 `_tmp/pytest-sv-final`。
4. **37 份手册同步**：按 `serendipity-handbook-sync` 静动态分离原则更新 `00-README.md`、`02-data-layer-and-apis.md`（路由 `396 -> 397`）、`05-status-and-gaps.md`、`modules/04-stock-research.md`、`modules/07-admin-and-operations.md`，核验 37 份手册内链 `broken=0`。

---

## 3. 验收与退出清单

| 维度 | 门禁指标 |
|---|---|
| 后端核心回归 | `pytest -m core` 100% 全绿（`339+` + `SV1` 新增），活跃 `/api/v2` 路由 `= 397`（`sealed=0`），核心表 `= 89` |
| 前端静态构建 | `npx tsc -b` 零错，`npm run build` 零错，`index-*.js < 500 KB`，修改/新增文件 `0 ': any'` |
| 图表与双主题 | 新增单票贡献图 ECharts `renderer: 'svg'`（`0 <canvas>`）+ `<ProChartFrame />`，适配 `dark / light` 与 `prefers-reduced-motion` |
| 隔离真浏览器验收 | `01 / 02 / 03 / 04 / 07` 全链路通过，`0` Console Error、`0` PageError、`0` 意外 HTTP `>= 400` |
| 隔离与收口 | D 盘正式双库零测试写入、`_tmp/` 临时目录删净、显式路径按包提交（`UD1` / `UD2` / `SV1` / `SV2` / `SV3`）、37 份手册 `broken=0` |
