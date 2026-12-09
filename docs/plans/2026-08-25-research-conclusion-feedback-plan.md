# 研究结论回流第一期施工方案

> 本方案只针对 Serendipity V2，旧版 Streamlit 不再增加新功能。

**目标：** 把“每日简报 → 研究事件 → T+5/T+10/T+20 结算 → 规则化复盘 → 证据和个股入口”收敛为一条稳定、可解释、可重复的投研主路径。

**架构：** 不新增收益或研究事实表。后端从已有 `research_event_v2`、`research_basket_v2`、`research_basket_return_v2`、`trade_signal_review_v2` 和证据接口读取事实，生成 `research_review_summary_v1` 只读视图模型。所有页面消费同一份最新周期事实，旧重试记录继续保留审计。

**技术栈：** FastAPI、Python、SQLite、React、TypeScript、现有 V2 API Client 和 CSS 组件。

<div style="border:2px solid #2e7d32;color:#176b3a;background:#f3fbf4;padding:12px;margin:12px 0;">
<strong>当前执行状态：R1.0-R1.2 已完成，R1.3 门槛切片已完成</strong><br>
已落地 <code>research_review_summary_v1</code> 只读模型、研究事件结论接口、每日简报和研究详情接入；R1.2 已补齐 <code>action_context</code>、观察/结算日期和信号过滤条件，结论、证据、贡献股、个股归因与信号区统一消费同一份上下文。定向研究/简报测试 <code>15 passed</code>，前端构建通过，真实接口烟测通过。下一批工作是 R1.3 的真实样本积累和人工验收。
</div>

---

## 施工边界

本期实现：

- 统一研究事件收益状态和结算读取口径；
- 统一收益、基准、超额、回撤、贡献和覆盖率展示；
- 统一规则化结论和证据入口；
- 从每日简报进入研究事件，从复盘结论进入个股/信号；
- 保留领域、题材、事件日期和筛选上下文。

本期不实现：

- 新评分公式和新权重；
- 自动创建研究事件；
- 自动结算或无人值守写入；
- LLM 生成最终研究报告；
- 订单级成交、队列撮合和真实硬阻断；
- 机器学习调参和第二数据源自动切换。

## Task 1：冻结统一结论契约

**Files:**

- Modify: `v2/backend/app/research/service.py`
- Modify: `v2/backend/app/research/comparison.py`
- Test: `v2/backend/tests/test_research.py`
- Test: `v2/backend/tests/test_research_comparison.py`

定义只读对象 `research_review_summary_v1`，至少包含：

- 事件来源、领域、题材、事件日、宇宙作用域和篮子规模；
- T+5/T+10/T+20 的 `status`、结算日、篮子收益、基准收益、超额收益、最大回撤；
- 结算覆盖率和基准覆盖率；
- 最大正/负贡献个股和贡献集中度；
- 规则 ID、阈值、观测值、命中状态、判断原因；
- 数据质量、未来数据标记和评分/阶段/动作版本链；
- 明确的 `insufficient`、`partial`、`settled` 状态。

规则要求：

1. 进行中或数据不足的周期保留在状态和覆盖率中，但不得进入平均收益、超额收益和胜率。
2. 最新收益事实按 `research_event_id + horizon_days` 读取，旧记录只用于审计。
3. 只有存在基准收益时才能计算超额收益。
4. 任何质量不足不得生成“有效/失效”强结论。

验收：使用隔离 SQLite 写入已结算、进行中、缺失周期和跨日期重试数据，验证所有读取结果一致。

## Task 2：后端统一读取服务

**Files:**

- Modify: `v2/backend/app/research/service.py`
- Modify: `v2/backend/app/research/comparison.py`
- Modify: `v2/backend/app/api/research.py`
- Test: `v2/backend/tests/test_research.py`
- Test: `v2/backend/tests/test_research_comparison.py`
- Test: `v2/backend/tests/test_v2_api.py`

将研究事件详情、每日简报和横向比较中重复的结算汇总逻辑收敛到同一服务。现有接口继续保留路径，但返回结构统一增加或复用：

- `review_summary`；
- `quality_status`；
- `settlement_by_horizon`；
- `rules`；
- `evidence_refs`；
- `next_observations`。

不改变已有研究事件 ID、篮子权重、收益计算方式和数据库唯一键。

验收：

- 研究详情、题材比较、领域比较对同一事件显示相同的最新状态；
- 重复结算不增加用户可见周期；
- 旧收益事实仍可查询；
- API 不触发外部数据请求。

## Task 3：每日简报入口闭环

**Files:**

