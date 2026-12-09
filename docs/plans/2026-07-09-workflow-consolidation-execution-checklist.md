# Workflow Consolidation Execution Checklist

**Source plan:** `docs/plans/2026-07-03-workflow-consolidation-and-candidate-governance-plan.md`

**Purpose:** This checklist replaces the original ideal-state sequencing with a reality-based execution board. It tracks what is already done, what is partially landed, and what should be finished next without destabilizing working modules.

---

## 1. Current Phase Summary

### Completed or basically complete

- `P0 Governance foundation`
- domain creation / validation / bootstrap guardrails
- system management as the main governance console
- navigation consolidation groundwork and compatibility redirects
- regression coverage for the merged workflow contract

### In progress

- `P1 Initialization and daily pipeline`
- `P4 LLM concurrency, multi-key orchestration, and cache strategy`

### Completed or functionally complete pending polish

- `P2 Monitoring surface merge`
- `P3 Research workbench merge`

---

## 2. Done Inventory

### 2.1 Governance foundation

Status: `Done`

- [x] Candidate registry service exists
- [x] Formal merge service exists
- [x] Change report service exists
- [x] Follow-up task service exists
- [x] Governance-related regression tests exist

Representative modules:

- `core/domain/candidate_registry.py`
- `core/domain/formal_merge.py`
- `core/domain/change_report.py`
- `core/domain/followup_tasks.py`
- `tests/core/test_candidate_registry.py`
- `tests/core/test_formal_merge.py`
- `tests/core/test_change_report.py`
- `tests/core/test_followup_tasks.py`

### 2.2 Domain creation and bootstrap safety

Status: `Done`

- [x] Domain wizard save flow returns validation + bootstrap summaries
- [x] Post-save readiness messaging distinguishes pending bootstrap from real failure
- [x] Bootstrap contract tests cover skip / force / error paths
- [x] System management page shows last-save status and bootstrap actions
- [x] New-domain focus flow after save is implemented

Representative modules:

- `core/domain/domain_wizard.py`
- `core/domain/bootstrap.py`
- `core/domain/domain_validator.py`
- `pages/07_⚙️_系统管理.py`
- `tests/test_domain_wizard.py`
- `tests/core/test_domain_bootstrap.py`

### 2.3 Navigation and merged workflow groundwork

Status: `Done`

- [x] Sidebar navigation is consolidated around the merged workflow
- [x] Compatibility pages remain for old routes
- [x] System management already contains merged domain creation + loaded-domain management flow
- [x] README / user manual / product report were aligned earlier with merged IA
- [x] Navigation contract regression tests are in place

Representative modules:

- `app.py`
- `pages/02_🎨_题材发现池.py`
- `pages/04_🔗_产业链工作台.py`
- `tests/test_navigation_contract.py`

---

## 3. In-Progress Workstreams

### 3.1 P1 Initialization and daily pipeline

Status: `Partially done`

Already landed:

- [x] Bootstrap helper exists
- [x] Save-time bootstrap / readiness feedback exists
- [x] Focused initialization actions are exposed in system management
- [x] Priority next-step recommendation is now shown in system management

Still missing:

- [x] Bootstrap output now carries official/candidate governance artifact summaries
- [x] Daily jobs final review now covers candidate discoveries + approval report closure semantics
- [x] Focused post-approval backfill hooks are wired for approved themes and stocks
- [x] Daily pipeline observability now has governance refresh run summary + audit views

### 3.2 P2 Monitoring surface merge

Status: `Functionally complete, ready for regression soak`

Already landed or mostly landed:

- [x] Monitoring workflow direction is established
- [x] Domain-specific readiness and initialization state can be surfaced
- [x] Existing trend chart preservation has been treated as a regression concern

Still missing:

- [x] Official themes vs candidate themes split is implemented in the monitoring surface
- [x] Candidate approval / reject actions are integrated there
- [x] Monitoring page naming and structure are aligned with the merged monitoring workflow
- [x] Candidate-driven review loop from monitoring into governance is wired with formal approval actions and governance focus hints

### 3.3 P3 Research workbench merge

Status: `Usable but not finished`

Already landed or mostly landed:

- [x] Workbench direction and hierarchy model have been introduced earlier
- [x] Domain/subchain/project interaction bugs were fixed in prior passes
- [x] New-domain research flow is less fragmented than before

Still missing:

- [x] Candidate node review is inline in the workbench
- [x] Candidate stock review is inline in the workbench
- [x] Global/subchain/project navigation consistency now includes state-synced return/focus behavior in the research workbench
- [x] The old page split is reduced to compatibility redirects at the behavior layer

---

