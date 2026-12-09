"""M4 fixed understanding receipts, no model invocation or external permission."""
from copy import deepcopy
import asyncio
import json
import uuid
from pathlib import Path

import pandas as pd
import pytest
import httpx
from fastapi import FastAPI

from app.research_lab import execution,dialogue
from app.research_lab.admission import DESCRIPTION
from app.research_lab.flow_v2 import ResearchFlowV2
from app.research_lab.planning import ResearchWorkspace,canonical,seal
from app.research_lab.understanding_v2 import compile_proposal
from app.research_lab.understanding_v2_channel import PROTOCOL
from app.research_lab.data_registration import prepare_registration,register_snapshot
from test_research_lab_dialogue_u2 import ROUTE
from app.api import research_lab as api


def proposal(text):
    evidence=[dict(turn_id='t0',quote=text)]
    def slot(value):return dict(origin='user_explicit',value=value,evidence=deepcopy(evidence))
    return dict(schema_version='understanding_v2',original_text=text,
        narrative=dict(question='量比分布如何？',purpose='description',requested_mode='retrospective',
            evidence=dict(purpose=deepcopy(evidence),requested_mode=deepcopy(evidence))),
        population=slot(['X']),metric=slot(dict(kind='volume_metric',lookback_sessions=20,baseline_stat='mean',exclude_current=True)),
        method_candidate=DESCRIPTION,issues=[])


def fixed_receipt(flow,project,p):
    """Seed an explicit historical fixed receipt; never open a grant or call a model."""
    session=flow.read(project);packet=flow.packet(project);packet['context']['turns'][0]['text']=p['original_text']
    PROTOCOL.parse_response(json.dumps(p),packet)
    source=flow._source(session['dataset_id'])
    historical_source=seal(source.model_copy(update={'external_allowed':True}).model_dump())
    grant=uuid.uuid4().hex;key=uuid.uuid4().hex;pid=uuid.uuid4().hex
    doc=dict(grant_id=grant,request_key=key,understanding=p)
    with flow.ws.connection() as c:
        c.execute('INSERT INTO flow_grants VALUES (?,?,?,?,?)',(grant,project,session['epoch'],historical_source,canonical(packet)))
        c.execute('INSERT INTO model_receipts VALUES (?,?,?,?,?,?)',(grant,key,0,0,canonical(packet),
            canonical(dict(status='returned',understanding=p,mode='fixed_test_receipt',model='fixed-receipt-no-model',
                cost_micros=0,reserved_tokens=0,reserved_cost_micros=0,usage=dict(prompt_tokens=0,completion_tokens=0)))))
        c.execute('INSERT INTO flow_proposals VALUES (?,?,?,?,?)',(pid,project,session['epoch'],historical_source,canonical(doc)))
    session.update(proposal_id=pid,status='proposal_ready',plan=None);flow._save(session)
    assert not flow._source(session['dataset_id']).external_allowed
    return pid


@pytest.fixture
def desc(tmp_path,monkeypatch):
    ws=ResearchWorkspace(tmp_path/'workspace');flow=ResearchFlowV2(ws,ROUTE)
    days=pd.bdate_range('2025-01-01',periods=21).strftime('%Y-%m-%d').tolist()
    path=tmp_path/'input.parquet'
    pd.DataFrame([dict(stock_code='X',trade_date=d,volume=200. if i==20 else 100.,close=10.,adj_factor=1.)
        for i,d in enumerate(days)]).to_parquet(path,index=False)
    spec=dict(symbols=['X'],calendar=days,calendar_basis='Synthetic',semantics=dict(source_label='Synthetic',
        source_basis='Synthetic only',confirmed=True,research_allowed=True,volume_unit='lot',adjustment='close_times_factor',
        available_time='unknown',availability_basis=''))
    preview=prepare_registration(path,spec)
    register_snapshot(flow,path,spec,expected_preview_hash=preview['preview_hash'],confirm_registration=True)
    text='只描述X的量比分布：以此前20日均量为基准，不含当日，做历史回顾，不研究收益。'
    project=flow.create(text,preview['dataset_id']);p=proposal(text);pid=fixed_receipt(flow,project,p)
    monkeypatch.setattr(PROTOCOL,'send',lambda *a,**k:pytest.fail('no model'))
    return flow,project,pid,p,preview


