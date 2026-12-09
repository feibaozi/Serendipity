# V2 交付版功能保全审计清单

**对应方案：** [2026-09-21-v2-delivery-information-architecture-plan.md](./2026-09-21-v2-delivery-information-architecture-plan.md)  
**审计日期：** 2026-09-21  
**状态：** Task 0、Task 1、Task 2、Task 3、Task 4、Task 5.1、Task 6.1、Task 6.2、Task 6.3、Task 7.1、Task 7.2、Task 8.1-8.23、Task 9、Task 10、Task 11 已完成；进入交付封版

## 1. 审计范围

本清单覆盖 V2 前端的：

- 一级页面和二级页面；
- 页面组件及其主要交互；
- 写入型动作和后台任务；
- 领域、日期、题材、研究事件、个股和回测上下文；
- 主要 API 调用边界；
- 跨页面跳转；
- 当前应隐藏但不能删除的管理员能力。

核心代码入口：

- `v2/frontend/src/main.tsx`
- `v2/frontend/src/api/client.ts`
- `v2/frontend/src/components/`
- `v2/backend/app/api/`

## 2. 当前基线

执行命令：

```powershell
cd v2/frontend
npm run build
```

结果：通过。

- TypeScript 编译通过；
- Vite 生产构建通过；
- 2392 个模块转换成功；
- 当前仅有既有的大 chunk 体积警告，不作为本次导航施工阻断。

基线约束：页面重构后必须再次通过同一命令，且不得新增 TypeScript 错误。

## 3. 交付版页面映射

| 目标入口 | 目标子页面 | 当前来源 | 必须保留的能力 |
|---|---|---|---|
| 今日工作台 | 今日总览 | `workspace/overview` | 市场环境、市场快照、公共事实、领域摘要、每日简报 |
| 今日工作台 | 市场状态 | `workspace/market` | 市场环境、宽度/快照、来源与事实依据 |
| 今日工作台 | 领域观察 | `workspace/domain` | 领域选择、新闻政策、题材、产业链、催化、信号 |
| 领域研究 | 领域监控 | `domains/monitor` | 领域概览、产业链机会、节点详情、瓶颈与历史趋势 |
| 领域研究 | 题材详情 | `domains/themes` | 题材评分、阶段、催化、个股映射、研究推送 |
| 领域研究 | 领域配置 | `domains/config` | LLM 对话、YAML/Chain JSON、校验、保存、初始化状态 |
| 研究跟踪 | 研究项目 | `research/projects` | 研究事件、项目产业链、解释层、AI 报告、收益曲线 |
| 研究跟踪 | 结算处理 | `research/settlement` | T+5/T+10/T+20、样本成熟度、批量结算、动作信号复盘 |
| 研究跟踪 | 横向比较 | `research/comparison` | 题材/领域/识别模式比较、稳定性、统计显著性 |
| 市场发现 | 异动雷达 | 当前 `sources/discovery` | 扫描、排序、行展开、异动证据、资金与新闻证据 |
| 市场发现 | 候选协同 | 当前 `MarketDiscoveryPanel` 内部 | 生成候选、偏好、LLM 修订、Chain JSON、质量闸门、治理 |
| 回测复盘 | 回测运行 | `backtest/run` | 宇宙快照、日期、准入、成本、约束、执行 |
| 回测复盘 | 结果分析 | `backtest/result` | 净值、收益、风险指标、历史结果、历史信号回放 |
| 回测复盘 | 归因约束 | `backtest/attribution` | 行业归因、行业曲线、订单事实、执行约束 |
| 系统管理 | 每日运行 | 当前 `sources` 的每日更新区 | 一轮全市场闭环、核心单日更新、任务进度 |
| 系统管理 | 任务与验收 | 当前灰度验收和任务区 | 阶段状态、连续运行评估、重试、修复 |
| 系统管理 | 数据质量 | 当前历史质量和缺口区 | 覆盖矩阵、源事实质量、派生质量、缺口修复 |
| 系统管理 | 数据资产 | 当前数据浏览/全市场板块/口径对照 | 原始记录浏览、Choice 目录、成员、板块行情、口径对照 |
| 系统管理 | 来源治理 | 当前来源审计/探针/基线区 | 来源能力、跨源探针、主源基线、审计证据 |
| 系统管理 | 领域治理 | 当前领域管理和初始化入口 | 已加载领域、结构校验、初始化验收、治理动作 |
| 系统管理 | LLM 配置 | 当前 LLM 配置入口 | 路由、模型、调用状态、错误信息 |

## 4. 主要用户交互保全清单

### 4.1 今日工作台

必须保留：


- 切换当前领域；
- 选择每日简报日期；
- 刷新每日简报；
- 生成/读取领域每日短评；
- 打开题材、产业链节点、催化事件和信号复盘；
- 从简报预览或推送研究事件；
- 点击公共市场数据进入个股研究；
- 展开公共事实依据和来源证据。

主要 API：

```text
fetchMarketSnapshot
fetchMarketEnvironment
fetchDailyResearchBrief
fetchDailyBriefComment
generateDailyBriefComment
fetchNewsPolicyFeed
fetchCatalystEvents
fetchLatestMarketSnapshotEvidence
fetchLatestNewsPolicyEvidence
```

