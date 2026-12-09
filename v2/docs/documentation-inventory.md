# Serendipity 文档基线清册

**基线日期：2026-12-09 · 包 0 只读盘点**

本清册登记维护型入口、权威文档和目录职责，不枚举审计载荷中的每份样本。文档状态和权威判定执行[文档效力规则](document-standards.md)。全仓搜索遇到部分 pytest 临时目录拒绝访问；临时目录、依赖包、缓存、构建产物和业务数据库不纳入项目文档统计，也未尝试绕过权限读取。

## 维护型入口与权威文件

| 主题 | 入口 | 设计/规范 | 当前状态/证据 | 发现的问题或边界 |
|---|---|---|---|---|
| 全仓产品概览 | [`README.md`](../../README.md)、[`README.zh-CN.md`](../../README.zh-CN.md) | [`v2/README.md`](../README.md) | V2 模块状态由各模块进度页维护 | 根中英文 README 的状态日期不同；只作产品/快速启动入口，不作为当前施工状态源。 |
| V2 文档导航 | 本目录 [`README.md`](README.md) | [文档管理 SOP](plans/2026-12-09-v2-document-management-sop.md) | [文档治理进度](document-management-progress.md) | 本包建立本清册；模块权威关系尚待包 1–4 完整核定。 |
| V2 跨业务一体化 | [一体化实施方案](2026-09-22-news-policy-overseas-obsidian-integration-plan.md) | 同左；全站产品功能另见 V2 README | 历史状态引用全局专项状态表 | 文件包含较多带日期快照；实际替代关系需逐章核对，不以文件名日期判当前。 |
| QDC 数据库 | [QDC 入口](qdc-platform/README.md) | [数据设计](2026-12-05-qdc-platform-data-design.md)、[施工 SOP](plans/2026-12-08-qdc-platform-database-construction-sop.md) | [施工进度](qdc-platform-database-construction-progress.md)、[运维说明](qdc-platform-data-operations.md) | SOP 为当前包施工规范；实际验收状态只读进度最新轮次。 |
| 市场跟踪/机会发现 | [模块入口](modules/market-tracking.md) | [QDC 数据设计 §4/§8](2026-12-05-qdc-platform-data-design.md)、[全局对象与市场专项](2026-10-17-global-object-graph-and-text-impact-upgrade.md)、[板块合同](audits/qdc-platform-database/board-contract.md) | **暂无独立模块状态页**；QDC 数据施工和产品判断状态分开读取 | 独立入口已建立；市场、图谱、新闻、对象研究不合并。 |
| 产业链/研究图谱 | [模块入口](modules/industry-graph.md) | [QDC 数据设计](2026-12-05-qdc-platform-data-design.md)、[全局对象图谱专项](2026-10-17-global-object-graph-and-text-impact-upgrade.md)、[扩展验证](2026-10-18-global-graph-expanded-validation-plan-and-results.md) | **暂无单独模块进度页**；状态仍嵌在专项及具体审计 | 与相邻业务共享部分实体，保留独立入口和判断职责。 |
| 新闻/事件分析 | [模块入口](modules/news-events.md) | [QDC 数据设计](2026-12-05-qdc-platform-data-design.md)、[新闻成本专项](2026-10-30-news-text-reading-cost-convergence-plan.md)、[QDC 新闻合同](audits/qdc-platform-database/news-contract.md) | **暂无已核定的唯一模块进度页**；包 4 再核定唯一状态来源 | 专项含多轮历史，不能从旧段落日期推断当前状态。 |
| 对象研究/报告 | [模块入口](modules/object-research.md) | [QDC 数据设计](2026-12-05-qdc-platform-data-design.md)、[报告边界验收](audits/2026-10-29-research-report-boundary/README.md) | **暂无独立对象研究状态页**；实验计算边界另见实验室 SOP | 普通对象报告与实验室受控计算是不同职责。 |
| 单 Agent 实验室 | [实验室 README](research-lab/README.md) | [实验室主方案](research-lab/2026-11-05-agent-research-lab-plan.md)、[审批与计算 SOP](research-lab/single-agent/approval-compute-sop.md) | [审批与计算进度](research-lab/single-agent/approval-compute-progress.md) | 单 Agent 为当前路线；多 Agent 资料位于 history/，仅作历史参考。 |
| Obsidian 知识库 | [模块入口](modules/obsidian-knowledge.md) | [个人知识库设计](2026-11-28-obsidian-personal-knowledge-design.md)、[当前 SOP](obsidian-personal-knowledge-current-sop.md) | 状态以当前 SOP 最新状态和唯一下一步为准 | 候选包、隔离 Vault 和正式采纳必须区分。 |
| 可视化工作台 | [模块入口](modules/visual-workbench.md) | [可视化工作台方案](2026-11-04-visual-research-workbench-plan.md) | **暂无独立当前进度页**；方案内明确的收口只证明列明范围 | 不以旧验收快照代表当前服务运行状态。 |
| 云端/部署 | [模块入口](modules/cloud-deployment.md) | [云端部署计划](2026-11-07-personal-cloud-data-and-deployment-plan.md) | **暂无独立部署状态页**；部署现状未核 | 计划文档不等于已部署。 |
| 实验室运行时实现说明 | `v2/backend/research-runtime/README.md` | 运行时代码和实验室 SOP | 对应实现和测试 | 实现级说明，不能覆盖用户批准边界。 |
| 测试夹具说明 | `v2/backend/tests/fixtures/**/README.md` | 对应夹具 | 测试结果 | 只解释测试输入，不纳入产品规则默认上下文。 |

