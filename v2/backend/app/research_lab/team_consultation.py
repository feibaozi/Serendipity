"""Scoped peer requests and answers attached to existing research tasks."""
from typing import Literal
from copy import deepcopy
import json

from pydantic import Field, model_validator

from . import team_dispatch as team, team_workspace as workspace, team_workspace_roles as roles
from .planning import Contract, canonical, seal
from .specialist_rounds import history
from .team_execution_errors import RoleContractRejected, PlatformExecutionBlocked

PEER_PROTOCOL = 'peer_context_binding_v1'

# Static entries come from the trusted review context or the domain catalogue.
# Catalogue references establish registered metadata only; a source name in a
# notebook, by itself, says nothing about empirical coverage.
STATIC_EVIDENCE_KINDS = {
    '_question': 'intent',
    'alignment': 'intent',
    'intent_confirmation': 'intent',
    'research_intent': 'intent',
    'team_capabilities': 'capability_declaration',
    'work_contract': 'capability_declaration',
    'description_spec': 'design_preview',
    'dataset': 'availability_evidence',
    'intraday_catalogue': 'availability_evidence',
    'catalog': 'availability_evidence',
}


def require_protocol(protocol):
    if protocol not in (None, PEER_PROTOCOL):
        raise ValueError('unknown peer request protocol')
    return protocol


def normalize_ask(raw, materials, protocol=None, *, progress_protocol=None):
    """Fill only an absent wait declaration or an unambiguous evidence source."""
    require_protocol(protocol)
    effective = deepcopy(raw)
    if protocol == PEER_PROTOCOL and isinstance(effective, dict):
        effective.setdefault('continuation', None)
        if 'refs' not in effective:
            if len(materials) != 1:
                raise RoleContractRejected('peer request requires an explicit evidence choice for multiple sources')
            effective['refs'] = sorted(materials)
    ask = ask_model(progress_protocol).model_validate(effective).model_dump()
    if set(ask['refs']) - set(materials):
        raise RoleContractRejected('peer request cites outside its actual material scope')
    return ask


def normalize_reply(raw, materials, protocol=None, *, progress_protocol=None):
    if isinstance(raw, dict) and set(raw) == {'ask_role'}:
        return dict(ask_role=normalize_ask(raw['ask_role'], materials, protocol,progress_protocol=progress_protocol))
    return raw


def require_issued_reply(schema, raw):
    """Validate against the actual issued contract before current business parsing."""
    from jsonschema import Draft202012Validator, ValidationError
    try:
        Draft202012Validator(schema).validate(raw)
    except ValidationError as error:
        raise RoleContractRejected('reply violates its actual issued schema') from error


def ask_model(progress_protocol=None):
    if progress_protocol not in (None, team.TASK_PROGRESS_PROTOCOL):
        raise ValueError('unknown task progress protocol')
    if progress_protocol is None:
        from .team_assignment_history import AskRole as HistoricalAskRole
        return HistoricalAskRole
    return AskRole


def apply_request_schema(schema, materials, protocol):
    require_protocol(protocol)
    if protocol is None:
        return
    schema['required'].remove('continuation')
    if len(materials) == 1:
        schema['required'].remove('refs')


class AskRole(Contract):
    role: str = Field(min_length=1)
    question: str = Field(min_length=1, max_length=1200)
    decision_use: str = Field(min_length=1, max_length=1200)
    refs: list[str] = Field(max_length=16)
    continuation: team.TaskProgress | None

    @model_validator(mode="after")
    def scoped_action(self):
        if (self.role not in team.TARGET or not self.question.strip() or not self.decision_use.strip()
                or len(self.refs) != len(set(self.refs))):
            raise ValueError("peer request requires a registered role and a concrete question")
        if self.continuation is not None and self.continuation.next_action != "continue":
            raise ValueError("peer continuation must describe independent work")
        return self


class PeerAnswer(Contract):
    status: Literal["supported", "unknown"]
    finding: str = Field(min_length=1, max_length=2000)
    refs: list[str] = Field(max_length=32)

    @model_validator(mode="after")
    def cited_finding(self):
        if not self.finding.strip() or len(self.refs) != len(set(self.refs)):
            raise ValueError("peer answer requires a finding and distinct references")
        if self.status == "supported" and not self.refs:
            raise ValueError("supported peer answer requires cited evidence")
        return self


def _subject(version, request_id):
    return ["team_peer_request_v1", version, request_id]


def _append(db, subject, rows, event):
    from .team_disposition import _append as append_record
    return append_record(db, subject, rows, event)


def view(db, version, request_id):
    rows = history(db, _subject(version, request_id))
    if not rows:
        return None
    first = rows[0]["event"]
    messages = [dict(row['event'], message_id=row['binding']) for row in rows[1:]
                if row['event']['op'] in ('failure', 'answer', 'repair_answer', 'disposition', 'reassignment', 'repair_terminal')]
    active = first['task_id']
    assignees = {active: dict(request_id=request_id, task_id=active, parent_task_id=first['parent_task_id'],
        parent_origin=first['parent_origin'],
        origin_kind='request', origin_binding=rows[0]['binding'], creator=None, application_binding=None,
        materials=first['materials'], source_versions=first['material_versions'])}
    for message in messages:
        if message['op'] != 'reassignment':
            continue
        new_id = message['new_helper_task_id']
        if message['old_helper_task_id'] != active or new_id in assignees or message['request_id'] != request_id:
            raise ValueError('peer reassignment differs from its exact active assignee history')
        assignees[new_id] = dict(request_id=request_id, task_id=new_id, parent_task_id=first['parent_task_id'],
            parent_origin=first['parent_origin'],
            origin_kind='owner_reassignment', origin_binding=message['message_id'],
            creator=_decision_origin(message),
            application_binding=message['replacement_binding'], materials=message['assignee_scope']['materials'],
            source_versions=message['assignee_scope']['source_versions'])
        active = new_id
    return dict(first, request_id=request_id, request_binding=rows[0]["binding"],
                messages=messages, active_task_id=active, assignees=assignees,
                answer=next((item for item in reversed(messages) if item['op'] in ('answer', 'repair_answer')), None),
                failure=next((item for item in reversed(messages) if item['op'] == 'failure'), None))


def require_assignee(db, version, request_id, task_id, *, current=True):
    request = view(db, version, request_id)
    if request is None or task_id not in request['assignees'] or current and request['active_task_id'] != task_id:
        raise ValueError('peer task is not the actual current active assignee')
    record = request['assignees'][task_id]
    state = team.status(db, version)
    job = state['tasks'].get(task_id)
    if (job is None or job['kind'] != 'assistance' or job['request_id'] != request_id
            or job['parent_task_id'] != record['parent_task_id'] or job['parent_origin'] != record['parent_origin']):
        raise ValueError('peer assignee has no exact registered task')
    if record['origin_kind'] == 'request':
        rows = team._history(db, version)
        added = [row['event'] for row in rows if row['event']['op']=='add_assistance' and row['event']['task_id']==task_id]
        if (task_id != request['task_id'] or task_id != seal([request_id,'assistance']) or len(added)!=1
                or added[0]['assignment']['request_id']!=request_id or job['creator'] is not None
                or job['predecessor_task_id'] is not None or record['origin_binding']!=request['request_binding']):
            raise ValueError('original peer assignee differs from its actual parent ask')
        shared = added[0]['assignment']['refs']
        if len(shared) != len(set(shared)) or set(shared) - request['materials'].keys():
            raise ValueError('peer attachments exceed their original parent scope')
        record = dict(record, materials={ref: request['materials'][ref] for ref in shared},
                      source_versions={ref: request['material_versions'][ref] for ref in shared})
    elif record['origin_kind'] == 'owner_reassignment':
        row = team.require_assistance_successor(db, version, task_id)
        if (row['binding']!=record['application_binding'] or row['event']['creator']!=record['creator']
                or job['creator_application']!=row['binding']):
            raise ValueError('new peer assignee differs from its actual owner registration')
    else:
        raise ValueError('unrecognized peer assignee origin')
    return record


