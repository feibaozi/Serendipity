# Owner Helper Disposition｜停止与改派候选施工草案

**Goal:** 原 owner 求助的 helper 真实修订到 Hold/NP 后，由同一负责人在既有 stalled owner 事项中持续判断，明确停止或同 rid 改派，再把有出处的处置和真正答复接回业务阶段。

**Architecture:** 沿现 Source4、stalled_review owner episode、assistance 实际任务、consultation assignee registry 与原四执行槽。区分“原业务 owner 工作事项”和“负责人处理 helper 停滞的工作事项”，不造上级、父 task、队列或 registry。停止/改派仍用原业务决定，不由工程指定研究职责、材料或方法。

**Tech Stack:** 当前 Python/Pydantic/SQLite 追加日志、ModelAccess、FastAPI worker；无新增依赖。

---

2026-11-28。**本文件为候选，未冻结，不授权生产实现或测试运行。** 首片本人修订已有 B 八域、A 实际 paid 桥与必要边界证据；正常服务及页面验收由 root 另行记录，不在本稿提前宣称通过。本轮只读与写此文档，不重跑八域、旧矩阵或模型链。

## 1. 当前行为与唯一新增行为

现本人修订可以让 owner-parent helper 在同 task/rid 保存不同合法进度，再由实际普通或修订票交 PeerAnswer。合法 Hold/NP 形成真实 `repair_terminal`，保原 raw/producer/result；原 owner 可读并继续，summary 明确保未处置 pending。**当前没有实际 owner-parent stop/replace。**

下一唯一可观察行为：真实 helper terminal → 同负责人 stalled owner 进度/必要求助/具体决定 → 停止原 helper，或保持原求助 rid 建实际新 assistance assignee → 有出处的控制消息送回原 owner → 真正 PeerAnswer 到达后由角色决定采用及后续。不能以展示 terminal、换状态或本地登记 successor 代替闭环。

首强链建议选择实际 ReplaceDecision，职责由固定末端供应方明确选择；保完整七字段及 redirects=[]，新 helper 必须 PeerAnswer。正常题形仍原 E，工程 fixed 不计自然研究自主。Stop 作为不同应用的最小增量，不扩全角色排列。

## 2. 四个 adapter 断点与具体调用

以下路径相对 `v2/backend/`，行号为本稿读取时点；施工按函数重定位。

| 位置 | 当前真实行为 | 本片所需改变 |
|---|---|---|
| `team_stalled_review.py:301 pending_sources` | owner_stage family 先核真实 terminal，然后 continue；故只有回父，没有裁决来源 | 已通知但未 resolved 的 owner-parent Source 纳入待裁决；缺原件仍诊断，不走 task 父索引 |
| `team_stalled_review.py:659 _owner_body` | 明确拒 owner_stage；minimum_delivery 直接 `state.first_reply[...]` | 显式父分支；发布前真实 None，发布后仅取所选 dispatch prefix 已存在的实际交付，不造 first_reply |
| `team_stalled_review.py:346 _peer_context`、`:369 _peer_share_scope` | `tasks[parent_task_id]`、父 dispatch、task peer_failure 可见性 | task 父原协议不变；owner 父从实际 Ask/terminal/所属 stage 回源，不把 None 变 task ID |
| `team_consultation.py:218 _publish_owner_stalled` | 保存真实 disposition/reassignment 后无条件写 task mirror | 按真实 ParentOrigin：task 写原 mirror，owner 写 consultation 控制原件后通知原 owner journal，不写 task_id=None mirror |
| `team_consultation.py:831 pending_owner_terminals` | 永远列出实际 terminal | terminal 历史永久保留，pending 仅派生尚无完整实际 resolution 的部分；不改 terminal 原件 |
| `team_consultation.py:871 require_owner_message` | answer/failure/repair_terminal 已支持；控制 op 未支持 | 新控制种类须有明确投影、scope 和实际应用 getter；不能仅把它加入允许列表 |
| `team_consultation.py:84 require_assignee`、`:205 reassignment_event`、`:292/352 require_reassignment/disposition` | 同 rid 新承办、creator 和 task-parent 控制 mirror 已核 | 新 owner-parent 保真实 ParentOrigin，控制原件/接收指针与完整应用一起核；旧 task 分支不重写 |
| `team_dispatch.py:1100 _assistance_replacement_plan`、`:1210 _replay_stalled_owner`、`:1295 apply_stalled_owner`、`:1601 require_assistance_successor` | 实际替换计划、workspace item/fullscope、creator/business app 已有 | 只扩真实 owner 父上下文和通知；新 assignee 仍 assistance，旧原件审计 current=False 不因 active 变化失效 |
| `team_dispatch.py:1249 _require_stalled_owner_application` | helper 应用必须有 task mirror | 按 ParentOrigin 核 task mirror 或 owner 通知原件，不能省掉原检查而仅改消息出口 |
| `team_dispatch_summary.py:349 _eligible`、事实中的 owner_helper_terminals | unresolved terminal 阻摘要，且只实际存在时加字段 | 只有完整 resolution 才解除对应 pending；resolved 历史与新 helper 的 pending/真实 work 分开呈现、证明 |

