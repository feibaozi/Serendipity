"""A repaired progress action proves its new paid wire and exact applied checkpoint."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_tools as tools
from app.api import research_team_round as rounds
from app.research_lab import team_dispatch as dispatch, team_rejection
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env
from test_team_primary_repair_transport import scenario as primary_scenario


@pytest.fixture
def action_origin(primary_scenario, monkeypatch):
    def create(*, tool=False, unpaid=False):
        s = primary_scenario(intraday=tool)
        progress = dict(summary='核过当前材料，保留继续核查记录。', evidence_refs=[s['ref']], unresolved='仍需完成资料口径核对。',
                        next_action='continue', approach='核对当前材料的可用边界。',
                        decision_use='据此判断可保留的限制。', wait_for=None)
        invalid = dict(task_progress=dict(progress, next_action='advance'))
        valid = dict(task_progress=progress)
        def send(route, messages, output, *, before_send, build_messages):
            before_send()
            slot = build_messages.__self__.purpose.split(':')[1]
            s['calls'].append(slot)
            if slot == 'data':
                raw = dict(tool_request=dict(op='lookup_industry_index', query='801780.SI')) if tool else invalid
            elif slot == 'tool_data':
                raw = invalid
            else:
                assert slot == 'repair_data'
                s['wires'].append(deepcopy(messages))
                if s['unknown']:
                    raise OSError('Fixed interruption of original progress repair')
                raw = valid
            return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))
        monkeypatch.setattr(transport.model_channel, 'send_once', send)
        packet = s['request']
        raw = invalid if unpaid else s['provider'].role('data', packet)
        producer = None
        if tool:
            result = tools.accept(s['root'], s['project'], s['version'], s['task_id'], packet['binding'],
                                  s['chain'], 1, raw, turn=0)
            raw = s['provider'].tool_turn('data', packet, 0, result)
            producer = transport.confirm_tool_completion(s['root'], s['project'], s['version'], s['chain'], packet, 0, raw)
        with closing(sqlite3.connect(s['path'])) as db, db:
            dispatch.collect(db, s['version'], s['task_id'], binding=packet['binding'],
                             error='Retained invalid progress action', rejected_reply=raw, producer=producer)
            from app.research_lab import team_action_repair as action
            base = action.base(db, s['version'], s['task_id'], project=s['project'])
            errors = team_rejection.safe_action_errors(base, raw, ValueError('invalid progress action'))
            team_rejection.record(db, s['version'], 'task_action', base['origin_ticket'], raw=raw, errors=errors,
                producer={key: base['origin_producer'][key] for key in ('slot', 'ticket', 'wire_hash')}, origin=base)
            claim = team_rejection.prepare(db, s['version'], 'task_action', base['origin_ticket'],
                                           base_request=base, project=s['project'])
        s.update(base=base, claim=claim, progress=progress, action=action,
                 ticket=transport.role_repair_ticket(s['project'], s['version'], claim))
        return s
    return create


@pytest.mark.parametrize('tool', [False, True])
def test_progress_repair_proves_new_paid_action_and_exact_application(action_origin, tool):
    s = action_origin(tool=tool)
    claim, ticket, provider = s['claim'], s['ticket'], s['provider']
    assert provider.known_role_repair('data', claim, ticket) is None
    raw = provider.repair_role('data', claim, ticket)
    producer = dict(slot='repair_data', ticket=ticket, wire_hash=seal(provider._messages(claim)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        state = s['action'].receive(db, s['version'], s['task_id'], packet=claim, raw=raw, producer=producer)
        job = state['tasks'][s['task_id']]
        assert job['state'] == 'ready' and job['progress'] == s['progress']
        checkpoint = next(row['event'] for row in dispatch._history(db, s['version'])
                          if row['event']['op'] == 'checkpoint' and row['event']['task_id'] == s['task_id'])
        receipt = checkpoint['action_receipt']
        assert receipt['origin_request_binding'] == s['request']['binding']
        assert receipt['repair_binding'] == claim['binding'] and receipt['producer'] == producer
        assert checkpoint['source_scope'] == s['base']['source_scope']
        before = state['head']
        duplicate = s['action'].receive(db, s['version'], s['task_id'], packet=claim, raw=raw, producer=producer)
        assert duplicate['head'] == before
        next_packet = dispatch.dispatch(db, s['version'], s['task_id'])
        assert next_packet['binding'] != s['request']['binding']
        assert s['progress']['summary'] in json.dumps(next_packet, ensure_ascii=False)
    provider.released = False
    assert provider.known_role_repair('data', claim, ticket) == raw
    transport.verify_action_repair_completion(s['root'], s['project'], s['version'], s['chain'], receipt, s['progress'])
    with pytest.raises(ValueError):
        transport.verify_action_repair_completion(s['root'], s['project'], s['version'], s['chain'],
                                                  receipt, dict(s['progress'], summary='Unpaid changed progress'))
    with pytest.raises(ValueError):
        transport.verify_action_repair_completion(s['root'], s['project'], s['version'], s['chain'],
                                                  dict(receipt, task_id=s['sibling']), s['progress'])
    assert s['calls'] == ['data'] + (['tool_data'] if tool else []) + ['repair_data']


def test_progress_repair_refuses_unpaid_original_action(action_origin):
    s = action_origin(unpaid=True)
    with pytest.raises(ValueError):
        s['provider'].repair_role('data', s['claim'], s['ticket'])
    assert s['calls'] == []


def test_unknown_progress_repair_does_not_change_original_claim_or_send_again(action_origin):
    s = action_origin()
    s['unknown'] = True
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].repair_role('data', s['claim'], s['ticket'])
    assert s['provider'].known_role_repair('data', s['claim'], s['ticket']) is None
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].repair_role('data', s['claim'], s['ticket'])
    assert s['calls'] == ['data', 'repair_data']


def test_locally_applied_progress_without_new_paid_reply_has_no_completion_proof(action_origin):
    s = action_origin()
    producer = dict(slot='repair_data', ticket=s['ticket'], wire_hash=seal(s['provider']._messages(s['claim'])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        state = s['action'].receive(db, s['version'], s['task_id'], packet=s['claim'],
                                    raw={'task_progress': s['progress']}, producer=producer)
        assert state['tasks'][s['task_id']]['state'] == 'ready'
        checkpoint = next(row['event'] for row in dispatch._history(db, s['version'])
                          if row['event']['op'] == 'checkpoint' and row['event']['task_id'] == s['task_id'])
    with pytest.raises(ValueError, match='paid new reply'):
        transport.verify_action_repair_completion(s['root'], s['project'], s['version'], s['chain'],
                                                  checkpoint['action_receipt'], s['progress'])
    assert s['calls'] == ['data']


@pytest.mark.parametrize('fault', ['stage', 'task', 'role', 'scope'])
def test_progress_repair_rejects_changed_action_origin(action_origin, fault):
    s = action_origin(tool=True)
    claim = deepcopy(s['claim'])
    if fault == 'stage':
        claim['stage'] = 'primary'
    elif fault == 'task':
        claim['evidence']['task_id'] = s['sibling']
    elif fault == 'role':
        claim['evidence']['role'] = 'method'
    else:
        claim['evidence']['source_scope'] = {}
    claim['binding'] = seal({key: value for key, value in claim.items() if key != 'binding'})
    before = list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].repair_role('data', claim, transport.role_repair_ticket(s['project'], s['version'], claim))
    assert s['calls'] == before
