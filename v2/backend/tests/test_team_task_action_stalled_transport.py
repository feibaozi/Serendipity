"""A real action terminal keeps its stage while a paid lead replaces the primary task."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds, research_team_tools as tools
from app.research_lab import team_action_repair as action, team_dispatch as dispatch, team_rejection as rejection
from app.research_lab import team_stalled_review as stalled
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env
from test_team_primary_repair_transport import scenario as primary_scenario
from test_team_dispatch import sample_reply


@pytest.fixture
def action_stalled(primary_scenario, monkeypatch):
    def create(*, tool=False, terminal='no_progress', unpaid_terminal=False):
        s = primary_scenario(intraday=tool)
        progress = dict(summary='核当前资料口径，保留有据部分。', evidence_refs=[s['ref']], unresolved='仍需核查材料边界。',
            next_action='INVALID_ACTION_NEXT', approach='区分可答部分与缺口。', decision_use='决定下一步可保留哪些意见。', wait_for=None)
        invalid = dict(task_progress=progress)
        terminal_raw = (dict(hold=True, reason='当前动作尚需负责人选择不同办法。', reopen_when='负责人明确下一任务后继续。')
                        if terminal == 'hold' else deepcopy(invalid))
        s.update(owner_unknown=False, unmetered_owner=False, decision=None)
        def send(route, messages, output, *, before_send, build_messages):
            before_send()
            slot = build_messages.__self__.purpose.split(':')[1]
            s['calls'].append(slot)
            body = json.loads(messages[1]['content'])
            if slot == 'data':
                task = json.loads(json.loads(body['minimum_delivery'])['assignment'])
                raw = (dict(tool_request=dict(op='lookup_industry_index', query='801780.SI')) if tool else invalid)
                if task['task_id'] != s['task_id']:
                    assert task['predecessor_task_id'] == s['task_id'] and task['successor_spec']['approach']
                    raw = sample_reply('data', s['ref'])
            elif slot == 'tool_data':
                raw = invalid
            elif slot == 'repair_data':
                assert body['stage'] == 'task_action' and body['evidence']['kind'] == 'primary'
                raw = terminal_raw
            else:
                assert slot == 'review_stalled'
                assert body['source']['stage'] == 'task_action' and body['task_kind'] == 'primary'
                if s['owner_unknown']:
                    raise OSError('Fixed unknown original action-stalled owner ticket')
                s['decision'] = dict(action='replace_task', reason='保留原研究目标，以明确不同办法接续受阻任务。',
                    new_task=dict(role='data', goal='核同一登记口径。', completion_criteria='保留出处。', refs=[s['ref']], depends_on=[],
                        approach='分别列出材料已声明和仍待验证的范围；只交当前有据的限制意见。',
                        decision_use='据资料边界决定后续核查与可交付范围。'), redirects=[])
                raw = s['decision']
            return dict(content=json.dumps(raw), finish_reason='stop',
                        usage=None if slot == 'review_stalled' and s['unmetered_owner'] else dict(prompt_tokens=10, completion_tokens=20))
        monkeypatch.setattr(transport.model_channel, 'send_once', send)
        raw = s['provider'].role('data', s['request'])
        producer = None
        if tool:
            result = tools.accept(s['root'], s['project'], s['version'], s['task_id'], s['request']['binding'], s['chain'], 1, raw, turn=0)
            raw = s['provider'].tool_turn('data', s['request'], 0, result)
            producer = transport.confirm_tool_completion(s['root'], s['project'], s['version'], s['chain'], s['request'], 0, raw)
        with closing(sqlite3.connect(s['path'])) as db, db:
            dispatch.collect(db, s['version'], s['task_id'], binding=s['request']['binding'],
                             error='Actual invalid task-progress action', rejected_reply=raw, producer=producer)
            base = action.base(db, s['version'], s['task_id'], project=s['project'])
            with pytest.raises(ValueError) as rejected:
                dispatch.TaskProgress.model_validate(progress)
            origin = {key: base['origin_producer'][key] for key in ('slot', 'ticket', 'wire_hash')}
            rejection.record(db, s['version'], 'task_action', base['origin_ticket'], raw=raw,
                errors=rejection.safe_action_errors(base, raw, rejected.value), producer=origin, origin=base)
            claim = rejection.prepare(db, s['version'], 'task_action', base['origin_ticket'], base_request=base, project=s['project'])
        ticket = transport.role_repair_ticket(s['project'], s['version'], claim)
        raw = terminal_raw if unpaid_terminal else s['provider'].repair_role('data', claim, ticket)
        producer = dict(slot='repair_data', ticket=ticket, wire_hash=seal(s['provider']._messages(claim)))
        with closing(sqlite3.connect(s['path'])) as db, db:
            action.receive(db, s['version'], s['task_id'], packet=claim, raw=raw, producer=producer)
            family = rejection.replay(db, s['version'], 'task_action', base['origin_ticket'])
            assert family['status'] == terminal
            source = dict(stage='task_action', request_binding=base['origin_ticket'],
                          terminal_result_binding=family['result']['binding'], terminal_status=terminal)
            assert source in stalled.pending_sources(db, s['version'])
            packet = stalled.prepare(db, s['version'], source, project=s['project'])
        s.update(source=source, packet=packet, owner_ticket=stalled.ticket(packet), base=base, action_claim=claim, terminal_raw=terminal_raw)
        return s
    return create


def test_primary_action_terminal_paid_owner_creates_real_successor(action_stalled):
    s = action_stalled()
    s['unmetered_owner'] = True
    raw = s['provider'].review_stalled(s['packet'], s['owner_ticket'])
    producer = dict(slot='review_stalled', ticket=s['owner_ticket'], wire_hash=seal(s['provider']._messages(s['packet'])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        stalled.receive(db, s['version'], s['source'], binding=s['packet']['binding'], raw=raw, producer=producer)
        record = stalled.replay(db, s['version'], s['source'])
        successor, = [job for job in dispatch.status(db, s['version'])['tasks'].values() if job['predecessor_task_id'] == s['task_id']]
        assert successor['creator']['source']['stage'] == 'task_action' and successor['kind'] == 'primary'
        packet = dispatch.dispatch(db, s['version'], successor['task_id'])
    raw = s['provider'].role('data', packet)
    with closing(sqlite3.connect(s['path'])) as db, db:
        state = dispatch.collect(db, s['version'], packet['task_id'], binding=packet['binding'], reply=raw)
        assert state['tasks'][packet['task_id']]['state'] == 'returned'
        assert not any(row['event']['op'] == 'checkpoint' for row in dispatch._history(db, s['version']))
    proof = dict(source=s['source'], task_kind='primary', claim_binding=s['packet']['binding'], repair_binding=None,
                 decision=s['decision'], producer=producer, application=record['application'])
    transport.verify_stalled_review_completion(s['root'], s['project'], s['version'], s['chain'], proof)
    assert s['provider'].known_stalled_review(s['packet'], s['owner_ticket']) == s['decision']
    assert s['provider'].known_role_repair('data', s['action_claim'],
        transport.role_repair_ticket(s['project'], s['version'], s['action_claim'])) == s['terminal_raw']
    assert s['calls'] == ['data', 'repair_data', 'review_stalled', 'data']


def test_tool_action_terminal_preserves_actual_paid_origin_and_source_stage(action_stalled):
    s = action_stalled(tool=True)
    assert s['base']['origin_producer']['slot'] == 'tool_data' and s['base']['source_scope']
    raw = s['provider'].review_stalled(s['packet'], s['owner_ticket'])
    producer = dict(slot='review_stalled', ticket=s['owner_ticket'], wire_hash=seal(s['provider']._messages(s['packet'])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        stalled.receive(db, s['version'], s['source'], binding=s['packet']['binding'], raw=raw, producer=producer)
        record = stalled.replay(db, s['version'], s['source'])
        successor, = [job for job in dispatch.status(db, s['version'])['tasks'].values() if job['predecessor_task_id'] == s['task_id']]
        packet = dispatch.dispatch(db, s['version'], successor['task_id'])
    s['provider'].role('data', packet)
    proof = dict(source=s['source'], task_kind='primary', claim_binding=s['packet']['binding'], repair_binding=None,
                 decision=raw, producer=producer, application=record['application'])
    transport.verify_stalled_review_completion(s['root'], s['project'], s['version'], s['chain'], proof)
    assert s['calls'] == ['data', 'tool_data', 'repair_data', 'review_stalled', 'data']


def test_action_stalled_rejects_terminal_without_paid_actor_reply(action_stalled):
    s = action_stalled(unpaid_terminal=True)
    before = list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].review_stalled(s['packet'], s['owner_ticket'])
    assert s['calls'] == before


@pytest.mark.parametrize('fault', ['kind', 'stage'])
def test_action_stalled_cannot_relabel_source_or_task_kind(action_stalled, fault):
    s = action_stalled()
    packet = deepcopy(s['packet'])
    if fault == 'kind':
        packet['task_kind'] = 'assistance'
    else:
        packet['source']['stage'] = 'primary'
    packet['binding'] = seal({key: value for key, value in packet.items() if key != 'binding'})
    before = list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].review_stalled(packet, transport.stalled_review_ticket(s['project'], s['version'], packet))
    assert s['calls'] == before


def test_action_stalled_unknown_owner_never_changes_original_ticket(action_stalled):
    s = action_stalled()
    s['owner_unknown'] = True
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].review_stalled(s['packet'], s['owner_ticket'])
    assert s['provider'].known_stalled_review(s['packet'], s['owner_ticket']) is None
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].review_stalled(s['packet'], s['owner_ticket'])
    assert s['calls'] == ['data', 'repair_data', 'review_stalled']


def test_action_hold_uses_primary_capability_without_changing_its_family_stage(action_stalled):
    s = action_stalled(terminal='hold')
    raw = s['provider'].review_stalled(s['packet'], s['owner_ticket'])
    assert raw['action'] == 'replace_task' and s['packet']['task_kind'] == 'primary'
    assert s['packet']['source']['stage'] == 'task_action' and s['packet']['source']['terminal_status'] == 'hold'
