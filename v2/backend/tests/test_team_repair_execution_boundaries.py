"""Paid repair originals survive platform faults; author mistakes remain repairable."""
from contextlib import closing
from copy import deepcopy
import sqlite3
import pytest
from app.api import research_team_round as rounds, research_role_transport as transport
from app.research_lab import team_primary_repair as primary, team_rejection as rejection, team_dispatch as dispatch
from app.research_lab.team_execution_errors import PlatformExecutionBlocked
from app.research_lab.planning import seal
from test_team_role_receipt_boundaries import prepare_data, call
from test_team_task_material_scope import initial_owner, lead_start, env
from test_team_dispatch import sample_reply


def prepare_repair(s):
    task,request=prepare_data(s)
    raw=call(s,request,dict(unexpected='Actual fixed paid malformed original.'))
    with closing(sqlite3.connect(s['path'])) as db,db:
        rounds._receive_project_role(db,s['root'],s['project'],s['version'],'data',request,raw)
        base=primary.base(db,s['version'],task['task_id'],project=s['project'])
        packet=rejection.prepare(db,s['version'],'primary',base['origin_ticket'],base_request=base,project=s['project'])
    return task,packet


def pay_repair(s,packet,raw):
    ticket=transport.role_repair_ticket(s['project'],s['version'],packet)
    s['outputs'].append(raw)
    actual=s['provider'].repair_role('data',packet,ticket)
    return actual,dict(slot='repair_data',ticket=ticket,wire_hash=seal(s['provider']._messages(packet)))


@pytest.mark.parametrize('boundary',['source','store'])
def test_paid_repair_platform_fault_keeps_claim_and_reuses_original_receipt(initial_owner,monkeypatch,boundary):
    s=initial_owner;task,packet=prepare_repair(s)
    raw,producer=pay_repair(s,packet,sample_reply('data','dataset'))
    with closing(sqlite3.connect(s['path'])) as db,db:
        before=deepcopy(rejection.history(db,s['version'],'primary',packet['request_binding']))
        dispatch_before=deepcopy(dispatch._history(db,s['version']))
        with monkeypatch.context() as scoped:
            if boundary=='source':
                def fault(*args,**kwargs): raise ValueError('Fixed source identity fault.')
                scoped.setattr(primary,'require_base',fault)
            else:
                def fault(*args,**kwargs): raise sqlite3.OperationalError('Fixed receipt storage fault.')
                scoped.setattr(dispatch.roles.ws,'submit',fault)
            with pytest.raises(PlatformExecutionBlocked):
                primary.receive(db,s['version'],task['task_id'],packet=packet,raw=raw,producer=producer)
        assert rejection.history(db,s['version'],'primary',packet['request_binding'])==before
        assert dispatch._history(db,s['version'])==dispatch_before
        family=rejection.replay(db,s['version'],'primary',packet['request_binding'])
        assert family['status']=='claimed' and family['claim']==packet
        assert s['provider'].known_role_repair('data',packet,producer['ticket'])==raw
        result=primary.receive(db,s['version'],task['task_id'],packet=packet,raw=raw,producer=producer)
        assert result['tasks'][task['task_id']]['state']=='returned'
    assert s['calls']==['owner_work','data','repair_data']


def test_bad_paid_repair_stays_with_original_author_then_corrects(initial_owner):
    s=initial_owner;task,packet=prepare_repair(s)
    raw,producer=pay_repair(s,packet,dict(unrecognized='Second actual bad paid schema.'))
    with closing(sqlite3.connect(s['path'])) as db,db:
        primary.receive(db,s['version'],task['task_id'],packet=packet,raw=raw,producer=producer)
        family=rejection.replay(db,s['version'],'primary',packet['request_binding'])
        assert family['status']=='rejected'
        base=primary.base(db,s['version'],task['task_id'],project=s['project'])
        next_packet=rejection.prepare(db,s['version'],'primary',packet['request_binding'],base_request=base,project=s['project'])
        assert next_packet['parent_claim_binding']==packet['binding']
    raw,producer=pay_repair(s,next_packet,sample_reply('data','dataset'))
    with closing(sqlite3.connect(s['path'])) as db,db:
        done=primary.receive(db,s['version'],task['task_id'],packet=next_packet,raw=raw,producer=producer)
        assert done['tasks'][task['task_id']]['state']=='returned'
    assert s['calls']==['owner_work','data','repair_data','repair_data']
