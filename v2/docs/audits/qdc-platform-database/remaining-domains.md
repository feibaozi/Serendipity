# 包10剩余域只读盘点（2026-12-08）

结论：**下一项最小可直接验收的是现有股票分钟只读窗口**；已有正常读取、版本绑定、预算与质量检测，不必新增业务库。若选择下一项平台事实发布，优先财务六指标的当前披露口径；资金先解决指标定义，不能把主力净额冒充现存总净额。期货、未明确消费的公司行为只登记目录。

本轮只读代码、既有审计和少量真实源页脚；未调用模型、未运行方法、未改业务代码/docs、未写QDC源。既有测试下面列出覆盖，不声称本轮已运行。

## 5个具体入口与准入缺口

|项|现存消费动作/代码入口|源字段、时钟、单位与缺口|现有测试及处理|
|---|---|---|---|
|股票/指数分钟（首选）|`research_lab/intraday_window.py:quote_minute_window/minute_window`；`intraday_reads.py:execute`消费并记录窄窗口、覆盖率与私有证据|`stocks_1m`/`cn_index_1m`: `ts,symbol,close`。读取器按Unix毫秒、上海时间、左闭右开、1–64证券、单连续交易时段≤60分钟读取。当前真实股票页脚`ts:int64`，其余列不读。分钟标签边界/全桶何时可知仍须区分；此验收只证明事后窗口读取，不宣称盘中可用|`test_intraday_read_scope.py`：正常读、跨午休拒绝、源/范围变更拒绝、预算前置、缺格/非法值分离、重复调用与进程恢复；`test_intraday_trade_window.py`覆盖逐笔半开窗口。直接复用，无需物化|
|财务六指标|`stock_research/evaluation.py:93`按`announce_date`及截至时刻裁取；`stock_research/profile.py`、`data_sources/router.py:get_financial`、`financial_derivation.py:derive_financial_records`消费ROE/毛利率/净利率/负债率/收入同比/净利同比|`cn_financial_indicator`、`cn_fin_statements/income,balance`。先按同证券/报告期/合并范围/币种连接，比例统一百分数；同比同比期，ROE明确归母权益均值分母。不能用报告期替代披露时刻，不能用当前修订倒灌历史；现存消费以公告日23:59:59保守门槛，只有日期不支持盘中原披露精度|`test_financial_derivation.py`、`test_financial_history.py`（幂等、来源质量、API、本地优先）、`test_stock_evaluation_local.py`。已有11月逐项复算依据；先做小范围当前事实，不自动认证历史修订|
|日级资金|`market_discovery/capital.py:250`读取`stock_moneyflow_daily_v2.net_mf_amount`，算板块净流/广度/龙头；`readiness.py`要求直接值|`cn_mainflow_1d`: `trade_date,symbol,today_main_net_inflow,today_mega_order_net_inflow,today_large_order_net_inflow`等；万元×10000为元，占比1表示1%。**主力净额不是现存旧源全净额**，也不提供毛买卖额、盘中累计或机构身份；`_source_amount_to_cny`只接受已列旧源，不能仅插新source_id绕过。无披露时钟字段，日终交付时点待验|`test_capital_flow.py`（错日/重复拒绝、幂等、单位与覆盖）、`test_market_discovery_capital.py`（时点成员与直接单位）。先登记原生语义；真接雷达必须明确改为主力净额指标，不能同名替换|
|海外宏观|`data_history/overseas_facts.py`已有GC/SI/HG/CL及DGS10事实规范、持久化；`research/daily_brief.py:_overseas_context`消费领域映射后的事实|真实`cn_rate_cn/us_treasury_yield/full/all.parquet`有`date:date32,tenor:string,yield:double`，收益率单位%。10年期限是候选，不可直接改名FRED DGS10；它是另一来源，须核期限值、序列定义、日历、公布时刻。当前表无available_at/版本；简报仅`observation_date<=国内交易日`不足防美国当日尚未公布信息。商品还要核实际合约/主连、币种与报价单位|`test_overseas_facts.py`验证源日历不与A股日历混用、单位保留、幂等。先登记来源序列；有可用时刻证据后才接当期简报|
|期货与公司行为（目录优先）|期货没有现成正常读取操作；`intraday_reads._operation`仅支持股票/指数分钟、成员、A股逐笔。分红在本次检查的评分/资金/简报入口未见独立消费者；既有日线复权已用因子|真实期货`cn_futures_1m/bars`：`ts:timestamp[us]`、`symbol,real_contract,OHLC,volume,amount,open_interest`；与股票毫秒/六位股票键/日盘限制不同，不能塞入现有分钟reader。须另核夜盘交易日、真实合约、乘数、量额单位、主连换月。**现场发现分红已扩字段**：`available_at,version_type,document_id,evidence_status,is_realized,cash_per_share,realized_cash_per_share,yield_price_day,eligible_shares,evidence_url`；旧11月字段清单不是当前完整源契约，仍未核实际修订原行|现有分钟测试不覆盖期货夜盘；现有财务测试不认证公司行为修订。分红、预告/快报修订、期货先元数据登记，待具体消费动作后做一份原披露+修订或夜盘窗，避免预建大库|

