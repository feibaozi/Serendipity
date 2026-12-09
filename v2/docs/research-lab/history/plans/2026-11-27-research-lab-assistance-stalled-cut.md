# 协助任务停滞：负责人接回与父任务处置消息

2026-11-27。§1 保留首次正常红，当前停止切片已接通固定供应方正常服务及原票恢复，见 §9；完整 helper 改派未实现。承接[后继任务方案 §8](2026-11-27-research-lab-task-successor-cut.md)、[停滞接回与负责人本人返修方案](2026-11-27-research-lab-stalled-review-cut.md)。遵循[协作 SOP](2026-11-27-research-lab-collaboration-sop.md)与[研究决策手册](../../2026-11-25-research-decision-handbook-v1.md)：负责人控制全局，角色可自主协作；程序不代角色判断研究价值。只用原 E 形状的工程固定供应方，不引入第七题，不重跑水位计。

## 1. 实际首次断点

新增正常节点：[test_team_assistance_stalled_api.py](../../../../backend/tests/test_team_assistance_stalled_api.py)，`test_assistance_no_progress_reaches_lead_without_replaying_seen_failure`。沿正常应用 lifespan、GET、POST `/team-review/jobs`，仅替换供应方 `send_once`；没有手写派工、求助、family、claim、producer 或应用事件。

真实经过：

1. 负责人派独立 data 与 custodian。data 第一张 paid 票发 `ask_role(observer, continuation=None)`。
2. observer 按真实 assistance 的 PeerAnswer 合同回件，但 refs 非法；原 paid raw 本地保存，helper 失败并发布原 `peer_failure`。
3. data 第二张不同 paid 票实际收到该失败的 message_id，自主返回 `task_progress.wait_for={kind:'peer',request_id:原请求}`。checkpoint 的 wait_basis 钉住本次已见失败，不是新造等待 ID。
4. helper 本人 `repair_observer` 仍未纠正同一客观引用错误；只换 finding/非法引用值，真实 assistance family 判 `no_progress`。不再产生新修订 claim。
5. custodian 原独立 work 已提交。父任务等待新消息，helper 仍 failed，负责人没有收到该停滞。

执行：本地 `require_escalated` 固定供应方，进程句柄 48606，正常 exit 1，11.18s。首次失败在新测试第 157 行 `assert owner_inputs`，实际空列表。job=`waiting`、reason=`role_repair_wait`；不是运输 unknown、模型未返回、来源账单缺失或正式研究停止。

六张唯一模型票均 `returned`：

| slot | 原票前缀 | 本轮事实 |
|---|---|---|
| lead | `44941506` | 原题内派工 |
| custodian | `6fd1fe77` | 独立成果已保存 |
| data 第一张 | `90f106fe` | 原协助请求 |
| observer | `d9744481` | 原 helper 错 refs 回件 |
| data 第二张 | `6b2d8fe6` | 已见失败后等待该请求新消息 |
| repair_observer | `ec526ee0` | 同一引用合同未改善，no_progress |

必要身份：project `894ed8af…`，version `66bf2b86…`，assistance family key=`d9744481…`（原 helper task_ticket），terminal result=`ef63992f…`，本人修订 claim=`acc6ed59…`。父 task=`20cbe313…`，helper=`8f0ab48a…`，request_id=`e23e08a5…`，原失败 message_id=`50e2d3b3…`。父 wait checkpoint=`4780ef2b…`，父 progress=`104ada68…`，独立 work=`38fb2fc8…`。

完整原现场位于根目录 `_tmp/assistance-stalled-normal-red`；原进程已退出。六票系固定供应方工程回执，真实外部模型调用 0、正式 compute 0、未批准/启动/结项。没有 review_stalled、最终处置消息或 summary 成功证据。当前测试的严格六票断言是**修前 prefix 证据**，接通后须明确升级为新行为断言，不能因新增正确负责人票而先在旧计数处失败；本轮保留原红，不改成预期失败或伪通过。

## 2. 现有接口与具体缺口

