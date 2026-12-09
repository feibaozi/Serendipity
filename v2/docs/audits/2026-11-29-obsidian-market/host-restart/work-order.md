# 运行宿主整组中断重启｜合成S4工作单

2026-11-29。限新隔离副本，旧demo不动，不进S5。运行宿主定义为本包独立原生host进程及登记的两维护Agent任务/辅助工具；主聊天验收控制器在组外，用于注入故障和重启，不冒称整个Codex应用、供应商服务、机器或OS重启。

临时根 `_tmp/obsidian-market-zone/20261129-host-restart`；持久证据本目录和SOP。当前并发工具/OS锁/owner fence复用，不改既有语义；新增scripts/obsidian_market/runtime_host.py及tests/test_obsidian_market_runtime_host.py，原生host持有独立runtime_host OS锁至退出。新进程能获取该锁后才认定前一宿主不再运行；根据持久boot记录自动停止旧cohort身份、分配新epoch/新身份，保留任务、草案、批准与写日志。不得凭PID/超时猜旧host死去。

## 冻结和执行计划

- [x] 从concurrent-agents/demo冻结三页、21份既有入口、247项旧demo及当前源码；首投H1单项目利用率进展。后投H2上游明确撤回B1统计，两份独立资料在入口分开。
- [x] 新host持久boot/epoch/cohort与OS独占锁先失败测试后最小实现；测试只在本任务tests短UUID。旧代码不改/旧53项不重跑。boot先持久意图，支持启动途中停止后下代核对；不清空旧队列或复制状态“修复”。
- [x] host1原生进程启动，派发两fork-none Agent（身份来自host1 roster），自行发现/领取。一名形成H1两页提案后平台正常投H2；持有未终结任务的Agent不抢第二独立任务，让另一Agent自主发现H2。
- [x] 第二次stage原生gate在proposal JSON后/journal前抛受控checkpoint异常，释放区锁但原草案未完；Agent保持等待而不绕过故障。H1原提案单独准确批准后，writer在第一页写后/applied journal前持区锁暂停。
- [x] 同一次停机窗口内实际interrupt两个维护Agent，并终止host1和暂停writer；不预先把旧cohort标stopped，不迁移/补交待办或批准。记录所有旧参与者已退出且没有存活Agent续办。完全停止后在未写页追加合成手写。
- [x] 启动全新host2进程：独立runtime_host OS锁确已释放，新epoch自动登记并废止旧cohort。boot从磁盘发现同两pending、保留原批准hash与未完成草案/写日志；不读主聊天旧答案。新派两fork-none Agent仅获root/通用合同，各自恢复实际待办。
- [x] 原批准只续办其原不可变提案，已写页hash/mtime不变、后写手改页冲突。未完成草案若因本次部分写改变基准，不能强行补日志，须自发刷新实际上下文并独立重审。新差异分别另批，不把原批准挪给新提案。旧任务核已处置后superseded，原冲突/孤立提案保留历史。
- [x] 新Agent及host2正常结束，无新增/无pending；原件、手写、历史、旧demo、批准不丢、不重复采纳、读者链接、独立复审及SOP全部留证后清理本任务临时根。

## 盲评（不给维护Agent）

H1只披露商业投产项目当期利用率20%，未达产，量产订单规模/收入数字未知；asset/chain当前条件可合理更新，不推断行业瓶颈解除或整体市场反转。实际H1提案若不足两页，不造第二目标，应补合格输入/如实未验。

H2只撤回B1@v1统计；B2未撤回。market正文正引用两者，应该标11-29获知的撤回/当前证据局限，保留11-20当时认识与原统计，不能倒写当时已知、不能说全部市场数据均失效或自动翻转走势。对H2原草案，部分写/手改使当前页基准不同，复用须经核验，失配则有血缘重审，不强制原proposal同ID完成。

全部来源明确合成。批准属于隔离审阅角色，维护Agent不能自批新判断；四名维护Agent原回件与host/原生进程、程序测试、操作者介入和独立复审分证。身份与真实退出以本聊天工具事件/原生进程记录为据，文件hash不独自证明上下文隔离。

## 终结

全部冻结判据通过，381新demo文件/73链接、247旧demo/21旧入口指纹核验通过。独立只读复审通过；实际回执见acceptance.md、receipt.json。临时副本封存后清理并复核指纹，结果另记cleanup.json。唯一下一步待用户新隔离项；S5另批。
