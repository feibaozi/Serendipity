# 当前版财务最小合同与验收

范围：`920306.BJ`（天元重工），报告期`2026-09-30`。当前源指标5项及独立加权ROE已完成工程隔离发布、固定版本读取及独立披露HTTP入口验收；未接旧事实交易日路由或旧评分，不构成财务全域或历史可知准入。

## 身份与时间

当前`listing_identity`精确匹配`920306.XBSE`、名称“天元重工”，上市日期2026-10-29。报告期早于上市不按行情非法处理；保存`listed_at_report_date=false`、`identity_relation=current_issuer_association`，仅说明当前发行人关联，不能证明历史时点的证券身份或信息可得。

指标原行`NOTICE_DATE=UPDATE_DATE=2026-10-21 00:00:00`、`REPORT_TYPE=三季报`、`CURRENCY=CNY`。披露精度按日期保存；午夜不视为精确披露时刻，UPDATE_DATE不当作独立修订序号。`consolidation_scope=unknown`；“三季报”不能证明合并范围。`time_mode=current_source_revision`；尚无原披露与真实修订双版本证据。

此前`688845.SH`、`301661.SZ`两样本仍无身份匹配，原观测和unmatched记录保留。它们不代表整个9月卷：该卷22条代码中，920306.BJ、920309.BJ、920067.BJ有当前身份依据。本纵切仅选920306。

## 字段合同

所有值均保留供应方百分数，1表示1%；不进行财务推导、年化、币种换算或评分。

|原字段|独立输出|原字段明确含义|真实值|
|---|---|---|---:|
|XSMLL|sales_gross_margin_pct|销售毛利率(%)|26.1116499079|
|XSJLL|sales_net_margin_pct|销售净利率(%)|10.8598151852|
|ZCFZL|debt_to_assets_pct|资产负债率(%)|45.2368516181|
|TOTALOPERATEREVETZ|total_operating_revenue_yoy_pct|营业总收入同比增长(%)|28.525282641022|
|PARENTNETPROFITTZ|parent_netprofit_yoy_pct|归母净利润同比增长(%)|66.928124950999|
|ROEJQ|weighted_roe_pct|净资产收益率(加权,%)|7.5|

不把加权ROE写入旧`roe`，不把营业总收入同比写成营业收入同比。现有`financial_derivation`使用的上年同期权益均值、归母净利率和有符号基数增长公式均不硬套本来源字段。定义字典明文改变、身份/名称冲突、非有限数或缺源观测拒绝发布；NULL保留，来源币种原样保留，合并范围未知不会填造。

## 实现与读取接口

模块：`v2/backend/app/platform_data/financial_import.py`，复用现有PyArrow稳定读取/哈希与SQLite不可变发布模式，无新依赖或通用抽象。

```python
prepared = prepare_financial_import(source_root, ['920306.BJ'], '2026-09-30')
publication = publish_financial_import(isolated_db_path, prepared)
result = read_financial_period(isolated_db_path, publication['publication_id'],
                               '920306.BJ', '2026-09-30')
```

固定publication为必填，不提供隐式latest；读库用`mode=ro`，源与数据库缺失不会触网。输出身份、上市日期/报告期是否已上市、来源代码/名称、报告日、披露精度、来源原始日期、更新日期、币种、未知合并范围、定义/单位/限制与源文件指纹。当前源映射支持规范证券代码或显式市场后缀，不按证券代码前缀臆测市场。

事实以6个独立REAL列及证券/报告日、披露日、报告类型、币种存储，主键`(instrument_id, report_period, publication_id)`。本批身份仅存manifest identities；固定来源/关联类型/unknown合并范围仅存contract；供应方更新日期与原始日期文本存manifest observations。

发布覆盖所选完整小范围；相同准备件重投复用发布ID，源版本变化形成新发布观察，固定旧发布结果保留。仅业务值变化追加事实版本，UPDATE_DATE单独改变不重复事实；读取按所选publication上界找该对象/报告期事实，并合并该批固定metadata。缺任何选定观测即拒绝发布，不把缺源当撤回或回填。来源文件与目标库路径隔离，禁止写入QDC目录。

正常消费入口：`GET /api/v2/evidence/financial-disclosure?stock_code=920306.BJ&report_period=2026-09-30`，复用`EvidenceResponse`。`financial_disclosure_reader`依赖必须绑定明确数据库及publication；未配置返回`ok=false/status=unavailable`，不触网。报告期不混进`/evidence/facts`交易日，不写旧财务表或六指标评分。

## 已执行验收

- 专属TDD：先观察缺模块红测；类型化/date对象/metadata去重及HTTP各先观察红测，再实现。`test_platform_financial_import.py`13项、`test_platform_financial_http.py`3项通过，覆盖重投、固定旧版、NULL、身份无匹配、日期精度、unknown合并范围、币种原样、定义变化、重复/冲突、类型化列、Arrow日期对象、仅更新时刻不增事实、范围和只读字节不变。
- 真源工程读取与隔离发布：920306真实原卷首次发布ID1、changed_facts=1；重投仍ID1、changed_facts=0；固定版本读回上述6项原值及元数据。QDC字典/身份/指标三份源指纹前后一致。
- 修订与NULL使用**真源复制件的工程模拟**：先只改复制件UPDATE_DATE，形成pub2但changed_facts=0，事实仍1行，旧批更新日期不漂；再改XSJLL为NULL形成pub3，changed_facts=1，旧版本仍读10.8598151852，新版读NULL。该模拟不冒充供应商真实修订证据。
- 真源隔离pub1经正常FastAPI HTTP只读入口返回200/ok；全部值/metadata与固定reader一致。验收封住prepare/PyArrow读取，源读次数为0，SQLite前后SHA-256一致。未配置依赖返回明确不可用。

当前证据：`_tmp/qdc-business-db-20261208/financial-typed-real-verification.json`、`financial-http-real-verification.json`；真实隔离库`financial-typed-real/real.sqlite`，模拟库`financial-typed-real/engineering-revisions.sqlite`；身份全卷定向核对`financial-september-identity-coverage.json`及先前两样本`financial-identity-verification.json`。早期`financial-real-verification.json`仅是已废弃开发schema的实际回执，未迁移、未作当前类型化验收依据。

独立HTTP入口已验，常驻服务默认依赖仍未配置，不代表已有页面已切源。原披露/真实修订、历史已知时刻、合并范围、全市场覆盖仍未认证。没有模型调用、正式研究计算或生产库写入。