`team_stalled_work` 已有稳定 source/episode、每步动态 business snapshot、owner_result/owner_application 与严格完成 getter；继续复用，不造假旧 claim。`team_owner_work`/`team_owner_stall` 保同次 DAG memo、真实消息差集、暂停与未知原票原则。

## 3. 同一负责人、两个事项与稳定依赖

原 helper 的 parent 固定为真实：

```text
{kind:'owner_stage',owner_work_id:<原业务事项>,step_binding:<已接受且应用的原 Ask>,stage_origin:<原业务 stage>}
```

新 stalled 事项仍按 helper family 的 Source4 建 episode：stage、原 task_ticket、真实 terminal result binding、hold|no_progress。原 owner 当前 head、等待/暂停状态或后续 helper 意见不改变它。source 绑定真实 terminal 消息、原 Ask/application、原 helper/failure 与完整 scope；不能拿当前尚未完成的 owner claim 作根。

依赖方向固定：**原 owner 已接受 Ask → 原 helper paid 拒件 → 本人 paid terminal → stalled source → stalled owner paid 决定 → dispatch 应用/控制原件 → 原 owner 后继或新 helper**。裁决期间另求助是 stalled 事项自己的 helper，父指向该事项已经完成应用的 Ask；不能指原 owner 尚未返回的 step。

source capture 仍平台从真实原件构造，episode 不按无关 head 换号。每个业务 step 冻结自己的 dispatch/workspace prefix 与完整 task_order；历史用该 prefix，fresh 只额外核 affected helper、失败 binding、assignee 与材料仍可用。原 owner 状态展示若入 wire，必须另有实际已知 result/prefix 指针；最小方案先不把易变 parent.state/head 加入稳定 source。

### 暂停、未知与已发布窗口

- 原 owner waiting/NP/paused：真实控制消息形成新消息差集，可回同一活跃事项。pause 只消费 producing packet 当时已读 basis；不通过改旧 failure code 唤醒。
- 原 owner 已 claimed/unknown：其冻结 packet/ticket 不改；控制消息先留实际 journal，原票只读恢复后，再由后继 step 读。未知不能被当作业务停滞另派第三票。
- 原 owner completed/published：不自动重开同一容器、不回写 primary_publication/旧 summary/first_reply，不改变原决定。控制原件仍回其 journal 供历史审计；新 helper 实际工作由当前真实 eligible 后继业务阶段纳入。首正常验收限定原 owner 仍待同 rid，不能据此宣布所有 completed late-window 的研究续办已齐。
- 原 owner 所属 source 已封存/过期：历史 getter 仍按既有授权规则审原件；新发、改派与当前判据仍受当前授权/版本/开放课题门。封存不被一条新通知自动解除。

## 4. 父上下文、最低交付与范围候选

task-parent 的旧 peer_context 九字段、旧 hash、旧镜像协议保持原样。owner-parent 才增加明确带类型的 context，建议只含 ParentOrigin、rid/helper、原问题/decision_use、failure/terminal 消息身份、真实 family/result 指针；不伪造 parent_task_id、task request_binding 或 first_reply。具体 DTO 待 root 冻结。

minimum_delivery 从本 step 所选真实 dispatch prefix 取：实际 first_reply 已发布则用其交付；尚未发布为 None。原 Ask 的问题/用途始终实际全值输入，不用 hash 代内容。stalled owner 的最低交付不反向修改原业务 owner 的已保存 packet。

stalled owner 本人的 full3 input_scope 仍逐 business/prior/helper/terminal 原件闭包重建，scope fingerprint 与实际付费原答绑定；不能只按窄 business seed 证明较宽本人输入。

