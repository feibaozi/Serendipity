# Serendipity V2 — Developer & Operations Quick Reference

> Product overview & screenshots: [English README](../README.md) · [中文 README](../README.zh-CN.md)  
> Authoritative architecture & live status ledger: [Engineering Handbook](docs/handbook/00-README.md) · [Live Status & Gaps](docs/handbook/05-status-and-gaps.md)

This file is a concise command and directory reference for developing, testing, and operating the `v2/` application monorepo. Dated progress logs and acceptance metrics are intentionally excluded here and tracked exclusively in [05-status-and-gaps.md](docs/handbook/05-status-and-gaps.md).

---

## 1. Directory Layout

```text
v2/
├── backend/    # FastAPI service (/api/v2), QDC read-only facade, domain/graph/news/stock/quant engines, pytest suite
├── frontend/   # React + TypeScript + Vite + Tailwind v4 SPA (5 cognitive zones + lazy heavy visualizations)
├── db/         # Active core schema (schema_app_core.sql) & opt-in legacy compat schema (schema_legacy_compat.sql)
├── docs/       # Engineering Handbook (handbook/), UI screenshots (assets/), immutable audit receipts (audits/)
└── scripts/    # Backfill, QDC sync, PIT lake, and audit utility scripts
```

---

## 2. Local Development & Launchers

From the **repository root**:

```powershell
# Launch both FastAPI backend (8703) and Vite frontend (5173)
.\start_v2.ps1

# Pre-flight check only (no processes started)
.\start_v2.ps1 -CheckOnly

# Start backend or frontend individually
.\start_v2.ps1 -BackendOnly
.\start_v2.ps1 -FrontendOnly
```

Manual start (if running without the helper script):

```powershell
# Terminal 1 — Backend (passes root .env)
cd v2/backend
C:\veighna_studio\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8703 --env-file ../../.env

# Terminal 2 — Frontend (proxies /api -> 127.0.0.1:8703)
cd v2/frontend
npm ci
npm run dev
```

- Frontend URL: `http://127.0.0.1:5173`
- Backend Health: `http://127.0.0.1:8703/api/v2/health`

---

## 3. Database & Data Lake Configuration

Configure paths in repository root `.env` (see [.env.example](../.env.example); never commit `.env`):

| Env Variable | Role | Access Mode |
| --- | --- | --- |
| `SERENDIPITY_MARKET_DB` | QDC unified market facts (`qdc_market.sqlite`) | Strictly `?mode=ro` in all app queries |
| `SERENDIPITY_APP_DB` | Business state, `rev=4` graph, research ledger, quant metadata (`serendipity_app.sqlite`) | Read/Write via `app/db/connection.py` |
| `SERENDIPITY_QUANT_LAKE_ROOT` | DuckDB/Polars 5-year PIT Parquet panels & ML artifacts (`quant_lake/`) | Read/Write by Quant Studio |
| `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT` | Mount sealed legacy multi-agent routes (`0` default, `1` opt-in) | Opt-in only |

Schema definitions:
- Active core DDL: [db/schema_app_core.sql](db/schema_app_core.sql)
- Legacy / sealed compatibility DDL: [db/schema_legacy_compat.sql](db/schema_legacy_compat.sql)
- LLM slot routing & guardrails: [config/llm_routing.yaml](../config/llm_routing.yaml)

---

## 4. Testing & Build Commands

```powershell
# Fast backend core regression (isolated basetemp; clean _tmp/pytest-check afterwards)
cd v2/backend
C:\veighna_studio\python.exe -m pytest -m core --basetemp ../../_tmp/pytest-check

# Frontend TypeScript check & production build (must stay < 500 KB main chunk)
cd v2/frontend
npm run build
```

> **Isolation Rule**: Never run tests or destructive DDL against formal D-drive databases (`qdc_market.sqlite`, `serendipity_app.sqlite`). Always run isolated checks against temporary copies under `_tmp/` and remove them before committing.

---

## 5. Isolated Single-Agent Research Lab (`.venv` + Port `8704`)

The Single-Agent Research Lab runs via a dedicated project `.venv` (separate from the host Python environment) and enforces mandatory human `submit_plan` approval before launching offline Docker compute containers.

First-time `.venv` installation (from repository root; never overwrite an existing `.venv`):

```powershell
if (Test-Path .venv) { throw 'Existing .venv detected; inspect before modifying.' }
& C:/veighna_studio/python.exe -m venv .venv
& ./.venv/Scripts/python.exe -m pip install -r v2/backend/requirements-research.txt
& ./.venv/Scripts/python.exe -m pip check
```

Verify SDK deployment or launch the dedicated research API (`127.0.0.1:8704`):

```powershell
# Read-only SDK & runtime pre-flight check (0 LLM calls, no queue worker)
.\start_research_lab.ps1 -CheckOnly

# Start isolated research lab service on port 8704
.\start_research_lab.ps1
```

---

## 6. Key Handbook Links

- **Handbook Index**: [docs/handbook/00-README.md](docs/handbook/00-README.md)
- **Data Layer & API Contracts**: [docs/handbook/02-data-layer-and-apis.md](docs/handbook/02-data-layer-and-apis.md)
- **Live Module Status & Gaps**: [docs/handbook/05-status-and-gaps.md](docs/handbook/05-status-and-gaps.md)
- **Operations, Ports & Safety Guardrails**: [docs/handbook/06-operations-and-guardrails.md](docs/handbook/06-operations-and-guardrails.md)
