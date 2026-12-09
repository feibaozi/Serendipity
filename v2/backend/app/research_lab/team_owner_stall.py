"""A stalled owner's concrete matter, in that owner's existing step journal."""
from copy import deepcopy
from datetime import datetime, timezone
from typing import Literal

from pydantic import Field, model_validator

from .planning import Contract, canonical, seal
from .team_dispatch import TaskDueWait, TaskPeerWait


class OwnerKnown(Contract):
    text: str = Field(min_length=1,pattern=r'\S')
    refs: list[str]


class OwnerUserNeed(Contract):
    kind: Literal['intent','material','permission']
    question: str = Field(min_length=1,pattern=r'\S')
    decision_use: str = Field(min_length=1,pattern=r'\S')


class OwnerDisposition(Contract):
    action: Literal['pause','exit_brief']
    reason: str = Field(min_length=1,pattern=r'\S')
    known: list[OwnerKnown]
    gaps: list[str] = Field(min_length=1)
    attempted_steps: list[str] = Field(min_length=1)
    reopen_when: str = Field(min_length=1,pattern=r'\S')
    wait_for: TaskDueWait | TaskPeerWait | None = None
    user_need: OwnerUserNeed | None = None

    @model_validator(mode='after')
    def distinct(self):
        if len(self.attempted_steps)!=len(set(self.attempted_steps)) or any(not value.strip() for value in self.gaps):
            raise ValueError('owner disposition needs actual distinct attempts and concrete gaps')
        if any(len(item.refs)!=len(set(item.refs)) for item in self.known):
            raise ValueError('owner disposition known references must be distinct')
        return self


class OwnerStallAction(Contract):
    stall_disposition: OwnerDisposition


def _owner():
    from . import team_owner_work
    return team_owner_work


def _latest(state):
    return next((step for step in reversed(state['steps']) if step['status'] in ('accepted','rejected','no_progress')
                 and step.get('result_binding')),None)


def _basis(value):
    if not isinstance(value,dict) or set(value) not in ({'proposals','messages','works','due'},
            {'proposals','messages','works','due','capabilities'}):
        raise ValueError('owner stall requires exact typed basis')
    shapes=dict(proposals={'step_binding','result_binding','output_kind','application_binding','content_fingerprint'},
        messages={'request_id','message_id'},works={'task_id','work_id','completion_binding'},
        due={'step_binding','result_binding','wait_for'})
    for kind,keys in shapes.items():
        items=value[kind]
        if not isinstance(items,list) or any(not isinstance(item,dict) or set(item)!=keys for item in items):
            raise ValueError('owner stall basis has an unknown item shape')
        if len({canonical(item) for item in items})!=len(items):
            raise ValueError('owner stall basis contains duplicate actual identities')
    if 'capabilities' in value:
        facts=value['capabilities']
        if (not isinstance(facts,list) or len({canonical(item) for item in facts})!=len(facts)
                or any(not isinstance(item,dict) or item.get('kind') not in ('owner_contract_capability','role_tool_capability') for item in facts)):
            raise ValueError('owner stall capability basis requires actual distinct declarations')
    return deepcopy(value)


def replay_event(state,row):
    """Pure fact fold. It deliberately never reads the owner or the database."""
    event=row['event'];op=event['op'];matter=state.get('stall')
    if op=='stall_open':
        source=event['source'];last=_latest(state)
        if (set(event)!={'op','case_id','source'} or set(source)!={'owner_work_id','step_binding','result_binding'}
                or source['owner_work_id']!=state['owner_work_id'] or last is None or last['status']!='no_progress'
                or source['step_binding']!=last['packet']['binding'] or source['result_binding']!=last['result_binding']
                or event['case_id']!=seal([state['version'],state['owner_work_id'],source['result_binding']])
                or matter is not None):
            raise ValueError('stall source is not this owner actual unresolved no-progress result')
        state['stall']=dict(case_id=event['case_id'],source=deepcopy(source),open=deepcopy(row),reads=[],dispositions=[])
        return
    if matter is None or event.get('case_id')!=matter['case_id']:
        raise ValueError('stall event has no actual open owner matter')
    if op=='stall_read':
        last=_latest(state)
        if (set(event)!={'op','case_id','read_from','basis','basis_binding'} or last is None
                or event['read_from']!=dict(step_binding=last['packet']['binding'],result_binding=last['result_binding'],
                    status=last['status'],safe_errors=deepcopy(last.get('safe_errors')))
                or event['basis_binding']!=seal(_basis(event['basis']))):
            raise ValueError('stall read has no exact immediate known result and typed basis')
        matter['reads'].append(deepcopy(row))
    elif op=='stall_disposition':
        last=_latest(state)
        if (set(event)!={'op','case_id','step_binding','owner_result_binding','value','consumed_basis'} or last is None
                or last['status']!='accepted' or last['receipt']['output_kind']!='stall_disposition'
                or last['packet']['binding']!=event['step_binding'] or last['result_binding']!=event['owner_result_binding']
                or last['receipt']['value']!=event['value'] or event['consumed_basis']!=_basis(event['consumed_basis'])):
            raise ValueError('stall disposition differs from its actual accepted owner output')
        matter['dispositions'].append(deepcopy(row))
    else:
        raise ValueError('unknown owner stall journal event')


