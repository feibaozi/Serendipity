# 同题局部复核 Hold 后的新消息续审

2026-11-27。工程主代理已审，§3–5及§7已实施；初审Hold正常强链63.35秒、targeted54.77秒、本人返修合法Hold69.61秒分别通过（历史§55.69–71，前两各十四票、后者十五票）；新续审两阶段paid-before-intake/unknown四项114.76秒通过（§55.72，同进程固定故障），原复核要求完整送达。targeted本人修订Hold正常、实际跨重启、第三消息unknown及连续多Hold实际paid长链仍未验，不扩证明范围。下一平台共同缺口转owner-stage持续工作身份。承接[阶段后局部复核](2026-11-27-research-lab-peer-update-review-cut.md)。本片不重开已有summary/plan，不重发旧票、不扩大旧授权，不将Hold视作批准或结项。

## 1. 实际首红和现有差异

[test_team_peer_update_hold_reopen_api.py::test_real_second_peer_fact_reopens_held_review_without_reasking_unchanged_work](../../../../backend/tests/test_team_peer_update_hold_reopen_api.py) 首跑14.26秒，session 71102 exit1，第190行 assert len(owner_inputs)>1。正常 lifespan/POST；两项已发 helper 用 Event 分别放行正常修订，父先见双失败并提交原 work，独立 custodian work 保留。第一合法晚到意见触发真实 paid lead Hold，无变化的两个 GET 与0.8秒观察均零重问；第二合法意见实际落盘后仍 waiting/peer_update_review_wait，owner 仅一次、无 summary。

十张唯一 returned：lead、data三张、custodian、observer、repair_observer、challenge、repair_challenge、review_peer_update。project `f547104f…`，version `8c2453e4…`，原 work `66249f1e…` / hash `3852740e…`，独立 work `83bd95a2…`；Held 第一消息 `551380a3…`、Hold票 `1aa4dccc…`，第二消息 `318c5d6f…`。原现场 `_tmp/sop-p4-peer-update-hold-reopen-api-test/red` 保留。固定供应方工程红，真实模型及正式研究计算零；未伪造未来续审 schema、消息、ack、feedback 或批准。

当前 [team_peer_update_review.pending_sources](../../../../backend/app/research_lab/team_peer_update_review.py) 将 Hold task 加入 blocked，但不返领取；[worker._wake_tickets](../../../../backend/app/api/research_team_worker.py) 只遍历该列表，故新消息虽进入 [dispatch.pending_peer_updates](../../../../backend/app/research_lab/team_dispatch.py) 的实际差集，负责人没有下一领取。不能简单删除 blocked：那会在无事实变化时重复调用，或为同 work 建并行冲突链。

## 2. 两种方案与选择

| 方案 | 正确性与代价 |
| --- | --- |
| Source 保旧批，仅把新消息作为重审上下文，处理完旧批再另审新差集 | 安全但同一新事实通常会驱动两次负责人判断；也容易误报第一次已处理新消息。 |
| 明确 reopen proof，下一 Source 合并仍未审旧批与实际新消息 | 一次负责人判断覆盖确切批次；需要明确跨 Source 的原 revision 谱系及按实际被审 work ack。推荐此方案。 |

普通工作中回信仍由角色直接使用；只有已有阶段成果的未审增量集中交负责人。本片只接实际新 message。**纯 source_versions 变化另列未验**：context.review_version 常随之变化，现 _lead_scope 还核 seed 与当前材料一致，dispatch 也核 material_hash；workspace.correct_source/attach_source 没有正常生产调用，不能将任意本地 journal 改写自认成获准版本事实。若 review/链范围改变，仍拒旧 fresh，不扩大旧审批。

## 3. 最小冻结合同建议

Source 仍为四键 `{task_id,old_work_id,request_binding,updates}`。下一 Source 与旧 Hold Source 的前三项必须完全相等，updates 是“仍未 ack 的旧批＋真实新增消息”按实际 journal 顺序合并；不删旧批、不改旧 Source、旧 claim、Hold raw、旧票或旧 work。

packet 新增必需 `reopen`，普通领取显式 null，续审为：

```text
reopen = {
  from: {
    source: 原 Hold Source,
    claim_binding: 原 phase claim.binding,
    hold_result_binding: 实际 Hold result 行 binding,
    repair_binding: null 或该 Hold 所属本人修订 claim.binding
  },
  facts: {
    updates: [只列原 Hold packet 未包含、真实新增的 {request_id,message_id}],
    binding: seal(['peer_hold_new_messages',version,from,updates])
  }
}
```

普通 Hold：from.repair_binding=null，hold_result_binding 精确指 peer review journal 中该 claim 的 status=hold result；核原 phase schema 与 action=hold、实际普通 owner paid 票。本人返修 Hold：指 stage=peer_update_review、familykey=原 phase claim.binding 的真实修订 family；from.repair_binding 与该 family claim 精确相等，hold_result_binding 指其实际 Hold result，producer 是实际 repair_peer_update_review 票。被拒 raw、no_progress 或未知运输不能冒称有效 Hold。

