# 通用多标的自由对比引擎与大盘指数叠加施工 SOP（`C1–C6`）

- **文档日期**：2026-12-25
- **基线提交**：`main`（`e198f63`，含 37 份同步手册、`371` 活跃路由、`87` 核心表、`265/265` 核心回归、前端主包 `487.9 KiB < 500 KB`）
- **需求来源**：用户 `/grill-me` 6 分支设计共识确认
- **定位**：将现有 `04 个股验证 → 多股对比`（硬限 2–4 股、固定窗口、单一净值/雷达视图）全面升级为**通用多标的自由对比引擎（个股 / 指数 / ETF 任意混排、取消数量上限、全周期含 `1m/5m` 分时与自定义起止日、7 大跨模块 0-LLM 指标池自动分流联动副图栈与可排序宽表、`serendipity_app.sqlite` 个人方案持久化）**；并在 `01 盘面总控 → 行情深度` 原地集成**多指数 / ETF 双模式叠加对比与一键带入 `04` 工作台**。

---

## 一、强制红线与工程不变量

1. **只读与零 LLM 铁律**：
   - 所有对比计算、指标穿透与批量解析端点严格 **`writes_performed=False`、`llm_calls=0`**；严禁写 `qdc_market.sqlite`、`D:\数据\QDCData`、`market_cockpit.sqlite` 或 `quant_lake/`。
   - 唯一写库动作仅限个人方案持久化 CRUD（`user_compare_preset_v1`，位于 `serendipity_app.sqlite`），且测试与验收必须全程在 `_tmp/<tag>/` 隔离副本执行，**严禁在未获用户二次明确授权前直接修改 D 盘正式 `serendipity_app.sqlite`**。
2. **数据严谨与 ADR 守卫**：
   - **ADR-01（三时间分离）**：筹码解禁、股东户数、机构调研等均按公告日/披露日 `<= as_of_date` 严格 PIT 过滤，严禁未来数据泄漏。
   - **ADR-02（局部缺失不填 0）**：个股与指数/ETF 混排时，指数/ETF 不具备 PE/ROE/个股筹码/个股解禁等字段，一律返回 `null` 并在前端显示 `—`，严禁填 `0` 污染排序或分位。
   - **ADR-05（文本不篡改正式分）**：人气排名、新闻热度仅作客观对比序列与辅助列，不改动任何量化/事实评分。
3. **前端包体与可视化守卫**：
   - 当前 `index-*.js` 已达 `487.9 KiB`（距 `500 KB` 守线仅余 ~`12 KiB`）：**严禁在 `v2/frontend/src/main.tsx` 或首屏主入口中静态导入任何新对比子组件**；所有新组件必须归入 `v2/frontend/src/features/research/compare/`（随 `StockCompareWorkbench` 懒分块）或 `v2/frontend/src/features/workspace/`（随 `MarketTerminalView` 懒分块）。
   - 全量图表严格使用 ECharts **`renderer: 'svg'`** + `ResizeObserver` 防 0 宽塌陷守卫 + `dark`/`light` 双主题适配 + `0 ': any'` + Tailwind v4 与 `styles/*.css` 分层。
4. **Windows 与 Git 纪律**：
   - PowerShell 5.1 使用 `;` 与 `$LASTEXITCODE`（禁用 `&&`/`||`）；`pytest` 临时目录放 `_tmp/pytest-<tag>` 并及时删除；验收结束彻底清理 `_tmp/`；严禁 `git add -A`，严禁触碰工作区已有外部变更与未跟踪文件、15 个黄金标签及 `.env`。

---

## 二、总体架构与 6 分支设计映射

