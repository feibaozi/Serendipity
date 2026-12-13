"""Package Q1B core unit tests: 5-intake factor registry, subprocess sandbox & lookahead auditor."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path

import numpy as np
import polars as pl
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.db import connection as db_connection
from app.db.connection import get_conn, init_db
from app.quant_studio.config import QuantStudioConfig
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.dsl_engine import (
    DSL_OPERATOR_CATALOG,
    DslSyntaxError,
    evaluate_dsl_factor,
    list_dsl_operators,
)
from app.quant_studio.factor_auditor import run_lookahead_truncation_test
from app.quant_studio.factor_catalog_qdc import (
    LITE_BARRA_STYLE_IDS,
    compute_lite_barra_styles,
    index_qdc_native_catalog,
)
from app.quant_studio.factor_registry import (
    dry_run_factor,
    get_factor_detail,
    list_factors,
    load_factor_values,
    promote_factor_status,
    register_factor,
    seed_builtin_lite_barra_factors,
)
from app.quant_studio.pit_builder import build_pit_panel_for_year
from app.quant_studio.python_runner import (
    FactorExecutionTimeoutError,
    FactorSecurityError,
    audit_python_factor_ast,
    run_python_factor_isolated,
)
from app.quant_studio.serendipity_factors import compute_serendipity_template_factor

pytestmark = pytest.mark.core


def _write_pq(path: Path, data: dict[str, list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table(data), path)


def _build_q1b_fixture(tmp_path: Path) -> tuple[QuantStudioConfig, QdcDuckDbPanelProvider]:
    """Create a 40-day x 12-stock synthetic QDC + PIT + SQLite fixture for Q1B tests."""
    qdc_root = tmp_path / "QDCData"
    lake_root = tmp_path / "quant_lake"
    init_db()
    app_db = db_connection.get_v2_db_path()

    rng = np.random.default_rng(42)
    start_d = date(2026, 1, 5)
    trade_dates: list[date] = []
    cur = start_d
    while len(trade_dates) < 40:
        if cur.weekday() < 5:
            trade_dates.append(cur)
        cur += timedelta(days=1)

    stocks = [f"600{i:03d}.XSHG" for i in range(1, 7)] + [f"000{i:03d}.XSHE" for i in range(1, 7)]
    industries = [("801120.SI", "食品饮料"), ("801780.SI", "银行"), ("801080.SI", "电子")]

    daily_rows: dict[str, list] = {k: [] for k in ("ts", "symbol", "open", "high", "low", "close", "volume", "amount", "source")}
    val_rows: dict[str, list] = {k: [] for k in ("trade_date", "symbol", "market_cap", "circulating_market_cap", "total_shares", "circulating_shares", "pe_ttm", "pb", "ps_ttm")}
    fl_rows: dict[str, list] = {k: [] for k in ("trade_date", "symbol", "float_shares", "free_float_shares")}
    qdc_fac_rows: dict[str, list] = {k: [] for k in ("ts_code", "trade_date", "rsi_hfq_6", "macd_hfq")}

    prices = {s: 10.0 + idx * 5.0 for idx, s in enumerate(stocks)}
    for d in trade_dates:
        ts_ms = int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000)
        d_str = d.isoformat()
        for idx, s in enumerate(stocks):
            ret = float(rng.normal(0.001, 0.02))
            prices[s] = max(2.0, prices[s] * (1.0 + ret))
            c = prices[s]
            o = c * (1.0 + float(rng.normal(0.0, 0.005)))
            h = max(o, c) * 1.01
            l = min(o, c) * 0.99
            vol = float(rng.uniform(1e5, 2e6))
            amt = vol * c
            daily_rows["ts"].append(ts_ms)
            daily_rows["symbol"].append(s)
            daily_rows["open"].append(o)
            daily_rows["high"].append(h)
            daily_rows["low"].append(l)
            daily_rows["close"].append(c)
            daily_rows["volume"].append(vol)
            daily_rows["amount"].append(amt)
            daily_rows["source"].append("syn")

            mc = c * (1e8 * (idx + 1))
            val_rows["trade_date"].append(d_str)
            val_rows["symbol"].append(s)
            val_rows["market_cap"].append(mc)
            val_rows["circulating_market_cap"].append(mc * 0.8)
            val_rows["total_shares"].append(1e8 * (idx + 1))
            val_rows["circulating_shares"].append(8e7 * (idx + 1))
            val_rows["pe_ttm"].append(10.0 + idx * 3.0)
            val_rows["pb"].append(1.0 + idx * 0.5)
            val_rows["ps_ttm"].append(2.0 + idx * 0.3)

            fl_rows["trade_date"].append(d_str)
            fl_rows["symbol"].append(s)
            fl_rows["float_shares"].append(8e7 * (idx + 1))
            fl_rows["free_float_shares"].append(5e7 * (idx + 1))

            ts_c = s.replace(".XSHG", ".SH").replace(".XSHE", ".SZ")
            qdc_fac_rows["ts_code"].append(ts_c)
            qdc_fac_rows["trade_date"].append(d)
            qdc_fac_rows["rsi_hfq_6"].append(50.0 + 10.0 * ret * 100.0)
            qdc_fac_rows["macd_hfq"].append(ret * 10.0)

    _write_pq(qdc_root / "cn_daily_full" / "full" / "2026-01.parquet", daily_rows)
    _write_pq(qdc_root / "cn_valuation_1d" / "full" / "2026-01.parquet", val_rows)
    _write_pq(qdc_root / "cn_float_shares" / "full" / "2026-01.parquet", fl_rows)
    _write_pq(qdc_root / "cn_factor_daily" / "full" / "2026.parquet", qdc_fac_rows)
    _write_pq(
        qdc_root / "cn_financial_indicator" / "full" / "2026-03.parquet",
        {
            "SECUCODE": [s.replace(".XSHG", ".SH").replace(".XSHE", ".SZ") for s in stocks],
            "REPORT_DATE": ["2025-09-30 00:00:00"] * len(stocks),
            "NOTICE_DATE": ["2025-10-30 00:00:00"] * len(stocks),
            "UPDATE_DATE": ["2025-10-30 00:00:00"] * len(stocks),
            "ROEJQ": [10.0 + i for i in range(len(stocks))],
            "TOTALOPERATEREVETZ": [5.0 + i * 2.0 for i in range(len(stocks))],
            "PARENTNETPROFITTZ": [8.0 + i * 1.5 for i in range(len(stocks))],
        },
    )
    _write_pq(
        qdc_root / "cn_sw_index" / "index_member_history" / "full" / "all.parquet",
        {
            "l1_code": [industries[i % 3][0] for i in range(len(stocks))],
            "l1_name": [industries[i % 3][1] for i in range(len(stocks))],
            "l2_code": [industries[i % 3][0] for i in range(len(stocks))],
            "l2_name": [industries[i % 3][1] for i in range(len(stocks))],
            "l3_code": [industries[i % 3][0] for i in range(len(stocks))],
            "l3_name": [industries[i % 3][1] for i in range(len(stocks))],
            "symbol": stocks,
            "in_date": ["20100101"] * len(stocks),
            "out_date": [None] * len(stocks),
        },
    )
    _write_pq(
        qdc_root / "cn_index_1d" / "full" / "2026-01.parquet",
        {
            "ts": [int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000) for d in trade_dates],
            "symbol": ["000300.XSHG"] * len(trade_dates),
            "open": [4000.0 + i * 5.0 for i in range(len(trade_dates))],
            "high": [4020.0 + i * 5.0 for i in range(len(trade_dates))],
            "low": [3990.0 + i * 5.0 for i in range(len(trade_dates))],
            "close": [4000.0 + i * 5.0 + float(rng.normal(0, 15)) for i in range(len(trade_dates))],
            "volume": [1e9] * len(trade_dates),
            "amount": [1e11] * len(trade_dates),
        },
    )

    # Seed graph & day-level frozen news in isolated app_db
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO standard_object_v2 (
                object_id, kind, name, definition, identity_hash, identity_json, aliases_json, evidence_json, created_at, updated_at
            ) VALUES
                ('obj_s1', 'organization', 'S1', 'u', 'hs1', '{"instrument_id":"600001.XSHG"}', '[]', '[]', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z'),
                ('obj_s2', 'organization', 'S2', 'd', 'hs2', '{"instrument_id":"000001.XSHE"}', '[]', '[]', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
            """
        )
        conn.execute(
            """
            INSERT INTO matching_network_snapshot_v2 (revision, network_id, payload_json, created_at)
            VALUES (1, 'net_q1b', ?, '2026-01-01T00:00:00Z')
            """,
            (
                json.dumps(
                    {
                        "bindings": [],
                        "graph": {
                            "edges": [
                                {"source": "obj_s1", "target": "obj_s2", "kind": "supply", "weight": 1.0}
                            ]
                        },
                    }
                ),
            ),
        )
        for d in trade_dates[5:25:3]:
            conn.execute(
                """
                INSERT INTO news_policy_raw_v2 (
                    news_id, published_at, event_date, title, stock_code, source_id, fetched_at, raw_hash
                ) VALUES (?, NULL, ?, 'Catalyst', '600001.SH', 'imai_news', ?, ?)
                """,
                (f"news_{d.isoformat()}", d.isoformat(), f"{d.isoformat()}T18:00:00Z", f"h_{d.isoformat()}"),
            )
        conn.commit()
    finally:
        conn.close()

    cfg = QuantStudioConfig(
        qdc_root=qdc_root,
        quant_lake_root=lake_root,
        market_db_path=None,
        app_db_path=app_db,
    )
    build_pit_panel_for_year(2026, config=cfg)
    return cfg, QdcDuckDbPanelProvider(cfg)


