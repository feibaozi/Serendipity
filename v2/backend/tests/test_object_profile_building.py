from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from threading import Event

import numpy as np
import pytest
import yaml

from app.db import connection
from app.object_graph import building
from app.object_graph.building import build_domain_profiles, build_node_profile
from app.object_graph.profiles import get_profile
from app.object_graph.views import index_profile
from test_object_profiles import subject, world


@pytest.fixture
def runtime(subject, monkeypatch):
    calls = []
    # These tests isolate extraction/indexing; card lifecycle has its own tests.
    from app.object_graph import cards
    monkeypatch.setattr(cards, 'ensure_card', lambda oid: {'status': 'passed', 'llm_calls': 0})

    def model(packet):
        calls.append(packet)
        return reply(packet, run_id=len(calls))

    class Embedder:
        def encode(self, texts):
            return np.array([[1.0, 0.0] for _ in texts])

    monkeypatch.setattr(building, '_run_model', model)
    monkeypatch.setattr(building, 'index_profile', lambda obj, **kw: index_profile(obj, **kw, embedder=Embedder(), model_revision='fixture'))
    return calls


def reply(packet, run_id=1, **changes):
    ref = next(iter(packet['segments']))
    answer = {'claims': [{'aspect': 'product', 'value': packet['segments'][ref]['text'], 'scope': 'fixture object',
                         'conditions': [], 'stance': 'affirmed', 'evidence_refs': [ref]}], 'note': 'given material only'}
    answer.update(changes)
    return {'status': 'success', 'run_id': run_id, 'content': json.dumps(answer)}


def saved():
    conn = connection.get_conn()
    try:
        return [dict(row) for row in conn.execute('SELECT * FROM object_profile_build_v2')]
    finally:
        conn.close()


def test_extraction_is_frozen_and_repeated_build_reuses_profile_and_vectors(subject, runtime):
    first = build_node_profile('alpha', 'memory')
    second = build_node_profile('alpha', 'memory')
    assert first['status'] == second['status'] == 'passed'
    assert first['llm_calls'] == 1 and second['llm_calls'] == 0
    assert first['encoded'] == 2 and second['encoded'] == 0
    assert second['profile_version'] == 1 and len(runtime) == 1
    claim = get_profile(subject)['content']['claims'][0]
    assert claim['predicate'] == 'product_scope'
    assert claim['sources'][0]['statement'] == runtime[0]['segments']['S1']['text']
    assert claim['sources'][0]['source_ref'].endswith('#memory/description')


def test_unknown_only_extraction_stays_unready_and_does_not_reinterpret(subject, runtime, monkeypatch):
    calls = []

    def unknown(packet):
        calls.append(packet)
        return reply(packet, claims=[], note='No business material supplied.')

    monkeypatch.setattr(building, '_run_model', unknown)
    first = build_node_profile('alpha', 'memory')
    assert first['status'] == 'partial'
    assert first['error'] == 'profile_business_materials_insufficient'
    assert get_profile(subject) is None
    second = build_node_profile('alpha', 'memory')
    assert second['llm_calls'] == 0 and len(calls) == 1


def test_two_domain_materials_accumulate_without_losing_first_view(subject, runtime):
    build_node_profile('alpha', 'memory')
    result = build_node_profile('beta', 'memory')
    profile = get_profile(subject)
    assert result['status'] == 'passed' and profile['version'] == 2
    assert len(profile['content']['claims']) == 2
    assert len(profile['content']['research_views']) == 2
    assert len(runtime) == 2


def test_index_failure_resumes_without_reinterpreting_materials(subject, runtime, monkeypatch):
    index = building.index_profile
    monkeypatch.setattr(building, 'index_profile', lambda *a, **kw: (_ for _ in ()).throw(RuntimeError('GPU failed')))
    first = build_node_profile('alpha', 'memory')
    assert first['status'] == 'partial' and saved()[0]['answer_json'] != '{}'
    assert saved()[0]['profile_version'] == 1
    monkeypatch.setattr(building, 'index_profile', index)
    second = build_node_profile('alpha', 'memory')
    assert second['status'] == 'passed' and second['llm_calls'] == 0
    assert get_profile(subject)['version'] == 1 and len(runtime) == 1


