# 按轮协作设计与工程核证（历史）

本文核证的是已封存的多 Agent 协作路线。当前单 Agent 主线以[审批与计算 SOP](single-agent/approval-compute-sop.md)及[QDC 数据库施工 SOP](../plans/2026-12-08-qdc-platform-database-construction-sop.md)为准；本文和 `round-sop.md` 的旧下一步不再执行。

## 2026-12-01 包5核证摘要（旧时点）


以下初始审计仍作修前基线，不能直接当剩余缺口。当前工程证据及逐项边界见施工历史§55.419–430；完整01–14只读放行矩阵与旧失败裁定位于根临时目录`package5-release-audit.md`，原回执保留。

|项|目前已直接核证的范围|仍未核证或未实现|
|---|---|---|
|01–02|无源原话建题、显式意图确认、正常服务派工；固定浏览器与HTTP|真实负责人自主对齐|
|03|完整已登记可研究目录发现、受控资格核查、角色采用到实际计划；联合22项及sp8/rp1/full2|未登记素材/预览尚无角色候选发现与可信登记衔接|
|04–05、08|固定轮主件、首件零审/末件一次审、正式与草稿分开、实审成功应用后下一轮；正常两轮及full2|真实团队研究决定、所有旧负例组合未逐一重验|
|06–07|主单/协助同角色FIFO、非抢占、等待可跳过、交件后协助、原票重启；定向正常服务证据|真实自然协助、任意深度嵌套恢复未验|
|09|实际Deep Agents SDK、实际合成失败/修订新执行/正式收件/实审；共享程序到编译及正式worker|模型输出固定，自主方法与实际科学适用性未验|
|10|当轮核证、WAL读写并发、同GET同快照定向通过；旧短长史测量保留|八时点广泛性能测量未全做，不称全站提速|
|11–12|原票不重发、现场权限、批准与明确start、表结果具体外发范围、复核及两轮持久解释；full2同工程课题|工程模拟批准限于夹具；真实批准/start/结项未发生；官方账户当前不可用|
|13–14|轮/队列及结果组件固定浏览器；实际API到正常前端79 GET全200、四API和两问刷新一致/原件哈希不变；旧4合同26绿，其他失败逐类保留；新增空来源旧模板GET500已2红→2绿|真实自主交付未验，未声称全库测试绿；源码升级后的旧计划失效如实显示，历史结果仍可读|

full2为固定模型、真实工具/worker及模拟用户关口的单项目工程链；科学问题明确partial。主库三层为3登记源/4预览/2素材，许可不可互换；全受控目录隔离承接不等于整个QDC已获研究资格。2026-12-01 22:31官方账户预检两个均unavailable，只是当前供应方前置，不改判工程实现失败。

本表为施工前静态源码审计；现状须结合文末“后续完善阶段基线”和施工增量读取。初次审计为静态源码及已有验收记录复核。表中的“已有”限定到所列能力。未执行真实任务或新测试；旧测试通过不能证明新轮次协议。当前目标规范见[协作设计](round-design.md)，整改包号见[施工 SOP](round-sop.md)。

