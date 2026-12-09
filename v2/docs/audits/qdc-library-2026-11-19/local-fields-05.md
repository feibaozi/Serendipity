# 本地实见字段：新闻

[返回本地目录](local-inventory.md)。未列不代表零、无单位或可自行推定。

<a id="p142"></a>
## imai_events/disclosure_rt · 实时披露流(巨潮全市场·澄清/异动/风险提示)

文件 1；页脚行数合计 34,457（不等于去重样本数）；字节 1,004,047。目录：`imai_events/disclosure_rt/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ann_id|string|1/1|VARCHAR|编号|
|sec_code|string|1/1|VARCHAR|标的代码|
|sec_name|string|1/1|VARCHAR|标的名称|
|market|string|1/1|VARCHAR|市场|
|security_id|string|1/1|VARCHAR|编号|
|title|string|1/1|VARCHAR|标题|
|category|string|1/1|VARCHAR|分类|
|disclosure_time|string|1/1|VARCHAR|时间|
|pdf_url|string|1/1|VARCHAR|公告 PDF 链接|
|first_seen|string|1/1|VARCHAR|首次出现日期|
|node|string|1/1|VARCHAR|节点|
|ingested_at|string|1/1|VARCHAR|入库时间|

<a id="p143"></a>
## imai_events/event · 财报/预告经济事件(is_primary)

文件 11；页脚行数合计 40,681（不等于去重样本数）；字节 1,189,242。目录：`imai_events/event/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|event_id|string|11/11|VARCHAR|编号|
|market|string|11/11|VARCHAR|市场|
|security_id|string|11/11|VARCHAR|编号|
|event_type|string|11/11|VARCHAR|类型|
|event_subtype|string|11/11|VARCHAR|事件子类|
|report_period|string|11/11|VARCHAR|报告期|
|report_period_type|string|11/11|VARCHAR|类型|
|report_period_source|string|11/11|VARCHAR|报告期来源|
|disclosure_time|string|11/11|VARCHAR|时间|
|disclosure_date|string|11/11|VARCHAR|日期|
|has_intraday_time|bool|11/11|BOOLEAN|时间|
|first_seen_at|string|11/11|VARCHAR|首次采集时间|
|is_backfill|bool|11/11|BOOLEAN|是否回补|
|available_time|string|11/11|VARCHAR|时间|
|available_date|string|11/11|VARCHAR|日期|
|available_rule|string|11/11|VARCHAR|可用时间规则(何时起可被使用,防未来数据)|
|source_id|string|11/11|VARCHAR|编号|
|source_document_id|string|11/11|VARCHAR|编号|
|title_text|string|11/11|VARCHAR|标题|
|label_confidence|double|11/11|DOUBLE|标注置信度|
|label_method|string|11/11|VARCHAR|标注方法|
|rule_version|string|11/11|VARCHAR|规则版本|
|evidence_text|string|11/11|VARCHAR|依据原文|
|review_status|string|11/11|VARCHAR|复核状态|
|ingested_at|string|11/11|VARCHAR|入库时间|
|is_primary|bool|11/11|BOOLEAN|是否主事件|

<a id="p144"></a>
## imai_events/event_wave2 · 9类公司行动事件

文件 11；页脚行数合计 90,856（不等于去重样本数）；字节 4,328,786。目录：`imai_events/event_wave2/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|event_id|string|11/11|VARCHAR|编号|
|market|string|11/11|VARCHAR|市场|
|security_id|string|11/11|VARCHAR|编号|
|event_type|string|11/11|VARCHAR|类型|
|event_subtype|string|11/11|VARCHAR|事件子类|
|report_period|int32|11/11|INTEGER|报告期|
|report_period_type|int32|11/11|INTEGER|类型|
|report_period_source|int32|11/11|INTEGER|报告期来源|
|disclosure_time|string|11/11|VARCHAR|时间|
|disclosure_date|string|11/11|VARCHAR|日期|
|has_intraday_time|bool|11/11|BOOLEAN|时间|
|first_seen_at|string|11/11|VARCHAR|首次采集时间|
|is_backfill|bool|11/11|BOOLEAN|是否回补|
|available_time|string|11/11|VARCHAR|时间|
|available_date|string|11/11|VARCHAR|日期|
|available_rule|string|11/11|VARCHAR|可用时间规则(何时起可被使用,防未来数据)|
|source_id|string|11/11|VARCHAR|编号|
|source_document_id|string|11/11|VARCHAR|编号|
|title_text|string|11/11|VARCHAR|标题|
|label_confidence|decimal128(3, 2)|11/11|DECIMAL(3,2)|标注置信度|
|label_method|string|11/11|VARCHAR|标注方法|
|rule_version|string|11/11|VARCHAR|规则版本|
|evidence_text|int32|11/11|INTEGER|依据原文|
|review_status|string|11/11|VARCHAR|复核状态|
|ingested_at|string|11/11|VARCHAR|入库时间|

<a id="p145"></a>
## imai_events/forecast_value · 业绩预告抽取值

文件 1；页脚行数合计 79,019（不等于去重样本数）；字节 1,903,155。目录：`imai_events/forecast_value/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|event_id|string|1/1|VARCHAR|编号|
|security_id|string|1/1|VARCHAR|编号|
|report_period|string|1/1|VARCHAR|报告期|
|report_period_type|string|1/1|VARCHAR|类型|
|forecast_type|string|1/1|VARCHAR|类型|
|np_low|double|1/1|DOUBLE|预告净利润下限|
|np_high|double|1/1|DOUBLE|预告净利润上限|
|yoy_low|double|1/1|DOUBLE|预告同比下限(%)|
|yoy_high|double|1/1|DOUBLE|预告同比上限(%)|
|extract_confidence|double|1/1|DOUBLE|抽取置信度|
|rule_version|string|1/1|VARCHAR|规则版本|

