# 模块 02 · 领域配置、全局标准对象与产业链研究图谱

> **前端入口**：`02 产业图谱`（`/?view=domain` · 模式 A 三 Tab：**领域作战图** [默认展示交互式 SVG 思维导图 `ChainGraphView` ↔ QDC 分层热力卡片，节点抽屉内置同行横向对比表 `PeerCompsTable`] / **全局对象百科** / **领域配置与编辑**，100% 兼容旧 URL `?view=domain&section=themes`）；只读图谱浏览见 `/?tool=visual-workbench`  
> **核对日期**：2026-12-25（同步交互式 SVG 产业链思维导图恢复与紧凑折叠/缩放/拖拽/全屏优化、`R2` 节点同行横向对比矩阵及 `<DataAuditBadge />` 工程口径收纳）  
> **动态进度参考**：[../05-status-and-gaps.md](../05-status-and-gaps.md)

---

## 一、模块定位与设计初衷

本模块是 Serendipity V2 的**核心领域知识骨架**，解决“如何把一个投资方向（如 AI 服务器、数据中心基础设施）结构化为既能驱动量化题材/瓶颈分析、又能精准承接新闻事件传导的标准化图谱”。

早期 V1/旧方案中，每个领域各自独立解析新闻，导致同一核心环节（如“高速铜缆”“AI 服务器整机”）跨领域重复调用大模型、定义漂移且无法复用。本模块在 V2 中引入**“领域独立研究视角 + 全局标准对象复用 + 显式节点绑定”**三层分离设计：
- 领域配置决定“用户想研究什么产业链、哪些节点与映射股”；
- 全局标准对象图谱负责“对象的唯一本质身份、版本化母画像、对象专属简卡与对象间有向业务关系”；
- 显式绑定将两者解耦：多个领域节点可共享同一母对象的新闻判断并自动去重，结构分组不强造对象，个股末端严格锚定交易所证券身份。

---

## 二、基本功能详细介绍与预期效果

### 2.1 正向/反向统一领域创建与严格配置闸门
- **核心源码**：`v2/backend/app/domains/{creation,configuration,wizard,securities,catalog,initialization}.py`
- **双路径共用契约**：
  - 正向创建（`origin_type="direct_creation"`）：通过 `POST /api/v2/domains/config/chat`（LLM 向导，复用 `core/llm/prompts/domain_wizard.py`）交互生成草稿；
  - 反向创建（`origin_type="reverse_discovery"`）：承接[模块 01](01-market-tracking.md) 经 `approved` 治理通过的异动候选（`source_candidate_id`）。
- **配置闸门（`validate_domain_draft`）与防护栏**：预览与保存共用同一套强校验——检查 `domain_id`、`history` 三字段、仅允许 `scoring_overrides_v2`（拒旧 `scoring_overrides`）、树形规模（1 根、≥5 一级子链、≥25 总节点、≥15 细分节点、≥15 去重六位代码、A 股细分映射 ≥60%、供给覆盖率 ≥70% 且代理数据必须标 `evidence_status="proxy"`）、唯一主定义（`proposal.definition`）防冲突、以及 `stock_profiles` 全覆盖且与本地证券主数据核对；同时 `wizard.py` 内置 `chain_quality_repair` 自动补齐缺失的 `object_identity` 并自动将无 `proposal` 的海外/非 A 股参考节点规范化为 `structural_group`，`has_business_materials()` 主动拦截 `【资料缺口】` 等占位文本假绿，`domains/initialization.py` 已对齐只读 QDC（`get_domain_qdc_market_coverage`）。
- **异步后处理解耦**：配置原子写盘（`config/domains/*.yaml`、`config/chains/*.json`）后，自动派发异步 `profile="domain_creation"` 构建任务（身份绑定 → 画像提取 → 建边与网络发布；图谱发布通过后自动串接 0-LLM `refresh_domain_snapshots(domain_id, lookback_days=30)` 补齐题材热度与瓶颈快照，实现新建领域一步 9/9 全绿），**保存配置不等于图谱已就绪**。

