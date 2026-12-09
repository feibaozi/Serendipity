"""First-success readings of unique standard objects, from persisted screening."""
from copy import deepcopy
import json
import time
from uuid import uuid4
from app.news_policy import GENERATION_LEASE_SECONDS

from app.news_policy.event_profile_store import get_profile
from app.news_policy.market_drivers import published_instant
from app.news_policy.reading_contract import COMMON_PROMPT, PROMPT_VERSION, SCHEMA_VERSION, ReadingAnswer, validate_answer
from app.news_policy.screening_store import _transaction, _validate_source, get_run
from app.news_policy.traversal import digest, encoded


def packet_for(job,shared_profiles):
    """Lossless promotion of the validated evidence-subgraph packet."""
    profile = job['target_profile']
    if shared_profiles[job['object_id']] != profile:
        raise ValueError('target_profile_mismatch')
    refs = set(job['relation_profile_refs'])
    if refs - set(shared_profiles):
        raise ValueError('unknown_relation_profile')
    for evidence in job['event_evidence']:
        for item in evidence['edges']:
            if not {item['edge']['source'],item['edge']['target']} <= refs:
                raise ValueError('edge_profile_missing')
    packet = deepcopy({'object':profile['identity'],
        'profile_claims':{str(i):claim for i,claim in enumerate(profile['claims'])},
        'source_verification':'provided_materials_only','news':job['news']['spans'],
        'material_kind':job['news']['text_level'],
        'event_context':[e['event'] for e in job['event_evidence']],
        'candidate_evidence_graph':{'status':'screening_hypotheses_not_confirmed_facts',
            'events':job['event_evidence'],
            'relation_objects':{oid:shared_profiles[oid]['identity'] for oid in sorted(refs)}},
        'output_schema':ReadingAnswer.model_json_schema()})
    claims = {}
    for claim in packet['profile_claims'].values():
        cid = claim.pop('claim_id')
        if not isinstance(cid,str) or not cid.strip() or cid in claims:
            raise ValueError('invalid_or_duplicate_claim_id')
        claims[cid] = claim
    packet['profile_claims'] = claims
    for definition in packet['output_schema']['$defs'].values():
        for field,allowed in [('fact_refs',claims),('news_refs',packet['news'])]:
            prop = definition.get('properties',{}).get(field)
            if prop is None:
                continue
            prop['items'] = {'type':'string','enum':list(allowed)} if allowed else {'type':'string'}
            if not allowed:
                prop['maxItems'] = 0
    return packet


def _run(conn,run_key):
    run = get_run(conn,run_key)
    if (not run or run['status']!='complete' or not run['result']
            or run['result']['status']!='complete' or digest(run['input'])!=run_key
            or run['result']['check_coverage']['run_key']!=run_key):
        raise ValueError('completed_screening_handoff_required')
    return run


def get_reading(conn,news_id,object_id,*,as_of=None):
    row = conn.execute('SELECT * FROM news_standard_reading_v2 WHERE news_id=? AND object_id=?',
                       (news_id,object_id)).fetchone()
    if row is None:
        return None
    if as_of is not None:
        if as_of.tzinfo is None:
            raise ValueError('timezone_aware_cutoff_required')
        if (row['status']!='succeeded' or row['decided_at']>as_of.timestamp()
                or published_instant(row['published_at'])>as_of):
            return None
    result = dict(row)
    for field,target in [('input_json','input'),('citations_json','citations'),
                          ('history_json','history'),('answer_json','answer')]:
        raw = result.pop(field)
        result[target] = json.loads(raw) if raw is not None else None
    return result


def _shape_failure(row):
    return row['status'] == 'failed' and str(row.get('error') or '').startswith(
        ('ValidationError:', 'JSONDecodeError:'))


def needs_format_repair(row):
    return _shape_failure(row) and not any('validation_feedback' in attempt for attempt in row['history'])


