"""One durable lead summary over a terminal dispatch round; no role or plan writes."""
import json
import re
import sqlite3
from pathlib import Path
from copy import deepcopy
from contextvars import ContextVar
from contextlib import contextmanager
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from . import specialist_rounds, team_dispatch as dispatch, team_workspace as ws
from .planning import Contract, canonical, seal
from .specialist_pilot import ResearchDesign


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
SUMMARY_BINDING_PROTOCOL = 'summary_work_binding_v1'
ROUND_REVIEW_PROTOCOL = 'published_round_review_v1'
EVIDENCE_HANDOFF_GUIDANCE = (
    ' 普通缺证先用 ask_role 请职责专员补充依据：question 说明缺口，decision_use 说明答复如何影响决定，'
    'refs 只选必要材料，纯问题可填 []。核查工具和数据来源由专员在权限内决定。'
    '协助回信不自动采纳或替换正式主件；需要新主件时用已有派工或修订入口，接回后由负责人实审。'
    '仅当菜单提供且确需专用机械核查时才选 check_internal，按候选绑定原交件；普通求助不填底层操作或索引。')


def available_items(packet):
    """Current submissions and explicitly frozen historical references."""
    if 'history_items' in packet and packet.get('review_scope', {}).get('protocol') != ROUND_REVIEW_PROTOCOL:
        raise ValueError('historical references require an explicit published round contract')
    items = [*packet['items'], *packet.get('history_items', [])]
    if len({item['task_id'] for item in items}) != len(items):
        raise ValueError('summary contains duplicate current and historical submissions')
    return items


def effective_choices(packet, response):
    """Resolve exact assessments; historical references never imply adoption."""
    items = {item['task_id']: item for item in available_items(packet)}
    choices = {}
    current_ids = {item['task_id'] for item in packet['items']}
    for item in packet.get('history_items', []):
        review = item.get('review')
        if review is not None:
            choices[item['task_id']] = deepcopy(review['choice'])
    for choice in response['items']:
        if choice['task_id'] not in current_ids or choice['task_id'] in choices:
            raise ValueError('current review cannot overwrite a historical assessment')
        choices[choice['task_id']] = deepcopy(choice)
    for task, choice in choices.items():
        item = items.get(task)
        if item is None or any(choice[key] != item[key] for key in ('task_id', 'role', 'work_id')):
            raise ValueError('review assessment differs from its exact submission')
    return choices


def _require_reference_review(db, version, item, review):
    from . import team_owner_work as owner, team_work_review
    receipt = owner.require_result(db, version, review['owner_work_id'], review['step_binding'])
    if (receipt['result_binding'] != review['result_binding'] or receipt['application'] != review['application']
            or receipt['application'] is None):
        raise ValueError('historical assessment lacks its exact applied owner decision')
    if receipt['output_kind'] == 'review_work':
        team_work_review.require_application(db, version, receipt, receipt['application']['binding'])
    elif receipt['output_kind'] == 'business_decision':
        saved = require_owner_summary(db, version, receipt['application']['binding'])
        if saved['event']['owner_work_id'] != receipt['owner_work_id']:
            raise ValueError('historical summary belongs to another owner')
    else:
        raise ValueError('historical reference is not a work assessment')
    choices = [choice for choice in receipt['value'].get('items', []) if choice['task_id'] == item['task_id']]
    if (len(choices) != 1 or choices[0] != review['choice']
            or any(choices[0][key] != item[key] for key in ('task_id', 'role', 'work_id'))):
        raise ValueError('historical assessment differs from its original applied choice')
    return review


def _round_scope(current):
    value=dict(protocol=ROUND_REVIEW_PROTOCOL,round_id=current['round_id'],
        publication_binding=current['publication_binding'],task_ids=current['task_ids'])
    if current.get('resolution_ready'):
        value['mode']='incomplete_resolution'
        value['stopped_task_ids']=sorted(current['stopped_slots'])
    return value


def _round_packet(db, version, packet):
    """Scope new reviews to the actual latest publication; keep old originals local."""
    from . import team_research_rounds, team_owner_work as owner
    project = dispatch._history(db, version)[0]['event']['project']
    published = list(team_research_rounds.rounds(db, version, project).values())
    if not published:
        return packet
    current = published[-1]
    members = set(current['task_ids'])
    packet = deepcopy(packet)
    old = [item for item in packet['items'] if item['task_id'] not in members]
    indexed = {item['task_id']: item for item in packet['items']}
    if members - set(indexed):
        raise ValueError('summary lacks the exact published main task set')
    packet['items'] = [indexed[task] for task in current['task_ids']]
    by_id = {item['task_id']: item for item in old}
    # Actual applied owner events supply chronology; wording or a work name is
    # never enough to mark a historical submission adopted.
    applications = (db.execute("SELECT json_extract(body,'$.decision.subject[2]'), "
        "json_extract(body,'$.event.step_binding') FROM specialist_rounds "
        "WHERE json_extract(body,'$.decision.subject[0]')='team-owner-work' "
        "AND json_extract(body,'$.decision.subject[1]')=? AND json_extract(body,'$.event.op')='application' "
        "AND json_extract(body,'$.event.application.kind') IN ('business_decision','review_work') ORDER BY rowid",
        (version,)).fetchall() if old else ())
    for owner_id, step_binding in applications:
        receipt = owner.require_result(db, version, owner_id, step_binding)
        if receipt['output_kind'] not in ('business_decision', 'review_work'):
            continue
        for choice in receipt['value'].get('items', []):
            item = by_id.get(choice['task_id'])
            if item is None or choice['work_id'] != item['work_id']:
                continue
            review = dict(owner_work_id=owner_id, step_binding=step_binding,
                result_binding=receipt['result_binding'], application=receipt['application'], choice=deepcopy(choice))
            item['review'] = _require_reference_review(db, version, item, review)
    for item in old:
        item.setdefault('review', None)
    packet['history_items'] = old
    packet['review_scope'] = _round_scope(current)
    packet.pop('binding'); packet.pop('authorized_to_execute')
    return dict(packet, binding=seal(packet), authorized_to_execute=False)


def require_binding_protocol(protocol):
    if protocol not in (None, SUMMARY_BINDING_PROTOCOL):
        raise ValueError('unknown summary binding protocol')
    return protocol


def bind_summary(packet, raw, protocol=None):
    """Resolve current submission identities while retaining the lead's review choices."""
    require_binding_protocol(protocol)
    effective = deepcopy(raw)
    if protocol is None or not isinstance(effective, dict):
        return effective
    items = packet['items']
    for choice in effective.get('items', []) if isinstance(effective.get('items'), list) else []:
        if not isinstance(choice, dict):
            continue
        matches = [item for item in items if item['task_id'] == choice.get('task_id')]
        if len(matches) != 1:
            raise ValueError('summary item has no unique current task')
        current = matches[0]
        if any(key in choice and choice[key] != current[key] for key in ('role', 'work_id')):
            raise ValueError('summary must reference the exact task role and submission')
        choice.setdefault('role', current['role'])
        choice.setdefault('work_id', current['work_id'])
        if isinstance(choice.get('delivery'), dict):
            if 'work_id' in choice['delivery'] and choice['delivery']['work_id'] != current['work_id']:
                raise ValueError('delivery assessment needs exact task submission')
            choice['delivery'].setdefault('work_id', current['work_id'])
    for field in ('plan_selection', 'exit_request'):
        selected = effective.get(field)
        if not isinstance(selected, dict):
            continue
        for role in ('data', 'method'):
            work = selected.get(role + '_work_id')
            if work is None:
                continue
            matches = [item for item in available_items(packet) if item['role'] == role and item['state'] == 'returned'
                       and item['work_id'] == work]
            if len(matches) != 1:
                raise ValueError('summary selection has no unique current role submission')
            task_key = role + '_task_id'
            if task_key in selected and selected[task_key] != matches[0]['task_id']:
                raise ValueError('summary selection task conflicts with its selected submission')
            selected[task_key] = matches[0]['task_id']
    return effective


def apply_binding_schema(schema, protocol):
    require_binding_protocol(protocol)
    if protocol is None:
        return
    for definition, fields in (('Item', ('role', 'work_id')), ('Delivery', ('work_id',)),
                               ('PlanSelection', ('data_task_id', 'method_task_id')),
                               ('ExitRequest', ('data_task_id', 'method_task_id'))):
        if definition in schema['$defs']:
            required = schema['$defs'][definition]['required']
            schema['$defs'][definition]['required'] = [key for key in required if key not in fields]


class Delivery(Contract):
    scope: Literal["required", "side", "unknown"]
    status: Literal["satisfied", "blocked", "unknown"]
    work_id: Text | None


class PlanSelection(Contract):
    data_task_id: Text
    data_work_id: Text
    method_task_id: Text
    method_work_id: Text


class ExitRequest(PlanSelection):
    limit_index: int = Field(ge=0)
    alternatives_insufficient: Text


class Item(Contract):
    task_id: Text
    work_id: Text | None
    role: Text
    outcome: Literal["adopt", "maintain", "unresolved"]
    reason: Text
    basis: Text
    delivery: Delivery | None = None
    plan_readiness: Literal["ready", "blocked", "unknown"] | None = None


class InternalCheck(Contract):
    source_task_id: Text
    source_work_id: Text
    data_task_id: Text
    data_work_id: Text
    operation: Literal["lookup_industry_index", "members", "minute_window", "trade_window", "trade_candidates",
                       "listing_lookup"]
    limit_index: int | None = Field(default=None, ge=0)
    reuse_result_ref: Text | None = None


USER_REQUEST_PROTOCOL = 'owner_user_request_v1'


class UserRequest(Contract):
    kind: Literal['intent', 'material', 'permission']
    question: str = Field(min_length=1, max_length=2000)
    reason: str = Field(min_length=1, max_length=2000)
    refs: list[str] = Field(min_length=1, max_length=32)
    impact: str = Field(min_length=1, max_length=2000)
    scope: str | None = Field(default=None, max_length=2000)

    @model_validator(mode='after')
    def concrete_safe_request(self):
        for value in (self.question,self.reason,self.impact,self.scope):
            if value is not None and (not value.strip() or value != value.strip()
                    or re.search(r'[\x00-\x1f\x7f]|(?:[a-z]:[\\/]|\\\\|(?:https?|file)://)|(?:^|\s)/[^ ]+/',value,re.I)):
                raise ValueError('user request requires safe concrete text without paths or raw payloads')
        if self.kind != 'intent' and self.scope is None:
            raise ValueError('material and permission requests require an explicit local scope')
        if len(set(self.refs)) != len(self.refs) or any(not ref.strip() for ref in self.refs):
            raise ValueError('user request requires distinct evidence refs')
        return self


class Summary(Contract):
    items: list[Item] = Field(min_length=1)
    next_step: Literal["prepare_plan", "ask_user", "wait_material", "stop_round", "check_internal"]
    reason: Text
    exit_request: ExitRequest | None = None
    intraday_recipe_ref: Text | None = None
    internal_check: InternalCheck | None = None
    plan_selection: PlanSelection | None = None
    user_request: UserRequest | None = None


class DesignRevision(Contract):
    clarification_binding: Text
    design: ResearchDesign


class ContinuedSummary(Summary):
    design_revision: DesignRevision | None = None


def owner_value(business,raw):
    """Validate against the actual issued contract, preserving its frozen defaults."""
    from jsonschema import Draft202012Validator, ValidationError as SchemaValidationError
    schema=business['schema']
    Draft202012Validator.check_schema(schema)
    try:
        Draft202012Validator(schema).validate(raw)
    except SchemaValidationError as error:
        raise ValueError('owner summary reply violates its actual frozen schema') from error
    value=summary_contract(business['evidence']).model_validate(raw).model_dump()
    # Keep the original model defaults (some optional operators were hidden by
    # the issued schema). Only this new capability is absent from old contracts.
    if 'user_request' not in schema['properties']:
        value.pop('user_request')
    return value


class DesignRevisionRejected(ValueError):
    def __init__(self, issues):
        super().__init__('revised design requires exact clarification, current evidence and read-only scope')
        self.issues = issues


def summary_contract(packet):
    return ContinuedSummary if packet.get('user_clarifications') else Summary


DESIGN_REFERENCE_SCOPE_PROTOCOL = 'summary_design_reference_scope_v1'


def design_revision_refs(packet):
    return sorted(set(packet['materials']) | {
        'peer:' + item['request_id'] for item in packet['peer_assistance'] if item['state'] == 'returned'})


def design_reference_scope(packet):
    if not packet.get('user_clarifications'):
        raise ValueError('design reference scope requires a continued summary')
    return dict(protocol=DESIGN_REFERENCE_SCOPE_PROTOCOL, refs=design_revision_refs(packet))


