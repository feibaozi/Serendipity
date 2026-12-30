# Serendipity V2 系统设计与接手手册（Handbook）

> **状态**：当前权威基线（静动分离版）  
> **建立与核对日期**：2026-12-09 建立 · **2026-12-30 同步至 `v3.0-serendipity-os` 及盘面总控 M1-P1~P4 / 全站导航历史与保活 `N0–N4` / QDC 深度玻璃箱与外部参考 `E0–E7` + `EG1` / 前端空间排版 `L0–L6` / 研究所级终端 `R1–R6` / 通用多标的对比 `C1–C6` / 专业金融图表体系 `V1–V8` / 多日连续分时与分时多标的叠加 `M1–M4` / 量化工作坊全栈增强 `QU1–QU4` · `QD1–QD4` · `QR1–QR6` · `QF1–QF6` · `AE1–AE5` · `QH1–QH4` / 全站看盘自由度升级与多标的 K 线对比体系 `CK1–CK5` / 全站界面减负与 `04 个股验证 · 投资检验` 升级 `UD1–UD2` · `SV1–SV3` 基线**  
> **核对方式**：全仓源码静态审计（`v2/backend/`、`v2/frontend/`、`v2/db/schema_app_core.sql`、`scripts/obsidian_market/`、`config/`）+ 既有权威设计/SOP/合同/进度页交叉核验；**未读取 `.env` 密钥、未修改业务代码/数据库、未发起外部请求或模型调用**。  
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
3. 然后读 **[01-project-overview.md](01-project-overview.md)** 与 **[03-end-to-end-flows.md](03-end-to-end-flows.md)**（掌握产品目标、架构分层与 6 条端到端链路断点）；
4. 动工前按需精读 **[02-data-layer-and-apis.md](02-data-layer-and-apis.md)**、**[04-decisions-and-glossary.md](04-decisions-and-glossary.md)** 及对应 **`modules/*.md`**。

### 全套文档结构（四区清晰分层 · 37 份）

#### 1. 核心活文档（`handbook/` 根目录 · 永远只保留 `00–06`）

| 序号 | 文档 | 核心职责 | 更新频率 |
|---|---|---|---|
| 00 | [00-README.md](00-README.md) | 总导航、阅读路径与维护约定 | 仅结构变动时 |
| 01 | [01-project-overview.md](01-project-overview.md) | 项目设计初衷、解决的问题、预期效果、总架构、数据层总览与九大模块全景 | 架构演进时 |
| 02 | [02-data-layer-and-apis.md](02-data-layer-and-apis.md) | 数据层架构（D 盘统一双库 `qdc_market.sqlite` 9 域 + `serendipity_app.sqlite` `89` 核心表/`74` 兼容表 + `market_cockpit.sqlite` `6` 表 + `quant_lake/` 10 年 `2017–2026` PIT 列式湖/ETF 被动流/微观结构/`regime_archive_user.json`）、铺设标准、默认 `397` 活跃 API 清单与异常处理标准 | Schema/合同/接口变更时 |
| 03 | [03-end-to-end-flows.md](03-end-to-end-flows.md) | 7 条跨模块核心端到端业务链路时序/流程图（含 ADR-22 `06 外部参考` 与 4 类主体人工气泡闭环），明确标出当前真实边界 | 链路打通或改道时 |
| 04 | [04-decisions-and-glossary.md](04-decisions-and-glossary.md) | 已拍板架构决议录（ADR-01~ADR-22）与核心术语表（三时间、局部缺失、评分、权限、统一 LLM 凭证、量化与玻璃箱/外部参考解耦口径） | 新拍板口径时 |
| 05 | [05-status-and-gaps.md](05-status-and-gaps.md) | **唯一动态台账（精简版）**：全模块实现度矩阵、正式启用边界、真实缺口清单、旧文档冲突修正与黄金里程碑索引 | **每次施工后更新** |
| 06 | [06-operations-and-guardrails.md](06-operations-and-guardrails.md) | 三大隔离运行环境与多端口拓扑、环境变量清单、LLM 路由配置、运维脚本、安全红线与人工授权关口 | 环境或权限变化时 |

#### 2. 业务模块设计说明书与参考专册（`modules/` · 11 份）

