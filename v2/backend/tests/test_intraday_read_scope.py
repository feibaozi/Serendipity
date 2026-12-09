from datetime import date, datetime, time, timezone, timedelta
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.api import research_team_round
from app.research_lab import intraday_catalogue as cat, intraday_reads, intraday_selection as selection, intraday_window as win
from test_research_lab_chain_budget import context
from test_research_lab_description_plan import desc


def test_members_are_half_open(tmp_path, monkeypatch):
    monkeypatch.setattr(cat, "SOURCE_ROOT", tmp_path)
    folder = tmp_path / cat.TABLES["industry_history"][0] / "full"
    folder.mkdir(parents=True)
    pq.write_table(pa.table(dict(symbol=["start", "end", "future"], l1_code=["x"]*3,
        in_date=["20260105", "20250101", "20260106"], out_date=[None, "20260105", None])), folder/"all.parquet")
    assert win.members(date(2026,1,5), "x") == ["start"]
    with pytest.raises(ValueError):
        win.minute_window("index_minutes", date(2026,1,5), time(11), time(14), ["000300.XSHG"])


def test_scan_budget_precedes_read():
    from types import SimpleNamespace as NS
    f = NS(schema_arrow=pa.schema([("ts",pa.int64())]), num_row_groups=1,
           metadata=NS(row_group=lambda i: NS(column=lambda j: NS(total_uncompressed_size=129*1024**2))))
    with pytest.raises(ValueError, match="budget"):
        win._groups(f, ["ts"])


def test_quote_binds_source_and_scope_before_read(tmp_path, monkeypatch):
    monkeypatch.setattr(cat, "SOURCE_ROOT", tmp_path)
    folder = tmp_path / "cn_index_1m/full"
    folder.mkdir(parents=True)
    path = folder / "2026-01.parquet"
    d = date(2026, 1, 5)
    ts = int(datetime.combine(d, time(9, 31), timezone(timedelta(hours=8))).timestamp()*1000)
    args = ("index_minutes", d, time(9, 31), time(9, 32), ["000300.XSHG"])

    def frame(close):
        return pa.table(dict(ts=[ts], symbol=["000300.XSHG"], close=[close]))

    pq.write_table(frame(10.), path)
    quote = win.quote_minute_window(*args)
    assert "rows" not in quote
    assert win.minute_window(*args, expected_quote=quote["quote_hash"])["rows"][0]["close"] == 10.
    assert win.minute_window(*args[:-1], ["399986.XSHE"])["rows"] == []
    with pytest.raises(ValueError, match="scope or source changed"):
        win.minute_window(*args[:-1], ["399986.XSHE"], expected_quote=quote["quote_hash"])
    pq.write_table(frame(11.), path)
    with pytest.raises(ValueError, match="scope or source changed"):
        win.minute_window(*args, expected_quote=quote["quote_hash"])


def test_minute_quality_keeps_invalid_and_missing_cells_separate(desc, tmp_path, monkeypatch):
    flow, project, _, chain, _ = context(desc)
    monkeypatch.setattr(cat, "SOURCE_ROOT", tmp_path)
    folder = tmp_path / "cn_index_1m/full"
    folder.mkdir(parents=True)
    d = date(2026, 1, 5)
    ts = int(datetime.combine(d, time(9, 31), timezone(timedelta(hours=8))).timestamp()*1000)
    pq.write_table(pa.table(dict(ts=[ts, ts+60_000], symbol=["000300.XSHG"]*2,
                                 close=[12., float("nan")])), folder/"2026-01.parquet")
    opts = dict(project=project, chain=chain, round_number=1, review_version="r1", work_binding="one")
    req = dict(op="minute_window", table="index_minutes", day=str(d), start="09:31", end="09:34",
               symbols=["000300.XSHG"])
    result = intraday_reads.execute(flow.ws.root, **opts, intent=req)
    assert result["window_quality"] == dict(grid="requested_symbols_times_minutes", expected_cells=3,
        observed_cells=2, valid_close_cells=1, missing_cells=1, invalid_close_cells=1, coverage=1/3, state="partial")
    empty = intraday_reads.execute(flow.ws.root, **opts, intent=req | {"symbols": ["399986.XSHE"]})
    assert empty["status"] == "empty" and empty["window_quality"]["state"] == "no_matching_rows"
    assert empty["coverage"] is None and "rows" not in result


