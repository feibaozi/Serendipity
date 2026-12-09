# 宇宙历史状态与作用域实施计划

> For Claude: REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 将市场宇宙从“结构化历史快照”升级为具备严格点时状态、统一下游作用域和可持续日常更新能力的基础层。

**Architecture:** 保留现有 stock_master_v2 作为当前规范主数据，新增按标的和业务日期保存的历史状态层。宇宙快照构建时优先读取同日历史状态，缺少状态证据时显式标记为 degraded/unverified，禁止静默伪装成严格历史结果。评分、研究、篮子和复盘结果统一保存 universe_snapshot_id；原始行情和财务事实仍与宇宙作用域分离。

**Tech Stack:** SQLite、FastAPI、React、现有数据源路由器、pytest、Vite/TypeScript。

---

## 目标边界

本计划分为四个阶段：

1. P0-A：历史状态表、导入接口和点时状态读取。
2. P0-B：宇宙快照构建接入历史状态，并输出点时质量。
3. P0-B.1：历史状态源能力审计和小样本严格闸门。
4. P0-C：评分、研究、篮子、复盘和回测统一保存并校验 universe_snapshot_id。
4. P1：日常调度、板块/概念历史映射和存储优化。

现有 242 个交易日快照不删除、不直接改写。新的严格点时状态回填必须另有 source_run_id 和质量状态，完成对比验收后再决定是否重建同日期快照。

### Task 1：历史状态表和迁移

**Files:**
- Modify: v2/db/schema.sql
- Modify: v2/backend/app/db/connection.py
- Test: v2/backend/tests/test_market_universe_state.py

**内容：**
新增 stock_master_history_v2，按 stock_code、as_of_date 和 source_id 保存名称、上市状态、ST 状态、停牌状态、上市/退市日期、来源、抓取时间、数据版本和质量状态。历史状态表是点时判断的证据，不覆盖当前主数据。

验收：临时数据库初始化后表和索引存在；重复导入同一来源同一日期幂等；不同来源可以并存。

### Task 2：历史状态服务和 API

**Files:**
- Create: v2/backend/app/market_universe/state.py
- Modify: v2/backend/app/api/market_universe.py
- Test: v2/backend/tests/test_market_universe_state.py

**内容：**
提供规范化、批量 upsert、按日期读取、单股读取和覆盖质量统计。接口必须返回 observed/partial/missing 状态，不能只返回行数。

验收：可按日期回查单股当时名称和状态；缺少记录时明确返回 missing；API 不改变已有宇宙快照。

### Task 2A：历史状态源能力审计

**Files:**
- Create: v2/backend/app/market_universe/state_source.py
- Modify: v2/backend/app/api/market_universe.py
- Test: v2/backend/tests/test_market_universe_state_source.py

**内容：**
按上市边界、历史名称、停牌事件、ST 状态四个 facet 审计候选来源。审计必须能区分“接口连通”“字段可用”“历史覆盖”“严格可验证”，并输出 strict_ready 和阻断原因。默认不自动写入业务历史表；通过小样本人工对比后，才允许调用历史状态 upsert。

当前设计结论：stock_basic 不足以承担历史状态；namechange 和 suspend_d 需要事件区间重建；ST 只有名称推断时仍是 inferred。

验收：使用 fake requester 可以完整测试；缺少任一关键 facet 时 strict_ready=false；网络/token 失败只记录审计结果，不污染历史状态表。

### Task 2B：事件源到交易日区间重建

**Files:**
- Modify: v2/backend/app/market_universe/state_source.py
- Test: v2/backend/tests/test_market_universe_state_source.py

**内容：**

- namechange：按 [start_date, end_date] 生成名称区间；缺少 end_date 时只延伸到下一次变更日前一天或本次审计窗口末日，不能把当前名称倒灌到更早日期。
- suspend_d：S 从事件日开始计入停牌，连续 S 表示每日停牌观测，R 当日视为恢复交易，形成 [S, R-1] 的停牌区间；必须保留 suspend_timing 以区分日内停牌；未配对、同日冲突和数据缺口必须保留为 partial/conflict。
- 只对调用方传入的交易日集合物化状态；事件覆盖之外的日期返回 unknown，不使用默认“未停牌”或默认当前名称。
- 每个状态保留来源事件索引、区间、冲突和质量状态；该步骤不写入生产历史表。

**验收：**覆盖窗口前事件延续、事件后未知、开区间、停牌复牌配对和同日冲突；纯函数测试通过后，才能进入有真实历史事件的样本差异报告。

### Task 3：快照构建点时化

**Files:**
- Modify: v2/backend/app/market_universe/service.py
- Modify: v2/db/schema.sql
- Test: v2/backend/tests/test_market_universe.py

