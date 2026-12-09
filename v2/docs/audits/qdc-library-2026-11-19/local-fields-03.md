# 本地实见字段：宏观/另类/稀缺

[返回本地目录](local-inventory.md)。未列不代表零、无单位或可自行推定。

<a id="p110"></a>
## cn_rate_cn/bond_yield · 中国债券收益率曲线(国债/企业债/中短票·各期限·日)

文件 1；页脚行数合计 108,298（不等于去重样本数）；字节 466,991。目录：`cn_rate_cn/bond_yield/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|date32[day]|1/1|DATE|日期|
|curve|string|1/1|VARCHAR|曲线名称|
|tenor|string|1/1|VARCHAR|期限|
|yield|double|1/1|DOUBLE|收益率(%)|

<a id="p111"></a>
## cn_rate_cn/lpr · LPR 贷款市场报价利率(1年/5年)

文件 1；页脚行数合计 1,565（不等于去重样本数）；字节 4,464。目录：`cn_rate_cn/lpr/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|date32[day]|1/1|DATE|日期|
|lpr_1y|double|1/1|DOUBLE|1 年期 LPR(%)|
|lpr_5y|double|1/1|DOUBLE|5 年期以上 LPR(%)|

<a id="p112"></a>
## cn_rate_cn/shibor · Shibor 上海银行间同业拆借利率(隔夜~1年)

文件 1；页脚行数合计 40,192（不等于去重样本数）；字节 219,702。目录：`cn_rate_cn/shibor/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|date32[day]|1/1|DATE|日期|
|tenor|string|1/1|VARCHAR|期限|
|rate|double|1/1|DOUBLE|利率(%)|
|chg|double|1/1|DOUBLE|涨跌(BP)|

<a id="p113"></a>
## cn_rate_cn/shibor_quote · Shibor报价数据(各期限定价+涨跌)

文件 1；页脚行数合计 19,240（不等于去重样本数）；字节 93,031。目录：`cn_rate_cn/shibor_quote/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|date32[day]|1/1|DATE|日期|
|tenor|string|1/1|VARCHAR|期限|
|quote|double|1/1|DOUBLE|报价(%)|
|chg|double|1/1|DOUBLE|涨跌(BP)|

<a id="p114"></a>
## cn_rate_cn/shibor_quote_bidask · Shibor报价数据(各报价行 Bid/Ask·隔夜~1年)

文件 1；页脚行数合计 77,522（不等于去重样本数）；字节 2,166,431。目录：`cn_rate_cn/shibor_quote_bidask/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|date32[day]|1/1|DATE|日期|
|quote_bank|string|1/1|VARCHAR|报价行|
|overnight_bid|double|1/1|DOUBLE|隔夜 买入报价|
|overnight_ask|double|1/1|DOUBLE|隔夜 卖出报价|
|bid_1w|double|1/1|DOUBLE|1 周 买入报价|
|ask_1w|double|1/1|DOUBLE|1 周 卖出报价|
|bid_2w|double|1/1|DOUBLE|2 周 买入报价|
|ask_2w|double|1/1|DOUBLE|2 周 卖出报价|
|bid_1m|double|1/1|DOUBLE|1 月 买入报价|
|ask_1m|double|1/1|DOUBLE|1 月 卖出报价|
|bid_3m|double|1/1|DOUBLE|3 月 买入报价|
|ask_3m|double|1/1|DOUBLE|3 月 卖出报价|
|bid_6m|double|1/1|DOUBLE|6 月 买入报价|
|ask_6m|double|1/1|DOUBLE|6 月 卖出报价|
|bid_9m|double|1/1|DOUBLE|9 月 买入报价|
|ask_9m|double|1/1|DOUBLE|9 月 卖出报价|
|bid_1y|double|1/1|DOUBLE|1 年 买入报价|
|ask_1y|double|1/1|DOUBLE|1 年 卖出报价|

<a id="p115"></a>
## cn_rate_cn/us_long_rate · 美国国债长期利率与长期平均(20年CMT+>10年综合)

文件 1；页脚行数合计 6,472（不等于去重样本数）；字节 34,846。目录：`cn_rate_cn/us_long_rate/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|date32[day]|1/1|DATE|日期|
|lt_composite_over10yr|double|1/1|DOUBLE|10 年以上国债长期综合利率(%)|
|treasury_20yr|double|1/1|DOUBLE|20 年期国债收益率(%)|

