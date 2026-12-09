# 新同事意见到达后的负责人持续工作

2026-11-28。承接主施工SOP第四包、现team_owner_work及施工历史§55.103。**当前为只读审核后的工程候选，实际首wire缺动作红已取（§55.105），新owner尚未实现。** 本片不处理local-only补料转外发，也不以案例缺材料代替平台施工。

## 1. 已核缺口与选择

team_peer_update_review.pending_sources按真实returned work未见的消息批次发现待审项；现prepare_pending冻结source、initial/targeted、实际new_work、revision和Hold重开原件。原作者新步骤、独立targeted复核及三类业务应用已有。研究负责人仍通过research_team_round的独立review_peer_update future一次交Decision，不能正常先写进度、直接求助、接回后再下判断。team_owner_work的action、activation、business及finalizer仅支持lead/summary/coordination。

选择接现有持续owner机制，保留peer独立业务来源与应用。不新建调度器、咨询机制或兼容发送支路；不先制造拒件/Hold才获得多轮权限。相比之下，保存summary后重开completed job还缺合法角色研究触发及权限闭包，stalled也仍需独立owner适配；二者保留后续，不能因本片通过就声称齐全。当前summary域已能对不同实际facts选择下一episode，不等于正常已完成job可自动重启。

## 2. 业务身份与来源约束

- 一个peer业务episode由本题version、真实source批次、phase、实际new_work_id及对应revision/reopen原件绑定。initial完成请求修订后，其owner不重置；原作者实际新work到达才产生独立targeted owner。之后再次修订同理。
- source原消息批次冻结。后来的helper答复属于负责人自己的实际输入与证据，不自动加进原source或代旧作者读过；不修改旧work、旧消息ack或旧回件。
- 初始化不得调用旧prepare只为造一张永不发送的review_peer_update票。新owner的request/receipt/application必须显式有自己的原件；旧review/repair票仅按真实历史getter核，不迁写producer或原授权。
- owner输入由实际business来源、本人进度、此前步骤及实际helper原件组成。若RequestRevision的focus/decision_use送回原角色，refs必须显式覆盖完整owner input scope，目标必须获准接收完整来源。不能以旧business材料替代扩大后的输入，也不能缩refs洗宽意见。缺许可安全退本人；不自动申请用户扩大材料。

## 3. 具体候选接线

新增具体peer owner adapter（文件名/interface待复核冻结），沿现模式提供select_episode、require_origin、business_request、require_business_request、receive_continuation及require_owner_review。复用现任务工作区、owner progress/Ask、协助来源、原票恢复与四执行槽。原peer业务schema及三类应用保留，final才调用ack_peer_updates/request_peer_revision/accept_peer_revision。Hold须保存真实业务收束及条件，不假造dispatch应用或ack。

新业务应用记录保存owner真实8字段receipt指针、确切业务snapshot、完整三键scope及指纹。不能把{business_decision: Decision}原始owner回件伪装裸Decision的review_peer_update producer。research_role_transport现_peer_update_paid_result按repair_binding区分两旧slot，必须新增显式新owner应用原点；同时核_peer_hold_paid_proof、_verify_peer_revision_origin、dispatch getter、summary证据及owner DAG。证明历史actual paid时不能新增prepare/authorize/send。unknown只查原claimed步骤，不换episode。

当前callback和public schema阶段名称也须显式支持新stage；先保现能跑路径，等新正常链接齐再删除过时active发送入口，不长期留fallback。封存历史getter与已发原票的对账职责必须保留，不能把历史数据删除当去兼容。

## 4. 新增正常验收合同候选

只沿原E题形状构造工程协议输入：data实际Ask(observer)带continue后先交旧work，observer由Event延迟、随后真实回信形成未读差集，另一独立角色已交件。首负责人当前合法业务回件仍正常接收，以实际第一wire检查缺少progress/Ask/typed phase业务动作取红，不发送非法新动作制造unknown。

实现后的强绿为正常app lifespan/一次入队、客户端离开：负责人先progress→真实Ask闲置角色→实际helper→本人完整scope RequestRevision→原data同任务新step读更新并交新work→新targeted owner独立审阅→正常summary。原work/批次/旧回件不变，重复通知零重发、缺许可零发送、unknown原票对账；独立工作不被helper等待停住。不得以maintain捷径代替原作者实际修订链。

全部研究取舍由固定角色输出，仅计工程证据；不声称真实自主。永久local-followup fixture已保存summary且external_allowed=False，不能用它制造peer材料或主研究新work。本片所需新工程协议夹具使用原题材料，不能增加研究案例或重跑水位计。旧peer测试使用过时lead/summary入口，只参考结构、不直接重跑。

## 5. 开工前剩余具体决定

冻结actual业务snapshot与owner origin字段、producer/effective_source getter和完整scope应用格式；明确initial/targeted共用哪些typed动作与Hold最终状态、owner proof递归的无环边界。root定单写归属后再取唯一wire红和实现，不能仅改schema宣称可执行。当前先完成§55.103前端“returned先于公共capture”的新增时序复现与修正，旧成功链不重。

