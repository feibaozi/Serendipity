"""One bound post-summary local check in the existing review journal."""
from contextlib import closing
from datetime import datetime, time
from datetime import date
import json
import sqlite3
from typing import Annotated, Literal

from pydantic import Field, ValidationError, field_validator, model_validator

from app.research_lab import chain_budget, intraday_reads, specialist_rounds, team_dispatch, team_dispatch_summary, team_disposition
from app.research_lab.planning import Contract, canonical, seal
from app.research_lab.catalogue_profile import Profile as CatalogueProfile
from . import research_team_round as review, research_team_tools as tools


class TargetedReview(Contract):
    evidence_ref: str
    next_step: Literal["continue_internal", "wait_material", "stop_round"]
    reason: str
    unresolved: str
    next_operation: Literal["lookup_industry_index", "members", "minute_window", "trade_window", "trade_candidates",
                            "listing_lookup"] | None = None


class Lookup(Contract):
    op: Literal["lookup_industry_index"]
    query: str = Field(min_length=1, max_length=64)


class Members(Contract):
    op: Literal["members"]
    day: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    industry: str = Field(pattern=r"^[0-9]{6}\.SI$")


class MinuteWindow(Contract):
    op: Literal["minute_window"]
    table: Literal["index_minutes", "stock_minutes"]
    day: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    start: str = Field(pattern=r"^[0-9]{2}:[0-9]{2}$")
    end: str = Field(pattern=r"^[0-9]{2}:[0-9]{2}$")
    symbols: list[str] = Field(min_length=1, max_length=64)


class TradeWindow(Contract):
    op: Literal["trade_window"]
    day: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    start: str = Field(pattern=r"^[0-9]{2}:[0-9]{2}$")
    end: str = Field(pattern=r"^[0-9]{2}:[0-9]{2}$")
    codes: list[str] = Field(min_length=1, max_length=64)


class TradeCandidates(Contract):
    op: Literal["trade_candidates"]
    day: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    start: str = Field(pattern=r"^[0-9]{2}:[0-9]{2}$")
    end: str = Field(pattern=r"^[0-9]{2}:[0-9]{2}$")


class ListingLookup(Contract):
    op: Literal["listing_lookup"]
    day: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    code: str = Field(pattern=r"^[0-9]{6}$")


class Defer(Contract):
    op: Literal["defer"]


class CatalogueDiscover(Contract):
    op: Literal['catalogue_discover']


class LibraryMetadata(Contract):
    op: Literal['library_metadata']
    candidate_id: str | None = Field(default=None, pattern=r'^library_[a-f0-9]{64}$')
    query: str | None = Field(default=None, max_length=160)
    group: str | None = Field(default=None, max_length=128)
    frequency: str | None = Field(default=None, max_length=128)
    series: str | None = Field(default=None, max_length=200)
    update_frequency: str | None = Field(default=None, max_length=128)
    coverage_start: str | None = Field(default=None, pattern=r'^\d{4}-\d{2}-\d{2}$')
    coverage_end: str | None = Field(default=None, pattern=r'^\d{4}-\d{2}-\d{2}$')
    limit: int = Field(default=10, ge=1, le=20)
    offset: int = Field(default=0, ge=0, le=10000)

    @model_validator(mode='after')
    def one_search_mode(self):
        filters=(self.query,self.group,self.frequency,self.series,self.update_frequency,self.coverage_start,self.coverage_end)
        if self.candidate_id is not None and any(value is not None for value in filters):
            raise ValueError('candidate detail cannot be combined with catalogue search')
        if self.coverage_start and self.coverage_end and self.coverage_start > self.coverage_end:
            raise ValueError('coverage date range is reversed')
        for value in (self.coverage_start,self.coverage_end):
            if value is not None and date.fromisoformat(value).isoformat()!=value:
                raise ValueError('coverage date filter is invalid')
        return self


