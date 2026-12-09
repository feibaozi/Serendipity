# QDC 业务数据库文档入口

本目录页只负责导航，不重复维护数据库状态。QDC 的当前施工状态以进度文档最新轮次及唯一下一步为准；验收证据保存在对应 `audits/qdc-platform-database/` 子目录。

## 当前权威文档

| 文档 | 职责 |
|---|---|
| [业务数据设计原稿](../2026-12-05-qdc-platform-data-design.md) | 跨模块数据模型、时间/版本/更正口径及业务需求 |
| [数据库施工 SOP](../plans/2026-12-08-qdc-platform-database-construction-sop.md) | 包 0–11 的施工顺序、权限边界和验收判据 |
| [施工进度](../qdc-platform-database-construction-progress.md) | 已完成范围、实际证据、当前缺口和唯一下一步 |
| [使用与运维](../qdc-platform-data-operations.md) | 数据位置、正常更新入口、运行范围及操作约束 |

## 业务消费者

QDC 是共享事实底座，不是六个业务模块的替代品。每个消费者仍由自己的入口维护产品职责和判断：

| 消费模块 | 模块入口 |
|---|---|
| 市场跟踪与机会发现 | [模块说明](../modules/market-tracking.md) |
| 产业链与研究图谱 | [模块说明](../modules/industry-graph.md) |
| 新闻与事件分析 | [模块说明](../modules/news-events.md) |
| 对象研究与报告 | [模块说明](../modules/object-research.md) |
| 单 Agent 研究实验室 | [实验室入口](../research-lab/README.md) |
| Obsidian 个人知识库 | [模块说明](../modules/obsidian-knowledge.md) |

## 按问题查合同

细化合同位于 [`audits/qdc-platform-database/`](../audits/qdc-platform-database/)：日线、板块、新闻、路由、日历、估值、资金流、财务披露和 Obsidian 等。审计回执证明它所标注的时间、入口和范围，不自动证明其他证券、日期或模块通过。

## 当前状态读取

不要从旧 SOP 片段、历史回执、`_tmp/` 文件或历史进程号推断当前状态。先读施工进度末尾最新轮次；若它与 SOP 的静态判据不同，SOP 负责判据，进度负责实际状态。生产切源仅以明确授权和正式执行回执为准。
