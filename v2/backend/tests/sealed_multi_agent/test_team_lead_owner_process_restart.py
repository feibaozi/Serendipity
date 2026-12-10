"""A new interpreter resumes the first paid owner step after a real process kill.

The supplier is fixed engineering evidence. No real model or research compute runs.
"""
import asyncio
from collections import Counter
from contextlib import closing
from copy import deepcopy
import getpass
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Event, Lock
from time import monotonic, sleep

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import project_closure, specialist_rounds, team_dispatch as dispatch, team_owner_work as owner
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


PROGRESS = dict(summary='先记录本题未决口径，再请同事检查已有材料的解释边界。',evidence_refs=['dataset'],
    unresolved='题意及目录不能直接证明实际同窗覆盖，需要独立核其解释边界。',next_action='continue',
    approach='先询问观察职责，依据答复再点名主任务。',decision_use='决定具体主任务目标和完成判据。',wait_for=None)
ASK = dict(role='observer',question='题意与已审目录能否证明实际同窗覆盖？应保留哪些解释限制？',
    decision_use='据此写本轮主任务的目标与完成判据。',refs=['dataset'],continuation=None)
PEER = dict(status='supported',finding='题意及目录仅提供设计线索，不能证明实际覆盖；主任务应保留该缺项。',refs=['dataset'])


def _append(path, value):
    with Path(path).open('a',encoding='utf8') as stream:
        stream.write(json.dumps(value,ensure_ascii=False)+'\n')
        stream.flush()
        os.fsync(stream.fileno())


def _read(path):
    return [json.loads(line) for line in Path(path).read_text(encoding='utf8').splitlines()] if Path(path).exists() else []


class RestartWire:
    """Select replies from the actual persisted input, never an in-process turn count."""
    def __init__(self, root):
        self.root=Path(root)
        self.lock=Lock()

    def __call__(self,route,messages,output,*,before_send,build_messages):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        if slot=='owner_work':
            assert body['stage_origin']['stage']=='lead' and body['minimum_delivery'] is None
            assert body['terminal_context'] is None and body['repair_context'] is None
            if not body['prior_progress']:
                assert body['parent_step_binding'] is None and body['prior_requests']==[] and body['peer_messages']==[]
                raw=dict(task_progress=deepcopy(PROGRESS))
            elif not body['prior_requests']:
                assert body['prior_progress']==[PROGRESS] and body['peer_messages']==[]
                raw=dict(ask_role=deepcopy(ASK))
            else:
                assert body['prior_progress']==[PROGRESS]
                prior,=body['prior_requests']
                message,=body['peer_messages']
                assert prior['ask_role']==ASK and message['owner_step_binding']==prior['step_binding']
                assert message['message']['reply']==PEER
                assert json.loads(body['materials']['peer:'+message['request_id']])==PEER
                raw=dict(business_decision=dict(initial_answer='先核已审目录与解释边界，实际覆盖尚未验证。',
                    minimum_delivery='身份口径、材料依据及计算前未决项。',assignments=[dict(task_ref='identity',role='data',
                    goal='结合目录与真实复查意见核身份口径及证据限制。',completion_criteria='指出有据部分与尚缺的实际观测。',
                    refs=sorted(body['materials']),depends_on=[])]))
        elif slot=='observer':
            task=json.loads(json.loads(body['minimum_delivery'])['assignment'])
            assert task['kind']=='assistance' and task['parent_task_id'] is None
            assert task['parent_origin']['kind']=='owner_stage' and task['parent_origin']['stage_origin']['stage']=='lead'
            raw=deepcopy(PEER)
        elif slot=='data':
            task=json.loads(json.loads(body['minimum_delivery'])['assignment'])
            assert task['kind']=='primary' and PEER['finding'] in json.dumps(body,ensure_ascii=False)
            raw=sample_reply('data','dataset')
        elif slot=='summary':
            evidence=body['evidence']
            assert len(evidence['items'])==len(evidence['peer_assistance'])==1
            assert evidence['lead_owner_receipt']['application']['binding']==evidence['primary_publication']['binding']
            assert evidence['lead_owner_receipt']['producer']['slot']=='owner_work'
            assert set(evidence['lead_input_scope'])=={'materials','source_versions','input_origins'}
            raw=answer(evidence,'wait_material')
        else:
            raise AssertionError('Unexpected legacy or research-execution slot: '+slot)
        with self.lock:
            _append(self.root/'restart-wire.jsonl',dict(slot=slot,binding=body.get('binding'),raw_hash=seal(raw)))
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))


