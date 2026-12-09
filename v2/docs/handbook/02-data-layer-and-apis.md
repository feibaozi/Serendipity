# 02 · 数据层架构、铺设标准、接口清单与特殊情况处理

> **文档角色**：全站数据架构、存储契约、后端完整 API 清单、核心实体关系图谱及异常处理标准  
> **核对日期**：2026-12-10（包 S0–S9 正式切源收口；基于统一双库 `qdc_market.sqlite` + `serendipity_app.sqlite` 及最新 `main.py`/`api/` 源码核实）

---

## 一、数据层总体架构与存储拓扑

Serendipity V2 已完成 **“D 盘统一双库（`qdc_market.sqlite` 市场事实底座 + `serendipity_app.sqlite` 精简业务应用库）+ 原生 Parquet 承接高频与研究大样本”** 的生产切源架构（正式 `8703/5173` 通过 `.env` 配置启用，原 `data/serendipity_v2.db` 保留只读零修改作应急回滚）：

| 存储载体 | 实际路径 / 定位 | 规模与表数 | 读写归属与并发特征 | 核心职责 |
|---|---|---|---|---|
| **本地 QDC 源目录** | `D:\数据\QDCData`（可通过 `SERENDIPITY_QDC_ROOT` 覆盖） | 多市场 Parquet 分卷 + `数据字典.json` + `.sku.json` | **平台全程只读**（由外部下载器维护） | 统一市场原始观测源；读取前后均核对大小、mtime 与全文件 SHA-256 |
| **QDC 统一市场事实库（正式生效）** | `D:\数据\SerendipityDATAbase\qdc_market.sqlite`（经 `SERENDIPITY_MARKET_DB` 配置；旧 `*-pilot.sqlite` 保留只读留痕） | `platform_data/market_store.py` 统一 **9 核心域**（2026 全年 `6,050,032` 修订行 + 内容寻址板块成员表，约 1.56 GB） | 写路径单写者短事务 `BEGIN IMMEDIATE`（`sync_engine.py` / `qdc_platform_sync`）；读路径强制 SQLite URI `?mode=ro` + `PRAGMA query_only=ON`（`query_facade.py`） | 不可变发布批次（`dataset_publication`）、Append-Only 修订、产品指针（`product_pointer`）、证券身份/日历/复权/ST/停牌/股票日线（含已实证 `amount_yuan` 元口径）/指数/涨跌停/东财板块/估值主力/当前财务/海外宏观 |
| **V2 精简业务应用库（正式生效）** | `D:\数据\SerendipityDATAbase\serendipity_app.sqlite`（经 `SERENDIPITY_APP_DB` 配置，约 1.60 GB；原 `data/serendipity_v2.db` 40.1 GB 保留只读回滚基线） | 28 张白名单业务表（三层外键 `73,275` 行）+ 6 张动态路由/QDC 新闻辅助表 | `PRAGMA journal_mode=WAL`、`PRAGMA foreign_keys=ON` | 全局标准对象图谱（`revision 3`）、新文本筛选/轻导航/QDC 新闻双分支状态、研究事件/结算、回测、调度与审计 |
| **实时观测独立库** | `news_observation.sqlite3`（`news_policy/live_snapshot.py`） | 1 张 `snapshots` 表 | 写入方维护，可视化工作台只读（永不初始化） | 承接实时流水线光点与 1024 条环形状态转移事件，隔离主库写锁 |
| **研究实验室独立存储** | `data/single_agent/<session>/`（及已封存历史 `research_lab` SQLite） | 单 Agent 以 JSON + Parquet + SQLite checkpoint | 强会话隔离；开发容器仅挂 `/context:ro`、`/results:ro`、`/library:rw`（零 `/inputs`）；正式无网容器仅只读挂载本次派生副本 `/inputs` | 单 Agent 逻辑选材元数据（接入 `qdc_market.sqlite`）、不可变输入副本、方法代码快照、审批执行记录与成果文件 |

---

## 二、核心数据实体与版本关系图谱

### 2.1 QDC 平台统一事实底座核心模型（`platform_data/`）

