# A股：表与字段

[返回逐表索引](tables.md)。字段按官网顺序；未列表示官方该格为空。

<a id="t1"></a>
## A股逐笔成交(Tick)

目录键：`cn_tick`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_tick) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_tick)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|code|VARCHAR|股票代码，六位数字，不含交易所后缀，如 600519|
|2|trade_date|DATE|交易日|
|3|seq|INTEGER|当日该标的内的成交序号，自 0 递增。时间精度为分钟，分钟内成交先后顺序由本字段保留|
|4|t|VARCHAR|成交时间，格式 HH:MM，精度为分钟|
|5|price|DOUBLE|未复权成交价；A股为人民币元、沪市B股为美元、深市B股为港元。|
|6|volume|BIGINT|整数手，1手=100股；源的整数精度可能不能表达不足一手的成交量。|
|7|bs|TINYINT|成交方向标记：0主动买，1主动卖，2中性或买卖方向不明（竞价撮合也可能为2，不能单凭2判断交易时段）；5常见于盘后固定价格记录；8是数据源偶尔才发出的非成交标记（成交量为0），原样保留，仅供参考，请勿用于统计或分析，统计成交时排除bs=8即可。L2快照回补记录方向未知，标为2。|

<a id="t2"></a>
## A股分钟(含退市)

目录键：`stocks_1m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#stocks_1m) · [样本与须知](https://qdc-data.com/detail.html?sku=stocks_1m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|
|9|source|VARCHAR|数据来源|
|10|ingested_at|BIGINT|入库时间|

<a id="t3"></a>
## A股5分钟线(含退市)

目录键：`stocks_5m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#stocks_5m) · [样本与须知](https://qdc-data.com/detail.html?sku=stocks_5m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|
|9|source|VARCHAR|数据来源|

<a id="t4"></a>
## A股15分钟线(含退市)

目录键：`stocks_15m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#stocks_15m) · [样本与须知](https://qdc-data.com/detail.html?sku=stocks_15m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|
|9|source|VARCHAR|数据来源|

<a id="t5"></a>
## A股30分钟线(含退市)

目录键：`stocks_30m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#stocks_30m) · [样本与须知](https://qdc-data.com/detail.html?sku=stocks_30m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|
|9|source|VARCHAR|数据来源|

<a id="t6"></a>
## A股60分钟线(含退市)

目录键：`stocks_60m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#stocks_60m) · [样本与须知](https://qdc-data.com/detail.html?sku=stocks_60m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|
|9|source|VARCHAR|数据来源|

<a id="t7"></a>
## A股日线(不复权)

目录键：`cn_daily_full`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_daily_full) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_daily_full)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|
|9|source|VARCHAR|数据来源|

<a id="t8"></a>
## A股周线(不复权)

目录键：`cn_weekly`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_weekly) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_weekly)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|
|9|source|VARCHAR|数据来源|

<a id="t9"></a>
## A股月线(不复权)

目录键：`cn_monthly`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_monthly) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_monthly)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|
|9|source|VARCHAR|数据来源|

<a id="t10"></a>
## 指数分钟

目录键：`cn_index_1m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_index_1m) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_index_1m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|
|9|source|VARCHAR|数据来源|

<a id="t11"></a>
## 指数5分钟线

目录键：`cn_index_5m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_index_5m) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_index_5m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|
|9|source|VARCHAR|数据来源|

<a id="t12"></a>
## 指数15分钟线

目录键：`cn_index_15m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_index_15m) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_index_15m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|
|9|source|VARCHAR|数据来源|

<a id="t13"></a>
## 指数30分钟线

目录键：`cn_index_30m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_index_30m) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_index_30m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|
|9|source|VARCHAR|数据来源|

<a id="t14"></a>
## 指数60分钟线

目录键：`cn_index_60m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_index_60m) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_index_60m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|
|9|source|VARCHAR|数据来源|

<a id="t15"></a>
## 指数日线

目录键：`cn_index_1d`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_index_1d) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_index_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|
|9|source|VARCHAR|数据来源|

<a id="t16"></a>
## 指数周线

目录键：`cn_index_weekly`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_index_weekly) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_index_weekly)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|
|9|source|VARCHAR|数据来源|

<a id="t17"></a>
## 指数月线

目录键：`cn_index_monthly`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_index_monthly) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_index_monthly)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|
|9|source|VARCHAR|数据来源|

<a id="t18"></a>
## ETF逐笔成交(Tick)

目录键：`cn_etf_tick`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_etf_tick) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_etf_tick)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|code|VARCHAR|基金代码，六位数字，不含交易所后缀，如 510300|
|2|trade_date|DATE|交易日|
|3|seq|INTEGER|当日该基金内的成交序号，自 0 递增。时间精度为分钟，分钟内成交先后顺序由本字段保留|
|4|t|VARCHAR|成交时间，格式 HH:MM，精度为分钟|
|5|price|DOUBLE|成交价，单位元，三位小数|
|6|volume|BIGINT|成交量，单位股（份）。与 ETF 各周期 K 线一致；注意 A股逐笔的单位是手|
|7|bs|TINYINT|主动成交方向：0 主动买，1 主动卖，2 中性（集合竞价等），5 盘后固定价格交易，8 开盘集合竞价期间的撮合价记录（成交量恒为 0，不是成交）|

<a id="t19"></a>
## ETF分钟

目录键：`cn_etf_1m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_etf_1m) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_etf_1m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量(股)|
|8|amount|DOUBLE|成交额(元)|
|9|source|VARCHAR|数据来源|

<a id="t20"></a>
## ETF5分钟线

目录键：`cn_etf_5m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_etf_5m) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_etf_5m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量(股)|
|8|amount|DOUBLE|成交额(元)|
|9|source|VARCHAR|数据来源|

<a id="t21"></a>
## ETF15分钟线

目录键：`cn_etf_15m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_etf_15m) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_etf_15m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量(股)|
|8|amount|DOUBLE|成交额(元)|
|9|source|VARCHAR|数据来源|

<a id="t22"></a>
## ETF30分钟线

目录键：`cn_etf_30m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_etf_30m) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_etf_30m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量(股)|
|8|amount|DOUBLE|成交额(元)|
|9|source|VARCHAR|数据来源|

<a id="t23"></a>
## ETF60分钟线

目录键：`cn_etf_60m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_etf_60m) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_etf_60m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量(股)|
|8|amount|DOUBLE|成交额(元)|
|9|source|VARCHAR|数据来源|

<a id="t24"></a>
## ETF日线

目录键：`cn_etf_1d`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_etf_1d) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_etf_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量(股)|
|8|amount|DOUBLE|成交额(元)|
|9|source|VARCHAR|数据来源|

<a id="t25"></a>
## ETF周线

目录键：`cn_etf_weekly`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_etf_weekly) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_etf_weekly)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量(股)|
|8|amount|DOUBLE|成交额(元)|
|9|source|VARCHAR|数据来源|

<a id="t26"></a>
## ETF月线

目录键：`cn_etf_monthly`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_etf_monthly) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_etf_monthly)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量(股)|
|8|amount|DOUBLE|成交额(元)|
|9|source|VARCHAR|数据来源|

<a id="t27"></a>
## 可转债逐笔成交(Tick)

目录键：`cn_cb_tick`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_cb_tick) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_cb_tick)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|code|VARCHAR|转债代码，六位数字，不含交易所后缀，如 110076|
|2|trade_date|DATE|交易日|
|3|seq|INTEGER|当日该转债内的记录序号，自 0 递增；同一分钟内先后顺序由本字段保留|
|4|t|VARCHAR|成交时间，格式 HH:MM，精度为分钟|
|5|price|DOUBLE|成交价，单位元，三位小数|
|6|volume|BIGINT|成交量，单位手，1 手＝10 张；估算成交额为 price × volume × 10（元）|
|7|bs|TINYINT|成交方向标记：0 主动买，1 主动卖，2 中性或方向不明，8 竞价期间非成交撮合价记录（量为 0）|

<a id="t28"></a>
## 复权因子

目录键：`cn_adj_factor`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_adj_factor) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_adj_factor)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|d|DATE|日期|
|3|hfq_factor|DOUBLE|后复权因子|

<a id="t29"></a>
## 券商评级/目标价(巨潮·报告级)

目录键：`cn_analyst_rating/cninfo_rating_obs`；官方子目录：`cninfo_rating_obs`；[官网表项](https://qdc-data.com/library.html#cn_analyst_rating/cninfo_rating_obs) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_analyst_rating)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|obs_key|VARCHAR|记录唯一键|
|2|seccode|VARCHAR|六位股票代码|
|3|secname|VARCHAR|股票简称|
|4|declare_date|VARCHAR|日期|
|5|org|VARCHAR|发布机构|
|6|researcher|VARCHAR|研究员|
|7|rating|VARCHAR|评级|
|8|is_first|VARCHAR|是否首次覆盖|
|9|rating_change|VARCHAR|评级变动|
|10|prev_rating|VARCHAR|上次评级|
|11|tp_low|DOUBLE|目标价下限|
|12|tp_high|DOUBLE|目标价上限|
|13|source|VARCHAR|数据来源|
|14|ingested_at|TIMESTAMP|入库时间|

<a id="t30"></a>
## 研报快评·盈利预测(EPS/PE/ROE/目标价·tushare)

目录键：`cn_analyst_rating/report_rc`；官方子目录：`report_rc`；[官网表项](https://qdc-data.com/library.html#cn_analyst_rating/report_rc) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_analyst_rating)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|股票代码,形如 600519.SH|
|2|name|VARCHAR|股票名称|
|3|report_date|DATE|研报日期|
|4|report_title|VARCHAR|报告标题|
|5|report_type|VARCHAR|报告类型|
|6|classify|VARCHAR|报告分类|
|7|org_name|VARCHAR|机构名称|
|8|author_name|VARCHAR|分析师|
|9|quarter|VARCHAR|预测报告期(如 2026Q4)|
|10|op_rt|DOUBLE|预测营业收入(万元)|
|11|op_pr|DOUBLE|预测营业利润(万元)|
|12|tp|DOUBLE|预测利润总额(万元)——注意不是目标价|
|13|np|DOUBLE|预测净利润(万元)|
|14|eps|DOUBLE|预测每股收益(元)|
|15|pe|DOUBLE|预测市盈率|
|16|rd|DOUBLE|预测股息率(%)|
|17|roe|DOUBLE|预测净资产收益率(%)|
|18|ev_ebitda|DOUBLE|预测 EV/EBITDA|
|19|rating|VARCHAR|评级|
|20|max_price|DOUBLE|目标价上限(元)|
|21|min_price|DOUBLE|目标价下限(元)|

<a id="t31"></a>
## 集合竞价

目录键：`cn_auction_1d`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_auction_1d) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_auction_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|VARCHAR|交易日|
|2|symbol|VARCHAR|标的代码|
|3|name|VARCHAR|名称|
|4|auction_change|DOUBLE|竞价涨跌幅(%)|
|5|auction_price|DOUBLE|竞价价格|
|6|auction_volume|DOUBLE|竞价成交量，单位：股；缺失不代表 0。|
|7|auction_amount|DOUBLE|竞价成交额(元)|
|8|auction_turnover_rate|DOUBLE|比率|
|9|free_float_shares_wan|DOUBLE|股本|
|10|call_auction_vol_ratio|DOUBLE|比率|
|11|auction_turnover_rate_1|DOUBLE|竞价成交量 ÷ 同日自由流通股本 × 10000，单位：万分比；除以 100 后为百分比。基础数据未知时为 NULL。|
|12|auction_turnover_rate_2|DOUBLE|竞价成交量 ÷ 同日该证券类别流通股本 × 10000，单位：万分比；除以 100 后为百分比。基础数据未知时为 NULL。|
|13|call_auction_vol_ratio_1|DOUBLE|比率|
|14|call_auction_vol_ratio_2|DOUBLE|比率|
|15|call_auction_vol_ratio_3|DOUBLE|比率|

<a id="t32"></a>
## 大宗交易

目录键：`cn_block_trade`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_block_trade) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_block_trade)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|seq_no|BIGINT|序号|
|2|trade_date|DATE|交易日|
|3|symbol|VARCHAR|标的代码|
|4|name|VARCHAR|名称|
|5|pct_chg|DOUBLE|涨跌幅|
|6|close|DOUBLE|收盘价|
|7|trade_price|DOUBLE|成交价|
|8|discount_rate|DOUBLE|比率|
|9|trade_count|BIGINT|成交笔数|
|10|volume|DOUBLE|成交量|
|11|amount|DOUBLE|成交额|
|12|turnover_to_circulating_market_cap|DOUBLE|成交额占流通市值比例(%)|

<a id="t33"></a>
## 板块指数行情(行业+概念·通达信)

目录键：`cn_board/cn_board_index_tdx`；官方子目录：`cn_board_index_tdx`；[官网表项](https://qdc-data.com/library.html#cn_board/cn_board_index_tdx) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|trade_date|DATE|交易日|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|amount|DOUBLE|成交额|

<a id="t34"></a>
## 板块资金流(当日快照)

目录键：`cn_board/cn_board_moneyflow`；官方子目录：`cn_board_moneyflow`；[官网表项](https://qdc-data.com/library.html#cn_board/cn_board_moneyflow) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|DATE|交易日|
|2|board_kind|VARCHAR|板块类别(行业/概念/地域)|
|3|board_code|VARCHAR|代码|
|4|board_name|VARCHAR|名称|
|5|pct_chg|DOUBLE|涨跌幅|
|6|idx_close|DOUBLE|板块指数收盘|
|7|main_net|DOUBLE|主力净额|
|8|main_pct|DOUBLE|百分比|
|9|xl_net|DOUBLE|超大单净额|
|10|xl_pct|DOUBLE|百分比|
|11|big_net|DOUBLE|大单净额|
|12|big_pct|DOUBLE|百分比|
|13|mid_net|DOUBLE|中单净额|
|14|mid_pct|DOUBLE|百分比|
|15|sml_net|DOUBLE|小单净额|
|16|sml_pct|DOUBLE|百分比|
|17|top_stock|VARCHAR|领涨股|
|18|source|VARCHAR|数据来源|

<a id="t35"></a>
## 板块名单(行业/概念/地域)

目录键：`cn_board/cn_board_list`；官方子目录：`cn_board_list`；[官网表项](https://qdc-data.com/library.html#cn_board/cn_board_list) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|rank|BIGINT|排名|
|2|sector_name|VARCHAR|名称|
|3|sector_code|VARCHAR|代码|
|4|last_price|DOUBLE|最新价|
|5|change|DOUBLE|涨跌额|
|6|pct_chg|DOUBLE|涨跌幅|
|7|market_cap|BIGINT|总市值|
|8|turnover_rate|DOUBLE|换手率|
|9|up_count|BIGINT|上涨家数|
|10|down_count|BIGINT|下跌家数|
|11|leading_stock|VARCHAR|领涨股|
|12|leading_stock_chg|DOUBLE|领涨股涨跌幅(%)|
|13|board_kind|VARCHAR|板块类别(行业/概念/地域)|
|14|snapshot_date|VARCHAR|日期|

<a id="t36"></a>
## 板块成分股(概念+行业·每日快照·含历史推定补齐)

目录键：`cn_board/cn_board_member`；官方子目录：`cn_board_member`；[官网表项](https://qdc-data.com/library.html#cn_board/cn_board_member) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|snapshot_date|VARCHAR|日期|
|2|board_kind|VARCHAR|板块类别(行业/概念/地域)|
|3|board_name|VARCHAR|名称|
|4|board_code|VARCHAR|代码|
|5|symbol|VARCHAR|标的代码|

<a id="t37"></a>
## 板块指数行情(同花顺)

目录键：`cn_board/cn_board_index_ths`；官方子目录：`cn_board_index_ths`；[官网表项](https://qdc-data.com/library.html#cn_board/cn_board_index_ths) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|DATE|交易日|
|2|open|DOUBLE|开盘价|
|3|high|DOUBLE|最高价|
|4|low|DOUBLE|最低价|
|5|close|DOUBLE|收盘价|
|6|volume|BIGINT|成交量|
|7|amount|DOUBLE|成交额|
|8|board_name|VARCHAR|名称|
|9|board_code|VARCHAR|代码|
|10|board_kind|VARCHAR|板块类别(行业/概念/地域)|

<a id="t38"></a>
## 同花顺·板块列表

目录键：`cn_board/ths_index`；官方子目录：`ths_index`；[官网表项](https://qdc-data.com/library.html#cn_board/ths_index) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|板块代码,形如 881121.TI|
|2|name|VARCHAR|板块名称|
|3|count|DOUBLE|成分股个数|
|4|exchange|VARCHAR|市场:A=A股,HK=港股,US=美股|
|5|list_date|DATE|板块发布日期|
|6|type|VARCHAR|板块类别:I=行业,N=概念,R=地域,S=同花顺特色,ST=风格,TH=主题,BB=宽基|

<a id="t39"></a>
## 同花顺·板块指数日线(全部板块)

目录键：`cn_board/ths_daily`；官方子目录：`ths_daily`；[官网表项](https://qdc-data.com/library.html#cn_board/ths_daily) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|板块代码,形如 881121.TI|
|2|trade_date|DATE|交易日|
|3|open|DOUBLE|开盘点位|
|4|high|DOUBLE|最高点位|
|5|low|DOUBLE|最低点位|
|6|close|DOUBLE|收盘点位|
|7|pre_close|DOUBLE|昨收点位|
|8|avg_price|DOUBLE|成分股成交均价(元)|
|9|change|DOUBLE|涨跌点数|
|10|pct_change|DOUBLE|涨跌幅(%)|
|11|vol|DOUBLE|成交量(手)|
|12|turnover_rate|DOUBLE|换手率(%)|

<a id="t40"></a>
## 同花顺·板块成分(当前快照)

目录键：`cn_board/ths_member`；官方子目录：`ths_member`；[官网表项](https://qdc-data.com/library.html#cn_board/ths_member) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|板块代码,形如 881121.TI|
|2|con_code|VARCHAR|成分股代码,形如 600519.SH|
|3|con_name|VARCHAR|成分股名称|

<a id="t41"></a>
## 同花顺·行业板块资金流

目录键：`cn_board/ths_moneyflow_ind`；官方子目录：`ths_moneyflow_ind`；[官网表项](https://qdc-data.com/library.html#cn_board/ths_moneyflow_ind) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|DATE|交易日|
|2|ts_code|VARCHAR|板块代码,形如 881121.TI|
|3|industry|VARCHAR|行业名称|
|4|lead_stock|VARCHAR|领涨股|
|5|close|DOUBLE|行业指数收盘点位|
|6|pct_change|DOUBLE|行业涨跌幅(%)|
|7|company_num|BIGINT|成分公司家数|
|8|pct_change_stock|DOUBLE|领涨股涨跌幅(%)|
|9|close_price|DOUBLE|领涨股最新价(元)|
|10|net_buy_amount|DOUBLE|流入资金(亿元)|
|11|net_sell_amount|DOUBLE|流出资金(亿元)|
|12|net_amount|DOUBLE|净额(亿元)|

<a id="t42"></a>
## 同花顺·概念板块资金流

目录键：`cn_board/ths_moneyflow_cnt`；官方子目录：`ths_moneyflow_cnt`；[官网表项](https://qdc-data.com/library.html#cn_board/ths_moneyflow_cnt) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|DATE|交易日|
|2|ts_code|VARCHAR|板块代码,形如 885343.TI|
|3|name|VARCHAR|概念名称|
|4|lead_stock|VARCHAR|领涨股|
|5|close_price|DOUBLE|领涨股最新价(元)|
|6|pct_change|DOUBLE|板块涨跌幅(%)|
|7|industry_index|DOUBLE|板块指数点位|
|8|company_num|BIGINT|成分公司家数|
|9|pct_change_stock|DOUBLE|领涨股涨跌幅(%)|
|10|net_buy_amount|DOUBLE|流入资金(亿元)|
|11|net_sell_amount|DOUBLE|流出资金(亿元)|
|12|net_amount|DOUBLE|净额(亿元)|

<a id="t43"></a>
## 同花顺·人气榜

目录键：`cn_board/ths_hot`；官方子目录：`ths_hot`；[官网表项](https://qdc-data.com/library.html#cn_board/ths_hot) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|DATE|交易日|
|2|data_type|VARCHAR|榜单类别(热股、概念板块、可转债、港股、美股等)|
|3|ts_code|VARCHAR|代码|
|4|ts_name|VARCHAR|名称|
|5|rank|BIGINT|排名|
|6|pct_change|DOUBLE|涨跌幅(%)|
|7|current_price|DOUBLE|现价|
|8|hot|DOUBLE|热度值|
|9|concept|VARCHAR|所属概念标签|
|10|rank_time|VARCHAR|榜单时间|
|11|rank_reason|VARCHAR|上榜理由|

<a id="t44"></a>
## 东财·板块列表(逐日)

目录键：`cn_board/dc_index`；官方子目录：`dc_index`；[官网表项](https://qdc-data.com/library.html#cn_board/dc_index) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|板块代码,形如 BK1036.DC|
|2|trade_date|DATE|交易日|
|3|name|VARCHAR|板块名称|
|4|leading|VARCHAR|领涨股|
|5|leading_code|VARCHAR|领涨股代码|
|6|pct_change|DOUBLE|板块涨跌幅(%)|
|7|leading_pct|DOUBLE|领涨股涨跌幅(%)|
|8|total_mv|DOUBLE|总市值(万元)|
|9|turnover_rate|DOUBLE|换手率(%)|
|10|up_num|DOUBLE|上涨家数|
|11|down_num|DOUBLE|下跌家数|
|12|idx_type|VARCHAR|板块类别(行业板块/概念板块/地域板块)|
|13|level|VARCHAR|行业层级(如东财三级行业)|

<a id="t45"></a>
## 东财·板块指数日线

目录键：`cn_board/dc_daily`；官方子目录：`dc_daily`；[官网表项](https://qdc-data.com/library.html#cn_board/dc_daily) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|板块代码,形如 BK1036.DC|
|2|trade_date|DATE|交易日|
|3|close|DOUBLE|收盘点位|
|4|open|DOUBLE|开盘点位|
|5|high|DOUBLE|最高点位|
|6|low|DOUBLE|最低点位|
|7|change|DOUBLE|涨跌点数|
|8|pct_change|DOUBLE|涨跌幅(%)|
|9|vol|DOUBLE|成交量(手)|
|10|amount|DOUBLE|成交额(元)|
|11|swing|DOUBLE|振幅(%)|
|12|turnover_rate|DOUBLE|换手率(%)|
|13|category|VARCHAR|板块类别(行业板块/概念板块/地域板块)|

<a id="t46"></a>
## 东财·板块成分(逐日历史·含历史推定补齐)

目录键：`cn_board/dc_member`；官方子目录：`dc_member`；[官网表项](https://qdc-data.com/library.html#cn_board/dc_member) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|DATE|交易日|
|2|ts_code|VARCHAR|板块代码,形如 BK1036.DC|
|3|con_code|VARCHAR|成分股代码,形如 600519.SH|
|4|name|VARCHAR|成分股名称|

<a id="t47"></a>
## 东财·人气榜

目录键：`cn_board/dc_hot`；官方子目录：`dc_hot`；[官网表项](https://qdc-data.com/library.html#cn_board/dc_hot) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|DATE|交易日|
|2|data_type|VARCHAR|榜单类别(A股、港股、美股等)|
|3|ts_code|VARCHAR|代码|
|4|ts_name|VARCHAR|名称|
|5|rank|BIGINT|排名|
|6|pct_change|DOUBLE|涨跌幅(%)|
|7|current_price|DOUBLE|现价|
|8|rank_time|VARCHAR|榜单时间|

<a id="t48"></a>
## 东财·大盘资金流

目录键：`cn_board/moneyflow_mkt_dc`；官方子目录：`moneyflow_mkt_dc`；[官网表项](https://qdc-data.com/library.html#cn_board/moneyflow_mkt_dc) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|DATE|交易日|
|2|close_sh|DOUBLE|上证指数收盘点位|
|3|pct_change_sh|DOUBLE|上证指数涨跌幅(%)|
|4|close_sz|DOUBLE|深证成指收盘点位|
|5|pct_change_sz|DOUBLE|深证成指涨跌幅(%)|
|6|net_amount|DOUBLE|主力净流入(元)|
|7|net_amount_rate|DOUBLE|主力净流入占比(%)|
|8|buy_elg_amount|DOUBLE|超大单净流入(元)|
|9|buy_elg_amount_rate|DOUBLE|超大单净流入占比(%)|
|10|buy_lg_amount|DOUBLE|大单净流入(元)|
|11|buy_lg_amount_rate|DOUBLE|大单净流入占比(%)|
|12|buy_md_amount|DOUBLE|中单净流入(元)|
|13|buy_md_amount_rate|DOUBLE|中单净流入占比(%)|
|14|buy_sm_amount|DOUBLE|小单净流入(元)|
|15|buy_sm_amount_rate|DOUBLE|小单净流入占比(%)|

<a id="t49"></a>
## 通达信·板块列表(逐日)

目录键：`cn_board/tdx_index`；官方子目录：`tdx_index`；[官网表项](https://qdc-data.com/library.html#cn_board/tdx_index) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|板块代码,形如 880418.TDX|
|2|trade_date|DATE|交易日|
|3|name|VARCHAR|板块名称|
|4|idx_type|VARCHAR|板块类别(行业板块/概念板块/风格板块/地区板块)|
|5|idx_count|BIGINT|成分股个数|
|6|total_share|DOUBLE|总股本(亿股)|
|7|float_share|DOUBLE|流通股本(亿股)|
|8|total_mv|DOUBLE|总市值(亿元)|
|9|float_mv|DOUBLE|流通市值(亿元)|

<a id="t50"></a>
## 通达信·板块成分(逐日历史)

目录键：`cn_board/tdx_member`；官方子目录：`tdx_member`；[官网表项](https://qdc-data.com/library.html#cn_board/tdx_member) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_board)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|板块代码,形如 880418.TDX|
|2|trade_date|DATE|交易日|
|3|con_code|VARCHAR|成分股代码,形如 600519.SH|
|4|con_name|VARCHAR|成分股名称|

<a id="t51"></a>
## 可转债日线

目录键：`cn_cb_1d`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_cb_1d) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_cb_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量(手,1 手 = 10 张)|
|8|amount|DOUBLE|成交额(元)|
|9|source|VARCHAR|数据来源|

<a id="t52"></a>
## 可转债分钟

目录键：`cn_cb_1m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_cb_1m) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_cb_1m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts|BIGINT|时间戳|
|2|symbol|VARCHAR|标的代码|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量(手,1 手 = 10 张)|
|8|amount|DOUBLE|成交额(元)|
|9|source|VARCHAR|数据来源|

<a id="t53"></a>
## 可转债复权因子(付息除息)

