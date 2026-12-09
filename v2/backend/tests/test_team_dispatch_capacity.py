"""Ready work is claimed when a task execution slot is actually available."""
from contextlib import closing
import getpass
import json
import sqlite3
from threading import Event, Lock, Thread

from app.api import research_role_transport as transport, research_team_worker as worker
from app.research_lab import team_dispatch as dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_ready_tasks_are_not_preclaimed_in_an_executor_backlog(env, monkeypatch):
    root = env.ws.root
    project = env.f.create("银行与科技盘中联动：分项核查目录边界。", env.d["dataset_id"])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="7" * 64)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    entered, release, mutex = Event(), Event(), Lock()
    calls = []

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        with mutex:
            calls.append(slot)
            if calls.count("data") == 4:
                entered.set()
        if slot == "lead":
            raw = dict(initial_answer="逐项核查已有目录。", minimum_delivery="六项可核边界。", assignments=[
                dict(task_ref=f"check-{index}", role="data", goal=f"核查目录边界事项{index}。",
                     completion_criteria="保留依据和未知。", refs=["dataset"], depends_on=[])
                for index in range(6)])
        elif slot == "data":
            assert release.wait(12), "controlled task transports were not released"
            raw = sample_reply("data", "dataset")
        else:
            assert slot == "summary"
            raw = answer(body["evidence"])
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    _, _, version, path = worker.review.context(root, project)
    worker.enqueue(root, project, version, lambda **kwargs: transport.team_provider(root, project, **kwargs))
    thread = Thread(target=worker.consume_one, args=(root,))
    thread.start()
    try:
        assert entered.wait(8), "four task transports did not reach the controlled gate"
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            state = dispatch.status(db, version)
        states = [task["state"] for task in state["tasks"].values()]
        assert states.count("dispatched") == 4, "ready work was preclaimed before an execution slot existed"
        assert states.count("ready") == 2
    finally:
        release.set()
        thread.join(12)
    assert not thread.is_alive()
    job, = worker.jobs(root, project)
    assert job.state == "completed" and calls.count("data") == 6