def selected_pair(packet, summary):
    selection = summary.get("plan_selection")
    if selection is None:
        return None
    if packet['pending_peer_updates']:
        raise ValueError('peer updates require a lead disposition before selecting plan work')
    selected = PlanSelection.model_validate(selection)
    items = {item["task_id"]: item for item in available_items(packet)}
    pair = []
    for role in ("data", "method"):
        item = items.get(getattr(selected, role + "_task_id"))
        if (not item or item["role"] != role or item["state"] != "returned" or item.get('replaced_by')
                or item["work_id"] != getattr(selected, role + "_work_id")):
            raise ValueError("plan selection requires exact current data and method submissions")
        pair.append(item)
    data, method = pair
    if not _shared_source(packet, data, method):
        raise ValueError("selected data evidence must be visible in the method task scope")
    return data, method


def _shared_source(packet, data, method):
    refs = set(data["reply"]["refs"])
    for limit in data["reply"].get("limits", []):
        refs.update(limit["refs"])
    refs.discard("_question")
    # _packet proves each submission's frozen scope, including derived evidence.
    data_scope = data['material_scope']
    method_scope = method['material_scope']
    if not refs or not refs <= data_scope['materials'].keys() or not refs <= method_scope['materials'].keys():
        return False
    return all(data_scope['materials'][ref] == method_scope['materials'][ref]
               and data_scope['source_versions'][ref] == method_scope['source_versions'][ref]
               for ref in refs)


def intraday_recipes(packet):
    return {r["preview_hash"]: r for item in packet["items"]
            if item["role"] == "method" and item["state"] == "returned"
            for r in item.get("local_read_evidence", []) if r.get("status") == "recipe_prechecked"}


def internal_check_options(packet, data_task_id):
    wire = packet["materials"].get("intraday_catalogue")
    data = next((i for i in packet["items"] if i["task_id"] == data_task_id
                 and i["role"] == "data" and i["state"] == "returned"), None)
    if wire is None or data is None or "intraday_catalogue" not in data['refs']:
        return {}
    partitions = json.loads(wire)["partitions"]
    allowed = {p.get("reading_contract", {}).get(k) for p in partitions
               for k in ("read_operation", "candidate_operation")}
    tried = {r.get("operation") for r in data.get("local_read_evidence", [])}
    return {op: indices for op in ("lookup_industry_index", "members", "minute_window", "trade_window", "trade_candidates",
                                   "listing_lookup")
            if op in allowed and op not in tried
            if (indices := [i for i, limit in enumerate(data["reply"]["limits"])
                            if limit.get("recheck") and "intraday_catalogue" in limit["refs"]])}


def method_evidence_need(packet, method_task_id, data_task_id):
    wire = packet["materials"].get("intraday_catalogue")
    if wire is None or not any(row.get("reading_contract", {}).get("read_operation") == "minute_window"
                               for row in json.loads(wire)["partitions"]):
        return None
    items = {i["task_id"]: i for i in packet["items"] if i["state"] == "returned"}
    data, method = items.get(data_task_id), items.get(method_task_id)
    if (not data or not method or data["role"] != "data" or method["role"] != "method"
            or not _shared_source(packet, data, method) or any(
                "intraday_catalogue" not in items[task]['refs'] for task in (data_task_id, method_task_id))):
        return None
    return method["reply"].get("evidence_need")


def internal_check_candidates(packet):
    candidates = []
    data_items = [i for i in packet["items"] if i["role"] == "data" and i["state"] == "returned"]
    for data in data_items:
        selected = dict(data_task_id=data["task_id"], data_work_id=data["work_id"])
        for operation, indices in internal_check_options(packet, data["task_id"]).items():
            for index in indices:
                candidates.append(dict(selected, source_task_id=data["task_id"], source_work_id=data["work_id"],
                                       operation=operation, limit_index=index, reuse_result_ref=None))
        for method in packet["items"]:
            if method["role"] != "method" or method["state"] != "returned":
                continue
            need = method_evidence_need(packet, method["task_id"], data["task_id"])
            if need:
                candidates.append(dict(selected, source_task_id=method["task_id"], source_work_id=method["work_id"],
                                       operation=need["operation"], limit_index=None, reuse_result_ref=None))
    checked = [(evidence, operation) for evidence in packet.get('internal_reviews', [])
               for operation in evidence['checked_operations']]
    return [candidate for candidate in candidates if not any(candidate['operation'] == operation
            and all(candidate[key] == evidence[key] for key in ('data_task_id', 'data_work_id',
                'source_task_id', 'source_work_id', 'limit_index')) for evidence, operation in checked)]


def admitted_fixed_spec(packet):
    # The round context only attaches this sealed spec after checking registered-source admission.
    wire = packet["materials"].get("description_spec")
    if wire is None:
        return False
    material = json.loads(wire)
    spec = material["spec"]
    if (material["binding"] != seal(spec) or spec["schema"] != "team_description_spec_v1"
            or spec["question"] != packet["question"]
            or not all(spec[k] for k in ("source_ref", "registration_ref", "admission_ref"))):
        raise ValueError("invalid fixed plan admission evidence")
    return True


def confirmed_association_scope(packet):
    try:
        directory = json.loads(packet["materials"].get("dataset", "{}"))
    except (TypeError, ValueError):
        return False
    return isinstance(directory, dict) and isinstance(directory.get("confirmed_association"), dict)


def output_schema(packet):
    schema = summary_contract(packet).model_json_schema()
    schema['$defs']['UserRequest']['properties']['refs']['items']['enum']=sorted(packet['materials'])
    local_refs = intraday_recipes(packet)
    if local_refs:
        schema["properties"]["intraday_recipe_ref"]["anyOf"][0]["enum"] = sorted(local_refs)
    else:
        schema["properties"].pop("intraday_recipe_ref")
    candidates = internal_check_candidates(packet)
    if candidates:
        internal = schema["$defs"]["InternalCheck"]
        internal["anyOf"] = [dict(properties={key: dict(const=value) for key, value in item.items()
                                                if key != "reuse_result_ref"}) for item in candidates]
        if windows := packet.get("method_reuse_windows"):
            internal["properties"]["reuse_result_ref"]["anyOf"][0]["enum"] = sorted(windows)
        else:
            internal["properties"].pop("reuse_result_ref")
    else:
        schema["properties"].pop("internal_check")
        schema["$defs"].pop("InternalCheck")
        schema["properties"]["next_step"]["enum"].remove("check_internal")
    tasks = [item["task_id"] for item in packet["items"]]
    schema["$defs"]["Item"]["properties"]["task_id"]["enum"] = tasks
    schema["properties"]["items"].update(minItems=len(tasks), maxItems=len(tasks), allOf=[
        {"contains": {"properties": {"task_id": {"const": task}}, "required": ["task_id"]},
         "minContains": 1, "maxContains": 1} for task in tasks])
    admitted = admitted_fixed_spec(packet)
    if admitted:
        schema["properties"]["next_step"]["enum"].remove("wait_material")
    if packet.get('review_scope',{}).get('mode')=='incomplete_resolution':
        schema['properties']['next_step']['enum']=['ask_user','wait_material','stop_round']
    return schema


def assigned_roles(packet):
    return [item["role"] for item in packet["items"]]


def validate_admission_choice(packet, response):
    internal = response.internal_check
    if internal is not None:
        selected = internal.model_dump()
        reuse = selected.pop("reuse_result_ref")
        candidates = [{k: v for k, v in item.items() if k != "reuse_result_ref"}
                      for item in internal_check_candidates(packet)]
        adopted = {item.task_id for item in response.items if item.outcome == "adopt"}
        if (response.next_step != "check_internal" or response.exit_request is not None
                or selected not in candidates or {internal.source_task_id, internal.data_task_id} - adopted):
            raise ValueError("internal check requires adopted exact source submissions")
        if reuse is not None:
            data = next(i for i in packet["items"] if i["task_id"] == internal.data_task_id)
            if (internal.source_task_id == internal.data_task_id or reuse not in packet.get("method_reuse_windows", {})
                    or reuse not in {r.get("result_ref") for r in data.get("local_read_evidence", [])}):
                raise ValueError("internal reuse must belong to selected data submission")
    elif response.next_step == "check_internal":
        raise ValueError("internal check requires an explicit source selection")
    selection = selected_pair(packet, response.model_dump())
    if response.next_step == "prepare_plan":
        if selection is None:
            raise ValueError("plan preparation requires explicit task and work selection")
        selected_tasks = {item["task_id"] for item in selection}
        assessments = effective_choices(packet, response.model_dump())
        if selected_tasks - set(assessments):
            raise ValueError('selected plan submissions lack exact applied assessments')
        choices = [Item.model_validate(assessments[task]) for task in selected_tasks]
        if any(i.outcome != "adopt" for i in choices):
            raise ValueError("selected plan submissions must be adopted")
        historical = {item['task_id'] for item in packet.get('history_items', [])}
        if any(choice.task_id in historical and (choice.plan_readiness != 'ready'
                or choice.delivery is not None and choice.delivery.scope == 'required' and choice.delivery.status == 'blocked')
                for choice in choices):
            raise ValueError('historical plan submissions require an applied ready assessment')
        if confirmed_association_scope(packet) and any(
                i.plan_readiness != "ready" or (i.delivery and i.delivery.scope == "required" and i.delivery.status == "blocked")
                for i in choices):
            raise ValueError("selected data and method need ready assessments")
    elif response.plan_selection is not None:
        raise ValueError("plan selection belongs to prepare_plan")
    choice = response.intraday_recipe_ref
    if choice is not None:
        recipes = intraday_recipes(packet)
        method = selection[1] if selection is not None else None
        if (response.next_step != "prepare_plan" or choice not in recipes or not method
                or not any(r.get("preview_hash") == choice for r in method.get("local_read_evidence", []))):
            raise ValueError("intraday preview must belong to the selected method submission")
    elif response.next_step == "prepare_plan" and "intraday_catalogue" in packet["materials"]:
        from .team_design_handoff import adopted
        if adopted(packet, response.model_dump()) is None:
            raise ValueError("intraday plan requires a prechecked preview or adopted design")
    if admitted_fixed_spec(packet) and response.next_step == "wait_material":
        raise ValueError("registered method admission passed; uncomputed results are not missing material")


class _VersionChanged(ValueError):
    pass


def _subject(project):
    return ["team_dispatch_summary_v1", project]


def _saved(db, project, receipt=None):
    rows = specialist_rounds.history(db, _subject(project))
    if receipt is not None:
        matches = [row for row in rows if row['binding'] == receipt]
        if len(matches) != 1:
            raise ValueError('summary has no exact historical saved receipt')
        return matches[0]
    return rows[-1] if rows else None


def _issued_subject(version):
    return ['team_summary_evidence', version]


def _references(value):
    """Only typed identity/version fields are provenance, never role prose."""
    if isinstance(value, dict):
        found = set()
        opaque = {'materials','sources','raw','reply','proposal','rendered_text','reason','basis',
                  'instruction','schema','safe_errors','errors','text','finding','initial_answer',
                  'minimum_delivery','goal','completion_criteria','assignment','question','value'}
        identities = {'binding','parent','work_id','message_id','task_id','request_id','owner_work_id',
                      'origin_ticket','ticket','ref','result_ref','previous_summary_receipt'}
        for key, item in value.items():
            if key in ('source_versions','material_versions'):
                found.update(item.values())
            elif key in opaque:
                continue
            elif key in identities or key.endswith('_binding') or key.endswith('_head'):
                if isinstance(item, str) and len(item) == 64:
                    found.add(item)
                elif isinstance(item, (dict,list)):
                    found.update(_references(item))
            elif isinstance(item, (dict,list)):
                found.update(_references(item))
        return found
    if isinstance(value, list):
        return set().union(*(_references(item) for item in value)) if value else set()
    return set()


def _row_keys(row):
    event = row['event']
    packet = event.get('packet', {})
    return {row['binding'], *(value for value in
        (event.get('step_binding'), event.get('claim_binding'), packet.get('binding'),
         event.get('origin', {}).get('request_binding'))
        if isinstance(value, str))}


def _side_manifest(db, version, evidence, round_rows, workspace_rows):
    """Locate actual referenced side journals; no replay of other domains' state."""
    groups = {}
    from .team_supplement_summary import subject_allowed
    excluded = (dispatch._subject(version), ws._subject(round_rows[0]['event']['notebook']))
    if not evidence.get('supplement_reviews') and not evidence.get('pending_supplement_reviews') and not evidence.get('contract_continuations'):
        excluded += (_issued_subject(version), _subject(version))
    for _, body in db.execute('SELECT binding,body FROM specialist_rounds'):
        subject = json.loads(body)['decision']['subject']
        if subject in excluded or not subject_allowed(db, version, subject):
            continue
        key = canonical(subject)
        if key not in groups:
            groups[key] = specialist_rounds.history(db, subject)
    references = _references([evidence, [row['event'] for row in round_rows],
                          [row['event'] for row in workspace_rows]])
    return _manifest_closure(groups, references)


