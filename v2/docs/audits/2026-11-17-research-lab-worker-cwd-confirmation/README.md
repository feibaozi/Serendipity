# cwd修复版本正式计划：人工确认完成，不启动

日期：2026-11-17。用户已审阅修复版计划，明确允许仅提交人工确认；有变化即暂停，不启动、不调用模型、不重算，外发关闭并保留原失败。

## 确认绑定

| 项目 | 已核对并确认的值 |
|---|---|
| plan_hash | 94366c795c0d57ab4c184bcafee39d3ac9875cdd7ee2f027a7b267beb59a6cd1 |
| 新批准ID | 86098dcc38ed494c9561fcd08c500d89 |
| 课题/轮次 | f278c91a20bd4af58edae78deaad8f2d / epoch1 |
| execution_code_ref | a773ef8c3372da124805ab8a4b468793e70ce98139b3112a80a75fca57a62ffe |
| source_hash | 6b14a247eca4cda672fbe6b07fae7a7d8ffff93e0646640152ef6df6ea24747f |
| capability_ref | 79d1cdc544e4aff222fd504a1a00c2e13ce7dac556c0669b66c507ac28597e36 |
| 快照SHA-256 | 97985bbdca284367095959cd096ca5d2a0f0b7fc97e051d139b628dd4cccce31 |
| 固定预算 | 120秒、2GiB内存、256MiB产物、1线程、最多1次启动、0模型调用、禁止外发 |

提交前完整计划与用户审阅的[修复版预览](../2026-11-17-research-lab-worker-cwd-preview/plan.json)完全相同；来源、原成功理解来源证明、能力、快照、当前代码及固定预算均核验一致。没有重新预览或更改任何研究参数。

## 提交与只读验收

只提交1次现有plan-confirmations POST，[发前请求标记](dispatch.json)禁止脚本自动重发。新批准仅绑定本次完整plan_hash，未跨计划复用旧批准。

提交后8703与5173代理的plan/project/runs共6次GET一致：plan.current=true、reasons=[]、新批准is_current=true、课题approved；runs.active_approval_id为新批准、can_start=true。**这只是具备前置条件，不表示已经启动，也不构成本轮启动授权。** runs中仍只有旧失败attempt `bb4a332f2d8d44e6937f4452a2b13d97`，属于上一计划，新计划没有运行记录。

[前置记录](before.json)、[批准原答](approval.json)、[验收结果](verification.json)：正式现有3计划/3批准/1旧失败启动。独立研究库仅新增本次批准、更新课题status；三份完整计划、两份旧批准、来源/能力/提案/模型与外发费用许可、3份原模型回执及唯一失败启动逐行不变。原失败目录、原快照和全部既有非数据库工作区文件hash未变；38份保护文件hash及业务主库/WAL大小/纳秒修改时间不变。外发false，模型调用/研究计算0，新闻路由不改；未打开业务主库连接，无全库checksum。本轮没有重复页面、模型或合成计算验收，只核对批准交接。

## 当前边界

修复版本正式计划已确认、尚未启动；旧失败保留，不删除或重开旧批准额度。后续若明确授权真实启动，应再次核对当前plan_hash、新批准、来源、代码和预算，有变化即暂停；仅针对新批准启动一次，不自动重试或重新批准。U4修复版真实计算成功与报告/产物交接仍未验，隔离预览及新闻播放器继续保留。
