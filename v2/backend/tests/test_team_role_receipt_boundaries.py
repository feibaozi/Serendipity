"""Platform receipt faults preserve paid originals; author mistakes remain repairable."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_dispatch as dispatch, team_workspace_roles as roles
from app.research_lab.team_execution_errors import PlatformExecutionBlocked, RoleContractRejected
from test_team_owner_execution_boundaries import decision
from test_team_task_material_scope import initial_owner, lead_start, env
from test_team_lead_owner_transport import accept
from test_team_dispatch import sample_reply


def prepare_data(s):
    accept(s,s['packet'],decision())
    with closing(sqlite3.connect(s['path'])) as db,db:
        task,=dispatch.status(db,s['version'])['tasks'].values()
        request=dispatch.dispatch(db,s['version'],task['task_id'])
    return task,request


def call(s,request,raw):
    s['outputs'].append(raw)
    return s['provider'].role('data',request)


@pytest.mark.parametrize('boundary',['binding','projection','store'])
def test_paid_role_platform_fault_preserves_dispatch_and_original_then_reuses_same_receipt(initial_owner,monkeypatch,boundary):
    s=initial_owner;task,request=prepare_data(s);raw=call(s,request,sample_reply('data','dataset'))
    with closing(sqlite3.connect(s['path'])) as db,db:
        before=deepcopy(dispatch._history(db,s['version']))
        with monkeypatch.context() as scoped:
            if boundary=='projection':
                def fail(*args,**kwargs): raise ValueError('Fixed deterministic projection fault.')
                scoped.setattr(roles,'project_result',fail)
            elif boundary=='store':
                def fail(*args,**kwargs): raise sqlite3.OperationalError('Fixed storage fault.')
                scoped.setattr(roles.ws,'submit',fail)
            with pytest.raises(PlatformExecutionBlocked) as blocked:
                dispatch.collect(db,s['version'],task['task_id'],
                    binding='foreign-request' if boundary=='binding' else request['binding'],reply=raw)
        assert blocked.value.code=='role_receipt_binding_invalid'
        assert dispatch._history(db,s['version'])==before
        assert dispatch.status(db,s['version'])['tasks'][task['task_id']]['state']=='dispatched'
        # The producing provider has the original paid reply; no new call is made.
        assert s['provider'].known_reply('data',transport.task_ticket(s['project'],s['version'],request),request)==raw
        done=dispatch.collect(db,s['version'],task['task_id'],binding=request['binding'],reply=raw)
        assert done['tasks'][task['task_id']]['state']=='returned'
    assert s['calls']==['owner_work','data']


def test_paid_role_schema_error_still_records_failure_and_same_author_corrects(initial_owner):
    s=initial_owner;task,request=prepare_data(s);raw=call(s,request,dict(unexpected='Actual fixed invalid model reply.'))
    with closing(sqlite3.connect(s['path'])) as db,db:
        with pytest.raises(RoleContractRejected):
            dispatch.collect(db,s['version'],task['task_id'],binding=request['binding'],reply=raw)
        failed=dispatch.collect(db,s['version'],task['task_id'],binding=request['binding'],
            error='The actual paid role response violates its contract.',rejected_reply=raw)
        assert failed['tasks'][task['task_id']]['state']=='failed'
        changed=dispatch.feedback(db,s['version'],task['task_id'],expected_head=failed['head'],binding=request['binding'],
            issue='fixed-format',kind='format',note='Correct the response schema within the same assigned task.')
        assert changed['action']=='correct'
        revised=dispatch.dispatch(db,s['version'],task['task_id'])
    corrected=call(s,revised,sample_reply('data','dataset'))
    with closing(sqlite3.connect(s['path'])) as db,db:
        done=dispatch.collect(db,s['version'],task['task_id'],binding=revised['binding'],reply=corrected)
        assert done['tasks'][task['task_id']]['state']=='returned'
        assert done['tasks'][task['task_id']]['role']=='data'
    assert s['calls']==['owner_work','data','data']



def test_nonterminal_choice_errors_are_role_contracts_not_source_failures(initial_owner):
    from app.research_lab import team_consultation as peer, team_coordination as coordination
    s=initial_owner;task,request=prepare_data(s)
    with pytest.raises(RoleContractRejected):
        peer.normalize_ask(dict(role='observer',question='Check one detail.',decision_use='Choose the next task.',
            refs=['outside'],continuation=None),{'dataset':'Approved metadata.'},peer.PEER_PROTOCOL)
    with pytest.raises(RoleContractRejected):
        peer.normalize_ask(dict(role='observer',question='Check one detail.',decision_use='Choose the next task.'),
            {'dataset':'Metadata.','other':'Different material.'},peer.PEER_PROTOCOL)
    with closing(sqlite3.connect(s['path'])) as db,db:
        with pytest.raises(RoleContractRejected):
            dispatch.checkpoint(db,s['version'],task['task_id'],binding=request['binding'],progress=dict(
                summary='Need a colleague.',evidence_refs=['outside'],unresolved='One detail.',next_action='continue',
                approach='Ask observer.',decision_use='Choose next evidence.',wait_for=None))
        with pytest.raises(RoleContractRejected):
            coordination.submit(db,s['version'],task['task_id'],binding=request['binding'],request=dict(
                kind='dependency',requirement='Resolve a dependency.',impact='Next evidence depends on it.',
                related_task_ids=['not-an-actual-task'],refs=['dataset']))
        assert dispatch.status(db,s['version'])['tasks'][task['task_id']]['state']=='dispatched'
