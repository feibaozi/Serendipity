# 12 · 量化工作坊（Quant Studio）顶层蓝图、实证可行性与分期路线图

> **文档角色**：第五阶段（量化研究平台建设）顶层架构蓝图、本地数据与硬件实证可行性报告、存储选型论证与 Q1–Q5 分期路线图（静态规划权威稿）。  
> **核对基准日**：2026-12-13（基于 `v2.3-product-closure` / `6b7e2f8` 代码基线 + 对 `D:\数据\QDCData`、`D:\数据\SerendipityDATAbase\qdc_market.sqlite`、宿主 Python `C:\veighna_studio\python.exe` 及本机 GPU 的只读实证盘点；**未读取 `.env` 密钥、未修改任何数据库或只读源**）。  
> **证据等级声明**：本文涉及的 `QDCData` 原卷盘点、宿主 Python 依赖与 GPU 硬件为 **`只读实证`**；所有 Quant Studio 架构设计与 Q1–Q5 模块能力当前均属 **`设计预期`**（尚未落代码）；未来补拉 2018–2025 日频年卷的精确占盘体积标为 **`未核实（按 2026 年卷线性推算）`**。  
> **不记录动态流水**：后续逐包施工进度、测试数与收口回执统一写入 [05-status-and-gaps.md](../05-status-and-gaps.md)；已拍板跨模块硬口径已同步入录 [04-decisions-and-glossary.md](../04-decisions-and-glossary.md)（ADR-16 ~ ADR-19）。

---

## 一、顶层定位与「一体双翼 + 独立探索环」架构（`设计预期`）

为解决现有轻量静态篮子回测与机构级量化研发之间的代差，同时不破坏 Serendipity V2 已收口的主观产业投研闭环与单 Agent 独立定位，系统演进为三翼清晰解耦的整体架构（[ADR-16](../04-decisions-and-glossary.md)）：

```mermaid
flowchart TB
    subgraph DATA["统一事实与另类数据底座 (只读契约 + PIT 时点守卫)"]
        QDC["D:/数据/QDCData (109 SKUs / 29.92 GB 原生 Parquet · 零拷贝只读)"]
        SQLM["qdc_market.sqlite (1.68 GB · 保持精简专供主观 Web 点查)"]
        LAKE["quant_lake/ (D:/数据/SerendipityDATAbase/quant_lake/ · PIT 面板/因子/回测流水 Parquet)"]
        ALT["Serendipity 特色另类数据 (产业链图谱 / 东财板块 / 冻结新闻轻导航 / 市场环境温度计)"]
    end

    subgraph WING1["左翼：主观与产业投研工作台 (正式启用 · v2.3)"]
        W1["今日工作台 / 市场发现 / 领域研究 / 新闻情报 / 个股研究 / 研究跟踪 / 题材快检(?view=backtest)"]
    end

    subgraph WING2["右翼：独立量化工作坊 Quant Studio (?view=quant · 设计预期)"]
        FREG["5 入口因子注册中心 (QDC原生300+ / DSL / Python子进程 / Parquet导入 / 特色模板 + 未来函数安检门)"]
        FTEST["横截面预处理与单因子检验 (8风格Lite-Barra中性化 / IC / 分层 / 成本 / 市场状态切片)"]
        SREG["策略注册中心 (声明式多因子 / Python事件驱动SDK / 组合优化 / Black-Litterman / Multi-Pod)"]
        BENG["双引擎回测 (极速向量化 + A股高保真事件撮合)"]
        DIAG["防过拟合与深度归因 (样本门禁 / Trial Counter / DSR / CPCV / PBO / Lite-Barra / Brinson / 容量)"]
        PAPER["盘后模拟盘 Paper Trading (样本外记账 / 执行偏差 / Obsidian 纯剪贴板导出)"]
        FREG --> FTEST --> SREG --> BENG --> DIAG --> PAPER
    end

    subgraph LAB["独立探索环 (零强耦合 · ADR-09 / ADR-16)"]
        AGENT["单 Agent 研究实验室 (?tool=research-lab · 独立 .venv + 无网 Docker)"]
    end

    QDC -->|只读同步9域| SQLM
    QDC -->|DuckDB/Polars 零拷贝直读| LAKE
    SQLM --> WING1
    LAKE --> WING2
    QDC --> LAB
    ALT -->|"只读另类特征 / 择时缩放 / Black-Litterman Views"| WING2
    WING1 -.->|"题材/领域/东财板块一键导入为自定义 Universe"| WING2
    WING2 -.->|"只读因子分位/风格暴露/模拟持仓卡片 (严守 ADR-05 不改主观总分)"| WING1
```

