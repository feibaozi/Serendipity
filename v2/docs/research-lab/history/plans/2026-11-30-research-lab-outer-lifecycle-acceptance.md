# 外层生命周期 L7｜验收矩阵与证据边界

2026-12-01，最终证据复核。依据[当前 SOP](2026-11-30-research-lab-outer-lifecycle-sop.md)、[L0 映射](2026-11-30-research-lab-outer-lifecycle-map.md)与[施工历史](../2026-11-21-research-lab-construction-sop.md) §55.335–375。独立审计与主代理核证已完成，外层工程阶段收口见[阶段报告](2026-11-30-research-lab-outer-lifecycle-report.md)。本文不授予 A 续跑、正式计算或结项权限；各项仅按自己的证据等级判定。

## 证据如何解释

| 标记 | 能证明什么 | 不能证明什么 |
|---|---|---|
| F 正常固定入口 | 正常应用 lifespan、API 入队、常驻消费、真实持久任务/交件/决定，供应方最终响应由工程夹具固定 | 模型自主研究、真实供应方异常、自主选择方法的质量 |
| T 定向工程证据 | 真实 SQLite/框架检查点或明确单模块契约的某项边界；具体以用例为准 | 未经过正常入口的完整团队链 |
| H 历史真实行为 | 原 A 真实模型思考、原作者修订、局部合成试跑与负责人实审 | 新生命周期代码已真实自主运行，或原题已经完整回答 |
| R 只读/源码核对 | 既有权威事实、调用者、冻结凭证仍可核；原件不变 | 当前已执行新动作、有效用户授权或负例已经运行 |
| U 展示证据 | 实际 API 快照、组件和正常页面可表达对应事实 | 展示状态本身已经产生研究成果或授予权限 |

主线正向研究闭环仍未完成：尚无同一道未见问题从原话、派工取证、自拟方法、待审计划、真实用户批准启动、团队复核到前端结果交付的完整证据。本阶段停止和固定继续分支分别验，不能拼成该研究闭环。正式计算计数为零只说明没有发生，不能替代正式许可拒绝用例。

## D1–D8 落地核对

| 设计 | 当前实现与入口 | 可复用/新增证据 | 审计结论及边界 |
|---|---|---|---|
| D1 共同生命周期 | `research_team_round.begin` 发现真实阶段来源，`team_owner_work.ensure/pending/prepare/receive` 承接负责人；`worker._wake_sources/_apply_wake` 统一消费；`team_work_assignment.apply` 同事务落决定和任务 | L1 a2/a4/n4；L2 w1/w3/t3；最新 AssignWork sa2、Progress sp2，历史 §55.338–346、366–368 | 现行正常派工与连续消费已 F 验；跨库不宣称原子事务，依靠持久来源和幂等消费。最新 native SDK 业务已完成，原 pytest 最后断言 exit1，原现场只读补核见 Q3 |
| D2 核心对象 | `dispatch.status` 是任务图权威；owner replay 保存负责人工作及结果/application；queue 是执行索引；closure 独立 | L0 映射；L1 实际 review_work/application；L6 shttp2、stop/wait/review 页面 | 对象职责已有实际绑定，不用 job completed 代表项目结项；轮次结束、正式批准与结项分开 |
| D3 正常派工/材料 | 有效协调及审阅阶段可 AssignWork，冻结真实可见任务集合；`require_input_scope/selected_scope` 分离完整来源和任务选择；首派也采用同协议 | n4；L4 tm2、tm5、tm9、l4r9；L5 sa2、psc4 | 首派及后继 Question-only 后显式 lookup 的 F 链已过。角色选 refs；平台不替角色选证据。实际 wire 仍须当前权限核验 |
| D4 共同协助/依赖 | assistance 是同一 dispatch 图中的任务；`review_dependencies` 仅注解同图边；`team_task_review` 解决等实审的死锁；回信直接给原请求者 | dr1、dr2、dc5/dc6、os3；最新 sppeer1 | 普通边先放行、审核边等当前 work 实审；非采纳保留负责人处置；合法晚到只归档。无限嵌套失败暂缓，当前互等解除正常入口已按 Q2 补验 |
| D5 说明/工作区 | `team_workspace` 原 source/work/decision/progress；新 task brief 从负责人 goal/criteria/原题/已确认意图生成；method_task_contract 不随材料子集缩水 | l4r9 合法反馈/历史前缀；tm2/tm5/tm9；a4 重启、历史 checkpoint 只读 | 正常固定任务说明和成果归属已验。尝试/产物的框架持久性复用既有检查点事实；新设计的研究有效性未由这些固定回件证明 |
| D6 简洁动作/责任 | AssignWork `reason/tasks/continuation`，Progress 五字段；明确 `RoleContractRejected`、`MethodEvidenceError` 与 `PlatformExecutionBlocked`；坏 JSON 独立付费格式诊断 | eb1–eb4、eb6–eb9、tfinal1；sa2/sp2/spwait1/sppeer1；历史 schema/paid 只读闭包 | 格式/研究选择错误回原作者，平台来源/投影/存储问题留原 claim/paid 原件并由平台恢复。review.reason/basis、求助问题/用途具有不同语义，保留 |
| D7 解释/异常 | `research_team_schedule.task_explanation/scheduling_status` 共用解释；round 与页面同源；job/诊断/transport 独立展示；缺承接仅 attention | ss1/ss4、shttp2；实际 Edge stop/wait/review 与 superseded 组件；§55.371–372 | 已 U/F/R 验正常等待/诊断/停止/已替代，GET 无写/无发送。孤立交件等待范围已按 Q1 补精确版本核证，未用自由 reason 生成待办 |
| D8 框架/存储 | Deep Agents/LangGraph 管方法内部循环；平台管跨角色任务和许可；只读 `read_completed_checkpoint` 与 paid intake 恢复，不重 invoke；旧重复 wake 已删 | cc2、eb6、tm5/tm9；L0–L5 源码及历史闭包 | 不建立第二调度中心。历史 decoder 仅原件审计，不是旧执行 fallback；旧已发票只读 reconciliation 不是新首发。最新 native 业务/只读补核见 Q3；退休改动及旧测试源判断见后文 |