### 4.2 领域研究

必须保留：

- 领域切换；
- 领域总览和产业链机会；
- 产业链节点选择与事实覆盖；
- 题材列表和题材详情；
- 题材评分历史和阶段历史；
- 题材证据保存；
- 个股映射和个股研究入口；
- 研究日期选择；
- 预览研究事件、推送研究事件；
- LLM 多轮领域配置；
- 配置预览、保存和初始化验收。

主要 API：

```text
fetchDomains
fetchDomainOverview
fetchDomainThemes
fetchThemeDetail
fetchThemeScoreHistory
fetchThemeStageHistory
fetchChainOpportunities
fetchChainOpportunityHistory
fetchChainOpportunityFactCoverage
previewDomainConfig
saveDomainConfig
sendDomainWizardChat
fetchDomainInitializationStatus
createDomainInitializationRun
createThemeResearchEvent
fetchThemeResearchPreview
```

### 4.3 研究跟踪和个股详情

必须保留：

- 研究事件列表和选择；
- 研究事件详情、项目产业链和评分解释；
- 相关案例、观察点和 AI 报告；
- AI 报告反馈；
- 收益曲线、个股归因和动作信号；
- T+5/T+10/T+20 单笔和批量结算；
- 结算成熟度和结论可用性；
- 题材、领域、识别模式和稳定性比较；
- 个股代码/名称严格搜索；
- 个股画像、评分、事实分、Alpha、动作信号和证据保存；
- 从个股详情返回研究事件。

主要 API：

```text
fetchResearchEvents
fetchResearchEvent
fetchResearchEventChain
fetchResearchEventExplanation
fetchResearchReviewSummary
fetchResearchSimilarCases
fetchResearchObservationPoints
fetchResearchEventAiReport
generateResearchEventAiReport
submitResearchEventAiReportFeedback
fetchResearchSampleReadiness
settleResearchEvent
fetchResearchComparison
fetchResearchDomainComparison
fetchResearchRecognitionComparison
fetchResearchComparisonMatrix
fetchResearchEventComparison
fetchResearchStabilitySummary
searchStockBasic
fetchStockProfile
fetchStockScore
fetchStockFactScore
fetchStockAlphaScore
fetchStockTradeSignal
fetchStockTradeSignalReview
fetchTradeSignalReviewSummary
fetchTradeSignalReviewCohorts
```

个股不再作为一级导航，但必须保留三类入口：领域题材映射、研究/信号归因、顶部全局搜索。

### 4.4 市场发现

必须保留：

- 选择扫描日期和板块类型；
- 设定排名数量上限；
- 扫描异动板块；
- 展开单条异动详情；
- 查看板块、资金、新闻/催化和历史证据；
- 生成单板块候选或联合候选；
- 选择候选偏好；
- 在原页面完成 LLM 修订；
- 自动回填标准产业链 JSON；
- 查看正式配置校验结果；
- 通过、保留或拒绝候选。

主要 API：

```text
createMarketDiscoveryAnomalyRun
fetchMarketDiscoveryAnomalySnapshots
fetchMarketDiscoveryAnomalySnapshot
fetchMarketDiscoveryHistoricalEvaluation
fetchMarketDiscoveryHistoricalComparison
createMarketDiscoveryCandidate
createMarketDiscoveryJointCandidate
fetchMarketDiscoveryCandidates
fetchMarketDiscoveryCandidate
fetchMarketDiscoveryCandidateCollaboration
fetchMarketDiscoveryCandidateValidation
sendMarketDiscoveryCandidateChat
governMarketDiscoveryCandidate
```

### 4.5 回测复盘

必须保留：

- 选择严格宇宙快照；
- 选择回测结束日、成本和执行约束；
- 查看准入条件和覆盖率；
- 执行回测；
- 查看净值、收益、风险指标和历史运行；
- 查看行业归因、行业曲线和订单事实；
- 执行历史信号回放；
- 查看严格输入门槛、评分联动、T+5/T+10/T+20 和统计显著性。

主要 API：

```text
fetchUniverseCoverage
fetchUniverseScope
fetchBacktestReadiness
executeStaticBacktest
fetchStaticBacktests
fetchStaticBacktest
fetchBacktestAnalytics
fetchBacktestIndustryAttribution
fetchBacktestIndustryCurve
fetchHistoricalReplayReadiness
fetchHistoricalThemeV2Readiness
createHistoricalThemeV2BatchRun
createHistoricalAnalysisMaterializationBatchRun
fetchHistoricalScoringLinkageReplay
fetchHistoricalResearchEventLinkage
```

## 5. 管理功能保全清单

以下功能从用户侧移出，但本轮不得删除：

