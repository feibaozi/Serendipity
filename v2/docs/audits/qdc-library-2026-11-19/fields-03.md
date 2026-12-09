# 港美股：表与字段

[返回逐表索引](tables.md)。字段按官网顺序；未列表示官方该格为空。

<a id="t155"></a>
## 港股中央结算持股(逐股逐日)

目录键：`cn_hk_ccass/ccass_hold`；官方子目录：`ccass_hold`；[官网表项](https://qdc-data.com/library.html#cn_hk_ccass/ccass_hold) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_hk_ccass)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|DATE|交易日(港交所)|
|2|ts_code|VARCHAR|港股代码,形如 00700.HK|
|3|name|VARCHAR|股票名称|
|4|shareholding|BIGINT|中央结算系统内持股数(股)|
|5|hold_nums|BIGINT|参与者数目|
|6|hold_ratio|DOUBLE|占已发行股份比例(%)|

<a id="t156"></a>
## 港股列表

目录键：`cn_hk_ccass/hk_basic`；官方子目录：`hk_basic`；[官网表项](https://qdc-data.com/library.html#cn_hk_ccass/hk_basic) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_hk_ccass)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|港股代码|
|2|name|VARCHAR|简称|
|3|fullname|VARCHAR|公司全称|
|4|enname|VARCHAR|英文名|
|5|cn_spell|VARCHAR|拼音缩写|
|6|market|VARCHAR|市场(主板 / 创业板)|
|7|list_status|VARCHAR|上市状态 L/D/P|
|8|list_date|DATE|上市日|
|9|delist_date|DATE|退市日|
|10|trade_unit|DOUBLE|每手股数|
|11|isin|VARCHAR|ISIN|
|12|curr_type|VARCHAR|交易币种|

<a id="t157"></a>
## 港股1分钟

目录键：`hk_1m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#hk_1m) · [样本与须知](https://qdc-data.com/detail.html?sku=hk_1m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|港股代码,5 位,如 00700|
|2|ts|VARCHAR|K 线结束时间(香港时间),格式 YYYY-MM-DD HH:MM;如 09:31 表示 09:30~09:31 这一分钟|
|3|open|DOUBLE|开盘价(港元)|
|4|close|DOUBLE|收盘价(港元)|
|5|high|DOUBLE|最高价(港元)|
|6|low|DOUBLE|最低价(港元)|
|7|volume|BIGINT|成交量(股)|
|8|amount|DOUBLE|成交额(港元)|

<a id="t158"></a>
## 港股日线

目录键：`hk_daily`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#hk_daily) · [样本与须知](https://qdc-data.com/detail.html?sku=hk_daily)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|港股代码,5 位,如 00700|
|2|trade_date|VARCHAR|交易日 YYYY-MM-DD|
|3|open|DOUBLE|开盘价(港元)|
|4|close|DOUBLE|收盘价(港元)|
|5|high|DOUBLE|最高价(港元)|
|6|low|DOUBLE|最低价(港元)|
|7|volume|DOUBLE|成交量(股)|
|8|amount|DOUBLE|成交额(港元)|
|9|amplitude|DOUBLE|振幅(%),(最高-最低)/前收盘|
|10|pct_chg|DOUBLE|涨跌幅(%)|
|11|change|DOUBLE|涨跌额(港元)|
|12|turnover_rate|DOUBLE|换手率(%),见注释:只有部分日期有值|

<a id="t159"></a>
## 港股财报三表

目录键：`hk_fin_statements`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#hk_fin_statements) · [样本与须知](https://qdc-data.com/detail.html?sku=hk_fin_statements)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|code|VARCHAR|标的代码|
|2|name|VARCHAR|名称|
|3|report_date|VARCHAR|报告期|
|4|item_code|VARCHAR|代码|
|5|item_name|VARCHAR|名称|
|6|amount|DOUBLE|成交额|
|7|fiscal_year|VARCHAR|财年|
|8|date_type|VARCHAR|类型|
|9|statement|VARCHAR|未列|
|10|ingested_at|VARCHAR|入库时间|

<a id="t160"></a>
## 港股指数日线

目录键：`hk_index_1d`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#hk_index_1d) · [样本与须知](https://qdc-data.com/detail.html?sku=hk_index_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|指数代码:HSI 恒生指数 / HSCEI 恒生中国企业指数 / HSCCI 恒生香港中资企业指数 / HSTECH 恒生科技指数|
|2|name|VARCHAR|指数中文名|
|3|trade_date|VARCHAR|交易日 YYYY-MM-DD|
|4|open|DOUBLE|开盘(点)|
|5|high|DOUBLE|最高(点)|
|6|low|DOUBLE|最低(点)|
|7|close|DOUBLE|收盘(点)|
|8|volume|BIGINT|成分股成交量合计(股),2013-08 起有值(恒生科技指数 2020-08 起)|
|9|amount|DOUBLE|成分股成交额合计(港元),恒生指数 2008-09 起、国企与红筹指数 2011-07 起、恒生科技指数 2020-07 起有值|

<a id="t161"></a>
## 美股财报数值(SEC XBRL facts)

目录键：`us_fundamentals/facts`；官方子目录：`facts`；[官网表项](https://qdc-data.com/library.html#us_fundamentals/facts) · [样本与须知](https://qdc-data.com/detail.html?sku=us_fundamentals)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|adsh|VARCHAR|SEC 申报编号(accession)|
|2|tag|VARCHAR|XBRL 科目标签|
|3|ddate|VARCHAR|数据截止日期|
|4|qtrs|INTEGER|覆盖季度数(0=时点值)|
|5|uom|VARCHAR|计量单位|
|6|value|DOUBLE|数值|
|7|ddate_d|DATE|数据截止日期(日期型)|

<a id="t162"></a>
## 美股财报申报(SEC submissions)

目录键：`us_fundamentals/sub`；官方子目录：`sub`；[官网表项](https://qdc-data.com/library.html#us_fundamentals/sub) · [样本与须知](https://qdc-data.com/detail.html?sku=us_fundamentals)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|adsh|VARCHAR|SEC 申报编号(accession)|
|2|cik|BIGINT|SEC 中央索引码(CIK)|
|3|name|VARCHAR|名称|
|4|sic|VARCHAR|行业分类码(SIC)|
|5|fye|VARCHAR|财年截止月日|
|6|form|VARCHAR|申报表类型(10-K/10-Q 等)|
|7|period|VARCHAR|报告期/期间|
|8|fy|VARCHAR|财年|
|9|fp|VARCHAR|财期(FY/Q1~Q4)|
|10|filed|VARCHAR|申报日期|
|11|period_d|DATE|报告期(日期型)|

<a id="t163"></a>
## 美股代码映射(CIK↔Ticker)

目录键：`us_fundamentals/tickers`；官方子目录：`tickers`；[官网表项](https://qdc-data.com/library.html#us_fundamentals/tickers) · [样本与须知](https://qdc-data.com/detail.html?sku=us_fundamentals)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|cik|BIGINT|SEC 中央索引码(CIK)|
|2|ticker|VARCHAR|股票代码(美股/海外)|
|3|title|VARCHAR|标题|

<a id="t164"></a>
## 美股基本面汇总(利润/资产派生)

目录键：`us_fundamentals/us_fundamentals`；官方子目录：`us_fundamentals`；[官网表项](https://qdc-data.com/library.html#us_fundamentals/us_fundamentals) · [样本与须知](https://qdc-data.com/detail.html?sku=us_fundamentals)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|cik|BIGINT|SEC 中央索引码(CIK)|
|2|name|VARCHAR|名称|
|3|sic|VARCHAR|行业分类码(SIC)|
|4|form|VARCHAR|申报表类型(10-K/10-Q 等)|
|5|fy|VARCHAR|财年|
|6|fp|VARCHAR|财期(FY/Q1~Q4)|
|7|period_end|DATE|报告期末|
|8|filed|DATE|申报日期|
|9|period_type|VARCHAR|类型|
|10|revenue|DOUBLE|营业收入|
|11|cost_of_revenue|DOUBLE|营业成本|
|12|gross_profit|DOUBLE|毛利|
|13|rnd|DOUBLE|研发费用|
|14|sga|DOUBLE|销售及管理费用|
|15|operating_income|DOUBLE|营业利润|
|16|interest_expense|DOUBLE|利息支出|
|17|income_tax|DOUBLE|所得税费用|
|18|net_income|DOUBLE|净利润|
|19|eps_basic|DOUBLE|基本每股收益|
|20|eps_diluted|DOUBLE|稀释每股收益|
|21|cfo|DOUBLE|经营活动现金流净额|
|22|cfi|DOUBLE|投资活动现金流净额|
|23|cff|DOUBLE|筹资活动现金流净额|
|24|capex|DOUBLE|资本开支|
|25|dep_amort|DOUBLE|折旧与摊销|
|26|total_assets|DOUBLE|资产总计|
|27|current_assets|DOUBLE|流动资产|
|28|cash|DOUBLE|现金及现金等价物|
|29|inventory|DOUBLE|存货|
|30|total_liabilities|DOUBLE|负债合计|
|31|current_liabilities|DOUBLE|流动负债|
|32|equity|DOUBLE|股东权益|
|33|long_term_debt|DOUBLE|长期负债|
|34|shares_out|DOUBLE|流通股数|
|35|ticker|VARCHAR|股票代码(美股/海外)|

<a id="t165"></a>
## 美股财务比率(利润率/ROE/ROA)

目录键：`us_fundamentals/us_ratios`；官方子目录：`us_ratios`；[官网表项](https://qdc-data.com/library.html#us_fundamentals/us_ratios) · [样本与须知](https://qdc-data.com/detail.html?sku=us_fundamentals)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|cik|BIGINT|SEC 中央索引码(CIK)|
|2|name|VARCHAR|名称|
|3|period_end|DATE|报告期末|
|4|period_type|VARCHAR|类型|
|5|fy|VARCHAR|财年|
|6|fp|VARCHAR|财期(FY/Q1~Q4)|
|7|gross_margin|DOUBLE|毛利率|
|8|operating_margin|DOUBLE|营业利润率|
|9|net_margin|DOUBLE|净利率|
|10|roe|DOUBLE|净资产收益率|
|11|roa|DOUBLE|总资产收益率(ROA)|
|12|current_ratio|DOUBLE|比率|
|13|quick_ratio|DOUBLE|比率|
|14|debt_to_equity|DOUBLE|负债权益比|
|15|debt_to_assets|DOUBLE|资产负债率|
|16|book_value_per_share|DOUBLE|股本|
|17|eps_basic|DOUBLE|基本每股收益|
|18|eps_diluted|DOUBLE|稀释每股收益|
|19|ticker|VARCHAR|股票代码(美股/海外)|

<a id="t166"></a>
## 美股日线

目录键：`us_stocks_1d`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#us_stocks_1d) · [样本与须知](https://qdc-data.com/detail.html?sku=us_stocks_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ticker|VARCHAR|证券代码|
|2|date|DATE|美股当地交易日|
|3|open|DOUBLE|当天实际成交开盘价，美元，不复权|
|4|high|DOUBLE|当天实际成交最高价，美元，不复权|
|5|low|DOUBLE|当天实际成交最低价，美元，不复权|
|6|close|DOUBLE|当天实际成交收盘价，美元，不复权|
|7|volume|BIGINT|当天实际成交量，股，不复权；复权价格算法不适用于成交量|
|8|adj_factor|DOUBLE|后复权累计因子，每只证券在本表首日为1；前复权价=价格×adj_factor÷该股最新adj_factor；拆并股、分红只体现在复权因子上|
