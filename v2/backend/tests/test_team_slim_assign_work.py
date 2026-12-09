"""Current assignments express one reason; historical sealed contracts remain readable."""
from contextlib import closing
from copy import deepcopy
import sqlite3
import pytest
from pydantic import ValidationError
from app.research_lab import team_work_assignment as assignment, team_owner_work as owner, team_dispatch as dispatch, team_summary_work
from test_team_work_assignment_contract import contract
from test_team_task_material_scope import initial_owner, lead_start, env
from test_team_lead_owner_transport import accept
from test_team_dispatch import sample_reply


def test_slim_assignment_preserves_task_semantics_and_reason_is_not_new_work():
    packet,old,scope=contract()
    current={key:value for key,value in old.items() if key not in ('approach','decision_use')}
    packet['assignment_action_protocol']=assignment.ASSIGNMENT_ACTION_PROTOCOL
    packet['progress_protocol']=dispatch.TASK_PROGRESS_PROTOCOL
    jobs,signature=assignment.plan('v',packet,current,scope,dict(tasks={}))
    changed=deepcopy(current);changed['reason']='Rewording does not create a different study task.'
    same,new_signature=assignment.plan('v',packet,changed,scope,dict(tasks={}))
    assert jobs==same and signature==new_signature
    assert jobs[0]['refs']==current['tasks'][0]['refs']
    assert jobs[0]['goal']==current['tasks'][0]['goal']
    assert jobs[0]['completion_criteria']==current['tasks'][0]['completion_criteria']
    assert 'approach' not in jobs[0]['assignment'] and 'decision_use' not in jobs[0]['assignment']
    with pytest.raises(ValidationError):
        assignment.plan('v',packet,old,scope,dict(tasks={}))
    old_packet=deepcopy(packet);del old_packet['assignment_action_protocol'];del old_packet['progress_protocol']
    historical,_=assignment.plan('v',old_packet,old,scope,dict(tasks={}))
    assert 'approach' in historical[0]['assignment']


def test_new_owner_receives_old_wrapper_as_author_error_then_accepts_slim_action(initial_owner):
    s=initial_owner
    accept(s,s['packet'],dict(business_decision=dict(initial_answer='Metadata only.',minimum_delivery='Scoped limits.',
        assignments=[dict(task_ref='initial',role='data',goal='Read metadata.',completion_criteria='Cite limits.',
                          refs=['dataset'],depends_on=[],method_delivery=None)])))
    with closing(sqlite3.connect(s['path'])) as db,db:
        job,=dispatch.status(db,s['version'])['tasks'].values();request=dispatch.dispatch(db,s['version'],job['task_id'])
    raw=sample_reply('data','dataset');s['outputs'].append(raw);s['provider'].role('data',request)
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],job['task_id'],binding=request['binding'],reply=raw)
        episode=team_summary_work.select_episode(db,s['version'],s['project'])
        s['wid']=owner.ensure(db,s['version'],s['project'],episode['stage_origin'],episode['activation'])
        packet=owner.prepare(db,s['version'],s['wid'])
    assert packet['assignment_action_protocol']==assignment.ASSIGNMENT_ACTION_PROTOCOL
    assert set(packet['schema']['$defs']['AssignWork']['properties'])=={'reason','tasks','continuation'}
    task=dict(task_ref='followup',role='data',goal='Check one scoped issue.',completion_criteria='State evidenced limits.',
              refs=['dataset'],depends_on=[job['task_id']],method_delivery=None)
    old=dict(assign_work=dict(reason='Check remaining evidence.',approach='Read metadata.',decision_use='Choose next step.',tasks=[task]))
    from test_team_owner_execution_boundaries import paid
    raw,producer=paid(s,packet,old)
    with closing(sqlite3.connect(s['path'])) as db,db:
        result=owner.receive(db,s['version'],s['wid'],step_binding=packet['binding'],raw=raw,producer=producer)
        assert result['state']=='rejected'
        repaired=owner.prepare(db,s['version'],s['wid'])
    accept(s,repaired,dict(assign_work=dict(reason='Check remaining evidence.',tasks=[task])))
    with closing(sqlite3.connect(s['path'])) as db,db:
        event=next(row['event'] for row in dispatch._history(db,s['version']) if row['event']['op']==assignment.ASSIGNMENT_EVENT)
        assert event['assignment_action_protocol']==assignment.ASSIGNMENT_ACTION_PROTOCOL
        assert set(event['decision'])=={'reason','tasks','continuation'}
        assert event['assignments'][0]['depends_on']==[job['task_id']]


def test_slim_action_does_not_expand_material_or_dependency_permission():
    packet,old,scope=contract()
    packet.update(assignment_action_protocol=assignment.ASSIGNMENT_ACTION_PROTOCOL,progress_protocol=dispatch.TASK_PROGRESS_PROTOCOL)
    current={key:value for key,value in old.items() if key not in ('approach','decision_use')}
    illegal=deepcopy(current);illegal['tasks'][0]['refs']=['not-authorized']
    with pytest.raises(ValueError):
        assignment.plan('v',packet,illegal,scope,dict(tasks={}))
    illegal=deepcopy(current);illegal['tasks'][0]['depends_on']=['not-visible-task']
    with pytest.raises(ValueError):
        assignment.plan('v',packet,illegal,scope,dict(tasks={}))
