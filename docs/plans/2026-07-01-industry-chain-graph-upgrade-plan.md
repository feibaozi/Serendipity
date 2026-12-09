# Industry Chain Graph Upgrade Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a generated three-level industry-chain system for Serendipity, including domain-level global chain maps, auto-partitioned subchains, push-time project chain generation with reconciliation, and a modern interactive graph experience across the dashboard and workbench.

**Architecture:** The upgrade introduces a canonical domain graph layer, a derived project graph layer, and a graph interaction component layer. Domain graphs are generated and versioned at wizard-confirmation time; project graphs are generated at theme-push time and reconciled against the global and subchain graphs before being shown in research workflows.

**Tech Stack:** Streamlit, SQLite, YAML/JSON config artifacts, existing domain wizard/research hub/event bus pipeline, plus a new custom graph component (recommended) or a constrained fallback rendering path.

---

## Product Decisions And Recommendations

1. **Use two generation moments, not one.**
   - Domain wizard confirmation generates the **global domain graph** and **subchain partitions**.
   - Theme push generates the **project chain graph** and performs **cross-reference / reconciliation**.

2. **Treat the global graph as canonical, but not immutable.**
   - Project-chain generation may propose supplements to the global graph or subchain graph.
   - High-confidence supplements can auto-merge.
   - Medium/low-confidence supplements should be stored as review suggestions, not silently overwrite the canonical map.

3. **Do not build this UX on ordinary chart widgets alone.**
   - Because the target interaction requires click-to-drill, level locking, breadcrumb return, animated focus, and node-level switching, the recommended path is a **custom graph component**.
   - Plotly/pyecharts are acceptable only as a fallback prototype, not as the final primary explorer if smoothness and clarity are important.

4. **Project chains should be stored as derived snapshots plus deltas, not fully isolated worlds.**
   - A project chain should reuse canonical nodes and edges whenever possible.
   - Store only the theme-specific focus nodes, borrowed context nodes, and supplemental deltas.

5. **Stable IDs are mandatory.**
   - `domain_id`, `subchain_id`, `graph_node_id`, and `project_chain_id` must remain stable across regenerations whenever the semantic entity has not changed.
   - Otherwise research links, UI selection state, watchlist references, and reconciliation history will become fragile.

---

## Target Model

### Level 1: Domain Global Graph

A complete domain-wide knowledge graph generated when the user finishes the domain wizard.

Contains:
- all major upstream / midstream / downstream segments
- core nodes, edges, bottleneck annotations
- color-coded subchain membership
- node metadata: labels, aliases, tickers, themes, catalysts, tags, importance, confidence

### Level 2: Subchain Graph

A partitioned graph view under the global graph.

Contains:
- one coherent business slice such as `optical_comm`, `ai_server_power`, `pv_cell_module`
- inherited canonical nodes/edges
- local bottleneck ranking and coverage summary
- eligible research projects under that scope

### Level 3: Project Chain Graph

A theme-specific chain snapshot generated at push time.

Contains:
- theme anchor nodes
- borrowed upstream/downstream context from the matched subchain/global graph
- theme-specific additions or missing nodes discovered during generation
- reconciliation results against the global graph and matched subchain

---

## Recommended Storage Design

### Canonical Artifact Files

Create:
- `config/graphs/<domain_id>/global_graph.json`
- `config/graphs/<domain_id>/subchains.json`
- `config/graphs/<domain_id>/graph_manifest.json`

Why:
- aligns with the repo's existing config-first structure
- easy to diff, version, and inspect
- keeps generated graph artifacts separate from handwritten chain JSON

### Runtime / Historical Tables

Add SQLite tables:
- `domain_graph_versions`
- `domain_subchains`
- `project_chain_snapshots`
- `project_chain_reconciliation_runs`
- `graph_supplement_suggestions`

Recommended new columns:
- `research_projects.subchain_id`
- `research_projects.project_chain_id`
- `research_projects.project_chain_status`
- optional `research_projects.chain_focus_node_id`

