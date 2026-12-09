# cwd修复版本正式计划：待用户审阅

日期：2026-11-17。仅获准生成计划预览；不批准、不启动，不调用模型或重算样本，外发保持关闭，旧失败保留。

## 本次研究与固定预算

| 项目 | 当前修复版本计划 |
|---|---|
| 课题/理解 | f278c91a20bd4af58edae78deaad8f2d / epoch1，复用原成功理解及用户确认参数 |
| 范围 | 000001、600519、300750；2025-01-02—12-31，登记快照243交易日/729行 |
| 信号 | 当日成交量≥前20交易日算术均量的2倍，均量不含当日 |
| 观察结果 | 信号日复权收盘至后5交易日复权收盘收益，不减基准 |
| 定位 | 收盘后识别的事后关联、探索性研究，不是预测、因果或可交易性检验 |
| 方法 | 10日共享日期移动块、1000次重采样、95%区间、种子20261116；排除不完整窗口、不向后补移 |
| 固定预算 | 120秒、2GiB内存、256MiB产物、1线程、最多1次启动、0模型调用、禁止外发 |
| 限制 | 历史信息可得时间unknown，仅用于事后研究；现有单位/复权及数据能力登记不变 |

## 与上一次已批准计划的完整差异

逐键比较，只有以下两项不同。semantic_values、execution_spec、compiler_plan_hash、source_hash、analysis_source_hash、capability_ref、method_defaults、warnings/issues、epoch、proposal_id、execution_budget等完全相同，详见[机器差异](comparison.json)。

| 字段 | 原计划 | cwd修复计划 |
|---|---|---|
| execution_code_ref | 0d725e0ddfd483daff7440356f4b5993aceb076a372a7420cf2140b53dd054f2 | a773ef8c3372da124805ab8a4b468793e70ce98139b3112a80a75fca57a62ffe |
| plan_hash | 526f1072a6e4c855441610e422844134a9ac88788f16d53af6edd607cbf83d22 | 94366c795c0d57ab4c184bcafee39d3ac9875cdd7ee2f027a7b267beb59a6cd1 |

代码差异来源仅为已隔离验收并正式重启加载的Popen显式cwd修复。本轮未改应用代码，不修改计算方法或资源预算；预览只编译和核对内容指纹，不派发worker。

## 来源指纹

- source_hash：`6b14a247eca4cda672fbe6b07fae7a7d8ffff93e0646640152ef6df6ea24747f`。
- analysis_source_hash：`38ceaa6af37c379688b1d7baafbd494bc05ff1f4f256e1f8af7119d51bbfd18a`，只是原成功理解的来源证明，不开放外发。
- capability_ref：`79d1cdc544e4aff222fd504a1a00c2e13ce7dac556c0669b66c507ac28597e36`。
- 快照SHA-256：`97985bbdca284367095959cd096ca5d2a0f0b7fc97e051d139b628dd4cccce31`。

以上均与原登记/原计划一致；当前代码集合及完整新计划hash本地重算吻合。

## 写入范围与验收

仅发1次现有plan-preview POST，[发前标记](dispatch.json)阻止自动重复提交。独立flow_v2_plans新增一行，课题仅status/plan指向新预览并置awaiting_confirmation；旧两份计划原行完整保留。

[前](before.json)/[后](after.json)逐行核对：来源、能力、提案、模型/外发费用许可、原3份模型回执、两份旧批准和唯一失败启动不变。原失败目录（包括attempt/日志/输入）及全部非数据库工作区文件hash不变；38份保护文件hash及主库/WAL大小/纳秒修改时间不变，未连接业务主库，无模型或真实样本计算，新闻路由不改。

正式现有3计划/2旧批准/1原失败启动。当前新计划approval=null、current=true，不沿用旧批准；runs继续展示原失败`bb4a332f2d8d44e6937f4452a2b13d97`，active_approval_id=null、can_start=false。旧失败属于旧计划，不代表新计划已有启动。

8703/5173计划GET一致。[桌面/手机只读验收](browser.json)26业务GET均200，无页面或控制台错误、横向溢出及写请求；待人工确认、确认未勾选、启动禁用，同时原失败可见。Browser插件不可用，使用现有Playwright Chromium，无新增依赖。[桌面](preview-1440.png)、[手机](preview-390.png)。

## 用户审阅

[正式入口](http://127.0.0.1:5173/?tool=research-lab) → 当前课题 → 原成交量研究 → 研究计划与人工确认，或查看[完整计划](plan.json)。当前停在审阅阶段；确认及真实启动均须后续明确授权。不能清除原失败、复用旧批准或自动执行，U4真实计算成功/报告交接仍未验。