def test_description_compiles_without_outcome_or_decision_time(desc):
    f,project,pid,p,preview=desc;context=f.packet(project)['context']
    result=compile_proposal(p,context,preview['facts'])
    assert result['status']=='ready_for_confirmation' and not result['questions']
    assert result['method_binding']==DESCRIPTION and not result['approved'] and not result['execution_started']
    assert not {'signal','outcome','decision_time'} & set(result['semantic_values'])
    assert not {'threshold','horizon','bootstrap','seed'} & set(result['execution_spec'])
    assert not preview['facts']['quality_ready']  # The 26-day association flag cannot block description.


def test_unresolved_purpose_does_not_force_returns_or_trading_time(desc):
    f,project,pid,p,preview=desc;p=deepcopy(p)
    p['narrative']['purpose']='unresolved';p['narrative']['evidence']['purpose']=[]
    r=compile_proposal(p,f.packet(project)['context'],preview['facts'])
    assert r['status']=='needs_clarification' and r['execution_spec'] is None
    assert {q['target'] for q in r['questions']}=={'narrative.purpose'}


def test_metric_followup_closes_only_its_current_question(desc):
    f,project,pid,p,preview=desc
    f.answer(project,'确认：此前20日均量，不含当日',expected_epoch=0,targets=['metric'])
    context=f.packet(project)['context']
    old=compile_proposal(p,context,preview['facts']);assert old['status']=='needs_clarification'
    p=deepcopy(p);p['metric']['evidence']=[dict(turn_id='t1',quote=context['turns'][1]['text'])]
    assert compile_proposal(p,context,preview['facts'])['status']=='ready_for_confirmation'


@pytest.mark.parametrize('change',['suggested','unsupported_metric','prediction','wrong_method','business_question','invented_evidence'])
def test_unresolved_or_unsupported_description_is_not_auto_rewritten(desc,change):
    f,project,pid,p,preview=desc;p=deepcopy(p)
    if change=='suggested':p['metric']['origin']='suggested'
    elif change=='unsupported_metric':p['metric']['value']['lookback_sessions']=10
    elif change=='prediction':p['narrative']['requested_mode']='historical_prediction'
    elif change=='wrong_method':p['method_candidate']='daily_volume_association_v1'
    elif change=='business_question':p['issues']=[dict(target='metric',question='基准是否包括当日？')]
    else:p['metric']['evidence'][0]['quote']='not user text'
    if change=='invented_evidence':
        with pytest.raises(ValueError):compile_proposal(p,f.packet(project)['context'],preview['facts'])
    else:
        r=compile_proposal(p,f.packet(project)['context'],preview['facts'])
        assert r['execution_spec'] is None and r['status']!='ready_for_confirmation'
        assert not any(q['target'] in ('outcome','decision_time') for q in r['questions'])


def test_preview_confirm_and_start_are_three_explicit_actions(desc,monkeypatch):
    f,project,pid,p,preview=desc;calls=[]
    monkeypatch.setattr(execution,'execute',lambda *a,**kw:calls.append(kw) or dict(status='cancelled'))
    plan=f.prepare_plan(project,pid,expected_epoch=0)
    assert plan['method_admission']['ready'] and plan['method_admission']['source_ref']==plan['source_hash']
    assert plan['method_admission']['registration_ref']
    assert plan['execution_budget']['model_calls_allowed']==0 and not plan['execution_budget']['external_payloads_allowed']
    assert not calls
    with pytest.raises(ValueError):f.start(project,'0'*32)
    approval=f.confirm_plan(project,plan['plan_hash'],expected_epoch=0)
    assert not calls and not approval['execution_started']
    assert dialogue.read_plan(f.ws.root,project)['approval']['is_current']
    result=f.start(project,approval['approval_id']);assert result['status']=='cancelled'
    assert calls[0]['plan_binding']['admission_hash']==plan['method_admission']['admission_hash']
    assert f.start(project,approval['approval_id'])==result and len(calls)==1
    assert not f._source(preview['dataset_id']).external_allowed