## V01–V16 逐项清单

下表的“已验”仅限列明等级及范围，不能理解为本轮全部重新运行。矩阵独立审计者只读代码、历史和 proof；施工与验收代理实际运行的命令及结果另按各项列示，不混为仅静态通过。

| 项 | 实际入口/关键守卫 | 证据落点与具体观察 | 当前判定 |
|---|---|---|---|
| V01 连续两次实审 | 一次 POST jobs → lifespan → owner review_work → AssignWork → 新角色交件 → summary | a2 原链；最新 sa2/sp2 proof 中实际中间审核 application、新任务、两份 work 最终实审；sa2 `kind=fixed_provider_outer_lifecycle`、`applied_intermediate_reviews=1`、`research_answer_verified=false` | F 已验；不是 reason 文本冒充首审，也不是研究答案验证 |
| V02 决定后重启 | assignment/application commit → 正常 lifespan 结束 → 同库新 lifespan，未二次入队 | a4，§55.340；独立 ro 连接先核落账/无后继 dispatch，恢复后同 assignment binding、唯一后继 dispatch | F 已验；受控提交边界，不是活跃网络强杀。动作精简未改变提交/消费机制 |
| V03 竞争/去重 | worker `_apply_wake` 全 job snapshot CAS；成功才登记 receipt_wakes；原领取锁/事务 | w1 九字段竞争、两消费者、失败不吞票；w3 预先 queued；tm2/tm9 重启重复通知与 sa2/sp2 重复投递 | T+F 已验；mock 来源竞争与真实业务合法性分列，不宣称网络 exactly-once |
| V04 原票与恢复 | `team_transport_state.classify` 复用 owner/method resolver；原 known/格式接收优先；恢复源明确证明才进入发送守卫 | t2 双 channel 分类、t3 owner 原票恢复、t4 SDK local recovery/unknown zero wake；eb6/7/8 paid 存储恢复；au3 本地预检 unknown | T+F 已验；t3 含明确 manual_engineering_recovery，不算自主解阻；未知不因 usage/HTTP 缺失推为未发送 |
| V05 独立工作/多任务 | dispatch 同图依赖、独立 task_id/request/thread；队列来源隔离 | dr1 普通下游先运行；eb1/6/8 独立 observer 继续；sppeer1 请求者独立工作后才等回信；同角色多任务历史 §55.3–4 的 task_identity/progress/restart 原证据 | F 及已注明旧证据复用。最新 native 实际业务和只读补核见 Q3（不伪写 pytest passed）；不把同角色名当共享会话 |
| V06 直接协助 | consultation 注册普通 assistance；checkpoint peer wait；回信进入请求者后续材料；负责人最后实审主交件 | pw2 旧链；最新 sppeer1 `checkpoint_protocols=[task_progress_v2,task_progress_v2]`、`wakes=1`、`peer_replies=1`，observer/data 各一实际 work | F 已验；未逐信负责人审批；不证明无限递归求助 |
| V07 原作者退修 | 原 task/claim/reply_packet/current source → roles submit repair；owner rejection 回同 owner-work；SDK 原 checkpoint | §55.329–330 的旧固定及 A 真实局部；新 eb2 schema、eb3/4 JSON、eb7/9 paid 退修；历史证据用原协议解码 | F+H 分开已验；新平台故障恢复不算研究自纠；当前 native 业务接新契约只读补核见 Q3；未运行格式修复的无限嵌套组合 |
| V08 循环/修改/旧版 | coordination 真实 task 图、graphlib 校环；owner 纯语义预检；dispatch applicable_submission；精确 review work 绑定 | 旧 §55.11 coordination_cycle 正常互等解除；n4 新 owner 协调派工/set_order；dc5 两份真实 work 旧审不释放新版；dc6 明确去边同步裁剪审核注解；os3 合法晚到归档 | 当前 owner 正常入口互等解除 l7cycle1 已补 F 验，见 Q2；旧 work/晚到边界沿原证据。未把旧 slot 测试直接视为新入口已跑 |
| V09 材料/意图/wire | 完整 owner source → selected_scope → 实际 dispatch/wire；lookup 有原 owner 允许集合/版本/工具来源 | tm2 任务最小材料仍保留原题/意图/标准；ml4/tm5/tm9 lookup 进入后续 wire 与确切 tool basis；l4r9、mlneg 越界/改版拒绝 | F+T 已验。无显式 refs 默认_question，不能隐性全量；查询不改变证据性质、不授正式执行许可 |
| V10 工作区/公共事实 | workspace 原事件/版本，owner/public reviewer 引用实际 work；框架 checkpoint 与线程按 task/request 绑定 | a4 提交后重启；l4r9 实际反馈新版本及旧 request 历史读；历史任务进度子进程重启 §55.4；cc2 实际 completed/pending checkpoint 只读 | F+T+R 已验所列持久边界；不是所有研究产物语义质量已验。最新 SDK 原现场按新协议补核见 Q3，不借旧 schema 冒认 |
| V11 简化/诊断 | 平台身份自动绑定；接收前先 current/source，再纯 raw schema；应用未知异常归平台，原票留存 | eb1–4/6–9；ob1/rr3/rb1/sep1；psc5 错 binding 与坏 schema 并存时先平台，正确 binding 才作者格式错误 | F+T 已验。安全诊断不输出原异常/路径/材料。研究不足/无进展不是平台故障 |
| V12 权限现场 | `_binding/_advance`、owner.require_step/current、dispatch current；Provider/ModelAccess reservation/before_send；合成 accept；formal confirm/start；closure confirm | l5perm1 暖缓存 missing/revoked/expired 三负例；L4 实际 wire 边界；au3/4；合成/正式/结项负例按 §55.369 引旧证据，未改代码核对 | 当前发送门 F/T 已验；其余明确为旧守卫/原证据复用，非本轮重跑。见下方权限表 |
| V13 可解释展示 | GET scheduling-status → 同源 helper → ResearchTeamScheduling；GET 不调用 wake/recheck/ensure | ss1/ss4；shttp2 项目过滤/无写/无调用；实际 stop/wait/review DOM、四态组件、superseded 原库只读 | U/F/R 已验列明状态；closed 是固定工程冻结行投影，未模拟真实用户授权。Q1 精确局部等待范围已定向补验；不因页面存在就宣称无限孤立组合齐全 |
| V14 停止不重开 | summary stop_round/任务 stopped/owner superseded 是业务事实；轮询不生成新研究决定；project_closure 独立 | a2/tm2/tm9/sp2 停止后重复 POST/重启零新增；os3 晚到不应用；ss4/shttp2/Edge 显示本轮停但课题未结项 | F+U 已验。无真实用户结项；活跃实网强杀按明确暂缓处理 |
| V15 A 与原账保留 | 原 7 SQLite SHA、grants/receipts/request key、原 job/decision、checkpoint、正式计数及实际进程只读核 | L0 `l0-baseline.json`、L3 `l3-historical-check.json` 原证据；L5 tm5/sa2 原 schema/paid 只读证明不等于 A 最终扫描 | **L7 本次 R 核对已取得**：`l7-a-final-proof.json` 七库与 L0 基线相同、59/59/57、正式批准/启动/计算链接均 0；elevated CIM 项目命令行筛查匹配 0。进程仅限定筛选范围，不宣称全机扫描 |
| V16 退休路径与最终交接 | 新 首次 coordination → owner_work；统一 wake；新动作协议；历史只读 decoder/旧已发票 known reconciliation 分离 | L2 四旧 wake 翻转函数删除；L1 新首发不调 provider.coordinate；L5 独立旧 schema 模块；本矩阵代码索引 | 现行 writer/缺 SDK 回退/保留读取已补退休核证，root 报七个不同定向用例通过；Q1/Q2/Q3/V15 已分别记清。旧测试源退休及最终历史/句柄汇总由 root 完成，本文不单独宣 L7 收口 |

