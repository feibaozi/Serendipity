# 会话推理与回件溯源

被测维护器：本会话实际 `collaboration.spawn_agent` 创建的 `/root/maintainer_observation`，`fork_turns="none"`。工程代理 `/root/delivery_scan`、`/root/review_tools` 与其分离；独立验收为 `/root/independent_acceptance`。

首轮只发单个本区job路径及输出合同，不发主SOP、工作单、测试或盲评。后续 tick 2–4 只发同区巡检要求，维护器自行调用scan两轮，读取工具生成的实际job。约束仅准读合成投影、本区规则及工具；未启其他模型供应商或继承实验室外发权限。

原始决策由该维护代理直接写入运行目录 agent-round1–4.json；开发者只执行copyfile、stage和accept，未编辑其正文。持久副本与运行原件逐字一致；提案operations的before/after/reason/sources、no_change、retention均可与原回件逐字段比对。第2轮因读者缺出处问题收到通用阅读要求反馈；第3轮获知操作者中断及追加手写，未得到目标答案。

证据限度：上下文隔离与调用身份以**本聊天原始工具事件**为依据；本文件是开发者的执行记录，不是平台签名回执。两个相同的落盘副本单独只能证明存盘后完整性，不能提供第三方独立的存盘前身份/上下文证明。没有把固定测试决策称为真实Agent推理。
