from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
import sqlite3
from types import SimpleNamespace

from jsonschema import Draft202012Validator
import pytest

from app.api import research_metadata_cycle as cycle
from app.api.research_metadata_jobs import MetadataDependencyCycle, compile_jobs


Q = "Which observations have comparable labels?"
RAW = dict(initial_answer="Check the two catalogue issues.", minimum_delivery=Q, assignments=[
    dict(task_ref="first", role="data", goal="Check label semantics.",
         completion_criteria="Cite the dictionary and limitations.", refs=["dictionary"], depends_on=["second"]),
    dict(task_ref="second", role="data", goal="Check comparable labels.",
         completion_criteria="Explain comparability and unknowns.", refs=["dictionary"], depends_on=["first"])])
ARGS = dict(version="v1", receipt="original-receipt", question=Q, raw=RAW,
            materials={"dictionary":"private content", "other":"never project"})


def test_only_otherwise_valid_cycle_is_adjudicable():
    with pytest.raises(MetadataDependencyCycle):
        compile_jobs(Q, RAW, review_version="v1", allowed_refs=ARGS["materials"])
    for changes in (dict(depends_on=["first"]), dict(completion_criteria=" "),
                    dict(refs=["unknown"]), dict(refs=["dictionary","dictionary"]),
                    dict(depends_on=["second","second"])):
        raw = deepcopy(RAW)
        raw["assignments"][0].update(changes)
        with pytest.raises(ValueError) as exc:
            compile_jobs(Q, raw, review_version="v1", allowed_refs=ARGS["materials"])
        assert not isinstance(exc.value, MetadataDependencyCycle)
    raw = deepcopy(RAW)
    raw["assignments"][0]["depends_on"] = []
    compiled = compile_jobs(Q, raw, review_version="v1")
    assert compiled["assignments"][1]["depends_on"] == [compiled["assignments"][0]["task_id"]]
    with closing(sqlite3.connect(":memory:")) as db, pytest.raises(ValueError, match="no cycle"):
        cycle.claim(db, "p", **(ARGS | dict(raw=raw)))


@pytest.mark.parametrize("blocked",[True, False])
def test_one_claim_across_connections_and_bound_late_reply(tmp_path, blocked):
    path = tmp_path/"review.sqlite"
    def claim():
        with closing(sqlite3.connect(path)) as db, db:
            return cycle.claim(db, "p", **ARGS)
    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(lambda _:claim(), range(2)))
    issued, = [r for r in rows if r["packet"]]
    assert {r["state"] for r in rows} == {"claimed","await_reconciliation"}
    assert len({r["ticket"] for r in rows}) == 1
    assert "private content" not in str(issued["packet"]) and "never project" not in str(issued["packet"])
    reply = (dict(action="blocked", missing_premise="Need a date convention.") if blocked else
             dict(action="first_check", task_ref="first", reason="Can read the catalogue."))
    schema = Draft202012Validator(issued["packet"]["schema"])
    assert schema.is_valid(reply)
    with closing(sqlite3.connect(path)) as db, db:
        args = {k:ARGS[k] for k in ("version","receipt","materials")}
        args.update(ticket=issued["ticket"], reply=reply)
        for extra in (dict(ticket="foreign"), dict(materials={"dictionary":"changed"}),
                      dict(reply=dict(reply, refs=["other"])),dict(reply=dict(reply, delivery_ref="new")),
                      dict(reply=dict(action="first_check", task_ref="unassigned", reason="wrong"))):
            with pytest.raises(ValueError):
                cycle.receive(db,"p", **(args | extra))
        with pytest.raises(ValueError):
            cycle.claim(db, "p", **(ARGS | dict(question="new goal")))
        result = cycle.receive(db,"p", **args)
        assert result == cycle.receive(db,"p", **args)
        assert result["question"] == Q and not result["authorized_to_execute"]
        if blocked:
            assert result["first"] is None and result["pending"] == RAW["assignments"]
        else:
            assert result["first"] == dict(RAW["assignments"][0], depends_on=[])
            assert result["pending"] == [RAW["assignments"][1]]
        with pytest.raises(ValueError, match="conflicting"):
            cycle.receive(db, "p", **(args | dict(reply=dict(action="blocked", missing_premise="different"))))
    assert claim() == dict(state="resolved", ticket=issued["ticket"], packet=None, result=result)


@pytest.mark.parametrize("authorized", [False, True])
def test_resolve_preserves_whole_same_role_tasks_and_original_delivery(tmp_path, authorized):
    calls = []

    def send(ticket, packet):
        calls.append(ticket)
        return dict(action="first_check", task_ref="first", reason="This task can inspect the dictionary first.")

    provider = SimpleNamespace(adjudicate=send) if authorized else SimpleNamespace()
    first, state, reason = cycle.resolve(tmp_path / "review.sqlite", "p", "v1", Q,
                                         ARGS["materials"], RAW, provider)
    if not authorized:
        assert first is None and state == "cycle_blocked" and not calls
        assert "许可" in reason
        return
    assert state is None and reason is None and len(calls) == 1
    assert first["initial_answer"] == RAW["initial_answer"] and first["minimum_delivery"] == Q
    one, two = first["assignments"]
    assert one["role"] == two["role"] == "data" and one["task_id"] != two["task_id"]
    assert one["goal"] == RAW["assignments"][0]["goal"]
    assert one["completion_criteria"] == RAW["assignments"][0]["completion_criteria"]
    assert one["depends_on"] == [] and two["depends_on"] == [one["task_id"]]
    assert cycle.resolve(tmp_path / "review.sqlite", "p", "v1", Q,
                         ARGS["materials"], RAW, provider) == (first, None, None)
    assert len(calls) == 1


def test_unknown_cycle_transport_waits_for_original_ticket_without_resending(tmp_path):
    calls = []

    def send(ticket, packet):
        calls.append(ticket)
        raise TimeoutError("Transport status is unknown.")

    provider = SimpleNamespace(adjudicate=send, known_cycle=lambda ticket: None)
    args = (tmp_path / "review.sqlite", "p", "v1", Q, ARGS["materials"], RAW, provider)
    with pytest.raises(TimeoutError):
        cycle.resolve(*args)
    for _ in range(2):
        result, state, reason = cycle.resolve(*args)
        assert result is None and state == "cycle_pending"
    assert len(calls) == 1


def test_unresolved_second_cycle_prevents_dispatch_after_first_task_selection(tmp_path):
    raw = deepcopy(RAW)
    raw["assignments"] += [
        dict(raw["assignments"][0], task_ref="third", depends_on=["fourth"]),
        dict(raw["assignments"][1], task_ref="fourth", depends_on=["third"])]
    provider = SimpleNamespace(adjudicate=lambda *args: dict(
        action="first_check", task_ref="first", reason="The first task can proceed without its predecessor."))
    compiled, state, reason = cycle.resolve(tmp_path / "review.sqlite", "p", "v1", Q,
                                           ARGS["materials"], raw, provider)
    assert compiled is None and state == "cycle_blocked" and "循环依赖" in reason


def test_explicit_presend_denial_is_recorded_without_retry(tmp_path):
    calls = []

    def denied(ticket, packet):
        calls.append(ticket)
        raise cycle.CycleNotReleased("No release for this adjudication.")

    args = (tmp_path / "review.sqlite", "p", "v1", Q, ARGS["materials"], RAW,
            SimpleNamespace(adjudicate=denied))
    first = cycle.resolve(*args)
    assert first[0] is None and first[1] == "cycle_blocked"
    assert cycle.resolve(*args) == first and len(calls) == 1