<a id="p116"></a>
## cn_rate_cn/us_real_yield · 美国国债实际收益率曲线(TIPS·5~30年·日)

文件 1；页脚行数合计 27,694（不等于去重样本数）；字节 50,893。目录：`cn_rate_cn/us_real_yield/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|date32[day]|1/1|DATE|日期|
|tenor|string|1/1|VARCHAR|期限|
|yield|double|1/1|DOUBLE|收益率(%)|

<a id="p117"></a>
## cn_rate_cn/us_short_yield · 美国短期国债利率(1月~1年·日)

文件 1；页脚行数合计 28,782（不等于去重样本数）；字节 50,015。目录：`cn_rate_cn/us_short_yield/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|date32[day]|1/1|DATE|日期|
|tenor|string|1/1|VARCHAR|期限|
|yield|double|1/1|DOUBLE|收益率(%)|

<a id="p118"></a>
## cn_rate_cn/us_tbill_discount · 美国短期国债银行折现收益率与票面利率(4/8/13/26/52周)

文件 1；页脚行数合计 6,225（不等于去重样本数）；字节 98,236。目录：`cn_rate_cn/us_tbill_discount/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|date32[day]|1/1|DATE|日期|
|bank_discount_yield_4w|double|1/1|DOUBLE|4 周国债银行折现收益率(%)|
|coupon_rate_4w|double|1/1|DOUBLE|比率|
|bank_discount_yield_13w|double|1/1|DOUBLE|13 周国债银行折现收益率(%)|
|coupon_rate_13w|double|1/1|DOUBLE|比率|
|bank_discount_yield_26w|double|1/1|DOUBLE|26 周国债银行折现收益率(%)|
|coupon_rate_26w|double|1/1|DOUBLE|比率|
|bank_discount_yield_52w|double|1/1|DOUBLE|52 周国债银行折现收益率(%)|
|coupon_rate_52w|double|1/1|DOUBLE|比率|
|bank_discount_yield_8w|double|1/1|DOUBLE|8 周国债银行折现收益率(%)|
|coupon_rate_8w|double|1/1|DOUBLE|比率|
|bank_discount_yield_17w|double|1/1|DOUBLE|17 周国债银行折现收益率(%)|
|coupon_rate_17w|double|1/1|DOUBLE|比率|
|bank_discount_yield_6w|double|1/1|DOUBLE|6 周国债银行折现收益率(%)|
|coupon_rate_6w|double|1/1|DOUBLE|比率|

<a id="p119"></a>
## cn_rate_cn/us_treasury_yield · 美国国债收益率曲线(2/5/10/30年·日)

文件 1；页脚行数合计 24,824（不等于去重样本数）；字节 49,282。目录：`cn_rate_cn/us_treasury_yield/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|date32[day]|1/1|DATE|日期|
|tenor|string|1/1|VARCHAR|期限|
|yield|double|1/1|DOUBLE|收益率(%)|

<a id="p153"></a>
## imai_insthold/cn_fund_hold · A股公募基金全持仓明细(基金×股×季,全部持仓非仅前十大)