| 管理分组 | 保留能力 |
|---|---|
| 每日运行 | 一轮全市场闭环、单日核心更新、每日宇宙更新、闭环简报读取 |
| 任务与验收 | 任务进度、阶段详情、灰度验收、连续运行评估、重试和修复 |
| 数据质量 | 官方交易日历、历史质量、覆盖矩阵、个股日线、财务、新闻、派生快照 |
| 数据资产 | 数据浏览器、Choice 目录、板块成员、板块日行情、Canonical 结果 |
| 来源治理 | 来源审计、来源能力矩阵、第二源探针、主源基线、跨源报告 |
| 缺口修复 | 行情、财务、市场环境、板块、派生物化和历史状态回填 |
| 领域治理 | 领域列表、配置校验、初始化进度、结构化催化事件、批量审阅 |
| LLM 运维 | 路由、模型、调用错误、缓存参数和连通性 |

管理写入动作包括：

```text
createSchedulerRun / retrySchedulerRun / repairSchedulerRun
createDailyUniverseUpdateJob / resumeDailyUniverseUpdateJob
createCoverageGapJob / runCoverageGapJob / repairHistoryQualityGap
createUniverseBackfillJob / resumeUniverseBackfillJob
createMarketContextAuditJob / createMarketContextRepairJob
createMarketContextSourceProbeJob / approveMarketContextSourceBaselines
createHistoricalThemeV2BatchRun
createHistoricalAnalysisMaterializationBatchRun
createDomainInitializationRun
```

这些动作必须保留在管理员页面，不得因页面迁移而在用户侧重复暴露。

## 6. 跨页面上下文清单

| 来源 | 目标 | 必须保留的上下文 |
|---|---|---|
| 今日工作台题材 | 领域研究题材详情 | `domain_id`、`theme_id`、`snapshot_date` |
| 今日简报题材 | 研究跟踪 | `domain_id`、`theme_id`、`snapshot_date` |
| 题材详情推送 | 研究项目 | `domain_id`、`theme_id`、`event_date` |
| 产业链节点 | 领域研究节点详情 | `domain_id`、`node_id`、`snapshot_date` |
| 研究事件 | 个股归因 | `research_event_id`、`domain_id`、`theme_id`、`event_date`、`horizon_days` |
| 研究事件个股 | 个股详情 | 上述研究上下文 + `symbol` |
| 动作信号 | 研究跟踪/个股归因 | `domain_id`、`theme_id`、`signal_date`、`symbol` |
| 回测历史运行 | 回测结果/归因 | `run_id`、`snapshot_id`、`end_date` |
| 异动候选 | 候选协同 | `snapshot_id`、`candidate_id` |

页面切换只读这些参数，不得因为导航触发写入、补数、评分、回测或 LLM 请求。

## 7. 迁移风险清单

| 风险 | 位置 | 影响 | 施工控制 |
|---|---|---|---|
| 页面状态和请求集中 | `main.tsx` | 拆分时 props 或 `useEffect` 丢失 | 先壳层、后真实边界、最后拆文件 |
| 数据源内部功能过多 | `DataSourcesPanel` | 异动/回放/质量入口遗漏 | 先按第 5 节清单逐项迁移 |
| 个股上下文依赖研究事件 | `StockPanel` 与 `pickStock` | 返回后丢失事件筛选 | 保留 URL 上下文和返回函数 |
| 后台任务持续轮询 | `main.tsx` 管理状态 | 离开页面后误判任务失败 | 任务状态由系统管理统一读取 |
| 多个日期语义混用 | 工作台、回放、管理页 | 读错日期数据 | 页面顶部明确标注日期类型 |
| 写入动作被误触发 | 全局回调 | 数据重复或污染 | 页面切换和详情展开必须只读 |
| 旧新导航值并存 | `ViewKey`/`SectionKey` | 维护两套分支 | 一次性更新内部引用，不保留兼容分支 |

## 8. Task 0 完成判断

已完成：

- 当前组件和主要页面已盘点；
- 用户侧五条主路径已映射；
- 系统管理功能已单独登记；
- 个股、异动雷达、历史回放已补充明确去处；
- 主要 API、写入动作、任务动作和跨页上下文已记录；
- `npm run build` 已通过，建立重构前基线。

下一步：进入方案文档的 Task 1，施工页面壳层和交付版导航契约。Task 1 不改后端 API、数据库、评分、回测和数据任务逻辑。

## 9. Task 1 实施记录

已完成的代码调整：

- `ViewKey` 已切换为 `workspace / domain / research / discovery / backtest / admin`；
- 一级导航标签已切换为“今日工作台、领域研究、研究跟踪、市场发现、回测复盘、系统管理”；
- 个股研究和信号归因已纳入研究跟踪的二级页面；
- 异动雷达已获得市场发现入口；
- 数据源工作台已挂到系统管理入口；
- 内部 `setView`、URL 生成和跨页跳转引用已统一更新；
- 业务 API、数据库、评分、结算、回测和任务编排未修改。

自动验证：

```text
npm run build 通过
旧 domains/stocks/sources ViewKey 引用：0
```

待人工验证：

- 一级导航逐项点击后页面内容是否正确；
- 领域题材到研究跟踪、个股详情的跳转；
- 异动雷达和系统管理入口是否可打开；
- 刷新页面后 `view/section/domain_id/theme_id/research_event_id` 上下文是否保持；
- 页面切换是否没有触发写入请求。

## 10. Task 2 实施记录

已完成的代码调整：

