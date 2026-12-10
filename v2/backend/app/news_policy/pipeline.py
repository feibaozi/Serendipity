"""One explicit-connection news pipeline; stored scope is evidence, not deletion authority."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import time

from app.news_policy.consumption import consume_run, supersede_covered_runs
from app.news_policy.driver_eligibility import ensure_eligibility
from app.news_policy.event_profile import traversal_source, screening_units
from app.news_policy.recall import propose_market_drivers
from app.news_policy.routing import dispatch_profiled_channels
from app.news_policy.screening_store import _transaction, get_run, run_screening
from app.news_policy.navigation import navigate_run
from app.news_policy.traversal import Network, CONTRACT, digest, encoded


def get_route(conn, route_key, *, as_of=None):
    if as_of is not None and as_of.tzinfo is None:
        raise ValueError('timezone_aware_cutoff_required')
    row = conn.execute('SELECT * FROM news_routing_scope_v2 WHERE route_key=?', (route_key,)).fetchone()
    if row is None or (as_of is not None and row['created_at'] > as_of.timestamp()):
        return None
    result = dict(row)
    result['input'] = json.loads(result.pop('input_json'))
    if digest(result['input']) != route_key or result['input']['news_id'] != result['news_id']:
        raise ValueError('routing_scope_changed')
    return result


from app.shared.llm.observation import observed, emit


@observed('recall')
def _recalled(conn, network, index, material, profile, encoder):
    # Reuse the exact full-index recall snapshot; partial retrieval must be tried again.
    for row in conn.execute('SELECT run_key FROM news_screening_run_v2 WHERE news_id=? ORDER BY created_at',
                            (material['material_id'],)).fetchall():
        prior = get_run(conn, row['run_key'])
        saved = prior['input']
        if (saved['network'] == network.input and saved['recall']['index_hash'] == index.index_hash
                and saved['recall']['retrieval_status'] == 'complete'):
            emit('recall_result','recall_result','returned',outcome='reused')
            return saved['recall']
    result=index.recall(material, profile, encoder=encoder)
    emit('recall_result','recall_result','returned',outcome=result['retrieval_status'])
    return result


def run_news_pipeline(conn, *, news_id, catalog, driver_ids, index, graph, profiles,
                      source_executor=None, shared_executor=None, screening_executor=None,
                      navigation_executor=None, eligibility_executor=None, encoder=None,
                      screening_batch=None, shared_submit=None,
                      mode='intraday_strict', target_eod_date=None):
    """Resume frozen stages independently, without hidden model/provider selection."""
    graph, profiles, driver_ids = deepcopy(graph), deepcopy(profiles), deepcopy(driver_ids)
    catalog_snapshot = catalog.model_dump(mode='json')
    scope = {}
    eligibility = {'status':'pending','record':None}
    selection_snapshot = None

    def prepare(material, profile, _inputs):
        nonlocal selection_snapshot
        selection_snapshot = deepcopy(material)
        index.validate_profiles(profiles)
        shared = propose_market_drivers(material, catalog)
        scope.update(news_id=news_id, source_input_hash=digest(material),
                     catalog=catalog_snapshot, driver_ids=driver_ids,
                     index_hash=index.index_hash, shared_recall=shared)
        def select_drivers(branch_conn):
            nonlocal eligibility
            try:
                eligibility=ensure_eligibility(branch_conn,news_id=news_id,catalog=catalog,
                    driver_ids=driver_ids,executor=eligibility_executor)
            except (ValueError,KeyError,TypeError) as exc:
                eligibility={'status':'input_invalid','record':None,'error':str(exc)[:300]}
            record=eligibility['record']
            if record is not None:
                scope['eligibility_input_hash']=record['input_hash']
            return ([d['driver_key'] for d in record['answer']['decisions'] if d['decision']=='include']
                    if eligibility['status']=='succeeded' else [])

        def targeted():
            source = traversal_source(material)
            network = Network(graph, profiles, source, screening_units(profile, source),
                              contract=getattr(screening_batch, 'contract', CONTRACT))
            recalled = _recalled(conn, network, index, material, profile, encoder)
            screened = run_screening(conn, network=network, recall=recalled, executor=screening_executor,
                                     batch_executor=screening_batch)
            key = screened['check_coverage']['run_key']
            scope['targeted_run_key'] = key
            navigation = {'status': 'pending', 'llm_calls': 0}
            if screened['status'] in {'complete', 'no_entry'} and (navigation_executor is not None or not screened['candidates']):
                navigation = navigate_run(conn, key, transport=navigation_executor)
            receipt = consume_run(conn, key)
            if receipt['status'] == 'complete':
                supersede_covered_runs(conn, key)
            return {**screened, 'screening_status':screened['status'],
                    'status':receipt['status'], 'navigation':navigation, 'consumption':receipt}

        return {'driver_keys':select_drivers, 'targeted':targeted}

    result = dispatch_profiled_channels(conn, news_id=news_id, catalog=catalog, driver_ids=driver_ids,
        prepare=prepare, source_executor=source_executor, shared_executor=shared_executor,
        shared_submit=shared_submit)
    result.update(route=None, cleanup_authorized=False)
    if 'targeted_run_key' in scope:
        scope['source_profile'] = result['source']
        key = digest(scope)
        with _transaction(conn):
            conn.execute('''INSERT OR IGNORE INTO news_routing_scope_v2
                (route_key,news_id,input_json,created_at) VALUES (?,?,?,?)''',
                (key,news_id,encoded(scope),time.time()))
            result['route'] = get_route(conn, key)
            if result['route']['input'] != scope:
                raise ValueError('immutable_routing_scope_collision')
    ready=eligibility['status']=='succeeded'
    record=eligibility['record']
    result['shared']['eligibility']={'status':eligibility['status'],
        'input_hash':record['input_hash'] if record is not None else None,
        'decided_at':record['decided_at'] if ready else None,
        'error':eligibility.get('error') or (record['error'] if record is not None else None)}
    result['shared']['mention_scan_complete']=bool(scope.get('shared_recall'))
    result['shared']['eligibility_complete']=ready
    branch_failed = bool(result['shared'].get('error'))
    result['shared']['unresolved_driver_keys']=(sorted(j['driver_key'] for j in result['shared']['jobs']
        if j['status']!='succeeded') if ready and not branch_failed else sorted(driver_ids))
    result['shared']['status']=('not_applicable' if ready and not branch_failed and not result['shared']['jobs'] else
        'complete' if ready and not result['shared']['unresolved_driver_keys'] else 'pending')
    from app.news_policy.lifecycle import assess_news
    result['completion']=assess_news(conn,news_id=news_id,graph=graph,profiles=profiles,
        index_hash=index.index_hash,driver_object_ids=list(driver_ids.values()),as_of=datetime.now(timezone.utc),
        screening_contract=getattr(screening_batch, 'contract', CONTRACT),
        mode=mode, target_eod_date=target_eod_date)
    result['coverage_complete']=result['completion']['status'] in {'related','unrelated','research'}
    result['cleanup_authorized']=result['completion']['cleanup_authorized']
    emit('article_outcome','article_outcome','returned',outcome=result['completion']['status'],
         shared_status=result['shared']['status'],targeted_status=result['targeted']['status'])
    from app.news_policy.personal_knowledge import queue_news
    result['personal_selection'] = queue_news(selection_snapshot, result)
    return result
