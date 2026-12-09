# Evidence to Text Factor Closure Implementation Plan

> **For Codex:** Execute this plan task by task and keep formal scoring behind confirmed evidence, formal catalyst materialization, and historical replay gates.

**Goal:** Close the vertical path from an LLM candidate relation to a confirmed formal event, auditable text interpretation, and shadow text-factor comparison without changing production scores.

**Architecture:** Keep `raw_evidence_v2` and `news_policy_raw_v2` as immutable fact sources. LLM output remains a candidate in `evidence_relation_v2`; only confirmed relations can enter the existing P8.9 materialization path. Text factors are derived read-only evidence until the historical gate is passed.

**Tech Stack:** FastAPI, SQLite, existing V2 scheduler, versioned JSON prompt contracts, React/TypeScript.

---

## Current Boundary

- P8.10 first slice is complete: explicit one-domain/one-date LLM candidate generation.
- P8.10 second slice is complete: scheduler summaries now distinguish successful calls, valid envelopes, validated relations, candidate writes, and human review; the admin workspace shows the terminal counts and rejection reasons.
- The current real sample contains 5 `llm_proposal` candidates; 4 malformed model outputs were rejected.
- No candidate is confirmed automatically.
- No text factor enters formal theme, chain, stock, signal, brief, or backtest scores.
- The observation cutoff is now a visible-date contract: `event_date <= as_of <= service_today`. Future `as_of` values are rejected at generation time and future snapshots already present in the database are excluded from factor previews, history, consistency audits, and quality reports without deleting the audit records.

## Task 1: Candidate Quality Diagnostics

**Files:**
- Modify: `v2/backend/app/news_policy/llm_candidate_relations.py`
- Test: `v2/backend/tests/test_news_llm_candidate_relations.py`

Record reason-level counters in the scheduler summary while preserving strict rejection:

- `json_invalid`
- `relations_field_missing`
- `target_invalid`
- `relation_type_invalid`
- `quote_invalid`
- `confidence_invalid`
- `date_invalid`
- `task_run_missing`
- `write_rejected`

The result must continue to write only validated `candidate` relations and remain idempotent.

**Status (2026-09-29): complete.** The backend returns `invalid_relation_reasons` and keeps malformed outputs out of `evidence_relation_v2`. The focused suite passes `5/5`.

## Task 2: Admin-Side Result Display

**Files:**
- Modify: `v2/frontend/src/components/admin/EvidenceReviewPanel.tsx`
- Reuse: `v2/frontend/src/styles.css` existing wrapped progress layout
- Test/build: `npm run build` in `v2/frontend`

When the explicit LLM run reaches a terminal state, show the five top-level counts and a compact rejection-reason summary. Do not expose internal reason codes in user-facing research pages and do not add another navigation page.

**Status (2026-09-29): complete.** The existing evidence-review workspace shows LLM successes, candidate writes, rejected relations and translated rejection reasons. The existing wrapped progress layout was reused; no new page or data table was added. The React/Vite production build passes.

## Task 3: Confirmed Relation to Formal Event

**Files:**
- Verify first: `v2/backend/app/catalysts/service.py`
- Verify first: `v2/backend/app/api/evidence.py`
- Test: existing catalyst/evidence regression suites

Run one confirmed candidate through the existing P8.9 path. Confirm that it creates or updates one stable formal event, preserves the evidence/relation IDs, and does not duplicate on retry. Do not create a new materialization path. After a successful review, the workspace now offers a direct navigation action to the existing catalyst preview; this is navigation only and does not auto-confirm or auto-materialize.

**Status (2026-09-30, code complete).** The review workspace displays the confirmed relation ID and explicitly states that formal event writing has not occurred. The user can open the existing catalyst preview in one click; no new route, table, score input, or materialization path was added.

## Task 4: Deep Interpretation and Shadow Factor Gate

**Files:**
- Verify first: `v2/backend/app/evidence/interpretation.py`
- Verify first: `v2/backend/app/evidence/text_factors.py`
- Test: interpretation and text-factor regression suites

Generate one explanation from the confirmed formal relation, then verify the factor view is read-only and traceable. Accumulate at least 3 observation dates and 5 explanation snapshots before changing any production score version.

