"""Local coordinator bridge. The notebook records review, never a plan or approval."""
from contextlib import closing, nullcontext
from copy import copy, deepcopy
import json
from pathlib import Path
import sqlite3

from . import manual_description, project_closure, qdc_review, team_dispatch_summary, team_workspace
from .admission import DESCRIPTION, metric_catalogue
from .data_catalogue import read_method_admission, read_registration
from .description import LIMITATIONS, STATS
from .execution import DESCRIPTION_FIXED, artifact_names, validate_spec
from .flow_v2 import execution_budget, execution_code_ref
from .planning import canonical, seal


QUESTION = ("在已登记的 QDC 三股日频样本内，分别看每只股票的日成交量通常落在自身近期日均量的什么范围："
            "量比中间一半的上下界是多少，1 倍是否在这个区间内？同时列出每股有效与排除样本数。"
            "不比较未来收益，不推断交易信号。")
SOURCE = "description_spec"
ROLES = ("data", "method")
REGISTERED_QUESTION = ("只用本课题登记的新样本，逐股看典型的一半交易日成交量相当于此前20个交易日日均量的多少倍。"
                       "请给出区间、说明1倍是否落在区间内，并列每股有效和排除数。不看后续收益。")


def preview(flow, dataset_id):
    """Build the review material from local metadata, not notebook prose."""
    return source_spec(flow.ws.root, dataset_id)


def source_spec(root, dataset_id):
    return _spec(root, dataset_id, QUESTION)


def _spec(root, dataset_id, question):
    admission = read_method_admission(root, dataset_id, DESCRIPTION)
    reg = read_registration(root, dataset_id)
    source = reg["source"]
    staged = qdc_review._review(root) if question == QUESTION else None
    if (not admission["ready"] or source["external_allowed"] or not source["research_allowed"]
            or source["available_time"] != "unknown" or seal(source) != admission["source_ref"]):
        raise ValueError("registered local description source required")
    if question == QUESTION and (not staged or source["sha256"] != staged[1]["sha256"]
            or any(reg["spec"][k] != staged[1][k] for k in ("symbols", "calendar", "calendar_basis"))):
        raise ValueError("registered QDC description source required")
    execution = dict(deepcopy(DESCRIPTION_FIXED), symbols=source["symbols"], calendar=source["calendar"],
                     availability=source["available_time"] + "; retrospective only")
    validate_spec(execution)
    ref, = execution["metric_definition_refs"]
    metric, = (m for m in metric_catalogue()["items"] if m["definition_hash"] == ref["definition_hash"])
    spec = dict(schema="team_description_spec_v1", question=question, dataset_id=dataset_id,
                source_ref=admission["source_ref"], registration_ref=admission["registration_ref"],
                admission_ref=admission["admission_hash"], qdc_review_ref=staged[0]["review_hash"] if staged else None,
                execution_spec=execution, execution_code_ref=execution_code_ref(),
                execution_budget=execution_budget(), metric={k: list(metric[k]) if isinstance(metric[k], tuple)
                    else metric[k] for k in ("metric_id", "grain", "unit", "formula", "alignment", "validity")},
                report=dict(group_by="stock_code", statistics=["n", *STATS],
                            coverage=["candidate_count", "valid_count", "insufficient_history", "invalid_volume_window"],
                            artifacts=sorted(artifact_names(DESCRIPTION)), limitations=list(LIMITATIONS),
                            reading="逐股读 Q25、Q75，含端点判断 1 倍是否在区间内；同时报告有效与排除数。"
                                    "极小样本说明局限，无有效样本不判定。"))
    return dict(spec=spec, binding=seal(spec))


def review_entry(role, binding):
    """Structured work.raw; use canonical(raw) for the proposal and adopted text."""
    if role not in ROLES:
        raise ValueError("unsupported review role")
    return dict(schema="team_description_review_v1", role=role, spec_binding=binding,
                disposition="reviewed_for_plan_preview_only")


def _reviews(state, material, head):
    if (not head or state["head"] != head or state.get("question") != QUESTION
            or canonical(state["sources"].get(SOURCE)) != canonical(material)):
        raise ValueError("changed notebook head, question or spec")
    if (state["work"].keys() != state["decisions"].keys()
            or any(d["outcome"] == "defer" for d in state["decisions"].values())
            or any(i.get("needs_review") for i in state["items"].values())):
        raise ValueError("unresolved or stale notebook work")
    receipts = {}
    for role in ROLES:
        target = "description_" + role
        work = next((w for w in reversed(state["work"].values()) if w["target"] == target), None)
        raw = review_entry(role, material["binding"])
        if not work or work["role"] != role or work["raw"] != raw or work["proposal"] != canonical(raw):
            raise ValueError("explicit review of same spec required")
        wid = work["id"]
        decision = state["decisions"][wid]
        if (work["refs"] != [SOURCE] or decision["outcome"] != "adopt" or decision["text"] != canonical(raw)
                or decision.get("issue") or decision["kind"] != "open"):
            raise ValueError("current adopted review required")
        team_workspace._upstream(state, wid, set(state["sources"]))
        receipts[role] = state["decision_receipts"][wid]
    return receipts