def _recovered_transport_failure(rows, message):
    recovered = next((row["event"]["unreserved"] for row in rows if row["event"]["op"] == "recover"
                      and row["event"]["task_id"] == message["task_id"]
                      and row["event"]["binding"] == message["binding"] and "unreserved" in row["event"]), None)
    if recovered is None:
        return None
    failure = next(row["event"] for row in rows if row["binding"] == recovered["collect_binding"])
    return recovered if failure["error"] == message["error"] else None


def recovered_transport_diagnostic(db, version, request_id, message_id):
    """Resolve a historical failure to its exact proved unreserved recovery."""
    request = view(db, version, request_id)
    if request is None:
        return None
    message = next((item for item in request["messages"] if item["op"] == "failure"
                    and item["message_id"] == message_id), None)
    if message is None:
        return None
    require_failure(db, version, request_id, message["task_id"], message["binding"], message_id=message_id)
    return _recovered_transport_failure(team._history(db, version), message)


def require_failure(db, version, request_id, task_id, request_binding, *, message_id=None):
    """Read one exact failed assignee step, independent of later active assignees."""
    assignee = require_assignee(db, version, request_id, task_id, current=False)
    request = view(db, version, request_id)
    matches = [message for message in request['messages'] if message['op']=='failure'
               and message['task_id']==task_id and message['binding']==request_binding
               and (message_id is None or message['message_id']==message_id)]
    rows = team._history(db, version)
    if message_id is None and len(matches) > 1:
        matches = [message for message in matches if _recovered_transport_failure(rows, message) is None]
    if len(matches)!=1:
        raise ValueError('peer failure has no unique actual assignee step')
    message, = matches
    recovered = _recovered_transport_failure(rows, message)
    rejected = [row['event'] for row in rows if row['event']['op']=='collect' and row['event']['task_id']==task_id
                and row['event'].get('binding')==request_binding and row['event']['error']==message['error']
                and (recovered is None or row['binding']==recovered['collect_binding'])]
    mirrors = [row['event'] for row in rows if row['event']['op']=='peer_failure' and row['event']['message_id']==message['message_id']]
    expected = dict(op='peer_failure',task_id=assignee['parent_task_id'],request_id=request_id,
        assistance_task_id=task_id,error=message['error'],ref=None,reply=None,message_id=message['message_id'])
    expected_mirrors = [expected] if request['parent_origin']['kind']=='task' else []
    if (len(rejected)!=1 or rejected[0]['error']!=message['error'] or mirrors!=expected_mirrors
            or message['assignee_origin']!={key:assignee[key] for key in ('origin_kind','origin_binding')}):
        raise ValueError('peer failure differs from its exact collect, assignee or parent mirror')
    keys={'op','task_id','binding','error','assignee_origin','message_id'}
    if request['parent_origin']['kind']=='owner_stage' and set(message)!=keys:
        code='helper_reply_rejected' if isinstance(rejected[0].get('rejected_reply'),dict) else 'helper_transport_diagnostic'
        if (set(message)!=keys|{'protocol','failure_code'} or message['protocol']!='owner_helper_failure_v2'
                or message['failure_code']!=code):
            raise ValueError('owner failure changed its persisted diagnostic meaning')
    return message


def require_parent_origin(db,version,task_id,request_binding):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        rows=team._history(db,version)
        matches=[(i,row['event']) for i,row in enumerate(rows) if row['event']['op']=='dispatch'
            and row['event']['task_id']==task_id and row['event']['request']['binding']==request_binding]
        if len(matches)!=1:raise ValueError('parent origin has no exact actual helper dispatch')
        index,sent=matches[0];job=team._state(rows[:index+1])['tasks'][task_id]
        assignment=json.loads(sent['task']['assignment'])
        if assignment['parent_origin']!=job['parent_origin']:
            raise ValueError('dispatched parent differs from its actual registered origin')
        if job['kind']=='primary':
            if job['parent_origin'] is not None or assignment['parent_task_id'] is not None:raise ValueError('primary cannot claim a parent')
            return None
        if assignment['parent_task_id']!=job['parent_task_id']:
            raise ValueError('helper parent task differs from its actual registered origin')
        request=view(db,version,job['request_id'])
        actual=require_assignee(db,version,job['request_id'],task_id,current=False)
        parent=request['parent_origin']
        if (parent!=job['parent_origin'] or parent!=actual['parent_origin']
                or request['parent_task_id']!=job['parent_task_id']):
            raise ValueError('helper parent differs from its actual request and assignee')
        if parent['kind']=='owner_stage':
            ask=owner.require_accepted_action(db,version,parent['owner_work_id'],parent['step_binding'])
            if (job['parent_task_id'] is not None or request['parent_binding']!=parent['step_binding']
                    or ask['packet']['stage_origin']!=parent['stage_origin']
                    or normalize_reply(ask['raw'], ask['packet']['materials'], ask['packet'].get('peer_request_protocol'),progress_protocol=ask['packet'].get('progress_protocol')) != {'ask_role':request['request']}
                    or ask['application']!=dict(kind='ask_role',binding=request['request_binding'])):
                raise ValueError('helper parent has no exact actual owner AskRole application')
        elif parent!=dict(kind='task',task_id=job['parent_task_id'],parent_binding=request['parent_binding']):
            raise ValueError('helper parent has no exact original task identity')
        return deepcopy(parent)


def _disposition_mirror(message):
    return dict(message, op='peer_disposition', task_id=message['parent_task_id'],
                ref=None, source_binding=message['source_binding'] if message.get('effective_origin')=='owner_work' else None, work_id=None, reply=None)


def disposition_projection(message, materials, source_versions):
    """Project business facts; owner prose requires its complete actual input scope."""
    scope = message['source_scope']
    visible = all(materials.get(ref) == value and source_versions.get(ref) == scope['source_versions'][ref]
                  for ref, value in scope['materials'].items())
    projected = _disposition_mirror({key: value for key, value in message.items() if key != 'source_scope'})
    projected.update(scope_fingerprint=seal(scope), reason_visibility='visible' if visible else 'outside_parent_scope')
    if not visible:
        projected['decision'] = dict(action=message['decision']['action'], affected_task_ids=message['decision']['affected_task_ids'])
    return projected


def project_peer_messages(db, version, task_id, materials, source_versions):
    job = team.status(db, version)['tasks'][task_id]

    def project(message):
        if message['op'] == 'peer_disposition':
            actual = require_disposition(db, version, message['request_id'], message['message_id'])
            return disposition_projection(actual, materials, source_versions)
        if message['op'] == 'peer_reassignment':
            actual = require_reassignment(db,version,message['request_id'],message['message_id'])
            return reassignment_projection(actual,materials,source_versions)
        return message

    return ({request_id: [project(message) for message in messages] for request_id, messages in job['peer_messages'].items()},
            {request_id: project(message) for request_id, message in job['peer_replies'].items()})


def reassignment_event(replacement,replacement_binding,source_scope):
    creator = replacement['creator']
    result=dict(op='reassignment',request_id=replacement['request_id'],parent_task_id=replacement['parent_task_id'],
        old_helper_task_id=replacement['task_id'],new_helper_task_id=replacement['assignment']['task_id'],
        **_decision_origin(creator),failure_message_id=replacement['failure_message_id'],decision=replacement['decision'],
        replacement_binding=replacement_binding,source_scope=source_scope,assignee_scope=replacement['assignee_scope'])
    if 'parent_origin' in replacement:
        result.update(parent_origin=deepcopy(replacement['parent_origin']),terminal_message_id=replacement['terminal_message_id'])
    return result


def _decision_origin(value):
    keys=('effective_origin','source','source_binding','owner_result_binding','producer') if value.get('effective_origin')=='owner_work' else ('source','claim_binding','repair_binding','producer')
    return {key:value[key] for key in keys}