def _manifest_closure(groups, references):
    chosen = {}
    while True:
        before = len(chosen)
        for rows in groups.values():
            matches = [index for index, row in enumerate(rows) if _row_keys(row) & references]
            if not matches:
                continue
            for row in rows[:max(matches)+1]:
                if row['binding'] not in chosen:
                    chosen[row['binding']] = row
                    references.update(_references(row))
        if len(chosen) == before:
            break
    return sorted([dict(subject=row['decision']['subject'], binding=row['binding'])
                   for row in chosen.values()], key=canonical)


def _eligible(db, version, state, evidence):
    if evidence.get('pending_coordinations'):
        return False
    from . import team_stalled_work
    from . import team_consultation
    if team_consultation.pending_owner_terminals(db,version):return False
    if evidence.get('pending_supplement_reviews') or any(
            item['decision']['action'] == 'request_revision' and item['new_work_id'] is None
            for item in evidence.get('supplement_reviews', [])):
        return False
    for record in team_stalled_work.owner_records(db,version):
        if record['owner_result'] is None or record['application'] is None:
            return False
        try:
            team_stalled_work.require_owner_review(db,version,record['row']['binding'],record['owner_result']['binding'])
        except (ValueError,KeyError,TypeError):
            return False
    tasks = list(state['tasks'].values())
    reviewable = any(task['state'] in ('returned', 'failed') for task in tasks) or (
        any(task['state'] == 'stopped' for task in tasks)
        and all(task['state'] in ('stopped', 'blocked') for task in tasks))
    if (state['phase'] != 'primary_assigned' or state['state'] != 'awaiting_summary'
            or not reviewable or evidence['pending_peer_updates']):
        return False
    from . import team_rejection
    from app.api.research_role_transport import task_ticket
    project = dispatch._history(db, version)[0]['event']['project']
    for task in tasks:
        if task['state'] != 'failed':
            continue
        sent = dispatch._sent(dispatch._history(db, version), task['task_id'])
        if sent is None:
            continue
        ticket = task_ticket(project, version, sent['request'])
        for stage in ('primary', 'assistance', 'task_action'):
            family = team_rejection.replay(db, version, stage, ticket)
            if family is not None and family['status'] != 'accepted':
                return False
    return True


def facts(db, version, *, frozen_legacy=False):
    """Actual owner facts may include unfinished helpers; eligibility is separate."""
    from . import team_owner_work as owner
    with owner._read_snapshot(db), proof_scope(db):
        rows = dispatch._history(db, version)
        state = dispatch._state(rows)
        evidence = _facts_packet(db, version, rows, state)
        if not frozen_legacy:
            evidence = _round_packet(db, version, evidence)
        return dict(phase=state['phase'], round_state=state['state'],
                    eligible=_eligible(db, version, state, evidence), evidence=evidence)


def capture(db, version):
    """Issue only evidence built here, in the same write transaction as its heads."""
    with dispatch._write(db):
        current = facts(db, version)
        if current['evidence'].get('review_scope', {}).get('protocol') != ROUND_REVIEW_PROTOCOL:
            raise ValueError('new summary issuance requires an actual published research round')
        rows = dispatch._history(db, version)
        notebook = rows[0]['event']['notebook']
        journal = specialist_rounds.history(db, ws._subject(notebook))
        provenance = dict(dispatch_binding=rows[-1]['binding'], workspace_binding=journal[-1]['binding'],
            records=_side_manifest(db, version, current['evidence'], rows, journal))
        event = dict(op='capture', **current, provenance=provenance,
            eligibility_protocol='terminal_failures_reviewable_v2')
        subject = _issued_subject(version)
        prior = specialist_rounds.history(db, subject)
        same = [row for row in prior if row['event'] == event]
        if same:
            return require_issued(db, version, same[0]['binding'])
        from .team_disposition import _append
        binding = _append(db, subject, prior, event)
        return require_issued(db, version, binding)


def _manifest_records(db, version, manifest):
    if (not isinstance(manifest, list) or manifest != sorted(manifest, key=canonical)
            or len({canonical(item) for item in manifest}) != len(manifest)):
        raise ValueError('issued evidence has a noncanonical original-record manifest')
    found, groups = {}, {}
    for locator in manifest:
        if set(locator) != {'subject', 'binding'}:
            raise ValueError('issued evidence has an invalid record locator')
        subject = locator['subject']
        from .team_supplement_summary import subject_allowed
        if not subject_allowed(db, version, subject):
            raise ValueError('issued evidence record belongs to another review')
        key = canonical(subject)
        if key not in groups:
            groups[key] = specialist_rounds.history(db, subject)
        rows = groups[key]
        matches = [row for row in rows if row['binding'] == locator['binding']]
        if len(matches) != 1:
            raise ValueError('issued evidence lost an actual referenced original')
        found[locator['binding']] = matches[0]
    for rows in groups.values():
        positions = [index for index, row in enumerate(rows) if row['binding'] in found]
        if positions and any(row['binding'] not in found for row in rows[:max(positions)+1]):
            raise ValueError('issued evidence omits an original-record ancestor')
    return found


def _owner_original(records, receipt):
    from . import team_owner_work as owner, team_rejection
    result = records.get(receipt['result_binding'])
    claims = [row for row in records.values() if row['event'].get('op') == 'claim'
              and row['event'].get('packet', {}).get('binding') == receipt['step_binding']]
    if result is None or len(claims) != 1:
        raise ValueError('issued evidence has no original owner claim and result')
    event, packet = result['event'], claims[0]['event']['packet']
    applications = [row['event'] for row in records.values() if row['event'].get('op') == 'application'
                    and row['decision']['subject'] == result['decision']['subject']
                    and row['event'].get('step_binding') == receipt['step_binding']]
    kind, value = owner._parse(packet, event['raw'])
    if (event['status'] != 'accepted' or event['producer'] != receipt['producer']
            or kind != receipt['output_kind'] or value != receipt['value']
            or receipt['owner_work_id'] != packet['owner_work_id']
            or owner.ticket(packet) != claims[0]['event']['ticket']
            or applications != [dict(op='application', step_binding=receipt['step_binding'], application=receipt['application'])]):
        raise ValueError('issued evidence owner differs from its actual accepted application')
    team_rejection._producer(receipt['producer'], 'owner_work', owner.ticket(packet))
    return packet


def _pending_at_prefix(rows, state, workspace):
    """Derive unread business messages from this exact work/dispatch prefix."""
    acknowledgements = {}
    for row in rows:
        event = row['event']
        if event['op'] not in ('peer_updates_maintained', 'peer_revision_accepted'):
            continue
        reviewed_work = event['new_work_id'] if event['op'] == 'peer_revision_accepted' else event['source']['old_work_id']
        acknowledgements.setdefault((event['task_id'], reviewed_work), set()).update(
            (item['request_id'], item['message_id']) for item in event['source']['updates'])
    pending = []
    for task_id, job in state['tasks'].items():
        if job['state'] != 'returned':
            continue
        revision = job.get('peer_revision')
        if revision and not revision.get('accepted_binding'):
            pending.append(revision['source'])
            continue
        work = workspace['work'][job['work_id']]
        frozen = json.loads(work['packet']['assignment'])['peer_messages']
        seen = {(request_id, message['message_id']) for request_id, messages in frozen.items() for message in messages}
        seen |= acknowledgements.get((task_id, job['work_id']), set())
        updates = [dict(request_id=row['event']['request_id'], message_id=row['event']['message_id'])
            for row in rows if row['event'].get('task_id') == task_id
            and row['event']['op'] in ('peer_reply','peer_failure','peer_repair_reply','peer_disposition','peer_reassignment')
            and (row['event']['request_id'], row['event']['message_id']) not in seen]
        if updates:
            pending.append(dict(task_id=task_id, old_work_id=job['work_id'], request_binding=job['binding'], updates=updates))
    return pending


