# Workflow Consolidation And Candidate Governance Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Rebuild Serendipity around a continuous research workflow by merging overlapping pages, introducing official/candidate governance for themes and chain knowledge, and adding a scalable LLM update pipeline with multi-key concurrency and approval-driven configuration updates.

**Architecture:** The upgrade keeps current scoring engines and runtime tables, then adds a thin governance/data-orchestration layer on top. Daily discovery writes into candidate queues instead of mutating domain configs directly; users approve diffs through management/workbench surfaces, and approved items are merged into formal domain knowledge. Frontend navigation is simplified into a monitoring surface, a research workbench, a stock desk, and a management console.

**Tech Stack:** Streamlit, SQLite, Pandas, Plotly/Pyecharts, APScheduler, existing OpenAI-compatible LLM gateway, existing domain/graph/research modules.

---

## 0. Product Target

After this upgrade, the product should behave like this:

1. User creates a domain.
2. System generates:
   - global chain graph
   - official starter themes
   - candidate themes
   - starter stock pool for official themes
3. Monitoring surface shows:
   - today’s domain state
   - official hot themes
   - candidate new themes / new chain suggestions
4. User promotes a theme into research.
5. Research workbench opens:
   - global chain / subchain / project chain
   - replay / bottleneck / linked stocks
6. Daily jobs continue to:
   - score official themes
   - refresh bottlenecks
   - discover new candidate themes/nodes/stocks
   - produce approval reports instead of silently changing formal configs

---

## 1. New Information Architecture

### 1.1 Final primary navigation

- `领域监控台`
  - merge current dashboard + theme pool
- `研究工作台`
  - merge current 我的研究 + 产业链工作台
- `个股研报台`
  - remain independent, deep-linked from workbench
- `系统管理`
  - retain domain creation, validation, initialization, approval, scheduler/LLM settings

### 1.2 Migration mapping

- Current `01_📊_题材仪表盘.py` + `02_🎨_题材发现池.py`
  - merge into one monitoring page
- Current `03_🔬_我的研究.py` + `04_🔗_产业链工作台.py`
  - merge into one workbench page
- Current `05_🎯_个股研报台.py`
  - keep, but add entry points from research workbench
- Current `07_⚙️_系统管理.py`
  - expand with candidate review + formal merge actions

### 1.3 UX principles

- User should not need to understand internal tables.
- Monitoring page answers: “What is active now, and what is newly worth reviewing?”
- Research workbench answers: “Given a chosen theme, what chain context and stock set should I work on?”
- Management page answers: “What did the machine discover, and what should become formal knowledge?”

---

## 2. Core Data Model Upgrade

### 2.1 Keep existing tables

Reuse current runtime tables:

- `theme_hot_score`
- `stock_five_dim_score`
- `bottleneck_ranking`
- `user_watchlist`
- research-related tables already used by `core.research_hub`

### 2.2 Add governance tables

Add new SQLite tables:

- `theme_registry`
  - `domain_id`
  - `theme_name`
  - `status` (`official`, `candidate`, `rejected`, `archived`)
  - `source` (`bootstrap`, `daily_scan`, `manual`, `llm_discovery`)
  - `first_seen_date`
  - `last_seen_date`
  - `approval_note`
  - `linked_subchain_id`
  - `confidence`

- `chain_candidate_node`
  - `domain_id`
  - `candidate_id`
  - `target_scope` (`global`, `subchain`, `project`)
  - `target_subchain_id`
  - `node_name`
  - `parent_hint`
  - `reason`
  - `status`
  - `source_payload`
  - `created_at`

- `stock_candidate_pool`
  - `domain_id`
  - `theme_name`
  - `stock_code`
  - `stock_name`
  - `chain_node_id`
  - `status`
  - `reason`
  - `confidence`
  - `created_at`

- `domain_change_report`
  - `domain_id`
  - `report_date`
  - `report_type` (`theme`, `chain`, `stock`, `mixed`)
  - `summary_json`
  - `status` (`pending`, `reviewed`, `applied`)

- `llm_task_run`
  - `task_type`
  - `domain_id`
  - `payload_hash`
  - `model`
  - `key_slot`
  - `status`
  - `latency_ms`
  - `error_text`
  - `created_at`

### 2.3 Config layering

Formal domain YAML and formal graph artifacts remain the authoritative “official layer”.

Candidate data stays out of YAML until approval.

That means:

- YAML/chain JSON = official knowledge
- SQLite candidate tables = discovered but not yet approved knowledge

This is the key anti-noise boundary.

---

## 3. Initialization Flow Redesign

### 3.1 New bootstrap stages

When a domain is created:

1. Validate raw domain config and chain contract.
2. Generate global graph artifacts.
3. Generate official starter themes.
4. Generate candidate theme backlog.
5. Generate official starter stock pool.
6. Backfill:
   - theme hot history for official themes
   - bottleneck history for formal chains
   - stock five-dim history for official stock pool only