```mermaid
erDiagram
    daily_publication ||--o{ daily_revision : "writes_changed_facts"
    daily_publication ||--o| daily_pending : "enqueues_consumer_todo"
    daily_publication ||--o{ daily_product : "current_price_pointer"
    reference_publication ||--o{ reference_calendar : "confirmed_trading_days"
    reference_publication ||--o{ reference_shares : "circulating_shares"
    reference_publication ||--o{ reference_factor : "adj_factors"
    reference_publication ||--o{ reference_suspension : "suspend_intervals"
    reference_publication ||--o{ daily_product : "bound_reference_pointer"

    daily_publication {
        int id PK
        text batch_key UNIQUE
        text input_fingerprint
        text input_manifest
        text published_at
    }
    daily_revision {
        text instrument_id PK
        text trade_day PK
        int publication_id PK
        real open_high_low_close
        real volume_shares
        real amount_nullable
    }
    daily_product {
        text product_id PK
        text purpose
        text definition_json
        int publication_id FK
        text reference_path
        int reference_publication_id
        text pause_reason
        int production_enabled
    }
    reference_publication {
        int id PK
        text fingerprint UNIQUE
        text manifest
    }
```

### 2.2 V2 主库核心业务域图谱（`v2/db/schema.sql` 137 表 + 1 视图）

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

### 3.1 主库 137 表分类清册与历史局限
`v2/db/schema.sql` 经 `v2/backend/app/db/connection.py:init_db()` 初始化（含幂等 `_ensure_columns()` 兼容补列与 `theme_score_snapshot_v2` 作用域唯一键重建），全量分布如下：

| 业务域 | 表数 | 代表性核心表 | 主键与存储特征 |
|---|---|---|---|
| **源事实与覆盖账本** | 38 表 + 1 视图 | `stock_daily_v2`, `stock_financial_v2`, `sector_daily_canonical_v2` (视图 `sector_daily_system_v2`), `choice_sector_{registry,membership,observation}_v2`, `market_breadth_daily_v2`, `overseas_*`, `news_policy_raw_v2`, `*_fact_coverage_v2` | 旧表以 `(业务自然键, source_id)` 作主键，重抓 `DO UPDATE` 原地覆写；覆盖账本独立记录 0 行确认与状态 |
| **点时快照层** | 17 表 | `stock_master_history_v2`, `market_universe_{rule,snapshot,member}_v2`, `market_environment_snapshot_v2`, `theme_{score,stage}_snapshot_v2`, `chain_opportunity_snapshot_v2`, `stock_score_snapshot_v2`, `trade_signal_snapshot_v2`, `sector_anomaly_snapshot_v2` | 代理主键 + 严格作用域 `UNIQUE`（含 `analysis_cutoff`, `universe_snapshot_id`, `config_hash` 等）；`stock_score_snapshot_v2` 22 列区分 `fact` 与 `research_fit` |
| **标准对象图谱与新文本链** | 33 表 | `standard_object_v2`, `domain_node_binding_v2`, `object_profile_snapshot_v2`, `object_facet_embedding_v2`, `object_navigation_card_v2`, `matching_network_snapshot_v2`, `news_event_profile_v2`, `news_screening_*`, `news_navigation_*`, `market_driver_reading_v2`, 旧 `evidence_relation_v2` 等 | 大量 `CHECK(json_valid(...))` 与外键级联；图谱与新闻消费均按版本/哈希冻结；另在运行时动态建表 `news_research_route_v2`、`news_screening_route_v2` |
| **研究跟踪、反向发现与回测** | 18 表 | `research_event_v2`, `research_basket_v2`, `research_basket_return_v2`, `daily_brief_comment_v2`, `research_event_ai_report_v2`, `market_discovery_candidate*_v2`, `backtest_{run,position,order_fact,equity_curve,analytics}_v2` | 固定篮子权重与事件签名；多次结算保留历史行，读时取最新 |
| **知识库变更集** | 7 表 | `knowledge_change_{set,scope,operation,snapshot,rollback}_v2`, `knowledge_summary_proposal_v2`, `research_synthesis_proposal_v2` | 仅存元数据与哈希，不存 Markdown 正文；采纳前落盘文件快照支持精确回退 |
| **调度、审计、异常与作业** | 24 表 | `scheduler_runtime_v2`, `pipeline_run_v2`, `data_source_{audit_run,audit_item,audit_job,baseline}_v2`, `data_exception_case_v2`, `llm_task_run_v2`, 各类 `*_job_v2` | 持久化全量 LLM 调用审计、源基线闸门与异步作业状态 |

