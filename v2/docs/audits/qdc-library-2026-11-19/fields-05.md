# 数字货币：表与字段

[返回逐表索引](tables.md)。字段按官网顺序；未列表示官方该格为空。

<a id="t172"></a>
## 数字货币现货日线

目录键：`crypto/spot_1d`；官方子目录：`spot_1d`；[官网表项](https://qdc-data.com/library.html#crypto/spot_1d) · [样本与须知](https://qdc-data.com/detail.html?sku=crypto)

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
|9|n_trades|DOUBLE|成交笔数|
|10|source|VARCHAR|数据来源|
|11|ingested_at|BIGINT|入库时间|

<a id="t173"></a>
## 数字货币合约日线

目录键：`crypto/futures_1d`；官方子目录：`futures_1d`；[官网表项](https://qdc-data.com/library.html#crypto/futures_1d) · [样本与须知](https://qdc-data.com/detail.html?sku=crypto)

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
|9|n_trades|DOUBLE|成交笔数|
|10|source|VARCHAR|数据来源|
|11|ingested_at|BIGINT|入库时间|

<a id="t174"></a>
## 数字货币现货小时线

目录键：`crypto/spot_1h`；官方子目录：`spot_1h`；[官网表项](https://qdc-data.com/library.html#crypto/spot_1h) · [样本与须知](https://qdc-data.com/detail.html?sku=crypto)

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
|9|n_trades|DOUBLE|成交笔数|
|10|source|VARCHAR|数据来源|
|11|ingested_at|BIGINT|入库时间|

<a id="t175"></a>
## 数字货币合约小时线

目录键：`crypto/futures_1h`；官方子目录：`futures_1h`；[官网表项](https://qdc-data.com/library.html#crypto/futures_1h) · [样本与须知](https://qdc-data.com/detail.html?sku=crypto)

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
|9|n_trades|DOUBLE|成交笔数|
|10|source|VARCHAR|数据来源|
|11|ingested_at|BIGINT|入库时间|

<a id="t176"></a>
## 数字货币现货分钟线

目录键：`crypto/spot_1m`；官方子目录：`spot_1m`；[官网表项](https://qdc-data.com/library.html#crypto/spot_1m) · [样本与须知](https://qdc-data.com/detail.html?sku=crypto)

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
|9|n_trades|BIGINT|成交笔数|
|10|source|VARCHAR|数据来源|
|11|ingested_at|BIGINT|入库时间|

<a id="t177"></a>
## 数字货币合约分钟线

目录键：`crypto/futures_1m`；官方子目录：`futures_1m`；[官网表项](https://qdc-data.com/library.html#crypto/futures_1m) · [样本与须知](https://qdc-data.com/detail.html?sku=crypto)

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
|9|n_trades|BIGINT|成交笔数|
|10|source|VARCHAR|数据来源|
|11|ingested_at|BIGINT|入库时间|