建议具体只读 `require_hold(db,v,locator)` 返回原 packet、有效 Hold 意见、实际 producer/修订身份与 result 原件。它不调用 require_result 冒造 accepted，也不生成应用。前端保原 Hold；reviewer 可见合法 reason/reopen_when，不转抄原坏 raw。相关输入完整范围仍须在本题当前许可内。

packet另有必需held_decision：普通领取为null，续审为require_hold实际合法{action:'hold',reason,reopen_when}三字段。只给from/facts身份会漏掉负责人上次为什么暂留以及重开条件，不能算研究上下文已接全。_body/require_claim/repair_base均冻结核等，不复述原拒件raw；运输仍核该意见的实际paid原点。

facts 必须非空、逐条来自真实 peer mirror/consult/work、能过现有 paid 来源证明，且不在原 Hold packet 的已审输入中；重复GET、旧消息、无关task head或无来源计时不能构成新事实。平台只证明真实新message身份、paid、未读未ack，不按finding/reason措辞相似度拦截真实新消息；新意见是否改变研究判断由负责人决定，可以维持、要求修订或再次有据Hold。

不需要另写 reset/forward 事件。新 claim 自带 reopen 父指针，旧 Hold 的唯一合法后继可从实际 saved claim 反向索引。prepare 在同一写事务中核真实 Hold、事实差集、没有同 work 活动后继，再追加新 claim；重复调用复用它。未返回原票继续原票核清，领取期间再到的新消息不并入已发 claim，也不再开并行链。旧 Hold.raw/status 不改，调度只派生“已有合法后继，不再阻新链”；无合法后继仍保原等待。

## 4. phase、原 revision 谱系与精确 ack

phase 继续 initial/targeted，**不能把 targeted Hold 的重开降成新 initial**。初审 Hold 后重开仍 initial/new_work_id=null；targeted Hold 后仍 targeted，new_work_id 必须是原 Hold 实际审核的同一新 work，revision_binding 必须是它 packet.assignment.peer_revision.binding 指向的实际原修订请求。

合并后的 Source 与 work 冻结的旧 revision Source 不相等，这一差异只能通过 reopen 证明：沿明确的已存 Hold→新 claim 父链逐边核同 task/old_work/request_binding、旧批完整包含、真实 facts 增量及原 phase/new_work/revision_binding。最终必须落到真实 revision_requested 行及该新 work 原冻结的 Source；原 work/packet 不重写。多次 Hold 重开沿真实父链检查并用访问集合拒环，不设任意深度上限。

现 `_body` 中 `lineage.source==source`、C accept/proof 中 `actual.source==event.source` 不能直接删。普通分支保持精确相等；reopen 分支调用明确的 `require_revision_source(db,v,packet,revision_binding)`（名称可施工时统一），返回原真实 revision 行并核完整父链。C 三应用事件和汇总证据显式携带 reopen；targeted 应用再明确记录 revision_binding，普通初审为 null，便于 dispatch replay 核实际原请求。A paid proof 同时证明新 owner 票、原 Hold 票、所有 reopen 祖先与实际 new work。

ack 必须落在**被本次负责人实际审核的工作件**：maintain→source.old_work_id；accept_revision→packet.new_work_id；request_revision 与 Hold 不 ack。修改 C pending_peer_updates 的 acknowledgement key 及 B._acked，不能都固定用 source.old_work_id。否则新消息晚于 new work 时，即使负责人已结合它审核该 new work，消息仍会重复成为 pending。

ack 只含本次新 Source.updates，后到消息不清。它表示负责人已审并维持/接受，不能说原作者在旧 work 中已见新消息。若负责人 request_revision，角色继续同 task/role 的真实新步骤，新 work 经独立 targeted review 后才解除该批；首片已有 helper 有效 PeerAnswer 的多版本传播及已交/在途下游冲突边界不放宽。

**施工发现的相邻衔接。** targeted再次request_revision时，下一原角色的prior_submission必须指向本次实际被退回的new_work，不是最初old_work。C新增域已实红4.86秒：应最新9de0be…却仍给最初2b02ed…。workspace请求改冻reviewed_work安全投影，initial取有效base.old_work、targeted取有效base.new_work；最初baseline继续在Source/负责人packet保留，不覆写原work。该修正与本片actual reviewed work/ack一致；修后回执另记，不预写通过。

## 5. 具体接口与文件差异