def _publish_owner_stalled(db,version,row,source_scope):
    from . import team_stalled_work as adapter
    event=row['event'];origin=event.get('creator',event)
    _,actual=adapter._result(db,version,origin['source_binding'],origin['owner_result_binding'],scope_memo={},visiting=frozenset())
    expected={key:actual['input_scope'][key] for key in ('materials','source_versions')}
    if source_scope!=expected or event['decision']!=actual['decision'] or origin['producer']!=actual['producer']:
        raise ValueError('owner helper disposition lost its actual complete producing scope')
    request=view(db,version,event['request_id'])
    if request['active_task_id']!=event['task_id'] or request['answer'] is not None:
        raise ValueError('owner helper disposition changed its original active unanswered request')
    if event['op']=='assistance_replaced':
        message=reassignment_event(event,row['binding'],source_scope);mirror=reassignment_mirror
    else:
        message=dict(op='disposition',request_id=event['request_id'],helper_task_id=event['task_id'],parent_task_id=event['parent_task_id'],
            **_decision_origin(origin),failure_message_id=event['failure_message_id'],decision=event['decision'],stop_binding=row['binding'],source_scope=source_scope)
        mirror=_disposition_mirror
        if 'parent_origin' in event:
            message.update(parent_origin=deepcopy(event['parent_origin']),terminal_message_id=event['terminal_message_id'])
    subject=_subject(version,event['request_id']);message_id=_append(db,subject,history(db,subject),message)
    if request['parent_origin']['kind']=='task':
        team._append(db,version,team._history(db,version),mirror(dict(message,message_id=message_id)))
    return message_id


def reassignment_mirror(message):
    return dict(message,op='peer_reassignment',task_id=message['parent_task_id'],ref=None,source_binding=message['source_binding'] if message.get('effective_origin')=='owner_work' else None,work_id=None,reply=None)


def reassignment_projection(message,materials,source_versions):
    scope = message['source_scope']
    visible = all(materials.get(ref)==value and source_versions.get(ref)==scope['source_versions'][ref]
                  for ref,value in scope['materials'].items())
    projected = reassignment_mirror({key:value for key,value in message.items() if key not in ('source_scope','assignee_scope')})
    projected.update(scope_fingerprint=seal(scope),reason_visibility='visible' if visible else 'outside_parent_scope')
    if not visible:
        projected['decision'] = dict(action='replace_task')
    return projected


def publish_reassignment(db,version,replacement_binding,source_scope):
    from . import team_stalled_review as stalled,team_rejection as rejection

    rows = team._history(db,version)
    replacement = next((row['event'] for row in rows if row['binding']==replacement_binding and row['event']['op']=='assistance_replaced'),None)
    if replacement is None:
        raise ValueError('reassignment has no actual assistance replacement')
    creator = replacement['creator']
    if creator.get('effective_origin')=='owner_work':
        return _publish_owner_stalled(db,version,next(row for row in rows if row['binding']==replacement_binding),source_scope)
    review = team._stalled_effective(db,version,stalled.replay(db,version,creator['source']))
    if review['effective_raw']!=replacement['decision'] or review['effective_producer']!=creator['producer']:
        raise ValueError('reassignment differs from its actual effective owner decision')
    if creator['repair_binding'] is None:
        base = stalled.require_claim(db,version,review['claim'],current=False)
    else:
        correction = rejection.replay(db,version,'stalled_review',creator['claim_binding'])
        base = stalled.require_repair_base(db,version,correction['claim']['evidence'],current=False)
    if source_scope!=dict(materials=base['materials'],source_versions=base['source_versions']):
        raise ValueError('reassignment must retain the actual complete owner input scope')
    request = view(db,version,replacement['request_id'])
    event = reassignment_event(replacement,replacement_binding,source_scope)
    previous = [message for message in request['messages'] if message['op']=='reassignment' and message['replacement_binding']==replacement_binding]
    if previous:
        if len(previous)!=1 or {key:value for key,value in previous[0].items() if key!='message_id'}!=event:
            raise ValueError('conflicting reassignment for the same actual owner application')
        return previous[0]['message_id']
    if request['active_task_id']!=replacement['task_id'] or request['answer'] is not None:
        raise ValueError('reassignment must replace only the active unanswered assignee')
    if not any(message['op']=='failure' and message['message_id']==replacement['failure_message_id']
               and message['task_id']==replacement['task_id'] for message in request['messages']):
        raise ValueError('reassignment has no exact original failed helper message')
    subject = _subject(version,replacement['request_id'])
    message_id = _append(db,subject,history(db,subject),event)
    team._append(db,version,team._history(db,version),reassignment_mirror(dict(event,message_id=message_id)))
    return message_id


def require_reassignment(db,version,request_id,message_id):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_reassignment(db,version,request_id,message_id)


def _require_reassignment(db,version,request_id,message_id):
    request = view(db,version,request_id)
    messages = [message for message in request['messages'] if message['op']=='reassignment' and message['message_id']==message_id] if request else []
    if len(messages)!=1:
        raise ValueError('reassignment has no exact original business message')
    message, = messages
    row = team.require_assistance_successor(db,version,message['new_helper_task_id'])
    if row['binding']!=message['replacement_binding'] or row['event']['request_id']!=request_id:
        raise ValueError('reassignment message differs from its actual assistance successor')
    return message


def publish_disposition(db, version, stop_binding, source_scope):
    from . import team_stalled_review as stalled, team_rejection as rejection

    rows = team._history(db, version)
    stop = next((row['event'] for row in rows if row['binding'] == stop_binding and row['event']['op'] == 'assistance_stopped'), None)
    if stop is None:
        raise ValueError('helper disposition has no actual assistance stop')
    if stop.get('effective_origin')=='owner_work':
        return _publish_owner_stalled(db,version,next(row for row in rows if row['binding']==stop_binding),source_scope)
    review = team._stalled_effective(db, version, stalled.replay(db, version, stop['source']))
    if (review['claim']['binding'] != stop['claim_binding'] or review['repair_binding'] != stop['repair_binding']
            or review['effective_raw'] != stop['decision'] or review['effective_producer'] != stop['producer']):
        raise ValueError('helper disposition has no exact effective owner decision')
    if review['repair_binding'] is None:
        base = stalled.require_claim(db, version, review['claim'], current=False)
    else:
        correction = rejection.replay(db, version, 'stalled_review', stop['claim_binding'])
        base = stalled.require_repair_base(db, version, correction['claim']['evidence'], current=False)
    if source_scope != dict(materials=base['materials'], source_versions=base['source_versions']):
        raise ValueError('helper disposition must retain the actual complete owner input scope')
    request = view(db, version, stop['request_id'])
    assignee = require_assignee(db, version, stop['request_id'], stop['task_id'], current=True)
    if (request is None or assignee['parent_task_id'] != stop['parent_task_id'] or request['parent_task_id'] != stop['parent_task_id']
            or request['answer'] is not None or not any(item['op'] == 'failure'
                and item['task_id'] == stop['task_id'] and item['message_id'] == stop['failure_message_id']
                and item['binding'] == stop['binding'] for item in request['messages'])):
        raise ValueError('helper disposition differs from its original request and exact failed step')
    event = dict(op='disposition', request_id=stop['request_id'], helper_task_id=stop['task_id'],
        parent_task_id=stop['parent_task_id'], source=stop['source'], failure_message_id=stop['failure_message_id'],
        claim_binding=stop['claim_binding'], repair_binding=stop['repair_binding'], producer=stop['producer'],
        decision=stop['decision'], stop_binding=stop_binding, source_scope=source_scope)
    previous = [item for item in request['messages'] if item['op'] == 'disposition']
    if previous:
        if len(previous) != 1 or {key: value for key, value in previous[0].items() if key != 'message_id'} != event:
            raise ValueError('conflicting helper disposition for the original request')
        return previous[0]['message_id']
    subject = _subject(version, stop['request_id'])
    message_id = _append(db, subject, history(db, subject), event)
    team._append(db, version, team._history(db, version), _disposition_mirror(dict(event, message_id=message_id)))
    return message_id


def require_disposition(db, version, request_id, message_id):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_disposition(db,version,request_id,message_id)


