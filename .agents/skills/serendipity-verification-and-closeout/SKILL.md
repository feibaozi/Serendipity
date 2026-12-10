---
name: serendipity-verification-and-closeout
description: >-
  Run the standard Serendipity V2 verification, build, isolated dual-DB check,
  handbook link audit, and clean Git closeout workflow after completing backend,
  frontend, or documentation changes.
---

# Serendipity V2 Verification & Closeout Runbook

Use this skill before finishing any code or documentation task in Serendipity V2.

## Step 1: Backend Core Regression (<30s)
Run from `v2/backend` using an isolated `--basetemp` and verify 0 `datetime.utcnow()` warnings:

```powershell
Set-Location v2/backend
python -m pytest -m core -q --basetemp ../../_tmp/pytest-verify
```

Clean up `_tmp/pytest-verify` immediately after the run. If your change touches sealed multi-agent gating, also run `tests/core/test_qdc_alignment_s0.py` (already included in `core`).

## Step 2: Frontend Typecheck & Bundle Budget (if `v2/frontend` changed)
```powershell
Set-Location v2/frontend
npm run build
```

Confirm:
- `tsc -b && vite build` exits 0;
- Main `dist/assets/index-*.js` remains `< 500 kB`;
- Heavy visualizations (`GraphCanvas`, `vendor-echarts`) stay lazy-loaded.

## Step 3: Isolated Dual-DB / EOD Verification (only when DB, QDC, or UI flows changed)
- Never mutate `D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite`.
- Create an online read-only copy of `serendipity_app.sqlite` via `sqlite3.connect('file:...?mode=ro', uri=True).backup(dst)` inside `_tmp/verify-<tag>/`.
- Point `SERENDIPITY_APP_DB` at the isolated copy and `SERENDIPITY_MARKET_DB` at `D:\数据\SerendipityDATAbase\qdc_market.sqlite` (read-only).
- Verify `qdc_eod_update` incurs `llm_calls == 0`, `scheduler_runtime_v2.enabled == False`, and delete `_tmp/verify-<tag>/` when finished.

## Step 4: Handbook Links & Dynamic Ledger
If documentation or task milestones changed:
1. Update **only** `v2/docs/handbook/05-status-and-gaps.md` for dynamic progress (plus `02-data-layer-and-apis.md` if APIs/schemas changed).
2. Run the handbook internal-link check and confirm `broken=0`:

```powershell
python -c "import pathlib, re; root=pathlib.Path('v2/docs/handbook'); files=sorted(root.rglob('*.md')); broken=[]; total=0
for f in files:
    for m in re.finditer(r'\[[^\]]+\]\(([^)]+)\)', f.read_text(encoding='utf-8')):
        t=m.group(1).split('#')[0]
        if not t or t.startswith(('http://','https://','mailto:')): continue
        total+=1
        if not (f.parent/t).resolve().exists(): broken.append((str(f), t))
print(f'files={len(files)} links={total} broken={len(broken)}'); print(broken)"
```

## Step 5: Pre-Commit Safety Audit & Atomic Commit
1. Run `git status -s` and confirm zero `.env`, `*.sqlite`, `*.db`, or `_tmp/` files are staged.
2. Stage intended files and create a single semantic commit (`feat(...)`, `fix(...)`, `refactor(...)`, or `docs(...)`).
3. Report results strictly separated by evidence tier (`离线单测` / `前端构建` / `隔离实数/浏览器` / `未核实`).
