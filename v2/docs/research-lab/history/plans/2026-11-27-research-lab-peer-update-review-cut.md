# 已提交任务收到同事新消息后的负责人局部复核

2026-11-27。开工审计与切片设计；下文§1–7保留设计基线，“尚未”描述的是开工时点，最新实际验收见本段。承接[协作 SOP](2026-11-27-research-lab-collaboration-sop.md#package-4)、[原出件者接回拒因设计 §2、§8](2026-11-27-research-lab-rejection-return-cut.md)、[同请求协助改派](2026-11-27-research-lab-assistance-reassignment-cut.md)、[动作停滞处置](2026-11-27-research-lab-task-action-stalled-cut.md)。这里只补原题已有任务的阶段后增量，不创建独立研究题，不授予正式研究计算或用户结项权限。

**当前施工证据（历史§55.61–66）。** 新域、逐来源运输证明、同task新步骤、常驻领取与summary gate已接。request_revision→原角色新work→独立targeted审核→summary正常链28.42秒，maintain/hold两正常增量18.79秒；两阶段原票恢复/unknown四节点有回执。负责人坏决定本人新票修订到同一强链38.15秒通过，其初次修订slot的paid-before-intake/unknown两节点42.38秒通过；targeted修订正常恢复仍未验。组件固定GET及tsc通过，非真实浏览器连接全链。均为固定供应方工程验收，无新增真实模型或正式计算。下一正常红为hold之后真实新消息未能重开；已发布helper有效答复多版本、在途/已交件下游同步重审及已有summary/plan重开未接。完整研究目标未完成。

## 1. 当前已实现与没有实现的区别

角色尚在工作时，可以直接使用收到的合法同事回信；waiting 依实际 message_id 唤醒，inflight 的冻结 packet 保持原件。角色已经 returned 时，新的 peer_reply、peer_repair_reply、peer_disposition、peer_reassignment 会更新 peer_messages/peer_replies，并设置 peer_review_pending[request_id]=message_id。旧 work、旧 dispatch 与消息历史都保留。

这个 pending 标记证明“新消息已到”，没有证明“原角色重新思考过”或“负责人已决定旧成果是否仍成立”。当前没有自动生成按旧 work 与具体新 message 定位的负责人复核任务，也没有有效、可追溯的 acknowledgement。不能将 needs_peer_review 的前端布尔标记算成局部复核闭环。

已逐行核对，当前 peer 消息分支包含普通首次 peer_reply，不只包含 repair_answer 派生消息；若它在 parent 已 returned 后到达，也会置 pending。下一片仍必须以 actual journal 与 work.packet 中实际已见 message_id 的差集为来源，而不只读这一标记。另一个需要单独增量的时序是：消息在原角色 packet 发出后、collect 前到达，当时 state=dispatched，旧 work 随后提交但其冻结输入未见消息；不能用“消息行必须晚于 work 行”排除这种未审差异。该时序只是读码推导，尚无本片正常回执，不计已验。

新的正常服务红已实际取得：[test_team_peer_update_review_api.py::test_late_peer_correction_cannot_silently_adopt_parent_work_that_only_saw_failure](../../../../backend/tests/test_team_peer_update_review_api.py)，11.10 秒、session 92388 exit1。首次失败在第177行 assert not premature。Event 保证父角色先读旧 failure 并提交原 work、独立 custodian work 已保存，然后释放正常 repair_observer 的合法 PeerAnswer；summary 在新消息到达后才生成，排除了“旧 summary 指纹变 stale”的另一种情形。

实际 job completed，summary adopt 父 old_work，却仍有 peer_review_pending 指向新消息；没有独立局部 owner review、feedback 或父角色重交。七张唯一 returned：lead、data 两张、custodian、observer、repair_observer、summary。正式计算零，项目未关闭，can_prepare_plan=false；本红直接证明未审旧 work 被采纳，没有证明已生成正式待审计划。

project `2fe954f7…`、version `c9499cf4…`；父 old_work `0a7635b9…` 与原哈希保持不变，旧 failure `2615e81b…`、新 message `48bdd60d…`、helper work `2798f2cf…`、paid repair 票 `a149a800…`、summary 票 `34551d17…`、独立 work `097e8571…`。首红现场根 `_tmp/peer-update-review-normal-red` 保留。生产只读，未手造未来 action schema 或反馈/ack，不以固定旧调用数量限制未来合法续办。

上述是固定供应方的正常服务工程红，不是真实模型自主异常；此前普通修复/改派成功和 returned-parent 域保护不能拼成局部复核链已经通过。

## 2. 实际 caller 审计

| 当前路径 | 已有行为 | 确切缺口 |
| --- | --- | --- |
| [team_dispatch._state 的 peer 消息分支](../../../../backend/app/research_lab/team_dispatch.py) | 新消息到 returned task 后记 peer_review_pending，原 work 不动。 | `_state` 的 pending/done/terminal 只处理 review_pending 和旧 feedback revision，没有纳入 peer_review_pending；全队终态仍可 awaiting_summary。 |
| [team_dispatch_summary._packet](../../../../backend/app/research_lab/team_dispatch_summary.py) | returned item 同时带当前 peer_messages、peer_review_pending，以及旧 work 冻结的 peer_messages_at_submission。 | 三者可不同，但没有要求某个真实 lead review 明确覆盖差异；旧 work 仍被视为 returned/ok。 |
| 同文件 output_schema、submit、validate_admission_choice | 汇总按确切 task/work 审阅，能校选中数据/方法、adopt、readiness 和方法准入。 | 未要求新消息已有 ack；满足其他准入条件时，仍可 adopt 旧 work，并建议 prepare_plan。这里是读码确认的缺失守卫，具体正常表现另由新红记录。 |
| [research_team_round._with_summary](../../../../backend/app/api/research_team_round.py) | _reviewable_terminal、active repairs、关闭状态和可用 summary provider 决定 can_summarize。 | 没有因未处理的新同事消息而优先安排负责人局部审阅；公开 needs_peer_review 不阻正式推进。 |
| [research_team_worker._advance / _wake_tickets](../../../../backend/app/api/research_team_worker.py) | 正常 futures 已能协调 role、owner coordination、stalled review 和本人修订；长期服务可轮询已付费原票。 | 尚无 peer update review 的 ready/known/application 事件；不能只添加一个 panel 字段就称服务会自主接回。 |
| [research_team_actions._current / prepare_from_round](../../../../backend/app/api/research_team_actions.py) | 要求当前 committed summary，范围/receipt 精确，实际 plan handler 继续校准入。 | 没有独立 ack 守卫；若晚到消息已进入某次新 summary，但旧 work 未局部审阅即被采纳，现入口不会因 peer pending 自行拒绝该 summary。 |

需准确区分已有陈旧保护：若 **summary 已经生成后** 新消息才到，summary.status 会比较当前 packet 的 round_head/notebook 等指纹，发现 saved binding 已变化而返回 stale；plan `_current` 要求 summarized，因此通常会拒绝使用这份旧 summary。不能说已有 summary 完全不受保护。缺口是没有后续合法重开/局部复核闭环，以及 summary 尚未生成时不要求处理 pending。已存在计划的新证据传播与重开本片不验，也不据此宣称计划或正式计算已自动撤销。

## 3. 可复用的旧反馈能力及仍需人工处

### 3.1 实际可复用

[dispatch.feedback / review_revision](../../../../backend/app/research_lab/team_dispatch.py) 已有同一 task 新步骤、旧 work 保留、准确 revision/work 的负责人局部 review、依赖保护和幂等原型。当前 feedback 也已从实际 state job 取 assignment，不能再沿旧盘点说它永远只支持首单任务。

[research_feedback_transport.FeedbackContinuation](../../../../backend/app/api/research_feedback_transport.py) 有 ModelAccess、official DeepSeek live release、原 request_key、审阅和本人格式补正路径；其 simulate 参数不是“永远只能固定”的同义词。它需要预绑定 scope/issue/task/role、route、release，以及既有本地许可。

[research_feedback_receipts](../../../../backend/app/api/research_feedback_receipts.py) 在原 specialist journal 保存 permit、adjudication、specialist、review 及拒收原件，能按 revision/binding/work 校回件；read 只读取，不思考、不产生模型答复。现 worker._maintain_journals 只扫描已经存在的 feedback/coordination_request。

### 3.2 为什么不能直接调用一次旧 feedback 就算接好

1. 现 feedback(kind=progress) 只有 evidence_ref 在原 job.refs 内、来源版本确实变化、且该内容未被本任务旧步骤消费，才进入 continue。新 peer:<rid> 常不在原静态 refs；旧原料没改而同事补出了新答复，也不是原 refs 的版本替换。因此会转 adjudicate，不能据此宣布“没有新证据，不值得复核”。
2. feedback 的 issue/expected_head/当前 binding 由可信调用者传入，尚不自动来自具体 peer_message+old_work 的来源组合；人为调用它会把开发者的处置选择伪装成负责人决定。
3. 默认 lifespan 不实例化 FeedbackContinuation；维护循环用 state.local_team_feedback_inbox 或 receipts.read。没有预先写好的 feedback/permit/本阶段回件时，不会自动产生下一次判断。相关正常服务装配仍是人工/隔离调用能力。
4. 现 FeedbackContinuation 的外发 specialist 分支会携带部分旧 rejected_reply 以支持纯格式修订；本片处理的是有效旧 work 与新合法意见，不能直接照搬坏 raw 复述合同，更不能把旧错误整包抄给模型。

可复用原件、任务身份、事务和付费运输模式；不能保留两套新旧自动流程让它们抢同一 task。旧手工反馈仍作为旧接口事实，不能新增 migration、兼容层或假本地 permit 承接新自动授权。

## 4. 建议冻结的最小来源与领取合同

**工程主代理已确认本节来源与§5三分支技术边界，具体实现签名仍待分工冻结，尚未落地。** 使用一个具体的 peer update review 业务域，并进入当前 worker futures/队列与 specialist journal；不做通用审阅框架，不新增独立调度器。只对已阶段提交的 work 当前未审 updates 成批集中处置；工作中角色直接使用普通同事回信的权限不变，不把每封信都送负责人审批。

建议 Source：

```json
{
  "task_id": "原已提交任务",
  "old_work_id": "本次需要复核的确切有效工作件",
  "request_binding": "该旧工作件的确切原步骤绑定",
  "updates": [{"request_id": "已存在的同事请求", "message_id": "真实新消息行 binding"}]
}
```

updates 由同一原请求的实际 journal 中、该 work.packet 冻结输入未见且尚无针对该工作件有效处理记录的消息组成；顺序固定为真实事件顺序，不让模型填写不存在的 message 或 task。不能只按消息晚于 collect 的行号判断，也不能只查 peer_review_pending 或 repair 标记。source 不用最新 head 代替消息身份，不按角色名代任务，不只传 pending=true 或最新 finding 文本。

packet 冻结 project/version、phase、Source、原题/最低交付、实际 task_kind/role/目标/判据/不可变 lineage、old work 的有效安全投影、旧 work 当时已见消息、这次实际新消息与 paid/source ancestry、materials/source_versions、必要依赖事实、schema/instruction/binding。project/version/链/原问及 selected message 的真实 producer 必须逐一校；不携带 ledger/本机路径/原错误 raw。

父输入与全部新消息意见的共享范围沿现 answer_scope、require_failure、require_disposition、require_reassignment 和既有运输 paid proof 重建。负责人本地完整材料不能以狭窄 refs 清洗自由文本：发给原角色的复核意见，其完整产生范围必须被该新角色步骤允许；确需扩范围由负责人明确提出，不截断 finding 或默扩父权限。

建议最小接口沿现模块形式 prepare/replay/require_claim/receive；ticket 明确包含 project/version/phase/Source/claim.binding。初次研究判断只能来自实际 lead 票；同一个 source 重复轮询复用原 claim，已发未知只读原票，已 paid 未 intake 自动接回。代模型转抄或预写 decision 只属于人工工程装配，不能计自主。

## 5. 负责人决定及原角色的局部修订

### 5.1 初次增量处置

建议严格 Decision 三分支，不把研究方法枚举成模板上限：

- maintain：reason，明确原 old_work 在本次具体新消息下仍可维持。保原 work，不造角色新工作件；另存真实 paid lead 理由、accepted/application 证明及确切消息 ack，ack 只覆盖本次 source.updates。它表示负责人审阅后维持，不伪装旧 work 原作者当时已经看到新消息。
- request_revision：reason、focus、decision_use、refs。负责人说明需原角色复核的具体问题及结果用途；原 role/task/题目/基本职责不由开发者变更，新的方法或思考仍由角色选择。refs 仅可选当前获准完整 scope；不得将 reviewer 宽材料洗成窄 focus。
- hold：reason、reopen_when。保全部旧 work 与新消息，当前增量尚未解决，不把 hold 当 maintain/ack，不自动推进计划，不代用户退出或结项。

fresh 接受时须仍是同一有效 old_work/原 task，且未有 summary、未关闭、未被后继替代；不能只因全队无关 head 变化拒收。领取后又到的新消息不悄悄塞入已发 packet：本次决定只能处理本次 updates，新增部分继续 pending；不可一次清空整个 peer_review_pending 映射。

### 5.2 请求原角色复核

同一个 task_id、同一 role/目标和独立新步骤，冻结 old_work、具体新消息、负责人问题与输入范围。旧 dispatch/collect/work 保留；新增明确 revision_requested 应用事件与原 owner claim/paid producer，不能把旧 work 原地覆盖成模型刚重看过。

角色通过正常 role/tool/action 合同继续工作，不得直接执行任意生成代码。新合法终答形成新 work_id，并保 predecessor_work/owner request/application lineage；本人格式/引用拒因继续沿已实现的真实 family 原点返回本人。原角色若判断无需改变，也可以给有据的新阶段答复，是否维持由负责人核对，不用强行改词规避“无进展”。

新 work 到达后，负责人必须看到 old_work_id、new_work_id、最初 source.updates、角色新依据与必要来源，给确切 targeted review；可以接受本次修订、说明仍需局部修订，或暂留。只有实际新 work 及有效 targeted review 都有来源证明，才解除 request_revision 对应 pending。此阶段单独绑定实际 new_work/claim，不重用第一张 owner 票冒充最终审阅。global summary 可以引用该局部审阅，但不能把“模型已交新稿”当“负责人已审核”。

首个正常最小链建议直接验证 request_revision→原角色真实后继 work→负责人确切局部审核→summary，避免只实现 maintain 清 pending 菜单后宣称所有复核完成。maintain/hold 各补必要增量，不重跑原先专员返修/改派矩阵。

### 5.3 依赖及其他工作

未派的直接受影响下游在待复核期间不能领取旧成果继续；已在途/已交件下游不能被清空或静默改绑。首片只对没有需要同步重审的在途/已交件下游执行自动局部修订；如果出现这类真实依赖，交负责人明确冲突并保原件，列为后续依赖复核未验，而不是开发者强行停任务或复用旧下游。

独立分支与其他项目继续；reviewer 等待、原角色工具调用或未知运输不能持有全题阻塞锁。复核中的连续新消息按具体来源逐次消化，不设次数硬限，也不凭换票/换词算新研究进展。

## 6. 汇总、计划与公开读模型

所有读取必须分开这三件事：收到新消息、负责人已经处置、原角色局部修订已由负责人审核。建议公开 peer_update_reviews 包含 source、phase、claim/effective repair、状态、理由、old/new work 及覆盖 message_ids；needs_peer_review 仅作为派生显示，不能代替证明。

summary._packet 可以用于负责人增量审阅的安全预览，但正式 summary submit/运输/plan selection 必须拒绝引用存在未解决 updates 的工作件。maintain 的实际 ack、接受局部修订的 work 与 review application 进入汇总证据；逐条 paid proof 后才解除 gate。Hold 允许前端显示工作进展和未决原因，不允许以一个普通 summary 采纳旧 work 绕过 pending。

首片采取最小统一推进边界：存在未处置的同题阶段后增量时先负责人局部审核，再正常全题 summary；不新增“部分旧成果仍可正式plan”的并行方案。无关角色仍可继续做已领取工作。用户仍可在前端继续对话，研究计算仍需负责人提交具体计划并由用户批准和明确启动。

**范围只到尚无 summary 的同题。** 已存 summary/plan 原件与 receipt 全保留；新消息触发 stale 是已有保护，不是重开流程。若已有 summary/plan，首片不得删除其记录、强写第二份冲突 summary 或自动改用户已批准事项；新消息归档待后续明确重开切片，公开说明此能力未验。旧任务已经 replaced/stopped 或项目关闭的迟到票按现只读归档边界处理，不复活任务。

## 7. 具体施工归属与检查点

| 层 | 最小新增接点 | 不应直接复用的假捷径 |
| --- | --- | --- |
| 具体 peer update review 域 | exact source、owner Decision、phase/replay、accepted/application、targeted review | 列表扫描后开发者直接写 maintain/feedback |
| dispatch/consultation/workspace | 从旧 work 提交时的消息与真实后来消息取差集；同task新step；old/new work谱系；逐message ack | 清空 pending bool、覆盖原 work、用角色名定位 |
| role/tool/repair transport | 原 ask/actual helper final/owner update/role revision/targeted review paid ancestry，scope全部逐根核 | 本地注册/accepted hash代替已付费回件 |
| round/worker | 现futures优先发现未解决增量、正常claim/receive/known/wake，独立工作不中断 | 接一个manual inbox参数即称常驻自动 |
| summary/actions/public/UI | pending gate、确切局部审核证据、可定位old/newwork和新message，只读GET | 凭前端勾选/批准按钮清除研究未决 |

第一包先保 B 正常红现场，核其是否实际停在只有 pending、旧 work 无 review ack，而不是新 helper 未 paid 或消息未到。合同由主代理冻结后再分配单写文件；具体 helper 接点从现 require_assignee(current=False)、answer_scope 和 actual producer 复用，不改已成功的消息来源规则。

正常首链必须从同一原 E/F 问题真实入队：父已见失败并交件→helper 同人真实修复晚到→owner 基于消息与旧work请求原角色局部复核→角色真实新票/新work→lead 精确审阅→summary/public。只替换最终供应方；不手写反馈、permit、原角色修订、ack 或用户批准。零正式计算、项目open、重复GET/POST零重发、原票/旧work/独立work均可核。

增量再验 maintain/hold、修订格式拒回本人、owner坏决定回本人、paid-before-intake、未知原票、审阅中又到新message不被旧ack覆盖、错work/message/task/source与scope洗白拒。已有 summary/plan重开、returned下游同步复核、跨题迁移与真实自主异常分别列未验，不能用固定回放拼完整研究闭环。

## 8. 负责人局部复核决定被拒后的本人续办合同（正常链已验，新slot恢复待验）

§55.65已有本人新票有效request_revision→原角色新work→独立targeted→summary正常证据，一项38.15秒通过；十个新域、三个应用域、六个新运输节点分别有回执。原raw/producer保留、有效票与应用绑定已实接。新slot的paid-before-intake/unknown正常恢复还在验，targeted修订的正常恢复未验；不要将下列原设计合同误读成仍未实现全部路径。

§55.63已取得正常红：实际owner原票returned、refs不覆盖完整输入被拒，常驻服务只waiting，没有本人修订票。修正沿已有team_rejection而不是新增另一套队列；具体新stage为peer_update_review，family key为该次被拒的确切owner claim.binding。initial和每次targeted分别独立，不以Source代替某一次phase，不把新票挂到第一次负责人判断。

域API新增repair_base(db,version,source,claim_binding)、require_repair_base(db,version,base,current=True)、receive_repair(db,version,source,packet/raw/producer)。base保原project/version、phase、Source、new_work_id、revision_binding、dispatch_binding、task、old/new有效work安全投影、冻结selected_updates、materials/versions/schema/instruction，另加original_claim_binding。安全错误仅可信字段路径、固定规则及allowed_refs；原拒件raw/producer留本地，并由运输核原票，不装入修订wire。后到消息不塞进这份base，不靠无关head改变取消原合法回件。

新增slot repair_peer_update_review，Provider对应repair/known；原review known仍核原坏答，新修订known精确核自己的原票。运输须核实际原owner付费回件→对应拒件family→实际修订付费回件→有效域决定及真实应用。原结果逐项及top显式repair_binding、effective_raw、effective_producer；无修订时None/原raw/原producer，修后仍保原raw/producer，只派生有效字段。require_result返回有效decision/producer与repair_binding；C三种应用事件、workspace请求、job.peer_revision和summary证据均显式带repair_binding，普通为None，不加旧合同fallback。

新stage直接使用原initial/targeted union，其中的Hold为action:'hold'；不能叠加或翻译旧stage的hold:true。重复非法refs/动作只换reason/focus/use不算客观进展；合法不同方案仍可接受，不设轮数上限。无进展不盲重问，仍需有据负责人处置；不能假称格式无进展就是研究方法穷尽。

同事务先接受rejection修订→peer域repair_accepted→C实际ack/request/accept→域application。业务拒收回滚该次应用后记安全拒因，技术异常整体回滚，不留半份accepted。本人原票unknown只读不换票；hold/no_progress不造应用。负责人新修订为request_revision时，仍需原角色真实新work和另一张targeted review，不凭“负责人修好了格式”越过阶段审阅。

分工：B独占域/team_rejection及其新增测试；C独占dispatch/workspace/summary的repair绑定；A独占运输与付费证明；root独占round/worker/public/UI及原正常红联验。按新增字段接线后，仅验新增衔接和直接受影响调用者，不重跑已绿三条普通局部复核正常链。hold之后真实新事实仍无法重开已由只读审计确认，C正取下一正常红；该续审另冻来源与合同，不能手工reset旧hold或当成本片已经解决。
