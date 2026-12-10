import json

import pytest

from app.research_lab.followup import proposals
from app.research_lab.planning import ResearchWorkspace


@pytest.fixture
def setup(tmp_path, monkeypatch):
    ws = ResearchWorkspace(tmp_path)
    handoff = dict(handoff_hash='source-a', provenance=dict(attempt_id='attempt-a'),
        conclusion_type='descriptive_result', evidence=dict(existing_view='stock_volume_distribution'),
        original_question='PRIVATE ORIGINAL', scope={'symbols': ['PRIVATE SYMBOL']})
    monkeypatch.setattr(proposals, 'read_handoff', lambda *args: handoff)
    route = dict(model='deepseek-flash', endpoint='https://api.deepseek.com/v1', max_output=4096,
                 extra_params={'thinking': {'type': 'enabled'}}, input_price='1', output_price='3',
                 key_env='PRIVATE SETTINGS KEY')
    monkeypatch.setattr(proposals, 'configured_route', lambda: route)
    return ws, handoff, route


def prepare(ws):
    return proposals.preview(ws.root, 'project-a', 'approval-a')


@pytest.fixture
def dispatch(setup):
    from app.research_lab.followup.proposal_dispatch import FixedProposalDispatch
    ws, _, _ = setup
    with ws.connection() as conn:
        conn.execute("INSERT INTO projects VALUES ('project-a',1)")
    return FixedProposalDispatch(ws, 'project-a', 'approval-a')


def test_one_packet_even_during_transport(setup, dispatch):
    from concurrent.futures import ThreadPoolExecutor
    ws, _, _ = setup
    request = prepare(ws)
    grant = dispatch.authorize(request['request_hash'], 'operator')
    with pytest.raises(ValueError, match='already granted'):
        dispatch.authorize(request['request_hash'], 'operator')
    with pytest.raises(ValueError, match='operator mismatch'):
        dispatch.simulate(grant, 'someone else', None)
    def transport(messages, output):
        assert messages == request['messages'] and output == request['output_tokens']
        with ThreadPoolExecutor(1) as pool:
            duplicate = pool.submit(dispatch.simulate, grant, 'operator', None).result(timeout=5)
        assert duplicate['status'] == 'unknown'
        return dict(content='{"proposals":[],"decision_reason":"Done"}', finish_reason='stop',
                    usage=dict(prompt_tokens=40, completion_tokens=10))
    receipt = dispatch.simulate(grant, 'operator', transport)
    assert receipt['status'] == 'returned' and receipt['cost_micros'] == 70
    assert dispatch.simulate(grant, 'operator', None) == receipt
    assert len(proposals.read_receipts(ws.root, 'project-a', 'approval-a')) == 1


def test_timeout_not_retried(setup, dispatch):
    grant = dispatch.authorize(prepare(setup[0])['request_hash'], 'operator')
    def timeout(*args):
        raise TimeoutError()
    first = dispatch.simulate(grant, 'operator', timeout)
    assert first['status'] == 'unknown' and first['cost_micros'] is None
    assert dispatch.simulate(grant, 'operator', None) == first
    assert len(dispatch.access.ledger(grant)) == 1


@pytest.fixture
def live_dispatch(setup, dispatch):
    from app.research_lab.followup.proposal_dispatch import LiveProposalDispatch
    ws, _, _ = setup
    return LiveProposalDispatch(ws, 'project-a', 'approval-a', live_enabled=True)


def test_live_requires_separate_export_and_uses_exact_messages(setup, live_dispatch, monkeypatch):
    from app.research_lab.followup import proposal_dispatch as module
    ws, _, _ = setup
    request = prepare(ws)
    with pytest.raises(ValueError, match='permission'):
        live_dispatch.authorize_live(request['request_hash'], 'operator', 'absent')
    permit = live_dispatch.permit_export(request['request_hash'], 'operator')
    assert prepare(ws)['external_allowed'] is False
    grant = live_dispatch.authorize_live(request['request_hash'], 'operator', permit)
    sent = []
    def fixed_send(route, packet, output_tokens, *, before_send, build_messages):
        before_send()
        sent.append(build_messages(packet))
        # A concurrent duplicate may observe the committed pending reservation.
        assert live_dispatch.send(grant, 'operator')['status'] == 'unknown'
        return dict(content='{"proposals":[],"decision_reason":"Done"}',finish_reason='stop',
                    usage=dict(prompt_tokens=20,completion_tokens=10))
    monkeypatch.setattr(module, 'send_once', fixed_send)
    first = live_dispatch.send(grant, 'operator')
    assert first['status'] == 'returned' and first['cost_micros'] == 50
    assert live_dispatch.send(grant, 'operator') == first
    assert sent == [request['messages']]
    receipt, = proposals.read_receipts(ws.root, 'project-a', 'approval-a')
    assert receipt['origin'] == 'live_channel' and receipt['semantic_review'] == 'not_reviewed'
    assert receipt['transport_receipt'] == first
    proposals.record_fixed_receipt(ws,'project-a','approval-a',request,'{"proposals":[],"decision_reason":"Done"}')
    assert {r['origin'] for r in proposals.read_receipts(ws.root,'project-a','approval-a')} == {'live_channel','fixed_fixture'}


