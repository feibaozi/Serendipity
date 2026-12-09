# P3.1 海外事实目录、覆盖审计与显式更新任务实施计划

> **Goal:** 将现有海外商品和宏观事实基础服务整理成可查询、可审计、可通过统一任务编排运行的最小闭环。

**Architecture:** 复用 `overseas_commodity_daily_v2`、`macro_series_daily_v2` 和 `overseas_fact_coverage_v2`，新增固定序列目录和只读 API。更新任务复用 V2 `pipeline_run_v2`，只在显式任务中执行，不加入每日闭环，待真实来源稳定性验收后再决定是否放量。

**Tech Stack:** FastAPI、SQLite、现有 AkShare/FRED 适配、V2 scheduler、React、TypeScript、Vite、pytest。

---

### Task 1: 序列目录与 API

**Files:**
- Modify: `v2/backend/app/data_history/overseas_facts.py`
- Create: `v2/backend/app/api/overseas_facts.py`
- Modify: `v2/backend/app/main.py`
- Test: `v2/backend/tests/test_overseas_facts.py`

1. 固定登记当前已验证的 `GC`、`SI`、`HG`、`CL` 和 `DGS10`，注明类型、频率、单位、来源和字段。
2. 增加 `GET /api/v2/overseas-facts/catalog`。
3. 增加 `GET /api/v2/overseas-facts/coverage`，按日期区间和可选序列返回覆盖、缺口、partial、failed。
4. 空区间、非法日期和未知序列必须返回明确错误，不生成数据。

### Task 2: 接入统一任务编排

**Files:**
- Modify: `v2/backend/app/scheduler/runs.py`
- Test: `v2/backend/tests/test_scheduler.py`

1. 新增显式任务 `overseas_fact_update`，读取 `start_date/end_date`，复用现有抓取和幂等写入。
2. 将任务加入 `ALLOWED_TASKS`，但暂不加入 `DAILY_CLOSEOUT_TASKS`、`ANALYSIS_SNAPSHOT_TASKS` 或自动重试。
3. 任务成功、部分成功、失败分别保留来源结果和覆盖摘要；来源失败不修改国内行情、评分和简报状态。
4. 调度 API 不新增专用路由；现有 `/api/v2/scheduler/runs` 的显式 `tasks` 已足够承载该任务。

### Task 3: 管理端覆盖面板

**Files:**
- Create: `v2/frontend/src/components/admin/OverseasFactsPanel.tsx`
- Modify: `v2/frontend/src/api/client.ts`
- Modify: `v2/frontend/src/components/admin/AdminWorkspaceNav.tsx`
- Modify: `v2/frontend/src/hooks/useAdminNavigation.ts`
- Modify: `v2/frontend/src/features/admin/DataSourcesPanel.tsx`
- Modify: `v2/frontend/src/styles.css`

1. 在系统管理的数据资产区增加“海外事实”页面。
2. 展示序列目录、日期筛选、覆盖率、缺口和来源，不把缺口直接混入国内数据质量总状态。
3. 提供“检查覆盖”和“执行一次显式更新”两个动作；更新通过现有 scheduler 任务记录，不另建任务表。

### Task 4: 验证与文档

1. 运行海外事实专项测试、scheduler 专项测试、后端全量测试和前端构建。
2. 用无网络/空返回模拟验证：事实表不写伪造值，覆盖表保留 partial/failed，任务返回可定位状态。
3. 更新 `v2/docs/升级进度.md` 和新闻/海外一体化方案，明确 P3.1 已完成，P3.2 才考虑纳入每日闭环和增加更多序列。

### P3.2 日期语义与来源质量收口

P3.1 实际验收发现，海外商品和 FRED 序列不能按中国 A 股交易日逐日比较。P3.2 将日期口径固定为 `source_observed`：请求区间使用用户输入的自然日边界，覆盖状态只由来源实际观测、正常空档、部分质量和请求失败决定。