## 文档目录分类

| 路径 | 发现用途 | 默认阅读规则 |
|---|---|---|
| 仓库根 README | 产品概览、快速启动、主导航 | 入口；状态性段落按对应模块页核实。 |
| `docs/` | 73 篇 Markdown：中英文用户手册、LLM 运维、产品报告、人工验收清单及旧方案 | 按用户/运维/旧方案使用；不能默认视作 V2 当前施工命令。 |
| `v2/README.md` | V2 功能、架构、安装/运行说明 | 产品/工程概览；文首2026-10-26状态不是当前状态源。 |
| `v2/docs/` | 1,953 篇 Markdown（本次枚举）；包含规范、进度、审计、候选和历史 | 以模块入口为默认阅读路径。 |
| `v2/docs/audits/` | 1,769 篇 Markdown；含审计正文，也含剪藏、候选 Vault、样本副本等载荷 | 原件/证据目录；按具体问题定向读取，不批量载入。 |
| `v2/docs/research-lab/history/` | 多 Agent 封存材料及单 Agent 历史阶段记录 | 历史追溯，不作为当前执行指令。 |
| `v2/docs/releases/` | 候选发布包、试运行配置和验收材料 | 候选不等于正式启用。 |
| `v2/docs/plans/` | 当前施工 SOP 与历史/专项方案混放 | 按标题和模块入口判效力；包 1–4 建立状态标识。 |
| `v2/docs/evidence/` | 授权/证据文件 | 原件受保护，不作为普通方案清理对象。 |
| `v2/backend/research-runtime/` | 运行时 README | 开发实现参考。 |
| `v2/backend/tests/fixtures/` | 测试夹具及局部 README/AGENTS | 测试辅助材料。 |

## 扫描边界与可信度

- `v2/docs/` 与仓库根 `docs/` 的 Markdown 枚举分别得到 1,953 和 73 篇；其中 1,769 篇位于 `v2/docs/audits/`。
- 搜索发现部分 pytest 临时目录拒绝访问；它们是运行临时材料，不纳入此清册。依赖目录和构建产物亦不计入项目文档。
- 目录和篇数不能证明内容当前有效。只有入口指定的设计、SOP、进度页和对应验收证据，才构成权威关系。
- 本清册先记录发现事实和待核关系；不代表包 1 的权威映射已通过，也不据此修改任何历史口径。

## 本包保护记录

本次为只读盘点；新建本清册外，未移动、删除、重命名或改写已有文件，未修改代码、配置、数据库、审计载荷或测试夹具。已识别的状态冲突和缺模块入口交由后续包处理。

**包 0 状态：通过（维护型文档范围）。** 全仓主要文档树、入口、各模块设计/SOP/状态证据位置和扫描限制已登记。未逐篇审核 1,953 篇内容；历史审计正文及样本不是本包要逐一释义的对象。