@pytest.mark.parametrize('failure', ['disabled', 'revoked', 'expired', 'source', 'timeout'])
def test_live_permission_guards_and_unknown(setup, live_dispatch, monkeypatch, failure):
    from app.research_lab.followup import proposal_dispatch as module
    request = prepare(setup[0])
    permit = live_dispatch.permit_export(request['request_hash'], 'operator')
    grant = live_dispatch.authorize_live(request['request_hash'], 'operator', permit)
    sent = []
    def fixed_send(*args, before_send, **kwargs):
        before_send()
        sent.append(1)
        raise TimeoutError()
    monkeypatch.setattr(module, 'send_once', fixed_send)
    if failure == 'disabled':
        live_dispatch.access.live_enabled = False
    elif failure == 'revoked':
        live_dispatch.revoke_export(permit)
    elif failure == 'expired':
        monkeypatch.setattr(module.time, 'time', lambda: 1e15)
    elif failure == 'source':
        setup[1]['handoff_hash'] = 'changed'
    if failure != 'timeout':
        with pytest.raises(ValueError):
            live_dispatch.send(grant,'operator')
        assert not sent and not live_dispatch.access.ledger(grant)
    else:
        first = live_dispatch.send(grant,'operator')
        assert first['status'] == 'unknown' and first['cost_micros'] is None
        assert live_dispatch.send(grant,'operator') == first and sent == [1]
        assert proposals.read_receipts(setup[0].root,'project-a','approval-a')[0]['status'] == 'transport_unknown'


@pytest.mark.parametrize('timeout', [False, True])
def test_live_three_step_api(setup, live_dispatch, monkeypatch, timeout):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api import research_lab as api
    from app.research_lab.followup import proposal_dispatch as module
    ws, _, _ = setup
    monkeypatch.setattr(api,'WORKSPACE_ROOT',ws.root)
    sent = []
    def transport(*args,before_send,**kwargs):
        before_send()
        sent.append(1)
        if timeout:
            raise TimeoutError()
        return dict(content='{"proposals":[],"decision_reason":"Done"}',finish_reason='stop')
    monkeypatch.setattr(module,'send_once',transport)
    app=FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[api.require_local_operator]=lambda:None
    client=TestClient(app)
    path='/research-lab/projects/project-a/runs/approval-a/followup/proposals'
    body=dict(request_hash=prepare(ws)['request_hash'])
    assert client.post(path+'/live/permit',json=body).status_code==403
    app.dependency_overrides[api.proposal_live_service]=lambda:live_dispatch
    before=ws.db_path.read_bytes()
    assert client.get(path).json()['live_dispatch']['permission']=='missing'
    assert ws.db_path.read_bytes()==before
    assert client.post(path+'/live/confirm',json=body).status_code==409
    assert client.post(path+'/live/send',json=body).status_code==409
    for op in ('permit','confirm'):
        for _ in range(2):
            assert client.post(path+'/live/'+op,json=body).status_code==200
        assert not sent
    for _ in range(2):
        result=client.post(path+'/live/send',json=body)
        assert result.status_code==200
        assert result.json()['live_dispatch']['status']==('unknown' if timeout else 'returned')
    assert len(sent)==1
    assert client.post(path+'/live/revoke',json=body).json()['live_dispatch']['permission']=='revoked'
    assert client.post(path+'/live/send',json=body).status_code==409
    assert len(sent)==1


@pytest.mark.parametrize('timeout', [False, True])
def test_operation_api_refresh_and_duplicate(setup, dispatch, monkeypatch, timeout):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api import research_lab as api
    ws, _, _ = setup
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', ws.root)
    calls = []
    def transport(*args):
        calls.append(1)
        if timeout:
            raise TimeoutError()
        return dict(content='{"proposals":[],"decision_reason":"Done"}',finish_reason='stop')
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[api.require_local_operator] = lambda: None
    client = TestClient(app)
    path = '/research-lab/projects/project-a/runs/approval-a/followup/proposals'
    body = dict(request_hash=prepare(ws)['request_hash'])
    assert client.post(path+'/confirm',json=body).status_code == 403
    app.dependency_overrides[api.proposal_transport] = lambda: transport
    before = ws.db_path.read_bytes()
    assert client.get(path).json()['dispatch']['status'] == 'unconfirmed'
    assert before == ws.db_path.read_bytes()
    assert client.post(path+'/send',json=body).status_code == 409
    for _ in range(2):
        assert client.post(path+'/confirm',json=body).json()['dispatch']['status'] == 'confirmed'
    assert not calls
    for _ in range(2):
        assert client.post(path+'/send',json=body).status_code == 200
        state = client.get(path).json()
    assert len(calls) == 1
    assert state['dispatch']['status'] == ('unknown' if timeout else 'returned')


