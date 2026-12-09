"""Concrete lead-stage adapter over the real prepared research container."""
from copy import deepcopy
import json

from app.api.research_metadata_jobs import MetadataDecision, MethodMetadataDecision, decision_contract, MetadataDependencyCycle, compile_jobs

from . import specialist_rounds, team_dispatch as dispatch, team_workspace as workspace
from .planning import seal


def require_origin(db, version, origin, activation=None):
    if not isinstance(origin,dict) or set(origin)!={'stage','request_binding'} or origin['stage']!='lead':
        raise ValueError('lead owner requires its exact original business request')
    rows=dispatch._history(db,version)
    if not rows or rows[0]['event']['op']!='prepare':
        raise ValueError('lead owner requires a real prepared container')
    row=rows[0]
    if row['event']['lead_request_binding']!=origin['request_binding']:
        raise ValueError('lead owner anchor differs from the prepared question')
    if activation is not None and activation!={'stage':'lead','prepare_binding':row['binding']}:
        raise ValueError('lead owner activation differs from the actual prepare record')
    return row


def business_request(db, version, origin):
    row=require_origin(db,version,origin)
    event=row['event']
    rows=specialist_rounds.history(db,workspace._subject(event['notebook']))
    if not rows or rows[0]['event']['op']!='seed':
        raise ValueError('lead business requires its real initial workspace')
    seed=rows[0]
    sources=seed['event']['sources']
    if (seed['event']['version']!=seal(event) or seal(sources)!=event['material_hash']
            or seed['event']['question']!=event['question'] or sources.get('_question')!=event['question']):
        raise ValueError('lead business differs from its actual reviewed roots')
    from app.api.research_team_round import lead_request
    bare=lead_request(event['question'],{key:value for key,value in sources.items() if key!='_question'},version)
    if seal(bare)!=origin['request_binding']:
        raise ValueError('lead business anchor differs from its actual bare request')
    confirmation = json.loads(sources['intent_confirmation']) if 'intent_confirmation' in sources else None
    minimum_delivery = confirmation['minimum_delivery'] if confirmation is not None else None
    body=dict(stage='lead',project=event['project'],review_version=version,prepare_binding=row['binding'],
        lead_request_binding=origin['request_binding'],authorization_binding=event['authorization_binding'],
        question=event['question'],minimum_delivery=minimum_delivery,materials=deepcopy(sources),
        source_versions=dict.fromkeys(sources,seed['binding']),schema=deepcopy(bare['schema']),instruction=bare['instruction'])
    return dict(body,binding=seal(body))


def require_business_request(db, version, origin, packet, *, current):
    actual=business_request(db,version,origin)
    if packet!=actual:
        raise ValueError('lead business is not its exact immutable prepared input')
    if current and dispatch.status(db,version)['phase']!='preparing':
        raise ValueError('lead primary tasks have already been published')
    if current:
        notebook=workspace.view(db,require_origin(db,version,origin)['event']['notebook'])
        if any(notebook['sources'].get(ref)!=value or notebook['source_versions'].get(ref)!=actual['source_versions'][ref]
               for ref,value in actual['materials'].items()):
            raise ValueError('lead reviewed root materials changed')
    return actual


def safe_errors(packet, value):
    """Only trusted field positions and fixed rules, never rejected prose/values."""
    jobs=value['assignments']
    refs=[item['task_ref'] for item in jobs]
    issues=[]
    for index,item in enumerate(jobs):
        if not all(item[key].strip() for key in ('task_ref','goal','completion_criteria')):
            issues.append(dict(path=['assignments',index],rule='schema_validation'))
        if refs.count(item['task_ref'])>1:
            issues.append(dict(path=['assignments',index,'task_ref'],rule='task_identity'))
        if (len(set(item['refs']))!=len(item['refs']) or set(item['refs'])-set(packet['materials'])
                or any(not ref.strip() for ref in item['refs'])):
            issues.append(dict(path=['assignments',index,'refs'],rule='material_references'))
        if set(packet['materials'])-{'_question'}-set(item['refs']):
            issues.append(dict(path=['assignments',index,'refs'],rule='input_scope_coverage'))
        if (item['task_ref'] in item['depends_on'] or set(item['depends_on'])-set(refs)
                or len(set(item['depends_on']))!=len(item['depends_on'])):
            issues.append(dict(path=['assignments',index,'depends_on'],rule='dependency_contract'))
    try:
        compile_jobs(packet['question'],value,review_version=packet['version'],allowed_refs=packet['materials'])
    except MetadataDependencyCycle:
        issues.append(dict(path=['assignments'],rule='dependency_cycle'))
    except ValueError:
        if not issues:
            issues.append(dict(path=['assignments'],rule='assignment_contract'))
    return issues


def signature(value, materials):
    """Objective rejected graph structure; role-written explanations are not progress."""
    if not isinstance(value,dict) or not isinstance(value.get('assignments'),list):
        return dict(invalid_type=type(value).__name__)
    jobs=value['assignments']
    identities={item['task_ref']:index for index,item in reversed(list(enumerate(jobs)))
                if isinstance(item,dict) and isinstance(item.get('task_ref'),str) and item['task_ref'].strip()}
    allowed=MetadataDecision.model_json_schema()['$defs']['TaskJob']['properties']['role']['enum']
    def values(items, choices):
        if not isinstance(items,list):
            return dict(invalid_type=type(items).__name__)
        return sorted({str(choices.get(item,'<invalid_choice>')) if isinstance(item,str) else '<invalid_choice>' for item in items})
    result=[]
    for index,item in enumerate(jobs):
        if not isinstance(item,dict):
            result.append(dict(invalid_type=type(item).__name__))
            continue
        ref=item.get('task_ref')
        result.append(dict(identity=identities.get(ref,'<invalid_choice>') if isinstance(ref,str) else '<invalid_choice>',
            role=item.get('role') if item.get('role') in allowed else '<invalid_choice>',
            refs=values(item.get('refs'),{key:key for key in materials}),depends_on=values(item.get('depends_on'),identities)))
        if decision_contract(materials) is MethodMetadataDecision:
            result[-1]['method_delivery'] = item.get('method_delivery')
    return result
