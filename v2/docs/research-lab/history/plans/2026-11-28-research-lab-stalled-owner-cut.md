# Specialist Stalled Owner Implementation Plan｜持续裁决施工草案

**Goal:** 让负责人接到专员真实停滞事项后，能在原事项中持续维护进度、求助、接回意见，再亲自作出并应用具体处置。

**Architecture:** 接现有 `team_owner_work`、协助协议、四执行槽和 `owner_work` 真实producer；停滞业务保留自己的来源快照和实际应用。复用已接入的负责人自身NP事项，不造上级负责人、反思stage、第二队列或通用registry。

**Tech Stack:** 当前Python/Pydantic/SQLite追加日志、ModelAccess、FastAPI常驻worker及现前端；无新增依赖。

---

2026-11-28。**仅施工草案，接口、事件和wire候选均须root审核后冻结；本文件不授权生产实现或研究选择。** 本轮负责人自身停滞正常40117已 `1 passed / 113.07s`、十张固定回件returned：同case无新观测换办法→暂停→晚helper接回→真实publish/data/summary。UI及due尾验仍按当前验收单另记，不在这里提前宣布通过。该证据是固定供应方的工程闭环，不能计为真实研究团队自然自主解阻或完整研究计算闭环。

## 1. 唯一新增行为与范围

当前专员返修后的真实 `hold/no_progress` 能触发负责人 `review_stalled`，负责人也可选择停止、完整successor及明确redirect。缺的是：**负责人处理这个事项时仍只能一次交裸业务决定，不能正常先留本人进度、点名协助、接回后继续。** 不是缺一个新的研究案例或某种固定研究方法。

本片唯一可观察新行为：同一个真实专员terminal事项→负责人持续owner进度/实际求助→本人形成具体stop/replace→沿原业务守卫实际落地。处置负责人若自身NP，走现同owner事项；若据实暂停，保留活跃episode及未决项，不造成果、不关闭课题。一支等待不能阻塞独立就绪任务。

建议第一强链只用primary来源，先跑通最小端到端。业务合同从开始就明确区分primary与已有task-parent assistance；后者的真实应用与共享范围不应临时改成primary，也不能因先验primary就宣称协助改派全通过。

**owner_stage helper自身返修/改派仍未齐。** 不因现代化stalled owner顺带扩这个来源；理由见§6。当前只接真实已存在的primary、task-parent assistance及其task_action family，Source.stage与实际task_kind仍分开。

## 2. 已核调用链及具体差距

以下行号为本草案写入时的源码位置；实施前用函数名重新定位，不将行号当固定协议。