依据：`v2/docs/audits/qdc-library-2026-11-19/local-fields-01.md`、`local-fields-02.md`、`local-fields-03.md`、`base-comparison.md`、`sole-source-feasibility.md`；本轮另读取5份当前Parquet页脚，旧库存行数不可当当前覆盖结论。

## 最小真实分钟验收形状与权限

在`v2/backend`工作目录，用项目`.venv/Scripts/python.exe`运行，避免根`app.py`抢占`app`包：

```python
from datetime import date, time
from app.research_lab.intraday_window import quote_minute_window, minute_window
args = ('stock_minutes', date(2026, 12, 1), time(9, 31), time(9, 32), ['000001.XSHE'])
q = quote_minute_window(*args)
result = minute_window(*args, expected_quote=q['quote_hash'])
```

本轮仅执行了上述`q`预检，未读取价格行：`partition=2026-12-01`，`projected_bytes=6095310`，`row_groups=12`。虽然最终只取单股一分钟，Parquet行组横跨证券/时段，实际投影扫描约6.1MB；不把最终1行当扫描量。三列固定裁列，128MiB/64行组预算内；真实返回是否1行由后续正常读取判定，不能由页脚保证。

只读reader本身没有额外授权写入要求，可按任务授权执行，不需要模型/方法。`intraday_reads.execute(root, project=..., chain=..., round_number=..., review_version=..., work_binding=..., intent={op:'minute_window',table:'stock_minutes',day:'2026-12-01',start:'09:31',end:'09:32',symbols:['000001.XSHE']})`则是完整研究账本入口：必须从当前role journal获取真实work/review绑定、开放项目、有效chain/round，且会写本地锁和ledger；禁止为此次工程验收伪造绑定。可先用只读reader验收，再按真实研究生命周期验完整入口。

正常读取后应检查：恰好单证券、时间满足[09:31,09:32)、毫秒网格、无重复键、close正有限或明确缺失、quote与源版本一致；预检/读取前后源版本变化应拒绝。没有财务版本、海外公布时钟或期货夜盘证据时，目录登记不等于对应方法获准。

## 后续真实原卷读取与端点验收（已执行）

沿上述正常`quote_minute_window → minute_window`读取真实原卷，`expected_quote`固定为本轮预检的`97d37b2e7e312a6fd29ece40650dd50a876e61827ce0cbf403e3377f5a151911`。返回1行：`000001.XSHE`、`ts=1796088660000`即`2026-12-01T09:31:00+08:00`、`close=12.15`。三列投影扫描估计6,095,310字节/12行组；前后预检及源指纹一致，身份、时间范围、网格、重复、价格检查均通过。证据：同目录`intraday-real-reader-verification.json`。

边界另走一次相邻正常窗口`[09:32,09:33)`，返回1行09:32标签、close=12.09；该标签未出现在前窗，确认结束端点排除、下一窗起点包含。截止09:31:30的未完整分钟请求在预检被拒绝，尚未读行。

**解释限制**：上述半开区间裁的是源的时间标签。reader没有分钟桶结束/实际可用时刻的判定，也没有观察时钟参数；仅拒绝秒级边界不等于证明09:31标签整桶在09:31已知。此结果只能声明历史分钟标签窗口读取通过，不能声明盘中实时或当时已知。两次真实读取各投影约6.1MB，没有另建缓存/事实库。

此次是**真实原卷经工程读取器验收**，不是研究Agent自主调用，也不是新业务库已切源；无角色ledger写入、无方法/模型运行。既有测试仅复用其契约说明，本轮未额外运行pytest。