```mermaid
flowchart LR
  subgraph Entry["双战区入口"]
    T1["01 盘面总控 → 行情深度<br/>MarketTerminalView<br/>(+ 叠加 / 宽基包 / 双模式 / 一键带入)"]
    T2["04 个股验证 → 多标的对比<br/>StockCompareWorkbench<br/>(无限混排 / 7大指标池 / 副图栈 / 转置表 / 方案保存)"]
  end

  subgraph API["统一多标的对比后端 (/api/v2/stocks/compare*)"]
    A1["POST /stocks/compare<br/>(通用多标的自由对比, 无数量上限)"]
    A2["GET /stocks/compare/catalog<br/>(7大模块指标字典 + 4套内置预设)"]
    A3["POST /stocks/compare/resolve-group<br/>(自选分组/产业链节点/东财板块/指数包批量解析)"]
    A4["GET/POST/PUT/DELETE /stocks/compare/presets<br/>(user_compare_preset_v1 个人方案持久化)"]
  end

  subgraph Stores["零拷贝只读数据源 + 个人资产库"]
    S1["qdc_market.sqlite (?mode=ro)<br/>stock_daily / index_daily / mainflow / valuation / financial"]
    S2["D:\\数据\\QDCData & quant_lake (DuckDB 只读)<br/>1w/1M/1m/5m / cn_margin / etf_passive_flow / chip_inst / heat_cb"]
    S3["market_cockpit.sqlite (?mode=ro)<br/>17项全市场宏观锚 (ERP/利率/两融/涨停/获利盘)"]
    S4["serendipity_app.sqlite<br/>user_compare_preset_v1 (纳入WAL冷备)"]
  end

  T1 -->|"快捷叠加 / 1m分时"| A1
  T1 -->|"一键带入 04"| T2
  T2 --> A1 & A2 & A3 & A4
  A1 --> S1 & S2 & S3
  A3 --> S1 & S4
  A4 --> S4
```

### 7 大跨模块 0-LLM 指标池与自动图/表分流规则

> **核心原则**：后端 `GET /api/v2/stocks/compare/catalog` 权威定义每个指标的 `kind`（`timeseries` / `snapshot` / `matrix` / `macro_anchor`）、`group`、`unit`、`asset_scope`（`all` / `stock` / `etf` / `market`）与 `default_chart_type`（`line` / `bar`）。前端**按 `kind` 自动分流**：
> - `timeseries` → 自动在主图下方生成**共 X 轴同步十字光标的紧凑副图**（并支持一键「叠入主图右轴」/ 折线↔柱状 / 折叠），同时将其区间最新值或区间累计值自动并入对比矩阵表；
> - `snapshot` → 自动追加到对比矩阵表（按模块分组色标表头，支持排序与极值高亮）；
> - `matrix` → 自动在图表区渲染双主题相关性热力矩阵；
> - `macro_anchor` → 以虚线参考锚形式叠入主图右轴或独立宏观副图。
> - **性能按需加载**：前端请求 `POST /stocks/compare` 时传入 `metrics: string[]`；后端仅针对用户勾选到的指标所属数据源执行批量单次查询，未勾选的重型数据源（如 `cn_margin`、ETF PCF 穿透、3Y 估值 Parquet、机构/筹码 Parquet、人气/新闻/转债 Parquet）**零扫描、零耗时**。

