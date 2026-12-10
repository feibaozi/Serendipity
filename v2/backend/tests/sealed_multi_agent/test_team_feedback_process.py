from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from types import SimpleNamespace

from app.api import research_feedback_receipts as receipts, research_team_worker as worker
from app.research_lab import team_dispatch as dispatch
from test_team_dispatch import sample_reply
from test_team_feedback_worker import setup
from test_research_lab_chain_budget import desc


def run_child(root, marker):
    def forbidden(*args, **kwargs):
        raise AssertionError("external transport forbidden")
    worker.team_provider = forbidden
    marker.touch()
    stop = SimpleNamespace(is_set=lambda: not marker.exists(), wait=time.sleep)
    worker.run_team_worker(root, SimpleNamespace(), stop)


@contextmanager
def service(root):
    marker = root / "feedback-test-ready"
    backend = Path(__file__).resolve().parents[1]
    script = ("import sys; sys.path[:0]=['.', 'tests']; "
              "from test_team_feedback_process import run_child, Path; "
              "run_child(Path(sys.argv[1]), Path(sys.argv[2]))")
    with subprocess.Popen([sys.executable, "-B", "-c", script, str(root), str(marker)],
                          cwd=backend, stdin=subprocess.DEVNULL) as child:
        try:
            deadline = time.monotonic() + 15
            while not marker.exists() and child.poll() is None and time.monotonic() < deadline:
                time.sleep(.05)
            assert marker.exists(), "isolated service did not start"
            yield child.pid
        finally:
            marker.unlink(missing_ok=True)
            try:
                assert child.wait(timeout=10) == 0
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                raise


def test_persistent_late_feedback_survives_service_restart(setup):
    path, version, manager, chain, _ = setup
    root = path.parent
    project = manager.read(chain)["root_project"]
    worker.enqueue(root, project, version, lambda **_: SimpleNamespace(chain=chain))
    with closing(worker._queue(root, "rw")) as db, db:
        db.execute("UPDATE jobs SET state='needs_reconciliation'")
    with closing(sqlite3.connect(path)) as db, db:
        current = dispatch.status(db, version)
        event = dispatch.feedback(db, version, "data", expected_head=current["head"],
            binding=current["tasks"]["data"]["binding"], issue="citation", kind="format",
            note="Use registered dataset")
        independent = dispatch.dispatch(db, version, "display")
        dispatch.collect(db, version, "display", binding=independent["binding"],
                         reply=sample_reply("display", "dataset"))
    scope = dict(project=project, version=version, chain_id=chain, round_number=1,
                 role="data", feedback=event["identity"])
    permit = dict(mode="simulation", reserve_tokens=25, reserve_cost_micros=10)

    def state():
        with closing(sqlite3.connect(path)) as db:
            return dispatch.status(db, version)

    def until(predicate):
        end = time.monotonic() + 12
        while time.monotonic() < end:
            if predicate():
                return
            time.sleep(.05)
        raise AssertionError("background worker did not progress")

    with service(root) as first_pid:
        assert not worker.consume_one(root)  # No durable permit.
        assert state()["tasks"]["data"]["state"] == "ready"
        receipts.record(root, scope, "permit", permit)
        until(lambda: state()["tasks"]["data"]["state"] == "dispatched")
    claim = state()["tasks"]["data"]
    key = scope | {k: claim[k] for k in ("revision", "binding")}
    reply = dict(binding=claim["binding"], reply=sample_reply("data", "dataset"))
    saved = receipts.record(root, key, "specialist", reply)
    assert saved == receipts.record(root, key, "specialist", reply)
    assert state()["tasks"]["data"]["state"] == "dispatched"
    with service(root) as second_pid:
        assert second_pid != first_pid
        until(lambda: state()["tasks"]["data"]["state"] == "returned")
        task = state()["tasks"]["data"]
        assert state()["tasks"]["method"]["state"] == "waiting"
        lead = {k: task[k] for k in ("revision", "binding", "work_id")} | dict(
            issue="citation", outcome="resolved", reason="Bound citation corrected")
        receipts.record(root, key | dict(work_id=task["work_id"]), "review", lead)
        until(lambda: state()["tasks"]["method"]["state"] == "ready")
        assert receipts.record(root, key, "specialist", reply) == saved
    with closing(sqlite3.connect(path)) as db:
        events = [row["event"] for row in dispatch._history(db, version)]
        assert sum(e["op"] == "dispatch" and e["role"] == "data" for e in events) == 2
        assert sum(e["op"] == "feedback_review" for e in events) == 1
    assert state()["tasks"]["display"]["binding"] == independent["binding"]
    assert manager.read(chain)["usage"]["model_calls"] == 0


def test_durable_permit_does_not_bypass_budget(setup):
    path, version, manager, chain, _ = setup
    root = path.parent
    project = manager.read(chain)["root_project"]
    worker.enqueue(root, project, version, lambda **_: SimpleNamespace(chain=chain))
    with closing(worker._queue(root, "rw")) as db, db:
        db.execute("UPDATE jobs SET state='needs_reconciliation'")
    with closing(sqlite3.connect(path)) as db, db:
        state = dispatch.status(db, version)
        event = dispatch.feedback(db, version, "data", expected_head=state["head"],
            binding=state["tasks"]["data"]["binding"], issue="citation", kind="format", note="Correct citation")
    scope = dict(project=project, version=version, chain_id=chain, round_number=1,
                 role="data", feedback=event["identity"])
    receipts.record(root, scope, "permit", dict(mode="simulation", reserve_tokens=20001, reserve_cost_micros=0))
    with service(root):
        assert not worker.consume_one(root)
    with closing(sqlite3.connect(path)) as db:
        assert dispatch.status(db, version)["tasks"]["data"]["state"] == "ready"
    assert manager.read(chain)["usage"]["model_calls"] == 0
