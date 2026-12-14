# 09 · 代码瘦身与工程债清理施工 SOP（包 D0–D4）

> **状态**：当前有效施工 SOP（继 [08-qdc-alignment-construction-sop.md](08-qdc-alignment-construction-sop.md) 包 S0–S9 与工程稳固基线收口后启用的第二阶段施工规范）  
> **负责范围**：在保持 D 盘统一双库运行稳定、6 大主业务模块 + 单 Agent 实验室 + 可视化工作台 + Obsidian 独立脚本零退化的前提下，系统性清除 V1 根目录遗产、退役旧多源与旧托管知识库补丁器、拆分前端三大单体、精简数据库 Schema 与后端超长单文件，并建立快速分级测试体系（包 D0–D4）。  
> **本文权威定义**：施工顺序、依赖安全边界、必删/必留清单、人工授权关口、每包硬性通过判据与停止条件；**本 SOP 不记录动态进度或“唯一下一步”**，实际执行状态统一增量更新至 [05-status-and-gaps.md](../05-status-and-gaps.md)。  
> **并存关系**：本 SOP 与 [08 施工 SOP](08-qdc-alignment-construction-sop.md)（已完成归档参考）、单 Agent [approval-compute-sop.md](../../research-lab/single-agent/approval-compute-sop.md) 及 Obsidian [obsidian-personal-knowledge-current-sop.md](../../obsidian-personal-knowledge-current-sop.md) 并行有效，任何瘦身动作不得突破上述红线。  
> **最近核对**：2026-12-10（对照 `v2.0-qdc-unified` / `263dad1` 源码定量扫描、AST 跨包依赖闭包追踪与前后端路由引用核查）

---

## 一、目标、现状基线与不可触碰红线

### 1.1 瘦身前定量基线（2026-12-10 实测）

| 维度 | 现状实测值 | 核心债务构成 | D0–D4 预期收敛目标 |
|---|---|---|---|
| **根目录 V1 遗产** | ~37,600 行代码 + 11 个旧 `.log`/`.pid` | `app.py`、`run.py`、`components/`、`pages/`、`utils/`、`db/`、`tests/`、`core/`（96 文件，V2 仅间接依赖其中 14 模块） | 依赖内迁至 `v2/backend/app/shared/` 后，**100% 清除根目录 V1 代码与散落日志** |
| **后端 `v2/backend/app`** | 567 文件 / 185,192 行 | 封存多 Agent 61,851 行（**保留隔离不删**，改懒加载）；旧多源/旧宇宙/旧知识补丁/旧证据 ~53,400 行（183 条旧路由）；旧试点库 ~1,200 行；5 个 >1,900 行巨文件 | 净减 **~120–160 条退役路由** 与 **~25,000+ 行旧债**；核心超长单文件按域拆分 |
| **前端 `v2/frontend/src`** | 135 文件 / 65,060 行 | `styles.css` (23,638 行 / 374 KB)、`api/client.ts` (8,941 行 / 16 死函数)、`main.tsx` (8,289 行 / ~90 `:any` props)、旧维护与旧知识库面板、2 死页面 | 三大单体全部按业务域拆解；主包 `index-*.js` 从 855 KB 压至 **<500 KB**；消灭 `DataSourcesPanel` `:any` 透传 |
| **数据库 Schema** | [v2/db/schema.sql](../../../db/schema.sql) 3,220 行 / 137 表 | 正式精简库仅用 **34 张活跃表**（28 白名单 + 6 运行/新闻表），其余 ~103 张每次 `init_db()` 空建 | 拆为 `schema_app_core.sql`（34 活跃表）+ `schema_legacy_compat.sql`（按需兼容） |
| **后端测试集** | 1,058 文件 / 163,633 行 | 核心 QDC/平台测试 34 文件被淹没在大量已退役旧多源、旧补丁与封存多 Agent 测试中 | 分层为 `core`（**<30 秒**快跑回归）/ `sealed_multi_agent` / `legacy` |

### 1.2 绝对不可触碰资产清单（全包红线）