| 位置 | 已实现 | 本片差距 |
|---|---|---|
| [team_stalled_review.py:19](C:/Users/hexi/Desktop/VScode/Serendipity/v2/backend/app/research_lab/team_stalled_review.py:19) `Source`；`:222 _family`；`:298 pending_sources` | 四字段真实family terminal来源；核task_kind、原失败binding；拒把owner NP冒成primary | 来源是业务task事项，不是owner stage activation；须另有真实source snapshot，不能造旧review claim |
| [team_stalled_review.py:103](C:/Users/hexi/Desktop/VScode/Serendipity/v2/backend/app/research_lab/team_stalled_review.py:103) `decision_schema/require_decision` | 原Stop/Replace联合；完整new_task及redirect范围；assistance共享约束 | schema及运行时refs取原packet材料，持续owner新增helper意见后须按实际完整owner scope核 |
| [team_stalled_review.py:373](C:/Users/hexi/Desktop/VScode/Serendipity/v2/backend/app/research_lab/team_stalled_review.py:373) `_body`；`:412 prepare` | 负责人题目/最低交付、任务图、safe_errors、角色意见、peer上下文；prepare实际旧claim/ticket | 新初始化不能调用prepare借一张永不发出的旧票；历史不能用后来current `_body`解释原snapshot |
| [team_stalled_review.py:480](C:/Users/hexi/Desktop/VScode/Serendipity/v2/backend/app/research_lab/team_stalled_review.py:480) `require_claim/_require_editable` | 原件与current准入区分；不改已总结/已推进失败任务；受影响图及共享范围守卫 | 新owner原点必须独立可核；不可因无关helper/head变化换episode，也不可跳过fresh受影响图核验 |
| [research_team_round.py:741](C:/Users/hexi/Desktop/VScode/Serendipity/v2/backend/app/api/research_team_round.py:741) `_receive_stalled_review`；`:756–771` 旧拒件/修订收件 | 实际原slot producer及wire归因；原raw、安全拒因和修订原件均保留 | 当前专用future不是持续owner；新路径应接现owner循环，旧路径保已发票只读发现/收件 |
| [research_team_round.py:946](C:/Users/hexi/Desktop/VScode/Serendipity/v2/backend/app/api/research_team_round.py:946) `active_stalled/stalled_repairs/stalled_claims` | review与repair分别占现有执行槽 | 新任务不得另建调度器；改由现owner pending/prepare及同四槽投递 |
| [research_team_worker.py:603](C:/Users/hexi/Desktop/VScode/Serendipity/v2/backend/app/api/research_team_worker.py:603) stalled待办与known轮询；`:647` repair known | 已发unknown不重发，可只读发现确切returned票 | 新owner未知沿现owner恢复；旧review/repair待核不得借新episode绕过 |
| [team_dispatch.py:1056](C:/Users/hexi/Desktop/VScode/Serendipity/v2/backend/app/research_lab/team_dispatch.py:1056) `_stalled_effective`；`:1184/1223/1262/1309/1358/1404` | primary successor、stop、assistance stop/replace及精确getter | 有效原点仍按旧claim/repair分支；须新增实际owner producer分支，不能把source_binding填成claim_binding |
| [team_consultation.py:224](C:/Users/hexi/Desktop/VScode/Serendipity/v2/backend/app/research_lab/team_consultation.py:224) `require_reassignment`；`:276 require_disposition` | 同rid承办registry及真实父消息，范围可见性投影 | 新owner决定须贯穿creator、assignee、父消息及实际付费证明，不能只更新public文案 |
| [research_role_transport.py:1837](C:/Users/hexi/Desktop/VScode/Serendipity/v2/backend/app/api/research_role_transport.py:1837) stalled completion分支；`:1930` successor原点；`:2403` 起旧Provider方法 | 原专员→负责人原review/repair→具体应用的付费闭包 | 增加真实owner票证明，不把`business_decision`包装raw伪装成旧裸Decision；正常路径替代后清旧active发送 |
| [team_dispatch_summary.py:698](C:/Users/hexi/Desktop/VScode/Serendipity/v2/backend/app/research_lab/team_dispatch_summary.py:698) `_stalled_evidence`；`:660` 相关核验 | summary包含实际裁决及应用来源 | 需显式新有效原点、完整scope/owner receipt；展示不替代独立paid核验 |

现代owner可复用接点：[team_owner_work.py:72](C:/Users/hexi/Desktop/VScode/Serendipity/v2/backend/app/research_lab/team_owner_work.py:72) stage typed动作、`:315 _state_after_result`、`:456 _schema`、`:479–491` business adapter及`:944 pending`。负责人自身NP事实域见 [team_owner_stall.py](C:/Users/hexi/Desktop/VScode/Serendipity/v2/backend/app/research_lab/team_owner_stall.py)，不得再发明一套次数或重试预算。

## 3. Source snapshot与稳定episode候选

### 3.1 复用真实task terminal，不造旧票

保留现Source四键：`stage / request_binding / terminal_result_binding / terminal_status`。`stage=primary|assistance|task_action`定位实际family；能力和应用由真实origin/job.kind决定。初次source snapshot应由域在实际事务中从该family和真实任务图内部生成，不接受caller自由blob，不调用旧prepare造claim。

建议沿现 `team-stalled-review` subject追加明确source事件，单独保存内部组包body、自身binding、实际dispatch/workspace前缀及typed provenance。事件名、字段、episode公式在root审核后再定；**本段不是已冻结wire。** 必要事实至少包括：