def _issued_proof(db, version, row):
    event = row['event']
    required = {'op', 'phase', 'round_state', 'eligible', 'evidence', 'provenance'}
    if (set(event) not in (required, required | {'eligibility_protocol'}) or event['op'] != 'capture'
            or 'eligibility_protocol' in event and event['eligibility_protocol'] != 'terminal_failures_reviewable_v2'):
        raise ValueError('not an issued summary evidence record')
    provenance, packet = event['provenance'], event['evidence']
    if set(provenance) != {'dispatch_binding', 'workspace_binding', 'records'}:
        raise ValueError('issued summary provenance changed')
    expected_hash = seal({key:value for key,value in packet.items() if key not in ('binding','authorized_to_execute')})
    if packet['binding'] != expected_hash or packet['authorized_to_execute'] is not False:
        raise ValueError('issued summary evidence hash or authority changed')
    all_rows = dispatch._history(db, version)
    positions = [index for index, item in enumerate(all_rows) if item['binding'] == provenance['dispatch_binding']]
    if len(positions) != 1:
        raise ValueError('issued evidence has no actual round prefix')
    rows = all_rows[:positions[0]+1]
    state = dispatch._state(rows)
    notebook = state['notebook']
    journal = specialist_rounds.history(db, ws._subject(notebook))
    ends = [index for index, item in enumerate(journal) if item['binding'] == provenance['workspace_binding']]
    if len(ends) != 1:
        raise ValueError('issued evidence has no actual workspace prefix')
    journal = journal[:ends[0]+1]
    workspace = ws.view_at(db, notebook, provenance['workspace_binding'])
    if packet.get('user_clarifications', []) != _user_clarifications(db, version, rows):
        raise ValueError('issued user clarification differs from its dispatch prefix')
    from . import team_context_reassessment
    if packet.get('context_reassessments', []) != team_context_reassessment.summary_records(db, version, rows):
        raise ValueError('issued context reassessment differs from its actual prefix')
    from . import team_method_capability_reassessment
    if packet.get('method_capability_reassessments', []) != team_method_capability_reassessment.summary_records(db, version, rows):
        raise ValueError('issued method capability reassessment differs from its actual prefix')
    from . import team_platform_capability_reassessment
    if packet.get('platform_capability_reassessments', []) != team_platform_capability_reassessment.summary_records(db, version, rows):
        raise ValueError('issued platform capability reassessment differs from its actual prefix')
    from . import team_user_delivery_intent
    if packet.get('user_delivery_intents', []) != team_user_delivery_intent.summary_records(db, version, rows):
        raise ValueError('issued user delivery intent differs from its actual prefix')
    from . import team_technical_repair
    if packet.get('technical_repairs', []) != team_technical_repair.summary_records(db, version, rows):
        raise ValueError('issued technical repair differs from its actual prefix')
    if packet.get('internal_reviews', []) != _internal_reviews(db, version, rows):
        raise ValueError('issued internal reviews differ from their dispatch prefix')
    from . import team_supplement_summary
    actual_supplements = team_supplement_summary.records(db, version, rows)
    actual_pending = team_supplement_summary.pending_sources(db, version, rows, workspace_binding=provenance['workspace_binding'])
    if (packet.get('supplement_reviews', []) != actual_supplements
            or packet.get('pending_supplement_reviews', []) != actual_pending):
        raise ValueError('issued supplement facts differ from their actual dispatch and owner prefix')
    from . import team_work_assignment
    if packet.get('owner_assignments', []) != team_work_assignment.summary_records(db, version, rows):
        raise ValueError('issued owner assignments differ from their actual applied prefix')
    from . import team_contract_continuation
    if packet.get('contract_continuations', []) != team_contract_continuation.summary_records(
            db, version, workspace_binding=provenance['workspace_binding']):
        raise ValueError('issued contract continuation differs from its actual workspace prefix')
    pending = _pending_at_prefix(rows, state, workspace)
    if packet['pending_peer_updates'] != pending:
        raise ValueError('issued evidence pending updates differ from the actual work and acknowledgement prefix')
    seed = journal[0]
    if (packet['round_head'] != provenance['dispatch_binding'] or packet['notebook_head'] != provenance['workspace_binding']
            or event['phase'] != state['phase'] or event['round_state'] != state['state']
            or packet['project'] != version or packet['question'] != rows[0]['event']['question']
            or packet['version'] != seed['event']['version'] or packet['material_version'] != seed['binding']
            or packet['materials'] != seed['event']['sources'] or packet['first_reply'] != state['first_reply']
            or packet['primary_publication'] != state['primary_publication']):
        raise ValueError('issued evidence differs from actual prepared roots and round heads')
    records = _manifest_records(db, version, provenance['records'])
    groups = {}
    for original in records.values():
        key = canonical(original['decision']['subject'])
        groups.setdefault(key, [])
    for key in groups:
        groups[key] = [original for original in specialist_rounds.history(db, json.loads(key))
                       if original['binding'] in records]
    references = _references([packet, [original['event'] for original in rows],
                          [original['event'] for original in journal]])
    if _manifest_closure(groups, references) != provenance['records']:
        raise ValueError('issued evidence manifest includes an unrelated original')
    for original in records.values():
        frozen = original['event'].get('packet', {})
        if (frozen.get('stage_origin', {}).get('stage') == 'summary'
                and frozen.get('current_business_request', {}).get('issued_binding') == row['binding']):
            raise ValueError('issued evidence contains its own future owner step')
    statuses = [job['state'] for job in state['tasks'].values()]
    reviewable = 'returned' in statuses or ('stopped' in statuses and all(value in ('stopped','blocked') for value in statuses))
    if event.get('eligibility_protocol') == 'terminal_failures_reviewable_v2':
        reviewable = reviewable or 'failed' in statuses
    active_repairs = False
    for job in state['tasks'].values():
        if job['state'] != 'failed':
            continue
        related = [original for original in records.values()
            if original['decision']['subject'][0] == 'team_rejection_v1'
            and original['decision']['subject'][2] in ('primary','assistance','task_action')
            and original['event'].get('origin', {}).get('task_id') == job['task_id']]
        for first_rejection in related:
            subject = first_rejection['decision']['subject']
            family = groups[canonical(subject)]
            results = [original['event']['status'] for original in family if original['event']['op'] == 'result']
            if not results or results[-1] != 'accepted':
                active_repairs = True
    eligible = (state['phase'] == 'primary_assigned' and state['state'] == 'awaiting_summary'
                and reviewable and not pending and not active_repairs and not actual_pending
                and not any(item['decision']['action'] == 'request_revision' and item['new_work_id'] is None
                            for item in actual_supplements))
    if event['eligible'] is not eligible:
        raise ValueError('issued eligibility differs from its actual terminal facts')
    primary = {key:job for key,job in state['tasks'].items() if job['kind'] == 'primary'}
    assistance = {key:job for key,job in state['tasks'].items() if job['kind'] == 'assistance'}
    primary_items = packet['items']
    if 'review_scope' in packet:
        from . import team_research_rounds
        scope = packet['review_scope']
        prefix = {record['binding'] for record in rows}
        published = team_research_rounds.rounds(db, version, rows[0]['event']['project'],dispatch_prefix=prefix)
        applicable = [value for value in published.values() if value['publication_binding'] in prefix]
        current_round = applicable[-1] if applicable else None
        if (scope.get('protocol') != ROUND_REVIEW_PROTOCOL or current_round is None
                or current_round['round_id'] != scope['round_id']
                or scope != _round_scope(current_round)
                or scope['publication_binding'] not in prefix
                or [item['task_id'] for item in packet['items']] != scope['task_ids']):
            raise ValueError('issued review differs from its actual published main task set')
        primary_items = [*packet['history_items'], *packet['items']]
        for item in packet['history_items']:
            if item.get('review') is not None:
                _require_reference_review(db, version, item, item['review'])
    if (len(primary_items) != len(primary) or {item['task_id'] for item in primary_items} != set(primary)
            or [item['task_id'] for item in packet['peer_assistance']] != list(assistance)):
        raise ValueError('issued evidence does not cover every actual task exactly once')
    for item in [*primary_items, *packet['peer_assistance']]:
        task_id = item['task_id']
        job = state['tasks'][task_id]
        for key in ('role','state','request_binding','work_id','reply','error'):
            expected = job.get('binding') if key == 'request_binding' else job.get(key)
            if item.get(key) != expected:
                raise ValueError('issued task differs from its actual dispatch state and submission')
        if job['kind'] == 'primary':
            if item['peer_review_pending'] != job.get('peer_review_pending', {}):
                raise ValueError('issued task unreviewed message status differs from its actual prefix')
            for key in ('kind','goal','completion_criteria','assignment','refs','depends_on','predecessor_task_id',
                        'creator','creator_application','successor_spec'):
                if item[key] != job[key]:
                    raise ValueError('issued task scope or lineage differs from its actual assignment')
        else:
            if item['parent_origin'] != job['parent_origin'] or item['parent_task_id'] != job['parent_task_id'] or item['request_id'] != job['request_id']:
                raise ValueError('issued helper changed its actual parent identity')
            subject = ['team_peer_request_v1', version, job['request_id']]
            messages = [dict(original['event'], message_id=original['binding']) for original in records.values()
                        if original['decision']['subject'] == subject and original['event']['op'] in
                        ('answer','repair_answer','failure','disposition','reassignment')]
            actual_messages = [dict(original['event'], message_id=original['binding'])
                for original in specialist_rounds.history(db, subject) if original['binding'] in records
                and original['event']['op'] in ('answer','repair_answer','failure','disposition','reassignment')]
            if item['messages'] != actual_messages or len(messages) != len(actual_messages):
                raise ValueError('issued helper messages differ from the original consultation')
        if job['state'] != 'returned':
            continue
        work = workspace['work'].get(job['work_id'])
        sent = dispatch._sent(rows, task_id)
        if (work is None or sent is None or work['packet'] != sent['task'] or work['role'] != job['role']
                or work['target'] != 'task/'+task_id or work['id'] != seal({key:value for key,value in work.items() if key != 'id'})
                or work['raw']['receipt']['raw'] != job['reply'] or work['raw']['reply_hash'] != seal(job['reply'])):
            raise ValueError('issued evidence work differs from its actual original receipt')
        scope = dict(materials=dict(work['packet']['materials'], **{ref:source['value'] for ref,source in work['source_scope'].items()}),
            source_versions=dict(work['packet']['material_versions'], **{ref:source['version'] for ref,source in work['source_scope'].items()}))
        if (item['material_scope'] != scope or any(workspace['sources'].get(ref) != value
                or workspace['source_versions'].get(ref) != scope['source_versions'][ref] for ref,value in scope['materials'].items())):
            raise ValueError('issued work source values or versions differ from the actual workspace prefix')
        if job['kind'] == 'primary' and (item['proposal'] != work['proposal'] or any(item[key] != value for key,value in ws.work_basis(work).items())):
            raise ValueError('issued work proposal differs from its actual normalized result')
    lead_packet = _owner_original(records, packet['lead_owner_receipt'])
    scope = {key:lead_packet[key] for key in ('materials','source_versions','input_origins')}
    if packet['lead_input_scope'] != scope or state['primary_publication']['event']['input_scope_fingerprint'] != seal(scope):
        raise ValueError('issued first publication lost its full actual owner scope')
    return row


def require_issued(db, version, issued_binding, *, current=False):
    proofs = getattr(db, 'proofs', None) if db.in_transaction else None
    scope = _summary_proof_call.get()
    if proofs is None and scope is not None and scope['db'] is db and db.in_transaction:
        if scope['changes'] != db.total_changes:
            scope['memo'].clear()
            scope['changes'] = db.total_changes
        proofs = scope['memo']
    key = ('team_issued_summary', version, issued_binding)
    row = proofs.get(key) if proofs is not None else None
    if row is None:
        rows = specialist_rounds.history(db, _issued_subject(version))
        matches = [row for row in rows if row['binding'] == issued_binding]
        if len(matches) != 1:
            raise ValueError('summary has no exact issued evidence record')
        changes = db.total_changes
        row = _issued_proof(db, version, matches[0])
        if scope is not None and scope['db'] is db and (
                not db.in_transaction or db.total_changes != changes):
            scope['memo'].clear()
            raise ValueError('issued proof snapshot changed during verification')
        if proofs is not None:
            proofs[key] = deepcopy(row)
    else:
        row = deepcopy(row)
    if current:
        actual = facts(db, version, frozen_legacy='review_scope' not in row['event']['evidence'])
        if any(row['event'][key] != value for key,value in actual.items()):
            raise ValueError('summary issued evidence is no longer current')
    return row


def input_scope(db, version, issued_binding, *, scope_memo=None, visiting=frozenset()):
    scope_memo={} if scope_memo is None else scope_memo
    row = require_issued(db, version, issued_binding)
    event, packet = row['event'], row['event']['evidence']
    workspace = ws.view_at(db, dispatch._history(db,version)[0]['event']['notebook'], event['provenance']['workspace_binding'])
    materials, versions = {}, {}
    def merge(scope):
        if scope is None:
            return
        if set(scope['materials']) != set(scope['source_versions']):
            raise ValueError('summary input scope has inconsistent source versions')
        for ref,value in scope['materials'].items():
            source_version = scope['source_versions'][ref]
            if ref in materials and (materials[ref] != value or versions[ref] != source_version):
                raise ValueError('summary input sources conflict')
            if workspace['sources'].get(ref) != value or workspace['source_versions'].get(ref) != source_version:
                raise ValueError('summary input has no actual original source version')
            materials[ref], versions[ref] = value, source_version
    merge(dict(materials=packet['materials'],source_versions={ref:workspace['source_versions'][ref] for ref in packet['materials']}))
    merge(packet['lead_input_scope'])
    for item in [*available_items(packet), *packet['peer_assistance']]:
        merge(item.get('material_scope'))
    for item in packet['peer_assistance']:
        if item['state'] != 'returned':
            continue
        ref = 'peer:'+item['request_id']
        if workspace['sources'].get(ref) != canonical(item['reply']):
            raise ValueError('summary peer input differs from its actual published answer')
        merge(dict(materials={ref:workspace['sources'][ref]},source_versions={ref:workspace['source_versions'][ref]}))
    records = _manifest_records(db, version, event['provenance']['records'])
    def decision_scope(binding):
        matches = [original['event']['packet'] for original in records.values()
                   if original['event'].get('op') == 'claim' and original['event']['packet']['binding'] == binding]
        if len(matches) != 1:
            raise ValueError('summary stage opinion has no exact original input packet')
        claim = matches[0]
        frozen = claim['evidence'] if 'stage' in claim and claim['stage'] in (
            'primary','assistance','task_action','coordination','stalled_review','peer_update_review') else claim
        merge(frozen)
    for item in packet['coordination_decisions']:
        if item['input_scope'] is not None:
            merge(item['input_scope'])
        else:
            decision_scope(item['repair_binding'] or item['claim_binding'])
    for item in packet['stalled_reviews']:
        if item.get('effective_origin')=='owner_work':
            from . import team_stalled_work
            actual=team_stalled_work._require_owner_review(db,version,item['source_binding'],item['owner_result_binding'],
                scope_memo=scope_memo,visiting=visiting)
            if item['input_scope']!=actual['input_scope']:
                raise ValueError('summary stalled opinion changed its complete owner input')
            merge(actual['input_scope'])
        else:
            decision_scope(item['repair_binding'] or item['claim_binding'])
    for item in packet['peer_update_reviews']:
        if item.get('effective_origin')=='owner_work':
            from . import team_peer_update_work
            actual=team_peer_update_work.require_owner_review(db,version,item['source_binding'],item['owner_result_binding'])
            if item['input_scope']!=actual['input_scope']:
                raise ValueError('summary peer opinion changed its complete owner input')
            merge(actual['input_scope'])
        else:
            decision_scope(item['repair_binding'] or item['claim_binding'])
    from . import team_work_assignment, team_owner_work
    for item in packet.get('owner_assignments', []):
        row = team_work_assignment.require_application(db, version, item['receipt'], item['binding'])
        merge(row['event']['input_scope'])
    for item in packet.get('contract_continuations', []):
        from . import team_contract_continuation
        actual = team_contract_continuation.require_registered_source(db, version,
            workspace_binding=event['provenance']['workspace_binding'])
        if actual != item:
            raise ValueError('summary contract source differs from its actual permission')
        merge(dict(materials={actual['ref']:actual['value']}, source_versions={actual['ref']:actual['version']}))
    for item in packet.get('supplement_reviews', []):
        from . import team_supplement_work
        actual = team_supplement_work.require_owner_review(db, version, item['source_binding'], item['owner_result_binding'])
        merge(actual['input_scope'])
    for item in packet['action_repairs']:
        decision_scope(item['receipt']['repair_binding'])
    return dict(materials=materials, source_versions=versions)


def _action_evidence(db, project, rows):
    from . import team_action_repair, team_rejection

    items = []
    seen = set()
    for row in rows:
        if row['event']['op'] != 'action_repair_begin':
            continue
        receipt = row['event']['action_receipt']
        if receipt['repair_binding'] in seen:
            raise _VersionChanged('action application repeats its repair claim')
        try:
            family = team_action_repair.action_family(db, project, receipt)
            value = family['result']['raw'][receipt['action_kind']]
            application = team_action_repair.require_application(db, project, receipt, value)
        except (ValueError, KeyError, TypeError) as exc:
            raise _VersionChanged('action repair has no exact accepted application') from exc
        items.append(dict(receipt=receipt, value=value, application=application))
        seen.add(receipt['repair_binding'])
    return items