**新 helper 的首片共享边界推荐复用原严格 assistance 合同**：peer_share_scope 来自原实际 Ask 的完整 materials/versions 及其真实来源；new_task.refs 显式覆盖拟分享的全部 owner 输入（除 Question），owner 输入须在该共享范围内，redirects=[]。不能只挑窄 refs，仍把基于更宽意见的 goal/approach/decision_use 外发。若此条件不能满足，具体差集保留让负责人选择可共享办法或提出真实范围需求，不由工程补 refs/重写研究方法。

这不把旧专员 refs 当本题永久研究上限；它约束的是这条具体求助的已审共享事实。若本片要允许原 owner 后来实际新意见扩同 rid 共享范围，须另冻结**原 owner 实际 paid 分享动作/已知 snapshot 与用途**，不能拿当前资料存在、同一人或后来 head 默授。此扩展尚无已验入口，本稿不冒已支持。

### 控制理由可见性不是外发权限

本地 disposition/reassignment 原件保完整 producing scope、实际决定及 creator。task-parent 沿现 `disposition_projection/reassignment_projection`；owner-parent 同样明确 scope_fingerprint 与 reason_visibility：可见时保合法理由；不可见时 Stop 只投 action/affected IDs，Replace 只投 action，不泄露 new_task 自由文本。

现 owner `_input_parts` 会直接合并 `require_owner_message.source_scope`，因此**不能简单返回完整隐藏 scope**：那会在隐藏理由的同时给原 owner 悄悄加材料。候选最小中央接点为：先从实际 business/prior/非控制消息重建接收包的允许 scope，再由纯 `owner_control_projection(actual,materials,versions)` 生成控制投影；完整生产者 scope 留本地 getter/paid proof，接收 source_scope 只含实际允许且逐值/版本相等部分，projection 显式标 outside_parent_scope。历史按实际接收 claim 的非控制来源重建，不能 caller 自报任意 scope；普通旧消息与旧 packet 不加字段。

控制消息不登记 peer:<rid>、work 或 observation；本地实际 source_binding 是业务指针，按 typed op 解释。full paid 祖先仍由本地 verifier 核，隐藏投影不是跳过来源验证。这个中央投影接口与共享范围是本片必须先冻的权限点，不能以首例都 dataset 绕过。

## 5. 真实 resolved 判据与应用顺序

terminal 原件永久保留，不能改为 resolved 状态或删除。推荐增加只读的具体 resolution getter（签名候选）：

```text
require_terminal_resolution(db,v,request_id,terminal_message_id)
  -> None | {source_binding,owner_result_binding,application,control_message_id}
```

返回非 None 必须同时证明：

1. terminal 的真实 Source/family/result 与 stalled source 完全相同；没有用另一 helper/rid 的决定解除本事项。
2. actual stalled owner receipt 是 accepted business_decision，完整中央 application 已落；actual business owner_result 与 fullscope 指纹、producer 一致。
3. 唯一实际 dispatch assistance_stopped/assistance_replaced 完整 payload/目标/失败 binding 匹配；新 item/assignment/creator/assignee registry 全部实际存在，Stop 无新答复、Replace 同 rid。
4. 实际 consultation disposition/reassignment、对应 parent_origin 与失败/terminal 来源一致，实际 owner journal 有确切消息指针；具体 resolution getter 闭合，不是只有消息或本地标签。通知前的业务/control getter 核前述真实应用，但不反要求自己即将写入的父指针。

原应用写事务内依次写业务结果、dispatch/item/registry、consult 控制、业务关联及中央 app，随后具体 completion hook 追加原 owner 通知，最终 resolution getter 核齐再提交。内部 applying target 仅核本次具体事务，不提供通用 skip flag；公开应用 getter 不把未落中央 app 当完成，resolution 还须核通知。getter 不 capture/prepare/send/写通知；同原票重复 intake 不产生第二 successor/控制消息。具体顺序见§9.3，不能在通知 getter 中先要求同一通知指针已存在。

`pending_owner_terminals` 派生为 actual terminal 减完整 resolution；完整历史查询另保全量，不能用当前 inbox/owner.state 隐藏 stale。Replace 的原 terminal 可在完整替换应用后 resolved，但新 helper ready/dispatched/unknown 尚未形成答复，仍由真实 task/owner 待办阻止提前 summary。Stop 只停止该 helper，不冒研究结项；原 owner 要自行形成有限交付。

