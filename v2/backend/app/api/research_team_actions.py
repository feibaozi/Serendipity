"""Local worker commands, not HTTP routes. No provider, dispatch or execution."""
from contextlib import closing, contextmanager
import sqlite3

from app.research_lab import chain_budget, project_closure, specialist_rounds, team_description_plan, team_dispatch_summary, team_disposition, team_association_handoff
from .research_team_round import context


@contextmanager
def _current(root, project, version, receipt, *, allow_pending_context=False):
    question, materials, current, path = context(root, project)
    if current != version or not path.is_file():
        raise ValueError('current team review required')
    with specialist_rounds.read_snapshot(path) as snapshot, team_dispatch_summary.proof_scope(snapshot):
        if allow_pending_context:
            previous = team_dispatch_summary._saved(snapshot, version)
            if previous is None or previous['binding'] != receipt:
                raise ValueError('current saved summary required for additional context')
            verified = team_dispatch_summary.require_owner_summary(snapshot, version, receipt)
            saved = dict(state='summarized', receipt=receipt, evidence=verified['event']['evidence'])
        else:
            saved = team_dispatch_summary.status(snapshot, version)
        verified_rows = snapshot.execute(
            'SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY subject,seq').fetchall()
    with closing(sqlite3.connect(path.as_uri() + '?mode=rw', uri=True)) as db:
        # Same lock order as prepare_from_round. Commit journal before releasing
        # the project guard so closure or a source edit cannot race consumption.
        db.execute('BEGIN IMMEDIATE')
        with project_closure._transaction(root) as meta, db, team_dispatch_summary.proof_scope(db):
            project_closure.require_open(meta, project)
            if context(root, project)[2] != version:
                raise ValueError('team review inputs changed')
            current_rows = db.execute(
                'SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY subject,seq').fetchall()
            if current_rows != verified_rows:
                raise ValueError('team review evidence changed during preparation')
            if saved['state'] != 'summarized' or saved['receipt'] != receipt:
                raise ValueError('current committed summary required')
            packet = saved['evidence']
            if packet['question'] != question or packet['materials'] != dict(materials, _question=question):
                raise ValueError('summary outside current project scope')
            from .research_role_transport import verify_summary_completion
            chain = chain_budget.project_status(root, project)['chain']
            verify_summary_completion(root, project, version, chain['chain_id'] if chain else None, receipt)
            yield db, saved


def _plan_handler(saved):
    if team_association_handoff.recommended(saved['evidence'], saved['summary']):
        return team_association_handoff.prepare_from_round
    if team_dispatch_summary.admitted_fixed_spec(saved['evidence']):
        return team_description_plan.prepare_from_round
    raise ValueError("no supported plan handoff")


def apply_summary(flow, project, *, expected_version, expected_summary):
    """Record a decision; only an eligible handoff may persist a plan for human review."""
    root = flow.ws.root
    preview = None
    from app.research_lab import team_design_handoff
    with _current(root, project, expected_version, expected_summary) as (db, saved):
        choice = saved["summary"].get("intraday_recipe_ref")
        if choice is not None:
            from . import research_intraday_recipe
            chain = chain_budget.project_status(root, project)["chain"]
            if chain is None:
                raise ValueError("intraday plan requires the current research chain")
            candidate = team_dispatch_summary.intraday_recipes(saved["evidence"]).get(choice)
            if candidate is None:
                raise ValueError("selected method preview no longer matches the summary")
            recipe = research_intraday_recipe.PriceRecipe.model_validate(candidate["recipe"])
            refs = {r["result_ref"] for item in saved["evidence"]["items"] if item["state"] == "returned"
                    for r in item.get("local_read_evidence", []) if r.get("operation") == "minute_window"
                    and r.get("status") == "available"}
            preview = research_intraday_recipe.preview(root, project=project, chain=chain["chain_id"],
                round_number=1, review_version=expected_version, recipe=recipe, allowed_result_refs=refs)
            if preview["preview_hash"] != choice:
                raise ValueError("selected method preview changed; review again")
        decision = team_disposition.record_summary(db, project, expected_version, saved)
        design = team_design_handoff.adopted(saved['evidence'],saved['summary'])
    if design is not None:
        return dict(decision=decision,plan=team_design_handoff.prepare(flow,project,expected_version,expected_summary))
    plan = None
    if preview is not None and decision["action"] == "plan_review_needed":
        # This is a draft for review, not a compiled execution plan or an approval.
        return dict(decision=decision, plan=dict(kind="intraday_review_preview", preview=preview))
    if decision['action'] == 'prepare_plan':
        plan = _plan_handler(saved)(flow, project, expected_version=expected_version, expected_summary=expected_summary)
    return dict(decision=decision, plan=plan)


def prepare_from_round(flow, project, *, expected_version, expected_summary):
    from app.research_lab import team_design_handoff
    with _current(flow.ws.root, project, expected_version, expected_summary) as (_, saved):
        design = team_design_handoff.adopted(saved['evidence'], saved['summary'])
        if design is None:
            prepare = _plan_handler(saved)
    if design is not None:
        return team_design_handoff.prepare(flow, project, expected_version, expected_summary)
    return prepare(flow,project,expected_version=expected_version,expected_summary=expected_summary)


def submit_supplement(root, project, *, expected_version, expected_summary, expected_decision, branch, ref, value):
    """Trusted intake: caller verifies relevance, source and permission for this local branch.
    value is the reviewed replacement material or explicit user answer, never a new goal.
    """
    with _current(root, project, expected_version, expected_summary) as (db, saved):
        return team_disposition.branch_resume(db, project, expected_version, saved,
                    expected_decision=expected_decision, branch=branch, ref=ref, value=value)


def consume_resume(root, project, *, expected_version, expected_summary, expected_decision, branch, expected_resume):
    """Take only the specified branch's local re-review once; not permission to send."""
    if not expected_resume:
        raise ValueError('bound resume receipt required')
    with _current(root, project, expected_version, expected_summary) as (db, saved):
        return team_disposition.branch_resume(db, project, expected_version, saved,
                    expected_decision=expected_decision, branch=branch, expected_resume=expected_resume)
