"""Opt-in feedback continuation; not loaded by the production worker lifecycle."""
from contextlib import closing
import json
import sqlite3

from app.research_lab import chain_budget, dialogue, project_closure, team_dispatch
from app.research_lab.model_access import ModelAccess, estimate
from app.research_lab.planning import ResearchWorkspace, canonical, seal
from . import research_feedback_receipts as receipts, research_team_round as review
from .research_role_transport import _Wire


def _non_refs(value):
    if isinstance(value, dict):
        return {k: _non_refs(v) for k, v in value.items() if k != "refs"}
    if isinstance(value, list):
        return [_non_refs(v) for v in value]
    return value


def _lead_contract(stage, visible):
    if stage == "adjudication":
        return {"evidence_ref": [*sorted(visible), None], "reason": "nonempty string"}
    if stage == "review":
        return {"outcome": ["resolved", "unresolved"], "reason": "nonempty string"}
    raise ValueError("not a lead feedback stage")


def _lead_errors(raw, contract):
    if not isinstance(raw, dict):
        return [{"field": "$", "rule": "one JSON object", "allowed": sorted(contract)}]
    errors = []
    if raw.keys() != contract.keys():
        errors.append({"field": "$", "rule": "exact field set", "allowed": sorted(contract)})
    for field, rule in contract.items():
        if field not in raw:
            continue
        value = raw[field]
        if isinstance(rule, list):
            if value not in rule:
                errors.append({"field": field, "rule": "exact value", "allowed": rule})
        elif not isinstance(value, str) or not value.strip():
            errors.append({"field": field, "rule": rule})
    return errors


def _preserves_lead_decision(stage, raw, prior, contract):
    if (not isinstance(raw, dict) or not isinstance(prior, dict)
            or raw.get("reason") != prior.get("reason")):
        return False
    field = "outcome" if stage == "review" else "evidence_ref"
    old, new = prior.get(field), raw.get(field)
    if old == new:
        return True
    return stage == "adjudication" and old not in contract[field] and new is not None


def _repair_response(raw):
    if (isinstance(raw, dict) and raw.keys() == {"action", "reason", "reopen_when"}
            and raw["action"] == "hold"
            and all(isinstance(raw[k], str) and raw[k].strip() for k in ("reason", "reopen_when"))):
        return None, {"reason": raw["reason"], "reopen_when": raw["reopen_when"]}
    return raw, None


def _reassessment(raw, stage, contract):
    if (stage != "adjudication" or not isinstance(raw, dict)
            or raw.keys() != {"action", "evidence_ref", "reason"} or raw["action"] != "reassess"):
        return None
    answer = {k: raw[k] for k in contract}
    return answer if answer["evidence_ref"] is not None and not _lead_errors(answer, contract) else None


