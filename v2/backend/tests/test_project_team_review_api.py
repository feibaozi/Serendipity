from fastapi import FastAPI
import asyncio
from contextlib import closing
import sqlite3
from types import SimpleNamespace
import httpx
import pytest

from app.api import research_lab as api
from test_research_lab_dialogue_u2 import env
from test_team_dispatch import sample_reply


class Fixed:
    def __init__(self, dependency, fail):
        self.dependency, self.fail = dependency, fail
        self.calls = []

    def lead(self, packet):
        assert "分组" in packet["question"] and set(packet["materials"]) == {"dataset"}
        assert packet["schema"] and "depends_on" in packet["instruction"]
        self.calls.append("lead")
        return dict(initial_answer="先按具体任务核查资料边界。", minimum_delivery=packet["question"],
                    assignments=[dict(task_ref=r, role=r, goal=job, completion_criteria="提交有来源的核查意见和未决项。", refs=["dataset"],
                                      depends_on=["data"] if r == "method" and self.dependency else [])
                                 for r, job in (("method", "delivery_grain"), ("data", "source_scope"))])

    def role(self, role, packet):
        self.calls.append(role)
        assert not packet["external_allowed"]
        if role == self.fail:
            raise TimeoutError()
        return sample_reply(role, ref="dataset")