- 本题project/version与Source，原专员task/原request binding、actual kind/action_kind。
- 原terminal结果、真实safe_errors；合法Hold意见作为必要角色意见，旧bad raw仅本地比对。
- 原题、真实minimum_delivery、受影响任务及任务图，实际work/progress身份和完整来源。
- assistance的原rid、父原点、原failure消息、实际可共享scope及当前可见性。
- 实际prefix及双向完整typed依赖清单，不从自由文本中的64位字符串猜provenance。

原terminal的actual paid闭包独立验证：普通专员原票、工具实际producer/turn、本人修订的确切paid票及其祖先。source capture本身不产生模型授权或研究计算权限。

### 3.2 同source只建一个持续owner

同一个未处置Source选同owner episode；initial进度、求助、helper返回和独立任务head变化均不能制造第二事项。正在claimed/unknown时只能核原step票。原业务实际stop/replace后episode完成且不重置；后来新的真实专员失败属于新的真实来源，不能仅换系统版本重问旧成功事项。

候选具体adapter可提供 `select_episode / require_origin / business_request / require_business_request / require_decision / receive_continuation / require_owner_review`，沿已验peer/summary模式，不建通用registry。具体签名待root冻结。若需每步更新业务图，应内部保存实际业务snapshot，并在owner step绑定它；不能在finalizer把模型未读过的新facts静默拼入旧决定。

历史getter按当时source snapshot与真实prefix重建；current准入另外核任务仍是确切失败binding、affected图仍可编辑、未总结及材料值/版本。无关任务的新work不应抹掉历史paid原件；但新的依赖/受影响状态冲突必须退本人接回，不能默改决定。

## 4. Owner动作与实际业务应用候选

普通步骤沿现 `task_progress / ask_role / business_decision` 三动作；有真实owner stall context时额外开放已验 `stall_disposition`。第四动作是明确来源下的暂停/退出建议，正常无stall步骤不自动扩schema。

| owner输出 | 实际落点 | 必须保留的意义 |
|---|---|---|
| task_progress | 原owner journal进度及application | 多轮说明未决、不同办法及用途；无研究计算授权 |
| ask_role | 实际owner-parent协助请求、同执行池helper及真实回信 | 回信进入本人完整scope；不伪成原failed专员已读 |
| business_decision stop/replace | 现四类dispatch/consultation实际应用 | 原task/原失败/旧work/已发票不覆写，具体任务由负责人填写 |
| stall_disposition（有实际context时） | 已验同owner事项暂停原件 | paused而非completed，不停止独立成果、不结项、不执行正式计算 |

业务应用继续使用：primary `stalled_stop / task_replaced`；task-parent assistance `assistance_stop / assistance_replaced`。新helper仍kind assistance、同rid、按PeerAnswer交件，不能因角色名变成primary建议书。

新增结果应显式指向真实owner step/result和完整三键input_scope指纹；application指向真实dispatch/consultation行。避免把含application的完整receipt嵌入自身结果产生自引用。可复用peer owner已验的“pure结果指针→实际业务应用→独立关联→owner application”无环模式，但具体event及返回shape须root再审，不先照抄字段。

原业务finalizer必须用实际owner完整input scope验证决定；当前snapshot materials只是它的一部分。新ownerHelper必要意见必须在ref/value/version闭包内，不能送出宽focus/goal/approach却只校旧材料。所有creator、successor、assignee、父消息、summary消费者均核同一实际有效原点，不以本地accepted事件自行授予外发权。

## 5. 完整scope与assistance边界

### 5.1 Primary

负责人可以明确选择本题已审且自己有权看到的材料，原failed专员窄refs不能成为永久研究上限。新successor完整七字段与redirect由负责人给出；平台生成ID。只redirect原依赖边、实际blocked且从未派发的目标；已在途/已交工作不改。

新决定自由文本可能用了全部owner输入。不能只因refs较窄就转发宽内容；需要给目标完整合法scope，或由负责人重新作具体处置。材料版本变了、权限不足或图已冲突时保原回件、安全退本人，不由开发者截断意见或代改方法。

### 5.2 Task-parent assistance

