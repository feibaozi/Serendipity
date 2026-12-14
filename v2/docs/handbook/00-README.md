# Serendipity V2 系统设计与接手手册（Handbook）

> **状态**：当前权威基线（静动分离版）  
> **建立与核对日期**：2026-12-09  
> **核对方式**：全仓源码静态审计（`v2/backend/`、`v2/frontend/`、`v2/db/schema.sql`、`scripts/obsidian_market/`、`config/`）+ 既有权威设计/SOP/合同/进度页交叉核验；**未读取 `.env` 密钥、未修改业务代码/数据库、未发起外部请求或模型调用**。  
> **适用边界**：本套文档是面向后续接手开发与架构演进的**单一事实清晰视图**；不替代用户的具体授权审批，也不改写 `v2/docs/audits/` 与 `v2/docs/evidence/` 中的原始审计证据。

---

## 一、为什么建立本套文档体系

早期文档分布在 `v2/docs/` 近 2,000 份 Markdown（含 1,769 份审计与载荷）中，核心痛点在于**长期设计、动态施工进度、历史实验快照和单次验收回执混写于多份超长文件**，导致口径冲突、状态滞后与接手成本极高。

本手册严格执行**“四分离 + 五分级”**原则，杜绝文档再次腐化：

1. **四分离原则**：
   - **长期设计**（系统应如何工作）→ `01`、`02`、`03` 与 `modules/*.md`；
   - **已拍板口径与术语**（不可擅改的底层规则）→ `04-decisions-and-glossary.md`；
   - **动态状态与缺口台账**（实际做到哪、卡在哪、下一步是什么）→ **唯一集中在 `05-status-and-gaps.md`**；
   - **运行拓扑、红线与授权关口**（防踩坑与权限边界）→ `06-operations-and-guardrails.md`。
2. **五级证据标注**（严禁混同）：
   - `设计预期`：文档已定方案，尚未落地代码或仅规划；
   - `代码已实现`：经本次静态源码核实存在完整实现；
   - `隔离已验`：在隔离库/夹具/临时端口有验收回执（不等同于生产启用）；
   - `正式启用`：经用户明确授权并在正式环境/主路径切源或部署生效；
   - `未核实`：本次未运行服务、未查 `.env` 或旧文档未覆盖的状态（严禁猜测）。

---

## 二、文档导航与推荐阅读顺序

### 新会话接手推荐阅读路径（10 分钟快速建立全局）
1. 先读 **[06-operations-and-guardrails.md](06-operations-and-guardrails.md)**（先记红线、多端口拓扑与人工授权关口，防止误操作）；
2. 再读 **[05-status-and-gaps.md](05-status-and-gaps.md)**（一眼看清各模块真实实现度、正式启用范围与当前主线阻点）；
3. 然后读 **[01-project-overview.md](01-project-overview.md)** 与 **[03-end-to-end-flows.md](03-end-to-end-flows.md)**（掌握产品目标、架构分层与 5 条端到端链路断点）；
4. 动工前按需精读 **[02-data-layer-and-apis.md](02-data-layer-and-apis.md)**、**[04-decisions-and-glossary.md](04-decisions-and-glossary.md)** 及对应 **`modules/*.md`**。

### 全套文档总目（26 份）

