"""A primary successor needs a real paid lead creator at every model entry point."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_tools as tools
from app.research_lab import team_dispatch as dispatch, team_primary_repair as primary, team_rejection as rejection
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env
from test_team_primary_repair_transport import scenario as primary_scenario
from test_team_stalled_transport import stalled as stalled_parent
from test_team_dispatch import sample_reply


@pytest.fixture
def successor(stalled_parent,monkeypatch):
    def create(*,role='data',unpaid_creator=False,changed_creator_raw=False):
        s=stalled_parent()
        s.update(successor_id=None,successor_tool=False,successor_bad=False)
        sender=transport.model_channel.send_once
        source_task=next(task for task in s['packet']['tasks'] if task['source_task'])
        decision=dict(action='replace_task',reason='目标不变，以明确的不同办法接续当前受阻职责。',
            new_task=dict(role=role,goal=source_task['goal'],completion_criteria=source_task['completion_criteria'],
                refs=['dataset'],depends_on=[],approach='分别列出已知口径与缺口，只保留有来源的判断。',
                decision_use='据口径核对决定能回答哪一部分、还缺什么。'),redirects=[])
        def send(route,messages,output,*,before_send,build_messages):
            slot=build_messages.__self__.purpose.split(':')[1]
            if slot=='review_stalled' or s['successor_id'] is not None and slot in (role,'tool_'+role):
                before_send()
                s['calls'].append(slot)
                if slot=='review_stalled':
                    raw=decision
                elif s['successor_tool'] and slot==role:
                    raw=dict(tool_request=dict(op='prototype_capabilities'))
                else:
                    raw=sample_reply(role,'dataset')
                    if s['successor_bad'] and role=='data':
                        raw['limits'][0]['refs']=['LOCAL_BAD_SUCCESSOR_REF']
                return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))
            return sender(route,messages,output,before_send=before_send,build_messages=build_messages)
        monkeypatch.setattr(transport.model_channel,'send_once',send)
        raw=deepcopy(decision) if unpaid_creator else s['provider'].review_stalled(s['packet'],s['ticket'])
        if changed_creator_raw:
            raw=dict(raw,reason='Local text not returned on the actual creator ticket')
        producer=dict(slot='review_stalled',ticket=s['ticket'],wire_hash=seal(s['provider']._messages(s['packet'])))
        with closing(sqlite3.connect(s['path'])) as db,db:
            s['domain'].receive(db,s['version'],s['source'],binding=s['packet']['binding'],raw=raw,producer=producer)
            state=dispatch.status(db,s['version'])
            created=[task for key,task in state['tasks'].items() if key not in (s['task_id'],s['sibling'])]
            assert len(created)==1 and created[0]['predecessor_task_id']==s['task_id']
            s['successor_id']=created[0]['task_id']
            packet=dispatch.dispatch(db,s['version'],s['successor_id'])
        s.update(successor_packet=packet,successor_role=role,creator_decision=raw)
        return s
    return create


@pytest.mark.parametrize('role',['data','observer'])
def test_paid_creator_allows_successor_actual_role_contract_and_new_task_identity(successor,role):
    s=successor(role=role)
    raw=s['provider'].role(role,s['successor_packet'])
    with closing(sqlite3.connect(s['path'])) as db,db:
        state=dispatch.collect(db,s['version'],s['successor_id'],binding=s['successor_packet']['binding'],reply=raw)
        assert state['tasks'][s['successor_id']]['state']=='returned'
        assert state['tasks'][s['task_id']]['state']=='stopped'
    assert s['successor_id']!=s['task_id']


@pytest.mark.parametrize('fault',['unpaid','changed_raw'])
def test_local_successor_event_without_exact_paid_creator_cannot_send_role(successor,fault):
    s=successor(unpaid_creator=fault=='unpaid',changed_creator_raw=fault=='changed_raw')
    before=list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].role(s['successor_role'],s['successor_packet'])
    assert s['calls']==before


def test_paid_successor_creator_is_checked_again_for_tool_continuation(successor):
    s=successor()
    s['successor_tool']=True
    packet=s['successor_packet']
    intent=s['provider'].role('data',packet)
    result=tools.accept(s['root'],s['project'],s['version'],s['successor_id'],packet['binding'],s['chain'],1,intent,turn=0)
    assert s['provider'].tool_turn('data',packet,0,result)['observed'] is None
    assert s['calls'][-2:]==['data','tool_data']


def test_unpaid_successor_creator_cannot_send_tool_from_locally_registered_intent(successor):
    s=successor(unpaid_creator=True)
    packet=s['successor_packet']
    intent=dict(tool_request=dict(op='prototype_capabilities'))
    result=tools.accept(s['root'],s['project'],s['version'],s['successor_id'],packet['binding'],s['chain'],1,intent,turn=0)
    before=list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].tool_turn('data',packet,0,result)
    assert s['calls']==before


def test_unpaid_successor_creator_cannot_send_role_repair(successor):
    s=successor(unpaid_creator=True)
    packet=s['successor_packet']
    bad=sample_reply('data','dataset')
    bad['limits'][0]['refs']=['LOCAL_BAD_SUCCESSOR_REF']
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],s['successor_id'],binding=packet['binding'],
                         error='Retained local wrong successor final',rejected_reply=bad)
        base=primary.base(db,s['version'],s['successor_id'],project=s['project'])
        rejection.record(db,s['version'],'primary',base['origin_ticket'],raw=bad,
            errors=rejection.safe_primary_errors(base,bad,ValueError('wrong refs')),producer=base['origin_producer'],origin=base)
        claim=rejection.prepare(db,s['version'],'primary',base['origin_ticket'],base_request=base,project=s['project'])
    before=list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].repair_role('data',claim,transport.role_repair_ticket(s['project'],s['version'],claim))
    assert s['calls']==before
