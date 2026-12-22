"""Current-scope article closeout, without legacy matching-ledger admission."""
from datetime import datetime, timedelta, timezone

from app.evidence.eligibility import evidence_timestamp
from app.news_policy.consumption import _consumed, protected_news_ids as screening_holds
from app.news_policy.driver_eligibility import coverage_states, get_eligibility
from app.news_policy.event_profile import make_material, traversal_source, screening_units
from app.news_policy.event_profile_store import get_profile
from app.news_policy.screening_store import _transaction, get_run
from app.news_policy.traversal import Network, CONTRACT, digest
from app.object_graph.market_drivers import load_catalog


def _table_exists(conn, table_name: str) -> bool:
    return bool(
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        ).fetchone()
    )


def _referenced(conn, news_id):
    clauses: list[str] = []
    params: list[str] = []
    if _table_exists(conn, 'raw_evidence_v2'):
        clauses.append(
            "SELECT 1 FROM raw_evidence_v2 WHERE "
            "json_extract(CASE WHEN json_valid(llm_extract_json) THEN llm_extract_json ELSE '{}' END, "
            "'$.source_news_id')=?"
        )
        params.append(news_id)
    if _table_exists(conn, 'catalyst_event_v2'):
        clauses.append('SELECT 1 FROM catalyst_event_v2 WHERE news_id=?')
        params.append(news_id)
    if _table_exists(conn, 'news_archive_index_v2'):
        clauses.append('SELECT 1 FROM news_archive_index_v2 WHERE news_id=?')
        params.append(news_id)
    if _table_exists(conn, 'news_object_reading_v2'):
        clauses.append("SELECT 1 FROM news_object_reading_v2 WHERE news_id=? AND relation_level<>'unrelated'")
        params.append(news_id)
    if _table_exists(conn, 'standard_text_relation_v2') and _table_exists(conn, 'news_standard_reading_v2'):
        clauses.append(
            'SELECT 1 FROM standard_text_relation_v2 r '
            'JOIN news_standard_reading_v2 n USING(reading_id) WHERE n.news_id=?'
        )
        params.append(news_id)
    if _table_exists(conn, 'news_navigation_job_v2'):
        clauses.append(
            "SELECT 1 FROM news_navigation_job_v2 WHERE news_id=? AND status='succeeded' "
            "AND (json_array_length(raw_answer,'$.groups')>0 OR json_array_length(raw_answer,'$.unknown')>0)"
        )
        params.append(news_id)
    if not clauses:
        return False
    return bool(conn.execute(' UNION ALL '.join(clauses) + ' LIMIT 1', tuple(params)).fetchone())