def child_main(root,project,phase,marker):
    """Normal app worker, with one test-only barrier after the actual paid return."""
    root,marker=Path(root),Path(marker)
    getpass.getuser=lambda:'fixture-owner'
    api.WORKSPACE_ROOT=root
    api.configured_route=lambda:ROUTE
    worker.configured_route=lambda:ROUTE
    transport.model_channel.configured_route=lambda:ROUTE
    transport.model_channel.send_once=RestartWire(root)
    from app.db import connection
    connection.get_v2_db_path=lambda:root/'isolated-child-v2.sqlite'
    original=transport._Provider.owner_work
    known=transport._Provider.known_owner_work

    def read_original(provider,packet,ticket):
        raw=known(provider,packet,ticket)
        if raw is not None:
            _append(root/'restart-known.jsonl',dict(phase=phase,pid=os.getpid(),ticket=ticket,
                binding=packet['binding'],owner_work_id=packet['owner_work_id'],raw_hash=seal(raw)))
        return raw

    def stop_before_intake(provider,packet,ticket):
        raw=original(provider,packet,ticket)
        if phase=='first' and packet['stage_origin']['stage']=='lead' and packet['parent_step_binding'] is None:
            assert raw==dict(task_progress=PROGRESS)
            payload=dict(pid=os.getpid(),project=project,version=packet['version'],chain_id=provider.chain,
                owner_work_id=packet['owner_work_id'],step_binding=packet['binding'],ticket=ticket,raw_hash=seal(raw))
            temporary=marker.with_suffix('.tmp')
            with temporary.open('w',encoding='utf8') as stream:
                json.dump(payload,stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary,marker)
            Event().wait()  # Parent first observes a live process, then kills this exact Popen handle.
        return raw

    transport._Provider.known_owner_work=read_original
    transport._Provider.owner_work=stop_before_intake
    app=create_app()

    async def run():
        async with app.router.lifespan_context(app):
            deadline,observed=monotonic()+60,None
            while monotonic()<deadline:
                job,=worker.jobs(root,project)
                _,_,version,path=worker.review.context(root,project)
                with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
                    db.execute('BEGIN')
                    rows=dispatch._history(db,version)
                    owners=owner.records(db,version)
                progress=(job.state,job.stage,rows[-1]['binding'] if rows else None,tuple(item['head'] for item in owners))
                if progress!=observed:
                    observed,deadline=progress,monotonic()+60
                if job.state in ('completed','blocked','needs_reconciliation','waiting'):
                    assert phase=='second' and job.state=='completed',(job.state,job.reason)
                    assert job.decision['action']=='wait_material'
                    return
                await asyncio.sleep(.1)
            raise AssertionError('Application did not reach the actual persisted crash boundary or completion')

    asyncio.run(run())


def _snapshot(root,project):
    _,_,version,path=worker.review.context(root,project)
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        state=dispatch.status(db,version)
        notebook=dispatch.ws.view(db,state['notebook'])
        seed=specialist_rounds.history(db,dispatch.ws._subject(state['notebook']))[0]
        record,=owner.records(db,version)
        rows=dispatch._history(db,version)
    return state,notebook,seed,record,rows


