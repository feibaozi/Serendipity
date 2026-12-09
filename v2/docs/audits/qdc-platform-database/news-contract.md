# QDC 新闻接入合同与只读核对

2026-12-08。依据[数据库施工 SOP 包 8](../../plans/2026-12-08-qdc-platform-database-construction-sop.md)及[原稿 §4③、§8③](../../2026-12-05-qdc-platform-data-design.md)。本次只读盘点与源码核对，未改应用代码、入库、模型调用或投递。

## 当前真实输入

源根为 `D:\数据\QDCData`，新闻相关目录实际有 `imai_news`、`news_flash`、`news_cctv`。首批以统一新闻库明确身份和精度；另两类须独立核合同后选择。

| 输入 | 实见结构与数量 | 对接含义 |
|---|---|---|
| imai_news/full/2026.parquet | 956,430 行 | 年卷可能与月卷重叠，不能逐文件累加为新闻数。 |
| imai_news/full/2026-11.parquet | 67,125 行 | 与年卷按材料键、内容版本比较，先处理同值重叠与异值冲突。 |
| imai_news/full/2026-12.parquet | 6,328 行 | 到货范围单独登记，文件月份与材料首发日期分别解释。 |
| imai_news 三卷 schema | news_id、source、publish_time、publish_precision、title、body、content_hash、available_date、available_time、available_rule、is_repost、origin_news_id、rule_version | 原发布、精度、供应方可用时点和平台观察分别保留。该 schema 没有 URL，也没有证明 body 为完整原文的字段。 |
| news_flash 月卷样本 | source、ts、title、content | 没有统一库的显式身份、精度和转载字段，不能直接沿用全部统一库语义。 |

本机字典描述统一库为“四个来源合并、按首次发布时间去重”的财经新闻。它没有在本次读取的描述、须知和问答中给出时区合同；无偏移时间的规范化需复用已核来源合同或补充供应方依据。供应方 `available_time` 不能直接成为平台 first_seen_at。

## 原单篇验收能否映射

[2026-11-09 真实单篇回执](../2026-11-07-news-cost-stage2/source-low-live-acceptance-20261109/README.md)使用《港股存储芯片股集体调整 江波龙跌近6%》，平台 news_id 为 `5dc52bf7c1861055730489f592ff23540e2244478ac80c01f6fe082d91da559b`。正式库以只读连接按主键查询，该材料仍保留，source_id 为 `datahubco/news`。

按完整标题在三份统一库分卷只读取所需列，年卷命中 1 行，11、12 月卷均为 0 行。候选 QDC 材料如下：

- news_id 为 `e8844c10dae0ad84bb385ea9c2c6a4dd`，source=em。
- publish_time 和 available_time 均为 `2026-10-08 11:16:40`，publish_precision=second，available_rule=intraday->T。
- is_repost=false，origin_news_id 等于自身 ID。
- 标题及发布时间与原平台条目完全一致。
- 原平台 summary 为 98 字符，content 为空；QDC body 为 88 字符。去首尾空白后与两者均不相同。

因此已找到同标题同时间的候选，尚不能认定为同一内容版本。旧源解析、筛选、导航结果可复用为比较样本；QDC 候选接入后的同题端到端仍须单独验。不能替换原件后沿用旧精读成功标记，也不能按标题和时间把两份内容强制合并。内容差异的实际语义及是否来自摘要裁剪，本次未作判断。

## 现有实现可直接复用什么

| 现有代码 | 已有行为 | 接入时的用途 |
|---|---|---|
| [data_history/news.py normalize_news_record](../../../backend/app/data_history/news.py) | 规范化标题、summary、content、来源及日期，计算材料内容身份和原观察哈希。完整相同文本与同一发布时刻可去重；不完整条目还纳入来源文章键。 | 复用现有下游字段和内容标准化，但须为 QDC 外部身份、精度和修订增加明确入口。 |
| 同文件 upsert_news_records | 在一个事务中写 raw、source_observation、intake_state。raw 同 news_id 不覆盖；重复观察只前推 last_seen。 | 复用原文、观察与生命周期表，避免另建第二套新闻业务管线。 |
| [event_profile_store.py ensure_profile](../../../backend/app/news_policy/event_profile_store.py) | material 摘要与已有 input_hash 不符时返回 source_changed；已有成功结果可复用。 | 保留成功输入冻结。新内容必须明确创建新版输入和定向工作，不能静默覆盖旧 material。 |
| [standard_readings.py](../../../backend/app/news_policy/standard_readings.py) | 按截至时刻和材料选择解读，读中变化可返回 source_changed_during_reading。 | 复用对象判断与读取保护。 |
| [reading_contract.py](../../../backend/app/news_policy/reading_contract.py) | 引用绑定指定材料字段及字符区间，区分摘要与全文，未知不能改写为未发生。 | 新材料确认版本后继续用现有引用与证据规则。 |