from app.research_lab.library_qualification import Qualification as LibraryQualify
from app.research_lab.library_key_diagnostics import KeyDiagnostics
from app.research_lab.library_batch import Batch as LibraryBatch, Control as LibraryBatchControl


class LibraryRegister(Contract):
    op: Literal['library_register']
    qualification_ref: str = Field(pattern=r'^tool:[a-f0-9]{64}$')
    reason: str = Field(min_length=1,max_length=2000,pattern=r'\S')

    @field_validator('reason')
    @classmethod
    def safe_reason(cls,value):
        from app.research_lab.team_alignment import IntentOpinion
        return IntentOpinion.intent_value(value)


class CatalogueInspect(Contract):
    op: Literal['catalogue_inspect']
    dataset_id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,200}$')


class CatalogueAdopt(Contract):
    op: Literal['catalogue_adopt']
    inspect_refs: list[Annotated[str, Field(pattern=r'^tool:[a-f0-9]{64}$')]] = Field(min_length=1, max_length=64)
    reason: str = Field(min_length=1, max_length=2000, pattern=r'\S')


_INTENTS = {"lookup_industry_index": Lookup, "members": Members, "minute_window": MinuteWindow,
            "trade_window": TradeWindow, "trade_candidates": TradeCandidates, "listing_lookup": ListingLookup,
            'catalogue_discover': CatalogueDiscover, 'catalogue_inspect': CatalogueInspect,
            'catalogue_adopt': CatalogueAdopt, 'catalogue_profile': CatalogueProfile,
            'library_metadata': LibraryMetadata, 'library_qualify': LibraryQualify,
            'library_register': LibraryRegister, 'library_key_diagnostics': KeyDiagnostics, 'library_batch': LibraryBatch, 'library_batch_control': LibraryBatchControl}


def response_schema(operation):
    return {"anyOf": [operation_schema(operation), Defer.model_json_schema()]}


def operation_schema(operation):
    return _INTENTS[operation].model_json_schema()


def validate_role_operation(intent, allowed):
    op = intent.get("op")
    if not isinstance(op, str):
        return dict(status="rejected", code="response_format", reason="Expected a flat tool operation with op.")
    if op not in allowed:
        return dict(status="rejected", code="operation_out_of_scope", reason="Tool operation is not authorised.")
    if op in _INTENTS:
        _, error = decode_response(intent, op)
        return error
    return None


def decode_response(response, operation):
    if not isinstance(response, dict) or not isinstance(response.get("op"), str):
        return None, dict(status="rejected", code="response_format", reason="Expected one flat operation object.")
    op = response["op"]
    if op not in (operation, "defer"):
        return None, dict(status="rejected", code="operation_out_of_scope",
                          reason="The requested operation was not authorised for this work.")
    try:
        intent = (_INTENTS[operation] if op == operation else Defer).model_validate(response)
    except ValidationError:
        return None, dict(status="rejected", code="response_format", reason="Missing or invalid operation fields.")
    if op == "defer":
        return None, dict(status="deferred", reason="Role did not identify parameters it could substantiate.")
    return intent.model_dump(), None


def _subject(project, version, chain, request):
    return ["team_internal_check", project, version, chain, request["binding"]]


def successor_evidence(db, project, version, chain, request):
    parent = specialist_rounds.history(db, ["team_internal_check", project, version, chain, request["parent_check"]])
    if len(parent) >= 4:
        event = parent[-1]["event"]
        decision = {"review": "review", "recipe_review": "value"}.get(event["op"])
        if decision and event[decision].get("next_request") == request:
            return parent[1]["event"]["result"]
    raise ValueError("unbound successor check")


def _current_result(root, project, version, chain, result):
    tools.require_current_result(root, dict(project=project, chain=chain, round_number=1,
                                           review_version=version), result)


