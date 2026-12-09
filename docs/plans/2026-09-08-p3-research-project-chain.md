# P3 研究项目产业链最小闭环

> 状态：2026-09-08 已完成功能实现并通过人工验收。复杂末端分组、自动避让与分页不属于本切片，按真实使用中的密集度条件触发。

## 目标

让研究事件可以直接打开与自身相关的产业链视图，连接“事件 → 产业链节点 → 上下游 → A 股映射 → 事件日证据”。本切片只做确定性只读派生，不新增评分、不调用 LLM、不复制全局产业链事实。

## 数据边界

- 研究事件身份来自 `research_event_v2`。
- 结构来自领域标准产业链 JSON 的 `layers`、`parent` 和 `children`。
- 事件日评分只读取同一 `domain_id + event_date + universe_snapshot_id` 的 `chain_opportunity_snapshot_v2`。
- 事件没有有效 `chain_node_id`，或节点不属于领域产业链时，返回明确质量状态，不自动猜测节点。
- 项目链是事件节点的祖先路径、当前节点及其后代，不等于完整领域产业链。

## 施工步骤

1. 新增后端只读服务 `app/research/event_chain.py`。
2. 新增 `GET /api/v2/research/events/{research_event_id}/chain`。
3. 增加前端类型和请求函数。
4. 在研究事件详情中增加“研究项目产业链”区块，使用现有 SVG 图谱组件展示项目范围。
5. 增加无节点、无事件日评分、跨领域节点和未来数据标记的专项测试。
6. 通过 React/Vite 构建和后端专项测试后，再进行人工页面验收。

## 明确不做

- 不新增事实表或复制整条产业链。
- 不修改研究事件、题材评分、动作信号和收益结算。
- 不把当前节点聚焦视图冒充项目链。
- 不在本切片加入复杂末端分组、自动避让、分页或机器学习调参。

## 实现记录（2026-09-08）

- 已新增后端只读服务 `v2/backend/app/research/event_chain.py` 和接口 `GET /api/v2/research/events/{research_event_id}/chain`。
- 服务按研究事件的 `event_time`、`domain_id`、`chain_node_id` 和精确 `universe_snapshot_id` 读取现有数据，只返回事件节点、祖先路径和后代节点；缺失节点、作用域或事件日机会评分会返回明确的质量阻断原因。
- 已新增前端类型、请求函数和研究事件详情中的“研究项目产业链”区块。图谱复用现有分层 SVG 组件，右侧展示节点说明、A 股映射、评分状态和数据口径。
- 本切片不新增数据库表、不调用 LLM、不修改题材评分、动作信号、收益结算，也不把完整领域产业链复制为项目事实。
- 验证结果：`pytest -q tests/test_research_event_chain.py --basetemp .codex_tmp/pytest-event-chain` 为 `3 passed`；`npm run build` 通过；Python 编译和 `git diff --check` 通过。