- 新增统一 `PageContextBar`；
- 页面壳层现在按“一级标题 → 当前上下文 → 二级导航 → 主内容”排列；
- 上下文栏显示当前页面、当前领域/范围和日期语义；
- 回测显示“回测截止日”，研究跟踪显示“事件/观察日”，其他用户页面显示“分析日期”；
- 窄屏下上下文栏支持横向滚动，不压缩主体内容；
- 没有移动现有业务组件，没有修改 API 或写入逻辑。

自动验证：

```text
npm run build 通过
Vite 开发服务器：http://127.0.0.1:5173/
```

浏览器验收状态：

由于当前设备对 Codex 内置浏览器访问 `127.0.0.1` 存在已保存的权限阻断，自动浏览器验收无法执行，未尝试绕过。需要用户在本机浏览器中检查：

1. 左侧是否出现六个交付版入口；
2. 页面标题下是否出现当前页面、当前领域/范围和日期上下文栏；
3. 进入领域研究、研究跟踪、市场发现、回测复盘和系统管理后，页面没有白屏；
4. 切换一级入口不会发起写入任务；
5. 研究事件和个股上下文仍能正常跳转。

## 11. Task 3.1 实施记录

已完成的代码调整：

- 工作台和领域研究页面的领域选择器已收口到统一页面上下文栏；
- 领域监控、题材详情、领域配置和工作台领域观察不再在内容区重复渲染领域选择器；
- 工作台的“市场状态”不显示无关的领域控件；
- 工作台公共市场区和领域研究区使用显式页面白名单进行条件渲染；
- 新增上下文栏控件样式，窄屏下允许控件随上下文栏滚动，不遮挡主内容；
- 未修改业务 API、数据请求、评分、写入和任务编排。

自动验证：

```text
npm run build 通过
/api/v2/health 通过
/api/v2/domains 通过
/api/v2/research/events 通过
/api/v2/data-sources/audit/latest 通过
/api/v2/market/snapshot 通过
/api/v2/backtests/static 通过
/api/v2/scheduler/status 通过
```

待人工验证：

1. 进入“领域研究 → 领域监控、题材详情、领域配置”，确认顶部只有一个领域选择器；
2. 切换领域后，三个子页面的数据和上下文栏名称同步变化；
3. 从今日工作台或研究事件跳入领域研究后，原有领域和题材上下文不丢失；
4. 浏览器缩放 80%、100%、125% 时，上下文栏不遮挡二级导航和主内容。

## 12. Task 4.1 实施记录

已完成的代码调整：

- 研究项目详情默认保留事件来源、产业链、结算状态、决策摘要和收益结果；
- 相似案例、观察点、评分解释、AI 报告和对应信号日组合统一放入可折叠的“深入复盘证据”区；
- 详情摘要跳转会自动展开所属折叠区；
- 未修改研究 API、结算逻辑、收益口径和个股上下文。

自动验证：

```text
npm run build 通过
/api/v2/health 通过
git diff --check 通过
```

待人工验证：

1. 进入“研究跟踪 → 研究项目”，确认详情页默认高度明显收敛；
2. 展开“深入复盘证据”，确认相似案例、观察点、解释、AI 报告和信号日组合均可见；
3. 点击决策摘要中的“对应信号日组合”入口，确认折叠区自动展开并定位；
4. 切换“结算处理、横向比较、个股研究、信号归因”，确认各子页面仍可访问。

## 13. Task 4.2 实施记录

已完成的代码调整：

- 研究项目、结算处理、横向比较顶部增加“当前研究范围”提示条；
- 提示条读取现有研究筛选状态，显示领域、题材、动作、日期区间和结算周期；
- 研究页面上下文日期优先读取 `researchFilters.snapshotDate`，避免显示错误的工作台日期；
- 个股研究和信号归因继续使用原有个股上下文卡片，避免重复展示。

自动验证：

```text
npm run build 通过
/api/v2/health 通过
/api/v2/research/events 通过
/api/v2/research/comparison 通过
git diff --check 通过
```

待人工验证：

1. 在“研究跟踪 → 结算处理/横向比较”改变已有筛选条件，确认顶部范围提示同步变化；
2. 进入“个股研究/信号归因”，确认不出现重复的研究范围提示条；
3. 使用历史信号日进入研究跟踪，确认顶部日期使用信号日而不是工作台日期；
4. 在窄屏下确认范围标签可以换行，不遮挡二级导航和内容。

## 14. Task 4.3 实施记录

已完成的代码调整：

- 研究事件选择状态新增 URL 参数 `research_event_id`；
- 页面刷新时按 URL 恢复研究事件，若事件不存在才回退到最新事件；
- “返回信号复盘”保留原研究事件上下文；
- 从每日简报、题材详情新建研究入口时清理旧研究事件选择；
- 从顶部全局个股搜索进入个股研究时清理旧研究上下文，避免显示过期信号日；
- 未修改研究 API、收益结算和数据库结构。

自动验证：

```text
npm run build 通过
/api/v2/health 通过
/api/v2/research/events 通过
/api/v2/research/event-comparison 通过
git diff --check 通过
```

待人工验证：