### 1.1 与既有「回测复盘」及「单 Agent 实验室」的边界
1. **导航方案 B（[ADR-16](../04-decisions-and-glossary.md)）**：主站顶栏原「回测复盘（`/?view=backtest`）」更名为 **「题材快检」**，完整保留研究事件/题材篮子轻量快检与既有历史记录，并新增「一键导入量化工作坊自定义股票池」快捷桥接；同时在顶栏新增独立一级视图 **「量化工作坊（`/?view=quant`）」**。
2. **单 Agent 实验室严格解耦**：单 Agent 继续聚焦抽象开放研究命题，运行在独立 `.venv` 与无网 Docker 容器中；量化工作坊归属 **宿主 V2 后端运行环（`C:\veighna_studio\python.exe`）**，双方零强制耦合。

---

## 二、本地数据原卷、宿主 Python 与 GPU 硬件实证盘点（`只读实证`）

### 2.1 `D:\数据\QDCData` 原卷盘点（109 SKUs / `29.92 GB` 纯 Parquet）

通过只读扫描 `D:\数据\QDCData` 目录结构、`数据字典.json` 及全部 Parquet 文件 Footer，确认原卷已具备远超当前 `qdc_market.sqlite`（1.68 GB、21 表）的机构级 PIT 原料：

| SKU 文件夹 | 中文名 | 原卷规模（`只读实证`） | 源站支持年份 | 本地已下年份 | 本地占盘 | 量化用途与 PIT 口径核实 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `cn_daily_full` | A 股日线（不复权） | `1,258,859` 行（`5,688` 股 × `225` 日） | `2001~至今` | `2026` | `23.3 MB` | 含退市股，配 `cn_adj_factor` 做 PIT 复权 |
| `cn_adj_factor` | A 股后复权因子 | `74,395` 行（`1900-01-01..2026-12-08`） | 全历史 | `all` | `0.64 MB` | 全历史就绪 |
| `cn_valuation_1d` | 日级估值（**45 列**） | `1,252,302` 行 | `2000~至今` | `2026` | `296.3 MB` | 含扣非 PE、PEG、PCF、股息率 TTM/LFY 及 status（`qdc_market.sqlite` 仅同步 8 列） |
| `cn_factor_daily` | 每日技术与量价因子（**183 列**） | `1,241,344` 行 | `2018~至今` | `2026` | `833.2 MB` | 含自由流通换手、量比、ATR/BOLL/RSI/KDJ/MACD 等 bfq+hfq，零重算直挂基准因子底池 |
| `cn_fin_statements` | 财务三表（**含退市**） | 7 表（资产负债 431 列 / 现金流 473 列 / 利润表 281 列 + `income_rev` + `*_delisted`） | `2001~至今` | `2024–2026` | `144.3 MB` | **强 PIT 就绪**：含 `report_date` 与 **`notice_date`**（`2024-04-03..2026-12-08`）及退市公司三表 |
| `cn_financial_indicator` | A 股财务指标（**141 列**） | `27,664` 行 | `1990~至今` | `2026` | `14.0 MB` | 含 `NOTICE_DATE` 与 `UPDATE_DATE` |
| `cn_estimates` | 一致性预期（5 表） | `consensus_pit_daily` `645K` 行、`eps_pit_events`、`rating_pit_events` | `2005~至今` | `2026` | `10.2 MB` | **原生 PIT 级别**：直接自带 **`visible_from`** 字段 |
| `cn_index_cons` | 宽基指数历史成分与权重 | `707,866` 行（沪深300/中证500/800/1000/2000/A500/上证50/180/科创50） | `2005~至今` | `all` | `2.2 MB` | **全历史月末快照**（[ADR-19](../04-decisions-and-glossary.md)：日频回测须按上月末前向填充并显式标注口径） |
| `cn_sw_index` | 申万一二三级行业（5 表） | `index_member_history` `7,932` 行（`1984..2026-11`）、日行情、日估值 | `1999~至今` | 历史成分 `all` / 行情 `2026` | `25.4 MB` | 含精确 `in_date`/`out_date`，可零前视还原任意历史日申万行业归属 |
| `cn_st` / `cn_suspend` | ST 与停牌区间 | ST `1,490` 行 / 停牌 `60,553` 行 | `2005~至今` | `all` | `0.31 MB` | 全历史可交易掩码原料 |
| `cn_limit_flag` | 涨跌停价与触板状态 | `limits` `1.26M` 行（含精确 `up_limit`/`down_limit`） | `2010~至今` | `2026` | `21.4 MB` | 高保真 A 股撮合阻断判定刚需 |
| `cn_float_shares` | 自由流通股本 | `1,258,859` 行 | 全量 | `2026` | `5.37 MB` | 含 `free_float_shares` |
| `cn_auction_1d` / `cn_mainflow_1d` / `cn_margin` / `cn_chips` | 集合竞价 / 五档主力资金 / 两融 / 筹码胜率 | `1.24M` / `1.20M` / `0.98M` / `cyq_perf 1.24M`（`cyq_chips 2.11亿`） | `2010–2018~至今` | `2026` | `802.9 MB` | A 股特色行为金融与筹码因子原料 |
| `imai_infolayer` / `imai_events` | 新闻个股信息层 / 财报预告兑现事件 | `panel_news_symbol_daily` `935,333` 行（`2007..2026-12`）；`event`/`fulfillment` | `2001/2005~至今` | 面板 `all` / 明细 `2026` | `32.7 MB` | 带 `available_date` 防穿越字段，支撑舆情与事件研究 |
| `cn_etf_1d` / `cn_cb_1d` / `cn_futures_1d` / `cn_opt_*` | ETF / 可转债 / 期货主连 / 期权日线 | 期货主连 `main_cont` `2005..2026`（`all`）；其余 `2026` | `2003–2005~至今` | 主连 `all` / 其余 `2026` | `152.5 MB` | Q5 多资产与对冲插件原料 |
| `stocks_1m` / `stocks_5m` / `cn_tick` | 1m / 5m 分钟线与分时逐笔 | 1m `3.04亿` 行 / 5m `6,048万` 行 / Tick `32.78亿` 行 | `1999/2000~至今` | `2026` | `13.6 GB` | `cn_tick` 为 3 秒聚合分时成交（**不含五档/十档 L2 盘口与撤单**），按《数据字典》须按 `code,trade_date,seq` 排序并剔除 `bs=8` 竞价零量行 |

