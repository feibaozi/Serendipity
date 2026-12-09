# 研究报告输出预算、结束状态与路由边界核查

## F8.10当前报告预算口径与文档统一（2026-10-29）

用户明确要求“先统一文档报告；报告也都调整到最大输出预算”。当前施工状态统一维护于[专项当前施工总表](../../2026-10-17-global-object-graph-and-text-impact-upgrade.md#current-construction-status)，其余10份文首只引用该表。原重复文首摘要集中归档，不删除详细历史和真实回执；F8.3至F8.9中的4096均是当时运行参数，不再是当前固定预算。

报告服务不再指定4096，专用report_runner选中槽位后，将LLMTask替换为该模型配置max_output，再登记任务/发起SDK调用。因此每个备用模型都会重新取自己的上限，审计requested_max_tokens与真实sent_max_tokens一致，不沿用上一模型预算。当前DeepSeek393216、Agnes65500、GLM4096。沿用SDK重试0、内容不合格即停、明确账户/传输备用及DeepSeek首选，不新增通用配置层、不改其他生成任务。大预算是允许额度，不要求全部用完；可能提高最坏时延/费用，供应商实际支持仍以真实返回为准，本批不付费探测极限值。

max_output变化不改变已成功报告的事实或正文契约，因此v3版本及报告表成功复用保持，原DeepSeek报告不重新生成。7份相邻测试最终61 passed（3条既有警告），其中新增预算断言先因[4096,4096,4096]失败，修改后各模型独立[65500,393216,4096]调用/回执通过；SDK模拟还直接捕获4096/65500/393216三档参数原值。服务无固定预算及原缓存/完整性测试通过。本批外部生成0，不重跑新闻、不开调度、不改受保护事实或Vault。

已确认原hexi后端无活动任务后重启加载，现PID345140；健康正常，自动调度enabled=false/active=false。实际默认工厂仍首选DeepSeek；禁止模型执行的报告服务复用检查通过，任务459条、报告2条不变。新后台GET只读验收通过，2事件/4篮子/6收益及62个Vault文件、保护源数据哈希不变。文档入口检查通过，见[本轮文档与参数验收](../2026-10-29-mainline-status/verification.json)。

## F8.9报告任务默认首选DeepSeek（2026-10-29）

用户确认仅将研究事件报告首选调整为DeepSeek。config/llm_routing.yaml中只修改llm_runtime.task_preferences.L5_research_event_report.preferred_slots，顺序为deepseek_flash → agnes_primary → glm_batch；保留原有明确备用槽位，不变更其他任务、模型参数、密钥、全局方案或失败边界。Agnes仍为原备用，并未声称其报告问题已经解决，也未重新请求该模型。正文/章节不合格仍立即停止，不因内容失败自动切换；账户/传输错误备用沿用F8.3现有规则。

修改前后移除该单项配置后，规范化JSON SHA256均为04d7fa3777b232e03726f8df2223e1765afdef92a6e7422567e9b96178574c2e，证明其余配置完全一致。新增回归先失败再通过，使用真实项目配置和KeyPool、模拟凭证，确认报告首选deepseek_flash，而daily_brief/governance_digest仍首选agnes_primary。7份相邻测试共59 passed、3条既有警告，全为隔离库/模拟调用。

实际已配置路由工厂只读核对：首选deepseek-flash，候选槽位顺序如上；现有v3报告rer-re_02d8ad2d23dc3eab6c5f-0eb0a94f4807f639直接复用，在禁止创建调用路由的保护下读取成功。LLM任务459条、报告2条均未增加，本批模型外发0，不改正式报告或受保护事实/Vault。

load_shared_router中的build_router每次创建新LLMGateway/KeyPool并读取该配置，无需重启后台或重跑新闻。验收记录见default-deepseek-verification.json；脚本在项目根_tmp/report-default-deepseek-20261029/verify.py。前端真实视觉验收权限边界仍不变，本批不宣称新增视觉验收。下一主线回到知识层一体化的未完成接入项，不扩大历史补采、全量新闻匹配或Obsidian内部迭代。

## F8.8固定DeepSeek官方渠道单次报告验收（2026-10-29）

用户明确要求“尝试用deepseek进行一次报告”。使用同一9月30日事件re_02d8ad2d23dc3eab6c5f、同一v3报告服务和五节标准；仅在本次脚本进程中固定deepseek-flash / https://api.deepseek.com/v1，输出预算4096、SDK重试0，不切换方舟或其他渠道。沿用现有DeepSeek配置thinking.type=enabled；未修改模型全局配置或生产默认报告首选渠道。

**真实生成及成功复用通过。** task_run_id=672，HTTP200、finish_reason=stop，耗时约10.30秒；输入7004token（缓存0），输出1233token（其中推理924，不能将其与输出再次相加），total_tokens=8237。供应商未给SDK请求头request_id，该字段保留null，不补造。实际费用以供应商账单为准。

成功报告rer-re_02d8ad2d23dc3eab6c5f-0eb0a94f4807f639，版本research_event_ai_report_v3，五节均完整且非空。再次调用相同报告服务，复用同report_id，模型调用数仍为1、任务表和报告表不新增；合格报告表为成功缓存。原v1 incomplete报告保留，不覆盖失败历史。

内容核对：报告“数据不足/中等可信度”对应已存conclusion，5/10日跑输及两股负贡献与已结算归因一致（5日海光-5.59%、寒武纪-3.96%；10日海光-7.39%、寒武纪-4.59%，按原贡献四舍五入），20日明确未结算，没有虚构收益或阶段/动作。原输入partial/insufficient_data仍是客观输入边界，不因报告生成成功改为数据齐全。

真实后端GET的详情、产业链、解释、复盘与ai-report读取通过；读请求没有新增任务/报告。保护复核：2条事件、4条篮子、6条收益不变，报告由1条旧incomplete变为另新增1条v3 success；源行情算术核对及保护源数据、62个Vault文件哈希不变。本批没有重新处理新闻或更改评分。

本项通过的是后端真实生成、存储、读取与复用；前端真实视觉仍未核验（前次浏览器访问受现有权限规则拒绝，本批没有绕过或再次尝试）。当前Agnes在此报告输入上的问题仍未解决；不能将本次DeepSeek单渠道成功外推为Agnes修复或全渠道可用。

记录：deepseek-report-request.json（公开参数）、deepseek-report-summary.json、deepseek-report-receipt.json（任务原答与用量）、deepseek-report-protection.json、deepseek-report-generated.json及deepseek-report-reused.json。脚本保存在项目根_tmp/report-live-20261029/accept.py --deepseek，已执行的started.json禁止重复外发。下一步若需调整报告默认渠道，应单独明确，不通过本次测试静默改动全局路由。

## F8.7原报告显式关闭推理复验（2026-10-29 09:42–09:43，Asia/Shanghai）

在用户“开始吧”后，先以失败用例确认两处缺口（调用级extra_body原本未透传、报告未携带关闭参数），做最小接线；60项隔离回归通过。未更改模型全局配置，只在报告的Agnes调用传入extra_body.chat_template_kwargs.enable_thinking=false。

随后使用原9月30日事件事实、同一Agnes直连及4096总输出预算，单次请求、SDK重试0、无渠道回退。task_run_id=671返回HTTP200、finish_reason=length，约49.77秒；输入7238token（缓存256包含其中），输出4096token、合计11334token，completion_tokens_details=null。**可见正文是4096个连续英文感叹号，没有任何报告章节。** 这次不是空正文，也没有推理明细，不能再宣称4096输出全部用于推理。新回执见thinking-off-report-receipt.json。

结论：短文本探针通过不代表原报告可用；显式关闭参数在当前真实输入上未产出有效报告。现有证据不能唯一定位是模型、渠道实现、输入分布还是解码行为，不把问题直接归咎于提示词，也不把该参数视作已验证解决方案。程序正确记录output_truncated/failed并停止，无成功报告、无成功缓存、无第二次外发。

**已撤回本批试验性的生产参数接线及相应新增用例，恢复F8.3边界实现，不保留未通过的关闭推理方案。** 恢复后58项隔离回归通过（3条既有警告）；正式后台未加载过实验参数，无需重启。原脚本与答复保留在_tmp/report-live-20261029/thinking-off，started.json禁止重复执行。原关闭参数请求在有界调用包装器中校验过，未伪造模型回答或绕过准入。

保护复核仍通过：2条事件/4条篮子/6条收益/1条旧incomplete报告不变，源数据及62个Vault文件哈希不变；仅增加1条失败任务。真实报告、成功后的真实零调用复用和前端成功展示仍未验收。浏览器只读展示尝试被已有权限规则拒绝，没有采用其他浏览器或间接方式绕过；而且本次本就没有合格报告可供前端展示。

后续建议：暂停Agnes在本事件上的付费调参，下一次应明确选择已有的另一报告渠道，使用相同事实/章节标准进行单次对照（账户可用性待确认），不提高到最大输出、不恢复隐藏回退、不重跑新闻。不在本轮授权之外继续外发。本次公开请求、执行摘要、原答/回执、保护复核分别归档thinking-off-report-request.json、thinking-off-report-summary.json、thinking-off-report-receipt.json、thinking-off-report-protection.json。

## F8.6显式关闭推理的短文本探针（2026-10-29）

用户确认继续后，仅向已配置Agnes直连发送“只回复：测试通过”，1次Chat Completions请求，extra_body={"chat_template_kwargs":{"enable_thinking":false}}，max_tokens=512、SDK重试0、超时60秒；未发送项目研究事实或读取/写入正式数据库，未改配置、生产代码或Vault。

HTTP200，finish_reason=stop，正文“测试通过”，耗时约3.05秒；prompt_tokens=291（其中cached_tokens=256）、completion_tokens=3、total_tokens=294。短文本准入通过，参数未被接口拒绝，未出现之前的推理耗尽预算/空正文。completion_tokens_details=null，reasoning_tokens未报告，不能记为明确的0，也不能仅凭本次没有默认参数对照就证明因果。这个结果说明该候选参数值得在原报告任务验证，不等于真实报告已验收或所有任务都应关闭推理。

执行与公开回执：项目根_tmp/agnes-thinking-off-20261029/probe.py，归档thinking-off-request.json、thinking-off-result.json；started.json使用独占创建，防止同一脚本重复外发。无自动重试，没有新增报告或LLM任务表记录（探针直接使用SDK）。

下一步只在报告任务内显式透传该参数、维持4096上限及单次请求，复验原事件；不要修改Agnes模型全局extra_params，避免影响新闻解析、领域生成等已经独立验证的任务。原报告资料外发与写入需维持明确授权边界，本次短文本探针没有隐式重跑报告。

## F8.5推理参数文档核实（2026-10-29）

本批仅浏览官方文档和读取本地代码，生成API请求0，未更改配置、模型、正式数据或Vault。

依据：[官方2.5 Flash文档](https://wiki.agnes-ai.com/en/docs/agnes-25-flash#thinking-mode)、[官方中文页](https://agnes-ai.com/zh-Hans/docs/agnes-25-flash)。官方分别演示OpenAI Chat Completions的chat_template_kwargs.enable_thinking=true，以及Anthropic兼容Messages的thinking.type=enabled、budget_tokens=2048。不能把后者直接当作当前Chat接口已确认支持的预算参数。

本地核对：config/llm_routing.yaml的Agnes条目没有extra_params，supports_reasoning=false不会生成请求参数；core/llm/llm_gateway.py只将模型extra_params透传至SDK extra_body，未发送关闭推理指令。本次空正文不是程序已经要求关闭推理而供应商仍推理的证据。

**核实边界：** 官方页面明确展示开启方式，但未明确给出false关闭示例、Chat接口推理预算范围或默认开关承诺。因此chat_template_kwargs.enable_thinking=false是有文档字段基础的待验证候选，不是已经证实可用的结论；不能用第三方中转的fast后缀或Gemini参数替代Agnes直连契约，也不从历史2.0反馈推定2.5当前行为。

最小后续验证：先在隔离脚本中用不含项目研究资料的短文本，固定同一Agnes直连/一次请求/有界预算，显式传入extra_body={"chat_template_kwargs":{"enable_thinking":false}}，核对正文、finish_reason和reasoning_tokens；只有成功后才考虑真实事件单次复验。若参数无效，保留失败回执，停止扩大预算，转为明确选择适配渠道。不能直接把关闭参数加入模型全局配置而影响新闻/领域等其他任务；报告级接线应限于报告路径。该验证尚未执行。

## F8.4单次真实Agnes验收（2026-10-29 08:48–08:49，Asia/Shanghai）

用户明确授权“允许本次 Agnes 报告验收及写入”。固定9月30日研究事件re_02d8ad2d23dc3eab6c5f，使用真实报告服务；本次执行脚本仅在进程内限定agnes-2.5-flash单渠道、一次调用、4096输出预算，不改生产配置或正常备用顺序。SDK重试0，无备用请求。

**结果：调用边界与失败拒绝生效，真实报告生成未通过。** task_run_id=670，HTTP200，finish_reason=length；prompt_tokens=7236（cached_tokens=256包含其中），completion_tokens=4096，其中reasoning_tokens=4096、text_tokens=0，正文为空；total_tokens=11332，供应商调用耗时约33.47秒。usage是供应商回执，不等同已核实人民币账单。请求标识及完整用量保存在live-receipt.json。

本次有回执证明：4096输出额度全部用于推理、没有可见正文。不能据此追认665–669历史请求的真实结束原因。配置supports_reasoning=false只是本地声明，不是发送给供应商的关闭推理参数；本批未验证Agnes是否支持关闭/限制推理，也未擅自添加参数或改模型。

程序正确将本次记为output_truncated/failed，原始正文与回执保留，没有新增成功报告、没有进入成功缓存、没有切换渠道。失败即停，因此“成功报告真实复用零调用”和前端成功报告展示未能在本次完成；对应离线模拟仍是F8.3结果，不冒充真实验收。

只读保护复核通过：2条研究事件、4条篮子、6条收益和1条旧incomplete报告未变；62个Vault文件及保护源数据哈希不变，收益算术及源行情核对通过，见live-protection.json。本批只增加1条失败LLM任务，没有修改新闻、图谱、评分、行情财务或Vault。

下一步先核对Agnes官方或渠道文档支持的推理控制参数/报告适配模型，再决定是否调整；如不支持，应显式选择适合短报告的渠道或重新核定预算，不继续自动付费尝试，不直接开到模型最大输出。此处不扩大新闻重跑、成本平台或Obsidian迭代。

执行脚本保存在项目根_tmp/report-live-20261029/accept.py；started.json防止重复外发。公开参数见live-preflight.json，单次执行摘要见live-summary.json。

审计日期：2026-10-29，Asia/Shanghai。初始审计对应用户“开始核清”；随后用户确认“开始修改”，本页追加F8.3实施结果。初始审计未改调用逻辑，后续已完成下述代码修复；两批均未继续付费试跑。

## F8.3实施结果（2026-10-29）

58项离线回归通过，使用隔离数据库和模拟供应商，无外部模型请求。覆盖研究报告、研究事件链路/解释、任务存储、领域Ark传输和新闻模型传输；仅3条既有依赖/pytest警告。

| 边界 | 当前实现 |
|---|---|
| 请求与用量 | 共享网关新增结构化响应入口；先记录供应商可得usage，再判断空正文。既有task_run的output_json保留finish_reason、实际预算、模型、请求标识、usage及可得reasoning_tokens；output_text保留原答，不保存密钥或敏感请求头 |
| 有界执行 | 报告SDK max_retries=0；仅明确可用槽位、每个模型最多一次。账户/连接/限流/服务错误才顺序备用；不调用gateway.chat，不再进入旧通用run_task报告入口 |
| 应用准入 | 只有finish_reason=stop、非空且五节均完整才记任务success。截断、空正文、缺章节立即停止，不因内容不合格继续换渠道花费 |
| 缓存 | 不读取通用路由的字符串缓存；仅复用同版本/同事实签名的成功研究报告。隔离库实测连续生成两次只有1次模拟模型调用、1条任务和1条报告 |
| 预算 | research_event_ai_report_v3，总输出预算4096；正文仍以450字内简短报告为目标。4096已接线并离线捕获，不等于已证明真实模型必然完整 |

修改范围：core/llm/llm_gateway.py、v2/backend/app/llm/report_runner.py、task_router.py、runtime.py、research/event_report.py及两份报告测试。其他消费者的现有职责不变；新闻筛选、精读、图谱、评分、行情财务及Vault不在本批修改范围。

验证命令：`C:\veighna_studio\python.exe -X utf8 -B -m pytest v2/backend/tests/test_research_report_transport.py v2/backend/tests/test_research_event_ai_report.py v2/backend/tests/test_research_event_chain.py v2/backend/tests/test_research_event_explanation.py v2/backend/tests/test_v2_llm_task_store.py v2/backend/tests/test_domain_ark_transport.py v2/backend/tests/test_news_model_transport.py -q --basetemp=_tmp/report-fix-20261029/pytest-final -p no:cacheprovider`，结果58 passed。

真实模型报告仍未重新生成，不将原incomplete报告转为success；下一次如生成，先按明确渠道和预算执行一次，再检查完整回执与同输入零新增模型调用。跨请求/跨进程硬月预算没有在本批实现，仍不能将实例内CostTracker当作账单硬限额。

运行加载：已核验hexi用户的原8703进程、最近100条编排记录无活动任务后重启，现PID264232。健康接口正常，自动调度enabled=false/active=false。只读研究事件详情、产业链、解释、复盘与AI报告接口检查通过；2条事件/4条篮子/6条收益/1条旧incomplete报告数量未变，已结算收益算术与源行情核对通过，保护源数据及62个Vault文件哈希未变。记录见runtime-verification.json。

以下审计表格和原修正顺序描述的是修复前状态，不能覆盖上面的实施结果。

## 结论与证据等级

### F8.3施工计划（用户已确认“开始修改”）

按以下三个可独立验证的步骤推进，不新增付费试跑或重建数据：

1. 在现有共享SDK调用中提取结构化响应入口，带回content/model/finish_reason/usage/实际输出预算/请求标识；先记录可得用量再判空。原有其他文本消费者保持既有职责，报告切换到结构化入口；报告SDK max_retries=0。已有Ark消息/新新闻传输不重做。
2. 新增V2报告专用的小型执行模块，复用现有KeyPool与task_store；仅使用已配置明确槽位、每个模型一次，传输或账户失败才顺序备用，无gateway.chat兜底。非正常结束/空正文/章节不全立即停，完整回执及原答存既有output_json/output_text，只有应用准入后才记success。报告不再读取路由缓存，成功复用仅走现有研究报告表；旧通用run_task报告入口拒绝误用。
3. 报告服务接线、版本更新、总输出预算4096与450字正文目标分离。先离线验证length/空正文用量、正常结束、三渠道上限、无隐藏重试、坏输出不缓存、成功报告重复调用零模型；再复核相邻消费者。模型真实完整性及跨请求硬月预算不在本批冒充完成。

计划涉及core/llm/llm_gateway.py、app/llm/report_runner.py（新）、app/llm/task_router.py、research/event_report.py及相应测试。费用记录复用已有任务表字段，不建新账本、调度或配置平台；生产数据及Vault保持保护。

| 项目 | 已确认的程序事实 | 不能据此断言的事情 |
|---|---|---|
| 输出预算 | 报告传入max_tokens=1200；网关取min(任务预算,模型max_output)。离线捕获的实际SDK参数仍1200，Agnes配置65500/DeepSeek393216不覆盖它 | 模型配置上限很大，不代表报告请求实际拿到了大预算 |
| 结束标记 | 共享网关不读取finish_reason，直接取message.content并返回str，结束元数据丢失。模拟finish_reason=length且正文非空，被正常返回并可记success | 原665/669历史请求没有保存原始finish_reason，无法事后证明它们具体是什么结束原因 |
| 空正文用量 | 判空发生在读取usage/记录成本之前。模拟提供1200输出token且正文为空，抛异常后用量记录为0 | 真实Agnes/GLM空正文是否因推理用满、供应商兼容或其他原因，现有回执不能唯一确定；空正文也不能视为免费 |
| 路由范围 | llm_runtime.retry_count=2，外层最多3个不同slot尝试；L5未关闭gateway_fallback，耗尽后又进入gateway.chat重走模型链 | 5条任务审计不是精确5个供应商HTTP请求，也不能据审计条数准确计费 |
| SDK重试 | OpenAI构造未显式max_retries，本地安装版本默认2，可能对可重试HTTP/连接故障额外尝试 | SDK不会对每一种错误都重试，不能声称历史每条都有3次HTTP请求；HTTP402及空正文不能直接套用倍数 |
| 缓存 | 路由先将非空文本记success/缓存，之后报告服务才验证五节。隔离库实测仅一节的success文本可被缓存读取，TTL900秒 | 昨晚669缓存到本次核查时已经超时，不能说当前仍在命中；仍存在同类短时复用缺陷 |
| 月预算 | CostTracker.calls是实例内列表；build_router每次新建gateway，列表会重置；常用call_model入口也未执行chat中的预算检查 | 配置的月预算不是跨请求/跨进程的实际硬限额，不能拿它替代供应商账单或既有持久用量 |

这些问题属于研究报告仍使用的共享字符串网关链。不能外推为新标准新闻传输全部存在相同缺陷：news_policy/model_transport.py的官方调用已max_retries=0并检查finish_reason=stop，Ark封装要求end_turn；新闻证据图重复输入仍是另一项已记录的成本问题，不在本批重新测试。

## 历史回执复核

| task_run_id | 槽位 | 审计状态 | 实际可见结果 |
|---|---|---|---|
|665|agnes_primary|success|763字符，仅前三节；对应正式v1报告已定向标incomplete并保留原答|
|666|agnes_primary|failed|empty_response，未保存原响应的reasoning/finish/usage|
|667|deepseek_flash|failed|account_unavailable，昨晚HTTP402，不代表本次重新探测了账户|
|668|glm_batch|failed|empty_response，不能确认是否推理预算耗尽|
|669|gateway_fallback|success|272字符，仅前三节；v2五节校验拒绝，正式报告未新增|

报告任务处于legacy提示词登记，但registry不会替换消费者的消息正文；没有发现“新提示词被旧提示词覆盖”的证据。模型配置中DeepSeek thinking=enabled、Agnes/GLM没有明确extra_params；不能仅凭“flash”名称就认定不消耗推理token。历史的finish_reason、reasoning_tokens和完整用量无法从现有字符串回执补造。

```mermaid
flowchart TD
    A[报告服务: 总输出预算1200] --> B[V2路由: 最多3个不同槽位]
    B --> C[共享网关: 调用SDK]
    C --> D{正文是否为空}
    D -- 是 --> E[提前异常: 未记录usage]
    D -- 否 --> F[返回字符串: 丢弃finish_reason]
    F --> G[路由先写success与缓存]
    G --> H[报告服务五节校验]
    H -- 完整 --> I[正式报告保存]
    H -- 不完整 --> J[拒绝保存: 路由缓存未同步拒绝]
    B -- 所有槽位失败 --> K[gateway.chat重新遍历模型链]
    K --> C
```

图中K→C表示额外的有限路由层，不是无限循环；图不表示报告服务会自动再次生成。

## 原审计修正顺序（F8.3已实施，真实模型验证仍待执行）

1. **先收口报告请求边界。** 保留已经确认的明确备用渠道，每个渠道有界尝试；去掉L5在槽位耗尽后再次进入自动网关的重复选择，SDK传输重试由唯一一层负责。不要为修报告改动已跑通的新闻筛选/精读规则或所有其他任务。
2. **保存响应回执再判断成功。** 至少接回provider/model、实际max_tokens、finish_reason、usage及可得的reasoning_tokens、可见正文长度。空正文/截断/非正常结束均先保留可得用量，再分类；敏感头、Key和完整研究材料不进入普通日志。优先利用已有任务记录字段，不新建监控平台或多套账本。
3. **将传输完成与应用准入对齐。** length不能成为完整报告；五节不全不能进入有效报告缓存；仅成功准入的内容可复用。原失败回答/计费回执保留，不把坏回答清空当作未请求。缓存状态更新应保留原输出，不能用会清空output_text的调用方式丢证据。
4. **再确定任务预算。** 保留正文简短目标，将总生成预算与正文长度区分。可以评估4096作为单份报告的候选总预算，但不是本批已获验证的参数，不自动开到模型最大值，也不承诺必然修复空正文。思考开关必须按具体供应商能力核验，不能只靠提示词要求“不思考”。
5. **最后只验证这一个事件。** 先用离线反例完成结束状态/用量/缓存/路由测试，再在明确渠道和预算内进行一次真实生成与同输入零新增模型调用检查。若仍异常，以有元数据的回执定位，不继续无界换模型/调Prompt付费试错。

不需要重建领域、研究事件或再处理185篇新闻，不改评分、收益、原文、冻结关联或Vault；正式报告仍0条成功，本次核查不把它标为通过。

## 可复核记录

- audit.json：公开参数、3种本地假响应、隔离缓存复现、665–669只读回执。
- offline-repro.py：执行时只向项目根_tmp写审计产物和隔离缓存库，不调用真实模型。模拟说明代码处理行为，不冒充供应商实际响应。
- 原报告验收：[2026-10-28-research-event-live](../2026-10-28-research-event-live/README.md)。