1. 在“研究跟踪 → 研究项目”选择一条事件，复制当前 URL 并刷新，确认仍是同一事件；
2. 从事件详情点击“查看个股”，再点击个股页的“返回信号复盘”，确认回到原事件；
3. 从每日简报或题材详情新建/打开研究，确认不会显示上一条事件的详情；
4. 确认 URL 中保留 `research_event_id`、`domain_id`、`theme_id` 和 `snapshot_date`。

## 15. Task 5.1 实施记录

已完成的代码调整：

- 删除系统管理数据源工作台中的重复“异动雷达”标签和渲染分支；
- `MarketDiscoveryPanel` 增加 `radar/candidates` 页面模式；
- “异动雷达”模式保留扫描、就绪检查、任务进度、异动排名和历史评价；
- “候选协同”模式保留候选日期、候选列表、候选详情、协同修订、正式校验和领域配置入口；
- 顶部市场发现二级导航现在真正控制内容，不再两个标签显示同一整页；
- 市场发现上下文栏不再显示工作台遗留日期，避免日期作用域混淆；
- 未修改后端 API、数据库、评分、阈值和候选生成规则。

自动验证：

```text
npm run build 通过
/api/v2/health 通过
/api/v2/research/events 通过
/api/v2/research/event-comparison 通过
/api/v2/stocks/search?query=平安&limit=3 通过
```

待人工验证：

1. 进入“市场发现 → 异动雷达”，确认可以选择日期、检查当前输入、开始扫描并展开异动详情；
2. 进入“市场发现 → 候选协同”，确认只显示候选日期、候选列表和候选治理内容；
3. 在系统管理中确认数据源工作台不再有“异动雷达”重复标签；
4. 从候选详情继续发送协同意见、执行正式校验和创建领域，确认原有流程仍可用；
5. 在 80%、100%、125% 缩放下确认候选操作区和详情区不发生横向溢出。

## 16. Task 6.1 实施记录

已完成的代码调整：

- `BacktestPanel` 在“结果分析”页增加历史评分联动回放只读结果区；
- 展示回放区间、领域、宇宙快照、严格可用日期、题材数、动作信号数、验收状态和阻断原因；
- 复用 `HistoricalLinkageReplayChart` 展示题材评分、阶段分、产业链机会和动作信号数量时间序列；
- 展开区展示逐日状态，不把阻断日期误接入趋势曲线；
- 回放状态由主壳层共享给系统管理和回测复盘，未新增 API 或数据库结构。

自动验证：

```text
npm run build 通过
/api/v2/health 通过
前端 http://127.0.0.1:5173/ 返回 200
```

待人工验证：

1. 在系统管理执行一次“多日历史评分联动回放”；
2. 切换到“回测复盘 → 结果分析”，确认出现同一回放结果；
3. 确认趋势图可切换题材，逐日状态可以展开；
4. 确认阻断原因仍然显示，且回测复盘没有执行/物化按钮；
5. 刷新页面后确认结果按当前前端会话清空，系统管理仍可重新读取和执行，不产生伪造历史结果。

## 17. Task 6.2 实施记录

已完成的代码调整：

- 将 `HistoricalResearchEventLinkage` 从历史质量页局部状态提升到 V2 主壳层；
- `BacktestPanel` 在“结果分析”页增加历史研究事件预览只读区；
- 展示候选数量、领域、区间、宇宙快照、来源口径、未来数据标记和阻断原因；
- 候选明细仅展示前 20 条的识别周期与动作状态，不复制系统管理中的确认、物化和写入操作；
- 未修改研究事件预览 API、数据库结构、确认流程和历史回放执行逻辑。

自动验证：

```text
npm run build 通过
```

待人工验证：

1. 在系统管理的历史质量区域生成一次研究事件预览；
2. 切换到“回测复盘 → 结果分析”，确认出现同一批候选摘要；
3. 展开候选明细，确认只有只读识别周期和动作信息，没有确认写入按钮；
4. 对照系统管理结果，确认区间、来源口径、未来数据标记和阻断原因一致。

## 18. Task 6.3 实施记录

已完成的代码调整：

- `BacktestPanel` 接收系统管理最近一次 `historical_replay` 任务结果；
- “回测复盘 → 结果分析”新增历史信号回放只读摘要；
- 展示回放区间、信号数、成功/部分/缺失日期、结果 ID 和逐日结算状态；
- 仅展示前 30 条逐日明细，不复制系统管理中的开始、重试和写入动作；
- 未修改历史回放 API、任务执行逻辑和数据库结构。

自动验证：

```text
npm run build 通过
```

待人工验证：

1. 在系统管理执行一次“历史信号回放”；
2. 进入“回测复盘 → 结果分析”，确认出现同一任务的区间、信号数和日期状态；
3. 展开逐日明细，确认完成、部分和阻断状态与系统管理一致；
4. 确认回测页没有历史回放的执行、重试或物化按钮。

## 19. Task 7.1 实施记录

已完成的代码调整：