1. 目录显式记录 `coverage_rule=source_observed`，前端不再提示“按中国 A 股开市日对齐”。
2. `normal_empty` 表示来源成功返回但该日没有观测，写入覆盖表供审计，但不降低该序列状态。
3. 商品 `close`、宏观 `value` 必须是有限数值；非法行被丢弃并计数。相同序列同一日期重复记录只保留最后一条，并记录重复标记。
4. 覆盖接口返回 `observed_date_count`、`normal_empty_date_count`、`resolved_date_count` 和 `resolution_pct`，同时保留缺失、部分、失败日期，避免把“没有观测”误报成“来源故障”。
5. 仍不纳入每日闭环、国内评分和简报；待来源稳定性和实际解释价值单独验收后再评估 P3.3。

### P3.3 确定性派生指标（已实现）

P3.3 在原始海外事实层之上增加独立的派生层，不修改商品和宏观原始表，也不把海外指标接入国内题材、产业链、动作信号或每日闭环。派生结果写入 `overseas_fact_derived_daily_v2`，每行绑定 `source_id`、`derived_source_id`、`metric_version`、实际观测日期和计算参数，支持重算与审计。

首版只计算四类确定性指标：

- 1 日变化率、5 日变化率；
- 5 个观测和 20 个观测的移动均值；
- 最近 60 个来源观测中的分位数；
- `uptrend/downtrend/range/insufficient_history` 趋势标签。

计算严格使用来源实际观测序列，不把周末、节假日或来源正常空档补成 0，也不把中国 A 股交易日历套到海外序列上。历史不足只标记派生行 `partial`，不伪造指标。

新增显式调度任务 `overseas_fact_metrics_update` 和只读接口：

```text
GET /api/v2/overseas-facts/metrics
```

管理端“海外事实”面板增加“计算派生指标”和“查询派生指标”，只展示最新值、变化率、均线、分位数和趋势序列。该任务不加入默认任务、自动重试、国内评分、动作信号和每日简报；只有后续明确完成解释价值验收，才评估是否消费这些派生结果。

### P3.4 解释关联层（已实现）

P3.4 只负责回答“某个海外派生事实与哪个研究对象有关、依据是什么”，不负责生成投资结论。关联采用 `config/overseas_fact_context_links.yaml` 显式登记，禁止 LLM 直接猜测或写入关系；当前仅登记 DGS10 与 `solar_pv` 领域、`pv_power_conversion_storage` 产业链节点的受支持关系，其他序列没有登记时保持“无注册映射”的正常状态。

新增独立表 `overseas_fact_context_link_v2`，每条记录保存交易日、序列、目标对象、关系类型、置信度、规则 ID、指标版本和 `evidence_json`。新增显式任务 `overseas_fact_context_linkage_update` 与查询接口：

```text
GET /api/v2/overseas-facts/context-links
```

系统管理 → 数据源 → 数据资产 → 海外事实增加“查询解释关联”。页面展示目标对象、关系、置信度、规则依据和指标质量；未映射序列不降低海外事实状态，也不进入国内评分、动作信号、每日简报或 Obsidian。任务和数据库写入均幂等，派生指标不存在时明确阻断。

### P3.5 历史回放截断验收（已实现）

P3.5 增加只读接口 `GET /api/v2/overseas-facts/replay-readiness`，按用户给定的查询区间和 `as_of_date` 同时检查 `overseas_fact_derived_daily_v2` 与 `overseas_fact_context_link_v2`。结果分别返回区间总量、截点前可见量、截点后排除量、最新可见日期、可见序列和目标对象；截点前没有派生指标时才阻断。历史截断检查不写库、不调用 LLM、不改变评分、动作信号和每日闭环。

管理端海外事实面板增加“历史截点”和“验证历史截断”，明确显示消费策略为 `audit_only_not_consumed_by_scores_or_daily_closeout`。P3.5 完成后，海外事实仍保持独立事实层，是否纳入每日闭环需要后续单独评估，不作为本阶段默认行为。
