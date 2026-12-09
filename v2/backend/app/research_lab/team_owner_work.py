"""Persistent lead stage work; the stage finalizer alone applies business decisions."""
from copy import deepcopy
from functools import lru_cache
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import json

from pydantic import RootModel, ValidationError
from app.api.research_metadata_jobs import MetadataDecision, MethodMetadataDecision, decision_contract, dependency_decision_contract, DEPENDENCY_PROTOCOL

from . import specialist_rounds, team_coordination as coordination, team_dispatch as team, team_rejection as rejection
from . import team_consultation as peer
from . import team_lead_work as lead
from . import team_summary_work as summary_work, team_dispatch_summary as summary
from . import team_peer_update_review as peer_review
from . import team_stalled_review as stalled_review
from .team_supplement_work import SupplementDecision
from .planning import Contract, canonical, seal
from . import team_work_assignment, team_work_review, team_task_review

OWNER_SUMMARY_WIRE_PROTOCOL = 'owner_summary_opinions_v1'
OWNER_ASSISTANCE_WIRE_PROTOCOL = 'owner_assistance_opinions_v1'


def summary_wire_capability(packet):
    if not OWNER_SUMMARY_WIRE_PROTOCOL or packet.get('owner_summary_wire_protocol') == OWNER_SUMMARY_WIRE_PROTOCOL:
        return None
    return dict(kind='owner_contract_capability',reference=dict(protocol=OWNER_SUMMARY_WIRE_PROTOCOL,
        previous_wire_protocol=packet.get('owner_summary_wire_protocol')),
        decision=dict(capability='owner_summary_opinions',authorized_to_execute=False))


def wire_capability(packet):
    if packet['stage_origin']['stage']=='summary':return summary_wire_capability(packet)
    if (packet['stage_origin']['stage'] not in ('lead','coordination','peer_update_review','stalled_review','supplement_review')
            or packet.get('owner_assistance_wire_protocol')==OWNER_ASSISTANCE_WIRE_PROTOCOL):return None
    return dict(kind='owner_contract_capability',reference=dict(protocol=OWNER_ASSISTANCE_WIRE_PROTOCOL,
        previous_wire_protocol=packet.get('owner_assistance_wire_protocol')),
        decision=dict(capability='owner_assistance_opinions',authorized_to_execute=False))


def needs_contract_refresh(packet):
    """A discovery hint; only the guarded upgrade may release an original claim."""
    if wire_capability(packet) is not None:
        return True
    previous=packet.get('platform_capabilities')
    if not isinstance(previous,dict):
        return False
    current=summary_work.platform_capabilities(None,packet['materials'])
    current['library_research']=deepcopy(previous.get('library_research'))
    return summary_work.platform_contract_capability(packet,current) is not None


def _valid_contract_capability(packet, capability):
    if capability.get('kind') != 'owner_contract_capability':return False
    decision=capability.get('decision');reference=capability.get('reference',{})
    if decision==dict(capability='role_tool_scope',authorized_to_execute=False):
        declaration=capability.get('declaration')
        return (isinstance(declaration,dict) and declaration.get('authorized_to_execute') is False
            and capability==summary_work.platform_contract_capability(packet,declaration))
    if decision==dict(capability='direct_owner_user_request',authorized_to_execute=False):
        return (packet['stage_origin']['stage']=='summary' and set(reference)=={'protocol','previous_schema_hash','schema_hash'}
            and reference['protocol']==summary.USER_REQUEST_PROTOCOL
            and reference['previous_schema_hash']==seal(packet['current_business_request']['schema'])
            and reference['schema_hash']!=reference['previous_schema_hash'])
    return capability==wire_capability(packet)


class ProgressAction(Contract):
    task_progress: team.TaskProgress


class AskAction(Contract):
    ask_role: peer.AskRole


class BusinessAction(Contract):
    business_decision: coordination.Decision


class Action(RootModel[ProgressAction | AskAction | BusinessAction]):
    pass


class LeadBusinessAction(Contract):
    business_decision: MetadataDecision


class LeadAction(RootModel[ProgressAction | AskAction | LeadBusinessAction]):
    pass


class MethodLeadBusinessAction(Contract):
    business_decision: MethodMetadataDecision


class MethodLeadAction(RootModel[ProgressAction | AskAction | MethodLeadBusinessAction]):
    pass


class SummaryBusinessAction(Contract):
    business_decision: summary.Summary


class SummaryAction(RootModel[ProgressAction | AskAction | SummaryBusinessAction]):
    pass


class ContinuedSummaryBusinessAction(Contract):
    business_decision: summary.ContinuedSummary


class ContinuedSummaryAction(RootModel[ProgressAction | AskAction | ContinuedSummaryBusinessAction]):
    pass


class AssignWorkAction(Contract):
    assign_work: team_work_assignment.AssignWork


class ReviewWorkAction(Contract):
    review_work: team_work_review.ReviewWork


class TaskReviewAction(RootModel[ProgressAction | AskAction | ReviewWorkAction | BusinessAction]):
    pass


class PlanningSummaryAction(RootModel[ProgressAction | AskAction | AssignWorkAction | SummaryBusinessAction]):
    pass


class PlanningContinuedSummaryAction(RootModel[ProgressAction | AskAction | AssignWorkAction | ContinuedSummaryBusinessAction]):
    pass


class PeerDecision(RootModel[peer_review.Maintain | peer_review.RequestRevision | peer_review.Hold | peer_review.AcceptRevision]):
    pass


class PeerBusinessAction(Contract):
    business_decision: PeerDecision


class PeerAction(RootModel[ProgressAction | AskAction | PeerBusinessAction]):
    pass


class SupplementBusinessAction(Contract):
    business_decision: SupplementDecision


class SupplementAction(RootModel[ProgressAction | AskAction | SupplementBusinessAction]):
    pass


class StalledBusinessAction(Contract):
    business_decision: stalled_review.Decision


class StalledAction(RootModel[ProgressAction | AskAction | StalledBusinessAction]):
    pass


class MethodStalledBusinessAction(Contract):
    business_decision: stalled_review.MethodDecision


class MethodStalledAction(RootModel[ProgressAction | AskAction | MethodStalledBusinessAction]):
    pass


def _peer_work():
    from . import team_peer_update_work
    return team_peer_update_work


def _supplement_work():
    from . import team_supplement_work
    return team_supplement_work


def _stall():
    from . import team_owner_stall
    return team_owner_stall


def _stalled_work():
    from . import team_stalled_work
    return team_stalled_work


def _action_model(stage, business=None):
    if stage == 'task_review':
        return TaskReviewAction
    if stage=='lead':
        return MethodLeadAction if decision_contract((business or {}).get('materials')) is MethodMetadataDecision else LeadAction
    if stage=='summary':
        evidence = (business or {}).get('evidence', {})
        if team_work_assignment.enabled((business or {}).get('materials', {})):
            return PlanningContinuedSummaryAction if evidence.get('user_clarifications') else PlanningSummaryAction
        return ContinuedSummaryAction if evidence.get('user_clarifications') else SummaryAction
    if stage=='coordination':
        return Action
    if stage=='peer_update_review':
        return PeerAction
    if stage=='supplement_review':
        return SupplementAction
    if stage=='stalled_review':
        return MethodStalledAction if stalled_review.decision_contract(business or {}) is stalled_review.MethodDecision else StalledAction
    raise ValueError('owner business stage is not implemented')


def frozen_business_contract(db,version,origin,project,*,business=None,source_binding=None,source_packet=None):
    """Read only a real signed claim's contract, never today's regenerated schema."""
    identity=seal([project,version,origin]);found=[]
    for row in history(db,version,identity):
        event=row['event']
        if event.get('op')!='claim':continue
        claim=event['packet'];saved=claim['current_business_request']
        if (claim['owner_work_id']!=identity or claim['stage_origin']!=origin
                or claim['project']!=project or claim['version']!=version
                or claim['binding']!=seal({k:v for k,v in claim.items() if k!='binding'})
                or event['ticket']!=ticket(claim)):
            raise ValueError('frozen owner business contract has a changed actual claim')
        if business is not None and saved!=business:continue
        if source_binding is not None:
            if (claim['activation']!=dict(stage='stalled_review',source_binding=source_binding)
                    or saved.get('source_binding')!=source_binding
                    or saved.get('episode_binding')!=origin['request_binding']
                    or saved.get('project')!=project or saved.get('review_version')!=version
                    or any(saved.get(k)!=source_packet[k] for k in ('source','dispatch_binding','workspace_binding'))):continue
        found.append({k:deepcopy(saved[k]) for k in ('schema','instruction')})
    if found and any(value!=found[0] for value in found):
        raise ValueError('same owner business prefix has conflicting frozen contracts')
    return found[0] if found else None


def _subject(version, work_id):
    return ['team-owner-work', version, work_id]


def history(db, version, work_id):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
        return []
    return specialist_rounds.history(db, _subject(version, work_id))


def _append(db, version, work_id, event):
    if event['op'] == 'claim':
        from jsonschema import Draft202012Validator
        Draft202012Validator.check_schema(event['packet']['schema'])
    rows = history(db, version, work_id)
    body = dict(parent=rows[-1]['binding'] if rows else None, decision=dict(subject=_subject(version, work_id)), event=event)
    binding = seal(body)
    db.execute('INSERT INTO specialist_rounds VALUES (?,?,?,?)', (seal(_subject(version, work_id)), len(rows) + 1, binding, canonical(body)))
    return binding


def ticket(packet):
    return seal(['precompute_owner_step', packet['project'], packet['version'], packet['owner_work_id'], packet['binding']])


def current_note(db, version, owner_work_id, *, project):
    """Local operator/owning agent read; never include this page in another specialist's brief."""
    subject = _subject(version,owner_work_id)
    key = seal(subject)
    row = db.execute("""SELECT binding,body FROM specialist_rounds WHERE subject=? AND seq=1""",(key,)).fetchone()
    if row is None:
        raise FileNotFoundError('unknown owner task')
    origin = json.loads(row[1])
    event = origin['event']
    if (seal(origin)!=row[0] or origin['decision']['subject']!=subject or event['op']!='ensure'
            or event['project']!=project or seal([project,version,event['stage_origin']])!=owner_work_id):
        raise ValueError('owner task differs from the authorized project')
    row = db.execute("""SELECT h.binding,r.body FROM workspace_note_heads h LEFT JOIN specialist_rounds r
                        ON r.subject=h.subject AND r.binding=h.binding
                        WHERE h.subject=? AND h.task=? AND h.role='lead'""",(key,owner_work_id)).fetchone()
    if row is None:
        return None
    if row[1] is None:
        raise ValueError('missing owner note application')
    application = json.loads(row[1])
    if (seal(application)!=row[0] or application['decision']['subject']!=subject
            or application['event']['op']!='application' or 'author_note' not in application['event']):
        raise ValueError('invalid owner note application')
    return dict(binding=row[0],request_binding=application['event']['step_binding'],
                **application['event']['author_note'])


def require_activation(db, version, origin, activation):
    if origin.get('stage') == 'task_review':
        return team_task_review.require_origin(db, version, origin, activation)
    if origin.get('stage')=='supplement_review':
        return _supplement_work().require_origin(db,version,origin,activation)
    if origin.get('stage')=='stalled_review':
        return _stalled_work().require_origin(db,version,origin,activation)
    if origin.get('stage')=='peer_update_review':
        return _peer_work().require_origin(db,version,origin,activation)
    if origin.get('stage')=='lead':
        return lead.require_origin(db,version,origin,activation)
    if origin.get('stage')=='summary':
        return summary_work.require_origin(db,version,origin,activation)
    if origin.get('stage')!='coordination':
        raise ValueError('owner business stage is not implemented')
    record = coordination.require_owner_origin(db, version, origin)
    if isinstance(activation, dict) and activation.get('entry') == 'initial':
        expected = dict(stage='coordination', request_binding=record['claim']['binding'], entry='initial')
        started = record.get('owner_start')
        if activation != expected or started is None or started['stage_origin'] != origin or started['activation'] != activation:
            raise ValueError('initial coordination owner requires its actual durable activation')
        return started
    if (not isinstance(activation, dict) or set(activation) != {'stage','request_binding','terminal_result_binding','terminal_status','works'}
            or activation['stage'] != 'coordination' or activation['request_binding'] != record['claim']['binding']):
        raise ValueError('owner activation has no exact original coordination family')
    family = rejection.replay(db, version, 'coordination', activation['request_binding'])
    if (family is None or family['status'] not in ('hold','no_progress') or family['status'] != activation['terminal_status']
            or family['result']['binding'] != activation['terminal_result_binding']):
        raise ValueError('owner activation requires its exact known terminal result')
    related = set(record['request']['request']['related_task_ids']) | {record['request']['task_id']}
    prior = {item['task_id']: item['returned']['work_id'] if item['returned'] else None for item in family['claim']['evidence']['tasks']}
    if not isinstance(activation['works'], list) or not activation['works']:
        raise ValueError('owner activation requires an actual new related work')
    from .team_peer_update_review import work_record
    seen = set()
    for fact in activation['works']:
        if (not isinstance(fact, dict) or set(fact) != {'task_id','work_id'} or fact['task_id'] not in related
                or fact['task_id'] in seen or fact['work_id'] == prior.get(fact['task_id'])):
            raise ValueError('owner activation work is duplicate, unrelated or already seen')
        seen.add(fact['task_id'])
        work_record(db, version, fact['task_id'], fact['work_id'])
    return family


def require_terminal_input(db, version, stage_origin, activation):
    if stage_origin['stage'] in ('lead','summary','peer_update_review','stalled_review','supplement_review','task_review'):
        require_activation(db,version,stage_origin,activation)
        return dict(terminal_context=None,materials={},source_versions={},input_origin=None)
    family = require_activation(db,version,stage_origin,activation)
    if activation.get('entry') == 'initial':
        return dict(terminal_context=None,materials={},source_versions={},input_origin=None)
    base = coordination.require_repair_base(db,version,family['claim']['evidence'],current=False)
    errors = rejection._errors(family['rejections'][-1]['errors'],evidence=base,stage='coordination')
    opinion = (rejection.Hold.model_validate(family['result']['raw']).model_dump(exclude={'hold'})
               if family['status']=='hold' else None)
    return dict(terminal_context=dict(status=family['status'],hold_opinion=opinion,safe_errors=errors),
        materials=deepcopy(base['materials']),source_versions=deepcopy(base['source_versions']),
        input_origin=dict(kind='terminal_result',stage='coordination',request_binding=activation['request_binding'],
                          terminal_result_binding=activation['terminal_result_binding']))


def _authored_owner_progress(packet, value):
    if not packet.get('allow_note_changes'):
        return value
    previous, = packet['prior_progress']
    return team.authored_progress(value, dict(allow_note_changes=True, progress=previous))


