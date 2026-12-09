# 汇总阶段负责人持续工作：接点审核与候选切片

2026-11-27 起草，2026-11-28 复核。**§5首汇总切片已按范围合验，详情见历史 §55.96–98；其它阶段及真实自主全链未完成。** 承接[六包 SOP](2026-11-27-research-lab-collaboration-sop.md)、[owner-stage ADR](2026-11-27-research-lab-owner-stage-work-cut.md)及施工历史 §55.93–94。这是平台能力施工，不替研究负责人选择数据、方法或下一项研究行动。

## 1. 已确认断点

- `research_team_round.summarize` 首次只调用 `provider.summary(base_request)`，期望 `Summary`；负责人主动 progress/ask 尚不是合法动作。
- `team_owner_work` 的实际类型和业务适配目前只有 lead 与 coordination；不能把 summary 送入默认 coordination 分支。
- `_with_summary` 在 summary 修订 Hold/no_progress 后将 can_summarize 设 false；worker 记录 waiting。现有补正成功不证明汇总阶段可以主动求助或持续设计。
- `team_dispatch_summary._packet/status` 的普通汇总入口要求 awaiting_summary；真实 helper 在途会改变任务状态。直接重用普通 preview 构造 owner 后继包可能失败。
- preview.binding 包含当前任务/笔记/协助证据。owner 求助及真实回信会改变它，不能每次把最新 binding 当新 owner 身份；也不能继续拿旧绑定保存新证据。

源文件：[汇总域](../../../../backend/app/research_lab/team_dispatch_summary.py)、[运行时](../../../../backend/app/api/research_team_round.py)、[运输](../../../../backend/app/api/research_role_transport.py)、[工作器](../../../../backend/app/api/research_team_worker.py)、[后继计划入口](../../../../backend/app/api/research_team_actions.py)。

实际红：`test_team_summary_owner_wire.py::test_actual_initial_summary_wire_offers_progress_assistance_and_typed_summary`，session88247，exit1、11.41秒。正常 lifespan/一次 POST 下三张合法 returned，原 Summary 保存成功；最后只因实际 schema 缺三类 owner 动作断言失败，非错误答案/repair 制造。根 `_tmp/sop-summary-owner-wire-red/test_actual_initial_summary_wi0/workspace`，日志同名前缀 `.log`。固定供应方，零真实模型/正式研究计算。

## 2. 不降低的判据

首次汇总本身应能 progress→点名真实 helper→本人直接使用合法回信→提交当前 `Summary`。无需先故意坏答或 Hold 才获协作权。共享现 owner journal、真实 assistance、四槽调度及原业务校验，不另造 summary 队列或伪 summary 充前置。

普通只读 preview 与可提交汇总的门保持严格；owner 工作包可以读取其实际阶段事实，但不得因此允许未完成任务被保存为最终汇总。helper 在途仍是实际任务，交件和原票应可重建。用户意图、正式计算批准/启动与结项规则不变。

最终 Summary 的每项角色/work、最低交付、原题与当前来源仍逐项核验。新 owner 最终提交必须指向自己的实际 returned 票，不能冒原 summary/repair_summary producer。原拒答、Hold、旧票和已保存历史均保留。业务保存和 owner application 同事务，故障无半份应用，unknown 原票对账。

## 3. 待冻结的身份选择

方案 A：origin 锚本轮实际 primary publication；身份简单稳定，但同 review 已完成汇总后出现新工作时，必须额外规定下一汇总阶段身份，不能盲重开 completed owner。

方案 B：origin 锚首次实际可审汇总快照 binding，保存这份不可变 activation 原件；后继工作仍回原 owner，每步 business 使用当时真实证据。创建前先查活跃 owner，不能因 helper 改 head 新建容器。阶段完成后，只有实际新事实/证据阶段才产生新的 origin。需证明历史 activation 可独立重建、当前准入不会要求已过时初始快照等于最新快照。

只读复核后选择方案 B 的身份方向，具体 API/原件证明仍待冻结。现 `_saved` 硬性拒绝多于一行，`submit` 拒不同 saved event；需同时支持不可变追加的新有效汇总和历史 receipt 查询，不能只放宽 owner 类型。当前单例不能成为新 episode 的隐性上限，也不能删除旧 summary 解决冲突。

最终保存事件只放 owner/work/step/result/producer 与完整三键 scope 指纹等实际指针，owner application 再指该保存行，避免嵌入含自身 hash 的 receipt。Summary 的 items 顺序和 exit_brief 有确定性规范化，paid 核验需分别证明实际 raw business 决定与实际规范化结果，不能要求两份不同表示逐字相等。

