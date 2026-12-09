# 任务动作返修停滞交负责人：来源阶段与任务类型分离

2026-11-27。保留最初盘点和正常红；当前primary/helper固定正常改派与primary恢复已有回执，见§9，不代表真实自主研究完成。承接[协作 SOP 第四包](2026-11-27-research-lab-collaboration-sop.md#package-4)、[负责人停滞处置](2026-11-27-research-lab-stalled-review-cut.md)、[主任务后继](2026-11-27-research-lab-task-successor-cut.md)、[协助改派](2026-11-27-research-lab-assistance-reassignment-cut.md)。本片复用同一任务表、负责人队列、拒收家族和付费来源证明，不引入第二套派工系统。

## 1. 实际缺口与证据等级

现有动作返修已经区分 task_progress、ask_role、coordination_request，并可保存本人 Hold 或 no_progress。它们统一属于 rejection stage=task_action，origin.kind 则始终是 primary 或 assistance。动作修订成功的应用是 checkpoint、ask 或协调请求，不是研究成果 work。

当前负责人停滞适配只识别 primary/assistance 两个拒收 stage，且多处直接把 source.stage 当 task.kind。因此 task_action 本人修订进入终态后，现有常驻发现不会把它送到负责人。这是共同接点的缺失；不能通过将实际家族伪装成 primary，或让固定模型改为普通终答来规避。

具体代码依据：

- [team_action_repair._base / require_base](../../../../backend/app/research_lab/team_action_repair.py)：body.kind 来自真实 job.kind，action_kind 来自确切 failed collect；family 实际查询 task_action。普通/工具原 producer 与 source_scope 已分别冻结。
- [team_stalled_review.Source / _family / pending_sources](../../../../backend/app/research_lab/team_stalled_review.py)：Source.stage 仅有 primary/assistance，_family 要求 origin.kind==source.stage，扫描也只含这两个 stage。
- [team_dispatch._state / stop_stalled / helper stop与改派](../../../../backend/app/research_lab/team_dispatch.py)：事件重放、终态家族读取和 helper failure 身份有 stage 与 kind 的硬绑定，单独扩 Source 枚举不足以跑通。
- [research_role_transport._stalled_review_projection / verify_stalled_review_completion](../../../../backend/app/api/research_role_transport.py)：运输目前仅允许两个 source.stage，并据 stage 选普通终答 origin domain 与应用分支。

新的正常入口红已由工程代理实际取得：[test_team_action_stalled_api.py::test_task_action_no_progress_reaches_its_lead_without_becoming_a_primary_final](../../../../backend/tests/test_team_action_stalled_api.py)，10.50 秒、session 19029 exit1。首次失败位于第144行 assert owner_inputs，实际为空。job waiting/role_repair_wait；data failed且无work；真实family.stage=task_action、origin.kind=primary、action_kind=task_progress、status=no_progress。原枚举错误和本人修订的同一客观枚举错误都已付费回件保存，独立 custodian work `4e455ef1…` 保留。

实际四张唯一 returned：lead `dc06ebbb…`、data/原family票 `18f56763…`、custodian `7c087796…`、repair_data `3cc691c0…`。零 checkpoint、动作 application、后继任务、summary 与正式计算。project `bbc2ba36…`、version `d931bdae…`、terminal result `ed92fbd5…`、本人claim `31388b8c…`；首红现场根 `_tmp/task-action-stalled-normal-red` 保留。固定供应方夹具为未来负责人明确选择完整 replace_task，尚未收到负责人调用，不曾写假 source/application 或改为 primary 终答迎合旧实现。

该证据为正常服务固定供应方工程红，不是真实模型自主停滞。已有 primary 普通终答停滞、helper 普通终答改派及动作成功返修的固定证据只作为可复用接点，不拼成 task_action 停滞已经通过。

## 2. 已由工程主代理确认冻结的最小合同

Source 继续严格四键，避免把任务类型塞进用于定位家族的阶段字段：

```json
{
  "stage": "task_action",
  "request_binding": "原 task_ticket",
  "terminal_result_binding": "该家族实际 hold/no_progress result 行 binding",
  "terminal_status": "hold 或 no_progress"
}
```

stage 枚举扩大为 primary、assistance、task_action；它只负责定位 rejection 家族和原付费祖先。task_action 不会成为任务 kind，也不会成为新的角色。

负责人 packet、repair_base、公开 stalled_review 另增加必需的 task_kind，值为 primary 或 assistance，必须同时等于 family.origin.kind 与当前/冻结真实 job.kind。工程主代理已确认这项分离与公开字段；未来前端按 task_kind 显示主任务/协助，不能继续按 source.stage 推导。所有新生产记录显式提供该字段；不为缺字段旧记录添加 fallback，不迁移或改写封存包。

| 字段 | 唯一含义 | 决定哪些分支 |
| --- | --- | --- |
| source.stage | 原拒收家族的真实阶段 | replay、terminal result、safe errors、原 paid producer、动作 origin parser |
| task_kind | 原失败任务的真实类型 | affected、Decision 选项、stop/replace 应用、helper context/share scope、父消息 |
| origin.action_kind | 原失败动作类型 | task_progress / ask_role / coordination_request 原合同与失败说明 |

owner packet 可以另用 action_kind=实际动作或 null 的显式安全投影帮助负责人理解，但不能从坏 raw 的自由文本推断；若采用，普通终答来源也显式 null。不把这一可读字段作为 Source 身份的一部分。

Source 的 request_binding 仍是原普通 task_ticket，不能换成 repair_<role> 的 ticket 或 owner claim。原 request.binding、原 paid producer、本人修订 claim/result、owner claim/effective repair、实际任务应用是不同身份，均保原件。

## 3. 来源读取和冻结范围

### 3.1 读取真实家族

沿现 _family 做三个明确域分支即可：primary→team_primary_repair.require_base，assistance→team_assistance_repair.require_base，task_action→team_action_repair.require_base。不是注册器、插件层或可配置来源框架。

共同校验原 family.status/result.binding/status 与 Source 精确相等，origin.project/version/task_id/request_binding/origin_ticket 与真实 dispatch 一致，origin.kind 与 task_kind 一致。task_action 必须有已冻结的确切动作 base、原 failed collect、实际普通或工具 producer；不能因 task_action 也有 task_id 就放过来源。

负责人收到原题、最低交付、已审材料、任务/依赖与有效阶段证据、结构化 safe_errors，以及 task_kind/action_kind。旧坏 raw、原坏引用值和工具前的完整旧回件不转抄到 wire。Hold 的有效 reason/reopen_when 沿已有必要角色意见投影规则保留，缺账单不阻断有效回件。

### 3.2 current 与 historical

- fresh prepare/send/apply：原任务仍 failed、绑定仍为原失败步骤，家族仍是 Source 指向的终态；受影响目标仍可编辑。helper 还须是同 rid 当前承办，且完整 owner 范围可分享。已付费旧 owner 票不能因后继任务变化重新发送。
- known/summary/creator proof：按 packet.dispatch_binding 的真实 dispatch prefix 重建当时任务类型、依赖、材料、父输入和失败消息；调用原 action.require_base(current=False)。后来 successor/改派可以推进，不能要求旧任务仍 failed 或仍 active。
- 当前材料内容/版本确已变化，或项目已关、review/授权链已改变，沿现明确边界拒绝，不静默刷新旧 wire。独立任务有新 work/head 本身不使无关原件失效。
- historical 读取仍须核确切 paid 原票及 accepted/application；current=False 只取消“现在仍可编辑”的要求，不取消来源、版本和身份守卫。

## 4. 首个最小正常切片：primary 动作停滞直接完整换任务

首片必须让负责人真正选择 replace_task，不能先只实现 stop-only 并称完成。

1. 原 E/F 已审合成材料形状；正常 create_app lifespan 和 POST jobs 入队，客户端离开，真实 worker/provider/ModelAccess 运行，只有最终供应方 send_once 固定。
2. 合法首单派 primary data 与一项独立工作。data 给 task_progress（首红具体动作以实际夹具为准）合同错误；failed collect 保留原 raw/producer，没有伪 work。
3. 本人 repair_data 按同一原动作合同修订，仍同一结构拒因而达到真实 no_progress；不靠次数、token 或费用上限终止。
4. 服务发现 Source.stage=task_action，owner packet.task_kind=primary。负责人看到实际未决、safe_errors、材料和独立成果，给完整 replace_task 七字段 new_task，明确 approach/decision_use 和 redirects。
5. 沿 replace_stalled 新建真正 primary successor；旧任务 stopped+replaced_by，creator.source.stage 保持 task_action，新 id 仍由既有 successor_identity 生成。实际 workspace item、真实图与显式 redirects 同事务保存。不得修改已在途/已交件任务或首单历史。
6. 新 data 在正常角色票中看到 predecessor/creator_application/不同办法，固定供应方返回按实际新合同校验的终答（仅工程证据）；运输核原 action paid→本人 terminal paid→owner paid→实际 successor creator，不能凭本地 add_item 外发。
7. 负责人 summary 核旧失败与 action family、实际 owner 决定/应用、新 task/work 和独立 work；前端只读显示来源动作停滞与后继办法，用户仍可继续对话。

终点是用户可读的研究进展/缺口或待审预览，不是正式研究计算、批准、启动、结项或凭合同失败宣布问题无解。原 paid 成功票不重发；重复 GET/POST 不增加发送；真实调用与正式研究计算均为零。发送数量以实际测试 trace 登记，不预设票数。

## 5. primary 应用的最小改动

既有 replace_stalled 和 stop_stalled 都应识别真实 task_kind=primary，而非仅 Source.stage=primary。保留 _stalled_targets、_replacement_plan、真实拓扑和动态 item 逐一证明的原判据，不扩大普通 coordination 的可编辑状态。

dispatch 的 stalled_stop/task_replaced/assistance_stopped/assistance_replaced 新合同明确 task_kind（或从事件实际旧 job.kind 严格核，不从 source.stage 推导）；最终选一个统一写法，不能读取时双路 fallback。creator 四字段结构、原 Source、原 claim/effective repair 与 actual application hash 不变。事件重放可允许真实 stage=task_action，但必须核 task_kind、原 task_ticket 和 terminal 来源。

summary.stalled_reviews 同样公开 task_kind，与实际应用种类匹配：primary→stalled_stop/task_replaced，assistance→assistance_stop/assistance_replaced。task_action 本人未成功应用时，不添加 accepted action_repairs/checkpoint，也不造 work；owner 停止/替换是另一条真实 application。

## 6. helper 动作来源：另列必要增量，不能套普通终答 family

现 task_action._base 对 helper 只有 request_id/parent_task_id，没有普通 PeerAnswer 返修使用的 repair_of_failure。动作失败的 collect 已由 consultation.publish_failure 生成真实消息，但不是 task_action family 新造的一封消息。因此必须从现请求历史中按以下身份定位：

`request_id + 实际 task_id + 原失败 request.binding → 唯一 failure.message_id`

核该消息与原 failed collect、原 producer、dispatch peer_failure mirror、当时 assignee 注册完全对应。普通 assistance family 可再核已有 origin.repair_of_failure；task_action 不得伪造该字段、取 view.failure 的“最后一封”或按首 ask.task_id 猜承办。

helper 的 owner packet.task_kind=assistance、peer_context 与 peer_share_scope 沿既有 helper 合同。fresh require_assignee(current=True)，历史证明 False；原问 task_id 永远保留初始承办，改派后的任务按实际 assignee/task_id 处理。负责人可停止当前 helper 或在同 rid 中明确改派，不停止父任务、不把动作请求修订当 PeerAnswer。

helper stop/reassignment 应用的 failure_message_id 从该确切动作失败取值，完整 owner 材料/版本仍须全在共享 scope，除 _question 外由新 refs 显式覆盖；宽 owner 自由文本不能借窄 refs 外发。Disposition/reassignment 是业务消息，不注册 peer 观测 source。父 explicit wait 只因真正新 message_id 唤醒；inflight snapshot 不动，returned parent 仅待复核，不伪造重交工作件。

这个 helper 分支必须独立正常验：helper 动作坏→本人动作 no_progress→owner 同 rid 改派或停止→父实际新消息/新承办答复→父交件→summary。普通 helper 终答改派成功和 primary 动作停滞成功不能拼作该链已通过。helper 自身工具终答/工具动作原点再按确切 source_scope/turn 增量验，不预写全矩阵通过。

## 7. 必须核对的实际 caller

| 文件与函数 | 需要改变的真实判断 | 保持的现有边界 |
| --- | --- | --- |
| team_stalled_review.Source / _family / pending_sources | 接真实 task_action family，校 task_kind | 精确 terminal result、原 paid source、原家族不改 |
| decision_options / decision_schema / require_decision / _instruction / _apply | 按 task_kind 选 primary/helper 分支 | full seven-field replace；helper empty redirects及完整共享 |
| _body / _affected / _peer_context / _peer_share_scope / _require_frozen_facts / _require_editable | 生成与核 task_kind；helper精确动作失败消息；prefix历史 | 同一failed step；已发/已交任务保护 |
| replay / repair_base / require_repair_base / receive_repair | application种类由实际 task_kind 决定，负责人自身返修承接新Source | raw/producer保原，effective与实际应用同事务 |
| team_dispatch._state / stop_stalled / replace_stalled / stop_stalled_assistance / replace_stalled_assistance / 两个require_successor | 拆source.stage与真实任务kind，helper失败消息不硬取普通终答origin字段 | 原identity、DAG、不可变lineage、item/app逐一核验 |
| team_consultation.publish_disposition / require_disposition / reassignment相关caller | 从真实 source.stage读family，取当前/历史具体assignee与失败消息 | 旧ask/旧消息保留、范围投影、父snapshot不改 |
| team_rejection.safe_stalled_review_errors / stalled_review _claim_body | 按base.task_kind生成安全缺项与本人修订合同 | no_progress客观结构签名，不替负责人评研究价值 |
| transport._stalled_review_projection / repair projection / verify_stalled_review_completion / successor及parent消息proof | 新stage origin domain；应用按task_kind；拒因祖先按真实stage | owner paid、原动作paid、本人物理票、known/unknown不重发 |
| research_team_round._stalled_view / _with_summary / _stalled_records及summary proof | 公开task_kind；显示动作来源，实际应用择kind | 现future/队列/常驻wake复用，独立工作继续 |
| research_team_worker._wake_tickets | 发现新Source的ready事件即可，不另队列 | unknown原票只读，已确认未intake续收 |
| team_dispatch_summary._stalled_evidence / ResearchTeamReview | 新kind/source字段一致读回，成功动作证据与停滞处置分开 | GET/刷新零写、不增加批准/执行/结项按钮 |

实施时定向 rg `source['stage']`、`origin['kind']`、`repair_of_failure`、`request['task_id']` 的剩余分支，不能只放宽 Source 枚举。已存在 ordinary/helper successful paths 只按新增字段的直接影响验必要节点，不全量重跑成功矩阵。

## 8. 施工与验收顺序

1. B 从正常服务取得首红，保原 owner 应选完整换任务的固定方案，记录实际停态、trace、未产生的后继。工程主代理确认 Source/task_kind合同后再派源码归属。
2. B 负责明确三stage来源域、task_kind、schema/safe/errors与本人review修订；C 负责同一dispatch/summary/consultation真实应用，A 负责paid来源与fresh/historical证明；root接运行时/public/UI。共享文件单写，先发可import/core-ready再联验。
3. 最小域：primary action terminal→accepted replace→真实newitem/新job→实际work→summary。原子回滚至少覆盖owneraccepted后item/application中断，不手改数据库模拟用户授权。
4. A/主代理将首正常红转绿，核真实票与有效paid ancestry，原data失败及独立work保留；不把“只域通过”当正常服务通过。
5. 增量只验未知原票、已付费未intake、错stage/kind/动作原点、同源不同任务错绑和历史推进后known；先修新增断点，不重发隔离现场已unknown的票。
6. primary完整replace与stop来源都得到必要直接证明后，才接§6 helper动作来源正常链。工具原点及负责人本人再次拒收按确切变更处验；未验部分持续列未完成。
7. 新前端固定GET节点与类型检查单列工程证据。施工历史由root登记；本文件只描述本片合同与收到的新增事实，不改旧封存、旧回执或授权限额。

任何步骤均不替研究角色选方法或下一包；固定工程夹具的研究文字只用于验接口。本片不授权正式研究计算，不以合同停滞代用户退出/结项。真实自主解阻仍须同题实际角色回件独立取证。

## 9. 当前回执与承接

施工历史§55.56–59：来源域九个唯一新增节点、应用域八个、primary运输七个及必要原四应用回归通过。Source.stage与必需task_kind/action_kind分离，ordinary来源action_kind=null，没有猜旧字段fallback。primary原正常红转绿12.15秒，七张唯一returned，完整owner replace、新data work与summary/public；helper动作新正常首次20.54秒通过，十票，同rid改派challenge、真实PeerAnswer、父采用peer并summary，原family保持task_action且无伪checkpoint/application。

primary owner paid-before-application/unknown两个新增正常节点13.86秒通过，分别七returned一次应用和四returned+一unknown零后继，原票与独立成果保留。只计同进程维护，不称服务重启。primary/helper新stage组件分别4.37/4.32秒通过，tsc通过；仅固定GET，不拼作真实浏览器研究闭环。

全部研究决定及异常为固定供应方工程件，新增官方调用、样例worker、正式计算均零。helper工具动作完整正常、owner本人新source回件再次被拒的完整链、跨进程恢复、其他拒件stage与真实同题正式交付仍未全验。接下来优先复现已交父work收到新协助消息后的集中处置/局部复核；普通工作中回信仍直接使用，不逐封找负责人审核。已有summary/plan的版本重开独立列未验。
