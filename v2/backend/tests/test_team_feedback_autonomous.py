from contextlib import closing
import getpass
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

import pytest

from app.api import research_feedback_transport as transport, research_team_worker as worker
from app.research_lab import team_dispatch as dispatch, team_workspace as workspace
from app.research_lab.planning import canonical
from test_research_lab_chain_budget import desc
from test_research_lab_dialogue_u2 import ROUTE
from test_team_dispatch import sample_reply
from test_team_feedback_worker import setup


def run_repair_process(root, scope, initial):
    calls = []

    def fixed(stage, route, packet, output):
        calls.append(stage)
        body = json.loads(packet[1]["content"])
        if stage == "adjudication":
            if initial:
                assert "rejection_errors" not in body
            else:
                assert body["rejected_reply"]["evidence_ref"] == "catalog.dataset"
            answer = dict(evidence_ref="catalog.dataset" if initial else "dataset", reason="New catalogue to review")
        elif stage == "specialist":
            answer = sample_reply("data", "dataset")
        else:
            answer = dict(outcome="resolved", reason="Only the affected catalogue issue was reviewed")
        return dict(content=canonical(answer), finish_reason="stop",
                    usage=dict(prompt_tokens=15, completion_tokens=5))

    def forbidden(*args, **kwargs):
        raise AssertionError("external transport forbidden")

    worker.team_provider = forbidden
    pump = transport.FeedbackContinuation(scope=scope, issue="citation", role="data", route=ROUTE,
                                          approved_by=getpass.getuser(), simulate=fixed)
    if initial:
        assert worker.consume_one(root, fixed_feedback_transport=pump)
    else:
        for _ in range(8):
            if not worker.consume_one(root, fixed_feedback_transport=pump):
                break
        assert not worker.consume_one(root, fixed_feedback_transport=pump)
    print(canonical(calls))


@pytest.mark.parametrize("setup", [4], indirect=True)
def test_correction_resumes_from_durable_rejection_in_new_process(setup):
    path, version, manager, chain, _ = setup
    root = path.parent
    project = manager.read(chain)["root_project"]
    worker.enqueue(root, project, version, lambda **_: SimpleNamespace(chain=chain))
    with closing(worker._queue(root, "rw")) as db, db:
        db.execute("UPDATE jobs SET state='needs_reconciliation'")
    with closing(sqlite3.connect(path)) as db, db:
        state = dispatch.status(db, version)
        event = dispatch.feedback(db, version, "data", expected_head=state["head"],
            binding=state["tasks"]["data"]["binding"], issue="citation", kind="progress",
            note="Review the new catalogue")
        book = workspace.view(db, state["notebook"])
        workspace.correct_source(db, state["notebook"], parent=book["head"], ref="dataset",
                                 value="Verified updated catalogue", reason="Rechecked version")
    scope = dict(project=project, version=version, chain_id=chain, round_number=1)
    code = ("import json,sys; from pathlib import Path; sys.path[:0]=['.', 'tests']; "
            "from test_team_feedback_autonomous import run_repair_process; "
            "run_repair_process(Path(sys.argv[1]),json.loads(sys.argv[2]),sys.argv[3]=='first')")
    backend = Path(__file__).resolve().parents[1]

    def run(phase):
        result = subprocess.run([sys.executable, "-B", "-c", code, str(root), canonical(scope), phase],
                                cwd=backend, capture_output=True, text=True, timeout=40)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout.strip().splitlines()[-1])

    assert run("first") == ["adjudication"]
    assert manager.read(chain)["usage"]["model_calls"] == 1
    from app.api import research_feedback_receipts
    rejection = research_feedback_receipts.rejection(root, scope | dict(role="data", feedback=event["identity"]),
                                                      "adjudication")
    assert rejection["sender_role"] == "lead"
    assert run("second") == ["adjudication", "specialist", "review"]
    assert run("second") == []
    assert manager.read(chain)["usage"]["model_calls"] == 4
    with closing(sqlite3.connect(path)) as db:
        assert dispatch.status(db, version)["tasks"]["method"]["state"] == "ready"


@pytest.mark.parametrize("case", ["verified", "declined", "unchanged"])
@pytest.mark.parametrize("setup", [4], indirect=True)
def test_worker_drives_bound_fixed_continuation(setup, monkeypatch, case):
    has_evidence = case == "verified"
    path, version, manager, chain, _ = setup
    root = path.parent
    project = manager.read(chain)["root_project"]
    worker.enqueue(root, project, version, lambda **_: SimpleNamespace(chain=chain))
    with closing(worker._queue(root, "rw")) as db, db:
        db.execute("UPDATE jobs SET state='needs_reconciliation'")
    with closing(sqlite3.connect(path)) as db, db:
        state = dispatch.status(db, version)
        dispatch.feedback(db, version, "data", expected_head=state["head"], binding=state["tasks"]["data"]["binding"],
            issue="citation", kind="progress", note="Determine whether new evidence supports a new assignment")
        independent = dispatch.dispatch(db, version, "display")
        dispatch.collect(db, version, "display", binding=independent["binding"], reply=sample_reply("display","dataset"))
        if has_evidence:
            book = workspace.view(db, state["notebook"])
            workspace.correct_source(db, state["notebook"], parent=book["head"], ref="dataset",
                value="Verified synthetic catalogue correction", reason="Checked replacement")
    calls = []
    def fixed(stage, route, packet, output):
        calls.append(stage)
        assert route == ROUTE
        if stage != "specialist":
            assert "JSON object" in packet[0]["content"]
        answer = {
            "adjudication": dict(evidence_ref=None if case == "declined" else "dataset",
                                 reason="New catalogue to review" if has_evidence else "No new verified evidence"),
            "specialist": sample_reply("data", "dataset"),
            "review": dict(outcome="resolved", reason="Only the affected catalogue issue was reviewed"),
        }[stage]
        return dict(content=canonical(answer),finish_reason="stop",usage=dict(prompt_tokens=15,completion_tokens=5))
    monkeypatch.setattr(worker, "team_provider", lambda *a, **kw: pytest.fail("online provider"))
    pump = transport.FeedbackContinuation(scope=dict(project=project, version=version, chain_id=chain,
        round_number=1), issue="citation", role="data", route=ROUTE, approved_by=getpass.getuser(), simulate=fixed)
    for _ in range(8):
        if not worker.consume_one(root, fixed_feedback_transport=pump):
            break
    assert not worker.consume_one(root, fixed_feedback_transport=pump)
    with closing(sqlite3.connect(path)) as db:
        state = dispatch.status(db, version)
    assert state["tasks"]["display"]["binding"] == independent["binding"]
    if has_evidence:
        assert calls == ["adjudication","specialist","review"]
        assert state["tasks"]["data"]["feedback_review"]["outcome"] == "resolved"
        assert state["tasks"]["method"]["state"] == "ready"
    else:
        assert calls == ["adjudication"]
        stop = state["tasks"]["data"]["feedback_stop"]["reason"]
        assert stop == ("No new verified evidence" if case == "declined" else
                        "No verified new evidence supports redispatch.")
        assert state["tasks"]["method"]["state"] == "blocked"
    assert manager.read(chain)["usage"]["model_calls"] == len(calls)
