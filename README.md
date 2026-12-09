# Serendipity

For current V2 design, SOPs, module status, and acceptance evidence, use the [V2 documentation center](v2/docs/README.md). This README is the product overview and quick-start guide; dated status notes should not replace module progress records.

Serendipity is a personal A-share investment research workbench. It connects market discovery, domain configuration, theme and industry-chain analysis, research events, stock scoring, backtesting, and historical replay into one auditable workflow.

## Dated Status Snapshot (2026-11-04; Not Current)

- Mainline: `V2` React + FastAPI application
- Snapshot as of 2026-11-04: two replacement domains and their 90-object/196-edge matching graph were ready, with current-version compact cards. Stable identity admission, the single-definition creation contract, and manual identity decisions were integrated. A limited three-article formal processing/consumption trial had passed; full news processing and scheduling remained disabled. See the [execution audit](v2/docs/audits/2026-11-04-admission-domain-release/README.md). For current module status, use the [V2 documentation center](v2/docs/README.md).
- History coverage: determined by the authoritative trading calendar and per-dataset coverage records, not a fixed README end date
- Canonical sector source: Choice fixed catalog and Choice-derived facts; other sources are used only where a documented capability requires them

This project is an investment research aid, not an order-execution system or investment advice.

## Product Workflow

```text
Source audit and market universe
        |
        v
Market breadth -> market environment -> theme scores -> chain opportunities -> trade signals
        |
        v
Daily research brief -> user confirms a research event
        |
        v
Research basket -> T+5 / T+10 / T+20 settlement -> evidence and conclusion feedback
```

There are two entry paths into the same domain workflow:

```text
Forward path:  user creates a domain -> monitors themes -> promotes a theme into research
Reverse path:  sector anomaly -> candidate governance -> LLM-assisted domain configuration
```

## Feature Overview

