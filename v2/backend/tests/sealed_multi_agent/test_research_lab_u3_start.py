import json
import threading
from concurrent.futures import ThreadPoolExecutor
import pytest

from test_research_lab_dialogue_u2 import env,create
from test_research_lab_u3_plan import local,preview


def approved(e):
    e,project,proposal=local(e);p=preview(e,project,proposal)
    r=e.client.post(f'/projects/{project}/plan-confirmations',json=dict(expected_epoch=0,plan_hash=p['plan_hash'],confirm=True))
    assert r.status_code==200
    return project,r.json()['approval_id']


def start(e,project,aid,**extra):
    return e.client.post(f'/projects/{project}/start',json=dict(approval_id=aid,confirm_start=True,**extra))


def test_run_get_is_readonly_and_never_initializes(env,tmp_path):
    e=env;project,aid=approved(e);before=e.ws.db_path.read_bytes()
    r=e.client.get(f'/projects/{project}/runs')
    assert r.status_code==200 and r.json()['items']==[] and r.json()['can_start']
    assert e.ws.db_path.read_bytes()==before
    e.monkeypatch.setattr('app.api.research_lab.WORKSPACE_ROOT',tmp_path/'absent')
    assert e.client.get(f'/projects/{project}/runs').status_code==404
    assert not (tmp_path/'absent').exists()


@pytest.mark.parametrize('status',['succeeded','failed','cancelled'])
def test_explicit_start_existing_service_once_and_no_terminal_retry(env,status):
    e=env;project,aid=approved(e);calls=[]
    def fixed(*a,**kw):
        calls.append(1);return dict(status=status,attempt_id='fixed-no-calculation',directory='private-path')
    e.monkeypatch.setattr('app.research_lab.execution.execute',fixed)
    r=start(e,project,aid);assert r.status_code==200,r.text
    assert r.json()['status']==status and 'private-path' not in r.text
    assert start(e,project,aid).json()==r.json() and calls==[1]
    view=e.client.get(f'/projects/{project}/runs').json()
    assert not view['can_start'] and view['items'][0]['status']==status


def test_get_during_dispatch_and_duplicate_post_do_not_dispatch_again(env):
    e=env;project,aid=approved(e);entered=threading.Event();release=threading.Event();calls=[]
    def fixed(*a,**kw):
        calls.append(1);entered.set();assert release.wait(8)
        return dict(status='succeeded',attempt_id='fixed')
    e.monkeypatch.setattr('app.research_lab.execution.execute',fixed)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(start,e,project,aid)
        try:
            assert entered.wait(5)
            before=e.ws.db_path.read_bytes();r=e.client.get(f'/projects/{project}/runs')
            assert r.status_code==200 and r.json()['items'][0]['status']=='dispatching'
            assert r.json()['items'][0]['activity']=='unverified' and not r.json()['can_start']
            assert before==e.ws.db_path.read_bytes()
            assert start(e,project,aid).status_code==409 and calls==[1]
        finally:release.set()
        assert future.result(timeout=5).status_code==200


def test_stale_approval_blocks_start_and_does_not_reapprove(env):
    e=env;project,aid=approved(e)
    e.monkeypatch.setattr('app.research_lab.flow_v2.execution_code_ref',lambda:'changed')
    e.monkeypatch.setattr('app.research_lab.dialogue.execution_code_ref',lambda:'changed')
    e.monkeypatch.setattr('app.research_lab.execution.execute',lambda *a,**kw:pytest.fail('no execution'))
    assert start(e,project,aid).status_code==409
    r=e.client.get(f'/projects/{project}/runs').json()
    assert not r['can_start'] and 'execution_changed' in r['reasons']
    with e.ws.connection(readonly=True) as c:
        assert c.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0]==1
        assert c.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0


def test_stale_historical_dispatch_is_shown_not_recovered(env):
    e=env;project,aid=approved(e)
    with e.ws.connection() as c:
        ph=json.loads(c.execute('SELECT document FROM flow_v2_approvals').fetchone()[0])['plan_hash']
        c.execute('INSERT INTO flow_v2_starts VALUES (?,?)',(aid,json.dumps(dict(approval_id=aid,plan_hash=ph,status='dispatching'))))
    e.f.answer(project,'New question',expected_epoch=0,targets=['signal'])
    before=e.ws.db_path.read_bytes();r=e.client.get(f'/projects/{project}/runs').json()
    assert r['items'][0]['status']=='dispatching' and r['items'][0]['activity']=='unverified'
    assert not r['can_start'] and e.ws.db_path.read_bytes()==before


def test_bad_owner_approval_authority_or_parameters_never_execute(env):
    e=env;project,aid=approved(e);other=create(e)
    assert start(e,other,aid).status_code==409
    assert start(e,project,'a'*32).status_code==409
    for field in ['timeout_seconds','snapshot','confirmed_by','simulate']:
        assert start(e,project,aid,**{field:'forbidden'}).status_code==422
    assert e.client.post(f'/projects/{project}/start',json=dict(approval_id=aid,confirm_start=False)).status_code==422
    e.monkeypatch.setattr('app.research_lab.flow.getpass.getuser',lambda:'other')
    assert e.client.get(f'/projects/{project}/runs').status_code==403
    assert start(e,project,aid).status_code==403


def test_dispatch_exception_is_persisted_and_unknown_error_not_leaked(env):
    e=env;project,aid=approved(e);calls=[]
    def fail(*a,**kw):calls.append(1);raise RuntimeError('private message')
    e.monkeypatch.setattr('app.research_lab.execution.execute',fail)
    r=start(e,project,aid)
    assert r.status_code==200 and r.json()['status']=='failed' and 'private message' not in r.text
    assert e.client.get(f'/projects/{project}/runs').json()['items'][0]['error_type']=='RuntimeError'
    start(e,project,aid);assert calls==[1]
