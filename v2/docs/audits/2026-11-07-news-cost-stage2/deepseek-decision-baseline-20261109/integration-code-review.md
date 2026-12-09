# DeepSeek筛选正式接入前代码审查

2026-11-09。R1静态审查完成；只新增文档并运行本地测试，不修改正式运行代码、不调用模型、不读写正式数据库。

## 结论与必须先解决的问题

### P1：任务/整轮缓存不能区分执行模型

`traversal.py`的Network.input包含graph/profiles/source/events；packet包含固定CONTRACT/PROMPT，但没有执行模型。`screening_store.py:69`按digest(packet)保存任务，run_screening按network+recall生成run_key；完成整轮会直接返回。`screening_executor.py:28`还会按task_key恢复历史成功调用，且execute遇success直接跳过。

因此只把JevClient换成DeepSeek不会形成可靠新版本边界：可能完全不发新请求，返回旧JEV完成任务；即使改了HTTP打包，也不足以隔离整轮缓存。

处理：把新的筛选语义契约、固定Prompt与执行模型身份明确纳入network scope和任务身份，统一参与digest；不是只在调用回执记录model。请求指纹用于相同HTTP包去重，单任务语义缓存负责包重组后复用。两个层级必须区分。旧版本若不允许保留运行能力，应直接退役而非加入兼容解析；不得通过偷偷清表让此问题消失。存量记录去留另行审批，不清行情、财务或知识数据。

### P1：当前通用生成通道不符合非思考筛选契约

`model_transport.py:240` GenerativeTransport.configured读取deepseek-flash全局extra_params（当前thinking enabled）、max_output393216，并含方舟容灾。直接复用会把筛选变回高预算思考调用，也可能落到未验证筛选模式的渠道。

处理：复用现有DeepSeek账户池、凭证、SDK和审计机制，在传输边界显式提供筛选模式（disabled、短JSON预算），不改全局生成设置，不新增独立账户调度器；筛选输出需校验finish_reason、任务身份、重复JSON键、枚举、无额外字段和非思考响应。输出预算按包任务数设有界值，不沿用报告预算。筛选渠道先限定已验证官方，未授权把通用方舟回退当作本轮验证的一部分；现有其他生成任务容灾不动。

### P2：导航的首次结果与筛选版本边界是两种职责

`navigation.py:65`按news_id/object_id读取既有导航，校验原文hash但不要求来自当前run_key；navigate_run对已有pair不会重新导航。该逻辑符合新闻—对象首次成功冻结，不能因换筛选器就默认全部重判。

处理：接入时明确保留已有成功新闻—对象导航；筛选新版本只为新增候选生成缺失pair。回执必须说明导航为首次结论复用，不能称为新筛选版本的完整重新分析。若要重做开发数据导航，应独立列清理范围，而不是改first-success规则或偷偷覆盖旧pair。

## 已存在且应复用的能力

1. `screening_wire.py:34`已经按news/events/profiles/edges做共享定义，冲突检查明确，unpack(state)==packets后才准入；还共享local_views。无需另造实验中的长hash协议。
2. make_body目前直接生成JEV questions/model/state；更改为DeepSeek messages/短ID结果时，应复用共享组装与反解校验，删除被替代JEV协议部分，不维护双解析分支。
3. `screening_executor.py`已按文章组包、按边类别排序、单协调线程写SQLite、并发网络I/O、成功恢复、失败停止当前文章。保持此架构，不把数据库连接放入模型worker。
4. `workflow.py`采用有界文章worker与共享网络池，不等待所有文章完成前置阶段；不退回全批串行屏障。
5. `traversal.py`有限横向闭包→纵向/公司终点、任务去重及pending阻断规则不依赖JEV HTTP协议，继续使用，不重写传播。

## 消费边界检查

`pipeline.py:75—86`路径为筛选完成→navigate_run→consume_run；不是include直接写方向或评分。