7. Persist bootstrap summary for user review.

### 3.2 Bootstrap output split

Bootstrap should explicitly return:

- `official_themes`
- `candidate_themes`
- `official_subchains`
- `candidate_nodes`
- `official_stock_pool`
- `candidate_stocks`

### 3.3 Files to touch

- `core/domain/domain_wizard.py`
- `core/domain/domain_validator.py`
- `core/graph/project_chain_generator.py`
- new bootstrap helpers under `core/domain/` or `core/bootstrap/`
- `pages/07_⚙️_系统管理.py`
- `scripts/backfill_theme_hot_score.py`
- `scripts/backfill_stock_five_dim.py`

---

## 4. Daily Update Flow Redesign

### 4.1 Current problem

Daily jobs currently write hot scores and bottlenecks, but discovery and formal knowledge maintenance are not separated. New insights risk being invisible or manually lost.

### 4.2 New daily pipeline

At the daily fixed time:

1. Sync market + financial data
2. Score official themes
3. Score bottlenecks
4. Score official stock pool
5. Run discovery workers:
   - candidate theme discovery
   - candidate chain node discovery
   - candidate stock discovery
6. Write candidate tables
7. Generate domain change report
8. Surface pending approvals in UI

### 4.3 Approval semantics

Each discovered item supports:

- approve into official layer
- merge into existing item
- reject
- defer

Approving a candidate should:

- mutate formal YAML/chain JSON only through controlled writer functions
- regenerate related graph artifacts
- optionally trigger focused backfill for newly added official objects

### 4.4 Files to touch

- `core/scheduler/jobs.py`
- new `core/domain/change_report.py`
- new `core/domain/candidate_registry.py`
- new `core/domain/formal_merge.py`
- `scripts/normalize_domain_configs.py`

---

## 5. Monitoring Surface Merge Plan

### 5.1 Target page

Create a new merged page replacing dashboard + theme pool:

- domain selector
- readiness / health strip
- official hot themes panel
- candidate new themes panel
- trend chart
- international signals
- catalyst events
- block trades
- quick actions:
  - promote to research
  - watch
  - reject candidate
  - open AI review

### 5.2 UI behavior

- official themes and candidate themes must be visually distinct
- candidate cards show:
  - source
  - confidence
  - first seen / last seen
  - suggested subchain mapping
- promotion only applies to official themes by default
- candidate themes can be:
  - approve and promote
  - approve only
  - reject

### 5.3 Files to touch

- replace or supersede:
  - `pages/01_📊_题材仪表盘.py`
  - `pages/02_🎨_题材发现池.py`
- probably add shared render helpers under:
  - `core/ui/` or `utils/`

---

## 6. Research Workbench Merge Plan

### 6.1 Target page

Merge current research page + chain workbench into one workbench with three zones:

- `导航区`
  - domain
  - subchain
  - project
  - status filters
- `研究项目区`
  - active project details
  - replay state
  - decision history
  - pending candidate diffs related to this project
- `图谱区`
  - global chain
  - subchain focus
  - project chain
  - bottleneck ranking

### 6.2 Level rules

Respect your earlier desired hierarchy:

- Level 1: global graph
- Level 2: subchain graph
- Level 3: project graph

Behavior:

- only domain selected -> L2/L3 are flexible
- subchain selected -> L3 can switch among projects under that subchain
- project selected -> hierarchy lock

### 6.3 Candidate awareness

Workbench should show:

- candidate nodes related to selected subchain
- candidate stocks related to selected project/theme
- approve/reject actions inline

### 6.4 Files to touch

- replace or supersede:
  - `pages/03_🔬_我的研究.py`
  - `pages/04_🔗_产业链工作台.py`
- `core/research_hub.py`
- `core/event_bus.py`

---

## 7. Stock Desk Integration

### 7.1 Keep page independent

Do not merge fully into the workbench.

### 7.2 Required upgrades

- support jump-in from workbench node/project context
- show whether a stock is:
  - official
  - candidate
  - pushed from chain
- allow candidate stock approval into official pool

### 7.3 Files to touch

- `pages/05_🎯_个股研报台.py`
- `core/pipeline.py`
- candidate registry helpers

---

## 8. LLM Concurrency And Multi-Key Plan

### 8.1 Product goal

As domains grow, daily discovery should remain fast and observable.

### 8.2 Better-than-basic approach

Do not implement “raw multithreading over all prompts”.

Implement an `LLM task scheduler` with:

- key pool
- worker queue
- task deduplication by payload hash
- retry with backoff
- per-key rate limiting
- per-task timeout
- circuit breaker on failing keys
- structured logging

### 8.3 Concurrency model

Recommended execution unit:

- parallel by `domain_id`
- limited parallelism within one domain by task type

Task types:

- `discover_candidate_themes`
- `discover_candidate_nodes`
- `classify_theme_to_subchain`
- `discover_candidate_stocks`
- `generate_change_report`

