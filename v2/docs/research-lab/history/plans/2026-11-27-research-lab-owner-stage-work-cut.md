# ADR：负责人阶段工作的持续身份与协作入口

2026-11-27。状态：**首协调切片正常服务链/只读组件/恢复、自身拒件返本人及新补正票恢复、同次来源证明去重已验；no_progress真实新work重入正在施工，其余阶段和工具边界未完成**。证据见[施工历史§55.74–84](../2026-11-21-research-lab-construction-sop.md)。承接[协作施工SOP](2026-11-27-research-lab-collaboration-sop.md)、[原出件者返修](2026-11-27-research-lab-rejection-return-cut.md)、[Hold消息续审](2026-11-27-research-lab-peer-hold-reopen-cut.md)。采用architecture-designer的ADR结构；本文件是平台设计，不是研究团队的数据、方法或下一研究包决定。

## 1. 问题与实际证据

专员已有具体任务、工作区、progress、协助及等待。负责人目前主要拥有各业务阶段的claim/raw/decision日志；[workspace._task](../../../../backend/app/research_lab/team_workspace.py)明确拒绝role=lead，[dispatch.start](../../../../backend/app/research_lab/team_dispatch.py)要求有效首答及非空assignments。因此负责人首答之前无法假装已经有普通任务，阶段拒件也不能伪装成primary/helper终态借用其停滞处理。

[team_rejection.prepare](../../../../backend/app/research_lab/team_rejection.py)在hold/no_progress返回None，现round/futures及worker wake主要领取rejected/claimed。peer合法Hold已有具体新消息续审，但其no_progress及其它负责人阶段缺少持续工作入口。给旧hold再发一张原格式修订票不能替代负责人自主调整办法或求助。

新正常红为[test_team_owner_stage_work_api.py](../../../../backend/tests/test_team_owner_stage_work_api.py)：原coordination坏答真实拒收→本人实际repair合法Hold→相关在途method真实交work，服务仍waiting/coordination_repair_wait，无负责人后继。正式红15.17秒、session18747 exit1；六张唯一returned，原case/坏raw/Hold/独立成果保留，零正式计算。现场根_tmp/sop-p4-owner-stage-work-test/red-valid。最初method wire解析夹具错误另列，不算产品红。没有预写未来owner决定或手造工作/派工。

## 2. 需求及权限

负责人应能在同一阶段身份内留下未决项、尝试、依据、不同办法及用途，接回相关新成果，向同事直接求助和使用合法回复，再提交本阶段业务决定。研究方法及是否改变安排由角色判断，平台只统一身份、交接、证据及权限。

非功能要求：同题同阶段只有一个有效在途步骤；独立工作继续；原票恢复与unknown防重；同事务提交工作记录及实际业务应用；只追加审计原件；模型用量/费用仅观测、无调用/轮次/token/费用硬上限。继续使用现Python/SQLite/specialist_rounds/ModelAccess/四槽futures，不新增数据库、队列、服务或依赖。资源槽不等于研究轮次上限。

仅已审合成材料和必要有效角色意见可外发。旧坏raw、本机路径、原始序列、验收答案不入后继wire。引用不能将宽自由文本洗成窄范围；本人进度、题意、同事意见不能冒正式观测。正式研究计划仍须负责人核对后由用户批准并明确启动，结项仍只由用户决定。

## 3. 方案比较与建议

| 方案 | 收益 | 真实代价及风险 |
|---|---|---|
| A：dispatch增加kind=owner | 初始化解决后可较直接复用task/helper | 必须先改变dispatch genesis、不可reseed的notebook、依赖/终态/summary任务集合、lead parser及运输。不是加枚举；会牵动已绿研究主链。 |
| B：同journal内独立owner-stage工作记录 | 首答前也能成立，负责人阶段与研究分支分层，原业务finalizer保持独立 | 必须给共享协助显式owner原点及无dispatch的领取/回件证明；不能新写另一套执行循环或把复用成本藏成fallback。 |

