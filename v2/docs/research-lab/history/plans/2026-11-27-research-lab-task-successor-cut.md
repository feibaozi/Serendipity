# 负责人显式收窄、换办法或改派：单 successor 切片

2026-11-27，只读设计。当前 primary 停滞停止与负责人自身决定返修已见[施工历史 §55.37、§55.39](../2026-11-21-research-lab-construction-sop.md)。本文件不改生产，不把已过 stop/返修节点重跑为新功能证据。依据：[新 SOP §4–6](2026-11-27-research-lab-collaboration-sop.md)、[停滞接回方案](2026-11-27-research-lab-stalled-review-cut.md)、[研究决策手册](../../2026-11-25-research-decision-handbook-v1.md)。原题和案例范围仍仅原 A–F，水位计不重跑。

## 1. 当前实际限制

| 位置 | 已有能力 | 本片缺口 |
|---|---|---|
| `research_metadata_jobs.compile_jobs` | 首单完整 role/goal/completion_criteria/refs/depends_on；平台生成 task_id，local task_ref 转实际 ID；同一 TopologicalSorter 查依赖环。 | depends_on 只查本份首单 by_ref，不能重编整份 first_reply 来追加一个后继；这样会改变原成功任务身份。 |
| `team_dispatch._state` | start 初始化 primary；add_assistance 已证明追加具体任务可运行，task_order 及工作区按具体 task_id 分离。 | 没有 primary successor 的生成/替代/显式依赖跳转事件。原 failed 任务不停止时，worker 仍会扫描其 no_progress 并停 waiting。 |
| `team_workspace.add_assistance_item` / `view` | 同一个追加日志内有 add_item，角色 target 为 task/<id>，原 work 和 source 不覆盖。 | 当前 add_item 的生成/summary 配对只针对 assistance；不能借假 peer request 追加 primary。 |
| `team_stalled_review.Decision` / `stop_stalled` | 负责人有真实 paid 处置，旧 raw 与有效修订分开；只可停确切原 failed 和未派 blocked 后代。 | schema/应用均只接受 stop_affected，没有完整新任务或新授权分派材料范围。 |
| `team_dispatch_summary._packet` | items 已遍历实际 state.tasks，带 role/goal/criteria/depends_on；逐实际 work、source_scope、paid producer 核对。 | item 尚缺 refs 和替代 lineage；add_item 个数严格等于 assistance，新增 successor 会被判来源变化。 |
| summary `_shared_source/internal_check_options/receipt_reuse_options` | 具体 task/work 和 plan_selection 四元组已经存在。 | 仍从 first_reply.assignments 取 refs；动态 primary 会缺项，不得通过把新任务偷偷写回 first_reply 修复。 |
| `team_description_plan` / `team_association_handoff` | 正式计划仍核具体 data/method work、范围与用户批准/启动。 | 两者仍按 first_reply.assignments 查所选任务材料；后继即使完成也不能正确进入原计划链。 |

源码：[首单编译](../../../../backend/app/api/research_metadata_jobs.py)、[动态任务与依赖](../../../../backend/app/research_lab/team_dispatch.py)、[工作区](../../../../backend/app/research_lab/team_workspace.py)、[停滞域](../../../../backend/app/research_lab/team_stalled_review.py)、[摘要](../../../../backend/app/research_lab/team_dispatch_summary.py)、[描述计划](../../../../backend/app/research_lab/team_description_plan.py)、[关联交接](../../../../backend/app/research_lab/team_association_handoff.py)。旧 `feedback` 仍从 first_reply 查 assignment，不能充当本片正常自动改派入口。

## 2. 单个 replace_task 的建议合同

先只支持原 primary 停滞 source 中一个 failed 任务替代为一个完整新 primary 任务，复用 review_stalled 与 repair_stalled_review 的 source、claim、paid 证明及本人返修。当前 stop_affected 保留为另一明确分支，不能混填字段或改为万能自由 JSON。