def _at(db,version,owner_id,before_step=None,*,before_row=None):
    owner=_owner();full=owner.replay(db,version,owner_id)
    if full is None:
        raise ValueError('owner stall has no actual owner episode')
    rows=owner.history(db,version,owner_id)
    if before_step is not None:
        matches=[index for index,row in enumerate(rows) if row['event']['op']=='claim' and row['event']['packet']['binding']==before_step]
        if len(matches)!=1:
            raise ValueError('owner stall has no exact historical step prefix')
        rows=rows[:matches[0]]
    if before_row is not None:
        matches=[index for index,row in enumerate(rows) if row['binding']==before_row]
        if len(matches)!=1:
            raise ValueError('owner stall has no exact journal event prefix')
        rows=rows[:matches[0]]
    by_step={step['packet']['binding']:step for step in full['steps']}
    state=dict(full,stall=None,steps=[],peer_messages=[],claim=None,state='ready')
    for row in rows:
        e=row['event'];op=e['op']
        if op=='claim':
            step=deepcopy(by_step[e['packet']['binding']])
            step.update(status='claimed',receipt=None,raw=None,result_binding=None,safe_errors=None)
            state['steps'].append(step);state.update(state='claimed',claim=step['packet'])
        elif op=='result':
            original=by_step[e['step_binding']]
            state['steps'][-1]=deepcopy(original)
            if state['steps'][-1]['receipt']:
                state['steps'][-1]['receipt']['application']=None
            state['state']='applying' if original['status']=='accepted' else original['status']
        elif op=='application':
            state['steps'][-1]['receipt']['application']=deepcopy(e['application'])
            state['state']=owner._state_after_result(state['steps'][-1])
        elif op=='peer_message':
            state['peer_messages'].append(dict(request_id=e['request_id'],message_id=e['message_id']))
        elif op in ('stall_open','stall_read','stall_disposition'):
            replay_event(state,row)
    return state,rows


def _known(db,version,owner_id,step_binding,result_binding):
    value=_owner().require_known_result(db,version,owner_id,step_binding)
    if value['result_binding']!=result_binding:
        raise ValueError('stall input differs from its exact owner known result')
    return value


def _proposals(state):
    result=[];seen=set()
    for step in state['steps']:
        receipt=step.get('receipt')
        if step['status']!='accepted' or receipt is None or receipt['application'] is None or receipt['output_kind'] not in ('task_progress','ask_role'):
            continue
        fingerprint=seal([receipt['output_kind'],receipt['value']])
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        result.append(dict(step_binding=receipt['step_binding'],result_binding=receipt['result_binding'],output_kind=receipt['output_kind'],
            application_binding=receipt['application']['binding'],content_fingerprint=fingerprint))
    return result