def test_directory_is_bound_to_review_only(desc, tmp_path, monkeypatch):
    flow, project, *_ = desc
    root = flow.ws.root
    monkeypatch.setattr(cat, "SOURCE_ROOT", tmp_path)
    folder = tmp_path / "cn_index_1m/full"
    folder.mkdir(parents=True)
    pq.write_table(pa.table(dict(symbol=["sensitive-row"], ts=[0], close=[12.], extra=[1])),
                   folder/"2026-01.parquet")
    _, prior, old_version, _ = research_team_round.context(root, project)
    args = [("index_minutes","2026-01")]
    h = selection.select(root, project, args)
    assert selection.select(root, project, args) == h
    _, materials, version, _ = research_team_round.context(root, project)
    assert old_version != version and "intraday_catalogue" not in prior
    raw = materials["intraday_catalogue"]
    assert "sensitive-row" not in raw and str(tmp_path) not in raw
    directory = json.loads(raw)
    assert not directory["execution_authorized"]
    partition, = directory["partitions"]
    contract = partition["reading_contract"]
    assert contract["read_operation"] == "minute_window"
    assert contract["grain"] == "instrument_minute"
    fields = {field["name"]: field for field in contract["fields"]}
    assert "Unix milliseconds" in fields["ts"]["meaning"]
    assert "not established" in fields["close"]["meaning"]
    assert fields["extra"]["meaning"] is None
    assert partition["rows_read"] == 0


@pytest.mark.parametrize(("table", "columns", "operation"), [
    ("index_minutes", {"ts": [0], "symbol": ["x"]}, None),
    ("trades", {"code": ["x"], "trade_date": [0], "t": [0],
                "price": [1.], "volume": [10], "bs": ["B"]}, None),
])
def test_discovery_does_not_advertise_unavailable_reads(tmp_path, monkeypatch, table, columns, operation):
    monkeypatch.setattr(cat, "SOURCE_ROOT", tmp_path)
    folder = tmp_path / cat.TABLES[table][0] / "full"
    folder.mkdir(parents=True)
    pq.write_table(pa.table(columns), folder / "2026-01.parquet")
    preview = cat.preview(table, "2026-01")
    assert preview["reading_contract"]["read_operation"] == operation
    assert preview["rows_read"] == 0


def test_scan_receipt_budget_and_private_reference(desc, tmp_path, monkeypatch):
    flow, project, _, chain, _ = context(desc)
    root = flow.ws.root
    monkeypatch.setattr(cat, "SOURCE_ROOT", tmp_path)
    folder = tmp_path / cat.TABLES["industry_history"][0] / "full"
    folder.mkdir(parents=True)
    pq.write_table(pa.table(dict(symbol=["PRIVATE"], l1_code=["x"], in_date=["20260105"],
                                 out_date=pa.array([None], type=pa.string()))), folder/"all.parquet")
    scope = dict(project=project, chain=chain, round_number=1, review_version="r1")
    req = dict(intent=dict(op="members", day="2026-01-05", industry="x"))
    result = intraday_reads.execute(root, **scope, **req, work_binding="one")
    assert result["count"] == 1 and not result["cache_hit"] and "PRIVATE" not in json.dumps(result)
    assert intraday_reads.execute(root, **scope, **req, work_binding="one") == result | {"cache_hit": True}
    assert intraday_reads.inspect(root, **scope, result_ref=result["result_ref"])["count"] == 1
    with pytest.raises(ValueError, match="reference"):
        intraday_reads.inspect(root, **(scope | {"review_version": "other"}), result_ref=result["result_ref"])
    for i in range(7):
        intraday_reads.execute(root, **scope, **req, work_binding=str(i))
    with pytest.raises(ValueError, match="budget_exhausted"):
        intraday_reads.execute(root, **scope, **req, work_binding="ninth")