def _parse(packet, raw):
    if isinstance(raw, dict) and set(raw) == {'ask_role'}:
        peer.require_issued_reply(packet['schema'], raw)
    raw=team_work_assignment.normalize_action(packet,raw)
    if isinstance(raw,dict) and set(raw)=={'stall_disposition'}:
        if packet.get('stall_context') is None:
            raise ValueError('owner disposition requires an actual stall context')
        return 'stall_disposition',_stall().parse_disposition(packet,raw)
    protocol = team_work_assignment.scope_protocol(packet)
    if (packet['stage_origin']['stage'] == 'lead' and packet.get('task_material_protocol') is not None
            and isinstance(raw, dict) and set(raw) == {'business_decision'}):
        raw = dict(business_decision=team_work_assignment.bind_primary_scope(
            raw['business_decision'], packet['materials'], packet['task_material_protocol']))
    peer_protocol = peer.require_protocol(packet.get('peer_request_protocol'))
    summary_protocol = summary.require_binding_protocol(packet.get('summary_binding_protocol'))
    if summary_protocol is not None:
        if packet['stage_origin']['stage'] != 'summary':
            raise ValueError('summary binding protocol requires a summary owner')
        if isinstance(raw, dict) and set(raw) == {'business_decision'}:
            raw = dict(business_decision=summary.bind_summary(packet['current_business_request']['evidence'],
                raw['business_decision'], summary_protocol))
    if peer_protocol is not None:
        raw = peer.normalize_reply(raw, packet['materials'], peer_protocol,progress_protocol=packet.get('progress_protocol'))
    if protocol == team_work_assignment.SCOPE_PROTOCOL and isinstance(raw, dict) and set(raw) == {'assign_work'}:
        raw = dict(assign_work=team_work_assignment.bind_scope(raw['assign_work'], packet['materials'], task_material_protocol=packet.get('task_material_protocol')))
    if (packet['current_business_request'].get('evidence',{}).get('review_scope',{}).get('mode')=='incomplete_resolution'
            and isinstance(raw,dict) and set(raw) & {'assign_work','review_work'}):
        raise ValueError('incomplete stage cannot issue work or count as complete review')
    model=_action_model(packet['stage_origin']['stage'], packet['current_business_request'])
    dependency_protocol = packet.get('dependency_protocol')
    if dependency_protocol not in (None, DEPENDENCY_PROTOCOL):
        raise ValueError('invalid task dependency protocol')
    if (protocol is not None or packet['stage_origin']['stage'] == 'task_review') and isinstance(raw, dict) and set(raw) == {'review_work'}:
        value = dict(review_work=team_work_review.parse(packet, raw['review_work']))
    elif isinstance(raw, dict) and set(raw) == {'assign_work'} and (protocol is not None
            or packet['stage_origin']['stage']=='summary' and model in (PlanningSummaryAction, PlanningContinuedSummaryAction)):
        assignment_model = team_work_assignment.decision_model(packet.get('assignment_action_protocol'),packet.get('progress_protocol'),reviewed=bool(dependency_protocol))
        value = dict(assign_work=assignment_model.model_validate(raw['assign_work']).model_dump())
    elif dependency_protocol is not None and packet['stage_origin']['stage'] == 'lead' and isinstance(raw, dict) and set(raw) == {'business_decision'}:
        value = dict(business_decision=dependency_decision_contract(packet['materials']).model_validate(raw['business_decision']).model_dump())
    elif isinstance(raw,dict) and set(raw)=={'task_progress'}:
        value = dict(task_progress=team.parse_progress(_authored_owner_progress(packet,raw['task_progress']),progress_protocol=packet.get('progress_protocol')))
    elif isinstance(raw,dict) and set(raw)=={'ask_role'}:
        value = dict(ask_role=peer.normalize_ask(raw['ask_role'],packet['materials'],peer_protocol,progress_protocol=packet.get('progress_protocol')))
    else:
        value = model.model_validate(raw).model_dump()
    if (packet['stage_origin']['stage']=='summary' and set(value)=={'business_decision'}
            and 'schema' in packet['current_business_request']):
        value['business_decision']=summary.owner_value(packet['current_business_request'],raw['business_decision'])
    kind, = value
    result = value[kind]
    if kind == 'task_progress':
        refs = result['evidence_refs']
    elif kind == 'assign_work':
        refs = [ref for task in result['tasks'] for ref in task['refs']]
        if result['continuation'] is not None:
            refs.extend(result['continuation']['evidence_refs'])
    elif kind == 'ask_role':
        refs = result['refs']
        if result['continuation'] is not None:
            refs = [*refs, *result['continuation']['evidence_refs']]
    else:
        refs = []
    if set(refs) - set(packet['materials']):
        raise ValueError('owner output cites outside its actual complete input scope')
    return kind, result


def _safe_errors(packet, raw, error):
    """Project the actual action's fields, never union noise or rejected values."""
    raw=team_work_assignment.normalize_action(packet,raw)
    from app.api.research_metadata_jobs import RetiredReviewDependency
    if isinstance(error, RetiredReviewDependency):
        kind = next(iter(raw))
        return dict(issues=[dict(path=[kind, *error.path], rule='retired_review_dependency')])
    if isinstance(raw,dict) and set(raw)=={'stall_disposition'}:
        if packet.get('stall_context') is None:
            return dict(issues=[dict(path=[],rule='owner_stall_not_active')])
        return dict(issues=_stall().safe_errors(packet,raw,error))
    stage=packet['stage_origin']['stage']
    business_model={'lead':decision_contract(packet.get('current_business_request', {}).get('materials')),
                    'summary':summary.summary_contract(packet.get('current_business_request', {}).get('evidence', {})),
                    'coordination':coordination.Decision,'task_review':coordination.Decision,
                    'peer_update_review':PeerDecision,
                    'supplement_review':SupplementDecision,
                    'stalled_review':stalled_review.decision_contract(packet.get('current_business_request', {}))}[stage]
    models = {'task_progress':team.progress_model(packet.get('progress_protocol')),'ask_role':peer.ask_model(packet.get('progress_protocol')),'business_decision':business_model}
    if team_work_assignment.enabled(packet['materials']) and (stage == 'summary' or packet.get('assignment_context') is not None):
        models['assign_work'] = team_work_assignment.decision_model(packet.get('assignment_action_protocol'),packet.get('progress_protocol'),reviewed=bool(packet.get('dependency_protocol')))
    if stage == 'task_review' or stage == 'summary' and packet.get('assignment_context') is not None:
        models['review_work'] = team_work_review.ReviewWork
    issues = []
    if isinstance(raw,dict) and len(raw)==1 and next(iter(raw)) in models:
        kind = next(iter(raw))
        try:
            submitted = raw[kind]
            if kind == 'task_progress':
                submitted = _authored_owner_progress(packet, submitted)
            if kind == 'business_decision' and stage == 'lead' and packet.get('task_material_protocol') is not None:
                submitted = team_work_assignment.bind_primary_scope(
                    submitted, packet['materials'], packet['task_material_protocol'])
            if kind == 'ask_role':
                submitted = peer.normalize_ask(submitted, packet['materials'], packet.get('peer_request_protocol'))
            if kind in ('business_decision', 'review_work') and stage == 'summary':
                submitted = summary.bind_summary(packet['current_business_request']['evidence'], submitted,
                    packet.get('summary_binding_protocol'))
            if kind == 'assign_work' and team_work_assignment.scope_protocol(packet) == team_work_assignment.SCOPE_PROTOCOL:
                submitted = team_work_assignment.bind_scope(submitted, packet['materials'], task_material_protocol=packet.get('task_material_protocol'))
            value = models[kind].model_validate(submitted).model_dump()
        except ValidationError as invalid:
            fields = rejection.schema_fields(packet['schema'])
            if kind == 'assign_work':
                issues.extend(team_work_assignment.schema_validation_issues(invalid, submitted, fields))
            else:
                issues.extend(dict(path=[kind,*[part if type(part)is int or part in fields else 'unknown_field' for part in item['loc']]],rule='schema_validation')
                              for item in invalid.errors(include_input=False,include_url=False))
            value = None
        except ValueError:
            issues.append(dict(path=[kind], rule='owner_stage_contract'))
            value = None
        if value is not None:
            if kind=='task_progress':
                if set(value['evidence_refs'])-set(packet['materials']):
                    issues.append(dict(path=[kind,'evidence_refs'],rule='material_references'))
                waiting = value['wait_for']
                if waiting and waiting['kind']=='peer' and waiting['request_id'] not in _own_peer_ids(packet):
                    issues.append(dict(path=[kind,'wait_for','request_id'],rule='peer_request_identity'))
            elif kind=='ask_role':
                if set(value['refs'])-set(packet['materials']):
                    issues.append(dict(path=[kind,'refs'],rule='material_references'))
                if value['continuation'] and set(value['continuation']['evidence_refs'])-set(packet['materials']):
                    issues.append(dict(path=[kind,'continuation','evidence_refs'],rule='material_references'))
            elif kind == 'review_work':
                try:
                    team_work_review.parse(packet, value)
                except ValueError:
                    issues.append(dict(path=[kind], rule='work_review_submission'))
            elif kind == 'assign_work':
                issues.extend(team_work_assignment.material_reference_issues(packet, value))
                if not issues:
                    issues.append(dict(path=[kind],rule='assignment_contract'))
            elif packet['stage_origin']['stage']=='lead':
                issues.extend(dict(path=[kind,*issue['path']],rule=issue['rule']) for issue in lead.safe_errors(packet,value))
            elif packet['stage_origin']['stage']=='summary':
                issues.extend(summary_work.safe_errors(packet,value,error))
            elif packet['stage_origin']['stage']=='peer_update_review':
                issues.extend(_peer_work().safe_errors(packet,value,error))
            elif packet['stage_origin']['stage']=='supplement_review':
                issues.extend(_supplement_work().safe_errors(packet,value,error))
            elif packet['stage_origin']['stage']=='stalled_review':
                issues.extend(_stalled_work().safe_errors(packet,value,error))
            else:
                schema = packet['current_business_request']['schema']
                for field in ('task_order','stopped_task_ids'):
                    allowed = schema['properties'][field]['items']['enum']
                    for index,key in enumerate(value[field]):
                        if key not in allowed:
                            issues.append(dict(path=[kind,field,index],rule='task_identity'))
                definition = schema['$defs']['Dependency']['properties']
                for index,item in enumerate(value['dependencies']):
                    if item['task_id'] not in definition['task_id']['enum']:
                        issues.append(dict(path=[kind,'dependencies',index,'task_id'],rule='task_identity'))
                    if set(item['depends_on'])-set(definition['depends_on']['items']['enum']):
                        issues.append(dict(path=[kind,'dependencies',index,'depends_on'],rule='dependency_contract'))
    elif isinstance(raw, dict) and set(raw) & set(models):
        actions = set(raw) & set(models)
        invalid = set(raw) - actions if len(actions) == 1 else set(raw)
        fields = set(packet) | set(packet['current_business_request']) | rejection.schema_fields(packet['schema'])
        issues.extend(dict(path=[key if key in fields or key in models else 'unknown_field'], rule='schema_validation')
                      for key in sorted(invalid))
    elif (isinstance(raw, dict) and raw.keys() <= business_model.model_fields.keys()
            and {name for name, field in business_model.model_fields.items() if field.is_required()} <= raw.keys()):
        issues.append(dict(path=['business_decision'],rule='required_action_wrapper'))
    else:
        issues.append(dict(path=[],rule='schema_validation'))
    if not issues:
        issues.append(dict(path=[],rule='owner_stage_contract'))
    return dict(issues=list({canonical(issue):issue for issue in issues}.values()))


def _own_peer_ids(packet):
    return {seal([packet['version'],dict(kind='owner_stage',owner_work_id=packet['owner_work_id'],
                    step_binding=item['step_binding'],stage_origin=packet['stage_origin']),item['ask_role']])
            for item in packet['prior_requests']}


def _objective_signature(packet, raw, errors):
    """Compare still-rejected contracts; explanation changes are not corrections."""
    def choice(value, allowed):
        return value if isinstance(value,str) and value in allowed else '<invalid_choice>'
    def refs(value, allowed, *, ordered=False):
        if not isinstance(value,list):
            return dict(invalid_type=type(value).__name__)
        projected = [choice(item,allowed) for item in value]
        return projected if ordered else sorted(set(projected))
    def progress(value):
        if not isinstance(value,dict):
            return dict(invalid_type=type(value).__name__)
        waiting = value.get('wait_for')
        if isinstance(waiting,dict):
            kind = choice(waiting.get('kind'),('due','peer'))
            if kind=='peer':
                waiting = dict(kind=kind,request_id=choice(waiting.get('request_id'),_own_peer_ids(packet)))
            elif kind=='due':
                bad_at = any(issue['path'][-1:] == ['at'] for issue in errors['issues'])
                waiting = dict(kind=kind,at='<invalid_time>' if bad_at else waiting.get('at'))
            else:
                waiting = dict(kind=kind)
        elif waiting is not None:
            waiting = dict(invalid_type=type(waiting).__name__)
        return dict(next_action=choice(value.get('next_action'),('continue','wait')),
                    evidence_refs=refs(value.get('evidence_refs'),packet['materials']),wait_for=waiting)
    if isinstance(raw,dict) and set(raw)=={'stall_disposition'} and packet.get('stall_context') is not None:
        projected=dict(kind='stall_disposition',value=_stall().signature(packet,raw['stall_disposition'],errors))
    elif not isinstance(raw,dict) or len(raw)!=1 or next(iter(raw)) not in ('task_progress','ask_role','business_decision','assign_work','review_work'):
        projected = dict(invalid_wrapper=True,invalid_type=type(raw).__name__)
    else:
        kind,value = next(iter(raw.items()))
        if kind=='task_progress':
            projected = dict(kind=kind,value=progress(value))
        elif kind=='ask_role':
            projected = (dict(kind=kind,role=choice(value.get('role'),team.TARGET),refs=refs(value.get('refs'),packet['materials']),
                continuation=progress(value['continuation']) if value.get('continuation') is not None else None)
                if isinstance(value,dict) else dict(kind=kind,invalid_type=type(value).__name__))
        elif kind == 'review_work':
            items = value.get('items') if isinstance(value, dict) else None
            projected = dict(kind=kind, items=[
                {key: field for key, field in item.items() if key not in ('reason', 'basis')}
                if isinstance(item, dict) else dict(invalid_type=type(item).__name__)
                for item in items] if isinstance(items, list) else dict(invalid_type=type(items).__name__))
        elif kind == 'assign_work':
            projected = dict(kind=kind,tasks=lead.signature(dict(assignments=value.get('tasks')) if isinstance(value,dict) else value,packet['materials']))
        elif packet['stage_origin']['stage']=='lead':
            projected=dict(kind=kind,assignments=lead.signature(value,packet['materials']))
        elif packet['stage_origin']['stage']=='summary':
            projected=dict(kind=kind,value=summary_work.signature(packet,value,errors))
        elif packet['stage_origin']['stage']=='peer_update_review':
            projected=dict(kind=kind,value=_peer_work().signature(packet,value,errors))
        elif packet['stage_origin']['stage']=='supplement_review':
            projected=dict(kind=kind,value=_supplement_work().signature(packet,value,errors))
        elif packet['stage_origin']['stage']=='stalled_review':
            projected=dict(kind=kind,value=_stalled_work().signature(packet,value,errors))
        elif isinstance(value,dict):
            schema = packet['current_business_request']['schema']
            definition = schema['$defs']['Dependency']['properties']
            dependencies = value.get('dependencies')
            if isinstance(dependencies,list):
                dependencies = sorted({canonical(dict(task_id=choice(item.get('task_id'),definition['task_id']['enum']),
                    depends_on=refs(item.get('depends_on'),definition['depends_on']['items']['enum'])))
                    if isinstance(item,dict) else canonical(dict(invalid_type=type(item).__name__)) for item in dependencies})
            else:
                dependencies = dict(invalid_type=type(dependencies).__name__)
            projected = dict(kind=kind,action=choice(value.get('action'),('revise_dependencies','set_order','stop_affected')),
                dependencies=dependencies,task_order=refs(value.get('task_order'),schema['properties']['task_order']['items']['enum'],ordered=True),
                stopped_task_ids=refs(value.get('stopped_task_ids'),schema['properties']['stopped_task_ids']['items']['enum']))
        else:
            projected = dict(kind=kind,invalid_type=type(value).__name__)
    business = {key:value for key,value in packet['current_business_request'].items()
                if key not in ('binding','dispatch_binding','schema','instruction')}
    facts = dict(materials=packet['materials'],source_versions=packet['source_versions'],business=business,
                 peer_messages=packet['peer_messages'])
    def stable_issue(issue):
        path = list(issue['path'])
        if len(path)>2 and path[:2]==['business_decision','dependencies'] and type(path[2]) is int:
            value = raw.get('business_decision') if isinstance(raw,dict) else None
            values = value.get('dependencies') if isinstance(value,dict) else None
            item = values[path[2]] if isinstance(values,list) and path[2]<len(values) else None
            key = item.get('task_id') if isinstance(item,dict) else None
            allowed = packet['current_business_request']['schema']['$defs']['Dependency']['properties']['task_id']['enum']
            path[2] = choice(key,allowed)
        return dict(issue,path=path)
    return seal([projected,sorted({canonical(stable_issue(issue)) for issue in errors['issues']}),facts])