|项／性质|实际实现和证据|缺口或应保留的行为|包|
|---|---|---|---|
|01 建题，明确冲突|[前端](../../frontend/src/pages/ResearchDialogue.tsx) 默认选第一份 research_allowed 数据；创建按钮需已选来源。[接口](../../backend/app/api/research_lab.py) CreateDialogue 要求 dataset_id，[会话](../../backend/app/research_lab/flow.py) create 查来源。|只凭原话仍不能建题。用户主动指定材料与系统自动选材必须区分。|1|
|02 意图接题，明确冲突|[V2 理解](../../backend/app/research_lab/flow_v2.py) packet 调用父类读取快照，_facts 和 preview 绑定数据能力；[团队入口](../../backend/app/api/research_team_round.py) context 找不到来源就拒绝。|只让表单传空仍无效。先贯通无来源的本地会话、负责人对齐与派工，模型外发仍检查实际内容。|1|
|03 全库发现，部分实现|dialogue.list_datasets、API 的 data-catalogue 提供目录；[派工编译](../../backend/app/research_lab/team_work_assignment.py) material_reference_issues 会核依赖材料闭包；负责人包合并 materials/source_versions。[角色工具指令](../../backend/app/api/research_team_tools.py)的 material_lookup 明确只读该任务冻结目录里的已命名条目；同处另有按角色开放的本地查询操作。|库内发现、任务参考资料、实际引用和外发范围四者拆清；不能让专员只能用负责人枚举的条目。多来源采用、缺资料可交代待实证。|1、4|
|04 轮与成员，部分实现|team_work_assignment.plan 发布任务；[派工状态](../../backend/app/research_lab/team_dispatch.py) 有 task_order、依赖及任务状态。技术链亦有 round_number。|未见该链足以保证“本轮主派单集合固定、收齐才审、决定只开一次后继轮”。不能按角色数、发送次数或现有技术轮次计数。|2|
|05 中间实审，明确冲突|[team_task_review.select_episode](../../backend/app/research_lab/team_task_review.py) 从有 review_dependencies 的等待子任务反查单份父交件并捕获汇总。[常驻 begin](../../backend/app/api/research_team_round.py) 主循环实际选择该 episode；owner 可在多个阶段派工。|新任务热路径须退休逐件实审、轮中新增主单及依赖指定版本单项审阅。旧已发记录仍可核读。|2、3|
|06 角色队序，未证明|dispatch 有 task_order/priority；begin 按 available、owner_packets、role_claims 等类别安排工作。|全局槽位及类别顺序不能证明同角色主单与协助统一 FIFO、一个角色无双领、遇阻可跳过。|3|
|07 协助，部分已有|[既有工程验收](history/plans/2026-11-30-research-lab-outer-lifecycle-report.md) 有直接回信与依赖分离，多角色同源调度主要是固定供应方证据。|补验主单交后仍可答协助、协助不算齐件、来信只唤醒请求者、同角色队首阻塞时仍能解环。|3|
|08 草稿、进度与正式收件，部分已有|dispatch.checkpoint、collect、_collect 区分进度和收件。历史 §55.403–406 证明过同任务续作及实际公共收件。|明确草稿自由、正式一单一件、不同内容冲突处理、严重更正走说明。受阻正式回复可收齐，技术错误须先恢复或由角色形成有据报告。|2、4|
|09 方法自治，已有局部实证|[Deep Agents harness](../../backend/app/research_lab/method_harness.py)、[工具入口](../../backend/app/api/research_team_tools.py)；§55.401–405 有真实定义、执行与修订。|保留工具与权限边界。matched 可能仅修改预期后复用输出；须明确实际覆盖和未验证部分。按新轮次交件待验。|4|
|10 历史核验，实测延迟|[负责人工作包](../../backend/app/research_lab/team_owner_work.py) prepare 合并先前材料与来源；[汇总](../../backend/app/research_lab/team_dispatch_summary.py) _issued_proof 展开派工、技术恢复、用户意图等，另有 proof_scope。§55.407 有约12分钟收件到领取的观察。|已定位展开路径，未逐函数定量。新轮审枚举当轮回件；缓存仅复用相同事实、失效有据。不得用全库删史或跳过验权换速度。|0、5|
|11 权限与模型运输，部分已有|[发送账](../../backend/app/research_lab/model_access.py) 有预留、发送前检查、已授权阶段。§55.402 仅对有证据的 reserved 未发恢复。|常规模型工作沿持续范围自动承接；角色不填票，不得混淆本地可读与可外发、供应方明确不可用与已发未知。|4、5|
|12 决定与正式关口，部分已有|owner work 有 result 与 application；[正式计算/审批](../../backend/app/research_lab/flow_v2.py)、[结果复核交接](../../backend/app/research_lab/result_review_handoff.py) 有具体绑定。research_lab.ClosureConfirm 要求 confirm_close，前端有结项预览和独立发布入口。|负责人回件可能返回后被平台拒收，技术补正不能算下一研究轮。待验一轮只应用一次、批准绑定正式计划、前端追问。|2、6|
|13 外层与前端，未验新语义|[调度投影](../../backend/app/api/research_team_schedule.py)、[工作器](../../backend/app/api/research_team_worker.py)、ResearchTeamScheduling 和 ResearchTeamReview 已存在。历史曾见目标已暂停而工作器仍活。|页面需显示应收/已收/未回、协助去向和等待种类。目标暂停、停领、在途、已退出分别验证；不自动取消未知运输。|5、6|
|14 指导文本与旧验收，设计冲突|specialist_skills、owner 工作包指令和派工 schema、历史 L1–L7 有旧的阶段实审与权限语义。|对齐运行时指令、测试预期、前端按钮和开发手册。只保留旧原件解读所需能力，禁止旧动作继续成为新任务入口。|0–6|

