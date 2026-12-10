"""Application-lifespan regression for an E-shaped identity-evidence request."""
import asyncio
import json
import getpass
import sqlite3
from contextlib import closing

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.api import research_internal_check, research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import intraday_catalogue as catalogue, intraday_selection, team_dispatch, team_dispatch_summary, team_disposition
from test_research_lab_dialogue_u2 import env, ROUTE
from test_research_role_transport import chain
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize(('allow_projection', 'team_authorized', 'followup'), [
    (True, True, False), (True, False, False), (False, True, False), (True, True, True),
    (True, True, 'interrupted')])
def test_lifespan_resumes_authorized_internal_check(env, tmp_path, monkeypatch, allow_projection, team_authorized, followup):
    root = env.ws.root
    project = env.f.create("银行与科技盘中联动：先核对登记的银行行业身份。", env.d["dataset_id"])
    monkeypatch.setattr(catalogue, "SOURCE_ROOT", tmp_path)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    registry = tmp_path / "cn_sw_index/index_info/full"
    registry.mkdir(parents=True)
    pq.write_table(pa.table(dict(index_code=["801780.SI"], index_name=["银行"], index_type=["L1"])),
                   registry / "all.parquet")
    intraday_selection.select(root, project, [("industry_directory", "all")])
    if team_authorized:
        from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
        ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
            ttl_seconds=600, mode="live", team_authorization="a" * 64, role_design=bool(followup))
    else:
        chain(env, project, model_calls=8, tokens=4_100_000, cost_micros=26_000_000)
    calls = []
    interruptions = []
    if followup == 'interrupted':
        attach = research_internal_check.attach_summary_evidence

        def interrupt_after_commit(*args, **kwargs):
            result = attach(*args, **kwargs)
            if result and not interruptions:
                interruptions.append('after_commit')
                raise RuntimeError('Controlled interruption after evidence commit')
            return result

        monkeypatch.setattr(research_internal_check, 'attach_summary_evidence', interrupt_after_commit)

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        calls.append(slot)
        payload = json.loads(messages[1]["content"])
        assert str(tmp_path) not in json.dumps(messages)
        owner_stage = payload.get('stage_origin', {}).get('stage') if slot == 'owner_work' else None
        if slot == "lead" or owner_stage == 'lead':
            raw = dict(initial_answer="先核实银行行业身份。", minimum_delivery="提供行业身份的目录依据及剩余缺口。",
                       assignments=[dict(task_ref="identity", role="data", goal="核查银行行业身份与目录依据。",
                                         completion_criteria="列出可核实的行业名称及未决资料。",
                                         refs=sorted(payload['materials']), depends_on=[])])
        elif slot == "data":
            raw = sample_reply("data", "intraday_catalogue")
            raw["limits"] = [dict(kind="missing", text="行业身份仍须核对。", refs=["intraday_catalogue"],
                                  recheck="按登记行业目录确认银行名称。")]
        elif slot == "summary" or owner_stage == 'summary':
            evidence = payload['current_business_request']['evidence'] if owner_stage else payload['evidence']
            task, = evidence["items"]
            if evidence.get('internal_reviews'):
                assert followup and 'reply' not in task
                qualified, = evidence['internal_reviews']
                assert qualified['summary_receipt'] == payload['current_business_request']['previous_summary_receipt']
                assert qualified['result_status'] == 'matched' and qualified['authorized_to_execute'] is False
                assert 'result' not in qualified and 'check_internal' not in payload['current_business_request']['schema']['properties']['next_step']['enum']
                raw = answer(evidence, 'wait_material') | {'reason': qualified['unresolved']}
            else:
                raw = answer(evidence, "check_internal")
                raw["internal_check"] = dict(source_task_id=task["task_id"], source_work_id=task["work_id"],
                                         data_task_id=task["task_id"], data_work_id=task["work_id"],
                                         operation="lookup_industry_index", limit_index=0)
        elif slot == "internal_check":
            raw = dict(op="lookup_industry_index", query="银行")
        else:
            assert slot == "internal_review"
            assert payload["result"]["status"] == "matched"
            raw = dict(evidence_ref=payload["evidence_ref"], next_step="wait_material",
                       reason="行业身份已有依据，尚无报价覆盖。", unresolved="后续仍须核查报价覆盖。", next_operation=None)
        if owner_stage:
            raw = dict(business_decision=raw)
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f"/api/v2/research-lab/projects/{project}/team-review"

    async def request(method, path, **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            return await client.request(method, path, **kwargs)

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request("GET", base)).json()["review_version"]
            body = dict(review_version=version, allow_role_projection=allow_projection)
            response = await request("POST", base + "/jobs", json=body)
            if not allow_projection:
                assert response.status_code == 422
                assert worker.jobs(root, project) == [] and calls == []
                return
            assert response.status_code == 202, response.text
            # The submit client's context has closed; only the application worker advances the job.
            for _ in range(800 if followup else 400):
                job, = worker.jobs(root, project)
                if followup == 'interrupted' and job.state == 'needs_reconciliation' and job.reason == 'RuntimeError':
                    await asyncio.sleep(.025)
                    continue
                if job.state in ("completed", "blocked", "needs_reconciliation"):
                    break
                await asyncio.sleep(.025)
            if not team_authorized:
                assert (job.state, job.stage, job.reason) == ("blocked", "begin", "team_model_authorization_required")
                assert (await request("POST", base + "/jobs", json=body)).json()["job_id"] == job.job_id
                assert calls == []
                with env.ws.connection(readonly=True) as db:
                    for table in ("model_grants", "model_receipts", "flow_v2_starts"):
                        exists = db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone()
                        assert not exists or db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
                return
            assert job.state == "completed", (job.reason, calls)
            assert job.decision["action"] == "wait_material" and job.plan is None
            if followup:
                proof, = job.decision['internal_reviews']
                previous = job.decision['previous_summary_receipt']
                assert proof['summary_receipt'] == previous != job.decision['summary_receipt']
                path = transport.research_team_round.context(root, project)[3]
                with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
                    first = team_dispatch_summary.require_owner_summary(db, version, previous)
                    latest = team_dispatch_summary.require_owner_summary(db, version, job.decision['summary_receipt'])
                    assert latest['event']['previous_summary_receipt'] == first['binding']
                    assert latest['event']['evidence']['internal_reviews'] == [proof]
                    history = team_dispatch._history(db, version)
                    assert sum(row['event']['op'] == 'internal_review_evidence' for row in history) == 1
                    original_request = team_disposition.summary_decision(project, version, dict(receipt=previous, **first['event']))['internal_check']
                reader = transport._Provider(root, project, version, job.chain_id, getpass.getuser(), None, True)
                assert research_internal_check.attach_summary_evidence(root, project, version, job.chain_id, previous,
                    proof['binding'], recover=lambda packet: reader.internal_review(packet, recover_only=True))
                assert original_request['task_id'] == proof['data_task_id']
                assert (await request('POST', base+'/jobs', json=body)).json()['job_id'] == job.job_id
                assert (await request('GET', base+'/jobs')).status_code == 200
                panel = (await request('GET', base)).json()
                assert panel['summary_receipt'] == job.decision['summary_receipt']
                assert panel['summary']['reason'] == proof['unresolved']
                if followup == 'interrupted':
                    assert interruptions == ['after_commit']
                assert calls == ['owner_work', 'data', 'owner_work', 'internal_check', 'internal_review', 'owner_work']
                assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0
                return
            check, = job.decision["checks"]
            assert check["result"]["status"] == "matched"
            assert check["targeted"]["review"]["authorized_to_execute"] is False
            proof = check['targeted']['review_evidence']
            assert proof['check_binding'] == check['request']['binding']
            assert proof['result_binding'] == check['targeted']['review']['evidence_ref']
            assert proof['task_id'] == check['request']['task_id'] and proof['work_id'] == check['request']['work_id']
            before = list(calls)
            chain_id = job.chain_id
            reader = transport._Provider(root, project, version, chain_id, getpass.getuser(), None, True)
            reread = research_internal_check.targeted_review(root, project, version, chain_id, check['request'], None,
                recover=lambda packet: reader.internal_review(packet, recover_only=True))
            assert reread['review_evidence'] == proof
            without_receipt = research_internal_check.targeted_review(root, project, version, chain_id, check['request'], None,
                recover=lambda packet: None)
            assert 'review_evidence' not in without_receipt
            mismatched = {key: reread['review'][key] for key in research_internal_check.TargetedReview.model_fields}
            mismatched['reason'] = 'A different original receipt.'
            with pytest.raises(ValueError, match='differs from the original model receipt'):
                research_internal_check.targeted_review(root, project, version, chain_id, check['request'], None,
                    recover=lambda packet: mismatched)
            assert (await request("GET", base + "/jobs")).status_code == 200
            assert (await request("POST", base + "/jobs", json=body)).json()["job_id"] == job.job_id
            assert calls == before
        assert calls == ['owner_work', 'data', 'owner_work', 'internal_check', 'internal_review']
        usage = worker.chain_budget.project_status(root, project)["chain"]["usage"]
        assert usage["model_calls"] == 5 and usage["compute_attempts"] == 0

    asyncio.run(run())