- 系统管理顶部页面由单一“数据源健康”改为“运行与闭环”“数据质量”“来源治理”三个互斥工作区；
- 运行与闭环只包含每日宇宙更新、灰度验收和连续闭环，不包含数据源总览、来源能力基线、数据源推荐或审计明细；
- 数据质量包含历史质量、历史回放入口和历史状态回填；
- 来源治理包含数据源总览、来源能力基线、数据源推荐、数据源审计、第二数据源探针和主源基线；
- 数据浏览、全市场板块、口径对照、数据覆盖与缺口保持独立页面；
- 数据质量推荐动作跨工作区跳转时，先切换目标工作区再滚动到目标区块；
- 未修改任何任务 API、数据库表和回调逻辑。

自动验证：

```text
npm run build 通过
前端 http://127.0.0.1:5173/ 返回 200
后端 /api/v2/health 返回 200
```

待人工验证：

1. 进入“系统管理”，确认默认进入“运行与闭环”，且不出现数据源总览、来源能力基线、数据源推荐或审计明细；
2. 切换“数据质量”，确认只显示历史质量、历史收尾和回填任务；
3. 切换“来源治理”，确认显示数据源总览、来源能力基线、数据源推荐、审计、探针和基线；
4. 分别确认三个工作区原有按钮仍可点击，任务状态和结果仍能刷新；
5. 确认切换工作区后不会重复显示其他工作区的任务卡片。

## 20. Task 7.2 实施记录

已完成的代码调整：

- `DailyUniverseUpdatePanel` 默认显示当前任务、进度、质量摘要和待处理日期；
- 最近任务阶段、历史任务列表移动到可展开的详情区；
- 核心每日灰度记录的最近运行明细改为折叠展示；
- 每日闭环稳定性评估的逐日明细改为折叠展示；
- 未修改任务执行、刷新、重试、审计和评估接口。

自动验证：

```text
npm run build 通过
前端 http://127.0.0.1:5173/ 返回 200
后端 /api/v2/health 返回 200
```

待人工验证：

1. 进入“系统管理 → 运行与闭环”，确认默认先看到当前任务和进度；
2. 展开“查看最近任务阶段与历史记录”，确认历史任务和阶段状态仍存在；
3. 在“核心每日更新灰度记录”展开最近灰度运行明细；
4. 在“每日闭环连续运行”展开逐日评估明细；
5. 任务运行期间确认刷新、重试和继续按钮的禁用规则没有变化。

## 21. Task 8.1 实施记录

已完成的代码调整：

- 新增 `v2/frontend/src/pages/AdminPage.tsx` 作为系统管理页面壳层；
- `main.tsx` 只在管理路由处挂载 `AdminPage`，现有 `DataSourcesPanel` 作为子内容继续运行；
- 本步未调整任务组件、请求编排、数据库或 API。

自动验证：

```text
npm run build 通过
```

后续：继续迁移数据质量和来源治理组件；每一步单独构建验证。

## 22. Task 8.2 实施记录

已完成的代码调整：

- 新增 `v2/frontend/src/components/admin/DailyOperationsPanels.tsx`；
- 迁移核心每日灰度验收、每日闭环连续运行及其局部交互逻辑；
- 新增 `v2/frontend/src/utils/display.ts`，统一跨页面复用的状态和日期显示规则；
- `main.tsx` 保留任务状态和回调编排，不再保留上述两个运行组件的实现。

自动验证：

```text
npm run build 通过
```

下一步：迁移数据质量组件，优先保持 `HistoryQualityPanel` 的输入参数和回调契约不变。

## 23. Task 8.3 实施记录

已完成的代码调整：

- 新增 `v2/frontend/src/components/admin/HistoryStateBackfillPanel.tsx`；
- 迁移历史状态回填任务列表、进度展示、错误提示和断点继续按钮；
- 复用 `utils/display.ts` 的日期和任务状态文案；
- `HistoryQualityPanel` 及其复杂回调暂留原位，尚未标记为完成。

自动验证：

```text
npm run build 通过
```

下一步：处理历史质量主面板，保持其复杂任务回调边界不变。

## 25. Task 8.5 实施记录

已完成的代码调整：

- 新增 v2/frontend/src/components/admin/MarketContextQualityPanels.tsx；
- 迁移市场上下文只读审计、正式修复、市场宽度和市场快照质量摘要；
- main.tsx 继续保留历史质量总面板的状态与回调，不改变调用链；
- 未修改 API、数据库和质量规则。

自动验证：

text
npm run build 通过

下一步：按子面板继续拆分 HistoryQualityPanel。

## 26. Task 8.6 实施记录

已完成的代码调整：

- 新增 `v2/frontend/src/components/admin/HistoryCoverageMatrix.tsx`；
- 迁移交易日历摘要、源事实总览、覆盖矩阵、非通过行情记录展开和行情缺口任务入口；
- `HistoryQualityPanel` 保留数据质量状态、任务回调和其他复杂业务区块，不改变现有调用关系；
- 未修改 API、数据库、覆盖率口径或任务执行逻辑。

自动验证：

```text
npm run build 通过
```

下一步：继续拆分历史质量面板的财务覆盖与历史回放区块，逐步收敛系统管理页面代码边界。

## 27. Task 8.7 实施记录

已完成的代码调整：

