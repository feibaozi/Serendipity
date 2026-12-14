# 07 · QDC 统一业务数据库 v2 与各业务模块对齐蓝图

> **文档角色**：下一阶段工程落地的**顶层架构蓝图**（以 QDC 统一数据库为核心主线，指导各业务模块口径对齐与分阶段改造）  
> **制定与实测日期**：2026-12-09  
> **前置决策来源**：用户已正式确认的 4 项战略边界（见第一节），并经本地只读实测 `D:\数据\QDCData` 与源码核验支撑。  
> **性质说明**：本文为**待审阅与分阶段执行的工程蓝图**，本身不代表已执行数据清理、数据库建表或代码切源。

---

## 一、战略定位与四大已拍板边界

本蓝图彻底终结“新 QDC 数据库迁就旧多源表结构与旧开发数据”的过渡困境，确立**“QDC 单一事实底座优先，早期业务模块向新数据库口径对齐”**的新开发范式：

1. **明确保留与保护清单**：
   - **永久只读保护**：本地源盘 `D:\数据\QDCData`、个人知识主库 `D:/个人知识库`、原始审计证据 `v2/docs/audits/` 与 `v2/docs/evidence/`。
   - **保留并复用**：现有领域配置（`config/domains/*.yaml`、`config/chains/*.json`）、全局标准对象图谱（`standard_object_v2`、`domain_node_binding_v2`、`object_profile_snapshot_v2`、`object_navigation_card_v2`、`object_facet_embedding_v2`、`matching_network_snapshot_v2`）以及近期新建的**新闻筛选/轻导航工作流**与**单 Agent 量化研究实验室**。**原 `data/serendipity_v2.db`（约 40GB）全程只读留作参考，不再作为新架构写端；全新的精简业务应用库 `serendipity_app.sqlite` 与 `qdc_market.sqlite` 统一放置于 `D:\数据\SerendipityDATAbase\`，通过一次性白名单脚本从原库只读选择性迁移上述保留资产。**
   - **保留回测复盘独立职责**：回测复盘服务于“规则化/静态篮子历史检验”，与聚焦“用户开放观点自主验证”的单 Agent 实验室职责不同，**保留并直接升级对接 QDC 新底座**（补齐复权因子与真实涨跌停/ST/停牌约束）。
   - **多 Agent 协同保持封存隔离（不删除）**：保留全部多 Agent 代码与历史工作区，通过显式隔离开关彻底解除对主服务启动的影响（详见 1.1 节）。
2. **明确允许彻底解耦（必要时可删除重建）**：
   - 历史开发测试阶段产生的**研究事件、个股/题材/信号评分、点时快照、旧多源历史事实与补数作业记录**，不再作为新数据库与新版业务模块的兼容包袱。
3. **正式拍板 QDC 新闻口径**：
   - **日级或未知时区 QDC 新闻允许进入盘后轻导航与对象消费**（显式标注 `precision='day'` / `intraday_usable=False`）；
   - **严格盘中/盘中回测用途继续保持硬阻断**，绝不补午夜伪造盘中首发时刻。
4. **局部缺失与三时间口径不变**：
   - 继续严格执行 [ADR-01](../04-decisions-and-glossary.md)（平台更新日 / 数据所属日 / 市场可见时间分离）与 [ADR-02](../04-decisions-and-glossary.md)（局部缺失逐项标示、不静默造值、不阻断无关数据）。

### 1.1 关于“多 Agent 协同是否影响平台正常运行”的源码实查结论
经核查 `v2/backend/app/main.py:40-55,96-99` 与 `v2/backend/app/api/research_team_worker.py:2055-2076`：
- **现状**：业务与文档上多 Agent 确已封存（外发与提案直发默认 403/关闭，不会破坏普通业务页）；**但尚未与主进程完全物理隔离**——`create_app()` 默认挂载了 `lifespan=research_lifespan` 与 4 个多 Agent 路由模块（112 个端点）。只要不带 `--lifespan off` 正常启动 `8703`，FastAPI 每次都会在后台启动 `team-review-worker` 与 `result-review-worker` 两个每 1 秒轮询一次的后台线程。
- **蓝图隔离方案（零删除、零影响）**：完整保留所有多 Agent 源码与封存包不动，在 `main.py` 增加显式环境变量开关 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT`（默认关闭 `0`）。默认状态下 `create_app()` **不挂载 `research_lifespan`、不注册 4 组多 Agent 路由、不启动任何轮询线程**；未来如需回查历史多 Agent 现场，显式配置 `=1` 启动即可 100% 恢复。