## 就绪来源与轮询的核对边界

自动 wake 的共同消费入口是 `research_team_worker._wake_sources → _wake → _apply_wake`，不是全局唯一 job writer。`enqueue/_advance` 仍各有职责，`retry_job` 保留显式 operator 工程恢复：校当前 open/project/review、本机 owner、same chain、expected_state_hash、request_id 幂等与原票条件，再由原 resident 消费。当前连续链未使用该入口，不将其计为自主研究或角色自行唤醒。共同消费也不表示所有来源都退化为同一业务权限；来源仍由各自事实解析器核证。

| 来源 | 当前代码接点 | 作用与证据边界 |
|---|---|---|
| completed 后的澄清/补充/契约/上下文、技术、意图、能力变化 | `_completed_clarification_tickets/_completed_supplement_tickets/_completed_contract_tickets/_completed_context_tickets` → 同 CAS | 来源各自核许可；w1/w2 验消费和隔离，原业务能力按 L2 复用；没有用这些接口代替普通派工 |
| 原 owner 准备/已付回件/格式诊断/有新相关证据接回 | `_wake_tickets` 内 `owners.pending`、known_owner_work、实际 owner head/source | 同一无变化事实的票去重；owner `_runnable/_work_resume_candidate` 与 no_progress/stall 有据判断，不能只依 ticket/content hash 改变重问 |
| 角色 continue、到期/peer 条件、直接协助、工具已完成结果 | `dispatch.wake_ready`、`_role_claims/_confirmed_tool_tickets`、owner/task 原持久进度 | 当前 sp2/spwait1/sppeer1 验正常路；过去 due/子进程边界明确复用；无变化只检查本地事实，不发模型 |
| 协调、局部审核、晚到已替代回件 | round.begin `team_coordination.select_owner_episode`、`team_task_review.select_episode`；`_confirmed_coordination_tickets`/原票接收 | select/ensure 属消费写入口，不在 GET；dr1/dr2/os3/n4 对应正常路径。局部实审不冒充整题可终结 |
| stalled/peer_update/supplement owner 工作 | round.begin 对应 source select/ensure；worker `pending_sources`/known-paid 来源 | 复用原业务权限及旧已付核证；不是把 legacy decoder 重新作为首发执行器。未为所有组合分别重跑模型，不宣无限组合已验 |
| 平台故障解除 | `_execution_recheck_tickets`、`known_role_completion/known_method_sdk_completion`、只读完成 checkpoint | eb1/6/7/8/tfinal1 验先本地接原件再 wake；新的 payload 不从 GET 或错误 str 推测；SDK 恢复不 invoke 模型/工具 |
| 运输未知/明确本地拒绝 | `team_transport_state.classify`、原 owner/method resolver 与追加核证 | t2–t4 原票规则；原 source 未证明就等原票，不换号。账户预检未知是未发研究请求的本地检查未知，由 au3 明确记录 |

