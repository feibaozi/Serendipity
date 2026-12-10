"""Frozen-context batch: process all selected news, archive, then close out."""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import json
from contextlib import closing
from app.shared.llm.observation import current, bind, emit, phase

from app.data_history.news_archive import archive_news_records
from app.evidence.eligibility import evidence_timestamp
from app.news_policy.driver_repository import validate_driver_identity
from app.news_policy.lifecycle import assess_news, finalize_news
from app.news_policy.pipeline import run_news_pipeline
from app.news_policy.traversal import CONTRACT, digest
from app.object_graph.market_drivers import load_required_driver_ids
from app.platform_data.news_import import (
    EOD_RESEARCH_NOTICE,
    SHANGHAI_TZ,
    news_available_at_cutoff,
    news_qdc_time_metadata,
)


def run_news_batch(conn, *, catalog, driver_ids, index, graph, profiles, source_cutoff, archive_root,
                   source_executor=None, eligibility_executor=None, shared_executor=None,
                   screening_executor=None, navigation_executor=None, encoder=None, scope_guard=None,
                   screening_batch=None, news_ids=None, article_map=None, contract_for=None,
                   mode=None, intraday_strict=None, target_eod_date=None):
    """The caller owns the initialized DB, current graph/index and explicit executors."""
    if conn.in_transaction:
        raise ValueError('batch_requires_idle_connection')
    if mode is not None and mode not in {'intraday_strict', 'eod_research'}:
        raise ValueError(f'unsupported_batch_mode:{mode}')
    if intraday_strict is True and mode == 'eod_research':
        raise ValueError('conflicting_intraday_strict_and_eod_mode')
    effective_mode = 'eod_research' if (mode == 'eod_research' or intraday_strict is False) else 'intraday_strict'
    if news_ids is not None:
        if not isinstance(news_ids,list) or any(not isinstance(n,str) or not n.strip() for n in news_ids):
            raise ValueError('invalid_explicit_news_ids')
        news_ids = list(dict.fromkeys(news_ids))
    started = datetime.now(timezone.utc)
    if source_cutoff.tzinfo is None or source_cutoff > started:
        raise ValueError('nonfuture_timezone_aware_source_cutoff_required')
    effective_eod_date = (
        str(target_eod_date).strip()[:10]
        if target_eod_date
        else source_cutoff.astimezone(SHANGHAI_TZ).date().isoformat()
    )
    if scope_guard is not None:
        scope_guard()
    graph, profiles, driver_ids = deepcopy(graph), deepcopy(profiles), deepcopy(driver_ids)
    catalog = catalog.model_copy(deep=True)
    index_hash = index.index_hash
    index.validate_profiles(profiles)
    required = load_required_driver_ids(conn)
    if len(driver_ids)!=len(required) or set(driver_ids.values())!=set(required):
        raise ValueError('complete_current_driver_scope_required')
    if set(driver_ids)!={d.key for d in catalog.drivers}:
        raise ValueError('invalid_batch_driver_map')
    for driver in catalog.drivers:
        validate_driver_identity(conn,{'object_id':driver_ids[driver.key],'profile':driver.model_dump(mode='json')})
    scope = {'graph':graph,'profiles':profiles,'index_hash':index_hash,
             'catalog':catalog.model_dump(mode='json'),'driver_ids':driver_ids}
    scope_hash = digest(scope)

    def unchanged():
        if scope_guard is not None:
            scope_guard()
        index.validate_profiles(profiles)
        if index.index_hash!=index_hash:
            raise ValueError('batch_scope_changed')

    report = {'status':'complete','scope_hash':scope_hash,'source_cutoff':source_cutoff.isoformat(),
        'mode': effective_mode, 'intraday_strict': effective_mode == 'intraday_strict',
        'target_eod_date': effective_eod_date if effective_mode == 'eod_research' else None,
        'selected_count':0,'pending_count':0,'related_count':0,'unrelated_count':0,'research_count':0,
        'expired_count':0,'archived_count':0,'items':[],'skipped':[],'errors':[]}
    report['source_scope'] = 'all_retained_sources' if news_ids is None else 'explicit_news_ids'
    report['cleanup_authorized'] = news_ids is None
    query = '''SELECT n.news_id,n.published_at,s.first_seen_at FROM news_policy_raw_v2 n
        JOIN news_intake_state_v2 s USING(news_id) WHERE s.lifecycle_status='active' '''
    params = ()
    if news_ids is not None:
        query += ' AND n.news_id IN (SELECT value FROM json_each(?))'
        params = (json.dumps(news_ids),)
    rows = conn.execute(query+' ORDER BY s.first_seen_at,n.news_id',params).fetchall()
    if news_ids is not None and {r['news_id'] for r in rows}!=set(news_ids):
        raise ValueError('explicit_news_ids_not_retained')
    selected = []
    selected_time_meta = {}
    for row in rows:
        try:
            observed = evidence_timestamp(row['first_seen_at'])
            qdc_meta = news_qdc_time_metadata(conn, row['news_id'])
            if effective_mode == 'eod_research' and qdc_meta is not None and not qdc_meta['intraday_usable']:
                available, reason = news_available_at_cutoff(
                    conn,
                    row['news_id'],
                    source_cutoff,
                    mode='eod_research',
                    target_eod_date=effective_eod_date,
                )
                if not available:
                    report['skipped'].append({'news_id': row['news_id'], 'reason': reason})
                    continue
                if observed > started:
                    report['skipped'].append({'news_id': row['news_id'], 'reason': 'after_batch_cutoff'})
                else:
                    selected.append(row['news_id'])
                    selected_time_meta[row['news_id']] = {
                        'intraday_usable': False,
                        'available_date': qdc_meta['available_date'],
                        'time_scope': 'eod_research_only',
                        'time_scope_notice': EOD_RESEARCH_NOTICE,
                    }
            else:
                publication = evidence_timestamp(row['published_at'],source_time=True)
                available, reason = news_available_at_cutoff(
                    conn,
                    row['news_id'],
                    source_cutoff,
                    mode=effective_mode,
                    target_eod_date=effective_eod_date,
                )
                if not available:
                    report['skipped'].append({'news_id': row['news_id'], 'reason': reason})
                    continue
                if publication>source_cutoff or observed>started:
                    report['skipped'].append({'news_id':row['news_id'],'reason':'after_batch_cutoff'})
                else:
                    selected.append(row['news_id'])
                    selected_time_meta[row['news_id']] = {
                        'intraday_usable': True if qdc_meta is None else bool(qdc_meta['intraday_usable']),
                        'available_date': qdc_meta['available_date'] if qdc_meta else str(row['published_at'])[:10],
                        'time_scope': 'intraday_exact',
                        'time_scope_notice': None,
                    }
        except (ValueError,TypeError) as exc:
            report['skipped'].append({'news_id':row['news_id'],'reason':'invalid_source_time','error':str(exc)})
    report['selected_count'] = len(selected)
    archive_root = Path(archive_root)

    def scope_valid():
        try:
            unchanged()
            return True
        except (ValueError,KeyError,TypeError) as exc:
            report.update(status='scope_changed',pending_count=len(selected)-report['related_count']-report['unrelated_count']-report['research_count'])
            report['errors'].append(str(exc))
            return False

    def process(worker_conn, news_id, screening, shared_submit=None):
        item = {'news_id':news_id, **(selected_time_meta.get(news_id) or {})}
        if getattr(screening, 'halted', False):
            item['processing'] = {'status': 'pending', 'reason': 'screening_service_unavailable'}
            return item
        try:
            result = run_news_pipeline(worker_conn,news_id=news_id,catalog=catalog,driver_ids=driver_ids,
                index=index,graph=graph,profiles=profiles,source_executor=source_executor,
                eligibility_executor=eligibility_executor,shared_executor=shared_executor,
                screening_executor=screening_executor,navigation_executor=navigation_executor,encoder=encoder,
                screening_batch=screening, shared_submit=shared_submit,
                mode=effective_mode, target_eod_date=effective_eod_date)
            item['processing'] = result['completion']
        except Exception as exc:
            if worker_conn.in_transaction:
                worker_conn.rollback()
            item['processing'] = {'status':'pending','reason':'pipeline_failed',
                                  'error':type(exc).__name__+': '+str(exc)[:500]}
        return item

    def serial():
        for news_id in selected:
            context=current.get()
            with bind(context[0] if context else None,news_id):
                item=process(conn, news_id, screening_batch)
            yield news_id, item

    results = article_map(selected, process) if article_map is not None else serial()
    with closing(results):
        try:
            for _, item in results:
                report['items'].append(item)
                if not scope_valid():
                    return report
        except Exception as exc:
            report.update(status='partial', pending_count=len(selected), cleanup_authorized=False)
            report['errors'].append('workflow_failed: '+type(exc).__name__+': '+str(exc)[:300])
            return report

    # No cleanup starts until every selected article has had its processing attempt.
    emit('closeout','batch_closeout','running',selected_count=len(selected))
    checked_at = datetime.now(timezone.utc)
    for item in report['items']:
        if item['processing']['status']!='pending':
            item['processing'] = assess_news(conn,news_id=item['news_id'],graph=graph,profiles=profiles,
                index_hash=index_hash,driver_object_ids=list(driver_ids.values()),
                as_of=checked_at,source_cutoff=source_cutoff,
                screening_contract=(contract_for(conn,item['news_id']) if contract_for
                                    else getattr(screening_batch, 'contract', CONTRACT)),
                mode=effective_mode, target_eod_date=effective_eod_date)
    related = [item for item in report['items'] if item['processing']['status']=='related']
    for offset in range(0,len(related),500):
        group = related[offset:offset+500]
        if not scope_valid():
            return report
        try:
            with phase('archive'):
                archived = archive_news_records(conn=conn,news_ids=[r['news_id'] for r in group],
                    limit=len(group),archive_root=archive_root)
            report['archived_count'] += archived['archived_count']
        except Exception as exc:
            for item in group:
                item['archive_error'] = type(exc).__name__+': '+str(exc)[:500]
            report['errors'].append('archive_failed: '+str(exc)[:500])

    cutoff = datetime.now(timezone.utc)
    for item in report['items']:
        if not scope_valid():
            return report
        if item['processing']['status']=='pending' or 'archive_error' in item:
            item['closeout'] = {'status':'pending','action':'retain','reason':'processing_or_archive_pending'}
        elif news_ids is not None:
            item['closeout'] = {'status':item['processing']['status'],'action':'retain',
                                'reason':'explicit_scope_no_cleanup','cleanup_authorized':False}
        else:
            try:
                item['closeout'] = finalize_news(conn,news_id=item['news_id'],graph=graph,profiles=profiles,
                    index_hash=index_hash,driver_object_ids=list(driver_ids.values()),
                    as_of=cutoff,source_cutoff=source_cutoff,scope_guard=scope_guard,
                    screening_contract=(contract_for(conn,item['news_id']) if contract_for
                                        else getattr(screening_batch, 'contract', CONTRACT)),
                    mode=effective_mode, target_eod_date=effective_eod_date)
            except Exception as exc:
                item['closeout'] = {'status':'pending','action':'retain','reason':'closeout_failed',
                                    'error':type(exc).__name__+': '+str(exc)[:500]}
        state = item['closeout']
        context=current.get()
        with bind(context[0] if context else None,item['news_id']):
            emit('closeout','article_closeout','returned',outcome=state['status'],action=state['action'],
                 reason=state.get('reason'))
        report[state['status']+'_count'] += 1
        report['expired_count'] += int(state['action']=='expired')
    if report['pending_count'] or report['errors'] or any(r['reason']=='invalid_source_time' for r in report['skipped']):
        report['status']='partial'
    emit('closeout','batch_closeout','returned',outcome=report['status'],pending_count=report['pending_count'],
         archived_count=report['archived_count'])
    return report
