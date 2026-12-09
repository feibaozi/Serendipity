# 日线产品当前版本与范围

2026-12-08。本次仅离线新库施工；未写D盘试点、供应方源、正式库或生产配置，未运行模型/研究任务。

## 已实现

- 共享`daily_revision`自然键事实与修订，新增一张`daily_product`保存稳定产品定义及独立当前指针，不拆事实库、不增加调度器或版本谱系。
- 定义从显式初始发布派生证券、别名、起止日、映射版/时钟，记录规范单位与一般历史时点限制。导入批次的files、指纹、计数、原单位及单位未知说明仍只属于`daily_publication`，不会污染产品当前定义。
- 发布按实际变化键与产品证券/日期范围相交推进所有未暂停产品；无关证券/月份、同值或同批重投均不推进。重叠产品引用同键时共同接受真实更正。
- 事实、修订、pending与产品指针处于同一SQLite事务。产品指针写入失败时全部回滚，已更新的其他产品亦回滚。
- 暂停保留最后可信版本；恢复直接按产品证券及日期范围查询`daily_revision`最新实际影响版本，不遍历任务票据或历史日志。
- `production_enabled`默认False，仅为切源开关，不是公开数据读取权限；离线产品仍随相交变化推进。参考路径与发布ID成对固定保存。

## API

文件：`v2/backend/app/platform_data/daily_products.py`。

```python
create_daily_product(path, product_id, *, purpose, publication_id,
                     reference_path=None, reference_publication_id=None)
read_daily_product(path, product_id)
set_daily_product_paused(path, product_id, reason)  # None恢复
set_daily_product_production_enabled(path, product_id, enabled)
```

均返回含`product_id`、`purpose`、稳定`manifest`、当前`publication_id`、`reference_path`、`reference_publication_id`、`pause_reason`和布尔`production_enabled`的dict。新建产品使用调用者指定的初始发布版本；产品定义之后不被导入的小批次manifest替换。暂停恢复仅追赶共享库中已经完成的事实发布。

当前读取方每次请求解析该记录一次，再用稳定产品选择和明确publication上界读取共享事实；不能使用全库最新batch manifest作为所有证券/日期目录。冻结研究快照和旧报告仍使用其原有pub及冻结投影。

## 验证

先红：API缺失时4项测试按预期失败；定义尚复制批次证据时2项按预期失败。随后实现并收口：

```text
.venv/Scripts/python.exe -m pytest v2/backend/tests/test_platform_daily_products.py v2/backend/tests/test_platform_daily_store.py -q -p no:cacheprovider --basetemp=_tmp/qdc-business-db-20261208/products-checked
18 passed, 1 warning in 2.58s
```

6项产品测试覆盖：共享重叠更正、无关证券/月份不动、同值不动、定义稳定、旧pub原值、暂停恢复、两产品指针失败连同事实/pending全回滚、默认不开生产、创建/变更校验、初批单位未知不冻结到产品定义、参考绑定固定；另12项既有daily_store回归通过。warning来自禁用pytest cacheprovider后既有`cache_dir`选项，不影响结果。测试数据库均位于项目`_tmp`内，完成后清理。

## 待验及边界

- 正常HTTP/daily_reader及prepare固定版衔接已由主任务完成下节验收。正常路由接线现已隔离验收，正式启用仍待自然交付及范围批准。
- 参考日历自动承接已按[刷新合同](reference-calendar-refresh-contract.md)实现与隔离验收，不任取参考库全局最新版。其他参考消费者及缓存指标的定向刷新未接入；calendar-only不伪造价格pending。
- 稳定产品窗口不会因最新导入自动扩展；跨窗口业务需明确新的产品选择，不能从小批次推断扩大授权/业务范围。
- 九月产品仍未切。用户完成真实更新并批准后，另一个十二月1–7日产品已按包6启用，具体[正式回执](first-cutover-execution.md)与本节早期九月隔离证据分开保留。旧API读写/采集退出按实际生产开关和范围生效，未切范围保持现行读取，详见[路由合同](daily-routing-contract.md)。

## 后续正常入口与输入冻结验收

`stock_daily_product_reader(path, product_id)`每次调用只解析一次产品定义和当前版本；复用现有固定reader的响应/覆盖逻辑，不导入源数据或新开调度器。旧`stock_daily_reader(path, pub)`继续固定版。实际请求裁到声明产品窗口，越界明确partial；不能借共享库中其他产品的数据暗中扩展该产品范围。行级`publication_id`表示本次读面版本，`fact_publication_id`表示该值实际写入批次，不把旧值的写入批次误标为整个产品当前版。

隔离fixture经过正常evaluation与evidence HTTP：已在同一进程读过旧值，发布更正后下一次读到新值，旧固定reader仍返回原值。删除旧stock_daily_v2后新路径仍成功；读中发布时当前请求留在原版，下次才前进。别名和整月范围来自产品定义，最新一天的小批次不会截断它。相关current/reader/coverage/evaluation回归20项通过；产品单位及current专属追加回归9项通过。价格暂无明文币种，记录source_value；金额只有已规范的非NULL值才展示元，缺失不由初批旧说明补造。

产品输入通过原prepare_dataset/materialize：prepare自动保存当时明确pub与稳定选择上下文，materialize不再读取产品当前指针；审批期间再发布不会换掉已审输入。显式publication选择仍是合法固定读取。目录默认只返回产品精简范围/当前版/暂停/单位，批次细节按明确ID读取。专属及目录fixture验收20项通过；旧all-objects fixture写入session/index而实际读取shared.cache索引的失败现场已保留说明，现改用正常索引构建入口，断言未降。Windows临时stage.rename受限的那次失败经独立提权复验通过，未添加生产fallback。

在D盘既有daily-pilot.sqlite登记`cn-daily-observation`产品，仅改平台元数据，先做一致性备份，发布和事实内容指纹前后相同，21行原值不变，production_enabled=False。参考仍固定reference-pilot发布1。登记回执pilot-product-registration.json。

真实工程输入验证沿新产品目录→正常prepare→materialize，九月21行日期/volume/close与现有D发布逐值相等，price单位source_value，volume为股，未重建原卷目录、调用模型、授权计算或启动研究容器。真实常驻隔离API也已绑定该产品，返回最新成交量3,833,000股、pub1，生产开关仍关闭。回执real-current-product-verification.json及live-current-product-verification.json。真实Agent自主选择该新product_id尚未补验，旧真实自主发现publication的证据不能换标签充当本次通过。