def _require_disposition(db, version, request_id, message_id):
    from . import team_stalled_review as stalled, team_rejection as rejection

    request = view(db, version, request_id)
    matches = [message for message in request['messages'] if message['op'] == 'disposition' and message['message_id'] == message_id] if request else []
    if len(matches) != 1:
        raise ValueError('helper disposition has no exact original business message')
    message, = matches
    if message.get('effective_origin')=='owner_work':
        rows=team._history(db,version)
        matches=[row for row in rows if row['binding']==message['stop_binding'] and row['event']['op']=='assistance_stopped']
        if len(matches)!=1:raise ValueError('owner helper disposition has no actual stop application')
        row=team._require_stalled_owner_application(db,version,matches[0])
        event=row['event']
        if request['parent_origin']['kind']=='owner_stage':
            from . import team_stalled_work
            actual=team_stalled_work.require_owner_review(db,version,message['source_binding'],message['owner_result_binding'])
            if (actual['application']!=dict(kind='assistance_stop',binding=row['binding'])
                    or message['parent_origin']!=request['parent_origin']):
                raise ValueError('owner disposition differs from its completed actual application')
            return message
        mirrors=[r for r in rows if r['event']['op']=='peer_disposition' and r['event']['message_id']==message_id]
        if (len(mirrors)!=1 or mirrors[0]['event']!=_disposition_mirror(message)
                or message['helper_task_id']!=event['task_id'] or _decision_origin(message)!=_decision_origin(event)
                or message['source_scope']!={key:event['input_scope'][key] for key in ('materials','source_versions')}):
            raise ValueError('owner helper disposition changed its real mirror or full input scope')
        return message
    assignee = require_assignee(db, version, request_id, message['helper_task_id'], current=False)
    review = team._stalled_effective(db, version, stalled.replay(db, version, message['source']))
    rows = team._history(db, version)
    stop = next((row for row in rows if row['binding'] == message['stop_binding']), None)
    mirrors = [row for row in rows if row['event']['op'] == 'peer_disposition' and row['event']['message_id'] == message_id]
    family = rejection.replay(db, version, message['source']['stage'], message['source']['request_binding'])
    origin = family['origin'] if family else None
    actual_failure = (require_failure(db,version,request_id,message['helper_task_id'],origin['request_binding'])
                      if origin is not None else None)
    if (review['claim']['binding'] != message['claim_binding'] or review['repair_binding'] != message['repair_binding']
            or review['effective_producer'] != message['producer'] or review['effective_raw'] != message['decision']
            or review['application'] != dict(kind='assistance_stop', binding=message['stop_binding'])
            or stop is None or stop['event']['op'] != 'assistance_stopped' or len(mirrors) != 1
            or mirrors[0]['event'] != _disposition_mirror(message) or origin is None
            or origin['task_id'] != message['helper_task_id'] or origin['parent_task_id'] != message['parent_task_id']
            or origin['kind'] != 'assistance' or origin['request_id'] != request_id
            or actual_failure['message_id'] != message['failure_message_id']
            or message['source']['stage']=='assistance' and origin['repair_of_failure']!=message['failure_message_id']
            or assignee['parent_task_id'] != message['parent_task_id'] or request['parent_task_id'] != message['parent_task_id']
            or any(stop['event'][key] != message[key] for key in
                   ('source','claim_binding','repair_binding','producer','decision','failure_message_id','parent_task_id','request_id'))
            or stop['event']['task_id'] != message['helper_task_id'] or stop['event']['binding'] != origin['request_binding']
            or not any(item['op'] == 'failure' and item['message_id'] == message['failure_message_id']
                       and item['task_id'] == message['helper_task_id'] and item['binding'] == origin['request_binding'] for item in request['messages'])):
        raise ValueError('helper disposition differs from its actual stop, failure, review or mirror')
    if review['repair_binding'] is None:
        base = stalled.require_claim(db, version, review['claim'], current=False)
    else:
        correction = rejection.replay(db, version, 'stalled_review', review['claim']['binding'])
        base = stalled.require_repair_base(db, version, correction['claim']['evidence'], current=False)
    if message['source_scope'] != dict(materials=base['materials'], source_versions=base['source_versions']):
        raise ValueError('helper disposition owner scope differs from its actual frozen input')
    return message


def static_evidence_kind(notebook, ref):
    """Classify a registered static entry in the caller's verified notebook view."""
    if not isinstance(ref, str) or ref.startswith(('peer:', 'tool:', 'prototype:', 'supplement/')):
        raise ValueError('static evidence purpose requires a static reference')
    if ref not in notebook['sources']:
        raise ValueError('unbound static evidence reference')
    return STATIC_EVIDENCE_KINDS.get(ref, 'unclassified_material')


def evidence_roots(db, version, ref, seen=None):
    """Resolve every cited leaf's registered purpose; peer support cannot upgrade it."""
    if not isinstance(ref, str) or not ref:
        raise ValueError('invalid evidence reference')
    visiting = frozenset() if seen is None else frozenset(seen)
    if ref in visiting:
        raise ValueError('cyclic peer source references')
    if ref.startswith('submission:'):
        from . import team_submission_source
        team_submission_source.require_source(db, version, ref)
        return {ref: 'published_submission_opinion'}
    if ref.startswith('peer:'):
        source = view(db, version, ref.removeprefix('peer:'))
        if source is None or source['answer'] is None:
            raise ValueError('unbound peer evidence reference')
        scope = answer_scope(db, version, source['request_id'])
        notebook = workspace.view(db, team.status(db, version)['notebook'])
        if notebook['sources'].get(ref) != canonical(source['answer']['reply']):
            raise ValueError('peer evidence differs from its exact answering work')
        roots = {}
        for cited in source['answer']['reply']['refs']:
            if cited not in scope['materials']:
                raise ValueError('peer evidence is outside its actual answering scope')
            roots.update(evidence_roots(db, version, cited, visiting | {ref}))
        return roots
    if ref.startswith(('tool:', 'prototype:')):
        from app.api import research_team_tools as tools
        source = tools.validate_source(db, version, ref)
        kind = source['evidence_kind']
        if kind == 'material_reference':
            result = json.loads(source['value'])
            if (result.get('operation') == 'library_metadata' and result.get('status') == 'available'
                    and result.get('metadata_only') is True and result.get('observed_coverage_checked') is False):
                # A catalogue is its own metadata source. Only material_lookup redirects to another source.
                return {ref: kind}
            if result.get('operation') != 'material_lookup' or result.get('status') != 'available':
                raise ValueError('material evidence has no actual authorized lookup')
            return evidence_roots(db, version, result['original_ref'], visiting | {ref})
        if kind not in ('synthetic_prototype', 'capability_diagnostic', 'availability_evidence', 'design_preview'):
            raise ValueError('unrecognized registered evidence purpose')
        return {ref: kind}
    notebook = workspace.view(db, team.status(db, version)['notebook'])
    if ref.startswith('supplement/'):
        if ref not in notebook['sources']:
            raise ValueError('unbound supplement evidence reference')
        from .team_supplement_dispatch import require_registered_source
        require_registered_source(db, version, ref)
        return {ref: 'synthetic_design_only'}
    return {ref: static_evidence_kind(notebook, ref)}


def has_material_basis(db, version, ref, seen=None):
    roots = evidence_roots(db, version, ref, seen)
    return bool(roots) and all(kind == 'availability_evidence' for kind in roots.values())


def _work_material_scope(work):
    return dict(materials=dict(work['packet']['materials'],
                              **{ref: source['value'] for ref, source in work['source_scope'].items()}),
                source_versions=dict(work['packet']['material_versions'],
                                     **{ref: source['version'] for ref, source in work['source_scope'].items()}))