**Status (2026-09-30, first sample complete).** The confirmed LLM relation `rel_5e6906f13ebcfdd1dba5b6e9` generated snapshot `tis_3a0836e796ad4307d2fd6dae` at `as_of=2026-09-30` with `impact_mechanism_v2` / `impact_mechanism_schema_v2` and `status=generated`. A cutoff before the relation's human confirmation date is rejected by the strict audit rule; the system does not backdate confirmation or create a historical snapshot for that period. The remaining gate is accumulation on future real observation dates, not pre-generated future dates.

## Task 5: Visible-Date Gate and Relation-Level Sample Semantics

**Files:**
- Modify: `v2/backend/app/evidence/interpretation.py`
- Modify: `v2/backend/app/evidence/text_factors.py`
- Modify: `v2/backend/app/evidence/text_scores.py`
- Test: `v2/backend/tests/test_evidence_interpretation.py`, `v2/backend/tests/test_text_factors.py`

The historical gate is evaluated per confirmed relation, not by pooling snapshots from unrelated relations. Every generation and read path uses the same visible-date rules:

1. `as_of` must be a valid `YYYY-MM-DD` date no later than the service's current date.
2. The evidence event date must not be later than `as_of`.
3. History, consistency, quality, factor preview, and score-history queries always exclude persisted snapshots with `as_of` later than the current date.
4. Future records are retained for audit diagnosis but are never counted toward `3` observation dates / `5` valid snapshots.

This task does not delete rows, change the score formula, add a migration, or allow text factors into production scoring. It only makes generation and read-side time boundaries consistent.

**Status (2026-09-30, complete).** Future cutoff tests and the evidence/text-factor regression suite pass. The live audit now reports one accepted reference relation and three partial relations; `topcon_cell` is correctly counted as one valid observation day after future snapshots are excluded.

## Acceptance

1. A malformed model response is visible as a rejected count, never as a candidate relation.
2. A valid LLM proposal appears in the candidate filter and remains candidate until human action.
3. Confirming one proposal creates exactly one formal event through P8.9.
4. Repeating the materialization is idempotent.
5. Explanation and text factors can trace back to relation ID, evidence ID, source, quote, model, prompt version, schema version, and `as_of`.
6. Existing scores, signals, briefs, backtests, and daily closeout remain unchanged until the historical gate is explicitly passed.
7. A future `as_of` cannot generate or enter any historical quality report; the rejection message includes the latest allowed date.

## Next Construction Gate

The next implementation is not another recall mechanism or another scoring formula. It is a controlled sample and comparison path:

1. Confirm one valid `llm_proposal` candidate in the evidence-review workspace.
2. Use the existing P8.9 preview/materialization path and verify one stable formal catalyst event.
3. Repeat materialization to verify idempotency and unchanged evidence/relation IDs.
4. Generate or reuse one `impact_mechanism_v2` explanation and verify that the shadow text factor remains read-only. **Completed for one real confirmed relation on 2026-09-30.**

Only after this path is accepted should each selected relation accumulate at least 3 observation dates and 5 valid explanation snapshots. The range-level summary may remain `partial` while any confirmed relation is below that gate. Production score integration remains out of scope for this stage.

## Follow-up execution status (2026-09-30)

- The existing confirmed relations were run through the P8.9 materialization endpoint twice. The first pass wrote one new formal event and reused two; the second pass wrote zero and reused three, confirming idempotency without changing evidence IDs.
- Two valid observation cutoffs (`2026-09-29`, `2026-09-30`) were checked for the three LLM-confirmed relations. Five valid explanation snapshots are available in total; one relation already satisfies the `3 observation days / 5 snapshots` reference gate, while three relations remain partial. A cutoff earlier than a relation's first human confirmation is rejected.
- The React interpretation workspace now has a batch action for generating the current observation sample for up to 20 confirmed relations. It reuses the existing history-sample endpoint and does not enter daily closeout, formal scoring, or catalyst materialization.

- The interpretation workspace now also has a collapsed per-relation progress table. It reuses the rollout quality response to show each confirmed relation's sample status, observed-day progress (`x/3`), snapshot progress (`x/5`), and manual decision. It is a display-only acceptance aid; it adds no route, table, LLM call, or production score input.

The next mainline step is continued real-date observation accumulation and per-relation quality review. Do not generate synthetic dates, backdate confirmation, or connect the text factor to production scores before the per-relation gate is satisfied.

## Revised production model (2026-10-01)

The production path is now deliberately separated from repeated LLM sampling:

```text
confirmed evidence relation
        -> one immutable LLM interpretation anchor
        -> deterministic daily propagation on official open dates
        -> text shadow score / explanation
        -> exceptional re-interpretation only when triggered
```