**建议B。** 这是长期职责边界，不是先做另一套队列再迁回dispatch。owner工作负责组织思考与协作，原stage仍负责判断业务决定能否应用。工程B/C的只读审计均推荐此方向；A及root将核来源、运输和运行时后再冻结具体合同。

```mermaid
flowchart LR
  F[原阶段已知终态及相关新事实] --> O[持久owner-stage工作]
  O --> P[进度与未决项]
  O --> H[显式owner原点的共享协助]
  H --> O
  P --> O
  O --> D[角色提出本阶段决定]
  D --> V[原业务finalizer及当前权限]
  V --> A[实际应用与公共记录]
```

这些动作进入原job的futures/wake，网络等待不占全题锁。图中没有第二套队列；模型返回记录本身也不等于业务应用。

## 4. 身份及工作记录合同候选

稳定owner_work_id绑定project/version/stage/原业务anchor；terminal result是工作待处理的具体事实，不为每张修订票另建工作身份。每步有parent_step_binding、context_binding、材料/版本、实际paid producer、原回件和有效工作记录。原最低交付尚未形成时明确为空，不由平台替负责人补写。

stage_origin必须显式分支，不能只填role=lead或一份最新head：

| stage | 原anchor及最终业务边界 |
|---|---|
| lead | 原lead_request binding；只有有效首答经compile才创建研究任务，不预造任务或最低交付。 |
| summary | 原成果证据请求binding；只审真实task/work。首片不重开已保存summary或plan，不取消旧用户批准。 |
| coordination | 原case_id、request/claim；只改本case当前可编辑相关任务，不改在途/已交/独立成果。 |
| stalled_review | 原下层真实terminal Source/claim；按实际task kind和许可停止或替换，不能造假primary来源。 |
| peer_update_review | 原Source/phase/old-new work/claim；保持真实revision谱系，只有实际应用才能ack消息。 |

anchor与当前待应用业务快照分开：新相关成果不改旧anchor或旧raw，最终决定必须明确绑定当前有效business request。若源已被替代或项目关闭，只保存迟到原件，不复活旧工作。若是问题/授权范围变更，仍走既有对齐及许可，不把任意本地版本变化冒新事实。

每个owner步骤可以保存本人进度、提出协助需求或提交阶段决定。优先复用TaskProgress/AskRole/PeerAnswer的格式和受控能力，允许自由说明研究办法；具体外层schema须在施工分工时冻结。不得在未接执行器时向模型宣传动作已经可执行。阶段决定仍按该stage实际schema解析，不将所有业务决定弱化成自由文本。

## 5. 触发、恢复及作用范围

本片首事实是coordination原family的合法Hold与该case.related_task_ids内实际新work；无关head、重复GET或单纯时钟不触发新问。原Hold/坏答/no_progress原件不改，未知运输不当业务终态。新事实是否改变研究判断由负责人决定，不用措辞相似度代替研究价值判断。

每次再调用须有可查未决问题、真实新证据或负责人明确提出的不同办法及其用途。相同事实/相同办法不空转；一次known terminal可交一次负责人工作处置，不能每tick把同一失败重新包装。新步骤按实际parent/context生成独立票，已发unknown只核原票，相关第三消息不生兄弟票。本人进度不是派工、批准、运行或结项。

共享协助须显式区分task_origin与owner_stage_origin{owner_work_id,step_binding,stage_origin}。不得用假task_id、假dispatch或普通task_ticket洗owner来源。helper可在负责人首答尚无dispatch时领取，真实PeerAnswer按原请求接回owner记录；其完整材料范围与actual paid原点须可重建。继续复用现schema、Provider/ModelAccess、受控工具与futures；若需要抽取共用执行代码，只抽已实际共有部分，不新写helper重试循环。

同stage当前步骤未知时不另开同stage发送；独立case/课题继续。不同负责人阶段争用同一业务对象时，由原finalizer按当前绑定拒冲突并交负责人接回，不能以全局head变动拒所有无关工作，也不能静默覆盖另一决定。

## 6. 最终业务决定和审计