def _current(root, scope, stage, *, repair=None):
    project, version, _, _, task_id, role, identifier = receipts._scope(scope)
    _, _, current, path = review.context(root, project)
    if current != version or not path.is_file() or project_closure.status(root, project)["closed"]:
        raise ValueError("stale feedback scope")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        rows = team_dispatch._history(db, version)
        state = team_dispatch._state(rows)
        event = next((e for e in reversed(state.get("feedback", ())) if e["task_id"] == task_id), None)
        if not event or event["identity"] != identifier:
            raise ValueError("changed feedback event")
        task = state["tasks"][task_id]
        if task["role"] != role:
            raise ValueError("feedback role differs from assigned task")
        book = team_dispatch.ws.view(db, state["notebook"])
        visible = {k: book["sources"][k] for k in task["refs"] if k != "_question"}
        query = dict(scope, revision=task.get("revision"), binding=task.get("binding"),
                     work_id=task.get("work_id"), task_state=task["state"],
                     source_binding={k: book["source_versions"][k] for k in {*task["refs"], "_question"}})
        original = None
        body = dict(issue=event["issue"], affected=event["affected"])
        if stage == "adjudication" and event["action"] in ("adjudicate", "replan") and not task.get("revision"):
            body.update(question=book["question"], rejection=event["rejection_reason"],
                        issue_note=event["note"], available_evidence=visible)
            instruction = ("Return one JSON object with only evidence_ref and reason for the affected issue. "
                           "Use a null evidence_ref to stop.")
        elif stage == "specialist" and task.get("revision") and task["state"] in ("dispatched", "returned"):
            if any(book["source_versions"].get(k) != v for k, v in task["revision_sources"].items()):
                raise ValueError("changed revision sources")
            request = team_dispatch._sent(rows, task_id)["request"]
            projected = []
            for message in request["messages"]:
                if message["role"] == "user":
                    content = json.loads(message["content"])
                    content.pop("question_version", None)
                    projected.append(dict(message, content=canonical(content)))
                else:
                    projected.append(message)
            body.update(role_request=projected)
            if event["action"] == "correct":
                original = next((r["event"].get("rejected_reply") for r in reversed(rows)
                    if r["event"]["op"] == "collect" and r["event"]["task_id"] == task_id
                    and r["event"].get("binding") == event["prior_binding"]), None)
                if original is None:
                    raise ValueError("format correction lacks an original rejected answer")
                body.update(original=original, rejection=event["rejection_reason"], allowed_refs=sorted(visible))
                instruction = "Return the role reply schema. Repair only citation keys; preserve substantive content."
            else:
                instruction = "Return the revised role reply in its supplied schema."
        elif stage == "review" and task.get("revision") and task["state"] == "returned":
            if any(book["source_versions"].get(k) != v for k, v in task["revision_sources"].items()):
                raise ValueError("changed revision sources")
            body.update(revision_reply=task["reply"], evidence=visible)
            instruction = ("Return one JSON object with only outcome (resolved or unresolved) and reason "
                           "for this single issue.")
        else:
            raise ValueError("feedback stage is not ready")
        if stage in ("adjudication", "review"):
            body["output_contract"] = _lead_contract(stage, visible)
            instruction += " Use exact values in output_contract; evidence keys are not JSON paths."
            if repair:
                if "source_binding" in repair and repair["source_binding"] != query["source_binding"]:
                    raise ValueError("rejected reply source changed")
                body["rejected_reply"] = repair["rejected_reply"]
                body["rejection_errors"] = repair["errors"]
                body["repair_contract"] = {
                    "hold": {"action": "hold", "reason": "nonempty string", "reopen_when": "nonempty string"},
                }
                instruction = (
                    "Return the corrected JSON object using exactly the fields in output_contract, without a wrapper. "
                    "Keep the existing judgment and reason unchanged. Use exact allowed values, not JSON paths. "
                    "If correction requires a new judgment or evidence, return the hold object instead."
                )
                if stage == "adjudication":
                    body["repair_contract"]["reassess"] = {
                        "action": "reassess", "evidence_ref": "exact key of verified new evidence",
                        "reason": "nonempty reason why the new evidence changes the judgment",
                    }
                    instruction += (" To explicitly change the judgment on verified new evidence, use the reassess "
                                    "object instead. Without verified new evidence, use hold.")
    return path, query, task, original, [dict(role="system", content=instruction),
                                         dict(role="user", content=canonical(body))]


def packet(root, scope, stage, *, repair=None):
    return _current(root, scope, stage, repair=repair)[-1]


def request_key(query, stage, repair=None):
    parts = [*receipts._scope(query), stage, receipts._key(stage, query)]
    return seal(parts if repair is None else [*parts, repair["receipt"]])