def test_dsl_60_plus_operators_and_zero_lookahead(tmp_path: Path) -> None:
    assert len(list_dsl_operators()) >= 60

    cfg, provider = _build_q1b_fixture(tmp_path)
    panel = provider.get_panel()

    # Complex multi-operator DSL expression (time-series + cross-sectional + math)
    expr = "Cs_Neutralize(Cs_Winsorize(Cs_Rank(Ts_Decay(ret_1d, 5)) - Cs_Rank(Ts_Std(ret_1d, 10)), 3))"
    res = evaluate_dsl_factor(expr, panel)
    assert res.height == panel.height
    assert res["raw_value"].is_finite().sum() > 0

    # Verify other operator families work cleanly
    for e in (
        "Ts_Corr(close, volume_shares, 5)",
        "Ts_Slope(hfq_close, 5)",
        "Ts_Rsi(hfq_close, 6)",
        "Ts_Rank(close, 5)",
        "Ts_ArgMax(high, 5) - Ts_ArgMin(low, 5)",
        "Cs_Industry_Demean(SafeDiv(close - open, open))",
        "If(ret_1d > 0, Log(1 + Abs(ret_1d)), -Sqrt(Abs(ret_1d)))",
    ):
        df_e = evaluate_dsl_factor(e, panel)
        assert df_e.height == panel.height

    # Syntax errors raise DslSyntaxError (never eval)
    with pytest.raises(DslSyntaxError):
        evaluate_dsl_factor("__import__('os').system('echo hi')", panel)

    # Valid causal DSL passes truncation-perturbation lookahead gate
    reg = register_factor(
        factor_id="dsl_rev_mom_5",
        name="5日衰减反转",
        compute_mode="dsl",
        code_or_expr="Cs_Rank(Ts_Mean(ret_1d, 5))",
        provider=provider,
        auto_promote_if_passed=True,
    )
    assert reg["audit"]["lookahead_passed"] is True
    assert reg["audit"]["audit_status"] in {"passed", "warning"}
    assert reg["status"] == "validated"
    loaded = load_factor_values("dsl_rev_mom_5", config=cfg)
    assert loaded.height == panel.height