| 位置 | 当前已具备 | 本片缺口 |
|---|---|---|
| [team_assistance_repair](../../../../backend/app/research_lab/team_assistance_repair.py) | 从实际 helper dispatch、failed collect、对应 failure message 重建 base；原 role/tool producer、source_scope、request_id、parent_task_id、repair_of_failure 全保留；本人补正有 no_progress/Hold。 | terminal 只留在 assistance family，未进入负责人停滞待办。 |
| [team_stalled_review](../../../../backend/app/research_lab/team_stalled_review.py) | primary 的四字段 source、同题 lead scope、真实 dispatch prefix、负责人原/本人修订有效出件及 application。 | Source.stage 只接受 primary；pending_sources 只扫描 primary；_family 只核 primary origin；不能把 helper 改称 primary 绕过。 |
| [team_consultation](../../../../backend/app/research_lab/team_consultation.py) | 原 request、failure/answer/repair_answer 各有 message_id；view.messages 保留历史；合法 peer answer 才产生可引用 peer 来源。 | 没有负责人业务处置消息；只重发 failure 既不增加信息，也不能解除父任务对新 message_id 的等待。 |
| [team_dispatch](../../../../backend/app/research_lab/team_dispatch.py) | peer wait_basis 记录已见 message_id；wake_ready 只响应真实不同消息；原在途 packet 不变；已交父任务收到 repair_reply 会留 peer_review_pending。 | peer 消息/wake/replay 操作枚举没有处置分支；stalled_targets/stop_stalled 是 primary 停止合同，不能整体放宽 helper/parent 状态权限。 |
| [round/worker](../../../../backend/app/api/research_team_round.py) | 四槽 future、现有 jobs 与原票恢复；本人返修和负责人本人返修均有持久家族。 | assistance terminal 没有负责人任务；helper terminal 使 job 留 role_repair_wait，不能自行判断这是研究结束。 |
| [team_dispatch_summary](../../../../backend/app/research_lab/team_dispatch_summary.py) | 主任务逐项审阅，peer_assistance 单列；保存 work 时实际见到的 peer 消息与后来消息可辨。 | 未有 stopped helper 的真实 owner 决定/最终业务消息与父工作审阅证明。 |

## 3. 第一片最小来源与负责人输入

复用原 specialist_rounds，不增队列、snapshot 表或发送账本。Source 继续四字段，新增**明确 assistance 分支**：

```text
{stage:'assistance',
 request_binding: 原helper task_ticket,
 terminal_result_binding: 原assistance family.result.binding,
 terminal_status:'hold'|'no_progress'}
```

review subject/ticket 沿现有 `team-stalled-review + version + stage + familykey + terminalresult` 规则，角色 slot 仍 `review_stalled`。需要本人修订时仍 `stage='stalled_review'`、familykey=原 review.claim.binding、slot=`repair_stalled_review`；这不改变其下层 source.stage。

新增 assistance source 核查应直接复用 `team_assistance_repair.require_base(current=False)`，独立证明：

- helper 原 kind=assistance、实际 role、task_id、原 request binding、原 ticket、真实 ordinary/tool 产出 wire；不可由 bad raw 自述身份。
- 原 consultation.request_id、parent_task_id、实际平台生成 helper task_id；原 ask 来自哪张真实 paid 原角色/工具/动作返修票。
- terminal family 的 exact result、实际 repair paid 票及完整原点祖先；没有 returned 业务终态就没有 owner 待办。unknown 不升级、缺账单不妨碍有效 returned。
- repair_of_failure 仍对应原 helper 本步确切 message_id/binding，旧失败和原坏答仅本地保存。不能取最新任意失败替代本次来源。

负责人输入沿现有 lead scope：原题、最低交付、本题已审 seed 全范围及必要的真实安全派生意见；任务状态/确切 work/progress、safe_errors、已验证的 Hold 理由/重开条件。另提供必要的 `peer_context`（建议字段名，实施时一次冻结）：request_id、parent_task_id、helper_task_id、原求助 question/decision_use、原失败 message_id、父任务当时状态/原 binding/是否已见该消息。原求助是已获准角色意见，不能夹带原坏答。

`dispatch_binding` 沿现有真实 prefix 冻结输入。fresh 仅核相关 helper 当前 failed/原步 binding、原 request/terminal 及材料版本；父任务独立进展或无关 work 返回不使原 paid claim 无效。known/history 核已保存 claim、真实阶段原件与当前来源，不以当前全部 head 重新解释过去。

本片 first action 只接受停止**确切原 helper**，affected_task_ids 必须恰为该 helper。父 task 不是 helper 的 depends_on 后代，不能纳入自动停止集合。primary 原 stop/replace 能力与授权范围不改；assistance 尚未实现 replace 时不要把 primary replace schema 直接外借。后续改派仍需完整合同，见 §6。

