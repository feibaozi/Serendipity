"""Human-confirmed, same-project association plan handoff. No approval or execution."""
from contextlib import closing, nullcontext
from copy import copy
import getpass
import json
import sqlite3
from typing import Literal

from app.research_lab import dialogue, project_closure, team_dispatch_summary
from app.research_lab.admission import ASSOCIATION
from app.research_lab.data_catalogue import read_method_admission, read_registration
from app.research_lab.planning import Contract, canonical, seal
from app.research_lab.understanding_v2 import PriceReturn, VolumeRatio, method_contract


MATERIAL = "confirmed_association"
ORIGIN = "human_team_association_v1"


class Selection(Contract):
    method_id: Literal["daily_volume_association_v1"]
    purpose: Literal["association"]
    mode: Literal["retrospective"]
    unit: Literal["stock_trading_day"]
    symbols: list[str]
    signal: VolumeRatio
    outcome: PriceReturn
    decision_time: Literal["after_close"]
    minimum_delivery: Literal["event_minus_control_mean_return_percentage_points"]


def _inputs(root, project, raw):
    fields = Selection.model_validate(raw, strict=True).model_dump()
    session = dialogue.read_dialogue(root, project)
    dataset = session["dataset_id"]
    if dataset is None:
        raise ValueError("no user-selected source for fixed association")
    admission = read_method_admission(root, dataset, ASSOCIATION)
    record = read_registration(root, dataset)
    contract = method_contract(ASSOCIATION)
    if (not admission["ready"] or record["source"]["external_allowed"]
            or seal(record["facts"]) != admission["capability_ref"]
            or seal(record["source"]) != admission["source_ref"]
            or sorted(fields["symbols"]) != sorted(record["facts"]["symbols"])
            or fields["signal"] != contract["supported_signal"] or fields["outcome"] != contract["supported_outcome"]):
        raise ValueError("selection outside registered association contract")
    doc = dict(project_id=project, epoch=session["epoch"], question_hash=seal(session["original_text"]),
               dataset_id=dataset, source_hash=admission["source_ref"], capability_ref=admission["capability_ref"],
               registration_ref=admission["registration_ref"], admission_hash=admission["admission_hash"],
               method_contract_hash=seal(contract), selection=fields)
    return session, record["facts"], doc


def draft(root, project, fields):
    """Inspectable proposal only; no table, permission, or confirmation is created."""
    with dialogue.connection(root) as db:
        project_closure.require_open(db, project)
    _, _, doc = _inputs(root, project, fields)
    return dict(doc, draft_hash=seal(doc))


def confirm(root, project, fields, *, expected_draft, confirm_selection):
    if confirm_selection is not True:
        raise ValueError("explicit human selection confirmation required")
    with project_closure._transaction(root) as db:
        project_closure.require_open(db, project)
        doc = draft(root, project, fields)
        if doc["draft_hash"] != expected_draft:
            raise ValueError("selection draft changed")
        receipt = dict(doc, confirmed_by=getpass.getuser())
        db.execute("""CREATE TABLE IF NOT EXISTS association_selections(
            project TEXT NOT NULL, epoch INTEGER NOT NULL, receipt TEXT NOT NULL, PRIMARY KEY(project,epoch))""")
        db.execute("INSERT OR IGNORE INTO association_selections VALUES(?,?,?)",
                   (project, doc["epoch"], canonical(receipt)))
        if _saved(db, project, doc["epoch"]) != receipt:
            raise ValueError("different confirmation at this project epoch")
        return dict(receipt, selection_hash=seal(receipt))


def _saved(db, project, epoch):
    if project_closure._exists(db, "association_selections"):
        row = db.execute("SELECT receipt FROM association_selections WHERE project=? AND epoch=?", (project, epoch)).fetchone()
        if row:
            return json.loads(row[0])
    return None


