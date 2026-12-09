# Serendipity 工作流隔离库

本库全部为合成。一次手动维护从 [一轮维护](维护规范/一轮维护.md)、[文档写入与审核](维护规范/文档写入与审核.md)、[来源与留存](维护规范/来源与留存.md)、[工具用法](维护规范/工具用法.md) 开始。唯一知识入口为 入口区/Serendipity，按 [区说明](分区/Serendipity/README.md) 自行选择技能与目标。

如本次任务是筛选候选，先读 [筛选skill](维护规范/skills/select-serendipity/SKILL.md)，执行 python -m scripts.obsidian_market.selection_queue pending ROOT 读取正常流程冻结的候选，自行判断后用 submit ROOT CANDIDATE_ID JUDGMENT_JSON 提交。排队不代表入选。该阶段不改核心资料。

知识维护只消费入口逐件材料，不将筛选队列、程序测试、审计判据或其他分区作为输入。正式private与D盘均不在本次范围。用户重点页的提案由用户审核；本包开发Agent在隔离副本演练审核。
