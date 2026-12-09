"""Paid assistance terminal -> lead disposition -> exact parent snapshot proof."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab import team_assistance_repair as assistance, team_consultation as peer
from app.research_lab import team_dispatch as dispatch, team_rejection as rejection, team_stalled_review as stalled
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env
from test_team_assistance_repair_transport import scenario
from test_team_dispatch import sample_reply


@pytest.fixture
def helper_stalled(scenario, monkeypatch):
    def create(*, terminal='no_progress', unpaid_terminal=False, wrong_raw=False, helper_tool=False, tool_parent=False):
        s = scenario(helper_role='data' if helper_tool else 'observer', helper_tool=helper_tool, tool_parent=tool_parent)
        item = s['failed_helper']()
        with closing(sqlite3.connect(s['path'])) as db, db:
            base = assistance.base(db, s['version'], item['helper']['task_id'], project=s['project'])
            producer = {key: base['origin_producer'][key] for key in ('slot', 'ticket', 'wire_hash')}
            rejection.record(db, s['version'], 'assistance', base['origin_ticket'], raw=item['raw'],
                errors=rejection.safe_assistance_errors(base, item['raw'], item['error']), producer=producer, origin=base)
            claim = rejection.prepare(db, s['version'], 'assistance', base['origin_ticket'], base_request=base, project=s['project'])
        original_send = transport.model_channel.send_once
        s.update(review_unknown=False, review_unmetered=False, review_bad=False, owner_wires=[])
        terminal_raw = (dict(hold=True, reason='当前协助问题需要负责人审阅。', reopen_when='有具体不同办法时继续。')
                        if terminal == 'hold' else dict(item['raw'], finding='只改说明，仍未纠正同一引用错误。'))
        def send(route, messages, output, *, before_send, build_messages):
            slot = build_messages.__self__.purpose.split(':')[1]
            if slot == 'review_stalled':
                before_send()
                s['calls'].append(slot)
                s['owner_wires'].append(deepcopy(messages))
                assert s['marker'] not in json.dumps(messages) and 'LOCAL_BAD_HELPER_REF' not in json.dumps(messages)
                if s['review_unknown']:
                    raise OSError('Fixed unknown original assistance-stalled review')
                raw = dict(action='stop_affected', reason='停止本次具体协助，保留父任务的独立研究选择。',
                           affected_task_ids=[item['helper']['task_id']])
                if s['review_bad']:
                    raw['affected_task_ids'] = [s['parent']]
                return dict(content=json.dumps(raw), finish_reason='stop',
                            usage=None if s['review_unmetered'] else dict(prompt_tokens=10, completion_tokens=20))
            result = original_send(route, messages, output, before_send=before_send, build_messages=build_messages)
            if slot == 'repair_' + s['role']:
                result['content'] = json.dumps(terminal_raw)
            return result
        monkeypatch.setattr(transport.model_channel, 'send_once', send)
        repair_ticket = transport.role_repair_ticket(s['project'], s['version'], claim)
        raw = terminal_raw if unpaid_terminal else s['provider'].repair_role(s['role'], claim, repair_ticket)
        if wrong_raw:
            raw = dict(raw, finding='Unpaid changed terminal opinion')
        producer = dict(slot='repair_' + s['role'], ticket=repair_ticket, wire_hash=seal(s['provider']._messages(claim)))
        with closing(sqlite3.connect(s['path'])) as db, db:
            assistance.receive(db, s['version'], item['helper']['task_id'], packet=claim, raw=raw, producer=producer)
            family = rejection.replay(db, s['version'], 'assistance', base['origin_ticket'])
            assert family['status'] == terminal
            source = dict(stage='assistance', request_binding=base['origin_ticket'],
                          terminal_result_binding=family['result']['binding'], terminal_status=terminal)
            assert source in stalled.pending_sources(db, s['version'])
            packet = stalled.prepare(db, s['version'], source, project=s['project'])
        s.update(item=item, base=base, source=source, packet=packet, ticket=stalled.ticket(packet))
        return s
    return create


def apply(s, *, unpaid=False):
    raw = (dict(action='stop_affected', reason='未支付的本地负责人决定。', affected_task_ids=[s['item']['helper']['task_id']])
           if unpaid else s['provider'].review_stalled(s['packet'], s['ticket']))
    producer = dict(slot='review_stalled', ticket=s['ticket'], wire_hash=seal(s['provider']._messages(s['packet'])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        stalled.receive(db, s['version'], s['source'], binding=s['packet']['binding'], raw=raw, producer=producer)
        record = stalled.replay(db, s['version'], s['source'])
    return raw, dict(source=s['source'], claim_binding=s['packet']['binding'], repair_binding=None,
                     decision=raw, producer=producer, application=record['application'])


def test_assistance_stalled_paid_stop_has_exact_parent_disposition_and_completion(helper_stalled):
    s = helper_stalled()
    s['review_unmetered'] = True
    raw, proof = apply(s)
    assert proof['application']['kind'] == 'assistance_stop'
    transport.verify_stalled_review_completion(s['root'], s['project'], s['version'], s['chain'], proof)
    with closing(sqlite3.connect(s['path'])) as db, db:
        record = peer.view(db, s['version'], s['item']['request']['request_id'])
        assert record['answer'] is None and record['failure']['message_id'] == s['item']['failure']['message_id']
        assert [item['op'] for item in record['messages']] == ['failure', 'disposition']
        assert dispatch.status(db, s['version'])['tasks'][s['item']['helper']['task_id']]['state'] == 'stopped'
        next_parent = dispatch.dispatch(db, s['version'], s['parent'])
    before = list(s['calls'])
    assert s['provider'].known_stalled_review(s['packet'], s['ticket']) == raw
    assert s['calls'] == before
    s['provider'].role('data', next_parent)
    assert s['calls'].count('review_stalled') == 1 and s['calls'].count('data') == 2


@pytest.mark.parametrize('fault', ['unpaid_terminal', 'wrong_raw'])
def test_assistance_stalled_rejects_unpaid_or_changed_terminal(helper_stalled, fault):
    s = helper_stalled(**{fault: True})
    before = list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].review_stalled(s['packet'], s['ticket'])
    assert s['calls'] == before


def test_assistance_stalled_unknown_never_resends_original_ticket(helper_stalled):
    s = helper_stalled()
    s['review_unknown'] = True
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].review_stalled(s['packet'], s['ticket'])
    assert s['provider'].known_stalled_review(s['packet'], s['ticket']) is None
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].review_stalled(s['packet'], s['ticket'])
    assert s['calls'].count('review_stalled') == 1


@pytest.mark.parametrize('terminal,helper_tool', [('hold', False), ('no_progress', True)])
def test_assistance_stalled_supports_hold_and_actual_helper_tool_ancestry(helper_stalled, terminal, helper_tool):
    s = helper_stalled(terminal=terminal, helper_tool=helper_tool)
    _, proof = apply(s)
    transport.verify_stalled_review_completion(s['root'], s['project'], s['version'], s['chain'], proof)
    assert s['packet']['source']['stage'] == 'assistance'
    if helper_tool:
        assert s['base']['origin_producer']['slot'] == 'tool_data' and s['base']['source_scope']


def test_parent_new_wire_rejects_local_disposition_without_paid_owner(helper_stalled):
    s = helper_stalled()
    _, proof = apply(s, unpaid=True)
    with closing(sqlite3.connect(s['path'])) as db, db:
        packet = dispatch.dispatch(db, s['version'], s['parent'])
    before = list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].role('data', packet)
    with pytest.raises(ValueError):
        s['provider'].known_reply('data', transport.task_ticket(s['project'], s['version'], packet), packet)
    with pytest.raises(ValueError):
        transport.verify_stalled_review_completion(s['root'], s['project'], s['version'], s['chain'], proof)
    assert s['calls'] == before


def test_parent_narrow_scope_receives_structural_disposition_without_owner_reason(helper_stalled):
    s = helper_stalled(tool_parent=True)
    raw, _ = apply(s)
    with closing(sqlite3.connect(s['path'])) as db, db:
        packet = dispatch.dispatch(db, s['version'], s['parent'])
    wire = json.dumps(packet['messages'], ensure_ascii=False)
    assert raw['reason'] not in wire and 'outside_parent_scope' in wire
    assert 'source_scope' not in wire and 'scope_fingerprint' in wire
    s['provider'].role('data', packet)


def test_assistance_stalled_owner_repair_preserves_actual_lower_source(helper_stalled, monkeypatch):
    s = helper_stalled()
    s['review_bad'] = True
    bad, _ = apply(s)
    with closing(sqlite3.connect(s['path'])) as db, db:
        base = stalled.repair_base(db, s['version'], s['source'])
        producer = dict(slot='review_stalled', ticket=s['ticket'], wire_hash=seal(s['provider']._messages(s['packet'])))
        rejection.record(db, s['version'], 'stalled_review', s['packet']['binding'], raw=bad,
            errors=rejection.safe_stalled_review_errors(base, bad, ValueError('wrong affected task')), producer=producer)
        claim = rejection.prepare(db, s['version'], 'stalled_review', s['packet']['binding'],
                                  base_request=base, project=s['project'])
    original_send = transport.model_channel.send_once
    def send(route, messages, output, *, before_send, build_messages):
        if build_messages.__self__.purpose != 'precompute_team:repair_stalled_review':
            return original_send(route, messages, output, before_send=before_send, build_messages=build_messages)
        before_send()
        s['calls'].append('repair_stalled_review')
        raw = dict(action='stop_affected', reason='仅停止原协助，继续保留父任务的研究选择。',
                   affected_task_ids=[s['item']['helper']['task_id']])
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)
    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    ticket = transport.stalled_review_repair_ticket(s['project'], s['version'], claim)
    raw = s['provider'].repair_stalled_review(claim, ticket)
    producer = dict(slot='repair_stalled_review', ticket=ticket, wire_hash=seal(s['provider']._messages(claim)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        stalled.receive_repair(db, s['version'], s['source'], packet=claim, raw=raw, producer=producer)
        record = stalled.replay(db, s['version'], s['source'])
        packet = dispatch.dispatch(db, s['version'], s['parent'])
    assert record['raw'] == bad and record['effective_raw'] == raw
    assert s['provider'].known_stalled_review(s['packet'], s['ticket']) == bad
    assert s['provider'].known_stalled_review_repair(claim, ticket) == raw
    proof = dict(source=s['source'], claim_binding=s['packet']['binding'], repair_binding=claim['binding'],
                 decision=raw, producer=producer, application=record['application'])
    transport.verify_stalled_review_completion(s['root'], s['project'], s['version'], s['chain'], proof)
    s['provider'].role('data', packet)
    assert s['calls'].count('review_stalled') == s['calls'].count('repair_stalled_review') == 1


@pytest.mark.parametrize('entry', ['tool', 'primary', 'task_action'])
def test_parent_followup_entry_rejects_unpaid_disposition_before_new_send(helper_stalled, entry):
    """Local follow-up registration cannot stand in for the owner's actual paid wire."""
    s = helper_stalled()
    apply(s, unpaid=True)
    with closing(sqlite3.connect(s['path'])) as db, db:
        packet = dispatch.dispatch(db, s['version'], s['parent'])
    before = list(s['calls'])
    if entry == 'tool':
        from app.api import research_team_tools as tools
        result = tools.accept(s['root'], s['project'], s['version'], s['parent'], packet['binding'], s['chain'], 1,
                              dict(tool_request=dict(op='prototype_capabilities')), turn=0)
        with pytest.raises(ValueError, match='stalled completion lacks its exact paid original reply'):
            s['provider'].tool_turn('data', packet, 0, result)
        with pytest.raises(ValueError, match='stalled completion lacks its exact paid original reply'):
            s['provider'].known_tool_reply('data', packet, 0, result)
    else:
        from app.research_lab import team_action_repair, team_primary_repair
        domain = team_primary_repair if entry == 'primary' else team_action_repair
        if entry == 'primary':
            raw = sample_reply('data', 'dataset')
            raw['limits'][0]['refs'] = ['UNREGISTERED_PARENT_REF']
            errors = rejection.safe_primary_errors
        else:
            raw = dict(task_progress=dict(summary='本地待核进度', evidence_refs=['dataset'], unresolved=[],
                next_action='INVALID_NEXT_ACTION', approach='记录未决项', decision_use='决定是否继续', wait_for=None))
            errors = rejection.safe_action_errors
        with closing(sqlite3.connect(s['path'])) as db, db:
            dispatch.collect(db, s['version'], s['parent'], binding=packet['binding'],
                             error='Local unproven follow-up artifact', rejected_reply=raw)
            base = domain.base(db, s['version'], s['parent'], project=s['project'])
            producer = {key: base['origin_producer'][key] for key in ('slot', 'ticket', 'wire_hash')}
            rejection.record(db, s['version'], entry, base['origin_ticket'], raw=raw,
                             errors=errors(base, raw, ValueError('local fixture')), producer=producer, origin=base)
            claim = rejection.prepare(db, s['version'], entry, base['origin_ticket'], base_request=base, project=s['project'])
        ticket = transport.role_repair_ticket(s['project'], s['version'], claim)
        with pytest.raises(ValueError, match='stalled completion lacks its exact paid original reply'):
            s['provider'].repair_role('data', claim, ticket)
        with pytest.raises(ValueError, match='stalled completion lacks its exact paid original reply'):
            s['provider'].known_role_repair('data', claim, ticket)
    assert s['calls'] == before
