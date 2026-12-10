from datetime import date, timedelta

import pandas as pd
import pytest

from app.market_universe import state_backfill as state


def test_name_windows_cover_range_without_overlap_and_keep_effective_dates(monkeypatch):
    calls = []
    event = {"ts_code": "000001.SZ", "name": "Future", "start_date": "20261029", "end_date": None}
    def query(endpoint, *, params, **kwargs):
        assert endpoint == "namechange"
        assert kwargs["page_size"] == 500
        calls.append(params)
        return pd.DataFrame([event])
    monkeypatch.setattr(state, "query_quant_df", query)
    rows = state._default_reader("namechange", {"start_date":"20240101", "end_date":"20261023"}, "ts_code,name,start_date,end_date")
    assert rows == [event]
    assert calls[0]["start_date"] == "20240101"
    assert calls[-1]["end_date"] == "20261023"
    previous = None
    for window in calls:
        start, end = (date.fromisoformat(window[k]) for k in ("start_date", "end_date"))
        assert (end - start).days <= 365
        if previous:
            assert start == previous + timedelta(days=1)
        previous = end


def test_later_window_failure_never_returns_partial_history(monkeypatch):
    calls = []
    def query(*args, **kwargs):
        calls.append(kwargs)
        if len(calls) == 2:
            raise RuntimeError("provider failure")
        return pd.DataFrame([{"ts_code":"000001.SZ"}])
    monkeypatch.setattr(state, "query_quant_df", query)
    with pytest.raises(RuntimeError, match="provider failure"):
        state._default_reader("namechange", {"start_date":"20240101", "end_date":"20261023"}, "ts_code")


def test_daily_reader_preserves_target_date(monkeypatch):
    def query(endpoint, **kwargs):
        assert endpoint == "daily"
        assert kwargs["params"] == {"trade_date":"20261023"}
        return pd.DataFrame([{"ts_code":"000001.SZ", "trade_date":"20261023"}])
    monkeypatch.setattr(state, "query_quant_df", query)
    assert len(state._default_reader("daily", {"trade_date":"20261023"}, "ts_code,trade_date")) == 1


def test_fetch_does_not_repeat_failed_full_history():
    calls = []
    def reader(*args):
        calls.append(args)
        raise RuntimeError("network")
    rows, error = state._fetch("namechange", {}, "ts_code", reader=reader)
    assert rows == []
    assert error["attempts"] == len(calls) == 1