def test_five_intake_modes_and_lite_barra_styles(tmp_path: Path) -> None:
    cfg, provider = _build_q1b_fixture(tmp_path)

    # 1. QDC native catalog + extraction + 8 Lite-Barra styles
    catalog = index_qdc_native_catalog(cfg)
    assert any(item["sku"] == "cn_factor_daily" and item["column"] == "rsi_hfq_6" for item in catalog)

    qdc_reg = register_factor(
        factor_id="qdc_rsi_6",
        name="QDC RSI6",
        compute_mode="qdc_native",
        code_or_expr="cn_factor_daily.rsi_hfq_6",
        source_kind="qdc_native",
        provider=provider,
    )
    assert qdc_reg["audit"]["lookahead_passed"] is True

    # Seed & verify 8 Lite-Barra base styles + check zero lookahead on Lite-Barra calculator
    mat = seed_builtin_lite_barra_factors(provider, register_in_db=True)
    assert set(mat["styles"].keys()) == set(LITE_BARRA_STYLE_IDS)
    panel = provider.get_panel()
    full_styles = compute_lite_barra_styles(provider, panel=panel)
    la_size = run_lookahead_truncation_test(
        full_styles.select("trade_day", "instrument_id", pl.col("style_momentum").alias("raw_value")),
        panel,
        lambda tp, _c: compute_lite_barra_styles(provider, panel=tp).select(
            "trade_day", "instrument_id", pl.col("style_momentum").alias("raw_value")
        ),
    )
    assert la_size["passed"] is True

    # 3. Python code factor (isolated subprocess, safe causal code)
    py_code = """
import polars as pl

def compute_factor(data_api, params):
    win = int(params.get("window", 5))
    df = data_api.get_panel(columns=["hfq_close"]).sort(["instrument_id", "trade_day"])
    out = df.with_columns(
        (pl.col("hfq_close") / pl.col("hfq_close").shift(win).over("instrument_id") - 1.0).alias("raw_value")
    ).select(["trade_day", "instrument_id", "raw_value"])
    return out
"""
    py_reg = register_factor(
        factor_id="py_mom_5",
        name="Python 5日动量",
        compute_mode="python_code",
        code_or_expr=py_code,
        params={"window": 5},
        source_kind="academic_paper",
        source_metadata={"paper": "Jegadeesh & Titman 1993", "doi": "10.1111/j.1540-6261.1993.tb04702.x"},
        provider=provider,
    )
    assert py_reg["audit"]["lookahead_passed"] is True
    assert py_reg["code_sha256"]
    prom = promote_factor_status("py_mom_5", "validated")
    assert prom["status"] == "validated"

    # 4. External CSV/Parquet import (includes B-share row that must be dropped)
    ext_csv = tmp_path / "vendor_alpha.csv"
    days = provider.get_trade_days()
    ext_rows = []
    for d in days[:10]:
        ext_rows.append({"trade_date": d, "ts_code": "600001.SH", "alpha": 1.25})
        ext_rows.append({"trade_date": d, "ts_code": "000001.SZ", "alpha": -0.75})
        ext_rows.append({"trade_date": d, "ts_code": "900901.SH", "alpha": 9.99})  # B-share -> dropped
    pl.DataFrame(ext_rows).write_csv(ext_csv)

    ext_reg = register_factor(
        factor_id="vendor_ext_1",
        name="付费库因子1",
        compute_mode="external_parquet",
        code_or_expr=str(ext_csv),
        source_kind="paid_vendor",
        source_metadata={"vendor": "DemoVendor", "license": "Personal"},
        provider=provider,
    )
    assert ext_reg["audit"]["lookahead_passed"] is True
    assert ext_reg["parquet_rel_path"] is not None

    # 5. All 3 Serendipity signature templates + ADR-14 intraday_strict hard block
    for tid in ("graph_upstream_momentum", "news_positive_catalyst_density", "board_leader_diffusion"):
        s_reg = register_factor(
            factor_id=f"ser_{tid}",
            name=tid,
            compute_mode="serendipity_template",
            code_or_expr=tid,
            params={"template_id": tid},
            provider=provider,
        )
        assert s_reg["audit"]["lookahead_passed"] is True

    # ADR-14 hard block when intraday_strict=True on news_positive_catalyst_density
    with pytest.raises(PermissionError, match="ADR-14"):
        compute_serendipity_template_factor(
            "news_positive_catalyst_density",
            provider,
            params={"intraday_strict": True},
        )

    # Redundancy check: registering duplicate of validated py_mom_5 triggers high_correlation_warning
    dup = dry_run_factor(
        compute_mode="python_code",
        code_or_expr=py_code,
        params={"window": 5},
        provider=provider,
        run_audit=True,
    )
    assert dup["audit"]["redundancy"]["high_correlation_warning"] is True

    # List & detail queries work cleanly
    factors = list_factors()
    assert len(factors) >= 13
    detail = get_factor_detail("py_mom_5")
    assert detail is not None
    assert detail["source_metadata"]["paper"] == "Jegadeesh & Titman 1993"
    assert len(detail["versions"]) == 1


