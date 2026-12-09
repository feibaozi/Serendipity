# 同一协助请求的负责人改派与真实答复

2026-11-27。承接[协助停滞切片 §6、§9](2026-11-27-research-lab-assistance-stalled-cut.md)及[协作 SOP](2026-11-27-research-lab-collaboration-sop.md)。本片同请求改派、真实 PeerAnswer、父采用与摘要已有固定正常及原票恢复；当前回执见 §8，原首红见 §1。目标仍是角色协作的功能自由，不把停止当长期菜单。本文件规定平台合同，不替研究角色选数据、方法、答案或后继研究行动。

## 1. 正常首红与现存断点

[test_team_assistance_reassignment_api.py](../../../../backend/tests/test_team_assistance_reassignment_api.py) 从原 E 形状的正常 lifespan/POST 开始。原 observer helper 回件及本人修订均未纠正引用，真实 assistance family no_progress；父 data 已见原失败，等待同一 request 的新消息；独立 custodian work 保留。

负责人明确选择 replace_task，给完整七字段 new_task、role=challenge、redirects=[]。原决定及两次本人修订都坚持同一未来合法改派，没有被开发者改成 stop。当前 assistance schema/allowed_roles 为 stop-only，拒绝后进入负责人修订 no_progress。

首红 12.65 秒、session 66232 exit1。九张唯一 returned：lead、custodian、data 两张、observer、repair_observer、review_stalled、repair_stalled_review 两张。零新 assistance successor、零 challenge 票、零 summary；父 waiting_input、旧 helper failed。失败为 assert new_helpers，而非缺账单或模型未返回。现场根 `_tmp/sop-p4-assistance-reassignment-red` 及日志保留；固定 usage 输入90/输出180，真实官方调用与正式计算零。

当前具体断点：consultation 原 ask.task_id 固定首 helper；publish_failure、_answer_context、answer_scope、assistance_repair._base 和运输原点均把首 helper 当唯一承办；已有原 failure 又会让新普通答复误走“原本人返修”。不能把首 task_id 覆盖成新 ID、假装 primary successor 或伪造返修票。

## 2. 冻结的决定与新任务身份

沿用严格 StopDecision/ReplaceDecision 七字段 new_task，不另造研究方法菜单。assistance 的 replace 必须 redirects=[]；它处理同一请求承办，不编辑 primary 下游依赖。新角色/目标/完成判据/refs/depends_on/approach/decision_use 由负责人填写。

Source 四字段仍为真实 assistance family/terminal。平台生成新 task_id，旧 helper stopped+replaced_by，新任务仍 kind=assistance、同 request_id/parent_task_id，明确 predecessor_task_id、creator、creator_application、不可变 successor_spec。首单、原 ask、旧 helper、原失败与本人家族、在途父票均不回写。

身份用既有 seal 模式，明确包含 version、原 helper、原 owner claim、有效 owner repair 和完整决定；幂等不得因新通知再建任务。精确重复方案结合真实来源版本/前置成果防空转；程序不靠措辞相似或调用次数判研究价值。

## 3. 单一请求内的承办历史

复用 consultation 原 subject 与当前 state.tasks/workspace，不建新队列，不重新制造 ask。

- 原 view.task_id 继续表示初始 ask 的 helper，不覆盖。
- view 新增 active_task_id 和 assignees，明确原承办与后续承办的来源历史。
- 新增 require_assignee(db,version,request_id,task_id,current=True|False)。current=True 只接受当前承办；False 核该具体承办的原注册及历史应用，不能因后来改派作废旧 paid 原件。
- 初始承办来源是原 ask；新承办来源是明确的 owner 改派应用及其注册事件。返回实际身份、来源 kind/binding 与 creator，不从不匹配的旧 proof 自动 fallback。

返回字段一次冻结为 request_id、task_id、parent_task_id、origin_kind、origin_binding、creator、application_binding、materials、source_versions。初始 creator/application_binding 为 null；新承办 origin_binding 为实际 consult reassignment hash，application_binding 为实际 assistance_replaced 行。view.assignees 为按 task_id 的注册字典，不另存第二份可编辑状态。require_assistance_successor(db,version,task_id) 返回真实唯一改派行 {binding,event}；assistance_successor_identity 用 `seal(['team_assistance_successor',version,old_helper,original_claim,effective_repair,decision])`。

