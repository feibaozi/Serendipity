"""Package E1 core unit tests: Macro ERP formulas, ADR-02 degradation, and overlay fields."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from app.market_cockpit.macro_erp import get_macro_erp_panel, sync_macro_erp_panel
from app.market_cockpit.queries import ALLOWED_OVERLAY_FIELDS
from app.market_cockpit.store import connect_cockpit_rw, ensure_cockpit_schema

pytestmark = pytest.mark.core


def _write_parquet(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)


def test_macro_erp_sync_formulas_percentiles_and_missing_degradation(tmp_path: Path) -> None:
    qdc = tmp_path / "qdc"
    cockpit_db = tmp_path / "market_cockpit.sqlite"

    # Build 25 synthetic trading days so rolling percentile (>=20 obs) and 20D MA activate
    start = date(2026, 1, 5)
    days = [start + timedelta(days=i) for i in range(25)]
    day_strs = [d.isoformat() for d in days]

    # 1. CN bond yields: 10Y = 2.00%, 1Y = 1.40%, AAA 10Y = 2.65%
    # Leave the last day missing cn_1y_yield to verify ADR-02 NULL degradation (never 0-fill)
    bond_rows = []
    for idx, d in enumerate(days):
        bond_rows.append({"date": d, "curve": "中债国债收益率曲线", "tenor": "10年", "yield": 2.0 + idx * 0.01})
        if idx < len(days) - 1:
            bond_rows.append({"date": d, "curve": "中债国债收益率曲线", "tenor": "1年", "yield": 1.4})
        bond_rows.append({"date": d, "curve": "中债中短期票据收益率曲线(AAA)", "tenor": "10年", "yield": 2.65 + idx * 0.01})
    _write_parquet(qdc / "cn_rate_cn/bond_yield/all.parquet", pd.DataFrame(bond_rows))

    # 2. US 10Y nominal = 4.20%, TIPS real = 1.85% -> breakeven = 2.35%
    _write_parquet(
        qdc / "cn_rate_cn/us_treasury_yield/all.parquet",
        pd.DataFrame([{"date": d, "tenor": "10年", "yield": 4.20} for d in days]),
    )
    _write_parquet(
        qdc / "cn_rate_cn/us_real_yield/all.parquet",
        pd.DataFrame([{"date": d, "tenor": "10Y", "yield": 1.85} for d in days]),
    )

    # 3. FX USDCNH
    _write_parquet(
        qdc / "cn_fx_1d/2026-01.parquet",
        pd.DataFrame([{"symbol": "USDCNH", "date": d, "close": 7.25} for d in days]),
    )

    # 4. HS300 constituents (60 members >= 50 threshold) & valuation
    # On day 0..23: 60 members with PE_TTM = 12.5 -> EY = 8.0%, DV_TTM = 3.0%
    # On day 24: only 2 members -> triggers transparent all_a_median_fallback!
    cons_rows = [
        {"trade_date": start, "index_code": "000300", "component_code": f"{600000 + k:06d}", "weight": 1.0}
        for k in range(60)
    ]
    _write_parquet(qdc / "cn_index_cons/all.parquet", pd.DataFrame(cons_rows))

    val_rows = []
    for idx, td in enumerate(day_strs):
        n_members = 60 if idx < len(days) - 1 else 2
        pe_val = 12.5 - idx * 0.05 if idx < len(days) - 1 else 20.0
        for k in range(n_members):
            val_rows.append(
                {
                    "trade_date": td,
                    "symbol": f"{600000 + k:06d}.XSHG",
                    "market_cap": 1e10,
                    "pe_ttm": pe_val,
                    "dividend_yield_ttm": 3.0,
                }
            )
    _write_parquet(qdc / "cn_valuation_1d/2026-01.parquet", pd.DataFrame(val_rows))

    # 5. Policy climate
    _write_parquet(
        qdc / "imai_macro/market_policy_climate_daily/all.parquet",
        pd.DataFrame(
            [
                {
                    "trade_date": td,
                    "policy_total": 10,
                    "monetary_cnt": 2,
                    "regulation_cnt": 3,
                    "enforcement_cnt": 1,
                }
                for td in day_strs
            ]
        ),
    )

    conn = connect_cockpit_rw(cockpit_db)
    con = duckdb.connect()
    try:
        ensure_cockpit_schema(conn)
        res = sync_macro_erp_panel(con, conn, qdc, "2026-01-01")
    finally:
        con.close()
        conn.close()

    assert res["status"] == "succeeded"
    assert res["row_count"] == 25

    # Query day 23 (full HS300 weighted day)
    panel_23 = get_macro_erp_panel(trade_date=day_strs[23], limit=30, db_path=cockpit_db)
    assert panel_23["status"] == "ready"
    assert panel_23["writes_performed"] is False
    assert panel_23["llm_calls"] == 0
    latest23 = panel_23["latest"]
    assert latest23["pe_source"] == "hs300_mcap_weighted"
    assert latest23["hs300_member_count"] == 60
    expected_pe = 12.5 - 23 * 0.05
    expected_ey = 100.0 / expected_pe
    expected_c10 = 2.0 + 23 * 0.01
    assert latest23["hs300_earnings_yield_pct"] == pytest.approx(expected_ey, abs=1e-3)
    assert latest23["erp_pct"] == pytest.approx(expected_ey - expected_c10, abs=1e-3)
    assert latest23["div_spread_pct"] == pytest.approx(3.0 - expected_c10, abs=1e-3)
    assert latest23["cn_term_spread_bp"] == pytest.approx((expected_c10 - 1.4) * 100.0, abs=0.1)
    assert latest23["cn_credit_spread_bp"] == pytest.approx(65.0, abs=0.1)
    assert latest23["us_breakeven_10y"] == pytest.approx(2.35, abs=1e-3)
    assert latest23["cn_us_10y_spread_bp"] == pytest.approx((expected_c10 - 4.20) * 100.0, abs=0.1)
    assert latest23["erp_pct_rank_5y"] is not None
    assert latest23["policy_total_20d_ma"] == pytest.approx(10.0, abs=1e-2)
    assert "ERP =" in panel_23["glassbox"]["substitution"]
    assert len(panel_23["glassbox"]["spreads"]) == 4

    # Query day 24 (transparent fallback & NULL term spread, never 0-filled!)
    panel_24 = get_macro_erp_panel(trade_date=day_strs[24], limit=30, db_path=cockpit_db)
    latest24 = panel_24["latest"]
    assert latest24["pe_source"] == "all_a_median_fallback"
    assert latest24["cn_1y_yield"] is None
    assert latest24["cn_term_spread_bp"] is None


def test_allowed_overlay_fields_include_macro_erp_anchors() -> None:
    for field in ("erp_pct", "cn_10y_yield", "cn_us_10y_spread_bp", "us_10y_real_yield"):
        assert field in ALLOWED_OVERLAY_FIELDS
        assert ALLOWED_OVERLAY_FIELDS[field].get("table") == "market_macro_erp_panel"
