"""A real tool producer's final work must feed its exact dependent method task."""
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3

import pyarrow as pa
import pyarrow.parquet as pq

from app.api import research_role_transport as transport, research_team_round as rounds, research_team_tools as tools
from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import intraday_catalogue, intraday_selection, team_dispatch as dispatch
from app.research_lab import team_dispatch_summary as summary, team_workspace as workspace
from app.research_lab import chain_budget
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import canonical
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import METHOD
from test_team_dispatch_summary import answer


def test_tool_final_work_source_scope_reaches_real_method_and_lead(env, tmp_path, monkeypatch):
    root = env.ws.root
    project = env.f.create("银行与科技同窗比较：先核行业身份及方法边界。", env.d["dataset_id"])
    monkeypatch.setattr(intraday_catalogue, "SOURCE_ROOT", tmp_path)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    directory = tmp_path / "cn_sw_index/index_info/full"
    directory.mkdir(parents=True)
    private = "PRIVATE_ROW_FIELD_REMAINS_LOCAL"
    pq.write_table(pa.table(dict(index_code=["801780.SI"], index_name=["合成银行"], index_type=["L1"],
                                 private_column=[private])), directory / "all.parquet")
    intraday_selection.select(root, project, [("industry_directory", "all")])
    chain = ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="4" * 64)
    question, materials, version, path = rounds.context(root, project)
    first = compile_jobs(question, dict(initial_answer="先取得目录身份依据，再核方法边界。",
        minimum_delivery="目录依据及尚未取得的覆盖证据。", assignments=[
            dict(task_ref="identity", role="data", goal="核行业身份。", completion_criteria="引用受控取证。",
                 refs=["intraday_catalogue"], depends_on=[]),
            dict(task_ref="design", role="method", goal="据身份取证核方法边界。", completion_criteria="保留实际任务依据。",
                 refs=["intraday_catalogue"], depends_on=["identity"])]),
        review_version=version, allowed_refs=materials)
    data, method = [job["task_id"] for job in first["assignments"]]
    with closing(sqlite3.connect(path)) as db, db:
        dispatch.start(db, version, question=question, materials=materials, first_reply=first)
        original = dispatch.dispatch(db, version, data)
    frozen = deepcopy(original)
    provider = transport.team_provider(root, project, confirm_external=True, review_version=version)
    calls, seen = [], {}

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        calls.append(slot)
        assert private not in canonical(messages) and str(tmp_path) not in canonical(messages)
        body = json.loads(messages[1]["content"])
        if slot == "data":
            raw = dict(tool_request=dict(op="lookup_industry_index", query="801780.SI"))
        elif slot == "tool_data":
            receipt = json.loads(messages[-1]["content"])
            assert receipt["local_tool_receipt"]["status"] == "matched"
            seen.update(ref=receipt["source_ref"], value=canonical(receipt["local_tool_receipt"]))
            raw = dict(observed="目录核查支持行业身份，报价覆盖仍未知。", refs=[seen["ref"]], limits=[])
        elif slot == "method":
            seen["method_inputs"] = body
            raw = deepcopy(METHOD)
        else:
            assert slot == "summary"
            evidence = body["evidence"]
            assert {item["task_id"] for item in evidence["items"]} == {data, method}
            assert all(item["material_scope"]["materials"][seen["ref"]] == seen["value"]
                       for item in evidence["items"])
            raw = answer(evidence, "stop_round")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    raw = provider.role("data", original)
    assert calls == ["data"]
    result = tools.accept(root, project, version, data, original["binding"], chain, 1, raw, turn=0)
    final = provider.tool_turn("data", original, 0, result)
    producer = transport.confirm_tool_completion(root, project, version, chain, original, 0, final)
    seen["data_reply"] = final
    with closing(sqlite3.connect(path)) as db, db:
        state = dispatch.collect(db, version, data, binding=original["binding"], reply=final, producer=producer)
        seen["data_work"] = state["tasks"][data]["work_id"]
        book = workspace.view(db, state["notebook"])
        work = book["work"][seen["data_work"]]
        assert work["packet"]["materials"].get(seen["ref"]) is None
        assert work["source_scope"] == producer["source_scope"]
        assert work["raw"]["producer"] == producer
        assert dispatch._sent(dispatch._history(db, version), data)["request"] == frozen
        assert not any(row["event"]["op"] == "checkpoint" for row in dispatch._history(db, version))
        method_request = dispatch.dispatch(db, version, method)
        method_sent = dispatch._sent(dispatch._history(db, version), method)
        assert method_sent["task"]["materials"][seen["ref"]] == seen["value"]
        assert method_sent["source_versions"][seen["ref"]] == producer["source_scope"][seen["ref"]]["version"]
    method_reply = provider.role("method", method_request)
    assert seen["method_inputs"]["task"]["materials"][seen["ref"]] == seen["value"]
    pending, = seen["method_inputs"]["pending_data"].items()
    assert pending == (data, dict(role="data", work_id=seen["data_work"], reply=seen["data_reply"]))
    with closing(sqlite3.connect(path)) as db, db:
        dispatch.collect(db, version, method, binding=method_request["binding"], reply=method_reply)
        packet = summary.preview(db, version)
    reviewer = transport.team_provider(root, project, confirm_external=True, review_version=version,
                                       summary_version=packet["binding"])
    view = rounds.summarize(root, project, version, packet["binding"], reviewer)
    assert view["state"] == "summarized" and calls == ["data", "tool_data", "method", "summary"]
    with env.ws.connection() as db:
        receipts = [(row[0], json.loads(row[1])) for row in db.execute("SELECT request_key,result FROM model_receipts")]
    assert len(receipts) == len({ticket for ticket, _ in receipts}) == 4
    assert all(receipt["status"] == "returned" for _, receipt in receipts)
    assert chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0