def _stalled_evidence(db, version, rows):
    items = []
    for row in rows:
        event = row['event']
        if event['op'] not in ('stalled_stop', 'task_replaced', 'assistance_stopped', 'assistance_replaced'):
            continue
        from . import team_stalled_review as stalled
        origin=event.get('creator',event)
        if origin.get('effective_origin')=='owner_work':
            from . import team_stalled_work
            actual=team_stalled_work.require_owner_review(db,version,origin['source_binding'],origin['owner_result_binding'])
            if actual['application']!=dict(kind='assistance_stop' if event['op']=='assistance_stopped' else event['op'],binding=row['binding']):
                raise ValueError('stalled summary event differs from its actual owner application')
            items.append(dict(source=origin['source'],task_kind=event['task_kind'],effective_origin='owner_work',
                source_binding=origin['source_binding'],owner_result_binding=origin['owner_result_binding'],
                decision=actual['decision'],producer=actual['producer'],application=actual['application'],input_scope=actual['input_scope']))
            continue
        try:
            if event['op'] in ('task_replaced', 'assistance_replaced'):
                require = dispatch.require_successor if event['op'] == 'task_replaced' else dispatch.require_assistance_successor
                require(db, version, event['assignment']['task_id'])
                creator = event['creator']
                source, claim_binding, repair_binding, producer = (creator[key] for key in ('source', 'claim_binding', 'repair_binding', 'producer'))
            else:
                source, claim_binding, repair_binding, producer = (event[key] for key in ('source', 'claim_binding', 'repair_binding', 'producer'))
            review = dispatch._stalled_effective(db, version, stalled.replay(db, version, source))
            if (review is None or review['status'] != 'accepted' or review['claim']['binding'] != claim_binding
                    or review['claim']['task_kind'] != event['task_kind']
                    or review['effective_raw'] != event['decision'] or review['decision'] != event['decision']
                    or review['effective_producer'] != producer or review['repair_binding'] != repair_binding
                    or review['application'] != dict(kind='assistance_stop' if event['op']=='assistance_stopped' else event['op'], binding=row['binding'])
                    or event['op'] == 'stalled_stop' and event['decision']['affected_task_ids'] != event['affected_task_ids']):
                raise ValueError('stalled review differs from its accepted application')
            stalled.require_claim(db, version, review['claim'], current=False)
            if event['op'] == 'assistance_stopped':
                from . import team_consultation
                messages = team_consultation.view(db, version, event['request_id'])['messages']
                matching = [message for message in messages if message['op']=='disposition' and message['stop_binding']==row['binding']]
                if len(matching)!=1:
                    raise ValueError('assistance stop has no unique actual disposition')
                team_consultation.require_disposition(db, version, event['request_id'], matching[0]['message_id'])
        except (ValueError, KeyError, TypeError) as exc:
            raise _VersionChanged('stalled stop has no exact accepted lead review and application') from exc
        items.append(dict(source=source, task_kind=event['task_kind'], claim_binding=claim_binding, decision=event['decision'],
                          repair_binding=repair_binding, producer=producer, application=review['application']))
    return items


def _peer_update_evidence(db,version,rows):
    records = []
    for row in rows:
        event = row['event']
        if event['op'] not in ('peer_updates_maintained','peer_revision_requested','peer_revision_accepted'):
            continue
        dispatch._require_peer_update_row(db,version,row)
        if event.get('effective_origin')=='owner_work':
            from . import team_peer_update_work
            actual=team_peer_update_work.require_owner_review(db,version,event['source_binding'],event['owner_result_binding'])
            records.append(dict(source=event['source'],phase=event['phase'],effective_origin='owner_work',
                source_binding=event['source_binding'],owner_result_binding=event['owner_result_binding'],
                decision=event['decision'],producer=event['producer'],new_work_id=event['new_work_id'],
                reopen=event['reopen'],revision_binding=event['revision_binding'],input_scope=actual['input_scope'],
                application=dict(kind=event['op'],binding=row['binding'])))
            continue
        records.append(dict(source=event['source'],phase=event['phase'],claim_binding=event['claim_binding'],
            repair_binding=event['repair_binding'],decision=event['decision'],producer=event['producer'],new_work_id=event['new_work_id'],
            reopen=event['reopen'],revision_binding=event['revision_binding'],
            application=dict(kind=event['op'],binding=row['binding'])))
    return records


def _packet(db, project, rows, state):
    if state['phase'] != 'primary_assigned' or state['state'] != 'awaiting_summary':
        raise ValueError('round not awaiting summary')
    return _round_packet(db, project, _facts_packet(db, project, rows, state))


def _user_clarifications(db, version, rows):
    bindings = [row['event']['clarification_binding'] for row in rows if row['event']['op'] == 'user_clarification']
    if not bindings:
        return []
    from . import team_user_clarification

    return [team_user_clarification.evidence(db, rows[0]['event']['project'], version, binding) for binding in bindings]


def pending_user_clarifications(db, version):
    rows = dispatch._history(db, version)
    records = _user_clarifications(db, version, rows)
    if not records:
        return []
    saved = _saved(db, version)
    return [item for item in records if saved is not None and item['summary_receipt'] == saved['binding']]


def _internal_reviews(db, version, rows):
    from app.api.research_internal_check import summary_evidence

    project = rows[0]['event']['project']
    records = []
    for row in rows:
        event = row['event']
        if event['op'] == 'internal_review_evidence':
            record = summary_evidence(db, project, version, event['chain_id'], event['summary_receipt'], event['review_binding'])
            if record is None:
                raise ValueError('internal review lost its admissible interpretation')
            records.append(record)
    return records


def pending_internal_review(db, version, receipt):
    return any(row['event']['op'] == 'internal_review_evidence' and row['event']['summary_receipt'] == receipt
               for row in dispatch._history(db, version))


def pending_supplement_review(db, version, receipt):
    from . import team_supplement_summary, team_supplement_review
    rows = dispatch._history(db, version)
    if any(item['previous_summary_receipt'] == receipt for item in team_supplement_summary.records(db, version, rows)):
        return True
    project = rows[0]['event']['project']
    return any(team_supplement_review.require_source(db, project, version, item['source_binding'])['event']['packet']['previous_summary_receipt'] == receipt
               for item in team_supplement_summary.pending_sources(db, version, rows))


