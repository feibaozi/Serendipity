# QDC 验收库实际到货目录

[返回选型清单](README.md) · [按研究用途组装](assembly.md)

扫描来源：`D:\数据\QDCData`。交付字典生成于 2026-11-20 05:53，字典日期 2026-11-18，SHA-256 `6e3373d35781d13dd553b8788d7fea388b41ec515562c5af5d12be9b28a6930c`。
本地有 Parquet 的数据集 78 个、逻辑表 174 张、分卷 1,291 个；磁盘 26.13 GiB。逐表实见字段合计 4,480 项（同名跨表分别计）。
全部分卷读页脚；0 张表有多套列序/名称/类型组合。实见但字典未列 0 项；已到货表中字典列出但文件未见 0 项。未遍历逐行内容，非完整性、主键、时点或授权验收。

|目录键 / 字段明细|表名|分组|分卷|物理行数|实见字段|结构种数|仅本地/仅字典字段|
|---|---|---|---:|---:|---:|---:|---:|
|[cn_adj_factor](local-fields-01.md#p1)|复权因子|A股|1|74,258|3|1|0/0|
|[cn_auction_1d](local-fields-01.md#p2)|集合竞价|A股|11|1,164,383|15|1|0/0|
|[cn_block_trade](local-fields-01.md#p3)|大宗交易|A股|11|10,904|12|1|0/0|
|[cn_board/cn_board_index_tdx](local-fields-01.md#p4)|板块指数行情(行业+概念·通达信)|A股|11|202,460|8|1|0/0|
|[cn_board/cn_board_index_ths](local-fields-01.md#p5)|板块指数行情(同花顺)|A股|11|19,080|10|1|0/0|
|[cn_board/cn_board_list](local-fields-01.md#p6)|板块名单(行业/概念/地域)|A股|1|109,374|14|1|0/0|
|[cn_board/cn_board_member](local-fields-01.md#p7)|板块成分股(概念+行业·每日快照·含历史推定补齐)|A股|6|10,678,607|5|1|0/0|
|[cn_board/cn_board_moneyflow](local-fields-01.md#p8)|板块资金流(当日快照)|A股|11|216,111|18|1|0/0|
|[cn_board/dc_daily](local-fields-01.md#p9)|东财·板块指数日线|A股|11|216,157|13|1|0/0|
|[cn_board/dc_hot](local-fields-01.md#p10)|东财·人气榜|A股|11|426,693|8|1|0/0|
|[cn_board/dc_index](local-fields-01.md#p11)|东财·板块列表(逐日)|A股|1|268,964|13|1|0/0|
|[cn_board/dc_member](local-fields-01.md#p12)|东财·板块成分(逐日历史·含历史推定补齐)|A股|11|18,631,896|4|1|0/0|
|[cn_board/moneyflow_mkt_dc](local-fields-01.md#p13)|东财·大盘资金流|A股|1|845|15|1|0/0|
|[cn_board/tdx_index](local-fields-01.md#p14)|通达信·板块列表(逐日)|A股|1|230,772|9|1|0/0|
|[cn_board/tdx_member](local-fields-01.md#p15)|通达信·板块成分(逐日历史)|A股|11|20,874,072|4|1|0/0|
|[cn_board/ths_daily](local-fields-01.md#p16)|同花顺·板块指数日线(全部板块)|A股|11|454,281|12|1|0/0|
|[cn_board/ths_hot](local-fields-01.md#p17)|同花顺·人气榜|A股|11|103,780|11|1|0/0|
|[cn_board/ths_index](local-fields-01.md#p18)|同花顺·板块列表|A股|1|2,517|6|1|0/0|
|[cn_board/ths_member](local-fields-01.md#p19)|同花顺·板块成分(当前快照)|A股|1|434,606|3|1|0/0|
|[cn_board/ths_moneyflow_cnt](local-fields-01.md#p20)|同花顺·概念板块资金流|A股|1|192,536|12|1|0/0|
|[cn_board/ths_moneyflow_ind](local-fields-01.md#p21)|同花顺·行业板块资金流|A股|1|44,640|12|1|0/0|
|[cn_chips/cyq_chips](local-fields-01.md#p22)|每日筹码分布(逐价位)|A股|2|109,694,369|4|1|0/0|
|[cn_chips/cyq_perf](local-fields-01.md#p23)|每日筹码胜率与成本分位|A股|11|1,168,856|11|1|0/0|
|[cn_daily_full](local-fields-01.md#p24)|A股日线(不复权)|A股|11|1,185,375|9|1|0/0|
|[cn_dividend](local-fields-01.md#p25)|分红送配|A股|1|57,599|13|1|0/0|
|[cn_earnings/express](local-fields-01.md#p26)|业绩快报(首次披露版·公告日)|A股|1|31,237|17|1|0/0|
|[cn_earnings/express_revisions](local-fields-01.md#p27)|业绩快报逐次披露记录(每次披露一行)|A股|1|52,201|14|1|0/0|
|[cn_earnings/preann](local-fields-01.md#p28)|业绩预告(季节性·公告日)|A股|11|13,772|12|1|0/0|
|[cn_earnings/schedule](local-fields-01.md#p29)|财报披露预约时间表(前瞻·日更作业)|A股|1|307,891|9|1|0/0|
|[cn_equity_events/buyback](local-fields-01.md#p30)|股份回购事件|A股|11|73,485|19|1|0/0|
|[cn_equity_events/holder_change](local-fields-01.md#p31)|重要股东增减持|A股|11|229,388|17|1|0/0|
|[cn_equity_events/pledge](local-fields-01.md#p32)|股权质押|A股|11|93,693|14|1|0/0|
|[cn_equity_events/repurchase](local-fields-01.md#p33)|股份回购·逐次公告进度(tushare)|A股|1|65,118|9|1|0/0|
|[cn_equity_events/stk_holdertrade](local-fields-01.md#p34)|股东增减持·逐笔公告(tushare)|A股|1|182,784|11|1|0/0|
|[cn_estimates/consensus](local-fields-01.md#p35)|年度汇总表(查询与截面研究)|A股|1|58,906|20|1|0/0|
|[cn_estimates/consensus_pit_daily](local-fields-01.md#p36)|时点版日频面板(回测首选)|A股|11|608,344|25|1|0/0|
|[cn_estimates/eps_pit_events](local-fields-01.md#p37)|时点版 EPS 预测事件(报告级)|A股|11|52,428|19|1|0/0|
|[cn_estimates/pit_share_basis](local-fields-01.md#p38)|送转股本口径表|A股|1|11,312|5|1|0/0|
|[cn_estimates/rating_pit_events](local-fields-01.md#p39)|时点版评级与目标价事件(报告级)|A股|11|56,997|13|1|0/0|
|[cn_etf_15m](local-fields-01.md#p40)|ETF15分钟线|A股|24|5,212,243|9|1|0/0|
|[cn_etf_1d](local-fields-01.md#p41)|ETF日线|A股|11|330,134|9|1|0/0|
|[cn_etf_1m](local-fields-01.md#p42)|ETF分钟|A股|24|78,183,579|9|1|0/0|
|[cn_etf_30m](local-fields-01.md#p43)|ETF30分钟线|A股|24|2,606,123|9|1|0/0|
|[cn_etf_5m](local-fields-01.md#p44)|ETF5分钟线|A股|24|15,636,721|9|1|0/0|
|[cn_etf_60m](local-fields-01.md#p45)|ETF60分钟线|A股|24|1,303,063|9|1|0/0|
|[cn_etf_adj/adj_factor](local-fields-01.md#p46)|ETF复权因子(除权事件驱动,含份额折算)|A股|1|2,914|3|1|0/0|
|[cn_etf_adj/split_events](local-fields-01.md#p47)|ETF份额折算事件(拆分/合并,含拆好的当日净申赎)|A股|1|296|13|1|0/0|
|[cn_etf_monthly](local-fields-01.md#p48)|ETF月线|A股|11|17,319|9|1|0/0|
|[cn_etf_nav/money_yield](local-fields-01.md#p49)|ETF货币基金收益(万份收益/七日年化)|A股|1|92,011|6|1|0/0|
|[cn_etf_nav/nav](local-fields-01.md#p50)|ETF基金净值|A股|11|323,905|7|1|0/0|
|[cn_etf_tick](local-fields-01.md#p51)|ETF逐笔成交(Tick)|A股|24|300,274,525|7|1|0/0|
|[cn_etf_weekly](local-fields-01.md#p52)|ETF周线|A股|11|70,354|9|1|0/0|
|[cn_factor_daily](local-fields-01.md#p53)|★每日技术因子(不复权+后复权)|A股|2|1,168,862|183|1|0/0|
|[cn_fin_statements/balance](local-fields-01.md#p54)|资产负债表(统一·同花顺)|A股|5|70,634|431|1|0/0|
|[cn_fin_statements/balance_delisted](local-fields-01.md#p55)|资产负债表(退市公司·统一)|A股|3|704|373|1|0/0|
|[cn_fin_statements/cashflow](local-fields-01.md#p56)|现金流量表(统一·同花顺)|A股|5|71,554|473|1|0/0|
|[cn_fin_statements/cashflow_delisted](local-fields-01.md#p57)|现金流量表(退市公司·统一)|A股|3|707|277|1|0/0|
|[cn_fin_statements/income](local-fields-01.md#p58)|利润表(统一·同花顺)|A股|5|71,565|281|1|0/0|
|[cn_fin_statements/income_delisted](local-fields-01.md#p59)|利润表(退市公司·统一)|A股|3|707|285|1|0/0|
|[cn_fin_statements/income_rev](local-fields-01.md#p60)|利润表(单季/调整·统一)|A股|5|71,565|282|1|0/0|
|[cn_financial_indicator](local-fields-01.md#p61)|A股财务指标|A股|3|15,159|141|1|0/0|
|[cn_float_shares](local-fields-01.md#p62)|股本结构(流通/总股本)|A股|11|1,185,375|7|1|0/0|
|[cn_fund_holdings/fund_portfolio](local-fields-01.md#p63)|基金持仓明细(单基金×重仓股·季度)|A股|3|676,508|8|1|0/0|
|[cn_fund_holdings/stock_fund_summary](local-fields-01.md#p64)|基金重仓-个股汇总(持有基金家数/持股变化·季度)|A股|1|194,963|11|1|0/0|
|[cn_futures_1d/bars](local-fields-02.md#p65)|期货日线|期货|11|201,180|13|1|0/0|
|[cn_futures_1d/main_cont](local-fields-02.md#p66)|期货主力连续(新浪·不复权·代码 XX0)|期货|1|226,662|11|1|0/0|
|[cn_futures_1m/bars](local-fields-02.md#p67)|期货分钟线|期货|27|5,486,113|10|1|0/0|
|[cn_futures_1m/main_map](local-fields-02.md#p68)|期货主力合约映射|期货|1|252,942|3|1|0/0|
|[cn_futures_aux/contract](local-fields-02.md#p69)|期货合约清单(上新/到期·生命周期)|期货|1|12,021|20|1|0/0|
|[cn_futures_aux/holdrank_unified](local-fields-02.md#p70)|期货会员持仓排名|期货|11|1,363,703|15|1|0/0|
|[cn_futures_aux/limit_rule](local-fields-02.md#p71)|期货涨跌停/保证金规则|期货|1|243,205|11|1|0/0|
|[cn_futures_aux/settle_unified](local-fields-02.md#p72)|期货结算价/合约参数|期货|11|178,200|36|1|0/0|
|[cn_futures_tick](local-fields-02.md#p73)|期货主力连续Tick|期货|26|537,650,743|12|1|0/0|
|[cn_governance/broker_recommend](local-fields-01.md#p74)|券商月度金股|A股|1|18,671|4|1|0/0|
|[cn_governance/listing_identity](local-fields-01.md#p75)|上市及原发行记录关联（含特殊上市与历史代码）|A股|1|6,030|14|1|0/0|
|[cn_governance/new_share](local-fields-01.md#p76)|IPO 新股|A股|1|4,347|12|1|0/0|
|[cn_governance/stk_managers](local-fields-01.md#p77)|上市公司管理层|A股|11|25,733|11|1|0/0|
|[cn_governance/stk_rewards](local-fields-01.md#p78)|管理层薪酬与持股|A股|1|1,644,015|7|1|0/0|
|[cn_governance/stk_surv](local-fields-01.md#p79)|机构调研|A股|11|203,685|9|1|0/0|
|[cn_holder_num](local-fields-01.md#p80)|股东户数|A股|3|16,494|15|1|0/0|
|[cn_hsgt/hk_hold](local-fields-01.md#p81)|沪深港通持股明细(北向持 A 股 / 南向持港股,股 × 日)|A股|11|202,511|6|1|0/0|
|[cn_hsgt/moneyflow_hsgt](local-fields-01.md#p82)|沪深港通每日资金(日)|A股|1|2,828|7|1|0/0|
|[cn_index_15m](local-fields-01.md#p83)|指数15分钟线|A股|24|1,884,096|9|1|0/0|
|[cn_index_1d](local-fields-01.md#p84)|指数日线|A股|11|117,440|9|1|0/0|
|[cn_index_1m](local-fields-01.md#p85)|指数分钟|A股|24|28,261,440|9|1|0/0|
|[cn_index_30m](local-fields-01.md#p86)|指数30分钟线|A股|24|942,048|9|1|0/0|
|[cn_index_5m](local-fields-01.md#p87)|指数5分钟线|A股|24|5,652,288|9|1|0/0|
|[cn_index_60m](local-fields-01.md#p88)|指数60分钟线|A股|24|472,296|9|1|0/0|
|[cn_index_cons](local-fields-01.md#p89)|指数成分|A股|1|32,280|10|1|0/0|
|[cn_index_monthly](local-fields-01.md#p90)|指数月线|A股|11|6,094|9|1|0/0|
|[cn_index_weekly](local-fields-01.md#p91)|指数周线|A股|11|24,930|9|1|0/0|
|[cn_industry_tdx](local-fields-01.md#p92)|行业分类|A股|1|5,623|12|1|0/0|
|[cn_lhb/detail](local-fields-01.md#p93)|龙虎榜每日明细|A股|11|18,085|13|1|0/0|
|[cn_lhb/seat_detail](local-fields-01.md#p94)|龙虎榜营业部席位明细|A股|11|180,655|12|1|0/0|
|[cn_limit_flag/flag](local-fields-01.md#p95)|收盘涨跌停事件标记|A股|1|361,668|5|1|0/0|
|[cn_limit_flag/limits](local-fields-01.md#p96)|每日真实涨跌停价格|A股|11|1,187,965|11|1|0/0|
|[cn_limit_flag/status](local-fields-01.md#p97)|每日收盘及盘中触及状态|A股|11|1,187,965|9|1|0/0|
|[cn_limit_sentiment/hm_detail](local-fields-01.md#p98)|游资每日交易明细|A股|1|242,474|8|1|0/0|
|[cn_limit_sentiment/hm_list](local-fields-01.md#p99)|游资名录|A股|1|121|3|1|0/0|
|[cn_limit_sentiment/kpl_concept](local-fields-01.md#p100)|开盘啦·题材概念|A股|1|124,765|5|1|0/0|
|[cn_limit_sentiment/kpl_concept_cons](local-fields-01.md#p101)|开盘啦题材历史成分|A股|11|2,729,431|7|1|0/0|
|[cn_limit_sentiment/kpl_list](local-fields-01.md#p102)|开盘啦·涨停打板清单|A股|1|123,044|15|1|0/0|
|[cn_limitupdown_1d](local-fields-01.md#p103)|涨停板|A股|11|47,764|24|1|0/0|
|[cn_mainflow_1d](local-fields-01.md#p104)|主力资金流(五档)|A股|11|1,126,313|15|1|0/0|
|[cn_margin/margin](local-fields-01.md#p105)|融资融券交易汇总(按交易所·每日·tushare)|A股|1|8,994|9|1|0/0|
|[cn_margin/margin_detail](local-fields-01.md#p106)|融资融券明细(逐股每日)|A股|11|925,449|12|1|0/0|
|[cn_monthly](local-fields-01.md#p107)|A股月线(不复权)|A股|11|61,684|9|1|0/0|
|[cn_opt_etf_1d](local-fields-01.md#p108)|ETF期权日线(含希腊字母)|A股|11|145,954|24|1|0/0|
|[cn_opt_index_1d](local-fields-01.md#p109)|股指期权日线|A股|11|149,226|22|1|0/0|
|[cn_rate_cn/bond_yield](local-fields-03.md#p110)|中国债券收益率曲线(国债/企业债/中短票·各期限·日)|宏观/另类/稀缺|1|108,298|4|1|0/0|
|[cn_rate_cn/lpr](local-fields-03.md#p111)|LPR 贷款市场报价利率(1年/5年)|宏观/另类/稀缺|1|1,565|3|1|0/0|
|[cn_rate_cn/shibor](local-fields-03.md#p112)|Shibor 上海银行间同业拆借利率(隔夜~1年)|宏观/另类/稀缺|1|40,192|4|1|0/0|
|[cn_rate_cn/shibor_quote](local-fields-03.md#p113)|Shibor报价数据(各期限定价+涨跌)|宏观/另类/稀缺|1|19,240|4|1|0/0|
|[cn_rate_cn/shibor_quote_bidask](local-fields-03.md#p114)|Shibor报价数据(各报价行 Bid/Ask·隔夜~1年)|宏观/另类/稀缺|1|77,522|18|1|0/0|
|[cn_rate_cn/us_long_rate](local-fields-03.md#p115)|美国国债长期利率与长期平均(20年CMT+&gt;10年综合)|宏观/另类/稀缺|1|6,472|3|1|0/0|
|[cn_rate_cn/us_real_yield](local-fields-03.md#p116)|美国国债实际收益率曲线(TIPS·5~30年·日)|宏观/另类/稀缺|1|27,694|3|1|0/0|
|[cn_rate_cn/us_short_yield](local-fields-03.md#p117)|美国短期国债利率(1月~1年·日)|宏观/另类/稀缺|1|28,782|3|1|0/0|
|[cn_rate_cn/us_tbill_discount](local-fields-03.md#p118)|美国短期国债银行折现收益率与票面利率(4/8/13/26/52周)|宏观/另类/稀缺|1|6,225|15|1|0/0|
|[cn_rate_cn/us_treasury_yield](local-fields-03.md#p119)|美国国债收益率曲线(2/5/10/30年·日)|宏观/另类/稀缺|1|24,824|3|1|0/0|
|[cn_restricted_release/restricted](local-fields-01.md#p120)|限售解禁明细(前瞻日程)|A股|13|3,481|12|1|0/0|
|[cn_restricted_release/share_float](local-fields-01.md#p121)|限售解禁·逐股东明细(tushare,含未来一年解禁日程)|A股|9|1,354,779|7|1|0/0|
|[cn_revenue_segment](local-fields-01.md#p122)|主营构成/营收分部|A股|2|58,032|11|1|0/0|
|[cn_st](local-fields-01.md#p123)|ST戴帽摘帽区间|A股|1|1,433|4|1|0/0|
|[cn_suspend](local-fields-01.md#p124)|停复牌记录|A股|1|60,533|4|1|0/0|
|[cn_sw_index/index_daily](local-fields-01.md#p125)|申万行业指数日行情(524个指数:一级31/二级131/三级336/市场表征9/风格17)|A股|11|93,068|12|1|0/0|
|[cn_sw_index/index_info](local-fields-01.md#p126)|申万指数名录与层级(三级→二级→一级的从属关系)|A股|1|524|7|1|0/0|
|[cn_sw_index/index_member](local-fields-01.md#p127)|申万指数成分股快照(逐次累积·只在成分变动时追加新快照)|A股|3|3,878,501|9|1|0/0|
|[cn_sw_index/index_member_history](local-fields-01.md#p128)|申万行业成分历史变迁(带入选日期+剔除日期·可还原任意时点成分)|A股|1|7,928|12|1|0/0|
|[cn_sw_index/index_valuation](local-fields-01.md#p129)|申万行业指数日频估值(市盈率/市净率/股息率/换手率/流通市值/成交额占比)|A股|11|110,479|15|1|0/0|
|[cn_tech_calc](local-fields-01.md#p130)|★技术指标(不复权)|A股|11|1,185,375|23|1|0/0|
|[cn_theme_heat/em_concept_board](local-fields-01.md#p131)|东方财富概念题材板块排行(涨跌/换手/领涨·每日快照)|A股|1|49,869|13|1|0/0|
|[cn_theme_heat/em_hot_detail](local-fields-01.md#p132)|东方财富个股人气值明细(新晋/铁杆粉丝·热门股每日快照)|A股|6|2,090,843|7|1|0/0|
|[cn_theme_heat/em_hot_rank](local-fields-01.md#p133)|东方财富个股人气榜(每日Top100快照)|A股|1|10,347|7|1|0/0|
|[cn_theme_heat/em_hot_up](local-fields-01.md#p134)|东方财富人气飙升榜(每日Top100快照)|A股|1|10,300|8|1|0/0|
|[cn_theme_heat/em_keyword](local-fields-01.md#p135)|东方财富个股题材关键词热度(热门股每日快照)|A股|1|29,235|6|1|0/0|
|[cn_theme_heat/ths_concept](local-fields-01.md#p136)|同花顺概念板块名录(每日快照)|A股|1|38,939|3|1|0/0|
|[cn_tick](local-fields-01.md#p137)|A股逐笔成交(Tick)|A股|24|3,087,606,115|7|1|0/0|
|[cn_valuation_1d](local-fields-01.md#p138)|日级估值|A股|11|1,178,818|45|1|0/0|
|[cn_weekly](local-fields-01.md#p139)|A股周线(不复权)|A股|11|251,918|9|1|0/0|
|[global_index_1d](local-fields-04.md#p140)|全球股指日线(20国家地区)|国际/外汇|1|130,076|9|1|0/0|
|[imai_etf](local-fields-01.md#p141)|沪深基金每日份额（含ETF）|A股|11|329,510|7|1|0/0|
|[imai_events/disclosure_rt](local-fields-05.md#p142)|实时披露流(巨潮全市场·澄清/异动/风险提示)|新闻|1|34,457|12|1|0/0|
|[imai_events/event](local-fields-05.md#p143)|财报/预告经济事件(is_primary)|新闻|11|40,681|26|1|0/0|
|[imai_events/event_wave2](local-fields-05.md#p144)|9类公司行动事件|新闻|11|90,856|25|1|0/0|
|[imai_events/forecast_value](local-fields-05.md#p145)|业绩预告抽取值|新闻|1|79,019|11|1|0/0|
|[imai_events/fulfillment](local-fields-05.md#p146)|预告兑现链(预测vs实际)|新闻|1|79,019|15|1|0/0|
|[imai_events/revision](local-fields-05.md#p147)|业绩更正链|新闻|1|7,314|10|1|0/0|
|[imai_infolayer/news_anchor_leadlag](local-fields-05.md#p148)|新闻↔公告 lead-lag(传闻先行·主线)|新闻|11|40,681|11|1|0/0|
|[imai_infolayer/news_security_link](local-fields-05.md#p149)|新闻→个股PIT链接|新闻|11|380,410|6|1|0/0|
|[imai_infolayer/news_security_link_scored](local-fields-05.md#p150)|新闻→个股链接+相关性评分(主角/关联/顺带)|新闻|11|380,410|16|1|0/0|
|[imai_infolayer/panel_news_symbol_daily](local-fields-05.md#p151)|信息脉冲日频面板(股×日)|新闻|1|925,769|8|1|0/0|
|[imai_infolayer/policy_enforcement_link](local-fields-05.md#p152)|政策执行→个股链接|新闻|1|450|5|1|0/0|
|[imai_insthold/cn_fund_hold](local-fields-03.md#p153)|A股公募基金全持仓明细(基金×股×季,全部持仓非仅前十大)|宏观/另类/稀缺|8|240,672|8|1|0/0|
|[imai_insthold/cn_inst_hold](local-fields-03.md#p154)|A股机构持仓(基金/QFII/社保/券商/保险/信托x股x季)|宏观/另类/稀缺|3|24,048|13|1|0/0|
|[imai_insthold/cn_inst_top](local-fields-03.md#p155)|A股逐机构持仓·十大流通股东(机构×股×季,含增减持)|宏观/另类/稀缺|8|62,786|14|1|0/0|
|[imai_insthold/hk_sdi](local-fields-03.md#p156)|港股大股东权益披露SDI(增减持事件)|宏观/另类/稀缺|11|38,779|15|1|0/0|
|[imai_insthold/inst_holding_panel](local-fields-03.md#p157)|机构增减持面板(跨市场·公司×报告期:增持/减持/新进/退出机构家数)|宏观/另类/稀缺|4|58,805|17|1|0/0|
|[imai_insthold/us_13f_filing](local-fields-03.md#p158)|美股13F申报台账(机构x季)|宏观/另类/稀缺|2|21,935|7|1|0/0|
|[imai_insthold/us_13f_holding](local-fields-03.md#p159)|美股机构持仓·13F明细(机构x股x季)|宏观/另类/稀缺|2|6,931,989|13|1|0/0|
|[imai_macro/macro_commodities](local-fields-03.md#p160)|宏观·大宗商品价格|宏观/另类/稀缺|1|36,456|5|1|0/0|
|[imai_macro/macro_global_index_1d](local-fields-03.md#p161)|宏观·全球股指(隔夜→次A股开盘)|宏观/另类/稀缺|1|77,178|11|1|0/0|
|[imai_macro/macro_intl_daily](local-fields-03.md#p162)|宏观·国际宏观日频(美债/VIX/油/汇)|宏观/另类/稀缺|1|60,009|11|1|0/0|
|[imai_macro/macro_us_indicators](local-fields-03.md#p163)|宏观·美国指标(FRED)|宏观/另类/稀缺|1|64,195|5|1|0/0|
|[imai_macro/market_policy_climate_daily](local-fields-03.md#p164)|宏观·市场政策气候(日频)|宏观/另类/稀缺|1|5,475|9|1|0/0|
|[imai_macro/policy_events](local-fields-03.md#p165)|宏观·政策事件|宏观/另类/稀缺|1|37,990|11|1|0/0|
|[imai_news](local-fields-05.md#p166)|★新闻统一库(四源合并·按首发时间去重)|新闻|2|925,799|13|1|0/0|
|[news_flash](local-fields-05.md#p167)|新闻快讯包(三源)|新闻|11|867,586|4|1|0/0|
|[stocks_15m](local-fields-01.md#p168)|A股15分钟线(含退市)|A股|24|18,984,264|9|1|0/0|
|[stocks_1m](local-fields-01.md#p169)|A股分钟(含退市)|A股|24|285,950,436|10|1|0/0|
|[stocks_30m](local-fields-01.md#p170)|A股30分钟线(含退市)|A股|24|9,492,132|9|1|0/0|
|[stocks_5m](local-fields-01.md#p171)|A股5分钟线(含退市)|A股|24|56,952,785|9|1|0/0|
|[stocks_60m](local-fields-01.md#p172)|A股60分钟线(含退市)|A股|24|4,746,068|9|1|0/0|
|[trade_calendar](local-fields-01.md#p173)|交易日历(沪深/期货/港美股)|A股|1|106,778|7|1|0/0|
|[us_stocks_1d](local-fields-06.md#p174)|美股日线·不复权价格与复权因子|港美股|11|2,530,424|8|1|0/0|

## 交付字典有、本目录未见 Parquet

无。

## 旧官网全目录列出、本目录未见 Parquet（59 表项）

不是本次到货，不能作为本地可调用能力；不代表没有购买权限或不能以其他方式取得。

- `cmo_commodity/indices`
- `cmo_commodity/prices`
- `cn_analyst_rating/cninfo_rating_obs`
- `cn_analyst_rating/report_rc`
- `cn_cb_1d`
- `cn_cb_1m`
- `cn_cb_adj/adj_factor`
- `cn_cb_adj/coupon_events`
- `cn_cb_tick`
- `cn_etf_pcf`
- `cn_futures_inventory`
- `cn_futures_receipt`
- `cn_fx_1d`
- `cn_hk_ccass/ccass_hold`
- `cn_hk_ccass/hk_basic`
- `cn_macro_monthly/econ_indicator`
- `cn_macro_monthly/industry_indicator`
- `cn_opt_commodity_1d/bars`
- `cn_opt_commodity_1d/gold_monthly_iv`
- `cn_opt_commodity_1d/official_contract_iv`
- `cn_spot_basis/bars`
- `cn_spot_basis/cmes_spot`
- `cn_tick_l2/(网盘交付,目录见网盘内说明)`
- `cn_top_holders/free_top10`
- `cn_top_holders/top10`
- `crypto/futures_1d`
- `crypto/futures_1h`
- `crypto/futures_1m`
- `crypto/spot_1d`
- `crypto/spot_1h`
- `crypto/spot_1m`
- `fx_1m`
- `hk_1m`
- `hk_daily`
- `hk_fin_statements`
- `hk_index_1d`
- `imai_eia/eia_obs`
- `imai_eia/eia_series`
- `imai_research`
- `imai_research_sina`
- `imai_shipping`
- `imai_usda`
- `intl_ref`
- `intl_tariff/tariff_hs6`
- `intl_tariff/tariff_hs6_current`
- `intl_tariff/tariff_line_official`
- `intl_tariff/tariff_preferential_cn`
- `intl_tariff/trade_barrier_hs6`
- `intl_trade_measures/gta_interventions`
- `intl_trade_measures/gta_ip_measures`
- `intl_trade_measures/sanction_entity`
- `intl_trade_measures/sanctions`
- `news_cctv`
- `us_fundamentals/facts`
- `us_fundamentals/sub`
- `us_fundamentals/tickers`
- `us_fundamentals/us_fundamentals`
- `us_fundamentals/us_ratios`
- `us_futures_1d`