@pytest.mark.parametrize('reason', ['source', 'revoked', 'expired'])
def test_stale_grant_never_reserves(setup, dispatch, monkeypatch, reason):
    ws, handoff, _ = setup
    grant = dispatch.authorize(prepare(ws)['request_hash'], 'operator')
    if reason == 'source':
        handoff['handoff_hash'] = 'changed'
    elif reason == 'revoked':
        dispatch.access.revoke(grant)
    else:
        monkeypatch.setattr('app.research_lab.model_access.time.time', lambda: 1e15)
    with pytest.raises(ValueError):
        dispatch.simulate(grant, 'operator', None)
    assert dispatch.access.ledger(grant) == []


def store(ws, request, content):
    return proposals.record_fixed_receipt(ws, 'project-a', 'approval-a', request, content)


def test_preview_and_empty_history_are_readonly(setup):
    ws, _, _ = setup
    before = ws.db_path.read_bytes()
    request = prepare(ws)
    assert not request['external_allowed'] and request == prepare(ws)
    assert len(request['messages']) == 2 and 'oneOf' in request['messages'][0]['content']
    assert not any(s in str(request['messages']) for s in ['PRIVATE', 'project-a', 'approval-a', 'attempt-a'])
    assert proposals.read_receipts(ws.root, 'project-a', 'approval-a') == []
    assert before == ws.db_path.read_bytes()


@pytest.mark.parametrize('changed', ['handoff', 'attempt', 'budget', 'projection', 'project'])
def test_wrong_or_stale_request_is_rejected_before_write(setup, changed):
    ws, handoff, route = setup
    request = prepare(ws)
    if changed == 'handoff':
        handoff['handoff_hash'] = 'other'
    elif changed == 'attempt':
        handoff['provenance']['attempt_id'] = 'other'
    elif changed == 'budget':
        route['output_price'] = '4'
    elif changed == 'projection':
        request['messages'][1]['content'] = 'private override'
    else:
        request['project_id'] = 'other'
    before = ws.db_path.read_bytes()
    with pytest.raises(ValueError, match='preview changed'):
        store(ws, request, '{"proposals":[],"decision_reason":"Done"}')
    assert before == ws.db_path.read_bytes()


def reply(kind, **fields):
    return json.dumps(dict(proposals=[dict(kind=kind, target_question='What next?',
        reason='Scope is limited.', decision_use='Wait for evidence.', **fields)], decision_reason='Consider next step.'))


def test_valid_experiment_is_preserved_without_approval_or_overwrite(setup):
    ws, handoff, _ = setup
    raw = reply('new_experiment', method_id='daily_metric_description_v1')
    request = prepare(ws)
    record = store(ws, request, raw)
    assert record['status'] == 'validated' and record['semantic_review'] == 'not_reviewed'
    assert record['origin'] == 'fixed_fixture' and record['usage'] is None and record['raw_response'] == raw
    action, = record['assessment']['actions']
    assert action['can_propose'] and not action['can_execute'] and not action['authorized_to_execute']
    assert action['blockers'] == ['new_plan_required', 'no_compute_budget']
    assert record['assessment']['compute_attempt_budget'] == 0
    assert store(ws, request, raw) == record
    with pytest.raises(ValueError, match='immutable'):
        store(ws, request, '{"proposals":[],"decision_reason":"Done"}')
    handoff['handoff_hash'] = 'source-b'
    second = store(ws, prepare(ws), '{"proposals":[],"decision_reason":"Done"}')
    assert proposals.read_receipts(ws.root, 'project-a', 'approval-a') == [second, record]
    assert proposals.read_receipts(ws.root, 'project-b', 'approval-a') == []
    with ws.connection(readonly=True) as conn:
        assert conn.execute('SELECT count(*) FROM confirmations').fetchone()[0] == 0


@pytest.mark.parametrize(('raw', 'status'), [
    ('broken json', 'rejected_format'),
    (reply('clarify', evidence_view='stock_volume_distribution'), 'rejected_format'),
    (reply('review_evidence', evidence_view='stock_event_groups'), 'rejected_binding'),
    (reply('clarify', authorized_to_execute=True), 'rejected_format'),
])
def test_rejected_originals_are_retained_without_action(setup, raw, status):
    ws, _, _ = setup
    receipt = store(ws, prepare(ws), raw)
    assert receipt['status'] == status and receipt['assessment'] is None
    assert receipt['raw_response'] == raw
