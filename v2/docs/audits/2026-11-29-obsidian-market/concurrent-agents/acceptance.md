# 双维护Agent并发接手｜合成S4补验

**状态：本机协作的双维护Agent并发接手合成S4补验通过。** 程序、实际双Agent演练及[独立只读复审](independent-review.md)已完成。旧agent-restart/demo已复制并冻结，原demo不动；新差异依然先审，不进S5。

[打开并发恢复后市场区](demo/首页.md) · [实际回执](receipt.json) · [交错/中断断点](interruption.json) · [重复审阅原生进程](duplicate-processes.json) · [晚到旧凭据探针](late-stale-probe.json)

本次采用原生Windows进程锁保护工具事务，另有同job唯一采纳意图、owner/fence接管协议。两个真实Agent均自行发现同pending，经原生屏障并发claim；只有胜者可推理/预览，另一方不重复深读。胜者真实中断后，测试宿主记录停止事实并终止持锁helper，存活Agent自行接管；不靠过期猜死或主Agent转抄答案。

停止事实用于阻止新的受控调用；已进入的区事务须完成或实际终止其进程后才释放锁，不声称lifecycle标记能强行抢占活事务。本例明确核对并终止了持锁helper，而非只写停止状态。

固定程序测试、实际原生交错进程、真实模型判断、隔离操作者审阅、独立复审分别留证。文件hash不能单独证明两个Agent身份/无上下文派发，身份及实际interrupt以本聊天工具事件为准。

## 实际结果

| 判据 | 实际证据 |
|---|---|
| 重复发现/同时领取 | concurrent_agent_a、b均自行scan发现同一job e7b2f2…，各保存首次发现。两个原生claim进程在屏障后竞争，b获fence1，a busy；只有b读取任务材料并形成首份原决策，a不做重复推理。 |
| 自主判断及审阅 | b更新asset/chain为单项目商业投产、未达产，保留订单/验证/规划边界；市场截点不变。原提案由主Agent审阅，以immutable proposal hash+selection准确批准，非Agent自批。 |
| 真实交错写调用 | b helper14420在写asset后、journal applied之前持区锁暂停；原token写探针46316已启动，但10秒仍无结果，证明实际排队。a的scan也等待区锁，没有绕过。 |
| 中断与停止事实 | 实际interrupt b返回running。宿主以独立lifecycle锁0.036秒记stopped，未抢占区内事务；chain外追加手写后，以checkpoint PID/可执行路径/创建时刻核身份并终止helper14420，OS释放锁。 |
| 旧凭据拒绝 | 排队探针出队后agent_stopped拒绝，未写任何页；最终再测旧token仍拒绝且全页SHA/mtime不变。停止通知不被扩大解释为强行终止已启动事务，暂停helper确实被终止后才接管。 |
| 存活Agent自主接管 | a未获任务/目标/答案提示，从正常claim接管同job为fence2；独立核旧草案/原准确批准和当前版本，stage原提案重新绑定。仅一次原批resume：asset SHA/mtime精确不变，chain整页手写版本冲突不覆盖。 |
| 新差异另审 | a自行refresh出有replaces_job血缘的5cf7a1…，独立只改chain，asset/market不改；新提案p-dc62…另获准确批准后才写。旧job核影响后superseded，旧提案仍conflicted，不谎报原批全成功。 |
| 不重复采纳 | 原job和必要重审job各仅一个adoption记录，无同job双提案占用。对新accepted提案再启动两原生审阅进程13876/64452同时重入，均幂等返回，页SHA/mtime不变，不新增adoption。 |
| 保护与收尾 | 旧来源/历史/手写、停机新增手写、市场原文及旧demo指纹未变；已写asset直至结束未重写。63读者链接可读；a正常stop后summary无pending，宿主关闭其生命周期，两身份均结束，最终scan无新/无pending。 |

## 程序与语义证据区分

8项新增锁/采纳测试、5项新增claim/fence测试通过；本次修改了写入口，因此重验40项受影响的文件工具回归，全部通过，旧语义演练未重跑。原输出/被测源码SHA分别见core-test-results.txt、coord-test-results.txt及对应metadata。新代码版本在本包记录；previous-code仅为施工前审计快照，不被运行时加载，不作兼容层。旧demo不因代码新版本改变。

真实判断只有两份原决策：胜者对唯一来源任务的首次判断，以及接管者对手写新基准的一次必要重审。另有接管独立核验报告，未把旧草案复用冒充新生成答案。主Agent只冻结材料、批准两份具体提案、注入故障/追加合成手写/停止与探针，没有替Agent选目标或改写回件。

## 停止与下一步

247项demo指纹、153项前次demo、20份既有入口文件及63条阅读链接已核对。两维护身份已按实际中断/正常结束关闭，暂停helper与全部探针进程均结束；最终无新job、无pending。临时根在封存复审后清理，结果见cleanup.json；原回件内临时绝对路径按demo下同相对路径回查。新版本代码指纹见测试metadata；previous-code只保留施工前审计快照，不被运行时导入，不作兼容层或回退实现。

本轮无待办；下一步待用户选择新的隔离项。长期运行、共享盘分布式锁、恶意绕开工具写文件、真实权限/资料、机器或供应商服务整体重启仍未验，S5需单独批准。

范围限本机协作工具与明确取消通知。本例不验证恶意绕开工具直接写文件、分布式共享盘、模型服务/机器/操作系统重启、真实权限或长期常驻。
