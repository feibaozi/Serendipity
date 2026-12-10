import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from test_research_lab_description_plan import desc
from test_research_lab_dialogue_u2 import ROUTE
from app.api import research_lab as api
from app.research_lab.followup import candidates
from app.research_lab.followup.candidate_registration import register
from app.research_lab.followup.candidate_portal import submit_form
from app.research_lab.planning import seal
from app.research_lab.dialogue import read_dialogue


@pytest.fixture(autouse=True)
def existing_portal_tests_scope(monkeypatch):
    from app.research_lab.followup import candidate_scope
    monkeypatch.setattr(candidate_scope,'validate',lambda *a:dict(scope_record_hash='f'*64))
    monkeypatch.setattr(candidate_scope,'status',lambda *a:dict(valid=True,binding=dict(scope_record_hash='f'*64),reason=None))


def test_candidate_portal_fixed_receipt_end_to_end(desc,monkeypatch):
    flow,parent,_,p,_=desc
    source=flow._source(flow.read(parent)['dataset_id'])
    h=dict(handoff_hash='a'*64,provenance=dict(attempt_id='attempt',
        source_hash='source',snapshot_sha256='snapshot'),
        evidence=dict(existing_view='stock_volume_distribution'))
    r=dict(status='validated',origin='live_channel',request=dict(project_id=parent,
        approval_id='b'*32,attempt_id='attempt',handoff_hash='a'*64,request_hash='c'*64),
        raw_response=json.dumps(dict(proposals=[dict(kind='new_experiment',
            target_question=p['original_text'],reason='Isolated fixed fixture, never real model.',
            decision_use='Require fresh approval.',method_id=p['method_candidate'])],
            decision_reason='Isolated fixture.')))
    monkeypatch.setattr(candidates,'read_handoff',lambda *a:h)
    from app.research_lab.followup import action_history
    monkeypatch.setattr(action_history,'read_handoff',lambda *a:h)
    monkeypatch.setattr(candidates,'read_receipts',lambda *a:[r])
    monkeypatch.setattr(api,'WORKSPACE_ROOT',flow.ws.root)
    monkeypatch.setattr(api,'configured_route',lambda:ROUTE)
    app=FastAPI();app.include_router(api.router)
    app.dependency_overrides[api.require_local_operator]=lambda:None
    client=TestClient(app)
    base='/research-lab'
    parent_path=f'{base}/projects/{parent}/runs/{"b"*32}'
    before=flow.ws.db_path.read_bytes()
    assert client.get(base+f'/projects/{parent}/candidate').json()==dict(candidate=None)
    sources=client.get(base+'/candidate-sources').json()['items']
    assert before==flow.ws.db_path.read_bytes()
    selected=next(s for s in sources if s['dataset_id']==source.dataset_id)
    body=dict(request_hash='c'*64,handoff_hash='a'*64,action_index=0,accept_intent=True)
    assert client.post(parent_path+'/candidate-preview',json=dict(body,accept_intent=False)).status_code==422
    response=client.post(parent_path+'/candidate-preview',json=body)
    assert response.status_code==200,response.text
    preview=response.json()['candidate']
    registration=dict(body,candidate_hash=preview['candidate_hash'],
                      dataset_id=source.dataset_id,source_hash=selected['source_hash'])
    assert client.post(parent_path+'/candidate-registration',json=dict(registration,candidate_hash='d'*64)).status_code==409
    response=client.post(parent_path+'/candidate-registration',json=registration)
    assert response.status_code==200,response.text
    project=response.json()['project_id']
    assert project!=parent
    assert client.post(parent_path+'/candidate-registration',json=registration).json()==response.json()
    path=base+'/projects/'+project
    assert client.get(path+'/candidate').json()['candidate']['approval_id'] is None
    parameters=dict(expected_epoch=0,source_hash=selected['source_hash'],scope_record_hash='f'*64,symbols=['X'],
        lookback_sessions=20,threshold=None,horizon_sessions=None,confirm_parameters=True)
    response=client.post(path+'/candidate-parameters',json=parameters)
    assert response.status_code==200,response.text
    assert response.json()['compiler_status']=='ready_for_confirmation'
    assert client.post(path+'/candidate-parameters',json=parameters).status_code==409
    plan=client.post(path+'/plan-preview',json=dict(expected_epoch=1,proposal_id=response.json()['proposal_id']))
    assert plan.status_code==200,plan.text
    assert not plan.json()['approved']
    # Parameters save must not manufacture any execution approval.
    with flow.ws.connection(readonly=True) as conn:
        assert conn.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0]==0
        assert conn.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
        assert conn.execute('SELECT count(*) FROM model_grants').fetchone()[0]==0
    r['request']['handoff_hash']='e'*64
    assert client.post(parent_path+'/candidate-preview',json=body).status_code==409


def test_association_form_keeps_method_admission_and_human_origin(desc):
    flow,parent,_,p,_=desc
    source=flow._source(flow.read(parent)['dataset_id'])
    h=dict(handoff_hash='h',provenance=dict(attempt_id='a',source_hash='s',snapshot_sha256='s'),
           evidence=dict(existing_view='stock_volume_distribution'))
    r=dict(status='validated',origin='fixed_fixture',request=dict(project_id=parent,
        approval_id='old',attempt_id='a',handoff_hash='h',request_hash='r'),
        raw_response=json.dumps(dict(proposals=[dict(kind='new_experiment',target_question='Fixed association question.',
            reason='Fixed only.',decision_use='No execution.',method_id='daily_volume_association_v1')],
            decision_reason='Fixed only.')))
    candidate=candidates._compile(h,r,0,reviewed_by=flow.owner)['candidate']
    project=register(flow,candidate,expected_hash=candidate['candidate_hash'],dataset_id=source.dataset_id,
                     expected_source_hash=seal(source.model_dump()))['project_id']
    result=submit_form(flow,project,dict(expected_epoch=0,source_hash=seal(source.model_dump()),scope_record_hash='f'*64,
        symbols=['X'],lookback_sessions=20,threshold=2.0,horizon_sessions=5,confirm_parameters=True))
    assert result['compiler_status']!='ready_for_confirmation'  # only 21 sessions in this fixture
    session=read_dialogue(flow.ws.root,project)
    assert session['proposal']['origin']=='human_candidate_parameters_v1'
    understanding=session['proposal']['understanding']
    assert understanding['signal']['value']['threshold']==2.0
    assert understanding['outcome']['value']['horizon_sessions']==5
    assert understanding['narrative']['purpose']=='association'