`research_team_actions._current`、`team_description_plan.prepare_from_round`、`team_association_handoff._document`、`team_design_handoff._current` 都可直接消费 status/receipt；新有效汇总的实际 paid 原点、application 和完整动态 scope 必须在这些真实入口独立核验，不能只在 worker 验一次。saved.evidence.materials 继续保实际根材料，动态 owner 输入单独保存来源闭包，不替换根材料来绕严格相等检查。

旧 summary/repair returned 未收件或 unknown 应先只读对账，不因新合同另发；历史只读保存，不给新 owner 留旧发送 fallback。接口尚未冻结，未改合同版本。仅允许固定供应方新增真实 wire 红验证，不发真实模型请求。

历史证明仍需解决：不能仅把 dispatch rows 切前缀后调用当前 `_packet`，该函数仍读取当前 notebook、consultation、coordination、stalled/peer-update/action-repair。选择需要比较“实际 eligible 事务核实后冻结的不可变原 snapshot＋逐引用原件/实际 paid wire 证明”与显式真实 prefix 重建；不得只信 caller blob，也不为未用复杂度先造通用多账本时光机。fresh 来源准入与 historical 原件证明分开。此点未冻结前不开始生产改动。

## 4. 最小施工顺序

1. 核首次 summary 的真实 wire，只用固定供应方保一项合法主动动作不能执行的红；不重跑首阶段已成功六票矩阵来充新证据。
2. 冻结 origin/activation、当前业务与完整 owner scope 的区别、最终保存 receipt 和 actual paid 读回方式；同步核所有 plan/disposition/internal-check consumers。
3. 按文件单写实现具体 summary adapter、owner 类型、共享 helper 接回及当前 Summary finalizer。旧有效业务规则保留，废主动发送控制不留兼容支路。
4. 通过同题正常服务入口：已完成专员工作→负责人真实 progress/ask→合法 helper→同 owner 当前 Summary→公共交付。观察点必须证明无提前保存/计划/计算。
5. 仅补此新接点的原票恢复、unknown、来源变化、未完成 helper 禁提交、伪 producer/跨阶段和重复通知。未知只暂停相关工作。

首片通过仍不代表其它 owner 阶段、owner 自己受控工具、任意新证据唤醒或同题真实自主正式交付完成；继续按主 SOP。所有工程固定研究选择、模拟执行和需要用户决定的环节分别计证。

## 5. 具体接口与单写合同（2026-11-28，冻结施工）

§3 的历史证明选择可信签发事件＋逐引用原件＋实际 paid 证明；不实施通用多账本历史重演。下面接口覆盖后续施工；候选段中的未冻结措辞保留设计历史，以本节为当前合同。尚无新实现通过声明。

### 5.1 C：汇总事实、签发原件与业务保存

```text
facts(db,v) -> {phase,round_state,eligible,evidence:<原summary packet>}
capture(db,v) -> 标准真实journal row
require_issued(db,v,issued_binding,*,current=False) -> 同标准row
input_scope(db,v,issued_binding) -> {materials,source_versions}
receive_continuation(db,v,owner_receipt) -> 实际saved row binding
require_owner_summary(db,v,saved_receipt,*,applying=False) -> 实际saved row
_saved(db,v,receipt=None) -> 最新或确切历史saved row
```

普通 preview packet 不加新顶层字段，普通 preview/status/submit 不放宽 ready。facts 允许真实 helper 在途但 eligible=False。eligible 复用现审阅门：phase已发布、awaiting_summary、无未审peer update、无进行中返修，并保现可审终态规则（有returned，或负责人实际停止后的可审终态），不能用空图/仅failed当成功。

签发独立subject=['team_summary_evidence',v]，event={op:'capture',phase,round_state,eligible,evidence,provenance}。provenance固定{dispatch_binding,workspace_binding,records:[{subject,binding}]}，真实头和规范排序去重的实际引用side原件；没有自由文本证明。capture不接caller blob，在调用者现事务内自行生成并验证实际facts，按实际完整event幂等；不会临时在before_send中capture。

历史require_issued查真实subject/链/hash和evidence.binding，核两个头的真实前缀、prefix任务全集与items/peer_assistance精确覆盖、确切dispatch/collect/work/normalized raw、逐值版本source、所有引用side claim/result/application及manifest双向精确一致。不得只信已存blob，不读当前视图替旧值。current=True另与当前facts精确相等；合法已发progress/ask使用False核原件，fresh准入另查当前根来源/权限/active episode。