### 8.4 Config design

Extend LLM config to support multiple provider slots:

- key alias
- base URL
- model
- max concurrency
- requests per minute
- enabled domains or task classes

### 8.5 Files to touch

- `pages/07_⚙️_系统管理.py`
- existing LLM gateway modules under `core/llm/`
- new:
  - `core/llm/task_router.py`
  - `core/llm/key_pool.py`
  - `core/llm/task_cache.py`

---

## 9. Caching Strategy

### 9.1 Why this matters

Without caching, concurrency alone only makes repeated waste happen faster.

### 9.2 Cache layers

- input hash cache for identical prompts
- per-domain daily cache for discovery tasks
- per-candidate diff cache for unchanged review reports

### 9.3 Cache invalidation

Invalidate when:

- new market date appears
- domain YAML changes
- official graph changes
- candidate status changes

---

## 10. Approval And Merge Mechanics

### 10.1 Controlled write path

Never let UI directly edit YAML or chain JSON ad hoc.

All approvals go through service functions:

- `approve_candidate_theme(...)`
- `approve_candidate_node(...)`
- `approve_candidate_stock(...)`
- `reject_candidate_*`
- `merge_candidate_into_existing_*`

### 10.2 Side effects after approval

After approval:

- update YAML / chain JSON
- regenerate graph artifacts
- refresh official registries
- run focused backfill only for newly-approved objects
- append audit trail

### 10.3 Auditability

Store:

- who approved
- when
- what changed
- before/after diff summary

Even for single-user mode, this matters for trust.

---

## 11. Testing Strategy

### 11.1 Unit tests

Add tests for:

- candidate registry transitions
- approval merge correctness
- no duplicate official insertions
- theme pool split into official/candidate
- workbench hierarchy locking
- multi-key scheduler retry/ratelimit behavior

Suggested test files:

- `tests/core/test_candidate_registry.py`
- `tests/core/test_formal_merge.py`
- `tests/core/test_change_report.py`
- `tests/core/test_llm_task_router.py`
- `tests/pages/test_monitoring_surface.py` if page tests exist

### 11.2 Integration tests

Scenarios:

1. New domain bootstrap produces official + candidate artifacts
2. Daily scan writes candidate reports without mutating formal config
3. User approval mutates config and triggers focused backfill
4. Merged monitoring page still promotes themes correctly
5. Merged workbench preserves project/subchain/global transitions

### 11.3 Regression focus

Protect existing working features:

- dashboard trend chart continuity
- research project persistence
- stock score retrieval fallback
- graph generation for existing domains
- current theme push flow

---

## 12. Rollout Plan

### Phase P0: Governance foundation

- add candidate tables
- add official/candidate split services
- add change report generation
- no page merge yet

### Phase P1: Initialization and daily pipeline

- redesign bootstrap output
- add candidate discovery to daily jobs
- add focused approval merge actions

### Phase P2: Monitoring surface merge

- merge dashboard + theme pool
- preserve existing trend chart and daily signal modules

### Phase P3: Research workbench merge

- merge research page + chain workbench
- add inline candidate approvals

### Phase P4: LLM concurrency

- key pool
- task router
- rate limits
- caching
- monitoring

Recommended sequence: `P0 -> P1 -> P2 -> P3 -> P4`

---

## 13. Risk Notes

### High risk

- accidental mutation of formal YAML from noisy LLM output
- page merge breaking current routing/session assumptions
- race conditions in concurrent LLM task persistence

### Medium risk

- duplicate candidate/official records
- stale graph artifacts after approval
- workbench selector state regressions

### Low risk

- copy/microcopy updates
- menu renaming
- report presentation layout

---

## 14. Implementation Checklist

### Task Group A: Foundation

- add DB migrations for candidate/governance tables
- add candidate registry service
- add formal merge service
- add audit trail helpers

### Task Group B: Bootstrap

- split bootstrap outputs into official/candidate
- update wizard save flow
- update readiness summary
- add focused stock/bootstrap backfills

### Task Group C: Daily jobs

- extend scheduler jobs to write candidates
- generate domain change reports
- keep official scoring path stable

### Task Group D: Monitoring UI

- merge dashboard + theme pool
- add official/candidate sections
- add candidate actions

### Task Group E: Research UI

- merge research + chain workbench
- add multi-level navigation
- add candidate node/stock review

### Task Group F: LLM orchestration

- build key pool
- build task router
- add caches
- add settings UI

### Task Group G: Regression tests and docs

- add tests
- update README
- update user manual
- add operator notes for multi-key setup

---

## 15. Recommended First Build Slice

If we want the highest ROI first without tearing up too much UI, implement this slice first:

1. candidate tables
2. change reports
3. approval actions in system management
4. focused “补齐当前领域个股数据” action
5. monitoring page official/candidate split

This gives immediate user-visible value while keeping page/route risk manageable.

