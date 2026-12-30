# 02 · 数据层架构、铺设标准、接口清单与特殊情况处理

> **文档角色**：全站数据架构、存储契约、后端完整 API 清单、核心实体关系图谱及异常处理标准（如需逐表查询 116 张活跃表全字段/索引及列式湖 100 列定义，见 [modules/10-data-layer-schema-dictionary.md](modules/10-data-layer-schema-dictionary.md)；如需查阅 6 大主战区加工指标公式与玻璃箱解读，见 [modules/11-metrics-and-glassbox-handbook.md](modules/11-metrics-and-glassbox-handbook.md)）  
> **核对日期**：2026-12-30（`v3.0-serendipity-os` 及盘面总控 M1-P1~P4 / 全站导航历史与保活 `N0–N4` / QDC 深度玻璃箱与外部参考 `E0–E7` + `EG1` / 券商研究所级投研终端升级 `R1–R6` / 通用多标的自由对比引擎与大盘指数叠加 `C1–C6` / 全站专业金融图表体系重构 `V1–V8` / 多日连续分时与分时多标的叠加 `M1–M4` / 一键单因子全维度体检与赛马 `QD1–QD4` / 量化机构级评测严谨性与组合升级 `QR1–QR6` / 因子角色分层、固化体检档案与 AI 全链路副驾闭环 `QF1–QF6` / 策略成熟精选分组、Multi-Pod 自动入库与安全删除护栏 / 自适应客观评价体系与 A 股历史剧本档案馆 `AE1–AE5` / 全站看盘自由度升级与多标的 K 线对比 `CK1–CK5` / **全站界面减负与 `04 个股验证 · 投资检验` 升级 `UD1–UD2` · `SV1–SV3`** 核实：D 盘统一双库 `qdc_market.sqlite` + `serendipity_app.sqlite` + `market_cockpit.sqlite` 6 表 + `quant_lake/` PIT / ETF 被动流 / 微观结构 6 特征、分离 Schema `schema_app_core.sql` **`89`** 核心表 / `schema_legacy_compat.sql` 74 兼容表、默认 **`397`** 活跃 `/api/v2` 路由）

---

## 一、数据层总体架构与存储拓扑

