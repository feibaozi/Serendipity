# U2LIVE01真实对话执行记录（2026-11-17）

后续：用户追加授权仅恢复失败追问一次，现已成功并完成限定收敛验收，见[恢复记录](recovery.md)。以下原2次批次状态、消耗和失败回执保留，不回写为成功或删除；最新累计状态以追加记录为准。

**结论：部分完成。首答及其语义审阅通过；条件追问遇APIStatusError，没有模型回答，追问收敛未验。2次尝试已用完，按冻结合同停止，不重试、不回退、不重问成功首答。外发已关闭，两份许可已撤销。**

## 1. 实际路径与外发范围

使用正式5173页面→8703现有U2接口→官方DeepSeek deepseek-flash，保留thinking=enabled、每次输出8192。真实点击新建课题、预览、双确认、登记单次许可及显式发送；不是另写模型调用脚本绕过U2。课题ID：`f278c91a20bd4af58edae78deaad8f2d`。

可信工具仅在两次发送各自窗口内将本dataset external_allowed从false暂置true，并同步DataFacts来源绑定。每次finally都关闭外发并撤销该次许可，审阅期间不留常开权限。原快照、字段/日历、DataFacts内容、Prompt/路由不变。实际preview.external_payload分别逐字段等于冻结首答包及“实际成功首答＋冻结用户补充”的追问包，messages另行完整归档。

仅外发系统Prompt/Schema、冻结用户文字与目录元信息及追问所需的本次首答理解；未发数据行、Parquet、原始价格、完整DataFacts、旧报告数值或本机路径，未进行研究计算。页面写操作白名单不包含plan/confirm/start，未批准或启动任何研究。

## 2. 首答：通过

原回答及现行解析器通过，首答保留三股、2025年、收盘后识别、事后关联研究，不替换成预测/因果/交易。

- signal与outcome都为unresolved/null，没有擅自把20/2/5当用户已确认。
- 关键追问分signal和outcome两组，分别涉及均量窗口/均值口径/排除当日/倍数，以及收益锚点/观察天数/是否基准调整，符合冻结补充可回答的范围。
- 三股、研究目的/模式、时点均有t0真实原话支撑，未虚构收益/显著性或规律。
- 仅在内存调用纯编译器核对，得到needs_clarification，两个语义阻塞项为signal/outcome；approved=false、execution_started=false，无正式计划落库。

小问题：模型的data.availability说明部分混淆了“历史信息可得时间未知”和“行情覆盖是否存在”，但明确将其归为program_data_check，没有作为用户业务问题或事后研究阻塞。按冻结宽容边界记录措辞问题，未追加取数、提示词补丁或模型调用。完整审阅见[first-review.json](first-review.json)。

## 3. 条件追问：渠道失败，不能评价模型

首答审阅通过后，使用唯一冻结用户补充，targets为signal/outcome、epoch=1、required_turns绑定t1。实际追问包复用首答真实理解，不携带人工标签或旧实验答案；独立预览及授权，估算预留25346 token、0.041730元，未超单次/累计上限。

模型请求耗时2.398秒后，现有渠道捕获APIStatusError，未得到content、usage、model或request_id。U2自身HTTP200只表示失败回执已保存，**不表示模型回答成功**；回执为unknown。没有第二答可供Schema/语义/收敛判断。

现有安全回执只保存异常类型，没有上游HTTP状态码、请求ID或非敏感错误码，无法核定是网络/代理/服务端状态或其他原因。不能据此猜测额度不足，也不能将没有usage解释为未计费。服务器既有日志无进一步状态信息。本轮不为诊断再发请求或修改渠道代码。

## 4. 消耗与预算

| 轮次 | 输入token | 输出token | 已知总token | 配置计价/预留 | HTTP往返耗时 |
|---|---:|---:|---:|---|---:|
| 首答成功 | 3269 | 5771 | 9040 | 配置估算0.020582元 | 34.981秒 |
| 追问失败 | 未知 | 未知 | 未知 | 保留预留0.041730元，不当实际费用 | 2.398秒 |

首答缓存命中2688、未命中581，均已包含在3269输入中；reasoning_tokens=5165已包含在5771输出中，不能再相加。渠道现有价格配置输入1/输出3元每百万，未对缓存单独折价；真实供应商账单未知，不把上述配置值称实际扣费。

- 可核实实际用量：**9040 token＋失败项未知用量**，不是批次总量9040，也不是未知项0。
- 原两份预览总预留：47406 token、0.080174元。
- 按现有账本占用：首答已知9040＋失败预留25346＝34386 token；配置0.020582＋失败预留0.041730＝**0.062312元**，低于0.20元批次准入上限。
- 请求往返耗时合计37.379秒，含队列/渠道及本地HTTP，不是纯模型推理时间；不含离线审阅和页面准备。
- 已尝试2次，成功回答1次、渠道未知1次；剩余额度不能因为尚有预算就继续使用，**无第三次请求权限**。

## 5. 正式页面与收口

只读确认8703及5173课题详情/目录：external_allowed=false；课题epoch=1、status=clarifying、plan=null，冻结补充已保存；原首答保留为epoch0历史理解，is_current=false；两条回执分别returned/unknown。页面显示“历史理解 · 非当前轮次”“结果待核实”“用量未知，预留未自动释放”，没有新计划或发送中状态冒充成功。

最终独立研究存储：1课题、1首答提案、2模型许可、2回执，所有许可revoked；flow_v2_plans/approvals/starts均0。关闭许可会改变source_hash，所以不改写旧提案来源或计划指纹来绕过失效守卫；旧首答作为历史原答保留。

本轮只新增授权范围内的独立研究课题/许可/回执及文档。34份受保护前后端/路由/原始资产hash不变，业务主库/WAL大小和纳秒写入时间不变，原快照/工作区副本不变；无业务库连接或40GB全库checksum。纯编译不是研究样本/收益重算，未调用execute、prepare_plan、confirm或start。

## 6. 证据与后续

| 文件 | 用途 |
|---|---|
| [first-result.json](first-result.json) | 首答原content/结构化理解、usage、编译审阅、HTTP耗时与页面请求轨迹 |
| [first-review.json](first-review.json) | 冻结标准下首答语义审阅及条件追问准入理由 |
| [followup-result.json](followup-result.json) | 追问unknown回执、未知usage及保留预留 |
| [execution-summary.json](execution-summary.json) | 分账、正式读回、许可撤销、零计划/批准/启动及保护核对 |
| first/followup-preview.json、*-messages.json、*-dispatch.json | 两次准确预览/实际消息、发送前持久占额标记 |
| first/followup-closed.json、[closed-formal-page.png](closed-formal-page.png) | 逐次关闭外发/撤销许可及正式页面留痕 |

脚本统一在项目根_tmp/research-lab：run-u2-live-dialogue.py按first/followup显式单轮运行；已存在dispatch就拒绝重复；closeout-u2-live-dialogue.py只读，不调用模型。冻结freeze.json、原messages-first.json、判断标准不覆盖。

**下一步建议：** 用户若另行授权，单独对epoch1已保存补充做最多一次显式恢复；使用已存首答和同一追问输入、新预览/许可，不重新创建课题、不重问首答、不自动恢复旧许可。当前不擅自恢复，追问语义验收不能标完成。之后才考虑U3页面，不提前批准/执行。

可选诊断改进记录而不在本轮施工：渠道失败时保存不含异常原文/URL/Key的status_code及request_id等窄元信息，帮助区分API错误；现有error_type不足，但不能为补诊断重新消耗本批模型额度。
