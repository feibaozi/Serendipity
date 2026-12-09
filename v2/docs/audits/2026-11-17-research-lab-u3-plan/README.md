# U3计划预览与人工确认（2026-11-17）

后续状态：正式接口/页面只读加载已确认，已有理解与计划空态一致，没有提交正式预览/批准/启动；见[正式U3记录](../2026-11-17-research-lab-u3-formal/README.md)。以下“正式加载未验/待重启”保留为本次隔离验收时点状态，不覆盖原回执和hash。

## 施工合同

1. 模型理解生成时，可信外发许可必定为true。仅在本地计划交接中，将当前完整DatasetCapability的external_allowed字段规范到该发送态并计算hash，必须精确等于原提案及其grant来源hash；其他字段不能变化。另核验原成功运输回执、项目/epoch、当前选中提案及不变的capability_ref。不改写旧hash、原答或授权记录，不迁移表，不为旧数据增加兼容分支。
2. 模型发送守卫不变：当前外发关闭、许可撤销等仍阻断发送。这里只区分“使用已取得的理解作本地计划”和“再次外发”。研究许可、实际快照hash和能力必须有效。
3. 新计划绑定**当前完整source_hash（含当前权限）**、能力、用户轮次、提案、代码、固定预算与完整plan_hash；预览后任何这些维度变化都使确认/启动失效。允许在外发关闭时生成/确认本地计划，不允许在预览后静默切换权限继续用旧批准。
4. 新增POST plan-preview显式编译/保存未批准计划、GET plan只读读取与过期提示、POST plan-confirmations显式人工确认；均在现有projects/{id}下。不得调用模型/执行器或在GET创建、修复计划。
5. 页面展示当前完整计划、业务参数、技术默认、数据限制、固定资源预算及指纹。确认checkbox默认不选，显式按钮提交，防连击；确认不启动。**本轮不提供start接口或计算按钮。**
6. 先用固定运输回执在隔离测试验收，再复制独立研究库/已有快照到_tmp验证真实成功理解的本地交接；正式workspace只读，不写入正式计划或批准。无模型、样本重算、主库或新闻路由改动。

## 验收重点

外发关闭后正确复用已存理解；数据/单位/研究权限/能力/快照/epoch/代码/预算变化仍阻断；失败/篡改/跨项目提案拒绝；旧模型许可不能复活。GET不初始化/修复，人工确认不执行、同计划重复确认幂等，陈旧计划需重新预览。页面只验新边界，不重复模型质量或真实样本研究。

## 实施结果

已实现上述来源交接、3个U3接口和最小计划/确认页面；仅隔离验收，正式8703未重启加载新路由，正式课题未生成计划或批准。本轮不开放start入口，不提前进行U4。

### 来源交接的具体证明

原analysis必须在external_allowed=true时获得。程序使用**当前完整来源定义，仅把external_allowed规范到true**计算analysis_source_hash，要求它与原proposal.source_hash及对应flow_grants.source_hash完全相同，并核对项目、epoch、当前提案、成功model_receipts及原理解一致；再核对原capability_ref、当前可信能力绑定和实际快照hash。

这不是“不匹配就忽略/兼容旧格式”，也不将旧source_hash改成新值。任何单位、路径、快照、标的、日历、研究许可等其他来源字段变化都无法通过该证明；能力版本变化也会失败。仅允许停止外发后继续使用已经合法取得的理解。本轮没有改模型发送守卫，已撤销或外发关闭的grant仍不能再次发送。

计划同时保留analysis_source_hash与当前完整source_hash。人工确认基于新的完整plan_hash；**预览后再改变外发许可，也会使计划/批准失效**，须重新预览，不把权限从计划绑定中删掉。原模型答复/失败回执和其hash不改，不需要重新调用模型或迁移数据库。

### HTTP与页面

前缀`/api/v2/research-lab/projects/{project}`：

| 入口 | 职责 |
|---|---|
| POST `/plan-preview` | 接expected_epoch及proposal_id；显式编译并保存未批准完整计划，复用现有prepare_plan |
| GET `/plan` | mode=ro/query_only；返回存量plan、approval及current/reasons，不构造Workspace/协调器，不初始化/修复计划。来源、能力、快照、轮次、代码或预算失效会明确显示 |
| POST `/plan-confirmations` | 接expected_epoch、完整plan_hash和confirm=true；复用confirm_plan，单独生成批准记录，确认不启动 |

