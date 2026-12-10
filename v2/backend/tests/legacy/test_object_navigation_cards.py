import json

from app.object_graph import building, cards
from app.object_graph.cards import ensure_card
from app.object_graph.profiles import get_profile, update_profile, ProfileUpdate
from test_object_profile_building import runtime, subject, world


def response(task):
    ref = next(iter(task['packet']['objects'][0]['claims']))
    return {'raw': json.dumps({'cards': [{'id': 'O1', 'definition': 'Memory product',
        'business': ['Memory'], 'limits': [], 'refs': [ref]}]})}


def test_version_pinned_card_reuses_success_and_regenerates_after_update(subject, runtime):
    assert building.build_node_profile('alpha', 'memory')['status'] == 'passed'
    calls = []
    def model(task):
        calls.append(task)
        return response(task)
    first = ensure_card(subject, transport=model)
    assert first['status'] == 'passed' and len(calls) == 1
    assert ensure_card(subject, transport=model)['llm_calls'] == 0
    p = get_profile(subject)
    source = p['content']['claims'][0]['sources'][0]['source_ref']
    update_profile(subject, ProfileUpdate(expected_version=p['version'], source_changes=[
        {'source_ref': source, 'status': 'retracted', 'reason': 'test'}]))
    # No active support: invalid model references cannot produce a ready card.
    failed = ensure_card(subject, transport=lambda task: {'raw': first and json.dumps({'cards': [first['card']]})})
    assert failed['status'] == 'partial'


def test_protocol_retry_once_and_transport_failure_not_retried(subject, runtime):
    building.build_node_profile('alpha', 'memory')
    calls = []
    def model(task):
        calls.append(task)
        return {'raw': '{}'} if len(calls) == 1 else response(task)
    result = ensure_card(subject, transport=model)
    assert result['status'] == 'passed' and len(calls) == 2
    assert 'validation_feedback' in calls[1]


def test_changed_profile_during_generation_rejected(subject, runtime):
    building.build_node_profile('alpha', 'memory')
    def model(task):
        p = get_profile(subject)
        source = p['content']['claims'][0]['sources'][0]['source_ref']
        update_profile(subject, ProfileUpdate(expected_version=p['version'], source_changes=[
            {'source_ref': source, 'status': 'retracted', 'reason': 'test'}]))
        return response(task)
    assert ensure_card(subject, transport=model)['status'] == 'partial'


def test_card_failure_preserves_profile_and_resumes_without_extraction(subject, runtime, monkeypatch):
    monkeypatch.setattr(cards, 'ensure_card', lambda oid: {'status': 'partial', 'llm_calls': 1})
    first = building.build_node_profile('alpha', 'memory')
    assert first['status'] == 'partial' and get_profile(subject) is not None
    monkeypatch.setattr(cards, 'ensure_card', lambda oid: {'status': 'passed', 'llm_calls': 0})
    second = building.build_node_profile('alpha', 'memory')
    assert second['status'] == 'passed' and second['llm_calls'] == 0 and len(runtime) == 1


def test_transport_failure_is_single_attempt(subject, runtime):
    building.build_node_profile('alpha', 'memory')
    calls = []
    def fail(task):
        calls.append(task)
        raise ConnectionError('offline test')
    assert ensure_card(subject, transport=fail)['status'] == 'partial'
    assert len(calls) == 1


def test_real_creation_card_chain_and_repeat(subject, runtime, monkeypatch):
    from app.news_policy.model_transport import GenerativeTransport
    calls = []
    def model(task):
        calls.append(task)
        return response(task)
    monkeypatch.setattr(cards, 'ensure_card', ensure_card)
    monkeypatch.setattr(GenerativeTransport, 'configured', lambda: model)
    first = building.build_node_profile('alpha', 'memory')
    assert first['status'] == 'passed' and first['llm_calls'] == 2
    assert first['card']['profile_version'] == first['profile_version']
    second = building.build_node_profile('alpha', 'memory')
    assert second['status'] == 'passed' and second['llm_calls'] == 0
    assert len(runtime) == len(calls) == 1