<a id="p146"></a>
## imai_events/fulfillment · 预告兑现链(预测vs实际)

文件 1；页脚行数合计 79,019（不等于去重样本数）；字节 3,152,553。目录：`imai_events/fulfillment/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|forecast_event_id|string|1/1|VARCHAR|编号|
|security_id|string|1/1|VARCHAR|编号|
|report_period|string|1/1|VARCHAR|报告期|
|forecast_type|string|1/1|VARCHAR|类型|
|forecast_np_low|double|1/1|DOUBLE|预告净利润下限|
|forecast_np_high|double|1/1|DOUBLE|预告净利润上限|
|actual_np|double|1/1|DOUBLE|实际净利润|
|within_range|bool|1/1|BOOLEAN|实际是否落在预告区间内|
|gap_abs|double|1/1|DOUBLE|实际与预告的偏差|
|gap_pct|double|1/1|DOUBLE|百分比|
|status|string|1/1|VARCHAR|状态|
|forecast_available_date|string|1/1|VARCHAR|日期|
|actual_available_date|string|1/1|VARCHAR|日期|
|resolved_date|string|1/1|VARCHAR|日期|
|rule_version|string|1/1|VARCHAR|规则版本|

<a id="p147"></a>
## imai_events/revision · 业绩更正链

文件 1；页脚行数合计 7,314（不等于去重样本数）；字节 193,185。目录：`imai_events/revision/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|revision_event_id|string|1/1|VARCHAR|编号|
|security_id|string|1/1|VARCHAR|编号|
|report_period|string|1/1|VARCHAR|报告期|
|original_event_id|string|1/1|VARCHAR|编号|
|revision_disclosure_time|string|1/1|VARCHAR|时间|
|revision_available_time|string|1/1|VARCHAR|时间|
|revised_np_low|double|1/1|DOUBLE|更正后净利润下限|
|revised_np_high|double|1/1|DOUBLE|更正后净利润上限|
|link_status|string|1/1|VARCHAR|关联状态|
|rule_version|string|1/1|VARCHAR|规则版本|

<a id="p148"></a>
## imai_infolayer/news_anchor_leadlag · 新闻↔公告 lead-lag(传闻先行·主线)

文件 11；页脚行数合计 40,681（不等于去重样本数）；字节 756,714。目录：`imai_infolayer/news_anchor_leadlag/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|event_id|string|11/11|VARCHAR|编号|
|symbol|string|11/11|VARCHAR|标的代码|
|event_type|string|11/11|VARCHAR|类型|
|disclosure_date|string|11/11|VARCHAR|日期|
|disc_ts|timestamp[us]|11/11|TIMESTAMP|公告时间|
|pre7_news_cnt|int64|11/11|BIGINT|数量|
|pre1_news_cnt|int64|11/11|BIGINT|数量|
|has_pre_news|bool|11/11|BOOLEAN|公告前是否已有新闻|
|earliest_pre_ts|timestamp[us]|11/11|TIMESTAMP|最早一条先行新闻时间|
|lead_minutes|int64|11/11|BIGINT|新闻领先公告的分钟数|
|post2_news_cnt|int64|11/11|BIGINT|数量|

<a id="p149"></a>
## imai_infolayer/news_security_link · 新闻→个股PIT链接

文件 11；页脚行数合计 380,410（不等于去重样本数）；字节 7,436,724。目录：`imai_infolayer/news_security_link/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|news_id|string|11/11|VARCHAR|新闻编号(对应新闻统一库的 news_id)|
|symbol|string|11/11|VARCHAR|标的代码|
|matched_name|string|11/11|VARCHAR|新闻里命中的股票名称(可能是曾用名、港股名称或代码)|
|publish_time|string|11/11|VARCHAR|新闻发布时间|
|available_date|string|11/11|VARCHAR|可用日期(按交易日历映射后最早可用于交易的日期)|
|match_field|string|11/11|VARCHAR|首次命中位置(title 标题区/body 正文/code 仅代码)|

<a id="p150"></a>
## imai_infolayer/news_security_link_scored · 新闻→个股链接+相关性评分(主角/关联/顺带)

