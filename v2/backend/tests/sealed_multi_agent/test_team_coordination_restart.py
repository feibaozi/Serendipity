"""Exit real application processes on the coordination receipt boundaries."""
import asyncio
from contextlib import closing
import getpass
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Event, Lock
from time import monotonic

import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import specialist_rounds, team_coordination, team_dispatch
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_task_progress_api import create_progress_project, enqueue, read_calls


def snapshot(root, project):
    _, _, version, journal = worker.review.context(root, project)
    with closing(sqlite3.connect(journal)) as db:
        state = team_dispatch.status(db, version)
        case_id, = state["coordinations"]
        record = team_coordination.replay(db, version, case_id)
        history = specialist_rounds.history(db, team_coordination._subject(version, case_id))
    return version, state, record, history


def child_main(root, project, companion, question, boundary, phase):
    """Use the same subprocess setup and normal queue as task_progress_restart."""
    root = Path(root)
    getpass.getuser = lambda: "fixture-owner"
    api.WORKSPACE_ROOT = root
    api.configured_route = lambda: ROUTE
    worker.configured_route = lambda: ROUTE
    transport.model_channel.configured_route = lambda: ROUTE
    committed, trace_lock = Event(), Lock()
    reads = []
    collect = team_dispatch.collect

    def observe_collect(db, version, task_id, **kwargs):
        result = collect(db, version, task_id, **kwargs)
        if result["tasks"][task_id]["role"] == "custodian":
            assert result["tasks"][task_id]["state"] == "returned"
            committed.set()
        return result

    team_dispatch.collect = observe_collect

    def boundary_receipt(packet, expected):
        version, _, record, _ = snapshot(root, project)
        ticket = transport.coordination_ticket(project, version, packet)
        assert record["status"] == "claimed" and record["claim"] == packet
        with closing(sqlite3.connect(root / "metadata.sqlite")) as db:
            row, = db.execute("SELECT result FROM model_receipts WHERE request_key=?", (ticket,)).fetchone()
        result = json.loads(row)
        assert result["status"] == expected
        evidence = dict(pid=os.getpid(), boundary=boundary, ticket=ticket, status=expected,
                        claim_binding=packet["binding"], requester=packet["requester"])
        (root / "coordination-restart-boundary.json").write_text(json.dumps(evidence), encoding="utf-8")

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        original_question = body["evidence"]["question"] if slot == "summary" else body["question"]
        main = original_question == question
        with trace_lock:
            previous = [row for row in read_calls(root) if row["question"] == original_question and row["slot"] == "data"]
            with (root / "progress-wire.jsonl").open("a", encoding="utf-8") as trace:
                trace.write(json.dumps(dict(slot=slot, question=original_question, pid=os.getpid()), ensure_ascii=False) + "\n")
        if slot == "lead":
            jobs = [("owner", "data"), ("archive", "custodian")] if main else [("archive", "custodian")]
            raw = dict(initial_answer="先独立核对目录与留存。", minimum_delivery="目录依据、留存边界及未决项。",
                assignments=[dict(task_ref=ref, role=role, goal="核" + ref + "边界。",
                    completion_criteria="保留依据和未知。", refs=["dataset"], depends_on=[]) for ref, role in jobs])
        elif slot == "data":
            task = json.loads(json.loads(body["minimum_delivery"])["assignment"])
            if not previous:
                target, = [item for item in task["team_tasks"] if item["role"] == "custodian"]
                raw = dict(coordination_request=dict(kind="dependency", requirement="解释前需明确材料留存边界。",
                    impact="当前解释等待，留存任务独立继续。", related_task_ids=[target["task_id"]], refs=["dataset"]))
            else:
                pending, = task["pending_team_replies"].values()
                assert pending["role"] == "custodian" and pending["work_id"]
                raw = sample_reply("data", "dataset")
        elif slot == "custodian":
            raw = sample_reply("custodian", "dataset")
        elif slot == "coordination":
            assert phase == "first", "the original coordination ticket was sent again after process restart"
            assert committed.wait(10), "independent stage did not commit before the crash boundary"
            version, _, record, _ = snapshot(root, project)
            claim = record["claim"]
            if boundary == "unknown":
                boundary_receipt(claim, "unknown")
                os._exit(48)
            owner = claim["requester"]["task_id"]
            target, = claim["request"]["related_task_ids"]
            raw = dict(action="revise_dependencies", reason="解释依赖确切留存工作，保留已交独立部分。",
                dependencies=[dict(task_id=owner, depends_on=[target])], task_order=[], stopped_task_ids=[])
        else:
            assert slot == "summary"
            raw = answer(body["evidence"], "wait_material")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    transport.model_channel.send_once = send
    if phase == "first" and boundary == "returned":
        def stop_before_intake(db, root, selected, version, packet, raw):
            assert selected == project
            boundary_receipt(packet, "returned")
            os._exit(47)

        worker.review._receive_coordination = stop_before_intake
    known = transport._Provider.known_coordination

    def observe_read(provider, packet, ticket):
        raw = known(provider, packet, ticket)
        if provider.project == project and provider.route is None:
            reads.append(dict(ticket=ticket, returned=raw is not None))
        return raw

    transport._Provider.known_coordination = observe_read
    app = create_app()

    async def wait_for(check, label):
        deadline = monotonic() + 25
        while monotonic() < deadline:
            if check():
                return
            await asyncio.sleep(.025)
        raise AssertionError((label, read_calls(root), reads, [job.model_dump() for job in worker.jobs(root, project)]))

    def finished(selected):
        job, = worker.jobs(root, selected)
        return job.state == "completed"

    async def run():
        async with app.router.lifespan_context(app):
            if phase == "first":
                await wait_for(lambda: finished(project), "the requested process exit boundary was not reached")
                raise AssertionError("first application completed without its requested crash")
            if boundary == "returned":
                await wait_for(lambda: finished(project), "paid coordination restoration did not finish")
                assert any(read["returned"] for read in reads)
            else:
                await wait_for(lambda: finished(companion) and len(reads) >= 2,
                               "unknown original blocked independent work or was not polled")
                assert all(not read["returned"] for read in reads)
            version, state, record, history = snapshot(root, project)
            (root / "coordination-restart-audit.json").write_text(json.dumps(dict(
                pid=os.getpid(), reads=reads, state=record["status"],
                applied=sum(row["event"]["op"] == "applied" for row in history))), encoding="utf-8")

    asyncio.run(run())