def _current(root, project):
    session = dialogue.read_dialogue(root, project)
    with dialogue.connection(root) as db:
        receipt = _saved(db, project, session["epoch"])
    if not receipt:
        raise ValueError("missing current human selection")
    session, facts, doc = _inputs(root, project, receipt["selection"])
    if receipt != dict(doc, draft_hash=seal(doc), confirmed_by=getpass.getuser()):
        raise ValueError("stale human selection")
    return session, facts, receipt


def _material(receipt):
    form = receipt["selection"]
    # The registered method semantics already travel in dataset.method_admission.
    return dict(method_id=form["method_id"], unit=form["unit"], population="registered_symbols",
                minimum_delivery=form["minimum_delivery"], authorized_to_execute=False)


def projection(root, project, epoch):
    with dialogue.connection(root) as db:
        if _saved(db, project, epoch) is None:
            return None
    receipt = _current(root, project)[2]
    return _material(receipt), seal(receipt)


def status(root, project):
    session = dialogue.read_dialogue(root, project)
    result = dict(project_id=project, epoch=session["epoch"], fields=None, selection_hash=None, available=False)
    if project_closure.status(root, project)["closed"]:
        return dict(result, reason="project_closed")
    if session["dataset_id"] is None:
        return dict(result, reason="no_source_selected")
    try:
        admission = read_method_admission(root, session["dataset_id"], ASSOCIATION)
        if not admission["ready"]:
            return dict(result, reason="association_not_admitted")
        contract = method_contract(ASSOCIATION)
        fields = dict(method_id=ASSOCIATION, purpose=contract["purpose"], mode=contract["mode"],
                      unit="stock_trading_day", symbols=read_registration(root,session["dataset_id"])["facts"]["symbols"],
                      signal=contract["supported_signal"], outcome=contract["supported_outcome"],
                      decision_time=contract["decision_time"], minimum_delivery="event_minus_control_mean_return_percentage_points")
        bound = projection(root, project, session["epoch"])
    except (ValueError, FileNotFoundError):
        return dict(result, reason="registration_or_selection_unavailable")
    return dict(result, available=True, fields=fields, selection_hash=bound[1] if bound else None, reason="")


def recommended(packet, summary):
    try:
        directory = json.loads(packet["materials"].get("dataset","{}"))
    except (TypeError,ValueError):
        return False
    if not isinstance(directory,dict) or not isinstance(directory.get(MATERIAL),dict) or directory[MATERIAL].get("method_id") != ASSOCIATION:
        return False
    pair = team_dispatch_summary.selected_pair(packet, summary)
    if pair is None:
        return False
    data, method = pair
    choices = team_dispatch_summary.effective_choices(packet, summary)
    selected_reviews = [choices.get(item['task_id'], {}) for item in pair]
    return (packet["first_reply"]["minimum_delivery"] == packet["question"]
            and all("dataset" in item["refs"] for item in pair)
            and summary["next_step"] == "prepare_plan" and all(
                i.get("outcome") == "adopt" and i.get("plan_readiness") == "ready" and not
                ((i.get("delivery") or {}).get("scope") == "required" and i["delivery"]["status"] == "blocked")
                for i in selected_reviews)
            and "dataset" in data["reply"]["refs"] and method["reply"]["method_id"] == ASSOCIATION
            and method["reply"]["delivery_change"]["type"] == "unchanged")


