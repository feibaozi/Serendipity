"""Persistent peer review owner episodes from actual, separately issued sources."""
from copy import deepcopy

from . import team_peer_update_review as review, team_dispatch as team, team_rejection as rejection
from .planning import seal


def require_origin(db, version, origin, activation=None):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_origin(db,version,origin,activation,scope_memo={},visiting=frozenset())


def _require_origin(db,version,origin,activation=None,*,scope_memo,visiting):
    from . import team_owner_work as owner
    if not isinstance(origin,dict) or set(origin)!={'stage','request_binding'} or origin['stage']!='peer_update_review':
        raise ValueError('peer owner has no exact episode origin')
    if activation is None:
        records=[record for record in owner.records(db,version) if record['stage_origin']==origin]
        if len(records)!=1:
            raise ValueError('peer owner has no unique saved activation')
        activation=records[0]['activation']
    if set(activation)!={'stage','source_binding'} or activation['stage']!='peer_update_review':
        raise ValueError('peer owner has no exact actual source activation')
    row=review._require_owner_source(db,version,activation['source_binding'],memo=scope_memo,visiting=visiting)
    if row['event']['episode_binding']!=origin['request_binding']:
        raise ValueError('peer owner episode differs from its actual snapshot')
    return row


def select_episode(db, version, project, source):
    from . import team_owner_work as owner
    for record in owner.records(db,version):
        if record['stage_origin']['stage']=='peer_update_review' and record['project']==project and record['state']!='completed':
            row=require_origin(db,version,record['stage_origin'],record['activation'])
            if row['event']['packet']['source']['task_id']==source['task_id']:
                return {key:deepcopy(record[key]) for key in ('stage_origin','activation','owner_work_id')}
    if review.candidate(db,version,source,project) is None:
        return None
    row=review.capture_owner_source(db,version,source,project)
    origin=dict(stage='peer_update_review',request_binding=row['event']['episode_binding'])
    if any(record['stage_origin']==origin for record in owner.records(db,version)):
        return None
    return dict(stage_origin=origin,activation=dict(stage='peer_update_review',source_binding=row['binding']),
                owner_work_id=seal([project,version,origin]))


def business_request(db, version, origin):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        row=_require_origin(db,version,origin,scope_memo={},visiting=frozenset())
        return _business_from_source(row,version)


def _business_from_source(row,version):
    body=dict(deepcopy(row['event']['packet']))
    body.pop('binding')
    body.update(stage='peer_update_review',review_version=version,episode_binding=row['event']['episode_binding'],source_binding=row['binding'])
    return dict(body,binding=seal(body))


def require_business_request(db, version, origin, packet, *, current):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_business_request(db,version,origin,packet,current=current,scope_memo={},visiting=frozenset())


def _require_business_request(db,version,origin,packet,*,current,scope_memo,visiting):
    row=_require_origin(db,version,origin,scope_memo=scope_memo,visiting=visiting)
    actual=_business_from_source(row,version)
    if packet!=actual:
        raise ValueError('peer business differs from its exact actual source snapshot')
    if current:
        review._require_owner_source_current(db,version,row)
    return actual


def require_decision(db, version, origin, packet, raw):
    from . import team_owner_work as owner
    base=require_business_request(db,version,origin,packet['current_business_request'],current=True)
    scope=owner.require_input_scope(db,version,packet)
    return review._decision(dict(base,materials=scope['materials']),raw)


def _result(db, version, source_binding, result_binding, *, scope_memo, visiting):
    from . import team_owner_work as owner
    if not db.in_transaction:
        raise ValueError('peer result proof requires an existing database snapshot')
    key=('peer_result',version,source_binding,result_binding)
    if key in visiting:
        raise ValueError('cyclic peer result ancestry')
    source=review._require_owner_source(db,version,source_binding,memo=scope_memo,visiting=visiting)
    rows=review.history(db,version,source['event']['packet']['source'])
    matches=[row for row in rows if row['binding']==result_binding and row['event']['op']=='owner_result']
    if len(matches)!=1:
        raise ValueError('peer business has no exact owner result')
    row,=matches; event=row['event']
    if key in scope_memo:
        original,value=scope_memo[key]
        if original!=row:
            raise ValueError('cached peer result differs from its exact persisted original')
        if owner.require_result(db,version,event['owner_work_id'],event['owner_step_binding'])!=value['receipt']:
            raise ValueError('cached peer result lost its exact owner receipt')
        return deepcopy(original),deepcopy(value)
    visiting=visiting|{key}
    receipt=owner.require_result(db,version,event['owner_work_id'],event['owner_step_binding'])
    state=owner.replay(db,version,event['owner_work_id'])
    packet=next(item['packet'] for item in state['steps'] if item['packet']['binding']==event['owner_step_binding'])
    owner._require_step(db,version,packet,current=False,scope_memo=scope_memo,visiting=visiting)
    scope=owner._require_input_scope(db,version,packet,memo=scope_memo,visiting=visiting)
    decision=review._decision(dict(source['event']['packet'],materials=scope['materials']),receipt['value'])
    expected=dict(op='owner_result',episode_binding=source['event']['episode_binding'],source_binding=source_binding,
        owner_work_id=receipt['owner_work_id'],owner_step_binding=receipt['step_binding'],owner_result_binding=receipt['result_binding'],
        status='hold' if decision['action']=='hold' else 'accepted',decision=decision,producer=receipt['producer'],input_scope_fingerprint=seal(scope))
    if (event!=expected or receipt['output_kind']!='business_decision'
            or packet['activation']['source_binding']!=source_binding):
        raise ValueError('peer result differs from its actual accepted owner and complete input')
    applications=[r['event']['application'] for r in rows if r['event']['op']=='owner_application'
                  and r['event']['owner_result_binding']==result_binding]
    if len(applications)>1:
        raise ValueError('peer owner result has duplicate business applications')
    value=dict(source_snapshot=source,receipt=receipt,decision=decision,producer=receipt['producer'],input_scope=scope,
        result_binding=result_binding,application=applications[0] if applications else None,effective_origin='owner_work')
    if receipt['application']==dict(kind='business_decision',binding=result_binding):
        scope_memo[key]=(deepcopy(row),deepcopy(value))
    return row,value