### Graph Schema Shape

Use a normalized JSON payload shape:

```json
{
  "graph_id": "solar_pv/global/v1",
  "domain_id": "solar_pv",
  "scope": "global",
  "nodes": [
    {
      "id": "solar_pv.polysilicon",
      "label": "多晶硅",
      "kind": "material",
      "subchain_id": "pv_upstream_materials",
      "tickers": ["600438", "688303"],
      "tags": ["supply_rigidity", "price_signal"],
      "confidence": 0.95
    }
  ],
  "edges": [
    {
      "source": "solar_pv.polysilicon",
      "target": "solar_pv.wafer",
      "relation": "supplies_to",
      "weight": 0.88,
      "confidence": 0.92
    }
  ]
}
```

---

## Generation Pipeline

### A. Domain Wizard Confirmation Flow

When the user confirms a domain:
1. collect wizard answers and draft YAML as today
2. generate a **global chain graph candidate**
3. partition the graph into **subchains**
4. score partition quality (coverage, overlap, ambiguity)
5. save graph artifacts + version metadata
6. derive or refresh the legacy chain JSON compatibility layer if needed

Important recommendation:
- Keep the old `config/chains/*.json` path as a compatibility layer during migration.
- Do not cut over every page at once.

### B. Theme Push / Research Project Flow

When the user clicks push:
1. create/update the research project as today
2. generate a **project chain candidate** using:
   - theme name
   - theme ranking context
   - matched stocks / catalysts / lifecycle
   - domain global graph
   - subchain candidates
3. classify the project into the best subchain
4. run a **reconciliation process**
5. save the final project chain snapshot
6. store supplement suggestions for canonical maps
7. route the user into the workbench with resolved `domain_id`, `subchain_id`, `project_chain_id`

---

## Reconciliation / 校对 Flow

This is a core new workflow and should be explicit.

### Inputs
- global domain graph
- matched subchain graph
- generated project chain graph
- theme context (stocks, catalysts, recent signals, action date)

### Comparison Outputs
- exact matches to canonical nodes
- project-only nodes needing confirmation
- canonical nodes missing from the project chain but useful as context
- subchain mismatch / ambiguity score
- suggested graph supplements

### Merge Policy

**High confidence**
- automatically add missing upstream/downstream context into the project graph
- automatically classify project into the subchain
- optionally auto-append globally missing but highly certain nodes into `graph_supplement_suggestions` with `auto_merge=true`

**Medium confidence**
- include in the project graph as tentative nodes/edges
- mark visually as “待确认”
- keep canonical graph unchanged

**Low confidence**
- do not merge into canonical or project graph by default
- store explanation in reconciliation log only

### Recommendation
Do **not** let one noisy theme silently mutate the global graph. The safe rule is:
- project graph can absorb canonical context automatically
- canonical graph only absorbs project discoveries through a scored supplement pipeline

---

## UI / UX Plan

### Dashboard Upgrade

Keep all current dashboard content. Add one dedicated panel after domain selection and before or beside the existing lower content blocks.

Panel behavior:
- show the **global domain graph**
- each subchain has a distinct color family
- hover shows subchain summary, bottleneck score, active projects count
- click a subchain to open a focused view or jump into the workbench with that subchain selected

Recommendation:
- The dashboard graph should be overview-first and not overloaded with too many labels.
- Use semantic zoom: global graph shows clusters first, not every low-level node label at once.

### Workbench Redesign

Split page into three sections.

#### Section 1: Navigation
Controls:
- domain selector
- subchain selector
- research project selector
- breadcrumb / level chips
- level indicator: global / subchain / project

#### Section 2: Research Project Panel
Shows:
- current selected project summary
- status, latest action, lifecycle, replay, basket tracking
- matched subchain
- reconciliation summary
- supplements discovered from project vs canonical graph

