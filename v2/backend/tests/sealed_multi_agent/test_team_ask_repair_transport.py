"""A repaired peer request sends helpers only under its actual new paid ask wire."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds, research_team_tools as tools
from app.research_lab import team_dispatch as dispatch, team_consultation as peer, team_rejection
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env
from test_team_primary_repair_transport import scenario as primary_scenario


@pytest.fixture
def ask_origin(primary_scenario, monkeypatch):
    def create(*, tool=False, continuation=False, unpaid=False):
        s = primary_scenario(intraday=tool)
        s['answer_ref'] = s['ref']
        progress = dict(summary='先保留可独立核对的工作。', evidence_refs=[s['ref']], unresolved='等同事核对边界。',
                        next_action='continue', approach='核对资料描述与原问题。', decision_use='据核对结果保留限制。', wait_for=None)
        def ask(ref):
            return dict(role='observer', question='核对当前材料的适用边界。', decision_use='判断当前限制是否充分。',
                        refs=[ref], continuation=progress if continuation else None)
        invalid = dict(ask_role=ask('LOCAL_INVALID_ASK_REF'))
        def send(route, messages, output, *, before_send, build_messages):
            before_send()
            slot = build_messages.__self__.purpose.split(':')[1]
            s['calls'].append(slot)
            if slot == 'data':
                raw = dict(tool_request=dict(op='lookup_industry_index', query='801780.SI')) if tool else invalid
            elif slot == 'tool_data':
                s['answer_ref'] = json.loads(messages[-1]['content'])['source_ref']
                raw = invalid
            elif slot == 'repair_data':
                assert 'LOCAL_INVALID_ASK_REF' not in json.dumps(messages)
                if s['unknown']:
                    raise OSError('Fixed unknown original ask repair')
                raw = dict(ask_role=ask(s['answer_ref']))
            else:
                assert slot == 'observer'
                s['helper_wire'] = deepcopy(messages)
                raw = dict(status='supported', finding='材料支持保留明确的边界说明。', refs=[s['answer_ref']])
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
            with pytest.raises(ValueError) as failure:
                peer.submit_task(db, s['version'], packet['binding'], raw['ask_role'])
            dispatch.collect(db, s['version'], s['task_id'], binding=packet['binding'],
                             error='Retained rejected ask', rejected_reply=raw, producer=producer)
            from app.research_lab import team_action_repair as action
            base = action.base(db, s['version'], s['task_id'], project=s['project'])
            assert base['action_kind'] == 'ask_role'
            errors = team_rejection.safe_action_errors(base, raw, failure.value)
            team_rejection.record(db, s['version'], 'task_action', base['origin_ticket'], raw=raw, errors=errors,
                producer={key: base['origin_producer'][key] for key in ('slot','ticket','wire_hash')}, origin=base)
            claim = team_rejection.prepare(db, s['version'], 'task_action', base['origin_ticket'],
                                           base_request=base, project=s['project'])
        s.update(base=base, claim=claim, action=action, continuation=continuation,
                 ticket=transport.role_repair_ticket(s['project'], s['version'], claim))
        return s
    return create


def apply(s, *, paid=True):
    raw = (s['provider'].repair_role('data', s['claim'], s['ticket']) if paid else
           dict(ask_role=dict(role='observer', question='核对当前材料的适用边界。', decision_use='判断当前限制是否充分。',
                              refs=[s['answer_ref']], continuation=None)))
    producer = dict(slot='repair_data', ticket=s['ticket'], wire_hash=seal(s['provider']._messages(s['claim'])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        state = s['action'].receive(db, s['version'], s['task_id'], packet=s['claim'], raw=raw, producer=producer)
        assert state['tasks'][s['task_id']]['state'] == ('ready' if s['continuation'] else 'waiting_input')
        request_id, = state['tasks'][s['task_id']]['peer_requests']
        request = peer.view(db, s['version'], request_id)
        helper = dispatch.dispatch(db, s['version'], request['task_id'])
    return raw, request, helper


@pytest.mark.parametrize('tool,continuation', [(False,False),(True,False),(False,True),(True,True)])
def test_repaired_ask_paid_wire_allows_exact_helper_and_shared_continuation(ask_origin, tool, continuation):
    s = ask_origin(tool=tool, continuation=continuation)
    raw, request, helper = apply(s)
    receipt = request['action_receipt']
    transport.verify_action_repair_completion(s['root'],s['project'],s['version'],s['chain'],receipt,raw['ask_role'])
    with pytest.raises(ValueError):
        transport.verify_action_repair_completion(s['root'],s['project'],s['version'],s['chain'],receipt,
                                                  dict(raw['ask_role'],question='Unpaid changed question'))
    with pytest.raises(ValueError):
        transport.verify_action_repair_completion(s['root'],s['project'],s['version'],s['chain'],
                                                  dict(receipt,task_id=s['sibling']),raw['ask_role'])
    reply = s['provider'].role('observer', helper)
    with closing(sqlite3.connect(s['path'])) as db, db:
        dispatch.collect(db,s['version'],helper['task_id'],binding=helper['binding'],reply=reply)
        if continuation:
            checkpoint, = [row['event'] for row in dispatch._history(db,s['version'])
                           if row['event']['op']=='checkpoint' and row['event']['task_id']==s['task_id']]
            assert checkpoint['action_receipt']==receipt and checkpoint['progress']==raw['ask_role']['continuation']
        resumed=dispatch.dispatch(db,s['version'],s['task_id'])
        assert resumed['binding']!=s['request']['binding']
        assert request['request_id'] in json.dumps(resumed)
    s['provider'].released=False
    assert s['provider'].known_role_repair('data',s['claim'],s['ticket'])==raw
    transport.verify_action_repair_completion(s['root'],s['project'],s['version'],s['chain'],receipt,raw['ask_role'])
    assert s['calls']==['data']+(['tool_data'] if tool else [])+['repair_data','observer']


def test_helper_rejects_local_applied_ask_without_actual_new_paid_reply(ask_origin):
    s=ask_origin()
    raw, request, helper=apply(s,paid=False)
    with pytest.raises(ValueError):
        s['provider'].role('observer',helper)
    assert s['calls']==['data']


def test_ask_repair_rejects_unpaid_original_action(ask_origin):
    s=ask_origin(unpaid=True)
    with pytest.raises(ValueError):
        s['provider'].repair_role('data',s['claim'],s['ticket'])
    assert s['calls']==[]


def test_unknown_ask_repair_keeps_same_claim_ticket(ask_origin):
    s=ask_origin()
    s['unknown']=True
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].repair_role('data',s['claim'],s['ticket'])
    assert s['provider'].known_role_repair('data',s['claim'],s['ticket']) is None
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].repair_role('data',s['claim'],s['ticket'])
    assert s['calls']==['data','repair_data']


def test_helper_after_repaired_tool_ask_refuses_changed_registered_source(ask_origin):
    s=ask_origin(tool=True)
    raw, request, helper=apply(s)
    with closing(sqlite3.connect(s['path'])) as db, db:
        notebook=dispatch.ws.view(db,dispatch.status(db,s['version'])['notebook'])
        ref=next(iter(s['base']['source_scope']))
        dispatch.ws.correct_source(db,notebook['project'],parent=notebook['head'],ref=ref,
                                   value='Changed registered safe source',reason='Isolated source integrity test')
    before=list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].role('observer',helper)
    assert s['calls']==before==['data','tool_data','repair_data']
