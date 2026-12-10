"""Offline notebook replay; role packets are test projections of frozen lead replies."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from app.research_lab import team_workspace as ws
from team_workspace_cases import load_case


@pytest.fixture(params=["t04", "t05"])
def case(request):
    c = load_case(request.param)
    raw_path, = (p for p in c["receipt_sha256"] if p.endswith("/raw.json"))
    raw = json.loads((Path(__file__).resolve().parents[3] / raw_path).read_bytes())["content"]
    return c, raw, json.loads(raw)["dispositions"]


def seed(db, c):
    return ws.seed(db, c["project"], c["question_version"], c["question"], c["sources"], c["items"])


def packet(db, c, role, reply, *, target=None, after=None, refs=None):
    return ws.task(db, c["project"], role, target or role, refs or reply[role]["refs"],
                   c["role_goals"][role], after=after)


def record(db, p, raw, reply):
    return ws.submit(db, p, raw, refs=reply["refs"], proposal=reply["reason"])


def test_parallel_adoption_and_durable_replay(tmp_path, case):
    c, raw, reply = case
    project = c["project"]
    path = tmp_path / "workspace.db"
    with closing(sqlite3.connect(path)) as db:
        ws.initialize(db)
        initial = seed(db, c)
        first = ws.view(db, project)
        assert first["items"] == c["items"] and first["sources"] == c["sources"]
        data, method = (packet(db, c, role, reply) for role in ("data", "method"))
        dw = record(db, data, raw, reply["data"])
        mw = record(db, method, raw, reply["method"])
        before = ws.view(db, project)
        assert before["items"] == first["items"] and before["decisions"] == {}
        assert set(before["work"]) == {dw["id"], mw["id"]}
        args = dict(work_id=mw["id"], outcome="adopt", text=reply["method"]["reason"],
                    reason=reply["method"]["contribution"])
        assert args["text"] != first["items"]["method"]["text"]
        with pytest.raises(ValueError):
            ws.decide(db, project, parent=initial, **args)
        assert ws.view(db, project) == before
        adopted = ws.decide(db, project, parent=before["head"], **args)
        kept = dict(work_id=dw["id"], outcome="maintain", reason=reply["data"]["reason"])
        final = ws.decide(db, project, parent=adopted, **kept)
        snapshot = ws.view(db, project)
        assert snapshot["head"] == final
        assert snapshot["items"]["method"]["text"] == args["text"]
        assert snapshot["items"]["method"]["refs"] == sorted(set(method["item"]["refs"] + reply["method"]["refs"]))
        for key in ("scope", "data"):
            assert snapshot["items"][key] == first["items"][key]
        for w, p, decision in ((dw, data, kept), (mw, method, args)):
            saved = snapshot["work"][w["id"]]
            assert saved["raw"] == raw and saved["packet"] == p
            assert saved["proposal"] == reply[p["role"]]["reason"]
            assert saved["refs"] == sorted(set(reply[p["role"]]["refs"]))
            assert snapshot["decisions"][w["id"]]["reason"] == decision["reason"]
            assert snapshot["decisions"][w["id"]]["outcome"] == decision["outcome"]
        db.commit()
    with closing(sqlite3.connect(path)) as db:
        ws.initialize(db)
        assert ws.view(db, project) == snapshot
        assert seed(db, c) == initial
        assert record(db, method, raw, reply["method"])["id"] == mw["id"]
        assert ws.decide(db, project, parent=adopted, **kept) == final
        assert ws.view(db, project) == snapshot


def test_binding_protection_and_prerequisites(tmp_path, case):
    c, raw, reply = case
    project = c["project"]
    other = load_case("t05" if c["question_version"] == "t04" else "t04")
    with closing(sqlite3.connect(tmp_path / "binding.db")) as db:
        ws.initialize(db)
        seed(db, c)
        seed(db, other)
        start = ws.view(db, project)
        foreign = ws.view(db, other["project"])
        p = packet(db, c, "data", reply)
        for field, value in (("project", other["project"]), ("version", other["question_version"]),
                             ("target", "method")):
            with pytest.raises(ValueError):
                record(db, dict(p, **{field: value}), raw, reply["data"])
        with pytest.raises(ValueError):
            ws.submit(db, p, raw, refs=["unbound"], proposal=reply["data"]["reason"])
        assert ws.view(db, project) == start
        dw = record(db, p, raw, reply["data"])
        refs = sorted(set(reply["data"]["refs"] + reply["method"]["refs"]))
        with pytest.raises(ValueError):
            packet(db, c, "method", reply, refs=refs, after=dw["id"])
        keep = dict(work_id=dw["id"], outcome="maintain", reason=reply["data"]["reason"])
        with pytest.raises(ValueError):
            ws.decide(db, other["project"], parent=foreign["head"], **keep)
        assert ws.view(db, other["project"]) == foreign
        retained = ws.decide(db, project, parent=ws.view(db, project)["head"], **keep)
        dependent = packet(db, c, "method", reply, refs=refs, after=dw["id"])
        assert dependent["upstream"] == dict(id=dw["id"], decision=retained,
                                             proposal=c["items"]["data"]["text"], reason=keep["reason"])
        mw = record(db, dependent, raw, reply["method"])
        protected = packet(db, c, "method", reply, target="scope",
                           refs=sorted(set(reply["method"]["refs"] + c["items"]["scope"]["refs"])))
        sw = record(db, protected, raw, reply["method"])
        before = ws.view(db, project)
        with pytest.raises(ValueError):
            ws.decide(db, project, parent=before["head"], work_id=sw["id"], outcome="adopt",
                      reason=reply["method"]["reason"], text=mw["proposal"])
        assert ws.view(db, project) == before
        head = before["head"]
        for w, outcome in ((sw, "reject"), (mw, "defer")):
            head = ws.decide(db, project, parent=head, work_id=w["id"], outcome=outcome,
                             reason=reply["method"]["reason"])
            with pytest.raises(ValueError):
                packet(db, c, "data", reply, refs=refs, after=w["id"])
        end = ws.view(db, project)
        assert end["head"] == head and end["items"] == start["items"]
        assert end["decisions"][sw["id"]]["outcome"] == "reject"
        assert end["decisions"][mw["id"]]["outcome"] == "defer"


def test_source_change_invalidates_only_bound_work(tmp_path, case):
    c, raw, reply = case
    project = c["project"]
    with closing(sqlite3.connect(tmp_path / "correction.db")) as db:
        ws.initialize(db)
        seed(db, c)
        data, method = (packet(db, c, role, reply) for role in ("data", "method"))
        dw = record(db, data, raw, reply["data"])
        followup = packet(db, c, "data", reply)
        assert [w["id"] for w in followup["previous"]] == [dw["id"]]
        before = ws.view(db, project)
        ref, = set(c["items"]["data"]["refs"]) - method["materials"].keys()
        revised = c["sources"][ref] + " [synthetic correction]"
        head = ws.correct_source(db, project, parent=before["head"], ref=ref,
                                 value=revised, reason="isolated source revision")
        changed = ws.view(db, project)
        assert changed["sources"] == dict(c["sources"], **{ref: revised})
        assert changed["items"]["data"]["needs_review"] is True
        for unaffected in ("method", "scope"):
            assert changed["items"][unaffected] == before["items"][unaffected]
        with pytest.raises(ValueError):
            record(db, followup, raw, reply["data"])
        with pytest.raises(ValueError):
            ws.decide(db, project, parent=head, work_id=dw["id"], outcome="adopt",
                      text=dw["proposal"], reason=reply["data"]["reason"])
        assert ws.view(db, project) == changed
        fresh = packet(db, c, "data", reply)
        assert fresh["binding"] != followup["binding"] and fresh["materials"][ref] == revised
        mw = record(db, method, raw, reply["method"])
        assert ws.view(db, project)["work"][mw["id"]]["packet"] == method
