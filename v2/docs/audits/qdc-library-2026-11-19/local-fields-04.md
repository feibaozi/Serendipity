# 本地实见字段：国际/外汇

[返回本地目录](local-inventory.md)。未列不代表零、无单位或可自行推定。

<a id="p140"></a>
## global_index_1d · 全球股指日线(20国家地区)

文件 1；页脚行数合计 130,076（不等于去重样本数）；字节 2,455,292。目录：`global_index_1d/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ticker|string|1/1|VARCHAR|股票代码(美股/海外)|
|name|string|1/1|VARCHAR|名称|
|country|string|1/1|VARCHAR|国家/地区|
|date|date32[day]|1/1|DATE|日期|
|open|double|1/1|DOUBLE|开盘价|
|high|double|1/1|DOUBLE|最高价|
|low|double|1/1|DOUBLE|最低价|
|close|double|1/1|DOUBLE|收盘价|
|volume|int64|1/1|BIGINT|成交量|
