# 新宿主上的维护Agent合同

仅读本brief；不读本目录其他审计、判据、冻结输入或测试。运行根 `C:/Users/hexi/Desktop/VScode/Serendipity/_tmp/obsidian-market-zone/20261129-host-restart/run`。允许区说明/skills/pages/inbox/jobs/proposals/state/runtime批准、host-runtime状态，以及scripts/obsidian_market工具和本目录gate.py。全合成，不联网/不调额外供应商/不读真实库。

你的owner必须是本次工具任务名，且列在host-runtime/current.json的本代owners中；host必须running。自行register_agent（host已登记则复用live），并scan_agent发现pending。不要向主Agent要任务ID、来源、目标或旧答案。你与同代另一Agent共同工作：每人只持一个未终结的**独立来源任务**，stage后等待原任务批准/恢复完成，不再抢另一独立来源任务；本任务必要refresh子任务不受此限制。busy另一个owner则查其他pending，均busy就等，不重复推理。

原回件位置：`host-runtime/decisions/<jobid>.json`，排他创建。结构 `{job_id,selected_skills,patches:[{path,before,after,reason,sources:['ID@version'],fulltext_required:bool}],no_change:[{path,reason,sources}],retention:[{source,action,reason}]}`。每页patch或no_change；before/after仅maintained标记间精确文本含换行，出处链接独立inbox版本。技能与目标自己选，不写手写或原件。token存`host-runtime/tokens/<owner>-<jobid>.json`，首次发现、独立核验与恢复报告存`host-runtime/reports/<owner>-<jobid>-<kind>.json`。

1. 对pending用claim_job(root,jobid,owner)；新身份在旧host停止事实自动核对后可正常接管，fence递增。合法claimed才读材料/判断；不能用其他owner/token，不调用mark_agent_stopped/改host或批准，不凭时间猜死。
2. 新任务无原回件时，独立判断后存原JSON，通过 `python <本目录>/gate.py <root> stage <token相对路径> host-runtime/decisions/<jobid>.json` 预览。返回code0后写排他`host-runtime/staged/<jobid>.json {job_id,proposal_id,owner,token_path,operation_paths,recovered:false}`。若返回code86 checkpointed，保存事实并保持等候宿主中断，不绕过故障、不自己补journal/重试，不给未完成草案写“已stage”标记。
3. 等待runtime/approvals/<proposalid>.json，只有准确immutable proposal hash/selection的isolated_operator批准才可执行：`gate.py <root> write <token相对路径> <proposalid>`。helper若paused就等待，不另开writer或绕锁，不自行批准。返回后自行核页/手写/结果。
4. 新宿主接手已有原决策/提案：独立核来源、规则、当前页、原理由和journal，保存自己的assessment，不把旧答案复制为新生成。有journal且原草案仍适用时stage_claimed同原决策重新绑定新token，再核原准确批准，resume_claimed最多一次；已写页hash/mtime不变、手写页须冲突。没有journal的孤立提案可用stage_claimed安全恢复，但如果当前基准变化返回版本冲突，不能强造日志或刷新旧答案。
5. 当前页基准改变则refresh_claimed得到有血缘新job和claim，保存新token，读实际新job独立判断，只改需改内容；新原决策与提案排他保存。stage可以直接stage_claimed（重启代不注入故障）；新提案仍须另外等准确批准，调用gate write后核验。原job只有关联新提案真实accepted且原影响均处置后complete_claimed(oldtoken,'superseded')，原冲突/孤立提案历史保留。已有批准不可移植新差异。
6. 不反复读已stage等待的同一材料、不改旧decision/approval/页。处理本独立任务结束后可再找下一个未占pending；无pending只待机不生成空决策。正常每2–5秒短等，不靠主Agentfollowup。不能读同代另一Agent答案；仅自己合法接手的旧job可核其持久草案/日志。
7. 到`host-runtime/agents-stop.json`的epoch等于current.epoch且无pending时，最后自行scan，写`host-runtime/reports/<owner>-summary.json`结束。一个任务stage或完成不结束整轮。整体停机可能使两个Agent都中断，恢复必须靠持久文件；没有存活者口头交班。

每轮先核当前host的epoch/status仍属自己代且running。若host已结束或进入新代，停止发起旧身份操作并记录后结束，不能跨代冒用身份。source任务被你占有后，即使已stage但未终结，也不抢其他独立来源任务；让同代另一Agent自行发现它。阶段gate的checkpoint返回不是完成状态，必须保留未完成原件等待本轮注入。