| 模块组 (`group`) | 指标 key（示例） | 类型 (`kind`) | 适用资产 | 数据源（全部只读、0 LLM） |
| :--- | :--- | :--- | :--- | :--- |
| **① 行情与风控 (`market_risk`)** | `amount_yuan`(成交额)、`turnover_rate`(换手率)、`amplitude_pct`(振幅) | `timeseries` | `all`（换手率以股/ETF优先） | `qdc_market.sqlite` + `QDCData` |
| | `period_return_pct`、`excess_return_pct`、`max_drawdown_pct`、`annualized_volatility_pct`、`sharpe_rough` | `snapshot` | `all` | 对齐收盘序列确定性计算 |
| | `return_corr_matrix`（区间日收益两两相关性热力矩阵） | `matrix` | `all` | 对齐日收益率矩阵 |
| **② 主力与两融 (`capital_flow`)** | `main_net_cum`(主力区间累计净流入)、`main_net_daily`(当日主力净流柱)、`main_net_ratio`(主力净占比%)、`mega_net_cum`(超大单累计净流)、`margin_balance`(融资余额)、`margin_net_buy_cum`(融资区间累计净买入) | `timeseries` | `stock`（指数/ETF 返回 `null`） | `stock_mainflow_daily` + DuckDB `cn_margin` |
| | `main_net_5d_yuan`、`main_net_window_yuan`、`margin_balance_latest` | `snapshot` | `stock` | 同上 |
| **③ ETF 被动穿透 (`etf_passive`)** | `etf_passive_cum`(ETF 被动区间累计流)、`etf_passive_daily`(日频被动流柱)、`etf_passive_float_ratio`(被动流占流通市值比%)；ETF 自身返回 `etf_shares_chg_cum`(份额累计变化) | `timeseries` | `stock` / `etf` | `quant_lake/etf_passive_flow`（优先）+ `etf_passive_flow.py` + `imai_etf` |
| | `etf_passive_5d_yuan`、`etf_broad_window_yuan`(宽基拆解)、`etf_sector_window_yuan`(行业拆解) | `snapshot` | `stock` | 同上 |
| **④ 筹码与机构 (`chip_inst`)** | `cyq_winner_rate`(移动筹码获利盘%时序)、`cyq_cost_deviation`(平均成本偏离%时序) | `timeseries` | `stock` / `etf` | 确定性滚动 CYQ 引擎 |
| | `cyq_concentration_90`、`unlock_90d_float_ratio`(近90日解禁占比)、`holder_num_chg_pct`(最新股东户数环比)、`inst_survey_90d_cnt`(近90日机构调研家数)、`block_trade_90d_discount`(近90日大宗折溢价%) | `snapshot` | `stock` | CYQ + `chip_and_inst.py` 批量 DuckDB（严格 `ann_date <= as_of`） |
| **⑤ 估值与基本面 (`valuation_fin`)** | `pe_ttm_series`、`pb_series`、`ps_ttm_series` | `timeseries` | `stock` | `stock_valuation_daily`（优先）+ `cn_valuation_1d` |
| | `market_cap_yuan`、`pe_ttm`、`pe_3y_percentile`、`pb`、`ps_ttm`、`revenue_yoy_pct`、`netprofit_yoy_pct`、`gross_margin_pct`、`net_margin_pct`、`roe_pct`、`debt_to_assets_pct`、`ocf_to_netprofit` | `snapshot` | `stock` | `stock_valuation_daily` + `stock_financial_current` + `cn_valuation_1d` + `cn_financial_statements` |
| **⑥ 情绪与转债 (`sentiment_cb`)** | `em_rank_series`(东财人气排名倒序曲线)、`news_heat_series`(近30–60日新闻热度曲线) | `timeseries` | `stock` | `heat_and_cb.py` + `imai_infolayer/panel_news_symbol_daily` |
| | `em_rank_latest`、`em_rank_chg_5d`、`cb_premium_rate_pct`(存续可转债转股溢价率) | `snapshot` | `stock` | 同上 |
| **⑦ 全市场宏观锚 (`macro_anchor`)** | `macro:erp_pct`(沪深300股债ERP)、`macro:cn_10y_yield`(中债10Y)、`macro:main_net_inflow`(全市场主力净流)、`macro:margin_balance`(全市场两融余额)、`macro:avg_winner_rate`(全市场筹码获利盘%)、`macro:above_ma20_pct`(站上MA20占比)、`macro:limit_up_count`(涨停家数) | `macro_anchor` | `market`（全标的共用单轨） | `market_cockpit.sqlite`（复用 `ALLOWED_OVERLAY_FIELDS`） |

### 开箱默认精简集合 & 4 套内置场景预设
- **默认精简（`default_clean`）**：
  - 主图：`累计涨跌幅 %`（基准 `000300.XSHG`）
  - 默认副图（仅 1 个）：标的含个股时为 `main_net_cum`（主力区间累计净流入）；纯指数/ETF 组时为 `amount_yuan`（成交额）
  - 默认表格列（8 列）：`period_return_pct`、`excess_return_pct`、`max_drawdown_pct`、`market_cap_yuan`、`pe_ttm`（附 `pe_3y_percentile`）、`roe_pct`、`main_net_window_yuan`、`cyq_winner_rate`
- **资金与 ETF 穿透（`capital_etf`）**：主图累计涨跌幅% + 副图 `main_net_cum` + `etf_passive_cum` + `margin_net_buy_cum` + 表格追加宽基/行业 ETF 拆解与主力占比。
- **估值与筹码深度（`val_chip`）**：主图归一化净值 + 副图 `pe_ttm_series` + `cyq_winner_rate` + 表格追加 3Y 分位、ROE、现金流含金量、解禁占比、户数环比与机构调研家数。
- **宽基指数轮动（`index_rotation`）**：主图相对沪深300超额（或累计涨跌幅%）+ 副图 `amount_yuan` + 相关性矩阵 `return_corr_matrix` + 宏观锚 `macro:erp_pct` 与 `macro:avg_winner_rate`。

---

## 三、分波次施工计划（3 Waves · 6 原子包）

### Wave 1：后端统一对比引擎、方案持久化 Schema 与核心测试（包 `C1` + `C2`）

