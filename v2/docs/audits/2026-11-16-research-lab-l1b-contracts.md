# L1b理解、数据审查与确认合同首批验收

日期：2026-11-16。状态：合同、独立存储和固定回执流程实现/隔离验收通过；不是自然语言理解效果验收，不是模型或前端上线。本轮计算调用0、模型调用0、正式业务库访问/修改0，真实三股回执未重新计算或覆盖。

## 流程与输入输出

```mermaid
flowchart LR
    U[用户原话] --> C[理解卡：固定回执/未来模型提案]
    C --> R[程序能力审查]
    D[本地登记的快照能力及权限] --> R
    R -->|unsupported| Q[保留问题及缺口，不允许确认]
    R -->|exact/proxy| P[完整计划及plan_hash]
    P --> A[用户确认当前版本与替代范围]
    A --> H[L1a执行交接合同，未启动]
    H -. 以后显式执行 .-> E[同一个execution.execute]
```

实现：app/research_lab/planning.py；Pydantic严格类型、拒绝额外字段，不执行回执中的SQL/工具指令。

| 步骤 | 输入 | 输出与边界 |
|---|---|---|
| 理解卡UnderstandingCard | 原始文本、规范问题、purpose、symbols、signal、outcome、decision_time、research_mode、机制假设、竞争解释、默认假设、未决问题 | 原话和规范理解分别保存。原话首版后不可覆盖；改变原始问题需新课题。其他内容修订保留旧版，不把模型改写当用户原意 |
| 数据能力DatasetCapability | 本地数据工具登记dataset_id、工作区内Parquet相对路径、内容SHA256、总体/日历、available_time及依据、研究/外发权限、volume_unit、adjustment | 不接受模型宣称作为数据真实性认证。检查文件范围/哈希、实际Parquet字段/数值类型/非空行数、方法要求、权限及未决问题；逐行质量和样本选择仍由执行准入负责 |
| 能力审查 | 上述两个合同 | status=exact/proxy/unsupported，blocking_reasons、substitutions、checks、effective_mode、validation_status。exact仅指匹配当前事后关联问题的结构条件，不代表充分样本、因果或独立预测能力 |
| 版本化计划 | 已审理解卡/快照、固定方法 | 包含固定20日/2倍/5日/10日块/1000次等完整参数、等权差异目标、120秒/2GiB/256MiB/单线程限制、模型调用0/外发禁止。完整文档规范化计算plan_hash，expected_revision比较防止旧提案覆盖新计划 |
| 人工确认 | project_id、当前revision、所见plan_hash、confirmed_by、accept_proxy | 原子持久化approval_id；重复相同确认复用同一记录。未决问题或不支持则拒绝；proxy未显式同意则拒绝；不自动启动执行 |
| 执行合同 | 当前计划的approval_id | entrypoint=app.research_lab.execution.execute，snapshot/spec/root及approval/hash引用；execution_started=false，model_calls_allowed=0。调用方后续仅将snapshot/spec/root传给既有执行服务，不能把额外追溯字段直接作为execute关键字参数 |

理解卡目前必须绑定受支持的结构字段，signal=volume_ratio_20、outcome=adjusted_close_return_5、decision_time=after_close、purpose=association。用户希望别的目标时保留unsupported，不静默换成成交量研究。参数由固定方法填入计划并展示确认，不让回执偷偷增加搜索。首版不支持计划内变量搜索、交易或因果方法。

available_time可登记source_verified/rule_inferred/unknown；非unknown须给出依据，但此执行器无论数据是否更丰富都只支持事后关联。用户要求historical_prediction时返回proxy=retrospective_association_only，并须接受后才确认；即使标记来源可用也不能绕过方法能力。未知可用时间不阻塞事后关联，但始终exploratory。数量和日期声明仍是目录元信息，不假称已逐行重审或存在可执行事件。

## 独立研究存储与共享模型渠道

| 归属 | 具体内容 |
|---|---|
| 独立研究工作区 | 显式ResearchWorkspace(root)创建root/metadata.sqlite；projects、不可变revisions、confirmations三表，及本地输入快照。此初始化是明确写操作；read_project/read_plan/execution_contract使用SQLite mode=ro/query_only，不修复记录 |
| 独立研究执行 | root/runs交给现有L1a，仍写独立attempt/快照/产物，不访问生产连接。计划确认不等于尝试执行或成功结果 |
| 将来可共享 | 现有渠道配置、凭据槽位、提供方限流等维护能力；不是复制新配置/密钥，也不是沿用新闻任务语义。共享账户的实际用量仍须受研究授权范围约束 |
| 将来独立保存 | 研究模型任务、Prompt版本、输入输出、调用/失败/补答、usage与费用、批准范围；不能让V2LLMTaskRouter初始化/ensure_schema向业务库写入研究材料 |
| 本轮明确禁止 | 模型外发、实例化V2LLMTaskRouter/KeyPool/Gateway、调用新闻管线、生产评分/知识写入。external_allowed只是目录权限记录，不能自行授权外发；本轮计划仍禁止外发且额度0 |

下一批若接共享渠道，应先审计底层构造/日志/缓存/补答副作用，在批准的渠道和外发范围内接一条窄适配路径；不能直接使用会写V2主库的任务路由。需要明确费用原子预留与未知请求状态处理，再开启实际请求。本批未假装已经实现模型适配器、预算执行引擎或身份认证。

## 验收与证据

test_research_lab_planning.py先红（模块缺失），新增12项隔离测试通过，3.21秒；再新增重开工作区历史读取测试1项通过，2.67秒，合计13个不同用例。原L1a测试和真实计算不重跑。

覆盖：固定理解卡/数据/计划/确认/零执行交接；重复确认不重复落库；预测降级必须明确接受；未决/不支持阻断；版本冲突、旧hash、旧approval阻断；确认后快照篡改阻断；越界路径/研究权限/非数值字段阻断；未知课题读取不落库；额外模型指令字段拒绝；禁用生产连接仍可完成流程；原话不可被改写；无确认不能交接；历史持久化且读操作不改数据库。

独立演示脚本项目_tmp/research-lab/check-l1b.py，仅建立45日SYNTHETIC固定数据和固定理解回执，不计算任何收益。工作区_tmp/research-lab/l1b-fixed-receipts；walkthrough.json保存输入、审查、完整计划、确认及交接。课题70e6ca1d7d0142e7af110c62997d60c3，耗时0.106秒（不含解释器和Pandas导入），model_calls=0、calculation_calls=0、execution_started=false。该模拟确认不是用户对真实课题执行的批准，不得拿它启动正式研究。

## 尚未完成

- 自然语言对话/真实模型提案、模型渠道适配、外发与费用授权、前端计划卡和按钮、生产HTTP接线尚未实现。
- 当前confirmed_by是本地单用户开发调用的显式记录，不是可信登录身份认证；公开API接入前必须从服务端用户上下文绑定，不让模型或客户端自称用户。
- execution_contract只是冻结交接数据，不是具备运行权限的公共API。自动提交、启动与运行中计划修改/取消衔接仍需下一批设计；不宣称L1b完整完成。
- 本轮没有自然语言解析效果或统计结论验收；模型缺省预算0。临时新闻播放器继续保留，新闻/可视化默认配置均不变。
