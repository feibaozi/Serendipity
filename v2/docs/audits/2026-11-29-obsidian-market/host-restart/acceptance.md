# 运行宿主整组中断重启｜合成S4补验

状态：实际执行、封存核验及独立只读复审通过。范围是独立原生运行宿主及其两维护Agent任务/辅助工具；组外验收控制器仍存活，不冒称整个Codex应用、供应商、机器或OS重启。不进S5。

[打开市场区首页](demo/首页.md) · [程序化回执](receipt.json) · [独立复审](independent-review.md) · [冻结前态](before.json)

| 判据 | 实际证据与结果 |
|---|---|
| 整组确实退出 | 平台实际interrupt两名旧Agent；核可执行文件及创建时刻后终止host PID20064与持锁writer PID34008。停机时旧生命周期仍live且无ends/1，未靠改状态冒充终止。见cohort-stop-proof.json、terminated-cohort.json。 |
| 全新宿主自动恢复 | 同一持久目录启动新PID55372/epoch2，获得OS独占租约后按旧boot记录废止两旧身份；未迁移、重建、补交任务或批准。host2-start.json与停机快照的两pending ID及四批准文件SHA完全相同。 |
| 未完成提案 | 原proposal已落盘、review journal未建。新Agent自行核原件和当前页，发现基准变动，保留旧草案、不强补日志；形成有replaces_job血缘的市场页新差异，另审后采纳。 |
| 部分写入 | asset已落盘而journal仍writing。新Agent自行核原准确批准并续办一次；成功页SHA和mtime_ns均不变，chain手改触发conflict，未覆盖。 |
| 手写冲突与新批准 | 停机期间只追加一段合成手写。新Agent自主生成chain单页重审，旧批准未挪用；与market新差异分别批准。原/新增手写与所有维护标记外正文逐字保持。 |
| 不丢失、不重复 | 两源任务+两必要上下文重审，共四份原决策；两原任务superseded、两新任务accepted。孤立草案无写意图，原部分写与两个新提案各有唯一adoption。原job/decision/proposal及旧批准字节未改。 |
| 当前判断和追溯 | 单项目利用率20%未被扩写成行业/市场反转；B1撤回另记11-29后记，B2未撤回、11-20历史及原统计保留。73条读者链接全部存在且可读；21旧入口、247旧demo文件和六既有工具指纹未变。 |
| 正常结束 | 两名新Agent均最终巡检无pending并写summary后退出，host2 exit0自动关闭新身份；最终scan无新job/无pending，ends/2保留。 |

新增runtime_host只负责OS宿主租约、持久epoch/cohort及生命周期核对，不生成知识答案、不重建批准。五项不同的新增固定宿主测试实跑通过；补强正常停止时最终pending快照的断言后，仅该用例再验通过，见host-test-results.txt与host-test-metadata.json。既有六工具未改，旧53项及旧语义实验未重跑。测试回执不替代真实Agent判断。

人工介入：冻结/逐件投递两份合成材料，三次准确提案批准（停机前一次、重启后两次），受控断点、批量interrupt、核身份终止原生进程、停机后追加合成手写、启动新宿主/新cohort及终态停止。四名维护Agent均由通用合同派发；新Agent为fork-none，不给job ID、目标页或答案，不转抄原判断。原回件位于demo/host-runtime/decisions，身份独立以实际平台事件为据，hash只证明持久完整性。

未验：整个Codex应用/供应商服务/OS重启、分布式磁盘、真实资料与权限、长期无人质量和正式调度。历史2025判断仍缺原始出处，正文明确待核。正式启用仍须用户另定真实根/排除范围、来源及传输模型权限、宿主与频率、自动写白名单和审阅责任、原件期限及处置权。唯一下一步等待新隔离项或单独S5批准，本包不启用S5。

临时根已按绝对父路径/叶名核定后清理，已知host/writer均退出；清理后381新demo与247旧demo、源码/测试证据及73链接再次核验一致，见[清理回执](cleanup.json)。