保当前 `_peer_share_scope / require_decision` 的明确共享约束：完整owner输入须在真实可共享父/request范围，除_question外由new_task.refs显式覆盖；redirects为空。新owner helper意见也属于输入，不能忘掉或用原source scope代替。

若动态新意见无法合法进入原共享范围，显示具体差集，交负责人选择本题权限内办法/具体暂停；不要默扩父旧快照，不把“已有材料尚缺平台共享衔接”自动包装成需要用户逐包许可。只有真实意图、关键材料或权限确需用户决定才产生集中user_need。更宽父后继共享若未实现，应明确列未齐，不以固定停止绕过负责人合法改派选择。

父任务收到处置/改派消息时继续现scope可见性投影；隐藏原因不等于给新helper目标/办法的自由文本自动授权。source_scope、assignee_scope、reason_visibility及实际owner paid证明须一致。

## 6. 为什么先限既有真实来源

[research_team_round.py:636](C:/Users/hexi/Desktop/VScode/Serendipity/v2/backend/app/api/research_team_round.py:636) `_role_repairs`对 `_owner_assistance(task)`显式continue；`:631`附近该判据要求 `kind=assistance`且`parent_origin.kind=owner_stage`。既有owner-helper坏回件走安全消息，不等同于已有task-parent assistance返修family。

因此建议首片：

1. 首strong normal选primary真实NP→持续负责人→实际successor/redirect→实际新work/下游/summary，先证明最小端到端。
2. 同一实现保留明确task_kind分支，用最少必要task-parent assistance原点/共享范围/实际stop或replace证明扩它；未有正常实跑的分支列未验。
3. owner_stage helper返修作为后继独立切口，须先有精确原Ask/accepted owner step、失败收件family、本人补正、消息回流及creator权限合同。不能只删除skip就声称可用，也不能把parent_task_id=None假成某个task。

这个边界控制的是已有生产协议接线，不给角色限定研究工具/数据/方法菜单，不构成永久能力上限。

## 7. 必须保留的旧读路与切换顺序

保留原subject、Source、历史raw/producer/授权、`replay / require_claim / require_repair_base / receive / receive_repair`、两种known及原wire重建、paid ancestry和现业务应用getter。

已有claim未知或returned未intake，先原票只读发现并收件；不能另起owner绕过，更不能换账号重发。已成功应用的旧事项不重问；旧rejected及repair terminal债务如何接回须root显式定来源合同，不能静默把新owner当旧成功receipt，或因系统版本变化重发原裁决。

切换顺序：新source/adapter→新owner typed业务与应用→运输paid/current guards→正常服务证明→清无caller旧active writers与Provider主动review/repair发送。历史known、wire及原票intake不能随死发送路径一起删。无fallback/migration/producer改标。

私核沿现scope_memo/visiting，每个public/preflight/真实before_send新map；只缓存同一DB快照中完整historical成功。先判环，再命中；当前准入独立核。含appNone的中间结果不当已完成业务缓存。不要重演peer 601次重复body展开，也不为优化引跨事务缓存或跳来源验证。

## 8. 后续施工与验收草案

所有文件分工为候选，root审核后单写分配；本草案不占生产文件。工程子代理可按下表互不重叠推进。

| 顺序 | 单写候选 | 最小任务与交付 |
|---|---|---|
| 1 | 正常验收agent：新stalled-owner wire测试 | 只末端固定供应方，现代lead/summary owner入口。真实专员NP、独立work保留；旧负责人返回当前schema合法Stop/Replace并实际returned。最后仅断首wire缺progress/Ask/typed业务能力取红。不能回非法新动作造unknown |
| 2 | 域agent：stalled域、新具体adapter、必要dispatch/consultation接点及新domain tests | 实际source snapshot、稳定episode、historical/current分离、新owner有效结果及现四应用。接口可import与core-ready分开发信；先最小原件域红→绿 |
| 3 | root：owner中央stage、round/worker/public/UI | 复用当前四槽和完整owner循环；本人拒因/NP/暂停复用现机制；原legacy只有known/intake。不得新建专用executor或第二queue |
| 4 | 运输agent：transport及新定向paid tests | 原专员真实terminal→source→owner步骤/真实helper→实际决定→successor/parent/summary的付费与scope闭包。缺usage有效可收，unknown原票零重发；无许可/假来源零发送 |
| 5 | 正常验收agent及root | 首真实强链与public/UI；必要paid-before-intake/unknown新增接点随后按实际风险安排，不复跑历史全排列 |
| 6 | 各owner/root | 清确认无caller的旧active入口；追加施工回执及唯一下一步。保持原失败现场/旧授权/封存包不变 |

