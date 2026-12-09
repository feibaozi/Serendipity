from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.api import research_team_round as rounds, research_team_tools as tools
from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import intraday_catalogue, intraday_selection, team_consultation as peer
from app.research_lab import team_dispatch as dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env


@pytest.fixture
def tool_read(env, tmp_path, monkeypatch):
    root = env.ws.root
    project = env.f.create("银行与科技同窗比较：先核行业目录及覆盖。", env.d["dataset_id"])
    monkeypatch.setattr(intraday_catalogue, "SOURCE_ROOT", tmp_path)
    directory = tmp_path / "cn_sw_index/index_info/full"
    directory.mkdir(parents=True)
    pq.write_table(pa.table(dict(index_code=["801780.SI"], index_name=["合成银行目录"],
                                 index_type=["L1"])), directory / "all.parquet")
    intraday_selection.select(root, project, [("industry_directory", "all")])
    chain = ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="f" * 64)
    question, materials, version, path = rounds.context(root, project)
    raw = dict(initial_answer="先查来源再核方法。", minimum_delivery="可核范围及局限。", assignments=[
        dict(task_ref="source", role="data", goal="核目录单位。", completion_criteria="引用实际取证。",
             refs=["intraday_catalogue"], depends_on=[]),
        dict(task_ref="method", role="method", goal="据实际取证核方法。", completion_criteria="保留依据。",
             refs=["intraday_catalogue"], depends_on=["source"])])
    compiled = compile_jobs(question, raw, review_version=version, allowed_refs=materials)
    data, method = [task["task_id"] for task in compiled["assignments"]]
    with closing(sqlite3.connect(path)) as db, db:
        dispatch.start(db, version, question=question, materials=materials, first_reply=compiled)
        original = dispatch.dispatch(db, version, data)
    tools.accept(root, project, version, data, original["binding"], chain, 1,
                 dict(tool_request=dict(op="lookup_industry_index", query="801780.SI")), turn=0)
    with closing(sqlite3.connect(path)) as db:
        sources = tools.consumed_sources(db, version, data, original["binding"])
    tool_ref, = sources
    return root, path, version, data, method, original, tool_ref, sources


def checkpoint(db, version, task_id, original, tool_ref):
    return dispatch.checkpoint(db, version, task_id, binding=original["binding"], progress=dict(
        summary="目录核查已返回。", evidence_refs=[tool_ref], unresolved="覆盖尚未核实。",
        next_action="continue", approach="区分目录身份与覆盖证据。", decision_use="决定可审方法边界。",
        wait_for=None))


@pytest.mark.parametrize("via_peer", [False, True])
def test_cited_tool_source_reaches_parent_next_step_and_dependent_method(tool_read, via_peer):
    root, path, version, data, method, original, tool_ref, sources = tool_read
    frozen = deepcopy(original)
    with closing(sqlite3.connect(path)) as db, db:
        checkpoint(db, version, data, original, tool_ref)
        saved = dispatch._history(db, version)
        first_sent = next(row["event"] for row in saved if row["event"]["op"] == "dispatch")
        assert first_sent["request"] == frozen
        progress_record = next(row["event"] for row in saved if row["event"]["op"] == "checkpoint")
        assert progress_record["source_scope"] == sources
        current = dispatch.dispatch(db, version, data)
        own = dispatch._sent(dispatch._history(db, version), data)
        assert own["task"]["materials"][tool_ref] == sources[tool_ref]["value"]
        assert own["source_versions"][tool_ref] == sources[tool_ref]["version"]
        cited_ref = tool_ref
        if via_peer:
            request = peer.submit_task(db, version, current["binding"], dict(
                role="observer", question="实际行业核查说明了什么？", decision_use="明确身份与覆盖区别。",
                refs=[tool_ref], continuation=None))
            child = dispatch.dispatch(db, version, request["task_id"])
            dispatch.collect(db, version, request["task_id"], binding=child["binding"],
                             reply=dict(status="supported", finding="仅取得行业身份资料。", refs=[tool_ref]))
            current = dispatch.dispatch(db, version, data)
            cited_ref = "peer:" + request["request_id"]
        dispatch.collect(db, version, data, binding=current["binding"],
                         reply=dict(observed="已取得行业目录核查摘要。", refs=[cited_ref], limits=[]))
        dispatch.dispatch(db, version, method)
        target = dispatch._sent(dispatch._history(db, version), method)
        assert target["task"]["materials"][tool_ref] == sources[tool_ref]["value"]
        assert target["source_versions"][tool_ref] == sources[tool_ref]["version"]
        assert cited_ref in target["task"]["materials"]
        assert json.loads(sources[tool_ref]["value"])["status"] == "matched"


def test_tool_scope_cannot_be_added_to_another_tasks_checkpoint(tool_read):
    root, path, version, data, method, original, tool_ref, _ = tool_read
    with closing(sqlite3.connect(path)) as db, db:
        checkpoint(db, version, data, original, tool_ref)
        current = dispatch.dispatch(db, version, data)
        dispatch.collect(db, version, data, binding=current["binding"],
                         reply=dict(observed="目录已选定。", refs=["intraday_catalogue"], limits=[]))
        target = dispatch.dispatch(db, version, method)
        with pytest.raises(ValueError, match="outside assigned"):
            checkpoint(db, version, method, target, tool_ref)