def bound_source_evidence(db, root, project, version, chain, request):
    saved = team_dispatch_summary.status(db, version)
    if saved["state"] != "summarized":
        raise ValueError("internal check has no committed evidence")
    item = next((i for i in saved["evidence"]["items"] if i["task_id"] == request["task_id"]
                 and i["role"] == "data" and i["state"] == "returned"
                 and i["work_id"] == request["work_id"]), None)
    if item is None:
        raise ValueError("source evidence belongs to a different data work")
    receipts = {r["result_ref"]: r for r in item.get("local_read_evidence", ())
                if r.get("status") == "available" and "result_ref" in r}
    refs = request["evidence_refs"]
    if len(refs) > 4 or len(set(refs)) != len(refs) or set(refs) != receipts.keys():
        raise ValueError("internal check has changed evidence references")
    evidence = []
    for ref in refs:
        intent, current = intraday_reads.evidence_scope(root, project=project, chain=chain, round_number=1,
                                                       review_version=version, result_ref=ref)
        if current != {k: v for k, v in receipts[ref].items() if k != "cache_hit"}:
            raise ValueError("internal-check source receipt changed")
        evidence.append(dict(scope=tools._wire_intent("data", {"intent": intent}), receipt=current))
    return evidence


def _targeted_packet(request, result_row):
    if result_row['event'].get('op') != 'result':
        raise ValueError('targeted review requires its exact result row')
    result = result_row['event']['result']
    remaining = request['remaining_operations'] if result.get('status') in ('matched', 'unique', 'available') else []
    return dict(binding=request['binding'], evidence_ref=result_row['binding'], result=result, remaining_operations=remaining)


def _targeted_decision(request, packet, received):
    available = packet['remaining_operations']
    if (received.evidence_ref != packet['evidence_ref'] or not received.reason.strip() or not received.unresolved.strip()
            or (received.next_step == 'continue_internal' and received.next_operation not in available)
            or (received.next_step != 'continue_internal' and received.next_operation is not None)):
        raise ValueError('targeted review is not supported by the bound result')
    reply = received.model_dump()
    decision = dict(reply, binding=seal([packet, reply]), authorized_to_execute=False)
    if received.next_step == 'continue_internal':
        child = dict(role=request['role'], task_id=request['task_id'], work_id=request['work_id'],
            source_task_id=request['source_task_id'], source_work_id=request['source_work_id'], operation=received.next_operation,
            limit_index=request['limit_index'], purpose=received.unresolved, evidence_refs=request['evidence_refs'],
            parent_check=request['binding'], remaining_operations=[])
        decision['next_request'] = dict(child, binding=seal([decision['binding'], child]))
    return decision


def _recorded_targeted_review(request, history, *, recover=None):
    """Prove the post-summary role review and its exact source before using it as new evidence."""
    if len(history) not in (4, 5) or history[0]['event'] != dict(op='claim', request=request):
        raise ValueError('targeted review has no exact internal-check lineage')
    packet = _targeted_packet(request, history[1])
    if history[2]['event'] != dict(op='review_claim', packet=packet):
        raise ValueError('targeted review has no exact role claim')
    if len(history) == 5 and history[3]['event'] != dict(op='review_repair_claim', packet=dict(packet, repair=True)):
        raise ValueError('targeted review repair claim changed')
    row = history[-1]
    if row['event'].get('op') != 'review':
        raise ValueError('targeted review has no recorded result')
    saved = row['event']['review']
    reply = TargetedReview.model_validate({key: saved[key] for key in TargetedReview.model_fields})
    if saved != _targeted_decision(request, packet, reply):
        raise ValueError('targeted review differs from its source or normalized decision')
    raw = recover(history[-2]['event']['packet']) if recover is not None else None
    if raw is not None:
        if TargetedReview.model_validate(raw) != reply:
            raise ValueError('targeted review differs from the original model receipt')
        evidence = dict(check_binding=request['binding'], result_binding=packet['evidence_ref'],
            review_binding=row['binding'], reviewer_claim=history[-2]['binding'],
            task_id=request['task_id'], work_id=request['work_id'], authorized_to_execute=False)
        return dict(state='reviewed', review=saved, review_evidence=evidence)
    return dict(state='reviewed', review=saved)