def test_trade_window_role_projection_has_counts_not_observations(desc, tmp_path, monkeypatch):
    from app.api import research_team_tools

    flow, project, _, chain, _ = context(desc)
    monkeypatch.setattr(cat, "SOURCE_ROOT", tmp_path)
    folder = tmp_path / "cn_tick/full"
    folder.mkdir(parents=True)
    day = date(2026, 1, 5)
    pq.write_table(pa.table(dict(trade_date=[day, day], code=["600000", "600001"],
        t=["09:30:15", "09:30"], seq=[42, 43], price=[12345.0, 23456.0], volume=[1, 1], bs=[0, 0])),
        folder / "2026-01.parquet")
    directory = [cat.preview("trades", "2026-01")]
    assert directory[0]["reading_contract"]["read_operation"] == "trade_window"
    scope = dict(project=project, chain=chain, round_number=1, review_version="r1", work_binding="trade")
    request = dict(purpose="Check source coverage", intent=dict(op="trade_window", day=str(day), start="09:30",
                                                                end="09:31", codes=["600000", "600002"]))
    result = research_team_tools._perform(flow.ws.root, scope, "data", request, directory, {})
    assert result["count"] == 1 and result["coverage"] is None
    assert result["instrument_counts"] == [{"code": "600000", "records": 1}, {"code": "600002", "records": 0}]
    assert "12345.0" not in json.dumps(result) and "bs" not in result
    assert research_team_tools._perform(flow.ws.root, scope, "data", request, directory, {})["cache_hit"]
    discovery = dict(purpose="Resolve observed codes",
                     intent=dict(op="trade_candidates", day=str(day), start="09:30", end="09:31"))
    with pytest.raises(ValueError, match="registered calendar"):
        research_team_tools._perform(flow.ws.root, scope, "data", discovery, directory, {})
    candidates = research_team_tools._perform(flow.ws.root, scope, "data", discovery, directory, {},
                                               calendar=[str(day)])
    assert candidates["candidates"] == ["600000", "600001"] and candidates["observed_code_count"] == 2
    assert candidates["coverage"] is None and "research_sample" in candidates["selection"]
    with pytest.raises(ValueError, match="selected partition"):
        research_team_tools._perform(flow.ws.root, scope, "data", request, [], {})


def test_interrupted_read_retains_reservation(desc, monkeypatch):
    flow, project, _, chain, _ = context(desc)
    quote = dict(quote_hash="frozen", projected_bytes=5)
    monkeypatch.setattr(win, "quote_members", lambda *_: quote)
    def interrupted(*args, **kwargs):
        raise OSError("interrupted")
    monkeypatch.setattr(win, "member_snapshot", interrupted)
    opts = dict(project=project, chain=chain, round_number=1, review_version="r1", work_binding="one",
                intent=dict(op="members", day="2026-01-05", industry="x"))
    with pytest.raises(OSError, match="interrupted"):
        intraday_reads.execute(flow.ws.root, **opts)
    with pytest.raises(ValueError, match="unreconciled"):
        intraday_reads.execute(flow.ws.root, **opts)
    monkeypatch.setattr(win, "quote_members", lambda *_: quote | {"source_version": "independent"})
    monkeypatch.setattr(win, "member_snapshot", lambda *a, **kw: {"symbols": ["OTHER"]})
    result = intraday_reads.execute(flow.ws.root, **(opts | {"work_binding": "independent"}))
    assert result["count"] == 1
    conn = sqlite3.connect(flow.ws.root / "local-scan-lock.sqlite")
    try:
        conn.execute("BEGIN IMMEDIATE")
        with pytest.raises(ValueError, match="local_read_busy"):
            intraday_reads.execute(flow.ws.root, **(opts | {"work_binding": "concurrent"}))
    finally:
        conn.close()