def _works(db,version,state,*,packet=None):
    from . import team_consultation as peer,team_peer_update_review as review
    owner=_owner();business=packet['current_business_request'] if packet else None
    if business is None:
        stage=state['stage_origin']['stage']
        if stage=='summary':
            from . import team_dispatch_summary as summary,team_summary_work
            facts=summary.facts(db,version)
            items=team_summary_work.returned_work_facts(db,version,facts['evidence'])
        elif stage=='coordination':
            business=owner._business_request(db,version,state['stage_origin'])
            items=owner.related_work_facts(db,version,business)
        else:
            last=_latest(state);business=last['packet']['current_business_request'] if last else None
            items=[]
    else:
        items=[]
    if business is not None:
        stage=business['stage']
        if stage=='summary':
            from . import team_summary_work
            items=team_summary_work.returned_work_facts(db,version,business['evidence'])
        elif stage=='coordination':
            items=owner.related_work_facts(db,version,business)
        elif stage=='peer_update_review':
            ids=[business['source']['old_work_id']]+([business['new_work_id']] if business['new_work_id'] else [])
            items=[dict(task_id=business['source']['task_id'],work_id=wid,
                completion_binding=review.work_record(db,version,business['source']['task_id'],wid)['completion']['binding']) for wid in ids]
    result=[{key:item[key] for key in ('task_id','work_id','completion_binding')} for item in items]
    pointers=packet['peer_messages'] if packet else state['peer_messages']
    for pointer in pointers:
        rid=pointer['request_id'];mid=pointer['message_id']
        actual=peer.require_owner_message(db,version,state['owner_work_id'],rid,mid)
        message=actual['message']
        if message.get('work_id') is not None:
            task_id=message['task_id'];work_id=message['work_id']
            completion=review.work_record(db,version,task_id,work_id)['completion']['binding']
            item=dict(task_id=task_id,work_id=work_id,completion_binding=completion)
            if item not in result:
                result.append(item)
    return result


def _due(state):
    result=[]
    applied=[step for step in state['steps'] if step.get('receipt') is not None and step['receipt']['application'] is not None]
    for step in applied[-1:]:
        receipt=step.get('receipt')
        if receipt is None or receipt['application'] is None:
            continue
        value=receipt['value'] if receipt['output_kind'] in ('task_progress','stall_disposition') else receipt['value'].get('continuation') if receipt['output_kind']=='ask_role' else None
        waiting=value.get('wait_for') if value else None
        if waiting is not None and waiting['kind']=='due' and datetime.now(timezone.utc)>=datetime.fromisoformat(waiting['at'].replace('Z','+00:00')):
            result.append(dict(step_binding=receipt['step_binding'],result_binding=receipt['result_binding'],wait_for=waiting))
    return result


def _capabilities(db,version,state,packet=None):
    last=_latest(state)
    if last is None or state['stage_origin']['stage']!='summary':return []
    from . import team_summary_work as adapter,team_dispatch_summary as summary
    old=last['packet']
    evidence=packet['current_business_request']['evidence'] if packet else summary.facts(db,version)['evidence']
    target=packet['current_business_request'] if packet else None
    result=[]
    contract=adapter.contract_capability(old['current_business_request'],evidence,target=target)
    if contract is not None:result.append(contract)
    tools=adapter.platform_capability_change(old,packet.get('platform_capabilities') if packet else adapter.platform_capabilities(db,old['materials']))
    if tools is not None:result.append(tools)
    return result


def _all_basis(db,version,state,*,packet=None):
    due=_due(state)
    if packet and packet.get('stall_context') is not None:
        for item in packet['stall_context']['basis']['due']:
            if not any(canonical(item['wait_for'])==canonical(existing['wait_for']) for existing in due):
                due.append(deepcopy(item))
    value=dict(proposals=_proposals(state),messages=[dict(request_id=item['request_id'],message_id=item['message_id'])
        for item in (packet['peer_messages'] if packet else state['peer_messages'])],works=_works(db,version,state,packet=packet),due=due)
    # Original four-field reads remain exact originals. New writes always declare
    # the platform capability basis, including an empty list when unchanged.
    if packet is None or 'capabilities' in (packet.get('stall_context') or {}).get('basis',{}):
        value['capabilities']=_capabilities(db,version,state,packet)
    return value


def _read_from(step):
    return dict(step_binding=step['packet']['binding'],result_binding=step['result_binding'],status=step['status'],safe_errors=deepcopy(step.get('safe_errors')))


def candidate(db,version,state):
    if state is None or state['state'] not in ('no_progress','paused') or not state['steps']:
        return None
    last=_latest(state)
    if last is None:
        return None
    return _candidate_basis(db,version,state,_all_basis(db,version,state))


