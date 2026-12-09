"""Persistent specialist-stall owner episodes and actual per-step task graphs."""
from copy import deepcopy

from . import team_stalled_review as review, team_dispatch as team, team_rejection as rejection
from .planning import seal,canonical


def require_origin(db, version, origin, activation=None):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_origin(db,version,origin,activation,scope_memo={},visiting=frozenset())


def _require_origin(db,version,origin,activation=None,*,scope_memo,visiting):
    from . import team_owner_work as owner
    if not db.in_transaction:
        raise ValueError('stalled origin proof requires an existing database snapshot')
    if not isinstance(origin,dict) or set(origin)!={'stage','request_binding'} or origin['stage']!='stalled_review':
        raise ValueError('stalled owner has no exact episode origin')
    if activation is None:
        records=[record for record in owner.records(db,version) if record['stage_origin']==origin]
        if len(records)!=1:
            raise ValueError('stalled owner has no unique saved activation')
        activation=records[0]['activation']
    if set(activation)!={'stage','source_binding'} or activation['stage']!='stalled_review':
        raise ValueError('stalled owner has no exact actual source activation')
    row=review._require_owner_source(db,version,activation['source_binding'],memo=scope_memo,visiting=visiting)
    if row['event']['episode_binding']!=origin['request_binding']:
        raise ValueError('stalled owner episode differs from its actual snapshot')
    return row


def select_episode(db,version,project,source,*,legacy_debt):
    from . import team_owner_work as owner
    for record in owner.records(db,version):
        if record['stage_origin']['stage']=='stalled_review' and record['project']==project:
            row=require_origin(db,version,record['stage_origin'],record['activation'])
            if row['event']['packet']['source']==source:
                if record['state']=='completed':return None
                return {key:deepcopy(record[key]) for key in ('stage_origin','activation','owner_work_id')}
    row=review.capture_owner_source(db,version,source,project,legacy_debt=legacy_debt)
    origin=dict(stage='stalled_review',request_binding=row['event']['episode_binding'])
    return dict(stage_origin=origin,activation=dict(stage='stalled_review',source_binding=row['binding']),owner_work_id=seal([project,version,origin]))


def business_request(db, version, origin):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        memo={}
        row=_require_origin(db,version,origin,scope_memo=memo,visiting=frozenset())
        return _business(db,version,row,scope_memo=memo,visiting=frozenset())


def _business(db,version,row,*,packet=None,scope_memo,visiting):
    origin=row['event']['packet']
    if packet is None:
        body=review._owner_body(db,version,origin['source'],origin['project'],legacy_debt=row['event']['legacy_debt'],scope_memo=scope_memo,visiting=visiting)
    else:
        body=review._owner_body(db,version,origin['source'],origin['project'],dispatch_binding=packet['dispatch_binding'],workspace_binding=packet['workspace_binding'],legacy_debt=row['event']['legacy_debt'],scope_memo=scope_memo,visiting=visiting)
    from . import team_owner_work as owner
    frozen=owner.frozen_business_contract(db,version,dict(stage='stalled_review',request_binding=row['event']['episode_binding']),
        origin['project'],source_binding=row['binding'],source_packet=body)
    if frozen is not None:body.update(frozen)
    body.update(stage='stalled_review',review_version=version,episode_binding=row['event']['episode_binding'],source_binding=row['binding'],legacy_debt=deepcopy(row['event']['legacy_debt']))
    return dict(body,binding=seal(body))


def require_business_request(db, version, origin, packet, *, current):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_business_request(db,version,origin,packet,current=current,scope_memo={},visiting=frozenset())


def _require_business_request(db,version,origin,packet,*,current,scope_memo,visiting):
    if not db.in_transaction:
        raise ValueError('stalled business proof requires an existing database snapshot')
    row=_require_origin(db,version,origin,scope_memo=scope_memo,visiting=visiting)
    actual=_business(db,version,row,packet=packet,scope_memo=scope_memo,visiting=visiting)
    if packet!=actual:
        raise ValueError('stalled business differs from its exact actual source snapshot')
    if current:
        review._require_editable(db,version,packet,review._family(db,version,packet['source']))
        notebook=team.ws.view(db,team.status(db,version)['notebook'])
        if any(notebook['sources'].get(ref)!=value or notebook['source_versions'].get(ref)!=packet['source_versions'][ref] for ref,value in packet['materials'].items()):
            raise ValueError('stalled owner input source changed')
    return actual


def require_decision(db, version, origin, packet, raw):
    from . import team_owner_work as owner
    base=require_business_request(db,version,origin,packet['current_business_request'],current=True)
    scope=owner.require_input_scope(db,version,packet)
    return review.require_decision(dict(base,materials=scope['materials'],source_versions=scope['source_versions']),raw)


