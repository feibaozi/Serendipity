"""Local receipts in the existing team review journal; no sender or public write route."""
from contextlib import closing
import sqlite3

from app.research_lab import chain_budget, dialogue, project_closure, specialist_rounds, team_dispatch
from app.research_lab.planning import canonical, seal
from . import research_team_round as review


def _scope(query):
    return [query[k] for k in ("project", "version", "chain_id", "round_number", "task_id", "role", "feedback")]


def _key(stage, query):
    stage = stage.removesuffix("_reassessment").removesuffix("_rejected").removesuffix("_held").removesuffix("_repair")
    if stage in ("permit", "adjudication"):
        return None
    if stage == "specialist" and query.get("revision") and query.get("binding"):
        return [query["revision"], query["binding"]]
    if stage == "review" and query.get("revision") and query.get("binding") and query.get("work_id"):
        return [query["revision"], query["binding"], query["work_id"]]
    raise ValueError("unbound feedback receipt stage")


def record(root, query, stage, payload):
    """Trusted local producer writes once; prior role or cloud receipts confer no consent."""
    project, version, chain, number, task_id, role, feedback = _scope(query)
    _, _, current, path = review.context(root, project)
    if current != version or not path.is_file():
        raise ValueError("stale feedback project")
    key = _key(stage, query)
    subject = ["team_feedback_receipts", *_scope(query)]
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db, team_dispatch._write(db):
        if review.context(root, project)[2] != version or project_closure.status(root, project)["closed"]:
            raise ValueError("stale feedback project")
        with dialogue.connection(root) as ledger:
            chain_budget.require_binding(ledger, project, chain, number)
            if chain is None:
                raise ValueError("local feedback requires the original chain")
        state = team_dispatch.status(db, version)
        last = next((e for e in reversed(state.get("feedback", ())) if e["task_id"] == task_id), None)
        if not last or last["identity"] != feedback:
            raise ValueError("stale feedback event")
        task = state["tasks"][task_id]
        if task["role"] != role:
            raise ValueError("feedback role differs from assigned task")
        if key is not None:
            if _key(stage, task) != key:
                raise ValueError("stale feedback receipt")
        prior = specialist_rounds.history(db, subject)
        event = dict(stage=stage, key=key, payload=payload)
        if "source_binding" in query:
            check_sources(db, state, query["source_binding"])
            event["source_binding"] = query["source_binding"]
        for row in prior:
            old = row["event"]
            if old["stage"] == stage and old["key"] == key:
                if old != event:
                    raise ValueError("conflicting local receipt")
                return row["binding"]
        body = dict(parent=prior[-1]["binding"] if prior else None, decision=dict(subject=subject), event=event)
        binding = seal(body)
        db.execute("INSERT INTO specialist_rounds VALUES (?,?,?,?)",
                   (seal(subject), len(prior) + 1, binding, canonical(body)))
        return binding


def check_sources(db, state, source_binding):
    sources = team_dispatch.ws.view(db, state["notebook"])["source_versions"]
    if any(sources.get(ref) != version for ref, version in source_binding.items()):
        raise ValueError("feedback receipt source changed")


def rejection(root, query, stage):
    project, version, *_ = _scope(query)
    _, _, current, path = review.context(root, project)
    if current != version or not path.is_file():
        return None
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        rows = specialist_rounds.history(db, ["team_feedback_receipts", *_scope(query)])
    key = _key(stage, query)
    for row in reversed(rows):
        event = row["event"]
        if event["stage"] == stage + "_rejected" and event["key"] == key:
            return {"receipt": row["binding"], **event["payload"],
                    **({"source_binding": event["source_binding"]} if "source_binding" in event else {})}
    return None


def read(root, query):
    project, version, *_ = _scope(query)
    _, _, current, path = review.context(root, project)
    if current != version or not path.is_file():
        return None
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        rows = specialist_rounds.history(db, ["team_feedback_receipts", *_scope(query)])
    receipts = {row["event"]["stage"]: row["event"] for row in rows}
    permit = receipts.get("permit")
    if not permit:
        return None
    result = dict(confirm_local=True, reservation=permit["payload"])
    if query["task_state"] == "dispatched":
        stage, argument = "specialist", "specialist"
    elif query["task_state"] == "returned" and query["revision"]:
        stage, argument = "review", "lead"
    elif not query["revision"]:
        stage, argument = "adjudication", "lead"
    else:
        return result
    found = receipts.get(stage)
    if found and found["key"] == _key(stage, query):
        result[argument] = found["payload"]
        if "source_binding" in found:
            result["source_binding"] = found["source_binding"]
    return result
