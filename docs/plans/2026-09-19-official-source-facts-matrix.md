# Official Source Facts Matrix Implementation Plan

**Goal:** Build one read-only official-timeline matrix that reports the coverage and freshness of every core source-fact domain before derived scores are generated.

**Architecture:** Reuse the existing trade-calendar-based coverage functions and specialized quality functions. The new matrix is an additive field on the existing history coverage response, so existing consumers of `tables` remain unchanged. No new database table, no score recalculation, and no source-data deletion are involved.

**Tech Stack:** FastAPI, Python, SQLite, existing V2 data-history quality services, pytest, React/TypeScript consumer types.

---

### Task 1: Define the source-fact matrix contract ✅

**Files:**
- Modify: `v2/backend/app/data_history/coverage.py`
- Test: `v2/backend/tests/test_source_fact_matrix.py`

Add a read-only `source_facts` payload containing table key, business label, data layer, source policy, coverage dimension, official date range, coverage status, latest business date, latest ingestion time, and missing dates where applicable.

### Task 2: Reuse existing quality functions ✅

**Files:**
- Modify: `v2/backend/app/data_history/coverage.py`

Compose existing quality functions for stock master, financial coverage, Choice historical membership, universe snapshots, news, and overseas facts. Do not duplicate their SQL or invent fallback data.

### Task 3: Expose the matrix through the existing endpoint ✅

**Files:**
- Modify: `v2/backend/app/data_history/coverage.py`
- Modify: `v2/backend/app/api/data_history.py` only if routing changes are required
- Test: `v2/backend/tests/test_source_fact_matrix.py`

Keep `/api/v2/history/quality/coverage` backward compatible and add `source_facts`, `source_fact_summary`, and `official_scope` fields to the existing response.

### Task 4: Update the V2 data-source panel contract ✅

**Files:**
- Modify: `v2/frontend/src/api/client.ts`

Add optional TypeScript types for `source_facts` so the next UI slice can render the matrix without changing existing table cards.

### Task 5: Verify and record ✅

Run the focused source-fact tests, V2 backend suite, and frontend type check. Record the real matrix result and any remaining gaps in `v2/docs/升级进度.md`.

**Implementation result:** 15 source-fact rows are composed from existing quality readers. The official range remains
calendar-driven; financial/report-period data is reported by observation counts, not fabricated trade-date coverage. The
endpoint keeps the existing `tables` field and adds `source_facts` plus `source_fact_summary`. No database schema or
downstream scoring rule changed.

### Task 6: Render the matrix in the V2 data-source panel ✅

The existing historical-quality area now shows the source-fact summary above the legacy table cards. Each row exposes
status, daily-required flag, source policy, coverage dimension, latest date, and an expandable detail block. The legacy
cards and their repair actions remain unchanged.

### Task 7: Close the financial source-fact repair loop ✅

The financial source is now evaluated at report-period and field level. A non-empty primary response is no longer treated as
complete by itself: when a target period or one of the normalized financial fields is missing, the approved fallback source
is queried and its values are merged by report period. The coverage-gap job now targets both `missing_overdue` and
`reported_incomplete` stocks, and its final status remains `partial` when any repairable field gap survives the post-run
coverage check. A stock with no source observation remains an isolated exception case.

This is an execution-path fix, not a synthetic-data rule: the live check still reports `002731` as source-side unobserved
because Tushare returned only `2025-09-30` for the requested window and AkShare returned no rows. The existing financial
gap job was then executed for all `201` gap stocks: `201/201` were processed successfully and `5,950` rows were written
idempotently. The post-run matrix reports `140,687` due cells, `139,776` usable, `908` reported-incomplete, and `3` with
no observation. The remaining `partial` status is therefore a real source/field limitation, not a failed job or matrix
assembly error; further work should audit the `908` missing fields by field and security type rather than blindly retrying
the same request. No new table or separate repair subsystem is required.

### Task 8: Correct financial institution applicability ✅

The field rule now treats `多元金融` as a financial-institution industry alongside banks, securities firms, and insurers;
`grossprofit_margin` is optional for these industries because it is not universally comparable. The correction is applied at
coverage calculation time and does not rewrite source facts. The live result is now `139,954/140,687` usable cells,
`99.48%` coverage, `730` reported-incomplete cells, and `3` source-unobserved cells. A read-only Choice probe also
confirmed that its available `ROEAVG/BPS/ROA/ROIC` indicators do not semantically replace the required financial fields,
so no unverified Choice-to-core-field mapping was added.
