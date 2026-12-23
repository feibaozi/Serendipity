"""Package E7 core unit tests: 6 microstructure features, 183-dim orthogonality mirror, and EG1 migration."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sqlite3

import numpy as np
import pandas as pd
import polars as pl
import pytest

from app.quant_studio.factor_orthogonality import check_factor_orthogonality
from app.quant_studio.microstructure_builder import (
    MICROSTRUCTURE_FEATURE_SPECS,
    build_microstructure_year,
    compute_microstructure_template_factor,
)
from app.quant_studio.config import QuantStudioConfig
from app.quant_studio.data_provider import QdcDuckDbPanelProvider

pytestmark = pytest.mark.core

SHANGHAI_TZ = timezone(timedelta(hours=8))


def _wpq(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)


def _sh_ts_ms(d: date, hh: int, mm: int) -> int:
    return int(datetime(d.year, d.month, d.day, hh, mm, tzinfo=SHANGHAI_TZ).timestamp() * 1000)


def test_microstructure_six_features_shanghai_tz_bs8_exclusion_and_incremental(tmp_path: Path) -> None:
    qdc = tmp_path / "qdc"
    lake = tmp_path / "quant_lake"
    d1 = date(2026, 12, 21)

    # 1. stocks_1m: 09:30..10:00 rises +10% (10.0 -> 11.0), 14:30..15:00 flat (11.0 -> 11.0)
    #    => am_pm_ret_spread = +0.10 - 0.0 = +0.10
    #    pm_amount_share: 15 morning bars @ 1000, 15 afternoon bars @ 3000 => 45000 / 60000 = 0.75
    rows_1m = []
    # 15 morning bars: 09:30..09:44
    for i in range(15):
        px = 10.0 + (1.0 * i / 14.0)
        rows_1m.append(
            {
                "ts": _sh_ts_ms(d1, 9, 30 + i),
                "symbol": "000001.XSHE",
                "open": 10.0 if i == 0 else px,
                "high": px,
                "low": px,
                "close": px,
                "volume": 100.0 + i * 10.0,
                "amount": 1000.0,
            }
        )
    # 15 afternoon bars: 14:30..14:44 (flat at 11.0)
    for i in range(15):
        rows_1m.append(
            {
                "ts": _sh_ts_ms(d1, 14, 30 + i),
                "symbol": "000001.XSHE",
                "open": 11.0,
                "high": 11.0,
                "low": 11.0,
                "close": 11.0,
                "volume": 50.0,
                "amount": 3000.0,
            }
        )
    _wpq(qdc / "stocks_1m/full/2026-12-21.parquet", pd.DataFrame(rows_1m))

    # 2. stocks_5m: 12 bars strictly rising (+1% each) => rsj_intraday = +1.0
    rows_5m = []
    px5 = 10.0
    for i in range(12):
        hh = 9 + (35 + i * 5) // 60
        mm = (35 + i * 5) % 60
        rows_5m.append(
            {
                "ts": _sh_ts_ms(d1, hh, mm),
                "symbol": "000001.XSHE",
                "open": px5,
                "high": px5,
                "low": px5,
                "close": px5,
                "volume": 1000.0,
                "amount": 10000.0,
            }
        )
        px5 *= 1.01
    _wpq(qdc / "stocks_5m/full/2026-12-21.parquet", pd.DataFrame(rows_5m))

    # 3. cn_tick:
    #    - 1 large active buy: price=10, vol=300 lots (=300,000 yuan >= 200k), bs=0
    #    - 1 small active sell: price=10, vol=20 lots (=20,000 yuan < 40k), bs=1
    #    - 1 bs=8 row: MUST BE DROPPED!
    #    - 1 bs=2 auction row at 09:25: excluded from smart_vs_retail_flow denominator/numerator!
    #    => smart_vs_retail_flow = ((300,000 - 0) - (0 - 20,000)) / 320,000 = 320,000 / 320,000 = +1.0
    rows_tick = [
        {"code": "000001", "trade_date": d1, "seq": 0, "t": "09:25", "price": 10.0, "volume": 500, "bs": 2},
        {"code": "000001", "trade_date": d1, "seq": 1, "t": "09:31", "price": 10.0, "volume": 300, "bs": 0},
        {"code": "000001", "trade_date": d1, "seq": 2, "t": "09:32", "price": 10.0, "volume": 20, "bs": 1},
        {"code": "000001", "trade_date": d1, "seq": 3, "t": "09:33", "price": 10.0, "volume": 9999, "bs": 8},
    ]
    _wpq(qdc / "cn_tick/full/2026-12-21.parquet", pd.DataFrame(rows_tick))

    res = build_microstructure_year(2026, dates=["2026-12-21"], qdc_root=qdc, quant_lake_root=lake)
    assert res["status"] == "succeeded"
    assert res["rows"] == 1
    assert res["llm_calls"] == 0

    df = pl.read_parquet(Path(res["output_path"]))
    row = df.row(0, named=True)
    assert row["instrument_id"] == "000001.XSHE"
    assert row["am_pm_ret_spread"] == pytest.approx(0.10, abs=1e-4)
    assert row["pm_amount_share"] == pytest.approx(0.75, abs=1e-4)
    assert row["rsj_intraday"] == pytest.approx(1.0, abs=1e-4)
    assert row["smart_vs_retail_flow"] == pytest.approx(1.0, abs=1e-4)
    assert row["avg_tick_amount_ratio"] == pytest.approx(1.0, abs=1e-4)
    assert row["corr_ret_vol_1m"] is not None

    # Verify template dispatch reads cleanly and preserves ADR-02 NULL for unmapped stock
    cfg = QuantStudioConfig(
        qdc_root=qdc,
        quant_lake_root=lake,
        market_db_path=tmp_path / "market.sqlite",
        app_db_path=tmp_path / "app.sqlite",
    )
    prov = QdcDuckDbPanelProvider(config=cfg)
    panel = pl.DataFrame(
        {
            "trade_day": ["2026-12-21", "2026-12-21"],
            "instrument_id": ["000001.XSHE", "600519.XSHG"],
        }
    )
    for spec in MICROSTRUCTURE_FEATURE_SPECS.values():
        out, meta = compute_microstructure_template_factor(spec["factor_id"], panel, prov)
        assert meta["degraded"] is False
        mapped = out.filter(pl.col("instrument_id") == "000001.XSHE")["raw_value"].item()
        unmapped = out.filter(pl.col("instrument_id") == "600519.XSHG")["raw_value"].item()
        assert mapped is not None
        assert unmapped is None


def test_183_dim_orthogonality_mirror_detects_reskin_vs_true_alpha(tmp_path: Path) -> None:
    qdc = tmp_path / "qdc"
    lake = tmp_path / "quant_lake"
    rng = np.random.default_rng(42)

    # Create 20 trading days x 40 stocks in cn_factor_daily
    n_days = 20
    n_stocks = 40
    days = [date(2026, 11, 2) + timedelta(days=i) for i in range(n_days)]
    codes = [f"{600000 + i:06d}.SH" for i in range(n_stocks)]
    insts = [f"{600000 + i:06d}.XSHG" for i in range(n_stocks)]

    cn_rows = []
    reskin_rows = []
    ortho_rows = []

    # Hidden forward return driver
    prices = np.full(n_stocks, 10.0)
    for d_idx, d in enumerate(days):
        pe = rng.normal(20.0, 5.0, size=n_stocks)
        pb = rng.normal(2.5, 0.8, size=n_stocks)
        turn = rng.normal(3.0, 1.0, size=n_stocks)
        rsi = rng.uniform(20.0, 80.0, size=n_stocks)
        true_alpha = rng.normal(0.0, 1.0, size=n_stocks)

        # Next-day prices driven by both pe_ttm and true_alpha
        for s_idx in range(n_stocks):
            cn_rows.append(
                {
                    "ts_code": codes[s_idx],
                    "trade_date": d,
                    "close_hfq": float(prices[s_idx]),
                    "pe_ttm": float(pe[s_idx]),
                    "pb": float(pb[s_idx]),
                    "turnover_rate": float(turn[s_idx]),
                    "rsi_hfq_6": float(rsi[s_idx]),
                }
            )
            # Reskinned factor: 99.9% linear copy of pe_ttm
            reskin_rows.append(
                {
                    "trade_day": d.isoformat(),
                    "instrument_id": insts[s_idx],
                    "raw_value": float(2.0 * pe[s_idx] + 0.01 * rng.normal()),
                }
            )
            # Orthogonal factor: independent of pe/pb/turn/rsi
            ortho_rows.append(
                {
                    "trade_day": d.isoformat(),
                    "instrument_id": insts[s_idx],
                    "raw_value": float(true_alpha[s_idx]),
                }
            )
        # Update next-day price
        rets = 0.01 * (pe - pe.mean()) / pe.std() + 0.015 * true_alpha + 0.002 * rng.normal(size=n_stocks)
        prices = prices * np.exp(rets)

    _wpq(qdc / "cn_factor_daily/full/2026.parquet", pd.DataFrame(cn_rows))
    cfg = QuantStudioConfig(
        qdc_root=qdc,
        quant_lake_root=lake,
        market_db_path=tmp_path / "market.sqlite",
        app_db_path=tmp_path / "app.sqlite",
    )
    prov = QdcDuckDbPanelProvider(config=cfg)

    # 1. Reskinned factor should match pe_ttm as #1 with |Spearman| > 0.99 and R^2 > 0.99
    res_reskin = check_factor_orthogonality(
        factor_id="reskin_pe",
        factor_df=pl.DataFrame(reskin_rows),
        primary_horizon=1,
        max_sample_days=20,
        qdc_root=qdc,
        provider=prov,
    )
    assert res_reskin["status"] == "ready"
    assert res_reskin["writes_performed"] is False
    assert res_reskin["llm_calls"] == 0
    assert res_reskin["top_correlated"][0]["column"] == "pe_ttm"
    assert res_reskin["top_correlated"][0]["abs_spearman_corr"] > 0.99
    assert res_reskin["mean_ols_r2"] is not None and res_reskin["mean_ols_r2"] > 0.99
    assert res_reskin["ic_comparison"]["before"]["rank_ic_mean"] > 0.3
    assert abs(res_reskin["ic_comparison"]["after"]["rank_ic_mean"]) < 0.15

    # 2. Truly orthogonal factor should retain strong positive RankIC after Top-3 OLS
    res_ortho = check_factor_orthogonality(
        factor_id="true_alpha",
        factor_df=pl.DataFrame(ortho_rows),
        primary_horizon=1,
        max_sample_days=20,
        qdc_root=qdc,
        provider=prov,
    )
    assert res_ortho["status"] == "ready"
    assert res_ortho["ic_comparison"]["after"]["rank_ic_mean"] > 0.4


def test_eg1_migration_script_is_idempotent_and_preserves_existing_rows(tmp_path: Path) -> None:
    from scripts.migrate_eg1_formal_dbs import run_eg1_migration

    app_db = tmp_path / "serendipity_app.sqlite"
    cockpit_db = tmp_path / "market_cockpit.sqlite"
    qdc = tmp_path / "empty_qdc"
    qdc.mkdir()

    # Seed an existing table in app_db to prove zero destructive DDL
    conn = sqlite3.connect(app_db)
    conn.execute("CREATE TABLE existing_user_data (id INTEGER PRIMARY KEY, val TEXT)")
    conn.execute("INSERT INTO existing_user_data VALUES (1, 'precious')")
    conn.commit()
    conn.close()

    r1 = run_eg1_migration(
        app_db_path=app_db,
        cockpit_db_path=cockpit_db,
        qdc_root=qdc,
        sync_macro_erp=False,
    )
    assert r1["status"] == "succeeded"
    assert r1["app_db"]["quick_check"] == "ok"
    assert r1["cockpit_db"]["quick_check"] == "ok"

    # Insert a note, then re-run migration to prove strict idempotency
    conn = sqlite3.connect(app_db)
    conn.execute(
        "INSERT INTO user_research_note_v1 (subject_type, subject_key, note_markdown, updated_at) "
        "VALUES ('stock', '600519', 'test note', '2026-12-24T00:00:00Z')"
    )
    conn.commit()
    conn.close()

    r2 = run_eg1_migration(
        app_db_path=app_db,
        cockpit_db_path=cockpit_db,
        qdc_root=qdc,
        sync_macro_erp=False,
    )
    assert r2["status"] == "succeeded"
    assert r2["app_db"]["user_research_note_v1_rows"] == 1

    conn = sqlite3.connect(app_db)
    assert conn.execute("SELECT val FROM existing_user_data WHERE id = 1").fetchone()[0] == "precious"
    conn.close()