- Modify: `v2/backend/app/research/daily_brief.py`
- Modify: `v2/backend/app/api/research.py`
- Modify: `v2/frontend/src/api/client.ts`
- Modify: `v2/frontend/src/main.tsx`
- Test: `v2/backend/tests/test_research.py`

每日简报的每个重点题材展示：

- 是否已有同日同来源研究事件；
- 已结算周期和待结算周期；
- 历史研究次数和可用复盘次数；
- 最新一次复盘结论；
- “创建研究事件/查看研究事件”入口。

入口必须继续复用现有研究事件创建 API，重复点击返回已有事件，不创建重复篮子。跳转必须保留 `domain_id`、`theme_id` 和事件日期。

验收：

1. 未创建事件时显示创建入口。
2. 已创建同日事件时显示查看入口。
3. 事件日期改变时不误读今天数据。
4. 研究事件创建失败时显示结构化错误，不展示原始异常。

## Task 4：研究复盘结论区

**Files:**

- Modify: `v2/frontend/src/main.tsx`
- Modify: `v2/frontend/src/styles.css`
- Reuse: `v2/frontend/src/components/EvidencePanel.tsx`
- Test: `v2/frontend` TypeScript build

研究复盘详情顶部固定为以下顺序：

```text
结论摘要
  → 收益/基准/超额
  → 个股贡献与风险
  → 规则证据
  → 收益曲线
  → 篮子和信号明细
```

展示状态必须有四类：完整、部分、进行中、数据不足。所有“查看依据”按钮只读已有事实，不触发隐藏抓取。曲线继续支持 T+5/T+10/T+20 切换。

验收：桌面和窄窗口下不出现表格遮挡；空数据、部分数据和长题材名均有稳定布局；从贡献个股和对应信号返回时保留筛选条件。

## R1.2 已交付：统一动作上下文

统一摘要新增只读字段 `action_context`：

- `event_date`：研究事件的严格事件日；
- `signal_filter`：领域、题材、信号日和可用动作标签；
- `contributor_stock_codes`：摘要中已出现的贡献/拖累个股代码；
- `evidence.source_dates`、`observation_dates`、`settlement_dates`：来源观察和收益结算日期；
- `evidence.source_tables`、`version_chain`、`universe_snapshot_id`：可追溯来源和作用域。

新版页面不再在各区域自行拼接事件上下文。贡献股、归因个股和信号区使用同一事件日；信号区显式展示精确过滤条件；证据区展示实际来源日期和版本链。该交付不新增事实表、不改变评分公式、不触发外部数据请求。

## Task 5：真实样本验收

### R1.3 第一切片：分领域样本门槛已实现

样本准入接口和新版研究台现在同时返回全局门槛与分领域门槛，不新增数据表：

- 每个领域至少 5 条研究事件，才标记为“可观察样本”；
- 每个领域 T+5/T+10/T+20 各至少 10 条已结算事件，才标记为“跨领域强比较可用”；
- 至少 2 个领域同时达标，才允许输出跨领域强结论；
- 页面逐领域展示事件数、三个周期已结算数和下一步动作。

当前真实库已有 3 个领域，但事件数为 1、2、4，跨领域强比较正确保持关闭。剩余工作是继续积累真实研究事件并完成人工验收，不补造业务数据。

样本积累入口已补齐：新版研究样本卡片可以直接进入对应领域简报，并自动清空旧的题材、动作和日期筛选。该入口只负责导航，不创建研究事件、不写入事实。

先选择两个已有领域，不新建测试数据库，不伪造业务结算数据。使用真实研究事件和已有日行情进行人工验收：

- 每个领域至少积累 5 条可观察研究事件；
- 每个领域每个周期达到 10 条后，才允许把跨领域差异作为较强研究参考；
- 2 条只作为允许展示比较的最低门槛；
- 任一周期数据不足时，页面必须保留“数据不足”，不能回填零值。

人工验收项目：日期边界、篮子权重、基准价格、收益曲线、最大回撤、个股归因、版本链、未来数据标记、重复结算和跨页跳转。

## 完成门槛

满足以下条件后，本期才算完成：

1. 后端新增/修改测试全部通过；
2. V2 后端全量回归通过；
3. React 生产构建通过；
4. 每日简报、研究详情、题材比较、领域比较使用同一结算状态；
5. 缺失和进行中状态没有被平均收益或正负结论掩盖；
6. 两个领域完成真实样本人工验收；
7. 文档中的实现状态和下一步路线同步更新。

完成本期后，下一阶段才评估历史相似案例、LLM 复盘报告和执行约束升级。