def _facts_packet(db, project, rows, state):
    if state['phase'] != 'primary_assigned':
        raise ValueError('summary facts require actual primary publication')
    first = rows[0]["event"]
    if first['op']!='prepare':
        raise _VersionChanged('summary has no actual lead preparation')
    from . import team_owner_work as owner
    try:
        publication=dispatch.require_primary_publication(db,project)
        if state['primary_publication']!=publication or publication['event']['first_reply']!=state['first_reply']:
            raise _VersionChanged('first decision differs from its exact actual publication')
        event=publication['event']
        lead_receipt=owner.require_result(db,project,event['owner_work_id'],event['owner_step_binding'])
        packet=owner.require_known_result(db,project,event['owner_work_id'],event['owner_step_binding'])['packet']
        lead_scope=owner.require_input_scope(db,project,packet)
        if (lead_receipt['application']!=dict(kind='business_decision',binding=publication['binding'])
                or event['input_scope_fingerprint']!=seal(lead_scope)):
            raise _VersionChanged('first decision lacks its actual full-scope owner application')
    except (ValueError,KeyError,TypeError) as exc:
        raise _VersionChanged('summary lead publication cannot be verified') from exc
    notebook = state["notebook"]
    journal = specialist_rounds.history(db, ws._subject(notebook))
    current_notebook = ws.view(db, notebook)
    # The dispatch round owns exactly its seed and the successful collect events.
    # A correction followed by restoration is still a new material version.
    collected = [row["event"]["work_id"] for row in rows
                 if row["event"]["op"] in ("collect", "repair_success", 'assistance_repair_success') and row["event"]["work_id"] is not None]
    work_rows = [row for row in journal[1:] if row["event"]["op"] == "work"]
    progress_rows = [row for row in journal[1:] if row["event"]["op"] == "progress"]
    checkpoint_rows = [row for row in rows if row['event']['op'] == 'checkpoint']
    checkpoints = [row['event'] for row in checkpoint_rows]
    if [row["binding"] for row in progress_rows] != [e["progress_binding"] for e in checkpoints]:
        raise _VersionChanged("task progress is not paired with its dispatch checkpoint")
    sent_requests = {row["event"]["request"]["binding"]: row["event"]
                     for row in rows if row["event"]["op"] == "dispatch"}
    previous_progress = {}
    action_repairs = _action_evidence(db, project, rows)
    actions = {item['receipt']['repair_binding']: item for item in action_repairs}
    for row, checkpoint_row in zip(progress_rows, checkpoint_rows):
        checkpoint = checkpoint_row['event']
        event = row["event"]
        sent = sent_requests.get(event["request_binding"])
        task_id = event["task_id"]
        if (sent is None or sent["task_id"] != task_id or sent["role"] != event["role"]
                or event["target"] != "task/" + task_id
                or event["source_versions"] != sent["source_versions"]
                or event["previous_progress"] != previous_progress.get(task_id)
                or checkpoint["task_id"] != task_id or checkpoint["role"] != event["role"]
                or checkpoint["binding"] != event["request_binding"]
                or checkpoint["progress"] != event["progress"]
                or checkpoint["source_scope"] != event["source_scope"]
                or checkpoint['action_receipt'] != event['action_receipt']):
            raise _VersionChanged("task progress differs from its bound request")
        from app.api import research_team_tools
        try:
            actual_scope = research_team_tools.consumed_sources(db, project, task_id, event["request_binding"])
        except (ValueError, KeyError, TypeError) as exc:
            raise _VersionChanged("task progress tool sources cannot be verified") from exc
        if event["source_scope"] != actual_scope:
            raise _VersionChanged("task progress sources differ from its actual tool continuation")
        dispatch.parse_progress(event['progress'],progress_protocol=checkpoint.get('progress_protocol'),specialist=True)
        if event['action_receipt'] is not None:
            applied = actions.get(event['action_receipt']['repair_binding'])
            if applied is None or applied['receipt'] != event['action_receipt']:
                raise _VersionChanged('checkpoint has no actual repaired action')
            application = applied['application']['application']
            direct = applied['receipt']['action_kind'] == 'task_progress'
            expected_checkpoint = application['binding'] if direct else application['checkpoint_binding']
            expected_progress = applied['value'] if direct else applied['value']['continuation']
            if (expected_checkpoint != checkpoint_row['binding'] or application['progress_binding'] != row['binding']
                    or expected_progress != event['progress']):
                raise _VersionChanged('action continuation points to another checkpoint or payload')
        previous_progress[task_id] = row["binding"]
    assistance = {row["event"]["task_id"]: row["event"]["assignment"]
                  for row in rows if row["event"]["op"] == "add_assistance"}
    successors = {row['event']['assignment']['task_id']: row for row in rows if row['event']['op'] in ('task_replaced', 'assistance_replaced')}
    owner_tasks = {task['task_id']: row for row in rows if row['event']['op'] in ('owner_work_assigned', 'owner_tasks_assigned')
                   for task in row['event']['assignments']}
    added_items = [row for row in journal[1:] if row["event"]["op"] == "add_item"]
    if len(added_items) != len(assistance) + len(successors) + len(owner_tasks):
        raise _VersionChanged("dynamic workspace targets differ from their exact task applications")
    for row in added_items:
        event = row['event']
        if event['task_id'] in owner_tasks:
            from . import team_work_assignment
            actual = team_work_assignment.require_task(db, project, event['task_id'], owner_tasks[event['task_id']]['binding'])
            if actual['row']['event']['item_bindings'][event['task_id']] != row['binding']:
                raise _VersionChanged('assigned workspace item differs from its exact owner application')
            continue
        if event['task_id'] in successors:
            try:
                require = (dispatch.require_successor if successors[event['task_id']]['event']['op'] == 'task_replaced'
                           else dispatch.require_assistance_successor)
                created = require(db, project, event['task_id'])
                if created['event']['item_binding'] != row['binding']:
                    raise ValueError('successor workspace item belongs to another creation')
            except (ValueError, KeyError, TypeError) as exc:
                raise _VersionChanged('successor workspace item is not bound') from exc
            continue
        assignment = assistance.get(event["task_id"])
        if (assignment is None or event["target"] != "task/" + event["task_id"]
                or event["request_id"] != assignment["request_id"]
                or event["item"] != dict(kind="open", text=assignment["goal"], refs=["_question"])):
            raise _VersionChanged("assistance workspace item is not bound")
    peer_sources = [row for row in journal[1:] if row["event"]["op"] == "peer_source"]
    replies = {row["event"]["source_binding"]: row["event"]
               for row in rows if row["event"]["op"] in ('peer_reply', 'peer_repair_reply')}
    task_peer_sources = [row for row in peer_sources if row['event']['parent_origin']['kind']=='task']
    if len(task_peer_sources) != len(replies):
        raise _VersionChanged("peer sources differ from the returned assistance")
    from . import team_consultation
    for row in peer_sources:
        event = row["event"]
        consultation = team_consultation.view(db, project, event["request_id"])
        if event['parent_origin']['kind']=='owner_stage':
            if consultation is None or consultation['answer'] is None:
                raise _VersionChanged('owner peer source has no actual consultation answer')
            try:
                message = team_consultation.require_owner_message(db,project,event['parent_origin']['owner_work_id'],
                    event['request_id'],consultation['answer']['message_id'])
                if (event['parent_origin']!=consultation['parent_origin'] or event['parent_task_id'] is not None
                        or message['message']['source_binding']!=row['binding']
                        or message['message']['work_id']!=event['work_id']
                        or message['message']['task_id']!=event['task_id']
                        or message['message']['ref']!=event['ref']
                        or canonical(message['message']['reply'])!=event['value']):
                    raise ValueError('owner source differs from its exact helper work and message')
            except (ValueError,KeyError,TypeError) as exc:
                raise _VersionChanged('owner peer source lacks its exact owner origin and message') from exc
            continue
        if event['parent_origin']['kind']!='task':
            raise _VersionChanged('peer source has no explicit supported parent origin')
        reply = replies.get(row["binding"])
        if (reply is None or consultation is None or consultation["answer"] is None
                or reply["task_id"] != event["parent_task_id"]
                or reply["assistance_task_id"] != event["task_id"]
                or reply["work_id"] != event["work_id"] or reply["ref"] != event["ref"]
                or event["ref"] != "peer:" + event["request_id"]
                or consultation["answer"]["task_id"] != event["task_id"]
                or consultation["answer"]["work_id"] != event["work_id"]
                or consultation['answer']['message_id'] != reply['message_id']
                or canonical(reply["reply"]) != event["value"]
                or consultation["answer"]["reply"] != reply["reply"]):
            raise _VersionChanged("peer source is not the exact bound assistance reply")
        try:
            team_consultation.answer_scope(db, project, event['request_id'])
        except (ValueError, KeyError, TypeError) as exc:
            raise _VersionChanged('peer material scope differs from its actual answering work') from exc
        if reply['op'] == 'peer_repair_reply':
            failure_message = next((item for item in consultation['messages'] if item['op'] == 'failure'
                                    and item['message_id'] == reply['repair_of_failure']), None)
            if failure_message is None or reply['repair_binding'] != consultation['answer']['repair_binding']:
                raise _VersionChanged('repaired peer source lost its original failure lineage')
            if reply['repair_stage'] != consultation['answer']['repair_stage']:
                raise _VersionChanged('peer repair message changed its producing stage')
            if reply['repair_stage'] == 'task_action':
                from . import team_action_repair, team_rejection
                receipt = consultation['answer']['action_receipt']
                family = team_rejection.replay(db, project, 'task_action', receipt['origin_ticket'])
                if (receipt['task_id'] != event['task_id'] or receipt['repair_binding'] != reply['repair_binding']
                        or failure_message['binding'] != receipt['origin_request_binding']
                        or consultation['answer']['binding'] == receipt['origin_request_binding']):
                    raise _VersionChanged('helper final is not a normal successor of its repaired action')
                team_action_repair.require_application(db, project, receipt, family['result']['raw'][receipt['action_kind']])
    tool_sources = [row["event"] for row in journal[1:] if row["event"]["op"] == "tool_source"]
    if tool_sources:
        from app.api import research_team_tools
        for event in tool_sources:
            try:
                checked = research_team_tools.validate_source(db, project, event["ref"])
            except (ValueError, KeyError, TypeError) as exc:
                raise _VersionChanged("tool source is not bound to its result journal") from exc
            if checked != event:
                raise _VersionChanged("tool source differs from its actual result journal")
    from .team_supplement_dispatch import require_registered_source
    for source in (row for row in journal if row['event']['op'] == 'supplement_source'):
        actual = require_registered_source(db, project, source['event']['ref'])
        if actual['version'] != source['binding'] or actual['value'] != source['event']['value']:
            raise _VersionChanged('supplement source differs from its exact approved registration')
    from . import team_contract_continuation
    for source in (row for row in journal if row['event']['op'] == 'contract_source'):
        actual = team_contract_continuation.require_registered_source(db, project)
        if actual['version'] != source['binding'] or actual['value'] != source['event']['value']:
            raise _VersionChanged('contract source differs from its exact permitted registration')
    revisions = [row for row in journal if row['event']['op']=='peer_revision_requested']
    requests = [row for row in rows if row['event']['op']=='peer_revision_requested']
    if [row['binding'] for row in revisions] != [row['event']['workspace_binding'] for row in requests]:
        raise _VersionChanged('peer revision workspace rows differ from actual owner applications')
    for row in requests:
        dispatch.require_peer_revision(db,project,row['event']['task_id'],row['binding'])
    publication_rows=[row for row in journal[1:] if row['event']['op']=='publish_primary']
    if (len(publication_rows)!=1
            or publication_rows[0]['binding']!=publication['event']['workspace_binding']):
        raise _VersionChanged('workspace primary publication is not paired with its actual dispatch application')
    if (not journal or journal[0]["event"]["op"] != "seed"
            or journal[0]["event"]["version"] != seal(first)
            or seal(journal[0]["event"]["sources"]) != first["material_hash"]
            or [r["event"].get("id") for r in work_rows] != collected
            or any(r["event"]["op"] not in ("work", "progress", "add_item", "peer_source", "tool_source",'supplement_source','contract_source','peer_revision_requested','publish_primary')
                   for r in journal[1:])):
        raise _VersionChanged("notebook or material version changed")
    seed = journal[0]["event"]
    works = {r["event"]["id"]: r["event"] for r in work_rows}
    from .team_task_data_facts import submitted_counts, submitted_batches
    data_counts = submitted_counts(rows)
    data_batches = submitted_batches(rows)
    items, minute_windows, peer_material_scopes = [], {}, {}
    for task_id, job in state["tasks"].items():
        if job["kind"] == "assistance" and job["state"] != "returned":
            continue
        role = job["role"]
        item = dict(task_id=task_id, role=role, kind=job["kind"], state=job["state"], goal=job["goal"],
                    completion_criteria=job["completion_criteria"], assignment=job["assignment"],
                    refs=job['refs'], predecessor_task_id=job['predecessor_task_id'], creator=job['creator'],
                    creator_application=job['creator_application'], successor_spec=job['successor_spec'], replaced_by=job.get('replaced_by'),
                    depends_on=job["depends_on"], work_id=job.get("work_id"), error=job.get("error"),
                    request_binding=job.get("binding"), reply=job.get("reply"),
                    peer_replies=job["peer_replies"], peer_messages=job['peer_messages'],
                    peer_review_pending=job.get('peer_review_pending', {}), repair_binding=job.get('repair_binding'))
        if job["state"] == "returned":
            if role == 'method' and job['kind'] == 'primary':
                from .method_validation import require_recommendation
                require_recommendation(db, project, task_id, job['reply'])
            w = works[job["work_id"]]
            raw = w["raw"]
            sent = sent_requests.get(job["binding"])
            source_scope = w.get("source_scope", {})
            producer = raw.get("producer")
            repaired = job.get('repair_binding') is not None
            if repaired:
                from . import team_primary_repair, team_assistance_repair, team_rejection
                stage = job['kind']
                apply_op = {'primary': 'repair_success', 'assistance': 'assistance_repair_success'}[stage]
                domain = {'primary': team_primary_repair, 'assistance': team_assistance_repair}[stage]
                applied = [row['event'] for row in rows if row['event']['op'] == apply_op
                           and row['event']['task_id'] == task_id and row['event']['work_id'] == job['work_id']]
                if len(applied) != 1:
                    raise _VersionChanged('repaired work lacks its exact dispatch application')
                applied = applied[0]
                correction = team_rejection.replay(db, project, stage, applied['origin_ticket'])
                if (correction is None or correction['status'] != 'accepted'
                        or correction['claim']['binding'] != job['repair_binding']
                        or correction['result']['raw'] != item['reply']
                        or correction['result']['producer'] != producer or applied['producer'] != producer
                        or raw.get('repair_binding') != job['repair_binding']
                        or raw.get('origin_request_binding') != job['binding']
                        or raw['wire_hash'] != producer['wire_hash']
                        or raw['receipt']['binding'] != job['repair_binding']
                        or raw['source_binding'] != correction['claim']['evidence']['reply_packet']['binding']
                        or source_scope != correction['claim']['evidence']['source_scope']
                        or raw.get('origin_producer') != correction['claim']['evidence']['origin_producer']):
                    raise _VersionChanged('primary repaired work differs from its accepted producing receipt')
                try:
                    domain.require_base(db, project, correction['claim']['evidence'], current=False)
                except (ValueError, KeyError, TypeError) as exc:
                    raise _VersionChanged('primary repair original facts changed') from exc
            elif source_scope:
                from app.api import research_team_tools
                if (not isinstance(producer, dict) or producer.get("source_scope") != source_scope
                        or producer.get("wire_hash") != raw["wire_hash"]
                        or research_team_tools.consumed_sources(db, project, task_id, job["binding"]) != source_scope):
                    raise _VersionChanged("tool-produced work differs from its exact evidence scope")
            elif isinstance(producer, dict) and producer.get('slot') == 'method_harness':
                from app.api.research_role_transport import _confirm_method_harness_completion
                from . import dialogue, method_harness_transport as harness
                actual_project = rows[0]['event']['project']
                harness.require_producer(producer, project=actual_project, version=project,
                    task_id=task_id, binding=job['binding'])
                main_file = (db.source_path if isinstance(db, specialist_rounds._ReadSnapshot) else
                    next(row[2] for row in db.execute('PRAGMA database_list') if row[1] == 'main'))
                if not main_file:
                    raise _VersionChanged('SDK completion requires its persistent workspace')
                root = Path(main_file).parent
                with dialogue.connection(root) as ledger:
                    chains = ledger.execute('SELECT DISTINCT chain_id FROM chain_model_links '
                        'WHERE project_id=? AND request_key=?', (actual_project, producer['ticket'])).fetchall()
                if len(chains) != 1 or raw['wire_hash'] != producer['wire_hash'] or _confirm_method_harness_completion(
                        db, root, actual_project, project, chains[0][0], sent['request'],
                        producer['sdk_step'], item['reply']) != producer:
                    raise _VersionChanged('SDK completion differs from its actual paid final')
            elif producer is not None:
                raise _VersionChanged("tool-produced work has no bound tool evidence")
            materials = dict(w["packet"]["materials"], **{ref: source["value"] for ref, source in source_scope.items()})
            source_versions = dict(w["packet"]["material_versions"],
                                   **{ref: source["version"] for ref, source in source_scope.items()})
            if (w["role"] != role or w["packet"]["target"] != "task/" + task_id
                    or sent is None or sent["task_id"] != task_id or w["packet"] != sent["task"]
                    or w["packet"]["material_versions"] != sent["source_versions"]
                    or any(current_notebook["source_versions"].get(ref) != version
                           or current_notebook["sources"].get(ref) != materials.get(ref)
                           for ref, version in source_versions.items())
                    or w["status"] != "ok" or raw["request_binding"] != (job['repair_binding'] if repaired else job["binding"])
                    or seal(item["reply"]) != raw["reply_hash"] or raw["receipt"]["raw"] != item["reply"]
                    or w["id"] != seal({k: v for k, v in w.items() if k != "id"})):
                raise _VersionChanged("returned work no longer matches its receipt")
            if job["kind"] == "assistance":
                team_consultation.PeerAnswer.model_validate(item["reply"])
                peer_material_scopes[task_id] = dict(materials=materials, source_versions=source_versions)
                continue
            item.update(proposal=w["proposal"], **ws.work_basis(w),
                        material_scope=dict(materials=materials, source_versions=source_versions), producer=producer,
                        peer_messages_at_submission=json.loads(w['packet']['assignment'])['peer_messages'])
            if role == 'data' and w['id'] in data_counts:
                item['data_tool_counts'] = data_counts[w['id']]
            if role == 'data' and w['id'] in data_batches:
                item['data_batch_facts'] = data_batches[w['id']]
            if "intraday_catalogue" in seed["sources"]:
                local = specialist_rounds.history(db, ["role_local_tools", project, role, job["binding"]])
                item["local_read_evidence"] = [
                    r["event"]["result"] for r in local if r["event"]["op"] == "result"
                    and ("result_ref" in r["event"]["result"]
                         or r["event"]["result"].get("operation") in ("lookup_industry_index", "listing_lookup")
                         or r["event"]["result"].get("status") == "recipe_prechecked")]
                if role == "data":
                    for request, returned in zip(local[::2], local[1::2]):
                        intent = request["event"]["request"]["intent"]
                        if intent.get("op") != "minute_window":
                            continue  # Inspect returns an existing receipt, not its original request scope.
                        result = returned["event"]["result"]
                        quality = result.get("window_quality") or {}
                        if (result.get("status") == "available" and result.get("operation") == "minute_window"
                                and quality.get("valid_close_cells", 0) >= 2
                                and quality.get("expected_cells", 0) > len(intent["symbols"])):
                            minute_windows[result["result_ref"]] = {k: intent[k] for k in
                                ("op", "table", "day", "start", "end", "symbols")}
        items.append(item)
    packet = dict(project=project, round_head=state["head"], notebook_head=journal[-1]["binding"],
                  version=seed["version"], materials=seed["sources"], material_version=journal[0]["binding"],
                  question=first["question"], first_reply=state['first_reply'], items=items,
                  primary_publication=publication,lead_owner_receipt=lead_receipt,lead_input_scope=lead_scope)
    clarifications = _user_clarifications(db, project, rows)
    if clarifications:
        packet['user_clarifications'] = clarifications
    from . import team_context_reassessment
    reassessments = team_context_reassessment.summary_records(db, project, rows)
    if reassessments:
        packet['context_reassessments'] = reassessments
    from . import team_method_capability_reassessment
    capability_reassessments = team_method_capability_reassessment.summary_records(db, project, rows)
    if capability_reassessments:
        packet['method_capability_reassessments'] = capability_reassessments
    from . import team_platform_capability_reassessment
    platform_reassessments = team_platform_capability_reassessment.summary_records(db, project, rows)
    if platform_reassessments:
        packet['platform_capability_reassessments'] = platform_reassessments
    from . import team_user_delivery_intent
    delivery_intents = team_user_delivery_intent.summary_records(db, project, rows)
    if delivery_intents:
        packet['user_delivery_intents'] = delivery_intents
    from . import team_technical_repair
    technical_repairs = team_technical_repair.summary_records(db, project, rows)
    if technical_repairs:
        packet['technical_repairs'] = technical_repairs
    internal_reviews = _internal_reviews(db, project, rows)
    if internal_reviews:
        packet['internal_reviews'] = internal_reviews
    from . import team_supplement_summary
    supplement_reviews = team_supplement_summary.records(db, project, rows)
    if supplement_reviews:
        packet['supplement_reviews'] = supplement_reviews
    pending_supplements = team_supplement_summary.pending_sources(db, project, rows)
    if pending_supplements:
        packet['pending_supplement_reviews'] = pending_supplements
    packet['pending_peer_updates'] = dispatch.pending_peer_updates(db,project)
    packet['peer_update_reviews'] = _peer_update_evidence(db,project,rows)
    from . import team_work_assignment
    assigned = team_work_assignment.summary_records(db, project, rows)
    if assigned:
        packet['owner_assignments'] = assigned
    contracts = team_contract_continuation.summary_records(db, project)
    if contracts:
        packet['contract_continuations'] = contracts
    packet['action_repairs'] = action_repairs
    packet['stalled_reviews'] = _stalled_evidence(db, project, rows)
    terminals=team_consultation.pending_owner_terminals(db,project)
    if terminals:packet['owner_helper_terminals']=terminals
    packet["peer_assistance"] = [
        dict(task_id=task_id, role=job["role"], parent_task_id=job["parent_task_id"],parent_origin=job['parent_origin'],
             request_id=job["request_id"], state=job["state"], work_id=job.get("work_id"),
             reply=job.get("reply"), error=job.get("error"), material_scope=peer_material_scopes.get(task_id),
             request_binding=job.get("binding"),
             repair_binding=job.get('repair_binding'), messages=team_consultation.view(db, project, job['request_id'])['messages'],
             producer=works[job["work_id"]]["raw"].get("producer") if job.get("work_id") else None)
        for task_id, job in state["tasks"].items() if job["kind"] == "assistance"]
    from . import team_coordination
    packet["coordination_decisions"] = []
    packet["coordination_superseded"] = []
    for case_id, case in state["coordinations"].items():
        record = team_coordination.replay(db, project, case_id)
        if record['superseded']:
            packet['coordination_superseded'].append(dict(case_id=case_id,
                request_binding=record['request_binding'],
                claim_binding=record['claim']['binding'] if record['claim'] else None,
                status='superseded', reason=record['superseded_reason']))
            continue
        event = case["decision"]
        if event is None and record['status'] in ('pending', 'claimed', 'rejected'):
            if record['request'] != case['request']:
                raise _VersionChanged('pending coordination differs from its actual request')
            packet.setdefault('pending_coordinations', []).append(dict(
                case_id=case_id, request_binding=record['request_binding'],
                claim_binding=record['claim']['binding'] if record['claim'] else None,
                status=record['status']))
            continue
        if (record["status"] != "applied" or event is None or record["request"] != case["request"]
                or record["claim"] is None or record["claim"]["binding"] != event["claim_binding"]
                or record["effective_raw"] != record["decision"] or record["decision"] != event["decision"]
                or record["repair_binding"] != event.get("repair_binding")):
            raise _VersionChanged("coordination decision differs from its actual claim and receipt")
        try:
            team_coordination.require_current_claim(db, project, record["claim"])
            owner_context = None
            if record['effective_origin'] in ('owner_continuation', 'owner_work'):
                from . import team_owner_work as owner
                receipt = owner.require_result(db,project,event['owner_work_id'],event['owner_step_binding'])
                actual = next((row for row in rows if row['event']==event),None)
                owner_state = owner.replay(db,project,event['owner_work_id'])
                step = next(step for step in owner_state['steps'] if step['packet']['binding']==event['owner_step_binding'])
                owner.require_step(db,project,step['packet'],current=False)
                scope = owner.require_input_scope(db,project,step['packet'])
                if (actual is None or receipt['application']!=dict(kind='business_decision',binding=actual['binding'])
                        or receipt['value']!=record['decision'] or receipt['producer']!=record['effective_producer']
                        or receipt['result_binding']!=record['continuation_binding']
                        or event['continuation_binding']!=record['continuation_binding']):
                    raise ValueError('coordination continuation has no actual accepted owner application')
                dispatch.coordination_reason_projection(db,project,event,scope['materials'],scope['source_versions'])
                owner_context = dict(owner_work_id=event['owner_work_id'],owner_step_binding=event['owner_step_binding'],
                    business_request_binding=event['business_request_binding'],input_scope_fingerprint=event['input_scope_fingerprint'],
                    producer=receipt['producer'],input_scope=scope,owner_receipt=receipt)
            if record["repair_binding"] is not None:
                from . import team_rejection
                correction = team_rejection.replay(db, project, 'coordination', record['claim']['binding'])
                if (correction is None or correction['status'] != 'accepted'
                        or correction['claim']['binding'] != record['repair_binding']
                        or correction['result']['raw'] != record['effective_raw']
                        or correction['result']['producer'] != record['effective_producer']):
                    raise ValueError('coordination effective repair differs from its accepted receipt')
                team_coordination.require_repair_base(db, project, correction['claim']['evidence'], current=False)
        except (ValueError, TypeError, KeyError) as exc:
            raise _VersionChanged("coordination evidence no longer matches its claim") from exc
        evidence = dict(case_id=case_id, request=record["request"],
            request_binding=record["request_binding"], claim_binding=event["claim_binding"],
            repair_binding=record['repair_binding'], decision=record["decision"],
            continuation_binding=record['continuation_binding'],effective_origin=record['effective_origin'],
            owner_work_id=None,owner_step_binding=None,business_request_binding=None,input_scope_fingerprint=None,
            producer=record['effective_producer'],input_scope=None,owner_receipt=None)
        if owner_context is not None:
            evidence.update(owner_context)
        packet["coordination_decisions"].append(evidence)
    if minute_windows:
        packet["method_reuse_windows"] = minute_windows
    return dict(packet, binding=seal(packet), authorized_to_execute=False)


