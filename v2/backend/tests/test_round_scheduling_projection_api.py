"""Safe read-only HTTP projection of real fixed paid research-round facts."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_team_schedule as schedule, research_team_round as rounds, research_role_transport as transport
from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary
from app.research_lab import team_owner_work as owner, team_summary_work, team_research_rounds as research
from test_round_catalogue_discovery import env, lead_start, initial_owner
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_scheduling_status import snapshot


@pytest.mark.parametrize('lead_start',[True],indirect=True)
@pytest.mark.parametrize('ending',['applied','interrupted'])
def test_http_round_progress_reuses_fixed_membership_paid_results_and_review(initial_owner,env,ending):
    s=initial_owner
    prefix=f"/projects/{s['project']}/team-review/scheduling-status"
    def observe():
        before,calls=snapshot(s['root']),list(s['calls'])
        response=env.client.get(prefix)
        assert response.status_code==200,response.text
        assert response.headers['cache-control']=='no-store'
        value=response.json()
        assert response.json()==env.client.get(prefix).json()
        assert before==snapshot(s['root']) and calls==s['calls']
        assert str(s['root']) not in json.dumps(value['research_round'])
        return value['research_round']
    assert observe() is None
    queued=env.client.post(f"/projects/{s['project']}/team-review/jobs",json=dict(
        review_version=s['version'],allow_role_projection=True))
    assert queued.status_code==202,queued.text
    raw=dict(business_decision=dict(initial_answer='Check local metadata.',minimum_delivery='Record limits.',assignments=[
        dict(task_ref=role,role=role,goal='Report metadata limits.',completion_criteria='Cite current scope.',
             refs=sorted(s['materials']),depends_on=[]) for role in ('data','custodian')]))
    s['outputs'].append(raw)
    actual=s['provider'].owner_work(s['packet'],transport.owner_work_ticket(s['project'],s['version'],s['packet']))
    with closing(sqlite3.connect(s['path'])) as db:
        rounds._receive_owner_work(db,s['root'],s['project'],s['version'],s['packet'],actual)
    initial=observe()
    assert len(initial['task_ids'])==len(initial['unreceived_task_ids'])==2
    assert initial['replies']==[] and initial['review'] is initial['ready_binding'] is None
    sent=[]
    for role in ('data','custodian'):
        with closing(sqlite3.connect(s['path'])) as db,db:
            task=next(t for t in dispatch.status(db,s['version'])['tasks'].values() if t['role']==role)
            packet=dispatch.dispatch(db,s['version'],task['task_id'])
        raw=sample_reply(role,'_question',s['question'])
        s['outputs'].append(raw)
        actual=s['provider'].role(role,packet)
        sent.append((role,packet,actual))
        if role=='data':
            with closing(sqlite3.connect(s['path'])) as db:
                rounds._receive_project_role(db,s['root'],s['project'],s['version'],role,packet,actual)
            partial=observe()
            assert partial['task_ids']==initial['task_ids'] and len(partial['replies'])==len(partial['unreceived_task_ids'])==1
            assert partial['ready_binding'] is partial['review'] is None
    if ending=='interrupted':
        chain=env.client.get(f"/projects/{s['project']}/chain").json()['chain']
        stopped=env.client.post(f"/projects/{s['project']}/chain/stop",json=dict(state_hash=chain['state_hash'],
            reason='user_stop',detail='Fixed projection stop.',confirm_stop=True))
        assert stopped.status_code==200,stopped.text
    role,packet,actual=sent[-1]
    with closing(sqlite3.connect(s['path'])) as db:
        rounds._receive_project_role(db,s['root'],s['project'],s['version'],role,packet,actual)
    if ending=='interrupted':
        late=observe()
        assert late['interruption']==dict(reason='user_stop')
        assert len(late['replies'])==len(late['unreceived_task_ids'])==len(late['late_replies'])==1
        assert late['ready_binding'] is late['review'] is None
        assert late['late_owner_reply_count']==0
        return
    ready=observe()
    assert len(ready['replies'])==2 and ready['unreceived_task_ids']==[] and ready['ready_binding']
    assert ready['review'] is None
    with closing(sqlite3.connect(s['path'])) as db,db:
        db.execute('BEGIN IMMEDIATE')
        episode=team_summary_work.select_episode(db,s['version'],s['project'])
        wid=owner.ensure(db,s['version'],s['project'],episode['stage_origin'],episode['activation'])
        packet=owner.prepare(db,s['version'],wid)
    s['outputs'].append(dict(business_decision=answer(packet['current_business_request']['evidence'],'stop_round')))
    actual=s['provider'].owner_work(packet,transport.owner_work_ticket(s['project'],s['version'],packet))
    with closing(sqlite3.connect(s['path'])) as db:
        rounds._receive_owner_work(db,s['root'],s['project'],s['version'],packet,actual)
    reviewed=observe()
    assert reviewed['review']['phase']=='applied'
    assert reviewed['review']['owner_work_id']==wid
    assert reviewed['interruption'] is None and reviewed['late_replies']==[]
    with closing(sqlite3.connect(s['path'])) as db:
        current=list(research.rounds(db,s['version'],s['project']).values())[-1]
    assert reviewed==schedule._research_round({current['round_id']:current})


@pytest.mark.parametrize('phase',['returned','accepted','applied'])
def test_safe_projection_preserves_saved_review_phase_and_does_not_infer_readiness(phase):
    # Pure shape test only; no claim that this constructed state is a paid runtime.
    record=dict(published_task_ids=['a'],stopped_slots={},resolution_ready=False,resolution_review=None,slot_dispositions=[],round_id='r',task_ids=['a'],replies={},unreceived_task_ids=['a'],ready_binding=None,
        review=dict(phase=phase,owner_work_id='w',step_binding='s',result_binding='p',binding='b',raw='PRIVATE'),
        interruption=None,late_replies={},late_owner_replies={})
    value=schedule._research_round({'r':record})
    assert value['review']['phase']==phase and value['ready_binding'] is None
    assert 'PRIVATE' not in json.dumps(value) and 'raw' not in value['review']