文档审计范围见[逐文件清册](round-doc-inventory.md)。旧案、付款记录和固定测试仅证明发生过什么。手册与主方案的旧版全文保留供既有章节引用，现行协作要求已重新编写。审计没有对未启动的业务承诺真实通过。

## 包1施工增量核证（2026-12-01）

上表记录初始静态基线；以下增量以施工历史§55.410–414及当前源码为依据。

- 01 已有局部实现。CreateDialogue/ResearchFlow.create允许未选来源，前端取消默认选源与空目录禁用；正常API及真实浏览器固定HTTP测试通过。单次创建、刷新和答复有证据；真实角色自主选材仍待验。
- 02 已贯通空能力的理解预览/授权/回件及无源链绑定，未确认拒首轮准备；确认API和负责人资格检查已固定通过。前端显式确认已过4场浏览器回归；正常常驻负责人发出双主单仍待验。不能把prepare资格校验当实际派工。
- 03 已确认data_catalogue有通用登记发现能力，而角色discover仅查已派盘中目录。正在接角色全库元信息发现，尚无新操作正常回件证据；选材/采用版本另待接线。
- 10 已有同一summary.facts入口的只读副本测量，短0.389秒、长127.249秒，指纹不变；累计剖析包含嵌套和冷启动，不用于声称生产端到端提速。


## 走读入口、现有测试与改判条件

|主链|源码定位（函数／组件）|现存证据如何复用，什么情况还不能判通过|
|---|---|---|
|对话与选材|ResearchDialogue 初始化选第一项并在创建请求中传 dataset_id；CreateDialogue 的字段有最短长度；ResearchFlow.create 和 packet 读取单一来源；ResearchFlowV2.understanding_preview、_facts、prepare_plan 亦读取来源。|建题、澄清、选材、批准要沿同一项目实测。计划和批准需要真实来源与快照，不应顺手删去执行前检查。|
|任务与审阅|team_work_assignment.plan 编译 review_dependencies；team_owner_work.prepare 生成“先采纳父任务才可继续”的指令；team_task_review.select_episode 和 research_team_round.begin 提供消费路径。|这条按单实审是明确存在的可达路径；不能据此推断每份回件都会唤醒负责人。两单并发、同角色多单、末件重投、一条决定应用失败再恢复都须新增轮级验收。|
|协助与容量|[容量测试](../../backend/tests/test_team_dispatch_capacity.py)约束队列未就绪时的预领取；[同事更正测试](../../backend/tests/test_team_peer_update_review_api.py)约束迟到更正不能默默采纳；[队列页面](../../frontend/src/pages/ResearchTeamScheduling.tsx)、[审阅页面](../../frontend/src/pages/ResearchTeamReview.tsx)展示现有投影。|保留去重、归属及迟到信息可见性。旧测试中触发单项审核的期望按新定义改；从正常派工验队序、仅请求者接信、齐件计数、用户刷新和负责人审阅。|
|方法工作区|[方法模型运输测试](../../backend/tests/test_method_harness_transport.py)覆盖工具来源、未完成调用、禁传路径和已验证消息；[角色运行时指南](../../backend/app/research_lab/specialist_skills.py)也影响真实角色行为。|工程回放可证明约束，A 的实际工作能证明曾有工具试跑和修订。二者均不能证明新版已完成一次同题正式交付。|
|历史证明与模型票|team_dispatch_summary.require_issued、_issued_proof、proof_scope 已存在，model_access.authorize 同时处理有限额及观测型路径。|单次去重票与系统总次数必须分清。不能只凭源码出现 max_calls 或预算错误就声称新路线一律限额。包 0/5 应追实际 purpose → grant → 发送分支，并在去掉重复核验前后用同一工作区测量。|
|真实完成与用户关口|[当时的施工记录](history/2026-11-21-research-lab-construction-sop.md)区分负责人意见 returned、应用 rejected、后继领取。|既有真实运行能证明专员提交和负责人给出具体反馈；该次意见没有成功应用。旧正式运行和 UI 记录可证明独立执行功能。新轮次的同题派工、齐件实审应用、授权启动、前端交付仍待同一工单验。|

