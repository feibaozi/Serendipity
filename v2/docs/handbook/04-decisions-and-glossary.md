# 04 · 关键口径决议录（ADR）与核心术语表

> **文档角色**：集中冻结已经用户或架构拍板、跨模块必须共同遵守的底层规则与标准术语，防止后续迭代发生“旧口径回流”或“语义混用”。  
> **核对日期**：2026-12-09

---

## 一、已拍板架构与口径决议录（ADR）

| 编号 | 决议主题 | 已拍板标准口径（不可擅改） | 被替代 / 禁止的旧做法 | 依据来源 |
|---|---|---|---|---|
| **ADR-01** | **三时间严格分离** | 必须分开记录与展示：① **平台更新日**（最近成功更新该产品的日期，仅表达平台动作，不代表覆盖齐全）；② **数据所属日/期间**（交易日/报告期/发布时间）；③ **市场可见时间**（严格回测按数据域真实市场/来源语义判定，如 8 日更新的 7 日日线仍按 7 日可见处理）。 | 禁止把平台导入/抓取时间 `fetched_at` 当作市场可见时间；禁止用单一“最新日期”掩盖局部缺口。 | `2026-12-05` QDC 设计稿、SOP 共用口径（2026-12-09） |
| **ADR-02** | **局部缺失与不静默造值** | 单股/单日/单字段缺失逐项标示，不阻断无关行或板块走势；严格区分**已有值 / 尚未取得待更新 / 来源更新后明确无记录**；无日历或状态证据绝不从 0 行推断休市或停牌；分母未知只限制全体排名；全平台不设统一补值规则，未定前保留缺失标记。 | 禁止全局完整率一刀切阻断；禁止缺失自动填 0、沿用前值或将已观测子集冒充全体分母。 | QDC SOP（2026-12-09）、`board-contract.md` |
| **ADR-03** | **QDC 切源铁律（零静默回退）** | 经用户明确授权并激活 `SERENDIPITY_DAILY_FACTS_DB` + `production_enabled=1` 的范围，正常读取、缺数路径、旧采集/补历史/探源均彻底阻断旧表与外部行情 API；错版时仅暂停产品保留最后可信版。 | 禁止在切源范围缺数或故障时静默回退旧表或联网补取；禁止关闭切源开关悄悄恢复旧 API。 | `daily-routing-contract.md`、`first-cutover-proposal.md` |
| **ADR-04** | **单位与同名异义隔离** | 日线成交量标准为**股**；QDC 日线 `amount` 单位未明**强制存 `NULL`** 并标 `amount_unit_unconfirmed`。不同定义域绝不混并：东财板块≠Choice；QDC 主力净额≠旧全档净额；QDC `weighted_roe_pct`/营业总收入同比≠旧 `roe`/营业收入同比；估值/主力资金拒收 B 股；海外债≠FRED `DGS10`；期货微秒/夜盘不进股票毫秒 reader。 | 禁止按经验猜单位（如擅自将 `amount` 标元）；禁止按字段名相似强行覆盖旧表或塞入旧评分。 | `first-contract.md`、`valuation/main-order-flow/financial/remaining-domains` 合同 |
| **ADR-05** | **新文本链不加减量化总分** | 基础量化与文本解释并列消费。新标准文本链（`article_navigation_v1` + 按需问答 + 宏观共享解释）仅输出方向、路径、条件与原文依据，`formal_score_adjustment=False`、`numeric_evaluation=not_configured`。首次成功判断冻结，后续不每日重判，历史回放不倒签事后解释。 | 旧文本数值打分（`text_evidence_score_v6`、`text_evidence_decay_v1`、A/B 逐对象自动精读）已退出正式量化与每日简报，禁止重新注入总分。 | `v2/README.md`、`news_policy/projections.py`、`2026-10-30` 成本专项 |
| **ADR-06** | **新闻成本二阶段云端路由** | 源解析固定 `v4` + 官方 `source_low`；图谱筛选暂选用 DeepSeek 官方非思考模式 + 对象相邻装包（JEV 路径保留、双缓存隔离不互换）；按需精读默认 `qwen`（显式支持 `deepseek`）；页面仅开放筛选与按需精读两项可编辑，其余只读；本地替代与本地简卡冻结暂停。 | 禁止擅自开放未验证模型组合、恢复本地替代部署或重开旧 A/B 逐对象全量精读。 | `2026-10-30` 成本专项 S2.23/S2.24 |
| **ADR-07** | **A2 个股评分收敛口径** | 彻底退役旧 `compute_stock_score` 与 `/scores/stocks/{symbol}/alpha`；保留 `compute_stock_fact_score`（`stock_fact_rule_v2`，基础事实评价）与 `compute_stock_alpha_score`（`stock_alpha_rule_v1`，重定位为受领域/节点显式绑定约束的规则适配分 `research_fit`）；命中财务确认边界直接返回 `total_score=None` 且不入库。 | 禁止将规则适配分宣传为统计超额收益预测；禁止把多套规则分直接相加；禁止用缺失数据惩罚出虚假低分。 | `scoring/explainable.py`、`stock_research/evaluation.py`、`2026-10-25` A2 记录 |
| **ADR-08** | **全局标准对象复用与显式绑定** | 同一本质对象全局唯一身份、版本化母画像、对象专属简卡（仅描述对象自身，不含传播任务）；多领域通过 `domain_node_binding_v2` 显式绑定并按对象/影响 ID 去重；结构分组允许空绑定；个股严格按 `6位代码+交易所` 锚定，不自动继承行业影响。 | 禁止随新闻任意造对象；禁止同名即合并；禁止沿母对象上下级关系在消费层二次推断绑定。 | `2026-10-17` 全局专项、`object_graph/` |
| **ADR-09** | **单 Agent 取代多 Agent + 强审批计算隔离** | 实验室现行唯一路线为**单 Agent 闭环**（多 Agent 封存仅作历史追溯）。审批前开发容器绝不挂载真实输入（`prepare_dataset` 仅存 schema），Agent 用合成样例试跑并 `submit_plan`；仅在用户明确 `approved=True & start=True` 后，一次性私有容器才挂载只读派生副本执行唯一一次计算。 | 禁止恢复多 Agent 生产派工；禁止向开发容器挂载 QDC 源或 `/inputs`；禁止代用户批准、自动重试未知执行或由工程代修 Agent 研究答案。 | `research-lab/single-agent/approval-compute-sop.md` |
| **ADR-10** | **Obsidian 单向受控贡献与双轨隔离** | Obsidian 定位为个人知识主库（`D:/个人知识库`）；Serendipity 仅作单向上游贡献方，绝不反向回写评分/事实。四份首批重点核心资料全部标 `更新需审核: true`，须按精确提案 ID 与页面基线人工审批后仅改 `maintained` 段；普通新闻默认 14 天留存，明确收藏/引用证据/更正链长期保留；`private` 禁读。 | 禁止将旧后端托管导出器（`v2/backend/app/knowledge/*`）指向 `D:/个人知识库`；禁止开放研究端自动投递或后台调度；禁止根级递归枚举后过滤 `private`。 | `2026-11-28` 知识库设计、`obsidian-personal-knowledge-current-sop.md` |
| **ADR-11** | **主动历史审计与默认关闭自动调度** | 全库两年历史质量检查由管理员主动触发，不在启动、进页面或任务结束后自动扫描；调度器默认 `enabled=False`（`manual_until_validated`），上线评估硬编码 `auto_enable_allowed=False`。 | 禁止页面加载触发全库重扫；禁止未经用户明确授权自动开启无人值守定时日闭环。 | `scheduler/runtime.py`、`scheduler/rollout.py`、`v2/README.md` |
| **ADR-12** | **文档效力四分离** | 权限归用户授权、规则归设计/合同、判据归唯一 SOP、现状与唯一下一步归唯一进度页/台账、证据归审计原件；设计预期与代码现状冲突时并列保留并转为明确缺口。 | 禁止以文件修改日期/旧快照推断现状；禁止把历史“下一步”当作当前待办；禁止以局部样本回执宣称全平台通过。 | `v2/docs/document-standards.md` |
| **ADR-13** | **QDC 优先对齐、D 盘统一双库与旧库只读参考** | 当前处于开发阶段，以 QDC 统一业务数据库为核心主线，早期业务模块（市场/个股/结算/回测/管理）直接向 QDC 原生字段与口径对齐；**`qdc_market.sqlite`（市场事实库）与 `serendipity_app.sqlite`（精简业务应用库）统一落地于 `D:\数据\SerendipityDATAbase\`**，原 `data/serendipity_v2.db` 仅只读留作参考。保留领域配置、全局标准对象图谱、标准画像/简卡及回测复盘独立职责（选择性迁移至新业务库），旧开发期研究事件/评分/快照彻底解耦不迁移。 | 禁止为迁就旧开发测试数据或旧多源字段名而扭曲新 QDC 数据库设计；禁止直接向原 40GB `data/serendipity_v2.db` 写入新架构表。 | 2026-12-09 用户战略确认、[07 蓝图](07-qdc-database-and-module-alignment-blueprint.md) |
| **ADR-14** | **日级/未知时区新闻盘后放行 + 严禁盘中** | 日级精度或未知时区的 QDC 新闻允许进入盘后轻导航与对象消费（显式标注 `intraday_usable=False`）；严格盘中与盘中回测用途继续硬阻断，不补午夜伪造盘中首发。同时 `cn_daily_full.amount` 经 15/15 跨价位均价实证确认为「元（`yuan`）」，待写入合同后正式启用。 | 禁止以盘中时区缺口无限期阻塞盘后题材研究链路；禁止将盘后日级材料混作盘中事件。 | 2026-12-09 用户确认与本地只读实测、[07 蓝图](07-qdc-database-and-module-alignment-blueprint.md) |
| **ADR-15** | **封存多 Agent 零删除物理隔离** | 多 Agent 协同代码与历史工作区继续完整保留封存，不物理删除；但通过显式开关（默认关闭）从 `main.py` 摘除其路由与 `research_lifespan` 后台轮询线程，确保对平台正常运行零影响。 | 禁止在未授权下删除封存多 Agent 资产，也不应让封存后台线程在正常主服务启动时持续空转。 | 2026-12-09 用户确认与 `main.py` 源码实查、[07 蓝图](07-qdc-database-and-module-alignment-blueprint.md) |

---

## 二、核心术语速查表

| 术语 | 精确定义与代码对应 | 常见误解警示 |
|---|---|---|
| **QDC 源目录 / 共享事实库** | `D:\数据\QDCData` 为外部下载器维护的只读 Parquet 源；`D:\数据\SerendipityDATAbase\*.sqlite`（`platform_data/`）为平台建设的不可变发布/修订库。 | QDC 原卷≠平台数据库；业务模块不应绕过口径直接随意读 D 盘。 |
| **Publication / Revision / Product** | `daily_publication` 为一次不可变导入批次；`daily_revision` 为按 `(instrument_id, trade_day, publication_id)` 仅存变化值的修订行；`daily_product` 为稳定窗口之上指向当前 `publication_id` 与参考日历版的业务指针。 | 读面 `publication_id`（产品当前版本）与行级写入 `fact_publication_id` 不是同一概念。 |
| **严格市场宇宙（Strict Universe）** | 基于 `market_universe_snapshot_v2`（如 `BACKTEST_A` 规则），经 `verified` 历史上市/退市/ST/停牌状态构建的某日点时合格股票池。 | 不可用今日 `stock_basic_v2` 倒填历史股票池。 |
| **确认空观测（Confirmed Empty）** | 经复核外部源当日确无记录（如某日无涨跌停/无成员），记入 `*_fact_coverage_v2` 或 `choice_sector_observation_v2` 的合法 0 行事实。 | 不是系统故障，也不能伪造 0 值行；与“未抓取/待更新”本质不同。 |
| **个股财务边界（`individual_boundary`）** | `data_exception_case_v2` 中经证据确认为发行人个体原因的字段缺失；豁免全市场覆盖率，个股详情可见，评分返回 `None` 且不落库。 | 不是数据源报错，也不是给公司打低分的理由。 |
| **`config_hash`** | `object_graph/service.py:domain_context` 基于领域 YAML 与产业链 JSON 计算的配置指纹，写入题材/阶段/机会/个股快照以防新旧配置混算。 | 修改领域配置后未重新发布图谱与重算快照时，旧快照因 `config_hash` 不一致将被过滤。 |
| **母画像 / 对象简卡 / 显式绑定** | 全局标准对象的版本化结构声明（`object_profile_snapshot_v2`）；供轻导航消费的对象专属摘要卡（`object_navigation_card_v2` v3）；领域产业链节点到标准对象的显式映射（`domain_node_binding_v2`）。 | 保存领域配置≠图谱就绪；结构分组节点（`is_structural_group`）不绑定标准对象。 |
| **轻导航（`article_navigation_v1`）** | 替代旧逐对象 A/B 精读的文章级轻量输出，按 `(direction, path, condition, objects)` 分组，保留 `unknown`（待研究）与 `excluded`，无数值分。 | `unknown` 意为“未确认关联”，绝不是确认利空或确认无关。 |
| **A2 事实分 vs 研究适配分** | `compute_stock_fact_score`（`stock_fact_rule_v2`，7 因子客观事实分）与 `compute_stock_alpha_score`（`stock_alpha_rule_v1`，对外称“研究适配分”，仅在显式领域节点上下文计算）。 | `research_fit` 是规则筛选分，不是统计意义上的 Alpha 超额收益预测。 |
| **`prepare_dataset` vs `materialize`** | 单 Agent 实验室中，`prepare_dataset` 仅登记逻辑选材与推断 schema（零数据复制）；`materialize` 仅在用户批准启动后触发，将派生只读副本写入私有容器 `/inputs`。 | 合成试跑通过只证明代码能在样本上跑通，不证明真实数据质量或结论正确。 |
| **受控知识变更集 vs 个人知识主库** | 前者指 `v2/backend/app/knowledge/*` 面向旧托管 Vault（`01_Sources/02_Knowledge`）的预览/采纳/回退机制；后者指 `D:/个人知识库` + `scripts/obsidian_market/*` 的分区入口与 `更新需审核: true` 人工审核体系。 | 两套目录结构不同，旧后端导出器严禁指向 `D:/个人知识库`。 |
| **`partial` vs `blocked`** | `partial` 表示结果可用但存在明确披露的限制/缺项；`blocked` 表示前置输入或门禁不足，无法安全生成目标结果。 | `partial` 绝不能静默升级为 `passed`。 |
