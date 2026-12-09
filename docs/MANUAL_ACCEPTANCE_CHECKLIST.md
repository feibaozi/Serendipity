# Serendipity Manual Acceptance Checklist

> Updated `2026-09-21`

This checklist is for final human validation after the workflow consolidation work. It focuses on the highest-value user paths, visible copy quality, and cross-page state continuity.

## 1. Scope

Use this checklist when you want to confirm:
- merged navigation is clear and usable
- domain creation flows naturally into initialization
- candidate governance can move work from monitoring into research
- research can move naturally into stock review
- replay, brief, and backtest pages behave sensibly in both normal and empty states

## 2. Preconditions

Before starting, prepare at least one usable domain such as `solar_pv` or `minor_metals_all` with:
- a valid domain config
- generated graph artifacts
- some `theme_hot_score` history
- at least one candidate theme or formal research project

If possible, also prepare:
- one domain with incomplete initialization
- one project that already has project-chain data
- one day with historical replay coverage

## 3. Sidebar Navigation

### 3.1 Main order

Open the app shell and confirm the sidebar order is exactly:
1. `领域监控台`
2. `研究工作台`
3. `个股研报台`
4. `每日速报`
5. `策略回测`
6. `历史回溯`
7. `系统管理`

Expected result:
- no duplicate old pages in the main sidebar
- labels are readable Chinese
- no `????` or encoding pollution

### 3.2 Compatibility entries

Open these old routes directly if needed:
- `pages/02_🎨_题材发现池.py`
- `pages/04_🔗_产业链工作台.py`

Expected result:
- each page clearly states it is a compatibility entry
- each page redirects into the merged target page
- no dead end, no missing page exception

## 4. Domain Creation -> Initialization

### 4.1 Create or inspect a domain

Go to:
- `系统管理 -> 领域管理 -> 领域设计向导`

Actions:
- create a test domain or load an existing generated draft
- save the config

Expected result:
- save succeeds without YAML or JSON decode errors
- the page stays in the domain-management context
- the saved domain can be found under `已加载领域`

### 4.2 Loaded-domain readiness

Go to:
- `系统管理 -> 领域管理 -> 已加载领域`

Expected result:
- readiness banner is understandable
- initialization progress table is readable
- next-step guidance is actionable
- graph/theme/financial/stock-score bootstrap buttons are visible when relevant

### 4.3 Partially initialized domain

Use a domain with incomplete runtime data.

Expected result:
- warning copy explains what is missing
- no false `all good` success state
- next action matches the missing layer

## 5. Monitoring -> Candidate Governance

### 5.1 Monitoring home

Open:
- `领域监控台`

Expected result:
- official themes and candidate themes are clearly separated
- trend chart still appears for domains with history
- international signals, news, catalysts, and block trades render cleanly
- global chain map renders when artifacts exist

### 5.2 Candidate review actions

Under candidate themes, test:
- `批准并推送研究`
- `仅批准`
- `拒绝`
- `AI 预览`

Expected result:
- each action returns visible feedback
- approve-and-promote moves naturally toward research
- approve-only updates governance state without breaking navigation
- reject updates the state and no longer leaves ambiguous UI
- AI preview shows a reply plus LLM source metadata when available

### 5.3 Governance sync

Click:
- `同步候选治理`

Expected result:
- governance summary updates
- current governance focus is readable
- follow-up counts and pending candidate metrics refresh

## 6. Research Workbench

### 6.1 Entry and navigation levels

Open:
- `研究工作台`

Expected result:
- domain, subchain, and project context are understandable
- global/subchain/project levels behave consistently
- returning to upper levels does not corrupt selection state

### 6.2 Candidate overlays inside research

Expected result:
- candidate chain nodes and candidate stocks can be reviewed inline when relevant
- governance summary and follow-up tasks are visible
- approval actions do not break current filters or focus state

### 6.3 Project review area

If a project exists, inspect:
- current running basket review
- settled basket review
- recent replay section

Expected result:
- copy clearly distinguishes running PnL vs settled PnL
- no confusion with the 30-day theme heat trend chart

## 7. Stock Desk

Open:
- `个股研报台`

### 7.1 Batch mode

Expected result:
- source caption is readable
- `运行批量评分` / `重新计算批量评分` wording is clear
- batch spinner and empty hint are understandable
- no placeholder grade like `??`

### 7.2 Manual stock mode

Click:
- `手动输入个股代码`

Expected result:
- manual mode opens cleanly
- switching between manual mode and tracked-pool mode does not leave stale state behind

## 8. Daily Brief

Open:
- `每日速报`

Expected result:
- empty-state warning is readable when data is missing
- manual generation shows returned content
- LLM source / model / selection reason are visible after generation
- failure state shows a clean temporary-unavailable message

## 9. Historical Replay

Open:
- `历史回溯`

Expected result:
- date selector works
- replay mode clearly indicates the as-of date
- monitoring/research context shown there is consistent with historical data availability
- no accidental use of future data in visible labels or summaries

## 10. Strategy Backtest

Open:
- `策略回测`

Expected result:
- page opens without exception
- empty state and available state are both understandable
- terminology is consistent with the rest of the app

## 11. Copy and Encoding Sweep

While moving through the pages above, explicitly check for:
- `????`
- mojibake / broken Chinese text
- mismatched old page names after merge
- stale references to split workflows

If any appear, record:
- page name
- action path
- exact visible text
- whether the problem is only copy or also state/logic

## 12. Suggested Recording Format

For each issue found, capture:
- `Path:` page and action path
- `Expected:` what should happen
- `Actual:` what happened
- `Severity:` blocker / major / minor / polish
- `Screenshot:` optional but useful

## 13. Exit Criteria

This acceptance pass can be considered good enough when:
- all seven primary sidebar entries are usable
- compatibility pages redirect correctly
- domain creation and loaded-domain inspection both work
- a candidate theme can be reviewed and pushed into research
- research can reach stock review without broken state
- daily brief, replay, and backtest pages all have sane empty states
- no high-visibility encoding pollution remains