def answer_scope(db, version, request_id):
    """Project the exact answering work's frozen inputs, including proven prior tool leaves."""
    request = view(db, version, request_id)
    if request is None or request['answer'] is None:
        raise ValueError('peer scope has no actual answering work')
    answer = request['answer']
    assignee = require_assignee(db,version,request_id,answer['task_id'],current=False)
    if answer['assignee_origin']!={key:assignee[key] for key in ('origin_kind','origin_binding')}:
        raise ValueError('peer answer differs from its actual assignee registration')
    state = team.status(db, version)
    notebook = workspace.view(db, state['notebook'])
    work = notebook['work'].get(answer['work_id'])
    sent = next((row['event'] for row in team._history(db, version) if row['event']['op'] == 'dispatch'
                 and row['event']['task_id'] == answer['task_id']
                 and row['event']['request']['binding'] == answer['binding']), None)
    if (work is None or sent is None or work['packet'] != sent['task']
            or work['target'] != 'task/' + answer['task_id'] or work['role'] != sent['role']
            or work['source_scope'] != answer['source_scope']
            or PeerAnswer.model_validate(work['raw']['receipt']['raw']).model_dump() != answer['reply']):
        raise ValueError('peer scope differs from its exact original task and answering work')
    scope = _work_material_scope(work)
    if (scope != answer['material_scope']
            or any(scope['materials'].get(ref) != value or scope['source_versions'].get(ref) != assignee['source_versions'][ref]
                   for ref, value in assignee['materials'].items())
            or any(notebook['sources'].get(ref) != value or notebook['source_versions'].get(ref) != scope['source_versions'][ref]
                   for ref, value in scope['materials'].items())):
        raise ValueError('peer frozen input scope changed or exceeds its original request roots')
    from app.api import research_team_tools as tools
    for ref, value in scope['materials'].items():
        if ref.startswith(('tool:', 'prototype:')) and tools.validate_source(db, version, ref)['value'] != value:
            raise ValueError('peer prior tool input differs from its actual result journal')
    return scope


def origin_scope(db, version, sent, *, tool_turn=None):
    """Project registered safe results on top of one frozen parent task's scope."""
    from app.api import research_team_tools as tools

    materials = dict(sent['task']['materials'])
    versions = dict(sent['source_versions'])
    sources = tools.consumed_sources(db, version, sent['task_id'], sent['request']['binding'], tool_turn)
    for ref, source in sources.items():
        if ref in materials and (materials[ref] != source['value'] or versions[ref] != source['version']):
            raise ValueError('tool origin conflicts with the frozen task scope')
        materials[ref], versions[ref] = source['value'], source['version']
    return materials, versions, (max(tools.validate_source(db, version, ref)['turn'] for ref in sources)
                                 if sources else None)


def submit_task(db, version, parent, raw, *, action_receipt=None):
    """Consume one verified role action, creating a scoped assistance task atomically."""
    with team._write(db):
        rows = team._history(db, version)
        state = team._state(rows)
        sent = next((row["event"] for row in reversed(rows) if row["event"]["op"] == "dispatch"
                     and row["event"]["request"]["binding"] == parent), None)
        if sent is None:
            raise ValueError("unbound peer request parent")
        materials, material_versions, tool_turn = origin_scope(db, version, sent)
        from app.api.research_team_tools import completion_packet
        packet = completion_packet(db, version, sent, tool_turn)
        require_issued_reply(packet['schema'], dict(ask_role=raw))
        ask = ask_model(json.loads(sent['task']['assignment']).get('progress_protocol')).model_validate(normalize_ask(
            raw, materials, roles.peer_protocol(sent['task']),progress_protocol=json.loads(sent['task']['assignment']).get('progress_protocol')))
        parent_task_id = sent["task_id"]
        request_id = seal([version, parent_task_id, parent, ask.model_dump()])
        previous = view(db, version, request_id)
        if previous:
            if previous['action_receipt'] != action_receipt:
                raise ValueError('peer request differs from its actual producing action receipt')
            return dict(request_id=request_id, task_id=previous["task_id"], parent_task_id=parent_task_id)
        job = state["tasks"][parent_task_id]
        if job["state"] != "dispatched" or job["binding"] != parent:
            raise ValueError("peer parent task is no longer on this step")
        if json.loads(sent['task']['assignment']).get('progress_protocol')!=team.TASK_PROGRESS_PROTOCOL:
            raise PlatformExecutionBlocked('role_receipt_binding_invalid')
        if (action_receipt != job.get('pending_action_receipt')
                or action_receipt is not None and action_receipt['action_kind'] != 'ask_role'):
            raise ValueError('peer request has no exact repaired ask action')
        roles._require_current(db, sent["task"])
        if set(ask.refs) - materials.keys():
            raise RoleContractRejected("peer question cites materials outside the parent task")
        notebook = workspace.view(db, state["notebook"])
        if any(notebook["source_versions"].get(ref) != value for ref, value in material_versions.items()):
            raise ValueError("peer origin evidence changed")
        cited_contents = sorted({materials[ref] for ref in ask.refs})
        semantic = seal([ask.role, ask.question.strip(), ask.decision_use.strip(), cited_contents])
        if any(event.get("semantic") == semantic for event in job.get("peer_requests", {}).values()):
            raise RoleContractRejected("repeated peer request without changed evidence or approach")
        registered = _register(db, version, state, request_id, ask,
            parent_origin=dict(kind='task',task_id=parent_task_id,parent_binding=parent),
            parent_task_id=parent_task_id,parent_binding=parent,materials=materials,
            material_versions=material_versions,tool_turn=tool_turn,action_receipt=action_receipt)
        if ask.continuation is not None:
            team.checkpoint(db, version, parent_task_id, binding=parent, progress=ask.continuation.model_dump(),
                            action_receipt=action_receipt)
        rows = team._history(db, version)
        team._append(db, version, rows, dict(op="ask_role", task_id=parent_task_id, binding=parent,
            request_id=request_id, assistance_task_id=registered['task_id'], semantic=semantic,
            continuation=ask.continuation.model_dump() if ask.continuation is not None else None,
            action_receipt=action_receipt))
        _add_registered_task(db,version,registered)
        return {key:registered[key] for key in ('request_id','task_id','parent_task_id')}


def _register(db,version,state,request_id,ask,*,parent_origin,parent_task_id,parent_binding,
              materials,material_versions,tool_turn,action_receipt):
    task_id = seal([request_id,'assistance'])
    assignment = dict(task_id=task_id,task_ref='peer/'+request_id,role=ask.role,goal=ask.question,
        completion_criteria=ask.decision_use,assignment=canonical(dict(peer_request=ask.model_dump())),
        refs=sorted(set(ask.refs) | ({'_question'} & materials.keys())),depends_on=[],kind='assistance',
        parent_task_id=parent_task_id,parent_origin=parent_origin,request_id=request_id)
    event = dict(op='ask',parent_task_id=parent_task_id,parent_origin=parent_origin,
        parent_binding=parent_binding,task_id=task_id,request=ask.model_dump(),materials=materials,
        material_versions=material_versions,origin_tool_turn=tool_turn,action_receipt=action_receipt)
    binding = _append(db,_subject(version,request_id),[],event)
    workspace.add_assistance_item(db,state['notebook'],task_id,request_id,ask.question)
    return dict(request_id=request_id,task_id=task_id,parent_task_id=parent_task_id,
                binding=binding,assignment=assignment)


def _add_registered_task(db,version,registered):
    team._append(db,version,team._history(db,version),dict(op='add_assistance',
        task_id=registered['task_id'],assignment=registered['assignment']))