| 序号 | 文档 | 核心职责 | 更新频率 |
|---|---|---|---|
| 00 | [00-README.md](00-README.md) | 总导航、阅读路径与维护约定 | 仅结构变动时 |
| 01 | [01-project-overview.md](01-project-overview.md) | 项目设计初衷、解决的问题、预期效果、总架构、数据层总览与九大模块全景 | 架构演进时 |
| 02 | [02-data-layer-and-apis.md](02-data-layer-and-apis.md) | 数据层架构（D 盘统一双库 `qdc_market.sqlite` 9 域 + `serendipity_app.sqlite` `81` 核心表/`74` 兼容表 + `quant_lake/` 列式湖）、铺设标准、默认 `286` 活跃 API 清单与异常处理标准 | Schema/合同/接口变更时 |
| 03 | [03-end-to-end-flows.md](03-end-to-end-flows.md) | 5 条跨模块核心端到端业务链路时序/流程图，明确标出当前真实断点 | 链路打通或改道时 |
| 04 | [04-decisions-and-glossary.md](04-decisions-and-glossary.md) | 已拍板架构决议录（ADR-01~ADR-19）与核心术语表（三时间、局部缺失、评分、权限与量化口径） | 新拍板口径时 |
| 05 | [05-status-and-gaps.md](05-status-and-gaps.md) | **唯一动态台账**：全模块实现度矩阵、正式启用边界、真实缺口清单、旧文档冲突修正与优先级建议 | **每次施工后更新** |
| 06 | [06-operations-and-guardrails.md](06-operations-and-guardrails.md) | 三大隔离运行环境与多端口拓扑、环境变量清单、LLM 路由配置、运维脚本、安全红线与人工授权关口 | 环境或权限变化时 |
| 07 | [07-qdc-database-and-module-alignment-blueprint.md](07-qdc-database-and-module-alignment-blueprint.md) | **第一阶段顶层蓝图**：QDC 统一双库 v2 设计、本地实测盘点、各业务模块对齐改造与 Phase 0–4 路线图 | 阶段评审与演进时 |
| 08 | [08-qdc-alignment-construction-sop.md](08-qdc-alignment-construction-sop.md) | **第一阶段施工 SOP（S0–S9 已收口 `v2.0-qdc-unified`）**：精确施工动作、28 表选择性迁移拓扑、权限关口 G1–G5、通过判据与回滚规范 | 归档参考 |
| 09 | [09-slimming-and-debt-repayment-sop.md](09-slimming-and-debt-repayment-sop.md) | **第二阶段施工 SOP（D0–D4 已收口 `v2.1-slim-clean`）**：V1 遗产清除、旧知识库补丁与旧多源下线、前端三大单体拆分、Schema 与后端解耦、测试分级提速 | 归档参考 |
| 10 | [10-frontend-ui-productization-sop.md](10-frontend-ui-productization-sop.md) | **第三阶段施工 SOP（U0–U5 已收口 `v2.2-ui-productized`）**：Tailwind v4 + Motion + TradingView K 线 + Treemap/拖拽分栏 + 产业链光束 + 回测热力日历 + 双主题产品级 UI 翻新 | 归档参考 |
| 11 | [11-product-closure-and-capability-expansion-sop.md](11-product-closure-and-capability-expansion-sop.md) | **第四阶段施工 SOP（P0–P5 已收口 `v2.3-product-closure`）**：单 Agent 方案 A 交互闭环、今日工作台瘦身、图谱工作台翻新、第一代包袱清扫、回测交互图与定期调仓、新闻情报独立化与槽位体检、市场发现 QDC 东财化、全站研究动作总线 | 归档参考 |
| 12 | [12-quant-studio-blueprint-and-feasibility.md](12-quant-studio-blueprint-and-feasibility.md) | **第五阶段顶层蓝图与实证可行性**：独立量化工作坊（`/?view=quant`）全景设计、109-SKU `QDCData` / 宿主 Python / RTX 5060 实证盘点、SQLite+Parquet+DuckDB/Polars 存储选型、4 套扩展契约与 Q1–Q5 路线 | 阶段评审与演进时 |
| 13 | [13-quant-studio-q1-q2-foundation-and-backtest-sop.md](13-quant-studio-q1-q2-foundation-and-backtest-sop.md) | **第五阶段第一程施工 SOP（Q1–Q2 已收口 `v2.4-quant-core` · 包 Q1A–Q2D）**：PIT 数据湖与 4 套契约、5 入口因子注册与未来函数安检门、单因子检验室、多因子合成、声明式策略与双引擎高保真回测、Trial Counter/DSR/Brinson/容量、导航方案 B 与 Tab 1–4 | 归档参考 |
| 14 | [14-quant-studio-q3-optimization-attribution-and-paper-sop.md](14-quant-studio-q3-optimization-attribution-and-paper-sop.md) | **第五阶段第二程施工 SOP（Q3 已收口 `v2.5-quant-pro` · 包 Q3A–Q3E）**：Lite-Barra 协方差与 CVXPY 凸优化、HRP/Black-Litterman 主客观融合、Python 事件驱动策略 SDK、Lite-Barra 8 风格归因与 CPCV/PBO、盘后模拟盘与 Obsidian 纯剪贴板卡片、Tab 5–6 全闭环 | 归档参考 |
| 15 | [15-quant-studio-q4-q5-ai-ml-and-multi-asset-sop.md](15-quant-studio-q4-q5-ai-ml-and-multi-asset-sop.md) | **第五阶段收官施工 SOP（Q4–Q5 已收口 `v2.6-quant-frontier` · 包 Q4A–Q5D）**：Purged+Embargo 金融 ML/SHAP、RTX 5060 CUDA 深度学习与产业链 GAT、GP 挖因子、Multi-Pod、分钟/逐笔聚合微观结构因子、Event Study (CAR) 与 ETF/可转债/股指期货对冲插件 | 归档参考 |
| 16 | [16-quant-studio-evolution-backlog.md](16-quant-studio-evolution-backlog.md) | **量化工作坊后续改良与拓展方向暂存池**：顶部展示量化工作坊当前真实基线现状，下方按添加日期累积记录 AI 副驾、本地 NLP 因子、优化改良等候选方向 | 每次新增/调整想法时 |
| M1 | [modules/01-market-tracking.md](modules/01-market-tracking.md) | 市场跟踪、机会发现与每日简报（含第 29 轮简报日期控件与板块越界根因） | 模块设计/缺口变动时 |
| M2 | [modules/02-domain-and-graph.md](modules/02-domain-and-graph.md) | 领域配置、正向/反向统一创建与全局标准对象/产业链研究图谱 | 模块设计/缺口变动时 |
| M3 | [modules/03-news-and-events.md](modules/03-news-and-events.md) | 新闻采集、时间守卫、多通道筛选、轻导航/按需精读与宏观共享解释 | 模块设计/缺口变动时 |
| M4 | [modules/04-stock-research-backtest.md](modules/04-stock-research-backtest.md) | 个股评价（A2 现状）、研究事件/篮子/T+5/10/20 结算、对象报告与静态篮子回测 | 模块设计/缺口变动时 |
| M5 | [modules/05-research-lab.md](modules/05-research-lab.md) | 单 Agent 量化研究实验室（Docker 隔离与审批计算主链；多 Agent 封存边界） | 模块设计/缺口变动时 |
| M6 | [modules/06-obsidian-knowledge.md](modules/06-obsidian-knowledge.md) | Obsidian 个人知识主库、动态/固定图表、手动剪藏与 Serendipity 受控出口 | 模块设计/缺口变动时 |
| M7 | [modules/07-visual-and-admin.md](modules/07-visual-and-admin.md) | 可视化工作台（3D/2D 图谱与实时流水线）与系统管理/调度编排 | 模块设计/缺口变动时 |
| M8 | [modules/08-cloud-and-runtime.md](modules/08-cloud-and-runtime.md) | 本地多运行环境、脚本工具链与个人云端部署规划（C0–C8） | 环境/部署推进时 |
| M9 | [modules/09-quant-studio.md](modules/09-quant-studio.md) | 独立量化工作坊（`/?view=quant`）：PIT 数据湖、5 入口因子中心、声明式/CVXPY/BL/Python SDK 策略、双引擎回测、Lite-Barra/CPCV 归因与盘后模拟盘 | 模块设计/缺口变动时 |

