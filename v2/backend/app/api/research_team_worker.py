"""Durable explicit team jobs. Only the lifespan consumer advances them."""
import asyncio
from contextlib import asynccontextmanager, closing, contextmanager
from concurrent.futures import ThreadPoolExecutor
import getpass
import json
from itertools import count
import logging
from pathlib import Path
import sqlite3
from threading import Event, Thread
from typing import Literal

from app.research_lab import chain_budget, dialogue, project_closure, specialist_rounds, team_consultation, team_coordination, team_dispatch, team_dispatch_summary, team_rejection
from app.research_lab.runtime import require_runtime
from app.research_lab.model_channel import configured_route
from app.research_lab.planning import Contract, seal
from app.research_lab.team_execution_errors import PlatformExecutionBlocked
from . import research_role_transport as transport, research_team_actions, research_team_round as review
from .research_role_transport import _Provider, team_provider


def advance_feedback(root, project, version, task_id, feedback_id, *, chain_id, round_number,
                     reservation, confirm_local=False, lead=None, specialist=None, source_binding=None):
    """Advance one journal-bound continuation using supplied local receipts only."""
    _, _, current, path = review.context(root, project)
    if current != version or not path.is_file() or project_closure.status(root, project)["closed"]:
        raise ValueError("team review no longer current")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if review.context(root, project)[2] != version or project_closure.status(root, project)["closed"]:
            raise ValueError("team review no longer current")
        rows = team_dispatch._history(db, version)
        state = team_dispatch._state(rows)
        row = next((r for r in reversed(rows) if r["event"]["op"] == "feedback"
                    and r["event"]["task_id"] == task_id), None)
        if not row or row["event"]["identity"] != feedback_id:
            raise ValueError("stale or unbound feedback")
        event = row["event"]
        job = state["tasks"][task_id]
        role = job["role"]
        if job.get("feedback_stop"):
            return dict(state="feedback_stopped", decision=job["feedback_stop"])
        if source_binding is not None:
            from .research_feedback_receipts import check_sources
            check_sources(db, state, source_binding)
        brief = dict(feedback=feedback_id, issue=event["issue"], task_id=task_id, role=role, reason=event["note"],
                     rejection_reason=event["rejection_reason"],
                     action=event["action"], affected=event["affected"], revision=row["binding"])
        if not confirm_local:
            return dict(state="awaiting_authorization", brief=brief)
        with dialogue.connection(root) as ledger:
            chain_budget.require_binding(ledger, project, chain_id, round_number)
            if chain_id is None:
                return dict(state="awaiting_authorization", brief=brief)
            if (set(reservation) != {"mode", "reserve_tokens", "reserve_cost_micros"} or
                    any(type(reservation[k]) is not int or reservation[k] < 0
                        for k in ("reserve_tokens", "reserve_cost_micros"))):
                raise ValueError("invalid feedback reservation estimate")
            reason = chain_budget.model_capacity_reason(ledger, chain_id,
                dict(reservation, project_id=project), round_number)
        if lead is not None and job.get("revision") is None:
            if lead.keys() != {"feedback", "evidence_ref", "reason"} or lead["feedback"] != feedback_id:
                raise ValueError("unbound lead adjudication")
            if lead["evidence_ref"] is None:
                stopped = team_dispatch.stop_feedback(db, version, task_id, identifier=feedback_id, reason=lead["reason"])
                return dict(state="feedback_stopped", decision=stopped)
            if reason:
                return dict(state="awaiting_resources", reason=reason, brief=brief)
            try:
                revised = team_dispatch.feedback(db, version, task_id, expected_head=state["head"],
                    binding=event["prior_binding"], issue=event["issue"], kind="progress",
                    note=lead["reason"], evidence_ref=lead["evidence_ref"], adjudication=feedback_id)
            except ValueError as exc:
                if str(exc) != "redispatch requires current adjudication and changed evidence":
                    raise
                stopped = team_dispatch.stop_feedback(db, version, task_id, identifier=feedback_id,
                    reason="No verified new evidence supports redispatch.")
                return dict(state="feedback_stopped", decision=stopped)
            return dict(state="lead_recorded", feedback=revised["identity"])
        if job.get("revision") != row["binding"]:
            return dict(state="awaiting_lead", brief=brief)
        if specialist is not None:
            if (job["state"] not in ("dispatched", "returned") or set(specialist) != {"binding", "reply"}
                    or specialist["binding"] != job["binding"]):
                raise ValueError("unbound specialist revision")
            state = team_dispatch.collect(db, version, task_id, **specialist)
            job = state["tasks"][task_id]
        if job["state"] == "returned":
            target = dict(revision=row["binding"], binding=job["binding"], work_id=job["work_id"], issue=event["issue"])
            if lead is None:
                return dict(state="awaiting_targeted_review", brief=brief, target=target, reply=job["reply"])
            if (set(lead) != {*target, "outcome", "reason"} or
                    any(lead[k] != v for k, v in target.items())):
                raise ValueError("unbound targeted lead review")
            recorded = team_dispatch.review_revision(db, version, task_id, **lead)
            return dict(state="targeted_review_recorded", review=recorded)
        if lead is not None:
            raise ValueError("targeted review requires a collected revision")
        if job["state"] == "dispatched":
            return dict(state="awaiting_revision_receipt", brief=brief, binding=job["binding"])
        if job["state"] != "ready":
            return dict(state="awaiting_dependencies", brief=brief)
        if reason:
            return dict(state="awaiting_resources", reason=reason, brief=brief)
        request = team_dispatch.dispatch(db, version, task_id)
        return dict(state="revision_claimed", brief=brief, request=request)


class Job(Contract):
    job_id: str
    project_id: str
    review_version: str
    chain_id: str
    round_number: int
    state: Literal["queued", "running", "waiting", "completed", "blocked", "needs_reconciliation"]
    stage: Literal["begin", "summary", "plan"]
    reason: str
    plan: dict | None
    decision: dict | None


def _path(root, name):
    path = Path(root) / name
    if Path(root).is_symlink() or path.is_symlink():
        raise ValueError("invalid queue location")
    return path


def _queue(root, mode):
    path = _path(root, "team-jobs.sqlite")
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=" + mode, uri=True)
    db.row_factory = sqlite3.Row
    return db


def _rows(root, where, params=()):
    if not _path(root, "team-jobs.sqlite").is_file():
        return []
    with closing(_queue(root, "ro")) as db:
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='jobs'").fetchone():
            return []
        return db.execute("SELECT * FROM jobs WHERE " + where, params).fetchall()


def _public(row):
    return Job(**{**dict(row), **{k: json.loads(row[k]) if row[k] else None for k in ("plan", "decision")}})


def jobs(root, project):
    dialogue.read_dialogue(root, project)
    return [_public(r) for r in _rows(root, "project_id=? ORDER BY rowid DESC", (project,))]


def _technical_expiry(chain):
    return (chain['effective_state'] == 'expired'
            or chain['effective_state'] == 'stopped' and chain.get('reason') == 'expired')


def _continued_model_consent(root, row, chain):
    from app.research_lab import team_model_authorization

    with dialogue.connection(root) as db:
        try:
            return team_model_authorization.current_model_consent(
                db, chain['chain_id'], row['project_id'], row['review_version'], route=configured_route())
        except (KeyError, OSError, ValueError):
            return None


def _binding(root, row, *, allow_expired_owner_receipts=False):
    project, version, chain_id, number = (row[k] for k in ("project_id", "review_version", "chain_id", "round_number"))
    chain = chain_budget.project_status(root, project)["chain"]
    if (number != 1 or row["job_id"] != seal([project, version, chain_id, number])
            or not chain or chain["chain_id"] != chain_id or chain["mode"] != "live"
            or "scope_changed" in chain["resume_blockers"]):
        raise ValueError("changed job authorization")
    if chain["effective_state"] != "active":
        if (not _technical_expiry(chain) or chain["root_project"] != project
                or not chain.get("team_authorization")
                or not (allow_expired_owner_receipts and row["stage"] == "begin"
                        or _continued_model_consent(root, row, chain))):
            raise ValueError("changed job authorization")
    return chain


def _known(root, row, slot, packet):
    chain = _binding(root, row)
    project, version = row["project_id"], row["review_version"]
    # Read capability only: no route, no grant creation, no extra capacity required.
    reader = _Provider(root, project, version, chain["chain_id"], chain["owner"], None, True)
    return reader.known_reply(slot, reader._slot_ticket(slot, packet), packet)


