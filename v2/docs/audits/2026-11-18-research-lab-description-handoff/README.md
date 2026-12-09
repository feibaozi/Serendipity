# D01成功回执受控交接与正式描述计划预览

日期：2026-11-18。结论：交接、正式预览及只读页面通过，当前**待用户审阅，未批准、未启动**。

## 本次交接而非新调用

现有native模型路径只接受本课题的真实flow_grant/model_receipt，不适合直接粘贴隔离答案。因此新增可信本地`receipt_handoff.adopt_description_receipt`，仅接受显式批准的归档hash/source_hash/登记dataset，不开放浏览器任意路径导入。

只复用D01首答，原用户文字、原模型content、解析understanding、packet/Context与真实归档SQLite的grant/receipt逐项一致，grant已撤销、approved_by=hexi。归档SQLite SHA256：`c34381e647c8844e4a6ceba807beeb68666763f99138932890be263988535773`。本轮重新执行现行Schema/引文校验与纯编译，未发送模型请求；原单次调用和费用不重复记入正式账本。

与新登记的source_hash/capability_ref/快照/登记清单hash核对后，原子创建新project/session/proposal；origin明确为`archived_description_receipt_v1`，自包含保存原packet/receipt/grant及档案hash、导入人、证明hash。导入ID由完整交接内容派生，完全相同的重复本地提交只复用，不重复建课题；已修改会拒绝，不重置用户轮次。

现有prepare_plan继续负责冻结、方法准入和预算。证明hash/原调用/登记引用进入plan_hash，后续确认会重新验证；GET只读发现变化会显示understanding_receipt_changed，不修复或代批准。正式model_grants/model_receipts/flow_grants均无新增，不伪装成正式新调用，不沿用隔离批准。

## 请审阅本计划

| 项目 | 冻结内容 |
|---|---|
| 课题ID | `d40ac1b2ffb7cc389e3092a844720900` |
| 理解提案ID | `ddc788d5f7bdc79a6eb8c7f2225426d4` |
| 数据 | `dataset_bc18031f523c06e539d8a845a54925407f0341d9084f602185b5e78dc5ed6d41`，已登记、外发关闭 |
| 标的/区间 | 000001、600519、300750；2025-01-02—2025-12-31，243日日历 |
| 方法 | daily_metric_description_v1；当日成交量÷此前20交易日算术均量，不含当日；单位倍数 |
| 结果范围 | 逐股有效/排除计数、均值与分位数、覆盖与分位概览；仅按量比自身有效性，不受未来收益过滤 |
| 不做什么 | 不设量比事件阈值/收益目标/交易入场时间，不做bootstrap、置信区间、预测、因果或稳定规律判断 |
| 方法规范 | 分位数线性插值；不足历史或无效成交量窗口排除，不向后补移；n=0/1按既有描述合同报告 |
| 来源限制 | 成交量手、close×factor原口径保留，历史available_at未知，只限本地事后研究；元数据准入不代表有效观测已经计算 |
| 固定预算 | 120秒、2 GiB进程提交内存、256 MiB产物、1线程，最多1次显式启动；模型调用0、禁止外发 |
| 当前状态 | ready_for_confirmation、current=true、approval=null，approved=false、execution_started=false、can_start=false |

## 精确指纹

| 名称 | 值 |
|---|---|
| plan_hash | `1fcd6f4f1983e3faa1a846ae0395425c0a68dab9cb25dbdf660b380dcac5a485` |
| source_hash | `926a0c3bba1f83894d18c56eb70be7364975b344a5f5f0ed0d41dd3290fa8d31` |
| capability_ref | `efba78720e39124b0a26a8e92ce887b8d04f415a2d5ad708ad3eccfa25e34d28` |
| 快照SHA256 | `97985bbdca284367095959cd096ca5d2a0f0b7fc97e051d139b628dd4cccce31` |
| registration_ref | `f4633c60802d9464fa2f61020ff81403752a7b659d91f601434bb01feb9c9bb1` |
| admission_hash | `13b316507beaeaf4461450ddcd81d774121b47955d3a4284462fc9667ec1ddcb` |
| handoff_hash | `4e0d7b86955055529b5e31c32cea896bb30eb7d5ad5f054b09b2fb54ae0c1d45` |
| execution_code_ref | `b78f36beb8ee6d0851193d4dbbffa4756fe2f3e6501545536c996a7dbb8da251` |

## 验收与实际写入

- 新交接10项合成固定回执用例通过，连同8项直接受影响的外发关闭/批准失效回归共18项通过，7.99秒；不重复旧模型/数值验收，不启动工作器。测试先观察缺模块失败；初版夹具错误保留previous_understanding、未规范化Schema默认值，修正夹具使其代表真实首答；没有放宽生产守卫。负例包括档案hash、答复、packet、Prompt、未撤销、非本人、来源、实际不支持定义及持久证明篡改。
- 前端TypeScript/Vite构建通过，既有大chunk及依赖弃用警告不在本轮扩改。新增来源说明和失效提示，未增加审批/模型路由层。
- 正式后端38376→41236，5173前端7964沿用；重启前无dispatching任务。启动初次4秒探测时后端尚未监听，随后日志明确startup complete后才提交预览，无业务重试。
- 可信本地导入新增projects、flow_sessions、flow_proposals各1行；仅1次正式plan-preview POST新增flow_v2_plans 1行。预览后6次GET核对8703/5173课题/计划/运行一致，approval=null、运行空、启动禁用。
- 桌面1440/手机390新增页面26业务GET通过，ResearchPlan源码hash匹配；来源标识/交接hash、描述专用字段、预算/警告正确，确认与启动复选框均未勾选，按钮未提交，无POST/错误/横向溢出。最初测试定位同时匹配两个复选框，仅明确定位后通过，未改页面逻辑。Browser plugin not available，使用Playwright Chromium。
- 正式40文件除本次授权写入的workspace/metadata.sqlite外hash/大小不变，无新增正式文件；原全部表行保留。当前2课题、4计划、3批准、2启动，新正式模型回执0；来源及能力行不变、外发false。旧课题不切数据，原失败/报告/模型回执及播放器保留；业务主库/WAL大小mtime不变，未连接主库。
- 新研究模块改变代码指纹；原批准按既有守卫继续失效，不反向补签。当前新预览冻结的是本轮最终代码，后续代码/预算变化需重新预览，不自动批准。
- 页面验收后再次只读比较全部40正式文件hash及所有研究表行，与预览后after.json一致。仅清理本轮4个明确命名的合成测试目录，原模型回执/归档、播放器及活动日志保留，执行/页面脚本已归档。

## 当前停点

请先审阅本页与[完整计划](plan.json)。认可后才能另行明确提交这份精确plan_hash的人工确认；**确认也不能自动启动**。之后实际计算须再独立授权，仍以已登记快照执行，不开放外发。本轮模型/研究计算/确认/启动均0。

入口：[正式实验室](http://127.0.0.1:5173/?tool=research-lab)→当前课题→以“我想对000001、600519、300750在2025-01-02至2025-12-31这份已登记快照做事后描述”开头的新课题。

证据：[交接ID](entry.json)、[计划](plan.json)、[正式回读](readback.json)、[写入范围](verification.json)、[JUnit](tests.xml)、[页面](browser.json)、before.json/after-adoption.json/after.json、plan-1440.png/plan-390.png。