## 需要修正的实际缺口

1. **外部稳定身份未采用。** normalize_news_record 当前自行计算 news_id；_source_article_id 由来源、URL或标题、发布时间计算，未使用 QDC news_id。标题更正或补 URL 会改变该观察键。应把 QDC 外部 ID 显式映射到平台材料版本，版本变更仍能连回同一外部材料。
2. **时间精度会丢失。** _normalize_published 会把纯日期补成零点，normalize_news_record 没有采用 publish_precision、available_rule 和 origin_news_id。QDC 入口应先保留原精度和可用时间依据，再让读取方按用途决定能否进入盘中截面。
3. **补链接与正文更正尚未分流。** raw 的 ON CONFLICT DO NOTHING 不会补 URL；观察重复只更新 last_seen。正文改动通常生成另一个内容 ID，但没有建立它与旧外部材料的替代关系。需要明确元信息更新、正文新版及撤稿三类操作。
4. **入库成功与解读待办尚未在该入口统一提交。** upsert_news_records 不同时生成包 8 所需的按版本消费待办。应在其事务边界内记录必要处理，历史回填只登记，不能因到货自动触发付费任务。
5. **原文完整性、时区、撤稿没有现成结论。** 统一库 body 不等于已证实全文；缺 URL 保留缺项；本次 schema 没有明确撤稿字段，不得把源卷缺行解释为撤稿。

## 最小施工衔接

- 新的 QDC 读取入口只负责稳定分卷选择、选列、原键冲突、字段映射和版本识别，沿用 SQLite 原文及观察存储。先对年卷和月卷重叠键做同值合并；无法确定优先级的异值保留冲突。
- 在现有 news.py 内提供受调用者事务控制的入库步骤，将 raw、观察、QDC 外部身份对应、内容替代和消费待办一次提交。现有调用者继续通过该统一步骤。外部键使用数据集/必要子表命名空间和 QDC news_id，正文版本以标准化内容决定。
- 平台 first_seen 取实际接收；publish_time、precision、供应方 available_time 分开保留。来源时区未核或只有日期时返回相应用途限制。URL、正文来源性质和原发布者随材料保存，图谱只提供对象身份及绑定。
- 既有事件解析、筛选、导航、对象解读继续消费明确的材料版本。仅补链接只更新读取入口；正文更正只使引用该版的判断和成品待复核。付费执行沿既有授权入口。
- 用现有对象读回、共享判断和已保存报告完成同篇消费对照。保留旧成功结果和正文，按新材料的真实版本验新增路径。

## 收口样本

| 场景 | 通过时能观察到什么 |
|---|---|
| 年卷/月卷同键同值 | 一份平台材料及一份有效处理结果；观察可追加，解析请求不增加。 |
| 同外部 ID 正文改变 | 旧原文和旧判断仍可读，新版指向明确，受影响消费待复核；无关对象和历史报告保持可追溯。 |
| 同版只补 URL | 原文内容身份和成功解析继续复用，链接可用，模型请求为零。 |
| 同题候选内容不同 | 原港股快讯与 QDC 候选并列比较；只有明确内容对应后才说明能复用哪一层证据。 |
| 日级、未知时区与转载 | 元数据可读但不冒作盘中已知；首发与转载分别保留身份，关联说明有来源依据。 |
| 重复通知与失败分支 | 按材料版本防重；未完成待办可续，独立材料可继续，历史回填不自动外发。 |

上述均为施工建议，尚未完成 QDC 新闻隔离入库、真实同篇贯通、前端展示或自然到货验收。

## 已实现的隔离 payload 入口

后续工程实现新增 `app/platform_data/news_import.py`，提供 `initialize_news_intake(conn)` 和 `ingest_news(conn, records, namespace=..., observed_at=..., source_timezone=..., historical_backfill=True, authoritative_replacement=False)`。现有 `data_history/news.py` 抽出 `write_normalized_news_records(conn, normalized)`，原有 upsert 继续复用同一写入步骤。

辅助表 qdc_news_version 保存外部身份、内容版与元数据版及现有 news_id 指针，qdc_news_current 指向当前组合，qdc_news_pending 保存本地待办。正文只存既有 raw。原文、来源观察、生命周期、外部映射及必要待办同事务提交。同外部身份异内容须由调用者明确确认权威修订，单批异值冲突拒收；正文旧版保留。URL 变化只更新入口，内容版复用。日期精度或来源元数据修订留版本，有需要时记元数据复核待办。无精确时刻或未核源时区时 raw.published_at 为空，原时间及精度保存在元数据，待办标为时间待核。历史回填默认只登记。

