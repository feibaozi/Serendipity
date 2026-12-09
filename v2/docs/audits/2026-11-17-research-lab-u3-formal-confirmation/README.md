# 当前正式计划人工确认（2026-11-17，不启动）

**结论：用户已审阅并明确授权确认本份计划；核对无变化后，仅提交一次人工确认。当前1正式计划、1批准、0启动。只读刷新及直连/代理读回均为“计划已确认 · 尚未启动”，外发仍关闭。**

## 确认对象与前置核对

| 项目 | 已核对值 |
|---|---|
| 课题/轮次 | `f278c91a20bd4af58edae78deaad8f2d`，epoch1，当前成功理解及已保存补充未改 |
| 原审阅计划plan_hash | `87eb25e9e0a7acb34a55bc7580bbc9f9352ad9c9dd231d773a0534bb733a97e6` |
| 当前完整source_hash | `6b14a247eca4cda672fbe6b07fae7a7d8ffff93e0646640152ef6df6ea24747f`，external_allowed=false |
| analysis_source_hash | `38ceaa6af37c379688b1d7baafbd494bc05ff1f4f256e1f8af7119d51bbfd18a`，原发送态来源证明不改 |
| capability_ref | `79d1cdc544e4aff222fd504a1a00c2e13ce7dac556c0669b66c507ac28597e36` |
| 快照SHA-256 | `97985bbdca284367095959cd096ca5d2a0f0b7fc97e051d139b628dd4cccce31`，原件与工作区副本均未变 |
| execution_code_ref | `cb20971e8af74307f70784af74012faf8acb580f658c11989f1b039203c47716` |
| 固定预算 | 120秒、2GiB内存、256MiB产物、1线程、最多1次显式启动、0模型调用、禁止外发 |
| budget_hash | `5f4c00656e6fb3372f84179a3cd5bd93fe40f9f0c33bd0a9f331984019ba4d46` |

确认前读取正式API及独立研究SQLite（mode=ro/query_only），与用户已审阅plan.json逐字段相同；能力、来源、快照和当前源码指纹重新核对，通过后才提交。页面提交前再次GET核对整份计划未变；没有重新生成预览或将新计划替换成旧hash。若任何项有变化，脚本会暂停，不自行重新预览/确认。

## 唯一写操作

正式5173页面选择现有课题，勾选“我已审阅完整计划与固定预算；本次确认不启动计算”，仅点击一次“确认计划（不启动）”。按钮所代表的用户许可来自本轮明确授权，不是模型自行批准。

POST `/api/v2/research-lab/projects/{id}/plan-confirmations`，仅提交expected_epoch、已审阅plan_hash、confirm=true。浏览器只允许这一写端点，禁止预览、模型、启动等其他POST；API仍执行本地owner/来源/预算/代码及完整计划验证。没有客户端自报confirmed_by、替换预算或权限。

返回批准ID：**`ef0646accdec42e4989a689929ea1cd7`**；confirmed_by=hexi、model_calls_allowed=0、execution_started=false。这是独立研究批准记录，不是运行回执或实际启动许可的自动消费。

原完整计划JSON及其中编译期`approved=false`字段保持原样，批准事实写在独立flow_v2_approvals中，页面/只读API从当前有效批准展示状态；不能为了显示“已确认”改写原计划及其hash。

## 只读验收与保护

- 提交后只读核对8703及5173的plan和课题详情：原plan逐字段不变、current=true，approval.is_current=true、approval_id一致，课题status=approved、epoch1不变。
- 正式页面显示“计划已确认 · 尚未启动”，刷新仅GET，不能导致第二次确认或启动；启动按钮不存在。截图已实际查看。
- 正式计数：flow_v2_plans=1、flow_v2_approvals=1、flow_v2_starts=0，模型许可/回执仍3。原计划、原成功/失败模型回执、可信能力和登记来源全部未改，external_allowed=false。
- 36份受保护源码/历史资产/路由hash、原快照及副本不变，业务主库/WAL大小及纳秒写入时间不变；未打开业务主库连接，不冒充全库checksum。本轮研究metadata.sqlite新增批准及课题状态是明确授权写入，不宣称整库字节未变。
- 模型调用/token/费用、研究执行/样本重算均0。没有修改新闻默认路由、后台重试、应用代码或调度，没有重复旧测试。

证据：[before.json](before.json)、[dispatch.json](dispatch.json)、[approval.json](approval.json)、[verification.json](verification.json)、[confirmed-1440.png](confirmed-1440.png)。临时脚本统一位于项目根`_tmp/research-lab/confirm-formal-u3-plan.py`；发现dispatch即拒绝重提，只能读回。Browser plugin不可用，使用已有Playwright Chromium，未安装新依赖。

## 后续边界

用户本轮只允许确认，不允许启动，当前没有任何启动预留或计算。U3启动接口/页面及U4真实worker仍未接入/实测；以后施工若改变代码、预算、来源、能力或用户定义，现有批准会失效，必须重新预览和人工确认，不静默迁移批准或自动开始。
