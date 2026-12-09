# 期货：表与字段

[返回逐表索引](tables.md)。字段按官网顺序；未列表示官方该格为空。

<a id="t139"></a>
## 期货日线

目录键：`cn_futures_1d/bars`；官方子目录：`bars`；[官网表项](https://qdc-data.com/library.html#cn_futures_1d/bars) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_futures_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|trade_date|VARCHAR|交易日|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|open_interest|DOUBLE|持仓量|
|9|turnover|DOUBLE|成交额|
|10|settle|DOUBLE|结算价|
|11|pre_settle|DOUBLE|前结算价|
|12|variety|VARCHAR|品种代码|
|13|exchange|VARCHAR|交易所|

<a id="t140"></a>
## 期货主力连续(新浪·不复权·代码 XX0)

目录键：`cn_futures_1d/main_cont`；官方子目录：`main_cont`；[官网表项](https://qdc-data.com/library.html#cn_futures_1d/main_cont) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_futures_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|name|VARCHAR|名称|
|3|exchange|VARCHAR|交易所|
|4|trade_date|VARCHAR|交易日|
|5|open|DOUBLE|开盘价|
|6|high|DOUBLE|最高价|
|7|low|DOUBLE|最低价|
|8|close|DOUBLE|收盘价|
|9|volume|DOUBLE|成交量|
|10|open_interest|DOUBLE|持仓量|
|11|settle|DOUBLE|结算价|

<a id="t141"></a>
## 期货分钟线

目录键：`cn_futures_1m/bars`；官方子目录：`bars`；[官网表项](https://qdc-data.com/library.html#cn_futures_1m/bars) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_futures_1m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|ts|TIMESTAMP|时间戳|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|
|9|open_interest|DOUBLE|持仓量|
|10|real_contract|VARCHAR|对应的真实合约|

<a id="t142"></a>
## 期货主力合约映射

目录键：`cn_futures_1m/main_map`；官方子目录：`main_map`；[官网表项](https://qdc-data.com/library.html#cn_futures_1m/main_map) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_futures_1m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|cont_symbol|VARCHAR|连续合约代码|
|2|trade_date|VARCHAR|交易日|
|3|real_contract|VARCHAR|对应的真实合约|

<a id="t143"></a>
## 期货合约清单(上新/到期·生命周期)

目录键：`cn_futures_aux/contract`；官方子目录：`contract`；[官网表项](https://qdc-data.com/library.html#cn_futures_aux/contract) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_futures_aux)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|contract_code|VARCHAR|代码|
|2|trade_symbol|VARCHAR|交易代码|
|3|exchange|VARCHAR|交易所|
|4|name_cn|VARCHAR|中文名称|
|5|product_code|VARCHAR|代码|
|6|contract_multiplier|DOUBLE|合约乘数|
|7|trade_unit|VARCHAR|交易单位|
|8|contract_size|DOUBLE|合约规模|
|9|quote_unit|VARCHAR|报价单位|
|10|tick_size_desc|VARCHAR|最小变动价位|
|11|delivery_method_desc|VARCHAR|交割方式|
|12|list_date|DATE|上市日期|
|13|last_trade_date|DATE|日期|
|14|delivery_month|VARCHAR|交割月份|
|15|last_delivery_date|DATE|日期|
|16|trading_hours_desc|VARCHAR|交易时间|
|17|status|VARCHAR|状态|
|18|first_seen|DATE|首次出现日期|
|19|last_seen|DATE|最后出现日期|
|20|delist_date|DATE|退市日期|

<a id="t144"></a>
## 期货会员持仓排名

目录键：`cn_futures_aux/holdrank_unified`；官方子目录：`holdrank_unified`；[官网表项](https://qdc-data.com/library.html#cn_futures_aux/holdrank_unified) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_futures_aux)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|rank|BIGINT|排名|
|3|vol_party_name|VARCHAR|名称|
|4|vol|BIGINT|成交量|
|5|vol_chg|BIGINT|成交量增减|
|6|long_party_name|VARCHAR|名称|
|7|long_open_interest|BIGINT|多头持仓|
|8|long_open_interest_chg|BIGINT|多头持仓增减|
|9|short_party_name|VARCHAR|名称|
|10|short_open_interest|BIGINT|空头持仓|
|11|short_open_interest_chg|BIGINT|空头持仓增减|
|12|variety|VARCHAR|品种代码|
|13|date|DATE|日期|
|14|exchange|VARCHAR|交易所|
|15|contract|VARCHAR|合约代码|

<a id="t145"></a>
## 期货涨跌停/保证金规则

目录键：`cn_futures_aux/limit_rule`；官方子目录：`limit_rule`；[官网表项](https://qdc-data.com/library.html#cn_futures_aux/limit_rule) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_futures_aux)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|VARCHAR|日期|
|2|exchange|VARCHAR|交易所|
|3|code|VARCHAR|标的代码|
|4|variety|VARCHAR|品种代码|
|5|margin_pct|DOUBLE|百分比|
|6|limit_pct|DOUBLE|百分比|
|7|multiplier|DOUBLE|合约乘数|
|8|min_tick|DOUBLE|最小变动价位|
|9|max_order_lots|DOUBLE|单笔最大下单手数|
|10|special_adjust|VARCHAR|未列|
|11|remark|VARCHAR|备注|

<a id="t146"></a>
## 期货结算价/合约参数

目录键：`cn_futures_aux/settle_unified`；官方子目录：`settle_unified`；[官网表项](https://qdc-data.com/library.html#cn_futures_aux/settle_unified) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_futures_aux)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|日期|
|2|symbol|VARCHAR|标的代码|
|3|variety|VARCHAR|品种代码|
|4|settle_price|DOUBLE|结算价|
|5|spec_long_margin_ratio|DOUBLE|比率|
|6|hedge_long_margin_ratio|DOUBLE|比率|
|7|spec_short_margin_ratio|DOUBLE|比率|
|8|hedge_short_margin_ratio|DOUBLE|比率|
|9|trade_fee_ratio|VARCHAR|比率|
|10|close_today_fee_ratio|VARCHAR|比率|
|11|is_close_today|BIGINT|是否区分平今|
|12|exchange|VARCHAR|交易所|
|13|is_single_market|VARCHAR|是否单边市|
|14|single_market_days|BIGINT|连续单边市天数|
|15|margin_ratio|DOUBLE|比率|
|16|limit_ratio|VARCHAR|比率|
|17|trade_fee|DOUBLE|交易手续费|
|18|fee_type|VARCHAR|类型|
|19|delivery_fee|DOUBLE|交割手续费|
|20|close_today_fee|DOUBLE|平今手续费|
|21|position_limit|BIGINT|持仓限额|
|22|trade_limit|BIGINT|开仓限额|
|23|rise_limit_rate|DOUBLE|涨跌停幅度(如 0.08 即 ±8%)|
|24|rise_limit|DOUBLE|涨停价(下一交易日,交易所官方,以本日结算价为基准)|
|25|fall_limit|DOUBLE|跌停价(下一交易日,交易所官方)|
|26|long_margin_ratio|VARCHAR|比率|
|27|short_margin_ratio|VARCHAR|比率|
|28|delivery_fee_ratio|VARCHAR|比率|
|29|fee_style|VARCHAR|手续费收取方式:「绝对值」= 按手收固定金额,「比例值」= 按成交金额的比例收;目前只有大商所、广期所给出,其余交易所为空|
|30|fee_rate|DOUBLE|手续费率(按成交金额比例收取的部分,小数,如 0.00005 即万分之 0.5)|
|31|fee_per_lot|DOUBLE|每手手续费(元,按手收取的部分)|
|32|close_today_fee_rate|DOUBLE|平今手续费率(口径同 fee_rate)|
|33|close_today_fee_per_lot|DOUBLE|每手平今手续费(元,口径同 fee_per_lot)|
|34|long_margin_rate|DOUBLE|多头保证金比例(各交易所统一口径,小数,如 0.11 即 11%)|
|35|short_margin_rate|DOUBLE|空头保证金比例(各交易所统一口径,小数)|
|36|limit_pct|DOUBLE|涨跌停幅度(各交易所统一口径,小数,如 0.08 即 ±8%)|

<a id="t147"></a>
## 仓单库存日报

目录键：`cn_futures_inventory`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_futures_inventory) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_futures_inventory)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|日期|
|2|variety|VARCHAR|品种代码|
|3|stock|BIGINT|库存|
|4|change|DOUBLE|涨跌额|

<a id="t148"></a>
## 四所注册仓单日报

目录键：`cn_futures_receipt`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_futures_receipt) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_futures_receipt)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|日期|
|2|exchange|VARCHAR|交易所|
|3|variety|VARCHAR|品种代码|
|4|warehouse|VARCHAR|仓库|
|5|receipt_qty|DOUBLE|仓单数量|
|6|prev_qty|DOUBLE|上日仓单数量|
|7|change|DOUBLE|涨跌额|
|8|brand|VARCHAR|品牌|
|9|grade|VARCHAR|等级|
|10|premium|DOUBLE|升贴水|
|11|valid_forecast|DOUBLE|有效预报|

<a id="t149"></a>
## 期货主力连续Tick

目录键：`cn_futures_tick`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_futures_tick) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_futures_tick)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|ts|TIMESTAMP|时间戳|
|3|last_price|DOUBLE|最新价|
|4|volume|DOUBLE|成交量|
|5|bid_price1|DOUBLE|买一价|
|6|bid_volume1|DOUBLE|买一量|
|7|ask_price1|DOUBLE|卖一价|
|8|ask_volume1|DOUBLE|卖一量|
|9|average|DOUBLE|当日均价|
|10|amount|DOUBLE|成交额|
|11|open_interest|DOUBLE|持仓量|
|12|real_contract|VARCHAR|对应的真实合约|

<a id="t150"></a>
## 商品期权逐合约日线

目录键：`cn_opt_commodity_1d/bars`；官方子目录：`bars`；[官网表项](https://qdc-data.com/library.html#cn_opt_commodity_1d/bars) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_opt_commodity_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|日期|
|2|exchange|VARCHAR|交易所|
|3|variety|VARCHAR|品种代码|
|4|contract|VARCHAR|合约代码|
|5|cp|VARCHAR|认购/认沽(C/P)|
|6|open|DOUBLE|开盘价|
|7|high|DOUBLE|最高价|
|8|low|DOUBLE|最低价|
|9|close|DOUBLE|收盘价|
|10|prev_settle|DOUBLE|前结算价|
|11|settle|DOUBLE|结算价|
|12|volume|DOUBLE|成交量|
|13|open_interest|DOUBLE|持仓量|
|14|turnover|DOUBLE|成交额|
|15|delta|DOUBLE|Delta|

<a id="t151"></a>
## 官方逐合约隐含波动率

目录键：`cn_opt_commodity_1d/official_contract_iv`；官方子目录：`official_contract_iv`；[官网表项](https://qdc-data.com/library.html#cn_opt_commodity_1d/official_contract_iv) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_opt_commodity_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|交易日期|
|2|exchange|VARCHAR|交易所，CZCE、DCE、GFEX|
|3|variety|VARCHAR|品种代码|
|4|contract|VARCHAR|期权合约代码，按日期、交易所、合约关联逐合约日线|
|5|iv|DOUBLE|交易所已发布的逐合约隐含波动率原值，保持各来源既有单位；只收实际取得的值|

<a id="t152"></a>
## 黄金期权官方月份波动率

目录键：`cn_opt_commodity_1d/gold_monthly_iv`；官方子目录：`gold_monthly_iv`；[官网表项](https://qdc-data.com/library.html#cn_opt_commodity_1d/gold_monthly_iv) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_opt_commodity_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|交易日期，每个交易日按合约月份记录|
|2|exchange|VARCHAR|交易所，SHFE（上期所）|
|3|variety|VARCHAR|品种，au（黄金）|
|4|underlying_contract|VARCHAR|标的期货合约月份，例如au2611；不含行权价或看涨看跌方向|
|5|sigma|DOUBLE|上期所公布的月份隐含波动率原值，小数口径：0.2表示20%；源头未给值时为空|

<a id="t153"></a>
## 商品现货价与基差(58品种·近月/主力·CMES)

目录键：`cn_spot_basis/cmes_spot`；官方子目录：`cmes_spot`；[官网表项](https://qdc-data.com/library.html#cn_spot_basis/cmes_spot) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_spot_basis)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|contract_code|VARCHAR|代码|
|2|spot_price|DOUBLE|现货价格|
|3|recent_contract_futures_code|VARCHAR|代码|
|4|recent_contract_futures_price|DOUBLE|近月合约价格|
|5|main_contract_futures_code|VARCHAR|代码|
|6|main_contract_futures_price|DOUBLE|主力合约价格|
|7|recent_contract_basis|DOUBLE|近月基差(现货 − 近月)|
|8|main_contract_basis|DOUBLE|主力基差(现货 − 主力)|
|9|recent_contract_basis_ratio|DOUBLE|比率|
|10|main_contract_basis_ratio|DOUBLE|比率|
|11|date|DATE|日期|

<a id="t154"></a>
## 现货基差

目录键：`cn_spot_basis/bars`；官方子目录：`bars`；[官网表项](https://qdc-data.com/library.html#cn_spot_basis/bars) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_spot_basis)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|contract_code|VARCHAR|代码|
|2|spot_price|DOUBLE|现货价格|
|3|near_month_contract|VARCHAR|近月合约|
|4|near_month_futures_price|DOUBLE|近月合约价格|
|5|main_contract|VARCHAR|主力合约|
|6|main_futures_price|DOUBLE|主力合约价格|
|7|near_month_basis|DOUBLE|近月基差(现货 − 近月)|
|8|main_basis|DOUBLE|主力基差(现货 − 主力)|
|9|near_month_basis_ratio|DOUBLE|比率|
|10|main_basis_ratio|DOUBLE|比率|
|11|trade_date|DATE|交易日|