#### 包 `C1`：`user_compare_preset_v1` Schema + 通用多标的引擎（`universal_compare.py`）
1. **Schema 与冷备对齐**：
   - 在 `v2/db/schema_app_core.sql` 新增 `user_compare_preset_v1`：
     ```sql
     CREATE TABLE IF NOT EXISTS user_compare_preset_v1 (
         preset_id INTEGER PRIMARY KEY AUTOINCREMENT,
         name TEXT NOT NULL UNIQUE,
         description TEXT NOT NULL DEFAULT '',
         symbols_json TEXT NOT NULL DEFAULT '[]',
         metrics_json TEXT NOT NULL DEFAULT '[]',
         config_json TEXT NOT NULL DEFAULT '{}',
         created_at TEXT NOT NULL,
         updated_at TEXT NOT NULL
     );
     ```
   - 新增幂等迁移脚本 `v2/backend/scripts/migrate_compare_presets_table.py`（支持 `--db-path`，打印变更前后 `PRAGMA quick_check` 与表存在校验；默认仅用于隔离副本，正式库须获用户明确授权执行）。
   - 核对 `v2/backend/app/scheduler/personal_backup.py`（因冷备整库打包 `serendipity_app.sqlite`，确认表计入 manifest/统计即可）。
2. **统一多标的对比引擎 `v2/backend/app/stock_research/universal_compare.py`**（`stock_compare.py` 保留薄兼容委托层，保证旧调用与既有单测 100% 绿）：
   - **标的解析与无上限**：支持混排任意数量（`>= 1` 只，移除 `<= 4` 硬限制）A 股、指数（如 `000001.XSHG`/`000300.XSHG`/`399006.XSHE`/`000688.XSHG`/`000852.XSHG` 等）、ETF（`51xxxx`/`56xxxx`/`58xxxx`/`159xxx`），复用 `market_cockpit.queries.normalize_qdc_symbol` 判定 `asset_type: 'stock' | 'index' | 'etf'`；同时支持显式传入 `{symbol, asset_type}`。
   - **全周期与自定义日期**：
     - 支持 `window_days`（`5/20/60/120/250`）或 `preset_window`（`ytd/1y/3y`）或任意 `start_date` + `end_date`；
     - 支持 `freq: '1d' | '1w' | '1M' | '1m' | '5m'`：
       - `1d`：个股优先 `qdc_market.sqlite:stock_daily` + `stock_adj_factor`，指数优先 `index_daily`，ETF 优先 DuckDB `cn_etf_1d`（并可按 `adjust=hfq|raw` 处理）；
       - `1w` / `1M`：基于日线准确重采样（末日收盘、首日开盘、区间高低、成交量/成交额累加，保持复权一致性）；
       - `1m` / `5m`：按指定 `intraday_date`（默认最新交易日）单次批量读 `stocks_1m`/`cn_index_1m`/`cn_etf_1m`（或 5m），按上海时区 `HH:MM` 统一对齐 240/48 根分时轴，计算当日自昨收（或首根开盘）起算的实时涨跌幅%与归一化曲线！
   - **主图多线型与任意基准**：
     - 返回每只标的的 `pct_return_series`（起点 0%）、`nav_series`（起点 100）、`excess_series`（相对所选 `benchmark` 超额 %）、`drawdown_series`（区间滚动回撤 %）、`close_series`（原始/复权价）与 `ohlc_summary`；
     - `benchmark` 支持任意宽基指数代码、`"none"`，或当前 `symbols` 中的任意一只标的（Pair Relative Strength：`A_pct - Anchor_pct`）。
   - **7 大指标按需批量查**：
     - 封装 `METRIC_CATALOG` 与 `BUILTIN_COMPARE_PRESETS`（4 套）；
     - 仅当 `metrics` 包含对应模块 key 时触发批量查询（DuckDB `WHERE symbol = ANY($syms)` 单次扫描，绝不 N+1 循环打开 Parquet！），返回结构化 `timeseries: dict[metric_key, dict[symbol, list[float|None]]]`、`snapshots: dict[symbol, dict[metric_key, float|None]]`、`macro_anchors: dict[metric_key, list[float|None]]` 与 `correlation_matrix`（若勾选）。
   - **批量分组解析 `resolve_compare_group()`**：
     - 支持 `source_type: 'watchlist_group' | 'domain_node' | 'eastmoney_board' | 'index_pack'`，只读解析返回 `[{symbol, code6, name, asset_type}]`（内置常用指数包：`broad_4` 四大宽基、`size_style` 大小盘、`core_indices_9` 九大宽基、`sector_etfs` 核心行业 ETF）。

