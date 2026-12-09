"""Trusted local selection of a fixed daily research method."""
import json

from .admission import ASSOCIATION, DESCRIPTION
from .data_catalogue import read_method_admission, read_registration
from .planning import canonical, seal
from .understanding_v2 import compile_proposal, method_contract


ORIGIN = "local_fixed_description_v1"
ORIGINS = {DESCRIPTION: ORIGIN, ASSOCIATION: "local_fixed_association_v1"}


def _understanding(text, symbols, method):
    evidence = [dict(turn_id="t0", quote=text)]
    contract = method_contract(method)
    if method == ASSOCIATION:
        return dict(
            schema_version="understanding_v2", original_text=text,
            narrative=dict(question="三股放量日与非放量日的后5个交易日复权收盘收益是否不同？",
                           purpose="association", requested_mode="retrospective",
                           evidence=dict(purpose=evidence, requested_mode=evidence),
                           mechanism_hypothesis="", alternative_explanations=[]),
            population=dict(origin="user_explicit", value=symbols, evidence=evidence),
            signal=dict(origin="user_explicit", value=contract["supported_signal"], evidence=evidence),
            outcome=dict(origin="user_explicit", value=contract["supported_outcome"], evidence=evidence),
            decision_time=dict(origin="user_explicit", value=contract["decision_time"], evidence=evidence),
            method_candidate=method, issues=[],
        )
    return dict(
        schema_version="understanding_v2", original_text=text,
        narrative=dict(question="按股描述当日成交量与前20个交易日日均量之比，不分析后续收益。",
                       purpose="description", requested_mode="retrospective",
                       evidence=dict(purpose=evidence, requested_mode=evidence),
                       mechanism_hypothesis="", alternative_explanations=[]),
        population=dict(origin="user_explicit", value=symbols, evidence=evidence),
        metric=dict(origin="user_explicit", value=contract["supported_metric"], evidence=evidence),
        method_candidate=method, issues=[],
    )


def validate(document, session, source_hash, facts, owner):
    proof = document["local_selection"]
    method = document["understanding"]["method_candidate"]
    origin = ORIGINS.get(method)
    if (origin is None or document.get("origin") != origin or proof["operator"] != owner
            or proof["source_hash"] != source_hash or proof["capability_ref"] != seal(facts)
            or proof["dataset_id"] != session["dataset_id"] or session["epoch"] != 0 or session["answers"]
            or proof["original_text"] != session["original_text"]
            or proof["selection_hash"] != seal({k: v for k, v in proof.items() if k != "selection_hash"})
            or document["understanding"] != _understanding(proof["original_text"], facts["symbols"], method)):
        raise ValueError("local research selection changed")
    context = dict(turns=[dict(turn_id="t0", text=proof["original_text"])], required_turns={}, epoch=0)
    return dict(context=context, capability_ref=proof["capability_ref"]), dict(
        origin=origin, selection_hash=proof["selection_hash"], registration_ref=proof["registration_ref"])


def prepare(flow, dataset_id, original_text, *, expected_source_hash, expected_registration_ref, method=DESCRIPTION):
    """Create or preview the same independent project; never approve or run it."""
    if method not in ORIGINS or not original_text.strip() or len(original_text) > 2000:
        raise ValueError("explicit fixed-method selection required")
    origin = ORIGINS[method]
    root = flow.ws.root
    with flow._write(), flow.ws.connection() as conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        source = flow._source(dataset_id)
        source_hash = seal(source.model_dump())
        flow.ws._snapshot(source)
        admission = read_method_admission(root, dataset_id, method)
        registration = read_registration(root, dataset_id)
        facts = registration["facts"]
        live = conn.execute("SELECT source_hash, document FROM flow_v2_facts WHERE dataset_id=?", (dataset_id,)).fetchone()
        if (source_hash != expected_source_hash or source.external_allowed or not source.research_allowed
                or source.available_time != "unknown" or not admission["ready"]
                or admission["source_ref"] != source_hash or admission["registration_ref"] != expected_registration_ref
                or live is None or live["source_hash"] != source_hash or json.loads(live["document"]) != facts):
            raise ValueError("registered local description source changed")
        proof = dict(dataset_id=dataset_id, original_text=original_text, source_hash=source_hash,
                     capability_ref=seal(facts), registration_ref=expected_registration_ref, operator=flow.owner)
        proof["selection_hash"] = seal(proof)
        document = dict(origin=origin, understanding=_understanding(original_text, source.symbols, method), local_selection=proof)
        project = seal(dict(origin=origin, selection_hash=proof["selection_hash"]))[:32]
        proposal = seal(dict(project=project, document=document))[:32]
        session = dict(project_id=project, original_text=original_text, dataset_id=dataset_id, epoch=0,
                       answers=[], status="proposal_ready", proposal_id=proposal, plan=None)
        packet, _ = validate(document, session, source_hash, facts, flow.owner)
        if compile_proposal(document["understanding"], packet["context"], facts)["status"] != "ready_for_confirmation":
            raise ValueError("description project not ready for preview")
        old = conn.execute("SELECT owner, document FROM flow_sessions WHERE project_id=?", (project,)).fetchone()
        if old:
            prior = json.loads(old["document"])
            row = conn.execute("SELECT document FROM flow_proposals WHERE project_id=? AND proposal_id=?",
                               (project, proposal)).fetchone()
            if (old["owner"] != flow.owner or row is None or json.loads(row["document"]) != document
                    or any(prior[k] != session[k] for k in ("dataset_id", "original_text", "epoch", "answers", "proposal_id"))
                    or prior["status"] not in {"proposal_ready", "awaiting_confirmation"}):
                raise ValueError("existing description project changed")
        else:
            conn.execute("INSERT INTO projects VALUES (?,0)", (project,))
            conn.execute("INSERT INTO flow_sessions VALUES (?,?,?)", (project, flow.owner, canonical(session)))
            conn.execute("INSERT INTO flow_proposals VALUES (?,?,?,?,?)",
                         (proposal, project, 0, source_hash, canonical(document)))
    return flow.prepare_plan(project, proposal, expected_epoch=0)
