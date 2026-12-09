from datetime import datetime, timedelta, timezone
from importlib import import_module
import json
import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.knowledge.change_set_repository import register_knowledge_change_set, get_knowledge_change_set
from app.knowledge.knowledge_rollback import rollback_knowledge_change_set
from app.news_policy.daily import run_daily_news
from test_standard_news_daily import configured, executors
from test_matching_network import world, subject, Encoder


def module():
    return import_module('app.knowledge.standard_text_patch')


def seed_historical_readings(conn):
    """Protected historical knowledge fixture, not the current daily execution path."""
    from app.news_policy.standard_readings import ensure_reading
    from app.news_policy.standard_relations import admit_run
    from test_standard_readings import answer
    from app.news_policy.screening_store import get_run
    for row in conn.execute("SELECT run_key FROM news_screening_run_v2 WHERE status='complete'").fetchall():
        key=row[0]
        for job in get_run(conn,key)['result']['reading_jobs']:
            ensure_reading(conn,run_key=key,object_id=job['object_id'],executor=lambda _:{'raw':json.dumps(answer()),'model':'historical_fixture'})
        admit_run(conn,key)


@pytest.fixture
def bridge(configured, tmp_path, monkeypatch):
    conn, _ = configured
    root = tmp_path / 'vault'
    root.mkdir()
    for name in ('README.md', 'SCHEMA.md', 'index.md', 'log.md'):
        (root / name).write_text('# ' + name + '\n', encoding='utf-8')
    result = run_daily_news(conn, source_cutoff=datetime.now(timezone.utc), archive_root=tmp_path / 'archive',
        executors=executors(), tagger=lambda _: [], encoder=Encoder())
    assert result['status'] == 'complete'
    seed_historical_readings(conn)
    relation = conn.execute('SELECT * FROM standard_text_relation_v2').fetchone()
    return conn, root, relation['relation_id']


def preview(bridge, **kwargs):
    _, root, relation_id = bridge
    return module().build_standard_text_patch_preview(relation_id=relation_id, vault_path=str(root), **kwargs)


def accept(bridge, draft=None, **changes):
    _, root, relation_id = bridge
    draft = draft or preview(bridge)
    return module().accept_standard_text_patch(relation_id=relation_id, vault_path=str(root),
        as_of=draft['as_of'], change_set_id=draft['change_set_id'], confirm_write=True, **changes)


def test_preview_is_deterministic_complete_and_does_not_write_vault_or_old_evidence(bridge):
    conn, root, _ = bridge
    before = {p.name: p.read_text(encoding='utf-8') for p in root.iterdir()}
    first = preview(bridge)
    assert first == preview(bridge)
    assert first['status'] == 'previewed'
    assert first['scope_type'] == 'relation' and first['source_kind'] == 'standard_text_relation'
    assert len(first['operations']) == 5
    assert first['counts']['create_count'] == 2
    assert first['counts']['link_proposal_count'] == 1
    assert first['counts']['unchanged_count'] == 0
    assert first['formal_score_impact'] is False and first['llm_calls'] == 0
    assert before == {p.name: p.read_text(encoding='utf-8') for p in root.iterdir()}
    contents = '\n'.join(item['content'] for item in first['operations'])
    assert 'Demand may improve' in contents and 'Costs may increase' in contents
    assert 'positive' in contents and 'negative' in contents
    assert 'An event occurred.' in contents
    assert '原文片段：' in first['operations'][1]['content']
    assert first['operations'][1]['path'] in first['operations'][3]['content']
    assert conn.execute('SELECT COUNT(*) FROM evidence_relation_v2').fetchone()[0] == 0
    assert conn.execute('SELECT COUNT(*) FROM raw_evidence_v2').fetchone()[0] == 0


