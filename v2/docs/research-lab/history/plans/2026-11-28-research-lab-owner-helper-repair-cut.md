# Owner Helper Repair Implementation Plan｜本人修订与真实父原点草案

**Goal:** 负责人实际求助产生的 helper 被业务拒收后，由原 helper 本人沿原票家族修订；合法进度继续同任务，最终答复或真实终态回到原 owner。

**Architecture:** 复用现有 assistance/task_action 拒因家族、repair_<role> 运输、consultation 原请求、owner_work 与四执行槽。父身份统一用实际 task|owner_stage 联合；不造父 task、新上级、第二队列或通用 registry。本文仅为 root 审核草案，字段和分片尚未冻结，不授权生产或测试施工。

**Tech Stack:** 现有 Python、Pydantic、SQLite 追加日志、ModelAccess、FastAPI worker；不新增依赖。

---

2026-11-28。上一片 specialist stalled owner 已有固定供应方正常链通过；这些工程回件不是自然研究自主验收。本草案不改既有历史、交接或封存包，不运行模型，不选择研究资料、方法或下一研究包。

## 1. 已核事实与首个可观察行为

helper 原 wire **已经支持合法 TaskProgress**：`specialist_pilot.peer_packet:212` 调用 `progress_schema:182`，其 oneOf 包含 PeerAnswer、task_progress、ask_role、coordination_request。因此首红不必制造非法 refs 或格式。

推荐首正常复现：原 owner 合法 AskRole → 同 helper/rid 第一个 dispatch request 返回合法 Progress A 并 checkpoint → 同 helper 的下一实际 request（binding 不同，不是另一个求助 rid）仍返回 A → `dispatch.checkpoint:1682` 依真实业务规则拒绝重复进度 → 本人新 repair 票返回合法、具体不同办法的 Progress B → 同 helper 后继 request 返回真实 PeerAnswer → 原 owner 接回后自行继续。独立 custodian 工作同时保留。

2026-11-28 C 已取得唯一新增正常红43570：18.02s、4张真实固定回件 returned、0 unknown；helper 两次合法进度后业务拒收，原 owner 按真实 rid 等待，family 尚未建立、repair 票为零。现场 `_tmp/sop-owner-helper-repair/red/test_owner_helper_legal_progre0` 保留，首断点确为“没有本人 repair 调度”，不是 schema 缺 progress。本稿作者未重跑该链，不将此工程红称作自然研究行为。

后续 PeerAnswer 的消息类别必须由实际来源决定：修订动作后下一普通票交件，沿现 `_publish_answer` 的 `repair_stage='task_action'` 回指真实动作应用；若本人 repair 票直接修正终态，才由 `publish_repair_answer` 记录 assistance 修订。不能为验收统一改名、冒称最终答案来自先前 repair 票；普通无失败路径仍是 answer。

## 2. 当前具体断点

行号为本稿时点，施工时按函数名重定位。路径均相对 `v2/backend/`。

| Caller | 已有能力 / 缺口 |
|---|---|
| `app/api/research_team_round.py:573 _record_role_rejection`、`:579` | owner helper failed 后直接 skip；真实原 raw/producer 已 collect，但不产生本人拒因 family。 |
| 同文件 `:665 _owner_assistance`、`:669 _role_repairs`、`:671` | 对同一类 helper 再 skip，已有 family 也不会进入普通修订调度。只删一处并不闭环。 |
| `app/research_lab/team_assistance_repair.py:10 _origin`、`:33 _base` | 可定位真实 helper dispatch/失败/PeerAnswer；base 只放 parent_task_id，缺完整 parent_origin。 |
| `app/research_lab/team_action_repair.py:10 _origin`、`:27 _base` | 可定位真实合法动作拒收，schema 取原实际分支；assistance base 同样只带 parent_task_id。 |
| `app/research_lab/team_rejection.py:458 _role_origin` | assistance 与 assistance-kind task_action 均要求 parent_task_id 是非空 str；合法 owner helper 的 None 会被拒。 |
| `app/research_lab/team_consultation.py:109 require_failure` | 已显式区分 task 父的 peer_failure mirror 与 owner 父的无 task mirror；核真实 collect、assignee、失败消息，可复用。 |
| 同文件 `:540 submit_owner`、`:694 _publish_message`、`:721 require_owner_message` | 原 owner Ask/app/fullscope 已留真源；有效 answer 可登记 peer source 并通知 owner。当前 failure 的固定 code 仍是 owner_helper_repair_not_supported。 |
| 同文件 `:644 _publish_answer`、`:777 publish_repair_answer` | 已分别保存后继普通票与直接修订终态的不同 lineage；owner 通知分支已存在，仍须新增实际付费验证。 |
| `app/api/research_role_transport.py:1054 verify_peer_origin`、`:2346 _role_origin`、`:2401 _role_repair_projection` | 原 owner Ask 的 actualpaid 分支已存在；新修订须将可信 base 父身份与该分支逐值对齐，不能只比两边都为 None。 |
| `app/research_lab/team_stalled_review.py:337 _peer_context`、`:360 _peer_share_scope` | 仍索引 `frozen_state.tasks[parent_task_id]`；owner 父不能进入。`:663` unsupported 检查依赖 origin.parent_origin，但现 base 尚未保存该字段，不应宣称这条检查已覆盖未来路径。 |

