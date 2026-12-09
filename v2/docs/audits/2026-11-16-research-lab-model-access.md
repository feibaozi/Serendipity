# L1b共享渠道窄适配与授权边界

日期：2026-11-16。状态：独立研究授权/回执及一条既有渠道适配的固定回执验收通过；真实模型请求0，非真实模型理解效果验收，非实验室完整上线。

## 本轮实现

- model_channel.py只读复用config/llm_routing.yaml中deepseek-flash的地址、输出上限、推理参数、价格估算和凭据环境变量名。真实发送函数惰性复用既有model_transport.settings/numbered_keys/account_pool；无新密钥配置，不改新闻默认路由。
- 不直接实例化V2LLMTaskRouter（初始化写V2任务表），也不使用LLMGateway.chat（自动降级、日志和公共费用语义）或GenerativeTransport（自动方舟回退）。仅使用已有OpenAI SDK及现成账户池，一次选择一个账户、max_retries=0，不自动轮换重发/降级/补答。方舟、Qwen、Agnes等未在本轮开放。
- 初始任务仅understanding_card_only。固定Prompt要求结构化UnderstandingCard，不调用工具、不自行授权、不发明数据；回答通过严格合同及原文一致校验后仅返回提案，不生成确认、不执行计算。此Prompt尚未经真实模型质量验证。

## 授权与派发合同

| 部分 | 约束 |
|---|---|
| 外发包 | 仅original_text及data_catalog；目录仅允许fields/availability/units/coverage/limitations，不自动附带数据库、Parquet路径、密钥或全历史对话。包最大32KB。字段白名单不是语义DLP，用户仍需审阅实际文本及来源权限 |
| 授权内容 | 项目及当时revision、准确packet_hash、route_hash（包含价格/模式/上限）、prompt_hash、显式批准人、调用/token/费用上限、单次输出上限、有效期、任务目的、模拟/真实模式、外发许可。配置/文本/Prompt或项目版本改变需新授权 |
| 默认 | ModelAccess的live_enabled=false；authorize默认simulation，模拟授权不能用于真实发送。真实必须同时有live_enabled=true、live_authorized=true及external_allowed=true，当前没有创建此类授权或对外入口 |
| 独立授权 | L1a计算计划model_calls_allowed=0保持不变。模型理解授权是独立的精确文本外发授权，不替用户确认研究目标，也不授权数据采购、变量搜索或正式评分消费 |
| 预留 | SQLite BEGIN IMMEDIATE原子检查并预留调用数、token及费用额度，先持久化unknown回执再进入渠道。不同request_key共享授权总额；同key只读返回原回执，不重复派发 |
| HTTP边界 | 等到账户池槽位后再次检查撤销/有效期/项目版本/Prompt/路由，才允许HTTP；重读渠道配置必须与授权绑定一致。已在途的请求不承诺可撤销或退费 |
| 结算 | 有合法usage时记录实际返回token并按批准配置估算费用；格式错误/截断同样计入。usage缺失/超时/崩溃保持未知费用和保守占用，不自动重问。token或费用超过单次预留则标breach、保留真实usage并撤销后续发送 |
| 失败隐私 | 异常仅保存类型，不保存可能回显密钥/原文的异常消息。返回的模型内容/批准的输入和usage只存在研究工作区，不入公共业务日志/缓存 |

初始token预留为序列化消息UTF-8字节数加1024封装余量，加输出上限；它是保守估计，不假装精确tokenizer或服务端硬计费保证。人民币估算使用配置中的每百万token报价，费用字段cost_micros单位为百万分之一元；缓存价/实时账单未核验，不把估算称为实际扣款。未配置价格时仅允许用户明确选择无人民币上限但有硬调用/token额度，费用保持unknown；用户要求人民币上限而价格未知时拒绝授权。不会把unknown当免费。

## 存储与共享资源

研究workspace/metadata.sqlite新增model_grants与model_receipts，保存授权、输入、模式、usage、估算、错误及占用，不修改业务数据库。初始化两表是明确写入；ledger使用只读连接，不重试或修复未知请求。撤销是明确写操作，不能由模型返回自我授权。

共享账户池按既有凭据集合复用当前进程的账户限制，不复制并发容量。但这不是跨进程的全局限流，也不覆盖所有旧网关，不能宣称实验室和独立启动的新闻进程已统一全局配额。当前仅单任务开发验收；扩大并发前需明确宿主/全局资源共享方式，不能靠增加KeyPool实例提高配额。

批准人及external_allowed当前由可信本地开发调用者传入，没有对外HTTP权限。正式API必须从服务端用户/来源许可绑定，禁止模型或未认证客户端伪造。目录字段有外发许可不等于能够覆盖来源合同的禁止条款。本轮只建立精确授权执行边界，不冒充已解决多用户认证或数据许可审计。

## 隔离验收

新增test_research_lab_model_access.py先红（模块不存在），最终12项授权/费用测试通过，1.17秒；再新增1项共享渠道假SDK测试通过，2.88秒，共13个不同用例。未重跑L1a/上轮计划合同测试。 末次新增排队期间撤销复核1项通过，同时复核1项已有payload/route边界；合计14个不同用例，重复项不累计。

覆盖：精确授权与成功幂等、真实发送默认关闭、超时unknown不释放/不重试、payload/route变化拒绝及撤销、无usage不记零费用、无效回答仍计费、派发前预算拒绝、无确认拒绝、包字段白名单、模拟授权不能真实使用、并发预留阻止超支及同key重发、未知报价、超额usage撤销、过期和旧版本拒绝、实际适配函数复用假SDK/账户池并验证发送顺序和max_retries=0。

演示回执：项目_tmp/research-lab/model-access-fixed/walkthrough.json；独立metadata.sqlite在同目录。check-model-access.py只读加载渠道YAML，不读取Key值；使用固定理解卡、模拟100输入/80输出token核算规则。receipt.mode=simulation；示例usage及费用是人工构造的会计夹具，不是实际用量。真实模型请求/token/扣款均0，计算调用0，正式数据/三股样本未访问或覆盖。临时播放器保留。

## 下一步

本轮窄适配的结构验收完成，不继续重复计费/并发用例。L1b仍未整体完成：接通理解提案与既有计划服务的交互/API前，应绑定可信用户、来源外发许可和批准范围；真实模型任务需另行明确授权，并只测小批理解卡质量。真实渠道连通、供应商usage/限额、质量和费用尚未实测；不为确认施工而运行模型或三股实验。
