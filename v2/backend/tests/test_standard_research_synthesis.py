from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import json

import pytest

from app.knowledge import research_synthesis as synthesis
from app.knowledge.knowledge_rollback import rollback_knowledge_change_set
from test_standard_knowledge_bridge import bridge
from test_standard_news_daily import configured
from test_matching_network import world, subject, Encoder


def params(root, **changes):
    return dict(target_type='domain', target_id='alpha', question='What is supported and what remains uncertain?',
                as_of=datetime.now(timezone.utc).isoformat(), vault_path=str(root), **changes)


@pytest.fixture
def model(monkeypatch):
    calls = []
    class Router:
        def run_task(self, task):
            calls.append(task)
            packet = json.loads(task.messages[1]['content'].split('\n', 1)[1])
            item = packet['confirmed_evidence'][0]
            return dict(status='success', content=json.dumps(dict(title='Research synthesis',
                summary='Demand and cost effects coexist.', claims=[dict(text='Demand may improve; costs may increase.',
                    relation_ids=[item['relation_id']], evidence_ids=[item['evidence_id']],
                    confidence=0.6, uncertainty='Transmission, not a confirmed company order.')],
                unknowns=['Realized orders remain unknown.'], follow_up_questions=[], target_links=[])))
    monkeypatch.setattr(synthesis, 'load_shared_router', lambda: (
        lambda **kwargs: SimpleNamespace(**kwargs), lambda: Router(), None))
    return calls


def test_collect_standard_evidence_keeps_both_directions_and_citations(bridge):
    conn, root, relation = bridge
    pack = synthesis.collect_research_evidence(target_type='domain', target_id='alpha',
                                              as_of=datetime.now(timezone.utc).isoformat())
    assert pack['relation_ids'] == [relation]
    item = pack['items'][0]
    assert {i['direction'] for i in item['answer']['evaluations']} == {'positive', 'negative'}
    assert item['citations'] and item['reading_hash']
    assert item['evaluation']['decay_factor'] < 1
    assert item['source_material']['material_kind'] == 'summary'
    assert conn.execute('SELECT COUNT(*) FROM evidence_relation_v2').fetchone()[0] == 0


def test_node_requires_domain_and_history_cannot_see_later_admission(bridge):
    conn, _, _ = bridge
    with pytest.raises(ValueError, match='domain_id'):
        synthesis.collect_research_evidence(target_type='chain_node', target_id='memory', as_of='2026-09-02')
    pack = synthesis.collect_research_evidence(target_type='chain_node', target_id='memory',
                                              domain_id='alpha', as_of=datetime.now(timezone.utc).isoformat())
    assert len(pack['items']) == 1 and pack['domain_id'] == 'alpha'
    assert synthesis.collect_research_evidence(target_type='domain', target_id='alpha',
                                               as_of='2026-09-02')['items'] == []


def test_standard_preview_cache_accept_and_rollback(bridge, model, tmp_path):
    conn, root, relation = bridge
    request = params(root)
    before = {p.relative_to(root).as_posix(): p.read_text(encoding='utf-8') for p in root.rglob('*') if p.is_file()}
    preview = synthesis.build_research_synthesis_patch_preview(**request)
    (tmp_path/'browser-preview.json').write_text(json.dumps(preview, ensure_ascii=False), encoding='utf-8')
    assert preview['status'] == 'previewed', preview
    assert len(model) == 1
    assert before == {p.relative_to(root).as_posix(): p.read_text(encoding='utf-8') for p in root.rglob('*') if p.is_file()}
    contents = '\n'.join(op['content'] for op in preview['operations'])
    assert 'Demand may improve' in contents and 'Costs may increase' in contents
    assert f'02_Knowledge/Objects/' in contents and '01_Sources/News/' in contents
    assert 'accepted_knowledge_cards' not in model[0].messages[1]['content']
    cached = synthesis.build_research_synthesis_patch_preview(**request)
    assert cached['change_set_id'] == preview['change_set_id'] and len(model) == 1
    decision = dict(**request, change_set_id=preview['change_set_id'], confirm_write=True)
    accepted = synthesis.accept_research_synthesis_patch(**decision)
    assert accepted['status'] == 'accepted' and len(model) == 1
    assert synthesis.accept_research_synthesis_patch(**decision)['write_performed'] is False
    rolled = rollback_knowledge_change_set(change_set_id=preview['change_set_id'],
                                           vault_path=str(root), confirm_rollback=True)
    assert rolled['status'] == 'rolled_back'
    assert before == {p.relative_to(root).as_posix(): p.read_text(encoding='utf-8') for p in root.rglob('*') if p.is_file()
                      and not p.relative_to(root).as_posix().startswith('05_Review/')}


