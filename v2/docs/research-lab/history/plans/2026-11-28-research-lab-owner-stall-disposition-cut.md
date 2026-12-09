# 负责人停滞后的同任务处置｜候选

2026-11-28。承接主SOP第四包、施工历史§55.111及peer owner已验能力。**正常新事实吞掉红已取，§7为三方复核后冻结合同，尚未实现。** 目标是补负责人对停滞的持续处置，不让案例缺材料成为平台施工停止理由。

## 1. 已核实际断点

owner._runnable只对ready/claimed/rejected及已有waiting条件领取，不收no_progress。_work_resume_candidate对lead/peer明确None，coord仅新增相关returned work，summary仅实际returned-work差集。worker将NP统一写waiting/owner_work_rejected；重复POST返同job，不能生成新研究办法。新helper消息虽可真实入owner journal，也不能普遍唤醒NP。以上为当前caller审核，未新增复现。

specialist已有不同路径：stalled.Source只primary/assistance/task_action，须真实业务task rejection family，可交负责人stop/replace；其负责人本身仍一次性review_stalled，不是持续owner。不能把owner NP伪装primary塞进该Source，尤其lead preparing尚无primary图。

A已只读核§55.81实际原NP票0190754e…/result871cb9c7…，raw/wire逐值同，安全拒因仅unchanged_owner_step，scope为_question/dataset。这说明技术上的客观重复，**不证明研究方法穷尽，也不要求先新增观测才有权交负责人思考。** 原冻结票/授权不改，不能因新施工重问旧成功票。

## 2. 选择比较与建议施工顺序

| 方案 | 判断 |
|---|---|
| NP无条件改ready | 拒绝：把停滞变成盲目重发。 |
| 只逐stage增加某种helper排列恢复 | 可补局部新事实，却不解决无新材料时如何裁决不同办法。不是本片终点。 |
| 新造上级负责人/反思stage/第二队列 | 拒绝：同一负责人问题不应递归制造上级、兄弟或平行调度器。 |
| 同一owner episode登记真实NP处置事项，沿现领取/模型/协作通道办理 | 推荐待复核：保业务身份，明确新调用目的和来源，负责人自行选择办法、求助或有据暂停。 |

root建议先补现有owner的NP处置，再把现specialist stalled审阅现代化为持续owner并复用该机制；否则只是增加一种也可能停死的owner。B原建议先现代化stalled再紧接owner NP，C建议NP先行；本候选选择不额外创造阶段的同任务路径，需三方复核具体可行性后冻结，不以目前已实现的内容缩小目标。

## 3. 候选机制边界

在现owner journal记录单一、可追溯的停滞事项，源为本owner实际known NP，而非用户或工程师手填原因：

```text
{kind:'owner_stall', owner_work_id, step_binding, result_binding}
```

已实现的owner_no_progress/work_resume_context要求真实新work，保持原合同；无新观测的处置来源另标，不伪造works。known六字段及_owner_known_step_paid独立核原票，继承原步骤完整三键scope、原题/版本/真实业务需求/已有最低交付、已accepted进度中的尝试/未决/办法/用途与实际协助。原raw只本地核，对模型只提供安全拒因与必要已审角色意见。

处置继续用**原owner、原stage origin、现四槽及单一claim**。新上下文明确“为何此前无进展、现在需决定怎样处理”；不是重发原业务请求，也不是仅换binding。无新数据时仍可反思不同办法、直接求助、核工具或做权限内样例。研究价值由角色判断；平台只查真实来源、版本、权限与重复，不替角色选方法。

同一NP来源的通知幂等，已有claimed/unknown先核原票，不换case/号重发。处置内可多轮progress/Ask/合法原阶段业务；不设调用/轮次/token/费用数字上限。若处置本身又客观无变化，不自动造新的上级处置事项；原事项保留，实际新回信/工作/原已声明接回条件仍应有同事项回流路径。如何区分“真实新办法”与仅文字变化须由角色记录依据，不能工程把reason换词当进展。

优先保留已有coord/summary真实新work接回；它们已过的路径不重。新增同任务停滞上下文也应能接晚到helper，无需另编一套lead/peer专用恢复。原business finalizer继续独立审，停滞处置不自动授权计算、改原题、改已提交工作或结项。

## 4. 必须补齐的真实停止与用户关口

只给progress/Ask/原business可能仍不足：lead发布前没有合法原业务退出表达，不能造primary才能交停止意见。候选是在有真实stall上下文时允许明确的停滞处置输出：暂停/退出建议，或确需用户决定的具体意图/材料/权限问题；字段和事件尚待冻结。正常步骤不自动扩大输出，最终研究计算仍是具体计划→负责人核对→用户批准并明确启动。

