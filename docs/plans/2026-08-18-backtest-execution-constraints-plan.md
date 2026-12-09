# Backtest Execution Constraints Implementation Plan

> **For Codex:** Execute this plan task by task in the current workspace and verify each step before moving on.

**Goal:** Add a transparent, optional A-share execution-constraint layer to the V2 static backtest without changing the existing zero-cost/valuation-only baseline.

**Architecture:** Keep execution constraints inside the static backtest execution layer as a pure post-valuation audit. `valuation_only` remains the default and preserves current results; `a_share_fact_check_v1` adds T+1 realizability flags, suspension/price-gap observations, and possible limit-up/down warnings. The first slice stores the full aggregate explanation in `summary_json` and the selected model/parameters in `provenance_json`; it does not add a table or mutate source daily facts.

**Tech Stack:** FastAPI, Pydantic, SQLite JSON fields, Python pure functions, React + TypeScript.

---

## Rule Boundary

- `valuation_only`: current behavior; no constraint audit and no result changes.
- `a_share_fact_check_v1`: audit the existing static buy-and-hold path.
  - A position entered on the requested exit date is marked `t_plus_one_exit_blocked` and remains a mark-to-market position rather than an executable exit.
  - Missing close/price observations remain stale or unresolved and are counted explicitly.
  - `pct_change >= 9.8` or `pct_change <= -9.8` remains a possible-event proxy. Observed `limit_list_d` facts and the `a_share_limit_rule_audit_v1` layer may explain board/ST context, but neither is an order hard block in this slice.
  - This slice does not simulate order queues, intraday fills, board-specific price-limit rounding, T+1 sell lots, or dynamic rebalancing.

## Task 1: Add the pure constraint evaluator

**Files:**
- Modify: `v2/backend/app/backtests/static_executor.py`
- Test: `v2/backend/tests/test_backtest_readiness.py`

1. Extend price loading with `pre_close`, `high`, `low`, and `pct_change`.
2. Add `A_SHARE_FACT_CHECK_CONSTRAINT_MODEL` and a supported-model set.
3. Add a pure evaluator that receives positions, equity curve, open dates, price facts and a model, then returns unchanged valuation rows plus an explainable `constraint_summary`.
4. Mark positions whose actual entry date equals the final date as non-realizable under T+1; preserve the mark-to-market return and add a reason.
5. Count stale/missing price dates and possible limit events; return `partial` when limit facts are not authoritative.
6. Reject unknown execution-constraint models before readiness/execution.

## Task 2: Persist the selected policy and API contract

**Files:**
- Modify: `v2/backend/app/backtests/static_executor.py`
- Modify: `v2/backend/app/api/backtests.py`
- Test: `v2/backend/tests/test_backtest_readiness.py`

1. Add `execution_constraint_model` to `execute_static_backtest` and `StaticBacktestRequest`, defaulting to `valuation_only`.
2. Pass the selected model through `input_json`, `provenance_json`, result data and `backtest_run_v2.execution_constraint_model`.
3. Persist the aggregate `summary.execution_constraint_summary` without adding a new table or changing source data.
4. Verify old payloads still execute through the unchanged default path and new models are auditable.

## Task 3: Add the smallest usable UI control

**Files:**
- Modify: `v2/frontend/src/api/client.ts`
- Modify: `v2/frontend/src/components/BacktestPanel.tsx`
- Modify: `v2/frontend/src/main.tsx`
- Modify: `v2/frontend/src/styles.css`

1. Add a selector for `valuation_only` and `a_share_fact_check_v1`.
2. Show the constraint summary beside the existing execution policy details.
3. Explain that possible limit events are warnings when authoritative board/ST facts are absent.
4. Keep `valuation_only` selected by default and clear stale results when the user changes the policy.

## Task 4: Verify and document

1. Add pure-function and persistence tests for default, T+1-blocked and partial-limit-fact cases.
2. Run focused tests, the complete V2 backend suite and the React production build.
3. Check backend/frontend health after restart.
4. Update `v2/docs/升级方案.md`, `v2/docs/升级进度.md`, `v2/docs/V2数据层.md` and this plan with the completed slice and the remaining order-level execution work.

<div style="border:2px solid #c62828;padding:12px;color:#c62828;background:#fff5f5;margin:12px 0;">
<strong>Implementation checkpoint（2026-08-18）</strong><br>
Tasks 1-4 are implemented: the backtest accepts <code>a_share_fact_check_v1</code>, persists the selected policy and aggregate explanation, and the React panel exposes the selector and summary. Focused acceptance passes <code>16 passed</code>; the integrated execution/limit-fact slice passes <code>19 passed</code>; the full V2 backend regression passes <code>393 passed</code>; the React production build and restarted API health check pass. Order-level fill simulation, board/ST-specific limit rules and dynamic rebalancing remain out of scope for this slice.
</div>
