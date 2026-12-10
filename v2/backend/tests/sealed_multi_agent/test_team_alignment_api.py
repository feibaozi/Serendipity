"""Answer intake, local lead alignment and automatic team dispatch stay on one topic."""
import asyncio
import getpass
import json

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import chain_budget
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize(("reviewer_available", "projection_mode"),
                         [(True, "quote"), (False, "quote"), (True, "intent"), (True, "partial")])
def test_answer_is_locally_aligned_then_dispatched_without_user_requeue(env, monkeypatch, reviewer_available, projection_mode):
    question = "银行与科技盘中联动：先核查目录口径和时点。"
    private_marker = "PRIVATE_ALIGNMENT_7821"
    local_quote = "仅核验银行目录" if projection_mode == "quote" else "只看同一段过程，允许中间波动，我没说先后"
    normalized = "同一时段比较，保留涨跌起伏，不判领先滞后"
    private_observation = "PRIVATE_OBSERVATION_514 2026-11-01 9,13,18"
    user_answer = local_quote + "，附记 " + private_marker
    if projection_mode == "partial":
        user_answer += "；" + private_observation
    rationale = "LOCAL_ONLY_RATIONALE_9351"
    root = env.ws.root
    project = env.f.create(question, env.d["dataset_id"])
    independent = env.f.create("早段净买：独立核查登记资料边界。", env.d["dataset_id"])
    for topic in (project, independent):
        ResearchChain(env.ws).create(topic, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
            ttl_seconds=600, mode="live", team_authorization="d" * 64)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    local_calls, wires = [], []

    def local_review(role, ticket, packet):
        assert role == "lead" and packet["stage"] == "team_alignment"
        assert packet["project"] == project and packet["external_allowed"] is False
        assert packet["context"]["turns"][-1] == dict(turn_id="t1", text=user_answer)
        assert packet["context"]["epoch"] == 1
        local_calls.append(ticket)
        details = dict(observation_unit=[dict(origin="user_explicit" if projection_mode == "quote" else "suggested",
            value=local_quote if projection_mode == "quote" else normalized,
            evidence=[dict(turn_id="t1", quote=local_quote)], rationale=rationale)])
        projection = (dict(detail_role="observation_unit", detail_index=0, source_ref="_question",
                           approved_quote="银行与科技盘中联动") if projection_mode == "quote" else
                      dict(detail_role="observation_unit", detail_index=0, origin="lead_interpretation",
                           content_kind="research_intent", normalized_value=normalized))
        local_only = []
        if projection_mode == "partial":
            details["background_window"] = [dict(origin="user_explicit", value=private_observation,
                evidence=[dict(turn_id="t1", quote=private_observation)], rationale=rationale)]
            local_only = [dict(detail_role="background_window", detail_index=0,
                               classification="observation_data", reason="私有观察留在本地待核。")]
        return dict(supplement=dict(binding=packet["scope_binding"], details=details, ambiguities=[]),
                    projections=[projection], local_only=local_only)

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        serialized = json.dumps(messages, ensure_ascii=False)
        assert all(private not in serialized for private in (private_marker, private_observation, local_quote, user_answer, rationale))
        slot = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        wires.append((slot, body))
        if slot == "lead":
            refs = ["dataset"]
            if body["question"] == question:
                assert "answers" not in body["materials"]
                alignment = json.loads(body["materials"]["alignment"])
                excerpt, = alignment["excerpts"]
                if projection_mode == "quote":
                    assert excerpt == dict(detail_role="observation_unit", source_ref="_question",
                                           approved_quote="银行与科技盘中联动")
                else:
                    assert normalized not in question
                    assert excerpt == dict(detail_role="observation_unit", origin="lead_interpretation",
                                           content_kind="research_intent", normalized_value=normalized)
                    assert "user_confirmed" not in excerpt.values()
                assert alignment["partial"] is (projection_mode == "partial")
                assert alignment["pending_targets"] == ([dict(detail_role="background_window",
                                                               classification="observation_data")]
                                                          if projection_mode == "partial" else [])
                refs.append("alignment")
            raw = dict(initial_answer="核查本轮明确的目录范围。", minimum_delivery="提交目录依据和限制。",
                       assignments=[dict(task_ref="scope", role="data", goal="核查目录口径。",
                                         completion_criteria="列明目录依据与未决项。", refs=refs, depends_on=[])])
        elif slot == "data":
            raw = sample_reply("data", "dataset")
        else:
            assert slot == "summary"
            raw = answer(body["evidence"], "wait_material")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    app = create_app()
    if reviewer_available:
        app.state.local_team_reviewer = local_review
    app.dependency_overrides[api.require_local_operator] = lambda: None
    project_base = f"/api/v2/research-lab/projects/{project}"

    async def request(method, path, **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            return await client.request(method, path, **kwargs)

    async def wait_for_job(topic):
        for _ in range(500):
            rows = worker.jobs(root, topic)
            if rows and rows[0].state in ("completed", "blocked", "needs_reconciliation"):
                break
            await asyncio.sleep(.025)
        assert rows and rows[0].state == "completed", [(r.state, r.reason) for r in rows]
        return rows[0]

    async def run():
        initial = (await request("GET", project_base + "/team-review")).json()["review_version"]
        before = chain_budget.project_status(root, project)
        async with app.router.lifespan_context(app):
            response = await request("POST", project_base + "/answers", json=dict(
                expected_epoch=0, text=user_answer, targets=["population"]))
            assert response.status_code == 200, response.text
            assert chain_budget.project_status(root, project)["scope_hash"] == before["scope_hash"]
            assert chain_budget.project_status(root, project)["chain"]["chain_id"] == before["chain"]["chain_id"]
            if reviewer_available:
                job = await wait_for_job(project)
                panel = (await request("GET", project_base + "/team-review")).json()
                assert panel["review_version"] != initial
                assert job.review_version == panel["review_version"]
                assert len(local_calls) == 1
                assert [slot for slot, _ in wires] == ["lead", "data", "summary"]
                assert panel["summary"]["next_step"] == "wait_material"
                alignment = (await request("GET", project_base + "/team-alignment")).json()
                assert alignment["state"] == "returned" and alignment["external_allowed"] is False
                assert alignment["raw"]["supplement"]["details"]["observation_unit"][0]["value"] == (
                    local_quote if projection_mode == "quote" else normalized)
                saved = list(wires)
                assert (await request("GET", project_base + "/team-review")).status_code == 200
                assert wires == saved and len(local_calls) == 1
            else:
                other = f"/api/v2/research-lab/projects/{independent}/team-review"
                version = (await request("GET", other)).json()["review_version"]
                queued = await request("POST", other + "/jobs", json=dict(review_version=version, allow_role_projection=True))
                assert queued.status_code == 202, queued.text
                await wait_for_job(independent)
                assert local_calls == [] and worker.jobs(root, project) == []
                alignment = (await request("GET", project_base + "/team-alignment")).json()
                assert alignment["state"] == "pending" and alignment["local_only"] is True
                assert [slot for slot, _ in wires] == ["lead", "data", "summary"]
                panel = (await request("GET", project_base + "/team-review")).json()
                assert panel["review_version"] != initial
                assert panel["state"] == "blocked" and panel["can_start"] is False
        for topic in (project, independent):
            assert chain_budget.project_status(root, topic)["chain"]["usage"]["compute_attempts"] == 0

    asyncio.run(run())