新应用名冻结为 dispatch `assistance_replaced`，函数 `replace_stalled_assistance(db,version,packet,decision,producer)` 返回其实际行 binding；review.application={kind:'assistance_replaced',binding}。原 helper-only stop 保持自己的 assistance_stop 分支，不偷用 stop_binding 表示改派。

同事务依次保存：owner 有效 accepted → 新 workspace item/新 helper 与旧 helper 替代/assistance_replaced → consult `reassignment` → dispatch `peer_reassignment` → owner application。consult 新事件指向实际改派 binding；mirror 指向实际 consult message_id，避免循环 hash。任一写入/校验失败全部回滚。

reassignment 既是明确承办注册，也是父任务业务消息；包含原 request/父/旧新 helper、完整新任务与 creator/source/application、真实 owner 输入 scope。父外发投影沿已实现的 scope 核验：没有 scope 全文，完整自由文本只有来源都在该父本次 scope 内才可见。业务消息仍不是 PeerAnswer，不注册 peer 观测来源。

## 4. 新答复必须以实际承办为原点

answer/failure/repair_answer 沿用已有实际 task_id，派生 mirror 保实际 assistance_task_id，按此身份查明确 assignee 来源；不必把整份 creator 重复抄进每封普通答复或另造 answer op。必要的新合同写入/读取同步改，不补旧记录、不写 migration/fallback。旧封存按原件保留，不能据新 schema 把旧票改写为新承办。

_answer_context、publish_failure、answer_scope、assistance_repair._base 与 summary 的 peer source 校验均调用真实 assignee 合同。新普通 PeerAnswer 只有它自己的该步失败才走本人返修，原 helper 的旧 failure 不能强迫新承办伪造修订票。若新承办自己被拒，仍能保确切新 failure、原 producer 与本人返修；历史 audit 使用 current=False。

有效新答复继续用 PeerAnswer，而不是 challenge 的 primary advice、DataReply 或 developer 拼的终答。source_scope/material_scope、actual work、role/tool/repair paid producer 一一对应。运输在新 role/tool/ordinary repair/action repair/known 各入口核原 paid ask 与 owner paid creator，不能凭本地新任务或承办事件外发。

首片只对 request.answer=None 且尚无 peer:<request_id> source 的请求改派。新承办发布第一份合法答复后可复用既有 peer 地址；不覆盖任何既有有效 source。已有有效答案的多版本替换须另设明确合同，不在本片放宽 add_peer_source 防覆盖。

## 5. 权限与依赖

不扩大原题准入或外发。首片必须在接受 owner 改派、发出新 helper 之前，核新 helper 的完整输入可在原 request/父任务现有合法范围内共享；不能仅核 PeerAnswer.refs 后把基于更宽材料的 finding 发给窄父角色。

本题负责人可设计更宽材料的研究办法，但当前没有“明确扩展已发父任务后继 scope”的已验合同。若改派需要这一能力，拒的是该 owner 分派/共享合同并给明确缺项，由负责人选择可共享任务或提出具体范围变更；不静默截 finding、丢有效成果，或把权限缺口写成数据不存在。更宽父后继范围的执行列未验，不冒称已支持。

packet/repair base 新增 peer_share_scope：primary=null，assistance 为 {materials,source_versions}，由原 request、dispatch_binding prefix 父合法材料及当前 lead 已审范围交集重建；九键 peer_context 不改。schema/require_decision 据此广告实际可选 refs。fresh 核相关当前范围，known 核冻结原件，不把无关 head 当范围改变。

完整 owner 自由文本同样有来源，不能只看其自选 new_task.refs。首片接受 replace 前要求 owner 的全部实际 materials/versions 都在 peer_share_scope，且除自动 _question 外都由 new_task.refs 显式覆盖；由此保证 goal/approach/decision_use/reason 不会把宽 owner 输入洗到窄 helper 或父角色。无法满足时给 owner 明确 material_scope 缺项，保留其研究设计；不代写更窄的答案、不自动扩权限。这一尚待扩展的共享能力不是模型次数/token/费用上限。

new_task.depends_on 只引用已登记合法 primary，不能引用旧 helper、自身、未来 ID 或停止节点；依赖完整材料也须在本次新任务获准范围内。沿既有 TopologicalSorter 检查当前图，并纳入原父当前实际 peer 等待指向新承办的边，拒绝可见等待环；不建另一套 DAG 编译器。执行中后来形成的其他循环仍走负责人协调，第三包余项不借此声称全部完成。