def _result(db, version, source_binding, result_binding, *, scope_memo, visiting):
    from . import team_owner_work as owner
    if not db.in_transaction:
        raise ValueError('stalled result proof requires an existing database snapshot')
    key=('stalled_result',version,source_binding,result_binding)
    if key in visiting:
        raise ValueError('cyclic stalled result ancestry')
    source=review._require_owner_source(db,version,source_binding,memo=scope_memo,visiting=visiting)
    rows=review._history(db,version,source['event']['packet']['source'])
    matches=[row for row in rows if row['binding']==result_binding and row['event']['op']=='owner_result']
    if len(matches)!=1:
        raise ValueError('stalled business has no exact owner result')
    row,=matches; event=row['event']
    if key in scope_memo:
        original,value=scope_memo[key]
        if original!=row:
            raise ValueError('cached stalled result differs from its exact persisted original')
        if owner.require_result(db,version,event['owner_work_id'],event['owner_step_binding'])!=value['receipt']:
            raise ValueError('cached stalled result lost its exact owner receipt')
        return deepcopy(original),deepcopy(value)
    visiting=visiting|{key}
    receipt=owner.require_result(db,version,event['owner_work_id'],event['owner_step_binding'])
    state=owner.replay(db,version,event['owner_work_id'])
    packet=next(item['packet'] for item in state['steps'] if item['packet']['binding']==event['owner_step_binding'])
    owner._require_step(db,version,packet,current=False,scope_memo=scope_memo,visiting=visiting)
    scope=owner._require_input_scope(db,version,packet,memo=scope_memo,visiting=visiting)
    base=_require_business_request(db,version,packet['stage_origin'],packet['current_business_request'],current=False,scope_memo=scope_memo,visiting=visiting)
    decision=review.require_decision(dict(base,materials=scope['materials'],source_versions=scope['source_versions']),receipt['value'])
    expected=dict(op='owner_result',episode_binding=source['event']['episode_binding'],source_binding=source_binding,
        owner_work_id=receipt['owner_work_id'],owner_step_binding=receipt['step_binding'],owner_result_binding=receipt['result_binding'],
        decision=decision,producer=receipt['producer'],input_scope_fingerprint=seal(scope))
    if (event!=expected or receipt['output_kind']!='business_decision'
            or packet['activation']['source_binding']!=source_binding):
        raise ValueError('stalled result differs from its actual accepted owner and complete input')
    applications=[r['event']['application'] for r in rows if r['event']['op']=='owner_application'
                  and r['event']['owner_result_binding']==result_binding]
    if len(applications)>1:
        raise ValueError('stalled owner result has duplicate business applications')
    value=dict(source_snapshot=source,receipt=receipt,decision=decision,producer=receipt['producer'],input_scope=scope,
        result_binding=result_binding,application=applications[0] if applications else None,effective_origin='owner_work')
    if receipt['application']==dict(kind='business_decision',binding=result_binding):
        scope_memo[key]=(deepcopy(row),deepcopy(value))
    return row,value


def require_application_target(db, version, owner_receipt, peer_result_binding):
    source_binding=next((row['event']['source_binding'] for source in review._owner_sources(db,version)
        for row in review._history(db,version,source['event']['packet']['source'])
        if row['binding']==peer_result_binding and row['event']['op']=='owner_result'),None)
    if source_binding is None:
        raise ValueError('stalled application target is not an actual owner result')
    row,value=_result(db,version,source_binding,peer_result_binding,scope_memo={},visiting=frozenset())
    receipt=value['receipt']
    from . import team_owner_work as owner
    state=owner.replay(db,version,receipt['owner_work_id'])
    if (receipt!=owner_receipt or receipt['application'] is not None or state['state']!='applying'
            or state['claim']['binding']!=receipt['step_binding']):
        raise ValueError('stalled application target is not the exact current applying owner')
    _require_dispatch_application(db,version,value,scope_memo={},visiting=frozenset())
    return row


def _require_dispatch_application(db,version,value,*,scope_memo,visiting):
    app=value['application']
    if app is None:
        raise ValueError('stalled owner decision has no actual dispatch application')
    rows=[row for row in team._history(db,version) if row['binding']==app['binding']]
    if len(rows)!=1:
        raise ValueError('stalled owner decision lost its real dispatch application')
    team._require_stalled_owner_application(db,version,rows[0],scope_memo=scope_memo,visiting=visiting)


def require_owner_review(db, version, source_binding, owner_result_binding):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_owner_review(db,version,source_binding,owner_result_binding,scope_memo={},visiting=frozenset())