def enqueue(root, project, version, factory):
    require_runtime()
    if review.context(root, project)[2] != version:
        raise ValueError("changed review version")
    with closing(_queue(root, "rwc")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS jobs(job_id TEXT PRIMARY KEY, project_id TEXT NOT NULL,
            review_version TEXT NOT NULL, chain_id TEXT NOT NULL, round_number INTEGER NOT NULL,
            state TEXT NOT NULL, stage TEXT NOT NULL, reason TEXT NOT NULL, plan TEXT, decision TEXT,
            UNIQUE(project_id, review_version))""")
        prior = db.execute("SELECT * FROM jobs WHERE project_id=? AND review_version=?", (project, version)).fetchone()
        if prior:
            return _public(prior)
        provider = factory(confirm_external=True, review_version=version)
        if provider is None or not provider.chain:
            raise ValueError("team release unavailable")
        # The existing team transport reserves round 1 for this review.
        key = seal([project, version, provider.chain, 1])
        db.execute("INSERT INTO jobs VALUES (?,?,?,?,1,'queued','begin','',NULL,NULL)",
                   (key, project, version, provider.chain))
        return _public(db.execute("SELECT * FROM jobs WHERE job_id=?", (key,)).fetchone())


def _require_unreserved_owner_retry(root, row, provider):
    """A technical block may resume only one currently valid, unreserved claim."""
    if row['stage'] != 'begin' or row['reason'] != 'owner_work_transport_unavailable':
        raise ValueError('blocked job is outside the reviewed owner transport recovery')
    from app.research_lab import team_owner_work
    _, _, version, path = review.context(root, row['project_id'])
    with specialist_rounds.read_snapshot(path) as db:
        candidates = team_owner_work.pending(db, version, row['project_id'])
    if len(candidates) != 1 or candidates[0]['state'] != 'claimed' or candidates[0]['packet'] is None:
        raise ValueError('one exact outstanding owner claim required for technical retry')
    candidate = candidates[0]
    with dialogue.connection(root) as ledger:
        if (ledger.execute('SELECT 1 FROM chain_model_links WHERE request_key=?', (candidate['ticket'],)).fetchone()
                or ledger.execute('SELECT 1 FROM model_receipts WHERE request_key=?', (candidate['ticket'],)).fetchone()):
            raise ValueError('reserved owner transport must reconcile its original ticket')
    projected = provider._projected('owner_work', candidate['packet'], claim=candidate['ticket'])
    with dialogue.connection(root) as ledger:
        if not transport._role_ticket_unreserved(ledger, row['project_id'], 'owner_work',
                candidate['ticket'], seal(provider._messages(projected))):
            raise ValueError('owner wire has an existing transport reservation')


def retry_job(root, project, job_id, *, review_version, expected_state_hash, request_id, reason, factory):
    """Explicit operator recovery of the same job; the resident remains its consumer."""
    if (any(not isinstance(value, str) or len(value) != 64
            or any(char not in '0123456789abcdef' for char in value)
            for value in (review_version, expected_state_hash, request_id))
            or not isinstance(reason, str) or not reason.strip() or len(reason) > 2000):
        raise ValueError('exact retry identity, state and repair reason required')
    dialogue.read_dialogue(root, project)
    if project_closure.status(root, project)['closed'] or review.context(root, project)[2] != review_version:
        raise ValueError('current open review required for technical retry')
    request = dict(kind='engineering_job_retry', job_id=job_id, project_id=project,
        review_version=review_version, expected_state_hash=expected_state_hash,
        request_id=request_id, reason=reason, operator=getpass.getuser())
    with closing(_queue(root, 'rw')) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM jobs WHERE job_id=? AND project_id=? AND review_version=?',
            (job_id, project, review_version)).fetchone()
        if row is None:
            raise ValueError('original research job required')
        chain = _binding(root, row, allow_expired_owner_receipts=True)
        if chain['owner'] != getpass.getuser():
            raise PermissionError('local research owner required')
        provider = factory(confirm_external=True, review_version=review_version)
        if provider is None or provider.chain != row['chain_id'] or provider.owner != chain['owner']:
            raise ValueError('current same-chain authorization required')
        db.execute('CREATE TABLE IF NOT EXISTS job_retry_requests(job_id TEXT NOT NULL, request_id TEXT NOT NULL, '
            'request_document TEXT NOT NULL, response_document TEXT NOT NULL, PRIMARY KEY(job_id,request_id))')
        encoded = json.dumps(request, ensure_ascii=False, sort_keys=True)
        prior = db.execute('SELECT request_document,response_document FROM job_retry_requests '
            'WHERE job_id=? AND request_id=?', (job_id, request_id)).fetchone()
        if prior is not None:
            if prior['request_document'] != encoded:
                raise ValueError('conflicting technical retry request')
            return Job.model_validate_json(prior['response_document'])
        if seal(_public(row).model_dump()) != expected_state_hash:
            raise ValueError('unchanged reconciliation job required')
        if row['state'] == 'blocked':
            _require_unreserved_owner_retry(root, row, provider)
        elif row['state'] != 'needs_reconciliation':
            raise ValueError('unchanged reconciliation job required')
        if db.execute("UPDATE jobs SET state='running',reason='' WHERE job_id=? AND state=?",
                      (job_id, row['state'])).rowcount != 1:
            raise ValueError('job state changed during technical retry')
        response = _public(db.execute('SELECT * FROM jobs WHERE job_id=?', (job_id,)).fetchone())
        db.execute('INSERT INTO job_retry_requests VALUES (?,?,?,?)',
            (job_id, request_id, encoded, response.model_dump_json()))
        return response


def _mark(root, row, state, stage, reason="", plan=None, decision=None):
    with closing(_queue(root, "rw")) as db, db:
        db.execute("UPDATE jobs SET state=?,stage=?,reason=?,plan=?,decision=? WHERE job_id=?",
                   (state, stage, reason, json.dumps(plan), json.dumps(decision), row["job_id"]))


def _marker(root, row):
    return project_closure._slot(root, row["project_id"]) / ("job-" + row["job_id"][:24])


@contextmanager
def _job_write(root, row):
    # Held only under the process-owned consumer lock. After a crash the same
    # job adopts its own marker, never an HTTP writer's random UUID marker.
    project = row["project_id"]
    token = _marker(root, row)
    slot = token.parent
    with project_closure._transaction(root) as db:
        project_closure.require_open(db, project)
        project_closure._check_slot(slot)
        slot.mkdir(mode=0o700, exist_ok=True)
        if token.is_symlink():
            raise ValueError("invalid worker marker")
        token.touch(mode=0o600, exist_ok=True)
    try:
        yield
    finally:
        with project_closure._transaction(root):
            project_closure._check_slot(slot)
            token.unlink()
            if not any(slot.iterdir()):
                slot.rmdir()


def _advance(root, row, *, fixed_internal_transport=None, allow_internal_transport=False):
    require_runtime()
    project, version, stage = row["project_id"], row["review_version"], row["stage"]
    running = row["state"] == "running"
    terminal = None
    def mark(state, reason="", plan=None, decision=None):
        nonlocal terminal
        if state == "running":
            _mark(root, row, state, stage, reason)
        else:
            terminal = (state, stage, reason, plan, decision)

    def release(**kwargs):
        p = team_provider(root, project, confirm_external=True, review_version=version, **kwargs)
        if p is None or p.chain != row["chain_id"] or row["round_number"] != 1:
            raise ValueError("frozen team authorization unavailable")
        return p

    try:
        with _job_write(root, row):
            if _interrupted_round(root, row):
                mark('waiting', 'research_round_interrupted')
                return
            chain = _binding(root, row, allow_expired_owner_receipts=True)
            if _technical_expiry(chain) and stage == "begin":
                path, receipts = _expired_owner_receipts(root, row, chain)
                if receipts:
                    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
                        for packet, _, raw in receipts:
                            review._receive_owner_work(db, root, project, version, packet, raw,
                                                       expired_chain_id=chain["chain_id"])
                if _continued_model_consent(root, row, chain) is None:
                    mark("waiting", "team_model_authorization_expired")
                    return
            # Current team consent covers bound internal follow-ups. Older
            # bounded releases retain their explicit transport selection.
            allow_internal_transport = allow_internal_transport or bool(chain.get("team_authorization"))
            if review.context(root, project)[2] != version:
                raise ValueError("changed review version")
            review.recover_role_rejections(root, project, version)
            if running and stage == 'begin':
                _recover_clarification_design(root, row, chain)
                _recover_delivery_assessment(root, row, chain)
            # Read committed evidence before deciding whether a claimed action is safe.
            view = review.panel(root, project, None)
            if view["review_version"] != version or view["state"] == "stale":
                raise ValueError("stale review panel")
            if running and stage == "begin" and any(t["status"] == "dispatched" for t in view["tasks"]):
                _restore_roles(root, row)
                view = review.panel(root, project, None)
                if view["review_version"] != version or view["state"] == "stale":
                    raise ValueError("restored review no longer current")
            if running and stage == "begin" and view["coordinations"]:
                _restore_coordinations(root, row)
                view = review.panel(root, project, None)
            if stage == 'summary':
                mark('needs_reconciliation', 'legacy_summary_intake_pending')
                return
            if running and stage == "plan" and view["state"] != "summarized":
                from app.research_lab import team_dispatch_summary

                path = review.context(root, project)[3]
                with specialist_rounds.read_snapshot(path) as db:
                    previous = team_dispatch_summary._saved(db, version)
                    if previous and (team_dispatch_summary.pending_internal_review(db, version, previous['binding'])
                            or team_dispatch_summary.pending_supplement_review(db, version, previous['binding'])):
                        stage = 'begin'
                        mark('running')
                        return
                mark("needs_reconciliation", "claimed_without_confirmed_result")
                return
            if stage == "begin" and view["state"] != "summarized":
                provider = release()
                mark("running")
                running = True
                view = review.begin(root, project, version, provider,
                                    resume_existing=view['phase'] != 'not_started')
            if _interrupted_round(root, row):
                mark('waiting', 'research_round_interrupted')
                return
            if view.get('execution_errors'):
                for identity, diagnostic in view['execution_errors'].items():
                    _record_wake_diagnostic(root, row, 'execution:' + identity,
                        PlatformExecutionBlocked(diagnostic['code']))
                mark('waiting', 'platform_execution_blocked')
                return
            _resolve_execution_diagnostics(root, row)
            if stage != "plan" and view["state"] != "summarized":
                owners = view.get('owner_works', [])
                if view.get('owner_work_transport_errors'):
                    mark('blocked', 'owner_work_transport_unavailable')
                    return
                if any(item['state'] == 'claimed' for item in owners):
                    mark('needs_reconciliation', 'outstanding_owner_work_receipt')
                    return
                if any(task['status'] == 'dispatched' for task in view['tasks']):
                    mark('needs_reconciliation', 'outstanding_role_receipt')
                    return
                if any(item['state'] in ('rejected', 'no_progress') for item in owners):
                    mark('waiting', 'owner_work_rejected')
                    return
                if any(item['state'] in ('ready', 'waiting', 'paused') for item in owners):
                    mark('waiting', 'owner_work_input_wait')
                    return
                peer_updates = [item for item in view.get('peer_update_reviews', []) if item['continued_by'] is None]
                if view.get('peer_update_transport_errors'):
                    mark('blocked', 'peer_update_review_transport_unavailable')
                    return
                peer_repairs = [item['repair'] for item in peer_updates if item['status'] == 'rejected' and item.get('repair')]
                if any(item['status'] == 'claimed' for item in peer_repairs):
                    mark('needs_reconciliation', 'outstanding_peer_update_repair_receipt')
                    return
                if any(item['status'] in ('hold', 'no_progress') for item in peer_repairs):
                    mark('waiting', 'peer_update_repair_wait')
                    return
                if any(item['status'] == 'claimed' for item in peer_updates):
                    mark('needs_reconciliation', 'outstanding_peer_update_review_receipt')
                    return
                if any(item['status'] == 'rejected' for item in peer_updates):
                    mark('waiting', 'peer_update_review_rejected')
                    return
                if view['state'] == 'awaiting_peer_update_review':
                    mark('waiting', 'peer_update_review_wait')
                    return
                stalled = view.get('stalled_reviews', [])
                if view.get('stalled_transport_errors'):
                    mark('blocked', 'stalled_review_transport_unavailable')
                    return
                stalled_repairs = [item['repair'] for item in stalled if item.get('repair') and item['status'] == 'rejected']
                if any(item['status'] == 'claimed' for item in stalled_repairs):
                    mark('needs_reconciliation', 'outstanding_stalled_review_repair_receipt')
                    return
                if any(item['status'] in ('hold', 'no_progress') for item in stalled_repairs):
                    mark('waiting', 'stalled_review_repair_wait')
                    return
                if any(item['status'] == 'claimed' for item in stalled):
                    mark('needs_reconciliation', 'outstanding_stalled_review_receipt')
                    return
                if any(item['status'] == 'rejected' for item in stalled):
                    mark('waiting', 'stalled_review_rejected')
                    return
                role_repairs = [task['repair'] for task in view['tasks'] if task['status'] == 'failed' and task.get('repair')
                                   and task['repair']['status'] != 'accepted']
                if view.get('role_transport_errors'):
                    mark('blocked', 'role_repair_transport_unavailable')
                    return
                if any(repair['status'] == 'claimed' for repair in role_repairs):
                    mark('needs_reconciliation', 'outstanding_role_repair_receipt')
                    return
                if role_repairs:
                    mark('waiting', 'role_repair_wait')
                    return
                if view.get("coordination_transport_errors"):
                    mark("blocked", "coordination_transport_unavailable")
                    return
                rejected_cases = [case for case in view["coordinations"] if case["state"] == "rejected"]
                if any(case.get("repair") and case["repair"]["status"] == "claimed" for case in rejected_cases):
                    mark("needs_reconciliation", "outstanding_coordination_repair_receipt")
                    return
                if rejected_cases and all(case.get("repair") and case["repair"]["status"] in ("hold", "no_progress")
                                          for case in rejected_cases):
                    mark("waiting", "coordination_repair_wait")
                    return
                if rejected_cases:
                    mark("blocked", "coordination_receipt_rejected")
                    return
                if any(t["status"] == "awaiting_coordination" for t in view["tasks"]):
                    mark("needs_reconciliation", "outstanding_coordination_receipt")
                    return
                if any(t["status"] == "waiting_input" for t in view["tasks"]) and not any(
                        t["status"] == "dispatched" for t in view["tasks"]):
                    mark("waiting", "task_input_wait")
                    return
                if any(t["status"] == "dispatched" for t in view["tasks"]):
                    mark("needs_reconciliation", "outstanding_role_receipt")
                    return
                if view["state"] != "awaiting_summary" or not review._reviewable_terminal(view['tasks']):
                    mark("blocked", "specialist_review_incomplete")
                    return
                mark('waiting', 'summary_owner_input_wait')
                return
            if view["state"] == "summarized":
                stage = "plan"
                running = False
                _binding(root, row)
                mark("running")
                running = True
                result = research_team_actions.apply_summary(dialogue.open_flow(root, configured_route()), project,
                    expected_version=version, expected_summary=view["summary_receipt"])
                plan = result["plan"]
                if result["decision"]["action"] == "internal_check_pending":
                    from . import research_internal_check
                    decision = result["decision"]
                    send, recover, review_recover = fixed_internal_transport, None, None
                    if allow_internal_transport and send is None:
                        def send(request):
                            return release().internal_check(request)

                        def receipt_reader():
                            chain = _binding(root, row)
                            return _Provider(root, project, version, chain["chain_id"],
                                             chain["owner"], None, True)

                        def recover(request):
                            return receipt_reader().internal_check(request, recover_only=True)

                        def review_recover(packet):
                            return receipt_reader().internal_review(packet, recover_only=True)
                    review_send = (lambda packet: release().internal_review(packet)) if allow_internal_transport else None
                    next_request = None
                    history = []
                    turns = count() if _binding(root, row).get("team_authorization") else range(2)
                    for _ in turns:
                        request = next_request or decision["internal_check"]
                        followup = research_internal_check.run(root, project, version, row["chain_id"], decision,
                                                               send, recover=recover, next_request=next_request)
                        step = dict(request=request, **followup)
                        history.append(step)
                        if followup["state"] != "recorded":
                            state = "needs_reconciliation" if followup["state"] == "needs_reconciliation" else "blocked"
                            mark(state, "internal_check_" + followup["state"], decision=dict(decision, checks=history))
                            return
                        if (allow_internal_transport and request.get("minimum_endpoints")
                                and followup["result"].get("status") == "available"):
                            from . import research_internal_recipe

                            outcome = research_internal_recipe.advance(root, project, version, row["chain_id"],
                                request, lambda slot, packet, ticket: release().internal_recipe(slot, packet, ticket),
                                lambda slot, packet, ticket: receipt_reader().internal_recipe(
                                    slot, packet, ticket, recover_only=True))
                            step["method_review"] = outcome
                            if outcome["state"] == "continue_internal":
                                next_request = outcome["selection"]["next_request"]
                                continue
                            decision = dict(decision, checks=history, method_review=outcome)
                            if outcome["plan"] is not None:
                                mark("completed", plan=dict(kind="intraday_review_preview", preview=outcome["plan"],
                                    summary_receipt=view["summary_receipt"]),
                                    decision=dict(decision, action="plan_review_needed"))
                            elif outcome["state"] in ("declined", "no_recipe", "insufficient_evidence", "stop_round", "wait_material"):
                                action = "wait_material" if outcome["state"] == "wait_material" else "round_stopped"
                                mark("completed", decision=dict(decision, action=action))
                            else:
                                state = ("needs_reconciliation" if outcome["state"] == "needs_reconciliation" else "blocked")
                                mark(state, "internal_method_" + outcome["state"], decision=decision)
                            return
                        targeted = research_internal_check.targeted_review(root, project, version, row["chain_id"],
                                                                            request, review_send, recover=review_recover)
                        step["targeted"] = targeted
                        if targeted["state"] != "reviewed":
                            state = "needs_reconciliation" if targeted["state"] == "needs_reconciliation" else "blocked"
                            mark(state, "internal_check_" + targeted["state"], decision=dict(decision, checks=history))
                            return
                        assessment = targeted["review"]
                        next_request = assessment.get("next_request")
                        if next_request is None:
                            proof = targeted.get('review_evidence')
                            if (proof and review_recover is not None
                                    and chain.get('dispatch_policy') in chain_budget.SCOPED_TRIAL_DISPATCH_POLICIES
                                    and research_internal_check.attach_summary_evidence(root, project, version, row['chain_id'],
                                        view['summary_receipt'], proof['review_binding'], recover=review_recover)):
                                stage = 'begin'
                                mark('running')
                                return
                            action = "wait_material" if assessment["next_step"] == "wait_material" else "round_stopped"
                            mark("completed", decision=dict(decision, checks=history, action=action))
                            return
                    mark("blocked", "internal_check_step_limit", decision=dict(decision, checks=history))
                    return
                mark("completed", plan=dict(plan, summary_receipt=view["summary_receipt"]) if plan else None,
                     decision=result["decision"])
            else:
                mark("blocked", "missing_committed_summary")
    except review.RoleReceiptPending:
        pending = review.panel(root, project, None)
        if stage == "summary":
            reason = "outstanding_summary_repair_receipt" if pending.get("summary_repair") else "outstanding_summary_receipt"
        elif any(item['state'] == 'claimed' for item in pending.get('owner_works', [])):
            reason = 'outstanding_owner_work_receipt'
        elif any(task.get("repair") and task["repair"]["status"] == "claimed" for task in pending["tasks"]):
            reason = "outstanding_role_repair_receipt"
        elif any(case.get("repair") and case["repair"]["status"] == "claimed" for case in pending["coordinations"]):
            reason = "outstanding_coordination_repair_receipt"
        else:
            reason = ("outstanding_coordination_receipt" if any(case["state"] == "awaiting_receipt"
                      for case in pending["coordinations"]) else "outstanding_role_receipt")
        mark("needs_reconciliation", reason)
    except PlatformExecutionBlocked as exc:
        _record_wake_diagnostic(root, row, 'execution:job', exc)
        mark('waiting', 'platform_execution_blocked')
    except transport.TeamModelAuthorizationRequired:
        mark('blocked', 'team_model_authorization_required')
    except (transport.LegacyLeadIntakePending, transport.LegacySummaryIntakePending):
        mark('needs_reconciliation', 'legacy_intake_pending')
    except Exception as exc:
        logging.getLogger(__name__).exception("Team job %s stopped", row["job_id"])
        mark("needs_reconciliation" if running else "blocked", type(exc).__name__)
    finally:
        # Leave a discoverable row until this worker's closure marker is gone.
        if terminal and not _marker(root, row).exists():
            _mark(root, row, *terminal)


def _role_claims(db, root, row, question, materials):
    project, version = row["project_id"], row["review_version"]
    rows = team_dispatch._history(db, version)
    for task_id, task in team_dispatch._state(rows)["tasks"].items():
        role = task["role"]
        if task["state"] != "dispatched":
            continue
        packet = team_dispatch._sent(rows, task_id)["request"]
        if role == 'method':
            continue
        try:
            ticket = transport.task_ticket(project, version, packet)
            from . import research_team_tools
            try:
                initial = transport._known_reply(root, project, role, ticket,
                    row['chain_id'])
            except transport.RoleReplyFormatRejected as rejection:
                yield ticket, role, packet, rejection
                continue
            except (KeyError, ValueError, TypeError):
                initial = None
            if isinstance(initial, dict) and set(initial) == {'tool_request'}:
                continue
            raw = _known(root, row, role, packet)
        except (KeyError, ValueError, PlatformExecutionBlocked):
            # A conflicting sibling is not a receipt for this slot or a veto on other slots.
            continue
        if raw is not None:
            if set(raw) == {"tool_request"}:
                continue  # The provider-bound begin path resumes this tool chain, not final receipt intake.
            yield ticket, role, packet, raw


def _method_repair_wake_ticket(root, row, chain_id, claim, head):
    """Wake an SDK repair only when its exact next model step is safe to resume."""
    project, version = row["project_id"], row["review_version"]
    _, _, current, path = review.context(root, project)
    if current != version or not path.is_file():
        return None
    from app.research_lab import method_harness_transport as protocol, team_transport_state
    with specialist_rounds.read_snapshot(path) as db:
        packet = review._method_task_for_repair(db, version, claim)
        history = protocol.history(db, project, version, chain_id, packet)
    requests = [item["event"]["request"] for item in history if item["event"]["op"] == "request"]
    if not requests:
        return seal(["role_repair_ready", version, claim["evidence"]["task_id"], head])
    request = requests[-1]
    ticket, wire = request["ticket"], protocol.wire_packet(request)
    known = transport._known_reply(root, project, "method_harness", ticket, chain_id)
    wake = seal(["method_sdk_repair_resume", version, claim["evidence"]["task_id"], claim["binding"], ticket])
    if known is not None:
        return wake
    with dialogue.connection(root) as ledger:
        status = team_transport_state.classify(ledger, project, ticket, channel='method_harness', chain=chain_id, wire=wire)
    if status['state'] in ('unreserved', 'recovery_ready'):
        return wake
    return None


def _confirmed_tool_tickets(db, root, row):
    """Discover a confirmed tool continuation without granting any send capability."""
    from . import research_team_tools as tools

    project, version = row["project_id"], row["review_version"]
    chain = _binding(root, row)
    reader = _Provider(root, project, version, chain["chain_id"], chain["owner"], None, True)
    rows = team_dispatch._history(db, version)
    for task_id, task in team_dispatch._state(rows)["tasks"].items():
        if task["state"] != "dispatched" or task["role"] not in tools.ALLOWED:
            continue
        sent = team_dispatch._sent(rows, task_id)
        packet = sent["request"]
        if task['role'] == 'method' and review._has_method_sdk(root, project, version, packet):
            from app.research_lab import method_harness_transport
            history = method_harness_transport.history(db, project, version, chain['chain_id'], packet)
            requests = [item['event']['request'] for item in history if item['event']['op'] == 'request']
            if not requests:
                yield seal(['method_sdk_ready', packet['binding']])
            else:
                request = requests[-1]
                wire = method_harness_transport.wire_packet(request)
                known = transport._known_reply(root, project, 'method_harness', request['ticket'],
                    chain['chain_id'], expected_wire_hash=request['wire_hash'])
                if known is not None:
                    yield seal(['method_sdk_resume', packet['binding'], request['ticket'], known])
                else:
                    from app.research_lab import dialogue, team_transport_state
                    with dialogue.connection(root) as ledger:
                        status = team_transport_state.classify(ledger, project, request['ticket'],
                            channel='method_harness', chain=chain['chain_id'], wire=wire)
                    if status['state'] == 'recovery_ready':
                        yield seal(['method_sdk_local_reconciliation', packet['binding'], status['pending_source']])
            continue
        try:
            raw = _known(root, row, task["role"], packet)
            if not isinstance(raw, dict) or set(raw) != {"tool_request"}:
                continue
            history = specialist_rounds.history(db, ["role_local_tools", version, task["role"], packet["binding"]])
            if not history:
                # The initial response is confirmed, but its local tool step
                # has not been started. Resume that same response once.
                yield transport.task_ticket(project, version, packet)
                continue
            if len(history) % 2:
                turn = len(history) // 2
                pending = history[-1]['event']
                effective = pending.get('request', {}).get('intent', {})
                original = pending.get('input_intent', effective)
                operation = effective.get('op')
                is_definition = (task['role'] == 'method' and operation == 'prototype_define'
                                 and set(effective) == {'op', 'definition'} and original == effective)
                is_run = (operation == 'prototype_run'
                          and set(effective) in ({'op', 'prototype'}, {'op', 'prototype', 'method_design'}))
                is_library = operation in ('library_qualify', 'library_register', 'library_batch', 'library_batch_control') and original == effective
                if (pending['op'] != 'request' or not (is_definition or is_run or is_library)
                        or pending.get('binding_error') is not None
                        or pending.get('intent_hash') != seal(original)
                        or ('effective_intent_hash' in pending and pending['effective_intent_hash'] != seal(effective))):
                    continue
                origin_raw = raw
                if turn:
                    consumed = tools.consumed_history(db, version, task_id, packet['binding'], turn - 1)
                    origin_raw = reader.known_tool_reply(task['role'], packet, turn - 1, consumed[-1]['result'])
                if origin_raw != {'tool_request': original}:
                    continue
                if is_library and operation in ('library_batch','library_batch_control'):
                    from app.research_lab import library_batch
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='library_batches'").fetchone():
                        try:
                            from .research_library_batches import handle_wake_token
                            yield handle_wake_token(db,history[-1]['binding'])
                        except library_batch.RepairRequired as error:
                            _record_wake_diagnostic(root,row,'library_batch:'+history[-1]['binding'],error)
                    else:
                        yield seal(['library_batch_start',history[-1]['binding']])
                    continue
                if is_library:
                    yield seal(['library_action_pending', version, task_id, packet['binding'],
                                turn, history[-1]['binding']])
                    continue
                if is_definition:
                    # No execution or external action occurs between request and result.
                    yield seal(['prototype_definition_pending', version, task_id, packet['binding'],
                                turn, pending['intent_hash']])
                    continue
                # Reconstruct only an already published original output. This
                # path has neither process-start nor model-send capability.
                try:
                    result = tools._prototype_result(db, root, project, version, task_id, packet['binding'],
                        turn, effective['prototype'], read_only=True)
                except review.RoleReceiptPending:
                    continue
                yield seal(['prototype_local_result', version, task_id, packet['binding'], turn, result])
                continue
            turn = len(history) // 2 - 1
            consumed = tools.consumed_history(db, version, task_id, packet["binding"], turn)
            if consumed[-1]['request']['intent'].get('op') in ('library_qualify', 'library_register', 'library_batch', 'library_batch_control'):
                # Local commit may precede the author's first continuation call.
                # The immutable result binding gives maintenance one wake only;
                # transport still reconciles any already-paid continuation.
                yield seal(['library_action_result', version, task_id, packet['binding'],
                            turn, history[-1]['binding']])
            if reader.known_tool_reply(task["role"], packet, turn, consumed[-1]["result"]) is not None:
                yield seal(["precompute_team_tool", project, version, task["role"], packet["binding"], turn])
        except transport.RoleReplyFormatRejected as rejection:
            # Original paid tool syntax errors are author work, not a stale
            # source. Intake will verify its exact turn and complete producer.
            yield rejection.ticket
        except (ValueError, KeyError, TypeError):
            # A stale or unknown original ticket is not a receipt wake and
            # cannot suppress confirmed work belonging to another task.
            continue


def _confirmed_coordination_tickets(db, root, row):
    chain = _binding(root, row)
    project, version = row["project_id"], row["review_version"]
    reader = _Provider(root, project, version, chain["chain_id"], chain["owner"], None, True)
    for case_id in team_coordination.pending(db, version):
        record = team_coordination.replay(db, version, case_id)
        packet = record["claim"]
        if packet is None:
            continue
        try:
            ticket = transport.coordination_ticket(project, version, packet)
            if reader.known_coordination(packet, ticket) is not None:
                yield ticket
        except (ValueError, KeyError, TypeError):
            continue


def _expired_owner_receipts(root, row, chain):
    from app.research_lab import team_owner_work

    project, version = row["project_id"], row["review_version"]
    _, _, current, path = transport._scope(root, project)
    if version != current:
        raise ValueError("changed owner review version")
    if not path.is_file():
        return path, []
    reader = _Provider(root, project, version, chain["chain_id"], chain["owner"], None, True)
    receipts = []
    with specialist_rounds.read_snapshot(path) as db:
        for owner in team_owner_work.records(db, version):
            if owner["project"] != project or owner["state"] != "claimed":
                continue
            packet, ticket = owner["claim"], owner["ticket"]
            with dialogue.connection(root) as ledger:
                original = ledger.execute(
                    'SELECT r.result FROM model_receipts r JOIN chain_model_links l '
                    'ON r.grant_id=l.grant_id AND r.request_key=l.request_key '
                    'WHERE l.project_id=? AND l.chain_id=? AND r.request_key=?',
                    (project, chain['chain_id'], ticket)).fetchall()
            if not any(json.loads(value)['status'] == 'returned' for value, in original):
                continue
            try:
                raw = reader.known_owner_work(packet, ticket)
            except (ValueError, KeyError, TypeError):
                continue
            if raw is not None:
                receipts.append((packet, ticket, raw))
    return path, receipts


def _clarification_design_candidates(db, version):
    from app.research_lab import team_owner_work

    if not team_dispatch_summary.pending_user_clarifications(db, version):
        return
    for state in team_owner_work.records(db, version):
        candidate = team_owner_work.revalidatable_clarification(db, version, state)
        if candidate:
            yield state['owner_work_id'], candidate


def _recover_clarification_design(root, row, chain):
    from app.research_lab import team_owner_work

    project, version = row['project_id'], row['review_version']
    _, _, current, path = review.context(root, project)
    if current != version or not path.is_file():
        return
    with specialist_rounds.read_snapshot(path) as db:
        candidate = next(_clarification_design_candidates(db, version), None)
    if candidate is None:
        return
    owner_work_id, step = candidate
    reader = _Provider(root, project, version, chain['chain_id'], chain['owner'], None, True)
    raw = reader.known_owner_work(step['packet'], step['ticket'])
    if raw is None or raw != step['raw']:
        return
    with closing(sqlite3.connect(path.as_uri()+'?mode=rw', uri=True)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        with project_closure._transaction(root) as meta:
            project_closure.require_open(meta, project)
            if review.context(root, project)[2] != version:
                raise ValueError('clarification review changed before revalidation')
            team_owner_work.revalidate_clarification(db, version, owner_work_id,
                step_binding=step['packet']['binding'], verified_raw=raw)
            db.commit()


def _recover_delivery_assessment(root, row, chain):
    """Engineering correction of one exact paid stage judgment; never send."""
    from app.research_lab import team_owner_work, team_transport_state
    from . import research_role_transport as transport

    project, version = row['project_id'], row['review_version']
    _, _, current, path = review.context(root, project)
    if current != version or not path.is_file():
        return None
    with specialist_rounds.read_snapshot(path) as db:
        candidates = [(state, team_owner_work.revalidatable_delivery(db, version, state))
                      for state in team_owner_work.records(db, version)]
        candidates = [(state, step) for state, step in candidates if step is not None]
    if not candidates:
        return None
    if len(candidates) != 1:
        raise ValueError('one current owner delivery correction required')
    state, step = candidates[0]
    current_chain = _binding(root, row)
    if current_chain['chain_id'] != chain['chain_id']:
        raise ValueError('delivery correction changed its original chain')
    reader = _Provider(root, project, version, chain['chain_id'], chain['owner'], None, True)
    raw = reader.known_owner_work(step['packet'], step['ticket'])
    if raw is None or raw != step['raw']:
        raise ValueError('delivery correction requires its exact paid original reply')
    with closing(sqlite3.connect(path.as_uri()+'?mode=rw', uri=True)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        with project_closure._transaction(root) as meta:
            project_closure.require_open(meta, project)
            if review.context(root, project)[2] != version or _binding(root, row)['chain_id'] != chain['chain_id']:
                raise ValueError('delivery correction changed before revalidation')
            actual = team_owner_work.replay(db, version, state['owner_work_id'])
            if actual['head'] != state['head']:
                raise ValueError('delivery correction owner step changed')
            paid_projection = transport._owner_work_projection(db, root, project, version, chain['chain_id'],
                step['packet'], step['ticket'], for_send=False)
            paid_wire = transport._Provider._messages(paid_projection)
            original = team_owner_work.require_known_result(db, version, state['owner_work_id'], step['packet']['binding'])
            if (original['producer']['wire_hash'] != seal(paid_wire)
                    or team_transport_state.classify(meta, project, step['ticket'], channel='owner_work',
                        chain=chain['chain_id'], wire=paid_wire)['state'] != 'known_reply'):
                raise ValueError('delivery correction payment differs from its frozen producer')
            unused = None
            if state['state'] == 'claimed':
                unused = state['claim']['binding']
                projected = transport._owner_work_projection(db, root, project, version, chain['chain_id'],
                    state['claim'], state['ticket'], for_send=True)
                wire_hash = seal(transport._Provider._messages(projected))
                observed = team_transport_state.classify(meta, project, state['ticket'], channel='owner_work',
                                                         chain=chain['chain_id'])
                if (observed['state'] != 'unreserved'
                        or not transport._role_ticket_unreserved(meta, project, 'owner_work', state['ticket'], wire_hash)
                        or meta.execute("SELECT 1 FROM model_grants WHERE json_extract(document,'$.project_id')=? "
                            "AND json_extract(document,'$.purpose')='precompute_team:owner_work' "
                            "AND json_extract(document,'$.packet_hash')=? LIMIT 1", (project, wire_hash)).fetchone()):
                    raise ValueError('delivery correction cannot retire a reserved successor')
            saved = team_owner_work.revalidate_delivery(db, version, state['owner_work_id'],
                step_binding=step['packet']['binding'], verified_raw=raw, unused_claim_binding=unused)
            review._record_round_owner(db, version, project, step['packet'])
            db.commit()
            return saved


def _wake_tickets(root, row):
    project, version = row["project_id"], row["review_version"]
    chain = _binding(root, row, allow_expired_owner_receipts=True)
    from app.research_lab import role_transport_recovery
    role_sources = role_transport_recovery.pending_sources(root,project,version,row['job_id'])
    if role_sources:
        for source in role_sources:
            yield seal(['role_local_transport_recovery_ready',row['job_id'],source])
        return
    from app.research_lab import owner_transport_recovery
    recovery_sources=owner_transport_recovery.pending_sources(root,project,version,row['job_id'])
    if recovery_sources:
        for source in recovery_sources:
            yield seal(['owner_local_transport_recovery_ready',row['job_id'],source])
        return
    if _technical_expiry(chain) and row["stage"] == "begin":
        _, receipts = _expired_owner_receipts(root, row, chain)
        for _, ticket, _ in receipts:
            yield ticket
        consent = _continued_model_consent(root, row, chain)
        if consent is None:
            return
        if row["reason"] == "team_model_authorization_expired":
            yield seal(['team_model_consent_restored', row['job_id'], consent['binding']])
    if row["stage"] == "plan":
        from . import research_internal_wake
        from app.research_lab import team_dispatch_summary

        _, _, current, path = review.context(root, project)
        if current == version and path.is_file():
            with specialist_rounds.read_snapshot(path) as db:
                previous = team_dispatch_summary._saved(db, version)
                if previous and team_dispatch_summary.pending_internal_review(db, version, previous['binding']):
                    yield seal(['internal_review_summary_ready', row['job_id'], previous['binding']])
                    return
        yield from research_internal_wake.tickets(root, row, chain)
        return
    question, materials, current, path = transport._scope(root, project)
    if current != version:
        return
    review.recover_role_rejections(root, project, version)
    view = review.panel(root, project, None)
    if view["review_version"] != version or view["state"] == "stale":
        return
    if row['stage'] == 'begin' and view['phase'] != 'not_started':
        from app.research_lab import team_stalled_review as stalled
        reader = _Provider(root, project, version, chain['chain_id'], chain['owner'], None, True)
        with specialist_rounds.read_snapshot(path) as db:
            from app.research_lab import team_owner_work as owners
            if row['reason'] == 'owner_work_rejected':
                for _, step in _clarification_design_candidates(db, version):
                    yield seal(['clarification_design_revalidation', step['ticket'], step['result_binding']])
            for candidate in owners.pending(db, version, project):
                if candidate['packet'] is None:
                    record = owners.replay(db, version, candidate['owner_work_id'])
                    yield seal(['owner_work_ready', version, candidate['owner_work_id'], candidate['activation'],
                                record['head'] if record else None])
                else:
                    with dialogue.connection(root) as ledger:
                        upgrade=owners.contract_upgrade_candidate(db,root,project,version,candidate['owner_work_id'],ledger)
                    if upgrade is not None:
                        yield seal(['owner_contract_capability_ready',version,candidate['owner_work_id'],upgrade])
                        continue
                    try:
                        confirmed = reader.known_owner_work(candidate['packet'], candidate['ticket'])
                    except transport.RoleReplyFormatRejected:
                        yield candidate['ticket']
                        continue
                    except (ValueError, KeyError, TypeError, PlatformExecutionBlocked):
                        continue
                    if confirmed is not None:
                        yield candidate['ticket']
            for source in stalled.pending_sources(db, version):
                from app.research_lab import team_stalled_work
                if any(item['source']==source for item in team_stalled_work.owner_records(db,version)):
                    continue
                record = stalled.replay(db, version, source)
                if record is not None and record.get('effective_origin')=='owner_work':
                    continue
                if record is not None and record['status'] == 'claimed':
                    try:
                        confirmed = reader.known_stalled_review(record['claim'], record['ticket'])
                    except (ValueError, KeyError, TypeError):
                        continue
                    if confirmed is not None:
                        yield record['ticket']
                        continue
                gate=reader.legacy_stalled_handoff(source)
                if not gate['pending'] and not gate['settled']:
                    yield seal(['stalled_owner_source_ready',version,source,gate['legacy_debt']])
            from app.research_lab import team_peer_update_review as peer_updates
            for source in peer_updates.pending_sources(db, version):
                record = peer_updates.replay(db, version, source)
                if record is not None and record.get('effective_origin')=='owner_work':
                    candidate=peer_updates.candidate(db,version,source,project)
                    if candidate is not None:
                        snapshot=record['source_snapshot']
                        origin=dict(stage='peer_update_review',request_binding=snapshot['event']['episode_binding'])
                        saved_owner=owners.replay(db,version,seal([project,version,origin]))
                        if saved_owner is None or saved_owner['state']=='completed':
                            yield seal(['peer_owner_source_ready',version,candidate])
                    continue
                if record is None or record['status'] == 'accepted':
                    yield seal(['peer_update_review_ready', version, source,
                                team_dispatch.status(db, version)['tasks'][source['task_id']].get('work_id')])
                elif record['status'] == 'claimed':
                    try:
                        confirmed = reader.known_peer_update(record['claim'], record['ticket'])
                    except (ValueError, KeyError, TypeError):
                        continue
                    if confirmed is not None:
                        yield record['ticket']
            for record, family in review._peer_update_repair_families(db, version):
                if family['status'] == 'claimed':
                    try:
                        confirmed = reader.known_peer_update_repair(family['claim'], family['claim_ticket'])
                    except (ValueError, KeyError, TypeError):
                        continue
                    if confirmed is not None:
                        yield family['claim_ticket']
            for record, family in review._stalled_repair_families(db, version):
                if family['status'] == 'claimed':
                    try:
                        confirmed = reader.known_stalled_review_repair(family['claim'], family['claim_ticket'])
                    except (ValueError, KeyError, TypeError):
                        continue
                    if confirmed is not None:
                        yield family['claim_ticket']
    if row["stage"] == "begin" and any(case.get("repair") for case in view["coordinations"]):
        reader = _Provider(root, project, version, chain["chain_id"], chain["owner"], None, True)
        with specialist_rounds.read_snapshot(path) as db:
            for case_id, family in review._coordination_repairs(db, version, team_dispatch.status(db, version)):
                if family["status"] == "claimed":
                    ticket = family["claim_ticket"]
                    try:
                        confirmed = reader.known_coordination_repair(family["claim"], ticket)
                    except (ValueError, KeyError, TypeError):
                        continue  # A stale case cannot suppress another task's wake.
                    if confirmed is not None:
                        yield ticket
    if row["state"] in ("waiting", "needs_reconciliation") and row["stage"] == "begin":
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            team_dispatch.wake_ready(db, version)
            state = team_dispatch.status(db, version)
            from app.research_lab import engineering_transport_reconciliation
            for task in state["tasks"].values():
                source = task.get("transport_reconciliation")
                if task["state"] == "ready" and source is not None:
                    with dialogue.connection(root) as ledger:
                        ledger.execute("BEGIN")
                        verified = engineering_transport_reconciliation.require_record(
                            db, ledger, version, source["binding"])
                    if verified["event"]["chain_id"] != row["chain_id"]:
                        raise ValueError("ready role belongs to another reconciled chain")
            if any(task["state"] == "ready" for task in state["tasks"].values()):
                yield seal(["task_progress_ready", version, state["head"]])
    stage = row["stage"]
    if stage == "begin" and any(task.get("repair") for task in view["tasks"]):
        reader = _Provider(root, project, version, chain["chain_id"], chain["owner"], None, True)
        with specialist_rounds.read_snapshot(path) as db:
            for task_id, family in review._role_repairs(db, project, version, team_dispatch.status(db, version)):
                if family["status"] == "claimed":
                    claim = family["claim"]
                    try:
                        confirmed = reader.known_role_repair(claim["evidence"]["role"], claim, family["claim_ticket"])
                    except (ValueError, KeyError, TypeError):
                        continue
                    if confirmed is not None:
                        yield family["claim_ticket"]
                    elif claim["stage"] == "primary" and claim["evidence"]["role"] == "method":
                        wake = _method_repair_wake_ticket(root, row, chain["chain_id"], claim, family["head"])
                        if wake is not None:
                            yield wake
                    elif reader.role_repair_unreserved(claim["evidence"]["role"], claim,
                                                       family["claim_ticket"]):
                        yield seal(["role_repair_ready", version, task_id, family["head"]])
                elif family["status"] == "rejected":
                    yield seal(["role_repair_ready", version, task_id, family["head"]])
    if stage == "begin" and view["coordinations"]:
        with specialist_rounds.read_snapshot(path) as db:
            yield from _confirmed_coordination_tickets(db, root, row)
            state = team_dispatch.status(db, version)
            if any(task["state"] == "ready" for task in state["tasks"].values()):
                yield seal(["coordination_ready", version, state["head"]])
    if stage == "begin" and any(t["status"] == "dispatched" for t in view["tasks"]):
        with specialist_rounds.read_snapshot(path) as db:
            for ticket, *_ in _role_claims(db, root, row, question, materials):
                yield ticket
            yield from _confirmed_tool_tickets(db, root, row)


def _restore_roles(root, row):
    project, version = row['project_id'], row['review_version']
    question, materials, current, path = transport._scope(root, project)
    if current != version:
        raise ValueError('changed review version')
    chain = _binding(root,row,allow_expired_owner_receipts=True)
    reader = _Provider(root,project,version,chain['chain_id'],chain['owner'],None,True)
    with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db:
        while True:
            with db:
                db.execute('BEGIN IMMEDIATE')
                claim = next(_role_claims(db,root,row,question,materials),None)
                if claim is None:
                    return
                ticket,role,packet,raw = claim
                if isinstance(raw,transport.RoleReplyFormatRejected):
                    db.commit()
                    review._receive_role_json_format(db,root,project,version,reader,packet,raw)
                    continue
                review._receive_project_role(db,root,project,version,role,packet,raw)
                db.commit()


def _restore_coordinations(root, row):
    project, version = row["project_id"], row["review_version"]
    _, _, current, path = transport._scope(root, project)
    if current != version:
        raise ValueError("changed coordination review")
    chain = _binding(root, row)
    reader = _Provider(root, project, version, chain["chain_id"], chain["owner"], None, True)
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        while review._receive_known_coordination_receipt(db, root, project, version, reader):
            pass


def _completed_clarification_tickets(root, row):
    """Follow a confirmed reply from the exact previous completed decision."""
    from app.research_lab import team_dispatch_summary, team_user_clarification

    job = _public(row)
    decision = job.decision or {}
    receipt = decision.get('summary_receipt')
    if not receipt or decision.get('action') not in ('ask_user', 'plan_review_needed'):
        return
    if decision['action'] == 'plan_review_needed' and (job.plan or {}).get('kind') != 'role_design_preview':
        return
    project, version = job.project_id, job.review_version
    if len(version) != 64 or any(letter not in '0123456789abcdef' for letter in version):
        return
    path = _path(root, f'team-review-{version}.sqlite')
    if not path.is_file():
        return
    # Completed jobs without a new answer are polled frequently. This query
    # is only a discovery hint. Replay below proves the marker and its scope.
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        if not db.execute(
                "SELECT 1 FROM specialist_rounds WHERE subject=? "
                "AND json_extract(body,'$.event.op')='user_clarification' LIMIT 1",
                (seal(team_dispatch._subject(version)),)).fetchone():
            return
    chain = _binding(root, row)
    _, _, current, path = transport._scope(root, project)
    if current != version or not path.is_file():
        return
    with specialist_rounds.read_snapshot(path) as db:
        pending = team_dispatch_summary.pending_user_clarifications(db, version)
        if not pending or team_dispatch_summary.status(db, version)['state'] not in (
                'awaiting_summary', 'dispatching', 'awaiting_peer_update_review'):
            return
        for item in pending:
            if item['summary_receipt'] != receipt:
                continue
            scope = team_user_clarification.require_evidence(db, project, version, item['binding'])['scope']
            if (scope['project'], scope['job_id'], scope['chain_id'], scope['review_version'],
                    scope['previous_summary_receipt']) != (project, job.job_id, chain['chain_id'], version, receipt):
                continue
            provider = team_provider(root, project, confirm_external=True, review_version=version)
            if provider is None or provider.chain != chain['chain_id']:
                return
            yield seal(['user_clarification', job.job_id, item['binding'], receipt])


def _completed_supplement_tickets(root, row):
    from app.research_lab import team_supplement, team_supplement_review

    job = _public(row)
    decision = job.decision or {}
    receipt = decision.get('summary_receipt')
    if not receipt or decision.get('action') not in team_supplement.RESUMABLE_ACTIONS:
        return
    project, version = job.project_id, job.review_version
    dialogue.read_dialogue(root, project)
    if project_closure.status(root, project)['closed']:
        return
    chain = _binding(root, row)
    _, _, current, path = review.context(root, project)
    if current != version or not path.is_file():
        return
    with specialist_rounds.read_snapshot(path) as db:
        for permission in team_supplement_review.pending_permissions(db, project, version):
            document = team_supplement.require_permission(db, project, version, permission)['event']['document']
            scope = document['scope']
            if (scope['job_id'], scope['chain_id'], scope['round_number'], scope['previous_summary'], scope['decision'],
                    document['reviewed_by']) != (job.job_id, chain['chain_id'], job.round_number, receipt,
                                               decision.get('binding'), chain['owner']):
                continue
            provider = team_provider(root, project, confirm_external=True, review_version=version)
            if provider is None or provider.chain != chain['chain_id']:
                return
            yield seal(['synthetic_supplement', job.job_id, permission, receipt])


def _completed_contract_tickets(root, row):
    """Discover one permitted contract reassessment, without registering sources or sending."""
    from app.research_lab import team_contract_continuation as continuation

    job = _public(row)
    decision = job.decision or {}
    receipt = decision.get('summary_receipt')
    readonly_stage = (decision.get('action') == 'plan_review_needed'
                      and (job.plan or {}).get('kind') == 'role_design_preview')
    if not receipt or (decision.get('action') not in ('round_stopped', 'wait_material') and not readonly_stage):
        return
    project, version = job.project_id, job.review_version
    if len(version) != 64 or any(letter not in '0123456789abcdef' for letter in version):
        return
    path = _path(root, f'team-review-{version}.sqlite')
    if not path.is_file():
        return
    # An intake marker is only a cheap hint; all identity and permission proofs
    # below use the actual original job, chain, current summary and permit.
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        if not db.execute(
                "SELECT 1 FROM specialist_rounds WHERE subject=? "
                "AND json_extract(body,'$.event.op')='permit_contract_continuation' LIMIT 1",
                (seal(continuation._subject(project, version)),)).fetchone():
            return
    dialogue.read_dialogue(root, project)
    if project_closure.status(root, project)['closed']:
        return
    chain = _binding(root, row)
    _, _, current, path = review.context(root, project)
    if current != version or not path.is_file():
        return
    with specialist_rounds.read_snapshot(path) as db:
        saved = team_dispatch_summary.status(db, version)
        if saved['state'] != 'summarized' or saved['receipt'] != receipt:
            return
        for binding in continuation.pending_permissions(db, project, version):
            permit = continuation.require_authority(db, root, project, version, binding, current=True)
            scope = permit['event']['scope']
            if (scope['project'], scope['review_version'], scope['job_id'], scope['chain_id'],
                    scope['round_number'], scope['previous_summary'], permit['event']['reviewed_by']) != (
                    project, version, job.job_id, chain['chain_id'], job.round_number, receipt, chain['owner']):
                continue
            # The normal provider factory proves current model capacity/consent
            # without authorizing a grant or making a supplier request.
            provider = team_provider(root, project, confirm_external=True, review_version=version)
            if provider is None or provider.chain != chain['chain_id']:
                return
            yield seal(['contract_continuation', job.job_id, binding, receipt])


def _completed_platform_capability_tickets(root, row):
    """Notice installed library facts; never answer the user's pending request."""
    from app.research_lab import team_platform_capability_reassessment as capability
    job=_public(row);receipt=(job.decision or {}).get('summary_receipt')
    if not receipt or (job.decision or {}).get('action')!='ask_user':return
    path=_path(root,'team-review-'+job.review_version+'.sqlite')
    if not path.is_file():return
    with specialist_rounds.read_snapshot(path) as db:
        if not capability.discovery_candidate(db,job.project_id,job.review_version,receipt):return
    _binding(root,row)
    marker=capability.ensure(root,job.project_id,job.review_version,receipt)
    if marker is not None:
        yield seal([capability.OP,job.job_id,marker['binding'],receipt])


def _context_tickets(root, row, kind):
    from app.research_lab import team_context_reassessment as context
    from app.research_lab import team_method_capability_reassessment as capability
    from app.research_lab import team_user_delivery_intent as delivery
    from app.research_lab import team_technical_repair as technical
    job = _public(row)
    receipt = (job.decision or {}).get('summary_receipt')
    pending_intent = (kind == 'user_delivery_intent' and job.stage == 'begin'
                      and job.state in ('running', 'waiting'))
    if not pending_intent and (job.state != 'completed' or job.stage != 'plan' or not receipt):
        return
    project, version = job.project_id, job.review_version
    path = _path(root, f'team-review-{version}.sqlite')
    if not path.is_file():
        return
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        if not db.execute("SELECT 1 FROM specialist_rounds WHERE subject=? "
                "AND json_extract(body,'$.event.op')=? LIMIT 1",
                (seal(team_dispatch._subject(version)), kind)).fetchone():
            return
    chain = _binding(root, row)
    if review.context(root, project)[2] != version:
        return
    with specialist_rounds.read_snapshot(path) as db:
        if pending_intent:
            saved = team_dispatch_summary._saved(db, version)
            if saved is None:
                return
            receipt = saved['binding']
        loaders = dict(context_reassessment=context.pending, technical_repair=technical.pending,
            user_delivery_intent=delivery.pending, method_capability_reassessment=capability.pending)
        if kind not in loaders:
            raise ValueError('unknown completed context source')
        for record in loaders[kind](db, version):
            if record['previous_summary_receipt'] != receipt:
                continue
            if kind != 'context_reassessment':
                actual = [item for item in team_dispatch._history(db, version) if item['binding'] == record['binding']]
                if len(actual) != 1:
                    raise ValueError('context wake has no unique actual source')
                if kind == 'user_delivery_intent':
                    delivery.require_authority(db, root, version, actual[0], current=True)
                elif kind == 'technical_repair':
                    technical.require_authority(db, root, project, version, actual[0], current=True)
                else:
                    capability.require_authority(db, root, project, version, actual[0], current=True)
            provider = team_provider(root, project, confirm_external=True, review_version=version)
            if provider is not None and provider.chain == chain['chain_id']:
                yield seal([kind, job.job_id, record['binding'], receipt])


_WAKE_ERRORS = (FileNotFoundError, PermissionError, ValueError, KeyError, TypeError, sqlite3.Error, PlatformExecutionBlocked)


def _execution_diagnostics(root, row):
    with closing(_queue(root, 'ro')) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='wake_diagnostics'").fetchone():
            return []
        return [dict(item) for item in db.execute(
            "SELECT source,rule FROM wake_diagnostics WHERE job_id=? AND status='active' "
            "AND error_type='PlatformExecutionBlocked' AND source LIKE 'execution:%'", (row['job_id'],))]


def _resolve_execution_diagnostics(root, row):
    for item in _execution_diagnostics(root, row):
        _record_wake_diagnostic(root, row, item['source'])


def _execution_recheck_tickets(root, row):
    """Recheck original claims without sending or inventing a research decision."""
    diagnostics = _execution_diagnostics(root, row)
    if not diagnostics or row['stage'] != 'begin':
        return
    project, version = row['project_id'], row['review_version']
    _, _, current, path = review.context(root, project)
    if current != version:
        return
    chain = _binding(root, row, allow_expired_owner_receipts=True)
    reader = _Provider(root, project, version, chain['chain_id'], chain['owner'], None, True)
    with specialist_rounds.read_snapshot(path) as db, team_dispatch_summary.proof_scope(db):
        state = team_dispatch.status(db, version)
        from app.research_lab import team_owner_work as owners
        owner_records = {record['owner_work_id']:record for record in owners.records(db, version)}
        dispatched = [key for key, task in state['tasks'].items() if task['state'] == 'dispatched']
        history = team_dispatch._history(db, version) if dispatched else ()
        sent_tasks = {key:team_dispatch._sent(history, key) for key in dispatched}
        repair_records = {key:record for key,record in review._role_repairs(db,project,version,state)
                          if record['status'] == 'claimed'}
    for diagnostic in diagnostics:
        identity = diagnostic['source'].removeprefix('execution:')
        targets = list(owner_records) + list(sent_tasks) + list(repair_records) if identity == 'job' else [identity]
        for target in targets:
            try:
                if target in owner_records:
                    record = owner_records[target]
                    if record['state'] != 'claimed':
                        continue
                    packet, ticket = record['claim'], record['ticket']
                    try:
                        raw = reader.known_owner_work(packet, ticket)
                    except transport.RoleReplyFormatRejected as rejection:
                        with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db:
                            review._receive_owner_json_format(db,root,project,version,reader,packet,rejection)
                        yield seal(['platform_owner_format_applied',row['job_id'],ticket])
                        continue
                    if raw is not None:
                        with closing(sqlite3.connect(path.as_uri()+'?mode=rw', uri=True)) as db:
                            review._receive_owner_work(db, root, project, version, packet, raw)
                        yield seal(['platform_owner_applied', row['job_id'], ticket])
                        continue
                    reader._projected('owner_work', packet, ticket)
                    from app.research_lab import team_transport_state
                    with dialogue.connection(root) as ledger:
                        status = team_transport_state.classify(ledger, project, ticket, channel='owner_work', chain=chain['chain_id'])
                    if status['state'] not in ('unreserved','recovery_ready'):
                        continue
                elif target in repair_records:
                    family = repair_records[target]
                    claim, ticket = family['claim'], family['claim_ticket']
                    role = claim['evidence']['role']
                    if role == 'method' and claim['stage'] == 'primary':
                        with specialist_rounds.read_snapshot(path) as db:
                            packet = review._method_task_for_repair(db,version,claim)
                        completed = review.known_method_sdk_completion(root,project,version,chain['chain_id'],packet,
                            repair_claim=claim)
                        if completed is not None:
                            raw, producer = completed
                            with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db:
                                review._receive_role_repair(db,root,project,version,claim,raw,producer=producer)
                            yield seal(['platform_sdk_repair_applied',row['job_id'],ticket])
                            continue
                        wake = _method_repair_wake_ticket(root,row,chain['chain_id'],claim,family['head'])
                        if wake is not None:
                            yield wake
                        continue
                    try:
                        raw = reader.known_role_repair(role,claim,ticket)
                    except transport.RoleReplyFormatRejected as rejection:
                        with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db:
                            review._receive_role_format_rejection(db,root,project,version,reader,claim,rejection)
                        yield seal(['platform_repair_format_applied',row['job_id'],ticket])
                        continue
                    if raw is not None:
                        with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db:
                            review._receive_role_repair(db,root,project,version,claim,raw)
                        yield seal(['platform_repair_applied',row['job_id'],ticket])
                        continue
                    projected = reader._projected('repair_'+role,claim,ticket)
                    with dialogue.connection(root) as ledger:
                        if not transport._role_ticket_unreserved(ledger,project,'repair_'+role,ticket,
                                seal(reader._messages(projected))):
                            continue
                elif target in sent_tasks:
                    sent = sent_tasks[target]
                    packet, role = sent['request'], sent['role']
                    if role == 'method':
                        completed = review.known_method_sdk_completion(root,project,version,chain['chain_id'],packet)
                        if completed is not None:
                            raw, producer = completed
                            with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db:
                                review._receive_project_role(db,root,project,version,role,packet,raw,producer=producer)
                            yield seal(['platform_sdk_delivery_applied',row['job_id'],packet['binding'],producer['ticket']])
                            continue
                        from app.research_lab import method_harness_transport as protocol, team_transport_state
                        with specialist_rounds.read_snapshot(path) as db:
                            requests = [r['event'] for r in protocol.history(db,project,version,chain['chain_id'],packet)
                                        if r['event']['op']=='request']
                        if requests:
                            last = requests[-1]
                            issued, step = last['request'], last['step']
                            ticket = issued['ticket']
                            raw = transport._known_reply(root,project,'method_harness',ticket,chain['chain_id'])
                            if raw is None:
                                with dialogue.connection(root) as ledger:
                                    status = team_transport_state.classify(ledger,project,ticket,channel='method_harness',
                                        chain=chain['chain_id'],wire=protocol.wire_packet(issued))
                                if status['state'] not in ('unreserved','recovery_ready'):
                                    continue
                                reader._projected('method_harness', dict(packet=packet,step=step), ticket)
                        else:
                            reader._projected(role,packet)
                            ticket = transport.task_ticket(project,version,packet)
                    else:
                        ticket = transport.task_ticket(project,version,packet)
                        try:
                            completed = review.known_role_completion(root,project,version,chain['chain_id'],packet)
                        except transport.RoleReplyFormatRejected as rejection:
                            with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db:
                                review._receive_role_json_format(db,root,project,version,reader,packet,rejection)
                            yield seal(['platform_role_format_applied',row['job_id'],ticket])
                            continue
                        if completed is not None:
                            raw, producer = completed
                            with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db:
                                review._receive_project_role(db,root,project,version,role,packet,raw,producer=producer)
                            yield seal(['platform_role_applied',row['job_id'],ticket,
                                        producer['ticket'] if producer else ticket])
                            continue
                        paid = transport._known_reply(root, project, role, ticket, chain['chain_id'])
                        if isinstance(paid, dict) and set(paid) == {'tool_request'}:
                            with specialist_rounds.read_snapshot(path) as db:
                                journal = specialist_rounds.history(db, ['role_local_tools', version, role, packet['binding']])
                            if not journal:
                                yield seal(['platform_unstarted_local_tool', row['job_id'], target, ticket, seal(paid)])
                            elif len(journal) % 2 == 0:
                                turn = len(journal) // 2 - 1
                                slot = 'tool_' + role
                                continuation = seal(['precompute_team_tool', project, version, role, packet['binding'], turn])
                                request = dict(packet=packet, turn=turn, result=journal[-1]['event']['result'])
                                projected = reader._messages(reader._projected(slot, request, continuation))
                                with dialogue.connection(root) as ledger:
                                    unreserved = transport._role_ticket_unreserved(ledger, project, slot, continuation, seal(projected))
                                if unreserved:
                                    yield seal(['platform_unreserved_tool_continuation', row['job_id'], target, continuation])
                            continue
                        wire = reader._messages(reader._projected(role,packet))
                        with dialogue.connection(root) as ledger:
                            if not transport._role_ticket_unreserved(ledger,project,role,ticket,seal(wire)):
                                continue
                else:
                    continue
            except review.RoleReceiptPending:
                continue  # An unknown original transport is never a recheck send permit.
            except PlatformExecutionBlocked as error:
                _record_wake_diagnostic(root,row,'execution:'+target,error)
                continue
            yield seal(['platform_execution_ready',row['job_id'],target,ticket])


def _blocked_owner_contract_tickets(root, row):
    """An obsolete unsent contract can wake its blocked original job once."""
    from app.research_lab import team_owner_work as owners
    project,version=row['project_id'],row['review_version']
    _binding(root,row)
    _,_,current,path=review.context(root,project)
    if current!=version or not path.is_file():return
    with specialist_rounds.read_snapshot(path) as db:
        for candidate in owners.pending(db,version,project):
            if candidate['packet'] is None:continue
            with dialogue.connection(root) as ledger:
                upgrade=owners.contract_upgrade_candidate(db,root,project,version,candidate['owner_work_id'],ledger)
            if upgrade is not None:
                yield seal(['owner_contract_capability_ready',version,candidate['owner_work_id'],upgrade])


def _wake_sources(row):
    if row['state']=='blocked':
        return [('owner_contract',_blocked_owner_contract_tickets)] if (
            row['stage']=='begin' and row['reason']=='owner_work_transport_unavailable') else []
    if row['state'] == 'completed':
        return [('clarification', _completed_clarification_tickets),
                ('supplement', _completed_supplement_tickets),
                ('contract', _completed_contract_tickets),
                ('platform_capability', _completed_platform_capability_tickets),
                *[(kind, lambda root, row, kind=kind: _context_tickets(root, row, kind))
                  for kind in ('context_reassessment', 'technical_repair', 'user_delivery_intent',
                               'method_capability_reassessment')]]
    sources = [('user_delivery_intent', lambda root, row: _context_tickets(root, row, 'user_delivery_intent'))]
    if row['reason'] == 'platform_execution_blocked':
        sources.append(('platform_execution', _execution_recheck_tickets))
    return [*sources, ('pending_receipt', _wake_tickets)]


def _record_wake_diagnostic(root, row, source, error=None):
    """Queue-local operational observation; never a research decision or raw error."""
    if error is None:
        # Successful polling should not take a write lock or create tables.
        with closing(_queue(root, 'ro')) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='wake_diagnostics'").fetchone():
                return
            if not db.execute("SELECT 1 FROM wake_diagnostics WHERE job_id=? AND source=? AND status='active'",
                              (row['job_id'], source)).fetchone():
                return
        with closing(_queue(root, 'rw')) as db, db:
            db.execute("UPDATE wake_diagnostics SET status='resolved' WHERE job_id=? AND source=? AND status='active'",
                       (row['job_id'], source))
        return
    rules = {FileNotFoundError: 'wake_source_missing', PermissionError: 'wake_permission_denied',
             ValueError: 'wake_source_invalid', KeyError: 'wake_source_shape', TypeError: 'wake_source_shape'}
    snapshot = seal(_public(row).model_dump())
    with closing(_queue(root, 'rw')) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute("""CREATE TABLE IF NOT EXISTS wake_diagnostics(
            job_id TEXT NOT NULL, source TEXT NOT NULL, snapshot_hash TEXT NOT NULL,
            status TEXT NOT NULL, error_type TEXT NOT NULL, rule TEXT NOT NULL,
            PRIMARY KEY(job_id,source))""")
        error_type = type(error).__name__
        from app.research_lab.library_batch import RepairRequired as BatchRepairRequired
        rule = (error.code if isinstance(error, (PlatformExecutionBlocked, BatchRepairRequired)) else
                rules.get(type(error), 'wake_source_storage' if isinstance(error, sqlite3.Error) else 'wake_source_invalid'))
        expected = (snapshot, 'active', error_type, rule)
        previous = db.execute('SELECT snapshot_hash,status,error_type,rule FROM wake_diagnostics WHERE job_id=? AND source=?',
                              (row['job_id'], source)).fetchone()
        if previous is None:
            db.execute('INSERT INTO wake_diagnostics VALUES (?,?,?,?,?,?)', (row['job_id'], source, *expected))
        elif tuple(previous) != expected:
            db.execute('UPDATE wake_diagnostics SET snapshot_hash=?,status=?,error_type=?,rule=? WHERE job_id=? AND source=?',
                       (*expected, row['job_id'], source))


def wake_diagnostics(root, project):
    """Read safe operational reasons from the existing queue, including resolutions."""
    dialogue.read_dialogue(root, project)
    if not _path(root, 'team-jobs.sqlite').is_file():
        return []
    with closing(_queue(root, 'ro')) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='wake_diagnostics'").fetchone():
            return []
        result = [dict(row) for row in db.execute("""SELECT d.job_id,d.source,d.snapshot_hash,d.status,d.error_type,d.rule
            FROM wake_diagnostics d JOIN jobs j ON j.job_id=d.job_id WHERE j.project_id=? ORDER BY d.job_id,d.source""", (project,))]
        for item in result:
            if item['error_type'] == 'PlatformExecutionBlocked' and item['rule'] in PlatformExecutionBlocked.CODES:
                item.update(PlatformExecutionBlocked(item['rule']).diagnostic())
        return result


def _apply_wake(root, row, tickets, *, execution_recheck=False):
    """One CAS and dedup transaction for every domain-proved wake source."""
    if execution_recheck and (row['state'] not in ('waiting', 'needs_reconciliation')
            or row['stage'] != 'begin' or row['reason'] != 'platform_execution_blocked'):
        raise ValueError('execution recheck requires its current platform-blocked waiting job')
    tickets = sorted(set(tickets))
    if not tickets:
        return False
    if any(not isinstance(ticket, str) or not ticket for ticket in tickets):
        raise ValueError('wake tickets must have concrete identities')
    with closing(_queue(root, 'rw')) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS receipt_wakes(job_id TEXT,ticket TEXT,PRIMARY KEY(job_id,ticket))')
        # The execution source has just rechecked the current original request.
        # Its old delivery marker cannot permanently veto still-unsent work.
        fresh = tickets if execution_recheck else [ticket for ticket in tickets if not db.execute(
            'SELECT 1 FROM receipt_wakes WHERE job_id=? AND ticket=?', (row['job_id'], ticket)).fetchone()]
        if not fresh:
            return False
        fields = ('job_id','project_id','review_version','chain_id','round_number','state','stage','reason','plan','decision')
        clause = ' AND '.join(field + ' IS ?' for field in fields)
        stage = 'begin' if row['state'] == 'completed' else row['stage']
        changed = db.execute("UPDATE jobs SET state='running',stage=?,reason='' WHERE " + clause,
                             (stage, *[row[field] for field in fields])).rowcount
        if not changed:
            return False
        db.executemany('INSERT OR IGNORE INTO receipt_wakes VALUES (?,?)', [(row['job_id'], ticket) for ticket in fresh])
        return True


def _wake(root):
    changed = False
    for row in _rows(root, "(state IN ('needs_reconciliation','waiting') AND stage IN ('begin','summary','plan')) "
                    "OR (state='completed' AND stage='plan') "
                    "OR (state='blocked' AND stage='begin' AND reason='owner_work_transport_unavailable') ORDER BY rowid"):
        for source, discover in _wake_sources(row):
            try:
                found = list(discover(root, row))
                if any(not isinstance(ticket, str) or not ticket for ticket in found):
                    raise ValueError('wake source returned invalid ticket identities')
            except _WAKE_ERRORS as error:
                _record_wake_diagnostic(root, row, source, error)
                continue
            _record_wake_diagnostic(root, row, source)
            # One proved source is enough to make this job runnable. Other
            # durable events remain available to the coordinator or next poll.
            if found and _apply_wake(root, row, found, execution_recheck=source == 'platform_execution'):
                changed = True
                break
    return changed


def _archive_superseded_receipt(root, row, path, state):
    """A later scheduling decision can release a waiter while its paid ticket is still outstanding."""
    project, version = row["project_id"], row["review_version"]
    candidates = []
    for case_id, case in state["coordinations"].items():
        requester = state["tasks"][case["request"]["task_id"]]
        if case["decision"] is None and (requester["state"] != "awaiting_coordination" or
                                         requester.get("coordination_case") != case_id):
            candidates.append(case_id)
    if not candidates:
        return False
    chain = _binding(root, row, allow_expired_owner_receipts=True)
    reader = _Provider(root, project, version, chain["chain_id"], chain["owner"], None, True)
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        for case_id in candidates:
            record = team_coordination.replay(db, version, case_id)
            original = record["claim"]
            if not record["superseded"] or original is None:
                continue
            if record.get('owner_start') is not None:
                from app.research_lab import team_owner_work
                owner = team_owner_work.replay(db, version, record['owner_start']['owner_work_id'])
                if owner is not None and owner['state'] == 'claimed':
                    raw = reader.known_owner_work(owner['claim'], owner['ticket'])
                    if raw is not None:
                        review._receive_owner_work(db, root, project, version, owner['claim'], raw)
                        return True
                continue
            if record["status"] == "claimed":
                raw = reader.known_coordination(original, transport.coordination_ticket(project, version, original))
                if raw is not None:
                    review._receive_coordination(db, root, project, version, original, raw)
                    return True
            elif record["status"] == "rejected":
                family = team_rejection.replay(db, version, "coordination", original["binding"])
                if family and family["status"] == "claimed":
                    raw = reader.known_coordination_repair(family["claim"], family["claim_ticket"])
                    if raw is not None:
                        review._receive_coordination_repair(db, root, project, version, family["claim"], raw)
                        return True
    return False


def _interrupted_round(root, row):
    from app.research_lab import team_research_rounds

    path = _path(root, 'team-review-' + row['review_version'] + '.sqlite')
    if not path.is_file():
        return None
    with specialist_rounds.journal_read_transaction(path) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
            return None
        published = db.execute("SELECT 1 FROM specialist_rounds WHERE subject=? "
            "AND json_extract(body,'$.event.op')='publish' LIMIT 1",
            (seal(team_research_rounds._subject(row['review_version'], row['project_id'])),)).fetchone()
        if published:
            return team_research_rounds.latest_interruption(db, row['review_version'], row['project_id'])
        with dialogue.connection(root) as metadata:
            record = metadata.execute('SELECT document FROM flow_sessions WHERE project_id=?', (row['project_id'],)).fetchone()
        if record is None or not json.loads(record[0]).get('intent_confirmations'):
            return None
        from app.research_lab import team_owner_work
        return next((state['interruption'] for state in team_owner_work.records(db, row['review_version'])
                     if state['project'] == row['project_id'] and state['state'] == 'interrupted'), None)


def _archive_interrupted_owner_receipts(root, row):
    """Reconcile a stopped or superseded-context job's paid originals without sending."""
    from app.research_lab import team_owner_work, team_research_rounds

    project, version = row['project_id'], row['review_version']
    path = _path(root, 'team-review-' + version + '.sqlite')
    if not path.is_file():
        return False
    with specialist_rounds.journal_read_transaction(path) as current:
        if not current.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
            return False
        published = current.execute("SELECT 1 FROM specialist_rounds WHERE subject=? "
            "AND json_extract(body,'$.event.op')='publish' LIMIT 1",
            (seal(team_research_rounds._subject(version, project)),)).fetchone()
        if published:
            if team_research_rounds.latest_interruption(current, version, project) is None:
                return False
        else:
            with dialogue.connection(root) as metadata:
                record = metadata.execute('SELECT document FROM flow_sessions WHERE project_id=?', (project,)).fetchone()
            if record is None or not json.loads(record[0]).get('intent_confirmations'):
                return False
    with specialist_rounds.read_snapshot(path) as snapshot, team_dispatch_summary.proof_scope(snapshot):
        if not snapshot.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
            return False
        saved = list(team_research_rounds.rounds(snapshot, version, project).values())
        if saved and not saved[-1]['interruption']:
            return False
        if not any(state['state'] == 'claimed' and
                   transport.interrupted_owner_receipt(snapshot, root, project, version, state['claim']) is not None
                   for state in team_owner_work.records(snapshot, version)):
            return False
    with closing(sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, timeout=0)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
            return False
        with db:
            db.execute('BEGIN IMMEDIATE')
            saved = list(team_research_rounds.rounds(db, version, project).values())
            if saved and not saved[-1]['interruption']:
                return False
            if not saved:
                with dialogue.connection(root) as metadata:
                    record = metadata.execute('SELECT document FROM flow_sessions WHERE project_id=?', (project,)).fetchone()
                if record is None or not json.loads(record[0]).get('intent_confirmations'):
                    return False
            for state in team_owner_work.records(db, version):
                if state['state'] != 'claimed':
                    continue
                packet = state['claim']
                original = transport.interrupted_owner_receipt(db, root, project, version, packet)
                if original is None:
                    continue
                raw, disposition, source = original
                with dialogue.connection(root) as metadata:
                    metadata.execute('BEGIN')
                    team_owner_work.archive_interrupted_receipt(db, version, state['owner_work_id'], packet['binding'],
                        raw=raw, producer=dict(slot='owner_work', ticket=disposition['ticket'],
                                              wire_hash=disposition['wire_hash']), disposition=disposition,
                        source=source, metadata=metadata)
                team_research_rounds.record_late_owner_reply(db, version, project,
                    state['owner_work_id'], packet['binding'])
                return True
    return False


def _archive_interrupted_role_receipts(root, row):
    """Collect only already completed original replies into their interrupted round."""
    from app.research_lab import team_research_rounds

    project, version = row['project_id'], row['review_version']
    path = _path(root, 'team-review-' + version + '.sqlite')
    if not path.is_file():
        return False
    with specialist_rounds.journal_read_transaction(path) as current:
        if not current.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
            return False
        if team_research_rounds.latest_interruption(current, version, project) is None:
            return False
    with specialist_rounds.read_snapshot(path) as snapshot, team_dispatch_summary.proof_scope(snapshot):
        if not snapshot.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
            return False
        saved = list(team_research_rounds.rounds(snapshot, version, project).values())
        if not saved or saved[-1]['interruption'] is None:
            return False
        rows = team_dispatch._history(snapshot, version)
        state = team_dispatch._state(rows)
        if not any(task['state'] == 'dispatched' and
                   transport.known_role_completion(snapshot, root, project, version, row['chain_id'],
                       team_dispatch._sent(rows, task_id)['request']) is not None
                   for task_id, task in state['tasks'].items()):
            return False
    with closing(sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, timeout=0)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
            return False
        with db:
            db.execute('BEGIN IMMEDIATE')
            saved = list(team_research_rounds.rounds(db, version, project).values())
            if not saved or saved[-1]['interruption'] is None:
                return False
            rows = team_dispatch._history(db, version)
            state = team_dispatch._state(rows)
            for task_id, task in state['tasks'].items():
                if task['state'] != 'dispatched':
                    continue
                packet = team_dispatch._sent(rows, task_id)['request']
                completed = transport.known_role_completion(db, root, project, version, row['chain_id'], packet)
                if completed is None:
                    continue
                raw, producer = completed
                review._receive_project_role(db, root, project, version, task['role'], packet, raw, producer=producer)
                return True
    return False


def _maintain_journals(root, local_inbox, fixed_transport=None):
    require_runtime()
    """Discover local feedback and late coordination receipts in the same scan."""
    for job in _rows(root, "1=1 ORDER BY rowid"):
        project, version = job["project_id"], job["review_version"]
        try:
            from app.research_lab.team_round_interruptions import reconcile
            if reconcile(root, project):
                return True
            if _archive_interrupted_owner_receipts(root, job):
                return True
            if _archive_interrupted_role_receipts(root, job):
                return True
            if _interrupted_round(root, job):
                if (job['state'], job['reason']) != ('waiting', 'research_round_interrupted'):
                    _mark(root, job, 'waiting', job['stage'], 'research_round_interrupted')
                    return True
                continue
            _, _, current, path = review.context(root, project)
            if current != version or not path.is_file():
                continue
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                rows = team_dispatch._history(db, version)
            operations = {r["event"]["op"] for r in rows}
            if not operations.intersection(("feedback","coordination_request")):
                continue
            state = team_dispatch._state(rows)
            if _archive_superseded_receipt(root, job, path, state):
                return True
            if "feedback" not in operations:
                continue
        except (FileNotFoundError, PermissionError, ValueError, sqlite3.Error):
            continue
        latest = {}
        for row in state["feedback"]:
            latest[row["task_id"]] = row
        for task_id, event in latest.items():
            task = state["tasks"][task_id]
            if task.get("feedback_review") or task.get("feedback_stop"):
                continue
            query = dict(project=project, version=version, chain_id=job["chain_id"],
                         round_number=job["round_number"], task_id=task_id, role=task["role"], feedback=event["identity"],
                         issue=event["issue"], rejection_reason=event["rejection_reason"],
                         note=event["note"], affected=event["affected"], action=event["action"],
                         revision=task.get("revision"), binding=task.get("binding"),
                         work_id=task.get("work_id"), task_state=task["state"])
            try:
                if fixed_transport is not None and fixed_transport(root, query):
                    return True
                supplied = local_inbox(query)
                if supplied is None:
                    continue
                result = advance_feedback(root, project, version, task_id, event["identity"],
                    chain_id=job["chain_id"], round_number=job["round_number"], **supplied)
                if result["state"] in ("revision_claimed", "lead_recorded", "targeted_review_recorded", "feedback_stopped"):
                    return True
                if result["state"] == "awaiting_targeted_review" and task["state"] == "dispatched":
                    return True
            except (FileNotFoundError, PermissionError, ValueError, sqlite3.Error):
                # A stale or denied receipt cannot block another role's wake.
                continue
    return False


@contextmanager
def _consumer_lock(root, name):
    # SQLite owns the lock until this process releases it or exits.
    with closing(sqlite3.connect(_path(root, name), timeout=0)) as db:
        try:
            db.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode == sqlite3.SQLITE_BUSY:
                yield False
                return
            raise
        yield True


def _consume_job(root, job_id, *, fixed_internal_transport=None, allow_internal_transport=False):
    require_runtime()
    if not _rows(root, "job_id=? AND state IN ('queued','running')", (job_id,)):
        return False
    name = "team-worker-job-" + seal(job_id) + ".sqlite"
    with _consumer_lock(root, name) as acquired:
        if not acquired:
            return False
        # Another coordinator may have completed this row since discovery.
        rows = _rows(root, "job_id=? AND state IN ('queued','running')", (job_id,))
        if not rows:
            return False
        from .research_library_batches import advance_job_batches, defer_inline_stage
        advance_job_batches(root, rows[0])
        # The same job still receives its ordinary independent-role turn.
        # Its pending batch accepts only facts here; no second stage or model per part.
        with defer_inline_stage():
            _advance(root, rows[0], fixed_internal_transport=fixed_internal_transport,
                     allow_internal_transport=allow_internal_transport)
        return True


def _maintain(root, *, local_feedback_inbox=None, fixed_feedback_transport=None, state=None):
    require_runtime()
    from . import research_feedback_receipts, research_team_alignment, research_team_inbox

    with _consumer_lock(root, "team-worker-maintenance-lock.sqlite") as acquired:
        if not acquired:
            return False
        worked = _maintain_journals(root, local_feedback_inbox or
            (lambda query: research_feedback_receipts.read(root, query)), fixed_feedback_transport)
        worked = _wake(root) or worked
        if state is not None:
            aligned = research_team_alignment.consume_one(root,
                local_review=getattr(state, "local_team_reviewer", None))
            woke = research_team_inbox.consume_wake(root, local_review=getattr(state, "local_team_reviewer", None),
                challenge_index=getattr(state, "local_team_challenge_index", None))
            worked = aligned or woke or worked
        from app.research_lab import team_followup_handoff
        worked = team_followup_handoff.reconcile(root) or worked
        return worked


def consume_one(root, *, local_feedback_inbox=None, fixed_feedback_transport=None, fixed_internal_transport=None,
                allow_internal_transport=False, job_id=None):
    """Advance one unoccupied job; an explicit job never performs global maintenance."""
    require_runtime()
    if job_id is not None:
        return _consume_job(root, job_id, fixed_internal_transport=fixed_internal_transport,
                            allow_internal_transport=allow_internal_transport)
    if not _rows(root, "1=1 LIMIT 1"):
        return False
    for row in _rows(root, "state IN ('queued','running') ORDER BY rowid"):
        if _consume_job(root, row["job_id"], fixed_internal_transport=fixed_internal_transport,
                        allow_internal_transport=allow_internal_transport):
            return True
    worked = _maintain(root, local_feedback_inbox=local_feedback_inbox,
                       fixed_feedback_transport=fixed_feedback_transport)
    if worked:
        for row in _rows(root, "state IN ('queued','running') ORDER BY rowid"):
            if _consume_job(root, row["job_id"], fixed_internal_transport=fixed_internal_transport,
                            allow_internal_transport=allow_internal_transport):
                return True
    return worked


def run_team_worker(root, state, stop):
    """One coordinator per job, with independent maintenance and bounded execution slots."""
    require_runtime()
    logger = logging.getLogger(__name__)
    active = {}
    maintenance = None
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="team-job") as jobs, ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="team-maintenance") as upkeep:
        while not stop.is_set():
            skipped = set()
            for identifier, future in list(active.items()):
                if future.done():
                    del active[identifier]
                    try:
                        if not future.result():
                            skipped.add(identifier)
                    except Exception:
                        skipped.add(identifier)
                        logger.exception("Team job coordinator failed")
            if maintenance is not None and maintenance.done():
                try:
                    maintenance.result()
                except Exception:
                    logger.exception("Team maintenance failed")
                maintenance = None
            try:
                for row in _rows(root, "state IN ('queued','running') ORDER BY rowid"):
                    identifier = row["job_id"]
                    if len(active) == 4:
                        break
                    if identifier not in active and identifier not in skipped:
                        active[identifier] = jobs.submit(consume_one, root, job_id=identifier)
                if maintenance is None:
                    maintenance = upkeep.submit(_maintain, root,
                        local_feedback_inbox=getattr(state, "local_team_feedback_inbox", None), state=state)
            except Exception:
                logger.exception("Team queue discovery failed")
            stop.wait(.1)


@asynccontextmanager
async def lifespan(app):
    from . import research_lab, research_result_transport
    stop = Event()
    worker = Thread(target=run_team_worker, args=(research_lab.WORKSPACE_ROOT, getattr(app, "state", None), stop),
                    name="team-review-worker")
    def run_result_reviews():
        while not stop.is_set():
            try:
                if research_result_transport.consume_one(research_lab.WORKSPACE_ROOT):
                    continue
            except Exception:
                logging.getLogger(__name__).exception("Result review discovery failed")
            stop.wait(1)

    result_worker = Thread(target=run_result_reviews, name="result-review-worker")
    worker.start()
    result_worker.start()
    try:
        yield
    finally:
        stop.set()
        await asyncio.gather(asyncio.to_thread(worker.join), asyncio.to_thread(result_worker.join))