## 3. 父身份与历史合同候选

新产生的 assistance/task_action origin base 必须带真实 `parent_origin`，直接来自确切 dispatch assignment 与 consultation 原 ask，两者须相等：

```text
task       = {kind:'task', task_id, parent_binding}
owner_stage= {kind:'owner_stage', owner_work_id, step_binding, stage_origin}
```

`parent_task_id` 保留实际字段：task 分支必须等该 task_id，owner_stage 必须为 None。request_id、原 helper task_id、原失败 request_binding、repair_of_failure（终态分支已有）仍各指原件。task_action 通过 require_failure 定位，不伪加终态 repair_of_failure。

新失败 family 只生成新合同；每个已存在 family 的父身份和协议由其真实初拒事件固定。旧封存 claim/evidence/raw/ticket 不补字段、不改 producer、不换版本后重发。既有 family 不仅能历史读取，也必须在当前授权下继续本人修订，不能将新 base 重新塞进旧 claim，不能用“字段缺失则猜父身份”作发送 fallback。旧 unknown/returned 未 intake 的原票先只读发现与原收件；不得为加父字段另造 family。

family 仍是原 helper request 的 task_ticket，stage 仍 assistance 或 task_action；repair 槽仍 repair_<实际角色>。owner_work_id 不是 task_id，也不是另一张授权票。

### 3.1 新 base 与旧冻结证据分开核，不能用新 builder 解释旧票

当前两个 `require_base(current=False)` 仍调用当下 `_base` 再与旧 evidence 全等；直接添加 mandatory parent_origin 会使已付费 task-parent 历史失效。`current=True` 若同样一律调用新 `_base`，则旧 family 处于 rejected、尚无 repair claim 时也无法继续。候选最小 typed 方案：新 family 的 origin 固定 `protocol='team_role_origin_v2'`，初拒事件同时持久 `origin_protocol`；只有新 family 的初次 `record` 强制 v2，父字段始终必需。后续 `prepare` 依实际 family 协议处理，不强制把既有 origin 换成 v2。

历史读取先定位**实际初拒事件及其冻结 origin**，按这个真实事件的封闭协议解码：既有完整旧事件形状是 v1，带 origin_protocol 的新事件必须是 v2 且与 origin.protocol 一致；未知或混合形状拒绝。此为旧日志解码，不是检查 caller 缺 parent_origin 后猜父身份。任何 caller blob 都不能选择协议，不能把带伪旧字段的 v2 请求送入旧 reader。

v1 历史核验直接比较原冻结 evidence/claim/wire，并逐项回核确切 sent、失败 collect、consult ask、registry 与材料版本。v1 合法来源只能是其实际原 task-parent，须从**真实 sent.assignment.parent_origin 与 consult.parent_origin**同时证明 kind=task，task_id 与旧 parent_task_id 相等，parent_binding 与原 ask 一致；不往旧 evidence 回填这个推导结果。若实际父是 owner_stage 而旧 evidence 无该身份，拒绝，不替它补造成合法。

最低三个 builder/decoder 接点：