def summary_evidence(db, project, version, chain, previous, terminal_binding, *, recover=None):
    """Resolve a review through the exact check requested by the preceding summary."""
    saved = team_dispatch_summary._saved(db, version, receipt=previous)
    decisions = specialist_rounds.history(db, ['team_disposition', project, version, previous])
    if saved is None or not decisions:
        raise ValueError('internal review has no preceding summary disposition')
    expected = team_disposition.summary_decision(project, version, dict(receipt=previous, **saved['event']))
    if decisions[0]['event'] != expected or expected['action'] != 'internal_check_pending':
        raise ValueError('internal review differs from the preceding summary disposition')
    request = expected['internal_check']
    checked = []
    seen = set()
    while request['binding'] not in seen:
        seen.add(request['binding'])
        rows = specialist_rounds.history(db, _subject(project, version, chain, request))
        assessment = _recorded_targeted_review(request, rows, recover=recover)
        if recover is not None and 'review_evidence' not in assessment:
            raise ValueError('internal review has no exact confirmed model receipt')
        checked.append(request['operation'])
        result = rows[1]['event']['result']
        outcome = assessment['review']
        if not outcome.get('next_request'):
            if rows[-1]['binding'] != terminal_binding:
                raise ValueError('internal review differs from the exact terminal receipt')
            if result.get('status') not in ('matched', 'unique', 'available', 'empty'):
                return None  # A rejection or deferral did not supply checked evidence.
            from app.research_lab.team_user_clarification import _safe_text

            # Send the reviewer's necessary interpretation, never the returned material.
            if any(len(outcome[key]) > 2000 for key in ('reason', 'unresolved')):
                return None
            try:
                reason, unresolved = (_safe_text(outcome[key]) for key in ('reason', 'unresolved'))
            except ValueError:
                return None
            return dict(binding=terminal_binding, summary_receipt=previous,
                data_task_id=request['task_id'], data_work_id=request['work_id'],
                source_task_id=request['source_task_id'], source_work_id=request['source_work_id'],
                limit_index=request['limit_index'], checked_operations=checked, result_status=result['status'],
                next_step=outcome['next_step'], reason=reason, unresolved=unresolved, authorized_to_execute=False)
        request = outcome['next_request']
    raise ValueError('cyclic internal review evidence lineage')


def attach_summary_evidence(root, project, version, chain, previous, terminal_binding, *, recover):
    if not callable(recover):
        raise ValueError('internal review evidence requires read-only receipt confirmation')
    _, _, current, path = review.context(root, project)
    if current != version:
        raise ValueError('changed internal review scope')
    with closing(sqlite3.connect(path.as_uri() + '?mode=rw', uri=True)) as db, db, team_dispatch._write(db):
        rows = team_dispatch._history(db, version)
        event = dict(op='internal_review_evidence', chain_id=chain, summary_receipt=previous,
                     review_binding=terminal_binding)
        if any(row['event'] == event for row in rows):
            return True
        saved = team_dispatch_summary.status(db, version)
        if (not rows or rows[0]['event']['project'] != project or saved['state'] != 'summarized'
                or saved['receipt'] != previous):
            raise ValueError('internal review must follow the current committed summary')
        with chain_budget.connection(root) as ledger:
            chain_budget.require_binding(ledger, project, chain, 1)
        if summary_evidence(db, project, version, chain, previous, terminal_binding, recover=recover) is None:
            return False
        team_dispatch._append(db, version, rows, event)
        return True


