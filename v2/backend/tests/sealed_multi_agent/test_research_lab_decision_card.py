"""P2a: real ASGI projection and selection, isolated synthetic upstream receipts."""
import getpass
import hashlib
import json

import pytest

from app.research_lab import chain_budget, data_catalogue, dialogue, followup
from app.research_lab.followup import action_history, decision_card, proposals, scope_review
from test_research_lab_action_history import case, decision, env
from test_research_lab_proposal_context import review
from test_research_lab_round_reading import frozen
from test_research_lab_step_handoff import change_kind


BASE = '/research-lab/projects/p/runs/ap/followup'
SCOPE = 'c' * 64


@pytest.fixture
def isolated(env, monkeypatch):
    ws, h, _, client = env
    for module in (decision_card, followup):
        monkeypatch.setattr(module, 'read_handoff', lambda *args: h)
    monkeypatch.setattr(dialogue, 'read_dialogue', lambda *args: {'dataset_id': 'fixture'})
    monkeypatch.setattr(data_catalogue, 'read_capability', lambda *args: {'method_admissions': []})
    monkeypatch.setattr(chain_budget, 'project_status', lambda *args: {'chain': None})
    monkeypatch.setattr(scope_review, 'status', lambda *args: dict(valid=True, review=dict(record_hash=SCOPE)))
    monkeypatch.setattr(scope_review, 'gate', lambda *args: dict(can_handoff=True, scope_record_hash=SCOPE))
    return env


def snapshot(ws):
    return {p.relative_to(ws.root): hashlib.sha256(p.read_bytes()).digest()
            for p in ws.root.rglob('*') if p.is_file()}


def read(env):
    ws, h, _, client = env
    before = snapshot(ws)
    def get(endpoint):
        response = client.get(BASE + '/' + endpoint)
        assert response.status_code == 200, response.text
        return response.json()
    raw = get('round-preview')
    panel = get('step-handoffs')
    card = get('decision-card')
    assert snapshot(ws) == before
    assert (card['project_id'], card['approval_id'], card['attempt_id']) == ('p', 'ap', h['provenance']['attempt_id'])
    assert card['input_hash'] == raw['input_hash']
    assert card['suggestion_hash'] == raw['decision_hash'] != panel['preview']['decision_hash']
    assert card['handoff_decision_hash'] == panel['preview']['decision_hash']
    assert card['scope_record_hash'] == SCOPE
    for key in ('decision', 'round_stop_preview', 'research_problem_solved', 'unresolved_questions', 'budget'):
        assert card[key] == raw[key]
    return card


def test_only_bound_hash_selects_once(isolated):
    ws, h, receipt, client = isolated
    body = json.loads(receipt['raw_response'])
    body['proposals'].append(dict(body['proposals'][0], kind='clarify', evidence_view=None,
                                  target_question='Clarify which coverage boundary?'))
    receipt['raw_response'] = json.dumps(body)
    before = snapshot(ws)
    card = read(isolated)
    assert client.post(BASE + '/decision-card', json={}).status_code == 405
    target, other = card['actions']
    assert target['can_handoff'] and other['can_handoff']
    assert target['reason'] == body['proposals'][0]['reason']
    assert target['decision_use'] == body['proposals'][0]['decision_use']
    assert target['evidence_refs'] == h['evidence']['refs']
    payload = dict(decision_hash=card['suggestion_hash'], target_hash=other['target_hash'], confirm_handoff=True)
    def submit():
        return client.post(BASE + '/step-handoffs', json=payload)
    assert 400 <= submit().status_code < 500
    assert snapshot(ws) == before
    payload['decision_hash'] = card['handoff_decision_hash']
    first = submit()
    assert first.status_code == 200, first.text
    assert submit().json() == first.json()
    record, = first.json()['handoffs']
    assert record['record']['destination']['kind'] == 'manual_dialogue'
    assert record['record']['destination']['auto_send'] is False
    payload['target_hash'] = target['target_hash']
    assert 400 <= submit().status_code < 500
    assert action_history.panel(ws.root, 'p', 'ap')['entries'] == []


