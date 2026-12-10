"""An assistant's malformed tool continuation remains its original producer."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3
import getpass

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds, research_team_tools as tools
from app.research_lab import dialogue, specialist_rounds, team_dispatch as dispatch, team_rejection, team_owner_work as owner
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_team_task_material_scope import initial_owner, env
from test_team_lead_owner_transport import accept
from test_research_lab_dialogue_u2 import ROUTE, quote, grant, invoke


@pytest.fixture
def lead_start(env, monkeypatch):
    project = env.f.create(env.p['original_text'], env.d['dataset_id'])
    assert invoke(env, project, grant(env, project, quote(env, project))).status_code == 200
    alignment = env.client.get('/projects/' + project + '/intent-alignment').json()
    response = env.client.post('/projects/' + project + '/intent-confirmations', json=dict(
        expected_epoch=0, **alignment['proposal'], minimum_delivery='Check metadata scope.', confirm_intent=True))
    assert response.status_code == 200, response.text
    chain = ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='a' * 64, role_design=True)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: deepcopy(ROUTE))
    question, materials, version, path = rounds.context(env.ws.root, project)
    return dict(root=env.ws.root, workspace=env.ws, project=project, chain=chain, question=question,
        materials=materials, version=version, path=path, base=rounds.lead_request(question, materials, version), calls=[])


def _repaired_successor(initial_owner, monkeypatch):
    s = initial_owner
    accept(s, s['packet'], dict(ask_role=dict(role='data', question='核对登记目录的资料范围。',
        decision_use='判断还需要哪些资料。', refs=['dataset'], continuation=None)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, s['version'])['tasks'].values()
        assert task['kind'] == 'assistance'
        packet = dispatch.dispatch(db, s['version'], task['task_id'])
    intent = dict(tool_request=dict(op='catalogue_discover'))
    s['outputs'].append(intent)
    assert s['provider'].role('data', packet) == intent
    result = tools.accept(s['root'], s['project'], s['version'], task['task_id'], packet['binding'],
                          s['chain'], 1, intent, turn=0)
    assert result['status'] == 'available', result
    sends = []

    def sender(route, messages, output, *, before_send, build_messages, **kwargs):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        sends.append(slot)
        return dict(content=' \n  \n ' if slot == 'tool_data' else json.dumps(dict(
            status='unknown', finding='目录不能证明观测完整性。', refs=['dataset'])),
            finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', sender)
    with pytest.raises(transport.RoleReplyFormatRejected) as rejected:
        s['provider'].tool_turn('data', packet, 0, result)
    with closing(sqlite3.connect(s['path'])) as db:
        rounds._receive_role_json_format(db, s['root'], s['project'], s['version'],
                                        s['provider'], packet, rejected.value)
    origin_ticket = transport.task_ticket(s['project'], s['version'], packet)
    with closing(sqlite3.connect(s['path'])) as db, db:
        family = team_rejection.replay(db, s['version'], 'assistance', origin_ticket)
        claim = team_rejection.prepare(db, s['version'], 'assistance', origin_ticket,
                                       base_request=family['origin'], project=s['project'])
    ticket = team_rejection.ticket(s['project'], claim)
    assert rejected.value.ticket != ticket

    def ledger():
        with dialogue.connection(s['root']) as db:
            return [tuple(row) for row in db.execute(
                'SELECT grant_id,request_key,result,input_document FROM model_receipts ORDER BY grant_id,request_key')]

    before = ledger()
    # This used to raise the ancestor tool ticket as if it were the new repair.
    assert s['provider'].known_role_repair('data', claim, ticket) is None
    assert ledger() == before and sends == ['tool_data']
    with specialist_rounds.read_snapshot(s['path']) as db:
        family = team_rejection.replay(db, s['version'], 'assistance', origin_ticket)
        for field in ('ticket', 'wire_hash', 'content_hash'):
            changed = deepcopy(family['rejections'][0])
            if field == 'content_hash':
                changed['raw']['provider_format_rejection'][field] = 'f' * 64
            else:
                changed['producer'][field] = 'f' * 64
            with pytest.raises(ValueError):
                transport._verify_rejection_producer(db, s['root'], s['project'], s['version'],
                    s['chain'], family, changed, family['origin'], stage='assistance',
                    request_binding=origin_ticket)
    assert ledger() == before and sends == ['tool_data']
    repaired = s['provider'].repair_role('data', claim, ticket)
    assert repaired['status'] == 'unknown'
    assert sends == ['tool_data', 'repair_data']
    assert s['provider'].known_role_repair('data', claim, ticket) == repaired
    assert sends == ['tool_data', 'repair_data']
    with closing(sqlite3.connect(s['path'])) as db:
        rounds._receive_role_repair(db, s['root'], s['project'], s['version'], claim, repaired)
    with specialist_rounds.read_snapshot(s['path']) as db:
        assert dispatch.status(db, s['version'])['tasks'][task['task_id']]['state'] == 'returned'
    with closing(sqlite3.connect(s['path'])) as db, db:
        next_owner = owner.prepare(db, s['version'], s['wid'])
    owner_ticket = transport.owner_work_ticket(s['project'], s['version'], next_owner)
    after_repair = ledger()
    assert s['provider'].known_owner_work(next_owner, owner_ticket) is None
    with specialist_rounds.read_snapshot(s['path']) as db:
        projected = transport._owner_work_projection(db, s['root'], s['project'], s['version'],
            s['chain'], next_owner, owner_ticket, for_send=False)
    assert projected == dict(messages=s['provider']._messages(next_owner))
    assert {item['message']['op'] for item in next_owner['peer_messages']} == {'failure', 'repair_answer'}
    assert ledger() == after_repair and sends == ['tool_data', 'repair_data']
    final = dict(business_decision=dict(initial_answer='核查意见支持有据限制说明。',
        minimum_delivery=next_owner['current_business_request']['minimum_delivery'], assignments=[dict(
            task_ref='review', role='challenge', goal='检查现有核查意见。', completion_criteria='保留未决与依据。',
            refs=sorted(next_owner['materials']), depends_on=[], method_delivery=None)]))
    def owner_sender(route, messages, output, *, before_send, build_messages, **kwargs):
        before_send()
        sends.append(build_messages.__self__.purpose.split(':')[1])
        return dict(content=json.dumps(final), finish_reason='stop', usage=None)
    monkeypatch.setattr(transport.model_channel, 'send_once', owner_sender)
    accept(s, next_owner, final)
    with closing(sqlite3.connect(s['path'])) as db, db:
        task = next(t for t in dispatch.status(db, s['version'])['tasks'].values() if t['kind'] == 'primary')
        successor = dispatch.dispatch(db, s['version'], task['task_id'])
    before_projection = ledger()
    observed = []
    actual_peer_proof = transport._verify_peer_answer
    def observe(db, *args, **kwargs):
        observed.append((db, kwargs.get('owner_memo'), kwargs.get('scope_memo')))
        return actual_peer_proof(db, *args, **kwargs)
    monkeypatch.setattr(transport, '_verify_peer_answer', observe)
    first = s['provider']._projected('challenge', successor)
    first_contexts = list(observed)
    observed.clear()
    second = s['provider']._projected('challenge', successor)
    assert first == second
    assert first_contexts and observed
    assert all(o is not None and scope is not None for db, o, scope in first_contexts + observed)
    assert first_contexts[0][0] is not observed[0][0]
    assert first_contexts[0][1] is not observed[0][1]
    assert ledger() == before_projection
    assert sends == ['tool_data', 'repair_data', 'owner_work']
    return s, successor


def test_first_assistance_repair_verifies_original_tool_failure_before_sending(initial_owner, monkeypatch):
    _repaired_successor(initial_owner, monkeypatch)


def test_peer_memo_keeps_paid_history_but_user_stop_blocks_new_send(initial_owner, monkeypatch):
    from app.research_lab import team_consultation as peer
    s, successor = _repaired_successor(initial_owner, monkeypatch)
    calls = []
    original = transport._verify_role_repair_completion
    def repaired(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(transport, '_verify_role_repair_completion', repaired)
    def forbidden(*args, **kwargs):
        raise AssertionError('Stopped chain cannot send a model')
    monkeypatch.setattr(transport.model_channel, 'send_once', forbidden)
    with s['workspace'].connection(readonly=True) as metadata:
        before = tuple(metadata.execute('SELECT (SELECT count(*) FROM model_grants), '
                                         '(SELECT count(*) FROM model_receipts)').fetchone())
    with specialist_rounds.read_snapshot(s['path']) as db:
        helper = next(task for task in dispatch.status(db, s['version'])['tasks'].values()
                      if task['kind'] == 'assistance')
        request = peer.view(db, s['version'], helper['request_id'])
        memo = transport._owner_history_memo(db, s['root'], None)
        transport._verify_peer_answer(db, s['root'], s['project'], s['version'], s['chain'],
                                      request, owner_memo=memo)
        count = len(calls)
        assert count > 0 and any(key[0] == 'completed_peer_answer' for key in memo)
        ResearchChain(s['workspace']).stop(s['chain'], 'user_stop', 'Fixed independent live permission withdrawal.')
        # Paid historical provenance remains readable in the owned snapshot.
        transport._verify_peer_answer(db, s['root'], s['project'], s['version'], s['chain'],
                                      request, owner_memo=memo)
        assert len(calls) == count
        # The normal send path opens its own proof view and checks live consent.
        with pytest.raises(ValueError, match='current live team chain required|chain.*stopped|user_stop|permission'):
            s['provider'].role('challenge', successor)
    with s['workspace'].connection(readonly=True) as metadata:
        after = tuple(metadata.execute('SELECT (SELECT count(*) FROM model_grants), '
                                        '(SELECT count(*) FROM model_receipts)').fetchone())
    assert after == before
