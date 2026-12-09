from copy import deepcopy
from datetime import datetime, timedelta, timezone
from importlib import import_module

import pytest

from test_screening_store import world, recall
from app.db import connection
from app.news_policy.screening_store import get_run, run_screening
from app.news_policy.traversal import Network


def module():
    return import_module('app.news_policy.consumption')


def cutoff():
    return datetime.now(timezone.utc) + timedelta(seconds=1)


def scope(conn, net, *, index='new', entries=None, execute=True):
    recalled = {**recall(net, entries), 'index_hash': index}
    result = run_screening(conn, network=net, recall=recalled,
        executor=(lambda _: {'decision': 'exclude'}) if execute else None)
    key = result['check_coverage']['run_key']
    module().consume_run(conn, key)
    return key


@pytest.fixture
def pair(world):
    conn = connection.get_conn()
    old = scope(conn, world, index='old', execute=False)
    before = get_run(conn, old)
    new = scope(conn, world)
    yield conn, old, new, before
    conn.close()


def test_explicit_covering_replacement_releases_only_old_scope_hold(world, pair):
    conn, old, new, before = pair
    assert world.source['news_id'] in module().protected_news_ids(conn, as_of=cutoff())
    first = module().supersede_run(conn, old, new)
    assert first == module().supersede_run(conn, old, new)
    assert get_run(conn, old) == before
    assert world.source['news_id'] not in module().protected_news_ids(conn, as_of=cutoff())
    assert conn.execute('SELECT COUNT(*) FROM news_screening_supersession_v2').fetchone()[0] == 1


def test_replacement_does_not_apply_before_its_real_creation_time(world, pair):
    conn, old, new, _ = pair
    earlier = datetime.now(timezone.utc)
    module().supersede_run(conn, old, new)
    assert world.source['news_id'] in module().protected_news_ids(conn, as_of=earlier)


def test_superseded_scope_cannot_resume_old_work(world, pair):
    conn, old, new, _ = pair
    module().supersede_run(conn, old, new)
    with pytest.raises(ValueError, match='screening_scope_superseded'):
        scope(conn, world, index='old')


def test_pending_replacement_is_not_exit_evidence(world):
    conn = connection.get_conn()
    try:
        old = scope(conn, world, index='old', execute=False)
        new = scope(conn, world, execute=False)
        with pytest.raises(ValueError, match='replacement_not_consumed'):
            module().supersede_run(conn, old, new)
    finally:
        conn.close()


@pytest.mark.parametrize('change', ['profile', 'edge', 'entry'])
def test_incomplete_coverage_cannot_replace_old_scope(world, change):
    conn = connection.get_conn()
    try:
        old = scope(conn, world, index='old', execute=False)
        graph, profiles = deepcopy(world.graph), deepcopy(world.profiles)
        if change == 'profile':
            profiles['b']['identity']['name'] = 'Changed identity'
        if change == 'edge':
            graph['edges'] = []
        new_net = Network(graph, profiles, world.source, world.events)
        new = scope(conn, new_net, entries=['b'] if change == 'entry' else None)
        with pytest.raises(ValueError, match='replacement_scope_not_covering'):
            module().supersede_run(conn, old, new)
    finally:
        conn.close()


def test_changed_replacement_restores_protection(world, pair):
    conn, old, new, _ = pair
    module().supersede_run(conn, old, new)
    conn.execute("UPDATE news_screening_consumption_v2 SET state_hash='changed' WHERE run_key=?", (new,))
    conn.commit()
    assert world.source['news_id'] in module().protected_news_ids(conn, as_of=cutoff())


def test_original_exit_proof_cannot_be_repointed(world, pair):
    conn, old, new, _ = pair
    module().supersede_run(conn, old, new)
    later = scope(conn, world, index='later')
    with pytest.raises(ValueError, match='immutable_supersession_changed'):
        module().supersede_run(conn, old, later)


def test_changed_old_snapshot_restores_protection(world, pair):
    conn, old, new, _ = pair
    module().supersede_run(conn, old, new)
    conn.execute('UPDATE news_screening_run_v2 SET updated_at=updated_at+0.001 WHERE run_key=?', (old,))
    conn.commit()
    assert world.source['news_id'] in module().protected_news_ids(conn, as_of=cutoff())


def test_no_entry_can_exit_only_when_covering_scope_is_consumed(world):
    conn = connection.get_conn()
    try:
        old = scope(conn, world, index='old', entries=[])
        new = scope(conn, world)
        module().supersede_run(conn, old, new)
        assert world.source['news_id'] not in module().protected_news_ids(conn, as_of=cutoff())
    finally:
        conn.close()


def test_later_expansion_keeps_original_exit_proof(world, pair):
    conn, old, new, _ = pair
    first = module().supersede_run(conn, old, new)
    later = scope(conn, world, index='later')
    module().supersede_covered_runs(conn, later)
    assert first == module().supersede_run(conn, old, new)
    assert world.source['news_id'] not in module().protected_news_ids(conn, as_of=cutoff())


def test_uncovered_additional_scope_still_protects_news(world, pair):
    conn, old, new, _ = pair
    module().supersede_run(conn, old, new)
    graph = deepcopy(world.graph)
    graph['edges'].append({**graph['edges'][0], 'id': 'ab2', 'mechanism': 'Additional exposure'})
    scope(conn, Network(graph, world.profiles, world.source, world.events), index='unresolved',
          entries=['a', 'b'], execute=False)
    assert world.source['news_id'] in module().protected_news_ids(conn, as_of=cutoff())


def test_real_cleanup_requires_exit_plus_market_coverage_and_retention(world, pair):
    from app.data_history.news_lifecycle import _expire_unmatched_news
    from app.news_policy.matching_repository import record_match
    from app.news_policy.driver_eligibility import ensure_eligibility
    from app.object_graph.market_drivers import load_catalog, register_catalog
    from test_driver_eligibility import response
    conn, old, new, _ = pair
    catalog = load_catalog()
    ids = register_catalog(conn, catalog)
    conn.execute("UPDATE news_intake_state_v2 SET first_seen_at='2026-09-01T10:00:00+08:00'")
    conn.commit()
    ensure_eligibility(conn, news_id=world.source['news_id'], catalog=catalog, driver_ids=ids,
        executor=lambda task: response(task['packet']))
    record_match(news_id=world.source['news_id'], target_type='domain', target_id='fixture',
        input_hash='fixture', text_level='summary', model='fixture', prompt_version='fixture',
        schema_version='fixture', match_result='no_relation', decided_at='2026-09-02T10:00:00+08:00')
    def expire():
        return _expire_unmatched_news(scopes={'fixture': [{'target_type': 'domain', 'target_id': 'fixture'}]},
            cutoff=cutoff(), source_cutoff=cutoff(), driver_object_ids=list(ids.values()))
    assert expire()['expired_count'] == 0
    module().supersede_run(conn, old, new)
    assert expire()['expired_count'] == 1
    assert conn.execute('SELECT COUNT(*) FROM news_screening_supersession_v2').fetchone()[0] == 0
    assert conn.execute('SELECT lifecycle_status FROM news_intake_state_v2').fetchone()[0] == 'expired'
