# Serendipity V2

当前模块文档、SOP、进度与验收证据请从[V2 文档中心](docs/README.md)进入。本文是产品功能和开发/运行概览；文首日期状态为历史快照，不能替代模块进度页。

> **历史施工快照（2026-10-26；仅代表当时状态）：** 两领域已发布 revision 2（90对象、57绑定、196边）；8篇新闻消费完成、73条对象关联和2条共享市场影响已保存。全量新闻匹配按用户要求暂停，剩余1466篇有效未处理材料及1篇缺发布日期材料不作为消费端施工前置条件。F5拆分为“新闻补处理暂缓、量化输入审计与派生计算继续”；随后完成F6消费验收和U1/U2展示收口。只调用现有分析任务，不启动含新闻匹配/清理的完整闭环；不倒签新配置或解释，不启动自动调度、数值融合或Vault迭代。完整日闭环仍待验收，不能以局部通过替代。当前模块状态请以[V2 文档中心](docs/README.md)为准。

> **2026-10-26 02时最新输入实跑：** 日历已同步，最近已收盘日为10月23日；该日真实核心更新partial，新宇宙状态warning，Tushare行情0行，正式行情仍到9月30日。Choice单股收盘价核验成功，但尚未完成正式量价/严格状态接入，不能替换来源标签绕过准入。六类派生仍为空，全量新闻匹配、清理、调度和Vault未启动。详见[最新交易日回执](docs/audits/2026-10-26-latest-session/README.md)。

> **此前只读消费验收（历史快照）：** 两领域文本消费ready（23/19条节点关联、各2条共享影响），量化仍blocked：行情/宽度/宇宙截至9月30日，六类派生表为空。已完善现有简报任务诊断，19项回归通过；未外发、未改正式数据。详见[消费回执](docs/audits/2026-10-26-analysis-consumption/README.md)。

> **2026-10-26 00:44历史F5续跑记录：** 剩余存储涨价/央行逆回购两篇已完整通过：298项筛选、20个唯一对象精读/20条准入关系、1份共享解释/2条市场影响；三篇合计72个对象对。完成授权内串行恢复及每项最多一次格式补答，成功不重问。实际37次生成任务/74次JEV请求；三篇禁用模型复跑、冻结表/保护数据指纹均通过。已修复9个研究分组误报未绑定及HTTPError状态码漏记；后端97项、前端30项与构建通过。两领域API为ready，节点详情正确标为structural_null。仅三篇试跑完成，全库1475篇覆盖、量化重算及F6仍未完成；未启调度、清理或Vault迭代。详见[续跑回执](docs/audits/2026-10-26-f5-news-continuation/report.json)及全局专项F5记录；下方10月25日状态为历史，不覆盖本条。

> **2026-10-25 23:10最新F5状态：** revision 2首篇留存服务器合同摘要已贯通：3源事件、422筛选任务、52唯一对象精读/52准入关系；两域读取19/17条节点关系，共享映射和35股票终点核验通过。JEV上下文容量与限速预算已分离、无损拆包，86项回归通过。累计57次生成任务、152次JEV尝试，重复执行模型0/新冻结记录0，保护原文/日期/水位和Vault。三篇计划仍partial：另两篇未执行，全量1475篇、量化重算、F6及调度恢复未完成。日历仅至10月2日/最后开市日9月30日，不倒签解释。详见[F5回执](docs/audits/2026-10-25-f5-news-first-batch/report.json)及全局专项F5施工记录。下方22:27及更早段落仅为当时状态，不覆盖本条最新进度。