@pytest.mark.parametrize("correction_after_wire", [False, True])
def test_dispatched_role_receives_rejection_then_local_result(desc, tmp_path, monkeypatch, correction_after_wire):
    from app.api.research_role_transport import _Provider
    from app.research_lab.planning import seal
    from test_team_dispatch import sample_reply
    from test_team_dispatch_summary import answer
    flow, project, _, chain, _ = context(desc)
    root = flow.ws.root
    monkeypatch.setattr(cat, "SOURCE_ROOT", tmp_path)
    folder = tmp_path / cat.TABLES["industry_history"][0] / "full"
    folder.mkdir(parents=True)
    pq.write_table(pa.table(dict(symbol=["PRIVATE"], l1_code=["801001.SI"], in_date=["20260105"],
                                out_date=pa.array([None], type=pa.string()))), folder/"all.parquet")
    selection.select(root, project, [("industry_history", "all")])
    version = research_team_round.context(root, project)[2]
    wire_provider = _Provider(root, project, version, chain, "fixed", None, True, None)
    seen = []

    class Provider:
        def lead(self, packet):
            return dict(delivery_ref="_question", assignments=[
                dict(role="data", checks=["source_scope"], refs=["dataset","intraday_catalogue"], depends_on=[]),
                dict(role="method", checks=["method_fit"], refs=["dataset","intraday_catalogue"], depends_on=[])])

        def role(self, role, packet):
            wire = wire_provider._projected(role, packet)
            assert "tool_request" in wire["messages"][0]["content"]
            assert "execution_authorized=false" in wire["messages"][0]["content"]
            assert "仅审所给元信息" not in json.dumps(wire, ensure_ascii=False)
            if role == "data":
                return dict(tool_request={"op": "members", "path": "PRIVATE-PATH", "extra": "PRIVATE-FREE-TEXT"})
            return sample_reply(role, "dataset")

        def tool_turn(self, role, packet, turn, result):
            assert role == "data" and "PRIVATE" not in json.dumps(result)
            ticket = seal(["precompute_team_tool", project, version, role, packet["binding"], turn])
            request = dict(packet=packet, turn=turn, result=result)
            wire = wire_provider._projected("tool_data", request, ticket)
            assert json.loads(wire["messages"][-1]["content"])["local_tool_receipt"] == result
            assert "PRIVATE" not in json.dumps(wire) and str(tmp_path) not in json.dumps(wire)
            with pytest.raises(ValueError, match="result differs"):
                wire_provider._projected("tool_data", request | {"result": {"wrong": True}}, ticket)
            seen.append((packet["binding"], result["status"]))
            if turn == 0:
                assert result["status"] == "rejected"
                return dict(tool_request=dict(op="members", day="2026-01-05", industry="801001.SI"))
            assert result["count"] == 1
            if correction_after_wire:
                pq.write_table(pa.table(dict(symbol=["REPLACEMENT"], l1_code=["801001.SI"], in_date=["20260105"],
                                            out_date=pa.array([None], type=pa.string()))), folder/"all.parquet")
            return sample_reply(role, "dataset")

        def summary(self, packet):
            evidence = packet["evidence"]
            data = next(item for item in evidence["items"] if item["role"] == "data")
            assert data["local_read_evidence"][0]["count"] == 1
            assert "PRIVATE" not in json.dumps(packet)
            return answer(evidence, "wait_material")

    p = Provider()
    p.chain = chain
    view = research_team_round.begin(root, project, version, p)
    assert [status for _, status in seen] == ["rejected", "available"]
    assert len({binding for binding, _ in seen}) == 1
    assert {t["role"]: t["status"] for t in view["tasks"]} == {
        "data": "failed" if correction_after_wire else "returned", "method": "returned"}
    research_team_round.begin(root, project, version, p)
    assert len(seen) == 2
    if not correction_after_wire:
        summary = research_team_round.summarize(root, project, version, view["summary_version"], p)
        assert summary["summary"]["next_step"] == "wait_material"