#### Section 3: Graph Workspace + Bottleneck Context
Shows:
- Level 1 global graph
- Level 2 subchain focus graph
- Level 3 project graph
- bottleneck tables / cards / node drill details synchronized to the current graph scope

### Level Switching Rules

**Only domain selected**
- Level 2 and Level 3 are flexible
- user may click from global to any subchain, then to any project under that subchain

**Subchain selected, no project selected**
- Level 3 can switch among projects under that subchain
- global and subchain views remain available through breadcrumb return

**Project selected**
- all three levels are locked to that project context
- global and subchain can still be viewed as parent context, but selection scope should remain anchored to the project's assigned subchain and project chain

### Recommendation On Interaction

Use a breadcrumb like:
- `全局产业链 / 光通信子产业链 / CPO项目产业链`

and support:
- click node to drill down
- click breadcrumb to roll up
- click background control to reset to parent scope
- keep selection state mirrored in Streamlit session state

---

## Visualization Technology Recommendation

### Recommended Path: Custom Graph Component

Build a dedicated component under `components/graph_explorer/`.

Why this is the recommended path:
- supports smooth animated focus transitions
- supports click selection and state callbacks
- avoids forcing graph interaction into ordinary plot widgets
- gives room for future legend, minimap, node drawer, search, and keyboard navigation

Preferred implementation direction:
- custom Streamlit component
- frontend using React Flow or Cytoscape.js
- compact JSON input contract from Python layer

### Fallback Path (Not Preferred As Final)

Use Plotly / pyecharts to prototype:
- read-only overview rendering
- minimal click-through via auxiliary controls
- lower visual polish and weaker graph editing/drill ergonomics

Decision recommendation:
- If “效果优先” is real, go directly to a custom component.
- If “先通业务再优化体验”, deliver a temporary Plotly fallback only for phase-1 validation.

---

## Migration Strategy

### Phase 0: Data Compatibility Layer

Preserve existing pages while adding new graph artifacts.

Rules:
- existing `config/chains/*.json` remains readable
- workbench can still fall back to current chain JSON until the graph layer is ready
- no breaking rewrite of dashboard/research hub before graph generation is stable

### Phase 1: Canonical Graph Generation

Create global graph and subchain artifacts from the wizard.

### Phase 2: Project Graph Generation + Reconciliation

Hook the theme push flow and research project records into project graph creation.

### Phase 3: Dashboard Global Graph View

Add the new global map panel without removing current dashboard sections.

### Phase 4: Workbench Three-Part Redesign

Replace the current simple domain/chain/project selection flow with the new layered graph workspace.

### Phase 5: Supplement Review + Governance

Add suggestion review tools, confidence thresholds, and graph regeneration controls.

---

### Task 1: Introduce Graph Artifact Schema And Metadata

**Files:**
- Create: `core/graph/schema.py`
- Create: `core/graph/storage.py`
- Create: `tests/core/test_graph_schema.py`
- Modify: `db/schema.py` or equivalent schema-init location

**Step 1: Write the failing tests**
- Validate graph payload schema
- Validate stable ID generation
- Validate artifact manifest roundtrip

**Step 2: Run test to verify it fails**

Run:
```bash
pytest tests/core/test_graph_schema.py -v
```

**Step 3: Write minimal implementation**
- add typed graph payload helpers
- add artifact save/load helpers
- add version metadata persistence

**Step 4: Run test to verify it passes**

Run:
```bash
pytest tests/core/test_graph_schema.py -v
```

**Step 5: Commit**

```bash
git add core/graph tests/core db
git commit -m "feat: add graph artifact schema and storage"
```

### Task 2: Generate Domain Global Graph And Subchain Partition

**Files:**
- Create: `core/graph/domain_graph_generator.py`
- Create: `core/graph/subchain_partition.py`
- Modify: `core/domain/domain_wizard.py`
- Test: `tests/core/test_domain_graph_generator.py`

**Step 1: Write failing tests**
- wizard confirmation creates global graph artifact
- generated graph has at least one subchain
- subchain IDs are stable on rerun with same inputs