## 4. Not Started Or Only Started As Skeleton

### 4.1 P4 LLM concurrency and multi-key orchestration

Status: `Mostly landed, pending production soak`

Already present:

- [x] `core/llm/task_router.py` exists
- [x] `core/llm/key_pool.py` exists
- [x] Some test coverage exists for task-router behavior

Still missing:

- [x] Production-ready multi-key scheduling behavior
- [x] Per-key rate limiting and runtime circuit breaking
- [x] Payload-hash deduplication and short-window cross-run cache reuse in the full pipeline
- [x] Cache invalidation policy wired into domain/config changes
- [x] Settings UI / operator-facing slot status for multi-key orchestration in system management
- [x] End-to-end use in daily discovery workers
- [x] Selection-reason observability is exposed in run history and system management
- [x] Remaining work is mainly production soak, policy tuning, and live-run validation of the router-backed daily workflow
- [x] Added `scripts/validate_governance_llm_soak.py` for repeatable governance-digest validation and operator review
- [x] Manual governance-digest soak run completed on 2026-07-12; router now retries off empty slot responses and reaches a healthy slot path
- [x] Manual daily-brief soak run completed on 2026-07-13 with `validate_daily_brief_llm_soak.py`; solar_pv and minor_metals_all both completed successfully, with cache reuse and agnes fallback absorbing glm throttling

---

## 5. Recommended Next Execution Order

This is the recommended order from the current repo state, not from the original ideal plan.

### Priority A: Finish the monitoring surface

Why first:

- It is the most visible missing piece in the merged workflow
- Governance data already exists, so the page can now consume it
- It delivers immediate user value without the highest architectural risk

Checklist:

- [x] Split monitoring content into `official` and `candidate` sections
- [x] Add candidate review actions in the monitoring surface
- [x] Ensure theme promotion path still works after the split
- [x] Verify trend chart, signals, catalyst, and block-trade modules remain stable

### Priority B: Finish the research workbench governance layer

Why second:

- After monitoring produces better candidate review, research needs the same context
- The underlying chain/project hierarchy already exists in partial form

Checklist:

- [x] Show candidate nodes inline for selected domain/subchain/project
- [x] Show candidate stocks inline for selected theme/project
- [x] Add approve / reject actions inline
- [x] Verify hierarchy lock rules still hold after candidate overlays; final navigation lock/polish landed in the research workbench

### Priority C: Close the initialization and daily report loop

Why third:

- Once UI surfaces are ready, the pipeline should feed them more completely
- This reduces manual repair work and makes governance tables more useful

Checklist:

- [x] Split bootstrap outputs into official/candidate buckets
- [x] Persist richer bootstrap summaries
- [x] Extend daily jobs to persist governance refresh audit rows and expose latest run summaries
- [x] Add focused post-approval backfill hooks for newly approved objects

### Priority D: Finish LLM orchestration

Why fourth:

- Highest complexity and risk
- Better after the product-facing governance flow is already stable

Checklist:

- [x] Finalize key-pool contract
- [x] Finalize task-router retry / timeout / rate-limit behavior
- [x] Add cache layers and invalidation rules
- [x] Add settings UI and operator-facing runtime status
- [x] Wire orchestration into candidate discovery jobs
- [x] Product LLM flows are unified behind task_router; remaining gateway usage is limited to system health/config views
- [x] Run production-soak validation against live daily jobs

---

## 6. Regression Guardrails To Keep

Do not regress these while finishing the remaining phases.

- [ ] Dashboard / monitoring trend chart continuity
- [ ] Research project persistence and routing
- [ ] Existing graph generation for current domains
- [ ] Domain creation and save flow in system management
- [ ] Bootstrap status messaging semantics
- [ ] Compatibility redirects for old page entry points
- [ ] Visible UI text cleanliness and no encoding regressions

---

## 7. Practical Definition Of Done

This upgrade should be considered meaningfully finished only when all of the following are true:

- [x] Monitoring surface clearly separates official vs candidate signals
- [x] Research workbench can review candidate nodes/stocks inline
- [x] Daily jobs produce reviewable change reports instead of silent drift
- [x] Approvals mutate only the formal layer through controlled service functions
- [x] New domain creation leads naturally into a complete initialization path
- [x] Multi-key LLM orchestration is stable enough for daily use

---

## 8. Immediate Next Slice

If continuing right now, the next best implementation slice is:

1. clean remaining non-router direct LLM entry points
2. verify the new state-synced global/subchain/project navigation behavior during live UI soak
3. sweep visible encoding pollution in the remaining system surfaces
4. run a production-soak validation checklist against scheduled daily jobs
