# 当前版本正式计划：人工确认完成，不启动

日期：2026-11-17。用户已审阅新版计划并明确授权仅提交人工确认；不重新预览、不启动、不调用模型、不重算样本。

## 批准绑定

| 项目 | 核验结果 |
|---|---|
| plan_hash | 526f1072a6e4c855441610e422844134a9ac88788f16d53af6edd607cbf83d22 |
| 新批准ID | 10337626261346749abc2d4477fafdad |
| 课题/轮次 | f278c91a20bd4af58edae78deaad8f2d / epoch1 |
| execution_code_ref | 0d725e0ddfd483daff7440356f4b5993aceb076a372a7420cf2140b53dd054f2 |
| source_hash | 6b14a247eca4cda672fbe6b07fae7a7d8ffff93e0646640152ef6df6ea24747f |
| capability_ref | 79d1cdc544e4aff222fd504a1a00c2e13ce7dac556c0669b66c507ac28597e36 |
| 快照SHA-256 | 97985bbdca284367095959cd096ca5d2a0f0b7fc97e051d139b628dd4cccce31 |
| 固定预算 | 120秒、2GiB内存、256MiB产物、1线程、最多1次启动、0模型、禁止外发 |

提交前完整计划与用户审阅的[新版预览](../2026-11-17-research-lab-u3-current-preview/plan.json)完全相等；来源、原理解来源链、能力、快照、代码指纹及预算全部核验一致。只发1次现有plan-confirmations POST，发前保留[请求标记](dispatch.json)，禁止脚本自动重发；没有提交预览或start。

## 只读核对与保护范围

提交后在8703及5173代理分别GET plan/project/runs，共6次只读核对：plan.current=true、reasons=[]、approval.is_current=true、课题approved；批准execution_started=false，运行items=[]、active_approval_id指向新批准。can_start=true只表示当前批准符合启动前置条件，不代表已运行或本轮授权启动。

[前置记录](before.json)、[批准原答](approval.json)、[验收结果](verification.json)：正式现为2份计划、2份批准、0启动。旧计划及旧批准行完整保留，新批准仅绑定新plan_hash；两份完整计划均不变，课题除status外不变。来源、能力、提案、模型/外发费用许可、原3份模型回执及启动表逐行未变。37份保护文件hash、工作区非数据库文件hash及主库/WAL文件状态不变，未打开业务主库连接；外发仍false，无模型调用/研究计算/新闻路由修改。本轮不重复模型或样本验证。

## 下一步边界

当前仅人工确认完成。若用户后续明确授权启动，应再次核对plan_hash、来源、代码和固定预算，任何变化即暂停，不能沿用失效批准；然后单独提交显式启动。当前不启动，U4真实执行及新产物交接仍未验，不能将既有历史结果或固定回执视为本次执行。隔离预览与新闻播放器继续保留。