1. **初拒 builder**：assistance/action 的 `base(...)` 用于首次创建 family，生成 strict v2。runtime `_record_role_rejection/recover_role_rejections` 先以真实 task_ticket 查询既有 family；若已存在，取其实际 `family.origin` 核对同一个原拒件，不再生成 v2 base 与旧 origin 整包比较。重复通知不改变初拒协议。
2. **冻结 origin verifier**：`require_base(evidence,current=True|False)` 先查真实 family 初拒协议、要求 evidence 等于其冻结 origin，再核其实际 sent/consult/registry/producer/fullscope。`current=True` 额外核当前原失败 task/binding、待修状态、课题/材料；`current=False` 只按原件和历史 prefix 核。两者都不把新 `_base` 当旧协议结构模板；新 family 创建前的 v2 base 仍由具体初拒 builder 独立构造和验证。
3. **family decoder 与 claim writer**：`rejection.replay` 从真实初拒事件选择封闭协议；`record` 禁新建 v1 family，已有初拒仅可精确幂等；`prepare/_claim_body/require_current_claim` 对既有 family 使用该协议下的冻结 origin 与实际原 schema/instruction。后续 claim 可以是新票，但证据仍是原 family 的完整实际 origin；不得重建、补字段、rebind 或写 migration 事件。

至少这些现有历史/继续入口须落实上述分离：

- `team_assistance_repair.require_base`、`team_action_repair.require_base`：True/False 均识别真实 family 的冻结协议，分别加 fresh 或历史核验；不调用新 active `_base` 重建旧结构。root 调度既有 family 时可调用 `domain.require_base(family.origin,current=True)` 后传原 origin 给 prepare。
- `team_rejection.replay` 的初拒 `_role_origin`、`prepare/_claim_body/require_current_claim`：沿实际初拒协议核原 origin/claim body，不能把已有 rejected 且无 claim 的 v1 family 卡死。协议由存储初拒选定，不由 caller 提供 legacy 标志。
- transport 的 known/拒件 ancestry/`verify_role_repair_completion`：读确切历史 claim 与 wire。`for_send=True` 可接既有 v1 family 的真实新 claim，但必须证明当前授权/准入、同一原待修步骤、原 parent 为实际 task、完整材料及 paid 祖先；新 owner helper 必须 v2。已有 unknown 只恢复原票；实际 unattempted 的原 claim 在同一当前许可下按原 ticket/wire 首发，不能换票绕未知状态。
- `team_stalled_review._family`、`team_consultation._repaired_action`、summary/work 的历史 proof 调用上述只读原件入口，不能间接再要求新 `_base` 与旧 evidence 全等。

旧协议 decoder 本身无写/授权/发送能力；既有 family 的后续发送走同一个现有 repair pipeline 及当前 fresh 权限守卫，不新增旧 writer 或宽容 fallback。旧已接受/已应用的回件不重问；旧 rejected 无 claim 可以继续，新 family 始终 v2。新 raw/producer 与旧记录原样并存，各有实际事件身份。

### 3.2 failure 投影语义必须由创建事件固定

`require_owner_message:750` 当前把旧 `failure` 投成固定 `owner_helper_repair_not_supported`；已有 owner claim 的 peer_messages、context_binding 与付费 wire 已哈希该字面。不能升级能力后动态把旧 code 改成“可返修”，也不能仅换当前 version 重算旧 packet。

候选新 failure 在实际 `publish_failure` 创建时持久 `protocol='owner_helper_failure_v2'` 与平台固定 `failure_code`，保原 op=failure、task_id/binding/error/assignee_origin。业务拒收且保留原 raw 的 code 为 `helper_reply_rejected`；没有实际可核业务回件的诊断用另一固定 code，不制造 repair family。确切码表由 root 冻结，模型不得自填。

旧 failure 的**封闭 v1 事件形状**永远按原语义投 `owner_helper_repair_not_supported`，不回写；新 v2 只投持久 code 并核实际 collect。`require_owner_message` 与历史 owner input 重建依事件协议选择纯投影，绝不查询“当前是否已接执行器”改变旧消息。旧 rid 若后来实际修订成功，只追加新 answer/repair_answer/terminal 消息；旧失败及先前 packet 的投影保持逐值不变。

## 4. 实际付费、scope 与副作用边界

新发送闭包必须包括：原 owner actualpaid Ask/raw → 真 application/consult ask/assignee → 原 helper 实际普通或 tool request/paid raw/producer → 确切业务拒件 → 已持久 repair claim → 本人新 paid repair → 实际 checkpoint/work/application → 最终消息及原 owner 后继。既有 task-parent family 按其真实原 paid Ask 分支核同链，不伪造 owner 起点。

