# 模块 04 · 个股深度尽调、多标的对比、假设账本与投资检验（原题材快检）

> **前端入口**：`04 个股验证`（`/?view=stock`，6 大主战区第 4 入口，顶部 **4 Tab** 统一收口「个股尽调」↔「多股对比」↔「假设账本」↔「**投资检验**」，100% 兼容旧 `?view=research`、`?view=backtest`、`?view=stock&compare=...` 直达；支持 `<ProMarketChart />` 全 8 周期宽历史蜡烛 K 线与自选范围、日 K 双击钻取当日分时、`1–60` 日多日连续分时含 `五日` 入口/双口径 VWAP/内置不限数量多标的叠加与移动筹码峰、`StockFundamentalsDeepPanel` 估值分位带与 8–12 季财务、`PeerCompsTable`、**`StockCompareWorkbench` 通用无上限多标的自由对比工作台**、0-LLM 异常背离信号标签、`E2–E4` 三大默认展开玻璃箱面板、`R4` 结构化逻辑证伪红线与个股催化条、`R6` 一页纸研报 `TearSheetModal`，以及 **双子模式「投资检验」（主观组合情景验算 + 假设账本 `T+5/20/60` 兑现复盘）**）  
> **核对日期**：2026-12-30（完成 `R1–R6`、`C1–C6`、`V1–V8`、`M1–M4`、`CK1–CK5` 及 **`UD1` 个股页冗余切除 + `SV1–SV3`「投资检验」前后端完整升级**；`/api/v2/stocks/*` 共 **`18`** 路由、`/api/v2/backtests/*` 共 **`24`** 路由）  
> **动态进度参考**：[../05-status-and-gaps.md](../05-status-and-gaps.md)

---

## 一、模块定位与设计初衷

本模块回答投研闭环的后半段问题——**“落到具体个股客观事实与产业链暴露如何、当时的研究假设和固定篮子之后实际表现如何、一套静态规则在历史上经得起检验吗”**。

模块严格区分三种不可互换的验证手段：
1. **个股深度尽调与动作信号**：融合 QDC 5 域事实分（`stock_fact_rule_v3`）、QDC 4 座免费 Parquet 深度情报（主营构成/实时公告/业绩预告兑现/卖方研报/30 日新闻热度，严守 ADR-05 `formal_score_impact=False`）与 M2 产业链业务纯度/`rev=4` 一跳传导暴露，并打通一键自选、记一笔研究假设与拉起所属产业链快检；
2. **研究事件、固定篮子与 T+5/10/20 结算**：检验**用户当时实际记录下来的具体假设样本**（支持从个股/投资检验/领域/手工经 `quick-create` 0-LLM 秒级建档），防止事后诸葛亮；
3. **主观组合情景验算与假设兑现复盘（投资检验）**：在 QDC 原生 `qdc_native_all_a` 口径下检验主观组合（等权/市值加权/自定义权重）与真实涨跌停/停牌执行约束边界，并只读复盘假设账本 `T+5/20/60` 兑现表现（绝不替代量化工作坊全市场因子回测，也不得用今日数据补造过去输入）。

---

## 二、基本功能详细介绍与预期效果

### 2.1 QDC 5 域原生个股评价、4 座免费富矿与 M2 纯度/传导暴露
- **核心源码**：
  - 后端：`v2/backend/app/scoring/stock_fact_v3.py`、`v2/backend/app/stock_research/{evaluation,profile,qdc_intel,graph_exposure}.py`、`v2/backend/app/signals/{trade_execution,constraints,action_review,cohort_explanation}.py`
  - 前端：`v2/frontend/src/components/StockPanel.tsx`、`v2/frontend/src/features/research/{StockGraphExposureCard,StockQdcIntelPanel}.tsx`（`StockQdcIntelPanel` 独立 `lazy()` 拆包）