def _state_after_result(step):
    receipt = step['receipt']
    if step['status'] != 'accepted':
        return step['status']
    if receipt['application'] is None:
        return 'applying'
    kind, value = receipt['output_kind'], receipt['value']
    if kind == 'business_decision':
        return 'completed'
    if kind == 'review_work':
        return ('completed' if step['packet']['stage_origin']['stage'] == 'task_review'
                and all(item['outcome'] == 'adopt' for item in value['items']) else 'ready')
    if kind == 'stall_disposition':
        return 'paused'
    if kind == 'assign_work':
        progress = value['continuation']
        return 'ready' if progress is not None and progress['next_action'] == 'continue' else 'waiting'
    if kind == 'ask_role':
        return 'ready' if value['continuation'] is not None else 'waiting'
    return 'ready' if value['next_action'] == 'continue' else 'waiting'


def _stall_claim(rows,packet,prior):
    context=packet.get('stall_context')
    if not isinstance(context,dict) or prior is None:
        return False
    read=next((row for row in rows if row['binding']==context.get('read_binding')
               and row['event']['op']=='stall_read'),None)
    expected=dict(step_binding=prior['packet']['binding'],result_binding=prior['result_binding'],
                  status=prior['status'],safe_errors=prior['safe_errors'])
    return (read is not None and read['event']['case_id']==context.get('case_id')
            and read['event']['read_from']==context.get('read_from')==expected)


def replay(db, version, owner_work_id):
    proofs = None
    if (isinstance(db, specialist_rounds._ReadSnapshot) and db.in_transaction
            and db.execute('PRAGMA query_only').fetchone()[0] == 1):
        proofs = db.proofs
    else:
        scope = summary._summary_proof_call.get()
        if scope is not None and scope['db'] is db and db.in_transaction:
            if scope['changes'] != db.total_changes:
                scope['memo'].clear()
                scope['changes'] = db.total_changes
            proofs = scope['memo']
    key = ('owner_work_replay', version, owner_work_id, db.total_changes)
    if proofs is not None and key in proofs:
        return deepcopy(proofs[key])
    state = _replay(db, version, owner_work_id)
    if proofs is not None:
        proofs[key] = deepcopy(state)
    return state


def _replay(db, version, owner_work_id):
    rows = history(db, version, owner_work_id)
    if not rows:
        return None
    state = dict(owner_work_id=owner_work_id, version=version, project=None, stage_origin=None, activation=None,
        state='ready', claim=None, ticket=None, steps=[], peer_messages=[], progress=None, application=None,
        stall=None,head=rows[-1]['binding'])
    for index,row in enumerate(rows):
        event = row['event']
        if event['op'] == 'ensure' and state['project'] is None:
            if seal([event['project'], version, event['stage_origin']]) != owner_work_id:
                raise ValueError('owner identity differs from its immutable stage origin')
            state.update(project=event['project'], stage_origin=event['stage_origin'], activation=event['activation'])
        elif event['op'] in ('stall_open','stall_read','stall_disposition') and state['project'] is not None:
            _stall().replay_event(state,row)
        elif event['op'] == 'claim' and state['project'] is not None and state['state'] in ('ready','waiting','rejected','no_progress','paused'):
            packet = event['packet']
            prior = state['steps'][-1] if state['steps'] else None
            if 'contract_update' in packet:
                previous=prior['packet'] if prior else None
                expected=dict(protocol=summary.USER_REQUEST_PROTOCOL,
                    previous_step_binding=previous['binding'] if previous else None,
                    previous_schema_hash=seal(previous['schema']) if previous else None,
                    schema_hash=seal(packet['schema']))
                if (packet['stage_origin']['stage']!='summary' or packet['contract_update']!=expected
                        or packet['current_business_request'].get('user_request_protocol')!=summary.USER_REQUEST_PROTOCOL):
                    raise ValueError('owner contract update differs from its actual previous step and new schema')
            expected_parent = prior['result_binding'] if prior else None
            if prior and prior['status']=='contract_superseded':
                reference=prior['contract_capability']['reference']
                name=prior['contract_capability']['decision']['capability']
                wire=name in ('owner_summary_opinions','owner_assistance_opinions')
                field='owner_summary_wire_protocol' if name=='owner_summary_opinions' else 'owner_assistance_wire_protocol'
                if name=='role_tool_scope':
                    if packet.get('platform_capabilities')!=prior['contract_capability']['declaration']:
                        raise ValueError('replacement claim differs from its exact material-scoped tool declaration')
                elif ((wire and packet.get(field)!=reference['protocol']) or
                        (not wire and (packet['current_business_request'].get('user_request_protocol')!=reference['protocol']
                        or seal(packet['current_business_request']['schema'])!=reference['schema_hash']))):
                    raise ValueError('replacement claim differs from its actual declared contract capability')
            expected_repair = (dict(step_binding=prior['packet']['binding'],result_binding=prior['result_binding'],safe_errors=prior['safe_errors'])
                               if prior and prior['status']=='rejected' else None)
            resume = packet['work_resume_context']
            if prior and prior['status']=='no_progress':
                expected = dict(step_binding=prior['packet']['binding'],result_binding=prior['result_binding'],status='no_progress',safe_errors=prior['safe_errors'])
                if resume is None:
                    if not _stall_claim(rows[:index],packet,prior):
                        raise ValueError('owner no-progress claim has no real work or stall disposition source')
                elif (not isinstance(resume,dict) or set(resume)!={'from','works','purpose'} or resume['from']!=expected
                      or not isinstance(resume['works'],list)
                      or not resume['works'] and not (state['stage_origin']['stage']=='summary'
                          and isinstance(resume['purpose'],dict) and isinstance(resume['purpose'].get('decision_uses'),list)
                          and resume['purpose']['decision_uses'])):
                    raise ValueError('owner no-progress claim requires its immediate result and new related work')
            elif resume is not None:
                raise ValueError('owner work resume cannot replace a different prior business state')
            if state['state']=='paused' and not _stall_claim(rows[:index],packet,prior):
                raise ValueError('paused owner claim has no actual same-matter reopening read')
            if (packet['owner_work_id'] != owner_work_id or packet['stage_origin'] != state['stage_origin']
                    or packet['project'] != state['project'] or packet['version'] != version
                    or packet['binding'] != seal({key: value for key, value in packet.items() if key != 'binding'})
                    or event['ticket'] != ticket(packet) or packet['parent_step_binding']!=expected_parent
                    or packet['repair_context']!=expected_repair):
                raise ValueError('owner step differs from its exact immutable stage')
            state['steps'].append(dict(packet=packet,ticket=event['ticket'],status='claimed',raw=None,receipt=None,safe_errors=None,result_binding=None))
            state.update(state='claimed', claim=packet, ticket=event['ticket'], application=None)
        elif event['op'] == 'revalidation_claim_retired' and state['state'] == 'claimed':
            unused = state['steps'][-1]
            previous = state['steps'][-2] if len(state['steps']) > 1 else None
            if (set(event) != {'op','step_binding','previous_step_binding','previous_result_binding','ticket','engineering_rule'}
                    or event['engineering_rule'] != 'stage_delivery_assessment_v1'
                    or event['step_binding'] != unused['packet']['binding'] or event['ticket'] != unused['ticket']
                    or previous is None or event['previous_step_binding'] != previous['packet']['binding']
                    or event['previous_result_binding'] != previous['result_binding']
                    or unused['packet']['parent_step_binding'] != previous['result_binding']
                    or unused['packet']['business_request_binding'] != previous['packet']['business_request_binding']
                    or not _delivery_assessment_rejection(previous)):
                raise ValueError('engineering revalidation needs its exact unused successor and rejected original')
            unused['status'] = 'superseded'
            state.update(state=previous['status'], claim=previous['packet'], ticket=previous['ticket'])
        elif ((event['op'] == 'result' and state['state'] == 'claimed')
              or event['op'] == 'revalidated_result' and state['state'] in ('rejected', 'no_progress')):
            if event['step_binding'] != state['claim']['binding'] or event['status'] not in ('accepted','rejected','no_progress'):
                raise ValueError('owner result differs from its outstanding actual step')
            if event['op'] == 'revalidated_result':
                old = next(step for step in state['steps'] if step['packet']['binding'] == event['step_binding'])
                previous = next(item['event'] for item in rows[:index] if item['binding'] == old['result_binding'])
                if (event['status'] != 'accepted' or event['previous_result_binding'] != old['result_binding']
                        or event['raw'] != old['raw'] or event['producer'] != previous['producer']
                        or not (_clarification_design_rejection(old) if 'engineering_rule' not in event else
                            event['engineering_rule'] == 'stage_delivery_assessment_v1' and _delivery_assessment_rejection(old))):
                    raise ValueError('owner revalidation changed the original revision or its producer')
            rejection._producer(event['producer'], 'owner_work', state['ticket'])
            if 'receipt_kind' in event or 'format_diagnostic' in event:
                if (event.get('receipt_kind')!='provider_format' or event['status']=='accepted' or event['raw'] is not None):
                    raise ValueError('owner formatting receipt cannot become a research answer')
                _format_diagnostic(state['claim'],event['format_diagnostic'],event['producer'])
            receipt = None
            if event['status'] == 'accepted':
                kind, value = _parse(state['claim'], event['raw'])
                receipt = dict(owner_work_id=owner_work_id,step_binding=event['step_binding'],context_binding=state['claim']['context_binding'],
                    producer=event['producer'],result_binding=row['binding'],output_kind=kind,value=value,application=None)
                if kind == 'task_progress':
                    state['progress'] = value
                elif kind in ('ask_role', 'assign_work') and value['continuation'] is not None:
                    state['progress'] = value['continuation']
            active_step = next(step for step in state['steps'] if step['packet']['binding'] == event['step_binding'])
            active_step.update(status=event['status'],raw=event['raw'],receipt=receipt,safe_errors=event.get('safe_errors'),result_binding=row['binding'])
            if event.get('receipt_kind')=='provider_format':
                state['steps'][-1]['format_diagnostic']=deepcopy(event['format_diagnostic'])
            state['state'] = 'applying' if receipt is not None else event['status']
        elif event['op'] == 'application' and state['state'] == 'applying':
            active_step = next(step for step in state['steps'] if step['packet']['binding'] == state['claim']['binding'])
            receipt = active_step['receipt']
            if event['step_binding'] != receipt['step_binding'] or set(event['application']) != {'kind','binding'}:
                raise ValueError('owner application has no exact accepted step')
            if event['application']['kind'] != receipt['output_kind']:
                raise ValueError('owner application differs from its actual output kind')
            receipt['application'] = event['application']
            if 'author_note' in event:
                active_step['author_note_applied'] = row['binding']
            state.update(state=_state_after_result(active_step), application=event['application'])
        elif event['op'] == 'superseded' and state['state'] == 'claimed':
            disposition = event['disposition']
            _superseded_disposition(state, event['step_binding'], disposition)
            state['steps'][-1].update(status='superseded')
            state.update(state='superseded', superseded=deepcopy(disposition))
        elif event['op'] == 'interrupted' and state['state'] == 'claimed':
            _interrupted_receipt(db, version, state, event['step_binding'], event['raw'],
                                 event['producer'], event['disposition'], event.get('context_interruption'))
            state['steps'][-1].update(status='interrupted', raw=deepcopy(event['raw']),
                                      result_binding=row['binding'])
            state.update(state='interrupted', interruption=deepcopy(event['disposition']),
                         context_interruption=deepcopy(event.get('context_interruption')))
        elif event['op'] == 'context_superseded' and state['state'] == 'claimed':
            _require_context_replacement(db, version, state, event)
            state['steps'][-1].update(status='superseded')
            state.update(state='superseded', superseded=dict(source_binding=event['source_binding']))
        elif event['op']=='contract_superseded' and state['state']=='claimed':
            capability=event.get('capability',{})
            required={'op','step_binding','ticket','capability','input_scope_fingerprint'}
            if (set(event) not in (required,required|{'local_reservation'})
                    or event['step_binding']!=state['claim']['binding'] or event['ticket']!=state['ticket']
                    or not _valid_contract_capability(state['claim'],capability)):
                raise ValueError('unreserved contract replacement differs from its actual original claim')
            if 'local_reservation' in event:
                from . import owner_contract_reconciliation
                owner_contract_reconciliation.validate_source(event['local_reservation'],state['claim'])
            state['steps'][-1].update(status='contract_superseded',result_binding=row['binding'],
                contract_capability=deepcopy(capability),input_scope_fingerprint=event['input_scope_fingerprint'])
            state.update(state='ready',claim=None,ticket=None)
        elif event['op'] == 'peer_message' and state['project'] is not None:
            pointer = dict(request_id=event['request_id'],message_id=event['message_id'])
            if pointer in state['peer_messages']:
                raise ValueError('duplicate owner peer message registration')
            state['peer_messages'].append(pointer)
        else:
            raise ValueError('invalid owner work journal sequence')
    return state


def records(db, version):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
        return []
    result = []
    for body in specialist_rounds.subject_heads(db, 'team-owner-work', version):
        subject = body['decision']['subject']
        result.append(replay(db, version, subject[2]))
    return result


def ensure(db, version, project, stage_origin, activation):
    with team._write(db):
        specialist_rounds.initialize(db)
        require_activation(db, version, stage_origin, activation)
        if stage_origin['stage']=='lead':
            original=lead.require_origin(db,version,stage_origin,activation)
            if original['event']['project']!=project or team.status(db,version)['phase']!='preparing':
                raise ValueError('lead owner is not the current prepared project')
        elif stage_origin['stage']=='summary':
            if summary_work._project(db,version)!=project:
                raise ValueError('summary owner is not the actual prepared project')
            existing=[record for record in records(db,version) if record['stage_origin']['stage']=='summary']
            if any(record['stage_origin']==stage_origin and record['state']=='completed' or
                   record['stage_origin']!=stage_origin and record['state'] not in ('completed','superseded','interrupted') for record in existing):
                raise ValueError('summary episode is completed or another episode is active')
        elif stage_origin['stage']=='task_review':
            original=team_task_review.require_origin(db,version,stage_origin,activation)
            if original['event']['packet']['project']!=project:
                raise ValueError('task review source belongs to another project')
        elif stage_origin['stage']=='supplement_review':
            original=_supplement_work().require_origin(db,version,stage_origin,activation)
            if original['event']['packet']['project']!=project:
                raise ValueError('supplement owner source belongs to another project')
        elif stage_origin['stage']=='peer_update_review':
            original=_peer_work().require_origin(db,version,stage_origin,activation)
            if original['event']['packet']['project']!=project:
                raise ValueError('peer owner source belongs to another project')
        work_id = seal([project, version, stage_origin])
        state = replay(db, version, work_id)
        if state is None:
            team.ws._initialize_task_notes(db)
            _append(db, version, work_id, dict(op='ensure',project=project,stage_origin=stage_origin,activation=activation))
        return work_id


@lru_cache(maxsize=16)
def _action_schema(model):
    return model.model_json_schema()


def _enable_owner_note_changes(schema):
    partial = deepcopy(schema['$defs']['TaskProgress'])
    partial['required'] = ['next_action']
    schema['$defs']['ProgressAction']['properties']['task_progress'] = partial