---

## 二、本地 `D:\数据\QDCData` 实测盘点与关键突破（2026-12-09）

本次对本地 `D:\数据\QDCData` 做了纯只读全盘探测（共发现 **109 个数据集**），取得 **5 项颠覆旧认知的一手实证**：

### 2.1 `cn_daily_full.amount` 单位实证确认为「元（`yuan`）」
抽取 3 只跨数量级价位股票（`600519.XSHG` ~1300 元、`000001.XSHE` ~12 元、`300750.XSHE` ~350 元）2026-09-01~09-07 连续 5 个交易日（共 **15/15 样本**），在字典明文确认 `volume` 为「股」的前提下验算 `amount / volume`：

| 样本 | 日期 | `[low, high]`（元） | `volume`（股） | `amount` | `amount / volume` | 落入当日高低价区间 |
|---|---|---|---|---|---|---|
| `600519.XSHG` | 2026-09-01 | `[1286.10, 1307.99]` | 3,266,400 | 4,242,440,960.0 | **1,298.81** | ✅ 15/15 命中 |
| `000001.XSHE` | 2026-09-01 | `[11.65, 11.96]` | 152,316,400 | 1,807,254,400.0 | **11.87** | ✅ 15/15 命中 |
| `300750.XSHE` | 2026-09-01 | `[358.03, 363.56]` | 19,808,600 | 7,129,757,184.0 | **359.93** | ✅ 15/15 命中 |

**结论**：`cn_daily_full.amount` 单位确凿为 **元（`yuan`）**，可直接更新 `first-contract.md` 证据并在新库中启用标准 `amount` 字段，一次性解除市场宽度成交额、流动性因子与个股/回测金额指标的全部阻塞。

### 2.2 核心业务数据域实测覆盖与体积（2026-12 已全部更新至 `2026-12-08`）

| 源数据集 | 文件数与总大小 | 实际覆盖范围 | 关键字段与实测发现 |
|---|---|---|---|
| `cn_governance/listing_identity` | 1 卷 / ~1MB | 全量 **6,034 条**上市身份 | 含 `symbol, code6, name, market, listing_date, predecessor_symbols`，可直接替代旧 `stock_basic_v2` |
| `trade_calendar` | 1 卷 / 0.4MB | 106,781 行 | 含 `exchange, cal_date, is_open, pretrade_date, nexttrade_date, confirmed` |
| `cn_daily_full` | 12 卷 / **23.3MB** | `2026-01` ~ **`2026-12-08`** | 全年全市场仅 23.3MB（12 月 6 日 33,922 行），SQLite 全量入库极轻极快 |
| `cn_adj_factor` / `cn_suspend` / `cn_st` | 各 1 卷 / 合计 **0.9MB** | 74,395 / 60,553 / 1,490 行 | 复权因子、停复牌区间、ST 区间全齐备，体积不足 1MB |
| `cn_limit_flag` & `cn_limitupdown_1d` | 25+12 卷 / 24.8MB | `2026-01` ~ **`2026-12-08`** | 含 `trading_state, close_limit_up/down, touched_up/down, limit_up_time, board_start_time, limit_up_streak`——**原生替代旧涨跌停/炸板表并支撑真实回测约束** |
| `cn_index_1d` & `cn_index_cons` | 12+1 卷 / 5.9MB | `2026-01` ~ **`2026-12-08`** | **554 个指数**（含 `000001.XSHG`、`000300.XSHG`、`399006.XSHE`；注：**不含 `000985`**，旧信号回放默认基准需切为 `000300.XSHG`）+ 70.7 万行成分权重 |
| `cn_board`（18 子目录）& `cn_sw_index` & `cn_industry_tdx` | 123+30+1 卷 / 275.7MB | `2026-01` ~ **`2026-12-08`** | `dc_daily` 含 **1,094 个东财板块**（12 月 6,544 行）；同步具备 `dc_index/dc_member`、同花顺、通达信与申万行业估值及 5,623 股三级行业映射 |
| `cn_valuation_1d` | 12 卷 / 296.3MB | `2026-01` ~ **`2026-12-08`** | 45 列（市值/流通市值/总股本/流通股本/PE_TTM/PB/PS_TTM/PEG 等），12 月 33,922 行 |
| `cn_mainflow_1d` | 12 卷 / 38.8MB | `2026-01` ~ **`2026-12-08`** | 15 列（主力/超大单/大单/中单净流入额与占比），12 月 33,459 行 |
| `cn_financial_indicator` & `cn_fin_statements` | 3+29 卷 / 158.3MB | `2026-03/06/09`（三大表至 2024~2026-09） | **关键纠偏**：`2026-09` 已达 **6,979 行**，其中 **5,684 行（81.4%）精准匹配全市场上市 A 股**（其余 ~1,295 行为 `.NQ` 新三板），自带 `REPORT_DATE`、`NOTICE_DATE`、`UPDATE_DATE` |
| `imai_news`（另含 `news_cctv` / `news_flash`） | 2 卷 / 199.1MB | `2026` 全年 95.6 万条；`2026-12` **29,551 条** | 5 源（`sina 15,642 / em 6,071 / cls 3,889 / ths 3,850 / cctv 99`）；`second 29,452 / day 99`；自带 `available_date`、`available_time`、`available_rule`、`is_repost`（内置去重） |
| `global_index_1d` / `us_futures_1d` / `cmo_commodity` / `cn_macro_monthly` | 合计 17 卷 / 6.7MB | 覆盖全历史 | 可原生承接原海外商品与宏观事实模块 |