### 2.2 全局标准对象图谱、母画像、简卡与 Revision 发布
- **核心源码**：`v2/backend/app/object_graph/{models,identity,repository,creation,resolution,service,manual,stock_preparation,company_materials,profiles,building,views,cards,relations,market_drivers,network,workflow}.py`
- **六类标准对象**：`industry_segment`、`product_technology`、`organization`、`commodity`、`financial_asset`、`economic_variable`（规范化身份哈希防重；有限宏观/市场权重节点独立注册在 `market_drivers.py`，禁止混入定向对象图）。
- **完整构建流水**：
  1. **身份解析与显式绑定**（`resolution.py`、`service.py`、`manual.py`）：解析节点本质身份，整域修订时对未变化节点安全复用原绑定并创建新版本；结构组节点标记 `is_structural_group` 保持空绑定；歧义节点进入人工澄清（`GET /identity-review` → `POST /identity-decisions`，含 `confirm_paid_llm=true` 403 门禁与乐观锁保护，支持将误标参考节点一键转为结构参考分组继续发布）。
  2. **个股末端锚定与资料补齐**（`stock_preparation.py`、`company_materials.py`）：按 `6位代码+交易所` 锚定 QDC `instrument_identity` 稳定证券身份（16 线程并行），按需经 CNInfo 受控公开读取补齐主营业务/经营范围资料（8 线程并行）。
  3. **版本化母画像与分面向量索引**（`profiles.py`、`building.py`、`views.py`）：16 线程并行提取带来源/观测时间/有效状态的不可变母画像（支持跨领域增量视角保留），检测冲突，并用本地 embedding 构建分面检索向量。
  4. **对象专属简卡**（`cards.py`，`object_only_card_v3`）：16 线程并行生成并绑定 `(object_id, profile_version, content_hash, contract_version, prompt)` 持久化至 `object_navigation_card_v2`；仅描述对象自身业务与边界，**不含传播推演**。
  5. **对象对业务关系、分治预剪枝、结构化边角色与图谱发布**（`relations.py`、`network.py`、`edge_enrichment.py`）：`propose_relations` 与 `edge_enrichment` 均已升级为 **16 线程并发**（配合 SQLite `timeout=30.0` & `PRAGMA busy_timeout=30000`）；同领域对 100% 放行，跨领域/未绑定对基于 `object_facet_embedding_v2` 归一化分面向量计算 `max_cos < 0.50` 时直接跳过（缺向量保守放行）且绝不写入永久负缓存；`validate_current` 严格限定仅校验已发布快照所属域，防止未发布草稿破坏既有已上线域与 M4 新闻导航；`NetworkEdge` 扩展 `role_type / polarity / lag`，独立补标支持 `mode="heuristic"`（0 LLM）与 `mode="llm"`（`batch_limit <= 500`、强制 `confirm_paid_llm=true` 否则 403），并提供只读 `/diffusion-matrix` 供量化侧直接消费。
- **领域公司业务纯度权重、交互式 SVG 思维导图与节点同行横向对比（`catalog.py`、`editor_service.py`、`chain_heatmap.py`、`ChainGraphView.tsx`、`PeerCompsTable.tsx`）**：产业链节点支持可选 `stock_weights: dict[code6, {tier: 'core'|'partial'|'concept', weight: 0.05..1.0, basis?}]`（缺省默认 `1.0 / core` 向后兼容）；`领域作战图` 默认渲染懒加载 `ChainGraphView.tsx`（横向层级泳道 + DFS 居中树形贝塞尔连线 + 1D 热力色标、超 24 节点默认折叠深层并支持 `+N/−` 逐枝展开、`Ctrl+滚轮` 缩放/适配视野/拖拽平移/一键全屏精读），并可一键切换 `ChainHeatmapPanel` QDC 分层热力卡片；单击节点弹出的 `DomainNodeDetailDrawer` 内嵌「同行横向对比」Tab（调用 `POST /api/v2/stocks/peer-comps` 按 M2 纯度排序展示市值/估值分位/增速/盈利/资金/调研/0-LLM 异常背离及同行中位数，支持勾选 2–4 只股一键拉入 `04 个股验证 → 多股对比`）。