文件 8；页脚行数合计 240,672（不等于去重样本数）；字节 3,585,172。目录：`imai_insthold/cn_fund_hold/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|fund_code|string|8/8|VARCHAR|代码|
|report_date|date32[day]|8/8|DATE|报告期|
|code|string|8/8|VARCHAR|标的代码|
|symbol|string|8/8|VARCHAR|标的代码|
|stock_name|string|8/8|VARCHAR|名称|
|pct_nav|string|8/8|VARCHAR|占基金净值比例(%)|
|hold_shares_wan|string|8/8|VARCHAR|股本|
|hold_value_wan|string|8/8|VARCHAR|持股市值(万元)|

<a id="p154"></a>
## imai_insthold/cn_inst_hold · A股机构持仓(基金/QFII/社保/券商/保险/信托x股x季)

文件 3；页脚行数合计 24,048（不等于去重样本数）；字节 881,332。目录：`imai_insthold/cn_inst_hold/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-03, 2026-06, 2026-09

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|report_date|date32[day]|3/3|DATE|报告期|
|symbol|string|3/3|VARCHAR|标的代码|
|code|string|3/3|VARCHAR|标的代码|
|name|string|3/3|VARCHAR|名称|
|org_type|string|3/3|VARCHAR|类型|
|org_type_name|string|3/3|VARCHAR|名称|
|hold_num|int64|3/3|BIGINT|数量|
|total_shares|double|3/3|DOUBLE|股本|
|hold_value|double|3/3|DOUBLE|持股市值|
|free_ratio|double|3/3|DOUBLE|比率|
|holdcha|string|3/3|VARCHAR|持股变动|
|holdcha_num|double|3/3|DOUBLE|数量|
|holdcha_ratio|double|3/3|DOUBLE|比率|

<a id="p155"></a>
## imai_insthold/cn_inst_top · A股逐机构持仓·十大流通股东(机构×股×季,含增减持)

文件 8；页脚行数合计 62,786（不等于去重样本数）；字节 2,027,625。目录：`imai_insthold/cn_inst_top/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|report_date|date32[day]|8/8|DATE|报告期|
|symbol|string|8/8|VARCHAR|标的代码|
|code|string|8/8|VARCHAR|标的代码|
|name|string|8/8|VARCHAR|名称|
|holder_name|string|8/8|VARCHAR|名称|
|holder_type|string|8/8|VARCHAR|类型|
|is_org|string|8/8|VARCHAR|是否机构股东|
|holder_rank|string|8/8|VARCHAR|股东名次|
|hold_num|string|8/8|VARCHAR|数量|
|hold_ratio|string|8/8|VARCHAR|比率|
|free_ratio|string|8/8|VARCHAR|比率|
|hold_num_change|string|8/8|VARCHAR|数量|
|change_name|string|8/8|VARCHAR|名称|
|change_ratio|string|8/8|VARCHAR|比率|

<a id="p156"></a>
## imai_insthold/hk_sdi · 港股大股东权益披露SDI(增减持事件)

文件 11；页脚行数合计 38,779（不等于去重样本数）；字节 925,031。目录：`imai_insthold/hk_sdi/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|code|string|11/11|VARCHAR|标的代码|
|symbol|string|11/11|VARCHAR|标的代码|
|internal_id|string|11/11|VARCHAR|编号|
|rel_date|date32[day]|11/11|DATE|日期|
|holder_name|string|11/11|VARCHAR|名称|
|reason|string|11/11|VARCHAR|原因|
|ls|string|11/11|VARCHAR|好仓/淡仓(L/S)|
|shares_involved|double|11/11|DOUBLE|涉及股数|
|interest_shares|double|11/11|DOUBLE|股本|
|value_hkd|double|11/11|DOUBLE|涉及金额(港元)|
|stake_pct|double|11/11|DOUBLE|百分比|
|stake_chg_pct|double|11/11|DOUBLE|百分比|
|source|string|11/11|VARCHAR|数据来源|
|form_serial|string|11/11|VARCHAR|披露表格编号|
|avg_price|double|11/11|DOUBLE|均价|

<a id="p157"></a>
## imai_insthold/inst_holding_panel · 机构增减持面板(跨市场·公司×报告期:增持/减持/新进/退出机构家数)