---

## 三、与既有 `v2/docs/` 文档的权威关系

- **本目录（`v2/docs/handbook/`）**：经 2026-12-09 源码静态审计与文档交叉核验后生成的**当前系统设计、口径与真实状态统一视图**，作为后续研发接手的默认阅读上下文。
- **既有模块入口与施工文档**：
  - 文档治理规范与清册：[document-standards.md](../document-standards.md)、[documentation-inventory.md](../documentation-inventory.md)、[document-management-progress.md](../document-management-progress.md)；
  - QDC 施工 SOP 与最新施工流水：[plans/2026-12-08-qdc-platform-database-construction-sop.md](../plans/2026-12-08-qdc-platform-database-construction-sop.md)、[qdc-platform-database-construction-progress.md](../qdc-platform-database-construction-progress.md)；
  - 单 Agent 审批计算 SOP 与进度：[research-lab/single-agent/approval-compute-sop.md](../research-lab/single-agent/approval-compute-sop.md)、[research-lab/single-agent/approval-compute-progress.md](../research-lab/single-agent/approval-compute-progress.md)；
  - Obsidian 当前操作 SOP：[obsidian-personal-knowledge-current-sop.md](../obsidian-personal-knowledge-current-sop.md)；
  - 原始验收证据与授权原件：`v2/docs/audits/**`、`v2/docs/evidence/**`（永久保留，仅按需定向查阅）。

---

## 四、后续维护约定（防腐化四条）

1. **绝不在设计文档顶部堆叠日期流水**：每次施工完成后，只更新 [05-status-and-gaps.md](05-status-and-gaps.md)（以及对应活跃施工 SOP 的进度页），原始回执留存 `v2/docs/audits/`。
2. **规则变才改设计，接口变才改第 2 篇**：新增/删除 API、修改数据表或契约规则时，同步修订 [02-data-layer-and-apis.md](02-data-layer-and-apis.md) 与对应 `modules/*.md`。
3. **新拍板口径立即入录 ADR**：任何跨模块规则变更（如成交额单位确认、新数据域切源、评分公式调整），在 [04-decisions-and-glossary.md](04-decisions-and-glossary.md) 追加条目并标明替代关系。
4. **未实测严禁标“已通过”**：更新状态时必须明确标注证据等级（代码实现 / 隔离已验 / 正式启用 / 未核实），并注明具体范围（证券/日期/入口）。