input_scope合并事实中实际工作/工具/阶段意见/必要helper的全部真实输入，含peer ref本身与版本，不仅叶根；冲突拒收，根evidence.materials保持原seed。C只域证明，A运输另核全部actualpaid。

保存沿原summary业务校验/规范化/exit_brief。新增event指owner_work_id/owner_step_binding/owner_result_binding/producer/input_scope_fingerprint/previous_summary_receipt/issued_binding，输入scope指纹为完整三键owner scope。saved row不嵌带application的自身receipt。accepted owner→真实summary保存→owner app同事务；内部applying仅临时允许未写app，公开getter必须严格完整。summary journal不可变追加，历史receipt可查，新版本parent指旧行；同episode不重复保存，旧行不覆盖。最终事务再核严格当前eligible及当前evidence.binding等于本owner step签发事实；旧业务回件安全退本人，不扩大它的材料。

### 5.2 B：具体summary owner adapter

新增team_summary_work.py，owner域显式第三stage，不用coordination默认分支。

```text
origin={stage:'summary',request_binding:<首次eligible evidence.binding>}
activation={stage:'summary',issued_binding:<首次真实capture row.binding>,previous_summary_receipt:None|实际旧receipt}
select_episode(db,v,project) -> None|{stage_origin,activation,owner_work_id}
require_origin(db,v,origin,activation=None) -> 实际初始issued row
business_request(db,v,origin) -> 本步真实business packet
require_business_request(db,v,origin,packet,*,current) -> packet
```

业务packet固定stage/project/review_version/episode_binding/issued_binding/previous_summary_receipt/question/minimum_delivery/evidence/materials/source_versions/schema/instruction/binding；schema的business_decision为现Summary。首次及每步准备capture实际facts，原origin不变；instruction承接原summary_request有效指导。input_scope沿C实际issued_scope并现owner祖先/peer来源合并。

select_episode先找同题尚未完成summary owner（含waiting/rejected/no_progress），有claimed直接接原票，不因helper改head新建；completed永不reset。无活跃owner时，只有严格eligible且当前真实evidence不同最新已保存evidence才建新episode；仅签发journal或owner内部head变不构成新事实。

owner原8键receipt/6键known/实际memo保；Summary类型、safe_errors、客观signature与finalizer均显式接入。合法冻结progress/ask不因新helper head变化作废，但根来源/权限及实际输入仍须有效；business最终按C当前门。summary的无进展恢复仅以真实新相关work/peer/不同合法办法按现规则接回，不用coordination.case字段；若具体动作暂未接，不假宣能力或KeyError转unknown。

### 5.3 A：真实运输与下游消费

运输只读取已签发原件；逐普通work/工具终态/repair/peer/既往owner意见核确切实际wire/raw/票，沿实际祖先拒环，同次成功memo不跨连接或before_send。不能只复用verify_summary_tools就声称普通work也已paid。当前snapshot不能包含本步result/final saved/app；既往summary只通过明确previous receipt核。新summary统一owner_work槽，不把旧summary/repair票改标签；旧unknown/returned未收件先本地待核，不因版本改首问。

权威saved getter＋actual owner paid证明接research_team_actions._current、description/association/design三个直接plan/handoff入口及必要internal-check/disposition路径，不能只在worker验证。raw business决定与规范化saved.summary分别证明，完整scope不洗窄。

### 5.4 root：运行时、UI、正常入口验收

root接summary stage owner与共享四槽helper循环、原票恢复/wake、公开Summary业务渲染及真实application；删废初始summary主动发送控制，不留双控制fallback。新合同版本与旧票防重先核清再换，不改旧票/授权。A–F固定供应方正常入口验至少一次progress→真实helper→同owner最新Summary→公共交付，观察无提前计划/计算。具体正式研究方法仍由角色决定。各层先红后最小实现，仅验新增接点；首阶段已成功矩阵不重跑。

文件单写：C team_dispatch_summary.py/必要workspace纯重放及summary域测试；B team_owner_work.py/team_summary_work.py/必要lead历史current边界及owner域测试；A research_role_transport.py及直接消费paid接点/运输测试；root research_team_round.py/research_team_worker.py/UI/唯一正常入口整合及文档。不并写他人文件；改跨接口先发消息。


## 6. 本片实际验收到的范围（2026-11-28）

十owner领域、十二issued领域、固定供应方实际六票运输及七守卫、正常服务六票、原wire三动作确认、新业务票两收件恢复及桌面/移动固定组件分别有通过回执。旧submit写入口、旧summary主动发送mode和Provider过时参数已删除，normalize/原票/历史只读保留；当前合同summary_owner_episode_contract_v1。完整现场、原失败与最小修正见施工历史§55.96–98，成功项未重跑。