暂停/退出应交付已知、缺口、真实尝试、重开条件；不得把unchanged_owner_step解释为研究方法已穷尽，不把技术协议失败包装为研究结论。已有ResearchExitBrief要求实际data work和方法复核，发布前不能伪造reviewed_data_work来套它。应采用能表达真实owner步骤/拒因的来源，必要时原minimum_delivery未知就明确未形成，不把原话冒作最低交付。

界面能看到原NP、当前处置/尝试与依据，原始记录不覆写。暂停不关闭项目，退出建议不锁版；用户决定结项后才生成最终报告。常规派工、格式修正和内部求助不冒充用户关口；一支暂停不能停独立就绪工作。

## 5. 下一新增验收与待冻结问题

先沿当前正常入口取最小真实现象：lead合法Ask(observer)+continue，helper受Event保持在途；后续合法同progress一次accepted、再一次客观重复形成实际NP。先核无变化不重问，后放实际helper回信；现journal虽收新消息，owner仍不可领取。无需坏字段/伪work/新研究题，仍仅原六案工程形状。该路径验证当前新事实被吞；更强通过必须包括**没有新观测时负责人也能形成具体处置**，不能只把helper放行测试当目标完成。

处置强链待合同冻结后覆盖：真实NP→负责人正常领取明确停滞上下文→本人不同办法/直接协助→实际应用原阶段业务，或有据暂停/退出预览；原NP/票不变，unknown原票、不因重复通知多发、独立工作继续。模型回复固定仅算工程证据，不能算自然自主解阻。已成功旧NP原场仅只读查来源；若其原授权过期，不改TTL或旧scope，正常新夹具用自身明确工程授权，不把新字段投进旧票。

冻结前须明确：

1. 停滞事项与原owner claim的状态机，原stage历史包重建不能被未来事件改变。
2. 新处置上下文/typed输入原点及完整scope/paid proof；与原work_resume_context分开，不能塞假新work。
3. 处置自身NP不递归造事项，同时真实新事件如何继续同事项；不能隐藏数值轮数上限。
4. 发布前暂停/退出/关键问题的实际输出与前端来源，不造primary，不改原minimum_delivery，不自动结项。
5. 与现stalled持续owner适配的复用及施工顺序；先最小端到端，不拆掉现已验可运行路径。

三工程代理先只读复核该候选；此处不向用户请求常规工程确认，不调用研究模型，不代表已开始新研究行动。

## 6. 实际正常红与第二轮审核

C新增正常入口probe session12031 exit1/17.05秒：合法Ask+continue、Progress、重复同Progress形成accepted/accepted/NP；三owner票returned，原helper在途、primary/summary皆空。真实observer返回后四票全returned/unknown0，message7a806c74…确实入原owner journal，但claim仍三，owner仍NP、job waiting/owner_work_rejected。原问/材料未变，没有坏字段、假work或未来处置回件。场_tmp/sop-owner-stall/red/test_real_helper_reply_reaches0/owner-stall-observation.json，owner3f5b1a02…/NP2fd1eda6…。这只证新事实被吞；无新观测的主动裁决仍须强通过，不能以晚helper恢复替代。

三方确认本机制可沿原owner实现；replay的NP后claim和_input_parts也必须增加真实stall分支，不能只改pending。case根锚与每步立即前known结果分开，处置再NP不按新result创建上级case。接受NP先行，再现代化stalled。

basis分基准：实际accepted且application已落的Progress/Ask提案按上次stall_read差集，身份和typed内容指纹都核；方法B在上次反思后真实留记录、业务试B再NP，可同case继续思考C，不要求newwork，不新增submission API。被拒raw里的办法不自动算合法提案。消息/相关实际work按最近实际known步骤的packet（含NP/rejected输入）差集；claimed/unknown先原票，不能视为已读或再开一票。metadata/head/case计数变化不作新basis；文本变化仅是角色新声明，不能由工程宣称已证明研究新意。

暂停只消费**实际producing packet已经读过的basis**，不能按应用时最新journal追平：在组包后、应用前到达的真实helper/work必须保留未读。旧C提案确已入pause input才消费，避免刚暂停被自己旧提案唤醒。没有角色提案、只有同坏业务重复时保持同事项无进展，不伪造新方法/上级。

## 7. 首片接口与单写冻结

以下为root吸收三方审核后的工程合同；当前新生产未实现，原正常红保留。复用同一owner工作身份、同一时刻一张在途step、现四槽和owner_work producer；新处置每一步仍是新packet/新票，绝不复用已paid NP票。不存在LLM轮数/调用/token/费用配额。

### 7.1 事实与状态

新增具体team_owner_stall模块，事件仍在原team-owner-work subject中：

```text
stall_open: {op,case_id,source:{owner_work_id,step_binding,result_binding}}
stall_read: {op,case_id,read_from:{step_binding,result_binding,status,safe_errors},basis,basis_binding}
stall_disposition: {op,case_id,step_binding,owner_result_binding,value,consumed_basis}
```

