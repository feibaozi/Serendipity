"""Read-only observations reuse the dispatch graph and immutable owner facts."""
from contextlib import closing
import sqlite3

from app.api import research_team_schedule as schedule
from app.research_lab import team_dispatch as dispatch
from test_research_lab_data_registration import commit, e
from test_team_task_material_scope import initial_owner, lead_start, env
from test_team_lead_owner_transport import accept
from test_team_owner_execution_boundaries import decision
from app.research_lab import team_summary_work, team_owner_work as owner
from app.research_lab import team_task_review
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def snapshot(root):
    return {str(path.relative_to(root)):path.read_bytes() for path in root.rglob('*.sqlite')}


def test_unstarted_status_does_not_initialize_review_or_queue(e):
    project=e.f.create('银行板块拉升时，大科技是否同步走弱，可能是资金腾挪吗？',commit(e)['dataset_id'])
    before=snapshot(e.ws.root)
    first=schedule.scheduling_status(e.ws.root,project)
    assert first==schedule.scheduling_status(e.ws.root,project)
    assert first['project']==dict(state='open',closure_state='open',review_state='not_started',description='课题开放；本轮尚未启动。')
    assert not first['tasks'] and not first['jobs'] and not first['attention']
    assert before==snapshot(e.ws.root)


def test_current_dispatch_and_waiting_facts_are_read_without_calls(initial_owner):
    s=initial_owner
    accept(s,s['packet'],decision())
    with closing(sqlite3.connect(s['path'])) as db,db:
        task,=dispatch.status(db,s['version'])['tasks'].values()
        request=dispatch.dispatch(db,s['version'],task['task_id'])
    calls=list(s['calls']);before=snapshot(s['root'])
    view=schedule.scheduling_status(s['root'],s['project'])
    assert view==schedule.scheduling_status(s['root'],s['project'])
    observed,=view['tasks']
    assert observed['state']=='dispatched' and observed['goal']==task['goal']
    assert view['attention'][0]['code']=='work_without_current_queue'
    assert s['calls']==calls and before==snapshot(s['root'])
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.checkpoint(db,s['version'],task['task_id'],binding=request['binding'],progress=dict(
            summary='Metadata inspected; wait for the declared due condition to decide the next check.',
            unresolved='No observations.',evidence_refs=['dataset'],next_action='wait',
            wait_for=dict(kind='due',at='2099-01-01T00:00:00Z',purpose='Check updated evidence.')))
    before=snapshot(s['root'])
    waiting=schedule.scheduling_status(s['root'],s['project'])['tasks'][0]
    assert waiting['state']=='waiting_input' and waiting['wait_for'][0]['kind']=='due'
    assert s['calls']==calls and before==snapshot(s['root'])


def test_explanations_preserve_review_edges_and_explicit_stops():
    parents=dict(p=dict(state='returned',work_id='actual-version'))
    task=dict(role='method',state='waiting',depends_on=['p'],review_dependencies=['p'])
    actual=schedule.task_explanation(task,parents)
    assert actual['wait_for']==[dict(kind='reviewed_delivery',task_id='p',work_id='actual-version',state='returned')]
    assert '实审' in actual['description'] and task['state']=='waiting'
    blocked=schedule.task_explanation(dict(task,state='blocked'),parents)
    assert blocked['state_label']=='依赖受阻'
    stopped=schedule.task_explanation(dict(task,state='stopped'),parents)
    assert '保持停止' in stopped['resume_when'] and stopped['wait_for']==[]