目录键：`cn_cb_adj/adj_factor`；官方子目录：`adj_factor`；[官网表项](https://qdc-data.com/library.html#cn_cb_adj/adj_factor) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_cb_adj)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码,与可转债日线一致(如 113052.XSHG)|
|2|d|DATE|除息日:价格从这一天起扣掉了当期票息(1900-01-01 为起始基准行)|
|3|hfq_factor|DOUBLE|后复权累计因子(起始为 1,每次付息除息时变化)|

<a id="t54"></a>
## 可转债付息除息事件

目录键：`cn_cb_adj/coupon_events`；官方子目录：`coupon_events`；[官网表项](https://qdc-data.com/library.html#cn_cb_adj/coupon_events) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_cb_adj)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码,与可转债日线一致|
|2|ex_date|DATE|除息日|
|3|prev_close|DOUBLE|除息前一交易日收盘价(元/百元面值)|
|4|pre_close|DOUBLE|交易所给的除息日前收盘价(已扣票息)|
|5|coupon_amt|DOUBLE|扣掉的票息 = prev_close − pre_close(元/百元面值)|
|6|coupon_rate|DOUBLE|当期票面利率(%),与 coupon_amt 相符才收录|
|7|period_start|DATE|当期计息起始日|
|8|period_end|DATE|当期计息截止日|

<a id="t55"></a>
## 每日筹码胜率与成本分位

目录键：`cn_chips/cyq_perf`；官方子目录：`cyq_perf`；[官网表项](https://qdc-data.com/library.html#cn_chips/cyq_perf) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_chips)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|股票代码,形如 600519.SH|
|2|trade_date|DATE|交易日|
|3|his_low|DOUBLE|历史最低价(元)|
|4|his_high|DOUBLE|历史最高价(元)|
|5|cost_5pct|DOUBLE|5% 分位成本(元)|
|6|cost_15pct|DOUBLE|15% 分位成本(元)|
|7|cost_50pct|DOUBLE|50% 分位成本(元)|
|8|cost_85pct|DOUBLE|85% 分位成本(元)|
|9|cost_95pct|DOUBLE|95% 分位成本(元)|
|10|weight_avg|DOUBLE|加权平均成本(元)|
|11|winner_rate|DOUBLE|胜率(%):当前价下处于盈利状态的筹码占比|

<a id="t56"></a>
## 每日筹码分布(逐价位)

目录键：`cn_chips/cyq_chips`；官方子目录：`cyq_chips`；[官网表项](https://qdc-data.com/library.html#cn_chips/cyq_chips) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_chips)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|股票代码|
|2|trade_date|DATE|交易日|
|3|price|DOUBLE|价位(元)|
|4|percent|DOUBLE|该价位筹码占比(%)|

<a id="t57"></a>
## 分红送配

目录键：`cn_dividend`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_dividend) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_dividend)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|report_period|VARCHAR|报告期|
|3|ex_date|DATE|日期|
|4|record_date|DATE|日期|
|5|plan_date|DATE|日期|
|6|disclosure_date|DATE|日期|
|7|bonus_total|DOUBLE|送转总比例(每 10 股)|
|8|bonus_share|DOUBLE|股本|
|9|convert_share|DOUBLE|股本|
|10|cash|DOUBLE|现金分红(每 10 股,元)|
|11|div_yield|DOUBLE|股息率(%)|
|12|total_shares|DOUBLE|股本|
|13|progress|VARCHAR|方案进度|

<a id="t58"></a>
## 业绩快报(首次披露版·公告日)

目录键：`cn_earnings/express`；官方子目录：`express`；[官网表项](https://qdc-data.com/library.html#cn_earnings/express) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_earnings)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|seq_no|BIGINT|序号,按报告期、代码排列,无业务含义|
|2|symbol|VARCHAR|股票代码(6 位)|
|3|name|VARCHAR|股票简称|
|4|eps|DOUBLE|每股收益(元)|
|5|revenue|DOUBLE|营业总收入(元)|
|6|revenue_last_year|DOUBLE|上年同期营业总收入(元),取自本次快报|
|7|revenue_yoy|DOUBLE|营业总收入同比(%)|
|8|revenue_qoq_growth|DOUBLE|营业总收入单季度环比(%)|
|9|net_profit|DOUBLE|归属于母公司股东的净利润(元)|
|10|net_profit_last_year|DOUBLE|上年同期归属于母公司股东的净利润(元),取自本次快报|
|11|net_profit_yoy|DOUBLE|归属于母公司股东的净利润同比(%)|
|12|net_profit_qoq|DOUBLE|归属于母公司股东的净利润单季度环比(%)|
|13|nav_per_share|DOUBLE|每股净资产(元)|
|14|roe|DOUBLE|净资产收益率(%)|
|15|industry|VARCHAR|所属行业|
|16|announce_date|DATE|首次公告日:该报告期快报第一次公开披露的日期|
|17|report_period|VARCHAR|报告期,YYYYMMDD,如 20181231|

<a id="t59"></a>
## 业绩快报逐次披露记录(每次披露一行)

目录键：`cn_earnings/express_revisions`；官方子目录：`express_revisions`；[官网表项](https://qdc-data.com/library.html#cn_earnings/express_revisions) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_earnings)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|股票代码(6 位)|
|2|name|VARCHAR|股票简称|
|3|report_period|VARCHAR|报告期,YYYYMMDD|
|4|announce_date|DATE|本次披露日|
|5|revision_no|INTEGER|同一股票同一报告期内按披露日排列的序号,从 1 开始|
|6|revision_type|VARCHAR|披露类型:first_release 首次快报;correction 快报更正或修正公告;restated_in_next_express 下一期快报中作为上年同期数重述|
|7|is_latest|BOOLEAN|是否为该报告期目前最新的一次披露|
|8|eps|DOUBLE|本次披露的每股收益(元)|
|9|revenue|DOUBLE|本次披露的营业总收入(元)|
|10|net_profit|DOUBLE|本次披露的归属于母公司股东的净利润(元)|
|11|values_extracted|BOOLEAN|是否给出了本次披露的数值;false 表示只登记了披露日和公告标题|
|12|value_source|VARCHAR|数值来源:eastmoney / tushare 为首次快报的数据源;cninfo_correction_after 取自更正公告「修正后」;cninfo_correction_before、cninfo_express_text 取自巨潮公告正文;其余为数据源记录并已在公告正文中核到|
|13|source_title|VARCHAR|来源公告标题|
|14|source_id|VARCHAR|巨潮公告编号|

<a id="t60"></a>
## 业绩预告(季节性·公告日)

目录键：`cn_earnings/preann`；官方子目录：`preann`；[官网表项](https://qdc-data.com/library.html#cn_earnings/preann) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_earnings)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|seq_no|BIGINT|序号,无业务含义|
|2|symbol|VARCHAR|股票代码(6 位)|
|3|name|VARCHAR|股票简称|
|4|forecast_metric|VARCHAR|预告指标|
|5|performance_change|VARCHAR|业绩变动说明|
|6|forecast_value|DOUBLE|预告值|
|7|performance_change_range|DOUBLE|业绩变动幅度|
|8|performance_change_reason|VARCHAR|业绩变动原因|
|9|forecast_type|VARCHAR|预告类型(预增、预减、扭亏等)|
|10|prev_year_same_period_value|DOUBLE|上年同期值|
|11|announce_date|DATE|公告日|
|12|report_period|VARCHAR|报告期,YYYYMMDD|

<a id="t61"></a>
## 财报披露预约时间表(前瞻·日更作业)

目录键：`cn_earnings/schedule`；官方子目录：`schedule`；[官网表项](https://qdc-data.com/library.html#cn_earnings/schedule) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_earnings)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|seq_no|BIGINT|序号,无业务含义|
|2|symbol|VARCHAR|股票代码(6 位)|
|3|name|VARCHAR|股票简称|
|4|first_reservation_time|DATE|首次预约披露日|
|5|first_change_date|DATE|第一次变更后的预约披露日|
|6|secondary_change_date|DATE|第二次变更后的预约披露日|
|7|third_change_date|DATE|第三次变更后的预约披露日|
|8|actual_disclosure_date|DATE|实际披露日|
|9|report_period|VARCHAR|报告期,YYYYMMDD|

<a id="t62"></a>
## 股份回购事件

目录键：`cn_equity_events/buyback`；官方子目录：`buyback`；[官网表项](https://qdc-data.com/library.html#cn_equity_events/buyback) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_equity_events)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|seq_no|BIGINT|序号|
|2|symbol|VARCHAR|标的代码|
|3|name|VARCHAR|名称|
|4|last_price|DOUBLE|最新价|
|5|repurchase_price_range|DOUBLE|回购价格上限|
|6|repurchase_qty_lower|DOUBLE|计划回购数量下限(股)|
|7|repurchase_qty_upper|DOUBLE|计划回购数量上限(股)|
|8|pre_announcement_total_shares_ratio_lower|DOUBLE|股本|
|9|pre_announcement_total_shares_ratio_upper|DOUBLE|股本|
|10|repurchase_amount_lower|DOUBLE|计划回购金额下限(元)|
|11|repurchase_amount_upper|DOUBLE|计划回购金额上限(元)|
|12|repurchase_start_date|DATE|日期|
|13|implementation_progress|VARCHAR|实施进度|
|14|repurchased_price_lower|DOUBLE|已回购最低价|
|15|repurchased_price_upper|DOUBLE|已回购最高价|
|16|repurchased_shares|DOUBLE|股本|
|17|repurchased_amount|DOUBLE|已回购金额(元)|
|18|latest_announcement_date|DATE|日期|
|19|snap_date|VARCHAR|日期|

<a id="t63"></a>
## 重要股东增减持

目录键：`cn_equity_events/holder_change`；官方子目录：`holder_change`；[官网表项](https://qdc-data.com/library.html#cn_equity_events/holder_change) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_equity_events)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|name|VARCHAR|名称|
|3|last_price|DOUBLE|最新价|
|4|pct_chg|DOUBLE|涨跌幅|
|5|shareholder_name|VARCHAR|名称|
|6|change_info_change_type|VARCHAR|类型|
|7|change_info_change_qty|DOUBLE|增减持数量(万股)|
|8|change_info_total_share_ratio|DOUBLE|股本|
|9|change_info_float_share_ratio|DOUBLE|股本|
|10|post_change_total_shares|DOUBLE|股本|
|11|post_change_share_ratio_total_shares|DOUBLE|股本|
|12|post_change_float_shares|DOUBLE|股本|
|13|post_change_share_ratio_float_shares|DOUBLE|股本|
|14|change_start_date|DATE|日期|
|15|change_end_date|DATE|日期|
|16|announce_date|DATE|日期|
|17|snap_date|VARCHAR|日期|

<a id="t64"></a>
## 股权质押

目录键：`cn_equity_events/pledge`；官方子目录：`pledge`；[官网表项](https://qdc-data.com/library.html#cn_equity_events/pledge) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_equity_events)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|seq_no|BIGINT|序号|
|2|symbol|VARCHAR|标的代码|
|3|name|VARCHAR|名称|
|4|trade_date|DATE|交易日|
|5|industry|VARCHAR|所属行业|
|6|pledge_pct|DOUBLE|百分比|
|7|pledge_shares|DOUBLE|股本|
|8|pledge_market_cap|DOUBLE|质押市值(元)|
|9|pledge_count|BIGINT|质押笔数|
|10|unrestricted_pledge_shares|DOUBLE|股本|
|11|restricted_share_pledge_count|DOUBLE|股本|
|12|one_year_change|DOUBLE|近一年涨跌幅(%)|
|13|industry_code|VARCHAR|代码|
|14|pledge_date|VARCHAR|日期|

<a id="t65"></a>
## 股份回购·逐次公告进度(tushare)

目录键：`cn_equity_events/repurchase`；官方子目录：`repurchase`；[官网表项](https://qdc-data.com/library.html#cn_equity_events/repurchase) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_equity_events)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|股票代码,形如 600519.SH|
|2|ann_date|DATE|公告日|
|3|end_date|DATE|截止日期|
|4|proc|VARCHAR|进度(董事会预案/股东大会通过/实施/完成/停止等)|
|5|exp_date|DATE|过期日期|
|6|vol|DOUBLE|回购数量(股)|
|7|amount|DOUBLE|回购金额(元)|
|8|high_limit|DOUBLE|回购最高价(元)|
|9|low_limit|DOUBLE|回购最低价(元)|

<a id="t66"></a>
## 股东增减持·逐笔公告(tushare)

目录键：`cn_equity_events/stk_holdertrade`；官方子目录：`stk_holdertrade`；[官网表项](https://qdc-data.com/library.html#cn_equity_events/stk_holdertrade) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_equity_events)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|股票代码,形如 600519.SH|
|2|ann_date|DATE|公告日|
|3|holder_name|VARCHAR|股东名称|
|4|holder_type|VARCHAR|股东类型:G=高管,P=个人,C=公司|
|5|in_de|VARCHAR|IN=增持,DE=减持|
|6|change_vol|DOUBLE|变动数量(股)|
|7|change_ratio|DOUBLE|占流通比例(%)|
|8|after_share|DOUBLE|变动后持股(股)|
|9|after_ratio|DOUBLE|变动后占流通比例(%)|
|10|avg_price|DOUBLE|平均价格(元)|
|11|total_share|DOUBLE|持股总数(股)|

<a id="t67"></a>
## 时点版日频面板(回测首选)

目录键：`cn_estimates/consensus_pit_daily`；官方子目录：`consensus_pit_daily`；[官网表项](https://qdc-data.com/library.html#cn_estimates/consensus_pit_daily) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_estimates)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|DATE|观察日(交易日)。本行只用这一天开盘前已经可见的报告|
|2|symbol|VARCHAR|证券代码,如 600519.XSHG / 000001.XSHE / 920xxx.XBSE,与「A股日线」相同,可直接合并。北交所一律用 920 开头的新代码(旧的 43/83/87 开头代码已换算),新股申购代码已换成上市代码;新三板、B 股、债券等非 A 股代码不收|
|3|stock_code|VARCHAR|6 位 A 股代码,即 symbol 的前 6 位(规则同 symbol)|
|4|fy1|INTEGER|当前预测财年 = 观察日所在自然年(例:2026 年的任何观察日 FY1 都是 2026 年、FY2 是 2027 年;年报尚未披露的 1~4 月也一样)|
|5|eps_fy1|DOUBLE|FY1 每股收益一致预期:各券商最新预测的中位数(元/股,已换算到观察日股本)|
|6|eps_fy1_n|INTEGER|FY1 有效预测的券商数|
|7|eps_fy1_std|DOUBLE|FY1 各券商预测的标准差(预测分歧)|
|8|eps_fy2|DOUBLE|FY2(下一年)每股收益一致预期|
|9|eps_fy2_n|INTEGER|FY2 有效预测的券商数|
|10|eps_fwd12m|DOUBLE|未来 12 个月滚动 EPS = (1−w)×FY1 + w×FY2,w 为观察日在当年已过去的比例;FY1、FY2 缺一则为空|
|11|eps_fy1_up_3m|INTEGER|近 63 个交易日(约 3 个月)上调 FY1 预测的券商数(与该券商自己上一次预测比)|
|12|eps_fy1_down_3m|INTEGER|近 63 个交易日下调 FY1 预测的券商数|
|13|eps_fy1_rev_1m|DOUBLE|近 21 个交易日 FY1 修正比率 =(上调家数−下调家数)/ eps_fy1_n,范围 −1~1|
|14|eps_fy1_rev_3m|DOUBLE|近 63 个交易日 FY1 修正比率|
|15|rating_n|INTEGER|给出明确评级的券商数。评级写法已归一:如 强推/买进/OUTPERFORM 计买入,谨慎增持/OVERWEIGHT 计增持,HOLD/同步大市 计中性;「未覆盖」「暂无」等不算评级|
|16|rating_score|DOUBLE|平均评级得分:买入 1、增持 2、中性 3、减持 4、卖出 5,越低越看好(评级写法归一规则见 rating_n)|
|17|rating_bullish_ratio|DOUBLE|买入与增持占有评级券商的比例|
|18|tp_median|DOUBLE|一致目标价:各券商目标价(区间取中值)的中位数(元,已换算到观察日股本)|
|19|tp_n|INTEGER|给出目标价的券商数|
|20|latest_report_date|DATE|本行计入的报告中最新的「源站标注日期」(东财/新浪/巨潮给报告标的日期,不是研报原文落款日),一定早于 trade_date。它表示截至这一天最新计入的是哪天的报告,不是当天出了几份报告:没有新报告时会连续多日不变|
|21|eps_fy0|DOUBLE|上一年度(FY1−1)实际基本每股收益,只用观察日之前已公告的年报或业绩快报(公告日之后的第一个交易日起才出现),已换算到观察日股本口径;还没公告、或年报公告后又送转而源数据是否已追溯调整无法确认时为空|
|22|eps_fy0_source|VARCHAR|eps_fy0 的来源:annual 年报 / express 业绩快报(年报出来前)|
|23|eps_fy0_date|DATE|eps_fy0 所依据公告的公告日,一定早于 trade_date|
|24|eps_fy1_growth|DOUBLE|FY1 一致预期 EPS 同比增长率 = eps_fy1 / eps_fy0 − 1(两者同为观察日股本口径)。eps_fy0 小于 0.01 元(零、亏损)或为空时不给数|
|25|eps_fy2_growth|DOUBLE|FY2 相对 FY1 的预测增长率 = eps_fy2 / eps_fy1 − 1(两者都是一致预期)。eps_fy1 小于 0.01 元时不给数|

<a id="t68"></a>
## 时点版 EPS 预测事件(报告级)

目录键：`cn_estimates/eps_pit_events`；官方子目录：`eps_pit_events`；[官网表项](https://qdc-data.com/library.html#cn_estimates/eps_pit_events) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_estimates)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|证券代码,如 600519.XSHG / 000001.XSHE / 920xxx.XBSE,与「A股日线」相同,可直接合并。北交所一律用 920 开头的新代码(旧的 43/83/87 开头代码已换算),新股申购代码已换成上市代码;新三板、B 股、债券等非 A 股代码不收|
|2|stock_code|VARCHAR|6 位 A 股代码,即 symbol 的前 6 位(规则同 symbol)|
|3|fiscal_year|INTEGER|预测财年|
|4|broker|VARCHAR|券商(已合并同一公司的更名与写法差异)。仅含持牌证券公司与国际投资银行研究部门|
|5|reported_broker|VARCHAR|报告原文中的机构名|
|6|source|VARCHAR|提供本条数值的来源:eastmoney 东方财富研报(结构化字段)/ sina 新浪研报(从正文抽取,原句见 evidence_quote)|
|7|report_id|VARCHAR|提供本条数值的那个来源的报告编号(东财 infoCode / 新浪 rptid)|
|8|published_date|DATE|源站标注日期:提供本条数值的来源给这份报告标的日期(东财 publishDate / 新浪发布日期)。不是研报原文落款日期,东财通常比原文晚 0~4 天;原文日期见 report_date|
|9|visible_from|DATE|回测允许使用的起始交易日:源站标注日期之后的第一个沪深共同交易日;日更期间新出现的报告另外不早于我方入库后的第一个可用交易日。同券商同财年下一条事件的 visible_from 就是本条失效日|
|10|eps|DOUBLE|预测每股收益(元/股,发布时股本口径)|
|11|prev_eps|DOUBLE|该券商对同一财年的上一次预测(没有则为空)。注意不是上一年度的实际 EPS,不能当同比增长的分母|
|12|prev_published_date|DATE|上一次预测的源站标注日期|
|13|logical_report_id|VARCHAR|同一篇报告的统一编号。东财与新浪关联上的同一篇报告编号相同(L: 开头),整篇只计一次;未关联的为「来源:报告编号」|
|14|report_date|DATE|研报原文落款日期。report_date_basis=pdf 为 PDF 首页核对;=cninfo 为关联到巨潮同券商同研究员记录的日期(抽样 57 份 PDF 有 52 份与巨潮一致);没有证据为空,不猜。原文日期不等于公开可得日,回测请用 visible_from|
|15|report_date_basis|VARCHAR|report_date 的依据:pdf / cninfo / 空|
|16|first_ingested_at|TIMESTAMP|我方首次采到这条来源记录的时间(北京时间)。2026 年 6~7 月以前的历史是批量回灌时间,不代表当时可得|
|17|linked_sources|VARCHAR|这篇报告在哪些来源出现过:eastmoney / sina / eastmoney+sina|
|18|quality_grade|VARCHAR|数值的抽取方式:S_STRUCTURED 东方财富结构化字段;A_RULE 正文按规则解析;A_LLM 模型提议、经程序逐字回原文核验;A_DET / A_DET_FLASH 2016 年以前补采的正文解析(抽检准确率 100% / 97.5%)。约数表述已剔除,不进入本表|
|19|evidence_quote|VARCHAR|新浪正文里写这组预测的原句,可直接对照(东财结构化字段为空;个别早年报告正文里找不到原句时为空)|

<a id="t69"></a>
## 时点版评级与目标价事件(报告级)

目录键：`cn_estimates/rating_pit_events`；官方子目录：`rating_pit_events`；[官网表项](https://qdc-data.com/library.html#cn_estimates/rating_pit_events) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_estimates)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|证券代码,如 600519.XSHG / 000001.XSHE / 920xxx.XBSE,与「A股日线」相同,可直接合并。北交所一律用 920 开头的新代码(旧的 43/83/87 开头代码已换算),新股申购代码已换成上市代码;新三板、B 股、债券等非 A 股代码不收|
|2|stock_code|VARCHAR|6 位 A 股代码,即 symbol 的前 6 位(规则同 symbol)|
|3|broker|VARCHAR|券商(已合并同一公司的更名与写法差异)。仅含持牌证券公司与国际投资银行研究部门|
|4|reported_broker|VARCHAR|报告原文中的机构名|
|5|report_id|VARCHAR|报告编号|
|6|published_date|DATE|巨潮标注日期(与研报原文落款日期抽样 91% 一致)|
|7|visible_from|DATE|开始可见的交易日。同券商下一条事件的 visible_from 就是本条失效日|
|8|rating|VARCHAR|评级原文(券商原写法,未改动;面板的评级统计按归一后的五档计算)|
|9|rating_bucket|VARCHAR|评级归类:buy 买入 / add 增持 / neutral 中性 / reduce 减持 / sell 卖出 / other 其他 / none 未评级|
|10|target_low|DOUBLE|目标价下限(元,发布时股本口径);源数据把上下限写反的已对调,保证 target_low ≤ target_high|
|11|target_high|DOUBLE|目标价上限(元,发布时股本口径)|
|12|target_price|DOUBLE|目标价:有上下限取中值,只有一个取该值|
|13|first_ingested_at|TIMESTAMP|我方首次采到这条巨潮记录的时间(北京时间);2026 年 7 月以前为批量回灌时间|

<a id="t70"></a>
## 送转股本口径表

目录键：`cn_estimates/pit_share_basis`；官方子目录：`pit_share_basis`；[官网表项](https://qdc-data.com/library.html#cn_estimates/pit_share_basis) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_estimates)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|stock_code|VARCHAR|6 位 A 股代码,即 symbol 的前 6 位(规则同 symbol)|
|2|symbol|VARCHAR|证券代码,如 600519.XSHG / 000001.XSHE / 920xxx.XBSE,与「A股日线」相同,可直接合并。北交所一律用 920 开头的新代码(旧的 43/83/87 开头代码已换算),新股申购代码已换成上市代码;新三板、B 股、债券等非 A 股代码不收|
|3|ex_date|DATE|送股/转增除权日|
|4|split_ratio|DOUBLE|本次股本扩大倍数 = 1 +(每10股送股+转增)/ 10|
|5|cum_factor|DOUBLE|截至该除权日的累计倍数。把日期 p 的每股数值换到日期 d:值 × F(p) / F(d),F 取该日或之前最近一条 cum_factor,没有则为 1|

<a id="t71"></a>
## 年度汇总表(查询与截面研究)

目录键：`cn_estimates/consensus`；官方子目录：`consensus`；[官网表项](https://qdc-data.com/library.html#cn_estimates/consensus) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_estimates)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|stock_code|VARCHAR|6 位 A 股代码(北交所为 920 新代码)|
|2|fiscal_year|BIGINT|预测财年(EPS 部分);评级与目标价部分是按巨潮发布年份归入的,见 rate_buy|
|3|eps_median|DOUBLE|EPS 预测中位数(元,发布时股本口径)|
|4|eps_mean|DOUBLE|EPS 预测均值|
|5|num_est|BIGINT|参与汇总的 EPS 预测条数:该财年全部历史报告,同一券商多次预测各计一次,剔除明显离群值后|
|6|eps_high|DOUBLE|EPS 预测最高|
|7|eps_low|DOUBLE|EPS 预测最低|
|8|eps_std|DOUBLE|EPS 预测标准差|
|9|n_sina|BIGINT|来自新浪研报正文的预测数(2024 年以后与东财同一篇报告只计一次)|
|10|n_em|BIGINT|来自东方财富的预测数|
|11|n_growth|BIGINT|已停用,恒为 0(保留列名只为兼容旧程序)|
|12|rate_buy|BIGINT|当年巨潮发布的「买入」评级条数(同一券商多次发布分别计数;年份按巨潮发布年)|
|13|rate_add|BIGINT|当年巨潮发布的「增持」评级条数(同一券商多次发布分别计数;年份按巨潮发布年)|
|14|rate_neutral|BIGINT|当年巨潮发布的「中性」评级条数(同一券商多次发布分别计数;年份按巨潮发布年)|
|15|rate_reduce|BIGINT|当年巨潮发布的「减持」评级条数(同一券商多次发布分别计数;年份按巨潮发布年)|
|16|rate_sale|BIGINT|当年巨潮发布的「卖出」评级条数(同一券商多次发布分别计数;年份按巨潮发布年)|
|17|org_num|BIGINT|当年巨潮发布的明确评级条数合计 = rate_buy+rate_add+rate_neutral+rate_reduce+rate_sale|
|18|aim_high|DOUBLE|当年巨潮发布的目标价最高值(元,发布时股本口径)|
|19|aim_low|DOUBLE|当年巨潮发布的目标价最低值(元,发布时股本口径)|
|20|updated_at|TIMESTAMP|更新时间|

<a id="t72"></a>
## ETF复权因子(除权事件驱动,含份额折算)

目录键：`cn_etf_adj/adj_factor`；官方子目录：`adj_factor`；[官网表项](https://qdc-data.com/library.html#cn_etf_adj/adj_factor) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_etf_adj)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码,与 ETF 日线一致(如 512220.XSHG)|
|2|d|DATE|生效日:价格从这一天起按新口径(1900-01-01 为起始基准行)|
|3|hfq_factor|DOUBLE|后复权累计因子(起始为 1;现金分红、份额拆分/合并时变化)|

<a id="t73"></a>
## ETF份额折算事件(拆分/合并,含拆好的当日净申赎)

目录键：`cn_etf_adj/split_events`；官方子目录：`split_events`；[官网表项](https://qdc-data.com/library.html#cn_etf_adj/split_events) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_etf_adj)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码,与 ETF 日线一致|
|2|code|VARCHAR|六位代码,与基金份额表、净值表一致|
|3|kind|VARCHAR|拆分 / 合并|
|4|nav_date|DATE|折算日:净值从这天起按折算后口径|
|5|ex_date|DATE|价格生效日:日线价格与成交量从这天起按折算后口径(= adj_factor 的 d)|
|6|shares_date|DATE|份额表体现折算的日子(沪市一般等于折算日,深市常在价格生效日)|
|7|ratio|DOUBLE|折算比例:原来 1 份变成几份(合并小于 1)|
|8|ratio_factor|DOUBLE|交易所前收盘口径的比值(含折算日溢价,仅供参考)|
|9|shares_before|DOUBLE|份额表折算前一天的份额(份)|
|10|shares_after|DOUBLE|份额表折算当天的份额(份)|
|11|net_creation|DOUBLE|当日真实净申赎 = shares_after − ratio × shares_before(折算后份额口径,份)|
|12|verified|VARCHAR|nav+shares:净值与份额两边都证实;nav:只有净值证实(2012 年前份额表缺);factor_only:只有交易所口径|
|13|note|VARCHAR|说明|

<a id="t74"></a>
## ETF基金净值

目录键：`cn_etf_nav/nav`；官方子目录：`nav`；[官网表项](https://qdc-data.com/library.html#cn_etf_nav/nav) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_etf_nav)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|code|VARCHAR|标的代码|
|2|date|DATE|日期|
|3|unit_nav|DOUBLE|单位净值|
|4|accum_nav|DOUBLE|累计净值|
|5|daily_return|DOUBLE|日涨幅(%)|
|6|fund_name|VARCHAR|名称|
|7|source|VARCHAR|数据来源|

<a id="t75"></a>
## ETF货币基金收益(万份收益/七日年化)

目录键：`cn_etf_nav/money_yield`；官方子目录：`money_yield`；[官网表项](https://qdc-data.com/library.html#cn_etf_nav/money_yield) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_etf_nav)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|code|VARCHAR|标的代码|
|2|date|DATE|日期|
|3|million_copies_income|DOUBLE|万份收益(每万份基金份额当日收益,元)|
|4|seven_days_yield|DOUBLE|七日年化收益率(%)|
|5|fund_name|VARCHAR|名称|
|6|source|VARCHAR|数据来源|

<a id="t76"></a>
## ETF申赎清单(PCF)

目录键：`cn_etf_pcf`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_etf_pcf) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_etf_pcf)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|VARCHAR|清单日期(YYYYMMDD 文本)|
|2|etf_code|VARCHAR|ETF 代码|
|3|exchange|VARCHAR|交易所:SSE 上交所 / SZSE 深交所|
|4|instrument_id|VARCHAR|成分券代码|
|5|instrument_name|VARCHAR|成分券名称|
|6|quantity|DOUBLE|每个申赎单位应交付的成分券数量(股)|
|7|substitution_flag|VARCHAR|现金替代标志:0 禁止 / 1 允许 / 2 必须 / 3 退补通知 / 4 深市退补|
|8|creation_premium_rate|DOUBLE|申购溢价比例(%)|
|9|redemption_discount_rate|DOUBLE|赎回折价比例(%)|
|10|substitution_cash_amount|DOUBLE|必须现金替代金额|
|11|underlying_security_id_source|VARCHAR|成分券所属市场|
|12|num|BIGINT|当日清单内成分券条数|
|13|fund_name|VARCHAR|基金名称|
|14|nav|DOUBLE|基金单位净值|
|15|navpercu|DOUBLE|每个申赎单位净值|
|16|creation_redemption_unit|DOUBLE|最小申赎单位(份)|
|17|cash_component|DOUBLE|当日现金差额|
|18|pre_cash_component|DOUBLE|前一日现金差额|
|19|max_cash_ratio|DOUBLE|最大现金替代比例(%)|
|20|trading_day|VARCHAR|交易日|
|21|pre_trading_day|VARCHAR|前一交易日|
|22|record_num|BIGINT|记录数|
|23|trade_day|DATE|交易日(派生真日期列,按日期过滤用这一列)|

<a id="t77"></a>
## ★每日技术因子(不复权+后复权)

目录键：`cn_factor_daily`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_factor_daily) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_factor_daily)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|股票代码,形如 600519.SH|
|2|trade_date|DATE|交易日|
|3|open|DOUBLE|开盘价(不复权)|
|4|open_hfq|DOUBLE|开盘价(后复权)|
|5|high|DOUBLE|最高价(不复权)|
|6|high_hfq|DOUBLE|最高价(后复权)|
|7|low|DOUBLE|最低价(不复权)|
|8|low_hfq|DOUBLE|最低价(后复权)|
|9|close|DOUBLE|收盘价(不复权)|
|10|close_hfq|DOUBLE|收盘价(后复权)|
|11|pre_close|DOUBLE|昨收价(不复权)|
|12|change|DOUBLE|涨跌额(不复权)|
|13|pct_chg|DOUBLE|涨跌幅(%)|
|14|vol|DOUBLE|成交量(手)|
|15|amount|DOUBLE|成交额(千元)|
|16|turnover_rate|DOUBLE|换手率(%)|
|17|turnover_rate_f|DOUBLE|换手率(自由流通股,%)|
|18|volume_ratio|DOUBLE|量比|
|19|pe|DOUBLE|市盈率|
|20|pe_ttm|DOUBLE|市盈率 TTM|
|21|pb|DOUBLE|市净率|
|22|ps|DOUBLE|市销率|
|23|ps_ttm|DOUBLE|市销率 TTM|
|24|dv_ratio|DOUBLE|股息率(%)|
|25|dv_ttm|DOUBLE|股息率 TTM(%)|
|26|total_share|DOUBLE|总股本(万股)|
|27|float_share|DOUBLE|流通股本(万股)|
|28|free_share|DOUBLE|自由流通股本(万股)|
|29|total_mv|DOUBLE|总市值(万元)|
|30|circ_mv|DOUBLE|流通市值(万元)|
|31|adj_factor|DOUBLE|复权因子|
|32|asi_bfq|DOUBLE|振动升降指标 ASI(不复权)|
|33|asi_hfq|DOUBLE|振动升降指标 ASI(后复权)|
|34|asit_bfq|DOUBLE|ASI 均线(不复权)|
|35|asit_hfq|DOUBLE|ASI 均线(后复权)|
|36|atr_bfq|DOUBLE|真实波幅均值 ATR(不复权)|
|37|atr_hfq|DOUBLE|真实波幅均值 ATR(后复权)|
|38|bbi_bfq|DOUBLE|多空指标 BBI(不复权)|
|39|bbi_hfq|DOUBLE|多空指标 BBI(后复权)|
|40|bias1_bfq|DOUBLE|乖离率 BIAS1(不复权)|
|41|bias1_hfq|DOUBLE|乖离率 BIAS1(后复权)|
|42|bias2_bfq|DOUBLE|乖离率 BIAS2(不复权)|
|43|bias2_hfq|DOUBLE|乖离率 BIAS2(后复权)|
|44|bias3_bfq|DOUBLE|乖离率 BIAS3(不复权)|
|45|bias3_hfq|DOUBLE|乖离率 BIAS3(后复权)|
|46|boll_lower_bfq|DOUBLE|布林带下轨(不复权)|
|47|boll_lower_hfq|DOUBLE|布林带下轨(后复权)|
|48|boll_mid_bfq|DOUBLE|布林带中轨(不复权)|
|49|boll_mid_hfq|DOUBLE|布林带中轨(后复权)|
|50|boll_upper_bfq|DOUBLE|布林带上轨(不复权)|
|51|boll_upper_hfq|DOUBLE|布林带上轨(后复权)|
|52|brar_ar_bfq|DOUBLE|人气指标 AR(不复权)|
|53|brar_ar_hfq|DOUBLE|人气指标 AR(后复权)|
|54|brar_br_bfq|DOUBLE|意愿指标 BR(不复权)|
|55|brar_br_hfq|DOUBLE|意愿指标 BR(后复权)|
|56|cci_bfq|DOUBLE|顺势指标 CCI(不复权)|
|57|cci_hfq|DOUBLE|顺势指标 CCI(后复权)|
|58|cr_bfq|DOUBLE|能量指标 CR(不复权)|
|59|cr_hfq|DOUBLE|能量指标 CR(后复权)|
|60|dfma_dif_bfq|DOUBLE|平行线差 DMA 的 DIF(不复权)|
|61|dfma_dif_hfq|DOUBLE|平行线差 DMA 的 DIF(后复权)|
|62|dfma_difma_bfq|DOUBLE|平行线差 DMA 的 DIFMA(不复权)|
|63|dfma_difma_hfq|DOUBLE|平行线差 DMA 的 DIFMA(后复权)|
|64|dmi_adx_bfq|DOUBLE|趋向指标 ADX(不复权)|
|65|dmi_adx_hfq|DOUBLE|趋向指标 ADX(后复权)|
|66|dmi_adxr_bfq|DOUBLE|趋向指标 ADXR(不复权)|
|67|dmi_adxr_hfq|DOUBLE|趋向指标 ADXR(后复权)|
|68|dmi_mdi_bfq|DOUBLE|趋向指标 MDI(不复权)|
|69|dmi_mdi_hfq|DOUBLE|趋向指标 MDI(后复权)|
|70|dmi_pdi_bfq|DOUBLE|趋向指标 PDI(不复权)|
|71|dmi_pdi_hfq|DOUBLE|趋向指标 PDI(后复权)|
|72|downdays|DOUBLE|连跌天数|
|73|updays|DOUBLE|连涨天数|
|74|dpo_bfq|DOUBLE|区间震荡线 DPO(不复权)|
|75|dpo_hfq|DOUBLE|区间震荡线 DPO(后复权)|
|76|madpo_bfq|DOUBLE|DPO 均线(不复权)|
|77|madpo_hfq|DOUBLE|DPO 均线(后复权)|
|78|ema_bfq_10|DOUBLE|10 日指数均线(不复权)|
|79|ema_bfq_20|DOUBLE|20 日指数均线(不复权)|
|80|ema_bfq_250|DOUBLE|250 日指数均线(不复权)|
|81|ema_bfq_30|DOUBLE|30 日指数均线(不复权)|
|82|ema_bfq_5|DOUBLE|5 日指数均线(不复权)|
|83|ema_bfq_60|DOUBLE|60 日指数均线(不复权)|
|84|ema_bfq_90|DOUBLE|90 日指数均线(不复权)|
|85|ema_hfq_10|DOUBLE|10 日指数均线(后复权)|
|86|ema_hfq_20|DOUBLE|20 日指数均线(后复权)|
|87|ema_hfq_250|DOUBLE|250 日指数均线(后复权)|
|88|ema_hfq_30|DOUBLE|30 日指数均线(后复权)|
|89|ema_hfq_5|DOUBLE|5 日指数均线(后复权)|
|90|ema_hfq_60|DOUBLE|60 日指数均线(后复权)|
|91|ema_hfq_90|DOUBLE|90 日指数均线(后复权)|
|92|emv_bfq|DOUBLE|简易波动指标 EMV(不复权)|
|93|emv_hfq|DOUBLE|简易波动指标 EMV(后复权)|
|94|maemv_bfq|DOUBLE|EMV 均线(不复权)|
|95|maemv_hfq|DOUBLE|EMV 均线(后复权)|
|96|expma_12_bfq|DOUBLE|指数平均数 EXPMA(12)(不复权)|
|97|expma_12_hfq|DOUBLE|指数平均数 EXPMA(12)(后复权)|
|98|expma_50_bfq|DOUBLE|指数平均数 EXPMA(50)(不复权)|
|99|expma_50_hfq|DOUBLE|指数平均数 EXPMA(50)(后复权)|
|100|kdj_bfq|DOUBLE|随机指标 KDJ 的 J(不复权)|
|101|kdj_hfq|DOUBLE|随机指标 KDJ 的 J(后复权)|
|102|kdj_d_bfq|DOUBLE|随机指标 KDJ 的 D(不复权)|
|103|kdj_d_hfq|DOUBLE|随机指标 KDJ 的 D(后复权)|
|104|kdj_k_bfq|DOUBLE|随机指标 KDJ 的 K(不复权)|
|105|kdj_k_hfq|DOUBLE|随机指标 KDJ 的 K(后复权)|
|106|ktn_down_bfq|DOUBLE|肯特纳通道下轨(不复权)|
|107|ktn_down_hfq|DOUBLE|肯特纳通道下轨(后复权)|
|108|ktn_mid_bfq|DOUBLE|肯特纳通道中轨(不复权)|
|109|ktn_mid_hfq|DOUBLE|肯特纳通道中轨(后复权)|
|110|ktn_upper_bfq|DOUBLE|肯特纳通道上轨(不复权)|
|111|ktn_upper_hfq|DOUBLE|肯特纳通道上轨(后复权)|
|112|lowdays|DOUBLE|距前低天数(近期新低)|
|113|topdays|DOUBLE|距前高天数(近期新高)|
|114|ma_bfq_10|DOUBLE|10 日均线(不复权)|
|115|ma_bfq_20|DOUBLE|20 日均线(不复权)|
|116|ma_bfq_250|DOUBLE|250 日均线(不复权)|
|117|ma_bfq_30|DOUBLE|30 日均线(不复权)|
|118|ma_bfq_5|DOUBLE|5 日均线(不复权)|
|119|ma_bfq_60|DOUBLE|60 日均线(不复权)|
|120|ma_bfq_90|DOUBLE|90 日均线(不复权)|
|121|ma_hfq_10|DOUBLE|10 日均线(后复权)|
|122|ma_hfq_20|DOUBLE|20 日均线(后复权)|
|123|ma_hfq_250|DOUBLE|250 日均线(后复权)|
|124|ma_hfq_30|DOUBLE|30 日均线(后复权)|
|125|ma_hfq_5|DOUBLE|5 日均线(后复权)|
|126|ma_hfq_60|DOUBLE|60 日均线(后复权)|
|127|ma_hfq_90|DOUBLE|90 日均线(后复权)|
|128|macd_bfq|DOUBLE|MACD 柱(不复权)|
|129|macd_hfq|DOUBLE|MACD 柱(后复权)|
|130|macd_dea_bfq|DOUBLE|MACD 的 DEA(不复权)|
|131|macd_dea_hfq|DOUBLE|MACD 的 DEA(后复权)|
|132|macd_dif_bfq|DOUBLE|MACD 的 DIF(不复权)|
|133|macd_dif_hfq|DOUBLE|MACD 的 DIF(后复权)|
|134|mass_bfq|DOUBLE|梅斯线 MASS(不复权)|
|135|mass_hfq|DOUBLE|梅斯线 MASS(后复权)|
|136|ma_mass_bfq|DOUBLE|MASS 均线(不复权)|
|137|ma_mass_hfq|DOUBLE|MASS 均线(后复权)|
|138|mfi_bfq|DOUBLE|资金流量指标 MFI(不复权)|
|139|mfi_hfq|DOUBLE|资金流量指标 MFI(后复权)|
|140|mtm_bfq|DOUBLE|动量指标 MTM(不复权)|
|141|mtm_hfq|DOUBLE|动量指标 MTM(后复权)|
|142|mtmma_bfq|DOUBLE|MTM 均线(不复权)|
|143|mtmma_hfq|DOUBLE|MTM 均线(后复权)|
|144|obv_bfq|DOUBLE|能量潮 OBV(不复权)|
|145|obv_hfq|DOUBLE|能量潮 OBV(后复权)|
|146|psy_bfq|DOUBLE|心理线 PSY(不复权)|
|147|psy_hfq|DOUBLE|心理线 PSY(后复权)|
|148|psyma_bfq|DOUBLE|PSY 均线(不复权)|
|149|psyma_hfq|DOUBLE|PSY 均线(后复权)|
|150|roc_bfq|DOUBLE|变动率 ROC(不复权)|
|151|roc_hfq|DOUBLE|变动率 ROC(后复权)|
|152|maroc_bfq|DOUBLE|ROC 均线(不复权)|
|153|maroc_hfq|DOUBLE|ROC 均线(后复权)|
|154|rsi_bfq_12|DOUBLE|12 日相对强弱 RSI(不复权)|
|155|rsi_bfq_24|DOUBLE|24 日相对强弱 RSI(不复权)|
|156|rsi_bfq_6|DOUBLE|6 日相对强弱 RSI(不复权)|
|157|rsi_hfq_12|DOUBLE|12 日相对强弱 RSI(后复权)|
|158|rsi_hfq_24|DOUBLE|24 日相对强弱 RSI(后复权)|
|159|rsi_hfq_6|DOUBLE|6 日相对强弱 RSI(后复权)|
|160|taq_down_bfq|DOUBLE|唐安奇通道下轨(不复权)|
|161|taq_down_hfq|DOUBLE|唐安奇通道下轨(后复权)|
|162|taq_mid_bfq|DOUBLE|唐安奇通道中轨(不复权)|
|163|taq_mid_hfq|DOUBLE|唐安奇通道中轨(后复权)|
|164|taq_up_bfq|DOUBLE|唐安奇通道上轨(不复权)|
|165|taq_up_hfq|DOUBLE|唐安奇通道上轨(后复权)|
|166|trix_bfq|DOUBLE|三重指数平滑 TRIX(不复权)|
|167|trix_hfq|DOUBLE|三重指数平滑 TRIX(后复权)|
|168|trma_bfq|DOUBLE|TRIX 均线(不复权)|
|169|trma_hfq|DOUBLE|TRIX 均线(后复权)|
|170|vr_bfq|DOUBLE|成交量变异率 VR(不复权)|
|171|vr_hfq|DOUBLE|成交量变异率 VR(后复权)|
|172|wr_bfq|DOUBLE|威廉指标 WR(不复权)|
|173|wr_hfq|DOUBLE|威廉指标 WR(后复权)|
|174|wr1_bfq|DOUBLE|威廉指标 WR1(不复权)|
|175|wr1_hfq|DOUBLE|威廉指标 WR1(后复权)|
|176|xsii_td1_bfq|DOUBLE|薛斯通道 II TD1(不复权)|
|177|xsii_td1_hfq|DOUBLE|薛斯通道 II TD1(后复权)|
|178|xsii_td2_bfq|DOUBLE|薛斯通道 II TD2(不复权)|
|179|xsii_td2_hfq|DOUBLE|薛斯通道 II TD2(后复权)|
|180|xsii_td3_bfq|DOUBLE|薛斯通道 II TD3(不复权)|
|181|xsii_td3_hfq|DOUBLE|薛斯通道 II TD3(后复权)|
|182|xsii_td4_bfq|DOUBLE|薛斯通道 II TD4(不复权)|
|183|xsii_td4_hfq|DOUBLE|薛斯通道 II TD4(后复权)|

<a id="t78"></a>
## 利润表(统一·同花顺)

目录键：`cn_fin_statements/income`；官方子目录：`income`；[官网表项](https://qdc-data.com/library.html#cn_fin_statements/income) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_fin_statements)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|report_date|DATE|报告期|
|3|notice_date|DATE|公告日期|
|4|SECUCODE|VARCHAR|标的代码（带交易所后缀）|
|5|SECURITY_CODE|VARCHAR|标的代码|
|6|SECURITY_NAME_ABBR|VARCHAR|标的简称|
|7|ORG_CODE|VARCHAR|代码|
|8|ORG_TYPE|VARCHAR|类型|
|9|REPORT_DATE_1|VARCHAR|日期|
|10|REPORT_TYPE|VARCHAR|类型|
|11|REPORT_DATE_NAME|VARCHAR|名称|
|12|SECURITY_TYPE_CODE|VARCHAR|代码|
|13|NOTICE_DATE_1|VARCHAR|日期|
|14|UPDATE_DATE|VARCHAR|更新日期|
|15|CURRENCY|VARCHAR|计价货币|
|16|TOTAL_OPERATE_INCOME|DOUBLE|营业总收入|
|17|TOTAL_OPERATE_INCOME_YOY|DOUBLE|营业总收入（同比）|
|18|OPERATE_INCOME|DOUBLE|营业收入|
|19|OPERATE_INCOME_YOY|DOUBLE|营业收入（同比）|
|20|INTEREST_INCOME|DOUBLE|利息收入|
|21|INTEREST_INCOME_YOY|DOUBLE|利息收入（同比）|
|22|EARNED_PREMIUM|DOUBLE|已赚保费|
|23|EARNED_PREMIUM_YOY|DOUBLE|已赚保费（同比）|
|24|FEE_COMMISSION_INCOME|DOUBLE|手续费及佣金收入|
|25|FEE_COMMISSION_INCOME_YOY|DOUBLE|手续费及佣金收入（同比）|
|26|OTHER_BUSINESS_INCOME|DOUBLE|其他业务收入|
|27|OTHER_BUSINESS_INCOME_YOY|DOUBLE|其他业务收入（同比）|
|28|TOI_OTHER|DOUBLE|营业总收入其他项|
|29|TOI_OTHER_YOY|DOUBLE|营业总收入其他项（同比）|
|30|TOTAL_OPERATE_COST|DOUBLE|营业总成本|
|31|TOTAL_OPERATE_COST_YOY|DOUBLE|营业总成本（同比）|
|32|OPERATE_COST|DOUBLE|营业成本|
|33|OPERATE_COST_YOY|DOUBLE|营业成本（同比）|
|34|INTEREST_EXPENSE|DOUBLE|利息支出|
|35|INTEREST_EXPENSE_YOY|DOUBLE|利息支出（同比）|
|36|FEE_COMMISSION_EXPENSE|DOUBLE|手续费及佣金支出|
|37|FEE_COMMISSION_EXPENSE_YOY|DOUBLE|手续费及佣金支出（同比）|
|38|RESEARCH_EXPENSE|DOUBLE|研发费用|
|39|RESEARCH_EXPENSE_YOY|DOUBLE|研发费用（同比）|
|40|SURRENDER_VALUE|DOUBLE|退保金|
|41|SURRENDER_VALUE_YOY|DOUBLE|退保金（同比）|
|42|NET_COMPENSATE_EXPENSE|DOUBLE|赔付支出净额|
|43|NET_COMPENSATE_EXPENSE_YOY|DOUBLE|赔付支出净额（同比）|
|44|NET_CONTRACT_RESERVE|DOUBLE|提取保险责任准备金净额|
|45|NET_CONTRACT_RESERVE_YOY|DOUBLE|提取保险责任准备金净额（同比）|
|46|POLICY_BONUS_EXPENSE|DOUBLE|保单红利支出|
|47|POLICY_BONUS_EXPENSE_YOY|DOUBLE|保单红利支出（同比）|
|48|REINSURE_EXPENSE|DOUBLE|分保费用|
|49|REINSURE_EXPENSE_YOY|DOUBLE|分保费用（同比）|
|50|OTHER_BUSINESS_COST|DOUBLE|其他业务成本|
|51|OTHER_BUSINESS_COST_YOY|DOUBLE|其他业务成本（同比）|
|52|OPERATE_TAX_ADD|DOUBLE|税金及附加|
|53|OPERATE_TAX_ADD_YOY|DOUBLE|税金及附加（同比）|
|54|SALE_EXPENSE|DOUBLE|销售费用|
|55|SALE_EXPENSE_YOY|DOUBLE|销售费用（同比）|
|56|MANAGE_EXPENSE|DOUBLE|管理费用|
|57|MANAGE_EXPENSE_YOY|DOUBLE|管理费用（同比）|
|58|ME_RESEARCH_EXPENSE|DOUBLE|管理费用中的研发费用|
|59|ME_RESEARCH_EXPENSE_YOY|DOUBLE|管理费用中的研发费用（同比）|
|60|FINANCE_EXPENSE|DOUBLE|财务费用|
|61|FINANCE_EXPENSE_YOY|DOUBLE|财务费用（同比）|
|62|FE_INTEREST_EXPENSE|DOUBLE|财务费用中的利息费用|
|63|FE_INTEREST_EXPENSE_YOY|DOUBLE|财务费用中的利息费用（同比）|
|64|FE_INTEREST_INCOME|DOUBLE|财务费用中的利息收入|
|65|FE_INTEREST_INCOME_YOY|DOUBLE|财务费用中的利息收入（同比）|
|66|ASSET_IMPAIRMENT_LOSS|DOUBLE|资产减值损失|
|67|ASSET_IMPAIRMENT_LOSS_YOY|DOUBLE|资产减值损失（同比）|
|68|CREDIT_IMPAIRMENT_LOSS|DOUBLE|信用减值损失|
|69|CREDIT_IMPAIRMENT_LOSS_YOY|DOUBLE|信用减值损失（同比）|
|70|TOC_OTHER|DOUBLE|营业总成本其他项|
|71|TOC_OTHER_YOY|DOUBLE|营业总成本其他项（同比）|
|72|FAIRVALUE_CHANGE_INCOME|DOUBLE|公允价值变动收益|
|73|FAIRVALUE_CHANGE_INCOME_YOY|DOUBLE|公允价值变动收益（同比）|
|74|INVEST_INCOME|DOUBLE|投资收益|
|75|INVEST_INCOME_YOY|DOUBLE|投资收益（同比）|
|76|INVEST_JOINT_INCOME|DOUBLE|对联营合营企业的投资收益|
|77|INVEST_JOINT_INCOME_YOY|DOUBLE|对联营合营企业的投资收益（同比）|
|78|NET_EXPOSURE_INCOME|DOUBLE|净敞口套期收益|
|79|NET_EXPOSURE_INCOME_YOY|DOUBLE|净敞口套期收益（同比）|
|80|EXCHANGE_INCOME|DOUBLE|汇兑收益|
|81|EXCHANGE_INCOME_YOY|DOUBLE|汇兑收益（同比）|
|82|ASSET_DISPOSAL_INCOME|DOUBLE|资产处置收益|
|83|ASSET_DISPOSAL_INCOME_YOY|DOUBLE|资产处置收益（同比）|
|84|ASSET_IMPAIRMENT_INCOME|DOUBLE|资产减值损失（按收益列示）|
|85|ASSET_IMPAIRMENT_INCOME_YOY|DOUBLE|资产减值损失（按收益列示）（同比）|
|86|CREDIT_IMPAIRMENT_INCOME|DOUBLE|信用减值损失（按收益列示）|
|87|CREDIT_IMPAIRMENT_INCOME_YOY|DOUBLE|信用减值损失（按收益列示）（同比）|
|88|OTHER_INCOME|DOUBLE|其他收益|
|89|OTHER_INCOME_YOY|DOUBLE|其他收益（同比）|
|90|OPERATE_PROFIT_OTHER|DOUBLE|未列|
|91|OPERATE_PROFIT_OTHER_YOY|DOUBLE|未列|
|92|OPERATE_PROFIT_BALANCE|DOUBLE|未列|
|93|OPERATE_PROFIT_BALANCE_YOY|DOUBLE|未列|
|94|OPERATE_PROFIT|DOUBLE|营业利润|
|95|OPERATE_PROFIT_YOY|DOUBLE|营业利润（同比）|
|96|NONBUSINESS_INCOME|DOUBLE|营业外收入|
|97|NONBUSINESS_INCOME_YOY|DOUBLE|营业外收入（同比）|
|98|NONCURRENT_DISPOSAL_INCOME|DOUBLE|未列|
|99|NONCURRENT_DISPOSAL_INCOME_YOY|DOUBLE|未列|
|100|NONBUSINESS_EXPENSE|DOUBLE|营业外支出|
|101|NONBUSINESS_EXPENSE_YOY|DOUBLE|营业外支出（同比）|
|102|NONCURRENT_DISPOSAL_LOSS|DOUBLE|未列|
|103|NONCURRENT_DISPOSAL_LOSS_YOY|DOUBLE|未列|
|104|EFFECT_TP_OTHER|DOUBLE|未列|
|105|EFFECT_TP_OTHER_YOY|DOUBLE|未列|
|106|TOTAL_PROFIT_BALANCE|DOUBLE|未列|
|107|TOTAL_PROFIT_BALANCE_YOY|DOUBLE|未列|
|108|TOTAL_PROFIT|DOUBLE|利润总额|
|109|TOTAL_PROFIT_YOY|DOUBLE|利润总额（同比）|
|110|INCOME_TAX|DOUBLE|所得税费用|
|111|INCOME_TAX_YOY|DOUBLE|所得税费用（同比）|
|112|EFFECT_NETPROFIT_OTHER|DOUBLE|未列|
|113|EFFECT_NETPROFIT_OTHER_YOY|DOUBLE|未列|
|114|EFFECT_NETPROFIT_BALANCE|DOUBLE|未列|
|115|EFFECT_NETPROFIT_BALANCE_YOY|DOUBLE|未列|
|116|UNCONFIRM_INVEST_LOSS|DOUBLE|未列|
|117|UNCONFIRM_INVEST_LOSS_YOY|DOUBLE|未列|
|118|NETPROFIT|DOUBLE|净利润|
|119|NETPROFIT_YOY|DOUBLE|净利润（同比）|
|120|PRECOMBINE_PROFIT|DOUBLE|被合并方合并前净利润|
|121|PRECOMBINE_PROFIT_YOY|DOUBLE|被合并方合并前净利润（同比）|
|122|CONTINUED_NETPROFIT|DOUBLE|持续经营净利润|
|123|CONTINUED_NETPROFIT_YOY|DOUBLE|持续经营净利润（同比）|
|124|DISCONTINUED_NETPROFIT|DOUBLE|终止经营净利润|
|125|DISCONTINUED_NETPROFIT_YOY|DOUBLE|终止经营净利润（同比）|
|126|PARENT_NETPROFIT|DOUBLE|归母净利润|
|127|PARENT_NETPROFIT_YOY|DOUBLE|归母净利润（同比）|
|128|MINORITY_INTEREST|DOUBLE|少数股东损益|
|129|MINORITY_INTEREST_YOY|DOUBLE|少数股东损益（同比）|
|130|DEDUCT_PARENT_NETPROFIT|DOUBLE|扣非归母净利润|
|131|DEDUCT_PARENT_NETPROFIT_YOY|DOUBLE|扣非归母净利润（同比）|
|132|NETPROFIT_OTHER|DOUBLE|未列|
|133|NETPROFIT_OTHER_YOY|DOUBLE|未列|
|134|NETPROFIT_BALANCE|DOUBLE|未列|
|135|NETPROFIT_BALANCE_YOY|DOUBLE|未列|
|136|BASIC_EPS|DOUBLE|基本每股收益|
|137|BASIC_EPS_YOY|DOUBLE|基本每股收益（同比）|
|138|DILUTED_EPS|DOUBLE|稀释每股收益|
|139|DILUTED_EPS_YOY|DOUBLE|稀释每股收益（同比）|
|140|OTHER_COMPRE_INCOME|DOUBLE|其他综合收益|
|141|OTHER_COMPRE_INCOME_YOY|DOUBLE|其他综合收益（同比）|
|142|PARENT_OCI|DOUBLE|归属母公司其他综合收益|
|143|PARENT_OCI_YOY|DOUBLE|归属母公司其他综合收益（同比）|
|144|MINORITY_OCI|DOUBLE|少数股东其他综合收益|
|145|MINORITY_OCI_YOY|DOUBLE|少数股东其他综合收益（同比）|
|146|PARENT_OCI_OTHER|DOUBLE|未列|
|147|PARENT_OCI_OTHER_YOY|DOUBLE|未列|
|148|PARENT_OCI_BALANCE|DOUBLE|未列|
|149|PARENT_OCI_BALANCE_YOY|DOUBLE|未列|
|150|UNABLE_OCI|DOUBLE|未列|
|151|UNABLE_OCI_YOY|DOUBLE|未列|
|152|CREDITRISK_FAIRVALUE_CHANGE|DOUBLE|未列|
|153|CREDITRISK_FAIRVALUE_CHANGE_YOY|DOUBLE|未列|
|154|OTHERRIGHT_FAIRVALUE_CHANGE|DOUBLE|未列|
|155|OTHERRIGHT_FAIRVALUE_CHANGE_YOY|DOUBLE|未列|
|156|SETUP_PROFIT_CHANGE|DOUBLE|未列|
|157|SETUP_PROFIT_CHANGE_YOY|DOUBLE|未列|
|158|RIGHTLAW_UNABLE_OCI|DOUBLE|未列|
|159|RIGHTLAW_UNABLE_OCI_YOY|DOUBLE|未列|
|160|UNABLE_OCI_OTHER|DOUBLE|未列|
|161|UNABLE_OCI_OTHER_YOY|DOUBLE|未列|
|162|UNABLE_OCI_BALANCE|DOUBLE|未列|
|163|UNABLE_OCI_BALANCE_YOY|DOUBLE|未列|
|164|ABLE_OCI|DOUBLE|未列|
|165|ABLE_OCI_YOY|DOUBLE|未列|
|166|RIGHTLAW_ABLE_OCI|DOUBLE|未列|
|167|RIGHTLAW_ABLE_OCI_YOY|DOUBLE|未列|
|168|AFA_FAIRVALUE_CHANGE|DOUBLE|未列|
|169|AFA_FAIRVALUE_CHANGE_YOY|DOUBLE|未列|
|170|HMI_AFA|DOUBLE|未列|
|171|HMI_AFA_YOY|DOUBLE|未列|
|172|CASHFLOW_HEDGE_VALID|DOUBLE|未列|
|173|CASHFLOW_HEDGE_VALID_YOY|DOUBLE|未列|
|174|CREDITOR_FAIRVALUE_CHANGE|DOUBLE|未列|
|175|CREDITOR_FAIRVALUE_CHANGE_YOY|DOUBLE|未列|
|176|CREDITOR_IMPAIRMENT_RESERVE|DOUBLE|未列|
|177|CREDITOR_IMPAIRMENT_RESERVE_YOY|DOUBLE|未列|
|178|FINANCE_OCI_AMT|DOUBLE|未列|
|179|FINANCE_OCI_AMT_YOY|DOUBLE|未列|
|180|CONVERT_DIFF|DOUBLE|未列|
|181|CONVERT_DIFF_YOY|DOUBLE|未列|
|182|ABLE_OCI_OTHER|DOUBLE|未列|
|183|ABLE_OCI_OTHER_YOY|DOUBLE|未列|
|184|ABLE_OCI_BALANCE|DOUBLE|未列|
|185|ABLE_OCI_BALANCE_YOY|DOUBLE|未列|
|186|OCI_OTHER|DOUBLE|未列|
|187|OCI_OTHER_YOY|DOUBLE|未列|
|188|OCI_BALANCE|DOUBLE|未列|
|189|OCI_BALANCE_YOY|DOUBLE|未列|
|190|TOTAL_COMPRE_INCOME|DOUBLE|综合收益总额|
|191|TOTAL_COMPRE_INCOME_YOY|DOUBLE|综合收益总额（同比）|
|192|PARENT_TCI|DOUBLE|归属母公司综合收益|
|193|PARENT_TCI_YOY|DOUBLE|归属母公司综合收益（同比）|
|194|MINORITY_TCI|DOUBLE|少数股东综合收益|
|195|MINORITY_TCI_YOY|DOUBLE|少数股东综合收益（同比）|
|196|PRECOMBINE_TCI|DOUBLE|未列|
|197|PRECOMBINE_TCI_YOY|DOUBLE|未列|
|198|EFFECT_TCI_BALANCE|DOUBLE|未列|
|199|EFFECT_TCI_BALANCE_YOY|DOUBLE|未列|
|200|TCI_OTHER|DOUBLE|未列|
|201|TCI_OTHER_YOY|DOUBLE|未列|
|202|TCI_BALANCE|DOUBLE|未列|
|203|TCI_BALANCE_YOY|DOUBLE|未列|
|204|ACF_END_INCOME|DOUBLE|未列|
|205|ACF_END_INCOME_YOY|DOUBLE|未列|
|206|OPINION_TYPE|VARCHAR|类型|
|207|INTEREST_NI|DOUBLE|未列|
|208|INTEREST_NI_YOY|DOUBLE|未列|
|209|FEE_COMMISSION_NI|DOUBLE|未列|
|210|FEE_COMMISSION_NI_YOY|DOUBLE|未列|
|211|OPERATE_INCOME_OTHER|DOUBLE|未列|
|212|OPERATE_INCOME_OTHER_YOY|DOUBLE|未列|
|213|OPERATE_INCOME_BALANCE|DOUBLE|未列|
|214|OPERATE_INCOME_BALANCE_YOY|DOUBLE|未列|
|215|OPERATE_EXPENSE|DOUBLE|未列|
|216|OPERATE_EXPENSE_YOY|DOUBLE|未列|
|217|BUSINESS_MANAGE_EXPENSE|DOUBLE|未列|
|218|BUSINESS_MANAGE_EXPENSE_YOY|DOUBLE|未列|
|219|OPERATE_EXPENSE_OTHER|DOUBLE|未列|
|220|OPERATE_EXPENSE_OTHER_YOY|DOUBLE|未列|
|221|OPERATE_EXPENSE_BALANCE|DOUBLE|未列|
|222|OPERATE_EXPENSE_BALANCE_YOY|DOUBLE|未列|
|223|OSOPINION_TYPE|VARCHAR|类型|
|224|AGENT_SECURITY_NI|DOUBLE|未列|
|225|SECURITY_UNDERWRITE_NI|DOUBLE|未列|
|226|ASSET_MANAGE_NI|DOUBLE|未列|
|227|FINANCE_ADVISER_NI|DOUBLE|未列|
|228|RECOMMEND_NI|DOUBLE|未列|
|229|FUND_MANAGE_NI|DOUBLE|未列|
|230|FUND_SALE_NI|DOUBLE|未列|
|231|BROKER_NI|DOUBLE|未列|
|232|COMMISSION_NI_OTHER|DOUBLE|未列|
|233|ASSETMANAGE_FEE_NI|DOUBLE|未列|
|234|BROKER_FEE_NI|DOUBLE|未列|
|235|INVESTBANK_FEE_NI|DOUBLE|未列|
|236|AGENT_SECURITY_NI_YOY|DOUBLE|未列|
|237|SECURITY_UNDERWRITE_NI_YOY|DOUBLE|未列|
|238|ASSET_MANAGE_NI_YOY|DOUBLE|未列|
|239|FINANCE_ADVISER_NI_YOY|DOUBLE|未列|
|240|RECOMMEND_NI_YOY|DOUBLE|未列|
|241|FUND_MANAGE_NI_YOY|DOUBLE|未列|
|242|FUND_SALE_NI_YOY|DOUBLE|未列|
|243|BROKER_NI_YOY|DOUBLE|未列|
|244|COMMISSION_NI_OTHER_YOY|DOUBLE|未列|
|245|ASSETMANAGE_FEE_NI_YOY|DOUBLE|未列|
|246|BROKER_FEE_NI_YOY|DOUBLE|未列|
|247|INVESTBANK_FEE_NI_YOY|DOUBLE|未列|
|248|INSURANCE_INCOME|DOUBLE|未列|
|249|REINSURE_INCOME|DOUBLE|未列|
|250|REINSURE_PREMIUM|DOUBLE|未列|
|251|EXTRACT_UNEXPIRE_RESERVE|DOUBLE|未列|
|252|EARNED_PREMIUM_BALANCE|DOUBLE|未列|
|253|BANK_INTEREST_NI|DOUBLE|未列|
|254|BANK_INTEREST_INCOME|DOUBLE|未列|
|255|BANK_INTEREST_EXPENSE|DOUBLE|未列|
|256|UNINSURANCE_CNI|DOUBLE|未列|
|257|UNINSURANCE_CI|DOUBLE|未列|
|258|UNINSURANCE_CE|DOUBLE|未列|
|259|FAIRVALUE_CHANGE|DOUBLE|未列|
|260|COMPENSATE_EXPENSE|DOUBLE|未列|
|261|AMORTIZE_COMPENSATE_EXPENSE|DOUBLE|未列|
|262|EXTRACT_INSURANCE_RESERVE|DOUBLE|未列|
|263|AMORTIZE_INSURANCE_RESERVE|DOUBLE|未列|
|264|AMORTIZE_REINSURE_EXPENSE|DOUBLE|未列|
|265|INSURANCE_INCOME_YOY|DOUBLE|未列|
|266|REINSURE_INCOME_YOY|DOUBLE|未列|
|267|REINSURE_PREMIUM_YOY|DOUBLE|未列|
|268|EXTRACT_UNEXPIRE_RESERVE_YOY|DOUBLE|未列|
|269|EARNED_PREMIUM_BALANCE_YOY|DOUBLE|未列|
|270|BANK_INTEREST_NI_YOY|DOUBLE|未列|
|271|BANK_INTEREST_INCOME_YOY|DOUBLE|未列|
|272|BANK_INTEREST_EXPENSE_YOY|DOUBLE|未列|
|273|UNINSURANCE_CNI_YOY|DOUBLE|未列|
|274|UNINSURANCE_CI_YOY|DOUBLE|未列|
|275|UNINSURANCE_CE_YOY|DOUBLE|未列|
|276|FAIRVALUE_CHANGE_YOY|DOUBLE|未列|
|277|COMPENSATE_EXPENSE_YOY|DOUBLE|未列|
|278|AMORTIZE_COMPENSATE_EXPENSE_YOY|DOUBLE|未列|
|279|EXTRACT_INSURANCE_RESERVE_YOY|DOUBLE|未列|
|280|AMORTIZE_INSURANCE_RESERVE_YOY|DOUBLE|未列|
|281|AMORTIZE_REINSURE_EXPENSE_YOY|DOUBLE|未列|

<a id="t79"></a>
## 资产负债表(统一·同花顺)

目录键：`cn_fin_statements/balance`；官方子目录：`balance`；[官网表项](https://qdc-data.com/library.html#cn_fin_statements/balance) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_fin_statements)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|report_date|DATE|报告期|
|3|notice_date|DATE|公告日期|
|4|SECUCODE|VARCHAR|标的代码（带交易所后缀）|
|5|SECURITY_CODE|VARCHAR|标的代码|
|6|SECURITY_NAME_ABBR|VARCHAR|标的简称|
|7|ORG_CODE|VARCHAR|代码|
|8|ORG_TYPE|VARCHAR|类型|
|9|REPORT_DATE_1|VARCHAR|日期|
|10|REPORT_TYPE|VARCHAR|类型|
|11|REPORT_DATE_NAME|VARCHAR|名称|
|12|SECURITY_TYPE_CODE|VARCHAR|代码|
|13|NOTICE_DATE_1|VARCHAR|日期|
|14|UPDATE_DATE|VARCHAR|更新日期|
|15|CURRENCY|VARCHAR|计价货币|
|16|ACCEPT_DEPOSIT_INTERBANK|DOUBLE|未列|
|17|ACCOUNTS_PAYABLE|DOUBLE|应付账款|
|18|ACCOUNTS_RECE|DOUBLE|应收账款|
|19|ACCRUED_EXPENSE|DOUBLE|未列|
|20|ADVANCE_RECEIVABLES|DOUBLE|未列|
|21|AGENT_TRADE_SECURITY|DOUBLE|未列|
|22|AGENT_UNDERWRITE_SECURITY|DOUBLE|未列|
|23|AMORTIZE_COST_FINASSET|DOUBLE|未列|
|24|AMORTIZE_COST_FINLIAB|DOUBLE|未列|
|25|AMORTIZE_COST_NCFINASSET|DOUBLE|未列|
|26|AMORTIZE_COST_NCFINLIAB|DOUBLE|未列|
|27|APPOINT_FVTPL_FINASSET|DOUBLE|未列|
|28|APPOINT_FVTPL_FINLIAB|DOUBLE|未列|
|29|ASSET_BALANCE|DOUBLE|未列|
|30|ASSET_OTHER|DOUBLE|未列|
|31|ASSIGN_CASH_DIVIDEND|DOUBLE|未列|
|32|AVAILABLE_SALE_FINASSET|DOUBLE|未列|
|33|BOND_PAYABLE|DOUBLE|应付债券|
|34|BORROW_FUND|DOUBLE|未列|
|35|BUY_RESALE_FINASSET|DOUBLE|未列|
|36|CAPITAL_RESERVE|DOUBLE|资本公积|
|37|CIP|DOUBLE|在建工程|
|38|CONSUMPTIVE_BIOLOGICAL_ASSET|DOUBLE|未列|
|39|CONTRACT_ASSET|DOUBLE|合同资产|
|40|CONTRACT_LIAB|DOUBLE|合同负债|
|41|CONVERT_DIFF|DOUBLE|未列|
|42|CREDITOR_INVEST|DOUBLE|未列|
|43|CURRENT_ASSET_BALANCE|DOUBLE|未列|
|44|CURRENT_ASSET_OTHER|DOUBLE|未列|
|45|CURRENT_LIAB_BALANCE|DOUBLE|未列|
|46|CURRENT_LIAB_OTHER|DOUBLE|未列|
|47|DEFER_INCOME|DOUBLE|未列|
|48|DEFER_INCOME_1YEAR|DOUBLE|未列|
|49|DEFER_TAX_ASSET|DOUBLE|递延所得税资产|
|50|DEFER_TAX_LIAB|DOUBLE|递延所得税负债|
|51|DERIVE_FINASSET|DOUBLE|未列|
|52|DERIVE_FINLIAB|DOUBLE|未列|
|53|DEVELOP_EXPENSE|DOUBLE|开发支出|
|54|DIV_HOLDSALE_ASSET|DOUBLE|未列|
|55|DIV_HOLDSALE_LIAB|DOUBLE|未列|
|56|DIVIDEND_PAYABLE|DOUBLE|未列|
|57|DIVIDEND_RECE|DOUBLE|未列|
|58|EQUITY_BALANCE|DOUBLE|未列|
|59|EQUITY_OTHER|DOUBLE|未列|
|60|EXPORT_REFUND_RECE|DOUBLE|未列|
|61|FEE_COMMISSION_PAYABLE|DOUBLE|未列|
|62|FIN_FUND|DOUBLE|未列|
|63|FINANCE_RECE|DOUBLE|未列|
|64|FIXED_ASSET|DOUBLE|固定资产|
|65|FIXED_ASSET_DISPOSAL|DOUBLE|未列|
|66|FVTOCI_FINASSET|DOUBLE|未列|
|67|FVTOCI_NCFINASSET|DOUBLE|未列|
|68|FVTPL_FINASSET|DOUBLE|未列|
|69|FVTPL_FINLIAB|DOUBLE|未列|
|70|GENERAL_RISK_RESERVE|DOUBLE|未列|
|71|GOODWILL|DOUBLE|商誉|
|72|HOLD_MATURITY_INVEST|DOUBLE|未列|
|73|HOLDSALE_ASSET|DOUBLE|未列|
|74|HOLDSALE_LIAB|DOUBLE|未列|
|75|INSURANCE_CONTRACT_RESERVE|DOUBLE|未列|
|76|INTANGIBLE_ASSET|DOUBLE|无形资产|
|77|INTEREST_PAYABLE|DOUBLE|未列|
|78|INTEREST_RECE|DOUBLE|未列|
|79|INTERNAL_PAYABLE|DOUBLE|未列|
|80|INTERNAL_RECE|DOUBLE|未列|
|81|INVENTORY|DOUBLE|存货|
|82|INVEST_REALESTATE|DOUBLE|投资性房地产|
|83|LEASE_LIAB|DOUBLE|租赁负债|
|84|LEND_FUND|DOUBLE|未列|
|85|LIAB_BALANCE|DOUBLE|未列|
|86|LIAB_EQUITY_BALANCE|DOUBLE|未列|
|87|LIAB_EQUITY_OTHER|DOUBLE|未列|
|88|LIAB_OTHER|DOUBLE|未列|
|89|LOAN_ADVANCE|DOUBLE|未列|
|90|LOAN_PBC|DOUBLE|未列|
|91|LONG_EQUITY_INVEST|DOUBLE|长期股权投资|
|92|LONG_LOAN|DOUBLE|长期借款|
|93|LONG_PAYABLE|DOUBLE|未列|
|94|LONG_PREPAID_EXPENSE|DOUBLE|长期待摊费用|
|95|LONG_RECE|DOUBLE|未列|
|96|LONG_STAFFSALARY_PAYABLE|DOUBLE|未列|
|97|MINORITY_EQUITY|DOUBLE|未列|
|98|MONETARYFUNDS|DOUBLE|货币资金|
|99|NONCURRENT_ASSET_1YEAR|DOUBLE|未列|
|100|NONCURRENT_ASSET_BALANCE|DOUBLE|未列|
|101|NONCURRENT_ASSET_OTHER|DOUBLE|未列|
|102|NONCURRENT_LIAB_1YEAR|DOUBLE|未列|
|103|NONCURRENT_LIAB_BALANCE|DOUBLE|未列|
|104|NONCURRENT_LIAB_OTHER|DOUBLE|未列|
|105|NOTE_ACCOUNTS_PAYABLE|DOUBLE|未列|
|106|NOTE_ACCOUNTS_RECE|DOUBLE|未列|
|107|NOTE_PAYABLE|DOUBLE|未列|
|108|NOTE_RECE|DOUBLE|未列|
|109|OIL_GAS_ASSET|DOUBLE|未列|
|110|OTHER_COMPRE_INCOME|DOUBLE|其他综合收益|
|111|OTHER_CREDITOR_INVEST|DOUBLE|未列|
|112|OTHER_CURRENT_ASSET|DOUBLE|未列|
|113|OTHER_CURRENT_LIAB|DOUBLE|未列|
|114|OTHER_EQUITY_INVEST|DOUBLE|未列|
|115|OTHER_EQUITY_OTHER|DOUBLE|未列|
|116|OTHER_EQUITY_TOOL|DOUBLE|未列|
|117|OTHER_NONCURRENT_ASSET|DOUBLE|未列|
|118|OTHER_NONCURRENT_FINASSET|DOUBLE|未列|
|119|OTHER_NONCURRENT_LIAB|DOUBLE|未列|
|120|OTHER_PAYABLE|DOUBLE|其他应付款|
|121|OTHER_RECE|DOUBLE|其他应收款|
|122|PARENT_EQUITY_BALANCE|DOUBLE|未列|
|123|PARENT_EQUITY_OTHER|DOUBLE|未列|
|124|PERPETUAL_BOND|DOUBLE|未列|
|125|PERPETUAL_BOND_PAYBALE|DOUBLE|未列|
|126|PREDICT_CURRENT_LIAB|DOUBLE|未列|
|127|PREDICT_LIAB|DOUBLE|未列|
|128|PREFERRED_SHARES|DOUBLE|股本|
|129|PREFERRED_SHARES_PAYBALE|DOUBLE|股本|
|130|PREMIUM_RECE|DOUBLE|未列|
|131|PREPAYMENT|DOUBLE|预付款项|
|132|PRODUCTIVE_BIOLOGY_ASSET|DOUBLE|未列|
|133|PROJECT_MATERIAL|DOUBLE|未列|
|134|RC_RESERVE_RECE|DOUBLE|未列|
|135|REINSURE_PAYABLE|DOUBLE|未列|
|136|REINSURE_RECE|DOUBLE|未列|
|137|SELL_REPO_FINASSET|DOUBLE|未列|
|138|SETTLE_EXCESS_RESERVE|DOUBLE|未列|
|139|SHARE_CAPITAL|DOUBLE|实收资本（股本）|
|140|SHORT_BOND_PAYABLE|DOUBLE|未列|
|141|SHORT_FIN_PAYABLE|DOUBLE|未列|
|142|SHORT_LOAN|DOUBLE|短期借款|
|143|SPECIAL_PAYABLE|DOUBLE|未列|
|144|SPECIAL_RESERVE|DOUBLE|未列|
|145|STAFF_SALARY_PAYABLE|DOUBLE|应付职工薪酬|
|146|SUBSIDY_RECE|DOUBLE|未列|
|147|SURPLUS_RESERVE|DOUBLE|盈余公积|
|148|TAX_PAYABLE|DOUBLE|应交税费|
|149|TOTAL_ASSETS|DOUBLE|资产总计|
|150|TOTAL_CURRENT_ASSETS|DOUBLE|流动资产合计|
|151|TOTAL_CURRENT_LIAB|DOUBLE|流动负债合计|
|152|TOTAL_EQUITY|DOUBLE|所有者权益合计|
|153|TOTAL_LIAB_EQUITY|DOUBLE|负债和所有者权益总计|
|154|TOTAL_LIABILITIES|DOUBLE|负债合计|
|155|TOTAL_NONCURRENT_ASSETS|DOUBLE|非流动资产合计|
|156|TOTAL_NONCURRENT_LIAB|DOUBLE|非流动负债合计|
|157|TOTAL_OTHER_PAYABLE|DOUBLE|未列|
|158|TOTAL_OTHER_RECE|DOUBLE|未列|
|159|TOTAL_PARENT_EQUITY|DOUBLE|归属母公司所有者权益合计|
|160|TRADE_FINASSET|DOUBLE|未列|
|161|TRADE_FINASSET_NOTFVTPL|DOUBLE|未列|
|162|TRADE_FINLIAB|DOUBLE|未列|
|163|TRADE_FINLIAB_NOTFVTPL|DOUBLE|未列|
|164|TREASURY_SHARES|DOUBLE|库存股|
|165|UNASSIGN_RPOFIT|DOUBLE|未分配利润|
|166|UNCONFIRM_INVEST_LOSS|DOUBLE|未列|
|167|USERIGHT_ASSET|DOUBLE|未列|
|168|ACCEPT_DEPOSIT_INTERBANK_YOY|DOUBLE|未列|
|169|ACCOUNTS_PAYABLE_YOY|DOUBLE|应付账款（同比）|
|170|ACCOUNTS_RECE_YOY|DOUBLE|应收账款（同比）|
|171|ACCRUED_EXPENSE_YOY|DOUBLE|未列|
|172|ADVANCE_RECEIVABLES_YOY|DOUBLE|未列|
|173|AGENT_TRADE_SECURITY_YOY|DOUBLE|未列|
|174|AGENT_UNDERWRITE_SECURITY_YOY|DOUBLE|未列|
|175|AMORTIZE_COST_FINASSET_YOY|DOUBLE|未列|
|176|AMORTIZE_COST_FINLIAB_YOY|DOUBLE|未列|
|177|AMORTIZE_COST_NCFINASSET_YOY|DOUBLE|未列|
|178|AMORTIZE_COST_NCFINLIAB_YOY|DOUBLE|未列|
|179|APPOINT_FVTPL_FINASSET_YOY|DOUBLE|未列|
|180|APPOINT_FVTPL_FINLIAB_YOY|DOUBLE|未列|
|181|ASSET_BALANCE_YOY|DOUBLE|未列|
|182|ASSET_OTHER_YOY|DOUBLE|未列|
|183|ASSIGN_CASH_DIVIDEND_YOY|DOUBLE|未列|
|184|AVAILABLE_SALE_FINASSET_YOY|DOUBLE|未列|
|185|BOND_PAYABLE_YOY|DOUBLE|应付债券（同比）|
|186|BORROW_FUND_YOY|DOUBLE|未列|
|187|BUY_RESALE_FINASSET_YOY|DOUBLE|未列|
|188|CAPITAL_RESERVE_YOY|DOUBLE|资本公积（同比）|
|189|CIP_YOY|DOUBLE|在建工程（同比）|
|190|CONSUMPTIVE_BIOLOGICAL_ASSET_YOY|DOUBLE|未列|
|191|CONTRACT_ASSET_YOY|DOUBLE|合同资产（同比）|
|192|CONTRACT_LIAB_YOY|DOUBLE|合同负债（同比）|
|193|CONVERT_DIFF_YOY|DOUBLE|未列|
|194|CREDITOR_INVEST_YOY|DOUBLE|未列|
|195|CURRENT_ASSET_BALANCE_YOY|DOUBLE|未列|
|196|CURRENT_ASSET_OTHER_YOY|DOUBLE|未列|
|197|CURRENT_LIAB_BALANCE_YOY|DOUBLE|未列|
|198|CURRENT_LIAB_OTHER_YOY|DOUBLE|未列|
|199|DEFER_INCOME_1YEAR_YOY|DOUBLE|未列|
|200|DEFER_INCOME_YOY|DOUBLE|未列|
|201|DEFER_TAX_ASSET_YOY|DOUBLE|递延所得税资产（同比）|
|202|DEFER_TAX_LIAB_YOY|DOUBLE|递延所得税负债（同比）|
|203|DERIVE_FINASSET_YOY|DOUBLE|未列|
|204|DERIVE_FINLIAB_YOY|DOUBLE|未列|
|205|DEVELOP_EXPENSE_YOY|DOUBLE|开发支出（同比）|
|206|DIV_HOLDSALE_ASSET_YOY|DOUBLE|未列|
|207|DIV_HOLDSALE_LIAB_YOY|DOUBLE|未列|
|208|DIVIDEND_PAYABLE_YOY|DOUBLE|未列|
|209|DIVIDEND_RECE_YOY|DOUBLE|未列|
|210|EQUITY_BALANCE_YOY|DOUBLE|未列|
|211|EQUITY_OTHER_YOY|DOUBLE|未列|
|212|EXPORT_REFUND_RECE_YOY|DOUBLE|未列|
|213|FEE_COMMISSION_PAYABLE_YOY|DOUBLE|未列|
|214|FIN_FUND_YOY|DOUBLE|未列|
|215|FINANCE_RECE_YOY|DOUBLE|未列|
|216|FIXED_ASSET_DISPOSAL_YOY|DOUBLE|未列|
|217|FIXED_ASSET_YOY|DOUBLE|固定资产（同比）|
|218|FVTOCI_FINASSET_YOY|DOUBLE|未列|
|219|FVTOCI_NCFINASSET_YOY|DOUBLE|未列|
|220|FVTPL_FINASSET_YOY|DOUBLE|未列|
|221|FVTPL_FINLIAB_YOY|DOUBLE|未列|
|222|GENERAL_RISK_RESERVE_YOY|DOUBLE|未列|
|223|GOODWILL_YOY|DOUBLE|商誉（同比）|
|224|HOLD_MATURITY_INVEST_YOY|DOUBLE|未列|
|225|HOLDSALE_ASSET_YOY|DOUBLE|未列|
|226|HOLDSALE_LIAB_YOY|DOUBLE|未列|
|227|INSURANCE_CONTRACT_RESERVE_YOY|DOUBLE|未列|
|228|INTANGIBLE_ASSET_YOY|DOUBLE|无形资产（同比）|
|229|INTEREST_PAYABLE_YOY|DOUBLE|未列|
|230|INTEREST_RECE_YOY|DOUBLE|未列|
|231|INTERNAL_PAYABLE_YOY|DOUBLE|未列|
|232|INTERNAL_RECE_YOY|DOUBLE|未列|
|233|INVENTORY_YOY|DOUBLE|存货（同比）|
|234|INVEST_REALESTATE_YOY|DOUBLE|投资性房地产（同比）|
|235|LEASE_LIAB_YOY|DOUBLE|租赁负债（同比）|
|236|LEND_FUND_YOY|DOUBLE|未列|
|237|LIAB_BALANCE_YOY|DOUBLE|未列|
|238|LIAB_EQUITY_BALANCE_YOY|DOUBLE|未列|
|239|LIAB_EQUITY_OTHER_YOY|DOUBLE|未列|
|240|LIAB_OTHER_YOY|DOUBLE|未列|
|241|LOAN_ADVANCE_YOY|DOUBLE|未列|
|242|LOAN_PBC_YOY|DOUBLE|未列|
|243|LONG_EQUITY_INVEST_YOY|DOUBLE|长期股权投资（同比）|
|244|LONG_LOAN_YOY|DOUBLE|长期借款（同比）|
|245|LONG_PAYABLE_YOY|DOUBLE|未列|
|246|LONG_PREPAID_EXPENSE_YOY|DOUBLE|长期待摊费用（同比）|
|247|LONG_RECE_YOY|DOUBLE|未列|
|248|LONG_STAFFSALARY_PAYABLE_YOY|DOUBLE|未列|
|249|MINORITY_EQUITY_YOY|DOUBLE|未列|
|250|MONETARYFUNDS_YOY|DOUBLE|货币资金（同比）|
|251|NONCURRENT_ASSET_1YEAR_YOY|DOUBLE|未列|
|252|NONCURRENT_ASSET_BALANCE_YOY|DOUBLE|未列|
|253|NONCURRENT_ASSET_OTHER_YOY|DOUBLE|未列|
|254|NONCURRENT_LIAB_1YEAR_YOY|DOUBLE|未列|
|255|NONCURRENT_LIAB_BALANCE_YOY|DOUBLE|未列|
|256|NONCURRENT_LIAB_OTHER_YOY|DOUBLE|未列|
|257|NOTE_ACCOUNTS_PAYABLE_YOY|DOUBLE|未列|
|258|NOTE_ACCOUNTS_RECE_YOY|DOUBLE|未列|
|259|NOTE_PAYABLE_YOY|DOUBLE|未列|
|260|NOTE_RECE_YOY|DOUBLE|未列|
|261|OIL_GAS_ASSET_YOY|DOUBLE|未列|
|262|OTHER_COMPRE_INCOME_YOY|DOUBLE|其他综合收益（同比）|
|263|OTHER_CREDITOR_INVEST_YOY|DOUBLE|未列|
|264|OTHER_CURRENT_ASSET_YOY|DOUBLE|未列|
|265|OTHER_CURRENT_LIAB_YOY|DOUBLE|未列|
|266|OTHER_EQUITY_INVEST_YOY|DOUBLE|未列|
|267|OTHER_EQUITY_OTHER_YOY|DOUBLE|未列|
|268|OTHER_EQUITY_TOOL_YOY|DOUBLE|未列|
|269|OTHER_NONCURRENT_ASSET_YOY|DOUBLE|未列|
|270|OTHER_NONCURRENT_FINASSET_YOY|DOUBLE|未列|
|271|OTHER_NONCURRENT_LIAB_YOY|DOUBLE|未列|
|272|OTHER_PAYABLE_YOY|DOUBLE|其他应付款（同比）|
|273|OTHER_RECE_YOY|DOUBLE|其他应收款（同比）|
|274|PARENT_EQUITY_BALANCE_YOY|DOUBLE|未列|
|275|PARENT_EQUITY_OTHER_YOY|DOUBLE|未列|
|276|PERPETUAL_BOND_PAYBALE_YOY|DOUBLE|未列|
|277|PERPETUAL_BOND_YOY|DOUBLE|未列|
|278|PREDICT_CURRENT_LIAB_YOY|DOUBLE|未列|
|279|PREDICT_LIAB_YOY|DOUBLE|未列|
|280|PREFERRED_SHARES_PAYBALE_YOY|DOUBLE|股本|
|281|PREFERRED_SHARES_YOY|DOUBLE|股本|
|282|PREMIUM_RECE_YOY|DOUBLE|未列|
|283|PREPAYMENT_YOY|DOUBLE|预付款项（同比）|
|284|PRODUCTIVE_BIOLOGY_ASSET_YOY|DOUBLE|未列|
|285|PROJECT_MATERIAL_YOY|DOUBLE|未列|
|286|RC_RESERVE_RECE_YOY|DOUBLE|未列|
|287|REINSURE_PAYABLE_YOY|DOUBLE|未列|
|288|REINSURE_RECE_YOY|DOUBLE|未列|
|289|SELL_REPO_FINASSET_YOY|DOUBLE|未列|
|290|SETTLE_EXCESS_RESERVE_YOY|DOUBLE|未列|
|291|SHARE_CAPITAL_YOY|DOUBLE|实收资本（股本）（同比）|
|292|SHORT_BOND_PAYABLE_YOY|DOUBLE|未列|
|293|SHORT_FIN_PAYABLE_YOY|DOUBLE|未列|
|294|SHORT_LOAN_YOY|DOUBLE|短期借款（同比）|
|295|SPECIAL_PAYABLE_YOY|DOUBLE|未列|
|296|SPECIAL_RESERVE_YOY|DOUBLE|未列|
|297|STAFF_SALARY_PAYABLE_YOY|DOUBLE|应付职工薪酬（同比）|
|298|SUBSIDY_RECE_YOY|DOUBLE|未列|
|299|SURPLUS_RESERVE_YOY|DOUBLE|盈余公积（同比）|
|300|TAX_PAYABLE_YOY|DOUBLE|应交税费（同比）|
|301|TOTAL_ASSETS_YOY|DOUBLE|资产总计（同比）|
|302|TOTAL_CURRENT_ASSETS_YOY|DOUBLE|流动资产合计（同比）|
|303|TOTAL_CURRENT_LIAB_YOY|DOUBLE|流动负债合计（同比）|
|304|TOTAL_EQUITY_YOY|DOUBLE|所有者权益合计（同比）|
|305|TOTAL_LIAB_EQUITY_YOY|DOUBLE|负债和所有者权益总计（同比）|
|306|TOTAL_LIABILITIES_YOY|DOUBLE|负债合计（同比）|
|307|TOTAL_NONCURRENT_ASSETS_YOY|DOUBLE|非流动资产合计（同比）|
|308|TOTAL_NONCURRENT_LIAB_YOY|DOUBLE|非流动负债合计（同比）|
|309|TOTAL_OTHER_PAYABLE_YOY|DOUBLE|未列|
|310|TOTAL_OTHER_RECE_YOY|DOUBLE|未列|
|311|TOTAL_PARENT_EQUITY_YOY|DOUBLE|归属母公司所有者权益合计（同比）|
|312|TRADE_FINASSET_NOTFVTPL_YOY|DOUBLE|未列|
|313|TRADE_FINASSET_YOY|DOUBLE|未列|
|314|TRADE_FINLIAB_NOTFVTPL_YOY|DOUBLE|未列|
|315|TRADE_FINLIAB_YOY|DOUBLE|未列|
|316|TREASURY_SHARES_YOY|DOUBLE|库存股（同比）|
|317|UNASSIGN_RPOFIT_YOY|DOUBLE|未分配利润（同比）|
|318|UNCONFIRM_INVEST_LOSS_YOY|DOUBLE|未列|
|319|USERIGHT_ASSET_YOY|DOUBLE|未列|
|320|OPINION_TYPE|VARCHAR|类型|
|321|OSOPINION_TYPE|VARCHAR|类型|
|322|LISTING_STATE|VARCHAR|未列|
|323|CASH_DEPOSIT_PBC|DOUBLE|未列|
|324|DEPOSIT_INTERBANK|DOUBLE|未列|
|325|PRECIOUS_METAL|DOUBLE|未列|
|326|INVEST_RECE|DOUBLE|未列|
|327|INVEST_SUBSIDIARY|DOUBLE|未列|
|328|INVEST_JOINT|DOUBLE|未列|
|329|PEND_MORTGAGE_ASSET|DOUBLE|未列|
|330|MORTGAGE_ASSET_IMPAIRMENT|DOUBLE|未列|
|331|NET_PENDMORTGAGE_ASSET|DOUBLE|未列|
|332|OTHER_ASSET|DOUBLE|未列|
|333|IOFI_DEPOSIT|DOUBLE|未列|
|334|ACCEPT_DEPOSIT|DOUBLE|未列|
|335|OUTWARD_REMIT|DOUBLE|未列|
|336|CD_NOTE_PAYABLE|DOUBLE|未列|
|337|DEPOSIT_CERTIFICATE|DOUBLE|未列|
|338|SUBBOND_PAYABLE|DOUBLE|未列|
|339|OTHER_LIAB|DOUBLE|未列|
|340|INVEST_REVALUE_RESERVE|DOUBLE|未列|
|341|HEDGE_RESERVE|DOUBLE|未列|
|342|ADVICE_ASSIGN_DIVIDEND|DOUBLE|未列|
|343|AGENT_BUSINESS_ASSET|DOUBLE|未列|
|344|AGENT_BUSINESS_LIAB|DOUBLE|未列|
|345|CASH_DEPOSIT_PBC_YOY|DOUBLE|未列|
|346|DEPOSIT_INTERBANK_YOY|DOUBLE|未列|
|347|PRECIOUS_METAL_YOY|DOUBLE|未列|
|348|INVEST_RECE_YOY|DOUBLE|未列|
|349|INVEST_SUBSIDIARY_YOY|DOUBLE|未列|
|350|INVEST_JOINT_YOY|DOUBLE|未列|
|351|PEND_MORTGAGE_ASSET_YOY|DOUBLE|未列|
|352|MORTGAGE_ASSET_IMPAIRMENT_YOY|DOUBLE|未列|
|353|NET_PENDMORTGAGE_ASSET_YOY|DOUBLE|未列|
|354|OTHER_ASSET_YOY|DOUBLE|未列|
|355|IOFI_DEPOSIT_YOY|DOUBLE|未列|
|356|ACCEPT_DEPOSIT_YOY|DOUBLE|未列|
|357|OUTWARD_REMIT_YOY|DOUBLE|未列|
|358|CD_NOTE_PAYABLE_YOY|DOUBLE|未列|
|359|DEPOSIT_CERTIFICATE_YOY|DOUBLE|未列|
|360|SUBBOND_PAYABLE_YOY|DOUBLE|未列|
|361|OTHER_LIAB_YOY|DOUBLE|未列|
|362|INVEST_REVALUE_RESERVE_YOY|DOUBLE|未列|
|363|HEDGE_RESERVE_YOY|DOUBLE|未列|
|364|ADVICE_ASSIGN_DIVIDEND_YOY|DOUBLE|未列|
|365|AGENT_BUSINESS_ASSET_YOY|DOUBLE|未列|
|366|AGENT_BUSINESS_LIAB_YOY|DOUBLE|未列|
|367|CUSTOMER_DEPOSIT|DOUBLE|未列|
|368|CUSTOMER_CREDIT_DEPOSIT|DOUBLE|未列|
|369|CUSTOMER_EXCESS_RESERVE|DOUBLE|未列|
|370|CREDIT_EXCESS_RESERVE|DOUBLE|未列|
|371|FIN_SECURITY|DOUBLE|未列|
|372|RECEIVABLES|DOUBLE|未列|
|373|REFUND_DEPOSIT_PAY|DOUBLE|未列|
|374|TRADE_SEAT_FEE|DOUBLE|未列|
|375|PLEDGE_LOAN|DOUBLE|未列|
|376|CREDIT_AGENT_SECURITY|DOUBLE|未列|
|377|TRADE_RISK_RESERVE|DOUBLE|未列|
|378|CUSTOMER_DEPOSIT_YOY|DOUBLE|未列|
|379|CUSTOMER_CREDIT_DEPOSIT_YOY|DOUBLE|未列|
|380|CUSTOMER_EXCESS_RESERVE_YOY|DOUBLE|未列|
|381|CREDIT_EXCESS_RESERVE_YOY|DOUBLE|未列|
|382|FIN_SECURITY_YOY|DOUBLE|未列|
|383|RECEIVABLES_YOY|DOUBLE|未列|
|384|REFUND_DEPOSIT_PAY_YOY|DOUBLE|未列|
|385|TRADE_SEAT_FEE_YOY|DOUBLE|未列|
|386|PLEDGE_LOAN_YOY|DOUBLE|未列|
|387|CREDIT_AGENT_SECURITY_YOY|DOUBLE|未列|
|388|TRADE_RISK_RESERVE_YOY|DOUBLE|未列|
|389|ADVANCE_PREMIUM|DOUBLE|未列|
|390|ADVANCE_RECE|DOUBLE|未列|
|391|COMPENSATE_PAYABLE|DOUBLE|未列|
|392|CREDITOR_PLAN_INVEST|DOUBLE|未列|
|393|HD_RESERVE|DOUBLE|未列|
|394|IND_ACC_ASSET|DOUBLE|未列|
|395|IND_ACC_LIAB|DOUBLE|未列|
|396|INSURED_DEPOSIT_INVEST|DOUBLE|未列|
|397|INSURED_PLEDGE_LOAN|DOUBLE|未列|
|398|LD_RESERVE|DOUBLE|未列|
|399|POLICY_BONUS_PAYABLE|DOUBLE|未列|
|400|REFUND_CAPITAL_DEPOSIT|DOUBLE|未列|
|401|REFUND_DEPOSIT_RECE|DOUBLE|未列|
|402|RHD_RESERVE_RECE|DOUBLE|未列|
|403|RLD_RESERVE_RECE|DOUBLE|未列|
|404|RUC_RESERVE_RECE|DOUBLE|未列|
|405|RUD_RESERVE_RECE|DOUBLE|未列|
|406|TIME_DEPOSIT|DOUBLE|未列|
|407|UC_RESERVE|DOUBLE|未列|
|408|UD_RESERVE|DOUBLE|未列|
|409|ADVANCE_PREMIUM_YOY|DOUBLE|未列|
|410|ADVANCE_RECE_YOY|DOUBLE|未列|
|411|COMPENSATE_PAYABLE_YOY|DOUBLE|未列|
|412|CREDITOR_PLAN_INVEST_YOY|DOUBLE|未列|
|413|HD_RESERVE_YOY|DOUBLE|未列|
|414|IND_ACC_ASSET_YOY|DOUBLE|未列|
|415|IND_ACC_LIAB_YOY|DOUBLE|未列|
|416|INSURED_DEPOSIT_INVEST_YOY|DOUBLE|未列|
|417|INSURED_PLEDGE_LOAN_YOY|DOUBLE|未列|
|418|LD_RESERVE_YOY|DOUBLE|未列|
|419|POLICY_BONUS_PAYABLE_YOY|DOUBLE|未列|
|420|REFUND_CAPITAL_DEPOSIT_YOY|DOUBLE|未列|
|421|REFUND_DEPOSIT_RECE_YOY|DOUBLE|未列|
|422|RHD_RESERVE_RECE_YOY|DOUBLE|未列|
|423|RLD_RESERVE_RECE_YOY|DOUBLE|未列|
|424|RUC_RESERVE_RECE_YOY|DOUBLE|未列|
|425|RUD_RESERVE_RECE_YOY|DOUBLE|未列|
|426|SUBROGATION_RECE|DOUBLE|未列|
|427|SUBROGATION_RECE_YOY|DOUBLE|未列|
|428|TIME_DEPOSIT_YOY|DOUBLE|未列|
|429|UC_RESERVE_YOY|DOUBLE|未列|
|430|UD_RESERVE_YOY|DOUBLE|未列|
|431|OSOOPINION_TYPE|VARCHAR|类型|

<a id="t80"></a>
## 现金流量表(统一·同花顺)

目录键：`cn_fin_statements/cashflow`；官方子目录：`cashflow`；[官网表项](https://qdc-data.com/library.html#cn_fin_statements/cashflow) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_fin_statements)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|report_date|DATE|报告期|
|3|notice_date|DATE|公告日期|
|4|SECUCODE|VARCHAR|标的代码（带交易所后缀）|
|5|SECURITY_CODE|VARCHAR|标的代码|
|6|SECURITY_NAME_ABBR|VARCHAR|标的简称|
|7|ORG_CODE|VARCHAR|代码|
|8|ORG_TYPE|VARCHAR|类型|
|9|REPORT_DATE_1|VARCHAR|日期|
|10|REPORT_TYPE|VARCHAR|类型|
|11|REPORT_DATE_NAME|VARCHAR|名称|
|12|SECURITY_TYPE_CODE|VARCHAR|代码|
|13|NOTICE_DATE_1|VARCHAR|日期|
|14|UPDATE_DATE|VARCHAR|更新日期|
|15|CURRENCY|VARCHAR|计价货币|
|16|SALES_SERVICES|DOUBLE|销售商品提供劳务收到的现金|
|17|DEPOSIT_INTERBANK_ADD|DOUBLE|未列|
|18|LOAN_PBC_ADD|DOUBLE|未列|
|19|OFI_BF_ADD|DOUBLE|未列|
|20|RECEIVE_ORIGIC_PREMIUM|DOUBLE|未列|
|21|RECEIVE_REINSURE_NET|DOUBLE|未列|
|22|INSURED_INVEST_ADD|DOUBLE|未列|
|23|DISPOSAL_TFA_ADD|DOUBLE|未列|
|24|RECEIVE_INTEREST_COMMISSION|DOUBLE|未列|
|25|BORROW_FUND_ADD|DOUBLE|未列|
|26|LOAN_ADVANCE_REDUCE|DOUBLE|未列|
|27|REPO_BUSINESS_ADD|DOUBLE|未列|
|28|RECEIVE_TAX_REFUND|DOUBLE|未列|
|29|RECEIVE_OTHER_OPERATE|DOUBLE|未列|
|30|OPERATE_INFLOW_OTHER|DOUBLE|未列|
|31|OPERATE_INFLOW_BALANCE|DOUBLE|未列|
|32|TOTAL_OPERATE_INFLOW|DOUBLE|经营活动现金流入小计|
|33|BUY_SERVICES|DOUBLE|未列|
|34|LOAN_ADVANCE_ADD|DOUBLE|未列|
|35|PBC_INTERBANK_ADD|DOUBLE|未列|
|36|PAY_ORIGIC_COMPENSATE|DOUBLE|未列|
|37|PAY_INTEREST_COMMISSION|DOUBLE|未列|
|38|PAY_POLICY_BONUS|DOUBLE|未列|
|39|PAY_STAFF_CASH|DOUBLE|支付给职工的现金|
|40|PAY_ALL_TAX|DOUBLE|支付的各项税费|
|41|PAY_OTHER_OPERATE|DOUBLE|未列|
|42|OPERATE_OUTFLOW_OTHER|DOUBLE|未列|
|43|OPERATE_OUTFLOW_BALANCE|DOUBLE|未列|
|44|TOTAL_OPERATE_OUTFLOW|DOUBLE|经营活动现金流出小计|
|45|OPERATE_NETCASH_OTHER|DOUBLE|未列|
|46|OPERATE_NETCASH_BALANCE|DOUBLE|未列|
|47|NETCASH_OPERATE|DOUBLE|经营活动产生的现金流量净额|
|48|WITHDRAW_INVEST|DOUBLE|未列|
|49|RECEIVE_INVEST_INCOME|DOUBLE|未列|
|50|DISPOSAL_LONG_ASSET|DOUBLE|未列|
|51|DISPOSAL_SUBSIDIARY_OTHER|DOUBLE|未列|
|52|REDUCE_PLEDGE_TIMEDEPOSITS|DOUBLE|时间|
|53|RECEIVE_OTHER_INVEST|DOUBLE|未列|
|54|INVEST_INFLOW_OTHER|DOUBLE|未列|
|55|INVEST_INFLOW_BALANCE|DOUBLE|未列|
|56|TOTAL_INVEST_INFLOW|DOUBLE|未列|
|57|CONSTRUCT_LONG_ASSET|DOUBLE|未列|
|58|INVEST_PAY_CASH|DOUBLE|未列|
|59|PLEDGE_LOAN_ADD|DOUBLE|未列|
|60|OBTAIN_SUBSIDIARY_OTHER|DOUBLE|未列|
|61|ADD_PLEDGE_TIMEDEPOSITS|DOUBLE|时间|
|62|PAY_OTHER_INVEST|DOUBLE|未列|
|63|INVEST_OUTFLOW_OTHER|DOUBLE|未列|
|64|INVEST_OUTFLOW_BALANCE|DOUBLE|未列|
|65|TOTAL_INVEST_OUTFLOW|DOUBLE|未列|
|66|INVEST_NETCASH_OTHER|DOUBLE|未列|
|67|INVEST_NETCASH_BALANCE|DOUBLE|未列|
|68|NETCASH_INVEST|DOUBLE|投资活动产生的现金流量净额|
|69|ACCEPT_INVEST_CASH|DOUBLE|未列|
|70|SUBSIDIARY_ACCEPT_INVEST|DOUBLE|未列|
|71|RECEIVE_LOAN_CASH|DOUBLE|未列|
|72|ISSUE_BOND|DOUBLE|未列|
|73|RECEIVE_OTHER_FINANCE|DOUBLE|未列|
|74|FINANCE_INFLOW_OTHER|DOUBLE|未列|
|75|FINANCE_INFLOW_BALANCE|DOUBLE|未列|
|76|TOTAL_FINANCE_INFLOW|DOUBLE|未列|
|77|PAY_DEBT_CASH|DOUBLE|未列|
|78|ASSIGN_DIVIDEND_PORFIT|DOUBLE|分配股利利润或偿付利息支付的现金|
|79|SUBSIDIARY_PAY_DIVIDEND|DOUBLE|未列|
|80|BUY_SUBSIDIARY_EQUITY|DOUBLE|未列|
|81|PAY_OTHER_FINANCE|DOUBLE|未列|
|82|SUBSIDIARY_REDUCE_CASH|DOUBLE|未列|
|83|FINANCE_OUTFLOW_OTHER|DOUBLE|未列|
|84|FINANCE_OUTFLOW_BALANCE|DOUBLE|未列|
|85|TOTAL_FINANCE_OUTFLOW|DOUBLE|未列|
|86|FINANCE_NETCASH_OTHER|DOUBLE|未列|
|87|FINANCE_NETCASH_BALANCE|DOUBLE|未列|
|88|NETCASH_FINANCE|DOUBLE|筹资活动产生的现金流量净额|
|89|RATE_CHANGE_EFFECT|DOUBLE|未列|
|90|CCE_ADD_OTHER|DOUBLE|未列|
|91|CCE_ADD_BALANCE|DOUBLE|未列|
|92|CCE_ADD|DOUBLE|现金及现金等价物净增加额|
|93|BEGIN_CCE|DOUBLE|期初现金及现金等价物余额|
|94|END_CCE_OTHER|DOUBLE|未列|
|95|END_CCE_BALANCE|DOUBLE|未列|
|96|END_CCE|DOUBLE|期末现金及现金等价物余额|
|97|NETPROFIT|DOUBLE|净利润|
|98|ASSET_IMPAIRMENT|DOUBLE|未列|
|99|FA_IR_DEPR|DOUBLE|未列|
|100|OILGAS_BIOLOGY_DEPR|DOUBLE|未列|
|101|IR_DEPR|DOUBLE|未列|
|102|IA_AMORTIZE|DOUBLE|未列|
|103|LPE_AMORTIZE|DOUBLE|未列|
|104|DEFER_INCOME_AMORTIZE|DOUBLE|未列|
|105|PREPAID_EXPENSE_REDUCE|DOUBLE|未列|
|106|ACCRUED_EXPENSE_ADD|DOUBLE|未列|
|107|DISPOSAL_LONGASSET_LOSS|DOUBLE|未列|
|108|FA_SCRAP_LOSS|DOUBLE|未列|
|109|FAIRVALUE_CHANGE_LOSS|DOUBLE|未列|
|110|FINANCE_EXPENSE|DOUBLE|财务费用|
|111|INVEST_LOSS|DOUBLE|未列|
|112|DEFER_TAX|DOUBLE|未列|
|113|DT_ASSET_REDUCE|DOUBLE|未列|
|114|DT_LIAB_ADD|DOUBLE|未列|
|115|PREDICT_LIAB_ADD|DOUBLE|未列|
|116|INVENTORY_REDUCE|DOUBLE|未列|
|117|OPERATE_RECE_REDUCE|DOUBLE|未列|
|118|OPERATE_PAYABLE_ADD|DOUBLE|未列|
|119|OTHER|DOUBLE|未列|
|120|OPERATE_NETCASH_OTHERNOTE|DOUBLE|未列|
|121|OPERATE_NETCASH_BALANCENOTE|DOUBLE|未列|
|122|NETCASH_OPERATENOTE|DOUBLE|未列|
|123|DEBT_TRANSFER_CAPITAL|DOUBLE|未列|
|124|CONVERT_BOND_1YEAR|DOUBLE|未列|
|125|FINLEASE_OBTAIN_FA|DOUBLE|未列|
|126|UNINVOLVE_INVESTFIN_OTHER|DOUBLE|未列|
|127|END_CASH|DOUBLE|未列|
|128|BEGIN_CASH|DOUBLE|未列|
|129|END_CASH_EQUIVALENTS|DOUBLE|未列|
|130|BEGIN_CASH_EQUIVALENTS|DOUBLE|未列|
|131|CCE_ADD_OTHERNOTE|DOUBLE|未列|
|132|CCE_ADD_BALANCENOTE|DOUBLE|未列|
|133|CCE_ADDNOTE|DOUBLE|未列|
|134|SALES_SERVICES_YOY|DOUBLE|销售商品提供劳务收到的现金（同比）|
|135|DEPOSIT_INTERBANK_ADD_YOY|DOUBLE|未列|
|136|LOAN_PBC_ADD_YOY|DOUBLE|未列|
|137|OFI_BF_ADD_YOY|DOUBLE|未列|
|138|RECEIVE_ORIGIC_PREMIUM_YOY|DOUBLE|未列|
|139|RECEIVE_REINSURE_NET_YOY|DOUBLE|未列|
|140|INSURED_INVEST_ADD_YOY|DOUBLE|未列|
|141|DISPOSAL_TFA_ADD_YOY|DOUBLE|未列|
|142|RECEIVE_INTEREST_COMMISSION_YOY|DOUBLE|未列|
|143|BORROW_FUND_ADD_YOY|DOUBLE|未列|
|144|LOAN_ADVANCE_REDUCE_YOY|DOUBLE|未列|
|145|REPO_BUSINESS_ADD_YOY|DOUBLE|未列|
|146|RECEIVE_TAX_REFUND_YOY|DOUBLE|未列|
|147|RECEIVE_OTHER_OPERATE_YOY|DOUBLE|未列|
|148|OPERATE_INFLOW_OTHER_YOY|DOUBLE|未列|
|149|OPERATE_INFLOW_BALANCE_YOY|DOUBLE|未列|
|150|TOTAL_OPERATE_INFLOW_YOY|DOUBLE|经营活动现金流入小计（同比）|
|151|BUY_SERVICES_YOY|DOUBLE|未列|
|152|LOAN_ADVANCE_ADD_YOY|DOUBLE|未列|
|153|PBC_INTERBANK_ADD_YOY|DOUBLE|未列|
|154|PAY_ORIGIC_COMPENSATE_YOY|DOUBLE|未列|
|155|PAY_INTEREST_COMMISSION_YOY|DOUBLE|未列|
|156|PAY_POLICY_BONUS_YOY|DOUBLE|未列|
|157|PAY_STAFF_CASH_YOY|DOUBLE|支付给职工的现金（同比）|
|158|PAY_ALL_TAX_YOY|DOUBLE|支付的各项税费（同比）|
|159|PAY_OTHER_OPERATE_YOY|DOUBLE|未列|
|160|OPERATE_OUTFLOW_OTHER_YOY|DOUBLE|未列|
|161|OPERATE_OUTFLOW_BALANCE_YOY|DOUBLE|未列|
|162|TOTAL_OPERATE_OUTFLOW_YOY|DOUBLE|经营活动现金流出小计（同比）|
|163|OPERATE_NETCASH_OTHER_YOY|DOUBLE|未列|
|164|OPERATE_NETCASH_BALANCE_YOY|DOUBLE|未列|
|165|NETCASH_OPERATE_YOY|DOUBLE|经营活动产生的现金流量净额（同比）|
|166|WITHDRAW_INVEST_YOY|DOUBLE|未列|
|167|RECEIVE_INVEST_INCOME_YOY|DOUBLE|未列|
|168|DISPOSAL_LONG_ASSET_YOY|DOUBLE|未列|
|169|DISPOSAL_SUBSIDIARY_OTHER_YOY|DOUBLE|未列|
|170|REDUCE_PLEDGE_TIMEDEPOSITS_YOY|DOUBLE|时间|
|171|RECEIVE_OTHER_INVEST_YOY|DOUBLE|未列|
|172|INVEST_INFLOW_OTHER_YOY|DOUBLE|未列|
|173|INVEST_INFLOW_BALANCE_YOY|DOUBLE|未列|
|174|TOTAL_INVEST_INFLOW_YOY|DOUBLE|未列|
|175|CONSTRUCT_LONG_ASSET_YOY|DOUBLE|未列|
|176|INVEST_PAY_CASH_YOY|DOUBLE|未列|
|177|PLEDGE_LOAN_ADD_YOY|DOUBLE|未列|
|178|OBTAIN_SUBSIDIARY_OTHER_YOY|DOUBLE|未列|
|179|ADD_PLEDGE_TIMEDEPOSITS_YOY|DOUBLE|时间|
|180|PAY_OTHER_INVEST_YOY|DOUBLE|未列|
|181|INVEST_OUTFLOW_OTHER_YOY|DOUBLE|未列|
|182|INVEST_OUTFLOW_BALANCE_YOY|DOUBLE|未列|
|183|TOTAL_INVEST_OUTFLOW_YOY|DOUBLE|未列|
|184|INVEST_NETCASH_OTHER_YOY|DOUBLE|未列|
|185|INVEST_NETCASH_BALANCE_YOY|DOUBLE|未列|
|186|NETCASH_INVEST_YOY|DOUBLE|投资活动产生的现金流量净额（同比）|
|187|ACCEPT_INVEST_CASH_YOY|DOUBLE|未列|
|188|SUBSIDIARY_ACCEPT_INVEST_YOY|DOUBLE|未列|
|189|RECEIVE_LOAN_CASH_YOY|DOUBLE|未列|
|190|ISSUE_BOND_YOY|DOUBLE|未列|
|191|RECEIVE_OTHER_FINANCE_YOY|DOUBLE|未列|
|192|FINANCE_INFLOW_OTHER_YOY|DOUBLE|未列|
|193|FINANCE_INFLOW_BALANCE_YOY|DOUBLE|未列|
|194|TOTAL_FINANCE_INFLOW_YOY|DOUBLE|未列|
|195|PAY_DEBT_CASH_YOY|DOUBLE|未列|
|196|ASSIGN_DIVIDEND_PORFIT_YOY|DOUBLE|分配股利利润或偿付利息支付的现金（同比）|
|197|SUBSIDIARY_PAY_DIVIDEND_YOY|DOUBLE|未列|
|198|BUY_SUBSIDIARY_EQUITY_YOY|DOUBLE|未列|
|199|PAY_OTHER_FINANCE_YOY|DOUBLE|未列|
|200|SUBSIDIARY_REDUCE_CASH_YOY|DOUBLE|未列|
|201|FINANCE_OUTFLOW_OTHER_YOY|DOUBLE|未列|
|202|FINANCE_OUTFLOW_BALANCE_YOY|DOUBLE|未列|
|203|TOTAL_FINANCE_OUTFLOW_YOY|DOUBLE|未列|
|204|FINANCE_NETCASH_OTHER_YOY|DOUBLE|未列|
|205|FINANCE_NETCASH_BALANCE_YOY|DOUBLE|未列|
|206|NETCASH_FINANCE_YOY|DOUBLE|筹资活动产生的现金流量净额（同比）|
|207|RATE_CHANGE_EFFECT_YOY|DOUBLE|未列|
|208|CCE_ADD_OTHER_YOY|DOUBLE|未列|
|209|CCE_ADD_BALANCE_YOY|DOUBLE|未列|
|210|CCE_ADD_YOY|DOUBLE|现金及现金等价物净增加额（同比）|
|211|BEGIN_CCE_YOY|DOUBLE|期初现金及现金等价物余额（同比）|
|212|END_CCE_OTHER_YOY|DOUBLE|未列|
|213|END_CCE_BALANCE_YOY|DOUBLE|未列|
|214|END_CCE_YOY|DOUBLE|期末现金及现金等价物余额（同比）|
|215|NETPROFIT_YOY|DOUBLE|净利润（同比）|
|216|ASSET_IMPAIRMENT_YOY|DOUBLE|未列|
|217|FA_IR_DEPR_YOY|DOUBLE|未列|
|218|OILGAS_BIOLOGY_DEPR_YOY|DOUBLE|未列|
|219|IR_DEPR_YOY|DOUBLE|未列|
|220|IA_AMORTIZE_YOY|DOUBLE|未列|
|221|LPE_AMORTIZE_YOY|DOUBLE|未列|
|222|DEFER_INCOME_AMORTIZE_YOY|DOUBLE|未列|
|223|PREPAID_EXPENSE_REDUCE_YOY|DOUBLE|未列|
|224|ACCRUED_EXPENSE_ADD_YOY|DOUBLE|未列|
|225|DISPOSAL_LONGASSET_LOSS_YOY|DOUBLE|未列|
|226|FA_SCRAP_LOSS_YOY|DOUBLE|未列|
|227|FAIRVALUE_CHANGE_LOSS_YOY|DOUBLE|未列|
|228|FINANCE_EXPENSE_YOY|DOUBLE|财务费用（同比）|
|229|INVEST_LOSS_YOY|DOUBLE|未列|
|230|DEFER_TAX_YOY|DOUBLE|未列|
|231|DT_ASSET_REDUCE_YOY|DOUBLE|未列|
|232|DT_LIAB_ADD_YOY|DOUBLE|未列|
|233|PREDICT_LIAB_ADD_YOY|DOUBLE|未列|
|234|INVENTORY_REDUCE_YOY|DOUBLE|未列|
|235|OPERATE_RECE_REDUCE_YOY|DOUBLE|未列|
|236|OPERATE_PAYABLE_ADD_YOY|DOUBLE|未列|
|237|OTHER_YOY|DOUBLE|未列|
|238|OPERATE_NETCASH_OTHERNOTE_YOY|DOUBLE|未列|
|239|OPERATE_NETCASH_BALANCENOTE_YOY|DOUBLE|未列|
|240|NETCASH_OPERATENOTE_YOY|DOUBLE|未列|
|241|DEBT_TRANSFER_CAPITAL_YOY|DOUBLE|未列|
|242|CONVERT_BOND_1YEAR_YOY|DOUBLE|未列|
|243|FINLEASE_OBTAIN_FA_YOY|DOUBLE|未列|
|244|UNINVOLVE_INVESTFIN_OTHER_YOY|DOUBLE|未列|
|245|END_CASH_YOY|DOUBLE|未列|
|246|BEGIN_CASH_YOY|DOUBLE|未列|
|247|END_CASH_EQUIVALENTS_YOY|DOUBLE|未列|
|248|BEGIN_CASH_EQUIVALENTS_YOY|DOUBLE|未列|
|249|CCE_ADD_OTHERNOTE_YOY|DOUBLE|未列|
|250|CCE_ADD_BALANCENOTE_YOY|DOUBLE|未列|
|251|CCE_ADDNOTE_YOY|DOUBLE|未列|
|252|OPINION_TYPE|VARCHAR|类型|
|253|OSOPINION_TYPE|VARCHAR|类型|
|254|MINORITY_INTEREST|DOUBLE|少数股东损益|
|255|MINORITY_INTEREST_YOY|DOUBLE|少数股东损益（同比）|
|256|USERIGHT_ASSET_AMORTIZE|DOUBLE|未列|
|257|USERIGHT_ASSET_AMORTIZE_YOY|DOUBLE|未列|
|258|DEPOSIT_IOFI_OTHER|DOUBLE|未列|
|259|CUSTOMER_DEPOSIT_ADD|DOUBLE|未列|
|260|IOFI_ADD|DOUBLE|未列|
|261|PBC_IOFI_REDUCE|DOUBLE|未列|
|262|DEPOSIT_PBC_REDUCE|DOUBLE|未列|
|263|DEPOSIT_IOFI_REDUCE|DOUBLE|未列|
|264|BORROW_REPO_ADD|DOUBLE|未列|
|265|SELL_REPO_ADD|DOUBLE|未列|
|266|LEND_RESALE_REDUCE|DOUBLE|未列|
|267|LEND_FUND_REDUCE|DOUBLE|未列|
|268|BUY_RESALE_REDUCE|DOUBLE|未列|
|269|NET_CD|DOUBLE|未列|
|270|TRADE_FINLIAB_ADD|DOUBLE|未列|
|271|TRADE_FINASSET_REDUCE|DOUBLE|未列|
|272|RECEIVE_INTEREST|DOUBLE|未列|
|273|RECEIVE_COMMISSION|DOUBLE|未列|
|274|DISPOSAL_MORTGAGE_ASSET|DOUBLE|未列|
|275|WITHDRAW_WRITEOFF_LOAN|DOUBLE|未列|
|276|LOAN_PBC_REDUCE|DOUBLE|未列|
|277|PBC_IOFI_ADD|DOUBLE|未列|
|278|DEPOSIT_PBC_ADD|DOUBLE|未列|
|279|DEPOSIT_IOFI_ADD|DOUBLE|未列|
|280|INTERBANK_OTHER_REDUCE|DOUBLE|未列|
|281|ISSUED_CD_REDUCE|DOUBLE|未列|
|282|LEND_RESALE_ADD|DOUBLE|未列|
|283|LEND_FUND_ADD|DOUBLE|未列|
|284|BUY_RESALE_ADD|DOUBLE|未列|
|285|BORROW_REPO_REDUCE|DOUBLE|未列|
|286|BORROW_FUND_REDUCE|DOUBLE|未列|
|287|SELL_REPO_REDUCE|DOUBLE|未列|
|288|TRADE_FINASSET_ADD|DOUBLE|未列|
|289|TRADE_FINLIAB_REDUCE|DOUBLE|未列|
|290|PAY_INTEREST|DOUBLE|未列|
|291|PAY_COMMISSION|DOUBLE|未列|
|292|BUY_FIN_LEASE|DOUBLE|未列|
|293|ACCOUNTS_RECE_ADD|DOUBLE|未列|
|294|RECEIVE_DIVIDEND_PROFIT|DOUBLE|未列|
|295|DISPOSAL_SUBSIDIARY_JOINT|DOUBLE|未列|
|296|ISSUE_SUBBOND|DOUBLE|未列|
|297|ISSUE_OTHER_BOND|DOUBLE|未列|
|298|ISSUE_CD|DOUBLE|未列|
|299|RECEIVE_ADD_EQUITY|DOUBLE|未列|
|300|PAY_BOND_INTEREST|DOUBLE|未列|
|301|ISSUE_SHARES_EXPENSE|DOUBLE|股本|
|302|PROVISION_INVEST_IMPAIRMENT|DOUBLE|未列|
|303|TRANSFER_INVEST_IMPAIRMENT|DOUBLE|未列|
|304|PROVISION_LOAN_IMPAIRMENT|DOUBLE|未列|
|305|OTHER_ASSET_IMPAIRMENT|DOUBLE|未列|
|306|PROVISION_PREDICT_LIAB|DOUBLE|未列|
|307|FIXED_ASSET_DEPR|DOUBLE|未列|
|308|IA_LPE_AMORTIZE|DOUBLE|未列|
|309|LONGASSET_AMORTIZE|DOUBLE|未列|
|310|RECEIVE_WRITEOFF|DOUBLE|未列|
|311|EXCHANGE_LOSS|DOUBLE|未列|
|312|BOND_INTEREST_EXPENSE|DOUBLE|未列|
|313|LOAN_REDUCE|DOUBLE|未列|
|314|DEPOSIT_ADD|DOUBLE|未列|
|315|LEND_ADD|DOUBLE|未列|
|316|FINASSET_REDUCE|DOUBLE|未列|
|317|FINLIAB_ADD|DOUBLE|未列|
|318|FBOPERATE_NETCASH_OTHER|DOUBLE|未列|
|319|FBOPERATE_NETCASH_BALANCE|DOUBLE|未列|
|320|FBNETCASH_OPERATE|DOUBLE|未列|
|321|FBCCE_ADD_OTHER|DOUBLE|未列|
|322|FBCCE_ADD_BALANCE|DOUBLE|未列|
|323|FBCCE_ADD|DOUBLE|未列|
|324|CREDIT_IMPAIRMENT_INCOME|DOUBLE|信用减值损失（按收益列示）|
|325|DEPOSIT_IOFI_OTHER_YOY|DOUBLE|未列|
|326|CUSTOMER_DEPOSIT_ADD_YOY|DOUBLE|未列|
|327|IOFI_ADD_YOY|DOUBLE|未列|
|328|PBC_IOFI_REDUCE_YOY|DOUBLE|未列|
|329|DEPOSIT_PBC_REDUCE_YOY|DOUBLE|未列|
|330|DEPOSIT_IOFI_REDUCE_YOY|DOUBLE|未列|
|331|BORROW_REPO_ADD_YOY|DOUBLE|未列|
|332|SELL_REPO_ADD_YOY|DOUBLE|未列|
|333|LEND_RESALE_REDUCE_YOY|DOUBLE|未列|
|334|LEND_FUND_REDUCE_YOY|DOUBLE|未列|
|335|BUY_RESALE_REDUCE_YOY|DOUBLE|未列|
|336|NET_CD_YOY|DOUBLE|未列|
|337|TRADE_FINLIAB_ADD_YOY|DOUBLE|未列|
|338|TRADE_FINASSET_REDUCE_YOY|DOUBLE|未列|
|339|RECEIVE_INTEREST_YOY|DOUBLE|未列|
|340|RECEIVE_COMMISSION_YOY|DOUBLE|未列|
|341|DISPOSAL_MORTGAGE_ASSET_YOY|DOUBLE|未列|
|342|WITHDRAW_WRITEOFF_LOAN_YOY|DOUBLE|未列|
|343|LOAN_PBC_REDUCE_YOY|DOUBLE|未列|
|344|PBC_IOFI_ADD_YOY|DOUBLE|未列|
|345|DEPOSIT_PBC_ADD_YOY|DOUBLE|未列|
|346|DEPOSIT_IOFI_ADD_YOY|DOUBLE|未列|
|347|INTERBANK_OTHER_REDUCE_YOY|DOUBLE|未列|
|348|ISSUED_CD_REDUCE_YOY|DOUBLE|未列|
|349|LEND_RESALE_ADD_YOY|DOUBLE|未列|
|350|LEND_FUND_ADD_YOY|DOUBLE|未列|
|351|BUY_RESALE_ADD_YOY|DOUBLE|未列|
|352|BORROW_REPO_REDUCE_YOY|DOUBLE|未列|
|353|BORROW_FUND_REDUCE_YOY|DOUBLE|未列|
|354|SELL_REPO_REDUCE_YOY|DOUBLE|未列|
|355|TRADE_FINASSET_ADD_YOY|DOUBLE|未列|
|356|TRADE_FINLIAB_REDUCE_YOY|DOUBLE|未列|
|357|PAY_INTEREST_YOY|DOUBLE|未列|
|358|PAY_COMMISSION_YOY|DOUBLE|未列|
|359|BUY_FIN_LEASE_YOY|DOUBLE|未列|
|360|ACCOUNTS_RECE_ADD_YOY|DOUBLE|未列|
|361|RECEIVE_DIVIDEND_PROFIT_YOY|DOUBLE|未列|
|362|DISPOSAL_SUBSIDIARY_JOINT_YOY|DOUBLE|未列|
|363|ISSUE_SUBBOND_YOY|DOUBLE|未列|
|364|ISSUE_OTHER_BOND_YOY|DOUBLE|未列|
|365|ISSUE_CD_YOY|DOUBLE|未列|
|366|RECEIVE_ADD_EQUITY_YOY|DOUBLE|未列|
|367|PAY_BOND_INTEREST_YOY|DOUBLE|未列|
|368|ISSUE_SHARES_EXPENSE_YOY|DOUBLE|股本|
|369|PROVISION_INVEST_IMPAIRMENT_YOY|DOUBLE|未列|
|370|TRANSFER_INVEST_IMPAIRMENT_YOY|DOUBLE|未列|
|371|PROVISION_LOAN_IMPAIRMENT_YOY|DOUBLE|未列|
|372|OTHER_ASSET_IMPAIRMENT_YOY|DOUBLE|未列|
|373|PROVISION_PREDICT_LIAB_YOY|DOUBLE|未列|
|374|FIXED_ASSET_DEPR_YOY|DOUBLE|未列|
|375|IA_LPE_AMORTIZE_YOY|DOUBLE|未列|
|376|LONGASSET_AMORTIZE_YOY|DOUBLE|未列|
|377|RECEIVE_WRITEOFF_YOY|DOUBLE|未列|
|378|EXCHANGE_LOSS_YOY|DOUBLE|未列|
|379|BOND_INTEREST_EXPENSE_YOY|DOUBLE|未列|
|380|LOAN_REDUCE_YOY|DOUBLE|未列|
|381|DEPOSIT_ADD_YOY|DOUBLE|未列|
|382|LEND_ADD_YOY|DOUBLE|未列|
|383|FINASSET_REDUCE_YOY|DOUBLE|未列|
|384|FINLIAB_ADD_YOY|DOUBLE|未列|
|385|FBOPERATE_NETCASH_OTHER_YOY|DOUBLE|未列|
|386|FBOPERATE_NETCASH_BALANCE_YOY|DOUBLE|未列|
|387|FBNETCASH_OPERATE_YOY|DOUBLE|未列|
|388|FBCCE_ADD_OTHER_YOY|DOUBLE|未列|
|389|FBCCE_ADD_BALANCE_YOY|DOUBLE|未列|
|390|FBCCE_ADD_YOY|DOUBLE|未列|
|391|CREDIT_IMPAIRMENT_INCOME_YOY|DOUBLE|信用减值损失（按收益列示）（同比）|
|392|OTHERFINTOOL_ADD|DOUBLE|未列|
|393|UNDERWRITE_SECURITY|DOUBLE|未列|
|394|RECEIVE_AGENT_TRADE|DOUBLE|未列|
|395|RECEIVE_BUY_RESALE|DOUBLE|未列|
|396|RECEIVE_AGENT_UNDERWRITE|DOUBLE|未列|
|397|TRADE_SETTLE_ADD|DOUBLE|未列|
|398|DIRECT_INVEST_ADD|DOUBLE|未列|
|399|PAY_BUY_RESALE|DOUBLE|未列|
|400|DISPOSAL_TFA_REDUCE|DOUBLE|未列|
|401|OTHERFINTOOL_REDUCE|DOUBLE|未列|
|402|TRADE_SETTLE_REDUCE|DOUBLE|未列|
|403|DIRECT_INVEST_REDUCE|DOUBLE|未列|
|404|REPO_BUSINESS_REDUCE|DOUBLE|未列|
|405|PAY_AGENT_TRADE|DOUBLE|未列|
|406|DISPOSAL_AFA_ADD|DOUBLE|未列|
|407|DISPOSAL_AFA_REDUCE|DOUBLE|未列|
|408|AFA_REDUCE|DOUBLE|未列|
|409|OTHERFINTOOL_ADD_YOY|DOUBLE|未列|
|410|UNDERWRITE_SECURITY_YOY|DOUBLE|未列|
|411|RECEIVE_AGENT_TRADE_YOY|DOUBLE|未列|
|412|RECEIVE_BUY_RESALE_YOY|DOUBLE|未列|
|413|RECEIVE_AGENT_UNDERWRITE_YOY|DOUBLE|未列|
|414|TRADE_SETTLE_ADD_YOY|DOUBLE|未列|
|415|DIRECT_INVEST_ADD_YOY|DOUBLE|未列|
|416|PAY_BUY_RESALE_YOY|DOUBLE|未列|
|417|DISPOSAL_TFA_REDUCE_YOY|DOUBLE|未列|
|418|OTHERFINTOOL_REDUCE_YOY|DOUBLE|未列|
|419|TRADE_SETTLE_REDUCE_YOY|DOUBLE|未列|
|420|DIRECT_INVEST_REDUCE_YOY|DOUBLE|未列|
|421|REPO_BUSINESS_REDUCE_YOY|DOUBLE|未列|
|422|PAY_AGENT_TRADE_YOY|DOUBLE|未列|
|423|DISPOSAL_AFA_ADD_YOY|DOUBLE|未列|
|424|DISPOSAL_AFA_REDUCE_YOY|DOUBLE|未列|
|425|AFA_REDUCE_YOY|DOUBLE|未列|
|426|RECEIVE_TRADE_FINASSET|DOUBLE|未列|
|427|BANKSECURITY_LEND_ADD|DOUBLE|未列|
|428|PBC_INTERBANK_REDUCE|DOUBLE|未列|
|429|BANKSECURITY_REPO_ADD|DOUBLE|未列|
|430|BANKSECURITY_RESALE_REDUCE|DOUBLE|未列|
|431|PAY_REINSURE|DOUBLE|未列|
|432|BANKSECURITY_LEND_REDUCE|DOUBLE|未列|
|433|BANKSECURITY_RESALE_ADD|DOUBLE|未列|
|434|BANKSECURITY_REPO_REDUCE|DOUBLE|未列|
|435|INSURED_INVEST_REDUCE|DOUBLE|未列|
|436|PAY_TRADE_FINASSET|DOUBLE|未列|
|437|INSURED_PLA|DOUBLE|未列|
|438|PURCHASE_SUBSIDIARY_OTHER|DOUBLE|未列|
|439|DISPOSAL_SUBSIDIARY_OUTFLOW|DOUBLE|未列|
|440|RECEIVE_SELL_REPO|DOUBLE|未列|
|441|PAY_SELL_REPO|DOUBLE|未列|
|442|EXTRACT_INSURANCE_RESERVE|DOUBLE|未列|
|443|EXTRACT_UNEXPIRE_RESERVE|DOUBLE|未列|
|444|FB_OPERATE_NETCASH_OTHER|DOUBLE|未列|
|445|FB_OPERATE_NETCASH_BALANCE|DOUBLE|未列|
|446|FB_NETCASH_OPERATE|DOUBLE|未列|
|447|FB_CCE_ADD_OTHER|DOUBLE|未列|
|448|FB_CCE_ADD_BALANCE|DOUBLE|未列|
|449|FB_CCE_ADD|DOUBLE|未列|
|450|RECEIVE_TRADE_FINASSET_YOY|DOUBLE|未列|
|451|BANKSECURITY_LEND_ADD_YOY|DOUBLE|未列|
|452|PBC_INTERBANK_REDUCE_YOY|DOUBLE|未列|
|453|BANKSECURITY_REPO_ADD_YOY|DOUBLE|未列|
|454|BANKSECURITY_RESALE_REDUCE_YOY|DOUBLE|未列|
|455|PAY_REINSURE_YOY|DOUBLE|未列|
|456|BANKSECURITY_LEND_REDUCE_YOY|DOUBLE|未列|
|457|BANKSECURITY_RESALE_ADD_YOY|DOUBLE|未列|
|458|BANKSECURITY_REPO_REDUCE_YOY|DOUBLE|未列|
|459|INSURED_INVEST_REDUCE_YOY|DOUBLE|未列|
|460|PAY_TRADE_FINASSET_YOY|DOUBLE|未列|
|461|INSURED_PLA_YOY|DOUBLE|未列|
|462|PURCHASE_SUBSIDIARY_OTHER_YOY|DOUBLE|未列|
|463|DISPOSAL_SUBSIDIARY_OUTFLOW_YOY|DOUBLE|未列|
|464|RECEIVE_SELL_REPO_YOY|DOUBLE|未列|
|465|PAY_SELL_REPO_YOY|DOUBLE|未列|
|466|EXTRACT_INSURANCE_RESERVE_YOY|DOUBLE|未列|
|467|EXTRACT_UNEXPIRE_RESERVE_YOY|DOUBLE|未列|
|468|FB_OPERATE_NETCASH_OTHER_YOY|DOUBLE|未列|
|469|FB_OPERATE_NETCASH_BALANCE_YOY|DOUBLE|未列|
|470|FB_NETCASH_OPERATE_YOY|DOUBLE|未列|
|471|FB_CCE_ADD_OTHER_YOY|DOUBLE|未列|
|472|FB_CCE_ADD_BALANCE_YOY|DOUBLE|未列|
|473|FB_CCE_ADD_YOY|DOUBLE|未列|

<a id="t81"></a>
## 利润表(单季/调整·统一)

目录键：`cn_fin_statements/income_rev`；官方子目录：`income_rev`；[官网表项](https://qdc-data.com/library.html#cn_fin_statements/income_rev) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_fin_statements)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|report_date|DATE|报告期|
|3|notice_date|DATE|公告日期|
|4|SECUCODE|VARCHAR|标的代码（带交易所后缀）|
|5|SECURITY_CODE|VARCHAR|标的代码|
|6|SECURITY_NAME_ABBR|VARCHAR|标的简称|
|7|ORG_CODE|VARCHAR|代码|
|8|ORG_TYPE|VARCHAR|类型|
|9|REPORT_DATE_1|VARCHAR|日期|
|10|REPORT_TYPE|VARCHAR|类型|
|11|REPORT_DATE_NAME|VARCHAR|名称|
|12|SECURITY_TYPE_CODE|VARCHAR|代码|
|13|NOTICE_DATE_1|VARCHAR|日期|
|14|UPDATE_DATE|VARCHAR|更新日期|
|15|CURRENCY|VARCHAR|计价货币|
|16|TOTAL_OPERATE_INCOME|DOUBLE|营业总收入|
|17|TOTAL_OPERATE_INCOME_YOY|DOUBLE|营业总收入（同比）|
|18|OPERATE_INCOME|DOUBLE|营业收入|
|19|OPERATE_INCOME_YOY|DOUBLE|营业收入（同比）|
|20|INTEREST_INCOME|DOUBLE|利息收入|
|21|INTEREST_INCOME_YOY|DOUBLE|利息收入（同比）|
|22|EARNED_PREMIUM|DOUBLE|已赚保费|
|23|EARNED_PREMIUM_YOY|DOUBLE|已赚保费（同比）|
|24|FEE_COMMISSION_INCOME|DOUBLE|手续费及佣金收入|
|25|FEE_COMMISSION_INCOME_YOY|DOUBLE|手续费及佣金收入（同比）|
|26|OTHER_BUSINESS_INCOME|DOUBLE|其他业务收入|
|27|OTHER_BUSINESS_INCOME_YOY|DOUBLE|其他业务收入（同比）|
|28|TOI_OTHER|DOUBLE|营业总收入其他项|
|29|TOI_OTHER_YOY|DOUBLE|营业总收入其他项（同比）|
|30|TOTAL_OPERATE_COST|DOUBLE|营业总成本|
|31|TOTAL_OPERATE_COST_YOY|DOUBLE|营业总成本（同比）|
|32|OPERATE_COST|DOUBLE|营业成本|
|33|OPERATE_COST_YOY|DOUBLE|营业成本（同比）|
|34|INTEREST_EXPENSE|DOUBLE|利息支出|
|35|INTEREST_EXPENSE_YOY|DOUBLE|利息支出（同比）|
|36|FEE_COMMISSION_EXPENSE|DOUBLE|手续费及佣金支出|
|37|FEE_COMMISSION_EXPENSE_YOY|DOUBLE|手续费及佣金支出（同比）|
|38|RESEARCH_EXPENSE|DOUBLE|研发费用|
|39|RESEARCH_EXPENSE_YOY|DOUBLE|研发费用（同比）|
|40|SURRENDER_VALUE|DOUBLE|退保金|
|41|SURRENDER_VALUE_YOY|DOUBLE|退保金（同比）|
|42|NET_COMPENSATE_EXPENSE|DOUBLE|赔付支出净额|
|43|NET_COMPENSATE_EXPENSE_YOY|DOUBLE|赔付支出净额（同比）|
|44|NET_CONTRACT_RESERVE|DOUBLE|提取保险责任准备金净额|
|45|NET_CONTRACT_RESERVE_YOY|DOUBLE|提取保险责任准备金净额（同比）|
|46|POLICY_BONUS_EXPENSE|DOUBLE|保单红利支出|
|47|POLICY_BONUS_EXPENSE_YOY|DOUBLE|保单红利支出（同比）|
|48|REINSURE_EXPENSE|DOUBLE|分保费用|
|49|REINSURE_EXPENSE_YOY|DOUBLE|分保费用（同比）|
|50|OTHER_BUSINESS_COST|DOUBLE|其他业务成本|
|51|OTHER_BUSINESS_COST_YOY|DOUBLE|其他业务成本（同比）|
|52|OPERATE_TAX_ADD|DOUBLE|税金及附加|
|53|OPERATE_TAX_ADD_YOY|DOUBLE|税金及附加（同比）|
|54|SALE_EXPENSE|DOUBLE|销售费用|
|55|SALE_EXPENSE_YOY|DOUBLE|销售费用（同比）|
|56|MANAGE_EXPENSE|DOUBLE|管理费用|
|57|MANAGE_EXPENSE_YOY|DOUBLE|管理费用（同比）|
|58|ME_RESEARCH_EXPENSE|DOUBLE|管理费用中的研发费用|
|59|ME_RESEARCH_EXPENSE_YOY|DOUBLE|管理费用中的研发费用（同比）|
|60|FINANCE_EXPENSE|DOUBLE|财务费用|
|61|FINANCE_EXPENSE_YOY|DOUBLE|财务费用（同比）|
|62|FE_INTEREST_EXPENSE|DOUBLE|财务费用中的利息费用|
|63|FE_INTEREST_EXPENSE_YOY|DOUBLE|财务费用中的利息费用（同比）|
|64|FE_INTEREST_INCOME|DOUBLE|财务费用中的利息收入|
|65|FE_INTEREST_INCOME_YOY|DOUBLE|财务费用中的利息收入（同比）|
|66|ASSET_IMPAIRMENT_LOSS|DOUBLE|资产减值损失|
|67|ASSET_IMPAIRMENT_LOSS_YOY|DOUBLE|资产减值损失（同比）|
|68|CREDIT_IMPAIRMENT_LOSS|DOUBLE|信用减值损失|
|69|CREDIT_IMPAIRMENT_LOSS_YOY|DOUBLE|信用减值损失（同比）|
|70|TOC_OTHER|DOUBLE|营业总成本其他项|
|71|TOC_OTHER_YOY|DOUBLE|营业总成本其他项（同比）|
|72|FAIRVALUE_CHANGE_INCOME|DOUBLE|公允价值变动收益|
|73|FAIRVALUE_CHANGE_INCOME_YOY|DOUBLE|公允价值变动收益（同比）|
|74|INVEST_INCOME|DOUBLE|投资收益|
|75|INVEST_INCOME_YOY|DOUBLE|投资收益（同比）|
|76|INVEST_JOINT_INCOME|DOUBLE|对联营合营企业的投资收益|
|77|INVEST_JOINT_INCOME_YOY|DOUBLE|对联营合营企业的投资收益（同比）|
|78|NET_EXPOSURE_INCOME|DOUBLE|净敞口套期收益|
|79|NET_EXPOSURE_INCOME_YOY|DOUBLE|净敞口套期收益（同比）|
|80|EXCHANGE_INCOME|DOUBLE|汇兑收益|
|81|EXCHANGE_INCOME_YOY|DOUBLE|汇兑收益（同比）|
|82|ASSET_DISPOSAL_INCOME|DOUBLE|资产处置收益|
|83|ASSET_DISPOSAL_INCOME_YOY|DOUBLE|资产处置收益（同比）|
|84|ASSET_IMPAIRMENT_INCOME|DOUBLE|资产减值损失（按收益列示）|
|85|ASSET_IMPAIRMENT_INCOME_YOY|DOUBLE|资产减值损失（按收益列示）（同比）|
|86|CREDIT_IMPAIRMENT_INCOME|DOUBLE|信用减值损失（按收益列示）|
|87|CREDIT_IMPAIRMENT_INCOME_YOY|DOUBLE|信用减值损失（按收益列示）（同比）|
|88|OTHER_INCOME|DOUBLE|其他收益|
|89|OTHER_INCOME_YOY|DOUBLE|其他收益（同比）|
|90|OPERATE_PROFIT_OTHER|DOUBLE|未列|
|91|OPERATE_PROFIT_OTHER_YOY|DOUBLE|未列|
|92|OPERATE_PROFIT_BALANCE|DOUBLE|未列|
|93|OPERATE_PROFIT_BALANCE_YOY|DOUBLE|未列|
|94|OPERATE_PROFIT|DOUBLE|营业利润|
|95|OPERATE_PROFIT_YOY|DOUBLE|营业利润（同比）|
|96|NONBUSINESS_INCOME|DOUBLE|营业外收入|
|97|NONBUSINESS_INCOME_YOY|DOUBLE|营业外收入（同比）|
|98|NONCURRENT_DISPOSAL_INCOME|DOUBLE|未列|
|99|NONCURRENT_DISPOSAL_INCOME_YOY|DOUBLE|未列|
|100|NONBUSINESS_EXPENSE|DOUBLE|营业外支出|
|101|NONBUSINESS_EXPENSE_YOY|DOUBLE|营业外支出（同比）|
|102|NONCURRENT_DISPOSAL_LOSS|DOUBLE|未列|
|103|NONCURRENT_DISPOSAL_LOSS_YOY|DOUBLE|未列|
|104|EFFECT_TP_OTHER|DOUBLE|未列|
|105|EFFECT_TP_OTHER_YOY|DOUBLE|未列|
|106|TOTAL_PROFIT_BALANCE|DOUBLE|未列|
|107|TOTAL_PROFIT_BALANCE_YOY|DOUBLE|未列|
|108|TOTAL_PROFIT|DOUBLE|利润总额|
|109|TOTAL_PROFIT_YOY|DOUBLE|利润总额（同比）|
|110|INCOME_TAX|DOUBLE|所得税费用|
|111|INCOME_TAX_YOY|DOUBLE|所得税费用（同比）|
|112|EFFECT_NETPROFIT_OTHER|DOUBLE|未列|
|113|EFFECT_NETPROFIT_OTHER_YOY|DOUBLE|未列|
|114|EFFECT_NETPROFIT_BALANCE|DOUBLE|未列|
|115|EFFECT_NETPROFIT_BALANCE_YOY|DOUBLE|未列|
|116|UNCONFIRM_INVEST_LOSS|DOUBLE|未列|
|117|UNCONFIRM_INVEST_LOSS_YOY|DOUBLE|未列|
|118|NETPROFIT|DOUBLE|净利润|
|119|NETPROFIT_YOY|DOUBLE|净利润（同比）|
|120|PRECOMBINE_PROFIT|DOUBLE|被合并方合并前净利润|
|121|PRECOMBINE_PROFIT_YOY|DOUBLE|被合并方合并前净利润（同比）|
|122|CONTINUED_NETPROFIT|DOUBLE|持续经营净利润|
|123|CONTINUED_NETPROFIT_YOY|DOUBLE|持续经营净利润（同比）|
|124|DISCONTINUED_NETPROFIT|DOUBLE|终止经营净利润|
|125|DISCONTINUED_NETPROFIT_YOY|DOUBLE|终止经营净利润（同比）|
|126|PARENT_NETPROFIT|DOUBLE|归母净利润|
|127|PARENT_NETPROFIT_YOY|DOUBLE|归母净利润（同比）|
|128|MINORITY_INTEREST|DOUBLE|少数股东损益|
|129|MINORITY_INTEREST_YOY|DOUBLE|少数股东损益（同比）|
|130|DEDUCT_PARENT_NETPROFIT|DOUBLE|扣非归母净利润|
|131|DEDUCT_PARENT_NETPROFIT_YOY|DOUBLE|扣非归母净利润（同比）|
|132|NETPROFIT_OTHER|DOUBLE|未列|
|133|NETPROFIT_OTHER_YOY|DOUBLE|未列|
|134|NETPROFIT_BALANCE|DOUBLE|未列|
|135|NETPROFIT_BALANCE_YOY|DOUBLE|未列|
|136|BASIC_EPS|DOUBLE|基本每股收益|
|137|BASIC_EPS_YOY|DOUBLE|基本每股收益（同比）|
|138|DILUTED_EPS|DOUBLE|稀释每股收益|
|139|DILUTED_EPS_YOY|DOUBLE|稀释每股收益（同比）|
|140|OTHER_COMPRE_INCOME|DOUBLE|其他综合收益|
|141|OTHER_COMPRE_INCOME_YOY|DOUBLE|其他综合收益（同比）|
|142|PARENT_OCI|DOUBLE|归属母公司其他综合收益|
|143|PARENT_OCI_YOY|DOUBLE|归属母公司其他综合收益（同比）|
|144|MINORITY_OCI|DOUBLE|少数股东其他综合收益|
|145|MINORITY_OCI_YOY|DOUBLE|少数股东其他综合收益（同比）|
|146|PARENT_OCI_OTHER|DOUBLE|未列|
|147|PARENT_OCI_OTHER_YOY|DOUBLE|未列|
|148|PARENT_OCI_BALANCE|DOUBLE|未列|
|149|PARENT_OCI_BALANCE_YOY|DOUBLE|未列|
|150|UNABLE_OCI|DOUBLE|未列|
|151|UNABLE_OCI_YOY|DOUBLE|未列|
|152|CREDITRISK_FAIRVALUE_CHANGE|DOUBLE|未列|
|153|CREDITRISK_FAIRVALUE_CHANGE_YOY|DOUBLE|未列|
|154|OTHERRIGHT_FAIRVALUE_CHANGE|DOUBLE|未列|
|155|OTHERRIGHT_FAIRVALUE_CHANGE_YOY|DOUBLE|未列|
|156|SETUP_PROFIT_CHANGE|DOUBLE|未列|
|157|SETUP_PROFIT_CHANGE_YOY|DOUBLE|未列|
|158|RIGHTLAW_UNABLE_OCI|DOUBLE|未列|
|159|RIGHTLAW_UNABLE_OCI_YOY|DOUBLE|未列|
|160|UNABLE_OCI_OTHER|DOUBLE|未列|
|161|UNABLE_OCI_OTHER_YOY|DOUBLE|未列|
|162|UNABLE_OCI_BALANCE|DOUBLE|未列|
|163|UNABLE_OCI_BALANCE_YOY|DOUBLE|未列|
|164|ABLE_OCI|DOUBLE|未列|
|165|ABLE_OCI_YOY|DOUBLE|未列|
|166|RIGHTLAW_ABLE_OCI|DOUBLE|未列|
|167|RIGHTLAW_ABLE_OCI_YOY|DOUBLE|未列|
|168|AFA_FAIRVALUE_CHANGE|DOUBLE|未列|
|169|AFA_FAIRVALUE_CHANGE_YOY|DOUBLE|未列|
|170|HMI_AFA|DOUBLE|未列|
|171|HMI_AFA_YOY|DOUBLE|未列|
|172|CASHFLOW_HEDGE_VALID|DOUBLE|未列|
|173|CASHFLOW_HEDGE_VALID_YOY|DOUBLE|未列|
|174|CREDITOR_FAIRVALUE_CHANGE|DOUBLE|未列|
|175|CREDITOR_FAIRVALUE_CHANGE_YOY|DOUBLE|未列|
|176|CREDITOR_IMPAIRMENT_RESERVE|DOUBLE|未列|
|177|CREDITOR_IMPAIRMENT_RESERVE_YOY|DOUBLE|未列|
|178|FINANCE_OCI_AMT|DOUBLE|未列|
|179|FINANCE_OCI_AMT_YOY|DOUBLE|未列|
|180|CONVERT_DIFF|DOUBLE|未列|
|181|CONVERT_DIFF_YOY|DOUBLE|未列|
|182|ABLE_OCI_OTHER|DOUBLE|未列|
|183|ABLE_OCI_OTHER_YOY|DOUBLE|未列|
|184|ABLE_OCI_BALANCE|DOUBLE|未列|
|185|ABLE_OCI_BALANCE_YOY|DOUBLE|未列|
|186|OCI_OTHER|DOUBLE|未列|
|187|OCI_OTHER_YOY|DOUBLE|未列|
|188|OCI_BALANCE|DOUBLE|未列|
|189|OCI_BALANCE_YOY|DOUBLE|未列|
|190|TOTAL_COMPRE_INCOME|DOUBLE|综合收益总额|
|191|TOTAL_COMPRE_INCOME_YOY|DOUBLE|综合收益总额（同比）|
|192|PARENT_TCI|DOUBLE|归属母公司综合收益|
|193|PARENT_TCI_YOY|DOUBLE|归属母公司综合收益（同比）|
|194|MINORITY_TCI|DOUBLE|少数股东综合收益|
|195|MINORITY_TCI_YOY|DOUBLE|少数股东综合收益（同比）|
|196|PRECOMBINE_TCI|DOUBLE|未列|
|197|PRECOMBINE_TCI_YOY|DOUBLE|未列|
|198|EFFECT_TCI_BALANCE|DOUBLE|未列|
|199|EFFECT_TCI_BALANCE_YOY|DOUBLE|未列|
|200|TCI_OTHER|DOUBLE|未列|
|201|TCI_OTHER_YOY|DOUBLE|未列|
|202|TCI_BALANCE|DOUBLE|未列|
|203|TCI_BALANCE_YOY|DOUBLE|未列|
|204|ACF_END_INCOME|DOUBLE|未列|
|205|ACF_END_INCOME_YOY|DOUBLE|未列|
|206|OPINION_TYPE|VARCHAR|类型|
|207|INTEREST_NI|DOUBLE|未列|
|208|INTEREST_NI_YOY|DOUBLE|未列|
|209|FEE_COMMISSION_NI|DOUBLE|未列|
|210|FEE_COMMISSION_NI_YOY|DOUBLE|未列|
|211|OPERATE_INCOME_OTHER|DOUBLE|未列|
|212|OPERATE_INCOME_OTHER_YOY|DOUBLE|未列|
|213|OPERATE_INCOME_BALANCE|DOUBLE|未列|
|214|OPERATE_INCOME_BALANCE_YOY|DOUBLE|未列|
|215|OPERATE_EXPENSE|DOUBLE|未列|
|216|OPERATE_EXPENSE_YOY|DOUBLE|未列|
|217|BUSINESS_MANAGE_EXPENSE|DOUBLE|未列|
|218|BUSINESS_MANAGE_EXPENSE_YOY|DOUBLE|未列|
|219|OPERATE_EXPENSE_OTHER|DOUBLE|未列|
|220|OPERATE_EXPENSE_OTHER_YOY|DOUBLE|未列|
|221|OPERATE_EXPENSE_BALANCE|DOUBLE|未列|
|222|OPERATE_EXPENSE_BALANCE_YOY|DOUBLE|未列|
|223|OSOPINION_TYPE|VARCHAR|类型|
|224|AGENT_SECURITY_NI|DOUBLE|未列|
|225|SECURITY_UNDERWRITE_NI|DOUBLE|未列|
|226|ASSET_MANAGE_NI|DOUBLE|未列|
|227|FINANCE_ADVISER_NI|DOUBLE|未列|
|228|RECOMMEND_NI|DOUBLE|未列|
|229|FUND_MANAGE_NI|DOUBLE|未列|
|230|FUND_SALE_NI|DOUBLE|未列|
|231|BROKER_NI|DOUBLE|未列|
|232|COMMISSION_NI_OTHER|DOUBLE|未列|
|233|ASSETMANAGE_FEE_NI|DOUBLE|未列|
|234|BROKER_FEE_NI|DOUBLE|未列|
|235|INVESTBANK_FEE_NI|DOUBLE|未列|
|236|AGENT_SECURITY_NI_YOY|DOUBLE|未列|
|237|SECURITY_UNDERWRITE_NI_YOY|DOUBLE|未列|
|238|ASSET_MANAGE_NI_YOY|DOUBLE|未列|
|239|FINANCE_ADVISER_NI_YOY|DOUBLE|未列|
|240|RECOMMEND_NI_YOY|DOUBLE|未列|
|241|FUND_MANAGE_NI_YOY|DOUBLE|未列|
|242|FUND_SALE_NI_YOY|DOUBLE|未列|
|243|BROKER_NI_YOY|DOUBLE|未列|
|244|COMMISSION_NI_OTHER_YOY|DOUBLE|未列|
|245|ASSETMANAGE_FEE_NI_YOY|DOUBLE|未列|
|246|BROKER_FEE_NI_YOY|DOUBLE|未列|
|247|INVESTBANK_FEE_NI_YOY|DOUBLE|未列|
|248|INSURANCE_INCOME|DOUBLE|未列|
|249|REINSURE_INCOME|DOUBLE|未列|
|250|REINSURE_PREMIUM|DOUBLE|未列|
|251|EXTRACT_UNEXPIRE_RESERVE|DOUBLE|未列|
|252|EARNED_PREMIUM_BALANCE|DOUBLE|未列|
|253|BANK_INTEREST_NI|DOUBLE|未列|
|254|BANK_INTEREST_INCOME|DOUBLE|未列|
|255|BANK_INTEREST_EXPENSE|DOUBLE|未列|
|256|UNINSURANCE_CNI|DOUBLE|未列|
|257|UNINSURANCE_CI|DOUBLE|未列|
|258|UNINSURANCE_CE|DOUBLE|未列|
|259|FAIRVALUE_CHANGE|DOUBLE|未列|
|260|COMPENSATE_EXPENSE|DOUBLE|未列|
|261|AMORTIZE_COMPENSATE_EXPENSE|DOUBLE|未列|
|262|EXTRACT_INSURANCE_RESERVE|DOUBLE|未列|
|263|AMORTIZE_INSURANCE_RESERVE|DOUBLE|未列|
|264|AMORTIZE_REINSURE_EXPENSE|DOUBLE|未列|
|265|INSURANCE_INCOME_YOY|DOUBLE|未列|
|266|REINSURE_INCOME_YOY|DOUBLE|未列|
|267|REINSURE_PREMIUM_YOY|DOUBLE|未列|
|268|EXTRACT_UNEXPIRE_RESERVE_YOY|DOUBLE|未列|
|269|EARNED_PREMIUM_BALANCE_YOY|DOUBLE|未列|
|270|BANK_INTEREST_NI_YOY|DOUBLE|未列|
|271|BANK_INTEREST_INCOME_YOY|DOUBLE|未列|
|272|BANK_INTEREST_EXPENSE_YOY|DOUBLE|未列|
|273|UNINSURANCE_CNI_YOY|DOUBLE|未列|
|274|UNINSURANCE_CI_YOY|DOUBLE|未列|
|275|UNINSURANCE_CE_YOY|DOUBLE|未列|
|276|FAIRVALUE_CHANGE_YOY|DOUBLE|未列|
|277|COMPENSATE_EXPENSE_YOY|DOUBLE|未列|
|278|AMORTIZE_COMPENSATE_EXPENSE_YOY|DOUBLE|未列|
|279|EXTRACT_INSURANCE_RESERVE_YOY|DOUBLE|未列|
|280|AMORTIZE_INSURANCE_RESERVE_YOY|DOUBLE|未列|
|281|AMORTIZE_REINSURE_EXPENSE_YOY|DOUBLE|未列|
|282|total_revenue_full|DOUBLE|未列|

<a id="t82"></a>
## 利润表(退市公司·统一)

目录键：`cn_fin_statements/income_delisted`；官方子目录：`income_delisted`；[官网表项](https://qdc-data.com/library.html#cn_fin_statements/income_delisted) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_fin_statements)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|symbol6|VARCHAR|未列|
|3|报告期|DATE|未列|
|4|报表核心指标|VARCHAR|未列|
|5|净利润|DOUBLE|未列|
|6|归属于母公司所有者的净利润|DOUBLE|未列|
|7|报表全部指标|VARCHAR|未列|
|8|利息净收入|VARCHAR|未列|
|9|利息收入|DOUBLE|未列|
|10|利息支出|DOUBLE|未列|
|11|手续费及佣金净收入|VARCHAR|未列|
|12|手续费及佣金收入|DOUBLE|未列|
|13|手续费及佣金支出|DOUBLE|未列|
|14|投资收益|DOUBLE|未列|
|15|汇兑收益|DOUBLE|未列|
|16|其他业务收入|DOUBLE|未列|
|17|业务及管理费|DOUBLE|未列|
|18|资产减值损失|DOUBLE|未列|
|19|信用减值损失|DOUBLE|未列|
|20|少数股东损益|DOUBLE|未列|
|21|六、每股收益|VARCHAR|未列|
|22|归属于母公司股东的综合收益总额|DOUBLE|未列|
|23|归属于少数股东的综合收益总额|DOUBLE|未列|
|24|销售费用|DOUBLE|未列|
|25|管理费用|DOUBLE|未列|
|26|研发费用|DOUBLE|未列|
|27|财务费用|DOUBLE|未列|
|28|资产处置收益|DOUBLE|未列|
|29|持续经营净利润|DOUBLE|未列|
|30|扣除非经常性损益后的净利润|DOUBLE|未列|
|31|序号|VARCHAR|未列|
|32|证券代码|VARCHAR|未列|
|33|代码|DOUBLE|未列|
|34|名称|VARCHAR|未列|
|35|组织代码|VARCHAR|未列|
|36|组织类型|VARCHAR|未列|
|37|报告日期|DATE|未列|
|38|报告类型|VARCHAR|未列|
|39|报告日期名称|VARCHAR|未列|
|40|证券类型代码|VARCHAR|未列|
|41|通知日期|VARCHAR|未列|
|42|更新日期|VARCHAR|未列|
|43|货币|VARCHAR|未列|
|44|营业总收入|DOUBLE|未列|
|45|营业总收入同比增长|DOUBLE|未列|
|46|营业收入|DOUBLE|未列|
|47|营业收入同比增长|DOUBLE|未列|
|48|利息收入同比增长|DOUBLE|未列|
|49|已赚保费|DOUBLE|未列|
|50|已赚保费同比增长|DOUBLE|未列|
|51|手续费及佣金收入同比增长|DOUBLE|未列|
|52|其他业务收入同比增长|DOUBLE|未列|
|53|营业总收入其他项目|DOUBLE|未列|
|54|营业总收入其他项目同比增长|DOUBLE|未列|
|55|营业总成本|DOUBLE|未列|
|56|营业总成本同比增长|DOUBLE|未列|
|57|营业成本|DOUBLE|未列|
|58|营业成本同比增长|DOUBLE|未列|
|59|利息支出同比增长|DOUBLE|未列|
|60|手续费及佣金支出同比增长|DOUBLE|未列|
|61|研发费用同比增长|DOUBLE|未列|
|62|退保金|DOUBLE|未列|
|63|退保金同比增长|DOUBLE|未列|
|64|赔付支出净额|DOUBLE|未列|
|65|赔付支出净额同比增长|DOUBLE|未列|
|66|提取保险合同准备金净额|DOUBLE|未列|
|67|提取保险合同准备金净额同比增长|DOUBLE|未列|
|68|保单红利支出|DOUBLE|未列|
|69|保单红利支出同比增长|DOUBLE|未列|
|70|分保费用|DOUBLE|未列|
|71|分保费用同比增长|DOUBLE|未列|
|72|其他业务成本|DOUBLE|未列|
|73|其他业务成本同比增长|DOUBLE|未列|
|74|税金及附加|DOUBLE|未列|
|75|税金及附加同比增长|DOUBLE|未列|
|76|销售费用同比增长|DOUBLE|未列|
|77|管理费用同比增长|DOUBLE|未列|
|78|ME_RESEARCH_EXPENSE|VARCHAR|管理费用中的研发费用|
|79|ME_RESEARCH_EXPENSE_YOY|VARCHAR|管理费用中的研发费用（同比）|
|80|财务费用同比增长|DOUBLE|未列|
|81|财务费用其中:利息费用|DOUBLE|未列|
|82|财务费用其中:利息费用同比增长|DOUBLE|未列|
|83|财务费用其中:利息收入|DOUBLE|未列|
|84|财务费用其中:利息收入同比增长|DOUBLE|未列|
|85|资产减值损失同比增长|DOUBLE|未列|
|86|信用减值损失同比增长|DOUBLE|未列|
|87|营业总成本其他项目|DOUBLE|未列|
|88|营业总成本其他项目同比增长|DOUBLE|未列|
|89|其他经营收益|DOUBLE|未列|
|90|其他经营收益同比增长|DOUBLE|未列|
|91|投资收益同比增长|DOUBLE|未列|
|92|其中:对联营企业和合营企业的投资收益|DOUBLE|未列|
|93|其中:对联营企业和合营企业的投资收益同比增长|DOUBLE|未列|
|94|净敞口套期收益|DOUBLE|未列|
|95|净敞口套期收益同比增长|VARCHAR|未列|
|96|汇兑收益同比增长|DOUBLE|未列|
|97|资产处置收益同比增长|DOUBLE|未列|
|98|资产减值损失(新)|DOUBLE|未列|
|99|资产减值损失(新)同比增长|DOUBLE|未列|
|100|信用减值损失(新)|DOUBLE|未列|
|101|信用减值损失(新)同比增长|DOUBLE|未列|
|102|其他收益|DOUBLE|未列|
|103|其他收益同比增长|DOUBLE|未列|
|104|营业利润其他项目|DOUBLE|未列|
|105|营业利润其他项目同比增长|DOUBLE|未列|
|106|营业利润平衡项目|DOUBLE|未列|
|107|营业利润平衡项目同比增长|DOUBLE|未列|
|108|营业利润|DOUBLE|未列|
|109|营业利润同比增长|DOUBLE|未列|
|110|加:营业外收入|DOUBLE|未列|
|111|加:营业外收入同比增长|DOUBLE|未列|
|112|其中:非流动资产处置利得|DOUBLE|未列|
|113|其中:非流动资产处置利得同比增长|DOUBLE|未列|
|114|减:营业外支出|DOUBLE|未列|
|115|减:营业外支出同比增长|DOUBLE|未列|
|116|其中:非流动资产处置净损失|DOUBLE|未列|
|117|其中:非流动资产处置净损失同比增长|DOUBLE|未列|
|118|加:影响利润总额的其他项目|DOUBLE|未列|
|119|加:影响利润总额的其他项目同比增长|DOUBLE|未列|
|120|利润总额平衡项目|DOUBLE|未列|
|121|利润总额平衡项目同比增长|DOUBLE|未列|
|122|利润总额|DOUBLE|未列|
|123|利润总额同比增长|DOUBLE|未列|
|124|减:所得税|DOUBLE|未列|
|125|减:所得税同比增长|DOUBLE|未列|
|126|加:影响净利润的其他项目|DOUBLE|未列|
|127|加:影响净利润的其他项目同比增长|DOUBLE|未列|
|128|EFFECT_NETPROFIT_BALANCE|DOUBLE|未列|
|129|EFFECT_NETPROFIT_BALANCE_YOY|DOUBLE|未列|
|130|未确认投资损失|DOUBLE|未列|
|131|未确认投资损失同比增长|DOUBLE|未列|
|132|补充资料|DOUBLE|未列|
|133|补充资料同比增长|DOUBLE|未列|
|134|其中:被合并方在合并前实现利润|DOUBLE|未列|
|135|其中:被合并方在合并前实现利润同比增长|DOUBLE|未列|
|136|(一)按经营持续性分类|DOUBLE|未列|
|137|(一)按经营持续性分类同比增长|DOUBLE|未列|
|138|终止经营净利润|DOUBLE|未列|
|139|终止经营净利润同比增长|DOUBLE|未列|
|140|(二)按所有权归属分类|DOUBLE|未列|
|141|(二)按所有权归属分类同比增长|DOUBLE|未列|
|142|少数股东损益同比增长|DOUBLE|未列|
|143|扣除非经常性损益后的净利润同比增长|DOUBLE|未列|
|144|净利润其他项目|DOUBLE|未列|
|145|净利润其他项目同比增长|DOUBLE|未列|
|146|净利润差额(合计平衡项目)|DOUBLE|未列|
|147|净利润差额(合计平衡项目)同比增长|DOUBLE|未列|
|148|基本每股收益(元)|DOUBLE|未列|
|149|每股收益同比增长|DOUBLE|未列|
|150|稀释每股收益(元)|DOUBLE|未列|
|151|稀释每股收益同比增长|DOUBLE|未列|
|152|每股收益|DOUBLE|未列|
|153|其他综合收益同比增长|DOUBLE|未列|
|154|归属于母公司股东的其他综合收益|DOUBLE|未列|
|155|归属于母公司股东的其他综合收益同比增长|DOUBLE|未列|
|156|归属于少数股东的其他综合收益|DOUBLE|未列|
|157|归属于少数股东的其他综合收益同比增长|DOUBLE|未列|
|158|PARENT_OCI_OTHER|DOUBLE|未列|
|159|PARENT_OCI_OTHER_YOY|DOUBLE|未列|
|160|PARENT_OCI_BALANCE|DOUBLE|未列|
|161|PARENT_OCI_BALANCE_YOY|VARCHAR|未列|
|162|UNABLE_OCI|DOUBLE|未列|
|163|UNABLE_OCI_YOY|DOUBLE|未列|
|164|CREDITRISK_FAIRVALUE_CHANGE|DOUBLE|未列|
|165|CREDITRISK_FAIRVALUE_CHANGE_YOY|DOUBLE|未列|
|166|OTHERRIGHT_FAIRVALUE_CHANGE|DOUBLE|未列|
|167|OTHERRIGHT_FAIRVALUE_CHANGE_YOY|DOUBLE|未列|
|168|SETUP_PROFIT_CHANGE|DOUBLE|未列|
|169|SETUP_PROFIT_CHANGE_YOY|DOUBLE|未列|
|170|RIGHTLAW_UNABLE_OCI|DOUBLE|未列|
|171|RIGHTLAW_UNABLE_OCI_YOY|DOUBLE|未列|
|172|UNABLE_OCI_OTHER|DOUBLE|未列|
|173|UNABLE_OCI_OTHER_YOY|DOUBLE|未列|
|174|UNABLE_OCI_BALANCE|DOUBLE|未列|
|175|UNABLE_OCI_BALANCE_YOY|VARCHAR|未列|
|176|其他综合收益|DOUBLE|未列|
|177|其他综合收益同比增长.1|DOUBLE|未列|
|178|RIGHTLAW_ABLE_OCI|DOUBLE|未列|
|179|RIGHTLAW_ABLE_OCI_YOY|DOUBLE|未列|
|180|AFA_FAIRVALUE_CHANGE|DOUBLE|未列|
|181|AFA_FAIRVALUE_CHANGE_YOY|DOUBLE|未列|
|182|HMI_AFA|DOUBLE|未列|
|183|HMI_AFA_YOY|VARCHAR|未列|
|184|CASHFLOW_HEDGE_VALID|DOUBLE|未列|
|185|CASHFLOW_HEDGE_VALID_YOY|DOUBLE|未列|
|186|CREDITOR_FAIRVALUE_CHANGE|DOUBLE|未列|
|187|CREDITOR_FAIRVALUE_CHANGE_YOY|DOUBLE|未列|
|188|CREDITOR_IMPAIRMENT_RESERVE|DOUBLE|未列|
|189|CREDITOR_IMPAIRMENT_RESERVE_YOY|DOUBLE|未列|
|190|FINANCE_OCI_AMT|DOUBLE|未列|
|191|FINANCE_OCI_AMT_YOY|DOUBLE|未列|
|192|外币报表折算差额|DOUBLE|未列|
|193|外币报表折算差额同比增长|DOUBLE|未列|
|194|ABLE_OCI_OTHER|DOUBLE|未列|
|195|ABLE_OCI_OTHER_YOY|DOUBLE|未列|
|196|ABLE_OCI_BALANCE|DOUBLE|未列|
|197|ABLE_OCI_BALANCE_YOY|DOUBLE|未列|
|198|OCI_OTHER|DOUBLE|未列|
|199|OCI_OTHER_YOY|DOUBLE|未列|
|200|OCI_BALANCE|DOUBLE|未列|
|201|OCI_BALANCE_YOY|DOUBLE|未列|
|202|综合收益总额|DOUBLE|未列|
|203|综合收益总额同比增长|DOUBLE|未列|
|204|归属于母公司股东的综合收益总额同比增长|DOUBLE|未列|
|205|归属于少数股东的综合收益总额同比增长|DOUBLE|未列|
|206|PRECOMBINE_TCI|DOUBLE|未列|
|207|PRECOMBINE_TCI_YOY|VARCHAR|未列|
|208|EFFECT_TCI_BALANCE|DOUBLE|未列|
|209|EFFECT_TCI_BALANCE_YOY|VARCHAR|未列|
|210|TCI_OTHER|DOUBLE|未列|
|211|TCI_OTHER_YOY|VARCHAR|未列|
|212|TCI_BALANCE|DOUBLE|未列|
|213|TCI_BALANCE_YOY|VARCHAR|未列|
|214|ACF_END_INCOME|DOUBLE|未列|
|215|ACF_END_INCOME_YOY|VARCHAR|未列|
|216|审计意见|VARCHAR|未列|
|217|其中：经纪业务手续费净收入|VARCHAR|未列|
|218|投资银行业务手续费净收入|VARCHAR|未列|
|219|资产管理业务手续费净收入|VARCHAR|未列|
|220|保险业务收入|DOUBLE|未列|
|221|赔付支出|DOUBLE|未列|
|222|保险业务收入-分保费收入|DOUBLE|未列|
|223|分出保费|DOUBLE|未列|
|224|提取的未到期的责任准备金|DOUBLE|未列|
|225|其中:已赚保费平衡项目|DOUBLE|未列|
|226|银行业务利息净收入|DOUBLE|未列|
|227|银行业务利息收入|DOUBLE|未列|
|228|银行业务利息支出|VARCHAR|未列|
|229|非保险业务手续费及佣金净收入|DOUBLE|未列|
|230|其中:非保险业务手续费及佣金收入|DOUBLE|未列|
|231|其中:非保险业务手续费及佣金支出|VARCHAR|未列|
|232|加:投资收益|VARCHAR|未列|
|233|其中:对联营企业和合营企业的投资收益/（损失）|DOUBLE|未列|
|234|公允价值变动损益|DOUBLE|未列|
|235|汇兑损失|DOUBLE|未列|
|236|营业收入其他项目|DOUBLE|未列|
|237|营业收入平衡项目|DOUBLE|未列|
|238|营业支出|DOUBLE|未列|
|239|减:摊回赔付支出|DOUBLE|未列|
|240|提取的保险责任准备金|DOUBLE|未列|
|241|减:摊回保险责任准备金|DOUBLE|未列|
|242|减:摊回分保费用|DOUBLE|未列|
|243|营业支出其他项目|DOUBLE|未列|
|244|营业支出平衡项目|DOUBLE|未列|
|245|影响净利润的其他项目|DOUBLE|未列|
|246|影响净利润的平衡项目|DOUBLE|未列|
|247|净利润平衡项目|DOUBLE|未列|
|248|基本每股收益|VARCHAR|未列|
|249|基本每股收益.1|VARCHAR|未列|
|250|其中:归属于母公司股东的其他综合收益|DOUBLE|未列|
|251|其中:归属于少数股东的其他综合收益|DOUBLE|未列|
|252|ABLE_OCI|DOUBLE|未列|
|253|其中:可供出售金融资产公允价值变动损益|DOUBLE|未列|
|254|保险业务收入同比增长|DOUBLE|未列|
|255|保险业务收入-分保费收入同比增长|VARCHAR|未列|
|256|分出保费同比增长|VARCHAR|未列|
|257|提取的未到期的责任准备金同比增长|VARCHAR|未列|
|258|其中:已赚保费平衡项目同比增长|DOUBLE|未列|
|259|银行业务利息净收入同比增长|DOUBLE|未列|
|260|银行业务利息收入同比增长|VARCHAR|未列|
|261|银行业务利息支出同比增长|VARCHAR|未列|
|262|非保险业务手续费及佣金净收入同比增长|DOUBLE|未列|
|263|其中:非保险业务手续费及佣金收入同比增长|DOUBLE|未列|
|264|其中:非保险业务手续费及佣金支出同比增长|VARCHAR|未列|
|265|加:投资收益同比增长|VARCHAR|未列|
|266|其中:对联营企业和合营企业的投资收益/（损失）同比增长|DOUBLE|未列|
|267|公允价值变动损益同比增长|DOUBLE|未列|
|268|汇兑损失同比增长|DOUBLE|未列|
|269|营业收入其他项目同比增长|VARCHAR|未列|
|270|营业收入平衡项目同比增长|VARCHAR|未列|
|271|营业支出同比增长|VARCHAR|未列|
|272|赔付支出同比增长|DOUBLE|未列|
|273|减:摊回赔付支出同比增长|DOUBLE|未列|
|274|提取的保险责任准备金同比增长|DOUBLE|未列|
|275|减:摊回保险责任准备金同比增长|DOUBLE|未列|
|276|业务及管理费同比增长|DOUBLE|未列|
|277|减:摊回分保费用同比增长|DOUBLE|未列|
|278|营业支出其他项目同比增长|DOUBLE|未列|
|279|营业支出平衡项目同比增长|VARCHAR|未列|
|280|影响净利润的其他项目同比增长|DOUBLE|未列|
|281|影响净利润的平衡项目同比增长|DOUBLE|未列|
|282|净利润平衡项目同比增长|VARCHAR|未列|
|283|ABLE_OCI_YOY|VARCHAR|未列|
|284|其中:可供出售金融资产公允价值变动损益同比增长|VARCHAR|未列|
|285|filename|VARCHAR|未列|

<a id="t83"></a>
## 资产负债表(退市公司·统一)

目录键：`cn_fin_statements/balance_delisted`；官方子目录：`balance_delisted`；[官网表项](https://qdc-data.com/library.html#cn_fin_statements/balance_delisted) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_fin_statements)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|symbol6|VARCHAR|未列|
|3|报告期|DATE|未列|
|4|报表核心指标|VARCHAR|未列|
|5|报表全部指标|VARCHAR|未列|
|6|资产|VARCHAR|未列|
|7|现金及存放中央银行款项|VARCHAR|未列|
|8|存放同业款项|VARCHAR|未列|
|9|贵金属|VARCHAR|未列|
|10|拆出资金|DOUBLE|未列|
|11|交易性金融资产|DOUBLE|未列|
|12|衍生金融资产|DOUBLE|未列|
|13|买入返售金融资产|DOUBLE|买方相关|
|14|应收利息|DOUBLE|未列|
|15|发放贷款及垫款|DOUBLE|未列|
|16|可供出售金融资产|DOUBLE|未列|
|17|持有至到期投资|DOUBLE|未列|
|18|应收款项类投资|VARCHAR|未列|
|19|长期股权投资|DOUBLE|未列|
|20|投资性房地产|DOUBLE|未列|
|21|固定资产|DOUBLE|未列|
|22|无形资产|DOUBLE|未列|
|23|商誉|DOUBLE|未列|
|24|递延所得税资产|DOUBLE|未列|
|25|其他资产|DOUBLE|未列|
|26|负债|DOUBLE|未列|
|27|向中央银行借款|VARCHAR|未列|
|28|同业及其他金融机构存放款项|VARCHAR|未列|
|29|拆入资金|DOUBLE|未列|
|30|以公允价值计量且其变动计入当期损益的金融负债|DOUBLE|未列|
|31|衍生金融负债|DOUBLE|未列|
|32|卖出回购金融资产款|DOUBLE|卖方相关|
|33|吸收存款|VARCHAR|未列|
|34|应付职工薪酬|DOUBLE|未列|
|35|应交税费|DOUBLE|未列|
|36|应付利息|DOUBLE|未列|
|37|预计负债|DOUBLE|未列|
|38|应付债券|DOUBLE|未列|
|39|递延所得税负债|DOUBLE|未列|
|40|其他负债|DOUBLE|未列|
|41|负债合计|DOUBLE|未列|
|42|所有者权益（或股东权益|VARCHAR|未列|
|43|实收资本（或股本）|DOUBLE|未列|
|44|资本公积|DOUBLE|未列|
|45|其他综合收益|DOUBLE|未列|
|46|其他权益工具|DOUBLE|未列|
|47|其中：优先股|VARCHAR|未列|
|48|盈余公积|DOUBLE|未列|
|49|一般风险准备|DOUBLE|未列|
|50|未分配利润|DOUBLE|未列|
|51|外币报表折算差额|DOUBLE|未列|
|52|少数股东权益|DOUBLE|未列|
|53|流动资产|VARCHAR|未列|
|54|货币资金|DOUBLE|未列|
|55|应收票据及应收账款|DOUBLE|未列|
|56|应收账款|DOUBLE|未列|
|57|预付款项|DOUBLE|未列|
|58|其他应收款合计|DOUBLE|未列|
|59|其他应收款|DOUBLE|未列|
|60|存货|DOUBLE|未列|
|61|一年内到期的非流动资产|DOUBLE|未列|
|62|其他流动资产|DOUBLE|未列|
|63|总现金|DOUBLE|未列|
|64|流动资产合计|DOUBLE|未列|
|65|非流动资产|VARCHAR|未列|
|66|其他权益工具投资|DOUBLE|未列|
|67|其他非流动金融资产|DOUBLE|未列|
|68|固定资产清理|DOUBLE|未列|
|69|长期待摊费用|DOUBLE|未列|
|70|其他非流动资产|DOUBLE|未列|
|71|非流动资产合计|DOUBLE|未列|
|72|流动负债|DOUBLE|未列|
|73|短期借款|DOUBLE|未列|
|74|应付票据及应付账款|DOUBLE|未列|
|75|应付账款|DOUBLE|未列|
|76|预收款项|DOUBLE|未列|
|77|合同负债|DOUBLE|未列|
|78|其他应付款合计|DOUBLE|未列|
|79|应付股利|DOUBLE|未列|
|80|其他应付款|DOUBLE|未列|
|81|一年内到期的非流动负债|DOUBLE|未列|
|82|其他流动负债|DOUBLE|未列|
|83|流动负债合计|DOUBLE|未列|
|84|非流动负债|DOUBLE|未列|
|85|长期借款|DOUBLE|未列|
|86|专项应付款|DOUBLE|未列|
|87|其他非流动负债|DOUBLE|未列|
|88|非流动负债合计|DOUBLE|未列|
|89|所有者权益（或股东权益）|VARCHAR|未列|
|90|序号|VARCHAR|未列|
|91|证券代码|VARCHAR|未列|
|92|代码|DOUBLE|未列|
|93|名称|VARCHAR|未列|
|94|组织代码|VARCHAR|未列|
|95|组织类型|VARCHAR|未列|
|96|报告日期|DATE|未列|
|97|报告类型|VARCHAR|未列|
|98|报告日期名称|VARCHAR|未列|
|99|证券类型代码|VARCHAR|未列|
|100|通知日期|VARCHAR|未列|
|101|更新日期|VARCHAR|未列|
|102|货币|VARCHAR|未列|
|103|ACCEPT_DEPOSIT_INTERBANK|DOUBLE|未列|
|104|应计费用|DOUBLE|未列|
|105|代理买卖证券款|DOUBLE|买方相关|
|106|代理承销证券款|DOUBLE|未列|
|107|以摊余成本计量的金融资产|VARCHAR|未列|
|108|以摊余成本计量的金融负债|VARCHAR|未列|
|109|以摊余成本计量的金融资产（非流动）|VARCHAR|未列|
|110|以摊余成本计量的金融负债（非流动）|VARCHAR|未列|
|111|指定以公允价值计量且其变动计入当期损益的金融资产|DOUBLE|未列|
|112|指定以公允价值计量且其变动计入当期损益的金融负债|VARCHAR|未列|
|113|资产平衡项目|DOUBLE|未列|
|114|资产其他项目|DOUBLE|未列|
|115|拟分配现金股利|DOUBLE|未列|
|116|在建工程|DOUBLE|未列|
|117|消耗性生物资产|VARCHAR|未列|
|118|合同资产|DOUBLE|未列|
|119|债权投资|DOUBLE|未列|
|120|流动资产平衡项目|DOUBLE|未列|
|121|流动资产其他项目|DOUBLE|未列|
|122|流动负债平衡项目|DOUBLE|未列|
|123|流动负债其他项目|DOUBLE|未列|
|124|递延收益|DOUBLE|未列|
|125|DEFER_INCOME_1YEAR|DOUBLE|未列|
|126|开发支出|DOUBLE|未列|
|127|DIV_HOLDSALE_ASSET|DOUBLE|未列|
|128|DIV_HOLDSALE_LIAB|DOUBLE|未列|
|129|应收股利|DOUBLE|未列|
|130|股东权益平衡项目|DOUBLE|未列|
|131|股东权益其他项目|DOUBLE|未列|
|132|应收出口退税|DOUBLE|未列|
|133|应付手续费及佣金|DOUBLE|未列|
|134|融出资金|DOUBLE|未列|
|135|应收款项融资|DOUBLE|未列|
|136|以公允价值计量且其变动计入其他综合收益的金融资产|VARCHAR|未列|
|137|以公允价值计量且其变动计入其他综合收益的金融资产（非流动）|VARCHAR|未列|
|138|以公允价值计量且其变动计入当期损益的金融资产|DOUBLE|未列|
|139|持有待售资产|DOUBLE|未列|
|140|持有待售负债|DOUBLE|未列|
|141|保险合同准备金|DOUBLE|未列|
|142|内部应付款|DOUBLE|未列|
|143|内部应收款|DOUBLE|未列|
|144|租赁负债|DOUBLE|未列|
|145|负债平衡项目|DOUBLE|未列|
|146|负债及股东权益平衡项目|DOUBLE|未列|
|147|负债和股东权益其他项目|DOUBLE|未列|
|148|负债其他项目|DOUBLE|未列|
|149|长期应付款|DOUBLE|未列|
|150|长期应收款|DOUBLE|未列|
|151|长期应付职工薪酬|DOUBLE|未列|
|152|非流动资产平衡项目|DOUBLE|未列|
|153|非流动资产其他项目|DOUBLE|未列|
|154|非流动负债平衡项目|DOUBLE|未列|
|155|非流动负债其他项目|DOUBLE|未列|
|156|应付票据|DOUBLE|未列|
|157|应收票据|DOUBLE|未列|
|158|油气资产|DOUBLE|未列|
|159|每股收益|DOUBLE|未列|
|160|其他债权投资|DOUBLE|未列|
|161|其他权益工具.1|DOUBLE|未列|
|162|归属于母公司股东权益平衡项目|DOUBLE|未列|
|163|归属于母公司股东权益其他项目|DOUBLE|未列|
|164|永续债|DOUBLE|未列|
|165|永续债(应付债券)|DOUBLE|未列|
|166|预计流动负债|DOUBLE|未列|
|167|优先股|DOUBLE|未列|
|168|优先股(应付债券)|DOUBLE|未列|
|169|应收保费|DOUBLE|未列|
|170|生产性生物资产|DOUBLE|未列|
|171|工程物资|DOUBLE|未列|
|172|应收分保合同准备金|DOUBLE|未列|
|173|应付分保账款|DOUBLE|未列|
|174|应收分保账款|DOUBLE|未列|
|175|结算备付金|DOUBLE|未列|
|176|应付短期债券|DOUBLE|未列|
|177|应付短期融资款|DOUBLE|未列|
|178|专项储备|DOUBLE|未列|
|179|应收补贴款|DOUBLE|未列|
|180|资产总计|DOUBLE|未列|
|181|股东权益合计|DOUBLE|未列|
|182|负债和股东权益总计|DOUBLE|未列|
|183|归属于母公司股东权益总计|DOUBLE|未列|
|184|交易性金融资产.1|DOUBLE|未列|
|185|交易性金融负债|DOUBLE|未列|
|186|交易性金融负债.1|DOUBLE|未列|
|187|减:库存股|DOUBLE|未列|
|188|未确认投资损失|DOUBLE|未列|
|189|使用权资产|DOUBLE|未列|
|190|ACCEPT_DEPOSIT_INTERBANK_YOY|DOUBLE|未列|
|191|应付账款同比增长|DOUBLE|未列|
|192|应收账款同比增长|DOUBLE|未列|
|193|应计费用同比增长|DOUBLE|未列|
|194|预收款项同比增长|DOUBLE|未列|
|195|代理买卖证券款同比增长|DOUBLE|买方相关|
|196|代理承销证券款同比增长|DOUBLE|未列|
|197|以摊余成本计量的金融资产同比增长|VARCHAR|未列|
|198|以摊余成本计量的金融负债同比增长|VARCHAR|未列|
|199|以摊余成本计量的金融资产（非流动）同比增长|VARCHAR|未列|
|200|以摊余成本计量的金融负债（非流动）同比增长|VARCHAR|未列|
|201|指定以公允价值计量且其变动计入当期损益的金融资产同比增长|VARCHAR|未列|
|202|指定以公允价值计量且其变动计入当期损益的金融负债同比增长|VARCHAR|未列|
|203|资产平衡项目同比增长|DOUBLE|未列|
|204|资产其他项目同比增长|VARCHAR|未列|
|205|拟分配现金股利同比增长|DOUBLE|未列|
|206|可供出售金融资产同比增长|DOUBLE|未列|
|207|应付债券同比增长|DOUBLE|未列|
|208|拆入资金同比增长|DOUBLE|未列|
|209|买入返售金融资产同比增长|DOUBLE|买方相关|
|210|资本公积同比增长|DOUBLE|未列|
|211|在建工程同比增长|DOUBLE|未列|
|212|消耗性生物资产同比增长|VARCHAR|未列|
|213|合同资产同比增长|DOUBLE|未列|
|214|合同负债同比增长|DOUBLE|未列|
|215|外币报表折算差额同比增长|DOUBLE|未列|
|216|债权投资同比增长|DOUBLE|未列|
|217|流动资产平衡项目同比增长|DOUBLE|未列|
|218|流动资产其他项目同比增长|DOUBLE|未列|
|219|流动负债平衡项目同比增长|DOUBLE|未列|
|220|流动负债其他项目同比增长|DOUBLE|未列|
|221|DEFER_INCOME_1YEAR_YOY|DOUBLE|未列|
|222|递延收益同比增长|DOUBLE|未列|
|223|递延所得税资产同比增长|DOUBLE|未列|
|224|递延所得税负债同比增长|DOUBLE|未列|
|225|衍生金融资产同比增长|DOUBLE|未列|
|226|衍生金融负债同比增长|DOUBLE|未列|
|227|开发支出同比增长|DOUBLE|未列|
|228|DIV_HOLDSALE_ASSET_YOY|DOUBLE|未列|
|229|DIV_HOLDSALE_LIAB_YOY|VARCHAR|未列|
|230|应付股利同比增长|DOUBLE|未列|
|231|应收股利同比增长|DOUBLE|未列|
|232|股东权益平衡项目同比增长|DOUBLE|未列|
|233|股东权益其他项目同比增长|DOUBLE|未列|
|234|应收出口退税同比增长|VARCHAR|未列|
|235|应付手续费及佣金同比增长|DOUBLE|未列|
|236|融出资金同比增长|DOUBLE|未列|
|237|应收款项融资同比增长|DOUBLE|未列|
|238|固定资产清理同比增长|DOUBLE|未列|
|239|固定资产同比增长|DOUBLE|未列|
|240|以公允价值计量且其变动计入其他综合收益的金融资产同比增长|VARCHAR|未列|
|241|以公允价值计量且其变动计入其他综合收益的金融资产（非流动）同比增长|VARCHAR|未列|
|242|以公允价值计量且其变动计入当期损益的金融资产同比增长|DOUBLE|未列|
|243|以公允价值计量且其变动计入当期损益的金融负债同比增长|DOUBLE|未列|
|244|一般风险准备同比增长|DOUBLE|未列|
|245|商誉同比增长|DOUBLE|未列|
|246|持有至到期投资同比增长|DOUBLE|未列|
|247|持有待售资产同比增长|DOUBLE|未列|
|248|持有待售负债同比增长|DOUBLE|未列|
|249|保险合同准备金同比增长|DOUBLE|未列|
|250|无形资产同比增长|DOUBLE|未列|
|251|应付利息同比增长|DOUBLE|未列|
|252|应收利息同比增长|DOUBLE|未列|
|253|内部应付款同比增长|DOUBLE|未列|
|254|内部应收款同比增长|DOUBLE|未列|
|255|存货同比增长|DOUBLE|未列|
|256|投资性房地产同比增长|DOUBLE|未列|
|257|租赁负债同比增长|DOUBLE|未列|
|258|拆出资金同比增长|DOUBLE|未列|
|259|负债平衡项目同比增长|DOUBLE|未列|
|260|负债及股东权益平衡项目同比增长|DOUBLE|未列|
|261|负债和股东权益其他项目同比增长|DOUBLE|未列|
|262|负债其他项目同比增长|VARCHAR|未列|
|263|发放贷款及垫款同比增长|DOUBLE|未列|
|264|负债同比增长|VARCHAR|未列|
|265|长期股权投资同比增长|DOUBLE|未列|
|266|非流动负债同比增长|DOUBLE|未列|
|267|长期应付款同比增长|DOUBLE|未列|
|268|长期待摊费用同比增长|DOUBLE|未列|
|269|长期应收款同比增长|DOUBLE|未列|
|270|长期应付职工薪酬同比增长|DOUBLE|未列|
|271|少数股东权益同比增长|DOUBLE|未列|
|272|货币资金同比增长|DOUBLE|未列|
|273|一年内到期的非流动资产同比增长|DOUBLE|未列|
|274|非流动资产平衡项目同比增长|DOUBLE|未列|
|275|非流动资产其他项目同比增长|DOUBLE|未列|
|276|一年内到期的非流动负债同比增长|DOUBLE|未列|
|277|非流动负债平衡项目同比增长|DOUBLE|未列|
|278|非流动负债其他项目同比增长|DOUBLE|未列|
|279|应付票据及应付账款同比增长|DOUBLE|未列|
|280|应收票据及应收账款同比增长|DOUBLE|未列|
|281|应付票据同比增长|DOUBLE|未列|
|282|应收票据同比增长|DOUBLE|未列|
|283|油气资产同比增长|DOUBLE|未列|
|284|其他综合收益同比增长|DOUBLE|未列|
|285|其他债权投资同比增长|DOUBLE|未列|
|286|其他流动资产同比增长|DOUBLE|未列|
|287|其他流动负债同比增长|DOUBLE|未列|
|288|其他权益工具投资同比增长|DOUBLE|未列|
|289|其他权益工具同比增长|VARCHAR|未列|
|290|其他权益工具同比增长.1|DOUBLE|未列|
|291|其他非流动资产同比增长|DOUBLE|未列|
|292|其他非流动金融资产同比增长|DOUBLE|未列|
|293|其他非流动负债同比增长|DOUBLE|未列|
|294|其他应付款同比增长|DOUBLE|未列|
|295|其他应收款同比增长|DOUBLE|未列|
|296|归属于母公司股东权益平衡项目同比增长|DOUBLE|未列|
|297|归属于母公司股东权益其他项目同比增长|DOUBLE|未列|
|298|永续债(应付债券)同比增长|DOUBLE|未列|
|299|永续债同比增长|DOUBLE|未列|
|300|预计流动负债同比增长|DOUBLE|未列|
|301|预计负债同比增长|DOUBLE|未列|
|302|优先股(应付债券)同比增长|VARCHAR|未列|
|303|优先股同比增长|VARCHAR|未列|
|304|应收保费同比增长|DOUBLE|未列|
|305|预付款项同比增长|DOUBLE|未列|
|306|生产性生物资产同比增长|DOUBLE|未列|
|307|工程物资同比增长|DOUBLE|未列|
|308|应收分保合同准备金同比增长|DOUBLE|未列|
|309|应付分保账款同比增长|DOUBLE|未列|
|310|应收分保账款同比增长|DOUBLE|未列|
|311|卖出回购金融资产款同比增长|DOUBLE|卖方相关|
|312|结算备付金同比增长|DOUBLE|未列|
|313|实收资本（或股本）同比增长|DOUBLE|未列|
|314|应付短期债券同比增长|DOUBLE|未列|
|315|应付短期融资款同比增长|DOUBLE|未列|
|316|流动负债同比增长|DOUBLE|未列|
|317|专项应付款同比增长|DOUBLE|未列|
|318|专项储备同比增长|DOUBLE|未列|
|319|应付职工薪酬同比增长|DOUBLE|未列|
|320|应收补贴款同比增长|DOUBLE|未列|
|321|盈余公积同比增长|DOUBLE|未列|
|322|应交税费同比增长|DOUBLE|未列|
|323|资产总计同比增长|DOUBLE|未列|
|324|流动资产合计同比增长|DOUBLE|未列|
|325|流动负债合计同比增长|DOUBLE|未列|
|326|股东权益合计同比增长|DOUBLE|未列|
|327|负债和股东权益总计同比增长|DOUBLE|未列|
|328|负债合计同比增长|DOUBLE|未列|
|329|非流动资产合计同比增长|DOUBLE|未列|
|330|非流动负债合计同比增长|DOUBLE|未列|
|331|其他应付款合计同比增长|DOUBLE|未列|
|332|其他应收款合计同比增长|DOUBLE|未列|
|333|归属于母公司股东权益总计同比增长|DOUBLE|未列|
|334|交易性金融资产同比增长|DOUBLE|未列|
|335|交易性金融资产同比增长.1|DOUBLE|未列|
|336|交易性金融负债同比增长|DOUBLE|未列|
|337|交易性金融负债同比增长.1|DOUBLE|未列|
|338|减:库存股同比增长|DOUBLE|未列|
|339|未分配利润同比增长|DOUBLE|未列|
|340|未确认投资损失同比增长|DOUBLE|未列|
|341|使用权资产同比增长|DOUBLE|未列|
|342|审计意见|VARCHAR|未列|
|343|OSOPINION_TYPE|VARCHAR|类型|
|344|LISTING_STATE|DOUBLE|未列|
|345|递延收益-非流动负债|DOUBLE|未列|
|346|其中：客户存款|VARCHAR|未列|
|347|其中：客户备付金|VARCHAR|未列|
|348|应收款项|VARCHAR|未列|
|349|存出保证金|VARCHAR|未列|
|350|其中：交易席位费|VARCHAR|未列|
|351|应付款项|VARCHAR|未列|
|352|交易风险准备|VARCHAR|未列|
|353|负债和所有者权益合计|VARCHAR|未列|
|354|应收分保未到期责任准备金|DOUBLE|未列|
|355|应收分保未决赔款准备金|DOUBLE|未列|
|356|应收分保寿险责任准备金|DOUBLE|未列|
|357|应收分保长期健康险责任准备金|DOUBLE|未列|
|358|保户质押贷款|DOUBLE|未列|
|359|定期存款|DOUBLE|未列|
|360|存出资本保证金|DOUBLE|未列|
|361|固定投资|DOUBLE|未列|
|362|独立账户资产|DOUBLE|未列|
|363|预收保费|DOUBLE|未列|
|364|应付赔付款|DOUBLE|未列|
|365|应付保单红利|DOUBLE|未列|
|366|保户储金及投资款|DOUBLE|未列|
|367|未到期责任准备金|DOUBLE|未列|
|368|未决赔款准备金|DOUBLE|未列|
|369|寿险责任准备金|DOUBLE|未列|
|370|长期健康险责任准备金|DOUBLE|未列|
|371|独立账户负债|DOUBLE|未列|
|372|存入保证金|VARCHAR|未列|
|373|filename|VARCHAR|未列|

<a id="t84"></a>
## 现金流量表(退市公司·统一)

目录键：`cn_fin_statements/cashflow_delisted`；官方子目录：`cashflow_delisted`；[官网表项](https://qdc-data.com/library.html#cn_fin_statements/cashflow_delisted) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_fin_statements)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|symbol6|VARCHAR|未列|
|3|报告期|DATE|未列|
|4|报表核心指标|VARCHAR|未列|
|5|报表全部指标|VARCHAR|未列|
|6|一、经营活动产生的现金流量|VARCHAR|未列|
|7|客户存款和同业存放款项净增加额|DOUBLE|未列|
|8|向中央银行借款净增加额|DOUBLE|未列|
|9|向其他金融机构拆入资金净增加额|DOUBLE|未列|
|10|收取利息、手续费及佣金的现金|DOUBLE|未列|
|11|收到其他与经营活动有关的现金|DOUBLE|未列|
|12|经营活动现金流入小计|DOUBLE|未列|
|13|客户贷款及垫款净增加额|DOUBLE|未列|
|14|存放中央银行和同业款项净增加额|DOUBLE|未列|
|15|支付利息、手续费及佣金的现金|DOUBLE|未列|
|16|支付给职工以及为职工支付的现金|DOUBLE|未列|
|17|支付的各项税费|DOUBLE|未列|
|18|支付其他与经营活动有关的现金|DOUBLE|未列|
|19|经营活动现金流出小计|DOUBLE|未列|
|20|经营活动产生的现金流量净额|DOUBLE|未列|
|21|二、投资活动产生的现金流量|VARCHAR|未列|
|22|收回投资收到的现金|DOUBLE|未列|
|23|取得投资收益收到的现金|DOUBLE|未列|
|24|处置固定资产、无形资产和其他长期资产收回的现金净额|DOUBLE|未列|
|25|投资活动现金流入小计|DOUBLE|未列|
|26|投资支付的现金|DOUBLE|未列|
|27|购建固定资产、无形资产和其他长期资产支付的现金|DOUBLE|未列|
|28|支付其他与投资活动有关的现金|DOUBLE|未列|
|29|投资活动现金流出小计|DOUBLE|未列|
|30|投资活动产生的现金流量净额|DOUBLE|未列|
|31|三、筹资活动产生的现金流量|VARCHAR|未列|
|32|发行债券收到的现金|DOUBLE|未列|
|33|筹资活动现金流入小计|DOUBLE|未列|
|34|分配股利、利润或偿付利息支付的现金|DOUBLE|未列|
|35|筹资活动现金流出小计|DOUBLE|未列|
|36|筹资活动产生的现金流量净额|DOUBLE|未列|
|37|补充资料：|VARCHAR|未列|
|38|1、将净利润调节为经营活动现金流量：|VARCHAR|未列|
|39|净利润|DOUBLE|未列|
|40|无形资产摊销|DOUBLE|未列|
|41|长期待摊费用摊销|DOUBLE|未列|
|42|处置固定资产、无形资产和其他长期资产的损失|DOUBLE|未列|
|43|固定资产报废损失|DOUBLE|未列|
|44|公允价值变动损失|DOUBLE|未列|
|45|财务费用|DOUBLE|未列|
|46|投资损失|DOUBLE|未列|
|47|递延所得税负债增加|DOUBLE|未列|
|48|存货的减少|DOUBLE|未列|
|49|经营性应收项目的减少|DOUBLE|未列|
|50|经营性应付项目的增加|DOUBLE|未列|
|51|其他|DOUBLE|未列|
|52|间接法-经营活动产生的现金流量净额|DOUBLE|未列|
|53|2、不涉及现金收支的重大投资和筹资活动：|VARCHAR|未列|
|54|3、现金及现金等价物净变动情况：|VARCHAR|未列|
|55|现金的期末余额|DOUBLE|未列|
|56|间接法-现金及现金等价物净增加额|DOUBLE|未列|
|57|销售商品、提供劳务收到的现金|DOUBLE|未列|
|58|购买商品、接受劳务支付的现金|DOUBLE|买方相关|
|59|取得子公司及其他营业单位支付的现金净额|DOUBLE|未列|
|60|吸收投资收到的现金|DOUBLE|未列|
|61|取得借款收到的现金|DOUBLE|未列|
|62|序号|VARCHAR|未列|
|63|证券代码|VARCHAR|未列|
|64|代码|DOUBLE|未列|
|65|名称|VARCHAR|未列|
|66|组织代码|VARCHAR|未列|
|67|组织类型|VARCHAR|未列|
|68|报告日期|DATE|未列|
|69|报告类型|VARCHAR|未列|
|70|报告日期名称|VARCHAR|未列|
|71|证券类型代码|VARCHAR|未列|
|72|通知日期|VARCHAR|未列|
|73|更新日期|VARCHAR|未列|
|74|货币|VARCHAR|未列|
|75|收到原保险合同保费取得的现金|DOUBLE|未列|
|76|收到再保险业务现金净额|DOUBLE|未列|
|77|保户储金及投资款净增加额|DOUBLE|未列|
|78|处置交易性金融资产净增加额|DOUBLE|未列|
|79|拆入资金净增加额|DOUBLE|未列|
|80|发放贷款及垫款的净减少额|DOUBLE|未列|
|81|回购业务资金净增加额|DOUBLE|未列|
|82|收到的税收返还|DOUBLE|未列|
|83|经营活动现金流入的其他项目|DOUBLE|未列|
|84|经营活动现金流入的平衡项目|DOUBLE|未列|
|85|支付原保险合同赔付等款项的现金|DOUBLE|未列|
|86|支付保单红利的现金|DOUBLE|未列|
|87|经营活动现金流出的其他项目|DOUBLE|未列|
|88|经营活动现金流出的平衡项目|DOUBLE|未列|
|89|经营活动产生的现金流量净额其他项目|DOUBLE|未列|
|90|经营活动产生的现金流量净额平衡项目|DOUBLE|未列|
|91|投资活动产生的现金流量|DOUBLE|未列|
|92|处置子公司及其他营业单位收到的现金|DOUBLE|未列|
|93|减少质押和定期存款所收到的现金|DOUBLE|未列|
|94|收到的其他与投资活动有关的现金|DOUBLE|未列|
|95|投资活动现金流入的其他项目|DOUBLE|未列|
|96|投资活动现金流入的平衡项目|DOUBLE|未列|
|97|质押贷款净增加额|DOUBLE|未列|
|98|增加质押和定期存款所支付的现金|DOUBLE|未列|
|99|投资活动现金流出的其他项目|DOUBLE|未列|
|100|投资活动现金流出的平衡项目|DOUBLE|未列|
|101|投资活动产生的现金流量净额其他项目|DOUBLE|未列|
|102|投资活动产生的现金流量净额平衡项目|DOUBLE|未列|
|103|筹资活动产生的现金流量|DOUBLE|未列|
|104|其中:子公司吸收少数股东投资收到的现金|DOUBLE|未列|
|105|收到的其他与筹资活动有关的现金|DOUBLE|未列|
|106|筹资活动现金流入的其他项目|DOUBLE|未列|
|107|筹资活动现金流入的平衡项目|DOUBLE|未列|
|108|偿还债务所支付的现金|DOUBLE|未列|
|109|其中:子公司支付给少数股东的股利、利润|DOUBLE|未列|
|110|购买子公司少数股权而支付的现金|DOUBLE|买方相关|
|111|支付的其他与筹资活动有关的现金|DOUBLE|未列|
|112|其中:子公司减资支付给少数股东的现金|DOUBLE|未列|
|113|筹资活动现金流出的其他项目|DOUBLE|未列|
|114|筹资活动现金流出的平衡项目|DOUBLE|未列|
|115|筹资活动产生的现金流量净额其他项目|DOUBLE|未列|
|116|筹资活动产生的现金流量净额平衡项目|DOUBLE|未列|
|117|汇率变动对现金及现金等价物的影响|DOUBLE|未列|
|118|现金及现金等价物净增加额其他项目|DOUBLE|未列|
|119|现金及现金等价物净增加额平衡项目|DOUBLE|未列|
|120|现金及现金等价物净增加额|DOUBLE|未列|
|121|加:期初现金及现金等价物余额|DOUBLE|未列|
|122|期末现金及现金等价物余额其他项目|DOUBLE|未列|
|123|期末现金及现金等价物余额平衡项目|DOUBLE|未列|
|124|期末现金及现金等价物余额|DOUBLE|未列|
|125|补充资料|DOUBLE|未列|
|126|资产减值准备|DOUBLE|未列|
|127|固定资产和投资性房地产折旧|DOUBLE|未列|
|128|其中:固定资产折旧、油气资产折耗、生产性生物资产折旧|DOUBLE|未列|
|129|投资性房地产折旧|DOUBLE|未列|
|130|递延收益摊销|DOUBLE|未列|
|131|待摊费用的减少|DOUBLE|未列|
|132|预提费用的增加|DOUBLE|未列|
|133|递延所得税|DOUBLE|未列|
|134|其中:递延所得税资产减少|DOUBLE|未列|
|135|预计负债的增加|DOUBLE|未列|
|136|经营活动产生的现金流量净额其他项目.1|DOUBLE|未列|
|137|经营活动产生的现金流量净额平衡项目.1|DOUBLE|未列|
|138|经营活动产生的现金流量净额.1|DOUBLE|未列|
|139|债务转为资本|DOUBLE|未列|
|140|一年内到期的可转换公司债券|DOUBLE|未列|
|141|融资租入固定资产|DOUBLE|未列|
|142|不涉及现金收支的投资和筹资活动金额其他项目|DOUBLE|未列|
|143|减:现金的期初余额|DOUBLE|未列|
|144|加:现金等价物的期末余额|DOUBLE|未列|
|145|减:现金等价物的期初余额|DOUBLE|未列|
|146|现金及现金等价物净增加额其他项目.1|DOUBLE|未列|
|147|现金及现金等价物净增加额平衡项目.1|DOUBLE|未列|
|148|现金及现金等价物的净增加额|DOUBLE|未列|
|149|销售商品、提供劳务收到的现金同比增长|DOUBLE|未列|
|150|客户存款和同业存放款项净增加额同比增长|DOUBLE|未列|
|151|向中央银行借款净增加额同比增长|DOUBLE|未列|
|152|向其他金融机构拆入资金净增加额同比增长|DOUBLE|未列|
|153|收到原保险合同保费取得的现金同比增长|DOUBLE|未列|
|154|收到再保险业务现金净额同比增长|DOUBLE|未列|
|155|保户储金及投资款净增加额同比增长|DOUBLE|未列|
|156|处置交易性金融资产净增加额同比增长|DOUBLE|未列|
|157|收取利息、手续费及佣金的现金同比增长|DOUBLE|未列|
|158|拆入资金净增加额同比增长|DOUBLE|未列|
|159|发放贷款及垫款的净减少额同比增长|VARCHAR|未列|
|160|回购业务资金净增加额同比增长|DOUBLE|未列|
|161|收到的税收返还同比增长|DOUBLE|未列|
|162|收到其他与经营活动有关的现金同比增长|DOUBLE|未列|
|163|经营活动现金流入的其他项目同比增长|DOUBLE|未列|
|164|经营活动现金流入的平衡项目同比增长|DOUBLE|未列|
|165|经营活动现金流入小计同比增长|DOUBLE|未列|
|166|购买商品、接受劳务支付的现金同比增长|DOUBLE|买方相关|
|167|客户贷款及垫款净增加额同比增长|DOUBLE|未列|
|168|存放中央银行和同业款项净增加额同比增长|DOUBLE|未列|
|169|支付原保险合同赔付等款项的现金同比增长|DOUBLE|未列|
|170|支付利息、手续费及佣金的现金同比增长|DOUBLE|未列|
|171|支付保单红利的现金同比增长|DOUBLE|未列|
|172|支付给职工以及为职工支付的现金同比增长|DOUBLE|未列|
|173|支付的各项税费同比增长|DOUBLE|未列|
|174|支付其他与经营活动有关的现金同比增长|DOUBLE|未列|
|175|经营活动现金流出的其他项目同比增长|DOUBLE|未列|
|176|经营活动现金流出的平衡项目同比增长|DOUBLE|未列|
|177|经营活动现金流出小计同比增长|DOUBLE|未列|
|178|经营活动产生的现金流量净额其他项目同比增长|VARCHAR|未列|
|179|经营活动产生的现金流量净额平衡项目同比增长|DOUBLE|未列|
|180|经营活动产生的现金流量净额同比增长|DOUBLE|未列|
|181|投资活动产生的现金流量同比增长|DOUBLE|未列|
|182|取得投资收益收到的现金同比增长|DOUBLE|未列|
|183|处置固定资产、无形资产和其他长期资产收回的现金净额同比增长|DOUBLE|未列|
|184|处置子公司及其他营业单位收到的现金同比增长|DOUBLE|未列|
|185|减少质押和定期存款所收到的现金同比增长|VARCHAR|未列|
|186|收到的其他与投资活动有关的现金同比增长|DOUBLE|未列|
|187|投资活动现金流入的其他项目同比增长|DOUBLE|未列|
|188|投资活动现金流入的平衡项目同比增长|DOUBLE|未列|
|189|投资活动现金流入小计同比增长|DOUBLE|未列|
|190|购建固定资产、无形资产和其他长期资产支付的现金同比增长|DOUBLE|未列|
|191|投资支付的现金同比增长|DOUBLE|未列|
|192|质押贷款净增加额同比增长|DOUBLE|未列|
|193|取得子公司及其他营业单位支付的现金净额同比增长|DOUBLE|未列|
|194|增加质押和定期存款所支付的现金同比增长|VARCHAR|未列|
|195|支付其他与投资活动有关的现金同比增长|DOUBLE|未列|
|196|投资活动现金流出的其他项目同比增长|DOUBLE|未列|
|197|投资活动现金流出的平衡项目同比增长|DOUBLE|未列|
|198|投资活动现金流出小计同比增长|DOUBLE|未列|
|199|投资活动产生的现金流量净额其他项目同比增长|VARCHAR|未列|
|200|投资活动产生的现金流量净额平衡项目同比增长|DOUBLE|未列|
|201|投资活动产生的现金流量净额同比增长|DOUBLE|未列|
|202|筹资活动产生的现金流量同比增长|DOUBLE|未列|
|203|其中:子公司吸收少数股东投资收到的现金同比增长|DOUBLE|未列|
|204|取得借款收到的现金同比增长|DOUBLE|未列|
|205|发行债券收到的现金同比增长|DOUBLE|未列|
|206|收到的其他与筹资活动有关的现金同比增长|DOUBLE|未列|
|207|筹资活动现金流入的其他项目同比增长|DOUBLE|未列|
|208|筹资活动现金流入的平衡项目同比增长|DOUBLE|未列|
|209|筹资活动现金流入小计同比增长|DOUBLE|未列|
|210|偿还债务所支付的现金同比增长|DOUBLE|未列|
|211|分配股利、利润或偿付利息支付的现金同比增长|DOUBLE|未列|
|212|其中:子公司支付给少数股东的股利、利润同比增长|DOUBLE|未列|
|213|购买子公司少数股权而支付的现金同比增长|VARCHAR|买方相关|
|214|支付的其他与筹资活动有关的现金同比增长|DOUBLE|未列|
|215|其中:子公司减资支付给少数股东的现金同比增长|VARCHAR|未列|
|216|筹资活动现金流出的其他项目同比增长|DOUBLE|未列|
|217|筹资活动现金流出的平衡项目同比增长|DOUBLE|未列|
|218|筹资活动现金流出小计同比增长|DOUBLE|未列|
|219|筹资活动产生的现金流量净额其他项目同比增长|VARCHAR|未列|
|220|筹资活动产生的现金流量净额平衡项目同比增长|DOUBLE|未列|
|221|筹资活动产生的现金流量净额同比增长|DOUBLE|未列|
|222|汇率变动对现金及现金等价物的影响同比增长|DOUBLE|未列|
|223|现金及现金等价物净增加额其他项目同比增长|VARCHAR|未列|
|224|现金及现金等价物净增加额平衡项目同比增长|DOUBLE|未列|
|225|现金及现金等价物净增加额同比增长|DOUBLE|未列|
|226|加:期初现金及现金等价物余额同比增长|DOUBLE|未列|
|227|期末现金及现金等价物余额其他项目同比增长|DOUBLE|未列|
|228|期末现金及现金等价物余额平衡项目同比增长|DOUBLE|未列|
|229|期末现金及现金等价物余额同比增长|DOUBLE|未列|
|230|补充资料同比增长|DOUBLE|未列|
|231|资产减值准备同比增长|DOUBLE|未列|
|232|固定资产和投资性房地产折旧同比增长|DOUBLE|未列|
|233|其中:固定资产折旧、油气资产折耗、生产性生物资产折旧同比增长|DOUBLE|未列|
|234|投资性房地产折旧同比增长|DOUBLE|未列|
|235|无形资产摊销同比增长|DOUBLE|未列|
|236|长期待摊费用摊销同比增长|DOUBLE|未列|
|237|递延收益摊销同比增长|DOUBLE|未列|
|238|待摊费用的减少同比增长|DOUBLE|未列|
|239|预提费用的增加同比增长|DOUBLE|未列|
|240|处置固定资产、无形资产和其他长期资产的损失同比增长|DOUBLE|未列|
|241|固定资产报废损失同比增长|DOUBLE|未列|
|242|公允价值变动损失同比增长|DOUBLE|未列|
|243|财务费用同比增长|DOUBLE|未列|
|244|投资损失同比增长|DOUBLE|未列|
|245|递延所得税同比增长|DOUBLE|未列|
|246|其中:递延所得税资产减少同比增长|DOUBLE|未列|
|247|递延所得税负债增加同比增长|DOUBLE|未列|
|248|预计负债的增加同比增长|DOUBLE|未列|
|249|存货的减少同比增长|DOUBLE|未列|
|250|经营性应收项目的减少同比增长|DOUBLE|未列|
|251|经营性应付项目的增加同比增长|DOUBLE|未列|
|252|其他同比增长|DOUBLE|未列|
|253|经营活动产生的现金流量净额其他项目同比增长.1|DOUBLE|未列|
|254|经营活动产生的现金流量净额平衡项目同比增长.1|DOUBLE|未列|
|255|经营活动产生的现金流量净额同比增长.1|DOUBLE|未列|
|256|债务转为资本同比增长|DOUBLE|未列|
|257|一年内到期的可转换公司债券同比增长|DOUBLE|未列|
|258|融资租入固定资产同比增长|DOUBLE|未列|
|259|不涉及现金收支的投资和筹资活动金额其他项目同比增长|DOUBLE|未列|
|260|现金的期末余额同比增长|DOUBLE|未列|
|261|减:现金的期初余额同比增长|DOUBLE|未列|
|262|加:现金等价物的期末余额同比增长|DOUBLE|未列|
|263|减:现金等价物的期初余额同比增长|DOUBLE|未列|
|264|现金及现金等价物净增加额其他项目同比增长.1|DOUBLE|未列|
|265|现金及现金等价物净增加额平衡项目同比增长.1|DOUBLE|未列|
|266|现金及现金等价物的净增加额同比增长|DOUBLE|未列|
|267|审计意见|VARCHAR|未列|
|268|OSOPINION_TYPE|VARCHAR|类型|
|269|少数股东损益|DOUBLE|未列|
|270|少数股东损益同比增长|DOUBLE|未列|
|271|使用权资产累计摊销|DOUBLE|未列|
|272|使用权资产累计摊销同比增长|DOUBLE|未列|
|273|融出资金净减少额|VARCHAR|未列|
|274|代理买卖证券收到的现金净额|VARCHAR|买方相关|
|275|融出资金净增加额|VARCHAR|未列|
|276|代理买卖证券支付的现金净额|VARCHAR|买方相关|
|277|filename|VARCHAR|未列|

<a id="t85"></a>
## A股财务指标

目录键：`cn_financial_indicator`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_financial_indicator) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_financial_indicator)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|SECUCODE|VARCHAR|标的代码（带交易所后缀）|
|2|SECURITY_CODE|VARCHAR|标的代码|
|3|SECURITY_NAME_ABBR|VARCHAR|标的简称|
|4|ORG_CODE|VARCHAR|代码|
|5|ORG_TYPE|VARCHAR|类型|
|6|REPORT_DATE|VARCHAR|报告期|
|7|REPORT_TYPE|VARCHAR|类型|
|8|REPORT_DATE_NAME|VARCHAR|名称|
|9|SECURITY_TYPE_CODE|VARCHAR|代码|
|10|NOTICE_DATE|VARCHAR|公告日期|
|11|UPDATE_DATE|VARCHAR|更新日期|
|12|CURRENCY|VARCHAR|计价货币|
|13|EPSJB|DOUBLE|基本每股收益(元)|
|14|EPSKCJB|DOUBLE|扣非每股收益(元)|
|15|EPSXS|DOUBLE|稀释每股收益(元)|
|16|BPS|DOUBLE|每股净资产|
|17|MGZBGJ|DOUBLE|每股资本公积(元)|
|18|MGWFPLR|DOUBLE|每股未分配利润(元)|
|19|MGJYXJJE|DOUBLE|每股经营现金流(元)|
|20|TOTALOPERATEREVE|DOUBLE|营业总收入(元)|
|21|MLR|DOUBLE|毛利润(元)|
|22|PARENTNETPROFIT|DOUBLE|归属母公司净利润(元)|
|23|KCFJCXSYJLR|DOUBLE|扣非净利润(元)|
|24|TOTALOPERATEREVETZ|DOUBLE|营业总收入同比增长(%)|
|25|PARENTNETPROFITTZ|DOUBLE|归母净利润同比增长(%)|
|26|KCFJCXSYJLRTZ|DOUBLE|扣非净利润同比增长(%)|
|27|YYZSRGDHBZC|DOUBLE|营业总收入滚动环比增长(%)|
|28|NETPROFITRPHBZC|DOUBLE|归母净利润滚动环比增长(%)|
|29|KFJLRGDHBZC|DOUBLE|扣非净利润滚动环比增长(%)|
|30|ROEJQ|DOUBLE|净资产收益率(加权,%)|
|31|ROEKCJQ|DOUBLE|净资产收益率(扣非,加权,%)|
|32|ZZCJLL|DOUBLE|总资产净利率(%)|
|33|XSJLL|DOUBLE|销售净利率(%)|
|34|XSMLL|DOUBLE|销售毛利率(%)|
|35|YSZKYYSR|DOUBLE|预收账款/营业收入|
|36|XSJXLYYSR|DOUBLE|销售净现金流/营业收入|
|37|JYXJLYYSR|DOUBLE|经营净现金流/营业收入|
|38|TAXRATE|DOUBLE|实际税率(%)|
|39|LD|DOUBLE|流动比率|
|40|SD|DOUBLE|速动比率|
|41|XJLLB|DOUBLE|现金流量比率|
|42|ZCFZL|DOUBLE|资产负债率(%)|
|43|QYCS|DOUBLE|权益乘数|
|44|CQBL|DOUBLE|产权比率|
|45|ZZCZZTS|DOUBLE|总资产周转天数|
|46|CHZZTS|DOUBLE|存货周转天数|
|47|YSZKZZTS|DOUBLE|应收账款周转天数|
|48|TOAZZL|DOUBLE|总资产周转率(次)|
|49|CHZZL|DOUBLE|存货周转率(次)|
|50|YSZKZZL|DOUBLE|应收账款周转率(次)|
|51|TOTALDEPOSITS|DOUBLE|存款总额(银行)|
|52|GROSSLOANS|DOUBLE|贷款总额(银行)|
|53|LTDRR|DOUBLE|存贷款比例(银行)|
|54|NEWCAPITALADER|DOUBLE|资本充足率(银行,%)|
|55|HXYJBCZL|DOUBLE|核心一级资本充足率(银行,%)|
|56|NONPERLOAN|DOUBLE|不良贷款率(银行,%)|
|57|BLDKBBL|DOUBLE|不良贷款拨备覆盖率(银行,%)|
|58|NZBJE|DOUBLE|未列|
|59|TOTAL_ROI|DOUBLE|总投资收益率(保险,%)|
|60|NET_ROI|DOUBLE|净投资收益率(保险,%)|
|61|EARNED_PREMIUM|DOUBLE|已赚保费|
|62|COMPENSATE_EXPENSE|DOUBLE|赔付支出(保险)|
|63|SURRENDER_RATE_LIFE|DOUBLE|比率|
|64|SOLVENCY_AR|DOUBLE|偿付能力充足率(保险,%)|
|65|JZB|DOUBLE|净资本(券商)|
|66|JZC|DOUBLE|净资产(券商)|
|67|JZBJZC|DOUBLE|净资本/净资产(券商)|
|68|ZYGPGMJZC|DOUBLE|未列|
|69|ZYGDSYLZQJZB|DOUBLE|未列|
|70|YYFXZB|DOUBLE|未列|
|71|JJYWFXZB|DOUBLE|未列|
|72|ZQZYYWFXZB|DOUBLE|未列|
|73|ZQCXYWFXZB|DOUBLE|未列|
|74|RZRQYWFXZB|DOUBLE|未列|
|75|EPSJBTZ|DOUBLE|基本每股收益同比增长(%)|
|76|BPSTZ|DOUBLE|每股净资产同比增长(%)|
|77|MGZBGJTZ|DOUBLE|每股资本公积同比增长(%)|
|78|MGWFPLRTZ|DOUBLE|每股未分配利润同比增长(%)|
|79|MGJYXJJETZ|DOUBLE|每股经营现金流同比增长(%)|
|80|ROEJQTZ|DOUBLE|加权净资产收益率同比变动|
|81|ZZCJLLTZ|DOUBLE|总资产净利率同比变动|
|82|ZCFZLTZ|DOUBLE|资产负债率同比变动|
|83|REPORT_YEAR|VARCHAR|报告年度|
|84|ROIC|DOUBLE|投入资本回报率(%)|
|85|ROICTZ|DOUBLE|投入资本回报率同比变动|
|86|NBV_LIFE|DOUBLE|未列|
|87|NBV_RATE|DOUBLE|比率|
|88|NHJZ_CURRENT_AMT|DOUBLE|未列|
|89|DJD_TOI_YOY|DOUBLE|单季度营业总收入同比(%)|
|90|DJD_DPNP_YOY|DOUBLE|单季度归母净利润同比(%)|
|91|DJD_DEDUCTDPNP_YOY|DOUBLE|单季度扣非净利润同比(%)|
|92|DJD_TOI_QOQ|DOUBLE|单季度营业总收入环比(%)|
|93|DJD_DPNP_QOQ|DOUBLE|单季度归母净利润环比(%)|
|94|DJD_DEDUCTDPNP_QOQ|DOUBLE|单季度扣非净利润环比(%)|
|95|XSMLL_TB|DOUBLE|销售毛利率同比变动|
|96|PER_TOI|DOUBLE|未列|
|97|PER_OI|DOUBLE|未列|
|98|PER_EBIT|DOUBLE|未列|
|99|STAFF_NUM|DOUBLE|数量|
|100|AVG_TOI|DOUBLE|未列|
|101|AVG_NET_PROFIT|DOUBLE|平均净利润|
|102|PREPAID_ACCOUNTS_RATIO|DOUBLE|比率|
|103|ACCOUNTS_PAYABLE_TR|DOUBLE|应付账款周转率(次)|
|104|FIXED_ASSET_TR|DOUBLE|固定资产周转率(次)|
|105|CURRENT_ASSET_TR|DOUBLE|流动资产周转率(次)|
|106|PREPAID_ACCOUNTS_TDAYS|DOUBLE|预付账款周转天数|
|107|PAYABLE_TDAYS|DOUBLE|应付账款周转天数|
|108|OPERATE_CYCLE|DOUBLE|营业周期(天)|
|109|GUARD_SPEED_RATIO|DOUBLE|比率|
|110|CASH_RATIO|DOUBLE|比率|
|111|INTEREST_COVERAGE_RATIO|DOUBLE|比率|
|112|CA_TA|DOUBLE|流动资产/总资产|
|113|NCA_TA|DOUBLE|非流动资产/总资产|
|114|LIQUIDATION_RATIO|DOUBLE|比率|
|115|INTEREST_DEBT_RATIO|DOUBLE|比率|
|116|FC_LIABILITIES|DOUBLE|未列|
|117|FCFF_FORWARD|DOUBLE|未列|
|118|FCFF_BACK|DOUBLE|未列|
|119|SS_OI|DOUBLE|未列|
|120|SS_TA|DOUBLE|未列|
|121|NCO_OP|DOUBLE|未列|
|122|NCO_NETPROFIT|DOUBLE|经营现金流净额/净利润|
|123|NCO_FIXED|DOUBLE|未列|
|124|FIRST_ADEQUACY_RATIO|DOUBLE|比率|
|125|NET_INTEREST_SPREAD|DOUBLE|净利差(银行,%)|
|126|NET_INTEREST_MARGIN|DOUBLE|净息差(银行,%)|
|127|LOAN_ADVANCES|DOUBLE|发放贷款及垫款(银行)|
|128|NON_PERFORMING_LOAN|DOUBLE|不良贷款(银行)|
|129|OVERDUE_LOANS|DOUBLE|逾期贷款(银行)|
|130|LOAN_PROVISION_RATIO|DOUBLE|比率|
|131|REVENUE_RATIO|DOUBLE|比率|
|132|LIABILITY|DOUBLE|负债|
|133|CAPITAL_PROVISIONS_SUM|DOUBLE|未列|
|134|RISK_COVERAGE|DOUBLE|风险覆盖率(券商,%)|
|135|CAPITAL_LEVERAGE_RATIO|DOUBLE|比率|
|136|LIQUIDITY_COVERAGE_RATIO|DOUBLE|比率|
|137|NET_FUNDING_RATIO|DOUBLE|比率|
|138|NET_CAPITAL_LIABILITIES|DOUBLE|净资本/负债(券商)|
|139|NET_ASSETS_LIABILITIES|DOUBLE|净资产/负债(券商)|
|140|PROPRIETARY_CAPITAL|DOUBLE|未列|
|141|IS_BZ|VARCHAR|未列|

<a id="t86"></a>
## 股本结构(流通/总股本)

目录键：`cn_float_shares`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_float_shares) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_float_shares)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|ts|BIGINT|时间戳|
|3|trade_date|VARCHAR|交易日|
|4|close|DOUBLE|收盘价|
|5|total_shares|DOUBLE|公司总股本，单位：股。公司有多种股份类别时，此值不等于单一证券类别的流通股本。|
|6|float_shares|DOUBLE|该证券类别的已上市流通股本，单位：股。A 股取已上市流通 A 股，B 股取已上市流通 B 股；不以公司 A/B/H 股无限售合计代替。|
|7|free_float_shares|DOUBLE|自由流通股本，单位：股。来源未提供可靠值时为 NULL；B 股不以 A 股自由流通值代填。NULL 不等于 0。|

<a id="t87"></a>
## 基金重仓-个股汇总(持有基金家数/持股变化·季度)

目录键：`cn_fund_holdings/stock_fund_summary`；官方子目录：`stock_fund_summary`；[官网表项](https://qdc-data.com/library.html#cn_fund_holdings/stock_fund_summary) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_fund_holdings)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|seq_no|BIGINT|序号|
|2|symbol|VARCHAR|标的代码|
|3|name|VARCHAR|名称|
|4|fund_holder_count|BIGINT|持有基金家数|
|5|holding_shares|BIGINT|股本|
|6|holding_market_cap|DOUBLE|基金持股市值(元)|
|7|share_change|VARCHAR|持股变动(股)|
|8|share_change_value|BIGINT|持股变动比例|
|9|share_change_ratio|DOUBLE|比率|
|10|report_period|VARCHAR|报告期|
|11|ingested_at|TIMESTAMP|入库时间|

<a id="t88"></a>
## 基金持仓明细(单基金×重仓股·季度)

目录键：`cn_fund_holdings/fund_portfolio`；官方子目录：`fund_portfolio`；[官网表项](https://qdc-data.com/library.html#cn_fund_holdings/fund_portfolio) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_fund_holdings)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|fund_code|VARCHAR|代码|
|2|symbol|VARCHAR|标的代码|
|3|name|VARCHAR|名称|
|4|nav_ratio|DOUBLE|比率|
|5|shareholding|DOUBLE|持股数量(股)|
|6|holdings_market_value|DOUBLE|持股市值(元)|
|7|report_period|VARCHAR|报告期|
|8|ingested_at|TIMESTAMP|入库时间|

<a id="t89"></a>
## 上市公司管理层

目录键：`cn_governance/stk_managers`；官方子目录：`stk_managers`；[官网表项](https://qdc-data.com/library.html#cn_governance/stk_managers) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_governance)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|股票代码|
|2|ann_date|DATE|公告日|
|3|name|VARCHAR|姓名|
|4|gender|VARCHAR|性别 M/F|
|5|lev|VARCHAR|岗位类别(高管 / 董事会 / 监事会等)|
|6|title|VARCHAR|职务|
|7|edu|VARCHAR|学历|
|8|national|VARCHAR|国籍|
|9|birthday|DATE|出生日期|
|10|begin_date|DATE|上任日期|
|11|end_date|DATE|离任日期(在任为空)|

<a id="t90"></a>
## 管理层薪酬与持股

目录键：`cn_governance/stk_rewards`；官方子目录：`stk_rewards`；[官网表项](https://qdc-data.com/library.html#cn_governance/stk_rewards) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_governance)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|股票代码|
|2|ann_date|DATE|公告日|
|3|end_date|VARCHAR|报告期|
|4|name|VARCHAR|姓名|
|5|title|VARCHAR|职务|
|6|reward|DOUBLE|报酬(元)|
|7|hold_vol|DOUBLE|持股数(股)|

<a id="t91"></a>
## IPO 新股

目录键：`cn_governance/new_share`；官方子目录：`new_share`；[官网表项](https://qdc-data.com/library.html#cn_governance/new_share) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_governance)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|股票代码|
|2|sub_code|VARCHAR|申购代码|
|3|name|VARCHAR|名称|
|4|ipo_date|DATE|上网发行日|
|5|issue_date|DATE|上市日|
|6|amount|DOUBLE|发行总量(万股)|
|7|market_amount|DOUBLE|上网发行量(万股)|
|8|price|DOUBLE|发行价(元)|
|9|pe|DOUBLE|发行市盈率|
|10|limit_amount|DOUBLE|个人申购上限(万股)|
|11|funds|DOUBLE|募集资金(亿元)|
|12|ballot|DOUBLE|中签率(%)|

<a id="t92"></a>
## 机构调研

目录键：`cn_governance/stk_surv`；官方子目录：`stk_surv`；[官网表项](https://qdc-data.com/library.html#cn_governance/stk_surv) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_governance)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|股票代码|
|2|name|VARCHAR|股票名称|
|3|surv_date|DATE|调研日期|
|4|fund_visitors|VARCHAR|来访人员|
|5|rece_place|VARCHAR|接待地点|
|6|rece_mode|VARCHAR|接待方式|
|7|rece_org|VARCHAR|来访机构|
|8|org_type|VARCHAR|机构类型|
|9|comp_rece|VARCHAR|公司接待人员|

<a id="t93"></a>
## 券商月度金股

目录键：`cn_governance/broker_recommend`；官方子目录：`broker_recommend`；[官网表项](https://qdc-data.com/library.html#cn_governance/broker_recommend) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_governance)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|month|VARCHAR|月份 YYYYMM|
|2|broker|VARCHAR|券商|
|3|ts_code|VARCHAR|股票代码|
|4|name|VARCHAR|股票名称|

<a id="t94"></a>
## 上市及原发行记录关联（含特殊上市与历史代码）

目录键：`cn_governance/listing_identity`；官方子目录：`listing_identity`；[官网表项](https://qdc-data.com/library.html#cn_governance/listing_identity) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_governance)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|证券主表代码，如601727.XSHG；按本字段查询上市及原发行关联。|
|2|code6|VARCHAR|六位代码，保留前导零。|
|3|name|VARCHAR|证券主表名称。|
|4|market|VARCHAR|SH/SZ/BJ。|
|5|listing_date|DATE|证券主表现行上市起点；特殊情形可为重新上市或转板日期，北交所部分含新三板挂牌起点。不是网上发行日。|
|6|listing_type|VARCHAR|网上发行、换股吸收合并、分立上市、重新上市、转板、证券代码变更、北交所改码、B股或上游日期覆盖范围之外，按英文枚举区分。|
|7|ipo_record_status|VARCHAR|direct_ipo_available=同代码有原发行；original_ipo_available=原代码有原发行；no_online_ipo_for_this_listing=本次特殊上市无普通网上发行；outside_source_date_range=早于源2008-01-03起点；different_share_class=B股类别。|
|8|original_ipo_ts_code|VARCHAR|原发行事件在new_share.ts_code中的查询键；上游可能已将部分历史代码归一为现代码，不保证是发行当年的交易代码。无对应事件为NULL。|
|9|online_ipo_date|DATE|原网上发行日期，来自new_share.ipo_date；无对应事件为NULL，不填0或上市日。|
|10|original_ipo_listing_date|DATE|原发行事件上市日期，来自new_share.issue_date；与本次重新上市/转板的listing_date分开。|
|11|predecessor_symbols|VARCHAR|JSON数组形式的已核实承继或旧代码。只有代码连续性关系可用于同证券日成交匹配，仍须有真实有效成交；换股、分立关系不能当作相同证券。证券主表保留旧行时后续代码见explanation。|
|12|relation_date|DATE|已核实代码变更、重新上市或转板的对应生效/交易日；无可靠日期时为NULL。北交所映射不猜统一切码日期。|
|13|source_url|VARCHAR|上游字段定义或发行人/交易所/监管机构公告地址；多个来源以空格分隔。|
|14|explanation|VARCHAR|该证券的分类依据、查询方式及空值含义。|

<a id="t95"></a>
## 股东户数

目录键：`cn_holder_num`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_holder_num) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_holder_num)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|name|VARCHAR|名称|
|3|report_date|VARCHAR|报告期|
|4|shareholder_cnt_current|DOUBLE|数量|
|5|shareholder_cnt_prev|DOUBLE|数量|
|6|shareholder_cnt_change|DOUBLE|数量|
|7|shareholder_cnt_change_ratio|DOUBLE|比率|
|8|avg_holdings_market_value|DOUBLE|户均持股市值(元)|
|9|avg_holdings_shares|DOUBLE|股本|
|10|market_cap|DOUBLE|总市值|
|11|total_shares|DOUBLE|股本|
|12|capital_change|VARCHAR|股本变动|
|13|capital_change_reason|VARCHAR|股本变动原因|
|14|shareholder_cnt_ann_date|VARCHAR|数量|
|15|code_suffix|VARCHAR|代码后缀(交易所)|

<a id="t96"></a>
## 沪深港通持股明细(北向持 A 股 / 南向持港股,股 × 日)

目录键：`cn_hsgt/hk_hold`；官方子目录：`hk_hold`；[官网表项](https://qdc-data.com/library.html#cn_hsgt/hk_hold) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_hsgt)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|DATE|日期|
|2|ts_code|VARCHAR|标的代码(600000.SH / 000001.SZ / 00001.HK)|
|3|name|VARCHAR|名称|
|4|vol|DOUBLE|持股数量(股)|
|5|ratio|DOUBLE|持股占比(%)|
|6|exchange|VARCHAR|SH/SZ = 北向资金持有的 A 股;HK = 南向资金持有的港股|

<a id="t97"></a>
## 沪深港通每日资金(日)

目录键：`cn_hsgt/moneyflow_hsgt`；官方子目录：`moneyflow_hsgt`；[官网表项](https://qdc-data.com/library.html#cn_hsgt/moneyflow_hsgt) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_hsgt)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|DATE|日期|
|2|ggt_ss|DOUBLE|港股通(沪),百万元|
|3|ggt_sz|DOUBLE|港股通(深),百万元|
|4|hgt|DOUBLE|沪股通,百万元|
|5|sgt|DOUBLE|深股通,百万元|
|6|north_money|DOUBLE|北向合计,百万元|
|7|south_money|DOUBLE|南向合计,百万元|

<a id="t98"></a>
## 指数成分

目录键：`cn_index_cons`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_index_cons) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_index_cons)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|DATE|交易日|
|2|index_code|VARCHAR|代码|
|3|index_name|VARCHAR|名称|
|4|index_name_en|VARCHAR|名称|
|5|component_code|VARCHAR|代码|
|6|component_name|VARCHAR|名称|
|7|component_name_en|VARCHAR|名称|
|8|exchange|VARCHAR|交易所|
|9|exchange_name_en|VARCHAR|名称|
|10|weight|DOUBLE|权重|

<a id="t99"></a>
## 行业分类

目录键：`cn_industry_tdx`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_industry_tdx) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_industry_tdx)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|code6|VARCHAR|六位股票代码|
|3|market|VARCHAR|市场|
|4|tdx_code|VARCHAR|代码|
|5|l1_code|VARCHAR|代码|
|6|l1_name|VARCHAR|名称|
|7|l2_code|VARCHAR|代码|
|8|l2_name|VARCHAR|名称|
|9|l3_code|VARCHAR|代码|
|10|l3_name|VARCHAR|名称|
|11|sw_code|VARCHAR|代码|
|12|snapshot_date|DATE|日期|

<a id="t100"></a>
## 龙虎榜每日明细

目录键：`cn_lhb/detail`；官方子目录：`detail`；[官网表项](https://qdc-data.com/library.html#cn_lhb/detail) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_lhb)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|name|VARCHAR|名称|
|3|rank_date|VARCHAR|日期|
|4|comment|VARCHAR|解读|
|5|close|DOUBLE|收盘价|
|6|pct_chg|DOUBLE|涨跌幅|
|7|net_buy_amount|DOUBLE|龙虎榜净买额(元)|
|8|buy_amount|DOUBLE|买入成交额|
|9|sell_amount|DOUBLE|卖出成交额|
|10|turnover_amount|DOUBLE|成交额(元)|
|11|turnover_rate|DOUBLE|换手率|
|12|circulating_market_cap|DOUBLE|流通市值|
|13|listing_reason|VARCHAR|上榜原因|

<a id="t101"></a>
## 龙虎榜营业部席位明细

目录键：`cn_lhb/seat_detail`；官方子目录：`seat_detail`；[官网表项](https://qdc-data.com/library.html#cn_lhb/seat_detail) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_lhb)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|name|VARCHAR|名称|
|3|rank_date|VARCHAR|日期|
|4|direction|VARCHAR|买入/卖出方向|
|5|seq_no|INTEGER|序号|
|6|broker_branch_name|VARCHAR|名称|
|7|buy_amount|DOUBLE|买入成交额|
|8|buy_ratio|DOUBLE|比率|
|9|sell_amount|DOUBLE|卖出成交额|
|10|sell_ratio|DOUBLE|比率|
|11|net_amount|DOUBLE|净成交额|
|12|type|VARCHAR|类型|

<a id="t102"></a>
## 每日真实涨跌停价格

目录键：`cn_limit_flag/limits`；官方子目录：`limits`；[官网表项](https://qdc-data.com/library.html#cn_limit_flag/limits) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_limit_flag)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|交易日期|
|2|symbol|VARCHAR|规范证券代码|
|3|pre_close|DOUBLE|上游昨收参考价；按证券币种计价，A股为人民币元|
|4|up_limit|DOUBLE|有效涨停价；按证券币种计价，A股为人民币元|
|5|down_limit|DOUBLE|有效跌停价；按证券币种计价，A股为人民币元|
|6|raw_up_limit|DOUBLE|上游涨停价原值，包含原始特殊编码|
|7|raw_down_limit|DOUBLE|上游跌停价原值，包含原始特殊编码|
|8|limit_status|VARCHAR|finite=有效有限限价；finite_missing_reference=上下限有效、参考价缺失或为0；unlimited=已据交易规则确认不限价；unverified_special=特殊原值待确认；source_missing=源值缺失|
|9|source|VARCHAR|限价原始来源|
|10|fetched_at|TIMESTAMP WITH TIME ZONE|本批次采集时间，含时区|
|11|source_code|VARCHAR|上游原始证券代码|

<a id="t103"></a>
## 每日收盘及盘中触及状态

目录键：`cn_limit_flag/status`；官方子目录：`status`；[官网表项](https://qdc-data.com/library.html#cn_limit_flag/status) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_limit_flag)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|交易日期|
|2|symbol|VARCHAR|规范证券代码|
|3|trading_state|VARCHAR|traded=日线有成交；no_traded_daily_row=无匹配的有成交日线，不据此推断停牌|
|4|quote_consistency|VARCHAR|日线与限价核对状态；within_limits=相容；outside_limits=价格待核对；其他状态说明数据依据|
|5|close_limit_up|BOOLEAN|是否收盘涨停，true/false/null分别为是/否/无法判断|
|6|close_limit_down|BOOLEAN|是否收盘跌停，true/false/null分别为是/否/无法判断|
|7|touched_up|BOOLEAN|是否盘中触及涨停，true/false/null分别为是/否/无法判断|
|8|touched_down|BOOLEAN|是否盘中触及跌停，true/false/null分别为是/否/无法判断|
|9|pct_chg|DOUBLE|按源参考价计算的收盘涨跌幅，单位百分比|

<a id="t104"></a>
## 收盘涨跌停事件标记

目录键：`cn_limit_flag/flag`；官方子目录：`flag`；[官网表项](https://qdc-data.com/library.html#cn_limit_flag/flag) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_limit_flag)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|交易日期|
|2|symbol|VARCHAR|规范证券代码|
|3|pct_chg|DOUBLE|按源参考价计算的收盘涨跌幅，单位百分比|
|4|limit_up|INTEGER|收盘涨停事件标记，1=是、0=否，非价格|
|5|limit_down|INTEGER|收盘跌停事件标记，1=是、0=否，非价格|

<a id="t105"></a>
## 开盘啦·涨停打板清单

目录键：`cn_limit_sentiment/kpl_list`；官方子目录：`kpl_list`；[官网表项](https://qdc-data.com/library.html#cn_limit_sentiment/kpl_list) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_limit_sentiment)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|股票代码,形如 600519.SH|
|2|name|VARCHAR|股票名称|
|3|trade_date|DATE|交易日|
|4|lu_time|VARCHAR|首次涨停时间|
|5|last_time|VARCHAR|最后涨停时间|
|6|lu_desc|VARCHAR|涨停原因|
|7|tag|VARCHAR|榜单类别(涨停 / 炸板 / 跌停等)|
|8|theme|VARCHAR|所属题材|
|9|net_change|DOUBLE|主力净额(元)|
|10|status|VARCHAR|连板状态(首板 / 2连板 …)|
|11|limit_order|DOUBLE|封单额(元)|
|12|amount|DOUBLE|成交额(元)|
|13|turnover_rate|DOUBLE|换手率(%)|
|14|free_float|DOUBLE|实际流通市值(元)|
|15|lu_limit_order|DOUBLE|最大封单额(元)|

<a id="t106"></a>
## 开盘啦·题材概念

目录键：`cn_limit_sentiment/kpl_concept`；官方子目录：`kpl_concept`；[官网表项](https://qdc-data.com/library.html#cn_limit_sentiment/kpl_concept) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_limit_sentiment)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|DATE|交易日|
|2|ts_code|VARCHAR|题材代码,形如 000242.KP|
|3|name|VARCHAR|题材名称|
|4|z_t_num|BIGINT|当日涨停家数|
|5|up_num|BIGINT|排名上升位数|

<a id="t107"></a>
## 游资名录

目录键：`cn_limit_sentiment/hm_list`；官方子目录：`hm_list`；[官网表项](https://qdc-data.com/library.html#cn_limit_sentiment/hm_list) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_limit_sentiment)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|name|VARCHAR|游资名称|
|2|desc|VARCHAR|简介|
|3|orgs|VARCHAR|关联营业部(JSON 数组)|

<a id="t108"></a>
## 游资每日交易明细

目录键：`cn_limit_sentiment/hm_detail`；官方子目录：`hm_detail`；[官网表项](https://qdc-data.com/library.html#cn_limit_sentiment/hm_detail) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_limit_sentiment)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|DATE|交易日|
|2|ts_code|VARCHAR|股票代码|
|3|ts_name|VARCHAR|股票名称|
|4|buy_amount|DOUBLE|买入金额(元)|
|5|sell_amount|DOUBLE|卖出金额(元)|
|6|net_amount|DOUBLE|净买入(元)|
|7|hm_name|VARCHAR|游资名称|
|8|hm_orgs|VARCHAR|营业部|

<a id="t109"></a>
## 开盘啦题材历史成分

目录键：`cn_limit_sentiment/kpl_concept_cons`；官方子目录：`kpl_concept_cons`；[官网表项](https://qdc-data.com/library.html#cn_limit_sentiment/kpl_concept_cons) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_limit_sentiment)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|开盘啦题材代码，如 000013.KP|
|2|name|VARCHAR|开盘啦题材名称|
|3|con_name|VARCHAR|成分股票名称|
|4|con_code|VARCHAR|成分股票代码（.SH/.SZ/.BJ）；北交所 2026-07-28 以前部分为旧代码，换算见须知|
|5|trade_date|DATE|交易日；D 日名单反映 D 日收盘后的状态，回测第 T 日用 T−1 日及以前|
|6|desc|VARCHAR|来源描述，源未提供时为空|
|7|hot_num|BIGINT|开盘啦人气值，按股票给出；补齐的行为空|

<a id="t110"></a>
## 涨停板

目录键：`cn_limitupdown_1d`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_limitupdown_1d) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_limitupdown_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|name|VARCHAR|名称|
|3|trade_date|DATE|交易日|
|4|limit_up_time|VARCHAR|首次封板时间（HH:MM:SS）|
|5|limit_down_time|VARCHAR|跌停时间（HH:MM:SS）|
|6|board_start_time|VARCHAR|开板时间（HH:MM:SS）|
|7|last_limit_up_time|VARCHAR|最后封板时间（HH:MM:SS）|
|8|tag|VARCHAR|类别标签（涨停、自然涨停、跌停、炸板、竞价等）；同日多个标签以 &#124; 连接|
|9|sector|VARCHAR|所属题材|
|10|main_net_amount|DOUBLE|主力净额(元)|
|11|auction_amount|DOUBLE|竞价成交额(元)|
|12|limit_up_streak|VARCHAR|连板数|
|13|auction_net_amount|DOUBLE|竞价净额(元)|
|14|auction_turnover_rate|DOUBLE|比率|
|15|limit_up_buy_amount|DOUBLE|封单额(元)|
|16|pct_chg|DOUBLE|全天涨跌幅（%）|
|17|auction_chg|DOUBLE|竞价涨幅(%)|
|18|real_time_change|DOUBLE|盘中涨跌|
|19|order_block|DOUBLE|封单金额（元）|
|20|amount|DOUBLE|全天成交额（元），与竞价成交额分列|
|21|turnover_rate|DOUBLE|换手率|
|22|actual_circulation|DOUBLE|实际流通市值（元，开盘啦口径），与普通流通市值口径不同|
|23|max_blocked_orders|BIGINT|最大封单额(元)|
|24|open_times|BIGINT|开板次数（当日封板后被打开的次数）|

<a id="t111"></a>
## 主力资金流(五档)

目录键：`cn_mainflow_1d`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_mainflow_1d) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_mainflow_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|VARCHAR|交易日|
|2|symbol|VARCHAR|标的代码|
|3|name|VARCHAR|名称|
|4|pct_chg|DOUBLE|当日涨跌幅(%)|
|5|last_price|DOUBLE|当日收盘价(元，不复权)|
|6|today_main_net_inflow|DOUBLE|主力净流入(万元)|
|7|today_main_net_inflow_ratio|DOUBLE|主力净流入占比(%，1表示1%)|
|8|today_mega_order_net_inflow|DOUBLE|超大单净流入(万元)|
|9|today_mega_order_net_inflow_ratio|DOUBLE|超大单净流入占比(%，1表示1%)|
|10|today_large_order_net_inflow|DOUBLE|大单净流入(万元)|
|11|today_large_order_net_inflow_ratio|DOUBLE|大单净流入占比(%，1表示1%)|
|12|today_mid_order_net_inflow|DOUBLE|中单净流入(万元)|
|13|today_mid_order_net_inflow_ratio|DOUBLE|中单净流入占比(%，1表示1%)|
|14|today_small_order_net_inflow|DOUBLE|小单净流入(万元)|
|15|today_small_order_net_inflow_ratio|DOUBLE|小单净流入占比(%，1表示1%)|

<a id="t112"></a>
## 融资融券明细(逐股每日)

目录键：`cn_margin/margin_detail`；官方子目录：`margin_detail`；[官网表项](https://qdc-data.com/library.html#cn_margin/margin_detail) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_margin)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|VARCHAR|交易日|
|2|exchange|VARCHAR|交易所|
|3|symbol|VARCHAR|标的代码|
|4|name|VARCHAR|名称|
|5|margin_balance|DOUBLE|融资余额(元)|
|6|margin_buy_amount|DOUBLE|融资买入额(元)|
|7|margin_repay_amount|DOUBLE|融资偿还额(元)|
|8|short_sell_qty|DOUBLE|融券余量(股)|
|9|short_sell_sell_qty|DOUBLE|融券卖出量(股)|
|10|short_sell_repay_qty|DOUBLE|融券偿还量(股)|
|11|short_sell_balance|DOUBLE|融券余额(元)|
|12|margin_total_balance|DOUBLE|融资融券余额(元)|

<a id="t113"></a>
## 融资融券交易汇总(按交易所·每日·tushare)

目录键：`cn_margin/margin`；官方子目录：`margin`；[官网表项](https://qdc-data.com/library.html#cn_margin/margin) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_margin)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|DATE|交易日|
|2|exchange_id|VARCHAR|交易所:SSE=上交所,SZSE=深交所,BSE=北交所(2023-02-13 起)|
|3|rzye|DOUBLE|融资余额(元)|
|4|rzmre|DOUBLE|融资买入额(元)|
|5|rzche|DOUBLE|融资偿还额(元)|
|6|rqye|DOUBLE|融券余额(元)|
|7|rqmcl|DOUBLE|融券卖出量(股/份/手)|
|8|rzrqye|DOUBLE|融资融券余额(元)|
|9|rqyl|DOUBLE|融券余量(股/份/手)|

<a id="t114"></a>
## ETF期权日线(含希腊字母)

目录键：`cn_opt_etf_1d`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_opt_etf_1d) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_opt_etf_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|日期|
|2|exchange|VARCHAR|交易所|
|3|underlying|VARCHAR|标的|
|4|security_id|VARCHAR|交易所合约编码(8 位数字,如 10012535;同一合约终身不变,可用来跨日对齐)|
|5|contract|VARCHAR|合约代码|
|6|symbol|VARCHAR|标的代码|
|7|cp|VARCHAR|认购/认沽(C/P)|
|8|exercise_price|DOUBLE|行权价|
|9|per_unit|DOUBLE|合约单位(每张期权对应的标的份数,如 10000)|
|10|open|DOUBLE|开盘价|
|11|high|DOUBLE|最高价|
|12|low|DOUBLE|最低价|
|13|close|DOUBLE|收盘价|
|14|settle|DOUBLE|结算价|
|15|pre_settle|DOUBLE|前结算价(上一交易日结算价)|
|16|volume|DOUBLE|成交量|
|17|amount|DOUBLE|成交额(元)|
|18|oi|DOUBLE|持仓量(张)|
|19|delta|DOUBLE|Delta|
|20|gamma|DOUBLE|Gamma|
|21|vega|DOUBLE|Vega|
|22|theta|DOUBLE|Theta|
|23|rho|DOUBLE|Rho|
|24|iv|DOUBLE|隐含波动率|

<a id="t115"></a>
## 股指期权日线

目录键：`cn_opt_index_1d`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_opt_index_1d) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_opt_index_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|日期|
|2|exchange|VARCHAR|交易所|
|3|variety|VARCHAR|品种代码|
|4|contract|VARCHAR|合约代码|
|5|cp|VARCHAR|认购/认沽(C/P)|
|6|underlying|VARCHAR|标的|
|7|open|DOUBLE|开盘价|
|8|high|DOUBLE|最高价|
|9|low|DOUBLE|最低价|
|10|close|DOUBLE|收盘价|
|11|settle|DOUBLE|结算价|
|12|prev_settle|DOUBLE|前结算价|
|13|volume|BIGINT|成交量|
|14|amount|DOUBLE|成交额|
|15|oi|BIGINT|持仓量|
|16|oi_change|DOUBLE|持仓量变化|
|17|delta|DOUBLE|Delta|
|18|gamma|DOUBLE|Gamma|
|19|vega|DOUBLE|Vega|
|20|theta|DOUBLE|Theta|
|21|rho|DOUBLE|Rho|
|22|iv|DOUBLE|隐含波动率|

<a id="t116"></a>
## 限售解禁明细(前瞻日程)

目录键：`cn_restricted_release/restricted`；官方子目录：`restricted`；[官网表项](https://qdc-data.com/library.html#cn_restricted_release/restricted) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_restricted_release)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|seq_no|BIGINT|序号|
|2|symbol|VARCHAR|标的代码|
|3|name|VARCHAR|名称|
|4|unlock_date|DATE|日期|
|5|restricted_share_type|VARCHAR|股本|
|6|unlock_quantity|DOUBLE|解禁数量(股)|
|7|actual_unlocked_shares|DOUBLE|股本|
|8|actual_unlocked_market_cap|DOUBLE|实际解禁市值(元)|
|9|pre_unlock_market_cap_ratio|DOUBLE|比率|
|10|pre_unlock_prev_close|DOUBLE|解禁前一日收盘价|
|11|pre_unlock_20d_change|DOUBLE|解禁前 20 日涨跌幅(%)|
|12|post_unlock_20d_change|DOUBLE|解禁后 20 日涨跌幅(%)|

<a id="t117"></a>
## 限售解禁·逐股东明细(tushare,含未来一年解禁日程)

目录键：`cn_restricted_release/share_float`；官方子目录：`share_float`；[官网表项](https://qdc-data.com/library.html#cn_restricted_release/share_float) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_restricted_release)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|股票代码,形如 600519.SH|
|2|ann_date|DATE|公告日|
|3|float_date|DATE|解禁日(含未来一年的解禁日程)|
|4|float_share|DOUBLE|该股东本次解禁股数(股)|
|5|float_ratio|DOUBLE|占总股本比例(%)|
|6|holder_name|VARCHAR|股东名称|
|7|share_type|VARCHAR|限售股类型|

<a id="t118"></a>
## 主营构成/营收分部

目录键：`cn_revenue_segment`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_revenue_segment) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_revenue_segment)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|report_date|VARCHAR|报告期|
|3|category_type|VARCHAR|类型|
|4|main_business_composition|VARCHAR|主营构成项目(产品/行业/地区)|
|5|operating_revenue|DOUBLE|营业收入(元)|
|6|revenue_ratio|DOUBLE|比率|
|7|operating_cost|DOUBLE|营业成本(元)|
|8|cost_ratio|DOUBLE|比率|
|9|operating_profit|DOUBLE|毛利(元)|
|10|profit_ratio|DOUBLE|比率|
|11|gross_margin|DOUBLE|毛利率|

<a id="t119"></a>
## ST戴帽摘帽区间

目录键：`cn_st`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_st) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_st)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|标的代码|
|2|st_start|DATE|戴帽日期|
|3|st_end|DATE|摘帽日期(空=仍为 ST)|
|4|source|VARCHAR|数据来源|

<a id="t120"></a>
## 停复牌记录

目录键：`cn_suspend`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_suspend) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_suspend)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ts_code|VARCHAR|标的代码|
|2|suspend_date|DATE|日期|
|3|resume_date|DATE|日期|
|4|source|VARCHAR|数据来源|

<a id="t121"></a>
## 申万行业指数日行情(524个指数:一级31/二级131/三级336/市场表征9/风格17)

目录键：`cn_sw_index/index_daily`；官方子目录：`index_daily`；[官网表项](https://qdc-data.com/library.html#cn_sw_index/index_daily) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_sw_index)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_day|DATE|交易日|
|2|index_code|VARCHAR|代码|
|3|index_name|VARCHAR|名称|
|4|index_type|VARCHAR|类型|
|5|open|DOUBLE|开盘价|
|6|high|DOUBLE|最高价|
|7|low|DOUBLE|最低价|
|8|close|DOUBLE|收盘价|
|9|change_pt|DOUBLE|涨跌点数|
|10|pct_chg|DOUBLE|涨跌幅|
|11|volume|DOUBLE|成交量|
|12|amount|DOUBLE|成交额|

<a id="t122"></a>
## 申万行业指数日频估值(市盈率/市净率/股息率/换手率/流通市值/成交额占比)

目录键：`cn_sw_index/index_valuation`；官方子目录：`index_valuation`；[官网表项](https://qdc-data.com/library.html#cn_sw_index/index_valuation) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_sw_index)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_day|DATE|交易日|
|2|index_code|VARCHAR|代码|
|3|index_name|VARCHAR|名称|
|4|index_type|VARCHAR|类型|
|5|close|DOUBLE|收盘价|
|6|volume|DOUBLE|成交量|
|7|pct_chg|DOUBLE|涨跌幅|
|8|turnover_rate|DOUBLE|换手率|
|9|pe|DOUBLE|市盈率|
|10|pb|DOUBLE|市净率|
|11|mean_price|DOUBLE|指数成分平均股价|
|12|amount_ratio|DOUBLE|比率|
|13|float_mv|DOUBLE|市值|
|14|avg_float_mv|DOUBLE|市值|
|15|dividend_yield|DOUBLE|股息率(%)|

<a id="t123"></a>
## 申万指数成分股快照(逐次累积·只在成分变动时追加新快照)

目录键：`cn_sw_index/index_member`；官方子目录：`index_member`；[官网表项](https://qdc-data.com/library.html#cn_sw_index/index_member) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_sw_index)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|snapshot_date|DATE|日期|
|2|index_code|VARCHAR|代码|
|3|index_name|VARCHAR|名称|
|4|index_type|VARCHAR|类型|
|5|stock_code|VARCHAR|股票代码|
|6|symbol|VARCHAR|标的代码|
|7|stock_name|VARCHAR|名称|
|8|weight|DOUBLE|权重|
|9|included_date|VARCHAR|日期|

<a id="t124"></a>
## 申万指数名录与层级(三级→二级→一级的从属关系)

目录键：`cn_sw_index/index_info`；官方子目录：`index_info`；[官网表项](https://qdc-data.com/library.html#cn_sw_index/index_info) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_sw_index)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|index_code|VARCHAR|代码|
|2|index_name|VARCHAR|名称|
|3|index_type|VARCHAR|类型|
|4|l1_code|VARCHAR|代码|
|5|l1_name|VARCHAR|名称|
|6|l2_code|VARCHAR|代码|
|7|l2_name|VARCHAR|名称|

<a id="t125"></a>
## 申万行业成分历史变迁(带入选日期+剔除日期·可还原任意时点成分)

目录键：`cn_sw_index/index_member_history`；官方子目录：`index_member_history`；[官网表项](https://qdc-data.com/library.html#cn_sw_index/index_member_history) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_sw_index)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|l1_code|VARCHAR|代码|
|2|l1_name|VARCHAR|名称|
|3|l2_code|VARCHAR|代码|
|4|l2_name|VARCHAR|名称|
|5|l3_code|VARCHAR|代码|
|6|l3_name|VARCHAR|名称|
|7|ts_code|VARCHAR|标的代码|
|8|name|VARCHAR|名称|
|9|in_date|VARCHAR|日期|
|10|out_date|VARCHAR|日期|
|11|is_new|VARCHAR|是否最新成分(1=是)|
|12|symbol|VARCHAR|标的代码|

<a id="t126"></a>
## ★技术指标(不复权)

目录键：`cn_tech_calc`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_tech_calc) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_tech_calc)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|d|TIMESTAMP|日期|
|3|close|DOUBLE|收盘价|
|4|MA_5|DOUBLE|5 日均线|
|5|MA_10|DOUBLE|10 日均线|
|6|MA_20|DOUBLE|20 日均线|
|7|MA_30|DOUBLE|30 日均线|
|8|MA_60|DOUBLE|60 日均线|
|9|MACD_DIF|DOUBLE|MACD 的 DIF 线|
|10|MACD_DEA|DOUBLE|MACD 的 DEA 线|
|11|MACD|DOUBLE|MACD 柱|
|12|KDJ_K|DOUBLE|KDJ 的 K 值|
|13|KDJ_D|DOUBLE|KDJ 的 D 值|
|14|KDJ_J|DOUBLE|KDJ 的 J 值|
|15|RSI_6|DOUBLE|6 日 RSI|
|16|RSI_12|DOUBLE|12 日 RSI|
|17|RSI_24|DOUBLE|24 日 RSI|
|18|BOLL_MID|DOUBLE|布林线中轨|
|19|BOLL_UP|DOUBLE|布林线上轨|
|20|BOLL_DN|DOUBLE|布林线下轨|
|21|pct_chg|DOUBLE|涨跌幅|
|22|amplitude|DOUBLE|振幅|
|23|vol_ratio|DOUBLE|比率|

<a id="t127"></a>
## 东方财富个股人气榜(每日Top100快照)

目录键：`cn_theme_heat/em_hot_rank`；官方子目录：`em_hot_rank`；[官网表项](https://qdc-data.com/library.html#cn_theme_heat/em_hot_rank) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_theme_heat)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|snap_date|VARCHAR|日期|
|2|current_rank|BIGINT|当前排名|
|3|symbol|VARCHAR|标的代码|
|4|name|VARCHAR|名称|
|5|last_price|DOUBLE|最新价|
|6|change|DOUBLE|涨跌额|
|7|pct_chg|DOUBLE|涨跌幅|

<a id="t128"></a>
## 东方财富人气飙升榜(每日Top100快照)

目录键：`cn_theme_heat/em_hot_up`；官方子目录：`em_hot_up`；[官网表项](https://qdc-data.com/library.html#cn_theme_heat/em_hot_up) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_theme_heat)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|snap_date|VARCHAR|日期|
|2|rank_change|BIGINT|排名变化|
|3|current_rank|BIGINT|当前排名|
|4|symbol|VARCHAR|标的代码|
|5|name|VARCHAR|名称|
|6|last_price|DOUBLE|最新价|
|7|change|DOUBLE|涨跌额|
|8|pct_chg|DOUBLE|涨跌幅|

<a id="t129"></a>
## 东方财富个股题材关键词热度(热门股每日快照)

目录键：`cn_theme_heat/em_keyword`；官方子目录：`em_keyword`；[官网表项](https://qdc-data.com/library.html#cn_theme_heat/em_keyword) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_theme_heat)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|snap_time|VARCHAR|时间|
|2|symbol|VARCHAR|标的代码|
|3|concept_name|VARCHAR|名称|
|4|concept_code|VARCHAR|代码|
|5|heat|BIGINT|人气值|
|6|snap_date|VARCHAR|日期|

<a id="t130"></a>
## 同花顺概念板块名录(每日快照)

目录键：`cn_theme_heat/ths_concept`；官方子目录：`ths_concept`；[官网表项](https://qdc-data.com/library.html#cn_theme_heat/ths_concept) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_theme_heat)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|snap_date|VARCHAR|日期|
|2|name|VARCHAR|名称|
|3|code|BIGINT|标的代码|

<a id="t131"></a>
## 东方财富个股人气值明细(新晋/铁杆粉丝·热门股每日快照)

目录键：`cn_theme_heat/em_hot_detail`；官方子目录：`em_hot_detail`；[官网表项](https://qdc-data.com/library.html#cn_theme_heat/em_hot_detail) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_theme_heat)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|VARCHAR|交易日|
|2|rank|BIGINT|排名|
|3|symbol|VARCHAR|标的代码|
|4|new_fans|DOUBLE|新晋粉丝占比|
|5|hardcore_fans|DOUBLE|铁杆粉丝占比|
|6|code|VARCHAR|标的代码|
|7|snap_date|VARCHAR|日期|

<a id="t132"></a>
## 东方财富概念题材板块排行(涨跌/换手/领涨·每日快照)

目录键：`cn_theme_heat/em_concept_board`；官方子目录：`em_concept_board`；[官网表项](https://qdc-data.com/library.html#cn_theme_heat/em_concept_board) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_theme_heat)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|snap_date|VARCHAR|日期|
|2|rank|BIGINT|排名|
|3|sector_name|VARCHAR|名称|
|4|sector_code|VARCHAR|代码|
|5|last_price|DOUBLE|最新价|
|6|change|DOUBLE|涨跌额|
|7|pct_chg|DOUBLE|涨跌幅|
|8|market_cap|BIGINT|总市值|
|9|turnover_rate|DOUBLE|换手率|
|10|up_count|BIGINT|上涨家数|
|11|down_count|BIGINT|下跌家数|
|12|leading_stock|VARCHAR|领涨股|
|13|leading_stock_chg|DOUBLE|领涨股涨跌幅(%)|

<a id="t133"></a>
## 10档逐笔 Tick L2(网盘5T) · A股逐笔十档行情

目录键：`cn_tick_l2`；官方子目录：`(网盘交付,目录见网盘内说明)`；[官网表项](https://qdc-data.com/library.html#cn_tick_l2) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_tick_l2)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|证券代码|VARCHAR|原件带后缀的证券代码；历史个别后缀有误标，按六位交易所代码核对证券身份|
|2|交易所代码|VARCHAR|不带后缀的六位代码,如 600519|
|3|自然日|INTEGER|交易日,整数 YYYYMMDD,如 20260612|
|4|时间|INTEGER|时间戳,整数,格式 HHMMSSmmm(时分秒+毫秒位,实际精度 10 毫秒,末位都是 0)。例:93000110 = 09:30:00.110|
|5|成交价|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。本次快照区间内的最新成交价;集合竞价前为 0|
|6|成交量|INTEGER|本次快照区间内的成交量,单位股|
|7|成交额|INTEGER|本次快照区间内的成交额,单位元|
|8|成交笔数|INTEGER|本次快照区间内的成交笔数|
|9|IOPV|VARCHAR|基金份额参考净值。深市 ETF 有值;股票恒为 0;沪市 ETF 自 2026 年 6 月起为 0(上交所改为单独发布 IOPV)|
|10|成交标志|VARCHAR|交易所原始成交标志字段;股票快照中多为空|
|11|BS标志|VARCHAR|交易所原始买卖标志字段;股票快照中多为空,买卖方向请以逐笔成交表的 BS标志 为准|
|12|当日累计成交量|INTEGER|自当日开盘起的累计成交量,单位股|
|13|当日成交额|INTEGER|自当日开盘起的累计成交额,单位元|
|14|最高价|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。当日截至本快照的最高价|
|15|最低价|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。当日截至本快照的最低价|
|16|开盘价|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元|
|17|前收盘|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。昨收盘价。判涨跌停时拿它当基准|
|18|申卖价1|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。卖 1 档申报价|
|19|申卖价2|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。卖 2 档申报价|
|20|申卖价3|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。卖 3 档申报价|
|21|申卖价4|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。卖 4 档申报价|
|22|申卖价5|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。卖 5 档申报价|
|23|申卖价6|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。卖 6 档申报价|
|24|申卖价7|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。卖 7 档申报价|
|25|申卖价8|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。卖 8 档申报价|
|26|申卖价9|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。卖 9 档申报价|
|27|申卖价10|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。卖 10 档申报价|
|28|申卖量1|INTEGER|申报数量,单位股。卖 1 档申报量|
|29|申卖量2|INTEGER|申报数量,单位股。卖 2 档申报量|
|30|申卖量3|INTEGER|申报数量,单位股。卖 3 档申报量|
|31|申卖量4|INTEGER|申报数量,单位股。卖 4 档申报量|
|32|申卖量5|INTEGER|申报数量,单位股。卖 5 档申报量|
|33|申卖量6|INTEGER|申报数量,单位股。卖 6 档申报量|
|34|申卖量7|INTEGER|申报数量,单位股。卖 7 档申报量|
|35|申卖量8|INTEGER|申报数量,单位股。卖 8 档申报量|
|36|申卖量9|INTEGER|申报数量,单位股。卖 9 档申报量|
|37|申卖量10|INTEGER|申报数量,单位股。卖 10 档申报量|
|38|申买价1|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。买 1 档申报价|
|39|申买价2|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。买 2 档申报价|
|40|申买价3|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。买 3 档申报价|
|41|申买价4|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。买 4 档申报价|
|42|申买价5|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。买 5 档申报价|
|43|申买价6|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。买 6 档申报价|
|44|申买价7|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。买 7 档申报价|
|45|申买价8|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。买 8 档申报价|
|46|申买价9|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。买 9 档申报价|
|47|申买价10|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。买 10 档申报价|
|48|申买量1|INTEGER|申报数量,单位股。买 1 档申报量|
|49|申买量2|INTEGER|申报数量,单位股。买 2 档申报量|
|50|申买量3|INTEGER|申报数量,单位股。买 3 档申报量|
|51|申买量4|INTEGER|申报数量,单位股。买 4 档申报量|
|52|申买量5|INTEGER|申报数量,单位股。买 5 档申报量|
|53|申买量6|INTEGER|申报数量,单位股。买 6 档申报量|
|54|申买量7|INTEGER|申报数量,单位股。买 7 档申报量|
|55|申买量8|INTEGER|申报数量,单位股。买 8 档申报量|
|56|申买量9|INTEGER|申报数量,单位股。买 9 档申报量|
|57|申买量10|INTEGER|申报数量,单位股。买 10 档申报量|
|58|加权平均叫卖价|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。全部卖方申报的加权平均价|
|59|加权平均叫买价|INTEGER|价格字段一律为【整数,单位万分之一元】,除以 10000 才是元。例:12790000 = 1279.00 元。全部买方申报的加权平均价|
|60|叫卖总量|INTEGER|申报数量,单位股。全部卖方申报的总量|
|61|叫买总量|INTEGER|申报数量,单位股。全部买方申报的总量|
|62|不加权指数|INTEGER|指数品种专用;股票恒为 0|
|63|品种总数|INTEGER|指数品种专用(成分股只数);股票恒为 0|
|64|上涨品种数|INTEGER|指数品种专用;股票恒为 0|
|65|下跌品种数|INTEGER|指数品种专用;股票恒为 0|
|66|持平品种数|INTEGER|指数品种专用;股票恒为 0|

<a id="t134"></a>
## 十大股东

目录键：`cn_top_holders/top10`；官方子目录：`top10`；[官网表项](https://qdc-data.com/library.html#cn_top_holders/top10) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_top_holders)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|seq_no|BIGINT|序号|
|2|shareholder_name|VARCHAR|名称|
|3|shareholder_type|VARCHAR|类型|
|4|symbol|VARCHAR|标的代码|
|5|name|VARCHAR|名称|
|6|report_date|DATE|报告期|
|7|end_holding_qty|DOUBLE|期末持股数量|
|8|end_holding_qty_change|DOUBLE|期末持股数量变动|
|9|end_holding_qty_change_ratio|DOUBLE|比率|
|10|end_holding_change|VARCHAR|持股变动类型|
|11|end_holding_market_cap|DOUBLE|期末持股市值|
|12|announce_date|DATE|日期|
|13|shareholder_rank|DOUBLE|股东名次|
|14|report_period|VARCHAR|报告期|

<a id="t135"></a>
## 十大流通股东

目录键：`cn_top_holders/free_top10`；官方子目录：`free_top10`；[官网表项](https://qdc-data.com/library.html#cn_top_holders/free_top10) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_top_holders)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|seq_no|BIGINT|序号|
|2|shareholder_name|VARCHAR|名称|
|3|shareholder_type|VARCHAR|类型|
|4|symbol|VARCHAR|标的代码|
|5|name|VARCHAR|名称|
|6|report_date|DATE|报告期|
|7|end_holding_qty|BIGINT|期末持股数量|
|8|end_holding_qty_change|DOUBLE|期末持股数量变动|
|9|end_holding_qty_change_ratio|DOUBLE|比率|
|10|end_holding_change|VARCHAR|持股变动类型|
|11|end_holding_market_cap|DOUBLE|期末持股市值|
|12|announce_date|DATE|日期|
|13|report_period|VARCHAR|报告期|

<a id="t136"></a>
## 日级估值

目录键：`cn_valuation_1d`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_valuation_1d) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_valuation_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|trade_date|VARCHAR|交易日|
|2|symbol|VARCHAR|证券代码，如600519.XSHG；沪深京股票，历史覆盖依标的而异|
|3|close|DOUBLE|当日收盘价；A股为元/股，B股按交易市场报价币种|
|4|market_cap|DOUBLE|总市值；A股单位元|
|5|circulating_market_cap|DOUBLE|流通市值；A股单位元|
|6|total_shares|DOUBLE|总股本（股）|
|7|circulating_shares|DOUBLE|流通股本（股）|
|8|pe_ttm|DOUBLE|总市值÷归母净利润TTM（倍）|
|9|pe_static|DOUBLE|总市值÷最新一期累计归母净利润年化值（倍）|
|10|pb|DOUBLE|总市值÷最新一期归母净资产（倍）|
|11|ps_ttm|DOUBLE|总市值÷营业总收入TTM（倍）|
|12|PEG|DOUBLE|市盈率TTM÷最新一期累计归母净利润同比增长率（百分数）；利润非正、增长缺失或为0时为空|
|13|pcf|DOUBLE|总市值÷经营活动现金流净额TTM（倍）|
|14|pe_latest_yr|DOUBLE|市盈率(最新年报)（倍）|
|15|pe_annualized_q1|DOUBLE|市盈率(一季报年化)（倍）|
|16|pe_annualized_mid|DOUBLE|市盈率(中报年化)（倍）|
|17|pe_annualized_q3|DOUBLE|市盈率(三季报年化)（倍）|
|18|pe_ttm_excl_nonrecurring|DOUBLE|市盈率(TTM,扣非)（倍）|
|19|pe_latest_yr_excl_nonrec|DOUBLE|市盈率(最新年报,扣非)（倍）|
|20|pe_mrq_excl_nonrec|DOUBLE|总市值÷最新一期累计扣非归母净利润年化值（倍）|
|21|pe_annualized_q1_excl_nonrecurring|DOUBLE|市盈率(一季报年化,扣非)（倍）|
|22|pe_annualized_mid_excl_nonrec|DOUBLE|市盈率(中报年化,扣非)（倍）|
|23|pe_annualized_q3_excl_nonrec|DOUBLE|市盈率(三季报年化,扣非)（倍）|
|24|pb_lyr|DOUBLE|市净率(最新年报)（倍）|
|25|pb_excl_other_equity_lyr|DOUBLE|市净率(扣除其他权益工具,最新年报)（倍）|
|26|pb_excl_other_equity_mrq|DOUBLE|市净率(扣除其他权益工具,最新一期)（倍）|
|27|pcf_cash_flow|DOUBLE|总市值÷现金及现金等价物净增加额TTM（倍）|
|28|pcf_operating_cash_flow_1|DOUBLE|与pcf相同的经营现金流市现率字段（倍）|
|29|pcf_cash_flow_1|DOUBLE|与pcf_cash_flow相同的现金净流量市现率字段（倍）|
|30|ps_latest_yr|DOUBLE|市销率(最新年报)（倍）|
|31|ps_mrq|DOUBLE|总市值÷最新一期累计营业总收入年化值（倍）|
|32|ps_annualized_q1|DOUBLE|市销率(一季报年化)（倍）|
|33|ps_annualized_mid|DOUBLE|市销率(中报年化)（倍）|
|34|ps_annualized_q3|DOUBLE|市销率(三季报年化)（倍）|
|35|historical_peg_annual_growth|DOUBLE|市盈率TTM÷最近两份完整年报归母净利润同比增长率（百分数）|
|36|historical_peg_latest_period_growth|DOUBLE|与PEG相同的兼容字段，使用最新一期累计归母净利润同比增长率|
|37|historical_peg_q1_mul4_vs_last_year|DOUBLE|与PEG相同的兼容字段，使用最新一期累计归母净利润同比增长率|
|38|historical_peg_midyear_mul2_vs_last_year|DOUBLE|与PEG相同的兼容字段，使用最新一期累计归母净利润同比增长率|
|39|historical_peg_q3_mul4_div3_vs_last_year|DOUBLE|与PEG相同的兼容字段，使用最新一期累计归母净利润同比增长率|
|40|historical_peg_pe_ttm_cagr3|DOUBLE|与PEG相同的兼容字段，使用最新一期累计归母净利润同比增长率|
|41|historical_peg_pe_ttm_cagr3_1|DOUBLE|与PEG相同的兼容字段，使用最新一期累计归母净利润同比增长率|
|42|dividend_yield_ttm|DOUBLE|过去365日（不含起日、含当日）除息的每股税前现金合计÷当日收盘价×100，单位%|
|43|dividend_yield_lfy|DOUBLE|上一自然年内除息的每股税前现金合计÷当日收盘价×100，单位%|
|44|dividend_yield_lfy_status|VARCHAR|cash_dividend=有现金派息；no_cash_dividend=有明确未派现依据（数值0）；insufficient_history=计算区间的历史尚无法核实（NULL）；missing_dividend_data=分配金额、日期、计价或零派现依据不足（NULL）；missing_price=无有效收盘价（NULL）|
|45|dividend_yield_ttm_status|VARCHAR|cash_dividend=有现金派息；no_cash_dividend=有明确未派现依据（数值0）；insufficient_history=计算区间的历史尚无法核实（NULL）；missing_dividend_data=分配金额、日期、计价或零派现依据不足（NULL）；missing_price=无有效收盘价（NULL）|

<a id="t137"></a>
## 沪深基金每日份额（含ETF）

目录键：`imai_etf`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#imai_etf) · [样本与须知](https://qdc-data.com/detail.html?sku=imai_etf)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|date|DATE|份额披露日期；非ETF记录可能仅在季末等时点披露，并非每个交易日都有记录|
|2|code|VARCHAR|源基金代码；保留历史特殊后缀（如!1），不得直接去后缀合并|
|3|name|VARCHAR|沪市保留原披露名称；深市按基金基础资料补简称，特殊历史代码按核验时期补名。不是统一的历史当天名称口径|
|4|exchange|VARCHAR|SSE=上海；SZSE=深圳|
|5|etf_type|VARCHAR|源类型原样保留：沪市为单市/跨市/跨境/其他；深市为ETF/LOF/SF（分级基金）/CEF等，空值不推断|
|6|shares|DOUBLE|源披露份额（份）；深市由万份乘10000换算。不同基金的总份额/场内口径和披露频率应分别核对|
|7|source|VARCHAR|sse_query=上交所份额接口；tushare_fund_share=基金份额接口。名称另关联基金资料及核验公告|

<a id="t138"></a>
## 交易日历(沪深/期货/港美股)

目录键：`trade_calendar`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#trade_calendar) · [样本与须知](https://qdc-data.com/detail.html?sku=trade_calendar)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|exchange|VARCHAR|交易所代码:SSE 上交所 / SZSE 深交所 / CFFEX 中金所 / SHFE 上期所 / DCE 大商所 / CZCE 郑商所 / INE 上海国际能源交易中心 / GFEX 广期所 / HKEX 港交所 / US 美股(纽交所、纳斯达克)|
|2|exchange_name|VARCHAR|交易所中文名|
|3|cal_date|DATE|日期(每个自然日一行,含周末与节假日)|
|4|is_open|TINYINT|1 = 开市,0 = 休市|
|5|pretrade_date|DATE|上一交易日:早于该日的最近一个开市日|
|6|nexttrade_date|DATE|下一交易日:晚于该日的最近一个开市日(超出已排日历时为空)|
|7|confirmed|BOOLEAN|该日开休市是否已由官方公布;内地未来年份在国务院年度放假通知发布前为 false|