def assess_news(conn, *, news_id, graph, profiles, index_hash, driver_object_ids, as_of,
                source_cutoff=None, screening_contract=CONTRACT,
                mode='intraday_strict', target_eod_date=None):
    """Read and revalidate the caller's exact current scope; never choose latest as a substitute."""
    from app.data_history.news_lifecycle import RETENTION_DAYS
    from app.news_policy.pipeline import get_route
    from app.platform_data.news_import import news_available_at_cutoff
    if as_of.tzinfo is None or as_of > datetime.now(timezone.utc):
        raise ValueError('nonfuture_timezone_aware_cutoff_required')
    source_cutoff = as_of if source_cutoff is None else source_cutoff
    if source_cutoff.tzinfo is None or source_cutoff > as_of:
        raise ValueError('source_cutoff_must_not_exceed_processing_cutoff')
    result = {'news_id':news_id,'status':'pending','action':'retain',
              'reason':'processing_incomplete','cleanup_authorized':False}
    intake = conn.execute('SELECT * FROM news_intake_state_v2 WHERE news_id=?',(news_id,)).fetchone()
    raw = conn.execute('SELECT * FROM news_policy_raw_v2 WHERE news_id=?',(news_id,)).fetchone()
    if intake is not None and intake['lifecycle_status']=='expired' and raw is None:
        return {**result,'action':'already_expired','reason':'source_expired'}
    if raw is None or intake is None:
        return {**result,'reason':'source_not_retained'}
    try:
        source = get_profile(conn,news_id,as_of=as_of)
        if source is None or source['status']!='succeeded' or digest(make_material(dict(raw)))!=source['input_hash']:
            return {**result,'reason':'source_not_frozen_or_changed'}
        if mode == 'eod_research' and not raw['published_at']:
            avail, reason = news_available_at_cutoff(
                conn, news_id, source_cutoff, mode='eod_research', target_eod_date=target_eod_date
            )
            if not avail:
                return {**result, 'reason': reason or 'source_after_cutoff'}
        elif evidence_timestamp(raw['published_at'],source_time=True)>source_cutoff:
            return {**result,'reason':'source_after_cutoff'}
        text_source = traversal_source(source['material'])
        network = Network(graph,profiles,text_source,screening_units(source['profile'],text_source),
                          contract=screening_contract)
        market = coverage_states(conn,news_id=news_id,driver_object_ids=driver_object_ids,as_of=as_of).get(news_id)
        if market is None:
            return {**result,'reason':'market_processing_incomplete'}
        eligibility = get_eligibility(conn,news_id,as_of=as_of)
        source_stamp = {'status':'succeeded', **{key:source[key] for key in
            ('input_hash','prompt_version','schema_version','decided_at')}}
        current_receipt = None
        for row in conn.execute('SELECT route_key FROM news_routing_scope_v2 WHERE news_id=?', (news_id,)):
            route = get_route(conn,row['route_key'],as_of=as_of)
            if route is None:
                continue
            packet = route['input']
            run = get_run(conn,packet['targeted_run_key'],as_of=as_of)
            if (packet['source_input_hash']!=source['input_hash'] or packet['index_hash']!=index_hash
                    or packet['source_profile']!=source_stamp
                    or packet['catalog']!=load_catalog().model_dump(mode='json')
                    or packet['driver_ids']!=eligibility['input']['driver_ids']
                    or packet.get('eligibility_input_hash')!=eligibility['input_hash']
                    or run is None or run['input']['network']!=network.input
                    or run['input']['recall']['index_hash']!=index_hash):
                continue
            receipt = _consumed(conn,run['run_key'],as_of)
            if receipt is not None:
                current_receipt = receipt
                break
        if current_receipt is None:
            return {**result,'reason':'current_targeted_scope_incomplete'}
        related = market=='related' or any(r['status']=='related' for r in current_receipt['result']['objects'])
        if related:
            return {**result,'status':'related','reason':'validated_influence'}
        if any(r['status']=='unknown' for r in current_receipt['result']['objects']):
            return {**result,'status':'research','reason':'navigation_pending_research'}
        result['status']='unrelated'
        # Old scope holds prevent deletion, not completion of a validated current scope.
        if news_id in screening_holds(conn,as_of=as_of,news_id=news_id):
            return {**result,'reason':'other_targeted_scope_unresolved'}
        if _referenced(conn,news_id):
            return {**result,'reason':'referenced'}
        if evidence_timestamp(intake['first_seen_at']) > as_of-timedelta(days=RETENTION_DAYS):
            return {**result,'reason':'retention_not_elapsed'}
        return {**result,'reason':'verified_unrelated_and_expired','cleanup_authorized':True}
    except (ValueError,KeyError,TypeError) as exc:
        return {**result,'status':'pending','reason':'validation_failed','error':str(exc)}


def finalize_news(conn, *, scope_guard=None, **context):
    """Recheck and delete atomically; no models, legacy match rows, or provider discovery."""
    with _transaction(conn):
        if scope_guard is not None:
            scope_guard()
        result = assess_news(conn,**context)
        if not result['cleanup_authorized']:
            return result
        news_id = context['news_id']
        # Empty shared packets have no raw FK and contain text; reclaim them in this same transaction.
        conn.execute('DELETE FROM market_driver_reading_v2 WHERE news_id=?',(news_id,))
        conn.execute('DELETE FROM news_navigation_pair_v2 WHERE news_id=?',(news_id,))
        conn.execute('DELETE FROM news_navigation_job_v2 WHERE news_id=?',(news_id,))
        conn.execute('DELETE FROM news_navigation_lease_v2 WHERE news_id=?',(news_id,))
        conn.execute('DELETE FROM news_policy_raw_v2 WHERE news_id=?',(news_id,))
        conn.execute("UPDATE news_intake_state_v2 SET lifecycle_status='expired',expired_at=? WHERE news_id=?",
                     (context['as_of'].isoformat(),news_id))
        return {**result,'action':'expired'}