Serendipity V2 已完成 **“D 盘统一双库（`qdc_market.sqlite` 市场事实底座 + `serendipity_app.sqlite` 精简业务应用库）+ 原生 Parquet 承接高频与研究大样本”** 的生产切源架构（正式 `8703/5173` 通过 `.env` 配置启用；早期 `data/serendipity_v2.db` 旧库已于 2026-12-22 经用户授权退役删除，由 `D:\数据\SerendipityDATAbase\backups\` 切源备份与 `v3.0` 一键个人资产冷备替代）：

| 存储载体 | 实际路径 / 定位 | 规模与表数 | 读写归属与并发特征 | 核心职责 |
|---|---|---|---|---|
| **本地 QDC 源目录** | `D:\数据\QDCData`（可通过 `SERENDIPITY_QDC_ROOT` 覆盖） | 多市场 Parquet 分卷 + `数据字典.json` + `.sku.json` | **平台全程只读**（由外部下载器维护） | 统一市场原始观测源；读取前后均核对大小、mtime 与全文件 SHA-256 |
| **QDC 统一市场事实库（正式生效）** | `D:\数据\SerendipityDATAbase\qdc_market.sqlite`（经 `SERENDIPITY_MARKET_DB` 配置；旧 `*-pilot.sqlite` 保留只读留痕） | `platform_data/market_store.py` 统一 **9 核心域**（2026 全年 `6,050,032` 修订行 + 内容寻址板块成员表，约 1.56 GB） | 写路径单写者短事务 `BEGIN IMMEDIATE`（`platform_data/sync/` 7 子模块，经 `sync_engine.py` 兼容重导出）；读路径强制 SQLite URI `?mode=ro` + `PRAGMA query_only=ON`（`platform_data/queries/` 7 业务查询子模块含 `market_pulse.py` + `common.py`，经 `query_facade.py` 兼容重导出）；调度封装位于 `scheduler/qdc_runs.py` | 不可变发布批次（`dataset_publication`）、Append-Only 修订、产品指针（`product_pointer`）、证券身份/日历/复权/ST/停牌/股票日线（含已实证 `amount_yuan` 元口径）/指数/涨跌停/东财板块/估值主力/当前财务/海外宏观 |
| **盘面总控派生库（正式生效 · `EG1` 已同步）** | `D:\数据\SerendipityDATAbase\market_cockpit.sqlite`（经 `SERENDIPITY_COCKPIT_DB` 配置，约 604 MB） | **6 张业务表**（`cockpit_sync_watermark`、`market_daily_macro_panel`、`lhb_daily_detail`、`limit_ladder_daily`、`etf_daily_flow_panel`、`market_macro_erp_panel` `2,797` 行 `2016-01-04..2026-12-22`） | `PRAGMA journal_mode=WAL`；`market_cockpit/sync_engine.py` & `macro_erp.py` 增量同步，`queries.py` 只读查询 | 支撑盘面总控 4 子视图毫秒级查询（宏观股债 ERP 锚与利率/信用/中美利差、龙虎榜、连板天梯与 ETF 资金面板） |
| **V2 精简业务应用库（正式生效 · `EG1` + `R4` + `C1` 已补表；`V1` 待授权迁移）** | `D:\数据\SerendipityDATAbase\serendipity_app.sqlite`（经 `SERENDIPITY_APP_DB` 配置，约 1.77 GB；旧 `data/serendipity_v2.db` 已于 2026-12-22 退役删除，冷备见 `D:\数据\SerendipityDATAbase\backups\`） | 默认 `init_db()` 加载 `v2/db/schema_app_core.sql`（**89 张核心表**：含 28 张 S2 白名单表 + 35 张活跃运行表 + 20 张量化工作坊 `quant_*` 元数据/账本/模拟盘/AI/副驾表 + 1 张工作台个人自选池表 `user_watchlist_item_v1` + 2 张 `E0/E6` 个人备注与外部影响源气泡表 `user_research_note_v1`（`R4` 增量扩展 `thesis_json`）/`user_external_signal_link_v1` + 1 张 `R4` 自定义催化日历表 `user_catalyst_event_v1` + 1 张 `C1` 个人多标的对比方案表 `user_compare_preset_v1` + **1 张 `V1` 个人图表画线标注表 `user_chart_drawing_v1`**）；`v2/db/schema_legacy_compat.sql`（**74 张兼容表 + 1 视图**）仅开启 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=1` 或 `SERENDIPITY_INCLUDE_LEGACY_SCHEMA=1` 时按需加载，永不对既有库执行 `DROP TABLE` | `PRAGMA journal_mode=WAL`、`PRAGMA foreign_keys=ON` | 全局标准对象图谱（`revision 4`，196 条有向边全量补标 `role_type/polarity/lag`）、新文本筛选/轻导航/QDC 新闻双分支状态、研究事件/结算、回测、调度与审计、个人自选池、4 类主体个人研判备注/结构化证伪红线与外部影响源气泡、自定义催化日历、个人多标的对比方案、图表画线标注（`hline`/`trendline`/`price_note`）、量化工作坊元数据、不可变实验计数账本（`quant_trial_ledger_v1` 含防删触发器）、手工盘后模拟盘与 Q4/Q6 审计档案 |
| **量化派生列式湖（`v2.7` → `AE5` 生效 · 10 年 PIT）** | `D:\数据\SerendipityDATAbase\quant_lake\`（经 `SERENDIPITY_QUANT_LAKE_ROOT` 配置，严禁指向 `QDCData` 或 `D:\个人知识库` 内） | 分区 Parquet（`pit_panels/2017–2026.parquet` 共 **10 年 `2,424` 交易日 / `10,879,828` 行 / `1.96 GB`** + `etf_passive_flow/` + `microstructure/` 6 特征日频蒸馏 + `factors/style_*/v1.parquet` 8 大 Lite-Barra 风格 10 年缓存 + `factors/classic_*/v1.parquet` 12 个经典预制因子 + 6 个 Serendipity 独门开箱 PIT 因子 + `factors/nlp_*/v1.parquet` 本地 GPU 金融 NLP 因子 + `risk_models/` + `runs/` + `models/` + `regime_archive_user.json` 用户自定义历史剧本与笔记） | DuckDB + Polars 进程内零拷贝只读扫描与原子 `.tmp -> replace` 写入 | 按年分区 A 股日频 PIT 面板（严格 `notice_date`/`visible_from` `ASOF JOIN`、申万历史行业、9 大宽基月末前向填充 `month_end_ffill`、ST/停牌/涨跌停掩码）、ETF 被动流与高频微观结构 6 特征、因子矩阵、Lite-Barra 协方差、回测流水、ML/DL/DFL 模型产物缓存与历史剧本用户笔记 |
| **实时观测独立库** | `news_observation.sqlite3`（`news_policy/live_snapshot.py`） | 1 张 `snapshots` 表 | 写入方维护，可视化工作台只读（永不初始化） | 承接实时流水线光点与 1024 条环形状态转移事件，隔离主库写锁 |
| **研究实验室独立存储** | `data/single_agent/<session>/`（及已封存历史 `research_lab` SQLite） | 单 Agent 以 JSON + Parquet + SQLite checkpoint | 强会话隔离；开发容器仅挂 `/context:ro`、`/results:ro`、`/library:rw`（零 `/inputs`）；正式无网容器仅只读挂载本次派生副本 `/inputs` | 单 Agent 逻辑选材元数据（接入 `qdc_market.sqlite`）、不可变输入副本、方法代码快照、审批执行记录与成果文件 |

---

## 二、核心数据实体与版本关系图谱

### 2.1 QDC 平台统一事实底座核心模型（`platform_data/market_store.py` · `qdc_market.sqlite`）

```mermaid
erDiagram
    dataset_publication ||--o{ product_pointer : "current_pointer"
    dataset_publication ||--o{ consumer_pending : "enqueues_todo"
    dataset_publication ||--o{ sync_partition_state : "partition_sha256"
    dataset_publication ||--o{ instrument_identity : "identity_rev"
    dataset_publication ||--o{ trade_calendar : "calendar_rev"
    dataset_publication ||--o{ stock_daily : "price_amount_yuan_rev"
    dataset_publication ||--o{ board_daily : "eastmoney_board_rev"

    dataset_publication {
        int id PK
        text domain
        text batch_key UNIQUE
        text fingerprint
        text source_min_day
        text source_max_day
        text published_at
    }
    product_pointer {
        text product_id PK
        text domain
        text purpose
        int publication_id FK
        text pause_reason
        int enabled
    }
    stock_daily {
        text instrument_id PK
        text trade_day PK
        int publication_id PK
        real open_high_low_close
        real volume_shares
        real amount_yuan
    }
```

### 2.2 V2 主库核心业务域图谱（`schema_app_core.sql` 89 核心表 + `schema_legacy_compat.sql` 74 兼容表/1 视图）

```mermaid
flowchart LR
    subgraph L1["1. 源事实与覆盖账本 (38表+1视图)"]
        F1["行情/基准/涨跌停/资金/估值/复权/财务<br/>stock_daily_v2 · stock_financial_v2 · *_coverage_v2"]
        F2["日历/宽度/板块(含Choice隔离)/海外宏观<br/>trade_calendar_v2 · choice_sector_* · overseas_*"]
        F3["新闻原文与观察<br/>news_policy_raw_v2 · news_intake_state_v2<br/>(+ platform_data: qdc_news_*)"]
    end

    subgraph L2["2. 点时快照层 (17表)"]
        S1["主数据与严格宇宙<br/>stock_master_history_v2 · market_universe_snapshot_v2"]
        S2["市场/题材/阶段/产业链/个股/信号/异动快照<br/>theme_score_snapshot_v2 · stock_score_snapshot_v2 · trade_signal_snapshot_v2"]
    end

    subgraph L3["3. 标准对象图谱与新文本链 (33表)"]
        G1["全局标准对象与图谱<br/>standard_object_v2 · domain_node_binding_v2<br/>object_profile_snapshot_v2 · object_navigation_card_v2<br/>matching_network_snapshot_v2"]
        G2["新文本筛选/轻导航/按需问答/宏观共享<br/>news_event_profile_v2 · news_screening_*<br/>news_navigation_* · market_driver_reading_v2"]
        G3["旧证据与文本留存表<br/>raw_evidence_v2 · evidence_relation_v2"]
    end

    subgraph L4["4. 研究、回测、知识与治理 (49表)"]
        R1["研究跟踪与反向治理 (18表)<br/>research_event_v2 · research_basket_return_v2<br/>market_discovery_candidate_v2 · backtest_*_v2"]
        R2["Obsidian 变更集 (7表)<br/>knowledge_change_set/operation/snapshot/rollback_v2"]
        R3["调度/审计/异常/作业 (24表)<br/>pipeline_run_v2 · data_exception_case_v2<br/>data_source_baseline_v2 · llm_task_run_v2"]
    end

    L1 --> L2
    L1 --> G2
    G1 -->|显式绑定 & config_hash| S2
    G1 -->|发布图谱 & 简卡| G2
    G2 -.->|只读投影 · 不加减分| S2
    L2 --> R1
    G2 -.->|受控变更集| R2
    R3 -.-> L1
    R3 -.-> L2
```

---

## 三、数据层详细铺设逻辑与合同标准

### 3.1 应用库 Schema 分层清册（`schema_app_core.sql` 89 核心表 + `schema_legacy_compat.sql` 74 兼容表/1 视图）
`v2/backend/app/db/connection.py:init_db()` 默认仅加载 `v2/db/schema_app_core.sql`（**89 张核心表**：含 28 张 S2 白名单迁移表 + 35 张活跃运行表 + 20 张量化工作坊 `quant_*`/`quant_paper_*`/`quant_ml_*`/`quant_gp_*`/`quant_multipod_*`/`quant_copilot_*`/`quant_alpha_evolve_*` 表 + 1 张工作台个人自选池表 `user_watchlist_item_v1` + 2 张 4 类研究主体个人备注与外部影响源气泡表 `user_research_note_v1`（R4 增量兼容 `thesis_json`）/ `user_external_signal_link_v1` + 1 张自定义催化剂日历表 `user_catalyst_event_v1` + 1 张个人多标的对比方案表 `user_compare_preset_v1` + 1 张图表画线标注表 `user_chart_drawing_v1`），`v2/db/schema_legacy_compat.sql`（**74 张兼容表 + 1 视图**）仅在开启 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=1` 或 `SERENDIPITY_INCLUDE_LEGACY_SCHEMA=1` 时按需加载，永不对既有库执行 `DROP TABLE`（原 `v2/db/schema.sql` 仅作指引注释入口）。另设只读盘面总控汇总库 `market_cockpit.sqlite`（6 张派生汇总表：`cockpit_sync_watermark`、`market_macro_daily_panel`、`etf_daily_flow_panel`、`limit_ladder_daily`、`lhb_detail_daily`、`market_macro_erp_panel`）与分区列式湖 `quant_lake/`（含 `pit_panels/`、`factors/`、`etf_passive_flow/`、`microstructure/`）。按应用库业务域分类如下（涵盖核心与按需兼容总计 163 表 + 1 视图）：

| 业务域 | 表数 | 代表性核心表 | 主键与存储特征 |
|---|---|---|---|
| **源事实与覆盖账本** | 38 表 + 1 视图 | `stock_daily_v2`, `stock_financial_v2`, `sector_daily_canonical_v2` (视图 `sector_daily_system_v2`), `choice_sector_{registry,membership,observation}_v2`, `market_breadth_daily_v2`, `overseas_*`, `news_policy_raw_v2`, `*_fact_coverage_v2` | 旧表以 `(业务自然键, source_id)` 作主键，重抓 `DO UPDATE` 原地覆写；覆盖账本独立记录 0 行确认与状态 |
| **点时快照层** | 17 表 | `stock_master_history_v2`, `market_universe_{rule,snapshot,member}_v2`, `market_environment_snapshot_v2`, `theme_{score,stage}_snapshot_v2`, `chain_opportunity_snapshot_v2`, `stock_score_snapshot_v2`, `trade_signal_snapshot_v2`, `sector_anomaly_snapshot_v2` | 代理主键 + 严格作用域 `UNIQUE`（含 `analysis_cutoff`, `universe_snapshot_id`, `config_hash` 等）；`stock_score_snapshot_v2` 22 列区分 `fact` 与 `research_fit` |
| **标准对象图谱与新文本链** | 33 表 | `standard_object_v2`, `domain_node_binding_v2`, `object_profile_snapshot_v2`, `object_facet_embedding_v2`, `object_navigation_card_v2`, `matching_network_snapshot_v2`, `news_event_profile_v2`, `news_screening_*`, `news_navigation_*`, `market_driver_reading_v2`, 旧 `evidence_relation_v2` 等 | 大量 `CHECK(json_valid(...))` 与外键级联；图谱与新闻消费均按版本/哈希冻结；另在运行时动态建表 `news_research_route_v2`、`news_screening_route_v2` |
| **研究跟踪、反向发现与回测** | 18 表 | `research_event_v2`, `research_basket_v2`, `research_basket_return_v2`, `daily_brief_comment_v2`, `research_event_ai_report_v2`, `market_discovery_candidate*_v2`, `backtest_{run,position,order_fact,equity_curve,analytics}_v2` | 固定篮子权重与事件签名；多次结算保留历史行，读时取最新 |
| **知识库变更集** | 7 表 | `knowledge_change_{set,scope,operation,snapshot,rollback}_v2`, `knowledge_summary_proposal_v2`, `research_synthesis_proposal_v2` | 仅存元数据与哈希，不存 Markdown 正文；采纳前落盘文件快照支持精确回退 |
| **调度、审计、异常与作业** | 24 表 | `scheduler_runtime_v2`, `pipeline_run_v2`, `data_source_{audit_run,audit_item,audit_job,baseline}_v2`, `data_exception_case_v2`, `llm_task_run_v2`, 各类 `*_job_v2` | 持久化全量 LLM 调用审计、源基线闸门与异步作业状态 |
| **量化工作坊元数据、模拟盘与 AI/副驾档案（Q1A + Q3D + Q4A/C + Q6A）** | 20 表 | `quant_universe_v1`, `quant_factor_v1`, `quant_factor_version_v1`, `quant_preprocess_template_v1`, `quant_factor_eval_run_v1`, `quant_strategy_v1`, `quant_strategy_version_v1`, `quant_backtest_run_v1`, `quant_trial_ledger_v1`, `quant_lineage_edge_v1`, `quant_paper_{portfolio,nav,position,order}_v1`, `quant_ml_{model,train_run}_v1`, `quant_gp_job_v1`, `quant_multipod_v1`, `quant_copilot_run_v1`, `quant_alpha_evolve_session_v1` | 轻量元数据、不可变版本指纹、手工盘后模拟盘、AI/GP/Multi-Pod 与脱敏副驾/演进会话审计档案；`quant_trial_ledger_v1` 挂 `BEFORE DELETE` 触发器防删；大矩阵、本地 GPU NLP 因子、风险模型、回测流水与模型预测均落盘 `quant_lake/` Parquet（ADR-17/ADR-20） |
| **工作台个人自选池、研究备注/气泡、催化、对比方案与画线（W0 + E0/E6 + R4 + C1 + V1）** | 6 表 | `user_watchlist_item_v1`、`user_research_note_v1`（含 `thesis_json`）、`user_external_signal_link_v1`、`user_catalyst_event_v1`、`user_compare_preset_v1`、`user_chart_drawing_v1`（索引 `idx_user_chart_drawing_symbol_period`） | 个人数字资产核心表（全部纳入 `personal_backup.py` WAL 在线冷备白名单）；支持自选、4 类主体备注与气泡、自定义催化、多标的对比方案及 K 线 3 件套画线持久化（`hline`/`trendline`/`price_note`） |

**旧主库局限（推动 QDC 底座建设的根因）**：同源重抓原地覆写无法复现历史修订；缺乏统一自然键与强单位约束（大量 `source_native`）；缺少严格市场可知时间（`fetched_at` 不可作回测可见时刻）；无法原子联动“共享事实 + 产品当前指针 + 消费待办”。

### 3.2 QDC 平台数据模块（`v2/backend/app/platform_data/` 7 个统一核心模块，已于包 D1 下线 11 个旧试点双轨壳）

| 模块 (`v2/backend/app/platform_data/`) | 覆盖数据域 / 表 | 核心职责与合同边界 |
|---|---|---|
| `market_store.py` | `dataset_publication`、`product_pointer` 及 9 域修订表 + 共享工具 `_read_partition` / `_market_identity` | 统一市场事实库 `qdc_market.sqlite` DDL、单写者短事务 Append-Only 修订、Parquet 分卷前后双核 SHA-256 校验、市场代码解析 |
| `sync_engine.py` | 9 域全量/增量同步（`identity_calendar`、`reference_events`、`stock_daily`、`index_daily`、`limit_status`、`board_industry`、`valuation_mainflow`、`financial_current`、`overseas_macro`） | 只读消费 `D:\数据\QDCData`，幂等复投、修订保旧、半文件/写中冲突拒收、`amount_yuan` 元口径入库、B 股与 `.NQ` 过滤、`NaN -> NULL` |
| `query_facade.py` | 全站只读查询门面（`?mode=ro` + `PRAGMA query_only=ON`，分模块位于 `queries/` 7 业务查询子模块含 `market_pulse.py` + `common.py`） | 支撑 9 域水位、市场宽度/环境/快照、9 大宽基指数与剪刀差/隔夜海外宏观脉搏（`get_market_pulse`）、个股 v3 评价、研究结算与 `hfq/raw` 静态回测、东财板块截面与申万行业归因 |
| `eod_update.py` | 手动「今日盘后一键更新」（`qdc_eod_update`） | 串联 9 域增量同步 → 9 域只读水位 → 本地 `imai_news` 精选源去转发入库 → 盘后简报只读校验（默认 0 LLM 调用） |
| `news_import.py` | 主库 3 新闻表 + `qdc_news_{import,version,current,pending}` | 单事务复用主库新闻表；仅 `second` 精度且有显式时区才写 `published_at` 并允许盘中；`imai_news` 缺时区声明，`published_at=NULL`，盘中硬阻断、盘后 `eod_research` 放行并带声明 |
| `board_reader.py` | `QdcMarketBoardReader`（已移除旧 `PublishedBoardReader`） | 直连 `qdc_market.sqlite` 读取东财 1,094 板块行情与已观测成员；严格遵守 ADR-02（`expected_member_count=None`、`member_ranking_ready=False`） |
| `board_runtime.py` | 单轨 `SERENDIPITY_MARKET_DB` 入口（已移除 `SERENDIPITY_{DAILY,BOARD}_FACTS_DB` 旧双轨回退） | 为市场发现与每日简报构建只读 `QdcMarketBoardReader`；D 盘旧 `*-pilot.sqlite` 文件保留不动，代码仅走统一双库单轨 |

---

## 四、后端有效 API 路由清单（397 个默认活跃路由 + 1 隐藏路由）

所有活跃业务接口由 `v2/backend/app/main.py` 挂载于 `/api/v2`（**25 个活跃路由模块，共 397 条默认路由**；在 `v3.0-serendipity-os` 329 条基础上，经统一 DPAPI LLM 凭证中心、盘面总控深度看盘 M1-P1~P4、QDC 深度拓展 `E0–E7`、东财动态板块轮动轨迹 API、券商研究所级投研终端升级 `R1–R6`、通用多标的自由对比引擎 `C1–C6`、全站专业金融图表体系重构 `V1–V8`（+5 路由）、量化工作坊 Tab 2 一键全维度体检与全因子赛马 `QD1`（+2 路由）、因子角色分层与 AI 副驾闭环 `QF1` / `QF3`（+4 路由）、量化资产全生命周期治理（+4 路由）、自适应客观评价体系与 A 股历史剧本档案馆 `AE1–AE2`（+4 条 `/regimes/*` 路由）及 **`04 个股验证 · 投资检验` 升级 `SV1`（+1 条只读 `GET /api/v2/backtests/hypothesis-review`）** 合计演进至 397 条）。封存多 Agent 的 4 个路由模块（112 条路由）已于包 D0 改为条件内真正懒加载，默认 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=0` 下既不挂载也不加载任何封存模块。

### 4.1 主平台活跃路由模块全量清册

| 模块 (`v2/backend/app/api/`) | 前缀 (`/api/v2`+) | 路由数 | 核心端点清单 | 主要依赖 / 读写边界 |
|---|---|---|---|---|
| `health.py` | `/` | 1 | `GET /health` | 只读健康探活（外加 `GET /favicon.ico` 隐藏路由） |
| `data_browser.py` | `/data-browser` | 2 | `GET /catalog?db_target=app\|market`, `GET /records?db_target=app\|market&dataset=...`（强制 `?mode=ro` + `PRAGMA query_only=ON` 白名单双库只读：覆盖 `qdc_market.sqlite` 9 域 14 表与 `serendipity_app.sqlite` 活跃核心表 + 历史兼容表分组） | 真·双库只读数据浏览器（`writes_performed=False`） |
| `data_history.py` | `/history` | 7 | `GET /qdc-watermarks`、`GET /quality/sector-daily/system`、`GET /quality/gap-jobs`、`POST /quality/financial-gap-jobs`、`POST /quality/gap-jobs/{job_id}/run`、`POST /jobs/stock-daily`、`GET /jobs/stock-daily/{job_id}` | 仅保留 QDC 水位别名、系统板块日线质量与领域配置页补数作业 7 条活跃路由（已下线 61 条旧多源巡检/补数路由） |
| `market.py` | `/market` | 3 | `GET /snapshot`, `GET/POST /snapshot/evidence` | 盘面快照（直连 `qdc_market.sqlite`） |
| `market_universe.py` | `/universe` | 8 | `GET /scope`、`GET/POST /sectors/source-audit`、`POST /sectors/full-audit`、`GET /sectors/quality/overview`、`GET /sectors/crosswalk`、`GET /sectors/choice-industry-boundaries`、`GET /sectors/choice-catalog` | 仅保留宇宙作用域、全市场板块与口径对照 8 条活跃路由（已下线 64 条旧宇宙补数/主数据扫描路由） |
| `market_discovery.py` | `/market-discovery` | 19 | `GET /readiness`（东财默认一等源 + Choice 可选）, `GET /qdc-sector-rotation`（纯读 `qdc_market.sqlite` 东财 1,094 板块 1D/5D/10D/20D 涨幅与相对沪深300超额、上涨扩散度、1D/5D 主力净流入及 Top 3 领涨股，实测 `<500ms`、严格遵循 ADR-02）, `GET /qdc-sector-rotation/dynamics`（纯读多日动态轮动轨迹：支持行业/全部/概念切换，返回 JdK-style RRG 相对旋转轨迹、N 日日历排位/热力汇总、全池 Spearman 轮动速度与 Top 5 成交额拥挤度曲线及 0-LLM 节奏规则建议）, `POST /qdc-candidates`（支持 1–3 个 QDC 东财板块直出反向发现候选草稿并接入候选协同与领域向导，0 Choice 依赖）, `GET /anomalies`, `POST /anomaly-runs`, `GET /anomaly-snapshots*`, `GET /historical-evaluation*`, `GET/POST /candidates*` | QDC 东财原生异动轮动雷达与反向发现 |
| `domains.py` | `/domains` | 24 | `POST /config/{chat,preview,save,diff}`（`chat` 与 `initialization` 强制 `confirm_paid_llm=true` 否则 403；放宽对话历史长度并内置 `chain_quality_repair` 自动补齐 `object_identity` 与非 A 股/海外参考节点自动归入 `structural_group`；`diff` 只读对比草稿与现行配置/可复用绑定数及纯度权重变更 `weight_changes`）、`GET /eastmoney-seed-stocks`（1–3 个东财板块核验种子股，ADR-02 `expected_member_count=NULL, member_ranking_ready=False`）、`GET ""`、`GET /{id}/config/raw`（透传节点 `stock_weights`）、`GET /{id}/chain-market-heatmap`（Layer 0/1/2 QDC 1D/5D/20D 等权与纯度加权实时热力及主力净流入，支持 `min_exposure_weight` 过滤）、`POST /snapshots/refresh-all` & `POST /{id}/snapshots/refresh`（纯只读 QDC 驱动、0 LLM 单日/近 90 日批量幂等刷新，写 `qdc_native_all_a`）、`GET /{id}/qdc-coverage`（支持 `min_exposure_weight`）、`GET/POST /{id}/initialization*`（直连只读 QDC `get_domain_qdc_market_coverage`）、`GET /{id}/{overview,themes,chain-opportunities*}`、`GET/POST /{id}/themes/{tid}/{score-snapshots,stage-history,evidence}` | 领域配置统一创建与可视化编辑、公司纯度权重、QDC 实时产业链热力与覆盖核验、0 LLM 领域快照引擎（方案 A 脱钩旧宇宙表） |
| `stocks.py` | `/stocks` | 18 | `GET /search`, `GET /{symbol}/profile`, `GET /{symbol}/evaluation`, `GET /{symbol}/qdc-intel`, `GET /{symbol}/graph-exposure`, **E2/E3/E4 深度尽调扩展（+3 条）**：`GET /{symbol}/chip-inst-intel`、`GET /{symbol}/etf-passive-flow`、`GET /{symbol}/heat-and-cb`, **Wave 1–2 `R1–R3` 投研纵深扩展（+3 条）**：`GET /{symbol}/fundamentals-deep`、`POST /peer-comps`、`POST /compare`（`C1–C2` + `CK1` 通用多标的自由对比与 K 线引擎：向后兼容输出等长 `open/high/low/close/volume/amount` 序列、默认 `qfq` 前复权、全 8 周期 `1m/5m/15m/30m/60m/1d/1w/1M` 内存重采样、多日分时 `intraday_days=1..20` 与 6 档预设窗口 `6m/1y/3y/5y/all/ytd`）, **通用多标的对比扩展（`C2`，+6 条）**：`GET /compare/catalog`、`POST /compare/resolve-group`、`GET/POST /compare/presets` & `PUT/DELETE /compare/presets/{preset_id}`, **专业图表投研叠层（`V2`，+1 条）**：`GET /{symbol}/chart-overlays`（只读零拷贝聚合 3Y PE 中枢隐含价、`user_research_note_v1.thesis_json` 明确目标/证伪价锚、按公告日 PIT 截断的除权/财报/解禁/调研/大宗/个人研究假设 `T+5/10/20` 旗标与可选 ETF 被动流，`writes_performed=False`、`llm_calls=0`） | 个股评价、深度尽调、专业图表投研叠层与通用多标的自由对比核心入口（除个人方案 CRUD 外全量 `writes_performed=False`、`llm_calls=0`） |
| `scores.py` | `/scores` | 6 | `GET/POST /market-environment`, `GET /stocks/{symbol}/{fact-score,context-score}`, `GET/POST /stocks/{symbol}/evidence` | 市场环境与个股事实分/研究适配分 |
| `signals.py` | `/signals` | 6 | `GET /review-{summary,cohorts}`, `GET/POST /stocks/{symbol}/trade-score*` | 交易动作信号与 T+5/10/20 复盘（默认范围脱钩为 `qdc_native_all_a`） |
| `backtests.py` | `/backtests` | 24 | `GET /readiness`, `POST /resolve-basket`（只读支持 **4 源**：`eastmoney_board` / `domain_theme` + M2 纯度过滤 / **`watchlist_group`（自选池分组）** / **`research_event`（历史假设账本带原建仓日与权重）**）, **`GET /hypothesis-review`（`SV1` 新增，纯只读 `writes_performed=False`、`llm_calls=0`：基于 `research_event_v2` + `research_basket_v2` + `qdc_market.sqlite` 后复权日线与基准 `000300.XSHG` 结算全部历史假设 `T+5 / T+20 / T+60` 收益、超额、最大回撤与错题标记，未满期按 ADR-02 返 `None` + `pending`）**, 基准与涨跌停执行事实刷新/覆盖、静态篮子回测 `GET/POST /static*`（`hfq/raw`、`a_share_fact_check_v2`、可选 **`weight_mode: equal|custom|market_cap` 与 `custom_weights`**（缺流通市值按 ADR-02 回退等权并标注 `provenance`）、输出单票 `contribution_pct`/`stock_max_drawdown_pct`/`excess_vs_benchmark_pct` 与 `summary.stock_contributions`/`top_contributor`/`worst_detractor`、可选 `rebalance_frequency: buy_and_hold|weekly|monthly` 与申万行业归因） | QDC 原生主观组合情景验算与假设账本 `T+5/20/60` 兑现复盘（0 未来数据、0 库表迁移） |
| `evidence.py` | `/evidence` | 1 | `GET /facts`（空日期契约守卫确保始终返回 `"facts": {}` 防前端崩溃） | 仅保留被前端 `FactEvidencePanel` 消费的只读事实证据接口（已于包 D1 物理下线 `app/knowledge/` 与 42 条旧托管补丁/导出/回滚/旧证据路由） |
| `news_policy.py` | `/news-policy` | 19 | `GET /inbox`（只读分页四桶收件箱：`bucket=all|direct|graph|macro|rest`、`status=failed`、`bucket_counts`、转载数、直接点名自选/领域股与 0-LLM 图谱预命中胶囊、失败摘要、ADR-14 时间口径）, `POST /qdc-import`（0-LLM 按日只读 QDC 清洗导入并返统计）, `GET /inbox/{news_id}/detail`（0-LLM 只读聚合原文/ADR-14/预命中/冻结轻导航含 `rev=4` 边角色/宏观共享解释/失败诊断/已有问答）, `GET /unmapped-entity-clues`（0-LLM 四道质量机制提取未入图高频实体线索与 `wizard_seed`）, `POST /manual-navigate`（勾选 1–50 篇 `mode="eod_research"`，`confirm_paid_llm=true` 门禁 403、幂等 0 重跑与互斥锁）, `POST /retry-failed`（单篇失败断点重试，`confirm_paid_llm=true` 门禁 403、进程互斥、复用已完成 `source_low`/筛选）, `GET /processing-records*`, `POST /processing-records/{run_key}/collect`, `POST /personal-library/retry`, `POST /relay-announcements/full-text`, `GET /{feed,window,catalysts}`, `GET/POST /{archive*,evidence}` | 新闻情报四桶收件箱、QDC 0-LLM 清洗导入、深读聚合、未入图实体反哺、受控手动轻导航与单篇断点重试 |
| `object_graph.py` | `/object-graph` | 26 | `GET /catalog`（全局标准对象百科：按 6 类/领域/关键词/近 7 日新闻过滤分页）、`GET /objects/{id}/panorama`（对象全景只读聚合：母画像/简卡/跨领域绑定/含 `role_type/polarity/lag` 的一跳上下游邻居/关联 A 股行情与 v3 分/近期新闻，ADR-05 0 LLM）、`POST /edges/classify-roles`（边角色补标：`mode=heuristic` 0 LLM 基线 / `mode=llm` 强制 `confirm_paid_llm=true` 否则 403，支持 `batch_limit <= 500` 与 16 线程并行）、`GET /diffusion-matrix`（全只读 0 LLM 量化扩散邻接矩阵与公司纯度暴露矩阵，支持 `domain_id` 与 `min_exposure_weight`）、身份审核与决策（`/identity-decisions`、`/initialize`、`/resolutions` 均设 `confirm_paid_llm=true` 403 门禁，支持参考节点一键转 `structural_group`）、影响只读投影（`target-impacts`, `shared-impacts`, `node-impacts`，均只读透传 `rev=4` `edge_roles`）、图谱发布与就绪（`validate_current` 仅校验已发布快照所属域，跨领域互不污染；6 阶段建图 16 线程并行 / CNInfo 8 线程并行）、对象/画像/分面/判断包/向量索引/绑定 CRUD | 全局标准对象图谱核心接口、跨领域百科全景、结构化边角色与量化扩散矩阵 |
| `text_research.py` | `/text-research` | 13 | `GET /routes`, `GET /slot-health`（脱敏 LLM 槽位健康度体检 + `task_routing_summary` 全站核心任务生效槽位/fallback/403 门禁一览，零密钥明文/前缀）, `GET/PUT /workflow-routes`（向后兼容附带 `slot_health`）, `POST /ask`（强制 `confirm_paid_llm=true` 否则 403，追问上限 `32,000` 字符，默认 `qwen` 可切 `deepseek`/DPAPI 凭证，实时脱敏回写 `slot_health`）, `GET /answers`, **DPAPI 统一 LLM 凭证与节点路由（+7 条）**：`GET/POST /llm-profiles`、`PUT/DELETE /llm-profiles/{profile_id}`（支持配置输入上下文上限 `context_window`，驱动新闻图谱筛选双轨预算）、`POST /llm-profiles/{profile_id}/activate`、`POST /llm-profiles/{profile_id}/test`（连通性实测，强制 `confirm_paid_llm=true` 否则 403）、`PUT /llm-task-routing/{task_id}`（节点主/备凭证绑定） | 筛选/研究路由目录、DPAPI 加密统一 LLM 凭证池、全站 22 节点主备路由、脱敏槽位体检及受控按需问答 |
| `workbench.py` | `/workbench` | 4 | `GET /{live,articles,graph,trace}`（`/graph` 向后兼容透传 `rev=4` 边角色 `role_type/polarity/lag` 与节点只读 M2 纯度暴露 `exposure_weight/exposure_tier/domain_exposures`） | 可视化工作台全只读接口（`?mode=ro` + `PRAGMA query_only=ON`，`writes_performed=False`） |
| `overseas_facts.py` | `/overseas-facts` | 5 | `GET /{catalog,coverage,metrics,context-links,replay-readiness}` | 海外商品/宏观事实与回放就绪 |
| `research.py` | `/research` | 27 | `GET /daily-brief`, `GET/POST /daily-brief-comment`（`POST` 强制 `confirm_paid_llm=true` 否则 403 + `slot_health` 脱敏回写）, `GET /sample-readiness`, 6 个横向比较接口、`GET /events*`, `POST /events/quick-create`（0-LLM 统一假设快速建档，1..50 标的只读校验 `qdc_market.sqlite` 基准价与 `stock_adj_factor.hfq_factor` 后幂等写 `research_event_v2` + `research_basket_v2`、`qdc_native_all_a`）, `POST /events/{id}/settle`, `POST /events/{id}/ai-report`（强制 `confirm_paid_llm=true` 否则 403 + `slot_health` 脱敏回写）, 题材推送与历史种子 | 每日简报、研究假设快捷建档、T+5/10/20 `hfq` 结算与受控 AI 复盘报告 |
| `llm.py` | `/llm` | 1 | `POST /theme-preview-chat`（强制 `confirm_paid_llm=true` 否则 403） | 题材预览对话（记入 `llm_task_run_v2`） |
| `scheduler.py` | `/scheduler` | 33 | `GET /status`, `GET /qdc-watermarks`（只读 9 域水位 + `quant_lake_status` PIT 列式湖分区水位 + `qdc_native_all_a` 口径）, `GET/POST /runtime`, `GET/POST /runs*`（含显式 `qdc_platform_sync` 与 `qdc_eod_update` 5 步总控含默认关闭的 `include_quant_pit_refresh=False`）、`GET /personal-backups`（只读归档列表与 SHA-256 摘要，`writes_performed=False`）、`POST /personal-backups/create`（`sqlite3.Connection.backup()` WAL 在线安全冷备，打包 `serendipity_app.sqlite` + 领域/图谱/模型路由配置 + `manifest.json`，严禁含 `.env` 与 `qdc_market.sqlite`，自动轮转保留 10 份，`llm_calls=0`）、上线与日闭环评估、历史回放接口 | 调度运行时、QDC 增量同步与个人资产安全冷备中枢（自动调度默认关闭，`enabled=False`） |
| `single_agent.py` | `/single-agent` | 10 | `GET /catalogue`, `GET /runtime-status`（只读探测 `.venv` 0 LLM）, `GET /sessions`, `POST /sessions`（202，需 `confirm_paid_llm=true`；并发 409 / 缺 `.venv` 503）, `GET /sessions/{id}`, `POST /sessions/{id}/messages`（202，需 `confirm_paid_llm=true` 且未结项）, `GET /sessions/{id}/turn-status`, `POST /sessions/{id}/close`（需 `confirmed=true`，写 `closure.json` 阻断后续发言但保留历史/成果）, `GET /sessions/{id}/artifacts/{path}`, `POST /sessions/{id}/execute`（需 `approved=true & start=true`） | **活跃单 Agent 实验室主平台入口（方案 A 受控 `.venv` 桥接）**（独立挂载、进程级单任务互斥锁，严守 `submit_plan` 人工审批计算红线，支撑 `/?tool=research-lab`） |
| `quant_studio.py` | `/quant` | 102 | Q1–Q6（83 条）+ O1（2 条）+ **E7（3 条）** + **`QD1`（+2 条）** + **`QF1`（+2 条）** + **`QF3`（+2 条）** + **生命周期治理与 Multi-Pod 同步（+4 条）**：`POST /strategies/{strategy_id}/status`（含 `strategy_role`/`study_note`）、`DELETE /factors/{factor_id}`、`DELETE /strategies/{strategy_id}`、`DELETE /multipod/{multipod_id}` + **`AE1–AE2` A 股历史剧本档案馆与反向选将（+4 条，0 LLM，零迁库）**：`GET /regimes/archive`、`POST /regimes/custom`、`DELETE /regimes/custom/{regime_id}`、`GET /regimes/{regime_id}/leaderboard`；同时 **`QH1` + Multi-Pod 全栈对齐与实证 DSR（0 新增路由，守恒 `102`）**：`/strategies*` 与 `/backtests*` 统一透出 `strategy_capabilities.py` 五形态归一化 `capabilities` 与透明降级 `degraded_warnings`，`POST /backtests/run` & `preview-intents` 原生直跑 `multi_asset_etf`，`POST /backtests/param-sweep`、`POST /backtests/walk-forward`、`/paper/*` 与 `/copilot/postmortem` 全面兼容 `multi_pod`（模拟盘支持股票+ETF 混合且 ETF 0% 印花税），`GET /trials/{id}?run_id=` 只读按实证方差（下限 `0.08`）动态重算 DSR 而不改写不可删账本，`GET /backtests/{run_id}` 只读补算 `regime_breakdown` 与自适应评价 | **量化工作坊 Q1–Q6 + O1 + E3/E7 + `QD1` + `QF1–QF6` + 生命周期治理 + `AE1–AE5` + `QH1–QH4` 全栈后端接口**（直连只读 `QDCData` + `quant_lake/` + `serendipity_app.sqlite` 20 张 `quant_*` 表；零迁移兼容 `quant_copilot_run_v1` `CHECK` 约束；所有付费副驾写端点强制 `confirm_paid_llm=true` 否则 403；0 外部行情抓取、0 写 `qdc_market.sqlite`、零自动下单） |
| `workspace_cockpit.py` | `/workspace` | 30 | `v3.0` 9 条 + M1-P1~P4 盘面看盘终端 10 条（`GET /cockpit/bars` 支持 `adjust=qfq|hfq|raw` 前/后/不复权、`5m` 蜡烛 K 线、自定义起止日、个股 `include_flow=true` 及全部 6 项底盘读数宏观叠加含 `total_amount_yuan`；`GET /cockpit/intraday` 在包 `M1` 向后兼容扩展支持 `days(1..60)`、`start_date~end_date`、`overlay_symbols` 分组批量多标的叠加、`avg_price`/`cum_avg_price` 双口径 VWAP、`pct_chg`/`intraday_pct_chg` 双涨跌%、`21–60` 日自动 `5m` 降采样与 `>5` 日分笔流 `flow_days_limit_exceeded` 护栏）+ **E1–E4 全市场玻璃箱扩展 4 条** + **`R4` 未来 30 天催化日历 3 条** + **`V1` 个人图表画线持久化（+4 条）**：`GET/POST /chart-drawings`、`PUT/DELETE /chart-drawings/{drawing_id}`（参数化 SQL CRUD，读接口强制 `?mode=ro`、`writes_performed=False`，缺表优雅返回 `table_ready=False`） | **Serendipity OS 盘面总控驾驶舱、深度看盘终端（含多日连续分时与批量叠加）与个人图表画线接口**（全量读端点 `writes_performed=False`、`llm_calls=0`；0 写 `qdc_market.sqlite`） |
| `global_ref.py` | `/global-ref` | 4 | **E5 独立一级菜单 `06 外部参考`**：`GET /catalog`（6 大分类大宗商品/航运能源农产/美股13F/港股CCASS/关税制裁/宏观利率只读目录）、`GET /detail`（0-LLM 走势序列 + 确定性规则解读 + 透明板块映射 + 本地新闻佐证 + 玻璃箱算式与血缘）、`POST /snapshots`（最多 20 条气泡实时摘要批查，0 LLM）、`POST /ai-brief`（可选按需专题点评，强制 `confirm_paid_llm=true` 否则 403，走 DPAPI 凭证池并回写 `slot_health`） | **06 外部参考只读玻璃箱观测接口（ADR-22）**（0 自动盲配挂股，零拷贝直连 `D:\数据\QDCData`） |
| `research_notes.py` | `/research-notes` | 4 | **E0/E6 + R4 4 类研究主体个人备注、结构化逻辑证伪红线与外部影响源气泡**：`GET /{subject_type}/{subject_key}`、`PUT /{subject_type}/{subject_key}`（同时兼容自由 `note_markdown` 与 R4 结构化 `thesis`：`core_thesis`/`tracking_metrics`/`target_valuation`/`kill_criteria`/`status`）、`POST /{subject_type}/{subject_key}/signals`（人工挂载外部影响源气泡与传导理由）、`DELETE /{subject_type}/{subject_key}/signals/{link_id}` | 个人研究资产 CRUD（仅写 `serendipity_app.sqlite` 的 `user_research_note_v1` & `user_external_signal_link_v1`，纳入 WAL 冷备保护） |
| *(已下线)* `data_sources.py` / `data_router.py` | — | 0 | 已于包 D1 物理下线（原共 12 条死路由；共享工具 `data_sources/router.py:normalize_stock_code` 保留供后端内部复用） | 已被 QDC 统一双库与管理页精简运维中枢替代 |
| *(封存懒加载)* `research_lab.py` 等 4 模块 | `/research-lab` | 112（默认 0） | `research_lab.py` (100) + `research_team_inbox.py` (8) + `research_team_alignment.py` (2) + `research_result_dialogue.py` (2) | 封存多 Agent 路由（源码零删除；`SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=0` 默认不导入也不挂载，设为 `1` 时完整恢复） |

### 4.2 独立运行端点的补充清单（不在 `main.py`）
- **单 Agent 实验室独立 Web**（`v2/backend/app/research_lab/single_agent_web.py`，交接期运行于如 `8709`）：`GET /runtime`、`GET /research/{session}`、`POST /research/{session}/messages`、`POST /research/{session}/execute`、`GET /research/{session}/artifacts/{filename:path}`。
- **Obsidian 本地动态图表服务**（`scripts/obsidian_market/live_chart.py`，正式 `8874` / 隔离 `8896`，手动启停）：`GET /echarts.js`、`GET /chart/<series>`、`GET /data/<series>?window=1y|5y|all`。

---

## 五、特殊情况当前处理标准（源码与合同交叉核实）

| 特殊场景 | 当前权威处理标准 | 源码 / 合同落实依据 |
|---|---|---|
| **1. 三时间语义冲突** | 严禁合并“最新日期”：① **平台更新日**（更新状态，不代表覆盖齐全）；② **数据所属日/期间**（事实业务日期）；③ **市场可见时间**（回测按市场/来源真实可见语义，**不以导入时间推迟日线可见日**，如 8 日更新的 7 日日线仍为 7 日可见） | `2026-12-05` 设计稿、`first-contract.md`、SOP 共用口径（2026-12-09） |
| **2. 已切源范围缺数 / 错版 / 库不可读** | D 盘 `qdc_market.sqlite`（`SERENDIPITY_MARKET_DB`）已作为统一市场事实单轨底座正式启用；缺行返回 `local_daily_missing` / `partial`、库不可读保守报错，**绝不静默回退旧 SQL 或联网补取**；错版时仅暂停产品保留最后可信版并标 `pause_reason`（旧 `SERENDIPITY_{DAILY,BOARD}_FACTS_DB` 双轨已于 D1 下线） | `platform_data/{market_store,query_facade,board_reader,board_runtime}.py`、`daily-routing-contract.md` |
| **3. 局部缺失与未知分母** | 缺一只股/一日/一字段只标该项，不阻断无关行或板块走势；区分为“已有值 / 尚未取得待更新 / 来源更新后明确无记录”；**无日历/状态证据不得从 0 行推断休市或停牌**；分母未知（如 `expected_member_count=None`）时仅限制全体排名，不得把已观测子集冒充全量；全平台不设统一补值规则，未定前保留缺失标记不静默造值 | `daily_reader.py:_observation_coverage`、`board_reader.py`、SOP 共用口径 |
| **4. QDC 日线 `amount` 单位实证** | 经包 S0 15/15 VWAP 交叉抽检确认 `cn_daily_full.amount` 单位为 **元（yuan）**，统一市场库 `qdc_market.sqlite:stock_daily` 已以 `amount_yuan` 标准列落盘；若未来新域单位未确认，仍坚持强制存 `NULL` 不猜填 | `first-contract.md`、`platform_data/sync_engine.py`、`platform_data/market_store.py` |
| **5. 裸 6 位代码与跨市场别名** | 禁止仅凭 6 位代码跨股/指/基合并；切源路由要求显式交易所命名空间（SH/XSHG、SZ/XSHE、BJ/XBSE）唯一解析，多市场歧义直接 `blocked`；新产品/估值/资金仅按合同范围准入（如估值/主力资金拒收 B 股与 `.NQ`） | `platform_data/market_store.py`、`platform_data/sync/` |
| **6. 确认空观测 vs 抓取失败** | 经复核源返回 0 行记录入独立 `*_fact_coverage_v2` / `choice_sector_observation_v2` 作为有效事实，不伪造空行、不误计为源故障 | `data_history/stock_limit_events.py`、`choice_sector_observation_v2` |
| **7. 个股异常与财务边界** | 写入 `data_exception_case_v2`（非事实表）；确认 `individual_boundary` 豁免全市场覆盖率但保留在个股详情可见；命中财务边界的个股在 `compute_stock_fact_score` / `compute_stock_alpha_score` / `trade_signal` 均返回 `total_score=None, input_status/quality_status="individual_boundary"` 且拒绝持久化；金融股自动豁免 `grossprofit_margin` | `data_history/exceptions.py`、`financial_coverage.py`、`scoring/explainable.py`、`signals/trade_execution.py` |
| **8. 财务多源字段回退** | 在线路由按 `fina_indicator -> income_balancesheet_derived -> akshare` 逐报告期逐字段互补并标 `router/financial_merged`；本地历史覆盖按 5 级优先级在 `announce_date <= as_of` 内做单元格级合并。**QDC 独立财务 6 指标严禁混入旧表或旧评分** | `router.py:_read_financial_category`、`financial_coverage.py`、`financial_derivation.py`、`financial_import.py` |
| **9. 源文件写中变化 / 半文件 / 同键异值** | QDC 导入对每分卷前后双核 `(size, mtime, SHA-256)` 并在批次末尾三核；文件变动或半文件直接拒绝发布并保留旧版；同键同值去重复用，同键异值且无权威顺序拒收整批；同批重投幂等返回 `reused=True` 且零新增待办 | `platform_data/market_store.py`、`platform_data/sync/`（7 子模块） |
| **10. 新闻时区未知与日级精度（双分支守卫）** | 仅 `second` 精度且显式时区可进入严格盘中（`intraday_strict=True`）；日级或未知时区（如当前 QDC `imai_news`）数据库中 `published_at=NULL` 绝不伪造盘中时刻：`intraday_strict=True` 保持 0 调用硬阻断；盘后题材研究模式（`mode="eod_research"`）按 `available_date <= target_eod_date` 放行并强制标记 `intraday_usable=False` 与 `仅日级/盘后研究口径，不用于盘中时序` | `platform_data/news_import.py`、`news_policy/{batch,projections,navigation_views}.py`、`scripts/obsidian_market/news_time.py` |
| **11. 缺证券池（`universe_snapshot_id`）时的 M4 默认范围与个股评价** | M4（`stock_research/`、`backtests/`、`research/`、`signals/`）全面脱钩旧 `market_universe_snapshot_v2`：未显式传入 `universe_snapshot_id` 或旧表为空时自动回落为确定性 `universe_snapshot_id="qdc_native_all_a"` / `scope_status="qdc_native"`，彻底消除 `scope_missing` 阻断；`stock_fact_rule_v3` 直连 `qdc_market.sqlite` 5 域计算，局部缺失维度按 ADR-02 重新归一化权重绝不填 0 惩罚 | `scoring/stock_fact_v3.py`、`stock_research/evaluation.py`、`research/quick_create.py`、`backtests/`、`signals/` |
| **12. 同名不同义域的隔离** | 东财板块（1,094 板块，QDC 默认一等源）与 Choice（保留可选）显式隔离；QDC 主力净额不冒充旧全档资金净额；QDC `weighted_roe_pct`/`total_operating_revenue_yoy_pct` 标注 `current_revision` 不冒充历史 PIT 财报；海外债不改名 FRED `DGS10`；期货微秒/夜盘不塞入股票毫秒日盘 reader | `board-contract.md`、`main-order-flow-contract.md`、`financial-current-contract-plan.md`、`remaining-domains.md` |
| **13. 每日简报板块越界降级（已于包 S3/包 7 正式修复）** | `daily_brief.py` 已捕获板块越界 `ValueError` 并做局部降级（`sector_observations_status="unavailable"`），不导致整份简报失败；前端日期控件支持窗口内/外切换不吞键不回弹 | `research/daily_brief.py`、`components/DailyResearchBriefPanel.tsx` |
