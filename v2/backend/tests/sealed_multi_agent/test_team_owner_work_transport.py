"""Paid owner-stage steps share real helper execution and the original business finalizer."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_consultation as peer, team_coordination as coordination, team_dispatch as dispatch
from app.research_lab import team_rejection as rejection
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env
from test_team_coordination_transport import scenario
from test_team_coordination_repair_transport import repair_scenario
from test_team_dispatch import sample_reply


@pytest.fixture
def owner_scenario(repair_scenario, monkeypatch):
    def create(*, unpaid_terminal=False):
        from app.research_lab import team_owner_work as owner

        s = repair_scenario
        repair, repair_ticket = s['prepare_repair']()
        original_send = transport.model_channel.send_once
        s.update(owner_unknown=False, owner_wires=[], owner_outputs=[], helper_reply=dict(
            status='supported', finding='目录声明只支持身份及口径说明，不能替代实际覆盖证据。', refs=['intraday_catalogue']))
        hold = dict(hold=True, reason='待相关角色实际交件后复核本案，不盲改依赖。', reopen_when='相关角色提交确切阶段成果。')

        def send(route, messages, output, *, before_send, build_messages):
            slot = build_messages.__self__.purpose.split(':')[1]
            if slot not in ('repair_coordination', 'observer', 'owner_work', 'challenge'):
                return original_send(route, messages, output, before_send=before_send, build_messages=build_messages)
            before_send()
            s['calls'].append(slot)
            assert s['private_bad'] not in json.dumps(messages) and 'PRIVATE_DIRECTORY_ROW_STAYS_LOCAL' not in json.dumps(messages)
            if slot == 'repair_coordination':
                raw = deepcopy(hold)
            elif slot == 'observer':
                raw = sample_reply('observer', 'intraday_catalogue')
            elif slot == 'challenge':
                raw = deepcopy(s['helper_reply'])
            else:
                body = json.loads(messages[1]['content'])
                s['owner_wires'].append(deepcopy(body))
                if s['owner_unknown']:
                    raise OSError('Fixed unknown original owner-stage step receipt')
                raw = deepcopy(s['owner_outputs'][len(s['owner_wires'])-1])
            return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

        monkeypatch.setattr(transport.model_channel, 'send_once', send)
        raw = hold if unpaid_terminal else s['provider'].repair_coordination(repair, repair_ticket)
        producer = dict(slot='repair_coordination', ticket=repair_ticket, wire_hash=seal(s['provider']._messages(repair)))
        with closing(sqlite3.connect(s['path'])) as db, db:
            coordination.receive_repair(db, s['version'], s['original']['case_id'], packet=repair, raw=raw, producer=producer)
            terminal = rejection.replay(db, s['version'], 'coordination', s['original']['binding'])
            assert terminal['status'] == 'hold'
            related = dispatch.dispatch(db, s['version'], s['observer'])
        related_raw = s['provider'].role('observer', related)
        with closing(sqlite3.connect(s['path'])) as db, db:
            dispatch.collect(db, s['version'], s['observer'], binding=related['binding'], reply=related_raw)
            state = dispatch.status(db, s['version'])
            case = coordination.replay(db, s['version'], s['original']['case_id'])
            origin = dict(stage='coordination', case_id=case['case_id'], request_binding=case['request_binding'])
            activation = dict(stage='coordination', request_binding=case['claim']['binding'],
                terminal_result_binding=terminal['result']['binding'], terminal_status='hold',
                works=[dict(task_id=s['observer'], work_id=state['tasks'][s['observer']]['work_id'])])
            work_id = owner.ensure(db, s['version'], s['project'], origin, activation)
            packet = owner.prepare(db, s['version'], work_id)
        s.update(owner=owner, owner_work_id=work_id, owner_packet=packet, activation=activation, origin=origin)
        return s
    return create


def receive(s, packet, raw):
    producer = dict(slot='owner_work', ticket=transport.owner_work_ticket(s['project'], s['version'], packet),
                    wire_hash=seal(s['provider']._messages(packet)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        s['owner'].receive(db, s['version'], s['owner_work_id'], step_binding=packet['binding'], raw=raw, producer=producer)
        return s['owner'].require_result(db, s['version'], s['owner_work_id'], packet['binding'])


def test_owner_paid_progress_helper_and_business_continuation_preserve_original_tickets(owner_scenario):
    s = owner_scenario()
    progress = dict(summary='已接实际相关成果，先明确原问题及协助用途。', evidence_refs=['intraday_catalogue'],
        unresolved='目录身份说明是否足以支持本案依赖？', next_action='continue', wait_for=None,
        approach='将目录口径与实际覆盖分开，请另一职责核对限制。', decision_use='决定是否按现有成果恢复原分支。')
    ask = dict(role='challenge', question='当前目录身份和口径声明能否证明实际覆盖？',
        decision_use='据独立意见决定原协调案是否可恢复解释任务。', refs=['intraday_catalogue'], continuation=None)
    decision = dict(action='revise_dependencies', reason='真实相关成果和独立回信均保留覆盖未知，按已交成果安排当前解释。',
        dependencies=[dict(task_id=s['data'], depends_on=[s['observer']])], task_order=[], stopped_task_ids=[])
    s['owner_outputs'][:] = [dict(task_progress=progress), dict(ask_role=ask), dict(business_decision=decision)]
    first = s['owner_packet']
    ticket = transport.owner_work_ticket(s['project'], s['version'], first)
    assert s['provider'].known_owner_work(first, ticket) is None
    actual = s['provider'].owner_work(first, ticket)
    assert actual == dict(task_progress=progress)
    first_receipt = receive(s, first, actual)
    with closing(sqlite3.connect(s['path'])) as db, db:
        second = s['owner'].prepare(db, s['version'], s['owner_work_id'])
    assert second['parent_step_binding'] == first_receipt['result_binding'] and second['prior_progress']
    assert s['provider'].known_owner_work(first, ticket) == actual
    raw = s['provider'].owner_work(second, transport.owner_work_ticket(s['project'], s['version'], second))
    ask_receipt = receive(s, second, raw)
    with closing(sqlite3.connect(s['path'])) as db, db:
        registered = peer.submit_owner(db, s['version'], s['owner_work_id'], second['binding'], dict(ask_role=ask))
        helper = dispatch.dispatch(db, s['version'], registered['task_id'])
        task = dispatch.status(db, s['version'])['tasks'][registered['task_id']]
    assert task['kind'] == 'assistance' and task['parent_task_id'] is None
    assert task['parent_origin'] == dict(kind='owner_stage', owner_work_id=s['owner_work_id'],
        step_binding=second['binding'], stage_origin=s['origin'])
    reply = s['provider'].role('challenge', helper)
    assert reply == s['helper_reply']
    with closing(sqlite3.connect(s['path'])) as db, db:
        dispatch.collect(db, s['version'], registered['task_id'], binding=helper['binding'], reply=reply)
        conversation = peer.view(db, s['version'], registered['request_id'])
        third = s['owner'].prepare(db, s['version'], s['owner_work_id'])
    assert dict(kind='peer_message', request_id=registered['request_id'],
                message_id=conversation['answer']['message_id']) in third['input_origins']
    assert conversation['answer']['reply']['finding'] in json.dumps(third, ensure_ascii=False)
    final_raw = s['provider'].owner_work(third, transport.owner_work_ticket(s['project'], s['version'], third))
    final = receive(s, third, final_raw)
    assert final['output_kind'] == 'business_decision' and final['value'] == decision and final['application']
    transport.verify_owner_work_completion(s['root'], s['project'], s['version'], s['chain'], final)
    transport.verify_coordination_completion(s['root'], s['project'], s['version'], s['chain'], s['original'], decision)
    with closing(sqlite3.connect(s['path'])) as db:
        record = coordination.replay(db, s['version'], s['original']['case_id'])
        family = rejection.replay(db, s['version'], 'coordination', s['original']['binding'])
        assert record['raw']['reason'] == s['private_bad'] and family['result']['status'] == 'hold'
        assert s['owner'].require_result(db, s['version'], s['owner_work_id'], first['binding']) == first_receipt
        assert s['owner'].require_result(db, s['version'], s['owner_work_id'], second['binding'])['value'] == ask_receipt['value']
    assert s['provider'].known_owner_work(third, final['producer']['ticket']) == final_raw
    assert s['calls'].count('owner_work') == 3 and s['calls'].count('challenge') == 1


def test_owner_step_refuses_locally_accepted_terminal_without_actual_paid_reply(owner_scenario):
    s = owner_scenario(unpaid_terminal=True)
    before = list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].owner_work(s['owner_packet'], transport.owner_work_ticket(s['project'], s['version'], s['owner_packet']))
    assert s['calls'] == before


def test_unknown_owner_step_keeps_original_claim_and_ticket(owner_scenario):
    from app.api.research_team_round import RoleReceiptPending
    s = owner_scenario()
    s['owner_unknown'] = True
    packet = s['owner_packet']
    ticket = transport.owner_work_ticket(s['project'], s['version'], packet)
    with pytest.raises(RoleReceiptPending):
        s['provider'].owner_work(packet, ticket)
    assert s['provider'].known_owner_work(packet, ticket) is None
    with closing(sqlite3.connect(s['path'])) as db, db:
        assert s['owner'].prepare(db, s['version'], s['owner_work_id']) == packet
    with pytest.raises(RoleReceiptPending):
        s['provider'].owner_work(packet, ticket)
    assert s['calls'].count('owner_work') == 1


def test_owner_step_cannot_rebind_a_saved_claim_to_another_parent_case_or_scope(owner_scenario):
    s = owner_scenario()
    before = list(s['calls'])
    for fault in ('parent', 'case', 'scope'):
        packet = deepcopy(s['owner_packet'])
        if fault == 'parent':
            packet['parent_step_binding'] = 'f' * 64
        elif fault == 'case':
            packet['stage_origin']['case_id'] = 'f' * 64
        else:
            packet['materials']['unapproved'] = 'LOCAL_UNAPPROVED_OWNER_MATERIAL'
            packet['source_versions']['unapproved'] = 'f' * 64
        packet['binding'] = seal({key: value for key, value in packet.items() if key != 'binding'})
        with pytest.raises(ValueError):
            s['provider'].owner_work(packet, transport.owner_work_ticket(s['project'], s['version'], packet))
        assert s['calls'] == before


def test_owner_new_wire_contains_actual_paid_terminal_opinion_and_safe_errors(owner_scenario):
    s = owner_scenario()
    packet = s['owner_packet']
    with closing(sqlite3.connect(s['path'])) as db:
        family = rejection.replay(db, s['version'], 'coordination', s['original']['binding'])
    terminal = packet['terminal_context']
    assert terminal == dict(status='hold', hold_opinion={key: family['result']['raw'][key] for key in ('reason', 'reopen_when')},
                            safe_errors=family['rejections'][-1]['errors'])
    assert packet['prior_requests'] == []
    for ref, value in family['claim']['evidence']['materials'].items():
        assert packet['materials'][ref] == value
        assert packet['source_versions'][ref] == family['claim']['evidence']['source_versions'][ref]
    progress = dict(summary='已读本人暂留理由与安全拒因，依据实际新成果继续。', evidence_refs=['intraday_catalogue'],
        unresolved='现在的成果是否满足原暂留条件？', next_action='continue', wait_for=None,
        approach='对照原条件和当前成果后再提出具体协助。', decision_use='决定原案是否有足够依据恢复。')
    ask = dict(role='challenge', question='目录声明是否已经证明实际覆盖？',
        decision_use='区分可以采用的口径与仍需保留的覆盖缺口。', refs=['intraday_catalogue'], continuation=None)
    followup = dict(progress, summary='已接实际协助并回看本人原提问和用途。',
                    unresolved='应怎样把这项限制交回本案？', approach='逐项对照原提问、实际回信与原暂留条件。')
    s['owner_outputs'][:] = [dict(task_progress=progress), dict(ask_role=ask), dict(task_progress=followup)]
    ticket = transport.owner_work_ticket(s['project'], s['version'], packet)
    raw = s['provider'].owner_work(packet, ticket)
    actual_wire, = s['owner_wires']
    assert actual_wire['terminal_context'] == terminal
    assert terminal['hold_opinion']['reason'] in json.dumps(actual_wire, ensure_ascii=False)
    assert terminal['hold_opinion']['reopen_when'] in json.dumps(actual_wire, ensure_ascii=False)
    assert actual_wire['terminal_context']['safe_errors']['issues']
    assert s['private_bad'] not in json.dumps(actual_wire, ensure_ascii=False)
    receipt = receive(s, packet, raw)
    transport.verify_owner_work_completion(s['root'], s['project'], s['version'], s['chain'], receipt)
    assert s['provider'].known_owner_work(packet, ticket) == raw
    with closing(sqlite3.connect(s['path'])) as db, db:
        asked = s['owner'].prepare(db, s['version'], s['owner_work_id'])
    ask_raw = s['provider'].owner_work(asked, transport.owner_work_ticket(s['project'], s['version'], asked))
    receive(s, asked, ask_raw)
    with closing(sqlite3.connect(s['path'])) as db, db:
        registered = peer.submit_owner(db, s['version'], s['owner_work_id'], asked['binding'], dict(ask_role=ask))
        helper = dispatch.dispatch(db, s['version'], registered['task_id'])
    reply = s['provider'].role('challenge', helper)
    with closing(sqlite3.connect(s['path'])) as db, db:
        dispatch.collect(db, s['version'], registered['task_id'], binding=helper['binding'], reply=reply)
        resumed = s['owner'].prepare(db, s['version'], s['owner_work_id'])
    assert resumed['prior_requests'] == [dict(step_binding=asked['binding'], ask_role=ask)]
    message, = resumed['peer_messages']
    assert message['owner_step_binding'] == asked['binding']
    resumed_raw = s['provider'].owner_work(resumed, transport.owner_work_ticket(s['project'], s['version'], resumed))
    resumed_wire = s['owner_wires'][-1]
    assert resumed_wire['prior_requests'] == resumed['prior_requests']
    assert resumed_wire['peer_messages'][0]['owner_step_binding'] == asked['binding']
    assert resumed_wire['terminal_context'] == terminal
    assert ask['question'] in json.dumps(resumed_wire, ensure_ascii=False)
    assert ask['decision_use'] in json.dumps(resumed_wire, ensure_ascii=False)
    resumed_receipt = receive(s, resumed, resumed_raw)
    transport.verify_owner_work_completion(s['root'], s['project'], s['version'], s['chain'], resumed_receipt)
    assert s['calls'].count('owner_work') == 3 and s['calls'].count('challenge') == 1


@pytest.mark.parametrize('unpaid', ['progress', 'ask', 'helper', 'business'])
def test_owner_locally_accepted_records_cannot_authorize_the_next_actor(owner_scenario, unpaid):
    s = owner_scenario()
    progress = dict(summary='保留原问题，核新成果是否足以恢复依赖。', evidence_refs=['intraday_catalogue'],
        unresolved='独立意见是否改变目录覆盖限制？', next_action='continue', wait_for=None,
        approach='请另一职责复查目录与覆盖关系。', decision_use='据合法回信决定是否恢复原解释任务。')
    ask = dict(role='challenge', question='当前目录声明能否替代实际覆盖依据？',
        decision_use='决定本案依赖是否可按已交成果恢复。', refs=['intraday_catalogue'], continuation=None)
    decision = dict(action='revise_dependencies', reason='OWNER_FULL_SCOPE_REASON_FROM_ACTUAL_HELPER',
        dependencies=[dict(task_id=s['data'], depends_on=[s['observer']])], task_order=[], stopped_task_ids=[])
    outputs = [dict(task_progress=progress), dict(ask_role=ask), dict(business_decision=decision)]
    s['owner_outputs'][:] = deepcopy(outputs)
    first = s['owner_packet']
    raw = outputs[0] if unpaid == 'progress' else s['provider'].owner_work(
        first, transport.owner_work_ticket(s['project'], s['version'], first))
    receive(s, first, raw)
    with closing(sqlite3.connect(s['path'])) as db, db:
        second = s['owner'].prepare(db, s['version'], s['owner_work_id'])
    if unpaid == 'progress':
        before = list(s['calls'])
        with pytest.raises(ValueError, match='paid'):
            s['provider'].owner_work(second, transport.owner_work_ticket(s['project'], s['version'], second))
        assert s['calls'] == before
        return
    raw = outputs[1] if unpaid == 'ask' else s['provider'].owner_work(
        second, transport.owner_work_ticket(s['project'], s['version'], second))
    receive(s, second, raw)
    with closing(sqlite3.connect(s['path'])) as db, db:
        registered = peer.submit_owner(db, s['version'], s['owner_work_id'], second['binding'], outputs[1])
        helper = dispatch.dispatch(db, s['version'], registered['task_id'])
    if unpaid == 'ask':
        before = list(s['calls'])
        with pytest.raises(ValueError, match='paid'):
            s['provider'].role('challenge', helper)
        assert s['calls'] == before
        return
    reply = s['helper_reply'] if unpaid == 'helper' else s['provider'].role('challenge', helper)
    with closing(sqlite3.connect(s['path'])) as db, db:
        dispatch.collect(db, s['version'], registered['task_id'], binding=helper['binding'], reply=reply)
        third = s['owner'].prepare(db, s['version'], s['owner_work_id'])
        notebook = dispatch.ws.view(db, dispatch.status(db, s['version'])['notebook'])
    peer_ref = 'peer:' + registered['request_id']
    assert peer_ref in third['materials'] and peer_ref not in third['current_business_request']['materials']
    assert third['materials'][peer_ref] == notebook['sources'][peer_ref]
    assert third['source_versions'][peer_ref] == notebook['source_versions'][peer_ref]
    if unpaid == 'helper':
        before = list(s['calls'])
        with pytest.raises(ValueError, match='paid'):
            s['provider'].owner_work(third, transport.owner_work_ticket(s['project'], s['version'], third))
        assert s['calls'] == before
        return
    receipt = receive(s, third, outputs[2])
    with closing(sqlite3.connect(s['path'])) as db, db:
        followup = dispatch.dispatch(db, s['version'], s['data'])
    assignment = json.loads(json.loads(followup['messages'][1]['content'])['minimum_delivery'])
    assignment = json.loads(assignment['assignment'])
    opinion, = assignment['coordination_decisions']
    assert opinion['reason_visibility'] == 'outside_task_scope' and 'reason' not in opinion
    assert opinion['scope_fingerprint'] == seal({key: third[key] for key in ('materials', 'source_versions')})
    assert decision['reason'] not in json.dumps(followup, ensure_ascii=False)
    before = list(s['calls'])
    with pytest.raises(ValueError, match='paid'):
        transport.verify_owner_work_completion(s['root'], s['project'], s['version'], s['chain'], receipt)
    with pytest.raises(ValueError, match='paid'):
        s['provider'].role('data', followup)
    assert s['calls'] == before
