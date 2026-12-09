# v2同次输出Prompt、窄适配与协调编译桥梁

日期：2026-11-16。状态：新增路径固定回执隔离验收完成；真实模型调用0、研究计算0、正式数据操作0。不是v2模型效果或完整L1b验收。现行入口未自动切换，新闻路由和临时播放器不变。

## 实现与复用

| 组件 | 本轮内容 |
|---|---|
| understanding_v2_channel.py | 独立中文Prompt、PacketV2及V2Protocol；同一次输出叙述、typed槽位/证据、方法候选、问题建议，无第二次翻译/标准化请求 |
| model_access.py | 原有授权/预算/回执实现接受服务端明确指定的协议；不复制第二套费用或重试账本。默认仍为原v1合同，v2显式指定；purpose/protocol_id与Prompt/精确输入hash绑定，不允许不同版本混用授权 |
| model_channel.send_once | 增加服务端消息构造回调，v2复用同一DeepSeek配置/凭据/账户池/单次SDK边界；默认消息构造及v1 Prompt文本不变。没有新增渠道、默认模型或自动回退 |
| ResearchFlowV2 | 复用既有owner、来源登记、精确授权、固定包、epoch、回执存储与提案准入；仅替换v2输入上下文、受信DataFacts登记和草稿编译，不调用旧v1计划编译 |
| understanding_v2.py | 上轮已冻结的纯编译器，本轮源码hash未变；不重做其18项已完成验证 |

共享辅助函数/协调构造函数发生必要参数化，不能说v1四份源文件字节完全未变。实际保持的是v1默认Prompt内容及默认路径语义、新闻默认路由与旧回执；原v1冻结hash档案不覆盖、不迁移、不拿来伪称本轮新模型输出。新增协议是显式隔离实验依赖，不是旧答案转v2、自动兼容或失败fallback。

## Prompt与输入输出合同

- prompt.txt保留完整实际Prompt，包含原已冻结ProposalV2 JSON Schema和method_contract。要求中文说明、精确机器标识、真实引用；用户目标优先，不支持的业务保留other/null，不套入现有方法。
- 明确user_explicit只能引用用户消息，未知用unresolved，建议用suggested。目录技术默认交给程序/计划展示，不能改为用户必答，也不能冒充用户已批准。
- 输入PacketV2：protocol_version、original_text、最小data_catalog、capability_ref、服务端Context及previous_understanding（ProposalV2或null）。没有质量授权字段、文件路径、Parquet明细或密钥。
- Context仍由服务器重建t0及后续消息；显式答复必须给出业务目标targets，产生required_turns。模型不能通过回答修改这些元信息；自由回复如何映射targets仍不是本轮验证范围。
- 解析器先检查严格Schema、原始原话及逐字quote来源；伪引用/旧v1格式拒绝，原回答/usage保留在研究账本，不手工修答案。最新目标轮次是否充分由编译器继续判断，不能因为JSON有效就批准。
- 本轮协调入口仍强制simulate固定回执，live默认关闭；通道代码的发送边界只用假SDK验证，没有加载真实凭据或发送HTTP。

## 数据与状态

可信register_data_facts把DataFacts登记到独立metadata.sqlite的flow_v2_facts。程序核对实际Parquet字段/数值类型、来源日历/总体/研究许可/可用性及复权口径。quality_ready由可信数据工具提供，本轮人工夹具标记不是实际质量认证，也不允许模型或未来客户端直接填写。

授权包绑定capability_ref（完整DataFacts的hash）。能力版本/质量状态变更后，预留前、HTTP边界及准备草稿时拒绝旧授权/旧提案；来源自身的许可和快照hash仍沿原路径检查。源变更后需重新登记匹配的能力，不自动迁移旧判断。

prepare_plan显式将已准入v2提案交给原纯编译器，将完整输出存flow_v2_plans；未决业务、数据待核查、不支持与待确认分开，不写v1 revisions或confirmations。重复准备返回相同候选内容，不执行计算。

ready_for_confirmation只表示候选可供用户审阅。v2 confirm_plan与execution_contract目前明确拒绝（not connected），避免误落入v1批准/执行路径。真实批准、运行跟踪和前端/API仍需后续施工，不冒称完整L1b已完成。

## 隔离验收与冻结证据

test_research_lab_flow_v2.py先红（模块缺失），新增7项首批通过，3.40秒；再新增4项边界通过，同批带3项受影响的既有授权/未知占用/共享假SDK检查，共7项通过4.14秒。合计11个不同新增用例，既有3项不累计为新增；未重跑原统计内核或真实样本。

覆盖：同次v2回答→提案→编译候选且不批准/执行；完整Schema/方法Prompt及授权命名空间；目标追问收敛；伪引用拒绝仍计usage；数据能力版本使授权/草稿失效；v1回答不转为v2；无模型质量权限泄露；成功回执不重问；不同阈值/质量pending继续阻断；旧回复/非法目标拒绝；假SDK仅一次发送且实际发送v2消息。

合成双轮演示：项目_tmp/research-lab/v2-channel-fixture；先signal unresolved，再给明确目标答复并携带一条旧问题和一条技术问题，结果needs_clarification→ready_for_confirmation，questions关闭、approved=false、execution_started=false。两份回执/usage为人工构造，真实token/费用/调用均0，没有统计计算。

本目录冻结prompt.txt、packet.schema.json、messages.json、walkthrough.json及freeze.json（含文件和代码hash）。原理解批v1 Prompt hash核对不变，纯编译器hash与上轮一致。固定演示仅证明程序交接，不证明模型自然输出这些typed参数或引用。

## 下一步

建议基于冻结v2输入合同另定真实小批：明确问题、澄清后的目标、不同参数和不支持目标；保留v1作为只读对照，真实新版本请求需另行授权，不挪用已耗尽的9次额度。若继续无调用，则先冻结新案例/标准及包大小，不能用人工新夹具标模型v2通过。

模型实际质量、真实usage/耗时、自由追问目标映射、v2明确批准及启动追踪、前端/API仍未完成；本轮不为这些项目添加自动恢复、复杂审计或新基础设施。
