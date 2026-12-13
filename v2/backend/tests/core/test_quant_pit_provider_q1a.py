"""Package Q1A core unit tests: Quant Studio config, contracts, schema, DuckDB PIT builder & provider."""
from __future__ import annotations

from datetime import date, datetime, timezone
import json
from pathlib import Path
import sqlite3

import polars as pl
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.db.connection import get_conn, init_db
from app.quant_studio.config import (
    QuantStudioConfig,
    is_a_share_instrument,
    normalize_instrument_id,
)
from app.quant_studio.contracts import (
    AssetClass,
    DataFreq,
    DataPanelProvider,
    FactorComputeMode,
    FactorSpec,
    SampleAdequacyLevel,
    TargetIntent,
    classify_sample_adequacy,
)
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.pit_builder import build_pit_panel_for_year, discover_available_years

pytestmark = pytest.mark.core


def _ts_ms_shanghai(day_str: str) -> int:
    dt = datetime.strptime(day_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def _write_parquet(path: Path, data: dict[str, list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table(data), path)


def _build_synthetic_qdc(qdc_root: Path) -> None:
    """Create a mini QDCData fixture covering all PIT edge cases."""
    days = ["2026-03-31", "2026-04-08", "2026-04-09", "2026-04-10", "2026-04-13"]
    # 1. cn_daily_full (includes normal A-share, delisted A-share, B-share, and .NQ)
    daily_rows: dict[str, list] = {
        "ts": [],
        "symbol": [],
        "open": [],
        "high": [],
        "low": [],
        "close": [],
        "volume": [],
        "amount": [],
        "source": [],
    }
    for idx, d in enumerate(days):
        ts = _ts_ms_shanghai(d)
        # 600519.XSHG: normal trading, one-word limit-up on 2026-04-13
        if d == "2026-04-13":
            o, h, l, c, vol, amt = 110.0, 110.0, 110.0, 110.0, 10000.0, 1100000.0
        else:
            o = h = l = c = 100.0 + idx
            if d == "2026-04-10":
                o, h, l, c = 99.0, 101.0, 98.5, 100.0
            vol, amt = 50000.0, 5000000.0
        for sym, row_vals in [
            ("600519.XSHG", (o, h, l, c, vol, amt)),
            ("000001.XSHE", (10.0 + idx, 10.5 + idx, 9.8 + idx, 10.2 + idx, 0.0 if d == "2026-04-09" else 20000.0, 0.0 if d == "2026-04-09" else 204000.0)),
            ("900901.XSHG", (1.2, 1.3, 1.1, 1.25, 1000.0, 1250.0)),  # SSE B-share -> must exclude
            ("200002.XSHE", (2.2, 2.3, 2.1, 2.25, 1000.0, 2250.0)),  # SZSE B-share -> must exclude
            ("430001.NQ", (5.0, 5.1, 4.9, 5.0, 1000.0, 5000.0)),     # NEEQ -> must exclude
        ]:
            daily_rows["ts"].append(ts)
            daily_rows["symbol"].append(sym)
            daily_rows["open"].append(row_vals[0])
            daily_rows["high"].append(row_vals[1])
            daily_rows["low"].append(row_vals[2])
            daily_rows["close"].append(row_vals[3])
            daily_rows["volume"].append(row_vals[4])
            daily_rows["amount"].append(row_vals[5])
            daily_rows["source"].append("synthetic")
    _write_parquet(qdc_root / "cn_daily_full" / "full" / "2026-04.parquet", daily_rows)

    # 2. cn_adj_factor: 600519 splits on 2026-04-10 (hfq_factor jumps 2.0 -> 2.5)
    _write_parquet(
        qdc_root / "cn_adj_factor" / "full" / "all.parquet",
        {
            "symbol": ["600519.XSHG", "600519.XSHG", "000001.XSHE"],
            "d": [date(1900, 1, 1), date(2026, 4, 10), date(1900, 1, 1)],
            "hfq_factor": [2.0, 2.5, 1.5],
        },
    )

    # 3. cn_valuation_1d
    val_rows: dict[str, list] = {
        "trade_date": [],
        "symbol": [],
        "market_cap": [],
        "circulating_market_cap": [],
        "total_shares": [],
        "circulating_shares": [],
        "pe_ttm": [],
        "pb": [],
        "ps_ttm": [],
        "dividend_yield_ttm": [],
    }
    for d in days:
        for sym, mc, pb in [("600519.XSHG", 2e12, 8.0), ("000001.XSHE", 2e11, 0.8)]:
            val_rows["trade_date"].append(d)
            val_rows["symbol"].append(sym)
            val_rows["market_cap"].append(mc)
            val_rows["circulating_market_cap"].append(mc * 0.8)
            val_rows["total_shares"].append(1e9)
            val_rows["circulating_shares"].append(8e8)
            val_rows["pe_ttm"].append(20.0)
            val_rows["pb"].append(pb)
            val_rows["ps_ttm"].append(5.0)
            val_rows["dividend_yield_ttm"].append(3.0)
    _write_parquet(qdc_root / "cn_valuation_1d" / "full" / "2026-04.parquet", val_rows)

    # 4. cn_float_shares
    _write_parquet(
        qdc_root / "cn_float_shares" / "full" / "2026-04.parquet",
        {
            "trade_date": days * 2,
            "symbol": ["600519.XSHG"] * len(days) + ["000001.XSHE"] * len(days),
            "float_shares": [8e8] * len(days) + [5e8] * len(days),
            "free_float_shares": [5e8] * len(days) + [4e8] * len(days),
        },
    )

    # 5. cn_financial_indicator: 2025 annual report announced on 2026-04-10 (invisible on 2026-04-09!)
    _write_parquet(
        qdc_root / "cn_financial_indicator" / "full" / "2026-03.parquet",
        {
            "SECUCODE": ["600519.SH", "600519.SH", "000001.SZ"],
            "REPORT_DATE": ["2025-09-30 00:00:00", "2025-12-31 00:00:00", "2025-12-31 00:00:00"],
            "NOTICE_DATE": ["2025-10-25 00:00:00", "2026-04-10 00:00:00", "2026-04-10 00:00:00"],
            "UPDATE_DATE": ["2025-10-25 00:00:00", "2026-04-10 00:00:00", "2026-04-10 00:00:00"],
            "ROEJQ": [21.0, 32.5, 11.2],
            "EPSJB": [40.0, 68.0, 2.4],
            "BPS": [180.0, 205.0, 22.0],
            "TOTALOPERATEREVETZ": [12.0, 18.5, 4.5],
            "PARENTNETPROFITTZ": [13.0, 20.0, 5.0],
        },
    )

    # 6. cn_estimates/eps_pit_events: visible_from=2026-04-10 (invisible on 2026-04-09!)
    _write_parquet(
        qdc_root / "cn_estimates" / "eps_pit_events" / "full" / "2026-04.parquet",
        {
            "symbol": ["600519.XSHG", "600519.XSHG"],
            "visible_from": [date(2026, 3, 20), date(2026, 4, 10)],
            "eps": [70.0, 75.5],
            "prev_eps": [68.0, 70.0],
        },
    )

    # 7. cn_sw_index/index_member_history: 600519 switches industry on 2026-04-10
    _write_parquet(
        qdc_root / "cn_sw_index" / "index_member_history" / "full" / "all.parquet",
        {
            "l1_code": ["801120.SI", "801780.SI", "801780.SI"],
            "l1_name": ["食品饮料", "银行", "银行"],
            "l2_code": ["801125.SI", "801783.SI", "801783.SI"],
            "l2_name": ["白酒Ⅱ", "股份制银行Ⅱ", "股份制银行Ⅱ"],
            "l3_code": ["851251.SI", "857831.SI", "857831.SI"],
            "l3_name": ["白酒Ⅲ", "股份制银行Ⅲ", "股份制银行Ⅲ"],
            "symbol": ["600519.XSHG", "600519.XSHG", "000001.XSHE"],
            "in_date": ["20010827", "20260410", "19910403"],
            "out_date": ["20260410", None, None],
        },
    )

    # 8. cn_index_cons: month-end snapshots 2026-02-27 and 2026-03-31
    # On 2026-03-31, strictly prior month-end is 2026-02-27 (weight=5.0);
    # On 2026-04-08+, strictly prior month-end is 2026-03-31 (weight=6.2).
    _write_parquet(
        qdc_root / "cn_index_cons" / "full" / "all.parquet",
        {
            "trade_date": [date(2026, 2, 27), date(2026, 3, 31), date(2026, 3, 31)],
            "index_code": ["000300", "000300", "000905"],
            "component_code": ["600519", "600519", "000001"],
            "exchange": ["上海证券交易所", "上海证券交易所", "深圳证券交易所"],
            "weight": [5.0, 6.2, 1.5],
        },
    )

    # 9. cn_st, cn_suspend, cn_limit_flag/limits, listing_identity
    _write_parquet(
        qdc_root / "cn_st" / "full" / "all.parquet",
        {
            "ts_code": ["000001.SZ"],
            "st_start": [date(2026, 4, 10)],
            "st_end": [date(2026, 4, 13)],
        },
    )
    _write_parquet(
        qdc_root / "cn_suspend" / "full" / "all.parquet",
        {
            "ts_code": ["000001.SZ"],
            "suspend_date": [date(2026, 4, 9)],
            "resume_date": [date(2026, 4, 10)],
        },
    )
    _write_parquet(
        qdc_root / "cn_limit_flag" / "limits" / "full" / "2026-04.parquet",
        {
            "date": [date(2026, 4, 10), date(2026, 4, 13)],
            "symbol": ["600519.XSHG", "600519.XSHG"],
            "pre_close": [102.0, 100.0],
            "up_limit": [112.2, 110.0],
            "down_limit": [91.8, 90.0],
            "limit_status": ["finite", "finite"],
        },
    )
    _write_parquet(
        qdc_root / "cn_governance" / "listing_identity" / "full" / "all.parquet",
        {
            "symbol": ["600519.XSHG", "000001.XSHE"],
            "name": ["贵州茅台", "平安银行"],
            "listing_date": [date(2001, 8, 27), date(1991, 4, 3)],
        },
    )
    _write_parquet(
        qdc_root / "cn_index_1d" / "full" / "2026-04.parquet",
        {
            "ts": [_ts_ms_shanghai(d) for d in days],
            "symbol": ["000300.XSHG"] * len(days),
            "open": [4000.0, 4010.0, 4020.0, 4050.0, 4100.0],
            "high": [4020.0, 4030.0, 4040.0, 4080.0, 4120.0],
            "low": [3990.0, 4000.0, 4010.0, 4040.0, 4090.0],
            "close": [4000.0, 4020.0, 4010.0, 4070.0, 4110.0],
            "volume": [1e9] * len(days),
            "amount": [1e11] * len(days),
        },
    )


def test_config_guards_and_symbol_normalization(tmp_path: Path) -> None:
    qdc = tmp_path / "QDCData"
    qdc.mkdir()

    # Lake inside QDCData must be rejected
    with pytest.raises(ValueError, match="must not point inside"):
        QuantStudioConfig(
            qdc_root=qdc,
            quant_lake_root=qdc / "quant_lake",
            market_db_path=None,
            app_db_path=tmp_path / "app.sqlite",
        )

    # Lake inside personal Obsidian vault must be rejected
    with pytest.raises(ValueError, match="personal Obsidian vault"):
        QuantStudioConfig(
            qdc_root=qdc,
            quant_lake_root=Path("D:/个人知识库/quant_lake"),
            market_db_path=None,
            app_db_path=tmp_path / "app.sqlite",
        )

    assert normalize_instrument_id("600519.SH") == "600519.XSHG"
    assert normalize_instrument_id("SZ.000001") == "000001.XSHE"
    assert normalize_instrument_id("920873.BJ") == "920873.XBSE"
    assert normalize_instrument_id("600519", exchange_hint="上海证券交易所") == "600519.XSHG"
    # B-shares and .NQ rejected by default
    assert normalize_instrument_id("900901.XSHG") is None
    assert normalize_instrument_id("200002.SZ") is None
    assert normalize_instrument_id("430001.NQ") is None
    assert is_a_share_instrument("688535.XSHG") is True
    assert is_a_share_instrument("900901.XSHG") is False


def test_contracts_and_sample_adequacy_guard() -> None:
    spec = FactorSpec(
        factor_id="test_mom_20",
        name="20日动量",
        compute_mode=FactorComputeMode.DSL,
        input_freq=DataFreq.D1,
        asset_scope=AssetClass.CN_STOCK,
        code_or_expr="Ts_Mean(ret_1d, 20)",
    )
    assert spec.factor_id == "test_mom_20"
    intent = TargetIntent(
        trade_day="2026-04-10",
        instrument_id="600519.XSHG",
        target_weight=0.1,
    )
    assert intent.asset_class == AssetClass.CN_STOCK

    short_g = classify_sample_adequacy(225)
    assert short_g["level"] == SampleAdequacyLevel.SHORT_SAMPLE_PROTOTYPE.value
    assert short_g["ml_live_allowed"] is False

    mid_g = classify_sample_adequacy(500)
    assert mid_g["level"] == SampleAdequacyLevel.LIMITED_WARNING.value

    full_g = classify_sample_adequacy(1000)
    assert full_g["level"] == SampleAdequacyLevel.SUFFICIENT.value


def test_schema_quant_tables_idempotent_and_trial_ledger_immutable(monkeypatch, tmp_path: Path) -> None:
    app_db = tmp_path / "serendipity_app_q1a.sqlite"
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", "0")

    init_db()
    conn = get_conn()
    try:
        # Insert a subjective row in an existing table to verify idempotent init_db() preserves it
        conn.execute(
            """
            INSERT INTO standard_object_v2 (
                object_id, kind, name, definition, identity_hash, identity_json, aliases_json, evidence_json, created_at, updated_at
            ) VALUES ('obj_keep_1', 'organization', 'TestOrg', 'def', 'h1', '{}', '[]', '[]', '2026-04-10T00:00:00Z', '2026-04-10T00:00:00Z')
            """
        )
        conn.execute(
            """
            INSERT INTO quant_trial_ledger_v1 (
                trial_id, strategy_family_id, trial_kind, params_hash, trading_days, created_at
            ) VALUES ('trial_1', 'fam_a', 'backtest', 'abc123', 225, '2026-04-10T00:00:00Z')
            """
        )
        conn.commit()
    finally:
        conn.close()

    # Re-running init_db() must be 100% idempotent and preserve existing rows
    init_db()
    conn = get_conn()
    try:
        assert conn.execute("SELECT COUNT(*) FROM standard_object_v2 WHERE object_id='obj_keep_1'").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM quant_trial_ledger_v1 WHERE trial_id='trial_1'").fetchone()[0] == 1
        # Trial ledger must reject hard DELETE via trigger
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            conn.execute("DELETE FROM quant_trial_ledger_v1 WHERE trial_id='trial_1'")
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()


def test_pit_builder_and_provider_zero_lookahead_and_bridges(monkeypatch, tmp_path: Path) -> None:
    from app.db import connection as db_connection

    qdc_root = tmp_path / "QDCData"
    lake_root = tmp_path / "quant_lake"
    app_db = db_connection.get_v2_db_path()
    _build_synthetic_qdc(qdc_root)

    init_db()

    # Seed frozen news & matching network snapshot in isolated app_db to test RO bridges
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO news_policy_raw_v2 (
                news_id, published_at, event_date, title, stock_code, source_id, fetched_at, raw_hash
            ) VALUES
                ('n_day_only', NULL, '2026-04-10', 'Day-level news', '600519.SH', 'imai_news', '2026-04-10T12:00:00Z', 'rh1'),
                ('n_intraday', '2026-04-10 10:15:00', '2026-04-10', 'Intraday news', '000001.SZ', 'cls', '2026-04-10T10:16:00Z', 'rh2')
            """
        )
        conn.execute(
            """
            INSERT INTO standard_object_v2 (
                object_id, kind, name, definition, identity_hash, identity_json, aliases_json, evidence_json, created_at, updated_at
            ) VALUES
                ('obj_up', 'organization', 'Upstream', 'u', 'hu', '{"instrument_id":"600519.XSHG"}', '[]', '[]', '2026-04-10T00:00:00Z', '2026-04-10T00:00:00Z'),
                ('obj_dn', 'organization', 'Downstream', 'd', 'hd', '{"instrument_id":"000001.XSHE"}', '[]', '[]', '2026-04-10T00:00:00Z', '2026-04-10T00:00:00Z')
            """
        )
        conn.execute(
            """
            INSERT INTO matching_network_snapshot_v2 (revision, network_id, payload_json, created_at)
            VALUES (1, 'net_1', ?, '2026-04-10T00:00:00Z')
            """,
            (
                json.dumps(
                    {
                        "bindings": [],
                        "graph": {
                            "edges": [
                                {
                                    "source_object_id": "obj_up",
                                    "target_object_id": "obj_dn",
                                    "relation_type": "supplies",
                                    "weight": 1.0,
                                }
                            ]
                        },
                    }
                ),
            ),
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
    assert discover_available_years(qdc_root) == [2026]

    summary = build_pit_panel_for_year(2026, config=cfg)
    assert summary["year"] == 2026
    assert summary["instrument_count"] == 2  # B-shares & .NQ excluded!
    assert summary["trading_days"] == 5
    assert summary["index_cons_mode"] == "month_end_ffill"

    provider = QdcDuckDbPanelProvider(cfg)
    assert isinstance(provider, DataPanelProvider)

    panel = provider.get_panel()
    assert set(panel["instrument_id"].unique().to_list()) == {"600519.XSHG", "000001.XSHE"}

    def _row(day: str, inst: str) -> dict:
        sub = panel.filter((pl.col("trade_day") == day) & (pl.col("instrument_id") == inst))
        assert sub.height == 1
        return sub.to_dicts()[0]

    # 1. PIT financials ASOF JOIN: 2026-04-10 notice_date MUST NOT be visible on 2026-04-09!
    r_0409 = _row("2026-04-09", "600519.XSHG")
    r_0410 = _row("2026-04-10", "600519.XSHG")
    assert r_0409["fin_notice_date"] == "2025-10-25"
    assert r_0409["fin_roe_jq"] == pytest.approx(21.0)
    assert r_0410["fin_notice_date"] == "2026-04-10"
    assert r_0410["fin_roe_jq"] == pytest.approx(32.5)

    # 2. PIT estimates ASOF JOIN: visible_from=2026-04-10 invisible on 2026-04-09, visible on 2026-04-10
    assert r_0409["est_visible_from"] == "2026-03-20"
    assert r_0409["est_event_eps"] == pytest.approx(70.0)
    assert r_0410["est_visible_from"] == "2026-04-10"
    assert r_0410["est_event_eps"] == pytest.approx(75.5)

    # 3. Shenwan historical industry switches exactly on 2026-04-10
    assert r_0409["sw_l1_name"] == "食品饮料"
    assert r_0410["sw_l1_name"] == "银行"

    # 4. Month-end index constituent forward-fill (strictly snap_date < trade_date, ADR-19)
    r_0331 = _row("2026-03-31", "600519.XSHG")
    r_0408 = _row("2026-04-08", "600519.XSHG")
    assert r_0331["index_cons_mode"] == "month_end_ffill"
    assert r_0331["index_cons_asof_date"] == "2026-02-27"
    assert r_0331["w_000300"] == pytest.approx(5.0)
    assert r_0408["index_cons_asof_date"] == "2026-03-31"
    assert r_0408["w_000300"] == pytest.approx(6.2)

    # 5. Adjustment factor ASOF JOIN on ex-date 2026-04-10
    assert r_0409["hfq_factor"] == pytest.approx(2.0)
    assert r_0410["hfq_factor"] == pytest.approx(2.5)
    assert r_0410["hfq_close"] == pytest.approx(100.0 * 2.5)

    # 6. ST, suspend, limit-up & one-word limit-up tradability masks
    p_0409 = _row("2026-04-09", "000001.XSHE")
    p_0410 = _row("2026-04-10", "000001.XSHE")
    r_0413 = _row("2026-04-13", "600519.XSHG")
    assert p_0409["is_suspended"] == 1
    assert p_0409["is_tradable"] == 0
    assert p_0409["is_st"] == 0
    assert p_0410["is_suspended"] == 0
    assert p_0410["is_st"] == 1
    assert p_0410["is_tradable"] == 1
    assert r_0413["is_limit_up"] == 1
    assert r_0413["is_one_word_limit_up"] == 1

    # 7. Direct PIT query methods
    fin_0409 = provider.get_pit_financials("2026-04-09")
    assert fin_0409.filter(pl.col("instrument_id") == "600519.XSHG")["roe_jq"][0] == pytest.approx(21.0)
    est_0409 = provider.get_pit_estimates("2026-04-09")
    assert est_0409.filter(pl.col("instrument_id") == "600519.XSHG")["eps"][0] == pytest.approx(70.0)

    # 8. Universe mask for HS300
    hs300_mask = provider.get_universe_mask("HS300", start_date="2026-04-08", end_date="2026-04-10")
    assert hs300_mask.filter(pl.col("in_universe"))["instrument_id"].unique().to_list() == ["600519.XSHG"]

    # 9. Read-only Serendipity bridges: graph, market regime, ADR-14 news
    adj = provider.get_graph_adjacency()
    assert adj.height == 1
    assert adj["upstream_instrument_id"][0] == "600519.XSHG"
    assert adj["downstream_instrument_id"][0] == "000001.XSHE"

    regime = provider.get_market_regime_series()
    assert regime.height == 5
    assert set(regime.columns) >= {"trade_day", "regime_score", "regime_label"}

    news_eod = provider.get_frozen_news_signals(mode="eod_research", intraday_strict=False)
    assert news_eod.height == 2
    day_only_row = news_eod.filter(pl.col("instrument_id") == "600519.XSHG")
    assert day_only_row["intraday_usable"][0] is False

    # ADR-14 hard block on intraday_strict=True when mode != 'intraday'
    news_strict_blocked = provider.get_frozen_news_signals(mode="eod_research", intraday_strict=True)
    assert news_strict_blocked.height == 0

    news_intraday_only = provider.get_frozen_news_signals(mode="intraday", intraday_strict=True)
    assert news_intraday_only["instrument_id"].to_list() == ["000001.XSHE"]
    assert news_intraday_only["intraday_usable"][0] is True
