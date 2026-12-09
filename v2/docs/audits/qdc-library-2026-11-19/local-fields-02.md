# 本地实见字段：期货

[返回本地目录](local-inventory.md)。未列不代表零、无单位或可自行推定。

<a id="p65"></a>
## cn_futures_1d/bars · 期货日线

文件 11；页脚行数合计 201,180（不等于去重样本数）；字节 4,948,684。目录：`cn_futures_1d/bars/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|11/11|VARCHAR|标的代码|
|trade_date|string|11/11|VARCHAR|交易日|
|open|double|11/11|DOUBLE|开盘价|
|high|double|11/11|DOUBLE|最高价|
|low|double|11/11|DOUBLE|最低价|
|close|double|11/11|DOUBLE|收盘价|
|volume|double|11/11|DOUBLE|成交量|
|open_interest|double|11/11|DOUBLE|持仓量|
|turnover|double|11/11|DOUBLE|成交额|
|settle|double|11/11|DOUBLE|结算价|
|pre_settle|double|11/11|DOUBLE|前结算价|
|variety|string|11/11|VARCHAR|品种代码|
|exchange|string|11/11|VARCHAR|交易所|

<a id="p66"></a>
## cn_futures_1d/main_cont · 期货主力连续(新浪·不复权·代码 XX0)

文件 1；页脚行数合计 226,662（不等于去重样本数）；字节 4,371,514。目录：`cn_futures_1d/main_cont/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|1/1|VARCHAR|标的代码|
|name|string|1/1|VARCHAR|名称|
|exchange|string|1/1|VARCHAR|交易所|
|trade_date|string|1/1|VARCHAR|交易日|
|open|double|1/1|DOUBLE|开盘价|
|high|double|1/1|DOUBLE|最高价|
|low|double|1/1|DOUBLE|最低价|
|close|double|1/1|DOUBLE|收盘价|
|volume|double|1/1|DOUBLE|成交量|
|open_interest|double|1/1|DOUBLE|持仓量|
|settle|double|1/1|DOUBLE|结算价|

<a id="p67"></a>
## cn_futures_1m/bars · 期货分钟线

文件 27；页脚行数合计 5,486,113（不等于去重样本数）；字节 93,015,403。目录：`cn_futures_1m/bars/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-07, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-14, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19, 2026-11-20

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|27/27|VARCHAR|标的代码|
|ts|timestamp[us]|27/27|TIMESTAMP|时间戳|
|open|double|27/27|DOUBLE|开盘价|
|high|double|27/27|DOUBLE|最高价|
|low|double|27/27|DOUBLE|最低价|
|close|double|27/27|DOUBLE|收盘价|
|volume|double|27/27|DOUBLE|成交量|
|amount|double|27/27|DOUBLE|成交额|
|open_interest|double|27/27|DOUBLE|持仓量|
|real_contract|string|27/27|VARCHAR|对应的真实合约|

<a id="p68"></a>
## cn_futures_1m/main_map · 期货主力合约映射

文件 1；页脚行数合计 252,942（不等于去重样本数）；字节 221,344。目录：`cn_futures_1m/main_map/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|cont_symbol|string|1/1|VARCHAR|连续合约代码|
|trade_date|string|1/1|VARCHAR|交易日|
|real_contract|string|1/1|VARCHAR|对应的真实合约|

<a id="p69"></a>
## cn_futures_aux/contract · 期货合约清单(上新/到期·生命周期)

文件 1；页脚行数合计 12,021（不等于去重样本数）；字节 249,885。目录：`cn_futures_aux/contract/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|contract_code|string|1/1|VARCHAR|代码|
|trade_symbol|string|1/1|VARCHAR|交易代码|
|exchange|string|1/1|VARCHAR|交易所|
|name_cn|string|1/1|VARCHAR|中文名称|
|product_code|string|1/1|VARCHAR|代码|
|contract_multiplier|double|1/1|DOUBLE|合约乘数|
|trade_unit|string|1/1|VARCHAR|交易单位|
|contract_size|double|1/1|DOUBLE|合约规模|
|quote_unit|string|1/1|VARCHAR|报价单位|
|tick_size_desc|string|1/1|VARCHAR|最小变动价位|
|delivery_method_desc|string|1/1|VARCHAR|交割方式|
|list_date|date32[day]|1/1|DATE|上市日期|
|last_trade_date|date32[day]|1/1|DATE|日期|
|delivery_month|string|1/1|VARCHAR|交割月份|
|last_delivery_date|date32[day]|1/1|DATE|日期|
|trading_hours_desc|string|1/1|VARCHAR|交易时间|
|status|string|1/1|VARCHAR|状态|
|first_seen|date32[day]|1/1|DATE|首次出现日期|
|last_seen|date32[day]|1/1|DATE|最后出现日期|
|delist_date|date32[day]|1/1|DATE|退市日期|

<a id="p70"></a>
## cn_futures_aux/holdrank_unified · 期货会员持仓排名

文件 11；页脚行数合计 1,363,703（不等于去重样本数）；字节 22,340,957。目录：`cn_futures_aux/holdrank_unified/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|11/11|VARCHAR|标的代码|
|rank|int64|11/11|BIGINT|排名|
|vol_party_name|string|11/11|VARCHAR|名称|
|vol|int64|11/11|BIGINT|成交量|
|vol_chg|int64|11/11|BIGINT|成交量增减|
|long_party_name|string|11/11|VARCHAR|名称|
|long_open_interest|int64|11/11|BIGINT|多头持仓|
|long_open_interest_chg|int64|11/11|BIGINT|多头持仓增减|
|short_party_name|string|11/11|VARCHAR|名称|
|short_open_interest|int64|11/11|BIGINT|空头持仓|
|short_open_interest_chg|int64|11/11|BIGINT|空头持仓增减|
|variety|string|11/11|VARCHAR|品种代码|
|date|date32[day]|11/11|DATE|日期|
|exchange|string|11/11|VARCHAR|交易所|
|contract|string|11/11|VARCHAR|合约代码|