def _require_owner_review(db,version,source_binding,owner_result_binding,*,scope_memo,visiting):
    row,value=_result(db,version,source_binding,owner_result_binding,scope_memo=scope_memo,visiting=visiting)
    if value['receipt']['application']!=dict(kind='business_decision',binding=owner_result_binding):
        raise ValueError('stalled owner result is not fully applied')
    _require_dispatch_application(db,version,value,scope_memo=scope_memo,visiting=visiting)
    scope_memo[('stalled_result',version,source_binding,owner_result_binding)]=(deepcopy(row),deepcopy(value))
    return value


def receive_continuation(db, version, owner_receipt):
    from . import team_owner_work as owner
    with team._write(db):
        state=owner.replay(db,version,owner_receipt['owner_work_id'])
        packet=next(item['packet'] for item in state['steps'] if item['packet']['binding']==owner_receipt['step_binding'])
        receipt=owner.require_result(db,version,owner_receipt['owner_work_id'],owner_receipt['step_binding'])
        if receipt!=owner_receipt or receipt['output_kind']!='business_decision':
            raise ValueError('stalled continuation needs its actual accepted owner receipt')
        source=require_origin(db,version,packet['stage_origin'],packet['activation'])
        rows=review._history(db,version,source['event']['packet']['source'])
        previous=[row for row in rows if row['event']['op']=='owner_result'
                  and row['event']['owner_work_id']==receipt['owner_work_id'] and row['event']['owner_step_binding']==receipt['step_binding']]
        if previous:
            return require_owner_review(db,version,source['binding'],previous[0]['binding'])['result_binding']
        decision=require_decision(db,version,packet['stage_origin'],packet,receipt['value'])
        scope=owner.require_input_scope(db,version,packet)
        event=dict(op='owner_result',episode_binding=source['event']['episode_binding'],source_binding=source['binding'],
            owner_work_id=receipt['owner_work_id'],owner_step_binding=receipt['step_binding'],owner_result_binding=receipt['result_binding'],
            decision=decision,producer=receipt['producer'],input_scope_fingerprint=seal(scope))
        result_binding=review._append(db,version,source['event']['packet']['source'],event)
        application=team.apply_stalled_owner(db,version,source['binding'],result_binding)
        review._append(db,version,source['event']['packet']['source'],dict(op='owner_application',owner_result_binding=result_binding,application=application))
        return result_binding


def complete_owner_notification(db,version,receipt):
    """Finish this specific applied business in its caller's original write transaction."""
    from . import team_owner_work as owner,team_consultation as peer
    if not db.in_transaction:raise ValueError('owner notification requires the existing application transaction')
    actual_receipt=owner.require_result(db,version,receipt['owner_work_id'],receipt['step_binding'])
    state=owner.replay(db,version,receipt['owner_work_id'])
    packet=next(item['packet'] for item in state['steps'] if item['packet']['binding']==receipt['step_binding'])
    if receipt!=actual_receipt or receipt['output_kind']!='business_decision' or receipt['application'] is None:
        raise ValueError('owner notification requires its complete actual business receipt')
    if packet['stage_origin']['stage']!='stalled_review':raise ValueError('owner notification belongs to another stage')
    if packet['current_business_request']['task_kind']=='primary':
        from . import team_research_rounds
        team_research_rounds.record_stalled_disposition(db,version,receipt['project'] if 'project' in receipt else packet['project'],receipt)
    context=packet['current_business_request']['peer_context']
    if context is None or context.get('protocol')!='owner_helper_parent_v1':return None
    actual=require_owner_review(db,version,packet['activation']['source_binding'],receipt['application']['binding'])
    app=actual['application'];key='stop_binding' if app['kind']=='assistance_stop' else 'replacement_binding'
    controls=[message for message in peer.view(db,version,context['request_id'])['messages'] if message.get(key)==app['binding']]
    if len(controls)!=1 or controls[0].get('terminal_message_id')!=context['terminal']['message_id']:
        raise ValueError('owner notification has no unique actual control original')
    message=controls[0];parent=context['parent_origin']
    peer.require_repair_terminal(db,version,context['request_id'],context['terminal']['message_id'])
    owner.record_peer_message(db,version,parent['owner_work_id'],context['request_id'],message['message_id'])
    if peer.require_terminal_resolution(db,version,context['request_id'],context['terminal']['message_id']) is None:
        raise ValueError('owner disposition has no complete actual resolution notification')
    return dict(owner_work_id=parent['owner_work_id'],request_id=context['request_id'],message_id=message['message_id'])