### 8.1 唯一首强链

只沿原六案之一、优先E的既有工程题形状。负责人固定输出具体任务，工程只构造协议，不代选研究方法。专员原答及本人补正形成真实业务NP，独立工作已经collect；负责人随后：

真实source → progress → 实际点名空闲职责协助 → 真回信进入本人scope → 本人完整replace/new_task/必要redirect → 实际successor工作 → 原下游读确切新work → 当前summary owner交付/public。

原task/失败raw/旧票保留；独立work逐值不变。不得用stop捷径代替固定负责人选择的合法replace，也不得人工add_item/写creator/手工force job推进。角色若自己作有据暂停可验证实际预览，但不能拿它替代本条预定正向应用链。

### 8.2 最小必要反例

- 来源是本地伪terminal或原slot/工具turn/原Ask不符：零新发送。
- 同source已claimed unknown：同owner同票，重复通知不造第二snapshot/事项；returned未intake只读接回。
- 负责人helper后scope变宽，旧窄refs/assistance共享范围不足：具体安全拒因接回本人，不默裁材料。
- 业务请求期间独立task新work/head变化：不改历史packet/重问成功票；相关affected图真冲突才拒应用。
- 本人再次合同NP：现同owner事项可继续/暂停，不递归上级，不因没有新增观测就强迫user调度。
- paused或source应用成功后旧helper/原票迟到：保审计，不覆盖旧成果或重复创建successor。

每项只补实际新增接点，不扩矩阵。真正进程重启与同进程工程中断分开记录；原成功节点不重跑。保固定send与真实ModelAccess路径，不接真实外部模型，不做正式研究计算。

### 8.3 运行、回执与收束

新增测试名称/精确node待root冻结后写入相应任务。示例命令仅说明执行口径，不代表已存在测试：`python -B -m pytest tests/<new_stalled_owner_test>.py::<new_node> -q -p no:cacheprovider --basetemp ../../_tmp/<exclusive-case>`，工作目录为仓库 `v2/backend`。

原handle观察到terminal；有真实进展不按总时长重启，技术unknown不伪failed。每次记录command、handle、exit、耗时、实际票/producer/wire、source/snapshot/owner/result/application、独立work及发布数量；未返回用量/费用记未知，不阻有效收件。0真实研究模型及0正式研究计算单独写明，不把fixed returned票说成实际DeepSeek调用。

失败先保原场，离线定位通用断点、最小修正、只复未过node和必要新guard。成功项不因代码迁移统统重跑。临时脚本/场景/日志只放根 `_tmp` 专属目录，经回执记录及root核准再按真实绝对路径清理；原失败/封存/当前其它agent目录不动。

阶段结束仍分别说明：域固定原件、actual paid固定provider、正常服务、前端、真正restart、真实LLM自主各自验到哪里。正式计划须用户审核批准并明确启动，交付后是否结项仍由用户决定。本片工程通过不补齐owner-helper返修、不补齐post-save自动研究重开，也不构成完整未见题研究计算闭环。

## 9. 参考与冻结前问题

- [peer-owner具体来源/结果与同快照memo合同](C:/Users/hexi/Desktop/VScode/Serendipity/v2/docs/plans/2026-11-28-research-lab-peer-owner-cut.md)：参考已验模式，不能机械改名搬一套队列。
- [owner自身NP同事项处置](C:/Users/hexi/Desktop/VScode/Serendipity/v2/docs/plans/2026-11-28-research-lab-owner-stall-disposition-cut.md)：同claim通道、分类型basis、暂停只消费producing packet已读集合。
- [原stalled业务设计](C:/Users/hexi/Desktop/VScode/Serendipity/v2/docs/plans/2026-11-27-research-lab-stalled-review-cut.md)：Stop/Replace及旧raw/producer保留语义；原历史按时点阅读，不回写为本片已通过。
- [当前交接](C:/Users/hexi/Desktop/VScode/Serendipity/v2/docs/research-lab-current-handoff.md)：施工状态/唯一下一步以root之后正式更新为准，本草案不替换它。