def test_decision_does_not_generate_again_or_accept_another_scope(bridge, model):
    conn, root, _ = bridge
    request = params(root)
    draft = synthesis.build_research_synthesis_patch_preview(**request)
    def no_model():
        pytest.fail('Decision must never call a model')
    monkey = pytest.MonkeyPatch()
    monkey.setattr(synthesis, 'load_shared_router', no_model)
    try:
        with pytest.raises(ValueError):
            synthesis.accept_research_synthesis_patch(**{**request, 'target_id': 'beta'},
                change_set_id=draft['change_set_id'], confirm_write=True)
        result = synthesis.reject_research_synthesis_patch(**request, change_set_id=draft['change_set_id'])
        assert result['status'] == 'rejected'
        with pytest.raises(ValueError):
            synthesis.accept_research_synthesis_patch(**request, change_set_id=draft['change_set_id'], confirm_write=True)
    finally:
        monkey.undo()


def test_changed_source_rejected_before_model_and_future_cutoff_refused(bridge, model):
    conn, root, _ = bridge
    conn.execute("UPDATE news_policy_raw_v2 SET summary='Changed material'")
    conn.commit()
    with pytest.raises(ValueError):
        synthesis.build_research_synthesis_patch_preview(**params(root))
    assert model == []
    with pytest.raises(ValueError):
        synthesis.collect_research_evidence(target_type='domain', target_id='alpha',
            as_of=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())


def test_api_pins_observation_and_reuses_existing_decision_routes(bridge, model):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.evidence import router
    _, root, _ = bridge
    app = FastAPI()
    app.include_router(router, prefix='/api/v2')
    payload = params(root)
    with TestClient(app) as client:
        preview = client.post('/api/v2/evidence/research-synthesis-patch-preview', json=payload).json()
        assert preview['ok'], preview
        draft = preview['data']
        assert draft['as_of'] == payload['as_of']
        accepted = client.post('/api/v2/evidence/research-synthesis-patch-accept', json={
            **payload, 'as_of': draft['as_of'], 'change_set_id': draft['change_set_id'], 'confirm_write': True}).json()
        assert accepted['ok'] and accepted['data']['status'] == 'accepted', accepted
    assert len(model) == 1


def test_research_sources_are_deduplicated_and_wrong_pair_is_rejected(bridge, model, tmp_path, monkeypatch):
    from app.data_history.news import upsert_news_records
    from app.news_policy.daily import run_daily_news
    from test_standard_news_daily import executors
    conn, root, _ = bridge
    upsert_news_records([dict(title='Another event', summary='An event occurred.',
                             published_at='2026-09-01T10:00:00+08:00')], source_id='fixture')
    run_daily_news(conn, source_cutoff=datetime.now(timezone.utc), archive_root=tmp_path/'archive',
                   executors=executors(), tagger=lambda _: [], encoder=Encoder())
    from app.knowledge import standard_research_evidence as inputs
    original = inputs.target_impacts
    def duplicate(*args, **kwargs):
        result = original(*args, **kwargs)
        result['objects'] *= 2
        return result
    monkeypatch.setattr(inputs, 'target_impacts', duplicate)
    request = params(root)
    pack = synthesis.collect_research_evidence(target_type='domain', target_id='alpha', as_of=request['as_of'])
    assert len(pack['items']) == 2 and len(set(pack['relation_ids'])) == 2
    class WrongPair:
        def run_task(self, task):
            a, b = json.loads(task.messages[1]['content'].split('\n', 1)[1])['confirmed_evidence']
            return dict(status='success', content=json.dumps(dict(title='Wrong pair', summary='Invalid citation',
                claims=[dict(text='A claim', relation_ids=[a['relation_id']], evidence_ids=[b['evidence_id']],
                             confidence=0.7, uncertainty='Unknown')], unknowns=[], follow_up_questions=[], target_links=[])))
    monkeypatch.setattr(synthesis, 'load_shared_router', lambda: (
        lambda **kwargs: SimpleNamespace(**kwargs), lambda: WrongPair(), None))
    result = synthesis.build_research_synthesis_patch_preview(**request)
    assert result['status'] == 'failed' and result['change_set_id'] is None
    assert 'relation_evidence_mismatch' in result['reason']