不能据此宣布整体目标完成：summary no_progress新事实接回仍未接，已保存summary的新episode虽有域接口而完整来源重开未验，高级coord/stalled/peer/action历史未逐类新增全链。旧测试大量调用旧合同，未跑全套；真实模型自主、正式用户计算批准启动与最终同题交付仍待实际证据。下一按当前交接推进no_progress的新事实接回，不重复本片正常六票。

## 7. no_progress 后实际新工作接回合同（2026-11-28，冻结施工）

已取真实新域红：Ask带continue、helper在途，两次当前Summary因ineligible形成rejected/no_progress；无变化RO pending为空且不写；helper实际collect持久后pending仍空。4.23秒，原场根_tmp/sop-summary-owner-resume-work-red。不靠手改owner状态或假issued触发。

本片覆盖本题当前issued.items＋peer_assistance全部实际returned工作，包括真实primary和协助；不把长期实现锁成单个helper特例。普通已绿summary步骤的related_work_facts仍为空，完整工作已由issued/实际paid闭包证明，不重复平铺related_work origins、更不改变旧冻结packet的输入合同。新增恢复只增加已有owner_no_progress原点及work_resume_context。

B新增具体只读接口：

```text
returned_work_facts(db,v,evidence) -> [{task_id,role,work_id,completion_binding,work}]
resume_candidate(db,v,state) -> None|{works,purpose}
resume_context(db,v,previous,business) -> None|{from,works,purpose}
```

returned_work_facts按真实issued顺序，work投影复用work_record/work_projection，work_scope单独沿原件核，不发明新kind或workID；completion必须属于该snapshot真实round前缀。旧/新差集对立即前no_progress step.current_business_request的确切issued集合，不对activation、不凭墙钟或仅head/prose变化。所有当前returned工作完整证明，但context.works只列新差集。同一work重复消息不产生新差集。

purpose对summary显式为：

```text
{minimum_delivery:<真实当前最低交付>,work_uses:[
  {kind:'primary',task_id,work_id,goal,completion_criteria}
  | {kind:'assistance',task_id,work_id,request_id,parent_origin,decision_use}
]}
```

每项与fresh works同顺序。primary文本逐字来自实际负责人assignment，assistance用途逐字来自对应实际已采纳AskRole；原请求可以是owner或task origin，须逐原件和paid资格核，不用同role匹配、不拼工程自写impact，不抄旧坏回件。coordination已有requirement/impact合同不改；这是summary具体分支，不留旧字段fallback。

resume_candidate只纯读summary.facts和actual work原件，供RO维护/pending，无capture/no writes。prepare在原写事务重新核差集后才捕获新issued business，生成正式context；可以用candidate[0]=None的内部标记要求prepare现事务capture，不把RO观察blob当请求身份。已claimed未知优先返回原packet，不因后来新work换票或capture。

from仍为立即前known6 no_progress的step/result/status/safe_errors；原NP raw/result/activation不改、completed不reset、不新建episode。context重建按冻结旧/新issued，不拿后来新head替旧包；scope继承原NP实际完整输入，再并当前业务/peer。transport A在现owner_no_progress分支显式summary处理，逐原NP actualpaid、即时前step/parent、实际新work/用途及新issued全部paid闭包；coord分支原样。visiting先于同次memo，无深度/调用上限。

不接任意无work消息/负责人自发不同办法事件的隐式重开；这些须另有真实持久事件及角色理由，仍列未完成。当前目的只是实际新工作已经到达时不会永久停住。工程固定拒因/延迟不算自然自主解阻或同题正式计算闭环。

单写仍B owner/summary adapter及域测试，A transport及新paid/恢复测试，root正常生命周期强整合；C仅按需独立审核，不改他人文件。只验新增域、运输及一条正常服务接回，旧成功normal/恢复不重跑；所有外部模型仍固定，正式研究计算零。


§7实际回执（2026-11-28）：五唯一领域、四唯一actualpaid运输及一条正常服务八票均通过，详见历史§55.99–100。普通旧snapshot输入原点未变，RO pending不capture，原NP/from和真实新work/用途可核；正式研究消费/计算零。primary域链使用工程feedback，正常及运输用固定延迟/回件，不算自然自主。§6中no_progress新工作未接为当时状态，现该实际work增量已接；任意无work消息/自发不同办法事件与其它阶段仍未齐。
