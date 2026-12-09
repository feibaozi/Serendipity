# L1b课题协调、模型合同与本地操作绑定

日期：2026-11-16。状态：固定回执流程实现并隔离验收；无真实模型、真实样本计算或正式数据访问/修改。未接HTTP/前端，不代表多用户认证或模型效果已完成。

## 当前操作链

```mermaid
flowchart LR
    U[创建课题：原话+登记数据ID] --> Q[构建Schema/方法目录/目录摘要]
    Q --> G[明确批准精确模型输入及预算]
    G --> M[固定理解回执]
    M --> P[候选理解卡 proposal_ready]
    P --> A[用户补充：新对话epoch]
    A --> Q
    P --> R[显式prepare_plan：能力审查及计划草稿]
    R --> C[显式confirm_plan：用户确认hash及替代]
    C --> H[未执行的L1a交接合同]
```

app/research_lab/flow.py协调既有ResearchWorkspace与ModelAccess，不复制计算器或渠道。模型回执只保存候选，不调用propose/confirm/execute。用户明确准备计划才调用既有能力审查与propose，明确确认才调用confirm；确认也不启动计算。

## 模型输入合同

- model_channel.PROMPT加入UnderstandingCard实际Pydantic JSON Schema，包含字段类型、枚举、必填和additionalProperties=false；发送现有唯一方法目录daily_volume_association_v1及20日/2倍/5日等完整固定参数。
- 明确“支持某方法”不意味着把所有灵感改写成该方法。其他目标保留原意，程序随后返回不支持。未知signal/outcome/decision_time使用unresolved并提出关键open_questions，建议默认值写assumptions供用户审阅，不把默认值冒充用户选择。
- 包含original_text、最小data_catalog，以及context.answers/previous_understanding。answers是用户补充，不混成模型指令；previous_understanding是已校验卡片，不是批准计划。
- 字段目录来自真实Parquet schema，不是硬编码假定齐备；只发送字段名、声明的日期/总体覆盖、单位/可用性和限制。不发送文件路径、SHA、数据明细、密钥或完整数据库。
- 输入包及完整Prompt都纳入已有授权hash，Schema/Prompt变化后旧授权不能继续发送；新增上下文也形成新的精确包授权。原回执仍可读取，不为新Prompt重问历史成功任务。

## 本地单用户与来源许可

ResearchFlow构造时从服务端getpass.getuser读取运行账户；会话创建时绑定owner。read/answer/authorize/prepare/confirm/handoff核对owner，接口参数不提供approved_by、confirmed_by或external_allowed。当前没有对外HTTP，测试中替换运行账户用于越权验证。

来源目录由可信本地数据管理操作register_dataset登记：DatasetCapability及研究/外发许可保存于独立研究SQLite的flow_sources；不从模型回执或未来客户端请求覆盖。登记操作不是计划操作的一个参数，不应暴露为无鉴权通用API。发送前取当前登记值：research_allowed与external_allowed均允许才授权；模拟流程也遵守此保守许可规则。

这是本机单用户服务边界，不是登录系统。相同服务账户下的不同浏览器不是不同身份；getpass也不提供远程请求鉴权。未来公开API需额外限制本机来源/CSRF并从服务端可信上下文绑定；不允许客户端自称owner。操作系统/数据管理员仍有权限直接改文件，当前不宣称抵御本机管理员。

## 状态、版本与撤销

独立metadata.sqlite新增flow_sessions、flow_sources、flow_grants、flow_proposals；没有迁移、生产库表或兼容分支。状态包括clarifying、proposal_ready、awaiting_confirmation、approved，计算状态仍归L1a。

每次用户补充推进epoch并清除待确认草稿；保留原始原话、旧卡片和旧研究版本。授权绑定epoch、来源完整文档hash及当时精确输入包；旧授权在预留前、HTTP排队后及回执转提案前检查。来源许可/版本变化或快照被替换即阻止，不靠模型自证。已发出的请求不能撤回，若途中状态变化，模型费用回执仍保留，但不准入为新计划。

同request_key复用冻结包和成功回执，不重发模型；新增previous_understanding不会无意改变旧授权的包。重复prepare同一提案复用既有草稿，不多建版本、不取消已确认状态。旧项目/epoch/来源/plan_hash或另一个项目的grant均拒绝。

flow.execution_contract要求当前会话仍approved、草稿/来源hash一致，再调用原L1a交接。用户补充后即使底层旧approval仍为历史记录，也不能从协调入口用于执行。仅支持返回合同，不提交真实实验。

写操作用workspace/flow.lock显式串行，防止多个操作跨既有工作区事务时交错；网络等待不持有该锁，以便撤销/用户修改生效。崩溃可能留下锁或“计划已存但会话未更新”的中间状态，按失败关闭、需人工核实，不读时修复，不冒充已通过故障注入验收。

## 验收

test_research_lab_flow.py先红（模块不存在），新增12项用例通过，6.02秒。最后冻结授权包调整后，3项受影响新流程用例与2项已有model_access/假SDK边界定向复核通过，3.59秒；不叠加为17项新增。未重跑L1a计算或其他已完成验证。

覆盖：候选/草稿/批准三步分离且0执行；待澄清不准确认；用户补充使旧提案/授权/批准失效；运行账户越权拒绝；请求不能传批准人/来源许可；来源撤销阻断授权和确认；完整Schema/方法上下文、无路径外发；重复prepare不撤销批准；同成功回执不重问；跨课题授权在派发前拒绝。

双轮合成演示：项目_tmp/research-lab/check-flow.py，独立工作区_tmp/research-lab/flow-fixed，walkthrough.json保存完整两轮输入/回执、准备前/确认前状态、计划、批准和未执行交接。课题194be1778cec4396a7743467d686cef8，45日SYNTHETIC数据只用于元数据核查，未计算收益。协调流程0.295秒（不含Python/Pandas导入），模拟2份回执，真实模型请求/计算均0；人工构造usage不是实际消耗。

## 当前范围与后续

本轮三项已完成限定范围施工：协调层、完整模型输入合同、本地账户/来源登记绑定。真实模型理解质量仍未测，前端/API及自动启动到运行追踪仍未接。下一步可先冻结6个理解案例及预期，再经明确授权小批测真实理解；或继续只用固定回执接最小交互。不得因本轮通过就宣称自然语言能力或完整L1b通过。新闻路由、三股结果、正式数据和临时播放器均未改动。
