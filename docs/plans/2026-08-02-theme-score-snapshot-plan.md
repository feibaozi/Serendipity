# V2 Theme Score Snapshot Implementation Plan

> **For Codex:** Execute this plan task by task with focused verification after each task.

**Goal:** Persist explainable theme mainline scores by day and expose a history API for later trend charts and review workflows.

**Architecture:** Extend the existing SQLite schema with one daily snapshot table. Store the complete unified score protocol as JSON, plus indexed domain/theme/version/date columns and source-quality JSON for fast filtering. Add a repository module and two domain-scoped endpoints: POST to calculate and upsert a snapshot, GET to read the historical series. Existing static theme listing and non-persisting dynamic detail remain backward compatible.

**Tech Stack:** FastAPI, SQLite, Python, Pydantic response envelopes, React/TypeScript, SVG chart.

---

### Task 1: Add the daily snapshot table

**Files:**
- Modify: `v2/db/schema.sql`

Add `theme_score_snapshot_v2` with a stable `snapshot_id`, domain/theme/version/date indexes, the full `score_json`, source quality JSON, and timestamps. Use a unique constraint over domain, theme, score version and score date.

Verify with `init_db()` against a temporary SQLite path.

### Task 2: Implement snapshot repository

**Files:**
- Create: `v2/backend/app/themes/snapshots.py`
- Test: `v2/backend/tests/test_theme_snapshots.py`

Implement daily upsert and history retrieval. Normalize the score date from `score.as_of`, serialize JSON using UTF-8-safe stable encoding, and return a small API-ready record.

### Task 3: Add calculate-and-save and history APIs

**Files:**
- Modify: `v2/backend/app/api/domains.py`
- Test: `v2/backend/tests/test_domains_themes.py`

Add `POST /api/v2/domains/{domain_id}/themes/{theme_id}/score-snapshots` and `GET /api/v2/domains/{domain_id}/themes/{theme_id}/score-snapshots`. The POST computes the dynamic score through the existing detail service, upserts the daily snapshot, and returns the updated history. The GET never triggers external data requests.

### Task 4: Add frontend persistence and history chart

**Files:**
- Modify: `v2/frontend/src/api/client.ts`
- Modify: `v2/frontend/src/main.tsx`
- Modify: `v2/frontend/src/styles.css`

Replace the detail action with ?calculate and save dynamic score?, load history on theme selection, and render a compact 0-100 SVG trend chart with latest score, date and data-point count.

### Task 5: Regression and runtime verification

Run backend tests, frontend build, a mocked POST/GET API test, and a live request against the running V2 backend. Confirm static list behavior and existing evidence endpoints remain unchanged.