case_id固定seal([version,owner_work_id,最初NP result_binding])；source不随后续NP改锚，parent_step_binding始终是本步立即前实际known结果。read事件不能包含尚未生成的本次packet.binding，避免自引用；open/read/claim在原prepare写事务原子落。重复prepare/通知复用已有事实/原claimed票，unknown不产生兄弟case。

中央owner state增stall事实子对象；pure replay hook仅处理三种真实事件，不查DB、不调用owner.replay/getters递归。原claim/result/application仍中央负责。原阶段business实际完成后case自然视为resolved；暂停为owner.state=paused，episode仍存在，不能completed或新建summary episode绕开。

首次实际NP且无已有真实work恢复，登记尚未办理处置事项可正常领取；之后处置自身NP只有同case实际新basis才领取。case办理期间正常progress/Ask/合法业务多轮不限，不把首次登记机会变成“仅能反思一轮”。保原coord/summary真实newwork接回优先；新case fallback不伪造works。

### 7.2 具体接口

```text
stall.replay_event(state,row) -> None  # 纯partial-state折叠，只变stall子对象
stall.candidate(db,version,state) -> None | {case_id,source,basis,read_from}
stall.prepare_context(db,version,state) -> None | stall_context
stall.require_stall(db,version,owner_id,case_id,before_step=None) -> 实际source/reads/disposition
stall.context_for_step(db,version,owner_id,before_step=None) -> None | 实际context
stall.require_context(db,version,packet) -> 实际context
stall.parse_disposition(packet,raw) -> typed value
stall.disposition_schema(context,materials) -> wrapper schema及其definitions
stall.apply_disposition(db,version,owner_receipt) -> 实际disposition行hash
stall.require_application_target(db,version,receipt,binding) -> 实际行
stall.require_disposition(db,version,owner_id,step_binding) -> {row,receipt,scope}
```

require/application私核沿当前scope_memo模式共享同次已证历史，公开顶层fresh；current准入不缓存，不重引重复DAG。历史context严格按该step前journal重建，不能用后来case状态/回信改变旧packet意义。case事实与scope可独立核，actual paid由A在发送前/证明时核root NP及read_from known6；原坏raw只本地对照。

stall_context固定：case_id/source/read_binding/read_from/basis/basis_binding；可附typed已有尝试、当前可等待的实际本人请求ID、既有处置值，均须来自该prefix原件，不接caller blob。read_from是本次stall_read时实际known结果，不替代packet即时parent；普通ready续步沿该read_context，仍独立核立即前parent。

输入另有明确owner_stall原点，含case/read绑定与固定NP三指针；完整scope继承原NP、read_from及实际proposal/消息/相关work，来源值版本不窄洗。不能复用要求newworks的owner_no_progress。replay/prepare/_input_parts/私核/transport一起接，不能只让pending给空壳候选。

### 7.3 typed暂停与真实前端预览

只在实际stall_context存在时开放新root动作stall_disposition：action=pause或exit_brief，reason、known[{text,refs}]、gaps[]、attempted_steps[实际known step绑定]、reopen_when、可选原TaskDueWait/TaskPeerWait，以及可选user_need{kind:intent/material/permission,question,decision_use}。类名使用Owner前缀避免与原business schema definitions冲突。

minimum_delivery由实际stage/已发布firstreply取；lead尚未形成时None，模型不填也不造primary。known.refs只引用实际完整input，attempts必须同owner实际known原件，不把提议当已执行研究计算。waiting request ID实际提供，不要求模型猜hash；只能等本人已有请求。user_need非空才表示具体用户关口，不因缺数据或没有executor自动造提问；答复后跨版本/权限接回本片明确未验，不自动沿旧票fresh继续。

动作先有真实owner accepted result，再写disposition行，owner application={kind:stall_disposition,binding:该行hash}，同事务落齐；事件不嵌含application的完整receipt。内部target核后再写owner app，公开getter严格核齐。应用后paused、不出primary或伪summary、不关闭项目、不批准/启动计算。公开预览含原NP来源、真实尝试/理由/缺口/重开条件，退出仅建议；保普通对话，只有用户决定结项才锁版。本人direct工具本片未接，可Ask具备工具能力职责，不靠文案声称执行。

pause只消费该实际packet已读basis，晚到未读事实可按既定条件同case接回；原退出建议保历史。pause无新basis时不因自己旧proposal/新head立刻再调用。处置自NP不递归造case，原事项保未完成和已知技术拒因，不据此声称方法穷尽或完整通过。

### 7.4 分工与验收

