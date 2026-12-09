# no_progress后由真实相关成果接回同一负责人

2026-11-27。状态：**十新增域、七新增运输、十二票正常服务链及新接回票两恢复均已通过；首片完成，peer/主动不同办法/其它stage未接**。见[施工历史§55.85–87](../2026-11-21-research-lab-construction-sop.md)。§55.81九票正常红保留。[持续owner身份](2026-11-27-research-lab-owner-stage-work-cut.md) · [本人拒件补正](2026-11-27-research-lab-owner-step-rejection-cut.md) · [同次proof](2026-11-27-research-lab-owner-proof-dag-cut.md)。此为同一coordination阶段的真实新事实接续，不是新研究题，不替角色选后继研究行动。

## 1. 已确认断点及首片范围

正常红session12462 exit1、17.77秒，九唯一returned：两个真实related任务分别在途，method先交激活owner，负责人合法progress无变化重复后实际no_progress；无新事实GET/POST不新增发送。随后observer真实交第二份work，原owner两步/no_progress不变、pending空、无第三票。原Hold/合法progress/no_progress/raw/所有work保留。见§55.81及根_tmp/sop-owner-no-progress-work-test/red。

只接“原case已登记相关任务的真实新work”。不把no_progress改成rejected，不以head/hash/时间流逝/换说法续发，不加调用次数上限。peer新消息、源版本变化、负责人主动不同办法、其它stage另验，不能顺带宣称已接。没有新事实时停止仍应保持。

## 2. 同身份、真实差集与packet

owner_work_id、stage_origin、原activation不变。立即前known结果必须no_progress，parent_step_binding仍精确指它的真实result_binding；repair_context=None。普通步骤增加必需work_resume_context=None；接回步骤为：

```text
{
  from: {step_binding,result_binding,status:"no_progress",safe_errors},
  works: [{task_id,role,work_id,completion_binding,work:<合法意见投影>}],
  purpose: {requirement,impact}
}
```

from只取确切立即前known结果，不发no_progress原raw；若原结果来源是重复合法progress，其先前已accepted进度仍按原prior_progress提供。purpose逐字取原case请求，不编方法/研究结论。work使用既有work_projection去掉source_scope后的合法意见内容，含实际proposal/rendered_text/refs及已读消息；完整work_scope合并到packet实际materials/source_versions，不以refs子集洗窄，也不重复塞入context.work。

completion_binding精确取work_record(db,version,task_id,work_id)['completion']['binding']，是实际dispatch collect/repair_success等完成事件行hash，不能用work_id或workspace事件替代。work_record/work_scope/work_projection复用现team_peer_update_review具体函数，不各造一套。from严格四键step_binding/result_binding/status/safe_errors，不带raw/value/content；重复合法no_progress.raw可能与已accepted进度相同，不以旧字符串一律缺席误删合法prior_progress。

差集相对于no_progress那步packet实际冻结business facts取，不相对最早activation；已经进入原packet的work不能重新算新事实。不要求collect时间晚于no_progress入库：在途时到达但确未进入该packet的有效成果也可接回。候选只读核原case相关task、当前有效work/实际completion，pending和prepare复用同一具体helper，prepare在原写事务重新核后冻结一次。

claimed优先复用原packet/ticket。即使此时第三份work到达也不得替换packet或产生同parent兄弟票；unknown只核原票。当前case被替代/关闭/权限改变不能新发，旧原件历史只读仍可核。

## 3. 原件、完整来源及发送证明

原journal追加新claim即可，但replay的no_progress→claimed必须校work_resume_context.from/parent对同owner立即前known结果，其它状态不接受伪resume。不能改旧terminal行或另ensure新owner身份。require_result成功八字段、require_known_result六字段不变。

input_origins明确增加：

```text
owner_no_progress {owner_work_id,step_binding,result_binding}
related_work      {task_id,work_id,completion_binding}
```

owner_no_progress继承旧步骤完整scope，不发旧raw；related_work从真实work_record/work_scope重建值、版本和completion，不接caller材料/手造work。新context/来源纳入context_binding及packet binding。历史require_input_scope按该步之前的owner前缀与保存business dispatch prefix重建，不能要求当前state仍no_progress，否则完成后旧票会失效。先前已读的源完整保留，版本冲突不得静默覆盖。

每步_input_parts对当前冻结business中的原case各related returned work都构造related_work来源并合并完整work_scope，不只接回那一步才补来源。work_resume_context.works只列相对前一no_progress输入的新事实差集；其它旧相关work虽不重复算进展，仍保真实来源/paid证明。既有成功测试若固定断言旧input_origins列表，仅同步当前合同的新来源，不引入compat或重发旧票。当前TEAM_CONTRACT_VERSION另用新版隔离新packet字段，封存与历史不回写。

运输先核旧no_progress的实际paid原wire/raw/producer，再独立核新related_work的paid最终原票；原activation只证明第一份method，不代证第二份observer。当前business实际纳入的各related returned work也应逐一核真实paid，不以本地accepted work代证；其完整scope同样需要重建并验证。继续复用已验同次owner/scope成功dict，不跨snapshot、guard或未知结果。

## 4. 分工及验收

B单写team_owner_work.py和新增域测试，A单写research_role_transport.py和新增paid guard/恢复测试，C仅升级本片正常红夹具，root负责当前合同版本、必要runtime接线/只读状态与唯一正常合验。无新队列/DB/框架，不为某角色硬编研究方法。

先冻具体helper/输出格式，再域/运输红→实现→新增绿，C只AST等root正常入口合验。正常链最小应为：无新事实零发→真实第二work→同owner新paid步骤实际看到原安全状态和新work意见→负责人给业务决定→原finalizer实际应用→原data继续→summary/public。原九票和所有成果不重，固定决定仅属工程联验；不得手填journal或转抄回件伪造接回。

新增负例包括无关work/head不醒、已读work不醒、错from/旧result/错completion/跨题/伪本地未paid work零发送，source_scope完整继承，claimed/unknown再新work不生兄弟；历史成功后旧packet仍可核。新接回票再补paid-before-intake和unknown两恢复，不拿旧补正票恢复替代。前端只读状态显示实际steps/结果，不加用户批准/启动/结项控制。

原十三票已通过且同次proof片已只读核其DAG，不重发。正式计算仍须负责人具体提案后用户批准并明确启动，结项只由用户决定。真实模型/token/费用/正式计算本片新增零；实际自主、真正重启、peer/不同办法重入、其它owner阶段及完整同题正式交付继续未验或未完成。