冻结前root需明确：source snapshot与owner origin/activation最小字段；新有效结果/实际应用指针；动态完整scope及assistance共享范围；legacy未结债务只读收件门；第一强链及单写分工。字段未冻前只做只读核对/合法首wire复现，不预先改生产。


## 10. 冻结前证据更新：已有现场缺失与合法业务停滞入口

root在上一片已完成§55.116后重读本草案及实际stalled/domain/owner/summary消费者。C与A独立只读核：历史引用的_tmp/assistance-stalled-normal-red及_tmp/task-action-stalled-normal-red当前均不存在；C另外三旧红目录也不存在。不得依历史记述冒称当前可复验该场paid来源。永久backend fixtures仅local_followup_returned_source.zip带工作区且无specialist terminal。A仅窄查指定前缀149份现存team-review库，尚未找到当前Hold/NP family，不推论全仓绝无来源。历史成功回执保原记述，新增证据强度按当前可读实物分别标，不回写原成功为新验收。

C有一个尚未运行的AST探针草案，用一次有意DataReply越界引用建立family，再合法Hold。已明确这属于工程拒收夹具，不是自然拒收或无异常。root要求暂不运行它，不为取得首normal红新造非法refs，不改原场/TTL/授权、不重成功旧review。现实际旧wire存在性与未处置来源只读核在进行；即使没有可复用来源，也可据源码与新的域协议定向证据施工，不能把找不到旧临时目录变成平台主线停止。

root发现另一条现有正常业务入口：team_dispatch.checkpoint约1506在TaskProgress完全合法时，若与已保存本人progress及wait_basis同值，则拒收“repeated task progress without changed evidence or approach”。research_team_round._collect_raw_reply处理真实checkpoint；_role_repair_stage及team_action_repair._origin按实际保留wrapper产生task_action family。候选为合法continue进度→同进度业务拒收→本人合法Hold→现负责人合法Decision。它与非法引用/缺字段不同，但仍是固定供应方工程场，不是自然自主解阻。C先核实际typed schema/slot/family可行性，root据准确caller再放最小正常探针；本条不声称该路径已运行或已通过。

本次施工顺序据可读实物和合法入口调整，不改研究题、不取水位计、不替角色改方法。下一冻结需记录实际原点和来源等级，不能为保持草案首源primary的字面安排而把task_action/assistance伪装成primary。


## 11. 首合法wire后冻结的实施合同（root，2026-11-28）

本节覆盖前述候选处。首合法进度source的正常53011精准红及原件见施工历史§55.117；七票成功不重问。由现Source task_action/actual primary/task_progress入手，但同一模块从起点明确primary/task-parent assistance；owner_stage helper的返修来源仍未齐，不伪成task。

### 11.1 真实根、稳定episode与逐步业务快照

具体新增adapter为team_stalled_work.py。stage_origin={stage:stalled_review,request_binding:episode_binding}；activation={stage:stalled_review,source_binding:真实owner_source行hash}。episode_binding=seal([team_stalled_owner_episode,project,version,Source])。同Source只有一个未结episode，progress/helper/head/owner自身NP不换它；实际stop/replace完成后不重开旧Source。

沿原team-stalled-review subject新增owner_source事件，保存内部实际构造packet、episode_binding及legacy_debt；packet含原Source四键、原题/最低交付、实际kind/action_kind、原family安全拒因或合法Hold意见、实际dispatch/workspace前缀、完整typed任务/工作/进度及peer共享上下文。不得调用旧prepare借claim，不生成旧ticket/producer。source capture不授发送权。原_source/_family及原历史raw/票/授权保留。