def _deliver(root, scope, stage, *, route, grant_id, expected_wire, simulate, repair, release):
    """Use the same ledger and intake for fixed and separately released isolated requests."""
    live = simulate is None
    if live and (not callable(release) or route["endpoint"].rstrip("/") != "https://api.deepseek.com/v1"):
        raise ValueError("isolated official release required")
    path, query, task, original, wire = _current(root, scope, stage, repair=repair)
    if seal(wire) != expected_wire or receipts.read(root, query) is None:
        raise ValueError("changed wire or missing local permit")
    project, version, chain, number, task_id, role, identifier = receipts._scope(scope)
    key = request_key(query, stage, repair)

    def guard(grant):
        if (grant["project_id"] != project or grant["mode"] != ("live" if live else "simulation")
                or grant["external_allowed"] is not live):
            raise ValueError("feedback grant does not match transport")
        if (seal(packet(root, scope, stage, repair=repair)) != expected_wire or
                repair is not None and repair != receipts.rejection(root, query, stage)):
            raise ValueError("feedback changed before reservation")
        if live:
            release(root, query, stage, wire)
        with dialogue.connection(root) as db:
            if db.execute("SELECT 1 FROM chain_model_links WHERE chain_id=? AND request_key=? AND grant_id<>?",
                          (chain, key, grant_id)).fetchone():
                raise ValueError("feedback already reserved on another grant")

    access = ModelAccess(ResearchWorkspace(root), route, live_enabled=live, protocol=_Wire("feedback_" + stage, wire),
                         guard=guard, chain_id=chain, round_number=number)
    result = access.invoke(grant_id, wire, key, simulate=simulate)
    if result["status"] != "returned" or result["budget_breach"]:
        return "transport_held"
    raw = result["understanding"]
    if stage in ("adjudication", "review"):
        contract = json.loads(wire[1]["content"])["output_contract"]
        answer, hold = _repair_response(raw) if repair else (raw, None)
        reassessed = _reassessment(raw, stage, contract) if repair else None
        if hold:
            receipts.record(root, query, stage + "_repair_held", dict(
                sender_role="lead", response=raw, request_key=key, wire_hash=expected_wire,
                prior_receipt=repair["receipt"]))
            with closing(sqlite3.connect(path.as_uri()+"?mode=rw", uri=True)) as db, db:
                team_dispatch.stop_feedback(db, version, task_id, identifier=identifier,
                    reason=f'{hold["reason"]}\nReopen when: {hold["reopen_when"]}',
                    reopen_when=hold["reopen_when"], source_binding=query["source_binding"])
            return "repair_held"
        if reassessed is not None:
            receipts.record(root, query, "adjudication_reassessment", dict(
                sender_role="lead", response=raw, request_key=key, wire_hash=expected_wire,
                prior_receipt=repair["receipt"]))
            # The original adjudication worker, not the transport, verifies new evidence before redispatch.
            answer = reassessed
        errors = _lead_errors(answer, contract)
        if repair and reassessed is None and not _preserves_lead_decision(stage, answer, repair["rejected_reply"], contract):
            errors.append({"field": "$", "rule": "repair cannot change or infer a decision"})
        if errors:
            suffix = "_repair_rejected" if repair else "_rejected"
            receipts.record(root, query, stage + suffix, dict(
                sender_role="lead", rejected_reply=raw, errors=errors, request_key=key,
                wire_hash=expected_wire))
            return "repair_rejected" if repair else "reply_rejected"
        raw = answer
    if stage == "specialist":
        if original is not None and canonical(_non_refs(raw)) != canonical(_non_refs(original)):
            with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db, team_dispatch._write(db):
                state = team_dispatch.collect(db, version, task_id, binding=task["binding"],
                    error="Substantive change during citation repair", rejected_reply=raw)
                team_dispatch.feedback(db, version, task_id, expected_head=state["head"], binding=task["binding"],
                    issue=json.loads(wire[1]["content"])["issue"], kind="delivery_changed",
                    note="Review changed content before adoption")
            return "needs_lead_review"
        payload = dict(binding=task["binding"], reply=raw)
    elif stage == "adjudication":
        payload = raw | dict(feedback=identifier)
    else:
        payload = raw | {k: task[k] for k in ("revision", "binding", "work_id")} | dict(
            issue=json.loads(wire[1]["content"])["issue"])
    receipts.record(root, query, stage, payload)
    return "receipt_recorded"


