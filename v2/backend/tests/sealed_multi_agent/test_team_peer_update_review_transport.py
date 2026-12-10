"""Paid local review of an old work and exact late peer messages, followed by targeted review."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds, research_team_tools as tools
from app.research_lab import team_assistance_repair as assistance, team_consultation as peer, team_dispatch as dispatch
from app.research_lab import team_rejection as rejection
from app.research_lab import team_primary_repair as primary
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env
from test_team_assistance_repair_transport import scenario
from test_team_dispatch import sample_reply


@pytest.fixture
def late_peer(scenario, monkeypatch):
    def create(*, unpaid_old=False, unpaid_helper=False, old_producer='ordinary'):
        s = scenario()
        item = s['failed_helper']()
        original_send = transport.model_channel.send_once
        s.update(owner_calls=[], owner_unknown=False, old_work_ready=False)
        def send(route, messages, output, *, before_send, build_messages):
            slot = build_messages.__self__.purpose.split(':')[1]
            if slot not in ('data', 'tool_data', 'repair_data', 'review_peer_update'):
                return original_send(route, messages, output, before_send=before_send, build_messages=build_messages)
            before_send()
            s['calls'].append(slot)
            if slot in ('data', 'tool_data', 'repair_data'):
                raw = sample_reply('data', 'dataset')
                if slot == 'data' and not s['old_work_ready']:
                    if old_producer == 'tool':
                        raw = dict(tool_request=dict(op='prototype_capabilities'))
                    elif old_producer == 'repair':
                        raw['limits'][0]['refs'] = ['LOCAL_BAD_PARENT_REF']
            else:
                body = json.loads(messages[1]['content'])
                s['owner_calls'].append(deepcopy(body))
                assert 'LOCAL_BAD_HELPER_REPLY_STAYS_LOCAL' not in json.dumps(messages)
                if s['owner_unknown']:
                    raise OSError('Fixed unknown original peer update review ticket')
                raw = (dict(action='request_revision', reason='同事有效补充晚于原稿，须核当前结论是否仍成立。',
                    focus='核对新回信可支持的边界，保留仍未验证的覆盖限制。', decision_use='决定哪些旧限制可维持及需要怎样更新。',
                    refs=sorted(body['materials'])) if body['phase'] == 'initial' else
                    dict(action='accept_revision', reason='已核具体新稿、同事回信与保留限制，接受本次局部修订。'))
            return dict(content=json.dumps(raw), finish_reason='stop', usage=None)
        monkeypatch.setattr(transport.model_channel, 'send_once', send)
        with closing(sqlite3.connect(s['path'])) as db, db:
            parent = dispatch.dispatch(db, s['version'], s['parent'])
        raw = sample_reply('data', 'dataset') if unpaid_old else s['provider'].role('data', parent)
        old_descriptor = None
        if old_producer == 'tool':
            result = tools.accept(s['root'], s['project'], s['version'], s['parent'], parent['binding'], s['chain'], 1, raw, turn=0)
            raw = s['provider'].tool_turn('data', parent, 0, result)
            old_descriptor = transport.confirm_tool_completion(s['root'], s['project'], s['version'], s['chain'], parent, 0, raw)
        if old_producer == 'repair':
            with closing(sqlite3.connect(s['path'])) as db, db:
                with pytest.raises(ValueError) as failure:
                    dispatch.collect(db, s['version'], s['parent'], binding=parent['binding'], reply=raw)
                dispatch.collect(db, s['version'], s['parent'], binding=parent['binding'],
                    error='Actual old parent reply requires its own repair', rejected_reply=raw)
                old_base = primary.base(db, s['version'], s['parent'], project=s['project'])
                origin = {key: old_base['origin_producer'][key] for key in ('slot','ticket','wire_hash')}
                rejection.record(db, s['version'], 'primary', old_base['origin_ticket'], raw=raw,
                    errors=rejection.safe_primary_errors(old_base, raw, failure.value), producer=origin, origin=old_base)
                old_claim = rejection.prepare(db, s['version'], 'primary', old_base['origin_ticket'], base_request=old_base, project=s['project'])
            old_ticket = transport.role_repair_ticket(s['project'], s['version'], old_claim)
            raw = s['provider'].repair_role('data', old_claim, old_ticket)
            old_descriptor = dict(slot='repair_data', ticket=old_ticket, wire_hash=seal(s['provider']._messages(old_claim)))
            with closing(sqlite3.connect(s['path'])) as db, db:
                state = primary.receive(db, s['version'], s['parent'], packet=old_claim, raw=raw, producer=old_descriptor)
        else:
            with closing(sqlite3.connect(s['path'])) as db, db:
                state = dispatch.collect(db, s['version'], s['parent'], binding=parent['binding'], reply=raw, producer=old_descriptor)
        s['old_work_ready'] = True
        with closing(sqlite3.connect(s['path'])) as db, db:
            old_work = state['tasks'][s['parent']]['work_id']
            base = assistance.base(db, s['version'], item['helper']['task_id'], project=s['project'])
            producer = {key: base['origin_producer'][key] for key in ('slot','ticket','wire_hash')}
            rejection.record(db, s['version'], 'assistance', base['origin_ticket'], raw=item['raw'],
                errors=rejection.safe_assistance_errors(base, item['raw'], item['error']), producer=producer, origin=base)
            repair = rejection.prepare(db, s['version'], 'assistance', base['origin_ticket'], base_request=base, project=s['project'])
        repair_ticket = transport.role_repair_ticket(s['project'], s['version'], repair)
        raw = (dict(status='supported', finding='Local helper repair without its paid reply', refs=['dataset']) if unpaid_helper
               else s['provider'].repair_role('observer', repair, repair_ticket))
        producer = dict(slot='repair_observer', ticket=repair_ticket, wire_hash=seal(s['provider']._messages(repair)))
        with closing(sqlite3.connect(s['path'])) as db, db:
            assistance.receive(db, s['version'], item['helper']['task_id'], packet=repair, raw=raw, producer=producer)
            conversation = peer.view(db, s['version'], item['request']['request_id'])
            source = dict(task_id=s['parent'], old_work_id=old_work, request_binding=parent['binding'],
                          updates=[dict(request_id=conversation['request_id'], message_id=conversation['answer']['message_id'])])
            from app.research_lab import team_peer_update_review as domain
            assert source in domain.pending_sources(db, s['version'])
            packet = domain.prepare(db, s['version'], source, s['project'])
        s.update(domain=domain, item=item, source=source, old_work_id=old_work, packet=packet, owner_ticket=domain.ticket(packet))
        return s
    return create


def test_peer_update_paid_owner_requests_same_actor_revision_then_targeted_review(late_peer):
    s = late_peer()
    raw = s['provider'].review_peer_update(s['packet'], s['owner_ticket'])
    producer = dict(slot='review_peer_update', ticket=s['owner_ticket'], wire_hash=seal(s['provider']._messages(s['packet'])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        s['domain'].receive(db, s['version'], s['source'], binding=s['packet']['binding'], raw=raw, producer=producer)
        record = s['domain'].replay(db, s['version'], s['source'])
        assert record['application']['kind'] == 'peer_revision_requested'
        next_packet = dispatch.dispatch(db, s['version'], s['parent'])
    assert next_packet['binding'] != s['source']['request_binding'] and next_packet['task_id'] == s['parent']
    raw = s['provider'].role('data', next_packet)
    with closing(sqlite3.connect(s['path'])) as db, db:
        state = dispatch.collect(db, s['version'], s['parent'], binding=next_packet['binding'], reply=raw)
        new_work = state['tasks'][s['parent']]['work_id']
        assert new_work != s['old_work_id']
        targeted = s['domain'].prepare(db, s['version'], s['source'], s['project'], phase='targeted', new_work_id=new_work)
    ticket = s['domain'].ticket(targeted)
    assert ticket != s['owner_ticket']
    raw = s['provider'].review_peer_update(targeted, ticket)
    producer = dict(slot='review_peer_update', ticket=ticket, wire_hash=seal(s['provider']._messages(targeted)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        s['domain'].receive(db, s['version'], s['source'], binding=targeted['binding'], raw=raw, producer=producer)
        record = s['domain'].replay(db, s['version'], s['source'])
        assert record['application']['kind'] == 'peer_revision_accepted'
        assert s['old_work_id'] in dispatch.ws.view(db, state['notebook'])['work']
    assert s['provider'].known_peer_update(s['packet'], s['owner_ticket']) is not None
    assert s['provider'].known_peer_update(targeted, ticket) == raw
    proof = dict(source=s['source'], phase='targeted', claim_binding=targeted['binding'], new_work_id=new_work,
                 decision=raw, producer=producer, application=record['application'], repair_binding=None,
                 reopen=None, revision_binding=targeted['revision_binding'])
    transport.verify_peer_update_completion(s['root'], s['project'], s['version'], s['chain'], proof)
    assert s['calls'].count('review_peer_update') == 2 and s['calls'].count('data') == 3


@pytest.mark.parametrize('origin', ['old', 'helper'])
def test_peer_update_refuses_unpaid_work_or_selected_message(late_peer, origin):
    s = late_peer(unpaid_old=origin == 'old', unpaid_helper=origin == 'helper')
    before = list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].review_peer_update(s['packet'], s['owner_ticket'])
    assert s['calls'] == before and not s['owner_calls']


def test_local_owner_revision_application_cannot_authorize_same_role_new_send(late_peer):
    s = late_peer()
    decision = dict(action='request_revision', reason='Local owner decision without a model receipt',
                    focus='核晚到回信与旧稿限制。', decision_use='决定需要怎样更新。', refs=sorted(s['packet']['materials']))
    producer = dict(slot='review_peer_update', ticket=s['owner_ticket'], wire_hash=seal(s['provider']._messages(s['packet'])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        s['domain'].receive(db, s['version'], s['source'], binding=s['packet']['binding'], raw=decision, producer=producer)
        parent = dispatch.dispatch(db, s['version'], s['parent'])
    before = list(s['calls'])
    with pytest.raises(ValueError, match='peer update decision lacks its exact paid owner reply'):
        s['provider'].role('data', parent)
    assert s['calls'] == before


def test_unknown_peer_update_review_keeps_original_phase_claim_ticket(late_peer):
    s = late_peer()
    s['owner_unknown'] = True
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].review_peer_update(s['packet'], s['owner_ticket'])
    assert s['provider'].known_peer_update(s['packet'], s['owner_ticket']) is None
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].review_peer_update(s['packet'], s['owner_ticket'])
    assert s['calls'].count('review_peer_update') == 1
    with closing(sqlite3.connect(s['path'])) as db:
        record = s['domain'].replay(db, s['version'], s['source'])
        assert record['status'] == 'claimed' and record['ticket'] == s['owner_ticket'] and record['application'] is None


def test_peer_update_cannot_relabel_initial_claim_as_targeted(late_peer):
    s = late_peer()
    packet = deepcopy(s['packet'])
    packet.update(phase='targeted', new_work_id='f' * 64)
    packet['binding'] = seal({key: value for key, value in packet.items() if key != 'binding'})
    before = list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].review_peer_update(packet, transport.peer_update_review_ticket(s['project'], s['version'], packet))
    assert s['calls'] == before


@pytest.mark.parametrize('old_producer', ['tool', 'repair'])
def test_peer_update_old_work_proves_actual_tool_or_repair_producer(late_peer, old_producer):
    s = late_peer(old_producer=old_producer)
    raw = s['provider'].review_peer_update(s['packet'], s['owner_ticket'])
    assert raw['action'] == 'request_revision'
    assert s['calls'].count('tool_data') == int(old_producer == 'tool')
    assert s['calls'].count('repair_data') == int(old_producer == 'repair')
    assert s['calls'].count('review_peer_update') == 1


def test_local_targeted_acceptance_without_paid_owner_has_no_completion_proof(late_peer):
    s = late_peer()
    raw = s['provider'].review_peer_update(s['packet'], s['owner_ticket'])
    producer = dict(slot='review_peer_update', ticket=s['owner_ticket'], wire_hash=seal(s['provider']._messages(s['packet'])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        s['domain'].receive(db, s['version'], s['source'], binding=s['packet']['binding'], raw=raw, producer=producer)
        parent = dispatch.dispatch(db, s['version'], s['parent'])
    raw = s['provider'].role('data', parent)
    with closing(sqlite3.connect(s['path'])) as db, db:
        state = dispatch.collect(db, s['version'], s['parent'], binding=parent['binding'], reply=raw)
        new_work = state['tasks'][s['parent']]['work_id']
        packet = s['domain'].prepare(db, s['version'], s['source'], s['project'], phase='targeted', new_work_id=new_work)
        ticket = s['domain'].ticket(packet)
        raw = dict(action='accept_revision', reason='Local targeted decision without its paid model reply')
        producer = dict(slot='review_peer_update', ticket=ticket, wire_hash=seal(s['provider']._messages(packet)))
        s['domain'].receive(db, s['version'], s['source'], binding=packet['binding'], raw=raw, producer=producer)
        record = s['domain'].replay(db, s['version'], s['source'])
    proof = dict(source=s['source'], phase='targeted', claim_binding=packet['binding'], new_work_id=new_work,
                 decision=raw, producer=producer, application=record['application'], repair_binding=None,
                 reopen=None, revision_binding=packet['revision_binding'])
    before = list(s['calls'])
    with pytest.raises(ValueError, match='peer update decision lacks its exact paid owner reply'):
        transport.verify_peer_update_completion(s['root'], s['project'], s['version'], s['chain'], proof)
    assert s['calls'] == before and s['calls'].count('review_peer_update') == 1