- `navigation.py`明确候选业务边是待检验线索，不是新闻事实；输入按唯一对象简卡并将边id去重成R引用，不把事件项逐个计分。新闻—对象pair唯一保存，首次结果冻结。
- `consumption.py`只读已保存导航处置，写消费回执；不调用模型、不计算影响分。
- `navigation_views.py`按news_id/object_id输出文章标签，按发布时间过滤；`projections.py`对映射对象去重，返回formal_score_impact=False。没有发现当前主链把accepted_edges数量直接转为正式分数。
- `navigation.py`和旧standard_readings/standard_relations是不同实现；当前pipeline调用导航而不是旧逐对象精读。不能因为旧文件仍存在就报告当前链仍重复逐对象精读，也不能在本任务擅自删除其保护出处。

残余风险：导航Prompt已区分事实/条件，但没有完整写入“局部不确定性不能独自产生新增影响”的最新表述。可以小幅同步通用口径，不加输出字段或额外审核。二分类无法自行证明解释语义，这一边界不能靠格式校验解决。导航改Prompt是否需新契约及新数据，必须与首次冻结处理一致，不能无声改变旧结果。

## 正式改动清单与顺序

| 顺序 | 文件 | 改动边界 |
|---|---|---|
| 1 | traversal.py、screening_store.py | 新契约/模型身份进入任务及run缓存；算法不改 |
| 2 | screening_wire.py | 复用共享表，移除JEV envelope/置信度要求，生成官方非思考JSON任务与校验 |
| 3 | model_transport.py | 在既有池上接官方筛选模式；退役JevClient及其专用容量分配时确认无其他消费者 |
| 4 | screening_executor.py | 去JEV命名/协议、按当前包预算；保留协调写库、冻结恢复、失败有界行为 |
| 5 | executors.py、workflow.py | 同批替换装配和服务健康检查，不要求Typesafe Key；保留现有文章流水线 |
| 6 | navigation.py及相关测试 | 新口径边界核对、保留旧pair冻结；不改评分/知识桥梁 |
| 7 | 对应测试、文档 | 删除旧JEV专属断言，补缓存/身份/无损/停止/消费测试；最后有界真实验收 |

不新增数据库迁移、兼容表或影子评分；现有JSON字段可承载版本信息，但最终实现前需核对表约束及所有hash消费者。不能只换类名和model字符串就宣称接入。

## 验收要求

- 请求disabled/有界输出，所有字段可反解；无Typesafe请求或隐藏方舟调用。
- 同版本成功任务/原包恢复零外发；新契约不会冒用JEV结果；包重组不导致成功任务重问。
- 版本与摘要、画像、事件、边改变分别影响语义身份；不得改原文发布时间以凑新版本。
- 无效引用/重复键/截断响应必须失败，不转为exclude；通信失败不自动无限重试。
- 原遍历有限终止；未知配置允许合理多选，但候选不直接产生方向或分数。
- 新闻—对象重复事件/路径只提供研究线索，不重复累计影响；已有导航pair复用、缺失pair才新增调用。
- 先本地mock/隔离SQLite回归，再小批真实外发；不再全图付费比较，也不读取_tmp脚本作为正式依赖。

## 审查后状态

方案可施工，但上述P1缓存身份与非思考传输必须和装配同批解决。未发现必须推倒原遍历或重写消费层的理由。R1不等于R2已完成，不代表模型已上线。测试结果追加在下节。

## 本地回归

既有四组测试：test_news_screening_executor.py、test_article_navigation.py、test_navigation_views.py、test_screening_store.py，共50项通过（29.10秒），无模型调用；仅隔离SQLite与mock网络，不能当新DeepSeek适配验收。使用C:/veighna_studio/python.exe，PYTHONPATH显式指向项目与backend，pytest缓存插件关闭，临时数据在项目_tmp/deepseek-integration-review-20261109/pytest2。

首次测试因basetemp父目录未建立出现50个setup错误，未执行测试体；创建父目录后重跑全通过，未修改测试代码掩盖失败。保留两个环境警告：关闭cacheprovider后cache_dir配置未知、python_multipart弃用提示；本次不做无关依赖变更。