- **team_peer_update_review.py**：新增 require_hold / reopen 候选派生与父链验证；pending_sources 只在真实新消息时派生合并 Source，按 actual saved 后继排除历史 Hold 的活动阻挡；prepare/replay/require_claim/repair_base 保留 reopen 与事实快照。建议 `prepare_pending(db,v,source,project)` 在现 journal 内统一返回正确 claimed/initial/targeted/reopen packet，避免 root 见 replay(None) 就猜 initial；现 prepare 的显式 phase/new_work 参数可继续作域入口，但不能接受没有合法 reopen 的跨 Source targeted。
- **team_dispatch.py**：pending actual 差集不变；三应用/原 revision 读回增加 reopen 与 targeted revision_binding，严格验证跨 Source 谱系；accepted ack 按 new_work_id，maintain 按 old_work_id。未派下游继续等待未解决批；在途/已交件下游不被重写，独立分支继续。
- **team_workspace.py / team_dispatch_summary.py**：新复核请求冻结 reopen 身份，旧 work 不改；summary 带真实续审/应用证明，仍拒未解决批。新 claim 本身不是 ack，不解除计划 gate。
- **research_role_transport.py**：fresh/known/summary proof 核 new packet、真实 Hold/修订 Hold 的 paid 祖先、真实新增消息、原 revision/work 和完整材料范围；未知不换票发送。新 packet.binding 已包含 reopen，可复用现 ticket 公式生成独立票，不改原票。
- **research_team_round.py / research_team_worker.py**：begin 用 prepare_pending 取得真实 phase；wake 发现的是事实指纹对应的合法候选，不能每 tick 为 Hold 生成新发送。records/public 展示原 Hold 及其实际后继，历史 Hold 不再单凭 status 拖停已完成的新链。
- **team_rejection.py 与只读 UI**：负责人本人修订冻结并验证新 claim 的 reopen/context，不夹运输中晚到消息；显示“保留原暂留，已有新事实续审”，不改旧 raw/status，不增用户批准按钮。

以上是同一队列/journal 的具体业务接点，不是新增编排器。确切函数名可在单写分工时统一，Source/phase/实际 work/paid ancestry 关系不能省略。

## 6. 验收顺序与未验范围

先以已保留正常红为同输入基线，只在合同冻结后补未来合法 owner 回件：第一批 Hold→无变化零发送→第二真实消息→正确 phase 合并批续审→真实 maintain 或 request_revision/targeted接受→summary/public；旧票/两批/原 work/独立 work 均可核，正式计算零。不得手写 ack、重置状态或删除原 Hold。

随后独立补 targeted Hold、实际 new_work 晚到消息的精确 ack、多次 Hold 父链、途中又到第三消息、本人返修 Hold 的真实 producer、unknown/paid-before-intake与假父/假事实零发送；只验新衔接。不将 initial 正例代替 targeted，也不把无变化等待算完整正向闭环。纯获准来源版本续审、已有 summary/plan 重开、helper 有效答复多版本及下游同步复核仍未验，不能用本片放宽原权限或来源守卫。

## 7. 定向审阅必须实际拿到原复核要求（正常定向Hold链已验）

当前证据见历史§55.70：四新增域、六新增运输节点及原focus/用途组件分别通过；root新的targeted Hold正常首集成54.77秒通过，十四张唯一returned。同一newwork原冻结输入未见第二合法新消息仍保持，负责人明确依据新消息接受只ack该actualnewwork，没有伪造作者已读、降初审或重复审核同消息。新续审两phase正常恢复、本人修订Hold正常链等余项仍未验；以下合同已实接，固定判断不计真实研究自主性。

施工审计发现targeted packet只有revision_binding，work安全投影不含原assignment.peer_revision，负责人未实际拿到指引要求对照的原request_revision.reason/focus/decision_use。这属于研究上下文缺口，不能拿固定供应方会按测试回答替代。初审正常链已有工程证据，不声称其固定target判断证明了真实研究上下文完整。

packet新增必需revision_decision。初审明确null；targeted是原实际RequestRevision完整五键{action,reason,focus,decision_use,refs}。getter revision_decision(db,v,packet)复用require_revision_source取真实revision_requested行，再按该行event.source/claim_binding取require_result有效决定并核相等；跨Source重开仍落原newwork对应的实际请求，不取最新Hold、当前target意见或后来的另一次请求。原被拒raw不入wire，repair_base冻结此字段。

原合法负责人自由意见的完整产生范围是该require_result.effective_base.materials/source_versions；targeted输入须全量包含且值/版本一致，不用refs子集洗窄。运输沿该actual request行及repair_binding核原owner/本人修订的实际paid回件，当前target票不能自述原focus充证明；不改现require_hold六键或require_revision_source返回值。

B独占域/rejection及新增字段测试；A独占运输/付费证明；C独占新的targeted Hold正常fixture，root首正常入口集成。不重初审已绿正常场景。新场景须原request→真实newwork→targeted Hold→新消息→保持targeted/newwork/revision续审接受→summary；新审核者实际看见原request五键及合法held_decision。newwork原冻结输入未见第二新消息这一事实须保留，负责人依据新消息接受只形成正确newwork ack，不能说作者已经看到；无变化及重复GET/POST零发送、旧work/原Hold/独立work保、正式计算零、项目open。新回执未取得前不预写通过。
