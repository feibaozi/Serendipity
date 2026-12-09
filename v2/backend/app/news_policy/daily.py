"""Daily batch over a published canonical graph, with explicit model executors."""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from app.news_policy.batch import run_news_batch
from app.news_policy.navigation import VERSION
from app.news_policy.lifecycle import assess_news
from app.news_policy.traversal import CONTRACT
from app.evidence.eligibility import evidence_timestamp
from app.object_graph.network import prepare_runtime, validate_current


@dataclass(frozen=True)
class NewsExecutors:
    source: Callable
    eligibility: Callable
    shared: Callable
    screening: Callable | None
    navigation: Callable
    screening_batch: object | None = None

    def __post_init__(self):
        if (any(not callable(getattr(self,name)) for name in ('source','eligibility','shared'))
                or not (callable(self.screening) or callable(getattr(self.screening_batch,'execute',None)))
                or not callable(self.navigation)):
            raise ValueError('all_news_executors_required')


def run_daily_news(conn, *, source_cutoff, archive_root, executors: NewsExecutors, tagger, encoder=None,
                   runtime=None, news_ids=None, rematch_current_graph=False, article_map=None, contract_for=None,
                   mode=None, intraday_strict=None, target_eod_date=None):
    """Models own transport only; the existing batch owns reservations and cleanup."""
    if conn.in_transaction:
        raise ValueError('batch_requires_idle_connection')
    if source_cutoff.tzinfo is None or source_cutoff > datetime.now(timezone.utc):
        raise ValueError('nonfuture_timezone_aware_source_cutoff_required')
    if rematch_current_graph and news_ids is not None:
        raise ValueError('graph_rematch_cannot_override_news_scope')
    try:
        if runtime is None: runtime = prepare_runtime(conn, tagger=tagger)
        else: validate_current(conn,runtime)
    except (LookupError, ValueError) as exc:
        return {'status': 'blocked', 'quality_status': 'blocked',
                'error_code': str(exc).split(':', 1)[0], 'error': str(exc),
                'source_cutoff': source_cutoff.isoformat(), 'writes_performed': False,
                'cleanup_authorized': False}
    if rematch_current_graph:
        # This explicit maintenance task inspects local coverage only; daily collection never enters here.
        news_ids = []
        checked_at = datetime.now(timezone.utc)
        for row in conn.execute('''SELECT n.news_id,n.published_at FROM news_policy_raw_v2 n
            JOIN news_intake_state_v2 s USING(news_id) WHERE s.lifecycle_status='active'
            AND EXISTS (SELECT 1 FROM news_screening_run_v2 r
                JOIN news_screening_consumption_v2 c USING(run_key)
                WHERE r.news_id=n.news_id AND c.status='complete')
            ORDER BY n.news_id''').fetchall():
            try:
                if evidence_timestamp(row['published_at'], source_time=True) > source_cutoff:
                    continue
            except (ValueError, TypeError):
                pass  # The batch reports invalid source dates instead of silently resolving them.
            coverage = assess_news(conn, news_id=row['news_id'], graph=runtime['graph'],
                profiles=runtime['profiles'], index_hash=runtime['index'].index_hash,
                driver_object_ids=list(runtime['driver_ids'].values()),
                as_of=checked_at, source_cutoff=source_cutoff,
                screening_contract=(contract_for(conn,row['news_id']) if contract_for
                                    else getattr(executors.screening_batch, 'contract', CONTRACT)))
            if coverage['status'] == 'pending':
                news_ids.append(row['news_id'])
    result = run_news_batch(conn, catalog=runtime['catalog'], driver_ids=runtime['driver_ids'],
        index=runtime['index'], graph=runtime['graph'], profiles=runtime['profiles'],
        source_cutoff=source_cutoff, archive_root=archive_root, encoder=encoder,
        source_executor=executors.source, eligibility_executor=executors.eligibility,
        shared_executor=executors.shared, screening_executor=executors.screening,
        navigation_executor=executors.navigation, screening_batch=executors.screening_batch,
        scope_guard=lambda: validate_current(conn, runtime),news_ids=news_ids,article_map=article_map,contract_for=contract_for,
        mode=mode, intraday_strict=intraday_strict, target_eod_date=target_eod_date)
    return {**result,
            'source_scope': 'current_graph_unresolved' if rematch_current_graph else result['source_scope'],
            'network_id': runtime['network_id'], 'network_revision': runtime['revision'],
            'index_hash': runtime['index'].index_hash,
            'navigation_contract': VERSION}
