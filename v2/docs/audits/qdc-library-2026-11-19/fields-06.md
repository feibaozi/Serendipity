# 新闻：表与字段

[返回逐表索引](tables.md)。字段按官网顺序；未列表示官方该格为空。

<a id="t178"></a>
## 财报/预告经济事件(is_primary)

目录键：`imai_events/event`；官方子目录：`event`；[官网表项](https://qdc-data.com/library.html#imai_events/event) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_events)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|event_id|VARCHAR|编号|
|2|market|VARCHAR|市场|
|3|security_id|VARCHAR|编号|
|4|event_type|VARCHAR|类型|
|5|event_subtype|VARCHAR|事件子类|
|6|report_period|VARCHAR|报告期|
|7|report_period_type|VARCHAR|类型|
|8|report_period_source|VARCHAR|报告期来源|
|9|disclosure_time|VARCHAR|时间|
|10|disclosure_date|VARCHAR|日期|
|11|has_intraday_time|BOOLEAN|时间|
|12|first_seen_at|VARCHAR|首次采集时间|
|13|is_backfill|BOOLEAN|是否回补|
|14|available_time|VARCHAR|时间|
|15|available_date|VARCHAR|日期|
|16|available_rule|VARCHAR|可用时间规则(何时起可被使用,防未来数据)|
|17|source_id|VARCHAR|编号|
|18|source_document_id|VARCHAR|编号|
|19|title_text|VARCHAR|标题|
|20|label_confidence|DOUBLE|标注置信度|
|21|label_method|VARCHAR|标注方法|
|22|rule_version|VARCHAR|规则版本|
|23|evidence_text|VARCHAR|依据原文|
|24|review_status|VARCHAR|复核状态|
|25|ingested_at|VARCHAR|入库时间|
|26|is_primary|BOOLEAN|是否主事件|

<a id="t179"></a>
## 9类公司行动事件

目录键：`imai_events/event_wave2`；官方子目录：`event_wave2`；[官网表项](https://qdc-data.com/library.html#imai_events/event_wave2) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_events)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|event_id|VARCHAR|编号|
|2|market|VARCHAR|市场|
|3|security_id|VARCHAR|编号|
|4|event_type|VARCHAR|类型|
|5|event_subtype|VARCHAR|事件子类|
|6|report_period|INTEGER|报告期|
|7|report_period_type|INTEGER|类型|
|8|report_period_source|INTEGER|报告期来源|
|9|disclosure_time|VARCHAR|时间|
|10|disclosure_date|VARCHAR|日期|
|11|has_intraday_time|BOOLEAN|时间|
|12|first_seen_at|VARCHAR|首次采集时间|
|13|is_backfill|BOOLEAN|是否回补|
|14|available_time|VARCHAR|时间|
|15|available_date|VARCHAR|日期|
|16|available_rule|VARCHAR|可用时间规则(何时起可被使用,防未来数据)|
|17|source_id|VARCHAR|编号|
|18|source_document_id|VARCHAR|编号|
|19|title_text|VARCHAR|标题|
|20|label_confidence|DECIMAL(3,2)|标注置信度|
|21|label_method|VARCHAR|标注方法|
|22|rule_version|VARCHAR|规则版本|
|23|evidence_text|INTEGER|依据原文|
|24|review_status|VARCHAR|复核状态|
|25|ingested_at|VARCHAR|入库时间|

<a id="t180"></a>
## 业绩预告抽取值

目录键：`imai_events/forecast_value`；官方子目录：`forecast_value`；[官网表项](https://qdc-data.com/library.html#imai_events/forecast_value) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_events)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|event_id|VARCHAR|编号|
|2|security_id|VARCHAR|编号|
|3|report_period|VARCHAR|报告期|
|4|report_period_type|VARCHAR|类型|
|5|forecast_type|VARCHAR|类型|
|6|np_low|DOUBLE|预告净利润下限|
|7|np_high|DOUBLE|预告净利润上限|
|8|yoy_low|DOUBLE|预告同比下限(%)|
|9|yoy_high|DOUBLE|预告同比上限(%)|
|10|extract_confidence|DOUBLE|抽取置信度|
|11|rule_version|VARCHAR|规则版本|

<a id="t181"></a>
## 预告兑现链(预测vs实际)

目录键：`imai_events/fulfillment`；官方子目录：`fulfillment`；[官网表项](https://qdc-data.com/library.html#imai_events/fulfillment) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_events)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|forecast_event_id|VARCHAR|编号|
|2|security_id|VARCHAR|编号|
|3|report_period|VARCHAR|报告期|
|4|forecast_type|VARCHAR|类型|
|5|forecast_np_low|DOUBLE|预告净利润下限|
|6|forecast_np_high|DOUBLE|预告净利润上限|
|7|actual_np|DOUBLE|实际净利润|
|8|within_range|BOOLEAN|实际是否落在预告区间内|
|9|gap_abs|DOUBLE|实际与预告的偏差|
|10|gap_pct|DOUBLE|百分比|
|11|status|VARCHAR|状态|
|12|forecast_available_date|VARCHAR|日期|
|13|actual_available_date|VARCHAR|日期|
|14|resolved_date|VARCHAR|日期|
|15|rule_version|VARCHAR|规则版本|

<a id="t182"></a>
## 业绩更正链

目录键：`imai_events/revision`；官方子目录：`revision`；[官网表项](https://qdc-data.com/library.html#imai_events/revision) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_events)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|revision_event_id|VARCHAR|编号|
|2|security_id|VARCHAR|编号|
|3|report_period|VARCHAR|报告期|
|4|original_event_id|VARCHAR|编号|
|5|revision_disclosure_time|VARCHAR|时间|
|6|revision_available_time|VARCHAR|时间|
|7|revised_np_low|DOUBLE|更正后净利润下限|
|8|revised_np_high|DOUBLE|更正后净利润上限|
|9|link_status|VARCHAR|关联状态|
|10|rule_version|VARCHAR|规则版本|

<a id="t183"></a>
## 实时披露流(巨潮全市场·澄清/异动/风险提示)

目录键：`imai_events/disclosure_rt`；官方子目录：`disclosure_rt`；[官网表项](https://qdc-data.com/library.html#imai_events/disclosure_rt) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_events)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ann_id|VARCHAR|编号|
|2|sec_code|VARCHAR|标的代码|
|3|sec_name|VARCHAR|标的名称|
|4|market|VARCHAR|市场|
|5|security_id|VARCHAR|编号|
|6|title|VARCHAR|标题|
|7|category|VARCHAR|分类|
|8|disclosure_time|VARCHAR|时间|
|9|pdf_url|VARCHAR|公告 PDF 链接|
|10|first_seen|VARCHAR|首次出现日期|
|11|node|VARCHAR|节点|
|12|ingested_at|VARCHAR|入库时间|

<a id="t184"></a>
## 新闻→个股PIT链接

目录键：`imai_infolayer/news_security_link`；官方子目录：`news_security_link`；[官网表项](https://qdc-data.com/library.html#imai_infolayer/news_security_link) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_infolayer)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|news_id|VARCHAR|新闻编号(对应新闻统一库的 news_id)|
|2|symbol|VARCHAR|标的代码|
|3|matched_name|VARCHAR|新闻里命中的股票名称(可能是曾用名、港股名称或代码)|
|4|publish_time|VARCHAR|新闻发布时间|
|5|available_date|VARCHAR|可用日期(按交易日历映射后最早可用于交易的日期)|
|6|match_field|VARCHAR|首次命中位置(title 标题区/body 正文/code 仅代码)|

<a id="t185"></a>
## 新闻→个股链接+相关性评分(主角/关联/顺带)

目录键：`imai_infolayer/news_security_link_scored`；官方子目录：`news_security_link_scored`；[官网表项](https://qdc-data.com/library.html#imai_infolayer/news_security_link_scored) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_infolayer)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|news_id|VARCHAR|新闻编号(对应新闻统一库的 news_id)|
|2|symbol|VARCHAR|标的代码|
|3|matched_name|VARCHAR|新闻里命中的股票名称(可能是曾用名、港股名称或代码)|
|4|publish_time|VARCHAR|新闻发布时间|
|5|available_date|VARCHAR|可用日期(按交易日历映射后最早可用于交易的日期)|
|6|match_field|VARCHAR|首次命中位置(title 标题区/body 正文/code 仅代码)|
|7|is_repost|BOOLEAN|是否转载|
|8|relevance|INTEGER|相关性评分 0-100(按角色打分,不是涨跌概率)|
|9|rel_tier|VARCHAR|相关层级(high 公司主体或单独异动/mid 板块名单、被点评/low 顺带提及、研报作者等)|
|10|role|VARCHAR|该股在这条新闻里的角色:subject 公司主体/market 行情异动/opinion_source 研报作者/rated 被点评标的/related·mention 顺带提及/group 集团层面/compare 仅作比较|
|11|alias_type|VARCHAR|命中名称的类型(name 证券简称/former 曾用名/hkname 港股名称/base 去前后缀简称/st_variant ST变体/code 仅代码)|
|12|mention_count|INTEGER|该股在这条新闻里被提及的次数|
|13|n_symbols|INTEGER|这条新闻一共关联了多少只股票|
|14|code_hit|BOOLEAN|新闻里是否出现了该股的股票代码|
|15|hk_ctx|BOOLEAN|是否港股语境(标题区出现港股/H股)|
|16|pre_list|BOOLEAN|新闻发布日是否早于该股 A 股上市日(H 股先上市、上市辅导期等);做 A 股回测请先筛 false|

<a id="t186"></a>
## 信息脉冲日频面板(股×日)

目录键：`imai_infolayer/panel_news_symbol_daily`；官方子目录：`panel_news_symbol_daily`；[官网表项](https://qdc-data.com/library.html#imai_infolayer/panel_news_symbol_daily) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_infolayer)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|trade_date|VARCHAR|交易日|
|3|news_cnt|BIGINT|数量|
|4|novel_cnt|BIGINT|数量|
|5|src_cnt|BIGINT|数量|
|6|title_hit_cnt|BIGINT|数量|
|7|risk_cnt|BIGINT|数量|
|8|policy_cnt|BIGINT|数量|

<a id="t187"></a>
## 新闻↔公告 lead-lag(传闻先行·主线)

目录键：`imai_infolayer/news_anchor_leadlag`；官方子目录：`news_anchor_leadlag`；[官网表项](https://qdc-data.com/library.html#imai_infolayer/news_anchor_leadlag) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_infolayer)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|event_id|VARCHAR|编号|
|2|symbol|VARCHAR|标的代码|
|3|event_type|VARCHAR|类型|
|4|disclosure_date|VARCHAR|日期|
|5|disc_ts|TIMESTAMP|公告时间|
|6|pre7_news_cnt|BIGINT|数量|
|7|pre1_news_cnt|BIGINT|数量|
|8|has_pre_news|BOOLEAN|公告前是否已有新闻|
|9|earliest_pre_ts|TIMESTAMP|最早一条先行新闻时间|
|10|lead_minutes|BIGINT|新闻领先公告的分钟数|
|11|post2_news_cnt|BIGINT|数量|

<a id="t188"></a>
## 政策执行→个股链接

目录键：`imai_infolayer/policy_enforcement_link`；官方子目录：`policy_enforcement_link`；[官网表项](https://qdc-data.com/library.html#imai_infolayer/policy_enforcement_link) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_infolayer)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|policy_id|VARCHAR|编号|
|2|security_id|VARCHAR|编号|
|3|matched_name|VARCHAR|名称|
|4|publish_date|VARCHAR|日期|
|5|available_date|VARCHAR|日期|

<a id="t189"></a>
## ★新闻统一库(四源合并·按首发时间去重)

目录键：`imai_news`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#imai_news) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_news)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|news_id|VARCHAR|编号|
|2|source|VARCHAR|数据来源|
|3|publish_time|VARCHAR|时间|
|4|publish_precision|VARCHAR|发布时间精度|
|5|title|VARCHAR|标题|
|6|body|VARCHAR|正文|
|7|content_hash|VARCHAR|正文指纹(去重用)|
|8|available_date|VARCHAR|日期|
|9|available_time|VARCHAR|时间|
|10|available_rule|VARCHAR|可用时间规则(何时起可被使用,防未来数据)|
|11|is_repost|BOOLEAN|是否转载|
|12|origin_news_id|VARCHAR|编号|
|13|rule_version|VARCHAR|规则版本|

<a id="t190"></a>
## 新闻联播文字稿

目录键：`news_cctv`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#news_cctv) · [样本与须知](https://qdc-data.com/detail.html?sku=news_cctv)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|日期|
|2|seq|BIGINT|当天第几条新闻(按播出顺序,从 1 起)|
|3|title|VARCHAR|标题|
|4|content|VARCHAR|正文|
|5|source|VARCHAR|数据来源|

<a id="t191"></a>
## 新闻快讯包(三源)

目录键：`news_flash`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#news_flash) · [样本与须知](https://qdc-data.com/detail.html?sku=news_flash)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|source|VARCHAR|来源:新浪财经 7×24 / 东方财富快讯 / 同花顺财经新闻|
|2|ts|VARCHAR|新闻时间|
|3|title|VARCHAR|标题|
|4|content|VARCHAR|内容|
