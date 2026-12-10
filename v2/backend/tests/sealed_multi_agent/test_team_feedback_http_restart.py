from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from types import SimpleNamespace
from urllib.request import ProxyHandler, build_opener

from app.api import research_feedback_receipts as receipts, research_team_worker as worker
from app.research_lab import team_dispatch as dispatch
from test_research_lab_chain_budget import desc
from test_team_dispatch import sample_reply
from test_team_feedback_worker import setup


def eventually(check, child=None):
    end = time.monotonic() + 20
    while time.monotonic() < end:
        if child and child.poll() is not None:
            raise AssertionError(f"isolated HTTP service exited: {child.returncode}")
        if check():
            return
        time.sleep(.05)
    raise AssertionError("isolated HTTP service did not reach the expected state")


def serve(root, marker, stop):
    import asyncio
    import socket
    import uvicorn
    from app.api import research_lab
    from app.main import create_app

    def forbidden(*args, **kwargs):
        raise AssertionError("online role transport forbidden")

    research_lab.WORKSPACE_ROOT = root
    worker.team_provider = forbidden
    app = create_app()
    assert not hasattr(app.state, "local_team_feedback_inbox")

    async def run():
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            server = uvicorn.Server(uvicorn.Config(app, lifespan="on", log_level="warning"))
            task = asyncio.create_task(server.serve(sockets=[listener]))
            while not server.started and not task.done() and not stop.exists():
                await asyncio.sleep(.05)
            if server.started:
                marker.write_text(str(listener.getsockname()[1]), encoding="ascii")
            while not task.done() and not stop.exists():
                await asyncio.sleep(.05)
            server.should_exit = True
            await task

    asyncio.run(run())


@contextmanager
def http_service(root, label):
    marker, stop = (root / f"http-{label}.{suffix}" for suffix in ("port", "stop"))
    backend = Path(__file__).resolve().parents[1]
    script = ("import sys; sys.path[:0]=['.', 'tests']; "
              "from test_team_feedback_http_restart import serve, Path; "
              "serve(*map(Path, sys.argv[1:]))")
    env = os.environ.copy()
    env.pop("RESEARCH_TEAM_LOCAL_OLLAMA", None)
    opener = build_opener(ProxyHandler({}))
    with subprocess.Popen([sys.executable, "-B", "-c", script, str(root), str(marker), str(stop)],
                          cwd=backend, env=env, stdin=subprocess.DEVNULL) as child:
        try:
            eventually(lambda: marker.exists() and marker.stat().st_size > 0, child)
            port = int(marker.read_text(encoding="ascii"))
            with opener.open(f"http://127.0.0.1:{port}/api/v2/health", timeout=4) as response:
                assert response.status == 200 and json.load(response)["service"] == "serendipity-v2-api"
            yield child.pid
        finally:
            stop.touch()
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                raise
            finally:
                marker.unlink(missing_ok=True)
                stop.unlink(missing_ok=True)
        assert child.returncode == 0


def test_v2_lifespan_loads_persistent_feedback_after_http_restart(setup):
    path, version, manager, chain, _ = setup
    root = path.parent
    project = manager.read(chain)["root_project"]
    worker.enqueue(root, project, version, lambda **_: SimpleNamespace(chain=chain))
    with closing(worker._queue(root, "rw")) as db, db:
        db.execute("UPDATE jobs SET state='needs_reconciliation'")
    with closing(sqlite3.connect(path)) as db, db:
        state = dispatch.status(db, version)
        event = dispatch.feedback(db, version, "data", expected_head=state["head"],
            binding=state["tasks"]["data"]["binding"], issue="citation", kind="format", note="Use the bound citation")
        independent = dispatch.dispatch(db, version, "display")
        dispatch.collect(db, version, "display", binding=independent["binding"],
                         reply=sample_reply("display", "dataset"))

    def tasks():
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            return dispatch.status(db, version)["tasks"]

    scope = dict(project=project, version=version, chain_id=chain, round_number=1,
                 role="data", feedback=event["identity"])
    before = tasks()["display"]
    receipts.record(root, scope, "permit", dict(mode="simulation", reserve_tokens=25, reserve_cost_micros=10))
    with http_service(root, "first") as first:
        eventually(lambda: tasks()["data"]["state"] == "dispatched")
    claim = tasks()["data"]
    key = scope | {k: claim[k] for k in ("revision", "binding")}
    receipts.record(root, key, "specialist", dict(binding=claim["binding"], reply=sample_reply("data", "dataset")))
    assert tasks()["data"]["state"] == "dispatched"
    with http_service(root, "second") as second:
        assert first != second
        eventually(lambda: tasks()["data"]["state"] == "returned")
        persisted = tasks()
        assert persisted["data"]["binding"] == claim["binding"]
        assert persisted["method"]["state"] == "waiting" and persisted["display"] == before
    assert manager.read(chain)["usage"]["model_calls"] == 0