def _candidate_basis(db,version,state,basis):
    if state['state'] not in ('no_progress','paused'):
        return None
    last=_latest(state);matter=state.get('stall')
    if matter is None:
        if last['status']!='no_progress':
            return None
        source=dict(owner_work_id=state['owner_work_id'],step_binding=last['packet']['binding'],result_binding=last['result_binding'])
        known=_known(db,version,state['owner_work_id'],source['step_binding'],source['result_binding'])
        if known['status']!='no_progress':
            raise ValueError('owner stall source is not an actual no-progress result')
        return dict(case_id=seal([version,state['owner_work_id'],source['result_binding']]),source=source,
                    basis=basis,read_from=_read_from(last))
    if not matter['reads']:
        return dict(case_id=matter['case_id'],source=deepcopy(matter['source']),basis=basis,read_from=_read_from(last))
    baseline=matter['reads'][-1]['event']['basis'] if matter['reads'] else {kind:[] for kind in basis}
    if state['state']=='paused' and matter['dispositions']:
        baseline=matter['dispositions'][-1]['event']['consumed_basis']
    proposals={item['content_fingerprint'] for item in baseline['proposals']}
    prior_messages={(item['request_id'],item['message_id']) for item in last['packet']['peer_messages']}
    prior_works={canonical(item) for item in _works(db,version,state,packet=last['packet'])}
    if state['state']=='paused':
        prior_messages={(item['request_id'],item['message_id']) for item in baseline['messages']}
        prior_works={canonical(item) for item in baseline['works']}
    seen_due={canonical(item['wait_for']) for item in baseline['due']}
    fresh=(any(item['content_fingerprint'] not in proposals for item in basis['proposals'])
        or any((item['request_id'],item['message_id']) not in prior_messages for item in basis['messages'])
        or any(canonical(item) not in prior_works for item in basis['works'])
        or any(canonical(item['wait_for']) not in seen_due for item in basis['due'])
        or any(canonical(item) not in {canonical(prior) for prior in baseline.get('capabilities',[])}
               for item in basis.get('capabilities',[])))
    if not fresh:
        return None
    return dict(case_id=matter['case_id'],source=deepcopy(matter['source']),basis=basis,read_from=_read_from(last))


def prepare_context(db,version,state):
    owner=_owner()
    if state['state']=='claimed':
        return deepcopy(state['claim'].get('stall_context'))
    choice=candidate(db,version,state)
    if choice is not None:
        if state.get('stall') is None:
            owner._append(db,version,state['owner_work_id'],dict(op='stall_open',case_id=choice['case_id'],source=choice['source']))
        binding=owner._append(db,version,state['owner_work_id'],dict(op='stall_read',case_id=choice['case_id'],
            read_from=choice['read_from'],basis=choice['basis'],basis_binding=seal(choice['basis'])))
        # Only this concrete prepare path may construct the not-yet-claimed read.
        fresh,_=_at(db,version,state['owner_work_id'])
        read=next(row for row in fresh['stall']['reads'] if row['binding']==binding)
        return _build_context(db,version,fresh,read)
    return context_for_step(db,version,state['owner_work_id'])


def require_stall(db,version,owner_id,case_id,before_step=None):
    with _owner()._read_snapshot(db):
        return _require_stall(db,version,owner_id,case_id,before_step,scope_memo={},visiting=frozenset())


def _require_stall(db,version,owner_id,case_id,before_step=None,*,scope_memo,visiting):
    state,_=_at(db,version,owner_id,before_step)
    matter=state.get('stall')
    if matter is None or matter['case_id']!=case_id:
        raise ValueError('owner has no actual stall matter at this step prefix')
    source=matter['source']
    known=_known(db,version,owner_id,source['step_binding'],source['result_binding'])
    if known['status']!='no_progress':
        raise ValueError('owner stall root is not its actual known no-progress source')
    for row in matter['reads']:
        pointer=row['event']['read_from']
        value=_known(db,version,owner_id,pointer['step_binding'],pointer['result_binding'])
        if pointer['status']!=value['status'] or pointer['safe_errors']!=value['safe_errors']:
            raise ValueError('stall read changed its exact actual known result')
        prefix,_=_at(db,version,owner_id,before_row=row['binding'])
        following=[step for step in _owner().replay(db,version,owner_id)['steps']
                   if step['packet'].get('stall_context',{}).get('read_binding')==row['binding']]
        if not following:
            raise ValueError('committed stall read has no actual following owner claim')
        packet=following[0]['packet']
        owner=_owner()
        owner._require_business_request(db,version,packet['stage_origin'],packet['current_business_request'],current=False,
                                       scope_memo=scope_memo,visiting=visiting)
        expected=_all_basis(db,version,prefix,packet=packet)
        saved=row['event']['basis']
        if any(saved[key]!=expected[key] for key in ('proposals','messages','works')) or any(item not in expected['due'] for item in saved['due']):
            raise ValueError('stall read basis differs from its actual proposal and fact prefix')
        if saved.get('capabilities',[])!=expected.get('capabilities',[]):
            raise ValueError('stall capability differs from the actual frozen owner output and tool contracts')
        expected['due']=deepcopy(saved['due'])
        selected=_candidate_basis(db,version,prefix,expected)
        if (selected is None or selected['case_id']!=matter['case_id'] or selected['source']!=matter['source']
                or selected['read_from']!=row['event']['read_from']):
            raise ValueError('stall read has no new unconsumed real basis')
    return dict(source=deepcopy(source),open=deepcopy(matter['open']),reads=deepcopy(matter['reads']),
                disposition=deepcopy(matter['dispositions'][-1]) if matter['dispositions'] else None)