```text
{
  action: "replace_task",
  reason: 具体说明未决问题、与既往尝试不同的办法及决定用途,
  new_task: {
    role: 已登记职责,
    goal: 非空具体任务目标,
    completion_criteria: 非空具体完成判据,
    refs: 本题负责人有权分派的已审材料键,
    depends_on: 现有具体 task_id 列表,
    approach: 本次具体不同办法,
    decision_use: 不同结果怎样改变下一步
  },
  redirects: [
    {task_id: 原任务的具体未派 blocked 依赖, refs: 负责人明确指定的完整新材料范围}
  ]
}
```

同角色的新任务表示收窄或采用不同办法；换职责表示改派。上述完整字段全由负责人给出，平台只校合同、来源、当前状态和权限，不填固定研究步骤或预设正确数据。approach/decision_use 为冻结合同中的必要结构，并随 assignment 交新角色：同 goal、同资料仍可有不同办法；不能仅凭 reason 换词自动算进展，也不能因 goal/refs 未改就禁止合法新办法。原 target 从 source 中唯一确定，不再允许 raw 自选别题任务。new_task 不接 task_id；内部 task_ref 可以由平台生成，不要求负责人猜尚未产生的 ID。

`redirects` 的窄语义是：只把该 dependent 的**原 target 那一条边**换为本次 successor，其他 depends_on 原样保留；不开放第二套任意依赖编辑语言。负责人不需预知 successor ID。redirects 可为空（没有依赖必须接续时），不得自动将全部后代重连；未选的依赖仍保留其阻塞或由负责人另行处置。每个 redirect 必须直接依赖原 target、从未有派发 binding，并且当前确实由该失败阻塞。

new_task.depends_on 只引用现有合法任务，不引用原被替代任务、自身或未来未登记 ID；在一份实际当前图上加入新节点并替换选定边后，用已有 TopologicalSorter 查环。首片不需要多任务 local-ref 映射或新 DAG 编译器。依赖带来的完整自由文本材料范围仍需核，不把 returned.refs 当输入 scope 上限。

## 3. 身份、状态和原子应用

task_id 冻结为 `seal(['team_task_successor',version,old_task_id,original_claim_binding,repair_binding,flatdecision])`，平台生成、重放可复算。creator 明确为 `{source:原4键,claim_binding:原review,repair_binding:None或实际修订,producer:实际3字段}`。没有系统侧次数上限，但同一已接受决定重复抵达只能得到同一个 successor。不得用新 task_id 绕过原在途票的防重。

原 source task 当前置 stopped 并显式标 `replaced_by`，新任务标 `predecessor_task_id` 及产生它的 source/原 review claim/实际 repair binding/producer；UI 显示“已被具体任务接续”。这样可复用现有终态判据，不先引入一串新任务状态。旧 failed collect、原 family no_progress/Hold、所有工作、角色工作区和发送记录保持原件，不把原错误改写成通过。

新增明确的 `task_replaced`（名称施工时冻结）应用事件，至少包含原 target/binding、有效 source/review producer、完整平台生成 assignment、每个 redirect 的旧 binding/deps/refs 与新 refs/deps。与以下内容同一个现有写事务提交：

1. 负责人原或修订决定 accepted/effective 记录；
2. 新 `task/<successor_id>` workspace item；
3. 原任务停止且附 successor 指针、新 primary 注册和 task_order 安排；
4. 所选未派 dependent 的明确 redirect；
5. application 指向实际 task_replaced journal hash。

任一校验或写入失败全部回滚。先写事件再把自身 hash 填入同一事件会形成循环 hash，应由独立 application 记录回指。原先 stop_stalled 的能力范围不全局放宽；新应用分支独立核本 source 的合法替代条件。

原已在途/returned 的任何任务不改变；waiting_input 即使没有当前网络活动，只要已有派发 binding，也不能按“未派”直接 redirect。未知票绝不能通过停止原任务再创建 successor 来重复同一发送；只有真实业务 terminal source 才能进入本片。

## 4. 权限：负责人可以重新分派本题已审材料