> **关键现实约束**：当前本地日频时间序列分卷仅下载了 **2026 年（`2026-01-05..2026-12-08`，225 交易日）**。用它开发与端到端实数验收整套量化工作坊完全足够；但跨周期统计检验（CPCV、PBO、多年压力测试、滚动 ML）需在后续按需补拉 2018–2025 日频年卷（仅日频核心 SKU 不含 1m/Tick，体积估算约 `5–8 GB`，`未核实`）后才具备强统计效力。因架构原地直读 Parquet 目录，补齐年卷后**零代码改动热扩展**。

### 2.2 宿主 Python 环境与本地 GPU 实证（`只读实证`）

按 [06-operations-and-guardrails.md](../06-operations-and-guardrails.md) 三大隔离运行环边界，量化工作坊挂在主后端 `8703` 的**宿主环境 `C:\veighna_studio\python.exe`**（严禁混动专供单 Agent 的 `.venv`）：
- **宿主 Python**：`C:\veighna_studio\python.exe`（`Python 3.13.8`）
- **本地 GPU**：`NVIDIA GeForce RTX 5060 Laptop GPU`（`8,151 MiB` 显存，Blackwell 架构，驱动 `616.56`）
- **已装核心科学计算与 AI 栈**：`numpy 2.3.5`、`pandas 2.2.3`、`scipy 1.17.1`、`pyarrow 24.0.0`、`scikit-learn 1.9.1`、`statsmodels 0.14.6`（自带 Newey-West HAC t 检验）、`numba 0.65.1`、`torch 2.13.0+cu130`（原生支持本机 RTX 5060 CUDA！）
- **各期增量依赖（极轻）**：
  - Q1 必装：`duckdb`、`polars`（Python 3.13 Windows 原生 wheel）；
  - Q2 增量：**无**；
  - Q3 增量：`cvxpy`（+ `clarabel`/`highs`）；
  - Q4 增量：`lightgbm`、`shap`（可选 `xgboost`/`catboost`；`torch` 与 `scikit-learn` 均已就绪）；
  - Q5 增量：**无**（`numba 0.65.1` 已就绪）。