## 6. 等待依赖与循环边界

现 `_assistance_replacement_plan` 用 TopologicalSorter 核 task.depends_on 与 task 等 peer 的边；owner 不是 task，不能用假 task 节点补身份。新 helper 的 depends_on 仍由负责人明确选择，只允许实际任务及资料权限内的必要前置。

必须核一个实际跨边反例：原 coordination owner 正阻塞 requester，owner 等同 rid helper，而新 helper 依赖该 requester；仅 task 图可能漏环。最小方向是在现具体依赖校验中纳入**实际已持久等待关系**：owner wait→该 request active assignee，以及确切 awaiting_coordination task→对应 active owner；复用 graphlib，不建通用 DAG 引擎。不依据未来可能失败或任意同 stage 添加边。新增 edge 必须有实际原件/prefix，不能把所有 owner 输入证明引用当执行等待，否则会误杀正常历史依赖。

首 lead-before-publication case 无 primary 前置，不足以证明此边界已齐。root 冻结前需确认这项具体验证归属；不得用“不支持任何 depends_on”作永久菜单上限，也不得为过首链跳过真实环。

## 7. 最小施工与验收顺序候选

1. **新正常红**：原 owner 真 Ask → helper 本人真 Hold/NP → 负责人坚持完整 replace → 预备新承办 PeerAnswer 与原 owner 自主后继；当前应断在无 owner-parent source/capture，不用 Stop 绕过。只固定供应方、不手造 Source/app/答案或补假父任务。
2. **最小域链**：实际 ParentOrigin/terminal source、发布前 minimum_delivery=None、stalled owner Progress/业务 → 真 replacement/item/registry → control 回原 owner → 真新 helper work。域标签不计 ModelAccess 验收。
3. **运输**：原 paid owner Ask→helper paid拒件/修订terminal→stalled owner paid决定/fullscope→实际app→新 helper paid角色票/最终work→原 owner 新input。必要增量只取本地假 accepted/app、未确认旧票、隐藏范围和真实环反例；缺 usage 合法 returned 可收。
4. **正常与只读公共**：只复首未过节点到具体同 rid 新答/原 owner/后继 summary；另补实际 Stop，不排列全角色。原 paused 消息差集、original claimed unknown、completed late window 分别记录实际范围，未跑的不称已过。
5. **必要应用恢复**：paid-before-app 和 unknown 只命中新 owner 决定或新 helper 原票，原 app/registry/控制唯一；不重已过首片本人修订矩阵。权限不足只在角色提出实际具体共享需求时才汇聚用户关口。

## 8. 文件归属建议与实施门

- B：`team_stalled_review.py` 父 context/share/body/source/pending；`team_stalled_work.py` 动态业务/严格结果；`team_dispatch.py` 实际应用/新承办/等待边；`team_workspace.py` 必要 item；`team_consultation.py` 分父 publisher/control getter/terminal resolution；`team_dispatch_summary.py` 真 pending/历史；新增域 tests。
- root：`team_owner_work.py` 控制消息接收 scope 投影与既有 pending、`team_owner_stall.py` 必要真实消息差集、round/worker 原票优先/public/UI；不新增调度器。
- A：transport actualpaid terminal→stalled→successor→最终答复完整闭包，ParentOrigin/current/history、可见性及 unknown；不让本地 registry 自授权。
- C：唯一正常红/修复后强链与实际 DTO 页面、必要恢复；不以 fixed 回件充当研究自主验收。

实施前待 root 冻结：owner-parent context DTO/最低交付来源、control 接收投影中央 ABI、首共享范围与实际后续扩范围边界、resolution getter/application 原子点、跨 owner/task 等待环的具体原件边。当前首片正常/页面完成并正式放行前，只保本草案，不改生产、不跑八域或旧 paid/正常矩阵。

## 9. 可审的两个精确 ABI 候选

本节仍未冻结，仅收敛§3–5接口；不改变已通过的普通 helper/repair_terminal wire。

> 实施以文末§10的root冻结合同为准。

### 9.1 本地 control proof 与两遍入包

`require_owner_message(db,v,owner_work_id,request_id,message_id)` 对现普通 answer/failure/terminal 保现五键不变。仅新 control 分支返回原五键加四个 control 专有键，共九键：