## 6. 父任务与摘要

原 waiting peer 以真正新的 peer_reassignment 或有效 answer.message_id 唤醒一次。父可能先见“新承办尚未答复”而再等待，或直接见到新答复；由角色选择。不得固定要求某个消息竞态次序，也不修改已发 snapshot。原 failure、改派消息和新答复都保留不同身份。

父工作可直接使用新的合法 PeerAnswer；汇总必须核实际新 helper task/work/assignee/paid producer，与首 helper 的失败区别。peer_assistance、workspace add_item 与改派事件逐一配对。父 returned 时仍保原 work、登记待局部审阅；自动局部复核与已有 summary/plan 的重开另片，不靠一个 pending bool 假称通过。

公开状态显示旧/新 helper、同一原请求、具体不同办法、改派与实际回信，不能显示“全部分支停止”。不新增用户批准/启动/结项控件。

## 7. 施工分工与验收顺序

1. 来源/Decision/schema/owner 本人修订域：assistance 明确允许 replace，空 redirects 与真实共享范围、合法依赖校验；primary 原成功项承接。
2. dispatch/consultation/workspace/summary：实际新 helper、承办注册、业务消息、有效新 PeerAnswer、自己失败后本人返修及历史证明。最小域红→绿后释放明确接口。
3. 运输：原 ask+owner paid creator 双重原点，known/unknown、local 假承办零发送和 scope 逐根核验。
4. root 升级正常首红：同题真实入队，owner 选择 challenge，新角色实际 assistance schema/票/work/PeerAnswer→父自然接回→summary。不改 owner 答案迎合旧 stop-only；原作者/旧 helper 不重发，独立成果保留。
5. 只验新增原子/错承办/未知原票/宽 scope 边界，paid-before-intake 恢复与只读前端各补真正新增衔接；不重复成功矩阵、跨题拼接或计固定回放为真实自主。

首个正常改派链通过后，再独立处理父在途、已交件局部复核、其他 terminal stage 及同题待审计划。正式研究计算仍需负责人核对具体计划、用户批准并明确启动；用户才可结项。

## 8. 当前验收回执与保留边界

施工历史 §55.51–54 为实际证据：来源域七唯一新节点、派工/消息/新承办返修等十一唯一新域节点、运输八新节点及最终回件 paid 闭包四增量通过；相关共享回归只在实际改动范围内执行。父收到不同消息但 wait 文本相同的真实新依据已可接回；没有新消息仍不空问。初/新 helper 的统一 wire 明确 parent_task_id。

原正常首红保持 owner 完整改派选择，最终十张唯一 returned、data三，challenge 实际 assistance PeerAnswer→父引用同 request 的 peer 来源→summary/public 成功。实际新 owner/helper 的 paid-before-intake 原票恢复均十票，一次应用/注册/peer source；新 helper unknown 为七 returned+一 unknown，不新建承办、不发 peer/summary。此为固定供应方、同进程维护，不是官方真实自主或真正进程重启。

独立复核发现并实红修复两条未覆盖出站：父 peer 消费需证明最终 PeerAnswer 本身的 ordinary/tool/repair paid 票，负责人独立 summary 也复用该闭包，不以“原 ask/owner 已付费”替代答复原件。汇总旁路反例的父终态是本地工程装配，未伪称正常父交件；修后两个正负例及受影响正常改派链通过。旧 helper 本人返修正常直接回归亦通过。

新 helper 自身再 no_progress 后负责人停止的域链已验证，鲜身份与历史身份按 require_assignee 分开，原 ask.task_id 不写；普通终态 known API 没有扩成任意历史入口。界面仅固定 GET 验只读语义，不拼作真实浏览器研究全链。

剩余：父在途/returned 的完整正常局部复核、服务跨重启全链、宽父后继范围变更、已有有效 peer answer 的版本替换、其他拒件 stage 及真正同题待审计划/用户授权/结果复核/前端交付，均未由本片证明。新 source 接回转到 task_action；不把固定成功、正确停止或拼接片段计为最终目标完成。官方新增调用、样例 worker 与正式研究计算本片均零。