## 6. 第二次只读复核补充（接口仍待冻结）

三方复核一致选择peer初次正常审阅。必须先明确以下实际合同，不能把未定接口当已实现：

1. source snapshot应内部从真实pending source组包并持久保存，明确原dispatch/workspace prefix及old/newwork、selected message、revision/Hold原件。不得接caller blob或调用旧prepare造claim。历史require按原snapshot/prefix核；fresh另核实际待审work，不拿当前head重解释历史。活跃owner优先，helper到达改变head不产生第二episode。当前_body虽可复用组包逻辑，require_claim只认旧paid claim，不能不改就当新snapshot证明。
2. 有效结果明确origin discriminator、owner实际8字段receipt、source snapshot binding、完整三键scope及指纹。裸Decision属于业务值，owner真实raw仍是business_decision动作，不改写。合法Hold没有ack/dispatch应用，必须持久保存真实peer-held业务收束作为application，后续reopen定位确切hold；不得假造ack满足owner finalizer。新旧paid证明须明确分支，不能按repair_binding=None猜新结果属于旧slot。
3. RequestRevision进入原作者时，effective_base必须是实际owner完整输入，登记scope里的新意见ref/value/version，再由同任务新step读入；refs覆盖全部实际输入。原Source消息批次不加入owner helper消息。缺权限或已在途下游冲突时退回负责人本人具体安全拒因，不裁材料、不过早maintain-only，也不让开发者改focus/答案。

§55.104新增竞态已修且验收；当前C单写新的peer首次wire探针，只用正常入口、原E形状、合法旧业务回件和真实未读消息构造，保固定回件证据等级。该探针旨在确认实际公布动作，不定义最终实现接口；未取得结果前不宣布产品红。生产仍未新增peer owner。

实际结果：唯一node 67461 exit1/44.05秒，合法旧流程九票全部returned、初次RequestRevision→原作者实际新work→targeted接受→summary/public正常完成。最终只在首peer实际schema缺三个owner动作处红，没有非法新回复或unknown。源场及准确凭据见§55.105；此红确认能力缺口，不能把旧业务链成功当新持续owner已通过。

## 7. 首片具体合同与单写冻结

以下为root在实际wire红及三方具体审核后的工程冻结，不是研究角色选择。peer stage固定为`peer_update_review`，复用现owner_work；原六案和材料权限不变。

### 7.1 source与episode

沿现subject `['team-peer-update-review',version,seal(Source)]`存实际源，不新增队列/claim。接口：

```text
peer.candidate(db,version,source,project) -> None | {source,phase,new_work_id,revision_binding,reopen}
peer.capture_owner_source(db,version,source,project) -> 实际标准row
peer.require_owner_source(db,version,source_binding,current=False) -> 实际标准row
peer.owner_source_scope(db,version,source_binding) -> {materials,source_versions}
adapter.select_episode(db,version,project,source) -> None | {stage_origin,activation,owner_work_id}
adapter.require_origin(db,version,origin,activation=None) -> 实际source row
adapter.business_request / require_business_request -> 与现owner相同参数合同
```

`owner_source`事件保存episode_binding、内部实际pure业务packet及provenance={dispatch_binding,workspace_binding,records:[{subject,binding}]}；packet按现_body结构加自身binding，不带旧claim ticket或producer。manifest仅列实际typed依赖，不从任意64位文本猜来源。episode_binding=seal(['team_peer_owner_episode',project,version,Source,phase,new_work_id,revision_binding,reopen])。origin={stage:'peer_update_review',request_binding:episode_binding}，activation={stage:'peer_update_review',source_binding:row.binding}。标准owner_work_id仍seal([project,version,origin])。

capture内部自行选candidate，写事务重核，只保存首次实际snapshot；存在同episode返回原row，不按新head换包。活跃owner优先。initial已请求修订后永久完成，真实新work及确切revision应用才给targeted新episode；再次修订同理。旧真实review/repair未核清不得借新owner绕票；已返回先按原票收件，unknown只对账，不新增发送。保旧票原件/历史getter，但新active发送仅走owner，不长期保旧发送fallback。

historical require核原row/parent/hash/episode、原dispatch prefix与workspace.view_at、实际work/sent/collect、选定消息、revision/Hold及完整scope，逐项重建真实packet。current额外核实际待审work/未ack/当前来源版本/无saved summary，不用无关helper造成的head变化拒原snapshot。来源capture本身不是paid证明。

### 7.2 业务值、真实结果与application

peer业务仍按initial/targeted的现typed Decision；owner动作增加progress/Ask/业务包装。新adapter `require_decision`必须按phase核业务动作，并核实际owner完整input scope，不能只按原snapshot材料拒合法新helper refs或忽略新输入。RequestRevision.refs enum也按当前owner实际materials给出；所有输入仍须在原许可内。

同peer subject新增事件：