## 4. 最小应用及可区分的业务消息

沿当前 reviewer receive/本人修订 savepoint，按明确 source.stage 选择 helper 应用分支。建议同事务依次保存：

1. owner 原或有效修订决定、实际 effective_raw/effective_producer/repair_binding；原 raw/producer 保留。
2. exact helper 从 failed 变 stopped 的 dispatch 事件，指向 source、原 request/helper binding、review claim/repair、实际 producer；原 collect/family/workspace 不改。父任务状态不在这个停止事件中编辑。
3. 原 consultation subject 追加新的 **disposition 业务消息**，与 dispatch 的父任务消息镜像配对；新 message_id 由实际 journal hash 生成。
4. reviewer application 回指实际停止应用原件，并能追到 disposition 的真实 message_id。避免把自身 hash 填入同一原件造成循环。

建议业务消息 `op='disposition'`、dispatch `op='peer_disposition'`（实施时冻结单一名称，不留 alias），至少携带：request_id、helper_task_id、parent_task_id、source、原 failure message_id、owner claim_binding、repair_binding、effective producer、有效 stop 决定/理由、实际停止事件 binding。所有字段均从现存原件重建，不信调用方自填 `authorized=true`。

这条消息不是 PeerAnswer：**没有 supported/finding/数据 ref，不注册 `peer:<request_id>` 成观测来源**。它仅说明负责人已如何处置这个协助任务和仍有什么缺口。原 failure 保留；consultation.view.messages 增一条不同身份的消息，answer 仍可为 None。父任务收到明确处置后由自己决定继续核查、再问同事、提交局部工作或向负责人提出问题；平台不代它写最终 DataReply。

**本地原件与父任务外发投影分开核。** 负责人可能读取本题更宽的已审材料；这些不能因出现 disposition 就自动进入原父任务的窄 scope。本地 journal 保留完整有效决定/理由及实际 owner 输入来源。父下一票可接回本请求的结构化处置事实、身份和应用指纹；完整理由或其他自由文本只有其真实输入来源均在父任务本次获准范围内才可随行。范围不足时明确理由尚不可见，不由开发者改写研究理由，也不把它伪装成无来源状态字段绕过范围守卫。后续需要共享更宽研究意见时由负责人明确分派本题已有许可范围；已发父票保持原样，不隐式扩料。正常同范围正例之外，应有宽 owner scope→窄 parent 零越权外发的定向反例。

若父任务只是按已有 dataset 说明实际材料缺口，可沿原材料引用；业务处置的发生由工作区 assignment/messages 来源链证明，不能据此补造已支持的覆盖观察。后续若需将决定注册为可引用方向性来源，应另给明确 purpose 与准入，本片不借它取得 data.observed 权限。

幂等：同 source/有效 owner claim 只产生同一 helper stop 和同一消息；重复 read/intake 不追加。receipt unknown 只读原票；不同 raw/producer、错 request/source/message/app 拒冲突。technical fault 在 helper stop 与消息/application 之间发生时全部回滚，不留“helper 已停、父任务永远收不到处置”的半完成。

## 5. 父任务三种边界

| 父任务当时情况 | 必须怎样处理 | 不得怎样处理 |
|---|---|---|
| 已在途 dispatched（含 continuation 独立工作） | 新消息先入原请求消息历史；不改现有 binding/messages/grant/paid 票。该步回件后，下个自然步骤收到完整历史及这条未见 disposition。 | 撤回、重发原父票，或把后来 owner 决定塞入正在发送的旧 snapshot。 |
| 已见 failure 后 waiting_input，等待该请求新消息 | wake_ready 仅在真正新 disposition message_id 与 wait_basis 不同时唤醒一次；下一 role request 含旧 failure + 新 owner 消息及出处。继续沿原 task_id 的新步骤，不复制研究任务。 | 重播已见 failure、定时空问、把 no_progress 本身当新协助答案、看到 helper stopped 就直接写父角色 final。 |
| 已交件 returned（可能已经消费 failure） | 原 work、原 receipt、原提交时 peer_messages 不改；追加 disposition 并标局部 peer_review_pending/待审来源。尚无 summary 时需父角色或负责人明确审阅这条新增信息，才能继续汇总；已有 summary/计划时保留版本，按局部重开合同接回。 | 将旧 work 伪标成已经读过新消息，直接改旧 reply/已审 summary，或因为新消息来了而重问其他成功职责。 |

