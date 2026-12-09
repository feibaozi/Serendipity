# Serendipity User Manual

> Document status: legacy Streamlit usage guide; see [v2/README.md](../v2/README.md) for the V2 mainline | Updated `2026-09-21`

## 0. Read These First

- Project overview: [README.md](C:/Users/hexi/Desktop/VScode/Serendipity/README.md)
- LLM operations guide: [docs/LLM_OPERATIONS.md](C:/Users/hexi/Desktop/VScode/Serendipity/docs/LLM_OPERATIONS.md)
- Product report: [docs/product_report.md](C:/Users/hexi/Desktop/VScode/Serendipity/docs/product_report.md)
- Copy checklist: [docs/copy_style_checklist.md](C:/Users/hexi/Desktop/VScode/Serendipity/docs/copy_style_checklist.md)

## 1. What This Product Does

Serendipity is a workflow-oriented research tool for A-share theme investing. It is not just a dashboard and not just an LLM wrapper. It supports an end-to-end loop:
- define a domain
- monitor signals
- discover and govern candidates
- turn candidates into formal research projects
- inspect linked stocks
- validate ideas with replay and backtesting

## 2. End-to-End Workflow

```text
系统管理
  -> 领域监控台
  -> 研究工作台
  -> 个股研报台
  -> 策略回测 / 历史回溯
```

## 3. Starting the App

```bash
pip install -r requirements.txt
python -c "from db.connection import init_db; init_db()"
streamlit run app.py
```

Default URL: `http://localhost:8501`

## 4. System Management

### 4.1 What a Domain Means

A domain is the top-level research container. It usually represents a long-lived research line such as `solar_pv`, `ai_hardware`, or `minor_metals_all`.

A domain defines:
- what themes the monitor tracks
- how theme heat is scored
- which global chain map the workbench loads
- how bottleneck dimensions and stock scores are computed

### 4.2 Where to Create a New Domain

Use:
- `系统管理 -> 领域管理 -> 领域设计向导`

This is the unified entry point. Older, split creation flows should not be treated as the primary path anymore.

### 4.3 What to Do After Saving a Domain

Saving a domain creates the config and graph foundation, but it does not guarantee complete runtime data. Typical next actions are:
- generate graph artifacts
- backfill theme heat history
- backfill financial data
- backfill stock five-dimension scores
- backfill bottleneck runtime data when needed

If these are incomplete, you may see:
- empty trend charts
- missing stock-score coverage
- partial data in the workbench

### 4.4 Candidate Governance

The system separates discovered information from formal configuration:
- formal layer: YAML, official chain graph, formal research projects
- candidate layer: candidate themes, chain nodes, stocks, change reports

Candidates must be reviewed before they become formal knowledge. This reduces noisy LLM or discovery output from mutating official configs directly.

## 5. Main Pages

### 5.1 领域监控台 / Domain Monitor

Use it to:
- inspect the overall state of a domain
- review official theme heat trends
- read daily news, catalysts, international signals, and block trades
- inspect candidate themes and promote them to research

Important note:
- the trend chart is the 30-day theme heat history
- it is different from the post-promotion basket PnL review

### 5.2 研究工作台 / Research Workbench

Use it to:
- manage formal research projects
- inspect global chain, subchain, and project-chain views
- review running and settled basket PnL

The workbench operates in three levels:
- global chain
- subchain
- project chain

Relationship model:
- a domain contains themes
- a promoted theme becomes a research project
- a project can have its own chain slice

### 5.3 个股研报台 / Stock Desk

Use it to:
- inspect linked stocks under themes or projects
- view five-dimension scores
- rank or filter candidate names

Current stock score dimensions:
- `weight_purity`
- `weight_financial`
- `weight_capital`
- `weight_technical`
- `weight_risk`

### 5.4 每日速报 / Daily Brief

Use it to:
- read morning summaries by domain
- get a fast starting point for the day

This surface is already connected to batched LLM routing.

### 5.5 策略回测 / Strategy Backtest

Use it to:
- verify whether theme signals and research scores have explanatory power
- review parameter sensitivity and forward-bias risk

### 5.6 历史回溯 / Historical Replay

Use it to:
- move the system viewpoint to a past date
- replay the same workflow using only data visible at that time

## 6. Key Business Relationships

- Domain: the research parent container
- Theme: a topic inside the domain, official or candidate
- Industry chain: the structural representation of the domain
- Research project: the formal unit created from a promoted theme

A practical way to think about it:
- the domain defines the world
- the theme defines what is active
- the chain defines how the space is decomposed
- the project defines what you are actually working on

## 7. Core Logic and Scoring

### 7.1 Theme Heat

Theme heat is controlled by the domain's `theme_hot` weights. Common fields include:
- `weight_limit_up`
- `weight_capital`
- `weight_catalyst`
- `weight_continuity`

### 7.2 Stock Five-Dimension Score

The stock score uses:
- `weight_purity`
- `weight_financial`
- `weight_capital`
- `weight_technical`
- `weight_risk`

### 7.3 Bottleneck Score

Bottleneck scoring is domain-specific and uses the domain's own `bottleneck` dimensions and weights.

### 7.4 Theme Basket PnL Review

This is not the same as the theme heat trend chart.

It answers a more practical question:
- after a theme was promoted into research, how did its tracked basket perform afterward?

That is why the system can show:
- running PnL
- settled PnL

## 8. When Data Initialization Happens

### 8.1 After Domain Creation

Creating a domain gives you the configuration and graph basis, not full market and financial coverage.

### 8.2 Before Full Monitoring Use

If you want complete charts, financial coverage, and stock-score coverage, run the required bootstrap or backfill tasks first.

### 8.3 After Promotion to Research

Promotion does not suddenly generate all finance and price data from scratch. The more stable operating mode is:
- initialize the formal stock pool first
- let the downstream research workflow consume that prepared data

## 9. LLM Routing and Multi-Key Scheduling

The current system supports:
- multi-model routing
- multi-key slot concurrency
- per-slot rate limiting
- circuit breaking
- cache hits and invalidation
- run auditing

Entry point:
- `系统管理 -> LLM Routing`

You can inspect:
- whether a slot is enabled
- the model, max concurrency, RPM, and cooldown state of each slot
- recent success rate
- cache hits and cache-hit rate
- average latency
- failure reasons and selection reasons

For more detail, read:
- [docs/LLM_OPERATIONS.md](C:/Users/hexi/Desktop/VScode/Serendipity/docs/LLM_OPERATIONS.md)

## 10. Useful Scripts

```bash
python scripts/normalize_domain_configs.py
python scripts/backfill_theme_hot_score.py --domain solar_pv --days 30
python scripts/backfill_domain_financial.py --domain solar_pv
python scripts/backfill_stock_five_dim.py --domain solar_pv --days 30
python scripts/backfill_graph_artifacts.py --domains solar_pv
```

## 11. Common Questions

### 11.1 Why is there no trend chart?

Usually because `theme_hot_score` does not yet have historical rows for that domain.

### 11.2 Why is the global chain map too simple?

Usually because the chain JSON is too coarse and needs more subchains and mid-level nodes.

### 11.3 Why is a research project not showing up?

Check that:
- the candidate theme has been promoted
- the research project has been created
- the current domain and subchain filters are not hiding it
