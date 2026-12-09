import pandas as pd


def test_run_full_backtest_resolves_default_domain(monkeypatch):
    from core.backtest.engine import run_full_backtest

    monkeypatch.setattr("core.backtest.engine.resolve_domain_id", lambda domain_id=None: "solar_pv")

    scores_df = pd.DataFrame([
        {"date": "2026-07-01", "stock_code": "600000", "total_score": 80},
    ])
    returns_df = pd.DataFrame([
        {"date": "2026-07-01", "stock_code": "600000", "forward_return_20d": 0.05},
    ])

    result = run_full_backtest(scores_df, returns_df)

    assert result["domain"] == "solar_pv"
    assert result["holding_days"] == 20
