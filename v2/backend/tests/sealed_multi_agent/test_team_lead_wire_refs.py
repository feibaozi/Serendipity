import pytest
from test_research_lab_dialogue_u2 import env, ROUTE

from app.api.research_metadata_jobs import compile_jobs
from app.api.research_team_round import lead_request


def test_lead_can_only_address_current_packet_keys():
    for key in ("dataset", "evidence_note"):
        request = lead_request("q", {key: '{"dataset_id":"synthetic-monthly"}'}, "v")
        for role in ("DataJob", "MethodJob"):
            items = request["schema"]["$defs"][role]["properties"]["refs"]["items"]
            assert items["enum"] == sorted(["_question", key])
    assert "evidence_note" not in lead_request("q", {}, "v")["schema"]["$defs"]["DataJob"]["properties"]["refs"]["items"]["enum"]


def test_nested_identifier_does_not_become_a_reference():
    answer = {"delivery_ref":"_question","assignments":[
        {"refs":["synthetic-monthly"],"depends_on":[],"role":"data","checks":["source_scope","field_semantics","coverage_limits"]},
        {"refs":["synthetic-monthly"],"depends_on":[],"role":"method","checks":["delivery_grain","method_fit","window_definition","comparison_basis"]}]}
    with pytest.raises(ValueError, match="invalid metadata references"):
        compile_jobs("q",answer,allowed_refs={"dataset"})


def test_received_bad_reference_blocks_without_reconciliation_or_resend(env,monkeypatch):
    from app.api import research_team_worker as worker
    from test_project_team_review_api import Fixed,clients
    from test_research_role_transport import chain
    project=env.f.create("合成分组材料引用核查",env.d["dataset_id"])
    chain(env,project)
    class Invalid(Fixed):
        sends=0
        def lead(self,packet):
            self.sends+=1
            raw=super().lead(packet)
            raw["assignments"][0]["refs"]=["embedded-value"]
            return raw
    fixed=Invalid(False,None)
    fixed.chain=worker.chain_budget.project_status(env.ws.root,project)["chain"]["chain_id"]
    monkeypatch.setattr(worker,"team_provider",lambda *a,**kw:fixed)
    monkeypatch.setattr(worker,"configured_route",lambda:ROUTE)
    client=clients(env,fixed)
    path=f"/research-lab/projects/{project}/team-review"
    version=client.get(path).json()["review_version"]
    assert client.post(path+"/jobs",json=dict(review_version=version,allow_role_projection=True)).status_code==202
    worker.consume_one(env.ws.root)
    job=client.get(path+"/jobs").json()[0]
    assert job["state"]=="blocked" and "首答已收到" in job["reason"]
    worker.consume_one(env.ws.root)
    assert fixed.sends==1 and job==client.get(path+"/jobs").json()[0]
