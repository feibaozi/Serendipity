# Serendipity LLM Operations Guide

> Document status: legacy-system LLM operations guide; see [v2/README.md](../v2/README.md) for the V2 mainline | Updated `2026-09-21`

## 1. Purpose

This document explains how LLM routing works in Serendipity today and how to operate it safely when you add more models, more keys, or more automated discovery tasks.

## 2. Current Architecture

The LLM orchestration stack is built from:
- `core/llm/llm_gateway.py`: OpenAI-compatible model gateway
- `core/llm/key_pool.py`: key-slot pool for concurrency, RPM limits, and circuit breaking
- `core/llm/task_router.py`: task routing, dedupe, batching, caching, and run logging
- `core/llm/cache_control.py`: cache invalidation helpers
- `config/llm_routing.yaml`: routing and runtime configuration

Audit table:
- `llm_task_run`

## 3. Key Tasks Already on the Router

Important tasks already routed through `task_router` include:
- `L0a_domain_wizard`
- `L1_news_nlp`
- `L2_anomaly_narrative`
- `L3_international_mapping`
- `L5_daily_brief`

Current examples:
- the domain design wizard now goes through the router
- morning briefs use `run_batch(...)` for batched per-domain execution

## 4. Understanding `llm_routing.yaml`

The config has three main sections.

### 4.1 `available_models`

Defines base model metadata:
- active flag
- endpoint
- API key environment variable
- context window
- cost
- JSON mode support
- reasoning support

### 4.2 `routing`

Defines default task chains and task-specific overrides.

Examples:
- light tasks can prefer low-cost fast models
- reasoning-heavy tasks can prefer stronger models
- special tasks can override the default chain

### 4.3 `llm_runtime`

Defines runtime behavior, including:
- `default_timeout_sec`
- `retry_count`
- `retry_backoff_sec`
- `max_workers`
- `governance_domain_workers`
- `governance_component_workers`
- `cache_enabled`
- `cache_ttl_sec`
- `key_slots`
- `task_preferences`

## 5. What a Key Slot Is

A `key_slot` is the real scheduling unit. A slot typically defines:
- `slot_id`
- `model`
- `max_concurrency`
- `requests_per_minute`
- `task_types`
- `priority`

Optional fields include:
- `domain_allowlist`
- `failure_threshold`
- `cooldown_sec`
- `api_key_env`

In practice, a slot expresses how one model-key pair should be used for one class of work.

## 6. How to Add More Keys

Recommended process:

1. Ensure the model exists in `available_models`.
2. Add a new `key_slot` instead of only modifying an existing slot.
3. Give the new slot its own:
   - `slot_id`
   - `max_concurrency`
   - `requests_per_minute`
   - `task_types`
4. Provide the matching API key through environment variables.
5. If a task should prefer the new slot, update `task_preferences.preferred_slots`.

Good operating pattern:
- put cheap, high-volume tasks on low-cost or free slots
- put reasoning-heavy tasks on stronger, slower slots
- avoid sending every task to one key by default

## 7. Cache Behavior

The current cache strategy is based on:
- payload-hash dedupe
- success-result reuse from `llm_task_run`
- automatic invalidation when the environment meaningfully changes

Cache invalidation happens when:
- `llm_routing.yaml` changes
- a domain config is saved
- candidate governance merges mutate formal domain knowledge

This means:
- changing routing config will not silently reuse stale outputs
- approving a new theme, chain node, or stock can invalidate affected domain cache

## 8. What to Watch in the UI

Entry point:
- `System Management -> LLM Routing`

Important sections:

### 8.1 Slot table

Watch:
- enabled state
- active request count
- max concurrency
- RPM
- circuit state
- last error

### 8.2 Health check

Use it to verify:
- API keys are present
- endpoints are reachable

### 8.3 Recent task runs

Watch:
- total recent tasks
- success rate
- cache hits
- cache-hit rate
- average latency
- breakdown by task / slot / selection reason
- recent failure reasons

### 8.4 Config-change notice

If `llm_routing.yaml` changes and old cache is invalidated, the panel shows a notice.

## 9. Common Failure Patterns

### 9.1 Everything falls back to gateway auto

Check:
- slot enabled state
- API key environment variable presence
- task-type restrictions on the slot
- whether the model is eligible for the task chain

### 9.2 Cache-hit rate is too low

Check:
- whether prompts are stable enough to dedupe
- whether `cache_ttl_sec` is too short
- whether domain configs are changing frequently

### 9.3 One slot keeps opening its circuit

Check:
- whether the key is actually rate-limited
- whether `requests_per_minute` is too aggressive
- whether another slot should share the load
- whether `cooldown_sec` should be increased

### 9.4 Success rate is low but health checks pass

This usually points to task-model compatibility, not connectivity.

Check:
- failure-reason aggregation
- selection-reason distribution
- whether the task should prefer another model

## 10. Configuration Suggestions

### 10.1 Light tasks

Examples:
- news NLP
- daily brief
- anomaly summaries
- international mapping

Recommended settings:
- higher concurrency
- higher RPM
- lower-cost models first

### 10.2 Heavy tasks

Examples:
- deep reasoning
- long-context analysis
- earnings-call style tasks

Recommended settings:
- dedicated slots
- low concurrency
- separate cost control

## 11. Extension Rules for Future Work

When you add new discovery or governance tasks, keep these rules:
- route them through `task_router`
- avoid scattering direct `gateway.chat(...)` calls across pages and services
- give each task a stable `task_type`
- batch with `run_batch(...)` when the shape of work allows it
- preserve cache and auditability by default

## 12. Governance Soak Validation

Use this script when you want a repeatable production-soak check for the router-backed governance digest flow:

```bash
python scripts/validate_governance_llm_soak.py --json
python scripts/validate_governance_llm_soak.py --domains solar_pv minor_metals_all --refresh-report
python scripts/validate_governance_llm_soak.py --refresh-report --strict
```

Daily brief validation uses the companion script below:

```bash
python scripts/validate_daily_brief_llm_soak.py --json
python scripts/validate_daily_brief_llm_soak.py --domains solar_pv minor_metals_all --trigger-job --strict
```

What it checks:
- latest actionable change report exists per domain
- pending governance queue size is visible
- latest `L5_governance_digest` router runs are attached to the domain
- digest status is `success`, `failed`, or `skipped` in a controlled way
- slot/model/selection-reason are surfaced for operator review

Recommended soak sequence:
1. Run one daily governance refresh or refresh the report manually.
2. Run `validate_governance_llm_soak.py --refresh-report --strict`.
3. Inspect failures in the system-management LLM panel by task type `L5_governance_digest`.
4. If repeated failures cluster on one slot, tune `key_slots`, RPM, or failure thresholds in `llm_routing.yaml`.