def test_changed_config_after_model_does_not_apply_stale_answer(subject, world, runtime, monkeypatch):
    root, _ = world
    path = root / 'config/chains/alpha.json'
    original = path.read_bytes()
    def changed(packet):
        path.write_bytes(original + b'\n')
        return reply(packet)
    monkeypatch.setattr(building, '_run_model', changed)
    first = build_node_profile('alpha', 'memory')
    assert first['error'] == 'configuration_changed' and get_profile(subject) is None
    assert saved()[0]['answer_json'] != '{}'
    path.write_bytes(original)
    monkeypatch.setattr(building, '_run_model', lambda _: pytest.fail('accepted extraction must be reused'))
    assert build_node_profile('alpha', 'memory')['llm_calls'] == 0


def test_unknown_evidence_ref_is_not_retried_as_format_error(subject, runtime, monkeypatch):
    calls = []
    def invalid(packet):
        calls.append(packet)
        response = reply(packet)
        answer = json.loads(response['content'])
        answer['claims'][0]['evidence_refs'] = ['invented']
        response['content'] = json.dumps(answer)
        return response
    monkeypatch.setattr(building, '_run_model', invalid)
    result = build_node_profile('alpha', 'memory')
    assert result['error'] == 'profile_reference_not_supplied' and len(calls) == 1
    assert get_profile(subject) is None
    assert 'invented' in saved()[0]['raw_answer']


def test_format_failure_gets_exactly_one_reanswer(subject, runtime, monkeypatch):
    responses = iter([{'status': 'success', 'run_id': 1, 'content': 'bad json'},
                      {'status': 'success', 'run_id': 2, 'content': 'also bad'}])
    monkeypatch.setattr(building, '_run_model', lambda _: next(responses))
    result = build_node_profile('alpha', 'memory')
    assert result['llm_calls'] == 2 and result['error'] == 'profile_extraction_invalid'
    assert get_profile(subject) is None


def test_single_fenced_json_is_accepted_without_reanswer(subject, runtime, monkeypatch):
    def fenced(packet):
        response = reply(packet)
        response['content'] = '```json\n' + response['content'] + '\n```'
        return response
    monkeypatch.setattr(building, '_run_model', fenced)
    assert build_node_profile('alpha', 'memory')['llm_calls'] == 1


def test_provider_failure_has_no_profile_write_and_is_sanitized(subject, runtime, monkeypatch):
    monkeypatch.setattr(building, '_run_model', lambda _: (_ for _ in ()).throw(RuntimeError('secret provider credential')))
    result = build_node_profile('alpha', 'memory')
    assert result['error'] == 'profile_build_failed'
    assert 'secret' not in json.dumps(result) and get_profile(subject) is None


def test_concurrent_same_input_dispatches_only_once(subject, runtime, monkeypatch):
    entered, finish = Event(), Event()
    def waiting(packet):
        entered.set()
        assert finish.wait(20)
        return reply(packet)
    monkeypatch.setattr(building, '_run_model', waiting)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(build_node_profile, 'alpha', 'memory')
        assert entered.wait(20)
        duplicate = build_node_profile('alpha', 'memory')
        assert duplicate['llm_calls'] == 0 and duplicate['reason'] == 'profile_build_running'
        finish.set()
        assert first.result()['status'] == 'passed'


def test_lost_owner_cannot_apply_or_overwrite_new_owner(subject, runtime, monkeypatch):
    def stolen(packet):
        conn = connection.get_conn()
        try:
            conn.execute("UPDATE object_profile_build_v2 SET owner='replacement'")
            conn.commit()
        finally:
            conn.close()
        return reply(packet)
    monkeypatch.setattr(building, '_run_model', stolen)
    assert build_node_profile('alpha', 'memory')['status'] == 'partial'
    assert get_profile(subject) is None
    assert saved()[0]['owner'] == 'replacement' and saved()[0]['status'] == 'running'