@pytest.mark.parametrize("boundary", ["returned", "unknown"])
def test_real_process_restart_preserves_coordination_original_receipt(env, boundary):
    question = "银行与科技盘中联动：重启后接回目录解释与材料留存协作。"
    project = create_progress_project(env, question)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    asyncio.run(enqueue(app, project))
    root = env.ws.root
    code = ("import sys;sys.path.insert(0,'tests');from test_team_coordination_restart import child_main;"
            "child_main(*sys.argv[1:])")

    def run(phase, companion=""):
        return subprocess.run([sys.executable, "-B", "-c", code, str(root), project, companion, question, boundary, phase],
                              cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=45)

    first = run("first")
    assert first.returncode == (47 if boundary == "returned" else 48), first.stderr.decode(errors="replace")
    before = json.loads((root / "coordination-restart-boundary.json").read_text(encoding="utf-8"))
    _, state, record, history = snapshot(root, project)
    assert record["status"] == "claimed" and record["raw"] is None
    assert [row["event"]["op"] for row in history] == ["claim"]
    assert state["tasks"][record["request"]["task_id"]]["state"] == "awaiting_coordination"
    assert any(task["role"] == "custodian" and task["state"] == "returned" for task in state["tasks"].values())
    with env.ws.connection() as db:
        original_tickets = {row[0] for row in db.execute("SELECT request_key FROM model_receipts")}
    companion = ""
    if boundary == "unknown":
        companion = create_progress_project(env, "早段净买：独立课题核对登记资料的留存范围。")
        asyncio.run(enqueue(app, companion))
    second = run("second", companion)
    assert second.returncode == 0, second.stderr.decode(errors="replace")
    audit = json.loads((root / "coordination-restart-audit.json").read_text(encoding="utf-8"))
    assert audit["pid"] != before["pid"]
    assert {read["ticket"] for read in audit["reads"]} == {before["ticket"]}
    _, state, record, history = snapshot(root, project)
    main_calls = [row["slot"] for row in read_calls(root) if row["question"] == question]
    assert main_calls.count("coordination") == main_calls.count("lead") == main_calls.count("custodian") == 1
    with env.ws.connection() as db:
        receipts = [(row[0], json.loads(row[1])) for row in db.execute("SELECT request_key,result FROM model_receipts")]
    assert original_tickets <= {ticket for ticket, _ in receipts}
    result, = [result for ticket, result in receipts if ticket == before["ticket"]]
    assert len(receipts) == len({ticket for ticket, _ in receipts}) == len(read_calls(root))
    if boundary == "returned":
        assert result["status"] == "returned" and record["status"] == "applied" and audit["applied"] == 1
        assert main_calls.count("data") == 2 and main_calls.count("summary") == 1
        assert all(task["state"] == "returned" for task in state["tasks"].values())
        job, = worker.jobs(root, project)
        assert job.state == "completed"
    else:
        assert result["status"] == "unknown" and record["status"] == "claimed" and audit["applied"] == 0
        assert main_calls.count("data") == 1 and "summary" not in main_calls
        assert state["tasks"][record["request"]["task_id"]]["state"] == "awaiting_coordination"
        job, = worker.jobs(root, project)
        assert job.state == "needs_reconciliation"
        other, = worker.jobs(root, companion)
        assert other.state == "completed"
    assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0
