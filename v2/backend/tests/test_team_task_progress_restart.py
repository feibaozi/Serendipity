"""Kill a real application process at a durable progress or unknown-send boundary."""
import asyncio
from contextlib import closing
import getpass
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_dispatch
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_task_progress_api import (
    ProgressWire, checkpoints, completed, create_progress_project, enqueue, read_calls,
)


def child_main(root, project, question, boundary, phase):
    root = Path(root)
    getpass.getuser = lambda: "fixture-owner"
    api.WORKSPACE_ROOT = root
    api.configured_route = lambda: ROUTE
    worker.configured_route = lambda: ROUTE
    transport.model_channel.configured_route = lambda: ROUTE
    wire = ProgressWire(root, {question: "wait" if boundary == "wait" else "continue"})

    def send(route, messages, output, *, before_send, build_messages):
        result = wire(route, messages, output, before_send=before_send, build_messages=build_messages)
        if phase == "first" and boundary == "unknown" and build_messages.__self__.purpose == "precompute_team:data":
            os._exit(38)
        return result

    transport.model_channel.send_once = send
    if phase == "first" and boundary != "unknown":
        original = team_dispatch.checkpoint

        def checkpoint(db, *args, **kwargs):
            result = original(db, *args, **kwargs)
            db.commit()
            os._exit(37)

        team_dispatch.checkpoint = checkpoint
    app = create_app()

    async def run():
        async with app.router.lifespan_context(app):
            if phase == "second" and boundary in ("wait", "unknown"):
                # Give the normal scheduler more than one tick to discover the same persisted job.
                await asyncio.sleep(1.5)
                assert len(read_calls(root)) == 2
                return
            await completed(root, project)
            if phase == "first":
                raise AssertionError("the requested persisted crash boundary was not reached")

    asyncio.run(run())


@pytest.mark.parametrize("boundary", ["continue", "wait", "unknown"])
def test_application_restart_preserves_progress_or_original_unknown_ticket(env, boundary):
    question = "银行与科技盘中联动：持久核对目录口径。"
    project = create_progress_project(env, question)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    asyncio.run(enqueue(app, project))
    root = env.ws.root
    code = ("import sys;sys.path.insert(0,'tests');from test_team_task_progress_restart import child_main;"
            "child_main(*sys.argv[1:])")

    def run(phase):
        return subprocess.run([sys.executable, "-B", "-c", code, str(root), project, question, boundary, phase],
                              cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=45)

    first = run("first")
    assert first.returncode == (38 if boundary == "unknown" else 37), first.stderr.decode(errors="replace")
    assert [row["slot"] for row in read_calls(root)] == ["lead", "data"]
    with env.ws.connection() as db:
        original_tickets = {row[0] for row in db.execute("SELECT request_key FROM model_receipts")}
    assert len(original_tickets) == 2
    if boundary != "unknown":
        assert len(checkpoints(root, project)) == 1
    second = run("second")
    assert second.returncode == 0, second.stderr.decode(errors="replace")
    calls = read_calls(root)
    with env.ws.connection() as db:
        receipts = [(row[0], json.loads(row[1])) for row in db.execute("SELECT request_key,result FROM model_receipts")]
    assert original_tickets <= {ticket for ticket, _ in receipts}
    if boundary == "continue":
        assert [row["slot"] for row in calls] == ["lead", "data", "data", "summary"]
        job, = worker.jobs(root, project)
        assert job.state == "completed" and job.decision["action"] == "wait_material"
        assert len(receipts) == 4 and len(checkpoints(root, project)) == 1
    elif boundary == "wait":
        assert [row["slot"] for row in calls] == ["lead", "data"]
        _, _, version, journal = worker.review.context(root, project)
        with closing(sqlite3.connect(journal)) as db:
            task, = team_dispatch.status(db, version)["tasks"].values()
        assert task["state"] == "waiting_input"
    else:
        assert [row["slot"] for row in calls] == ["lead", "data"]
        assert sum(result["status"] == "unknown" for _, result in receipts) == 1
        job, = worker.jobs(root, project)
        assert job.state == "needs_reconciliation"
    assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0
