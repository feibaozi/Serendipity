# 第四包余项｜无进展与暂留由负责人接回

**当前状态注记。** primary 停滞停止及负责人 `review_stalled` 自己的拒件返修，已分别在[施工历史 §55.37、§55.39](../2026-11-21-research-lab-construction-sop.md)取得正常入口与 paid/unknown 恢复证据。下文 §1–10 保留开工时点盘点、接口设计和原红回执，不代表当前仍未施工。当前下一步是负责人以完整任务合同显式收窄/改派，见 §11；不能将已有停止能力固化为长期菜单上限。其他 stage 仍是未完项。

2026-11-27。只读源码盘点和待实施接口；不改生产，不替负责人选择处置。原型第五包可并行验新增接点，不能以它代替本片。依据：[新 SOP §6](2026-11-27-research-lab-collaboration-sop.md#6-第四包多轮解决问题负责人本人接回拒因)、[返工方案](2026-11-27-research-lab-rejection-return-cut.md)、[研究决策手册](../../2026-11-25-research-decision-handbook-v1.md)、[当前交接](../../../research-lab-current-handoff.md)。

## 1. 当前实际终点

| 源码 | 当前事实 | 尚缺的衔接 |
|---|---|---|
| `team_rejection.receive/replay/prepare` | 原坏答、每张修订票和安全错误均持久。相同客观错误/有效结构再出现成为 `no_progress`；合法 Hold 为 `hold`。`prepare` 对这两个终态不再造票。 | 正确防空转，但无人自动接管这次业务停滞；不能把“不再调用”当成负责人已审阅收束。 |
| `research_team_round` 的 lead/summary 修订循环 | 收到 Hold/no_progress 后返回当前状态，不重问成功专员。 | 负责人本人尚未获得新的、以研究路径处置为目标的待办。原格式返修与全局研究处置是不同问题。 |
| `research_team_worker` 的 begin/summary | lead/role/coordination/summary 的 Hold/no_progress 分别进入 waiting；claimed 进入 needs_reconciliation。 | waiting 当前不会生成负责人处置请求；有可核进度 ready 仍可唤醒独立工作，但不等于停滞已被解决。 |
| `_wake_tickets` | 查原票 returned，或 rejected 后的本人合法返修；waiting.begin 先核真实 ready。 | 没有 terminal rejection→负责人新 review claim 的发现与恢复。不能用任意 head 增长当新研究事实。 |
| `team_coordination` | 只接角色真实 paid `coordination_request`，负责人改依赖/排序/停止；可编辑状态仅 waiting/ready/awaiting_coordination。 | failed/blocked 不可直接编辑；lead 首答甚至没有 dispatch。不能伪造角色已提出协调请求，或把现有守卫删掉强塞进去。 |

已有正常证据可承接：[primary lifecycle 的 wording_only 节点](../../../../backend/tests/test_team_primary_repair_lifecycle_api.py)。其真实正常服务入口已证明：原 data paid 返件被拒→paid repair_data 只改变措辞/非法引用，形成 no_progress→job waiting；独立 custodian 的 work 保留；维护不再发原票。**已有 hold、unknown 和恢复成功节点不重跑。** 本片新增正常测试才证明负责人实际接回。

## 2. 第一条正常红与唯一先行切片

新增 [test_team_stalled_review_api.py](../../../../backend/tests/test_team_stalled_review_api.py)，使用原 E 材料形状，正常 lifespan + POST jobs，仅固定最终供应方。负责人首单派 data、依赖 data 的 method、独立 custodian。data 原终态错引用；本人修订仍是同结构错误，故 no_progress。当前实际预计为 data failed、method blocked、custodian returned，负责人 `review_stalled` 调用缺失；以新正常运行确认，不能仅把源码预测写成已验。

冻结首片处置输出：

```text
{action:"stop_affected", reason:非空具体理由, affected_task_ids:[具体任务ID]}
```

固定供应方中的负责人从本次可信 tasks 投影选受影响 data 与 blocked method，保留独立 custodian；工程不补写 dispatch 决定/下一张票。应用后负责人仍须审阅原题、未满足最低交付与已知缺口；可形成正常 summary/退出或等待简报交用户决定，不能把停止两个分支说成研究已经完成。课题开放、正式计算数零，不代用户结项。

这个首片只验**重复业务拒收→负责人实际审阅→明确停止相关分支→独立成果仍可交付/汇总**。不能据此宣称收窄、改派、合法新办法续办、负责人自己停滞或完整研究闭环已通过。stop_affected 是先行施工合同，不是长期处置菜单上限。

## 3. 来源与日志：沿原 family，不伪造 actor 动作

业务停滞来源用明确 discriminator：

```text
origin_kind: "stalled_rejection"
source: {version, stage, request_binding, terminal_result_binding, terminal_status:"hold"|"no_progress"}
```

这里的 request_binding 是原 rejection family 键：primary/assistance/task_action 为原 task_ticket；coordination 为原负责人协调 claim.binding；lead 为原可信首单请求 hash；summary 为确切 evidence.binding。不得把它们都解释成 task_id，也不能以 role 名代具体任务。

`terminal_result_binding` 必须指同 family 内真实的、已确认返回的修订结果。保留原 status、raw、claims、producer 和安全错误；新的负责人 review 不把原 no_progress 改成 accepted。建议在**原 specialist_rounds family journal** 后附 review claim/decision/application，read-model 增独立 `stalled_review` 投影。无需新数据库、第二任务队列或周期重试配置层。若实施选择独立 subject，仍须是同日志内从这个唯一 terminal source 派生的视图，不能与原 family 各自调度。

负责人真实出件使用 slot `review_stalled`，建议：

```text
prepare_review(db, version, stage, family_key, *, project, trusted_base) -> frozen packet | None
Provider.review_stalled(packet, ticket)
Provider.known_stalled_review(packet, ticket) -> 原票returned raw | None
receive_review(...claim_binding, raw, producer) -> recorded review/application
```

票绑定 project/version/source family/terminal_result_binding/packet.binding，沿当前本题 team_authorization、官方 ModelAccess 和已配置账户发送前轮询；费用未返回只记未知。不借新 slot 开放新闻路由、原始材料或正式计算。函数名在施工时由域/运输/root 一次冻结，不保留双入口或 fallback。

## 4. 负责人能看到什么

可信基包沿 `team_coordination._lead_scope/_task_projection` 的现有模式重建：

- 原题、最低交付、原来源及当前权限边界；本题已审 seed 全范围。
- source 的 stage/family/终态、实际出件职责、具体 task/parent request/case（适用时）、安全错误规则和合法目标身份。
- 原角色已合法保存的进度、未决问题、尝试过的办法和实际结果身份；合法 Hold 的必要理由/重开条件作为角色意见，标明出处。
- 受影响任务及依赖闭包的当前状态、原 request binding、确切 work/progress 和来源版本；独立成果保留并可见。

不外发旧拒件 raw、非法 ID/引用值、任意异常原文、本机路径或未经许可原始数据。safe_errors 不是研究结论；平台检测 no_progress 只说明合同/结构层未改进，不能声称研究方法已穷尽。负责人应能据实际尝试提出不同办法，不能只看“失败次数”。

来源必须追真实 ordinary/tool/repair producer 和 paid 原件；工具/原型/peer 来源闭包及 synthetic 用途判据继续生效。负责人看到相关意见不等于采纳；新提出方法更不等于正式计划获批。

## 5. 第一片状态应用与幂等

首片允许编辑的集合单独从该 terminal source 和当前事实核定：原 failed 任务及其真正 blocked、未派发的依赖；禁止编辑任何 dispatched/returned 或已被后继取代的任务。不能简单给整个 coordination.apply_decision 增加 failed/blocked 白名单，使其他普通协调获得新权限。

同事务保存负责人实际 raw/producer、review accepted 及 `stalled_stop` 等明确应用事件。原失败/依赖/peer_failure/work 和旧汇总保留。状态重放必须能核 source、claim、任务身份、当时可编辑事实和实际应用范围。重复同 claim/同 raw/producer/application 只读复用；同票不同内容拒冲突。负责人决定被拒也须回本人，不能由开发者修成合法 stopped_task_ids。

如果停止影响一个 assistance，向父任务提供有出处的停止处置消息，保留原失败，不伪造有研究内容的 PeerAnswer；父任务已在途或已交件时保持其快照/成果，新意见后续接回。第一片若尚未覆盖此形态，应列未验，不把 primary 通过冒作 assistance 通过。

原 terminal source 每次只产生一个当前负责人 claim；已发未知只读原票，不换 claim/账号重发。只有真实相关新事实、负责人明确的不同办法或新的业务处置结果，才能产生后继 review。更换措辞、非法标识、全局无关 head、维护 tick 和尝试序号均不算新进展。等待需明确可核重开条件，满足时才恢复；没有条件就保留已知缺口，不能计时盲问。

## 6. 后续必须实现的处置自由度

| 来源/情形 | 后续负责人能力 | 必须保留的边界 |
|---|---|---|
| primary 无进展或 Hold | 给同角色具体不同办法/收窄交付；或改派职责，或停止相关分支。 | goal、completion_criteria、role、refs、depends_on、与原任务关系由负责人明确填写；平台生成 successor_task_id，旧任务与旧 work 不覆盖。范围不擅扩，用户意图变化集中问用户。 |
| assistance 或 task_action 停滞 | 本人/原父任务与负责人获得具体待办；负责人可调整协作或补证顺序。 | helper 的职责不被 parent 替代；原求助/消息/失败和每张原票可追。嵌套协助不丢来源闭包。 |
| coordination 的负责人决定 Hold/no_progress | 同一负责人以当前相关事实重新审视全局安排。 | 新 source 来自真实协调返工终态，不伪造角色又发一次 coordination_request；在途未知仍只对账。 |
| lead 首答自己无进展，尚无 dispatch | 负责人本人看安全错误和原题，提出不同拆解/交付安排，或保留有据退出/待定简报。 | 沿原 rejection journal 接回，不能强造任务以借用协调 API。新首单仍经 compile_jobs/材料/依赖校验；不静默改变用户原题。 |
| summary 自己无进展 | 负责人以确切当前 evidence 重新组织判断，或明确安排局部后继核查。 | 成功专员原票不重问；重新安排是明确新任务，不改旧 work。新 summary 不能绕过引用、真实生产票与计划准入。 |
| 有实质不同办法但没有新数据 | 角色/负责人说明办法差异、预计区分结果与决策用途，经同一权限继续。 | 不能把“没有新材料”当一律禁止，也不能只换话术造新 claim；程序查版本/防重，研究价值由角色判断。 |
| 没有可补证据、没有不同办法 | 负责人形成已知/缺口/尝试/重开条件简报交用户决定。 | 退出简报不是自动结项，不锁成果、不生成最终报告，不自动批准或启动。 |

以上需要完整具体任务合同和每类正常红例逐段施工；首片 stop 通过后仍在 P4 未完项中登记，不能形成长期 stop-only 系统。

## 7. 运输未知、重启和独立工作

未返回/unknown、业务 rejected、Hold、no_progress 分开：仅有真实业务 terminal result 才能自动发现负责人待办。运输超时、进程未回、缺账单、来源过时或权限不足不能捏成“角色无进展”。已发原票不因负责人新思考而重发；即使无法应用，原 returned raw 也应按现有同题当前权限审计归档，不借此恢复旧任务。

保存 terminal 后、创建 review claim 前崩溃：常驻从原 family 发现同 source，幂等补待办。claim 已持久尚未发：有当前 fresh 许可才首发。跨发送点未知：只读对账。已 paid returned、入账/应用前崩溃：只读该票一次接回，业务应用幂等。每个 source 的失败不拖住独立 task/project；沿现 jobs 扫描和 future/唤醒机制，不加第二队列。

## 8. 施工归属与新增验收

生产文件归属待 root 完成 P5 整合后冻结；当前只允许文档与独占新增正常测试。

| 工作 | 建议文件/职责 |
|---|---|
| 域 | `team_rejection.py` 的 terminal-review 记录/重放；按需一个 `team_stalled_review.py` 组可信 base、claim/receive/application，共用原日志。 |
| 调度/摘要 | `team_dispatch.py` 精确停受影响 failed/blocked、保留成功/在途；`team_dispatch_summary.py` 暴露确切负责人处置及未满足交付。 |
| 运输 | `research_role_transport.py` 的 review_stalled/known 与原 terminal producer/current 来源核对；新决定拒收仍回原负责人。 |
| root 集成 | round/worker 发现、正常驱动、只读恢复、状态和前端；scope/version 另升承接新合同，不迁移封存。 |
| 本次验收 | 只新增 `test_team_stalled_review_api.py`，先取得 primary no_progress 尚无 review_stalled 的正常红；其余 stage 和成功 hold 不重跑。 |

必须后续补的负例：unknown 不升级、错 family/terminal/task/producer 零发送；同 source 不循环；同票返回冲突拒；合法新办法在无新数据下可继续；收窄/改派字段完整且不扩 refs；负责人首答无 dispatch、summary 已有成功 work、assistance 父在途/已交件分别实测；case/来源/授权过期不恢复旧任务；停止不是结项或正式计算许可。

本文件不记录假定成功。实际新红、修正及增量绿另入施工历史；固定模型选择、真实固定 worker、真实官方角色自主处置分别计证，不把 waiting、安全停止或跨题拼接算完整研究闭环。

## 9. 本轮新增正常红回执（尚未改生产）

2026-11-27，新增正常节点 `test_primary_no_progress_reaches_lead_and_preserves_independent_work` 实跑红，10.39s。沿正常 lifespan/POST，只固定末端供应方，使用已获准的本地隔离执行方式；没有真实模型外发、正式计算或手写 family/派工事件。

实际四张不同模型票均为 returned：lead `d8f8634a…`、custodian `581fe6ba…`、data `39036051…`、repair_data `33b69294…`。primary family 键为原 data ticket；修订 claim `dbde43da…`，terminal no_progress result `335421a7…`。独立 custodian 已有确切 work `2d449c91…`。

真实断言点：job waiting、data failed、依赖 method blocked、custodian returned，**没有 review_stalled 调用**，因此在 `assert 'review_stalled' in calls` 得到红。原 data 坏 refs/raw 在 collect 中保留；该正常测试没有调用原有 hold/unknown 成功节点。这里只证明当前没有负责人接回停滞的运行时衔接；尚无负责人处置成功/收窄/改派证据。

隔离原现场位于根目录 `_tmp/sop-p4-stalled-review-red`，原进程已 exit 1。后续实施前可核上述指纹和实际原件；保留必要回执后再按 root 的临时文件策略清理，不能把此 waiting 写成自主收束通过。

## 10. 负责人停滞决定被拒后，本人新票修订（新增正常红与接口建议）

本节不改生产，不重跑 §55.37 已过的 normal/paid/unknown 节点。第一片的正常停止已具备；现在要补的是同一负责人自己的决定被拒以后仍能接回，不允许开发者替他改受影响任务 ID。

### 10.1 实际新红

新增 `test_team_stalled_review_repair_api.py::test_rejected_stalled_lead_decision_returns_to_its_original_author`，正常 lifespan + POST，只固定供应方。运行 10.84s：lead→data/custodian→data 同结构返修 no_progress→负责人 review_stalled 给非法 affected_task_id→真实 paid 回件保存 rejected。job waiting，reason=`stalled_review_rejected`；data failed、method blocked，custodian 的真实 work 保留，**没有 repair_stalled_review 调用**，在该断言取得红。

五张不同票均 returned：lead `2bd7c8fb…`、custodian `9afab815…`、data `b921a759…`、repair_data `3eac7821…`、review_stalled `f4a143a4…`。原负责人 claim `4383b614…`，原拒收事件 `548b5008…`，独立 work `17dc6e40…`。原负责人 raw 保留非法 affected ID 和原文字段，没有被本测试修写；没有启动正式计算。

新原现场 `_tmp/sop-p4-stalled-repair-red` 独立于 §9 的旧红目录，进程已 exit 1。原红夹具及本节指纹可承接后续修改；不将 missing repair 调用写成已成功返修。

### 10.2 三层身份与复用合同

三层必须分开：

1. 专员原 family 的真实 terminal result，证明这次业务停滞来源；其原 role/tool/repair paid 祖先链保持不变。
2. 原负责人 `review_stalled` claim 与实际 paid raw；这份决定业务拒收，原件和安全错误永久保留。
3. 同一负责人新的 `repair_stalled_review` claim/paid raw，指向第 2 层拒件；有效应用与实际 producer 归第 3 层，不能记在第 2 层原票上。

优先沿既有 `team_rejection` 新 stage=`stalled_review`，family key 为**原负责人 review claim.binding**，不是专员原 task_ticket 或 terminal binding。原 producer slot=`review_stalled`，修订 slot=`repair_stalled_review`；stage 与模型 slot 有明确映射，不能用通用字符串拼接误写成 `repair_review_stalled`。修订 ticket 沿现有 `team_rejection.ticket` 通式，按 stage、原 claim 及新 packet.binding 分离。

### 10.3 建议新增域接口

| 接点 | 建议合同 |
|---|---|
| `team_stalled_review.repair_base(db, version, source)` | 从原 stalled claim/source、当前相关真实任务事实和 lead scope 重建可信 flat base，明确 `original_claim_binding`；保留 question/minimum_delivery、当前 tasks/affected_task_ids、材料与版本及同一 Decision schema。无旧 bad raw、任意异常或非法原值。 |
| `require_repair_base(db, version, base, *, current=True)` | 新发送/应用核 affected 当前可编辑事实；`current=False` 按已冻结 claim.evidence 与真实历史阶段原件及当前来源只读核验，不能因无关新 work/head 或成功后已停止而抹掉 paid 原件。 |
| `team_rejection.record/prepare/receive` 新 stage | 原拒件使用 actual review_stalled producer3；`safe_stalled_review_errors` 只发固定规则/合法字段路径及当前 allowed_task_ids。claim.evidence 为完整可信 repair_base。accepted 仍解析同一 stop_affected 决定并核真实范围；错误/Hold/no_progress 保留原件、归原负责人。 |
| `team_stalled_review.receive_repair(..., packet, raw, producer)` | 与新 family accepted、有效决定记录、真实 stalled_stop 应用同事务。保留原 claim/raw/rejected reason，不清原 rejected 事件。重复同回件幂等，冲突拒绝。 |

`replay` 新合同应显式增加 `repair_binding`、`effective_raw`、`effective_producer`（未修订时明确原值/None），当前 `decision/application` 指有效应用；`raw/claim/原拒因` 仍是最初负责人原件。所有 caller 同步新 read-model，不用“最后 raw 一定有效”的 fallback。摘要每项保原 source/claim_binding，并加明确 repair_binding，producer 是实际有效出件票；不要把新 producer 与旧 raw 混配。

原负责人决定“停哪些任务”仍由新回件填写完整合法 affected_task_ids，工程不预改原答。首片继续 stop_affected；有据收窄/改派/新办法续办仍按 §6 后续施工，不能把修订功能变成长期 stop-only 上限。

### 10.4 运输、调度和准确应用

运输新增 `repair_stalled_review(packet,ticket)` 与 `known_stalled_review_repair(packet,ticket)`（最终命名施工时冻结）。fresh send 必须有持久新 claim、当前团队授权和 scope；本地验证原 review_stalled paid raw==原保存拒件，后继修订再验证历史确切 repair claim 的实际 wire/raw，不外发旧拒答。原 terminal paid 祖先仍需独立核，不能只证明新 repair 票存在。

原或修订票 unknown 都只读原票，不换 claim/账号；未返回用量记未知，不挡 returned 有效回件。已确认返回后业务拒收才建立下一张本人修订票；相同客观错误/有效结构加相同事实归 no_progress，换 reason 或随机非法 ID 不算新办法。当前事实确有相关变化时可冻结新基包，不能用全局无关 head 不断造票。

调度复用现有四 future 槽和 jobs 扫描，不建第二队列。先保存原负责人 rejected 与实际 producer，再创建修订 family；两者之间工程崩溃须能从原件幂等补登记。paid returned→intake/apply 前中断只读新原票接回一次。任何受阻不拖停独立任务/课题。

`stalled_stop` 必须明确原 review claim 与实际修订 claim/producer：原 source 仍指专员 terminal，第 2 层 original_claim_binding 保留，第 3 层 repair_binding 用于 paid/application 证明。摘要只采纳新有效决定，并可追原拒件；`verify_stalled_review_completion` 按 repair_binding 查实际有效 producer，不能继续要求原 review_stalled.raw==新决定。应用、返修 accepted 与有效决定更新同事务，失败无半成功。

### 10.5 增量验收和归属建议

- 域：`team_rejection.py` 新 family/schema/safe errors/客观 no_progress；`team_stalled_review.py` repair_base、冻结来源、effective lineage、原子 receive_repair。
- 调度/摘要：`team_dispatch.py` 原 source 与实际修订应用身份；`team_dispatch_summary.py` 原答与有效决定分离，逐 work/source/current proof 不放宽。
- 运输：`research_role_transport.py` 原/祖先/修订三层 paid proof、fresh/known 分开，摘要归实际 producer。
- root：round/worker 正常登记、未来发送、only-read 恢复和前端状态；旧成功任务/原 review 票不重发。
- 新正常红文件由本任务独占；原 `test_team_stalled_review_api.py` 和已过生命周期不动。

正常绿应沿这同一个新红：原 data no_progress→原负责人 paid 决定错 ID→rejected raw 保留→同负责人真实新请求及 paid 修订→合法范围实际 stop→独立 custodian 同一 work 保留→summary 输出有据缺口。预期 7 唯一 returned 票，正式计算/启动/结项数零。这里只是预期，当前尚未验到修订调用。

新增负例另验：错 source/original claim/terminal/raw/祖先/wire 零发送；unknown 不重发；修订错目标不应用；跨 source 或编辑在途/returned 拒；重复同票幂等、不同 raw/producer/application 冲突拒；相关事实变化与无关 head 区分；缺账单有效回件可收；再次无进展不无限造 claim。未有新办法时归负责人收窄/改派/退出处置，不假装全部研究已完成。

## 11. 显式收窄/改派的单 successor 设计

只读盘点与下一切片合同见[单 successor 方案](2026-11-27-research-lab-task-successor-cut.md)。建议沿现有 source 与 paid 链增 `replace_task`：负责人完整指定新 role/goal/completion_criteria/refs/depends_on，平台生成新 task_id，旧任务/原票/工作保留；只有负责人明确选择的、从未派发的 blocked 依赖才 redirect。负责人可重新分派本题自己有权的已审材料，原专员窄 refs 不是永久研究上限；旧在途快照不改。

方案列出当前 first_reply-only 查任务、add_item 配对、摘要/计划选择的实际断点及分片归属。当前完整合同已加必要 approach/decision_use，并已取得同角色、同 goal/资料但不同办法的正常红，见单 successor 方案 §10；随后再验换职责。其他 stage 和正式 successor 计划链另验，未新增多任务 DAG 框架，不预写成功。