def _schema(business, materials, stall_context=None, *, assignment_scope_protocol=None, peer_request_protocol=None,
            summary_binding_protocol=None, design_reference_scope=None, stage=None, allow_review=False, dependency_protocol=None, task_material_protocol=None, assignment_action_protocol=None, progress_protocol=None, allow_note_changes=False):
    stage = stage if stage is not None else business.get('stage', 'coordination' if 'case_id' in business else None)
    leading=stage=='lead'
    model = _action_model(stage, business)
    schema = deepcopy(_action_schema(model))
    schema['oneOf'] = schema.pop('anyOf')
    decision = deepcopy(business['schema'])
    definitions = decision.pop('$defs', {})
    schema['$defs'].update(definitions)
    schema['$defs'][{'lead':'MethodMetadataDecision' if model is MethodLeadAction else 'MetadataDecision',
                     'task_review':'Decision','summary':'ContinuedSummary' if model in (ContinuedSummaryAction, PlanningContinuedSummaryAction) else 'Summary','coordination':'Decision',
                     'peer_update_review':'PeerDecision',
                     'supplement_review':'SupplementDecision',
                     'stalled_review':'MethodDecision' if model is MethodStalledAction else 'Decision'}[stage]] = decision
    if model in (PlanningSummaryAction, PlanningContinuedSummaryAction):
        schema['$defs']['MethodTaskJob']['properties']['refs']['items'] = dict(type='string', enum=sorted(materials))
    if assignment_scope_protocol is not None:
        if (assignment_scope_protocol != team_work_assignment.SCOPE_PROTOCOL
                or stage not in team_work_assignment.ASSIGNMENT_STAGES):
            raise ValueError('invalid owner assignment scope protocol')
        if model not in (PlanningSummaryAction, PlanningContinuedSummaryAction):
            assignment = AssignWorkAction.model_json_schema()
            schema['$defs'].update(assignment.pop('$defs', {}))
            schema['oneOf'].append(assignment)
            schema['$defs']['MethodTaskJob']['properties']['refs']['items'] = dict(type='string', enum=sorted(materials))
        if stage == 'summary' and allow_review:
            review = ReviewWorkAction.model_json_schema()
            schema['$defs'].update(review.pop('$defs', {}))
            schema['oneOf'].append(review)
        required = schema['$defs']['MethodTaskJob']['required']
        required.remove('refs')
    if assignment_action_protocol not in (None, team_work_assignment.ASSIGNMENT_ACTION_PROTOCOL):
        raise ValueError('unknown owner assignment action protocol')
    if assignment_action_protocol is not None and (assignment_scope_protocol != team_work_assignment.SCOPE_PROTOCOL
            or stage not in team_work_assignment.ASSIGNMENT_STAGES):
        raise ValueError('assignment action protocol requires actual assignment capability')
    if assignment_action_protocol is None and 'AssignWork' in schema['$defs']:
        from . import team_assignment_history
        historical = team_assignment_history.AssignWork.model_json_schema()
        historical.pop('$defs', None)
        schema['$defs']['AssignWork'] = historical
    if progress_protocol not in (None,team.TASK_PROGRESS_PROTOCOL):
        raise ValueError('unknown task progress protocol')
    if progress_protocol is None:
        from . import team_assignment_history
        historical_progress = team_assignment_history.TaskProgress.model_json_schema()
        historical_progress.pop('$defs',None)
        schema['$defs']['TaskProgress']=historical_progress
    if task_material_protocol is not None:
        if (task_material_protocol != team_work_assignment.TASK_MATERIAL_PROTOCOL
                or not team_work_assignment.enabled(materials)
                or not (leading or assignment_scope_protocol == team_work_assignment.SCOPE_PROTOCOL)):
            raise ValueError('task material protocol requires an actual owner assignment')
        definition = ('MethodTaskJob' if model is MethodLeadAction else 'TaskJob') if leading else 'MethodTaskJob'
        refs = schema['$defs'][definition]['properties']['refs']
        refs['description'] = 'Select only materials required for this task. Omission binds the original question only.'
        refs['default'] = ['_question']
        if 'refs' in schema['$defs'][definition]['required']:
            schema['$defs'][definition]['required'].remove('refs')
    if dependency_protocol not in (None, DEPENDENCY_PROTOCOL):
        raise ValueError('invalid task dependency protocol')
    if dependency_protocol is not None:
        for name in ('TaskJob', 'MethodTaskJob'):
            if name in schema['$defs']:
                schema['$defs'][name]['properties']['review_dependencies'] = dict(type='array',items=dict(type='string'),default=[])
    if stage == 'task_review':
        summary.apply_binding_schema(schema, summary.SUMMARY_BINDING_PROTOCOL)
    if leading:
        task_model = 'MethodTaskJob' if model is MethodLeadAction else 'TaskJob'
        schema['$defs'][task_model]['properties']['refs']['items']=dict(type='string',enum=sorted(materials))
    if stage in ('peer_update_review','supplement_review'):
        schema['$defs']['RequestRevision']['properties']['refs']['items']=dict(type='string',enum=sorted(materials))
    if stage=='stalled_review' and business['task_kind']=='primary':
        task_model = 'MethodSuccessorTask' if model is MethodStalledAction else 'SuccessorTask'
        for definition in (task_model,'Redirect'):
            schema['$defs'][definition]['properties']['refs']['items']=dict(type='string',enum=sorted(materials))
    for model, field in (('TaskProgress','evidence_refs'),('AssignmentContinuation','evidence_refs'),('AskRole','refs')):
        if model in schema['$defs']:
            schema['$defs'][model]['properties'][field]['items'] = dict(type='string',enum=sorted(materials))
    peer.apply_request_schema(schema['$defs']['AskRole'], materials, peer_request_protocol)
    if summary_binding_protocol is not None:
        if stage != 'summary':
            raise ValueError('summary binding protocol requires a summary owner')
        summary.apply_binding_schema(schema, summary_binding_protocol)
    if design_reference_scope is not None:
        if stage != 'summary' or design_reference_scope != summary.design_reference_scope(business['evidence']):
            raise ValueError('design reference scope differs from its actual summary evidence')
        schema['$defs']['ResearchDesign']['properties']['evidence_refs']['items'] = dict(
            type='string', enum=design_reference_scope['refs'])
    if stall_context is not None:
        extension=deepcopy(_stall().disposition_schema(stall_context,materials))
        schema['$defs'].update(extension.pop('$defs',{}))
        schema['oneOf'].append(extension)
    if business.get('evidence',{}).get('review_scope',{}).get('mode')=='incomplete_resolution':
        schema['oneOf']=[choice for choice in schema['oneOf']
            if not set(schema['$defs'].get(choice.get('$ref','').split('/')[-1],choice).get('properties',{})) & {'assign_work','review_work'}]
    if allow_note_changes:
        _enable_owner_note_changes(schema)
    return team_work_assignment.task_definition_schema(schema) if task_material_protocol else schema


def _business_request(db,version,origin):
    if origin['stage']=='task_review':
        return team_task_review.business_request(db,version,origin)
    if origin['stage']=='supplement_review':
        return _supplement_work().business_request(db,version,origin)
    if origin['stage']=='stalled_review':
        return _stalled_work().business_request(db,version,origin)
    if origin['stage']=='peer_update_review':
        return _peer_work().business_request(db,version,origin)
    if origin['stage']=='lead':
        return lead.business_request(db,version,origin)
    if origin['stage']=='summary':
        return summary_work.business_request(db,version,origin)
    if origin['stage']!='coordination':
        raise ValueError('owner business stage is not implemented')
    return coordination.owner_business_request(db,version,origin)


def _require_business_request(db,version,origin,business,*,current,scope_memo=None,visiting=frozenset()):
    if origin['stage']=='task_review':
        return team_task_review.require_business_request(db,version,origin,business,current=current)
    if origin['stage']=='supplement_review':
        return _supplement_work()._require_business_request(db,version,origin,business,current=current,
            scope_memo={} if scope_memo is None else scope_memo,visiting=visiting)
    if origin['stage']=='stalled_review':
        return _stalled_work()._require_business_request(db,version,origin,business,current=current,
            scope_memo={} if scope_memo is None else scope_memo,visiting=visiting)
    if origin['stage']=='peer_update_review':
        return _peer_work()._require_business_request(db,version,origin,business,current=current,
            scope_memo={} if scope_memo is None else scope_memo,visiting=visiting)
    if origin['stage']=='lead':
        return lead.require_business_request(db,version,origin,business,current=current)
    if origin['stage']=='summary':
        return summary_work.require_business_request(db,version,origin,business,current=current,
            scope_memo=scope_memo,visiting=visiting)
    if origin['stage']!='coordination':
        raise ValueError('owner business stage is not implemented')
    return coordination.require_owner_business_request(db,version,origin,business,current=current)


def related_work_facts(db, version, business):
    """Project exact stage work, including its actual completion journal identity."""
    if business.get('stage') in ('lead','summary','peer_update_review','stalled_review','supplement_review','task_review'):
        return []
    from .team_peer_update_review import work_record,work_projection
    record = coordination.replay(db,version,business['case_id'])
    origin = dict(stage='coordination',case_id=business['case_id'],request_binding=record['request_binding'])
    coordination.require_owner_business_request(db,version,origin,business,current=False)
    related = set(record['request']['request']['related_task_ids'])|{record['request']['task_id']}
    rows = team._history(db,version)
    index = next(index for index,row in enumerate(rows) if row['binding']==business['dispatch_binding'])
    prefix = {row['binding'] for row in rows[:index+1]}
    result = []
    for task in business['tasks']:
        if task['task_id'] not in related or task['returned'] is None:
            continue
        task_id,work_id = task['task_id'],task['returned']['work_id']
        actual = work_record(db,version,task_id,work_id)
        projection = work_projection(db,version,task_id,work_id)
        if actual['completion']['binding'] not in prefix or projection['role']!=task['role']:
            raise ValueError('owner related work differs from its frozen business completion')
        result.append(dict(task_id=task_id,role=task['role'],work_id=work_id,completion_binding=actual['completion']['binding'],
            work={key:value for key,value in projection.items() if key!='source_scope'}))
    return result


def _work_resume_context(db, version, previous, business, facts,*,target_manifest=None):
    if previous is None or previous['status']!='no_progress':
        return None
    if business.get('stage')=='summary':
        return summary_work.resume_context(db,version,previous,business,target_manifest=target_manifest)
    if business.get('stage') in ('lead','peer_update_review','stalled_review','supplement_review'):
        return None
    old = previous['packet']['current_business_request']
    seen = {(task['task_id'],task['returned']['work_id']) for task in old['tasks'] if task['returned'] is not None}
    fresh = [fact for fact in facts if (fact['task_id'],fact['work_id']) not in seen]
    if not fresh:
        return None
    known = require_known_result(db,version,previous['packet']['owner_work_id'],previous['packet']['binding'])
    if known['status']!='no_progress':
        raise ValueError('owner work resume has no actual known no-progress result')
    return {'from':dict(step_binding=previous['packet']['binding'],result_binding=known['result_binding'],
        status='no_progress',safe_errors=deepcopy(known['safe_errors'])), 'works':deepcopy(fresh),
        'purpose':{key:business['request'][key] for key in ('requirement','impact')}}


def _work_resume_candidate(db, version, state):
    if state['state']!='no_progress' or not state['steps']:
        return None
    if state['stage_origin']['stage']=='summary':
        candidate=summary_work.resume_candidate(db,version,state)
        return (None,candidate) if candidate is not None else None
    if state['stage_origin']['stage'] in ('lead','peer_update_review','stalled_review','supplement_review'):
        return None
    try:
        business = coordination.owner_business_request(db,version,state['stage_origin'])
        coordination.require_owner_business_request(db,version,state['stage_origin'],business,current=True)
    except ValueError:
        return None
    context = _work_resume_context(db,version,state['steps'][-1],business,related_work_facts(db,version,business))
    return (business,context) if context is not None else None


def _input_parts(db, version, state, business, *, scope_memo, before=None, selected_messages=None, visiting=frozenset(), prepared_stall=None):
    materials, versions = dict(business['materials']), dict(business['source_versions'])
    origins = [dict(kind='business_request',binding=business['binding'])]
    progress, messages, requests = [], [], []
    def merge(values, stamps):
        for ref, value in values.items():
            if ref in materials and (materials[ref] != value or versions[ref] != stamps[ref]):
                raise ValueError('owner input sources conflict across actual origins')
            materials[ref], versions[ref] = value, stamps[ref]
    if state['stage_origin']['stage'] == 'task_review':
        team_task_review.require_origin(db,version,state['stage_origin'],state['activation'])
        terminal=dict(terminal_context=None,materials={},source_versions={},input_origin=None)
    elif state['stage_origin']['stage'] in ('peer_update_review','stalled_review','supplement_review'):
        adapter = (_peer_work() if state['stage_origin']['stage']=='peer_update_review' else
                   _supplement_work() if state['stage_origin']['stage']=='supplement_review' else _stalled_work())
        adapter._require_origin(db,version,state['stage_origin'],state['activation'],
            scope_memo=scope_memo,visiting=visiting)
        terminal=dict(terminal_context=None,materials={},source_versions={},input_origin=None)
    else:
        terminal = require_terminal_input(db,version,state['stage_origin'],state['activation'])
    merge(terminal['materials'],terminal['source_versions'])
    if terminal['input_origin'] is not None:
        origins.append(terminal['input_origin'])
    facts = related_work_facts(db,version,business)
    from .team_peer_update_review import work_scope
    for fact in facts:
        scope = work_scope(db,version,fact['work_id'])
        merge(scope['materials'],scope['source_versions'])
        origins.append(dict(kind='related_work',task_id=fact['task_id'],work_id=fact['work_id'],completion_binding=fact['completion_binding']))
    previous = None
    reviews = []
    note_binding = None
    for step in state['steps']:
        if step['packet']['binding'] == before:
            break
        previous = step
        if step['status']=='contract_superseded':
            origins.append(dict(kind='owner_contract_update',owner_work_id=state['owner_work_id'],
                step_binding=step['packet']['binding'],result_binding=step['result_binding'],
                capability=deepcopy(step['contract_capability'])))
        if step['status'] != 'accepted':
            continue
        receipt = step['receipt']
        if receipt['application'] is None:
            raise ValueError('owner prior step has no actual application')
        prior = _require_input_scope(db, version, step['packet'], memo=scope_memo, visiting=visiting)
        merge(prior['materials'], prior['source_versions'])
        origins.append(dict(kind='owner_step',owner_work_id=state['owner_work_id'],step_binding=receipt['step_binding'],result_binding=receipt['result_binding']))
        if receipt['output_kind'] == 'review_work':
            reviewed = team_work_review.require_application(db, version, receipt, receipt['application']['binding'])
            reviews.append(dict(binding=reviewed['binding'], review=deepcopy(reviewed['event']['review'])))
        if receipt['output_kind'] == 'task_progress':
            progress.append(receipt['value'])
            note_binding = step.get('author_note_applied')
        elif receipt['output_kind'] in ('ask_role', 'assign_work') and receipt['value']['continuation'] is not None:
            progress.append(receipt['value']['continuation'])
            note_binding = step.get('author_note_applied')
        if receipt['output_kind']=='ask_role':
            requests.append(dict(step_binding=receipt['step_binding'],ask_role=deepcopy(receipt['value'])))
    repair = None
    if previous is not None and previous['status']=='rejected':
        known = require_known_result(db,version,state['owner_work_id'],previous['packet']['binding'])
        rejected_scope = _require_input_scope(db,version,known['packet'],memo=scope_memo,visiting=visiting)
        merge(rejected_scope['materials'],rejected_scope['source_versions'])
        origins.append(dict(kind='owner_rejection',owner_work_id=state['owner_work_id'],step_binding=previous['packet']['binding'],result_binding=known['result_binding']))
        repair = dict(step_binding=previous['packet']['binding'],result_binding=known['result_binding'],safe_errors=deepcopy(known['safe_errors']))
    stall_context = prepared_stall if before is None else _stall()._context_for_step(
        db,version,state['owner_work_id'],before,scope_memo=scope_memo,visiting=visiting)
    if stall_context is not None:
        stall_scope=_stall().input_scope(db,version,stall_context,scope_memo=scope_memo,visiting=visiting)
        merge(stall_scope['materials'],stall_scope['source_versions'])
        origins.append(dict(kind='owner_stall',**stall_context['source'],case_id=stall_context['case_id'],read_binding=stall_context['read_binding']))
    if previous is not None and previous['status']=='no_progress':
        old_scope = _require_input_scope(db,version,previous['packet'],memo=scope_memo,visiting=visiting)
        merge(old_scope['materials'],old_scope['source_versions'])
    pointers = _current_peer_messages(db, version, state) if selected_messages is None else selected_messages
    actual_messages = []
    for pointer in pointers:
        if pointer not in state['peer_messages']:
            raise ValueError('owner input has an unregistered helper message')
        actual = peer.require_owner_message(db, version, state['owner_work_id'], pointer['request_id'], pointer['message_id'])
        if not any(item['step_binding']==actual['owner_step_binding'] for item in requests):
            raise ValueError('owner helper answer has no actual prior AskRole in this step context')
        if actual.get('kind') != 'owner_control':
            merge(actual['source_scope']['materials'], actual['source_scope']['source_versions'])
        actual_messages.append(actual)
    target_manifest=(next((step['packet'].get('platform_capabilities') for step in state['steps']
        if step['packet']['binding']==before),None) if before is not None else summary_work.platform_capabilities(db,materials))
    resume = _work_resume_context(db,version,previous,business,facts,target_manifest=target_manifest)
    if previous is not None and previous['status']=='no_progress':
        if resume is None and stall_context is None:
            raise ValueError('owner no-progress step has no actual new related work')
        if resume is not None:
            origins.append(dict(kind='owner_no_progress',owner_work_id=state['owner_work_id'],step_binding=previous['packet']['binding'],result_binding=previous['result_binding']))
    recipient_scope = dict(materials=dict(materials), source_versions=dict(versions),
        input_origins=[*origins, *[dict(kind='peer_message', **pointer)
            for pointer, actual in zip(pointers, actual_messages) if actual.get('kind') != 'owner_control']])
    for pointer, actual in zip(pointers, actual_messages):
        origins.append(dict(kind='peer_message',**pointer))
        messages.append(peer.owner_control_projection(actual, recipient_scope)
                        if actual.get('kind') == 'owner_control' else actual)
    if before is None:
        note = current_note(db,version,state['owner_work_id'],project=state['project'])
        if ((note['binding'] if note else None) != note_binding
                or (note['progress'] if note else None) != (progress[-1] if progress else None)):
            raise ValueError('owner note differs from last applied author progress')
        progress = [note['progress']] if note else []
    elif note_binding is not None:
        progress = progress[-1:]
    parts = dict(materials=materials,source_versions=versions,input_origins=origins,prior_progress=progress,
                prior_requests=requests,peer_messages=messages,terminal_context=terminal['terminal_context'],repair_context=repair,work_resume_context=resume)
    if reviews:
        parts['prior_reviews'] = reviews
    if stall_context is not None:
        parts['stall_context']=stall_context
    return parts


