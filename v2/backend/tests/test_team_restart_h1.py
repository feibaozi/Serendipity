"""Crash between persisted reply and redelivery, using the platform consumer on both sides."""
import asyncio
import os
from pathlib import Path
import subprocess
import sys
from threading import Lock

import pytest

from app.api import research_team_worker as worker
from test_project_team_review_api import Fixed, clients
from test_research_lab_dialogue_u2 import env, ROUTE
from test_research_role_transport import chain
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


class Replies(Fixed):
    def __init__(self, root, chain_id, missing):
        super().__init__(False,None)
        self.trace = Path(root)/"synthetic-wire.txt"
        self.lock = Lock()
        self.chain, self.missing = chain_id, missing

    def log(self, event):
        with self.lock, self.trace.open("a", encoding="utf8") as f:
            f.write(event+"\n")

    def lead(self, packet):
        self.log("lead")
        return super().lead(packet)

    def role(self, role, packet):
        self.log(role)
        if role=="method":
            return {"ask_data":dict(question="来源登记能否确定观察时点？",decision_use="界定交付范围。",refs=["dataset"])}
        return super().role(role,packet)

    def consult(self, role,ticket,packet):
        self.log("consult:"+role)
        if role=="data":
            return dict(status="unknown" if self.missing else "supported",
                finding="首次可得时点未知。" if self.missing else "登记只支持事后描述。",refs=["dataset"])
        assert packet["answer"]["status"]==("unknown" if self.missing else "supported")
        return dict(sample_reply("method", ref="dataset"),reason=packet["answer"]["finding"])

    def summary(self,packet):
        self.log("summary")
        method=next(i for i in packet["evidence"]["items"] if i["role"]=="method")
        assert method["reply"]["reason"]==("首次可得时点未知。" if self.missing else "登记只支持事后描述。")
        return answer(packet["evidence"],"wait_material" if self.missing else "stop_round")


def child_main():
    import getpass
    from app.research_lab import team_consultation
    root,chain_id,missing=sys.argv[1:4]
    getpass.getuser=lambda:"fixture-owner"
    worker.team_provider=lambda *a,**kw:Replies(root,chain_id,missing=="1")
    original=team_consultation.reconcile
    def crash_after_answer(db,*args):
        result=original(db,*args)
        if result=="answer":
            db.commit()
            os._exit(37)
        return result
    team_consultation.reconcile=crash_after_answer
    worker.consume_one(Path(root))


@pytest.mark.parametrize("missing",[True, False])
def test_background_restarts_at_method_inbox(env,monkeypatch,missing):
    root=env.ws.root
    project=env.f.create("合成课题：分组能否采用同一观察时点？",env.d["dataset_id"])
    chain(env,project)
    chain_id=worker.chain_budget.project_status(root,project)["chain"]["chain_id"]
    fixed=Replies(root,chain_id,missing)
    client=clients(env,fixed)
    path=f"/research-lab/projects/{project}/team-review"
    body=dict(review_version=client.get(path).json()["review_version"],allow_role_projection=True)
    queued=client.post(path+"/jobs",json=body)
    assert queued.status_code==202,queued.text
    child=subprocess.run([sys.executable,"-B","-c",
        "import sys;sys.path.insert(0,'tests');from test_team_restart_h1 import child_main;child_main()",
        str(root),chain_id,str(int(missing))],cwd=Path(__file__).resolve().parents[1],timeout=35)
    assert child.returncode==37
    assert client.get(path+"/jobs").json()[0]["state"]=="running"
    assert "consult:method" not in fixed.trace.read_text().splitlines()
    monkeypatch.setattr(worker,"team_provider",lambda *a,**kw:fixed)
    monkeypatch.setattr(worker,"configured_route",lambda:ROUTE)
    async def detached():
        async with worker.lifespan(None):
            for _ in range(200):
                if worker.jobs(root,project)[0].state not in ("running","queued"):
                    break
                await asyncio.sleep(0.025)
    asyncio.run(detached())
    job=client.get(path+"/jobs").json()[0]
    assert job["state"]=="completed",job
    assert job["decision"]["action"]== "wait_material" if missing else job["decision"]["action"] in ("round_stopped","exit_brief")
    assert client.post(path+"/jobs",json=body).json()==job
    assert sorted(fixed.trace.read_text().splitlines())==sorted(["lead","data","method","consult:data","consult:method","summary"])