def submit_owner(db,version,owner_work_id,step_binding,raw):
    """Register a real helper from one accepted, exactly scoped owner AskRole."""
    from . import team_owner_work as owner

    if not isinstance(raw,dict) or set(raw)!={'ask_role'}:
        raise ValueError('owner helper requires the exact AskRole action wrapper')
    with team._write(db):
        receipt = owner.require_accepted_action(db,version,owner_work_id,step_binding)
        packet = receipt['packet']
        if packet.get('progress_protocol')!=team.TASK_PROGRESS_PROTOCOL:
            raise PlatformExecutionBlocked('role_receipt_binding_invalid')
        effective = normalize_reply(raw, packet['materials'], packet.get('peer_request_protocol'),progress_protocol=packet.get('progress_protocol'))
        ask = AskRole.model_validate(effective['ask_role'])
        if normalize_reply(receipt['raw'], packet['materials'], packet.get('peer_request_protocol'),progress_protocol=packet.get('progress_protocol')) != effective:
            raise ValueError('owner helper differs from its exact accepted AskRole')
        origin = dict(kind='owner_stage',owner_work_id=owner_work_id,
                      step_binding=step_binding,stage_origin=packet['stage_origin'])
        request_id = seal([version,origin,ask.model_dump()])
        previous = view(db,version,request_id)
        application = receipt['application']
        if previous is not None:
            if (previous['parent_origin']!=origin or application!=dict(kind='ask_role',binding=previous['request_binding'])):
                raise ValueError('owner helper registration differs from its actual application')
            return dict(request_id=request_id,task_id=previous['task_id'],parent_task_id=None,request_binding=previous['request_binding'])
        if application is not None:
            raise ValueError('owner AskRole already has another application')
        state = team.status(db,version)
        notebook = workspace.view(db,state['notebook'])
        materials,versions = packet['materials'],packet['source_versions']
        if (set(ask.refs)-materials.keys()
                or any(notebook['sources'].get(ref)!=value or notebook['source_versions'].get(ref)!=versions[ref]
                       for ref,value in materials.items())):
            raise ValueError('owner helper scope differs from its complete current input')
        registered = _register(db,version,state,request_id,ask,parent_origin=origin,parent_task_id=None,
            parent_binding=step_binding,materials=materials,material_versions=versions,
            tool_turn=None,action_receipt=None)
        _add_registered_task(db,version,registered)
        owner.record_application(db,version,owner_work_id,step_binding=step_binding,
                                 application=dict(kind='ask_role',binding=registered['binding']))
        return dict(request_id=request_id,task_id=registered['task_id'],parent_task_id=None,request_binding=registered['binding'])


def publish_answer(db, version, task_id):
    with team._write(db):
        _publish_answer(db, version, task_id)


def publish_failure(db, version, task_id):
    """Deliver a known local receipt failure as a diagnostic, preserving the failed task."""
    with team._write(db):
        state = team.status(db, version)
        job = state["tasks"][task_id]
        if job["kind"] != "assistance" or job["state"] != "failed":
            raise ValueError("peer failure requires the exact failed assistance task")
        request = view(db, version, job["request_id"])
        assignee = require_assignee(db,version,job['request_id'],task_id,current=True)
        event = dict(op="failure", task_id=task_id, binding=job["binding"], error=job["error"],
                     assignee_origin={key:assignee[key] for key in ('origin_kind','origin_binding')})
        rows=team._history(db,version)
        rejected=next(row['event'] for row in reversed(rows) if row['event']['op']=='collect'
            and row['event']['task_id']==task_id and row['event'].get('binding')==job['binding'])
        business_rejected = isinstance(rejected.get('rejected_reply'),dict)
        if job['parent_origin']['kind']=='owner_stage':
            event.update(protocol='owner_helper_failure_v2',failure_code='helper_reply_rejected'
                if business_rejected else 'helper_transport_diagnostic')
        previous = next((item for item in request['messages'] if item['op'] == 'failure'
                         and item['binding'] == job['binding']
                         and not (business_rejected and _recovered_transport_failure(rows, item))), None)
        if previous is not None:
            original={key:value for key,value in previous.items() if key!='message_id'}
            if job['parent_origin']['kind']=='owner_stage' and set(original)=={'op','task_id','binding','error','assignee_origin'}:
                expected={key:value for key,value in event.items() if key not in ('protocol','failure_code')}
            else:expected=event
            if original != expected:
                raise ValueError("conflicting peer failure")
            return
        if request["answer"] is not None:
            raise ValueError("a peer answer already exists")
        subject = _subject(version, job["request_id"])
        message_id = _append(db, subject, history(db, subject), event)
        if job['parent_origin']['kind']=='owner_stage':
            _notify_owner(db,version,job,job['request_id'],message_id)
            return
        team._append(db, version, team._history(db, version), dict(op="peer_failure", task_id=job["parent_task_id"],
            request_id=job["request_id"], assistance_task_id=task_id, error=job["error"], ref=None, reply=None,
            message_id=message_id))


def _answer_context(db, version, task_id):
    rows = team._history(db, version)
    state = team._state(rows)
    job = state["tasks"][task_id]
    if job["kind"] != "assistance" or job["state"] != "returned":
        raise ValueError("peer answer requires the exact completed assistance task")
    request_id = job["request_id"]
    request = view(db, version, request_id)
    assignee = require_assignee(db,version,request_id,task_id,current=True)
    answer = PeerAnswer.model_validate(job["reply"]).model_dump()
    notebook = workspace.view(db, state["notebook"])
    work = notebook['work'][job['work_id']]
    source_scope = work['source_scope']
    from app.api import research_team_tools as tools
    actual_scope = tools.consumed_sources(db, version, task_id, job['binding'])
    if source_scope != actual_scope:
        raise ValueError('peer answer sources differ from its actual tool continuation')
    inherited = team._dependency_peer_refs(db, version, job, state, notebook)
    frozen = work['packet']
    if (set(frozen['materials']) - (assignee['materials'].keys() | inherited)
            or any(notebook['sources'].get(ref) != value
                   or notebook['source_versions'].get(ref) != frozen['material_versions'][ref]
                   for ref, value in frozen['materials'].items())):
        raise ValueError('peer final frozen input exceeds its verified original and prior task sources')
    if set(answer["refs"]) - (frozen['materials'].keys() | source_scope.keys()):
        raise ValueError("peer answer exceeds the sender's original material scope")
    if any(notebook["source_versions"].get(ref) != value for ref, value in assignee['source_versions'].items()):
        raise ValueError("peer answer origin evidence changed")
    return state, job, request, answer, source_scope


def _publish_answer(db, version, task_id):
    state, job, request, answer, source_scope = _answer_context(db, version, task_id)
    event = dict(op='answer', task_id=task_id, work_id=job['work_id'], binding=job['binding'],
                 assignee_origin={key:require_assignee(db,version,job['request_id'],task_id)[key] for key in ('origin_kind','origin_binding')},
                 reply=answer, source_scope=source_scope,
                 material_scope=_work_material_scope(workspace.view(db, state['notebook'])['work'][job['work_id']]))
    dispatch_op = 'peer_reply'
    rows = team._history(db, version)
    own_failure = next((message for message in reversed(request['messages']) if message['op']=='failure'
                        and message['task_id']==task_id and _recovered_transport_failure(rows, message) is None), None)
    if own_failure is not None:
        receipt = _repaired_action(db, version, job, own_failure)
        event.update(op='repair_answer', repair_stage='task_action', repair_binding=receipt['repair_binding'],
            repair_of_failure=own_failure['message_id'], action_receipt=receipt)
        dispatch_op = 'peer_repair_reply'
    if request['answer'] is not None:
        if {key: value for key, value in request['answer'].items() if key != 'message_id'} != event:
            raise ValueError('conflicting peer answer')
        return
    _publish_message(db, version, state, job, request, event, dispatch_op)


def _repaired_action(db, version, job, failure):
    from . import team_action_repair
    from . import team_rejection

    rows = team._history(db, version)
    current = next((index for index, row in enumerate(rows) if row['event']['op'] == 'dispatch'
                    and row['event']['task_id'] == job['task_id']
                    and row['event']['request']['binding'] == job['binding']), None)
    matches = [(index, row['event']) for index, row in enumerate(rows) if row['event']['op'] == 'action_repair_begin'
               and row['event']['task_id'] == job['task_id'] and row['event']['binding'] == failure['binding']
               and row['event']['action_receipt'] is not None]
    if len(matches) != 1 or current is None or matches[0][0] >= current:
        raise ValueError('a failed peer final requires its own repair receipt')
    _, begin = matches[0]
    receipt = begin['action_receipt']
    family = team_action_repair.action_family(db, version, receipt)
    value = family['result']['raw'][receipt['action_kind']]
    application = team_action_repair.require_application(db, version, receipt, value)['application']
    if application['kind'] in ('checkpoint', 'coordination_request'):
        actual_binding = application['binding']
    elif application['kind'] == 'ask_role':
        actual_binding = application['dispatch_binding']
    else:
        raise ValueError('peer final has an unsupported repaired action application')
    applied = next((index for index, row in enumerate(rows) if row['binding'] == actual_binding), None)
    if applied is None or applied >= current:
        raise ValueError('peer final precedes its actual repaired action application')
    return receipt