- The first valid `impact_mechanism_v2` interpretation at or after confirmation is the semantic anchor. It is never overwritten by a daily calculation.
- A daily text score reuses the latest eligible anchor whose `event_date <= anchor_as_of <= observation_as_of`; it does not call LLM and does not require a new interpretation row for every date.
- The score uses `0.5 ** (days_since_anchor / decay_half_life_days)`. The initial deterministic policy is `short=7`, `medium=30`, `long=60`, and `uncertain=30` calendar days. The response exposes the anchor date, time horizon, half-life, decay and effective contribution for audit.
- The history curve uses `trade_calendar_v2` open dates as its date axis, so a single anchor can produce later daily points without fabricated LLM snapshots. Materialization remains idempotent and `preview_only`.
- LLM re-interpretation is event-triggered only: a new high-impact confirmed relation, a contradiction/correction, a lifecycle transition, or an explicit user request. A re-interpretation creates a new versioned anchor and does not rewrite the previous anchor.

The former `3 observation days / 5 snapshots` rule is retained as an optional development-time Prompt/Schema stability check. It is no longer a daily production prerequisite and must not trigger routine LLM calls. The existing historical-sample action is a one-time model validation tool; daily closeout and formal scores do not depend on it.

## 2026-10-01｜单条解释 effects[] 多机制结构

已确认关系的一次 LLM 解释允许输出多个独立 `effects[]`。它解决“一条原文同时利好和利空不同环节”时只能用一个顶层方向表达的问题：每个 effect 独立保存方向、机制、传导阶段、影响范围、时间跨度、置信度、不确定性和证据 ID；同一原文仍只对应原有关系，不复制关系、不新增事实。

新 Prompt 和后端规范化器已要求并校验 `effects` 数组，解释页已展示多机制拆解。顶层 `features` 继续作为摘要，旁路评分暂不消费 effects 数组，避免在解释结构尚未完成统计验证前改变正式评分。后续若需要让 effects 参与二级结论，必须先增加独立的可解释聚合规则和回归样本。

### Revised construction order

1. **Completed:** version the deterministic text-score rule as `text_evidence_score_v2`, anchor decay to the latest valid interpretation `as_of`, and reject an interpretation whose event date is later than its anchor date.
2. **Completed:** derive read-only history points from the official trading calendar and expose anchor IDs/counts instead of treating repeated points as repeated LLM interpretations.
3. **Next:** verify one real confirmed relation through a later observation date with only its original anchor, then check the score, decay metadata and idempotent materialization.
4. **After that:** keep exceptional re-interpretation manual and audited; do not connect text factors to formal scoring until the anchor quality and trigger path have a separately approved version.

## 2026-10-01｜多方向证据聚合与冲突显示

同一 target 的 confirmed 关系可以有不同方向，正向和负向证据不得互相覆盖。当前旁路聚合增加四个可审计层次：positive_pressure（支持压力）、negative_pressure（压制压力）、net_pressure（净方向）和 conflict_ratio（方向冲突度），并返回 gross_pressure、directional_state、unresolved_direction_count。计算使用逐条解释锚点的有效衰减权重：

~~~text
positive_pressure = Σ(max(signed_intensity, 0) × effective_weight) / Σ(effective_weight)
negative_pressure = Σ(max(-signed_intensity, 0) × effective_weight) / Σ(effective_weight)
net_pressure = positive_pressure - negative_pressure
score = 50 + 50 × net_pressure
conflict_ratio = 2 × min(positive_pressure, negative_pressure) / (positive_pressure + negative_pressure)
~~~

mixed 与 uncertain 不伪造正负方向，但数量进入未解析统计。冲突度 0.40、主导净压力 ±0.15 是首版解释阈值。前端必须并列展示支持、压制、净方向和冲突度；历史图同时显示净分与两侧压力。该切片仍只读旁路，不改变正式评分和催化物化。单条证据的多机制结构由解释快照内的 `effects[]` 表达，不参与对象层压力聚合。

施工验收增加一条：对同一 target 写入两个不同 evidence_id 的 positive 和 negative confirmed 解释，结果必须保留两条组件和两条证据 ID、正负压力均大于零、directional_state=balanced_conflict，且净分接近 50 时页面仍明确显示存在冲突。单条解释的多机制拆解使用 `effects[]` 展示，仍不进入正式评分。

