# 日常使用路径只读梳理

## 正式页面只读加载确认（2026-11-16）

两处过时待办已改为历史/完成状态。通过正式5173页面实际点击三个导航，完整日闭环到达quality/operations并显示启动按钮；实时观察新标签到达live页面；处理记录新标签到达records组件。没有点击启动或重试按钮。正式Vite返回的main、DataSourcesPanel、HistoryQualityPanel模块包含新确认提示、同步锁、禁用状态和新批次接管接线。浏览器脚本异常0，非GET请求0；不重复此前6项逻辑隔离测试。

当时的严格只读边界（改动前记录）：scheduler/status内部调用list_pipeline_runs，后者执行recover_stale_pipeline_runs，故当次浏览器拦截管理页自动背景API（包括调度状态），仅放行health和已审workbench GET。未注入模拟批次；部分区域因拦截显示读取失败提示，这是验收保护，不判为新业务故障。处理记录仅确认路由和组件加载，不重复内容正确性验收。失败/partial批次未装载，条件性重试按钮及确认框未在正式数据上操作；其行为沿用上一轮隔离结果，真实新批次执行仍未实测。

同日后续：状态GET已与清理分离，新增只读连接和归属待核实提示，19项定向测试及tsc通过；正式服务已重启，四个调度GET及新提示组件加载确认，调度两表前后摘要一致，无业务提交。没有真实待核实实例，其提示呈现仍未实测。见[调度只读验收](2026-11-16-scheduler-readonly.md)。

证据：项目_tmp/live-flow-lab/verify-user-path-formal.py、user-path-formal-result.json、user-path-formal-closeout.png、user-path-formal-records.png。使用Playwright（Browser插件未提供），仅本机访问，无模型、新闻、Vault、路由或重试规则变更。无需重启服务，临时播放器保留。

日期：2026-11-16。方法：静态阅读前端入口、客户端请求与后端任务契约。不运行新闻、不调用模型、不打开有副作用的管理接口、不重做既有验证。临时播放器保留。本记录为代码审阅，不冒称浏览器操作或真实业务验收。

## 现有路径

| 用户动作 | 现有入口 | 契约与边界 |
|---|---|---|
| 启动完整处理 | 系统管理→质量工作区→每日闭环→开始一轮全市场闭环 | HistoryQualityPanel调用onStartPipeline(date,daily_closeout)，main.tsx经createSchedulerRun提交；后端DAILY_CLOSEOUT_TASKS包含采集与standard_news_daily_update及量化/简报，不是新闻专用按钮 |
| 每日宇宙更新 | 系统管理→运行与闭环→每日更新 | DailyUniverseUpdatePanel只负责宇宙更新，不等于完整新闻链；新闻导入也只是导入归档 |
| 查看执行进度 | 原每日闭环页PipelineProgressPanel | 展示当前pipelineRun阶段和结果；main.tsx对queued/running轮询具体run_id |
| 查看实时流动 | 图谱工作台→实时视图，或/?tool=visual-workbench&graph_view=live | 只读最新观测批次，不承诺绑定用户刚启动的批次；未记录时不补轨迹 |
| 查看新闻处理结果 | 系统管理→证据工作区→处理记录 | StandardProcessingRecords按发布日期/来源筛选，分别列筛选、导航、消费状态；run_key是处理范围，不是scheduler run_id |
| 查看对象影响/研究 | 对象新闻标签抽屉NavigationImpactList→NavigationResearchPanel | 按news_id/object_id读已有结果；发送问题才请求模型；成功问答可形成知识提案 |
| 恢复操作 | 每日闭环进度中的重试本轮任务；可用的缺口修复按钮 | retry接口按原task_names创建新run，非原run原地续跑；阶段内是否复用成功由现有业务缓存决定，不能宣称只执行失败文章 |
| 人工采纳知识提案 | 新闻对象问答→知识提案→预览→采纳；系统管理→证据→知识维护→变更集 | 现有preview/accept/reject/rollback路径保留，明确确认后写Vault；研究问答与冻结来源不同，不自动采纳，不触发Obsidian内部迭代 |

## 已确认缺口与最小安排

### 1. 完整闭环入口与观察入口缺少衔接

完整启动按钮在质量工作区，运行与闭环默认只显示宇宙更新。两者不是后端能力缺失，而是入口含义容易混淆。启动回执未提供直接跳转实时流水线/处理记录的操作，用户需自行寻找。

