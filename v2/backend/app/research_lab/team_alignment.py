"""Local lead alignment with an outbound projection limited to approved excerpts."""
from contextlib import closing
import csv
import getpass
import io
import json
from pathlib import Path
import re
import sqlite3
from typing import Literal

from pydantic import Field, field_validator

from . import chain_budget, dialogue, project_closure, question_scope, specialist_rounds
from .planning import Contract, canonical, seal
from .understanding_v2 import Context


class AlignmentExcerpt(Contract):
    detail_role: question_scope.Role
    detail_index: int = Field(ge=0)
    source_ref: str = Field(min_length=1)
    approved_quote: str = Field(min_length=1)


class IntentOpinion(Contract):
    detail_role: question_scope.Role
    detail_index: int = Field(ge=0)
    origin: Literal["lead_interpretation"]
    content_kind: Literal["research_intent"]
    normalized_value: str = Field(min_length=1)

    @field_validator("normalized_value")
    @classmethod
    def intent_value(cls, value):
        if not value.strip() or any(ord(char) < 32 and char not in "\n\t" for char in value):
            raise ValueError("a normalized research intent is required")
        if (re.search(r"(?i)(?:[a-z][a-z0-9+.-]*://|(?<!\w)[a-z]:[\\/]|\\\\|(?:^|\s)~/)", value)
                or re.search(r"(?:^|\s)/(?:[^\s/]+/)*[^\s]+", value)):
            raise ValueError("local paths and transport addresses cannot be intent opinions")
        try:
            structured = json.loads(value)
        except ValueError:
            structured = None
        if isinstance(structured, (dict, list)):
            raise ValueError("structured rows or raw arrays cannot be intent opinions")
        rows = list(csv.reader(io.StringIO(value)))
        if (len(rows) > 1 and len(rows[0]) > 1 and all(len(row) == len(rows[0]) for row in rows)
                and any(re.fullmatch(r"[-+]?\d+(?:\.\d+)?|\d{4}-\d{2}-\d{2}", cell.strip())
                        for row in rows for cell in row)):
            raise ValueError("observation rows cannot be intent opinions")
        if (re.fullmatch(r"\s*(?:[-+]?\d+(?:\.\d+)?[\s,;|]+){2,}[-+]?\d+(?:\.\d+)?\s*", value)
                or any("\t" in line or line.count("|") >= 2 for line in value.splitlines())):
            raise ValueError("raw numeric sequences or table rows cannot be intent opinions")
        return value


class LocalOnlyDetail(Contract):
    detail_role: question_scope.Role
    detail_index: int = Field(ge=0)
    classification: Literal["observation_data", "private_material", "scope_change", "unresolved"]
    reason: str = Field(min_length=1)


class AlignmentReply(Contract):
    supplement: question_scope.Supplement
    projections: list[AlignmentExcerpt | IntentOpinion]
    local_only: list[LocalOnlyDetail] = Field(default_factory=list)


def _packet(root, project, approved_materials):
    session = dialogue.read_dialogue(root, project)
    if not session["answers"]:
        return None
    if "_question" in approved_materials and approved_materials["_question"] != session["original_text"]:
        raise ValueError("approved question differs from the local dialogue")
    approved_materials = dict(approved_materials, _question=session["original_text"])
    if (not approved_materials or any(not isinstance(value, str) or not value.strip()
                                      for value in approved_materials.values())
            or {"answers", "alignment", "alignment_pending"} & approved_materials.keys()):
        raise ValueError("only previously approved materials may support alignment")
    context = Context.model_validate(dict(
        turns=[dict(turn_id="t0", text=session["original_text"])] + [
            dict(turn_id="t" + str(index + 1), text=answer) for index, answer in enumerate(session["answers"])],
        required_turns=session.get("reply_targets", {}), epoch=session["epoch"])).model_dump()
    return dict(stage="team_alignment", role="lead", project=project, context=context,
                scope_binding=question_scope.scope_binding(context), approved_materials=approved_materials,
                external_allowed=False, authorized_to_execute=False)


def _subject(project, ticket):
    return ["local_team_alignment", project, ticket]


def _rows(db, project, ticket):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
        return []
    return specialist_rounds.history(db, _subject(project, ticket))