| 序号 | 文档 | 覆盖模块 | 更新频率 |
|---|---|---|---|
| M1 | [modules/01-market-tracking.md](modules/01-market-tracking.md) | 盘面总控 4 子视图与板块发现雷达（驾驶舱宏观 ERP 锚、30 秒摘要卡、未来 30 天催化日历与每日复盘一页纸；行情深度共用 `<ProMarketChart />` 无上限副图引擎——K 线 7 副图与分时/五日 5 副图均可自由多选同屏开启、主图锁高动态增高，叠加态全面接入 `<ProMultiKlineCompare />` 支持同屏智能归一化叠加 K 线 / 4·9 宫格十字准星联动 K 线 / 经典折线、不限数量任意股指基自由搜索与一键带入 `04`；情绪生态含跨视角印证条；板块发现含 Treemap / 多周期矩阵 / 动态轮动 RRG·日历·节奏 / 个股暗线排雷 4 子 Tab 与东财同行对比） | 模块设计/缺口变动时 |
| M2 | [modules/02-domain-and-graph.md](modules/02-domain-and-graph.md) | 领域配置、正向/反向统一创建、交互式 SVG 产业链思维导图（折叠/缩放/全屏）↔ QDC 热力卡片、节点同行横向对比表与全局标准对象图谱 | 模块设计/缺口变动时 |
| M3 | [modules/03-news-and-events.md](modules/03-news-and-events.md) | 新闻采集、时间守卫、多通道筛选、轻导航/按需精读与宏观共享解释 | 模块设计/缺口变动时 |
| M4 | [modules/04-stock-research-backtest.md](modules/04-stock-research-backtest.md) | 个股验证 4 Tab（个股尽调：共用 `<ProMarketChart />` 支持 8 周期宽历史蜡烛 K 线/无上限多副图 + 日 K 双击钻取当日分时 + `1–60` 日连续分时含无上限 5 项分时副图/双口径 VWAP/内置不限数量多标的叠加 + 移动筹码峰 + 投研叠层 + 3–5 年估值分位带 + 8–12 季财务与主营结构 + 0-LLM 异常背离标签 + 筹码/ETF/转债玻璃箱 + 结构化逻辑证伪红线与一页纸研报；**通用多标的自由对比**：主图升级为 `<ProMultiKlineCompare />` 默认同屏叠加 K 线并支持 4/9 宫格联动与经典折线、全 8 周期与前复权 `qfq` 默认对齐 `ProMarketChart`、7 大按需指标池下方自由指标采用等宽 2 列网格（`<1100px` 自动降 1 列）、智能转置排序表与 `user_compare_preset_v1` 个人方案；假设账本；**投资检验**：双子模式——主观组合情景验算含自选/假设/主题三源一键导入 + 等权/市值/自定义权重 + ECharts SVG 净值与单票贡献/回撤拆解 + 假设账本 `T+5/20/60` 兑现复盘） | 模块设计/缺口变动时 |
| M5 | [modules/05-research-lab.md](modules/05-research-lab.md) | 单 Agent 量化研究实验室（Docker 隔离与审批计算主链；多 Agent 封存边界） | 模块设计/缺口变动时 |
| M6 | [modules/06-obsidian-knowledge.md](modules/06-obsidian-knowledge.md) | Obsidian 个人知识主库、动态/固定图表、手动剪藏与前端纯剪贴板卡片（含 4 类主体个人备注与气泡富集） | 模块设计/缺口变动时 |
| M7 | [modules/07-visual-and-admin.md](modules/07-visual-and-admin.md) | 可视化工作台（3D/2D 图谱与实时流水线）、全站导航历史/Keep-Alive/后台任务中心与系统管理/DPAPI 统一 LLM 凭证 | 模块设计/缺口变动时 |
| M8 | [modules/08-cloud-and-runtime.md](modules/08-cloud-and-runtime.md) | 本地多运行环境、脚本工具链与个人云端部署规划（C0–C8） | 环境/部署推进时 |
| M9 | [modules/09-quant-studio.md](modules/09-quant-studio.md) | 独立量化工作坊（`/?view=quant`）：PIT 数据湖、26 开箱 PIT 因子（四类角色分层 + 0-LLM 入库固化体检档案 + PIT 水印过期检测）、微观结构 6 特征蒸馏、183 维防换皮正交照妖镜、极值跳 `1m` 分时、纯前端 0-LLM 四页双层体检结论卡（含 `AE1–AE5` Adaptive Verdict v2 核心/卫星双轨动态标尺、A 股 9 主周期 + 3 压力窗历史剧本档案馆、反向剧本选将榜、精选组合互补雷达与一键定向区间回测）、`QH1–QH4` 五形态多态能力契约（`strategy_capabilities.py`）与防竞态/透明降级治理、Tab 3 排座次/排雷闸门（`factor_gates`）双槽分流与策略角色徽章、Multi-Pod 全链路（因果滚动回测/2D 扫参/Walk-Forward/股票+ETF 混合盘后模拟盘）、实证方差 DSR、双引擎/多资产回测、AI 全链路副驾与 `04` 双联动 | 模块设计/缺口变动时 |
| M10 | [modules/10-data-layer-schema-dictionary.md](modules/10-data-layer-schema-dictionary.md) | **数据层架构与全库表字段字典**：四层存储全景、三库 116 张活跃表逐表全字段/主键/索引字典（含 `R4` `user_research_note_v1.thesis_json`、`user_catalyst_event_v1`、`C1` `user_compare_preset_v1` 与 `V1` `user_chart_drawing_v1`）、`quant_lake/` 100 列 PIT 与 69 活跃 QDCData SKU 血缘、74 张兼容表精简索引 | Schema/存储变更时 |
| M11 | [modules/11-metrics-and-glassbox-handbook.md](modules/11-metrics-and-glassbox-handbook.md) | **全模块数据类型、投研解读与玻璃箱计算方法手册**：6 大主战区核心指标统一五段式卡片（数据源、精确数学公式、高低/背离解读、局限红线、源码路径与真实代入算例） | 指标/算法变更时 |