def context_for_step(db,version,owner_id,before_step=None):
    owner=_owner()
    with owner._read_snapshot(db):
        return _context_for_step(db,version,owner_id,before_step,scope_memo={},visiting=frozenset())


def _context_for_step(db,version,owner_id,before_step=None,*,scope_memo,visiting):
    if not db.in_transaction:
        raise ValueError('stall context proof requires an existing database snapshot')
    state,_=_at(db,version,owner_id,before_step)
    matter=state.get('stall')
    if matter is None or not matter['reads']:
        return None
    actual=_require_stall(db,version,owner_id,matter['case_id'],before_step,scope_memo=scope_memo,visiting=visiting)
    read=actual['reads'][-1]
    return _build_context(db,version,state,read)


def _build_context(db,version,state,read):
    owner_id=state['owner_work_id'];matter=state['stall']
    known_steps=[];requests=[]
    from . import team_consultation as peer
    for step in state['steps']:
        if step['status'] not in ('accepted','rejected','no_progress') or not step['result_binding']:
            continue
        receipt=step.get('receipt')
        known_steps.append(dict(step_binding=step['packet']['binding'],result_binding=step['result_binding'],
            status=step['status'],output_kind=receipt['output_kind'] if receipt else None))
        if receipt is not None and receipt['application'] is not None and receipt['output_kind']=='ask_role':
            rid=seal([version,dict(kind='owner_stage',owner_work_id=owner_id,step_binding=receipt['step_binding'],
                stage_origin=state['stage_origin']),receipt['value']])
            request=peer.view(db,version,rid)
            if request is None or request['request_binding']!=receipt['application']['binding']:
                raise ValueError('stall wait request has no actual accepted AskRole application')
            requests.append(dict(request_id=rid,owner_step_binding=receipt['step_binding'],
                                 role=receipt['value']['role'],question=receipt['value']['question']))
    previous=matter['dispositions'][-1] if matter['dispositions'] else None
    context=dict(case_id=matter['case_id'],source=deepcopy(matter['source']),read_binding=read['binding'],
        read_from=deepcopy(read['event']['read_from']),basis=deepcopy(read['event']['basis']),basis_binding=read['event']['basis_binding'],
        known_steps=known_steps,wait_requests=requests,
        previous_disposition=(dict(step_binding=previous['event']['step_binding'],result_binding=previous['event']['owner_result_binding'],
                                  value=deepcopy(previous['event']['value'])) if previous else None))
    return context


def require_context(db,version,packet):
    with _owner()._read_snapshot(db):
        return _require_context(db,version,packet,scope_memo={},visiting=frozenset())


def _require_context(db,version,packet,*,scope_memo,visiting):
    actual=_context_for_step(db,version,packet['owner_work_id'],packet['binding'],scope_memo=scope_memo,visiting=visiting)
    if actual is None:
        if 'stall_context' in packet:
            raise ValueError('ordinary historical owner step cannot acquire an empty stall context')
    elif packet.get('stall_context')!=actual:
        raise ValueError('owner stall context differs from its actual step prefix')
    return actual