共同 CAS/来源故障隔离证明不是“每个业务来源所有损坏都验过”。`_wake_tickets` 内部分旧来源遇 ValueError 的独立 continue 属已有受控处理；未在本次为无限损坏/嵌套组合造测试。来源发现与 GET 展示严格区分。

## D5 工作说明的实际源字段与静默轮询

| 角色所需信息 | 当前事实/派生字段 | 实际边界 |
|---|---|---|
| 原题与已确认意图 | workspace task.question；dispatch.assignment 的 `confirmed_research_context` 从实际 paid owner/context 绑定生成，pilot/method 包显式传入 | tm2 核必要原题/意图进入实际 wire；没有把全部公共摘要作为必带上下文 |
| 任务目标和完成标准 | dispatch.assignment.goal/completion_criteria、kind/request_id/parent_origin、dependency_bindings；workspace brief.assignment/target/item | 任务说明是负责人明确的目标，不由平台从自由文字猜派工；首派/后派同声明 |
| 发生的变化、已有产物与版本 | workspace.previous 的真实 work id/status、同版本 proposal/disposition；材料变化时 stale/corrected_refs；dispatch 的 predecessor_task_id/creator_application/supplement_revision/peer_revision | 只承接可见且同 target/来源的旧成果；有新版本不把旧 proposal 当当前事实 |
| 既往尝试/未决项/接回条件 | task.progress 的 summary/unresolved/evidence_refs/next_action/wait_for；assignment.progress_binding/wake_binding/wake_receipt | summary 由角色写已做/不同办法及用途，平台不代填研究判断；没有变化不凭定时器发新模型请求 |
| 同事回件、依赖与协调 | pending_team_replies、peer_requests/peer_replies/peer_messages、coordination_decisions、当前 dependency_bindings | 协助和主任务的采用不同；普通回信直接可用，审核依赖需精确版本负责人采纳 |
| 负责人接回 | current_business_request、prior_progress/prior_requests/prior_reviews、peer_messages、repair_context、work_resume_context/stall_context | no_progress 必须有实际新相关 work 或明确停滞处置来源才能再准备；不能仅 hash 改变就空转 |
| 权限和可用动作 | 已冻结 schema/指引、method_task_contract、authorized_material_refs 目录、只读查询工具、formal_execution_authorized=false | 合同/目录不授执行权；当前领取/外发/合成/正式权限仍由对应动作当场核 |