def preview(db, project):
    """Read the exact evidence for the lead; no new role replies or writes."""
    rows = dispatch._history(db, project)
    return _packet(db, project, rows, dispatch._state(rows))


def evidence_is_current(db, version, evidence):
    """Compare a saved original using its own signed review-range contract."""
    return facts(db, version, frozen_legacy='review_scope' not in evidence)['evidence'] == evidence


def _result(state, saved=None):
    result = dict(state=state, summary=saved["event"]["summary"] if saved else None,
                evidence=saved["event"]["evidence"] if saved else None,
                binding=saved["event"]["binding"] if saved else None,
                receipt=saved["binding"] if saved else None, authorized_to_execute=False)
    if saved and saved['event']['evidence'].get('internal_reviews'):
        result['previous_summary_receipt'] = saved['event']['previous_summary_receipt']
    return result


def status(db, project):
    rows = dispatch._history(db, project)
    state = dispatch._state(rows)
    saved = _saved(db, project)
    from . import team_contract_continuation, team_context_reassessment, team_user_delivery_intent
    from . import team_method_capability_reassessment, team_technical_repair, team_platform_capability_reassessment
    continued = saved and (team_contract_continuation.pending_summary(db, project, saved['binding'])
                           or any(item['previous_summary_receipt'] == saved['binding'] for item in
                                  team_technical_repair.summary_records(db, project, rows))
                           or any(item['previous_summary_receipt'] == saved['binding'] for item in
                                  team_context_reassessment.summary_records(db, project, rows))
                           # Replay above checked sealed announcement shape. Its presence
                           # invalidates an old display; it grants no authority. Consumers
                           # still prove the complete record when projecting/sending it.
                           or any(row['event']['op'] == team_method_capability_reassessment.OP
                                  and row['event']['previous_summary_receipt'] == saved['binding']
                                  for row in rows)
                           or any(row['event']['op'] == team_platform_capability_reassessment.OP
                                  and row['event']['previous_summary_receipt'] == saved['binding'] for row in rows)
                           or any(item['previous_summary_receipt'] == saved['binding'] for item in
                                  team_user_delivery_intent.summary_records(db, project, rows))
                           or any(item['summary_receipt'] == saved['binding'] for item in _user_clarifications(db, project, rows))
                           or pending_internal_review(db, project, saved['binding'])
                           or pending_supplement_review(db, project, saved['binding']))
    if state["state"] != "awaiting_summary":
        if continued:
            return _result(state["state"])
        return _result("stale" if saved else state["state"], saved)
    try:
        packet = _packet(db, project, rows, state)
    except _VersionChanged:
        return _result("stale", saved)
    if (saved and not continued and 'review_scope' not in saved['event']['evidence']
            and saved['event']['binding'] != packet['binding']
            and evidence_is_current(db, project, saved['event']['evidence'])):
        require_owner_summary(db, project, saved['binding'])
        return _result('summarized', saved)
    if saved and saved["event"]["binding"] != packet["binding"]:
        if not continued:
            return _result("stale", saved)
        saved = None
    if saved:
        if 'owner_work_id' in saved['event']:
            try:
                require_owner_summary(db, project, saved['binding'])
            except (ValueError, KeyError, TypeError):
                return _result('stale', saved)
        return _result("summarized", saved)
    if packet['pending_peer_updates']:
        return dict(_result('awaiting_peer_update_review'),binding=packet['binding'],evidence=packet)
    return dict(_result("awaiting_summary"), binding=packet["binding"], evidence=packet)


def _checked_delivery(packet, response, choices):
    items = {item["task_id"]: item for item in packet["items"]}
    for task_id, choice in choices.items():
        item = items[task_id]
        delivery = choice.delivery
        if delivery is None:
            continue
        if (delivery.work_id != item["work_id"] or
                (item["state"] != "returned" and (delivery.scope, delivery.status) != ("unknown", "unknown"))):
            raise ValueError("delivery assessment needs exact task submission")
        if delivery.status == "satisfied" and choice.outcome != "adopt":
            raise ValueError("satisfied delivery needs adopted supporting work")
    request = response.exit_request
    if request is None:
        return None
    data, method = selected_pair(packet, {"plan_selection": request.model_dump(include=set(PlanSelection.model_fields))})
    assessments = effective_choices(packet, response.model_dump())
    if {data['task_id'], method['task_id']} - set(assessments):
        raise ValueError('exit requires exact applied data and method assessments')
    selected = [Item.model_validate(assessments[data['task_id']]), Item.model_validate(assessments[method['task_id']])]
    if (response.next_step != "stop_round" or admitted_fixed_spec(packet)
            or data["task_id"] not in method["depends_on"]
            or any(not c.delivery or c.delivery.scope != "required" or c.delivery.status != "blocked" for c in selected)
            or selected[0].outcome == "maintain" or selected[1].outcome != "adopt"
            or method["reply"]["disposition"] != "stop"
            or method["reply"]["reason"] != request.alternatives_insufficient):
        raise ValueError("exit requires reviewed critical gap and dependent method stop")
    reply = data["reply"]
    if request.limit_index >= len(reply["limits"]):
        raise ValueError("unknown evidence limit")
    limit = reply["limits"][request.limit_index]
    refs = sorted(set(limit["refs"]) - {"_question"})
    if not refs or not set(refs) <= packet["materials"].keys():
        raise ValueError("exit needs material evidence")
    return dict(question=packet["question"], minimum_delivery=packet["first_reply"]["minimum_delivery"],
                findings=([dict(text=reply["observed"], refs=reply["refs"], task_id=data["task_id"], work_id=data["work_id"])]
                          if reply["observed"] and selected[0].outcome == "adopt" else []),
                primary_gap=dict(branch=data["task_id"], text=limit["text"], refs=refs, work_id=data["work_id"]),
                tried=dict(branch=method["task_id"], work_id=method["work_id"], reviewed_data_work=data["work_id"],
                           reason=method["reply"]["reason"], attempted_alternatives="unknown"),
                minimum_supplement=limit["recheck"] or "unknown", provider="unknown", question_binding=packet["binding"])