@contextmanager
def _read_snapshot(db):
    owned = not db.in_transaction
    if owned:
        db.execute('BEGIN')
    try:
        yield
    finally:
        if owned:
            db.rollback()


_input_proof_call = ContextVar('owner_input_proof_call', default=None)


def require_input_scope(db, version, packet):
    with _read_snapshot(db):
        current = _input_proof_call.get()
        if current is not None and current[0] is db:
            return _require_input_scope(db,version,packet,memo=current[1],visiting=current[2])
        memo, visiting = {}, frozenset()
        token = _input_proof_call.set((db, memo, visiting))
        try:
            return _require_input_scope(db,version,packet,memo=memo,visiting=visiting)
        finally:
            _input_proof_call.reset(token)


def _require_input_scope(db, version, packet, *, memo, visiting):
    if not db.in_transaction:
        raise ValueError('owner input proof requires an existing database snapshot')
    key = (version,packet['owner_work_id'],packet['binding'])
    if key in visiting:
        raise ValueError('cyclic owner input ancestry')
    proofs = getattr(db, 'proofs', None)
    snapshot_key = ('owner_input_scope', *key)
    if proofs is not None and snapshot_key in proofs:
        original, scope = proofs[snapshot_key]
        if original != packet:
            raise ValueError('owner snapshot input identity has a changed exact packet')
        memo[key] = (original, scope)
        return deepcopy(scope)
    if key in memo:
        original,scope = memo[key]
        if original!=packet:
            raise ValueError('owner cached input identity has a changed exact packet')
        return deepcopy(scope)
    token = _input_proof_call.set((db, memo, visiting | {key}))
    try:
        state = replay(db, version, packet['owner_work_id'])
        if state is None or not any(step['packet'] == packet for step in state['steps']):
            raise ValueError('owner input scope has no exact saved step')
        index = next(index for index,step in enumerate(state['steps']) if step['packet']==packet)
        prior = state['steps'][index-1] if index else None
        if packet['parent_step_binding']!=(prior['result_binding'] if prior else None):
            raise ValueError('owner input parent differs from its immediate actual known result')
        business = _require_business_request(db, version, packet['stage_origin'],packet['current_business_request'],current=False,
            scope_memo=memo,visiting=visiting)
        pointers = [dict(request_id=item['request_id'],message_id=item['message_id']) for item in packet['input_origins'] if item['kind']=='peer_message']
        actual = _input_parts(db,version,state,business,scope_memo=memo,before=packet['binding'],selected_messages=pointers,visiting=visiting|{key})
        if any(packet[key] != actual[key] for key in actual):
            raise ValueError('owner input differs from its full actual origin closure')
        if packet['context_binding'] != seal(dict(business_request_binding=business['binding'],**actual)):
            raise ValueError('owner context binding differs from its actual complete input')
        if 'confirmed_research_context' in packet:
            from . import team_research_context
            team_research_context.require_context(db, packet['project'], version, packet['confirmed_research_context'])
        scope = {field:actual[field] for field in ('materials','source_versions','input_origins')}
        memo[key] = (deepcopy(packet),deepcopy(scope))
        if proofs is not None:
            proofs[snapshot_key] = memo[key]
        return deepcopy(scope)
    finally:
        _input_proof_call.reset(token)


def _current_peer_messages(db, version, state):
    pointers = state['peer_messages']
    if not pointers or not any(row['event']['op'] == 'recover' and 'unreserved' in row['event']
                               for row in team._history(db, version)):
        return pointers
    return [pointer for pointer in pointers if not peer.recovered_transport_diagnostic(
        db, version, pointer['request_id'], pointer['message_id'])]


def _runnable(db, version, state):
    if (state['stage_origin']['stage'] == 'summary' and state['state'] != 'claimed'
            and not summary_work.ready(db, version)):
        return False
    if state['state'] in ('ready','claimed','rejected'):
        return True
    if state['state'] != 'waiting':
        return False
    if state['steps'][-1]['receipt']['output_kind'] == 'assign_work':
        receipt = state['steps'][-1]['receipt']
        return team_work_assignment.results_ready(db, version, receipt)
    consumed = {(item['request_id'],item['message_id']) for item in state['claim']['peer_messages']}
    if any((item['request_id'],item['message_id']) not in consumed for item in _current_peer_messages(db, version, state)):
        return True
    progress = state['progress']
    waiting = progress['wait_for'] if progress else None
    return bool(waiting and waiting['kind']=='due' and datetime.now(timezone.utc)>=datetime.fromisoformat(waiting['at'].replace('Z','+00:00')))


def prepare(db, version, owner_work_id):
    with team._write(db), summary.proof_scope(db):
        scope_memo = {}
        state = replay(db, version, owner_work_id)
        if (state is not None and state['stage_origin']['stage'] == 'task_review'
                and state['state'] != 'claimed'):
            raise ValueError('historical task review is read-only; review the complete research round')
        if state is not None and state['stage_origin']['stage'] == 'summary' and not summary_work.ready(db, version):
            raise ValueError('summary owner is waiting for reviewable evidence')
        if state is not None and state['stage_origin']['stage'] == 'coordination' and state['activation'].get('entry') != 'initial':
            raise ValueError('historical coordination owner work is read-only')
        candidate = _work_resume_candidate(db,version,state) if state and state['state']=='no_progress' else None
        stall_candidate = _stall().candidate(db,version,state) if candidate is None else None
        if state is None or not _runnable(db, version, state) and candidate is None and stall_candidate is None:
            raise ValueError('owner stage has no runnable next step')
        if state['state'] == 'claimed':
            return _require_step(db,version,state['claim'],current=True,scope_memo=scope_memo,visiting=frozenset())
        business = candidate[0] if candidate is not None and candidate[0] is not None else _business_request(db,version,state['stage_origin'])
        _require_business_request(db,version,state['stage_origin'],business,current=True)
        stall_context = _stall().prepare_context(db,version,state) if candidate is None or state.get('stall') else None
        state = replay(db,version,owner_work_id)
        stage = state['stage_origin']['stage']
        parts = _input_parts(db,version,state,business,scope_memo=scope_memo,prepared_stall=stall_context)
        body = dict(project=state['project'],version=version,owner_work_id=owner_work_id,stage_origin=state['stage_origin'],
            parent_step_binding=state['steps'][-1]['result_binding'] if state['steps'] else None,
            activation=state['activation'],current_business_request=business,business_request_binding=business['binding'],
            question=business['question'],minimum_delivery=business['minimum_delivery'],**parts,
            instruction='你是本题负责人，继续处理本人阶段未决工作。说明具体未解问题、新证据或不同办法及其用途。'
                '可留本人进度、点名同事协助或给当前业务阶段的完整business_decision。'
                '协助回信可直接用于继续思考；业务决定仍须通过原阶段范围和任务图守卫。'
                '不复述旧坏回件，不代用户批准计算、启动或结项。'
                + ('汇总前区分团队可处理的缺项和确需用户决定的事项，仅暂停依赖用户答复的工作。'
                   + summary.EVIDENCE_HANDOFF_GUIDANCE
                   + '需要样例检验时由角色自行决定是否试跑及如何设计。接回独立结果后再提交业务决定；'
                   '没有可推进的独立工作时，直接提交确需用户回答的一项问题。'
                   if state['stage_origin']['stage'] == 'summary' else '')
                + ('用户答复后的修订放在 business_decision.design_revision。'
                   'design_revision.design.evidence_refs 只按 design_reference_scope.refs 的可选键填写；'
                   '其他动作继续使用各自 Schema 的材料范围。任务编号、作品编号和确认指纹只用于各自的绑定字段。'
                   '分支的 delivery.status 只有在采纳了支撑该交付的实际回件时才填 satisfied。'
                   '维持原判或未决的分支须按资料缺口说明 blocked 或 unknown，也可按 Schema 省略分支交付评估。'
                   '只有确有可编译计划才选择 prepare_plan；只读设计由你根据本轮实际理由选择收束或继续。'
                   if stage == 'summary' and business['evidence'].get('user_clarifications') else '')
                + ('当前有本人停滞处置事项：说明不同办法如何改变下一步；可继续进度、求助或业务决定，也可给有依据的stall_disposition暂停或退出简报。' if stall_context else ''),
            schema=_schema(business,parts['materials'],stall_context,stage=stage,progress_protocol=team.TASK_PROGRESS_PROTOCOL))
        if stage == 'summary' and business['evidence'].get('user_clarifications'):
            body['wire_action_schema_only'] = True
        body['peer_request_protocol'] = peer.PEER_PROTOCOL
        body['progress_protocol'] = team.TASK_PROGRESS_PROTOCOL
        body['schema'] = _schema(business, parts['materials'], stall_context, peer_request_protocol=peer.PEER_PROTOCOL,stage=stage,allow_review='assignment_context' in body,progress_protocol=team.TASK_PROGRESS_PROTOCOL)
        body['instruction'] += 'task_progress只填summary、unresolved、evidence_refs、next_action及具体wait_for；summary一次说明已做、变化或不同办法及其用途，不重复approach/decision_use。wait_for可省略。ask_role 可省略 continuation 表示等待回信；仅一个可引用来源时可省 refs，多来源须明确选择；纯问题可明确填 refs=[]，只分享选中附件及原题。'
        if stage == 'lead' and team_work_assignment.enabled(parts['materials']):
            body['task_material_protocol'] = team_work_assignment.TASK_MATERIAL_PROTOCOL
            body['wire_action_schema_only'] = True
            body['instruction'] += ('首派任务也只选择各自需要的获准 refs；省略仅承接原题，不自动发送本步全部材料。'
                '任务目标、完成标准和证据选择仍由你决定。')
        if stage in team_work_assignment.ASSIGNMENT_STAGES and team_work_assignment.enabled(parts['materials']):
            body['assignment_scope_protocol'] = team_work_assignment.SCOPE_PROTOCOL
            body['assignment_action_protocol'] = team_work_assignment.ASSIGNMENT_ACTION_PROTOCOL
            body['task_material_protocol'] = team_work_assignment.TASK_MATERIAL_PROTOCOL
            body['assignment_context'] = team_work_assignment.context(db, version, body)
            if state['steps'] and state['steps'][-1]['status'] == 'rejected':
                body['instruction'] += team_work_assignment.material_repair_guidance(body, state['steps'][-1]['raw'])
            body['schema'] = _schema(business, parts['materials'], stall_context,
                assignment_scope_protocol=team_work_assignment.SCOPE_PROTOCOL, peer_request_protocol=peer.PEER_PROTOCOL,stage=stage,allow_review='assignment_context' in body,task_material_protocol=body.get('task_material_protocol'),assignment_action_protocol=body.get('assignment_action_protocol'),progress_protocol=team.TASK_PROGRESS_PROTOCOL)
            body['instruction'] += ('当前阶段可通过 assign_work 派任务；refs只选择该任务需要的已获准材料，省略时仅承接原题，不自动携带全量汇总。'
                '派工只需reason、tasks；continuation可省略或设为null表示等待本次所派任务，也可保存本人进度并选next_action=wait等待这些任务，wait_for省略或为null。'
                '有独立工作时选next_action=continue。不重复填写approach或decision_use。'
                '任务材料、证据依赖必须由你明确选择且不得越界。承办角色、任务目标、完成条件、依赖和方法交付要求由你决定。'
                '如果你决定下一步需要同题、当前权限内的独立角色工作，先把 assign_work 作为单独顶层动作提交，再等该工作交回后提交最终 business_decision。'
                '不要把派工意图写进 business_decision.next_step 或 reason；它们只是汇总内容，不会创建任务。'
                + ('可先用 review_work 提交本次阶段实审，items 按当前交件选择采纳、保留或未决，再通过 assign_work 派后续工作；review_work 不结束阶段。'
                   if stage == 'summary' else ''))
        if stage == 'summary':
            body['summary_binding_protocol'] = summary.SUMMARY_BINDING_PROTOCOL
            if business['evidence'].get('user_clarifications'):
                body['design_reference_scope'] = summary.design_reference_scope(business['evidence'])
            body['schema'] = _schema(business, parts['materials'], stall_context,
                assignment_scope_protocol=body.get('assignment_scope_protocol'),
                peer_request_protocol=peer.PEER_PROTOCOL, summary_binding_protocol=summary.SUMMARY_BINDING_PROTOCOL,
                design_reference_scope=body.get('design_reference_scope'),stage=stage,allow_review='assignment_context' in body,task_material_protocol=body.get('task_material_protocol'),assignment_action_protocol=body.get('assignment_action_protocol'),progress_protocol=team.TASK_PROGRESS_PROTOCOL)
            body['instruction'] += ('逐项实审时保留 task_id、outcome、reason 和 basis。role、work_id 及交付评估的 work_id 可省，'
                '平台按本步当前交件绑定。选择计划材料时仍明确 data_work_id、method_work_id，平台补各自唯一任务。'
                '交付范围、状态、准备度和是否推进计划由你判断。')
            body['instruction'] += ('需要本人直接集中向用户提问时，在business_decision.user_request明确填写kind、question、reason、refs、impact，材料或权限请求另写具体scope，并选ask_user。'
                'reason中的问句不会自动成为可回复请求；ask_role仅用于同事协助。不要重复已答问题；请求和用户答复本身不授予数据读取、计算、启动或结项权限。')
        if stage == 'lead' or body.get('assignment_scope_protocol') is not None:
            body['schema'] = _schema(business, parts['materials'], stall_context,
                assignment_scope_protocol=body.get('assignment_scope_protocol'), peer_request_protocol=peer.PEER_PROTOCOL,
                summary_binding_protocol=body.get('summary_binding_protocol'), design_reference_scope=body.get('design_reference_scope'),
                stage=stage, allow_review='assignment_context' in body,
                task_material_protocol=body.get('task_material_protocol'),
                assignment_action_protocol=body.get('assignment_action_protocol'),
                progress_protocol=team.TASK_PROGRESS_PROTOCOL)
            body['instruction'] += ('depends_on只表示等待同事的正式回复；本轮主单全部正式回复后统一审阅。'
                '需要负责人先作研究判断才能确定的工作放到下一轮。')
        from . import team_research_context
        confirmed = team_research_context.capture(db, state['project'], version)
        if confirmed is not None:
            body['confirmed_research_context'] = confirmed
            body['instruction'] += team_research_context.INSTRUCTION
        if body.get('task_material_protocol')==team_work_assignment.TASK_MATERIAL_PROTOCOL:
            body['schema']=team_work_assignment.task_definition_schema(body['schema'])
            body['instruction'] += ('任务只必需role、goal、completion_criteria。task_ref是可选可读业务别名，省略由平台绑定；depends_on无实际依赖时可省。'
                'refs是问题附件，不是数据库使用权限，省略仅承接原题；角色自行发现权限内来源并选数据。'
                '主method正常职责为设计并受控试跑或有据受阻，method_delivery缺省validated_method；明确仅要候选时可选candidate，协助仍按PeerAnswer回信。'
                'approach和decision_use只在改变研究办法本身属于裁决时按需说明，改派无需重抄下游任务附件。')
        body['context_binding'] = seal(dict(business_request_binding=business['binding'],**parts))
        body['platform_capabilities']=summary_work.platform_capabilities(db,parts['materials'])
        if stage == 'summary':
            body['owner_summary_wire_protocol'] = OWNER_SUMMARY_WIRE_PROTOCOL
        else:
            body['owner_assistance_wire_protocol'] = OWNER_ASSISTANCE_WIRE_PROTOCOL
        body['instruction']+=summary_work.platform_tool_guidance(body['platform_capabilities'])
        if parts['prior_progress']:
            body['allow_note_changes'] = True
            _enable_owner_note_changes(body['schema'])
            body['instruction'] += '本次更新 task_progress 时，summary、unresolved、evidence_refs 只填有变化的字段。省略项沿用所示本人笔记；本次 next_action 仍须明确选择，等待时填写 wait_for。'
        if stage=='summary' and business.get('user_request_protocol'):
            prior=state['steps'][-1]['packet'] if state['steps'] else None
            body['contract_update']=dict(protocol=summary.USER_REQUEST_PROTOCOL,
                previous_step_binding=prior['binding'] if prior else None,
                previous_schema_hash=seal(prior['schema']) if prior else None,
                schema_hash=seal(body['schema']))
        packet = dict(body,binding=seal(body))
        _append(db,version,owner_work_id,dict(op='claim',packet=packet,ticket=ticket(packet)))
        return packet


