# QDC 逐表索引

官方字典日期：2026-11-18。源文件 SHA-256：`c7a2b244931988b8f677945627e990079bd9828a94fb05b65419f0b86a001f1d`。
字段按表计数，跨表同名不合并。年份、更新和交付均为数据集级标注，不是每张子表的覆盖保证。未列不等于无数据。

|分组|数据集|表项|字段条目|无字段说明|
|---|---:|---:|---:|---:|
|[A股](fields-01.md)|73|138|4158|1988|
|[期货](fields-02.md)|8|16|193|1|
|[港美股](fields-03.md)|7|12|140|1|
|[国际/外汇](fields-04.md)|5|5|42|0|
|[数字货币](fields-05.md)|1|6|66|0|
|[新闻](fields-06.md)|5|14|167|0|
|[宏观/另类/稀缺](fields-07.md)|12|42|404|13|
|**合计**|111|233|5170|2003|

## 逐表选型

|官方分组|数据集|表名（点击查字段）|官方目录键|周期|覆盖年份|更新频率|交付|字段数|
|---|---|---|---|---|---|---|---|---:|
| A股 | A股逐笔成交(Tick) | [A股逐笔成交(Tick)](fields-01.md#t1) | cn_tick | 逐笔 | 2000~至今 | 日更，交易日收盘后入库 | 下载器 | 7 |
| A股 | A股分钟(含退市) | [A股分钟(含退市)](fields-01.md#t2) | stocks_1m | 1分钟 | 1999~至今 | 日更 | 下载器 | 10 |
| A股 | A股5分钟线(含退市) | [A股5分钟线(含退市)](fields-01.md#t3) | stocks_5m | 5分钟 | 1999~至今 | 日更 | 下载器 | 9 |
| A股 | A股15分钟线(含退市) | [A股15分钟线(含退市)](fields-01.md#t4) | stocks_15m | 15分钟 | 1999~至今 | 日更 | 下载器 | 9 |
| A股 | A股30分钟线(含退市) | [A股30分钟线(含退市)](fields-01.md#t5) | stocks_30m | 30分钟 | 1999~至今 | 日更 | 下载器 | 9 |
| A股 | A股60分钟线(含退市) | [A股60分钟线(含退市)](fields-01.md#t6) | stocks_60m | 60分钟 | 1999~至今 | 日更 | 下载器 | 9 |
| A股 | A股日线(不复权) | [A股日线(不复权)](fields-01.md#t7) | cn_daily_full | 日 | 2001~至今 | 日更 | 下载器 | 9 |
| A股 | A股周线(不复权) | [A股周线(不复权)](fields-01.md#t8) | cn_weekly | 周 | 2001~至今 | 日更 | 下载器 | 9 |
| A股 | A股月线(不复权) | [A股月线(不复权)](fields-01.md#t9) | cn_monthly | 月 | 2001~至今 | 日更 | 下载器 | 9 |
| A股 | 指数分钟 | [指数分钟](fields-01.md#t10) | cn_index_1m | 1分钟 | 2000~至今 | 日更 | 下载器 | 9 |
| A股 | 指数5分钟线 | [指数5分钟线](fields-01.md#t11) | cn_index_5m | 5分钟 | 2000~至今 | 日更 | 下载器 | 9 |
| A股 | 指数15分钟线 | [指数15分钟线](fields-01.md#t12) | cn_index_15m | 15分钟 | 2000~至今 | 日更 | 下载器 | 9 |
| A股 | 指数30分钟线 | [指数30分钟线](fields-01.md#t13) | cn_index_30m | 30分钟 | 2000~至今 | 日更 | 下载器 | 9 |
| A股 | 指数60分钟线 | [指数60分钟线](fields-01.md#t14) | cn_index_60m | 60分钟 | 2000~至今 | 日更 | 下载器 | 9 |
| A股 | 指数日线 | [指数日线](fields-01.md#t15) | cn_index_1d | 日 | 2005~至今 | 日更 | 下载器 | 9 |
| A股 | 指数周线 | [指数周线](fields-01.md#t16) | cn_index_weekly | 周 | 2005~至今 | 日更 | 下载器 | 9 |
| A股 | 指数月线 | [指数月线](fields-01.md#t17) | cn_index_monthly | 月 | 2005~至今 | 日更 | 下载器 | 9 |
| A股 | ETF逐笔成交(Tick) | [ETF逐笔成交(Tick)](fields-01.md#t18) | cn_etf_tick | 逐笔 | 2005~至今 | 日更，交易日收盘后入库 | 下载器 | 7 |
| A股 | ETF分钟 | [ETF分钟](fields-01.md#t19) | cn_etf_1m | 1分钟 | 2005~至今 | 日更 | 下载器 | 9 |
| A股 | ETF5分钟线 | [ETF5分钟线](fields-01.md#t20) | cn_etf_5m | 5分钟 | 2005~至今 | 日更 | 下载器 | 9 |
| A股 | ETF15分钟线 | [ETF15分钟线](fields-01.md#t21) | cn_etf_15m | 15分钟 | 2005~至今 | 日更 | 下载器 | 9 |
| A股 | ETF30分钟线 | [ETF30分钟线](fields-01.md#t22) | cn_etf_30m | 30分钟 | 2005~至今 | 日更 | 下载器 | 9 |
| A股 | ETF60分钟线 | [ETF60分钟线](fields-01.md#t23) | cn_etf_60m | 60分钟 | 2005~至今 | 日更 | 下载器 | 9 |
| A股 | ETF日线 | [ETF日线](fields-01.md#t24) | cn_etf_1d | 日 | 2005~至今 | 日更 | 下载器 | 9 |
| A股 | ETF周线 | [ETF周线](fields-01.md#t25) | cn_etf_weekly | 周 | 2005~至今 | 日更 | 下载器 | 9 |
| A股 | ETF月线 | [ETF月线](fields-01.md#t26) | cn_etf_monthly | 月 | 2005~至今 | 日更 | 下载器 | 9 |
| A股 | 可转债逐笔成交(Tick) | [可转债逐笔成交(Tick)](fields-01.md#t27) | cn_cb_tick | 逐笔 | 2018~至今 | 日更，交易日收盘后入库 | 下载器 | 7 |
| A股 | 复权因子 | [复权因子](fields-01.md#t28) | cn_adj_factor | 未列 | 1990~至今 | 日更 | 下载器 | 3 |
| A股 | 券商评级与目标价 | [券商评级/目标价(巨潮·报告级)](fields-01.md#t29) | cn_analyst_rating/cninfo_rating_obs | 未列 | 2005~至今 | 日更 | 下载器 | 14 |
| A股 | 券商评级与目标价 | [研报快评·盈利预测(EPS/PE/ROE/目标价·tushare)](fields-01.md#t30) | cn_analyst_rating/report_rc | 未列 | 2005~至今 | 日更 | 下载器 | 21 |
| A股 | 集合竞价 | [集合竞价](fields-01.md#t31) | cn_auction_1d | 未列 | 2010~至今 | 日更 | 下载器 | 15 |
| A股 | 大宗交易 | [大宗交易](fields-01.md#t32) | cn_block_trade | 未列 | 2016~至今 | 日更 | 下载器 | 12 |
| A股 | 板块(行业/概念/地域) | [板块指数行情(行业+概念·通达信)](fields-01.md#t33) | cn_board/cn_board_index_tdx | 未列 | 1996~至今 | 日更 | 下载器 | 8 |
| A股 | 板块(行业/概念/地域) | [板块资金流(当日快照)](fields-01.md#t34) | cn_board/cn_board_moneyflow | 未列 | 1996~至今 | 日更 | 下载器 | 18 |
| A股 | 板块(行业/概念/地域) | [板块名单(行业/概念/地域)](fields-01.md#t35) | cn_board/cn_board_list | 未列 | 1996~至今 | 日更 | 下载器 | 14 |
| A股 | 板块(行业/概念/地域) | [板块成分股(概念+行业·每日快照·含历史推定补齐)](fields-01.md#t36) | cn_board/cn_board_member | 未列 | 1996~至今 | 日更 | 下载器 | 5 |
| A股 | 板块(行业/概念/地域) | [板块指数行情(同花顺)](fields-01.md#t37) | cn_board/cn_board_index_ths | 未列 | 1996~至今 | 日更 | 下载器 | 10 |
| A股 | 板块(行业/概念/地域) | [同花顺·板块列表](fields-01.md#t38) | cn_board/ths_index | 未列 | 1996~至今 | 日更 | 下载器 | 6 |
| A股 | 板块(行业/概念/地域) | [同花顺·板块指数日线(全部板块)](fields-01.md#t39) | cn_board/ths_daily | 未列 | 1996~至今 | 日更 | 下载器 | 12 |
| A股 | 板块(行业/概念/地域) | [同花顺·板块成分(当前快照)](fields-01.md#t40) | cn_board/ths_member | 未列 | 1996~至今 | 日更 | 下载器 | 3 |
| A股 | 板块(行业/概念/地域) | [同花顺·行业板块资金流](fields-01.md#t41) | cn_board/ths_moneyflow_ind | 未列 | 1996~至今 | 日更 | 下载器 | 12 |
| A股 | 板块(行业/概念/地域) | [同花顺·概念板块资金流](fields-01.md#t42) | cn_board/ths_moneyflow_cnt | 未列 | 1996~至今 | 日更 | 下载器 | 12 |
| A股 | 板块(行业/概念/地域) | [同花顺·人气榜](fields-01.md#t43) | cn_board/ths_hot | 未列 | 1996~至今 | 日更 | 下载器 | 11 |
| A股 | 板块(行业/概念/地域) | [东财·板块列表(逐日)](fields-01.md#t44) | cn_board/dc_index | 未列 | 1996~至今 | 日更 | 下载器 | 13 |
| A股 | 板块(行业/概念/地域) | [东财·板块指数日线](fields-01.md#t45) | cn_board/dc_daily | 未列 | 1996~至今 | 日更 | 下载器 | 13 |
| A股 | 板块(行业/概念/地域) | [东财·板块成分(逐日历史·含历史推定补齐)](fields-01.md#t46) | cn_board/dc_member | 未列 | 1996~至今 | 日更 | 下载器 | 4 |
| A股 | 板块(行业/概念/地域) | [东财·人气榜](fields-01.md#t47) | cn_board/dc_hot | 未列 | 1996~至今 | 日更 | 下载器 | 8 |
| A股 | 板块(行业/概念/地域) | [东财·大盘资金流](fields-01.md#t48) | cn_board/moneyflow_mkt_dc | 未列 | 1996~至今 | 日更 | 下载器 | 15 |
| A股 | 板块(行业/概念/地域) | [通达信·板块列表(逐日)](fields-01.md#t49) | cn_board/tdx_index | 未列 | 1996~至今 | 日更 | 下载器 | 9 |
| A股 | 板块(行业/概念/地域) | [通达信·板块成分(逐日历史)](fields-01.md#t50) | cn_board/tdx_member | 未列 | 1996~至今 | 日更 | 下载器 | 4 |
| A股 | 可转债日线 | [可转债日线](fields-01.md#t51) | cn_cb_1d | 未列 | 2010~至今 | 日更 | 下载器 | 9 |
| A股 | 可转债分钟 | [可转债分钟](fields-01.md#t52) | cn_cb_1m | 未列 | 2010~至今 | 日更 | 下载器 | 9 |
| A股 | 可转债复权因子 | [可转债复权因子(付息除息)](fields-01.md#t53) | cn_cb_adj/adj_factor | 未列 | 2005~至今 | 日更 | 下载器 | 3 |
| A股 | 可转债复权因子 | [可转债付息除息事件](fields-01.md#t54) | cn_cb_adj/coupon_events | 未列 | 2005~至今 | 日更 | 下载器 | 8 |
| A股 | 筹码分布与胜率 | [每日筹码胜率与成本分位](fields-01.md#t55) | cn_chips/cyq_perf | 未列 | 2018~至今 | 日更 | 下载器 | 11 |
| A股 | 筹码分布与胜率 | [每日筹码分布(逐价位)](fields-01.md#t56) | cn_chips/cyq_chips | 未列 | 2018~至今 | 日更 | 下载器 | 4 |
| A股 | 分红送配 | [分红送配](fields-01.md#t57) | cn_dividend | 未列 | 1991~至今 | 日更 | 下载器 | 13 |
| A股 | 业绩快报·预告·披露预约表 | [业绩快报(首次披露版·公告日)](fields-01.md#t58) | cn_earnings/express | 未列 | 1990~至今 | 日更 | 下载器 | 17 |
| A股 | 业绩快报·预告·披露预约表 | [业绩快报逐次披露记录(每次披露一行)](fields-01.md#t59) | cn_earnings/express_revisions | 未列 | 1990~至今 | 日更 | 下载器 | 14 |
| A股 | 业绩快报·预告·披露预约表 | [业绩预告(季节性·公告日)](fields-01.md#t60) | cn_earnings/preann | 未列 | 1990~至今 | 日更 | 下载器 | 12 |
| A股 | 业绩快报·预告·披露预约表 | [财报披露预约时间表(前瞻·日更作业)](fields-01.md#t61) | cn_earnings/schedule | 未列 | 1990~至今 | 日更 | 下载器 | 9 |
| A股 | 回购/增减持/质押 | [股份回购事件](fields-01.md#t62) | cn_equity_events/buyback | 未列 | 1994~至今 | 日更 | 下载器 | 19 |
| A股 | 回购/增减持/质押 | [重要股东增减持](fields-01.md#t63) | cn_equity_events/holder_change | 未列 | 1994~至今 | 日更 | 下载器 | 17 |
| A股 | 回购/增减持/质押 | [股权质押](fields-01.md#t64) | cn_equity_events/pledge | 未列 | 1994~至今 | 日更 | 下载器 | 14 |
| A股 | 回购/增减持/质押 | [股份回购·逐次公告进度(tushare)](fields-01.md#t65) | cn_equity_events/repurchase | 未列 | 1994~至今 | 日更 | 下载器 | 9 |
| A股 | 回购/增减持/质押 | [股东增减持·逐笔公告(tushare)](fields-01.md#t66) | cn_equity_events/stk_holdertrade | 未列 | 1994~至今 | 日更 | 下载器 | 11 |
| A股 | ★一致性预期 | [时点版日频面板(回测首选)](fields-01.md#t67) | cn_estimates/consensus_pit_daily | 未列 | 2005~至今 | 日更 | 下载器 | 25 |
| A股 | ★一致性预期 | [时点版 EPS 预测事件(报告级)](fields-01.md#t68) | cn_estimates/eps_pit_events | 未列 | 2005~至今 | 日更 | 下载器 | 19 |
| A股 | ★一致性预期 | [时点版评级与目标价事件(报告级)](fields-01.md#t69) | cn_estimates/rating_pit_events | 未列 | 2005~至今 | 日更 | 下载器 | 13 |
| A股 | ★一致性预期 | [送转股本口径表](fields-01.md#t70) | cn_estimates/pit_share_basis | 未列 | 2005~至今 | 日更 | 下载器 | 5 |
| A股 | ★一致性预期 | [年度汇总表(查询与截面研究)](fields-01.md#t71) | cn_estimates/consensus | 未列 | 2005~至今 | 日更 | 下载器 | 20 |
| A股 | ETF复权因子与份额折算 | [ETF复权因子(除权事件驱动,含份额折算)](fields-01.md#t72) | cn_etf_adj/adj_factor | 未列 | 2006~至今 | 日更 | 下载器 | 3 |
| A股 | ETF复权因子与份额折算 | [ETF份额折算事件(拆分/合并,含拆好的当日净申赎)](fields-01.md#t73) | cn_etf_adj/split_events | 未列 | 2006~至今 | 日更 | 下载器 | 13 |
| A股 | ETF基金净值 | [ETF基金净值](fields-01.md#t74) | cn_etf_nav/nav | 日 | 2004~当期 | 日更 | 下载器 | 7 |
| A股 | ETF基金净值 | [ETF货币基金收益(万份收益/七日年化)](fields-01.md#t75) | cn_etf_nav/money_yield | 日 | 2004~当期 | 日更 | 下载器 | 6 |
| A股 | ETF申赎清单(PCF) | [ETF申赎清单(PCF)](fields-01.md#t76) | cn_etf_pcf | 日 | 2005~至今 | 日更 | 下载器 | 23 |
| A股 | ★每日技术因子(不复权+后复权) | [★每日技术因子(不复权+后复权)](fields-01.md#t77) | cn_factor_daily | 未列 | 2018~至今 | 日更 | 下载器 | 183 |
| A股 | 财务三表(含退市) | [利润表(统一·同花顺)](fields-01.md#t78) | cn_fin_statements/income | 未列 | 2001~至今 | 日更 | 下载器 | 281 |
| A股 | 财务三表(含退市) | [资产负债表(统一·同花顺)](fields-01.md#t79) | cn_fin_statements/balance | 未列 | 2001~至今 | 日更 | 下载器 | 431 |
| A股 | 财务三表(含退市) | [现金流量表(统一·同花顺)](fields-01.md#t80) | cn_fin_statements/cashflow | 未列 | 2001~至今 | 日更 | 下载器 | 473 |
| A股 | 财务三表(含退市) | [利润表(单季/调整·统一)](fields-01.md#t81) | cn_fin_statements/income_rev | 未列 | 2001~至今 | 日更 | 下载器 | 282 |
| A股 | 财务三表(含退市) | [利润表(退市公司·统一)](fields-01.md#t82) | cn_fin_statements/income_delisted | 未列 | 2001~至今 | 日更 | 下载器 | 285 |
| A股 | 财务三表(含退市) | [资产负债表(退市公司·统一)](fields-01.md#t83) | cn_fin_statements/balance_delisted | 未列 | 2001~至今 | 日更 | 下载器 | 373 |
| A股 | 财务三表(含退市) | [现金流量表(退市公司·统一)](fields-01.md#t84) | cn_fin_statements/cashflow_delisted | 未列 | 2001~至今 | 日更 | 下载器 | 277 |
| A股 | A股财务指标 | [A股财务指标](fields-01.md#t85) | cn_financial_indicator | 未列 | 1990~至今 | 日更 | 下载器 | 141 |
| A股 | 股本结构(流通/总股本) | [股本结构(流通/总股本)](fields-01.md#t86) | cn_float_shares | 未列 | 2001~至今 | 日更 | 下载器 | 7 |
| A股 | 基金重仓持仓 | [基金重仓-个股汇总(持有基金家数/持股变化·季度)](fields-01.md#t87) | cn_fund_holdings/stock_fund_summary | 未列 | 2010~至今 | 日更 | 下载器 | 11 |
| A股 | 基金重仓持仓 | [基金持仓明细(单基金×重仓股·季度)](fields-01.md#t88) | cn_fund_holdings/fund_portfolio | 未列 | 2010~至今 | 日更 | 下载器 | 8 |
| A股 | 公司治理与机构调研 | [上市公司管理层](fields-01.md#t89) | cn_governance/stk_managers | 未列 | 1989~至今 | 日更 | 下载器 | 11 |
| A股 | 公司治理与机构调研 | [管理层薪酬与持股](fields-01.md#t90) | cn_governance/stk_rewards | 未列 | 1989~至今 | 日更 | 下载器 | 7 |
| A股 | 公司治理与机构调研 | [IPO 新股](fields-01.md#t91) | cn_governance/new_share | 未列 | 1989~至今 | 日更 | 下载器 | 12 |
| A股 | 公司治理与机构调研 | [机构调研](fields-01.md#t92) | cn_governance/stk_surv | 未列 | 1989~至今 | 日更 | 下载器 | 9 |
| A股 | 公司治理与机构调研 | [券商月度金股](fields-01.md#t93) | cn_governance/broker_recommend | 未列 | 1989~至今 | 日更 | 下载器 | 4 |
| A股 | 公司治理与机构调研 | [上市及原发行记录关联（含特殊上市与历史代码）](fields-01.md#t94) | cn_governance/listing_identity | 未列 | 1989~至今 | 日更 | 下载器 | 14 |
| A股 | 股东户数 | [股东户数](fields-01.md#t95) | cn_holder_num | 未列 | 1992~至今 | 日更 | 下载器 | 15 |
| A股 | 沪深港通资金流向 | [沪深港通持股明细(北向持 A 股 / 南向持港股,股 × 日)](fields-01.md#t96) | cn_hsgt/hk_hold | 未列 | 2014~至今 | 日更 | 下载器 | 6 |
| A股 | 沪深港通资金流向 | [沪深港通每日资金(日)](fields-01.md#t97) | cn_hsgt/moneyflow_hsgt | 未列 | 2014~至今 | 日更 | 下载器 | 7 |
| A股 | 指数成分 | [指数成分](fields-01.md#t98) | cn_index_cons | 未列 | 当期 | 日更 | 下载器 | 10 |
| A股 | 行业分类 | [行业分类](fields-01.md#t99) | cn_industry_tdx | 未列 | 当期 | 日更 | 下载器 | 12 |
| A股 | 龙虎榜 | [龙虎榜每日明细](fields-01.md#t100) | cn_lhb/detail | 未列 | 2016~至今 | 日更 | 下载器 | 13 |
| A股 | 龙虎榜 | [龙虎榜营业部席位明细](fields-01.md#t101) | cn_lhb/seat_detail | 未列 | 2016~至今 | 日更 | 下载器 | 12 |
| A股 | 涨跌停标记 | [每日真实涨跌停价格](fields-01.md#t102) | cn_limit_flag/limits | 未列 | 2010~至今 | 日更 | 下载器 | 11 |
| A股 | 涨跌停标记 | [每日收盘及盘中触及状态](fields-01.md#t103) | cn_limit_flag/status | 未列 | 2010~至今 | 日更 | 下载器 | 9 |
| A股 | 涨跌停标记 | [收盘涨跌停事件标记](fields-01.md#t104) | cn_limit_flag/flag | 未列 | 2010~至今 | 日更 | 下载器 | 5 |
| A股 | 打板情绪(开盘啦·游资) | [开盘啦·涨停打板清单](fields-01.md#t105) | cn_limit_sentiment/kpl_list | 未列 | 2020~至今 | 日更 | 下载器 | 15 |
| A股 | 打板情绪(开盘啦·游资) | [开盘啦·题材概念](fields-01.md#t106) | cn_limit_sentiment/kpl_concept | 未列 | 2020~至今 | 日更 | 下载器 | 5 |
| A股 | 打板情绪(开盘啦·游资) | [游资名录](fields-01.md#t107) | cn_limit_sentiment/hm_list | 未列 | 2020~至今 | 日更 | 下载器 | 3 |
| A股 | 打板情绪(开盘啦·游资) | [游资每日交易明细](fields-01.md#t108) | cn_limit_sentiment/hm_detail | 未列 | 2020~至今 | 日更 | 下载器 | 8 |
| A股 | 打板情绪(开盘啦·游资) | [开盘啦题材历史成分](fields-01.md#t109) | cn_limit_sentiment/kpl_concept_cons | 未列 | 2020~至今 | 日更 | 下载器 | 7 |
| A股 | 涨停板 | [涨停板](fields-01.md#t110) | cn_limitupdown_1d | 未列 | 2018~至今 | 日更 | 下载器 | 24 |
| A股 | 主力资金流(五档) | [主力资金流(五档)](fields-01.md#t111) | cn_mainflow_1d | 未列 | 2012~至今 | 日更 | 下载器 | 15 |
| A股 | 融资融券明细 | [融资融券明细(逐股每日)](fields-01.md#t112) | cn_margin/margin_detail | 未列 | 2010~至今 | 日更 | 下载器 | 12 |
| A股 | 融资融券明细 | [融资融券交易汇总(按交易所·每日·tushare)](fields-01.md#t113) | cn_margin/margin | 未列 | 2010~至今 | 日更 | 下载器 | 9 |
| A股 | ETF期权日线(含希腊字母) | [ETF期权日线(含希腊字母)](fields-01.md#t114) | cn_opt_etf_1d | 未列 | 2015~至今 | 日更 | 下载器 | 24 |
| A股 | 股指期权日线 | [股指期权日线](fields-01.md#t115) | cn_opt_index_1d | 未列 | 2019~至今 | 日更 | 下载器 | 22 |
| A股 | 限售解禁 | [限售解禁明细(前瞻日程)](fields-01.md#t116) | cn_restricted_release/restricted | 未列 | 2010~至今 | 日更 | 下载器 | 12 |
| A股 | 限售解禁 | [限售解禁·逐股东明细(tushare,含未来一年解禁日程)](fields-01.md#t117) | cn_restricted_release/share_float | 未列 | 2010~至今 | 日更 | 下载器 | 7 |
| A股 | 主营构成/营收分部 | [主营构成/营收分部](fields-01.md#t118) | cn_revenue_segment | 未列 | 2000~至今 | 日更 | 下载器 | 11 |
| A股 | ST戴帽摘帽区间 | [ST戴帽摘帽区间](fields-01.md#t119) | cn_st | 未列 | 2005~至今 | 日更 | 下载器 | 4 |
| A股 | 停复牌记录 | [停复牌记录](fields-01.md#t120) | cn_suspend | 未列 | 2005~至今 | 日更 | 下载器 | 4 |
| A股 | 申万行业指数(行情+估值+成分) | [申万行业指数日行情(524个指数:一级31/二级131/三级336/市场表征9/风格17)](fields-01.md#t121) | cn_sw_index/index_daily | 未列 | 1999~至今 | 日更 | 下载器 | 12 |
| A股 | 申万行业指数(行情+估值+成分) | [申万行业指数日频估值(市盈率/市净率/股息率/换手率/流通市值/成交额占比)](fields-01.md#t122) | cn_sw_index/index_valuation | 未列 | 1999~至今 | 日更 | 下载器 | 15 |
| A股 | 申万行业指数(行情+估值+成分) | [申万指数成分股快照(逐次累积·只在成分变动时追加新快照)](fields-01.md#t123) | cn_sw_index/index_member | 未列 | 1999~至今 | 日更 | 下载器 | 9 |
| A股 | 申万行业指数(行情+估值+成分) | [申万指数名录与层级(三级→二级→一级的从属关系)](fields-01.md#t124) | cn_sw_index/index_info | 未列 | 1999~至今 | 日更 | 下载器 | 7 |
| A股 | 申万行业指数(行情+估值+成分) | [申万行业成分历史变迁(带入选日期+剔除日期·可还原任意时点成分)](fields-01.md#t125) | cn_sw_index/index_member_history | 未列 | 1999~至今 | 日更 | 下载器 | 12 |
| A股 | ★技术指标(不复权) | [★技术指标(不复权)](fields-01.md#t126) | cn_tech_calc | 未列 | 2001~至今 | 日更 | 下载器 | 23 |
| A股 | 题材热度多源 | [东方财富个股人气榜(每日Top100快照)](fields-01.md#t127) | cn_theme_heat/em_hot_rank | 未列 | 2026~至今 | 日更 | 下载器 | 7 |
| A股 | 题材热度多源 | [东方财富人气飙升榜(每日Top100快照)](fields-01.md#t128) | cn_theme_heat/em_hot_up | 未列 | 2026~至今 | 日更 | 下载器 | 8 |
| A股 | 题材热度多源 | [东方财富个股题材关键词热度(热门股每日快照)](fields-01.md#t129) | cn_theme_heat/em_keyword | 未列 | 2026~至今 | 日更 | 下载器 | 6 |
| A股 | 题材热度多源 | [同花顺概念板块名录(每日快照)](fields-01.md#t130) | cn_theme_heat/ths_concept | 未列 | 2026~至今 | 日更 | 下载器 | 3 |
| A股 | 题材热度多源 | [东方财富个股人气值明细(新晋/铁杆粉丝·热门股每日快照)](fields-01.md#t131) | cn_theme_heat/em_hot_detail | 未列 | 2026~至今 | 日更 | 下载器 | 7 |
| A股 | 题材热度多源 | [东方财富概念题材板块排行(涨跌/换手/领涨·每日快照)](fields-01.md#t132) | cn_theme_heat/em_concept_board | 未列 | 2026~至今 | 日更 | 下载器 | 13 |
| A股 | 10档逐笔 Tick L2(网盘5T) · A股逐笔十档行情 | [10档逐笔 Tick L2(网盘5T) · A股逐笔十档行情](fields-01.md#t133) | cn_tick_l2 | 逐笔 | 2017~至今 | 未列 | 网盘 | 66 |
| A股 | 十大股东 | [十大股东](fields-01.md#t134) | cn_top_holders/top10 | 未列 | 2016~至今 | 日更 | 下载器 | 14 |
| A股 | 十大股东 | [十大流通股东](fields-01.md#t135) | cn_top_holders/free_top10 | 未列 | 2016~至今 | 日更 | 下载器 | 13 |
| A股 | 日级估值 | [日级估值](fields-01.md#t136) | cn_valuation_1d | 未列 | 2000~至今 | 日更 | 下载器 | 45 |
| A股 | 沪深基金每日份额（含ETF） | [沪深基金每日份额（含ETF）](fields-01.md#t137) | imai_etf | 日 | 2012~当期 | 交易日日更；各品种披露频率不同 | 下载器 | 7 |
| A股 | 交易日历(沪深/期货/港美股) | [交易日历(沪深/期货/港美股)](fields-01.md#t138) | trade_calendar | 未列 | 1990~至今 | 日更 | 下载器 | 7 |
| 期货 | 期货日线/主连 | [期货日线](fields-02.md#t139) | cn_futures_1d/bars | 未列 | 2003~至今 | 日更 | 下载器 | 13 |
| 期货 | 期货日线/主连 | [期货主力连续(新浪·不复权·代码 XX0)](fields-02.md#t140) | cn_futures_1d/main_cont | 未列 | 2003~至今 | 日更 | 下载器 | 11 |
| 期货 | 期货分钟/主力映射 | [期货分钟线](fields-02.md#t141) | cn_futures_1m/bars | 未列 | 2001~至今 | 日更 | 下载器 | 10 |
| 期货 | 期货分钟/主力映射 | [期货主力合约映射](fields-02.md#t142) | cn_futures_1m/main_map | 未列 | 2001~至今 | 日更 | 下载器 | 3 |
| 期货 | 合约规则/持仓/结算 | [期货合约清单(上新/到期·生命周期)](fields-02.md#t143) | cn_futures_aux/contract | 未列 | 1995~至今 | 日更 | 下载器 | 20 |
| 期货 | 合约规则/持仓/结算 | [期货会员持仓排名](fields-02.md#t144) | cn_futures_aux/holdrank_unified | 未列 | 1995~至今 | 日更 | 下载器 | 15 |
| 期货 | 合约规则/持仓/结算 | [期货涨跌停/保证金规则](fields-02.md#t145) | cn_futures_aux/limit_rule | 未列 | 1995~至今 | 日更 | 下载器 | 11 |
| 期货 | 合约规则/持仓/结算 | [期货结算价/合约参数](fields-02.md#t146) | cn_futures_aux/settle_unified | 未列 | 1995~至今 | 日更 | 下载器 | 36 |
| 期货 | 仓单库存日报 | [仓单库存日报](fields-02.md#t147) | cn_futures_inventory | 未列 | 2025~至今 | 日更 | 下载器 | 4 |
| 期货 | 四所注册仓单日报 | [四所注册仓单日报](fields-02.md#t148) | cn_futures_receipt | 未列 | 2026~至今 | 日更 | 下载器 | 11 |
| 期货 | 期货主力连续Tick | [期货主力连续Tick](fields-02.md#t149) | cn_futures_tick | 未列 | 2011~至今 | 日更 | 下载器 | 12 |
| 期货 | 商品期权日线 | [商品期权逐合约日线](fields-02.md#t150) | cn_opt_commodity_1d/bars | 未列 | 2017~至今 | 日更 | 下载器 | 15 |
| 期货 | 商品期权日线 | [官方逐合约隐含波动率](fields-02.md#t151) | cn_opt_commodity_1d/official_contract_iv | 未列 | 2017~至今 | 日更 | 下载器 | 5 |
| 期货 | 商品期权日线 | [黄金期权官方月份波动率](fields-02.md#t152) | cn_opt_commodity_1d/gold_monthly_iv | 未列 | 2017~至今 | 日更 | 下载器 | 5 |
| 期货 | 现货价与基差(58品种) | [商品现货价与基差(58品种·近月/主力·CMES)](fields-02.md#t153) | cn_spot_basis/cmes_spot | 未列 | 2013~至今 | 日更 | 下载器 | 11 |
| 期货 | 现货价与基差(58品种) | [现货基差](fields-02.md#t154) | cn_spot_basis/bars | 未列 | 2013~至今 | 日更 | 下载器 | 11 |
| 港美股 | 港股中央结算持股 | [港股中央结算持股(逐股逐日)](fields-03.md#t155) | cn_hk_ccass/ccass_hold | 未列 | 2021~至今 | 日更 | 下载器 | 6 |
| 港美股 | 港股中央结算持股 | [港股列表](fields-03.md#t156) | cn_hk_ccass/hk_basic | 未列 | 2021~至今 | 日更 | 下载器 | 12 |
| 港美股 | 港股1分钟 | [港股1分钟](fields-03.md#t157) | hk_1m | 1分钟 | 2011~至今 | 日更,交易日收市后入库(约 16:30) | 下载器 | 8 |
| 港美股 | 港股日线 | [港股日线](fields-03.md#t158) | hk_daily | 未列 | 1998~至今 | 日更 | 下载器 | 12 |
| 港美股 | 港股财报三表 | [港股财报三表](fields-03.md#t159) | hk_fin_statements | 未列 | 1996~至今 | 日更 | 下载器 | 10 |
| 港美股 | 港股指数日线 | [港股指数日线](fields-03.md#t160) | hk_index_1d | 未列 | 1993~至今 | 日更,交易日收市后入库(约 16:40) | 下载器 | 9 |
| 港美股 | 美股财报·基本面·比率 | [美股财报数值(SEC XBRL facts)](fields-03.md#t161) | us_fundamentals/facts | 未列 | 1990~至今 | 日更 | 下载器 | 7 |
| 港美股 | 美股财报·基本面·比率 | [美股财报申报(SEC submissions)](fields-03.md#t162) | us_fundamentals/sub | 未列 | 1990~至今 | 日更 | 下载器 | 11 |
| 港美股 | 美股财报·基本面·比率 | [美股代码映射(CIK↔Ticker)](fields-03.md#t163) | us_fundamentals/tickers | 未列 | 1990~至今 | 日更 | 下载器 | 3 |
| 港美股 | 美股财报·基本面·比率 | [美股基本面汇总(利润/资产派生)](fields-03.md#t164) | us_fundamentals/us_fundamentals | 未列 | 1990~至今 | 日更 | 下载器 | 35 |
| 港美股 | 美股财报·基本面·比率 | [美股财务比率(利润率/ROE/ROA)](fields-03.md#t165) | us_fundamentals/us_ratios | 未列 | 1990~至今 | 日更 | 下载器 | 19 |
| 港美股 | 美股日线 | [美股日线](fields-03.md#t166) | us_stocks_1d | 未列 | 2016~至今 | 日更；历史价格不回刷，拆并股、分红只体现在复权因子上 | 下载器 | 8 |
| 国际/外汇 | 外汇日线(67品种·全含金属) | [外汇日线(67品种·全含金属)](fields-04.md#t167) | cn_fx_1d | 未列 | 2003~至今 | 日更 | 下载器 | 8 |
| 国际/外汇 | 外汇·金属1分钟(67品种) | [外汇·金属1分钟(67品种)](fields-04.md#t168) | fx_1m | 未列 | 2003~至今 | 日更 | 下载器 | 8 |
| 国际/外汇 | 全球股指日线(20国家地区) | [全球股指日线(20国家地区)](fields-04.md#t169) | global_index_1d | 未列 | 2000~至今 | 日更 | 下载器 | 9 |
| 国际/外汇 | 国际期货(外盘20品种日线) | [国际期货(外盘20品种日线)](fields-04.md#t170) | intl_ref | 未列 | 2001~至今 | 日更 | 下载器 | 8 |
| 国际/外汇 | 全球期货连续日线(CME/ICE/CBOT·53品种) | [全球期货连续日线(CME/ICE/CBOT·53品种)](fields-04.md#t171) | us_futures_1d | 未列 | 2000~至今 | 日更 | 下载器 | 9 |
| 数字货币 | 数字货币(现货+合约) | [数字货币现货日线](fields-05.md#t172) | crypto/spot_1d | 未列 | 2018~至今 | 日更 | 下载器 | 11 |
| 数字货币 | 数字货币(现货+合约) | [数字货币合约日线](fields-05.md#t173) | crypto/futures_1d | 未列 | 2018~至今 | 日更 | 下载器 | 11 |
| 数字货币 | 数字货币(现货+合约) | [数字货币现货小时线](fields-05.md#t174) | crypto/spot_1h | 未列 | 2018~至今 | 日更 | 下载器 | 11 |
| 数字货币 | 数字货币(现货+合约) | [数字货币合约小时线](fields-05.md#t175) | crypto/futures_1h | 未列 | 2018~至今 | 日更 | 下载器 | 11 |
| 数字货币 | 数字货币(现货+合约) | [数字货币现货分钟线](fields-05.md#t176) | crypto/spot_1m | 未列 | 2018~至今 | 日更 | 下载器 | 11 |
| 数字货币 | 数字货币(现货+合约) | [数字货币合约分钟线](fields-05.md#t177) | crypto/futures_1m | 未列 | 2018~至今 | 日更 | 下载器 | 11 |
| 新闻 | ★财报预告·公司行动事件 | [财报/预告经济事件(is_primary)](fields-06.md#t178) | imai_events/event | 未列 | 2001~至今 | 日更 | 下载器 | 26 |
| 新闻 | ★财报预告·公司行动事件 | [9类公司行动事件](fields-06.md#t179) | imai_events/event_wave2 | 未列 | 2001~至今 | 日更 | 下载器 | 25 |
| 新闻 | ★财报预告·公司行动事件 | [业绩预告抽取值](fields-06.md#t180) | imai_events/forecast_value | 未列 | 2001~至今 | 日更 | 下载器 | 11 |
| 新闻 | ★财报预告·公司行动事件 | [预告兑现链(预测vs实际)](fields-06.md#t181) | imai_events/fulfillment | 未列 | 2001~至今 | 日更 | 下载器 | 15 |
| 新闻 | ★财报预告·公司行动事件 | [业绩更正链](fields-06.md#t182) | imai_events/revision | 未列 | 2001~至今 | 日更 | 下载器 | 10 |
| 新闻 | ★财报预告·公司行动事件 | [实时披露流(巨潮全市场·澄清/异动/风险提示)](fields-06.md#t183) | imai_events/disclosure_rt | 未列 | 2001~至今 | 日更 | 下载器 | 12 |
| 新闻 | ★新闻→个股信息层 | [新闻→个股PIT链接](fields-06.md#t184) | imai_infolayer/news_security_link | 未列 | 2005~至今 | 日更 | 下载器 | 6 |
| 新闻 | ★新闻→个股信息层 | [新闻→个股链接+相关性评分(主角/关联/顺带)](fields-06.md#t185) | imai_infolayer/news_security_link_scored | 未列 | 2005~至今 | 日更 | 下载器 | 16 |
| 新闻 | ★新闻→个股信息层 | [信息脉冲日频面板(股×日)](fields-06.md#t186) | imai_infolayer/panel_news_symbol_daily | 未列 | 2005~至今 | 日更 | 下载器 | 8 |
| 新闻 | ★新闻→个股信息层 | [新闻↔公告 lead-lag(传闻先行·主线)](fields-06.md#t187) | imai_infolayer/news_anchor_leadlag | 未列 | 2005~至今 | 日更 | 下载器 | 11 |
| 新闻 | ★新闻→个股信息层 | [政策执行→个股链接](fields-06.md#t188) | imai_infolayer/policy_enforcement_link | 未列 | 2005~至今 | 日更 | 下载器 | 5 |
| 新闻 | ★新闻统一库(四源合并·按首发时间去重) | [★新闻统一库(四源合并·按首发时间去重)](fields-06.md#t189) | imai_news | 未列 | 2007~至今 | 日更 | 下载器 | 13 |
| 新闻 | 新闻联播文字稿 | [新闻联播文字稿](fields-06.md#t190) | news_cctv | 未列 | 2007~至今 | 日更 | 下载器 | 5 |
| 新闻 | 新闻快讯包(三源) | [新闻快讯包(三源)](fields-06.md#t191) | news_flash | 未列 | 2018~至今 | 日更 | 下载器 | 4 |
| 宏观/另类/稀缺 | 世界银行商品价格 | [世界银行大宗商品价格(月度·分品种)](fields-07.md#t192) | cmo_commodity/prices | 未列 | 1960~至今 | 日更 | 下载器 | 4 |
| 宏观/另类/稀缺 | 世界银行商品价格 | [世界银行大宗商品价格指数(月度)](fields-07.md#t193) | cmo_commodity/indices | 未列 | 1960~至今 | 日更 | 下载器 | 3 |
| 宏观/另类/稀缺 | 中国宏观与产业价格指标 | [中国宏观与产业价格指标(月/旬/周/日 四种频率)](fields-07.md#t194) | cn_macro_monthly/industry_indicator | 未列 | 2001~至今 | 日更 | 下载器 | 6 |
| 宏观/另类/稀缺 | 中国宏观与产业价格指标 | [中国经济宏观(生产·投资·消费·地产)](fields-07.md#t195) | cn_macro_monthly/econ_indicator | 未列 | 2001~至今 | 日更 | 下载器 | 12 |
| 宏观/另类/稀缺 | 利率大全(中债/美债/Shibor/LPR) | [中国债券收益率曲线(国债/企业债/中短票·各期限·日)](fields-07.md#t196) | cn_rate_cn/bond_yield | 未列 | 2001~至今 | 日更 | 下载器 | 4 |
| 宏观/另类/稀缺 | 利率大全(中债/美债/Shibor/LPR) | [Shibor 上海银行间同业拆借利率(隔夜~1年)](fields-07.md#t197) | cn_rate_cn/shibor | 未列 | 2001~至今 | 日更 | 下载器 | 4 |
| 宏观/另类/稀缺 | 利率大全(中债/美债/Shibor/LPR) | [LPR 贷款市场报价利率(1年/5年)](fields-07.md#t198) | cn_rate_cn/lpr | 未列 | 2001~至今 | 日更 | 下载器 | 3 |
| 宏观/另类/稀缺 | 利率大全(中债/美债/Shibor/LPR) | [Shibor报价数据(各期限定价+涨跌)](fields-07.md#t199) | cn_rate_cn/shibor_quote | 未列 | 2001~至今 | 日更 | 下载器 | 4 |
| 宏观/另类/稀缺 | 利率大全(中债/美债/Shibor/LPR) | [美国国债收益率曲线(2/5/10/30年·日)](fields-07.md#t200) | cn_rate_cn/us_treasury_yield | 未列 | 2001~至今 | 日更 | 下载器 | 3 |
| 宏观/另类/稀缺 | 利率大全(中债/美债/Shibor/LPR) | [美国国债实际收益率曲线(TIPS·5~30年·日)](fields-07.md#t201) | cn_rate_cn/us_real_yield | 未列 | 2001~至今 | 日更 | 下载器 | 3 |
| 宏观/另类/稀缺 | 利率大全(中债/美债/Shibor/LPR) | [美国短期国债利率(1月~1年·日)](fields-07.md#t202) | cn_rate_cn/us_short_yield | 未列 | 2001~至今 | 日更 | 下载器 | 3 |
| 宏观/另类/稀缺 | 利率大全(中债/美债/Shibor/LPR) | [美国国债长期利率与长期平均(20年CMT+&gt;10年综合)](fields-07.md#t203) | cn_rate_cn/us_long_rate | 未列 | 2001~至今 | 日更 | 下载器 | 3 |
| 宏观/另类/稀缺 | 利率大全(中债/美债/Shibor/LPR) | [Shibor报价数据(各报价行 Bid/Ask·隔夜~1年)](fields-07.md#t204) | cn_rate_cn/shibor_quote_bidask | 未列 | 2001~至今 | 日更 | 下载器 | 18 |
| 宏观/另类/稀缺 | 利率大全(中债/美债/Shibor/LPR) | [美国短期国债银行折现收益率与票面利率(4/8/13/26/52周)](fields-07.md#t205) | cn_rate_cn/us_tbill_discount | 未列 | 2001~至今 | 日更 | 下载器 | 15 |
| 宏观/另类/稀缺 | 美国能源署EIA全量 | [美国能源署(EIA)能源数据·原油/天然气/电力等时间序列(观测值)](fields-07.md#t206) | imai_eia/eia_obs | 未列 | 1859~至今 | 日更 | 下载器 | 3 |
| 宏观/另类/稀缺 | 美国能源署EIA全量 | [EIA 指标目录(series 元数据)](fields-07.md#t207) | imai_eia/eia_series | 未列 | 1859~至今 | 日更 | 下载器 | 9 |
| 宏观/另类/稀缺 | ★中港美机构持仓 | [美股机构持仓·13F明细(机构x股x季)](fields-07.md#t208) | imai_insthold/us_13f_holding | 未列 | 1987~至今 | 日更 | 下载器 | 13 |
| 宏观/另类/稀缺 | ★中港美机构持仓 | [美股13F申报台账(机构x季)](fields-07.md#t209) | imai_insthold/us_13f_filing | 未列 | 1987~至今 | 日更 | 下载器 | 7 |
| 宏观/另类/稀缺 | ★中港美机构持仓 | [A股机构持仓(基金/QFII/社保/券商/保险/信托x股x季)](fields-07.md#t210) | imai_insthold/cn_inst_hold | 未列 | 1987~至今 | 日更 | 下载器 | 13 |
| 宏观/另类/稀缺 | ★中港美机构持仓 | [港股大股东权益披露SDI(增减持事件)](fields-07.md#t211) | imai_insthold/hk_sdi | 未列 | 1987~至今 | 日更 | 下载器 | 15 |
| 宏观/另类/稀缺 | ★中港美机构持仓 | [A股逐机构持仓·十大流通股东(机构×股×季,含增减持)](fields-07.md#t212) | imai_insthold/cn_inst_top | 未列 | 1987~至今 | 日更 | 下载器 | 14 |
| 宏观/另类/稀缺 | ★中港美机构持仓 | [A股公募基金全持仓明细(基金×股×季,全部持仓非仅前十大)](fields-07.md#t213) | imai_insthold/cn_fund_hold | 未列 | 1987~至今 | 日更 | 下载器 | 8 |
| 宏观/另类/稀缺 | ★中港美机构持仓 | [机构增减持面板(跨市场·公司×报告期:增持/减持/新进/退出机构家数)](fields-07.md#t214) | imai_insthold/inst_holding_panel | 未列 | 1987~至今 | 日更 | 下载器 | 17 |
| 宏观/另类/稀缺 | 全球宏观 | [宏观·国际宏观日频(美债/VIX/油/汇)](fields-07.md#t215) | imai_macro/macro_intl_daily | 未列 | 1919~至今 | 日更 | 下载器 | 11 |
| 宏观/另类/稀缺 | 全球宏观 | [宏观·全球股指(隔夜→次A股开盘)](fields-07.md#t216) | imai_macro/macro_global_index_1d | 未列 | 1919~至今 | 日更 | 下载器 | 11 |
| 宏观/另类/稀缺 | 全球宏观 | [宏观·美国指标(FRED)](fields-07.md#t217) | imai_macro/macro_us_indicators | 未列 | 1919~至今 | 日更 | 下载器 | 5 |
| 宏观/另类/稀缺 | 全球宏观 | [宏观·大宗商品价格](fields-07.md#t218) | imai_macro/macro_commodities | 未列 | 1919~至今 | 日更 | 下载器 | 5 |
| 宏观/另类/稀缺 | 全球宏观 | [宏观·政策事件](fields-07.md#t219) | imai_macro/policy_events | 未列 | 1919~至今 | 日更 | 下载器 | 11 |
| 宏观/另类/稀缺 | 全球宏观 | [宏观·市场政策气候(日频)](fields-07.md#t220) | imai_macro/market_policy_climate_daily | 未列 | 1919~至今 | 日更 | 下载器 | 9 |
| 宏观/另类/稀缺 | 券商研报 | [券商研报](fields-07.md#t221) | imai_research | 未列 | 2017~至今 | 日更 | 下载器 | 17 |
| 宏观/另类/稀缺 | 卖方研报 · 正文全文 | [卖方研报 · 正文全文](fields-07.md#t222) | imai_research_sina | 未列 | 2005~至今 | 日更 | 下载器 | 11 |
| 宏观/另类/稀缺 | 航运指数(BDI等) | [航运指数(BDI等)](fields-07.md#t223) | imai_shipping | 未列 | 2001~至今 | 日更 | 下载器 | 7 |
| 宏观/另类/稀缺 | USDA全球农产品供需 | [USDA全球农产品供需](fields-07.md#t224) | imai_usda | 未列 | 1960~至今 | 日更 | 下载器 | 12 |
| 宏观/另类/稀缺 | 全球关税与贸易壁垒 | [7大经济体MFN进口关税(HS6·2020与2021年度基准·上游TRAINS现只发布到2021)](fields-07.md#t225) | intl_tariff/tariff_hs6 | 未列 | 2020~2026 | 日更 | 下载器 | 9 |
| 宏观/另类/稀缺 | 全球关税与贸易壁垒 | [当期进口关税·税则行级(美国USITC全表 + 欧盟CN2026条例全表 + 中国进出口税则2026全表)](fields-07.md#t226) | intl_tariff/tariff_line_official | 未列 | 2020~2026 | 日更 | 下载器 | 12 |
| 宏观/另类/稀缺 | 全球关税与贸易壁垒 | [当期进口关税·HS6汇总(美/欧/中三家全表可并排比)](fields-07.md#t227) | intl_tariff/tariff_hs6_current | 未列 | 2020~2026 | 日更 | 下载器 | 9 |
| 宏观/另类/稀缺 | 全球关税与贸易壁垒 | [中国自贸协定与优惠贸易安排实施税率(32个协定×8890个税则号列,2026年)](fields-07.md#t228) | intl_tariff/tariff_preferential_cn | 未列 | 2020~2026 | 日更 | 下载器 | 6 |
| 宏观/另类/稀缺 | 全球关税与贸易壁垒 | [产品级贸易壁垒画像(HS6×进口方:当期关税+协定最优税率+GTA在生效措施)](fields-07.md#t229) | intl_tariff/trade_barrier_hs6 | 未列 | 2020~2026 | 日更 | 下载器 | 17 |
| 宏观/另类/稀缺 | 全球贸易干预与管制清单 | [国际制裁清单(CSL·China-nexus·月更重建)](fields-07.md#t230) | intl_trade_measures/sanctions | 未列 | 1984~至今 | 日更 | 下载器 | 15 |
| 宏观/另类/稀缺 | 全球贸易干预与管制清单 | [美国综合管制清单(SDN/BIS实体清单/UVL/MEU/CMIC)](fields-07.md#t231) | intl_trade_measures/sanction_entity | 未列 | 1984~至今 | 日更 | 下载器 | 15 |
| 宏观/另类/稀缺 | 全球贸易干预与管制清单 | [全球贸易干预措施(出口限制/补贴/关税,卡脖子)](fields-07.md#t232) | intl_trade_measures/gta_interventions | 未列 | 1984~至今 | 日更 | 下载器 | 24 |
| 宏观/另类/稀缺 | 全球贸易干预与管制清单 | [GTA工业政策措施(JLOP2025学术快照,含HS6)](fields-07.md#t233) | intl_trade_measures/gta_ip_measures | 未列 | 1984~至今 | 日更 | 下载器 | 14 |