> **2026-10-25成本决策：** 用户核对账单后接受当前费用，保留现行完整资料、增量对象对判断和新闻传播/唯一精读逻辑。后续成本、性能和模型替代事项统一登记在[全局专项第21.1—21.6节](docs/2026-10-17-global-object-graph-and-text-impact-upgrade.md#211-后续优化集中登记与当前决策2026-10-25确认)，仅登记、不启动，不阻挡F4第二域及正式接入。语义精简视图、新引用压缩仍暂停；旧文中将其列为下一步前置的描述仅作历史记录。本次无代码/配置/正式数据/Vault变更，模型调用0。

> **2026-10-25 22:27最新F4状态：** 两域联合图已发布为revision 2（8f347d546b6cb214cc7578ea7dec060621fb1fac7e5778ea845e37f1e8579103），90对象/35股票/57绑定/196关系；AI服务器与数据中心均ready。3410个合格对象对均有有效判断（196有关系、3214无依据关系），其中621组旧判断复用、2789组本轮补齐。原175源包全部完成，截断包无损拆为两个8对单元；共181次关系请求，含180次供应商success及1次max_tokens截断，低于350上限。首次6包串行，其后经用户授权仅执行脚本最多16并发；生产打包/并发配置未改。已加入确定性支撑引用白名单及结构校验最多一次带反馈补答，准入不放宽，成功不重问，供应商/传输错误不自动重试。169项回归、后续50项针对性回归及3项契约检查通过；真实重复执行模型调用0、新画像0、新网络0。旧750组、全部历史画像/绑定及首版图保持，保护事实、调度和Vault未变。两域建图交付完成，真实反向入口仍待真实候选；F5新闻消费、评分重算和Obsidian未执行。详见audits/2026-10-25-f4-joint-relations/report.json。

> **2026-10-25 18:03历史F4状态：** 已按授权完成第二域5处输入修订：33节点中32对象绑定＋1研究分组，32节点画像与19家公司终点全部准备通过。30个原身份判断零调用复用、旧绑定结束并创建新版本；两处待解身份分别新建，未强并冷板范围；共2次身份＋23次画像，25次均有效返回，未使用格式补答或传输重试。修复EvidenceReference保存时去首尾空格而复用时比较原文导致的11个误拒绝，167项回归通过。零模型复跑没有新增画像版本，90个对象索引通过。联合范围90对象/35股票，现指纹复用621组、剩2789组（175正常包，含格式补答上限350请求），关系外发0；旧750组、历史画像、第一域绑定和原发布行未覆盖。联合图未发布，两域当前仍network_profile_stale，不宣称F4/F5完成。保护事实、调度和Vault未动；成本优化继续仅登记。详见audits/2026-10-25-f4-second-domain-revision/report.json。

> **2026-10-25 16:02历史F4施工状态：** 已实现整域配置修订时未变化节点绑定的受控复用：核对节点上下文、身份提案、研究视角、原始依据和对象身份，结束旧绑定并创建新版本；原判断、历史画像不覆盖。新画像中同一领域/节点只保留当前研究视角，其他领域视角保留。共用生成规则要求自身业务材料、类别/商品边界和参考分组明确。165项后端回归通过；没有新增兼容层、迁移或成本优化。本批5处配置修订及方舟模型请求尚待具体外发授权，实际调用0、正式配置/业务数据未变；第二域仍为30绑定/3歧义、28画像准入/2材料不足，公司终点及联合关系尚未完成，不能宣称F4或全局ready。详见全局专项“F4配置修订的未变化绑定复用”。

> **2026-10-25 15:36历史F4状态：** 第二域数据中心基础设施已正式保存，33节点中28新建、2复用、3身份歧义；30次画像提取中28准入、2因业务资料不足未准入。本轮33身份＋30画像共63次有效模型返回，关系请求0，19家公司终点准备尚未执行。两共享对象为高速铜缆和AI服务器整机，母画像保留双领域视角/来源；30已绑定节点复跑零模型调用、零新画像版本。第一域750组判断、历史画像、绑定及旧图谱行未覆盖；但共享画像已更新、联合图尚未发布，第一域当前版本校验为network_profile_stale，第二域为domain_identity_not_ready，不能继续宣称当前全局ready。下一步先澄清3处身份和补2处自身业务材料，并处理配置修订时未变化绑定的安全复用，再核算关系范围。保护事实、调度、Vault未动；性能优化仍仅登记。详见audits/2026-10-25-f4-second-domain-preparation/report.json；此前第一域ready属于当时验收记录，F4/F5尚未完成。

> **2026-10-25 F4首批历史记录：** 正式状态预检通过；使用现有Agnes路由从头生成AI服务器、数据中心基础设施两份草稿，未保存或发布。真实输出发现缺身份role、未标记的供给估计，以及不存在的证券000339.SZ；已补强显式角色、有限实数/proxy标记及证券主表只读核验，预览/保存共用，错误不进入后续模型构建。两域正式建成和反向实跑仍未完成；当前无真实候选，不编造。仅新增LLM任务审计，保护数据/Vault未操作、调度仍关闭。详情以全局专项F4记录及audits/2026-10-25-f4-creation-acceptance.json为准；以下A3及更早的“下一步”为历史记录。

> **2026-10-25 A3完成：** 创建契约、配置指纹、固定目标日/量化截止点、同日严格宇宙及当前版本消费已收口。采集截止点保留原职责；首次进入量化前固定analysis_cutoff并供后续日批/简报复用，保证本轮新解释可见而历史不读未来。简报先校验配置/版本/宇宙/时间再选最新；信号按上下文行情基准日落库，修正UTC跨日及历史暖机指纹遗漏。27个相关文件合并288项通过，另补2项跨日写保护，隔离创建→标准新闻→量化→信号→简报已跑通；模型/行情为测试替身，不代表正式领域或实盘验收。无正式DB写入、无Vault写入、未恢复调度，Obsidian迭代继续暂停；下一步F4两个正式代表领域。下面A2和A3第一批的“下一步”仅作历史记录，此段为A3阶段记录，当前以文首F4记录及回执为准。

Serendipity V2 is a React + FastAPI investment research workbench for A-share theme discovery, domain configuration, industry-chain analysis, research-event tracking, stock evaluation, backtesting, and historical replay. This document is the standalone V2 development and operation guide.

Implementation update (2026-10-25): A2 is cut over as one contract: local date-bounded evaluation, explicit research node, exact-context evidence, batch writers and historical readers. The v0 score and old /alpha API are removed without aliases. The empty stock-score table was rebuilt to 22 columns at 01:39 +08:00; 132 business tables (133 including SQLite internals), protected schema and row counts are unchanged, DML=0 and FK=0. Targeted backend tests: 176; frontend tests: 28; build and mocked-API desktop/mobile interaction checks passed. Sources, financial exceptions, knowledge provenance and Vault remain protected, with scheduling disabled. Next is A3 creation/version/pipeline consumption, including configuration fingerprints on stage/node inputs; no formal replacement domains or Obsidian iteration yet. See the [A2 record](docs/2026-10-17-global-object-graph-and-text-impact-upgrade.md#a2同批切换与空评分表重建2026-10-25) and [maintenance receipt](docs/audits/2026-10-25-a2-stock-score-rebuild.json).

## 历史审计的执行边界

日常页面读取已有业务结果，保留写入与当前任务依赖校验。两年全库质量由管理员在“系统管理→数据质量→执行历史审计”主动触发，不在启动、进入管理页或任务结束时自动扫描；任务改变数据后旧审计结果清空。质量总览复用同次覆盖矩阵，市场上下文仅检查日历、宽度和快照。[完整维护口径](docs/2026-10-17-global-object-graph-and-text-impact-upgrade.md#审计收敛与执行边界2026-10-26)。

## Scope

Technical documentation: [V2 Documentation Center](docs/README.md).

Current integration status (2026-10-24): the standard-object graph, domain-creation post-processing, news executors and read-only impact projections have implementation and isolated validation records. The old development configurations/results have been cleared while source facts and Vault provenance remain protected. No replacement domains or matching network have been published yet; scheduling remains disabled. Text impacts do not adjust quantitative scores, and the new numeric text evaluation is not configured. See the [current upgrade plan](docs/2026-10-17-global-object-graph-and-text-impact-upgrade.md) and [actual cleanup receipt](docs/audits/2026-10-24-cleanup/README.md). Obsidian internal iteration remains paused.

The [integration section has been restructured](docs/2026-10-17-global-object-graph-and-text-impact-upgrade.md#正式系统接入与开发数据重建方案2026-10-24): A1-A3 retire obsolete paths and fix score/date/context boundaries before F4-F6 formal integration; U1-U2 simplify the presentation, then F7 restores scheduling. This is a plan, not an implementation claim. The 06:56 audit also found legacy POST/write paths and context-key/date issues, not just redundant read-only tools.

V2 covers:

- Choice-based market sector catalog and sector facts;
- source auditing and historical data quality coverage;
- market universe, market breadth, market environment, and daily closeout;
- domain and theme monitoring;
- chain opportunity scoring and explainable evidence;
- stock scores, Alpha evidence, and trade signals;
- daily research briefs, research events, baskets, and T+5/T+10/T+20 settlement;
- anomaly radar and reverse domain discovery;
- point-in-time backtests and historical replay;
- LLM-assisted domain configuration and fact interpretation.

## 项目功能简介汇总

**审视日期：2026-10-24。** 本节从数据分析和金融研究的使用目的整理实际页面与服务，不把代码存在等同于正式运行已验收。当前旧开发领域和派生结果已清理，新领域/图谱待重建；下表描述已有能力，不保证此刻每个页面都有研究结果。本轮仅更新说明，未删除或合并业务功能。

### 产品解决什么问题

Serendipity把“发生了什么、可能影响谁、依据是什么、之后表现如何”串成一条可追溯的研究流程。评分用于排序与辅助比较，不是收益预测、买卖指令或自动交易；文本推演与可观测事实分开保存。

| 实际入口 | 主要模块 | 用户得到什么 | 适合何时使用 |
| --- | --- | --- | --- |
| **今日工作台** | 今日总览、市场状态、领域观察 | 市场环境、行情快照、当前领域简报和重点变化 | 每日先看摘要，定位需要进一步研究的对象 |
| **领域研究** | 领域监控、题材详情、领域配置 | 产业链、题材阶段/评分、节点机会、个股映射和对象文本影响 | 持续观察已关注方向，或主动建立研究领域 |
| **研究跟踪** | 研究项目、结算处理、横向比较、个股研究、信号归因 | 研究假设、固定篮子、观察点、区间收益/回撤、个股事实与Alpha解释 | 留下当时的研究依据，再检查实际表现 |
| **市场发现** | 异动雷达、候选协同 | Choice板块异动排名、候选依据及反向领域创建 | 从市场变化发现尚未关注的研究方向 |
| **回测复盘** | 回测运行、结果分析、归因约束 | 静态篮子历史模拟、基准比较、成本与执行约束、行业/个股归因 | 检查一套明确研究规则的历史表现和局限 |
| **系统管理** | 运行与闭环、数据质量、覆盖与缺口、来源治理、证据审核、数据浏览、全市场板块、口径对照、海外事实 | 更新任务、质量诊断、定向修复、来源/模型及证据治理工具 | 管理与排障；不要求普通用户逐项运行这些工具 |

主导航是**5个用户入口＋1个系统管理入口**。每日简报归入今日工作台，个股研究归入研究跟踪；历史回放是管理/验证能力，不是另一个主导航入口。页面中的“领域、题材、节点、个股”也不是四套独立产品，而是同一研究过程的不同观察粒度。

```mermaid
flowchart LR
    A[市场发现：异动与候选] --> B[统一领域创建流程]
    U[领域研究：主动创建] --> B
    B --> C[产业链配置与标准对象图谱]
    C --> D[日常数据更新与分析]
    D --> E[今日工作台：简报与变化]
    E --> F[领域与个股研究：查看依据]
    F --> G[研究跟踪：假设与篮子]
    G --> H[结算复盘：实际表现]
    G --> I[回测复盘：规则历史模拟]
    M[系统管理：编排与质量治理] -.-> B
    M -.-> D
```

**阅读路径：** 先看简报发现变化，再进入对象查看依据，值得持续观察的内容形成研究项目，最后用实际结算和历史模拟检验，而不是依次点击所有评分和管理按钮。图中研究反馈由用户评估，不自动改写模型首次成功判断。

### 功能背后的计算与数据层

| 能力层 | 主要输入 | 主要产出 | 责任边界 |
| --- | --- | --- | --- |
| 源事实与点时宇宙 | 行情、财务、估值、资金、证券状态、Choice板块、新闻/政策、海外序列、日历 | 带来源/实际时间的事实、成员与覆盖记录 | 数据是观测，不把配置推演当作已核实事实；不同来源权限不保证相同 |
| 领域配置与研究产业链 | 用户偏好、主动定义或异动候选、生成资料 | YAML、链JSON、本链研究视角及显式个股映射 | 两个创建入口共用生成/校验/后处理；配置不直接等于新闻已经确认关联 |
| 全局标准对象图谱 | 节点本质定义、业务资料、公司自身资料 | 身份、增量母画像、索引、业务关系、领域节点绑定和发布版本 | 同一本质对象复用身份、保留各链研究视角；同名不等于同物，结构分组不强造对象 |
| 新闻与文本解析 | 有效采集窗口内的材料、保留原文、冻结事件画像及发布图谱 | 多通道逐轮筛选（含JEV）、唯一新闻—对象对精读、A/B关联和逐项影响 | 筛选不是最终关联；精读给基础判断和依据，不承担完整深度研究 |
| 市场与宏观解释 | 权重节点目录、适用新闻、市场/资产暴露 | 共享市场影响、方向、机制、条件与限制 | 与普通对象影响并列消费，不将一次宏观事件无限扩散或复制成每只股票的直接事实 |
| 基础量化分析 | 行情/财务等事实、产业链配置、可用结构化事件及既有权重规则 | 市场环境、题材及阶段、节点机会、个股规则分、动作信号 | 各分数回答不同问题；不是独立证据票数，也不应直接相加 |
| 研究与绩效验证 | 当时研究记录、篮子、后续价格、基准和执行假设 | T+5/T+10/T+20等结算、收益/回撤、归因、比较和研究报告 | 研究结算检查已记录样本；回测模拟规则，两者不能互相替代或当独立重复样本 |
| 编排、治理与知识输出 | 任务状态、覆盖/异常、已确认资料及知识变更集 | 日闭环、有限重试/修复、审计、受控Vault输出 | 管理工具服务主流程；Vault输出是外接能力，当前不自动执行内部迭代 |

```mermaid
flowchart TB
    S[外部数据源：能力与权限边界] --> F[系统事实层：SQLite与原文归档]
    C[用户研究产业链与配置] --> O[全局标准对象：身份与母画像]
    O --> B[显式绑定：标准对象与本链节点]
    F --> Q[量化分析：环境、题材、节点、个股、信号]
    C --> Q
    F --> N[源解析与事件画像]
    N --> R[多通道逐轮筛选：包含JEV语义通道]
    O --> R
    R --> T[唯一对象对精读与首成功冻结]
    T --> P[标准文本关联与逐项影响]
    B --> V[只读映射：各研究对象消费]
    P --> V
    N --> W[市场与宏观共享解释]
    Q --> UI[研究页面与每日简报]
    V --> UI
    W --> UI
    UI --> K[有价值资料的受控知识输出]
    K -. 当前暂停推进 .-> VA[Obsidian个人知识库与内部研究迭代]
```

**图中没有“文本影响直接加到量化总分”的箭头。** 当前新标准文本链返回方向、关联强弱、机制、依据和限制，`numeric_evaluation=not_configured`；共享宏观通道不作数值投资评分。旧文本加减分已退出默认量化调用，不能把旧影子/灰度接口当作新链已完成评分融合。

多通道不只发生在首次入口，各轮合法横向/纵向目标均装配名称、业务、原文/事件向量及已有关系的线索，JEV承担其中的语义筛选；不是所有通道同时命中才放行，也不是每轮全图重新扫描。词法/向量未命中不等于不相关，相似度不等于关联概率，最终关联仍由精读确认。

普通对象精读按A/B口径：A为合理的产业、逻辑、情绪或题材传导；B为给定资料中有确定性事项支持。两项满足为强关联，只满足一项为普通关联，两项均不满足则不关联，必要资料根本无法判断时保持未决。强关联不代表利好、影响强或盈利已兑现，缺少B支持也不等于存在负面影响。同一对象可同时保留多则正负新闻，同一则新闻也可有独立的相反后果。

两图使用Mermaid；阅读器不支持时，上述功能表和文字流程仍提供同样的职责说明，不依赖HTML样式块。

**复用与时间规则：** 多条召回路径合并到唯一新闻—标准对象对，首次成功精读冻结；后续日期读取结论而不每日重判。当前新链按发布时间计算影响年龄，但新的数值衰减/合成分尚未配置；解释/准入时间决定结果何时可见，不能将后来解释倒签到历史。新增对象可对留存原文补匹配。相同母对象的多个产业链节点完整引用其结果，按标准对象/影响ID去重；不沿母对象其他上下级关系再推断绑定。公司自身影响不因属于某行业而自动继承。

**系统与Obsidian：** Serendipity负责日常数据、关联、基础解释、量化分析和研究跟踪；SQLite/归档保存机器可查询事实、原文及记录。Obsidian是选择性接入的进阶个人知识库，负责资料整理和后续深入研究，不是全量新闻第二份库，也不是另一套在线评分数据库。两者各自闭环、受控连接；相关输出/变更集代码存在，不代表新图谱接入后的知识迭代已完成，当前仍暂停推进。

### 功能是否多余：本轮审视结论

判断标准不是模块数量，而是**是否回答独立研究问题、是否有独立输入/作用域、是否只是重复计算或展示**。以下为待讨论建议，不是本轮已执行的功能调整，也不是经过收益检验的有效性结论。

| 范围 | 观察与风险 | 建议 |
| --- | --- | --- |
| 今日工作台与领域研究 | 两处都能显示领域摘要、产业链机会和题材；用户可能在多个位置反复看同一细节 | 保留摘要入口，详细分析集中领域/个股页；复用相同业务口径，不再增加平行看板 |
| 个股基础分、事实分、Alpha分 | `compute_stock_score`、`compute_stock_fact_score`、`compute_stock_alpha_score`仍并存；动量、财务、资金等因子交叉，基础分与Alpha还有相近的输出命名 | **优先审查收敛**：事实分作为基础评价、Alpha保留研究上下文差异；基础旧规则分列为退役候选，先查消费者再决定，不能三分相加 |
| Alpha与题材纯度 | Alpha是规则筛选分，不是已验证的统计超额收益；当前映射可产生纯度90的代理值，映射本身不证明主营占比或盈利暴露 | 明示“规则分/代理依据”，不宣传收益预测或把映射数量当基本面证据；代理输入需单独审视 |
| 热度、主线、阶段、瓶颈、产业链机会 | 层级和用途不同，但可能复用同一行情/供给因素；瓶颈还参与部分题材/机会评价 | 保留分析层次，默认呈现少量主结论，其余因子展开；同源因素不能视作多份独立验证，不能总分再叠总分 |
| 数据质量与投资吸引力 | 基础/事实规则分中含质量因素；数据缺失可能被误读为公司差、低风险或中性事实 | 数据质量应显著单列，显示可用性与例外；是否退出收益倾向总分需另行确认，不在本轮改权重 |
| 研究结算、比较与策略回测 | 都展示收益，但分别面向已记录假设、样本横比、规则模拟；重叠篮子/期限不是独立统计样本 | 保留能力，共用收益/基准/成本定义；简化重复图表，研究样本不足时不作稳定有效性承诺 |
| 日闭环、初始化、暖机、补数与单步重算 | 部分底层步骤相同，但正常运行、首次准备、故障定向修复的范围不同 | 日常只需统一闭环；底层专项工具留管理诊断，不要求用户逐按钮执行，也不额外创建一套调度框架 |
| 质量总览、缺口台账、来源审计、就绪检查 | 都能出现红黄状态，但分别说明覆盖、待处理动作、源能力、当前对象输入，容易被误认为四次故障 | 保留底层职责，统一呈现同一问题的主状态和处理入口；确诊个股边界不再重复污染全市场状态 |
| 旧文本旁路/影子/灰度及催化预览工具 | 默认量化已撤部分旧注入，但06:56补审确认旧族仍有POST计算及候选/启用/发布写入口，另有受控简报/信号消费者；旧催化仓储也依赖旧关系 | 按A1整体退役活动路径，同步撤依赖的旧数值因子/版本而非只藏菜单；知识出处保护。该方案尚未实施，不把旧结果当新输入 |
| 简报评论、研究AI报告与知识综合 | 都是LLM文本产物，但服务“当日摘要、具体样本复盘、长期知识迭代”的不同时间尺度 | 保留用途区别，按需生成并复用已有事实/结论；不对同一新闻在各报告中重新作独立关联判断 |

**当前施工安排：** A1—A3已落地，两领域联合图已发布，8篇新闻消费完成。当前暂停全量新闻匹配，转入F5量化输入审计与派生计算、F6消费验收，再推进U1/U2展示收口；不启动自动调度或原文清理。核心研究职责保留，文本数值融合和Obsidian内部迭代后置。详见[完整方案](docs/2026-10-17-global-object-graph-and-text-impact-upgrade.md)。

核查入口：[导航与个股页面](frontend/src/main.tsx)、[页面模块](frontend/src/features/)、[个股评分实现](backend/app/scoring/explainable.py)、[评分接口与上下文](backend/app/api/scores.py)、[题材分析](backend/app/themes/service.py)、[节点机会](backend/app/themes/opportunities.py)、[日闭环](backend/app/scheduler/runs.py)、[新文本只读映射](backend/app/news_policy/projections.py)、[旧证据接口](backend/app/api/evidence.py)、[知识层](backend/app/knowledge/)。本次是代码/文档静态审视，不是新领域实跑或策略收益验收。

## Layout

```text
v2/
  backend/   FastAPI service, repositories, scoring, schedulers, and tests
  frontend/  React + Vite + TypeScript application
  db/        SQLite schema
  scripts/   V2 operational and backfill scripts
  output/    local generated reports and audit outputs
```

The V2 SQLite database is created at `data/serendipity_v2.db`.

## Local Start

From the repository root, install the shared Python dependencies and initialize the schema:

```powershell
pip install -r requirements.txt
python -c "from v2.backend.app.db.connection import init_db; init_db()"
```

Start the backend:

```powershell
cd v2/backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8703
```

In a second terminal, start the frontend:

```powershell
cd v2/frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`. The Vite development server proxies `/api` to `http://127.0.0.1:8703`.

Backend health check:

```text
http://127.0.0.1:8703/api/v2/health
```

## Main Data Flow

```text
source audit
  -> Choice catalog and market universe
  -> market breadth and environment
  -> theme/stage/chain/signal snapshots
  -> daily research brief
  -> research event and basket
  -> T+5/T+10/T+20 settlement
  -> evidence, comparison, and conclusion feedback
```

The forward and reverse domain paths share the same domain and chain contract. The reverse path adds anomaly evidence and candidate-specific preferences before formal validation.

## Data Boundaries

1. Source facts are observations from external data sources.
2. Point-in-time snapshots freeze what was known on a trading date.
3. Derived records contain scores, signals, research events, settlements, backtests, and explanations.

The history coverage must be read from the authoritative trading calendar and each fact domain's coverage records, not a fixed README end date. Historical replay must use only facts whose observation time is visible at the replay date. Confirmed empty observations and non-retryable individual stock exceptions are recorded explicitly rather than treated as universal source failures.

## Configuration

- Environment variables: repository root `.env`, based on `.env.example`.
- LLM routing: `config/llm_routing.yaml`.
- V2 schema: `v2/db/schema.sql`.
- Data source adapters: `v2/backend/app/data_sources/` and related repositories.

Never commit API keys or local databases to version control.

## Operational Scripts

Important scripts are split by responsibility:

- `v2/backend/scripts/`: Choice probes, source audits, imports, backfills, and source cutover checks.
- `v2/scripts/`: market-universe updates, history-state backfill, historical materialization, and quality scans.

Use `--help` before running a script that writes data. Write operations should be executed only after the corresponding audit or dry run passes.

## Tests and Build

Backend tests:

```powershell
cd v2/backend
python -m pytest
```

Frontend type-check and production build:

```powershell
cd v2/frontend
npm run build
```

The backend test suite is the contract for data normalization, source boundaries, quality gates, scoring, research settlement, and scheduler behavior. Frontend build failure is a release blocker.

## Current Limits

- News history depends on the source's historical retrieval capability.
- Some financial fields can remain isolated as individual exceptions even when the market-level workflow is usable.
- Order-level data and machine-learning parameter fitting are future extensions, not prerequisites for the current workflow.
- A `partial` result is intentionally visible with its evidence; it is not silently promoted to `passed`.

## 专用研究运行环境

研究后台、现有本地QDC和受控执行使用项目根目录的独立 `.venv`，不替代上面的全业务V2、新闻或V1宿主入口。支持Windows x64 / Python 3.13；安装清单固定全部解析版本，环境不继承宿主site-packages。首次安装（仓库根目录；已有`.venv`不得覆盖）：

```powershell
if (Test-Path .venv) { throw '已有环境，请先核查，禁止覆盖' }
& C:/veighna_studio/python.exe -m venv .venv
& ./.venv/Scripts/python.exe -m pip install --only-binary=:all: --cache-dir _tmp/runtime-deploy/pip-cache -r v2/backend/requirements-research.txt
& ./.venv/Scripts/python.exe -m pip check
./start_research_lab.ps1 -CheckOnly
./start_research_lab.ps1
```

唯一研究服务入口为根目录`start_research_lab.ps1`：固定项目解释器，先验证真实SDK导入，再在`127.0.0.1:8704`运行现有API。`-CheckOnly`不启动队列、不领取研究任务、不调用模型。正常启动会按现有授权处理研究队列，不是只读验收命令。全业务入口及前端现有8703代理保持原样；8704是独立后台接口，未切换前端代理。

研究worker及其直接消费/维护入口在任何领取/发送之前验证DeepAgents、LangChain、SQLite checkpoint、Pydantic和PyArrow；缺失/错误版本明确报部署阻断，不改派角色或回退旧循环。受控`-I`子进程沿用`sys.executable`和同一Pydantic。研究SDK的LangSmith tracing禁用，模型只沿现有授权transport发送；安装SDK供应商依赖不授权调用其服务。

此环境不包含新闻本地CUDA/embedding模型栈、AkShare/YFinance适配器及外部Choice SDK/Excel安装，不支持用它替换现有新闻/源数据宿主。API构造通过只证明导入，不代表这些业务可运行；本次无真实模型、数据源或研究计算验收。本地QDC/受控文件能力仍遵循原有准入与授权，不自动扫描数据。

团队owner/专员直接付费API也在新预留之前执行同一部署检查；已成功原回件读取及未知原票状态核查先执行，缺SDK不会阻止原票对账或触发重发。原预留首次发送恢复入口同样先验证SDK。此范围不扩展为一般HTTP或新闻入口的硬依赖。

Windows的标准venv启动器会另起解释器进程；受控执行沿用CPython multiprocessing的venv启动模式，直接调用相同基础解释器并由平台设置`__PYVENV_LAUNCHER__`，保持子进程身份/包路径为项目`.venv`。不继承外部launcher标记，不改变`-I`、GO闸门、Job单进程、内存或时限；不创建symlink环境、不使用依赖overlay。
