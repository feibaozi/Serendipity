# 宏观/另类/稀缺：表与字段

[返回逐表索引](tables.md)。字段按官网顺序；未列表示官方该格为空。

<a id="t192"></a>
## 世界银行大宗商品价格(月度·分品种)

目录键：`cmo_commodity/prices`；官方子目录：`prices`；[官网表项](https://qdc-data.com/library.html#cmo_commodity/prices) · [样本与须知](https://qdc-data.com/detail.html?sku=cmo_commodity)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|month|DATE|月份|
|2|commodity|VARCHAR|商品名称|
|3|unit|VARCHAR|单位|
|4|price|DOUBLE|价格|

<a id="t193"></a>
## 世界银行大宗商品价格指数(月度)

目录键：`cmo_commodity/indices`；官方子目录：`indices`；[官网表项](https://qdc-data.com/library.html#cmo_commodity/indices) · [样本与须知](https://qdc-data.com/detail.html?sku=cmo_commodity)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|month|DATE|月份|
|2|index_name|VARCHAR|名称|
|3|value|DOUBLE|价格/指数值|

<a id="t194"></a>
## 中国宏观与产业价格指标(月/旬/周/日 四种频率)

目录键：`cn_macro_monthly/industry_indicator`；官方子目录：`industry_indicator`；[官网表项](https://qdc-data.com/library.html#cn_macro_monthly/industry_indicator) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_macro_monthly)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|indicator|VARCHAR|指标代码|
|2|sub_field|VARCHAR|子指标|
|3|ref_date|DATE|日期|
|4|value|DOUBLE|数值|
|5|src|VARCHAR|数据来源|
|6|fetched_at|TIMESTAMP|抓取时间|

<a id="t195"></a>
## 中国经济宏观(生产·投资·消费·地产)

目录键：`cn_macro_monthly/econ_indicator`；官方子目录：`econ_indicator`；[官网表项](https://qdc-data.com/library.html#cn_macro_monthly/econ_indicator) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_macro_monthly)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|indicator|VARCHAR|指标代码|
|2|sub_field|VARCHAR|子指标|
|3|ref_date|DATE|日期|
|4|period_kind|VARCHAR|期间类型(当月/累计等)|
|5|value_abs|DOUBLE|绝对值|
|6|value_yoy|DOUBLE|同比(%)|
|7|publish_date|DATE|日期|
|8|publish_time|VARCHAR|时间|
|9|src_url|VARCHAR|来源链接|
|10|attach|VARCHAR|附件|
|11|fetched_at|VARCHAR|抓取时间|
|12|doc_id|VARCHAR|编号|

<a id="t196"></a>
## 中国债券收益率曲线(国债/企业债/中短票·各期限·日)

目录键：`cn_rate_cn/bond_yield`；官方子目录：`bond_yield`；[官网表项](https://qdc-data.com/library.html#cn_rate_cn/bond_yield) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_rate_cn)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|日期|
|2|curve|VARCHAR|曲线名称|
|3|tenor|VARCHAR|期限|
|4|yield|DOUBLE|收益率(%)|

<a id="t197"></a>
## Shibor 上海银行间同业拆借利率(隔夜~1年)

目录键：`cn_rate_cn/shibor`；官方子目录：`shibor`；[官网表项](https://qdc-data.com/library.html#cn_rate_cn/shibor) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_rate_cn)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|日期|
|2|tenor|VARCHAR|期限|
|3|rate|DOUBLE|利率(%)|
|4|chg|DOUBLE|涨跌(BP)|

<a id="t198"></a>
## LPR 贷款市场报价利率(1年/5年)

目录键：`cn_rate_cn/lpr`；官方子目录：`lpr`；[官网表项](https://qdc-data.com/library.html#cn_rate_cn/lpr) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_rate_cn)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|日期|
|2|lpr_1y|DOUBLE|1 年期 LPR(%)|
|3|lpr_5y|DOUBLE|5 年期以上 LPR(%)|

<a id="t199"></a>
## Shibor报价数据(各期限定价+涨跌)

目录键：`cn_rate_cn/shibor_quote`；官方子目录：`shibor_quote`；[官网表项](https://qdc-data.com/library.html#cn_rate_cn/shibor_quote) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_rate_cn)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|日期|
|2|tenor|VARCHAR|期限|
|3|quote|DOUBLE|报价(%)|
|4|chg|DOUBLE|涨跌(BP)|

<a id="t200"></a>
## 美国国债收益率曲线(2/5/10/30年·日)

目录键：`cn_rate_cn/us_treasury_yield`；官方子目录：`us_treasury_yield`；[官网表项](https://qdc-data.com/library.html#cn_rate_cn/us_treasury_yield) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_rate_cn)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|日期|
|2|tenor|VARCHAR|期限|
|3|yield|DOUBLE|收益率(%)|

<a id="t201"></a>
## 美国国债实际收益率曲线(TIPS·5~30年·日)

目录键：`cn_rate_cn/us_real_yield`；官方子目录：`us_real_yield`；[官网表项](https://qdc-data.com/library.html#cn_rate_cn/us_real_yield) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_rate_cn)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|日期|
|2|tenor|VARCHAR|期限|
|3|yield|DOUBLE|收益率(%)|

<a id="t202"></a>
## 美国短期国债利率(1月~1年·日)

目录键：`cn_rate_cn/us_short_yield`；官方子目录：`us_short_yield`；[官网表项](https://qdc-data.com/library.html#cn_rate_cn/us_short_yield) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_rate_cn)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|日期|
|2|tenor|VARCHAR|期限|
|3|yield|DOUBLE|收益率(%)|

<a id="t203"></a>
## 美国国债长期利率与长期平均(20年CMT+>10年综合)

目录键：`cn_rate_cn/us_long_rate`；官方子目录：`us_long_rate`；[官网表项](https://qdc-data.com/library.html#cn_rate_cn/us_long_rate) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_rate_cn)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|日期|
|2|lt_composite_over10yr|DOUBLE|10 年以上国债长期综合利率(%)|
|3|treasury_20yr|DOUBLE|20 年期国债收益率(%)|

<a id="t204"></a>
## Shibor报价数据(各报价行 Bid/Ask·隔夜~1年)

目录键：`cn_rate_cn/shibor_quote_bidask`；官方子目录：`shibor_quote_bidask`；[官网表项](https://qdc-data.com/library.html#cn_rate_cn/shibor_quote_bidask) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_rate_cn)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|日期|
|2|quote_bank|VARCHAR|报价行|
|3|overnight_bid|DOUBLE|隔夜 买入报价|
|4|overnight_ask|DOUBLE|隔夜 卖出报价|
|5|bid_1w|DOUBLE|1 周 买入报价|
|6|ask_1w|DOUBLE|1 周 卖出报价|
|7|bid_2w|DOUBLE|2 周 买入报价|
|8|ask_2w|DOUBLE|2 周 卖出报价|
|9|bid_1m|DOUBLE|1 月 买入报价|
|10|ask_1m|DOUBLE|1 月 卖出报价|
|11|bid_3m|DOUBLE|3 月 买入报价|
|12|ask_3m|DOUBLE|3 月 卖出报价|
|13|bid_6m|DOUBLE|6 月 买入报价|
|14|ask_6m|DOUBLE|6 月 卖出报价|
|15|bid_9m|DOUBLE|9 月 买入报价|
|16|ask_9m|DOUBLE|9 月 卖出报价|
|17|bid_1y|DOUBLE|1 年 买入报价|
|18|ask_1y|DOUBLE|1 年 卖出报价|

<a id="t205"></a>
## 美国短期国债银行折现收益率与票面利率(4/8/13/26/52周)

目录键：`cn_rate_cn/us_tbill_discount`；官方子目录：`us_tbill_discount`；[官网表项](https://qdc-data.com/library.html#cn_rate_cn/us_tbill_discount) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_rate_cn)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|日期|
|2|bank_discount_yield_4w|DOUBLE|4 周国债银行折现收益率(%)|
|3|coupon_rate_4w|DOUBLE|比率|
|4|bank_discount_yield_13w|DOUBLE|13 周国债银行折现收益率(%)|
|5|coupon_rate_13w|DOUBLE|比率|
|6|bank_discount_yield_26w|DOUBLE|26 周国债银行折现收益率(%)|
|7|coupon_rate_26w|DOUBLE|比率|
|8|bank_discount_yield_52w|DOUBLE|52 周国债银行折现收益率(%)|
|9|coupon_rate_52w|DOUBLE|比率|
|10|bank_discount_yield_8w|DOUBLE|8 周国债银行折现收益率(%)|
|11|coupon_rate_8w|DOUBLE|比率|
|12|bank_discount_yield_17w|DOUBLE|17 周国债银行折现收益率(%)|
|13|coupon_rate_17w|DOUBLE|比率|
|14|bank_discount_yield_6w|DOUBLE|6 周国债银行折现收益率(%)|
|15|coupon_rate_6w|DOUBLE|比率|

<a id="t206"></a>
## 美国能源署(EIA)能源数据·原油/天然气/电力等时间序列(观测值)

目录键：`imai_eia/eia_obs`；官方子目录：`eia_obs`；[官网表项](https://qdc-data.com/library.html#imai_eia/eia_obs) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_eia)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|series_id|VARCHAR|编号|
|2|period|VARCHAR|报告期/期间|
|3|val|DOUBLE|数值|

<a id="t207"></a>
## EIA 指标目录(series 元数据)

目录键：`imai_eia/eia_series`；官方子目录：`eia_series`；[官网表项](https://qdc-data.com/library.html#imai_eia/eia_series) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_eia)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|series_id|VARCHAR|编号|
|2|series_name|VARCHAR|名称|
|3|unit|VARCHAR|单位|
|4|freq|VARCHAR|频率|
|5|geo|VARCHAR|地区|
|6|category|VARCHAR|分类|
|7|start_period|VARCHAR|序列起始期|
|8|end_period|VARCHAR|序列结束期|
|9|src|VARCHAR|数据来源|

<a id="t208"></a>
## 美股机构持仓·13F明细(机构x股x季)

目录键：`imai_insthold/us_13f_holding`；官方子目录：`us_13f_holding`；[官网表项](https://qdc-data.com/library.html#imai_insthold/us_13f_holding) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_insthold)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|period|DATE|报告期/期间|
|2|cik|VARCHAR|SEC 中央索引码(CIK)|
|3|manager_name|VARCHAR|名称|
|4|mgr_state|VARCHAR|机构所在州|
|5|accession|VARCHAR|13F 申报编号|
|6|stype|VARCHAR|申报类型|
|7|cusip|VARCHAR|证券 CUSIP 码|
|8|issuer|VARCHAR|发行人(公司名称)|
|9|title_of_class|VARCHAR|证券类别|
|10|value_usd_k|BIGINT|持仓市值(千美元)|
|11|shares|BIGINT|持股数量|
|12|sh_prn|VARCHAR|单位(SH=股,PRN=本金)|
|13|putcall|VARCHAR|期权方向(Put/Call)|

<a id="t209"></a>
## 美股13F申报台账(机构x季)

目录键：`imai_insthold/us_13f_filing`；官方子目录：`us_13f_filing`；[官网表项](https://qdc-data.com/library.html#imai_insthold/us_13f_filing) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_insthold)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|accession|VARCHAR|13F 申报编号|
|2|cik|VARCHAR|SEC 中央索引码(CIK)|
|3|manager_name|VARCHAR|名称|
|4|mgr_state|VARCHAR|机构所在州|
|5|period|DATE|报告期/期间|
|6|stype|VARCHAR|申报类型|
|7|is_amendment|VARCHAR|是否修正申报|

<a id="t210"></a>
## A股机构持仓(基金/QFII/社保/券商/保险/信托x股x季)

目录键：`imai_insthold/cn_inst_hold`；官方子目录：`cn_inst_hold`；[官网表项](https://qdc-data.com/library.html#imai_insthold/cn_inst_hold) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_insthold)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|report_date|DATE|报告期|
|2|symbol|VARCHAR|标的代码|
|3|code|VARCHAR|标的代码|
|4|name|VARCHAR|名称|
|5|org_type|VARCHAR|类型|
|6|org_type_name|VARCHAR|名称|
|7|hold_num|BIGINT|数量|
|8|total_shares|DOUBLE|股本|
|9|hold_value|DOUBLE|持股市值|
|10|free_ratio|DOUBLE|比率|
|11|holdcha|VARCHAR|持股变动|
|12|holdcha_num|DOUBLE|数量|
|13|holdcha_ratio|DOUBLE|比率|

<a id="t211"></a>
## 港股大股东权益披露SDI(增减持事件)

目录键：`imai_insthold/hk_sdi`；官方子目录：`hk_sdi`；[官网表项](https://qdc-data.com/library.html#imai_insthold/hk_sdi) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_insthold)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|code|VARCHAR|标的代码|
|2|symbol|VARCHAR|标的代码|
|3|internal_id|VARCHAR|编号|
|4|rel_date|DATE|日期|
|5|holder_name|VARCHAR|名称|
|6|reason|VARCHAR|原因|
|7|ls|VARCHAR|好仓/淡仓(L/S)|
|8|shares_involved|DOUBLE|涉及股数|
|9|interest_shares|DOUBLE|股本|
|10|value_hkd|DOUBLE|涉及金额(港元)|
|11|stake_pct|DOUBLE|百分比|
|12|stake_chg_pct|DOUBLE|百分比|
|13|source|VARCHAR|数据来源|
|14|form_serial|VARCHAR|披露表格编号|
|15|avg_price|DOUBLE|均价|

<a id="t212"></a>
## A股逐机构持仓·十大流通股东(机构×股×季,含增减持)

目录键：`imai_insthold/cn_inst_top`；官方子目录：`cn_inst_top`；[官网表项](https://qdc-data.com/library.html#imai_insthold/cn_inst_top) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_insthold)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|report_date|DATE|报告期|
|2|symbol|VARCHAR|标的代码|
|3|code|VARCHAR|标的代码|
|4|name|VARCHAR|名称|
|5|holder_name|VARCHAR|名称|
|6|holder_type|VARCHAR|类型|
|7|is_org|VARCHAR|是否机构股东|
|8|holder_rank|VARCHAR|股东名次|
|9|hold_num|VARCHAR|数量|
|10|hold_ratio|VARCHAR|比率|
|11|free_ratio|VARCHAR|比率|
|12|hold_num_change|VARCHAR|数量|
|13|change_name|VARCHAR|名称|
|14|change_ratio|VARCHAR|比率|

<a id="t213"></a>
## A股公募基金全持仓明细(基金×股×季,全部持仓非仅前十大)

目录键：`imai_insthold/cn_fund_hold`；官方子目录：`cn_fund_hold`；[官网表项](https://qdc-data.com/library.html#imai_insthold/cn_fund_hold) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_insthold)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|fund_code|VARCHAR|代码|
|2|report_date|DATE|报告期|
|3|code|VARCHAR|标的代码|
|4|symbol|VARCHAR|标的代码|
|5|stock_name|VARCHAR|名称|
|6|pct_nav|VARCHAR|占基金净值比例(%)|
|7|hold_shares_wan|VARCHAR|股本|
|8|hold_value_wan|VARCHAR|持股市值(万元)|

<a id="t214"></a>
## 机构增减持面板(跨市场·公司×报告期:增持/减持/新进/退出机构家数)

目录键：`imai_insthold/inst_holding_panel`；官方子目录：`inst_holding_panel`；[官网表项](https://qdc-data.com/library.html#imai_insthold/inst_holding_panel) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_insthold)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|market|VARCHAR|市场|
|2|symbol|VARCHAR|标的代码|
|3|key_id|VARCHAR|编号|
|4|name|VARCHAR|名称|
|5|report_date|DATE|报告期|
|6|inst_cnt_now|INTEGER|数量|
|7|inst_cnt_prev|INTEGER|数量|
|8|n_increase|INTEGER|增持机构数|
|9|n_decrease|INTEGER|减持机构数|
|10|n_new|INTEGER|新进机构数|
|11|n_exit|INTEGER|退出机构数|
|12|net_add_cnt|INTEGER|数量|
|13|inst_hold_qty|DOUBLE|机构合计持股数|
|14|inst_hold_pct|DOUBLE|百分比|
|15|src|VARCHAR|数据来源|
|16|coverage_flag|VARCHAR|标记|
|17|built_at|TIMESTAMP|生成时间|

<a id="t215"></a>
## 宏观·国际宏观日频(美债/VIX/油/汇)

目录键：`imai_macro/macro_intl_daily`；官方子目录：`macro_intl_daily`；[官网表项](https://qdc-data.com/library.html#imai_macro/macro_intl_daily) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_macro)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|indicator|VARCHAR|指标代码|
|2|series_id|VARCHAR|编号|
|3|name|VARCHAR|名称|
|4|unit|VARCHAR|单位|
|5|category|VARCHAR|分类|
|6|ref_date|DATE|日期|
|7|value|DOUBLE|数值|
|8|available_date|DATE|日期|
|9|available_rule|VARCHAR|可用时间规则(何时起可被使用,防未来数据)|
|10|source|VARCHAR|数据来源|
|11|rule_version|VARCHAR|规则版本|

<a id="t216"></a>
## 宏观·全球股指(隔夜→次A股开盘)

目录键：`imai_macro/macro_global_index_1d`；官方子目录：`macro_global_index_1d`；[官网表项](https://qdc-data.com/library.html#imai_macro/macro_global_index_1d) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_macro)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|index_name|VARCHAR|名称|
|2|symbol|VARCHAR|标的代码|
|3|ref_date|DATE|日期|
|4|open|DOUBLE|开盘价|
|5|high|DOUBLE|最高价|
|6|low|DOUBLE|最低价|
|7|close|DOUBLE|收盘价|
|8|available_date|DATE|日期|
|9|available_rule|VARCHAR|可用时间规则(何时起可被使用,防未来数据)|
|10|source|VARCHAR|数据来源|
|11|rule_version|VARCHAR|规则版本|

<a id="t217"></a>
## 宏观·美国指标(FRED)

目录键：`imai_macro/macro_us_indicators`；官方子目录：`macro_us_indicators`；[官网表项](https://qdc-data.com/library.html#imai_macro/macro_us_indicators) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_macro)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|series_id|VARCHAR|编号|
|2|name|VARCHAR|名称|
|3|ref_date|VARCHAR|日期|
|4|value|DOUBLE|数值|
|5|source|VARCHAR|数据来源|

<a id="t218"></a>
## 宏观·大宗商品价格

目录键：`imai_macro/macro_commodities`；官方子目录：`macro_commodities`；[官网表项](https://qdc-data.com/library.html#imai_macro/macro_commodities) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_macro)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|series_id|VARCHAR|编号|
|2|name|VARCHAR|名称|
|3|ref_date|DATE|日期|
|4|value|DOUBLE|数值|
|5|source|VARCHAR|数据来源|

<a id="t219"></a>
## 宏观·政策事件

目录键：`imai_macro/policy_events`；官方子目录：`policy_events`；[官网表项](https://qdc-data.com/library.html#imai_macro/policy_events) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_macro)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|policy_id|VARCHAR|编号|
|2|issuing_body|VARCHAR|发布机构|
|3|doc_type|VARCHAR|类型|
|4|title|VARCHAR|标题|
|5|publish_date|VARCHAR|日期|
|6|available_date|VARCHAR|日期|
|7|available_time|VARCHAR|时间|
|8|available_rule|VARCHAR|可用时间规则(何时起可被使用,防未来数据)|
|9|url|VARCHAR|链接|
|10|source|VARCHAR|数据来源|
|11|ingested_at|VARCHAR|入库时间|

<a id="t220"></a>
## 宏观·市场政策气候(日频)

目录键：`imai_macro/market_policy_climate_daily`；官方子目录：`market_policy_climate_daily`；[官网表项](https://qdc-data.com/library.html#imai_macro/market_policy_climate_daily) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_macro)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|VARCHAR|交易日|
|2|policy_total|BIGINT|当日政策发布总数|
|3|enforcement_cnt|BIGINT|数量|
|4|regulation_cnt|BIGINT|数量|
|5|datarelease_cnt|BIGINT|数量|
|6|monetary_cnt|BIGINT|数量|
|7|bodies|BIGINT|涉及的发布机构|
|8|news_policy_cnt|BIGINT|数量|
|9|enforce_stock_cnt|BIGINT|数量|

<a id="t221"></a>
## 券商研报

目录键：`imai_research`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#imai_research) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_research)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|info_code|VARCHAR|代码|
|2|stock_code|VARCHAR|股票代码|
|3|stock_name|VARCHAR|名称|
|4|title|VARCHAR|标题|
|5|org|VARCHAR|发布机构|
|6|publish_date|DATE|日期|
|7|available_date|DATE|日期|
|8|rating|VARCHAR|评级|
|9|rating_change|VARCHAR|评级变动|
|10|eps_y1|DOUBLE|今年 EPS 预测|
|11|eps_y2|DOUBLE|明年 EPS 预测|
|12|eps_y3|DOUBLE|后年 EPS 预测|
|13|aim_price_high|DOUBLE|目标价上限|
|14|aim_price_low|DOUBLE|目标价下限|
|15|industry|VARCHAR|所属行业|
|16|researcher|VARCHAR|研究员|
|17|ingested_at|TIMESTAMP|入库时间|

<a id="t222"></a>
## 卖方研报 · 正文全文

目录键：`imai_research_sina`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#imai_research_sina) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_research_sina)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|rptid|VARCHAR|研报编号|
|2|kind|VARCHAR|类别(公司/行业)|
|3|pub_date|DATE|发布日期|
|4|title|VARCHAR|标题|
|5|org|VARCHAR|发布机构|
|6|researcher|VARCHAR|研究员|
|7|stock_code|VARCHAR|股票代码|
|8|stock_name|VARCHAR|名称|
|9|body|VARCHAR|正文|
|10|url|VARCHAR|链接|
|11|ingested_at|TIMESTAMP|入库时间|

<a id="t223"></a>
## 航运指数(BDI等)

目录键：`imai_shipping`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#imai_shipping) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_shipping)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|index_code|VARCHAR|代码|
|2|index_name|VARCHAR|名称|
|3|ref_date|DATE|日期|
|4|value|DOUBLE|指数值|
|5|freq|VARCHAR|频率|
|6|source|VARCHAR|数据来源|
|7|fetched_at|TIMESTAMP|抓取时间|

<a id="t224"></a>
## USDA全球农产品供需

目录键：`imai_usda`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#imai_usda) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_usda)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|Commodity_Code|VARCHAR|代码|
|2|Commodity_Description|VARCHAR|品种|
|3|Country_Code|VARCHAR|代码|
|4|Country_Name|VARCHAR|名称|
|5|Market_Year|VARCHAR|市场年度|
|6|Calendar_Year|VARCHAR|日历年|
|7|Month|VARCHAR|月份|
|8|Attribute_ID|VARCHAR|编号|
|9|Attribute_Description|VARCHAR|指标(产量/消费/进出口/库存等)|
|10|Unit_ID|VARCHAR|编号|
|11|Unit_Description|VARCHAR|单位|
|12|Value|VARCHAR|数值|

<a id="t225"></a>
## 7大经济体MFN进口关税(HS6·2020与2021年度基准·上游TRAINS现只发布到2021)

目录键：`intl_tariff/tariff_hs6`；官方子目录：`tariff_hs6`；[官网表项](https://qdc-data.com/library.html#intl_tariff/tariff_hs6) · [样本与须知](https://qdc-data.com/detail.html?sku=intl_tariff)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|flow|VARCHAR|贸易方向|
|2|reporter|VARCHAR|申报经济体|
|3|partner|VARCHAR|伙伴经济体|
|4|hs6|VARCHAR|HS 6 位商品编码|
|5|year|VARCHAR|年份|
|6|rate|DOUBLE|税率(%)|
|7|tariff_type|VARCHAR|类型|
|8|nomen|VARCHAR|税则版本|
|9|observed_at|DATE|采集时间|

<a id="t226"></a>
## 当期进口关税·税则行级(美国USITC全表 + 欧盟CN2026条例全表 + 中国进出口税则2026全表)

目录键：`intl_tariff/tariff_line_official`；官方子目录：`tariff_line_official`；[官网表项](https://qdc-data.com/library.html#intl_tariff/tariff_line_official) · [样本与须知](https://qdc-data.com/detail.html?sku=intl_tariff)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|economy|VARCHAR|经济体|
|2|hts|VARCHAR|美国税则号(HTS)|
|3|hs6|VARCHAR|HS 6 位商品编码|
|4|description|VARCHAR|描述|
|5|duty_general|VARCHAR|普通税率|
|6|duty_special|VARCHAR|特惠税率|
|7|duty_other|VARCHAR|其他税率|
|8|ch99_refs|VARCHAR|引用的第 99 章附加税条目|
|9|rate_advalorem|DOUBLE|从价税率(%)|
|10|has_specific|BOOLEAN|是否含从量税|
|11|source|VARCHAR|数据来源|
|12|observed_at|DATE|采集时间|

<a id="t227"></a>
## 当期进口关税·HS6汇总(美/欧/中三家全表可并排比)

目录键：`intl_tariff/tariff_hs6_current`；官方子目录：`tariff_hs6_current`；[官网表项](https://qdc-data.com/library.html#intl_tariff/tariff_hs6_current) · [样本与须知](https://qdc-data.com/detail.html?sku=intl_tariff)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|economy|VARCHAR|经济体|
|2|hs6|VARCHAR|HS 6 位商品编码|
|3|rate_avg|DOUBLE|平均税率(%)|
|4|n_lines|INTEGER|税则行数|
|5|n_rated|INTEGER|比率|
|6|n_specific|INTEGER|从量税行数|
|7|n_ch99|INTEGER|含第 99 章附加税的行数|
|8|source|VARCHAR|数据来源|
|9|observed_at|DATE|采集时间|

<a id="t228"></a>
## 中国自贸协定与优惠贸易安排实施税率(32个协定×8890个税则号列,2026年)

目录键：`intl_tariff/tariff_preferential_cn`；官方子目录：`tariff_preferential_cn`；[官网表项](https://qdc-data.com/library.html#intl_tariff/tariff_preferential_cn) · [样本与须知](https://qdc-data.com/detail.html?sku=intl_tariff)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|hts|VARCHAR|美国税则号(HTS)|
|2|hs6|VARCHAR|HS 6 位商品编码|
|3|agreement|VARCHAR|协定名称|
|4|rate|DOUBLE|税率(%)|
|5|source|VARCHAR|数据来源|
|6|observed_at|DATE|采集时间|

<a id="t229"></a>
## 产品级贸易壁垒画像(HS6×进口方:当期关税+协定最优税率+GTA在生效措施)

目录键：`intl_tariff/trade_barrier_hs6`；官方子目录：`trade_barrier_hs6`；[官网表项](https://qdc-data.com/library.html#intl_tariff/trade_barrier_hs6) · [样本与须知](https://qdc-data.com/detail.html?sku=intl_tariff)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|hs6|VARCHAR|HS 6 位商品编码|
|2|importer|VARCHAR|进口方|
|3|mfn_avg|DOUBLE|最惠国平均税率(%)|
|4|n_lines|INTEGER|税则行数|
|5|n_specific|INTEGER|从量税行数|
|6|n_ch99|INTEGER|含第 99 章附加税的行数|
|7|best_pref_rate|DOUBLE|比率|
|8|best_pref_agreement|VARCHAR|税率最低的优惠协定|
|9|n_pref_agreements|BIGINT|可用优惠协定数|
|10|gta_red|BIGINT|GTA 红色(有害)措施数|
|11|gta_amber|BIGINT|GTA 黄色措施数|
|12|gta_green|BIGINT|GTA 绿色(自由化)措施数|
|13|gta_tariff_measures|BIGINT|GTA 关税类措施数|
|14|n_member_states|BIGINT|成员国数|
|15|latest_measure|DATE|最近一项措施|
|16|top_types|VARCHAR[]|类型|
|17|observed_at|DATE|采集时间|

<a id="t230"></a>
## 国际制裁清单(CSL·China-nexus·月更重建)

目录键：`intl_trade_measures/sanctions`；官方子目录：`sanctions`；[官网表项](https://qdc-data.com/library.html#intl_trade_measures/sanctions) · [样本与须知](https://qdc-data.com/detail.html?sku=intl_trade_measures)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|source|VARCHAR|数据来源|
|2|entity_number|VARCHAR|数量|
|3|type|VARCHAR|类型|
|4|name|VARCHAR|名称|
|5|alt_names|VARCHAR|名称|
|6|programs|VARCHAR|所属制裁项目|
|7|federal_register_notice|VARCHAR|联邦公报通知|
|8|valid_from|DATE|生效起|
|9|valid_to|DATE|生效止|
|10|is_current|BOOLEAN|是否仍有效|
|11|addresses|VARCHAR|地址|
|12|citizenships|VARCHAR|国籍|
|13|source_list_url|VARCHAR|来源清单链接|
|14|is_china|BOOLEAN|是否涉华|
|15|fr_date|DATE|日期|

<a id="t231"></a>
## 美国综合管制清单(SDN/BIS实体清单/UVL/MEU/CMIC)

目录键：`intl_trade_measures/sanction_entity`；官方子目录：`sanction_entity`；[官网表项](https://qdc-data.com/library.html#intl_trade_measures/sanction_entity) · [样本与须知](https://qdc-data.com/detail.html?sku=intl_trade_measures)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|_id|VARCHAR|编号|
|2|source|VARCHAR|数据来源|
|3|entity_number|BIGINT|数量|
|4|type|VARCHAR|类型|
|5|programs|VARCHAR|所属制裁项目|
|6|name|VARCHAR|名称|
|7|title|VARCHAR|标题|
|8|addresses|VARCHAR|地址|
|9|alt_names|VARCHAR|名称|
|10|citizenships|VARCHAR|国籍|
|11|source_list_url|VARCHAR|来源清单链接|
|12|start_date|VARCHAR|起始日期|
|13|end_date|DATE|截止日期|
|14|remarks|VARCHAR|备注|
|15|observed_at|DATE|采集时间|

<a id="t232"></a>
## 全球贸易干预措施(出口限制/补贴/关税,卡脖子)

目录键：`intl_trade_measures/gta_interventions`；官方子目录：`gta_interventions`；[官网表项](https://qdc-data.com/library.html#intl_trade_measures/gta_interventions) · [样本与须知](https://qdc-data.com/detail.html?sku=intl_trade_measures)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|intervention_id|BIGINT|编号|
|2|state_act_id|BIGINT|编号|
|3|state_act_title|VARCHAR|政府行为标题|
|4|intervention_url|VARCHAR|措施链接|
|5|state_act_url|VARCHAR|政府行为链接|
|6|gta_evaluation|VARCHAR|GTA 评估(红/黄/绿)|
|7|implementing_jurisdictions|STRUCT(id BIGINT, "name" VARCHAR, iso VARCHAR)[]|实施方|
|8|implementing_jurisdiction_groups|STRUCT("name" VARCHAR)[]|实施方所属集团|
|9|affected_jurisdictions|STRUCT(id BIGINT, "name" VARCHAR, iso VARCHAR)[]|受影响方|
|10|inferred_jurisdictions|VARCHAR|推断的受影响方|
|11|implementation_level|VARCHAR|实施层级|
|12|eligible_firm|VARCHAR|适用企业范围|
|13|intervention_type|VARCHAR|类型|
|14|mast_chapter|VARCHAR|MAST 分类章|
|15|mast_subchapter|VARCHAR|MAST 分类节|
|16|affected_sectors|BIGINT[]|受影响行业|
|17|affected_products|BIGINT[]|受影响产品|
|18|date_announced|DATE|宣布日期|
|19|date_published|DATE|发布日期|
|20|date_implemented|DATE|实施日期|
|21|date_removed|DATE|撤销日期|
|22|is_in_force|BIGINT|是否生效中|
|23|last_updated|DATE|最后更新|
|24|observed_at|DATE|采集时间|

<a id="t233"></a>
## GTA工业政策措施(JLOP2025学术快照,含HS6)

目录键：`intl_trade_measures/gta_ip_measures`；官方子目录：`gta_ip_measures`；[官网表项](https://qdc-data.com/library.html#intl_trade_measures/gta_ip_measures) · [样本与须知](https://qdc-data.com/detail.html?sku=intl_trade_measures)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|MeasureID|INTEGER|未列|
|2|AnnouncedYear|SMALLINT|未列|
|3|StateActTitle|VARCHAR|未列|
|4|CountryImposing_cleaned|VARCHAR|未列|
|5|D_IP_bert_3|FLOAT|未列|
|6|D_OTHER_INTENTION_bert_3|FLOAT|未列|
|7|D_NOT_ENOUGH_INFO_bert_3|FLOAT|未列|
|8|MeasureAffectedProducts|VARCHAR|未列|
|9|MAST_chapterName|VARCHAR|未列|
|10|MeasureType|VARCHAR|未列|
|11|firm_specific|VARCHAR|未列|
|12|ImplementationLevel|VARCHAR|未列|
|13|same_year_published|FLOAT|未列|
|14|observed_at|DATE|采集时间|