def ensure_reading(conn,*,run_key,object_id,executor=None):
    run = _run(conn,run_key)
    matches = [j for j in run['result']['reading_jobs'] if j['object_id']==object_id]
    if len(matches)!=1:
        raise ValueError('unique_object_not_in_screening_handoff')
    job = matches[0]
    news_id = run['news_id']
    if job['news_id']!=news_id or job['reading_key']!=digest([news_id,object_id]):
        raise ValueError('reading_handoff_identity_mismatch')
    packet = packet_for(job,run['result']['shared_profile_definitions'])
    network = run['input']['network']
    task = {'prompt':COMMON_PROMPT,'packet':packet,'prompt_version':PROMPT_VERSION,
            'schema_version':SCHEMA_VERSION,'decay_origin':network['source']['published_at']}
    with _transaction(conn):
        row = get_reading(conn,news_id,object_id)
        if row is not None and row['status']=='succeeded':
            return row
        _validate_source(conn,network['source'],network['events'],require_all=True)
        now = time.time()
        if row is None:
            citations = get_profile(conn,news_id)['material']['spans']
            conn.execute('''INSERT INTO news_standard_reading_v2
                (reading_id,news_id,object_id,run_key,input_hash,input_json,citations_json,
                 prompt_version,schema_version,status,published_at,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,'queued',?,?)''',
                (job['reading_key'],news_id,object_id,run_key,digest(task),encoded(task),encoded(citations),
                 PROMPT_VERSION,SCHEMA_VERSION,network['source']['published_at'],now))
            row = get_reading(conn,news_id,object_id)
        if executor is None or row['attempt_count']>=3 or (_shape_failure(row) and not needs_format_repair(row)) or (
                row['status']=='running' and row['lease_until']>now):
            return row
        # A new graph can discover the same object. Execute its first queued input,
        # not the later caller's graph or newly expanded profile.
        origin = _run(conn,row['run_key'])['input']['network']
        _validate_source(conn,origin['source'],origin['events'],require_all=True)
        history = row['history']
        feedback = {'error': row['error']} if needs_format_repair(row) else None
        if row['status']=='running':
            history[-1].update(status='expired',error='lease_expired')
        owner = uuid4().hex
        history.append({'owner':owner,'started_at':now,'status':'running'})
        if feedback is not None:
            history[-1]['validation_feedback'] = feedback
        conn.execute('''UPDATE news_standard_reading_v2 SET status='running',owner=?,lease_until=?,
            attempt_count=attempt_count+1,history_json=?,error=NULL WHERE reading_id=?''',
            (owner,now+GENERATION_LEASE_SECONDS,encoded(history),row['reading_id']))
    raw,model,answer,error,execution = None,'executor_failure',None,None,None
    frozen = row['input']
    try:
        request = deepcopy(frozen)
        if feedback is not None:
            request['validation_feedback'] = feedback
        reply = executor(request)
        execution = reply.get('execution')
        raw_value,model_value = reply['raw'],reply['model']
        raw = raw_value if isinstance(raw_value,str) else encoded(raw_value)
        if not isinstance(raw_value,str) or not isinstance(model_value,str) or not model_value.strip():
            raise ValueError('reading_executor_reply_invalid')
        model = model_value
        answer = validate_answer(raw,news_ids=set(frozen['packet']['news']),
                                 fact_ids=set(frozen['packet']['profile_claims']))
    except Exception as exc:
        execution = getattr(exc,'execution',execution)
        error = type(exc).__name__+': '+str(exc)[:500]
    with _transaction(conn):
        current = get_reading(conn,news_id,object_id)
        finished = time.time()
        if not current or current['status']!='running' or current['owner']!=owner or current['lease_until']<=finished:
            return current
        try:
            _validate_source(conn,origin['source'],origin['events'],require_all=True)
        except (ValueError,KeyError,TypeError) as exc:
            error,answer = 'source_changed_during_reading: '+str(exc)[:300],None
        status = 'succeeded' if answer is not None and error is None else 'failed'
        history = current['history']
        history[-1].update(status=status,finished_at=finished,raw_answer=raw,model=model,error=error)
        if execution is not None: history[-1]['execution'] = execution
        conn.execute('''UPDATE news_standard_reading_v2 SET status=?,owner=NULL,lease_until=NULL,
            raw_answer=?,answer_json=?,relation_level=?,model=?,error=?,decided_at=?,history_json=?
            WHERE reading_id=?''',
            (status,raw,encoded(answer.model_dump()) if status=='succeeded' else None,
             answer.relation_level if status=='succeeded' else None,model,error,
             finished if status=='succeeded' else None,encoded(history),row['reading_id']))
    return get_reading(conn,news_id,object_id)


def read_run(conn,run_key):
    run = _run(conn,run_key)
    rows = [get_reading(conn,run['news_id'],job['object_id']) or
            {'object_id':job['object_id'],'status':'missing'} for job in run['result']['reading_jobs']]
    return {'run_key':run_key,'news_id':run['news_id'],
            'status':'complete' if all(r['status']=='succeeded' for r in rows) else 'pending','readings':rows,
            'final_relations_written':False,'scores_written':False}


def protected_news_ids(conn,*,as_of):
    if as_of.tzinfo is None:
        raise ValueError('timezone_aware_cutoff_required')
    cutoff = as_of.timestamp()
    return {r['news_id'] for r in conn.execute('''SELECT news_id FROM news_standard_reading_v2
        WHERE created_at<=? AND (status<>'succeeded' OR decided_at>?
            OR relation_level<>'unrelated')''',(cutoff,cutoff))}