文件 4；页脚行数合计 58,805（不等于去重样本数）；字节 1,451,887。目录：`imai_insthold/inst_holding_panel/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-03, 2026-06, 2026-09, 2026-12

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|market|string|4/4|VARCHAR|市场|
|symbol|string|4/4|VARCHAR|标的代码|
|key_id|string|4/4|VARCHAR|编号|
|name|string|4/4|VARCHAR|名称|
|report_date|date32[day]|4/4|DATE|报告期|
|inst_cnt_now|int32|4/4|INTEGER|数量|
|inst_cnt_prev|int32|4/4|INTEGER|数量|
|n_increase|int32|4/4|INTEGER|增持机构数|
|n_decrease|int32|4/4|INTEGER|减持机构数|
|n_new|int32|4/4|INTEGER|新进机构数|
|n_exit|int32|4/4|INTEGER|退出机构数|
|net_add_cnt|int32|4/4|INTEGER|数量|
|inst_hold_qty|double|4/4|DOUBLE|机构合计持股数|
|inst_hold_pct|double|4/4|DOUBLE|百分比|
|src|string|4/4|VARCHAR|数据来源|
|coverage_flag|string|4/4|VARCHAR|标记|
|built_at|timestamp[us]|4/4|TIMESTAMP|生成时间|

<a id="p158"></a>
## imai_insthold/us_13f_filing · 美股13F申报台账(机构x季)

文件 2；页脚行数合计 21,935（不等于去重样本数）；字节 471,088。目录：`imai_insthold/us_13f_filing/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-03, 2026-06

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|accession|string|2/2|VARCHAR|13F 申报编号|
|cik|string|2/2|VARCHAR|SEC 中央索引码(CIK)|
|manager_name|string|2/2|VARCHAR|名称|
|mgr_state|string|2/2|VARCHAR|机构所在州|
|period|date32[day]|2/2|DATE|报告期/期间|
|stype|string|2/2|VARCHAR|申报类型|
|is_amendment|string|2/2|VARCHAR|是否修正申报|

<a id="p159"></a>
## imai_insthold/us_13f_holding · 美股机构持仓·13F明细(机构x股x季)

文件 2；页脚行数合计 6,931,989（不等于去重样本数）；字节 92,259,605。目录：`imai_insthold/us_13f_holding/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-03, 2026-06

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|period|date32[day]|2/2|DATE|报告期/期间|
|cik|string|2/2|VARCHAR|SEC 中央索引码(CIK)|
|manager_name|string|2/2|VARCHAR|名称|
|mgr_state|string|2/2|VARCHAR|机构所在州|
|accession|string|2/2|VARCHAR|13F 申报编号|
|stype|string|2/2|VARCHAR|申报类型|
|cusip|string|2/2|VARCHAR|证券 CUSIP 码|
|issuer|string|2/2|VARCHAR|发行人(公司名称)|
|title_of_class|string|2/2|VARCHAR|证券类别|
|value_usd_k|int64|2/2|BIGINT|持仓市值(千美元)|
|shares|int64|2/2|BIGINT|持股数量|
|sh_prn|string|2/2|VARCHAR|单位(SH=股,PRN=本金)|
|putcall|string|2/2|VARCHAR|期权方向(Put/Call)|

<a id="p160"></a>
## imai_macro/macro_commodities · 宏观·大宗商品价格

文件 1；页脚行数合计 36,456（不等于去重样本数）；字节 185,648。目录：`imai_macro/macro_commodities/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|series_id|string|1/1|VARCHAR|编号|
|name|string|1/1|VARCHAR|名称|
|ref_date|date32[day]|1/1|DATE|日期|
|value|double|1/1|DOUBLE|数值|
|source|string|1/1|VARCHAR|数据来源|

<a id="p161"></a>
## imai_macro/macro_global_index_1d · 宏观·全球股指(隔夜→次A股开盘)