#### 包 `C2`：REST API 暴露 + 核心回归单测（`@pytest.mark.core`）
1. 在 `v2/backend/app/api/stocks.py` 扩展/新增路由（`stocks` 路由从 `11` → `17`，`+6` 条）：
   - 升级 `POST /api/v2/stocks/compare`（放开 `symbols: list[str] = Field(min_length=1)` 无上限，新增可选参数 `start_date`, `end_date`, `preset_window`, `freq`, `intraday_date`, `metrics`, `include_radar`；保持原有请求体 100% 向后兼容）；
   - 新增 `GET /api/v2/stocks/compare/catalog`（7 大模块指标字典 + 4 套内置预设 + 内置指数包清单，0 LLM）；
   - 新增 `POST /api/v2/stocks/compare/resolve-group`（批量导入解析，0 LLM）；
   - 新增 `GET /api/v2/stocks/compare/presets`、`POST /api/v2/stocks/compare/presets`、`PUT /api/v2/stocks/compare/presets/{preset_id}`、`DELETE /api/v2/stocks/compare/presets/{preset_id}`（操作 `user_compare_preset_v1`，严格输入校验与参数化 SQL）。
2. 新建 `v2/backend/app/stock_research/compare_presets.py`（SQLite CRUD 服务，缺表时优雅报错不崩主流程）。
3. 新建 `v2/backend/tests/test_universal_compare.py`（`@pytest.mark.core`），覆盖：
   - 12 只混排标的（A 股 + 指数 + ETF）无上限对比；
   - 自定义 `start_date..end_date`、`1w/1M` 重采样、`1m` 同日分时对齐；
   - 指定列表中某只龙头股作基准计算 Pair Excess 与动态回撤；
   - 7 大模块按需查询契约（未勾选时不查重数据源，指数/ETF 缺财务/筹码字段严格返回 `None` 遵循 ADR-02）；
   - `return_corr_matrix` 对称性与对角线 `1.0`；
   - `resolve-group` 指数包与自选分组解析；
   - `user_compare_preset_v1` 完整 CRUD 与幂等迁移脚本验证。

---

### Wave 2：`04 个股验证 → 多标的自由对比工作台` 全面重构（包 `C3` + `C4`）

> **包体守线**：所有新建组件放在 `v2/frontend/src/features/research/compare/`，仅由懒加载的 `StockCompareWorkbench.tsx` 引用；`v2/frontend/src/api/stocks.ts` 仅新增轻量类型与 fetch 函数，确保 `index-*.js < 500 KB`、`0 ': any'`。

#### 包 `C3`：无限标的池、批量导入、全周期控台与多线型主图
1. `v2/frontend/src/api/stocks.ts`：扩展 `fetchStockCompare` 请求与响应强类型，新增 `fetchCompareCatalog`、`resolveCompareGroup`、`listComparePresets`、`createComparePreset`、`updateComparePreset`、`deleteComparePreset`。
2. `v2/frontend/src/features/research/compare/CompareSymbolBar.tsx`：
   - 取消 4 只限制；搜索输入框支持统一联想搜索（复用 `searchStocks` + 本地 `CORE_INDICES`/`FEATURED_ETFS` 目录，支持按名称或代码添加 A 股/指数/ETF，带资产类型徽章）；
   - 标的胶囊带颜色点、**眼睛图标（上图显示/隐藏）**、**锚点图标（设为当前基准）**、删除按钮；悬浮胶囊时高亮对应曲线；
   - **批量导入弹层（`CompareBatchImportPopover`）**：4 Tab 一键导入（`宽基/行业指数包`、`我的自选分组`、`领域产业链节点`、`东财板块领涨/成分`），支持追加或替换当前列表。
