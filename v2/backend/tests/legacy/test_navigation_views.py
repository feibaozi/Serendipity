from datetime import datetime, timezone, timedelta
import json
import pytest

from test_standard_news_daily import configured, executors
from test_matching_network import world, subject, Encoder
from app.news_policy.daily import run_daily_news
from app.news_policy.navigation_views import object_view, bound_node_view
from app.news_policy.projections import target_impacts, brief_impacts
from app.object_graph.service import node_context


def process(configured, tmp_path, disposition='related'):
    conn, _ = configured
    def model(task):
        ids = list(task['packet']['objects'])
        return {'raw': json.dumps({'groups': [{'direction': direction, 'path': 'Cause -> effect', 'condition': 'Conditional', 'objects': ids}
            for direction in ('positive','negative')] if disposition == 'related' else [],
            'unknown': ids if disposition == 'unknown' else [], 'excluded': ids if disposition == 'excluded' else []})}
    result = run_daily_news(conn, source_cutoff=datetime.now(timezone.utc), archive_root=tmp_path/'archive',
        executors=executors(navigation=model), tagger=lambda _: [], encoder=Encoder())
    assert result['status'] == 'complete'
    return conn


def test_bound_views_share_entire_frozen_result_without_numbers(configured, subject, tmp_path):
    conn = process(configured, tmp_path)
    now = datetime.now(timezone.utc)
    views = [bound_node_view(conn, domain, 'memory', config_hash=node_context(domain,'memory')[1], as_of=now)['object_view']
             for domain in ('alpha','beta')]
    assert views[0] == views[1]
    item = views[0]['items'][0]
    assert {g['direction'] for g in item['groups']} == {'positive','negative'}
    assert all(g['objects'] == [subject] for g in item['groups'])
    assert item['age_days'] > 14 and item['source']['kind'] == 'summary'
    assert not {'evaluation','relations','impact_ids'} & set(views[0])
    target = target_impacts(conn, target_type='domain', target_id='alpha', as_of=now)
    assert target['relation_count'] == 1 and 'numeric_evaluation' not in target
    assert 'evaluation' not in brief_impacts(conn, as_of=now, domain_id='alpha')


@pytest.mark.parametrize('disposition,count', [('unknown',1), ('excluded',0)])
def test_unknown_visible_excluded_hidden(configured, subject, tmp_path, disposition, count):
    conn = process(configured, tmp_path, disposition)
    data = object_view(conn, subject, as_of=datetime.now(timezone.utc))
    assert len(data['items']) == count
    if count:
        assert data['items'][0]['disposition'] == 'unknown' and not data['items'][0]['groups']


def test_observation_before_first_success_does_not_leak(configured, subject, tmp_path):
    before = datetime.now(timezone.utc)
    conn = process(configured, tmp_path)
    assert not object_view(conn, subject, as_of=before)['items']
    with pytest.raises(ValueError, match='timezone_aware'):
        object_view(conn, subject, as_of=before.replace(tzinfo=None))


def test_source_changed_blocks_read_without_generating(configured, subject, tmp_path):
    conn = process(configured, tmp_path)
    conn.execute("UPDATE news_policy_raw_v2 SET summary='changed text'")
    conn.commit()
    with pytest.raises(ValueError, match='input_changed'):
        object_view(conn, subject, as_of=datetime.now(timezone.utc))


def test_object_research_route_reads_exact_identity_without_initializing(configured, subject, tmp_path, monkeypatch):
    from fastapi import HTTPException
    from app.api import object_graph
    conn = process(configured, tmp_path)
    # Keep the fixture connection open across HTTP requests.
    class Connection:
        def execute(self, *args):
            return conn.execute(*args)
        def close(self):
            pass
    monkeypatch.setattr(object_graph, 'get_conn', Connection)
    before = conn.total_changes
    cutoff = datetime.now(timezone.utc)
    body = object_graph.read_object_research(subject, as_of=cutoff)
    assert body['object']['object_id'] == subject
    assert body['object_view']['items']
    assert body['object_view']['object_id'] == subject
    with pytest.raises(HTTPException) as missing:
        object_graph.read_object_research('missing', as_of=cutoff)
    assert missing.value.status_code == 404
    with pytest.raises(HTTPException) as naive:
        object_graph.read_object_research(subject, as_of=cutoff.replace(tzinfo=None))
    assert naive.value.status_code == 422
    assert conn.total_changes == before