文件 1；页脚行数合计 77,178（不等于去重样本数）；字节 1,221,754。目录：`imai_macro/macro_global_index_1d/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|index_name|string|1/1|VARCHAR|名称|
|symbol|string|1/1|VARCHAR|标的代码|
|ref_date|date32[day]|1/1|DATE|日期|
|open|double|1/1|DOUBLE|开盘价|
|high|double|1/1|DOUBLE|最高价|
|low|double|1/1|DOUBLE|最低价|
|close|double|1/1|DOUBLE|收盘价|
|available_date|date32[day]|1/1|DATE|日期|
|available_rule|string|1/1|VARCHAR|可用时间规则(何时起可被使用,防未来数据)|
|source|string|1/1|VARCHAR|数据来源|
|rule_version|string|1/1|VARCHAR|规则版本|

<a id="p162"></a>
## imai_macro/macro_intl_daily · 宏观·国际宏观日频(美债/VIX/油/汇)

文件 1；页脚行数合计 60,009（不等于去重样本数）；字节 315,844。目录：`imai_macro/macro_intl_daily/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|indicator|string|1/1|VARCHAR|指标代码|
|series_id|string|1/1|VARCHAR|编号|
|name|string|1/1|VARCHAR|名称|
|unit|string|1/1|VARCHAR|单位|
|category|string|1/1|VARCHAR|分类|
|ref_date|date32[day]|1/1|DATE|日期|
|value|double|1/1|DOUBLE|数值|
|available_date|date32[day]|1/1|DATE|日期|
|available_rule|string|1/1|VARCHAR|可用时间规则(何时起可被使用,防未来数据)|
|source|string|1/1|VARCHAR|数据来源|
|rule_version|string|1/1|VARCHAR|规则版本|

<a id="p163"></a>
## imai_macro/macro_us_indicators · 宏观·美国指标(FRED)

文件 1；页脚行数合计 64,195（不等于去重样本数）；字节 177,900。目录：`imai_macro/macro_us_indicators/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|series_id|string|1/1|VARCHAR|编号|
|name|string|1/1|VARCHAR|名称|
|ref_date|string|1/1|VARCHAR|日期|
|value|double|1/1|DOUBLE|数值|
|source|string|1/1|VARCHAR|数据来源|

<a id="p164"></a>
## imai_macro/market_policy_climate_daily · 宏观·市场政策气候(日频)

文件 1；页脚行数合计 5,475（不等于去重样本数）；字节 37,068。目录：`imai_macro/market_policy_climate_daily/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|string|1/1|VARCHAR|交易日|
|policy_total|int64|1/1|BIGINT|当日政策发布总数|
|enforcement_cnt|int64|1/1|BIGINT|数量|
|regulation_cnt|int64|1/1|BIGINT|数量|
|datarelease_cnt|int64|1/1|BIGINT|数量|
|monetary_cnt|int64|1/1|BIGINT|数量|
|bodies|int64|1/1|BIGINT|涉及的发布机构|
|news_policy_cnt|int64|1/1|BIGINT|数量|
|enforce_stock_cnt|int64|1/1|BIGINT|数量|

<a id="p165"></a>
## imai_macro/policy_events · 宏观·政策事件

文件 1；页脚行数合计 37,990（不等于去重样本数）；字节 2,115,123。目录：`imai_macro/policy_events/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|policy_id|string|1/1|VARCHAR|编号|
|issuing_body|string|1/1|VARCHAR|发布机构|
|doc_type|string|1/1|VARCHAR|类型|
|title|string|1/1|VARCHAR|标题|
|publish_date|string|1/1|VARCHAR|日期|
|available_date|string|1/1|VARCHAR|日期|
|available_time|string|1/1|VARCHAR|时间|
|available_rule|string|1/1|VARCHAR|可用时间规则(何时起可被使用,防未来数据)|
|url|string|1/1|VARCHAR|链接|
|source|string|1/1|VARCHAR|数据来源|
|ingested_at|string|1/1|VARCHAR|入库时间|
