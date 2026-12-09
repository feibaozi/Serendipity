# Historical Replay Readiness Implementation Plan

**Goal:** 在历史决策重放前提供按领域、按交易日的输入覆盖检查，明确哪些日期可以严格重算，哪些日期因上游快照缺失而阻断。

**Architecture:** 新增只读 readiness 服务和调度 API，不修改现有事实表、不生成评分、不调用外部数据源。服务按交易日历检查市场宇宙、市场环境、题材评分、题材阶段、产业链机会、个股评分、动作信号以及日线行情，并返回逐层覆盖率、缺失日期和严格状态。

**Tech Stack:** FastAPI、SQLite、现有 V2 snapshot tables、React/TypeScript。

---

## 实施步骤

1. 增加后端只读覆盖计算函数和日期级结果结构。
2. 增加 `GET /api/v2/scheduler/historical-replay/readiness`。
3. 增加后端专项测试，覆盖完整、缺失和领域过滤。
4. 在历史数据质量区域增加日期、领域和覆盖矩阵展示。
5. 编译前端并运行专项及全量后端测试。

## 实施状态

- [x] 后端只读覆盖计算和接口
- [x] 完整输入、缺失输入专项测试
- [x] React 日期检查入口和分层覆盖展示
- [x] 前端生产构建、后端全量回归和真实接口验证

## 规则

- 交易日只来自 `trade_calendar_v2` 的 CN_A_SHARE 开市日。
- `market_universe_snapshot_v2`、`market_environment_snapshot_v2` 属于市场级输入。
- 题材评分、题材阶段、产业链机会、个股评分、动作信号按领域检查。
- 日线行情按动作信号涉及的股票检查，尚未产生信号时不把行情缺失误判为输入缺失。
- 全部输入覆盖且没有缺失日期时才是 `strict_ready`。
- 本步骤只读，不写入回放、评分或交易信号表。
