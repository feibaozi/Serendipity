# Serendipity V2 Workspace Rules

## 1. Authoritative Context & Documentation Discipline
- Start new tasks by checking `v2/docs/handbook/00-README.md`, `v2/docs/handbook/06-operations-and-guardrails.md` (red lines & topology), and `v2/docs/handbook/05-status-and-gaps.md` (live status).
- **Strict static/dynamic separation**: Record progress logs, test counts, metrics, and closeouts **only** in `v2/docs/handbook/05-status-and-gaps.md`. Never append dated execution logs to design docs or SOPs (`07`, `08`, `09`).
- Update `v2/docs/handbook/02-data-layer-and-apis.md` only when schemas, API routes, or data contracts actually change.
- **Four-tier evidence rigor**: Never conflate `静态核验`, `离线单测`, `隔离实数/浏览器验收`, and `正式双库运行`. Explicitly label unverified runtime or external state as `未核实` — never guess.

## 2. Data, Secrets & Isolation Red Lines
- **Secrets**: Never read, print, or modify `.env` secrets (only update `.env.example` comments when introducing new env keys).
- **Read-only & formal stores**:
  - `D:\数据\QDCData` and `data/serendipity_v2.db` are strictly read-only (`?mode=ro`).
  - Never write test data or run destructive DDL (`DROP TABLE`) against D-drive formal dual DBs (`D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite`). Always use isolated copies under `_tmp/<tag>/` and delete `_tmp/<tag>/` before committing.
- **Obsidian personal vault**: `D:\个人知识库` (especially `private`, permanently forbidden) is operated exclusively via `scripts/obsidian_market/`. Never reintroduce backend-managed vault patchers.
- **Sealed multi-agent isolation (ADR-15)**: Keep all sealed multi-agent source files (`v2/backend/app/research_lab/` non-`single_agent*`, `v2/backend/app/api/research_*`, `v2/backend/tests/sealed_multi_agent/`) intact with zero deletion, lazily imported only when `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=1` (default `0`).
- **Execution safety**: Keep automatic background scheduling disabled (`scheduler_runtime_v2.enabled=False`). Do not trigger paid LLM calls (`llm_calls=0` by default) without explicit user approval.

## 3. Architectural Invariants (Post-`v2.1-slim-clean`)
- **QDC-native data layer**: All market/reference reads go strictly read-only through `v2/backend/app/platform_data/query_facade.py` (`platform_data/queries/*`) backed by `qdc_market.sqlite` (`amount_yuan` in yuan). Follow ADR-01 (three-time separation), ADR-02 (partial-missing degradation without zero-filling), and ADR-14 (news `intraday_strict=True` hard-block vs `mode="eod_research"` with `intraday_usable=False`).
- **Backend boundaries**:
  - Shared utilities live in `v2/backend/app/shared/`; never reintroduce root V1 packages (`core/`, `utils/`, `db/`).
  - Active app DDL belongs in `v2/db/schema_app_core.sql`; legacy/sealed DDL stays in `v2/db/schema_legacy_compat.sql`.
  - Never use deprecated `datetime.utcnow()`; always use `datetime.now(timezone.utc)`.
- **Frontend boundaries**:
  - Keep `v2/frontend/src/api/client.ts` and `v2/frontend/src/styles.css` as thin barrel exports; add domain APIs under `api/*.ts`, page views under `features/`, and styles under `styles/*.css`.
  - Keep `DataSourcesPanel` strongly typed (no `: any` prop-drilling) and keep the main production JS chunk (`index-*.js`) under `500 KB`.

## 4. Windows Sandbox, Testing & Git Conventions
- **Fast core regression**: Run `pytest -m core --basetemp ../../_tmp/pytest-<tag>` from `v2/backend` (~25s) and remove `_tmp/pytest-<tag>` afterwards.
- **Windows `TestClient` workaround**: FastAPI `TestClient` hangs on `socketpair` inside the Windows sandbox; run pure unit tests in sandbox and run HTTP/browser checks against an isolated local process when needed.
- **Windows Git lock**: If Git write operations (`git add`, `git commit`, `git tag`, `git config`) fail on `.git/*.lock` in sandbox, retry only that single Git write command outside sandbox while keeping read-only checks sandboxed.
- **Atomic commits**: Commit one logical package/feature at a time on `main` after verification. Never rewrite or delete golden tags (`v2.0-qdc-unified`, `v2.1-slim-clean`).