这些信息由现有任务/工作区/实际来源拼成，不另建一份工作说明状态或统一全文摘要。l4r9 的真实版本反馈/历史前缀、tm2/tm9 的 wire、sp2/sppeer1 的真实后继包、a4 与旧 §55.4 的 checkpoint 重启分别覆盖相应衔接，不把它们拼成一条新研究闭环。

无变化轮询证据足以覆盖本阶段有限判据：spwait1 的未来 due 等待保持原持久进度且无新调用；sppeer1 回信只 wake 一次；a2/sa2/sp2、tm2/tm9 重复入队/维护/重启无新增；ss/shttp 重复 GET 原库字节与调用数不变。源码的 owner._objective_signature/no_progress 与原票去重提供进一步机制。没有据此宣称任意外部时钟/所有来源损坏/无限嵌套均已穷举；本阶段无需为此重跑成功包。

## 当前权限门与复用限制

| 动作 | 必须当场核 | 可以复用的不可变证明 |
|---|---|---|
| 领取/应用 | 当前 project/review、任务/修订/作者、原 dispatch 绑定、依赖适用版本、原决定作用范围 | 原来源身份、冻结 schema、原 raw/receipt/application、原 workspace 版本 |
| 模型外发 | actual wire、用途/目的地/route、当前链与许可、撤销/到期、账户明确可用性；未知原票不新发 | 原已付完整 wire/原 ticket/grant/result；同快照有效 source proof；工具提示随原 request 冻结 |
| 受控合成执行 | tool ALLOWED、typed input、精确任务/turn、synthetic scope/当前许可、attempt 领取和受控 runner | 原方法合同/设计及试跑版本；不能因候选或 lookup 存在自动升为已验证 |
| 正式计算 | `plan_confirmation` 精确 plan/hash/epoch/confirm → 独立 start.confirm_start → FlowV2 当前批准/代码/预算/链/open 等 | 只有仍适用的真实批准可复用；工程测试、角色意见、合成许可均不能替代 |
| 用户结项 | closure_confirmation → `project_closure.confirm` 显式确认、当前 manifest/preview、can_close、无活动 registry | 已冻结结项 receipt 只读；本轮 stop_round 不是结项 |