def clients(e, provider):
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[api.require_local_operator] = lambda: None
    if provider:
        app.dependency_overrides[api.team_review_provider] = lambda: (lambda **release: provider)
    async def request(method, path, **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as c:
            return await c.request(method, path, **kwargs)
    return SimpleNamespace(get=lambda p:asyncio.run(request("GET",p)),
                           post=lambda p,**kw:asyncio.run(request("POST",p,**kw)))


@pytest.mark.parametrize("interrupted", [False, True])
def test_background_resume_consumes_only_unclaimed_steps(env, interrupted):
    from app.api import research_team_round as team
    from app.research_lab import team_consultation as consult, team_dispatch as dispatch

    class Provider(Fixed):
        def consult(self, role, ticket, packet):
            self.calls.append("child:"+role)
            if role == "data":
                return dict(status="unknown", finding="未登记来源边界。", refs=["dataset"])
            assert packet["answer"]["status"] == "unknown"
            return sample_reply(role, ref="dataset")

    p = Provider(False, None)
    root = env.ws.root
    project = env.f.create("合成课题：按分组展示资料边界", env.d["dataset_id"])
    question, materials, version, path = team.context(root, project)
    with pytest.raises(ValueError):
        team.begin(root, project, version, p, resume_existing=True)
    assert not p.calls and not path.exists()
    with closing(sqlite3.connect(path)) as db, db:
        lead = team.compile_jobs(question,p.lead(team.lead_request(question,materials,version)))
        dispatch.start(db,version,question=question,materials=materials,first_reply=lead)
        packet = dispatch.dispatch(db,version,"method",consultation=True)
        consult.submit_task(db,version,packet["binding"],dict(question="能确认边界吗？",decision_use="确定比较范围",refs=["dataset"]))
    if interrupted:
        def lost(*args):
            raise TimeoutError()
        with pytest.raises(TimeoutError):
            consult.advance(lambda:sqlite3.connect(path),version,packet["binding"],lost)
    first = team.begin(root,project,version,p,resume_existing=True)
    second = team.begin(root,project,version,p,resume_existing=True)
    assert first == second
    assert p.calls == (["lead","data"] if interrupted else ["lead","child:data","child:method","data"])
    assert {t["role"]:t["status"] for t in first["tasks"]} == {
        "data":"returned", "method":"dispatched" if interrupted else "returned"}
    if interrupted:
        blocked = next(t for t in first["tasks"] if t["role"]=="method")
        assert "待对账" in blocked["reason"]
        def bound_receipt(parent,ticket):
            with closing(sqlite3.connect(path)) as db, db:
                consult.reconcile(db, version, parent, ticket, dict(
                    status="unknown", finding="未登记来源边界。", refs=["dataset"]))
        p.reconcile_consult = bound_receipt
        final = team.begin(root,project,version,p,resume_existing=True)
        assert all(t["status"]=="returned" for t in final["tasks"])
        assert p.calls == ["lead","data","child:method"]


@pytest.mark.parametrize("ask",[False, True])
def test_method_selects_consultation_inside_team_entry(env,ask):
    class Consulting(Fixed):
        def role(self,role,packet):
            direct=super().role(role,packet)
            if role=="method":
                assert "ask_data" in packet["messages"][0]["content"]
                if ask:
                    return {"ask_data":dict(question="登记来源是否说明可得时点？",decision_use="决定可作当时观察还是仅作事后描述。",
                                            refs=["dataset"])}
            return direct

        def consult(self,role,ticket,packet):
            self.calls.append("consult:"+role)
            if role=="data":
                assert "available_time" in packet["materials"]["dataset"]
                return dict(status="unknown",finding="目录不能证明每行首次可知时刻。",refs=["dataset"])
            assert packet["answer"]["status"]=="unknown"
            return dict(sample_reply("method",ref="dataset"),reason="按数据回信只保留事后描述。")

        def summary(self,packet):
            from test_team_dispatch_summary import answer
            self.calls.append("summary")
            item=next(i for i in packet["evidence"]["items"] if i["role"]=="method")
            if ask:
                assert item["reply"]["reason"]=="按数据回信只保留事后描述。"
            return answer(packet["evidence"],"wait_material")

    fixed=Consulting(False,None)
    project=env.f.create("合成课题：哪些分组可按当时可见资料比较？",env.d["dataset_id"])
    path=f"/research-lab/projects/{project}/team-review"
    client=clients(env,fixed)
    body=dict(review_version=client.get(path).json()["review_version"],allow_role_projection=True)
    r=client.post(path,json=body)
    assert r.status_code==200,r.text
    assert all(t["status"]=="returned" for t in r.json()["tasks"])
    assert client.post(path,json=body).json()==client.get(path).json()==r.json()
    assert [s for s in fixed.calls if s.startswith("consult:")]==(["consult:data","consult:method"] if ask else [])
    assert fixed.calls.count("summary")==1 and r.json()["summary"]["next_step"]=="wait_material"


@pytest.mark.parametrize("depends,fail,expected", [
    (True, None, {"method":"returned", "data":"returned"}),
    (False, "method", {"method":"failed", "data":"returned"}),
    (True, "data", {"method":"blocked", "data":"failed"}),
])
def test_project_entry_persists_one_round(env, depends, fail, expected):
    topic = "合成课题：哪些分组有足够覆盖？"
    project = env.f.create(topic, env.d["dataset_id"])
    path = f"/research-lab/projects/{project}/team-review"
    fixed = Fixed(depends, fail)
    client = clients(env, fixed)
    read = client.get(path).json()
    version = {"review_version":read["review_version"], "allow_role_projection":True}
    assert client.post(path,json={"review_version":read["review_version"]}).status_code == 422
    assert read["can_start"] and not list(env.ws.root.glob("team-review-*.sqlite"))
    assert not clients(env, None).get(path).json()["can_start"]
    assert clients(env, None).post(path, json=version).status_code == 409
    assert client.post(path, json=dict(version,review_version="0"*64)).status_code == 409
    assert client.post(path, json=dict(version, assignments=[])).status_code == 422
    response = client.post(path, json=version)
    assert response.status_code == 200,response.text
    result = response.json()
    assert result["state"] == "awaiting_summary" and not result["can_start"]
    assert {t["role"]:t["status"] for t in result["tasks"]} == expected
    assert all(t["opinion"] if t["status"]=="returned" else t["reason"] for t in result["tasks"])
    assert result == client.post(path,json=version).json() == clients(env, None).get(path).json()
    other = env.f.create(topic, env.d["dataset_id"])
    assert not client.get(path.replace(project, other)).json()["tasks"]
    assert fixed.calls.count("lead")==1 and fixed.calls.count("data")==1
    assert fixed.calls.count("method")==int(expected["method"]!="blocked")
    if depends and not fail:
        assert fixed.calls==["lead","data","method"]
    assert not env.calls
    with env.ws.connection(readonly=True) as conn:
        for table in ("flow_v2_plans","flow_v2_approvals","flow_v2_starts","model_receipts"):
            assert conn.execute("SELECT COUNT(*) FROM "+table).fetchone()[0]==0


def test_resume_bound_data_receipt_unblocks_dependent_without_sending_data(env):
    from app.api import research_team_round as team
    from app.research_lab import team_dispatch as dispatch
    p=Fixed(True,None)
    root=env.ws.root
    project=env.f.create("合成课题：分组需要什么资料？", env.d["dataset_id"])
    q,m,v,path=team.context(root,project)
    with closing(sqlite3.connect(path)) as db,db:
        dispatch.start(db,v,question=q,materials=m,first_reply=team.compile_jobs(q,p.lead(team.lead_request(q,m,v))))
        sent=dispatch.dispatch(db,v,"data")
    inspected=[]
    def known(role,ticket,packet):
        assert role=="data" and ticket==team.seal(["precompute_team",project,v,role]) and packet==sent
        inspected.append(ticket)
        return sample_reply(role,ref="dataset")
    p.known_reply=known
    view=team.begin(root,project,v,p,resume_existing=True)
    assert all(i["status"]=="returned" for i in view["tasks"])
    assert team.begin(root,project,v,p,resume_existing=True)==view
    assert p.calls==["lead","method"] and len(inspected)==1


def test_only_admitted_fixed_question_receives_fixed_summary_guidance():
    from app.api import research_team_round as team
    packet=dict(question="新问题",items=[{"role":"data"},{"role":"method"}],materials={})
    generic=team.summary_request(packet)
    assert "逐股" not in generic["instruction"] and "description_spec" not in generic["instruction"]
    assert "wait_material" in generic["schema"]["properties"]["next_step"]["enum"]
    spec=dict(schema="team_description_spec_v1",question=packet["question"],
              source_ref="source",registration_ref="registered",admission_ref="admitted")
    admitted=team.summary_request(dict(packet,materials={"description_spec":team.canonical(dict(spec=spec,binding=team.seal(spec)))}))
    assert "逐股" in admitted["instruction"] and "wait_material" not in admitted["schema"]["properties"]["next_step"]["enum"]