**旧主库局限（推动 QDC 底座建设的根因）**：同源重抓原地覆写无法复现历史修订；缺乏统一自然键与强单位约束（大量 `source_native`）；缺少严格市场可知时间（`fetched_at` 不可作回测可见时刻）；无法原子联动“共享事实 + 产品当前指针 + 消费待办”。

### 3.2 QDC 平台数据模块（`v2/backend/app/platform_data/` 15 文件 / 24 表 + 1 视图）

| 数据域 | 实现模块 | 表/视图 | 权威合同 (`v2/docs/audits/qdc-platform-database/`) | 关键铺设标准与边界 |
|---|---|---|---|---|
| **日线与产品指针** | `daily_store.py`, `daily_import.py`, `daily_update.py`, `daily_products.py`, `daily_reader.py`, `daily_snapshot.py` | `daily_publication`, `daily_revision`, `daily_pending`, `daily_product`, 视图 `daily_current` | `first-contract.md`, `current-publication-scope.md`, `daily-routing-contract.md`, `first-cutover-execution.md` | Append-Only 修订，仅变化键追加；`volume` 为股；**`amount` 单位未明强制存 `NULL`**；`import_daily` 单事务提交事实+待办+指针；早于上市日拒绝；仅 `600519` 2026-12-01~12-07 启用 `production_enabled=1` |
| **参考事实（日历/股本/因子/停复牌）** | `reference_import.py` | `reference_publication`, `reference_{calendar,shares,factor,suspension}` | `first-contract.md`, `reference-calendar-refresh-contract.md` | 支持 `components=['calendar']` 子集发布；日线更新先发参考库再进日线事务（不做跨库 2PC）；`calendar-only` 变化不重开价格 `daily_pending`；参考异常不阻断价格并写 `reference-update-incidents/` 取证 |
| **东财板块** | `board_import.py`, `board_reader.py`, `board_runtime.py` | `board_publication`, `board_{directory,price,member_set,member}` | `board-contract.md` | 仅当 `SERENDIPITY_BOARD_FACTS_DB` 配置且 `sector_source_id='eastmoney'` 时生效，与 Choice 严隔离；`dc_daily` 行情涨幅与 `dc_index` 目录涨幅分开保留；缺成员不沿用旧名单；历史分母 `expected_member_count=None`，`member_ranking_ready=False` |
| **QDC 统一新闻** | `news_import.py` | 主库 3 新闻表 + `qdc_news_{import,version,current,pending}` | `news-contract.md` | 单事务复用主库新闻表；仅 `second` 精度且有显式时区才写 `published_at` 并允许盘中；**当前 `imai_news` 缺时区声明，`published_at=NULL`，盘中安全阻断**；仅补 URL 复用原 `news_id`，正文更正需 `authoritative_replacement=True` |
| **日级估值** | `valuation_import.py` | `valuation_{contract,publication,fact}` | `valuation-contract.md` | 仅准入沪深 A 股（拒 B 股防币种混淆）；强校验字典明文；保留负 PE/PB 与 NULL；**事后修订口径，仅注入 `/evidence/facts`，不入旧评分** |
| **日级主力资金** | `main_order_flow.py` | `main_order_flow_{contract,publication,fact}` | `main-order-flow-contract.md` | 万元×10000→元、占比原值保留 `%`；仅准入沪深 A 股；**严禁冒充旧全档资金流 `stock_moneyflow_daily_v2`**，独立层只读注入 `/evidence/facts`，不入评分 |
| **当前版财务六指标** | `financial_import.py` | `financial_{publication,fact}` | `financial-current-contract-plan.md` | 6 独立百分数列（`weighted_roe_pct` 等）；**严禁写入旧 `roe` 或混入 `/evidence/facts`**；独立只读端点 `GET /api/v2/evidence/financial-disclosure`；标明 `consolidation_scope='unknown'` 与 `listed_at_report_date` |
| **股票分钟 / 其他剩余域** | 复用 `research_lab/intraday_window.py`（未落新库） | 无新表（Parquet 按窗投影） | `remaining-domains.md` | 股票分钟左闭右开、1–64 股、≤60 分钟、仅证明事后历史窗口可读；期货微秒/夜盘不塞入股票 reader；海外债不改名 FRED `DGS10` |