@pytest.mark.parametrize("needs_read", [False, True])
def test_role_can_finish_from_directory_or_resolve_a_coverage_question(desc, tmp_path, monkeypatch, needs_read):
    from app.api import research_team_tools
    from test_team_dispatch import sample_reply
    from test_team_dispatch_summary import answer

    flow, project, _, chain, _ = context(desc)
    root = flow.ws.root
    monkeypatch.setattr(cat, "SOURCE_ROOT", tmp_path)
    folder = tmp_path / cat.TABLES["industry_history"][0] / "full"
    folder.mkdir(parents=True)
    pq.write_table(pa.table(dict(symbol=["PRIVATE"], l1_code=["x"], in_date=["20260105"],
                                 out_date=pa.array([None], type=pa.string()))), folder / "all.parquet")
    registry = tmp_path / cat.TABLES["industry_directory"][0] / "full"
    registry.mkdir(parents=True)
    pq.write_table(pa.table(dict(index_code=["801001.SI"], index_name=["Example"], index_type=["L1"])),
                   registry / "all.parquet")
    selection.select(root, project, [("industry_history", "all"), ("industry_directory", "all")])
    version = research_team_round.context(root, project)[2]
    execute = intraday_reads.execute
    scans = []

    def checked_execute(*args, **kwargs):
        scans.append(kwargs["intent"])
        return execute(*args, **kwargs)

    monkeypatch.setattr(intraday_reads, "execute", checked_execute)

    class Provider:
        def lead(self, packet):
            from app.api.research_metadata_jobs import compile_jobs
            assert packet["schema"]["properties"]["assignments"]["minItems"] == 1
            dangling = dict(delivery_ref="_question", assignments=[
                dict(role="data", checks=["source_scope"], refs=["intraday_catalogue"], depends_on=["method"])])
            with pytest.raises(ValueError, match="invalid metadata dependency"):
                compile_jobs(packet["question"], dangling, allowed_refs=packet["materials"])
            return dict(delivery_ref="_question", assignments=[
                dict(role="data", checks=["source_scope"], refs=["intraday_catalogue"], depends_on=[])])

        def role(self, role, packet):
            assert role == "data"
            if not needs_read:
                return sample_reply(role, "intraday_catalogue")
            return dict(tool_request=dict(op="lookup_industry_index", query="Example"))

        def tool_turn(self, role, packet, turn, result):
            assert needs_read
            if turn == 0:
                assert result["status"] == "matched"
                candidate, = result["matches"]
                assert research_team_tools._wire_intent("data", {"intent": {
                    "op": "lookup_industry_index", "query": "private query"}}) == {"op": "lookup_industry_index"}
                return dict(tool_request=dict(op="members", day="2026-01-05", industry=candidate["code"]))
            assert result["status"] == "empty" and result["count"] == 0
            return sample_reply(role, "intraday_catalogue")

        def summary(self, packet):
            evidence = packet["evidence"]
            item = next(item for item in evidence["items"] if item["role"] == "data")
            if not needs_read:
                assert not item.get("local_read_evidence")
                return answer(evidence, "stop_round") | {
                    "reason": "The catalogue already answers which bounded read is supported."}
            identifier, receipt = item["local_read_evidence"]
            assert identifier["operation"] == "lookup_industry_index"
            assert receipt["status"] == "empty" and receipt["count"] == 0
            return answer(evidence, "wait_material") | {
                "reason": "The requested membership scope has no matching rows; no effect was estimated."}

    provider = Provider()
    provider.chain = chain
    view = research_team_round.begin(root, project, version, provider)
    saved = research_team_round.summarize(root, project, version, view["summary_version"], provider)
    assert saved["summary"]["next_step"] == ("wait_material" if needs_read else "stop_round")
    assert len(scans) == int(needs_read)


def run_restart_fixture(root, source_root, project, chain, version, phase):
    from test_team_dispatch import sample_reply
    cat.SOURCE_ROOT = source_root
    first = dict(tool_request=dict(op="members", day="2026-01-05", industry="801001.SI"))

    class Provider:
        def lead(self, packet):
            assert phase == "before"
            return dict(delivery_ref="_question", assignments=[
                dict(role="data", checks=["source_scope"], refs=["dataset","intraday_catalogue"], depends_on=[]),
                dict(role="method", checks=["method_fit"], refs=["dataset","intraday_catalogue"], depends_on=["data"])])

        def role(self, role, packet):
            if phase == "before":
                assert role == "data"
                return first
            assert role == "method", "successful first response must not be requested again"
            return sample_reply(role, "dataset")

        def known_reply(self, role, ticket, packet):
            if phase == "before" and role == "lead":
                return None
            assert phase == "after" and role == "data"
            return first

        def tool_turn(self, role, packet, turn, result):
            assert role == "data" and turn == 0 and result["count"] == 1
            assert "PRIVATE" not in json.dumps(result)
            if phase == "before":
                raise SystemExit(73)
            return sample_reply(role, "dataset")

    provider = Provider()
    provider.chain = chain
    if phase == "after":
        def no_read(*args, **kwargs):
            raise AssertionError("durable tool result was not reused")
        win.member_snapshot = no_read
    view = research_team_round.begin(root, project, version, provider, resume_existing=phase == "after")
    assert {task["status"] for task in view["tasks"]} == {"returned"}


