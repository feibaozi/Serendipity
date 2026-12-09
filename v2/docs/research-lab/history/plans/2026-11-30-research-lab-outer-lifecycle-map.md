# 外层生命周期 L0｜现行代码与目标契约映射

2026-12-01 只读核查。作为[外层 SOP](2026-11-30-research-lab-outer-lifecycle-sop.md)附件，不另设当前施工顺序。

## 权威事实与改动边界

| 对象 | 当前权威及入口 | 保留/调整 |
|---|---|---|
| 项目/权限 | metadata.sqlite 的 projects、research_chains、team_model_authorizations、模型账与计算批准/启动 | 保留独立权限，普通调度不能写正式批准 |
| 角色任务 | specialist_rounds 的 dispatch 日志；team_dispatch._state/status | 保留事件重放权威，统一当前状态投影 |
| 负责人工作 | team_owner_work.replay/pending | 复用现有持久 owner-work，不再造待办系统 |
| 派工决定 | team_work_assignment.apply、owner receive/record_application | 已有事务与幂等保护，补生命周期衔接 |
| 汇总工作阶段 | team_summary_work.select_episode | 已能按不同新证据产生新 episode，继续派工后不需先结束 job |
| 执行索引 | team-jobs.sqlite；worker.enqueue/_advance | 项目/review 唯一 job，不靠换版本绕过完成状态 |
| 交件与实审 | workspace work/decisions、dispatch collect、owner result/application | 原件独立保存，版本明确；队列不另设研究结论 |
| 框架执行 | research_team_round._method_sdk_path/_run_method_sdk；method-harness checkpoint | project/version/task/request 绑定；同作者适用退修复用原检查点 |
| 展示 | ResearchTeamReview.tsx 的 job、owner、coordination 多套标签 | L6 从共同调度说明派生，不以 job completed 代替项目进展 |

## L1 的安全落点

summary-only 限制涉及 assignment.scope_protocol/plan/_owner/replay，owner._action_model/_parse/_safe_errors；不能只删一个条件。replay 目前直接构造 summary 和 evidence.items，必须保留真实来源。

负责人签发工作时，从真实业务请求和冻结 dispatch 前缀编译可见任务范围并绑定到 owner packet。新任务的依赖只能引用同批任务或该可见集合，不能把当下全项目任务默认为有权引用。继续通过 owner.require_step(current=True) 与 require_input_scope 检查身份、当前阶段和输入来源。

assign_work 的等待当前依赖 summary.facts 全局准备度。非 summary 派工后应等待该动作实际派出的任务及其交件版本；负责人有独立 continuation 时继续本人工作。后继交件须回负责人实审后才能结束阶段。

派工范围 L1 先覆盖已经准备过任务图的有效负责人工作阶段；首次 lead 的拆题仍使用现有初次派工 business_decision，不制造尚不存在的任务图。L4 再精简强制全量材料；L5 再统一动作字段，避免一包承担全部重写。

## 后续删除/保留清单

- 保留：派工事务与应用幂等、模型运输原票、业务专属权限核验、工具原始回执、检查点恢复、不可变历史证明。
- L2 替代后删除：worker 的 _wake_completed_clarifications/_supplements/_contracts/_contexts 重复队列翻转；各业务合法性证明保留，通过共同事件/就绪消费落地。
- L3 调整：dispatch 对 returned 依赖和 review_pending/peer_revision 审核阻塞的默认解释，明确交件已到与负责人已审两种条件。
- L4 调整：assignment.plan 强制每任务包含完整 materials、bind_scope 默认全量、工作说明中过多历史投影；保留冻结来源和当前权限。
- L5 调整：owner 各阶段重复动作套壳及诊断；不把内部绑定错误交研究角色反复写答案。
- L6 调整：前端多套状态标签与队列展示；保留研究/执行/权限/运输的不同事实。
- L7 检查：现行调用者只走新语义；历史只读审计继续保留，不建立旧运行 fallback。

## 契约落地原则

状态与事件接收表采用主 SOP §3，L1 优先连接已存在的负责人、派工和交件对象。新增统一对象是逻辑职责，不意味着另建六个表。权威事务中保存决定与待办；跨数据库和框架检查点需持久待办幂等确认，不能宣称跨存储原子性。

权限矩阵：领取核当前任务/修订/依赖；外发核实际材料投影/目的地/有效模型授权/账户；合成工具核输入/工具/用途；正式计划批准与启动、项目结项由真实用户关口控制。已付回件优先按原身份接收，不为接收伪造新发送许可。

材料规则：授权可访问集合、任务材料、实际 wire 投影分开；目前全量任务材料约束留作 L4 明确改动。角色决定证据意义，平台只携带确定身份、版本与回执，不替角色选择方法或派研究任务。

## 现场与环境

A 只读核账：59 grants、59 receipts、57 request keys；54 returned、2 rejected、3 unknown。flow_v2_approvals、flow_v2_starts、chain_compute_links 均为零。原 job completed/plan、round_stopped，plan=null、scope=round、closed=false。原方法任务 2c97c9af…有 collect、repair_success 及后续负责人 accepted/application 记录，无需再次消费旧 claim。

两个方法检查点 7eac57cd…/e72b9dc7…仍保存 method_task_binding、method_stage、method_runtime_steps、checkpoints、writes；分别 12/24 个 checkpoints，每库单独 thread_id 与目录一致。读取前后七个 SQLite 文件内容指纹未变化。指纹详情在项目 _tmp/ol/l0-baseline.json，属于工程本地证据，不可外发。

Get-Process 本次未发现 python/pytest/uvicorn；未启动服务。宿主 Python 为 C:\veighna_studio\python.exe，Pydantic 2.13.4、pytest 9.0.3；deepagents/langgraph/checkpoint-sqlite 不在宿主包目录，已有 _deepagents_acceptance_deps 需在测试前核实按需加载，避免改变隔离 worker 的 Pydantic 身份。此环境盘点不是产品测试结果。