---

## 四、后端完整 API 路由清单（492 个业务路由 + 1 隐藏路由）

所有主平台业务接口由 `v2/backend/app/main.py` 挂载于 `/api/v2`（26 个路由模块）；另单 Agent 实验室提供独立的 `single_agent_web.py` 应用（5 个端点，未挂载于 `main.py`）。

### 4.1 主平台 26 个路由模块全量清册

| 模块 (`v2/backend/app/api/`) | 前缀 (`/api/v2`+) | 路由数 | 核心端点清单 | 主要依赖 / 读写边界 |
|---|---|---|---|---|
| `health.py` | `/` | 1 | `GET /health` | 只读健康探活（外加 `GET /favicon.ico` 隐藏路由） |
| `data_sources.py` | `/data-sources` | 6 | `GET /capabilities`, `GET /audit/latest`, `POST /audit/run`, `POST /audit/jobs`, `GET /audit/jobs/{latest,job_id}` | 源能力矩阵与探测审计作业 |
| `data_browser.py` | `/data-browser` | 2 | `GET /catalog`, `GET /records` | 只读浏览主库核心表 |
| `data_router.py` | `/data-router` | 6 | `GET /{stock-basic,stock-daily,financial,realtime-quote,sector-daily,market-breadth}` | 统一路由读取；`stock-daily` 命中切源时只读 QDC 绝不联网；`sector-daily` 仅允许 `choice/sector` |
| `data_history.py` | `/history` | 67 | 交易日历、覆盖/缺口补数作业、股基/日线/财务/板块/宽度/新闻/快照读写与质量、市场上下文审计/修复/探源/基线、个股异常库（`exceptions/*`）、日线拉取作业（`jobs/stock-daily/*`） | 历史管理与质量修复；切源范围写/补历史已被守卫阻断；`/history/stock-daily` 仅保留旧存储管理视图 |
| `market.py` | `/market` | 3 | `GET /snapshot`, `GET/POST /snapshot/evidence` | 盘面快照（含既有 Tencent `realtime_quote` 路径） |
| `market_universe.py` | `/universe` | 72 | 全市场板块注册/成分/Choice/Crosswalk/历史区间、股票主数据与时点状态历史（`master/*`）、日更与质量扫描、宇宙规则/快照/范围与全市场指标（`scope`, `rules`, `snapshots/*`, `coverage`） | 严格市场宇宙与板块治理体系 |
| `market_discovery.py` | `/market-discovery` | 16 | `GET /readiness`（显式分流 `choice/sector` 与 `eastmoney`）, `GET /anomalies`, `POST /anomaly-runs`, `GET /anomaly-snapshots*`, `GET /historical-evaluation*`, `GET/POST /candidates*`（含合并/协同对话/校验/治理） | 异动雷达与反向发现；除 `readiness` 外均正则硬限定 `choice/sector` |
| `domains.py` | `/domains` | 17 | `POST /config/{chat,preview,save}`, `GET ""`, `GET/POST /{id}/initialization*`, `GET /{id}/{overview,themes,chain-opportunities*}`, `GET/POST /{id}/themes/{tid}/{score-snapshots,stage-history,evidence}` | 领域配置统一创建与题材/产业链机会只读与快照 |
| `stocks.py` | `/stocks` | 3 | `GET /search`, `GET /{symbol}/profile`, `GET /{symbol}/evaluation` | 个股评价核心入口；支持 QDC 共享日线注入与缺池降级 |
| `scores.py` | `/scores` | 6 | `GET/POST /market-environment`, `GET /stocks/{symbol}/{fact-score,context-score}`, `GET/POST /stocks/{symbol}/evidence` | 市场环境与个股事实分/研究适配分（旧 `/alpha` 已彻底移除） |
| `signals.py` | `/signals` | 6 | `GET /review-{summary,cohorts}`, `GET/POST /stocks/{symbol}/trade-score*`（评分/快照/历史/复盘） | 交易动作信号与 T+5/10/20 复盘 |
| `backtests.py` | `/backtests` | 22 | `GET /readiness`, 基准与涨跌停执行事实刷新/覆盖、批量补日线、静态篮子回测 `GET/POST /static*`（绩效/行业归因/行业曲线/委托执行事实评估） | 严格 `BACKTEST_A` 等权买入持有静态回测 |
| `evidence.py` | `/evidence` | 43 | `GET /financial-disclosure`（QDC 财务固定版）、`GET /facts`（支持 QDC 日线/估值/主力资金注入）、旧证据关系/图谱/文本质量、Obsidian 旧托管 Vault 导出与变更集全套工作流（`preview/accept/reject/rollback`） | 含新一代只读事实入口、受控知识变更集，及未物理删除的旧证据/汇总接口 |
| `news_policy.py` | `/news-policy` | 13 | `GET /processing-records*`, `POST /processing-records/{run_key}/collect`, `POST /personal-library/retry`, `POST /relay-announcements/full-text`, `GET /{feed,window,catalysts}`, `GET/POST /{archive*,evidence}` | 新闻流、处理记录、归档与隔离态个人库收藏触发 |
| `object_graph.py` | `/object-graph` | 22 | 身份审核与决策（`identity-review`, `identity-decisions`）、影响只读投影（`target-impacts`, `shared-impacts`, `node-impacts`）、图谱发布与就绪（`network`, `initialize`, `readiness`）、对象/画像/分面/判断包/向量索引/绑定 CRUD | 全局标准对象图谱核心接口 |
| `text_research.py` | `/text-research` | 9 | `GET /routes`, `GET/PUT /workflow-routes`, `POST /ask`, `GET /answers`, `POST /knowledge/{preview,accept,reject,rollback}` | 筛选/研究路由目录（仅两项可编辑）、按需问答与原生 `navigation_research` 知识补丁 |
| `workbench.py` | `/workbench` | 4 | `GET /{live,articles,graph,trace}` | 可视化工作台全只读接口（`?mode=ro` + `PRAGMA query_only=ON`） |
| `overseas_facts.py` | `/overseas-facts` | 5 | `GET /{catalog,coverage,metrics,context-links,replay-readiness}` | 海外商品/宏观事实与回放就绪 |
| `research.py` | `/research` | 26 | `GET /daily-brief`, `GET/POST /daily-brief-comment`, `GET /sample-readiness`, 6 个横向比较接口、`GET /events*`（含解释/链/复盘/相似案例/观察点/AI 报告/反馈）、`POST /events/{id}/settle`、题材推送与历史种子 | 每日简报、研究事件/篮子结算与复盘报告 |
| `llm.py` | `/llm` | 1 | `POST /theme-preview-chat` | 题材预览对话（记入 `llm_task_run_v2`） |
| `scheduler.py` | `/scheduler` | 31 | `GET /status`, `GET /qdc-watermarks`（只读 9 域水位）, `GET/POST /runtime`, `GET/POST /runs*`（含显式 `profile="qdc_platform_sync"`、`retry`/`repair`/`historical-replay`）、上线与日闭环评估、18 个历史回放接口 | 调度运行时与 QDC 增量同步中心（自动调度默认关闭，`enabled=False`）；另在 `data_history.py` 暴露只读别名 `GET /api/v2/history/qdc-watermarks` |
| `single_agent.py` | `/single-agent` | 5 | `GET /catalogue`（QDC 发布日线目录）, `GET /sessions`, `GET /sessions/{id}`, `GET /sessions/{id}/artifacts/{path}`, `POST /sessions/{id}/execute`（`approved=True & start=True` 门控） | **活跃单 Agent 实验室主平台入口**（独立挂载、零后台线程，支撑 `/?tool=research-lab`，不依赖封存多 Agent 路由） |
| `research_lab.py` 等 4 模块 | `/research-lab` | 112 | `research_lab.py` (100) + `research_team_inbox.py` (8) + `research_team_alignment.py` (2) + `research_result_dialogue.py` (2) | **历史多 Agent 与旧受控研究路由**（已由 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=0` 默认物理隔离不挂载，设为 `1` 时可完整还原） |

### 4.2 独立运行端点的补充清单（不在 `main.py`）
- **单 Agent 实验室独立 Web**（`v2/backend/app/research_lab/single_agent_web.py`，交接期运行于如 `8709`）：`GET /runtime`、`GET /research/{session}`、`POST /research/{session}/messages`、`POST /research/{session}/execute`、`GET /research/{session}/artifacts/{filename:path}`。
- **Obsidian 本地动态图表服务**（`scripts/obsidian_market/live_chart.py`，正式 `8874` / 隔离 `8896`，手动启停）：`GET /echarts.js`、`GET /chart/<series>`、`GET /data/<series>?window=1y|5y|all`。

---

## 五、特殊情况当前处理标准（源码与合同交叉核实）

| 特殊场景 | 当前权威处理标准 | 源码 / 合同落实依据 |
|---|---|---|
| **1. 三时间语义冲突** | 严禁合并“最新日期”：① **平台更新日**（更新状态，不代表覆盖齐全）；② **数据所属日/期间**（事实业务日期）；③ **市场可见时间**（回测按市场/来源真实可见语义，**不以导入时间推迟日线可见日**，如 8 日更新的 7 日日线仍为 7 日可见） | `2026-12-05` 设计稿、`first-contract.md`、SOP 共用口径（2026-12-09） |
| **2. 已切源范围缺数 / 错版 / 库不可读** | 命中 `SERENDIPITY_DAILY_FACTS_DB` + `production_enabled=1` 范围后：缺行返回 `local_daily_missing`、显式旧源返回 `old_daily_source_disabled_for_scope`、跨窗标 `local_scope_partial`、库不可读保守报 `shared_daily_store_unavailable`；**绝不回退旧 SQL 或联网补取**。错版时暂停产品（保留最后可信版并标 `pause_reason`），**禁止关开关回旧 API** | `data_sources/published_daily.py`、`router.py`、`data_history/stock_daily.py`、`jobs.py`、`probes.py`、`price_backfill.py`、`daily-routing-contract.md` |
| **3. 局部缺失与未知分母** | 缺一只股/一日/一字段只标该项，不阻断无关行或板块走势；区分为“已有值 / 尚未取得待更新 / 来源更新后明确无记录”；**无日历/状态证据不得从 0 行推断休市或停牌**；分母未知（如 `expected_member_count=None`）时仅限制全体排名，不得把已观测子集冒充全量；全平台不设统一补值规则，未定前保留缺失标记不静默造值 | `daily_reader.py:_observation_coverage`、`board_reader.py`、SOP 共用口径 |
| **4. QDC 日线 `amount` 单位实证** | 经包 S0 15/15 VWAP 交叉抽检确认 `cn_daily_full.amount` 单位为 **元（yuan）**，统一市场库 `qdc_market.sqlite:stock_daily` 已以 `amount_yuan` 标准列落盘；若未来新域单位未确认，仍坚持强制存 `NULL` 不猜填 | `first-contract.md`、`platform_data/sync_engine.py`、`platform_data/market_store.py` |
| **5. 裸 6 位代码与跨市场别名** | 禁止仅凭 6 位代码跨股/指/基合并；切源路由要求显式交易所命名空间（SH/XSHG、SZ/XSHE、BJ/XBSE）唯一解析，多市场歧义直接 `blocked`；新产品/估值/资金仅按合同范围准入（如估值/主力资金拒收 B 股） | `daily_products.py`、`published_daily.py`、`valuation_import.py`、`main_order_flow.py` |
| **6. 确认空观测 vs 抓取失败** | 经复核源返回 0 行记录入独立 `*_fact_coverage_v2` / `choice_sector_observation_v2` 作为有效事实，不伪造空行、不误计为源故障 | `data_history/stock_limit_events.py`、`choice_sector_observation_v2` |
| **7. 个股异常与财务边界** | 写入 `data_exception_case_v2`（非事实表）；确认 `individual_boundary` 豁免全市场覆盖率但保留在个股详情可见；命中财务边界的个股在 `compute_stock_fact_score` / `compute_stock_alpha_score` / `trade_signal` 均返回 `total_score=None, input_status/quality_status="individual_boundary"` 且拒绝持久化；金融股自动豁免 `grossprofit_margin` | `data_history/exceptions.py`、`financial_coverage.py`、`scoring/explainable.py`、`signals/trade_execution.py` |
| **8. 财务多源字段回退** | 在线路由按 `fina_indicator -> income_balancesheet_derived -> akshare` 逐报告期逐字段互补并标 `router/financial_merged`；本地历史覆盖按 5 级优先级在 `announce_date <= as_of` 内做单元格级合并。**QDC 独立财务 6 指标严禁混入旧表或旧评分** | `router.py:_read_financial_category`、`financial_coverage.py`、`financial_derivation.py`、`financial_import.py` |
| **9. 源文件写中变化 / 半文件 / 同键异值** | QDC 导入对每分卷前后双核 `(size, mtime, SHA-256)` 并在批次末尾三核；文件变动或半文件直接拒绝发布并保留旧版；同键同值去重复用，同键异值且无权威顺序拒收整批；同批重投幂等返回 `reused=True` 且零新增待办 | `daily_import.py`、`reference_import.py`、`board_import.py` |
| **10. 新闻时区未知与日级精度（双分支守卫）** | 仅 `second` 精度且显式时区可进入严格盘中（`intraday_strict=True`）；日级或未知时区（如当前 QDC `imai_news`）数据库中 `published_at=NULL` 绝不伪造盘中时刻：`intraday_strict=True` 保持 0 调用硬阻断；盘后题材研究模式（`mode="eod_research"`）按 `available_date <= target_eod_date` 放行并强制标记 `intraday_usable=False` 与 `仅日级/盘后研究口径，不用于盘中时序` | `platform_data/news_import.py`、`news_policy/{batch,projections,navigation_views}.py`、`scripts/obsidian_market/news_time.py` |
| **11. 缺证券池（`universe_snapshot_id`）时的个股评价** | `stock_fact_rule_v3` 已摆脱对旧 `market_universe_snapshot_v2` 强耦合，直连 `qdc_market.sqlite` 5 域计算；局部缺失维度仅标缺项并按可用维度重新归一化权重（ADR-02），绝不填 0 惩罚或罢工 | `scoring/stock_fact_v3.py`、`stock_research/evaluation.py` |
| **12. 同名不同义域的隔离** | 东财板块（1,094 板块，QDC 默认一等源）与 Choice（保留可选）显式隔离；QDC 主力净额不冒充旧全档资金净额；QDC `weighted_roe_pct`/`total_operating_revenue_yoy_pct` 标注 `current_revision` 不冒充历史 PIT 财报；海外债不改名 FRED `DGS10`；期货微秒/夜盘不塞入股票毫秒日盘 reader | `board-contract.md`、`main-order-flow-contract.md`、`financial-current-contract-plan.md`、`remaining-domains.md` |
| **13. 每日简报板块越界降级（已于包 S3/包 7 正式修复）** | `daily_brief.py` 已捕获板块越界 `ValueError` 并做局部降级（`sector_observations_status="unavailable"`），不导致整份简报失败；前端日期控件支持窗口内/外切换不吞键不回弹 | `research/daily_brief.py`、`components/DailyResearchBriefPanel.tsx` |