动作修订后，最终 ordinary/tool 票确实 paid **不等于**中间动作应用已获证明：`_owner_helper_message_paid → _verify_peer_answer` 还须对消息 `action_receipt` 核实际 repair_<role> 回件、family accepted、唯一 checkpoint/dispatch/ws application，并与该最终 work 的真实后继顺序关联。直接 assistance 终态修订继续按 work.producer 独立核。不能让本地伪 repair/application 借一张真实 final 票洗来源。

普通、tool、本人修订各按实际 producer 分支证明；tool 必须保确切 turn、wire、consumed source_scope。缺 usage 的真实 returned 可收；unknown 只读原票，不转为业务拒因或第三票。旧 helper 终态后历史证明不依赖它仍是当前 active assignee。

fullscope 从原实际 sent/工具消费/真实祖先意见重建，逐材料值及版本核对。角色选择 refs 不缩减自由文本实际上见过的输入；不能把 owner helper 意见洗成窄 seed，也不能据此扩大未审材料。PeerAnswer 仍是有出处的意见，Question/纯意图、prototype、诊断不升级成观测；正式计算及用户关口不变。

公开 require_base/message/application/creator getter 在整次读取内建立或复用现 `_read_snapshot`；私核要求 existing snapshot。历史按实际 sent/prefix/冻结 family 回源，fresh 另核当下授权、课题开放、材料与原待修步骤。每个 top-level proof 新 memo，before_send 再新 proof；不跨事务或 ledger 连接缓存许可。

getters 不 prepare、capture、authorize、send、改 owner 状态或写镜像。应用仍在原真实写事务中保存 raw → 合法动作/work → family/application → consultation 消息 → owner 指针；中断恢复只按相同原件继续，禁止半应用公开为完成。

## 5. Hold/NP 必须安全回原 owner；完整改派后继分片

### 首片必须包含的安全终态路由

不能只开修订 happy path：本人合法 Hold 或客观 no_progress 也必须回原 owner，保失败 helper、原 rid、原 raw、每张票及独立成果。首片建议冻结如下独立业务事件，而非暂留“以后再定 op”：

```text
op='repair_terminal', protocol='owner_helper_terminal_v1'
request_id, task_id, binding=<原失败 request.binding>, parent_origin
failure_message_id=<实际原 failure 消息>
family={stage:'assistance'|'task_action',request_binding:<原 task_ticket>}
claim_binding=<产生该终态的实际 repair claim.binding>
result_binding=<该 family 实际终态结果行 hash>
status='hold'|'no_progress', producer=<该结果实际 repair_<role> 三字段>
hold_opinion=<合法 {reason,reopen_when} 或 None>
safe_errors=<该结果可信安全投影或 None>
```

Hold 的 hold_opinion 必须等实际 family raw 的合法投影，safe_errors=None；NP 的 safe_errors 必须等实际结果，hold_opinion=None，不带旧坏 raw。message_id 是实际 consultation 行 hash，不另造回执或执行权限。按 `(family.stage,family.request_binding,result_binding)` 幂等，重复通知不造新 basis。domain append 先核确切 family/claim/result；运输再核实际 paid 终态 producer/祖先，getter 不因本地 typed 记录就批准发送。

family 终态、此消息与原 owner 指针需在同一现有写事务内落齐；原票返回但未应用时由只读原票恢复补齐，不换票。getter 由真实 claim.evidence 重建完整 source_scope，不在消息存坏 raw 或用后来 notebook 扩写历史输入。所有这些字段为本稿首片冻结提案，须 root 批准后才实施。

原 owner 通过已有 owner journal 收到此消息，下一包纳完整实际输入闭包；负责人可据实继续、另行求助、暂停或提出具体用户需求。消息是待处置事实，不是 PeerAnswer、work 或 observation，不登记 peer:<rid>，也不替 helper 宣告停止/被改派。终态相同结果重复通知幂等，没有新依据不空转；独立就绪任务照常执行。遇未接的终态应用，公示具体 pending capability，不得索引 tasks[None]、伪 completed 或隐去待办让 summary 越过。

必须同步三处消费者，不能只“回一条消息”便宣称安全路由完成：