---

## 三、QDC 统一业务数据库 v2 架构与物理分库设计

### 3.1 设计原则：三层分离、单库统一、拒绝碎片试点文件
前期为了局部验证，产生了 `daily-pilot.sqlite`、`reference-pilot.sqlite`、`board-current.sqlite`、`valuation`、`mainflow`、`financial` 等分散试点库。进入正式底座搭建后，采用**“两库一直读”清晰物理架构**：

```mermaid
flowchart TB
    QDC["D:\数据\QDCData (109 数据集 · 全程只读)"]

    subgraph SYNC["统一增量发布编排 (qdc_platform_sync)"]
        IMP["分卷双 SHA-256 校验 · 身份规范化 · 单位转换 · 短事务提交"]
    end

    subgraph DB1["库 A：D:\数据\SerendipityDATAbase\qdc_market.sqlite（统一市场与参考事实库）"]
        M1["元数据与水位：dataset_publication · product_pointer · consumer_pending"]
        M2["治理与参考：instrument_identity · trade_calendar · stock_adj_factor · stock_suspend · stock_st"]
        M3["行情与状态：stock_daily (含元amount) · index_daily · stock_limit_status"]
        M4["板块与行业：board_directory · board_daily · board_member_set / board_member · stock_industry"]
        M5["估值/资金/财务：stock_valuation_daily · stock_mainflow_daily · stock_financial_current"]
        M6["海外宏观：overseas_daily (global_index / us_futures / cmo_commodity / cn_macro)"]
    end

    subgraph DB2["库 B：D:\数据\SerendipityDATAbase\serendipity_app.sqlite（精简业务应用库 · 选择性迁移）"]
        A1["【选择性迁移保留】全局标准对象图谱 · 母画像 · 简卡 · 分面向量 · Revision"]
        A2["【选择性迁移/新接】新闻工作流 (news_policy_raw_v2 · qdc_news_* · event_profile · screening · navigation · research · 路由设置)"]
        A3["【全新空建】研究事件与复权篮子结算 · 静态/规则回测记录 · 简报点评 · LLM 审计与任务调度"]
    end

    REF["原 data/serendipity_v2.db (~40GB)<br/>【全程只读留作参考 · 零修改】"] -.->|"一次性白名单选择性迁移"| DB2

    subgraph PARQ["直读层：QDC Parquet 按需列式投影（不重复入 SQLite）"]
        P1["stocks_1m..60m · cn_tick · cn_futures_* · cn_factor_daily (833MB) · cn_fin_statements (282列)"]
    end

    QDC --> SYNC --> DB1
    QDC -->|imai_news 增量导入| A2
    QDC -->|PyArrow 投影直读| PARQ

    DB1 -->|统一只读查询层| MKT["M1 市场跟踪 / 板块异动 / 简报"]
    DB1 -->|统一只读查询层| STK["M4 个股评价 v3 / 研究结算 / 回测复盘"]
    DB1 -->|身份锚定| A1
    DB1 -->|发布版目录 & 快照| LAB["M5 单 Agent 研究实验室"]
    PARQ --> LAB
    DB1 -->|固定图服务| OBS["M6 Obsidian 个人知识主库"]
    PARQ --> OBS
    A1 --> MKT
    A2 -->|只读投影| MKT
    A2 -->|只读投影| STK
```