允许的 new_task.refs 是**本次可信负责人 packet 的已审材料范围**，包括本题 seed 及其可核必要派生意见/工具/原型来源；不是原专员旧 refs 的永久子集。负责人本来有权看并分派的材料，可以在新任务中明确交给新的职责。新任务领取时生成新冻结 workspace packet，旧 packet/messages 不回写。

这仍受以下约束：

- 不能超本题原始准入、外发授权、已审 synthetic 材料/必要角色意见；本机路径、原始序列、未经审的用户材料不因 replace_task 开放。
- 依赖新 successor 的完整自由文本回件可能基于其全部已见材料。因此若 successor 更宽，dependent 必须由负责人在 redirect.refs 中明确给足本次合法输入范围；不能只放行其 reply.refs，也不能静默扩大 dependent refs。
- redirect.refs 可扩大至负责人当前有权的本题范围，条件是该 dependent 从未派发。若无法安全共享，则拒这个决定，安全错误回原负责人；不截断证据、不偷换回答。
- current 验新 source/task/redirect 的事实和实际材料版本，known 只核已保存 claim/application 的真实 paid wire、历史阶段原件及当前来源；独立任务新 work 不使已付费原件消失。
- synthetic_prototype、design_preview、capability_diagnostic 和 intent 的用途类型照常逐根检查；新任务或新职责不能将它们升级成真实 data.observed 或正式计划输入。

如用户意图、关键材料或权限真的需要用户决定，由负责人集中问；常规收窄/改派/内部模型调用不逐包请示。正式研究计算仍须具体计划、用户批准和明确启动。

## 5. 最小接口与发送原点

建议 `team_stalled_review.Decision` 用有 discriminator 的两个现有/新分支；新任务字段保持小型严格 Pydantic 合同。首单 TaskJob 和 successor 可共享确有重复的字段/权限边界生成，但不要让 compile_jobs 重编整轮，也不为未实现多节点造新框架。

域提供单个 `apply_replace` / dispatch 应用（最终名称冻结）即可，输入是**已接受的实际有效 review 决定和 producer**，不接受外部调用者自填 `authorized=true`。新任务编译只处理这一个 assignment；已有依赖 ID 和单次图校验沿当前实现。

successor 正常 Provider 发送前应显式核其 creator lineage：对应的原 review 或 repair paid 回件确实提出这个 new_task、实际 application 生成了这个 task_id/完整 assignment、工作区 item 与当前 dispatch 相配。复用 `verify_stalled_review_completion` 的 source/有效 producer 核验，扩 application 的明确 action 分支；不能仅因本地出现一条 add_item 就获得外发能力。最初 primary 和 successor 使用清楚的 origin 分支，不以“旧 proof 不匹配就试新 proof”作 fallback。

`repair_base/schema/safe_errors` 同步支持 replace_task 的真实字段、合法 refs/roles/existing task IDs 和可 redirect 集合；错误不回显非法原值。ownerreview 本人返修的 effective_raw/effective_producer/repair_binding 沿现有链，原决定不覆盖。只换 reason、非法随机 ID 或完全相同新任务不能凭新票算新办法；可对同 lineage 的规范化角色/目标/判据/实际来源/依赖查精确重复。细微措辞是否代表有价值的研究办法由负责人对照完整历史判断，程序不虚称能识别全部语义，也不设固定重试数。

## 6. 摘要和计划必须切到实际任务合同

不要新建第二份 assignments 队列，也不要向历史 first_reply.assignments 追加内容。当前 summary.items 已有实际 task_id/goal/criteria/depends_on/assignment，补 `refs`、替代 lineage 和 creator/application 身份，作为当前任务合同；first_reply 保留原首单历史。

逐项修改当前直接 caller：

- summary `_shared_source`、`internal_check_options`、`receipt_reuse_options` 改读实际 item.refs/确切 work.material_scope 及版本；不能只从原 seed 材料键猜动态 work 输入。
- summary 的 add_item 配对从“数量等于 assistance”改为每个 item 精确对应合法 add_assistance 或 task_replaced 原件，拒绝游离 add_item。
- summary 继续审原 stopped predecessor（标替代历史）和新 successor 的确切 work，不能把新 work_id 记到旧 task 上。未满足原最低交付仍如实保留。
- `selected_pair` 保持 data_task_id/data_work_id/method_task_id/method_work_id 四元组，由负责人明确选择当前返回的合法 pair；同 role 多 task 不按第一个/最后一个猜。
- description/association handoff、design_handoff 的旧 first_reply assignment 查找同步切当前 items。正式方法、来源、计划批准和启动守卫不变；旧已成功任务不因多一个 successor 重跑。