def prepare(flow, dataset_id, notebook_path, project, *, expected_head):
    """Validate committed reviews before the sole plan writer. Never write a journal success marker."""
    path = Path(notebook_path).resolve(strict=True)
    if path.samefile(flow.ws.db_path):
        raise ValueError("separate notebook required")
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        # Pin the committed head against concurrent notebook edits, without appending anything.
        db.execute("BEGIN IMMEDIATE")
        state = team_workspace.view(db, project)
        material = preview(flow, dataset_id)
        receipts = _reviews(state, material, expected_head)
        provenance = dict(notebook_project=project, spec_binding=material["binding"], decisions=receipts)
        with flow._write(), flow.ws.connection() as conn:
            return _prepare(flow, conn, material["spec"], provenance)


def _prepare(flow, conn, spec, provenance):
    # Keep proposal creation and preview in the same transaction.
    local = copy(flow)
    local.ws = copy(flow.ws)
    local.ws.connection = lambda readonly=False: nullcontext(conn)
    local._write = nullcontext
    plan = manual_description.prepare(local, spec["dataset_id"], spec["question"] + "\n" + canonical(provenance),
                                      method=DESCRIPTION, expected_source_hash=spec["source_ref"],
                                      expected_registration_ref=spec["registration_ref"])
    if (plan["status"] != "ready_for_confirmation" or plan["approved"] or plan["execution_started"]
            or plan["method_admission"]["admission_hash"] != spec["admission_ref"]
            or any(plan[k] != spec[k] for k in ("execution_spec", "execution_code_ref", "execution_budget"))):
        raise ValueError("prepared plan differs from reviewed spec")
    return plan


def _reviewed_spec(db, version, evidence, summary, pair, material):
    """Bind design review to the spec and data review to the selected registered source."""
    data, method = pair
    choices = team_dispatch_summary.effective_choices(evidence, summary)
    if (method["reply"]["method_id"] != DESCRIPTION or method["reply"]["delivery_change"]["type"] != "unchanged"
            or any(SOURCE not in item["refs"] or choices.get(item["task_id"], {}).get("outcome") != "adopt"
                   for item in pair)):
        return False
    if 'review_scope' not in evidence:
        return SOURCE in data["reply"]["refs"]
    scopes = [item['material_scope'] for item in pair]
    spec_version = scopes[0]['source_versions'].get(SOURCE)
    if not spec_version or any(scope['source_versions'].get(SOURCE) != spec_version
            or scope['materials'].get(SOURCE) != evidence['materials'][SOURCE] for scope in scopes):
        return False
    for item in pair:
        choice = choices[item['task_id']]
        if choice.get('plan_readiness') != 'ready' or (choice.get('delivery') or {}).get('status') == 'blocked':
            return False
    if not data['reply'].get('observed'):
        return False
    from .team_consultation import evidence_roots
    from app.api import research_team_tools as tools

    dataset_id = material['spec']['dataset_id']
    matched = False
    for cited in data['reply']['refs']:
        roots = evidence_roots(db, version, cited)
        if not roots or any(kind != 'availability_evidence' for kind in roots.values()):
            return False
        for ref in roots:
            if ref == 'dataset' and json.loads(evidence['materials']['dataset'])['dataset_id'] == dataset_id:
                matched = True
            elif ref.startswith('tool:'):
                result = json.loads(tools.validate_source(db, version, ref)['value'])
                if (result.get('operation') in ('catalogue_profile', 'catalogue_inspect')
                        and result.get('status') in ('available', 'partial') and result.get('dataset_id') == dataset_id):
                    matched = True
    return matched


def prepare_from_round(flow, project, *, expected_version, expected_summary):
    """Explicit local handoff from the current committed team review; never approve."""
    from app.api.research_team_round import context

    root = flow.ws.root
    question, materials, version, path = context(root, project)
    if question not in (QUESTION, REGISTERED_QUESTION) or version != expected_version or SOURCE not in materials or not path.is_file():
        raise ValueError("reviewed fixed description round required")
    material = json.loads(materials[SOURCE])
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        db.execute("BEGIN IMMEDIATE")
        saved = team_dispatch_summary.status(db, version)
        if (saved["state"] != "summarized" or saved["receipt"] != expected_summary
                or saved["summary"]["next_step"] != "prepare_plan"):
            raise ValueError("current prepare_plan recommendation required")
        from . import chain_budget
        from app.api.research_role_transport import verify_summary_completion
        chain = chain_budget.project_status(root, project)['chain']
        verify_summary_completion(root, project, version, chain['chain_id'] if chain else None, expected_summary)
        evidence = saved["evidence"]
        pair = team_dispatch_summary.selected_pair(evidence, saved["summary"])
        if pair is None:
            raise ValueError("fixed description requires explicit task selection")
        if (not team_dispatch_summary.evidence_is_current(db, version, evidence)
                or evidence["question"] != question or evidence["materials"] != dict(materials, _question=question)
                or not _reviewed_spec(db, version, evidence, saved["summary"], pair, material)):
            raise ValueError("adopted data and method reviews of the fixed spec required")
        provenance = dict(team_project=project, review_version=version, summary=expected_summary,
                          spec_binding=material["binding"], task_selection=saved["summary"]["plan_selection"],
                          work={item["task_id"]: item["work_id"] for item in pair})
        with flow._write(), flow.ws.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            project_closure.require_open(conn, project)
            if context(root, project)[:3] != (question, materials, version):
                raise ValueError("team review inputs changed")
            return _prepare(flow, conn, material["spec"], provenance)