文件 11；页脚行数合计 380,410（不等于去重样本数）；字节 7,979,974。目录：`imai_infolayer/news_security_link_scored/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|news_id|string|11/11|VARCHAR|新闻编号(对应新闻统一库的 news_id)|
|symbol|string|11/11|VARCHAR|标的代码|
|matched_name|string|11/11|VARCHAR|新闻里命中的股票名称(可能是曾用名、港股名称或代码)|
|publish_time|string|11/11|VARCHAR|新闻发布时间|
|available_date|string|11/11|VARCHAR|可用日期(按交易日历映射后最早可用于交易的日期)|
|match_field|string|11/11|VARCHAR|首次命中位置(title 标题区/body 正文/code 仅代码)|
|is_repost|bool|11/11|BOOLEAN|是否转载|
|relevance|int32|11/11|INTEGER|相关性评分 0-100(按角色打分,不是涨跌概率)|
|rel_tier|string|11/11|VARCHAR|相关层级(high 公司主体或单独异动/mid 板块名单、被点评/low 顺带提及、研报作者等)|
|role|string|11/11|VARCHAR|该股在这条新闻里的角色:subject 公司主体/market 行情异动/opinion_source 研报作者/rated 被点评标的/related·mention 顺带提及/group 集团层面/compare 仅作比较|
|alias_type|string|11/11|VARCHAR|命中名称的类型(name 证券简称/former 曾用名/hkname 港股名称/base 去前后缀简称/st_variant ST变体/code 仅代码)|
|mention_count|int32|11/11|INTEGER|该股在这条新闻里被提及的次数|
|n_symbols|int32|11/11|INTEGER|这条新闻一共关联了多少只股票|
|code_hit|bool|11/11|BOOLEAN|新闻里是否出现了该股的股票代码|
|hk_ctx|bool|11/11|BOOLEAN|是否港股语境(标题区出现港股/H股)|
|pre_list|bool|11/11|BOOLEAN|新闻发布日是否早于该股 A 股上市日(H 股先上市、上市辅导期等);做 A 股回测请先筛 false|

<a id="p151"></a>
## imai_infolayer/panel_news_symbol_daily · 信息脉冲日频面板(股×日)

文件 1；页脚行数合计 925,769（不等于去重样本数）；字节 4,607,241。目录：`imai_infolayer/panel_news_symbol_daily/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|1/1|VARCHAR|标的代码|
|trade_date|string|1/1|VARCHAR|交易日|
|news_cnt|int64|1/1|BIGINT|数量|
|novel_cnt|int64|1/1|BIGINT|数量|
|src_cnt|int64|1/1|BIGINT|数量|
|title_hit_cnt|int64|1/1|BIGINT|数量|
|risk_cnt|int64|1/1|BIGINT|数量|
|policy_cnt|int64|1/1|BIGINT|数量|

<a id="p152"></a>
## imai_infolayer/policy_enforcement_link · 政策执行→个股链接

文件 1；页脚行数合计 450（不等于去重样本数）；字节 18,322。目录：`imai_infolayer/policy_enforcement_link/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|policy_id|string|1/1|VARCHAR|编号|
|security_id|string|1/1|VARCHAR|编号|
|matched_name|string|1/1|VARCHAR|名称|
|publish_date|string|1/1|VARCHAR|日期|
|available_date|string|1/1|VARCHAR|日期|

<a id="p166"></a>
## imai_news · ★新闻统一库(四源合并·按首发时间去重)

文件 2；页脚行数合计 925,799（不等于去重样本数）；字节 196,967,167。目录：`imai_news/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-11, 2026

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|news_id|string|2/2|VARCHAR|编号|
|source|string|2/2|VARCHAR|数据来源|
|publish_time|string|2/2|VARCHAR|时间|
|publish_precision|string|2/2|VARCHAR|发布时间精度|
|title|string|2/2|VARCHAR|标题|
|body|string|2/2|VARCHAR|正文|
|content_hash|string|2/2|VARCHAR|正文指纹(去重用)|
|available_date|string|2/2|VARCHAR|日期|
|available_time|string|2/2|VARCHAR|时间|
|available_rule|string|2/2|VARCHAR|可用时间规则(何时起可被使用,防未来数据)|
|is_repost|bool|2/2|BOOLEAN|是否转载|
|origin_news_id|string|2/2|VARCHAR|编号|
|rule_version|string|2/2|VARCHAR|规则版本|

<a id="p167"></a>
## news_flash · 新闻快讯包(三源)

文件 11；页脚行数合计 867,586（不等于去重样本数）；字节 115,976,027。目录：`news_flash/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|source|string|11/11|VARCHAR|来源:新浪财经 7×24 / 东方财富快讯 / 同花顺财经新闻|
|ts|string|11/11|VARCHAR|新闻时间|
|title|string|11/11|VARCHAR|标题|
|content|string|11/11|VARCHAR|内容|