def input_scope(db,version,context,*,scope_memo,visiting):
    owner=_owner();source=context['source'];owner_id=source['owner_work_id']
    key=('owner_stall',version,owner_id,context['read_binding'])
    if key in visiting:
        raise ValueError('cyclic owner stall input ancestry')
    visiting=visiting|{key}
    values={};versions={}
    def merge(scope):
        for ref,value in scope['materials'].items():
            if ref in values and (values[ref]!=value or versions[ref]!=scope['source_versions'][ref]):
                raise ValueError('stall inputs conflict across their full actual source scopes')
            values[ref]=value;versions[ref]=scope['source_versions'][ref]
    pointers=[dict(step_binding=source['step_binding'],result_binding=source['result_binding']),context['read_from'],*context['basis']['proposals']]
    seen=set()
    for pointer in pointers:
        identity=(pointer['step_binding'],pointer['result_binding'])
        if identity in seen:
            continue
        seen.add(identity)
        known=_known(db,version,owner_id,*identity)
        merge(owner._require_input_scope(db,version,known['packet'],memo=scope_memo,visiting=visiting))
    from . import team_consultation as peer,team_peer_update_review as review
    for message in context['basis']['messages']:
        merge(peer.require_owner_message(db,version,owner_id,message['request_id'],message['message_id'])['source_scope'])
    for fact in context['basis']['works']:
        actual=review.work_record(db,version,fact['task_id'],fact['work_id'])
        if actual['completion']['binding']!=fact['completion_binding']:
            raise ValueError('stall related work differs from its actual completion')
        merge(review.work_scope(db,version,fact['work_id']))
    return dict(materials=values,source_versions=versions)


def parse_disposition(packet,raw):
    context=packet.get('stall_context')
    if context is None:
        raise ValueError('owner disposition requires an actual stall context')
    value=OwnerStallAction.model_validate(raw).model_dump()['stall_disposition']
    if any(set(item['refs'])-set(packet['materials']) for item in value['known']):
        raise ValueError('owner disposition cites outside its actual complete input')
    allowed={item['step_binding'] for item in context['known_steps']}
    if set(value['attempted_steps'])-allowed:
        raise ValueError('owner disposition attempts must be actual known steps of this owner')
    waiting=value['wait_for']
    if waiting is not None and waiting['kind']=='peer' and waiting['request_id'] not in {item['request_id'] for item in context['wait_requests']}:
        raise ValueError('owner disposition can wait only on an actual own helper request')
    return value


def disposition_schema(context,materials):
    if context is None:
        raise ValueError('ordinary owner schema cannot expose a stall disposition')
    schema=OwnerStallAction.model_json_schema()
    schema['$defs']['OwnerKnown']['properties']['refs']['items']=dict(type='string',enum=sorted(materials))
    schema['$defs']['OwnerDisposition']['properties']['attempted_steps']['items']=dict(type='string',enum=[item['step_binding'] for item in context['known_steps']])
    schema['$defs']['TaskPeerWait']['properties']['request_id']['enum']=[item['request_id'] for item in context['wait_requests']]
    return schema


def _disposition(db,version,owner_id,step_binding,*,scope_memo,visiting):
    owner=_owner();receipt=owner.require_result(db,version,owner_id,step_binding)
    state=owner.replay(db,version,owner_id)
    packet=next(step['packet'] for step in state['steps'] if step['packet']['binding']==step_binding)
    context=_require_context(db,version,packet,scope_memo=scope_memo,visiting=visiting)
    if context is None or receipt['output_kind']!='stall_disposition':
        raise ValueError('stall disposition has no actual accepted typed owner output')
    value=parse_disposition(packet,dict(stall_disposition=receipt['value']))
    rows=[row for row in owner.history(db,version,owner_id) if row['event']['op']=='stall_disposition' and row['event']['step_binding']==step_binding]
    if len(rows)!=1:
        raise ValueError('owner disposition has no exact actual application target')
    row,=rows
    prefix,_=_at(db,version,owner_id,step_binding)
    consumed=_all_basis(db,version,prefix,packet=packet)
    expected=dict(op='stall_disposition',case_id=context['case_id'],step_binding=step_binding,
        owner_result_binding=receipt['result_binding'],value=value,consumed_basis=consumed)
    if row['event']!=expected:
        raise ValueError('owner disposition differs from its actual producing packet and seen basis')
    scope=owner._require_input_scope(db,version,packet,memo=scope_memo,visiting=visiting)
    return dict(row=row,receipt=receipt,scope=scope)