| 资产路径 / 范畴 | 保护规则 |
|---|---|
| `D:\数据\QDCData` | 全程只读，严禁写入、重命名或生成临时文件 |
| `D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite` 及 `backups\` | 瘦身阶段**严禁写入测试脏数据或执行破坏性 DDL**；所有测试一律指向 `_tmp/debt-<包号>/` 隔离副本 |
| `data/serendipity_v2.db`（~40.1 GB） | 原参考档案，全程只读零改动 |
| `D:\个人知识库`（含 `private`）及 `scripts/obsidian_market/`、`启动知识库图表.cmd` | 独立 Obsidian 主库与动态图表工具链，**100% 原样保留不动** |
| `.env` | **严禁读取、打印或修改 `.env` 密钥**；仅允许同步更新 `.env.example` 注释 |
| 封存多 Agent 源码（`v2/backend/app/research_lab/` 182 文件、`v2/backend/app/api/research_*` 27 文件、前端封存页） | 严格遵守 [ADR-15](../04-decisions-and-glossary.md)：**零删除、保持打包隔离**；仅在 `main.py` 改为条件内懒加载以消除默认启动开销 |
| `v2/docs/audits/**`、`v2/docs/evidence/**`、`config/**`、`start_serendipity.cmd`、`start_research_lab.ps1` | 原始历史证据、配置文件与启动脚本保持完整，不误删 |
| Git 黄金基线标签 `v2.0-qdc-unified` | 永久只读回滚锚点，严禁 `git push --force` 或重写历史 |

### 1.3 全包共用铁律（不可违背）
1. **先内迁验证零依赖，再删任何文件**：删除 V1 或旧模块前，必须执行全仓静态 AST/正则引用检查，确认 `v2/backend/app`、`v2/scripts`、`scripts/obsidian_market` 与活跃测试集对该路径的残余引用为 **`0`**。
2. **绝不“连锅端”误伤共享底层**：清理 `knowledge/`、`evidence/`、`market_universe/`、`data_sources/`、`data_history/` 时，严格按每包「必留清单」保留或抽离共享底层工具，严禁盲目整目录删除。
3. **不回退、不削弱既有核心功能**：6 大主业务模块（今日简报/市场发现/领域图谱/个股评价 v3/研究结算与回测/新闻轻导航与投影）、单 Agent 实验室（`/?tool=research-lab`）、可视化工作台（`/?tool=visual-workbench`）、管理页 QDC 9 域水位与「今日盘后一键更新（`qdc_eod_update`）」功能 100% 完整无损。
4. **零外部付费调用、零自动后台调度**：瘦身全过程不发起付费 LLM 调用（`llm_calls=0`），不开启 `scheduler_runtime_v2.enabled`。
5. **一包一分支/一提交，原子可回滚**：每包收口前必须跑通对应回归单测与 `npm run build`（如涉前端），清理 `_tmp/debt-<包号>/`，再形成单笔干净 Git 提交。
6. **严禁静态文档写流水**：每包完成情况只记录在 [05-status-and-gaps.md](../05-status-and-gaps.md)（接口/Schema 变更同步更新 [02-data-layer-and-apis.md](../02-data-layer-and-apis.md)），绝不往本 SOP 追加进度日记。

---

## 二、前置基线与人工授权关口

### 2.1 前置已就绪基线
- 本地 Git 黄金基线 `v2.0-qdc-unified`（`1c36291`）及后续工程稳固提交（`ea7670c`、`263dad1`）均已落库且工作区干净；
- 用户已就两项关键策略给出原则方向：① 清除根目录 V1 过渡期文件，但严保不波及 V2 依赖；② 核实旧面板替代关系后按必删/必留清单精确清理。

### 2.2 人工授权关口（触及以下不可逆或大面删除动作前，若未在当次会话获批则必须暂停确认）

| 关口 | 涉及包 | 需用户明确确认的边界 | 禁止的越权行为 |
|---|---|---|---|
| **SD1 · 根目录 V1 物理删除放行** | D0 | 在确认 14 模块传递依赖已完整内迁且零残余引用后，执行根目录 V1 目录/文件删除（已获原则批准，执行前输出零引用审计清单） | 未完成传递依赖内迁与零引用检查就直接 `rm` 根目录 `core/`、`utils/`、`db/` |
| **SD2 · 旧知识库补丁器、旧多源面板与旧试点库物理下线** | D1 | 批准物理删除 `v2/backend/app/knowledge/`、旧补丁路由、前端「知识维护」6 子面板、管理页「历史维护折叠区」及 `platform_data/` 7 个旧试点文件 | 未获确认擅自删掉 `StandardEvidencePanel`、`OverseasFactsPanel` 或 `api/text_research.py` 中仍在用的非补丁问答路由 |
| **SD3 · 历史兼容 Schema 与死测试清理** | D3、D4 | 批准将 `schema.sql` 拆分为核心/兼容两份并清理指向已物理删除旧模块的失效测试文件 | 静默删除仍在保护活跃业务逻辑的回归测试，或删除封存多 Agent 测试文件 |

---

## 三、分包施工细则（包 D0 – 包 D4）

> **执行顺序铁律**：必须严格按 **D0 → D1 → D2 → D3 → D4** 顺序推进；前一包未通过硬判据且未完成 Git 提交，不得进入下一包。

---

### 包 D0 · 斩断 V1 跨目录依赖、清除根目录 V1 遗产、多 Agent 真正懒加载与坏味道修复

**目标**：彻底告别根目录 V1 过渡代码，消除 `v2/backend` 对根目录 `core/`、`utils/`、`db/` 的一切耦合，并修复 3 类高确定性工程坏味道。

**核心安全清单 —— 2026-12-10 实测 V2 对根目录的完整 14 模块传递依赖闭包**：
- **V2 直接导入（8 模块）**：
  1. `core.graph.standards`
  2. `core.llm.ark_messages`
  3. `core.llm.key_pool`
  4. `core.llm.llm_gateway`
  5. `core.llm.observation`
  6. `core.llm.prompts.domain_wizard`
  7. `core.llm.task_router`
  8. `core.stock.stock_resolver`
- **上述 8 模块内部传递依赖（6 模块）**：
  9. `core.domain.domain_loader`
  10. `core.llm.cache_control`
  11. `core.llm.compat_checker`
  12. `core.llm.cost_tracker`
  13. `db.connection`
  14. `utils.logger`
- **测试额外引用（1 模块，按需核实内迁或随 V1 测试一并清理）**：`core.domain.domain_creation_gate`。

**两段式具体动作（严禁跳过阶段 A 直接进入阶段 B）**：
1. **阶段 A · 依赖内迁与零残余验证**：
   - 在 `v2/backend/app/shared/` 下建立清晰子包（`shared/llm/`、`shared/graph/`、`shared/stock/`、`shared/domain/`、`shared/logger.py`），将上述 14 个模块（去除其中不再使用的 V1 死分支，如旧 `db.connection` 优先改为复用 `app.db.connection` 或最小独立封装）完整内迁；
   - 更新 `v2/backend/app/` 与活跃 `v2/backend/tests/` 中所有 `from core...` / `import core...` / `from utils...` / `from db...` 引用为 `app.shared...`；
   - 检查 `v2/backend/app/db/connection.py` 与 `pytest.ini` / `conftest.py` 中对仓库根目录 `sys.path` 的依赖（确保 `config/llm_routing.yaml` 仍通过 `get_project_root()` 正确寻址）；
   - **硬闸门脚本校验**：运行全仓 AST/正则扫描，确认 `v2/backend/app`、`v2/scripts`、`scripts/obsidian_market` 中对根目录 `core.` / `utils.` / `db.` / `components.` / `pages.` 的导入数严格为 **`0`**；
   - 跑通核心后端回归（S0–S9 + `test_qdc_eod_update.py` + `test_news_model_transport.py` + `test_deepseek_screening.py` + `test_workflow_route_catalog.py`）。
2. **阶段 B · 清除根目录 V1 遗产（需 SD1 零引用放行）**：
   - 物理删除根目录 V1 文件与目录：`app.py`、`run.py`、`components/`、`pages/`、`utils/`、`db/`、`frontend/`（空目录）、`notebooks/`（空目录）、`tests/`（根目录 V1 测试）、`core/`；
   - 物理删除根目录散落的 11 个旧运行日志/PID 文件（`.streamlit_run.log`、`streamlit_8501.*`、`streamlit_8503.*`、`v2-backend-8703-current.*`、`v2_api_8703_restart.*`）；
   - 审阅根 `scripts/` 下早期一次性 V1 脚本（如 `backfill_theme_hot_score.py`、`backfill_stock_five_dim.py`、`run_backtest.py` 等），确认零 V2 引用后清理，**严禁触碰 `scripts/obsidian_market/`**。
3. **阶段 C · 封存多 Agent 真正懒加载与 3 类小债修复**：
   - 修改 [v2/backend/app/main.py](../../../backend/app/main.py)：将第 25–30 行的 6 个封存多 Agent 导入（`research_lab_router`、`research_team_inbox_router`、`research_team_alignment_router`、`research_result_dialogue_router`、`team_worker_lifespan`、`local_reviewer_lifespan`）移入 `if enable_sealed_multi_agent:` 内部，确保默认启动时**既不挂载路由/线程，也不加载任何封存多 Agent 模块**（设 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=1` 时仍 100% 原样恢复）；
   - 修复全部 7 文件 8 处 `datetime.utcnow()` → `datetime.now(timezone.utc)`，消除 Python 3.13 弃用告警；
   - 改进 [deepseek_screening.py](../../../backend/app/news_policy/deepseek_screening.py) `DeepSeekScreeningClient.post`：当某槽位返回 `402` 且池内仍有未禁用健康槽位时，禁用该 402 槽位并立即在同一请求内改用剩余健康槽位重试（补单测覆盖；仅当全部槽位耗尽才抛 `ModelTransportError`，且不破坏 `test_news_model_transport.py` 既有契约）；
   - 清理 [explainable.py](../../../backend/app/scoring/explainable.py) 中已退役的 `stock_alpha_rule_v1` 残留（确认无活跃调用后）。

**禁止事项**：禁止删除 `config/`、`scripts/obsidian_market/`、`start_*.cmd/.ps1`、`启动知识库图表.cmd`、`README*.md`；禁止删除任何封存多 Agent 源码；禁止修改 `.env`。

**通过判据**：
- 全仓 AST 扫描确认 `v2/backend/app`、`v2/scripts`、`scripts/obsidian_market` 对根目录 V1 包引用数 = **`0`**；
- 新单测证明默认 `create_app()` 后 `sys.modules` 中不含 `app.api.research_team_worker` 与 `app.research_lab.team_dispatch`，设 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=1` 时完整恢复；
- `DeepSeekScreeningClient` 槽位 402 自动切换健康槽位单测通过；
- S0–S9 + `qdc_eod_update` + `news_model_transport` + `deepseek_screening` 全套离线回归 **100% 通过**，且零 `datetime.utcnow()` 告警；
- 单笔干净 Git 提交完成。

**停止条件**：发现任意 V2 活跃模块或 `scripts/obsidian_market/` 存在未列入 14 模块闭包的隐性根目录引用（如相对路径读 `db/` 或 `core/`），立即停止核查并补全内迁后再删除。

---

### 包 D1 · 后端退役路由、旧知识库补丁器、旧多源维护与 QDC 旧试点库清理

**目标**：清除已被 QDC 统一双库与独立 Obsidian 脚本 100% 替代的旧业务代码、退役 API 路由与前端空扫面板，同时精确保留所有仍在被活跃模块消费的底层工具。

**精确「必删 vs 必留」边界表**：

| 域 | 必删 / 退役清单（需 SD2 批准） | 必留清单（严禁误删） |
|---|---|---|
| **旧知识库补丁器与旧证据文本路由** | • 后端 `v2/backend/app/knowledge/`（旧托管 Vault 补丁/回滚/巡检 18 文件）；<br>• `api/evidence.py` 中 ~35 条旧托管补丁/导出/回滚及已退役旧文本评分路由；<br>• `api/text_research.py` 中 3 条 `navigation_patch` 路由；<br>• 前端 `EvidenceWorkspace.tsx` 的第 3 页签「知识维护」及 6 个旧面板组件（`ObsidianSourcePreviewPanel`、`ObsidianImpactSummaryPanel`、`EvidenceAffectedPagesPanel`、`EvidenceVaultLintPanel`、`EvidenceKnowledgePatchPanel`、`EvidenceGraphPanel`）；<br>• 清理全仓 41 处无用 `v0` 标识（不破坏迁移表数据兼容）。 | • 前端 `EvidenceWorkspace.tsx` 前两个活跃页签：**「文本影响（`StandardEvidencePanel`）」**与**「处理记录（`StandardProcessingRecords`）」**；<br>• `api/evidence.py` 中仍有活跃调用的最小只读接口（逐条核对前端引用后保留）；<br>• `app/evidence/eligibility.py`（时间守卫）与 `app/evidence/repository.py` 中被 `domains`/`market`/`news_policy`/`scores` 引用的快照存证函数；<br>• `scripts/obsidian_market/` 全套独立脚本。 |
| **管理页旧多源补数与旧宇宙扫描** | • 前端 `DataSourcesPanel.tsx` 中「历史维护折叠区」（`DailyUniverseUpdatePanel`、`DatahubcoNewsImportPanel`）以及空扫旧 0 行表的旧页面（`HistoryQualityPanel` 3,378 行、`DataGapLedgerPanel` 810 行、`HistoryStateBackfillPanel`、`MarketContextSourceProbePanel`、`MarketContextSourceBaselinePanel`、`SourceCapabilityMatrixPanel`）；<br>• 管理页左侧导航精简，下线 `quality` / `ledger` / `governance` 中纯面向旧库多源巡检的死入口；<br>• `api/data_history.py`（68 路由）与 `api/market_universe.py`（72 路由）中已无前端调用且被 QDC 取代的旧 AkShare/Baostock/旧宇宙补数路由；<br>• `data_sources/{probes,audit,jobs,capabilities}.py` 等旧多源体检采集代码（逐条核对无活跃调用后清理）。 | • 管理页活跃入口：**「运行与闭环（`QdcWatermarkPanel` 含 `qdc_eod_update`）」「任务路由（`ResearchRoutesPanel`）」「证据与文本（仅保留文本影响+处理记录）」「数据浏览（`DataBrowserPanel`）」「全市场板块（`FullMarketSectorPanel`）」「口径对照（`SectorTaxonomyCrosswalkPanel`）」「海外事实（`OverseasFactsPanel`）」**；<br>• 后端共享底层：`market_universe/sector_source_contract.py`、`market_universe/scope.py`、`data_sources/router.py` 中的 `normalize_stock_code`（可下沉至 `shared/`）、`data_history/overseas_facts.py`、`data_history/news_incremental.py`、`data_history/market_breadth.py`、`scoring/market_environment.py`。 |
| **QDC 旧试点库双轨壳** | • `platform_data/` 下已被 `qdc_market.sqlite` 取代的旧试点模块：`daily_store.py`、`daily_import.py`、`daily_update.py`、`daily_products.py`（先将仍在用的 `_market_identity` / `_read_partition` 两个小工具函数抽入 `market_store.py` 或 `shared/`）、`daily_reader.py`、`daily_snapshot.py`、`board_import.py`、`financial_import.py`、`reference_import.py`、`valuation_import.py`、`main_order_flow.py`（逐一核实 `sync_engine.py` / `news_import.py` 无依赖后再删）；<br>• 移除 `connection.py` 与 `board_runtime.py` 中 `SERENDIPITY_DAILY_FACTS_DB` / `SERENDIPITY_BOARD_FACTS_DB` 旧双轨回退分支，统一单轨走 `SERENDIPITY_MARKET_DB`。 | • QDC 统一双库核心件：`market_store.py`、`sync_engine.py`、`query_facade.py`、`eod_update.py`、`news_import.py`、`board_reader.py`（仅留 `QdcMarketBoardReader`）、`board_runtime.py`；<br>• D 盘既有 `*-pilot.sqlite` 文件本身**不删除**（只删代码里的旧双轨路由）。 |

**具体动作**：
1. 执行前先跑一次**全前端 API 路径引用对照脚本**，列出所有被前端实际请求的 `/api/v2/*` 路径，作为「不可误删路由白名单」；
2. 按上表分 3 小步依次拆除：**① 旧知识库补丁器与旧证据路由 → ② QDC 旧试点库双轨壳 → ③ 旧多源补数与旧宇宙扫描面板/路由**，每小步单独跑通核心单测 + `npm run build`；
3. 同步更新 [02-data-layer-and-apis.md](../02-data-layer-and-apis.md) 中的有效路由清单与数据层模块清单。

**禁止事项**：严禁未经调用链核查直接删除仍有活跃前端引用的路由；严禁删改 `scripts/obsidian_market/` 或 D 盘任何 `.sqlite` 文件；严禁在未抽离 `_read_partition` / `_market_identity` 前删除 `daily_import.py` / `daily_products.py`。

**通过判据**：
- `v2/backend` 启动正常，OpenAPI 路由总数显著下降，且所有保留路由均无死导入/运行时异常；
- 核心后端回归（S0–S9 活跃集 + `qdc_eod_update`）100% 通过；
- 前端 `tsc -b && vite build` 零错误通过，管理页剩余 7 个活跃导航页签均无 404/白屏/控制台报错；
- 单笔干净 Git 提交完成。

**停止条件**：发现任一待删模块仍被 6 大活跃业务模块或单 Agent 实验室隐性调用时，立即停止，将该小函数抽离至 `app/shared/` 后再继续删除。

---

### 包 D2 · 前端三大单体拆分与打包瘦身（`client.ts` / `main.tsx` / `styles.css`）

**目标**：彻底解决前端“改一行 UI 要翻八千行文件”的维护痛点，把前端 62.8% 的单体集中度打散为清晰、强类型、按域组织的现代模块结构。

**具体动作**：
1. **死代码与死文件清理**：
   - 删除 2 个已核实无人引用的孤立页面组件：`v2/frontend/src/pages/ResearchDataCatalogue.tsx`、`v2/frontend/src/pages/ResearchDialogue.tsx`（先核实是否属于封存多 Agent——若属封存多 Agent 路由依赖则保留隔离，仅删确认非封存且零引用的死文件）；
   - 删除 [api/client.ts](../../../frontend/src/api/client.ts) 中 16 个已核实的死导出函数及包 D1 下线路由对应的全部客户端函数与冗余类型。
2. **按业务域拆分 `api/client.ts`（8,941 行 → 多域模块）**：
   - 拆分为：`api/http.ts`（基础请求与 `ApiResponse`）、`api/qdc.ts`（水位/同步/盘后一键更新）、`api/market.ts`（大盘/宽度/环境/板块/异动/简报）、`api/domains.ts`（领域/题材/图谱）、`api/stocks.ts`（个股 v3 评价/信号）、`api/research.ts`（研究事件/结算/对比/报告）、`api/backtests.ts`（静态回测/基准/归因）、`api/news.ts`（新闻轻导航/工作台/路由）、`api/admin.ts`（海外事实/数据浏览/调度）；
   - 原 `api/client.ts` 收敛为干净的 `export * from './...'` 统一出口（<50 行），保证全站导入零破坏。
3. **拆分 `main.tsx`（8,289 行 → 顶层视图组件 + 精简壳）**：
   - 沿用包 S7 已验证的 `features/` 拆法，将 5 个顶层业务视图从 `main.tsx` 抽出为独立模块：
     - `features/workspace/DailyBriefView.tsx`
     - `features/discovery/MarketDiscoveryView.tsx`
     - `features/domains/DomainResearchView.tsx`
     - `features/research/StockResearchView.tsx`
     - `features/backtests/BacktestView.tsx`
   - 配合包 D1 管理页瘦身，把 `DataSourcesPanel.tsx` 的 ~90 个 `: any` props 收敛为 **<15 个强类型 props**；
   - `main.tsx` 收敛为轻量应用外壳 + 顶层导航 + 路由分发（目标 **<600 行**）。
4. **拆分与瘦身 `styles.css`（23,638 行 / 374 KB）与打包体积优化**：
   - 剔除包 D1 已下线旧知识库补丁/旧多源巡检面板对应的孤立 CSS 规则；
   - 将 `styles.css` 拆分为 `styles/tokens.css`（主题变量与基础排版）、`styles/layout.css`、`styles/workspace.css`、`styles/admin.css`、`styles/backtest.css` 等模块按需引入；
   - 在 `vite.config.ts` 配置合理的 `manualChunks`（分离 `react` / `lucide-react` / `echarts`），将主包 `index-*.js` 从 855 KB 压降至 **<500 KB**（消除 Vite 大 chunk 告警，3D 图谱 `GraphCanvas` 维持独立懒加载）。

**禁止事项**：不得改动任何现有 URL 查询参数协议（`?view=admin`、`?tool=visual-workbench`、`?tool=research-lab` 等）；不得破坏已有 DOM 交互与日期控件防回弹逻辑；不得改动封存多 Agent 前端文件（除非核实为非封存死文件）。

**通过判据**：
- `v2/frontend` 执行 `tsc -b && vite build` 零报错；
- `main.tsx` 降至 `<800` 行、`client.ts` 降至 `<100` 行、主包 `index-*.js` `<500 KB`、`styles.css` 总 CSS 体积显著下降；
- 隔离浏览器复验全站 6 主导航 + `/?tool=visual-workbench` + `/?tool=research-lab` + `/?view=admin` 全部渲染正常、样式无错位、0 控制台错误、0 5xx；
- 单笔干净 Git 提交完成。

**停止条件**：任意页面出现样式塌陷、状态丢同步、刷新错版或 TypeScript 严格检查不通过时，停止排查直至修复。

---

### 包 D3 · 数据库 Schema 分离与后端超长单文件解耦

**目标**：让 `serendipity_app.sqlite` 的建表逻辑干净透明（告别 103 张僵尸空表），并将后端 3 个最重的超长单文件按职责拆包，降低后续新增业务能力时的改代码阻力。

**具体动作**：
1. **Schema 拆分（需 SD3 批准）**：
   - 将 [v2/db/schema.sql](../../../db/schema.sql)（3,220 行 / 137 表）拆分为：
     - `v2/db/schema_app_core.sql`：仅包含当前精简应用库实际启用的 **34 张核心表**（28 白名单表 + 调度/研究事件/静态回测/QDC 新闻/动态路由等真实活跃表，精确对照当前 D 盘 `serendipity_app.sqlite` 与所有活跃模块 DDL）；
     - `v2/db/schema_legacy_compat.sql`：存放历史旧多源/旧评分/旧知识变更集/封存多 Agent 表定义，仅在显式开启 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=1` 或历史兼容测试夹具中按需加载；
   - 更新 `v2/backend/app/db/connection.py:init_db()`：默认加载 `schema_app_core.sql`（若开启封存多 Agent 则追加加载其表）；对既有 D 盘 `serendipity_app.sqlite` **严禁执行 `DROP TABLE`**，保证 100% 向前兼容。
2. **拆分 `scheduler/runs.py`（3,664 行）**：
   - 抽离干净的 `scheduler/qdc_runs.py`（承载 `qdc_platform_sync`、`qdc_eod_update` 及公共 `pipeline_run_v2` 生命周期读写）；
   - 将历史 21 阶段旧多源任务处理函数归拢至 `scheduler/legacy_tasks.py`，`runs.py` 保留对外兼容导出接口，外部调用零改动。
3. **按域拆分 `platform_data/sync_engine.py`（2,176 行）与 `query_facade.py`（2,036 行）**：
   - `platform_data/sync/` 按 9 域拆为：`common.py`（双核指纹/事务/发布元数据）、`identity_and_ref.py`、`prices_and_limits.py`、`boards_and_industry.py`、`valuation_and_financial.py`、`overseas_macro.py`、`runner.py`；原 `sync_engine.py` 保留完整重导出入口；
   - `platform_data/queries/` 按消费域拆为：`watermarks.py`、`market_cross_section.py`、`stock_series.py`、`boards.py`、`financial_and_overseas.py`；原 `query_facade.py` 保留完整重导出入口。

**禁止事项**：严禁对 D 盘正式 `serendipity_app.sqlite` 或 `qdc_market.sqlite` 做任何 `DROP TABLE` 或结构破坏操作；严禁改变 `sync_engine` / `query_facade` 既有公开函数签名与返回口径。

**通过判据**：
- 指向 `_tmp/debt-d3/fresh_app.sqlite` 执行 `init_db()`：建表数精确收敛至核心表集合（无旧多源僵尸表），且全站 6 主模块 + `qdc_eod_update` + 单 Agent 实验室全部读写正常；
- 指向 D 盘 `serendipity_app.sqlite` 隔离副本执行 `init_db()`：既有 28 白名单表行数与 SHA-256 100% 零变化，`PRAGMA integrity_check = ok`、`foreign_key_check = []`；
- 全套 QDC 同步、只读门面、盘后一键更新与 S0–S9 核心单测 100% 通过；
- 单笔干净 Git 提交完成。

**停止条件**：新空库 `init_db()` 后任一活跃业务路由报 `no such table`，或 D 盘副本迁移校验出现任何偏差，立即停止补齐对应核心表定义。

---

### 包 D4 · 测试体系分级提速与瘦身收口总对账

**目标**：把 1,058 个混杂的后端测试整理为“30 秒快跑核心回归 + 封存/兼容清晰隔离”的可持续工程防线，并完成正式双库环境端到端总复验与里程碑打标。

**具体动作**：
1. **测试体系分层与死测清理（需 SD3 批准）**：
   - 清理仅针对包 D0/D1 已物理删除的旧 V1 工具、旧知识库补丁器、旧多源探针与旧试点库的失效测试文件；
   - 在 `pytest.ini` 注册显式标记（`core`、`sealed_multi_agent`、`legacy`），或将测试按目录分层为：
     - `v2/backend/tests/core/`（QDC 双库 + 6 大活跃模块 + 单 Agent 实验室 + `qdc_eod_update` + `main.py` 懒加载安全线）；
     - `v2/backend/tests/sealed_multi_agent/`（封存多 Agent 专属测试，默认 `addopts` 排除，显式 `-m sealed_multi_agent` 可独立运行）；
     - `v2/backend/tests/legacy/`（其余兼容回归测试）；
   - 验证日常开发执行 `pytest -m core`（或 `pytest tests/core`）在 **30 秒内**完成全绿回归。
2. **全站实盘/隔离总复验**：
   - 在重启后的正式 `8703/5173`（或隔离双库镜像）完成全站 8 界面只读复核 + 管理页点击 1 次「今日盘后一键更新（`qdc_eod_update`，0 LLM）」实盘验证；
   - 核验原 `data/serendipity_v2.db`、D 盘 `qdc_market.sqlite` / `serendipity_app.sqlite` 完整性与 `D:\个人知识库` 零越界；
   - 核验 `v2/docs/handbook/` 全套内链 0 失效。
3. **收口落账与打标**：
   - 清理全部 `_tmp/debt-*` 临时目录；
   - 同步更新 [02-data-layer-and-apis.md](../02-data-layer-and-apis.md) 与 [05-status-and-gaps.md](../05-status-and-gaps.md)（补充瘦身前后定量对比表与最终验证结果）；
   - 在 `main` 分支创建新里程碑标签 **`v2.1-slim-clean`**。

**禁止事项**：严禁删除任何封存多 Agent 测试文件（仅做目录/标记归类隔离）；严禁未经复验就打 `v2.1-slim-clean` 标签。

**通过判据**：
- `tests/core` 快速回归全绿通过且耗时 `<30s`；
- 开启 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=1` 时封存多 Agent 路由恢复正常；
- 前端 `tsc -b && vite build` 零报错，全站 8 界面 + `qdc_eod_update` 实盘目视验证通过；
- `v2/docs/handbook/` 全内链 0 失效，工作区 `git status` 干净，标签 `v2.1-slim-clean` 已创建。

**停止条件**：任一核心业务页面出现回归异常或核心回归集有未解释失败时，禁止打标收口。

---

## 四、通用测试、留证与回滚规范

1. **四级证据严格分记（严禁混算）**：
   - `静态零引用检查` ≠ `离线单测` ≠ `前端构建` ≠ `浏览器实盘复验`。
2. **Windows 沙箱测试规约**：
   - 每次 `pytest` 必须带独立 `--basetemp ../../_tmp/debt-pytest-<包号>` 并在收包前删除；
   - 遇 FastAPI `TestClient` 在 Windows 沙箱发生 `socketpair` 挂起时，拆分纯单测在沙箱内跑，HTTP 路由端到端验证在独立本地进程完成。
3. **每包 Git 与回滚纪律**：
   - 每完成一包立即创建单笔语义化提交（如 `refactor(debt-d0): ...`、`refactor(debt-d1): ...`）；
   - 若某包在集成复验中暴露不可预期问题，直接执行 `git revert <commit>` 退回该包，或紧急退回 `v2.0-qdc-unified` 黄金基线，确保主线始终可运行。
4. **文档防腐化**：
   - 施工过程中的逐包进度、删减行数、测试通过数与回执摘要，**一律写入 [05-status-and-gaps.md](../05-status-and-gaps.md)**；本 SOP 仅在分包范围或硬判据变更时修订。
