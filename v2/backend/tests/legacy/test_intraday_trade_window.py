from datetime import date, time

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.research_lab import intraday_catalogue, intraday_trade_window as trades
from app.research_lab.planning import seal


def test_private_trade_read_binds_scope_and_keeps_half_open_time(tmp_path, monkeypatch):
    monkeypatch.setattr(intraday_catalogue, "SOURCE_ROOT", tmp_path)
    folder = tmp_path / "cn_tick/full"
    folder.mkdir(parents=True)
    day = date(2026, 1, 5)
    path = folder / "2026-01.parquet"
    values = pa.table(dict(trade_date=[day]*5 + [date(2026, 1, 6)],
        code=["600000"]*4 + ["600001", "600000"], t=["09:30", "09:30:01.2", "09:31:00", "09:29:59",
                                                   "09:30:01", "09:30:01"],
        seq=[1, 2, 3, 4, 5, 6], price=[10.]*6, volume=[1]*6, bs=[0]*6))
    pq.write_table(values, path)
    args = (day, time(9, 30), time(9, 31), ["600000"])
    quote = trades.quote(*args)
    assert quote["partition"] == "2026-01" and "rows" not in quote
    assert trades.read(*args, expected_quote=quote["quote_hash"])["seq"].to_pylist() == [1, 2]
    aggregate_args = (*args[:-1], ["600000", "600002"])
    aggregate_quote = trades.quote(*aggregate_args)
    summary = trades.summarize(*aggregate_args, expected_quote=aggregate_quote["quote_hash"],
                               shares_per_volume_unit=100,
                               direction_codes={0: "buy", 1: "sell", 2: "unknown"},
                               minimum_notional=100_000, minimum_direction_coverage=.9,
                               denominator="all_valid_notional")
    assert summary["instruments"]["600000"]["shares"] == 200
    assert summary["instruments"]["600000"]["net_share"] == 1
    assert summary["instruments"]["600002"]["net_share"] is None
    assert summary["instruments"]["600002"]["status"] == "empty"
    assert set(summary) == {"source_version", "quote_hash", "policy_hash", "instruments", "summary_hash"}
    assert summary["summary_hash"] == seal({k: v for k, v in summary.items() if k != "summary_hash"})
    with pytest.raises(ValueError, match="scope or source changed"):
        trades.read(day, time(9, 30), time(9, 32), ["600000"], expected_quote=quote["quote_hash"])
    with pytest.raises(ValueError, match="continuous"):
        trades.quote(day, time(11, 20), time(13, 10), ["600000"])
    pq.write_table(values.slice(1), path)
    with pytest.raises(ValueError, match="scope or source changed"):
        trades.read(*args, expected_quote=quote["quote_hash"])


def test_count_only_reads_many_small_groups_without_granting_raw_quote(tmp_path, monkeypatch):
    monkeypatch.setattr(intraday_catalogue, "SOURCE_ROOT", tmp_path)
    folder = tmp_path / "cn_tick/full"
    folder.mkdir(parents=True)
    day = date(2026, 1, 5)
    n = 65
    pq.write_table(pa.table(dict(trade_date=[day]*n, code=["600000"]*n, t=["09:30"]*n,
        seq=list(range(n)), price=[1.]*n, volume=[1]*n, bs=[0]*n)),
        folder / "2026-01.parquet", row_group_size=1)
    args = (day, time(9, 30), time(9, 31), ["600000"])
    with pytest.raises(ValueError, match="local read budget"):
        trades.quote(*args)
    count_quote = trades.quote_count_window(*args)
    assert count_quote["row_groups"] == n
    assert trades.count_window(*args, expected_quote=count_quote["quote_hash"]) == {
        "trade_counts": [{"code": "600000", "records": n}]}
