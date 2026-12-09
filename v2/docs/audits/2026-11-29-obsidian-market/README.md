# 隔离市场区验收

**最新宿主补验：** [运行宿主与两Agent整组中断重启](host-restart/acceptance.md) · [最新市场区首页](host-restart/demo/首页.md)。原待办与批准保留，未完成提案/部分写入/手写冲突恢复及新差异另审通过；381封存文件、73链接核验。限独立原生host及登记cohort，组外控制器存活，不进S5。

**前次补验：** [双维护Agent并发接手](concurrent-agents/acceptance.md) · [最新市场区首页](concurrent-agents/demo/首页.md)。重复发现、排队写入、一方中断后fence接管、手写冲突重审及同提案双进程重试通过，仍限本机协作合成S4。

**前次补验：** [维护Agent整体中断后的无前文接手](agent-restart/acceptance.md) · [当时市场区快照](agent-restart/demo/首页.md)。两次实际中断、新Agent恢复未完成预览与部分写入、手写冲突重审均通过；仍限合成S4。

**前次补验：** [限时无人逐项发起连续巡检](continuous-patrol/acceptance.md) · [当时市场区快照](continuous-patrol/demo/首页.md)。实际新增、无变化及巡检worker中断自动恢复通过；长期无人、系统/供应商整体重启与S5仍未验。

**前次补验：** [正文正在引用的研究撤回](withdrawal-active/acceptance.md) · [当时市场区快照](withdrawal-active/demo/首页.md)。原demo保持前次封存版本；后续阶段变化见最新副本。

全部资料为合成，不能当真实公司披露或市场数据。设计依据与权限见[工作单](../../plans/2026-11-29-obsidian-market-isolation.md)。

**本轮出口：S4 合成隔离完成。** [打开市场区首页](demo/首页.md) · [逐项验收与未测边界](acceptance.md) · [独立复审](independent-review.md)。34项程序测试通过、25个读者链接可读；未进入S5。

证据分层：`freeze.json` 是运行前冻结输入；`s0-hashes.json` 是初始原文指纹；`agent-*.json` 是维护 Agent 原回件；`run-receipt.json` 是文件工具与隔离操作者的实际调用；`test-results.txt` 是程序检查；`reader-check.md` 是读者演练。固定回执只证明工具接线，不能替代 Agent 语义判断。

工具不导入 V2、不读取业务库、不装调度。平台材料投影合同只接显式提供的单件资料；生产库抽取及真实文件入口尚未接入。

## 日常隔离操作合同

1. `publish(root, material)` 将一份完整资料原子投递成一份 Markdown；三项资料调用三次。`id/version` 稳定，同版不同内容拒绝。
2. `scan(root)` 显式调用同一入口两轮，按内容指纹和完整标记判就绪。每轮先处理 pending job；中断时不要删除 state 或重建夹具。无新输入不生成新 job。
3. 维护 Agent 只拿 job 中的资料、本区页、技能、区说明，自选目标与正文；不提供盲评答案。返回 patches/no_change/reasons/source versions；不允许直接写页。
4. `stage(root, decisions)` 冻结逐段差异与基准，操作者检查后调用 `accept` 选择采纳；或 `reject` 记下拒绝。同一提案不会因巡检重弹。
5. 恢复再次对同一 proposal 调用 `accept`；工具核已写页和未写页。冲突只停该页，需新预览；不要强行刷新基准。回退只在写后版本完全一致时进行。

停用：停止显式执行 scan/Agent/accept 即可，本轮无后台进程。保留 inbox、state、jobs、proposals、pages 一起恢复；只拷贝正文不算恢复完整维护状态。知识采纳和原件处置分开；没有删除或移动接口。

本任务 `_tmp/obsidian-market-zone/20261129` 已在封存及独立复核后清理；所有必要原件、状态和版本已保留在 demo。清理后58项封存指纹再次核对一致，见 cleanup.json。不要重建/覆盖已成功夹具；后续隔离实验另用新的任务子目录。

S5 待单独确定：真实投递根与排除范围、准许来源及传输/模型范围、运行宿主与频率、自动写白名单、审阅入口、原件期限与处置权。未授权前不启用。