def require_repaired_action(db,version,task_id,request_binding):
    """Prove the repair actually preceding this particular final/continuation request."""
    from . import team_owner_work as owner,team_rejection as rejection
    with owner._read_snapshot(db):
        rows=team._history(db,version)
        matches=[i for i,row in enumerate(rows) if row['event']['op']=='dispatch'
            and row['event']['task_id']==task_id and row['event']['request']['binding']==request_binding]
        if len(matches)!=1:raise ValueError('repaired action has no exact later dispatch')
        index=matches[0];job=team._state(rows[:index+1])['tasks'][task_id]
        if job['kind']!='assistance':return None
        request=view(db,version,job['request_id'])
        failures=[message for message in request['messages'] if message['op']=='failure' and message['task_id']==task_id
            and any(row['event']['op']=='collect' and row['event']['task_id']==task_id
                and row['event'].get('binding')==message['binding'] for row in rows[:index])]
        if not failures:return None
        failure=failures[-1]
        receipt=_repaired_action(db,version,job,failure)
        from . import team_action_repair
        family=team_action_repair.action_family(db,version,receipt)
        return dict(receipt=deepcopy(receipt),value=deepcopy(family['result']['raw'][receipt['action_kind']]),
            application=deepcopy(family['application']),failure_message_id=failure['message_id'])


def _terminal_value(db,version,stage,origin_ticket):
    from . import team_rejection as rejection,team_assistance_repair,team_action_repair
    if stage not in ('assistance','task_action'):raise ValueError('helper terminal has no actual role family')
    family=rejection.replay(db,version,stage,origin_ticket)
    if family is None or family['status'] not in ('hold','no_progress') or family['origin']['kind']!='assistance':
        raise ValueError('helper terminal has no exact actual terminal result')
    domain=team_assistance_repair if stage=='assistance' else team_action_repair
    evidence=domain.require_base(db,version,family['origin'],current=False)
    parent=require_parent_origin(db,version,evidence['task_id'],evidence['request_binding'])
    if parent['kind']!='owner_stage':raise ValueError('owner helper terminal requires its actual owner parent')
    failure=require_failure(db,version,evidence['request_id'],evidence['task_id'],evidence['request_binding'])
    result=family['result'];claim=family['claim']
    if result['claim_binding']!=claim['binding']:raise ValueError('helper terminal result changed its actual claim')
    hold=(rejection.Hold.model_validate(result['raw']).model_dump(exclude={'hold'}) if family['status']=='hold' else None)
    errors=(rejection._errors(result['errors'],evidence=evidence,stage=stage) if family['status']=='no_progress' else None)
    value=dict(op='repair_terminal',protocol='owner_helper_terminal_v1',request_id=evidence['request_id'],
        task_id=evidence['task_id'],binding=evidence['request_binding'],parent_origin=parent,
        failure_message_id=failure['message_id'],family=dict(stage=stage,request_binding=origin_ticket),
        claim_binding=claim['binding'],result_binding=result['binding'],status=family['status'],producer=result['producer'],
        hold_opinion=hold,safe_errors=errors)
    return dict(message=value,claim=claim,result=result,source_scope={key:deepcopy(evidence[key]) for key in ('materials','source_versions')})


def publish_repair_terminal(db,version,stage,origin_ticket):
    """Same receive transaction; a known terminal informs its owner without making work."""
    from . import team_rejection as rejection
    with team._write(db):
        family=rejection.replay(db,version,stage,origin_ticket)
        if (family is None or family['status'] not in ('hold','no_progress') or family['origin']['kind']!='assistance'):
            return None
        origin=family['origin']
        parent=require_parent_origin(db,version,origin['task_id'],origin['request_binding'])
        if parent['kind']!='owner_stage':return None
        actual=_terminal_value(db,version,stage,origin_ticket);event=actual['message']
        request=view(db,version,event['request_id'])
        previous=[message for message in request['messages'] if message['op']=='repair_terminal'
            and message['family']==event['family'] and message['result_binding']==event['result_binding']]
        if previous:
            if len(previous)!=1 or {key:value for key,value in previous[0].items() if key!='message_id'}!=event:
                raise ValueError('helper terminal conflicts with its original known result')
            message_id=previous[0]['message_id']
        else:
            subject=_subject(version,event['request_id'])
            message_id=_append(db,subject,history(db,subject),event)
        job=team.status(db,version)['tasks'][event['task_id']]
        _notify_owner(db,version,job,event['request_id'],message_id)
        return message_id


def require_repair_terminal(db,version,request_id,message_id):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        request=view(db,version,request_id)
        matches=[message for message in request['messages'] if message['op']=='repair_terminal'
            and message['message_id']==message_id] if request else []
        if len(matches)!=1:raise ValueError('helper terminal has no exact consultation original')
        message=matches[0]
        actual=_terminal_value(db,version,message['family']['stage'],message['family']['request_binding'])
        if message!=dict(actual['message'],message_id=message_id):
            raise ValueError('helper terminal differs from its exact family, parent or result')
        actual['message']=deepcopy(message)
        return deepcopy(actual)


def pending_owner_terminals(db,version):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        state=team.status(db,version);result=[]
        for job in state['tasks'].values():
            if job['kind']!='assistance' or job['parent_origin']['kind']!='owner_stage':continue
            request=view(db,version,job['request_id'])
            for message in request['messages']:
                if message['op']=='repair_terminal' and message['task_id']==job['task_id']:
                    actual=require_repair_terminal(db,version,job['request_id'],message['message_id'])['message']
                    if require_terminal_resolution(db,version,job['request_id'],message['message_id']) is None:
                        result.append(actual)
        return result


def require_terminal_resolution(db,version,request_id,terminal_message_id):
    from . import team_owner_work as owner,team_stalled_review as stalled,team_stalled_work as stage
    with owner._read_snapshot(db):
        terminal=require_repair_terminal(db,version,request_id,terminal_message_id)['message']
        source=dict(stage=terminal['family']['stage'],request_binding=terminal['family']['request_binding'],
            terminal_result_binding=terminal['result_binding'],terminal_status=terminal['status'])
        rows=stalled._history(db,version,source)
        results=[row for row in rows if row['event']['op']=='owner_result']
        if not results:return None
        if len(results)!=1:raise ValueError('helper terminal has conflicting actual resolutions')
        row=results[0];_,actual=stage._result(db,version,row['event']['source_binding'],row['binding'],scope_memo={},visiting=frozenset())
        if actual['receipt']['application'] is None or actual['application'] is None:return None
        actual=stage.require_owner_review(db,version,row['event']['source_binding'],row['binding'])
        app=actual['application'];key='stop_binding' if app['kind']=='assistance_stop' else 'replacement_binding'
        controls=[message for message in view(db,version,request_id)['messages'] if message.get(key)==app['binding']]
        if len(controls)!=1 or controls[0].get('terminal_message_id')!=terminal_message_id:
            raise ValueError('helper resolution has no exact terminal control original')
        message=controls[0]
        parent=terminal['parent_origin']
        pointers=[r for r in owner.history(db,version,parent['owner_work_id']) if r['event']==dict(op='peer_message',request_id=request_id,message_id=message['message_id'])]
        if not pointers:return None
        if len(pointers)!=1:raise ValueError('helper resolution has duplicate parent notifications')
        return dict(source_binding=row['event']['source_binding'],owner_result_binding=row['binding'],
            application=deepcopy(app),control_message_id=message['message_id'])


def owner_control_projection(actual,recipient_scope):
    if actual.get('kind')!='owner_control' or set(recipient_scope)!={'materials','source_versions','input_origins'}:
        raise ValueError('owner control projection requires actual typed input scopes')
    producer=actual['producer_scope']
    if producer!=actual['proof']['input_scope'] or actual['source_scope']!=dict(materials={},source_versions={}):
        raise ValueError('owner control changed its actual producer or recipient scope')
    visible=(all(recipient_scope['materials'].get(ref)==value and recipient_scope['source_versions'].get(ref)==producer['source_versions'][ref]
                 for ref,value in producer['materials'].items())
        and all(origin in recipient_scope['input_origins'] for origin in producer['input_origins']))
    message={key:deepcopy(value) for key,value in actual['message'].items() if key not in ('source_scope','assignee_scope')}
    message.update(scope_fingerprint=seal(producer),reason_visibility='visible' if visible else 'outside_parent_scope')
    if not visible:
        decision=message['decision']
        message['decision']=(dict(action='stop_affected',affected_task_ids=decision['affected_task_ids'])
                             if decision['action']=='stop_affected' else dict(action='replace_task'))
    return dict(request_id=actual['request_id'],message_id=actual['message_id'],owner_step_binding=actual['owner_step_binding'],
        message=message,source_scope=dict(materials={},source_versions={}))


