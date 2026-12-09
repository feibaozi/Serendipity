# 首次有限范围正式切源回执

2026-12-08。用户明确批准贵州茅台2026-12-01至12-07的OHLC和成交量切源，继续包6；不扩大范围、不重算研究、不重发模型请求。本回执对应[获批提案](first-cutover-proposal.md)；**包6只在该范围通过，完整数据库建设尚未完成。**

## 实际启用状态

- 实际统一库为`D:\数据\SerendipityDATAbase\daily-pilot.sqlite`，仅`cn-daily-observation-december`为production_enabled=True，固定窗口600519.XSHG、12月1–7日、发布2；参考库同目录reference-pilot.sqlite，参考发布2。九月产品仍False，旧事实未修改。
- 根`.env`仅追加非敏感配置`SERENDIPITY_DAILY_FACTS_DB`，其他既有字节保留。首次预检因文件末尾无换行退出，尚未写入；修正追加分隔符后完成唯一激活动作。没有新增配置层或修改其他密钥。
- 正常API为`http://127.0.0.1:8703`，真实主库为项目`data/serendipity_v2.db`，没有数据库替身或FastAPI依赖覆盖。正常前端为`http://127.0.0.1:5173`，沿原Vite配置代理到8703。
- 本次正常API使用uvicorn既有`--env-file .env --lifespan off`参数：加载持久配置，禁止自动启动封存研究后台worker。未启动研究方法、模型或队列重发。API和前端保留运行，不再保留隔离8817服务。

## 生产实际验收

| 动作 | 结果与证据边界 |
|---|---|
| 正常data-router/stock-daily，SH、XSHG、裸代码3种写法 | 均返回pub2的5条，与D库逐项OHLC、volume及NULL amount相等，source=qdc/local、is_fallback=False。 |
| 同入口查询12月5、6日 | 均为HTTP200、业务empty/local_daily_missing，records=[]，没有旧日线SQL或供应商入口。日历确认这两天休市；不冒称已实测自然开市缺行。 |
| 正常stocks/600519/evaluation，观察日12月7日 | 显示来源价格1532.88、4,323,000股，pub2；无当日证券池则market_universe_scope_missing，事实分、研究适配分和信号均为空。 |
| 正常evidence/facts | 读同一实际D发布的成交量，不从旧表补当前日线。 |
| 正常React个股研究 | 经实际库内候选和原生日期选择器查看12月7日，价格、股单位、来源及未评分状态实显。180日请求仍仅观察5日、174日日历未知；不是180日完整。其余旧财务等模块仍显示自己的既有来源，未切换。 |
| 原快照读回 | 九月pub1的21条、十二月旧prepare固定pub1的1条及更新后固定pub2的5条均可从既存Parquet和正常dataset.read读回，没有重做prepare或materialize。 |
| 原研究保护 | 原qdc-unified-volume-20261208会话262个文件指纹激活前后及正常前端访问后均相同，未结项、未运行计算、未发送模型请求。 |
| 移除观测后的正常启动 | 只替换本轮精确拥有的8703进程，移除临时PYTHONPATH观测，仍以持久配置读回5条pub2。前端保持正常运行。 |

被动观测没有拦截或替换供应商函数回件：使用Python调用观测及socket审计。专属生产探测区间旧日线SQL入口0、供应商入口0、API进程外部socket连接0。包括正常前端访问的完整观测区间，旧日线SQL及stock_daily供应商入口仍均0；同时记录到正常`market/snapshot`预取的2次既有Tencent实时行情入口，其category为realtime_quote，不属于本次历史日线切源。该链未修改，不能把日线零调用写成全平台所有供应商均零调用。socket观察仅覆盖API进程，不代表外部中转服务的全部网络。

原始证据在`_tmp/qdc-business-db-20261208/cutover-26/`：activation.json、production-probes.json、runtime-observation.jsonl、final-verification.json和对应启动/HTTP日志；一致性备份保存激活前daily/reference组合。初始被动观测进程40416/43688已结束；普通API父进程70688、正常前端40600，实际存活与子进程以当前端口及命令行核对，不凭陈旧PID重启。

## 使用与停发

在正常前端“研究跟踪→个股研究”，搜索并选择库内600519，再把证据观察日设为2026-12-07即可查看。也可用正常API `/api/v2/data-router/stock-daily?symbol=600519.SH&start_date=2026-12-01&end_date=2026-12-07`。工程方已完成验收，不要求用户重复操作才能判通过。

如需手动启动正常API（先核端口未占用）：

```powershell
.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir v2/backend --env-file .env --host 127.0.0.1 --port 8703 --lifespan off
```

沿既有前端`npm run dev`启动，原配置端口5173、代理8703。不带已批准共享库配置的其他API进程不属于本回执已验的部署实例。切源状态不是仅存在临时环境变量中，已在根.env及D库产品中持久化。

错版时保持本地路由启用，暂停该产品发布，显式保留可信pub2/ref2和暂停原因；必要时仅在产品元数据事务中恢复该组合，保留错误事实版。不要关闭开关后悄悄回旧API，也不要整库覆盖无关产品。现有set_daily_product_paused可暂停；改回明确可信指针属于管理员定向处置，不让Agent填写历史链。

## 剩余缺口

1. 仅这一证券、这一固定窗口和OHLC/成交量正式切源；不自动扩至未来日更、其他股票、全市场或其他域。跨窗只返回本地覆盖片段并显示partial，不拼旧源补足。
2. 成交额单位未知；换手率、完整排名、正式研究计算消费共享版、严格历史可知性、当日池及评分均未因此通过。自然开市缺行、自然改值与持续多轮交付仍缺真实样本；已有固定/隔离证据继续保留原级别。
3. 旧全市场接口无法排除单股时，命中日期的旧整日补取会partial/需拆分；旧采集/探测/写入守卫复用此前已验通用实现，本轮未再次真实采集。历史管理入口继续展示旧存储，不代表当前事实。
4. 配置的共享库不可读时，现有路由因无法识别其中的范围而对日线类保守报错；这类故障隔离粒度仍有限。本轮未制造正式盘故障或声称全业务互不影响。
5. 正常前端其他领域存在既有Failed to fetch提示，本回执只验该个股入口；不是整个前端无错误验收。新闻同篇正向链、完整板块排名、正式知识库采纳与其余事实域仍按原SOP待验。

本轮新增模型调用0、研究计算0；没有改变原研究结论、方法或输入，没有扩大正式切源范围。完整目标保持未完成。