**内容：**
构建快照时优先使用同一 as_of_date 的历史状态。没有历史状态时保留兼容回退，但成员和快照必须标记 state_quality_status=unverified，TRADABLE_A/RESEARCHABLE_A 不得被报告为严格 verified。

验收：历史 ST、停牌、改名样本按当日状态判断；未来状态不会影响过去快照；缺状态时质量状态可见。

### Task 4：下游作用域契约

**Files:**
- Modify: 评分、研究、复盘、篮子和回测对应 API 与仓储模块
- Modify: v2/db/schema.sql
- Test: 对应业务专项测试

**内容：**
所有衍生结果保存 universe_snapshot_id；历史查询必须显式传入 snapshot_id 或等价 scope。没有作用域时返回 scope_missing，不静默使用最新快照。

验收：同一输入使用不同宇宙快照可以重现不同成员集合；结果详情能展示规则、版本、市场和 as_of_date。

### Task 5：日常调度接入

**Files:**
- Modify: v2/backend/app/scheduler/runs.py
- Modify: v2/backend/app/api/scheduler.py
- Create/Modify: v2/backend/tests/test_scheduler_universe.py

**内容：**
加入 universe_snapshot_update 任务：刷新主数据、写入当日历史状态、按四条规则幂等构建当日快照、输出质量摘要。自动运行仍受现有 manual_until_validated 开关控制。

验收：同一交易日重复执行不产生重复快照；失败不污染其他任务；质量摘要能区分 missing/partial/verified。

### Task 6：U1 板块和概念历史映射

**Files:**
- Create: 规范板块/概念表、日期化成分表和别名表
- Modify: 领域/题材服务
- Test: 板块历史映射专项测试

**内容：**
在点时股票宇宙稳定后，再保存行业、概念、题材与股票的日期化关系，禁止使用当前成分回填历史。

### Task 7：成员存储和分析层优化

**Files:**
- Modify: v2/db/schema.sql and data export tools
- Test: storage compatibility tests

**内容：**
评估父快照继承、变化差分、DuckDB/Parquet 分析层。只做新表和双读验证，不直接改写已验收历史。

---

## 当前执行顺序

- [x] 文档边界和风险修正
- [x] P0-A 历史状态表、服务、API 与专项测试（已完成；不改动现有快照）
- [x] P0-B 快照点时优先读取与状态质量（已完成；无证据时显式 unverified，不改写旧快照）
- [x] P0-B.1 历史状态源能力审计器、API 与 fake requester 测试（代码完成；首轮真实审计已执行但严格闸门未通过）
- [x] P0-B.2 namechange/suspend_d 事件到交易日区间重建纯函数与专项测试（代码完成；待真实事件样本差异报告）
- [x] P0-B.3 真实事件样本报告与日线交叉核验（首轮已执行；发现停牌语义/日线矛盾，严格闸门未通过）
- [x] P0-B.4 复核 suspend_timing 语义并接入 stock_st 权威候选（真实代理权限已验证；两日全量物化、证据校验与 strict readiness 已通过）
- [x] P0-C-1 ??????????/?????????????????????????????????
- [x] P0-C-2 ??????????????????????????????
- [x] P0-C-3 作用域传入题材评分快照与研究事件创建，并在复盘详情显示作用域（缺省仍兼容）
- [x] P0-C-4a Stock-score evidence scope, legacy compatibility migration, and React stock-view display
- [x] P0-C-4b Universe-derived market metric: separate from public facts, explicit scope, metric version, quality provenance, and React inspection
- [x] P0-C-4c.1 Strict backtest readiness gate: explicit BACKTEST_A, historical state, calendar, and V2 daily-price evidence
- [x] P0-C-4c.1a Scoped V2 daily-price preparation job with snapshot context and bounded member paging
- [x] P0-C-4c.1b Historical state materialization plus authoritative ST source/sample validation
- [x] P0-C-4c.2 Static-basket backtest executor, result model, and production strict scope enforcement（等权静态执行器、结果表和 API 已完成）
- [x] P0-C-4c.2a 多日停牌估值策略与净值曲线验收（区分源数据完整和篮子估值完整；禁止隐式前收填充）

### V1 policy decision record

The V1 defaults are now confirmed: delayed entries keep cash, raw prices are used, equal-weight target weights are fixed, suspension days use an explicit last-observed-close mark, resumption uses the opening price, unavailable end values remain unrealized, settlement extension is opt-in with a 20-trading-day cap, costs/slippage are zero, and limit/T+1 execution constraints remain outside V1. Future work must first add corporate-action/adjustment facts, then cost models, then A-share execution constraints, dynamic rebalancing and multi-scenario result presentation.
- [ ] P0-C downstream scope integration (close after the two items above and the strict gate)
- [ ] P1 日常调度
- [ ] P1 板块/概念历史映射
- [ ] P2 存储优化