def test_tool_result_survives_process_exit_without_rescan(desc, tmp_path, monkeypatch):
    from app.research_lab import dialogue
    flow, project, _, chain, _ = context(desc)
    root = flow.ws.root
    monkeypatch.setattr(cat, "SOURCE_ROOT", tmp_path)
    folder = tmp_path / cat.TABLES["industry_history"][0] / "full"
    folder.mkdir(parents=True)
    pq.write_table(pa.table(dict(symbol=["PRIVATE"], l1_code=["801001.SI"], in_date=["20260105"],
                                 out_date=pa.array([None], type=pa.string()))), folder/"all.parquet")
    selection.select(root, project, [("industry_history", "all")])
    version = research_team_round.context(root, project)[2]
    code = ("import sys; from pathlib import Path; sys.path.insert(0,'tests'); "
            "from test_intraday_read_scope import run_restart_fixture; "
            "run_restart_fixture(Path(sys.argv[1]),Path(sys.argv[2]),*sys.argv[3:])")
    backend = Path(__file__).resolve().parents[1]
    for phase, exit_code in (("before", 73), ("after", 0)):
        run = subprocess.run([sys.executable, "-B", "-c", code, str(root), str(tmp_path), project, chain, version, phase],
                             cwd=backend, capture_output=True, text=True, timeout=40)
        assert run.returncode == exit_code, run.stderr
        with dialogue.connection(root) as db:
            assert db.execute("SELECT count(summary) FROM research_local_reads WHERE chain=?", (chain,)).fetchone()[0] == 1


def test_ordered_recipe_preserves_two_windows_and_rejects_reversed_scope(desc, tmp_path, monkeypatch):
    from app.api import research_intraday_recipe as recipes
    from app.research_lab import intraday_reporting

    flow, project, _, chain, _ = context(desc)
    root = flow.ws.root
    monkeypatch.setattr(cat, "SOURCE_ROOT", tmp_path)
    day = date(2026, 1, 5)
    ts = int(datetime.combine(day, time(9, 31), timezone(timedelta(hours=8))).timestamp()*1000)
    folder = tmp_path / "cn_index_1m/full"
    folder.mkdir(parents=True)
    anchor, peer = "000300.XSHG", "399986.XSHE"
    pq.write_table(pa.table(dict(symbol=[anchor]*4 + [peer]*4,
        ts=[ts + minute * 60_000 for minute in range(4)]*2,
        close=[10., 11., 11., 11., 10., 9., 9., 10.])), folder/"2026-01.parquet")
    selection.select(root, project, [("index_minutes", "2026-01")])
    version = research_team_round.context(root, project)[2]
    scope = dict(project=project, chain=chain, review_version=version, round_number=1)
    refs = []
    for start, end in (("09:31", "09:33"), ("09:33", "09:35")):
        result = intraday_reads.execute(root, **scope, work_binding="data",
            intent=dict(op="minute_window", table="index_minutes", day=str(day), start=start, end=end, symbols=[anchor, peer]))
        refs.append(result["result_ref"])
    operation = dict(op="ordered_paired_returns", earlier_refs=refs[:1], later_refs=refs[1:],
                     anchor=anchor, peers=[peer], minimum_coverage=.9)
    aggregation = dict(op="peer_aggregate", metric="falling_share", denominator="valid_pairs")
    parse = recipes.PriceRecipe.model_validate
    plan = recipes.preview(root, recipe=parse({"operations": [operation, aggregation]}), allowed_result_refs=refs, **scope)
    assert plan["execution_authorized"] is False
    rows = {slot: intraday_reads._verified_rows(root, expected=candidate["inputs"][0], **scope)
            for slot, candidate in plan["ordered_inputs"].items()}
    report = intraday_reporting.build_recipe(plan, rows)
    assert report["windows"]["earlier"]["result"]["aggregates"]["falling_share"]["value"] == 1
    assert report["windows"]["later"]["result"]["aggregates"]["falling_share"]["value"] == 0
    with pytest.raises(ValueError, match="ordered and non-overlapping"):
        recipes.preview(root, recipe=parse({"operations": [operation | {"earlier_refs": refs[1:],
                        "later_refs": refs[:1]}]}), allowed_result_refs=refs, **scope)