### 3.2 `qdc_market.sqlite` 物理表结构规划（100% 沿用 Append-Only 修订与水位纪律）

将现有 `v2/backend/app/platform_data/` 升级收敛为同一份 `qdc_market.sqlite`（启用 `PRAGMA journal_mode=WAL`、`PRAGMA foreign_keys=ON`，读端强制 `?mode=ro`），全市场 2026 年核心 10 域入库总计预估 **0.8–1.8 GB**（远小于原 40GB 旧主库）：

| 表组 | 核心表与主键设计 | 对应 QDC 源 | 关键口径与索引 |
|---|---|---|---|
| **1. 发布与水位** | `dataset_publication(id PK, domain, batch_key UNIQUE, fingerprint, manifest_json, source_min_day, source_max_day, published_at, inserted, revised, unchanged)`<br>`product_pointer(product_id PK, domain, purpose, definition_json, publication_id FK, pause_reason, enabled)`<br>`consumer_pending(domain, publication_id, acknowledged_at)` | 平台自维护 | 任意时刻一键回答：各域**平台更新日**、**事实最新日**、**覆盖范围**、**是否暂停** |
| **2. 身份与日历** | `instrument_identity(instrument_id, publication_id, code6, market, name, listing_date, status, predecessor_json)`<br>`trade_calendar(exchange, trade_day, publication_id, is_open, pretrade_day, nexttrade_day, confirmed)` | `listing_identity`、`trade_calendar` | 唯一权威身份（`600519.XSHG` 等，附 `code6+market` 索引），严禁裸 6 位跨市场合并 |
| **3. 复权/停牌/ST** | `stock_adj_factor(instrument_id, effective_day, publication_id, hfq_factor)`<br>`stock_suspend(instrument_id, start_day, publication_id, resume_day)`<br>`stock_st(instrument_id, start_day, publication_id, end_day)` | `cn_adj_factor`、`cn_suspend`、`cn_st` | 区间左闭右开；取代旧 `stock_master_history_v2` 复杂回填链，实时拼出任意日交易约束 |
| **4. 个股与指数日线** | `stock_daily(instrument_id, trade_day, publication_id, open, high, low, close, volume_shares, amount_yuan)`<br>`index_daily(index_code, trade_day, publication_id, open, high, low, close, volume, amount)` | `cn_daily_full`、`cn_index_1d` | 建 `(trade_day, instrument_id)` 与 `(instrument_id, trade_day)` 双索引，兼顾单股序列与全市场截面；**`amount_yuan` 正式启用元单位** |
| **5. 涨跌停与炸板** | `stock_limit_status(instrument_id, trade_day, publication_id, trading_state, close_limit_up, close_limit_down, touched_up, touched_down, pct_chg, limit_up_streak, tag, sector)` | `cn_limit_flag` + `cn_limitupdown_1d` | 支撑市场宽度真实涨跌停/炸板聚合，以及回测真实涨跌停执行检查（替代 9.8% 代理） |
| **6. 板块与行业** | `board_directory(system, board_code, trade_day, publication_id, name, classification, directory_pct)`<br>`board_daily(system, board_code, trade_day, publication_id, close, price_pct, volume, amount)`<br>`board_member_set` + `board_member`、`stock_industry(instrument_id, publication_id, l1_name, l2_name, l3_name, sw_code)` | `cn_board/dc_{index,daily,member}`、`cn_industry_tdx`、`cn_sw_index`（可选） | 东财 1,094 板块一等接入；`directory_pct` 与 `price_pct` 分列；局部缺失分母明确 `expected_member_count=NULL` |
| **7. 估值与主力资金** | `stock_valuation_daily(instrument_id, trade_day, publication_id, close, pe_ttm, pb, ps_ttm, market_cap, circulating_market_cap, total_shares, circulating_shares)`<br>`stock_mainflow_daily(instrument_id, trade_day, publication_id, main_net_amount, main_net_ratio, mega_net_amount, mega_net_ratio, large_net_amount, large_net_ratio)` | `cn_valuation_1d`、`cn_mainflow_1d` | 沪深北 A 股按身份准入（拒 B 股）；金额统一元、占比 `%`；标 `time_mode='current_revision'` |
| **8. 当前财务指标** | `stock_financial_current(instrument_id, report_period, publication_id, report_type, notice_date, update_date, currency, listed_at_report_date, sales_gross_margin_pct, sales_net_margin_pct, debt_to_assets_pct, total_operating_revenue_yoy_pct, parent_netprofit_yoy_pct, weighted_roe_pct)` | `cn_financial_indicator`（过滤 `.SH/.SZ/.BJ` 剔除 `.NQ`） | 覆盖全市场 5,684 家 A 股；保留 `notice_date` 供研究与回测校验；不再往旧 `roe` 硬塞 |
| **9. 海外与宏观** | `overseas_market_daily(category, symbol, trade_day, publication_id, name, close, value, unit)` | `global_index_1d`、`us_futures_1d`、`cmo_commodity`、`cn_macro_monthly` | 统一承接每日简报与知识库海外上下文 |