正式/合成/结项原负例与源码见历史 §55.369 的索引；本次未重跑。API 本机 operator 和 explicit consent 参数不是技术上的自然人身份凭证，不能据工程 fixture 宣称真实用户已经批准。

## L7 补齐项与最终证据边界

1. **Q1 已补：孤立交件的等待范围。** 审计发现原 `held = any(owner waiting/paused)` 可全局遮蔽独立交件。现 `_held_deliveries` 仅接受 summary/task_review 负责人原冻结 `claim.current_business_request.evidence.items`，精确绑定 `(task_id, work_id)`；coordination 等待不覆盖研究交件实审。仅 primary 交件要求负责人实审，assistance 已交回信明确可由请求者直接使用，不新增逐信审核。新增 q1a 中 `test_local_review_wait_does_not_hide_an_independent_paid_delivery` 实际通过：两份独立 data paid 交件，局部 task_review 只等待其中一份当前版本，另一份仍以原 work_id 提醒；两次查询调用计数及所有 SQLite 字节不变。该项为实际来源/本地投影 T，不冒充正常 resident 全链。q1a 同批另一纯结构用例因编辑时误放原测试尾块发生 NameError，不是产品失败；归位后仅复验失败项 q1b，1 passed/2.66秒。纯结构覆盖旧 work 不抑制新 work、coordination 不遮审阅、assistance 不要求 lead。实际场所在 `_tmp/ol/q1a/test_local_review_wait_does_no0`，未重跑已成功包；root 已承接核证。
2. **Q2 已补：当前互等解除正常入口。** root 报 `l7cycle1` 1 passed/15.27秒，本次读回 `_tmp/ol/l7cycle1/test_lead_resolves_task_depend0/workspace/owner-cycle-proof.json`，证据等级明确 `fixed-provider-owner-coordination-normal-service`。两份实际 owner 协调票/决定保留，原 alpha/beta 各沿原任务接回，独立 observer 交件；最终 summary 实审，正式批准/启动/官方调用 0。proof.calls 中 coordination 是业务阶段名称，不是恢复已删除的 provider.coordinate 首发。此项补的是当前入口，不是重新承认旧 slot 夹具可执行。
3. **Q3 已有业务完成和只读补核，不改原 pytest 结果。** `_tmp/ol/l7native1/test_first_owner_assigns_quest0/workspace/l7-native-readonly-proof.json` 明示 `evidence_level=fixed-provider-native-sdk-normal-entry-plus-original-readonly-assertion-correction`、`original_test_failure=raw-versus-normalized-default-fields-only`。实际原调用序列 lead owner→data→tool_data→method_harness 两步→summary owner，六原票全部 returned，job completed/plan、round_stopped、plan=null。实际新 `task_progress_v2`、独立 checkpoint（model 2/tool 1）、工具来源及规范化 raw 与 work 精确一致，正式批准/启动/官方调用均 0。原 pytest 仍 exit1；只读补核不能伪写该命令通过，也不需要为消除报表红重发成功原票。root 已读回核证，可按“F 业务完成 + R 断言补核”使用，非真实自主研究。
4. **V15 最终 A 保留只读核对已取得。** `_tmp/ol/l7-a-final-proof.json` 为 root 新核，不是旧值转抄：七 SQLite SHA 与 L0 相同，grants/receipts/request keys=59/59/57；returned/rejected/unknown=54/2/3；approvals/starts/compute_links 全 0。原 job 全列同基线，completed/plan、round_stopped、scope=round、delivery_status=blocked、plan=null、authorized_to_execute=false、closed=false。检查点/原件由七库未变覆盖；原三 unknown 不改。提升后 Win32_Process 只读筛 python/pythonw/node/msedge 的项目/A/outer 临时路径命令行，匹配 0；这是限定范围的真实进程观测，不是任何进程身份均不存在的证明。水位计无新运行证据，未为验收重跑。
5. **退休调用者已补核。** 当前 production 中 `SummarySlotReserved` 已无定义/调用；旧 coordinate/repair_coordination 发送 writer 删除，原 paid known/reconcile 读取保留。root 报 round/worker 缺 SDK 与退休路径七个不同定向用例通过，不把无新调用计数单独当负例。普通方法主任务缺 SDK 保留平台阻点，不 fallback 旧研究循环；下节外层 assistance/task_action 格式退修仍有不同职责，不应误删。root 已读回当前入口和退休结果；本次独立 rg 在 app/tests 无 provider.coordinate/provider.repair_coordination/SummarySlotReserved/collect_budget_stop/coordrepairwake/_wake_completed_ 命中。最终限定进程观察见 `l7-process-final.json`：项目/A/outer 路径筛查匹配 0。本审计不扩大无限嵌套恢复。

