from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from test_research_lab_description_plan import desc
from test_research_lab_candidate_registration import setup_candidate, submit
from test_research_lab_dialogue_u2 import ROUTE
from app.api import research_lab as api
from app.research_lab.planning import seal


@pytest.fixture
def env(desc,monkeypatch):
    flow,project,p,old,_,_=setup_candidate(desc)
    item=submit(flow,project,p,old,0)
    plan=flow.prepare_plan(project,item['proposal_id'],expected_epoch=1)
    approval=flow.confirm_plan(project,plan['plan_hash'],expected_epoch=1)
    new=old.model_copy(update={'dataset_id':old.dataset_id+'_next'})
    flow.register_dataset(new)
    monkeypatch.setattr(api,'WORKSPACE_ROOT',flow.ws.root)
    monkeypatch.setattr(api,'configured_route',lambda:ROUTE)
    app=FastAPI();app.include_router(api.router)
    app.dependency_overrides[api.require_local_operator]=lambda:None
    return flow,project,old,new,plan,approval,TestClient(app)


def test_source_preview_commit_and_immutable_history(env):
    flow,project,old,new,plan,approval,client=env
    path='/research-lab/projects/'+project
    before=flow.ws.db_path.read_bytes()
    preview=client.post(path+'/candidate-source-preview',json=dict(expected_epoch=1,dataset_id=new.dataset_id))
    assert preview.status_code==200,preview.text
    assert before==flow.ws.db_path.read_bytes()
    preview=preview.json()
    assert preview['old']['dataset_id']==old.dataset_id and preview['new']['dataset_id']==new.dataset_id
    body=dict(expected_epoch=1,dataset_id=new.dataset_id,source_hash=seal(new.model_dump()),
              preview_hash=preview['preview_hash'],confirm_invalidation=True)
    assert client.post(path+'/candidate-source',json=dict(body,confirm_invalidation=False)).status_code==422
    assert client.post(path+'/candidate-source',json=dict(body,preview_hash='0'*64)).status_code==409
    assert before==flow.ws.db_path.read_bytes()
    result=client.post(path+'/candidate-source',json=body)
    assert result.status_code==200,result.text
    assert not result.json()['approved'] and not result.json()['execution_started']
    assert client.post(path+'/candidate-source',json=body).status_code==409
    session=flow.read(project)
    assert session['dataset_id']==new.dataset_id and not session['answers']
    assert session['plan'] is None and session['proposal_id'] is None and session['epoch']==2
    with pytest.raises(ValueError):
        flow.execution_contract(project,approval['approval_id'])
    before=flow.ws.db_path.read_bytes()
    detail=client.get(path+'/candidate').json()
    assert before==flow.ws.db_path.read_bytes()
    event,=detail['source_changes']
    assert event['previous_session']['plan']['plan_hash']==plan['plan_hash']
    assert event['previous_session']['answers']
    assert event['previous_registration']['source_hash']==seal(old.model_dump())
    assert event['changed_by']==flow.owner
    assert event['preview']==preview
    with flow.ws.connection(readonly=True) as conn:
        assert conn.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
        assert conn.execute('SELECT count(*) FROM model_grants').fetchone()[0]==0


def test_preview_rejects_changed_target_metadata(env):
    flow,project,old,new,_,_,client=env
    path='/research-lab/projects/'+project
    preview=client.post(path+'/candidate-source-preview',json=dict(expected_epoch=1,dataset_id=new.dataset_id)).json()
    changed=new.model_copy(update={'volume_unit':'share'})
    flow.register_dataset(changed)
    before=flow.ws.db_path.read_bytes()
    response=client.post(path+'/candidate-source',json=dict(expected_epoch=1,dataset_id=new.dataset_id,
        source_hash=seal(new.model_dump()),preview_hash=preview['preview_hash'],confirm_invalidation=True))
    assert response.status_code==409
    assert before==flow.ws.db_path.read_bytes()
    assert flow.read(project)['dataset_id']==old.dataset_id