- **统一只读评价引擎 `evaluate_stock`**：直连 D 盘 `qdc_market.sqlite` 5 域原生事实（量价与 `amount_yuan` / 估值水位 / 主力净流 / 当前财报 `current_revision` / 真实涨跌停与 ST 停牌风险），零外部行情请求、零 LLM 调用。
- **评分收敛与顶部闭环动作条**：
  - **主轴评分（`stock_fact_rule_v3`）与统一专业交互主图（`<ProMarketChart />`）**：支持 ADR-02 局部缺失维度的权重重归一化（绝不填 0 惩罚），彻底脱钩旧 `market_universe_snapshot_v2`（回落 `qdc_native_all_a`）；`TradingViewKlineChart.tsx` 已重构为 `<ProMarketChart />` 薄兼容层并与 `01 行情深度` 拉齐全部 8 周期（`分时 / 五日 / 5m / 15m / 30m / 60m / 1d / 1w / 1M`），支持 **默认最大实用历史跨度（日/周/月 K 2017 起全量）+ 自适应快捷/自定义时间范围（4,000 根护栏）**、**默认前复权 `qfq` ↔ `hfq` ↔ `raw` 无损切换**、**无上限自由多选副图**（K 线 7 项与分时/五日 5 项均可自由同屏开启，主图锁高 `360px+` 每多 1 副图自动增高 `110px`）、各窗零遮挡随动彩色 HUD、可视高低尖角标、**日 K 双击蜡烛图直钻当日 `1m` 分时**、**`1–60` 日多日连续分时（含 `当日/连续` 双口径 VWAP、内置不限数量 `+ 叠加标的` 右轴累计%对比、超 20 日自动 `5m` 降采样与超 5 日分笔流回退）**、`←/→` 键盘步进驱动 `ChipProfileStrip` 逐日演化、`Shift+拖拽` 区间测距卡（含主力净流入与筹码获利盘演变）、3 件套画线 SQLite 持久化（`/api/v2/workspace/chart-drawings`）与 ✨「投研叠层」（`GET /api/v2/stocks/{symbol}/chart-overlays`：3Y PE 中枢隐含价、目标/证伪红线、PIT 财报/除权/解禁/调研/大宗/个人研究假设 `T+5/10/20` 旗标气泡），配 3D 五维雷达卡与顶部 0-LLM 异常背离信号胶囊；
  - **基本面纵深、同行对比与多股同屏对比（`R1–R3` + `R5–R6`）**：
    - `GET /api/v2/stocks/{symbol}/fundamentals-deep`（`StockFundamentalsDeepPanel.tsx`）：3–5 年 PE-TTM/PB/PS 历史估值分位带（20%/50%/80% 线与隐含价格通道）+ 近 8–12 季单季营收/扣非净利同比、毛利率/净利率/ROE、经营现金流/净利比与最新主营收入结构 Top 6，并附带 `anomaly_signals.py` 0-LLM 确定性背离标签（`底部筹码收集` / `高位分歧预警` / `业绩估值错配` / `解禁压制临近` / `主线启动共振`）；
    - `POST /api/v2/stocks/peer-comps`（`PeerCompsTable.tsx`）：支持 `symbols`、`domain_id+node_id`（透传 M2 纯度）与 `board_code` 三种模式批量返回估值/3Y 分位/一致预期 PE/成长/盈利/涨跌/资金/90D 调研/背离标签及同行中位数；
    - `POST /api/v2/stocks/compare` + `GET /compare/catalog` + `POST /compare/resolve-group` + `GET/POST/PUT/DELETE /compare/presets*`（`universal_compare.py` + `compare_presets.py` + `StockCompareWorkbench.tsx` 与 `compare/` 6 子组件）：`04 个股验证` 第 2 Tab，支持 **无上限 A股/指数/ETF 混排**（4 Tab 批量导入指数包/自选分组/产业链节点/东财板块）、**全 8 周期（`分时/五日/5m/15m/30m/60m/1d/1w/1M`，`15m/30m/60m` 由批量 `5m` 内存重采样）+ 6 档预设窗口（`6m/1y/3y/5y/all/ytd`）+ 多日分时（`1–20` 日）+ 默认前复权 `qfq`**；顶部主图接入共享 `<ProMultiKlineCompare />`（默认同屏叠加 K 线，一键切 2×2/3×3 同步十字准星多宫格 K 线或经典 5 口径折线，并与下方共享 `COMPARE_SYNC_GROUP` 联动）；**7 大模块按需零扫描 0-LLM 指标池**（下方自由指标图升级为 **等宽 2 列网格**，`<1100px` 自动降为 1 列，支持一键全屏/叠入右轴；相关性热力矩阵与智能转置排序宽表保持通栏）及 `user_compare_preset_v1` 个人方案持久化；
    - 顶栏集成「生成一页纸（`TearSheetModal.tsx`）」，一键预览/打印 A4 研报或复制结构化 Markdown；
  - **顶部动作条**：支持「加入/移出个人自选池（`/api/v2/workspace/watchlist`）」、「记一笔研究假设（`POST /api/v2/research/events/quick-create`）」、「一键拉起投资检验（跳 `/?view=backtest`）」、「生成一页纸」及 `<ResearchActionBar />`（仅预填单 Agent / 纯剪贴板 Obsidian 卡片）；
  - **界面减负（`a5c6da3` + `UD1`）**：已彻底移除冗余的「QDC 5 域原生事实」卡片、`!qdcDomains` 旧 `<FactEvidencePanel />` 兜底块与底部 `id="legacy-rules-reference"` 3 套重复旧评分卡（事实融合评分因子明细 / 评分解释保存证据链 / L4 研究适配分），保留 K 线、财务深度、筹码机构、ETF 被动流、QDC 4 维情报、热词可转债、交易可执行性（`section === 'signals'`）与 Obsidian 卡片主盘清爽聚焦。