def apply_disposition(db,version,owner_receipt):
    owner=_owner()
    from . import team_dispatch as team
    with team._write(db):
        state=owner.replay(db,version,owner_receipt['owner_work_id'])
        packet=next(step['packet'] for step in state['steps'] if step['packet']['binding']==owner_receipt['step_binding'])
        receipt=owner.require_result(db,version,owner_receipt['owner_work_id'],owner_receipt['step_binding'])
        if receipt!=owner_receipt or receipt['application'] is not None or state['state']!='applying':
            raise ValueError('owner pause must apply its exact current accepted result')
        context=require_context(db,version,packet)
        value=parse_disposition(packet,dict(stall_disposition=receipt['value']))
        prefix,_=_at(db,version,state['owner_work_id'],packet['binding'])
        event=dict(op='stall_disposition',case_id=context['case_id'],step_binding=receipt['step_binding'],
            owner_result_binding=receipt['result_binding'],value=value,consumed_basis=_all_basis(db,version,prefix,packet=packet))
        return owner._append(db,version,state['owner_work_id'],event)


def require_application_target(db,version,receipt,binding):
    owner=_owner()
    actual=_disposition(db,version,receipt['owner_work_id'],receipt['step_binding'],scope_memo={},visiting=frozenset())
    state=owner.replay(db,version,receipt['owner_work_id'])
    if (actual['row']['binding']!=binding or actual['receipt']!=receipt or receipt['application'] is not None
            or state['state']!='applying' or state['claim']['binding']!=receipt['step_binding']):
        raise ValueError('owner disposition target is not this actual current applying result')
    return actual['row']


def require_disposition(db,version,owner_id,step_binding):
    with _owner()._read_snapshot(db):
        return _require_disposition(db,version,owner_id,step_binding,scope_memo={},visiting=frozenset())


def _require_disposition(db,version,owner_id,step_binding,*,scope_memo,visiting):
    actual=_disposition(db,version,owner_id,step_binding,scope_memo=scope_memo,visiting=visiting)
    if actual['receipt']['application']!=dict(kind='stall_disposition',binding=actual['row']['binding']):
        raise ValueError('owner disposition is not fully applied')
    return actual


def safe_errors(packet,raw,error):
    from pydantic import ValidationError
    fields={'stall_disposition','action','reason','known','text','refs','gaps','attempted_steps','reopen_when','wait_for','kind','at','purpose','request_id','user_need','question','decision_use'}
    if isinstance(error,ValidationError):
        issues=[]
        for item in error.errors():
            path=[part if isinstance(part,int) or part in fields else 'unknown_field' for part in item['loc']]
            issues.append(dict(path=path,rule='schema_validation'))
        return issues
    return [dict(path=['stall_disposition'],rule='stall_disposition_contract')]


def signature(packet,value,errors):
    if not isinstance(value,dict):
        return dict(invalid_type=type(value).__name__,issues=errors['issues'])
    context=packet.get('stall_context') or {}
    allowed={item['step_binding'] for item in context.get('known_steps',[])}
    wait=value.get('wait_for')
    waits={item['request_id'] for item in context.get('wait_requests',[])}
    projected=None
    if isinstance(wait,dict) and wait.get('kind')=='peer':
        request_id=wait.get('request_id')
        projected=dict(kind='peer',request_id=request_id if isinstance(request_id,str) and request_id in waits else '<invalid>')
    elif isinstance(wait,dict) and wait.get('kind')=='due':
        try:
            stamp=TaskDueWait.model_validate(wait).at
        except (ValueError,TypeError):
            stamp='<invalid>'
        projected=dict(kind='due',at=stamp)
    return dict(action=value.get('action') if value.get('action') in ('pause','exit_brief') else '<invalid>',
        attempted_steps=sorted({item for item in value.get('attempted_steps',[]) if isinstance(item,str) and item in allowed}) if isinstance(value.get('attempted_steps'),list) else [],
        known_refs=sorted({ref for item in value.get('known',[]) if isinstance(item,dict) and isinstance(item.get('refs'),list)
                           for ref in item['refs'] if isinstance(ref,str) and ref in packet['materials']}) if isinstance(value.get('known'),list) else [],
        wait_for=projected,user_need_kind=value.get('user_need',{}).get('kind') if isinstance(value.get('user_need'),dict) else None,issues=errors['issues'])


