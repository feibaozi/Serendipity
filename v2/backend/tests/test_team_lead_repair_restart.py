"""Resume paid lead work in a new application process, without a client repost."""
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
from app.research_lab import team_dispatch, team_rejection
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_task_progress_api import completed, create_progress_project, enqueue


def child(root, project, boundary, phase):
    root = Path(root)
    getpass.getuser = lambda: "fixture-owner"
    api.WORKSPACE_ROOT = root
    api.configured_route = worker.configured_route = transport.model_channel.configured_route = lambda: ROUTE
    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        with (root / "lead-pids.jsonl").open("a", encoding="utf-8") as file:
            print(json.dumps([os.getpid(), slot]), file=file)
        if slot in ("lead", "repair_lead"):
            raw = dict(initial_answer="先核口径。", minimum_delivery="目录及其限制。",
                       assignments=[dict(task_ref="scope", role="data", goal="核对目录。",
                       completion_criteria="列明依据和未知。", depends_on=[],
                       refs=["dataset" if slot == "repair_lead" else "private-invalid"])])
        elif slot == "data":
            raw = sample_reply("data", "dataset")
        else:
            assert slot == "summary"
            raw = answer(json.loads(messages[1]["content"])["evidence"], "wait_material")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=None)
    transport.model_channel.send_once = send
    if phase == "first":
        def crash(*args, **kwargs):
            os._exit(63)
        if boundary == "original_returned":
            worker.review.compile_jobs = crash
        else:
            # The repair has passed validation. Its acceptance is still in the
            # same uncommitted transaction as the specialist dispatch.
            team_dispatch.start = crash
    app = create_app()
    async def run():
        async with app.router.lifespan_context(app):
            await completed(root, project)
    asyncio.run(run())


@pytest.mark.parametrize("boundary", ["original_returned", "repair_before_dispatch"])
def test_restart_after_paid_lead_or_uncommitted_repair(env, boundary):
    root = env.ws.root
    project = create_progress_project(env, "银行与科技盘中联动：先核目录与限制。")
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    asyncio.run(enqueue(app, project))
    def launch(phase):
        return subprocess.run([sys.executable, "-B", "-c",
            "import sys;sys.path.insert(0,'tests');from test_team_lead_repair_restart import child;child(*sys.argv[1:])",
            str(root), project, boundary, phase], cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=45)
    first = launch("first")
    assert first.returncode == 63, first.stderr.decode(errors="replace")
    before = worker.review.panel(root, project, None)
    assert not before["tasks"]
    if boundary == "repair_before_dispatch":
        assert before["lead_repair"]["status"] == "claimed"
    else:
        assert before["lead_repair"] is None
    expected = 2 if boundary == "repair_before_dispatch" else 1
    with env.ws.connection() as db:
        originals = dict(db.execute("SELECT request_key,result FROM model_receipts"))
    assert len(originals) == expected and all(json.loads(raw)["status"] == "returned" for raw in originals.values())
    second = launch("second")
    assert second.returncode == 0, second.stderr.decode(errors="replace")
    entries = [json.loads(line) for line in (root / "lead-pids.jsonl").read_text().splitlines()]
    assert [slot for pid, slot in entries] == ["lead", "repair_lead", "data", "summary"]
    assert entries[0][0] != entries[-1][0]
    after = worker.review.panel(root, project, None)
    assert after["lead_repair"]["status"] == "accepted" and after["lead_repair"]["attempts"] == 1
    task, = after["tasks"]
    question, materials, version, path = worker.review.context(root, project)
    with closing(sqlite3.connect(path)) as journal:
        binding = seal(worker.review.lead_request(question, materials, version))
        family = team_rejection.replay(journal, version, "lead", binding)
    with env.ws.connection() as db:
        paid = dict(db.execute("SELECT request_key,result FROM model_receipts"))
        assert len(paid) == 4 and all(paid[ticket] == raw for ticket, raw in originals.items())
        raw = json.loads(json.loads(paid[family["claim_ticket"]])["content"])
    assert task["task_id"] == seal([after["review_version"], seal(raw), "scope"])
    assert after["summary"]["next_step"] == "wait_material"