def test_explicit_round_stop_is_not_closure_or_missing_queue_alarm(initial_owner):
    s=initial_owner
    accept(s,s['packet'],decision())
    with closing(sqlite3.connect(s['path'])) as db,db:
        task,=dispatch.status(db,s['version'])['tasks'].values()
        request=dispatch.dispatch(db,s['version'],task['task_id'])
    raw=sample_reply('data','dataset');s['outputs'].append(raw)
    assert s['provider'].role('data',request)==raw
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],task['task_id'],binding=request['binding'],reply=raw)
    before=snapshot(s['root']);calls=list(s['calls'])
    delivered=schedule.scheduling_status(s['root'],s['project'])
    warning,=[item for item in delivered['attention'] if item['code']=='delivery_without_review_consumer']
    assert warning['work_id']==delivered['tasks'][0]['work_id']
    assert s['calls']==calls and snapshot(s['root'])==before

    with closing(sqlite3.connect(s['path'])) as db,db:
        episode=team_summary_work.select_episode(db,s['version'],s['project'])
        s['wid']=owner.ensure(db,s['version'],s['project'],episode['stage_origin'],episode['activation'])
        packet=owner.prepare(db,s['version'],s['wid'])
    final=answer(packet['current_business_request']['evidence'],'stop_round')
    for item in final['items']:
        item.update(plan_readiness='blocked',delivery=dict(scope='required',status='blocked',work_id=item['work_id']))
    accept(s,packet,dict(business_decision=final))
    before=snapshot(s['root']);calls=list(s['calls'])
    view=schedule.scheduling_status(s['root'],s['project'])
    assert view['project']['state']=='round_stopped' and view['project']['closure_state']=='open'
    assert not view['attention']
    assert view==schedule.scheduling_status(s['root'],s['project'])
    assert s['calls']==calls and snapshot(s['root'])==before


def test_local_review_wait_does_not_hide_an_independent_paid_delivery(initial_owner):
    s=initial_owner
    spec=decision()
    base=spec['business_decision']['assignments'][0]
    spec['business_decision']['assignments']=[
        dict(base,task_ref='left',goal='Read the first independent metadata limit.'),
        dict(base,task_ref='right',goal='Read the second independent metadata limit.'),
        dict(base,task_ref='reviewed_child',role='custodian',goal='Use the explicitly reviewed first result.',
             depends_on=['left'],review_dependencies=['left'])]
    accept(s,s['packet'],spec)
    with closing(sqlite3.connect(s['path'])) as db,db:
        state=dispatch.status(db,s['version'])
        independent=[task for task in state['tasks'].values() if task['role']=='data']
        requests=[dispatch.dispatch(db,s['version'],task['task_id']) for task in independent]
    for task,request in zip(independent,requests,strict=True):
        raw=sample_reply('data','dataset');s['outputs'].append(raw)
        assert s['provider'].role('data',request)==raw
        with closing(sqlite3.connect(s['path'])) as db,db:
            dispatch.collect(db,s['version'],task['task_id'],binding=request['binding'],reply=raw)
    with closing(sqlite3.connect(s['path'])) as db,db:
        episode=team_task_review.select_episode(db,s['version'],s['project'])
        s['wid']=owner.ensure(db,s['version'],s['project'],episode['stage_origin'],episode['activation'])
        packet=owner.prepare(db,s['version'],s['wid'])
    scoped,=packet['current_business_request']['evidence']['items']
    accept(s,packet,dict(task_progress=dict(summary='Read this submission; wait for the declared evidence condition before deciding adoption.',
        unresolved='A source condition remains open.',evidence_refs=['dataset'],next_action='wait',
        wait_for=dict(kind='due',at='2099-01-01T00:00:00Z',purpose='Check the source condition.'))))
    before=snapshot(s['root']);calls=list(s['calls'])
    view=schedule.scheduling_status(s['root'],s['project'])
    waiting,=[item for item in view['owner_works'] if item['stage']=='task_review']
    assert waiting['state']=='waiting'
    warning,=[item for item in view['attention'] if item['code']=='delivery_without_review_consumer']
    assert warning['task_id']!=scoped['task_id']
    current={item['task_id']:item for item in view['tasks']}
    assert warning['work_id']==current[warning['task_id']]['work_id']
    assert view==schedule.scheduling_status(s['root'],s['project'])
    assert s['calls']==calls and snapshot(s['root'])==before


def test_wait_scope_is_exact_version_and_assistance_does_not_require_lead_review():
    def record(stage,work):
        return dict(state='waiting',stage_origin=dict(stage=stage),claim=dict(current_business_request=dict(
            evidence=dict(items=[dict(task_id='parent',work_id=work,state='returned')]))))
    assert schedule._held_deliveries([record('task_review','old')])=={('parent','old')}
    assert ('parent','new') not in schedule._held_deliveries([record('summary','old')])
    assert not schedule._held_deliveries([record('coordination','new')])
    reply=schedule.task_explanation(dict(role='observer',kind='assistance',state='returned'),{})
    assert reply['responsible']=='requester' and '直接使用' in reply['description']