## 方法职责与外层格式退修的区别

本次仅静态审核，没有为下列每种组合重新运行模型或测试，也不扩大 4B 无限嵌套范围。

- `research_team_round._method_task_for_repair` 明确只接 `stage=primary` 且 `role=method` 的原方法请求；当前主方法的设计、工具、合成试跑与修订由 `_run_method_sdk(..., repair_claim=claim)` 接原任务/检查点。缺 SDK 当前保留平台阻点，已随退休审核核其实际调用者，不切回旧方法研究循环。
- `team_assistance_repair._base` 只取原 peer 的终态 Reply 分支，指令为“只修订同一任务的普通终态回件，不输出工具、派工或进度动作”。它修协助信件的交接合同，不允许在该回件中搭建方法、调研究工具或代主任务试跑。
- `team_action_repair._base` 从原 rejected reply 精确选择单一 `task_progress/ask_role/coordination_request` schema，指令为“只修订同一步骤的该动作，不提交终态成果，不输出其他动作”。方法角色也可能提交这些平台交接动作，修该动作的格式不等于重启方法内部研究循环。
- 两者经 `Provider.repair_role`：先读原 known、unknown 等原票，再调用精确 `repair_<role>`。`_role_repair_projection` 核 stage、task、原 source/producer、当前 family/claim、材料及原 rejection；域 receive 应用到原 peer/work 或 checkpoint/请求，平台故障继续按 L5A 留原件，不伪装研究 failed。
- 因而当前方法 assistance/task_action 的 `repair_role` 是有独立职责的外层格式/动作退修，不应仅因名称有 `repair_method` 就当旧 Deep Agents 内部循环 fallback 删除。真正研究设计、validation 或试跑退修仍应主方法 SDK；不能在协助或动作格式通道承接研究任务。

## 模型不限调用的残留守卫审计

当前 `chain_budget.TeamObservationLimits/TEAM_OBSERVATION_LIMITS` 强制 model_calls/tokens/cost_micros/rounds=None、compute_attempts=0；带 team_authorization 的新 chain.create 必须采用该模型。`_capacity` 与 `model_capacity_reason` 对该授权走用途/范围/当前许可核验，不按模型计量作硬额度。

`research_role_transport._call` 曾留 `usage.model_calls+1 == limits.model_calls → SummarySlotReserved` 的旧有限票保护。在新观察型链上是整数与 None 比较，条件为 False，不构成当前隐性调用上限。对旧有限链仅是历史运行残留；当前 primary/owner/repair 发送来源本身要求实际 team_authorization。root 已退休该分支，本次 rg 生产目录无 SummarySlotReserved 命中；本审计不改代码、不改旧有限票，也不把它扩及正式计算或新闻路由。

## 旧 no_progress 运输测试源的退休判断

