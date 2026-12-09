# 本地实见字段：A股

[返回本地目录](local-inventory.md)。未列不代表零、无单位或可自行推定。

<a id="p1"></a>
## cn_adj_factor · 复权因子

文件 1；页脚行数合计 74,258（不等于去重样本数）；字节 671,319。目录：`cn_adj_factor/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|1/1|VARCHAR|标的代码|
|d|date32[day]|1/1|DATE|日期|
|hfq_factor|double|1/1|DOUBLE|后复权因子|

<a id="p2"></a>
## cn_auction_1d · 集合竞价

文件 11；页脚行数合计 1,164,383（不等于去重样本数）；字节 65,873,617。目录：`cn_auction_1d/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|string|11/11|VARCHAR|交易日|
|symbol|string|11/11|VARCHAR|标的代码|
|name|string|11/11|VARCHAR|名称|
|auction_change|double|11/11|DOUBLE|竞价涨跌幅(%)|
|auction_price|double|11/11|DOUBLE|竞价价格|
|auction_volume|double|11/11|DOUBLE|竞价成交量，单位：股；缺失不代表 0。|
|auction_amount|double|11/11|DOUBLE|竞价成交额(元)|
|auction_turnover_rate|double|11/11|DOUBLE|比率|
|free_float_shares_wan|double|11/11|DOUBLE|股本|
|call_auction_vol_ratio|double|11/11|DOUBLE|比率|
|auction_turnover_rate_1|double|11/11|DOUBLE|竞价成交量 ÷ 同日自由流通股本 × 10000，单位：万分比；除以 100 后为百分比。基础数据未知时为 NULL。|
|auction_turnover_rate_2|double|11/11|DOUBLE|竞价成交量 ÷ 同日该证券类别流通股本 × 10000，单位：万分比；除以 100 后为百分比。基础数据未知时为 NULL。|
|call_auction_vol_ratio_1|double|11/11|DOUBLE|比率|
|call_auction_vol_ratio_2|double|11/11|DOUBLE|比率|
|call_auction_vol_ratio_3|double|11/11|DOUBLE|比率|

<a id="p3"></a>
## cn_block_trade · 大宗交易

文件 11；页脚行数合计 10,904（不等于去重样本数）；字节 487,457。目录：`cn_block_trade/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|seq_no|int64|11/11|BIGINT|序号|
|trade_date|date32[day]|11/11|DATE|交易日|
|symbol|string|11/11|VARCHAR|标的代码|
|name|string|11/11|VARCHAR|名称|
|pct_chg|double|11/11|DOUBLE|涨跌幅|
|close|double|11/11|DOUBLE|收盘价|
|trade_price|double|11/11|DOUBLE|成交价|
|discount_rate|double|11/11|DOUBLE|比率|
|trade_count|int64|11/11|BIGINT|成交笔数|
|volume|double|11/11|DOUBLE|成交量|
|amount|double|11/11|DOUBLE|成交额|
|turnover_to_circulating_market_cap|double|11/11|DOUBLE|成交额占流通市值比例(%)|

<a id="p4"></a>
## cn_board/cn_board_index_tdx · 板块指数行情(行业+概念·通达信)

文件 11；页脚行数合计 202,460（不等于去重样本数）；字节 4,418,868。目录：`cn_board/cn_board_index_tdx/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|11/11|VARCHAR|标的代码|
|trade_date|date32[day]|11/11|DATE|交易日|
|open|double|11/11|DOUBLE|开盘价|
|high|double|11/11|DOUBLE|最高价|
|low|double|11/11|DOUBLE|最低价|
|close|double|11/11|DOUBLE|收盘价|
|volume|double|11/11|DOUBLE|成交量|
|amount|double|11/11|DOUBLE|成交额|

<a id="p5"></a>
## cn_board/cn_board_index_ths · 板块指数行情(同花顺)

文件 11；页脚行数合计 19,080（不等于去重样本数）；字节 605,480。目录：`cn_board/cn_board_index_ths/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|date32[day]|11/11|DATE|交易日|
|open|double|11/11|DOUBLE|开盘价|
|high|double|11/11|DOUBLE|最高价|
|low|double|11/11|DOUBLE|最低价|
|close|double|11/11|DOUBLE|收盘价|
|volume|int64|11/11|BIGINT|成交量|
|amount|double|11/11|DOUBLE|成交额|
|board_name|string|11/11|VARCHAR|名称|
|board_code|string|11/11|VARCHAR|代码|
|board_kind|string|11/11|VARCHAR|板块类别(行业/概念/地域)|

<a id="p6"></a>
## cn_board/cn_board_list · 板块名单(行业/概念/地域)

文件 1；页脚行数合计 109,374（不等于去重样本数）；字节 2,414,697。目录：`cn_board/cn_board_list/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|rank|int64|1/1|BIGINT|排名|
|sector_name|string|1/1|VARCHAR|名称|
|sector_code|string|1/1|VARCHAR|代码|
|last_price|double|1/1|DOUBLE|最新价|
|change|double|1/1|DOUBLE|涨跌额|
|pct_chg|double|1/1|DOUBLE|涨跌幅|
|market_cap|int64|1/1|BIGINT|总市值|
|turnover_rate|double|1/1|DOUBLE|换手率|
|up_count|int64|1/1|BIGINT|上涨家数|
|down_count|int64|1/1|BIGINT|下跌家数|
|leading_stock|string|1/1|VARCHAR|领涨股|
|leading_stock_chg|double|1/1|DOUBLE|领涨股涨跌幅(%)|
|board_kind|string|1/1|VARCHAR|板块类别(行业/概念/地域)|
|snapshot_date|string|1/1|VARCHAR|日期|

<a id="p7"></a>
## cn_board/cn_board_member · 板块成分股(概念+行业·每日快照·含历史推定补齐)

文件 6；页脚行数合计 10,678,607（不等于去重样本数）；字节 23,843,220。目录：`cn_board/cn_board_member/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|snapshot_date|string|6/6|VARCHAR|日期|
|board_kind|string|6/6|VARCHAR|板块类别(行业/概念/地域)|
|board_name|string|6/6|VARCHAR|名称|
|board_code|string|6/6|VARCHAR|代码|
|symbol|string|6/6|VARCHAR|标的代码|

<a id="p8"></a>
## cn_board/cn_board_moneyflow · 板块资金流(当日快照)

文件 11；页脚行数合计 216,111（不等于去重样本数）；字节 8,940,956。目录：`cn_board/cn_board_moneyflow/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|date32[day]|11/11|DATE|交易日|
|board_kind|string|11/11|VARCHAR|板块类别(行业/概念/地域)|
|board_code|string|11/11|VARCHAR|代码|
|board_name|string|11/11|VARCHAR|名称|
|pct_chg|double|11/11|DOUBLE|涨跌幅|
|idx_close|double|11/11|DOUBLE|板块指数收盘|
|main_net|double|11/11|DOUBLE|主力净额|
|main_pct|double|11/11|DOUBLE|百分比|
|xl_net|double|11/11|DOUBLE|超大单净额|
|xl_pct|double|11/11|DOUBLE|百分比|
|big_net|double|11/11|DOUBLE|大单净额|
|big_pct|double|11/11|DOUBLE|百分比|
|mid_net|double|11/11|DOUBLE|中单净额|
|mid_pct|double|11/11|DOUBLE|百分比|
|sml_net|double|11/11|DOUBLE|小单净额|
|sml_pct|double|11/11|DOUBLE|百分比|
|top_stock|string|11/11|VARCHAR|领涨股|
|source|string|11/11|VARCHAR|数据来源|

<a id="p9"></a>
## cn_board/dc_daily · 东财·板块指数日线

文件 11；页脚行数合计 216,157（不等于去重样本数）；字节 7,327,307。目录：`cn_board/dc_daily/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|11/11|VARCHAR|板块代码,形如 BK1036.DC|
|trade_date|date32[day]|11/11|DATE|交易日|
|close|double|11/11|DOUBLE|收盘点位|
|open|double|11/11|DOUBLE|开盘点位|
|high|double|11/11|DOUBLE|最高点位|
|low|double|11/11|DOUBLE|最低点位|
|change|double|11/11|DOUBLE|涨跌点数|
|pct_change|double|11/11|DOUBLE|涨跌幅(%)|
|vol|double|11/11|DOUBLE|成交量(手)|
|amount|double|11/11|DOUBLE|成交额(元)|
|swing|double|11/11|DOUBLE|振幅(%)|
|turnover_rate|double|11/11|DOUBLE|换手率(%)|
|category|string|11/11|VARCHAR|板块类别(行业板块/概念板块/地域板块)|

<a id="p10"></a>
## cn_board/dc_hot · 东财·人气榜

文件 11；页脚行数合计 426,693（不等于去重样本数）；字节 3,865,974。目录：`cn_board/dc_hot/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|date32[day]|11/11|DATE|交易日|
|data_type|string|11/11|VARCHAR|榜单类别(A股、港股、美股等)|
|ts_code|string|11/11|VARCHAR|代码|
|ts_name|string|11/11|VARCHAR|名称|
|rank|int64|11/11|BIGINT|排名|
|pct_change|double|11/11|DOUBLE|涨跌幅(%)|
|current_price|double|11/11|DOUBLE|现价|
|rank_time|string|11/11|VARCHAR|榜单时间|

<a id="p11"></a>
## cn_board/dc_index · 东财·板块列表(逐日)

文件 1；页脚行数合计 268,964（不等于去重样本数）；字节 4,969,070。目录：`cn_board/dc_index/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|1/1|VARCHAR|板块代码,形如 BK1036.DC|
|trade_date|date32[day]|1/1|DATE|交易日|
|name|string|1/1|VARCHAR|板块名称|
|leading|string|1/1|VARCHAR|领涨股|
|leading_code|string|1/1|VARCHAR|领涨股代码|
|pct_change|double|1/1|DOUBLE|板块涨跌幅(%)|
|leading_pct|double|1/1|DOUBLE|领涨股涨跌幅(%)|
|total_mv|double|1/1|DOUBLE|总市值(万元)|
|turnover_rate|double|1/1|DOUBLE|换手率(%)|
|up_num|double|1/1|DOUBLE|上涨家数|
|down_num|double|1/1|DOUBLE|下跌家数|
|idx_type|string|1/1|VARCHAR|板块类别(行业板块/概念板块/地域板块)|
|level|string|1/1|VARCHAR|行业层级(如东财三级行业)|

<a id="p12"></a>
## cn_board/dc_member · 东财·板块成分(逐日历史·含历史推定补齐)

文件 11；页脚行数合计 18,631,896（不等于去重样本数）；字节 73,473,633。目录：`cn_board/dc_member/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|date32[day]|11/11|DATE|交易日|
|ts_code|string|11/11|VARCHAR|板块代码,形如 BK1036.DC|
|con_code|string|11/11|VARCHAR|成分股代码,形如 600519.SH|
|name|string|11/11|VARCHAR|成分股名称|

<a id="p13"></a>
## cn_board/moneyflow_mkt_dc · 东财·大盘资金流

文件 1；页脚行数合计 845（不等于去重样本数）；字节 44,972。目录：`cn_board/moneyflow_mkt_dc/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|date32[day]|1/1|DATE|交易日|
|close_sh|double|1/1|DOUBLE|上证指数收盘点位|
|pct_change_sh|double|1/1|DOUBLE|上证指数涨跌幅(%)|
|close_sz|double|1/1|DOUBLE|深证成指收盘点位|
|pct_change_sz|double|1/1|DOUBLE|深证成指涨跌幅(%)|
|net_amount|double|1/1|DOUBLE|主力净流入(元)|
|net_amount_rate|double|1/1|DOUBLE|主力净流入占比(%)|
|buy_elg_amount|double|1/1|DOUBLE|超大单净流入(元)|
|buy_elg_amount_rate|double|1/1|DOUBLE|超大单净流入占比(%)|
|buy_lg_amount|double|1/1|DOUBLE|大单净流入(元)|
|buy_lg_amount_rate|double|1/1|DOUBLE|大单净流入占比(%)|
|buy_md_amount|double|1/1|DOUBLE|中单净流入(元)|
|buy_md_amount_rate|double|1/1|DOUBLE|中单净流入占比(%)|
|buy_sm_amount|double|1/1|DOUBLE|小单净流入(元)|
|buy_sm_amount_rate|double|1/1|DOUBLE|小单净流入占比(%)|

<a id="p14"></a>
## cn_board/tdx_index · 通达信·板块列表(逐日)

文件 1；页脚行数合计 230,772（不等于去重样本数）；字节 3,140,078。目录：`cn_board/tdx_index/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|1/1|VARCHAR|板块代码,形如 880418.TDX|
|trade_date|date32[day]|1/1|DATE|交易日|
|name|string|1/1|VARCHAR|板块名称|
|idx_type|string|1/1|VARCHAR|板块类别(行业板块/概念板块/风格板块/地区板块)|
|idx_count|int64|1/1|BIGINT|成分股个数|
|total_share|double|1/1|DOUBLE|总股本(亿股)|
|float_share|double|1/1|DOUBLE|流通股本(亿股)|
|total_mv|double|1/1|DOUBLE|总市值(亿元)|
|float_mv|double|1/1|DOUBLE|流通市值(亿元)|

<a id="p15"></a>
## cn_board/tdx_member · 通达信·板块成分(逐日历史)

文件 11；页脚行数合计 20,874,072（不等于去重样本数）；字节 80,650,237。目录：`cn_board/tdx_member/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|11/11|VARCHAR|板块代码,形如 880418.TDX|
|trade_date|date32[day]|11/11|DATE|交易日|
|con_code|string|11/11|VARCHAR|成分股代码,形如 600519.SH|
|con_name|string|11/11|VARCHAR|成分股名称|

<a id="p16"></a>
## cn_board/ths_daily · 同花顺·板块指数日线(全部板块)

文件 11；页脚行数合计 454,281（不等于去重样本数）；字节 22,471,824。目录：`cn_board/ths_daily/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|11/11|VARCHAR|板块代码,形如 881121.TI|
|trade_date|date32[day]|11/11|DATE|交易日|
|open|double|11/11|DOUBLE|开盘点位|
|high|double|11/11|DOUBLE|最高点位|
|low|double|11/11|DOUBLE|最低点位|
|close|double|11/11|DOUBLE|收盘点位|
|pre_close|double|11/11|DOUBLE|昨收点位|
|avg_price|double|11/11|DOUBLE|成分股成交均价(元)|
|change|double|11/11|DOUBLE|涨跌点数|
|pct_change|double|11/11|DOUBLE|涨跌幅(%)|
|vol|double|11/11|DOUBLE|成交量(手)|
|turnover_rate|double|11/11|DOUBLE|换手率(%)|

<a id="p17"></a>
## cn_board/ths_hot · 同花顺·人气榜

文件 11；页脚行数合计 103,780（不等于去重样本数）；字节 3,119,300。目录：`cn_board/ths_hot/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|date32[day]|11/11|DATE|交易日|
|data_type|string|11/11|VARCHAR|榜单类别(热股、概念板块、可转债、港股、美股等)|
|ts_code|string|11/11|VARCHAR|代码|
|ts_name|string|11/11|VARCHAR|名称|
|rank|int64|11/11|BIGINT|排名|
|pct_change|double|11/11|DOUBLE|涨跌幅(%)|
|current_price|double|11/11|DOUBLE|现价|
|hot|double|11/11|DOUBLE|热度值|
|concept|string|11/11|VARCHAR|所属概念标签|
|rank_time|string|11/11|VARCHAR|榜单时间|
|rank_reason|string|11/11|VARCHAR|上榜理由|

<a id="p18"></a>
## cn_board/ths_index · 同花顺·板块列表

文件 1；页脚行数合计 2,517（不等于去重样本数）；字节 28,243。目录：`cn_board/ths_index/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|1/1|VARCHAR|板块代码,形如 881121.TI|
|name|string|1/1|VARCHAR|板块名称|
|count|double|1/1|DOUBLE|成分股个数|
|exchange|string|1/1|VARCHAR|市场:A=A股,HK=港股,US=美股|
|list_date|date32[day]|1/1|DATE|板块发布日期|
|type|string|1/1|VARCHAR|板块类别:I=行业,N=概念,R=地域,S=同花顺特色,ST=风格,TH=主题,BB=宽基|

<a id="p19"></a>
## cn_board/ths_member · 同花顺·板块成分(当前快照)

文件 1；页脚行数合计 434,606（不等于去重样本数）；字节 1,847,241。目录：`cn_board/ths_member/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|1/1|VARCHAR|板块代码,形如 881121.TI|
|con_code|string|1/1|VARCHAR|成分股代码,形如 600519.SH|
|con_name|string|1/1|VARCHAR|成分股名称|

<a id="p20"></a>
## cn_board/ths_moneyflow_cnt · 同花顺·概念板块资金流

文件 1；页脚行数合计 192,536（不等于去重样本数）；字节 3,500,902。目录：`cn_board/ths_moneyflow_cnt/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|date32[day]|1/1|DATE|交易日|
|ts_code|string|1/1|VARCHAR|板块代码,形如 885343.TI|
|name|string|1/1|VARCHAR|概念名称|
|lead_stock|string|1/1|VARCHAR|领涨股|
|close_price|double|1/1|DOUBLE|领涨股最新价(元)|
|pct_change|double|1/1|DOUBLE|板块涨跌幅(%)|
|industry_index|double|1/1|DOUBLE|板块指数点位|
|company_num|int64|1/1|BIGINT|成分公司家数|
|pct_change_stock|double|1/1|DOUBLE|领涨股涨跌幅(%)|
|net_buy_amount|double|1/1|DOUBLE|流入资金(亿元)|
|net_sell_amount|double|1/1|DOUBLE|流出资金(亿元)|
|net_amount|double|1/1|DOUBLE|净额(亿元)|

<a id="p21"></a>
## cn_board/ths_moneyflow_ind · 同花顺·行业板块资金流

文件 1；页脚行数合计 44,640（不等于去重样本数）；字节 871,685。目录：`cn_board/ths_moneyflow_ind/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|date32[day]|1/1|DATE|交易日|
|ts_code|string|1/1|VARCHAR|板块代码,形如 881121.TI|
|industry|string|1/1|VARCHAR|行业名称|
|lead_stock|string|1/1|VARCHAR|领涨股|
|close|double|1/1|DOUBLE|行业指数收盘点位|
|pct_change|double|1/1|DOUBLE|行业涨跌幅(%)|
|company_num|int64|1/1|BIGINT|成分公司家数|
|pct_change_stock|double|1/1|DOUBLE|领涨股涨跌幅(%)|
|close_price|double|1/1|DOUBLE|领涨股最新价(元)|
|net_buy_amount|double|1/1|DOUBLE|流入资金(亿元)|
|net_sell_amount|double|1/1|DOUBLE|流出资金(亿元)|
|net_amount|double|1/1|DOUBLE|净额(亿元)|

<a id="p22"></a>
## cn_chips/cyq_chips · 每日筹码分布(逐价位)

文件 2；页脚行数合计 109,694,369（不等于去重样本数）；字节 328,522,860。目录：`cn_chips/cyq_chips/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-11, 2026

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|2/2|VARCHAR|股票代码|
|trade_date|date32[day]|2/2|DATE|交易日|
|price|double|2/2|DOUBLE|价位(元)|
|percent|double|2/2|DOUBLE|该价位筹码占比(%)|

<a id="p23"></a>
## cn_chips/cyq_perf · 每日筹码胜率与成本分位

文件 11；页脚行数合计 1,168,856（不等于去重样本数）；字节 19,104,192。目录：`cn_chips/cyq_perf/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|11/11|VARCHAR|股票代码,形如 600519.SH|
|trade_date|date32[day]|11/11|DATE|交易日|
|his_low|double|11/11|DOUBLE|历史最低价(元)|
|his_high|double|11/11|DOUBLE|历史最高价(元)|
|cost_5pct|double|11/11|DOUBLE|5% 分位成本(元)|
|cost_15pct|double|11/11|DOUBLE|15% 分位成本(元)|
|cost_50pct|double|11/11|DOUBLE|50% 分位成本(元)|
|cost_85pct|double|11/11|DOUBLE|85% 分位成本(元)|
|cost_95pct|double|11/11|DOUBLE|95% 分位成本(元)|
|weight_avg|double|11/11|DOUBLE|加权平均成本(元)|
|winner_rate|double|11/11|DOUBLE|胜率(%):当前价下处于盈利状态的筹码占比|

<a id="p24"></a>
## cn_daily_full · A股日线(不复权)

文件 11；页脚行数合计 1,185,375（不等于去重样本数）；字节 22,995,756。目录：`cn_daily_full/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|11/11|BIGINT|时间戳|
|symbol|string|11/11|VARCHAR|标的代码|
|open|double|11/11|DOUBLE|开盘价|
|high|double|11/11|DOUBLE|最高价|
|low|double|11/11|DOUBLE|最低价|
|close|double|11/11|DOUBLE|收盘价|
|volume|double|11/11|DOUBLE|成交量|
|amount|double|11/11|DOUBLE|成交额|
|source|string|11/11|VARCHAR|数据来源|

<a id="p25"></a>
## cn_dividend · 分红送配

文件 1；页脚行数合计 57,599（不等于去重样本数）；字节 1,157,239。目录：`cn_dividend/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|1/1|VARCHAR|标的代码|
|report_period|string|1/1|VARCHAR|报告期|
|ex_date|date32[day]|1/1|DATE|日期|
|record_date|date32[day]|1/1|DATE|日期|
|plan_date|date32[day]|1/1|DATE|日期|
|disclosure_date|date32[day]|1/1|DATE|日期|
|bonus_total|double|1/1|DOUBLE|送转总比例(每 10 股)|
|bonus_share|double|1/1|DOUBLE|股本|
|convert_share|double|1/1|DOUBLE|股本|
|cash|double|1/1|DOUBLE|现金分红(每 10 股,元)|
|div_yield|double|1/1|DOUBLE|股息率(%)|
|total_shares|double|1/1|DOUBLE|股本|
|progress|string|1/1|VARCHAR|方案进度|

<a id="p26"></a>
## cn_earnings/express · 业绩快报(首次披露版·公告日)

文件 1；页脚行数合计 31,237（不等于去重样本数）；字节 1,806,325。目录：`cn_earnings/express/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|seq_no|int64|1/1|BIGINT|序号,按报告期、代码排列,无业务含义|
|symbol|string|1/1|VARCHAR|股票代码(6 位)|
|name|string|1/1|VARCHAR|股票简称|
|eps|double|1/1|DOUBLE|每股收益(元)|
|revenue|double|1/1|DOUBLE|营业总收入(元)|
|revenue_last_year|double|1/1|DOUBLE|上年同期营业总收入(元),取自本次快报|
|revenue_yoy|double|1/1|DOUBLE|营业总收入同比(%)|
|revenue_qoq_growth|double|1/1|DOUBLE|营业总收入单季度环比(%)|
|net_profit|double|1/1|DOUBLE|归属于母公司股东的净利润(元)|
|net_profit_last_year|double|1/1|DOUBLE|上年同期归属于母公司股东的净利润(元),取自本次快报|
|net_profit_yoy|double|1/1|DOUBLE|归属于母公司股东的净利润同比(%)|
|net_profit_qoq|double|1/1|DOUBLE|归属于母公司股东的净利润单季度环比(%)|
|nav_per_share|double|1/1|DOUBLE|每股净资产(元)|
|roe|double|1/1|DOUBLE|净资产收益率(%)|
|industry|string|1/1|VARCHAR|所属行业|
|announce_date|date32[day]|1/1|DATE|首次公告日:该报告期快报第一次公开披露的日期|
|report_period|string|1/1|VARCHAR|报告期,YYYYMMDD,如 20181231|

<a id="p27"></a>
## cn_earnings/express_revisions · 业绩快报逐次披露记录(每次披露一行)

文件 1；页脚行数合计 52,201（不等于去重样本数）；字节 1,188,626。目录：`cn_earnings/express_revisions/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|1/1|VARCHAR|股票代码(6 位)|
|name|string|1/1|VARCHAR|股票简称|
|report_period|string|1/1|VARCHAR|报告期,YYYYMMDD|
|announce_date|date32[day]|1/1|DATE|本次披露日|
|revision_no|int32|1/1|INTEGER|同一股票同一报告期内按披露日排列的序号,从 1 开始|
|revision_type|string|1/1|VARCHAR|披露类型:first_release 首次快报;correction 快报更正或修正公告;restated_in_next_express 下一期快报中作为上年同期数重述|
|is_latest|bool|1/1|BOOLEAN|是否为该报告期目前最新的一次披露|
|eps|double|1/1|DOUBLE|本次披露的每股收益(元)|
|revenue|double|1/1|DOUBLE|本次披露的营业总收入(元)|
|net_profit|double|1/1|DOUBLE|本次披露的归属于母公司股东的净利润(元)|
|values_extracted|bool|1/1|BOOLEAN|是否给出了本次披露的数值;false 表示只登记了披露日和公告标题|
|value_source|string|1/1|VARCHAR|数值来源:eastmoney / tushare 为首次快报的数据源;cninfo_correction_after 取自更正公告「修正后」;cninfo_correction_before、cninfo_express_text 取自巨潮公告正文;其余为数据源记录并已在公告正文中核到|
|source_title|string|1/1|VARCHAR|来源公告标题|
|source_id|string|1/1|VARCHAR|巨潮公告编号|

<a id="p28"></a>
## cn_earnings/preann · 业绩预告(季节性·公告日)

文件 11；页脚行数合计 13,772（不等于去重样本数）；字节 1,826,349。目录：`cn_earnings/preann/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|seq_no|int64|11/11|BIGINT|序号,无业务含义|
|symbol|string|11/11|VARCHAR|股票代码(6 位)|
|name|string|11/11|VARCHAR|股票简称|
|forecast_metric|string|11/11|VARCHAR|预告指标|
|performance_change|string|11/11|VARCHAR|业绩变动说明|
|forecast_value|double|11/11|DOUBLE|预告值|
|performance_change_range|double|11/11|DOUBLE|业绩变动幅度|
|performance_change_reason|string|11/11|VARCHAR|业绩变动原因|
|forecast_type|string|11/11|VARCHAR|预告类型(预增、预减、扭亏等)|
|prev_year_same_period_value|double|11/11|DOUBLE|上年同期值|
|announce_date|date32[day]|11/11|DATE|公告日|
|report_period|string|11/11|VARCHAR|报告期,YYYYMMDD|

<a id="p29"></a>
## cn_earnings/schedule · 财报披露预约时间表(前瞻·日更作业)

文件 1；页脚行数合计 307,891（不等于去重样本数）；字节 1,792,660。目录：`cn_earnings/schedule/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|seq_no|int64|1/1|BIGINT|序号,无业务含义|
|symbol|string|1/1|VARCHAR|股票代码(6 位)|
|name|string|1/1|VARCHAR|股票简称|
|first_reservation_time|date32[day]|1/1|DATE|首次预约披露日|
|first_change_date|date32[day]|1/1|DATE|第一次变更后的预约披露日|
|secondary_change_date|date32[day]|1/1|DATE|第二次变更后的预约披露日|
|third_change_date|date32[day]|1/1|DATE|第三次变更后的预约披露日|
|actual_disclosure_date|date32[day]|1/1|DATE|实际披露日|
|report_period|string|1/1|VARCHAR|报告期,YYYYMMDD|

<a id="p30"></a>
## cn_equity_events/buyback · 股份回购事件

文件 11；页脚行数合计 73,485（不等于去重样本数）；字节 1,360,180。目录：`cn_equity_events/buyback/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|seq_no|int64|11/11|BIGINT|序号|
|symbol|string|11/11|VARCHAR|标的代码|
|name|string|11/11|VARCHAR|名称|
|last_price|double|11/11|DOUBLE|最新价|
|repurchase_price_range|double|11/11|DOUBLE|回购价格上限|
|repurchase_qty_lower|double|11/11|DOUBLE|计划回购数量下限(股)|
|repurchase_qty_upper|double|11/11|DOUBLE|计划回购数量上限(股)|
|pre_announcement_total_shares_ratio_lower|double|11/11|DOUBLE|股本|
|pre_announcement_total_shares_ratio_upper|double|11/11|DOUBLE|股本|
|repurchase_amount_lower|double|11/11|DOUBLE|计划回购金额下限(元)|
|repurchase_amount_upper|double|11/11|DOUBLE|计划回购金额上限(元)|
|repurchase_start_date|date32[day]|11/11|DATE|日期|
|implementation_progress|string|11/11|VARCHAR|实施进度|
|repurchased_price_lower|double|11/11|DOUBLE|已回购最低价|
|repurchased_price_upper|double|11/11|DOUBLE|已回购最高价|
|repurchased_shares|double|11/11|DOUBLE|股本|
|repurchased_amount|double|11/11|DOUBLE|已回购金额(元)|
|latest_announcement_date|date32[day]|11/11|DATE|日期|
|snap_date|string|11/11|VARCHAR|日期|

<a id="p31"></a>
## cn_equity_events/holder_change · 重要股东增减持

文件 11；页脚行数合计 229,388（不等于去重样本数）；字节 2,741,588。目录：`cn_equity_events/holder_change/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|11/11|VARCHAR|标的代码|
|name|string|11/11|VARCHAR|名称|
|last_price|double|11/11|DOUBLE|最新价|
|pct_chg|double|11/11|DOUBLE|涨跌幅|
|shareholder_name|string|11/11|VARCHAR|名称|
|change_info_change_type|string|11/11|VARCHAR|类型|
|change_info_change_qty|double|11/11|DOUBLE|增减持数量(万股)|
|change_info_total_share_ratio|double|11/11|DOUBLE|股本|
|change_info_float_share_ratio|double|11/11|DOUBLE|股本|
|post_change_total_shares|double|11/11|DOUBLE|股本|
|post_change_share_ratio_total_shares|double|11/11|DOUBLE|股本|
|post_change_float_shares|double|11/11|DOUBLE|股本|
|post_change_share_ratio_float_shares|double|11/11|DOUBLE|股本|
|change_start_date|date32[day]|11/11|DATE|日期|
|change_end_date|date32[day]|11/11|DATE|日期|
|announce_date|date32[day]|11/11|DATE|日期|
|snap_date|string|11/11|VARCHAR|日期|

<a id="p32"></a>
## cn_equity_events/pledge · 股权质押

文件 11；页脚行数合计 93,693（不等于去重样本数）；字节 1,826,600。目录：`cn_equity_events/pledge/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|seq_no|int64|11/11|BIGINT|序号|
|symbol|string|11/11|VARCHAR|标的代码|
|name|string|11/11|VARCHAR|名称|
|trade_date|date32[day]|11/11|DATE|交易日|
|industry|string|11/11|VARCHAR|所属行业|
|pledge_pct|double|11/11|DOUBLE|百分比|
|pledge_shares|double|11/11|DOUBLE|股本|
|pledge_market_cap|double|11/11|DOUBLE|质押市值(元)|
|pledge_count|int64|11/11|BIGINT|质押笔数|
|unrestricted_pledge_shares|double|11/11|DOUBLE|股本|
|restricted_share_pledge_count|double|11/11|DOUBLE|股本|
|one_year_change|double|11/11|DOUBLE|近一年涨跌幅(%)|
|industry_code|string|11/11|VARCHAR|代码|
|pledge_date|string|11/11|VARCHAR|日期|

<a id="p33"></a>
## cn_equity_events/repurchase · 股份回购·逐次公告进度(tushare)

文件 1；页脚行数合计 65,118（不等于去重样本数）；字节 986,181。目录：`cn_equity_events/repurchase/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|1/1|VARCHAR|股票代码,形如 600519.SH|
|ann_date|date32[day]|1/1|DATE|公告日|
|end_date|date32[day]|1/1|DATE|截止日期|
|proc|string|1/1|VARCHAR|进度(董事会预案/股东大会通过/实施/完成/停止等)|
|exp_date|date32[day]|1/1|DATE|过期日期|
|vol|double|1/1|DOUBLE|回购数量(股)|
|amount|double|1/1|DOUBLE|回购金额(元)|
|high_limit|double|1/1|DOUBLE|回购最高价(元)|
|low_limit|double|1/1|DOUBLE|回购最低价(元)|

<a id="p34"></a>
## cn_equity_events/stk_holdertrade · 股东增减持·逐笔公告(tushare)

文件 1；页脚行数合计 182,784（不等于去重样本数）；字节 4,929,331。目录：`cn_equity_events/stk_holdertrade/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|1/1|VARCHAR|股票代码,形如 600519.SH|
|ann_date|date32[day]|1/1|DATE|公告日|
|holder_name|string|1/1|VARCHAR|股东名称|
|holder_type|string|1/1|VARCHAR|股东类型:G=高管,P=个人,C=公司|
|in_de|string|1/1|VARCHAR|IN=增持,DE=减持|
|change_vol|double|1/1|DOUBLE|变动数量(股)|
|change_ratio|double|1/1|DOUBLE|占流通比例(%)|
|after_share|double|1/1|DOUBLE|变动后持股(股)|
|after_ratio|double|1/1|DOUBLE|变动后占流通比例(%)|
|avg_price|double|1/1|DOUBLE|平均价格(元)|
|total_share|double|1/1|DOUBLE|持股总数(股)|

<a id="p35"></a>
## cn_estimates/consensus · 年度汇总表(查询与截面研究)

文件 1；页脚行数合计 58,906（不等于去重样本数）；字节 1,165,432。目录：`cn_estimates/consensus/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|stock_code|string|1/1|VARCHAR|6 位 A 股代码(北交所为 920 新代码)|
|fiscal_year|int64|1/1|BIGINT|预测财年(EPS 部分);评级与目标价部分是按巨潮发布年份归入的,见 rate_buy|
|eps_median|double|1/1|DOUBLE|EPS 预测中位数(元,发布时股本口径)|
|eps_mean|double|1/1|DOUBLE|EPS 预测均值|
|num_est|int64|1/1|BIGINT|参与汇总的 EPS 预测条数:该财年全部历史报告,同一券商多次预测各计一次,剔除明显离群值后|
|eps_high|double|1/1|DOUBLE|EPS 预测最高|
|eps_low|double|1/1|DOUBLE|EPS 预测最低|
|eps_std|double|1/1|DOUBLE|EPS 预测标准差|
|n_sina|int64|1/1|BIGINT|来自新浪研报正文的预测数(2024 年以后与东财同一篇报告只计一次)|
|n_em|int64|1/1|BIGINT|来自东方财富的预测数|
|n_growth|int64|1/1|BIGINT|已停用,恒为 0(保留列名只为兼容旧程序)|
|rate_buy|int64|1/1|BIGINT|当年巨潮发布的「买入」评级条数(同一券商多次发布分别计数;年份按巨潮发布年)|
|rate_add|int64|1/1|BIGINT|当年巨潮发布的「增持」评级条数(同一券商多次发布分别计数;年份按巨潮发布年)|
|rate_neutral|int64|1/1|BIGINT|当年巨潮发布的「中性」评级条数(同一券商多次发布分别计数;年份按巨潮发布年)|
|rate_reduce|int64|1/1|BIGINT|当年巨潮发布的「减持」评级条数(同一券商多次发布分别计数;年份按巨潮发布年)|
|rate_sale|int64|1/1|BIGINT|当年巨潮发布的「卖出」评级条数(同一券商多次发布分别计数;年份按巨潮发布年)|
|org_num|int64|1/1|BIGINT|当年巨潮发布的明确评级条数合计 = rate_buy+rate_add+rate_neutral+rate_reduce+rate_sale|
|aim_high|double|1/1|DOUBLE|当年巨潮发布的目标价最高值(元,发布时股本口径)|
|aim_low|double|1/1|DOUBLE|当年巨潮发布的目标价最低值(元,发布时股本口径)|
|updated_at|timestamp[us]|1/1|TIMESTAMP|更新时间|

<a id="p36"></a>
## cn_estimates/consensus_pit_daily · 时点版日频面板(回测首选)

文件 11；页脚行数合计 608,344（不等于去重样本数）；字节 8,046,364。目录：`cn_estimates/consensus_pit_daily/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|date32[day]|11/11|DATE|观察日(交易日)。本行只用这一天开盘前已经可见的报告|
|symbol|string|11/11|VARCHAR|证券代码,如 600519.XSHG / 000001.XSHE / 920xxx.XBSE,与「A股日线」相同,可直接合并。北交所一律用 920 开头的新代码(旧的 43/83/87 开头代码已换算),新股申购代码已换成上市代码;新三板、B 股、债券等非 A 股代码不收|
|stock_code|string|11/11|VARCHAR|6 位 A 股代码,即 symbol 的前 6 位(规则同 symbol)|
|fy1|int32|11/11|INTEGER|当前预测财年 = 观察日所在自然年(例:2026 年的任何观察日 FY1 都是 2026 年、FY2 是 2027 年;年报尚未披露的 1~4 月也一样)|
|eps_fy1|double|11/11|DOUBLE|FY1 每股收益一致预期:各券商最新预测的中位数(元/股,已换算到观察日股本)|
|eps_fy1_n|int32|11/11|INTEGER|FY1 有效预测的券商数|
|eps_fy1_std|double|11/11|DOUBLE|FY1 各券商预测的标准差(预测分歧)|
|eps_fy2|double|11/11|DOUBLE|FY2(下一年)每股收益一致预期|
|eps_fy2_n|int32|11/11|INTEGER|FY2 有效预测的券商数|
|eps_fwd12m|double|11/11|DOUBLE|未来 12 个月滚动 EPS = (1−w)×FY1 + w×FY2,w 为观察日在当年已过去的比例;FY1、FY2 缺一则为空|
|eps_fy1_up_3m|int32|11/11|INTEGER|近 63 个交易日(约 3 个月)上调 FY1 预测的券商数(与该券商自己上一次预测比)|
|eps_fy1_down_3m|int32|11/11|INTEGER|近 63 个交易日下调 FY1 预测的券商数|
|eps_fy1_rev_1m|double|11/11|DOUBLE|近 21 个交易日 FY1 修正比率 =(上调家数−下调家数)/ eps_fy1_n,范围 −1~1|
|eps_fy1_rev_3m|double|11/11|DOUBLE|近 63 个交易日 FY1 修正比率|
|rating_n|int32|11/11|INTEGER|给出明确评级的券商数。评级写法已归一:如 强推/买进/OUTPERFORM 计买入,谨慎增持/OVERWEIGHT 计增持,HOLD/同步大市 计中性;「未覆盖」「暂无」等不算评级|
|rating_score|double|11/11|DOUBLE|平均评级得分:买入 1、增持 2、中性 3、减持 4、卖出 5,越低越看好(评级写法归一规则见 rating_n)|
|rating_bullish_ratio|double|11/11|DOUBLE|买入与增持占有评级券商的比例|
|tp_median|double|11/11|DOUBLE|一致目标价:各券商目标价(区间取中值)的中位数(元,已换算到观察日股本)|
|tp_n|int32|11/11|INTEGER|给出目标价的券商数|
|latest_report_date|date32[day]|11/11|DATE|本行计入的报告中最新的「源站标注日期」(东财/新浪/巨潮给报告标的日期,不是研报原文落款日),一定早于 trade_date。它表示截至这一天最新计入的是哪天的报告,不是当天出了几份报告:没有新报告时会连续多日不变|
|eps_fy0|double|11/11|DOUBLE|上一年度(FY1−1)实际基本每股收益,只用观察日之前已公告的年报或业绩快报(公告日之后的第一个交易日起才出现),已换算到观察日股本口径;还没公告、或年报公告后又送转而源数据是否已追溯调整无法确认时为空|
|eps_fy0_source|string|11/11|VARCHAR|eps_fy0 的来源:annual 年报 / express 业绩快报(年报出来前)|
|eps_fy0_date|date32[day]|11/11|DATE|eps_fy0 所依据公告的公告日,一定早于 trade_date|
|eps_fy1_growth|double|11/11|DOUBLE|FY1 一致预期 EPS 同比增长率 = eps_fy1 / eps_fy0 − 1(两者同为观察日股本口径)。eps_fy0 小于 0.01 元(零、亏损)或为空时不给数|
|eps_fy2_growth|double|11/11|DOUBLE|FY2 相对 FY1 的预测增长率 = eps_fy2 / eps_fy1 − 1(两者都是一致预期)。eps_fy1 小于 0.01 元时不给数|

<a id="p37"></a>
## cn_estimates/eps_pit_events · 时点版 EPS 预测事件(报告级)

文件 11；页脚行数合计 52,428（不等于去重样本数）；字节 1,701,790。目录：`cn_estimates/eps_pit_events/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|11/11|VARCHAR|证券代码,如 600519.XSHG / 000001.XSHE / 920xxx.XBSE,与「A股日线」相同,可直接合并。北交所一律用 920 开头的新代码(旧的 43/83/87 开头代码已换算),新股申购代码已换成上市代码;新三板、B 股、债券等非 A 股代码不收|
|stock_code|string|11/11|VARCHAR|6 位 A 股代码,即 symbol 的前 6 位(规则同 symbol)|
|fiscal_year|int32|11/11|INTEGER|预测财年|
|broker|string|11/11|VARCHAR|券商(已合并同一公司的更名与写法差异)。仅含持牌证券公司与国际投资银行研究部门|
|reported_broker|string|11/11|VARCHAR|报告原文中的机构名|
|source|string|11/11|VARCHAR|提供本条数值的来源:eastmoney 东方财富研报(结构化字段)/ sina 新浪研报(从正文抽取,原句见 evidence_quote)|
|report_id|string|11/11|VARCHAR|提供本条数值的那个来源的报告编号(东财 infoCode / 新浪 rptid)|
|published_date|date32[day]|11/11|DATE|源站标注日期:提供本条数值的来源给这份报告标的日期(东财 publishDate / 新浪发布日期)。不是研报原文落款日期,东财通常比原文晚 0~4 天;原文日期见 report_date|
|visible_from|date32[day]|11/11|DATE|回测允许使用的起始交易日:源站标注日期之后的第一个沪深共同交易日;日更期间新出现的报告另外不早于我方入库后的第一个可用交易日。同券商同财年下一条事件的 visible_from 就是本条失效日|
|eps|double|11/11|DOUBLE|预测每股收益(元/股,发布时股本口径)|
|prev_eps|double|11/11|DOUBLE|该券商对同一财年的上一次预测(没有则为空)。注意不是上一年度的实际 EPS,不能当同比增长的分母|
|prev_published_date|date32[day]|11/11|DATE|上一次预测的源站标注日期|
|logical_report_id|string|11/11|VARCHAR|同一篇报告的统一编号。东财与新浪关联上的同一篇报告编号相同(L: 开头),整篇只计一次;未关联的为「来源:报告编号」|
|report_date|date32[day]|11/11|DATE|研报原文落款日期。report_date_basis=pdf 为 PDF 首页核对;=cninfo 为关联到巨潮同券商同研究员记录的日期(抽样 57 份 PDF 有 52 份与巨潮一致);没有证据为空,不猜。原文日期不等于公开可得日,回测请用 visible_from|
|report_date_basis|string|11/11|VARCHAR|report_date 的依据:pdf / cninfo / 空|
|first_ingested_at|timestamp[us]|11/11|TIMESTAMP|我方首次采到这条来源记录的时间(北京时间)。2026 年 6~7 月以前的历史是批量回灌时间,不代表当时可得|
|linked_sources|string|11/11|VARCHAR|这篇报告在哪些来源出现过:eastmoney / sina / eastmoney+sina|
|quality_grade|string|11/11|VARCHAR|数值的抽取方式:S_STRUCTURED 东方财富结构化字段;A_RULE 正文按规则解析;A_LLM 模型提议、经程序逐字回原文核验;A_DET / A_DET_FLASH 2016 年以前补采的正文解析(抽检准确率 100% / 97.5%)。约数表述已剔除,不进入本表|
|evidence_quote|string|11/11|VARCHAR|新浪正文里写这组预测的原句,可直接对照(东财结构化字段为空;个别早年报告正文里找不到原句时为空)|

<a id="p38"></a>
## cn_estimates/pit_share_basis · 送转股本口径表

文件 1；页脚行数合计 11,312（不等于去重样本数）；字节 83,156。目录：`cn_estimates/pit_share_basis/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|stock_code|string|1/1|VARCHAR|6 位 A 股代码,即 symbol 的前 6 位(规则同 symbol)|
|symbol|string|1/1|VARCHAR|证券代码,如 600519.XSHG / 000001.XSHE / 920xxx.XBSE,与「A股日线」相同,可直接合并。北交所一律用 920 开头的新代码(旧的 43/83/87 开头代码已换算),新股申购代码已换成上市代码;新三板、B 股、债券等非 A 股代码不收|
|ex_date|date32[day]|1/1|DATE|送股/转增除权日|
|split_ratio|double|1/1|DOUBLE|本次股本扩大倍数 = 1 +(每10股送股+转增)/ 10|
|cum_factor|double|1/1|DOUBLE|截至该除权日的累计倍数。把日期 p 的每股数值换到日期 d:值 × F(p) / F(d),F 取该日或之前最近一条 cum_factor,没有则为 1|

<a id="p39"></a>
## cn_estimates/rating_pit_events · 时点版评级与目标价事件(报告级)

文件 11；页脚行数合计 56,997（不等于去重样本数）；字节 1,772,319。目录：`cn_estimates/rating_pit_events/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|11/11|VARCHAR|证券代码,如 600519.XSHG / 000001.XSHE / 920xxx.XBSE,与「A股日线」相同,可直接合并。北交所一律用 920 开头的新代码(旧的 43/83/87 开头代码已换算),新股申购代码已换成上市代码;新三板、B 股、债券等非 A 股代码不收|
|stock_code|string|11/11|VARCHAR|6 位 A 股代码,即 symbol 的前 6 位(规则同 symbol)|
|broker|string|11/11|VARCHAR|券商(已合并同一公司的更名与写法差异)。仅含持牌证券公司与国际投资银行研究部门|
|reported_broker|string|11/11|VARCHAR|报告原文中的机构名|
|report_id|string|11/11|VARCHAR|报告编号|
|published_date|date32[day]|11/11|DATE|巨潮标注日期(与研报原文落款日期抽样 91% 一致)|
|visible_from|date32[day]|11/11|DATE|开始可见的交易日。同券商下一条事件的 visible_from 就是本条失效日|
|rating|string|11/11|VARCHAR|评级原文(券商原写法,未改动;面板的评级统计按归一后的五档计算)|
|rating_bucket|string|11/11|VARCHAR|评级归类:buy 买入 / add 增持 / neutral 中性 / reduce 减持 / sell 卖出 / other 其他 / none 未评级|
|target_low|double|11/11|DOUBLE|目标价下限(元,发布时股本口径);源数据把上下限写反的已对调,保证 target_low ≤ target_high|
|target_high|double|11/11|DOUBLE|目标价上限(元,发布时股本口径)|
|target_price|double|11/11|DOUBLE|目标价:有上下限取中值,只有一个取该值|
|first_ingested_at|timestamp[us]|11/11|TIMESTAMP|我方首次采到这条巨潮记录的时间(北京时间);2026 年 7 月以前为批量回灌时间|

<a id="p40"></a>
## cn_etf_15m · ETF15分钟线

文件 24；页脚行数合计 5,212,243（不等于去重样本数）；字节 97,346,351。目录：`cn_etf_15m/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|24/24|BIGINT|时间戳|
|symbol|string|24/24|VARCHAR|标的代码|
|open|double|24/24|DOUBLE|开盘价|
|high|double|24/24|DOUBLE|最高价|
|low|double|24/24|DOUBLE|最低价|
|close|double|24/24|DOUBLE|收盘价|
|volume|double|24/24|DOUBLE|成交量(股)|
|amount|double|24/24|DOUBLE|成交额(元)|
|source|string|24/24|VARCHAR|数据来源|

<a id="p41"></a>
## cn_etf_1d · ETF日线

文件 11；页脚行数合计 330,134（不等于去重样本数）；字节 6,121,275。目录：`cn_etf_1d/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|11/11|BIGINT|时间戳|
|symbol|string|11/11|VARCHAR|标的代码|
|open|double|11/11|DOUBLE|开盘价|
|high|double|11/11|DOUBLE|最高价|
|low|double|11/11|DOUBLE|最低价|
|close|double|11/11|DOUBLE|收盘价|
|volume|double|11/11|DOUBLE|成交量(股)|
|amount|double|11/11|DOUBLE|成交额(元)|
|source|string|11/11|VARCHAR|数据来源|

<a id="p42"></a>
## cn_etf_1m · ETF分钟

文件 24；页脚行数合计 78,183,579（不等于去重样本数）；字节 802,636,882。目录：`cn_etf_1m/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|24/24|BIGINT|时间戳|
|symbol|string|24/24|VARCHAR|标的代码|
|open|double|24/24|DOUBLE|开盘价|
|high|double|24/24|DOUBLE|最高价|
|low|double|24/24|DOUBLE|最低价|
|close|double|24/24|DOUBLE|收盘价|
|volume|double|24/24|DOUBLE|成交量(股)|
|amount|double|24/24|DOUBLE|成交额(元)|
|source|string|24/24|VARCHAR|数据来源|

<a id="p43"></a>
## cn_etf_30m · ETF30分钟线

文件 24；页脚行数合计 2,606,123（不等于去重样本数）；字节 50,293,590。目录：`cn_etf_30m/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|24/24|BIGINT|时间戳|
|symbol|string|24/24|VARCHAR|标的代码|
|open|double|24/24|DOUBLE|开盘价|
|high|double|24/24|DOUBLE|最高价|
|low|double|24/24|DOUBLE|最低价|
|close|double|24/24|DOUBLE|收盘价|
|volume|double|24/24|DOUBLE|成交量(股)|
|amount|double|24/24|DOUBLE|成交额(元)|
|source|string|24/24|VARCHAR|数据来源|

<a id="p44"></a>
## cn_etf_5m · ETF5分钟线

文件 24；页脚行数合计 15,636,721（不等于去重样本数）；字节 267,936,359。目录：`cn_etf_5m/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|24/24|BIGINT|时间戳|
|symbol|string|24/24|VARCHAR|标的代码|
|open|double|24/24|DOUBLE|开盘价|
|high|double|24/24|DOUBLE|最高价|
|low|double|24/24|DOUBLE|最低价|
|close|double|24/24|DOUBLE|收盘价|
|volume|double|24/24|DOUBLE|成交量(股)|
|amount|double|24/24|DOUBLE|成交额(元)|
|source|string|24/24|VARCHAR|数据来源|

<a id="p45"></a>
## cn_etf_60m · ETF60分钟线

文件 24；页脚行数合计 1,303,063（不等于去重样本数）；字节 25,910,536。目录：`cn_etf_60m/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|24/24|BIGINT|时间戳|
|symbol|string|24/24|VARCHAR|标的代码|
|open|double|24/24|DOUBLE|开盘价|
|high|double|24/24|DOUBLE|最高价|
|low|double|24/24|DOUBLE|最低价|
|close|double|24/24|DOUBLE|收盘价|
|volume|double|24/24|DOUBLE|成交量(股)|
|amount|double|24/24|DOUBLE|成交额(元)|
|source|string|24/24|VARCHAR|数据来源|

<a id="p46"></a>
## cn_etf_adj/adj_factor · ETF复权因子(除权事件驱动,含份额折算)

文件 1；页脚行数合计 2,914（不等于去重样本数）；字节 12,803。目录：`cn_etf_adj/adj_factor/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|1/1|VARCHAR|标的代码,与 ETF 日线一致(如 512220.XSHG)|
|d|date32[day]|1/1|DATE|生效日:价格从这一天起按新口径(1900-01-01 为起始基准行)|
|hfq_factor|double|1/1|DOUBLE|后复权累计因子(起始为 1;现金分红、份额拆分/合并时变化)|

<a id="p47"></a>
## cn_etf_adj/split_events · ETF份额折算事件(拆分/合并,含拆好的当日净申赎)

文件 1；页脚行数合计 296（不等于去重样本数）；字节 13,971。目录：`cn_etf_adj/split_events/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|1/1|VARCHAR|标的代码,与 ETF 日线一致|
|code|string|1/1|VARCHAR|六位代码,与基金份额表、净值表一致|
|kind|string|1/1|VARCHAR|拆分 / 合并|
|nav_date|date32[day]|1/1|DATE|折算日:净值从这天起按折算后口径|
|ex_date|date32[day]|1/1|DATE|价格生效日:日线价格与成交量从这天起按折算后口径(= adj_factor 的 d)|
|shares_date|date32[day]|1/1|DATE|份额表体现折算的日子(沪市一般等于折算日,深市常在价格生效日)|
|ratio|double|1/1|DOUBLE|折算比例:原来 1 份变成几份(合并小于 1)|
|ratio_factor|double|1/1|DOUBLE|交易所前收盘口径的比值(含折算日溢价,仅供参考)|
|shares_before|double|1/1|DOUBLE|份额表折算前一天的份额(份)|
|shares_after|double|1/1|DOUBLE|份额表折算当天的份额(份)|
|net_creation|double|1/1|DOUBLE|当日真实净申赎 = shares_after − ratio × shares_before(折算后份额口径,份)|
|verified|string|1/1|VARCHAR|nav+shares:净值与份额两边都证实;nav:只有净值证实(2012 年前份额表缺);factor_only:只有交易所口径|
|note|string|1/1|VARCHAR|说明|

<a id="p48"></a>
## cn_etf_monthly · ETF月线

文件 11；页脚行数合计 17,319（不等于去重样本数）；字节 456,432。目录：`cn_etf_monthly/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|11/11|BIGINT|时间戳|
|symbol|string|11/11|VARCHAR|标的代码|
|open|double|11/11|DOUBLE|开盘价|
|high|double|11/11|DOUBLE|最高价|
|low|double|11/11|DOUBLE|最低价|
|close|double|11/11|DOUBLE|收盘价|
|volume|double|11/11|DOUBLE|成交量(股)|
|amount|double|11/11|DOUBLE|成交额(元)|
|source|string|11/11|VARCHAR|数据来源|

<a id="p49"></a>
## cn_etf_nav/money_yield · ETF货币基金收益(万份收益/七日年化)

文件 1；页脚行数合计 92,011（不等于去重样本数）；字节 505,418。目录：`cn_etf_nav/money_yield/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|code|string|1/1|VARCHAR|标的代码|
|date|date32[day]|1/1|DATE|日期|
|million_copies_income|double|1/1|DOUBLE|万份收益(每万份基金份额当日收益,元)|
|seven_days_yield|double|1/1|DOUBLE|七日年化收益率(%)|
|fund_name|string|1/1|VARCHAR|名称|
|source|string|1/1|VARCHAR|数据来源|

<a id="p50"></a>
## cn_etf_nav/nav · ETF基金净值

文件 11；页脚行数合计 323,905（不等于去重样本数）；字节 2,875,614。目录：`cn_etf_nav/nav/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|code|string|11/11|VARCHAR|标的代码|
|date|date32[day]|11/11|DATE|日期|
|unit_nav|double|11/11|DOUBLE|单位净值|
|accum_nav|double|11/11|DOUBLE|累计净值|
|daily_return|double|11/11|DOUBLE|日涨幅(%)|
|fund_name|string|11/11|VARCHAR|名称|
|source|string|11/11|VARCHAR|数据来源|

<a id="p51"></a>
## cn_etf_tick · ETF逐笔成交(Tick)

文件 24；页脚行数合计 300,274,525（不等于去重样本数）；字节 1,116,302,035。目录：`cn_etf_tick/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|code|string|24/24|VARCHAR|基金代码，六位数字，不含交易所后缀，如 510300|
|trade_date|date32[day]|24/24|DATE|交易日|
|seq|int32|24/24|INTEGER|当日该基金内的成交序号，自 0 递增。时间精度为分钟，分钟内成交先后顺序由本字段保留|
|t|string|24/24|VARCHAR|成交时间，格式 HH:MM，精度为分钟|
|price|double|24/24|DOUBLE|成交价，单位元，三位小数|
|volume|int64|24/24|BIGINT|成交量，单位股（份）。与 ETF 各周期 K 线一致；注意 A股逐笔的单位是手|
|bs|int8|24/24|TINYINT|主动成交方向：0 主动买，1 主动卖，2 中性（集合竞价等），5 盘后固定价格交易，8 开盘集合竞价期间的撮合价记录（成交量恒为 0，不是成交）|

<a id="p52"></a>
## cn_etf_weekly · ETF周线

文件 11；页脚行数合计 70,354（不等于去重样本数）；字节 1,545,731。目录：`cn_etf_weekly/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|11/11|BIGINT|时间戳|
|symbol|string|11/11|VARCHAR|标的代码|
|open|double|11/11|DOUBLE|开盘价|
|high|double|11/11|DOUBLE|最高价|
|low|double|11/11|DOUBLE|最低价|
|close|double|11/11|DOUBLE|收盘价|
|volume|double|11/11|DOUBLE|成交量(股)|
|amount|double|11/11|DOUBLE|成交额(元)|
|source|string|11/11|VARCHAR|数据来源|

<a id="p53"></a>
## cn_factor_daily · ★每日技术因子(不复权+后复权)

文件 2；页脚行数合计 1,168,862（不等于去重样本数）；字节 821,406,238。目录：`cn_factor_daily/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-11, 2026

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|2/2|VARCHAR|股票代码,形如 600519.SH|
|trade_date|date32[day]|2/2|DATE|交易日|
|open|double|2/2|DOUBLE|开盘价(不复权)|
|open_hfq|double|2/2|DOUBLE|开盘价(后复权)|
|high|double|2/2|DOUBLE|最高价(不复权)|
|high_hfq|double|2/2|DOUBLE|最高价(后复权)|
|low|double|2/2|DOUBLE|最低价(不复权)|
|low_hfq|double|2/2|DOUBLE|最低价(后复权)|
|close|double|2/2|DOUBLE|收盘价(不复权)|
|close_hfq|double|2/2|DOUBLE|收盘价(后复权)|
|pre_close|double|2/2|DOUBLE|昨收价(不复权)|
|change|double|2/2|DOUBLE|涨跌额(不复权)|
|pct_chg|double|2/2|DOUBLE|涨跌幅(%)|
|vol|double|2/2|DOUBLE|成交量(手)|
|amount|double|2/2|DOUBLE|成交额(千元)|
|turnover_rate|double|2/2|DOUBLE|换手率(%)|
|turnover_rate_f|double|2/2|DOUBLE|换手率(自由流通股,%)|
|volume_ratio|double|2/2|DOUBLE|量比|
|pe|double|2/2|DOUBLE|市盈率|
|pe_ttm|double|2/2|DOUBLE|市盈率 TTM|
|pb|double|2/2|DOUBLE|市净率|
|ps|double|2/2|DOUBLE|市销率|
|ps_ttm|double|2/2|DOUBLE|市销率 TTM|
|dv_ratio|double|2/2|DOUBLE|股息率(%)|
|dv_ttm|double|2/2|DOUBLE|股息率 TTM(%)|
|total_share|double|2/2|DOUBLE|总股本(万股)|
|float_share|double|2/2|DOUBLE|流通股本(万股)|
|free_share|double|2/2|DOUBLE|自由流通股本(万股)|
|total_mv|double|2/2|DOUBLE|总市值(万元)|
|circ_mv|double|2/2|DOUBLE|流通市值(万元)|
|adj_factor|double|2/2|DOUBLE|复权因子|
|asi_bfq|double|2/2|DOUBLE|振动升降指标 ASI(不复权)|
|asi_hfq|double|2/2|DOUBLE|振动升降指标 ASI(后复权)|
|asit_bfq|double|2/2|DOUBLE|ASI 均线(不复权)|
|asit_hfq|double|2/2|DOUBLE|ASI 均线(后复权)|
|atr_bfq|double|2/2|DOUBLE|真实波幅均值 ATR(不复权)|
|atr_hfq|double|2/2|DOUBLE|真实波幅均值 ATR(后复权)|
|bbi_bfq|double|2/2|DOUBLE|多空指标 BBI(不复权)|
|bbi_hfq|double|2/2|DOUBLE|多空指标 BBI(后复权)|
|bias1_bfq|double|2/2|DOUBLE|乖离率 BIAS1(不复权)|
|bias1_hfq|double|2/2|DOUBLE|乖离率 BIAS1(后复权)|
|bias2_bfq|double|2/2|DOUBLE|乖离率 BIAS2(不复权)|
|bias2_hfq|double|2/2|DOUBLE|乖离率 BIAS2(后复权)|
|bias3_bfq|double|2/2|DOUBLE|乖离率 BIAS3(不复权)|
|bias3_hfq|double|2/2|DOUBLE|乖离率 BIAS3(后复权)|
|boll_lower_bfq|double|2/2|DOUBLE|布林带下轨(不复权)|
|boll_lower_hfq|double|2/2|DOUBLE|布林带下轨(后复权)|
|boll_mid_bfq|double|2/2|DOUBLE|布林带中轨(不复权)|
|boll_mid_hfq|double|2/2|DOUBLE|布林带中轨(后复权)|
|boll_upper_bfq|double|2/2|DOUBLE|布林带上轨(不复权)|
|boll_upper_hfq|double|2/2|DOUBLE|布林带上轨(后复权)|
|brar_ar_bfq|double|2/2|DOUBLE|人气指标 AR(不复权)|
|brar_ar_hfq|double|2/2|DOUBLE|人气指标 AR(后复权)|
|brar_br_bfq|double|2/2|DOUBLE|意愿指标 BR(不复权)|
|brar_br_hfq|double|2/2|DOUBLE|意愿指标 BR(后复权)|
|cci_bfq|double|2/2|DOUBLE|顺势指标 CCI(不复权)|
|cci_hfq|double|2/2|DOUBLE|顺势指标 CCI(后复权)|
|cr_bfq|double|2/2|DOUBLE|能量指标 CR(不复权)|
|cr_hfq|double|2/2|DOUBLE|能量指标 CR(后复权)|
|dfma_dif_bfq|double|2/2|DOUBLE|平行线差 DMA 的 DIF(不复权)|
|dfma_dif_hfq|double|2/2|DOUBLE|平行线差 DMA 的 DIF(后复权)|
|dfma_difma_bfq|double|2/2|DOUBLE|平行线差 DMA 的 DIFMA(不复权)|
|dfma_difma_hfq|double|2/2|DOUBLE|平行线差 DMA 的 DIFMA(后复权)|
|dmi_adx_bfq|double|2/2|DOUBLE|趋向指标 ADX(不复权)|
|dmi_adx_hfq|double|2/2|DOUBLE|趋向指标 ADX(后复权)|
|dmi_adxr_bfq|double|2/2|DOUBLE|趋向指标 ADXR(不复权)|
|dmi_adxr_hfq|double|2/2|DOUBLE|趋向指标 ADXR(后复权)|
|dmi_mdi_bfq|double|2/2|DOUBLE|趋向指标 MDI(不复权)|
|dmi_mdi_hfq|double|2/2|DOUBLE|趋向指标 MDI(后复权)|
|dmi_pdi_bfq|double|2/2|DOUBLE|趋向指标 PDI(不复权)|
|dmi_pdi_hfq|double|2/2|DOUBLE|趋向指标 PDI(后复权)|
|downdays|double|2/2|DOUBLE|连跌天数|
|updays|double|2/2|DOUBLE|连涨天数|
|dpo_bfq|double|2/2|DOUBLE|区间震荡线 DPO(不复权)|
|dpo_hfq|double|2/2|DOUBLE|区间震荡线 DPO(后复权)|
|madpo_bfq|double|2/2|DOUBLE|DPO 均线(不复权)|
|madpo_hfq|double|2/2|DOUBLE|DPO 均线(后复权)|
|ema_bfq_10|double|2/2|DOUBLE|10 日指数均线(不复权)|
|ema_bfq_20|double|2/2|DOUBLE|20 日指数均线(不复权)|
|ema_bfq_250|double|2/2|DOUBLE|250 日指数均线(不复权)|
|ema_bfq_30|double|2/2|DOUBLE|30 日指数均线(不复权)|
|ema_bfq_5|double|2/2|DOUBLE|5 日指数均线(不复权)|
|ema_bfq_60|double|2/2|DOUBLE|60 日指数均线(不复权)|
|ema_bfq_90|double|2/2|DOUBLE|90 日指数均线(不复权)|
|ema_hfq_10|double|2/2|DOUBLE|10 日指数均线(后复权)|
|ema_hfq_20|double|2/2|DOUBLE|20 日指数均线(后复权)|
|ema_hfq_250|double|2/2|DOUBLE|250 日指数均线(后复权)|
|ema_hfq_30|double|2/2|DOUBLE|30 日指数均线(后复权)|
|ema_hfq_5|double|2/2|DOUBLE|5 日指数均线(后复权)|
|ema_hfq_60|double|2/2|DOUBLE|60 日指数均线(后复权)|
|ema_hfq_90|double|2/2|DOUBLE|90 日指数均线(后复权)|
|emv_bfq|double|2/2|DOUBLE|简易波动指标 EMV(不复权)|
|emv_hfq|double|2/2|DOUBLE|简易波动指标 EMV(后复权)|
|maemv_bfq|double|2/2|DOUBLE|EMV 均线(不复权)|
|maemv_hfq|double|2/2|DOUBLE|EMV 均线(后复权)|
|expma_12_bfq|double|2/2|DOUBLE|指数平均数 EXPMA(12)(不复权)|
|expma_12_hfq|double|2/2|DOUBLE|指数平均数 EXPMA(12)(后复权)|
|expma_50_bfq|double|2/2|DOUBLE|指数平均数 EXPMA(50)(不复权)|
|expma_50_hfq|double|2/2|DOUBLE|指数平均数 EXPMA(50)(后复权)|
|kdj_bfq|double|2/2|DOUBLE|随机指标 KDJ 的 J(不复权)|
|kdj_hfq|double|2/2|DOUBLE|随机指标 KDJ 的 J(后复权)|
|kdj_d_bfq|double|2/2|DOUBLE|随机指标 KDJ 的 D(不复权)|
|kdj_d_hfq|double|2/2|DOUBLE|随机指标 KDJ 的 D(后复权)|
|kdj_k_bfq|double|2/2|DOUBLE|随机指标 KDJ 的 K(不复权)|
|kdj_k_hfq|double|2/2|DOUBLE|随机指标 KDJ 的 K(后复权)|
|ktn_down_bfq|double|2/2|DOUBLE|肯特纳通道下轨(不复权)|
|ktn_down_hfq|double|2/2|DOUBLE|肯特纳通道下轨(后复权)|
|ktn_mid_bfq|double|2/2|DOUBLE|肯特纳通道中轨(不复权)|
|ktn_mid_hfq|double|2/2|DOUBLE|肯特纳通道中轨(后复权)|
|ktn_upper_bfq|double|2/2|DOUBLE|肯特纳通道上轨(不复权)|
|ktn_upper_hfq|double|2/2|DOUBLE|肯特纳通道上轨(后复权)|
|lowdays|double|2/2|DOUBLE|距前低天数(近期新低)|
|topdays|double|2/2|DOUBLE|距前高天数(近期新高)|
|ma_bfq_10|double|2/2|DOUBLE|10 日均线(不复权)|
|ma_bfq_20|double|2/2|DOUBLE|20 日均线(不复权)|
|ma_bfq_250|double|2/2|DOUBLE|250 日均线(不复权)|
|ma_bfq_30|double|2/2|DOUBLE|30 日均线(不复权)|
|ma_bfq_5|double|2/2|DOUBLE|5 日均线(不复权)|
|ma_bfq_60|double|2/2|DOUBLE|60 日均线(不复权)|
|ma_bfq_90|double|2/2|DOUBLE|90 日均线(不复权)|
|ma_hfq_10|double|2/2|DOUBLE|10 日均线(后复权)|
|ma_hfq_20|double|2/2|DOUBLE|20 日均线(后复权)|
|ma_hfq_250|double|2/2|DOUBLE|250 日均线(后复权)|
|ma_hfq_30|double|2/2|DOUBLE|30 日均线(后复权)|
|ma_hfq_5|double|2/2|DOUBLE|5 日均线(后复权)|
|ma_hfq_60|double|2/2|DOUBLE|60 日均线(后复权)|
|ma_hfq_90|double|2/2|DOUBLE|90 日均线(后复权)|
|macd_bfq|double|2/2|DOUBLE|MACD 柱(不复权)|
|macd_hfq|double|2/2|DOUBLE|MACD 柱(后复权)|
|macd_dea_bfq|double|2/2|DOUBLE|MACD 的 DEA(不复权)|
|macd_dea_hfq|double|2/2|DOUBLE|MACD 的 DEA(后复权)|
|macd_dif_bfq|double|2/2|DOUBLE|MACD 的 DIF(不复权)|
|macd_dif_hfq|double|2/2|DOUBLE|MACD 的 DIF(后复权)|
|mass_bfq|double|2/2|DOUBLE|梅斯线 MASS(不复权)|
|mass_hfq|double|2/2|DOUBLE|梅斯线 MASS(后复权)|
|ma_mass_bfq|double|2/2|DOUBLE|MASS 均线(不复权)|
|ma_mass_hfq|double|2/2|DOUBLE|MASS 均线(后复权)|
|mfi_bfq|double|2/2|DOUBLE|资金流量指标 MFI(不复权)|
|mfi_hfq|double|2/2|DOUBLE|资金流量指标 MFI(后复权)|
|mtm_bfq|double|2/2|DOUBLE|动量指标 MTM(不复权)|
|mtm_hfq|double|2/2|DOUBLE|动量指标 MTM(后复权)|
|mtmma_bfq|double|2/2|DOUBLE|MTM 均线(不复权)|
|mtmma_hfq|double|2/2|DOUBLE|MTM 均线(后复权)|
|obv_bfq|double|2/2|DOUBLE|能量潮 OBV(不复权)|
|obv_hfq|double|2/2|DOUBLE|能量潮 OBV(后复权)|
|psy_bfq|double|2/2|DOUBLE|心理线 PSY(不复权)|
|psy_hfq|double|2/2|DOUBLE|心理线 PSY(后复权)|
|psyma_bfq|double|2/2|DOUBLE|PSY 均线(不复权)|
|psyma_hfq|double|2/2|DOUBLE|PSY 均线(后复权)|
|roc_bfq|double|2/2|DOUBLE|变动率 ROC(不复权)|
|roc_hfq|double|2/2|DOUBLE|变动率 ROC(后复权)|
|maroc_bfq|double|2/2|DOUBLE|ROC 均线(不复权)|
|maroc_hfq|double|2/2|DOUBLE|ROC 均线(后复权)|
|rsi_bfq_12|double|2/2|DOUBLE|12 日相对强弱 RSI(不复权)|
|rsi_bfq_24|double|2/2|DOUBLE|24 日相对强弱 RSI(不复权)|
|rsi_bfq_6|double|2/2|DOUBLE|6 日相对强弱 RSI(不复权)|
|rsi_hfq_12|double|2/2|DOUBLE|12 日相对强弱 RSI(后复权)|
|rsi_hfq_24|double|2/2|DOUBLE|24 日相对强弱 RSI(后复权)|
|rsi_hfq_6|double|2/2|DOUBLE|6 日相对强弱 RSI(后复权)|
|taq_down_bfq|double|2/2|DOUBLE|唐安奇通道下轨(不复权)|
|taq_down_hfq|double|2/2|DOUBLE|唐安奇通道下轨(后复权)|
|taq_mid_bfq|double|2/2|DOUBLE|唐安奇通道中轨(不复权)|
|taq_mid_hfq|double|2/2|DOUBLE|唐安奇通道中轨(后复权)|
|taq_up_bfq|double|2/2|DOUBLE|唐安奇通道上轨(不复权)|
|taq_up_hfq|double|2/2|DOUBLE|唐安奇通道上轨(后复权)|
|trix_bfq|double|2/2|DOUBLE|三重指数平滑 TRIX(不复权)|
|trix_hfq|double|2/2|DOUBLE|三重指数平滑 TRIX(后复权)|
|trma_bfq|double|2/2|DOUBLE|TRIX 均线(不复权)|
|trma_hfq|double|2/2|DOUBLE|TRIX 均线(后复权)|
|vr_bfq|double|2/2|DOUBLE|成交量变异率 VR(不复权)|
|vr_hfq|double|2/2|DOUBLE|成交量变异率 VR(后复权)|
|wr_bfq|double|2/2|DOUBLE|威廉指标 WR(不复权)|
|wr_hfq|double|2/2|DOUBLE|威廉指标 WR(后复权)|
|wr1_bfq|double|2/2|DOUBLE|威廉指标 WR1(不复权)|
|wr1_hfq|double|2/2|DOUBLE|威廉指标 WR1(后复权)|
|xsii_td1_bfq|double|2/2|DOUBLE|薛斯通道 II TD1(不复权)|
|xsii_td1_hfq|double|2/2|DOUBLE|薛斯通道 II TD1(后复权)|
|xsii_td2_bfq|double|2/2|DOUBLE|薛斯通道 II TD2(不复权)|
|xsii_td2_hfq|double|2/2|DOUBLE|薛斯通道 II TD2(后复权)|
|xsii_td3_bfq|double|2/2|DOUBLE|薛斯通道 II TD3(不复权)|
|xsii_td3_hfq|double|2/2|DOUBLE|薛斯通道 II TD3(后复权)|
|xsii_td4_bfq|double|2/2|DOUBLE|薛斯通道 II TD4(不复权)|
|xsii_td4_hfq|double|2/2|DOUBLE|薛斯通道 II TD4(后复权)|

<a id="p54"></a>
## cn_fin_statements/balance · 资产负债表(统一·同花顺)

文件 5；页脚行数合计 70,634（不等于去重样本数）；字节 45,675,407。目录：`cn_fin_statements/balance/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2024, 2025, 2026-03, 2026-06, 2026-09

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|5/5|VARCHAR|标的代码|
|report_date|date32[day]|5/5|DATE|报告期|
|notice_date|date32[day]|5/5|DATE|公告日期|
|SECUCODE|string|5/5|VARCHAR|标的代码（带交易所后缀）|
|SECURITY_CODE|string|5/5|VARCHAR|标的代码|
|SECURITY_NAME_ABBR|string|5/5|VARCHAR|标的简称|
|ORG_CODE|string|5/5|VARCHAR|代码|
|ORG_TYPE|string|5/5|VARCHAR|类型|
|REPORT_DATE_1|string|5/5|VARCHAR|日期|
|REPORT_TYPE|string|5/5|VARCHAR|类型|
|REPORT_DATE_NAME|string|5/5|VARCHAR|名称|
|SECURITY_TYPE_CODE|string|5/5|VARCHAR|代码|
|NOTICE_DATE_1|string|5/5|VARCHAR|日期|
|UPDATE_DATE|string|5/5|VARCHAR|更新日期|
|CURRENCY|string|5/5|VARCHAR|计价货币|
|ACCEPT_DEPOSIT_INTERBANK|double|5/5|DOUBLE|未列|
|ACCOUNTS_PAYABLE|double|5/5|DOUBLE|应付账款|
|ACCOUNTS_RECE|double|5/5|DOUBLE|应收账款|
|ACCRUED_EXPENSE|double|5/5|DOUBLE|未列|
|ADVANCE_RECEIVABLES|double|5/5|DOUBLE|未列|
|AGENT_TRADE_SECURITY|double|5/5|DOUBLE|未列|
|AGENT_UNDERWRITE_SECURITY|double|5/5|DOUBLE|未列|
|AMORTIZE_COST_FINASSET|double|5/5|DOUBLE|未列|
|AMORTIZE_COST_FINLIAB|double|5/5|DOUBLE|未列|
|AMORTIZE_COST_NCFINASSET|double|5/5|DOUBLE|未列|
|AMORTIZE_COST_NCFINLIAB|double|5/5|DOUBLE|未列|
|APPOINT_FVTPL_FINASSET|double|5/5|DOUBLE|未列|
|APPOINT_FVTPL_FINLIAB|double|5/5|DOUBLE|未列|
|ASSET_BALANCE|double|5/5|DOUBLE|未列|
|ASSET_OTHER|double|5/5|DOUBLE|未列|
|ASSIGN_CASH_DIVIDEND|double|5/5|DOUBLE|未列|
|AVAILABLE_SALE_FINASSET|double|5/5|DOUBLE|未列|
|BOND_PAYABLE|double|5/5|DOUBLE|应付债券|
|BORROW_FUND|double|5/5|DOUBLE|未列|
|BUY_RESALE_FINASSET|double|5/5|DOUBLE|未列|
|CAPITAL_RESERVE|double|5/5|DOUBLE|资本公积|
|CIP|double|5/5|DOUBLE|在建工程|
|CONSUMPTIVE_BIOLOGICAL_ASSET|double|5/5|DOUBLE|未列|
|CONTRACT_ASSET|double|5/5|DOUBLE|合同资产|
|CONTRACT_LIAB|double|5/5|DOUBLE|合同负债|
|CONVERT_DIFF|double|5/5|DOUBLE|未列|
|CREDITOR_INVEST|double|5/5|DOUBLE|未列|
|CURRENT_ASSET_BALANCE|double|5/5|DOUBLE|未列|
|CURRENT_ASSET_OTHER|double|5/5|DOUBLE|未列|
|CURRENT_LIAB_BALANCE|double|5/5|DOUBLE|未列|
|CURRENT_LIAB_OTHER|double|5/5|DOUBLE|未列|
|DEFER_INCOME|double|5/5|DOUBLE|未列|
|DEFER_INCOME_1YEAR|double|5/5|DOUBLE|未列|
|DEFER_TAX_ASSET|double|5/5|DOUBLE|递延所得税资产|
|DEFER_TAX_LIAB|double|5/5|DOUBLE|递延所得税负债|
|DERIVE_FINASSET|double|5/5|DOUBLE|未列|
|DERIVE_FINLIAB|double|5/5|DOUBLE|未列|
|DEVELOP_EXPENSE|double|5/5|DOUBLE|开发支出|
|DIV_HOLDSALE_ASSET|double|5/5|DOUBLE|未列|
|DIV_HOLDSALE_LIAB|double|5/5|DOUBLE|未列|
|DIVIDEND_PAYABLE|double|5/5|DOUBLE|未列|
|DIVIDEND_RECE|double|5/5|DOUBLE|未列|
|EQUITY_BALANCE|double|5/5|DOUBLE|未列|
|EQUITY_OTHER|double|5/5|DOUBLE|未列|
|EXPORT_REFUND_RECE|double|5/5|DOUBLE|未列|
|FEE_COMMISSION_PAYABLE|double|5/5|DOUBLE|未列|
|FIN_FUND|double|5/5|DOUBLE|未列|
|FINANCE_RECE|double|5/5|DOUBLE|未列|
|FIXED_ASSET|double|5/5|DOUBLE|固定资产|
|FIXED_ASSET_DISPOSAL|double|5/5|DOUBLE|未列|
|FVTOCI_FINASSET|double|5/5|DOUBLE|未列|
|FVTOCI_NCFINASSET|double|5/5|DOUBLE|未列|
|FVTPL_FINASSET|double|5/5|DOUBLE|未列|
|FVTPL_FINLIAB|double|5/5|DOUBLE|未列|
|GENERAL_RISK_RESERVE|double|5/5|DOUBLE|未列|
|GOODWILL|double|5/5|DOUBLE|商誉|
|HOLD_MATURITY_INVEST|double|5/5|DOUBLE|未列|
|HOLDSALE_ASSET|double|5/5|DOUBLE|未列|
|HOLDSALE_LIAB|double|5/5|DOUBLE|未列|
|INSURANCE_CONTRACT_RESERVE|double|5/5|DOUBLE|未列|
|INTANGIBLE_ASSET|double|5/5|DOUBLE|无形资产|
|INTEREST_PAYABLE|double|5/5|DOUBLE|未列|
|INTEREST_RECE|double|5/5|DOUBLE|未列|
|INTERNAL_PAYABLE|double|5/5|DOUBLE|未列|
|INTERNAL_RECE|double|5/5|DOUBLE|未列|
|INVENTORY|double|5/5|DOUBLE|存货|
|INVEST_REALESTATE|double|5/5|DOUBLE|投资性房地产|
|LEASE_LIAB|double|5/5|DOUBLE|租赁负债|
|LEND_FUND|double|5/5|DOUBLE|未列|
|LIAB_BALANCE|double|5/5|DOUBLE|未列|
|LIAB_EQUITY_BALANCE|double|5/5|DOUBLE|未列|
|LIAB_EQUITY_OTHER|double|5/5|DOUBLE|未列|
|LIAB_OTHER|double|5/5|DOUBLE|未列|
|LOAN_ADVANCE|double|5/5|DOUBLE|未列|
|LOAN_PBC|double|5/5|DOUBLE|未列|
|LONG_EQUITY_INVEST|double|5/5|DOUBLE|长期股权投资|
|LONG_LOAN|double|5/5|DOUBLE|长期借款|
|LONG_PAYABLE|double|5/5|DOUBLE|未列|
|LONG_PREPAID_EXPENSE|double|5/5|DOUBLE|长期待摊费用|
|LONG_RECE|double|5/5|DOUBLE|未列|
|LONG_STAFFSALARY_PAYABLE|double|5/5|DOUBLE|未列|
|MINORITY_EQUITY|double|5/5|DOUBLE|未列|
|MONETARYFUNDS|double|5/5|DOUBLE|货币资金|
|NONCURRENT_ASSET_1YEAR|double|5/5|DOUBLE|未列|
|NONCURRENT_ASSET_BALANCE|double|5/5|DOUBLE|未列|
|NONCURRENT_ASSET_OTHER|double|5/5|DOUBLE|未列|
|NONCURRENT_LIAB_1YEAR|double|5/5|DOUBLE|未列|
|NONCURRENT_LIAB_BALANCE|double|5/5|DOUBLE|未列|
|NONCURRENT_LIAB_OTHER|double|5/5|DOUBLE|未列|
|NOTE_ACCOUNTS_PAYABLE|double|5/5|DOUBLE|未列|
|NOTE_ACCOUNTS_RECE|double|5/5|DOUBLE|未列|
|NOTE_PAYABLE|double|5/5|DOUBLE|未列|
|NOTE_RECE|double|5/5|DOUBLE|未列|
|OIL_GAS_ASSET|double|5/5|DOUBLE|未列|
|OTHER_COMPRE_INCOME|double|5/5|DOUBLE|其他综合收益|
|OTHER_CREDITOR_INVEST|double|5/5|DOUBLE|未列|
|OTHER_CURRENT_ASSET|double|5/5|DOUBLE|未列|
|OTHER_CURRENT_LIAB|double|5/5|DOUBLE|未列|
|OTHER_EQUITY_INVEST|double|5/5|DOUBLE|未列|
|OTHER_EQUITY_OTHER|double|5/5|DOUBLE|未列|
|OTHER_EQUITY_TOOL|double|5/5|DOUBLE|未列|
|OTHER_NONCURRENT_ASSET|double|5/5|DOUBLE|未列|
|OTHER_NONCURRENT_FINASSET|double|5/5|DOUBLE|未列|
|OTHER_NONCURRENT_LIAB|double|5/5|DOUBLE|未列|
|OTHER_PAYABLE|double|5/5|DOUBLE|其他应付款|
|OTHER_RECE|double|5/5|DOUBLE|其他应收款|
|PARENT_EQUITY_BALANCE|double|5/5|DOUBLE|未列|
|PARENT_EQUITY_OTHER|double|5/5|DOUBLE|未列|
|PERPETUAL_BOND|double|5/5|DOUBLE|未列|
|PERPETUAL_BOND_PAYBALE|double|5/5|DOUBLE|未列|
|PREDICT_CURRENT_LIAB|double|5/5|DOUBLE|未列|
|PREDICT_LIAB|double|5/5|DOUBLE|未列|
|PREFERRED_SHARES|double|5/5|DOUBLE|股本|
|PREFERRED_SHARES_PAYBALE|double|5/5|DOUBLE|股本|
|PREMIUM_RECE|double|5/5|DOUBLE|未列|
|PREPAYMENT|double|5/5|DOUBLE|预付款项|
|PRODUCTIVE_BIOLOGY_ASSET|double|5/5|DOUBLE|未列|
|PROJECT_MATERIAL|double|5/5|DOUBLE|未列|
|RC_RESERVE_RECE|double|5/5|DOUBLE|未列|
|REINSURE_PAYABLE|double|5/5|DOUBLE|未列|
|REINSURE_RECE|double|5/5|DOUBLE|未列|
|SELL_REPO_FINASSET|double|5/5|DOUBLE|未列|
|SETTLE_EXCESS_RESERVE|double|5/5|DOUBLE|未列|
|SHARE_CAPITAL|double|5/5|DOUBLE|实收资本（股本）|
|SHORT_BOND_PAYABLE|double|5/5|DOUBLE|未列|
|SHORT_FIN_PAYABLE|double|5/5|DOUBLE|未列|
|SHORT_LOAN|double|5/5|DOUBLE|短期借款|
|SPECIAL_PAYABLE|double|5/5|DOUBLE|未列|
|SPECIAL_RESERVE|double|5/5|DOUBLE|未列|
|STAFF_SALARY_PAYABLE|double|5/5|DOUBLE|应付职工薪酬|
|SUBSIDY_RECE|double|5/5|DOUBLE|未列|
|SURPLUS_RESERVE|double|5/5|DOUBLE|盈余公积|
|TAX_PAYABLE|double|5/5|DOUBLE|应交税费|
|TOTAL_ASSETS|double|5/5|DOUBLE|资产总计|
|TOTAL_CURRENT_ASSETS|double|5/5|DOUBLE|流动资产合计|
|TOTAL_CURRENT_LIAB|double|5/5|DOUBLE|流动负债合计|
|TOTAL_EQUITY|double|5/5|DOUBLE|所有者权益合计|
|TOTAL_LIAB_EQUITY|double|5/5|DOUBLE|负债和所有者权益总计|
|TOTAL_LIABILITIES|double|5/5|DOUBLE|负债合计|
|TOTAL_NONCURRENT_ASSETS|double|5/5|DOUBLE|非流动资产合计|
|TOTAL_NONCURRENT_LIAB|double|5/5|DOUBLE|非流动负债合计|
|TOTAL_OTHER_PAYABLE|double|5/5|DOUBLE|未列|
|TOTAL_OTHER_RECE|double|5/5|DOUBLE|未列|
|TOTAL_PARENT_EQUITY|double|5/5|DOUBLE|归属母公司所有者权益合计|
|TRADE_FINASSET|double|5/5|DOUBLE|未列|
|TRADE_FINASSET_NOTFVTPL|double|5/5|DOUBLE|未列|
|TRADE_FINLIAB|double|5/5|DOUBLE|未列|
|TRADE_FINLIAB_NOTFVTPL|double|5/5|DOUBLE|未列|
|TREASURY_SHARES|double|5/5|DOUBLE|库存股|
|UNASSIGN_RPOFIT|double|5/5|DOUBLE|未分配利润|
|UNCONFIRM_INVEST_LOSS|double|5/5|DOUBLE|未列|
|USERIGHT_ASSET|double|5/5|DOUBLE|未列|
|ACCEPT_DEPOSIT_INTERBANK_YOY|double|5/5|DOUBLE|未列|
|ACCOUNTS_PAYABLE_YOY|double|5/5|DOUBLE|应付账款（同比）|
|ACCOUNTS_RECE_YOY|double|5/5|DOUBLE|应收账款（同比）|
|ACCRUED_EXPENSE_YOY|double|5/5|DOUBLE|未列|
|ADVANCE_RECEIVABLES_YOY|double|5/5|DOUBLE|未列|
|AGENT_TRADE_SECURITY_YOY|double|5/5|DOUBLE|未列|
|AGENT_UNDERWRITE_SECURITY_YOY|double|5/5|DOUBLE|未列|
|AMORTIZE_COST_FINASSET_YOY|double|5/5|DOUBLE|未列|
|AMORTIZE_COST_FINLIAB_YOY|double|5/5|DOUBLE|未列|
|AMORTIZE_COST_NCFINASSET_YOY|double|5/5|DOUBLE|未列|
|AMORTIZE_COST_NCFINLIAB_YOY|double|5/5|DOUBLE|未列|
|APPOINT_FVTPL_FINASSET_YOY|double|5/5|DOUBLE|未列|
|APPOINT_FVTPL_FINLIAB_YOY|double|5/5|DOUBLE|未列|
|ASSET_BALANCE_YOY|double|5/5|DOUBLE|未列|
|ASSET_OTHER_YOY|double|5/5|DOUBLE|未列|
|ASSIGN_CASH_DIVIDEND_YOY|double|5/5|DOUBLE|未列|
|AVAILABLE_SALE_FINASSET_YOY|double|5/5|DOUBLE|未列|
|BOND_PAYABLE_YOY|double|5/5|DOUBLE|应付债券（同比）|
|BORROW_FUND_YOY|double|5/5|DOUBLE|未列|
|BUY_RESALE_FINASSET_YOY|double|5/5|DOUBLE|未列|
|CAPITAL_RESERVE_YOY|double|5/5|DOUBLE|资本公积（同比）|
|CIP_YOY|double|5/5|DOUBLE|在建工程（同比）|
|CONSUMPTIVE_BIOLOGICAL_ASSET_YOY|double|5/5|DOUBLE|未列|
|CONTRACT_ASSET_YOY|double|5/5|DOUBLE|合同资产（同比）|
|CONTRACT_LIAB_YOY|double|5/5|DOUBLE|合同负债（同比）|
|CONVERT_DIFF_YOY|double|5/5|DOUBLE|未列|
|CREDITOR_INVEST_YOY|double|5/5|DOUBLE|未列|
|CURRENT_ASSET_BALANCE_YOY|double|5/5|DOUBLE|未列|
|CURRENT_ASSET_OTHER_YOY|double|5/5|DOUBLE|未列|
|CURRENT_LIAB_BALANCE_YOY|double|5/5|DOUBLE|未列|
|CURRENT_LIAB_OTHER_YOY|double|5/5|DOUBLE|未列|
|DEFER_INCOME_1YEAR_YOY|double|5/5|DOUBLE|未列|
|DEFER_INCOME_YOY|double|5/5|DOUBLE|未列|
|DEFER_TAX_ASSET_YOY|double|5/5|DOUBLE|递延所得税资产（同比）|
|DEFER_TAX_LIAB_YOY|double|5/5|DOUBLE|递延所得税负债（同比）|
|DERIVE_FINASSET_YOY|double|5/5|DOUBLE|未列|
|DERIVE_FINLIAB_YOY|double|5/5|DOUBLE|未列|
|DEVELOP_EXPENSE_YOY|double|5/5|DOUBLE|开发支出（同比）|
|DIV_HOLDSALE_ASSET_YOY|double|5/5|DOUBLE|未列|
|DIV_HOLDSALE_LIAB_YOY|double|5/5|DOUBLE|未列|
|DIVIDEND_PAYABLE_YOY|double|5/5|DOUBLE|未列|
|DIVIDEND_RECE_YOY|double|5/5|DOUBLE|未列|
|EQUITY_BALANCE_YOY|double|5/5|DOUBLE|未列|
|EQUITY_OTHER_YOY|double|5/5|DOUBLE|未列|
|EXPORT_REFUND_RECE_YOY|double|5/5|DOUBLE|未列|
|FEE_COMMISSION_PAYABLE_YOY|double|5/5|DOUBLE|未列|
|FIN_FUND_YOY|double|5/5|DOUBLE|未列|
|FINANCE_RECE_YOY|double|5/5|DOUBLE|未列|
|FIXED_ASSET_DISPOSAL_YOY|double|5/5|DOUBLE|未列|
|FIXED_ASSET_YOY|double|5/5|DOUBLE|固定资产（同比）|
|FVTOCI_FINASSET_YOY|double|5/5|DOUBLE|未列|
|FVTOCI_NCFINASSET_YOY|double|5/5|DOUBLE|未列|
|FVTPL_FINASSET_YOY|double|5/5|DOUBLE|未列|
|FVTPL_FINLIAB_YOY|double|5/5|DOUBLE|未列|
|GENERAL_RISK_RESERVE_YOY|double|5/5|DOUBLE|未列|
|GOODWILL_YOY|double|5/5|DOUBLE|商誉（同比）|
|HOLD_MATURITY_INVEST_YOY|double|5/5|DOUBLE|未列|
|HOLDSALE_ASSET_YOY|double|5/5|DOUBLE|未列|
|HOLDSALE_LIAB_YOY|double|5/5|DOUBLE|未列|
|INSURANCE_CONTRACT_RESERVE_YOY|double|5/5|DOUBLE|未列|
|INTANGIBLE_ASSET_YOY|double|5/5|DOUBLE|无形资产（同比）|
|INTEREST_PAYABLE_YOY|double|5/5|DOUBLE|未列|
|INTEREST_RECE_YOY|double|5/5|DOUBLE|未列|
|INTERNAL_PAYABLE_YOY|double|5/5|DOUBLE|未列|
|INTERNAL_RECE_YOY|double|5/5|DOUBLE|未列|
|INVENTORY_YOY|double|5/5|DOUBLE|存货（同比）|
|INVEST_REALESTATE_YOY|double|5/5|DOUBLE|投资性房地产（同比）|
|LEASE_LIAB_YOY|double|5/5|DOUBLE|租赁负债（同比）|
|LEND_FUND_YOY|double|5/5|DOUBLE|未列|
|LIAB_BALANCE_YOY|double|5/5|DOUBLE|未列|
|LIAB_EQUITY_BALANCE_YOY|double|5/5|DOUBLE|未列|
|LIAB_EQUITY_OTHER_YOY|double|5/5|DOUBLE|未列|
|LIAB_OTHER_YOY|double|5/5|DOUBLE|未列|
|LOAN_ADVANCE_YOY|double|5/5|DOUBLE|未列|
|LOAN_PBC_YOY|double|5/5|DOUBLE|未列|
|LONG_EQUITY_INVEST_YOY|double|5/5|DOUBLE|长期股权投资（同比）|
|LONG_LOAN_YOY|double|5/5|DOUBLE|长期借款（同比）|
|LONG_PAYABLE_YOY|double|5/5|DOUBLE|未列|
|LONG_PREPAID_EXPENSE_YOY|double|5/5|DOUBLE|长期待摊费用（同比）|
|LONG_RECE_YOY|double|5/5|DOUBLE|未列|
|LONG_STAFFSALARY_PAYABLE_YOY|double|5/5|DOUBLE|未列|
|MINORITY_EQUITY_YOY|double|5/5|DOUBLE|未列|
|MONETARYFUNDS_YOY|double|5/5|DOUBLE|货币资金（同比）|
|NONCURRENT_ASSET_1YEAR_YOY|double|5/5|DOUBLE|未列|
|NONCURRENT_ASSET_BALANCE_YOY|double|5/5|DOUBLE|未列|
|NONCURRENT_ASSET_OTHER_YOY|double|5/5|DOUBLE|未列|
|NONCURRENT_LIAB_1YEAR_YOY|double|5/5|DOUBLE|未列|
|NONCURRENT_LIAB_BALANCE_YOY|double|5/5|DOUBLE|未列|
|NONCURRENT_LIAB_OTHER_YOY|double|5/5|DOUBLE|未列|
|NOTE_ACCOUNTS_PAYABLE_YOY|double|5/5|DOUBLE|未列|
|NOTE_ACCOUNTS_RECE_YOY|double|5/5|DOUBLE|未列|
|NOTE_PAYABLE_YOY|double|5/5|DOUBLE|未列|
|NOTE_RECE_YOY|double|5/5|DOUBLE|未列|
|OIL_GAS_ASSET_YOY|double|5/5|DOUBLE|未列|
|OTHER_COMPRE_INCOME_YOY|double|5/5|DOUBLE|其他综合收益（同比）|
|OTHER_CREDITOR_INVEST_YOY|double|5/5|DOUBLE|未列|
|OTHER_CURRENT_ASSET_YOY|double|5/5|DOUBLE|未列|
|OTHER_CURRENT_LIAB_YOY|double|5/5|DOUBLE|未列|
|OTHER_EQUITY_INVEST_YOY|double|5/5|DOUBLE|未列|
|OTHER_EQUITY_OTHER_YOY|double|5/5|DOUBLE|未列|
|OTHER_EQUITY_TOOL_YOY|double|5/5|DOUBLE|未列|
|OTHER_NONCURRENT_ASSET_YOY|double|5/5|DOUBLE|未列|
|OTHER_NONCURRENT_FINASSET_YOY|double|5/5|DOUBLE|未列|
|OTHER_NONCURRENT_LIAB_YOY|double|5/5|DOUBLE|未列|
|OTHER_PAYABLE_YOY|double|5/5|DOUBLE|其他应付款（同比）|
|OTHER_RECE_YOY|double|5/5|DOUBLE|其他应收款（同比）|
|PARENT_EQUITY_BALANCE_YOY|double|5/5|DOUBLE|未列|
|PARENT_EQUITY_OTHER_YOY|double|5/5|DOUBLE|未列|
|PERPETUAL_BOND_PAYBALE_YOY|double|5/5|DOUBLE|未列|
|PERPETUAL_BOND_YOY|double|5/5|DOUBLE|未列|
|PREDICT_CURRENT_LIAB_YOY|double|5/5|DOUBLE|未列|
|PREDICT_LIAB_YOY|double|5/5|DOUBLE|未列|
|PREFERRED_SHARES_PAYBALE_YOY|double|5/5|DOUBLE|股本|
|PREFERRED_SHARES_YOY|double|5/5|DOUBLE|股本|
|PREMIUM_RECE_YOY|double|5/5|DOUBLE|未列|
|PREPAYMENT_YOY|double|5/5|DOUBLE|预付款项（同比）|
|PRODUCTIVE_BIOLOGY_ASSET_YOY|double|5/5|DOUBLE|未列|
|PROJECT_MATERIAL_YOY|double|5/5|DOUBLE|未列|
|RC_RESERVE_RECE_YOY|double|5/5|DOUBLE|未列|
|REINSURE_PAYABLE_YOY|double|5/5|DOUBLE|未列|
|REINSURE_RECE_YOY|double|5/5|DOUBLE|未列|
|SELL_REPO_FINASSET_YOY|double|5/5|DOUBLE|未列|
|SETTLE_EXCESS_RESERVE_YOY|double|5/5|DOUBLE|未列|
|SHARE_CAPITAL_YOY|double|5/5|DOUBLE|实收资本（股本）（同比）|
|SHORT_BOND_PAYABLE_YOY|double|5/5|DOUBLE|未列|
|SHORT_FIN_PAYABLE_YOY|double|5/5|DOUBLE|未列|
|SHORT_LOAN_YOY|double|5/5|DOUBLE|短期借款（同比）|
|SPECIAL_PAYABLE_YOY|double|5/5|DOUBLE|未列|
|SPECIAL_RESERVE_YOY|double|5/5|DOUBLE|未列|
|STAFF_SALARY_PAYABLE_YOY|double|5/5|DOUBLE|应付职工薪酬（同比）|
|SUBSIDY_RECE_YOY|double|5/5|DOUBLE|未列|
|SURPLUS_RESERVE_YOY|double|5/5|DOUBLE|盈余公积（同比）|
|TAX_PAYABLE_YOY|double|5/5|DOUBLE|应交税费（同比）|
|TOTAL_ASSETS_YOY|double|5/5|DOUBLE|资产总计（同比）|
|TOTAL_CURRENT_ASSETS_YOY|double|5/5|DOUBLE|流动资产合计（同比）|
|TOTAL_CURRENT_LIAB_YOY|double|5/5|DOUBLE|流动负债合计（同比）|
|TOTAL_EQUITY_YOY|double|5/5|DOUBLE|所有者权益合计（同比）|
|TOTAL_LIAB_EQUITY_YOY|double|5/5|DOUBLE|负债和所有者权益总计（同比）|
|TOTAL_LIABILITIES_YOY|double|5/5|DOUBLE|负债合计（同比）|
|TOTAL_NONCURRENT_ASSETS_YOY|double|5/5|DOUBLE|非流动资产合计（同比）|
|TOTAL_NONCURRENT_LIAB_YOY|double|5/5|DOUBLE|非流动负债合计（同比）|
|TOTAL_OTHER_PAYABLE_YOY|double|5/5|DOUBLE|未列|
|TOTAL_OTHER_RECE_YOY|double|5/5|DOUBLE|未列|
|TOTAL_PARENT_EQUITY_YOY|double|5/5|DOUBLE|归属母公司所有者权益合计（同比）|
|TRADE_FINASSET_NOTFVTPL_YOY|double|5/5|DOUBLE|未列|
|TRADE_FINASSET_YOY|double|5/5|DOUBLE|未列|
|TRADE_FINLIAB_NOTFVTPL_YOY|double|5/5|DOUBLE|未列|
|TRADE_FINLIAB_YOY|double|5/5|DOUBLE|未列|
|TREASURY_SHARES_YOY|double|5/5|DOUBLE|库存股（同比）|
|UNASSIGN_RPOFIT_YOY|double|5/5|DOUBLE|未分配利润（同比）|
|UNCONFIRM_INVEST_LOSS_YOY|double|5/5|DOUBLE|未列|
|USERIGHT_ASSET_YOY|double|5/5|DOUBLE|未列|
|OPINION_TYPE|string|5/5|VARCHAR|类型|
|OSOPINION_TYPE|string|5/5|VARCHAR|类型|
|LISTING_STATE|string|5/5|VARCHAR|未列|
|CASH_DEPOSIT_PBC|double|5/5|DOUBLE|未列|
|DEPOSIT_INTERBANK|double|5/5|DOUBLE|未列|
|PRECIOUS_METAL|double|5/5|DOUBLE|未列|
|INVEST_RECE|double|5/5|DOUBLE|未列|
|INVEST_SUBSIDIARY|double|5/5|DOUBLE|未列|
|INVEST_JOINT|double|5/5|DOUBLE|未列|
|PEND_MORTGAGE_ASSET|double|5/5|DOUBLE|未列|
|MORTGAGE_ASSET_IMPAIRMENT|double|5/5|DOUBLE|未列|
|NET_PENDMORTGAGE_ASSET|double|5/5|DOUBLE|未列|
|OTHER_ASSET|double|5/5|DOUBLE|未列|
|IOFI_DEPOSIT|double|5/5|DOUBLE|未列|
|ACCEPT_DEPOSIT|double|5/5|DOUBLE|未列|
|OUTWARD_REMIT|double|5/5|DOUBLE|未列|
|CD_NOTE_PAYABLE|double|5/5|DOUBLE|未列|
|DEPOSIT_CERTIFICATE|double|5/5|DOUBLE|未列|
|SUBBOND_PAYABLE|double|5/5|DOUBLE|未列|
|OTHER_LIAB|double|5/5|DOUBLE|未列|
|INVEST_REVALUE_RESERVE|double|5/5|DOUBLE|未列|
|HEDGE_RESERVE|double|5/5|DOUBLE|未列|
|ADVICE_ASSIGN_DIVIDEND|double|5/5|DOUBLE|未列|
|AGENT_BUSINESS_ASSET|double|5/5|DOUBLE|未列|
|AGENT_BUSINESS_LIAB|double|5/5|DOUBLE|未列|
|CASH_DEPOSIT_PBC_YOY|double|5/5|DOUBLE|未列|
|DEPOSIT_INTERBANK_YOY|double|5/5|DOUBLE|未列|
|PRECIOUS_METAL_YOY|double|5/5|DOUBLE|未列|
|INVEST_RECE_YOY|double|5/5|DOUBLE|未列|
|INVEST_SUBSIDIARY_YOY|double|5/5|DOUBLE|未列|
|INVEST_JOINT_YOY|double|5/5|DOUBLE|未列|
|PEND_MORTGAGE_ASSET_YOY|double|5/5|DOUBLE|未列|
|MORTGAGE_ASSET_IMPAIRMENT_YOY|double|5/5|DOUBLE|未列|
|NET_PENDMORTGAGE_ASSET_YOY|double|5/5|DOUBLE|未列|
|OTHER_ASSET_YOY|double|5/5|DOUBLE|未列|
|IOFI_DEPOSIT_YOY|double|5/5|DOUBLE|未列|
|ACCEPT_DEPOSIT_YOY|double|5/5|DOUBLE|未列|
|OUTWARD_REMIT_YOY|double|5/5|DOUBLE|未列|
|CD_NOTE_PAYABLE_YOY|double|5/5|DOUBLE|未列|
|DEPOSIT_CERTIFICATE_YOY|double|5/5|DOUBLE|未列|
|SUBBOND_PAYABLE_YOY|double|5/5|DOUBLE|未列|
|OTHER_LIAB_YOY|double|5/5|DOUBLE|未列|
|INVEST_REVALUE_RESERVE_YOY|double|5/5|DOUBLE|未列|
|HEDGE_RESERVE_YOY|double|5/5|DOUBLE|未列|
|ADVICE_ASSIGN_DIVIDEND_YOY|double|5/5|DOUBLE|未列|
|AGENT_BUSINESS_ASSET_YOY|double|5/5|DOUBLE|未列|
|AGENT_BUSINESS_LIAB_YOY|double|5/5|DOUBLE|未列|
|CUSTOMER_DEPOSIT|double|5/5|DOUBLE|未列|
|CUSTOMER_CREDIT_DEPOSIT|double|5/5|DOUBLE|未列|
|CUSTOMER_EXCESS_RESERVE|double|5/5|DOUBLE|未列|
|CREDIT_EXCESS_RESERVE|double|5/5|DOUBLE|未列|
|FIN_SECURITY|double|5/5|DOUBLE|未列|
|RECEIVABLES|double|5/5|DOUBLE|未列|
|REFUND_DEPOSIT_PAY|double|5/5|DOUBLE|未列|
|TRADE_SEAT_FEE|double|5/5|DOUBLE|未列|
|PLEDGE_LOAN|double|5/5|DOUBLE|未列|
|CREDIT_AGENT_SECURITY|double|5/5|DOUBLE|未列|
|TRADE_RISK_RESERVE|double|5/5|DOUBLE|未列|
|CUSTOMER_DEPOSIT_YOY|double|5/5|DOUBLE|未列|
|CUSTOMER_CREDIT_DEPOSIT_YOY|double|5/5|DOUBLE|未列|
|CUSTOMER_EXCESS_RESERVE_YOY|double|5/5|DOUBLE|未列|
|CREDIT_EXCESS_RESERVE_YOY|double|5/5|DOUBLE|未列|
|FIN_SECURITY_YOY|double|5/5|DOUBLE|未列|
|RECEIVABLES_YOY|double|5/5|DOUBLE|未列|
|REFUND_DEPOSIT_PAY_YOY|double|5/5|DOUBLE|未列|
|TRADE_SEAT_FEE_YOY|double|5/5|DOUBLE|未列|
|PLEDGE_LOAN_YOY|double|5/5|DOUBLE|未列|
|CREDIT_AGENT_SECURITY_YOY|double|5/5|DOUBLE|未列|
|TRADE_RISK_RESERVE_YOY|double|5/5|DOUBLE|未列|
|ADVANCE_PREMIUM|double|5/5|DOUBLE|未列|
|ADVANCE_RECE|double|5/5|DOUBLE|未列|
|COMPENSATE_PAYABLE|double|5/5|DOUBLE|未列|
|CREDITOR_PLAN_INVEST|double|5/5|DOUBLE|未列|
|HD_RESERVE|double|5/5|DOUBLE|未列|
|IND_ACC_ASSET|double|5/5|DOUBLE|未列|
|IND_ACC_LIAB|double|5/5|DOUBLE|未列|
|INSURED_DEPOSIT_INVEST|double|5/5|DOUBLE|未列|
|INSURED_PLEDGE_LOAN|double|5/5|DOUBLE|未列|
|LD_RESERVE|double|5/5|DOUBLE|未列|
|POLICY_BONUS_PAYABLE|double|5/5|DOUBLE|未列|
|REFUND_CAPITAL_DEPOSIT|double|5/5|DOUBLE|未列|
|REFUND_DEPOSIT_RECE|double|5/5|DOUBLE|未列|
|RHD_RESERVE_RECE|double|5/5|DOUBLE|未列|
|RLD_RESERVE_RECE|double|5/5|DOUBLE|未列|
|RUC_RESERVE_RECE|double|5/5|DOUBLE|未列|
|RUD_RESERVE_RECE|double|5/5|DOUBLE|未列|
|TIME_DEPOSIT|double|5/5|DOUBLE|未列|
|UC_RESERVE|double|5/5|DOUBLE|未列|
|UD_RESERVE|double|5/5|DOUBLE|未列|
|ADVANCE_PREMIUM_YOY|double|5/5|DOUBLE|未列|
|ADVANCE_RECE_YOY|double|5/5|DOUBLE|未列|
|COMPENSATE_PAYABLE_YOY|double|5/5|DOUBLE|未列|
|CREDITOR_PLAN_INVEST_YOY|double|5/5|DOUBLE|未列|
|HD_RESERVE_YOY|double|5/5|DOUBLE|未列|
|IND_ACC_ASSET_YOY|double|5/5|DOUBLE|未列|
|IND_ACC_LIAB_YOY|double|5/5|DOUBLE|未列|
|INSURED_DEPOSIT_INVEST_YOY|double|5/5|DOUBLE|未列|
|INSURED_PLEDGE_LOAN_YOY|double|5/5|DOUBLE|未列|
|LD_RESERVE_YOY|double|5/5|DOUBLE|未列|
|POLICY_BONUS_PAYABLE_YOY|double|5/5|DOUBLE|未列|
|REFUND_CAPITAL_DEPOSIT_YOY|double|5/5|DOUBLE|未列|
|REFUND_DEPOSIT_RECE_YOY|double|5/5|DOUBLE|未列|
|RHD_RESERVE_RECE_YOY|double|5/5|DOUBLE|未列|
|RLD_RESERVE_RECE_YOY|double|5/5|DOUBLE|未列|
|RUC_RESERVE_RECE_YOY|double|5/5|DOUBLE|未列|
|RUD_RESERVE_RECE_YOY|double|5/5|DOUBLE|未列|
|SUBROGATION_RECE|double|5/5|DOUBLE|未列|
|SUBROGATION_RECE_YOY|double|5/5|DOUBLE|未列|
|TIME_DEPOSIT_YOY|double|5/5|DOUBLE|未列|
|UC_RESERVE_YOY|double|5/5|DOUBLE|未列|
|UD_RESERVE_YOY|double|5/5|DOUBLE|未列|
|OSOOPINION_TYPE|string|5/5|VARCHAR|类型|

<a id="p55"></a>
## cn_fin_statements/balance_delisted · 资产负债表(退市公司·统一)

文件 3；页脚行数合计 704（不等于去重样本数）；字节 628,693。目录：`cn_fin_statements/balance_delisted/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2024, 2025-03, 2025-06

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|3/3|VARCHAR|标的代码|
|symbol6|string|3/3|VARCHAR|未列|
|报告期|date32[day]|3/3|DATE|未列|
|报表核心指标|string|3/3|VARCHAR|未列|
|报表全部指标|string|3/3|VARCHAR|未列|
|资产|string|3/3|VARCHAR|未列|
|现金及存放中央银行款项|string|3/3|VARCHAR|未列|
|存放同业款项|string|3/3|VARCHAR|未列|
|贵金属|string|3/3|VARCHAR|未列|
|拆出资金|double|3/3|DOUBLE|未列|
|交易性金融资产|double|3/3|DOUBLE|未列|
|衍生金融资产|double|3/3|DOUBLE|未列|
|买入返售金融资产|double|3/3|DOUBLE|买方相关|
|应收利息|double|3/3|DOUBLE|未列|
|发放贷款及垫款|double|3/3|DOUBLE|未列|
|可供出售金融资产|double|3/3|DOUBLE|未列|
|持有至到期投资|double|3/3|DOUBLE|未列|
|应收款项类投资|string|3/3|VARCHAR|未列|
|长期股权投资|double|3/3|DOUBLE|未列|
|投资性房地产|double|3/3|DOUBLE|未列|
|固定资产|double|3/3|DOUBLE|未列|
|无形资产|double|3/3|DOUBLE|未列|
|商誉|double|3/3|DOUBLE|未列|
|递延所得税资产|double|3/3|DOUBLE|未列|
|其他资产|double|3/3|DOUBLE|未列|
|负债|double|3/3|DOUBLE|未列|
|向中央银行借款|string|3/3|VARCHAR|未列|
|同业及其他金融机构存放款项|string|3/3|VARCHAR|未列|
|拆入资金|double|3/3|DOUBLE|未列|
|以公允价值计量且其变动计入当期损益的金融负债|double|3/3|DOUBLE|未列|
|衍生金融负债|double|3/3|DOUBLE|未列|
|卖出回购金融资产款|double|3/3|DOUBLE|卖方相关|
|吸收存款|string|3/3|VARCHAR|未列|
|应付职工薪酬|double|3/3|DOUBLE|未列|
|应交税费|double|3/3|DOUBLE|未列|
|应付利息|double|3/3|DOUBLE|未列|
|预计负债|double|3/3|DOUBLE|未列|
|应付债券|double|3/3|DOUBLE|未列|
|递延所得税负债|double|3/3|DOUBLE|未列|
|其他负债|double|3/3|DOUBLE|未列|
|负债合计|double|3/3|DOUBLE|未列|
|所有者权益（或股东权益|string|3/3|VARCHAR|未列|
|实收资本（或股本）|double|3/3|DOUBLE|未列|
|资本公积|double|3/3|DOUBLE|未列|
|其他综合收益|double|3/3|DOUBLE|未列|
|其他权益工具|double|3/3|DOUBLE|未列|
|其中：优先股|string|3/3|VARCHAR|未列|
|盈余公积|double|3/3|DOUBLE|未列|
|一般风险准备|double|3/3|DOUBLE|未列|
|未分配利润|double|3/3|DOUBLE|未列|
|外币报表折算差额|double|3/3|DOUBLE|未列|
|少数股东权益|double|3/3|DOUBLE|未列|
|流动资产|string|3/3|VARCHAR|未列|
|货币资金|double|3/3|DOUBLE|未列|
|应收票据及应收账款|double|3/3|DOUBLE|未列|
|应收账款|double|3/3|DOUBLE|未列|
|预付款项|double|3/3|DOUBLE|未列|
|其他应收款合计|double|3/3|DOUBLE|未列|
|其他应收款|double|3/3|DOUBLE|未列|
|存货|double|3/3|DOUBLE|未列|
|一年内到期的非流动资产|double|3/3|DOUBLE|未列|
|其他流动资产|double|3/3|DOUBLE|未列|
|总现金|double|3/3|DOUBLE|未列|
|流动资产合计|double|3/3|DOUBLE|未列|
|非流动资产|string|3/3|VARCHAR|未列|
|其他权益工具投资|double|3/3|DOUBLE|未列|
|其他非流动金融资产|double|3/3|DOUBLE|未列|
|固定资产清理|double|3/3|DOUBLE|未列|
|长期待摊费用|double|3/3|DOUBLE|未列|
|其他非流动资产|double|3/3|DOUBLE|未列|
|非流动资产合计|double|3/3|DOUBLE|未列|
|流动负债|double|3/3|DOUBLE|未列|
|短期借款|double|3/3|DOUBLE|未列|
|应付票据及应付账款|double|3/3|DOUBLE|未列|
|应付账款|double|3/3|DOUBLE|未列|
|预收款项|double|3/3|DOUBLE|未列|
|合同负债|double|3/3|DOUBLE|未列|
|其他应付款合计|double|3/3|DOUBLE|未列|
|应付股利|double|3/3|DOUBLE|未列|
|其他应付款|double|3/3|DOUBLE|未列|
|一年内到期的非流动负债|double|3/3|DOUBLE|未列|
|其他流动负债|double|3/3|DOUBLE|未列|
|流动负债合计|double|3/3|DOUBLE|未列|
|非流动负债|double|3/3|DOUBLE|未列|
|长期借款|double|3/3|DOUBLE|未列|
|专项应付款|double|3/3|DOUBLE|未列|
|其他非流动负债|double|3/3|DOUBLE|未列|
|非流动负债合计|double|3/3|DOUBLE|未列|
|所有者权益（或股东权益）|string|3/3|VARCHAR|未列|
|序号|string|3/3|VARCHAR|未列|
|证券代码|string|3/3|VARCHAR|未列|
|代码|double|3/3|DOUBLE|未列|
|名称|string|3/3|VARCHAR|未列|
|组织代码|string|3/3|VARCHAR|未列|
|组织类型|string|3/3|VARCHAR|未列|
|报告日期|date32[day]|3/3|DATE|未列|
|报告类型|string|3/3|VARCHAR|未列|
|报告日期名称|string|3/3|VARCHAR|未列|
|证券类型代码|string|3/3|VARCHAR|未列|
|通知日期|string|3/3|VARCHAR|未列|
|更新日期|string|3/3|VARCHAR|未列|
|货币|string|3/3|VARCHAR|未列|
|ACCEPT_DEPOSIT_INTERBANK|double|3/3|DOUBLE|未列|
|应计费用|double|3/3|DOUBLE|未列|
|代理买卖证券款|double|3/3|DOUBLE|买方相关|
|代理承销证券款|double|3/3|DOUBLE|未列|
|以摊余成本计量的金融资产|string|3/3|VARCHAR|未列|
|以摊余成本计量的金融负债|string|3/3|VARCHAR|未列|
|以摊余成本计量的金融资产（非流动）|string|3/3|VARCHAR|未列|
|以摊余成本计量的金融负债（非流动）|string|3/3|VARCHAR|未列|
|指定以公允价值计量且其变动计入当期损益的金融资产|double|3/3|DOUBLE|未列|
|指定以公允价值计量且其变动计入当期损益的金融负债|string|3/3|VARCHAR|未列|
|资产平衡项目|double|3/3|DOUBLE|未列|
|资产其他项目|double|3/3|DOUBLE|未列|
|拟分配现金股利|double|3/3|DOUBLE|未列|
|在建工程|double|3/3|DOUBLE|未列|
|消耗性生物资产|string|3/3|VARCHAR|未列|
|合同资产|double|3/3|DOUBLE|未列|
|债权投资|double|3/3|DOUBLE|未列|
|流动资产平衡项目|double|3/3|DOUBLE|未列|
|流动资产其他项目|double|3/3|DOUBLE|未列|
|流动负债平衡项目|double|3/3|DOUBLE|未列|
|流动负债其他项目|double|3/3|DOUBLE|未列|
|递延收益|double|3/3|DOUBLE|未列|
|DEFER_INCOME_1YEAR|double|3/3|DOUBLE|未列|
|开发支出|double|3/3|DOUBLE|未列|
|DIV_HOLDSALE_ASSET|double|3/3|DOUBLE|未列|
|DIV_HOLDSALE_LIAB|double|3/3|DOUBLE|未列|
|应收股利|double|3/3|DOUBLE|未列|
|股东权益平衡项目|double|3/3|DOUBLE|未列|
|股东权益其他项目|double|3/3|DOUBLE|未列|
|应收出口退税|double|3/3|DOUBLE|未列|
|应付手续费及佣金|double|3/3|DOUBLE|未列|
|融出资金|double|3/3|DOUBLE|未列|
|应收款项融资|double|3/3|DOUBLE|未列|
|以公允价值计量且其变动计入其他综合收益的金融资产|string|3/3|VARCHAR|未列|
|以公允价值计量且其变动计入其他综合收益的金融资产（非流动）|string|3/3|VARCHAR|未列|
|以公允价值计量且其变动计入当期损益的金融资产|double|3/3|DOUBLE|未列|
|持有待售资产|double|3/3|DOUBLE|未列|
|持有待售负债|double|3/3|DOUBLE|未列|
|保险合同准备金|double|3/3|DOUBLE|未列|
|内部应付款|double|3/3|DOUBLE|未列|
|内部应收款|double|3/3|DOUBLE|未列|
|租赁负债|double|3/3|DOUBLE|未列|
|负债平衡项目|double|3/3|DOUBLE|未列|
|负债及股东权益平衡项目|double|3/3|DOUBLE|未列|
|负债和股东权益其他项目|double|3/3|DOUBLE|未列|
|负债其他项目|double|3/3|DOUBLE|未列|
|长期应付款|double|3/3|DOUBLE|未列|
|长期应收款|double|3/3|DOUBLE|未列|
|长期应付职工薪酬|double|3/3|DOUBLE|未列|
|非流动资产平衡项目|double|3/3|DOUBLE|未列|
|非流动资产其他项目|double|3/3|DOUBLE|未列|
|非流动负债平衡项目|double|3/3|DOUBLE|未列|
|非流动负债其他项目|double|3/3|DOUBLE|未列|
|应付票据|double|3/3|DOUBLE|未列|
|应收票据|double|3/3|DOUBLE|未列|
|油气资产|double|3/3|DOUBLE|未列|
|每股收益|double|3/3|DOUBLE|未列|
|其他债权投资|double|3/3|DOUBLE|未列|
|其他权益工具.1|double|3/3|DOUBLE|未列|
|归属于母公司股东权益平衡项目|double|3/3|DOUBLE|未列|
|归属于母公司股东权益其他项目|double|3/3|DOUBLE|未列|
|永续债|double|3/3|DOUBLE|未列|
|永续债(应付债券)|double|3/3|DOUBLE|未列|
|预计流动负债|double|3/3|DOUBLE|未列|
|优先股|double|3/3|DOUBLE|未列|
|优先股(应付债券)|double|3/3|DOUBLE|未列|
|应收保费|double|3/3|DOUBLE|未列|
|生产性生物资产|double|3/3|DOUBLE|未列|
|工程物资|double|3/3|DOUBLE|未列|
|应收分保合同准备金|double|3/3|DOUBLE|未列|
|应付分保账款|double|3/3|DOUBLE|未列|
|应收分保账款|double|3/3|DOUBLE|未列|
|结算备付金|double|3/3|DOUBLE|未列|
|应付短期债券|double|3/3|DOUBLE|未列|
|应付短期融资款|double|3/3|DOUBLE|未列|
|专项储备|double|3/3|DOUBLE|未列|
|应收补贴款|double|3/3|DOUBLE|未列|
|资产总计|double|3/3|DOUBLE|未列|
|股东权益合计|double|3/3|DOUBLE|未列|
|负债和股东权益总计|double|3/3|DOUBLE|未列|
|归属于母公司股东权益总计|double|3/3|DOUBLE|未列|
|交易性金融资产.1|double|3/3|DOUBLE|未列|
|交易性金融负债|double|3/3|DOUBLE|未列|
|交易性金融负债.1|double|3/3|DOUBLE|未列|
|减:库存股|double|3/3|DOUBLE|未列|
|未确认投资损失|double|3/3|DOUBLE|未列|
|使用权资产|double|3/3|DOUBLE|未列|
|ACCEPT_DEPOSIT_INTERBANK_YOY|double|3/3|DOUBLE|未列|
|应付账款同比增长|double|3/3|DOUBLE|未列|
|应收账款同比增长|double|3/3|DOUBLE|未列|
|应计费用同比增长|double|3/3|DOUBLE|未列|
|预收款项同比增长|double|3/3|DOUBLE|未列|
|代理买卖证券款同比增长|double|3/3|DOUBLE|买方相关|
|代理承销证券款同比增长|double|3/3|DOUBLE|未列|
|以摊余成本计量的金融资产同比增长|string|3/3|VARCHAR|未列|
|以摊余成本计量的金融负债同比增长|string|3/3|VARCHAR|未列|
|以摊余成本计量的金融资产（非流动）同比增长|string|3/3|VARCHAR|未列|
|以摊余成本计量的金融负债（非流动）同比增长|string|3/3|VARCHAR|未列|
|指定以公允价值计量且其变动计入当期损益的金融资产同比增长|string|3/3|VARCHAR|未列|
|指定以公允价值计量且其变动计入当期损益的金融负债同比增长|string|3/3|VARCHAR|未列|
|资产平衡项目同比增长|double|3/3|DOUBLE|未列|
|资产其他项目同比增长|string|3/3|VARCHAR|未列|
|拟分配现金股利同比增长|double|3/3|DOUBLE|未列|
|可供出售金融资产同比增长|double|3/3|DOUBLE|未列|
|应付债券同比增长|double|3/3|DOUBLE|未列|
|拆入资金同比增长|double|3/3|DOUBLE|未列|
|买入返售金融资产同比增长|double|3/3|DOUBLE|买方相关|
|资本公积同比增长|double|3/3|DOUBLE|未列|
|在建工程同比增长|double|3/3|DOUBLE|未列|
|消耗性生物资产同比增长|string|3/3|VARCHAR|未列|
|合同资产同比增长|double|3/3|DOUBLE|未列|
|合同负债同比增长|double|3/3|DOUBLE|未列|
|外币报表折算差额同比增长|double|3/3|DOUBLE|未列|
|债权投资同比增长|double|3/3|DOUBLE|未列|
|流动资产平衡项目同比增长|double|3/3|DOUBLE|未列|
|流动资产其他项目同比增长|double|3/3|DOUBLE|未列|
|流动负债平衡项目同比增长|double|3/3|DOUBLE|未列|
|流动负债其他项目同比增长|double|3/3|DOUBLE|未列|
|DEFER_INCOME_1YEAR_YOY|double|3/3|DOUBLE|未列|
|递延收益同比增长|double|3/3|DOUBLE|未列|
|递延所得税资产同比增长|double|3/3|DOUBLE|未列|
|递延所得税负债同比增长|double|3/3|DOUBLE|未列|
|衍生金融资产同比增长|double|3/3|DOUBLE|未列|
|衍生金融负债同比增长|double|3/3|DOUBLE|未列|
|开发支出同比增长|double|3/3|DOUBLE|未列|
|DIV_HOLDSALE_ASSET_YOY|double|3/3|DOUBLE|未列|
|DIV_HOLDSALE_LIAB_YOY|string|3/3|VARCHAR|未列|
|应付股利同比增长|double|3/3|DOUBLE|未列|
|应收股利同比增长|double|3/3|DOUBLE|未列|
|股东权益平衡项目同比增长|double|3/3|DOUBLE|未列|
|股东权益其他项目同比增长|double|3/3|DOUBLE|未列|
|应收出口退税同比增长|string|3/3|VARCHAR|未列|
|应付手续费及佣金同比增长|double|3/3|DOUBLE|未列|
|融出资金同比增长|double|3/3|DOUBLE|未列|
|应收款项融资同比增长|double|3/3|DOUBLE|未列|
|固定资产清理同比增长|double|3/3|DOUBLE|未列|
|固定资产同比增长|double|3/3|DOUBLE|未列|
|以公允价值计量且其变动计入其他综合收益的金融资产同比增长|string|3/3|VARCHAR|未列|
|以公允价值计量且其变动计入其他综合收益的金融资产（非流动）同比增长|string|3/3|VARCHAR|未列|
|以公允价值计量且其变动计入当期损益的金融资产同比增长|double|3/3|DOUBLE|未列|
|以公允价值计量且其变动计入当期损益的金融负债同比增长|double|3/3|DOUBLE|未列|
|一般风险准备同比增长|double|3/3|DOUBLE|未列|
|商誉同比增长|double|3/3|DOUBLE|未列|
|持有至到期投资同比增长|double|3/3|DOUBLE|未列|
|持有待售资产同比增长|double|3/3|DOUBLE|未列|
|持有待售负债同比增长|double|3/3|DOUBLE|未列|
|保险合同准备金同比增长|double|3/3|DOUBLE|未列|
|无形资产同比增长|double|3/3|DOUBLE|未列|
|应付利息同比增长|double|3/3|DOUBLE|未列|
|应收利息同比增长|double|3/3|DOUBLE|未列|
|内部应付款同比增长|double|3/3|DOUBLE|未列|
|内部应收款同比增长|double|3/3|DOUBLE|未列|
|存货同比增长|double|3/3|DOUBLE|未列|
|投资性房地产同比增长|double|3/3|DOUBLE|未列|
|租赁负债同比增长|double|3/3|DOUBLE|未列|
|拆出资金同比增长|double|3/3|DOUBLE|未列|
|负债平衡项目同比增长|double|3/3|DOUBLE|未列|
|负债及股东权益平衡项目同比增长|double|3/3|DOUBLE|未列|
|负债和股东权益其他项目同比增长|double|3/3|DOUBLE|未列|
|负债其他项目同比增长|string|3/3|VARCHAR|未列|
|发放贷款及垫款同比增长|double|3/3|DOUBLE|未列|
|负债同比增长|string|3/3|VARCHAR|未列|
|长期股权投资同比增长|double|3/3|DOUBLE|未列|
|非流动负债同比增长|double|3/3|DOUBLE|未列|
|长期应付款同比增长|double|3/3|DOUBLE|未列|
|长期待摊费用同比增长|double|3/3|DOUBLE|未列|
|长期应收款同比增长|double|3/3|DOUBLE|未列|
|长期应付职工薪酬同比增长|double|3/3|DOUBLE|未列|
|少数股东权益同比增长|double|3/3|DOUBLE|未列|
|货币资金同比增长|double|3/3|DOUBLE|未列|
|一年内到期的非流动资产同比增长|double|3/3|DOUBLE|未列|
|非流动资产平衡项目同比增长|double|3/3|DOUBLE|未列|
|非流动资产其他项目同比增长|double|3/3|DOUBLE|未列|
|一年内到期的非流动负债同比增长|double|3/3|DOUBLE|未列|
|非流动负债平衡项目同比增长|double|3/3|DOUBLE|未列|
|非流动负债其他项目同比增长|double|3/3|DOUBLE|未列|
|应付票据及应付账款同比增长|double|3/3|DOUBLE|未列|
|应收票据及应收账款同比增长|double|3/3|DOUBLE|未列|
|应付票据同比增长|double|3/3|DOUBLE|未列|
|应收票据同比增长|double|3/3|DOUBLE|未列|
|油气资产同比增长|double|3/3|DOUBLE|未列|
|其他综合收益同比增长|double|3/3|DOUBLE|未列|
|其他债权投资同比增长|double|3/3|DOUBLE|未列|
|其他流动资产同比增长|double|3/3|DOUBLE|未列|
|其他流动负债同比增长|double|3/3|DOUBLE|未列|
|其他权益工具投资同比增长|double|3/3|DOUBLE|未列|
|其他权益工具同比增长|string|3/3|VARCHAR|未列|
|其他权益工具同比增长.1|double|3/3|DOUBLE|未列|
|其他非流动资产同比增长|double|3/3|DOUBLE|未列|
|其他非流动金融资产同比增长|double|3/3|DOUBLE|未列|
|其他非流动负债同比增长|double|3/3|DOUBLE|未列|
|其他应付款同比增长|double|3/3|DOUBLE|未列|
|其他应收款同比增长|double|3/3|DOUBLE|未列|
|归属于母公司股东权益平衡项目同比增长|double|3/3|DOUBLE|未列|
|归属于母公司股东权益其他项目同比增长|double|3/3|DOUBLE|未列|
|永续债(应付债券)同比增长|double|3/3|DOUBLE|未列|
|永续债同比增长|double|3/3|DOUBLE|未列|
|预计流动负债同比增长|double|3/3|DOUBLE|未列|
|预计负债同比增长|double|3/3|DOUBLE|未列|
|优先股(应付债券)同比增长|string|3/3|VARCHAR|未列|
|优先股同比增长|string|3/3|VARCHAR|未列|
|应收保费同比增长|double|3/3|DOUBLE|未列|
|预付款项同比增长|double|3/3|DOUBLE|未列|
|生产性生物资产同比增长|double|3/3|DOUBLE|未列|
|工程物资同比增长|double|3/3|DOUBLE|未列|
|应收分保合同准备金同比增长|double|3/3|DOUBLE|未列|
|应付分保账款同比增长|double|3/3|DOUBLE|未列|
|应收分保账款同比增长|double|3/3|DOUBLE|未列|
|卖出回购金融资产款同比增长|double|3/3|DOUBLE|卖方相关|
|结算备付金同比增长|double|3/3|DOUBLE|未列|
|实收资本（或股本）同比增长|double|3/3|DOUBLE|未列|
|应付短期债券同比增长|double|3/3|DOUBLE|未列|
|应付短期融资款同比增长|double|3/3|DOUBLE|未列|
|流动负债同比增长|double|3/3|DOUBLE|未列|
|专项应付款同比增长|double|3/3|DOUBLE|未列|
|专项储备同比增长|double|3/3|DOUBLE|未列|
|应付职工薪酬同比增长|double|3/3|DOUBLE|未列|
|应收补贴款同比增长|double|3/3|DOUBLE|未列|
|盈余公积同比增长|double|3/3|DOUBLE|未列|
|应交税费同比增长|double|3/3|DOUBLE|未列|
|资产总计同比增长|double|3/3|DOUBLE|未列|
|流动资产合计同比增长|double|3/3|DOUBLE|未列|
|流动负债合计同比增长|double|3/3|DOUBLE|未列|
|股东权益合计同比增长|double|3/3|DOUBLE|未列|
|负债和股东权益总计同比增长|double|3/3|DOUBLE|未列|
|负债合计同比增长|double|3/3|DOUBLE|未列|
|非流动资产合计同比增长|double|3/3|DOUBLE|未列|
|非流动负债合计同比增长|double|3/3|DOUBLE|未列|
|其他应付款合计同比增长|double|3/3|DOUBLE|未列|
|其他应收款合计同比增长|double|3/3|DOUBLE|未列|
|归属于母公司股东权益总计同比增长|double|3/3|DOUBLE|未列|
|交易性金融资产同比增长|double|3/3|DOUBLE|未列|
|交易性金融资产同比增长.1|double|3/3|DOUBLE|未列|
|交易性金融负债同比增长|double|3/3|DOUBLE|未列|
|交易性金融负债同比增长.1|double|3/3|DOUBLE|未列|
|减:库存股同比增长|double|3/3|DOUBLE|未列|
|未分配利润同比增长|double|3/3|DOUBLE|未列|
|未确认投资损失同比增长|double|3/3|DOUBLE|未列|
|使用权资产同比增长|double|3/3|DOUBLE|未列|
|审计意见|string|3/3|VARCHAR|未列|
|OSOPINION_TYPE|string|3/3|VARCHAR|类型|
|LISTING_STATE|double|3/3|DOUBLE|未列|
|递延收益-非流动负债|double|3/3|DOUBLE|未列|
|其中：客户存款|string|3/3|VARCHAR|未列|
|其中：客户备付金|string|3/3|VARCHAR|未列|
|应收款项|string|3/3|VARCHAR|未列|
|存出保证金|string|3/3|VARCHAR|未列|
|其中：交易席位费|string|3/3|VARCHAR|未列|
|应付款项|string|3/3|VARCHAR|未列|
|交易风险准备|string|3/3|VARCHAR|未列|
|负债和所有者权益合计|string|3/3|VARCHAR|未列|
|应收分保未到期责任准备金|double|3/3|DOUBLE|未列|
|应收分保未决赔款准备金|double|3/3|DOUBLE|未列|
|应收分保寿险责任准备金|double|3/3|DOUBLE|未列|
|应收分保长期健康险责任准备金|double|3/3|DOUBLE|未列|
|保户质押贷款|double|3/3|DOUBLE|未列|
|定期存款|double|3/3|DOUBLE|未列|
|存出资本保证金|double|3/3|DOUBLE|未列|
|固定投资|double|3/3|DOUBLE|未列|
|独立账户资产|double|3/3|DOUBLE|未列|
|预收保费|double|3/3|DOUBLE|未列|
|应付赔付款|double|3/3|DOUBLE|未列|
|应付保单红利|double|3/3|DOUBLE|未列|
|保户储金及投资款|double|3/3|DOUBLE|未列|
|未到期责任准备金|double|3/3|DOUBLE|未列|
|未决赔款准备金|double|3/3|DOUBLE|未列|
|寿险责任准备金|double|3/3|DOUBLE|未列|
|长期健康险责任准备金|double|3/3|DOUBLE|未列|
|独立账户负债|double|3/3|DOUBLE|未列|
|存入保证金|string|3/3|VARCHAR|未列|
|filename|string|3/3|VARCHAR|未列|

<a id="p56"></a>
## cn_fin_statements/cashflow · 现金流量表(统一·同花顺)

文件 5；页脚行数合计 71,554（不等于去重样本数）；字节 37,467,017。目录：`cn_fin_statements/cashflow/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2024, 2025, 2026-03, 2026-06, 2026-09

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|5/5|VARCHAR|标的代码|
|report_date|date32[day]|5/5|DATE|报告期|
|notice_date|date32[day]|5/5|DATE|公告日期|
|SECUCODE|string|5/5|VARCHAR|标的代码（带交易所后缀）|
|SECURITY_CODE|string|5/5|VARCHAR|标的代码|
|SECURITY_NAME_ABBR|string|5/5|VARCHAR|标的简称|
|ORG_CODE|string|5/5|VARCHAR|代码|
|ORG_TYPE|string|5/5|VARCHAR|类型|
|REPORT_DATE_1|string|5/5|VARCHAR|日期|
|REPORT_TYPE|string|5/5|VARCHAR|类型|
|REPORT_DATE_NAME|string|5/5|VARCHAR|名称|
|SECURITY_TYPE_CODE|string|5/5|VARCHAR|代码|
|NOTICE_DATE_1|string|5/5|VARCHAR|日期|
|UPDATE_DATE|string|5/5|VARCHAR|更新日期|
|CURRENCY|string|5/5|VARCHAR|计价货币|
|SALES_SERVICES|double|5/5|DOUBLE|销售商品提供劳务收到的现金|
|DEPOSIT_INTERBANK_ADD|double|5/5|DOUBLE|未列|
|LOAN_PBC_ADD|double|5/5|DOUBLE|未列|
|OFI_BF_ADD|double|5/5|DOUBLE|未列|
|RECEIVE_ORIGIC_PREMIUM|double|5/5|DOUBLE|未列|
|RECEIVE_REINSURE_NET|double|5/5|DOUBLE|未列|
|INSURED_INVEST_ADD|double|5/5|DOUBLE|未列|
|DISPOSAL_TFA_ADD|double|5/5|DOUBLE|未列|
|RECEIVE_INTEREST_COMMISSION|double|5/5|DOUBLE|未列|
|BORROW_FUND_ADD|double|5/5|DOUBLE|未列|
|LOAN_ADVANCE_REDUCE|double|5/5|DOUBLE|未列|
|REPO_BUSINESS_ADD|double|5/5|DOUBLE|未列|
|RECEIVE_TAX_REFUND|double|5/5|DOUBLE|未列|
|RECEIVE_OTHER_OPERATE|double|5/5|DOUBLE|未列|
|OPERATE_INFLOW_OTHER|double|5/5|DOUBLE|未列|
|OPERATE_INFLOW_BALANCE|double|5/5|DOUBLE|未列|
|TOTAL_OPERATE_INFLOW|double|5/5|DOUBLE|经营活动现金流入小计|
|BUY_SERVICES|double|5/5|DOUBLE|未列|
|LOAN_ADVANCE_ADD|double|5/5|DOUBLE|未列|
|PBC_INTERBANK_ADD|double|5/5|DOUBLE|未列|
|PAY_ORIGIC_COMPENSATE|double|5/5|DOUBLE|未列|
|PAY_INTEREST_COMMISSION|double|5/5|DOUBLE|未列|
|PAY_POLICY_BONUS|double|5/5|DOUBLE|未列|
|PAY_STAFF_CASH|double|5/5|DOUBLE|支付给职工的现金|
|PAY_ALL_TAX|double|5/5|DOUBLE|支付的各项税费|
|PAY_OTHER_OPERATE|double|5/5|DOUBLE|未列|
|OPERATE_OUTFLOW_OTHER|double|5/5|DOUBLE|未列|
|OPERATE_OUTFLOW_BALANCE|double|5/5|DOUBLE|未列|
|TOTAL_OPERATE_OUTFLOW|double|5/5|DOUBLE|经营活动现金流出小计|
|OPERATE_NETCASH_OTHER|double|5/5|DOUBLE|未列|
|OPERATE_NETCASH_BALANCE|double|5/5|DOUBLE|未列|
|NETCASH_OPERATE|double|5/5|DOUBLE|经营活动产生的现金流量净额|
|WITHDRAW_INVEST|double|5/5|DOUBLE|未列|
|RECEIVE_INVEST_INCOME|double|5/5|DOUBLE|未列|
|DISPOSAL_LONG_ASSET|double|5/5|DOUBLE|未列|
|DISPOSAL_SUBSIDIARY_OTHER|double|5/5|DOUBLE|未列|
|REDUCE_PLEDGE_TIMEDEPOSITS|double|5/5|DOUBLE|时间|
|RECEIVE_OTHER_INVEST|double|5/5|DOUBLE|未列|
|INVEST_INFLOW_OTHER|double|5/5|DOUBLE|未列|
|INVEST_INFLOW_BALANCE|double|5/5|DOUBLE|未列|
|TOTAL_INVEST_INFLOW|double|5/5|DOUBLE|未列|
|CONSTRUCT_LONG_ASSET|double|5/5|DOUBLE|未列|
|INVEST_PAY_CASH|double|5/5|DOUBLE|未列|
|PLEDGE_LOAN_ADD|double|5/5|DOUBLE|未列|
|OBTAIN_SUBSIDIARY_OTHER|double|5/5|DOUBLE|未列|
|ADD_PLEDGE_TIMEDEPOSITS|double|5/5|DOUBLE|时间|
|PAY_OTHER_INVEST|double|5/5|DOUBLE|未列|
|INVEST_OUTFLOW_OTHER|double|5/5|DOUBLE|未列|
|INVEST_OUTFLOW_BALANCE|double|5/5|DOUBLE|未列|
|TOTAL_INVEST_OUTFLOW|double|5/5|DOUBLE|未列|
|INVEST_NETCASH_OTHER|double|5/5|DOUBLE|未列|
|INVEST_NETCASH_BALANCE|double|5/5|DOUBLE|未列|
|NETCASH_INVEST|double|5/5|DOUBLE|投资活动产生的现金流量净额|
|ACCEPT_INVEST_CASH|double|5/5|DOUBLE|未列|
|SUBSIDIARY_ACCEPT_INVEST|double|5/5|DOUBLE|未列|
|RECEIVE_LOAN_CASH|double|5/5|DOUBLE|未列|
|ISSUE_BOND|double|5/5|DOUBLE|未列|
|RECEIVE_OTHER_FINANCE|double|5/5|DOUBLE|未列|
|FINANCE_INFLOW_OTHER|double|5/5|DOUBLE|未列|
|FINANCE_INFLOW_BALANCE|double|5/5|DOUBLE|未列|
|TOTAL_FINANCE_INFLOW|double|5/5|DOUBLE|未列|
|PAY_DEBT_CASH|double|5/5|DOUBLE|未列|
|ASSIGN_DIVIDEND_PORFIT|double|5/5|DOUBLE|分配股利利润或偿付利息支付的现金|
|SUBSIDIARY_PAY_DIVIDEND|double|5/5|DOUBLE|未列|
|BUY_SUBSIDIARY_EQUITY|double|5/5|DOUBLE|未列|
|PAY_OTHER_FINANCE|double|5/5|DOUBLE|未列|
|SUBSIDIARY_REDUCE_CASH|double|5/5|DOUBLE|未列|
|FINANCE_OUTFLOW_OTHER|double|5/5|DOUBLE|未列|
|FINANCE_OUTFLOW_BALANCE|double|5/5|DOUBLE|未列|
|TOTAL_FINANCE_OUTFLOW|double|5/5|DOUBLE|未列|
|FINANCE_NETCASH_OTHER|double|5/5|DOUBLE|未列|
|FINANCE_NETCASH_BALANCE|double|5/5|DOUBLE|未列|
|NETCASH_FINANCE|double|5/5|DOUBLE|筹资活动产生的现金流量净额|
|RATE_CHANGE_EFFECT|double|5/5|DOUBLE|未列|
|CCE_ADD_OTHER|double|5/5|DOUBLE|未列|
|CCE_ADD_BALANCE|double|5/5|DOUBLE|未列|
|CCE_ADD|double|5/5|DOUBLE|现金及现金等价物净增加额|
|BEGIN_CCE|double|5/5|DOUBLE|期初现金及现金等价物余额|
|END_CCE_OTHER|double|5/5|DOUBLE|未列|
|END_CCE_BALANCE|double|5/5|DOUBLE|未列|
|END_CCE|double|5/5|DOUBLE|期末现金及现金等价物余额|
|NETPROFIT|double|5/5|DOUBLE|净利润|
|ASSET_IMPAIRMENT|double|5/5|DOUBLE|未列|
|FA_IR_DEPR|double|5/5|DOUBLE|未列|
|OILGAS_BIOLOGY_DEPR|double|5/5|DOUBLE|未列|
|IR_DEPR|double|5/5|DOUBLE|未列|
|IA_AMORTIZE|double|5/5|DOUBLE|未列|
|LPE_AMORTIZE|double|5/5|DOUBLE|未列|
|DEFER_INCOME_AMORTIZE|double|5/5|DOUBLE|未列|
|PREPAID_EXPENSE_REDUCE|double|5/5|DOUBLE|未列|
|ACCRUED_EXPENSE_ADD|double|5/5|DOUBLE|未列|
|DISPOSAL_LONGASSET_LOSS|double|5/5|DOUBLE|未列|
|FA_SCRAP_LOSS|double|5/5|DOUBLE|未列|
|FAIRVALUE_CHANGE_LOSS|double|5/5|DOUBLE|未列|
|FINANCE_EXPENSE|double|5/5|DOUBLE|财务费用|
|INVEST_LOSS|double|5/5|DOUBLE|未列|
|DEFER_TAX|double|5/5|DOUBLE|未列|
|DT_ASSET_REDUCE|double|5/5|DOUBLE|未列|
|DT_LIAB_ADD|double|5/5|DOUBLE|未列|
|PREDICT_LIAB_ADD|double|5/5|DOUBLE|未列|
|INVENTORY_REDUCE|double|5/5|DOUBLE|未列|
|OPERATE_RECE_REDUCE|double|5/5|DOUBLE|未列|
|OPERATE_PAYABLE_ADD|double|5/5|DOUBLE|未列|
|OTHER|double|5/5|DOUBLE|未列|
|OPERATE_NETCASH_OTHERNOTE|double|5/5|DOUBLE|未列|
|OPERATE_NETCASH_BALANCENOTE|double|5/5|DOUBLE|未列|
|NETCASH_OPERATENOTE|double|5/5|DOUBLE|未列|
|DEBT_TRANSFER_CAPITAL|double|5/5|DOUBLE|未列|
|CONVERT_BOND_1YEAR|double|5/5|DOUBLE|未列|
|FINLEASE_OBTAIN_FA|double|5/5|DOUBLE|未列|
|UNINVOLVE_INVESTFIN_OTHER|double|5/5|DOUBLE|未列|
|END_CASH|double|5/5|DOUBLE|未列|
|BEGIN_CASH|double|5/5|DOUBLE|未列|
|END_CASH_EQUIVALENTS|double|5/5|DOUBLE|未列|
|BEGIN_CASH_EQUIVALENTS|double|5/5|DOUBLE|未列|
|CCE_ADD_OTHERNOTE|double|5/5|DOUBLE|未列|
|CCE_ADD_BALANCENOTE|double|5/5|DOUBLE|未列|
|CCE_ADDNOTE|double|5/5|DOUBLE|未列|
|SALES_SERVICES_YOY|double|5/5|DOUBLE|销售商品提供劳务收到的现金（同比）|
|DEPOSIT_INTERBANK_ADD_YOY|double|5/5|DOUBLE|未列|
|LOAN_PBC_ADD_YOY|double|5/5|DOUBLE|未列|
|OFI_BF_ADD_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_ORIGIC_PREMIUM_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_REINSURE_NET_YOY|double|5/5|DOUBLE|未列|
|INSURED_INVEST_ADD_YOY|double|5/5|DOUBLE|未列|
|DISPOSAL_TFA_ADD_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_INTEREST_COMMISSION_YOY|double|5/5|DOUBLE|未列|
|BORROW_FUND_ADD_YOY|double|5/5|DOUBLE|未列|
|LOAN_ADVANCE_REDUCE_YOY|double|5/5|DOUBLE|未列|
|REPO_BUSINESS_ADD_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_TAX_REFUND_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_OTHER_OPERATE_YOY|double|5/5|DOUBLE|未列|
|OPERATE_INFLOW_OTHER_YOY|double|5/5|DOUBLE|未列|
|OPERATE_INFLOW_BALANCE_YOY|double|5/5|DOUBLE|未列|
|TOTAL_OPERATE_INFLOW_YOY|double|5/5|DOUBLE|经营活动现金流入小计（同比）|
|BUY_SERVICES_YOY|double|5/5|DOUBLE|未列|
|LOAN_ADVANCE_ADD_YOY|double|5/5|DOUBLE|未列|
|PBC_INTERBANK_ADD_YOY|double|5/5|DOUBLE|未列|
|PAY_ORIGIC_COMPENSATE_YOY|double|5/5|DOUBLE|未列|
|PAY_INTEREST_COMMISSION_YOY|double|5/5|DOUBLE|未列|
|PAY_POLICY_BONUS_YOY|double|5/5|DOUBLE|未列|
|PAY_STAFF_CASH_YOY|double|5/5|DOUBLE|支付给职工的现金（同比）|
|PAY_ALL_TAX_YOY|double|5/5|DOUBLE|支付的各项税费（同比）|
|PAY_OTHER_OPERATE_YOY|double|5/5|DOUBLE|未列|
|OPERATE_OUTFLOW_OTHER_YOY|double|5/5|DOUBLE|未列|
|OPERATE_OUTFLOW_BALANCE_YOY|double|5/5|DOUBLE|未列|
|TOTAL_OPERATE_OUTFLOW_YOY|double|5/5|DOUBLE|经营活动现金流出小计（同比）|
|OPERATE_NETCASH_OTHER_YOY|double|5/5|DOUBLE|未列|
|OPERATE_NETCASH_BALANCE_YOY|double|5/5|DOUBLE|未列|
|NETCASH_OPERATE_YOY|double|5/5|DOUBLE|经营活动产生的现金流量净额（同比）|
|WITHDRAW_INVEST_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_INVEST_INCOME_YOY|double|5/5|DOUBLE|未列|
|DISPOSAL_LONG_ASSET_YOY|double|5/5|DOUBLE|未列|
|DISPOSAL_SUBSIDIARY_OTHER_YOY|double|5/5|DOUBLE|未列|
|REDUCE_PLEDGE_TIMEDEPOSITS_YOY|double|5/5|DOUBLE|时间|
|RECEIVE_OTHER_INVEST_YOY|double|5/5|DOUBLE|未列|
|INVEST_INFLOW_OTHER_YOY|double|5/5|DOUBLE|未列|
|INVEST_INFLOW_BALANCE_YOY|double|5/5|DOUBLE|未列|
|TOTAL_INVEST_INFLOW_YOY|double|5/5|DOUBLE|未列|
|CONSTRUCT_LONG_ASSET_YOY|double|5/5|DOUBLE|未列|
|INVEST_PAY_CASH_YOY|double|5/5|DOUBLE|未列|
|PLEDGE_LOAN_ADD_YOY|double|5/5|DOUBLE|未列|
|OBTAIN_SUBSIDIARY_OTHER_YOY|double|5/5|DOUBLE|未列|
|ADD_PLEDGE_TIMEDEPOSITS_YOY|double|5/5|DOUBLE|时间|
|PAY_OTHER_INVEST_YOY|double|5/5|DOUBLE|未列|
|INVEST_OUTFLOW_OTHER_YOY|double|5/5|DOUBLE|未列|
|INVEST_OUTFLOW_BALANCE_YOY|double|5/5|DOUBLE|未列|
|TOTAL_INVEST_OUTFLOW_YOY|double|5/5|DOUBLE|未列|
|INVEST_NETCASH_OTHER_YOY|double|5/5|DOUBLE|未列|
|INVEST_NETCASH_BALANCE_YOY|double|5/5|DOUBLE|未列|
|NETCASH_INVEST_YOY|double|5/5|DOUBLE|投资活动产生的现金流量净额（同比）|
|ACCEPT_INVEST_CASH_YOY|double|5/5|DOUBLE|未列|
|SUBSIDIARY_ACCEPT_INVEST_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_LOAN_CASH_YOY|double|5/5|DOUBLE|未列|
|ISSUE_BOND_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_OTHER_FINANCE_YOY|double|5/5|DOUBLE|未列|
|FINANCE_INFLOW_OTHER_YOY|double|5/5|DOUBLE|未列|
|FINANCE_INFLOW_BALANCE_YOY|double|5/5|DOUBLE|未列|
|TOTAL_FINANCE_INFLOW_YOY|double|5/5|DOUBLE|未列|
|PAY_DEBT_CASH_YOY|double|5/5|DOUBLE|未列|
|ASSIGN_DIVIDEND_PORFIT_YOY|double|5/5|DOUBLE|分配股利利润或偿付利息支付的现金（同比）|
|SUBSIDIARY_PAY_DIVIDEND_YOY|double|5/5|DOUBLE|未列|
|BUY_SUBSIDIARY_EQUITY_YOY|double|5/5|DOUBLE|未列|
|PAY_OTHER_FINANCE_YOY|double|5/5|DOUBLE|未列|
|SUBSIDIARY_REDUCE_CASH_YOY|double|5/5|DOUBLE|未列|
|FINANCE_OUTFLOW_OTHER_YOY|double|5/5|DOUBLE|未列|
|FINANCE_OUTFLOW_BALANCE_YOY|double|5/5|DOUBLE|未列|
|TOTAL_FINANCE_OUTFLOW_YOY|double|5/5|DOUBLE|未列|
|FINANCE_NETCASH_OTHER_YOY|double|5/5|DOUBLE|未列|
|FINANCE_NETCASH_BALANCE_YOY|double|5/5|DOUBLE|未列|
|NETCASH_FINANCE_YOY|double|5/5|DOUBLE|筹资活动产生的现金流量净额（同比）|
|RATE_CHANGE_EFFECT_YOY|double|5/5|DOUBLE|未列|
|CCE_ADD_OTHER_YOY|double|5/5|DOUBLE|未列|
|CCE_ADD_BALANCE_YOY|double|5/5|DOUBLE|未列|
|CCE_ADD_YOY|double|5/5|DOUBLE|现金及现金等价物净增加额（同比）|
|BEGIN_CCE_YOY|double|5/5|DOUBLE|期初现金及现金等价物余额（同比）|
|END_CCE_OTHER_YOY|double|5/5|DOUBLE|未列|
|END_CCE_BALANCE_YOY|double|5/5|DOUBLE|未列|
|END_CCE_YOY|double|5/5|DOUBLE|期末现金及现金等价物余额（同比）|
|NETPROFIT_YOY|double|5/5|DOUBLE|净利润（同比）|
|ASSET_IMPAIRMENT_YOY|double|5/5|DOUBLE|未列|
|FA_IR_DEPR_YOY|double|5/5|DOUBLE|未列|
|OILGAS_BIOLOGY_DEPR_YOY|double|5/5|DOUBLE|未列|
|IR_DEPR_YOY|double|5/5|DOUBLE|未列|
|IA_AMORTIZE_YOY|double|5/5|DOUBLE|未列|
|LPE_AMORTIZE_YOY|double|5/5|DOUBLE|未列|
|DEFER_INCOME_AMORTIZE_YOY|double|5/5|DOUBLE|未列|
|PREPAID_EXPENSE_REDUCE_YOY|double|5/5|DOUBLE|未列|
|ACCRUED_EXPENSE_ADD_YOY|double|5/5|DOUBLE|未列|
|DISPOSAL_LONGASSET_LOSS_YOY|double|5/5|DOUBLE|未列|
|FA_SCRAP_LOSS_YOY|double|5/5|DOUBLE|未列|
|FAIRVALUE_CHANGE_LOSS_YOY|double|5/5|DOUBLE|未列|
|FINANCE_EXPENSE_YOY|double|5/5|DOUBLE|财务费用（同比）|
|INVEST_LOSS_YOY|double|5/5|DOUBLE|未列|
|DEFER_TAX_YOY|double|5/5|DOUBLE|未列|
|DT_ASSET_REDUCE_YOY|double|5/5|DOUBLE|未列|
|DT_LIAB_ADD_YOY|double|5/5|DOUBLE|未列|
|PREDICT_LIAB_ADD_YOY|double|5/5|DOUBLE|未列|
|INVENTORY_REDUCE_YOY|double|5/5|DOUBLE|未列|
|OPERATE_RECE_REDUCE_YOY|double|5/5|DOUBLE|未列|
|OPERATE_PAYABLE_ADD_YOY|double|5/5|DOUBLE|未列|
|OTHER_YOY|double|5/5|DOUBLE|未列|
|OPERATE_NETCASH_OTHERNOTE_YOY|double|5/5|DOUBLE|未列|
|OPERATE_NETCASH_BALANCENOTE_YOY|double|5/5|DOUBLE|未列|
|NETCASH_OPERATENOTE_YOY|double|5/5|DOUBLE|未列|
|DEBT_TRANSFER_CAPITAL_YOY|double|5/5|DOUBLE|未列|
|CONVERT_BOND_1YEAR_YOY|double|5/5|DOUBLE|未列|
|FINLEASE_OBTAIN_FA_YOY|double|5/5|DOUBLE|未列|
|UNINVOLVE_INVESTFIN_OTHER_YOY|double|5/5|DOUBLE|未列|
|END_CASH_YOY|double|5/5|DOUBLE|未列|
|BEGIN_CASH_YOY|double|5/5|DOUBLE|未列|
|END_CASH_EQUIVALENTS_YOY|double|5/5|DOUBLE|未列|
|BEGIN_CASH_EQUIVALENTS_YOY|double|5/5|DOUBLE|未列|
|CCE_ADD_OTHERNOTE_YOY|double|5/5|DOUBLE|未列|
|CCE_ADD_BALANCENOTE_YOY|double|5/5|DOUBLE|未列|
|CCE_ADDNOTE_YOY|double|5/5|DOUBLE|未列|
|OPINION_TYPE|string|5/5|VARCHAR|类型|
|OSOPINION_TYPE|string|5/5|VARCHAR|类型|
|MINORITY_INTEREST|double|5/5|DOUBLE|少数股东损益|
|MINORITY_INTEREST_YOY|double|5/5|DOUBLE|少数股东损益（同比）|
|USERIGHT_ASSET_AMORTIZE|double|5/5|DOUBLE|未列|
|USERIGHT_ASSET_AMORTIZE_YOY|double|5/5|DOUBLE|未列|
|DEPOSIT_IOFI_OTHER|double|5/5|DOUBLE|未列|
|CUSTOMER_DEPOSIT_ADD|double|5/5|DOUBLE|未列|
|IOFI_ADD|double|5/5|DOUBLE|未列|
|PBC_IOFI_REDUCE|double|5/5|DOUBLE|未列|
|DEPOSIT_PBC_REDUCE|double|5/5|DOUBLE|未列|
|DEPOSIT_IOFI_REDUCE|double|5/5|DOUBLE|未列|
|BORROW_REPO_ADD|double|5/5|DOUBLE|未列|
|SELL_REPO_ADD|double|5/5|DOUBLE|未列|
|LEND_RESALE_REDUCE|double|5/5|DOUBLE|未列|
|LEND_FUND_REDUCE|double|5/5|DOUBLE|未列|
|BUY_RESALE_REDUCE|double|5/5|DOUBLE|未列|
|NET_CD|double|5/5|DOUBLE|未列|
|TRADE_FINLIAB_ADD|double|5/5|DOUBLE|未列|
|TRADE_FINASSET_REDUCE|double|5/5|DOUBLE|未列|
|RECEIVE_INTEREST|double|5/5|DOUBLE|未列|
|RECEIVE_COMMISSION|double|5/5|DOUBLE|未列|
|DISPOSAL_MORTGAGE_ASSET|double|5/5|DOUBLE|未列|
|WITHDRAW_WRITEOFF_LOAN|double|5/5|DOUBLE|未列|
|LOAN_PBC_REDUCE|double|5/5|DOUBLE|未列|
|PBC_IOFI_ADD|double|5/5|DOUBLE|未列|
|DEPOSIT_PBC_ADD|double|5/5|DOUBLE|未列|
|DEPOSIT_IOFI_ADD|double|5/5|DOUBLE|未列|
|INTERBANK_OTHER_REDUCE|double|5/5|DOUBLE|未列|
|ISSUED_CD_REDUCE|double|5/5|DOUBLE|未列|
|LEND_RESALE_ADD|double|5/5|DOUBLE|未列|
|LEND_FUND_ADD|double|5/5|DOUBLE|未列|
|BUY_RESALE_ADD|double|5/5|DOUBLE|未列|
|BORROW_REPO_REDUCE|double|5/5|DOUBLE|未列|
|BORROW_FUND_REDUCE|double|5/5|DOUBLE|未列|
|SELL_REPO_REDUCE|double|5/5|DOUBLE|未列|
|TRADE_FINASSET_ADD|double|5/5|DOUBLE|未列|
|TRADE_FINLIAB_REDUCE|double|5/5|DOUBLE|未列|
|PAY_INTEREST|double|5/5|DOUBLE|未列|
|PAY_COMMISSION|double|5/5|DOUBLE|未列|
|BUY_FIN_LEASE|double|5/5|DOUBLE|未列|
|ACCOUNTS_RECE_ADD|double|5/5|DOUBLE|未列|
|RECEIVE_DIVIDEND_PROFIT|double|5/5|DOUBLE|未列|
|DISPOSAL_SUBSIDIARY_JOINT|double|5/5|DOUBLE|未列|
|ISSUE_SUBBOND|double|5/5|DOUBLE|未列|
|ISSUE_OTHER_BOND|double|5/5|DOUBLE|未列|
|ISSUE_CD|double|5/5|DOUBLE|未列|
|RECEIVE_ADD_EQUITY|double|5/5|DOUBLE|未列|
|PAY_BOND_INTEREST|double|5/5|DOUBLE|未列|
|ISSUE_SHARES_EXPENSE|double|5/5|DOUBLE|股本|
|PROVISION_INVEST_IMPAIRMENT|double|5/5|DOUBLE|未列|
|TRANSFER_INVEST_IMPAIRMENT|double|5/5|DOUBLE|未列|
|PROVISION_LOAN_IMPAIRMENT|double|5/5|DOUBLE|未列|
|OTHER_ASSET_IMPAIRMENT|double|5/5|DOUBLE|未列|
|PROVISION_PREDICT_LIAB|double|5/5|DOUBLE|未列|
|FIXED_ASSET_DEPR|double|5/5|DOUBLE|未列|
|IA_LPE_AMORTIZE|double|5/5|DOUBLE|未列|
|LONGASSET_AMORTIZE|double|5/5|DOUBLE|未列|
|RECEIVE_WRITEOFF|double|5/5|DOUBLE|未列|
|EXCHANGE_LOSS|double|5/5|DOUBLE|未列|
|BOND_INTEREST_EXPENSE|double|5/5|DOUBLE|未列|
|LOAN_REDUCE|double|5/5|DOUBLE|未列|
|DEPOSIT_ADD|double|5/5|DOUBLE|未列|
|LEND_ADD|double|5/5|DOUBLE|未列|
|FINASSET_REDUCE|double|5/5|DOUBLE|未列|
|FINLIAB_ADD|double|5/5|DOUBLE|未列|
|FBOPERATE_NETCASH_OTHER|double|5/5|DOUBLE|未列|
|FBOPERATE_NETCASH_BALANCE|double|5/5|DOUBLE|未列|
|FBNETCASH_OPERATE|double|5/5|DOUBLE|未列|
|FBCCE_ADD_OTHER|double|5/5|DOUBLE|未列|
|FBCCE_ADD_BALANCE|double|5/5|DOUBLE|未列|
|FBCCE_ADD|double|5/5|DOUBLE|未列|
|CREDIT_IMPAIRMENT_INCOME|double|5/5|DOUBLE|信用减值损失（按收益列示）|
|DEPOSIT_IOFI_OTHER_YOY|double|5/5|DOUBLE|未列|
|CUSTOMER_DEPOSIT_ADD_YOY|double|5/5|DOUBLE|未列|
|IOFI_ADD_YOY|double|5/5|DOUBLE|未列|
|PBC_IOFI_REDUCE_YOY|double|5/5|DOUBLE|未列|
|DEPOSIT_PBC_REDUCE_YOY|double|5/5|DOUBLE|未列|
|DEPOSIT_IOFI_REDUCE_YOY|double|5/5|DOUBLE|未列|
|BORROW_REPO_ADD_YOY|double|5/5|DOUBLE|未列|
|SELL_REPO_ADD_YOY|double|5/5|DOUBLE|未列|
|LEND_RESALE_REDUCE_YOY|double|5/5|DOUBLE|未列|
|LEND_FUND_REDUCE_YOY|double|5/5|DOUBLE|未列|
|BUY_RESALE_REDUCE_YOY|double|5/5|DOUBLE|未列|
|NET_CD_YOY|double|5/5|DOUBLE|未列|
|TRADE_FINLIAB_ADD_YOY|double|5/5|DOUBLE|未列|
|TRADE_FINASSET_REDUCE_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_INTEREST_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_COMMISSION_YOY|double|5/5|DOUBLE|未列|
|DISPOSAL_MORTGAGE_ASSET_YOY|double|5/5|DOUBLE|未列|
|WITHDRAW_WRITEOFF_LOAN_YOY|double|5/5|DOUBLE|未列|
|LOAN_PBC_REDUCE_YOY|double|5/5|DOUBLE|未列|
|PBC_IOFI_ADD_YOY|double|5/5|DOUBLE|未列|
|DEPOSIT_PBC_ADD_YOY|double|5/5|DOUBLE|未列|
|DEPOSIT_IOFI_ADD_YOY|double|5/5|DOUBLE|未列|
|INTERBANK_OTHER_REDUCE_YOY|double|5/5|DOUBLE|未列|
|ISSUED_CD_REDUCE_YOY|double|5/5|DOUBLE|未列|
|LEND_RESALE_ADD_YOY|double|5/5|DOUBLE|未列|
|LEND_FUND_ADD_YOY|double|5/5|DOUBLE|未列|
|BUY_RESALE_ADD_YOY|double|5/5|DOUBLE|未列|
|BORROW_REPO_REDUCE_YOY|double|5/5|DOUBLE|未列|
|BORROW_FUND_REDUCE_YOY|double|5/5|DOUBLE|未列|
|SELL_REPO_REDUCE_YOY|double|5/5|DOUBLE|未列|
|TRADE_FINASSET_ADD_YOY|double|5/5|DOUBLE|未列|
|TRADE_FINLIAB_REDUCE_YOY|double|5/5|DOUBLE|未列|
|PAY_INTEREST_YOY|double|5/5|DOUBLE|未列|
|PAY_COMMISSION_YOY|double|5/5|DOUBLE|未列|
|BUY_FIN_LEASE_YOY|double|5/5|DOUBLE|未列|
|ACCOUNTS_RECE_ADD_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_DIVIDEND_PROFIT_YOY|double|5/5|DOUBLE|未列|
|DISPOSAL_SUBSIDIARY_JOINT_YOY|double|5/5|DOUBLE|未列|
|ISSUE_SUBBOND_YOY|double|5/5|DOUBLE|未列|
|ISSUE_OTHER_BOND_YOY|double|5/5|DOUBLE|未列|
|ISSUE_CD_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_ADD_EQUITY_YOY|double|5/5|DOUBLE|未列|
|PAY_BOND_INTEREST_YOY|double|5/5|DOUBLE|未列|
|ISSUE_SHARES_EXPENSE_YOY|double|5/5|DOUBLE|股本|
|PROVISION_INVEST_IMPAIRMENT_YOY|double|5/5|DOUBLE|未列|
|TRANSFER_INVEST_IMPAIRMENT_YOY|double|5/5|DOUBLE|未列|
|PROVISION_LOAN_IMPAIRMENT_YOY|double|5/5|DOUBLE|未列|
|OTHER_ASSET_IMPAIRMENT_YOY|double|5/5|DOUBLE|未列|
|PROVISION_PREDICT_LIAB_YOY|double|5/5|DOUBLE|未列|
|FIXED_ASSET_DEPR_YOY|double|5/5|DOUBLE|未列|
|IA_LPE_AMORTIZE_YOY|double|5/5|DOUBLE|未列|
|LONGASSET_AMORTIZE_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_WRITEOFF_YOY|double|5/5|DOUBLE|未列|
|EXCHANGE_LOSS_YOY|double|5/5|DOUBLE|未列|
|BOND_INTEREST_EXPENSE_YOY|double|5/5|DOUBLE|未列|
|LOAN_REDUCE_YOY|double|5/5|DOUBLE|未列|
|DEPOSIT_ADD_YOY|double|5/5|DOUBLE|未列|
|LEND_ADD_YOY|double|5/5|DOUBLE|未列|
|FINASSET_REDUCE_YOY|double|5/5|DOUBLE|未列|
|FINLIAB_ADD_YOY|double|5/5|DOUBLE|未列|
|FBOPERATE_NETCASH_OTHER_YOY|double|5/5|DOUBLE|未列|
|FBOPERATE_NETCASH_BALANCE_YOY|double|5/5|DOUBLE|未列|
|FBNETCASH_OPERATE_YOY|double|5/5|DOUBLE|未列|
|FBCCE_ADD_OTHER_YOY|double|5/5|DOUBLE|未列|
|FBCCE_ADD_BALANCE_YOY|double|5/5|DOUBLE|未列|
|FBCCE_ADD_YOY|double|5/5|DOUBLE|未列|
|CREDIT_IMPAIRMENT_INCOME_YOY|double|5/5|DOUBLE|信用减值损失（按收益列示）（同比）|
|OTHERFINTOOL_ADD|double|5/5|DOUBLE|未列|
|UNDERWRITE_SECURITY|double|5/5|DOUBLE|未列|
|RECEIVE_AGENT_TRADE|double|5/5|DOUBLE|未列|
|RECEIVE_BUY_RESALE|double|5/5|DOUBLE|未列|
|RECEIVE_AGENT_UNDERWRITE|double|5/5|DOUBLE|未列|
|TRADE_SETTLE_ADD|double|5/5|DOUBLE|未列|
|DIRECT_INVEST_ADD|double|5/5|DOUBLE|未列|
|PAY_BUY_RESALE|double|5/5|DOUBLE|未列|
|DISPOSAL_TFA_REDUCE|double|5/5|DOUBLE|未列|
|OTHERFINTOOL_REDUCE|double|5/5|DOUBLE|未列|
|TRADE_SETTLE_REDUCE|double|5/5|DOUBLE|未列|
|DIRECT_INVEST_REDUCE|double|5/5|DOUBLE|未列|
|REPO_BUSINESS_REDUCE|double|5/5|DOUBLE|未列|
|PAY_AGENT_TRADE|double|5/5|DOUBLE|未列|
|DISPOSAL_AFA_ADD|double|5/5|DOUBLE|未列|
|DISPOSAL_AFA_REDUCE|double|5/5|DOUBLE|未列|
|AFA_REDUCE|double|5/5|DOUBLE|未列|
|OTHERFINTOOL_ADD_YOY|double|5/5|DOUBLE|未列|
|UNDERWRITE_SECURITY_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_AGENT_TRADE_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_BUY_RESALE_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_AGENT_UNDERWRITE_YOY|double|5/5|DOUBLE|未列|
|TRADE_SETTLE_ADD_YOY|double|5/5|DOUBLE|未列|
|DIRECT_INVEST_ADD_YOY|double|5/5|DOUBLE|未列|
|PAY_BUY_RESALE_YOY|double|5/5|DOUBLE|未列|
|DISPOSAL_TFA_REDUCE_YOY|double|5/5|DOUBLE|未列|
|OTHERFINTOOL_REDUCE_YOY|double|5/5|DOUBLE|未列|
|TRADE_SETTLE_REDUCE_YOY|double|5/5|DOUBLE|未列|
|DIRECT_INVEST_REDUCE_YOY|double|5/5|DOUBLE|未列|
|REPO_BUSINESS_REDUCE_YOY|double|5/5|DOUBLE|未列|
|PAY_AGENT_TRADE_YOY|double|5/5|DOUBLE|未列|
|DISPOSAL_AFA_ADD_YOY|double|5/5|DOUBLE|未列|
|DISPOSAL_AFA_REDUCE_YOY|double|5/5|DOUBLE|未列|
|AFA_REDUCE_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_TRADE_FINASSET|double|5/5|DOUBLE|未列|
|BANKSECURITY_LEND_ADD|double|5/5|DOUBLE|未列|
|PBC_INTERBANK_REDUCE|double|5/5|DOUBLE|未列|
|BANKSECURITY_REPO_ADD|double|5/5|DOUBLE|未列|
|BANKSECURITY_RESALE_REDUCE|double|5/5|DOUBLE|未列|
|PAY_REINSURE|double|5/5|DOUBLE|未列|
|BANKSECURITY_LEND_REDUCE|double|5/5|DOUBLE|未列|
|BANKSECURITY_RESALE_ADD|double|5/5|DOUBLE|未列|
|BANKSECURITY_REPO_REDUCE|double|5/5|DOUBLE|未列|
|INSURED_INVEST_REDUCE|double|5/5|DOUBLE|未列|
|PAY_TRADE_FINASSET|double|5/5|DOUBLE|未列|
|INSURED_PLA|double|5/5|DOUBLE|未列|
|PURCHASE_SUBSIDIARY_OTHER|double|5/5|DOUBLE|未列|
|DISPOSAL_SUBSIDIARY_OUTFLOW|double|5/5|DOUBLE|未列|
|RECEIVE_SELL_REPO|double|5/5|DOUBLE|未列|
|PAY_SELL_REPO|double|5/5|DOUBLE|未列|
|EXTRACT_INSURANCE_RESERVE|double|5/5|DOUBLE|未列|
|EXTRACT_UNEXPIRE_RESERVE|double|5/5|DOUBLE|未列|
|FB_OPERATE_NETCASH_OTHER|double|5/5|DOUBLE|未列|
|FB_OPERATE_NETCASH_BALANCE|double|5/5|DOUBLE|未列|
|FB_NETCASH_OPERATE|double|5/5|DOUBLE|未列|
|FB_CCE_ADD_OTHER|double|5/5|DOUBLE|未列|
|FB_CCE_ADD_BALANCE|double|5/5|DOUBLE|未列|
|FB_CCE_ADD|double|5/5|DOUBLE|未列|
|RECEIVE_TRADE_FINASSET_YOY|double|5/5|DOUBLE|未列|
|BANKSECURITY_LEND_ADD_YOY|double|5/5|DOUBLE|未列|
|PBC_INTERBANK_REDUCE_YOY|double|5/5|DOUBLE|未列|
|BANKSECURITY_REPO_ADD_YOY|double|5/5|DOUBLE|未列|
|BANKSECURITY_RESALE_REDUCE_YOY|double|5/5|DOUBLE|未列|
|PAY_REINSURE_YOY|double|5/5|DOUBLE|未列|
|BANKSECURITY_LEND_REDUCE_YOY|double|5/5|DOUBLE|未列|
|BANKSECURITY_RESALE_ADD_YOY|double|5/5|DOUBLE|未列|
|BANKSECURITY_REPO_REDUCE_YOY|double|5/5|DOUBLE|未列|
|INSURED_INVEST_REDUCE_YOY|double|5/5|DOUBLE|未列|
|PAY_TRADE_FINASSET_YOY|double|5/5|DOUBLE|未列|
|INSURED_PLA_YOY|double|5/5|DOUBLE|未列|
|PURCHASE_SUBSIDIARY_OTHER_YOY|double|5/5|DOUBLE|未列|
|DISPOSAL_SUBSIDIARY_OUTFLOW_YOY|double|5/5|DOUBLE|未列|
|RECEIVE_SELL_REPO_YOY|double|5/5|DOUBLE|未列|
|PAY_SELL_REPO_YOY|double|5/5|DOUBLE|未列|
|EXTRACT_INSURANCE_RESERVE_YOY|double|5/5|DOUBLE|未列|
|EXTRACT_UNEXPIRE_RESERVE_YOY|double|5/5|DOUBLE|未列|
|FB_OPERATE_NETCASH_OTHER_YOY|double|5/5|DOUBLE|未列|
|FB_OPERATE_NETCASH_BALANCE_YOY|double|5/5|DOUBLE|未列|
|FB_NETCASH_OPERATE_YOY|double|5/5|DOUBLE|未列|
|FB_CCE_ADD_OTHER_YOY|double|5/5|DOUBLE|未列|
|FB_CCE_ADD_BALANCE_YOY|double|5/5|DOUBLE|未列|
|FB_CCE_ADD_YOY|double|5/5|DOUBLE|未列|

<a id="p57"></a>
## cn_fin_statements/cashflow_delisted · 现金流量表(退市公司·统一)

文件 3；页脚行数合计 707（不等于去重样本数）；字节 529,950。目录：`cn_fin_statements/cashflow_delisted/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2024, 2025-03, 2025-06

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|3/3|VARCHAR|标的代码|
|symbol6|string|3/3|VARCHAR|未列|
|报告期|date32[day]|3/3|DATE|未列|
|报表核心指标|string|3/3|VARCHAR|未列|
|报表全部指标|string|3/3|VARCHAR|未列|
|一、经营活动产生的现金流量|string|3/3|VARCHAR|未列|
|客户存款和同业存放款项净增加额|double|3/3|DOUBLE|未列|
|向中央银行借款净增加额|double|3/3|DOUBLE|未列|
|向其他金融机构拆入资金净增加额|double|3/3|DOUBLE|未列|
|收取利息、手续费及佣金的现金|double|3/3|DOUBLE|未列|
|收到其他与经营活动有关的现金|double|3/3|DOUBLE|未列|
|经营活动现金流入小计|double|3/3|DOUBLE|未列|
|客户贷款及垫款净增加额|double|3/3|DOUBLE|未列|
|存放中央银行和同业款项净增加额|double|3/3|DOUBLE|未列|
|支付利息、手续费及佣金的现金|double|3/3|DOUBLE|未列|
|支付给职工以及为职工支付的现金|double|3/3|DOUBLE|未列|
|支付的各项税费|double|3/3|DOUBLE|未列|
|支付其他与经营活动有关的现金|double|3/3|DOUBLE|未列|
|经营活动现金流出小计|double|3/3|DOUBLE|未列|
|经营活动产生的现金流量净额|double|3/3|DOUBLE|未列|
|二、投资活动产生的现金流量|string|3/3|VARCHAR|未列|
|收回投资收到的现金|double|3/3|DOUBLE|未列|
|取得投资收益收到的现金|double|3/3|DOUBLE|未列|
|处置固定资产、无形资产和其他长期资产收回的现金净额|double|3/3|DOUBLE|未列|
|投资活动现金流入小计|double|3/3|DOUBLE|未列|
|投资支付的现金|double|3/3|DOUBLE|未列|
|购建固定资产、无形资产和其他长期资产支付的现金|double|3/3|DOUBLE|未列|
|支付其他与投资活动有关的现金|double|3/3|DOUBLE|未列|
|投资活动现金流出小计|double|3/3|DOUBLE|未列|
|投资活动产生的现金流量净额|double|3/3|DOUBLE|未列|
|三、筹资活动产生的现金流量|string|3/3|VARCHAR|未列|
|发行债券收到的现金|double|3/3|DOUBLE|未列|
|筹资活动现金流入小计|double|3/3|DOUBLE|未列|
|分配股利、利润或偿付利息支付的现金|double|3/3|DOUBLE|未列|
|筹资活动现金流出小计|double|3/3|DOUBLE|未列|
|筹资活动产生的现金流量净额|double|3/3|DOUBLE|未列|
|补充资料：|string|3/3|VARCHAR|未列|
|1、将净利润调节为经营活动现金流量：|string|3/3|VARCHAR|未列|
|净利润|double|3/3|DOUBLE|未列|
|无形资产摊销|double|3/3|DOUBLE|未列|
|长期待摊费用摊销|double|3/3|DOUBLE|未列|
|处置固定资产、无形资产和其他长期资产的损失|double|3/3|DOUBLE|未列|
|固定资产报废损失|double|3/3|DOUBLE|未列|
|公允价值变动损失|double|3/3|DOUBLE|未列|
|财务费用|double|3/3|DOUBLE|未列|
|投资损失|double|3/3|DOUBLE|未列|
|递延所得税负债增加|double|3/3|DOUBLE|未列|
|存货的减少|double|3/3|DOUBLE|未列|
|经营性应收项目的减少|double|3/3|DOUBLE|未列|
|经营性应付项目的增加|double|3/3|DOUBLE|未列|
|其他|double|3/3|DOUBLE|未列|
|间接法-经营活动产生的现金流量净额|double|3/3|DOUBLE|未列|
|2、不涉及现金收支的重大投资和筹资活动：|string|3/3|VARCHAR|未列|
|3、现金及现金等价物净变动情况：|string|3/3|VARCHAR|未列|
|现金的期末余额|double|3/3|DOUBLE|未列|
|间接法-现金及现金等价物净增加额|double|3/3|DOUBLE|未列|
|销售商品、提供劳务收到的现金|double|3/3|DOUBLE|未列|
|购买商品、接受劳务支付的现金|double|3/3|DOUBLE|买方相关|
|取得子公司及其他营业单位支付的现金净额|double|3/3|DOUBLE|未列|
|吸收投资收到的现金|double|3/3|DOUBLE|未列|
|取得借款收到的现金|double|3/3|DOUBLE|未列|
|序号|string|3/3|VARCHAR|未列|
|证券代码|string|3/3|VARCHAR|未列|
|代码|double|3/3|DOUBLE|未列|
|名称|string|3/3|VARCHAR|未列|
|组织代码|string|3/3|VARCHAR|未列|
|组织类型|string|3/3|VARCHAR|未列|
|报告日期|date32[day]|3/3|DATE|未列|
|报告类型|string|3/3|VARCHAR|未列|
|报告日期名称|string|3/3|VARCHAR|未列|
|证券类型代码|string|3/3|VARCHAR|未列|
|通知日期|string|3/3|VARCHAR|未列|
|更新日期|string|3/3|VARCHAR|未列|
|货币|string|3/3|VARCHAR|未列|
|收到原保险合同保费取得的现金|double|3/3|DOUBLE|未列|
|收到再保险业务现金净额|double|3/3|DOUBLE|未列|
|保户储金及投资款净增加额|double|3/3|DOUBLE|未列|
|处置交易性金融资产净增加额|double|3/3|DOUBLE|未列|
|拆入资金净增加额|double|3/3|DOUBLE|未列|
|发放贷款及垫款的净减少额|double|3/3|DOUBLE|未列|
|回购业务资金净增加额|double|3/3|DOUBLE|未列|
|收到的税收返还|double|3/3|DOUBLE|未列|
|经营活动现金流入的其他项目|double|3/3|DOUBLE|未列|
|经营活动现金流入的平衡项目|double|3/3|DOUBLE|未列|
|支付原保险合同赔付等款项的现金|double|3/3|DOUBLE|未列|
|支付保单红利的现金|double|3/3|DOUBLE|未列|
|经营活动现金流出的其他项目|double|3/3|DOUBLE|未列|
|经营活动现金流出的平衡项目|double|3/3|DOUBLE|未列|
|经营活动产生的现金流量净额其他项目|double|3/3|DOUBLE|未列|
|经营活动产生的现金流量净额平衡项目|double|3/3|DOUBLE|未列|
|投资活动产生的现金流量|double|3/3|DOUBLE|未列|
|处置子公司及其他营业单位收到的现金|double|3/3|DOUBLE|未列|
|减少质押和定期存款所收到的现金|double|3/3|DOUBLE|未列|
|收到的其他与投资活动有关的现金|double|3/3|DOUBLE|未列|
|投资活动现金流入的其他项目|double|3/3|DOUBLE|未列|
|投资活动现金流入的平衡项目|double|3/3|DOUBLE|未列|
|质押贷款净增加额|double|3/3|DOUBLE|未列|
|增加质押和定期存款所支付的现金|double|3/3|DOUBLE|未列|
|投资活动现金流出的其他项目|double|3/3|DOUBLE|未列|
|投资活动现金流出的平衡项目|double|3/3|DOUBLE|未列|
|投资活动产生的现金流量净额其他项目|double|3/3|DOUBLE|未列|
|投资活动产生的现金流量净额平衡项目|double|3/3|DOUBLE|未列|
|筹资活动产生的现金流量|double|3/3|DOUBLE|未列|
|其中:子公司吸收少数股东投资收到的现金|double|3/3|DOUBLE|未列|
|收到的其他与筹资活动有关的现金|double|3/3|DOUBLE|未列|
|筹资活动现金流入的其他项目|double|3/3|DOUBLE|未列|
|筹资活动现金流入的平衡项目|double|3/3|DOUBLE|未列|
|偿还债务所支付的现金|double|3/3|DOUBLE|未列|
|其中:子公司支付给少数股东的股利、利润|double|3/3|DOUBLE|未列|
|购买子公司少数股权而支付的现金|double|3/3|DOUBLE|买方相关|
|支付的其他与筹资活动有关的现金|double|3/3|DOUBLE|未列|
|其中:子公司减资支付给少数股东的现金|double|3/3|DOUBLE|未列|
|筹资活动现金流出的其他项目|double|3/3|DOUBLE|未列|
|筹资活动现金流出的平衡项目|double|3/3|DOUBLE|未列|
|筹资活动产生的现金流量净额其他项目|double|3/3|DOUBLE|未列|
|筹资活动产生的现金流量净额平衡项目|double|3/3|DOUBLE|未列|
|汇率变动对现金及现金等价物的影响|double|3/3|DOUBLE|未列|
|现金及现金等价物净增加额其他项目|double|3/3|DOUBLE|未列|
|现金及现金等价物净增加额平衡项目|double|3/3|DOUBLE|未列|
|现金及现金等价物净增加额|double|3/3|DOUBLE|未列|
|加:期初现金及现金等价物余额|double|3/3|DOUBLE|未列|
|期末现金及现金等价物余额其他项目|double|3/3|DOUBLE|未列|
|期末现金及现金等价物余额平衡项目|double|3/3|DOUBLE|未列|
|期末现金及现金等价物余额|double|3/3|DOUBLE|未列|
|补充资料|double|3/3|DOUBLE|未列|
|资产减值准备|double|3/3|DOUBLE|未列|
|固定资产和投资性房地产折旧|double|3/3|DOUBLE|未列|
|其中:固定资产折旧、油气资产折耗、生产性生物资产折旧|double|3/3|DOUBLE|未列|
|投资性房地产折旧|double|3/3|DOUBLE|未列|
|递延收益摊销|double|3/3|DOUBLE|未列|
|待摊费用的减少|double|3/3|DOUBLE|未列|
|预提费用的增加|double|3/3|DOUBLE|未列|
|递延所得税|double|3/3|DOUBLE|未列|
|其中:递延所得税资产减少|double|3/3|DOUBLE|未列|
|预计负债的增加|double|3/3|DOUBLE|未列|
|经营活动产生的现金流量净额其他项目.1|double|3/3|DOUBLE|未列|
|经营活动产生的现金流量净额平衡项目.1|double|3/3|DOUBLE|未列|
|经营活动产生的现金流量净额.1|double|3/3|DOUBLE|未列|
|债务转为资本|double|3/3|DOUBLE|未列|
|一年内到期的可转换公司债券|double|3/3|DOUBLE|未列|
|融资租入固定资产|double|3/3|DOUBLE|未列|
|不涉及现金收支的投资和筹资活动金额其他项目|double|3/3|DOUBLE|未列|
|减:现金的期初余额|double|3/3|DOUBLE|未列|
|加:现金等价物的期末余额|double|3/3|DOUBLE|未列|
|减:现金等价物的期初余额|double|3/3|DOUBLE|未列|
|现金及现金等价物净增加额其他项目.1|double|3/3|DOUBLE|未列|
|现金及现金等价物净增加额平衡项目.1|double|3/3|DOUBLE|未列|
|现金及现金等价物的净增加额|double|3/3|DOUBLE|未列|
|销售商品、提供劳务收到的现金同比增长|double|3/3|DOUBLE|未列|
|客户存款和同业存放款项净增加额同比增长|double|3/3|DOUBLE|未列|
|向中央银行借款净增加额同比增长|double|3/3|DOUBLE|未列|
|向其他金融机构拆入资金净增加额同比增长|double|3/3|DOUBLE|未列|
|收到原保险合同保费取得的现金同比增长|double|3/3|DOUBLE|未列|
|收到再保险业务现金净额同比增长|double|3/3|DOUBLE|未列|
|保户储金及投资款净增加额同比增长|double|3/3|DOUBLE|未列|
|处置交易性金融资产净增加额同比增长|double|3/3|DOUBLE|未列|
|收取利息、手续费及佣金的现金同比增长|double|3/3|DOUBLE|未列|
|拆入资金净增加额同比增长|double|3/3|DOUBLE|未列|
|发放贷款及垫款的净减少额同比增长|string|3/3|VARCHAR|未列|
|回购业务资金净增加额同比增长|double|3/3|DOUBLE|未列|
|收到的税收返还同比增长|double|3/3|DOUBLE|未列|
|收到其他与经营活动有关的现金同比增长|double|3/3|DOUBLE|未列|
|经营活动现金流入的其他项目同比增长|double|3/3|DOUBLE|未列|
|经营活动现金流入的平衡项目同比增长|double|3/3|DOUBLE|未列|
|经营活动现金流入小计同比增长|double|3/3|DOUBLE|未列|
|购买商品、接受劳务支付的现金同比增长|double|3/3|DOUBLE|买方相关|
|客户贷款及垫款净增加额同比增长|double|3/3|DOUBLE|未列|
|存放中央银行和同业款项净增加额同比增长|double|3/3|DOUBLE|未列|
|支付原保险合同赔付等款项的现金同比增长|double|3/3|DOUBLE|未列|
|支付利息、手续费及佣金的现金同比增长|double|3/3|DOUBLE|未列|
|支付保单红利的现金同比增长|double|3/3|DOUBLE|未列|
|支付给职工以及为职工支付的现金同比增长|double|3/3|DOUBLE|未列|
|支付的各项税费同比增长|double|3/3|DOUBLE|未列|
|支付其他与经营活动有关的现金同比增长|double|3/3|DOUBLE|未列|
|经营活动现金流出的其他项目同比增长|double|3/3|DOUBLE|未列|
|经营活动现金流出的平衡项目同比增长|double|3/3|DOUBLE|未列|
|经营活动现金流出小计同比增长|double|3/3|DOUBLE|未列|
|经营活动产生的现金流量净额其他项目同比增长|string|3/3|VARCHAR|未列|
|经营活动产生的现金流量净额平衡项目同比增长|double|3/3|DOUBLE|未列|
|经营活动产生的现金流量净额同比增长|double|3/3|DOUBLE|未列|
|投资活动产生的现金流量同比增长|double|3/3|DOUBLE|未列|
|取得投资收益收到的现金同比增长|double|3/3|DOUBLE|未列|
|处置固定资产、无形资产和其他长期资产收回的现金净额同比增长|double|3/3|DOUBLE|未列|
|处置子公司及其他营业单位收到的现金同比增长|double|3/3|DOUBLE|未列|
|减少质押和定期存款所收到的现金同比增长|string|3/3|VARCHAR|未列|
|收到的其他与投资活动有关的现金同比增长|double|3/3|DOUBLE|未列|
|投资活动现金流入的其他项目同比增长|double|3/3|DOUBLE|未列|
|投资活动现金流入的平衡项目同比增长|double|3/3|DOUBLE|未列|
|投资活动现金流入小计同比增长|double|3/3|DOUBLE|未列|
|购建固定资产、无形资产和其他长期资产支付的现金同比增长|double|3/3|DOUBLE|未列|
|投资支付的现金同比增长|double|3/3|DOUBLE|未列|
|质押贷款净增加额同比增长|double|3/3|DOUBLE|未列|
|取得子公司及其他营业单位支付的现金净额同比增长|double|3/3|DOUBLE|未列|
|增加质押和定期存款所支付的现金同比增长|string|3/3|VARCHAR|未列|
|支付其他与投资活动有关的现金同比增长|double|3/3|DOUBLE|未列|
|投资活动现金流出的其他项目同比增长|double|3/3|DOUBLE|未列|
|投资活动现金流出的平衡项目同比增长|double|3/3|DOUBLE|未列|
|投资活动现金流出小计同比增长|double|3/3|DOUBLE|未列|
|投资活动产生的现金流量净额其他项目同比增长|string|3/3|VARCHAR|未列|
|投资活动产生的现金流量净额平衡项目同比增长|double|3/3|DOUBLE|未列|
|投资活动产生的现金流量净额同比增长|double|3/3|DOUBLE|未列|
|筹资活动产生的现金流量同比增长|double|3/3|DOUBLE|未列|
|其中:子公司吸收少数股东投资收到的现金同比增长|double|3/3|DOUBLE|未列|
|取得借款收到的现金同比增长|double|3/3|DOUBLE|未列|
|发行债券收到的现金同比增长|double|3/3|DOUBLE|未列|
|收到的其他与筹资活动有关的现金同比增长|double|3/3|DOUBLE|未列|
|筹资活动现金流入的其他项目同比增长|double|3/3|DOUBLE|未列|
|筹资活动现金流入的平衡项目同比增长|double|3/3|DOUBLE|未列|
|筹资活动现金流入小计同比增长|double|3/3|DOUBLE|未列|
|偿还债务所支付的现金同比增长|double|3/3|DOUBLE|未列|
|分配股利、利润或偿付利息支付的现金同比增长|double|3/3|DOUBLE|未列|
|其中:子公司支付给少数股东的股利、利润同比增长|double|3/3|DOUBLE|未列|
|购买子公司少数股权而支付的现金同比增长|string|3/3|VARCHAR|买方相关|
|支付的其他与筹资活动有关的现金同比增长|double|3/3|DOUBLE|未列|
|其中:子公司减资支付给少数股东的现金同比增长|string|3/3|VARCHAR|未列|
|筹资活动现金流出的其他项目同比增长|double|3/3|DOUBLE|未列|
|筹资活动现金流出的平衡项目同比增长|double|3/3|DOUBLE|未列|
|筹资活动现金流出小计同比增长|double|3/3|DOUBLE|未列|
|筹资活动产生的现金流量净额其他项目同比增长|string|3/3|VARCHAR|未列|
|筹资活动产生的现金流量净额平衡项目同比增长|double|3/3|DOUBLE|未列|
|筹资活动产生的现金流量净额同比增长|double|3/3|DOUBLE|未列|
|汇率变动对现金及现金等价物的影响同比增长|double|3/3|DOUBLE|未列|
|现金及现金等价物净增加额其他项目同比增长|string|3/3|VARCHAR|未列|
|现金及现金等价物净增加额平衡项目同比增长|double|3/3|DOUBLE|未列|
|现金及现金等价物净增加额同比增长|double|3/3|DOUBLE|未列|
|加:期初现金及现金等价物余额同比增长|double|3/3|DOUBLE|未列|
|期末现金及现金等价物余额其他项目同比增长|double|3/3|DOUBLE|未列|
|期末现金及现金等价物余额平衡项目同比增长|double|3/3|DOUBLE|未列|
|期末现金及现金等价物余额同比增长|double|3/3|DOUBLE|未列|
|补充资料同比增长|double|3/3|DOUBLE|未列|
|资产减值准备同比增长|double|3/3|DOUBLE|未列|
|固定资产和投资性房地产折旧同比增长|double|3/3|DOUBLE|未列|
|其中:固定资产折旧、油气资产折耗、生产性生物资产折旧同比增长|double|3/3|DOUBLE|未列|
|投资性房地产折旧同比增长|double|3/3|DOUBLE|未列|
|无形资产摊销同比增长|double|3/3|DOUBLE|未列|
|长期待摊费用摊销同比增长|double|3/3|DOUBLE|未列|
|递延收益摊销同比增长|double|3/3|DOUBLE|未列|
|待摊费用的减少同比增长|double|3/3|DOUBLE|未列|
|预提费用的增加同比增长|double|3/3|DOUBLE|未列|
|处置固定资产、无形资产和其他长期资产的损失同比增长|double|3/3|DOUBLE|未列|
|固定资产报废损失同比增长|double|3/3|DOUBLE|未列|
|公允价值变动损失同比增长|double|3/3|DOUBLE|未列|
|财务费用同比增长|double|3/3|DOUBLE|未列|
|投资损失同比增长|double|3/3|DOUBLE|未列|
|递延所得税同比增长|double|3/3|DOUBLE|未列|
|其中:递延所得税资产减少同比增长|double|3/3|DOUBLE|未列|
|递延所得税负债增加同比增长|double|3/3|DOUBLE|未列|
|预计负债的增加同比增长|double|3/3|DOUBLE|未列|
|存货的减少同比增长|double|3/3|DOUBLE|未列|
|经营性应收项目的减少同比增长|double|3/3|DOUBLE|未列|
|经营性应付项目的增加同比增长|double|3/3|DOUBLE|未列|
|其他同比增长|double|3/3|DOUBLE|未列|
|经营活动产生的现金流量净额其他项目同比增长.1|double|3/3|DOUBLE|未列|
|经营活动产生的现金流量净额平衡项目同比增长.1|double|3/3|DOUBLE|未列|
|经营活动产生的现金流量净额同比增长.1|double|3/3|DOUBLE|未列|
|债务转为资本同比增长|double|3/3|DOUBLE|未列|
|一年内到期的可转换公司债券同比增长|double|3/3|DOUBLE|未列|
|融资租入固定资产同比增长|double|3/3|DOUBLE|未列|
|不涉及现金收支的投资和筹资活动金额其他项目同比增长|double|3/3|DOUBLE|未列|
|现金的期末余额同比增长|double|3/3|DOUBLE|未列|
|减:现金的期初余额同比增长|double|3/3|DOUBLE|未列|
|加:现金等价物的期末余额同比增长|double|3/3|DOUBLE|未列|
|减:现金等价物的期初余额同比增长|double|3/3|DOUBLE|未列|
|现金及现金等价物净增加额其他项目同比增长.1|double|3/3|DOUBLE|未列|
|现金及现金等价物净增加额平衡项目同比增长.1|double|3/3|DOUBLE|未列|
|现金及现金等价物的净增加额同比增长|double|3/3|DOUBLE|未列|
|审计意见|string|3/3|VARCHAR|未列|
|OSOPINION_TYPE|string|3/3|VARCHAR|类型|
|少数股东损益|double|3/3|DOUBLE|未列|
|少数股东损益同比增长|double|3/3|DOUBLE|未列|
|使用权资产累计摊销|double|3/3|DOUBLE|未列|
|使用权资产累计摊销同比增长|double|3/3|DOUBLE|未列|
|融出资金净减少额|string|3/3|VARCHAR|未列|
|代理买卖证券收到的现金净额|string|3/3|VARCHAR|买方相关|
|融出资金净增加额|string|3/3|VARCHAR|未列|
|代理买卖证券支付的现金净额|string|3/3|VARCHAR|买方相关|
|filename|string|3/3|VARCHAR|未列|

<a id="p58"></a>
## cn_fin_statements/income · 利润表(统一·同花顺)

文件 5；页脚行数合计 71,565（不等于去重样本数）；字节 32,599,846。目录：`cn_fin_statements/income/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2024, 2025, 2026-03, 2026-06, 2026-09

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|5/5|VARCHAR|标的代码|
|report_date|date32[day]|5/5|DATE|报告期|
|notice_date|date32[day]|5/5|DATE|公告日期|
|SECUCODE|string|5/5|VARCHAR|标的代码（带交易所后缀）|
|SECURITY_CODE|string|5/5|VARCHAR|标的代码|
|SECURITY_NAME_ABBR|string|5/5|VARCHAR|标的简称|
|ORG_CODE|string|5/5|VARCHAR|代码|
|ORG_TYPE|string|5/5|VARCHAR|类型|
|REPORT_DATE_1|string|5/5|VARCHAR|日期|
|REPORT_TYPE|string|5/5|VARCHAR|类型|
|REPORT_DATE_NAME|string|5/5|VARCHAR|名称|
|SECURITY_TYPE_CODE|string|5/5|VARCHAR|代码|
|NOTICE_DATE_1|string|5/5|VARCHAR|日期|
|UPDATE_DATE|string|5/5|VARCHAR|更新日期|
|CURRENCY|string|5/5|VARCHAR|计价货币|
|TOTAL_OPERATE_INCOME|double|5/5|DOUBLE|营业总收入|
|TOTAL_OPERATE_INCOME_YOY|double|5/5|DOUBLE|营业总收入（同比）|
|OPERATE_INCOME|double|5/5|DOUBLE|营业收入|
|OPERATE_INCOME_YOY|double|5/5|DOUBLE|营业收入（同比）|
|INTEREST_INCOME|double|5/5|DOUBLE|利息收入|
|INTEREST_INCOME_YOY|double|5/5|DOUBLE|利息收入（同比）|
|EARNED_PREMIUM|double|5/5|DOUBLE|已赚保费|
|EARNED_PREMIUM_YOY|double|5/5|DOUBLE|已赚保费（同比）|
|FEE_COMMISSION_INCOME|double|5/5|DOUBLE|手续费及佣金收入|
|FEE_COMMISSION_INCOME_YOY|double|5/5|DOUBLE|手续费及佣金收入（同比）|
|OTHER_BUSINESS_INCOME|double|5/5|DOUBLE|其他业务收入|
|OTHER_BUSINESS_INCOME_YOY|double|5/5|DOUBLE|其他业务收入（同比）|
|TOI_OTHER|double|5/5|DOUBLE|营业总收入其他项|
|TOI_OTHER_YOY|double|5/5|DOUBLE|营业总收入其他项（同比）|
|TOTAL_OPERATE_COST|double|5/5|DOUBLE|营业总成本|
|TOTAL_OPERATE_COST_YOY|double|5/5|DOUBLE|营业总成本（同比）|
|OPERATE_COST|double|5/5|DOUBLE|营业成本|
|OPERATE_COST_YOY|double|5/5|DOUBLE|营业成本（同比）|
|INTEREST_EXPENSE|double|5/5|DOUBLE|利息支出|
|INTEREST_EXPENSE_YOY|double|5/5|DOUBLE|利息支出（同比）|
|FEE_COMMISSION_EXPENSE|double|5/5|DOUBLE|手续费及佣金支出|
|FEE_COMMISSION_EXPENSE_YOY|double|5/5|DOUBLE|手续费及佣金支出（同比）|
|RESEARCH_EXPENSE|double|5/5|DOUBLE|研发费用|
|RESEARCH_EXPENSE_YOY|double|5/5|DOUBLE|研发费用（同比）|
|SURRENDER_VALUE|double|5/5|DOUBLE|退保金|
|SURRENDER_VALUE_YOY|double|5/5|DOUBLE|退保金（同比）|
|NET_COMPENSATE_EXPENSE|double|5/5|DOUBLE|赔付支出净额|
|NET_COMPENSATE_EXPENSE_YOY|double|5/5|DOUBLE|赔付支出净额（同比）|
|NET_CONTRACT_RESERVE|double|5/5|DOUBLE|提取保险责任准备金净额|
|NET_CONTRACT_RESERVE_YOY|double|5/5|DOUBLE|提取保险责任准备金净额（同比）|
|POLICY_BONUS_EXPENSE|double|5/5|DOUBLE|保单红利支出|
|POLICY_BONUS_EXPENSE_YOY|double|5/5|DOUBLE|保单红利支出（同比）|
|REINSURE_EXPENSE|double|5/5|DOUBLE|分保费用|
|REINSURE_EXPENSE_YOY|double|5/5|DOUBLE|分保费用（同比）|
|OTHER_BUSINESS_COST|double|5/5|DOUBLE|其他业务成本|
|OTHER_BUSINESS_COST_YOY|double|5/5|DOUBLE|其他业务成本（同比）|
|OPERATE_TAX_ADD|double|5/5|DOUBLE|税金及附加|
|OPERATE_TAX_ADD_YOY|double|5/5|DOUBLE|税金及附加（同比）|
|SALE_EXPENSE|double|5/5|DOUBLE|销售费用|
|SALE_EXPENSE_YOY|double|5/5|DOUBLE|销售费用（同比）|
|MANAGE_EXPENSE|double|5/5|DOUBLE|管理费用|
|MANAGE_EXPENSE_YOY|double|5/5|DOUBLE|管理费用（同比）|
|ME_RESEARCH_EXPENSE|double|5/5|DOUBLE|管理费用中的研发费用|
|ME_RESEARCH_EXPENSE_YOY|double|5/5|DOUBLE|管理费用中的研发费用（同比）|
|FINANCE_EXPENSE|double|5/5|DOUBLE|财务费用|
|FINANCE_EXPENSE_YOY|double|5/5|DOUBLE|财务费用（同比）|
|FE_INTEREST_EXPENSE|double|5/5|DOUBLE|财务费用中的利息费用|
|FE_INTEREST_EXPENSE_YOY|double|5/5|DOUBLE|财务费用中的利息费用（同比）|
|FE_INTEREST_INCOME|double|5/5|DOUBLE|财务费用中的利息收入|
|FE_INTEREST_INCOME_YOY|double|5/5|DOUBLE|财务费用中的利息收入（同比）|
|ASSET_IMPAIRMENT_LOSS|double|5/5|DOUBLE|资产减值损失|
|ASSET_IMPAIRMENT_LOSS_YOY|double|5/5|DOUBLE|资产减值损失（同比）|
|CREDIT_IMPAIRMENT_LOSS|double|5/5|DOUBLE|信用减值损失|
|CREDIT_IMPAIRMENT_LOSS_YOY|double|5/5|DOUBLE|信用减值损失（同比）|
|TOC_OTHER|double|5/5|DOUBLE|营业总成本其他项|
|TOC_OTHER_YOY|double|5/5|DOUBLE|营业总成本其他项（同比）|
|FAIRVALUE_CHANGE_INCOME|double|5/5|DOUBLE|公允价值变动收益|
|FAIRVALUE_CHANGE_INCOME_YOY|double|5/5|DOUBLE|公允价值变动收益（同比）|
|INVEST_INCOME|double|5/5|DOUBLE|投资收益|
|INVEST_INCOME_YOY|double|5/5|DOUBLE|投资收益（同比）|
|INVEST_JOINT_INCOME|double|5/5|DOUBLE|对联营合营企业的投资收益|
|INVEST_JOINT_INCOME_YOY|double|5/5|DOUBLE|对联营合营企业的投资收益（同比）|
|NET_EXPOSURE_INCOME|double|5/5|DOUBLE|净敞口套期收益|
|NET_EXPOSURE_INCOME_YOY|double|5/5|DOUBLE|净敞口套期收益（同比）|
|EXCHANGE_INCOME|double|5/5|DOUBLE|汇兑收益|
|EXCHANGE_INCOME_YOY|double|5/5|DOUBLE|汇兑收益（同比）|
|ASSET_DISPOSAL_INCOME|double|5/5|DOUBLE|资产处置收益|
|ASSET_DISPOSAL_INCOME_YOY|double|5/5|DOUBLE|资产处置收益（同比）|
|ASSET_IMPAIRMENT_INCOME|double|5/5|DOUBLE|资产减值损失（按收益列示）|
|ASSET_IMPAIRMENT_INCOME_YOY|double|5/5|DOUBLE|资产减值损失（按收益列示）（同比）|
|CREDIT_IMPAIRMENT_INCOME|double|5/5|DOUBLE|信用减值损失（按收益列示）|
|CREDIT_IMPAIRMENT_INCOME_YOY|double|5/5|DOUBLE|信用减值损失（按收益列示）（同比）|
|OTHER_INCOME|double|5/5|DOUBLE|其他收益|
|OTHER_INCOME_YOY|double|5/5|DOUBLE|其他收益（同比）|
|OPERATE_PROFIT_OTHER|double|5/5|DOUBLE|未列|
|OPERATE_PROFIT_OTHER_YOY|double|5/5|DOUBLE|未列|
|OPERATE_PROFIT_BALANCE|double|5/5|DOUBLE|未列|
|OPERATE_PROFIT_BALANCE_YOY|double|5/5|DOUBLE|未列|
|OPERATE_PROFIT|double|5/5|DOUBLE|营业利润|
|OPERATE_PROFIT_YOY|double|5/5|DOUBLE|营业利润（同比）|
|NONBUSINESS_INCOME|double|5/5|DOUBLE|营业外收入|
|NONBUSINESS_INCOME_YOY|double|5/5|DOUBLE|营业外收入（同比）|
|NONCURRENT_DISPOSAL_INCOME|double|5/5|DOUBLE|未列|
|NONCURRENT_DISPOSAL_INCOME_YOY|double|5/5|DOUBLE|未列|
|NONBUSINESS_EXPENSE|double|5/5|DOUBLE|营业外支出|
|NONBUSINESS_EXPENSE_YOY|double|5/5|DOUBLE|营业外支出（同比）|
|NONCURRENT_DISPOSAL_LOSS|double|5/5|DOUBLE|未列|
|NONCURRENT_DISPOSAL_LOSS_YOY|double|5/5|DOUBLE|未列|
|EFFECT_TP_OTHER|double|5/5|DOUBLE|未列|
|EFFECT_TP_OTHER_YOY|double|5/5|DOUBLE|未列|
|TOTAL_PROFIT_BALANCE|double|5/5|DOUBLE|未列|
|TOTAL_PROFIT_BALANCE_YOY|double|5/5|DOUBLE|未列|
|TOTAL_PROFIT|double|5/5|DOUBLE|利润总额|
|TOTAL_PROFIT_YOY|double|5/5|DOUBLE|利润总额（同比）|
|INCOME_TAX|double|5/5|DOUBLE|所得税费用|
|INCOME_TAX_YOY|double|5/5|DOUBLE|所得税费用（同比）|
|EFFECT_NETPROFIT_OTHER|double|5/5|DOUBLE|未列|
|EFFECT_NETPROFIT_OTHER_YOY|double|5/5|DOUBLE|未列|
|EFFECT_NETPROFIT_BALANCE|double|5/5|DOUBLE|未列|
|EFFECT_NETPROFIT_BALANCE_YOY|double|5/5|DOUBLE|未列|
|UNCONFIRM_INVEST_LOSS|double|5/5|DOUBLE|未列|
|UNCONFIRM_INVEST_LOSS_YOY|double|5/5|DOUBLE|未列|
|NETPROFIT|double|5/5|DOUBLE|净利润|
|NETPROFIT_YOY|double|5/5|DOUBLE|净利润（同比）|
|PRECOMBINE_PROFIT|double|5/5|DOUBLE|被合并方合并前净利润|
|PRECOMBINE_PROFIT_YOY|double|5/5|DOUBLE|被合并方合并前净利润（同比）|
|CONTINUED_NETPROFIT|double|5/5|DOUBLE|持续经营净利润|
|CONTINUED_NETPROFIT_YOY|double|5/5|DOUBLE|持续经营净利润（同比）|
|DISCONTINUED_NETPROFIT|double|5/5|DOUBLE|终止经营净利润|
|DISCONTINUED_NETPROFIT_YOY|double|5/5|DOUBLE|终止经营净利润（同比）|
|PARENT_NETPROFIT|double|5/5|DOUBLE|归母净利润|
|PARENT_NETPROFIT_YOY|double|5/5|DOUBLE|归母净利润（同比）|
|MINORITY_INTEREST|double|5/5|DOUBLE|少数股东损益|
|MINORITY_INTEREST_YOY|double|5/5|DOUBLE|少数股东损益（同比）|
|DEDUCT_PARENT_NETPROFIT|double|5/5|DOUBLE|扣非归母净利润|
|DEDUCT_PARENT_NETPROFIT_YOY|double|5/5|DOUBLE|扣非归母净利润（同比）|
|NETPROFIT_OTHER|double|5/5|DOUBLE|未列|
|NETPROFIT_OTHER_YOY|double|5/5|DOUBLE|未列|
|NETPROFIT_BALANCE|double|5/5|DOUBLE|未列|
|NETPROFIT_BALANCE_YOY|double|5/5|DOUBLE|未列|
|BASIC_EPS|double|5/5|DOUBLE|基本每股收益|
|BASIC_EPS_YOY|double|5/5|DOUBLE|基本每股收益（同比）|
|DILUTED_EPS|double|5/5|DOUBLE|稀释每股收益|
|DILUTED_EPS_YOY|double|5/5|DOUBLE|稀释每股收益（同比）|
|OTHER_COMPRE_INCOME|double|5/5|DOUBLE|其他综合收益|
|OTHER_COMPRE_INCOME_YOY|double|5/5|DOUBLE|其他综合收益（同比）|
|PARENT_OCI|double|5/5|DOUBLE|归属母公司其他综合收益|
|PARENT_OCI_YOY|double|5/5|DOUBLE|归属母公司其他综合收益（同比）|
|MINORITY_OCI|double|5/5|DOUBLE|少数股东其他综合收益|
|MINORITY_OCI_YOY|double|5/5|DOUBLE|少数股东其他综合收益（同比）|
|PARENT_OCI_OTHER|double|5/5|DOUBLE|未列|
|PARENT_OCI_OTHER_YOY|double|5/5|DOUBLE|未列|
|PARENT_OCI_BALANCE|double|5/5|DOUBLE|未列|
|PARENT_OCI_BALANCE_YOY|double|5/5|DOUBLE|未列|
|UNABLE_OCI|double|5/5|DOUBLE|未列|
|UNABLE_OCI_YOY|double|5/5|DOUBLE|未列|
|CREDITRISK_FAIRVALUE_CHANGE|double|5/5|DOUBLE|未列|
|CREDITRISK_FAIRVALUE_CHANGE_YOY|double|5/5|DOUBLE|未列|
|OTHERRIGHT_FAIRVALUE_CHANGE|double|5/5|DOUBLE|未列|
|OTHERRIGHT_FAIRVALUE_CHANGE_YOY|double|5/5|DOUBLE|未列|
|SETUP_PROFIT_CHANGE|double|5/5|DOUBLE|未列|
|SETUP_PROFIT_CHANGE_YOY|double|5/5|DOUBLE|未列|
|RIGHTLAW_UNABLE_OCI|double|5/5|DOUBLE|未列|
|RIGHTLAW_UNABLE_OCI_YOY|double|5/5|DOUBLE|未列|
|UNABLE_OCI_OTHER|double|5/5|DOUBLE|未列|
|UNABLE_OCI_OTHER_YOY|double|5/5|DOUBLE|未列|
|UNABLE_OCI_BALANCE|double|5/5|DOUBLE|未列|
|UNABLE_OCI_BALANCE_YOY|double|5/5|DOUBLE|未列|
|ABLE_OCI|double|5/5|DOUBLE|未列|
|ABLE_OCI_YOY|double|5/5|DOUBLE|未列|
|RIGHTLAW_ABLE_OCI|double|5/5|DOUBLE|未列|
|RIGHTLAW_ABLE_OCI_YOY|double|5/5|DOUBLE|未列|
|AFA_FAIRVALUE_CHANGE|double|5/5|DOUBLE|未列|
|AFA_FAIRVALUE_CHANGE_YOY|double|5/5|DOUBLE|未列|
|HMI_AFA|double|5/5|DOUBLE|未列|
|HMI_AFA_YOY|double|5/5|DOUBLE|未列|
|CASHFLOW_HEDGE_VALID|double|5/5|DOUBLE|未列|
|CASHFLOW_HEDGE_VALID_YOY|double|5/5|DOUBLE|未列|
|CREDITOR_FAIRVALUE_CHANGE|double|5/5|DOUBLE|未列|
|CREDITOR_FAIRVALUE_CHANGE_YOY|double|5/5|DOUBLE|未列|
|CREDITOR_IMPAIRMENT_RESERVE|double|5/5|DOUBLE|未列|
|CREDITOR_IMPAIRMENT_RESERVE_YOY|double|5/5|DOUBLE|未列|
|FINANCE_OCI_AMT|double|5/5|DOUBLE|未列|
|FINANCE_OCI_AMT_YOY|double|5/5|DOUBLE|未列|
|CONVERT_DIFF|double|5/5|DOUBLE|未列|
|CONVERT_DIFF_YOY|double|5/5|DOUBLE|未列|
|ABLE_OCI_OTHER|double|5/5|DOUBLE|未列|
|ABLE_OCI_OTHER_YOY|double|5/5|DOUBLE|未列|
|ABLE_OCI_BALANCE|double|5/5|DOUBLE|未列|
|ABLE_OCI_BALANCE_YOY|double|5/5|DOUBLE|未列|
|OCI_OTHER|double|5/5|DOUBLE|未列|
|OCI_OTHER_YOY|double|5/5|DOUBLE|未列|
|OCI_BALANCE|double|5/5|DOUBLE|未列|
|OCI_BALANCE_YOY|double|5/5|DOUBLE|未列|
|TOTAL_COMPRE_INCOME|double|5/5|DOUBLE|综合收益总额|
|TOTAL_COMPRE_INCOME_YOY|double|5/5|DOUBLE|综合收益总额（同比）|
|PARENT_TCI|double|5/5|DOUBLE|归属母公司综合收益|
|PARENT_TCI_YOY|double|5/5|DOUBLE|归属母公司综合收益（同比）|
|MINORITY_TCI|double|5/5|DOUBLE|少数股东综合收益|
|MINORITY_TCI_YOY|double|5/5|DOUBLE|少数股东综合收益（同比）|
|PRECOMBINE_TCI|double|5/5|DOUBLE|未列|
|PRECOMBINE_TCI_YOY|double|5/5|DOUBLE|未列|
|EFFECT_TCI_BALANCE|double|5/5|DOUBLE|未列|
|EFFECT_TCI_BALANCE_YOY|double|5/5|DOUBLE|未列|
|TCI_OTHER|double|5/5|DOUBLE|未列|
|TCI_OTHER_YOY|double|5/5|DOUBLE|未列|
|TCI_BALANCE|double|5/5|DOUBLE|未列|
|TCI_BALANCE_YOY|double|5/5|DOUBLE|未列|
|ACF_END_INCOME|double|5/5|DOUBLE|未列|
|ACF_END_INCOME_YOY|double|5/5|DOUBLE|未列|
|OPINION_TYPE|string|5/5|VARCHAR|类型|
|INTEREST_NI|double|5/5|DOUBLE|未列|
|INTEREST_NI_YOY|double|5/5|DOUBLE|未列|
|FEE_COMMISSION_NI|double|5/5|DOUBLE|未列|
|FEE_COMMISSION_NI_YOY|double|5/5|DOUBLE|未列|
|OPERATE_INCOME_OTHER|double|5/5|DOUBLE|未列|
|OPERATE_INCOME_OTHER_YOY|double|5/5|DOUBLE|未列|
|OPERATE_INCOME_BALANCE|double|5/5|DOUBLE|未列|
|OPERATE_INCOME_BALANCE_YOY|double|5/5|DOUBLE|未列|
|OPERATE_EXPENSE|double|5/5|DOUBLE|未列|
|OPERATE_EXPENSE_YOY|double|5/5|DOUBLE|未列|
|BUSINESS_MANAGE_EXPENSE|double|5/5|DOUBLE|未列|
|BUSINESS_MANAGE_EXPENSE_YOY|double|5/5|DOUBLE|未列|
|OPERATE_EXPENSE_OTHER|double|5/5|DOUBLE|未列|
|OPERATE_EXPENSE_OTHER_YOY|double|5/5|DOUBLE|未列|
|OPERATE_EXPENSE_BALANCE|double|5/5|DOUBLE|未列|
|OPERATE_EXPENSE_BALANCE_YOY|double|5/5|DOUBLE|未列|
|OSOPINION_TYPE|string|5/5|VARCHAR|类型|
|AGENT_SECURITY_NI|double|5/5|DOUBLE|未列|
|SECURITY_UNDERWRITE_NI|double|5/5|DOUBLE|未列|
|ASSET_MANAGE_NI|double|5/5|DOUBLE|未列|
|FINANCE_ADVISER_NI|double|5/5|DOUBLE|未列|
|RECOMMEND_NI|double|5/5|DOUBLE|未列|
|FUND_MANAGE_NI|double|5/5|DOUBLE|未列|
|FUND_SALE_NI|double|5/5|DOUBLE|未列|
|BROKER_NI|double|5/5|DOUBLE|未列|
|COMMISSION_NI_OTHER|double|5/5|DOUBLE|未列|
|ASSETMANAGE_FEE_NI|double|5/5|DOUBLE|未列|
|BROKER_FEE_NI|double|5/5|DOUBLE|未列|
|INVESTBANK_FEE_NI|double|5/5|DOUBLE|未列|
|AGENT_SECURITY_NI_YOY|double|5/5|DOUBLE|未列|
|SECURITY_UNDERWRITE_NI_YOY|double|5/5|DOUBLE|未列|
|ASSET_MANAGE_NI_YOY|double|5/5|DOUBLE|未列|
|FINANCE_ADVISER_NI_YOY|double|5/5|DOUBLE|未列|
|RECOMMEND_NI_YOY|double|5/5|DOUBLE|未列|
|FUND_MANAGE_NI_YOY|double|5/5|DOUBLE|未列|
|FUND_SALE_NI_YOY|double|5/5|DOUBLE|未列|
|BROKER_NI_YOY|double|5/5|DOUBLE|未列|
|COMMISSION_NI_OTHER_YOY|double|5/5|DOUBLE|未列|
|ASSETMANAGE_FEE_NI_YOY|double|5/5|DOUBLE|未列|
|BROKER_FEE_NI_YOY|double|5/5|DOUBLE|未列|
|INVESTBANK_FEE_NI_YOY|double|5/5|DOUBLE|未列|
|INSURANCE_INCOME|double|5/5|DOUBLE|未列|
|REINSURE_INCOME|double|5/5|DOUBLE|未列|
|REINSURE_PREMIUM|double|5/5|DOUBLE|未列|
|EXTRACT_UNEXPIRE_RESERVE|double|5/5|DOUBLE|未列|
|EARNED_PREMIUM_BALANCE|double|5/5|DOUBLE|未列|
|BANK_INTEREST_NI|double|5/5|DOUBLE|未列|
|BANK_INTEREST_INCOME|double|5/5|DOUBLE|未列|
|BANK_INTEREST_EXPENSE|double|5/5|DOUBLE|未列|
|UNINSURANCE_CNI|double|5/5|DOUBLE|未列|
|UNINSURANCE_CI|double|5/5|DOUBLE|未列|
|UNINSURANCE_CE|double|5/5|DOUBLE|未列|
|FAIRVALUE_CHANGE|double|5/5|DOUBLE|未列|
|COMPENSATE_EXPENSE|double|5/5|DOUBLE|未列|
|AMORTIZE_COMPENSATE_EXPENSE|double|5/5|DOUBLE|未列|
|EXTRACT_INSURANCE_RESERVE|double|5/5|DOUBLE|未列|
|AMORTIZE_INSURANCE_RESERVE|double|5/5|DOUBLE|未列|
|AMORTIZE_REINSURE_EXPENSE|double|5/5|DOUBLE|未列|
|INSURANCE_INCOME_YOY|double|5/5|DOUBLE|未列|
|REINSURE_INCOME_YOY|double|5/5|DOUBLE|未列|
|REINSURE_PREMIUM_YOY|double|5/5|DOUBLE|未列|
|EXTRACT_UNEXPIRE_RESERVE_YOY|double|5/5|DOUBLE|未列|
|EARNED_PREMIUM_BALANCE_YOY|double|5/5|DOUBLE|未列|
|BANK_INTEREST_NI_YOY|double|5/5|DOUBLE|未列|
|BANK_INTEREST_INCOME_YOY|double|5/5|DOUBLE|未列|
|BANK_INTEREST_EXPENSE_YOY|double|5/5|DOUBLE|未列|
|UNINSURANCE_CNI_YOY|double|5/5|DOUBLE|未列|
|UNINSURANCE_CI_YOY|double|5/5|DOUBLE|未列|
|UNINSURANCE_CE_YOY|double|5/5|DOUBLE|未列|
|FAIRVALUE_CHANGE_YOY|double|5/5|DOUBLE|未列|
|COMPENSATE_EXPENSE_YOY|double|5/5|DOUBLE|未列|
|AMORTIZE_COMPENSATE_EXPENSE_YOY|double|5/5|DOUBLE|未列|
|EXTRACT_INSURANCE_RESERVE_YOY|double|5/5|DOUBLE|未列|
|AMORTIZE_INSURANCE_RESERVE_YOY|double|5/5|DOUBLE|未列|
|AMORTIZE_REINSURE_EXPENSE_YOY|double|5/5|DOUBLE|未列|

<a id="p59"></a>
## cn_fin_statements/income_delisted · 利润表(退市公司·统一)

文件 3；页脚行数合计 707（不等于去重样本数）；字节 467,334。目录：`cn_fin_statements/income_delisted/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2024, 2025-03, 2025-06

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|3/3|VARCHAR|标的代码|
|symbol6|string|3/3|VARCHAR|未列|
|报告期|date32[day]|3/3|DATE|未列|
|报表核心指标|string|3/3|VARCHAR|未列|
|净利润|double|3/3|DOUBLE|未列|
|归属于母公司所有者的净利润|double|3/3|DOUBLE|未列|
|报表全部指标|string|3/3|VARCHAR|未列|
|利息净收入|string|3/3|VARCHAR|未列|
|利息收入|double|3/3|DOUBLE|未列|
|利息支出|double|3/3|DOUBLE|未列|
|手续费及佣金净收入|string|3/3|VARCHAR|未列|
|手续费及佣金收入|double|3/3|DOUBLE|未列|
|手续费及佣金支出|double|3/3|DOUBLE|未列|
|投资收益|double|3/3|DOUBLE|未列|
|汇兑收益|double|3/3|DOUBLE|未列|
|其他业务收入|double|3/3|DOUBLE|未列|
|业务及管理费|double|3/3|DOUBLE|未列|
|资产减值损失|double|3/3|DOUBLE|未列|
|信用减值损失|double|3/3|DOUBLE|未列|
|少数股东损益|double|3/3|DOUBLE|未列|
|六、每股收益|string|3/3|VARCHAR|未列|
|归属于母公司股东的综合收益总额|double|3/3|DOUBLE|未列|
|归属于少数股东的综合收益总额|double|3/3|DOUBLE|未列|
|销售费用|double|3/3|DOUBLE|未列|
|管理费用|double|3/3|DOUBLE|未列|
|研发费用|double|3/3|DOUBLE|未列|
|财务费用|double|3/3|DOUBLE|未列|
|资产处置收益|double|3/3|DOUBLE|未列|
|持续经营净利润|double|3/3|DOUBLE|未列|
|扣除非经常性损益后的净利润|double|3/3|DOUBLE|未列|
|序号|string|3/3|VARCHAR|未列|
|证券代码|string|3/3|VARCHAR|未列|
|代码|double|3/3|DOUBLE|未列|
|名称|string|3/3|VARCHAR|未列|
|组织代码|string|3/3|VARCHAR|未列|
|组织类型|string|3/3|VARCHAR|未列|
|报告日期|date32[day]|3/3|DATE|未列|
|报告类型|string|3/3|VARCHAR|未列|
|报告日期名称|string|3/3|VARCHAR|未列|
|证券类型代码|string|3/3|VARCHAR|未列|
|通知日期|string|3/3|VARCHAR|未列|
|更新日期|string|3/3|VARCHAR|未列|
|货币|string|3/3|VARCHAR|未列|
|营业总收入|double|3/3|DOUBLE|未列|
|营业总收入同比增长|double|3/3|DOUBLE|未列|
|营业收入|double|3/3|DOUBLE|未列|
|营业收入同比增长|double|3/3|DOUBLE|未列|
|利息收入同比增长|double|3/3|DOUBLE|未列|
|已赚保费|double|3/3|DOUBLE|未列|
|已赚保费同比增长|double|3/3|DOUBLE|未列|
|手续费及佣金收入同比增长|double|3/3|DOUBLE|未列|
|其他业务收入同比增长|double|3/3|DOUBLE|未列|
|营业总收入其他项目|double|3/3|DOUBLE|未列|
|营业总收入其他项目同比增长|double|3/3|DOUBLE|未列|
|营业总成本|double|3/3|DOUBLE|未列|
|营业总成本同比增长|double|3/3|DOUBLE|未列|
|营业成本|double|3/3|DOUBLE|未列|
|营业成本同比增长|double|3/3|DOUBLE|未列|
|利息支出同比增长|double|3/3|DOUBLE|未列|
|手续费及佣金支出同比增长|double|3/3|DOUBLE|未列|
|研发费用同比增长|double|3/3|DOUBLE|未列|
|退保金|double|3/3|DOUBLE|未列|
|退保金同比增长|double|3/3|DOUBLE|未列|
|赔付支出净额|double|3/3|DOUBLE|未列|
|赔付支出净额同比增长|double|3/3|DOUBLE|未列|
|提取保险合同准备金净额|double|3/3|DOUBLE|未列|
|提取保险合同准备金净额同比增长|double|3/3|DOUBLE|未列|
|保单红利支出|double|3/3|DOUBLE|未列|
|保单红利支出同比增长|double|3/3|DOUBLE|未列|
|分保费用|double|3/3|DOUBLE|未列|
|分保费用同比增长|double|3/3|DOUBLE|未列|
|其他业务成本|double|3/3|DOUBLE|未列|
|其他业务成本同比增长|double|3/3|DOUBLE|未列|
|税金及附加|double|3/3|DOUBLE|未列|
|税金及附加同比增长|double|3/3|DOUBLE|未列|
|销售费用同比增长|double|3/3|DOUBLE|未列|
|管理费用同比增长|double|3/3|DOUBLE|未列|
|ME_RESEARCH_EXPENSE|string|3/3|VARCHAR|管理费用中的研发费用|
|ME_RESEARCH_EXPENSE_YOY|string|3/3|VARCHAR|管理费用中的研发费用（同比）|
|财务费用同比增长|double|3/3|DOUBLE|未列|
|财务费用其中:利息费用|double|3/3|DOUBLE|未列|
|财务费用其中:利息费用同比增长|double|3/3|DOUBLE|未列|
|财务费用其中:利息收入|double|3/3|DOUBLE|未列|
|财务费用其中:利息收入同比增长|double|3/3|DOUBLE|未列|
|资产减值损失同比增长|double|3/3|DOUBLE|未列|
|信用减值损失同比增长|double|3/3|DOUBLE|未列|
|营业总成本其他项目|double|3/3|DOUBLE|未列|
|营业总成本其他项目同比增长|double|3/3|DOUBLE|未列|
|其他经营收益|double|3/3|DOUBLE|未列|
|其他经营收益同比增长|double|3/3|DOUBLE|未列|
|投资收益同比增长|double|3/3|DOUBLE|未列|
|其中:对联营企业和合营企业的投资收益|double|3/3|DOUBLE|未列|
|其中:对联营企业和合营企业的投资收益同比增长|double|3/3|DOUBLE|未列|
|净敞口套期收益|double|3/3|DOUBLE|未列|
|净敞口套期收益同比增长|string|3/3|VARCHAR|未列|
|汇兑收益同比增长|double|3/3|DOUBLE|未列|
|资产处置收益同比增长|double|3/3|DOUBLE|未列|
|资产减值损失(新)|double|3/3|DOUBLE|未列|
|资产减值损失(新)同比增长|double|3/3|DOUBLE|未列|
|信用减值损失(新)|double|3/3|DOUBLE|未列|
|信用减值损失(新)同比增长|double|3/3|DOUBLE|未列|
|其他收益|double|3/3|DOUBLE|未列|
|其他收益同比增长|double|3/3|DOUBLE|未列|
|营业利润其他项目|double|3/3|DOUBLE|未列|
|营业利润其他项目同比增长|double|3/3|DOUBLE|未列|
|营业利润平衡项目|double|3/3|DOUBLE|未列|
|营业利润平衡项目同比增长|double|3/3|DOUBLE|未列|
|营业利润|double|3/3|DOUBLE|未列|
|营业利润同比增长|double|3/3|DOUBLE|未列|
|加:营业外收入|double|3/3|DOUBLE|未列|
|加:营业外收入同比增长|double|3/3|DOUBLE|未列|
|其中:非流动资产处置利得|double|3/3|DOUBLE|未列|
|其中:非流动资产处置利得同比增长|double|3/3|DOUBLE|未列|
|减:营业外支出|double|3/3|DOUBLE|未列|
|减:营业外支出同比增长|double|3/3|DOUBLE|未列|
|其中:非流动资产处置净损失|double|3/3|DOUBLE|未列|
|其中:非流动资产处置净损失同比增长|double|3/3|DOUBLE|未列|
|加:影响利润总额的其他项目|double|3/3|DOUBLE|未列|
|加:影响利润总额的其他项目同比增长|double|3/3|DOUBLE|未列|
|利润总额平衡项目|double|3/3|DOUBLE|未列|
|利润总额平衡项目同比增长|double|3/3|DOUBLE|未列|
|利润总额|double|3/3|DOUBLE|未列|
|利润总额同比增长|double|3/3|DOUBLE|未列|
|减:所得税|double|3/3|DOUBLE|未列|
|减:所得税同比增长|double|3/3|DOUBLE|未列|
|加:影响净利润的其他项目|double|3/3|DOUBLE|未列|
|加:影响净利润的其他项目同比增长|double|3/3|DOUBLE|未列|
|EFFECT_NETPROFIT_BALANCE|double|3/3|DOUBLE|未列|
|EFFECT_NETPROFIT_BALANCE_YOY|double|3/3|DOUBLE|未列|
|未确认投资损失|double|3/3|DOUBLE|未列|
|未确认投资损失同比增长|double|3/3|DOUBLE|未列|
|补充资料|double|3/3|DOUBLE|未列|
|补充资料同比增长|double|3/3|DOUBLE|未列|
|其中:被合并方在合并前实现利润|double|3/3|DOUBLE|未列|
|其中:被合并方在合并前实现利润同比增长|double|3/3|DOUBLE|未列|
|(一)按经营持续性分类|double|3/3|DOUBLE|未列|
|(一)按经营持续性分类同比增长|double|3/3|DOUBLE|未列|
|终止经营净利润|double|3/3|DOUBLE|未列|
|终止经营净利润同比增长|double|3/3|DOUBLE|未列|
|(二)按所有权归属分类|double|3/3|DOUBLE|未列|
|(二)按所有权归属分类同比增长|double|3/3|DOUBLE|未列|
|少数股东损益同比增长|double|3/3|DOUBLE|未列|
|扣除非经常性损益后的净利润同比增长|double|3/3|DOUBLE|未列|
|净利润其他项目|double|3/3|DOUBLE|未列|
|净利润其他项目同比增长|double|3/3|DOUBLE|未列|
|净利润差额(合计平衡项目)|double|3/3|DOUBLE|未列|
|净利润差额(合计平衡项目)同比增长|double|3/3|DOUBLE|未列|
|基本每股收益(元)|double|3/3|DOUBLE|未列|
|每股收益同比增长|double|3/3|DOUBLE|未列|
|稀释每股收益(元)|double|3/3|DOUBLE|未列|
|稀释每股收益同比增长|double|3/3|DOUBLE|未列|
|每股收益|double|3/3|DOUBLE|未列|
|其他综合收益同比增长|double|3/3|DOUBLE|未列|
|归属于母公司股东的其他综合收益|double|3/3|DOUBLE|未列|
|归属于母公司股东的其他综合收益同比增长|double|3/3|DOUBLE|未列|
|归属于少数股东的其他综合收益|double|3/3|DOUBLE|未列|
|归属于少数股东的其他综合收益同比增长|double|3/3|DOUBLE|未列|
|PARENT_OCI_OTHER|double|3/3|DOUBLE|未列|
|PARENT_OCI_OTHER_YOY|double|3/3|DOUBLE|未列|
|PARENT_OCI_BALANCE|double|3/3|DOUBLE|未列|
|PARENT_OCI_BALANCE_YOY|string|3/3|VARCHAR|未列|
|UNABLE_OCI|double|3/3|DOUBLE|未列|
|UNABLE_OCI_YOY|double|3/3|DOUBLE|未列|
|CREDITRISK_FAIRVALUE_CHANGE|double|3/3|DOUBLE|未列|
|CREDITRISK_FAIRVALUE_CHANGE_YOY|double|3/3|DOUBLE|未列|
|OTHERRIGHT_FAIRVALUE_CHANGE|double|3/3|DOUBLE|未列|
|OTHERRIGHT_FAIRVALUE_CHANGE_YOY|double|3/3|DOUBLE|未列|
|SETUP_PROFIT_CHANGE|double|3/3|DOUBLE|未列|
|SETUP_PROFIT_CHANGE_YOY|double|3/3|DOUBLE|未列|
|RIGHTLAW_UNABLE_OCI|double|3/3|DOUBLE|未列|
|RIGHTLAW_UNABLE_OCI_YOY|double|3/3|DOUBLE|未列|
|UNABLE_OCI_OTHER|double|3/3|DOUBLE|未列|
|UNABLE_OCI_OTHER_YOY|double|3/3|DOUBLE|未列|
|UNABLE_OCI_BALANCE|double|3/3|DOUBLE|未列|
|UNABLE_OCI_BALANCE_YOY|string|3/3|VARCHAR|未列|
|其他综合收益|double|3/3|DOUBLE|未列|
|其他综合收益同比增长.1|double|3/3|DOUBLE|未列|
|RIGHTLAW_ABLE_OCI|double|3/3|DOUBLE|未列|
|RIGHTLAW_ABLE_OCI_YOY|double|3/3|DOUBLE|未列|
|AFA_FAIRVALUE_CHANGE|double|3/3|DOUBLE|未列|
|AFA_FAIRVALUE_CHANGE_YOY|double|3/3|DOUBLE|未列|
|HMI_AFA|double|3/3|DOUBLE|未列|
|HMI_AFA_YOY|string|3/3|VARCHAR|未列|
|CASHFLOW_HEDGE_VALID|double|3/3|DOUBLE|未列|
|CASHFLOW_HEDGE_VALID_YOY|double|3/3|DOUBLE|未列|
|CREDITOR_FAIRVALUE_CHANGE|double|3/3|DOUBLE|未列|
|CREDITOR_FAIRVALUE_CHANGE_YOY|double|3/3|DOUBLE|未列|
|CREDITOR_IMPAIRMENT_RESERVE|double|3/3|DOUBLE|未列|
|CREDITOR_IMPAIRMENT_RESERVE_YOY|double|3/3|DOUBLE|未列|
|FINANCE_OCI_AMT|double|3/3|DOUBLE|未列|
|FINANCE_OCI_AMT_YOY|double|3/3|DOUBLE|未列|
|外币报表折算差额|double|3/3|DOUBLE|未列|
|外币报表折算差额同比增长|double|3/3|DOUBLE|未列|
|ABLE_OCI_OTHER|double|3/3|DOUBLE|未列|
|ABLE_OCI_OTHER_YOY|double|3/3|DOUBLE|未列|
|ABLE_OCI_BALANCE|double|3/3|DOUBLE|未列|
|ABLE_OCI_BALANCE_YOY|double|3/3|DOUBLE|未列|
|OCI_OTHER|double|3/3|DOUBLE|未列|
|OCI_OTHER_YOY|double|3/3|DOUBLE|未列|
|OCI_BALANCE|double|3/3|DOUBLE|未列|
|OCI_BALANCE_YOY|double|3/3|DOUBLE|未列|
|综合收益总额|double|3/3|DOUBLE|未列|
|综合收益总额同比增长|double|3/3|DOUBLE|未列|
|归属于母公司股东的综合收益总额同比增长|double|3/3|DOUBLE|未列|
|归属于少数股东的综合收益总额同比增长|double|3/3|DOUBLE|未列|
|PRECOMBINE_TCI|double|3/3|DOUBLE|未列|
|PRECOMBINE_TCI_YOY|string|3/3|VARCHAR|未列|
|EFFECT_TCI_BALANCE|double|3/3|DOUBLE|未列|
|EFFECT_TCI_BALANCE_YOY|string|3/3|VARCHAR|未列|
|TCI_OTHER|double|3/3|DOUBLE|未列|
|TCI_OTHER_YOY|string|3/3|VARCHAR|未列|
|TCI_BALANCE|double|3/3|DOUBLE|未列|
|TCI_BALANCE_YOY|string|3/3|VARCHAR|未列|
|ACF_END_INCOME|double|3/3|DOUBLE|未列|
|ACF_END_INCOME_YOY|string|3/3|VARCHAR|未列|
|审计意见|string|3/3|VARCHAR|未列|
|其中：经纪业务手续费净收入|string|3/3|VARCHAR|未列|
|投资银行业务手续费净收入|string|3/3|VARCHAR|未列|
|资产管理业务手续费净收入|string|3/3|VARCHAR|未列|
|保险业务收入|double|3/3|DOUBLE|未列|
|赔付支出|double|3/3|DOUBLE|未列|
|保险业务收入-分保费收入|double|3/3|DOUBLE|未列|
|分出保费|double|3/3|DOUBLE|未列|
|提取的未到期的责任准备金|double|3/3|DOUBLE|未列|
|其中:已赚保费平衡项目|double|3/3|DOUBLE|未列|
|银行业务利息净收入|double|3/3|DOUBLE|未列|
|银行业务利息收入|double|3/3|DOUBLE|未列|
|银行业务利息支出|string|3/3|VARCHAR|未列|
|非保险业务手续费及佣金净收入|double|3/3|DOUBLE|未列|
|其中:非保险业务手续费及佣金收入|double|3/3|DOUBLE|未列|
|其中:非保险业务手续费及佣金支出|string|3/3|VARCHAR|未列|
|加:投资收益|string|3/3|VARCHAR|未列|
|其中:对联营企业和合营企业的投资收益/（损失）|double|3/3|DOUBLE|未列|
|公允价值变动损益|double|3/3|DOUBLE|未列|
|汇兑损失|double|3/3|DOUBLE|未列|
|营业收入其他项目|double|3/3|DOUBLE|未列|
|营业收入平衡项目|double|3/3|DOUBLE|未列|
|营业支出|double|3/3|DOUBLE|未列|
|减:摊回赔付支出|double|3/3|DOUBLE|未列|
|提取的保险责任准备金|double|3/3|DOUBLE|未列|
|减:摊回保险责任准备金|double|3/3|DOUBLE|未列|
|减:摊回分保费用|double|3/3|DOUBLE|未列|
|营业支出其他项目|double|3/3|DOUBLE|未列|
|营业支出平衡项目|double|3/3|DOUBLE|未列|
|影响净利润的其他项目|double|3/3|DOUBLE|未列|
|影响净利润的平衡项目|double|3/3|DOUBLE|未列|
|净利润平衡项目|double|3/3|DOUBLE|未列|
|基本每股收益|string|3/3|VARCHAR|未列|
|基本每股收益.1|string|3/3|VARCHAR|未列|
|其中:归属于母公司股东的其他综合收益|double|3/3|DOUBLE|未列|
|其中:归属于少数股东的其他综合收益|double|3/3|DOUBLE|未列|
|ABLE_OCI|double|3/3|DOUBLE|未列|
|其中:可供出售金融资产公允价值变动损益|double|3/3|DOUBLE|未列|
|保险业务收入同比增长|double|3/3|DOUBLE|未列|
|保险业务收入-分保费收入同比增长|string|3/3|VARCHAR|未列|
|分出保费同比增长|string|3/3|VARCHAR|未列|
|提取的未到期的责任准备金同比增长|string|3/3|VARCHAR|未列|
|其中:已赚保费平衡项目同比增长|double|3/3|DOUBLE|未列|
|银行业务利息净收入同比增长|double|3/3|DOUBLE|未列|
|银行业务利息收入同比增长|string|3/3|VARCHAR|未列|
|银行业务利息支出同比增长|string|3/3|VARCHAR|未列|
|非保险业务手续费及佣金净收入同比增长|double|3/3|DOUBLE|未列|
|其中:非保险业务手续费及佣金收入同比增长|double|3/3|DOUBLE|未列|
|其中:非保险业务手续费及佣金支出同比增长|string|3/3|VARCHAR|未列|
|加:投资收益同比增长|string|3/3|VARCHAR|未列|
|其中:对联营企业和合营企业的投资收益/（损失）同比增长|double|3/3|DOUBLE|未列|
|公允价值变动损益同比增长|double|3/3|DOUBLE|未列|
|汇兑损失同比增长|double|3/3|DOUBLE|未列|
|营业收入其他项目同比增长|string|3/3|VARCHAR|未列|
|营业收入平衡项目同比增长|string|3/3|VARCHAR|未列|
|营业支出同比增长|string|3/3|VARCHAR|未列|
|赔付支出同比增长|double|3/3|DOUBLE|未列|
|减:摊回赔付支出同比增长|double|3/3|DOUBLE|未列|
|提取的保险责任准备金同比增长|double|3/3|DOUBLE|未列|
|减:摊回保险责任准备金同比增长|double|3/3|DOUBLE|未列|
|业务及管理费同比增长|double|3/3|DOUBLE|未列|
|减:摊回分保费用同比增长|double|3/3|DOUBLE|未列|
|营业支出其他项目同比增长|double|3/3|DOUBLE|未列|
|营业支出平衡项目同比增长|string|3/3|VARCHAR|未列|
|影响净利润的其他项目同比增长|double|3/3|DOUBLE|未列|
|影响净利润的平衡项目同比增长|double|3/3|DOUBLE|未列|
|净利润平衡项目同比增长|string|3/3|VARCHAR|未列|
|ABLE_OCI_YOY|string|3/3|VARCHAR|未列|
|其中:可供出售金融资产公允价值变动损益同比增长|string|3/3|VARCHAR|未列|
|filename|string|3/3|VARCHAR|未列|

<a id="p60"></a>
## cn_fin_statements/income_rev · 利润表(单季/调整·统一)

文件 5；页脚行数合计 71,565（不等于去重样本数）；字节 33,059,693。目录：`cn_fin_statements/income_rev/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2024, 2025, 2026-03, 2026-06, 2026-09

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|5/5|VARCHAR|标的代码|
|report_date|date32[day]|5/5|DATE|报告期|
|notice_date|date32[day]|5/5|DATE|公告日期|
|SECUCODE|string|5/5|VARCHAR|标的代码（带交易所后缀）|
|SECURITY_CODE|string|5/5|VARCHAR|标的代码|
|SECURITY_NAME_ABBR|string|5/5|VARCHAR|标的简称|
|ORG_CODE|string|5/5|VARCHAR|代码|
|ORG_TYPE|string|5/5|VARCHAR|类型|
|REPORT_DATE_1|string|5/5|VARCHAR|日期|
|REPORT_TYPE|string|5/5|VARCHAR|类型|
|REPORT_DATE_NAME|string|5/5|VARCHAR|名称|
|SECURITY_TYPE_CODE|string|5/5|VARCHAR|代码|
|NOTICE_DATE_1|string|5/5|VARCHAR|日期|
|UPDATE_DATE|string|5/5|VARCHAR|更新日期|
|CURRENCY|string|5/5|VARCHAR|计价货币|
|TOTAL_OPERATE_INCOME|double|5/5|DOUBLE|营业总收入|
|TOTAL_OPERATE_INCOME_YOY|double|5/5|DOUBLE|营业总收入（同比）|
|OPERATE_INCOME|double|5/5|DOUBLE|营业收入|
|OPERATE_INCOME_YOY|double|5/5|DOUBLE|营业收入（同比）|
|INTEREST_INCOME|double|5/5|DOUBLE|利息收入|
|INTEREST_INCOME_YOY|double|5/5|DOUBLE|利息收入（同比）|
|EARNED_PREMIUM|double|5/5|DOUBLE|已赚保费|
|EARNED_PREMIUM_YOY|double|5/5|DOUBLE|已赚保费（同比）|
|FEE_COMMISSION_INCOME|double|5/5|DOUBLE|手续费及佣金收入|
|FEE_COMMISSION_INCOME_YOY|double|5/5|DOUBLE|手续费及佣金收入（同比）|
|OTHER_BUSINESS_INCOME|double|5/5|DOUBLE|其他业务收入|
|OTHER_BUSINESS_INCOME_YOY|double|5/5|DOUBLE|其他业务收入（同比）|
|TOI_OTHER|double|5/5|DOUBLE|营业总收入其他项|
|TOI_OTHER_YOY|double|5/5|DOUBLE|营业总收入其他项（同比）|
|TOTAL_OPERATE_COST|double|5/5|DOUBLE|营业总成本|
|TOTAL_OPERATE_COST_YOY|double|5/5|DOUBLE|营业总成本（同比）|
|OPERATE_COST|double|5/5|DOUBLE|营业成本|
|OPERATE_COST_YOY|double|5/5|DOUBLE|营业成本（同比）|
|INTEREST_EXPENSE|double|5/5|DOUBLE|利息支出|
|INTEREST_EXPENSE_YOY|double|5/5|DOUBLE|利息支出（同比）|
|FEE_COMMISSION_EXPENSE|double|5/5|DOUBLE|手续费及佣金支出|
|FEE_COMMISSION_EXPENSE_YOY|double|5/5|DOUBLE|手续费及佣金支出（同比）|
|RESEARCH_EXPENSE|double|5/5|DOUBLE|研发费用|
|RESEARCH_EXPENSE_YOY|double|5/5|DOUBLE|研发费用（同比）|
|SURRENDER_VALUE|double|5/5|DOUBLE|退保金|
|SURRENDER_VALUE_YOY|double|5/5|DOUBLE|退保金（同比）|
|NET_COMPENSATE_EXPENSE|double|5/5|DOUBLE|赔付支出净额|
|NET_COMPENSATE_EXPENSE_YOY|double|5/5|DOUBLE|赔付支出净额（同比）|
|NET_CONTRACT_RESERVE|double|5/5|DOUBLE|提取保险责任准备金净额|
|NET_CONTRACT_RESERVE_YOY|double|5/5|DOUBLE|提取保险责任准备金净额（同比）|
|POLICY_BONUS_EXPENSE|double|5/5|DOUBLE|保单红利支出|
|POLICY_BONUS_EXPENSE_YOY|double|5/5|DOUBLE|保单红利支出（同比）|
|REINSURE_EXPENSE|double|5/5|DOUBLE|分保费用|
|REINSURE_EXPENSE_YOY|double|5/5|DOUBLE|分保费用（同比）|
|OTHER_BUSINESS_COST|double|5/5|DOUBLE|其他业务成本|
|OTHER_BUSINESS_COST_YOY|double|5/5|DOUBLE|其他业务成本（同比）|
|OPERATE_TAX_ADD|double|5/5|DOUBLE|税金及附加|
|OPERATE_TAX_ADD_YOY|double|5/5|DOUBLE|税金及附加（同比）|
|SALE_EXPENSE|double|5/5|DOUBLE|销售费用|
|SALE_EXPENSE_YOY|double|5/5|DOUBLE|销售费用（同比）|
|MANAGE_EXPENSE|double|5/5|DOUBLE|管理费用|
|MANAGE_EXPENSE_YOY|double|5/5|DOUBLE|管理费用（同比）|
|ME_RESEARCH_EXPENSE|double|5/5|DOUBLE|管理费用中的研发费用|
|ME_RESEARCH_EXPENSE_YOY|double|5/5|DOUBLE|管理费用中的研发费用（同比）|
|FINANCE_EXPENSE|double|5/5|DOUBLE|财务费用|
|FINANCE_EXPENSE_YOY|double|5/5|DOUBLE|财务费用（同比）|
|FE_INTEREST_EXPENSE|double|5/5|DOUBLE|财务费用中的利息费用|
|FE_INTEREST_EXPENSE_YOY|double|5/5|DOUBLE|财务费用中的利息费用（同比）|
|FE_INTEREST_INCOME|double|5/5|DOUBLE|财务费用中的利息收入|
|FE_INTEREST_INCOME_YOY|double|5/5|DOUBLE|财务费用中的利息收入（同比）|
|ASSET_IMPAIRMENT_LOSS|double|5/5|DOUBLE|资产减值损失|
|ASSET_IMPAIRMENT_LOSS_YOY|double|5/5|DOUBLE|资产减值损失（同比）|
|CREDIT_IMPAIRMENT_LOSS|double|5/5|DOUBLE|信用减值损失|
|CREDIT_IMPAIRMENT_LOSS_YOY|double|5/5|DOUBLE|信用减值损失（同比）|
|TOC_OTHER|double|5/5|DOUBLE|营业总成本其他项|
|TOC_OTHER_YOY|double|5/5|DOUBLE|营业总成本其他项（同比）|
|FAIRVALUE_CHANGE_INCOME|double|5/5|DOUBLE|公允价值变动收益|
|FAIRVALUE_CHANGE_INCOME_YOY|double|5/5|DOUBLE|公允价值变动收益（同比）|
|INVEST_INCOME|double|5/5|DOUBLE|投资收益|
|INVEST_INCOME_YOY|double|5/5|DOUBLE|投资收益（同比）|
|INVEST_JOINT_INCOME|double|5/5|DOUBLE|对联营合营企业的投资收益|
|INVEST_JOINT_INCOME_YOY|double|5/5|DOUBLE|对联营合营企业的投资收益（同比）|
|NET_EXPOSURE_INCOME|double|5/5|DOUBLE|净敞口套期收益|
|NET_EXPOSURE_INCOME_YOY|double|5/5|DOUBLE|净敞口套期收益（同比）|
|EXCHANGE_INCOME|double|5/5|DOUBLE|汇兑收益|
|EXCHANGE_INCOME_YOY|double|5/5|DOUBLE|汇兑收益（同比）|
|ASSET_DISPOSAL_INCOME|double|5/5|DOUBLE|资产处置收益|
|ASSET_DISPOSAL_INCOME_YOY|double|5/5|DOUBLE|资产处置收益（同比）|
|ASSET_IMPAIRMENT_INCOME|double|5/5|DOUBLE|资产减值损失（按收益列示）|
|ASSET_IMPAIRMENT_INCOME_YOY|double|5/5|DOUBLE|资产减值损失（按收益列示）（同比）|
|CREDIT_IMPAIRMENT_INCOME|double|5/5|DOUBLE|信用减值损失（按收益列示）|
|CREDIT_IMPAIRMENT_INCOME_YOY|double|5/5|DOUBLE|信用减值损失（按收益列示）（同比）|
|OTHER_INCOME|double|5/5|DOUBLE|其他收益|
|OTHER_INCOME_YOY|double|5/5|DOUBLE|其他收益（同比）|
|OPERATE_PROFIT_OTHER|double|5/5|DOUBLE|未列|
|OPERATE_PROFIT_OTHER_YOY|double|5/5|DOUBLE|未列|
|OPERATE_PROFIT_BALANCE|double|5/5|DOUBLE|未列|
|OPERATE_PROFIT_BALANCE_YOY|double|5/5|DOUBLE|未列|
|OPERATE_PROFIT|double|5/5|DOUBLE|营业利润|
|OPERATE_PROFIT_YOY|double|5/5|DOUBLE|营业利润（同比）|
|NONBUSINESS_INCOME|double|5/5|DOUBLE|营业外收入|
|NONBUSINESS_INCOME_YOY|double|5/5|DOUBLE|营业外收入（同比）|
|NONCURRENT_DISPOSAL_INCOME|double|5/5|DOUBLE|未列|
|NONCURRENT_DISPOSAL_INCOME_YOY|double|5/5|DOUBLE|未列|
|NONBUSINESS_EXPENSE|double|5/5|DOUBLE|营业外支出|
|NONBUSINESS_EXPENSE_YOY|double|5/5|DOUBLE|营业外支出（同比）|
|NONCURRENT_DISPOSAL_LOSS|double|5/5|DOUBLE|未列|
|NONCURRENT_DISPOSAL_LOSS_YOY|double|5/5|DOUBLE|未列|
|EFFECT_TP_OTHER|double|5/5|DOUBLE|未列|
|EFFECT_TP_OTHER_YOY|double|5/5|DOUBLE|未列|
|TOTAL_PROFIT_BALANCE|double|5/5|DOUBLE|未列|
|TOTAL_PROFIT_BALANCE_YOY|double|5/5|DOUBLE|未列|
|TOTAL_PROFIT|double|5/5|DOUBLE|利润总额|
|TOTAL_PROFIT_YOY|double|5/5|DOUBLE|利润总额（同比）|
|INCOME_TAX|double|5/5|DOUBLE|所得税费用|
|INCOME_TAX_YOY|double|5/5|DOUBLE|所得税费用（同比）|
|EFFECT_NETPROFIT_OTHER|double|5/5|DOUBLE|未列|
|EFFECT_NETPROFIT_OTHER_YOY|double|5/5|DOUBLE|未列|
|EFFECT_NETPROFIT_BALANCE|double|5/5|DOUBLE|未列|
|EFFECT_NETPROFIT_BALANCE_YOY|double|5/5|DOUBLE|未列|
|UNCONFIRM_INVEST_LOSS|double|5/5|DOUBLE|未列|
|UNCONFIRM_INVEST_LOSS_YOY|double|5/5|DOUBLE|未列|
|NETPROFIT|double|5/5|DOUBLE|净利润|
|NETPROFIT_YOY|double|5/5|DOUBLE|净利润（同比）|
|PRECOMBINE_PROFIT|double|5/5|DOUBLE|被合并方合并前净利润|
|PRECOMBINE_PROFIT_YOY|double|5/5|DOUBLE|被合并方合并前净利润（同比）|
|CONTINUED_NETPROFIT|double|5/5|DOUBLE|持续经营净利润|
|CONTINUED_NETPROFIT_YOY|double|5/5|DOUBLE|持续经营净利润（同比）|
|DISCONTINUED_NETPROFIT|double|5/5|DOUBLE|终止经营净利润|
|DISCONTINUED_NETPROFIT_YOY|double|5/5|DOUBLE|终止经营净利润（同比）|
|PARENT_NETPROFIT|double|5/5|DOUBLE|归母净利润|
|PARENT_NETPROFIT_YOY|double|5/5|DOUBLE|归母净利润（同比）|
|MINORITY_INTEREST|double|5/5|DOUBLE|少数股东损益|
|MINORITY_INTEREST_YOY|double|5/5|DOUBLE|少数股东损益（同比）|
|DEDUCT_PARENT_NETPROFIT|double|5/5|DOUBLE|扣非归母净利润|
|DEDUCT_PARENT_NETPROFIT_YOY|double|5/5|DOUBLE|扣非归母净利润（同比）|
|NETPROFIT_OTHER|double|5/5|DOUBLE|未列|
|NETPROFIT_OTHER_YOY|double|5/5|DOUBLE|未列|
|NETPROFIT_BALANCE|double|5/5|DOUBLE|未列|
|NETPROFIT_BALANCE_YOY|double|5/5|DOUBLE|未列|
|BASIC_EPS|double|5/5|DOUBLE|基本每股收益|
|BASIC_EPS_YOY|double|5/5|DOUBLE|基本每股收益（同比）|
|DILUTED_EPS|double|5/5|DOUBLE|稀释每股收益|
|DILUTED_EPS_YOY|double|5/5|DOUBLE|稀释每股收益（同比）|
|OTHER_COMPRE_INCOME|double|5/5|DOUBLE|其他综合收益|
|OTHER_COMPRE_INCOME_YOY|double|5/5|DOUBLE|其他综合收益（同比）|
|PARENT_OCI|double|5/5|DOUBLE|归属母公司其他综合收益|
|PARENT_OCI_YOY|double|5/5|DOUBLE|归属母公司其他综合收益（同比）|
|MINORITY_OCI|double|5/5|DOUBLE|少数股东其他综合收益|
|MINORITY_OCI_YOY|double|5/5|DOUBLE|少数股东其他综合收益（同比）|
|PARENT_OCI_OTHER|double|5/5|DOUBLE|未列|
|PARENT_OCI_OTHER_YOY|double|5/5|DOUBLE|未列|
|PARENT_OCI_BALANCE|double|5/5|DOUBLE|未列|
|PARENT_OCI_BALANCE_YOY|double|5/5|DOUBLE|未列|
|UNABLE_OCI|double|5/5|DOUBLE|未列|
|UNABLE_OCI_YOY|double|5/5|DOUBLE|未列|
|CREDITRISK_FAIRVALUE_CHANGE|double|5/5|DOUBLE|未列|
|CREDITRISK_FAIRVALUE_CHANGE_YOY|double|5/5|DOUBLE|未列|
|OTHERRIGHT_FAIRVALUE_CHANGE|double|5/5|DOUBLE|未列|
|OTHERRIGHT_FAIRVALUE_CHANGE_YOY|double|5/5|DOUBLE|未列|
|SETUP_PROFIT_CHANGE|double|5/5|DOUBLE|未列|
|SETUP_PROFIT_CHANGE_YOY|double|5/5|DOUBLE|未列|
|RIGHTLAW_UNABLE_OCI|double|5/5|DOUBLE|未列|
|RIGHTLAW_UNABLE_OCI_YOY|double|5/5|DOUBLE|未列|
|UNABLE_OCI_OTHER|double|5/5|DOUBLE|未列|
|UNABLE_OCI_OTHER_YOY|double|5/5|DOUBLE|未列|
|UNABLE_OCI_BALANCE|double|5/5|DOUBLE|未列|
|UNABLE_OCI_BALANCE_YOY|double|5/5|DOUBLE|未列|
|ABLE_OCI|double|5/5|DOUBLE|未列|
|ABLE_OCI_YOY|double|5/5|DOUBLE|未列|
|RIGHTLAW_ABLE_OCI|double|5/5|DOUBLE|未列|
|RIGHTLAW_ABLE_OCI_YOY|double|5/5|DOUBLE|未列|
|AFA_FAIRVALUE_CHANGE|double|5/5|DOUBLE|未列|
|AFA_FAIRVALUE_CHANGE_YOY|double|5/5|DOUBLE|未列|
|HMI_AFA|double|5/5|DOUBLE|未列|
|HMI_AFA_YOY|double|5/5|DOUBLE|未列|
|CASHFLOW_HEDGE_VALID|double|5/5|DOUBLE|未列|
|CASHFLOW_HEDGE_VALID_YOY|double|5/5|DOUBLE|未列|
|CREDITOR_FAIRVALUE_CHANGE|double|5/5|DOUBLE|未列|
|CREDITOR_FAIRVALUE_CHANGE_YOY|double|5/5|DOUBLE|未列|
|CREDITOR_IMPAIRMENT_RESERVE|double|5/5|DOUBLE|未列|
|CREDITOR_IMPAIRMENT_RESERVE_YOY|double|5/5|DOUBLE|未列|
|FINANCE_OCI_AMT|double|5/5|DOUBLE|未列|
|FINANCE_OCI_AMT_YOY|double|5/5|DOUBLE|未列|
|CONVERT_DIFF|double|5/5|DOUBLE|未列|
|CONVERT_DIFF_YOY|double|5/5|DOUBLE|未列|
|ABLE_OCI_OTHER|double|5/5|DOUBLE|未列|
|ABLE_OCI_OTHER_YOY|double|5/5|DOUBLE|未列|
|ABLE_OCI_BALANCE|double|5/5|DOUBLE|未列|
|ABLE_OCI_BALANCE_YOY|double|5/5|DOUBLE|未列|
|OCI_OTHER|double|5/5|DOUBLE|未列|
|OCI_OTHER_YOY|double|5/5|DOUBLE|未列|
|OCI_BALANCE|double|5/5|DOUBLE|未列|
|OCI_BALANCE_YOY|double|5/5|DOUBLE|未列|
|TOTAL_COMPRE_INCOME|double|5/5|DOUBLE|综合收益总额|
|TOTAL_COMPRE_INCOME_YOY|double|5/5|DOUBLE|综合收益总额（同比）|
|PARENT_TCI|double|5/5|DOUBLE|归属母公司综合收益|
|PARENT_TCI_YOY|double|5/5|DOUBLE|归属母公司综合收益（同比）|
|MINORITY_TCI|double|5/5|DOUBLE|少数股东综合收益|
|MINORITY_TCI_YOY|double|5/5|DOUBLE|少数股东综合收益（同比）|
|PRECOMBINE_TCI|double|5/5|DOUBLE|未列|
|PRECOMBINE_TCI_YOY|double|5/5|DOUBLE|未列|
|EFFECT_TCI_BALANCE|double|5/5|DOUBLE|未列|
|EFFECT_TCI_BALANCE_YOY|double|5/5|DOUBLE|未列|
|TCI_OTHER|double|5/5|DOUBLE|未列|
|TCI_OTHER_YOY|double|5/5|DOUBLE|未列|
|TCI_BALANCE|double|5/5|DOUBLE|未列|
|TCI_BALANCE_YOY|double|5/5|DOUBLE|未列|
|ACF_END_INCOME|double|5/5|DOUBLE|未列|
|ACF_END_INCOME_YOY|double|5/5|DOUBLE|未列|
|OPINION_TYPE|string|5/5|VARCHAR|类型|
|INTEREST_NI|double|5/5|DOUBLE|未列|
|INTEREST_NI_YOY|double|5/5|DOUBLE|未列|
|FEE_COMMISSION_NI|double|5/5|DOUBLE|未列|
|FEE_COMMISSION_NI_YOY|double|5/5|DOUBLE|未列|
|OPERATE_INCOME_OTHER|double|5/5|DOUBLE|未列|
|OPERATE_INCOME_OTHER_YOY|double|5/5|DOUBLE|未列|
|OPERATE_INCOME_BALANCE|double|5/5|DOUBLE|未列|
|OPERATE_INCOME_BALANCE_YOY|double|5/5|DOUBLE|未列|
|OPERATE_EXPENSE|double|5/5|DOUBLE|未列|
|OPERATE_EXPENSE_YOY|double|5/5|DOUBLE|未列|
|BUSINESS_MANAGE_EXPENSE|double|5/5|DOUBLE|未列|
|BUSINESS_MANAGE_EXPENSE_YOY|double|5/5|DOUBLE|未列|
|OPERATE_EXPENSE_OTHER|double|5/5|DOUBLE|未列|
|OPERATE_EXPENSE_OTHER_YOY|double|5/5|DOUBLE|未列|
|OPERATE_EXPENSE_BALANCE|double|5/5|DOUBLE|未列|
|OPERATE_EXPENSE_BALANCE_YOY|double|5/5|DOUBLE|未列|
|OSOPINION_TYPE|string|5/5|VARCHAR|类型|
|AGENT_SECURITY_NI|double|5/5|DOUBLE|未列|
|SECURITY_UNDERWRITE_NI|double|5/5|DOUBLE|未列|
|ASSET_MANAGE_NI|double|5/5|DOUBLE|未列|
|FINANCE_ADVISER_NI|double|5/5|DOUBLE|未列|
|RECOMMEND_NI|double|5/5|DOUBLE|未列|
|FUND_MANAGE_NI|double|5/5|DOUBLE|未列|
|FUND_SALE_NI|double|5/5|DOUBLE|未列|
|BROKER_NI|double|5/5|DOUBLE|未列|
|COMMISSION_NI_OTHER|double|5/5|DOUBLE|未列|
|ASSETMANAGE_FEE_NI|double|5/5|DOUBLE|未列|
|BROKER_FEE_NI|double|5/5|DOUBLE|未列|
|INVESTBANK_FEE_NI|double|5/5|DOUBLE|未列|
|AGENT_SECURITY_NI_YOY|double|5/5|DOUBLE|未列|
|SECURITY_UNDERWRITE_NI_YOY|double|5/5|DOUBLE|未列|
|ASSET_MANAGE_NI_YOY|double|5/5|DOUBLE|未列|
|FINANCE_ADVISER_NI_YOY|double|5/5|DOUBLE|未列|
|RECOMMEND_NI_YOY|double|5/5|DOUBLE|未列|
|FUND_MANAGE_NI_YOY|double|5/5|DOUBLE|未列|
|FUND_SALE_NI_YOY|double|5/5|DOUBLE|未列|
|BROKER_NI_YOY|double|5/5|DOUBLE|未列|
|COMMISSION_NI_OTHER_YOY|double|5/5|DOUBLE|未列|
|ASSETMANAGE_FEE_NI_YOY|double|5/5|DOUBLE|未列|
|BROKER_FEE_NI_YOY|double|5/5|DOUBLE|未列|
|INVESTBANK_FEE_NI_YOY|double|5/5|DOUBLE|未列|
|INSURANCE_INCOME|double|5/5|DOUBLE|未列|
|REINSURE_INCOME|double|5/5|DOUBLE|未列|
|REINSURE_PREMIUM|double|5/5|DOUBLE|未列|
|EXTRACT_UNEXPIRE_RESERVE|double|5/5|DOUBLE|未列|
|EARNED_PREMIUM_BALANCE|double|5/5|DOUBLE|未列|
|BANK_INTEREST_NI|double|5/5|DOUBLE|未列|
|BANK_INTEREST_INCOME|double|5/5|DOUBLE|未列|
|BANK_INTEREST_EXPENSE|double|5/5|DOUBLE|未列|
|UNINSURANCE_CNI|double|5/5|DOUBLE|未列|
|UNINSURANCE_CI|double|5/5|DOUBLE|未列|
|UNINSURANCE_CE|double|5/5|DOUBLE|未列|
|FAIRVALUE_CHANGE|double|5/5|DOUBLE|未列|
|COMPENSATE_EXPENSE|double|5/5|DOUBLE|未列|
|AMORTIZE_COMPENSATE_EXPENSE|double|5/5|DOUBLE|未列|
|EXTRACT_INSURANCE_RESERVE|double|5/5|DOUBLE|未列|
|AMORTIZE_INSURANCE_RESERVE|double|5/5|DOUBLE|未列|
|AMORTIZE_REINSURE_EXPENSE|double|5/5|DOUBLE|未列|
|INSURANCE_INCOME_YOY|double|5/5|DOUBLE|未列|
|REINSURE_INCOME_YOY|double|5/5|DOUBLE|未列|
|REINSURE_PREMIUM_YOY|double|5/5|DOUBLE|未列|
|EXTRACT_UNEXPIRE_RESERVE_YOY|double|5/5|DOUBLE|未列|
|EARNED_PREMIUM_BALANCE_YOY|double|5/5|DOUBLE|未列|
|BANK_INTEREST_NI_YOY|double|5/5|DOUBLE|未列|
|BANK_INTEREST_INCOME_YOY|double|5/5|DOUBLE|未列|
|BANK_INTEREST_EXPENSE_YOY|double|5/5|DOUBLE|未列|
|UNINSURANCE_CNI_YOY|double|5/5|DOUBLE|未列|
|UNINSURANCE_CI_YOY|double|5/5|DOUBLE|未列|
|UNINSURANCE_CE_YOY|double|5/5|DOUBLE|未列|
|FAIRVALUE_CHANGE_YOY|double|5/5|DOUBLE|未列|
|COMPENSATE_EXPENSE_YOY|double|5/5|DOUBLE|未列|
|AMORTIZE_COMPENSATE_EXPENSE_YOY|double|5/5|DOUBLE|未列|
|EXTRACT_INSURANCE_RESERVE_YOY|double|5/5|DOUBLE|未列|
|AMORTIZE_INSURANCE_RESERVE_YOY|double|5/5|DOUBLE|未列|
|AMORTIZE_REINSURE_EXPENSE_YOY|double|5/5|DOUBLE|未列|
|total_revenue_full|double|5/5|DOUBLE|未列|

<a id="p61"></a>
## cn_financial_indicator · A股财务指标

文件 3；页脚行数合计 15,159（不等于去重样本数）；字节 8,031,764。目录：`cn_financial_indicator/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-03, 2026-06, 2026-09

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|SECUCODE|string|3/3|VARCHAR|标的代码（带交易所后缀）|
|SECURITY_CODE|string|3/3|VARCHAR|标的代码|
|SECURITY_NAME_ABBR|string|3/3|VARCHAR|标的简称|
|ORG_CODE|string|3/3|VARCHAR|代码|
|ORG_TYPE|string|3/3|VARCHAR|类型|
|REPORT_DATE|string|3/3|VARCHAR|报告期|
|REPORT_TYPE|string|3/3|VARCHAR|类型|
|REPORT_DATE_NAME|string|3/3|VARCHAR|名称|
|SECURITY_TYPE_CODE|string|3/3|VARCHAR|代码|
|NOTICE_DATE|string|3/3|VARCHAR|公告日期|
|UPDATE_DATE|string|3/3|VARCHAR|更新日期|
|CURRENCY|string|3/3|VARCHAR|计价货币|
|EPSJB|double|3/3|DOUBLE|基本每股收益(元)|
|EPSKCJB|double|3/3|DOUBLE|扣非每股收益(元)|
|EPSXS|double|3/3|DOUBLE|稀释每股收益(元)|
|BPS|double|3/3|DOUBLE|每股净资产|
|MGZBGJ|double|3/3|DOUBLE|每股资本公积(元)|
|MGWFPLR|double|3/3|DOUBLE|每股未分配利润(元)|
|MGJYXJJE|double|3/3|DOUBLE|每股经营现金流(元)|
|TOTALOPERATEREVE|double|3/3|DOUBLE|营业总收入(元)|
|MLR|double|3/3|DOUBLE|毛利润(元)|
|PARENTNETPROFIT|double|3/3|DOUBLE|归属母公司净利润(元)|
|KCFJCXSYJLR|double|3/3|DOUBLE|扣非净利润(元)|
|TOTALOPERATEREVETZ|double|3/3|DOUBLE|营业总收入同比增长(%)|
|PARENTNETPROFITTZ|double|3/3|DOUBLE|归母净利润同比增长(%)|
|KCFJCXSYJLRTZ|double|3/3|DOUBLE|扣非净利润同比增长(%)|
|YYZSRGDHBZC|double|3/3|DOUBLE|营业总收入滚动环比增长(%)|
|NETPROFITRPHBZC|double|3/3|DOUBLE|归母净利润滚动环比增长(%)|
|KFJLRGDHBZC|double|3/3|DOUBLE|扣非净利润滚动环比增长(%)|
|ROEJQ|double|3/3|DOUBLE|净资产收益率(加权,%)|
|ROEKCJQ|double|3/3|DOUBLE|净资产收益率(扣非,加权,%)|
|ZZCJLL|double|3/3|DOUBLE|总资产净利率(%)|
|XSJLL|double|3/3|DOUBLE|销售净利率(%)|
|XSMLL|double|3/3|DOUBLE|销售毛利率(%)|
|YSZKYYSR|double|3/3|DOUBLE|预收账款/营业收入|
|XSJXLYYSR|double|3/3|DOUBLE|销售净现金流/营业收入|
|JYXJLYYSR|double|3/3|DOUBLE|经营净现金流/营业收入|
|TAXRATE|double|3/3|DOUBLE|实际税率(%)|
|LD|double|3/3|DOUBLE|流动比率|
|SD|double|3/3|DOUBLE|速动比率|
|XJLLB|double|3/3|DOUBLE|现金流量比率|
|ZCFZL|double|3/3|DOUBLE|资产负债率(%)|
|QYCS|double|3/3|DOUBLE|权益乘数|
|CQBL|double|3/3|DOUBLE|产权比率|
|ZZCZZTS|double|3/3|DOUBLE|总资产周转天数|
|CHZZTS|double|3/3|DOUBLE|存货周转天数|
|YSZKZZTS|double|3/3|DOUBLE|应收账款周转天数|
|TOAZZL|double|3/3|DOUBLE|总资产周转率(次)|
|CHZZL|double|3/3|DOUBLE|存货周转率(次)|
|YSZKZZL|double|3/3|DOUBLE|应收账款周转率(次)|
|TOTALDEPOSITS|double|3/3|DOUBLE|存款总额(银行)|
|GROSSLOANS|double|3/3|DOUBLE|贷款总额(银行)|
|LTDRR|double|3/3|DOUBLE|存贷款比例(银行)|
|NEWCAPITALADER|double|3/3|DOUBLE|资本充足率(银行,%)|
|HXYJBCZL|double|3/3|DOUBLE|核心一级资本充足率(银行,%)|
|NONPERLOAN|double|3/3|DOUBLE|不良贷款率(银行,%)|
|BLDKBBL|double|3/3|DOUBLE|不良贷款拨备覆盖率(银行,%)|
|NZBJE|double|3/3|DOUBLE|未列|
|TOTAL_ROI|double|3/3|DOUBLE|总投资收益率(保险,%)|
|NET_ROI|double|3/3|DOUBLE|净投资收益率(保险,%)|
|EARNED_PREMIUM|double|3/3|DOUBLE|已赚保费|
|COMPENSATE_EXPENSE|double|3/3|DOUBLE|赔付支出(保险)|
|SURRENDER_RATE_LIFE|double|3/3|DOUBLE|比率|
|SOLVENCY_AR|double|3/3|DOUBLE|偿付能力充足率(保险,%)|
|JZB|double|3/3|DOUBLE|净资本(券商)|
|JZC|double|3/3|DOUBLE|净资产(券商)|
|JZBJZC|double|3/3|DOUBLE|净资本/净资产(券商)|
|ZYGPGMJZC|double|3/3|DOUBLE|未列|
|ZYGDSYLZQJZB|double|3/3|DOUBLE|未列|
|YYFXZB|double|3/3|DOUBLE|未列|
|JJYWFXZB|double|3/3|DOUBLE|未列|
|ZQZYYWFXZB|double|3/3|DOUBLE|未列|
|ZQCXYWFXZB|double|3/3|DOUBLE|未列|
|RZRQYWFXZB|double|3/3|DOUBLE|未列|
|EPSJBTZ|double|3/3|DOUBLE|基本每股收益同比增长(%)|
|BPSTZ|double|3/3|DOUBLE|每股净资产同比增长(%)|
|MGZBGJTZ|double|3/3|DOUBLE|每股资本公积同比增长(%)|
|MGWFPLRTZ|double|3/3|DOUBLE|每股未分配利润同比增长(%)|
|MGJYXJJETZ|double|3/3|DOUBLE|每股经营现金流同比增长(%)|
|ROEJQTZ|double|3/3|DOUBLE|加权净资产收益率同比变动|
|ZZCJLLTZ|double|3/3|DOUBLE|总资产净利率同比变动|
|ZCFZLTZ|double|3/3|DOUBLE|资产负债率同比变动|
|REPORT_YEAR|string|3/3|VARCHAR|报告年度|
|ROIC|double|3/3|DOUBLE|投入资本回报率(%)|
|ROICTZ|double|3/3|DOUBLE|投入资本回报率同比变动|
|NBV_LIFE|double|3/3|DOUBLE|未列|
|NBV_RATE|double|3/3|DOUBLE|比率|
|NHJZ_CURRENT_AMT|double|3/3|DOUBLE|未列|
|DJD_TOI_YOY|double|3/3|DOUBLE|单季度营业总收入同比(%)|
|DJD_DPNP_YOY|double|3/3|DOUBLE|单季度归母净利润同比(%)|
|DJD_DEDUCTDPNP_YOY|double|3/3|DOUBLE|单季度扣非净利润同比(%)|
|DJD_TOI_QOQ|double|3/3|DOUBLE|单季度营业总收入环比(%)|
|DJD_DPNP_QOQ|double|3/3|DOUBLE|单季度归母净利润环比(%)|
|DJD_DEDUCTDPNP_QOQ|double|3/3|DOUBLE|单季度扣非净利润环比(%)|
|XSMLL_TB|double|3/3|DOUBLE|销售毛利率同比变动|
|PER_TOI|double|3/3|DOUBLE|未列|
|PER_OI|double|3/3|DOUBLE|未列|
|PER_EBIT|double|3/3|DOUBLE|未列|
|STAFF_NUM|double|3/3|DOUBLE|数量|
|AVG_TOI|double|3/3|DOUBLE|未列|
|AVG_NET_PROFIT|double|3/3|DOUBLE|平均净利润|
|PREPAID_ACCOUNTS_RATIO|double|3/3|DOUBLE|比率|
|ACCOUNTS_PAYABLE_TR|double|3/3|DOUBLE|应付账款周转率(次)|
|FIXED_ASSET_TR|double|3/3|DOUBLE|固定资产周转率(次)|
|CURRENT_ASSET_TR|double|3/3|DOUBLE|流动资产周转率(次)|
|PREPAID_ACCOUNTS_TDAYS|double|3/3|DOUBLE|预付账款周转天数|
|PAYABLE_TDAYS|double|3/3|DOUBLE|应付账款周转天数|
|OPERATE_CYCLE|double|3/3|DOUBLE|营业周期(天)|
|GUARD_SPEED_RATIO|double|3/3|DOUBLE|比率|
|CASH_RATIO|double|3/3|DOUBLE|比率|
|INTEREST_COVERAGE_RATIO|double|3/3|DOUBLE|比率|
|CA_TA|double|3/3|DOUBLE|流动资产/总资产|
|NCA_TA|double|3/3|DOUBLE|非流动资产/总资产|
|LIQUIDATION_RATIO|double|3/3|DOUBLE|比率|
|INTEREST_DEBT_RATIO|double|3/3|DOUBLE|比率|
|FC_LIABILITIES|double|3/3|DOUBLE|未列|
|FCFF_FORWARD|double|3/3|DOUBLE|未列|
|FCFF_BACK|double|3/3|DOUBLE|未列|
|SS_OI|double|3/3|DOUBLE|未列|
|SS_TA|double|3/3|DOUBLE|未列|
|NCO_OP|double|3/3|DOUBLE|未列|
|NCO_NETPROFIT|double|3/3|DOUBLE|经营现金流净额/净利润|
|NCO_FIXED|double|3/3|DOUBLE|未列|
|FIRST_ADEQUACY_RATIO|double|3/3|DOUBLE|比率|
|NET_INTEREST_SPREAD|double|3/3|DOUBLE|净利差(银行,%)|
|NET_INTEREST_MARGIN|double|3/3|DOUBLE|净息差(银行,%)|
|LOAN_ADVANCES|double|3/3|DOUBLE|发放贷款及垫款(银行)|
|NON_PERFORMING_LOAN|double|3/3|DOUBLE|不良贷款(银行)|
|OVERDUE_LOANS|double|3/3|DOUBLE|逾期贷款(银行)|
|LOAN_PROVISION_RATIO|double|3/3|DOUBLE|比率|
|REVENUE_RATIO|double|3/3|DOUBLE|比率|
|LIABILITY|double|3/3|DOUBLE|负债|
|CAPITAL_PROVISIONS_SUM|double|3/3|DOUBLE|未列|
|RISK_COVERAGE|double|3/3|DOUBLE|风险覆盖率(券商,%)|
|CAPITAL_LEVERAGE_RATIO|double|3/3|DOUBLE|比率|
|LIQUIDITY_COVERAGE_RATIO|double|3/3|DOUBLE|比率|
|NET_FUNDING_RATIO|double|3/3|DOUBLE|比率|
|NET_CAPITAL_LIABILITIES|double|3/3|DOUBLE|净资本/负债(券商)|
|NET_ASSETS_LIABILITIES|double|3/3|DOUBLE|净资产/负债(券商)|
|PROPRIETARY_CAPITAL|double|3/3|DOUBLE|未列|
|IS_BZ|string|3/3|VARCHAR|未列|

<a id="p62"></a>
## cn_float_shares · 股本结构(流通/总股本)

文件 11；页脚行数合计 1,185,375（不等于去重样本数）；字节 9,437,280。目录：`cn_float_shares/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|11/11|VARCHAR|标的代码|
|ts|int64|11/11|BIGINT|时间戳|
|trade_date|string|11/11|VARCHAR|交易日|
|close|double|11/11|DOUBLE|收盘价|
|total_shares|double|11/11|DOUBLE|公司总股本，单位：股。公司有多种股份类别时，此值不等于单一证券类别的流通股本。|
|float_shares|double|11/11|DOUBLE|该证券类别的已上市流通股本，单位：股。A 股取已上市流通 A 股，B 股取已上市流通 B 股；不以公司 A/B/H 股无限售合计代替。|
|free_float_shares|double|11/11|DOUBLE|自由流通股本，单位：股。来源未提供可靠值时为 NULL；B 股不以 A 股自由流通值代填。NULL 不等于 0。|

<a id="p63"></a>
## cn_fund_holdings/fund_portfolio · 基金持仓明细(单基金×重仓股·季度)

文件 3；页脚行数合计 676,508（不等于去重样本数）；字节 8,023,354。目录：`cn_fund_holdings/fund_portfolio/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-03, 2026-06, 2026-09

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|fund_code|string|3/3|VARCHAR|代码|
|symbol|string|3/3|VARCHAR|标的代码|
|name|string|3/3|VARCHAR|名称|
|nav_ratio|double|3/3|DOUBLE|比率|
|shareholding|double|3/3|DOUBLE|持股数量(股)|
|holdings_market_value|double|3/3|DOUBLE|持股市值(元)|
|report_period|string|3/3|VARCHAR|报告期|
|ingested_at|timestamp[us]|3/3|TIMESTAMP|入库时间|

<a id="p64"></a>
## cn_fund_holdings/stock_fund_summary · 基金重仓-个股汇总(持有基金家数/持股变化·季度)

文件 1；页脚行数合计 194,963（不等于去重样本数）；字节 4,387,486。目录：`cn_fund_holdings/stock_fund_summary/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|seq_no|int64|1/1|BIGINT|序号|
|symbol|string|1/1|VARCHAR|标的代码|
|name|string|1/1|VARCHAR|名称|
|fund_holder_count|int64|1/1|BIGINT|持有基金家数|
|holding_shares|int64|1/1|BIGINT|股本|
|holding_market_cap|double|1/1|DOUBLE|基金持股市值(元)|
|share_change|string|1/1|VARCHAR|持股变动(股)|
|share_change_value|int64|1/1|BIGINT|持股变动比例|
|share_change_ratio|double|1/1|DOUBLE|比率|
|report_period|string|1/1|VARCHAR|报告期|
|ingested_at|timestamp[us]|1/1|TIMESTAMP|入库时间|

<a id="p74"></a>
## cn_governance/broker_recommend · 券商月度金股

文件 1；页脚行数合计 18,671（不等于去重样本数）；字节 97,006。目录：`cn_governance/broker_recommend/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|month|string|1/1|VARCHAR|月份 YYYYMM|
|broker|string|1/1|VARCHAR|券商|
|ts_code|string|1/1|VARCHAR|股票代码|
|name|string|1/1|VARCHAR|股票名称|

<a id="p75"></a>
## cn_governance/listing_identity · 上市及原发行记录关联（含特殊上市与历史代码）

文件 1；页脚行数合计 6,030（不等于去重样本数）；字节 102,987。目录：`cn_governance/listing_identity/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|1/1|VARCHAR|证券主表代码，如601727.XSHG；按本字段查询上市及原发行关联。|
|code6|string|1/1|VARCHAR|六位代码，保留前导零。|
|name|string|1/1|VARCHAR|证券主表名称。|
|market|string|1/1|VARCHAR|SH/SZ/BJ。|
|listing_date|date32[day]|1/1|DATE|证券主表现行上市起点；特殊情形可为重新上市或转板日期，北交所部分含新三板挂牌起点。不是网上发行日。|
|listing_type|string|1/1|VARCHAR|网上发行、换股吸收合并、分立上市、重新上市、转板、证券代码变更、北交所改码、B股或上游日期覆盖范围之外，按英文枚举区分。|
|ipo_record_status|string|1/1|VARCHAR|direct_ipo_available=同代码有原发行；original_ipo_available=原代码有原发行；no_online_ipo_for_this_listing=本次特殊上市无普通网上发行；outside_source_date_range=早于源2008-01-03起点；different_share_class=B股类别。|
|original_ipo_ts_code|string|1/1|VARCHAR|原发行事件在new_share.ts_code中的查询键；上游可能已将部分历史代码归一为现代码，不保证是发行当年的交易代码。无对应事件为NULL。|
|online_ipo_date|date32[day]|1/1|DATE|原网上发行日期，来自new_share.ipo_date；无对应事件为NULL，不填0或上市日。|
|original_ipo_listing_date|date32[day]|1/1|DATE|原发行事件上市日期，来自new_share.issue_date；与本次重新上市/转板的listing_date分开。|
|predecessor_symbols|string|1/1|VARCHAR|JSON数组形式的已核实承继或旧代码。只有代码连续性关系可用于同证券日成交匹配，仍须有真实有效成交；换股、分立关系不能当作相同证券。证券主表保留旧行时后续代码见explanation。|
|relation_date|date32[day]|1/1|DATE|已核实代码变更、重新上市或转板的对应生效/交易日；无可靠日期时为NULL。北交所映射不猜统一切码日期。|
|source_url|string|1/1|VARCHAR|上游字段定义或发行人/交易所/监管机构公告地址；多个来源以空格分隔。|
|explanation|string|1/1|VARCHAR|该证券的分类依据、查询方式及空值含义。|

<a id="p76"></a>
## cn_governance/new_share · IPO 新股

文件 1；页脚行数合计 4,347（不等于去重样本数）；字节 142,929。目录：`cn_governance/new_share/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|1/1|VARCHAR|股票代码|
|sub_code|string|1/1|VARCHAR|申购代码|
|name|string|1/1|VARCHAR|名称|
|ipo_date|date32[day]|1/1|DATE|上网发行日|
|issue_date|date32[day]|1/1|DATE|上市日|
|amount|double|1/1|DOUBLE|发行总量(万股)|
|market_amount|double|1/1|DOUBLE|上网发行量(万股)|
|price|double|1/1|DOUBLE|发行价(元)|
|pe|double|1/1|DOUBLE|发行市盈率|
|limit_amount|double|1/1|DOUBLE|个人申购上限(万股)|
|funds|double|1/1|DOUBLE|募集资金(亿元)|
|ballot|double|1/1|DOUBLE|中签率(%)|

<a id="p77"></a>
## cn_governance/stk_managers · 上市公司管理层

文件 11；页脚行数合计 25,733（不等于去重样本数）；字节 268,385。目录：`cn_governance/stk_managers/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|11/11|VARCHAR|股票代码|
|ann_date|date32[day]|11/11|DATE|公告日|
|name|string|11/11|VARCHAR|姓名|
|gender|string|11/11|VARCHAR|性别 M/F|
|lev|string|11/11|VARCHAR|岗位类别(高管 / 董事会 / 监事会等)|
|title|string|11/11|VARCHAR|职务|
|edu|string|11/11|VARCHAR|学历|
|national|string|11/11|VARCHAR|国籍|
|birthday|date32[day]|11/11|DATE|出生日期|
|begin_date|date32[day]|11/11|DATE|上任日期|
|end_date|date32[day]|11/11|DATE|离任日期(在任为空)|

<a id="p78"></a>
## cn_governance/stk_rewards · 管理层薪酬与持股

文件 1；页脚行数合计 1,644,015（不等于去重样本数）；字节 12,127,047。目录：`cn_governance/stk_rewards/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|1/1|VARCHAR|股票代码|
|ann_date|date32[day]|1/1|DATE|公告日|
|end_date|string|1/1|VARCHAR|报告期|
|name|string|1/1|VARCHAR|姓名|
|title|string|1/1|VARCHAR|职务|
|reward|double|1/1|DOUBLE|报酬(元)|
|hold_vol|double|1/1|DOUBLE|持股数(股)|

<a id="p79"></a>
## cn_governance/stk_surv · 机构调研

文件 11；页脚行数合计 203,685（不等于去重样本数）；字节 2,861,721。目录：`cn_governance/stk_surv/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|11/11|VARCHAR|股票代码|
|name|string|11/11|VARCHAR|股票名称|
|surv_date|date32[day]|11/11|DATE|调研日期|
|fund_visitors|string|11/11|VARCHAR|来访人员|
|rece_place|string|11/11|VARCHAR|接待地点|
|rece_mode|string|11/11|VARCHAR|接待方式|
|rece_org|string|11/11|VARCHAR|来访机构|
|org_type|string|11/11|VARCHAR|机构类型|
|comp_rece|string|11/11|VARCHAR|公司接待人员|

<a id="p80"></a>
## cn_holder_num · 股东户数

文件 3；页脚行数合计 16,494（不等于去重样本数）；字节 886,833。目录：`cn_holder_num/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-03, 2026-06, 2026-09

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|3/3|VARCHAR|标的代码|
|name|string|3/3|VARCHAR|名称|
|report_date|string|3/3|VARCHAR|报告期|
|shareholder_cnt_current|double|3/3|DOUBLE|数量|
|shareholder_cnt_prev|double|3/3|DOUBLE|数量|
|shareholder_cnt_change|double|3/3|DOUBLE|数量|
|shareholder_cnt_change_ratio|double|3/3|DOUBLE|比率|
|avg_holdings_market_value|double|3/3|DOUBLE|户均持股市值(元)|
|avg_holdings_shares|double|3/3|DOUBLE|股本|
|market_cap|double|3/3|DOUBLE|总市值|
|total_shares|double|3/3|DOUBLE|股本|
|capital_change|string|3/3|VARCHAR|股本变动|
|capital_change_reason|string|3/3|VARCHAR|股本变动原因|
|shareholder_cnt_ann_date|string|3/3|VARCHAR|数量|
|code_suffix|string|3/3|VARCHAR|代码后缀(交易所)|

<a id="p81"></a>
## cn_hsgt/hk_hold · 沪深港通持股明细(北向持 A 股 / 南向持港股,股 × 日)

文件 11；页脚行数合计 202,511（不等于去重样本数）；字节 1,438,439。目录：`cn_hsgt/hk_hold/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|date32[day]|11/11|DATE|日期|
|ts_code|string|11/11|VARCHAR|标的代码(600000.SH / 000001.SZ / 00001.HK)|
|name|string|11/11|VARCHAR|名称|
|vol|double|11/11|DOUBLE|持股数量(股)|
|ratio|double|11/11|DOUBLE|持股占比(%)|
|exchange|string|11/11|VARCHAR|SH/SZ = 北向资金持有的 A 股;HK = 南向资金持有的港股|

<a id="p82"></a>
## cn_hsgt/moneyflow_hsgt · 沪深港通每日资金(日)

文件 1；页脚行数合计 2,828（不等于去重样本数）；字节 68,404。目录：`cn_hsgt/moneyflow_hsgt/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|date32[day]|1/1|DATE|日期|
|ggt_ss|double|1/1|DOUBLE|港股通(沪),百万元|
|ggt_sz|double|1/1|DOUBLE|港股通(深),百万元|
|hgt|double|1/1|DOUBLE|沪股通,百万元|
|sgt|double|1/1|DOUBLE|深股通,百万元|
|north_money|double|1/1|DOUBLE|北向合计,百万元|
|south_money|double|1/1|DOUBLE|南向合计,百万元|

<a id="p83"></a>
## cn_index_15m · 指数15分钟线

文件 24；页脚行数合计 1,884,096（不等于去重样本数）；字节 61,302,341。目录：`cn_index_15m/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|24/24|BIGINT|时间戳|
|symbol|string|24/24|VARCHAR|标的代码|
|open|double|24/24|DOUBLE|开盘价|
|high|double|24/24|DOUBLE|最高价|
|low|double|24/24|DOUBLE|最低价|
|close|double|24/24|DOUBLE|收盘价|
|volume|double|24/24|DOUBLE|成交量|
|amount|double|24/24|DOUBLE|成交额|
|source|string|24/24|VARCHAR|数据来源|

<a id="p84"></a>
## cn_index_1d · 指数日线

文件 11；页脚行数合计 117,440（不等于去重样本数）；字节 3,685,481。目录：`cn_index_1d/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|11/11|BIGINT|时间戳|
|symbol|string|11/11|VARCHAR|标的代码|
|open|double|11/11|DOUBLE|开盘价|
|high|double|11/11|DOUBLE|最高价|
|low|double|11/11|DOUBLE|最低价|
|close|double|11/11|DOUBLE|收盘价|
|volume|double|11/11|DOUBLE|成交量|
|amount|double|11/11|DOUBLE|成交额|
|source|string|11/11|VARCHAR|数据来源|

<a id="p85"></a>
## cn_index_1m · 指数分钟

文件 24；页脚行数合计 28,261,440（不等于去重样本数）；字节 717,689,348。目录：`cn_index_1m/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|24/24|BIGINT|时间戳|
|symbol|string|24/24|VARCHAR|标的代码|
|open|double|24/24|DOUBLE|开盘价|
|high|double|24/24|DOUBLE|最高价|
|low|double|24/24|DOUBLE|最低价|
|close|double|24/24|DOUBLE|收盘价|
|volume|double|24/24|DOUBLE|成交量|
|amount|double|24/24|DOUBLE|成交额|
|source|string|24/24|VARCHAR|数据来源|

<a id="p86"></a>
## cn_index_30m · 指数30分钟线

文件 24；页脚行数合计 942,048（不等于去重样本数）；字节 30,869,641。目录：`cn_index_30m/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|24/24|BIGINT|时间戳|
|symbol|string|24/24|VARCHAR|标的代码|
|open|double|24/24|DOUBLE|开盘价|
|high|double|24/24|DOUBLE|最高价|
|low|double|24/24|DOUBLE|最低价|
|close|double|24/24|DOUBLE|收盘价|
|volume|double|24/24|DOUBLE|成交量|
|amount|double|24/24|DOUBLE|成交额|
|source|string|24/24|VARCHAR|数据来源|

<a id="p87"></a>
## cn_index_5m · 指数5分钟线

文件 24；页脚行数合计 5,652,288（不等于去重样本数）；字节 179,326,776。目录：`cn_index_5m/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|24/24|BIGINT|时间戳|
|symbol|string|24/24|VARCHAR|标的代码|
|open|double|24/24|DOUBLE|开盘价|
|high|double|24/24|DOUBLE|最高价|
|low|double|24/24|DOUBLE|最低价|
|close|double|24/24|DOUBLE|收盘价|
|volume|double|24/24|DOUBLE|成交量|
|amount|double|24/24|DOUBLE|成交额|
|source|string|24/24|VARCHAR|数据来源|

<a id="p88"></a>
## cn_index_60m · 指数60分钟线

文件 24；页脚行数合计 472,296（不等于去重样本数）；字节 15,694,366。目录：`cn_index_60m/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|24/24|BIGINT|时间戳|
|symbol|string|24/24|VARCHAR|标的代码|
|open|double|24/24|DOUBLE|开盘价|
|high|double|24/24|DOUBLE|最高价|
|low|double|24/24|DOUBLE|最低价|
|close|double|24/24|DOUBLE|收盘价|
|volume|double|24/24|DOUBLE|成交量|
|amount|double|24/24|DOUBLE|成交额|
|source|string|24/24|VARCHAR|数据来源|

<a id="p89"></a>
## cn_index_cons · 指数成分

文件 1；页脚行数合计 32,280（不等于去重样本数）；字节 219,996。目录：`cn_index_cons/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|date32[day]|1/1|DATE|交易日|
|index_code|string|1/1|VARCHAR|代码|
|index_name|string|1/1|VARCHAR|名称|
|index_name_en|string|1/1|VARCHAR|名称|
|component_code|string|1/1|VARCHAR|代码|
|component_name|string|1/1|VARCHAR|名称|
|component_name_en|string|1/1|VARCHAR|名称|
|exchange|string|1/1|VARCHAR|交易所|
|exchange_name_en|string|1/1|VARCHAR|名称|
|weight|double|1/1|DOUBLE|权重|

<a id="p90"></a>
## cn_index_monthly · 指数月线

文件 11；页脚行数合计 6,094（不等于去重样本数）；字节 268,169。目录：`cn_index_monthly/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|11/11|BIGINT|时间戳|
|symbol|string|11/11|VARCHAR|标的代码|
|open|double|11/11|DOUBLE|开盘价|
|high|double|11/11|DOUBLE|最高价|
|low|double|11/11|DOUBLE|最低价|
|close|double|11/11|DOUBLE|收盘价|
|volume|double|11/11|DOUBLE|成交量|
|amount|double|11/11|DOUBLE|成交额|
|source|string|11/11|VARCHAR|数据来源|

<a id="p91"></a>
## cn_index_weekly · 指数周线

文件 11；页脚行数合计 24,930（不等于去重样本数）；字节 929,774。目录：`cn_index_weekly/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|11/11|BIGINT|时间戳|
|symbol|string|11/11|VARCHAR|标的代码|
|open|double|11/11|DOUBLE|开盘价|
|high|double|11/11|DOUBLE|最高价|
|low|double|11/11|DOUBLE|最低价|
|close|double|11/11|DOUBLE|收盘价|
|volume|double|11/11|DOUBLE|成交量|
|amount|double|11/11|DOUBLE|成交额|
|source|string|11/11|VARCHAR|数据来源|

<a id="p92"></a>
## cn_industry_tdx · 行业分类

文件 1；页脚行数合计 5,623（不等于去重样本数）；字节 54,628。目录：`cn_industry_tdx/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|1/1|VARCHAR|标的代码|
|code6|string|1/1|VARCHAR|六位股票代码|
|market|string|1/1|VARCHAR|市场|
|tdx_code|string|1/1|VARCHAR|代码|
|l1_code|string|1/1|VARCHAR|代码|
|l1_name|string|1/1|VARCHAR|名称|
|l2_code|string|1/1|VARCHAR|代码|
|l2_name|string|1/1|VARCHAR|名称|
|l3_code|string|1/1|VARCHAR|代码|
|l3_name|string|1/1|VARCHAR|名称|
|sw_code|string|1/1|VARCHAR|代码|
|snapshot_date|date32[day]|1/1|DATE|日期|

<a id="p93"></a>
## cn_lhb/detail · 龙虎榜每日明细

文件 11；页脚行数合计 18,085（不等于去重样本数）；字节 1,054,621。目录：`cn_lhb/detail/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|11/11|VARCHAR|标的代码|
|name|string|11/11|VARCHAR|名称|
|rank_date|string|11/11|VARCHAR|日期|
|comment|string|11/11|VARCHAR|解读|
|close|double|11/11|DOUBLE|收盘价|
|pct_chg|double|11/11|DOUBLE|涨跌幅|
|net_buy_amount|double|11/11|DOUBLE|龙虎榜净买额(元)|
|buy_amount|double|11/11|DOUBLE|买入成交额|
|sell_amount|double|11/11|DOUBLE|卖出成交额|
|turnover_amount|double|11/11|DOUBLE|成交额(元)|
|turnover_rate|double|11/11|DOUBLE|换手率|
|circulating_market_cap|double|11/11|DOUBLE|流通市值|
|listing_reason|string|11/11|VARCHAR|上榜原因|

<a id="p94"></a>
## cn_lhb/seat_detail · 龙虎榜营业部席位明细

文件 11；页脚行数合计 180,655（不等于去重样本数）；字节 4,763,912。目录：`cn_lhb/seat_detail/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|11/11|VARCHAR|标的代码|
|name|string|11/11|VARCHAR|名称|
|rank_date|string|11/11|VARCHAR|日期|
|direction|string|11/11|VARCHAR|买入/卖出方向|
|seq_no|int32|11/11|INTEGER|序号|
|broker_branch_name|string|11/11|VARCHAR|名称|
|buy_amount|double|11/11|DOUBLE|买入成交额|
|buy_ratio|double|11/11|DOUBLE|比率|
|sell_amount|double|11/11|DOUBLE|卖出成交额|
|sell_ratio|double|11/11|DOUBLE|比率|
|net_amount|double|11/11|DOUBLE|净成交额|
|type|string|11/11|VARCHAR|类型|

<a id="p95"></a>
## cn_limit_flag/flag · 收盘涨跌停事件标记

文件 1；页脚行数合计 361,668（不等于去重样本数）；字节 1,049,501。目录：`cn_limit_flag/flag/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|date32[day]|1/1|DATE|交易日期|
|symbol|string|1/1|VARCHAR|规范证券代码|
|pct_chg|double|1/1|DOUBLE|按源参考价计算的收盘涨跌幅，单位百分比|
|limit_up|int32|1/1|INTEGER|收盘涨停事件标记，1=是、0=否，非价格|
|limit_down|int32|1/1|INTEGER|收盘跌停事件标记，1=是、0=否，非价格|

<a id="p96"></a>
## cn_limit_flag/limits · 每日真实涨跌停价格

文件 11；页脚行数合计 1,187,965（不等于去重样本数）；字节 17,087,680。目录：`cn_limit_flag/limits/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|date32[day]|11/11|DATE|交易日期|
|symbol|string|11/11|VARCHAR|规范证券代码|
|pre_close|double|11/11|DOUBLE|上游昨收参考价；按证券币种计价，A股为人民币元|
|up_limit|double|11/11|DOUBLE|有效涨停价；按证券币种计价，A股为人民币元|
|down_limit|double|11/11|DOUBLE|有效跌停价；按证券币种计价，A股为人民币元|
|raw_up_limit|double|11/11|DOUBLE|上游涨停价原值，包含原始特殊编码|
|raw_down_limit|double|11/11|DOUBLE|上游跌停价原值，包含原始特殊编码|
|limit_status|string|11/11|VARCHAR|finite=有效有限限价；finite_missing_reference=上下限有效、参考价缺失或为0；unlimited=已据交易规则确认不限价；unverified_special=特殊原值待确认；source_missing=源值缺失|
|source|string|11/11|VARCHAR|限价原始来源|
|fetched_at|timestamp[us, tz=UTC]|11/11|TIMESTAMP WITH TIME ZONE|本批次采集时间，含时区|
|source_code|string|11/11|VARCHAR|上游原始证券代码|

<a id="p97"></a>
## cn_limit_flag/status · 每日收盘及盘中触及状态

文件 11；页脚行数合计 1,187,965（不等于去重样本数）；字节 3,472,909。目录：`cn_limit_flag/status/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|date32[day]|11/11|DATE|交易日期|
|symbol|string|11/11|VARCHAR|规范证券代码|
|trading_state|string|11/11|VARCHAR|traded=日线有成交；no_traded_daily_row=无匹配的有成交日线，不据此推断停牌|
|quote_consistency|string|11/11|VARCHAR|日线与限价核对状态；within_limits=相容；outside_limits=价格待核对；其他状态说明数据依据|
|close_limit_up|bool|11/11|BOOLEAN|是否收盘涨停，true/false/null分别为是/否/无法判断|
|close_limit_down|bool|11/11|BOOLEAN|是否收盘跌停，true/false/null分别为是/否/无法判断|
|touched_up|bool|11/11|BOOLEAN|是否盘中触及涨停，true/false/null分别为是/否/无法判断|
|touched_down|bool|11/11|BOOLEAN|是否盘中触及跌停，true/false/null分别为是/否/无法判断|
|pct_chg|double|11/11|DOUBLE|按源参考价计算的收盘涨跌幅，单位百分比|

<a id="p98"></a>
## cn_limit_sentiment/hm_detail · 游资每日交易明细

文件 1；页脚行数合计 242,474（不等于去重样本数）；字节 4,763,281。目录：`cn_limit_sentiment/hm_detail/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|date32[day]|1/1|DATE|交易日|
|ts_code|string|1/1|VARCHAR|股票代码|
|ts_name|string|1/1|VARCHAR|股票名称|
|buy_amount|double|1/1|DOUBLE|买入金额(元)|
|sell_amount|double|1/1|DOUBLE|卖出金额(元)|
|net_amount|double|1/1|DOUBLE|净买入(元)|
|hm_name|string|1/1|VARCHAR|游资名称|
|hm_orgs|string|1/1|VARCHAR|营业部|

<a id="p99"></a>
## cn_limit_sentiment/hm_list · 游资名录

文件 1；页脚行数合计 121（不等于去重样本数）；字节 17,013。目录：`cn_limit_sentiment/hm_list/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|name|string|1/1|VARCHAR|游资名称|
|desc|string|1/1|VARCHAR|简介|
|orgs|string|1/1|VARCHAR|关联营业部(JSON 数组)|

<a id="p100"></a>
## cn_limit_sentiment/kpl_concept · 开盘啦·题材概念

文件 1；页脚行数合计 124,765（不等于去重样本数）；字节 108,201。目录：`cn_limit_sentiment/kpl_concept/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|date32[day]|1/1|DATE|交易日|
|ts_code|string|1/1|VARCHAR|题材代码,形如 000242.KP|
|name|string|1/1|VARCHAR|题材名称|
|z_t_num|int64|1/1|BIGINT|当日涨停家数|
|up_num|int64|1/1|BIGINT|排名上升位数|

<a id="p101"></a>
## cn_limit_sentiment/kpl_concept_cons · 开盘啦题材历史成分

文件 11；页脚行数合计 2,729,431（不等于去重样本数）；字节 12,976,728。目录：`cn_limit_sentiment/kpl_concept_cons/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|date32[day]|11/11|DATE|交易日；D 日名单反映 D 日收盘后的状态，回测第 T 日用 T−1 日及以前|
|ts_code|string|11/11|VARCHAR|开盘啦题材代码，如 000013.KP|
|name|string|11/11|VARCHAR|开盘啦题材名称|
|con_name|string|11/11|VARCHAR|成分股票名称|
|con_code|string|11/11|VARCHAR|成分股票代码（.SH/.SZ/.BJ）；北交所 2026-07-28 以前部分为旧代码，换算见须知|
|desc|string|11/11|VARCHAR|来源描述，源未提供时为空|
|hot_num|int64|11/11|BIGINT|开盘啦人气值，按股票给出；补齐的行为空|

<a id="p102"></a>
## cn_limit_sentiment/kpl_list · 开盘啦·涨停打板清单

文件 1；页脚行数合计 123,044（不等于去重样本数）；字节 4,806,281。目录：`cn_limit_sentiment/kpl_list/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|1/1|VARCHAR|股票代码,形如 600519.SH|
|name|string|1/1|VARCHAR|股票名称|
|trade_date|date32[day]|1/1|DATE|交易日|
|lu_time|string|1/1|VARCHAR|首次涨停时间|
|last_time|string|1/1|VARCHAR|最后涨停时间|
|lu_desc|string|1/1|VARCHAR|涨停原因|
|tag|string|1/1|VARCHAR|榜单类别(涨停 / 炸板 / 跌停等)|
|theme|string|1/1|VARCHAR|所属题材|
|net_change|double|1/1|DOUBLE|主力净额(元)|
|status|string|1/1|VARCHAR|连板状态(首板 / 2连板 …)|
|limit_order|double|1/1|DOUBLE|封单额(元)|
|amount|double|1/1|DOUBLE|成交额(元)|
|turnover_rate|double|1/1|DOUBLE|换手率(%)|
|free_float|double|1/1|DOUBLE|实际流通市值(元)|
|lu_limit_order|double|1/1|DOUBLE|最大封单额(元)|

<a id="p103"></a>
## cn_limitupdown_1d · 涨停板

文件 11；页脚行数合计 47,764（不等于去重样本数）；字节 2,615,798。目录：`cn_limitupdown_1d/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|11/11|VARCHAR|标的代码|
|name|string|11/11|VARCHAR|名称|
|trade_date|date32[day]|11/11|DATE|交易日|
|limit_up_time|string|11/11|VARCHAR|首次封板时间（HH:MM:SS）|
|limit_down_time|string|11/11|VARCHAR|跌停时间（HH:MM:SS）|
|board_start_time|string|11/11|VARCHAR|开板时间（HH:MM:SS）|
|last_limit_up_time|string|11/11|VARCHAR|最后封板时间（HH:MM:SS）|
|tag|string|11/11|VARCHAR|类别标签（涨停、自然涨停、跌停、炸板、竞价等）；同日多个标签以 &#124; 连接|
|sector|string|11/11|VARCHAR|所属题材|
|main_net_amount|double|11/11|DOUBLE|主力净额(元)|
|auction_amount|double|11/11|DOUBLE|竞价成交额(元)|
|limit_up_streak|string|11/11|VARCHAR|连板数|
|auction_net_amount|double|11/11|DOUBLE|竞价净额(元)|
|auction_turnover_rate|double|11/11|DOUBLE|比率|
|limit_up_buy_amount|double|11/11|DOUBLE|封单额(元)|
|pct_chg|double|11/11|DOUBLE|全天涨跌幅（%）|
|auction_chg|double|11/11|DOUBLE|竞价涨幅(%)|
|real_time_change|double|11/11|DOUBLE|盘中涨跌|
|order_block|double|11/11|DOUBLE|封单金额（元）|
|amount|double|11/11|DOUBLE|全天成交额（元），与竞价成交额分列|
|turnover_rate|double|11/11|DOUBLE|换手率|
|actual_circulation|double|11/11|DOUBLE|实际流通市值（元，开盘啦口径），与普通流通市值口径不同|
|max_blocked_orders|int64|11/11|BIGINT|最大封单额(元)|
|open_times|int64|11/11|BIGINT|开板次数（当日封板后被打开的次数）|

<a id="p104"></a>
## cn_mainflow_1d · 主力资金流(五档)

文件 11；页脚行数合计 1,126,313（不等于去重样本数）；字节 37,963,715。目录：`cn_mainflow_1d/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|string|11/11|VARCHAR|交易日|
|symbol|string|11/11|VARCHAR|标的代码|
|name|string|11/11|VARCHAR|名称|
|pct_chg|double|11/11|DOUBLE|当日涨跌幅(%)|
|last_price|double|11/11|DOUBLE|当日收盘价(元，不复权)|
|today_main_net_inflow|double|11/11|DOUBLE|主力净流入(万元)|
|today_main_net_inflow_ratio|double|11/11|DOUBLE|主力净流入占比(%，1表示1%)|
|today_mega_order_net_inflow|double|11/11|DOUBLE|超大单净流入(万元)|
|today_mega_order_net_inflow_ratio|double|11/11|DOUBLE|超大单净流入占比(%，1表示1%)|
|today_large_order_net_inflow|double|11/11|DOUBLE|大单净流入(万元)|
|today_large_order_net_inflow_ratio|double|11/11|DOUBLE|大单净流入占比(%，1表示1%)|
|today_mid_order_net_inflow|double|11/11|DOUBLE|中单净流入(万元)|
|today_mid_order_net_inflow_ratio|double|11/11|DOUBLE|中单净流入占比(%，1表示1%)|
|today_small_order_net_inflow|double|11/11|DOUBLE|小单净流入(万元)|
|today_small_order_net_inflow_ratio|double|11/11|DOUBLE|小单净流入占比(%，1表示1%)|

<a id="p105"></a>
## cn_margin/margin · 融资融券交易汇总(按交易所·每日·tushare)

文件 1；页脚行数合计 8,994（不等于去重样本数）；字节 354,020。目录：`cn_margin/margin/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|date32[day]|1/1|DATE|交易日|
|exchange_id|string|1/1|VARCHAR|交易所:SSE=上交所,SZSE=深交所,BSE=北交所(2023-02-13 起)|
|rzye|double|1/1|DOUBLE|融资余额(元)|
|rzmre|double|1/1|DOUBLE|融资买入额(元)|
|rzche|double|1/1|DOUBLE|融资偿还额(元)|
|rqye|double|1/1|DOUBLE|融券余额(元)|
|rqmcl|double|1/1|DOUBLE|融券卖出量(股/份/手)|
|rzrqye|double|1/1|DOUBLE|融资融券余额(元)|
|rqyl|double|1/1|DOUBLE|融券余量(股/份/手)|

<a id="p106"></a>
## cn_margin/margin_detail · 融资融券明细(逐股每日)

文件 11；页脚行数合计 925,449（不等于去重样本数）；字节 21,965,445。目录：`cn_margin/margin_detail/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|string|11/11|VARCHAR|交易日|
|exchange|string|11/11|VARCHAR|交易所|
|symbol|string|11/11|VARCHAR|标的代码|
|name|string|11/11|VARCHAR|名称|
|margin_balance|double|11/11|DOUBLE|融资余额(元)|
|margin_buy_amount|double|11/11|DOUBLE|融资买入额(元)|
|margin_repay_amount|double|11/11|DOUBLE|融资偿还额(元)|
|short_sell_qty|double|11/11|DOUBLE|融券余量(股)|
|short_sell_sell_qty|double|11/11|DOUBLE|融券卖出量(股)|
|short_sell_repay_qty|double|11/11|DOUBLE|融券偿还量(股)|
|short_sell_balance|double|11/11|DOUBLE|融券余额(元)|
|margin_total_balance|double|11/11|DOUBLE|融资融券余额(元)|

<a id="p107"></a>
## cn_monthly · A股月线(不复权)

文件 11；页脚行数合计 61,684（不等于去重样本数）；字节 1,598,687。目录：`cn_monthly/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|11/11|BIGINT|时间戳|
|symbol|string|11/11|VARCHAR|标的代码|
|open|double|11/11|DOUBLE|开盘价|
|high|double|11/11|DOUBLE|最高价|
|low|double|11/11|DOUBLE|最低价|
|close|double|11/11|DOUBLE|收盘价|
|volume|double|11/11|DOUBLE|成交量|
|amount|double|11/11|DOUBLE|成交额|
|source|string|11/11|VARCHAR|数据来源|

<a id="p108"></a>
## cn_opt_etf_1d · ETF期权日线(含希腊字母)

文件 11；页脚行数合计 145,954（不等于去重样本数）；字节 5,994,456。目录：`cn_opt_etf_1d/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|date32[day]|11/11|DATE|日期|
|exchange|string|11/11|VARCHAR|交易所|
|underlying|string|11/11|VARCHAR|标的|
|security_id|string|11/11|VARCHAR|交易所合约编码(8 位数字,如 10012535;同一合约终身不变,可用来跨日对齐)|
|contract|string|11/11|VARCHAR|合约代码|
|symbol|string|11/11|VARCHAR|标的代码|
|cp|string|11/11|VARCHAR|认购/认沽(C/P)|
|exercise_price|double|11/11|DOUBLE|行权价|
|per_unit|double|11/11|DOUBLE|合约单位(每张期权对应的标的份数,如 10000)|
|open|double|11/11|DOUBLE|开盘价|
|high|double|11/11|DOUBLE|最高价|
|low|double|11/11|DOUBLE|最低价|
|close|double|11/11|DOUBLE|收盘价|
|settle|double|11/11|DOUBLE|结算价|
|pre_settle|double|11/11|DOUBLE|前结算价(上一交易日结算价)|
|volume|double|11/11|DOUBLE|成交量|
|amount|double|11/11|DOUBLE|成交额(元)|
|oi|double|11/11|DOUBLE|持仓量(张)|
|delta|double|11/11|DOUBLE|Delta|
|gamma|double|11/11|DOUBLE|Gamma|
|vega|double|11/11|DOUBLE|Vega|
|theta|double|11/11|DOUBLE|Theta|
|rho|double|11/11|DOUBLE|Rho|
|iv|double|11/11|DOUBLE|隐含波动率|

<a id="p109"></a>
## cn_opt_index_1d · 股指期权日线

文件 11；页脚行数合计 149,226（不等于去重样本数）；字节 9,261,256。目录：`cn_opt_index_1d/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|date32[day]|11/11|DATE|日期|
|exchange|string|11/11|VARCHAR|交易所|
|variety|string|11/11|VARCHAR|品种代码|
|contract|string|11/11|VARCHAR|合约代码|
|cp|string|11/11|VARCHAR|认购/认沽(C/P)|
|underlying|string|11/11|VARCHAR|标的|
|open|double|11/11|DOUBLE|开盘价|
|high|double|11/11|DOUBLE|最高价|
|low|double|11/11|DOUBLE|最低价|
|close|double|11/11|DOUBLE|收盘价|
|settle|double|11/11|DOUBLE|结算价|
|prev_settle|double|11/11|DOUBLE|前结算价|
|volume|int64|11/11|BIGINT|成交量|
|amount|double|11/11|DOUBLE|成交额|
|oi|int64|11/11|BIGINT|持仓量|
|oi_change|double|11/11|DOUBLE|持仓量变化|
|delta|double|11/11|DOUBLE|Delta|
|gamma|double|11/11|DOUBLE|Gamma|
|vega|double|11/11|DOUBLE|Vega|
|theta|double|11/11|DOUBLE|Theta|
|rho|double|11/11|DOUBLE|Rho|
|iv|double|11/11|DOUBLE|隐含波动率|

<a id="p120"></a>
## cn_restricted_release/restricted · 限售解禁明细(前瞻日程)

文件 13；页脚行数合计 3,481（不等于去重样本数）；字节 178,025。目录：`cn_restricted_release/restricted/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026, 2027-01, 2027-02, 2027-03, 2027-04, 2027-05, 2027-06, 2027-07, 2027-08, 2027-09, 2027-10, 2027-11, 2027-12

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|seq_no|int64|13/13|BIGINT|序号|
|symbol|string|13/13|VARCHAR|标的代码|
|name|string|13/13|VARCHAR|名称|
|unlock_date|date32[day]|13/13|DATE|日期|
|restricted_share_type|string|13/13|VARCHAR|股本|
|unlock_quantity|double|13/13|DOUBLE|解禁数量(股)|
|actual_unlocked_shares|double|13/13|DOUBLE|股本|
|actual_unlocked_market_cap|double|13/13|DOUBLE|实际解禁市值(元)|
|pre_unlock_market_cap_ratio|double|13/13|DOUBLE|比率|
|pre_unlock_prev_close|double|13/13|DOUBLE|解禁前一日收盘价|
|pre_unlock_20d_change|double|13/13|DOUBLE|解禁前 20 日涨跌幅(%)|
|post_unlock_20d_change|double|13/13|DOUBLE|解禁后 20 日涨跌幅(%)|

<a id="p121"></a>
## cn_restricted_release/share_float · 限售解禁·逐股东明细(tushare,含未来一年解禁日程)

文件 9；页脚行数合计 1,354,779（不等于去重样本数）；字节 6,254,247。目录：`cn_restricted_release/share_float/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026, 2027, 2028, 2029, 2030, 2031, 2032, 2033, 2034-01

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|9/9|VARCHAR|股票代码,形如 600519.SH|
|ann_date|date32[day]|9/9|DATE|公告日|
|float_date|date32[day]|9/9|DATE|解禁日(含未来一年的解禁日程)|
|float_share|double|9/9|DOUBLE|该股东本次解禁股数(股)|
|float_ratio|double|9/9|DOUBLE|占总股本比例(%)|
|holder_name|string|9/9|VARCHAR|股东名称|
|share_type|string|9/9|VARCHAR|限售股类型|

<a id="p122"></a>
## cn_revenue_segment · 主营构成/营收分部

文件 2；页脚行数合计 58,032（不等于去重样本数）；字节 2,804,106。目录：`cn_revenue_segment/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-03, 2026-06

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|2/2|VARCHAR|标的代码|
|report_date|string|2/2|VARCHAR|报告期|
|category_type|string|2/2|VARCHAR|类型|
|main_business_composition|string|2/2|VARCHAR|主营构成项目(产品/行业/地区)|
|operating_revenue|double|2/2|DOUBLE|营业收入(元)|
|revenue_ratio|double|2/2|DOUBLE|比率|
|operating_cost|double|2/2|DOUBLE|营业成本(元)|
|cost_ratio|double|2/2|DOUBLE|比率|
|operating_profit|double|2/2|DOUBLE|毛利(元)|
|profit_ratio|double|2/2|DOUBLE|比率|
|gross_margin|double|2/2|DOUBLE|毛利率|

<a id="p123"></a>
## cn_st · ST戴帽摘帽区间

文件 1；页脚行数合计 1,433（不等于去重样本数）；字节 10,697。目录：`cn_st/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|1/1|VARCHAR|标的代码|
|st_start|date32[day]|1/1|DATE|戴帽日期|
|st_end|date32[day]|1/1|DATE|摘帽日期(空=仍为 ST)|
|source|string|1/1|VARCHAR|数据来源|

<a id="p124"></a>
## cn_suspend · 停复牌记录

文件 1；页脚行数合计 60,533（不等于去重样本数）；字节 317,177。目录：`cn_suspend/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts_code|string|1/1|VARCHAR|标的代码|
|suspend_date|date32[day]|1/1|DATE|日期|
|resume_date|date32[day]|1/1|DATE|日期|
|source|string|1/1|VARCHAR|数据来源|

<a id="p125"></a>
## cn_sw_index/index_daily · 申万行业指数日行情(524个指数:一级31/二级131/三级336/市场表征9/风格17)

文件 11；页脚行数合计 93,068（不等于去重样本数）；字节 3,449,258。目录：`cn_sw_index/index_daily/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_day|date32[day]|11/11|DATE|交易日|
|index_code|string|11/11|VARCHAR|代码|
|index_name|string|11/11|VARCHAR|名称|
|index_type|string|11/11|VARCHAR|类型|
|open|double|11/11|DOUBLE|开盘价|
|high|double|11/11|DOUBLE|最高价|
|low|double|11/11|DOUBLE|最低价|
|close|double|11/11|DOUBLE|收盘价|
|change_pt|double|11/11|DOUBLE|涨跌点数|
|pct_chg|double|11/11|DOUBLE|涨跌幅|
|volume|double|11/11|DOUBLE|成交量|
|amount|double|11/11|DOUBLE|成交额|

<a id="p126"></a>
## cn_sw_index/index_info · 申万指数名录与层级(三级→二级→一级的从属关系)

文件 1；页脚行数合计 524（不等于去重样本数）；字节 8,643。目录：`cn_sw_index/index_info/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|index_code|string|1/1|VARCHAR|代码|
|index_name|string|1/1|VARCHAR|名称|
|index_type|string|1/1|VARCHAR|类型|
|l1_code|string|1/1|VARCHAR|代码|
|l1_name|string|1/1|VARCHAR|名称|
|l2_code|string|1/1|VARCHAR|代码|
|l2_name|string|1/1|VARCHAR|名称|

<a id="p127"></a>
## cn_sw_index/index_member · 申万指数成分股快照(逐次累积·只在成分变动时追加新快照)

文件 3；页脚行数合计 3,878,501（不等于去重样本数）；字节 25,807,336。目录：`cn_sw_index/index_member/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|snapshot_date|date32[day]|3/3|DATE|日期|
|index_code|string|3/3|VARCHAR|代码|
|index_name|string|3/3|VARCHAR|名称|
|index_type|string|3/3|VARCHAR|类型|
|stock_code|string|3/3|VARCHAR|股票代码|
|symbol|string|3/3|VARCHAR|标的代码|
|stock_name|string|3/3|VARCHAR|名称|
|weight|double|3/3|DOUBLE|权重|
|included_date|string|3/3|VARCHAR|日期|

<a id="p128"></a>
## cn_sw_index/index_member_history · 申万行业成分历史变迁(带入选日期+剔除日期·可还原任意时点成分)

文件 1；页脚行数合计 7,928（不等于去重样本数）；字节 154,586。目录：`cn_sw_index/index_member_history/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|l1_code|string|1/1|VARCHAR|代码|
|l1_name|string|1/1|VARCHAR|名称|
|l2_code|string|1/1|VARCHAR|代码|
|l2_name|string|1/1|VARCHAR|名称|
|l3_code|string|1/1|VARCHAR|代码|
|l3_name|string|1/1|VARCHAR|名称|
|ts_code|string|1/1|VARCHAR|标的代码|
|name|string|1/1|VARCHAR|名称|
|in_date|string|1/1|VARCHAR|日期|
|out_date|string|1/1|VARCHAR|日期|
|is_new|string|1/1|VARCHAR|是否最新成分(1=是)|
|symbol|string|1/1|VARCHAR|标的代码|

<a id="p129"></a>
## cn_sw_index/index_valuation · 申万行业指数日频估值(市盈率/市净率/股息率/换手率/流通市值/成交额占比)

文件 11；页脚行数合计 110,479（不等于去重样本数）；字节 3,037,124。目录：`cn_sw_index/index_valuation/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_day|date32[day]|11/11|DATE|交易日|
|index_code|string|11/11|VARCHAR|代码|
|index_name|string|11/11|VARCHAR|名称|
|index_type|string|11/11|VARCHAR|类型|
|close|double|11/11|DOUBLE|收盘价|
|volume|double|11/11|DOUBLE|成交量|
|pct_chg|double|11/11|DOUBLE|涨跌幅|
|turnover_rate|double|11/11|DOUBLE|换手率|
|pe|double|11/11|DOUBLE|市盈率|
|pb|double|11/11|DOUBLE|市净率|
|mean_price|double|11/11|DOUBLE|指数成分平均股价|
|amount_ratio|double|11/11|DOUBLE|比率|
|float_mv|double|11/11|DOUBLE|市值|
|avg_float_mv|double|11/11|DOUBLE|市值|
|dividend_yield|double|11/11|DOUBLE|股息率(%)|

<a id="p130"></a>
## cn_tech_calc · ★技术指标(不复权)

文件 11；页脚行数合计 1,185,375（不等于去重样本数）；字节 149,718,441。目录：`cn_tech_calc/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|symbol|string|11/11|VARCHAR|标的代码|
|d|timestamp[us]|11/11|TIMESTAMP|日期|
|close|double|11/11|DOUBLE|收盘价|
|MA_5|double|11/11|DOUBLE|5 日均线|
|MA_10|double|11/11|DOUBLE|10 日均线|
|MA_20|double|11/11|DOUBLE|20 日均线|
|MA_30|double|11/11|DOUBLE|30 日均线|
|MA_60|double|11/11|DOUBLE|60 日均线|
|MACD_DIF|double|11/11|DOUBLE|MACD 的 DIF 线|
|MACD_DEA|double|11/11|DOUBLE|MACD 的 DEA 线|
|MACD|double|11/11|DOUBLE|MACD 柱|
|KDJ_K|double|11/11|DOUBLE|KDJ 的 K 值|
|KDJ_D|double|11/11|DOUBLE|KDJ 的 D 值|
|KDJ_J|double|11/11|DOUBLE|KDJ 的 J 值|
|RSI_6|double|11/11|DOUBLE|6 日 RSI|
|RSI_12|double|11/11|DOUBLE|12 日 RSI|
|RSI_24|double|11/11|DOUBLE|24 日 RSI|
|BOLL_MID|double|11/11|DOUBLE|布林线中轨|
|BOLL_UP|double|11/11|DOUBLE|布林线上轨|
|BOLL_DN|double|11/11|DOUBLE|布林线下轨|
|pct_chg|double|11/11|DOUBLE|涨跌幅|
|amplitude|double|11/11|DOUBLE|振幅|
|vol_ratio|double|11/11|DOUBLE|比率|

<a id="p131"></a>
## cn_theme_heat/em_concept_board · 东方财富概念题材板块排行(涨跌/换手/领涨·每日快照)

文件 1；页脚行数合计 49,869（不等于去重样本数）；字节 1,214,873。目录：`cn_theme_heat/em_concept_board/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|snap_date|string|1/1|VARCHAR|日期|
|rank|int64|1/1|BIGINT|排名|
|sector_name|string|1/1|VARCHAR|名称|
|sector_code|string|1/1|VARCHAR|代码|
|last_price|double|1/1|DOUBLE|最新价|
|change|double|1/1|DOUBLE|涨跌额|
|pct_chg|double|1/1|DOUBLE|涨跌幅|
|market_cap|int64|1/1|BIGINT|总市值|
|turnover_rate|double|1/1|DOUBLE|换手率|
|up_count|int64|1/1|BIGINT|上涨家数|
|down_count|int64|1/1|BIGINT|下跌家数|
|leading_stock|string|1/1|VARCHAR|领涨股|
|leading_stock_chg|double|1/1|DOUBLE|领涨股涨跌幅(%)|

<a id="p132"></a>
## cn_theme_heat/em_hot_detail · 东方财富个股人气值明细(新晋/铁杆粉丝·热门股每日快照)

文件 6；页脚行数合计 2,090,843（不等于去重样本数）；字节 12,231,220。目录：`cn_theme_heat/em_hot_detail/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|string|6/6|VARCHAR|交易日|
|rank|int64|6/6|BIGINT|排名|
|symbol|string|6/6|VARCHAR|标的代码|
|new_fans|double|6/6|DOUBLE|新晋粉丝占比|
|hardcore_fans|double|6/6|DOUBLE|铁杆粉丝占比|
|code|string|6/6|VARCHAR|标的代码|
|snap_date|string|6/6|VARCHAR|日期|

<a id="p133"></a>
## cn_theme_heat/em_hot_rank · 东方财富个股人气榜(每日Top100快照)

文件 1；页脚行数合计 10,347（不等于去重样本数）；字节 99,872。目录：`cn_theme_heat/em_hot_rank/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|snap_date|string|1/1|VARCHAR|日期|
|current_rank|int64|1/1|BIGINT|当前排名|
|symbol|string|1/1|VARCHAR|标的代码|
|name|string|1/1|VARCHAR|名称|
|last_price|double|1/1|DOUBLE|最新价|
|change|double|1/1|DOUBLE|涨跌额|
|pct_chg|double|1/1|DOUBLE|涨跌幅|

<a id="p134"></a>
## cn_theme_heat/em_hot_up · 东方财富人气飙升榜(每日Top100快照)

文件 1；页脚行数合计 10,300（不等于去重样本数）；字节 144,133。目录：`cn_theme_heat/em_hot_up/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|snap_date|string|1/1|VARCHAR|日期|
|rank_change|int64|1/1|BIGINT|排名变化|
|current_rank|int64|1/1|BIGINT|当前排名|
|symbol|string|1/1|VARCHAR|标的代码|
|name|string|1/1|VARCHAR|名称|
|last_price|double|1/1|DOUBLE|最新价|
|change|double|1/1|DOUBLE|涨跌额|
|pct_chg|double|1/1|DOUBLE|涨跌幅|

<a id="p135"></a>
## cn_theme_heat/em_keyword · 东方财富个股题材关键词热度(热门股每日快照)

文件 1；页脚行数合计 29,235（不等于去重样本数）；字节 154,283。目录：`cn_theme_heat/em_keyword/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|snap_time|string|1/1|VARCHAR|时间|
|symbol|string|1/1|VARCHAR|标的代码|
|concept_name|string|1/1|VARCHAR|名称|
|concept_code|string|1/1|VARCHAR|代码|
|heat|int64|1/1|BIGINT|人气值|
|snap_date|string|1/1|VARCHAR|日期|

<a id="p136"></a>
## cn_theme_heat/ths_concept · 同花顺概念板块名录(每日快照)

文件 1；页脚行数合计 38,939（不等于去重样本数）；字节 15,708。目录：`cn_theme_heat/ths_concept/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|snap_date|string|1/1|VARCHAR|日期|
|name|string|1/1|VARCHAR|名称|
|code|int64|1/1|BIGINT|标的代码|

<a id="p137"></a>
## cn_tick · A股逐笔成交(Tick)

文件 24；页脚行数合计 3,087,606,115（不等于去重样本数）；字节 9,837,150,517。目录：`cn_tick/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|code|string|24/24|VARCHAR|股票代码，六位数字，不含交易所后缀，如 600519|
|trade_date|date32[day]|24/24|DATE|交易日|
|seq|int32|24/24|INTEGER|当日该标的内的成交序号，自 0 递增。时间精度为分钟，分钟内成交先后顺序由本字段保留|
|t|string|24/24|VARCHAR|成交时间，格式 HH:MM，精度为分钟|
|price|double|24/24|DOUBLE|未复权成交价；A股为人民币元、沪市B股为美元、深市B股为港元。|
|volume|int64|24/24|BIGINT|整数手，1手=100股；源的整数精度可能不能表达不足一手的成交量。|
|bs|int8|24/24|TINYINT|成交方向标记：0主动买，1主动卖，2中性或买卖方向不明（竞价撮合也可能为2，不能单凭2判断交易时段）；5常见于盘后固定价格记录；8是数据源偶尔才发出的非成交标记（成交量为0），原样保留，仅供参考，请勿用于统计或分析，统计成交时排除bs=8即可。L2快照回补记录方向未知，标为2。|

<a id="p138"></a>
## cn_valuation_1d · 日级估值

文件 11；页脚行数合计 1,178,818（不等于去重样本数）；字节 291,195,809。目录：`cn_valuation_1d/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|trade_date|string|11/11|VARCHAR|交易日|
|symbol|string|11/11|VARCHAR|证券代码，如600519.XSHG；沪深京股票，历史覆盖依标的而异|
|close|double|11/11|DOUBLE|当日收盘价；A股为元/股，B股按交易市场报价币种|
|market_cap|double|11/11|DOUBLE|总市值；A股单位元|
|circulating_market_cap|double|11/11|DOUBLE|流通市值；A股单位元|
|total_shares|double|11/11|DOUBLE|总股本（股）|
|circulating_shares|double|11/11|DOUBLE|流通股本（股）|
|pe_ttm|double|11/11|DOUBLE|总市值÷归母净利润TTM（倍）|
|pe_static|double|11/11|DOUBLE|总市值÷最新一期累计归母净利润年化值（倍）|
|pb|double|11/11|DOUBLE|总市值÷最新一期归母净资产（倍）|
|ps_ttm|double|11/11|DOUBLE|总市值÷营业总收入TTM（倍）|
|PEG|double|11/11|DOUBLE|市盈率TTM÷最新一期累计归母净利润同比增长率（百分数）；利润非正、增长缺失或为0时为空|
|pcf|double|11/11|DOUBLE|总市值÷经营活动现金流净额TTM（倍）|
|pe_latest_yr|double|11/11|DOUBLE|市盈率(最新年报)（倍）|
|pe_annualized_q1|double|11/11|DOUBLE|市盈率(一季报年化)（倍）|
|pe_annualized_mid|double|11/11|DOUBLE|市盈率(中报年化)（倍）|
|pe_annualized_q3|double|11/11|DOUBLE|市盈率(三季报年化)（倍）|
|pe_ttm_excl_nonrecurring|double|11/11|DOUBLE|市盈率(TTM,扣非)（倍）|
|pe_latest_yr_excl_nonrec|double|11/11|DOUBLE|市盈率(最新年报,扣非)（倍）|
|pe_mrq_excl_nonrec|double|11/11|DOUBLE|总市值÷最新一期累计扣非归母净利润年化值（倍）|
|pe_annualized_q1_excl_nonrecurring|double|11/11|DOUBLE|市盈率(一季报年化,扣非)（倍）|
|pe_annualized_mid_excl_nonrec|double|11/11|DOUBLE|市盈率(中报年化,扣非)（倍）|
|pe_annualized_q3_excl_nonrec|double|11/11|DOUBLE|市盈率(三季报年化,扣非)（倍）|
|pb_lyr|double|11/11|DOUBLE|市净率(最新年报)（倍）|
|pb_excl_other_equity_lyr|double|11/11|DOUBLE|市净率(扣除其他权益工具,最新年报)（倍）|
|pb_excl_other_equity_mrq|double|11/11|DOUBLE|市净率(扣除其他权益工具,最新一期)（倍）|
|pcf_cash_flow|double|11/11|DOUBLE|总市值÷现金及现金等价物净增加额TTM（倍）|
|pcf_operating_cash_flow_1|double|11/11|DOUBLE|与pcf相同的经营现金流市现率字段（倍）|
|pcf_cash_flow_1|double|11/11|DOUBLE|与pcf_cash_flow相同的现金净流量市现率字段（倍）|
|ps_latest_yr|double|11/11|DOUBLE|市销率(最新年报)（倍）|
|ps_mrq|double|11/11|DOUBLE|总市值÷最新一期累计营业总收入年化值（倍）|
|ps_annualized_q1|double|11/11|DOUBLE|市销率(一季报年化)（倍）|
|ps_annualized_mid|double|11/11|DOUBLE|市销率(中报年化)（倍）|
|ps_annualized_q3|double|11/11|DOUBLE|市销率(三季报年化)（倍）|
|historical_peg_annual_growth|double|11/11|DOUBLE|市盈率TTM÷最近两份完整年报归母净利润同比增长率（百分数）|
|historical_peg_latest_period_growth|double|11/11|DOUBLE|与PEG相同的兼容字段，使用最新一期累计归母净利润同比增长率|
|historical_peg_q1_mul4_vs_last_year|double|11/11|DOUBLE|与PEG相同的兼容字段，使用最新一期累计归母净利润同比增长率|
|historical_peg_midyear_mul2_vs_last_year|double|11/11|DOUBLE|与PEG相同的兼容字段，使用最新一期累计归母净利润同比增长率|
|historical_peg_q3_mul4_div3_vs_last_year|double|11/11|DOUBLE|与PEG相同的兼容字段，使用最新一期累计归母净利润同比增长率|
|historical_peg_pe_ttm_cagr3|double|11/11|DOUBLE|与PEG相同的兼容字段，使用最新一期累计归母净利润同比增长率|
|historical_peg_pe_ttm_cagr3_1|double|11/11|DOUBLE|与PEG相同的兼容字段，使用最新一期累计归母净利润同比增长率|
|dividend_yield_ttm|double|11/11|DOUBLE|过去365日（不含起日、含当日）除息的每股税前现金合计÷当日收盘价×100，单位%|
|dividend_yield_lfy|double|11/11|DOUBLE|上一自然年内除息的每股税前现金合计÷当日收盘价×100，单位%|
|dividend_yield_lfy_status|string|11/11|VARCHAR|cash_dividend=有现金派息；no_cash_dividend=有明确未派现依据（数值0）；insufficient_history=计算区间的历史尚无法核实（NULL）；missing_dividend_data=分配金额、日期、计价或零派现依据不足（NULL）；missing_price=无有效收盘价（NULL）|
|dividend_yield_ttm_status|string|11/11|VARCHAR|cash_dividend=有现金派息；no_cash_dividend=有明确未派现依据（数值0）；insufficient_history=计算区间的历史尚无法核实（NULL）；missing_dividend_data=分配金额、日期、计价或零派现依据不足（NULL）；missing_price=无有效收盘价（NULL）|

<a id="p139"></a>
## cn_weekly · A股周线(不复权)

文件 11；页脚行数合计 251,918（不等于去重样本数）；字节 5,973,036。目录：`cn_weekly/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|11/11|BIGINT|时间戳|
|symbol|string|11/11|VARCHAR|标的代码|
|open|double|11/11|DOUBLE|开盘价|
|high|double|11/11|DOUBLE|最高价|
|low|double|11/11|DOUBLE|最低价|
|close|double|11/11|DOUBLE|收盘价|
|volume|double|11/11|DOUBLE|成交量|
|amount|double|11/11|DOUBLE|成交额|
|source|string|11/11|VARCHAR|数据来源|

<a id="p141"></a>
## imai_etf · 沪深基金每日份额（含ETF）

文件 11；页脚行数合计 329,510（不等于去重样本数）；字节 1,776,647。目录：`imai_etf/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|date|date32[day]|11/11|DATE|份额披露日期；非ETF记录可能仅在季末等时点披露，并非每个交易日都有记录|
|code|string|11/11|VARCHAR|源基金代码；保留历史特殊后缀（如!1），不得直接去后缀合并|
|name|string|11/11|VARCHAR|沪市保留原披露名称；深市按基金基础资料补简称，特殊历史代码按核验时期补名。不是统一的历史当天名称口径|
|exchange|string|11/11|VARCHAR|SSE=上海；SZSE=深圳|
|etf_type|string|11/11|VARCHAR|源类型原样保留：沪市为单市/跨市/跨境/其他；深市为ETF/LOF/SF（分级基金）/CEF等，空值不推断|
|shares|double|11/11|DOUBLE|源披露份额（份）；深市由万份乘10000换算。不同基金的总份额/场内口径和披露频率应分别核对|
|source|string|11/11|VARCHAR|sse_query=上交所份额接口；tushare_fund_share=基金份额接口。名称另关联基金资料及核验公告|

<a id="p168"></a>
## stocks_15m · A股15分钟线(含退市)

文件 24；页脚行数合计 18,984,264（不等于去重样本数）；字节 365,014,454。目录：`stocks_15m/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|24/24|BIGINT|时间戳|
|symbol|string|24/24|VARCHAR|标的代码|
|open|double|24/24|DOUBLE|开盘价|
|high|double|24/24|DOUBLE|最高价|
|low|double|24/24|DOUBLE|最低价|
|close|double|24/24|DOUBLE|收盘价|
|volume|double|24/24|DOUBLE|成交量|
|amount|double|24/24|DOUBLE|成交额|
|source|string|24/24|VARCHAR|数据来源|

<a id="p169"></a>
## stocks_1m · A股分钟(含退市)

文件 24；页脚行数合计 285,950,436（不等于去重样本数）；字节 3,907,759,537。目录：`stocks_1m/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|24/24|BIGINT|时间戳|
|symbol|string|24/24|VARCHAR|标的代码|
|open|double|24/24|DOUBLE|开盘价|
|high|double|24/24|DOUBLE|最高价|
|low|double|24/24|DOUBLE|最低价|
|close|double|24/24|DOUBLE|收盘价|
|volume|double|24/24|DOUBLE|成交量|
|amount|double|24/24|DOUBLE|成交额|
|source|string|24/24|VARCHAR|数据来源|
|ingested_at|int64|24/24|BIGINT|入库时间|

<a id="p170"></a>
## stocks_30m · A股30分钟线(含退市)

文件 24；页脚行数合计 9,492,132（不等于去重样本数）；字节 187,874,972。目录：`stocks_30m/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|24/24|BIGINT|时间戳|
|symbol|string|24/24|VARCHAR|标的代码|
|open|double|24/24|DOUBLE|开盘价|
|high|double|24/24|DOUBLE|最高价|
|low|double|24/24|DOUBLE|最低价|
|close|double|24/24|DOUBLE|收盘价|
|volume|double|24/24|DOUBLE|成交量|
|amount|double|24/24|DOUBLE|成交额|
|source|string|24/24|VARCHAR|数据来源|

<a id="p171"></a>
## stocks_5m · A股5分钟线(含退市)

文件 24；页脚行数合计 56,952,785（不等于去重样本数）；字节 1,030,858,077。目录：`stocks_5m/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|24/24|BIGINT|时间戳|
|symbol|string|24/24|VARCHAR|标的代码|
|open|double|24/24|DOUBLE|开盘价|
|high|double|24/24|DOUBLE|最高价|
|low|double|24/24|DOUBLE|最低价|
|close|double|24/24|DOUBLE|收盘价|
|volume|double|24/24|DOUBLE|成交量|
|amount|double|24/24|DOUBLE|成交额|
|source|string|24/24|VARCHAR|数据来源|

<a id="p172"></a>
## stocks_60m · A股60分钟线(含退市)

文件 24；页脚行数合计 4,746,068（不等于去重样本数）；字节 96,972,731。目录：`stocks_60m/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：2026-01, 2026-02, 2026-03, 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|ts|int64|24/24|BIGINT|时间戳|
|symbol|string|24/24|VARCHAR|标的代码|
|open|double|24/24|DOUBLE|开盘价|
|high|double|24/24|DOUBLE|最高价|
|low|double|24/24|DOUBLE|最低价|
|close|double|24/24|DOUBLE|收盘价|
|volume|double|24/24|DOUBLE|成交量|
|amount|double|24/24|DOUBLE|成交额|
|source|string|24/24|VARCHAR|数据来源|

<a id="p173"></a>
## trade_calendar · 交易日历(沪深/期货/港美股)

文件 1；页脚行数合计 106,778（不等于去重样本数）；字节 379,986。目录：`trade_calendar/full`。

按字段顺序和实际类型分组的分卷（文件名不是实际日期覆盖）：
- S1：all

|实际字段|Arrow 类型|出现分卷数|字典类型|交付字典说明（含已注明单位）|
|---|---|---:|---|---|
|exchange|string|1/1|VARCHAR|交易所代码:SSE 上交所 / SZSE 深交所 / CFFEX 中金所 / SHFE 上期所 / DCE 大商所 / CZCE 郑商所 / INE 上海国际能源交易中心 / GFEX 广期所 / HKEX 港交所 / US 美股(纽交所、纳斯达克)|
|exchange_name|string|1/1|VARCHAR|交易所中文名|
|cal_date|date32[day]|1/1|DATE|日期(每个自然日一行,含周末与节假日)|
|is_open|int8|1/1|TINYINT|1 = 开市,0 = 休市|
|pretrade_date|date32[day]|1/1|DATE|上一交易日:早于该日的最近一个开市日|
|nexttrade_date|date32[day]|1/1|DATE|下一交易日:晚于该日的最近一个开市日(超出已排日历时为空)|
|confirmed|bool|1/1|BOOLEAN|该日开休市是否已由官方公布;内地未来年份在国务院年度放假通知发布前为 false|
