"""Explicit synthetic-supplement permission through the authenticated HTTP intake."""
import asyncio
from contextlib import closing
import getpass
import json
import sqlite3
from time import monotonic

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport
from app.api import research_team_actions as actions, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_supplement, team_supplement_review as supplement_review
from app.research_lab import specialist_rounds, team_dispatch, team_disposition, team_workspace
from app.research_lab import team_supplement_work as supplement_owner, team_owner_work as owners
from app.research_lab.planning import seal
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import canonical
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_synthetic_supplement_permission_is_exact_and_idempotent(env, monkeypatch):
    root = env.ws.root
    project = env.f.create("银行板块拉升时，大科技是否同步走弱，可能是资金腾挪吗？", env.d["dataset_id"])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="a" * 64, role_design=True)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    calls = []

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        stage = body["stage_origin"]["stage"] if slot == "owner_work" else None
        calls.append((slot, stage))
        if stage == "lead":
            raw = dict(business_decision=dict(initial_answer="先核对目录及缺项。",
                minimum_delivery="说明比较口径及当前证据缺口。", assignments=[
                    dict(task_ref=role, role=role, goal="核对职责内材料和限制。",
                        completion_criteria="提交证据和缺项。", refs=sorted(body["materials"]),
                        depends_on=[], method_delivery=None) for role in ("data", "custodian")]))
        elif slot == "data":
            raw = sample_reply("data", "dataset")
            raw["limits"] = [dict(kind="missing", text="尚缺已审的合成比较口径声明。", refs=["dataset"],
                recheck="收到对照口径的合成说明后重新核查设计范围。")]
        elif slot == "custodian":
            raw = sample_reply("custodian", "dataset")
        else:
            assert stage == "summary"
            raw = dict(business_decision=answer(body["current_business_request"]["evidence"], "wait_material"))
        return dict(content=json.dumps(raw), finish_reason="stop", usage=None)

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    app = create_app()
    base = f"/api/v2/research-lab/projects/{project}/team-review"

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://127.0.0.1") as client:
            async with app.router.lifespan_context(app):
                version = (await client.get(base)).json()["review_version"]
                assert (await client.post(base + "/jobs", json=dict(
                    review_version=version, allow_role_projection=True))).status_code == 202
                deadline = monotonic() + 30
                while monotonic() < deadline:
                    job, = worker.jobs(root, project)
                    if job.state in ("completed", "blocked", "needs_reconciliation"):
                        break
                    await asyncio.sleep(.025)
                assert job.state == "completed" and job.decision["action"] == "wait_material", (job.reason, calls)
            prior_calls = list(calls)
            branch, = [key for key, value in job.decision["branches"].items() if value["role"] == "data"]
            custodian, = [key for key, value in job.decision["branches"].items() if value["role"] == "custodian"]
            scope = dict(expected_version=version, expected_summary=job.decision["summary_receipt"],
                expected_decision=job.decision["binding"], branch=branch)
            value = "已审合成口径说明：银行与科技分别描述同一时段，实际观测及资金身份仍未知。"
            payload = dict(scope, ref="dataset", value=value,
                confirm_synthetic_projection=True, confirm_official_model=True)
            path = base + "/supplement"
            for change in (dict(confirm_synthetic_projection=False), dict(confirm_official_model=False),
                           dict(confirm_official_model=1)):
                assert (await client.post(path, json=payload | change)).status_code == 422
            for change in (dict(branch=custodian), dict(branch="0" * 64),
                           dict(expected_summary="0" * 64), dict(expected_decision="0" * 64),
                           dict(value=r"C:\private\data.csv"), dict(value='["raw", 123]')):
                assert (await client.post(path, json=payload | change)).status_code == 409
            assert (await client.post(path, headers={"Origin": "https://example.test"},
                                      json=payload)).status_code == 403
            journal = worker.review.context(root, project)[3]
            with closing(sqlite3.connect(journal)) as db:
                assert team_supplement.permissions(db, project, version) == []
            # The prior trusted local intake grants no official-model permission.
            pending = actions.submit_supplement(root, project, **scope, ref="dataset", value=value)
            with closing(sqlite3.connect(journal)) as db:
                assert team_supplement.permissions(db, project, version) == []
                with pytest.raises(ValueError, match="exact supplement permission"):
                    supplement_review.capture(db, project, version, pending["resume"],
                        job_id=job.job_id, chain_id=job.chain_id, round_number=job.round_number)
            responses = await asyncio.gather(*(client.post(path, json=payload) for _ in range(2)))
            assert [r.status_code for r in responses] == [202, 202], [r.text for r in responses]
            receipt = responses[0].json()
            assert receipt == responses[1].json()
            assert receipt["resume"] == pending["resume"] and receipt["authorized_to_execute"] is False
            with closing(sqlite3.connect(journal)) as db, db:
                assert team_supplement.permissions(db, project, version) == [receipt["binding"]]
                row = team_supplement.require_permission(db, project, version, receipt["binding"])
                document = row["event"]["document"]
                assert document["scope"]["job_id"] == job.job_id
                assert document["scope"]["chain_id"] == job.chain_id
                assert document["scope"]["round_number"] == job.round_number
                projected = team_supplement.projection(db, project, version, receipt["binding"])
                assert projected["value"] == value and "reviewed_by" not in projected
                runtime = dict(job_id=job.job_id, chain_id=job.chain_id, round_number=job.round_number)
                notebook = team_dispatch.status(db, version)['notebook']
                before_workspace = team_workspace.view(db, notebook)
                for wrong in (dict(job_id="0" * 64), dict(chain_id="other-chain"),
                              dict(round_number=job.round_number + 1)):
                    with pytest.raises(ValueError, match="consuming job"):
                        supplement_review.capture(db, project, version, receipt["binding"], **(runtime | wrong))
                source = supplement_review.capture(db, project, version, receipt["binding"], **runtime)
                assert supplement_review.capture(db, project, version, receipt["binding"], **runtime) == source
                assert supplement_review.require_source(db, project, version, source['binding'], current=True) == source
                source_packet = source['event']['packet']
                assert source_packet['prior_work'] == document['scope']['prior_work']
                assert source_packet['materials'][source_packet['supplement_ref']] == canonical(projected)
                assert source_packet['source_versions'][source_packet['supplement_ref']] == receipt['binding']
                assert 'raw' not in source_packet['old_work'] and 'reviewed_by' not in json.dumps(source_packet)
                assert team_workspace.view(db, notebook) == before_workspace
                # A correctly sealed journal row still cannot invent source contents.
                db.execute('SAVEPOINT forged_supplement_source')
                subject = supplement_review._subject(project, version)
                forged = json.loads(json.dumps(source['event']))
                forged['packet']['supplement']['value'] = '伪造补充'
                forged_binding = team_disposition._append(db, subject,
                    specialist_rounds.history(db, subject), forged)
                with pytest.raises(ValueError, match="differs from its actual"):
                    supplement_review.require_source(db, project, version, forged_binding)
                db.execute('ROLLBACK TO forged_supplement_source')
                db.execute('RELEASE forged_supplement_source')
                # Consuming through the older local workflow makes this source stale,
                # while its historical evidence remains independently verifiable.
                db.execute('SAVEPOINT consumed_supplement')
                subject = ['team_branch_resume', scope['expected_decision'], branch]
                team_disposition._append(db, subject, specialist_rounds.history(db, subject), dict(op='consumed'))
                with pytest.raises(ValueError, match="already consumed"):
                    supplement_review.require_source(db, project, version, source['binding'], current=True)
                assert supplement_review.require_source(db, project, version, source['binding']) == source
                db.execute('ROLLBACK TO consumed_supplement')
                db.execute('RELEASE consumed_supplement')
                # Core lifecycle verification only; the resident worker/transport
                # integration remains a separate acceptance requirement.
                db.execute('SAVEPOINT supplement_owner_core')
                episode = supplement_owner.select_episode(db, version, project, source['binding'])
                owner_id = owners.ensure(db, version, project, episode['stage_origin'], episode['activation'])
                owner_packet = owners.prepare(db, version, owner_id)
                def fixed_producer(packet):
                    return dict(slot='owner_work', ticket=owners.ticket(packet), wire_hash=seal(packet))
                incomplete = dict(business_decision=dict(action='request_revision', reason='核新口径。',
                    focus='修订设计范围。', decision_use='判断还缺哪些正式观测。', refs=['dataset']))
                rejected = owners.receive(db, version, owner_id, step_binding=owner_packet['binding'],
                    raw=incomplete, producer=fixed_producer(owner_packet))
                assert rejected['state'] == 'rejected'
                corrected_packet = owners.prepare(db, version, owner_id)
                revised = dict(business_decision=dict(action='request_revision', reason='补充仅支持设计口径。',
                    focus='按获准合成声明重新核对设计范围和缺项，不能声称已有真实观测。',
                    decision_use='判断原最低交付仍欠什么。', refs=sorted(corrected_packet['materials'])))
                completed = owners.receive(db, version, owner_id, step_binding=corrected_packet['binding'],
                    raw=revised, producer=fixed_producer(corrected_packet))
                assert completed['state'] == 'completed', completed['steps'][-1]
                owner_receipt = owners.require_result(db, version, owner_id, corrected_packet['binding'])
                business_result = supplement_owner.require_owner_review(db, version, source['binding'],
                    owner_receipt['application']['binding'])
                assert business_result['decision'] == revised['business_decision']
                new_request = team_dispatch.dispatch(db, version, branch)
                assert new_request['binding'] != before_workspace['work'][document['scope']['prior_work']]['packet']['binding']
                with pytest.raises(team_dispatch.ObservationBasisRejected):
                    team_dispatch.require_observation_basis(db, version, branch,
                        dict(observed='合成声明冒充观测', refs=[source_packet['supplement_ref']], limits=[]))
                new_reply = dict(observed=None, refs=[], limits=[dict(kind='missing',
                    text='已按合成口径修订范围，正式观测仍缺。', refs=[source_packet['supplement_ref']],
                    recheck='取得获准正式观测后复核。')])
                after_revision = team_dispatch.collect(db, version, branch, binding=new_request['binding'], reply=new_reply)
                assert after_revision['tasks'][branch]['work_id'] != document['scope']['prior_work']
                assert after_revision['tasks'][custodian]['work_id'] == job.decision['branches'][custodian]['work_id']
                assert supplement_owner.require_owner_review(db, version, source['binding'],
                    owner_receipt['application']['binding'])['decision'] == revised['business_decision']
                core_proof = dict(kind='fixed_internal_owner_revision_lifecycle', source_binding=source['binding'],
                    owner=completed, business_result=business_result, original_task=branch,
                    new_work_id=after_revision['tasks'][branch]['work_id'],
                    independent_work_id=after_revision['tasks'][custodian]['work_id'],
                    resident_dispatch_verified=False)
                core_rows = db.execute('SELECT count(*) FROM specialist_rounds').fetchone()[0]
                assert owners.receive(db, version, owner_id, step_binding=corrected_packet['binding'],
                    raw=revised, producer=fixed_producer(corrected_packet)) == completed
                assert db.execute('SELECT count(*) FROM specialist_rounds').fetchone()[0] == core_rows
                db.execute('ROLLBACK TO supplement_owner_core')
                db.execute('RELEASE supplement_owner_core')
                before_rows = db.execute("SELECT count(*) FROM specialist_rounds").fetchone()[0]
            assert (await client.post(path, json=payload | dict(value="另一份合成说明。"))).status_code == 409
            owner = getpass.getuser
            monkeypatch.setattr(getpass, "getuser", lambda: "different-owner")
            assert (await client.post(path, json=payload)).status_code == 403
            monkeypatch.setattr(getpass, "getuser", owner)
            # Controlled state boundary only. No role answer or new summary is forged.
            with closing(sqlite3.connect(root / "team-jobs.sqlite")) as db, db:
                db.execute("UPDATE jobs SET state='running',stage='begin' WHERE job_id=?", (job.job_id,))
            assert (await client.post(path, json=payload)).json() == receipt
            with closing(sqlite3.connect(journal)) as db:
                assert db.execute("SELECT count(*) FROM specialist_rounds").fetchone()[0] == before_rows
            assert calls == prior_calls and len(calls) == 4
            with env.ws.connection(readonly=True) as db:
                assert db.execute("SELECT count(*) FROM flow_v2_approvals").fetchone()[0] == 0
                assert db.execute("SELECT count(*) FROM flow_v2_starts").fetchone()[0] == 0
            (root / "synthetic-supplement-intake-proof.json").write_text(json.dumps(dict(
                kind="fixed_provider_http_synthetic_permission", receipt=receipt, permission=document,
                supplement_source=source, source_snapshot_verified=True, core_lifecycle=core_proof,
                calls=calls, synthetic_runs=0, actual_official_model_calls=0, formal_starts=0,
                duplicate_after_controlled_job_wake=True, autonomous_supplement_processing=False),
                ensure_ascii=False, indent=2), encoding="utf-8")

    asyncio.run(run())