def safe_errors(packet,value,error):
    base=packet['current_business_request']
    issues=rejection.safe_stalled_review_errors(base,value,error)['issues']
    return [dict(path=['business_decision',*item['path']],rule=item['rule']) for item in issues]


def signature(packet,value,errors):
    base=packet['current_business_request'];options=review.decision_options(dict(base,materials=packet['materials']))
    def choice(value,allowed):return value if isinstance(value,str) and value in allowed else '<invalid>'
    def refs(value,allowed):return sorted({choice(item,allowed) for item in value}) if isinstance(value,list) else ['<invalid_type>']
    if not isinstance(value,dict):return dict(invalid_type=type(value).__name__,issues=errors['issues'])
    if value.get('action')=='stop_affected':
        body=dict(action='stop_affected',affected_task_ids=refs(value.get('affected_task_ids'),base['affected_task_ids']))
    elif value.get('action')=='replace_task':
        task=value.get('new_task');redirects=value.get('redirects')
        body=dict(action='replace_task',new_task=(dict(role=choice(task.get('role'),options['allowed_roles']),
            refs=refs(task.get('refs'),options['allowed_refs']),depends_on=refs(task.get('depends_on'),options['allowed_dependency_task_ids']))
            if isinstance(task,dict) else '<invalid_type>'),
            redirects=sorted([canonical(dict(task_id=choice(item.get('task_id'),options['allowed_redirect_task_ids']),
                refs=refs(item.get('refs'),options['allowed_refs']))) if isinstance(item,dict) else '<invalid_type>' for item in redirects]) if isinstance(redirects,list) else ['<invalid_type>'])
    else:body=dict(action='<invalid>')
    return dict(body,issues=errors['issues'])


def owner_records(db, version):
    result=[]
    for row in review._owner_sources(db,version):
        source=row['event']['packet']['source']
        rows=review._history(db,version,source)
        outcomes=[item for item in rows if item['event']['op']=='owner_result' and item['event']['source_binding']==row['binding']]
        outcome=outcomes[0] if outcomes else None
        applications=[item['event']['application'] for item in rows if item['event']['op']=='owner_application'
                      and outcome is not None and item['event']['owner_result_binding']==outcome['binding']]
        result.append(dict(source=source,row=row,packet=row['event']['packet'],owner_result=outcome,
                           application=applications[0] if applications else None))
    return result



def continues_current_summary(db,version,task_id,request_binding):
    """A real replacement inherits only its predecessor's unfinished continuation.

    The accepted owner application and both actual dispatch identities must be
    present after the saved predecessor. No new or already finalized task gains
    repair permission merely because a replacement event exists.
    """
    from . import team_dispatch_summary as summary,team_work_assignment as assignments,team_supplement_dispatch as supplements
    rows=team._history(db,version)
    state=team._state(rows)
    saved=summary._saved(db,version)
    if saved is None:return False
    summary.require_owner_summary(db,version,saved['binding'])
    items=saved['event']['evidence']['items']+saved['event']['evidence']['peer_assistance']
    finalized={item['task_id'] for item in items}
    heads=[i for i,row in enumerate(rows) if row['binding']==saved['event']['evidence']['round_head']]
    if len(heads)!=1:return False
    seen=set()
    while task_id not in seen:
        seen.add(task_id)
        job=state['tasks'].get(task_id)
        if (job is None or job['kind']!='primary' or not job.get('predecessor_task_id')
                or job.get('binding')!=request_binding or task_id in finalized):return False
        sent=[row for row in rows if row['event']['op']=='dispatch' and row['event']['task_id']==task_id
              and row['event']['request']['binding']==request_binding]
        if len(sent)!=1:return False
        application=team.require_successor(db,version,task_id)
        event=application['event'];creator=event['creator']
        if (creator.get('effective_origin')!='owner_work' or event['task_kind']!='primary'
                or job.get('scope_application')!=application['binding']
                or job.get('creator_application')!=application['binding']
                or not heads[0]<rows.index(application)<rows.index(sent[0])):return False
        actual=require_owner_review(db,version,creator['source_binding'],creator['owner_result_binding'])
        family=review._family(db,version,actual['source_snapshot']['event']['packet']['source'])
        origin=family['origin']
        predecessor=event['task_id']
        if (origin['kind']!='primary' or origin['task_id']!=predecessor
                or job['predecessor_task_id']!=predecessor
                or actual['application']!=dict(kind='task_replaced',binding=application['binding'])):return False
        parent_binding=origin['request_binding']
        if (assignments.continues_current_summary(db,version,predecessor,parent_binding)
                or supplements.continues_current_summary(db,version,predecessor,parent_binding)):return True
        task_id,request_binding=predecessor,parent_binding
    return False