def require_step(db, version, packet, *, current=True):
    with _read_snapshot(db), summary.proof_scope(db):
        return _require_step(db,version,packet,current=current,scope_memo={},visiting=frozenset())


def require_current_step(db, version, packet):
    """Check the outstanding saved step and current business facts, without its input ancestry."""
    with _read_snapshot(db), summary.proof_scope(db):
        state = replay(db, version, packet['owner_work_id'])
        if (state is None or state['claim'] != packet or state['state'] != 'claimed'
                or packet['version'] != version or packet['project'] != state['project']
                or packet['stage_origin'] != state['stage_origin']
                or packet['activation'] != state['activation']
                or packet['binding'] != seal({key: value for key, value in packet.items() if key != 'binding'})
                or packet['business_request_binding'] != packet['current_business_request']['binding']):
            raise ValueError('owner step is not its exact current outstanding claim')
        current = team.status(db, version)
        business = packet['current_business_request']
        stage = state['stage_origin']['stage']
        if stage == 'lead':
            if (current['phase'] != 'preparing'
                    or current['prepare_binding'] != state['activation']['prepare_binding']):
                raise ValueError('lead owner is no longer the current preparation')
        elif stage == 'summary':
            latest = summary.facts(db, version)
            if not latest['eligible'] or latest['evidence'] != business['evidence']:
                raise ValueError('summary evidence is not current and eligible')
            active = [record for record in summary_work._owners(db, version)
                      if record['state'] not in ('completed', 'superseded')]
            if len(active) != 1 or active[0]['owner_work_id'] != state['owner_work_id']:
                raise ValueError('summary owner episode is no longer active')
        elif stage == 'task_review':
            for item in business['evidence']['items']:
                job = current['tasks'].get(item['task_id'])
                if (job is None or not team.applicable_submission(job)
                        or job['work_id'] != item['work_id']
                        or job['binding'] != item['request_binding']):
                    raise ValueError('task review submission was revised or invalidated')
        elif stage == 'peer_update_review':
            from . import team_peer_update_review
            team_peer_update_review._require_current(db, version, business)
        elif stage == 'supplement_review':
            from . import team_supplement_review
            team_supplement_review._require_current(db, state['project'], version, business)
        elif stage == 'stalled_review':
            from . import team_stalled_review
            family = team_stalled_review._family(db, version, business['source'])
            team_stalled_review._require_editable(db, version, business, family)
        elif stage == 'coordination':
            record = coordination.require_owner_origin(db, version, state['stage_origin'])
            if record['status'] != 'claimed' or record['owner_start'] is None:
                raise ValueError('coordination owner is no longer current')
            coordination._require_requester(current, record)
        else:
            raise ValueError('owner business stage is not implemented')
        return packet


def contract_upgrade_candidate(db,root,project,version,owner_work_id,ledger,*,local_reservation=None):
    """Read-only candidate; all authoritative facts are checked again by the writer."""
    with _read_snapshot(db), summary.proof_scope(db):
        return _contract_upgrade_candidate(db,root,project,version,owner_work_id,ledger,
            local_reservation=local_reservation)


def _contract_upgrade_candidate(db,root,project,version,owner_work_id,ledger,*,local_reservation):
    from . import chain_budget,project_closure,team_transport_state
    from app.api import research_team_worker as worker,research_role_transport as transport,research_team_round
    state=replay(db,version,owner_work_id)
    if not state or state['project']!=project or state['state']!='claimed':
        return None
    packet=state['claim'];business=packet['current_business_request']
    is_summary=state['stage_origin']['stage']=='summary'
    current_manifest=summary_work.platform_capabilities(db,packet['materials'])
    tool_capability=summary_work.platform_contract_capability(packet,current_manifest)
    if (wire_capability(packet) is None and tool_capability is None
            and (not is_summary or business.get('user_request_protocol')==summary.USER_REQUEST_PROTOCOL)):return None
    jobs=worker._rows(root,'project_id=? AND review_version=?',(project,version))
    if len(jobs)!=1:raise ValueError('contract upgrade requires its original unique job')
    chain=worker._binding(root,jobs[0])
    if local_reservation is None:
        if team_transport_state.classify(ledger,project,state['ticket'],channel='owner_work',chain=chain['chain_id'])['state']!='unreserved':
            return None
    else:
        from . import owner_contract_reconciliation
        owner_contract_reconciliation.require_record(ledger,project,packet,local_reservation)
    if is_summary:
        facts=summary.facts(db,version)
        capability=(summary_wire_capability(packet) if local_reservation is not None else
                    summary_work.contract_capability(business,facts['evidence']) or wire_capability(packet) or tool_capability)
        if not facts['eligible']:return None
    else:
        if local_reservation is not None:raise ValueError('local reservation settlement currently requires a summary claim')
        capability=wire_capability(packet) or tool_capability
    if not capability:return None
    project_closure.require_open(ledger,project)
    chain_budget.require_binding(ledger,project,chain['chain_id'],1)
    if research_team_round.context(root,project)[2]!=version:
        raise ValueError('contract upgrade belongs to a changed research scope')
    scope_memo={}
    _require_step(db,version,packet,current=True,scope_memo=scope_memo,visiting=frozenset())
    projected=transport._owner_work_projection(db,root,project,version,chain['chain_id'],packet,state['ticket'],for_send=False,
        owner_memo=transport._owner_history_memo(db,root,None),scope_memo=scope_memo)
    wire_hash=seal(transport._Provider._messages(projected))
    if local_reservation is not None:
        if wire_hash!=local_reservation['wire_hash']:raise ValueError('local reservation differs from the exact frozen owner wire')
    elif not transport._role_ticket_unreserved(ledger,project,'owner_work',state['ticket'],wire_hash):return None
    if local_reservation is None and ledger.execute("SELECT 1 FROM model_grants WHERE json_extract(document,'$.project_id')=? "
            "AND json_extract(document,'$.purpose')='precompute_team:owner_work' "
            "AND json_extract(document,'$.packet_hash')=? LIMIT 1",(project,wire_hash)).fetchone():
        return None
    return dict(step_binding=packet['binding'],ticket=state['ticket'],capability=capability,
        input_scope_fingerprint=seal(_require_input_scope(db,version,packet,memo=scope_memo,visiting=frozenset())),
        **(dict(local_reservation=deepcopy(local_reservation)) if local_reservation is not None else {}))


def refresh_unreserved_contract(root,project,version,owner_work_id):
    """Replace only an unreserved frozen contract, with journal→metadata lock order."""
    from contextlib import closing
    import sqlite3
    from app.api import research_team_round
    from . import project_closure
    _,_,current,path=research_team_round.context(root,project)
    if current!=version or not path.is_file():raise ValueError('contract upgrade review is no longer current')
    with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db:
        try:
            db.execute('BEGIN IMMEDIATE')
            with project_closure._transaction(root) as ledger:
                ledger.row_factory=sqlite3.Row
                candidate=contract_upgrade_candidate(db,root,project,version,owner_work_id,ledger)
                if candidate is None:
                    db.rollback();return False
                _append(db,version,owner_work_id,dict(op='contract_superseded',**candidate))
                # The old claim is committed while the transport reservation writer
                # is still excluded. Original paid/reserved claims never reach here.
                db.commit()
            return True
        finally:
            if db.in_transaction:db.rollback()


def _require_step(db, version, packet, *, current, scope_memo, visiting):
    if not db.in_transaction:
        raise ValueError('owner step proof requires an existing database snapshot')
    identity = (version, packet['owner_work_id'], packet['binding'])
    if identity in visiting:
        raise ValueError('cyclic owner input ancestry')
    scope = summary._summary_proof_call.get()
    proofs = None
    if not current and scope is not None and scope['db'] is db:
        if scope['changes'] != db.total_changes:
            scope['memo'].clear()
            scope['changes'] = db.total_changes
        proofs = scope['memo']
    key = ('owner_step_complete', *identity)
    if proofs is not None and key in proofs:
        if proofs[key] != packet:
            raise ValueError('cached owner step differs from its exact saved packet')
        return deepcopy(proofs[key])
    changes = db.total_changes
    state = replay(db,version,packet['owner_work_id'])
    step = next((step for step in state['steps'] if step['packet']==packet),None) if state else None
    if step is None or packet['binding'] != seal({key:value for key,value in packet.items() if key!='binding'}):
        raise ValueError('owner packet differs from its exact saved step')
    protocol = team_work_assignment.scope_protocol(packet)
    if 'assignment_context' in packet:
        team_work_assignment.require_context(db, version, packet)
    # The exact journal step above, not today's builder, owns this issued schema.
    if (packet['activation'] != state['activation']
            or packet['business_request_binding'] != packet['current_business_request']['binding']):
        raise ValueError('owner packet changed its actual stage, schema or business input')
    if state['stage_origin']['stage'] == 'task_review':
        team_task_review.require_origin(db,version,state['stage_origin'],state['activation'])
    elif state['stage_origin']['stage'] in ('peer_update_review','stalled_review','supplement_review'):
        adapter = (_peer_work() if state['stage_origin']['stage']=='peer_update_review' else
                   _supplement_work() if state['stage_origin']['stage']=='supplement_review' else _stalled_work())
        adapter._require_origin(db,version,state['stage_origin'],state['activation'],
            scope_memo=scope_memo,visiting=visiting)
    else:
        require_activation(db,version,state['stage_origin'],state['activation'])
    _require_input_scope(db,version,packet,memo=scope_memo,visiting=visiting)
    if current:
        if state['claim'] != packet or state['state'] not in ('claimed','applying'):
            raise ValueError('owner step is no longer outstanding or applying')
        _require_business_request(db,version,packet['stage_origin'],packet['current_business_request'],current=True,
            scope_memo=scope_memo,visiting=visiting)
    complete = (step.get('result_binding') is not None and (step['status'] in ('rejected','no_progress')
        or step['status']=='accepted' and step['receipt'] is not None and step['receipt']['application'] is not None))
    if proofs is not None and complete:
        if not db.in_transaction or db.total_changes != changes:
            proofs.clear()
            raise ValueError('owner step proof snapshot changed during verification')
        proofs[key] = deepcopy(packet)
        return deepcopy(packet)
    return packet


def require_result(db, version, owner_work_id, step_binding):
    state = replay(db,version,owner_work_id)
    step = next((step for step in state['steps'] if step['packet']['binding']==step_binding),None) if state else None
    if step is None or step['status']!='accepted':
        raise ValueError('owner action requires its exact accepted actual result')
    return step['receipt']


def require_known_result(db, version, owner_work_id, step_binding):
    state = replay(db,version,owner_work_id)
    step = next((step for step in state['steps'] if step['packet']['binding']==step_binding),None) if state else None
    if step is None or step['status'] not in ('accepted','rejected','no_progress') or step['result_binding'] is None:
        raise ValueError('owner step has no exact known result')
    rows = [row for row in history(db,version,owner_work_id) if row['binding']==step['result_binding']
            and row['event']['op'] in ('result', 'revalidated_result') and row['event']['step_binding']==step_binding]
    if len(rows)!=1:
        raise ValueError('owner known result differs from its actual journal event')
    event = rows[0]['event']
    rejection._producer(event['producer'],'owner_work',step['ticket'])
    if event['raw']!=step['raw'] or event['status']!=step['status']:
        raise ValueError('owner known result changed its saved raw or status')
    return dict(packet=step['packet'],status=step['status'],raw=step['raw'],producer=event['producer'],
                result_binding=step['result_binding'],safe_errors=step['safe_errors'],
                **(dict(format_diagnostic=deepcopy(event['format_diagnostic']))
                   if event.get('receipt_kind')=='provider_format' else {}))


def require_accepted_action(db, version, owner_work_id, step_binding):
    state = replay(db,version,owner_work_id)
    receipt = require_result(db,version,owner_work_id,step_binding)
    step = next(step for step in state['steps'] if step['packet']['binding']==step_binding)
    if receipt['output_kind']!='ask_role':
        raise ValueError('owner helper requires an actual accepted AskRole')
    return dict(packet=step['packet'],raw=step['raw'],producer=receipt['producer'],application=receipt['application'])


def _delivery_assessment_rejection(step):
    """Only the former observation requirement may be corrected by engineering."""
    packet = step['packet']
    raw = (step['raw'] or {}).get('business_decision')
    issues = (step.get('safe_errors') or {}).get('issues')
    if (packet['stage_origin']['stage'] != 'summary' or step['status'] not in ('rejected','no_progress')
            or not isinstance(raw, dict) or not issues):
        return False
    items = {item['task_id']:item for item in packet['current_business_request']['evidence']['items']}
    for issue in issues:
        path = issue.get('path', [])
        if (issue.get('rule') != 'delivery_requires_supporting_work' or len(path) != 5
                or path[:2] != ['business_decision','items'] or type(path[2]) is not int
                or path[3:] != ['delivery','status'] or not 0 <= path[2] < len(raw.get('items', []))):
            return False
        choice = raw['items'][path[2]]
        item = items.get(choice.get('task_id'), {})
        delivery = choice.get('delivery') or {}
        if (item.get('role') != 'data' or item.get('state') != 'returned'
                or (item.get('reply') or {}).get('observed') is not None
                or choice.get('outcome') != 'adopt' or delivery.get('status') != 'satisfied'
                or choice.get('work_id', item.get('work_id')) != item.get('work_id')
                or delivery.get('work_id', item.get('work_id')) != item.get('work_id')):
            return False
    return True