3. `v2/frontend/src/features/research/compare/CompareControlStrip.tsx`：
   - 快捷窗口胶囊（`5D / 20D / 60D / 120D / 250D / YTD / 1Y / 3Y`）+ 自定义 `start_date ~ end_date` 双日期框；
   - 周期切换（`1d / 1w / 1M / 1m / 5m`），选择 `1m/5m` 时自动显示单日分时日期选择器；
   - 主图线型切换（`累计涨跌幅 %` / `归一化 100` / `相对基准超额 %` / `动态回撤 %` / `原始价` + 对数轴开关）；
   - 基准下拉（`沪深300` / `上证指数` / `创业板指` / `科创50` / `中证500` / `中证1000` / `无基准` / 列表中任意标的）+ 复权方式（`后复权` / `不复权`）。
4. `v2/frontend/src/features/research/compare/CompareMainChart.tsx`：
   - ECharts `SVGRenderer` + `ResizeObserver` + `echarts.connect('universal-compare-sync')`；
   - 超过 8 只标的时默认展示当前排名前 8 条曲线并展示清晰提示条（“图表当前显示 8 / N 只，可在上方胶囊或下方表格随时勾选切换”），悬浮单条曲线自动压暗其余线（`emphasis.focus = 'series'`）；
   - 支持接收 `pinnedOverlayMetric`（将某个副图指标叠入主图右轴）以及 `activeMacroAnchors`（全市场宏观虚线参考锚）。

#### 包 `C4`：7 大模块指标选择器、联动副图栈、智能转置矩阵表与个人方案管理
1. `v2/frontend/src/features/research/compare/CompareMetricPicker.tsx`：
   - 点击工具栏 **「+ 自由叠加指标（已选 N 项）」** 弹出分组抽屉/面板；
   - 按 7 大模块分类列出全部指标（支持关键词过滤），每项清晰标注 `时序副图+表` / `仅对比表` / `主图宏观锚` / `热力矩阵` 徽章，支持按组全选/清空与一键恢复默认精简。
2. `v2/frontend/src/features/research/compare/CompareSubChartStack.tsx`：
   - 自动遍历用户勾选的所有 `timeseries` 指标（排除已叠入主图右轴的那一项），为每个指标渲染一张高度 `195px`、共用 X 轴日期与 `echarts.connect('universal-compare-sync')` 同步十字光标的紧凑副图；
   - 每张副图头部自带微控制栏：**「叠入主图右轴 / 移回副图」「折线 ↔ 柱状」「折叠」「移除」**；
   - 若勾选了 `return_corr_matrix`，自动渲染双主题 ECharts 相关性热力矩阵；保留 6 维综合雷达作为可选折叠卡（当标的含个股且 `<= 8` 只时默认可展开）。
3. `v2/frontend/src/features/research/compare/CompareMatrixTable.tsx`：
   - 始终展示**全部已添加标的**（不受 8 条曲线上限影响）；
   - 自动布局切换：标的 `<= 6` 只时默认「指标为行 × 标的为列」，标的 `> 6` 只时**自动转置为「标的为行 × 指标为列」**（支持手动切换转置按钮）；
   - 「标的为行」模式下支持：① 每行左侧复选框即时控制该标的是否画上曲线；② 点击任意指标列头升/降序排序；③ 按 7 大模块色标分组表头；④ 同列最优/最弱分位柔和底色高亮；⑤ 点击标的直达个股尽调页（指数/ETF 跳转 `01 行情深度`）。
4. `v2/frontend/src/features/research/compare/ComparePresetBar.tsx`：
   - 展示 4 套内置一键场景预设 + 用户保存在 `user_compare_preset_v1` 中的个人方案胶囊；
   - 支持「保存当前方案」「更新方案」「删除方案」弹窗与 Toast 反馈；同步 URL `?compare=...&freq=...&start=...&end=...` 以便跨页直达与刷新还原。
5. 改造 `v2/frontend/src/features/research/StockCompareWorkbench.tsx` 为清晰组合装配层（遵循 `.sp-bento-12` 布局原语，支持 `initialCompareState` 接收来自 `01 行情深度` 的一键带入参数）。

---

### Wave 3：`01 盘面总控 → 行情深度` 原地指数叠加、跨战区带入与全链路收官验收（包 `C5` + `C6`）