首片可以只走到有据 summary（不强求正式计划）。但不能因为 first_reply 缺 successor 而安全拒绝一次，就声称这条功能闭环已完成；所有正常选源/汇总 caller 仍应同步新当前合同。正式计划选 successor 的实际完整链应另增节点验证，不能用跨题或旧 pair 替代。

## 7. 最小正常红设计（接口冻结后新增，不改生产）

建议新增 `test_team_task_successor_api.py`，原 E、正常 lifespan/POST，仅固定供应方：

1. 负责人首单为 data→method 和独立 custodian；data paid 同结构返修 no_progress，原工作/票保留。
2. review_stalled 的负责人明确选择 replace_task，给**同 role data** 的具体不同目标/完成判据/refs/depends_on，并只 redirect 从未派发的 blocked method。
3. 平台生成新 task_id；原 data 任务停止并指向新任务，custodian 原 work 不动；实际新 data Provider 票、角色自拟回应被原合同校验。
4. method 新请求实际 pending_data 绑定新 task_id/work_id，旧 failed data 不冒充新输入；method 按自身合同交件。
5. 负责人 summary 核旧任务历史、新任务/方法的真实 work 和独立成果，继续对话，不批准、不启动、不结项。

当前 Decision 仅支持 stop_affected；预期新 replace_task 会在 schema/应用处被拒，找实际第一断点记录。不能为了让红跑下去让开发者直接写 task_replaced/补 refs/构造假合法方法。接口由 root 冻结后再落具体新红文件；本设计任务尚未运行这一正常红。

首片同角色接续不代表改派已验。随后新增**换职责**场景，核新角色的真实 schema/职责、原成果和依赖输入；如果改派后的角色不能交 DataReply，method 必须看到其实际类型/限制，不伪造 data 观察或补出 plan_selection。

实际冻结后新增红及状态见 §10；本节保留最初测试设计，不把后续实现预写成成功。

## 8. 后续各 stage 与余项

| stage/来源 | 后续接口原则 | 本片状态 |
|---|---|---|
| primary terminal | 完整 successor + 显式未派 redirect；本题 lead scope 分派，原件不改。 | 已有同职责、换职责正常固定链和 paid-before-intake/unknown；见历史 §55.41–45。真实自主及实际 successor 待审计划仍未验。 |
| task_action terminal | 原角色动作/任务职责可由负责人收窄或改派，但原坏动作 paid 票和已发请求不复活。 | 需该 stage 独立来源适配/正常红。 |
| assistance terminal | 新承办 helper 仍回同一原求助上下文，但其 task_id/creator、消息及有效 assignee lineage 明确；PeerAnswer 合同不换成 DataReply。 | 当前 consultation.view.task_id 固定最初 helper，不能仅改一个字段借 primary successor 通过。需真实父消息/原在途/已交件三类接回。 |
| coordination 决定 terminal | 负责人可对当前合法任务生成 successor，不能伪造角色协调请求。 | 需真正源 case/可编辑事实及新 source adapter。 |
| lead 首答 terminal、无 dispatch | 先合法重拟首单或给有据暂留/退出简报，不为使用 successor 强造旧任务。 | 首答编译、拒因和用户边界另验。 |
| summary terminal、已有成功 work | 负责人明确建立补充任务，旧 summary/plan 版本保留；新审阅再生成新 evidence/summary。 | 不能直接把首片 apply_replace 放开到 summarized 轮次，需局部重开合同和用户已审版本保护。 |

