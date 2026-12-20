---
name: serendipity-handbook-sync
description: >-
  Systematically audit, reconcile, and synchronize Serendipity V2 static and
  dynamic handbook documentation (v2/docs/handbook/) against the live codebase,
  Git milestones, active API routes, and ADRs whenever the user asks for
  "文档更新", "文档同步", or a documentation review/sync.
---

# Serendipity V2 Handbook Audit & Sync Runbook

Use this skill whenever the user asks to audit, update, or synchronize the
Serendipity V2 handbook (`v2/docs/handbook/`), or after closing out a major
milestone.

## Core Discipline (Static / Dynamic Separation)
- **Dynamic ledger ONLY**: `v2/docs/handbook/05-status-and-gaps.md` holds live
  progress, test counts, build metrics, and golden milestone summary. Keep **both**
  its §1 module status matrix / §2 priorities **and** its §5 milestone summary
  in sync (detailed per-package historical closeout receipts live in
  `v2/docs/handbook/milestones/closeout-ledger.md`).
- **Static design & contracts**: `00-README.md`, `01-project-overview.md`,
  `02-data-layer-and-apis.md`, `03-end-to-end-flows.md`,
  `04-decisions-and-glossary.md`, `06-operations-and-guardrails.md`, and
  `modules/01`–`09.md` describe current architecture, contracts, ADRs, and open
  boundaries. Never append dated execution logs to them.
- **Evolution backlog**: `v2/docs/handbook/backlog/*.md` holds dated future
  improvement ideas (with current module baseline at top).
- **Immutable archives**: Never append progress logs to archived blueprints or
  SOPs (`v2/docs/handbook/milestones/07`–`22`) or modify `v2/docs/audits/**` /
  `v2/docs/evidence/**`.
- **Evidence rigor**: Label unverified runtime/external state explicitly as
  `未核实` (never guess); never read or print `.env` secret values.

## Step 1: Extract Ground-Truth Snapshot from Code & Git (Read-Only)
1. Check recent commits and golden tags:
   ```powershell
   git log --oneline -n 10; git tag -n1
   ```
2. Measure exact active `/api/v2` route counts per prefix and assert zero
   sealed multi-agent routes under default env:
   ```powershell
   python -c "import sys; from collections import Counter; sys.path.insert(0,'v2/backend'); from app.main import create_app; app=create_app(); r=[x.path for x in app.routes if hasattr(x,'path') and x.path.startswith('/api/v2')]; c=Counter('/'+p.split('/')[3] for p in r if len(p.split('/'))>3); sealed=[p for p in r if '/research-lab/' in p or '/research-team/' in p]; print(f'total={len(r)} sealed={len(sealed)}'); [print(f'  {k}: {v}') for k,v in sorted(c.items())]"
   ```
3. Verify current schema/table contracts (`v2/backend/app/platform_data/market_store.py`,
   `v2/db/schema_app_core.sql`) and latest verified `pytest -m core` / `npm run build`
   metrics recorded in `05-status-and-gaps.md`.

## Step 2: Systematic Drift Audit Across All 34 Handbook Files
Check every non-archived handbook file against Step 1 ground truth:
1. **`00-README.md`**: Total doc count, summary table metrics, active vs archived SOP labels.
2. **`01-project-overview.md`**: System architecture Mermaid diagram, dual-DB topology, frontend nav views, active route count, and high-level maturity summary.
3. **`02-data-layer-and-apis.md`**:
   - §2.1 ER diagram matches live `market_store.py` table/column names (e.g. `dataset_publication`, `product_pointer`, `stock_daily.amount_yuan`);
   - §3 schema split matches `schema_app_core.sql` + `schema_legacy_compat.sql`;
   - §4.1 per-module route table sums **exactly** to live `create_app()` total;
   - §5 special-case source citations point to existing modules (no retired filenames).
4. **`03-end-to-end-flows.md`**: All 6 end-to-end Mermaid diagrams reflect resolved breakpoints vs actual remaining boundaries.
5. **`04-decisions-and-glossary.md`**: ADR statuses reflect newly confirmed or superseded decisions (preserve ADR numbers for traceability); glossary terms match current table/scoring names.
6. **`06-operations-and-guardrails.md`**: Runtime topology, env var names (never values), golden tags, and standard test/build commands.
7. **`modules/01`–`09.md`**: Frontend URLs, API counts, data/scoring/backtest/lab/Obsidian/quant contracts, and open boundaries.
8. **`05-status-and-gaps.md`**: Top metadata, §1 module matrix, §2 priorities, §3 pending decisions, and bottom milestone ledger are mutually consistent.

## Step 3: Execute Synchronized Updates
- If the user asked only for an **audit**, present a structured file-by-file drift table and wait for confirmation.
- If the user asked to **update/sync**, apply edits in clean batches:
  1. Core docs (`00`, `01`, `02`, `03`, `04`, `06`);
  2. Module docs (`modules/01`–`09`) & `backlog/*.md`;
  3. Dynamic ledger (`05-status-and-gaps.md` §1 + §2 + latest metrics).

## Step 4: Two-Pass Automated Verification (Mandatory Before Commit)
1. **Internal Markdown link check (`broken=0`)**:
   ```powershell
   python -c "import pathlib, re; root=pathlib.Path('v2/docs/handbook'); files=sorted(root.rglob('*.md')); broken=[]; total=0
   for f in files:
       for m in re.finditer(r'\[[^\]]+\]\(([^)]+)\)', f.read_text(encoding='utf-8')):
           t=m.group(1).split('#')[0].strip()
           if not t or t.startswith(('http://','https://','mailto:','file://')): continue
           total+=1
           if not (f.parent/t).resolve().exists(): broken.append((str(f), t))
   print(f'files={len(files)} links={total} broken={len(broken)}'); print(broken)"
   ```
2. **Stale-term & cross-consistency scan (`hits=0`)**:
   Scan all non-archived handbook docs (`00–04`, `06`, `modules/*`, and `05` lines 1–65) for retired env vars, deleted module paths, old pilot table names, or outdated bundle/route numbers. Fix any hit before committing.

## Step 5: Atomic Commit & Concise Report
- Verify `git status -s` contains only intended `v2/docs/handbook/` files.
- Commit with a semantic message (`docs(handbook): ...`) without altering any golden tags.
- Report updated files with clickable `file:///` links, route-count reconciliation, and `broken=0` / `stale=0` verification results.