现有 `peer_repair_reply → peer_review_pending` 是可复用的入口形状，不代表第三行已闭环。需实际检查调度/summary 对 pending 的消费和门控，不能只新增一个 bool 就称审阅完成。第一正常红覆盖第二行，另外两行是后续单独增量；本轮没有刻意造在途异常或跨题拼接。

## 6. stop 首片与完整改派的区别

stop 只解决“负责人能接回一个确切 helper 业务停滞，父任务能收到有出处的最终处置”。不是协作长期菜单上限，更不等于研究停止/结项。

后续完整 helper 改派必须保留同一求助上下文，同时区分每个承办 task 与 producer：

- 负责人给完整新 helper 的 role/goal/completion_criteria/refs/depends_on/approach/decision_use；同角色不同办法或换职责均由负责人选，不由工程填。
- 平台生成新 assistance task_id 和 creator/application lineage，不借 primary successor 冒充。原 helper stopped/replaced_by、原失败/本人修订家族、原父请求和所有旧消息保留。
- consultation 当前 `view.task_id` 固定最初 helper，`_answer_context` 亦校 `request.task_id == job.task_id`；需要明确 assignee lineage，真实新承办答复才能归这个 request。不能只覆盖 task_id 字段或“旧 proof 不符就试新 proof”。
- 新承办仍输出通用 PeerAnswer 或合法自主动作，不套 DataReply；有效回信带实际新 task/work/paid 原件及原请求上下文。父任务自行采用、再问或修订。
- 材料来自本题已审与发起者/负责人本次有权分派范围，真实 tool/prototype/peer 来源逐根核，合成原型与业务决定仍不能洗成正式观测。
- 精确重复只防版本/派工/票据空转，不用措辞相似度或次数阈值判研究价值。合法不同办法在同权限内不因没有新数据一律拒绝。

这些尚未实施，需在 stop 正常接通后另取改派正常红；不扩成统一编排配置层或另建队列。

## 7. 最小施工归属与判据

| 增量 | 修改重点 | 对应新增判据 |
|---|---|---|
| assistance source 与负责人域 | team_stalled_review Source/_family/pending_sources/prepare/current；team_rejection 的本人修订复用同 source，不改 stage key。 | 原 helper/terminal/ask/failure/paid ancestry 准确，primary 成功证据承接，wrong stage/source/unknown 零新发送。 |
| 明确 helper stop + disposition | team_dispatch、team_consultation、workspace/summary 必要接点；同 journal、同事务。 | 只停止原 helper，父/独立 work 不改；新消息 distinct，旧 failure 保留，无假 PeerAnswer/peer source。 |
| 运输与 runtime | Provider 真实 assistance terminal proof、owner 原/repair 票、known/read；round/worker 自动发现与常驻恢复。 | 真实 owner paid → 应用/消息 → 父新步骤，原 observer/repair/父旧票不重发；未知仍只读。 |
| public 与摘要 | 原求助/旧失败/owner 处置可辨，父提交时实际见到什么、旧成果是否待局部复核。 | 不显示旧坏答或本机路径；summary 主任务与 peer_assistance 各有确切身份；不静默消除缺口。 |

**唯一下一步**：按本红的真实 assistance family/source，实施“自动发现负责人待办 → 原负责人真实票 → 仅 helper stop + distinct disposition 同事务 → 已见失败的父任务按同 request 新消息恢复”的最小端到端切片，再将本测试从修前六票 prefix 断言升级为完整实际新行为。先接通这条同题链，再补在途、已交父任务局部审阅及完整 helper 改派。

通过必须来自同一正常应用场景，不能用 primary stop、旧 assistance 修订成功、固定返回、安全 waiting 或开发者写事件代替。用户仍只参与真正意图/材料/权限关口；具体正式计算计划必须用户批准并授权启动，结果前端交付后由用户决定结项。

## 8. 本轮冻结的域接口（来源域已验，正常链尚待应用/运输联验）

仍使用 `prepare(db,version,source,project)`、`replay`、`require_claim(...current=)`、`repair_base`、`require_repair_base`、`receive`、`receive_repair`；没有另建队列或第二份 source 表。`Source.stage` 明确为 `primary|assistance`。`_family` 按实际 stage 调 `team_primary_repair.require_base(False)` 或 `team_assistance_repair.require_base(False)`，安全错误也按原 family.stage 校验。