统一的是具体任务合同、来源、权限、paid proof、版本及审阅规则，不是研究方法。角色可以组合已有工具、自拟合成样例、补新方法设计、继续协作；缺算子保留“可设计、暂不可执行”，不把 replace_task 的字段变成方法模板菜单。多人/多分支替代有实际需要再扩单节点合同，先不建设通用编排引擎。

## 9. 必须新增的反例与施工归属

反例：同 role 两任务不串 lineage；错 source/creator/repair/application/assignment 零发送；同 paid 决定重复只一个 successor/item/redirect；跨发送点 unknown 不生成替代；新 task/redirect 形成环拒；旧 target 边已变/目标已派出或 returned 拒；宽 successor→窄 dependent 必须明确合法新 refs 否则拒；本题 lead 有权材料可显式分派而不受原窄 refs 永久限制；非法/新原始材料仍拒；原型多跳不能洗观测；独立 work/current paid 票不变；summary 不挑错 work，计划仍用户批准/启动；缺计量有效回件可入；无新办法精确重复不无限造 task。

归属待 root 冻结：域/Decision/本人返修由一人负责；dispatch/workspace/summary 与 plan caller 由明确单写者分片；运输 creator proof 由运输文件 owner 接；root 统筹正常 future/worker/前端/当前版本。只读设计和未来新增红独立于原成功测试，不回写历史或做兼容层。实际已验/固定工程证据/真实自主/尚未验逐项记录，本文件不将上述设计写成已实现。

## 10. 冻结合同后的首个正常红

新增 `test_team_task_successor_api.py::test_lead_successor_new_approach_redirects_only_unsent_method`，正常服务 lifespan/POST，仅固定末端模型供应方，13.29s 实际红。new_task 含全部八字段，刻意与原 data 使用相同 goal/criteria/dataset；负责人在 approach/decision_use 给不同核对办法，明确只 redirect 未派 blocked method。

真实 7 张不同票均 returned：lead `0e4f2303…`、custodian `bfb26932…`、data `eca9d43b…`、repair_data `9bb85263…`、review_stalled `2d75841d…`、repair_stalled_review `43ec1091…` 与 `9d67589c…`。旧 stop-only schema 拒 replace 决定；两次负责人本人修订仍保持同一份未来合法 replace_task，没有人工改成 stop 绕过。

最终 job waiting，reason=`stalled_review_repair_wait`。primary no_progress `08e5c59a…`；负责人修订先 rejected `83aa98cb…`，后 no_progress `be3bb6fa…`。custodian work `97edc811…` 已 returned，data failed、method blocked，successor 为零；在 `assert len(successors)==1` 取红。没有正式计算、没有替用户结项。

隔离原现场 `_tmp/sop-p4-task-successor-red` 保留，进程 6961 已 exit 1。B/C 随后按此合同开始生产施工；本回执仍是红，不是已实现证明。已冻结 `require_successor(db,version,task_id)` 返回真实唯一 task_replaced event row，域核完整 assignment/workspace item/accepted application，运输再核 creator 的实际 paid owner/repair；不凭本地 add_item 发送。

## 11. 当前切片回执与承接

历史 §55.41–45 为当前结果：同职责后继、换职责 ProcessNote、实际 method 依赖接回、摘要、真实 paid creator 运输及同进程原票恢复已有固定供应方正常证据；只读前端区分候选与实际处置、原/后继身份和不同办法。原 task/首单/旧票不改，new_task 实际为七字段，§10 的“八字段”是历史计数笔误。原正常红现场在取得绿并写历史后已按确切根 _tmp 路径清理，原红回执保留本文及施工历史。

零成果时现也可以在真实负责人停止后用原 Summary 交未决汇总，不制造 data/method pair 或退出决定。observer 工具增量只验能力发现续答，不代表其实际运行合成样例。以上不含真实模型自主决定或正式计算；不得拼成完整正向研究闭环。

首片 new_task.depends_on 限既有 primary；实际 successor 进入具体待审计划、其他 source stage、已交件后的局部复核及第三包余项均未完成。下一独立来源切片为 assistance 真实暂留/无进展交负责人及父消息接回，不将 helper 改名为 primary 来套用本片。
