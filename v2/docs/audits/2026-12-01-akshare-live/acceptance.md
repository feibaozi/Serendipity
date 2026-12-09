# AKShare央视实时入口隔离闭环验收

2026-12-01，S4。结论：本轮实时AKShare央视正常入口→隔离事实库→日级候选→Agent筛选→逐件投递→维护Agent接手→差异待审/不改及出处回查通过。正式投递未开启，Relay阻点独立保留。

## 实时入口与隔离边界

[入口回执](entry-receipt.json)、[完整响应](normal-entry-live.json)、[调用脚本](normal_entry.py)：调用既有GET /news-policy/window路由处理器（不是浏览器UI验收），显式source_id=akshare_news/news_cctv，窗口2026-11-30，prefer_history=false，page_size=100。正常router/read_source与AKShare实际联网，未mock供应商、未重放、未从存量新闻回退。结果ready、15条、有正文，非截断分页。事实入库复用既有upsert，15条仅写news-isolated.db。

router的审计元数据连接只读正式库且query_only，init_db在测试作用域内禁用；新闻正常写连接明确重定向隔离库。正式库大小/mtime不变，未执行40GB全量哈希，不声称取得全库哈希证明。D盘/private未访问，来源配置/正式环境变量、正式进程、调度和图表服务未改。

## 日级准入与真实Agent判断

15条均保持synthetic=false，time=2026-11-30，保留precision=day、原始值、来源时区/契约和日期区间，不生成日内发布时间。源报道不等于独立验证了其中每一事实。逐候选清单见[candidate-delivery.json](candidate-delivery.json)。

独立维护Agent只拿demo的README和相关规则，自行发现selection_queue.pending，选择本区skills判断，未由开发者预选目标页或填答案。结果见[维护回执](maintainer-receipt.md)、[机器回执](maintainer-receipt.json)、[15件筛选](maintainer-screening.json)、[逐入口处置](maintainer-dispositions.json)：15候选，2投递、13不投、0hold；vault.begin自行发现2入口，1不改，1原油运输风险补记待用户审核。没有调用review，0采纳；再次巡检0新件。

人工复核：电力市场交易量不等同总用电/GDP/盈利，Agent不改市场区间；原油提案仅记录报道中单方回应及出口条件，明确未确认停火生效/海运恢复/出口增加，不改中期供需和价格方向，也不推断黄金。日级日期不推断同日先后。新差异仍须用户审核，不以开发验收替代批准。

## 收包核验

[可复现核验脚本](verify.py)、[程序回执](program-verification.json)：本批15件实时响应/隔离库/候选逐项对账，非合成且日期精度一致；同候选再提交身份不变、不重写；四页全是重点且与冻结基线哈希相同；无review批准记录，新提案本地来源链接存在。隔离副本包含工作区既有图表封存件，原图表入口不缺失，未重跑图表实显。

本轮没有修改生产实现代码，未重跑此前已通过的17项回归、旧55件、Relay请求或桌面演练。只检验新增实时入口与本批数据下的交接。程序证据、Agent判断与人工复核分别记证，不互相替代。

## 待审与下一步

[原油隔离差异](demo/分区/Serendipity/审核/b1d19218bfc342f8cb5d9071c4f9267c45b3b703ddd1f4e6832a9b60573de6d2.md)待用户审阅，不写主库。Relay原端点404阻点仍在[原回执](../2026-12-01-relay-live/acceptance.md)，不阻塞本次独立AKShare验证，也不记作恢复成功。

唯一下一步：S4汇总有限正式接入候选的就绪范围与待审事项；用户独立批准S5前保持正式投递关闭。当前不要求等待Relay，不启动系统调度。