1. `consultation.view/require_owner_message` 明确接 repair_terminal，核 actual owner Ask/assignee/failure/family/result，原始失败 v1 投影不动；`owner.record_peer_message` 保存实际新指针，输入闭包含修订终态的完整原 scope。repair_terminal 无 work_id/ref，不进入 `_works` 或 observation。
2. `team_owner_stall._all_basis/_candidate_basis` 沿现 messages 指针差集读此实际消息。消息只在最近已读 packet 尚未见时构成新 basis；同 result 重复通知、换当前 code/head/IDs 均不新唤醒。无需新 proposal 或 stall stage。
3. pending 路由先根据 actual family origin 的 ParentOrigin 分流：task-parent 沿现 stalled_review 捕获；owner_stage 沿此 terminal 消息回原 owner，**首片不调用** `_peer_context/_peer_share_scope` 的 task 父实现。`summary.facts/_eligible` 须把未处置 owner-helper terminal 保为明确 pending（不存在 dispatch stop/reassign app 就不算已处置），包含只有 failed helper 与独立 returned、没有 blocked 下游的图。保留现 partial-delivery 语义，不能通过把该待办从旧 pending_sources 静默过滤而让它消失。

这不是新队列：待办从现 family 真实终态/consult 消息/原 owner 状态与实际业务 app 派生。原 owner paused/NP 不关闭该事项；独立工作继续。首片允许“已真实通知但完整处置能力未接”的明确 pending 状态，禁止拿 unsupported 异常兜底或 task_id=None 路径冒充完成。

### 后继片：沿既有 stalled owner 真正 stop/replace

长期方案继续复用现 stalled_review owner stage、原 Source family 和业务四应用；先扩父原点 adapter，不另建上级负责人。owner-parent helper 的来源应证明原 owner Ask 与其完整 scope，安全上下文包含该求助的 question/decision_use、真实失败、原 owner 阶段身份；最低交付取实际来源，lead 发布前可为 None，不能造 first_reply。

stop/replace 的控制消息送原 owner journal，而非 task peer mirror；严格 preserve parent_origin、失败 helper、source/business result/app。新 helper 仍 assistance、同 rid 与 PeerAnswer，原 ask/旧 helper 不改。原 owner 看见可见性明确的控制意见与真实新答后自行继续。完整 owner 输入若不在可共享范围内，只作明确受限投影/待审需求，不静默裁剪目标文本或扩权限。task 父仍沿已验 peer_disposition/reassignment 分支。

终态裁决 helper 与原 owner 是同一负责人在不同事项中的工作，不是工程引入新上级。依赖按冻结原 ask → helper terminal → 实际裁决 → 原 owner 后继，不能反向证明当前尚未完成的父 step。此片才扩 `require_owner_message` 的控制种类、assignee/应用 getter与完整 actualpaid 闭包；首片通过不宣称完整 owner-parent 改派已完成。

## 6. 最小施工顺序与归属候选

### Task 1：唯一正常红与父原点域

保留 C 已取得的§1唯一正常红及原场；其后只复该未过节点，供应方仍预备不同合法 B 和后续 PeerAnswer。正常 lifespan/POST、隔离 root、只固定末端回件，不手造 family/app/父 final；最后断言实际 repair 票存在及同 helper/rid 继续。原4票/raw/票账不重写，回件 unknown 不重开旧链。

域文件候选：`team_assistance_repair.py`、`team_action_repair.py`、`team_rejection.py`、`team_consultation.py`；先新增精确 ParentOrigin 与合法 None/跨 parent/跨 rid/旧 raw 不外发断言，先红后实现。不得先删两个 runtime skip 再宣称可运行。

### Task 2：本人 progress 修订最小端到端

root 接 `research_team_round.py` 的收件/登记/repair 调度、worker 原票恢复；域接实际 checkpoint/app/后继消息；运输接 `_role_origin`、repair/known、最终 helper raw 与 owner input proof。首先只复 Task 1 未过节点至完整原 owner 接回；用实际 action_receipt/new final paid ticket 区分“动作修好”和“答案由谁产生”。公开裸连接 getter与半应用必须另有必要增量，不重旧成功矩阵。

### Task 3：终态本人修订与 Hold/NP 路由

只补不同实际 producer/终态行为所需节点：直接 PeerAnswer 本人修订、真实 terminal 消息、unknown 不换票、paid-before-intake 原票接回。先验证首片安全终态，再审核§5后继的 owner-parent stop/replace；不要一次预建所有角色/父类型组合。

候选命令（测试文件/节点最终由 root 冻结，当前不执行）：