`tests/test_team_owner_work_resume_transport.py` 不应继续作为当前可执行用例：它主动调用已退休的 `provider.coordinate/repair_coordination`，制造旧 terminal hold 入口，普通 method 回复且带旧 Progress 字段；本次只读搜索未发现其他测试跨文件导入它。正确处理是保留原源码只读副本/hash与原测试现场、退休该旧协议源，不为测试重开生产 writer、不生成新旧协议票，也不写兼容适配。root 已删除该旧可执行源并保留 `_tmp/ol/retired-tests/test_team_owner_work_resume_transport.py.txt` 与 `retirement.json`。本次独立只读核源不存在、归档 SHA256 与记录匹配（FED5C4E9…123FA），历史 §55.86–87 原场不动；本审计未操作生产文件。

但退休旧夹具不等于删掉它的安全义务，覆盖按下表保留：

| 原义务 | 当前可复用来源 | 是否当前精确组合已重验 |
|---|---|---|
| 负责人重述同拒因不能冒充进展 | 本阶段 outer_assignment_contract.test_rewording_rejected_review_does_not_evade_no_progress_detection；of1 实际 paid 不同坏 JSON 仍 no_progress | 是，对应新动作/格式边界；不能冒充“新 related work”完整组合 |
| 首次协调无需伪 terminal；旧未标记 claim 不偷接管 | 本阶段 outer_assignment_contract 初始 coordination/拒旧 unmarked claim；n4 与 l7cycle1 正常 owner_work 入口 | 是，旧 fixture 的 terminal 激活形状已经不是新入口需求 |
| paid/source/当前绑定优先核；平台故障不篡改原 claim/raw | ob1、psc5、eb1/6/7/8；真实新 paid 交件/实审由 sa2/sp2/dr1 等证明 | 是，各具明确等级，不宣称所有 paid 造假组合已穷举 |
| 未付 no_progress 或第二 related work、不符 paid raw 拒发；all-related 逐原完成记录核证 | 历史 §55.86–87 七唯一运输验证，包含首次 owner 已有第二 work 也要核独立 paid | 本阶段未原样重跑。原 helper/paid 守卫未因删除旧 writer 而放宽，明确按历史只读证据复用，不冒充现 fixture 通过 |
| wrong from/completion/cross-owner 与第三 work 到达不换原 unknown claim/ticket | 历史 §55.86–87；本阶段 t2/t4 原票唯一性及当前状态分类、A 历史三 unknown 保留 | 精确 no_progress+第三 work 组合仅旧证据；运输共性本阶段已验，不跨片段冒称整组合 |

`test_team_summary_owner_resume_transport.py` 仍有旧 Progress 字段，不能仅换名字就声称它是当前可运行替代。历史 §55.100 的正常 summary no_progress→实际 helper work→同 owner 接回可继续作历史证据；本阶段声明格式变化不重写该原件。只有后续改动触及对应 resume resolver/paid 闭包，才把必要负例移植到新 initial-owner 夹具，不能为了让旧测试绿而重开旧发送路径。当前本审计没有发现需要扩大至 4B 无限嵌套验收的新义务。

## 人工依赖与成本口径

- 当前工程固定了模型答案、模拟故障、部分时序边界与工程授权，因此新正常链不算角色真实自主选方法或自主解决研究问题。
- t3 运输恢复含显式人工工程核证。L6 closed 投影是标记清楚的工程冻结事实，不是代用户结项。
- H 级真实研究证据仅沿原 A 历史：局部合成试跑和有据上报/负责人实审；完整方法、正式计算与前端研究结果均未完成。
- 本次只读审计未新发官方模型、未启动计算或服务。工程总墙钟未单独计量，实际供应方账单未知；各历史测试时长和 mock 票数仅为工程观测。
- 明确暂缓：活跃实网请求强杀、协助再次失败后的无限嵌套恢复、A 新研究推进。暂缓不改变原票核证、权限或历史保留要求。

本审计结论：D1–D8、V01–V16 可按表中明确等级及复用边界汇总外层工程验收；Q1/Q2、原生 SDK 业务/只读补核、退休路径与 A 最终保留证据均已取得，无本审计新增阻断。当前仍无真实完整正向研究闭环。原生用例原 pytest exit1、旧精确 paid/no_progress 组合未本轮重跑、限定进程筛查范围、工程人工与暂缓项均原样披露。root 负责最终施工历史/SOP/交接同步，本文不授予研究恢复、正式计算或结项权限。

