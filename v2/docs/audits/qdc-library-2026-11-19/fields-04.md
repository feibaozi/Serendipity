# 国际/外汇：表与字段

[返回逐表索引](tables.md)。字段按官网顺序；未列表示官方该格为空。

<a id="t167"></a>
## 外汇日线(67品种·全含金属)

目录键：`cn_fx_1d`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#cn_fx_1d) · [样本与须知](https://qdc-data.com/detail.html?sku=cn_fx_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|date|DATE|日期|
|3|open|DOUBLE|开盘价|
|4|high|DOUBLE|最高价|
|5|low|DOUBLE|最低价|
|6|close|DOUBLE|收盘价|
|7|volume|DOUBLE|成交量|
|8|nbar|INTEGER|由多少根 1 分钟线聚合而成|

<a id="t168"></a>
## 外汇·金属1分钟(67品种)

目录键：`fx_1m`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#fx_1m) · [样本与须知](https://qdc-data.com/detail.html?sku=fx_1m)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|name|VARCHAR|名称|
|3|dt|TIMESTAMP|日期时间|
|4|open|DOUBLE|开盘价|
|5|high|DOUBLE|最高价|
|6|low|DOUBLE|最低价|
|7|close|DOUBLE|收盘价|
|8|volume|DOUBLE|成交量|

<a id="t169"></a>
## 全球股指日线(20国家地区)

目录键：`global_index_1d`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#global_index_1d) · [样本与须知](https://qdc-data.com/detail.html?sku=global_index_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ticker|VARCHAR|股票代码(美股/海外)|
|2|name|VARCHAR|名称|
|3|country|VARCHAR|国家/地区|
|4|date|DATE|日期|
|5|open|DOUBLE|开盘价|
|6|high|DOUBLE|最高价|
|7|low|DOUBLE|最低价|
|8|close|DOUBLE|收盘价|
|9|volume|BIGINT|成交量|

<a id="t170"></a>
## 国际期货(外盘20品种日线)

目录键：`intl_ref`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#intl_ref) · [样本与须知](https://qdc-data.com/detail.html?sku=intl_ref)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|symbol|VARCHAR|标的代码|
|2|name|VARCHAR|名称|
|3|dt|TIMESTAMP|日期时间|
|4|open|DOUBLE|开盘价|
|5|high|DOUBLE|最高价|
|6|low|DOUBLE|最低价|
|7|close|DOUBLE|收盘价|
|8|volume|DOUBLE|成交量|

<a id="t171"></a>
## 全球期货连续日线(CME/ICE/CBOT·53品种)

目录键：`us_futures_1d`；官方子目录：`full`；[官网表项](https://qdc-data.com/library.html#us_futures_1d) · [样本与须知](https://qdc-data.com/detail.html?sku=us_futures_1d)

|序号|字段原名|官方类型|官方字段说明|
|---:|---|---|---|
|1|ticker|VARCHAR|股票代码(美股/海外)|
|2|name|VARCHAR|名称|
|3|category|VARCHAR|分类|
|4|date|DATE|日期|
|5|open|DOUBLE|开盘价|
|6|high|DOUBLE|最高价|
|7|low|DOUBLE|最低价|
|8|close|DOUBLE|收盘价|
|9|volume|BIGINT|成交量|