class FeedbackContinuation:
    """Worker adapter for a single, prebound issue and preflight release."""

    def __init__(self, *, scope, issue, task_id, role, route, approved_by, simulate=None, release=None):
        if (simulate is None) == (release is None):
            raise ValueError("choose exactly one feedback transport")
        if not callable(simulate or release):
            raise ValueError("feedback transport callback required")
        if set(scope) != {"project", "version", "chain_id", "round_number"}:
            raise ValueError("full feedback scope required")
        if release and route["endpoint"].rstrip("/") != "https://api.deepseek.com/v1":
            raise ValueError("isolated official release required")
        self.scope = dict(scope)
        self.issue, self.task_id, self.role = issue, task_id, role
        self.route, self.approved_by, self.simulate, self.release = route, approved_by, simulate, release

    def __call__(self, root, query):
        if (any(query[k] != v for k, v in self.scope.items()) or query["issue"] != self.issue
                or query["task_id"] != self.task_id or query["role"] != self.role):
            return
        project, version, chain, number, task_id, role, identifier = receipts._scope(query)
        live = self.release is not None
        mode = "live" if live else "simulation"
        status = chain_budget.project_status(root, project)["chain"]
        if not status or status["chain_id"] != chain or status["mode"] != mode:
            return
        if query["revision"] and query["task_state"] == "dispatched":
            stage, argument = "specialist", "specialist"
        elif query["revision"] and query["task_state"] == "returned":
            stage, argument = "review", "lead"
        elif query["action"] in ("adjudicate", "replan"):
            stage, argument = "adjudication", "lead"
        else:
            stage = argument = None
        current = receipts.read(root, query)
        if current and argument in current:
            return
        # Claim a local work order; the transport separately reserves its full request.
        reserve = dict(mode=mode, reserve_tokens=1, reserve_cost_micros=0)
        if current is None:
            receipts.record(root, query, "permit", reserve)
        if stage is None:
            return
        repair = receipts.rejection(root, query, stage)
        wire = packet(root, query, stage, repair=repair)
        output = self.route["max_output"] if live else 100
        tokens, cost = estimate(self.route, wire, output, build_messages=list)
        if live:
            self.release(root, query, stage, wire)
        with dialogue.connection(root) as db:
            booked = db.execute("SELECT grant_id FROM chain_model_links WHERE chain_id=? AND request_key=?",
                (chain, request_key(query, stage, repair))).fetchone()
            if not booked and chain_budget.model_capacity_reason(db, chain, dict(
                    project_id=project, mode=mode, reserve_tokens=tokens, reserve_cost_micros=cost), number):
                return
        access = ModelAccess(ResearchWorkspace(root), self.route, protocol=_Wire("feedback_"+stage, wire),
                             chain_id=chain, round_number=number)
        grant = booked["grant_id"] if booked else access.authorize(project, wire, approved_by=self.approved_by,
            max_calls=1, max_tokens=tokens, max_cost_micros=cost, output_tokens=output,
            live_authorized=live, external_allowed=live)
        try:
            result = _deliver(root, query, stage, route=self.route, grant_id=grant, expected_wire=seal(wire),
                              simulate=None if live else lambda *args: self.simulate(stage, *args),
                              repair=repair, release=self.release)
        finally:
            if live:
                access.revoke(grant)
        if result in ("reply_rejected", "repair_held"):
            return True
        if result in ("transport_held", "repair_rejected"):
            path = review.context(root, project)[3]
            with closing(sqlite3.connect(path.as_uri()+"?mode=rw", uri=True)) as db, db:
                team_dispatch.stop_feedback(db, version, task_id, identifier=identifier, reason=result,
                    reopen_when=("Reconcile the recorded attempt before authorizing new work."
                                 if result == "transport_held" else "Fresh verified evidence or review is required."))
