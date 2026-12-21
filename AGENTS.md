# Serendipity V2 Workspace Rules

## 1. Authoritative Context & Documentation Discipline
- Start new tasks by checking `v2/docs/handbook/00-README.md`, `v2/docs/handbook/06-operations-and-guardrails.md` (red lines & topology), and `v2/docs/handbook/05-status-and-gaps.md` (live status).
- **Strict static/dynamic separation**: Record progress logs, test counts, metrics, and closeouts **only** in `v2/docs/handbook/05-status-and-gaps.md` (keeping its §1 module matrix aligned with the latest milestone, with detailed historical per-package receipts archived in `v2/docs/handbook/milestones/closeout-ledger.md`). Never append dated execution logs to design docs or archived SOPs (`milestones/07`–`23`). Future enhancement ideas belong in `v2/docs/handbook/backlog/`.
- Update `v2/docs/handbook/02-data-layer-and-apis.md` (and affected `01`/`03`/`04`/`06`/`modules/*`) whenever schemas, API routes, ADRs, or data contracts actually change; use the `serendipity-handbook-sync` skill for full static/dynamic reconciliation.
- **Four-tier evidence rigor**: Never conflate `静态核验`, `离线单测`, `隔离实数/浏览器验收`, and `正式双库运行`. Explicitly label unverified runtime or external state as `未核实` — never guess.

## 2. Data, Secrets & Isolation Red Lines
- **Secrets**: Never read, print, or modify `.env` secrets (only update `.env.example` comments when introducing new env keys). Telemetry endpoints such as `slot_health.py` must return only sanitized slot labels/booleans/statuses — never key values or prefixes.
- **Read-only & formal stores**:
  - `D:\数据\QDCData` is strictly read-only (`?mode=ro`); legacy `data/serendipity_v2.db` was retired and removed on 2026-12-22 (superseded by formal D-drive dual DBs + `D:\数据\SerendipityDATAbase\backups\`).
  - Never write test data or run destructive DDL (`DROP TABLE`) against D-drive formal dual DBs (`D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite`). Always use isolated copies under `_tmp/<tag>/` and delete `_tmp/<tag>/` before committing.
- **Obsidian personal vault**: `D:\个人知识库` (especially `private`, permanently forbidden) is operated exclusively via `scripts/obsidian_market/`. Never reintroduce backend-managed vault patchers; frontend Obsidian cards (`obsidianCard.ts`) must remain pure clipboard-only with zero disk writes.
- **Sealed multi-agent isolation (ADR-15)**: Keep all sealed multi-agent source files (`v2/backend/app/research_lab/` non-`single_agent*`, `v2/backend/app/api/research_*`, `v2/backend/tests/sealed_multi_agent/`, `v2/frontend/src/pages/Research*.tsx`) intact with zero deletion, lazily imported only when `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=1` (default `0`).
- **Execution & paid-LLM safety**:
  - Keep automatic background scheduling disabled (`scheduler_runtime_v2.enabled=False`).
  - Do not trigger paid LLM calls (`llm_calls=0` by default) without explicit user approval; enforce `confirm_paid_llm=true` on Single-Agent session/message endpoints and manual news navigation (`1–5` items max); cross-module action bus (`ResearchActionBar`) may only **prefill** prompts and never auto-submit.
  - Preserve Single-Agent Lab approval-compute separation: Option A `.venv` bridge (`single_agent_bridge.py`) must never bypass human `submit_plan` review + explicit `approved=True & start=True` before launching the offline Docker container.

## 3. Architectural Invariants (Post-`v2.3-product-closure`)
- **QDC-native data layer**: All market/reference reads go strictly read-only through `v2/backend/app/platform_data/query_facade.py` (`platform_data/queries/*`) backed by `qdc_market.sqlite` (`amount_yuan` in yuan). Follow ADR-01 (three-time separation), ADR-02 (partial-missing degradation without zero-filling; Eastmoney `expected_member_count=NULL`, `member_ranking_ready=False`), and ADR-14 (news `intraday_strict=True` hard-block vs `mode="eod_research"` with `intraday_usable=False`).
- **Backend boundaries**:
  - Shared utilities live in `v2/backend/app/shared/`; never reintroduce root V1 packages (`core/`, `utils/`, `db/`).
  - Active app DDL belongs in `v2/db/schema_app_core.sql`; legacy/sealed DDL stays in `v2/db/schema_legacy_compat.sql`.
  - Wire provider error/success outcomes (`402/401/403/429/healthy`) into `app.llm.slot_health.record_runtime_slot_status` where applicable.
  - Never use deprecated `datetime.utcnow()`; always use `datetime.now(timezone.utc)`.
- **Frontend boundaries**:
  - Keep `v2/frontend/src/api/client.ts` and `v2/frontend/src/styles.css` as thin barrel exports; add domain APIs under `api/*.ts`, page views under `features/`, and styles under `styles/*.css`.
  - Keep Tailwind v4 layered cleanly alongside `styles/*.css`, preserve dual-theme (`dark`/`light`) & `prefers-reduced-motion` support, keep `DataSourcesPanel` strongly typed (0 `: any`), keep `index-*.js < 500 KB`, and keep heavy visualizations (`vendor-lightweight-charts`, `vendor-echarts`, `GraphCanvas`) lazily split.

## 4. Windows Sandbox, Testing & Git Conventions
- **Fast core regression**: Run `pytest -m core --basetemp ../../_tmp/pytest-<tag>` from `v2/backend` (~30s, `105+` cases) and remove `_tmp/pytest-<tag>` afterwards. Do **not** run parallel directory scans over `_tmp/` while `pytest` executes on Windows (avoids transient `WinError 5` handle contention).
- **Windows `TestClient` workaround**: FastAPI `TestClient` hangs on `socketpair` inside the Windows sandbox; run pure unit tests in sandbox and run HTTP/browser checks against an isolated local process when needed.
- **Windows Git lock**: If Git write operations (`git add`, `git commit`, `git tag`, `git config`) fail on `.git/*.lock` in sandbox, retry only that single Git write command outside sandbox while keeping read-only checks sandboxed.
- **Atomic commits**: Commit one logical package/feature at a time on `main` after verification. Never rewrite or delete golden tags (`v2.0-qdc-unified`, `v2.1-slim-clean`, `v2.2-ui-productized`, `v2.3-product-closure`, `v2.4-quant-core`, `v2.5-quant-pro`, `v2.6-quant-frontier`, `v2.7-quant-ai`, `v2.8-workbench-cockpit`, `v2.9-domain-graph-pro`, `v2.10-graph-quant-ready`, `v2.11-news-intel-pro`, `v2.12-stock-research-pro`, `v2.13-workbench-admin-pro`, `v3.0-serendipity-os`).