- **QDC 4 座免费深度情报（`GET /api/v2/stocks/{symbol}/qdc-intel`，0 LLM）**：使用 PyArrow predicate filter 按 6 位代码毫秒级直读本地只读 QDC Parquet（缺文件优雅降级返空列表），显式返回 `formal_score_impact: False`、`llm_calls: 0`：
  1. `revenue_segments`（`cn_revenue_segment/full/*.parquet`）：最新报告期分产品/分行业主营构成（纯 SVG 水平占比条 + 毛利率）；
  2. `announcements`（`imai_events/disclosure_rt/full/*.parquet`）：近 20 条实时公告（带 PDF 外链）；
  3. `earnings_forecasts`（`imai_events/{forecast_value,fulfillment,revision}/full/all.parquet`）：近 8 期业绩预告与历史实际兑现偏差（标出兑现/超预期/低于下限）；
  4. `broker_research`（`imai_research/full/*.parquet`）：近 15 篇卖方研报（评级/变动/3 年 EPS/目标价）；
  5. `news_heat_30d`（`imai_infolayer/panel_news_symbol_daily/full/all.parquet`）：近 30 个交易日个股声量与风险脉冲（纯 SVG 柱图，`0 <canvas>`）。
- **M2 产业链纯度与 `rev=4` 一跳传导暴露（`GET /api/v2/stocks/{symbol}/graph-exposure`，0 LLM）**：只读扫描 `config/chains/*.json` 与最新已发布 `matching_network_snapshot_v2`（`rev=4`），展示 `domain_exposures`（所属领域节点与 `exposure_weight / exposure_tier` 核心·兼营·概念徽标）、`standard_object` 摘要及 `relation_neighbors`（一跳上下游有向邻居含 `role_type / polarity / lag / mechanism / condition`）。
- **QDC 深度玻璃箱三件套（`E2–E4` · 严格 ADR-05/22 `formal_score_impact=False`、`defaultExpanded={true}` 弱底框展示）**：
  1. **筹码供给与机构暗线（`GET /api/v2/stocks/{symbol}/chip-inst-intel` · `StockChipAndInstPanel.tsx`）**：严格按 `ann_date <= as_of` PIT 披露口径展示解禁减持、大宗交易（含折溢价率）、股东户数趋势、高管/重要股东增减持、回购与机构调研记录；
  2. **ETF 每日 PCF 被动资金穿透（`GET /api/v2/stocks/{symbol}/etf-passive-flow` · `StockEtfPassiveFlowPanel.tsx`）**：基于每日 ETF PCF 申购赎回篮子与净申赎份数精确拆解每只挂钩 ETF 对该股的隐含被动买卖额与占比；
  3. **东财逻辑热词 & 存续可转债 `1m` T+0 领先滞后（`GET /api/v2/stocks/{symbol}/heat-and-cb` · `StockHeatAndCbPanel.tsx`）**：展示人气热词标签、筹码胜率（`cyq_perf`），并对存续可转债自动回退最近可用交易日拉取 `cn_cb_1m` 展示正股 vs 转债 `1m` T+0 价格/溢价率共振图。
