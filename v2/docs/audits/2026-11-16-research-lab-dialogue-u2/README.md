# U2对话与外发费用授权薄接入（2026-11-16）

## 本轮合同

只铺设本地后端HTTP协调边界：已登记目录→创建/补充课题→预览准确外发包和费用预留→用户单次授权→既有窄渠道请求→保存未批准提案/回执。复用ResearchFlowV2、ModelAccess及官方DeepSeek现有渠道；不复制模型SDK、重试或路由体系，不修改新闻默认路由。

1. 数据登记仍是可信本地工具职责。HTTP不允许提交snapshot路径、DataFacts或数据权限；不存在独立workspace/所需表就拒绝写操作，不自动初始化/迁移。只读目录及课题读取始终mode=ro/query_only。
2. 外发预览采用服务端重建的现行Packet、Prompt与配置。仅包含用户原话/补充、目录元信息和前次理解，不发送表内观测。预览显示模型/端点、思考模式、8192输出预算、保守token/费用预留、准确payload及hash；配置价格不是账单。
3. 授权请求必须同时明确外发及费用同意，绑定preview_hash和expected_epoch。服务端在同一写锁内重新核对预览并创建max_calls=1、TTL=3600的独立研究grant；额度是预览的保守预留，不接受客户端自选身份、方法、模型或无限预算。
4. 数据external_allowed/research_allowed是独立可信许可，用户勾选外发不能绕过。价格未知、预览/epoch/来源/Prompt/route变化或渠道输出上限不足均阻断授权。
5. 请求只接受课题、epoch、grant_id、request_key，客户端不能提交模型答案/packet/simulate。真实发送仍走PROTOCOL.send→现有send_once，发出前再次检查源/能力、撤销/过期及预算；无自动重试/回退。
6. 成功只保存proposal_ready，**不自动prepare_plan、confirm_plan或start**。重复同键复用回执，同grant新键不能超出一次额度；失败/拒绝/未知及预留原样记录，不返还后自动调用。
7. 撤销仅限本地owner的该课题grant；确认研究计划与许可研究计算仍属于U3/U4，模型费用授权不是研究批准。

已实现入口（前缀`/api/v2/research-lab`）：GET /datasets、/projects/{id}；POST /projects、/projects/{id}/answers、/projects/{id}/understanding-preview、/projects/{id}/understanding-grants、/projects/{id}/understanding；POST /projects/{id}/understanding-grants/{grant_id}/revoke。全部复用本地操作守卫，POST严格JSON及字段白名单。没有HTTP数据登记、候选批准或启动入口。课题GET包含最新提案与最近100条状态/用量回执，原始模型content不返回；旧轮次提案明确`is_current=false`。

## 隔离验收

在项目根_tmp内新建合成研究workspace，用现行理解夹具/已有回答作为固定运输回执，替换PROTOCOL.send且显式执行before_send守卫。不得真的调用SDK或读取真实Key；保留“固定运输”标识，不把测试usage当实际token或费用。

验收覆盖目录/课题GET无初始化、课题创建及轮次、预览精确绑定、两项同意/数据许可/未知价格、跨课题/owner、源和Prompt/route/epoch变化、单次额度与同键幂等、撤销/过期、格式和渠道失败、排队后变更及无自动计划/批准/执行。只测试新增边界，不重复7次模型质量验收或真实样本研究。

本轮不接对话表单/审批页面、不启动正式U2服务或真实外发；先将HTTP与独立存储交接验清。原历史页与正式业务数据保持不动，后续用户界面/正式服务加载状态单独记录。

## 实现与结果

新增`app/research_lab/dialogue.py`只读投影/显式写协调器入口；扩展现有API及FlowV2，不另建存储、模型Prompt、SDK或回退层。既有协调器默认仍禁live；只有明确的写入口构造live-enabled实例，且真实发送必须持有live许可并通过现有发送前守卫。外发预览不授权，费用许可不批准研究。

| 验收组 | 实际结果 |
|---|---|
| 固定运输完整HTTP交接 | 创建→预览→双确认→调用替身→详情/回执通过；plan/approval/start均0 |
| GET与空存储 | 读取前后SQLite原字节相同；缺目录不创建，POST也拒绝隐式初始化 |
| 许可准入 | 两项同意缺一、外发/研究权限不允、未知价格、旧epoch、旧渠道/Prompt均阻断 |
| 身份及防重 | 跨课题、非owner、外站Origin阻断；同键复用一次答复，新键耗尽许可 |
| 取消与变化 | 撤销、过期、能力版本变化及排队后补充回答均不发送 |
| 失败留痕 | 渠道失败和非JSON保留unknown/rejected回执；无模型提案，无自动重试 |
| 客户端白名单 | 无法注入答案/simulate/route/approved_by/snapshot；非JSON拒绝 |

新增18项＋共享Flow/FlowV2/ModelAccess受影响37项，共55项通过。测试使用ASGI应用，不起真实HTTP服务；Windows事件循环需沙箱外运行，运输已在最窄PROTOCOL.send处固定替换。已有的配置警告/第三方依赖弃用提示3条，无测试失败。

```powershell
C:/veighna_studio/python.exe -B -X utf8 -m pytest tests/test_research_lab_dialogue_u2.py tests/test_research_lab_flow.py tests/test_research_lab_flow_v2.py tests/test_research_lab_model_access.py -q -p no:cacheprovider --basetemp=C:/Users/hexi/Desktop/VScode/Serendipity/_tmp/research-lab/u2-final
```

工作目录`v2/backend`；临时目录仅项目根`_tmp/research-lab`。已归档[完整固定交接](fixed-walkthrough.json)及[代码/产物hash与保护范围核对](verification.json)。夹具使用live授权流程但运输为固定替身，回答中的50/80 token、估算费用均是测试值，不是实际调用或账单。**真实外发0、实际模型token0、费用0、真实样本计算0。** 未发送SDK请求、读取真实Key或更改新闻路由。

与上轮只读冻结比较：24份基线/原回执/持久历史资产完整hash全部一致；业务主库/WAL大小和纳秒写入时间一致，未打开业务数据库，不声称40GB全库checksum；正式研究workspace仍不存在。旧批准不复活，临时新闻播放器保留。

## 当前边界与下一步

后端薄层完成隔离验收；**对话表单及外发/费用确认UI尚未接入，正式8703加载和真实live交接未验，不将U2整体标完工**。下一步先将最小对话、精确预览、两项同意、明确提交/撤销与回执读取接入实验室页面；沿用本轮HTTP合同，以固定运输验新增用户边界。真实外发和真实worker仍需明确范围，U3计划确认/明确启动与U4实际派发独立推进。
