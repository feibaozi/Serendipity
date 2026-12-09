"""Same-question supplement through HTTP and the resident lifecycle, fixed provider."""
import asyncio
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from time import monotonic
from threading import Event

import httpx
import pytest

from app.api import research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_dispatch, team_dispatch_summary as summaries
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('reject_revision_once', [False, True])
def test_resident_supplement_returns_to_original_role_and_second_summary(env, monkeypatch, reject_revision_once):
    root = env.ws.root
    project = env.f.create("银行板块拉升时，大科技是否同步走弱，可能是资金腾挪吗？", env.d["dataset_id"])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="a" * 64, role_design=True)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    calls, packets = [], []
    client_left = Event()

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        stage = body["stage_origin"]["stage"] if slot == "owner_work" else None
        calls.append([slot, stage])
        packets.append(deepcopy(body))
        if stage == "lead":
            raw = dict(business_decision=dict(initial_answer="先核对目录与缺项。",
                minimum_delivery="说明比较口径与当前证据缺口。", assignments=[dict(
                    task_ref=role, role=role, goal="核对职责内材料和限制。",
                    completion_criteria="提交可核证据及缺项。", refs=sorted(body["materials"]),
                    depends_on=[], method_delivery=None) for role in ("data", "custodian")]))
        elif stage == "supplement_review":
            assert client_left.wait(timeout=10), "submitting client must leave before fixed owner reply"
            raw = dict(business_decision=dict(action="request_revision", reason="合成口径补充已到，应核设计范围。",
                focus="对照获准合成声明重审原任务设计范围和限制，不把声明作为正式观测。",
                decision_use="判断原最低交付仍缺哪些证据。", refs=sorted(body["materials"])))
        elif slot in ("data", "repair_data"):
            materials = body["evidence"]["materials"] if slot == "repair_data" else body["materials"]
            supplements = [ref for ref in materials if ref.startswith("supplement/")]
            if supplements and slot == "data" and reject_revision_once:
                raw = dict(observed="不能引用任务外材料。", refs=["outside_material"], limits=[])
            elif supplements:
                raw = dict(observed=None, refs=[], limits=[dict(kind="missing",
                    text="已按合成口径修订设计范围；正式观测及资金身份仍未知。",
                    refs=supplements, recheck="取得获准正式观测后核验。")])
            else:
                raw = sample_reply("data", "dataset")
                raw["limits"] = [dict(kind="missing", text="缺已审合成比较口径。", refs=["dataset"],
                    recheck="收到合成比较口径后重新核查设计范围。")]
        elif slot == "custodian":
            raw = sample_reply("custodian", "dataset")
        else:
            assert stage == "summary", (slot, stage)
            raw = dict(business_decision=answer(body["current_business_request"]["evidence"], "wait_material"))
        return dict(content=json.dumps(raw), finish_reason="stop", usage=None)

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    app = create_app()
    base = f"/api/v2/research-lab/projects/{project}/team-review"

    async def until(predicate):
        deadline = monotonic() + 180
        while monotonic() < deadline:
            job, = worker.jobs(root, project)
            if predicate(job):
                return job
            if job.state in ("blocked", "needs_reconciliation"):
                raise AssertionError((job.model_dump(), calls))
            await asyncio.sleep(.05)
        raise AssertionError((worker.jobs(root, project), calls))

    async def run():
        async with app.router.lifespan_context(app):
            assert getattr(app.state, "local_team_reviewer", None) is None
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
                version = (await client.get(base)).json()["review_version"]
                assert (await client.post(base + "/jobs", json=dict(review_version=version,
                    allow_role_projection=True))).status_code == 202
                first = await until(lambda job: job.state == "completed")
                assert len(calls) == 4 and first.decision["action"] == "wait_material"
                branch, = [key for key, item in first.decision["branches"].items() if item["role"] == "data"]
                independent, = [key for key in first.decision["branches"] if key != branch]
                journal = worker.review.context(root, project)[3]
                with closing(sqlite3.connect(journal)) as db:
                    old = deepcopy(summaries.require_owner_summary(db, version, first.decision["summary_receipt"]))
                payload = dict(expected_version=version, expected_summary=first.decision["summary_receipt"],
                    expected_decision=first.decision["binding"], branch=branch, ref="dataset",
                    value="已审合成比较口径：银行与科技分别描述同一时段，实际观测和资金身份均未知。",
                    confirm_synthetic_projection=True, confirm_official_model=True)
                response = await client.post(base + "/supplement", json=payload)
                assert response.status_code == 202, response.text
                intake = response.json()
            # The submitting client has left. Only the app lifespan owns progress.
            client_left.set()
            second = await until(lambda job: job.state == "completed"
                and (job.decision or {}).get("summary_receipt") != first.decision["summary_receipt"])
            assert second.job_id == first.job_id and len(calls) == 7 + int(reject_revision_once), calls
            with closing(sqlite3.connect(journal)) as db:
                assert summaries.require_owner_summary(db, version, first.decision["summary_receipt"]) == old
                saved = summaries.require_owner_summary(db, version, second.decision["summary_receipt"])
                assert saved["event"]["previous_summary_receipt"] == old["binding"]
                state = team_dispatch.status(db, version)
                assert state["tasks"][branch]["work_id"] != first.decision["branches"][branch]["work_id"]
                assert state["tasks"][independent]["work_id"] == first.decision["branches"][independent]["work_id"]
                reviews = saved["event"]["evidence"]["supplement_reviews"]
                assert len(reviews) == 1 and reviews[0]["new_work_id"] == state["tasks"][branch]["work_id"]
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
                assert (await client.post(base + "/supplement", json=payload)).json() == intake
                assert (await client.get(base)).json()["summary_receipt"] == second.decision["summary_receipt"]
                assert (await client.get(base)).json()["summary_receipt"] == second.decision["summary_receipt"]
            assert calls.count(["custodian", None]) == 1 and calls.count(["data", None]) == 2
            assert not list(worker._completed_supplement_tickets(root, dict(
                job_id=second.job_id, project_id=project, review_version=version, chain_id=second.chain_id,
                round_number=second.round_number, state=second.state, stage=second.stage, reason=second.reason,
                plan=json.dumps(second.plan), decision=json.dumps(second.decision))))
            with closing(sqlite3.connect(root / "team-jobs.sqlite")) as db:
                wake = seal(['synthetic_supplement', first.job_id, intake['binding'], first.decision['summary_receipt']])
                assert db.execute('SELECT count(*) FROM receipt_wakes WHERE job_id=? AND ticket=?',
                    (first.job_id, wake)).fetchone()[0] == 1
            with env.ws.connection(readonly=True) as db:
                receipts = [dict(ticket=row[0], status=json.loads(row[1])['status'],
                    purpose=json.loads(row[2])['purpose']) for row in db.execute(
                    'SELECT r.request_key,r.result,g.document FROM model_receipts r '
                    'JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
                assert len(receipts) == len(calls) and all(item['status'] == 'returned' for item in receipts)
                assert db.execute("SELECT count(*) FROM flow_v2_approvals").fetchone()[0] == 0
                assert db.execute("SELECT count(*) FROM flow_v2_starts").fetchone()[0] == 0
            (root / "resident-supplement-proof.json").write_text(json.dumps(dict(
                kind="fixed_provider_normal_resident_supplement", initial=first.model_dump(), final=second.model_dump(),
                intake=intake, calls=calls, receipts=receipts, second_summary=saved, client_left_before_supplement_reply=client_left.is_set(),
                actual_official_model_calls=0, formal_approvals=0, formal_starts=0,
                autonomous_model_research_decisions=False, controlled_primary_rejection=reject_revision_once), ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        asyncio.run(run())
    finally:
        (root / "resident-supplement-observation.json").write_text(json.dumps(dict(calls=calls,
            jobs=[job.model_dump() for job in worker.jobs(root, project)]), ensure_ascii=False, indent=2), encoding="utf-8")
