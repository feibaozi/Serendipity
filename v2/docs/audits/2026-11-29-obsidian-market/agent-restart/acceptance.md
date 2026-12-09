# 维护Agent整体中断后恢复｜合成S4补验

**状态：维护Agent任务/上下文整体中断后，新Agent无前文恢复的合成S4补验通过。** 两次实际中断、恢复判断、程序核验及[独立只读复审](independent-review.md)完成。新根从continuous-patrol封存demo复制；旧库不动，不进S5。

[打开重启后市场区](demo/首页.md) · [实际回执](receipt.json) · [A中断断点](interruption-a.json) · [B中断断点](interruption-b.json) · [固定工具测试](host-test-results.txt)

两种断点分证：A在原决策/提案JSON落盘而journal未落盘时实际中断维护Agent；B在隔离操作者采纳一页后实际中断维护Agent，停后为未写页追加手写。接手者每次新建fork-none，不继承前Agent上下文，也不获指定任务ID/目标/答案，靠本区scan.pending及持久记录恢复。

调用身份/实际interrupt依据本聊天原始工具事件；哈希证明原件、原回件及提案存盘后完整性，不将两份相同文件冒充模型上下文隔离证明。新Agent重审自己的判断与旧草案复用分别记证。

新恢复工具只允许原准确批准续办；当前基准改变则生成有血缘的新重审任务，新差异仍须另外批准。固定6项针对测试与真实模型观察分开，不重跑旧34项成功项。6项原输出见host-test-results.txt，被测版本见host-test-metadata.json。

## 实际恢复与差异

| 阶段 | 实际证据与结论 |
|---|---|
| A整体中断 | `restart_agent_a`自主发现C1、生成两页原决策，stage_gate在提案JSON后/journal前暂停。实际interrupt_agent返回running；helper69448随后终止。CIM不可访问，改以自身checkpoint PID、Python可执行路径、创建时刻距checkpoint0.389秒核身份，未提权。 |
| 新B接手 | 全新fork-none `restart_agent_b`从pending独立核来源/目标hash和原理由后，复用同job ac7be4…、同proposal p-14caba…补日志。原决策/提案字节不变，恢复预览期间页hash/mtime不变；未复制一份“新自主答案”。后经隔离操作者另审采纳。 |
| B部分写入后整体中断 | C2正常投递，B自行判断为资产/链页两页差异。操作者批准原提案后accept仅写asset，chain保持pending；实际interrupt B，返回running。停后在chain维护段外追加手写，并把准确原提案批准持久化供接手。 |
| 新C核状态续办 | 全新fork-none `restart_agent_c`自行读取journal/当前页/批准，`resume_approved`仅调用一次。asset前后SHA和mtime_ns精确相同；chain因后写内容冲突，原话/mtime未变，没有盲续写。 |
| 新C独立重审 | 新job 011e92…明确replaces_job=be6ba5…，来源未变、只刷新实际目标基准。C独立选择仅改chain，asset及market不改；新差异没有旧批准，等待操作者另审后accepted。旧部分job由C核验后标superseded，旧提案仍保留conflicted历史，不误报原批全成功。 |
| 不重复与保护 | 2个来源任务+1次因手写引起的必要重审，共3个不可覆盖原决策；A旧草案恢复未重算为新job。已写asset到最终结束hash/mtime未变。原有手写精确保留，停机期间新手写也保留；市场页完全未变。 |
| 历史与出处 | 18份既有入口文件及旧continuous-patrol/demo 109项指纹未变；原N1更正链、R2撤回及11-20当时认识、2025待核历史均保留。57条读者链接实际可读，旧页完整前态另存pre-restart。 |
| 完成与停用 | C在新提案实际接受后自行核页/手写/授权边界、终结旧job；stop后自身最后巡检无pending并写summary。C结束后主Agent再用同入口核无新增/无pending，未并发运行第二扫描器。无系统服务或调度。 |

6项新增固定工具测试与上述真实会话Agent判断、操作者采纳和独立复审分证。既有3工具未改，只新增recovery.py；不重跑旧34项。所有提案原字段与原决策逐项相同，主Agent未转抄或改写模型答案。

## 介入与边界

主Agent冻结合成输入、注入两次实际中断、终止暂停helper；进行3次隔离审阅（含一次部分写）、停后追加一段合成手写及绑定原批准；随后发stop。没有给新Agent任务ID、来源ID、目标页或旧答案。恢复同草案是经B独立核验的复用，不把它冒充新生成语义；C新基准重审则是独立原回件。

所有必要运行记录已封存在demo/runtime、demo/jobs/proposals/state及本目录；原回件中的临时绝对路径是当时位置，以demo下同相对路径查阅。独立复审后清理本任务临时根，旧demo保持原封存。当前判断为试生产、未商业投产/未达产，不是投资或真实企业信息。

封存demo共153项指纹。临时副本清理后再核同一指纹，记录见cleanup.json；最终文档hash另存final-evidence-hashes.json。没有未完成待办，下一步仅待用户选择新的隔离项；S5需单独批准。

未覆盖供应商模型服务/机器/操作系统整体重启、真实来源、长期常驻及多Agent并发。这里的“整体Agent重启”指旧维护任务/上下文被实际终止后，新任务无前文接手。