def test_accept_reuses_change_sets_and_rollback_and_is_idempotent(bridge):
    _, root, _ = bridge
    initial = {p.name: p.read_text(encoding='utf-8') for p in root.iterdir()}
    draft = preview(bridge)
    stored = register_knowledge_change_set(draft, str(root))
    assert stored['source_kind'] == 'standard_text_relation'
    accepted = accept(bridge, draft)
    assert accepted['status'] == 'accepted' and accepted['rollback_available']
    assert len(accepted['written_paths']) == 5
    assert accept(bridge, draft)['write_performed'] is False
    rolled = rollback_knowledge_change_set(change_set_id=draft['change_set_id'], vault_path=str(root), confirm_rollback=True)
    assert rolled['status'] == 'rolled_back'
    for name, text in initial.items():
        assert (root / name).read_text(encoding='utf-8') == text
    assert not list((root / '01_Sources').rglob('*.md'))


def test_reject_only_records_decision_and_cannot_be_accepted(bridge):
    _, root, relation_id = bridge
    draft = preview(bridge)
    register_knowledge_change_set(draft, str(root))
    result = module().reject_standard_text_patch(relation_id=relation_id, vault_path=str(root),
        as_of=draft['as_of'], change_set_id=draft['change_set_id'])
    assert result['status'] == 'rejected'
    assert not (root / '01_Sources').exists()
    with pytest.raises(ValueError):
        accept(bridge, draft)


def test_accept_requires_confirmation_and_checks_scope_identity(bridge):
    _, root, relation_id = bridge
    draft = preview(bridge)
    register_knowledge_change_set(draft, str(root))
    with pytest.raises(ValueError):
        module().accept_standard_text_patch(relation_id=relation_id, vault_path=str(root),
            as_of=draft['as_of'], change_set_id=draft['change_set_id'], confirm_write=False)
    accept(bridge, draft)
    with pytest.raises(ValueError):
        module().accept_standard_text_patch(relation_id='stdrel_' + '0' * 24, vault_path=str(root),
            as_of=draft['as_of'], change_set_id=draft['change_set_id'], confirm_write=True)


@pytest.mark.parametrize('tamper', ['raw', 'answer'])
def test_changed_frozen_source_or_answer_is_rejected_before_writing(bridge, tamper):
    conn, root, _ = bridge
    draft = preview(bridge)
    if tamper == 'raw':
        conn.execute("UPDATE news_policy_raw_v2 SET summary='Changed source'")
    else:
        conn.execute("UPDATE news_standard_reading_v2 SET answer_json='{}'")
    conn.commit()
    with pytest.raises(ValueError):
        accept(bridge, draft)
    assert not (root / '01_Sources').exists()