```text
{
  kind:'owner_control',request_id,message_id,owner_step_binding,
  message:<完整实际 consultation disposition|reassignment，含 message_id>,
  source_scope:{materials:{},source_versions:{}},
  producer_scope:<完整实际 producing input_scope 三键>,
  proof:<team_stalled_work.require_owner_review 的实际八键>,
  parent_origin:<实际 request.parent_origin>
}
```

proof 八键仍为 source_snapshot/receipt/decision/producer/input_scope/result_binding/application/effective_origin；getter 核消息的 source/business/app/失败 helper/父 Ask 与其逐值一致，producer_scope 必须等 proof.input_scope。**control 本地 source_scope 固定空二键**，现通用材料合并只能合空；producer_scope/proof/message 本地全值不能直接塞进 packet，实际外发另构造封闭五键投影。普通旧返回完全不加空键或新键。

root `_input_parts` 的候选两遍流程：

1. 按当前具体 prepare 或 `before=原 step.binding` 定位实际 selected message 指针，固定这批，不查询后来全部消息。重建真实 business、prior owner steps、terminal 等非 control 输入；把所选普通 helper 消息按现逻辑合并，得到已核 recipient scope 与 typed input-origin 闭包。
2. 对该批 control 本地原件调用私有纯函数 `_owner_control_projection(actual,recipient_scope)`。recipient_scope 只由第一遍实际原件产生，不能取 caller/packet 自报材料；历史核验同样独立重建第一遍，再逐值比较原 claimed selected_messages。

纯函数返回现 wire 五键：request_id/message_id/owner_step_binding/message/source_scope。message 去掉 source_scope/assignee_scope/full proof；保实际业务来源指针、safe 决定和 scope_fingerprint（seal 完整 producing input_scope 三键）、reason_visibility。隐藏 Stop 只留 action/affected IDs，隐藏 Replace 只留 action；visible 才保原合法理由和相应完整决定。control 的 source_scope 固定 `{materials:{},source_versions:{}}`：它不授予新材料，第一遍已有可见材料不需要借 control 重授。实际原件指针仍进入 input_origins，paid proof 在本地闭全来源；不登记 peer source/work/观察。

可见性同时满足生产者所有 materials 值/版本相等、producer input_origins 每项均在 recipient input_origins 的实际确证闭包中。只比相同叶源会漏掉尚未给接收者看过的 owner Progress/Ask 意见，不能证明即 outside_parent_scope；不能靠“同一人/同 root”判全文可见，也不能为了增加 visible 人工添 origin。不靠任意 hash 字符串相似。

新 control 的旧/新选择固定在实际消息事件类型，不按当下能力变化；历史 packet 保原 selected message 顺序、每个投影与 context hash。两遍只是构造/核验具体包，不是允许 caller 注入 scope 的公开接口，也不需要 skip 参数。claimed/unknown 包永远不重构成后来的消息批。

同一闭包必须覆盖 `team_owner_stall.input_scope:421` 的 basis.messages 合并，以及运输 `_owner_stall_paid` 的消息 require_scope：两处见 control.source_scope 只合空；运输仍显式核 producer_scope/proof 的完整实际 owner paid 祖先，不能因空材料就当已证明。本地 control 指针可构成真实新 basis，但不授予 scope 或变成 work。这样不需为 stall 另建交集/权限接口；owner 正常两遍与 stall 指针两条读路都不携带 full producer 材料出站。

### 9.2 owner-parent peer_context 与 source 输入

仅 owner-parent 新 context 候选 exact 七键，旧 task-parent 九键保持：

```text
{
  protocol:'owner_helper_parent_v1',request_id,helper_task_id,
  parent_origin:{kind:'owner_stage',owner_work_id,step_binding,stage_origin},
  parent_ask:{step_binding,result_binding,application_binding,ask_role:<原合法全内层值>},
  failure_message_id,
  terminal:{message_id,family:{stage,request_binding},claim_binding,result_binding,
            status,producer,hold_opinion,safe_errors}
}
```

parent_ask.result_binding 是原已 accepted owner 结果行；application_binding 是实际 consultation ask 行，ask_role 直接取合法原值，含 question/decision_use/refs/continuation，不以 hash 代其内容。terminal 来自 actual `require_repair_terminal`；同 Source4、同 helper/失败 request/rid，不能把 claim/result 混用。context 不带原 owner 当前 head/state，也不造父 task 请求。

