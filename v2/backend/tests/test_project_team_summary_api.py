import json

import pytest

from test_project_team_review_api import Fixed, clients
from test_research_lab_dialogue_u2 import env


class FixedSummary(Fixed):
    def summary(self, packet):
        self.calls.append("summary")
        evidence = packet["evidence"]
        assert evidence["question"] and evidence["first_reply"]["minimum_delivery"]
        items = []
        for item in evidence["items"]:
            if item["state"] == "returned":
                assert item["work_id"] and item["reply"]
                items.append(dict(task_id=item["task_id"], work_id=item["work_id"], role=item["role"], outcome="adopt", reason="目录仅能证明字段范围。",
                                  basis="No observation rows."))
            else:
                assert not item["reply"]
                items.append(dict(task_id=item["task_id"], work_id=item["work_id"], role=item["role"], outcome="unresolved", reason="没有成功回执。",
                                  basis=item["error"] or "上游受阻"))
        return dict(items=items,next_step="wait_material",reason="保留目录核查；等待缺少的观察材料。")


def start(e, fixed):
    project = e.f.create("合成课题：哪些分组有足够覆盖？", e.d["dataset_id"])
    cli = clients(e, fixed)
    path = f"/research-lab/projects/{project}/team-review"
    r = cli.get(path).json()
    t = cli.post(path,json=dict(review_version=r["review_version"],allow_role_projection=True))
    assert t.status_code == 200,t.text
    t=t.json()
    assert t["can_summarize"] and t["summary_version"] and not t["summary"]
    return cli,path,dict(allow_role_projection=True, **{k:t[k] for k in ("review_version", "summary_version")})


def test_summary_reuses_role_receipts_and_never_executes(env):
    fixed = FixedSummary(False,"method")
    c,path,binding = start(env,fixed)
    assert c.post(path+"/summary",json=dict(binding,confirm=True)).status_code==422
    assert c.post(path+"/summary",json=dict(binding,summary_version="f"*64)).status_code==409
    r=c.post(path+"/summary",json=binding)
    assert r.status_code==200,r.text
    v=r.json()
    assert v["state"]=="summarized" and not v["can_summarize"] and not v["can_start"]
    assert {i["role"]:i["outcome"] for i in v["summary"]["items"]}=={"data":"adopt","method":"unresolved"}
    assert v["summary"]["next_step"]=="wait_material"
    assert c.post(path+"/summary",json=binding).json()==v==clients(env,None).get(path).json()
    assert sorted(fixed.calls)==["data","lead","method","summary"]
    with env.ws.connection(readonly=True) as db:
        for table in ("flow_v2_plans","flow_v2_approvals","flow_v2_starts","model_receipts"):
            assert db.execute("SELECT COUNT(*) FROM "+table).fetchone()[0]==0


@pytest.mark.parametrize("when",["before","during","after"])
def test_changed_source_invalidates_summary(env,when):
    fixed=FixedSummary(False,"method")
    c,path,binding=start(env,fixed)
    def change():
        with env.ws.connection() as db:
            key=env.d["dataset_id"]
            row=json.loads(db.execute("SELECT document FROM flow_sources WHERE dataset_id=?",(key,)).fetchone()[0])
            row["availability_basis"]="corrected release metadata"
            db.execute("UPDATE flow_sources SET document=? WHERE dataset_id=?",(json.dumps(row),key))
    if when=="before":
        change()
    elif when=="during":
        original=fixed.summary
        def changing(packet):
            answer=original(packet)
            change()
            return answer
        fixed.summary=changing
    else:
        assert c.post(path+"/summary",json=binding).status_code==200
        change()
    assert c.post(path+"/summary",json=binding).status_code==409
    now=c.get(path).json()
    assert now["review_version"]!=binding["review_version"] and not now["tasks"] and not now["summary"]
    assert fixed.calls.count("summary")==int(when!="before")
    # The in-flight reply must not even be appended to its old notebook.
    from app.research_lab import team_dispatch_summary as summaries
    from contextlib import closing
    import sqlite3
    old=env.ws.root/("team-review-"+binding["review_version"]+".sqlite")
    with closing(sqlite3.connect(old.as_uri()+"?mode=ro",uri=True)) as db:
        assert (summaries.status(db,binding["review_version"])["summary"] is not None)==(when=="after")