- 新增 `v2/frontend/src/components/admin/FinancialCoveragePanel.tsx`；
- 迁移财务覆盖摘要、补齐任务状态、失败股票定向重试、财务缺口明细和已确认个股边界证据；
- `main.tsx` 只保留财务覆盖数据、任务回调及 `PipelineProgressPanel` 的编排关系；
- 未修改财务数据规则、异常记录、API、数据库和任务执行逻辑。

自动验证：

```text
npm run build 通过
```

下一步：拆分历史回放的结果展示区，保持历史回放请求、准入和物化状态留在主编排层。

## 28. Task 8.8 实施记录

已完成的代码调整：

- 新增 `v2/frontend/src/components/admin/HistoricalLinkageReplayResults.tsx`；
- 迁移历史评分联动回放的结果摘要、验收提示、研究事件候选、趋势图、生命周期、逐日状态和题材序列；
- `main.tsx` 保留回放输入、准入检查、回放请求、研究事件预览与确认状态；
- 未修改历史回放算法、物化逻辑、API、数据库或研究事件写入规则。

自动验证：

```text
npm run build 通过
```

下一步：拆分历史质量面板剩余的单日重算与链路审计展示，再进行一次系统管理页面整体回归。

## 24. Task 8.4 实施记录

已完成的代码调整：

- 新增 v2/frontend/src/components/admin/SourceGovernancePanels.tsx；
- 迁移跨源差异报告、历史第二数据源只读探针和 V2 主源质量基线；
- 新增 v2/frontend/src/utils/sourceGovernance.ts，统一来源类别、探针状态和跨源状态文案；
- main.tsx 保留来源治理状态与回调，未改变 API、数据库和正式事实写入流程。

自动验证：

text
npm run build 通过
前端 http://127.0.0.1:5173/ 返回 200
后端 /api/v2/health 返回 200
后端 /api/v2/scheduler/runs?limit=30 返回 200
后端 /api/v2/scheduler/daily-closeout-assessment?limit=100 返回 200

下一步：拆分 HistoryQualityPanel，完成数据质量工作区的组件边界整理。

## 29. Task 8.9-8.15 与最终前端审计

已完成：

- 系统管理左侧目录、数据质量内部工作区、运行与来源治理局部工作区已落地；
- 来源与缺口任务详情已统一使用右侧抽屉，隐藏工作区不再同时渲染；
- 新版前端未发现 Streamlit、旧版页面目录或旧版入口依赖；
- 回测页和核心每日更新页的用户可见旧版本措辞已清理；
- `npm run build`、前端首页、后端健康检查、调度任务列表和每日闭环接口通过。

交付前遗留项已全部闭环：

- `main.tsx` 保留跨页状态和业务组件编排边界，不再作为未完成的拆分项；
- 1440px、1024px、760px 及 80%/100%/125% 缩放的浏览器人工验收已完成；
- ECharts 生命周期与响应式重绘已统一，剩余按需核心包体积属于已知固定成本，不阻断交付。

## 30. Task 8.17 管理工作区状态与导航语义

已完成：

- 系统管理的一级工作区、质量子工作区、运行子工作区和来源治理子工作区状态统一由一个导航状态对象管理；
- 当前工作区写入 URL 的 `admin_page`、`admin_quality`、`admin_operations`、`admin_governance` 参数，刷新和复制链接可以恢复现场；
- 工作区切换写入浏览器历史，后退/前进通过 `popstate` 恢复现场，首次载入不额外制造历史记录；
- 管理导航和质量导航补充稳定 tab ID、面板 ID、`aria-controls`、`aria-selected`；
- 侧栏支持上下方向键，横向子导航支持左右方向键及 `Home`/`End`，非当前标签不进入 Tab 顺序；
- 当前内容面板使用 `role=tabpanel` 与 `aria-labelledby` 建立语义关联；
- 质量总览、每日闭环、数据覆盖、历史分析、缺口修复等面板均已与导航语义一一对应；
- 未修改后端接口、数据库、任务参数和业务计算逻辑。

自动验证：

```text
npm run build 通过
```

待人工确认：切换各级管理工作区后刷新页面，确认 URL 恢复正确；使用浏览器后退/前进确认工作区状态不会丢失。

## 31. Task 8.18 用户侧重量模块懒加载

已完成：

- 数据浏览、全市场板块、口径对照、领域配置、市场发现和回测模块改为进入时懒加载；
- 每个模块有独立加载占位，未改变现有组件输入和业务逻辑；
- 主入口构建体积由约 910KB 降到约 771KB，重量模块生成独立 chunk。

自动验证：

```text
npm run build 通过
```

剩余性能项：图表渲染依赖仍有单个大 chunk，待完成代码边界拆分和浏览器性能实测后再决定是否继续拆分，避免为压缩警告引入不必要的复杂度。

## 32. Task 8.19 自动验收记录

已通过：

- `npm run build`；
- 前端首页、后端健康、调度任务、每日闭环接口 HTTP 200；
- 懒加载模块独立 chunk；
- URL 状态、浏览器历史恢复、导航语义和键盘导航静态检查。

待人工确认：本机浏览器权限阻止自动化访问本地前端，响应式视口、缩放、真实点击与焦点移动需要用户在浏览器中完成。

