<div align="center">

# Serendipity OS

**An Auditable Personal A-Share Investment Research & Quantitative Operating System**

[简体中文](README.zh-CN.md) · [Developer Quick Reference](v2/README.md) · [Engineering Handbook](v2/docs/handbook/00-README.md)

[![Stack](https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript%20%2B%20Vite%20%2B%20Tailwind%20v4-0ea5e9)](#system-architecture--data-topology)
[![Backend](https://img.shields.io/badge/Backend-FastAPI%20%2B%20SQLite%20%2B%20DuckDB%2FPolars-10b981)](#system-architecture--data-topology)
[![Guardrails](https://img.shields.io/badge/Default%20LLM%20Calls-0%20(Human--in--the--Loop)-f59e0b)](#safety-boundaries--design-guardrails)

<br />

![Serendipity OS — Today Cockpit](v2/docs/assets/screenshots/01-cockpit.png)

</div>

> **Research Aid Only**: Serendipity OS is a personal equity research, evidence-tracking, and point-in-time quantitative workbench for China A-shares. It is **not** an automated order-execution engine and does **not** constitute investment advice.

---

## Why Serendipity OS?

Individual A-share thematic and fundamental research routinely breaks down in four places: fragmented narratives with no audit trail, look-ahead bias across inconsistent data vendors, runaway LLM costs that silently pollute numeric scores, and a hard wall between daily market monitoring and rigorous quantitative testing.

Serendipity OS unifies the entire research loop around four non-negotiable design principles:

1. **Strict Separation of Facts & Narrative** — Quantitative facts (market pulse, breadth, sector rotation, 5-dimension stock evaluation, PIT factors) are computed exclusively from local verified market records. LLM-generated news interpretations and chain propagation are stored separately with frozen evidence and **never** silently add/subtract points from quantitative totals.
2. **Point-in-Time Discipline & Honest Degradation** — Every record obeys three-time separation (`event_time`, `publish_time`, `visible_time`). Partial data gaps degrade explicitly (`partial` / `blocked`) rather than zero-filling missing values or fabricating denominators.
3. **One Global Industry-Chain Graph Connecting Everything** — Canonical standard objects, company revenue-purity weights, and typed directional business edges (`demand_pull`, `cost_input`, `substitute`, `company_exposure`) link daily thematic heatmaps, news propagation, stock due diligence, and proprietary graph-diffusion alpha factors.
4. **Human-in-the-Loop & Zero Surprise Spend** — Automatic background scheduling stays off by default (`llm_calls = 0`). Paid LLM actions require explicit user confirmation, Single-Agent research runs require human plan approval before launching offline Docker compute, and personal data stays local with one-click WAL cold backups.

---

## Product Tour — Five Cognitive Zones

Serendipity OS organizes a full institutional research stack into **5 primary cognitive zones**, augmented by a global `Ctrl+K` command palette, a 4-step End-of-Day Ritual Guide, a Recent Footprints bar, and an on-demand Tools & Ops menu.

| Zone | Views & Capabilities | Research Question Answered |
| --- | --- | --- |
| **1. Market Control** (`盘面总控`) | **Today Cockpit** (`?view=workspace`) & **Sector Discovery Radar** (`?view=discovery`) — Daily Command Strip, Market Sentiment Thermometer & HMM regime confirmation, 9 broad indices & 8 Lite-Barra styles, personal watchlist, 5-accordion deep dive, Eastmoney 1,094-sector Treemap & multi-horizon rotation | *What is the market regime today, and where is capital rotating?* |
| **2. Industry Graph** (`产业图谱`) | **Domain Battle Map**, **Global Object Encyclopedia**, & **Domain Config Editor** (`?view=domain`) — Layered QDC chain heatmaps (equal-weight & purity-weighted), 0-LLM domain snapshots, directional `rev=4` object traversal, visual tree editor & DeepSeek single-slot creation wizard | *Which industry-chain nodes are strengthening or bottlenecked, and who is genuinely exposed?* |
| **3. News Intelligence** (`新闻情报`) | **4-Bucket EOD Inbox**, **One-Stop Deep-Read Drawer**, & **Unmapped Entity Clues** (`?view=news`) — 0-LLM cleaning and bucketing (`direct` / `graph` / `macro` / `rest`), manual 1–5 article post-close navigation with strict intraday hard-block, multi-turn Q&A, and high-frequency unmapped entity feedback to the graph | *Which news actually matters to my domains and holdings, and how does it propagate?* |
| **4. Stock Verification** (`个股验证`) | **Stock Deep Dive** (`?view=stock`), **Research Hypothesis Ledger** (`?view=research`), & **Theme Quick-Check** (`?view=backtest`) — TradingView v5 K-line, 5D score radar, 4 QDC parquet intel panels, M2 purity/graph exposure, quick hypothesis creation with `T+5 / T+10 / T+20` settlement, and periodic-rebalance thematic basket checks | *Do fundamentals, capital flows, and historical evidence actually back this thesis?* |
| **5. Quant Studio** (`量化工作坊`) | **6-Tab Quantitative Workbench** (`?view=quant`) — 5-year PIT Parquet Lake, 5 proprietary Serendipity alpha factors + 414+ QDC native factors + GP/NLP/AI Copilot factor discovery, single-factor IC & CAR event studies, CVXPY / HRP / Black-Litterman / Python SDK / Purged ML & CUDA DL builders, dual-engine backtester, Lite-Barra / CPCV / PBO attribution, and manual EOD paper trading | *Does this idea survive strict point-in-time statistical validation and portfolio constraints?* |

### Visual Walkthrough

<table>
  <tr>
    <td width="50%">
      <strong>Industry Chain Battle Map &amp; Purity-Weighted Heatmap</strong><br />
      <img src="v2/docs/assets/screenshots/02-domain-graph.png" alt="Industry Chain Battle Map" />
      <br /><sub>Layered QDC real-time industry-chain heatmap, mainline theme rankings, and one-click handoff to Quant Studio or Single-Agent Lab.</sub>
    </td>
    <td width="50%">
      <strong>News Intelligence — 4-Bucket EOD Inbox</strong><br />
      <img src="v2/docs/assets/screenshots/03-news-intel.png" alt="News Intelligence Inbox" />
      <br /><sub>Zero-LLM cleaning &amp; bucketing across watchlist/domain hits, graph hits, and macro/policy items, with strict post-close time guards.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <strong>Stock Deep Dive — TradingView v5 K-Line &amp; 5D Radar</strong><br />
      <img src="v2/docs/assets/screenshots/04-stock-research.png" alt="Stock Deep Dive" />
      <br /><sub>Adjusted K-line with MA5/MA20/VWAP and ex-dividend markers, 5-dimension fact score radar, QDC parquet intel, and one-click Research Action Bus.</sub>
    </td>
    <td width="50%">
      <strong>Quant Studio — 5-Year PIT Lake &amp; Proprietary Alpha Factors</strong><br />
      <img src="v2/docs/assets/screenshots/05-quant-studio.png" alt="Quant Studio" />
      <br /><sub>Full A-share point-in-time panel (2022–2026) paired with 5 proprietary graph-diffusion, purity-flow, and earnings-credibility factors.</sub>
    </td>
  </tr>
</table>

<details>
<summary><strong>Interactive 3D / 2D Graph Workbench &amp; Independent Tools (Click to expand)</strong></summary>
<br />

![3D Force-Directed Knowledge Graph Workbench](v2/docs/assets/screenshots/06-visual-workbench.png)

Accessible from the top **Tools & Ops** menu without cluttering daily navigation:
- **Graph Workbench** (`?tool=visual-workbench`): 3D force-directed & 2D layered topology explorer (`rev=4`), filterable by edge role (`demand_pull`, `cost_input`, `substitute`, `company_exposure`) and polarity (`+1` / `-1`).
- **Single-Agent Research Lab** (`?tool=research-lab`): Controlled `.venv` bridge for free-form quantitative hypothesis testing with mandatory human `submit_plan` review before offline Docker execution.
- **System Admin & Cold Backup** (`?view=admin`): 5-step EOD update console, dual-DB read-only Data Browser, sanitized LLM slot health monitor, and one-click SHA-256 WAL personal asset backup.

</details>

---

## Daily Investment Research Ritual

Serendipity OS is built around a repeatable end-of-day loop rather than passive chart watching:

```mermaid
flowchart LR
    A["1. EOD Data Refresh<br/>0 LLM · 5-Step Sync"] --> B["2. Market Cockpit<br/>Regime · Breadth · Watchlist"]
    B --> C["3. Industry Graph & News<br/>Heatmap · 4-Bucket Inbox"]
    C --> D["4. Stock Verification<br/>Deep Dive · Hypothesis Ledger"]
    C --> E["5. Quant Studio / Lab<br/>PIT Factors · Backtest · Docker Lab"]
    D --> F["6. T+5/10/20 Settlement<br/>& Obsidian Markdown Card"]
    E --> F
    F -.->|Weekly Cold Backup| G["Personal Asset Backup<br/>SQLite WAL + SHA-256"]
```

1. **Refresh Facts (0 LLM)** — Trigger the manual 5-step EOD update in Tools & Ops to sync QDC market facts, domain snapshots, and 4-bucket cleaned news.
2. **Read the Market in 30 Seconds** — Check the Today Cockpit for market sentiment, breadth, 9 indices / 8 styles, and watchlist changes.
3. **Trace Catalysts & Chains** — Inspect layered chain heatmaps in Industry Graph and select 1–5 high-signal articles in News Intelligence for explicit post-close graph propagation.
4. **Verify & Record** — Drill into stocks via TradingView K-line + QDC intel + graph exposure, log a formal hypothesis (`T+5 / T+10 / T+20` auto-settlement), validate factors/portfolios in Quant Studio, or copy clean Obsidian Markdown cards to your personal vault.

---

## System Architecture & Data Topology

```mermaid
flowchart TB
    subgraph SRC["Read-Only Local Data Lake"]
        QDC["Local QDC Parquet Store<br/>(Strictly Read-Only)"]
    end

    subgraph STORAGE["Dual SQLite + PIT Columnar Lake"]
        MDB["qdc_market.sqlite<br/>9 Core Market Domains · amount_yuan<br/>(?mode=ro for all app reads)"]
        ADB["serendipity_app.sqlite<br/>Core Business, Graph rev=4,<br/>Research Ledger & Quant Metadata"]
        LAKE["quant_lake/ (DuckDB + Polars)<br/>5-Year PIT Panels · 8 Styles · ML Artifacts"]
    end

    subgraph API["FastAPI Backend (/api/v2)"]
        CORE["Market Pulse & Discovery · Domain & Object Graph<br/>News Intelligence · Stock Research & Quick-Check<br/>Quant Studio · Scheduler & WAL Cold Backup"]
    end

    subgraph ISOLATED["Controlled Sidecars"]
        LAB["Single-Agent Research Lab<br/>(.venv Bridge -> Offline Docker Container)"]
        LLM["Multi-Slot LLM Router<br/>(Explicit Confirm Gate · Sanitized Slot Health)"]
        OBS["Personal Obsidian Vault<br/>(Clipboard-Only Cards · Zero Backend Disk Writes)"]
    end

    UI["React + TypeScript + Vite + Tailwind v4<br/>Dual Theme (Dark / Light) · 5 Cognitive Zones · Ctrl+K"]

    QDC -->|Idempotent Sync| MDB
    QDC -->|Zero-Copy DuckDB/Polars| LAKE
    MDB -->|"?mode=ro"| CORE
    ADB <--> CORE
    LAKE <--> CORE
    CORE <--> UI
    CORE <-->|Human-Approved Plans Only| LAB
    CORE -.->|User-Confirmed Calls Only| LLM
    UI -.->|Pure Clipboard Markdown| OBS
```

---

## Quick Start

### Prerequisites

- **OS**: Windows 10 / 11 (primary supported environment)
- **Python**: Python 3.11+ (workspace default host interpreter: `C:\veighna_studio\python.exe`)
- **Node.js**: Node.js 20+ and `npm`
- **Optional**: Docker Desktop (only required for Single-Agent Lab offline compute containers)

### 1. Configure Environment

Copy [.env.example](.env.example) to `.env` in the repository root and configure your local database paths and optional LLM provider keys:

```powershell
Copy-Item .env.example .env
```

Key path variables in `.env`:
- `SERENDIPITY_MARKET_DB` — path to `qdc_market.sqlite` (read-only market store)
- `SERENDIPITY_APP_DB` — path to `serendipity_app.sqlite` (application store)
- `SERENDIPITY_QUANT_LAKE_ROOT` — path to `quant_lake/` PIT Parquet directory
- Model routing, timeouts, and slot policies are configured in [config/llm_routing.yaml](config/llm_routing.yaml).

### 2. Install Dependencies

```powershell
# Backend dependencies (repository root)
pip install -r requirements.txt

# Frontend dependencies
cd v2/frontend
npm ci
```

### 3. Launch Serendipity OS

Use the one-click PowerShell launcher (or double-click [start_serendipity.cmd](start_serendipity.cmd)):

```powershell
# Start both FastAPI backend (8703) and Vite frontend (5173)
.\start_v2.ps1

# Optional: pre-flight environment check without starting processes
.\start_v2.ps1 -CheckOnly
```

- **Web Terminal**: `http://127.0.0.1:5173`
- **Backend Health Check**: `http://127.0.0.1:8703/api/v2/health`

*(Optional)* For the isolated Single-Agent Research Lab backend (`127.0.0.1:8704`), see the `.venv` setup guide in [v2/README.md](v2/README.md) and launch with `.\start_research_lab.ps1`.

---

## Repository Layout

```text
Serendipity/
├── v2/
│   ├── backend/          # FastAPI service, QDC query facade, graph/news/research/quant engines, pytest suite
│   ├── frontend/         # React + TypeScript + Vite + Tailwind v4 SPA (5 zones + lazy heavy visualizations)
│   ├── db/               # Active core DDL (schema_app_core.sql) & legacy/sealed compat DDL
│   ├── docs/
│   │   ├── handbook/     # Authoritative 35-doc engineering handbook (static design + single dynamic ledger)
│   │   ├── assets/       # Product UI screenshots for documentation
│   │   └── audits/       # Archived immutable acceptance receipts
│   ├── scripts/          # Data sync, backfill, PIT lake, and quality audit scripts
│   └── README.md         # Developer & Operations Quick Reference
├── config/               # LLM routing & domain/graph configurations
├── scripts/              # Standalone personal vault helper scripts (obsidian_market/)
├── start_v2.ps1          # Primary local launcher (Backend 8703 + Frontend 5173)
├── start_serendipity.cmd # Windows double-click wrapper for start_v2.ps1
├── start_research_lab.ps1# Isolated .venv Single-Agent Research Lab launcher (8704)
└── AGENTS.md             # Workspace engineering rules & safety invariants
```

---

## Testing & Verification

```powershell
# Fast backend core regression suite
cd v2/backend
python -m pytest -m core

# Frontend TypeScript check & production bundle build
cd ..\frontend
npm run build
```

---

## Safety Boundaries & Design Guardrails

- **Secrets Hygiene**: `.env` is gitignored and never printed or exposed by telemetry endpoints; `slot_health` returns sanitized statuses only.
- **Read-Only Market Data**: Raw QDC datasets and `qdc_market.sqlite` are accessed strictly read-only (`?mode=ro`) by application services.
- **No Silent Background Runs**: Automatic scheduler execution is disabled by default; paid LLM endpoints enforce explicit confirmation gates (`confirm_paid_llm=true`).
- **Sealed Multi-Agent Isolation**: Legacy multi-agent modules remain intact on disk but unmounted unless `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=1` is explicitly enabled.

---

## Documentation Map

Detailed architecture, live implementation status, data contracts, and module specs are maintained under the strict static/dynamic **Engineering Handbook**:

| Document | Purpose |
| --- | --- |
| [v2/docs/handbook/00-README.md](v2/docs/handbook/00-README.md) | Handbook index, reading order, and 9 module specifications (`M1–M9`) |
| [v2/docs/handbook/01-project-overview.md](v2/docs/handbook/01-project-overview.md) | Project design philosophy, architecture overview, and module map |
| [v2/docs/handbook/02-data-layer-and-apis.md](v2/docs/handbook/02-data-layer-and-apis.md) | Dual-DB schema, 5-year PIT lake contract, and full `/api/v2` route inventory |
| [v2/docs/handbook/03-end-to-end-flows.md](v2/docs/handbook/03-end-to-end-flows.md) | Six cross-module business flows and data boundaries |
| [v2/docs/handbook/04-decisions-and-glossary.md](v2/docs/handbook/04-decisions-and-glossary.md) | Architecture Decision Records (`ADR-01` – `ADR-20`) and core glossary |
| [v2/docs/handbook/05-status-and-gaps.md](v2/docs/handbook/05-status-and-gaps.md) | **Single live status ledger** (module readiness, milestones, and known gaps) |
| [v2/docs/handbook/06-operations-and-guardrails.md](v2/docs/handbook/06-operations-and-guardrails.md) | Runtime topology, env vars, operational scripts, and human approval gates |
| [v2/README.md](v2/README.md) | Concise developer & operations quick reference |

---

## License

No open-source `LICENSE` file has been added to this repository yet. All rights are reserved by the repository author until an explicit license is published.
