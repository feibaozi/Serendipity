"""Admit frozen object readings once; consume complete results by explicit identity."""
import time

from app.news_policy.market_drivers import published_instant
from app.news_policy.reading_contract import SCHEMA_VERSION, validate_answer
from app.news_policy.screening_store import _transaction
from app.news_policy.standard_readings import _run, get_reading
from app.news_policy.traversal import digest
from app.news_policy.evaluation import RULE_VERSION, evaluate_relation, evaluate_object


POLICY_VERSION = 'basic_ab_acceptance_v1'


def _validated(conn,reading_id):
    identity = conn.execute('SELECT news_id,object_id FROM news_standard_reading_v2 WHERE reading_id=?',
                            (reading_id,)).fetchone()
    if identity is None:
        raise ValueError('standard_reading_not_found')
    reading = get_reading(conn,identity['news_id'],identity['object_id'])
    if reading['status']!='succeeded':
        return reading,None
    if (digest(reading['input'])!=reading['input_hash'] or not reading['prompt_version']
            or reading['prompt_version']!=reading['input'].get('prompt_version')
            or reading['schema_version']!=reading['input'].get('schema_version')
            or reading['schema_version']!=SCHEMA_VERSION
            or reading['published_at']!=reading['input']['decay_origin']):
        raise ValueError('frozen_reading_input_mismatch')
    packet = reading['input']['packet']
    parsed = validate_answer(reading['raw_answer'],news_ids=set(packet['news']),fact_ids=set(packet['profile_claims']))
    if parsed.model_dump()!=reading['answer'] or parsed.relation_level!=reading['relation_level']:
        raise ValueError('frozen_reading_answer_mismatch')
    if any(reading['citations'].get(sid,{}).get('text')!=text for sid,text in packet['news'].items()):
        raise ValueError('frozen_reading_citation_mismatch')
    frozen = {key:reading[key] for key in ('reading_id','news_id','object_id','input_hash','citations',
        'answer','raw_answer','model','prompt_version','schema_version','published_at','decided_at')}
    return reading,digest(frozen)


def admit_reading(conn,reading_id):
    """No new analysis: low confidence or missing B support is not a rejection gate."""
    with _transaction(conn):
        reading,fingerprint = _validated(conn,reading_id)
        if fingerprint is None:
            return {'reading_id':reading_id,'status':'pending','reason':'reading_not_succeeded'}
        now = time.time()
        if reading['decided_at']>now or published_instant(reading['published_at']).timestamp()>now:
            raise ValueError('reading_not_yet_available')
        if any(reading['answer'][key]['status']=='insufficient_information' for key in ('a','b')):
            return {'reading_id':reading_id,'status':'needs_review','reason':'necessary_information_incomplete'}
        if reading['relation_level']=='unrelated':
            return {'reading_id':reading_id,'status':'unrelated'}
        relation_id = 'stdrel_'+digest(reading_id)[:24]
        conn.execute('''INSERT OR IGNORE INTO standard_text_relation_v2
            (relation_id,reading_id,reading_hash,policy_version,admitted_at) VALUES (?,?,?,?,?)''',
            (relation_id,reading_id,fingerprint,POLICY_VERSION,now))
        row = dict(conn.execute('SELECT * FROM standard_text_relation_v2 WHERE reading_id=?',(reading_id,)).fetchone())
        if row['reading_hash']!=fingerprint:
            raise ValueError('admitted_reading_changed')
    return {'status':'accepted',**row}


def admit_run(conn,run_key):
    run = _run(conn,run_key)
    rows = []
    for job in run['result']['reading_jobs']:
        reading = get_reading(conn,run['news_id'],job['object_id'])
        rows.append(admit_reading(conn,reading['reading_id']) if reading else
                    {'object_id':job['object_id'],'status':'missing'})
    return {'run_key':run_key,'relations':rows,
            'status':'complete' if all(r['status'] in {'accepted','unrelated'} for r in rows) else 'pending',
            'cleanup_authorized':False}


def _cutoff(as_of):
    if as_of.tzinfo is None:
        raise ValueError('timezone_aware_cutoff_required')
    return as_of.timestamp()


def object_view(conn,object_id,*,as_of):
    cutoff = _cutoff(as_of)
    rows = conn.execute('''SELECT r.* FROM standard_text_relation_v2 r
        JOIN news_standard_reading_v2 n USING(reading_id)
        WHERE n.object_id=? AND r.admitted_at<=? ORDER BY n.published_at,r.relation_id''',
        (object_id,cutoff)).fetchall()
    relations,groups,impact_ids = [],{d:[] for d in ('positive','negative','neutral','uncertain')},[]
    for row in rows:
        reading,fingerprint = _validated(conn,row['reading_id'])
        if fingerprint!=row['reading_hash']:
            raise ValueError('admitted_reading_changed')
        published = published_instant(reading['published_at']).timestamp()
        available = max(published,reading['decided_at'],row['admitted_at'])
        if available>cutoff:
            continue
        age = (cutoff-published)/86400
        evaluation = evaluate_relation(reading['answer'],age_days=age,
                                       events=reading['input']['packet']['event_context'])
        relations.append({'relation_id':row['relation_id'],'reading_id':reading['reading_id'],
            'news_id':reading['news_id'],'object_id':object_id,'relation_level':reading['relation_level'],
            'answer':reading['answer'],'citations':reading['citations'],
            'profile_claims':reading['input']['packet']['profile_claims'],
            'input_hash':reading['input_hash'],'origin_run_key':reading['run_key'],
            'published_at':reading['published_at'],'decided_at':reading['decided_at'],
            'admitted_at':row['admitted_at'],'available_at':available,'age_days':age,
            'evaluation':evaluation})
        for index,impact in enumerate(reading['answer']['evaluations']):
            impact_id = digest([row['relation_id'],index])
            impact_ids.append(impact_id)
            groups[impact['direction']].append({'impact_id':impact_id,
                'relation_id':row['relation_id'],'reading_id':reading['reading_id'],
                'news_id':reading['news_id'],'object_id':object_id,**impact,
                'contribution':relations[-1]['evaluation']['contribution_per_impact']})
    return {'object_id':object_id,'as_of':as_of.isoformat(),'relations':relations,
            'by_direction':groups,'impact_ids':impact_ids,'coverage':'accepted_relations_only',
            'numeric_evaluation':RULE_VERSION,'evaluation':evaluate_object(relations)}


def bound_node_view(conn,domain_id,node_id,*,config_hash,as_of):
    _cutoff(as_of)
    if not config_hash:
        raise ValueError('config_fingerprint_required')
    bindings = [dict(row) for row in conn.execute('''SELECT * FROM domain_node_binding_v2
        WHERE domain_id=? AND node_id=?''',(domain_id,node_id))
        if published_instant(row['created_at'])<=as_of
        and (row['ended_at'] is None or published_instant(row['ended_at'])>as_of)]
    if len(bindings)>1:
        raise ValueError('overlapping_object_bindings')
    if not bindings:
        return {'domain_id':domain_id,'node_id':node_id,'status':'unbound'}
    binding = bindings[0]
    if binding['config_hash']!=config_hash:
        return {'domain_id':domain_id,'node_id':node_id,'status':'stale'}
    return {'domain_id':domain_id,'node_id':node_id,'status':'bound','binding_id':binding['binding_id'],
            'object_id':binding['object_id'],'object_view':object_view(conn,binding['object_id'],as_of=as_of)}