## 33. Task 8.20 数据源工作区边界拆分

已完成：

- `DataSourcesPanel` 已迁移至 `v2/frontend/src/features/admin/DataSourcesPanel.tsx`；
- 管理侧来源显示规则已集中到 `v2/frontend/src/features/admin/adminDisplay.ts`；
- `main.tsx` 仅负责页面状态、接口回调和组件装配，数据源工作区通过 props 接收依赖；
- 未修改 API、数据库、任务参数或业务计算；
- `npm run build` 通过。

后续边界整理：优先迁移 `HistoryQualityPanel`，再处理用户侧页面壳层；这类迁移只改变文件归属和 props 边界，不改变现有业务行为。

## 34. Task 8.21 数据质量工作区边界拆分

已完成：

- `HistoryQualityPanel` 已迁移至 `v2/frontend/src/features/admin/HistoryQualityPanel.tsx`；
- 其专属的宇宙作用域、派生市场指标、回测准入、历史回放、评分链路和任务进度展示随组件一起迁移；
- `main.tsx` 当前约 8,219 行，只负责页面级状态和管理工作区装配；
- 未修改后端接口、数据库、任务参数和评分规则；
- `npm run build` 及四个运行接口冒烟检查通过。

后续边界整理：完成用户侧页面壳层迁移后的统一验收，不在该阶段扩大业务范围。

## 35. Task 8.22 用户侧五个页面壳层边界拆分

已完成：

- `features/workspace/WorkspacePage.tsx`：今日工作台；
- `features/domain/DomainPage.tsx`：领域研究与领域配置；
- `features/research/ResearchPage.tsx`：研究跟踪与个股画像；
- `features/discovery/DiscoveryPage.tsx`：市场发现与异动雷达；
- `features/backtest/BacktestPage.tsx`：回测复盘；
- `main.tsx` 仅保留状态、API 回调和页面装配，五个用户入口的 JSX 页面分支已移出；
- 现有业务组件通过上下文对象和组件依赖注入，避免循环依赖并保持 props、状态和行为不变；
- `main.tsx` 当前 8,183 行，五个 page shell 共 509 行。

自动验证：

```text
npm run build 通过
前端首页、后端健康检查、调度任务列表、每日闭环接口均返回 HTTP 200
git diff --check 通过
```

Task 9 本机浏览器人工验收已完成，未发现固定视口、缩放、页面切换、抽屉、长文本、图表高度和键盘焦点问题。

## 36. Task 8.23 窄屏导航响应式收口

已完成：

- 760px 及以下的主导航改为上下两行，避免品牌标识与入口按钮挤压；
- 导航仍保持横向可滚动，未改变入口、路由、页面状态和业务逻辑；
- 桌面端布局不受影响。

自动验证：

```text
npm run build 通过
```

Task 9 本机浏览器人工验收已完成。

## 37. Task 9 最终响应式与可用性验收

已完成：

- 1440px、1024px、760px 三种视口验收通过；
- 80%、100%、125% 三种缩放比例验收通过；
- 六个一级入口和全部二级导航可正常切换；
- 领域、日期、题材和研究上下文保持正确；
- 图表、抽屉、长文本、错误状态、空状态和键盘焦点未发现异常；
- 未发现页面级横向溢出、白屏、入口丢失或状态丢失。

结论：V2 前端信息架构重构通过最终人工验收，进入交付封版阶段。

## 38. Task 10 交付前旧引用与死代码审计

已完成：

- V2 前端未发现 Streamlit、旧版页面目录或旧版入口依赖；
- 保留仍被接口协议和历史任务使用的 `legacy`、`*_v1` 值；
- 清理未调用的旧状态文案函数、无效 loading 状态、未使用类型和多余 import；
- 未删除仍被页面或懒加载模块引用的组件；
- `main.tsx` 当前 8,143 行。

自动验证：

```text
npx tsc -p tsconfig.json --noEmit --noUnusedLocals --noUnusedParameters 通过
npm run build 通过
```

结论：确定性死代码清理完成，进入发布基线阶段。

## 39. Task 11 ECharts 运行时收敛与按需加载优化

已完成：

- 新增 `v2/frontend/src/components/charts/useECharts.ts`，统一三个图表组件的实例生命周期与自适应尺寸处理；
- 图表更新复用实例，采用 `notMerge`、`lazyUpdate`、`useDirtyRect` 和 ResizeObserver，避免重复初始化与 resize 风暴；
- 图表模块仍按各自用途注册，未把分析页专属的热力图模块扩散到历史趋势图；
- SVGRenderer 对比试验未采用，因为构建体积更大且没有足够的运行收益；
- 首屏仍不加载 ECharts，相关运行包只在懒加载图表时下载。

自动验证：

```text
npx tsc -p tsconfig.json --noEmit --noUnusedLocals --noUnusedParameters 通过
npm run build 通过（2,417 modules transformed）
```

结论：ECharts 的生命周期和响应式重绘已统一；约 529KB 的按需核心包属于当前 ECharts Canvas/zrender 固定成本，不作为本次交付阻断项。