def targeted_review(root, project, version, chain, request, transport, *, recover=None):
    _, _, current, path = review.context(root, project)
    if version != current:
        raise ValueError("changed internal-check scope")
    subject = _subject(project, version, chain, request)
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        with db, team_dispatch._write(db):
            history = specialist_rounds.history(db, subject)
            if len(history) < 2 or history[0]["event"] != dict(op="claim", request=request):
                raise ValueError("targeted review requires a recorded bound result")
            check = history[1]
            result = check["event"]["result"]
            _current_result(root, project, version, chain, result)
            if history[-1]["event"]["op"] == "review":
                return _recorded_targeted_review(request, history, recover=recover)
            packet = _targeted_packet(request, check)
            claim = dict(op="review_claim", packet=packet)
            repair_claim = dict(op="review_repair_claim", packet=dict(packet, repair=True))
            already_claimed = len(history) >= 3
            if already_claimed:
                if (history[2]["event"] != claim or recover is None or len(history) > 4
                        or (len(history) == 4 and history[3]["event"] != repair_claim)):
                    return dict(state="needs_reconciliation")
            else:
                if len(history) != 2 or transport is None:
                    return dict(state="awaiting_targeted_review")
                with chain_budget.connection(root) as ledger:
                    chain_budget.require_binding(ledger, project, chain, 1)
                status = chain_budget.project_status(root, project)["chain"]
                if (limit := status["limits"]["model_calls"]) is not None and status["usage"]["model_calls"] >= limit:
                    return dict(state="awaiting_resources")
                team_disposition._append(db, subject, history, claim)
        raw = recover(packet) if already_claimed else transport(packet)
        if already_claimed and raw is None:
            return dict(state="needs_reconciliation")
        received = TargetedReview.model_validate(raw)
        if (received.evidence_ref != packet["evidence_ref"] and received.evidence_ref == result.get("result_ref")
                and chain_budget.project_status(root, project)["chain"].get("team_authorization")):
            with db, team_dispatch._write(db):
                rows = specialist_rounds.history(db, subject)
                if rows[-1]["event"] == claim and transport is not None:
                    team_disposition._append(db, subject, rows, repair_claim)
                    repair = transport
                elif rows[-1]["event"] == repair_claim:
                    repair = recover
                else:
                    repair = None
            revised = repair(repair_claim["packet"]) if repair is not None else None
            if revised is None:
                return dict(state="needs_reconciliation")
            received = TargetedReview.model_validate(revised)
            claim = repair_claim
        decision = _targeted_decision(request, packet, received)
        with db, team_dispatch._write(db):
            if review.context(root, project)[2] != version:
                raise ValueError("changed scope during targeted review")
            with chain_budget.connection(root) as ledger:
                chain_budget.require_binding(ledger, project, chain, 1)
            _current_result(root, project, version, chain, result)
            history = specialist_rounds.history(db, subject)
            if history[-1]["event"] != claim:
                raise ValueError("targeted review claim changed")
            team_disposition._append(db, subject, history, dict(op="review", review=decision))
            recorded = specialist_rounds.history(db, subject)
        return _recorded_targeted_review(request, recorded, recover=recover)


