# 维护Agent整体中断重启｜S4补验工作单

2026-11-29。状态：合成S4补验通过，见acceptance.md、receipt.json及independent-review.md。仅合成隔离，旧demo/核心已成功功能不重跑，不进S5。最新连续巡检demo作为前态。临时根 `_tmp/obsidian-market-zone/20261129-agent-restart`，持久证据本目录与SOP。

## 新增实现与计划

保留既有scan/stage/accept/rollback，不改其行为。新增 `scripts/obsidian_market/recovery.py`：`refresh_job(root, job_id)`只在冻结输入/规则仍一致时按实际当前页生成带replaces_job的重审任务，未变则复用，不代Agent挑段；`resume_approved(root, proposal_id)`只执行隔离操作者已给准确proposal hash/selection的授权，逐页基准仍由accept检查，留mtime/hash恢复证据。新差异仍须另审，不继承旧批准。stdlib足够，无依赖/兼容层。

- [x] 冻结来源/三页/代码/白名单和盲评。新增合成C1为设备进场、仍施工；C2为建设完成进入试生产，未商业投产/达产。平台只逐件投递。
- [x] recovery工具先失败测试后最小实现，测试临时物只本任务根；核心旧34项不重跑。
- [x] 旧Agent A 自主发现C1并生成原决策。stage helper在proposal JSON落盘、journal前暂停；实际interrupt_agent终止A上下文，并停止该暂停helper（核PID命令行）。冻结该断点，原件不动。
- [x] 全新fork-none Agent B仅获运行根/合同，从scan.pending自行定位原job和草案，独立核来源/目标/理由后复用原proposal ID补完预览，不能从主Agent获目标或答案；主Agent另审采纳。
- [x] 正常入口再投C2；B自行发现并预览。原批准选择存在两页时，隔离操作者先写一页后停（accept interrupt_after=1），实际interrupt B；停后追加未写页手写并持久化原提案准确批准。
- [x] 全新fork-none Agent C自行检查journal/页面/批准。调用resume_approved只对原批准续办，成功页不重写、手改页冲突；自己refresh_job并作新判断/差异，手写保留。新差异主Agent另审，完成后C才将旧部分提案job明确superseded。无用户逐件消息或主Agent指定目标。
- [x] 独立复审：两次真实Agent中断、新身份/无继承上下文、同job/proposal复用、重审血缘、已写页mtime/hash未变、未选页/历史/来源/手写不覆盖。封存后清理本任务临时副本。

白名单：工程仅新增recovery.py及tests/test_obsidian_market_recovery.py；本目录fixture/gate/验收脚本与证据；Agent只读本run区数据/工具、写runtime内自身原回件和预览；不得改approvals、旧决策、长期页或来源，只有工具在已批准范围可写。真实Vault/DB/实验室/新闻路由/系统调度均禁。

## 盲评（不给维护Agent）

C1应形成有根据的设备/施工阶段增量，不提升为投产或行业反转。C2应修订资产及产业页中仍称施工的项目阶段为试生产，并明确未商业投产/未达产；不强塞市场页。若实际自主提案不足两页，不人为凑第二页，应补合格输入或如实未验。本例在两页实际提案形成后才选一页已写/一页未写作故障位置，选择不回填模型答案。

A断点必须新Agent自行找到未完成原预览，不能root转抄完成。B断点必须C核已写/未写/手改的真实版本，不能重发完整旧操作覆盖。原审批只对原proposal有效，新baseline差异不能自动获批。所有来源版本、撤回/更正与2025待核历史保留；旧页完整前态可回读。重启指整个维护Agent任务/上下文被实际中断后新建，不冒称模型供应商或操作系统重启。
