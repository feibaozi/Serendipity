# 第二包任务身份切片与集成合同

2026-11-27。供[协作 SOP 第二包](2026-11-27-research-lab-collaboration-sop.md#package-2)施工使用。本文是只读盘点形成的实施设计，未修改生产代码，未新增模型调用或研究计算。第一包的具体通过范围以施工历史与主代理合验记录为准。主代理核实前置后按本文分派文件。

目标是在既有课题、队列、角色合同、研究笔记和汇总接口上贯通“负责人派给同一角色两项具体任务 → 两单分别执行与收件 → 负责人逐任务审阅 → 课题页面读回”。随后在同一任务内增加调查进度、等待条件和阶段提交，验重启后接续。[阶段 SOP](2026-11-27-research-lab-collaboration-sop.md) · [代码审核](../2026-11-27-research-lab-collaboration-audit.md)

## 1. 当前把角色当任务的具体位置

| 文件及入口 | 当前依赖 | 必须同时接通的行为 |
|---|---|---|
| research_metadata_jobs.MetadataDecision、compile_jobs | 首单最多两项，依赖只能写 data/method。by_role 覆盖同角色任务，正文由 checks 标签拼出。 | 接收负责人撰写的任务目标和完成判据，用本轮任务引用表达依赖。每角色任务数由实际派工决定。 |
| research_team_round.lead_request | 非日内题强制 data/method 各一项，Schema 及指令写“只派各一项”“不另写指令”。 | Schema、模型指令和本地编译合同一次对齐，支持只派必要角色与同角色多项任务。 |
| team_dispatch.start、_state、_sent、dispatch、collect | jobs 按 role 索引，所有事件用 role 找单，TARGET[role] 作笔记目标，反馈及恢复也按角色定位。 | tasks 按 task_id 索引，事件携带 task_id 和实际 role；笔记目标按任务唯一，普通依赖引用任务。 |
| team_workspace._task、team_workspace_roles._packet | 通用笔记原本能分开 role 与 target，但当前派发者只给角色默认 target。_task 查相同 role/target 的最后工作。 | 复用 role/target 分离能力，每个任务使用自己的 target；保留工作版本、原答和引用检查。 |
| research_role_transport._Provider.role、_slot_ticket、_projected、known_reply | role 兼任发送 slot，ticket 只含课题、审阅版本和 role。工具投影按 _sent(role) 找包。 | 合同按实际 role 选择；发送及恢复身份以任务和请求绑定区分，收回另一同角色回件必须拒绝。 |
| research_team_round.begin、_receive_role、_project | ready 集合、并行 future、回收及页面 Task 都只有 role。 | 遍历 task_id，另携带 role；回件、失败和展示各归原任务。 |
| research_team_worker._role_claims、_restore_roles、_wake_feedback | 按角色找原包、恢复 ticket，latest feedback 按角色去重。 | 按 task_id 查领取、反馈和原票。同一角色另一任务不能覆盖待补正事项。 |
| team_dispatch_summary.Item、assigned_roles、submit | 每角色恰好一项审阅，by_role 字典及 schema 会覆盖重复角色。 | 每任务一项决定，负责人采纳、维持或未决定位确切 task_id/work_id。 |
| summary.internal_check_options、method_evidence_need、intraday_recipes | 查第一份 data，或把 data/method 列表压成角色字典。 | 候选绑定具体任务、提交版及证据版本；后继动作显式选择候选引用。 |
| team_design_handoff.adopted、_candidate 及 description/association 交接 | reviews/items 按角色字典查找，计划就绪检查可能混合不同任务意见。 | 明确选择产生设计的任务提交及其资料前置；计划原样引用这份设计和负责人采纳记录。 |
| research_team_tools、team_consultation、research_metadata_cycle、feedback 模块 | 数据工具依赖直接查 tasks["data"]，咨询锁定唯一 method/data，初始互等裁决按角色。 | 依赖、咨询父单、待补正对象及互等参与者引用任务；角色名保留职责与合同用途。 |
| ResearchTeamReview.tsx | Task 与 Summary 只有 role，React 列表 key 使用索引。 | 读取并展示稳定 task_id、任务目标、完成判据和任务依赖，列表 key 使用 task_id。 |

主要来源为[派工编译](../../../../backend/app/api/research_metadata_jobs.py)、[派工账本](../../../../backend/app/research_lab/team_dispatch.py)、[角色笔记](../../../../backend/app/research_lab/team_workspace.py)、[正式运输](../../../../backend/app/api/research_role_transport.py)、[汇总](../../../../backend/app/research_lab/team_dispatch_summary.py)、[设计交接](../../../../backend/app/research_lab/team_design_handoff.py)和[团队页面](../../../../frontend/src/pages/ResearchTeamReview.tsx)。

## 2. 任务合同

### 2.1 负责人首单和平台身份

负责人首单保留 initial_answer、minimum_delivery 及 assignments。每项 assignment 包含本轮短引用 task_ref、role、goal、completion_criteria、refs、depends_on。task_ref 用于首单内部交叉引用，例如甲单和乙单；它不要求模型猜测或抄写平台散列。goal 和 completion_criteria 为负责人提出的具体工作与完成判据。最低交付保留负责人理解及用户原话的出处，二者分别存储。

编译器先验证本轮 task_ref 唯一、role 属于既有角色职责、依赖全部存在且不指向自己、材料引用可见，再核依赖图。将首答原文及其 receipt/hash 持久化后，由平台确定任务身份。建议确定式定义为 seal([review_version, seal(raw_lead_reply), task_ref])。review_version 已绑定课题、问题和材料版本；同一首答重入生成同一 task_id。依赖先按 task_ref 验证，再编译成对应 task_id。角色无需手填 task_id。

阶段成果不能凭“本角色上一份回件”替代。任务派发至少绑定 task_id、role、goal、completion_criteria、材料版本、依赖提交与当前 assignment binding。工作器原有作业身份继续管理本轮入队，task_id 管其中每项工作。无需新增平行作业库。

优先级遵循负责人已有决定。首个切片可以按首单稳定顺序调度同优先级任务；动态争用与改排在第三包接入。两项任务无需为了演示并发而同时调用模型，首条验收重点是两单身份、成果、依赖和审阅互不覆盖。

### 2.2 笔记目标与提交版

每项任务在现有笔记中有唯一目标，例如由平台构造 task/<task_id>。角色仍按 role 选择技能与出件合同。scope 和 delivery 保留为本轮公共上下文。派发事件写明任务目标与笔记目标，不能再通过 TARGET[role] 反推工作归属。

现有 work_id 是一次成果提交的身份，task_id 是持续任务身份。修订保存新的工作记录及其引用，原 work_id 保留。负责人对具体提交版作决定。任务改派保留 task_id 及原历史，另记新承办角色与理由；新请求、技能合同和授权随新承办者重新绑定。

### 2.3 发送与恢复 ticket

负责人首答和全轮汇总仍有各自的阶段票。专员请求的 ticket 建议由平台取 seal(["precompute_team_task", project, review_version, task_id, request_binding])。slot/purpose 可继续表示角色合同类别，数据库与守卫通过 task_id、binding、完整 messages 区分两份同角色请求。

_Provider.role 接受明确的 task_id 和实际 role；_projected 从该任务当前 dispatch 记录重建投影，known_reply 只读核对同一 ticket 与 messages。工具回合、反馈补正、咨询接回的派生 ticket 必须包含父任务或其唯一请求绑定。恢复阶段不能根据“最近 data 回件”定位，也不能仅因同角色存在成功回执就解除另一任务的未知状态。

## 3. 负责人汇总与候选选择

Summary.items 按 task_id 覆盖本轮所有提交与未决任务，每项携带该任务对应的 work_id、outcome、reason 和 basis。实际 role 由平台从任务解析，模型回件若附带 role 必须与平台绑定一致。Schema 给出本轮允许的任务引用及提交引用，收件方要求每任务恰好一个决定。两份 data 回件可以分别采纳与未决。

计划与内部核查的候选不能再由 next(data) 或 by_role 自动取一份。候选投影至少包含 task_id、work_id、提交 binding 和可见证据版本，平台为候选生成稳定 candidate_ref。负责人明确选择候选引用；若存在多个可能来源而未选择，保存明确未决，不能静默取第一份。

具体出口按以下规则接通。

- 正式设计选择一份 method 工作提交及其设计指纹。负责人可汇合同源的独立数据与方法意见；使用同事具体回件时，以任务依赖和证据引用证明来源。其余 data 任务并不自动成为该设计的准入意见。
- 内部核查选择确切 source task、work_id、limit_index 和获准操作，后继继续继承这份来源。method 的补证需求同样定位具体提交。
- 日内 recipe 预检结果继续可按 preview_hash 引用，同时携带生产该候选的 task_id/work_id。相同预览的两个来源可列出处，负责人采纳后交接保持可追溯。
- 汇总发现任务尚未完成时，允许保留有效分支并标未决；准备正式计划仍须通过相应任务和来源的准入检查。

实现前核对[内部处置](../../../../backend/app/research_lab/team_disposition.py)、[角色设计交接](../../../../backend/app/research_lab/team_design_handoff.py)、[描述计划](../../../../backend/app/research_lab/team_description_plan.py)和[关联交接](../../../../backend/app/research_lab/team_association_handoff.py)全部调用点。首个切片可以选择等待材料的业务终点以验证任务归属；不能据此宣称计划准备路径也已通过。

## 4. 最小集成顺序

1. 冻结首单、任务、请求和汇总读模型合同，先让一个正常 API 验收明确失败于“同角色两项任务被拒”。固定响应只替换供应方，使用六案已有题面与已审合成材料形状。验证方法与数据选择交给真实研究运行；工程测试回复仅说明结构意图。
2. 同时改首单编译、team_dispatch 和笔记目标。先验证同角色两单各自 ready、领取、collect，依赖按 task_id 解锁。此时不单独开放新入口给用户运行，继续把相同合同接至正式运输和后台。
3. 接正式 Provider、回件恢复、工具、咨询及反馈的任务定位。保留已有合同和权限校验。调用方统一使用 task_id；同角色重名不会共享发送票。相应测试夹具统一更新当前合同。
4. 接汇总逐任务决定及明确候选，再接 API read model 与前端。验证第一条正常服务 API 用例能够走到负责人汇总并读回两单。运行被改调用方直接回归，确认原本支持的依赖、一次咨询和内部核查通过当前合同继续可运行。
5. 然后增加角色工作区的 progress、waiting、submission 事件及读回。team_dispatch_summary._packet 目前强制笔记 seed 后只能有与 collect 一一对应的 work 事件，须同步改为验证已知事件和汇总所采用的确切提交版。草稿内容不能误当正式成果，也不能让任意日志变化破坏所有已完成任务。
6. 验保存半成品、进程重启、按原 task_id 接回、提交、退回其中一项再审。第二切片通过后再把第三包直接求助和动态排程接到这些任务。

第一切片必须完成真实服务链的集成后再登记阶段通过。只通过 dispatch 单元测试时写明尚未接 API/运输/汇总，继续工程施工。

## 5. 可立即分给工程代理的文件归属

同一轮建议主代理加两名实施代理和一名测试代理。共享合同先由主代理确认后广播，避免彼此依靠猜测接口写代码。

| 承办 | 独占写入 | 依赖与交付 |
|---|---|---|
| A，任务与笔记 | research_metadata_jobs.py、team_dispatch.py、team_workspace.py、team_workspace_roles.py，以及相应 dispatch/workspace 定向测试 | 交任务首单编译结果、tasks 读模型、按 task_id 的派发/收件/反馈接口。首轮只接任务身份及独立目标；进度事件留后续切片。 |
| B，汇总与计划引用 | team_dispatch_summary.py、team_disposition.py、team_design_handoff.py、team_description_plan.py、team_association_handoff.py，以及对应汇总/交接测试 | 依赖 A 的 tasks 和 work_id 合同，交逐任务审阅 schema、明确候选绑定和原问题交接。不得改工作器或运输文件。 |
| C，正常 API 验收 | 新增 test_team_task_identity_api.py，必要时独立测试夹具文件 | 在实现前提出失败断言，走应用生命周期与入队接口。仅替换供应方响应，验证修前/后及发送计数，不代 A/B 改实现。 |
| 主代理，运行时集成 | research_team_round.py、research_role_transport.py、research_team_worker.py、research_team_tools.py、team_consultation.py、research_metadata_cycle.py、research_feedback_receipts.py、research_feedback_transport.py、ResearchTeamReview.tsx | 顺序接 A/B 合同，处理跨文件依赖和真实服务集成。按需把前端文件整份移交空闲代理，先通知归属变更。 |

上述文件均相对于 v2/backend/app/api、v2/backend/app/research_lab 或 v2/frontend/src/pages 的现有位置。代理只修改明确列出的文件；发现遗漏调用点时先向主代理报路径与用途。测试辅助函数若共享冲突，由测试代理统一维护。无需为按角色寻单保留旧参数，当前调用者与夹具在本切片一次改完。

## 6. 第一条正常 API 验收

建议用例名 test_lifespan_reviews_two_tasks_for_one_role。在隔离 workspace 注册六案之一的已审合成材料，按正常 API 创建课题与本题授权，通过 POST team-review/jobs 入队一次。固定负责人首答派 data 的两个独立任务，使用不同 task_ref、goal、completion_criteria；两单均无需另一单成果。data 固定响应返回可区分的判断，各引用本单可见材料。负责人固定汇总对两项 task_id/work_id 分别作决定，以等待材料或阶段交付结束。被测平台负责生成 task_id、ticket、work_id 及审阅关系。

必须从账本和 GET 读回确认以下事实。

- 两单 role 同为 data，task_id、请求 binding、发送 ticket、work_id 和笔记 target 分别不同。
- 初始只有一份负责人首答，两项专员请求、各自回件和一份负责人汇总；重新 GET/重复 POST 后这些数量不变。
- 任一任务的拒收或回件不会覆盖另一项，汇总对两单各有确切提交引用。将甲的 ticket/messages 用作乙的恢复输入应拒绝。
- 消费者在应用生命周期内完成，客户端入队后无需逐角色触发。前端用 task_id 渲染两项，能看见各自任务与完成判据。
- 关闭并重新打开服务后读取相同任务和成果；若另测在途重启，必须查原票状态再决定后继，不能按时间推定失败。

随后补一个有向依赖变体，让同角色乙单依赖甲单的具体提交，观察实际领取顺序。完整页面新增字段需做一次实际渲染或对应浏览器验收；纯 API 结果单独计工程证据。

## 7. 历史封存与当前执行边界

新合同以新请求和明确版本写入现有账本体系。旧票、旧原答、授权、原 messages 指纹及封存库不回写、不迁移、不续发。历史展示沿保留的原始读回记录和历史文档核对；不能把旧事件运行时改造成新任务，也不能据角色名推造不存在的 task_id。若旧活跃记录不满足当前合同，保留原现场并明确其版本待核，新的工程验收使用隔离工作区。

当前生产实现与调用者统一改用任务合同，删除过时的角色寻单入口、强制各派一单指令和隐含“取第一份”的分支。旧证据如何成立仍以其原合同解释。角色许可、DeepSeek 外发和正式计算授权沿当前权限边界分别校验。[当前交接](../../../research-lab-current-handoff.md) · [施工历史](../2026-11-21-research-lab-construction-sop.md)