新增明确receive_continuation接点，校实际owner step paid raw、完整输入范围和该stage当前业务条件后，原子追加owner结果及实际应用。有效owner记录不能直接修改业务状态。新决定不得假记到原阶段旧票或旧repair_binding；旧reader仍可读原坏答/Hold，新的effective producer须指真实新owner票。summary/出站/计划选择须能独立追溯这份决定，不能只信本地accepted。

first coordination必须复用原Decision/图与编辑范围校验；事件新增显式continuation身份，不清旧case或重启原修订family。其它四stage的finalizer差异逐一实现/验收后才可宣布通用。不会并行保留两套抢同一source的自动控制路径；后续接peer时须明确谁领取，保留已绿业务规则和历史原件。

## 7. 施工顺序、成本和未验范围

1. 已保留coordination Hold→相关真实work的新正常红；冻结identity/context/step与最终业务应用合同，先核现依赖和直接caller。
2. 同一原E形状最小闭环：新事实→owner持久工作记录→至少一次本人进度→明确点名真实helper→合法回复接回→本阶段有效决定→实际coordination continuation→原任务继续/有据停止→summary/public。各研究选择来自固定角色回件，仅计工程验收。
3. 只补新增原票恢复/unknown、完整scope/假parent/跨case/重复通知及独立工作；不全量重跑旧成功矩阵。
4. 再验lead首答前无dispatch的owner/helper及其它stage适配。协调一条通过不等于五阶段已支持，更不能替代真实模型自主研究。

本片允许按职责分层施工，但不以只增加一个‘有人接回’字段宣称持续协作完成。未接的动作保留具体缺项，不绕成模板能回答的另一题。固定工程停止、合理暂留及跨题片段不算同题正式正向闭环。P5/P6、正式用户关口、来源版本续审、已保存summary/plan重开、helper多版本及下游同步审核继续按主SOP推进，不因本片缩小总目标。

代价：比单加hold wake多出owner步骤和显式协助原点；必须同时核业务finalizer和actualpaid证明。收益：解决负责人持续工作这一共同缺口，不再为每个案例或每个terminal加盲重试。当前没有新生产实现或验收通过声明。

## 8. 首协调切片的具体合同与文件归属

### 8.1 owner工作域

新增具体team_owner_work域，仍用现specialist_rounds。首执行adapter只coordination；其它stage按§7逐一接，不能以宽回调表或假task掩盖未实现。

```text
ensure(db, version, project, stage_origin, activation) -> owner_work_id
prepare(db, version, owner_work_id) -> frozen packet
replay(db, version, owner_work_id) -> state
require_step(db, version, packet, current=True|False) -> exact packet
receive(db, version, owner_work_id, step_binding, raw, producer) -> state
require_result(db, version, owner_work_id, step_binding) -> receipt
```

owner_work_id=seal([project,version,stage_origin])。coordination的immutable stage_origin由原case_id/原request_binding明确定位，不含最新head、repairclaim、新facts或本次terminal结果。activation引用真实原claim/family terminal result及相关actual work，接口只接受可重建身份，不接受caller提供任意材料/事实。prepare只由可信adapter构造当前business_request；已有claimed返回原packet，无新context不空转。

packet必需owner_work_id/stage_origin/parent_step_binding/activation/context_binding、current_business_request/business_request_binding、question/minimum_delivery、materials/source_versions/input_origins、prior_progress/peer_messages、instruction/schema/binding。最低交付尚未形成时None，不补造。input_origins逐根保存真实business request、先前有效owner步骤、实际helper消息/work/producer身份；完整scope从原件重建，不只由refs子集取值。

首输出只宣传已接的task_progress、ask_role、business_decision三分支，复用现格式；business_decision为原coordination.Decision。owner工具/样例动作必须另有实际step-origin执行器才宣传。receipt必需owner_work_id/step_binding/context_binding、producer{slot,ticket,wire_hash}、result_binding/output_kind/value、application{kind,binding}|None。原raw本地保留，value是确切合法投影。新slot为owner_work，票seal(['precompute_owner_step',project,version,owner_work_id,packet.binding])；原coord/repair票及reader不改。

### 8.2 共享helper及当前未支持边界