def test_price_plan_binds_same_window_private_inputs(desc, tmp_path, monkeypatch):
    from app.api import research_intraday_plan, research_intraday_recipe, research_team_actions
    from app.research_lab import intraday_reporting, team_dispatch_summary
    from test_team_dispatch import sample_reply
    from test_team_dispatch_summary import answer
    flow, project, manager, chain, _ = context(desc)
    root = flow.ws.root
    monkeypatch.setattr(cat, "SOURCE_ROOT", tmp_path)
    day = date(2026, 1, 5)
    start = datetime.combine(day, time(9, 31), timezone(timedelta(hours=8)))
    ts = int(start.timestamp()*1000)
    selections = [("index_minutes", "2026-01"), ("stock_minutes", "2026-01")]
    symbols = ["000300.XSHG", "600000.XSHG"]
    for (table, part), symbol in zip(selections, symbols):
        folder = tmp_path / cat.TABLES[table][0] / "full"
        folder.mkdir(parents=True)
        pq.write_table(pa.table(dict(symbol=[symbol, symbol], ts=[ts, ts+60_000], close=[10., 11.])),
                       folder/f"{part}.parquet")
    selection.select(root, project, selections)
    version = research_team_round.context(root, project)[2]
    scope = dict(project=project, chain=chain, round_number=1, review_version=version)
    refs = []
    method_checks = []
    selected = []
    def intent(n):
        return dict(tool_request=dict(op="minute_window", table=selections[n][0], day=str(day),
            start="09:31", end="09:33", symbols=[symbols[n]]))

    class Provider:
        def lead(self, packet):
            return dict(delivery_ref="_question", assignments=[
                dict(role="data", checks=["source_scope"], refs=["dataset","intraday_catalogue"], depends_on=[]),
                dict(role="method", checks=["method_fit"], refs=["dataset","intraday_catalogue"], depends_on=["data"])])

        def role(self, role, packet):
            return intent(0) if role == "data" else dict(
                tool_request=dict(op="discover"))

        def tool_turn(self, role, packet, turn, result):
            if role == "method":
                method_checks.append(result["status"])
                if turn == 2:
                    assert result["execution_authorized"] is False
                    return sample_reply(role, "dataset") | dict(reason="Describe only the paired window.",
                                                                 decision_use="Propose a review-only recipe.")
                if turn == 0:
                    assert {r["result_ref"] for r in result["available_price_receipts"]} == set(refs)
                else:
                    assert "current review" in result["reason"]
                operation = dict(op="paired_returns", result_refs=["outside"] if turn == 0 else refs,
                                 anchor=symbols[0], peers=symbols[1:], minimum_coverage=.9)
                aggregate = dict(op="peer_aggregate", metric="median_return_pct", denominator="valid_pairs")
                return dict(tool_request=dict(op="preview_recipe", recipe={"operations": [operation, aggregate]}))
            refs.append(result["result_ref"])
            return intent(1) if turn == 0 else sample_reply(role, "dataset")

        def summary(self, packet):
            evidence = packet["evidence"]
            method = next(item for item in evidence["items"] if item["role"] == "method")
            candidate, = method["local_read_evidence"]
            assert candidate["status"] == "recipe_prechecked"
            assert candidate["recipe"]["operations"][0]["result_refs"] == refs
            selected.append(candidate["preview_hash"])
            schema = packet["schema"]["properties"]["intraday_recipe_ref"]
            assert schema["anyOf"][0]["enum"] == selected
            raw = answer(evidence, "prepare_plan") | {"intraday_recipe_ref": selected[0]}
            wrong = team_dispatch_summary.Summary.model_validate(raw | {"intraday_recipe_ref": "wrong"})
            with pytest.raises(ValueError, match="same-round method preview"):
                team_dispatch_summary.validate_admission_choice(evidence, wrong)
            return raw

    p = Provider()
    p.chain = chain
    view = research_team_round.begin(root, project, version, p)
    assert method_checks == ["available", "rejected", "recipe_prechecked"]
    summed = research_team_round.summarize(root, project, version, view["summary_version"], p)
    opts = dict(result_refs=refs, anchor=symbols[0], peers=symbols[1:], minimum_coverage=.9)
    plan = research_intraday_plan.preview(root, **scope, **opts)
    parse = research_intraday_recipe.PriceRecipe.model_validate
    price = {"op": "paired_returns", **opts}
    median = {"op": "peer_aggregate", "metric": "median_return_pct", "denominator": "valid_pairs"}
    compile_preview = research_intraday_recipe.preview
    paired = compile_preview(root, recipe=parse({"operations": [price]}), allowed_result_refs=refs, **scope)
    aggregate = compile_preview(root, recipe=parse({"operations": [price, median]}),
                                allowed_result_refs=refs, **scope)
    assert paired["paired_input"] == aggregate["paired_input"] == plan
    assert paired["preview_hash"] != aggregate["preview_hash"]
    assert aggregate["execution_authorized"] is False and '"close":' not in json.dumps(aggregate)
    with pytest.raises(ValueError, match=r"operations\[0\].*current review"):
        compile_preview(root, recipe=parse({"operations": [price]}), allowed_result_refs=refs[:1], **scope)
    with pytest.raises(ValueError, match=r"operations\[0\].*first"):
        compile_preview(root, recipe=parse({"operations": [median, price]}), allowed_result_refs=refs, **scope)
    with pytest.raises(ValueError, match=r"operations\[2\].*new aggregate"):
        compile_preview(root, recipe=parse({"operations": [price, median, median]}),
                        allowed_result_refs=refs, **scope)
    with pytest.raises(ValueError, match="valid_pairs"):
        parse({"operations": [price, median | {"denominator": "all_candidates"}]})
    handoff = research_team_actions.apply_summary(flow, project, expected_version=version,
                                                   expected_summary=summed["summary_receipt"])
    assert selected == [aggregate["preview_hash"]]
    assert handoff["plan"] == {"kind": "intraday_review_preview", "preview": aggregate}
    assert plan["end_close"] == "09:32" and plan["execution_authorized"] is False
    assert len(plan["inputs"]) == 2 and '"close":' not in json.dumps(plan)
    assert manager.read(chain)["usage"]["compute_attempts"] == 0
    observations = [row for item in plan["inputs"]
                    for row in intraday_reads._verified_rows(root, **scope, expected=item)]
    report = intraday_reporting.build(plan, observations)
    assert report["result"]["valid_pairs"] == 1 and report["exclusions"]["pairs"] == 0
    assert report["result"]["peer_median_return_pct"] == pytest.approx(10)
    assert report["plan_hash"] == plan["preview_hash"]
    recipe_report = intraday_reporting.build_recipe(aggregate, observations)
    assert recipe_report["plan_hash"] == aggregate["preview_hash"]
    assert recipe_report["result"]["aggregates"] == {
        "median_return_pct": {"value": pytest.approx(10), "denominator": "valid_pairs", "valid_pairs": 1}}
    assert "falling_share" not in json.dumps(recipe_report)
    assert intraday_reporting.build_recipe(paired, observations)["result"]["aggregates"] == {}
    empty = intraday_reporting.build_recipe(aggregate, [])
    assert empty["result"]["aggregates"]["median_return_pct"]["value"] is None
    assert empty["exclusions"]["pairs"] == 1
    with pytest.raises(ValueError, match="not a bound recipe preview"):
        intraday_reporting.build_recipe(aggregate | {"preview_hash": "wrong"}, observations)
    with pytest.raises(ValueError, match="bound same-window"):
        intraday_reporting.build(plan | {"minimum_coverage": .5}, observations)
    with flow.ws.connection() as db:
        db.execute("UPDATE research_local_reads SET artifact='[]' WHERE ticket=?", (plan["inputs"][0]["result_ref"],))
    with pytest.raises(ValueError, match="artifact content changed"):
        intraday_reads._verified_rows(root, **scope, expected=plan["inputs"][0])
    with pytest.raises(ValueError, match="planned, non-overlapping"):
        research_intraday_plan.preview(root, **scope, **(opts | {"result_refs": refs[:1]}))
    path = tmp_path / cat.TABLES["stock_minutes"][0] / "full/2026-01.parquet"
    pq.write_table(pa.table(dict(symbol=[symbols[1]], ts=[ts], close=[9.])), path)
    with pytest.raises(ValueError, match="source changed"):
        intraday_reads.inspect(root, **scope, result_ref=refs[1])
    with pytest.raises(ValueError, match="source changed"):
        research_intraday_plan.preview(root, **scope, **opts)
    with pytest.raises(ValueError, match="source changed"):
        research_team_actions.apply_summary(flow, project, expected_version=version,
                                            expected_summary=summed["summary_receipt"])