7 项新隔离测试末次通过，覆盖重复、URL补齐、正文替代、日级时间、明确时区、待办失败回滚和单批冲突。原新闻历史及导入回归曾31通过、1失败；失败项把UTC与上海同一时刻直接按日期字符串比较，在本机跨日失败。已修正测试为比较带时区datetime，未改产品时间行为，该项和新fixture联合8通过。测试进程只使用独立临时库，沙箱HTTP挂起组已停，外部回归的实际结果分别记录。

这一入口接受已选择的 QDC records。分卷变化发现、输入清单持久化和真实QDC材料经原管线消费尚未接入；未写正式库或D盘，未触发模型、报告生成或知识投递。正文完整性、未知源时区和原快讯内容差异仍按前文保留。

## 分卷选择与实际时点过滤补验

新增 `prepare_news_import(source_root, external_ids)` 按外部 ID 读取统一库分卷，复用现有稳定读与内容指纹。年卷/月卷同 ID 同值合并，异值无权威顺序则拒绝，缺 ID 明确返回。`ingest_prepared_news(conn, prepared, ...)` 要求选择非空且所需 ID 齐备，单份分卷清单保存在 qdc_news_import，版本记录保存指针。清单、原文和映射、待办共事务提交，失败全部回滚；每条材料没有重复保存整份文件 schema 或 hash 清单。

实际批选择函数 run_news_batch 只采用 n.published_at，没有 event_date 补午夜。新增两项调用该函数的盘前测试：日级材料以及无源时区的秒级材料均被 invalid_source_time 跳过，未进入处理流水线。正常列表按平台 first_seen 展示材料属于日级浏览，不能据此声称盘中已知。当前新模块共10项隔离测试通过。

秒级且时区已核的材料还需核对另一边界：现有批选择未独立比较 QDC available_time。若它晚于发布时间，仅保留元数据尚不足以阻止提早进入批次。该差距已报主代理，未将发布时间替换成可用时间来隐藏含义差别。

## 可用时点与语义元数据修订已补验

主代理确认后，已在 `news_policy/batch.py` 的实际候选选择处调用 `news_available_at_cutoff`。它仅对 qdc_news_version 登记的材料生效，按具体 retained news_id 查对应元数据；不借当前外部映射覆盖旧内容版本。发布时间、供应方可用时点和平台 first_seen 分别判断。available_time 晚于 source_cutoff 则跳过；缺少精确可用时点或无已核时区时标未知并跳过。来源纯日期不补零点，旧非QDC来源继续按原合同处理。

同时修正语义元数据冻结：除 URL 外，发布时间、精度、来源、可用时间或规则变化均参与平台材料版本身份。正文 content_version 独立保留，语义元数据变更生成新 raw 行，旧 published_at/source 不被改写。仅补 URL 复用内容材料并更新入口。metadata版本及输入清单仍各保存一次，版本指针可反查来源。

15 项当前隔离测试通过，包含旧内容与当前替代内容有不同available时间、语义元数据待办失败后旧current/raw不变，以及直接调用真实batch验证“早发布、晚可用”在盘前零pipeline调用。原batch、daily及新模块联合 **46项通过**。旧news历史导入回归中修正的跨时区测试仍仅改变测试比较方式。尚未做真实QDC隔离入库和同篇下游贯通，不将上述固定夹具计为正式通过。

## 真实材料接入与正常消费门口补验

后续已将上述真实候选保存在`news-current-isolated.sqlite`，原文、QDC版本及输入清单各一份，历史回填pending为0。当前retained news_id为`c2b8ca32fe5227555707af33cf71d330a66646c668378fc25aea9458d37dfbad`；外部ID及来源原时间未变。先前入库回执见`news-current-intake-verification.json`，不是另选一个同标题材料或继承旧解读。

2026-12-08补验直接复用SQLite一致性备份，沿正常`dispatch_profiled_channels`接入该真实原文。结果为`source.status=input_invalid`、`source_metadata_incomplete`，coverage_complete=False；source/shared executor、prepare/召回准备和shared submit均零调用，任何进入即失败的记录器未触发。原库SHA和隔离副本全表逻辑指纹/计数前后相同，无新任务、解读或报告；没有重新扫描/导入原卷。具体回执`_tmp/qdc-business-db-20261208/news-gate-real/verification.json`与可复验脚本`verify.py`。

真实原因仍是源publish_time/available_time无偏移、source_timezone=null，因此raw.published_at=null，不能进入要求明确来源时刻的解读合同。预览可读的正文并不等于盘中可得。此项证明真实材料在正常入口合理受阻，并把缺口定为来源时点证据；它不证明正向同篇解读、跨对象交付或报告链通过。不补造时区、不改新闻路由，不把固定回件或安全停止计作完整验收。