本地owner/Origin、严格JSON/字段白名单复用U2；不接客户端自报身份、模型提案、方法、快照路径或资源。未决/不支持计划不能确认，旧hash、跨课题/owner、陈旧轮次均拒绝。重复确认幂等；发现旧实现重复预览会将已确认状态降回awaiting_confirmation，本轮增加失败测试并修复：仅完全相同plan_hash保留已有approved状态，实际变化仍需重新确认。

页面展示三股/日期、20/2/5业务定义、事后研究/收盘后、固定120秒/2GiB/256MiB/1线程/单次启动、0模型调用/禁止外发、技术默认与数据限制、完整JSON及指纹。确认checkbox默认不选，按钮明确“确认计划（不启动）”，同步锁防连击；后续GET恢复批准记录，不靠浏览器内存伪造成功。本轮没有启动按钮或start API。

## 验收结果与证据

- TDD：来源关闭重现source changed失败后修正；界面预览按钮缺失红测试后补齐；重复预览状态降级红测试后修正。
- 新增14项＋受影响FlowV2/确认交接30项，共**44项通过**。包括仅关闭外发可交接、其他来源/能力/快照/回执变化拒绝、旧模型许可仍拒绝、确认后来源变化失效、GET无写、缺工作区不初始化、跨主体/假hash/错epoch/额外权限字段/未决计划阻断和重复确认/预览幂等。
- TypeScript/Vite构建通过，既有大chunk警告保留；不加依赖/渠道/提示词或数据库表，不重测真实模型质量。
- 隔离HTTP与浏览器：复制已登记独立研究库（SQLite只读backup）及同字节快照到`_tmp/research-lab/u3-plan-ui-final`，复用成功两轮理解及原失败回执，不创建假模型新答或重复云端请求。实际完成外发false下预览→人工确认→只读刷新；1440×1100与390×844通过，无溢出/页面异常，连击确认只产生一个POST。
- 隔离服务器对模型/执行器设拒绝替身，计数均0；隔离库1份完整计划、1份人工批准、0启动，model_receipts仍3（全是原副本）。固定合成单测则用运输回执替身，未计算任何真实研究。
- 正式workspace前后**全部文件hash一致**；正式计划/批准/启动仍0、模型回执仍3，外发false。原资产/快照、业务主库/WAL文件状态及新闻路由不变；前后端代码是本次有意修改项，不冒充全量代码hash未变。未打开业务主库连接，不做40GB全库checksum。

| 证据 | 内容 |
|---|---|
| [fixed-handoff.json](fixed-handoff.json) | 隔离完整计划/批准与原analysis来源证明；明确isolated_only |
| [browser.json](browser.json) | 新增页面动作及0模型/执行器计数 |
| [verification.json](verification.json) | 44项测试、新源码hash、正式工作区保护与0正式批准 |
| [plan-1440.png](plan-1440.png)、[plan-390.png](plan-390.png) | 待确认及隔离已确认界面，已实际查看 |

单测：`v2/backend/tests/test_research_lab_u3_plan.py`。命令在`v2/backend`运行：

```powershell
C:/veighna_studio/python.exe -B -X utf8 -m pytest tests/test_research_lab_u3_plan.py tests/test_research_lab_v2_handoff.py tests/test_research_lab_flow_v2.py -q -p no:cacheprovider --basetemp=C:/Users/hexi/Desktop/VScode/Serendipity/_tmp/research-lab/u3-final
```

浏览器插件不可用，使用已安装Playwright Chromium。脚本`u3-plan-preview.py`、`check-u3-plan-page.py`、`archive-u3-plan.py`统一在项目根_tmp/research-lab。最终隔离预览`http://127.0.0.1:8731/?tool=research-lab`/PID59032暂留，顶部标记“隔离U3验收”；初次副本和诊断保留，不覆盖正式库。正式8703/5173未做U3新路由加载确认，不能把隔离批准当正式批准。

## 下一步

先加载新后端并做正式接口/页面GET只读确认，不提交正式plan-preview/confirm；确认目录、已有理解及计划空态与版本一致。若另行批准对真实课题预览/人工确认，再走明确操作，不能复用隔离approval_id或让GET自动建计划。本轮U3“计划预览/人工确认”已隔离接通，U3启动接口/页面与U4真实worker仍未实施，不新增真实计算。