def require_application_target(db, version, owner_receipt, peer_result_binding):
    source_binding=next((row['event']['source_binding'] for source in review._owner_sources(db,version)
        for row in review.history(db,version,source['event']['packet']['source'])
        if row['binding']==peer_result_binding and row['event']['op']=='owner_result'),None)
    if source_binding is None:
        raise ValueError('peer application target is not an actual owner result')
    row,value=_result(db,version,source_binding,peer_result_binding,scope_memo={},visiting=frozenset())
    receipt=value['receipt']
    from . import team_owner_work as owner
    state=owner.replay(db,version,receipt['owner_work_id'])
    if (receipt!=owner_receipt or receipt['application'] is not None or state['state']!='applying'
            or state['claim']['binding']!=receipt['step_binding']):
        raise ValueError('peer application target is not the exact current applying owner')
    _require_dispatch_application(db,version,value,scope_memo={},visiting=frozenset())
    return row


def _require_dispatch_application(db,version,value,*,scope_memo,visiting):
    if value['decision']['action']=='hold':
        if value['application'] is not None:
            raise ValueError('held peer decision cannot acknowledge messages')
        return
    app=value['application']
    if app is None:
        raise ValueError('peer owner decision has no actual dispatch application')
    rows=[row for row in team._history(db,version) if row['binding']==app['binding']]
    if len(rows)!=1:
        raise ValueError('peer owner decision lost its real dispatch application')
    team._require_peer_update_row(db,version,rows[0],scope_memo=scope_memo,visiting=visiting)


def require_owner_review(db, version, source_binding, owner_result_binding):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_owner_review(db,version,source_binding,owner_result_binding,scope_memo={},visiting=frozenset())


def _require_owner_review(db,version,source_binding,owner_result_binding,*,scope_memo,visiting):
    row,value=_result(db,version,source_binding,owner_result_binding,scope_memo=scope_memo,visiting=visiting)
    if value['receipt']['application']!=dict(kind='business_decision',binding=owner_result_binding):
        raise ValueError('peer owner result is not fully applied')
    _require_dispatch_application(db,version,value,scope_memo=scope_memo,visiting=visiting)
    scope_memo[('peer_result',version,source_binding,owner_result_binding)]=(deepcopy(row),deepcopy(value))
    return value


def receive_continuation(db, version, owner_receipt):
    from . import team_owner_work as owner
    with team._write(db):
        state=owner.replay(db,version,owner_receipt['owner_work_id'])
        packet=next(item['packet'] for item in state['steps'] if item['packet']['binding']==owner_receipt['step_binding'])
        receipt=owner.require_result(db,version,owner_receipt['owner_work_id'],owner_receipt['step_binding'])
        if receipt!=owner_receipt or receipt['output_kind']!='business_decision':
            raise ValueError('peer continuation needs its actual accepted owner receipt')
        source=require_origin(db,version,packet['stage_origin'],packet['activation'])
        rows=review.history(db,version,source['event']['packet']['source'])
        previous=[row for row in rows if row['event']['op']=='owner_result'
                  and row['event']['owner_work_id']==receipt['owner_work_id'] and row['event']['owner_step_binding']==receipt['step_binding']]
        if previous:
            return require_owner_review(db,version,source['binding'],previous[0]['binding'])['result_binding']
        decision=require_decision(db,version,packet['stage_origin'],packet,receipt['value'])
        scope=owner.require_input_scope(db,version,packet)
        event=dict(op='owner_result',episode_binding=source['event']['episode_binding'],source_binding=source['binding'],
            owner_work_id=receipt['owner_work_id'],owner_step_binding=receipt['step_binding'],owner_result_binding=receipt['result_binding'],
            status='hold' if decision['action']=='hold' else 'accepted',decision=decision,producer=receipt['producer'],input_scope_fingerprint=seal(scope))
        result_binding=review._append(db,version,source['event']['packet']['source'],event)
        if decision['action']!='hold':
            application=team.apply_peer_owner(db,version,source['binding'],result_binding)
            review._append(db,version,source['event']['packet']['source'],dict(op='owner_application',
                owner_result_binding=result_binding,application=application))
        return result_binding


def safe_errors(packet,value,error):
    base=packet['current_business_request']
    issues=review._safe_errors(base,error)['issues']
    return [dict(path=['business_decision',*item['path']],rule=item['rule']) for item in issues]


def signature(packet,value,errors):
    return dict(action=value.get('action') if isinstance(value,dict) else None,
                refs=sorted(set(value.get('refs',[]))&set(packet['materials'])) if isinstance(value,dict) else [],
                issues=errors['issues'])


def owner_records(db, version):
    result=[]
    for row in review._owner_sources(db,version):
        source=row['event']['packet']['source']
        rows=review.history(db,version,source)
        outcomes=[item for item in rows if item['event']['op']=='owner_result' and item['event']['source_binding']==row['binding']]
        outcome=outcomes[0] if outcomes else None
        applications=[item['event']['application'] for item in rows if item['event']['op']=='owner_application'
                      and outcome is not None and item['event']['owner_result_binding']==outcome['binding']]
        result.append(dict(source=source,row=row,packet=row['event']['packet'],owner_result=outcome,
                           application=applications[0] if applications else None))
    return result

