"""Current progress states one update; sealed progress retains its own decoder."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3
import pytest
from pydantic import ValidationError
from app.research_lab import team_dispatch as dispatch, team_owner_work as owner
from app.research_lab.planning import canonical
from test_team_task_material_scope import initial_owner, lead_start, env
from test_team_lead_owner_transport import accept
from test_team_owner_execution_boundaries import decision


def progress(**extra):
    return dict(summary='Read the metadata; next compare the declared source identity to decide whether evidence is available.',
                unresolved='Coverage remains unknown.',evidence_refs=['dataset'],next_action='continue',**extra)


def test_current_and_historical_progress_are_explicitly_separate():
    current=dispatch.parse_progress(progress(),progress_protocol=dispatch.TASK_PROGRESS_PROTOCOL,specialist=True)
    assert current['wait_for'] is None and set(current)=={'summary','unresolved','evidence_refs','next_action','wait_for'}
    old=progress(approach='Read another source.',decision_use='Choose whether to continue.',wait_for=None)
    with pytest.raises(ValidationError):
        dispatch.parse_progress(old,progress_protocol=dispatch.TASK_PROGRESS_PROTOCOL,specialist=True)
    assert dispatch.parse_progress(old,specialist=True)==old
    with pytest.raises(ValidationError):
        dispatch.parse_progress(dict(progress(),next_action='wait'),progress_protocol=dispatch.TASK_PROGRESS_PROTOCOL)


def test_owner_and_specialist_new_progress_continues_then_waits_with_original_task(initial_owner):
    s=initial_owner
    assert s['packet']['progress_protocol']==dispatch.TASK_PROGRESS_PROTOCOL
    assert set(s['packet']['schema']['$defs']['TaskProgress']['properties'])=={'summary','unresolved','evidence_refs','next_action','wait_for'}
    accept(s,s['packet'],dict(task_progress=progress()))
    with closing(sqlite3.connect(s['path'])) as db,db:
        next_packet=owner.prepare(db,s['version'],s['wid'])
    accept(s,next_packet,decision())
    with closing(sqlite3.connect(s['path'])) as db,db:
        task,=dispatch.status(db,s['version'])['tasks'].values()
        request=dispatch.dispatch(db,s['version'],task['task_id'])
        sent=dispatch._sent(dispatch._history(db,s['version']),task['task_id'])
        assert json.loads(sent['task']['assignment'])['progress_protocol']==dispatch.TASK_PROGRESS_PROTOCOL
        assert sent['request']['role']=='data'
    raw=dict(task_progress=progress());s['outputs'].append(raw)
    assert s['provider'].role('data',request)==raw
    with closing(sqlite3.connect(s['path'])) as db,db:
        state=dispatch.checkpoint(db,s['version'],task['task_id'],binding=request['binding'],progress=raw['task_progress'])
        assert state['tasks'][task['task_id']]['state']=='ready'
        revised=dispatch.dispatch(db,s['version'],task['task_id'])
        waiting=dict(progress(),next_action='wait',wait_for=dict(kind='due',at='2099-01-01T00:00:00Z',purpose='Check for a changed source.'))
    s['outputs'].append(dict(task_progress=waiting));s['provider'].role('data',revised)
    with closing(sqlite3.connect(s['path'])) as db,db:
        state=dispatch.checkpoint(db,s['version'],task['task_id'],binding=revised['binding'],progress=waiting)
        assert state['tasks'][task['task_id']]['state']=='waiting_input'
        checkpoints=[row['event'] for row in dispatch._history(db,s['version']) if row['event']['op']=='checkpoint']
        assert len(checkpoints)==2 and all(row['progress_protocol']==dispatch.TASK_PROGRESS_PROTOCOL for row in checkpoints)
    assert s['calls']==['owner_work','owner_work','data','data']



def test_wrong_progress_binding_precedes_model_schema_diagnosis(initial_owner):
    from test_team_role_receipt_boundaries import prepare_data
    from app.research_lab.team_execution_errors import PlatformExecutionBlocked
    s=initial_owner;task,request=prepare_data(s)
    with closing(sqlite3.connect(s['path'])) as db,db:
        with pytest.raises(PlatformExecutionBlocked):
            dispatch.checkpoint(db,s['version'],task['task_id'],binding='not-the-original-dispatch',progress={})
        with pytest.raises(ValidationError):
            dispatch.checkpoint(db,s['version'],task['task_id'],binding=request['binding'],progress={})
        assert dispatch.status(db,s['version'])['tasks'][task['task_id']]['state']=='dispatched'