- **个人研判备注、结构化逻辑证伪红线与外部影响源气泡区（`E6` + `R4` · `ResearchNoteAndSignalsCard.tsx` + `ExternalSignalDetailDrawer.tsx`）**：支持「结构化投资逻辑 & 证伪红线（核心看多假设 / 跟踪指标 / 目标估值 / Kill Criteria / 状态 `tracking|validated|invalidated`）」与「自由 Markdown 备注」双视图切换（向后兼容 `user_research_note_v1.note_markdown` + `thesis_json`），手动挂载 `06 外部参考` 气泡并自动富集进 Obsidian 卡片与个股一页纸；个股页另挂载单股未来 30 天催化条（`CatalystCalendarCard`）。
- **硬保护**：命中 `individual_boundary` 财务边界仍返回 `total_score=None / action_label="excluded"` 且拒绝持久化。

### 2.2 研究假设账本激活、快捷建档、T+5/10/20 结算与深度统计折叠
- **核心源码**：
  - 后端：`v2/backend/app/research/{quick_create,service,comparison,conclusion_robustness,cost_sensitivity,statistical_inference,uncertainty,event_report}.py`
  - 前端：`v2/frontend/src/features/research/ResearchTrackingPanels.tsx`（已由 `2,656` 行拆解为 `233` 行薄编排层）+ `v2/frontend/src/features/research/{researchFormatters,ResearchEventLedger,ResearchEventDrawer,ResearchDeepDiagnostics}.tsx`（`ResearchDeepDiagnostics` 独立 `lazy()` 拆包）
- **统一研究假设快捷建档（`POST /api/v2/research/events/quick-create`，0 LLM）**：支持从个股、投资检验、领域或手工（1..50 标的）只读校验 `qdc_market.sqlite` 标的身份、收盘价与 `stock_adj_factor.hfq_factor`，幂等写入既有 `research_event_v2` + `research_basket_v2`（`universe_snapshot_id="qdc_native_all_a"`，0 新增表），创建后立即可结算；另保留题材推送、物化信号确认与历史种子三类来源。
- **清爽台账与 T+5 / T+10 / T+20 结算**：`ResearchEventLedger.tsx` 提供顶部「+ 新建研究假设」快捷弹层与单笔/批量一键 T+5/10/20 `hfq` 结算（`POST /api/v2/research/events/{id}/settle` 硬校验 `horizons == [5, 10, 20]`，基于本地基准默认 `000300.SH` 重算收益、超额、最大回撤、个股归因与 6 条规则解释）。
- **右侧复盘抽屉（`ResearchEventDrawer.tsx`）**：复用 `SlideOverDrawer` 展示纯 SVG 收益曲线、个股归因、规则解释与受控 AI 复盘报告。
- **学术统计矩阵折叠（`ResearchDeepDiagnostics.tsx`，独立懒加载）**：将样本就绪度、六维横向比较、稳健性矩阵、成本敏感度与统计推断全部收纳至 `<Accordion type="multiple" persistKey="serendipity.research.diag.v1">` 默认折叠，避免日常打开页面被长表淹没。

### 2.3 对象研究与受控 AI 复盘报告门禁
- **付费 LLM 门禁与槽位健康**：`POST /api/v2/research/events/{id}/ai-report` 与 `POST /api/v2/research/daily-brief-comment` 均强制校验 `confirm_paid_llm: bool = False`，未显式确认直接返回 `HTTP 403`（`llm_calls=0`）；前端 `ResearchEventDrawer` 默认未勾选确认框且禁用生成按钮，并展示脱敏 `slot_health` 徽标；LLM 调用后统一回写 `app.llm.slot_health.record_task_result_slot_status` / `record_runtime_slot_status`。
- **研究事件 AI 复盘报告（`research_event_ai_report_v3`）**：严格基于持久化 `explanation` 与 `event` 事实生成，按 `input_signature`（SHA-256）缓存落库，强校验 5 个固定二级标题且 ≥80 字，禁止编造价格/新闻/买卖建议，不反改评分或事件状态。
- **标准对象研究视图**：`GET /api/v2/object-graph/objects/{id}/research?as_of=...` 为纯只读定义与截止 `as_of` 的不可变导航影响视图（**无独立“对象 AI 报告生成”端点**）；深入提问统一走[模块 03](03-news-and-events.md) 的 `/api/v2/text-research/ask`。

### 2.4 QDC 原生「投资检验」（双子模式：主观组合情景验算 + 假设账本 `T+5/20/60` 兑现复盘）
- **核心源码**：
  - 后端：`v2/backend/app/backtests/{readiness,basket_resolver,static_executor,hypothesis_review,analytics,industry_attribution,industry_curve}.py`
  - 前端：`v2/frontend/src/components/BacktestPanel.tsx` + `v2/frontend/src/components/backtest/{BacktestTypes,BacktestBasketForm,BacktestResultSummary,ScenarioEquitySvgChart,StockContributionChart}.tsx` + `v2/frontend/src/features/backtest/HypothesisReviewTab.tsx`