---

## 三、存储选型结论：SQLite + Parquet + DuckDB/Polars vs MySQL（[ADR-17](../04-decisions-and-glossary.md)）

**结论**：个人本地量化工作站**严禁盲目引入 MySQL/PostgreSQL**；现代列式嵌入组合 **SQLite + Parquet + DuckDB/Polars** 在性能、占盘、零服务运维与 PIT `ASOF JOIN` 上全面占优。

| 维度 | MySQL / PostgreSQL（行存 OLTP） | SQLite + Parquet + DuckDB/Polars（列存 OLAP 嵌入组合） |
| :--- | :--- | :--- |
| **与 `QDCData` 衔接** | 需重型 ETL 复制 30 GB+ 数据，占盘膨胀 5×–10× | **零拷贝只读直查 `D:\数据\QDCData` 全部 109 SKU**，补年卷即刻热生效 |
| **横截面宽表扫描 & PIT 对齐** | 扫整行 B-Tree，无原生 `ASOF JOIN`，慢 10×–50× | Parquet 列裁剪 + SIMD 多核 + 原生 `ASOF JOIN`，全市场单因子 1–5 秒级 |
| **系统复杂度** | 需常驻数据库服务、连接池、账号与备份维护 | **零常驻服务进程**，纯进程内嵌入库，单目录可控备份 |
| **元数据事务** | 强项 | SQLite WAL 对个人工作站注册表/账本已是毫秒级 ACID |