def test_empty_extraction_is_explicitly_not_complete_knowledge(subject, runtime, monkeypatch):
    monkeypatch.setattr(building, '_run_model', lambda packet: reply(packet, claims=[], note='Only an unexplained name is supplied'))
    result = build_node_profile('alpha', 'memory')
    assert result['status'] == 'partial'
    assert result['error'] == 'profile_business_materials_insufficient'
    assert get_profile(subject) is None
    assert json.loads(saved()[0]['answer_json'])['claims'] == []


def test_unbound_node_is_skipped_without_model_call(subject, runtime):
    from app.object_graph.service import unbind_node
    unbind_node('alpha', 'memory')
    result = build_domain_profiles('alpha')
    assert result['status'] == 'partial' and result['llm_calls'] == 0
    assert result['results'][0]['error'] == 'profile_identity_not_ready'


def test_task_contract_and_model_preferences_are_registered():
    from app.llm.prompts import get_prompt_contract
    contract = get_prompt_contract('object_profile_extract_v1')
    assert contract.prompt_version == 'object_profile_extract_v1'
    config = yaml.safe_load((Path(__file__).resolve().parents[3] / 'config/llm_routing.yaml').read_text(encoding='utf-8'))
    assert all(contract.task_type in rule['tasks'] for rule in config['routing'])
    runtime = config['llm_runtime']
    slots = {s['slot_id']: s for s in runtime['key_slots']}
    for name in runtime['task_preferences'][contract.task_type]['preferred_slots']:
        assert contract.task_type in slots[name]['task_types']


def test_added_material_extracts_only_new_segments_and_preserves_old_claims(subject, world, runtime):
    from app.object_graph.models import BindingDraft, ResearchProfile
    from app.object_graph.service import bind_node, unbind_node
    root, draft = world
    build_node_profile('alpha', 'memory')
    path = root / 'config/chains/alpha.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    data['layers'][0]['nodes'][0]['object_identity'] = {'profile_materials': ['Additional conditional application.']}
    path.write_text(json.dumps(data), encoding='utf-8')
    unbind_node('alpha', 'memory')
    bind_node(BindingDraft(domain_id='alpha', node_id='memory', object_id=subject,
                          research_profile=ResearchProfile(role='alpha', focus=['alpha preference']),
                          reason='explicit updated config identity', evidence=draft.evidence))
    result = build_node_profile('alpha', 'memory')
    assert result['llm_calls'] == 1 and len(runtime) == 2
    assert [s['text'] for s in runtime[1]['segments'].values()] == ['Additional conditional application.']
    assert len(get_profile(subject)['content']['claims']) == 2


def test_research_preferences_and_proxy_numbers_are_not_sent_as_business_materials(subject, world, runtime):
    from app.object_graph.models import BindingDraft, ResearchProfile
    from app.object_graph.service import bind_node, unbind_node
    root, draft = world
    path = root / 'config/chains/alpha.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    node = data['layers'][0]['nodes'][0]
    node['supply_data'] = {'supply_gap_pct': 99, 'evidence_status': 'proxy'}
    path.write_text(json.dumps(data), encoding='utf-8')
    unbind_node('alpha', 'memory')
    bind_node(BindingDraft(domain_id='alpha', node_id='memory', object_id=subject,
                          research_profile=ResearchProfile(role='alpha', focus=['short term speculation']),
                          reason='fixture', evidence=draft.evidence))
    build_node_profile('alpha', 'memory')
    outward = json.dumps(runtime[0])
    assert 'supply_gap_pct' not in outward and 'short term speculation' not in outward


def test_format_reanswer_uses_a_distinct_router_cache_key(subject, runtime, monkeypatch):
    from app.shared.llm.task_router import LLMTask
    captured = []
    class Router:
        def run_task(self, task):
            captured.append(task)
            if len(captured) == 1:
                return {'status': 'success', 'run_id': 1, 'content': 'invalid'}
            return reply(json.loads(task.messages[1]['content']), run_id=2)
    monkeypatch.setattr(building, 'load_shared_router', lambda: (LLMTask, Router, None))
    monkeypatch.setattr(building, '_run_model', ORIGINAL_MODEL)
    result = build_node_profile('alpha', 'memory')
    assert result['status'] == 'passed' and result['llm_calls'] == 2
    assert captured[0].payload_hash() != captured[1].payload_hash()


ORIGINAL_MODEL = building._run_model