- **子模式 ①：主观组合情景验算（与 `05 量化工作坊` 全市场因子系统彻底区隔）**：
  - **三源一键导入（`POST /api/v2/backtests/resolve-basket`）**：支持一键从 **自选池分组（`watchlist_group`）**、**历史假设账本（`research_event`，连同原建仓日与权重一起带入）**、**产业链主题龙头（`domain_theme` 含 `min_exposure_weight` M2 纯度门槛）** 或东财板块只读填入标的，也支持手动增删代码；
  - **仓位权重编辑器（`weight_mode: equal | market_cap | custom`）**：支持一键切换 `等权` / `流通市值加权`（只读建仓日 `circulating_market_cap`，缺数按 ADR-02 回退等权并在 `provenance` 标注） / `自定义权重`（逐票百分比输入 + 一键归一化 + 合计 100% 校验提示）；
  - **单票归因与全 SVG 直观结果区**：顶部 4 张核心 KPI 卡（组合总收益 vs 基准超额 / 最大回撤 / 个股胜率 / 最大功臣 vs 最大拖累）、净值对比 ECharts SVG 曲线图（`ScenarioEquitySvgChart`）、**单票收益贡献水平柱状图（`StockContributionChart`，ECharts `renderer: 'svg'` + `<ProChartFrame />`，0 `<canvas>`）**与单票贡献/相对基准超额/单票最大回撤明细表（点击股票名直达 `04 个股尽调`）；底部仅留 1 个默认折叠的「口径与 A 股涨跌停撮合说明」，彻底清除裸露工程诊断条；支持「记入假设账本」与「送入量化股票池」。
- **子模式 ②：假设账本兑现复盘（`GET /api/v2/backtests/hypothesis-review`，0 LLM / `writes_performed=False`）**：
  - 只读聚合 `research_event_v2` + `research_basket_v2` + `qdc_market.sqlite` 后复权日线与基准 `000300.XSHG`，按真实交易日偏移结算全部历史假设的 **`T+5 / T+20 / T+60`** 收益、基准超额、区间最大回撤与错题标记（未满期按 ADR-02 优雅返回 `None` + `待满期`，绝不补 0）；
  - 顶部按窗口聚合胜率、跑赢基准比例、平均超额与盈亏比（缺盈/亏任一侧样本按 ADR-02 返回 `—`），明细表支持 `全部 / 已兑现盈利 / 跑赢基准 / 错题复盘 / 待到期` 胶囊筛选及一键 **`带入情景验算 →`**（自动切回模式 ① 填好标的、建仓日与权重）和 **`看个股 K 线 →`**。
- **点时历史回放**（`signals/historical_{replay,linkage_replay,materialized_replay}.py`）：仅读已物化的 `trade_signal_snapshot_v2`，单次联动回放上限 `MAX_REPLAY_DATES = 120`。

---

## 三、当前真实实现程度

| 能力项 | 证据等级 | 真实核实状态与源码依据 |
|---|---|---|
| 个股评价 v3 + QDC 4 座免费富矿（`qdc-intel`）+ M2 纯度/`rev=4` 传导（`graph-exposure`）+ 自选/快捷假设/产业链快检 | `代码已实现` + `隔离双库双主题浏览器已验` + `离线单测全绿` | 实库冷启 `688256` `586.3 ms`、热启 `600519` `98.3 ms`；隔离浏览器 `688256` 全 5 富矿子区 + 纯度/`rev=4` 10 邻边 + 自选切换 + `quick-create` 全通，`0 <canvas>` |
| 研究假设快捷建档（`quick-create`）+ 清爽台账 + T+5/10/20 `hfq` 结算 + `ResearchEventDrawer`（403 门禁/`slot_health`）+ 懒加载折叠深度统计 | `代码已实现` + `隔离双库双主题浏览器已验` + `离线单测全绿` | `ResearchTrackingPanels.tsx` 由 `2,656L` 瘦身至 `233L`；隔离浏览器验证建档、一键结算算出 T+5/10/20 收益与超额、抽屉 SVG 曲线/归因、未勾选禁用生成与 4 手风琴默认折叠 |
| 投资检验双子模式（自选/假设/主题三源导入 + 等权/市值/自定义权重 + ECharts SVG 净值与单票贡献柱图 + 假设账本 `T+5/20/60` 复盘）与 M4 全模块 `qdc_native_all_a` 脱钩 | `代码已实现` + `隔离双库双主题浏览器已验` + `离线单测全绿` | 新增 `test_stock_investment_validation_sv1.py` 5 项单测；隔离浏览器验证 9 只自选导入、自定义权重归一化、SVG 净值/贡献图（`0 <canvas>`）、2 条真实假设复盘与一键带入联动全通 |