结论范围覆盖研究业务正常入口、已识别的旁路、前端投影和关键存量回归测试；此处没有对所有运行分支作动态覆盖断言。权限、并发和时延必须用施工包中的相应负例或计量核实。

## 后续完善阶段基线（2026-12-01，覆盖上表的当前状态读法）

上表与早期“走读入口”保留为施工前基线，不应按其“默认选源”“仍生产逐件实审”等描述推定现在代码未改。当前范围以施工历史§55.410–417、当前源码及下表为准；施工安排见[新 SOP](round-sop.md)。本次只核已有回执并更新文档，未恢复真实运行。

|初始项|当前已实现或验证|剩余工作／新SOP|
|---|---|---|
|01、02|原话/未选源合法，理解/显式确认、负责人资格及正常服务首轮固定通过；前端无默认选源|真实负责人自然澄清与同题续作，包6|
|03|全库discover、快照/footer inspect、任务内adopt；实际SDK固定循环通过|观测资格核查与正式计划采用绑定，包2；真实角色选材包6|
|04、05|轮成员固定，主件收齐一次审，决定应用后开轮，两轮正常服务固定通过；新task_review/review_dependencies入口退休|中止/晚件、各恢复入口与遗留合同失败，包1|
|06、07|持久FIFO、两种直接协助、交后答信、非抢占、协助不计齐件固定通过|重启和技术补正共用占用，包1|
|08|一单一正式件、重复幂等与跨轮旧通知固定验证|严重更正和当前轮受阻/技术错区分，包3|
|09|A历史真实方法工具/执行/修订；新SDK固定目录工具链|新轮合成试跑→交件→实审接线，包3；真实自主包6|
|10|同入口短/长旧核证profile已测，未证明提速|按轮有限证明、八时点与持锁，包4，非关键广泛优化暂缓|
|11|原运输账与权限保留，协助守卫按真实任务类型修正并通过|当前动作权限/unknown/中止新发送及恢复联验，包1、4|
|12|新轮实审returned/accepted/applied与后继发布正常服务通过，旧正式批准启动能力可复用|真实来源计划衔接包2；同题真实批准/执行/交付包6|
|13|既有页面和调度投影存在；本次没有证明全量新轮看板通过|关键投影/暂停/在途/终态和刷新一致性包4|
|14|新写依赖/单件实审协议已退休，原签包只读解释保留|旧4项合同失败逐一裁定；指令、前端与回归对齐包1–5|

中止模块局部通过不等于所有API晚件恢复已验；源码推断的负责人回滚/归档风险须在包1正常入口核实。inspect的observed_coverage_checked=False不能被摘要写成“覆盖已验”。只有包6同题真实证据才支持真实正向交付结论。
