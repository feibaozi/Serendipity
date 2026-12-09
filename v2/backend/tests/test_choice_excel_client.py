from datetime import date

import pandas as pd

from app.data_sources.models import AuditCategory, AuditProbeSpec
from app.data_sources import probes
from app.data_sources.choice_excel_client import (
    ChoiceCellResult,
    ChoiceExcelClient,
    _excel_literal,
    _normalize_trade_date,
)


def test_excel_literal_escapes_strings_and_dates():
    assert _excel_literal('A"B') == '"A""B"'
    assert _excel_literal(date(2026, 8, 28)) == '"20260828"'
    assert _excel_literal(1.25) == "1.25"


def test_normalize_trade_date_accepts_common_inputs():
    assert _normalize_trade_date("2026-08-28") == "20260828"
    assert _normalize_trade_date(date(2026, 8, 28)) == "20260828"


def test_query_daily_ohlcv_builds_rows_from_formula_results(monkeypatch):
    client = ChoiceExcelClient()
    client._started = True
    client._excel = object()
    captured = []

    def fake_query(formulas):
        captured.extend(formulas)
        values = [11.0, 12.0, 10.0, 11.5, 1000.0, 2000.0]
        return [ChoiceCellResult(value=value) for value in values]

    monkeypatch.setattr(client, "query_formulas", fake_query)
    frame = client.query_daily_ohlcv("000001.SZ", ["2026-08-28"])

    assert isinstance(frame, pd.DataFrame)
    assert frame.to_dict("records") == [
        {
            "stock_code": "000001.SZ",
            "trade_date": "20260828",
            "open": 11.0,
            "high": 12.0,
            "low": 10.0,
            "close": 11.5,
            "volume": 1000.0,
            "amount": 2000.0,
        }
    ]
    assert captured[0] == '=EM_S_DQ_OPEN("000001.SZ","20260828")'


def test_query_daily_ohlcv_keeps_missing_formula_values_as_null(monkeypatch):
    client = ChoiceExcelClient()
    client._started = True
    client._excel = object()

    monkeypatch.setattr(
        client,
        "query_formulas",
        lambda formulas: [
            ChoiceCellResult(value=None, error="#N/A"),
            ChoiceCellResult(value=12.0),
            ChoiceCellResult(value=10.0),
            ChoiceCellResult(value=11.5),
            ChoiceCellResult(value=1000.0),
            ChoiceCellResult(value=2000.0),
        ],
    )

    row = client.query_daily_ohlcv("000001.SZ", ["20260828"]).iloc[0]
    assert pd.isna(row["open"])
    assert row["close"] == 11.5


def test_choice_excel_probe_uses_valid_rows_only(monkeypatch):
    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return None

        def query_daily_ohlcv(self, stock_code, trade_dates):
            return pd.DataFrame(
                [
                    {
                        "stock_code": stock_code,
                        "trade_date": trade_dates[0],
                        "open": 1.0,
                        "high": 1.1,
                        "low": 0.9,
                        "close": 1.05,
                        "volume": 100.0,
                        "amount": 200.0,
                    },
                    {
                        "stock_code": stock_code,
                        "trade_date": trade_dates[1],
                        "open": None,
                        "high": None,
                        "low": None,
                        "close": None,
                        "volume": None,
                        "amount": None,
                    },
                ]
            )

    monkeypatch.setattr(
        "app.data_sources.choice_excel_client.ChoiceExcelClient",
        FakeClient,
    )
    spec = AuditProbeSpec(
        category=AuditCategory.stock_daily,
        provider="choice_excel",
        endpoint="daily_ohlcv",
        required_fields=["date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
        freshness_rule="trading_day",
    )

    result = probes._probe_choice_excel(spec)

    assert result.status == "passed"
    assert result.row_count == 1
    assert result.sample["channel"] == "local_excel_com_addin"