### 统一三层存储落盘拓扑（`D:\数据` 归口）
1. **Layer 0（只读源湖）**：`D:\数据\QDCData`（永久只读，零写入红线）；
2. **Layer 1（派生列式湖，新增 `SERENDIPITY_QUANT_LAKE_ROOT` 默认 `D:\数据\SerendipityDATAbase\quant_lake\`）**：
   - `pit_panels/{year}.parquet`：按年分区日频标准 PIT 面板（后复权 OHLCV + 45 列估值 + PIT 财报/一致预期 + 申万历史行业 + 宽基权重 + 可交易掩码）；
   - `factors/{factor_id}/{version}.parquet`：计算后因子矩阵缓存 `(trade_day, instrument_id, raw_value)`；
   - `runs/{run_id}/{equity,positions,trades,blocked_orders}.parquet`：回测与模拟盘明细流水（绝不塞爆 SQLite）；
   - `models/{model_id}/{version}/`：Q4 机器学习/深度学习模型权重与 SHAP 归因产物。
3. **Layer 2（轻量双 SQLite）**：
   - `D:\数据\SerendipityDATAbase\qdc_market.sqlite`：保持精简专供主观 Web 点查，**不再灌入全量量化宽表或分钟线**；
   - `D:\数据\SerendipityDATAbase\serendipity_app.sqlite`：在 `v2/db/schema_app_core.sql` 新增轻量 `quant_*` 元数据表（因子/策略注册簿、版本 DAG 血缘、预处理模板、Trial Counter 实验审计账本、盘后模拟组合与调仓记录）。

---

## 四、七层业务架构全景与 6 处实证校准（`设计预期`）

### 4.1 七层核心能力摘要
1. **L1 · PIT 多频与另类数据底座**：DuckDB 零拷贝整合 `QDCData` 与 Serendipity 主观图谱/冻结新闻/市场环境温度计；由 `DataPanelProvider` 统一归一化主键与口径（`cn_index_cons` 上月末前向填充；`cn_tick` 无五档盘口，仅算主买/主卖成交失衡）。
2. **L2 · 5 入口因子注册中心与未来函数安检门**：
   - ① **QDC 原生基准因子目录**（零重算直挂 300+ 基准因子，并预置 **8 大 Lite-Barra 风格因子**：Size / Beta / Momentum / Residual Volatility / Value(BP) / Liquidity(Turnover) / Growth / Earnings Yield）；
   - ② **表达式 DSL 因子**（60+ 时序/横截面向量化算子 + 即时试算）；
   - ③ **Python 代码因子**（[ADR-18](../04-decisions-and-glossary.md)：**独立 Python 子进程隔离 + 只读 `DataAPI` + 超时/内存熔断 + AST 危险操作预检** + SHA-256 不可变版本）；
   - ④ **外部预计算因子导入**（面向付费因子库/论文 Parquet/CSV）；
   - ⑤ **Serendipity 特色衍生模板**（产业链邻接动量溢出、正向新闻催化密度、东财板块领涨扩散分）；
   - 每条因子配 **付费库/论文溯源档案卡**、生命周期状态机（`draft → testing → validated → production_paper → deprecated`），入库前强制过 **截断微扰未来函数检测**、覆盖率分布体检与现有库相关性去重预警。
3. **L3 · 横截面预处理与 Alphalens 级单因子检验室**：可复用预处理模板（宇宙过滤、MAD/3σ/分位数去极值、NaN 显式策略、申万历史行业 + 市值 + Lite-Barra 8 风格 OLS 中性化、Z-Score/Rank/Rank-Gaussian 标准化）；输出 Normal/Rank IC、ICIR、Newey-West t/p、多持有期衰减、5/10 组分层净值与单调性、换手与 0–30 bps 成本衰减、**按市场环境温度计切片**、相关性热力图与事件研究（CAR）。
4. **L4 · 多因子合成、金融 ML/GPU 深度学习与专业组合优化**：
   - 线性/正交合成（等权、滚动 IC/ICIR、半衰期、对称/施密特正交）；
   - 防泄漏金融 ML（Rolling/Expanding + Purged & Embargoed CV、Ridge/Lasso、LightGBM/LambdaRank/SHAP）与 **RTX 5060 CUDA 深度学习轨道**（MLP/GRU/Transformer/产业链 GAT）+ 可选 GP 符号回归；
   - 组合优化器：规则权重 + Rank Buffer 缓冲带、`CVXPY` MVO 指数增强（基于 Lite-Barra 协方差 + Ledoit-Wolf 收缩）、Risk Parity / HRP、**Black-Litterman 主客观融合**（把主观翼领域/新闻/人工观点编码为 `Views + Ω`）与市场温度计仓位缩放器。
5. **L5 · 策略注册中心与双引擎回测**：支持 **声明式管道策略（No-Code）**、**Python 事件驱动策略 SDK**（`initialize / before_trading_start / handle_bar / after_trading_end`）与 **Multi-Pod 多策略组合**，维护 `Data → Factor(vN) → Model → Strategy(vM) → Run → Paper` 完整血缘；双引擎覆盖 **极速向量化** 与 **A 股高保真事件撮合**（T+1、100 股整手、真实 `cn_limit_flag` 涨跌停价阻断与一字板拦截、停牌顺延、分红送转、参与率上限、平方根市场冲击、真实税费与受阻委托审计日志）。
6. **L6 · 学术级防过拟合与深度归因**：**Sample-Adequacy Guard（[ADR-19](../04-decisions-and-glossary.md)）**、不可篡改 **Trial Counter**、**DSR**、**CPCV & PBO**、Walk-Forward 与二维参数热力图、Block Bootstrap 与压力测试；**Lite-Barra 8 风格 + 申万行业 WLS 归因**、**Brinson 归因**、**资金容量曲线（50 万 → 5 亿）**、2–5 次运行同图 SVG 叠加对比与逐笔流水穿透。
7. **L7 · 盘后模拟盘（Paper Trading）与研究沉淀**：严守「非自动下单、自动调度默认关闭」红线，手动联动 `qdc_eod_update` 一键推进当日记账，产出次日建议调仓清单、追踪回测 vs 模拟盘执行偏差（Implementation Shortfall），并提供纯前端剪贴板 Obsidian 研报卡片导出（零自动写盘）。

### 4.2 面向多类型策略的 4 套「留口子」抽象契约（Q1 固化）
1. **`DataPanelProvider`**：统一 `(ts, asset_class, instrument_id)` 主键，支持 `asset_class ∈ {cn_stock, cn_etf, cn_cb, cn_index, cn_future, cn_option}` 与 `freq ∈ {1d, 5m, 1m, event, macro}`。
2. **`FactorSpec`**：显式声明 `input_freq`（含 `1m_to_1d`）、`asset_scope`、`compute_mode`（5 入口）与 `output_granularity`（横截面/板块/择时序列）。
3. **`StrategyContract`**：所有策略统一输出标准化目标指令流 `TargetIntent(trade_day, asset_class, instrument_id, target_weight | target_qty, side, order_type, urgency, reason)`。
4. **`ExecutionModel`**：按 `asset_class` 插拔交易规则器（Q2 先实现 `AStockExecutionModel`，Q5 无缝挂载 `ETFExecutionModel`、`CBExecutionModel`、`FuturesExecutionModel`）。

---

## 五、Q1 → Q5 分期路线图与配套施工 SOP 索引（`设计预期`）

为兼顾工程内聚度与分阶段 `/goal` 执行节奏，Q1–Q5 拆分为 **3 份正式施工 SOP** 依次推进：

| 里程碑 | 归属施工 SOP | 分包结构 | 点亮前端 Tab（`/?view=quant`） | 计划收口标签 |
| :--- | :--- | :--- | :--- | :--- |
| **Q1 + Q2（联程）** | [13 · Q1–Q2 底座、因子与双引擎回测 SOP](13-quant-studio-q1-q2-foundation-and-backtest-sop.md) | `Q1A–Q1D` + `Q2A–Q2D`（8 包） | 导航方案 B + **Tab 1 因子库与注册台**、**Tab 2 单因子检验室**、**Tab 3 策略库与构建器**、**Tab 4 回测实验室** | `v2.4-quant-core` |
| **Q3（独立）** | [14 · Q3 组合优化、深度归因与盘后模拟盘 SOP](14-quant-studio-q3-optimization-attribution-and-paper-sop.md) | `Q3A–Q3E`（5 包） | **Tab 5 防过拟合与归因**、**Tab 6 盘后模拟盘**（全 6 Tab 闭环完成） | `v2.5-quant-pro` |
| **Q4 + Q5（联程）** | [15 · Q4–Q5 金融 AI/GPU 与多频多资产插件 SOP](15-quant-studio-q4-q5-ai-ml-and-multi-asset-sop.md) | `Q4A–Q4D` + `Q5A–Q5D`（8 包） | AI/ML 模型工坊、RTX 5060 CUDA 深度学习、Multi-Pod、分钟/逐笔因子、Event Study(CAR)、ETF/转债/期货对冲扩展 | `v2.6-quant-frontier` |