#### 包 `C5`：`01 行情深度` 原地多指数/ETF 双模式叠加与一键带入 `04`
1. 新建 `v2/frontend/src/features/workspace/TerminalOverlayControls.tsx`：
   - 放置于 `MarketTerminalView` 顶部工具栏与右侧粘性轨：
     - 右轨每只核心指数、热门 ETF 与搜索结果条目旁增加 **`+ 叠加`** / **`已叠加 ✓`** 轻量按钮（无上限）；
     - 顶部提供一键快捷指数包胶囊（`四大宽基`、`大小盘`、`核心行业 ETF`）与「清空叠加」按钮；
     - 当存在 `>= 1` 条叠加标的时，显示**双模式切换器**：
       - **模式 A（默认）：同起点多线对比** — 支持 `累计涨跌幅 %` / `相对主标的超额 %` / `动态回撤 %`，完整兼容日/周/月与单日 `1m / 5m` 分时叠加；
       - **模式 B：主K线 + 右轴叠加折线** — 保留主标的完整蜡烛 K 线、MA/BOLL 均线与右侧 CYQ 筹码峰，在主图右侧百分比坐标轴叠加所有对比指数/ETF 折线；
     - 主图下方渲染紧凑的**指数/ETF 区间对比统计条**（标的、资产类型、区间涨跌%、相对主标的超额%、最大回撤%、成交额），并提供醒目的 **「带入全功能对比工作台 →」** 按钮。
2. 跨战区无缝带入（`MarketTerminalView.tsx` → `WorkspacePage.tsx` → `main.tsx` → `StockCompareWorkbench.tsx`）：
   - 扩展 `onNavigateTo` 的 `detail` 参数增加可选 `compareContext?: { symbols: string[]; freq?: string; startDate?: string; endDate?: string; intradayDate?: string; benchmark?: string }`；
   - 点击「带入全功能对比工作台 →」自动切换到 `04 个股验证 → 多标的对比` 并完整灌入当前主标的 + 全部叠加指数/ETF + 当前周期与日期范围，且压入 `navHistory` 支持浏览器 `←` 秒退回 `01 行情深度`。

#### 包 `C6`：全链路四级验收、清理与手册同步
1. **静态与构建门禁**：`npx tsc -b` 零错、`npm run build` 零错、`index-*.js < 500 KB`、`0 ': any'`。
2. **后端核心回归**：`cd v2/backend; pytest -m core --basetemp ../../_tmp/pytest-compare-c6` 全量通过（预期 `>= 275` 项全绿），随即清理临时目录。
3. **隔离双库 + 真浏览器全链路验收**（`_tmp/compare-e2e/` 隔离副本、端口 `8766` / `5216`，验收后停服并彻底删除 `_tmp/compare-e2e/`）：
   - 视口矩阵：`1920×1080`（`dark` + `light`）、`1440×900`（`dark`）、`1100×800`（降级不横向溢出）；
   - `04 多标的对比` 实测：① 批量导入 `>= 10` 只混排标的（个股 + 指数 + ETF），核验表格自动转置排序与曲线 Top 8 + 手动勾选切换；② 自定义起止日 + 切换 `1m` 分时多标的叠加；③ 勾选主力累计流 + ETF 被动穿透 + PE-TTM 曲线 + 筹码获利盘 + 收益率相关性矩阵 + 宏观 ERP 锚，核验联动副图栈与一键叠入主图右轴；④ 保存自定义方案到隔离 `serendipity_app.sqlite`、刷新重读并删除。
   - `01 行情深度` 实测：① 点「四大宽基」叠加，核验同起点多线与「主K线 + 右轴叠线」双模式切换；② 切 `1m` 分时多指数叠加；③ 点「带入全功能对比工作台 →」直达 `04` 并验证标的与日期完整继承，再按 `←` 返回 `01`。
   - 门禁：`0` Console Error、`0` PageError、`0` 意外 HTTP `>= 400`、全部 SVG ECharts `width > 0`、`scrollWidth <= innerWidth`、`llm_calls=0`。
4. **静态/动态手册同步**（按 `serendipity-handbook-sync` 规范）：
   - 更新 `v2/docs/handbook/`：`00-README.md`、`01-project-overview.md`、`02-data-layer-and-apis.md`（路由 `371 -> 377`、核心表 `87 -> 88`）、`05-status-and-gaps.md`、`modules/01-market-tracking.md`、`modules/04-stock-research-backtest.md`、`modules/10-data-layer-schema-dictionary.md`（新增 `user_compare_preset_v1` 字段字典），确保全手册内链 `broken=0`。
5. **D 盘正式库授权声明**：验收完成后在回执中明确列出 `migrate_compare_presets_table.py` 待执行命令，**等待用户明确二次授权后再对 D 盘正式 `serendipity_app.sqlite` 执行幂等建表**。