### 3.3 统一日更与读取约定
- **统一同步入口 `qdc_platform_sync`**（CLI + 现有 `/api/v2/scheduler/runs` 显式任务）：一次调用按依赖顺序执行 `身份/日历 → 复权/ST/停牌 → 个股/指数日线 → 涨跌停 → 板块 → 估值/主力资金 → 财务 → 海外 → imai_news`，自动跳过未变化分卷（按 SHA-256 幂等复用），单域失败或半文件仅隔离该域、**不阻断其余独立域发布**。
- **读取层统一收口**：新增统一只读门面 `v2/backend/app/platform_data/query_facade.py`，所有业务模块（市场/个股/结算/回测/图谱）统一从该门面获取固定发布视图与水位元数据，彻底告别业务代码里散落的旧 `stock_daily_v2` 直读 SQL 和隐式联网回退。

---

## 四、各业务模块与新数据库对齐改造明细

### M1 · 市场跟踪、机会发现与每日简报
- **市场宽度与市场环境**：新建 `market_breadth_qdc` 与 `market_environment_qdc` 计算器，直接从 `qdc_market.sqlite` 的 `stock_daily` + `stock_limit_status` + `trade_calendar` 聚合全市场上涨/下跌/真实涨跌停/真实炸板与**元口径成交额**，彻底弃用旧 `stock_daily_v2` 多源基线链。
- **异动雷达与板块发现**：
  - 解除 `api/market_discovery.py` 中 `/anomalies`、`/anomaly-snapshots`、`/historical-evaluation*` 的 `pattern="^choice/sector$"` 硬锁，升级支持 `sector_source_id="eastmoney"`（默认）与 `"choice/sector"`（可选兼容）；
  - 东财 1,094 板块异动直接消费 `board_daily`（`price_pct` / 成交额）+ `board_member` 左接 `stock_daily` + `stock_mainflow_daily`；历史名单分母未知时沿用 2026-12-09 局部缺失口径，明确标为“已观测成员统计”，不隐藏板块走势。
- **每日简报**：直连 `qdc_market.sqlite` 输出市场全景 + 东财板块走势 + 已保留的两域图谱/新闻只读投影 + 平台更新日/覆盖水位（已修复的越界局部降级与前端草稿日期控件直接沿用）。

### M2 · 领域配置与全局标准对象图谱（核心保留 + 轻量对接）
- **100% 保留**：现有 `ai_server`、`data_center_infrastructure` 领域 YAML/产业链 JSON，及主库中的 90 标准对象、57 绑定、196 边、90 简卡、363 分面向量与 revision 2 快照。
- **轻量对齐**：将 `domains/securities.py`（建域证券核验）与 `object_graph/stock_preparation.py`（个股末端锚定）的数据来源从旧 `stock_basic_v2` 切换为 `qdc_market.sqlite:instrument_identity`（6,034 条上市身份），确保新旧领域共享同一标准证券 ID（`600519.XSHG`）。

