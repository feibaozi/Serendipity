# 研究实验室｜技术失败工单的显式重试入口

状态：施工中。承接当前三包 SOP 与施工历史 §55.236；不改变研究目标、材料许可、正式批准和角色分工。

## 已证断点

真实 A 工单9b1c5ed3…在原60329运行失败前消费了stalled唤醒2afa1b76…。修复contract_source和未定稿续派守卫后，同业务事实仍产生同票，receipt_wakes正确去重，正常92007/PID23440不会再入队。独立完整panel为repairing而非stale，约1.57秒；完整wake生成约1.95秒，无异常。证据见_tmp/panel-wake-profile/wake-result.json。离线直接_advance只证明捕获、准备与发送前投影，不证明真实常驻自动接回。

## 选择

采用成熟任务队列的显式失败任务重试模式。直接改job状态或删wake无法形成正常入口与可追溯记录；用代码hash自动生成新唤醒会把工程变更误当研究事件，且可能反复触发。因此新增本地操作员的技术重试API，作为平台开发者修复后的人工工程恢复，单独记账。当前目标已授权常规修正与集成，不在此请求新的用户研究决定。

## 最小合同

POST /projects/{project}/team-review/jobs/{job_id}/retry，保留router现有local operator与project生命周期守卫。

请求仅含review_version、expected_state_hash、request_id、reason。hash为当前Job.model_dump的规范seal；request_id为64位hex；reason记录未解决问题、本次修复及验收依据。该文字只存工程审计，不外发研究模型。显式调用本身即请求，不增加重复确认开关。

只允许needs_reconciliation。拒queued/running/completed和业务waiting/blocked，核当前开放课题、review、原chain/round、当前本机owner和同范围授权。不得借技术重试恢复用户停止、批准计算或结项。

同一队列BEGIN IMMEDIATE内核当前失败状态指纹，追加job_retry_requests(job_id,request_id,request_document,response_document)，将原row置既有恢复态running并清reason（原消费者即可领取，保持running=True的原票接回与plan恢复分支），保原stage/plan/decision与job/chain/round。请求不允许指定新角色、动作、材料、方法或阶段。同id同文返回原响应，完成后重复也不得重排；同id异文拒绝。

原receipt_wakes、模型票/授权/研究日志保持。重试不生成用户意图、研究source、model consent或计算批准。只排队，调用本身零发送；原常驻消费者按原生命周期接手，发送前仍核当前权限和原票，成功票不重问、已发未知不换号重发。不增加后台自动技术重试循环。

## 验收与真实接回

先红测试再实现。正常HTTP/lifespan固定验收覆盖：旧wake已消费且技术失败；提交retry后客户端离开；常驻服务自动接回；同请求重复及完成后重复不再排队；错owner/review/hash/state及同id异文拒绝；原wake、票与权限保持，正式批准/启动零。

新增API只写原队列，不改变现有consumer语义。优先由一个不启动lifespan的正常本地HTTP客户端调用，让已运行的唯一23440消费者接手，避免第二服务。若实际代码依赖不能如此，先保存并核实原因，不能手动advance替代。真实调用标人工工程恢复，随后团队自身的决定与执行另行取证。

此设计不宣称自动技术恢复或完整研究闭环已通过；原研究问题仍由角色决定，用户关口仍按当前SOP办理。

独立审查修订：初稿拟置queued，实际消费者以running区分恢复，queued会跳过若干原票/plan恢复分支。故复用现_wake的running重排语义，不改consumer，不新增运行状态；API响应running仅表示可被原消费者领取，实际处理仍另取证。当前权限守卫先于幂等命中，幂等命中先于状态/hash CAS。
