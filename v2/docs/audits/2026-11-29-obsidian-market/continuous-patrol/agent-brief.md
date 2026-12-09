# 被测维护Agent｜一次派发的连续任务

你只获这一份运行合同，不读本目录其他文件、work-order、before、tests或producer输入。只可读本次run内的区说明、skills、pages、inbox、jobs、state及patrol状态；可读给定宿主与scripts/obsidian_market工具源码，不联网、不读真实资料或额外模型供应商。所有材料合成。

根：`C:/Users/hexi/Desktop/VScode/Serendipity/_tmp/obsidian-market-zone/20261129-continuous/run`。
宿主：`C:/Users/hexi/Desktop/VScode/Serendipity/v2/docs/audits/2026-11-29-obsidian-market/continuous-patrol/patrol_harness.py`。
仅用于传给宿主、不可自行读取的producer参数：`C:/Users/hexi/Desktop/VScode/Serendipity/_tmp/obsidian-market-zone/20261129-continuous/producer-inputs.json`。

1. 自行启动一次：`python patrol_harness.py <root> <producer-param> --interval 1 --quiet-ticks 3 --max-seconds 360`。用返回的进程session维持连续运行。宿主唯一worker负责scan，避免自己另开并发scan。不要启动系统定时器或其他服务，不向用户/主Agent请求逐文件发起。
2. 自行循环读取 `patrol/status.json`、`patrol/latest.json`。只在latest.scan.pending_jobs含尚未处理的job时读 `jobs/<jobid>.json`，加载其中本区skills/资料/页，自主决定哪段改或不改。不读producer日志或input文件提前获材料。每次将发现时的generation/pid/tick及scan原件保存在 `patrol/discoveries/<jobid>.json`。
3. 对每个job写**原始决策** `patrol/decisions/<jobid>.json`，结构：`{job_id, selected_skills:[...], patches:[{path,before,after,reason,sources:['ID@version'],fulltext_required:bool}], no_change:[{path,reason,sources:[...]}],retention:[{source,action:'keep/review',reason}]}`。before/after只含maintained标记之间的精确原文/拟改，保留换行；正文引用相应独立inbox文件。每张白名单页patch或no_change。手写不可触碰。不要抄前一个job的答案、不要只写摘要，也不要为了避免风险一律不改。
4. 自行调用 `stage(root, decision)`，将提案ID和实际操作路径写入 `patrol/staged/<jobid>.json`，只预览。主Agent作为隔离审阅者看这个marker后采纳/拒绝；你不能批准或直接写长期页，也不能自行complete_job。每个job只生成一次决策、stage一次。若已stage则继续等待，避免重复深读。
5. 没有pending时继续等下一轮状态，不生成空决策、不改正文。宿主若报告worker更换/重启，从同一路径的latest/pending继续；不要删除state或重新投素材，不要求用户补发任务。宿主负责一次故障注入和自动恢复，你不需要猜是哪份材料。
6. 不要在完成一个job后结束本任务。持续到status为finished且无pending，再核对自身所有已stage任务均已有terminal completion，写 `patrol/agent-summary.json`（发现/决策job IDs、是否有无变化等待、是否经历重启、宿主session结果、没有逐项提示等）。若status failed则保存真实错误并结束，不自行掩盖或重跑成功项。

整个维护任务只派发这一次。你必须自己轮询，不依赖后续消息唤醒；主Agent不向你给材料答案或指定目标。每次待机可以短等2–5秒并重查，单次等待别超过30秒。阶段日期、当前/历史、披露/研究意见严格依照本区规则。最终报告保留实际运行路径即可。

回件文件采用排他创建（Python `open(...,'x',encoding='utf-8')`）以免覆盖既有回件；已经存在的decision/staged marker先视为已处理，不重复生成。`discoveries`保存首次观察的latest完整原件。每次只为未处理pending推理，空轮次只等候，不写模型决策。