def test_unavailable_relation_and_future_cutoff_are_rejected(bridge):
    conn, root, _ = bridge
    admitted = conn.execute('SELECT admitted_at FROM standard_text_relation_v2').fetchone()[0]
    before = datetime.fromtimestamp(admitted - 1, timezone.utc).isoformat()
    for cutoff in (before, (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()):
        with pytest.raises(ValueError):
            preview(bridge, as_of=cutoff)
    with pytest.raises(ValueError):
        module().build_standard_text_patch_preview(relation_id='../outside', vault_path=str(root))


def test_changed_page_causes_expiration_without_partial_write(bridge):
    _, root, _ = bridge
    draft = preview(bridge)
    register_knowledge_change_set(draft, str(root))
    (root / 'index.md').write_text('Human edit\n', encoding='utf-8')
    with pytest.raises(ValueError):
        accept(bridge, draft)
    assert (root / 'index.md').read_text(encoding='utf-8') == 'Human edit\n'
    assert not (root / '01_Sources').exists()
    assert get_knowledge_change_set(draft['change_set_id'])['status'] == 'expired'


def test_rollback_preserves_human_edit(bridge):
    _, root, _ = bridge
    draft = preview(bridge)
    result = accept(bridge, draft)
    page = root / result['written_paths'][0]
    page.write_text('Human edit\n', encoding='utf-8')
    rolled = rollback_knowledge_change_set(change_set_id=draft['change_set_id'], vault_path=str(root), confirm_rollback=True)
    assert rolled['status'] == 'rollback_conflicted'
    assert page.read_text(encoding='utf-8') == 'Human edit\n'


def test_api_preview_list_accept_and_shared_rollback(bridge):
    from app.api.evidence import router
    _, root, relation_id = bridge
    app = FastAPI()
    app.include_router(router, prefix='/api/v2')
    payload = {'relation_id': relation_id, 'vault_path': str(root)}
    with TestClient(app) as client:
        posted = client.post('/api/v2/evidence/standard-text-knowledge-patch-preview', json=payload)
        assert posted.status_code == 200 and posted.json()['ok'], posted.text
        draft = posted.json()['data']
        listed = client.get('/api/v2/evidence/knowledge-change-sets').json()['data']['items']
        assert listed[0]['source_kind'] == 'standard_text_relation'
        decision = {**payload, 'as_of': draft['as_of'], 'change_set_id': draft['change_set_id'], 'confirm_write': True}
        result = client.post('/api/v2/evidence/standard-text-knowledge-patch-accept', json=decision)
        assert result.json()['ok'] and result.json()['data']['status'] == 'accepted', result.text
        rolled = client.post('/api/v2/evidence/knowledge-patch-rollback', json={
            'change_set_id': draft['change_set_id'], 'vault_path': str(root), 'confirm_rollback': True})
        assert rolled.json()['data']['status'] == 'rolled_back', rolled.text


def test_change_set_identity_includes_canonical_vault_root(bridge, tmp_path):
    _, first_root, relation_id = bridge
    other = tmp_path / 'another-vault'
    other.mkdir()
    for item in first_root.iterdir():
        (other / item.name).write_bytes(item.read_bytes())
    assert preview(bridge)['change_set_id'] != module().build_standard_text_patch_preview(
        relation_id=relation_id, vault_path=str(other))['change_set_id']


def test_scan_recognizes_new_source_and_standard_relation_without_old_evidence(bridge, tmp_path, monkeypatch):
    from app.knowledge import vault_lint
    conn, root, _ = bridge
    accept(bridge)
    (tmp_path / 'data').mkdir()
    with sqlite3.connect(tmp_path / 'data/serendipity_v2.db') as mirror:
        conn.backup(mirror)
    monkeypatch.setattr(vault_lint, 'get_project_root', lambda: tmp_path)
    result = vault_lint.scan_vault(vault_path=str(root))
    assert not [f for f in result['findings'] if f['severity'] == 'error'], result['findings']


def test_one_news_has_one_source_for_multiple_standard_objects(bridge, world, tmp_path):
    from app.object_graph.repository import create_object
    from app.object_graph.network import read_network, publish_network, NetworkPublication
    from app.object_graph.views import index_profile
    from test_matching_network import write
    from test_object_profiles import claim
    conn, root, first_relation = bridge
    original = read_network(conn)
    _, draft = world
    other = create_object(draft.model_copy(update={'name': 'Different memory object',
        'identity': {'definition': 'different memory product', 'scope': 'independent application'}}))['object']['object_id']
    write(other, claims=[claim('Memory product for independent application')])
    index_profile(other, embedder=Encoder())
    publish_network(conn, NetworkPublication.model_validate({'expected_network_id': original['network_id'],
        'nodes': original['graph']['profiles'] + [{'id': other, 'terminal': False}], 'edges': []}))
    result = run_daily_news(conn, source_cutoff=datetime.now(timezone.utc), archive_root=tmp_path / 'archive',
        executors=executors(), tagger=lambda _: [], encoder=Encoder())
    assert result['status'] == 'complete'
    seed_historical_readings(conn)
    second = conn.execute('SELECT r.relation_id FROM standard_text_relation_v2 r '
        'JOIN news_standard_reading_v2 n USING(reading_id) WHERE n.object_id=?', (other,)).fetchone()[0]
    accept(bridge)
    second_bridge = conn, root, second
    second_draft = preview(second_bridge)
    source = [op for op in second_draft['operations'] if op['operation_type'] == 'source_page_sync'][0]
    assert source['action'] == 'unchanged'
    accept(second_bridge, second_draft)
    assert len(list((root / '01_Sources/News').glob('*.md'))) == 1
    assert len(list((root / '02_Knowledge/Objects').glob('*/Evidence/*.md'))) == 2
    assert len(list((root / '02_Knowledge/Objects').glob('*.md'))) == 2