建议第一批只补导航：运行与闭环增加指向既有每日闭环的明确入口，进度区域增加实时观察和已保存处理记录链接，不复制启动逻辑。实时页继续展示实际batch_id，不能把最新批次伪称为当前run_id。处理记录日期按新闻发布日期筛选，不能把批次目标日直接当作全部新闻范围；没有精确批次映射就显示通用记录入口，不伪造精准过滤。

### 2. 重试范围和费用提示不足

HistoryQualityPanel.tsx:1366起的retryPipelineRun直接POST并刷新页面，无二次范围确认。runs.py:623起retry_daily_run读取原task_names后create_daily_run，保留原日期/输入范围；这不是仅失败项接口。成功冻结可复用不等于其他阶段完全无开销。

建议第二批仅明确现有动作：确认框列原批次、目标范围和任务列表，说明将创建新批次、可能请求数据及模型，成功复用遵循已有规则；请求期间禁用重复提交，成功后跟踪返回的新run_id，失败保留原批次。不得在本轮顺带改变后台重试规则。

### 3. 单篇失败定向恢复不是现有明确前端能力

所审新闻API与StandardProcessingRecords没有按run_key/新闻ID的恢复按钮，现有repair映射中的retry_news_for_target_date/source指向news_policy_update＋quality_summary，不等于standard_news_daily_update单篇恢复。不能将其包装成新版新闻失败恢复。

这不是必须立即增加的新控制台。先完成上述入口及范围说明。若用户确需仅恢复选中文章，再单独设计明确原输入范围、成功复用与活动任务冲突检查的定向操作，届时评估现有服务复用；当前不扩展权限、不添加恢复策略。

## 不需要重做

处理记录、历史图联动、对象问答、知识变更集预览/人工采纳/拒绝/回退已有实现；本次不再搭桥或验证模型。静态32/8槽及211业务线/14辅助线已确认，真实占用和动态继续等待自然活动。自动调度启用、历史补跑、Obsidian内部研究继续不在范围。

## 代码依据

- frontend/src/features/admin/DataSourcesPanel.tsx：运行页/质量页分工。
- frontend/src/features/admin/HistoryQualityPanel.tsx：1048附近重试按钮、1366附近重试处理、3298附近daily_closeout启动。
- frontend/src/main.tsx：5486附近进度轮询、6786附近启动参数。
- backend/app/scheduler/runs.py：DAILY_CLOSEOUT_TASKS、retry_daily_run、修复动作映射。
- backend/app/api/scheduler.py：POST runs、retry和repair。
- frontend/src/components/admin/StandardProcessingRecords.tsx、EvidenceWorkspace.tsx：结果与知识维护入口。
- frontend/src/components/NavigationResearchPanel.tsx、admin/EvidenceKnowledgePatchPanel.tsx及api/client.ts：问答/提案消费和决策请求。

## 第一、二批实施与隔离验收（2026-11-16追加）

上述最小施工已完成，原建议不再作为未执行待办：

- 新增DailyWorkflowLinks，在运行、质量和证据工作区共用：完整日闭环跳到既有quality/operations；实时观察明确为最新批次；处理记录链接不套目标日或伪造批次过滤。观察与结果新标签页打开，保留原运行页。
- retryPipelineRun移到持有pipelineRun的主组件，原面板直接请求并整页reload的路径删除。调用前确认原批次、日期、模式、任务列表及数据/模型费用边界，明确不是仅恢复失败新闻。
- 同步ref锁防止React状态刷新前的重复提交；请求期间禁用按钮、显示正在创建。失败保留原批次并显示错误，释放锁后才可再次明确提交。没有run_id的响应不接管状态。
- 成功采用接口返回的新批次，既有queued/running轮询自然改为该run_id，不重新加载页面、不改后台任务列表或复用规则。单篇定向恢复未新增。

定向验收：新增daily-user-path.test.cjs共6项通过（取消、重复提交、新批次接管、网络/业务失败保留、活动状态拒绝、缺ID拒绝及回调链）；实际函数由源码提取在隔离沙箱执行，API为假回执。初次测试的Error跨VM类型差异已修正测试夹具，没有据此改业务错误规则。

新增导航实际组件在隔离浏览器桌面/390px手机检查通过，3个地址、最新批次标签、新标签页保护及无横向溢出；业务请求0、页面错误0。证据在_tmp/live-flow-lab/user-path-result.json和user-path-*.png。TypeScript与Vite构建通过，既有大chunk提示不属本次修改范围。

没有向正式服务提交启动或重试，没有模型调用、新闻执行、后台重试/默认路由变化；旧测试不重跑，临时播放器保留。浏览器验证的是导航组件，不冒称已进行真实整轮恢复；真实新批次执行和动态继续等待自然任务。
