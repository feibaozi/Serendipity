# 08 · QDC 统一双库建设与业务模块对齐施工 SOP

> **状态**：当前有效施工 SOP  
> **负责范围**：在 `D:\数据\SerendipityDATAbase\` 落地全新统一双库（`qdc_market.sqlite` + `serendipity_app.sqlite`），从只读参考库选择性迁移保留资产，并驱动各业务模块全面向 QDC 原生口径对齐（包 S0–S9）。  
> **本文权威定义**：施工顺序、操作动作、权限/禁止红线、每包硬性通过判据与停止条件；**本 SOP 不记录动态进度或“唯一下一步”**，实际执行状态统一更新至 [05-status-and-gaps.md](../05-status-and-gaps.md)。  
> **替代与并存关系**：本 SOP 为 [07-qdc-database-and-module-alignment-blueprint.md](07-qdc-database-and-module-alignment-blueprint.md) 的唯一执行规范；早期 [QDC 试点分包 SOP](../../plans/2026-12-08-qdc-platform-database-construction-sop.md) 保留作历史试点与包 0–6 既有证据追溯，不再作为后续扩面与模块对齐的主指令；单 Agent 审批计算边界继续服从 [approval-compute-sop.md](../../research-lab/single-agent/approval-compute-sop.md)，Obsidian 个人主库操作边界继续服从 [obsidian-personal-knowledge-current-sop.md](../../obsidian-personal-knowledge-current-sop.md)。  
> **最近核对**：2026-12-09（对照 `D:\数据\QDCData` 实测、原 `data/serendipity_v2.db` 外键拓扑实查及 `v2/backend` 源码）

---

## 一、目标、物理拓扑与硬边界

### 1.1 终态物理拓扑（两库一直读 + 原库只读参考）

| 路径 | 角色 | 读写权限 | 核心约束 |
|---|---|---|---|
| `D:\数据\QDCData` | 本地市场源数据（109 数据集 Parquet） | **平台全程只读** | 严禁写入任何文件、锁、索引或临时目录 |
| `D:\数据\SerendipityDATAbase\qdc_market.sqlite` | **库 A：统一市场与参考事实库** | 仅 `qdc_platform_sync` 单写者短事务写入；业务消费端强制 `?mode=ro` | 承载 9 组核心市场/参考/板块/估值/主力资金/A 股财务/海外事实，Append-Only 修订 + 统一水位 |
| `D:\数据\SerendipityDATAbase\serendipity_app.sqlite` | **库 B：精简业务应用库** | 业务应用正常读写（`WAL` + `foreign_keys=ON`） | 从原库选择性迁移 **28 张白名单表**（图谱 9 + 新闻工作流 18 + `llm_task_run_v2`），其余研究/回测/调度/点评表全新空建 |
| `data/serendipity_v2.db`（~40.1GB） | **原开发主库（参考档案）** | **本 SOP 全程严格只读（`?mode=ro`）** | 仅作包 S2 一次性白名单迁出源与历史对照，**严禁任何写入、删表或结构修改** |
| `D:\数据\SerendipityDATAbase\{daily,reference}-pilot.sqlite` | 包 6 历史试点库 | 保留原样不删 | 切至新双库并通过包 S9 总对账前不删除 |
| `D:\个人知识库` | Obsidian 个人知识主库 | 仅由 `scripts/obsidian_market/` 在获批边界内操作 | 严禁旧后端 `v2/backend/app/knowledge/*` 指向此目录；`private` 永久禁读 |

### 1.2 全包共用铁律（不可违背）
1. **三时间严格分离**（[ADR-01](../04-decisions-and-glossary.md)）：`平台更新日`、`数据所属日/期间`、`市场可见时间`绝不混写；回测按市场可见语义而非导入时间。
2. **局部缺失不阻断、不静默造值**（[ADR-02](../04-decisions-and-glossary.md)）：缺一只股/一日/一字段只标受影响项，不隐藏其他可用数据，不填 0 或伪造完整分母。
3. **不向旧格式妥协**（[ADR-13](../04-decisions-and-glossary.md)）：新模块直接消费 QDC 原生字段（元成交额、主力净额、加权 ROE 等），不伪造旧字段名，不迁移旧开发期评分/快照/研究事件。
4. **多 Agent 封存零删除物理隔离**（[ADR-15](../04-decisions-and-glossary.md)）：保留全部多 Agent 代码与历史工作区，但默认完全不挂载路由与后台轮询线程。
5. **回测复盘保留独立职责**：回测复盘聚焦规则化/静态篮子历史检验，直接升级对接 `qdc_market.sqlite`（含复权与真实涨跌停/ST/停牌），与单 Agent 实验室（开放观点验证）明确分工。
6. **新闻盘后日级放行 + 严禁盘中**（[ADR-14](../04-decisions-and-glossary.md)）：日级/未知时区新闻显式标 `intraday_usable=False` 放行进入盘后轻导航与对象消费；严格盘中与盘中回测继续硬阻断。
7. **临时文件与密钥纪律**：所有隔离测试库、pytest `basetemp`、迁移演练副本统一放项目 `_tmp/qdc-alignment-<包号>/` 并在收包后清理；严禁读取或打印 `.env` 密钥。

---

## 二、前置复用证据与强制人工授权关口

### 2.1 可直接复用的既有实测证据（不重复浪费时间或模型调用）
- **第一优先级 P0 代码修复已落地并通过 46 项后端单测 + 前端构建**：每日简报板块越界降级 + 前端草稿日期控件、Relay 404 两层透传、旧知识导出器 `vault_guard.py` 护栏（见 [05-status-and-gaps.md](../05-status-and-gaps.md)）。
- **本地 QDCData 实测基线（2026-12-09）**：109 数据集盘点、`cn_daily_full.amount` 15/15 跨价位均价验证为 `yuan`、`cn_financial_indicator` 2026-09 匹配 5,684 家 A 股、`imai_news` 2026-12 29,551 条（5 源 + `available_rule` + `is_repost`）、`cn_index_1d` 554 指数含 `000300.XSHG`（不含 `000985`）、`dc_daily` 1,094 东财板块。
- **原库 28 表外键拓扑实查（2026-12-09）**：外部外键引用为 `0`，基线行数已锁定。
- **单 Agent 包 0–4 审批计算主链与 Obsidian 既有关闭批次**：直接沿用，不重跑旧题或重开已关闭批次。

### 2.2 强制人工授权关口（触及以下动作前必须暂停并请用户明确批准）

| 关口 | 涉及包 | 必须获得用户确认的内容 | 禁止的越权行为 |
|---|---|---|---|
| **G1 · D 盘正式新建双库** | S1、S2 | 批准在 `D:\数据\SerendipityDATAbase\` 创建 `qdc_market.sqlite` 与 `serendipity_app.sqlite`（隔离演练可在 `_tmp/` 自主先行） | 未获批直接在 D 盘建正式库或修改既有试点库 |
| **G2 · `.env` 默认双库切源** | S2、S9 | 批准配置 `SERENDIPITY_MARKET_DB`、`SERENDIPITY_APP_DB` 并将正式 `8703` 切至 D 盘新双库 | 擅自改写 `.env` 或自动覆盖既有切源配置 |
| **G3 · 真实付费模型小批验证** | S6 | 批准用明确样本（如 1–2 篇真实 `imai_news`）发起源解析/筛选/轻导航/报告真实 LLM 调用 | 擅自触发批量历史新闻匹配或重跑已完成调用 |
| **G4 · 单 Agent 正式计算启动** | S8 | 批准具体 `plan_id`（`approved=True, start=True`）驱动发布版进入正式 Docker 容器 | 代用户批准或绕过 `submit_plan` |
| **G5 · Obsidian 正式库验证/写入** | S9 | 批准在正式 `D:/个人知识库` 做应用内嵌验证或任何写入动作 | 擅自写入正式 Vault 或触碰 `private` |

---

## 三、分包施工细则（包 S0 – 包 S9）

> 每包必须按顺序收口；**凡依赖前一包产物的，前一包未通过不得进入下一包正式验收**。

---

### 包 S0 · 安全底盘、多 Agent 物理隔离、合同锁定与双库路径配置化

**目标**：建立无干扰、可切换、可回滚的工程底盘，不修改任何现有业务运行行为。

**具体动作**：
1. **Git 基线核查（人工确认前置）**：核查工作区 Git 不可用的原因；若用户决定初始化/恢复本地 Git，先配齐 `.gitignore`（严排 `.env`、`data/*.db`、`_tmp/`、`v2/output/`、`node_modules/`、`v2/frontend/dist/`）并创建初始基线提交；若暂不启用 Git，则在 `_tmp/qdc-alignment-s0/manifest.json` 记录受改动文件改动前 SHA-256 备份。
2. **多 Agent 物理隔离开关**：修改 `v2/backend/app/main.py`，引入环境变量 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT`（仅值为 `"1"` / `"true"` 时开启，默认关闭）：
   - 关闭时：`create_app()` **不传入 `research_lifespan`**（或传空 lifespan，确保 `team-review-worker` 与 `result-review-worker` 零启动），且**不挂载** `research_lab_router`、`research_team_inbox_router`、`research_team_alignment_router`、`research_result_dialogue_router`（保留全部源码文件零删除）；
   - 开启时：100% 恢复原有 lifespan 与 4 组路由。
3. **合同锁定 `amount=yuan`**：更新 `v2/docs/audits/qdc-platform-database/first-contract.md` 补充 2026-12-09 的 3 股 × 5 日（15/15 命中 `[low, high]`）VWAP 实测回执，正式将 `cn_daily_full.amount` 标准单位确立为 `yuan`。
4. **双库路径配置化**：修改 `v2/backend/app/db/connection.py`：
   - `get_v2_db_path()` 支持读取 `SERENDIPITY_APP_DB`（未配置时仍回落 `<repo>/data/serendipity_v2.db`，保障平滑过渡）；
   - 新增 `get_market_db_path(configured_only: bool = False)` 读取 `SERENDIPITY_MARKET_DB`（默认 `D:/数据/SerendipityDATAbase/qdc_market.sqlite`；`configured_only=True` 时未配置返回 `None`），并保留原有 `get_daily_facts_path()` 向后兼容直至包 S9 收口；
   - 同步补齐 `.env.example` 缺失的环境变量注释项（严禁填真实值）。

**禁止事项**：不删除任何多 Agent 代码或历史工作区；不修改 `.env` 现有生产值；不写入 `data/serendipity_v2.db` 或 D 盘。

**通过判据**：
- 离线单元测试通过：默认 `create_app()` 路由表不含 `/api/v2/research-lab/*` 且无多 Agent 后台线程启动；设 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=1` 时完整恢复 112 路由；
- `get_v2_db_path()` 与 `get_market_db_path()` 环境变量覆盖与默认回落单测通过；
- `first-contract.md` 已记录 `amount=yuan` 实测证据且可复查。

**停止条件**：多 Agent 默认开关无法干净阻断后台线程，或导致既有非多 Agent 测试失败时停止排查。

---

### 包 S1 · `qdc_market.sqlite` 统一 Schema、同步编排器与只读门面

**目标**：建成新一代统一市场与参考事实库代码体系，并在隔离目录与（获 G1 批准后）D 盘完成 2026 全市场 9 域全量导入与查询验证。

**具体动作**：
1. **统一 Schema 与存储模块**（新建 `v2/backend/app/platform_data/market_store.py`）：
   - 在单一 SQLite 库中建立 9 组核心表（启用 `WAL` + `foreign_keys=ON`），全部沿用 Append-Only 修订模型（`publication_id` 入主键，仅变化键值追加修订，同值复投零新增）：
     1. 元数据与水位：`dataset_publication`、`product_pointer`、`consumer_pending`；
     2. 身份与日历：`instrument_identity`、`trade_calendar`；
     3. 复权/停牌/ST：`stock_adj_factor`、`stock_suspend`、`stock_st`；
     4. 个股与指数日线：`stock_daily`（含 `amount_yuan`）、`index_daily`（双索引 `(instrument_id, trade_day)` 与 `(trade_day, instrument_id)`）；
     5. 涨跌停与炸板：`stock_limit_status`（融合 `cn_limit_flag` 状态与 `cn_limitupdown_1d` 涨停时间/连板/板块标签）；
     6. 板块与行业：`board_directory`、`board_daily`、`board_member_set`、`board_member`、`stock_industry`（东财 `dc_*` + `cn_industry_tdx`）；
     7. 估值与主力资金：`stock_valuation_daily`、`stock_mainflow_daily`（沪深北 A 股按身份准入，拒 B 股；金额元、占比 `%`）；
     8. 当前财务指标：`stock_financial_current`（过滤 `.SH/.SZ/.BJ` 剔除 `.NQ` 新三板，覆盖 5,684 家 A 股，保留 `notice_date`、`update_date`、`listed_at_report_date`）；
     9. 海外与宏观：`overseas_market_daily`（`global_index_1d`、`us_futures_1d`、`cmo_commodity`、`cn_macro_monthly`）。
2. **统一增量同步器**（新建 `v2/backend/app/platform_data/sync_engine.py` + CLI `v2/scripts/sync_qdc_market.py` + 注册显式调度任务 `qdc_platform_sync`）：
   - 按拓扑顺序同步各域，每分卷读取前/后双核 `(st_size, st_mtime_ns, SHA-256)`，已成功且指纹未变的分卷直接跳过（幂等）；
   - 目标路径落在 `D:\数据\QDCData` 内时硬拒绝；单域源缺卷或写中冲突仅隔离该域并输出详细 `domain_status`，不阻断无关域发布；
   - 同步完成后输出结构化水位摘要：每域的 `platform_updated_at`、`source_min_day`、`source_max_day`、`inserted/revised/unchanged`、`missing/skipped`。
3. **统一只读查询门面**（新建 `v2/backend/app/platform_data/query_facade.py`）：
   - 强制 `?mode=ro` + `PRAGMA query_only=ON`；提供全站共用只读接口：
     - `get_watermarks()`（全库水位总览）；
     - `resolve_instrument(code_or_symbol)` / `get_trading_calendar(...)` / `get_tradable_universe(trade_day)`（实时由 `instrument_identity + trade_calendar + stock_suspend + stock_st` 生成，支持过滤停牌/ST）；
     - `get_stock_daily(symbol, start, end, adj_mode='raw'|'hfq'|'qfq')`、`get_market_cross_section(trade_day)`（一次取全市场当日日线 + 涨跌停状态 + 估值 + 主力资金）；
     - `get_index_daily(index_code, start, end)`、`get_board_observations(trade_day, system='eastmoney', include_members=False)`、`get_financial_current(symbol, report_period=None)`、`get_overseas_daily(...)`。
4. **两步导入验证**：
   - 先在 `_tmp/qdc-alignment-s1/qdc_market_core.sqlite` 导入两领域 35 股 + 3 试点股 + 12 月全市场截面验证正确性；
   - 获 **G1 授权** 后，在 `D:\数据\SerendipityDATAbase\qdc_market.sqlite` 执行 2026 全年 9 域全量首装，并执行第二次空跑复投核验幂等性（`inserted=0, revised=0`）。

**禁止事项**：禁止向 `D:\数据\QDCData` 写任何文件；禁止把高频分钟、`cn_tick`、`cn_factor_daily`（833MB）或 `cn_fin_statements`（282 列）灌入 `qdc_market.sqlite`；禁止对缺失值静默填 0。

**通过判据**：
- 隔离单测覆盖：全 9 域导入、同批幂等复投 0 新增、模拟修订保留旧版可读、半文件/冲突拒收、只读门面 `raw`/`hfq` 复权计算一致性与 `amount_yuan` 精度核对；
- D 盘正式 `qdc_market.sqlite` 跑通 2026 全年 9 域导入且 `PRAGMA integrity_check = ok`；抽检 `600519.XSHG`（含 `amount_yuan`）、`000300.XSHG`、`BK0145.DC`、2026-09 财报 5,684 家 A 股覆盖、12-08 最新日期全部准确；
- 二次运行 `sync_qdc_market.py` 确认 `inserted=0, revised=0`，全市场单日截面查询延迟实测落录。

**停止条件**：若全市场 9 域总库体积异常超 5GB 或单日截面查询耗时 >500ms，停止优化索引/列裁剪后再进入包 S2。

---

### 包 S2 · `serendipity_app.sqlite` 初始化与 28 表白名单选择性迁移

**目标**：在 `D:\数据\SerendipityDATAbase\serendipity_app.sqlite` 建立轻量干净的业务应用库，零损失迁入已批准的 **28 张白名单表（选项 A）**，原 `data/serendipity_v2.db` 保持零改动。

**白名单 28 张表与精确三层外键拓扑顺序（经 2026-12-09 实测，外部外键为 0）**：

| 迁移层级 | 目标表清单（括号内为原库 2026-12-09 实测基线行数） | 类别 |
|---|---|---|
| **Layer 1（根表，12 张）** | `standard_object_v2` (103)、`object_relation_build_v2` (3,753)、`object_facet_embedding_v2` (370)、`matching_network_snapshot_v2` (3)、`object_navigation_card_v2` (90)、`news_policy_raw_v2` (2,013)、`news_intake_state_v2` (3,374)、`news_source_checkpoint_v2` (4)、`news_navigation_job_v2` (74)、`news_navigation_lease_v2` (0)、`news_navigation_research_v2` (1)、`llm_task_run_v2` (459) | 图谱 5 + 新闻 6 + LLM 审计 1 |
| **Layer 2（一级子表，14 张）** | `domain_node_binding_v2` (145)、`object_identity_resolution_v2` (63)、`object_profile_snapshot_v2` (181)、`object_profile_build_v2` (134)、`market_driver_reading_v2` (90)、`news_source_observation_v2` (984)、`news_archive_index_v2` (1,232)、`news_event_profile_v2` (558)、`news_driver_eligibility_v2` (424)、`news_routing_scope_v2` (427)、`news_screening_task_v2` (45,861)、`news_screening_call_v2` (10,693)、`news_screening_run_v2` (427)、`news_navigation_pair_v2` (1,269) | 图谱 4 + 新闻 10 |
| **Layer 3（二级子表，2 张）** | `news_screening_consumption_v2` (543)、`news_screening_supersession_v2` (0) | 新闻 2 |

> **明确不迁移的表（留原库只读参考，新库按 schema 全新空建）**：全部旧源事实表（`stock_daily_v2` 等 33 表）、旧宇宙/评分/信号/异动快照（17 表）、旧研究事件（2 行）/回测（0 行）/旧知识变更集（16 行）、旧版 v5 `news_standard_reading_v2`/`standard_text_relation_v2`、`raw_evidence_v2`/`evidence_relation_v2`、旧多源补数与审计作业表。

**具体动作**：
1. 编写幂等只读迁出脚本 `v2/scripts/migrate_app_db_selective.py`：
   - 以 `?mode=ro` 打开原 `data/serendipity_v2.db`，记录迁前原库大小与修改时间；
   - 在目标路径执行 `init_db()` + 动态路由表（`news_screening_route_v2`、`news_research_route_v2`）与 QDC 新闻辅助表（`qdc_news_{import,version,current,pending}`）建表；
   - 按 Layer 1 → Layer 2 → Layer 3 顺序在单事务内逐表复制并计算每表行集合稳定 SHA-256 校验和；
   - 自动执行 `PRAGMA integrity_check` 与 `PRAGMA foreign_key_check`，输出迁移对账 JSON 回执。
2. 先在 `_tmp/qdc-alignment-s2/serendipity_app_trial.sqlite` 完整演练迁移，并将隔离后端指向该试迁库验证：两域图谱 `readiness=ready`（revision 2，90 对象/57 绑定/196 边）、3D/2D 工作台 `/workbench/graph` 与 `/workbench/articles`、新闻只读投影 `target_impacts`/`shared_impacts` 全部一致。
3. 获 **G1 授权** 后，正式生成 `D:\数据\SerendipityDATAbase\serendipity_app.sqlite`（**本包暂不切换 `.env` 默认正式路径**，仍保持隔离双库验证直至模块对齐就绪）。

**禁止事项**：禁止对 `data/serendipity_v2.db` 以读写模式打开；禁止迁移旧评分/旧日线/旧多源表；禁止修改既有已冻结新闻判断与图谱哈希。

**通过判据**：
- 28 张表逐表行数 100% 相等、逐表校验和 100% 匹配；
- `PRAGMA integrity_check = ok`、`PRAGMA foreign_key_check` 返回空集；
- `serendipity_app.sqlite` 体积符合预期（远低于原 40.1GB，预计 <200MB），原 `data/serendipity_v2.db` 文件大小与 mtime 丝毫未变；
- 图谱就绪检查、两域节点投影与工作台 `/workbench/{graph,articles,trace}` 回归通过。

**停止条件**：任意一张白名单表出现行数不符、外键报错或图谱 revision 校验失败时立即停止，排查前不推进包 S3。

---

### 包 S3 · M1 市场跟踪、宽度/环境、东财板块与每日简报全面对齐

**目标**：让市场宽度、市场环境、异动雷达与每日简报原生直连 `qdc_market.sqlite`，彻底解除 `choice/sector` 硬锁，并完成包 7 遗留的前端浏览器刷新验收。

**具体动作**：
1. **市场宽度与市场环境 QDC 原生直算**：
   - 新增/改造 `v2/backend/app/data_history/market_breadth.py` 与 `scoring/market_environment.py` 的 QDC 读取路径：当配置 `SERENDIPITY_MARKET_DB` 时，直接从 `query_facade.get_market_cross_section(trade_day)` 计算全市场上涨/下跌/真实涨停/真实跌停/真实炸板（源自 `stock_limit_status`）与**元口径总成交额**，流动性分位数直接读历史 20+ 交易日截面，不再依赖旧 `stock_daily_v2` 或多源基线审批。
2. **市场发现解除 Choice 硬锁**：
   - 修改 `v2/backend/app/api/market_discovery.py` 与 `market_discovery/{readiness,anomaly,snapshots,evaluation}.py`：将 `sector_source_id` 校验放开为 `^(eastmoney|choice/sector)$`（当 `SERENDIPITY_MARKET_DB` 启用时默认 `eastmoney`，保留 `choice/sector` 可选）；
   - 基于 `qdc_market.sqlite` 的 1,094 个东财板块 `board_daily` + `board_member` + `stock_daily` + `stock_mainflow_daily` 实现东财板块异动观察、资金流向与成员明细；历史完整分母未知时沿用 2026-12-09 口径明确标为“已观测成员统计”，绝不隐藏板块走势。
3. **每日简报对齐与包 7 前端浏览器复验**：
   - `research/daily_brief.py` 直连 `qdc_market.sqlite` 输出市场环境/宽度/板块观察与平台水位（保留已修复的越界局部降级与图谱/新闻只读投影）；
   - 启动隔离双库后端 + 前端（指向 `qdc_market.sqlite` + `serendipity_app.sqlite`），在真实浏览器中验收：① 市场发现页东财 1,094 板块观察与成员明细及刷新同版；② 每日简报页切换多个日期（含窗口内与窗口外日期），核实草稿日期控件不吞键、不回弹、越界不崩页、刷新同版。

**禁止事项**：不得在已切 `SERENDIPITY_MARKET_DB` 路径中回退查旧 `stock_daily_v2` 或联网拉行情；不得把未知历史分母冒充全体成员排名。

**通过判据**：
- 市场宽度/环境/异动/简报针对 `qdc_market.sqlite`（含 `2026-12-08` 最新交易日）定向单元测试全过；
- 真实隔离浏览器验收通过并留证（覆盖市场发现、成员明细、每日简报日期切换与刷新同版），包 7 正式收口；
- 前端 `npm run build` 通过。

**停止条件**：浏览器简报日期控件或板块观察出现数据错版、500 或隐式联网调用时停止修复。

---

### 包 S4 · M4 个股评价 v3（原生 QDC 5 域重构）

**目标**：彻底摆脱旧 7 因子字段与旧 `market_universe_snapshot_v2` 强耦合，用 QDC 原生 5 域打造干净、透明的 `stock_fact_rule_v3` 个股评价体系。

**具体动作**：
1. **实现 `stock_fact_rule_v3`**（`v2/backend/app/scoring/stock_fact_v3.py` 及集成至 `stock_research/evaluation.py`、`api/stocks.py`、`api/scores.py`）：
   - 直接从 `query_facade` 读取单一一致发布视图的 QDC 原生 5 域：
     1. **量价与流动性**：`stock_daily`（含 `amount_yuan`）+ `stock_adj_factor`（前/后复权 5/20/60 日收益与波动）；
     2. **估值水位**：`stock_valuation_daily`（`pe_ttm`、`pb`、`circulating_market_cap`、自算流通换手率）；
     3. **主力资金**：`stock_mainflow_daily`（主力/超大单/大单净流入额与占比）；
     4. **当前财务 6 指标**：`stock_financial_current`（毛利率、净利率、负债率、营收总同比、归母净利同比、加权 ROE，携带 `report_period`、`notice_date`、`listed_at_report_date`、`time_mode="current_revision"`）；
     5. **交易约束与风险态**：`stock_st`、`stock_suspend`、`stock_limit_status` 实时判定当日状态。
   - **取消对旧 `market_universe_snapshot_v2` 的强依赖**：只要个股在 `instrument_identity` 中合法且当日有观测，即可产出事实面板与 v3 评价；局部缺失某个域（如某日缺资金或新股缺财报）按 ADR-02 标为该维度 `missing/partial` 并重新归一化可用维度权重，绝不整股罢工或填 0。
   - 保留 `research_fit`（显式领域节点绑定时计算），精简前端冗余重叠分数展示。
2. **个股研究前端页对齐**：更新 `ResearchPage` 个股详情面板，明确展示 5 个原生 QDC 事实区块、平台更新日/事实日期、复权收益、以及财务/估值的 `current_revision` 提示；确认切换日期与刷新保持同版、零外部行情 API 调用。

**禁止事项**：禁止往旧 `roe`/旧全档资金流字段硬塞 QDC 指标；禁止把缺失维度当 0 分惩罚公司；禁止将文本导航影响混入量化分。

**通过判据**：
- 抽样覆盖正常股（如 `600519.XSHG`）、ST 股、停牌日、新股/缺财报股、跨除权日股 5 类边界用例单元测试全过；
- 隔离双库 API 与前端个股研究页实显通过（含 `2026-12-08` 真实最新数据与 180 日真实覆盖统计），被动探测外部行情请求为 `0`；
- 前端 `npm run build` 通过。

**停止条件**：发现复权收益、换手分母或 ST/停牌状态与 QDC 原卷存在口径偏差时立即停止校准。

---

### 包 S5 · M4 研究事件结算与回测复盘全面对齐 QDC

**目标**：保留回测复盘与研究跟踪两个独立模块，使其彻底脱离旧 `stock_daily_v2` 与旧 `BACKTEST_A` 宇宙回填作业，原生接入 `qdc_market.sqlite` 复权价格与真实 A 股执行约束。

**具体动作**：
1. **研究事件与篮子结算对齐**（`v2/backend/app/research/service.py`、`comparison.py`）：
   - 结算器直读 `query_facade.get_stock_daily(..., adj_mode='hfq')`（保留 `raw` 可选对比）与 `get_index_daily('000300.XSHG', ...)`；
   - T+5 / T+10 / T+20 结算在 `serendipity_app.sqlite` 全新干净库中运行，跨除权除息期自动采用后复权收益消除失真，明确标注复权口径与事实发布版本。
2. **回测复盘对齐升级**（`v2/backend/app/backtests/{readiness,static_executor,analytics}.py`、`api/backtests.py`）：
   - 保留静态篮子/规则回测独立产品形态与前端 `BacktestPanel.tsx`；
   - 新增 QDC 原生模式（当 `SERENDIPITY_MARKET_DB` 启用时为默认）：
     - 股票池门禁直接由 `query_facade.get_tradable_universe(entry_date)` 校验（`listing_date <= entry_date` + 确认开市日历），不再要求先跑旧 `market_universe_snapshot_v2` 历史回填；
     - 支持 `pricing_mode: "hfq" | "raw"`（默认 `hfq` 后复权）；
     - 执行约束校验 `a_share_fact_check_v2` 直接消费 `stock_limit_status`（真实一字板/收盘涨跌停/触及涨跌停）、`stock_suspend` 与 `stock_st`，取代旧 9.8% 粗略代理；
     - 默认基准切为 `qdc_market.sqlite:index_daily` 的 `000300.XSHG`（同步修正旧信号回放硬编码 `000985.CSI` 为可配置、默认 `000300.XSHG`）。

**禁止事项**：严禁使用未来日期的停牌/涨跌停/价格信息污染历史回测；严禁对缺失停牌日之外的全市场缺日静默前值填充。

**通过判据**：
- 跨分红除权窗口的研究事件 T+5/10/20 结算与静态回测单测通过，证明 `hfq` 与 `raw` 口径清晰、收益数学可人工复算；
- 真实涨跌停日与停牌日触发 `a_share_fact_check_v2` 约束审计记录通过；
- 隔离双库 API 与回测复盘前端实测创建、运行、查看归因全链通过，`npm run build` 通过。

**停止条件**：若 `hfq` 复权计算与 `cn_factor_daily.close_hfq` 抽样对照出现无法解释的偏差，停止核对复权因子生效日定义。

---

### 包 S6 · M2 领域证券身份对齐 + M3 新闻盘后日级口径与包 8 贯通

**目标**：完成领域配置证券锚定切新库，落地已批准的日级/未知时区新闻盘后放行口径，并用真实 `imai_news` 贯通“入库 → 轻导航 → 两域对象共享投影 → 报告”（正式收口包 8）。

**具体动作**：
1. **领域证券身份对齐**：修改 `v2/backend/app/domains/securities.py` 与 `v2/backend/app/object_graph/stock_preparation.py`，当 `SERENDIPITY_MARKET_DB` 启用时优先读取 `qdc_market.sqlite:instrument_identity`（6,034 条权威身份），保留对旧 `stock_basic_v2` 的回退仅限于未配置新库时。
2. **落地新闻盘后日级放行 + 严禁盘中口径**（修改 `platform_data/news_import.py`、`news_policy/batch.py`、`news_policy/projections.py`）：
   - `news_import.py` 支持从 `imai_news/full/*.parquet` 按 `source` 过滤与 `is_repost=False` 去重批量增量入库至 `serendipity_app.sqlite`；保留 `available_date`、`available_time`、`available_rule`、`publish_precision`；
   - 精确盘中模式（`intraday_strict=True`）：维持现有硬守卫——缺时区或 `publish_precision != 'second'` 一律拦截；
   - **盘后题材研究模式（`mode="eod_research"`，默认用于日常盘后批处理）**：对日级或未知时区材料，按 `available_date <= target_eod_date` 放行进入源解析 v4 → DeepSeek 筛选 → 轻导航，强制标记 `intraday_usable=False` 并在只读投影与前端显式展示“仅日级/盘后研究口径，不用于盘中时序”。
3. **包 8 真实同篇贯通验收（需 G3 授权）**：
   - 先用离线替身测试跑通完整“QDC `imai_news` 入库 → 盘后放行 / 盘中拦截双分支 → 两域对象投影 → 研究事件报告引用”回归；
   - 获 **G3 授权** 后，精选 **1–2 篇**涉及 AI 服务器/数据中心的真实 2026-12 `imai_news` 样本，在隔离 `serendipity_app.sqlite` 上完成真实模型端到端贯通：入库 → `source_low` → DeepSeek 筛选 → 轻导航 → `ai_server` 与 `data_center_infrastructure` 双域只读投影去重 → 研究事件报告引用，全流程记录 token 用量与回执。

**禁止事项**：未获 G3 授权不得发起任何真实模型调用或批量处理 29,551 条 12 月新闻；严禁让 `intraday_usable=False` 材料绕过盘中守卫；严禁修改已迁移的旧冻结答案。

**通过判据**：
- 离线单测证实同一条未知时区/日级 `imai_news` 在 `intraday_strict=True` 被 0 调用拦截、在 `mode="eod_research"` 正常通过并携带 `intraday_usable=False` 标记；
- 获批真实 1–2 篇样本完整走通双域投影与报告生成，重复执行同篇零新增模型调用；
- 证券身份核验切新库测试通过，现有两域图谱 revision 2 校验仍为 `ready`。

**停止条件**：若 `imai_news` 真实样本在两域投影中出现重复计数或时间守卫泄漏到盘中路径，立即停止修正。

---

### 包 S7 · M7 系统管理收口为 QDC 同步与水位中心 + `main.tsx` 渐进拆分

**目标**：让管理员在一个清晰入口完成 QDC 增量更新、查看全站 9 域水位与缺项、管理新闻与图谱，同时按改页顺手拆解 `main.tsx` 耦合状态。

**具体动作**：
1. **后端水位与同步 API**：新增只读水位接口 `GET /api/v2/history/qdc-watermarks`（或挂载在 `/api/v2/scheduler/qdc-watermarks`），直接返回 `query_facade.get_watermarks()`（各域最新平台更新日、事实日期范围、行数、暂停状态、局部缺项摘要）；`POST /api/v2/scheduler/runs` 支持显式提交 `qdc_platform_sync`。
2. **前端系统管理收敛与 `main.tsx` 拆分**：
   - 在 `AdminPage.tsx` 运行中枢与数据质量区增加 **QDC 同步与 9 域水位看板**（支持一键触发指定域/全 9 域增量同步，清晰展示三时间与缺项），把旧多源补数工具收纳至“历史维护（旧库）”折叠区；
   - 将在包 S3–S7 改造过的每日简报、市场发现、个股研究状态从 8,419 行 `main.tsx` 抽出至各自 `features/` 自定义 hooks，减少跨页状态污染。

**禁止事项**：不得开启 `scheduler_runtime_v2.enabled=True` 自动无人值守调度；不得在进入管理页时自动触发全库扫描或写库。

**通过判据**：
- 管理页只读加载零写入、零全库扫描；手动点击触发隔离 `qdc_platform_sync` 可完整展示终态与 9 域水位；
- `main.tsx` 拆分后全站 6 主导航 + 2 工具视图构建通过且无回归。

**停止条件**：前端构建失败或出现页面状态丢失时停止修复。

---

### 包 S8 · M5 单 Agent 实验室对接统一库与主前端入口

**目标**：打通单 Agent 实验室到 `qdc_market.sqlite` 的最后一公里（含发布版正式 Docker 容器计算验收），并将活跃单 Agent 接入主平台工具导航。

**具体动作**：
1. **数据源对接**：更新 `v2/backend/app/research_lab/single_agent_dataset.py`（`published_daily_catalogue`、`prepare`、`materialize`），支持从 `SERENDIPITY_MARKET_DB`（`qdc_market.sqlite`）发现已发布日线/参考产品并冻结 `publication_id`，同时保持原生 Parquet 直读高频/宽表能力不变，严格遵守 `prepare_dataset` 零数据复制、开发容器零 `/inputs` 挂载的隔离铁律。
2. **发布版正式计算验收（需 G4 授权）**：
   - 先用离线与固定供应方 + 真 Docker 容器测试 `qdc_market.sqlite` 发布版从 `prepare -> submit_plan -> approved execute -> materialize -> review_execution` 完整通过；
   - 获 **G4 授权** 后，用一个小范围真实研究计划完成一次“发布版日线（含 `amount_yuan`）进正式 Docker 容器唯一执行 + 重复启动 0 重算”实测验收（不修改既有未结项旧会话）。
3. **主前端入口统一**：将 `single_agent_web.py` 能力以独立只读/受控模块接入主平台 `/?tool=research-lab`（替代旧多 Agent 前端入口），并同步修正 `v2/backend/research-runtime/README.md` 的 2 处滞后描述。

**禁止事项**：严禁向开发容器挂载 `/inputs` 或 `D:\数据\QDCData`；严禁代用户批准计算或自动结项；严禁删改既有封存多 Agent 历史证据。

**通过判据**：
- 离线与真 Docker 隔离测试全过；
- 获批真实发布版计算唯一执行 1 次、重复启动 0 重算、开发容器零真实输入旁路；
- 主前端 `/?tool=research-lab` 可正常浏览单 Agent 会话、待审计划与成果下载（默认不依赖已隔离的旧多 Agent 路由）。

**停止条件**：出现任何真实数据泄露进开发容器或 SDK 版本自检异常时立即中止。

---

### 包 S9 · M6 Obsidian 包 9 内嵌验收与全站 D 盘双库正式切换总对账

**目标**：完成 Obsidian 共享日线图表应用内嵌验证，在用户批准（**G2**）后将正式环境平滑切换至 D 盘统一双库，并完成全站端到端总对账收口。

**具体动作**：
1. **Obsidian 包 9 收口（需 G5 授权）**：
   - 更新 `scripts/obsidian_market/live_chart.py` 的 `PUBLISHED_DAILY_SERIES` 适配读取 `qdc_market.sqlite`；
   - 经用户确认后在 Obsidian 1.15.1 实测共享日线固定图表内嵌显示、切窗不新增归档、旧版回查与 `private` 零访问（不自动替换既有铜/黄金/原油/昇腾正式正文）。
2. **正式双库切换（需 G2 授权）**：
   - 先对 `D:\数据\SerendipityDATAbase\qdc_market.sqlite` 与 `serendipity_app.sqlite` 执行 SQLite 一致性备份（写入备份目录与 SHA-256 清单）；
   - 经用户明确批准，在 `.env` 配置 `SERENDIPITY_MARKET_DB` 与 `SERENDIPITY_APP_DB` 指向 D 盘双库（保持 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT` 未开启/为 `0`），正常启动 `8703`/`5173`；
   - 验证原 `data/serendipity_v2.db` 哈希/大小/mtime 全程未变动。
3. **全站 6 大业务模块端到端总对账**：
   - 从一次真实 QDC 更新 → `qdc_platform_sync` 水位刷新 → 依次只读复核：今日工作台简报、市场发现 1,094 东财板块、领域研究两域图谱、个股评价 v3、研究结算与回测复盘、新闻轻导航投影、可视化 3D/2D 工作台、单 Agent 实验室目录；
   - 被动观测确认正常行情读取与缺数查询对外行情 API 请求为 `0`（单独注明既有实时自选报价边界）；
   - 核对后清理全部 `_tmp/qdc-alignment-*` 临时演练目录，更新 [05-status-and-gaps.md](../05-status-and-gaps.md) 与 [02-data-layer-and-apis.md](../02-data-layer-and-apis.md) 正式收口。

**禁止事项**：切源错版时严禁悄悄切回旧 `data/serendipity_v2.db` 或联网补抓，必须暂停受影响产品指针并基于备份修复；未经确认不得删除原 `data/serendipity_v2.db` 或历史 `*-pilot.sqlite`。

**通过判据**：
- 全站 6 大模块在正式 `8703/5173` 上均由 D 盘双库驱动通过，且无多 Agent 后台轮询线程；
- 原 `data/serendipity_v2.db` 保持只读完整零修改；
- Obsidian 1.15.1 应用内嵌验收留证；
- 最终对账报告落盘至 `v2/docs/audits/qdc-alignment-closeout/README.md` 且 `05-status-and-gaps.md` 同步更新。

---

## 四、通用测试、留证与回滚规范

1. **四级证据严格分记（禁止混算通过）**：
   - `离线单测`（pytest 内存/临时夹具）≠ `隔离实数验收`（真实 QDC 数据 + `_tmp/` 隔离库）≠ `浏览器实显`（真实前端交互与刷新）≠ `正式双库运行`（`8703/5173` + D 盘双库）。
2. **Windows 沙箱测试规约**：
   - 每次 `pytest` 必须带独立 `--basetemp ../../_tmp/pytest-<tag>` 并在结束后清理；
   - 遇 FastAPI `TestClient` 在 Windows 沙箱发生 `socketpair` 挂起时，禁止当作业务故障，应拆分纯单元测试在沙箱内跑、HTTP 路由测试在经批准的本地独立进程验证。
3. **每包收口留痕要求**：
   - 每包结束只在 [05-status-and-gaps.md](../05-status-and-gaps.md) 增量记录：包号、通过级别（`通过` / `限定通过` / `阻断`）、改动文件清单、通过测试数、产物/回执路径与下一包前置状态；
   - 严禁把施工过程流水写回本 SOP 或 [07 蓝图](07-qdc-database-and-module-alignment-blueprint.md)。
4. **错版与异常回滚**：
   - 市场库同步错版：调用产品暂停标记 `pause_reason`，保留最后可信 `publication_id`，隔离修复后发布新批次；
   - 应用库切换异常：直接移除或回退 `.env` 中的 `SERENDIPITY_APP_DB` / `SERENDIPITY_MARKET_DB`，因原 `data/serendipity_v2.db` 全程未改动，可在秒级无损退回原状。