packet 和 repair base 的 `peer_context` 为必需字段：primary 明确为 null；assistance 严格九键 `request_id,parent_task_id,helper_task_id,question,decision_use,failure_message_id,parent_state,parent_request_binding,seen_failure_message_id`。来源是原 consult 请求、family.origin.repair_of_failure 对应的确切失败消息，以及 `dispatch_binding` 实际日志 prefix。`seen_failure_message_id` 只认该 prefix 中父任务原派发 packet.assignment 已投影的同一失败，不借后来父任务 head 补写历史。

`decision_schema(packet)` 对 assistance 仅返回 StopDecision，affected 只能是确切原 helper；`decision_options` 的 allowed_roles/dependency_task_ids/redirect_task_ids 都为空，allowed_refs 仍为实际负责人材料。safe_errors 保持七字段 shape；assistance 自身不取得 primary replace 权限。负责人本人返修仍 stage stalled_review，完整保留真实下层 source 与 peer_context。

`_apply` 的新分支只调用 `team_dispatch.stop_stalled_assistance(db,version,original_packet,decision,producer)`，返回真实 stop row binding；review.application 为 `{kind:'assistance_stop',binding}`。primary 原 stop/replace 分支不改，replay 按 source/action 明确区分三种 application。helper stop、distinct disposition 和父任务后续的实际完整链由应用/运输/runtime 联验承接，不能仅据这里的域通过宣称全链完成。

新增域文件 `test_team_assistance_stalled_decision.py` 首两条实际红：pending_sources 返回空、Source 拒 assistance；修正后两条通过。另七条新增边界通过：父独立新步骤不作废原 claim、四种 peer_context 伪字段拒、Hold 与错误 primary 改名、负责人本人返修安全合同和不越权解析。此类 SQLite 固定工程证据不等于官方角色真实自主研究；原 §1 六票正常红本轮未重跑。

## 9. 停止切片当前回执与下一功能

历史 §55.47–49 已记录：新来源域九项、派工/消息域八项、运输十二项通过；原正常红升级完整新行为后通过，九张唯一 returned，父角色实际新步收到旧 failure 与 distinct disposition 再自行交件并汇总。公开 message 文本遗漏曾有真实集成红 15.53 秒，补新 kind 的原有效理由后 12.28 秒通过。只读组件新 stage/业务消息展示红转绿，tsc 通过。所有模型决定固定，不能据此称真实自主研究完成。

实际新事件名为 `assistance_stopped`、consultation `disposition`、dispatch `peer_disposition`。`require_disposition` 返回完整真实 consult 消息，核 stop/mirror/review/application；actual paid 留运输核。父 history/latest 统一 `disposition_projection`，无 `source_scope` 全文，仅 scope_fingerprint，宽 owner 理由在窄父 scope 标 reason_visibility=outside_parent_scope。业务处置不能变成 PeerAnswer 或 peer 观测来源。

两个新增正常恢复节点 16.33 秒通过：owner paid-before-intake 原票恢复最终九票、一次停止/一次消息；unknown 六 returned+一 unknown，无停止、消息或 summary，独立成果保留，重复通知不重发。只计同进程维护，不称跨重启。父在途与 returned 的保留只有新增域证据；已交父任务自动局部审阅仍待接，不能凭 peer_review_pending 布尔值声称完成。

共享检查四文件四十一项先三十三绿、八处旧 assistance 夹具失败，producer.wire_hash 仍按旧 sent.messages 计算，和已有全角色 tools.messages 实际 wire 不符。仅把旧夹具 producer 改为已核 base.origin_producer，八失败单复 2.92 秒通过，原三十三不重跑，不放松生产 paid 守卫。

**当前唯一下一步**为 §6 完整 helper 改派的正常红与明确 assignee lineage：原 ask、原 helper/失败/本人修订不覆盖，新承办仍是同 request 的 assistance 并输出 PeerAnswer，父自行使用真实答复。负责人原或本人修订决定必须有实际 paid creator；不能靠追加本地任务取得运输权。新 helper 的具体目标、判据、不同办法由负责人选择，既有模板不是研究手段上限。先冻结最小来源、scope 和消息接口再实现，不在本文件把未来机制预写为成功。
