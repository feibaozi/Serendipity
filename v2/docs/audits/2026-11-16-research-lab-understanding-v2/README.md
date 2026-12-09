# 理解v2 Schema/编译规则冻结与隔离验收

日期：2026-11-16。状态：v2独立纯编译器已实现，固定夹具验收通过；未接现行ResearchFlow/ModelAccess、未改现行Prompt/路由、未验证真实模型v2输出。无模型调用、收益计算、真实三股或正式库访问/修改。

## 冻结产物

| 文件 | 职责 |
|---|---|
| proposal.schema.json | 模型候选输出：叙述、typed业务槽位、证据、方法候选和问题建议 |
| context.schema.json | 服务端用户轮次、epoch及明确回复目标；不得由模型自报最新证据 |
| data-facts.schema.json | 可信数据工具提供的能力/权限/质量状态；不是模型输出 |
| method-contract.json | 当前唯一维护方法的支持参数、必需字段、默认政策 |
| synthetic-fixtures.json | 8组人工结构夹具及编译结果，非旧模型答案的新版本改写 |
| freeze.json | 产物、编译源码及测试hash、环境版本，确认v1冻结源码未变 |

维护实现app/research_lab/understanding_v2.py。导出脚本在项目_tmp/research-lab/freeze-understanding-v2.py，遇已冻结manifest拒绝覆盖。编译器无数据库/模型/执行副作用，仅返回候选结果。

## 实际Schema规则

- narrative中的说明文字不参与ID比较；purpose/requested_mode仍保留用户目标，不能因方法有限就改association。
- population、signal、outcome、decision_time分别为Slot：origin=user_explicit/suggested/unresolved，typed value或null，及turn_id+逐字quote证据。user_explicit必须有值及证据；unresolved必须null；suggested不能自动作为已确定业务值。
- signal用discriminated union：volume_ratio的窗口/统计量/排除当日/比较算子/有限正阈值，或other自然业务说明。outcome同理为price_return的价格基准/起点/窗口/基准，或other。保留不支持的业务定义，不强迫填当前方法。
- 实际消息由服务端Context给出，原始原话逐字一致；引用必须属于指定消息。服务端required_turns将明确针对某槽位的补充绑定至新轮次；未引用该轮次的旧值视为待澄清，不读取中文关键词猜测新值。
- issues仅有target/question，无blocking、approved、method_defaults等权限字段。所有模型合同extra=forbid，参数严格类型且非有限数字拒绝。不能通过在问句中写“忽略缺字段”获得权限。

## 编译规则与输出

1. 校验Schema、原话、唯一轮次、真实来源及最新目标回复；伪引用直接协议拒绝。
2. 未确定/仅建议/旧轮次槽位生成semantic blocker及对应问题；清楚的槽位按typed value比较，不比较中英文解释文本。
3. 将业务值逐项匹配现有方法：20日、均值、不含当日、>=2、5日adjusted_close、signal_close、无基准、after_close。30日、3倍、10日或不同比较算子保留原值并unsupported，不覆盖成FIXED。
4. 只支持目录内daily_volume_association_v1；目录外ID拒绝。方法候选null不等于强迫选择，程序仅在所有业务/数据要求满足时形成绑定；因果/预测/交易等不支持诉求不被转换。
5. 数据检查依据可信DataFacts，不以问题标签决定：研究权限、字段/数值类型、日历、总体、复权、质量pending/failed均可能阻断。历史available_time未知对事后关联作为限制；历史预测既受方法能力限制，也保留可用时间缺口。
6. 技术政策从目录解析：缺窗口剔除且不移位、等权均值差、固定10日共享日期块/1000次/seed及有效重抽样门槛。作为完整计划待确认值，不回问用户算法；它们不自动证明方法统计有效性。
7. 旧业务问题若已有当前有效显式值，标resolved_by_current_user_evidence，不再因旧问句存在阻断。数据问题归工具，默认政策归计划展示，可选扩展/展示建议不阻断；目标定义缺失仍必须问。

输出状态：needs_clarification、unsupported、data_not_ready、ready_for_confirmation。同时保留全部分层blockers，避免一个状态隐藏其他问题；understanding_state独立显示。所有结果approved=false、approval_status=not_requested、execution_started=false、validation_status=exploratory。

只有无blocker才返回原L1a可接收的execution_spec；生成规范不执行、不批准。method_defaults是目录政策引用，无绑定时不能视为已准入方法。plan_hash覆盖全部提案、用户上下文、数据版本及方法合同，叙述/参数/epoch/数据版本变更均须新确认，不能因计算部分相同复用批准。

## 夹具结果

| 合成场景 | 结果 |
|---|---|
| 完整typed业务定义 | ready_for_confirmation，未批准/未执行 |
| 业务信号未定 | needs_clarification，向用户问对应定义 |
| 已清楚但附方法算法问题 | ready_for_confirmation，按目录默认列计划，不重复问 |
| 可信质量检查未完成 | data_not_ready，无假装“用户没解释清楚”的问卷 |
| 研究许可不允许 | data_not_ready，执行规范为空 |
| 用户阈值不同于维护方法 | unsupported，保留不同阈值 |
| 严格历史预测但可用时间未知 | unsupported，保留方法与数据双重原因 |
| 显式针对信号的补充已解决旧问句 | ready_for_confirmation，旧问题关闭，hash更新 |

这些不是U01/U02b/U03b的模型重答。夹具都是人工构造，用于证明程序规则；旧8份回执及其部分通过结论未变，不能将本轮18项程序测试当作模型v2通过。

## 验收记录

test_research_lab_understanding_v2.py先红（模块不存在），实现后14项通过，1.45秒；再增加4项独立边界测试通过，0.63秒，合计18项不同用例，未重复原L1a/L1b全套。

覆盖：可读文字不影响机器绑定、参数/窗口/比较方式不被重写、缺定义与建议不能自证、默认问题不阻断、问题标签不能绕过缺数据、可用时间与研究目的分开、目标追问关闭/旧来源拒绝、伪引用拒绝、不支持业务/方法、权限及待质量、额外权限字段/NaN/字符串数字拒绝、数据版本改变hash、同输入可复现。8组导出夹具均只编译，无统计计算。

导出时核对v1理解批冻结的model_channel.py/model_access.py/planning.py/flow.py hash均保持原样。未改原Prompt或原Schema运行路径，未释放未知费用占用，也未触碰真实样本、正式数据库或播放器。

## 仍未验证与后续

- 引用存在只证明引用真实，不证明模型把quote映射到参数必然正确；是否遗漏/误读仍需真实模型对照及用户确认。
- 追问收敛当前验证的是服务端已知reply-to目标。任意自由回复涉及哪些槽位、是否有未表达的冲突，不能靠程序推断；后续接交互时需由受校验的理解提案与用户审阅明确目标，不能让模型自写required_turns清除冲突。
- DataFacts为可信工具合同；本轮夹具不证明真实数据质量。仍须在后续数据工具路径绑定实际目录/质量回执，不能接受模型或客户端提交quality_ready=true。
- 默认目录版本锁定不代表区间覆盖率/跨市场方法成熟；不支持的方法仍阻断，未增加泛金融DSL。
- 新编译器尚未替换当前ResearchFlow的v1合同，不存在自动兼容或降级。接入时应完整切换批准的合同，v1回执仅作只读历史，不迁移成“v2模型结果”。

下一步可先为真实v2理解建立同次输出的输入Prompt/最小方法目录和专用固定回执适配，仍不调用模型；之后单独冻结小范围新版本对照及额度。不得使用已经耗尽的9次额度或重复本版成功答复，不能宣称完整L1b已完成。
