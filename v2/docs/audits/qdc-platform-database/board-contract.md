# 首批东财板块事实合同

2026-12-08。仅隔离工程接入，依据[原稿 §3、§8①](../../2026-12-05-qdc-platform-data-design.md)及[历史三表实测](../qdc-library-2026-11-19/base-comparison.md)。

## 当前源与读取约定

源为 `D:\数据\QDCData\cn_board`，只读。dc_index/full/all.parquet 有 ts_code、trade_date、name、idx_type、pct_change 等；dc_daily 按月分卷，有 ts_code、trade_date、OHLC、pct_change、vol、amount、category；dc_member 按月分卷，有 ts_code、trade_date、con_code、name。trade_date 实见为 Arrow date32。首批标准身份为分类体系 eastmoney 加原板块代码；同名板块属于其他体系时使用独立身份。

标准目录保存名称、分类和目录 pct_change；行情保存 close 和 dc_daily.pct_change。两者各自保留，不择值补齐。本次未消费 vol、amount，也未补其单位。成员按板块、当日和成员代码去重，日期精确匹配。观察到成员行仅记 observed_incomplete；未取得权威完整名单证据。零行记 unknown，不能解释成空板块。

## 真实样本

2026-11-04 BK0145.DC：目录 pct_change=-1.46，行情 pct_change=3.21，选到447个不同成员代码。新模块已从原卷读取并在项目临时隔离库发布，回执为 `_tmp/qdc-business-db-20261208/board-verification.json`。此处计数是输入观察，未验证历史应有证券池、停牌、成员与个股日线连接后的有效数或排名。

## 存储和版本

board_publication 保存选择范围与分卷指纹。目录、行情为独立类型表，仅值变化时追加自然键修订。成员集合按板块日建立版本；名单未变时复用，名单变化时保存该版不同成员。来源当日缺成员时保留旧版历史，但新版查询返回 unknown，避免沿用旧名单冒称新观察。明确撤销或完整名单的准入规则仍需后续业务合同。

接口 prepare_board_import(root, boards, start, end)、publish_board_import(path, prepared)、read_board_day(path, publication_id, board, day)。文件稳定检查复用已有只读分卷读器，所有选中文件在准备末尾再核指纹。读取旧版按固定publication取值。

## 验收边界

5项隔离测试通过，覆盖目录与行情不同值、成员去重、缺成员、同名不同体系、同值新清单不复制事实、行情更正保留原值，以及后续缺成员不误用旧名单。真实样本只读预览及隔离发布已通过。来源冲突检查在准备阶段按声明键执行。

包7仍缺现有市场发现和简报实际入口集成、成员对日线的连接分母、排名重评与页面实显。本模块未修改评分规则，未写D盘目标库、正式库或QDC原件。真实历史时点可知性与源名单完整性继续未知。

## 正常消费者接续

新增 `PublishedBoardReader(path, publication_id, stock_rows_reader=...)`，发布范围由平台绑定，证券日线读取器一次接收去重成员列表及同日日期，返回带 symbol/trade_day 的记录。观察按成员左连接，分别给 observed_member_count、matched_member_count、unmatched_member_count；应有历史分母仍为 null。异日记录不进入匹配，同日同证券异值冲突明确拒绝。当前成员完整性未证实，member_ranking_ready 恒为 false。

`reader.observations(trade_date)` 返回简明板块行情观察列表，可供简报消费；`reader(trade_date,sector_type='all',sector_code=None,sector_source_id=None)` 返回现有市场发现就绪结构。`get_market_discovery_readiness` 已接受 published_reader，正常 API `/market-discovery/readiness` 的 published_board_reader 依赖可在隔离应用覆盖。省略注入时，原未切Choice路径继续按其原规则验证。

新来源始终标 eastmoney；明确请求Choice却绑定东财时拒绝。源只有当前修订的事后观察，因此 future_data_used 为 null，time_mode 明确为 retrospective，不能冒称严格历史时点无未来修订。行情可以观察，整体成员排名仍 blocked。已有前端若硬编码Choice入参，须在对应范围接线时更新，不能靠改身份伪装。

3项新增测试通过，包括正常readiness服务及实际HTTP依赖；与原Choice/readiness联合10项通过。包含数据读同版、目录与行情分别显示、左连接匹配/未匹配、历史分母未知、缺成员但价格可读。简报接入及真实页面仍由主代理继续，完整市场异动排名尚未通过。

## 局部缺失口径补充（2026-12-09）

上一段“成员不足、整体排名 blocked”只适用于依赖完整成员分母的**全体成员排名**，不能作为整个板块数据产品的总开关。现行原则调整为：

- `dc_daily` 的板块走势/涨跌独立于成员名单完整度，可继续展示。
- 已取得的成员和匹配行情继续展示与统计；缺行情的成员逐项标出，不将其他成员删掉，也不补造其涨跌。
- `observed_member_count`、`matched_member_count`、`unmatched_member_count`照实显示。历史应有分母未证实时仍为 `null`；这只禁止声称“全体成员排名完整”，不禁止板块走势和已观测成员的部分结果。
- 若业务提供观测子集统计，须明确标签及分母是已观测成员；是否足以回答某个研究问题由单 Agent 判断。平台不通过一个恒 false 的总闸门替代该判断。
- 缺失状态至少能区分尚未取得/待更新与来源更新后明确无记录；休市或停牌须有对应日历/状态依据。不得把导入时间作为行情的市场可见时间。

**实现状态仍待验。** 当前 reader 中 `member_ranking_ready=False` 的事实保持不变，本文不是代码已修复的证明。包7按施工 SOP 复用447/446/1样本先修正正常消费者，使板块行情与其他已观测行不再被一个成员缺失隐藏，再验完整分母未知时的全体排名边界。