def _publish_message(db, version, state, job, request, event, dispatch_op):
    request_id = job['request_id']
    subject = _subject(version, request_id)
    message_id = _append(db, subject, history(db, subject), event)
    ref, source_binding = workspace.add_peer_source(db, state['notebook'], parent_task_id=job['parent_task_id'],
        parent_origin=job['parent_origin'],
        request_id=request_id, task_id=job['task_id'], work_id=job['work_id'], reply=event['reply'])
    if job['parent_origin']['kind']=='owner_stage':
        _notify_owner(db,version,job,request_id,message_id)
        return
    outgoing = dict(op=dispatch_op, task_id=job['parent_task_id'], request_id=request_id,
        assistance_task_id=job['task_id'], work_id=job['work_id'], ref=ref, source_binding=source_binding,
        reply=event['reply'], message_id=message_id)
    if dispatch_op == 'peer_repair_reply':
        outgoing.update(repair_binding=event['repair_binding'], repair_of_failure=event['repair_of_failure'],
                        repair_stage=event['repair_stage'])
        if event['repair_stage'] == 'task_action':
            outgoing['action_receipt'] = event['action_receipt']
    team._append(db, version, team._history(db, version), outgoing)


def _notify_owner(db,version,job,request_id,message_id):
    from . import team_owner_work as owner

    owner.record_peer_message(db,version,job['parent_origin']['owner_work_id'],request_id,message_id)


def require_owner_message(db,version,owner_work_id,request_id,message_id):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_owner_message(db,version,owner_work_id,request_id,message_id)


def _require_owner_message(db,version,owner_work_id,request_id,message_id):
    if not db.in_transaction:raise ValueError('owner message proof requires an existing database snapshot')
    """Read one actual owner-requested helper message and its entire proven input."""
    from . import team_owner_work as owner

    request = view(db,version,request_id)
    if request is None:
        raise ValueError('owner message has no actual consultation')
    origin = request['parent_origin']
    if origin['kind']!='owner_stage' or origin['owner_work_id']!=owner_work_id or request['parent_task_id'] is not None:
        raise ValueError('owner message belongs to another parent origin')
    receipt = owner.require_accepted_action(db,version,owner_work_id,origin['step_binding'])
    if (receipt['packet']['stage_origin']!=origin['stage_origin']
            or normalize_reply(receipt['raw'], receipt['packet']['materials'], receipt['packet'].get('peer_request_protocol'),progress_protocol=receipt['packet'].get('progress_protocol')) != {'ask_role':request['request']}
            or receipt['application']!=dict(kind='ask_role',binding=request['request_binding'])
            or request['parent_binding']!=origin['step_binding']
            or receipt['packet']['materials']!=request['materials']
            or receipt['packet']['source_versions']!=request['material_versions']):
        raise ValueError('owner consultation differs from its accepted step application and full scope')
    matches = [message for message in request['messages'] if message['message_id']==message_id]
    if len(matches)!=1:
        raise ValueError('owner message has no unique actual consultation row')
    actual, = matches
    if actual['op'] in ('disposition','reassignment'):
        if actual['op']=='disposition':require_disposition(db,version,request_id,message_id)
        else:require_reassignment(db,version,request_id,message_id)
        from . import team_stalled_work as stage
        proof=stage.require_owner_review(db,version,actual['source_binding'],actual['owner_result_binding'])
        if actual.get('parent_origin')!=origin:
            raise ValueError('owner control differs from its original requesting stage')
        return dict(kind='owner_control',request_id=request_id,message_id=message_id,owner_step_binding=origin['step_binding'],
            message=deepcopy(actual),source_scope=dict(materials={},source_versions={}),parent_origin=deepcopy(origin),
            producer_scope=deepcopy(proof['input_scope']),proof=proof)
    job = team.status(db,version)['tasks'][actual['task_id']]
    require_assignee(db,version,request_id,actual['task_id'],current=False)
    if job['parent_origin']!=origin:
        raise ValueError('owner message changed its actual helper parent')
    message = {key:value for key,value in actual.items() if key not in ('error','source_scope','material_scope')}
    if actual['op']=='failure':
        require_failure(db,version,request_id,actual['task_id'],actual['binding'],message_id=message_id)
        if 'protocol' in actual:
            if actual['protocol']!='owner_helper_failure_v2' or actual.get('failure_code') not in ('helper_reply_rejected','helper_transport_diagnostic'):
                raise ValueError('owner failure has no exact persisted diagnostic protocol')
            message['failure_code']=actual['failure_code']
        else:
            if set(actual)!={'op','task_id','binding','error','assignee_origin','message_id'}:
                raise ValueError('legacy owner failure changed its original protocol')
            message['failure_code']='owner_helper_repair_not_supported'
        scope = dict(materials=dict(request['materials']),source_versions=dict(request['material_versions']))
    elif actual['op']=='repair_terminal':
        terminal=require_repair_terminal(db,version,request_id,message_id)
        scope=terminal['source_scope']
    elif actual['op'] in ('answer','repair_answer'):
        if request['answer']!=actual:
            raise ValueError('owner message is not the exact effective helper answer')
        scope = answer_scope(db,version,request_id)
        notebook = workspace.view(db,team.status(db,version)['notebook'])
        sources = [row for row in history(db,workspace._subject(notebook['project']))
                   if row['event']['op']=='peer_source' and row['event']['request_id']==request_id]
        if len(sources)!=1:
            raise ValueError('owner helper reply has no unique actual peer source')
        source, = sources
        event = source['event']
        if (event['parent_origin']!=origin or event['parent_task_id'] is not None
                or event['task_id']!=actual['task_id'] or event['work_id']!=actual['work_id']
                or event['value']!=canonical(actual['reply'])):
            raise ValueError('owner helper reply differs from its real work and peer source')
        ref = 'peer:'+request_id
        message.update(ref=ref,source_binding=source['binding'])
        scope = dict(materials=dict(scope['materials'],**{ref:event['value']}),
                     source_versions=dict(scope['source_versions'],**{ref:source['binding']}))
    else:
        raise ValueError('owner helper message kind is not implemented')
    return dict(request_id=request_id,message_id=message_id,owner_step_binding=origin['step_binding'],
                message=message,source_scope=scope)


def publish_repair_answer(db, version, task_id, *, repair_binding, producer, repair_of_failure):
    with team._write(db):
        state, job, request, answer, source_scope = _answer_context(db, version, task_id)
        work = workspace.view(db, state['notebook'])['work'][job['work_id']]
        failure = next((item for item in request['messages'] if item['op'] == 'failure'
                        and item['task_id'] == task_id and item['message_id'] == repair_of_failure and item['binding'] == job['binding']), None)
        if (failure is None
                or job.get('repair_binding') != repair_binding
                or work['raw'].get('repair_binding') != repair_binding or work['raw'].get('producer') != producer):
            raise ValueError('peer repair does not identify its original failure and producing work')
        event = dict(op='repair_answer', task_id=task_id, work_id=job['work_id'], binding=job['binding'],
            assignee_origin={key:require_assignee(db,version,job['request_id'],task_id)[key] for key in ('origin_kind','origin_binding')},
            reply=answer, source_scope=source_scope, repair_binding=repair_binding,
            repair_of_failure=repair_of_failure, repair_stage='assistance', producer=producer,
            material_scope=_work_material_scope(work))
        if request['answer'] is not None:
            if {key: value for key, value in request['answer'].items() if key != 'message_id'} != event:
                raise ValueError('conflicting repaired peer answer')
            return
        _publish_message(db, version, state, job, request, event, 'peer_repair_reply')