**Step 2: Run tests to verify failure**

Run:
```bash
pytest tests/core/test_domain_graph_generator.py -v
```

**Step 3: Write minimal implementation**
- map wizard outputs into a canonical graph
- partition by cluster / chain stage / semantic segment
- persist graph artifact files

**Step 4: Run tests to verify pass**

Run:
```bash
pytest tests/core/test_domain_graph_generator.py -v
```

**Step 5: Commit**

```bash
git add core/domain/domain_wizard.py core/graph tests/core
git commit -m "feat: generate domain global graph and subchains"
```

### Task 3: Add Project Graph Generation On Theme Push

**Files:**
- Create: `core/graph/project_chain_generator.py`
- Modify: `core/event_bus.py`
- Modify: `core/research_hub.py`
- Test: `tests/core/test_project_chain_generation.py`

**Step 1: Write failing tests**
- push creates project graph snapshot
- project graph stores matched subchain
- project graph state is linked back to research project

**Step 2: Run tests to verify failure**

Run:
```bash
pytest tests/core/test_project_chain_generation.py -v
```

**Step 3: Write minimal implementation**
- derive project graph from theme context + canonical graphs
- save `project_chain_id`, `subchain_id`
- update session state routing

**Step 4: Run tests to verify pass**

Run:
```bash
pytest tests/core/test_project_chain_generation.py -v
```

**Step 5: Commit**

```bash
git add core/event_bus.py core/research_hub.py core/graph tests/core
git commit -m "feat: generate project graphs on theme push"
```

### Task 4: Implement Reconciliation / Supplement Pipeline

**Files:**
- Create: `core/graph/reconciliation.py`
- Create: `tests/core/test_graph_reconciliation.py`
- Modify: `core/graph/project_chain_generator.py`
- Modify: DB schema init paths for reconciliation tables

**Step 1: Write failing tests**
- exact-match alignment works
- missing canonical context is added into project graph
- low-confidence supplement stays pending
- canonical graph is not silently mutated on uncertain data

**Step 2: Run tests to verify failure**

Run:
```bash
pytest tests/core/test_graph_reconciliation.py -v
```

**Step 3: Write minimal implementation**
- node/edge alignment
- confidence scoring
- supplement suggestion writes
- auto-merge threshold handling

**Step 4: Run tests to verify pass**

Run:
```bash
pytest tests/core/test_graph_reconciliation.py -v
```

**Step 5: Commit**

```bash
git add core/graph tests/core db
git commit -m "feat: add project graph reconciliation pipeline"
```

### Task 5: Build Graph Explorer Component Shell

**Files:**
- Create: `components/graph_explorer/` (component package)
- Create: component protocol docs / adapter
- Create: `tests/components/` smoke tests if feasible
- Modify: component bootstrap wiring

**Step 1: Write the adapter contract**
- graph payload in
- selection event out
- view state in/out

**Step 2: Create minimal rendering shell**
- render colored node clusters
- emit clicked node / scope
- support global -> subchain -> project transition state

**Step 3: Verify local rendering manually**
- domain with one subchain
- domain with multiple subchains
- breadcrumb return

**Step 4: Commit**

```bash
git add components
git commit -m "feat: add graph explorer component shell"
```

### Task 6: Add Dashboard Global Graph Panel

**Files:**
- Modify: `pages/01_📊_题材仪表盘.py`
- Create/Modify: `core/graph/view_models.py`
- Test: `tests/pages/test_dashboard_graph_panel.py` or equivalent helper tests

**Step 1: Write failing tests / helpers**
- selected domain loads global graph panel data
- graph panel does not break existing dashboard sections

**Step 2: Implement minimal panel**
- load domain graph
- render global map panel
- add click/open action into workbench context

**Step 3: Verify pass**

Run:
```bash
pytest tests/pages/test_dashboard_graph_panel.py -v
```

**Step 4: Commit**