def run(root, project, version, chain, decision, transport, *, recover=None, next_request=None):
    _, materials, current, path = review.context(root, project)
    if version != current or decision["version"] != version or decision["project"] != project:
        raise ValueError("changed internal-check scope")
    from .research_role_transport import verify_summary_completion
    verify_summary_completion(root, project, version, chain, decision['summary_receipt'])
    origin = decision["internal_check"]
    request = origin if next_request is None else next_request
    subject = _subject(project, version, chain, request)
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        with db, team_dispatch._write(db):
            records = specialist_rounds.history(
                db, ["team_disposition", project, version, decision["summary_receipt"]])
            if (not records or records[0]["binding"] != decision["binding"]
                    or records[0]["event"].get("internal_check") != origin):
                raise ValueError("unbound internal-check disposition")
            bound = bound_source_evidence(db, root, project, version, chain, request)
            if next_request is not None:
                result = successor_evidence(db, project, version, chain, request)
                _current_result(root, project, version, chain, result)
            history = specialist_rounds.history(db, subject)
            if history:
                if len(history) >= 2:
                    result = history[1]["event"]["result"]
                    _current_result(root, project, version, chain, result)
                    return dict(state="recorded", result=result)
                if recover is None:
                    return dict(state="needs_reconciliation")
            else:
                if transport is None:
                    return dict(state="awaiting_transport")
                with chain_budget.connection(root) as ledger:
                    chain_budget.require_binding(ledger, project, chain, 1)
                status = chain_budget.project_status(root, project)["chain"]
                if reuse := request.get("reuse_result_ref"):
                    if (limit := status["limits"]["model_calls"]) is not None and limit - status["usage"]["model_calls"] < 2:
                        return dict(state="awaiting_resources")
                    packet = team_dispatch_summary.status(db, version)["evidence"]
                    window = packet.get("method_reuse_windows", {}).get(reuse)
                    hit = next((item for item in bound if item["receipt"]["result_ref"] == reuse), None)
                    if (window is None or hit is None or hit["scope"] != window
                            or next_request is not None or not request.get("minimum_endpoints")):
                        raise ValueError("unbound method evidence reuse")
                    team_disposition._append(db, subject, history, dict(op="claim", request=request))
                    team_disposition._append(db, subject, specialist_rounds.history(db, subject),
                                             dict(op="result", result=hit["receipt"]))
                    return dict(state="recorded", result=hit["receipt"])
                if (limit := status["limits"]["model_calls"]) is not None and status["usage"]["model_calls"] >= limit:
                    return dict(state="awaiting_resources")
                team_disposition._append(db, subject, history, dict(op="claim", request=request))

        response = recover(request) if history else transport(request)
        if history and response is None:
            return dict(state="needs_reconciliation")
        intent, result = decode_response(response, request["operation"])
        if intent is not None and (minimum := request.get("minimum_endpoints")) is not None:
            try:
                start, end = (datetime.combine(datetime.min, time.fromisoformat(intent[k])) for k in ("start", "end"))
                if (end - start).total_seconds() < 60 * minimum or any(
                        item["scope"] == tools._wire_intent("data", {"intent": intent}) for item in bound):
                    raise ValueError("insufficient new window")
                if "followup" in request:
                    with chain_budget.connection(root) as ledger:
                        if ledger.execute("SELECT 1 FROM research_local_reads WHERE chain=? AND project=? AND review=? AND intent=?",
                                          (chain, project, version, canonical(intent))).fetchone():
                            raise ValueError("window already checked")
            except ValueError:
                intent, result = None, dict(status="rejected", code="insufficient_new_window",
                    reason="Method evidence requires a new window with distinct endpoint minutes.")
        if intent is not None:
            directory = json.loads(materials["intraday_catalogue"])["partitions"]
            scope = dict(project=project, chain=chain, round_number=1, review_version=version,
                         work_binding=request["binding"])
            try:
                calendar = json.loads(materials["dataset"]).get("registered_calendar", ())
                result = tools._perform(root, scope, "data", dict(intent=intent, purpose=request["purpose"]),
                                        directory, {}, calendar=calendar)
            except (ValueError, FileNotFoundError):
                result = dict(status="rejected", reason="Follow-up parameters or source did not pass the bound check.")
        with db, team_dispatch._write(db):
            if review.context(root, project)[2] != version:
                raise ValueError("scope changed during internal check")
            with chain_budget.connection(root) as ledger:
                chain_budget.require_binding(ledger, project, chain, 1)
            history = specialist_rounds.history(db, subject)
            if len(history) != 1 or history[0]["event"]["request"] != request:
                raise ValueError("internal-check claim changed")
            team_disposition._append(db, subject, history, dict(op="result", result=result))
        return dict(state="recorded", result=result)
