# 第四包原出件者接回拒因切片

2026-11-27。第1–5节保留开工盘点。汇总、首答及协调决定返工的正常入口固定验收见[施工历史 §55.14 起](../2026-11-21-research-lab-construction-sop.md#summary-rejection-return-cut)。§7 记录协调切片的开工设计。§8 记录专员及协助返修设计，对应普通终态、双消息及恢复的实际证据见[§55.16–24](../2026-11-21-research-lab-construction-sop.md#lead-rejection-return)。工具续答与任务动作仍须按自身原票取证。执行边界见[阶段 SOP 第四包](2026-11-27-research-lab-collaboration-sop.md#package-4)。

## 1. 当前正常入口的实际终点

| 出件位置 | 代码与事件路径 | 已有能力与具体断点 |
|---|---|---|
| 负责人首答引用错误 | begin 取得原模型首答 → compile_jobs 抛 MetadataReferenceRejected → worker._advance 记录 blocked。 | 模型原票保存在 ModelAccess；当前尚无主任务时，负责人首答直接停在“派工引用不在本包可用来源内；未派工，未自动重发”。没有自动生成负责人本人的修订待办。 |
| 负责人汇总合同或 work 引用错误 | summarize 读取已成功的任务提交 → 负责人原答 → team_dispatch_summary.submit 校验失败 → SummaryReceiptRejected → worker blocked/summary_receipt_rejected。 | 原模型回件和成功专员成果保留。当前没有从该拒因创建负责人修订领取的正常入口；blocked 也不在普通 _wake 的 needs_reconciliation/waiting 发现范围中。 |
| 中途负责人协调决定被拒 | _receive_coordination → team_coordination.receive → 保存原 raw 和 rejected 原因 → dispatch coordination_rejected。 | coordination case 保存 rejected，requester 仍 awaiting_coordination；team_coordination.pending 排除 rejected，已知拒收不会被作为未知运输重发。缺口是把错误交回这次负责人出件者。该 case 的 task_id 指请求协调的专员，不能据此把负责人拒因送给该专员。 |
| 主任务阶段回件或任务动作格式错误 | _receive_role 对 progress、ask_role、coordination_request、普通 reply 的校验失败 → collect(error,rejected_reply)。 | 原答被保留，但多数原因是整句概述，没有直接附失败字段和当前可用引用。当前不会自动调用 feedback 建立同角色补正。有效其他任务仍能留存或完成。 |
| 协助任务格式或引用错误 | 同一 _receive_role → assistance collect failed → publish_failure → 父任务收到 peer_failure。 | 父任务可按已知失败接回，固定 peer wait API 已覆盖。它证明失败能传回发起者，未证明错误被送回原协助角色自行修订。若直接复用 feedback，当前函数从 first_reply.assignments 查原 assignment，动态 assistance 不在其中，查找没有匹配。 |

上述调用点分别见[派工和收件](../../../../backend/app/api/research_team_round.py)、[首答编译](../../../../backend/app/api/research_metadata_jobs.py)、[常驻工作器及 _wake_feedback](../../../../backend/app/api/research_team_worker.py)、[协调拒收及 pending](../../../../backend/app/research_lab/team_coordination.py)、[dispatch.feedback](../../../../backend/app/research_lab/team_dispatch.py)和[协助失败回传](../../../../backend/app/research_lab/team_consultation.py)。

工具续答已有 producer 定位，用于核实提交实际出自哪张原票。第四包处理工具续答产生的已知拒因时，应引用该 producer 票和冻结材料，避免退回最初那张 role 票。运输已发未知继续按原票核清。[正式运输](../../../../backend/app/api/research_role_transport.py) · [工具恢复工程验收](../../../../backend/tests/test_team_tool_resume_api.py)

## 2. 哪段已自动，哪段仍需工程装配

worker._maintain 每次都会轮询 _wake_feedback。它只扫描已经存在的 dispatch feedback 事件。当前维护循环先查 state.local_team_feedback_inbox，未配置时从 research_feedback_receipts.read 读取本地 permit 和回件。read 不进行推理，也不调用模型。没有预先写好的 permit 时返回空；有 permit 却没有本阶段回件时，也无法凭空形成补正意见。[本地反馈收件](../../../../backend/app/api/research_feedback_receipts.py)

FeedbackContinuation 已能使用 ModelAccess、原票和官方目的地进行真实反馈阶段调用。其 stage 有 adjudication、specialist、review，支持负责人补正、暂挂、显式改判和局部复核。构造它需要完整 scope、issue、task_id、role 及 simulate 或 release 回调。目前 app 与 scripts 中未找到正常生命周期实例化 FeedbackContinuation 的调用；固定运输则在测试或隔离调用者中通过 consume_one(fixed_feedback_transport=...) 注入。不能将这个参数名称里的 fixed 推断为该类永远不能真实调用；它的 live 路径确实存在，只是正常常驻服务没有自动装配。[反馈运输及 FeedbackContinuation](../../../../backend/app/api/research_feedback_transport.py)

本地补料审阅者 state.local_team_reviewer 已由其他入口使用，和 local_team_feedback_inbox 是两个不同回调。已经有本地对齐审阅者，不会自动生成首答、汇总或协调修订回件。现阶段的缺口包括“拒收 → 待办”与“待办 → 按现有许可选择原出件者执行”两段，不能仅接一个函数参数就宣称全部完成。

## 3. 旧证据如何复用

- **历史真实。** §52.5 使用预制的合成拒收起点，随后负责人本人补正、数据角色局部重审及负责人定向复核三次真实 HTTP 200。连同 §52.4 共四次、7,839 token，耗时 40.031 秒、估算费用 ¥0.048234。它证明当时已装配的反馈链能真实处理本人拒因。历史题、票与授权已消费，本包继续引用该证据。[历史 §52.5–7](../2026-11-21-research-lab-construction-sop.md#autonomous-role-feedback)
- **历史固定。** §52.6–7 包含同题改判、无进展、实际子进程续办、未知运输及在途来源更正。这里按原场景引用，不能自动覆盖新任务身份、assistance 或新的协调阶段。旧测试中仍有使用原角色身份或旧构造参数的夹具，文件存在本身不代表其当前运行状态。
- **当前任务身份下的原语。** test_team_task_feedback 用不同 task_id 验证修订票、回件与定向复核不串任务；它显式创建 feedback、permit，并模拟反馈运输。可复用身份与幂等断言，正常拒收后自动派回仍需新增入口证据。[任务反馈测试](../../../../backend/tests/test_team_task_feedback.py)
- **当前已知失败接回。** peer wait 的已知越范围协助回件可以唤醒原父任务，收到 peer_failure 并继续交件。原协助角色的自动返工尚未由该场景证明。[peer wait API](../../../../backend/tests/test_team_peer_wait_api.py)

## 4. 推荐的最小第一条正常入口红例

优先补负责人 summary 的 work_id 拒收。该位置已有同题成功成果、明确当前合同与唯一原出件者，适合单独验证新增衔接。

1. 从 A–F 题面及已审合成目录形状创建隔离课题，登记当前团队授权。用 create_app 正常生命周期与 POST jobs 一次入队。只固定最终供应方响应，保留真实 Provider、ModelAccess、任务派发及收件。
2. 负责人首答合法派一项 data；专员正常提交，获得真实 work_id。负责人首次汇总给正确 task_id，但附错误 work_id，其余研究意见和下一步为合法 wait_material。原模型回件应当明确 returned，收件仍严格拒绝错引用。
3. 改前记录 summary_receipt_rejected、原汇总票及原回件、数据 work_id，确认常驻服务没有本人的新待办和后继回件。若只是未知运输，先定位原因，不能作为这条红例。
4. 改后由平台根据已知拒因生成负责人修订待办，附当前允许的任务/提交引用、失败字段及可保留内容。原资料和任务成果保持绑定。供应方下一次实际请求须包含上述可核信息；固定模型选择修正 work_id，再经过原汇总收件校验并完成 wait_material。
5. 查询账本证明首答一次、data 一次、原汇总一次、修订汇总一次；原 data work_id 和原汇总回件仍在。重复 GET、POST 和维护 tick 不多派修订。课题保持开放，正式计算启动数为零。

建议分别记录原输出合同的拒因、修订的原出件者、修订原票及父拒收身份、实际请求正文和最终接收结果。后继阶段名称由实施合同明确，不强制测试猜测 slot。测试不手写 feedback/permit，不注入 local_feedback_inbox，也不直接调用 FeedbackContinuation 来代替正常服务自动建立修订。

这一例只验证已知 summary 引用错误回到负责人。之后再接首答 refs 拒收、coordination_rejected，以及 primary/assistance 角色本人格式修订。每一类均须经过自己的正常原答与收件入口。

## 5. 后续复用与需要补的状态

保留一份按“原出件阶段与原票”绑定的拒收记录。首答没有任务时仍能记录负责人待办；summary 关联所审提交集合；coordination 关联 case/claim；角色回件关联具体 task/request/producer。原答、失败字段、允许引用和权限范围来自已有账本及冻结合同。协调 case 的 requester 和拒收答复的 sender 分别记录。

修订票从原拒收身份与实际修订请求生成。重新询问不能使用已经成功返回的原票换一份答案；也不能在旧票未知时先新开补正。新团队模型调用授权继续按用量观测，旧隔离 release 仅作为其原范围历史许可。把角色已见原答重新送云端之前，仍须遵守当前外发边界，使用可审的拒因、必要意见及本题获准材料投影。

primary 格式修订可复用现有 feedback 的部分判断。assistance 则必须从 add_assistance 原事件找目标及合同，保留父请求、失败回传和后续修订的版本，不把后来有效答复写成“从未失败”。如果父任务已依据失败继续或交件，修订回信成为新消息，由原承办者或负责人按当前阶段处理，不能静默覆盖已使用的输入。

协调决定拒收后，负责人自己的修订应重新核案件范围、仍可编辑的任务状态和实际材料版本。目标任务已经开始或交件时，旧决定不能靠修正字段重新应用。纯格式修正、实质改变研究判断、来源过时和未知运输分别进入适合的处理动作。重复错误且没有新证据或不同办法时，交负责人收窄或停止；不以固定重试次数取代研究判断。

本切片不新增平行队列。复用当前 dispatch/review journal、模型原票和正常维护发现，先让一条负责人 summary 拒因闭环实际运行，再把同一类绑定和收件规则扩到其他阶段。当前文档仅为设计，尚无本包新的运行证据。

## 6. 首条汇总返工的实际切片（其余阶段仍未接）

当前实现及证据以施工历史 §55.14 起为准，上文第1节保留开工盘点时点。新增 team_rejection 复用 review journal，当前只开放 stage=summary。键为 version/stage/原 evidence binding；原回件和 producer 仅本地保存。修订 claim 绑定原拒因、父 claim、当前有效 summary_request、safe_errors 及递增尝试身份，递增值只标识记录，不是轮数或费用上限。

实际修订运输为 repair_summary，复用已有团队授权与 ModelAccess，持久 claim 必须先提交才能发送。守卫分别核原 summary/此前 repair 的真实付费票、旧 claim 的确切 wire、当前来源与有效阶段成果。外发只含本题获准 evidence、schema、字段路径/固定规则及允许 task/role/work 映射，不包含旧原答、错误原值或任意异常文字。不同有效修订可以继续；重复通知和未知票不造新 claim。

summarize 的原收件规则保持不变，修订仍要通过同一 submit；通过后 summary 事件保存 repair_binding，与返工 accepted 结果在同事务落盘。暂停输出为 {hold:true,reason,reopen_when}，它不是研究结项。格式不完整的 hold 也是原负责人的已知拒因，应再次修订；技术 RoleReceiptPending 不能因继承 ValueError 被记成业务拒收。常驻恢复优先核修订票，不能把成功返回的旧错误 summary 当作新唤醒重复使用。

客观格式进度不使用原回件 hash 代替：只换 reason/basis、任务顺序或非法随机身份不算进展；逐步消除失败字段或不同有效结构安排可继续。程序不凭相似度判断研究方法价值。no_progress 当前只保存并暂留负责人处理，自动交负责人改派/收窄/退出尚未齐全；不能把它称为完整自主停止或完整第四包。

本次主代理联验50项、Hold字段增量2项及Chromium只读展示有各自记录，所有供应方响应固定。首答引用拒收、coordination_rejected、primary/assistance 原作者返工仍需按自己的正常入口接入。旧§52历史及显式手工反馈接口不被改写成新版正常入口的成功证据。

## 7. 协调决定拒收返给同一负责人（以下为开工时点设计）

本节是在首答返工联验并行期间对协调路径的只读复核，不更新上节已经封存的验收口径。当前 `team_rejection._stage` 已接 `lead/summary`，**尚未开放 coordination**；首答的新运行证据由施工历史另记。本节没有新协调修订的通过证据。

### 7.1 已有实现与必须修改的直接断点

| 位置 | 当前代码事实 | 下一片要改的具体合同 |
|---|---|---|
| `team_coordination.replay/prepare` | 一个 case 只允许一次 `claim`；收到 `applied/rejected` 后该次收件终态。`prepare` 已有 claim 就原样返回，不生成本人修订。 | 原 claim、原 raw 和拒因不可覆盖；在同一 case 上关联负责人本人的新修订 claim，保留每次确切生产票及结果。 |
| `team_coordination.pending` | 明确排除 `case.rejected`；它正确避免将已知拒收当运输未知重发。 | 分开初次协调待办与已知拒因返工待办；拒收后领取新返工票，而不是把旧 case 再塞回原票 pending。 |
| `team_dispatch._state` | `coordination_rejected` 保留 requester 的 `awaiting_coordination`；后续 `coordination_decision` 因 `case.rejected` 守卫不能直接应用。 | 新有效修订必须有独立、可追溯的应用事件。原 rejected 事件仍在；允许本人的新已核修订解除这次等待，不能删除 rejected 标记假装首次通过。 |
| `team_coordination.receive` | 原 raw 与拒因持久保存，重复同 raw 幂等；应用前检查当前图、可编辑状态、共同可见材料及 claim 内的相关依赖快照。 | 提取共同应用校验，供初次与修订收件复用；修订使用其本次冻结的当前任务事实，不能用第一次 claim 的旧状态强套当前任务。 |
| `research_team_round._receive_coordination` | 仅调用原协调收件；当前事务核课题开放与 review version。 | 在同一业务事务中保存已知拒收及真实 producer，创建/接收原负责人的返工；有效决定的应用与返工 accepted 同事务提交。 |
| `_Provider` 与 `verify_coordination_completion` | 初次协调有专用票、原 requester 的真实已付费回件证明及冻结 scope；完成复核仍只接受 `coordination` 原票。 | 增加 `repair_coordination`，查确切祖先原票；完成复核按实际出件阶段查原协调或修订票，不把修订答案记在原票上。 |
| worker / 前端 / summary | 常驻只从初次 `pending` 找原协调票；已知 rejected 会 blocked。汇总和展示读取单次 case claim/raw/decision。 | 接返工待办、原票只读恢复及最小公开状态；汇总读取明确的有效决定与 producer，同时可追原拒件，不能沿用“最后 raw 一定是第一次 claim 原答”的假设。 |

源码依据：[协调域](../../../../backend/app/research_lab/team_coordination.py)、[派工状态及依赖范围复验](../../../../backend/app/research_lab/team_dispatch.py)、[正常收件](../../../../backend/app/api/research_team_round.py)、[正式运输](../../../../backend/app/api/research_role_transport.py)、[常驻恢复](../../../../backend/app/api/research_team_worker.py)、[汇总原票复核](../../../../backend/app/research_lab/team_dispatch_summary.py)。这些是当前已有构件，不能据此把下一片标成已通过。

### 7.2 建议冻结的共享接口

复用现有 journal 和 `team_rejection` 的 `record/replay/prepare/receive`，不建新队列或数据库。以下为下一片建议合同，开工时由域、运输和运行时共同定稿。

1. **拒收的原出件者。** 新 stage 为 `coordination`。family 键用 `(version, coordination, 原协调 claim.binding)`，显式关联 `case_id`。原 producer 为 `coordination`，修订 producer 为 `repair_coordination`。case 的 requester/task_id 是提出协调请求的专员，**不是这份被拒决定的作者**；不能把拒因返给 requester 代负责人修答案。
2. **安全错误投影。** `safe_coordination_errors` 只输出字段路径、固定规则和当前允许的具体任务/可编辑任务/依赖目标。可定位的规则包括字段格式、未知任务、超 case、任务不可编辑、依赖环、材料范围；不能定位时给通用合同代码，不外发任意异常文字、非法原值或整份拒件。来源过时及案件失效单列状态原因，不能冒充普通字段错误反复问模型。
3. **可信当前基包。** 新增只读 `team_coordination.repair_base(db, version, case_id, origin_claim_binding)`：从本题已审 seed、当前真实 task/progress/work 及必要安全派生来源重建负责人输入。保留原题、最低交付、原协调要求、当前可编辑集合和真实相关阶段意见；原 requester 的 frozen scope 继续单独证明原点。负责人可看其已审全题 scope，不把他缩成 requester 的子集；应用依赖仍不能暗扩专员 refs。
4. **新 claim 与当前基包的关系。** 返工 claim 沿已接的 `project/version/stage/request_binding/rejection_binding/parent_claim_binding/base_binding/...` 格式，`evidence` 明确承载本次可信协调基包，输出为现有 `Decision` 或显式 Hold。family 的原请求身份不因任务进展而变，但 `base_binding` 可绑定新出现的、可核的相关事实；因此 coordination 不能照搬 summary 的“当前 base 必须等于初始 evidence binding”。`lead/summary` 已成功合同保持原口径。
5. **真实收件与应用。** 建议 `team_coordination.receive_repair(..., repair_binding, raw)` 只做已持久 claim 的收件适配，复用同一套 Decision/图/范围/当前任务守卫，不另写一套宽松规则。事务内保存实际 raw、生产票和当前应用结果，再向 dispatch 追加修订应用事件，并将 `team_rejection.receive(... accepted)` 一同提交；中途失败全部回滚，不能出现“任务已恢复但修订仍未收件”。再次被拒仍保存本次原件和安全错误，由同一负责人接回。
6. **有效决定不是原件覆盖。** case 读模型须明确区分原请求、原 claim/拒件、各次修订及当前有效决定，例如新增 `effective_decision`（带 claim/repair binding、producer、base binding）。初次成功和修订成功都使用此有效决定投影；所有直接 caller 一次改当前合同，不用角色名推断作者、不用 fallback 隐式把旧 raw 当新决定。原 raw 及旧封存记录不回写；新合同另升上下文指纹，旧 journal 不迁移。

`repair_base` 是只读事实投影，不是负责人决定。平台不能替负责人选新依赖、选择停止分支或重写 reason。第一片仍只允许现有 `revise_dependencies/set_order/stop_affected`，不借返工开放 wait、改派、扩材料或正式研究计算。

### 7.3 在途、迟到和事实变化的处理

| 实际情况 | 正确处理 | 不允许的处理 |
|---|---|---|
| 原协调或某张修订票已发、运输未知 | 保留该 claimed 身份，只读核原票；确认 returned 后再收件或分类过时。 | 换号、造下一张修订票，或把未知当已知拒收。 |
| 仅字段/引用有已知错误，case 和当前事实仍有效 | 负责人领取新返工票；使用安全拒因及当前可核材料，自主给新决定。 | 重问已成功返回的原票，或工程人员补写合法决定。 |
| 被依赖目标由在途变为已提交，目标本身不被编辑 | 可将其作为依赖对象；新基包携带真实 work_id/阶段意见，保留目标原票和成果。 | 为保持旧 claim 状态而重跑成功目标；把“被依赖”误判为“必须可编辑”。 |
| 本次决定要编辑的目标在 claim 后已经派出/提交 | 本份已返回 raw 留本地，记录 `task_no_longer_editable` 等安全原因，不能应用。若 requester 仍等待该 case，负责人可对刷新后的可编辑集合提出新安排。 | 靠修正 JSON 字段覆盖在途快照、撤回已提交 work 或静默重派。 |
| 相关依赖/优先级被其他有效决定改变 | 对实际被编辑的任务重新核冻结依据；不覆盖较新的决定。用真实当前事实刷新后续基包。 | 仅因整个 round_head 不同就作废，或忽略本任务已有的新安排。 |
| 与 case 无关的独立任务完成 | 保留原有效 claim；独立任务的 head 增长不构成返工或重发依据。 | 把任意全局 head 变化都当新进展，为同一错误不停造 claim。 |
| 尚待收件/待返工的 case，其 requester 已不再等待本 case（已停止、交件或进入另一请求） | 标记案件过时/已被后继取代，留存迟到回件；不恢复旧步骤。是否需要新的协调由当前承办角色/负责人按现行任务提出。 | 旧决定迟到后把 requester 改回 ready，或覆盖它的新任务输入。 |
| 已审来源、review version 或授权改变 | 原件保留为对应版本历史；停止旧版本外发与应用，经现有版本/材料流程处置。 | 为消除拒因擅自扩 refs、把新来源塞进旧 claim，或凭旧授权启动研究计算。 |

**读取原票与准许当前应用必须分开。** 当前 `known_coordination/_coordination_projection` 会复验当前 scope；过时案件可能在“读取已返回原件”前就被当前状态拒绝。下一片须提供仅凭原冻结 packet、消息指纹和 ModelAccess 账本核实际 returned 的只读路径，再分类能否应用；只读恢复不产生新发送许可。运输未知问题不能因当前任务变化被遗忘，也不能为完成恢复放松应用守卫。

已应用决定的归档复核不要求 requester 仍在等待；否则正常完成的后继任务会把自身已通过的协调误作过时。待应用的可编辑状态守卫与已应用原票/来源归档复核应分别调用。

“无进展”只比较客观错误/有效结构和真实相关事实；说明换词、非法随机身份、尝试序号或 claim 自身 hash 变化都不是新进展。事实确有变化可由新基包明确引用，但不能把整个 workspace head 当证据变化。研究新办法的价值判断、no_progress 后自主改派/收窄/退出仍需负责人处置能力，本片不把 no_progress/hold/过时视为研究结项。

### 7.4 推荐施工分工与验收负例

- **域代理：** 先用正常原协调决定制造一个真 rejected，扩协调 effective-decision 和返工 family；提取现有共同应用守卫，补当前可编辑集合、同票幂等及迟到分类。不得手工清除 rejected 标记当作修复。
- **运输代理：** 新增 `repair_coordination` 与只读 known；核原 `coordination` 或历史 `repair_coordination` 的真实 producer、确切旧 claim wire 和本次当前授权；外发仅当前基包与安全拒因。
- **主代理：** 接 round 的同负责人返工与独立 future、worker 的当前返工票发现、summary 的有效决定/实际原票复核及前端最小状态。拒件 raw 不进入公开 read-model；可展示需求、状态、尝试身份、当前决定、Hold 原因及重开条件。
- **正常入口验收代理：** 正常生命周期只固定最终供应方。初次协调真返回错误引用 → 持久拒收 → 同负责人真实新请求 → 合法决定应用 → requester 接当前真 work 后继续；独立任务持续完成，成功专员不重发，正式计算启动数零，课题保持开放。

必须新增的负例：

1. case 的 requester 与拒答负责人分离，不能把修订送给 requester。
2. 错 case、错原 claim、伪 producer、伪祖先 raw 或使用新 claim 冒充旧 wire，均不发送/不应用。
3. 原票未知时维护 tick、重启和重复请求不产生新票；确认原票后至多收一次。
4. 编辑 dispatched/returned 目标被拒；只把同一在途目标作为依赖可以通过。
5. 真依赖环、跨 case、宽父 scope → 窄 requester、错 work 和过时来源仍严格拒绝；不因返工放宽。
6. 重复收到同一历史结果保持当前状态；同票出现不同 raw/producer/status/errors 仍拒绝冲突。
7. 只改 reason 或非法身份仍 no_progress；逐项纠正真实错误或不同有效安排可继续，没有系统轮次硬上限。
8. 拒收后目标实际完成：负责人看见新真实成果并提出可应用安排；无关分支完成不重复调用负责人。
9. 负责人修订返回前 requester 已被后继取代，迟到原件保留但不恢复旧任务；此情形不得统计为正常正向闭环。
10. Hold 格式错误回到负责人；有效 Hold/no_progress 仅保留处置及重开条件，不生成最终报告、不替用户结项。

以上均为下一施工判据，当前未验。实际通过后分别追加施工历史，不能用已成功的 summary/lead、旧手工 feedback 或原协调初次成功证据替代本片。

## 8. 再下一片：primary / assistance 拒因返给原角色（只读盘点，未实施）

本节只规划专员和动态协助的正常返工，不改生产。协调 family 正在并行施工，其实际通过范围另记；不能把负责人阶段的成功直接算成专员本人返工成功。当前 `team_rejection` 已接的 stage 为 lead、summary、coordination，**task 阶段尚未开放**。

### 8.1 当前路径的可复用部分与直接断点

| 原出件形态 | 当前实际收件 | 尚缺的衔接 |
|---|---|---|
| primary 普通角色答复 | `_receive_role` → `dispatch.collect` → `roles.submit/_submit_packet`；校验失败再 `collect(error,rejected_reply)`。 | 失败原答在本地 dispatch 事件中，但没有自动生成同一角色、同一具体 task 的修订待办；错误通常只有概述。 |
| assistance 普通答复 | 相同入口，按冻结 `peer_packet` 校验 PeerAnswer；失败后 `publish_failure` 向原父任务发送 `peer_failure`。 | 父任务可以继续，但缺原协助角色自行接回拒因的路径。不能把“父任务收到失败”统计为“协助作者完成返工”。 |
| primary / assistance 的工具续答 | `tool_loop` 获取真实 `tool_<role>` 回件及 producer；`submit_tool` 保原 workspace task、记录实际 wire 和已消费 source_scope，并按 primary 或 PeerAnswer 分流。 | 新拒收记录也必须保存这一实际 producer；当前失败 catch 只传 rejected_reply，不能仅凭它恢复实际工具票及已见来源。返工不得退回最初 role 票冒充出件票。 |
| progress、ask_role、coordination_request 动作 | `_receive_role` 分别校验动作；失败均可落为 collect error。 | 终态修订入口不能冒称覆盖这些动作。它们各自还需同作者、动作合同和实际 producer 的正常红例；合法后继仍须走原 checkpoint/协助/协调入口。 |

旧 `dispatch.feedback` 不能直接充当这一正常自动入口：它依赖外部预建反馈/permit，且仍从 `first_reply.assignments` 查原 assignment，动态 assistance 不在该数组内。`recover_once` 则是领取已失败原请求以读取原票的能力，不能给一张已返回的错误原票再生成不同答案。

代码依据：[统一收件及工具循环](../../../../backend/app/api/research_team_round.py)、[dispatch.collect/feedback/recover_once](../../../../backend/app/research_lab/team_dispatch.py)、[角色原合同与 submit_tool](../../../../backend/app/research_lab/team_workspace_roles.py)、[工具来源投影](../../../../backend/app/api/research_team_tools.py)、[协助失败及答复发布](../../../../backend/app/research_lab/team_consultation.py)。

### 8.2 建议冻结的最小原作者合同

1. **定位具体任务与出件步骤。** 新 task family 应明确 `task_id/kind/role/target`、原 base request binding、实际 producer，以及 assistance 的 `request_id/parent_task_id`。建议 family 的 request_binding 取原实际生产票身份（普通 task ticket 或 tool ticket），再绑定 version/stage，避免同一 base 步骤内不同工具续答串件；最终命名由实施时共同冻结。不能以 role 代 task，也不能根据 parent role 猜协助作者。
2. **作者与调度范围分开。** 数据专员的错误返给数据专员本人；method 返给 method；空闲职责产生的 assistance 返给该具体辅助任务的职责。父任务和负责人可以知道状态，但不替作者改写答复。一般本人补正不先送负责人逐次审批；跨分支冲突、范围变化和无进展才走负责人协调。
3. **以当前可核原件建可信基包。** 从确切 dispatch / add_assistance 原事件、冻结 workspace task、原 reply packet、必要公共上下文、最新有效本任务记录及实际已见来源构造，不能把整份 first_reply 或别人的宽 scope 塞给角色。已派发步骤的原快照不改；需要的新阶段另冻结并保留 lineage。跨版本、来源失效或上下文已被后继取代时，单列过时，不用纯格式返工悄悄扩权限。
4. **保留已有输出合同。** primary 使用其本角色原合同；assistance 使用 PeerAnswer，不能强套 DataReply。工具出件使用其真实 `completion_packet` 所含安全材料和实际已消费 source_scope；新修订记录实际 `repair_task`（名称待定）票及 wire，不伪造原 manifest，也不声称修订来自旧 tool 票。
5. **只发安全拒因。** 字段路径/固定规则、当前允许 refs、已有任务/己方 peer request 标识及必要合同候选来自可信基包；不发 rejected_reply、非法原值、任意异常文字、原始行、本机路径或旧封存回件。纯诊断不能把 intent、预览或角色解释洗成观测。方法候选仅约束已配置执行能力，不能把返工错误投影变成研究手段的菜单上限。
6. **保留失败，另记有效修订。** 旧 collect error、原 raw、失败票和已发布 peer_failure 都是已发生事实。新成功用独立修订 work/应用事件和明确 effective submission 指向它；不改写旧 collect 事件，不把旧失败标成“从未发生”。同一事务内核原件、保存新有效 work、记录返工 accepted 及消息发布；失败回滚，不留半份成功。

第一条施工只接 **primary 终态答复被拒 → 本人新票修正 → 同一角色合同重新收件 → 负责人可审有效 work**。第二条再接 **assistance PeerAnswer 被拒 → 原协助角色修正 → 父任务收到新可核消息**。工具续答的同类链须独立取证。进度/协助请求/协调请求的动作返工、返工中再次选择工具等能力随后按自己的原入口补测，不以第一条终态例子冒称全部完成。

### 8.3 父任务已经使用失败时怎样保留事实

当前 `team_consultation.view` 只把最后事件投影成 answer 或 failure，dispatch 的 `peer_replies[request_id]` 也会以新事件覆盖当前映射。下一片不能仅在 failure 后追加 answer 就宣布问题已解决：这样虽然底层旧日志还在，当前读模型仍可能隐藏已被父任务实际使用的失败。

建议将消息历史与当前有效答复分开：保留原 failure 的事件身份，再追加带 `request_id/assistance_task_id/repair_binding/work_id/repair_of_failure` 的新修复答复消息。父任务、负责人及前端可追“哪份输入在当时可见”。第一份有效 PeerAnswer 仍可登记对应证据源，但不能重写已经存在、已经被消费的源值；若日后修订的是一份已成功答复，必须使用新消息/新来源身份，不能沿旧 ref 偷换文字。该后续成功答复修订不混入第一条失败返工验收。

| 父任务在修复答复到达时的状态 | 最小正确行为 |
|---|---|
| 仍等待该协助，尚未领取后继步骤 | 以真实新消息身份唤醒至多一次，并让新请求明确看到原失败与新修复答复；不把旧 failure 的唤醒 hash 当新答复。 |
| 因 peer_failure 已 ready，尚未发下一步 | 新步骤可纳入新有效答复，但保留原失败已到达的记录。领取时再核权限/来源和消息版本。 |
| 已在执行独立步骤或下一步模型票 | 已发原快照保持不变；新答复作为待接消息，后续角色轮询/下一步骤再消费，不撤回或重发在途票。 |
| 已按失败形成阶段交件 | 原 work 和当时的失败依据保持不变；新消息送原承办者或负责人作当前阶段的新证据，不伪装成原 work 当时已经看见。 |
| 负责人已经按旧证据汇总或已有待审计划 | 保留旧汇总/计划版本；明确哪些新证据尚未被审阅。是否需要局部复核、修订或重新呈审由负责人判断，不自动改用户已审版本或扩大计算授权。 |
| 父任务已停止、被新请求取代，或课题已由用户结项 | 保存迟到原票及原件，单列未应用/过时；不恢复旧任务、不自动重开已结项课题。 |

单个 `request_id` 不足以区分“已消费失败”和“后来新答复”。实际调度与 wait/wake 若采用消息游标，必须绑定具体 message/receipt 版本；旧 wait_basis 不能为新消息伪造完成证明。若首片只验到父任务未派发后继时接回，其他状态必须明确记未验，不能自动声称轮询、已交件重审和全部并发情况都通过。

### 8.4 施工分工和最低负例

- **域代理：** 新 task family、原作者/producer 定位、安全错误投影和客观进度；动态 assistance 从 `add_assistance` 取原件。有效 work 与失败 attempt 分开；primary/PeerAnswer/工具来源使用已有解析器，不写宽松第二套校验。
- **协助/工作区代理：** 不覆盖的失败/修复消息投影、原 work 的消费依据、新消息来源与当前待办关联；先固定重现父任务已用失败的场景，再最小接线。
- **运输及主代理：** 当前授权和实际原票证明、`repair_task` 正常调用、原票只读恢复、单任务返工 future；一个角色暂挂不能卡住独立任务。前端只公开必要状态、具体任务、拒因规则/有效修订及可继续对话入口，原坏答留本地。
- **正常入口验收：** 仅固定最后供应方，使用真实 task/assistance/tool/ModelAccess/worker；不手填 feedback permit，不让工程人员造合法角色答案来补闭环。

首片负例至少包括：同 role 两 task 不串修订；动态 assistance 作者不被 parent 替代；tool 原点不冒充 base 票；未知不换票；重复历史结果幂等且冲突仍拒；越 scope/intent 冒充观测仍拒；source 或 task 已过时不恢复旧步骤；只改措辞/非法 ID 不算进展；修复后父任务的原失败与原 work 仍可查；父任务在途不重发、已交件不改写。Hold/no_progress 仍不是研究结项，也不替用户批准计算。

本节仅为下一片施工合同与负例清单，未实现、未验收；协调 family 或负责人返工的工程绿单不能替代这些角色本人的正常路径证据。

### 8.5 primary 首片之后的 assistance 实际接口盘点（2026-11-27，只读设计，未施工）

本节补充当前代码事实，不追改 8.1—8.4 的初版施工记录。primary 普通终态现有 `team_primary_repair.base/require_base/receive`、`roles.submit_repair`、`repair_success` 和 summary 有效 work 核对；工具消费非空及 assistance 明确不走此入口。新增域 13 项、两项排除边界以及 failed collect→family 登记间隙的正常服务固定回执已经验证；完整 primary 正常及运输验收由主施工记录汇总。这里仍未实现 assistance 本人返工，不能用上述 primary 证据代替。

**失败何时成为父任务输入。** `dispatch.collect` 在同一写事务内提交辅助任务失败，再调用 `team_consultation.publish_failure`。后者先追加该 request 的 `failure` 原件，再追加父任务 `peer_failure`，其中 `ref=None/reply=None`。`dispatch._state` 将它放入 `peer_replies[request_id]`；若父任务正 `waiting_input` 且 `waiting_peer` 相同，当场变为 ready。下一次普通 `dispatch.dispatch` 的 assignment JSON 带完整当前 `peer_replies`，这是失败正式进入该张模型票输入的时点；仅收到失败与已向模型发送必须分开统计。已派的 request.messages、workspace task.assignment 及后续 work.packet 保留当时输入，不能按后来映射重新解释旧票已见材料。当前没有独立的“已消费 message_id”字段，需从冻结 dispatch/paid wire/work.packet 追证，不能声称已有逐消息消费游标。

**来源 ref 的实际生命周期。** 失败消息不调用 `workspace.add_peer_source`，所以不会产生 `peer:<request_id>`，也不会成为可引用观测来源。首次成功 `_publish_answer` 才在核 PeerAnswer、原 request scope/source_versions 和真实工具 source_scope 后创建该 ref；`add_peer_source` 明确拒绝 ref 已存在。故“失败后首次成功”的 source ref 目前尚未占用，可以保持首次成功的 ref 合同；以后修改一份已经成功的答案必须用新来源身份，不能绕过此守卫。`has_material_basis` 还会沿原 peer answer.refs 追根；纯意图 peer 回信仍不能洗成 data.observed。summary 目前按每个 peer_source 的 source_binding、work_id、request_id 与 consultation 当前 answer 精确交叉核查，修改消息模型时必须同步改这些直接 caller。

**不能直接复用当前发布函数掩盖历史。** `team_consultation.view` 仅看最后一条事件，failure 后若直接追加 answer，旧 failure 会从该 view 隐去；`dispatch.peer_replies` 也是当前映射，不是消息历史。`_publish_answer` 的大部分 scope/真实 work 校验可提取共用，但不能仅把辅助任务改成 returned 后调用它，就宣布父任务正确接回了修复。`roles.submit_peer` 校验旧 manifest/wire，也不能拿新返修回件伪装旧票；应像 primary 的 `submit_repair` 一样，保留原 task/question_version，明确记录新实际 producer、receipt、repair_binding，并继续用 PeerAnswer 而非 DataReply。

建议下一片冻结以下最小接口，全部沿现有 specialist_rounds、dispatch、workspace 日志，不另建调度队列。以下是待实现的合同名称，不是当前可调用 API：

| 接口 | 最小输入、输出与守卫 |
|---|---|
| `team_assistance_repair.base(db, version, task_id, *, project)` / `require_base(..., current=...)` | 定位真实 `add_assistance`、失败 collect、原 dispatch/peer_packet、`request_id/parent_task_id`、原生产票和原 requester scope；输出可信基包。首片只接无工具消费的普通 PeerAnswer。当前发送与只读历史核票分开，不能用 parent 的作者或宽 scope 替代 helper。 |
| `roles.submit_peer_repair(db, task, peer_packet, *, receipt, producer, origin_request_binding)` | 用冻结 PeerAnswer 合同及实际 materials 校验，`ws.submit` 写同一辅助 task 的新 work；receipt/producer 属新修订票，原 question binding 不改。不得使用旧 `sent_messages` 冒充新 wire。 |
| `team_consultation.messages(db, version, request_id)` 与扩展 `view` | 每条原 failure/首次 answer/repair answer 返回独立 message_id（原 journal binding）、kind、来源身份及原事件。当前有效 answer 与历史分开，不以最后一条覆盖已消费失败；所有直接 caller 一次切新合同，不增加 role-only fallback。 |
| `publish_repair_answer(db, version, task_id, *, repair_binding, producer, repair_of_failure)` | 先核新有效 work、原失败 message_id、request/helper/parent 精确身份、原 scope 和来源，再原子写 repair accepted、辅助任务有效结果、首次 peer_source 和新修复消息。保留原 failure，重复同消息幂等、不同 raw/producer 冲突拒绝。可抽取 `_publish_answer` 的共同验证，但不得绕过已存在 ref 的拒绝。 |
| 父任务领取与 wait/wake | assignment 携带本次可见消息及精确游标。已发 request 保持冻结；新消息最多触发一次后继待办。现有 `wait_basis.reply_binding=seal(peer_replies[request_id])` 若被新答案替换会触发“peer reply changed after waiting checkpoint”，不能直接覆盖映射后复用旧 wake；需绑定具体消息身份并保留原 failure 的 basis。 |

建议首条正常入口红例使用原 E/F 材料形状：helper 首次 PeerAnswer 因非法 refs 真实被拒→父任务真实领取含 peer_failure 的后继票并由 Event 暂挂→helper 本人新修订票返回合法 PeerAnswer→新消息与首次 peer source 入账→父任务原在途票不重发，其旧快照仍能追证失败。新答复应作为后继待接消息；必须再验父任务下一步骤实际携带两份消息/新 source 后，才算父任务完成接回。仅看 helper returned 或父任务最终 summary 不足以通过。

如父任务已经交件，当前普通 dispatch 没有自动重新领取已 returned task 的入口；旧 `feedback` 仍不能当作正常自动返修证明。最小实现应先把新消息列为负责人尚未审阅的新证据，保留旧 work 与旧汇总/计划；是否安排局部复核由负责人决定。这部分实际自动派工和已交件重新审阅必须另立正常红例，未接完应明确记未完成。父任务停止、被后继取代、课题已关或授权/版本变化也不能借 helper 修复强行恢复。

源码参考：[协助 view/publish_failure/_publish_answer](../../../../backend/app/research_lab/team_consultation.py)、[dispatch 状态、wait_basis/wake_ready、冻结 assignment](../../../../backend/app/research_lab/team_dispatch.py)、[首次 peer ref 与原 work 来源](../../../../backend/app/research_lab/team_workspace.py)、[PeerAnswer 原 wire 提交及 primary 新 wire 解析](../../../../backend/app/research_lab/team_workspace_roles.py)、[summary 的 source/work/message 核查](../../../../backend/app/research_lab/team_dispatch_summary.py)。已有 [peer wait 固定正常入口](../../../../backend/tests/test_team_peer_wait_api.py) 仅证明现行首次回信/失败唤醒；[primary 排除边界](../../../../backend/tests/test_team_primary_repair.py) 证明 assistance 尚未接入 primary，均不构成上述新修复消息验收。

## 9. 工具最终回件拒收：当前源码盘点与最小后续切片（只读设计，未实施）

本节追加于普通 primary/assistance 返工之后，不回写上节施工时点。当前普通两类已接 `repair_<role>` 与原作者 paid proof；本节只检查工具终答，未运行新模型、计算或测试，不能以已有工具成功交件/普通返修绿单代替新入口验收。

### 9.1 确切断点与现有凭据

| 当前入口 | 实际代码事实 | 最小衔接 |
|---|---|---|
| `research_team_round.tool_loop` | 每个真实 `tool_turn` 返回后调用 `confirm_tool_completion`，得到 `{slot,ticket,wire_hash,tool_turn,source_scope}`。正常成功终答带该 producer 进入 `_receive_project_role`。 | 保留实际最后终答 producer；不得按最初角色票或只看角色名重造作者。 |
| `_receive_role` / `dispatch.collect` | 成功尝试 `collect(reply,producer)`；业务校验失败的 catch 仅写 `collect(error,rejected_reply)`，没有传 producer；`collect` 的错误事件也没有保存 producer。 | 错误原件与确切 producer 一起持久保存，并保持重复同内容幂等、不同 producer 冲突拒绝。仅在 catch 增参而底层不存仍不解决重启间隙。 |
| `_record_role_rejection` / `recover_role_rejections` | 前者遇 producer 非空，或当前 binding 已消费工具源，直接 return；后者从 collect 原件恢复时没有生产票可读。 | 工具终答使用同作者返修登记分支；从持久原 collect 恢复 producer，再核真实 paid 原件，不能工程猜测最后一张票。 |
| `team_primary_repair._origin` / `team_assistance_repair._origin` | 两者均明确拒绝 `consumed_sources(...)` 非空；普通 `_base` 的材料/parser 只有原 task scope。运输 `_role_origin` 同样拒绝非空工具消费。 | 对显式、真实工具终答建立证据扩展的 base；普通无工具路径保持严格合同，不能删除排除守卫后直接套普通 parser。 |
| `tools.completion_packet` / `roles.submit_tool` | 已按确切 turn 构造 primary 原角色或 assistance PeerAnswer 的 parser，材料是冻结原 task 加该 turn 实际消费来源；`ws.submit(...source_scope)` 保留原 workspace task。 | 复用这套 parser 与 ws 来源能力，新增修订 receipt/producer lineage；修订 producer 是新 `repair_<role>`，不能谎称原 `tool_<role>`。 |

工具 journal 与模型账本职责不同。`consumed_history(db,version,task_id,binding,turn)` 从确切 dispatch 定位 `role_local_tools`，核 request/result 成对并返回到指定 turn 的结果；`consumed_sources` 再交叉核 tool_source、值和 workspace 版本。它们证明实际可暴露的受控结果，**不能单独证明某张模型票已经 returned，也不能仅用最后 result 行认定最后 paid 终答**。以 journal 的可核 turn 为候选，仍须 `confirm_tool_completion(root,project,version,chain,original_request,turn,rejected_raw)` 重建实际 wire 并核 ModelAccess。

该只读证明现已使用确切票 `seal(['precompute_team_tool',project,version,role,original_request.binding,turn])`，slot 为 `tool_<role>`；wire 为 `tools.messages(role,original_request,consumed_history,reply_packet=completion_packet)`。`_known_reply` 同时比对真实 input_document、grant.packet_hash、project/chain/purpose/request_key、returned 状态及解析 raw。原普通首个日内请求可能也通过 `tools.messages(role,packet)` 发出，但它的票仍是普通 task_ticket，不能与真正有 history 的 tool_turn 混同。运输未知没有可核 raw，不得编成已知业务拒收。

### 9.2 建议冻结的最小接口（实施前由域/运输/运行时统一）

不新建队列、数据库、配置层或 repair 服务。复用 `primary/assistance` family、`repair_<role>` slot、已有 `record/prepare/receive` 和 Provider `repair_role/known_role_repair`，但原点合同必须显式区分普通与工具终答，不能根据坏 raw 自报判断。

1. **保留三层身份。** 原 task_id/dispatch request.binding 定位同一研究步骤；family 仍可保留当前原 task_ticket 键（该步骤只有一次终态拒收）；另由可信 base 明确保存 `origin_producer`，包含真正 tool ticket/slot/wire_hash/turn/source_scope。新 claim/ticket 属修订，三者不可混用。最终若选择实际 tool ticket 作为 family 键，必须一次同步所有 caller，不保留两套搜索或 fallback；本节建议优先沿现有 task family 减少改面。
2. **base 的最少扩展。** 在现有 `task_id/role/kind/version/project/request_binding/origin_ticket/reply_packet/schema/instruction` 基础上，增加显式 `origin_producer` 和 `source_scope`；`materials/source_versions` 是原冻结材料加该终答实际已见的工具源，`reply_packet` 精确等于上述 `completion_packet`。assistance 仍携带 `request_id/parent_task_id/repair_of_failure`。原 task/question_version 不改，不能往原 request.messages 填入后来来源。
3. **拒因登记。** `_receive_role` 的失败路径、`collect` 错误原件和 `recover_role_rejections` 同步携带实际 producer；初拒 `record(origin=base)` 前核 `confirm_tool_completion` 与 rejected raw 精确相等。无 producer、跨 task/turn、非终态动作或未确认 paid 票不得登记为工具终答返修。坏 raw/任意异常原文仅留本地；安全错误和 allowed_refs 来自可信扩展 base。
4. **新发送与原票恢复分开。** 新 claim 已持久、课题开放、同题当前 review/授权、来源 current 才可 fresh send；运输 unknown 保持原 claim/ticket，known 只读核原实际 wire。成功后可在同题当前授权范围内复核该冻结历史，不要求原 task 仍 failed；不新增封存/过期版本访问入口。
5. **新 work 的来源与生产票分别保存。** 解析复用原工具终答 `reply_packet`，primary 继续原 read_role_result/project_result 和观测根校验，assistance 继续 PeerAnswer；`ws.submit` 显式保存原已见 `source_scope`。新 work.producer 仅为实际修订票三字段；原工具 producer 留在 base/lineage，不能把 tool_turn 塞进新 producer 冒充工具又调用一次。保留原 request_binding/origin_request_binding、repair_binding、原 question_version。负责人摘要既核新 repair paid 票，也核原工具来源/current；依赖任务只继承该确切有效 work 实际引用的合法来源及递归闭包。
6. **原子应用。** 新有效 work、family accepted、dispatch 有效提交及 assistance 新修复消息同事务；再次 rejected/Hold/no_progress 复用已有本人回路。父任务旧 failure、旧在途 snapshot、旧 work 不覆盖；不因 helper 修正重发父任务或把来源扩展当正式计算授权。

第一切片只补**工具终态解析被拒后的本人终态补正**，不借此开放返修中任意工具、动作修订或新材料。若角色判断需要新工具/新证据，保留明确未支持的边界交后续实际入口施工；这不是角色研究方法的永久菜单上限。工程只搭通回路，不能替角色改 refs、选方法或补合法答案。

### 9.3 新正常红例与必须保留的断言

先走正常 lifespan/POST、真实 Provider/ModelAccess 和受控工具，仅固定末端供应方：primary data 真工具续答给错误 refs → 原 tool paid 票成功而 collect 真拒收 → 原作者新 repair 票 → 合法终态被同一工具扩展 parser 接收 → 依赖 method 的真实请求读到准确 work/source/version → 负责人 summary 可核原工具来源与修订 paid 票。assistance 另立 PeerAnswer 入口，保留原 failure/new repair message，不能以 primary 通过替代。

最低新增断言：

- 原 role、全部成功 tool turns 和独立成功任务不重发；错误原 raw、实际原 tool producer、拒因、修订票都持久。collect 已落但 family 未登记的工程中断，重启只读原票补齐登记，不能重新执行工具或问模型原票。
- 相同 role 两任务、同一原请求多 turn、同 goal/同 raw，仍不能混用 task/binding/turn/ticket/wire；完整坏原答与 ModelAccess returned 内容必须相同。日内初次普通票不能冒充 tool 票。
- 工具 request/result 成对、tool_source 值/版本/原点及真实 current 复验均保留；不能放开全局 tool refs。scope 缺项、换来源/版本、伪 tool_source、别任务来源、错误 parser/question binding 或 tool intent 冒充观察都零发送/零成功提交。
- 保存/重复收件幂等比较必须涵盖 producer 与 source_scope；同票不同 raw、turn、scope、wire 或 accepted 状态冲突拒绝。工作区 source_scope 与原终答可核已见 scope 精确一致，不用当前所有 notebook 来源代替。
- paid returned→intake 前固定中断可只读接回一次；真正 unknown 不换票、不再跑同工具，独立任务/课题继续。metering 未返回记未知，不据此拒有效回件。
- summary/依赖真实用到新 work 的准确 repair lineage 与 scope；旧 bad raw 不外发。纯题意/负责人理解/预览不因工具或 peer 中转成为观测，正式计算和结项权限不扩大。

源码依据：[正常工具循环与拒收登记](../../../../backend/app/api/research_team_round.py)、[工具 history/source/parser](../../../../backend/app/api/research_team_tools.py)、[真实工具 paid 证明与返修运输](../../../../backend/app/api/research_role_transport.py)、[collect](../../../../backend/app/research_lab/team_dispatch.py)、[原工具提交与普通修订解析](../../../../backend/app/research_lab/team_workspace_roles.py)、[workspace source_scope](../../../../backend/app/research_lab/team_workspace.py)、[primary 排除守卫](../../../../backend/app/research_lab/team_primary_repair.py)、[assistance 排除守卫](../../../../backend/app/research_lab/team_assistance_repair.py)。本节仅源码盘点和接口建议，工具终答返修的正常红/绿均尚未取得；现有成功项不重跑。

## 10. 控制动作被拒后回原 actor（只读盘点，实施以新正常红例为准）

本节以工具终答运输已接线后的当前代码为准，保留 §9 的开工时点记录。尚未取得 task_progress、ask_role、coordination_request 本人修订的正常服务红/绿；不能把普通终答/工具终答返工算作控制动作返工。本文没有修改生产或代角色生成动作。

### 10.1 原 packet 已授予什么，当前拒因停在哪

`specialist_pilot.progress_schema` 将原终态 schema 包成 `oneOf`：原终态、独立 `{task_progress:...}`、独立 `{ask_role:...}`、独立 `{coordination_request:...}`。data/method、其他专员的 `specialist_advice` 和所有 assistance 的 `peer_packet` 均复用它。动作封装要求 additionalProperties=false；多动作混写、动作旁附多余字段应按实际合同报错，不能只因含某 key 就当已通过动作。

- progress.evidence_refs 与 ask.refs、coordination.refs 均来自当前可见 refs；AskRole.role 来自现有职责。ask.continuation 仅允许 `next_action=continue/wait_for=null`。progress.wait 可用当前 due 或己方既有 peer request；schema 不能替代 request 归属、消息游标和 wake 真实性核查。
- coordination.related_task_ids 当前由运行时核是否为真实既有任务；不能让非法原值通过安全拒因回显，也不能由开发者替 actor 选合法目标。负责人决定仍走既有 coordination slot，不是 actor 的协调请求本身。
- 工具续答的实际 wire 继续使用 `completion_packet`，所以动作可见 refs 包括该确切 turn 实际已见的安全工具结果。最初普通 role 出件与 `tool_<role>` 出件的 paid 票和来源按 §9 分开。

当前 `_receive_role` 已在三个动作失败分支的 `collect(error,rejected_reply,producer)` 保存实际 `rejected_producer`；此前工具终答切片补的持久原点可复用。但 `_record_role_rejection` 遇独立控制动作直接 return，两个普通返修域 `_origin` 也明确拒控制动作。即便强行建普通 primary/assistance family，其 schema 和 accepted 分支仍只解析终态，不能正确应用动作。原动作 paid 票成功后，业务拒收只会把任务置 failed，尚无原 actor 正常接回路径。

### 10.2 最小切片：先 progress，再 ask 与 coordination 原点

建议先新增一个**明确动作语义的返修合同**，复用 team_rejection 的 claim/ticket/journal 和 Provider 的同作者运输，不建第二队列；stage 最终名称由施工冻结（建议 `task_action`）。不把动作塞进终态 primary/assistance accepted 校验。family 仍按 version + 原 task_ticket 定位该具体失败步骤，可信 origin 同时含 `task_id/role/kind/原 request_binding/原完整 reply_packet/实际 origin_producer/source_scope`；动作类型从本地被拒原件和原合同核定，不采信模型自报权限。

第一条只接真实 progress 拒收→同 actor 新 paid 修订→合法 checkpoint→角色下一步真实读到自己的进度。修订输出先用**原 packet 中的 progress 分支**加 Hold，保留原 refs、due/peer 语义；不人为增加调用/尝试硬上限。待原点证据和状态应用跑通，再扩 ask/coordination 动作分支。此顺序是施工切片，不把动作或研究方法变成永久菜单；角色改变下一步动作、终态交件或继续取工具须由对应已接合同及真实正常红例证明，不能用宽松 union 接住后无条件 accepted。

建议最少接口及责任：

| 接点 | 必须保存/核对 |
|---|---|
| `action_repair.base/require_base`（名称待冻结） | 读确切失败 collect 和原 dispatch；核实际 ordinary/tool origin paid raw、原 packet full schema 与材料/版本、原动作类型、己方 peer request/message 身份及工具 source_scope。返回当前可信修订输入；不外发坏 raw/异常原文。缺实际原票不能造业务返修。 |
| `safe_action_errors` | 使用固定规则/合法字段路径；allowed_refs、己方可等待 request_id、既有相关任务身份来自可信快照。未知 key 映射安全通用位置，不回显非法 refs、ID、路径或任意异常。无进展签名沿客观合同错误/真实相关事实，不能只因 summary/approach/requirement 换词而无限造 claim。研究价值由 actor/负责人判断，不用程序宣称理解一切语义。 |
| `action_repair.receive` | 新 producer 为实际 repair 票三字段，原 producer 在 origin 保留；同事务核 paid claim、应用对应动作、记录 accepted 及 action_receipt。进度/请求不是 work，不造伪 work_id 或“阶段交件完成”。再次 rejected/Hold/no_progress 仍本人接回或交负责人处置。 |
| 动作应用入口 | 原失败 collect 保留；需一个确切、可重放的 `action_repair_apply` 过渡证明原 failed 步骤由哪个新 claim 恢复到原动作入口所需状态。与 checkpoint/ask/case 创建及 family accepted 同事务；不能直接改 jobs dict、删除失败、借普通 `recover_once` 标成原票又发一次。 |
| `action_receipt` 与应用回执 | 动作原件携带 `task_id/origin_request_binding/repair_binding/producer/action_kind`；写成实际 checkpoint、ask journal 或 coordination request 原件后，由同事务中的 family accepted/application 记录其 `applied_binding`。不能将本行自己的 hash 写入本行正文形成循环 hash。不能用原 dispatch binding 同时冒充新修订 paid wire；重复原 claim 只重读同一动作结果。 |

`checkpoint`、`consultation.submit`、`coordination.submit` 当前都要求原 task 为 dispatched（ask 还允许 continuation 产生的 ready 事件重放）；失败后直接把新 reply 塞进去会被合法状态守卫拒绝。应提取/复用它们的同一套 scope、去重、状态和写入校验，由受控 action-repair 事务允许**有真实 accepted claim 凭据的原 failed 步骤**进入，不能在原公共 API 增一个无证明的 `allow_failed=True`。新阶段到 ready/waiting/awaiting_coordination 后，不再按原失败任务重新领取 ordinary 模型票。

### 10.3 新 paid 动作怎样证明原点而不冒充旧票

第一层核原坏动作的实际 ordinary 或 tool paid 原票，仅本地对照 rejected raw；第二层核新修订 claim 的 ModelAccess paid raw，必须精确等于将被应用的 `{task_progress|ask_role|coordination_request:...}`；第三层核动作 journal 和 scope/状态的应用。三层身份全部保留，不能把“新 claim 绑定原 request”误解成“新 raw 来自原 request 的票”。

**progress。** 原 workspace task/question_version 与 request_binding 继续定位原任务快照；workspace progress 和 dispatch checkpoint 同时保存新的 action_receipt/repair_binding/producer/source_scope。`team_dispatch_summary._packet` 当前严格要求 progress 与 checkpoint 一对一、原 request/source_versions/previous_progress 精确、source_scope 等于该原请求的实际工具消费；必须同步核两边 action_receipt 一致，并只读证明新 repair paid raw 中 task_progress 精确等于该进度。不能把修订后的正文写入旧 messages，或仅改 summary 白名单让不配对进度混过。wait_basis 仍取原已发快照当时已见 message_id；之后新回信通过真实 wake_receipt 一次唤醒，技术 unknown 不醒。

**ask。** 当前 `consultation.submit` 以原 parent dispatch binding + ask 内容算 request_id，完整继承 `origin_scope`，只保存 `origin_tool_turn`；`verify_peer_origin` 后续只接受原普通 paid reply==ask，或原 tool paid reply==ask。修订 ask 与坏原票不同，故仅允许 submit 成功还不够，下一张 helper 的正式发送会在 verifier 合法拒绝。ask 原件须新增实际 `action_receipt`：原 parent task/binding 保留调度身份，新 repair claim/ticket/wire 证明实际 ask 作者，scope 由该 action base 的冻结材料重建（普通或确切工具来源），不按后来全 notebook 放宽。`verify_peer_origin` 增加**显式 repaired-origin 分支**核 accepted claim、原坏动作 lineage、新 paid raw 精确 ask、applied ask 绑定，再做原来的完整材料/current/共同可见范围复验。没有 repair 身份的普通/tool 分支保持原验证；不允许“旧原票不匹配就试新票”的 fallback。

ask 的语义去重仍按真实 role/question/decision_use/实际引用材料内容，不能靠 repair claim 哈希重置无进展。continuation 的 checkpoint 必须与 ask 同事务并共享实际 paid action proof；不是又一份独立模型答复。helper kind 可再求助时逐层验证真实父来源，不能把 parent 的 author/ticket 当 helper 的 author/ticket。

**coordination_request。** 当前 `coordination.submit` 保存原 task binding/材料/版本/origin_tool_turn；`_verify_coordination_origin` 后续只接受原普通或工具 paid 原答。修订请求同样需在 request 原件保留 action_receipt，新 case 绑定合法修订请求及其实际作者，而原 dispatch binding 仍为 requester 步骤。verifier 按显式 repair receipt 查新 paid 原件和 accepted/apply journal，再核原 scope/current；负责人新的 coordination claim 继承既有本题 seed 和必要角色意见，不能拿 actor 的 repair 票冒充负责人 coordination 票。协调决定的独立修订 family 与请求动作返修 family 分开。

`verify_role_repair_completion` 当前只证明 accepted **终态 work**；动作没有 work，不应硬套。可提取其 exact saved-claim + producer paid ancestry/current-source 证明供一个 `verify_action_completion` 只读入口复用，但不要新建松散“任意摘要获准”的运输层。该 verifier 不能在验证 helper/coord 来源时反向调用完整 prepare/provider 导致递归；应从持久 action claim/应用原件读取并只核必要原点。

### 10.4 递进验收与不应降低的负例

首条 progress 正常红例仅固定供应方：同一 actor 的真实 paid action 含越界 evidence_ref 或非法 wait → 持久失败及实际 origin producer → 本人新 claim/新 paid action → checkpoint 与 workspace progress 原子保存 → 正常 worker 领下一步，实际 wire 含刚存的进度 → 最后按角色合同交件及 summary。独立任务同时可完成。未知/无实质进展/等待不当作完成正向研究闭环。

随后分别补：修订 ask 创建 helper，helper **真实 Provider** 成功发送并回信，父真实后继收到；修订 coordination_request 创建 case，负责人 **真实 Provider** 成功发送决定并应用，requester 后继继续。只看 submit 返回 ID 或本地 state 不能算原点验收。

必须新增反例：

1. 错 actor、同 role 两 task、错原 binding、错原工具 turn、错 repair stage/票、伪 accepted/apply binding、仅本地伪 raw，均不得发送/应用；坏原件原票成功后不重问。
2. 同 claim 重复收到同 raw/producer/action_scope/apply 身份至多执行一次；不同正文、来源、producer、action 类型或 applied binding 冲突拒绝。claim accepted、checkpoint/ask/case 写入中任一处固定中断无半成功；paid returned→intake 前重启只读原票恢复。
3. 原/新修订票真实 unknown 均保持 claimed，不能换票、换账号或重新执行同工具；已知业务 rejected 才有后继修订，无费用回执不挡有效 returned。
4. progress.wait(peer) 只可等己方既有 request；消息当时未见/已见、后来 repair_answer、明确 peer unknown、peer_failure 与技术 unknown 继续按具体 message/wake 凭据区分，重复 tick 不多发。
5. ask refs 看似很窄但自由 question/decision_use 可基于全部原可见资料，helper 完整 scope 不能只按返回 refs 缩小。新 helper 与 coordination 请求不得从全 notebook、兄弟 task、未准原材料或本机路径继承；tool/peer 根、值及版本 current 复验不放松。
6. task 已停止、已有后继在途/交件、课题关闭、review/授权/来源变化，迟到原件保留但不恢复旧步骤；同题有效历史的 known 与 fresh-send/可应用守卫分开，不新增封存外发入口。
7. progress 不是 work、ask 不是负责人派发正式计算、coordination_request 不是负责人决定；三者均不产生用户授权、正式执行或结项。actor 可自行修订和协作，跨分支冲突/无进展仍交负责人，无逐动作用户审批。
8. 多动作/额外字段/坏 Hold 按确切 schema 拒收并可回原作者，不靠含 key 的启发式吞掉。固定错误码不回显任意非法原值/旧坏 raw；纯意图、预览、peer/tool 转述不洗成观测。

以上仅待施工接口建议，未设新全局 quota，未给任何角色新增原始资料或任意代码执行权限。源码参考：[完整角色/动作 schema](../../../../backend/app/research_lab/specialist_pilot.py)、[其他专员 schema](../../../../backend/app/research_lab/specialist_advice.py)、[正常动作收件与主动排除](../../../../backend/app/api/research_team_round.py)、[checkpoint/重放/wake](../../../../backend/app/research_lab/team_dispatch.py)、[ask 来源与语义去重](../../../../backend/app/research_lab/team_consultation.py)、[协调请求原件](../../../../backend/app/research_lab/team_coordination.py)、[peer/coord paid 原点验证](../../../../backend/app/api/research_role_transport.py)、[summary 进度配对](../../../../backend/app/research_lab/team_dispatch_summary.py)。
