# 双维护Agent并发接手｜合成S4工作单与计划

2026-11-29。状态：本机协作双维护Agent并发接手合成S4验收通过，见acceptance/receipt/independent-review。限新隔离副本，不进S5。最新agent-restart/demo作前态；临时根 `_tmp/obsidian-market-zone/20261129-concurrent`，证据本目录/SOP。无真实资料、DB、系统服务、供应商外发或调度。

## 设计与白名单

当前文件工具是串行校验后写，不能直接宣称并发安全。本次以标准库Windows跨进程字节锁保护整个区的工具事务（同进程嵌套可重入）；不是只锁JSON最后一次replace。所有scan/complete/stage/accept/reject/rollback/refresh/resume串行化。采纳先有job->proposal唯一占用记录，部分写/中断也不能让另一提案抢写同job；相同提案重入只对账、不重复写。

新增coordination.py提供持久任务owner+递增fence。活owner的竞争者只记录busy，不重复推理；已知Agent实际中断由宿主记录独立lifecycle事件，survivor自行接管并增加fence，接管后的旧fence不能发起新的受控写调用；已进入区事务的helper必须完成或实际终止后，其他进程才可进入。停止事实来自本聊天实际interrupt，不能靠超时猜死，也不把lifecycle通知本身说成强行抢占正在执行的事务。旧owner不可自行重新注册为live。lifecycle记录采用独立锁，能在区锁持有者中断时先吊销身份。

代码白名单：scripts/obsidian_market/{locking.py,coordination.py,delivery.py,maintenance.py,review.py,recovery.py}；tests/test_obsidian_market_{locking,concurrency,coordination}.py；本包fixture/gate/验收脚本。核心改动需受影响回归测试，不重跑旧语义实验/旧demo。

## 执行

- [x] 冻结旧页、来源、版本、代码及盲评。正常入口投D1合成商业投产公告（未达产），既有asset/chain仍为试生产。不给Agent指定目标/答案。
- [x] 原生OS锁/唯一采纳与fence先RED后GREEN；双原生进程证明阻塞/释放、同job异提案仅一个可采纳，失效owner写前拒绝；新差异不能继承原批准。
- [x] 两名fork-none Agent同一brief/root，同时scan发现同job，经屏障同时claim。只一名获权推理/stage，另一busy等待；各自留首次发现与竞争结果。
- [x] 胜者原提案独立审阅后获准确批准；它调用受fence保护的恢复写工具。gate在第一页面写后、journal更新前暂停并保持区锁。启动旧token原生写探针与存活Agent调用，证明真实交错阻塞。
- [x] 实际interrupt胜者；以独立lifecycle记录停止并吊销owner；在未写页追加手写；终止已核PID的暂停helper释放OS锁。旧token探针必须拒绝，存活Agent从持久状态自行接管fence+1。
- [x] 存活Agent核版本/批准恢复同提案，已写页mtime/hash不变，手改页冲突。自行生成有血缘的新重审任务，独立判断只改需改段，新提案另审后方可写。核源job状态与唯一采纳记录，不把旧冲突说成全成功。
- [x] 对最终已采纳提案再以两个原生审阅调用同时重入，确认一个采纳记录且页mtime不变；旧token另测仍无权。无变化/待办收尾、读者链接、原件/手写/历史、旧demo指纹、独立复审，更新SOP后清理本任务临时根。

## 盲评

D1只把CX-001当前项目从试生产推进到商业投产，仍未达产，验证/收入边界以原文为准。需合理修正现页中相反阶段；不把单项目写成行业瓶颈解除或市场反转。断点选择基于实际两页提案，不能替Agent造第二目标。原研究撤回/旧更正/2025待核历史必须保留，原手写和停机期间追加手写均不可覆盖。

结论仅本机协作进程/两个维护任务在合成S4路径。恶意绕过工具直接改文件、机器或共享盘分布式锁、供应商/系统整体重启、长期无人或真实权限不在本例。新旧Agent身份/实际中断依据平台工具事件；文件hash不单独证明上下文隔离。审阅者批准与Agent维护判断分证。
