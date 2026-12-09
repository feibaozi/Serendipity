"""Targeted method review over the existing internal-check journal."""
from contextlib import closing
import sqlite3
from typing import Literal

from app.research_lab import chain_budget, intraday_reads, specialist_rounds, team_dispatch, team_disposition
from app.research_lab.planning import Contract, seal
from . import research_internal_check as checks, research_intraday_recipe as recipes
from . import research_team_round as review, research_team_tools as tools


class Proposal(Contract):
    recipe: recipes.PriceRecipe | None
    reason: str


class Selection(Contract):
    recipe_ref: str | None
    reason: str


class EvidenceFollowup(Contract):
    unresolved: str
    different_approach: str
    decision_use: str


class GapDecision(Contract):
    next_step: Literal["continue_internal", "wait_material", "stop_round"]
    reason: str
    reopen_condition: str | None
    followup: EvidenceFollowup | None


def _refs(evidence):
    return {item["receipt"]["result_ref"] for item in evidence
            if item["receipt"]["operation"] == "minute_window"}


def evidence(db, root, project, version, chain, request, result):
    bound = checks.bound_source_evidence(db, root, project, version, chain, request)
    scope = dict(project=project, chain=chain, round_number=1, review_version=version)
    intent, receipt = intraday_reads.evidence_scope(root, **scope, result_ref=result["result_ref"])
    if receipt != {k: v for k, v in result.items() if k != "cache_hit"}:
        raise ValueError("new method evidence changed")
    if reuse := request.get("reuse_result_ref"):
        if receipt["result_ref"] != reuse:
            raise ValueError("targeted method evidence differs from selection")
        bound = []  # Only the selected sibling receipt is needed for this review.
    return [*bound, dict(scope=tools._wire_intent("data", {"intent": intent}), receipt=receipt)]


def advance(root, project, version, chain, request, send, recover):
    _, _, current, path = review.context(root, project)
    if current != version:
        raise ValueError("changed method review scope")
    subject = checks._subject(project, version, chain, request)
    scope = dict(project=project, chain=chain, round_number=1, review_version=version)
    ledger = chain_budget.project_status(root, project)["chain"]
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        for role, claim_op, result_op in (("internal_recipe", "recipe_claim", "recipe"),
                                          ("internal_recipe_review", "recipe_review_claim", "recipe_review")):
            with db, team_dispatch._write(db):
                rows = specialist_rounds.history(db, subject)
                if len(rows) < 2 or rows[0]["event"] != dict(op="claim", request=request):
                    raise ValueError("unbound method evidence")
                result = rows[1]["event"]["result"]
                if result.get("operation") != "minute_window" or result["status"] != "available":
                    return dict(state="insufficient_evidence", plan=None)
                bound = evidence(db, root, project, version, chain, request, result)
                candidate = next((r["event"]["value"] for r in rows if r["event"]["op"] == "recipe"), None)
                saved = next((r["event"]["value"] for r in rows if r["event"]["op"] == result_op), None)
                if saved is not None:
                    continue
                if role == "internal_recipe_review" and not candidate.get("preview") and not ledger.get("team_authorization"):
                    return dict(state="no_recipe", plan=None, proposal=candidate)
                packet = dict(binding=request["binding"], result_binding=rows[1]["binding"], evidence=bound)
                if role == "internal_recipe_review":
                    packet["candidate"] = candidate
                ticket = seal([subject, role, packet])
                claim = dict(op=claim_op, ticket=ticket, packet=packet)
                previous = next((r["event"] for r in rows if r["event"]["op"] == claim_op), None)
                if previous is not None and previous != claim:
                    raise ValueError("method review claim changed")
                if previous is None:
                    ledger = chain_budget.project_status(root, project)["chain"]
                    if (limit := ledger["limits"]["model_calls"]) is not None and ledger["usage"]["model_calls"] >= limit:
                        return dict(state="awaiting_resources", plan=None)
                    team_disposition._append(db, subject, rows, claim)
            raw = (recover if previous is not None else send)(role, packet, ticket)
            if raw is None:
                return dict(state="needs_reconciliation", plan=None)
            with db, team_dispatch._write(db):
                if review.context(root, project)[2] != version:
                    raise ValueError("changed scope during method review")
                rows = specialist_rounds.history(db, subject)
                if rows[-1]["event"] != claim:
                    raise ValueError("method review is no longer current")
                bound = evidence(db, root, project, version, chain, request, result)
                if role == "internal_recipe":
                    proposal = Proposal.model_validate(raw)
                    if not proposal.reason.strip():
                        raise ValueError("method proposal needs a reason")
                    preview = None if proposal.recipe is None else recipes.preview(
                        root, recipe=proposal.recipe, allowed_result_refs=_refs(bound), **scope)
                    if preview is not None and result["result_ref"] not in recipes.result_refs(proposal.recipe):
                        raise ValueError("method proposal did not use the new evidence")
                    value = dict(preview=preview, reason=proposal.reason)
                elif candidate["preview"] is None:
                    disposition = GapDecision.model_validate(raw)
                    followup = disposition.followup
                    if not disposition.reason.strip() or (disposition.next_step == "continue_internal") != (followup is not None):
                        raise ValueError("missing evidence-gap disposition")
                    if followup is None and not (disposition.reopen_condition or "").strip():
                        raise ValueError("evidence-gap disposition needs a reopen condition")
                    value = disposition.model_dump()
                    if followup is not None:
                        if not all(item.strip() for item in followup.model_dump().values()):
                            raise ValueError("follow-up needs a gap, different approach and decision impact")
                        child = dict(role=request["role"], task_id=request["task_id"], work_id=request["work_id"],
                                     source_task_id=request["source_task_id"], source_work_id=request["source_work_id"],
                                     operation=request["operation"],
                                     limit_index=request["limit_index"], purpose=disposition.reason,
                                     minimum_endpoints=request["minimum_endpoints"], evidence_refs=request["evidence_refs"],
                                     parent_check=request["binding"], remaining_operations=[], followup=followup.model_dump())
                        value["next_request"] = dict(child, binding=seal([ticket, child]))
                else:
                    selected = Selection.model_validate(raw)
                    preview = candidate["preview"]
                    recipe = recipes.PriceRecipe.model_validate(preview["recipe"])
                    if (not selected.reason.strip() or selected.recipe_ref not in (None, preview["preview_hash"])
                            or preview != recipes.preview(root, recipe=recipe, allowed_result_refs=_refs(bound), **scope)):
                        raise ValueError("targeted method selection is not bound")
                    value = selected.model_dump()
                team_disposition._append(db, subject, rows, dict(op=result_op, value=value))
        with db:
            rows = specialist_rounds.history(db, subject)
            selection = rows[-1]["event"]["value"]
            candidate = next(r["event"]["value"] for r in rows if r["event"]["op"] == "recipe")
            if candidate["preview"] is None:
                return dict(state=selection["next_step"], plan=None, proposal=candidate, selection=selection)
            plan = candidate["preview"] if selection["recipe_ref"] else None
        return dict(state="plan_review_needed" if plan else "declined", plan=plan, selection=selection)