def test_security_and_lookahead_counterexamples_100_percent_blocked(tmp_path: Path) -> None:
    cfg, provider = _build_q1b_fixture(tmp_path)
    panel = provider.get_panel()

    # Counter-example 1: Python shift(-1) lookahead -> HARD RED CARD
    py_shift_neg1 = """
import polars as pl

def compute_factor(data_api, params):
    df = data_api.get_panel(columns=["hfq_close"]).sort(["instrument_id", "trade_day"])
    return df.with_columns(
        (pl.col("hfq_close").shift(-1).over("instrument_id") / pl.col("hfq_close") - 1.0).alias("raw_value")
    ).select(["trade_day", "instrument_id", "raw_value"])
"""
    res_shift = register_factor(
        factor_id="evil_shift_neg1",
        name="未来收益率作弊因子",
        compute_mode="python_code",
        code_or_expr=py_shift_neg1,
        provider=provider,
        auto_promote_if_passed=True,
    )
    assert res_shift["audit"]["lookahead_passed"] is False
    assert res_shift["audit"]["audit_status"] == "blocked"
    assert res_shift["parquet_rel_path"] is None
    assert res_shift["status"] == "draft"
    with pytest.raises(PermissionError, match="ADR-18 hard block"):
        promote_factor_status("evil_shift_neg1", "validated")

    # Counter-example 2: Python full-sample mean() lookahead -> HARD RED CARD
    py_global_mean = """
import polars as pl

def compute_factor(data_api, params):
    df = data_api.get_panel(columns=["hfq_close"])
    return df.with_columns(
        (pl.col("hfq_close") - pl.col("hfq_close").mean().over("instrument_id")).alias("raw_value")
    ).select(["trade_day", "instrument_id", "raw_value"])
"""
    res_gmean = register_factor(
        factor_id="evil_global_mean",
        name="全区间均值泄漏因子",
        compute_mode="python_code",
        code_or_expr=py_global_mean,
        provider=provider,
    )
    assert res_gmean["audit"]["lookahead_passed"] is False
    assert res_gmean["audit"]["audit_status"] == "blocked"
    assert res_gmean["audit"]["lookahead"]["max_abs_diff"] > 1e-9

    # Counter-example 2b: DSL Ts_Delay(close, -1) and Global_Mean(close) -> HARD RED CARD
    dsl_shift = dry_run_factor(
        compute_mode="dsl",
        code_or_expr="Ts_Delay(hfq_close, -1) / hfq_close - 1",
        provider=provider,
        run_audit=True,
    )
    assert dsl_shift["audit"]["lookahead_passed"] is False
    assert dsl_shift["audit"]["audit_status"] == "blocked"

    dsl_gm = dry_run_factor(
        compute_mode="dsl",
        code_or_expr="Global_Mean(hfq_close)",
        provider=provider,
        run_audit=True,
    )
    assert dsl_gm["audit"]["lookahead_passed"] is False
    assert dsl_gm["audit"]["audit_status"] == "blocked"

    # Counter-example 3: AST security blocks dangerous imports & disk writes
    for bad_code in (
        "import os\ndef compute_factor(d, p):\n    os.remove('x.txt')\n",
        "def compute_factor(d, p):\n    open('leak.txt', 'w').write('x')\n",
        "import polars as pl\ndef compute_factor(d, p):\n    d.get_panel().write_parquet('x.parquet')\n",
        "import subprocess\ndef compute_factor(d, p):\n    subprocess.run(['cmd'])\n",
        "def compute_factor(d, p):\n    return ().__class__.__bases__[0].__subclasses__()\n",
    ):
        with pytest.raises(FactorSecurityError):
            audit_python_factor_ast(bad_code)

    # Counter-example 4: Infinite loop terminated cleanly by subprocess timeout (parent unaffected)
    infinite_code = """
def compute_factor(data_api, params):
    while True:
        pass
"""
    with pytest.raises(FactorExecutionTimeoutError):
        run_python_factor_isolated(
            infinite_code,
            panel,
            config=cfg,
            timeout_seconds=1.5,
        )
