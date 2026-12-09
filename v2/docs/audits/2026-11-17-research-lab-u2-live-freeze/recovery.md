# U2LIVE01失败追问显式恢复一次（2026-11-17）

**结论：恢复成功，首答→用户补充→第二答的限定真实交接及语义收敛通过。仅执行用户追加授权的一次恢复；原失败回执、成功首答和冻结标准未改。外发已关闭，全部许可已撤销，未保存正式计划、批准或启动计算。**

## 1. 范围与防重

沿同一正式页面、同一课题`f278c91a20bd4af58edae78deaad8f2d`、epoch1和现有补充恢复。没有新建课题、再次保存补充或重问首答；恢复的preview.external_payload及完整messages与原失败追问逐字段相同，保留原先真实首答作为父答。输入不包含数据行、旧报告数值或人工预期。

新建一次新许可及request_key，不复活原已撤销grant；单次最多1请求、8192输出、thinking=enabled、原DeepSeek官方渠道不变。原账本占用0.062312元（含失败未知项预留0.041730元），新请求预留0.041730元，发送前累计准入0.104042元，低于用户沿用的0.20元上限。未知失败预留没有释放来挤预算。

原冻结上限2次未被静默改成3次；这一次来自用户新消息的显式恢复授权，另存recovery-dispatch.json及结果，累计3尝试。SDK仍max_retries=0，无自动补答/渠道回退。每次恢复窗口的可信外发许可结束即关闭，DataFacts来源绑定同步复原，原冻结课题/能力内容不改。

## 2. 结果与审阅

| 项目 | 实际结果 |
|---|---|
| 原意 | 三股/2025年/事后关联/收盘后识别保持，没有改成预测、因果或交易 |
| 信号 | 前20交易日算术均量，不含信号日，信号日成交量>=2倍，正确引用t1 |
| 收益 | 信号日复权收盘价到第5个后续交易日复权收盘价，benchmark=null，正确引用t1 |
| 收敛 | signal/outcome转为user_explicit；已解决业务问题不再反复提问，questions/blockers为空 |
| 数据边界 | 保留历史可得时间未知及程序核查项，没有声称已经算出规律或统计效果 |
| 纯编译 | ready_for_confirmation、approval_status=not_requested、approved=false、execution_started=false |
| 正式状态 | session为proposal_ready、epoch1，plan=null；当前理解为新第二答，旧首答与失败回执均保留 |

语义按原冻结C01—C12逐项审阅及断言，不修改模型答案或校验要求。data.availability说明仍略混“历史可得时间”和“窗口/字段完整性”，但归程序核查，不成为额外用户业务阻塞；不因此补采或重算。此次成功不能证明之前APIStatusError的根因已经查明或渠道以后不会失败。

## 3. 消耗与总预算

| 项目 | 数值 |
|---|---:|
| 本次输入 | 4044 token，缓存命中2688、未命中1356已包含在内 |
| 本次输出 | 4400 token，其中reasoning3733已包含在内 |
| 本次已知总量 | 8444 token |
| 本次配置计价估算 | 0.017244元，非供应商账单 |
| 本次HTTP往返 | 23.576秒，含排队/渠道/本地交接，非纯推理时间 |
| 首答＋本次成功已知总量 | 17484 token；原失败项实际用量仍未知 |
| 两个成功答配置估算 | 0.037826元 |
| 原失败项保留预留 | 0.041730元，不当实际扣费或0费用 |
| 累计账本占用 | **0.079556元**，低于0.20元总预算 |
| 含失败预留的累计token占用 | 42830，非实际总token |
| 三次请求HTTP往返合计 | 60.955秒，不含页面准备/人工审阅 |

当前计价使用配置输入1/输出3元每百万，不单独折算缓存优惠；实际账单未知。不得把0.079556元当供应商总扣费，也不得把17484 token说成含未知失败在内的真实总量。

## 4. 只读收口与保护

正式8703直连、5173代理读回一致；只读浏览器检查当前理解、20/2/5口径和旧unknown回执均正常。刷新前后独立workspace全文件hash相同。SQLite只读核对三个model_receipts.result及token_charge/cost_charge与各自原归档完全相同：原成功/失败未覆盖。

最终：1课题、2提案、3模型许可、3回执，3许可均revoked，external_allowed=false；flow_v2_plans/approvals/starts全0。业务主库/WAL大小及纳秒写入时间、34份前后端/路由/原始资产hash不变，原快照/工作区副本未改，研究计算/样本重算0。

**纯编译ready不等于正式计划已生成。** 外发关闭造成source_hash恢复，既有来源失效守卫保持原样；没有改写原提案/源指纹来让它绕过U3。后续U3施工应明确外发权限生命周期与正式计划来源绑定的交接，复用成功理解并重新核查当前数据，不用重问LLM或修改原回执掩盖交接问题；本轮不更改这套守卫。

## 5. 证据与下一步

- [recovery-result.json](recovery-result.json)：原模型content、结构化回答、usage、纯编译及耗时。
- [recovery-preview.json](recovery-preview.json)、[recovery-messages.json](recovery-messages.json)、[recovery-dispatch.json](recovery-dispatch.json)：准确输入/预留及新授权单次发送标记。
- [recovery-closed.json](recovery-closed.json)、[recovery-summary.json](recovery-summary.json)：关闭许可、总账、原回执保留、正式只读读回与保护核对。
- [recovery-closed-page.png](recovery-closed-page.png)：正式页面最终未批准理解及三条回执，已只读验收。

本轮真实对话交接可限定收口，不再扩样或调用模型。下一步回到U3完整计划预览→人工确认→明确启动入口，先明确合同并以固定执行回执隔离验新增边界；当前没有批准或执行授权，不提前实施真实计算。临时脚本统一在项目根_tmp/research-lab；原批次execution-summary.json及原失败答不覆盖，以本追加记录为最新状态。