固定根之外，每步business_request由当前真实_body纯组包，随实际owner claim保存完整current_business_request；不新建业务快照队列。加入stage/source_binding/episode_binding/review_version及确切workspace前缀，binding按完整body计算。historical验证按当时dispatch/workspace prefix重建，tasks的顺序和数量必须精确等于该prefix.task_order；不能用packet自报state/binding/deps覆写原job后再证明自己。current只核同Source、当前材料值/版本和受影响图可编辑；独立work/head变化不能使历史失效，相关真实冲突则安全退本人，下一步读取新图。原legacy reader不因新合同改变封存wire意义。

adapter导出select_episode/require_origin/business_request/require_business_request/require_decision/receive_continuation/require_application_target/require_owner_review/owner_records/safe_errors/signature；私核沿已有scope_memo/visiting，public fresh snapshot。中央stage开放原progress/Ask/business，实际owner stall context继续原第四动作；related_work_facts与NP候选必须显式识别stalled_review，不能误进coordination.case_id分支。

### 11.2 实际结果、应用与完整输入传播

新owner business_decision仍用原StopDecision/ReplaceDecision，schema按实际完整owner scope重建refs与合法依赖枚举；依赖枚举须与运行时primary依赖约束一致，不能把新owner helper提示成合法primary前置。require_decision在实际当前business图及完整materials/source_versions上核，assistance另受原peer_share_scope与显式覆盖约束。

owner实际accepted后，写owner_result事件，保存source_binding/episode_binding、owner_work_id/owner_step_binding/owner_result_binding(此字段为中央receipt真实result)、decision、producer及seal(完整三键input_scope)。该新业务行自身hash是后续origin.owner_result_binding。应用仍用现stalled_stop/task_replaced/assistance_stop/assistance_replaced，不造新任务引擎。真实应用后另写owner_application指该业务行和真实app。中央owner application={kind:business_decision,binding:该业务行hash}；内部applying目标核与公开完全应用核分开，仿已验peer无环模式，不开放通用skip-validation。结果行不嵌含未来application的完整receipt。

新有效原点显式effective_origin=owner_work、source_binding及owner_result_binding(业务行)，给出实际owner receipt/producer/完整scope/app。creator、workspace、dispatch、summary及父消息统一沿该原点，不塞claim_binding=None/repair_binding=None、不把源packet假作legacy claim。旧事件保持原legacy claim/repair精确解释。

**primary引用自由度保留。** new_task.refs仍是负责人实际所选引用，不能为程序方便代改为全选。其goal/criteria/approach/use/reason可能依赖全部owner输入，故另传完整input_scope(materials/source_versions/input_origins)及fingerprint。沿replace_stalled→ws.add_successor_item→新job→dispatch→ws.task传递：workspace现scope_refs保存全部input keys；新job存精确完整scope；dispatch visible_refs合入该已证scope并逐value/version核；_dependency_peer_refs.allowed仅对该creator已证来源纳入，不全局放行peer refs。require_successor和初发/tool/repair/known paid统一回核真实owner/result、workspace item、assignment及完整scope，旧first_reply/旧task不回写。

assistance不因该字段自动扩父共享权限，完整owner输入必须位于真实peer_share_scope、new_task.refs按原明确覆盖，redirects仍空；差集安全交本人处理，不能隐去helper意见或裁文本。scope不足不自动造用户关口。

### 11.3 旧已发票优先与明确承接

正常round选源/capture前先经Provider只读legacy_stalled_handoff(source)核原账本；before_send再次fresh核同Source旧债务。方法不发送、不建授权、不把known=None当未发送，不做跨快照权限缓存。domain source记录精确legacy_debt(旧claim/修订/实际known状态及safe_errors/合法Hold和完整证据指针)，由domain核它对应真实旧subject；具体账本状态检测由A负责，不增加通用clearance-token或新队列。