```powershell
python -B -m pytest tests/test_team_owner_helper_repair_api.py::test_owner_helper_repeated_progress_returns_to_same_actor -q -p no:cacheprovider --basetemp ../../_tmp/owner-helper-repair-first
```

各新测试目录/日志只放根 `_tmp`，跟踪原 handle 到终态；有新故障只复未过节点，实际 paid 现场可只读尾验，零改旧授权/TTL/ledger。性能问题用保存场计数证明后再用现同次 DAG memo，不加调用、轮次、成本或时长上限。

## 7. 最小验收与本稿未决项

- 首正常链：两个实际普通 request 合法 A；真实业务拒件保留；本人 repair B 实际 paid/app；同 helper/rid 后继 PeerAnswer 的真实 paid final；原 owner 输入含该意见并继续，独立成果保留。
- 身份与权限：parent_origin 各分支 exact；owner 的 parent_task_id=None 合法且不落 task 索引；假 owner Ask/local receipt/cross project/version/ref scope 拒；已发 unknown 零兄弟票，缺 usage 的合法 returned 不误拒。
- 既有 family 继续：实际 v1 task-parent 初拒 rejected 且没有 repair claim 时，取原冻结 origin 通过 fresh require_base、沿同 family 新 claim/current authorization 继续；原初拒/原 wire 全字节不变。撤回当前授权或材料变化仍拒发送；新 family 缺 v2/parent_origin 不能借旧 decoder 创建。旧 failure 已有 owner claim 的投影/context hash 前后完全相同。
- 完成边界：公开 getter 无 BEGIN 可读且无写；私核无 snapshot 拒；半 app 不发后继/不计完成；原 raw/历史 SQL 不改；拒件诊断与业务 terminal/control 不作观测。
- 工程验收只用原 A–F 题形和必要新接点，不重水位计、不新增研究答案模板；正式计算为零，不冒称真实自然研究自主。

待 root 冻结：§3 两种持久协议名称与旧事件封闭 decoder 边界、§5 repair_terminal 精确 DTO/同事务应用点、首片是否含直接终态修订、后继 stop/replace 的 owner-parent scope 可见性字段。failure 历史 code 不变、新 base 不重建旧 evidence、terminal 首片必须接 basis/pending 是已识别的必要边界；本稿给出具体方案，尚未宣称接口已准或新正常红已过。


## 8. Root冻结实施合同（2026-11-28）

本节覆盖候选。实际首红43570及四returned原件见施工历史§55.125。原Role/模型票/授权/未知记录不改，普通task与owner_stage父均按真实原点证明；新角色科研选择仍由角色输出。

### 8.1 冻结父协议与原family继续

新primary/assistance/task_action失败family的base固定protocol=team_role_origin_v2，初拒事件固定origin_protocol同值。primary及primary-kind action无父，不能捏造父；assistance及assistance-kind action必须带真实parent_origin。task={kind:task,task_id,parent_binding}，parent_task_id必须等真实task_id；owner_stage={kind:owner_stage,owner_work_id,step_binding,stage_origin}，parent_task_id必须None，parent_binding若出现必须等实际Ask step而非result。各值与actual sent.assignment/consult request/assignee逐值同，scope仍原helper实际所见。

协议由实际family初拒封闭事件解码；新record只建v2，旧事件固定v1，不由caller字段缺失猜协议。旧claim/evidence/producer/wire不回填新字段。require_base(True|False)核真实初拒origin、原sent/失败collect/consult/registry及完整scope；True另核当前确为待修原binding、原材料值/版本与原assignee，False只历史。不能新builder重建旧origin整dict。

既有family的重通知及后续prepare复用其真实冻结origin（不另造family、不写migration/rebind）；调度可用domain.require_base(family.origin,current=True)取已核原件，原schema/instruction保持，新claim仍原repair_<role>并每次当前许可fresh。新失败family只v2；不存在让自由caller提交旧形状新family的fallback。unknown/returned未intake先原票known/原receive，未发原claim可按原ticket首发；成功不重问。

### 8.2 失败投影固定在创建事件

新owner父failure发布时持久protocol=owner_helper_failure_v2，已知业务原raw拒收为failure_code=helper_reply_rejected；无可核业务raw的诊断为helper_transport_diagnostic，不为后者造repair family。旧完整v1 failure事件永远投原owner_helper_repair_not_supported，不查当前能力重算字面；新v2只投持久code并核实际collect。所有旧owner peer_messages/context hash/wire逐值不变。新能力仅追加真实repair/answer/terminal，不修改旧消息。

