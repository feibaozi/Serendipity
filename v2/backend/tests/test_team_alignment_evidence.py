"""Lead intent may constrain a task without becoming observational data."""
from contextlib import closing
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_workspace as workspace, team_workspace_roles as roles
from app.research_lab.planning import canonical
from test_team_dispatch import assignment


def start(db):
    job = assignment("data")
    job["refs"] = ["catalog", "alignment"]
    dispatch.start(db, "review", question="银行与科技盘中联动的同窗比较。",
        materials=dict(catalog="获准的合成目录，只证明字段存在。", alignment=canonical(dict(
            origin="local_lead_alignment", excerpts=[dict(detail_role="observation_unit",
                origin="lead_interpretation", content_kind="research_intent",
                normalized_value="同一时段比较，保留涨跌起伏，不判领先滞后")]))),
        first_reply=dict(initial_answer="核查数据条件。", minimum_delivery="目录及限制。", assignments=[job]))
    return dispatch.dispatch(db, "review", "data")


def test_alignment_is_excluded_from_observed_refs_in_dispatched_schema_and_intake():
    with closing(sqlite3.connect(":memory:")) as db, db:
        request = start(db)
        sent = dispatch._sent(dispatch._history(db, "review"), "data")
        packet, _ = roles._packet(db, sent["task"], (), None)
        reply_schema = packet["schema"]["oneOf"][0]
        assert reply_schema["properties"]["refs"]["items"]["enum"] == ["catalog"]
        assert "alignment" in packet["schema"]["$defs"]["Limit"]["properties"]["refs"]["items"]["enum"]
        assert "alignment" in packet["inputs"]["materials"]
        with pytest.raises(ValueError, match="not observational"):
            dispatch.collect(db, "review", "data", binding=request["binding"],
                             reply=dict(observed="价格联动已经成立。", refs=["alignment"], limits=[]))
        state = dispatch.status(db, "review")
        assert state["tasks"]["data"]["state"] == "dispatched"
        assert workspace.view(db, state["notebook"])["work"] == {}


def test_alignment_can_support_an_explicit_limit_without_claiming_an_observation():
    with closing(sqlite3.connect(":memory:")) as db, db:
        request = start(db)
        raw = dict(observed=None, refs=[], limits=[dict(kind="missing", refs=["alignment"],
            text="负责人解释了比较口径，尚无报价证据可核实共现。", recheck="有获准报价材料后核查同窗覆盖。")])
        state = dispatch.collect(db, "review", "data", binding=request["binding"], reply=raw)
        task = state["tasks"]["data"]
        assert task["state"] == "returned" and task["work_id"]
        assert task["reply"] == raw
        book = workspace.view(db, state["notebook"])
        assert book["work"][task["work_id"]]["raw"]["proposal"]["observed"] is None
        assert book["decisions"] == {}