### 2.3 领域题材评分、阶段与产业链机会
- **核心源码**：`v2/backend/app/themes/{service,stages,opportunities,snapshots,configuration,score_history}.py`
- **题材主线动态分（`theme_mainline_dynamic_v3`）**：由**产业链逻辑分**（`theme_industrial_logic_v1`，慢变量 7 因子，默认 0.45）+ **市场验证分**（`theme_market_confirmation_v2`，个股事实分中位数/20日广度/资金流/覆盖质量 4 因子，默认 0.55）组成，**明确不计入新闻数值分**。
- **题材阶段（`theme_stage_rule_v2`）**：严格按同一 `config_hash` 读取历史快照计算 5日/20日动量，映射至 `高潮 / 主线 / 启动 / 分歧 / 退潮 / 观察`（不足 5 日标 `warmup`/`partial`）。
- **产业链机会（`chain_opportunity_rule_v2`）**：5 因子规范化加权（瓶颈强度 0.25、利润传导 0.20、价格弹性 0.15、国产替代空间 0.15、A股映射 0.15）。

---

## 三、当前真实实现程度

| 能力项 | 证据等级 | 真实核实状态与源码依据 |
|---|---|---|
| 领域配置向导、统一创建契约与 QDC 只读覆盖核验 | `代码已实现` + `正式两域已运行` | `domains/` 与 `config/domains/{ai_server,data_center_infrastructure}.yaml` 已落地；`DomainConfigPanel` 已移除旧 Tushare 行情/财务补数按钮，改为只读 `GET /api/v2/domains/{id}/qdc-coverage` 核验；领域页支持一键直达 `/?tool=visual-workbench&domain_id=...` |
| 全局标准对象图谱、母画像、简卡与 Revision 发布 | `代码已实现` + `正式启用（两域 rev=4）` | 正式双库已发布两域联合图 **revision 4**：**90 标准对象、57 活跃绑定、196 条全量结构化角色业务边**（`demand_pull=118 / company_exposure=40 / other=19 / cost_input=18 / substitute=1`、`+1=158 / -1=19 / 0=19`；`ai_server` 25/33、`data_center_infrastructure` 32/33，完整保留历史 `revision 2/3`），前端配备 `AnimatedBeam` 光束传导图、角色色标徽章与研究动作总线 |
| 人工身份澄清工作流（`manual.py`） | `代码已实现` + `隔离已验` | 后端与前端隔离夹具已验收通过；因正式两域 57 绑定均已解决，无正式待审实例 |
| 反向发现候选建正式领域 | `代码已实现` + `隔离已验（P4 东财直出候选）` | 代码与契约就绪，正式库两域仍为主动创建，尚无真实业务异动候选在正式库走完建域闭环 |
| 题材评分 v3 / 阶段 v2 / 产业链机会 v2 | `代码已实现` + `正式双库已验` | 与 `config_hash` 绑定完成，`themes/*?include_fact_scores=true` 已平滑消费 QDC 数据 |

---

## 四、与其他模块的互动边界

