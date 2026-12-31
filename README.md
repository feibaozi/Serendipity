<div align="center">

# Serendipity OS

**An Institutional-Grade, Glass-Box Personal Investment Research & Point-in-Time Quantitative Operating System for China A-Shares**

[**Live Website & Interactive Lab**](https://feibaozi.github.io/Serendipity/) · [简体中文](README.zh-CN.md) · [Developer Quick Reference](v2/README.md) · [37-Doc Engineering Handbook](v2/docs/handbook/00-README.md) · [Schema Dictionary](v2/docs/handbook/modules/10-data-layer-schema-dictionary.md) · [Glass-Box Formulas](v2/docs/handbook/modules/11-metrics-and-glassbox-handbook.md)

[![Website](https://img.shields.io/badge/Website-Live%20Interactive%20Lab-0d7a72)](https://feibaozi.github.io/Serendipity/)
[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)
[![Frontend](https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript%20%2B%20Vite%20%2B%20Tailwind%20v4-0ea5e9)](#system-architecture--5-layer-data-topology)
[![Backend](https://img.shields.io/badge/Backend-FastAPI%20(397%20APIs)%20%2B%20DuckDB%2FPolars-10b981)](#system-architecture--5-layer-data-topology)
[![Guardrails](https://img.shields.io/badge/Default%20Paid%20LLM-0%20Calls%20(Human--in--the--Loop)-f59e0b)](#safety-boundaries--governance-guardrails)
[![Tests](https://img.shields.io/badge/Offline%20Core%20Tests-344%20Passing-22c55e)](#testing--verification)

<br />

![Serendipity OS — Today Cockpit](v2/docs/assets/screenshots/01-cockpit-hero.png)

</div>

> **Research Aid Only**: Serendipity OS is a personal equity research, evidence-tracking, and strict point-in-time (PIT) quantitative workbench built for China A-shares. It is **not** an automated order-execution engine and does **not** constitute investment advice.

---

## Table of Contents

- [Why Serendipity OS?](#why-serendipity-os)
- [Product Panorama — Six Cognitive Zones & Three Independent Tools](#product-panorama--six-cognitive-zones--three-independent-tools)
- [Visual Walkthrough (Four Narrative Acts · 14 Screenshots)](#visual-walkthrough-four-narrative-acts--14-screenshots)
- [Daily End-of-Day Investment Research Ritual](#daily-end-of-day-investment-research-ritual)
- [Obsidian Personal Knowledge Companion](#obsidian-personal-knowledge-companion)
- [System Architecture & 5-Layer Data Topology](#system-architecture--5-layer-data-topology)
- [Engineering Quality & Scale Snapshot](#engineering-quality--scale-snapshot)
- [Quick Start & Data Onboarding](#quick-start--data-onboarding)
- [Testing & Verification](#testing--verification)
- [Safety Boundaries & Governance Guardrails](#safety-boundaries--governance-guardrails)
- [Documentation Map](#documentation-map)
- [License](#license)

---

## Why Serendipity OS?

Serious individual equity and quantitative research in China A-shares routinely breaks down in five places: fragmented narratives with no audit trail, look-ahead bias across inconsistent data vendors, opaque "black-box scores" that cannot be verified, runaway LLM costs that silently contaminate numeric rankings, and a hard wall between daily market monitoring, fundamental due diligence, and rigorous quantitative testing.

Serendipity OS unifies the complete research loop around **five non-negotiable architectural principles** (codified in `ADR-01` – `ADR-22`):

1. **Strict Separation of Facts & Narrative (`ADR-05`)** — Market pulse, breadth, sector rotation, 5-dimension stock evaluation, and PIT quantitative factors are computed exclusively from verified local market records. LLM-generated news propagation, QDC deep intel, and external reference signals are stored separately with frozen citations and **never** silently add or subtract points from quantitative scores.
2. **Three-Time PIT Discipline & Honest Degradation (`ADR-01`, `ADR-02`, `ADR-14`, `ADR-19`)** — Every record separates `trade_day / event_time`, `publish_time / ann_date`, and `ingested_at`. Partial data gaps degrade explicitly (`partial` / `NULL`) rather than zero-filling missing values or fabricating denominators. News with day-only or unknown timezones is hard-blocked in strict intraday mode and explicitly flagged in post-close research mode.
3. **Glass-Box Research Constitution (`ADR-22`)** — Every derived metric (Macro ERP, ETF PCF passive flow, chip supply, valuation bands, factor IC/IR, external macro indicators) ships with its transparent formula, live raw-value substitution, data lineage, and known limitation disclosures—no mysterious black-box buy/sell recommendations.
4. **One Global Industry-Chain Graph Connecting Everything (`ADR-08`)** — Canonical standard objects, company revenue-purity weights (`stock_weights`), and typed directional business edges (`demand_pull`, `cost_input`, `substitute`, `bottleneck`, `company_exposure`, `rev=4+`) link daily chain heatmaps, post-close news propagation, stock exposure analysis, and proprietary graph-diffusion alpha factors.
5. **Human-in-the-Loop & Zero Surprise Spend (`ADR-09`, `ADR-11`, `ADR-21`)** — Background auto-scheduling stays off by default (`llm_calls = 0`). All paid LLM endpoints enforce explicit user confirmation (`confirm_paid_llm=true`, HTTP `403` otherwise) backed by a local Windows DPAPI-encrypted multi-provider credential vault with 22-node visual primary/backup failover routing. Single-Agent research runs require human `submit_plan` approval before launching an offline Docker compute container.

---

## Product Panorama — Six Cognitive Zones & Three Independent Tools

Serendipity OS organizes a full institutional-style research stack into **6 primary cognitive zones** and **3 on-demand Tools & Ops surfaces**, enhanced by a `←/→` navigation history stack, global `Ctrl+K` command palette, 4-step End-of-Day Ritual Guide, `<KeepAlivePane>` two-level state preservation, `<BackgroundTaskTray />`, App-root + 9-zone `<ErrorBoundary />` white-screen isolation, and full Light/Dark dual-theme support.

| Zone | Views & Core Capabilities | Core Research Question Answered |
| --- | --- | --- |
| **01 · Market Control** (`?view=workspace`) | **Today Cockpit** (full-market Decision Brief with sentiment thermometer × causal HMM dual confirmation, breadth distribution, turnover, Macro Equity-Bond ERP Glass-Box anchor, 9 broad indices, watchlist & paper-trading pulse, 30-day Catalyst Calendar, A4 Tear Sheet) · **Market & Capital Depth** (unlimited sub-pane `<ProMarketChart />` across `1m–1M`, 1–60 day continuous intraday & 5-day view, 6 clickable macro readout cards overlaid directly onto daily K-lines, moving chip distribution, `Shift+drag` range ruler, persistent drawings) · **Capital Matrix & Sentiment Ladder** (6-channel capital flow, ETF PCF passive leaders, limit-up ladder, Eastmoney heat crowding) · **Sector Discovery Radar** (`?view=discovery`, Eastmoney 1,094-board Treemap, multi-horizon rotation, **JdK RRG 4-quadrant dynamics**, rotation speed vs crowding) | *What is the market regime today, where is capital rotating, and what catalysts are coming?* |
| **02 · Industry Graph** (`?view=domain`) | **Domain Battle Map** (interactive SVG Mindmap `ChainGraphView` ↔ layered QDC real-time equal/purity-weighted heatmaps, 0-LLM domain snapshots, node peer comps) · **Global Object Encyclopedia** (cross-domain canonical object search & panorama with `rev=4+` directional neighbors) · **Visual Domain Editor & Wizard** (tree editor for revenue-purity weights, config diff, controlled LLM drafting) | *Which industry-chain nodes are strengthening or bottlenecked, and which stocks hold genuine exposure?* |
| **03 · News Intelligence** (`?view=news`) | **4-Bucket EOD Inbox** (0-LLM cleaning & bucketing: `direct` watchlist/domain hits, `graph` indirect hits, `macro/policy`, and `rest`) · **One-Stop Deep-Read Drawer** (manual 1–50 article post-close navigation with strict intraday hard-block, DeepSeek two-track context budget with profile `context_window` & CJK token calibration, `rev=4` propagation paths/polarity/lag, multi-turn Q&A up to 32k chars) · **Unmapped Entity Clues** (0-LLM high-frequency entity feedback into the graph) · Collapsed lazy processing audit drawer | *Which news actually matters to my holdings and domains, and how does it propagate across the chain?* |
| **04 · Stock Verification** (`?view=stock`) | **4-Tab Verification Loop**: ① **Stock Deep Dive** (shared `<ProMarketChart />`, 3–5Y PE/PB/PS valuation bands, 8–12 quarter financials, anomaly divergence pills, Glass-Box chip supply / ETF PCF passive flow / convertible-bond `1m` T+0 resonance, 4 QDC Parquet intel panels, M2 purity/graph exposure, structured thesis & kill-criteria notes, A4 Tear Sheet); ② **Universal Multi-Symbol Compare** (unlimited A-share/index/ETF mixing, **overlay K-line & 2×2 / 3×3 synchronized dual-crosshair multi-grid K-lines**, 7 on-demand 0-LLM metric pools in 2-column grid, saved presets); ③ **Hypothesis Ledger** (0-LLM quick-create & `T+5/10/20` `hfq` settlement); ④ **Investment Validation** (`?view=backtest`, dual sub-modes: **Subjective Portfolio Scenario Check** with Watchlist/Hypothesis/Domain 3-source import, equal/market-cap/custom weights & SVG single-stock contribution chart + **Hypothesis Ledger `T+5/20/60` Realization Review**) | *Do fundamentals, capital flows, peer comps, and my recorded hypotheses hold up under objective evidence?* |
| **05 · Quant Studio** (`?view=quant`) | **6-Tab Institutional PIT Workbench**: ① **Factor Library & Registry** (10-year `2017–2026` PIT Parquet Lake `100` cols, **26 out-of-the-box PIT factors** — 8 styles + 6 proprietary Serendipity factors + 12 classic positive factors — stratified into 4 roles with 0-LLM frozen dossiers, DSL/Python subprocess AST & truncation look-ahead gate, GP symbolic search, local GPU NLP factory, Paper-to-Factor & Alpha-Evolve copilots); ② **Single-Factor Lab** (one-click full diagnostic & factor tournament, IC/IR, quantile curves, CAR event studies, **183-dim orthogonalization lens**); ③ **Strategy Builder** (Ranking vs `factor_gates` Risk Filter dual slots, PIT "New Nine Rules" hard filters, SW1 industry caps & two-stage industry→leader selection, **5-in-1 strictly causal timing overlays**, CVXPY / HRP / Black-Litterman / Purged ML & CUDA DL / Python SDK); ④ **Backtest Lab & 10-Year A-Share Regime Archive** (vectorized & realistic A-share T+1/limit-up/down event engines, `IS \| OOS` split, stock stop-loss / trailing stop / cash parking, **Adaptive Verdict v2** dual-track evaluation, 9 macro cycles + 3 stress windows + reverse strategy leaderboard); ⑤ **Overfit & Attribution** (Lite-Barra 8-style & Brinson-Fachler attribution, CPCV / PBO / empirical-variance DSR, **Multi-Pod strictly causal monthly rolling rebalance** with dynamic weight area chart & heterogeneous equity + ETF + futures-hedge pods); ⑥ **Manual EOD Paper Trading** (mixed equity + ETF paper portfolios, implementation shortfall curves, TWAP/VWAP execution split guidance & stop-loss alert lines — zero auto-order) | *Does this alpha idea or multi-pod portfolio survive 10 years of strict PIT testing, regime stress, and execution friction?* |
| **06 · External Reference** (`?view=global_ref`) | **6 Glass-Box Reference Categories** (Commodities, Shipping/Energy/Agri, US 13F, HK CCASS, Tariffs/Sanctions, Macro Rates) — 0-LLM long-horizon SVG trends, deterministic rule commentary, transparent sector mappings, local news corroboration, and **manual user-attached External Signal Bubbles** on any Domain/Node/Stock/Hypothesis (zero blind auto-binding) | *What physical, cross-border, or macro signals are shifting outside A-shares, and how do I attach them explicitly?* |

**Independent Professional Tools** (via top **Tools & Ops** menu, zero clutter in daily navigation):
- **Graph Workbench** (`?tool=visual-workbench`): Read-only 3D force-directed, 2D layered topology, and focused subgraph explorer with `rev=4+` role/polarity coloring and real-time pipeline observation.
- **Single-Agent Research Lab** (`?tool=research-lab`): Controlled `.venv` bridge for free-form quantitative investigation with mandatory human `submit_plan` approval before launching an offline Docker container.
- **System Admin & Cold Backup** (`?view=admin`): 3 clean ops tabs — Operations & 5-Step EOD Console (`qdc_market` 9-domain + `quant_lake` watermarks + one-click SQLite WAL SHA-256 personal backup), **DPAPI Encrypted LLM Vault & 22-Node Visual Routing Graph**, and Read-Only Dual-DB Data Browser (`qdc_market` ↔ `serendipity_app`).

---

## Visual Walkthrough (Four Narrative Acts · 14 Screenshots)

All screenshots below are real Light-theme captures (`1440×900`) rendered from local verified market data with **`0` paid LLM calls**.

### Act I · Professional Charting Freedom & Market Structure

<table>
  <tr>
    <td width="50%">
      <strong>Market &amp; Capital Depth — Multi-Pane K-Line &amp; Macro Readout Overlay</strong><br />
      <img src="v2/docs/assets/screenshots/02-pro-kline-terminal.png" alt="Market Terminal Multi-Pane K-Line" />
      <br /><sub>Unlimited K-line sub-panes (Volume, MACD, Mainflow) plus one-click overlay of any of the 6 right-rail macro readout cards directly onto the daily chart, paired with 6-channel capital flow and ETF PCF passive leaders.</sub>
    </td>
    <td width="50%">
      <strong>Multi-Symbol Compare — Synchronized 2×2 / 3×3 Grid K-Lines</strong><br />
      <img src="v2/docs/assets/screenshots/03-multi-kline-grid.png" alt="Synchronized Multi-Grid K-Line Compare" />
      <br /><sub>Mix unlimited A-shares, indices, and ETFs across overlay K-lines, synchronized dual-crosshair 2×2 / 3×3 multi-grid K-lines, or normalized lines, with 7 on-demand 0-LLM metric pools below.</sub>
    </td>
  </tr>
</table>

> [!NOTE]
> **Act I Deep Dive — Eastmoney 1,094-Board Dynamic RRG Rotation**
>
> ![Eastmoney Sector Dynamic RRG Rotation](v2/docs/assets/screenshots/04-sector-rrg-rotation.png)
>
> <sub>JdK-style 4-quadrant Relative Rotation Graph (Improving → Leading → Weakening → Lagging), multi-day calendar heat matrix, and full-universe Spearman rotation speed vs crowding curves (`0` LLM, strictly ADR-02 honest denominators).</sub>

### Act II · Industry-Chain Graph × Post-Close News Propagation

<table>
  <tr>
    <td width="50%">
      <strong>Industry Graph — Interactive SVG Mindmap &amp; Purity Heatmap</strong><br />
      <img src="v2/docs/assets/screenshots/05-domain-mindmap-heatmap.png" alt="Industry Chain SVG Mindmap" />
      <br /><sub>Compact L0–L2 SVG Mindmap overlaid with live QDC 1D/5D/20D equal-weight and revenue-purity-weighted heatmaps, one-click handoff to Quant Studio, Investment Validation, or Obsidian cards.</sub>
    </td>
    <td width="50%">
      <strong>News Intelligence — 4-Bucket EOD Inbox &amp; Propagation Drawer</strong><br />
      <img src="v2/docs/assets/screenshots/06-news-inbox-propagation.png" alt="News Intelligence 4-Bucket Inbox" />
      <br /><sub>0-LLM cleaning and 4-bucket triage with strict intraday hard-block; frozen post-close light-navigation displays directional <code>rev=4</code> mechanism groups, conditions, and exact source citations without touching numeric scores.</sub>
    </td>
  </tr>
</table>

> [!TIP]
> **Dual-Graph Architecture & 4-Bucket News Triage**
>
> ![Dual-Graph Architecture & 4-Bucket News Triage](v2/docs/assets/diagrams/dual-graph-architecture-en.svg)
>
> ![3D Force-Directed Knowledge Graph Workbench](v2/docs/assets/screenshots/07-graph-workbench-3d.png)
>
> <sub>Read-only global standard-object graph (210 objects, 416 typed directional business edges) colored by propagation role &amp; polarity (`demand_pull/+1`, `cost_input/-1`, `substitute/-1`, `bottleneck/+1`, `company_exposure`).</sub>

### Act III · Stock Glass-Box Due Diligence × Subjective Investment Validation

> [!IMPORTANT]
> **Subjective Verification vs. Quant Studio**: Zone 04 focuses on transparent fundamental due diligence, peer comparison, and validating *your own recorded stock ideas & custom weights* — intentionally separated from full-market systematic factor research in Zone 05.

<table>
  <tr>
    <td width="50%">
      <strong>Investment Validation — Scenario Backtest &amp; Stock Contribution SVG</strong><br />
      <img src="v2/docs/assets/screenshots/09-investment-validation.png" alt="Subjective Investment Validation" />
      <br /><sub>One-click import from Watchlist, Hypothesis Ledger, or Industry Themes; equal / market-cap / custom weights; SVG equity vs drawdown curve and single-stock contribution breakdown alongside <code>T+5/20/60</code> hypothesis realization review.</sub>
    </td>
    <td width="50%">
      <strong>Stock Deep Dive — 5Y Valuation Bands, Financials &amp; Chip/ETF Glass-Box</strong><br />
      <img src="v2/docs/assets/screenshots/08-stock-glassbox-intel.png" alt="Stock Glass-Box Due Diligence" />
      <br /><sub>5-year PE/PB/PS percentile channels, 12-quarter revenue/profit trends, PIT chip supply &amp; institutional signals, structured thesis &amp; kill-criteria notes, and zero-LLM QDC Parquet intelligence.</sub>
    </td>
  </tr>
</table>

### Act IV · 10-Year PIT Quant Studio × External Reference × Engineering Governance

<table>
  <tr>
    <td width="50%">
      <strong>Quant Studio — 10Y Backtest Lab, IS | OOS Split &amp; Adaptive Verdict v2</strong><br />
      <img src="v2/docs/assets/screenshots/11-quant-backtest-regimes.png" alt="Quant Studio Backtest Lab" />
      <br /><sub>Vectorized &amp; realistic A-share T+1/limit-up/down event engines over a 10-year PIT Parquet lake (<code>2017–2026</code>), with <code>IS | OOS</code> split line, DSR trial ledger, Brinson attribution, and 10-year A-share Regime Archive.</sub>
    </td>
    <td width="50%">
      <strong>Quant Studio — CPCV / PBO &amp; Lite-Barra / Brinson Attribution</strong><br />
      <img src="v2/docs/assets/screenshots/12-quant-multipod-attribution.png" alt="Overfit and Attribution Lab" />
      <br /><sub>Combinatorial Purged Cross-Validation (CPCV), Probability of Backtest Overfitting (PBO), Lite-Barra 8-style + idiosyncratic alpha decomposition, and Shenwan Level-1 Brinson-Fachler attribution.</sub>
    </td>
  </tr>
</table>

> [!IMPORTANT]
> **Single-Agent Research Lab — Approval-Compute Isolation & Air-Gapped Docker Harness**
>
> ![Single-Agent Research Lab](v2/docs/assets/screenshots/14-single-agent-lab.png)
>
> ![Single-Agent Harness Architecture](v2/docs/assets/diagrams/single-agent-harness-en.svg)

> [!IMPORTANT]
> **Act IV Deep Dive — 26 PIT Factor Library & 06 External Reference Glass-Box**
>
> Factor stratification (Ranking vs. Risk-Gate) and cross-border commodity/macro glass-box indicators (`ADR-22`, zero black-box auto-binding).

<table>
  <tr>
    <td width="50%">
      <strong>26 Built-In PIT Factors &amp; 4-Role Stratification</strong><br />
      <img src="v2/docs/assets/screenshots/10-quant-factor-tournament.png" alt="26 PIT Factor Library" />
      <br /><sub>8 styles + 6 proprietary Serendipity factors + 12 classic factors with 0-LLM frozen dossiers, Ranking vs Risk-Gate roles, GP symbolic search, GPU NLP, and Paper-to-Factor copilot.</sub>
    </td>
    <td width="50%">
      <strong>06 External Reference — Glass-Box Commodity &amp; Macro Lens</strong><br />
      <img src="v2/docs/assets/screenshots/13a-global-ref-glassbox.png" alt="External Reference Glass-Box" />
      <br /><sub>Transparent formula, raw-value substitution, deterministic rule readout, sector mapping, and local news corroboration (<code>ADR-22</code>, zero blind auto-attachment).</sub>
    </td>
  </tr>
</table>

> [!WARNING]
> **Platform Security & Governance — DPAPI Encrypted LLM Vault & 22-Node Visual Failover Routing**
>
> ![DPAPI LLM Credential Vault and 22-Node Visual Routing Graph](v2/docs/assets/screenshots/13b-admin-llm-routing.png)
>
> <sub>System Admin: 3 clean core ops tabs and 4-Tab visual 22-node primary/backup LLM routing graph with automatic `402/429` failover, explicit `HTTP 403` paid-call confirmation gates, and zero plaintext key exposure.</sub>

---

## Daily End-of-Day Investment Research Ritual

Serendipity OS is designed around a repeatable, low-friction post-close workflow rather than passive chart watching:

![Daily End-of-Day Investment Research Ritual](v2/docs/assets/diagrams/daily-ritual-en.svg)

---

## Obsidian Personal Knowledge Companion

Serendipity OS treats your personal [Obsidian](https://obsidian.md/) vault as the **long-term source of truth for human synthesis**, while keeping the research terminal strictly decoupled as a **unidirectional, read-safe upstream contributor (`ADR-10`)**:

- **One-Click Structured Markdown Cards Across All 6 Research Surfaces (`Zero Disk Writes`)**:
  - Built directly into the frontend (`v2/frontend/src/utils/obsidianCard.ts` & `quantObsidianCard.ts`) as **pure clipboard export**—never writing behind your back to your personal vault.
  - Supports exporting clean YAML-frontmatter Markdown cards from:
    1. **Today Cockpit** — full EOD daily brief (market regime, breadth, turnover, Macro ERP, watchlist & key catalysts);
    2. **Industry Graph** — domain chain heatmaps, leading sub-chains & company purity exposures;
    3. **News Intelligence** — frozen post-close propagation mechanisms, conditions & exact source citations;
    4. **Stock Verification** — 5-dimension evaluation, glass-box metrics, your structured thesis/kill-criteria notes, and manually attached External Signal Bubbles;
    5. **Hypothesis Ledger & Investment Validation** — recorded thesis baskets & `T+5/20/60` realization summaries;
    6. **Quant Studio** — factor dossiers, backtest rigor KPIs, attribution snapshots & monthly paper-trading reviews.
- **Optional Local Dynamic Chart Sidecar (`scripts/obsidian_market/`)**:
  - Includes a standalone, manually started local ECharts service (`scripts/obsidian_market/live_chart.py`, strictly read-only against `qdc_market.sqlite`) so Obsidian notes can embed live, interactive `1Y / 5Y / All` market and asset charts on demand without bloating Markdown folders with static snapshots.
- **Strict Personal Vault Guardrails**:
  - Legacy backend vault patchers were permanently retired; the web backend never touches any personal Obsidian directory.
  - Standalone helper scripts enforce explicit opt-in paths, keep private folders strictly off-limits, and require human review before updating curated core notes.

---

## System Architecture & 5-Layer Data Topology

![System Architecture & 5-Layer Local Data Topology](v2/docs/assets/diagrams/architecture-topology-en.svg)

---

## Engineering Quality & Scale Snapshot

| Dimension | Verified Baseline |
| --- | --- |
| **Backend API Surface** | **`397`** active `/api/v2` routes across 25 modules (`quant=102`, `scheduler=33`, `workspace=30`, `research=27`, `object-graph=26`, `domains=24`, `backtests=24`, `market-discovery=19`, `news-policy=19`, `stocks=18`, `text-research=13`, `single-agent=10`, etc.); sealed legacy multi-agent routes **`0`** loaded by default |
| **Database Architecture** | **`89`** active core tables (`v2/db/schema_app_core.sql`), `21` market fact tables (`qdc_market.sqlite`), `6` cockpit tables (`market_cockpit.sqlite`), `10-year` (`2017–2026`) PIT Parquet lake (`100` cols), zero destructive DDL |
| **Frontend Bundle & Typing** | Main bundle **`406.22 kB < 500 KB`** (lazy-split `QuantStudioView`, `pro-chart-kit`, `vendor-echarts`, `vendor-lightweight-charts`, `vendor-three`), **`0 ': any'`** in TypeScript, **`0 <canvas>`** across Quant / Graph / Brief / Investment Validation (100% ECharts SVG + `ResizeObserver`), full Light/Dark theme & `prefers-reduced-motion` |
| **Reliability & Resilience** | **`344/344`** fast offline core unit/contract tests (`pytest -m core`, `0` LLM calls, `0` external network); App-root + 9-zone `<ErrorBoundary />` white-screen immunity; `useLatestAsync` race-condition guards |
| **Documentation Rigor** | **`37`** structured Markdown handbooks with strict static/dynamic separation and automated link check (`broken = 0`), plus complete [Schema Dictionary](v2/docs/handbook/modules/10-data-layer-schema-dictionary.md) and [Glass-Box Formula Manual](v2/docs/handbook/modules/11-metrics-and-glassbox-handbook.md) |

---

## Quick Start & Data Onboarding

### Prerequisites

- **OS**: Windows 10 / 11 (primary tested environment; DPAPI credential encryption uses native Windows `CryptProtectData`, while core Python/Node code runs cross-platform)
- **Python**: Python `3.11+`
- **Node.js**: Node.js `20+` and `npm`
- **Optional**: Docker Desktop (only required if launching Single-Agent Research Lab offline compute containers) & NVIDIA CUDA GPU (only for optional Quant Studio DL / local NLP factor factories)

### Mode A · Zero-Data Quick Try & Offline Regression (Works Immediately After `git clone`)

Because raw commercial A-share historical datasets (`QDCData`, SQLite market databases, and 10-year PIT Parquet panels) are multi-gigabyte local files that cannot be redistributed in Git, you can immediately verify the full codebase and boot the UI shell without any market database:

```powershell
# 1. Clone and create your local .env from the sanitized template
git clone https://github.com/feibaozi/Serendipity.git
cd Serendipity
Copy-Item .env.example .env

# 2. Install backend & frontend dependencies
pip install -r requirements.txt
cd v2/frontend
npm ci
cd ../..

# 3. Run the 344 offline core regression tests (0 external DB, 0 LLM calls)
cd v2/backend
python -m pytest -m core
cd ../..

# 4. Build or start the frontend & backend locally
.\start_v2.ps1
```

- **Web Terminal**: `http://127.0.0.1:5173`
- **Backend Health Check**: `http://127.0.0.1:8703/api/v2/health`

### Mode B · Connecting Your Local Market Database & PIT Lake

To unlock live charts, 1,094-sector rotation, glass-box stock intelligence, and 10-year Quant Studio backtesting, configure the four storage paths in `.env`:

| Env Variable | Purpose | Contract Reference |
| --- | --- | --- |
| `SERENDIPITY_MARKET_DB` | Path to `qdc_market.sqlite` (accessed strictly read-only `?mode=ro` by app services) | [Schema Dictionary §2](v2/docs/handbook/modules/10-data-layer-schema-dictionary.md) |
| `SERENDIPITY_APP_DB` | Path to `serendipity_app.sqlite` (auto-initialized from `v2/db/schema_app_core.sql`) | [Schema Dictionary §4](v2/docs/handbook/modules/10-data-layer-schema-dictionary.md) |
| `SERENDIPITY_COCKPIT_DB` | Path to `market_cockpit.sqlite` (6 derived macro/capital tables) | [Schema Dictionary §3](v2/docs/handbook/modules/10-data-layer-schema-dictionary.md) |
| `SERENDIPITY_QDC_ROOT` | Path to local read-only Parquet market volumes (optional for deep Parquet panels) | [Schema Dictionary §6](v2/docs/handbook/modules/10-data-layer-schema-dictionary.md) |
| `SERENDIPITY_QUANT_LAKE_ROOT` | Path to derived `quant_lake/` PIT Parquet directory | [Schema Dictionary §5](v2/docs/handbook/modules/10-data-layer-schema-dictionary.md) |

- **LLM Credentials (Optional)**: Instead of placing plaintext keys in `.env`, configure providers directly inside **System Admin → Task Routing & Slot Health** (`?view=admin&admin_page=routes`). Keys are encrypted locally via Windows DPAPI under `.secrets/` (gitignored and excluded from backups).

---

## Testing & Verification

```powershell
# Backend fast offline core regression suite (344 tests, 0 LLM calls)
cd v2/backend
python -m pytest -m core

# Frontend strict TypeScript check & production bundle build
cd ../frontend
npx tsc -b
npm run build
```

---

## Safety Boundaries & Governance Guardrails

- **Zero Secrets in Git or Telemetry**: `.env` and `.secrets/` are gitignored; `GET /api/v2/text-research/slot-health` and DPAPI profile APIs never return plaintext keys, prefixes, or ciphertexts.
- **Strictly Read-Only Market Stores**: Raw Parquet lakes and `qdc_market.sqlite` are opened read-only (`?mode=ro`, `PRAGMA query_only=ON`) across all application query paths.
- **No Silent Background Execution or Spend**: `scheduler_runtime_v2.enabled=False` by default; every paid LLM endpoint requires explicit `confirm_paid_llm=true` (HTTP `403` otherwise); cross-module action bars only **prefill** prompts and never auto-submit.
- **Approval-Compute Separation**: Single-Agent Lab dev containers never mount real input data; offline Docker compute runs only after explicit human `submit_plan` approval (`approved=true & start=true`).
- **Sealed Multi-Agent Isolation (`ADR-15`)**: Legacy multi-agent modules remain unimported and unmounted unless `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=1` is explicitly set.
- **Pure Clipboard Obsidian Integration (`ADR-10`)**: Frontend Obsidian Markdown export is strictly clipboard-only with zero backend disk writes to personal vaults.

---

## Documentation Map

| Document | Scope |
| --- | --- |
| [v2/docs/handbook/00-README.md](v2/docs/handbook/00-README.md) | Authoritative index of all 37 engineering handbooks & reading order |
| [v2/docs/handbook/01-project-overview.md](v2/docs/handbook/01-project-overview.md) | Project philosophy, 6-zone product architecture & module map |
| [v2/docs/handbook/02-data-layer-and-apis.md](v2/docs/handbook/02-data-layer-and-apis.md) | Dual-DB + 10Y PIT lake contracts & full `397` `/api/v2` route catalog |
| [v2/docs/handbook/03-end-to-end-flows.md](v2/docs/handbook/03-end-to-end-flows.md) | Cross-module research workflows and strict interaction boundaries |
| [v2/docs/handbook/04-decisions-and-glossary.md](v2/docs/handbook/04-decisions-and-glossary.md) | Architecture Decision Records (`ADR-01` – `ADR-22`) & domain glossary |
| [v2/docs/handbook/05-status-and-gaps.md](v2/docs/handbook/05-status-and-gaps.md) | **Single dynamic status ledger** (live verification status, metrics & gaps) |
| [v2/docs/handbook/06-operations-and-guardrails.md](v2/docs/handbook/06-operations-and-guardrails.md) | Runtime topology, env vars, operational scripts & safety red lines |
| [v2/docs/handbook/modules/10-data-layer-schema-dictionary.md](v2/docs/handbook/modules/10-data-layer-schema-dictionary.md) | Complete table & column dictionary across all SQLite & Parquet stores |
| [v2/docs/handbook/modules/11-metrics-and-glassbox-handbook.md](v2/docs/handbook/modules/11-metrics-and-glassbox-handbook.md) | Mathematical formulas, worked examples & anti-misreading notes for every metric |
| [v2/README.md](v2/README.md) | Concise developer & operations quick reference |

---

## License

This project is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)** — see the [LICENSE](LICENSE) file for full details.

You are free to study, run, and modify Serendipity OS for personal or research use; if you distribute modified versions or offer a modified version as a network service (SaaS), you must disclose the complete corresponding source code under AGPL-3.0.