### M3 · 新闻与事件分析（落地已批准的盘后日级口径，打通包 8）
- **落地已批准新口径**（修改 `platform_data/news_import.py` 与 `news_policy/batch.py`）：
  - **精确模式（盘中 / 严格盘中回测）**：维持现行硬守卫，仅允许带明确时区的 `second` 级且满足 `available_time <= cutoff` 的材料；
  - **盘后日级模式（默认日常题材研究，`mode="eod_research"`）**：允许 `imai_news` 中 `publish_precision='day'` 或未知时区材料以 `available_date`（遵循 `imai_news` 自带 `available_rule` 如 `date_only->T+1`、`afterclose->T+1`）放行进入 `source_low` → DeepSeek 筛选 → 轻导航 → 对象投影与报告，同时在表与前端**强制标注 `intraday_usable=False`（仅限盘后日级研究，不用于盘中时序）**。
- **增量摄取优化**：利用 `imai_news` 自带的 `is_repost=False` 与 `source` 分类（优先 `cls / em / ths / cctv`，按需控制 `sina` 量级）实现可控低成本日常增量入库，彻底绕过失效的 Relay 404 端点。

### M4 · 个股评价、研究跟踪与回测复盘（保留回测，全面对齐 QDC 原生口径）
- **个股评价 v3（`stock_fact_rule_v3`）**：
  - 放弃向旧 `stock_fact_rule_v2` 7 因子字段硬凑；直接以 `qdc_market.sqlite` 原生 5 域构建清晰可解释的新版个股评价：
    1. **量价趋势与流动性**（`stock_daily` 含元成交额 + `stock_adj_factor` 复权收益率）；
    2. **估值水位**（`stock_valuation_daily`：`pe_ttm / pb / 流通市值 / 自算流通换手率`）；
    3. **主力资金流向**（`stock_mainflow_daily`：主力/超大单/大单净额与占比，不再强求全档净额）；
    4. **财务质量**（`stock_financial_current`：毛利率、净利率、负债率、营收总同比、归母净利同比、加权 ROE，标明 `notice_date` 与 `current_revision`）；
    5. **交易状态与风控提示**（`stock_st`、`stock_suspend`、`stock_limit_status` 实时判断，**彻底取消对旧 `market_universe_snapshot_v2` 的强耦合**）。
  - 精简重叠规则分：对外主推**“个股事实画像 + 简明综合排序分 + 领域显式研究适配分”**，砍掉冗余中间分。
- **研究事件与篮子结算**：
  - 允许清空旧开发期脏研究事件后从干净起点运行；
  - 新结算器直接消费 `qdc_market.sqlite` 的 `stock_daily` + `stock_adj_factor`（**默认支持前/后复权收益，消除除权除息失真**）+ `index_daily`（默认基准 `000300.XSHG`）。
- **回测复盘（明确保留并升级对齐）**：
  - 保持“规则化/静态篮子历史检验”独立定位（与单 Agent 观点探索互补）；
  - 解除对旧 `BACKTEST_A` 历史宇宙回填作业与委托事实表的强绑定，改由 `qdc_market.sqlite` 直接提供：① **当日合法可交易股票池**（`instrument_identity.listing_date <= day` 且不在停牌/已退市集合）；② **复权价格选项**（`pricing_mode: "hfq" | "raw"`，基于 `stock_adj_factor`）；③ **真实 A 股执行约束**（直接读取 `stock_limit_status` 的 `close_limit_up/down`、`touched_up/down` 与 `stock_st`、`stock_suspend`，替代 9.8% 粗略代理）；④ **基准收益**（`index_daily` 的 `000300.XSHG` / `000001.XSHG` / `399006.XSHE`）。

