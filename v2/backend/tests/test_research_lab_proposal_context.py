import getpass
import json

import pytest

from app.research_lab.followup import proposal_context as contexts, proposals
from app.research_lab.followup.proposal_dispatch import FixedProposalDispatch
from app.research_lab.planning import ResearchWorkspace, seal


@pytest.fixture
def case(tmp_path, monkeypatch):
    ws = ResearchWorkspace(tmp_path)
    with ws.connection() as conn:
        conn.execute("INSERT INTO projects VALUES ('p',1)")
    h = dict(handoff_hash='h1', original_question='PRIVATE original', limitations=['retrospective'],
             scope=dict(lookback=20, threshold=2., horizon=5),
             provenance=dict(attempt_id='a1'), conclusion_type='no_stable_pattern',
             evidence=dict(existing_view='stock_event_groups', sample_count=3,
                 validation_status='exploratory', findings=[dict(value=1., unit='percentage_point', interval=[-1., 2.])],
                 groups=[dict(stock_code='000001',
                 event=True, n=3, mean_pct=1.0, median_pct=0.5, q25_pct=-1., q75_pct=2.)]))
    monkeypatch.setattr(contexts, 'read_handoff', lambda *a: h)
    monkeypatch.setattr(proposals, 'read_handoff', lambda *a: h)
    monkeypatch.setattr(proposals, 'configured_route', lambda: dict(model='deepseek-flash',
        endpoint='https://api.deepseek.com/v1', max_output=4096,
        extra_params={'thinking': {'type': 'enabled'}}, input_price='1', output_price='3', key_env='UNUSED'))
    return ws, h


def review(ws, question='Review existing coverage'):
    doc = contexts.prepare(ws.root, 'p', 'ap', question)
    return contexts.confirm(ws, 'p', 'ap', question, expected_hash=doc['context_hash'],
                            operator=getpass.getuser(), confirmed=True,
                            expected_previous_hash=(contexts.status(ws.root,'p','ap')['review'] or {}).get('context_hash'))


def test_read_only_and_confirmation(case):
    ws, h = case
    before = ws.db_path.read_bytes()
    doc = contexts.prepare(ws.root, 'p', 'ap', 'Review coverage')
    assert contexts.current(ws.root, 'p', 'ap', h) is None
    assert ws.db_path.read_bytes() == before
    for operator, confirmed in [('other', True), (getpass.getuser(), False)]:
        with pytest.raises(ValueError):
            contexts.confirm(ws, 'p', 'ap', doc['question'], expected_hash=doc['context_hash'],
                             operator=operator, confirmed=confirmed)
    with pytest.raises(ValueError, match='changed'):
        contexts.confirm(ws, 'p', 'ap', 'Changed question', expected_hash=doc['context_hash'],
                         operator=getpass.getuser(), confirmed=True)


def test_exact_projection_and_changed_hash(case):
    ws, h = case
    old = proposals.preview(ws.root, 'p', 'ap')
    doc = review(ws)
    assert review(ws) == doc
    request = proposals.preview(ws.root, 'p', 'ap')
    payload = request['messages'][1]['content']
    assert '000001' not in payload and 'PRIVATE' not in payload
    assert json.loads(payload)['evidence']['groups'][0]['n'] == 3
    assert 'S1' in payload and request['context_hash'] == doc['context_hash']
    assert request['request_hash'] != old['request_hash']
    assert request['messages_hash'] == seal(request['messages'])
    assert request['external_allowed'] is False
    review(ws, 'A different follow-up')
    assert proposals.preview(ws.root, 'p', 'ap')['request_hash'] != request['request_hash']
    h['handoff_hash'] = 'changed-source'
    with pytest.raises(ValueError, match='changed'):
        proposals.preview(ws.root, 'p', 'ap')


def test_fixed_dispatch_uses_context_and_blocks_old_grant(case):
    ws, h = case
    dispatch = FixedProposalDispatch(ws, 'p', 'ap')
    old = dispatch.authorize(proposals.preview(ws.root, 'p', 'ap')['request_hash'], getpass.getuser())
    review(ws)
    calls = []
    def transport(messages, output):
        calls.append(messages)
        return dict(content='{"proposals":[],"decision_reason":"No further experiment needed"}',
                    finish_reason='stop', usage=dict(prompt_tokens=30, completion_tokens=10))
    with pytest.raises(ValueError):
        dispatch.simulate(old, getpass.getuser(), transport)
    assert calls == []
    request = proposals.preview(ws.root, 'p', 'ap')
    grant = dispatch.authorize(request['request_hash'], getpass.getuser())
    receipt = dispatch.simulate(grant, getpass.getuser(), transport)
    assert receipt['status'] == 'returned'
    assert dispatch.simulate(grant, getpass.getuser(), transport) == receipt
    assert calls == [request['messages']]
    stored, = proposals.read_receipts(ws.root, 'p', 'ap')
    assert stored['request']['context_hash'] == request['context_hash']
    assert stored['assessment']['decision'] == 'stop_no_proposals'
    assert h['original_question'] == 'PRIVATE original'


def test_unsupported_and_tampering(case):
    ws, h = case
    review(ws)
    with ws.connection() as conn:
        row = conn.execute('SELECT document FROM proposal_context_reviews').fetchone()
        doc = json.loads(row['document']); doc['question'] = 'tampered'
        conn.execute('UPDATE proposal_context_reviews SET document=?', (json.dumps(doc),))
    with pytest.raises(ValueError, match='changed'):
        proposals.preview(ws.root, 'p', 'ap')
    h['evidence']['existing_view'] = 'stock_volume_distribution'
    with pytest.raises(ValueError, match='not supported'):
        contexts.prepare(ws.root, 'p', 'ap', 'New question')
