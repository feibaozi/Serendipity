# Source Capability Baseline Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 建立可查询、可展示、可测试的数据源能力基线，为新闻、海外市场事实和后续新领域创建提供统一输入契约。

**Architecture:** 以现有 `PROBE_SPECS` 为来源注册表，补充业务用途、目标数据层和历史要求等静态契约；读取最近一次来源审计结果叠加为当前状态。能力矩阵只读，不新增数据库表，不参与评分和回填执行。

**Tech Stack:** FastAPI、SQLite 只读查询、Python、React、TypeScript、Vite。

---

### Task 1: 建立来源能力矩阵

**Files:**
- Create: `v2/backend/app/data_sources/capabilities.py`
- Test: `v2/backend/tests/test_source_capabilities.py`

**Steps:**
1. 定义新闻政策、海外商品/宏观、板块、财务、行情、资金和 LLM JSON 的业务分组。
2. 从 `PROBE_SPECS` 生成每个来源的标准字段、刷新规则、来源角色和当前审计状态。
3. 无审计记录时返回 `untested`，不得伪造 `passed`。
4. 对最近一次审计按 `provider/endpoint` 合并状态，并返回分组摘要和统一政策。

### Task 2: 接入只读 API

**Files:**
- Modify: `v2/backend/app/api/data_sources.py`

**Steps:**
1. 增加 `GET /api/v2/data-sources/capabilities`。
2. 返回矩阵、审计时间和当前能力状态；不触发网络探针和数据库写入。

### Task 3: 接入数据源工作台

**Files:**
- Create: `v2/frontend/src/components/SourceCapabilityMatrixPanel.tsx`
- Modify: `v2/frontend/src/api/client.ts`
- Modify: `v2/frontend/src/main.tsx`
- Modify: `v2/frontend/src/styles.css`

**Steps:**
1. 在“数据源健康”总览顶部显示四个核心业务域的能力状态。
2. 支持展开来源明细，展示字段契约、历史要求、最近审计状态和错误信息。
3. 失败/降级只作为来源能力提示，不直接阻断其他数据域。

### Task 4: 验证并更新文档

**Files:**
- Modify: `v2/docs/升级方案.md`
- Modify: `v2/docs/升级进度.md`
- Modify: `v2/docs/V2数据层.md`

**Steps:**
1. 运行来源能力专项测试和前端生产构建。
2. 记录本切片完成状态及下一步“新闻/海外事实正式适配器”边界。

### Task 5: 纳入历史股票状态来源

**Files:**
- Modify: `v2/backend/app/data_sources/models.py`
- Modify: `v2/backend/app/data_sources/probes.py`
- Modify: `v2/backend/app/data_sources/capabilities.py`
- Modify: `v2/frontend/src/components/SourceCapabilityMatrixPanel.tsx`
- Test: `v2/backend/tests/test_source_capabilities.py`

**Steps:**
1. 新增 `history_state` 来源类别，登记 `tushare/namechange`、`tushare/suspend_d`、`tushare/stock_st`。
2. 探针使用交易日历选择最近开市日；事件源的空事件样本在字段完整时视为有效响应，字段缺失仍失败。
3. 修正 `stock_basic` 探针的上市状态字段请求，防止请求字段遗漏造成误判。
4. 运行专项测试、Python 编译、前端构建和一次完整只读审计。快速审计不覆盖历史状态来源，完整审计结果才用于确认该类别。

**真实结果（2026-09-13）：** 修正探针样本窗口后，`namechange`、`suspend_d`、`stock_st` 均通过；`stock_st` 返回 204 行。完整审计共 29 条来源，其中 22 条通过、1 条降级、6 条失败。失败集中在网络受限的备用来源和未返回结果的 LLM JSON 探针。来源矩阵不把 ST 通过扩大解释为完整历史状态覆盖，仍要求后续按日期执行历史物化和严格验证。

### Task 6: 纳入实际板块主源并完成真实审计

**Files:**
- Modify: `v2/backend/app/data_sources/probes.py`
- Modify: `v2/backend/app/data_sources/audit.py`
- Modify: `v2/backend/app/data_sources/capabilities.py`
- Test: `v2/backend/tests/test_source_capabilities.py`
- Test: `v2/backend/tests/test_data_source_audit.py`

**Steps:**
1. 将 `tushare/ths_index`、`tushare/ths_member`、`tushare/ths_daily` 登记为板块来源能力，不再只审计备用板块源。
2. `ths_member` 先读取板块目录再选择一个有效板块代码；`ths_daily` 使用最近开市日；所有字段通过统一别名校验。
3. 快速审计纳入 `ths_daily`，完整审计覆盖三类 Tushare 板块来源。
4. 运行专项回归、前端构建、Python 编译和真实完整只读审计。

**真实结果（2026-09-13）：** 来源矩阵由 29 条扩展到 32 条。三个 Tushare 板块主源均通过，分别返回 `1725`、`191`、`1878` 行；三条历史状态源也均通过。完整审计运行 `e1751402-0718-4012-b504-e80e58d35656` 共 32 条：22 条通过、2 条降级、8 条失败。失败主要来自网络受限的 EastMoney/新浪/Choice 备用源、AkShare 财务备用源和 LLM JSON 探针无结果。`ths_daily` 的字段能力不包含成交额，因此后续事实适配器必须显式记录 `amount` 缺失，不能以换手率替代。

**验收边界：** 该任务只证明来源可连接、样本字段可解析；不证明两年历史覆盖、不证明历史板块成员可回放，也不直接写入任何业务事实。下一任务应建设板块标准事实适配器和日期覆盖校验。