def revalidatable_delivery(db, version, state):
    if not state or state['state'] not in ('rejected','no_progress','claimed') or not state['steps']:
        return None
    step = state['steps'][-1]
    if state['state'] == 'claimed':
        if len(state['steps']) < 2:
            return None
        step = state['steps'][-2]
        successor = state['steps'][-1]['packet']
        if (successor['parent_step_binding'] != step['result_binding']
                or successor['business_request_binding'] != step['packet']['business_request_binding']):
            return None
    if not _delivery_assessment_rejection(step):
        return None
    business = step['packet']['current_business_request']
    try:
        issued = summary.require_issued(db, version, business['issued_binding'], current=True)
        if not issued['event']['eligible']:
            return None
        _require_business_request(db, version, step['packet']['stage_origin'], business, current=True)
        kind, raw = _parse(step['packet'], step['raw'])
        if kind != 'business_decision':
            return None
        summary.normalize(issued['event']['evidence'], raw)
    except (ValueError, KeyError, TypeError):
        return None
    return step


def revalidate_delivery(db, version, owner_work_id, *, step_binding, verified_raw, unused_claim_binding=None):
    """Append an engineering correction; caller proves payment and unused transport."""
    with team._write(db):
        state = replay(db, version, owner_work_id)
        step = revalidatable_delivery(db, version, state)
        expected_unused = state['claim']['binding'] if state and state['state'] == 'claimed' else None
        if (step is None or step['packet']['binding'] != step_binding or step['raw'] != verified_raw
                or unused_claim_binding != expected_unused):
            raise ValueError('owner revalidation requires its current exact verified delivery')
        original = require_known_result(db, version, owner_work_id, step_binding)
        if expected_unused is not None:
            _append(db, version, owner_work_id, dict(op='revalidation_claim_retired',
                step_binding=expected_unused, ticket=state['ticket'], previous_step_binding=step_binding,
                previous_result_binding=original['result_binding'], engineering_rule='stage_delivery_assessment_v1'))
        _append(db, version, owner_work_id, dict(op='revalidated_result', step_binding=step_binding,
            previous_result_binding=original['result_binding'], raw=verified_raw,
            producer=original['producer'], status='accepted', engineering_rule='stage_delivery_assessment_v1'))
        receipt = require_result(db, version, owner_work_id, step_binding)
        saved = summary.receive_continuation(db, version, receipt)
        record_application(db, version, owner_work_id, step_binding=step_binding,
                           application=dict(kind='business_decision', binding=saved))
        return saved


def _clarification_design_rejection(step):
    business = step['packet']['current_business_request']
    return (step['packet']['stage_origin']['stage'] == 'summary' and bool(business['evidence'].get('user_clarifications'))
            and step['safe_errors'] == dict(issues=[dict(path=['business_decision','design_revision'], rule='schema_validation')])
            and isinstance((step['raw'] or {}).get('business_decision', {}).get('design_revision'), dict))


def revalidatable_clarification(db, version, state):
    if state['state'] not in ('rejected', 'no_progress') or not state['steps']:
        return None
    step = state['steps'][-1]
    if not _clarification_design_rejection(step):
        return None
    business = step['packet']['current_business_request']
    try:
        issued = summary.require_issued(db, version, business['issued_binding'], current=True)
        if not issued['event']['eligible']:
            return None
        kind, raw = _parse(step['packet'], step['raw'])
        if kind != 'business_decision':
            return None
        summary.normalize(issued['event']['evidence'], raw)
    except (ValueError, KeyError, TypeError):
        return None
    return step


def revalidate_clarification(db, version, owner_work_id, *, step_binding, verified_raw):
    """Apply the existing paid reply under the corrected read-only design contract."""
    with team._write(db):
        state = replay(db, version, owner_work_id)
        step = revalidatable_clarification(db, version, state)
        if step is None or step['packet']['binding'] != step_binding or step['raw'] != verified_raw:
            raise ValueError('owner revalidation requires its current exact verified revision')
        original = require_known_result(db, version, owner_work_id, step_binding)
        _append(db, version, owner_work_id, dict(op='revalidated_result', step_binding=step_binding,
            previous_result_binding=original['result_binding'], raw=verified_raw,
            producer=original['producer'], status='accepted'))
        receipt = require_result(db, version, owner_work_id, step_binding)
        saved = summary.receive_continuation(db, version, receipt)
        record_application(db, version, owner_work_id, step_binding=step_binding,
                           application=dict(kind='business_decision', binding=saved))
        return saved


def record_application(db, version, owner_work_id, *, step_binding, application):
    with team._write(db):
        receipt = require_result(db,version,owner_work_id,step_binding)
        if not isinstance(application,dict) or set(application)!={'kind','binding'} or application['kind']!=receipt['output_kind']:
            raise ValueError('owner application requires its exact actual output')
        if receipt['application'] is not None:
            if receipt['application']!=application:
                raise ValueError('conflicting owner application')
            return receipt
        state = replay(db,version,owner_work_id)
        packet = next(step['packet'] for step in state['steps'] if step['packet']['binding']==step_binding)
        if receipt['output_kind']=='task_progress':
            if application['binding']!=receipt['result_binding']:
                raise ValueError('owner progress application differs from its actual recorded result')
        elif receipt['output_kind']=='review_work':
            team_work_review.require_application(db,version,receipt,application['binding'])
        elif receipt['output_kind']=='assign_work':
            team_work_assignment.require_application(db,version,receipt,application['binding'])
        elif receipt['output_kind']=='ask_role':
            origin = dict(kind='owner_stage',owner_work_id=owner_work_id,step_binding=step_binding,stage_origin=packet['stage_origin'])
            request_id = seal([version,origin,receipt['value']])
            actual = peer.view(db,version,request_id)
            if (actual is None or actual['request_binding']!=application['binding'] or actual['parent_origin']!=origin
                    or actual['request']!=receipt['value'] or actual['materials']!=packet['materials']
                    or actual['material_versions']!=packet['source_versions']):
                raise ValueError('owner AskRole application has no exact scoped helper registration')
            peer.require_assignee(db,version,request_id,actual['task_id'],current=False)
        elif receipt['output_kind']=='stall_disposition':
            _stall().require_application_target(db,version,receipt,application['binding'])
        elif packet['stage_origin']['stage']=='lead':
            rows=[row for row in team._history(db,version) if row['binding']==application['binding']]
            scope=require_input_scope(db,version,packet)
            expected=dict(prepare_binding=packet['activation']['prepare_binding'],owner_work_id=owner_work_id,
                owner_step_binding=step_binding,owner_result_binding=receipt['result_binding'],producer=receipt['producer'],
                input_scope_fingerprint=seal(scope))
            if (len(rows)!=1 or rows[0]['event']['op']!='primary_publication'
                    or any(rows[0]['event'][key]!=value for key,value in expected.items())):
                raise ValueError('lead business application has no exact actual primary publication')
        elif packet['stage_origin']['stage']=='summary':
            saved=summary._saved(db,version,receipt=application['binding'])
            scope=require_input_scope(db,version,packet)
            expected=dict(owner_work_id=owner_work_id,owner_step_binding=step_binding,
                owner_result_binding=receipt['result_binding'],producer=receipt['producer'],
                issued_binding=packet['current_business_request']['issued_binding'],
                previous_summary_receipt=packet['current_business_request']['previous_summary_receipt'],
                input_scope_fingerprint=seal(scope),input_scope=scope)
            if saved is None or any(saved['event'][key]!=value for key,value in expected.items()):
                raise ValueError('summary business application has no exact actual saved summary')
        elif packet['stage_origin']['stage']=='task_review':
            team_task_review.require_decision_application(db,version,receipt,application['binding'])
        elif packet['stage_origin']['stage']=='peer_update_review':
            _peer_work().require_application_target(db,version,receipt,application['binding'])
        elif packet['stage_origin']['stage']=='supplement_review':
            _supplement_work().require_application_target(db,version,receipt,application['binding'])
        elif packet['stage_origin']['stage']=='stalled_review':
            _stalled_work().require_application_target(db,version,receipt,application['binding'])
        else:
            rows = [row for row in team._history(db,version) if row['binding']==application['binding']]
            if (len(rows)!=1 or rows[0]['event']['op'] not in ('coordination_continuation_decision','coordination_owner_decision')
                    or any(rows[0]['event'][key]!=value for key,value in dict(owner_work_id=owner_work_id,
                        owner_step_binding=step_binding,continuation_binding=receipt['result_binding'],
                        decision=receipt['value'],producer=receipt['producer']).items())):
                raise ValueError('owner business application has no exact actual stage continuation')
        applied = dict(op='application',step_binding=step_binding,application=application)
        kind = receipt['output_kind']
        progress = (receipt['value'] if kind=='task_progress' else
                    receipt['value'].get('continuation') if kind in ('ask_role','assign_work') else None)
        if progress is not None:
            prior = current_note(db,version,owner_work_id,project=packet['project'])
            applied['author_note'] = dict(previous_progress=prior['binding'] if prior else None,
                evidence_versions={ref:packet['source_versions'][ref] for ref in progress['evidence_refs']},
                progress=progress)
        applied_binding = _append(db,version,owner_work_id,applied)
        if progress is not None:
            db.execute("""INSERT INTO workspace_note_heads(subject,task,role,binding) VALUES (?,?,'lead',?)
                          ON CONFLICT(subject,task,role) DO UPDATE SET binding=excluded.binding""",
                       (seal(_subject(version,owner_work_id)),owner_work_id,applied_binding))
        if receipt['output_kind']=='stall_disposition':
            _stall().require_disposition(db,version,owner_work_id,step_binding)
        if receipt['output_kind']=='business_decision' and packet['stage_origin']['stage']=='lead':
            team.require_primary_publication(db,version)
        if receipt['output_kind']=='business_decision' and packet['stage_origin']['stage']=='summary':
            summary.require_owner_summary(db,version,application['binding'])
        if receipt['output_kind']=='business_decision' and packet['stage_origin']['stage']=='peer_update_review':
            _peer_work().require_owner_review(db,version,packet['activation']['source_binding'],application['binding'])
        if receipt['output_kind']=='business_decision' and packet['stage_origin']['stage']=='supplement_review':
            _supplement_work().require_owner_review(db,version,packet['activation']['source_binding'],application['binding'])
        if receipt['output_kind']=='business_decision' and packet['stage_origin']['stage']=='stalled_review':
            _stalled_work().require_owner_review(db,version,packet['activation']['source_binding'],application['binding'])
        return require_result(db,version,owner_work_id,step_binding)


def _require_context_replacement(db, version, state, event):
    from . import team_user_delivery_intent as intent
    if (set(event) != {'op','step_binding','source_binding'}
            or state['stage_origin']['stage'] != 'summary'
            or state['claim']['binding'] != event['step_binding']):
        raise ValueError('context replacement requires its exact claimed summary step')
    rows = [row for row in team._history(db, version) if row['binding'] == event['source_binding']]
    if len(rows) != 1 or rows[0]['event']['op'] != 'user_delivery_intent':
        raise ValueError('context replacement requires its actual user message')
    # Replay checks the sealed message identity. Full summary/authority proof
    # belongs to intake and source consumption, outside owner-state replay.
    source = intent._validate(rows[0]['event'])
    business = state['claim']['current_business_request']
    seen = {item['binding'] for item in business['evidence'].get('user_delivery_intents', [])}
    if (rows[0]['event']['project'] != state['project']
            or source['review_version'] != version
            or source['original_question'] != state['claim']['question']
            or source['previous_summary_receipt'] != business.get('previous_summary_receipt')
            or event['source_binding'] in seen):
        raise ValueError('context replacement must add a new message to the same reviewed stage')


def replace_unreserved_summary_context(db, ledger, version, project, source_binding):
    """Retire only unsent claims; reserved original tickets remain pending."""
    replaced = []
    for state in records(db, version):
        if (state['project'] != project or state['stage_origin']['stage'] != 'summary'
                or state['state'] != 'claimed'):
            continue
        ticket = state['ticket']
        if (ledger.execute('SELECT 1 FROM model_receipts WHERE request_key=?', (ticket,)).fetchone()
                or ledger.execute('SELECT 1 FROM chain_model_links WHERE request_key=?', (ticket,)).fetchone()):
            continue
        event = dict(op='context_superseded', step_binding=state['claim']['binding'], source_binding=source_binding)
        _require_context_replacement(db, version, state, event)
        _append(db, version, state['owner_work_id'], event)
        replaced.append(state['owner_work_id'])
    return replaced


def record_peer_message(db, version, owner_work_id, request_id, message_id):
    with team._write(db):
        state = replay(db,version,owner_work_id)
        if state is None:
            raise ValueError('owner helper message has no actual owner workspace')
        peer.require_owner_message(db,version,owner_work_id,request_id,message_id)
        pointer = dict(request_id=request_id,message_id=message_id)
        if pointer not in state['peer_messages']:
            _append(db,version,owner_work_id,dict(op='peer_message',**pointer))
        return replay(db,version,owner_work_id)


def _interrupted_receipt(db, version, state, step_binding, raw, producer, disposition, source):
    from . import team_research_rounds

    fields = {'round_id', 'interruption_binding', 'ticket', 'chain_id', 'grant_id',
              'wire_hash', 'result_hash', 'raw_hash'}
    if (not isinstance(disposition, dict) or set(disposition) != fields
            or state['claim']['binding'] != step_binding or disposition['ticket'] != state['ticket']
            or any(not isinstance(disposition[key], str) or not disposition[key] for key in fields - {'round_id'})
            or any(not team._digest(disposition[key]) for key in fields - {'round_id', 'chain_id', 'grant_id'})
            or disposition['raw_hash'] != seal(raw)):
        raise ValueError('interrupted owner receipt differs from its original step')
    rejection._producer(producer, 'owner_work', state['ticket'])
    if producer['wire_hash'] != disposition['wire_hash']:
        raise ValueError('interrupted owner receipt differs from its original wire')
    if disposition['round_id'] is None:
        from .team_round_interruptions import validate_owner_source
        if not isinstance(source, dict) or seal(source) != disposition['interruption_binding']:
            raise ValueError('actual owner context interruption required')
        validate_owner_source(state['claim'], source)
        if source['reason'] == 'user_stop' and source['source_binding'] != disposition['chain_id']:
            raise ValueError('owner interruption belongs to another chain')
        return
    if not team._digest(disposition['round_id']) or source is not None:
        raise ValueError('round interruption requires its exact journal identity')
    current = team_research_rounds.rounds(db, version, state['project']).get(disposition['round_id'])
    if (current is None or current['interruption'] is None
            or current['interruption']['binding'] != disposition['interruption_binding']):
        raise ValueError('actual research round interruption required')