```text
{op:'owner_result',episode_binding,source_binding,
 owner_work_id,owner_step_binding,owner_result_binding,
 status:'accepted'|'hold',decision,producer,input_scope_fingerprint}
{op:'owner_application',owner_result_binding:<上述peer结果row hash>,
 application:{kind:<现三种实际业务kind>,binding:<实际dispatch row hash>}}
```

不嵌完整owner receipt（含application会自引用），不另复制raw。完整三键input_scope独立从source snapshot及实际owner step require_input_scope重建，fingerprint=seal(full3)，真实paid known6.raw仍按原wire，parse后的规范值对owner value/业务decision。不能要求省optional原raw等于typed dump。

owner业务application统一为{kind:'business_decision',binding:peer owner_result row hash}。非Hold还须实际dispatch app＋owner_application关联；Hold只有真实owner_result与owner业务application，不伪造dispatch/ack。顺序为source→真实owner accepted result→peer owner_result→非Hold的真实dispatch→peer owner_application→owner.record_application，整次事务失败回滚。仅内部applying路径可核确切accepted owner且application=None，公开getter必须核齐实际应用；不开放一般性跳过验证参数给caller。

```text
adapter.receive_continuation(db,version,owner_receipt) -> peer owner_result row binding
adapter.require_owner_review(db,version,source_binding,owner_result_binding) ->
 {source_snapshot,receipt,decision,producer,input_scope,result_binding,application,effective_origin:'owner_work'}
```

require_result/require_hold/revision source/dispatch/summary明确区分真实旧票及新owner原点，不把source_binding填成虚构旧claim_binding。targeted沿实际request_revision dispatch row定位确切owner_result，不取latest。Hold reopen定位真实held result，条件和新事实原件保留。模型/来源证明无环：source不依自身owner结果，scope不从app反求，owner finalizer公开校验在实际app落齐后进行。

### 7.3 单写及验收

B单写team_peer_update_review.py、新team_peer_update_work.py、相关新增domain tests；需要workspace/dispatch的真实有效原点衔接时由B一并单写并通知root，不新建并行registry。A单写research_role_transport.py相关owner origin/完整scope/peer paid/Hold/revision proofs与定向新增运输tests。root单写team_owner_work.py、round/worker、前端及文档，处理交叉接口；C单写正常入口新增验收夹具，不改上述生产。

先域原件及实际业务应用，再接运输/owner/runtime并正常入口合验。C承接刚红的唯一wire节点演进强通过，记录最初合法九票红场原样；新强链必须首peer负责人progress→真实Ask闲置角色→本人接回→RequestRevision→原作者实际新work→新targeted owner独立接受→现summary/public，不能只改schema绿。已成功旧链不重跑；高级恢复、Hold重开或其它缺口按实际新增证据补必要接点，不为全排列扩大本片。

## 8. 已观测证明重复展开的最小修正合同

域七节点及运输六节点已过，正常服务尚未验。运输固定十票strong positive耗181.17秒；原已保存green场单次targeted getter只读profile耗11.935秒，两个真实result展开43次、两个source/body各601次、owner输入250次。原59行journal指纹不变，零发送/授权。报告根_tmp/peer-owner-profile/report.json及profile.txt，历史§55.108及后继记录；不为优化重开十票链。

延用现owner私核的scope_memo，增加命名空间peer_source/peer_result键，**只在单次数据库快照/证明调用树内复用已完整核过的historical成功原件**。不加全局缓存、ContextVar、通用registry或新配置。public顶层每次新map＋现_read_snapshot；不跨before_send/授权/事务，也不缓存fresh/current准入。visiting先判环后命中；返回deepcopy，实际caller packet与memo中的原packet必须逐值同。appNone/applying结果不作为已完成业务缓存，写前target和写后public核验保持独立。

具体私核：

```text
peer._require_owner_source(db,v,binding,*,memo,visiting) # historical only
adapter._require_origin(db,v,origin,activation=None,*,scope_memo,visiting)
adapter._require_business_request(db,v,origin,packet,*,current,scope_memo,visiting)
adapter._result(db,v,source_binding,result_binding,*,scope_memo,visiting)
adapter._require_owner_review(db,v,source_binding,result_binding,*,scope_memo,visiting)
```

root owner._require_step/_require_input_scope/_input_parts的peer支路显式传同scope_memo/visiting到这些私核，不经public重新开图。peer source/revision/dispatch内部读回实际result的链也传同map；current每次独立核真实待审work/未ack/来源值版本及权限，不把cache命中当当前许可。运输在同一证明内沿已有scope_memo调用这些私核，发送前仍新顶层核。

分工仍B域/adapter/dispatch、root owner、A transport；先读取原场profile、同步私核签名后各单写实现。新增验证针对实际重复读取、不同public调用/快照不能复用过期状态以及原件篡改，不重域七/运输六成功矩阵；优化后仅读同一已保存targeted原件对比source/result/实际应用与行指纹、记录次数及耗时。随后继续尚未通过的正常服务强链，不把性能改善算新增真实研究自主。
