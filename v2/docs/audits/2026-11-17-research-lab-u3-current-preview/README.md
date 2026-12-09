# 当前版本正式研究计划：待用户审阅

日期：2026-11-17。授权仅为生成正式计划预览，不含人工确认或启动。

## 研究内容

| 项目 | 本次计划（与原计划一致） |
|---|---|
| 课题 | f278c91a20bd4af58edae78deaad8f2d，复用epoch1成功理解及已登记快照 |
| 股票/区间 | 000001、600519、300750；2025-01-02至2025-12-31，共243交易日、729原始数据行 |
| 信号 | 当日成交量≥前20交易日算术均量的2倍，均量不含当日 |
| 结果 | 信号日复权收盘到后5交易日复权收盘收益，不作基准调整 |
| 定位 | 收盘后识别、事后关联、探索性研究，不是因果结论或可交易策略证明 |
| 方法 | 共享日期移动块95%区间，块长10日、重采样1000次、种子20261116；不完整窗口排除、不向后补移 |
| 数据限制 | 历史可得时间unknown，仅用于事后研究；现有来源单位/复权/必要字段登记未变，不重新取数或计算 |
| 固定预算 | 120秒、2GiB内存、256MiB产物、1线程、最多1次启动；0模型调用、禁止外发 |

## 与原计划的完整差异

程序逐键比较，只有两项变化。其余包括semantic_values、execution_spec、method_defaults、compiler_plan_hash、source_hash、analysis_source_hash、capability_ref、epoch、proposal_id、execution_budget、warnings/issues等完全一致，见[机器差异](comparison.json)。

| 字段 | 原值 | 新值 |
|---|---|---|
| execution_code_ref | cb20971e8af74307f70784af74012faf8acb580f658c11989f1b039203c47716 | 0d725e0ddfd483daff7440356f4b5993aceb076a372a7420cf2140b53dd054f2 |
| plan_hash | 87eb25e9e0a7acb34a55bc7580bbc9f9352ad9c9dd231d773a0534bb733a97e6 | 526f1072a6e4c855441610e422844134a9ac88788f16d53af6edd607cbf83d22 |

这是新增运行只读功能进入现有执行代码指纹覆盖范围的结果，不代表研究问题、参数、计算方法或数据变化；本轮未修改应用代码。

## 来源指纹核对

- source_hash：`6b14a247eca4cda672fbe6b07fae7a7d8ffff93e0646640152ef6df6ea24747f`。
- analysis_source_hash：`38ceaa6af37c379688b1d7baafbd494bc05ff1f4f256e1f8af7119d51bbfd18a`，仅用于证明此前获准成功理解的来源链，不开放外发。
- capability_ref：`79d1cdc544e4aff222fd504a1a00c2e13ce7dac556c0669b66c507ac28597e36`。
- 快照SHA-256：`97985bbdca284367095959cd096ca5d2a0f0b7fc97e051d139b628dd4cccce31`，原快照和工作区副本未变。
- 当前execution_code_ref及plan_hash分别与当前研究模块全部py文件hash、完整计划内容重算一致；这里只计算内容指纹，不运行研究。

## 操作与验收

仅提交1次现有正式plan-preview POST，[请求标记](dispatch.json)在提交前保存，脚本禁止自动重发。新计划保存于独立研究库，课题指向新计划并置awaiting_confirmation；旧计划与旧批准原记录完整保留，新计划没有批准，不沿用旧许可。

8703与5173的只读plan一致，current=true、approval=null；runs为空、can_start=false、active_approval_id=null。正式计划/批准/启动为2/1/0，其中1份批准只属于旧计划，绝不表示新计划已批准。

[前置](before.json)/[后置](after.json)逐项核对：来源、能力、提案、外发/费用许可、全部3份模型回执、旧批准及启动表内容不变；原计划行保留，只新增新计划行；课题除status/plan外不变。37份保护文件hash、工作区非数据库文件hash及业务主库/WAL文件状态不变。外发false，模型调用/真实样本计算/启动均0，新闻路由不改。预览仅编译计划、核对来源与内容hash，不重复样本计算。

[浏览器验收](browser.json)：Playwright Chromium（Browser插件不可用），1440/390通过，26次业务请求全为GET/200，无页面或控制台错误、横向溢出或拦截写请求。页面待人工确认、确认框未勾选、确认按钮禁用、启动禁用且无运行记录；未点击批准或启动。

## 用户审阅入口

[正式页面](http://127.0.0.1:5173/?tool=research-lab) → 当前课题 → 原成交量研究课题 → 研究计划与人工确认。可查看[完整新计划](plan.json)、[桌面展示](preview-1440.png)、[手机展示](preview-390.png)。

当前停在审阅阶段。若用户确认参数与限制，再按明确授权核对完整plan_hash、来源和预算后提交人工确认；确认仍不得自动启动。真实计算须另行明确启动，不能通过本次预览授权推导。