候选私有 `_owner_parent_inputs(db,v,source)` 返回 `{parent_ask,terminal}`：前者为实际原 packet/accepted receipt/完整 input_scope；后者为现 terminal 四键 getter。它先据真实 family origin 调 `require_parent_origin`，再用该固定已应用 Ask 的身份取原件，绝不调原 owner 当前 claim 来补旧 source。两项既用于 source capture，也用于历史 prefix 的 business 校验。

`_owner_body` 物料/版本从这些实际输入合并：①父 Ask 完整实际 owner input_scope；②terminal.claim.evidence 的完整 helper/工具/祖先范围；③既有真实 legacy debt；④该 business 的实际 dispatch/workspace prefix 中必要任务阶段来源。逐 ref 值/版本相等，不同值拒；父 Ask 与 terminal 的关键 typed 指针在上述 context 中冻结，transport 逐指针核实际 paid 祖先。父 Ask 的完整来源可递归核，但只能依已发生原件，不能引用 stalled 正在生成的当前 step。

因此 source snapshot 根稳定，业务图仍逐 step 动态冻结；后来原 owner 暂停/已发布或同事返回不重写 source。最低交付仍按该 step 具体 prefix 已有 first_reply 或真实 None，不从后来的发表结果回填。peer_share_scope 首候选仍是原实际求助已审材料；若采用实际后续分享动作扩范围，必须另有其 paid 原件，不能把 source 输入合并本身当新分享许可。

### 9.3 应用完成与通知的具体 hook 候选

```text
team_stalled_work.complete_owner_notification(db,v,receipt)
  -> None | {owner_work_id,request_id,message_id}
```

调用者仅为现 `owner.receive` 的 stalled business 分支，在 `record_application` 返回实际完整八键 receipt 后调用；不是把先前 appNone 的旧局部变量传入。hook 要求已有外写事务，严格比实际 owner.require_result、business 行、实际 dispatch app 与唯一 consult 控制。primary/task-parent 分支返回 None；owner-parent helper 分支从固定原 Ask 找原 owner，调用其 `record_peer_message` 并返回实际三键指针。它不 capture、send、另开队列或吞通知失败。

publisher 在此之前仅落 consult 控制，不 notify；require_owner_message 可证明已完成中央/business/dispatch/control，但不检查正在由 record_peer_message 产生的父指针。该指针保存后，`require_terminal_resolution` 再核四组原件含该真实 owner peer_message；只有这个最终判据解除 terminal pending。通知失败由原外写事务整体回滚，不能出现已公开 resolved 而父无消息。重复 hook 查原件幂等；原 owner 已 completed 时仅追加历史指针，不重新发业务初问或改变原状态。


## 10. Root冻结实施合同（2026-11-28）

本节覆盖候选。首片正常22795九票与实际DTO页面已通过，见历史55.130–131。C本片真实首红未到前，仅允许准备域测试与接口，不改生产。测试setup或零票bootstrap竞态不算产品红。

### 10.1 固定父源与真实裁决

采用9.2 exact七键owner_helper_parent_v1 context与_owner_parent_inputs。父为实际accepted并applied Ask，terminal严格同Source4/helper/rid/失败binding。源不依原owner当前head或未来step。业务图按本步实际dispatch/workspace prefix，最低交付按该prefix实际first_reply或None。完整父Ask、terminal和实际阶段材料逐值核scope。新helper沿原rid、原ParentOrigin、实际assignee registry及PeerAnswer。旧task父原投影和旧封存哈希保留。

新helper共享沿原已审求助范围与现严格assistance语义，完整producing材料超共享时向角色返回具体差集，由角色选择后续行动。工程不得补refs或改答案。跨owner/task依赖环依据真实持久wait关系纳入现graphlib校验，禁止将任意输入证明边当执行等待。

### 10.2 控制本地证明和模型投影

普通require_owner_message返回原五键不增加字段。仅新control返回原五键加kind='owner_control'、parent_origin、producer_scope完整三键、proof实际stalled owner八键。source_scope固定空materials/source_versions，message本地保存实际完整控制原件。producer_scope/proof只供本地核验。

owner_control_projection(actual,recipient_scope)为纯函数，返回原wire五键。root _input_parts固定当前或历史selected_messages，先重建business/prior/terminal/work及全部普通消息，再对控制投影，保持原指针顺序。recipient_scope由实际原件构建，不能信caller或packet自报。仅当完整producer材料值/版本与input_origins均在接收者已核闭包可证时reason_visibility='visible'，否则outside_parent_scope。hidden Stop只留action/已知affected IDs，hidden Replace只留action。wire去fullscope/proof/自由文本，source_scope仍空，不新增peer源/work/观测。