def _receipts(env):
    with env.ws.connection(readonly=True) as db:
        return [dict(ticket=ticket,result=json.loads(result),wire=json.loads(wire),grant=json.loads(grant))
            for ticket,result,wire,grant in db.execute('SELECT r.request_key,r.result,r.input_document,g.document '
                'FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]


def test_first_paid_owner_reply_survives_real_process_kill_and_fresh_lifespan(env,monkeypatch):
    monkeypatch.setattr(getpass,'getuser',lambda:'fixture-owner')
    root=env.ws.root
    project=env.f.create('银行与科技同窗比较：先核目录解释和任务分解，保留计算前的证据缺项。',env.d['dataset_id'])
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by='fixture-owner',
        ttl_seconds=600,mode='live',team_authorization='7'*64)
    chain_id=worker.chain_budget.project_status(root,project)['chain']['chain_id']
    app=create_app()
    app.dependency_overrides[api.require_local_operator]=lambda:None
    base=f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method,suffix='',**kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            return await client.request(method,base+suffix,**kwargs)

    # ASGITransport does not start lifespan: this only enqueues through the real POST.
    version=asyncio.run(request('GET')).json()['review_version']
    submit=dict(review_version=version,allow_role_projection=True)
    response=asyncio.run(request('POST','/jobs',json=submit))
    assert response.status_code==202,response.text
    job_id=response.json()['job_id']
    marker=root/'first-owner-returned.json'
    backend=Path(__file__).resolve().parents[1]
    code=('import sys;sys.path[:0]=[".","tests"];from test_team_lead_owner_process_restart import child_main;'
          'child_main(*sys.argv[1:])')
    child_env=os.environ.copy()
    child_env.pop('RESEARCH_TEAM_LOCAL_OLLAMA',None)

    def launch(phase,output):
        return subprocess.Popen([sys.executable,'-B','-c',code,str(root),project,phase,str(marker)],
            cwd=backend,env=child_env,stdin=subprocess.DEVNULL,stdout=output,stderr=subprocess.STDOUT)

    with (root/'first-process.log').open('wb') as output:
        first=launch('first',output)
        try:
            deadline=monotonic()+60
            while not marker.exists() and monotonic()<deadline:
                assert first.poll() is None,'First app exited before its actual paid-return boundary'
                sleep(.05)
            assert marker.exists(),'No returned-before-intake marker; cleanup kill is not restart evidence'
            crash=json.loads(marker.read_text(encoding='utf8'))
            assert first.poll() is None and crash['pid']==first.pid
            assert crash['project']==project and crash['version']==version and crash['chain_id']==chain_id
            state,notebook,original_seed,record,_=_snapshot(root,project)
            receipt,=_receipts(env)
            assert receipt['ticket']==crash['ticket'] and receipt['result']['status']=='returned'
            assert receipt['grant']['purpose']=='precompute_team:owner_work'
            assert seal(receipt['result']['understanding'])==crash['raw_hash']
            assert record['owner_work_id']==crash['owner_work_id'] and record['state']=='claimed'
            step,=record['steps']
            assert step['packet']['binding']==crash['step_binding'] and step['ticket']==crash['ticket']
            assert step['result_binding'] is None and step['receipt'] is None
            assert state['phase']=='preparing' and state['first_reply'] is None and state['primary_publication'] is None
            assert state['tasks']=={} and set(notebook['items'])=={'scope'} and notebook['work']=={}
            row,=worker._rows(root,'job_id=?',(job_id,))
            assert row['state']=='running' and worker._marker(root,row).exists()
            assert len(_read(root/'restart-wire.jsonl'))==1
            first.kill()
            first.wait(timeout=15)
            assert first.poll() is not None and first.returncode!=0
        finally:
            if first.poll() is None:
                first.kill()
                first.wait(timeout=15)

    # New process, unchanged job/marker/authorization/claim; no POST or manual wake.
    with (root/'second-process.log').open('wb') as output:
        second=launch('second',output)
        try:
            second.wait(timeout=120)
            assert second.returncode==0,(root/'second-process.log').read_text(encoding='utf8',errors='replace')
        finally:
            if second.poll() is None:
                second.kill()
                second.wait(timeout=15)

    assert first.pid!=second.pid
    job,=worker.jobs(root,project)
    assert job.job_id==job_id and job.state=='completed' and job.decision['action']=='wait_material'
    assert worker.chain_budget.project_status(root,project)['chain']['chain_id']==chain_id
    state,notebook,seed,record,rows=_snapshot(root,project)
    assert seed==original_seed and state['phase']=='primary_assigned' and record['state']=='completed'
    assert len(record['steps'])==3 and record['steps'][0]['packet']==step['packet']
    assert record['steps'][0]['receipt']['value']==PROGRESS
    publications=[row for row in rows if row['event']['op']=='primary_publication']
    assert len(publications)==1 and publications[0]==state['primary_publication']
    assert record['steps'][-1]['receipt']['application']['binding']==publications[0]['binding']
    assert sum(task['kind']=='primary' and task['state']=='returned' for task in state['tasks'].values())==1
    assert sum(task['kind']=='assistance' and task['state']=='returned' for task in state['tasks'].values())==1
    receipts=_receipts(env)
    assert len(receipts)==len({item['ticket'] for item in receipts})==6
    assert all(item['result']['status']=='returned' for item in receipts)
    assert next(item for item in receipts if item['ticket']==crash['ticket'])==receipt
    assert Counter(item['slot'] for item in _read(root/'restart-wire.jsonl'))==Counter(owner_work=3,observer=1,data=1,summary=1)
    assert sum(item['binding']==crash['step_binding'] for item in _read(root/'restart-wire.jsonl'))==1
    assert any(item['phase']=='second' and item['pid']==second.pid and item['ticket']==crash['ticket']
        and item['binding']==crash['step_binding'] and item['raw_hash']==crash['raw_hash'] for item in _read(root/'restart-known.jsonl'))
    row,=worker._rows(root,'job_id=?',(job_id,))
    assert not worker._marker(root,row).exists()
    before=deepcopy(_receipts(env))
    assert asyncio.run(request('GET')).json()['phase']=='primary_assigned'
    assert asyncio.run(request('POST','/jobs',json=submit)).json()['job_id']==job_id
    assert _receipts(env)==before
    assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
    assert not project_closure.status(root,project)['closed']
    print('LEAD_OWNER_REAL_RESTART '+json.dumps(dict(project=project,version=version,job_id=job_id,
        old_pid=first.pid,new_pid=second.pid,original_ticket=crash['ticket'],owner_work_id=record['owner_work_id'],
        publication=publications[0]['binding'],unique_returned=6,real_model_calls=0,formal_compute=0)))