---

## 四、与其他模块的互动边界

- **← QDC 数据底座**：`evaluate_stock`、`quick-create`、研究结算与回测全部直读 `qdc_market.sqlite`（`?mode=ro`）；`qdc-intel` 零拷贝只读直连 `D:\数据\QDCData` 4 类 Parquet。
- **← 模块 02（领域与图谱） / 模块 03（新闻与事件）**：`graph-exposure` 与 `resolve-basket` 只读消费 `config/chains/*.json` `stock_weights` 及 `rev=4` 图谱；个股页只读消费 `projections.py` 文本影响及 `/text-research/ask` 问答，**文本与 QDC 4 维情报绝不加减个股量化分（ADR-05）**。
- **→ 模块 01（工作台自选池） / 模块 05（单 Agent） / 模块 06（Obsidian） / 模块 09（量化工作坊）**：个股页顶部直通 `user_watchlist_item_v1` 自选池；全 M4 业务面挂载 `<ResearchActionBar />`（仅预填单 Agent 永不自动提交 + 纯前端剪贴板 Obsidian 卡片）；投资检验支持一键导池至量化工作坊。

---

## 五、与数据层的交互

- **QDC 只读市场库（`qdc_market.sqlite`）与 Parquet 原卷（`D:\数据\QDCData`）**：`stock_daily`、`stock_adj_factor`、`stock_st_status`、`stock_suspension`、`index_daily`、`limit_status`、`valuation_mainflow`、`financial_current`、`board_member`；只读 Parquet：`cn_revenue_segment`、`imai_events/{disclosure_rt,forecast_value,fulfillment,revision}`、`imai_research`、`imai_infolayer/panel_news_symbol_daily`。
- **应用库（`serendipity_app.sqlite`）**：`stock_score_snapshot_v2`、`trade_signal_snapshot_v2`、`research_event_v2`、`research_basket_v2`、`research_basket_return_v2`、`research_event_ai_report{_feedback}_v2`、`backtest_{run,position,order_fact,equity_curve,analytics}_v2`、`user_watchlist_item_v1`、`user_compare_preset_v1`、`user_research_note_v1`、`user_external_signal_link_v1`、`data_exception_case_v2`。
- **核心 API**：`/api/v2/stocks/*`（**18**，含 `/{symbol}/{qdc-intel,graph-exposure,chip-inst-intel,etf-passive-flow,heat-and-cb,fundamentals-deep,chart-overlays}`、`POST /{peer-comps,compare}` 及 `C2` 新增 `/compare/{catalog,resolve-group,presets*}` 6 条路由）、`/api/v2/research-notes/*`（**4**，兼容 `note_markdown` + `thesis`）、`/api/v2/scores/*`（6）、`/api/v2/signals/*`（6）、`/api/v2/research/*`（**27**，含 `POST /events/quick-create` 与 `ai-report`/`daily-brief-comment` 403 门禁）、`/api/v2/backtests/*`（**24**，含 `GET /hypothesis-review`、`POST /resolve-basket` 4 源与 `POST /static` `weight_mode`/`custom_weights`/单票归因）。

---

## 六、当前保留的演进边界

1. **回测权重与撮合深度**：当前定期调仓采用等权再平衡，未建盘口逐笔撮合与部分成交排队模型（如实披露为研究级复盘器）。
2. **`current_revision` 财报/估值口径**：个股 5 域事实与规则选篮中的估值/主力/财务均为 `current_revision` 修订版而非历史 PIT 公告版，前后端已显式提示；QDC 4 座富矿中卖方研报与新闻热度严守 ADR-05 绝不加减个股量化分。
3. **跨模块旧字段兼容**：部分数据库表内仍保留历史 `v0` 兼容键默认值以防既有记录读取报错；旧 `universe_snapshot_id` 参数签名保留向后兼容，缺省自动回落 `qdc_native_all_a`。
