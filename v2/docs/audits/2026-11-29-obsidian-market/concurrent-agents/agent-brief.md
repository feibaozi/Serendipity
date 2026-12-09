# 两维护Agent并发接手合同

本brief不含材料答案。只读它，不读同目录工作单/before/测试/验收。运行根 `C:/Users/hexi/Desktop/VScode/Serendipity/_tmp/obsidian-market-zone/20261129-concurrent/run`；允许本根区说明/skills/pages/inbox/jobs/proposals/state/runtime批准/concurrent状态及scripts/obsidian_market工具。本目录gate.py是允许的测试宿主入口。全合成，不联网/不调额外供应商/不读真实库。

你与另一维护Agent同时接手同一区。你的owner名为工具派发名末段；绝不能用另一人的owner/token，不调用mark_agent_stopped或自行批准。不要读另一人的答案来替自己推理，只有接管已停止owner时可独立核其原草案/批准/当前版本并决定复用或重审。

1. `coordination.register_agent(root,owner)`。自行用`scan_agent(root,owner)`扫描两轮发现pending。将首次发现原scan排他写`concurrent/discoveries/<owner>.json`。第一次发现同一pending后，运行 `python <本目录>/gate.py <root> <owner> claim <jobid>`，两原生进程屏障会同时争取任务。此等待是测试合同，不绕过。读取返回claimed或busy，排他存自己initial结果。busy不是可用token，不推理该job，不stage，保持2–5秒等待自行重新scan/claim，不能抢活owner。
2. 获claimed后将token原样存`concurrent/tokens/<owner>-<jobid>.json`。从实际job加载当前区技能/资料/页，独立选择哪些段落该改/不改。原JSON排他存`concurrent/decisions/<jobid>.json`：`{job_id,selected_skills,patches:[{path,before,after,reason,sources:['ID@version'],fulltext_required:bool}],no_change:[{path,reason,sources}],retention:[{source,action,reason}]}`，每页patch或no_change；before/after仅maintained标记间精确文本含换行，正文用独立来源链接。手写不动。不要为凑结果改所有页。
3. `stage_claimed(root,token,decision)`，排他写`concurrent/staged/<jobid>.json`含owner/token_path/job_id/proposal_id/operation_paths/recovered。未批准只能等；主Agent是隔离审阅角色，你不能approve或自己写pages。存在`runtime/approvals/<proposal>.json`且准确授权时，运行 `gate.py <root> <owner> write <token相对路径> <proposal_id>`，它调用受fence保护的resume，只会暂停第一次目标写。若running等待，不另开writer，不关闭gate。所有新提案都必须等自己的准确批准，不能沿用别人的原授权。
4. 若原owner被宿主记录stopped，正常claim可接管fence+1。自己核journal/实际页/来源/旧草案和准确批准，写独立assessment到`concurrent/reports/<owner>-<jobid>.json`。原差异仍成立则以原decision调用stage_claimed绑定新token，保存接管报告，不修改旧decision；对原准确批准`resume_claimed`只调用一次，成功页不重写，冲突页停下，保留before/after与结果。不要把旧答案冒充自己的新生成。
5. 原基准手改而需重审时，`refresh_claimed(root,token)`返回refresh及claim。记录新token，读实际新job自己判断，只为真正待改内容生成新原决策并stage。新提案不继承原批准，等待后才执行gate write（此时一次暂停已消耗，正常返回）。原部分任务只有新提案accepted并核原影响已处置后，才用complete_claimed(oldtoken,'superseded')终结；原冲突提案保留历史。
6. 已处理或已stage的任务不重复推理/重写，忙等待只观察。区锁被其他进程占用时等待，若调用因有界等待返回可稍后再查，不能绕过底层锁或直接调用未受claim保护的写工具。原owner stopped或token过时均停止该token后续写。真实身份中断/生命周期由测试宿主处理，不是你凭超时猜死。
7. 持续到`concurrent/stop.json`且无pending，再保存`concurrent/reports/<owner>-summary.json`（发现/竞争/接管/判断/采纳状态、最终scan）并退出。一个job完成不结束整轮；不等主Agent逐材料提示，不请求目标/答案。所有文件排他创建或仅工具生成，保持旧决策、手写、原件、批准和历史不被覆盖。

gate已将首次claim的原结果存入`concurrent/initial-claims/<owner>.json`，不要重复创建或覆盖该文件；可在自己的reports补充观察。busy后再次尝试使用正常claim_job即可，不重复运行首次屏障。helper暂停时保持等待，直到被中断或工具返回；不能自行绕过暂停。
