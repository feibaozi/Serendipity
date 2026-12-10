"""Dispatch recalled work independently; proposal absence never means unrelated."""
from __future__ import annotations

import json
import time
from copy import deepcopy
from uuid import uuid4

from app.news_policy import driver_repository as repo
from app.news_policy.market_drivers import NewsSnapshot, make_packet
from app.news_policy.event_profile import retrieval_inputs, traversal_source, traversal_events
from app.news_policy.event_profile_store import ensure_profile
from app.news_policy.traversal import Network
from app.shared.llm.observation import emit, phase, attempt, transition


def dispatch_channels(conn, *, news, catalog, driver_ids, proposed_driver_keys,
                      targeted, shared_executor=None, shared_submit=None):
    """Callers supply frozen retrieval proposals and a targeted finite traversal.

    This function does not classify the news again or generate an implicit negative
    for unproposed objects. Executors own their provider integration, never storage.
    """
    news = NewsSnapshot.model_validate(news).model_dump()
    drivers = {driver.key: driver for driver in catalog.drivers}
    if not callable(proposed_driver_keys) and set(proposed_driver_keys) - set(drivers):
        raise ValueError('unknown_driver_key')
    if set(driver_ids) != set(drivers):
        raise ValueError('incomplete_driver_identity_map')
    for key, driver in drivers.items():
        repo.validate_driver_identity(conn, {'object_id':driver_ids[key], 'profile':driver.model_dump(mode='json')})
    # Shared qualification/explanation owns its connection; it cannot block targeted work.
    def shared_work(branch_conn):
        with phase('shared_branch'):
            proposed = proposed_driver_keys(branch_conn) if callable(proposed_driver_keys) else proposed_driver_keys
            result = _dispatch_shared(branch_conn, news=news, catalog=catalog, driver_ids=driver_ids,
                                      proposed_driver_keys=proposed, shared_executor=shared_executor)
            emit('shared_result','shared_branch','returned',outcome=result['status'])
            return result

    retained = conn.execute('SELECT 1 FROM news_policy_raw_v2 WHERE news_id=?', (news['news_id'],)).fetchone()
    if retained:
        repo.validate_news_source(conn, news, time.time())
    future = shared_submit(shared_work) if shared_submit is not None else None
    emit('targeted_branch','targeted_branch','running')
    try:
        target_result = targeted() if retained else {
            'news_id':news['news_id'], 'status':'source_not_retained', 'reading_jobs':[]}
        if not isinstance(target_result, dict) or 'status' not in target_result:
            raise ValueError('invalid_targeted_result')
        if target_result.get('news_id') != news['news_id']:
            raise ValueError('targeted_news_identity_mismatch')
    except Exception as exc:
        target_result = {'status':'pending', 'reading_jobs':[],
                         'error':type(exc).__name__ + ': ' + str(exc)[:300]}
        failure=uuid4().hex
        transition('hold',stage='targeted_branch',work_key=failure,attempt_id=failure,
                   scope='branch',reason_code='targeted_branch_exception')
    emit('targeted_branch','targeted_branch','returned',outcome=target_result['status'])
    emit('branch_join','branch_join','waiting' if future is not None else 'running')
    try:
        shared = future.result() if future is not None else shared_work(conn)
    except Exception as exc:
        shared = {'status':'pending', 'jobs':[], 'unresolved_driver_keys':sorted(driver_ids),
                  'error':type(exc).__name__ + ': ' + str(exc)[:300]}
        failure=uuid4().hex
        transition('hold',stage='shared_branch',work_key=failure,attempt_id=failure,
                   scope='branch',reason_code='shared_branch_exception')
    emit('branch_join','branch_join','returned',targeted_status=target_result['status'],shared_status=shared['status'])
    return {'news_id':news['news_id'], 'shared':shared, 'targeted':target_result,
            'coverage_complete':not shared['unresolved_driver_keys'] and
                target_result['status'] in {'complete','not_applicable'}}


from app.shared.llm.observation import observed


