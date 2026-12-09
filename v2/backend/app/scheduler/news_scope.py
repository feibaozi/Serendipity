"""Resume only articles owned by durable pipeline manifests, never the raw backlog."""
import json
from datetime import datetime

from app.evidence.eligibility import evidence_timestamp


def pending_collected_news_ids(conn, *, cutoff: datetime, exclude_run_id: str) -> list[str]:
    if cutoff.tzinfo is None:
        raise ValueError('timezone_aware_news_cutoff_required')
    owned, completed = set(), set()
    for row in conn.execute(
        'SELECT config_json,summary_json FROM pipeline_run_v2 WHERE run_id<>?', (exclude_run_id,)
    ):
        config = json.loads(row['config_json'] or '{}')
        ids = config.get('collected_news_ids')
        if ids is None:
            continue
        if not isinstance(ids, list) or any(not isinstance(n, str) or not n.strip() for n in ids):
            raise ValueError('invalid_durable_news_scope')
        stamp = config.get('news_source_cutoff_at')
        if not stamp:
            continue
        previous_cutoff = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
        if previous_cutoff.tzinfo is None:
            raise ValueError('invalid_durable_news_cutoff')
        if previous_cutoff > cutoff:
            continue
        owned.update(ids)
        report = json.loads(row['summary_json'] or '{}').get('standard_news_daily_update') or {}
        # Only article-level closeout proves completion; a successful collection does not.
        for item in report.get('items', []):
            if (item['news_id'] in ids and not item.get('archive_error')
                    and (item.get('closeout') or {}).get('status') in {'related', 'unrelated'}):
                completed.add(item['news_id'])
    pending = sorted(owned - completed)
    if not pending:
        return []
    rows = conn.execute('''
        SELECT n.news_id,n.published_at FROM news_policy_raw_v2 n JOIN news_intake_state_v2 s USING(news_id)
        WHERE n.news_id IN (SELECT value FROM json_each(?)) AND s.lifecycle_status='active'
        ORDER BY n.news_id
    ''', (json.dumps(pending),))
    visible = []
    for row in rows:
        try:
            if evidence_timestamp(row['published_at'], source_time=True) > cutoff:
                continue
        except (ValueError, TypeError):
            # Keep invalid dates visible to the batch's existing diagnostic, not silently resolved.
            pass
        visible.append(row['news_id'])
    return visible