B单写team_owner_stall.py与新增domain tests，root单写owner中央状态机/runtime/public/UI/文档，A单写transport及新paid/source/unknown权限节点，C单写正常入口及后续真实DTO组件验收。B先给可导入hook/接口；root同步中央claim/root动作，不并写owner文件。旧成功七域/五memo/六运输/十二票与UI不重，原NP/封存/授权不改。

第一强链必须在原helper仍在途、没有新观测时，负责人就领取真实停滞上下文；由固定角色选择新办法B，尝试后再次客观NP仍同case可基于B思考C，不靠新增观测或制造新上级；形成实际暂停/退出预览，phase preparing/primary空/summary空/项目open/批准启动零。再让实际helper到达，验证同事项按已读差集接回，原NP/票/暂停原件保持。之后可以由负责人真实发布原阶段任务并正常交回，不由工程造primary满足停止格式。

另验必要来源/防重/未知原票/只改head不唤醒/pause在途晚到不吞/历史context/范围/已知提案身份等增量，不扩排列矩阵、不把固定回放计自然自主。若真实现象与审核不同，先保现场按同判据查明，不降要求。新正式计算或最终结项仍到实际用户关口才集中提出。

### 7.5 冻结补充：基准、纯钩子与增量边界

proposal receipt包含实际step/result/output_kind/application_binding/content_fingerprint；value从实际accepted receipt重建，fingerprint按typed内容而不是新ID。Progress含具体approach/decision_use/未决及尝试说明，Ask含真实role/question/refs/用途及continuation。appNone、被拒raw、unknown不作提案。只表述变化不是已证研究新意；允许负责人按真实声明与用途继续，程序不代作研究价值裁定。

首个case没有已消费事项，故可给具体停滞处置；此后proposal按最近stall_read消费差集，message/相关work按最近实际known packet（含NP/rejected input），due按原已声明等待及真实一次到期凭据。不得把观察时间反复更新当新basis。相关work限定原stage业务需求/本人协助实际可见集合，不为产生新basis扫描混入其它权限分支或local-only补料。candidate纯读，不能为组包去summary.capture发新issued事实。

暂停应用消费其**producing packet已读**集合，模型在途后新到未读消息/工作不消费。若未另给可机器判定的wait_for，后续实际新basis也只触发负责人复核重开条件，不代他批准原业务；user_need答复的跨版本授权另验，不能把普通回答当计算/外发批准。

中央replay初始化stall=None；只对三种stall事件调用B纯hook，其余仍原claim/result/app。该子对象保存事实(source/reads/dispositions)，case是否resolved/paused由实际中央owner状态及应用推导，不另造可漂移控制状态。原business完成即resolved；stall_disposition实际app后paused。pause/application两步同事务，不把未应用预览算已暂停。

新增私核_context_for_step/_require_context可沿现scope_memo/visiting；source/root NP和read_from只回核严格前序known步骤，不在校当前context时再次调用当前require_step造成自循环。context或read事件不能含本次未来step hash。后续normal ready步骤使用已有read_context，但即时parent仍独立指当前前序result；历史回放按before_step前prefix，不用当前末尾的pause或helper覆盖旧wire。

source case记录在原owner，不改stage origin/ownerid，既有Claim未知优先。root新claim对前NP可由真work_resume_context或已核stall_context承接，不能只放宽成任意NP可领。owner原工作协议字段在无stall事件前不变，封存旧包与历史paid wire原样核，不迁写已有claim。新增暂停schema只在真实context中拼入，使用Owner前缀definitions，正常业务schema不扩权。

所有构造/查询临时文件在根_tmp；B域、root中央/runtime/UI、A运输、C正常各单写。实现期间保持模块可导入，接口未齐不跑正常强链；先真实新增域/运输接点，再同一失败normal强通过，成功项不重。

实现补充ABI：B导出safe_errors(packet,raw,error)及signature(packet,value,errors)，用于新stall_disposition的本人补正/客观重复识别；不会回传坏raw。disposition_schema返回单一wrapper对象schema（含其$defs），root仅在实际context中将此alternative拼入原stage的oneOf，正常schema原样。parse_disposition接完整root wrapper、返回内层规范值。wait_for复用TaskDueWait/TaskPeerWait，实际已有request ID在context给出；known.refs与attempted_steps的enum据该packet实际材料及known步骤生成。

root中央只对三种stall事件调用pure replay_event；B不在其内改中央state或做DB读。中央application按实际output_kind判断paused/completed，B公开case视图依据该实际状态推导，不能把曾有pause行就永远当当前pause。公开require_disposition须核实际owner application绑定该行；内部target入口只核明确applying、不能提供通用skip-validation旗标。

无stall事件的旧frame不增加空字段；新增context仅实际事件驱动，历史按step前prefix复原，不修改既有packet/schema/producer。新私核沿scope_memo/visiting，若需对当前尚未落claim的组包核scope，只回核严格前序root NP/read_from/proposal，不能反调当前require_step形成自循环。