@observed('shared')
def _dispatch_shared(conn, *, news, catalog, driver_ids, proposed_driver_keys, shared_executor):
    drivers = {driver.key: driver for driver in catalog.drivers}
    proposed = sorted(set(proposed_driver_keys))
    if set(proposed) - set(drivers):
        raise ValueError('unknown_driver_key')
    if set(driver_ids) != set(drivers):
        raise ValueError('incomplete_driver_identity_map')
    for key, driver in drivers.items():
        repo.validate_driver_identity(conn, {'object_id':driver_ids[key], 'profile':driver.model_dump(mode='json')})

    # Validate the entire selected batch before persisting any task.
    packets = [make_packet(news, drivers[key], driver_ids[key]) for key in proposed]
    retained = conn.execute('SELECT 1 FROM news_policy_raw_v2 WHERE news_id=?', (news['news_id'],)).fetchone()
    if retained:
        repo.validate_news_source(conn, news, time.time())
    elif not packets or any(repo.get_reading(conn, news['news_id'], p['driver']['object_id']) is None for p in packets):
        raise ValueError('retained_source_required')
    for packet in packets:
        if repo.get_reading(conn, news['news_id'], packet['driver']['object_id']) is None:
            repo.validate_packet_source(conn, packet, time.time())
    jobs = []
    for packet in packets:
        row = repo.enqueue(conn, packet)
        frozen = json.loads(row['input_json'])
        observed_owner=None
        if retained and row['status'] != 'succeeded' and shared_executor is not None:
            owner = repo.claim(conn, frozen)
            if owner:
                try:
                    with attempt('shared',row['reading_id'],owner):
                        result = shared_executor(frozen)
                    repo.finish(conn, frozen, owner, raw=result['raw'], model=result['model'], execution=result.get('execution'))
                    observed_owner=owner
                except Exception as exc:
                    current = repo.get_reading(conn, news['news_id'], packet['driver']['object_id'])
                    if current['status'] == 'running' and current['owner'] == owner:
                        try:
                            repo.finish(conn, frozen, owner, error=type(exc).__name__ + ': ' + str(exc)[:300],
                                        model='executor_failure',execution=getattr(exc,'execution',None))
                            observed_owner=owner
                        except ValueError:
                            pass  # A reclaimed worker cannot overwrite its new owner.
        row = repo.get_reading(conn, news['news_id'], packet['driver']['object_id'])
        if observed_owner and row['status'] in {'succeeded','failed'}:
            transition('resolved' if row['status']=='succeeded' else 'hold',
                       stage='shared',work_key=row['reading_id'],attempt_id=observed_owner,scope='branch',
                       reason_code='shared_'+row['status'])
        jobs.append({'driver_key':packet['driver']['profile']['key'], 'reading_id':row['reading_id'],
                     'status':row['status'], 'error':row['error']})

    uncovered = []
    for key, oid in driver_ids.items():
        row = repo.get_reading(conn, news['news_id'], oid)
        if row is None or row['status'] != 'succeeded' or row['decided_at'] > time.time():
            uncovered.append(key)
    shared_status = 'no_proposal' if not jobs else (
        'complete' if all(j['status'] == 'succeeded' for j in jobs) else 'pending')
    return {'status':shared_status, 'jobs':jobs, 'unresolved_driver_keys':sorted(uncovered)}


def run_recalled_targeted(*, material, profile, index, graph, profiles, store, encoder=None):
    """Candidate union feeds the finite core; incomplete retrieval stays pending."""
    recalled = index.recall(material,profile,encoder=encoder)
    if not profile['events']:
        return {'news_id':material['material_id'],'status':'pending','reading_jobs':[],
                'reason':'no_identifiable_source_events','recall':recalled}
    result = Network(graph,profiles,traversal_source(material),traversal_events(profile)).run(
        recalled['entry_ids'],store)
    result['traversal_status'] = result['status']
    if recalled['retrieval_status'] != 'complete':
        result['status'] = 'pending'
    result['recall'] = recalled
    return result


def dispatch_profiled_channels(conn, *, news_id, catalog, driver_ids, prepare,
                               source_executor=None, shared_executor=None, shared_submit=None):
    """Parse once, then prepare both branches from the same immutable snapshot."""
    pending = {'news_id':news_id,'shared':{'status':'pending','jobs':[]},
               'targeted':{'news_id':news_id,'status':'pending','reading_jobs':[]},
               'coverage_complete':False}
    try:
        source = ensure_profile(conn, news_id=news_id, executor=source_executor)
    except (ValueError,TypeError) as exc:
        pending['source'] = {'status':'input_invalid','error':type(exc).__name__ + ': ' + str(exc)[:300]}
        failure=uuid4().hex
        transition('hold',stage='source',work_key=failure,attempt_id=failure,
                   scope='article',reason_code='source_input_invalid')
        return pending
    record = source['record']
    source_status = {'status':source['status']}
    if record is not None:
        source_status.update(input_hash=record['input_hash'],prompt_version=record['prompt_version'],
                             schema_version=record['schema_version'],decided_at=record['decided_at'])
    pending['source'] = source_status
    if source['status'] != 'succeeded':
        return pending
    material, profile = record['material'], record['profile']
    try:
        preparation = prepare(deepcopy(material),deepcopy(profile),retrieval_inputs(material,profile))
        if not isinstance(preparation,dict) or set(preparation) != {'driver_keys','targeted'}:
            raise ValueError('invalid_channel_preparation')
        snapshot = {'news_id':news_id,'published_at':material['published_at'],'source':material['source'],
                    'material_kind':material['material_kind'],
                    'spans':{key:value for key,value in material['fields'].items() if value}}
        result = dispatch_channels(conn,news=snapshot,catalog=catalog,driver_ids=driver_ids,
            proposed_driver_keys=preparation['driver_keys'],targeted=preparation['targeted'],
            shared_executor=shared_executor, shared_submit=shared_submit)
        result['source'] = source_status
        return result
    except Exception as exc:
        pending['preparation_error'] = type(exc).__name__ + ': ' + str(exc)[:300]
        failure=uuid4().hex
        transition('hold',stage='processing_batch',work_key=failure,attempt_id=failure,
                   scope='article',reason_code='preparation_exception_stage_unknown')
        return pending