### M5 · 单 Agent 研究实验室 + 多 Agent 物理隔离
- **多 Agent**：不删代码，加 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT` 默认 `0` 彻底脱离 `main.py` 路由与后台线程。
- **单 Agent**：将 `published_daily_catalogue` / `prepare_dataset` / `materialize` 升级指向统一 `qdc_market.sqlite`（同时继续支持原生 Parquet 直读高频与宽表）；完成一次获批计划驱动“发布版进正式 Docker 容器计算”验收；将 `single_agent_web` 接入主前端 `/?tool=research-lab`（取代旧多 Agent 入口）。

### M6 · Obsidian 个人知识主库
- 维持 `D:/个人知识库` 绝对保护、单向受控与手动节奏；`scripts/obsidian_market/live_chart.py` 的 `published_daily` 绑定切换至 `qdc_market.sqlite`，并完成 Obsidian 1.15.1 应用内嵌验收（收口包 9）。

### M7 · 可视化工作台与系统管理
- 可视化工作台保持纯只读架构不变，无缝继续投影已保留的两域图谱与 `imai_news` 新闻流水线；
- 系统管理收口为四大核心面：**① QDC 同步与发布中心**、**② 数据水位与局部缺失看板**、**③ 新闻工作流与 LLM 路由**、**④ 标准对象图谱维护**；后续每改造一个前端页对接新库，顺手把该页状态逻辑从 8,419 行 `main.tsx` 拆进对应 `features/`。

---

## 五、分阶段可执行施工路线图（Phase 0 ~ Phase 4）

| 阶段 | 核心目标 | 关键交付与验收标准 | 是否需额外授权 |
|---|---|---|---|
| **Phase 0<br>安全底盘与隔离收口** | 解除历史干扰，锁死 `amount=yuan` | ① 确认/建立 Git 基线；<br>② `main.py` 加入 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=0` 物理隔离多 Agent 路由与后台线程（不删代码）；<br>③ 将 15/15 `amount/volume` 实证写入 `first-contract.md` 锁定元单位；<br>④ 隔离浏览器复验已修复的包 7 简报日期控件与越界降级。 | 代码改动即可推进（若动 Git 需确认） |
| **Phase 1<br>统一双库成型与选择性迁移** | 建好 `qdc_market.sqlite` 与 `serendipity_app.sqlite` | ① 在 `D:\数据\SerendipityDATAbase\` 落地 `qdc_market.sqlite` 统一 schema、统一增量同步 `qdc_platform_sync` 与只读查询门面 `query_facade.py`，导入 2026 全年核心 9 域（先核心池后全市场）；<br>② 在同目录初始化全新的精简 `serendipity_app.sqlite`，从只读参考库 `data/serendipity_v2.db` 按白名单选择性迁移图谱/画像/简卡/向量/新闻路由与已冻结样本，逐表核对行数、外键完整性与哈希；<br>③ 原 `data/serendipity_v2.db` 全程零写入。 | 需你批准在 `D:\数据\SerendipityDATAbase\` 创建双库文件与切换配置开关 |
| **Phase 2<br>四大核心量化与发现模块全面对齐** | 市场/个股/结算/回测全部直连新库 | ① M1：QDC 市场宽度（真实涨跌停/炸板/元成交额）、市场环境、解除 `choice/sector` 硬锁接入 1,094 东财板块、每日简报直连；<br>② M4：重写 `stock_fact_rule_v3`（原生消费 QDC 5 域、摆脱旧宇宙表强耦合）、研究结算接复权与 `000300.XSHG`、回测复盘接 QDC 复权 + 真实涨跌停/ST/停牌；<br>③ 同步重构系统管理为 QDC 同步与水位看板，渐进拆分 `main.tsx`。 | 解耦/清理旧开发快照前逐项确认 |
| **Phase 3<br>新闻包 8 全链贯通与图谱锚定对齐** | 打通 QDC 新闻到两域图谱与报告 | ① 落地 `precision='day'` / 未知时区盘后放行（`intraday_usable=False`，严格盘中仍阻断）；<br>② 用 1–2 篇真实 `imai_news` 贯通“入库 → 源解析 v4 → 筛选 → 轻导航 → 两域对象投影 → 报告”（收口包 8）；<br>③ `domains/securities.py` 与 `stock_preparation.py` 切读 `qdc_market.sqlite:instrument_identity`。 | 触发真实模型小批验证前需确认样本条数 |
| **Phase 4<br>实验室融合、Obsidian 收口与旧债归档** | 完成全系统最终收口 | ① 单 Agent 实验室对接 `qdc_market.sqlite` 并经批准跑通一次发布版正式容器计算，接入主前端入口；<br>② Obsidian 1.15.1 完成 QDC 共享图内嵌验收（包 9）；<br>③ 按确认清单归档/清理旧开发期废弃表与多源补数入口。 | 正式计算启动与 Vault 操作按既有授权关口执行 |