def _append(db, project, ticket, rows, event):
    subject = _subject(project, ticket)
    body = dict(parent=rows[-1]["binding"] if rows else None, decision=dict(subject=subject), event=event)
    binding = seal(body)
    db.execute("INSERT INTO specialist_rounds VALUES (?,?,?,?)",
               (seal(subject), len(rows) + 1, binding, canonical(body)))
    return binding


def _status(rows, ticket):
    last = rows[-1]["event"]
    result = dict(ticket=ticket, state={"request": "pending", "claim": "needs_reconciliation",
                                       "returned": "returned", "rejected": "rejected"}[last["op"]],
                  local_only=True, external_allowed=False, authorized_to_execute=False)
    if last["op"] in ("returned", "rejected"):
        result.update(last, receipt=rows[-1]["binding"])
        result.pop("op")
    return result


def enqueue(root, project, approved_materials):
    packet = _packet(root, project, approved_materials)
    if packet is None:
        return dict(state="not_needed", ticket=None)
    ticket = seal(["local_team_alignment", packet])
    with project_closure._transaction(root) as db:
        project_closure.require_open(db, project)
        if _packet(root, project, approved_materials) != packet:
            raise ValueError("alignment context changed")
        specialist_rounds.initialize(db)
        rows = _rows(db, project, ticket)
        if not rows:
            _append(db, project, ticket, rows, dict(op="request", packet=packet))
            rows = _rows(db, project, ticket)
        return _status(rows, ticket)


def status(root, project, approved_materials):
    packet = _packet(root, project, approved_materials)
    if packet is None:
        return dict(state="not_needed", ticket=None)
    ticket = seal(["local_team_alignment", packet])
    with dialogue.connection(root) as db:
        rows = _rows(db, project, ticket)
    return _status(rows, ticket) if rows else dict(state="not_enqueued", ticket=ticket)


def _checked(packet, raw):
    reply = AlignmentReply.model_validate(raw)
    draft = question_scope.draft(packet["context"], reply.supplement.model_dump())
    excerpts = []
    covered = set()
    local_only = {}
    for item in reply.local_only:
        key = (item.detail_role, item.detail_index)
        if item.detail_index >= len(reply.supplement.details.get(item.detail_role, [])) or key in local_only:
            raise ValueError("local-only classification has no unique scope detail")
        local_only[key] = item.model_dump()
    for item in reply.projections:
        details = reply.supplement.details.get(item.detail_role, [])
        if item.detail_index >= len(details):
            raise ValueError("alignment projection has no corresponding local detail")
        detail = details[item.detail_index]
        key = (item.detail_role, item.detail_index)
        if key in local_only:
            raise ValueError("local-only scope detail cannot also be projected")
        if not any(e.turn_id != "t0" for e in detail.evidence):
            raise ValueError("alignment detail must cite a current user answer")
        if isinstance(item, IntentOpinion):
            if detail.origin != "suggested" or detail.value != item.normalized_value:
                raise ValueError("intent opinion must match a sourced local lead interpretation")
            excerpts.append(dict(detail_role=item.detail_role, origin=item.origin,
                                 content_kind=item.content_kind, normalized_value=item.normalized_value))
        else:
            source = packet["approved_materials"].get(item.source_ref)
            if source is None or not item.approved_quote.strip() or item.approved_quote not in source:
                raise ValueError("alignment quote is outside approved material")
            excerpts.append(dict(detail_role=item.detail_role, source_ref=item.source_ref,
                                 approved_quote=item.approved_quote))
        covered.add((item.detail_role, item.detail_index))
    missing = [local_only.get((role, index), dict(detail_role=role, detail_index=index,
               classification="unresolved", reason="The local detail has no outbound projection."))
               for role, items in reply.supplement.details.items()
               for index in range(len(items)) if (role, index) not in covered]
    missing.extend(dict(detail_role=item.target, detail_index=None, classification="unresolved",
                        reason=item.question) for item in reply.supplement.ambiguities
                   if item.impact != "optional_detail")
    addressed_turns = {e.turn_id for items in reply.supplement.details.values() for detail in items
                       for e in detail.evidence}
    required_turns = set(packet["context"]["required_turns"].values()) - {"t0"}
    missing.extend(dict(classification="unresolved", turn_id=turn_id,
                        reason="The required user clarification has not been addressed.")
                   for turn_id in sorted(required_turns - addressed_turns))
    return draft, excerpts, missing