def test_question_versions_and_evidence_survive_staleness(isolated):
    ws, h, receipt, _ = isolated
    original = read(isolated)['question_version']
    assert original['state'] == 'original' and original['question'] == h['original_question']
    first = review(ws, 'Check original coverage')
    revised = review(ws, 'Check revised coverage')
    receipt['request'] = proposals.preview(ws.root, 'p', 'ap')
    card = read(isolated)
    q = card['question_version']
    assert q['question'] == revised['question'] and q['original_question'] == h['original_question']
    assert q['state'] == 'confirmed' and q['supports_followup']
    assert q['version_key'] == revised['context_hash'] != first['context_hash']
    assert card['actions'][0]['can_handoff']
    complete = decision(isolated)
    action_history.record(ws, 'p', 'ap', complete, operator=getpass.getuser())
    done = read(isolated)
    assert done['round_stop_preview'] and not done['research_problem_solved']
    assert done['actions'][0]['processing_status'] == 'completed'
    assert done['actions'][0]['question_resolution'] == 'unresolved'
    assert done['unresolved_questions'][0]['remaining_question'] == complete['remaining_question']
    h['handoff_hash'] = 'new-source'
    stale = read(isolated)
    assert stale['question_version'] == dict(q, state='stale')
    action, = stale['actions']
    assert action['blockers'] and not action['can_handoff']
    assert action['evidence_refs'] == complete['evidence_refs']


def test_stale_pending_cannot_be_selected(isolated):
    ws, h, receipt, client = isolated
    review(ws)
    receipt['request'] = proposals.preview(ws.root, 'p', 'ap')
    card = read(isolated)
    action, = card['actions']
    assert action['can_handoff']
    h['handoff_hash'] = 'changed'
    stale = read(isolated)
    assert stale['question_version']['state'] == 'stale'
    assert not stale['actions'][0]['can_handoff']
    before = snapshot(ws)
    result = client.post(BASE + '/step-handoffs', json=dict(decision_hash=card['handoff_decision_hash'],
                         target_hash=action['target_hash'], confirm_handoff=True))
    assert 400 <= result.status_code < 500 and snapshot(ws) == before


def test_blocked_vs_empty_description(isolated, monkeypatch):
    _, h, receipt, _ = isolated
    change_kind(receipt, 'new_experiment')
    blocked = read(isolated)
    item, = blocked['actions']
    assert {'method_not_supported', 'chain_unbound', 'no_compute_capacity'} <= set(item['blockers'])
    assert blocked['decision'] == 'blocked' and not blocked['round_stop_preview'] and not item['can_handoff']
    h['evidence']['existing_view'] = 'stock_volume_distribution'
    monkeypatch.setattr(proposals, '_read_receipts', lambda *args: [])
    empty = read(isolated)
    q = empty['question_version']
    assert not q['supports_followup'] and q['state'] == 'original'
    assert q['question'] == q['original_question'] == h['original_question']
    assert h['handoff_hash'] in q['version_key']
    detail, previews = frozen()
    p = detail['provenance']
    precedent = previews[p['project_id'], p['approval_id']]
    for key in ('actions', 'decision', 'round_stop_preview', 'research_problem_solved', 'unresolved_questions'):
        assert empty[key] == precedent[key]


@pytest.mark.parametrize('state,used,unknown,reason', [
    ('active', 0, False, None), ('stopped', 0, False, 'chain_stopped'),
    ('active', 1, False, 'no_compute_capacity'), ('active', 0, True, 'unknown_consumption'),
])
def test_candidate_card_respects_budget(isolated, monkeypatch, state, used, unknown, reason):
    from app.research_lab.followup import round_preview
    change_kind(isolated[2], 'new_experiment')
    chain = dict(effective_state=state, usage=dict(compute_attempts=used, unknown=unknown),
                 limits=dict(compute_attempts=1), chain_id='qa', state_hash='state', expires_at=None)
    monkeypatch.setattr(chain_budget, 'project_status', lambda *args: dict(chain=chain, scope_hash='scope'))
    monkeypatch.setattr(round_preview, '_member_scope', lambda *args: 'scope')
    monkeypatch.setattr(data_catalogue, 'read_capability', lambda *args: dict(facts_state='current',
                        method_admissions=[dict(method_id='daily_volume_association_v1', ready=True, blockers=[])]))
    card = read(isolated)
    item, = card['actions']
    assert item['can_handoff'] is (reason is None)
    assert not card['round_stop_preview']
    if reason:
        assert card['decision'] == 'blocked' and reason in item['blockers']
    else:
        assert card['decision'] == item['recommendation'] == 'wait_for_new_plan'
        assert not item['blockers']
