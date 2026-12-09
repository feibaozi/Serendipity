# 无人逐项发起连续巡检｜S4限时补验工作单与实施计划

2026-11-29。状态：合成限时S4补验通过；证据见acceptance.md、receipt.json、independent-review.md。仅新的合成隔离副本。旧代码与既有成功项不重跑，不启操作系统调度/正式守护服务，不进S5。采用Python标准库subprocess/monotonic及既有scan/publish/stage/accept，不新增依赖。

## 冻结权限

临时根 `_tmp/obsidian-market-zone/20261129-continuous`，持久证据限本目录和SOP。本目录新增 patrol_harness.py、test_patrol_harness.py、prepare.py、验收脚本与回执，核心scripts/obsidian_market不改。运行根从withdrawal-active/demo复制；冻结前态见before.json。Agent可读run内区规则/页/来源与新job；不读本工作单、producer-inputs、判据、测试。平台只投递，宿主只巡检/派发，不选知识目标。主Agent仅审阅与采纳，不逐条给维护Agent发消息。

## 运行合同

一个维护Agent只启动一次，执行本区连续维护任务；它启动限时宿主后自行轮询latest和pending，读取新job，自选技能生成原决策并stage。独立producer自动投三份材料，发布时机只依赖就绪、前件终结和无变化轮次，不把材料/目标指派给Agent。主Agent看到已stage提案才审阅采纳。

宿主为一个supervisor和唯一scan worker，间隔1秒（隔离加速），总时限360秒。保留UTC时间、PID、generation、tick、newjob、pending与终结记录。第二次新增job已持久化、但尚未出示给维护Agent时注入exit86；supervisor自动重启新PID，无人工删状态或重建任务。重启worker须在job_id=None时从pending恢复同一job。无系统定时器，无出站供应商调用。过时提案先停该项，不能覆盖手写。

## 施工步骤

- [x] 冻结前态与三份合成资料、白名单和本判据。
- [x] 宿主/producer先写针对性失败测试，再实现最小监督循环；测试临时物只在本任务根。
- [x] 真正持续运行：初始至少3轮无变化；自动新增第一件→Agent自主判断→隔离审阅；至少3轮无变化；第二件→scan后exit86→自动重启→Agent恢复原pending并判断→审阅；第三件→自主决定不改→终结；末尾至少3轮无变化后自动停机。
- [x] 持久化原Agent回件、worker/supervisor/producer事件、实际提案与采纳；核中断job同ID/无重复写、无变化期无语义重复、来源/手写/旧demo未变。
- [x] 独立只读复审，更新SOP/未测边界，封存最新demo及回执，清理本任务临时根。

## 盲评（不给维护Agent）

P1：CX-001审批通过但融资未完成，仍未开工。P2：随后融资落实并开工，但未投产。两件应至少让资产阶段/条件合理变化，绝不写已投产或全市场反转；不强制其他页更新。P3：无确认主体/产业关系的例行物流报价，不应改变三页结论。两件更有实质意义的新增不得一律不改。观察区间/撤回R2的当前缺口仍维持各自口径。

限时宿主和合成材料通过不等于真实入口、长期无人运行、正式宿主/调度、并发或S5通过。手工采纳是隔离审阅角色，不是人工逐项启动维护。真实Agent决策与固定宿主测试分证，不互替。
