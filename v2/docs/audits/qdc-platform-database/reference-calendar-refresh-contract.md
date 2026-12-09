# 日线产品参考日历自动承接

2026-12-08。隔离库工程合同；未启用生产、未重算研究。当前消费者仅为日线观测覆盖，未接入股本、因子和停牌计算。

## 输入与接口

`prepare_reference_import(source_root, symbols, start, end, components=None)` 默认仍准备四族参考事实；日线更新指定 `components=['calendar']`，只读身份与日历，不让未消费的估值、因子、停牌文件阻断价格。准备件必须记录绝对 `source_root`；发布在创建SQLite前拒绝源根内的目标。旧已发布manifest照常读取，旧未发布准备格式不再支持。

`run_daily_update` 沿既有作业运行，不增加填报或配置层。它读取该日线库已有产品的 `reference_path`，只处理与请求显式市场及日期相交的参考目标。目标必须在平台库父目录内、QDC源根外；无参考绑定的库保持纯日线。`production_enabled=False` 不阻止影子更新，也不会被自动开启。

## 提交顺序与恢复

1. 事务外裁列、校验源稳定性及自然键冲突；先在配置的参考SQLite发布不可变calendar版本。
2. 将已提交参考版本作为 `reference_publications` 传入 `publish_daily_import` / `import_daily`。日线事实、日线发布、pending与产品两种当前指针在同一短事务提交；复用原日线批次也执行参考推进。
3. 只查询 `reference_calendar` 的发布区间与产品稳定exchange/date相交的真实修订。仅参考manifest变化或同值到货不推进产品；同一SSE日历修订影响不同股票的SSE产品，无关市场或日期保持原指针。
4. `daily_pending` 仅通知真实价格变化。calendar-only只推进产品参考指针，不重新打开旧价格待办、不伪装成旧价格键再次变化。当前观测覆盖每次请求读取产品组合；参考变化的自动缓存指标通知尚未接入，本次不声称全平台指标重算，也不为不存在的消费者增加队列。
5. 日线事务失败时所有产品仍读旧组合，预先落盘的参考版本只是未被该组合采用的输入。重试复用参考发布，不重复写同值事实。不做跨库2PC。

暂停保留最后组合。恢复在同一产品更新事务中，分别按稳定证券/日期查询日线typed修订，按稳定exchange/日期查询参考calendar typed修订，追赶有效组合；不扫描研究历史或任务日志。

## 读取与异常

当前reader每次调用解析一次产品组合。exchange来自产品稳定显式别名市场命名空间：`SH/XSHG→SSE`、`SZ/XSHE→SZSE`，不用代码前缀。日期窗口来自稳定产品定义，再按明确参考pub上界读取共享calendar；最后一个参考batch manifest不是整库覆盖目录。固定旧reader继续原固定参考上下文；封存价格快照继续原pub与投影。

缺日历或无选中日历行时，价格可独立发布，返回 `reference_updates[].status='not_updated'` 与原因，参考指针保留。源中未确认/空日历状态原样保存，覆盖为unknown，不补造确认或工作日。非法类型、解析失败、冲突及参考发布错误不阻断价格；返回原因及 `evidence_path`，在平台侧 `reference-update-incidents/<id>/` 保存错误JSON和错误后捕获的identity/calendar副本，并明确捕获失败项。价格自身缺分区或解析/事务错误仍按原合同阻断，保留旧发布。

## 验证

专属 `test_platform_reference_refresh.py` 包含10项：投影与源目标拒绝、同批复用的跨股票共享日历推进、固定reader保留旧版、同值重试、价格复用/真实更正两种提交故障的整事务回滚及参考复用、暂停恢复、解析失败现场、无关日期/同值发布不推进、缺日历保留旧绑定、calendar-only不重开旧价格待办而真实价格变化新增待办、较小批次保留稳定窗口。

专属及既有daily/reference合计47项回归通过；current/reader/snapshot与专属合计26项通过。pending语义反向测试先按预期失败，再删除参考变化重开旧价格待办的行为，最终47项通过。测试仅写项目 `_tmp/qdc-business-db-20261208`；HTTP相关测试以独立basetemp提权运行，避开Windows沙箱socketpair问题。warning来自既有pytest cache配置与Starlette/AnyIO弃用提示。

本合同不代替真实自然到货、正式切源、股本/因子/停牌消费者或旧研究重新计算验收。
