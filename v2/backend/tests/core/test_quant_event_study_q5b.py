"""Core unit tests for Package Q5B: Event Study (CAR) & Event-Driven Strategy."""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from app.main import create_app
from app.quant_studio.event_strategy import EventStrategyConfig, run_event_driven_backtest
from app.quant_studio.event_study import EventStudyConfig, run_event_study


def _make_event_panel(n_days: int = 45, n_stocks: int = 12) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    rng = np.random.default_rng(42)
    start = date(2026, 1, 2)
    days = [(start + timedelta(days=i)).isoformat() for i in range(n_days)]
    stocks = [f"60{i:04d}.XSHG" for i in range(n_stocks)]
    bench_rets = rng.normal(0.0005, 0.005, size=n_days)
    bench_df = pl.DataFrame({"trade_day": days, "bench_ret": bench_rets})

    event_idx = 15
    event_day = days[event_idx]
    events = pl.DataFrame(
        {
            "event_date": [event_day] * n_stocks,
            "instrument_id": stocks,
            "sub_type": ["lhb_net_buy"] * n_stocks,
        }
    )

    rows = []
    for i, sym in enumerate(stocks):
        px = 20.0
        for t, td in enumerate(days):
            r = float(bench_rets[t] + rng.normal(0.0, 0.003))
            # Inject strong positive post-event abnormal drift at t=event_idx..event_idx+5
            if event_idx <= t <= event_idx + 5:
                r += 0.025
            prev_px = px
            px = prev_px * (1.0 + r)
            rows.append(
                {
                    "trade_day": td,
                    "instrument_id": sym,
                    "open": prev_px * (1.0 + 0.2 * r),
                    "close": px,
                    "hfq_close": px,
                    "ret_1d": r,
                    "volume": 500_000.0,
                    "amount_yuan": 500_000.0 * px,
                    "is_suspended": 0,
                    "limit_up_price": prev_px * 1.10,
                    "limit_down_price": prev_px * 0.90,
                    "is_limit_up": 0,
                    "is_limit_down": 0,
                }
            )
    return pl.DataFrame(rows), bench_df, events


@pytest.mark.core
def test_event_study_car_market_adjusted_and_capm() -> None:
    panel, bench, events = _make_event_panel()

    for model in ("market_adjusted", "capm"):
        res = run_event_study(
            EventStudyConfig(
                event_source="custom",
                model=model,
                pre_days=5,
                post_days=10,
                group_by_regime=False,
            ),
            panel_override=panel,
            bench_override=bench,
            events_override=events,
        )
        assert res["matched_events"] == 12
        assert len(res["curve"]) == 16  # -5..+10
        assert res["final_car"] > 0.10
        assert res["final_t_stat"] > 3.0
        assert res["final_p_value"] < 0.01
        # Pre-event CAR (tau = -1) must be close to 0 (no pre-event leak)
        pre_row = next(r for r in res["curve"] if r["tau"] == -1)
        assert abs(pre_row["car"]) < 0.03


@pytest.mark.core
def test_event_strategy_strict_t_plus_1_entry_and_routes() -> None:
    panel, _, events = _make_event_panel()
    event_day = events["event_date"][0]

    res = run_event_driven_backtest(
        EventStrategyConfig(
            name="Q5B Event Strategy Smoke",
            event_source="custom",
            hold_days=5,
            max_positions=5,
        ),
        panel_override=panel,
        events_override=events,
    )
    assert res["kpis"]["total_trades"] > 0
    assert res["kpis"]["total_return"] > 0.0
    # Strict T+1 entry: NO trade may enter on or before event_day
    for ent in res["entries"]:
        assert ent["entry_day"] > event_day

    app = create_app()
    paths = {getattr(rt, "path", "") for rt in app.routes}
    assert "/api/v2/quant/event-study/run" in paths
    assert "/api/v2/quant/event-strategy/backtest" in paths