### 8.3 本人修订与双重实际模型来源

round两处skip在域/权限就绪后移除，仍原四槽、原task_action/assistance family与repair_<role>。首先实际合法Progress A重复业务拒收→本人repair不同合法B及checkpoint/app→同helper/rid下一普通请求PeerAnswer→原owner收到真实答复继续。最终op按真实publisher决定，不把普通最终答案说成repair票。

最终helper对外请求与原owner使用修好后的意见都必须核中间action repair的实际ModelAccess票、exact family/result/raw/原failed-message→action receipt→checkpoint/application→新dispatch次序；再独立核最终ordinary/tool模型票。不能只凭最终已paid PeerAnswer洗本地伪accepted action。直接assistance修订终态走实际repair producer/work与repair_answer，不能借动作路径。工具保原turn/wire/消耗scope。均无新材料许可、无任意代码执行、无正式计算启动。

### 8.4 首片必须含typed terminal回父与明确未完成边界

事件DTO冻结：op=repair_terminal、protocol=owner_helper_terminal_v1，request_id/task_id/binding(实际失败request)/parent_origin/failure_message_id，family={stage:assistance|task_action,request_binding:原task_ticket}，claim_binding/result_binding/status:hold|no_progress/producer，hold_opinion(合法reason/reopen_when或None)、safe_errors(可信投影或None)。不嵌badraw、完整receipt或未来message hash。result_binding属于实际family终态，不是请求/claim。scope从该实际claim/evidence回核，不能用owner后来更宽输入替换原helper范围。

在原receive写事务中完成family终态、consultation消息、owner journal指针；同一result通知幂等。public getter整次_read_snapshot，私核existing snapshot，消息不登记peer源/观察/work，也不自作stop/reassign或成功答复。运输须核真正终态模型producer/paid祖先而非本地family标签。owner_work现pending与owner_stall消息差集接回真实terminal，不造新上级/队列。

pending_sources先据真实ParentOrigin分流：owner父不得进task-parent _peer_context/_peer_share_scope的tasks[None]。typed terminal可送父使其继续合法工作，但未有真实停止/改派应用时仍是明确未处置事项；summary eligibility必须显式阻它，不能因过滤旧Source而假完成。该pending记录从真实消息/result推导、无新队列。摘要/公开读取仅在实际存在terminal时增加相应证据，不能给所有旧packet加空字段改变封存hash。

owner-parent完整stop/replace是下一紧邻切片，沿同ParentOrigin/同family/同rid及现stalled owner合同扩实际父adapter；首片不冒全部处置已齐。原owner可读终态、继续独立工作/另求助/有据暂停或提出真实用户需求；本片不能伪关闭helper让summary越过。新terminal事件和pending语义是长期真实事实，后续只补实际resolution应用，不重写它。

### 8.5 单写与放行

B单写team_primary_repair.py/team_assistance_repair.py/team_action_repair.py/team_rejection.py/team_consultation.py/team_stalled_review.py/team_dispatch_summary.py及新增域tests（确需team_dispatch.py具体family/app hook时先发root确认文件归属，原模块仍B单写）。负责v2/旧family原件核、持久failure/terminal/父身份/summary pending/public snapshot。root单写research_team_round.py/research_team_worker.py/team_owner_work.py/team_owner_stall.py/ResearchTeamReview.tsx及文档；先域可import与最小绿后才移skip及放normal。A单写research_role_transport.py及新transporttests，闭双重paid祖先、exact ParentOrigin/终态/unknown，原fresh与historical容量分离不动。C单写正常新node及后actualDTO组件fixture/tests，原四票红不动。

先B精确父协议/新families域红→最小本人B链绿→A最小paid桥及必要伪app/unknown护栏；root单循环接起后C只复未过正常node到原owner接回/data/summary。直接assistance终态/真实Hold或NP通知按各自新增producer/状态补最小证据，不排列全角色。裸public/no-write、半app、旧v1 rejected无claim可续及旧failure/context/wire不变必须有必要新守卫。跨domain新增接口先报签名/shape，不各自猜字段。

正常强链与真实DTO前端通过后，再继续紧邻owner-parent终端裁决片。所有新增是真实生产路径＋fixed模型回件工程验，研究真实DeepSeek/费用/正式计算零；不称真实自然自主或完整同题研究闭环。
