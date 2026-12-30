# 模块 10 · Serendipity V2 数据层架构与全库表字段字典（静态参考专册）

> **文档角色**：全站唯一权威的**数据库架构与表字段字典**（静态设计契约，不记录动态施工流水；运行态数据量与进度统一查阅 [05-status-and-gaps.md](../05-status-and-gaps.md)）。  
> **核对来源**：100% 直接抽取自真实源码 DDL（`v2/backend/app/platform_data/market_store.py`、`v2/backend/app/market_cockpit/store.py`、`v2/db/schema_app_core.sql`、`v2/db/schema_legacy_compat.sql`）与 D 盘只读三库（`?mode=ro`）及 `quant_lake/` / `D:\数据\QDCData` Parquet 元数据。  
> **配套专册**：关于各模块加工指标的数学公式、投研解读与玻璃箱算例，请同步查阅 [11-metrics-and-glassbox-handbook.md](11-metrics-and-glassbox-handbook.md)。

## 目录
1. [四层存储架构全景与并发隔离红线](#一四层存储架构全景与并发隔离红线)
2. [QDC 统一市场事实库 `qdc_market.sqlite`（21 表全字段）](#二qdc-统一市场事实库-qdc_marketsqlite21-表全字段)
3. [盘面总控派生库 `market_cockpit.sqlite`（6 业务表全字段）](#三盘面总控派生库-market_cockpitsqlite6-业务表全字段)
4. [V2 精简业务应用库 `serendipity_app.sqlite`（89 张活跃核心表全字段）](#四v2-精简业务应用库-serendipity_appsqlite89-张活跃核心表全字段)
5. [量化列式湖 `quant_lake/` Parquet 分区与列定义](#五量化列式湖-quant_lake-parquet-分区与列定义)
6. [只读原卷 `D:\数据\QDCData` 活跃 SKU 与模块直读血缘图](#六只读原卷-d数据qdcdata-活跃-sku-与模块直读血缘图)
7. [独立轻量存储与封存历史兼容表精简索引（74 表 + 1 视图）](#七独立轻量存储与封存历史兼容表精简索引74-表--1-视图)

---

## 一、四层存储架构全景与并发隔离红线

```mermaid
flowchart TB
    L0["Layer 0 · 原始只读数据湖<br/>D:/数据/QDCData (110 目录 / Parquet 原卷 · 全程只读)"]
    L1["Layer 1 · 统一市场事实底座<br/>qdc_market.sqlite (21 表 · 9 核心域 · 单写者发布 / 读路径 ?mode=ro)"]
    L2["Layer 2 · 盘面派生加速库<br/>market_cockpit.sqlite (6 业务表 · 宏观宽表/ERP 2,797行/龙虎榜/天梯/ETF流)"]
    L3["Layer 3 · 业务状态与用户资产库<br/>serendipity_app.sqlite (89 核心表 + 按需 74 兼容表/1 视图 · WAL + 30s busy_timeout)"]
    L4["Layer 4 · 量化派生列式湖<br/>quant_lake/ (PIT 10年面板 100列 2017–2026 / 8风格+12经典 / ETF被动流 / 微观结构6特征 / 本地NLP / 回测流水 / regime_archive_user.json)"]
    L5["独立隔离存储<br/>news_observation.sqlite3 (实时光点只读) · data/single_agent/ (单Agent容器会话) · .secrets/llm_profiles.dpapi.json"]
    L0 -->|"sync_engine 幂等发布"| L1
    L0 -->|"DuckDB 增量聚合"| L2
    L0 -->|"DuckDB/Polars 零拷贝 ASOF JOIN"| L4
    L0 -.->|"DuckDB/PyArrow 直读 (06外部参考/个股富矿/估值财务/催化日历/1m分时/183维正交)"| APP["FastAPI /api/v2 (397 活跃路由)"]
    L1 -->|"?mode=ro"| APP
    L2 -->|"?mode=ro"| APP
    L3 <-->|"WAL 读写"| APP
    L4 <-->|"原子 .tmp->replace"| APP
    L5 -.-> APP
```

### 核心设计红线与不变量
1. **绝对只读源**：`D:\数据\QDCData` 永不由 Serendipity 写入；`qdc_market.sqlite` 所有业务查询强制走 `file:...?mode=ro` + `PRAGMA query_only=ON`。
2. **单位与复权统一**：全站成交额列统一 **`amount_yuan`（元）**、成交量统一 **`volume` / `volume_shares`（股）**（`cn_tick` 原始为手，聚合时强制 `× 100`）；收益与回测统一使用 `hfq_factor` 后复权，绝不混淆原始价与复权价。
3. **三时间分离（ADR-01）**：严格区分 `trade_day`（数据所属交易日）、`published_at` / `notice_date` / `ann_date`（市场可见时间）与 `created_at` / `first_seen_at`（系统入库时间）。
4. **局部缺失不造假（ADR-02）**：缺失指标保留 `NULL` 并标 `partial`；东财板块 `expected_member_count` 固定 `NULL`。
5. **不可删审计与无破坏性 DDL**：正式库严禁 `DROP TABLE`；`quant_trial_ledger_v1` 配备 `BEFORE DELETE` 触发器防篡改实验次数。

---

## 二、QDC 统一市场事实库 `qdc_market.sqlite`（21 表全字段）

> **物理路径**：`D:\数据\SerendipityDATAbase\qdc_market.sqlite`（环境变量 `SERENDIPITY_MARKET_DB`）  
> **DDL 源码**：[market_store.py](../../../backend/app/platform_data/market_store.py) ｜ **写路径**：`app/platform_data/sync/*` ｜ **读路径**：`app/platform_data/queries/*`（强制 `?mode=ro`）

### 发布元数据与同步控制（4 表）

#### `dataset_publication`
- **用途**：不可变发布批次表（每个数据域每次同步生成递增 publication_id 与源指纹）
- **列数**：11 ｜ **主键**：`id` ｜ **唯一约束**：UNIQUE(batch_key) ｜ **索引**：`idx_dataset_publication_domain_id` (domain, id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | PK | 自增主键 ID |
| `domain` | `TEXT` | NOT NULL | QDC 平台数据域名称 |
| `batch_key` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `fingerprint` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `manifest_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`manifest` 详情） |
| `source_min_day` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |
| `source_max_day` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |
| `published_at` | `TEXT` | NOT NULL, DEFAULT `strftime('%Y-%m-%dT%H:%M:%fZ','now')` | 市场可见发布时间（仅秒级+时区齐全时写入，否则 NULL，ADR-01/14） |
| `inserted` | `INTEGER` | NOT NULL | 业务字段（见对应模块源码契约） |
| `revised` | `INTEGER` | NOT NULL | 业务字段（见对应模块源码契约） |
| `unchanged` | `INTEGER` | NOT NULL | 业务字段（见对应模块源码契约） |

#### `product_pointer`
- **用途**：各数据域当前生效指针（读路径按指针或最新 publication_id 定位有效批次）
- **列数**：7 ｜ **主键**：`product_id`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `product_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `domain` | `TEXT` | NOT NULL | QDC 平台数据域名称 |
| `purpose` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `definition_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`definition` 详情） |
| `publication_id` | `INTEGER` | NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `pause_reason` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `enabled` | `INTEGER` | NOT NULL, DEFAULT `1` | 业务字段（见对应模块源码契约） |

#### `consumer_pending`
- **用途**：下游待消费队列（按发布批次通知消费者）
- **列数**：3 ｜ **主键**：`domain`, `publication_id`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `domain` | `TEXT` | PK#1, NOT NULL | QDC 平台数据域名称 |
| `publication_id` | `INTEGER` | PK#2, NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `acknowledged_at` | `TEXT` | NULL 允许 | ISO-8601 时间戳 |

#### `sync_partition_state`
- **用途**：分区同步水位与哈希缓存（支撑增量幂等同步，未变分区 0 重写）
- **列数**：8 ｜ **主键**：`domain`, `scope_key`, `relative_path`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `domain` | `TEXT` | PK#1, NOT NULL | QDC 平台数据域名称 |
| `scope_key` | `TEXT` | PK#2, NOT NULL | 业务字段（见对应模块源码契约） |
| `relative_path` | `TEXT` | PK#3, NOT NULL | 本地文件路径 |
| `file_size` | `INTEGER` | NOT NULL | 业务字段（见对应模块源码契约） |
| `mtime_ns` | `INTEGER` | NOT NULL | 业务字段（见对应模块源码契约） |
| `sha256` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `publication_id` | `INTEGER` | NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `synced_at` | `TEXT` | NOT NULL, DEFAULT `strftime('%Y-%m-%dT%H:%M:%fZ','now')` | ISO-8601 时间戳 |

### 证券身份、交易日历与参考事件（6 表）

#### `instrument_identity`
- **用途**：A 股统一证券主档（instrument_id / code6 / ts_code / 上市日 / 交易所）
- **列数**：9 ｜ **主键**：`instrument_id`, `publication_id` ｜ **索引**：`idx_instrument_identity_code_market` (code6, market, publication_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `instrument_id` | `TEXT` | PK#1, NOT NULL | 统一交易所标的编码（如 600519.XSHG / 000300.XSHG） |
| `publication_id` | `INTEGER` | PK#2, NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `code6` | `TEXT` | NOT NULL | 6 位纯数字 A 股代码（如 600519） |
| `market` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `name` | `TEXT` | NULL 允许 | 名称 |
| `listing_date` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |
| `status` | `TEXT` | NULL 允许 | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `is_a_share` | `INTEGER` | NOT NULL, DEFAULT `1` | 布尔标记（0/1） |
| `predecessor_json` | `TEXT` | NULL 允许 | 结构化 JSON 载荷（`predecessor` 详情） |

#### `trade_calendar`
- **用途**：A 股交易所交易日历（开休市标记与前后交易日定位）
- **列数**：7 ｜ **主键**：`exchange`, `trade_day`, `publication_id` ｜ **索引**：`idx_trade_calendar_day` (trade_day, exchange, publication_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `exchange` | `TEXT` | PK#1, NOT NULL | 交易所代码（SSE/SZSE/BSE 或 XSHG/XSHE） |
| `trade_day` | `TEXT` | PK#2, NOT NULL | 交易日（YYYY-MM-DD，ADR-01 数据所属日） |
| `publication_id` | `INTEGER` | PK#3, NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `is_open` | `INTEGER` | NULL 允许 | 是否开市（1=开市，0=休市） |
| `pretrade_day` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |
| `nexttrade_day` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |
| `confirmed` | `INTEGER` | NULL 允许 | 业务字段（见对应模块源码契约） |

#### `stock_adj_factor`
- **用途**：个股前/后复权因子日频序列（所有收益/结算/回测统一使用 hfq_factor）
- **列数**：4 ｜ **主键**：`instrument_id`, `effective_day`, `publication_id` ｜ **索引**：`idx_stock_adj_inst_day` (instrument_id, effective_day, publication_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `instrument_id` | `TEXT` | PK#1, NOT NULL | 统一交易所标的编码（如 600519.XSHG / 000300.XSHG） |
| `effective_day` | `TEXT` | PK#2, NOT NULL | 日期（YYYY-MM-DD） |
| `publication_id` | `INTEGER` | PK#3, NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `hfq_factor` | `REAL` | NOT NULL | 后复权因子（用于真实收益率与 T+N 结算计算） |

#### `stock_st`
- **用途**：个股 ST / *ST 风险警示区间事实
- **列数**：5 ｜ **主键**：`instrument_id`, `start_day`, `origin`, `publication_id` ｜ **索引**：`idx_stock_st_window` (start_day, end_day, instrument_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `instrument_id` | `TEXT` | PK#1, NOT NULL | 统一交易所标的编码（如 600519.XSHG / 000300.XSHG） |
| `start_day` | `TEXT` | PK#2, NOT NULL | 日期（YYYY-MM-DD） |
| `origin` | `TEXT` | PK#3, NOT NULL | 业务字段（见对应模块源码契约） |
| `publication_id` | `INTEGER` | PK#4, NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `end_day` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |

#### `stock_suspend`
- **用途**：个股停牌日期事实（回测与可交易性过滤底座）
- **列数**：5 ｜ **主键**：`instrument_id`, `start_day`, `origin`, `publication_id` ｜ **索引**：`idx_stock_suspend_window` (start_day, resume_day, instrument_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `instrument_id` | `TEXT` | PK#1, NOT NULL | 统一交易所标的编码（如 600519.XSHG / 000300.XSHG） |
| `start_day` | `TEXT` | PK#2, NOT NULL | 日期（YYYY-MM-DD） |
| `origin` | `TEXT` | PK#3, NOT NULL | 业务字段（见对应模块源码契约） |
| `publication_id` | `INTEGER` | PK#4, NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `resume_day` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |

#### `stock_industry`
- **用途**：通达信/行业归属映射表（支撑板块与行业聚合）
- **列数**：7 ｜ **主键**：`instrument_id`, `publication_id`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `instrument_id` | `TEXT` | PK#1, NOT NULL | 统一交易所标的编码（如 600519.XSHG / 000300.XSHG） |
| `publication_id` | `INTEGER` | PK#2, NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `l1_name` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `l2_name` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `l3_name` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `sw_code` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `snapshot_date` | `TEXT` | NULL 允许 | 快照所属交易日（YYYY-MM-DD） |

### 量价、指数、涨跌停与东财板块（7 表）

#### `stock_daily`
- **用途**：A 股日线行情主表（核心口径：amount_yuan 单位为元、volume 单位为股）
- **列数**：9 ｜ **主键**：`instrument_id`, `trade_day`, `publication_id` ｜ **索引**：`idx_stock_daily_day_inst` (trade_day, instrument_id, publication_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `instrument_id` | `TEXT` | PK#1, NOT NULL | 统一交易所标的编码（如 600519.XSHG / 000300.XSHG） |
| `trade_day` | `TEXT` | PK#2, NOT NULL | 交易日（YYYY-MM-DD，ADR-01 数据所属日） |
| `publication_id` | `INTEGER` | PK#3, NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `open` | `REAL` | NULL 允许 | 开盘价（元，原始未复权） |
| `high` | `REAL` | NULL 允许 | 最高价（元） |
| `low` | `REAL` | NULL 允许 | 最低价（元） |
| `close` | `REAL` | NULL 允许 | 收盘价（元） |
| `volume_shares` | `REAL` | NULL 允许 | 成交量（股） |
| `amount_yuan` | `REAL` | NULL 允许 | 成交额（元；全站统一元口径，绝不混淆千元/万元） |

#### `index_daily`
- **用途**：A 股核心宽基指数日线（沪深300/中证500/1000/2000/创业板/科创50等）
- **列数**：9 ｜ **主键**：`index_code`, `trade_day`, `publication_id` ｜ **索引**：`idx_index_daily_day_code` (trade_day, index_code, publication_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `index_code` | `TEXT` | PK#1, NOT NULL | 业务字段（见对应模块源码契约） |
| `trade_day` | `TEXT` | PK#2, NOT NULL | 交易日（YYYY-MM-DD，ADR-01 数据所属日） |
| `publication_id` | `INTEGER` | PK#3, NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `open` | `REAL` | NULL 允许 | 开盘价（元，原始未复权） |
| `high` | `REAL` | NULL 允许 | 最高价（元） |
| `low` | `REAL` | NULL 允许 | 最低价（元） |
| `close` | `REAL` | NULL 允许 | 收盘价（元） |
| `volume` | `REAL` | NULL 允许 | 成交量（股；注意 QDC cn_daily_full / stock_daily 统一为股） |
| `amount` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |

#### `stock_limit_status`
- **用途**：个股每日涨跌停价、涨跌停/炸板状态与连板数
- **列数**：14 ｜ **主键**：`instrument_id`, `trade_day`, `publication_id` ｜ **索引**：`idx_stock_limit_day_inst` (trade_day, instrument_id, publication_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `instrument_id` | `TEXT` | PK#1, NOT NULL | 统一交易所标的编码（如 600519.XSHG / 000300.XSHG） |
| `trade_day` | `TEXT` | PK#2, NOT NULL | 交易日（YYYY-MM-DD，ADR-01 数据所属日） |
| `publication_id` | `INTEGER` | PK#3, NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `trading_state` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `close_limit_up` | `INTEGER` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `close_limit_down` | `INTEGER` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `touched_up` | `INTEGER` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `touched_down` | `INTEGER` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `pct_chg` | `REAL` | NULL 允许 | 日涨跌幅（%） |
| `limit_up_time` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `board_start_time` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `limit_up_streak` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `tag` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `sector` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |

#### `board_directory`
- **用途**：东财 1,094 行业/概念/地域板块目录
- **列数**：7 ｜ **主键**：`system`, `board_code`, `trade_day`, `publication_id` ｜ **索引**：`idx_board_directory_day` (system, trade_day, board_code, publication_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `system` | `TEXT` | PK#1, NOT NULL | 业务字段（见对应模块源码契约） |
| `board_code` | `TEXT` | PK#2, NOT NULL | 业务字段（见对应模块源码契约） |
| `trade_day` | `TEXT` | PK#3, NOT NULL | 交易日（YYYY-MM-DD，ADR-01 数据所属日） |
| `publication_id` | `INTEGER` | PK#4, NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `name` | `TEXT` | NULL 允许 | 名称 |
| `classification` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `directory_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |

#### `board_daily`
- **用途**：东财板块日线行情（涨跌幅、成交额、换手率、领涨股等）
- **列数**：11 ｜ **主键**：`system`, `board_code`, `trade_day`, `publication_id` ｜ **索引**：`idx_board_daily_day` (system, trade_day, board_code, publication_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `system` | `TEXT` | PK#1, NOT NULL | 业务字段（见对应模块源码契约） |
| `board_code` | `TEXT` | PK#2, NOT NULL | 业务字段（见对应模块源码契约） |
| `trade_day` | `TEXT` | PK#3, NOT NULL | 交易日（YYYY-MM-DD，ADR-01 数据所属日） |
| `publication_id` | `INTEGER` | PK#4, NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `open` | `REAL` | NULL 允许 | 开盘价（元，原始未复权） |
| `high` | `REAL` | NULL 允许 | 最高价（元） |
| `low` | `REAL` | NULL 允许 | 最低价（元） |
| `close` | `REAL` | NULL 允许 | 收盘价（元） |
| `price_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `volume` | `REAL` | NULL 允许 | 成交量（股；注意 QDC cn_daily_full / stock_daily 统一为股） |
| `amount` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |

#### `board_member_set`
- **用途**：东财板块成分内容寻址集合头（ADR-02：历史分母未知时 expected_member_count=NULL）
- **列数**：7 ｜ **主键**：`system`, `board_code`, `trade_day`, `publication_id` ｜ **索引**：`idx_board_member_set_day` (system, trade_day, board_code, publication_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `system` | `TEXT` | PK#1, NOT NULL | 业务字段（见对应模块源码契约） |
| `board_code` | `TEXT` | PK#2, NOT NULL | 业务字段（见对应模块源码契约） |
| `trade_day` | `TEXT` | PK#3, NOT NULL | 交易日（YYYY-MM-DD，ADR-01 数据所属日） |
| `publication_id` | `INTEGER` | PK#4, NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `member_set_hash` | `TEXT` | NOT NULL | 板块成员集合内容寻址 SHA-256 哈希 |
| `observed_member_count` | `INTEGER` | NOT NULL | 实际观测到的成员股数量 |
| `expected_member_count` | `INTEGER` | NULL 允许 | 板块理论完整成分总数（东财历史未知时按 ADR-02 固定为 NULL） |

#### `board_member`
- **用途**：东财板块成员明细（member_set_hash -> instrument_id 映射）
- **列数**：2 ｜ **主键**：`member_set_hash`, `member_code`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `member_set_hash` | `TEXT` | PK#1, NOT NULL | 板块成员集合内容寻址 SHA-256 哈希 |
| `member_code` | `TEXT` | PK#2, NOT NULL | 业务字段（见对应模块源码契约） |

### 估值主力、当前财务与海外宏观（4 表）

#### `stock_valuation_daily`
- **用途**：个股日频估值与市值（PE_TTM/PB/PS/总市值/流通市值/股息率，current_revision）
- **列数**：11 ｜ **主键**：`instrument_id`, `trade_day`, `publication_id` ｜ **索引**：`idx_stock_valuation_day_inst` (trade_day, instrument_id, publication_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `instrument_id` | `TEXT` | PK#1, NOT NULL | 统一交易所标的编码（如 600519.XSHG / 000300.XSHG） |
| `trade_day` | `TEXT` | PK#2, NOT NULL | 交易日（YYYY-MM-DD，ADR-01 数据所属日） |
| `publication_id` | `INTEGER` | PK#3, NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `close` | `REAL` | NULL 允许 | 收盘价（元） |
| `pe_ttm` | `REAL` | NULL 允许 | 滚动市盈率 PE(TTM) |
| `pb` | `REAL` | NULL 允许 | 市净率 PB |
| `ps_ttm` | `REAL` | NULL 允许 | 滚动市销率 PS(TTM) |
| `market_cap` | `REAL` | NULL 允许 | 总市值（元） |
| `circulating_market_cap` | `REAL` | NULL 允许 | 流通市值（元） |
| `total_shares` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `circulating_shares` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |

#### `stock_mainflow_daily`
- **用途**：个股日频主力资金流（主力/超大/大/中/小单净额与占比）
- **列数**：9 ｜ **主键**：`instrument_id`, `trade_day`, `publication_id` ｜ **索引**：`idx_stock_mainflow_day_inst` (trade_day, instrument_id, publication_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `instrument_id` | `TEXT` | PK#1, NOT NULL | 统一交易所标的编码（如 600519.XSHG / 000300.XSHG） |
| `trade_day` | `TEXT` | PK#2, NOT NULL | 交易日（YYYY-MM-DD，ADR-01 数据所属日） |
| `publication_id` | `INTEGER` | PK#3, NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `main_net_amount` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `main_net_ratio` | `REAL` | NULL 允许 | 主力净流入占成交额比（%） |
| `mega_net_amount` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `mega_net_ratio` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `large_net_amount` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `large_net_ratio` | `REAL` | NULL 允许 | 百分比或比率指标 |

#### `stock_financial_current`
- **用途**：个股最新一期财务摘要（ROE/毛利率/营收同比/净利同比/负债率，current_revision）
- **列数**：14 ｜ **主键**：`instrument_id`, `report_period`, `publication_id` ｜ **索引**：`idx_stock_financial_period_inst` (report_period, instrument_id, publication_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `instrument_id` | `TEXT` | PK#1, NOT NULL | 统一交易所标的编码（如 600519.XSHG / 000300.XSHG） |
| `report_period` | `TEXT` | PK#2, NOT NULL | 业务字段（见对应模块源码契约） |
| `publication_id` | `INTEGER` | PK#3, NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `report_type` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `notice_date` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |
| `update_date` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |
| `currency` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `listed_at_report_date` | `INTEGER` | NULL 允许 | 日期（YYYY-MM-DD） |
| `sales_gross_margin_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `sales_net_margin_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `debt_to_assets_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `total_operating_revenue_yoy_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `parent_netprofit_yoy_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `weighted_roe_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |

#### `overseas_market_daily`
- **用途**：隔夜海外股指与大宗商品日线（标普/纳指/道指/恒指/黄金/原油/铜等）
- **列数**：8 ｜ **主键**：`category`, `symbol`, `trade_day`, `publication_id` ｜ **索引**：`idx_overseas_cat_day` (category, trade_day, symbol, publication_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `category` | `TEXT` | PK#1, NOT NULL | 外部参考大类（commodity/macro_rate/shipping_energy_agri/us_13f/hk_ccass/tariff_sanction） |
| `symbol` | `TEXT` | PK#2, NOT NULL | 标准证券代码（带交易所后缀或 6 位代码） |
| `trade_day` | `TEXT` | PK#3, NOT NULL | 交易日（YYYY-MM-DD，ADR-01 数据所属日） |
| `publication_id` | `INTEGER` | PK#4, NOT NULL | 不可变发布批次 ID（关联 dataset_publication.id） |
| `name` | `TEXT` | NULL 允许 | 名称 |
| `close` | `REAL` | NULL 允许 | 收盘价（元） |
| `value` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `unit` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |

---

## 三、盘面总控派生库 `market_cockpit.sqlite`（6 业务表全字段）

> **物理路径**：`D:\数据\SerendipityDATAbase\market_cockpit.sqlite`（环境变量 `SERENDIPITY_COCKPIT_DB`）  
> **DDL 源码**：[store.py](../../../backend/app/market_cockpit/store.py) ｜ **同步引擎**：`market_cockpit/sync.py` & `macro_erp.py` ｜ **消费方**：`01 盘面总控` 4 子视图与 `06 外部参考` 宏观利率锚

#### `cockpit_sync_watermark`
- **用途**：盘面派生库各数据集同步水位与源指纹（支撑增量刷新）
- **列数**：6 ｜ **主键**：`dataset`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `dataset` | `TEXT` | PK | 数据集名称标识 |
| `first_trade_day` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |
| `last_trade_day` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |
| `row_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `source_fingerprint` | `TEXT` | NULL 允许 | SHA-256 内容/配置指纹哈希 |
| `synced_at_utc` | `TEXT` | NOT NULL | ISO-8601 时间戳 |

#### `etf_daily_flow_panel`
- **用途**：全市场 ETF 日频净申赎估算、份额变动与折溢价面板
- **列数**：15 ｜ **主键**：`trade_day`, `code` ｜ **索引**：`idx_etf_flow_code_day` (code, trade_day)；`idx_etf_flow_day_abs` (trade_day, est_net_flow_yuan)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `trade_day` | `TEXT` | PK#1, NOT NULL | 交易日（YYYY-MM-DD，ADR-01 数据所属日） |
| `code` | `TEXT` | PK#2, NOT NULL | 证券/ETF/板块代码 |
| `symbol` | `TEXT` | NOT NULL | 标准证券代码（带交易所后缀或 6 位代码） |
| `name` | `TEXT` | NULL 允许 | 名称 |
| `exchange` | `TEXT` | NULL 允许 | 交易所代码（SSE/SZSE/BSE 或 XSHG/XSHE） |
| `etf_type` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `category` | `TEXT` | NOT NULL, DEFAULT `'other'` | 外部参考大类（commodity/macro_rate/shipping_energy_agri/us_13f/hk_ccass/tariff_sanction） |
| `close` | `REAL` | NULL 允许 | 收盘价（元） |
| `pct_chg` | `REAL` | NULL 允许 | 日涨跌幅（%） |
| `amount_yuan` | `REAL` | NULL 允许 | 成交额（元；全站统一元口径，绝不混淆千元/万元） |
| `shares` | `REAL` | NULL 允许 | ETF 总份额 |
| `shares_change` | `REAL` | NULL 允许 | ETF 当日份额净变动 |
| `est_net_flow_yuan` | `REAL` | NULL 允许 | ETF 估算当日净申赎金额（份额变动 × 单位净值，元） |
| `unit_nav` | `REAL` | NULL 允许 | ETF 单位净值（元） |
| `premium_rate_pct` | `REAL` | NULL 允许 | ETF 折溢价率（(收盘价 - 单位净值) / 单位净值 × 100，%） |

#### `lhb_daily_detail`
- **用途**：龙虎榜营业部与机构席位每日买卖明细（元口径）
- **列数**：13 ｜ **主键**：`id` ｜ **索引**：`idx_lhb_day_inst` (trade_day, is_institution)；`idx_lhb_day_branch` (trade_day, branch_name)；`idx_lhb_day_symbol` (trade_day, symbol)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | PK | 自增主键 ID |
| `trade_day` | `TEXT` | NOT NULL | 交易日（YYYY-MM-DD，ADR-01 数据所属日） |
| `symbol` | `TEXT` | NOT NULL | 标准证券代码（带交易所后缀或 6 位代码） |
| `code6` | `TEXT` | NOT NULL | 6 位纯数字 A 股代码（如 600519） |
| `name` | `TEXT` | NULL 允许 | 名称 |
| `direction` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `seq_no` | `INTEGER` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `branch_name` | `TEXT` | NOT NULL | 龙虎榜营业部或机构专用席位名称 |
| `is_institution` | `INTEGER` | NOT NULL, DEFAULT `0` | 是否机构专用席位（1=是，0=否） |
| `buy_amount_yuan` | `REAL` | NULL 允许 | 买入金额（元） |
| `sell_amount_yuan` | `REAL` | NULL 允许 | 卖出金额（元） |
| `net_amount_yuan` | `REAL` | NULL 允许 | 买卖净额（元） |
| `lhb_type` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |

#### `limit_ladder_daily`
- **用途**：涨停连板天梯每日明细（首板/封板时间/开板次数/封单额/竞价与主线概念）
- **列数**：19 ｜ **主键**：`trade_day`, `symbol` ｜ **索引**：`idx_limit_ladder_day_status` (trade_day, status, streak)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `trade_day` | `TEXT` | PK#1, NOT NULL | 交易日（YYYY-MM-DD，ADR-01 数据所属日） |
| `symbol` | `TEXT` | PK#2, NOT NULL | 标准证券代码（带交易所后缀或 6 位代码） |
| `code6` | `TEXT` | NOT NULL | 6 位纯数字 A 股代码（如 600519） |
| `name` | `TEXT` | NULL 允许 | 名称 |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `streak` | `INTEGER` | NOT NULL, DEFAULT `0` | 连板天数 |
| `first_limit_time` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `last_limit_time` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `open_times` | `INTEGER` | NULL 允许 | 盘中炸板/开板次数 |
| `limit_order_yuan` | `REAL` | NULL 允许 | 封单金额（元） |
| `amount_yuan` | `REAL` | NULL 允许 | 成交额（元；全站统一元口径，绝不混淆千元/万元） |
| `turnover_rate` | `REAL` | NULL 允许 | 换手率（%） |
| `pct_chg` | `REAL` | NULL 允许 | 日涨跌幅（%） |
| `auction_chg` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `auction_amount_yuan` | `REAL` | NULL 允许 | 金额（元） |
| `main_net_amount_yuan` | `REAL` | NULL 允许 | 金额（元） |
| `sector` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `theme` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `reason` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |

#### `market_daily_macro_panel`
- **用途**：全市场日频宏观宽表（49 列：成交额/涨跌宽度/五路资金/两融/南北向/筹码/技术宽度/涨停晋级/竞价/期权 ATM IV）
- **列数**：49 ｜ **主键**：`trade_day`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `trade_day` | `TEXT` | PK | 交易日（YYYY-MM-DD，ADR-01 数据所属日） |
| `total_amount_yuan` | `REAL` | NULL 允许 | 金额（元） |
| `up_count` | `INTEGER` | NULL 允许 | 全市场上涨家数 |
| `down_count` | `INTEGER` | NULL 允许 | 全市场下跌家数 |
| `flat_count` | `INTEGER` | NULL 允许 | 全市场平盘家数 |
| `main_net_inflow` | `REAL` | NULL 允许 | 主力资金净流入额（元） |
| `mega_net_inflow` | `REAL` | NULL 允许 | 超大单净流入（元） |
| `large_net_inflow` | `REAL` | NULL 允许 | 大单净流入（元） |
| `mid_net_inflow` | `REAL` | NULL 允许 | 中单净流入（元） |
| `small_net_inflow` | `REAL` | NULL 允许 | 小单净流入（元） |
| `mainflow_stock_count` | `INTEGER` | NULL 允许 | 计数统计 |
| `margin_balance` | `REAL` | NULL 允许 | 融资余额（元） |
| `margin_buy_amount` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `margin_repay_amount` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `margin_net_buy` | `REAL` | NULL 允许 | 融资净买入额（元） |
| `short_sell_balance` | `REAL` | NULL 允许 | 融券余额（元） |
| `margin_total_balance` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `north_value` | `REAL` | NULL 允许 | 北向资金观测值 |
| `north_metric` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `north_unit` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `south_net_buy_hkd` | `REAL` | NULL 允许 | 南向港股通当日净买入（港元） |
| `south_cumulative_net_buy_hkd` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `avg_winner_rate` | `REAL` | NULL 允许 | 全市场筹码平均获利盘比例（%） |
| `chips_low_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `chips_high_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `chips_stock_count` | `INTEGER` | NULL 允许 | 计数统计 |
| `above_ma20_pct` | `REAL` | NULL 允许 | 站上 20 日均线个股占比（%） |
| `above_ma60_pct` | `REAL` | NULL 允许 | 站上 60 日均线个股占比（%） |
| `macd_golden_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `kdj_oversold_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `kdj_overbought_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `tech_stock_count` | `INTEGER` | NULL 允许 | 计数统计 |
| `limit_up_count` | `INTEGER` | NULL 允许 | 自然涨停家数 |
| `limit_down_count` | `INTEGER` | NULL 允许 | 跌停家数 |
| `touched_up_count` | `INTEGER` | NULL 允许 | 计数统计 |
| `broken_board_count` | `INTEGER` | NULL 允许 | 炸板家数 |
| `broken_board_rate` | `REAL` | NULL 允许 | 炸板率（炸板 / 触及涨停，%） |
| `max_streak` | `INTEGER` | NULL 允许 | 当日最高连板高度 |
| `streak_2_plus_count` | `INTEGER` | NULL 允许 | 计数统计 |
| `promotion_1_to_2_rate` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `promotion_2_to_3_rate` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `prev_limit_up_avg_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `limit_order_total_yuan` | `REAL` | NULL 允许 | 金额（元） |
| `auction_total_amount` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `auction_surge_count` | `INTEGER` | NULL 允许 | 计数统计 |
| `auction_plunge_count` | `INTEGER` | NULL 允许 | 计数统计 |
| `opt_atm_iv_300` | `REAL` | NULL 允许 | 沪深 300 期权平值隐含波动率 |
| `opt_atm_iv_50` | `REAL` | NULL 允许 | 上证 50 期权平值隐含波动率 |
| `opt_atm_iv_1000` | `REAL` | NULL 允许 | 中证 1000 期权平值隐含波动率 |

#### `market_macro_erp_panel`
- **用途**：E1 宏观股债定价锚面板（27 列：沪深300 市值加权 PE/盈利收益率/ERP 及 5Y/10Y 分位、中债/美债/信用/通胀利差、USDCNH 与政策气候；正式库 2,797 行 2016–2026）
- **列数**：27 ｜ **主键**：`trade_day`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `trade_day` | `TEXT` | PK | 交易日（YYYY-MM-DD，ADR-01 数据所属日） |
| `hs300_pe_ttm` | `REAL` | NULL 允许 | 沪深 300 市值加权滚动市盈率 |
| `hs300_earnings_yield_pct` | `REAL` | NULL 允许 | 沪深 300 盈利收益率（100 / PE_TTM，%） |
| `hs300_dv_ttm` | `REAL` | NULL 允许 | 沪深 300 滚动股息率（%） |
| `hs300_member_count` | `INTEGER` | NULL 允许 | 当日有效参与计算的沪深 300 成分股家数 |
| `pe_source` | `TEXT` | NULL 允许 | PE 来源标注（如 hs300_mcap_weighted） |
| `cn_10y_yield` | `REAL` | NULL 允许 | 中国 10 年期国债收益率（%） |
| `cn_1y_yield` | `REAL` | NULL 允许 | 中国 1 年期国债收益率（%） |
| `cn_aaa_10y_yield` | `REAL` | NULL 允许 | 中国 10 年期 AAA 信用债收益率（%） |
| `erp_pct` | `REAL` | NULL 允许 | 股债风险溢价 ERP（盈利收益率 - 中债 10Y，%） |
| `div_spread_pct` | `REAL` | NULL 允许 | 股息率利差（沪深 300 股息率 - 中债 10Y，%） |
| `cn_term_spread_bp` | `REAL` | NULL 允许 | 中债期限利差（10Y - 1Y，bp） |
| `cn_credit_spread_bp` | `REAL` | NULL 允许 | 中债信用利差（AAA 10Y - 国债 10Y，bp） |
| `us_10y_yield` | `REAL` | NULL 允许 | 美国 10 年期国债名义收益率（%） |
| `us_10y_real_yield` | `REAL` | NULL 允许 | 美国 10 年期 TIPS 实际收益率（%） |
| `us_breakeven_10y` | `REAL` | NULL 允许 | 美国 10 年期盈亏平衡通胀预期（%） |
| `cn_us_10y_spread_bp` | `REAL` | NULL 允许 | 中美 10Y 利差（中债 10Y - 美债 10Y，bp） |
| `usdcnh_close` | `REAL` | NULL 允许 | 离岸人民币汇率 USD/CNH 收盘价 |
| `erp_pct_rank_5y` | `REAL` | NULL 允许 | ERP 近 5 年滚动历史分位（0–100%） |
| `erp_pct_rank_10y` | `REAL` | NULL 允许 | ERP 近 10 年滚动历史分位（0–100%） |
| `policy_total` | `INTEGER` | NULL 允许 | 当日央行/部委宏观政策发文总数 |
| `monetary_cnt` | `INTEGER` | NULL 允许 | 当日货币政策类发文数 |
| `regulation_cnt` | `INTEGER` | NULL 允许 | 当日监管类发文数 |
| `enforcement_cnt` | `INTEGER` | NULL 允许 | 当日执法/处罚类发文数 |
| `policy_total_20d_ma` | `REAL` | NULL 允许 | 宏观政策发文数 20 日均线 |
| `monetary_cnt_20d_ma` | `REAL` | NULL 允许 | 货币政策发文数 20 日均线 |
| `regulation_cnt_20d_ma` | `REAL` | NULL 允许 | 监管政策发文数 20 日均线 |

---

## 四、V2 精简业务应用库 `serendipity_app.sqlite`（89 张活跃核心表全字段）

> **物理路径**：`D:\数据\SerendipityDATAbase\serendipity_app.sqlite`（环境变量 `SERENDIPITY_APP_DB`）  
> **DDL 源码**：[schema_app_core.sql](../../../db/schema_app_core.sql)（默认 `init_db()` 仅建这 89 张活跃核心表；WAL 模式 + 30s `busy_timeout` + `foreign_keys=ON`）

### A. 市场环境、板块发现与跨源映射（13 表）

#### `market_snapshot_daily_v2`
- **用途**：全市场日频盘面快照（简报与历史复盘缓存）
- **列数**：12 ｜ **主键**：`snapshot_id` ｜ **唯一约束**：UNIQUE(trade_date, snapshot_type) ｜ **索引**：`idx_market_snapshot_created_at` (created_at)；`idx_market_snapshot_trade_date` (trade_date, snapshot_type)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `snapshot_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `snapshot_at` | `TEXT` | NOT NULL | ISO-8601 时间戳 |
| `trade_date` | `TEXT` | NOT NULL | 交易日（YYYY-MM-DD） |
| `snapshot_type` | `TEXT` | NOT NULL, DEFAULT `'close'` | 业务字段（见对应模块源码契约） |
| `market_status` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `market_breadth_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`market_breadth` 详情） |
| `sector_leaders_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`sector_leaders` 详情） |
| `watch_quotes_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`watch_quotes` 详情） |
| `source_summary_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`source_summary` 详情） |
| `quality_flags_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`quality_flags` 详情） |
| `evidence_refs_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`evidence_refs` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `market_environment_snapshot_v2`
- **用途**：市场环境五维评分快照（market_regime_rule_score_v1）
- **列数**：16 ｜ **主键**：`snapshot_id` ｜ **唯一约束**：UNIQUE(trade_date, score_version) ｜ **索引**：`idx_market_environment_version_date` (score_version, trade_date)；`idx_market_environment_trade_date` (trade_date)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `snapshot_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `trade_date` | `TEXT` | NOT NULL | 交易日（YYYY-MM-DD） |
| `as_of` | `TEXT` | NOT NULL | 研究观测截止时间（ISO-8601，ADR-01） |
| `score_version` | `TEXT` | NOT NULL | 评分算法版本号 |
| `score_schema_version` | `TEXT` | NOT NULL, DEFAULT `'score_v2_protocol_v1'` | 版本号标识 |
| `total_score` | `REAL` | NOT NULL | 综合规则得分（0–100） |
| `regime_label` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `quality_status` | `TEXT` | NOT NULL, DEFAULT `'unknown'` | 数据质量等级（ready/passed/partial/degraded/blocked） |
| `confidence` | `REAL` | NULL 允许 | 置信度（0–1） |
| `features_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`features` 详情） |
| `weights_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`weights` 详情） |
| `factor_breakdown_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`factor_breakdown` 详情） |
| `source_quality_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`source_quality` 详情） |
| `evidence_refs_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`evidence_refs` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `macro_series_daily_v2`
- **用途**：宏观序列日频观测表
- **列数**：11 ｜ **主键**：`trade_date`, `series_id`, `source_id` ｜ **索引**：`idx_macro_series_date` (series_id, trade_date, source_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `trade_date` | `TEXT` | PK#1, NOT NULL | 交易日（YYYY-MM-DD） |
| `series_id` | `TEXT` | PK#2, NOT NULL | 主记录唯一标识 ID |
| `series_name` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `value` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `value_unit` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `source_id` | `TEXT` | PK#3, NOT NULL | 来源标识 ID |
| `fetched_at` | `TEXT` | NOT NULL | ISO-8601 时间戳 |
| `data_version` | `TEXT` | NOT NULL, DEFAULT `'macro_series_v1'` | 版本号标识 |
| `quality_status` | `TEXT` | NOT NULL, DEFAULT `'unknown'` | 数据质量等级（ready/passed/partial/degraded/blocked） |
| `raw_hash` | `TEXT` | NULL 允许 | SHA-256 内容/配置指纹哈希 |
| `raw_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`raw` 详情） |

#### `sector_anomaly_snapshot_v2`
- **用途**：板块异动扫描快照（Choice 可选诊断）
- **列数**：22 ｜ **主键**：`snapshot_id` ｜ **唯一约束**：UNIQUE(trade_date, sector_id, rule_version, profile_id, universe_snapshot_id) ｜ **索引**：`idx_sector_anomaly_snapshot_scope` (sector_type, trade_date, profile_id)；`idx_sector_anomaly_snapshot_date_score` (trade_date, anomaly_score)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `snapshot_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `trade_date` | `TEXT` | NOT NULL | 交易日（YYYY-MM-DD） |
| `sector_id` | `TEXT` | NOT NULL | 关联标识（`sector_id`） |
| `sector_type` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `sector_code` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `sector_name` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `universe_snapshot_id` | `TEXT` | NOT NULL | 全市场样本池标识（QDC 原生统一为 qdc_native_all_a） |
| `rule_version` | `TEXT` | NOT NULL | 版本号标识 |
| `profile_id` | `TEXT` | NOT NULL | 关联标识（`profile_id`） |
| `anomaly_score` | `REAL` | NULL 允许 | 分值指标 |
| `quality_status` | `TEXT` | NOT NULL | 数据质量等级（ready/passed/partial/degraded/blocked） |
| `capital_score` | `REAL` | NULL 允许 | 分值指标 |
| `cause_confidence` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `preheat_score` | `REAL` | NULL 允许 | 分值指标 |
| `risk_score` | `REAL` | NULL 允许 | 分值指标 |
| `capital_data_mode` | `TEXT` | NOT NULL, DEFAULT `'missing'` | 业务字段（见对应模块源码契约） |
| `components_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`components` 详情） |
| `evidence_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`evidence` 详情） |
| `missing_items_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`missing_items` 详情） |
| `future_data_used` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `sector_taxonomy_crosswalk_v2`
- **用途**：跨源板块分类对照表（东财/申万/Choice 对齐）
- **列数**：17 ｜ **主键**：`crosswalk_id` ｜ **唯一约束**：UNIQUE(from_source_id, from_sector_type, from_sector_code, to_source_id, to_sector_code, valid_from) ｜ **索引**：`idx_sector_crosswalk_to` (to_source_id, to_sector_type, to_sector_code, quality_status)；`idx_sector_crosswalk_from` (from_source_id, from_sector_type, from_sector_code, quality_status)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `crosswalk_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `from_source_id` | `TEXT` | NOT NULL | 关联标识（`from_source_id`） |
| `from_sector_type` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `from_sector_code` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `from_sector_name` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `to_source_id` | `TEXT` | NOT NULL | 关联标识（`to_source_id`） |
| `to_sector_type` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `to_sector_code` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `to_sector_name` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `relation_type` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `confidence` | `TEXT` | NOT NULL | 置信度（0–1） |
| `evidence_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`evidence` 详情） |
| `valid_from` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `valid_to` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `quality_status` | `TEXT` | NOT NULL, DEFAULT `'reviewed'` | 数据质量等级（ready/passed/partial/degraded/blocked） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `market_discovery_candidate_v2`
- **用途**：反向发现领域候选主表（市场发现 → 领域创建协同入口）
- **列数**：21 ｜ **主键**：`candidate_id` ｜ **唯一约束**：UNIQUE(source_snapshot_id, candidate_type, candidate_version) ｜ **索引**：`idx_market_discovery_candidate_status` (status, updated_at)；`idx_market_discovery_candidate_trigger` (trigger_date, candidate_score)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `candidate_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `candidate_type` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `candidate_name` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `trigger_date` | `TEXT` | NOT NULL | 日期（YYYY-MM-DD） |
| `sector_id` | `TEXT` | NOT NULL | 关联标识（`sector_id`） |
| `sector_type` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `sector_code` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `domain_id` | `TEXT` | NULL 允许 | 领域唯一标识（如 ai_server / humanoid_robot） |
| `status` | `TEXT` | NOT NULL, DEFAULT `'draft'` | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `candidate_version` | `INTEGER` | NOT NULL, DEFAULT `1` | 版本号标识 |
| `candidate_score` | `REAL` | NULL 允许 | 分值指标 |
| `diffusion_score` | `REAL` | NULL 允许 | 分值指标 |
| `preheat_score` | `REAL` | NULL 允许 | 分值指标 |
| `source_snapshot_id` | `TEXT` | NOT NULL | 关联标识（`source_snapshot_id`） |
| `source_snapshot_ids_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`source_snapshot_ids` 详情） |
| `candidate_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`candidate` 详情） |
| `evidence_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`evidence` 详情） |
| `validation_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`validation` 详情） |
| `future_data_used` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `market_discovery_candidate_message_v2`
- **用途**：候选协同治理讨论消息记录
- **列数**：6 ｜ **主键**：`message_id` ｜ **唯一约束**：UNIQUE(candidate_id, turn_no) ｜ **索引**：`idx_market_discovery_candidate_message` (candidate_id, turn_no)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `message_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `candidate_id` | `TEXT` | NOT NULL | 关联标识（`candidate_id`） |
| `turn_no` | `INTEGER` | NOT NULL | 业务字段（见对应模块源码契约） |
| `role` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `content` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `market_discovery_candidate_revision_v2`
- **用途**：候选草案修订版本记录
- **列数**：7 ｜ **主键**：`revision_id` ｜ **唯一约束**：UNIQUE(candidate_id, revision_no) ｜ **索引**：`idx_market_discovery_candidate_revision` (candidate_id, revision_no)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `revision_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `candidate_id` | `TEXT` | NOT NULL | 关联标识（`candidate_id`） |
| `revision_no` | `INTEGER` | NOT NULL | 业务字段（见对应模块源码契约） |
| `source` | `TEXT` | NOT NULL | 数据/新闻来源标识 |
| `candidate_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`candidate` 详情） |
| `validation_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`validation` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `candidate_governance_event_v2`
- **用途**：候选审批/驳回治理审计事件
- **列数**：8 ｜ **主键**：`event_id` ｜ **索引**：`idx_candidate_governance_event` (candidate_id, created_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `event_id` | `TEXT` | PK | 研究假设事件 ID |
| `candidate_id` | `TEXT` | NOT NULL | 关联标识（`candidate_id`） |
| `action` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `from_status` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `to_status` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `revision_id` | `TEXT` | NULL 允许 | 关联标识（`revision_id`） |
| `reason` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `overseas_commodity_daily_v2`
- **用途**：海外商品日频观测缓存
- **列数**：17 ｜ **主键**：`trade_date`, `series_id`, `source_id` ｜ **索引**：`idx_overseas_commodity_series_date` (series_id, trade_date, source_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `trade_date` | `TEXT` | PK#1, NOT NULL | 交易日（YYYY-MM-DD） |
| `series_id` | `TEXT` | PK#2, NOT NULL | 主记录唯一标识 ID |
| `series_name` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `open` | `REAL` | NULL 允许 | 开盘价（元，原始未复权） |
| `high` | `REAL` | NULL 允许 | 最高价（元） |
| `low` | `REAL` | NULL 允许 | 最低价（元） |
| `close` | `REAL` | NULL 允许 | 收盘价（元） |
| `volume` | `REAL` | NULL 允许 | 成交量（股；注意 QDC cn_daily_full / stock_daily 统一为股） |
| `position` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `settlement` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `value_unit` | `TEXT` | NOT NULL, DEFAULT `'source_native'` | 业务字段（见对应模块源码契约） |
| `source_id` | `TEXT` | PK#3, NOT NULL | 来源标识 ID |
| `fetched_at` | `TEXT` | NOT NULL | ISO-8601 时间戳 |
| `data_version` | `TEXT` | NOT NULL, DEFAULT `'overseas_commodity_v1'` | 版本号标识 |
| `quality_status` | `TEXT` | NOT NULL, DEFAULT `'unknown'` | 数据质量等级（ready/passed/partial/degraded/blocked） |
| `raw_hash` | `TEXT` | NULL 允许 | SHA-256 内容/配置指纹哈希 |
| `raw_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`raw` 详情） |

#### `overseas_fact_coverage_v2`
- **用途**：海外事实覆盖度统计
- **列数**：8 ｜ **主键**：`trade_date`, `series_id`, `source_id` ｜ **索引**：`idx_overseas_fact_coverage_status` (series_id, source_id, trade_date, fetch_status)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `trade_date` | `TEXT` | PK#1, NOT NULL | 交易日（YYYY-MM-DD） |
| `series_id` | `TEXT` | PK#2, NOT NULL | 主记录唯一标识 ID |
| `source_id` | `TEXT` | PK#3, NOT NULL | 来源标识 ID |
| `fetch_status` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `row_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `fetched_at` | `TEXT` | NOT NULL | ISO-8601 时间戳 |
| `quality_status` | `TEXT` | NOT NULL, DEFAULT `'unknown'` | 数据质量等级（ready/passed/partial/degraded/blocked） |
| `error_message` | `TEXT` | NULL 允许 | 错误摘要（脱敏，不含密钥） |

#### `overseas_fact_derived_daily_v2`
- **用途**：海外事实衍生指标日频缓存
- **列数**：17 ｜ **主键**：`trade_date`, `series_id`, `source_id`, `metric_version` ｜ **索引**：`idx_overseas_fact_derived_series_date` (series_id, trade_date, metric_version)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `trade_date` | `TEXT` | PK#1, NOT NULL | 交易日（YYYY-MM-DD） |
| `series_id` | `TEXT` | PK#2, NOT NULL | 主记录唯一标识 ID |
| `series_name` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `source_id` | `TEXT` | PK#3, NOT NULL | 来源标识 ID |
| `derived_source_id` | `TEXT` | NOT NULL, DEFAULT `'derived/overseas_fact_metrics_v1'` | 关联标识（`derived_source_id`） |
| `base_value` | `REAL` | NOT NULL | 业务字段（见对应模块源码契约） |
| `change_1d_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `change_5d_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `moving_avg_5` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `moving_avg_20` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `percentile_60` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `trend_label` | `TEXT` | NOT NULL, DEFAULT `'insufficient_history'` | 业务字段（见对应模块源码契约） |
| `lookback_observation_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `metric_version` | `TEXT` | PK#4, NOT NULL, DEFAULT `'overseas_fact_metrics_v1'` | 版本号标识 |
| `quality_status` | `TEXT` | NOT NULL, DEFAULT `'partial'` | 数据质量等级（ready/passed/partial/degraded/blocked） |
| `calculated_at` | `TEXT` | NOT NULL | ISO-8601 时间戳 |
| `calculation_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`calculation` 详情） |

#### `overseas_fact_context_link_v2`
- **用途**：海外事实与领域上下文关联配置
- **列数**：14 ｜ **主键**：`link_id` ｜ **唯一约束**：UNIQUE(trade_date, series_id, source_id, target_type, target_id, mapping_rule_id, metric_version) ｜ **索引**：`idx_overseas_fact_context_link_series` (series_id, trade_date, metric_version)；`idx_overseas_fact_context_link_target` (target_type, target_id, trade_date, metric_version)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `link_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `trade_date` | `TEXT` | NOT NULL | 交易日（YYYY-MM-DD） |
| `series_id` | `TEXT` | NOT NULL | 关联标识（`series_id`） |
| `series_name` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `source_id` | `TEXT` | NOT NULL | 来源标识 ID |
| `target_type` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `target_id` | `TEXT` | NOT NULL | 关联标识（`target_id`） |
| `relation_type` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `mapping_rule_id` | `TEXT` | NOT NULL | 关联标识（`mapping_rule_id`） |
| `confidence` | `REAL` | NOT NULL | 置信度（0–1） |
| `metric_version` | `TEXT` | NOT NULL | 版本号标识 |
| `quality_status` | `TEXT` | NOT NULL, DEFAULT `'passed'` | 数据质量等级（ready/passed/partial/degraded/blocked） |
| `evidence_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`evidence` 详情） |
| `linked_at` | `TEXT` | NOT NULL | ISO-8601 时间戳 |

### B. 全局标准对象图谱、领域快照与题材评分（12 表）

#### `standard_object_v2`
- **用途**：全局标准对象主档（唯一本质身份、类型、定义与身份哈希）
- **列数**：10 ｜ **主键**：`object_id` ｜ **唯一约束**：UNIQUE(identity_hash)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `object_id` | `TEXT` | PK | 全局标准对象 ID（关联 standard_object_v2） |
| `kind` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `name` | `TEXT` | NOT NULL | 名称 |
| `definition` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `identity_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `identity_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`identity` 详情） |
| `aliases_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`aliases` 详情） |
| `evidence_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`evidence` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `domain_node_binding_v2`
- **用途**：领域节点到全局标准对象的显式绑定（按 config_hash 版本隔离）
- **列数**：10 ｜ **主键**：`binding_id` ｜ **索引**：`idx_domain_node_binding_object` (object_id)；`idx_domain_node_binding_active` (UNIQUE domain_id, node_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `binding_id` | `TEXT` | PK | 领域节点-对象绑定 ID |
| `domain_id` | `TEXT` | NOT NULL | 领域唯一标识（如 ai_server / humanoid_robot） |
| `node_id` | `TEXT` | NOT NULL | 产业链节点 ID |
| `object_id` | `TEXT` | NOT NULL | 全局标准对象 ID（关联 standard_object_v2） |
| `config_hash` | `TEXT` | NOT NULL | 领域配置文件 SHA-256 指纹（用于版本锁定防漂移） |
| `research_profile_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`research_profile` 详情） |
| `reason` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `evidence_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`evidence` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `ended_at` | `TEXT` | NULL 允许 | ISO-8601 时间戳 |

#### `object_identity_resolution_v2`
- **用途**：节点身份解析与人工澄清裁决记录
- **列数**：16 ｜ **主键**：`resolution_id` ｜ **唯一约束**：UNIQUE(input_hash, catalog_hash)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `resolution_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `domain_id` | `TEXT` | NOT NULL | 领域唯一标识（如 ai_server / humanoid_robot） |
| `node_id` | `TEXT` | NOT NULL | 产业链节点 ID |
| `input_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `catalog_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `owner` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `claimed_at` | `TEXT` | NOT NULL | ISO-8601 时间戳 |
| `finished_at` | `TEXT` | NULL 允许 | 任务结束时间（UTC ISO-8601） |
| `request_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`request` 详情） |
| `answer_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`answer` 详情） |
| `raw_answer` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `error` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `task_run_id` | `INTEGER` | NULL 允许 | 关联标识（`task_run_id`） |
| `object_id` | `TEXT` | NULL 允许 | 全局标准对象 ID（关联 standard_object_v2） |
| `attempt_count` | `INTEGER` | NOT NULL | 计数统计 |

#### `object_profile_build_v2`
- **用途**：对象母画像构建任务状态与缓存
- **列数**：13 ｜ **主键**：`build_id` ｜ **唯一约束**：UNIQUE(object_id, input_hash)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `build_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `object_id` | `TEXT` | NOT NULL | 全局标准对象 ID（关联 standard_object_v2） |
| `input_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `request_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`request` 详情） |
| `answer_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`answer` 详情） |
| `raw_answer` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `task_run_id` | `INTEGER` | NULL 允许 | 关联标识（`task_run_id`） |
| `owner` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `claimed_at` | `TEXT` | NOT NULL | ISO-8601 时间戳 |
| `finished_at` | `TEXT` | NULL 允许 | 任务结束时间（UTC ISO-8601） |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `error` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `profile_version` | `INTEGER` | NULL 允许 | 版本号标识 |

#### `object_profile_snapshot_v2`
- **用途**：版本化对象母画像快照（结构化 claims 与出处证据）
- **列数**：5 ｜ **主键**：`object_id`, `version`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `object_id` | `TEXT` | PK#1, NOT NULL | 全局标准对象 ID（关联 standard_object_v2） |
| `version` | `INTEGER` | PK#2, NOT NULL | 业务字段（见对应模块源码契约） |
| `profile_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `content_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`content` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `object_navigation_card_v2`
- **用途**：对象专属导航简卡（v3，供新闻筛选与轻导航消费）
- **列数**：10 ｜ **主键**：`card_key`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `card_key` | `TEXT` | PK | 业务字段（见对应模块源码契约） |
| `object_id` | `TEXT` | NOT NULL | 全局标准对象 ID（关联 standard_object_v2） |
| `profile_version` | `INTEGER` | NOT NULL | 版本号标识 |
| `content_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `contract_version` | `TEXT` | NOT NULL | 版本号标识 |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `owner` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `claimed_at` | `TEXT` | NOT NULL | ISO-8601 时间戳 |
| `raw_answer` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `attempts_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`attempts` 详情） |

#### `object_facet_embedding_v2`
- **用途**：对象分面向量索引（支撑四通道召回与跨领域建边预剪枝）
- **列数**：4 ｜ **主键**：`facet_hash`, `model_revision`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `facet_hash` | `TEXT` | PK#1, NOT NULL | SHA-256 内容/配置指纹哈希 |
| `model_revision` | `TEXT` | PK#2, NOT NULL | 业务字段（见对应模块源码契约） |
| `vector_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`vector` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `object_relation_build_v2`
- **用途**：对象对业务关系建边构建记录（按组缓存、断点续跑）
- **列数**：9 ｜ **主键**：`input_hash`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `input_hash` | `TEXT` | PK | SHA-256 内容/配置指纹哈希 |
| `request_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`request` 详情） |
| `answer_json` | `TEXT` | NULL 允许 | 结构化 JSON 载荷（`answer` 详情） |
| `raw_answer` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `task_run_id` | `INTEGER` | NULL 允许 | 关联标识（`task_run_id`） |
| `owner` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `claimed_at` | `TEXT` | NOT NULL | ISO-8601 时间戳 |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `error` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |

#### `matching_network_snapshot_v2`
- **用途**：全局匹配网络不可变发布快照（含 rev=4+ 边角色/极性/时滞与全部绑定）
- **列数**：4 ｜ **主键**：`revision` ｜ **唯一约束**：UNIQUE(network_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `revision` | `INTEGER` | PK | 全局匹配网络单调递增发布版本号 |
| `network_id` | `TEXT` | NOT NULL | 匹配网络快照内容哈希 ID |
| `payload_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`payload` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `theme_score_snapshot_v2`
- **用途**：领域题材主线动态评分快照（qdc_native_all_a，0-LLM 刷新）
- **列数**：17 ｜ **主键**：`snapshot_id` ｜ **唯一约束**：UNIQUE(domain_id, theme_id, score_version, snapshot_date, universe_snapshot_id) ｜ **索引**：`idx_theme_score_snapshot_universe_scope` (universe_snapshot_id, snapshot_date)；`idx_theme_score_snapshot_version_date` (score_version, snapshot_date)；`idx_theme_score_snapshot_theme_date` (domain_id, theme_id, snapshot_date)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `snapshot_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `domain_id` | `TEXT` | NOT NULL | 领域唯一标识（如 ai_server / humanoid_robot） |
| `theme_id` | `TEXT` | NOT NULL | 关联标识（`theme_id`） |
| `theme_name` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `score_type` | `TEXT` | NOT NULL, DEFAULT `'theme_mainline'` | 业务字段（见对应模块源码契约） |
| `score_version` | `TEXT` | NOT NULL | 评分算法版本号 |
| `score_schema_version` | `TEXT` | NOT NULL, DEFAULT `'score_v2_protocol_v1'` | 版本号标识 |
| `universe_snapshot_id` | `TEXT` | NULL 允许 | 全市场样本池标识（QDC 原生统一为 qdc_native_all_a） |
| `scope_status` | `TEXT` | NOT NULL, DEFAULT `'scope_missing'` | 覆盖范围状态（qdc_native 等） |
| `snapshot_date` | `TEXT` | NOT NULL | 快照所属交易日（YYYY-MM-DD） |
| `as_of` | `TEXT` | NOT NULL | 研究观测截止时间（ISO-8601，ADR-01） |
| `total_score` | `REAL` | NOT NULL | 综合规则得分（0–100） |
| `rating` | `TEXT` | NULL 允许 | 评级档位 |
| `score_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`score` 详情） |
| `source_quality_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`source_quality` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `theme_stage_snapshot_v2`
- **用途**：领域题材阶段状态机快照（萌芽/主升/分歧/退潮）
- **列数**：21 ｜ **主键**：`stage_snapshot_id` ｜ **唯一约束**：UNIQUE(domain_id, theme_id, stage_version, snapshot_date, universe_snapshot_id) ｜ **索引**：`idx_theme_stage_snapshot_universe_scope` (universe_snapshot_id, snapshot_date)；`idx_theme_stage_snapshot_stage_date` (stage_label, snapshot_date)；`idx_theme_stage_snapshot_theme_date` (domain_id, theme_id, snapshot_date)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `stage_snapshot_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `domain_id` | `TEXT` | NOT NULL | 领域唯一标识（如 ai_server / humanoid_robot） |
| `theme_id` | `TEXT` | NOT NULL | 关联标识（`theme_id`） |
| `theme_name` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `stage_version` | `TEXT` | NOT NULL | 版本号标识 |
| `score_version` | `TEXT` | NOT NULL | 评分算法版本号 |
| `universe_snapshot_id` | `TEXT` | NULL 允许 | 全市场样本池标识（QDC 原生统一为 qdc_native_all_a） |
| `scope_status` | `TEXT` | NOT NULL, DEFAULT `'scope_missing'` | 覆盖范围状态（qdc_native 等） |
| `snapshot_date` | `TEXT` | NOT NULL | 快照所属交易日（YYYY-MM-DD） |
| `as_of` | `TEXT` | NOT NULL | 研究观测截止时间（ISO-8601，ADR-01） |
| `stage_label` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `stage_score` | `REAL` | NOT NULL | 分值指标 |
| `confidence` | `REAL` | NOT NULL, DEFAULT `0` | 置信度（0–1） |
| `previous_stage_label` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `stage_changed` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `features_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`features` 详情） |
| `weights_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`weights` 详情） |
| `source_quality_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`source_quality` 详情） |
| `evidence_refs_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`evidence_refs` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `chain_opportunity_snapshot_v2`
- **用途**：产业链节点瓶颈与机会评分快照（支撑领域作战图与瓶颈监控）
- **列数**：20 ｜ **主键**：`snapshot_id` ｜ **唯一约束**：UNIQUE(domain_id, node_id, score_version, snapshot_date, universe_snapshot_id) ｜ **索引**：`idx_chain_opportunity_snapshot_scope` (universe_snapshot_id, snapshot_date)；`idx_chain_opportunity_snapshot_score_date` (domain_id, total_score, snapshot_date)；`idx_chain_opportunity_snapshot_node_date` (domain_id, node_id, snapshot_date)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `snapshot_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `domain_id` | `TEXT` | NOT NULL | 领域唯一标识（如 ai_server / humanoid_robot） |
| `node_id` | `TEXT` | NOT NULL | 产业链节点 ID |
| `node_name` | `TEXT` | NOT NULL | 产业链节点名称 |
| `parent_node_id` | `TEXT` | NULL 允许 | 关联标识（`parent_node_id`） |
| `layer` | `INTEGER` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `layer_name` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `score_version` | `TEXT` | NOT NULL | 评分算法版本号 |
| `universe_snapshot_id` | `TEXT` | NULL 允许 | 全市场样本池标识（QDC 原生统一为 qdc_native_all_a） |
| `scope_status` | `TEXT` | NOT NULL, DEFAULT `'scope_missing'` | 覆盖范围状态（qdc_native 等） |
| `snapshot_date` | `TEXT` | NOT NULL | 快照所属交易日（YYYY-MM-DD） |
| `as_of` | `TEXT` | NOT NULL | 研究观测截止时间（ISO-8601，ADR-01） |
| `total_score` | `REAL` | NOT NULL | 综合规则得分（0–100） |
| `rating` | `TEXT` | NULL 允许 | 评级档位 |
| `quality_status` | `TEXT` | NOT NULL, DEFAULT `'unknown'` | 数据质量等级（ready/passed/partial/degraded/blocked） |
| `score_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`score` 详情） |
| `source_quality_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`source_quality` 详情） |
| `evidence_refs_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`evidence_refs` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

### C. 新闻采集、时间守卫、筛选与轻导航（18 表）

#### `news_policy_raw_v2`
- **用途**：新闻政策原始正文主表（去重入库、保留发布精度与时区元数据）
- **列数**：16 ｜ **主键**：`news_id` ｜ **索引**：`idx_news_policy_source_date` (source_id, event_date)；`idx_news_policy_stock_date` (stock_code, event_date)；`idx_news_policy_event_date` (event_date, published_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `news_id` | `TEXT` | PK | 系统内部新闻唯一 ID |
| `published_at` | `TEXT` | NULL 允许 | 市场可见发布时间（仅秒级+时区齐全时写入，否则 NULL，ADR-01/14） |
| `event_date` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |
| `title` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `summary` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `content` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `url` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `source` | `TEXT` | NULL 允许 | 数据/新闻来源标识 |
| `stock_code` | `TEXT` | NULL 允许 | 6 位 A 股代码 |
| `stock_name` | `TEXT` | NULL 允许 | 证券中文简称 |
| `source_id` | `TEXT` | NOT NULL | 来源标识 ID |
| `fetched_at` | `TEXT` | NOT NULL | ISO-8601 时间戳 |
| `data_version` | `TEXT` | NOT NULL, DEFAULT `'v0'` | 版本号标识 |
| `quality_status` | `TEXT` | NOT NULL, DEFAULT `'unknown'` | 数据质量等级（ready/passed/partial/degraded/blocked） |
| `raw_hash` | `TEXT` | NULL 允许 | SHA-256 内容/配置指纹哈希 |
| `raw_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`raw` 详情） |

#### `news_source_observation_v2`
- **用途**：新闻多源观测记录（记录首次发现时间 first_seen_at 与源标识）
- **列数**：8 ｜ **主键**：`news_id`, `source_article_id` ｜ **索引**：`idx_news_source_observation_source` (source_id, news_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `news_id` | `TEXT` | PK#1, NOT NULL | 系统内部新闻唯一 ID |
| `source_article_id` | `TEXT` | PK#2, NOT NULL | 主记录唯一标识 ID |
| `source_id` | `TEXT` | NOT NULL | 来源标识 ID |
| `source` | `TEXT` | NULL 允许 | 数据/新闻来源标识 |
| `url` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `raw_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `first_seen_at` | `TEXT` | NOT NULL | 系统首次观测到该记录的时间（绝不冒充 published_at） |
| `last_seen_at` | `TEXT` | NOT NULL | ISO-8601 时间戳 |

#### `news_intake_state_v2`
- **用途**：新闻入库消费状态表
- **列数**：6 ｜ **主键**：`news_id` ｜ **索引**：`idx_news_intake_lifecycle` (lifecycle_status, first_seen_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `news_id` | `TEXT` | PK | 系统内部新闻唯一 ID |
| `source_id` | `TEXT` | NOT NULL | 来源标识 ID |
| `first_seen_at` | `TEXT` | NOT NULL | 系统首次观测到该记录的时间（绝不冒充 published_at） |
| `lifecycle_status` | `TEXT` | NOT NULL, DEFAULT `'active'` | 业务字段（见对应模块源码契约） |
| `expired_at` | `TEXT` | NULL 允许 | ISO-8601 时间戳 |
| `content_hash` | `TEXT` | NULL 允许 | SHA-256 内容/配置指纹哈希 |

#### `news_source_checkpoint_v2`
- **用途**：各新闻采集源增量水位检查点
- **列数**：3 ｜ **主键**：`source_id`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `source_id` | `TEXT` | PK | 来源标识 ID |
| `successful_cutoff_at` | `TEXT` | NOT NULL | ISO-8601 时间戳 |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `news_archive_index_v2`
- **用途**：历史新闻归档检索索引
- **列数**：8 ｜ **主键**：`archive_id` ｜ **唯一约束**：UNIQUE(news_id, content_hash) ｜ **索引**：`idx_news_archive_hash` (content_hash)；`idx_news_archive_news` (news_id, archived_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `archive_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `news_id` | `TEXT` | NOT NULL | 系统内部新闻唯一 ID |
| `content_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `archive_uri` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `archive_format` | `TEXT` | NOT NULL, DEFAULT `'jsonl.gz'` | 业务字段（见对应模块源码契约） |
| `archive_status` | `TEXT` | NOT NULL, DEFAULT `'archived'` | 业务字段（见对应模块源码契约） |
| `byte_size` | `INTEGER` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `archived_at` | `TEXT` | NOT NULL | ISO-8601 时间戳 |

#### `news_routing_scope_v2`
- **用途**：新闻路由范围控制表
- **列数**：4 ｜ **主键**：`route_key` ｜ **索引**：`idx_news_routing_news` (news_id, created_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `route_key` | `TEXT` | PK | 业务字段（见对应模块源码契约） |
| `news_id` | `TEXT` | NOT NULL | 系统内部新闻唯一 ID |
| `input_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`input` 详情） |
| `created_at` | `REAL` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `news_event_profile_v2`
- **用途**：新闻源解析 v4 结构化事件画像（每篇只解析一次并锁定句段 span）
- **列数**：18 ｜ **主键**：`news_id`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `news_id` | `TEXT` | PK | 系统内部新闻唯一 ID |
| `input_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `material_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`material` 详情） |
| `request_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`request` 详情） |
| `prompt_version` | `TEXT` | NOT NULL | 版本号标识 |
| `schema_version` | `TEXT` | NOT NULL | 版本号标识 |
| `prompt_text` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `created_at` | `REAL` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `owner` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `lease_until` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `attempt_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `history_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`history` 详情） |
| `raw_answer` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `profile_json` | `TEXT` | NULL 允许 | 结构化 JSON 载荷（`profile` 详情） |
| `model` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `error` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `decided_at` | `REAL` | NULL 允许 | ISO-8601 时间戳 |

#### `news_driver_eligibility_v2`
- **用途**：宏观/市场共享驱动资格判别结果
- **列数**：14 ｜ **主键**：`news_id`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `news_id` | `TEXT` | PK | 系统内部新闻唯一 ID |
| `input_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `input_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`input` 详情） |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `created_at` | `REAL` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `owner` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `lease_until` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `attempt_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `history_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`history` 详情） |
| `raw_answer` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `answer_json` | `TEXT` | NULL 允许 | 结构化 JSON 载荷（`answer` 详情） |
| `model` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `error` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `decided_at` | `REAL` | NULL 允许 | ISO-8601 时间戳 |

#### `market_driver_reading_v2`
- **用途**：共享宏观/市场事件解读结果（跨领域复用）
- **列数**：18 ｜ **主键**：`reading_id` ｜ **唯一约束**：UNIQUE(news_id, driver_object_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `reading_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `news_id` | `TEXT` | NOT NULL | 系统内部新闻唯一 ID |
| `driver_object_id` | `TEXT` | NOT NULL | 关联标识（`driver_object_id`） |
| `driver_key` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `input_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `input_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`input` 详情） |
| `created_at` | `REAL` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `owner` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `lease_until` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `attempt_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `history_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`history` 详情） |
| `raw_answer` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `answer_json` | `TEXT` | NULL 允许 | 结构化 JSON 载荷（`answer` 详情） |
| `model` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `error` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `decided_at` | `REAL` | NULL 允许 | ISO-8601 时间戳 |
| `published_at` | `REAL` | NOT NULL | 市场可见发布时间（仅秒级+时区齐全时写入，否则 NULL，ADR-01/14） |

#### `news_screening_run_v2`
- **用途**：新闻多通道筛选批次运行记录
- **列数**：8 ｜ **主键**：`run_key` ｜ **索引**：`idx_news_screening_run_source` (news_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `run_key` | `TEXT` | PK | 业务字段（见对应模块源码契约） |
| `news_id` | `TEXT` | NOT NULL | 系统内部新闻唯一 ID |
| `input_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`input` 详情） |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `result_json` | `TEXT` | NULL 允许 | 结构化 JSON 载荷（`result` 详情） |
| `created_at` | `REAL` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `REAL` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |
| `completed_at` | `REAL` | NULL 允许 | ISO-8601 时间戳 |

#### `news_screening_task_v2`
- **用途**：新闻筛选任务单元队列
- **列数**：13 ｜ **主键**：`task_key` ｜ **索引**：`idx_news_screening_task_source` (news_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `task_key` | `TEXT` | PK | 业务字段（见对应模块源码契约） |
| `news_id` | `TEXT` | NOT NULL | 系统内部新闻唯一 ID |
| `payload_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`payload` 详情） |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `owner` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `lease_until` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `attempt_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `history_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`history` 详情） |
| `raw_answer` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `output_json` | `TEXT` | NULL 允许 | 结构化 JSON 载荷（`output` 详情） |
| `error` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `created_at` | `REAL` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `decided_at` | `REAL` | NULL 允许 | ISO-8601 时间戳 |

#### `news_screening_call_v2`
- **用途**：筛选阶段 LLM 调用明细与响应缓存
- **列数**：9 ｜ **主键**：`call_id` ｜ **索引**：`idx_news_screening_call_source` (news_id, started_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `call_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `news_id` | `TEXT` | NOT NULL | 系统内部新闻唯一 ID |
| `input_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `input_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`input` 详情） |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `result_json` | `TEXT` | NULL 允许 | 结构化 JSON 载荷（`result` 详情） |
| `error` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `started_at` | `REAL` | NOT NULL | 任务开始时间（UTC ISO-8601） |
| `finished_at` | `REAL` | NULL 允许 | 任务结束时间（UTC ISO-8601） |

#### `news_screening_consumption_v2`
- **用途**：筛选结果消费记录
- **列数**：6 ｜ **主键**：`receipt_id` ｜ **唯一约束**：UNIQUE(run_key, state_hash) ｜ **索引**：`idx_news_consumption_run` (run_key, receipt_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `receipt_id` | `INTEGER` | PK | 主记录唯一标识 ID |
| `run_key` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `state_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `result_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`result` 详情） |
| `created_at` | `REAL` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `news_screening_supersession_v2`
- **用途**：筛选版本替代记录
- **列数**：5 ｜ **主键**：`run_key`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `run_key` | `TEXT` | PK | 业务字段（见对应模块源码契约） |
| `replacement_key` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `old_run_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `replacement_state_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `created_at` | `REAL` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `news_navigation_job_v2`
- **用途**：文章级轻导航与批处理作业表
- **列数**：16 ｜ **主键**：`job_id`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `job_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `news_id` | `TEXT` | NOT NULL | 系统内部新闻唯一 ID |
| `run_key` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `source_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `packet_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`packet` 详情） |
| `packet_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `bindings_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`bindings` 详情） |
| `bindings_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `contract_version` | `TEXT` | NOT NULL | 版本号标识 |
| `prompt` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `created_at` | `REAL` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `decided_at` | `REAL` | NULL 允许 | ISO-8601 时间戳 |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `raw_answer` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `answer_hash` | `TEXT` | NOT NULL, DEFAULT `''` | SHA-256 内容/配置指纹哈希 |
| `attempts_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`attempts` 详情） |

#### `news_navigation_lease_v2`
- **用途**：轻导航并发租约防重入锁表
- **列数**：3 ｜ **主键**：`news_id`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `news_id` | `TEXT` | PK | 系统内部新闻唯一 ID |
| `owner` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `claimed_at` | `REAL` | NOT NULL | ISO-8601 时间戳 |

#### `news_navigation_pair_v2`
- **用途**：文章-对象轻导航关联对（含方向、机制与条件）
- **列数**：4 ｜ **主键**：`news_id`, `object_id`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `news_id` | `TEXT` | PK#1, NOT NULL | 系统内部新闻唯一 ID |
| `object_id` | `TEXT` | PK#2, NOT NULL | 全局标准对象 ID（关联 standard_object_v2） |
| `job_id` | `TEXT` | NOT NULL | 关联标识（`job_id`） |
| `label` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |

#### `news_navigation_research_v2`
- **用途**：用户按需多轮精读问答留痕表（/text-research/ask）
- **列数**：11 ｜ **主键**：`research_id`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `research_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `news_id` | `TEXT` | NOT NULL | 系统内部新闻唯一 ID |
| `object_id` | `TEXT` | NOT NULL | 全局标准对象 ID（关联 standard_object_v2） |
| `input_json` | `TEXT` | NOT NULL | 结构化 JSON 载荷（`input` 详情） |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `owner` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `claimed_at` | `REAL` | NOT NULL | ISO-8601 时间戳 |
| `decided_at` | `REAL` | NULL 允许 | ISO-8601 时间戳 |
| `answer` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `answer_hash` | `TEXT` | NOT NULL, DEFAULT `''` | SHA-256 内容/配置指纹哈希 |
| `attempts_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`attempts` 详情） |

### D. 个股评分、研究假设账本、回测与个人资产（23 表）

#### `stock_score_snapshot_v2`
- **用途**：个股评分历史快照（stock_fact_rule_v3 / 兼容历史规则）
- **列数**：22 ｜ **主键**：`snapshot_id` ｜ **唯一约束**：UNIQUE(stock_code, score_kind, score_version, analysis_cutoff, universe_snapshot_id, domain_id, chain_node_id, config_hash) ｜ **索引**：`idx_stock_score_snapshot_context` (domain_id, chain_node_id, config_hash, universe_snapshot_id, analysis_cutoff)；`idx_stock_score_snapshot_universe_scope` (universe_snapshot_id, snapshot_date)；`idx_stock_score_snapshot_version_date` (score_version, snapshot_date)；`idx_stock_score_snapshot_stock_date` (stock_code, snapshot_date)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `snapshot_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `stock_code` | `TEXT` | NOT NULL | 6 位 A 股代码 |
| `stock_name` | `TEXT` | NULL 允许 | 证券中文简称 |
| `score_type` | `TEXT` | NOT NULL, DEFAULT `'stock_alpha'` | 业务字段（见对应模块源码契约） |
| `score_version` | `TEXT` | NOT NULL | 评分算法版本号 |
| `score_schema_version` | `TEXT` | NOT NULL, DEFAULT `'score_v2_protocol_v1'` | 版本号标识 |
| `universe_snapshot_id` | `TEXT` | NOT NULL | 全市场样本池标识（QDC 原生统一为 qdc_native_all_a） |
| `scope_status` | `TEXT` | NOT NULL | 覆盖范围状态（qdc_native 等） |
| `snapshot_date` | `TEXT` | NOT NULL | 快照所属交易日（YYYY-MM-DD） |
| `as_of` | `TEXT` | NOT NULL | 研究观测截止时间（ISO-8601，ADR-01） |
| `total_score` | `REAL` | NOT NULL | 综合规则得分（0–100） |
| `rating` | `TEXT` | NULL 允许 | 评级档位 |
| `score_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`score` 详情） |
| `source_quality_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`source_quality` 详情） |
| `evidence_record_key` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |
| `score_kind` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `analysis_cutoff` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `domain_id` | `TEXT` | NOT NULL | 领域唯一标识（如 ai_server / humanoid_robot） |
| `chain_node_id` | `TEXT` | NOT NULL | 关联标识（`chain_node_id`） |
| `config_hash` | `TEXT` | NOT NULL | 领域配置文件 SHA-256 指纹（用于版本锁定防漂移） |

#### `trade_signal_snapshot_v2`
- **用途**：个股动作信号与约束条件点时快照
- **列数**：19 ｜ **主键**：`snapshot_id` ｜ **索引**：`idx_trade_signal_snapshot_scope` (universe_snapshot_id, snapshot_date)；`idx_trade_signal_snapshot_action_date` (action_label, snapshot_date)；`idx_trade_signal_snapshot_domain_date` (domain_id, snapshot_date)；`idx_trade_signal_snapshot_stock_date` (stock_code, snapshot_date)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `snapshot_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `stock_code` | `TEXT` | NOT NULL | 6 位 A 股代码 |
| `stock_name` | `TEXT` | NULL 允许 | 证券中文简称 |
| `domain_id` | `TEXT` | NULL 允许 | 领域唯一标识（如 ai_server / humanoid_robot） |
| `theme_id` | `TEXT` | NULL 允许 | 关联标识（`theme_id`） |
| `chain_node_id` | `TEXT` | NULL 允许 | 关联标识（`chain_node_id`） |
| `score_type` | `TEXT` | NOT NULL, DEFAULT `'trade_signal'` | 业务字段（见对应模块源码契约） |
| `score_version` | `TEXT` | NOT NULL | 评分算法版本号 |
| `score_schema_version` | `TEXT` | NOT NULL, DEFAULT `'score_v2_protocol_v1'` | 版本号标识 |
| `universe_snapshot_id` | `TEXT` | NULL 允许 | 全市场样本池标识（QDC 原生统一为 qdc_native_all_a） |
| `scope_status` | `TEXT` | NOT NULL, DEFAULT `'scope_missing'` | 覆盖范围状态（qdc_native 等） |
| `snapshot_date` | `TEXT` | NOT NULL | 快照所属交易日（YYYY-MM-DD） |
| `as_of` | `TEXT` | NOT NULL | 研究观测截止时间（ISO-8601，ADR-01） |
| `total_score` | `REAL` | NOT NULL | 综合规则得分（0–100） |
| `action_label` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `score_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`score` 详情） |
| `source_quality_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`source_quality` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `trade_signal_review_v2`
- **用途**：动作信号事后复核评估记录
- **列数**：26 ｜ **主键**：`review_id` ｜ **唯一约束**：UNIQUE(snapshot_id, horizon_days) ｜ **索引**：`idx_trade_signal_review_action_horizon` (action_label, horizon_days, snapshot_date)；`idx_trade_signal_review_stock_date` (stock_code, snapshot_date)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `review_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `snapshot_id` | `TEXT` | NOT NULL | 关联标识（`snapshot_id`） |
| `stock_code` | `TEXT` | NOT NULL | 6 位 A 股代码 |
| `stock_name` | `TEXT` | NULL 允许 | 证券中文简称 |
| `domain_id` | `TEXT` | NULL 允许 | 领域唯一标识（如 ai_server / humanoid_robot） |
| `theme_id` | `TEXT` | NULL 允许 | 关联标识（`theme_id`） |
| `chain_node_id` | `TEXT` | NULL 允许 | 关联标识（`chain_node_id`） |
| `score_version` | `TEXT` | NOT NULL | 评分算法版本号 |
| `review_version` | `TEXT` | NOT NULL | 版本号标识 |
| `universe_snapshot_id` | `TEXT` | NULL 允许 | 全市场样本池标识（QDC 原生统一为 qdc_native_all_a） |
| `scope_status` | `TEXT` | NOT NULL, DEFAULT `'scope_missing'` | 覆盖范围状态（qdc_native 等） |
| `snapshot_date` | `TEXT` | NOT NULL | 快照所属交易日（YYYY-MM-DD） |
| `action_label` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `total_score` | `REAL` | NULL 允许 | 综合规则得分（0–100） |
| `horizon_days` | `INTEGER` | NOT NULL | 业务字段（见对应模块源码契约） |
| `entry_trade_date` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |
| `entry_price` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `exit_trade_date` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |
| `exit_price` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `forward_return_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `max_drawdown_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `quality_status` | `TEXT` | NOT NULL, DEFAULT `'unknown'` | 数据质量等级（ready/passed/partial/degraded/blocked） |
| `detail_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`detail` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `historical_signal_replay_v2`
- **用途**：点时历史联动回放结果表
- **列数**：15 ｜ **主键**：`replay_key` ｜ **唯一约束**：UNIQUE(replay_date, domain_id, mode) ｜ **索引**：`idx_historical_signal_replay_domain_date` (domain_id, replay_date)；`idx_historical_signal_replay_run_date` (run_id, replay_date)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `replay_key` | `TEXT` | PK | 业务字段（见对应模块源码契约） |
| `run_id` | `TEXT` | NOT NULL | 运行批次唯一 ID |
| `replay_date` | `TEXT` | NOT NULL | 日期（YYYY-MM-DD） |
| `domain_id` | `TEXT` | NOT NULL | 领域唯一标识（如 ai_server / humanoid_robot） |
| `mode` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `signal_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `review_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `settled_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `partial_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `missing_input_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `quality_status` | `TEXT` | NOT NULL, DEFAULT `'unknown'` | 数据质量等级（ready/passed/partial/degraded/blocked） |
| `detail_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`detail` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `catalyst_event_v2`
- **用途**：结构化催化事件表（旧催化兼容与显式催化留痕）
- **列数**：28 ｜ **主键**：`event_id` ｜ **索引**：`idx_catalyst_event_news` (news_id, updated_at)；`idx_catalyst_event_type_direction` (event_type, direction, event_date)；`idx_catalyst_event_domain_theme` (domain_id, theme_id, event_date)；`idx_catalyst_event_date` (event_date, event_time)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `event_id` | `TEXT` | PK | 研究假设事件 ID |
| `news_id` | `TEXT` | NOT NULL | 系统内部新闻唯一 ID |
| `event_date` | `TEXT` | NOT NULL | 日期（YYYY-MM-DD） |
| `event_time` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `as_of` | `TEXT` | NOT NULL | 研究观测截止时间（ISO-8601，ADR-01） |
| `published_at` | `TEXT` | NULL 允许 | 市场可见发布时间（仅秒级+时区齐全时写入，否则 NULL，ADR-01/14） |
| `event_type` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `direction` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `impact_scope` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `impact_score` | `REAL` | NOT NULL | 分值指标 |
| `freshness_score` | `REAL` | NOT NULL | 分值指标 |
| `confidence` | `REAL` | NOT NULL | 置信度（0–1） |
| `domain_id` | `TEXT` | NULL 允许 | 领域唯一标识（如 ai_server / humanoid_robot） |
| `theme_id` | `TEXT` | NULL 允许 | 关联标识（`theme_id`） |
| `chain_node_id` | `TEXT` | NULL 允许 | 关联标识（`chain_node_id`） |
| `stock_code` | `TEXT` | NULL 允许 | 6 位 A 股代码 |
| `stock_name` | `TEXT` | NULL 允许 | 证券中文简称 |
| `title` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `summary` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `source` | `TEXT` | NULL 允许 | 数据/新闻来源标识 |
| `source_id` | `TEXT` | NOT NULL | 来源标识 ID |
| `url` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `matched_terms_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`matched_terms` 详情） |
| `evidence_refs_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`evidence_refs` 详情） |
| `features_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`features` 详情） |
| `quality_status` | `TEXT` | NOT NULL, DEFAULT `'unknown'` | 数据质量等级（ready/passed/partial/degraded/blocked） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `research_event_v2`
- **用途**：研究假设事件主档（支持快捷建档 quick-create 与手工创建）
- **列数**：13 ｜ **主键**：`research_event_id` ｜ **索引**：`idx_research_event_universe_scope` (universe_snapshot_id, event_time)；`idx_research_event_domain_theme` (domain_id, theme_id, event_time)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `research_event_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `event_time` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `event_type` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `domain_id` | `TEXT` | NULL 允许 | 领域唯一标识（如 ai_server / humanoid_robot） |
| `theme_id` | `TEXT` | NULL 允许 | 关联标识（`theme_id`） |
| `chain_node_id` | `TEXT` | NULL 允许 | 关联标识（`chain_node_id`） |
| `universe_snapshot_id` | `TEXT` | NULL 允许 | 全市场样本池标识（QDC 原生统一为 qdc_native_all_a） |
| `scope_status` | `TEXT` | NOT NULL, DEFAULT `'scope_missing'` | 覆盖范围状态（qdc_native 等） |
| `source_score_record_key` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `user_note` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `status` | `TEXT` | NOT NULL, DEFAULT `'active'` | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `metadata_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`metadata` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `research_basket_v2`
- **用途**：研究假设对应固定观察篮子（锁定建档日成分与基准价）
- **列数**：9 ｜ **主键**：`research_event_id`, `stock_code` ｜ **索引**：`idx_research_basket_stock` (stock_code, entry_trade_date)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `research_event_id` | `TEXT` | PK#1, NOT NULL | 主记录唯一标识 ID |
| `universe_snapshot_id` | `TEXT` | NULL 允许 | 全市场样本池标识（QDC 原生统一为 qdc_native_all_a） |
| `stock_code` | `TEXT` | PK#2, NOT NULL | 6 位 A 股代码 |
| `stock_name` | `TEXT` | NULL 允许 | 证券中文简称 |
| `weight` | `REAL` | NOT NULL | 业务字段（见对应模块源码契约） |
| `entry_trade_date` | `TEXT` | NOT NULL | 日期（YYYY-MM-DD） |
| `entry_price` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `selection_reason_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`selection_reason` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `research_basket_return_v2`
- **用途**：研究篮子 T+5 / T+10 / T+20 hfq 结算收益与归因
- **列数**：11 ｜ **主键**：`research_event_id`, `horizon_days`, `calc_date` ｜ **索引**：`idx_research_return_universe_scope` (universe_snapshot_id, calc_date)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `research_event_id` | `TEXT` | PK#1, NOT NULL | 主记录唯一标识 ID |
| `universe_snapshot_id` | `TEXT` | NULL 允许 | 全市场样本池标识（QDC 原生统一为 qdc_native_all_a） |
| `horizon_days` | `INTEGER` | PK#2, NOT NULL | 业务字段（见对应模块源码契约） |
| `calc_date` | `TEXT` | PK#3, NOT NULL | 日期（YYYY-MM-DD） |
| `basket_return_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `benchmark_return_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `excess_return_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `max_drawdown_pct` | `REAL` | NULL 允许 | 百分比或比率指标 |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `detail_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`detail` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `research_event_ai_report_v2`
- **用途**：研究事件受控 AI 复盘报告（按 SHA-256 input_signature 缓存）
- **列数**：19 ｜ **主键**：`report_id` ｜ **唯一约束**：UNIQUE(research_event_id, report_version, input_signature) ｜ **索引**：`idx_research_event_ai_report_latest` (research_event_id, report_version, updated_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `report_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `research_event_id` | `TEXT` | NOT NULL | 关联标识（`research_event_id`） |
| `report_version` | `TEXT` | NOT NULL | 版本号标识 |
| `input_signature` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `status` | `TEXT` | NOT NULL, DEFAULT `'success'` | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `content` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `sections_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`sections` 详情） |
| `input_quality_status` | `TEXT` | NOT NULL, DEFAULT `'unknown'` | 业务字段（见对应模块源码契约） |
| `settlement_status` | `TEXT` | NOT NULL, DEFAULT `'pending'` | 业务字段（见对应模块源码契约） |
| `source_tables_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`source_tables` 详情） |
| `source_dates_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`source_dates` 详情） |
| `facts_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`facts` 详情） |
| `caption` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `model` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `key_slot` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `selection_reason` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `fallback_used` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `research_event_ai_report_feedback_v2`
- **用途**：AI 复盘报告人工评分与反馈记录
- **列数**：9 ｜ **主键**：`feedback_id` ｜ **唯一约束**：UNIQUE(report_id) ｜ **索引**：`idx_research_event_ai_report_feedback_event` (research_event_id, updated_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `feedback_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `report_id` | `TEXT` | NOT NULL | 关联标识（`report_id`） |
| `research_event_id` | `TEXT` | NOT NULL | 关联标识（`research_event_id`） |
| `report_version` | `TEXT` | NOT NULL | 版本号标识 |
| `input_signature` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `rating` | `TEXT` | NOT NULL | 评级档位 |
| `comment` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `daily_brief_comment_v2`
- **用途**：工作台受控 AI 辅助短评缓存（403 门禁触发）
- **列数**：17 ｜ **主键**：`comment_id` ｜ **唯一约束**：UNIQUE(trade_date, domain_id, comment_version) ｜ **索引**：`idx_daily_brief_comment_domain_date` (domain_id, trade_date)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `comment_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `trade_date` | `TEXT` | NOT NULL | 交易日（YYYY-MM-DD） |
| `domain_id` | `TEXT` | NOT NULL | 领域唯一标识（如 ai_server / humanoid_robot） |
| `comment_version` | `TEXT` | NOT NULL | 版本号标识 |
| `status` | `TEXT` | NOT NULL, DEFAULT `'success'` | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `content` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `sections_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`sections` 详情） |
| `caption` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `model` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `key_slot` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `selection_reason` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `fallback_used` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `input_quality_status` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `source_tables_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`source_tables` 详情） |
| `source_dates_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`source_dates` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `backtest_run_v2`
- **用途**：投资检验静态/定期再平衡回测主表
- **列数**：24 ｜ **主键**：`run_id` ｜ **索引**：`idx_backtest_run_status_time` (status, created_at)；`idx_backtest_run_snapshot_time` (universe_snapshot_id, created_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `run_id` | `TEXT` | PK | 运行批次唯一 ID |
| `universe_snapshot_id` | `TEXT` | NOT NULL | 全市场样本池标识（QDC 原生统一为 qdc_native_all_a） |
| `strategy_id` | `TEXT` | NOT NULL | 量化策略唯一 ID |
| `entry_date` | `TEXT` | NOT NULL | 日期（YYYY-MM-DD） |
| `requested_end_date` | `TEXT` | NOT NULL | 日期（YYYY-MM-DD） |
| `exit_date` | `TEXT` | NOT NULL | 日期（YYYY-MM-DD） |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `position_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `input_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`input` 详情） |
| `summary_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`summary` 详情） |
| `provenance_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`provenance` 详情） |
| `entry_policy` | `TEXT` | NOT NULL, DEFAULT `'first_valid_open'` | 业务字段（见对应模块源码契约） |
| `weight_policy` | `TEXT` | NOT NULL, DEFAULT `'equal_weight_fixed_target'` | 业务字段（见对应模块源码契约） |
| `valuation_policy` | `TEXT` | NOT NULL, DEFAULT `'carry_forward_last_close'` | 业务字段（见对应模块源码契约） |
| `resume_execution_policy` | `TEXT` | NOT NULL, DEFAULT `'resume_open'` | 业务字段（见对应模块源码契约） |
| `end_date_policy` | `TEXT` | NOT NULL, DEFAULT `'mark_unrealized_if_unavailable'` | 业务字段（见对应模块源码契约） |
| `settlement_policy` | `TEXT` | NOT NULL, DEFAULT `'none'` | 业务字段（见对应模块源码契约） |
| `max_settlement_days` | `INTEGER` | NOT NULL, DEFAULT `20` | 业务字段（见对应模块源码契约） |
| `pricing_mode` | `TEXT` | NOT NULL, DEFAULT `'raw'` | 业务字段（见对应模块源码契约） |
| `cost_model` | `TEXT` | NOT NULL, DEFAULT `'zero'` | 业务字段（见对应模块源码契约） |
| `execution_constraint_model` | `TEXT` | NOT NULL, DEFAULT `'valuation_only'` | 业务字段（见对应模块源码契约） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `finished_at` | `TEXT` | NULL 允许 | 任务结束时间（UTC ISO-8601） |
| `error_message` | `TEXT` | NULL 允许 | 错误摘要（脱敏，不含密钥） |

#### `backtest_position_v2`
- **用途**：投资检验持仓明细表
- **列数**：18 ｜ **主键**：`run_id`, `stock_code` ｜ **索引**：`idx_backtest_position_return` (run_id, return_pct)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `run_id` | `TEXT` | PK#1, NOT NULL | 运行批次唯一 ID |
| `stock_code` | `TEXT` | PK#2, NOT NULL | 6 位 A 股代码 |
| `canonical_name` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `weight` | `REAL` | NOT NULL | 业务字段（见对应模块源码契约） |
| `entry_price` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `exit_price` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `entry_close` | `REAL` | NOT NULL | 业务字段（见对应模块源码契约） |
| `exit_close` | `REAL` | NOT NULL | 业务字段（见对应模块源码契约） |
| `return_pct` | `REAL` | NOT NULL | 百分比或比率指标 |
| `entry_quality_status` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `exit_quality_status` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `source_ids_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`source_ids` 详情） |
| `actual_entry_date` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |
| `actual_exit_date` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |
| `entry_valuation_method` | `TEXT` | NOT NULL, DEFAULT `'actual_open'` | 业务字段（见对应模块源码契约） |
| `exit_valuation_method` | `TEXT` | NOT NULL, DEFAULT `'actual_close'` | 业务字段（见对应模块源码契约） |
| `is_stale_mark` | `INTEGER` | NOT NULL, DEFAULT `0` | 布尔标记（0/1） |
| `is_realizable` | `INTEGER` | NOT NULL, DEFAULT `1` | 布尔标记（0/1） |

#### `backtest_order_fact_v2`
- **用途**：投资检验逐笔调仓与涨跌停/停牌拦截事实表
- **列数**：18 ｜ **主键**：`run_id`, `order_id`, `source_id` ｜ **索引**：`idx_backtest_order_fact_run_date` (run_id, trade_date, stock_code, order_side)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `run_id` | `TEXT` | PK#1, NOT NULL | 运行批次唯一 ID |
| `order_id` | `TEXT` | PK#2, NOT NULL | 主记录唯一标识 ID |
| `stock_code` | `TEXT` | NOT NULL | 6 位 A 股代码 |
| `order_side` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `trade_date` | `TEXT` | NOT NULL | 交易日（YYYY-MM-DD） |
| `order_timestamp` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `order_status` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `order_quantity` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `filled_quantity` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `average_fill_price` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `queue_position` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `matched_volume` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `partial_fill_rule` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `source_id` | `TEXT` | PK#3, NOT NULL | 来源标识 ID |
| `fetched_at` | `TEXT` | NOT NULL | ISO-8601 时间戳 |
| `data_version` | `TEXT` | NOT NULL, DEFAULT `'order_fact_v1'` | 版本号标识 |
| `quality_status` | `TEXT` | NOT NULL, DEFAULT `'unknown'` | 数据质量等级（ready/passed/partial/degraded/blocked） |
| `raw_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`raw` 详情） |

#### `backtest_order_fact_coverage_v2`
- **用途**：回测订单可执行事实覆盖率统计
- **列数**：8 ｜ **主键**：`run_id`, `source_id` ｜ **索引**：`idx_backtest_order_fact_coverage_status` (run_id, fetch_status, source_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `run_id` | `TEXT` | PK#1, NOT NULL | 运行批次唯一 ID |
| `source_id` | `TEXT` | PK#2, NOT NULL | 来源标识 ID |
| `fetch_status` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `row_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `fetched_at` | `TEXT` | NOT NULL | ISO-8601 时间戳 |
| `quality_status` | `TEXT` | NOT NULL, DEFAULT `'unknown'` | 数据质量等级（ready/passed/partial/degraded/blocked） |
| `missing_fields_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`missing_fields` 详情） |
| `error_message` | `TEXT` | NULL 允许 | 错误摘要（脱敏，不含密钥） |

#### `backtest_equity_curve_v2`
- **用途**：投资检验日频净值与基准超额曲线
- **列数**：11 ｜ **主键**：`run_id`, `trade_date` ｜ **索引**：`idx_backtest_equity_curve_date` (run_id, trade_date)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `run_id` | `TEXT` | PK#1, NOT NULL | 运行批次唯一 ID |
| `trade_date` | `TEXT` | PK#2, NOT NULL | 交易日（YYYY-MM-DD） |
| `portfolio_value` | `REAL` | NOT NULL | 业务字段（见对应模块源码契约） |
| `cash_value` | `REAL` | NOT NULL | 业务字段（见对应模块源码契约） |
| `invested_value` | `REAL` | NOT NULL | 业务字段（见对应模块源码契约） |
| `daily_return_pct` | `REAL` | NOT NULL | 百分比或比率指标 |
| `actual_price_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `stale_mark_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `delayed_entry_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `unrealized_position_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `quality_status` | `TEXT` | NOT NULL, DEFAULT `'unknown'` | 数据质量等级（ready/passed/partial/degraded/blocked） |

#### `backtest_analytics_v2`
- **用途**：投资检验绩效统计与行业归因分析
- **列数**：12 ｜ **主键**：`analytics_id` ｜ **唯一约束**：UNIQUE(run_id) ｜ **索引**：`idx_backtest_analytics_version` (analytics_version, created_at)；`idx_backtest_analytics_run` (run_id, created_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `analytics_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `run_id` | `TEXT` | NOT NULL | 运行批次唯一 ID |
| `analytics_version` | `TEXT` | NOT NULL | 版本号标识 |
| `summary_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`summary` 详情） |
| `risk_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`risk` 详情） |
| `exposure_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`exposure` 详情） |
| `attribution_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`attribution` 详情） |
| `benchmark_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`benchmark` 详情） |
| `quality_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`quality` 详情） |
| `series_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`series` 详情） |
| `input_equity_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `user_watchlist_item_v1`
- **用途**：工作台个人自选池（分组/置顶/排序/备注，UNIQUE(group_name, stock_code)）
- **列数**：9 ｜ **主键**：`item_id` ｜ **唯一约束**：UNIQUE(group_name, stock_code) ｜ **索引**：`idx_user_watchlist_group_sort` (group_name, pinned, sort_order, updated_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `item_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `group_name` | `TEXT` | NOT NULL, DEFAULT `'核心关注'` | 业务字段（见对应模块源码契约） |
| `stock_code` | `TEXT` | NOT NULL | 6 位 A 股代码 |
| `stock_name` | `TEXT` | NULL 允许 | 证券中文简称 |
| `note` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `pinned` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `sort_order` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `user_research_note_v1`
- **用途**：E0/E6 + R4 4 类研究主体个人研判备注与结构化逻辑证伪红线主表（PK: subject_type + subject_key）
- **列数**：5 ｜ **主键**：`subject_type`, `subject_key`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `subject_type` | `TEXT` | PK#1, NOT NULL | 研究主体类型（domain / chain_node / standard_object / stock / research_event） |
| `subject_key` | `TEXT` | PK#2, NOT NULL | 主体标识（领域 ID / 节点 ID / 对象 ID / 6 位股票代码 / 事件 ID） |
| `note_markdown` | `TEXT` | NOT NULL, DEFAULT `''` | 用户手写个人研判备注（Markdown 正文） |
| `thesis_json` | `TEXT` | NULLABLE | `R4` 结构化投资逻辑与证伪红线 JSON（`core_thesis` / `tracking_metrics` / `target_valuation` / `kill_criteria` / `status`） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `user_catalyst_event_v1`
- **用途**：R4 未来 30 天催化日历自定义行业大会/调研/产品发布事件表
- **列数**：10 ｜ **主键**：`event_id` ｜ **索引**：`idx_user_catalyst_event_date` (event_date ASC, event_id ASC)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `event_id` | `INTEGER` | PK AUTOINCREMENT | 主记录唯一标识 ID |
| `event_date` | `TEXT` | NOT NULL | 事件发生日期（YYYY-MM-DD） |
| `title` | `TEXT` | NOT NULL | 催化事件标题 |
| `category` | `TEXT` | NOT NULL | 分类枚举（`custom` / `conference` / `survey` / `product` / `policy` / `other`） |
| `symbol` | `TEXT` | NULLABLE | 可选关联 A 股代码 |
| `domain_id` | `TEXT` | NULLABLE | 可选关联领域 ID |
| `importance` | `TEXT` | NOT NULL, DEFAULT `'normal'` | 重要度枚举（`high` / `normal` / `low`） |
| `note` | `TEXT` | NOT NULL, DEFAULT `''` | 补充说明 |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `user_external_signal_link_v1`
- **用途**：E0/E6 4 类研究主体手动挂载外部影响源气泡关联表（ADR-22）
- **列数**：10 ｜ **主键**：`link_id` ｜ **唯一约束**：UNIQUE(subject_type, subject_key, source_category, source_key) ｜ **索引**：`idx_user_external_signal_subject` (subject_type, subject_key, sort_order, link_id)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `link_id` | `INTEGER` | PK | 主记录唯一标识 ID |
| `subject_type` | `TEXT` | NOT NULL | 研究主体类型（domain / object / stock / research_event） |
| `subject_key` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `source_category` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `source_key` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `display_label` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `rationale_note` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `sort_order` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `user_compare_preset_v1`
- **用途**：C1/C2 通用多标的自由对比工作台个人对比方案持久化表（纳入 `personal_backup.py` WAL 在线冷备清册）
- **列数**：8 ｜ **主键**：`preset_id` ｜ **唯一约束**：UNIQUE(name) ｜ **索引**：`idx_user_compare_preset_updated` (updated_at DESC, preset_id DESC)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `preset_id` | `INTEGER` | PK AUTOINCREMENT | 对比方案唯一标识 ID |
| `name` | `TEXT` | NOT NULL, UNIQUE | 方案名称（最长 80 字符） |
| `description` | `TEXT` | NOT NULL, DEFAULT `''` | 方案备注说明（最长 400 字符） |
| `symbols_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 对比标的清单 JSON 数组（支持 A股/指数/ETF 混排） |
| `metrics_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 勾选的 7 大模块指标 key 列表 JSON 数组 |
| `config_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 周期、窗口、主图线型、基准与复权等配置 JSON 对象 |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `user_chart_drawing_v1`
- **用途**：V1 全站专业看盘图表（`<ProMarketChart />`）个人 3 件套画线标注持久化表（纳入 `personal_backup.py` WAL 在线冷备白名单）
- **列数**：11 ｜ **主键**：`drawing_id` ｜ **索引**：`idx_user_chart_drawing_symbol_period` (symbol, period, drawing_id ASC)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `drawing_id` | `INTEGER` | PK AUTOINCREMENT | 画线标注唯一标识 ID |
| `symbol` | `TEXT` | NOT NULL | 标的代码（如 `600519.XSHG` / `000001.XSHG`） |
| `period` | `TEXT` | NOT NULL, DEFAULT `'1d'` | 所属周期（`1d`/`1w`/`1M`/`15m`/`30m`/`60m`） |
| `drawing_type` | `TEXT` | NOT NULL, CHECK(`'hline'`, `'trendline'`, `'price_note'`) | 画线类型（水平支撑压力线 / 两点趋势线 / 价格文字标注） |
| `label` | `TEXT` | NOT NULL, DEFAULT `''` | 画线标签或文字标注内容 |
| `color` | `TEXT` | NOT NULL, DEFAULT `'#f59e0b'` | 画线颜色（十六进制色值） |
| `line_style` | `TEXT` | NOT NULL, DEFAULT `'solid'`, CHECK(`'solid'`, `'dashed'`, `'dotted'`) | 线型样式 |
| `points_json` | `TEXT` | NOT NULL | 锚点坐标数组 JSON（`[{"time?": "...", "price": ...}]`） |
| `visible` | `INTEGER` | NOT NULL, DEFAULT `1` | 显示开关（`1` 显示 / `0` 隐藏） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

### E. 调度编排与 LLM 调用审计（3 表）

#### `scheduler_runtime_v2`
- **用途**：后台定时调度开关与运行配置（硬红线：默认 enabled=0 关闭）
- **列数**：13 ｜ **主键**：`runtime_id`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `runtime_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `enabled` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `mode` | `TEXT` | NOT NULL, DEFAULT `'manual_until_validated'` | 业务字段（见对应模块源码契约） |
| `timezone` | `TEXT` | NOT NULL, DEFAULT `'Asia/Shanghai'` | 业务字段（见对应模块源码契约） |
| `recommended_time` | `TEXT` | NOT NULL, DEFAULT `'17:30'` | 业务字段（见对应模块源码契约） |
| `poll_seconds` | `INTEGER` | NOT NULL, DEFAULT `30` | 业务字段（见对应模块源码契约） |
| `started_at` | `TEXT` | NULL 允许 | 任务开始时间（UTC ISO-8601） |
| `stopped_at` | `TEXT` | NULL 允许 | ISO-8601 时间戳 |
| `last_tick_at` | `TEXT` | NULL 允许 | ISO-8601 时间戳 |
| `last_run_id` | `TEXT` | NULL 允许 | 关联标识（`last_run_id`） |
| `next_run_at` | `TEXT` | NULL 允许 | ISO-8601 时间戳 |
| `last_error` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `pipeline_run_v2`
- **用途**：全站流水线运行主表（qdc_eod_update / domain_creation / 历史回填等）
- **列数**：10 ｜ **主键**：`run_id` ｜ **索引**：`idx_pipeline_run_status` (status)；`idx_pipeline_run_requested_at` (requested_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `run_id` | `TEXT` | PK | 运行批次唯一 ID |
| `run_type` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `status` | `TEXT` | NOT NULL | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `requested_at` | `TEXT` | NOT NULL | 请求提交时间（UTC ISO-8601） |
| `started_at` | `TEXT` | NULL 允许 | 任务开始时间（UTC ISO-8601） |
| `finished_at` | `TEXT` | NULL 允许 | 任务结束时间（UTC ISO-8601） |
| `task_names_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`task_names` 详情） |
| `config_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`config` 详情） |
| `summary_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`summary` 详情） |
| `error_message` | `TEXT` | NULL 允许 | 错误摘要（脱敏，不含密钥） |

#### `llm_task_run_v2`
- **用途**：全站 LLM 调用统一审计表（模型/槽位/耗时/错误分类/缓存命中）
- **列数**：20 ｜ **主键**：`task_run_id` ｜ **索引**：`idx_llm_task_run_v2_status` (task_type, status, created_at)；`idx_llm_task_run_v2_cache` (task_type, domain_id, payload_hash, status, created_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `task_run_id` | `INTEGER` | PK | 主记录唯一标识 ID |
| `task_type` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `domain_id` | `TEXT` | NULL 允许 | 领域唯一标识（如 ai_server / humanoid_robot） |
| `payload_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `prompt_version` | `TEXT` | NOT NULL, DEFAULT `'legacy'` | 版本号标识 |
| `schema_version` | `TEXT` | NOT NULL, DEFAULT `'legacy'` | 版本号标识 |
| `model` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `key_slot` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `selection_reason` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `status` | `TEXT` | NOT NULL, DEFAULT `'queued'` | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `latency_ms` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `error_category` | `TEXT` | NULL 允许 | 错误归类（account_unavailable/rate_limited 等） |
| `error_text` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `output_text` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `output_json` | `TEXT` | NULL 允许 | 结构化 JSON 载荷（`output` 详情） |
| `input_hash` | `TEXT` | NULL 允许 | SHA-256 内容/配置指纹哈希 |
| `output_hash` | `TEXT` | NULL 允许 | SHA-256 内容/配置指纹哈希 |
| `cache_hit` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `created_at` | `TEXT` | NOT NULL, DEFAULT `CURRENT_TIMESTAMP` | 记录创建时间（UTC ISO-8601） |
| `finished_at` | `TEXT` | NULL 允许 | 任务结束时间（UTC ISO-8601） |

### F. 独立量化工作坊 Quant Studio（20 表）

#### `quant_universe_v1`
- **用途**：量化自定义股票池定义（支持从投资检验/领域/东财板块导入）
- **列数**：9 ｜ **主键**：`universe_id` ｜ **索引**：`idx_quant_universe_source_type` (source_type, updated_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `universe_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `name` | `TEXT` | NOT NULL | 名称 |
| `description` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `source_type` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `source_ref_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`source_ref` 详情） |
| `symbols_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`symbols` 详情） |
| `symbol_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `quant_preprocess_template_v1`
- **用途**：因子预处理模板（去极值/标准化/行业市值中性化）
- **列数**：7 ｜ **主键**：`template_id`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `template_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `name` | `TEXT` | NOT NULL | 名称 |
| `description` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `config_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`config` 详情） |
| `is_default` | `INTEGER` | NOT NULL, DEFAULT `0` | 布尔标记（0/1） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `quant_factor_v1`
- **用途**：量化因子注册主表（5 入口统一注册、含 6 独门开箱 PIT 因子）
- **列数**：15 ｜ **主键**：`factor_id` ｜ **索引**：`idx_quant_factor_status_cat` (status, category, updated_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `factor_id` | `TEXT` | PK | 量化因子唯一 ID |
| `name` | `TEXT` | NOT NULL | 名称 |
| `category` | `TEXT` | NOT NULL, DEFAULT `'custom'` | 外部参考大类（commodity/macro_rate/shipping_energy_agri/us_13f/hk_ccass/tariff_sanction） |
| `compute_mode` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `input_freq` | `TEXT` | NOT NULL, DEFAULT `'1d'` | 业务字段（见对应模块源码契约） |
| `asset_scope` | `TEXT` | NOT NULL, DEFAULT `'cn_stock'` | 业务字段（见对应模块源码契约） |
| `output_granularity` | `TEXT` | NOT NULL, DEFAULT `'cross_sectional'` | 业务字段（见对应模块源码契约） |
| `source_kind` | `TEXT` | NOT NULL, DEFAULT `'in_house'` | 业务字段（见对应模块源码契约） |
| `source_metadata_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`source_metadata` 详情） |
| `hypothesis` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `direction` | `INTEGER` | NOT NULL, DEFAULT `1` | 业务字段（见对应模块源码契约） |
| `status` | `TEXT` | NOT NULL, DEFAULT `'draft'` | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `active_version` | `TEXT` | NULL 允许 | 版本号标识 |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `quant_factor_version_v1`
- **用途**：因子不可变版本与代码哈希（通过未来函数安检门后冻结）
- **列数**：10 ｜ **主键**：`factor_id`, `version` ｜ **索引**：`idx_quant_factor_version_sha` (factor_id, code_sha256)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `factor_id` | `TEXT` | PK#1, NOT NULL | 量化因子唯一 ID |
| `version` | `TEXT` | PK#2, NOT NULL | 业务字段（见对应模块源码契约） |
| `code_or_expr` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `code_sha256` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `params_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`params` 详情） |
| `parquet_rel_path` | `TEXT` | NULL 允许 | 本地文件路径 |
| `audit_status` | `TEXT` | NOT NULL, DEFAULT `'pending'` | 业务字段（见对应模块源码契约） |
| `lookahead_passed` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `audit_report_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`audit_report` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `quant_factor_eval_run_v1`
- **用途**：单因子检验与正交评估运行记录（RankIC/ICIR/分层/换手）
- **列数**：18 ｜ **主键**：`eval_run_id` ｜ **索引**：`idx_quant_factor_eval_factor_time` (factor_id, factor_version, created_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `eval_run_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `factor_id` | `TEXT` | NOT NULL | 量化因子唯一 ID |
| `factor_version` | `TEXT` | NOT NULL | 版本号标识 |
| `universe_id` | `TEXT` | NOT NULL, DEFAULT `'ALL_A'` | 关联标识（`universe_id`） |
| `template_id` | `TEXT` | NULL 允许 | 关联标识（`template_id`） |
| `start_date` | `TEXT` | NOT NULL | 日期（YYYY-MM-DD） |
| `end_date` | `TEXT` | NOT NULL | 日期（YYYY-MM-DD） |
| `trading_days` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `sample_adequacy` | `TEXT` | NOT NULL, DEFAULT `'short_sample_prototype'` | 业务字段（见对应模块源码契约） |
| `ic_mean` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `rank_ic_mean` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `rank_icir` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `nw_t_stat` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `nw_p_value` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `monotonicity_score` | `REAL` | NULL 允许 | 分值指标 |
| `top_turnover_mean` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `summary_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`summary` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `quant_strategy_v1`
- **用途**：量化策略定义主表（声明式/CVXPY/HRP/BL/Python SDK/ML）
- **列数**：11 ｜ **主键**：`strategy_id` ｜ **索引**：`idx_quant_strategy_status` (status, updated_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `strategy_id` | `TEXT` | PK | 量化策略唯一 ID |
| `name` | `TEXT` | NOT NULL | 名称 |
| `strategy_kind` | `TEXT` | NOT NULL, DEFAULT `'declarative'` | 业务字段（见对应模块源码契约） |
| `asset_scope` | `TEXT` | NOT NULL, DEFAULT `'cn_stock'` | 业务字段（见对应模块源码契约） |
| `source_kind` | `TEXT` | NOT NULL, DEFAULT `'in_house'` | 业务字段（见对应模块源码契约） |
| `source_metadata_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`source_metadata` 详情） |
| `description` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `status` | `TEXT` | NOT NULL, DEFAULT `'draft'` | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `active_version` | `TEXT` | NULL 允许 | 版本号标识 |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `quant_strategy_version_v1`
- **用途**：策略不可变版本快照与参数血缘
- **列数**：6 ｜ **主键**：`strategy_id`, `version`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `strategy_id` | `TEXT` | PK#1, NOT NULL | 量化策略唯一 ID |
| `version` | `TEXT` | PK#2, NOT NULL | 业务字段（见对应模块源码契约） |
| `config_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`config` 详情） |
| `config_sha256` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `upstream_factors_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`upstream_factors` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `quant_backtest_run_v1`
- **用途**：量化双引擎回测运行元数据（大明细落 quant_lake/runs/）
- **列数**：16 ｜ **主键**：`run_id` ｜ **索引**：`idx_quant_backtest_strategy_time` (strategy_id, strategy_version, created_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `run_id` | `TEXT` | PK | 运行批次唯一 ID |
| `strategy_id` | `TEXT` | NOT NULL | 量化策略唯一 ID |
| `strategy_version` | `TEXT` | NOT NULL | 版本号标识 |
| `engine_type` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `universe_id` | `TEXT` | NOT NULL, DEFAULT `'ALL_A'` | 关联标识（`universe_id`） |
| `benchmark_code` | `TEXT` | NOT NULL, DEFAULT `'000300.XSHG'` | 业务字段（见对应模块源码契约） |
| `start_date` | `TEXT` | NOT NULL | 日期（YYYY-MM-DD） |
| `end_date` | `TEXT` | NOT NULL | 日期（YYYY-MM-DD） |
| `trading_days` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `sample_adequacy` | `TEXT` | NOT NULL, DEFAULT `'short_sample_prototype'` | 业务字段（见对应模块源码契约） |
| `status` | `TEXT` | NOT NULL, DEFAULT `'queued'` | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `kpi_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`kpi` 详情） |
| `lake_run_rel_dir` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `error_message` | `TEXT` | NULL 允许 | 错误摘要（脱敏，不含密钥） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `finished_at` | `TEXT` | NULL 允许 | 任务结束时间（UTC ISO-8601） |

#### `quant_trial_ledger_v1`
- **用途**：不可删除多重检验实验账本（BEFORE DELETE 触发器防篡改，供 DSR/PBO 审计）
- **列数**：14 ｜ **主键**：`trial_id` ｜ **索引**：`idx_quant_trial_family_time` (strategy_family_id, created_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `trial_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `strategy_family_id` | `TEXT` | NOT NULL | 关联标识（`strategy_family_id`） |
| `run_id` | `TEXT` | NULL 允许 | 运行批次唯一 ID |
| `eval_run_id` | `TEXT` | NULL 允许 | 关联标识（`eval_run_id`） |
| `trial_kind` | `TEXT` | NOT NULL, DEFAULT `'backtest'` | 业务字段（见对应模块源码契约） |
| `params_hash` | `TEXT` | NOT NULL | SHA-256 内容/配置指纹哈希 |
| `sharpe_annual` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `returns_skew` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `returns_kurtosis` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `trading_days` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `sample_adequacy` | `TEXT` | NOT NULL, DEFAULT `'short_sample_prototype'` | 业务字段（见对应模块源码契约） |
| `dsr_probability` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `meta_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`meta` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `quant_lineage_edge_v1`
- **用途**：因子 → 策略 → 回测 → 模拟盘全链路血缘 DAG 边表
- **列数**：10 ｜ **主键**：`edge_id` ｜ **唯一约束**：UNIQUE(upstream_kind, upstream_id, upstream_version, downstream_kind, downstream_id, downstream_version, relation_type) ｜ **索引**：`idx_quant_lineage_downstream` (downstream_kind, downstream_id, downstream_version)；`idx_quant_lineage_upstream` (upstream_kind, upstream_id, upstream_version)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `edge_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `upstream_kind` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `upstream_id` | `TEXT` | NOT NULL | 关联标识（`upstream_id`） |
| `upstream_version` | `TEXT` | NOT NULL, DEFAULT `''` | 版本号标识 |
| `downstream_kind` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `downstream_id` | `TEXT` | NOT NULL | 关联标识（`downstream_id`） |
| `downstream_version` | `TEXT` | NOT NULL, DEFAULT `''` | 版本号标识 |
| `relation_type` | `TEXT` | NOT NULL, DEFAULT `'uses'` | 业务字段（见对应模块源码契约） |
| `meta_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`meta` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `quant_ml_model_v1`
- **用途**：金融 ML / RTX 5060 CUDA DL 模型注册表
- **列数**：12 ｜ **主键**：`model_id`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `model_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `name` | `TEXT` | NOT NULL | 名称 |
| `model_family` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `active_version` | `TEXT` | NOT NULL, DEFAULT `'v1'` | 版本号标识 |
| `feature_ids_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`feature_ids` 详情） |
| `target_horizon` | `INTEGER` | NOT NULL, DEFAULT `5` | 业务字段（见对应模块源码契约） |
| `sample_adequacy` | `TEXT` | NOT NULL, DEFAULT `'short_sample_prototype'` | 业务字段（见对应模块源码契约） |
| `not_for_live_paper` | `INTEGER` | NOT NULL, DEFAULT `1` | 业务字段（见对应模块源码契约） |
| `status` | `TEXT` | NOT NULL, DEFAULT `'prototype'` | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `meta_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`meta` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `quant_ml_train_run_v1`
- **用途**：PurgedEmbargo ML/DL 训练运行记录与 OOS/SHAP 指标
- **列数**：17 ｜ **主键**：`train_run_id` ｜ **索引**：`idx_quant_ml_train_model_time` (model_id, created_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `train_run_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `model_id` | `TEXT` | NOT NULL | 关联标识（`model_id`） |
| `model_version` | `TEXT` | NOT NULL, DEFAULT `'v1'` | 版本号标识 |
| `device` | `TEXT` | NOT NULL, DEFAULT `'cpu'` | 业务字段（见对应模块源码契约） |
| `trading_days` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `fold_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `oos_rank_ic` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `oos_rank_icir` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `peak_vram_mb` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `pred_parquet_rel_path` | `TEXT` | NULL 允许 | 本地文件路径 |
| `shap_summary_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`shap_summary` 详情） |
| `metrics_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`metrics` 详情） |
| `sample_adequacy` | `TEXT` | NOT NULL, DEFAULT `'short_sample_prototype'` | 业务字段（见对应模块源码契约） |
| `not_for_live_paper` | `INTEGER` | NOT NULL, DEFAULT `1` | 业务字段（见对应模块源码契约） |
| `status` | `TEXT` | NOT NULL, DEFAULT `'succeeded'` | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `finished_at` | `TEXT` | NULL 允许 | 任务结束时间（UTC ISO-8601） |

#### `quant_gp_job_v1`
- **用途**：受限树深 GP 符号挖掘作业表（仅入人工审阅队列）
- **列数**：10 ｜ **主键**：`job_id` ｜ **索引**：`idx_quant_gp_job_created` (created_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `job_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `name` | `TEXT` | NOT NULL | 名称 |
| `universe_id` | `TEXT` | NOT NULL, DEFAULT `'ALL_A'` | 关联标识（`universe_id`） |
| `config_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`config` 详情） |
| `candidates_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`candidates` 详情） |
| `generations_completed` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `total_evaluated` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `status` | `TEXT` | NOT NULL, DEFAULT `'completed'` | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `quant_multipod_v1`
- **用途**：Multi-Pod 多策略组合与因果 Bandit 风险预算配置
- **列数**：11 ｜ **主键**：`multipod_id` ｜ **索引**：`idx_quant_multipod_created` (created_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `multipod_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `name` | `TEXT` | NOT NULL | 名称 |
| `allocation_method` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `run_ids_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`run_ids` 详情） |
| `weights_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`weights` 详情） |
| `corr_matrix_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`corr_matrix` 详情） |
| `dd_control_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`dd_control` 详情） |
| `kpis_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`kpis` 详情） |
| `curve_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`curve` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `quant_paper_portfolio_v1`
- **用途**：手工盘后模拟盘组合主表（严禁自动实盘下单）
- **列数**：16 ｜ **主键**：`portfolio_id` ｜ **索引**：`idx_quant_paper_portfolio_status` (status, updated_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `portfolio_id` | `TEXT` | PK | 盘后模拟盘组合 ID |
| `name` | `TEXT` | NOT NULL | 名称 |
| `strategy_id` | `TEXT` | NOT NULL | 量化策略唯一 ID |
| `strategy_version` | `TEXT` | NOT NULL, DEFAULT `'v1'` | 版本号标识 |
| `universe_id` | `TEXT` | NOT NULL, DEFAULT `'HS300'` | 关联标识（`universe_id`） |
| `benchmark_code` | `TEXT` | NOT NULL, DEFAULT `'000300.XSHG'` | 业务字段（见对应模块源码契约） |
| `initial_capital` | `REAL` | NOT NULL, DEFAULT `1000000.0` | 业务字段（见对应模块源码契约） |
| `cash` | `REAL` | NOT NULL, DEFAULT `1000000.0` | 业务字段（见对应模块源码契约） |
| `latest_equity` | `REAL` | NOT NULL, DEFAULT `1000000.0` | 业务字段（见对应模块源码契约） |
| `latest_nav` | `REAL` | NOT NULL, DEFAULT `1.0` | 业务字段（见对应模块源码契约） |
| `latest_trade_day` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |
| `execution_price_mode` | `TEXT` | NOT NULL, DEFAULT `'next_open'` | 业务字段（见对应模块源码契约） |
| `status` | `TEXT` | NOT NULL, DEFAULT `'active'` | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `config_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`config` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `quant_paper_position_v1`
- **用途**：盘后模拟盘每日持仓明细
- **列数**：9 ｜ **主键**：`portfolio_id`, `trade_day`, `instrument_id`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `portfolio_id` | `TEXT` | PK#1, NOT NULL | 盘后模拟盘组合 ID |
| `trade_day` | `TEXT` | PK#2, NOT NULL | 交易日（YYYY-MM-DD，ADR-01 数据所属日） |
| `instrument_id` | `TEXT` | PK#3, NOT NULL | 统一交易所标的编码（如 600519.XSHG / 000300.XSHG） |
| `total_shares` | `INTEGER` | NOT NULL | 业务字段（见对应模块源码契约） |
| `sellable_shares` | `INTEGER` | NOT NULL | 业务字段（见对应模块源码契约） |
| `avg_cost` | `REAL` | NOT NULL, DEFAULT `0.0` | 业务字段（见对应模块源码契约） |
| `last_price` | `REAL` | NOT NULL, DEFAULT `0.0` | 业务字段（见对应模块源码契约） |
| `market_value` | `REAL` | NOT NULL, DEFAULT `0.0` | 业务字段（见对应模块源码契约） |
| `weight` | `REAL` | NOT NULL, DEFAULT `0.0` | 业务字段（见对应模块源码契约） |

#### `quant_paper_order_v1`
- **用途**：盘后模拟盘建议调仓单与 Implementation Shortfall 执行偏差
- **列数**：20 ｜ **主键**：`order_id` ｜ **索引**：`idx_quant_paper_order_port_status` (portfolio_id, status, signal_day)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `order_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `portfolio_id` | `TEXT` | NOT NULL | 盘后模拟盘组合 ID |
| `signal_day` | `TEXT` | NOT NULL | 日期（YYYY-MM-DD） |
| `exec_day` | `TEXT` | NULL 允许 | 日期（YYYY-MM-DD） |
| `instrument_id` | `TEXT` | NOT NULL | 统一交易所标的编码（如 600519.XSHG / 000300.XSHG） |
| `side` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `target_weight` | `REAL` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `requested_qty` | `REAL` | NOT NULL, DEFAULT `0.0` | 业务字段（见对应模块源码契约） |
| `filled_qty` | `REAL` | NOT NULL, DEFAULT `0.0` | 业务字段（见对应模块源码契约） |
| `fill_price` | `REAL` | NOT NULL, DEFAULT `0.0` | 业务字段（见对应模块源码契约） |
| `gross_amount` | `REAL` | NOT NULL, DEFAULT `0.0` | 业务字段（见对应模块源码契约） |
| `commission` | `REAL` | NOT NULL, DEFAULT `0.0` | 业务字段（见对应模块源码契约） |
| `stamp_duty` | `REAL` | NOT NULL, DEFAULT `0.0` | 业务字段（见对应模块源码契约） |
| `transfer_fee` | `REAL` | NOT NULL, DEFAULT `0.0` | 业务字段（见对应模块源码契约） |
| `slippage_cost` | `REAL` | NOT NULL, DEFAULT `0.0` | 业务字段（见对应模块源码契约） |
| `status` | `TEXT` | NOT NULL, DEFAULT `'pending_next_day'` | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `block_reason` | `TEXT` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `detail` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

#### `quant_paper_nav_v1`
- **用途**：盘后模拟盘日频净值与超额收益曲线
- **列数**：11 ｜ **主键**：`portfolio_id`, `trade_day`

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `portfolio_id` | `TEXT` | PK#1, NOT NULL | 盘后模拟盘组合 ID |
| `trade_day` | `TEXT` | PK#2, NOT NULL | 交易日（YYYY-MM-DD，ADR-01 数据所属日） |
| `equity` | `REAL` | NOT NULL | 业务字段（见对应模块源码契约） |
| `cash` | `REAL` | NOT NULL | 业务字段（见对应模块源码契约） |
| `nav` | `REAL` | NOT NULL | 业务字段（见对应模块源码契约） |
| `daily_return` | `REAL` | NOT NULL, DEFAULT `0.0` | 业务字段（见对应模块源码契约） |
| `benchmark_nav` | `REAL` | NOT NULL, DEFAULT `1.0` | 业务字段（见对应模块源码契约） |
| `theoretical_nav` | `REAL` | NOT NULL, DEFAULT `1.0` | 业务字段（见对应模块源码契约） |
| `implementation_shortfall_bps` | `REAL` | NOT NULL, DEFAULT `0.0` | 业务字段（见对应模块源码契约） |
| `holding_count` | `INTEGER` | NOT NULL, DEFAULT `0` | 计数统计 |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `quant_copilot_run_v1`
- **用途**：Q6 受控 LLM 量化副驾调用审计表（Paper-to-Factor/投委会/BL 草案）
- **列数**：17 ｜ **主键**：`run_id` ｜ **索引**：`idx_quant_copilot_run_task_time` (task_type, created_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `run_id` | `TEXT` | PK | 运行批次唯一 ID |
| `task_type` | `TEXT` | NOT NULL | 业务字段（见对应模块源码契约） |
| `provider` | `TEXT` | NOT NULL, DEFAULT `'deepseek'` | 业务字段（见对应模块源码契约） |
| `model` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `slot_index` | `INTEGER` | NULL 允许 | 业务字段（见对应模块源码契约） |
| `confirm_paid_llm` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `is_mock` | `INTEGER` | NOT NULL, DEFAULT `0` | 布尔标记（0/1） |
| `status` | `TEXT` | NOT NULL, DEFAULT `'succeeded'` | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `repair_rounds` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `prompt_tokens` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `completion_tokens` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `latency_ms` | `REAL` | NOT NULL, DEFAULT `0.0` | 业务字段（见对应模块源码契约） |
| `request_summary_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`request_summary` 详情） |
| `response_summary_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`response_summary` 详情） |
| `attempts_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`attempts` 详情） |
| `error_message` | `TEXT` | NULL 允许 | 错误摘要（脱敏，不含密钥） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |

#### `quant_alpha_evolve_session_v1`
- **用途**：Q6 假设驱动 Alpha-Evolve 单步演进会话与轮次记录
- **列数**：15 ｜ **主键**：`session_id` ｜ **索引**：`idx_quant_alpha_evolve_updated` (updated_at)

| 字段名 | 类型 | 约束 / 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `session_id` | `TEXT` | PK | 主记录唯一标识 ID |
| `name` | `TEXT` | NOT NULL | 名称 |
| `research_goal` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `initial_hypothesis` | `TEXT` | NOT NULL, DEFAULT `''` | 业务字段（见对应模块源码契约） |
| `universe_id` | `TEXT` | NOT NULL, DEFAULT `'ALL_A'` | 关联标识（`universe_id`） |
| `strategy_family_id` | `TEXT` | NOT NULL, DEFAULT `'alpha_evolve'` | 关联标识（`strategy_family_id`） |
| `max_rounds` | `INTEGER` | NOT NULL, DEFAULT `5` | 业务字段（见对应模块源码契约） |
| `current_round` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `total_trials` | `INTEGER` | NOT NULL, DEFAULT `0` | 业务字段（见对应模块源码契约） |
| `status` | `TEXT` | NOT NULL, DEFAULT `'active'` | 状态枚举（succeeded/passed/partial/failed/pending/blocked 等） |
| `config_json` | `TEXT` | NOT NULL, DEFAULT `'{}'` | 结构化 JSON 载荷（`config` 详情） |
| `rounds_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`rounds` 详情） |
| `candidates_json` | `TEXT` | NOT NULL, DEFAULT `'[]'` | 结构化 JSON 载荷（`candidates` 详情） |
| `created_at` | `TEXT` | NOT NULL | 记录创建时间（UTC ISO-8601） |
| `updated_at` | `TEXT` | NOT NULL | 记录最后更新时间（UTC ISO-8601） |

---

## 五、量化列式湖 `quant_lake/` Parquet 分区与列定义

> **物理根目录**：`D:\数据\SerendipityDATAbase\quant_lake\`（环境变量 `SERENDIPITY_QUANT_LAKE_ROOT`）  
> **引擎**：进程内 DuckDB + Polars 零拷贝构建，原子 `.tmp -> replace` 落盘，严禁写入 `D:\数据\QDCData`。

| 子目录 | 分区命名 | 生成模块 | 关键列与用途 |
| :--- | :--- | :--- | :--- |
| `pit_panels/` | `YYYY.parquet`（当前 2017–2026 共 10 年 `2,424` 日 / `10,879,828` 行 / `1.96 GB`） | `quant_studio/pit_builder.py` | 100 列日频 PIT 主宽表（下表逐列展开）：行情、复权、市值、估值、财报 `ASOF JOIN`（`notice_date <= trade_day`）、一致预期（`visible_from <= trade_day`）、申万 L1/L2/L3、9 宽基权重、涨跌停/ST/停牌可交易掩码、资金流、两融与筹码胜率 |
| `factors/` | `<factor_id>/v1.parquet` | `quant_studio/factor_catalog_qdc.py`、`nlp_alpha_factors.py` | 标准化三列长表：`trade_day (large_string)`、`instrument_id (large_string)`、`raw_value (double)`；存放 8 大 Lite-Barra 风格 10 年缓存、12 个经典预制因子、本地 RTX 5060 NLP 因子与自定义物化因子 |
| `etf_passive_flow/` | `YYYY.parquet`（按需构建） | `quant_studio/etf_passive_flow.py` | 个股日频 ETF 每日 PCF 穿透被动买盘流：`trade_day`、`instrument_id`、`etf_passive_buy_yuan`、`etf_passive_sell_yuan`、`etf_passive_net_yuan`、`etf_passive_flow_ratio`、`etf_count` |
| `microstructure/` | `YYYY.parquet`（按需构建） | `quant_studio/microstructure_builder.py` | E7 高频转低频 6 特征日频蒸馏表：`trade_day`、`instrument_id`、`am_pm_ret_spread`、`smart_vs_retail_flow`、`rsj_intraday`、`corr_ret_vol_1m`、`pm_amount_share`、`avg_tick_amount_ratio` |
| `risk_models/` | `lite_barra_<date>.parquet` | `quant_studio/risk_model_lite_barra.py` | Lite-Barra 因子收益、Ledoit-Wolf 收缩协方差矩阵与特质方差缓存 |
| `runs/` | `<run_id>/{equity,positions,orders}.parquet` | `quant_studio/backtest_{vectorized,event}.py` | 高保真回测逐日净值、持仓权重与委托撮合大明细（不入 SQLite 防膨胀） |
| `models/` | `<model_id>/<run_id>.*` | `quant_studio/{ml_tabular,dl_trainer,dfl_portfolio}.py` | LightGBM / PyTorch CUDA 模型权重、SHAP 值与 OOS 预测落盘 |
| `regime_archive_user.json` | 根目录单文件 JSON（原子 `.tmp -> replace`） | `quant_studio/regime_archive.py` | A 股历史剧本档案馆的用户复盘学习笔记（`notes`）与自定义历史区间（`custom_regimes`）零迁库持久化存储 |

### `pit_panels/YYYY.parquet` 完整 100 列字段清册

| 分组 | 精确字段名（类型） |
| :--- | :--- |
| **主身份与上市状态（6 列）** | `trade_day` (`string`)、`asset_class` (`string`)、`instrument_id` (`string`)、`stock_name` (`string`)、`list_date` (`string`)、`listed_days` (`int32`) |
| **原始量价与后复权（12 列）** | `open` (`double`)、`high` (`double`)、`low` (`double`)、`close` (`double`)、`volume_shares` (`double`)、`amount_yuan` (`double`)、`hfq_factor` (`double`)、`hfq_open` (`double`)、`hfq_high` (`double`)、`hfq_low` (`double`)、`hfq_close` (`double`)、`ret_1d` (`double`) |
| **股本、市值与换手（7 列）** | `market_cap` (`double`)、`circulating_market_cap` (`double`)、`total_shares` (`double`)、`circulating_shares` (`double`)、`float_shares` (`double`)、`free_float_shares` (`double`)、`turnover_free` (`double`) |
| **估值与股息率（10 列）** | `pe_ttm` (`double`)、`pe_static` (`double`)、`pb` (`double`)、`ps_ttm` (`double`)、`peg` (`double`)、`pcf` (`double`)、`pe_ttm_excl_nonrecurring` (`double`)、`pb_lyr` (`double`)、`dividend_yield_ttm` (`double`)、`dividend_yield_lfy` (`double`) |
| **PIT 财务指标 `notice_date <= trade_day`（12 列）** | `fin_notice_date` (`string`)、`fin_report_date` (`string`)、`fin_roe_jq` (`double`)、`fin_roe_kcjq` (`double`)、`fin_eps_jb` (`double`)、`fin_bps` (`double`)、`fin_rev_yoy` (`double`)、`fin_np_yoy` (`double`)、`fin_gross_margin` (`double`)、`fin_net_margin` (`double`)、`fin_debt_to_assets` (`double`)、`fin_roic` (`double`) |
| **PIT 三大表核心科目 `stmt_notice_date <= trade_day`（7 列）** | `stmt_notice_date` (`string`)、`stmt_report_date` (`string`)、`stmt_total_operate_income` (`double`)、`stmt_netprofit` (`double`)、`stmt_total_assets` (`double`)、`stmt_total_liabilities` (`double`)、`stmt_parent_equity` (`double`) |
| **PIT 卖方一致预期 `est_visible_from <= trade_day`（13 列）** | `est_visible_from` (`string`)、`est_event_eps` (`double`)、`est_event_prev_eps` (`double`)、`est_event_count` (`int32`)、`eps_fy1` (`double`)、`eps_fy2` (`double`)、`eps_fwd12m` (`double`)、`eps_fy1_rev_1m` (`double`)、`eps_fy1_rev_3m` (`double`)、`eps_fy1_growth` (`double`)、`rating_score` (`double`)、`rating_bullish_ratio` (`double`)、`tp_median` (`double`) |
| **申万历史三级行业（6 列）** | `sw_l1_code` (`string`)、`sw_l1_name` (`string`)、`sw_l2_code` (`string`)、`sw_l2_name` (`string`)、`sw_l3_code` (`string`)、`sw_l3_name` (`string`) |
| **9 大宽基成分权重 `month_end_ffill`（11 列）** | `index_cons_mode` (`string`)、`index_cons_asof_date` (`string`)、`w_000300` (`double`)、`w_000905` (`double`)、`w_000906` (`double`)、`w_000852` (`double`)、`w_932000` (`double`)、`w_000510` (`double`)、`w_000016` (`double`)、`w_000010` (`double`)、`w_000688` (`double`) |
| **涨跌停/ST/停牌掩码、资金流、两融与筹码（16 列）** | `pre_close` (`double`)、`up_limit` (`double`)、`down_limit` (`double`)、`limit_status` (`string`)、`is_st` (`int8`)、`is_suspended` (`int8`)、`is_limit_up` (`int8`)、`is_limit_down` (`int8`)、`main_net_inflow` (`double`)、`main_net_inflow_ratio` (`double`)、`margin_balance` (`double`)、`short_sell_balance` (`double`)、`chip_winner_rate` (`double`)、`chip_cost_50pct` (`double`)、`is_one_word_limit_up` (`int8`)、`is_one_word_limit_down` (`int8`)、`is_tradable` (`int8`) |

---

## 六、只读原卷 `D:\数据\QDCData` 活跃 SKU 与模块直读血缘图

`D:\数据\QDCData` 共 110 个顶层目录，Serendipity 当前在役消费分为两类：**同步物化至 SQLite** 与 **DuckDB/PyArrow 零拷贝直读**（严禁写回原卷）：

| 数据域 | 活跃 QDCData 目录名 | 接入方式 | 消费模块 |
| :--- | :--- | :--- | :--- |
| **A 股日线与复权/状态** | `cn_daily_full`, `cn_adj_factor`, `cn_st`, `cn_suspend`, `cn_limit_flag`, `cn_limitupdown_1d`, `cn_limit_sentiment`, `cn_governance`, `trade_calendar` | 同步至 `qdc_market.sqlite` / `market_cockpit.sqlite` / `pit_panels/` | 全站行情、盘面总控、个股尽调、量化工作坊、单 Agent |
| **A 股分钟/逐笔高频** | `stocks_1m`, `stocks_5m`, `stocks_15m/30m/60m`, `cn_weekly`, `cn_monthly`, `cn_tick`, `cn_auction_1d` | DuckDB 直读 / 增量蒸馏 `microstructure/` | 盘面总控分时指标与主动流、量化 E7 微观结构 6 特征、可转债联动 |
| **指数/ETF/可转债/期货/期权** | `cn_index_1d/15m/30m/60m/weekly/monthly`, `cn_index_cons`, `cn_etf_1d/15m/30m/60m/tick/nav/adj/pcf`, `imai_etf`, `cn_cb_1d/1m/tick`, `cn_futures_1d/1m`, `cn_opt_index_1d`, `cn_opt_etf_1d` | 部分同步 + DuckDB 零拷贝直读 | 盘面总控、E1 沪深300 ERP、E3 ETF 被动流、E4 可转债 1m T+0、量化多资产回测 |
| **估值/资金/筹码/财务/预期** | `cn_valuation_1d`, `cn_mainflow_1d`, `cn_margin`, `cn_hsgt`, `cn_chips`, `cn_tech_calc`, `cn_financial_indicator`, `cn_fin_statements`, `cn_float_shares`, `cn_estimates`, `cn_dividend`, `cn_earnings` | 同步 `qdc_market`/`market_cockpit` + `pit_panels/` | 盘面总控、个股 v3 评分、量化 PIT 与回测 |
| **板块/行业/龙虎榜/人气** | `cn_board`, `cn_industry_tdx`, `cn_sw_index`, `cn_lhb`, `cn_theme_heat` | 同步 `qdc_market`/`market_cockpit` + 直读 | 东财 1,094 板块轮动、龙虎榜、E4 人气拥挤度四象限与热词 |
| **个股筹码供给与机构暗线** | `cn_restricted_release`, `cn_block_trade`, `cn_holder_num`, `cn_top_holders`, `cn_equity_events`, `cn_fund_holdings`, `cn_revenue_segment` | DuckDB/PyArrow 零拷贝直读（严守 `ann_date <= as_of`） | E2 筹码供给与机构暗线、个股 4 座免费富矿、盘面雷达带 |
| **量化 183 维传统因子库** | `cn_factor_daily`（183 列含 181 数值因子） | DuckDB 零拷贝直读 | 量化因子目录、E7 183 维防换皮正交照妖镜（Rank-OLS） |
| **新闻/公告/研报/事件文本** | `imai_news`, `imai_infolayer`, `imai_events`, `imai_research`, `imai_research_sina`, `cn_analyst_rating` | 0-LLM 入库 + 本地 RTX 5060 NLP + PyArrow 直读 | 新闻情报四桶收件箱、个股免费富矿、量化本地 NLP 因子与独门开箱因子 |
| **宏观利率与政策气候** | `cn_rate_cn`, `cn_fx_1d`, `imai_macro`, `cn_macro_monthly` | 同步 `market_macro_erp_panel` + 直读降级 | E1 宏观股债 ERP 锚、`06 外部参考` 宏观利率 |
| **06 外部参考全球资产** | `cmo_commodity`, `global_index_1d`, `us_futures_1d`, `cn_spot_basis`, `cn_futures_inventory`, `cn_futures_receipt`, `cn_opt_commodity_1d`, `imai_shipping`, `imai_eia`, `imai_usda`, `us_stocks_1d`, `us_fundamentals`, `imai_insthold`, `hk_daily`, `hk_fin_statements`, `cn_hk_ccass`, `intl_tariff`, `intl_trade_measures` | DuckDB 零拷贝只读直查（0 写入应用库） | `06 外部参考` 6 大分类 + 4 类主体人工挂载外部影响源气泡（ADR-22） |

---

## 七、独立轻量存储与封存历史兼容表精简索引（74 表 + 1 视图）

### 7.1 独立辅助存储（非业务主库）
- **`news_observation.sqlite3`**（1 表 `snapshots`）：可视化实时光点流水线只读观测库，避免阻塞 `serendipity_app.sqlite` 写锁。
- **`data/single_agent/<session>/`**：单 Agent 实验室隔离会话目录（`checkpoint.sqlite`、`plan.json`、`turn_status.json`、`closure.json` 及审批后不可变 `/inputs` 与 `/results`）。
- **`D:\数据\SerendipityDATAbase\.secrets\llm_profiles.dpapi.json`**：Windows DPAPI 加密的统一 LLM 凭证池与 22 节点主/备路由配置（永不向 API/前端/日志泄露明文 Key）。
- **`D:\数据\SerendipityDATAbase\backups\`**：个人数字资产 WAL 在线冷备归档目录（SHA-256 校验、10 份轮转、0 `.env`）。

### 7.2 `schema_legacy_compat.sql` 封存与历史兼容对象精简索引（74 表 + 1 视图）

> 以下对象仅在显式开启 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=1` 或 `SERENDIPITY_INCLUDE_LEGACY_SCHEMA=1` 时按需加载，主路径已由 QDC 统一双库与新版图谱/新闻/Obsidian 架构替代，此处仅作一行式索引备案，不展开字段：

| 对象名 | 类型 | 列数 | 历史归属 / 退役说明 |
| :--- | :--- | ---: | :--- |
| `backtest_daily_bulk_job_v2` | `table` | 18 | 旧多源质量审计/缺口修补作业表（历史兼容保留） |
| `benchmark_daily_v2` | `table` | 15 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `capital_event_v2` | `table` | 21 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `capital_flow_fact_coverage_v2` | `table` | 7 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `choice_sector_membership_v2` | `table` | 12 | 旧 Choice/多源板块与成员导入表（主路径已切 QDC 东财 1,094 板块） |
| `choice_sector_observation_v2` | `table` | 27 | 旧 Choice/多源板块与成员导入表（主路径已切 QDC 东财 1,094 板块） |
| `choice_sector_registry_v2` | `table` | 12 | 旧 Choice/多源板块与成员导入表（主路径已切 QDC 东财 1,094 板块） |
| `corporate_action_fact_coverage_v2` | `table` | 8 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `coverage_gap_job_v2` | `table` | 17 | 旧多源质量审计/缺口修补作业表（历史兼容保留） |
| `data_exception_case_v2` | `table` | 20 | 旧多源质量审计/缺口修补作业表（历史兼容保留） |
| `data_source_audit_item` | `table` | 21 | 旧多源质量审计/缺口修补作业表（历史兼容保留） |
| `data_source_audit_job` | `table` | 10 | 旧多源质量审计/缺口修补作业表（历史兼容保留） |
| `data_source_audit_run` | `table` | 5 | 旧多源质量审计/缺口修补作业表（历史兼容保留） |
| `data_source_baseline_v2` | `table` | 18 | 旧多源质量审计/缺口修补作业表（历史兼容保留） |
| `evidence_relation_relevance_v2` | `table` | 6 | 旧文本逐对象 A/B 精读与证据关联表（已由新轻导航 + 按需精读体系取代） |
| `evidence_relation_review_event_v2` | `table` | 8 | 旧文本逐对象 A/B 精读与证据关联表（已由新轻导航 + 按需精读体系取代） |
| `evidence_relation_v2` | `table` | 13 | 旧文本逐对象 A/B 精读与证据关联表（已由新轻导航 + 按需精读体系取代） |
| `financial_period_calendar_v2` | `table` | 11 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `historical_data_job_v2` | `table` | 21 | 旧多源质量审计/缺口修补作业表（历史兼容保留） |
| `knowledge_change_operation_v2` | `table` | 8 | 旧后端托管知识库补丁表（包 D1 已物理下线，现走纯剪贴板 + scripts/obsidian_market） |
| `knowledge_change_rollback_v2` | `table` | 8 | 旧后端托管知识库补丁表（包 D1 已物理下线，现走纯剪贴板 + scripts/obsidian_market） |
| `knowledge_change_scope_v2` | `table` | 4 | 旧后端托管知识库补丁表（包 D1 已物理下线，现走纯剪贴板 + scripts/obsidian_market） |
| `knowledge_change_set_v2` | `table` | 12 | 旧后端托管知识库补丁表（包 D1 已物理下线，现走纯剪贴板 + scripts/obsidian_market） |
| `knowledge_change_snapshot_v2` | `table` | 7 | 旧后端托管知识库补丁表（包 D1 已物理下线，现走纯剪贴板 + scripts/obsidian_market） |
| `knowledge_summary_proposal_v2` | `table` | 15 | 旧后端托管知识库补丁表（包 D1 已物理下线，现走纯剪贴板 + scripts/obsidian_market） |
| `market_breadth_daily_v2` | `table` | 18 | 旧多源质量审计/缺口修补作业表（历史兼容保留） |
| `market_context_quality_job_v2` | `table` | 16 | 旧多源质量审计/缺口修补作业表（历史兼容保留） |
| `market_context_repair_job_v2` | `table` | 19 | 旧多源质量审计/缺口修补作业表（历史兼容保留） |
| `market_context_source_probe_job_v2` | `table` | 22 | 旧多源质量审计/缺口修补作业表（历史兼容保留） |
| `market_moneyflow_daily_v2` | `table` | 14 | 旧多源质量审计/缺口修补作业表（历史兼容保留） |
| `market_universe_backfill_job_v2` | `table` | 20 | 旧本地全市场样本池与作业表（已由 QDC `qdc_native_all_a` 取代） |
| `market_universe_daily_quality_scan_job_v2` | `table` | 15 | 旧本地全市场样本池与作业表（已由 QDC `qdc_native_all_a` 取代） |
| `market_universe_daily_update_job_v2` | `table` | 18 | 旧本地全市场样本池与作业表（已由 QDC `qdc_native_all_a` 取代） |
| `market_universe_member_v2` | `table` | 12 | 旧本地全市场样本池与作业表（已由 QDC `qdc_native_all_a` 取代） |
| `market_universe_rule_v2` | `table` | 10 | 旧本地全市场样本池与作业表（已由 QDC `qdc_native_all_a` 取代） |
| `market_universe_snapshot_v2` | `table` | 16 | 旧本地全市场样本池与作业表（已由 QDC `qdc_native_all_a` 取代） |
| `market_universe_state_backfill_job_v2` | `table` | 26 | 旧本地全市场样本池与作业表（已由 QDC `qdc_native_all_a` 取代） |
| `news_match_scope_v2` | `table` | 9 | 旧文本逐对象 A/B 精读与证据关联表（已由新轻导航 + 按需精读体系取代） |
| `news_object_match_v2` | `table` | 16 | 旧文本逐对象 A/B 精读与证据关联表（已由新轻导航 + 按需精读体系取代） |
| `news_object_reading_v2` | `table` | 15 | 旧文本逐对象 A/B 精读与证据关联表（已由新轻导航 + 按需精读体系取代） |
| `news_standard_reading_v2` | `table` | 22 | 旧文本逐对象 A/B 精读与证据关联表（已由新轻导航 + 按需精读体系取代） |
| `raw_evidence_v2` | `table` | 17 | 旧文本逐对象 A/B 精读与证据关联表（已由新轻导航 + 按需精读体系取代） |
| `research_synthesis_proposal_v2` | `table` | 15 | 旧文本逐对象 A/B 精读与证据关联表（已由新轻导航 + 按需精读体系取代） |
| `score_evidence_link_v2` | `table` | 9 | 旧文本逐对象 A/B 精读与证据关联表（已由新轻导航 + 按需精读体系取代） |
| `sector_alias_v2` | `table` | 7 | 旧 Choice/多源板块与成员导入表（主路径已切 QDC 东财 1,094 板块） |
| `sector_daily_canonical_v2` | `table` | 26 | 旧 Choice/多源板块与成员导入表（主路径已切 QDC 东财 1,094 板块） |
| `sector_daily_system_v2` | `view` | 0 | 旧 Choice/多源板块与成员导入表（主路径已切 QDC 东财 1,094 板块） |
| `sector_daily_v2` | `table` | 21 | 旧 Choice/多源板块与成员导入表（主路径已切 QDC 东财 1,094 板块） |
| `sector_membership_bulk_item_v2` | `table` | 15 | 旧 Choice/多源板块与成员导入表（主路径已切 QDC 东财 1,094 板块） |
| `sector_membership_bulk_job_v2` | `table` | 18 | 旧 Choice/多源板块与成员导入表（主路径已切 QDC 东财 1,094 板块） |
| `sector_membership_import_job_v2` | `table` | 22 | 旧 Choice/多源板块与成员导入表（主路径已切 QDC 东财 1,094 板块） |
| `sector_membership_import_page_v2` | `table` | 5 | 旧 Choice/多源板块与成员导入表（主路径已切 QDC 东财 1,094 板块） |
| `sector_membership_interval_v2` | `table` | 16 | 旧 Choice/多源板块与成员导入表（主路径已切 QDC 东财 1,094 板块） |
| `sector_membership_v2` | `table` | 12 | 旧 Choice/多源板块与成员导入表（主路径已切 QDC 东财 1,094 板块） |
| `sector_registry_v2` | `table` | 12 | 旧 Choice/多源板块与成员导入表（主路径已切 QDC 东财 1,094 板块） |
| `sector_source_audit_v2` | `table` | 19 | 旧 Choice/多源板块与成员导入表（主路径已切 QDC 东财 1,094 板块） |
| `standard_text_relation_v2` | `table` | 5 | 旧文本逐对象 A/B 精读与证据关联表（已由新轻导航 + 按需精读体系取代） |
| `stock_adjustment_factor_daily_v2` | `table` | 9 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `stock_basic_v2` | `table` | 17 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `stock_code_change_v2` | `table` | 10 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `stock_connect_calendar_v2` | `table` | 12 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `stock_corporate_action_v2` | `table` | 18 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `stock_daily_v2` | `table` | 18 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `stock_financial_v2` | `table` | 19 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `stock_limit_event_v2` | `table` | 14 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `stock_limit_fact_coverage_v2` | `table` | 7 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `stock_master_history_v2` | `table` | 15 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `stock_master_v2` | `table` | 19 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `stock_moneyflow_daily_v2` | `table` | 20 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `stock_valuation_daily_v2` | `table` | 25 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `stock_valuation_fact_coverage_v2` | `table` | 7 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `text_factor_quality_review_v1` | `table` | 9 | 旧文本逐对象 A/B 精读与证据关联表（已由新轻导航 + 按需精读体系取代） |
| `text_interpretation_snapshot_v2` | `table` | 24 | 旧文本逐对象 A/B 精读与证据关联表（已由新轻导航 + 按需精读体系取代） |
| `trade_calendar_v2` | `table` | 8 | 旧应用库冗余行情/财务/复权表（已切单轨只读 `qdc_market.sqlite`） |
| `universe_market_metric_daily_v2` | `table` | 22 | 旧本地全市场样本池与作业表（已由 QDC `qdc_native_all_a` 取代） |