## 2026-10-01｜对象级文本影响摘要

在单条解释的 `effects[]` 和对象级多方向压力之间增加一个只读解释层：`GET /api/v2/evidence/impact-summary`。它复用 `text_evidence_score_v2` 已计算的逐条组件，将同一对象的 confirmed 证据分成支持、约束和未决三组，同时展示机制、传导阶段、时间跨度、锚点衰减、有效贡献和待验证风险。

该接口和前端折叠面板不写数据库、不调用 LLM、不改变 `formal_score`、催化事件、动作信号、简报或回测。`effects[]` 只作为同一证据内部的机制说明，不被当作新增关系或新增压力；不同 `evidence_id` 的方向仍由对象级压力聚合统一计算。空样本必须显示空态，正负共存必须显示冲突，未解析方向必须单独列出。

施工顺序：后端摘要契约与单元测试 → React API 类型和对象级折叠面板 → 真实对象接口验收 → 再评估是否需要把摘要接入其他页面。当前不新增正式评分因子，也不把 LLM 解释改为每日重复任务。

### 审核页接入（2026-10-01）

对象级摘要已复用到已确认关系的文本解释审核页。页面以当前关系的 `target_type/target_id` 和观察截点调用同一个只读接口，折叠展示三组证据与双向压力，不复制一套前端聚合规则。摘要失败不会阻断原有解释、因子和质量闸门区域；对象或日期切换时旧请求结果不得覆盖新选择。

Obsidian 当前仍保持“单条确认关系 → 单条源页”的职责，不把完整对象汇总复制进每条新闻页。后续若需要写入 Vault，应新增独立的对象摘要文档或显式附件，引用 `text_impact_summary_v1`，而不是把派生摘要伪装成原始事实；在此之前不改变现有源页导出契约。

### 对象摘要独立导出实现（2026-10-01）

已按上述边界实现独立对象摘要导出，不改变文本评分锚点和日级衰减规则。后端新增 `obsidian_impact_summary` 生成器及两个接口：预览接口只返回确定性 Markdown；导出接口在用户明确提供 Vault 路径后写入 `02_Knowledge/ImpactSummaries`，并保留摘要版本、观察截面、对象标识、关系清单和正式评分影响标记。

该实现不复制原文，不调用 LLM，不新增事实表，也不让 Obsidian 的文件反向覆盖数据库。正文只消费 `text_impact_summary_v1` 的支持、约束和未决分组。重复写入保持幂等，人工修改造成的冲突必须显式覆盖。该切片已通过专项测试、Python 编译、React/Vite 构建和真实 HTTP 只读烟测；真实 Vault 写入仍由用户人工验收。

### 文本证据消费层第一切片（2026-10-01）

每日投研简报开始消费对象级摘要，但仍不把文本旁路分数并入正式总分。前端以简报交易日作为 `as_of`，以当前领域 ID 作为 `target_id@@，读取 `text_impact_summary_v1`，展示支持、约束、净压力、冲突度和主要证据。

这一步验证的是“已确认文本是否能被用户在日常决策入口看到”，不是评分权重发布。严格规则仍保持不变：只认当时已确认关系和不晚于观察截面的解释锚点；日级分数由既有衰减规则确定性生成；LLM 不在简报读取时重复调用；Obsidian 不作为运行时输入。

研究工作台和个股研究台在下一切片接入，正式评分仍需独立的权重、边界、回测和人工验收。

### 研究工作台消费切片（2026-10-02）

题材和产业链节点详情继续复用共享文本证据面板；当当前对象已经存在可用旁路分数时，自动读取并展开 `text_impact_summary_v1`。请求仍以当前对象和观察日为范围，不新增缓存、不生成解释、不调用 LLM。

对象或观察日切换时先清空旧摘要，异步返回不得覆盖新对象。支持、约束、未决、净压力和冲突度保持并列展示；无旁路分数或接口失败时只影响文本摘要区域，不阻断题材评分、产业链机会评分、动作信号、每日简报和回测。

### Stock research consumer slice (2026-10-02)

The stock research desk now uses the same automatic impact-summary read after a stock shadow score is available. When the stock is opened from a research event or signal cohort, the signal date wins over the profile's latest date as the `as_of` boundary; direct stock lookup uses the profile date. This prevents current text evidence from leaking into a historical stock review.

The slice remains read-only and local to the stock panel. It does not alter financial-boundary handling, Alpha, trade signals, backtests, database rows, or LLM execution.
