# ADR候选：首答前的真实负责人工作与共享执行容器

2026-11-27。状态：**§7合同已实施，正常六票、六种初始收件恢复、一个实际杀进程后恢复及固定状态前端验收已有通过证据；全套和真实自主研究未完成**。承接[owner-stage ADR §7.4](2026-11-27-research-lab-owner-stage-work-cut.md#7-施工顺序成本和未验范围)、[六包SOP](2026-11-27-research-lab-collaboration-sop.md)、[施工历史§55.88–93](../2026-11-21-research-lab-construction-sop.md)。下文原因/比较保留设计基线，当前验收见历史 §55.92–93。这是平台工程取舍，不是用户选定的研究方法、数据或下一研究包。

## 1. 原因与当前实证

目前正常验到的owner持续工作都从coordination旧阶段known terminal之后激活；合法progress/协助/补正/新work接回已验，不等于负责人首答前正常具有这些能力。

- lead_request只发布MetadataDecision，_first_decision任何raw先compile_jobs；主动progress/ask会进lead拒件，不是合法主动协作。
- owner激活、BusinessAction与safe_errors仍绑定coordination；只替换JSON Schema会向模型宣传实际不能执行的动作。
- dispatch.start先强验有效FirstReply，_state从首事件assignments建primary；workspace.seed同时建scope/delivery/tasks且不许重种；submit_owner要求真实dispatch/notebook，不能靠假首答或假primary借执行器。
- begin/worker/panel以是否有tasks判断首答是否完成；真正helper出现后tasks非空，却仍没有primary或minimum_delivery，会误跳首答/提前summary。空图的all([])也不能当完成。
- 旧lead原点是完整lead_request wire、lead槽原票及ModelAccess回件；owner工作原点是owner_work槽、其独立票和wire。不能把原lead raw改标签冒owner paid结果。

root对默认data/research_lab/workspace/metadata.sqlite只读BEGIN盘点：precompute_team:lead有两returned，所查lead/repair_lead/cycle槽无unknown；未读外发正文或改账本。此范围不包含其它隔离封存库，也不证明两returned已完成业务收件。切换绝不能把它们当空课题重新问。

## 2. 比较过的实现

| 实现 | 优点 | 代价/结论 |
|---|---|---|
| 初始保lead槽，再把真实lead作为owner initial变体 | 初始purpose不变；可明确保原wire | 永久增加初始/后继两种producer、ticket、schema、原点证明与恢复分支。禁止冒名但代码更复杂，不推荐。 |
| 从第一步统一owner_work，真实准备工作区/空primary图，共用assistance | 现owner paid/进度/补正/known及helper来源复用，后续其它stage可沿同原则接 | 需实际拆开准备与派primary、校齐所有首答假设；这是推荐的最简单长期方案。 |
| 独立prelead helper注册表，最终导入普通dispatch | 可保旧start整体 | tools/work/repair/stalled/paid都依赖dispatch，需要第二条helper控制及来源解析路径；不推荐。 |

选择为root工程建议；用户已授权按既定SOP自主施工，无新材料/外发/计算权限变化，不另设常规设计批准关口。先冻合同并用最小真实入口验，再扩展；不为未实现复杂度拆掉现有可运行原语。

## 3. 推荐生命周期与身份

```text
真实原题/已审根材料 → preparing/awaiting_lead（minimum_delivery=None，primary为空）
  → lead owner progress / 实际AskRole
  → 原assistance引擎执行真实helper并接回
  → owner business_decision(MetadataDecision)
  → compile_jobs + publish真实首答/delivery/primary（同事务、只一次）
  → 原primary流程/负责人终审/summary
```

准备记录只保存真实question/approvedsources/scope和owner anchor，不编initial_answer、minimum_delivery或primary。可复用workspace.seed创建只有真实用户意图scope的工作区；这是明确的准备状态，不是假有效首答或重新seed。有效首答后原子追加真实delivery/primary条目，保先前helper/work/来源，根材料指纹保持初始已审范围，peer等派生源保持显式出处。

dispatch有明确preparing/primary_assigned阶段，不能用bool(tasks)或all(helper returned)代替。首答前helper使用实际存在的scope/context，不强塞尚不存在的delivery。首答前禁止summary/plan/正式计算，公开初答/最低交付为None，真实helper和owner记录可读。

只读GET尚未准备时公开not_started（不写bootstrap）；真实准备后才preparing，发布后primary_assigned。initial_answer/minimum_delivery应为必需str|null，公开primary_publication_binding为null|真实绑定。OwnerWork.stage_origin及business value须按lead/coordination实际类型区分；前端不能把MetadataDecision当coordination.action渲染。can_start/can_summarize/can_prepare_plan按phase与实际job/owner状态核，不由tasks.length推断。

lead stage_origin锚定可信原lead business request binding，owner_work_id仍按project/version/origin生成；activation从真实课题授权/原问/材料形成，不依赖伪造rejection或Hold。当前通用入口ensure/prepare/receive/known及四槽futures继续使用，但增加明确lead adapter，business分支真实解析MetadataDecision并通过其finalizer。不能只把coordination模型弱化成任意dict。

初始及后继统一owner_work真实票/producer，不再额外调用provider.lead。新初始发布的合法动作只有已接progress/ask/business；最终business经compile的真实primary IDs、actual owner receipt、完整input scope及producer一同落派工事件，首角色和summary都以此独立核paid，不能继续拿不存在的旧lead票过验。初始/后继的坏动作安全补正和no_progress也须按lead实际schema处理，不能误落coordination异常或伪装unknown。

## 4. 材料、派工与业务原子性

原question/对齐许可不变，最低交付仍由负责人明确给出。helper语义和完整source_scope来自实际已登记回信/原票，不把进度或题意当观测。owner已读较宽peer后，goal/criteria自由文本可能使用该输入；新primary不能自动洗窄到少数refs。

首片保守规则应要求角色在最终assignments.refs明确选择足以覆盖该owner实际输入闭包的共享范围，实际primary packet核值/版本/来源/paid一致。不得平台自动加peer refs或截goal来过验；拒收回本人可选不同派工/明确共享方案。后续若提供安全窄投影须另有真实合同。最小正例可由固定负责人明确选择dataset+真实peer源，仅是工程角色选择，不代表开发者替真实研究团队选材料。

首次发布：暂存owner accepted结果→lead finalizer校当前问题/授权/阶段、compile→真实delivery及primary与实际首答producer→owner application，任一步业务拒收回滚半份应用后记安全拒件，技术错误整体回滚、原ModelAccess票可对账。重复原通知只复用原结果/图，不能第二次派primary。

工程复核要求明确原件配对：唯一prepare为dispatch genesis；workspace.seed.version仍精确绑定seal(prepare.event)，seed仅真实scope和已审根sources。唯一primary_publication dispatch事件保存prepare_binding、compiled first_reply/primary IDs、workspace_publication_binding、owner_work_id/step/result/producer及完整scope指针/fingerprint。workspace以明确publish事件追加真实delivery/primary items，summary逐值核两publication配对，不能把它们当普通add_item跳校或放宽当前事件白名单。

publication保存owner结果指针，不能把尚application=None的整份八键receipt冻结后又要求它等于带app的最终receipt；顺序为workspace publication→dispatch publication→owner application，无自引用。summary再按指针读取真实accepted八字段、核application=真实dispatch publication。首primary、工具/返修及summary均独立核此actual owner paid final及compile，不因predecessor=None跳过来源，也不借旧lead票。

初始循环依赖仍由负责人解决，不把新owner raw交旧metadata_cycle父lead票路径；需要给出真实安全错误和原图，必要时本人咨询再修。不得新旧首答控制同时抢同一source。旧专用lead/repair/cycle运行调用者如何退出、独立历史只读如何保留，须在具体caller清单中冻结，不留compat/fallback/migration。

## 5. 正常调度、运输及旧记录保护

初始owner和首答前helper进入现job coordinator/同四槽futures；领取及应用短事务，网络等待不持SQLite写锁，不新建队列/DB/第二helper registry。panel/begin/_saved/_project/worker恢复和wake都以实际phase核，首答前也轮询owner ready/claimed已付回件/真实helper消息。unknown保持原step和票，不换号/换槽/重ensure；独立F作业仍能继续，需用新入口实证而非旧lead恢复替代。

新TEAM_CONTRACT_VERSION只隔离合同，不能当重发许可。旧lead/repair/cycle原票、wire、raw、授权、sealed包不回写。已有returned应先查业务收件，unknown先核原票；没有完成旧active对账时不得按‘新空课题’启动新槽。跨旧active自动接续尚未设计/实现，明确保留待核；不写静默迁移或生产者兼容层来掩盖。只读盘点默认库不足以批准正式切换全部旧项目。

防重复硬门须在任何bootstrap/ensure/prepare与首新grant之前，以及最终before_send分别执行；同project当前逻辑scope有旧returned未intake/unknown，公开具体legacy_intake_pending/needs_reconciliation，零新发送，独立项目继续。不能以旧_state解析失败当empty，也不能靠新version/job_id绕过。真正已结清历史只作原记录，不暗中adopt；最小负例须用真实旧票账本记录未intake/unknown而非假lock文件。

当前owner/scope同次成功memo、current guard、真实paid与材料守卫继续保留；不能跨before_send或另开snapshot携成功。官方账户轮询、无系统调用硬上限、新闻路由、正式计算/用户结项权限不变。

## 6. 首片验收与工程分工待冻

先取真实wire/schema缺口：当前首答根本不公布progress/ask。不得先硬塞非法raw让它进拒件，再称自然自主解阻。实现后正常正例必须无lead_repair/坏引用/人工feedback：同一E题POST→合法owner progress→同owner实际闲置observer协助→合法MetadataDecision→真实primary→summary/public。预计约六returned，最终票数随冻结合同确定，不能为凑计数删实际行为。

逐项核准备期minimum_delivery/initial_answer为None、无假primary、真实helper可见；合法首答一次publish，完整scope/paid父链，独立作业并行，重复POST/GET不新增。新增初始票/helper/最终派工paid-before-intake与unknown选最小新增节点验，不全量重跑旧矩阵。没有真实模型调用仍明确固定供应方；真实自然自主及完整同题正式交付继续未完成。

复核建议单写由B专属owner域/lead adapter（含safe_errors/objective signature/激活/finalizer）、C专属dispatch/workspace/consultation/summary的prepare/publish/上下文与严格原件、A专属transport/tools的初始owner和真实publication gate、root专属round/worker/API/UI/集成夹具。此归属仍待具体API冻结，不能B/C同时改dispatch。尚未取新红或实现，不预写通过。

其它明确边界：当前submit_owner删除_question后要求非空材料，纯题意协助尚不可用；冻结前要决定真实intent来源如何承接，或明确首片未验，不造材料填空。合法退出/关键用户提问、owner本人工具及其它stage主动入口仍未接，不得为了非空图编任务。旧coordination _safe_errors/_objective_signature直读Dependency/task_order，lead分支必须完整接安全坏引用/重复task_ref/缺依赖/循环，不能仅换输出schema让KeyError变unknown。

## 7. 首片具体合同与单写冻结

### 7.1 前置红与容器

C新增test_team_lead_owner_bootstrap_wire.py的唯一实际wire红5.10秒：现Provider/ModelAccess首入口只返回当前旧schema合法MetadataDecision，唯一lead票c2029a62…returned，known精确读回；断缺task_progress/ask_role/business_decision。没有compile/派工/summary、坏格式或unknown，不算自然自主解阻。根_tmp/sop-lead-owner-bootstrap-wire-test/red保留。新版测试只接真正新初始owner入口，不留旧provider.lead fallback。

C专属下列API及持久结构，名称冻结：

```text
dispatch.bootstrap(db,version,*,project,question,materials,lead_request_binding,authorization_binding) -> state
dispatch.publish_primary(db,version,owner_receipt) -> dispatch publication binding
dispatch.require_primary_publication(db,version) -> exact publication row
dispatch.require_primary_origin(db,version,task_id) -> exact publication row for native primary
workspace.publish_primary(db,notebook,*,owner_origin,first_reply,source_scope) -> workspace row binding
```

唯一prepare事件保存project、question、初始根material_hash（含_question）、notebook、lead_request_binding、authorization_binding。无first_reply/delivery/primary。workspace.seed.version=seal(prepare.event)，仅真实scope条目；相同prepare幂等，输入冲突或旧start明确拒绝，不当empty。dispatch状态字段phase为preparing|primary_assigned，first_reply=None|真实编译值；public GET尚无prepare另映射not_started。

publication事件最少精确字段：op=primary_publication、prepare_binding、workspace_binding、first_reply、owner_work_id、owner_step_binding、owner_result_binding、producer、input_scope_fingerprint。不冻结含application的receipt。getter核唯一dispatch/ws publication、实际条目/owner结果及app（实际应用中可由严格内部核分开），不代做actualpaid。publish_primary只接受真实accepted business lead receipt，按实际owner packet输入闭包compile MetadataDecision，refs显式覆盖所有实际materials（_question为意图上下文而非观测）；再workspace pub→dispatch pub，由B追加owner app。当前root材料指纹不被peer派生源覆盖，原helper/work原样保留。旧start构造不作为新版生产入口/兼容路径；新真实生命周期接通后删除废弃入口及旧_state假设，测试人工种状态只留测试夹具，不冒真实paid。

### 7.2 owner lead业务适配

B专属owner域/必要具体lead业务模块，现ensure/prepare/receive/known签名与成功八键、known六键不变。lead origin严格`{stage:'lead',request_binding:<trusted bare lead_request binding>}`，activation严格`{stage:'lead',prepare_binding:<actual prepare binding>}`；owner_id仍seal(project,version,origin)。require_activation实际读prepare/project/anchor，不要求coordination terminal。

bare lead_request作为原题/根材料/MetadataDecision业务构造器保留使用，绝不再作为旧lead出站控制器。根请求绑定在prepare之前由可信root构造，防止seed版本/anchor循环。lead current_business_request以真实prepare及初始根源构成；最低交付None，无旧terminal，terminal_context=None，work_resume_context=None。动态进度、helper输入沿已有owner ancestry/peer_message原点合并，不拿未来notebook最新head回填旧packet。

_schema按该步parts.materials真实闭包更新MetadataDecision.TaskJob.refs enum，含合法peer等派生源，不局限最早bare schema；runtime解析按stage用MetadataDecision，不按coordination.Decision。safe_errors/objective_signature对lead显式处理引用/重复task_ref/依赖/循环，不能读取不存在的coordination.Dependency。循环交本人补正，不走旧metadata_cycle首答controller。business finalizer调用C.publish_primary，record_application核实际publication，不直接伪造工作图。已发布lead不可重新ensure激活。coordination原业务与memo守卫保留。

首片只宣传实际已接动作；纯_question协助不造材料填空。真实意图可按_question已有非观测来源在共享登记中支持时须另有新定向测试，否则明确首片仍未验，不用dataset假装回答纯意图。退出/集中用户问句/owner工具及其它stage主动入口仍未接。

### 7.3 当前授权与真实paid

A专属transport/tools；新增只读`lead_start_context(root,project,version,chain)`，返回question/materials/review_version/lead_request_binding/authorization_binding，不写库/发请求。root在bootstrap、ensure/prepare前调用，真正发送guard再独立核。authorization_binding=seal({chain_id,team_authorization,root_project,review_version,lead_request_binding})；实际team当前许可/目的地/到期仍每次实核，不缓存当前准入。

旧lead/repair/cycle账本门由A提供具体LegacyLeadIntakePending异常（安全诊断/旧票ID，只本地），root映射needs_reconciliation/legacy_intake_pending而非新空项目。对同逻辑首阶段旧unknown/returned未intake先挡；原原件可只读比对，不适配迁写旧格式，不把无法匹配当成功。已证明结清历史不自动adopt/新问。默认盘点两returned仍须核intake才能对其正式启动，新合同不授权重问。

owner初始真实producer统一owner_work票，A按lead prepare/root问题与已审材料/authorization_binding核激活，None terminal不得伪造coord family。首primary/工具/repair/summary均由require_primary_origin/publication指针独立证明owner final实际paid raw/wire、scope和compile相同及真实app，不能借旧lead票。publication依结果指针取最终八键，不循环嵌套app。必要各函数共享本次scope/owner memo，另开snapshot/各before_send全新map。

### 7.4 runtime/界面/汇合

root专属round/worker/API/UI/正常入口夹具：去掉新版_first_decision→provider.lead/repair/cycle及旧_restore_first/lead-wake生产控制，先真实bootstrap/lead ensure再进入同四槽。无primary但已有helper时仍preparing；所有phase判断不再靠tasks truth值。public required nullable初答/最低交付、publication binding、stage类型及按钮按真实phase，GET不初始化。

domain和transport先给core可用接口/新增定向红绿，再root汇合新正常6票（progress、ask、helper、business、data、summary，实际数以最终行为核）；C只改其领域文件，root编写正常夹具/前端，避免同文件写冲突。首progress和helper已交但final未返两个阶段分别可读核None/空primary/无summary；释放final后恰一次pub，显式完整refs/source_scope，旧helper和原件保。不先删旧可运行入口留下未完成的新中间态；切换完成必须移除过时生产分支，无兼容层。所有宣称限固定工程，后续恢复/独立F job按新增衔接验，不重旧矩阵。