- **← 模块 01（市场发现）**：承接 `approved` 反向候选进入统一创建契约；向下游每日简报提供按 `config_hash` 过滤的题材/机会快照。
- **→ 模块 03（新闻与事件分析）**：新闻流水线严格消费已发布的 `matching_network_snapshot_v2`（图 + 母画像 + 简卡 + 分面向量）；消费页通过 `domain_node_binding_v2` 只读投影母对象影响并自动去重。
- **→ 模块 04（个股评价与研究跟踪）**：`domain_node_binding_v2` 决定个股是否具备显式研究上下文（触发 `compute_stock_alpha_score` / `research_fit`）；题材监控页可直接推送研究事件与固定篮子。
- **→ 模块 07（可视化工作台）**：`api/workbench.py` 直接读取发布图谱与领域绑定，渲染全局 3D/2D 网络与各领域产业链分层视图。

---

## 五、与数据层的交互

- **磁盘配置文件**：`config/domains/*.yaml`（当前含 `ai_server.yaml`、`data_center_infrastructure.yaml`、`_template.yaml`）与 `config/chains/*.json`。
- **主库核心表**：`standard_object_v2`、`domain_node_binding_v2`、`object_identity_resolution_v2`、`object_profile_snapshot_v2`、`object_profile_build_v2`、`object_relation_build_v2`、`object_facet_embedding_v2`、`object_navigation_card_v2`、`matching_network_snapshot_v2`、`theme_score_snapshot_v2`、`theme_stage_snapshot_v2`、`chain_opportunity_snapshot_v2`，以及只读锚定 `stock_basic_v2`。
- **LLM 路由依赖**：领域向导与对象建图全节点已接入管理页 **DPAPI 加密统一凭证池（ADR-21）**，支持逐节点选择主/备凭证（402/429 自动切备选）并实时回写 `slot_health`；`RECOMMENDED_NODE_HINTS` 推荐 `L0a_domain_wizard`、`object_identity_resolve_v1` 开启思考模式，`object_profile_extract_v1`、`card`、`object_relation_proposal_v1`、`object_edge_role_classify_v1` 关闭思考以匹配 16 线程高吞吐；`POST /domains/config/chat`、`POST /domains/{id}/initialization`、`POST /object-graph/{identity-decisions,initialize,resolutions,edges/classify-roles}` 均强制 `confirm_paid_llm=true` 否则返回 `HTTP 403`。
- **核心 API**：
  - `/api/v2/domains/*`（**24** 个端点：配置对话/预览/保存/结构化 Diff（含 `weight_changes`）/原始配置读取（含 `stock_weights`）、东财种子股 `GET /eastmoney-seed-stocks`、QDC 产业链实时热力 `GET /{id}/chain-market-heatmap`（含等权与纯度加权指标及 `min_exposure_weight`）、0 LLM 领域快照批量刷新 `POST /{id}/snapshots/refresh` & `POST /snapshots/refresh-all`、QDC 只读覆盖核验 `GET /{id}/qdc-coverage`、初始化检查、概览、题材、产业链机会、分数/阶段历史）；
  - `/api/v2/object-graph/*`（**26** 个端点：全局标准对象百科 `GET /catalog`、对象全景 `GET /objects/{id}/panorama`（邻居透传 `role_type/polarity/lag`）、边角色补标 `POST /edges/classify-roles`、量化扩散邻接矩阵 `GET /diffusion-matrix`、身份审核与决策、对象/画像/简卡/分面/向量/绑定、图谱发布与就绪、只读影响投影）。

---

## 六、当前保留的演进边界

1. **正式库真实反向候选建域实战**：隔离库已跑通 P4 东财板块直出候选，正式库尚未完成从真实板块轮动到新建第三领域图谱的全链实战。
2. **新第三领域从零全自动建图稳定性**：新增第三个正式领域时，需重点观测向导输出质量、歧义节点人工澄清交互与对象对关系增量成本。
3. **跨两域新闻共享消费（已完成单篇真模型闭环）**：2026-12-10 已用单篇真实 `imai_news`（`cls_2552569`）实测跑通跨 `ai_server`（17 对象）与 `data_center_infrastructure`（16 对象）共享去重（`32` 项）与盘后简报引用，后续按需在 `?view=news` 手动勾选重点新闻持续沉淀。
