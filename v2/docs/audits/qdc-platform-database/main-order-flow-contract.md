# 包10：日级主力资金最小合同（2026-12-08）

**限定范围通过。** 仅工程隔离库的固定发布读取；600519.SH、2026-09-01真实原卷一行。未切生产、未运行研究方法或模型。正常`/api/v2/evidence/facts`HTTP入口的真实资金发布读取已验收，其余层为空隔离控制库，不能扩大为生产或全域验收。

## 原生语义与单位

源为只读 `D:/数据/QDCData/cn_mainflow_1d/full/2026-09.parquet`。页脚共有116,588行，`symbol/trade_date:string`，下列六列`double`；该卷总行数不代表所选证券的覆盖率。读取只裁证券、日期和六列，采用现有PyArrow `_read_partition`，前后复核内容哈希及文件稳定。

字典原文：“主力净流入为超大单与大单净流入之和。”占比原文：“净流入占比＝对应净流入÷四档买入与卖出金额合计×100。金额单位为万元，占比单位为%，1表示1%。”因此净额乘10000、占比原值保留，禁止再乘100。三种净额均保留供应方独立原值；不利用四舍五入后的比例相加造主力比例。

|标准列|原列|标准单位|真实日原值→标准值|
|---|---|---|---|
|main_net_amount|today_main_net_inflow|元|23285.43→232854300|
|main_net_ratio|today_main_net_inflow_ratio|%|2.74→2.74|
|mega_net_amount|today_mega_order_net_inflow|元|16706.57→167065700|
|mega_net_ratio|today_mega_order_net_inflow_ratio|%|1.97→1.97|
|large_net_amount|today_large_order_net_inflow|元|6578.86→65788600|
|large_net_ratio|today_large_order_net_inflow_ratio|%|0.78→0.78|

主力净额**不是**旧`stock_moneyflow_daily_v2.net_mf_amount`的全档净额，不向该表写入，不以旧字段名称伪装。没有毛买卖额、机构身份、盘中累计或披露可用时刻；不能用于历史截至T市场可知性承诺。支持当前修订的事后查看及已固定发布的复查。无分母时不推导全市场覆盖。

## 身份、版本与缺口

`cn_governance/listing_identity/full/all.parquet`真实记录把`600519.SH`映射到`600519.XSHG`，市场SH，上市2001-08-27；仅当裸码唯一时补其查询别名。标准事实键为证券身份＋交易日，不含渠道。仅准入已核沪深A股；未匹配身份记录`unmatched_symbols`并停止整次选择准入，不猜造身份；早于上市日拒绝。

`main_order_flow_contract/publication/fact`采用既有估值发布模式：合同和分卷证据按批次保存；只有实际业务值变化才追加事实版本。相同输入复投复用原发布，同值重复合并；同键异值且无权威先后拒绝。缺分卷时不能发布、不会撤回旧版；缺观测和字段NULL分别表达。NULL不会填零，负净额允许。缺行不当作撤回或完整分区替换。读取必须指定发布ID并检查证券/日期范围，SQLite只读连接不触发补数。

## 读取接口与证据

`app/platform_data/main_order_flow.py`：

- `prepare_main_order_flow_import(source_root, symbols, start, end)`：校验字典明文、身份、文件与值，返回合同/manifest/规范记录。
- `publish_main_order_flow_import(db, prepared)`：在短事务提交批次和真实改值，拒绝源目录内目标、unmatched、缺分卷及零行。
- `read_main_order_flow_day(db, publication_id, symbol, day)`：返回六列、`instrument_id/day/publication_id/fact_publication_id/status/units/time_mode/limitations`。缺日`missing_observation`，观测存在但列为空仍为`observed`。

本轮唯一真实目标：项目根`_tmp/qdc-business-db-20261208/main-order-flow.sqlite`，发布1，1事实；再次投放`reused=true,changed_facts=0`。机器证据`_tmp/qdc-business-db-20261208/main-order-flow-real.json`含合同、三份只读来源指纹及逐列结果。原始QDC无写操作。正式库、研究绑定和调度均未改。

专属`test_platform_main_order_flow.py`先观察5项NotImplemented失败，再通过；联合估值回归13项通过。覆盖单位、NULL、负净流、固定版、实际修订与旧版、幂等、同值重复、冲突、缺分卷、未匹配身份、日期范围、源稳定及字典变更。真实修订尚无自然到货，修订验证为隔离合成夹具。


## 正常证据入口消费（追加验收）

`app/evidence/facts.py`只在显式注入`published_main_order_flow_reader(symbol, day)`时追加独立`main_order_flow`层，中文标题“主力及大单净流入”。未注入时原响应不新增该层；`capital_flow/net_mf_amount`、原资金评分、readiness和严格评价没有替换。API通过`fact_main_order_flow_reader`依赖注入，默认None，参数直接传递，无旧签名兼容分支。要求明确证券日；六列单位逐项校验，金额非yuan或占比非percent均拒绝，绝不只改展示标签。NULL保持NULL并将该层标记partial，缺日missing。

真实验收：隔离`main-order-flow-http-control.sqlite`按应用`init_db()`正常schema新建，其余事实为空。正常应用HTTP `GET /api/v2/evidence/facts?trade_date=2026-09-01&stock_code=600519.SH`返回200/ok=true；独立主力层passed，发布1，六列与上表一致；旧capital_flow仍missing。HTTP仅回读资金SQLite发布1，不重读QDC原卷、不调用模型、不接生产。发布库前后SHA256相同。证据：项目根`_tmp/qdc-business-db-20261208/main-order-flow-http.json`。

消费专属6项先红后绿；联合`test_platform_main_order_flow_evidence.py`、`test_fact_evidence.py`、`test_platform_valuation_evidence.py`、`test_platform_main_order_flow.py`共25 passed。仅1条既有Starlette BlockingPortal弃用warning。测试经沙箱外独立basetemp运行，HTTP测试不与其他隔离库共享控制数据。整个项目测试由主任务统一执行。