@pytest.mark.parametrize('change',['dialogue','budget','code','registration','snapshot','capability','source'])
def test_changes_invalidate_approval_without_reapproval_or_execution(desc,monkeypatch,change):
    f,project,pid,p,preview=desc;plan=f.prepare_plan(project,pid,expected_epoch=0)
    a=f.confirm_plan(project,plan['plan_hash'],expected_epoch=0)
    monkeypatch.setattr(execution,'execute',lambda *a,**k:pytest.fail('no dispatch'))
    if change=='dialogue':f.answer(project,'指标改为10日基准',expected_epoch=0,targets=['metric'])
    elif change=='budget':
        monkeypatch.setattr('app.research_lab.flow_v2.execution_budget',lambda:dict(plan['execution_budget'],seconds=119))
        monkeypatch.setattr(dialogue,'execution_budget',lambda:dict(plan['execution_budget'],seconds=119))
    elif change=='code':
        monkeypatch.setattr('app.research_lab.flow_v2.execution_code_ref',lambda:'changed')
        monkeypatch.setattr(dialogue,'execution_code_ref',lambda:'changed')
    elif change=='registration':
        path=f.ws.root/'registrations'/(preview['dataset_id']+'.json')
        doc=json.loads(path.read_bytes());doc['confirmed_by']='changed';path.write_text(canonical(doc),encoding='utf-8')
    elif change=='snapshot':(f.ws.root/preview['source']['snapshot']).write_bytes(b'changed')
    elif change=='capability':
        facts=deepcopy(preview['facts']);facts['version']='changed';f.register_data_facts(facts)
    else:
        s=f._source(preview['dataset_id']);s.volume_unit='share';f.register_dataset(s)
    before=f.ws.db_path.read_bytes()
    view=dialogue.read_plan(f.ws.root,project)
    assert not view['current'] and not (view['approval'] and view['approval']['is_current'])
    assert f.ws.db_path.read_bytes()==before
    with pytest.raises((ValueError,KeyError)):f.start(project,a['approval_id'])
    with f.ws.connection(readonly=True) as c:
        assert c.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0]==1
        assert c.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0


def test_description_real_synthetic_handoff(desc,monkeypatch):
    f,project,pid,p,preview=desc;plan=f.prepare_plan(project,pid,expected_epoch=0)
    approval=f.confirm_plan(project,plan['plan_hash'],expected_epoch=0)
    result=f.start(project,approval['approval_id']);assert result['status']=='succeeded',result
    from app.research_lab.run_results import read_result
    detail=read_result(f.ws.root,project,approval['approval_id'])
    assert detail['result']['observation_count']==1
    assert detail['bundle']['conclusion_type']=='descriptive_result'
    resolved=json.loads((f.ws.root/'runs'/result['run_receipt']['attempt_id']/'resolved.json').read_bytes())
    assert resolved['plan_binding']['plan_hash']==plan['plan_hash']
    assert resolved['plan_binding']['budget_hash']==seal(plan['execution_budget'])
    assert not f._source(preview['dataset_id']).external_allowed
    monkeypatch.setattr(execution,'execute',lambda *a,**k:pytest.fail('GET must not compute'))
    monkeypatch.setattr(pd,'read_parquet',lambda *a,**k:pytest.fail('GET must not read observation rows'))
    monkeypatch.setattr(api,'WORKSPACE_ROOT',f.ws.root)
    app=FastAPI();app.include_router(api.router,prefix='/api/v2')
    directory=f.ws.root/'runs'/result['run_receipt']['attempt_id']
    before={str(p):execution.digest(p) for p in f.ws.root.rglob('*') if p.is_file()}
    async def read():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app,client=('127.0.0.1',1)),base_url='http://127.0.0.1') as client:
            base=f'/api/v2/research-lab/projects/{project}/runs/{approval["approval_id"]}'
            response=await client.get(base+'/result');assert response.status_code==200,response.text
            assert response.json()['provenance']['plan_hash']==plan['plan_hash']
            for name in ['report.html','result.json','bundle.json']:
                r=await client.get(base+'/artifacts/'+name)
                assert r.status_code==200 and r.content==(directory/'published'/name).read_bytes()
            assert (await client.get(base+'/artifacts/observations.parquet')).status_code==400
    asyncio.run(read())
    assert before=={str(p):execution.digest(p) for p in f.ws.root.rglob('*') if p.is_file()}