def _document(root, project, expected_version, expected_summary):
    from app.api.research_team_round import context
    question, materials, version, path = context(root, project)
    if expected_version != version or not path.is_file():
        raise ValueError("missing or changed team review")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        session, _, receipt = _current(root, project)
        if (json.loads(materials["dataset"]).get(MATERIAL) != _material(receipt)
                or context(root, project) != (question, materials, version, path)):
            raise ValueError("selection not bound to current review materials")
        saved = team_dispatch_summary.status(db, version)
        if saved["state"] != "summarized" or saved["receipt"] != expected_summary:
            raise ValueError("current committed summary required")
        from . import chain_budget
        from app.api.research_role_transport import verify_summary_completion
        chain = chain_budget.project_status(root, project)['chain']
        verify_summary_completion(root, project, version, chain['chain_id'] if chain else None, expected_summary)
        packet, summary = saved["evidence"], saved["summary"]
        if (not team_dispatch_summary.evidence_is_current(db, version, packet) or packet["question"] != question
                or packet["materials"] != dict(materials, _question=question) or not recommended(packet, summary)):
            raise ValueError("no adopted same-scope plan recommendation")
        form = receipt["selection"]
        text = canonical(form)
        proof = [dict(turn_id="human_selection", quote=text)]
        def slot(value):
            return dict(value=value, origin="user_explicit", evidence=proof)
        proposal = dict(schema_version="understanding_v2", original_text=question,
            narrative=dict(question=question, purpose=form["purpose"], requested_mode=form["mode"],
                           evidence=dict(purpose=proof, requested_mode=proof)),
            population=slot(form["symbols"]), signal=slot(form["signal"]), outcome=slot(form["outcome"]),
            decision_time=slot(form["decision_time"]), method_candidate=ASSOCIATION)
        turns = [dict(turn_id="t0", text=question), dict(turn_id="human_selection", text=text)]
        provenance = dict(origin=ORIGIN, project_id=project, epoch=session["epoch"], review_version=version,
                          summary_receipt=expected_summary, task_selection=summary["plan_selection"], selection_hash=seal(receipt), source_hash=receipt["source_hash"],
                          registration_ref=receipt["registration_ref"], admission_hash=receipt["admission_hash"])
        return (dict(origin=ORIGIN, binding=provenance, understanding=proposal),
                dict(context=dict(turns=turns, required_turns={}, epoch=session["epoch"]), capability_ref=receipt["capability_ref"]))


def validate(root, project, doc):
    binding = doc["binding"]
    current, packet = _document(root, project, binding["review_version"], binding["summary_receipt"])
    if doc != current:
        raise ValueError("association proposal provenance changed")
    return packet, current["binding"]


def prepare_from_round(flow, project, *, expected_version, expected_summary):
    return publish_plan(flow,project,expected_version,expected_summary,_document)


def publish_plan(flow,project,version,summary,document):
    root = flow.ws.root
    with flow._write(), flow.ws.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        project_closure.require_open(conn, project)
        doc, _ = document(root, project, version, summary)
        proposal = seal(doc)[:32]
        epoch = doc["binding"]["epoch"]
        local = copy(flow)
        local.ws = copy(flow.ws)
        local.ws.connection = lambda readonly=False: nullcontext(conn)
        local._write = nullcontext
        session = local._session(project, epoch)
        conn.execute("INSERT OR IGNORE INTO flow_proposals VALUES (?,?,?,?,?)",
                     (proposal, project, epoch, doc["binding"]["source_hash"], canonical(doc)))
        stored = conn.execute("SELECT epoch,source_hash,document FROM flow_proposals WHERE project_id=? AND proposal_id=?",
                              (project, proposal)).fetchone()
        if stored is None or tuple(stored) != (epoch, doc["binding"]["source_hash"], canonical(doc)):
            raise ValueError("conflicting stored association proposal")
        plan = local.prepare_plan(project, proposal, expected_epoch=epoch)
        if (plan["status"] != "ready_for_confirmation" or plan["approved"] or plan["execution_started"]
                or plan["understanding_provenance"] != doc["binding"] or plan["method_binding"] != doc['understanding']['method_candidate']):
            raise ValueError("association plan not ready for human review")
        from .registered_table_execution import METHOD
        if plan['method_binding'] == METHOD:
            if (plan['execution_spec'] != doc['binding']['registered_spec']
                    or seal(plan['execution_spec']) != doc['binding']['registered_spec_hash']):
                raise ValueError('registered program plan differs from adopted specification')
        elif plan['method_admission']['admission_hash'] != doc['binding']['admission_hash']:
            raise ValueError('method admission differs from adopted specification')
        return plan