```bash
git add pages/01_* core/graph tests
git commit -m "feat: add dashboard global graph panel"
```

### Task 7: Redesign Workbench Into Three-Part Layout

**Files:**
- Modify: `pages/04_🔗_产业链工作台.py`
- Create/Modify: `core/graph/navigation_state.py`
- Test: `tests/pages/test_chain_workbench_navigation.py`

**Step 1: Write failing navigation tests**
- domain-only state
- subchain-only state
- project-selected locked state
- project filter scoped by selected subchain

**Step 2: Implement navigation state model**
- domain selector
- subchain selector
- project selector
- breadcrumb and level locks

**Step 3: Implement section split**
- section 1 navigation
- section 2 project summary
- section 3 graph workspace + bottleneck panel

**Step 4: Verify pass**

Run:
```bash
pytest tests/pages/test_chain_workbench_navigation.py -v
```

**Step 5: Commit**

```bash
git add pages/04_* core/graph tests
git commit -m "feat: redesign chain workbench navigation and graph workspace"
```

### Task 8: Add Supplement Review And Regeneration Controls

**Files:**
- Modify: `pages/07_⚙️_系统管理.py`
- Create: `core/graph/review_service.py`
- Test: `tests/core/test_graph_review_service.py`

**Step 1: Write failing tests**
- pending supplement suggestions load
- accept/reject updates state correctly
- regeneration creates a new graph version

**Step 2: Implement minimal service**
- suggestion queue
- accept / reject operations
- graph version regeneration entrypoint

**Step 3: Verify pass**

Run:
```bash
pytest tests/core/test_graph_review_service.py -v
```

**Step 4: Commit**

```bash
git add pages/07_* core/graph tests
git commit -m "feat: add graph supplement review tools"
```

---

## Test Strategy

1. **Schema tests** for graph payload validity and stable IDs.
2. **Generator tests** for wizard -> global graph -> subchain outputs.
3. **Reconciliation tests** for project-vs-canonical merge policies.
4. **Navigation state tests** for the three-level workbench rules.
5. **Regression tests** for existing research project and basket replay behavior.
6. **Manual visual QA** for graph interactions on:
   - single-subchain domain (`solar_pv`)
   - multi-subchain domain (`ai_hardware`)

---

## Acceptance Criteria

- The domain wizard can generate a global industry-chain map and subchain partitions.
- Theme push can generate a project chain and classify it into a subchain.
- A reconciliation run compares project chain vs canonical graph and stores supplement results.
- The dashboard shows a clickable, visually distinct global graph for the selected domain.
- The workbench supports domain-only, subchain, and project-locked navigation states exactly as specified.
- Existing dashboard metrics, theme ranking, research replay, and bottleneck scoring continue to work.

---

## Risks And Mitigations

1. **LLM-generated graph hallucination**
   - Mitigation: constrain outputs with canonical node dictionaries, stock universe checks, and confidence gates.

2. **Graph instability across regenerations**
   - Mitigation: stable semantic IDs + versioning + supplement queue instead of direct overwrite.

3. **UI complexity overwhelming users**
   - Mitigation: progressive disclosure, breadcrumb return, level chips, and clear locked/unlocked states.

4. **Custom component scope expansion**
   - Mitigation: ship the component in thin slices: render -> click -> drill -> animate -> side panel.

---

## Suggested Delivery Phasing

- **Week 1:** schema, artifact storage, wizard global graph generation
- **Week 2:** project graph generation, reconciliation, DB integration
- **Week 3:** dashboard global graph panel, component shell
- **Week 4:** workbench redesign, supplement review tools, QA

This can be compressed if the visual component is simplified, but not without UX trade-offs.

---

## Final Recommendation

For this upgrade, the best balance of effect and control is:
- canonical global graph generated at wizard confirmation
- project graph generated at push time
- reconciliation pipeline mediating supplements both ways
- custom graph component as the primary interaction surface
- incremental migration preserving current chain JSON and current scoring logic until graph workflows are stable