The current product has **five user workspaces and one administration workspace**. The [detailed feature map and analyst review](v2/README.md#项目功能简介汇总) explain the calculation layers, research purpose, architecture, and consolidation candidates. This is a capability inventory, not a claim that the empty replacement domain/network is ready for live use.

| Workspace | Current Sections | Research Purpose |
| --- | --- | --- |
| Today | Overview, market state, domain observation | Read the daily brief, market context, and important changes |
| Domain Research | Monitor, theme detail, configuration | Study chains, themes, node opportunities, and object-level evidence |
| Research Tracking | Projects, settlement, comparisons, stocks, signal attribution | Record a hypothesis and basket, inspect stock facts, and track subsequent performance |
| Market Discovery | Anomaly radar, candidate collaboration | Discover Choice-sector moves and create domains through the shared contract |
| Backtest and Review | Run, results, attribution and constraints | Simulate explicit static-basket rules with benchmark, cost, and execution assumptions |
| System Management | Operations, quality/coverage, source and evidence governance, data assets | Run updates, repair inputs, and diagnose issues; not a daily checklist for ordinary users |

Quantitative scores and text interpretation are separate outputs. The new text chain freezes a successful news-object reading and exposes mechanisms, A/B relationship strength, evidence, limitations, and opposing impacts. It currently has **no configured numeric text score and does not adjust quantitative totals**. Shared market/macro explanations are not copied into every stock as direct facts.

The analyst review recommends discussing overlapping stock-score families, obsolete text shadow/gray tools, repeated detail panels, and scattered maintenance controls. It does **not** recommend deleting distinct responsibilities such as market context, chain analysis, recorded research settlement, or historical simulation. This documentation update does not remove any business capability.

## Navigation

```text
Today                今日工作台
Domain Research      领域研究
Research Tracking    研究跟踪
Market Discovery     市场发现
Backtest and Review  回测复盘
System Management    系统管理
```

Daily briefs are in Today; stock research is in Research Tracking. Historical replay is a management/validation capability rather than a separate top-level workspace. Both domain-creation paths remain on their respective pages.

## Architecture

```text
React + Vite frontend
        |
        v
FastAPI V2 backend (/api/v2)
        |
        +-- SQLite: source facts, snapshots, derived results, research and audit records
        +-- Choice: canonical sector catalog, members and sector facts
        +-- Other adapters: documented supplemental capabilities only
        +-- Standard objects: identity, incremental profiles, matching graph and explicit chain bindings
        +-- Text pipeline: event extraction, multi-channel/JEV screening and frozen object readings
        +-- LLM router: domain configuration, narratives and explainable interpretation
        +-- Obsidian: selective, controlled personal-knowledge output; internal iteration currently paused
```

The data boundary is explicit:

1. **Source facts**: market, stock, sector, financial, news, overseas, and calendar observations.
2. **Point-in-time snapshots**: market universe, theme scores, stages, chain opportunities, and signals.
3. **Derived workflow records**: research events, baskets, settlements, reports, backtests, and feedback.

## Quick Start

### V2 application

Install the Python dependencies from the repository root, then initialize the V2 database:

```powershell
cd C:\Users\hexi\Desktop\VScode\Serendipity
pip install -r requirements.txt
python -c "from v2.backend.app.db.connection import init_db; init_db()"
```

Start the backend in one terminal:

```powershell
cd C:\Users\hexi\Desktop\VScode\Serendipity\v2\backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8703
```

Start the frontend in another terminal:

```powershell
cd C:\Users\hexi\Desktop\VScode\Serendipity\v2\frontend
npm ci
npm run dev
```

The V2 UI is available at `http://127.0.0.1:5173`. Verify the backend with `http://127.0.0.1:8703/api/v2/health`.

## Configuration

1. Copy `.env.example` to `.env`.
2. Add only the data-source and LLM keys that are available.
3. Keep secrets out of source control.
4. Review [config/llm_routing.yaml](config/llm_routing.yaml) for model routing, concurrency, retry, cache, and audit behavior.

Choice is the current sector main source. Tushare, AkShare, Baostock, yfinance, FRED, and news adapters are not interchangeable substitutes; use them only for their declared and verified capabilities.

## New Domain Workflow

1. Open `Domain Research -> Configuration` for active creation, or `Market Discovery -> Anomaly Radar / Candidates` for reverse discovery.
2. Generate and validate domain YAML, chain JSON, object identity/research materials, and mapped stock materials through the shared contract.
3. Save after the configuration gate passes; the shared creation task prepares identities, profiles/indexes, strict stock identities, bindings, and incremental relations.
4. Verify the graph publication/readiness result before processing retained news or restoring daily closeout. Saving files alone does not publish a usable network.
5. Inspect themes, chain opportunities, stock facts, and separate text impacts in Domain Research and Research Tracking.
6. Record a research event from the monitoring or daily-brief workflow and track its basket and later settlement.

The anomaly path stays on the Anomaly Radar page. After candidate approval, it uses the same domain configuration contract without forcing the user to switch to the forward-path wizard.

## Data Quality Rules

- A missing observation is not automatically a system error: a confirmed empty market observation remains a valid observation.
- Individual stock exceptions are isolated in the exception store and do not lower whole-market coverage when they are confirmed non-retryable.
- Financial fields use documented field-level fallback rules; the original source and fallback method remain visible in evidence.
- Historical replay is strict about point-in-time visibility and does not use today's data to fill an earlier decision input.
- `partial` means a usable result exists with a declared limitation; `blocked` means the workflow cannot safely produce the requested result.

The detailed contracts are documented in [V2数据层.md](v2/docs/V2数据层.md), [升级方案.md](v2/docs/升级方案.md), and [升级进度.md](v2/docs/升级进度.md).

## Tests and Build

```powershell
cd C:\Users\hexi\Desktop\VScode\Serendipity\v2\backend
python -m pytest

cd ..\frontend
npm run build
```

For source-specific checks, see `v2/backend/scripts/` and `v2/scripts/`.

## Documentation

- [中文 README](README.zh-CN.md)
- [中文用户手册](docs/USER_MANUAL.zh-CN.md)
- [LLM 运维说明](docs/LLM_OPERATIONS.zh-CN.md)
- [V2 开发说明](v2/README.md)
- [产品报告](docs/product_report.md)
- [人工验收清单](docs/MANUAL_ACCEPTANCE_CHECKLIST.md)

## License

License status is not yet formalized in the repository. Do not assume an open-source license for redistribution until a `LICENSE` file is added.