#### 3. 演进与拓展构想暂存池（`backlog/` · 按日期累积）

| 文档 | 核心职责 | 更新频率 |
|---|---|---|
| [backlog/quant-studio.md](backlog/quant-studio.md) | **量化工作坊后续改良与拓展方向暂存池**：顶部展示当前基线现状，下方按添加日期累积记录 AI 副驾、本地 NLP 因子、数值 AI 升级等候选方向 | 每次新增/调整构想时 |

#### 4. 已收口里程碑归档（`milestones/` · 历史蓝图、SOP 与逐包验收详账）

| 序号 | 文档 | 归档里程碑范围 | 状态 |
|---|---|---|---|
| 07 | [milestones/07-qdc-database-and-module-alignment-blueprint.md](milestones/07-qdc-database-and-module-alignment-blueprint.md) | 第一阶段：QDC 统一双库 v2 与业务模块对齐顶层蓝图 | 历史蓝图 |
| 08 | [milestones/08-qdc-alignment-construction-sop.md](milestones/08-qdc-alignment-construction-sop.md) | 第一阶段施工 SOP（`S0–S9` 已收口 `v2.0-qdc-unified`） | 归档参考 |
| 09 | [milestones/09-slimming-and-debt-repayment-sop.md](milestones/09-slimming-and-debt-repayment-sop.md) | 第二阶段施工 SOP（`D0–D4` 已收口 `v2.1-slim-clean`） | 归档参考 |
| 10 | [milestones/10-frontend-ui-productization-sop.md](milestones/10-frontend-ui-productization-sop.md) | 第三阶段施工 SOP（`U0–U5` 已收口 `v2.2-ui-productized`） | 归档参考 |
| 11 | [milestones/11-product-closure-and-capability-expansion-sop.md](milestones/11-product-closure-and-capability-expansion-sop.md) | 第四阶段施工 SOP（`P0–P5` 已收口 `v2.3-product-closure`） | 归档参考 |
| 12 | [milestones/12-quant-studio-blueprint-and-feasibility.md](milestones/12-quant-studio-blueprint-and-feasibility.md) | 第五阶段：独立量化工作坊全景蓝图、实证可行性与 Q1–Q5 路线图 | 阶段设计定稿 |
| 13 | [milestones/13-quant-studio-q1-q2-foundation-and-backtest-sop.md](milestones/13-quant-studio-q1-q2-foundation-and-backtest-sop.md) | 第五阶段第一程 SOP（`Q1A–Q2D` 已收口 `v2.4-quant-core`） | 归档参考 |
| 14 | [milestones/14-quant-studio-q3-optimization-attribution-and-paper-sop.md](milestones/14-quant-studio-q3-optimization-attribution-and-paper-sop.md) | 第五阶段第二程 SOP（`Q3A–Q3E` 已收口 `v2.5-quant-pro`） | 归档参考 |
| 15 | [milestones/15-quant-studio-q4-q5-ai-ml-and-multi-asset-sop.md](milestones/15-quant-studio-q4-q5-ai-ml-and-multi-asset-sop.md) | 第五阶段收官 SOP（`Q4A–Q5D` 已收口 `v2.6-quant-frontier`） | 归档参考 |
| 16 | [milestones/16-quant-studio-q6-ai-copilot-and-nlp-sop.md](milestones/16-quant-studio-q6-ai-copilot-and-nlp-sop.md) | 第六阶段收官 SOP（`Q6A–Q6F` 已收口 `v2.7-quant-ai`）：AI 量化副驾四件套、本地 RTX 5060 零费用 NLP 因子与因果数值 AI 升级 | 归档参考 |
| 17 | [milestones/17-workbench-command-center-upgrade-sop.md](milestones/17-workbench-command-center-upgrade-sop.md) | 第七阶段施工 SOP（`W0–W4` 已收口 `v2.8-workbench-cockpit`）：今日工作台单页收敛、通用 `Accordion`、全站指挥条、宽基/8 风格/HMM 双印证、个人自选池与东财 4 切片轮动 | 归档参考 |
| 18 | [milestones/18-domain-and-object-graph-upgrade-sop.md](milestones/18-domain-and-object-graph-upgrade-sop.md) | 第八阶段施工 SOP（`G0–G4` 已收口 `v2.9-domain-graph-pro`）：领域向导/建图切 DeepSeek 单槽无 fallback + QDC 领域快照刷新/30 日回填 + 产业链实时热力 + 全局对象百科 + 模式 A 三 Tab 与可视化树形编辑 | 归档参考 |
| 19 | [milestones/19-graph-pruning-purity-and-typed-edges-sop.md](milestones/19-graph-pruning-purity-and-typed-edges-sop.md) | 第九阶段施工 SOP（`K0–K2` 已收口 `v2.10-graph-quant-ready`）：全局建边同领域全保留 + 跨领域 `0.50` 向量预剪枝、领域公司业务纯度权重与加权热力/选股、全局边角色类型与量化扩散邻接矩阵 | 归档参考 |
| 20 | [milestones/20-news-intelligence-qdc-and-graph-upgrade-sop.md](milestones/20-news-intelligence-qdc-and-graph-upgrade-sop.md) | 第十阶段施工 SOP（`N0–N3` 已收口 `v2.11-news-intel-pro`）：保留完整横/纵向图谱筛选并接入 `rev=4` 边角色、QDC `imai_news` + `news_security_link_scored` 0-LLM 清洗与四桶收件箱（接入 `eod_update`）、一站式深读追问抽屉、失败单篇重试与未入图高频实体反哺线索 | 归档参考 |
| 21 | [milestones/21-stock-research-tracking-and-backtest-upgrade-sop.md](milestones/21-stock-research-tracking-and-backtest-upgrade-sop.md) | 第十一阶段施工 SOP（`R0–R3` 已收口 `v2.12-stock-research-pro`）：个股深度尽调台（QDC 4 座免费富矿 + M2 纯度/`rev=4` 传导）、选项 A 彻底激活研究跟踪与拆解 2,656L/1,028L 单体、题材快检纯度选篮与 M4 旧宇宙脱钩 | 归档参考 |
| 22 | [milestones/22-visual-workbench-and-admin-upgrade-sop.md](milestones/22-visual-workbench-and-admin-upgrade-sop.md) | 第十二阶段施工 SOP（`A0–A2` 已收口 `v2.13-workbench-admin-pro`）：图谱工作台 `rev=4` 边角色着色/纯度透传与拆解 `1,067L` 单体、双库只读数据浏览器、盘后 5 步总控（量化 PIT 默认关）、脱敏任务路由总览与 `main.tsx < 800L` | 归档参考 |
| 23 | [milestones/23-serendipity-os-unified-terminal-and-alpha-sop.md](milestones/23-serendipity-os-unified-terminal-and-alpha-sop.md) | 第十三阶段施工 SOP（`O0–O3` 已收口 `v3.0-serendipity-os`）：5 大认知主战区一体化重组（100% 旧 URL 兼容）+ 驾驶舱首屏减负 + 懒加载 `Ctrl+K` 命令面板/盘后 4 步动线/足迹条 + 5 个独门开箱 PIT 因子 + 个人数字资产一键冷备 | 归档参考 |
| 总账 | [milestones/closeout-ledger.md](milestones/closeout-ledger.md) | 十三轮 79 个分包（`S0–O3`）完整实测指标与逐包收口详账 | 只增不删归档 |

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
