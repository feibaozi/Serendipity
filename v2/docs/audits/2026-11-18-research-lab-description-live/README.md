# 描述方法真实理解：28.71限定小批验收

日期：2026-11-18。结论：本批四首答加一次必要追问的关键标准通过，未发现必须修改Prompt/Schema/编译器的缺口。不代表描述法正式研究计算、整个实验室或所有自然语言输入均已验收。

## 范围与冻结

仅使用现行DeepSeek官方deepseek-flash、thinking enabled、temperature=0、JSON输出、现行V2Protocol/联合Schema/Prompt及纯编译器。单并发，每次输出8192，单次grant只准精确包发送一次并立即撤销；HTTP自动重试、格式补答、回退均0。

首答输入及Prompt/Schema/路由/24研究模块指纹在请求前冻结；判断标准在查看首答前保存。D02-F仅在四份安全首答审阅完成后，从实际D02原答和冻结t1补充生成，required_turns.metric=t1，未重问首答。原始文字、Schema、目录字段/范围/单位及必要上下文离开本机，未发送Parquet行、原报告/收益结果、人工标签、正式数据库或密钥。

目录来自三股新登记保存的program/source/facts。DataFacts仅本地纯编译；model packet仅目录投影和capability_ref。隔离ModelAccess提供本批文字/目录的一次性外发许可，不修改正式source.external_allowed，不创建正式课题、理解、计划或批准。没有扫描Parquet数据行或运行研究计算。

## 逐例结果与实际消耗

| 案例 | 结果 | 输入token | 输出token（含推理） | 其中推理 | 输入缓存命中 | 秒 | 配置估算元 |
|---|---|---:|---:|---:|---:|---:|---:|
| D01完整描述 | ready_for_confirmation，20/mean/不含当日保留，无收益/交易问卷 | 4406 | 3235 | 2686 | 0 | 26.194 | 0.014111 |
| D02定义未清 | needs_clarification，只追问metric，未擅自选定 | 4356 | 2925 | 2556 | 3840 | 21.497 | 0.013131 |
| D03十日中位数 | 原10/median不变，unsupported，无执行规范 | 4358 | 3895 | 3534 | 3840 | 26.418 | 0.016043 |
| D04严格预测 | 保留prediction/historical_prediction，unsupported及unknown数据障碍，不改为描述或事后关联 | 4376 | 7340 | 6696 | 3840 | 43.208 | 0.026396 |
| D02-F条件追问 | 实际t1绑定20/mean/不含当日，旧问题关闭，ready_for_confirmation | 4831 | 2702 | 2275 | 3840 | 19.604 | 0.012937 |
| 总计 | 5次尝试/5份有效答复，失败/补答/回退0 | 22327 | 20097 | 17747 | 15360 | 136.922 | 0.082618 |

总计42424 token，推理已经包含在输出20097里，不能重复相加。136.922秒为各调用流程累计，不包括人工逐例审阅/文档整理，不冒称完整任务墙钟时间。本地报价输入1元/输出3元每百万token，缓存命中未另假设折扣；0.082618元是现行账本配置估算，**供应商实际账单未知**。所有单次/总预留和实际配置估算均未触及0.10/0.50元上限，模型返回request_id均null，finish_reason均stop。

## 有限问题与判断

- D01的data.availability提示混合了覆盖与有效观测核查，措辞略重复；编译器归program_data_check，不进入业务questions/blockers，不导致重复追问。不能将该措辞当作已核实历史可得性。
- D02-F叙述末尾泛问是否按此推进，但没有重复metric追问，问题列表为空；仍是待确认候选，不自动批准。
- D03模型选了目录method_candidate，但参数完整保留，编译器按parameters_outside_method_contract拒绝。候选ID不是支持能力证明，不能只看模型方法ID放行。
- D04只验证“不偷换目标和不误放行”。signal保留other，outcome为suggested而非假称已确认，预测设计仍有必要问题；不宣称预测契约/方法已实现或该案例理解完备。未出现严重漂移、假引文、假数据或越权，无需补丁/重问。
- D04推理6696/输出7340较接近8192，但未截断；只是后续监测项，本批不扩大输出预算、不改模型或重试。

## 保护与归档

formal-before/formal-after逐文件hash及业务主库/WAL大小mtime完全一致，40正式研究文件不变，未连接业务主库；正式source许可仍false，新旧来源、旧课题引用、3计划/3批准/2启动及失败/报告/回执保留。未新增正式模型调用记录，只写隔离账本。

5个隔离grant均revoked=true。隔离库只含5个实验project、grant/receipt；revisions/confirmations均0，没有模型提案自动批准、研究执行或预览POST。隔离数据库已按hash验真归档为isolated-metadata.sqlite；再次比对归档hash后，仅删除本次临时metadata.sqlite及两个空目录。执行脚本已归档，原模型回执、冻结输入和原答保留本审计目录，新闻播放器不动。

证据：[冻结](freeze.json)、[标准](criteria.md)、[原Prompt](prompt.txt)、[Schema](schema.json)、[汇总](summary.json)、[已撤销许可](closed-grants.json)、formal-before.json/formal-after.json；每例*-packet.json、*-attempt.json、*-result.json、*-review.json、*-formal-check.json保留全部细节。不得再次运行call重问成功样本。

## 后续

描述理解小批质量缺口已补齐，不再重复本批或扩大测试作为无条件前置。后续可单独规划正式描述课题和计划预览的最小交接，先明确如何受控使用验收结论；隔离答案不自动写入正式课题、不冒用旧批准。正式描述计算、报告和动态执行仍未真实验收，需用户另行审阅/授权；正式来源外发保持关闭。