def test_http_three_actions_require_explicit_confirmation(desc,monkeypatch):
    f,project,pid,p,preview=desc;calls=[]
    monkeypatch.setattr(api,'WORKSPACE_ROOT',f.ws.root)
    monkeypatch.setattr(api,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(execution,'execute',lambda *a,**kw:calls.append(kw) or dict(status='cancelled'))
    app=FastAPI();app.include_router(api.router,prefix='/api/v2')
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app,client=('127.0.0.1',1)),base_url='http://127.0.0.1') as client:
            base=f'/api/v2/research-lab/projects/{project}'
            r=await client.post(base+'/plan-preview',json=dict(expected_epoch=0,proposal_id=pid))
            assert r.status_code==200,r.text
            plan=r.json();assert not calls
            bad=await client.post(base+'/plan-confirmations',json=dict(expected_epoch=0,plan_hash='0'*64,confirm=True))
            assert bad.status_code==409 and not calls
            approved=await client.post(base+'/plan-confirmations',json=dict(expected_epoch=0,plan_hash=plan['plan_hash'],confirm=True))
            assert approved.status_code==200 and not calls
            aid=approved.json()['approval_id']
            before=f.ws.db_path.read_bytes();view=await client.get(base+'/plan')
            assert view.json()['approval']['is_current'] and f.ws.db_path.read_bytes()==before
            blocked=await client.post(base+'/start',json=dict(approval_id=aid,confirm_start=False))
            assert blocked.status_code==422 and not calls
            r=await client.post(base+'/start',json=dict(approval_id=aid,confirm_start=True))
            assert r.status_code==200 and r.json()['status']=='cancelled' and len(calls)==1
    asyncio.run(run())
    assert not f._source(preview['dataset_id']).external_allowed


def test_attempt_reader_and_publisher_do_not_hold_file_handles_concurrently(tmp_path,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    path=tmp_path/'attempt.json';old=dict(status='running',attempt_id='a'*32)
    new=dict(status='cancelled',attempt_id='a'*32)
    execution.write_json(path,old);entered=Event();release=Event();writing=Event()
    original=Path.read_text
    def paused_read(p,*args,**kwargs):
        if p!=path:return original(p,*args,**kwargs)
        with p.open('r',encoding='utf-8') as handle:
            entered.set();assert release.wait(5)
            return handle.read()
    monkeypatch.setattr(Path,'read_text',paused_read)
    def write():writing.set();execution.write_json(path,new)
    with ThreadPoolExecutor(max_workers=2) as pool:
        reader=pool.submit(execution.read_attempt,tmp_path);assert entered.wait(5)
        writer=pool.submit(write);assert writing.wait(5)
        try:
            from concurrent.futures import TimeoutError
            with pytest.raises(TimeoutError):writer.result(.15)
        finally:release.set()
        assert reader.result(5)==old;writer.result(5)
    assert json.loads(path.read_bytes())==new
