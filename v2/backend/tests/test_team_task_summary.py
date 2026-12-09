from contextlib import closing, contextmanager
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary, team_disposition
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def completed_pair(db):
    question = "银行板块拉升时，大科技是否同步走弱？"
    tasks = [dict(task_ref=ref, role="data", goal="核对目录边界", completion_criteria="写出已知和缺口",
                  refs=["catalog"], depends_on=[]) for ref in ("one", "two")]
    raw = dict(initial_answer="先核可观察边界", minimum_delivery="明确哪些现象可比较", assignments=tasks)
    first = compile_jobs(question, raw, review_version="v", allowed_refs={"catalog": "Synthetic directory"})
    state = dispatch.start(db, "v", question=question, materials={"catalog": "Synthetic directory"}, first_reply=first)
    for task_id in state["tasks"]:
        request = dispatch.dispatch(db, "v", task_id)
        dispatch.collect(db, "v", task_id, binding=request["binding"], reply=sample_reply("data"))
    return summary.preview(db, "v")


def test_same_role_task_decisions_and_wait_gates_remain_distinct(tmp_path):
    with closing(sqlite3.connect(tmp_path / "summary.sqlite")) as db, db:
        packet = completed_pair(db)
        assert len({item["work_id"] for item in packet["items"]}) == 2
        raw = answer(packet)
        saved = summary.submit(db, "v", binding=packet["binding"], reply=raw)
        assert saved["summary"] == raw
        decision = team_disposition.summary_decision("project", "v", saved)
        task_ids = {item["task_id"] for item in packet["items"]}
        assert set(decision["branches"]) == set(decision["gates"]) == task_ids
        assert {item["role"] for item in decision["branches"].values()} == {"data"}
        assert summary.status(db, "v")["receipt"] == saved["receipt"]


@pytest.mark.parametrize("changed", ["swapped_work", "swapped_role", "duplicate_task"])
def test_summary_rejects_mixed_task_submission_identity(tmp_path, changed):
    with closing(sqlite3.connect(tmp_path / "summary.sqlite")) as db, db:
        packet = completed_pair(db)
        raw = answer(packet)
        if changed == "swapped_work":
            raw["items"][0]["work_id"] = raw["items"][1]["work_id"]
        elif changed == "swapped_role":
            raw["items"][0]["role"] = "method"
        else:
            raw["items"][0]["task_id"] = raw["items"][1]["task_id"]
        with pytest.raises(ValueError, match="exact|each assigned task"):
            summary.submit(db, "v", binding=packet["binding"], reply=raw)
        assert summary.status(db, "v")["state"] == "awaiting_summary"


def plan_packet():
    data = [dict(task_id=ref, work_id="work-" + ref, role="data", state="returned", depends_on=[],
                 reply=dict(observed="Known metadata", refs=["dataset"], limits=[])) for ref in ("d1", "d2")]
    method = dict(task_id="m", work_id="work-m", role="method", state="returned", depends_on=["d2"],
                  reply=dict(disposition="design", evidence_need=dict(operation="minute_window", purpose="Need endpoints")))
    data[0]["reply"]["refs"] = ["other_source"]
    packet = dict(items=[*data, method], materials={"dataset": "{}", "other_source": "other", "intraday_catalogue": json.dumps(dict(
        partitions=[dict(reading_contract=dict(read_operation="minute_window"))]))},
        first_reply=dict(assignments=[dict(task_id=item["task_id"], refs=["dataset", "intraday_catalogue"]
                                            if item["task_id"] != "d1" else ["other_source", "intraday_catalogue"])
                                      for item in [*data, method]]))
    selection = dict(data_task_id="d2", data_work_id="work-d2", method_task_id="m", method_work_id="work-m")
    return packet, selection


def test_plan_pair_requires_shared_visible_source_and_exact_submission():
    packet, selected = plan_packet()
    assert summary.selected_pair(packet, {"plan_selection": selected}) == (packet["items"][1], packet["items"][2])
    with pytest.raises(ValueError, match="visible"):
        summary.selected_pair(packet, {"plan_selection": dict(selected, data_task_id="d1", data_work_id="work-d1")})
    with pytest.raises(ValueError, match="exact"):
        summary.selected_pair(packet, {"plan_selection": dict(selected, data_work_id="work-d1")})
    packet["items"][2]["depends_on"] = []
    assert summary.selected_pair(packet, {"plan_selection": selected}) == (packet["items"][1], packet["items"][2])


def test_internal_candidates_bind_method_to_its_actual_data_task():
    packet, _ = plan_packet()
    candidates = summary.internal_check_candidates(packet)
    assert candidates == [dict(source_task_id="m", source_work_id="work-m", data_task_id="d2", data_work_id="work-d2",
                               operation="minute_window", limit_index=None, reuse_result_ref=None)]
    raw = dict(items=[dict(task_id=i["task_id"], work_id=i["work_id"], role=i["role"], outcome="adopt",
                           reason="Accepted", basis="Current submission") for i in packet["items"]],
               next_step="check_internal", reason="Resolve endpoints", internal_check=candidates[0])
    summary.validate_admission_choice(packet, summary.Summary.model_validate(raw))
    bad = deepcopy(raw)
    bad["internal_check"].update(data_task_id="d1", data_work_id="work-d1")
    with pytest.raises(ValueError, match="exact source"):
        summary.validate_admission_choice(packet, summary.Summary.model_validate(bad))


def test_supplements_for_two_data_tasks_return_to_their_own_work(tmp_path, monkeypatch):
    from app.api import research_team_actions as actions, research_team_followup as follow

    path = tmp_path / "summary.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        packet = completed_pair(db)
        saved = summary.submit(db, "v", binding=packet["binding"], reply=answer(packet))
        decision = team_disposition.record_summary(db, "project", "v", saved)
        for item in packet["items"]:
            team_disposition.branch_resume(db, "project", "v", saved, expected_decision=decision["binding"],
                branch=item["task_id"], ref="catalog", value="Supplement for " + item["task_id"])

    @contextmanager
    def current(*args):
        with closing(sqlite3.connect(path)) as db, db:
            yield db, saved

    monkeypatch.setattr(actions, "_current", current)
    scope = dict(expected_version="v", expected_summary=saved["receipt"], expected_decision=decision["binding"])
    works = follow.next_work(tmp_path, "project", **scope)
    assert len(works) == 2
    seen = []

    def reviewer(role, ticket, work):
        assert role == "data"
        assert work["value"] == "Supplement for " + work["task_id"]
        expected = next(item for item in packet["items"] if item["task_id"] == work["task_id"])
        assert work["prior_work"] == expected["work_id"]
        seen.append(work["task_id"])
        return dict(outcome="revise", reason="Scope checked", ref="catalog")

    for work in works:
        follow.authorize_local(tmp_path, "project", **scope, ticket=work["ticket"])
        result = follow.advance(tmp_path, "project", **scope, ticket=work["ticket"], local_review=reviewer)
        assert result["state"] == "returned" and result["packet"]["role"] == "data"
        assert follow.advance(tmp_path, "project", **scope, ticket=work["ticket"], local_review=reviewer) == result
    assert set(seen) == {item["task_id"] for item in packet["items"]}
    assert len(seen) == 2
