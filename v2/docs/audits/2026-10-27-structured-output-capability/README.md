# 精读结构化输出能力验证

审计日期：2026-10-27（Asia/Shanghai）。范围：11次纯合成序列化请求；不发送真实新闻、研究画像、数据库或Vault，不修改正式代码、配置、成功判断及业务数据。所有请求不做传输重试。

## 结论

**现有渠道不能验证为严格的Schema硬约束，不能承诺彻底消除格式错误。** 方舟Messages的json_schema及同模型原生Chat的strict均接受有效但无解的Schema，并返回HTTP 200及不符合Schema的结果。即使接口支持该参数，也不能仅凭成功样本宣称强制约束已经生效。此结论限定于本次模型、渠道与配置，不推广到所有方舟模型。

同模型原生接口不是建议新增的生产回退通道，只是隔离对照。实际返回模型为deepseek-v4-1-flash-economy-261017。官方DeepSeek返回402，无法验证该官方路径，不将402归因于输出格式。

## 请求与结果

|序号|渠道与模式|HTTP|验证结果|
|---|---|---|---|
|01|DeepSeek Responses json_schema|402|账户/额度阻断，无模型答复|
|02|方舟Messages json_schema，最小矛盾指令|200|符合Schema，纠正多余字段与枚举|
|03|方舟Messages，非法Schema类型|200|未拒绝非法Schema，不能据成功样本推断硬约束|
|04|方舟Messages json_object，对照|200|违反精读Schema及本地业务校验|
|05|方舟Messages json_schema，实际精读结构|200|Schema及本地业务校验通过|
|06|方舟Messages json_schema，非法引用与嵌套多余字段|200|Schema及本地业务校验通过|
|07|方舟Messages json_schema，跨字段规则|200|Schema通过，本地业务校验拒绝satisfied但news_refs为空|
|08|方舟Messages json_schema，有效但无解Schema|200|不符合Schema，构成硬约束反例|
|09|方舟原生Chat strict，最小矛盾指令|200|符合Schema|
|10|方舟原生Chat strict，实际精读结构|200|符合Schema（不代表所有业务规则通过）|
|11|方舟原生Chat strict，有效但无解Schema|200|不符合Schema，构成硬约束反例|

实际精读Schema由ReadingAnswer生成，并按现有packet_for约定限制合成news_refs/fact_refs。未使用正式研究对象。没有测试投资判断正确性或实新闻长输入稳定性，不报告通过率作为生产可靠性指标。

## 关键反例

```json
{"type":"object","properties":{},"required":["must_exist"],"additionalProperties":false}
```

本地Draft202012Validator.check_schema通过，但不存在满足它的实例：must_exist必须出现，同时所有属性均被禁止。两个方舟路径均正常结束并返回不合规实例，说明本次strict/json_schema不能作为端到端硬保证。

第07项是另一个独立边界：satisfied必须带news_refs的Pydantic跨字段规则没有表达在本次Schema中。因此Schema通过但业务校验失败并不是Schema引擎违反已声明规则；两层校验不能混为一谈。

## 后续施工建议

1. 保留当前严格本地校验、失败历史和每项最多一次带错误反馈的格式纠正；成功首次结论不重问、不覆盖，非法结果不进入评分消费。
2. 不切换生产渠道，不增加回退层，不用字段删除、强行转换或放宽准入掩盖错误。
3. json_schema可作为减少结构错误的候选措施，优先在现有Messages路径单点调整；尚需单独授权小批真实冻结输入对照后再决定，不能据本次合成测试直接宣称解决生产错误。
4. 官方DeepSeek待额度恢复再验证其约束能力；本次不因402继续外发或切换模型。
5. 格式、业务一致性、模型语义判断、截断/拒答/传输错误分别处理；不能承诺一次回答100%成功。未解决项保持失败待恢复，不伪造有效结果。

## 证据与复现

逐项JSON保存请求体、返回文本、HTTP与本地校验结果；密钥不记录。归档只保留输出文本及元数据，移除提供方thinking/reasoning_content字段。manifest.json保存文件SHA256。脚本拒绝覆盖已存在逐项记录；不要在此归档直接重新执行，重新测试需新的明确范围。

官方资料（能力定义不替代实际验证）：
- https://docs.volcengine.com/docs/ark/messages-api?lang=zh
- https://docs.volcengine.com/docs/ark/chat-api?lang=en
- https://api-docs.deepseek.com/api/create-response/