def normalize(packet, reply):
    """One business validator for ordinary and owner-produced summaries."""
    response = summary_contract(packet).model_validate(reply)
    if packet.get('review_scope',{}).get('mode')=='incomplete_resolution' and response.next_step not in ('ask_user','wait_material','stop_round'):
        raise ValueError('incomplete stage permits a bounded explanation, never plan preparation or complete review')
    revision = getattr(response, 'design_revision', None)
    if revision is not None:
        refs = set(design_revision_refs(packet))
        issues = []
        if revision.design.execution is not None:
            issues.append(dict(path=['design_revision', 'design', 'execution'], rule='read_only_design'))
        if revision.clarification_binding != packet['user_clarifications'][-1]['binding']:
            issues.append(dict(path=['design_revision', 'clarification_binding'], rule='clarification_binding'))
        if set(revision.design.evidence_refs) - refs:
            issues.append(dict(path=['design_revision', 'design', 'evidence_refs'], rule='material_references'))
        if issues:
            raise DesignRevisionRejected(issues)
    choices = {item.task_id: item for item in response.items}
    ordered = [item["task_id"] for item in packet["items"]]
    if len(choices) != len(response.items) or set(choices) != set(ordered):
        raise ValueError("summary must cover each assigned task exactly once")
    for item in packet["items"]:
        choice = choices[item["task_id"]]
        if choice.role != item["role"] or choice.work_id != item["work_id"]:
            raise ValueError("summary must reference the exact task role and submission")
        if item["state"] != "returned" and choice.outcome != "unresolved":
            raise ValueError("failed or blocked task requires unresolved")
    validate_admission_choice(packet, response)
    if response.next_step == "prepare_plan":
        data, method = selected_pair(packet, response.model_dump())
        if (response.intraday_recipe_ref is None and
                (not data["reply"]["observed"] or not set(data["reply"]["refs"]) - {"_question"})):
            raise ValueError("plan preparation requires cited data observations or metadata")
        dispositions = {"design", "partial"} if response.intraday_recipe_ref is not None else {"design"}
        if method["reply"]["disposition"] not in dispositions:
            raise ValueError("selected method did not recommend a design")
    if response.user_request is not None:
        if response.next_step != 'ask_user':
            raise ValueError('explicit user request requires ask_user')
        if set(response.user_request.refs)-set(packet['materials']):
            raise ValueError('user request references evidence outside the current allowed material scope')
    if response.next_step == "ask_user" and response.user_request is None and not any(
            i["state"] == "returned" and choices[i["task_id"]].outcome != "maintain" and (
                (i["role"] == "clarification" and i["reply"]["ambiguity"] is not None)
                or (i["role"] == "method" and i["reply"]["disposition"] == "clarify"))
            for i in packet["items"]):
        raise ValueError("user choice required; technical gaps are not user questions")
    brief = _checked_delivery(packet, response, choices)
    summary = dict(response.model_dump(exclude_unset=True),
                   items=[choices[task_id].model_dump(exclude_unset=True) for task_id in ordered])
    if brief is not None:
        summary["exit_brief"] = brief
    return summary


def receive_continuation(db, version, owner_receipt):
    """Apply a real accepted summary owner business result, never caller evidence."""
    from . import team_owner_work as owner
    with dispatch._write(db):
        actual = owner.require_result(db, version, owner_receipt['owner_work_id'], owner_receipt['step_binding'])
        if actual != owner_receipt or actual['output_kind'] != 'business_decision':
            raise ValueError('summary continuation requires its exact accepted owner result')
        known = owner.require_known_result(db, version, actual['owner_work_id'], actual['step_binding'])
        packet = known['packet']
        if packet['stage_origin']['stage'] != 'summary':
            raise ValueError('summary continuation has a different actual owner stage')
        previous = [row for row in specialist_rounds.history(db, _subject(version))
                    if row['event'].get('owner_work_id') == actual['owner_work_id']]
        if previous:
            if len(previous) != 1 or previous[0]['event']['owner_result_binding'] != actual['result_binding']:
                raise ValueError('summary episode already has another actual saved result')
            return require_owner_summary(db, version, previous[0]['binding'], applying=True)['binding']
        business = packet['current_business_request']
        try:
            issued = require_issued(db, version, business['issued_binding'], current=True)
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError('summary evidence is not current and eligible') from exc
        if not issued['event']['eligible'] or issued['event']['evidence'] != business['evidence']:
            raise ValueError('summary evidence is not current and eligible')
        raw = bind_summary(issued['event']['evidence'], known['raw']['business_decision'],
                           packet.get('summary_binding_protocol'))
        if owner_value(business,raw) != actual['value']:
            raise ValueError('summary owner value differs from its actual raw business response')
        normalized = normalize(issued['event']['evidence'], raw)
        scope = owner.require_input_scope(db, version, packet)
        saved = _saved(db, version)
        previous_receipt = saved['binding'] if saved else None
        if previous_receipt != business['previous_summary_receipt']:
            raise ValueError('summary continuation does not follow the actual saved predecessor')
        event = dict(binding=issued['event']['evidence']['binding'], summary=normalized,
            evidence=issued['event']['evidence'], issued_binding=issued['binding'],
            previous_summary_receipt=previous_receipt, owner_work_id=actual['owner_work_id'],
            owner_step_binding=actual['step_binding'], owner_result_binding=actual['result_binding'],
            producer=actual['producer'], input_scope_fingerprint=seal(scope), input_scope=scope)
        rows = specialist_rounds.history(db, _subject(version))
        from .team_disposition import _append
        binding = _append(db, _subject(version), rows, event)
        return require_owner_summary(db, version, binding, applying=True)['binding']


_summary_proof_call = ContextVar('owner_summary_proof_call', default=None)


def require_owner_summary(db, version, saved_receipt, *, applying=False):
    """Reuse complete history inside an owned immutable query-only view."""
    proofs = (getattr(db, 'proofs', None)
              if isinstance(db, specialist_rounds._ReadSnapshot) and db.in_transaction
              and db.execute('PRAGMA query_only').fetchone()[0] == 1 else None)
    key = ('owner_summary_complete', version, saved_receipt, db.total_changes)
    active = _summary_proof_call.get()
    metadata_outside_proof = (getattr(db, '_metadata_proof_dependencies', False)
        and (active is None or active['db'] is not db))
    if not applying and proofs is not None and key in proofs and not metadata_outside_proof:
        return deepcopy(proofs[key])
    result = _require_owner_summary_call(db, version, saved_receipt, applying=applying)
    if not applying and proofs is not None:
        proofs[key] = deepcopy(result)
    return deepcopy(result)


@contextmanager
def proof_scope(db):
    """Share successful history proofs within one caller-owned transaction.

    Entries are invalidated by the next proof after any write. A savepoint
    verifies that callers did not commit or replace the transaction mid-scope.
    Only available library metadata is checked at the outer successful exit;
    current permissions and other tool results remain checked at their use.
    """
    if not db.in_transaction:
        raise ValueError('history proof scope requires an existing transaction')
    current = _summary_proof_call.get()
    if current is not None and current['db'] is db:
        try:
            yield current
        except BaseException:
            if current['metadata_results']:
                _clear_call_proofs(db, current)
            raise
        return
    if isinstance(db, specialist_rounds._ReadSnapshot) and getattr(db, '_metadata_proof_dependencies', False):
        # A previous proof's paid-history shortcut must not hide metadata
        # dependencies from this call's fresh final validation.
        db.proofs.clear()
    scope = dict(db=db, changes=db.total_changes, memo={}, visiting=set(), metadata_results={})
    scope['savepoint'] = f"owner_summary_proof_{id(scope):x}"
    db.execute('SAVEPOINT ' + scope['savepoint'])
    token = _summary_proof_call.set(scope)
    failed = False
    try:
        with specialist_rounds.transaction_history_scope(db):
            yield scope
    except BaseException:
        failed = True
        if scope['metadata_results']:
            _clear_call_proofs(db, scope)
        raise
    else:
        try:
            from . import library_metadata
            for source_root, result in scope['metadata_results'].values():
                if library_metadata._source_root() != source_root:
                    raise ValueError('library metadata source root changed during verification')
                library_metadata.verify(result)
        except BaseException:
            failed = True
            _clear_call_proofs(db, scope)
            # Preserve the caller's earlier work, but never let a caught final
            # validation failure commit this proof's unverified applications.
            db.execute('ROLLBACK TO SAVEPOINT ' + scope['savepoint'])
            raise
    finally:
        _summary_proof_call.reset(token)
        scope['memo'].clear()
        try:
            db.execute('RELEASE SAVEPOINT ' + scope['savepoint'])
        except sqlite3.OperationalError as error:
            if not failed:
                _clear_call_proofs(db, scope)
                raise ValueError('summary proof snapshot changed during verification') from error


def _clear_call_proofs(db, scope):
    scope['memo'].clear()
    for memo in scope.get('paid_owner_memos', {}).values():
        memo.clear()
    scope.get('paid_owner_memos', {}).clear()
    if isinstance(db, specialist_rounds._ReadSnapshot):
        db.proofs.clear()


def _require_owner_summary_call(db, version, saved_receipt, *, applying=False):
    """Prove historical scope while preserving any caller's write transaction."""
    from . import team_owner_work as owner
    with owner._read_snapshot(db), proof_scope(db) as scope:
        key = (version, saved_receipt)
        identity = (*key, applying)
        if scope['changes'] != db.total_changes:
            scope['memo'].clear()
            scope['changes'] = db.total_changes
        if identity in scope['visiting']:
            raise ValueError('cyclic saved summary proof ancestry')
        if not applying and key in scope['memo']:
            return deepcopy(scope['memo'][key])
        changes = db.total_changes
        scope['visiting'].add(identity)
        try:
            result = _require_owner_summary(db, version, saved_receipt, applying=applying)
            if not db.in_transaction or db.total_changes != changes:
                scope['memo'].clear()
                raise ValueError('summary proof snapshot changed during verification')
            if not applying:
                scope['memo'][key] = deepcopy(result)
            return deepcopy(result)
        finally:
            scope['visiting'].remove(identity)


def _require_owner_summary(db, version, saved_receipt, *, applying=False):
    """Prove one immutable saved version against its actual issued facts and owner."""
    from . import team_owner_work as owner
    row = _saved(db, version, receipt=saved_receipt)
    event = row['event']
    expected_keys = {'binding','summary','evidence','issued_binding','previous_summary_receipt',
        'owner_work_id','owner_step_binding','owner_result_binding','producer','input_scope_fingerprint','input_scope'}
    if set(event) != expected_keys:
        raise ValueError('saved summary lacks its actual owner provenance')
    issued = require_issued(db, version, event['issued_binding'])
    receipt = owner.require_result(db, version, event['owner_work_id'], event['owner_step_binding'])
    known = owner.require_known_result(db, version, event['owner_work_id'], event['owner_step_binding'])
    packet = known['packet']
    scope = owner.require_input_scope(db, version, packet)
    business = packet['current_business_request']
    effective = bind_summary(event['evidence'], known['raw']['business_decision'],
                             packet.get('summary_binding_protocol'))
    if (packet['stage_origin']['stage'] != 'summary' or receipt['output_kind'] != 'business_decision'
            or event['owner_result_binding'] != known['result_binding'] or event['producer'] != known['producer']
            or known['status'] != 'accepted' or event['evidence'] != issued['event']['evidence']
            or not issued['event']['eligible'] or event['binding'] != issued['event']['evidence']['binding']
            or business['issued_binding'] != issued['binding'] or business['evidence'] != event['evidence']
            or event['previous_summary_receipt'] != business['previous_summary_receipt']
            or event['input_scope'] != scope or event['input_scope_fingerprint'] != seal(scope)
            or receipt['value'] != owner_value(business,effective)
            or event['summary'] != normalize(event['evidence'], effective)):
        raise ValueError('saved summary differs from its exact original owner business result and scope')
    rows = specialist_rounds.history(db, _subject(version))
    position = next(index for index, saved in enumerate(rows) if saved['binding'] == saved_receipt)
    predecessor = rows[position-1]['binding'] if position else None
    if event['previous_summary_receipt'] != predecessor or row['parent'] != predecessor:
        raise ValueError('saved summary lost its immutable version predecessor')
    expected_application = dict(kind='business_decision', binding=row['binding'])
    if receipt['application'] != expected_application:
        state = owner.replay(db, version, event['owner_work_id'])
        if (not applying or receipt['application'] is not None or state['state'] != 'applying'
                or state['claim']['binding'] != event['owner_step_binding']):
            raise ValueError('saved summary has no exact actual owner application')
    return row