def test_human_page_changes_expire_proposal_and_vault_identity_isolated(bridge, model, tmp_path):
    from app.knowledge.change_set_repository import get_knowledge_change_set
    _, root, _ = bridge
    request = params(root)
    draft = synthesis.build_research_synthesis_patch_preview(**request)
    other = tmp_path / 'other-vault'
    other.mkdir()
    separate = synthesis.build_research_synthesis_patch_preview(**{**request, 'vault_path': str(other)})
    assert separate['change_set_id'] != draft['change_set_id'] and len(model) == 1
    (root/'index.md').write_text('Human edit', encoding='utf-8')
    with pytest.raises(ValueError, match='expired'):
        synthesis.accept_research_synthesis_patch(**request, change_set_id=draft['change_set_id'], confirm_write=True)
    assert get_knowledge_change_set(draft['change_set_id'])['status'] == 'expired'
    assert (root/'index.md').read_text(encoding='utf-8') == 'Human edit'
    assert len(model) == 1 and not (root/'01_Sources').exists()


def test_same_named_nodes_keep_domain_scope_and_no_visible_evidence_skips_model(bridge, model):
    _, root, _ = bridge
    request = params(root)
    first = synthesis.build_research_synthesis_patch_preview(**{
        **request, 'target_type': 'chain_node', 'target_id': 'memory', 'domain_id': 'alpha'})
    second = synthesis.build_research_synthesis_patch_preview(**{
        **request, 'target_type': 'chain_node', 'target_id': 'memory', 'domain_id': 'beta'})
    assert first['evidence_pack']['relation_ids'] == second['evidence_pack']['relation_ids']
    assert first['change_set_id'] != second['change_set_id']
    paths = [{op['path'] for op in draft['operations']} for draft in (first, second)]
    assert '02_Knowledge/ChainNodes/alpha__memory.md' in paths[0]
    assert '02_Knowledge/ChainNodes/beta__memory.md' in paths[1]
    empty = synthesis.build_research_synthesis_patch_preview(**{**request, 'as_of': '2026-09-02'})
    assert empty['status'] == 'empty' and empty['change_set_id'] is None
    assert len(model) == 2


def test_synthesis_prompt_has_local_observation_and_preserves_source_attribution(bridge, model):
    from zoneinfo import ZoneInfo
    from app.llm.prompts import get_prompt_contract
    _, root, _ = bridge
    request = params(root)
    synthesis.generate_research_synthesis_proposal(**request)
    packet = json.loads(model[0].messages[1]['content'].split('\n', 1)[1])
    assert packet['observation_timezone'] == 'Asia/Shanghai'
    assert packet['observation_date'] == datetime.fromisoformat(request['as_of']).astimezone(
        ZoneInfo('Asia/Shanghai')).date().isoformat()
    contract = get_prompt_contract(synthesis.TASK_TYPE)
    assert '保留观点或统计的来源归属' in contract.system_prompt
    assert 'title不包含观察日期' in contract.system_prompt
