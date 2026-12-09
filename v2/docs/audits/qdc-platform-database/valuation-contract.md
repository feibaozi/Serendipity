# QDC 日级估值最小接入合同

2026-12-08，包10估值域限定范围隔离验收；不代表包10整体完成或正式切源。

## 字段、身份与时钟

只读根目录 `D:\数据\QDCData`，月卷 `cn_valuation_1d/full/YYYY-MM.parquet`。自然键为精确证券身份＋`trade_date`（交易日字符串）；沿 `cn_governance/listing_identity` 的 symbol 或 code6＋market 映射，不按名称猜测。首版仅准入沪深A股，拒绝B股及其他市场，避免将其币种套为元。

依据为本机 `数据字典.json`（2026-12-02生成、2026-11-28字典版；SHA-256 `843ce679a07125fdef88c0127b585b8f2f772f951c5bfa0fa440e6d5637c983a`），导入时逐项校验下列原说明。定义及单位在合同层保存一次，分卷指纹在发布清单保存，不逐事实重复。

| 原字段 | 字典原说明 | 标准单位 |
|---|---|---|
| close | 当日收盘价；A股为元/股，B股按交易市场报价币种 | yuan/share |
| pe_ttm | 总市值÷归母净利润TTM（倍） | multiple |
| pb | 总市值÷最新一期归母净资产（倍） | multiple |
| market_cap | 总市值；A股单位元 | yuan |
| circulating_market_cap | 流通市值；A股单位元 | yuan |

不重算供应方估值，不另存已有 `reference_shares` 股本。有限负PE及PB保留，NULL原样保留，非有限值拒收。字典称“历史行情、股本或财报输入缺失、分母为0时，相关比率为空”，空值不能填0。

`trade_date`只证明交易日归属。数据未给出本次估值上游财报的披露时刻、精确生效时刻和当时可知版本，`time_mode=current_revision_for_retrospective_use`，仅作当前修订的事后描述。发布序号是平台持有顺序，不能用作原始披露或历史截至T可知性证明。

## 接口与版本

`app.platform_data.valuation_import`：

- `prepare_valuation_import(source_root, symbols, start, end)`：显式根路径、证券和闭区间，PyArrow裁列及过滤；读取前后核稳定性，选择结束再核全部指纹。同键同值合并，同键异值且无权威顺序拒绝整批；不以行序决定正确值。
- `publish_valuation_import(path, prepared)`：显式隔离SQLite路径，拒绝写入源根；缺月卷、空选择不能发布。合同、发布清单和真正变化的事实在事务内提交。同一清单重投复用发布号；清单变化而值不变只留发布观察，不产生事实修订。源缺行不当作撤回。
- `read_valuation_day(path, publication_id, symbol, day)`：只读固定发布号；返回上述五字段、单位、`fact_publication_id`、状态和限制。新旧发布各自可读，不读源卷、不写库、不触发网络或模型。缺日返回 `missing_observation`，不猜测休市或停牌。

已有消费 `app/evidence/facts.py` 的估值字段可映射：`total_mv←market_cap`、`circ_mv←circulating_market_cap`，`close/pe_ttm/pb`同名；`value_unit=yuan`仅对应本合同A股市值。`turnover_rate`等未接字段仍缺失；不能据此宣称原“估值与流动性”所需字段全部就绪。消费需由调用方固定估值发布号，与其余输入共同封存，不能重新打开旧成果时改读latest。

## 本次实际验收

8项专用测试通过，命令：`python -m pytest v2/backend/tests/test_platform_valuation_import.py -q -p no:cacheprovider --basetemp=_tmp/qdc-business-db-20261208/valuation-tests`。覆盖重投、真实改值、旧版读取、重叠同值/异值、缺卷不替换旧版、缺日及范围、B股币种拒收、非有限值、字典变更、写源路径和读取中变化；现有环境产生两条配置/弃用警告。

真实输入为贵州茅台 `600519.SH`，2026-09-01～03，源命中3行、3键、0重复、0缺卷。隔离库 `_tmp/qdc-business-db-20261208/valuation-real.sqlite`，首次发布1新增3事实，重投仍为发布1且新增0。只读原卷SHA-256为 `c6643bc58dd48ff3e17a89c8239fb82025cba5a02e1fbe1c32923a0bd93f120f`；清单及读回见同目录 `valuation-real.json`。

9月1日读回：close=1299.56元/股，pe_ttm=19.949361938976406倍，pb=6.465802207323473倍，总市值及流通市值均为1624556045395.5598元。该值已通过真实导入器读回，非单位推断依据。

## 既有证据入口消费验收

`get_fact_evidence`已增加 `published_valuation_reader(symbol, day)` 注入点，可用 `partial(read_valuation_day, path, publication_id)` 固定批次；注入后估值层直接读取发布事实，不查询旧估值SQL。正常 `/api/v2/evidence/facts` 通过 `Depends(fact_valuation_reader)` 注入，默认仍为None，不切正式路由。原测试mock同步采用当前接口，没有签名兼容分支。

消费返回 `total_mv/circ_mv` 及元单位，显式 `time_mode/limitations`，换手率缺失时为partial。严格历史可知性不以交易日代替；仅在注入当前修订估值时追加事后用途说明。未接 `evaluate_stock` 或历史评分。

先红测确认3项因缺少新接口失败，随后专属测试、原事实证据回归及导入测试合计22项通过（环境配置及弃用警告3条）。消费专属测试覆盖固定旧/新版、删除旧估值SQL表后仍可读、负PE及NULL、缺换手partial、缺日、显式证券日期、其他币种拒绝标元，以及正常HTTP依赖注入。命令使用 `require_escalated`，最终审阅后独立临时目录 `_tmp/qdc-business-db-20261208/valuation-evidence-reviewed`。

真实隔离发布1通过正常HTTP路由读取，HTTP200；9月1日五项数值与上述导入一致，返回partial且缺项恰为turnover_rate。其余事实域连接使用隔离夹具，默认正式依赖未改变。回执为 `_tmp/qdc-business-db-20261208/valuation-http.json`。此项证明实际证据消费者已能读取固定真实估值版本，不代表正式运行切源。

未验：真实自然更正、其他证券和历史全市场覆盖、严格历史时点、正式页面/生产API运行及正式库切源、估值传至报告后的引用更新。夹具更正不冒充自然到货。