stall.input_scope对控制只合空scope，basis消息仍实际指针。运输_owner_helper_message_paid与owner-stall paid遇control，必须另核完整actual stalled producer/input_scope/中央与业务app/dispatch/control/原owner通知，不能把空scope视为已证明producer。历史scope核验同样独立重建两遍投影，旧claimed/unknown packet保持原件。

### 10.3 原子应用及resolved

沿原外层写事务，receive_continuation先写真实business结果、dispatch/item/registry、consult控制和business app。中央record_application后，root调用team_stalled_work.complete_owner_notification(db,v,receipt)，receipt取record_application后的实际完整原件。非owner-parent helper返回None。owner-parent核实际唯一控制、原Ask/terminal，再record_peer_message原owner，返回实际owner_work_id/request_id/message_id。函数要求既有写事务，无发送/capture/新事务/吞错。

require_owner_message核完整中央/business/dispatch/control，但不要求自己尚待写入的父消息指针。require_terminal_resolution额外核真实父journal指针，四组原件全齐才解除pending。getter只读，半app拒。通知失败外事务全部回滚，重复intake只原app/control/successor。Replace完成后新helper未答仍待办，Stop不结项。

原owner waiting/paused/NP沿同事项新消息接回，claimed/unknown先原票恢复，completed不改原publication。completed晚到后的研究续办仍须后续真实阶段验证，不能据首链假通过。

### 10.4 单写与验收

B独占stalled_review/stalled_work/dispatch/workspace/consultation/summary及新域tests，按上述具体ABI落地。root独占owner_work/owner_stall/round/worker/public/UI与文档。A独占transport及新运输tests。C独占正常新节点与实际DTO页面。新增跨域ABI先发实际shape再接。

先唯一正常业务红，再最小域Replace与Stop、半app/通知回滚/隐藏scope/真实等待环。域首绿后A实际paid Replace桥及假本地app守卫、隐藏scope Stop与原票unknown必要恢复，root中央接入。最后仅复原未过正常节点到同rid新答及原owner后继，并验实际DTO。已绿首片不重。全部为固定供应方工程验证，真实研究自主、正式计算与结项按原用户关口保留。


### 10.5 等待边的历史证明增量（历史55.138）

本条覆盖候选wait_basis持久形状。仅新owner-parent replacement事件增加wait_protocol='owner_helper_wait_v1'及checked_owner_prefixes数组，每项为owner_work_id/journal_prefix_binding。相关owner全集由该应用冻结dispatchprefix内实际owner_stage assistance父原点确定，包含已有真实continue释放的owner，不让caller省略相关项。按各真实owner prefix最后实际applied动作派生wait和实际step/result/rid，不另存重复wait数组。coord边由同dispatchprefix实际case和owner stage_origin证明。当前accepted但未applied决定不能当release根，claimed/unknown不凭空释放原wait。

fresh构造核当前实际prefix，历史只重放保存prefix。运输核每个相关prefix最后实际applied known结果的真实模型来源，含已continue解除者，防本地伪进度解环。新增事件必须显式协议且完整字段，已有实际封闭旧十八字段事件只按真实历史读，不回填、不让新caller缺字段借旧decoder创建。Source/episode及已发送wire不增加此局部调度字段。仅复两个未过等待节点和新增paid边，原四域/三运输成功不重。

旧实际合法replacement的successor若仍ready且从未发票，首次发送另核当前真实等待图及相关last_applied模型来源。历史协议解码不剥夺既有合法工作，不能因升级永久阻塞该ready任务。先核实际require_assistance_successor原件和当前父/rid/assignee，再取当前真实prefix，不让caller自报legacy或空图。原event不回填、不重造replacement。已发unknown/returned沿原票known，不运行fresh重发。这是既有工作首次发送的明确动态守卫，不给新writer提供旧形创建入口。

历史具体application另用同DB真实行顺序核saved owner prefix早于application。该检查只用于已存历史原件，当前发送的临时等待图可使用应用之后真实continue。图原语接受人为替换的未来prefix，仅作为原语层的一致性反例，尚未证明公开getter及完整来源链可被绕过。实施只加具体saved-order私核，不为此重构图计算接口。
