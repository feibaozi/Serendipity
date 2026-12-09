from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from test_research_lab_proposal_context import case
from app.api import research_lab as api


def test_context_endpoints_are_scoped_idempotent_and_readonly(case,monkeypatch):
    ws,h=case
    monkeypatch.setattr(api,'WORKSPACE_ROOT',ws.root)
    monkeypatch.setattr(api.dialogue,'open_flow',lambda *args:SimpleNamespace(ws=ws))
    monkeypatch.setattr(api,'configured_route',lambda:{})
    app=FastAPI();app.include_router(api.router)
    app.dependency_overrides[api.require_local_operator]=lambda:None
    base='/research-lab/projects/p/runs/ap/followup/context'
    with TestClient(app) as client:
        before=ws.db_path.read_bytes()
        assert client.get(base).json()['review'] is None
        first=client.post(base+'/preview',json={'question':'Review coverage'}).json()
        assert ws.db_path.read_bytes()==before
        def body(preview):
            return dict(question=preview['document']['question'],context_hash=preview['document']['context_hash'],
                        previous_context_hash=preview['previous_context_hash'],confirm_context=True)
        stale=client.post(base+'/preview',json={'question':'Different question'}).json()
        assert client.post(base+'/confirm',json=dict(body(first),confirm_context=False)).status_code==422
        assert client.post(base+'/confirm',json=dict(body(first),question='changed')).status_code==409
        done=client.post(base+'/confirm',json=body(first))
        assert done.status_code==200,done.text
        assert client.post(base+'/confirm',json=body(first)).json()==done.json()
        assert client.post(base+'/confirm',json=body(stale)).status_code==409
        before=ws.db_path.read_bytes()
        assert client.get(base).json()['valid']
        assert ws.db_path.read_bytes()==before
        refreshed=client.post(base+'/preview',json={'question':'Next question'}).json()
        h['handoff_hash']='new-source'
        assert client.post(base+'/confirm',json=body(refreshed)).status_code==409
        before=ws.db_path.read_bytes()
        state=client.get(base).json()
        assert not state['valid'] and state['review']['question']=='Review coverage'
        assert ws.db_path.read_bytes()==before
        with ws.connection(readonly=True) as conn:
            assert conn.execute('SELECT count(*) FROM proposal_context_reviews').fetchone()[0]==1