首协调已有真实dispatch/notebook，helper继续是真实kind=assistance任务，在原task_order和四槽run_role/tool_loop中执行，不能造owner primary。新增parent_origin显式task或owner_stage；owner分支绑定actual owner_work_id/step_binding/stage_origin与实际paid AskRole。普通task原点也显式核其真实dispatch，不能仅将parent_task_id设空后继续套旧守卫。

consultation的submit_task/submit_owner两个显式入口共用真正helper登记和PeerAnswer解析；owner消息回owner journal，不向假parent task写peer_reply。dispatch.add_assistance排序对owner来源按独立真实协助位置处理，不沿不存在parent追primary。workspace只登记实际helper和派生意见源，不放开普通_task给lead造专员work。summary对owner来源的peer_source及peer_assistance必须按parent_origin核owner journal、actual helper work/message和paid证明，不跳过，也不伪造task mirror。

普通/tool/repair helper发送和最终回件均须沿explicit origin核其实际owner AskRole及完整输入。实际可见完整材料继承，不按AskRole.refs洗窄。若owner helper的返修/停滞或某工具分支未接，必须在明确接点保存known拒件和具体未支持诊断，不得KeyError转unknown、伪PeerAnswer或宣称已自动闭合。首答前无dispatch/notebook的执行适配尚未支持，不得初始化假start/seed满足helper；该真实边界按§7第4步另验。

### 8.3 业务应用、完整scope及下游意见

coordination.receive_continuation(db,version,case_id,owner_receipt)复用原_application校当前case可编辑范围/任务图。新事件显式continuation_binding/effective_origin='owner_continuation'，effective producer指新owner票；原coord.raw/repairHold不变，不借旧repair_binding。

必须区分current_business_request与owner_input_scope。前者是纯业务事实快照，后者包括实际business request、prior progress当时全部输入、helper冻结输入/工具/peer及actualpaid final的闭包。完整scope须逐原件、值/版本重建，含叶源及合法派生意见，visiting拒环而无深度硬限；progress不变观测。continuation固定owner_step_binding/business_request_binding/input_scope_fingerprint。不得把较宽owner输入塞进较窄business_request就称复核完权限。

下游当前dispatch直接复制decision.reason的caller必须接显式投影：完整owner输入对目标实际冻结materials/versions可见才传原reason；否则只传已验结构决定/原点、scope_fingerprint及reason_visibility='outside_task_scope'，不传reason、不附宽材料。这是明确未共享理由，不静默截断，也不自动扩大旧task。确需共享时由负责人明确提出、核本题权限并生成新快照；未接共享动作如实列缺项。summary负责人意见可以读完整必要上下文，但必须携完整scope及独立paid证明，seed不能代替它。

同事务顺序：保存真实owner result→原业务finalizer校当前条件→追加实际应用→写owner application。业务拒收回滚半份accepted后保存原回件/安全拒因；技术中断整体回滚，原paid票由known只读接回。进度、AskRole或PeerAnswer本身绝不改研究任务图。新owner accepted未paid不能授权helper/业务应用/摘要。

### 8.4 工程单写分工与检查点

| 归属 | 文件及责任 |
|---|---|
| B | 新team_owner_work.py及其新增域测试；team_coordination.py的当前business adapter/receive_continuation/原件重放。先给core接口可导入，再补新增边界。 |
| C | team_dispatch.py/team_consultation.py/team_workspace.py/team_dispatch_summary.py、owner helper显式原点/真正登记/回信/摘要与下游reason投影；原正常红升级夹具，root唯一首集成。 |
| A | research_role_transport.py及research_team_tools.py必要原点接点；owner_work/known、actualpaid闭包、helper普通/tool/repair原点、continuation/summary独立证明。 |
| root | research_team_round.py/research_team_worker.py/公开模型及UI、同四槽领取/收件/wake、集成验收、ADR/SOP/施工历史。 |

依赖处先冻实际结构再动，不并写同文件；必要新函数不设计通用callback registry。先同题ownerprogress→真实helper→actual业务continuation最小全链，再接失败/恢复与其它stage，不拆现已绿路径。此表是工程分工，不是研究派工；角色仍自己定问题、方法、是否维持/改变安排。