旧claimed若确无attempt、无活动grant或未结协调者，可明示承接；有attempt unknown/在途先沿原票核，返回未intake先原receive/receive_repair。旧known rejected而修订无发送债务可转本人新owner，不必先发送旧repair。修订known rejected/合法Hold/NP按真实evidence承接，已成功应用则不重问。运输层rejected不冒业务rejected；缺usage不阻有效回件。只阻本Source，独立就绪工作继续。历史source核按capture时事实，发送前当前债务独立fresh。新source paid闭包包括原专员/动作/修订及实际旧已发债务，坏raw只本地比对不外发。

### 11.4 单写与最小集成验收

B单写team_stalled_work.py、team_stalled_review.py、team_dispatch.py、team_workspace.py、team_consultation.py、team_dispatch_summary.py及新增域tests；负责source/逐步快照/实际应用/全scope/旧读保留。root单写team_owner_work.py、team_owner_stall.py(仅新stage事实接点)、research_team_round.py、research_team_worker.py、ResearchTeamReview.tsx及文档。A单写research_role_transport.py和新运输tests，含只读legacy gate/新source paid/全scope/真实应用/unknown。C单写新增正常入口test_team_stalled_owner_api.py及真实DTO组件fixture/tests。若需跨边界先发具体函数/ABI，不并写。

先B真实source/逐步snapshot/owner接点域red→core-ready→一条最小域绿，再放A新actualpaid origin桥；A必要绿后C只复未过正常node，固定角色选择progress→真实Ask闲置同事→本人完整replace/明确redirect→真实新work/下游/summary。primary refs可保持负责人选择窄集，目标packet仍证明继承全部实际owner输入。独立已交work不动、旧票不重。具体新正常wrapper出现后原53011旧Stop成功只作历史，不重发旧Source。

需另补最少task-parent assistance共享/实际app与旧债务/unknown守卫，不能只因代码有分支就称已验。最后据实际public DTO核前端与历史source、真实应用/任务链接，刷新零发送，无计算/结项权限。新入口及原历史known核过后才删无caller旧prepare/Provider主动review与repair写入口，保历史wire/原票intake。所有研究选择固定测试输出；真实自主/正式计算/同题全链仍另列未齐。


### 11.5 实施对齐补充

legacy_stalled_handoff实际事实DTO冻结为{legacy_debt:list,pending:list,settled:bool}，fresh legacy_debt=[]。每条实际旧review/repair债务为{kind,subject,claim_binding,ticket,status,result_binding,model_status,safe_errors,hold_opinion}；model_status只表实际unattempted/unknown/returned/rejected，活动grant/观察时间不放稳定debt；pending另为{slot,ticket,claim_binding,reason}。known=None必须查attempt/link/对应exactwire的active grant后才可称unattempted；returned未intake先原收件。源历史核不拿后来账本变化重写旧wire，before_send始终fresh。root新round已删旧stalled/repair future派发分支，仅known-only intake；现job coordinator锁和旧slot在owner_source存在后禁发共同防未authorize的旧并发窗口，不保dead fallback。legacy_debt全旧evidence输入也须纳完整scope。

B新stalled.replay明确只读owner_source以前legacy前缀，fresh owner-only subject返回None；新结果仅team_stalled_work.owner_records/严格getter解释。root旧_records跳None，新public不造旧claim。统一公共stalled_reviews采用binding+origin，与peer同明示legacy或owner_work；接回已承接的同Source旧裁决不重复当活跃待办，原旧prefix/raw/票留域历史。

本次明确redirect的未派child与新successor都继承同一真实决定完整input_scope，refs保负责人原选；task_replaced事件保存实际scope，纯_state只对这些确切对象赋值，getter核精确来源，独立/在途/已交不动。这是传递已准入上下文，不扩大用户材料权限。


### 11.6 Assistance控制消息的typed来源语义

新effective_origin=owner_work的peer_disposition/peer_reassignment保留真实业务source_binding，原统一owner来源不被mirror的旧None覆盖。此字段在该明确control op下为负责人业务来源，不是peer观察来源；ref/work_id/reply仍全None，禁止据非空source_binding注册add_peer_source或当PeerAnswer/work。旧legacy mirror仍None原样。域/运输/父角色投影都按明确op与effective_origin核，新增必要断言必须证明“父可读控制消息、并无新观察或work”。这不扩大共享范围，不给父角色伪造回答。