<a id="p71"></a>
## cn_futures_aux/limit_rule · 期货涨跌停/保证金规则

文件 1；页脚行数合计 243,205（不等于去重样本数）；字节 615,766。目录：`cn_futures_aux/limit_rule/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|string|1/1|VARCHAR|日期|
|exchange|string|1/1|VARCHAR|交易所|
|code|string|1/1|VARCHAR|标的代码|
|variety|string|1/1|VARCHAR|品种代码|
|margin_pct|double|1/1|DOUBLE|百分比|
|limit_pct|double|1/1|DOUBLE|百分比|
|multiplier|double|1/1|DOUBLE|合约乘数|
|min_tick|double|1/1|DOUBLE|最小变动价位|
|max_order_lots|double|1/1|DOUBLE|单笔最大下单手数|
|special_adjust|string|1/1|VARCHAR|未列|
|remark|string|1/1|VARCHAR|备注|

<a id="p72"></a>
## cn_futures_aux/settle_unified · 期货结算价/合约参数

文件 11；页脚行数合计 178,200（不等于去重样本数）；字节 2,054,425。目录：`cn_futures_aux/settle_unified/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|date32[day]|11/11|DATE|日期|
|symbol|string|11/11|VARCHAR|标的代码|
|variety|string|11/11|VARCHAR|品种代码|
|settle_price|double|11/11|DOUBLE|结算价|
|spec_long_margin_ratio|double|11/11|DOUBLE|比率|
|hedge_long_margin_ratio|double|11/11|DOUBLE|比率|
|spec_short_margin_ratio|double|11/11|DOUBLE|比率|
|hedge_short_margin_ratio|double|11/11|DOUBLE|比率|
|trade_fee_ratio|string|11/11|VARCHAR|比率|
|close_today_fee_ratio|string|11/11|VARCHAR|比率|
|is_close_today|int64|11/11|BIGINT|是否区分平今|
|exchange|string|11/11|VARCHAR|交易所|
|is_single_market|string|11/11|VARCHAR|是否单边市|
|single_market_days|int64|11/11|BIGINT|连续单边市天数|
|margin_ratio|double|11/11|DOUBLE|比率|
|limit_ratio|string|11/11|VARCHAR|比率|
|trade_fee|double|11/11|DOUBLE|交易手续费|
|fee_type|string|11/11|VARCHAR|类型|
|delivery_fee|double|11/11|DOUBLE|交割手续费|
|close_today_fee|double|11/11|DOUBLE|平今手续费|
|position_limit|int64|11/11|BIGINT|持仓限额|
|trade_limit|int64|11/11|BIGINT|开仓限额|
|rise_limit_rate|double|11/11|DOUBLE|涨跌停幅度(如 0.08 即 ±8%)|
|rise_limit|double|11/11|DOUBLE|涨停价(下一交易日,交易所官方,以本日结算价为基准)|
|fall_limit|double|11/11|DOUBLE|跌停价(下一交易日,交易所官方)|
|long_margin_ratio|string|11/11|VARCHAR|比率|
|short_margin_ratio|string|11/11|VARCHAR|比率|
|delivery_fee_ratio|string|11/11|VARCHAR|比率|
|fee_style|string|11/11|VARCHAR|手续费收取方式:「绝对值」= 按手收固定金额,「比例值」= 按成交金额的比例收;目前只有大商所、广期所给出,其余交易所为空|
|fee_rate|double|11/11|DOUBLE|手续费率(按成交金额比例收取的部分,小数,如 0.00005 即万分之 0.5)|
|fee_per_lot|double|11/11|DOUBLE|每手手续费(元,按手收取的部分)|
|close_today_fee_rate|double|11/11|DOUBLE|平今手续费率(口径同 fee_rate)|
|close_today_fee_per_lot|double|11/11|DOUBLE|每手平今手续费(元,口径同 fee_per_lot)|
|long_margin_rate|double|11/11|DOUBLE|多头保证金比例(各交易所统一口径,小数,如 0.11 即 11%)|
|short_margin_rate|double|11/11|DOUBLE|空头保证金比例(各交易所统一口径,小数)|
|limit_pct|double|11/11|DOUBLE|涨跌停幅度(各交易所统一口径,小数,如 0.08 即 ±8%)|

<a id="p73"></a>
## cn_futures_tick · 期货主力连续Tick

文件 26；页脚行数合计 537,650,743（不等于去重样本数）；字节 6,255,379,625。目录：`cn_futures_tick/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-07, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-14, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|26/26|VARCHAR|标的代码|
|ts|timestamp[us]|26/26|TIMESTAMP|时间戳|
|last_price|double|26/26|DOUBLE|最新价|
|volume|double|26/26|DOUBLE|成交量|
|bid_price1|double|26/26|DOUBLE|买一价|
|bid_volume1|double|26/26|DOUBLE|买一量|
|ask_price1|double|26/26|DOUBLE|卖一价|
|ask_volume1|double|26/26|DOUBLE|卖一量|
|average|double|26/26|DOUBLE|当日均价|
|amount|double|26/26|DOUBLE|成交额|
|open_interest|double|26/26|DOUBLE|持仓量|
|real_contract|string|26/26|VARCHAR|对应的真实合约|