def archive_interrupted_receipt(db, version, owner_work_id, step_binding, *, raw, producer, disposition,
                                source, metadata):
    """Retain the verified paid original after user interruption; never apply it."""
    with team._write(db):
        state = replay(db, version, owner_work_id)
        if state is None or state['state'] not in ('claimed', 'interrupted'):
            raise ValueError('interrupted receipt requires an outstanding original owner step')
        _interrupted_receipt(db, version, state, step_binding, raw, producer, disposition, source)
        if state['state'] == 'interrupted':
            saved = next(row['event'] for row in history(db, version, owner_work_id)
                         if row['binding'] == state['steps'][-1]['result_binding'])
            if (saved['raw'] != raw or saved['producer'] != producer or saved['disposition'] != disposition
                    or saved.get('context_interruption') != source):
                raise ValueError('conflicting interrupted owner receipt')
            return state
        require_step(db, version, state['claim'], current=False)
        if source is not None:
            from .team_round_interruptions import intent_interruption
            if intent_interruption(metadata, state['project'], state['claim']['materials'].get('intent_confirmation')) != source:
                raise ValueError('owner context interruption differs from actual metadata')
        event = dict(op='interrupted', step_binding=step_binding, raw=deepcopy(raw),
                     producer=deepcopy(producer), disposition=deepcopy(disposition))
        if source is not None:
            event['context_interruption'] = deepcopy(source)
        _append(db, version, owner_work_id, event)
        return replay(db, version, owner_work_id)


def _superseded_disposition(state, step_binding, disposition):
    fields = {'ticket','chain_id','grant_id','wire_hash','result_hash','case_id','requester_state','superseded_reason','superseding_binding'}
    if (state['stage_origin']['stage'] != 'coordination' or state['claim']['binding'] != step_binding
            or not isinstance(disposition, dict) or set(disposition) != fields
            or disposition['ticket'] != state['ticket'] or disposition['case_id'] != state['stage_origin']['case_id']
            or any(not isinstance(disposition[key], str) or not disposition[key].strip() for key in fields)
            or any(not team._digest(disposition[key]) for key in ('ticket','wire_hash','result_hash','superseding_binding'))
            or disposition['superseded_reason'] != 'requester_no_longer_waiting_for_case'):
        raise ValueError('superseded owner receipt requires its exact original coordination identity')


def archive_superseded_receipt(db, version, owner_work_id, step_binding, *, disposition):
    """Record paid-original intake after an applied replacement; no business adoption."""
    with team._write(db):
        state = replay(db, version, owner_work_id)
        if state is None:
            raise ValueError('superseded owner receipt has no original work')
        _superseded_disposition(state, step_binding, disposition)
        if state['state'] == 'superseded':
            if state['superseded'] != disposition:
                raise ValueError('conflicting superseded receipt disposition')
            return state
        if state['state'] != 'claimed':
            raise ValueError('only the outstanding original owner receipt may be archived')
        require_step(db, version, state['claim'], current=False)
        case = coordination.replay(db, version, state['stage_origin']['case_id'])
        requester = team.status(db, version)['tasks'][case['request']['task_id']]
        if (not case['superseded'] or disposition['superseded_reason'] != case['superseded_reason']
                or disposition['requester_state'] != requester['state']):
            raise ValueError('coordination is not superseded by its actual current requester state')
        sources = [row for row in team._history(db, version) if row['binding'] == disposition['superseding_binding']]
        if len(sources) != 1 or sources[0]['event']['op'] not in (
                'coordination_decision','coordination_repair_decision','coordination_continuation_decision','coordination_owner_decision'):
            raise ValueError('superseded owner receipt requires an actual replacement decision')
        decision = sources[0]['event']['decision']
        affected = ({item['task_id'] for item in decision['dependencies']}
                    | set(decision['task_order']) | set(decision['stopped_task_ids']) | {sources[0]['event']['task_id']})
        if case['request']['task_id'] not in affected:
            raise ValueError('replacement decision does not concern the original requester')
        _append(db, version, owner_work_id, dict(op='superseded', step_binding=step_binding, disposition=deepcopy(disposition)))
        return replay(db, version, owner_work_id)


def _format_diagnostic(packet, diagnostic, producer):
    if not isinstance(diagnostic, dict) or set(diagnostic)!={'provider_format_rejection'}:
        raise ValueError('owner format rejection requires its verified original diagnostic')
    value = diagnostic['provider_format_rejection']
    if (not isinstance(value,dict) or set(value)!={'protocol','slot','ticket','content_hash','wire_hash'}
            or value['protocol']!='paid_role_format_rejection_v1' or value['slot']!='owner_work'
            or value['ticket']!=ticket(packet) or value['ticket']!=producer['ticket']
            or value['wire_hash']!=producer['wire_hash']
            or any(not isinstance(value[key],str) or len(value[key])!=64
                   or set(value[key])-set('0123456789abcdef') for key in ('content_hash','wire_hash'))):
        raise ValueError('owner format rejection differs from its exact step and producer')
    return deepcopy(diagnostic)


def record_format_rejection(db, version, owner_work_id, step_binding, *, diagnostic, producer):
    """Record an exact paid formatting failure without inventing a role response."""
    from .team_execution_errors import PlatformExecutionBlocked
    try:
        with team._write(db), summary.proof_scope(db):
            try:
                state = replay(db,version,owner_work_id)
                step = next((item for item in state['steps'] if item['packet']['binding']==step_binding),None) if state else None
                if step is None:
                    raise ValueError('owner format rejection has no exact saved step')
                rejection._producer(producer,'owner_work',step['ticket'])
                checked = _format_diagnostic(step['packet'],diagnostic,producer)
                if step['status']!='claimed':
                    prior = next(row['event'] for row in history(db,version,owner_work_id)
                                 if row['binding']==step['result_binding'])
                    if (prior.get('receipt_kind')!='provider_format' or prior.get('format_diagnostic')!=checked
                            or prior['producer']!=producer):
                        raise ValueError('conflicting owner format rejection on original ticket')
                    return state
                require_step(db,version,step['packet'],current=True)
            except Exception as error:
                raise PlatformExecutionBlocked('owner_step_binding_invalid') from error
            errors = dict(issues=[dict(path=[],rule='provider_format_rejection')])
            signature = _objective_signature(step['packet'],None,errors)
            repeated = any(prior.get('format_diagnostic') is not None
                and _objective_signature(prior['packet'],None,prior['safe_errors'])==signature
                for prior in state['steps'][:-1] if prior['status'] in ('rejected','no_progress'))
            _append(db,version,owner_work_id,dict(op='result',step_binding=step_binding,raw=None,producer=producer,
                receipt_kind='provider_format',format_diagnostic=checked,
                status='no_progress' if repeated else 'rejected',safe_errors=errors))
            return replay(db,version,owner_work_id)
    except PlatformExecutionBlocked:
        raise
    except Exception as error:
        raise PlatformExecutionBlocked('owner_application_failed') from error


def _validate_choice(db, version, packet, kind, value, state):
    """Validate role choices before writes; source identity was already proved."""
    stage = packet['stage_origin']['stage']
    if kind == 'assign_work':
        scope = require_input_scope(db, version, packet)
        rows = team._history(db, version)
        _, signature = team_work_assignment.plan(version, packet, value, scope, team._state(rows))
        if any(row['event']['op'] in (team_work_assignment.ASSIGNMENT_EVENT, team_work_assignment.HISTORICAL_EVENT)
               and row['event']['signature']==signature for row in rows):
            raise ValueError('owner assignment repeats an unchanged task contract and input')
    elif kind == 'business_decision':
        business = packet['current_business_request']
        if stage == 'lead':
            from app.api.research_metadata_jobs import compile_jobs
            compile_jobs(business['question'], value, review_version=version, allowed_refs=packet['materials'])
        elif stage == 'summary':
            from .team_context_reassessment import require_new_question
            require_new_question(db, version, business['evidence'], value)
            summary.normalize(business['evidence'], value)
        elif stage == 'coordination':
            current = team.status(db, version)
            source = coordination.require_owner_origin(db, version, packet['stage_origin'])
            coordination.apply_decision(deepcopy(current['tasks']), list(current['task_order']), source['request'], value)
        elif stage == 'task_review':
            current = team.status(db, version)
            source = team_task_review.require_origin(db, version, packet['stage_origin'])['event']['packet']
            team_task_review.replay_decision(deepcopy(current['tasks']), list(current['task_order']),
                dict(source=source, decision=value), None)
        elif stage == 'peer_update_review':
            _peer_work().require_decision(db, version, packet['stage_origin'], packet, value)
        elif stage == 'supplement_review':
            _supplement_work().require_decision(db, version, packet['stage_origin'], packet, value)
        elif stage == 'stalled_review':
            _stalled_work().require_decision(db, version, packet['stage_origin'], packet, value)
    progress = value if kind=='task_progress' else value['continuation'] if kind in ('ask_role','assign_work') else None
    waiting = progress['wait_for'] if progress else None
    if waiting is not None and waiting['kind']=='peer':
        request = peer.view(db,version,waiting['request_id'])
        if (request is None or request['parent_origin']['kind']!='owner_stage'
                or request['parent_origin']['owner_work_id']!=packet['owner_work_id']):
            raise ValueError('owner progress can wait only on its own actual helper request')
        origin = request['parent_origin']
        action = require_accepted_action(db,version,packet['owner_work_id'],origin['step_binding'])
        if action['application']!=dict(kind='ask_role',binding=request['request_binding']):
            raise ValueError('owner helper wait has no exact actual request application')


def receive(db, version, owner_work_id, *, step_binding, raw, producer):
    from .team_execution_errors import PlatformExecutionBlocked
    try:
        return _receive(db, version, owner_work_id, step_binding=step_binding, raw=raw, producer=producer)
    except PlatformExecutionBlocked:
        raise
    except Exception as error:
        raise PlatformExecutionBlocked('owner_application_failed') from error


def _receive(db, version, owner_work_id, *, step_binding, raw, producer):
    from .team_execution_errors import PlatformExecutionBlocked
    with team._write(db), summary.proof_scope(db):
        try:
            state = replay(db,version,owner_work_id)
            step = next((item for item in state['steps'] if item['packet']['binding']==step_binding),None) if state else None
            if step is None:
                raise ValueError('owner response has no exact saved step')
            rejection._producer(producer,'owner_work',step['ticket'])
            if step['status']!='claimed':
                previous = next(row['event'] for row in history(db,version,owner_work_id)
                                if row['event']['op']=='result' and row['event']['step_binding']==step_binding)
                if step['raw']!=raw or previous['producer']!=producer:
                    raise ValueError('conflicting owner response on original ticket')
                return state
            packet = step['packet']
            if (isinstance(raw,dict) and set(raw)=={'assign_work'}
                    and (packet.get('assignment_action_protocol')!=team_work_assignment.ASSIGNMENT_ACTION_PROTOCOL
                         or packet.get('progress_protocol')!=team.TASK_PROGRESS_PROTOCOL)):
                raise ValueError('historical assignment claim is read-only; no new execution')
            if (isinstance(raw,dict) and (set(raw)=={'task_progress'} or any(isinstance(raw.get(key),dict) and raw[key].get('continuation') is not None for key in ('ask_role','assign_work')))
                    and packet.get('progress_protocol')!=team.TASK_PROGRESS_PROTOCOL):
                raise ValueError('historical progress claim is read-only')
            require_current_step(db,version,packet)
        except Exception as error:
            raise PlatformExecutionBlocked('owner_step_binding_invalid') from error
        try:
            from app.api.research_metadata_jobs import reject_review_dependencies
            if isinstance(raw, dict):
                if 'business_decision' in raw:
                    reject_review_dependencies(raw['business_decision'], 'assignments')
                if 'assign_work' in raw:
                    reject_review_dependencies(raw['assign_work'], 'tasks')
            kind,value = _parse(packet,raw)
            _validate_choice(db, version, packet, kind, value, state)
        except (ValueError,KeyError,TypeError) as error:
            errors = _safe_errors(packet,raw,error)
            repeated = any(prior['status'] in ('rejected','no_progress') and
                _objective_signature(prior['packet'],prior['raw'],prior['safe_errors'])==_objective_signature(packet,raw,errors)
                for prior in state['steps'][:-1])
            _append(db,version,owner_work_id,dict(op='result',step_binding=step_binding,raw=raw,producer=producer,
                status='no_progress' if repeated else 'rejected',safe_errors=errors))
            return replay(db,version,owner_work_id)
        try:
            with team._write(db):
                if any(prior['status']=='accepted' and prior['raw']==raw
                       and prior['packet']['materials']==packet['materials'] and prior['packet']['source_versions']==packet['source_versions']
                       and {key:value for key,value in prior['packet']['current_business_request'].items() if key not in ('binding','dispatch_binding')}
                           == {key:value for key,value in packet['current_business_request'].items() if key not in ('binding','dispatch_binding')}
                       and prior['packet']['peer_messages']==packet['peer_messages'] for prior in state['steps'][:-1]):
                    _append(db,version,owner_work_id,dict(op='result',step_binding=step_binding,raw=raw,producer=producer,status='no_progress',safe_errors=dict(issues=[dict(path=[],rule='unchanged_owner_step')])))
                    return replay(db,version,owner_work_id)
                _append(db,version,owner_work_id,dict(op='result',step_binding=step_binding,raw=raw,producer=producer,status='accepted'))
                receipt = require_result(db,version,owner_work_id,step_binding)
                if kind=='task_progress':
                    application = dict(kind=kind,binding=receipt['result_binding'])
                elif kind=='review_work':
                    application = dict(kind=kind,binding=team_work_review.apply(db,version,receipt))
                elif kind=='assign_work':
                    application = dict(kind=kind,binding=team_work_assignment.apply(db,version,receipt))
                elif kind=='ask_role':
                    request = peer.submit_owner(db,version,owner_work_id,step_binding,raw)
                    application = dict(kind=kind,binding=request['request_binding'])
                elif kind=='stall_disposition':
                    application = dict(kind=kind,binding=_stall().apply_disposition(db,version,receipt))
                elif packet['stage_origin']['stage']=='lead':
                    application=dict(kind=kind,binding=team.publish_primary(db,version,receipt))
                elif packet['stage_origin']['stage']=='summary':
                    application=dict(kind=kind,binding=summary.receive_continuation(db,version,receipt))
                elif packet['stage_origin']['stage']=='task_review':
                    application=dict(kind=kind,binding=team_task_review.apply_decision(db,version,receipt))
                elif packet['stage_origin']['stage']=='peer_update_review':
                    application=dict(kind=kind,binding=_peer_work().receive_continuation(db,version,receipt))
                elif packet['stage_origin']['stage']=='supplement_review':
                    application=dict(kind=kind,binding=_supplement_work().receive_continuation(db,version,receipt))
                elif packet['stage_origin']['stage']=='stalled_review':
                    application=dict(kind=kind,binding=_stalled_work().receive_continuation(db,version,receipt))
                else:
                    application = dict(kind=kind,binding=coordination.receive_continuation(db,version,packet['stage_origin']['case_id'],receipt))
                record_application(db,version,owner_work_id,step_binding=step_binding,application=application)
                if kind == 'business_decision' and packet['stage_origin']['stage'] == 'stalled_review':
                    _stalled_work().complete_owner_notification(
                        db, version, require_result(db, version, owner_work_id, step_binding))
        except Exception as error:
            raise PlatformExecutionBlocked('owner_application_failed') from error
        return replay(db,version,owner_work_id)


def pending(db, version, project):
    """Discover runnable actions in one stable, caller-compatible proof scope."""
    with _read_snapshot(db), summary.proof_scope(db):
        return _pending(db, version, project)


def _pending(db, version, project):
    saved = {state['owner_work_id']:state for state in records(db,version) if state['project']==project}
    result = [dict(owner_work_id=state['owner_work_id'],stage_origin=state['stage_origin'],activation=state['activation'],state='claimed' if state['state']=='claimed' else 'ready',
                   packet=state['claim'] if state['state']=='claimed' else None,ticket=state['ticket'] if state['state']=='claimed' else None)
              for state in saved.values()
              if state['state'] not in ('completed', 'applying', 'superseded', 'interrupted')
              and (state['stage_origin']['stage'] != 'coordination' or state['activation'].get('entry') == 'initial')
              and (state['state'] == 'claimed' or state['stage_origin']['stage'] != 'summary' or summary_work.ready(db, version))
              and (_runnable(db,version,state) or _work_resume_candidate(db,version,state) is not None or _stall().candidate(db,version,state) is not None)]
    if not team._history(db,version):
        return result
    state = team.status(db,version)
    return result