def receive(root, project, approved_materials, *, ticket, raw):
    with project_closure._transaction(root) as db:
        project_closure._owner(db, project)
        rows = _rows(db, project, ticket)
        if not rows:
            raise ValueError("alignment request missing")
        if rows[-1]["event"]["op"] in ("returned", "rejected"):
            if rows[-1]["event"]["raw"] != raw:
                raise ValueError("conflicting alignment receipt")
            return _status(rows, ticket)
        if (rows[-1]["event"] != dict(op="claim", ticket=ticket)
                or seal(["local_team_alignment", rows[0]["event"]["packet"]]) != ticket):
            raise ValueError("alignment has not been claimed")
        if project_closure._status(db, project)["closed"]:
            event = dict(op="rejected", raw=raw, reason="local_alignment_project_closed")
        else:
            packet = _packet(root, project, approved_materials)
            if packet is None or rows[0]["event"] != dict(op="request", packet=packet):
                event = dict(op="rejected", raw=raw, reason="local_alignment_context_changed")
            else:
                try:
                    draft, excerpts, missing = _checked(packet, raw)
                except (ValueError, KeyError, TypeError):
                    event = dict(op="rejected", raw=raw, reason="local_alignment_contract_rejected")
                else:
                    event = dict(op="returned", raw=raw, draft=draft, excerpts=excerpts, unprojected=missing)
        _append(db, project, ticket, rows, event)
        return _status(_rows(db, project, ticket), ticket)


def consume(root, project, approved_materials, local_review):
    if not callable(local_review):
        return False
    packet = _packet(root, project, approved_materials)
    if packet is None:
        return False
    ticket = seal(["local_team_alignment", packet])
    with project_closure._transaction(root) as db:
        project_closure.require_open(db, project)
        if _packet(root, project, approved_materials) != packet:
            return False
        rows = _rows(db, project, ticket)
        if not rows or rows[-1]["event"]["op"] != "request":
            return False
        _append(db, project, ticket, rows, dict(op="claim", ticket=ticket))
    raw = local_review("lead", ticket, packet)
    receive(root, project, approved_materials, ticket=ticket, raw=raw)
    return True


def projection(root, project, approved_materials):
    saved = status(root, project, approved_materials)
    if saved["state"] != "returned" or not saved["excerpts"]:
        return None
    # The local lead may communicate a sourced interpretation as an opinion.
    # User turns, private details and local reasoning are kept in the receipt.
    pending = {(item.get("detail_role"), item["classification"]) for item in saved["unprojected"]}
    pending_targets = [dict(classification=classification, **({"detail_role": role} if role else {}))
                       for role, classification in sorted(pending, key=lambda item: (item[0] or "", item[1]))]
    return canonical(dict(origin="local_lead_alignment", receipt=saved["receipt"],
                          excerpts=saved["excerpts"], partial=bool(saved["unprojected"]),
                          pending_targets=pending_targets))


def pending_projects(root):
    path = Path(root) / "metadata.sqlite"
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = (db.execute("SELECT subject,seq,body FROM specialist_rounds ORDER BY subject,seq").fetchall()
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone() else [])
        sessions = (db.execute("SELECT project_id,document FROM flow_sessions WHERE owner=?",
                              (getpass.getuser(),)).fetchall()
                    if db.execute("SELECT 1 FROM sqlite_master WHERE name='flow_sessions'").fetchone() else [])
    latest, projects = {}, {}
    for subject, _, body in rows:
        record = json.loads(body)
        decision = record["decision"]["subject"]
        if len(decision) == 3 and decision[0] == "local_team_alignment":
            latest[subject] = record["event"]["op"]
            projects[subject] = decision[1]
    candidates = [projects[key] for key, op in latest.items() if op in ("request", "returned")]
    for project, document in sessions:
        if not json.loads(document)["answers"]:
            continue
        try:
            chain = chain_budget.project_status(root, project)["chain"]
        except (ValueError, KeyError, PermissionError, FileNotFoundError):
            continue
        if chain and chain.get("team_authorization") and chain["effective_state"] == "active":
            candidates.append(project)
    return list(dict.fromkeys(candidates))
