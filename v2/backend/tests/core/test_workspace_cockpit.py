"""Core unit tests for SOP 17 Package W0: Workbench Command Center & Personal Watchlist APIs."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import sys

from fastapi import HTTPException
import numpy as np
import polars as pl
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.api import workspace_cockpit as api_mod
from app.db.connection import get_conn, init_db
from app.domains.catalog import list_domains
from app.main import create_app
from app.object_graph.service import domain_context
from app.platform_data.market_store import (
    append_table_revisions,
    connect_rw,
    initialize_market_store,
)
from app.platform_data.queries.market_pulse import (
    CORE_BROAD_INDICES,
    get_market_pulse,
)
from app.quant_studio.config import QuantStudioConfig
from app.quant_studio.factor_catalog_qdc import LITE_BARRA_STYLE_SPECS
from app.research_lab.planning import seal
from app.workspace.cockpit_service import (
    get_command_strip,
    get_cross_domain_pulse,
    get_quant_pulse,
)
from app.workspace.watchlist_service import (
    delete_watchlist_item,
    list_watchlist,
    upsert_watchlist_item,
)

pytestmark = pytest.mark.core


def _insert_pub(conn: sqlite3.Connection, domain: str, batch_key: str, min_day: str, max_day: str, inserted: int) -> int:
    cur = conn.execute(
        """
        INSERT INTO dataset_publication (
            domain, batch_key, fingerprint, manifest_json, source_min_day, source_max_day,
            inserted, revised, unchanged
        ) VALUES (?, ?, ?, '{}', ?, ?, ?, 0, 0)
        """,
        (domain, batch_key, f"fp-{batch_key}", min_day, max_day, inserted),
    )
    return int(cur.lastrowid)


def _build_isolated_market_db(path: Path, *, omit_star50_last_day: bool = False) -> list[str]:
    initialize_market_store(path)
    conn = connect_rw(path)
    # 12 trading days: 2026-11-23 .. 2026-12-08 (weekdays)
    start = date(2026, 11, 23)
    days: list[str] = []
    cur = start
    while len(days) < 12:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur += timedelta(days=1)

    try:
        pub_id_cal = _insert_pub(conn, "identity_calendar", "cal-1", days[0], days[-1], 20)
        append_table_revisions(
            conn,
            publication_id=pub_id_cal,
            table="instrument_identity",
            key_cols=("instrument_id",),
            val_cols=("code6", "market", "name", "listing_date", "status", "is_a_share", "predecessor_json"),
            rows=[
                ("600519.XSHG", "600519", "SH", "贵州茅台", "2001-08-27", "active", 1, "[]"),
                ("000001.XSHE", "000001", "SZ", "平安银行", "1991-04-03", "active", 1, "[]"),
            ],
        )
        append_table_revisions(
            conn,
            publication_id=pub_id_cal,
            table="trade_calendar",
            key_cols=("exchange", "trade_day"),
            val_cols=("is_open", "pretrade_day", "nexttrade_day", "confirmed"),
            rows=[
                ("SSE", d, 1, days[i - 1] if i > 0 else None, days[i + 1] if i + 1 < len(days) else None, 1)
                for i, d in enumerate(days)
            ],
        )

        pub_ref = _insert_pub(conn, "reference_events", "ref-1", days[0], days[-1], 2)
        append_table_revisions(
            conn,
            publication_id=pub_ref,
            table="stock_adj_factor",
            key_cols=("instrument_id", "effective_day"),
            val_cols=("hfq_factor",),
            rows=[
                ("600519.XSHG", days[0], 1.0),
                ("000001.XSHE", days[0], 1.0),
            ],
        )

        # Stock daily bars
        pub_sd = _insert_pub(conn, "stock_daily", "sd-1", days[0], days[-1], len(days) * 2)
        sd_rows = []
        for idx, d in enumerate(days):
            c_mt = 1500.0 + idx * 10.0
            sd_rows.append(("600519.XSHG", d, c_mt - 5, c_mt + 8, c_mt - 9, c_mt, 2_000_000.0, c_mt * 2_000_000.0))
            c_pa = 10.0 + idx * 0.1
            sd_rows.append(("000001.XSHE", d, c_pa, c_pa + 0.1, c_pa - 0.1, c_pa, 50_000_000.0, c_pa * 50_000_000.0))
        append_table_revisions(
            conn,
            publication_id=pub_sd,
            table="stock_daily",
            key_cols=("instrument_id", "trade_day"),
            val_cols=("open", "high", "low", "close", "volume_shares", "amount_yuan"),
            rows=sd_rows,
        )

        # Valuation & Mainflow for 600519 on latest day
        pub_vm = _insert_pub(conn, "valuation_mainflow", "vm-1", days[0], days[-1], 4)
        append_table_revisions(
            conn,
            publication_id=pub_vm,
            table="stock_valuation_daily",
            key_cols=("instrument_id", "trade_day"),
            val_cols=("close", "pe_ttm", "pb", "ps_ttm", "market_cap", "circulating_market_cap", "total_shares", "circulating_shares"),
            rows=[
                ("600519.XSHG", days[-1], 1610.0, 22.5, 8.1, 11.2, 2.0e12, 2.0e12, 1.25e9, 1.25e9),
            ],
        )
        append_table_revisions(
            conn,
            publication_id=pub_vm,
            table="stock_mainflow_daily",
            key_cols=("instrument_id", "trade_day"),
            val_cols=("main_net_amount", "main_net_ratio", "mega_net_amount", "mega_net_ratio", "large_net_amount", "large_net_ratio"),
            rows=[
                ("600519.XSHG", d, 1.25e8, 4.2, 8.0e7, 2.7, 4.5e7, 1.5)
                for d in days[-5:]
            ],
        )

        # Financial current for 600519
        pub_fin = _insert_pub(conn, "financial_current", "fin-1", "2026-09-30", "2026-09-30", 1)
        append_table_revisions(
            conn,
            publication_id=pub_fin,
            table="stock_financial_current",
            key_cols=("instrument_id", "report_period"),
            val_cols=(
                "report_type", "notice_date", "update_date", "currency", "listed_at_report_date",
                "sales_gross_margin_pct", "sales_net_margin_pct", "debt_to_assets_pct",
                "total_operating_revenue_yoy_pct", "parent_netprofit_yoy_pct", "weighted_roe_pct",
            ),
            rows=[
                ("600519.XSHG", "2026-09-30", "Q3", "2026-10-25", "2026-10-26", "CNY", 1, 91.5, 52.0, 19.0, 14.5, 15.2, 24.8),
            ],
        )

        # Limit status for 600519
        pub_lim = _insert_pub(conn, "limit_status", "lim-1", days[-1], days[-1], 1)
        append_table_revisions(
            conn,
            publication_id=pub_lim,
            table="stock_limit_status",
            key_cols=("instrument_id", "trade_day"),
            val_cols=(
                "trading_state", "close_limit_up", "close_limit_down", "touched_up", "touched_down",
                "pct_chg", "limit_up_time", "board_start_time", "limit_up_streak", "tag", "sector",
            ),
            rows=[("600519.XSHG", days[-1], "normal", 0, 0, 0, 0, 1.35, None, None, None, None, "白酒")],
        )

        # 9 Core Broad Indices
        pub_idx = _insert_pub(conn, "index_daily", "idx-1", days[0], days[-1], len(days) * len(CORE_BROAD_INDICES))
        idx_rows = []
        base_map = {
            "000001.XSHG": (3200.0, 10.0),
            "399001.XSHE": (10500.0, 35.0),
            "399006.XSHE": (2100.0, 15.0),
            "000300.XSHG": (3900.0, 20.0),
            "000905.XSHG": (5600.0, 25.0),
            "000852.XSHG": (6000.0, 10.0),
            "000688.XSHG": (1000.0, 12.0),
            "000016.XSHG": (2600.0, 15.0),
            "000510.XSHG": (4500.0, 18.0),
        }
        for code, _, _ in CORE_BROAD_INDICES:
            base, step = base_map[code]
            for i, d in enumerate(days):
                if omit_star50_last_day and code == "000688.XSHG" and i == len(days) - 1:
                    continue
                c = base + i * step
                idx_rows.append((code, d, c - 2.0, c + 4.0, c - 4.0, c, 1e9, 1e11))
        append_table_revisions(
            conn,
            publication_id=pub_idx,
            table="index_daily",
            key_cols=("index_code", "trade_day"),
            val_cols=("open", "high", "low", "close", "volume", "amount"),
            rows=idx_rows,
        )

        # Overseas global_index & us_futures (note different source_observed trade_days!)
        pub_ovs = _insert_pub(conn, "overseas_macro", "ovs-1", days[-3], days[-2], 22)
        ovs_rows = [
            ("global_index", "GSPC", days[-3], "标普500", 6000.0, None, "index_points"),
            ("global_index", "GSPC", days[-2], "标普500", 6060.0, None, "index_points"),
            ("global_index", "IXIC", days[-3], "纳斯达克综合", 19000.0, None, "index_points"),
            ("global_index", "IXIC", days[-2], "纳斯达克综合", 19190.0, None, "index_points"),
            ("global_index", "HSI", days[-4], "恒生指数", 20000.0, None, "index_points"),
            ("global_index", "HSI", days[-3], "恒生指数", 20200.0, None, "index_points"),
            ("us_futures", "GC", days[-3], "黄金", 2650.0, None, "贵金属"),
            ("us_futures", "GC", days[-2], "黄金", 2676.5, None, "贵金属"),
            ("us_futures", "CL", days[-3], "WTI原油", 70.0, None, "能源"),
            ("us_futures", "CL", days[-2], "WTI原油", 69.3, None, "能源"),
        ]
        append_table_revisions(
            conn,
            publication_id=pub_ovs,
            table="overseas_market_daily",
            key_cols=("category", "symbol", "trade_day"),
            val_cols=("name", "close", "value", "unit"),
            rows=ovs_rows,
        )
        conn.commit()
    finally:
        conn.close()
    return days


def _build_isolated_quant_lake(lake_root: Path, n_days: int = 30, n_stocks: int = 25) -> list[str]:
    pit_dir = lake_root / "pit_panels"
    factors_dir = lake_root / "factors"
    pit_dir.mkdir(parents=True, exist_ok=True)
    factors_dir.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(42)
    start = date(2026, 10, 20)
    days: list[str] = []
    cur = start
    while len(days) < n_days:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur += timedelta(days=1)

    iids = [f"600{100 + i:03d}.XSHG" for i in range(n_stocks)]
    pit_rows: dict[str, list] = {
        "trade_day": [],
        "instrument_id": [],
        "ret_1d": [],
        "amount_yuan": [],
    }
    for d_idx, td in enumerate(days):
        mkt_shift = 0.008 if d_idx % 3 == 0 else (-0.006 if d_idx % 3 == 1 else 0.001)
        for s_idx, iid in enumerate(iids):
            ret = mkt_shift + (s_idx - n_stocks / 2.0) * 0.0008 + float(rng.normal(0, 0.004))
            pit_rows["trade_day"].append(td)
            pit_rows["instrument_id"].append(iid)
            pit_rows["ret_1d"].append(ret)
            pit_rows["amount_yuan"].append(float(1e8 * (1.0 + 0.1 * (s_idx % 5))))

    pl.DataFrame(pit_rows).write_parquet(pit_dir / "2026.parquet")

    for spec_idx, spec in enumerate(LITE_BARRA_STYLE_SPECS):
        fid = str(spec["factor_id"])
        f_rows: dict[str, list] = {"trade_day": [], "instrument_id": [], "raw_value": []}
        for td in days:
            for s_idx, iid in enumerate(iids):
                sign = 1.0 if spec_idx % 2 == 0 else -1.0
                val = sign * float(s_idx) + float(rng.normal(0, 0.05))
                f_rows["trade_day"].append(td)
                f_rows["instrument_id"].append(iid)
                f_rows["raw_value"].append(val)
        f_out = factors_dir / fid
        f_out.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(f_rows).write_parquet(f_out / "v1.parquet")

    return days


def test_schema_table_count_and_routes_and_sealed_isolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app_db = tmp_path / "app.sqlite"
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", "0")
    init_db(include_legacy=False)

    conn = get_conn()
    try:
        tables = {
            str(r[0])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        assert "user_watchlist_item_v1" in tables
        assert len(tables) == 84
        indexes = {
            str(r[0])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='user_watchlist_item_v1'"
            ).fetchall()
        }
        assert "idx_user_watchlist_group_sort" in indexes
    finally:
        conn.close()

    sealed_before = {
        m
        for m in sys.modules
        if "research_team_" in m or m in ("app.api.research_lab", "app.api.research_result_dialogue")
    }
    app = create_app()
    sealed_after = {
        m
        for m in sys.modules
        if "research_team_" in m or m in ("app.api.research_lab", "app.api.research_result_dialogue")
    }
    api_paths = {
        (getattr(r, "path", ""), tuple(sorted(getattr(r, "methods", set()) - {"HEAD", "OPTIONS"})))
        for r in app.routes
        if getattr(r, "path", "").startswith("/api/v2")
    }
    api_route_count = sum(1 for r in app.routes if getattr(r, "path", "").startswith("/api/v2"))
    assert api_route_count == 314
    expected_workspace = {
        ("/api/v2/workspace/command-strip", ("GET",)),
        ("/api/v2/workspace/market-pulse", ("GET",)),
        ("/api/v2/workspace/cross-domain-pulse", ("GET",)),
        ("/api/v2/workspace/quant-pulse", ("GET",)),
        ("/api/v2/workspace/watchlist", ("GET",)),
        ("/api/v2/workspace/watchlist", ("POST",)),
        ("/api/v2/workspace/watchlist/{item_id}", ("DELETE",)),
    }
    assert expected_workspace.issubset(api_paths)
    sealed_routes = [
        getattr(r, "path", "")
        for r in app.routes
        if getattr(r, "path", "").startswith(("/api/v2/research-lab", "/api/v2/research-team"))
    ]
    assert sealed_routes == []
    assert sealed_after - sealed_before == set()


def test_market_pulse_broad_indices_scissors_overseas_and_null_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    market_db = tmp_path / "qdc_market.sqlite"
    days = _build_isolated_market_db(market_db, omit_star50_last_day=True)
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(market_db))

    res = get_market_pulse(trade_date=days[-1], store_path=market_db)
    assert res["writes_performed"] is False
    assert res["llm_calls"] == 0
    assert res["formal_score_impact"] is False
    assert res["trade_date"] == days[-1]
    assert res["index_platform_updated_at"] is not None
    assert res["overseas_platform_updated_at"] is not None
    assert len(res["broad_indices"]) == 9

    by_code = {item["index_code"]: item for item in res["broad_indices"]}
    hs300 = by_code["000300.XSHG"]
    zz1000 = by_code["000852.XSHG"]
    star50 = by_code["000688.XSHG"]

    assert hs300["status"] == "available"
    assert hs300["pct_1d"] is not None
    assert hs300["pct_5d"] is not None
    assert len(hs300["sparkline_10d"]) == 10
    assert zz1000["status"] == "available"

    # ADR-02: Missing STAR50 on target day MUST stay None (never 0-filled!)
    assert star50["status"] == "missing"
    assert star50["observed_on_target_day"] is False
    assert star50["close"] is None
    assert star50["pct_1d"] is None
    assert star50["pct_5d"] is None
    assert star50["latest_available_day"] == days[-2]

    # Large vs Small scissor populated; Value vs STAR scissor must stay None because STAR50 is missing
    lvs = res["scissors"]["large_vs_small"]
    assert lvs["diff_1d_pct"] == round(hs300["pct_1d"] - zz1000["pct_1d"], 2)
    assert lvs["diff_5d_pct"] == round(hs300["pct_5d"] - zz1000["pct_5d"], 2)
    vvs = res["scissors"]["value_vs_star"]
    assert vvs["diff_1d_pct"] is None
    assert vvs["diff_5d_pct"] is None

    # Overseas items carry source_calendar="source_observed", formal_score_impact=False, distinct trade_days
    g_map = {item["symbol"]: item for item in res["overseas"]["global_indices"]}
    f_map = {item["symbol"]: item for item in res["overseas"]["us_futures"]}
    assert g_map["GSPC"]["trade_day"] == days[-2]
    assert g_map["GSPC"]["prev_trade_day"] == days[-3]
    assert g_map["GSPC"]["pct_1d"] == 1.0
    assert g_map["GSPC"]["source_calendar"] == "source_observed"
    assert g_map["GSPC"]["formal_score_impact"] is False
    assert g_map["HSI"]["trade_day"] == days[-3]
    assert g_map["DJI"]["status"] == "missing"
    assert g_map["DJI"]["close"] is None
    assert g_map["DJI"]["pct_1d"] is None
    assert f_map["GC"]["pct_1d"] == 1.0
    assert f_map["CL"]["pct_1d"] == -1.0
    assert f_map["NG"]["status"] == "missing"

    # Route handler check
    route_resp = api_mod.workspace_market_pulse(trade_date=days[-1])
    assert route_resp.ok is True
    assert route_resp.data is not None
    assert route_resp.data["trade_date"] == days[-1]

    # Graceful degradation when market DB is missing
    missing_res = get_market_pulse(store_path=tmp_path / "does_not_exist.sqlite")
    assert missing_res["status"] == "unavailable"
    assert missing_res["writes_performed"] is False
    assert missing_res["llm_calls"] == 0


def test_command_strip_five_pulses_and_graceful_qdc_degrade(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_db = tmp_path / "app.sqlite"
    market_db = tmp_path / "qdc_market.sqlite"
    days = _build_isolated_market_db(market_db)
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(market_db))
    init_db(include_legacy=False)

    # Create synthetic QDCData parquet ahead of market DB by 1 day (days[-1] + 1 day)
    qdc_root = tmp_path / "qdc_source"
    daily_dir = qdc_root / "cn_daily_full" / "full"
    daily_dir.mkdir(parents=True, exist_ok=True)
    next_day = date.fromisoformat(days[-1]) + timedelta(days=1)
    ts_ms = int(datetime(next_day.year, next_day.month, next_day.day, 15, 0, tzinfo=timezone.utc).timestamp() * 1000)
    pq.write_table(pa.table({"ts": pa.array([ts_ms], type=pa.int64()), "symbol": ["600519.SH"]}), daily_dir / "2026-12.parquet")

    # Seed app DB: news inbox (3 recent, 1 navigated -> 2 pending), research basket (1 due unsettled), paper portfolio (1 pending EOD + 2 pending orders)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn = get_conn()
    try:
        for i in range(3):
            conn.execute(
                """
                INSERT INTO news_policy_raw_v2 (news_id, event_date, title, source_id, fetched_at)
                VALUES (?, ?, ?, 'cls', ?)
                """,
                (f"news_{i}", days[-1], f"新闻标题 {i}", now_iso),
            )
        conn.execute(
            """
            INSERT INTO news_screening_run_v2 (run_key, news_id, input_json, status, created_at, updated_at)
            VALUES ('rk_0', 'news_0', '{}', 'complete', 1.0, 1.0)
            """
        )
        conn.execute(
            """
            INSERT INTO research_event_v2 (research_event_id, event_time, event_type, status, created_at)
            VALUES ('ev_due', ?, 'theme_signal', 'active', ?)
            """,
            (f"{days[0]}T15:00:00+08:00", now_iso),
        )
        conn.execute(
            """
            INSERT INTO research_basket_v2 (research_event_id, stock_code, weight, entry_trade_date, created_at)
            VALUES ('ev_due', '600519', 1.0, ?, ?)
            """,
            (days[0], now_iso),
        )
        conn.execute(
            """
            INSERT INTO quant_paper_portfolio_v1 (
                portfolio_id, name, strategy_id, latest_trade_day, status, created_at, updated_at
            ) VALUES ('paper_1', '测试模拟盘', 'strat_1', ?, 'active', ?, ?)
            """,
            (days[-2], now_iso, now_iso),
        )
        for j in range(2):
            conn.execute(
                """
                INSERT INTO quant_paper_order_v1 (
                    order_id, portfolio_id, signal_day, instrument_id, side, status, created_at, updated_at
                ) VALUES (?, 'paper_1', ?, '600519.XSHG', 'buy', 'pending_next_day', ?, ?)
                """,
                (f"ord_{j}", days[-2], now_iso, now_iso),
            )
        conn.commit()
    finally:
        conn.close()

    # Seed single-agent sessions dir: 1 awaiting_approval, 1 open research, 1 closed
    sa_root = tmp_path / "single_agent"
    s1 = sa_root / "session-approval"
    s1.mkdir(parents=True)
    method_obj = {"version": "v1", "files": {}}
    plan_payload = {"research_purpose": "test", "method": method_obj}
    plan_payload["plan_id"] = seal(plan_payload)
    (s1 / "method.json").write_text(json.dumps(method_obj), encoding="utf-8")
    (s1 / "plan.json").write_text(json.dumps(plan_payload), encoding="utf-8")

    s2 = sa_root / "session-open"
    s2.mkdir(parents=True)

    s3 = sa_root / "session-closed"
    s3.mkdir(parents=True)
    (s3 / "closure.json").write_text(json.dumps({"closed": True, "closed_at": now_iso}), encoding="utf-8")

    res = get_command_strip(
        trade_date=days[-1],
        market_db_path=market_db,
        qdc_root=qdc_root,
        single_agent_root=sa_root,
    )
    assert res["writes_performed"] is False
    assert res["llm_calls"] == 0
    assert len(res["items"]) == 5
    by_id = {item["id"]: item for item in res["items"]}

    assert by_id["qdc_watermark"]["status"] == "behind"
    assert by_id["qdc_watermark"]["details"]["needs_sync"] is True
    assert by_id["qdc_watermark"]["details"]["source_latest_day"] == next_day.isoformat()
    assert by_id["qdc_watermark"]["details"]["db_latest_day"] == days[-1]

    assert by_id["news_inbox"]["count"] == 2
    assert by_id["news_inbox"]["details"]["total_7d"] == 3
    assert by_id["news_inbox"]["details"]["navigated_7d"] == 1

    assert by_id["research_settlement"]["count"] == 1
    assert by_id["research_settlement"]["details"]["due_horizon_slots"] >= 2  # T+5 and T+10 due across 11 sessions

    assert by_id["quant_paper"]["count"] == 1
    assert by_id["quant_paper"]["details"]["active_count"] == 1
    assert by_id["quant_paper"]["details"]["pending_orders_count"] == 2

    assert by_id["single_agent_lab"]["count"] == 1
    assert by_id["single_agent_lab"]["details"]["open_count"] == 2
    assert by_id["single_agent_lab"]["details"]["total_sessions"] == 3

    # Graceful degrade when QDC source directory is missing
    res_offline = get_command_strip(
        trade_date=days[-1],
        market_db_path=market_db,
        qdc_root=tmp_path / "missing_qdc",
        single_agent_root=sa_root,
    )
    wm_off = next(item for item in res_offline["items"] if item["id"] == "qdc_watermark")
    assert wm_off["status"] == "synced_source_offline"
    assert wm_off["details"]["source_available"] is False


def test_cross_domain_pulse_filters_active_config_hash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_db = tmp_path / "app.sqlite"
    market_db = tmp_path / "qdc_market.sqlite"
    days = _build_isolated_market_db(market_db)
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(market_db))
    init_db(include_legacy=False)

    domains = list_domains()
    assert domains, "Expected at least one configured domain in config/domains/"
    target_domain = str(domains[0]["domain_id"])
    nodes, active_hash = domain_context(target_domain)
    assert nodes
    node_id = str(nodes[0]["node_id"])
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    conn = get_conn()
    try:
        # Active hash theme snapshot (heating) + stale hash snapshot (should be ignored!)
        conn.execute(
            """
            INSERT INTO theme_score_snapshot_v2 (
                snapshot_id, domain_id, theme_id, theme_name, score_version, snapshot_date, as_of,
                total_score, rating, source_quality_json, created_at, updated_at
            ) VALUES (?, ?, ?, '液冷散热', 'theme_mainline_dynamic_v3', ?, ?, 84.5, 'A', ?, ?, ?)
            """,
            ("ts_active", target_domain, node_id, days[-1], now_iso, json.dumps({"config_hash": active_hash}), now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT INTO theme_score_snapshot_v2 (
                snapshot_id, domain_id, theme_id, theme_name, score_version, snapshot_date, as_of,
                total_score, rating, source_quality_json, created_at, updated_at
            ) VALUES (?, ?, ?, '过期配置题材', 'theme_mainline_dynamic_v3', ?, ?, 99.9, 'A', ?, ?, ?)
            """,
            ("ts_stale", target_domain, "stale_theme", days[-1], now_iso, json.dumps({"config_hash": "stale_hash"}), now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT INTO theme_stage_snapshot_v2 (
                stage_snapshot_id, domain_id, theme_id, theme_name, stage_version, score_version,
                snapshot_date, as_of, stage_label, stage_score, source_quality_json, created_at, updated_at
            ) VALUES (?, ?, ?, '液冷散热', 'theme_stage_rule_v2', 'theme_mainline_dynamic_v3',
                      ?, ?, '主升', 82.0, ?, ?, ?)
            """,
            ("st_active", target_domain, node_id, days[-1], now_iso, json.dumps({"config_hash": active_hash}), now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT INTO trade_signal_snapshot_v2 (
                snapshot_id, stock_code, stock_name, domain_id, theme_id, chain_node_id,
                score_version, snapshot_date, as_of, total_score, action_label,
                score_json, source_quality_json, created_at, updated_at
            ) VALUES (?, '600519', '贵州茅台', ?, ?, ?, 'trade_signal_v2', ?, ?, 78.0, 'candidate',
                      ?, ?, ?, ?)
            """,
            (
                "sig_1",
                target_domain,
                node_id,
                node_id,
                days[-1],
                now_iso,
                json.dumps({"evaluation_context": {"config_hash": active_hash}}),
                json.dumps({"config_hash": active_hash}),
                now_iso,
                now_iso,
            ),
        )
        # Bound standard object + recent frozen news citation
        conn.execute(
            """
            INSERT INTO standard_object_v2 (
                object_id, kind, name, definition, identity_hash, identity_json, aliases_json, evidence_json, created_at, updated_at
            ) VALUES ('obj_1', 'industry_segment', '液冷散热', 'AI服务器液冷', 'ih_1', '{}', '[]', '{}', ?, ?)
            """,
            (now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT INTO domain_node_binding_v2 (
                binding_id, domain_id, node_id, object_id, config_hash, research_profile_json, reason, evidence_json, created_at
            ) VALUES ('bind_1', ?, ?, 'obj_1', ?, '{}', 'test', '{}', ?)
            """,
            (target_domain, node_id, active_hash, now_iso),
        )
        conn.execute(
            """
            INSERT INTO news_policy_raw_v2 (news_id, event_date, title, source_id, fetched_at)
            VALUES ('n_cit_1', ?, '液冷订单放量', 'cls', ?)
            """,
            (days[-1], now_iso),
        )
        conn.execute(
            """
            INSERT INTO news_navigation_job_v2 (
                job_id, news_id, run_key, source_hash, packet_json, packet_hash,
                bindings_json, bindings_hash, contract_version, prompt, created_at, status
            ) VALUES ('job_1', 'n_cit_1', 'rk_1', 'sh', '{}', 'ph', '{}', 'bh', 'v1', 'p', 1.0, 'succeeded')
            """
        )
        conn.execute(
            """
            INSERT INTO news_navigation_pair_v2 (news_id, object_id, job_id, label)
            VALUES ('n_cit_1', 'obj_1', 'job_1', 'positive')
            """
        )
        conn.commit()
    finally:
        conn.close()

    res = get_cross_domain_pulse(trade_date=days[-1], market_db_path=market_db)
    assert res["writes_performed"] is False
    assert res["llm_calls"] == 0
    assert res["formal_score_impact"] is False
    entry = next(d for d in res["domains"] if d["domain_id"] == target_domain)
    assert entry["config_hash"] == active_hash
    assert entry["top_theme_score"] == 84.5  # Stale 99.9 was filtered out!
    assert entry["heating_count"] == 1
    assert entry["priority_action_count"] == 1
    assert entry["frozen_text_citations_7d"] == 1


def test_quant_pulse_styles_causal_hmm_paper_and_unavailable_lake(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_db = tmp_path / "app.sqlite"
    market_db = tmp_path / "qdc_market.sqlite"
    lake_root = tmp_path / "quant_lake"
    days = _build_isolated_quant_lake(lake_root, n_days=30, n_stocks=25)
    _build_isolated_market_db(market_db)
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(market_db))
    monkeypatch.setenv("SERENDIPITY_QUANT_LAKE_ROOT", str(lake_root))
    init_db(include_legacy=False)

    # Seed one active paper portfolio with 3 NAV days and 1 pending order
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO quant_paper_portfolio_v1 (
                portfolio_id, name, strategy_id, latest_equity, latest_nav, latest_trade_day,
                status, created_at, updated_at
            ) VALUES ('p_alpha', '动量多因子模拟盘', 'strat_mom', 1045000.0, 1.045, ?, 'active', ?, ?)
            """,
            (days[-1], now_iso, now_iso),
        )
        nav_data = [
            ("p_alpha", days[-3], 1_020_000.0, 20_000.0, 1.02, 0.02, 1.01, 1.022, 3.0, 10, now_iso),
            ("p_alpha", days[-2], 1_000_000.0, 20_000.0, 1.00, -0.0196, 1.005, 1.003, 4.0, 10, now_iso),
            ("p_alpha", days[-1], 1_045_000.0, 20_000.0, 1.045, 0.045, 1.015, 1.048, 3.5, 10, now_iso),
        ]
        conn.executemany(
            """
            INSERT INTO quant_paper_nav_v1 (
                portfolio_id, trade_day, equity, cash, nav, daily_return, benchmark_nav,
                theoretical_nav, implementation_shortfall_bps, holding_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            nav_data,
        )
        conn.execute(
            """
            INSERT INTO quant_paper_order_v1 (
                order_id, portfolio_id, signal_day, instrument_id, side, status, created_at, updated_at
            ) VALUES ('o_next', 'p_alpha', ?, '600519.XSHG', 'buy', 'pending_next_day', ?, ?)
            """,
            (days[-1], now_iso, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    qcfg = QuantStudioConfig(
        qdc_root=tmp_path / "qdc_missing",
        quant_lake_root=lake_root,
        market_db_path=market_db,
        app_db_path=app_db,
    )
    res = get_quant_pulse(trade_date=days[-1], quant_config=qcfg, market_db_path=market_db)
    assert res["writes_performed"] is False
    assert res["llm_calls"] == 0
    assert res["formal_score_impact"] is False

    # 8 Lite-Barra styles
    assert res["styles"]["status"] == "ready"
    assert len(res["styles"]["items"]) == 8
    for item in res["styles"]["items"]:
        assert item["spread_1d_pct"] is not None
        assert item["spread_5d_pct"] is not None

    # Strictly causal forward-filtered HMM (ADR-19 & ADR-20)
    hmm = res["regime_hmm"]
    assert hmm["status"] == "ready"
    assert hmm["causal_mode"] == "forward_filter_only_no_viterbi_no_smoother"
    assert hmm["sample_adequacy"]["level"] == "short_sample_prototype"
    assert hmm["not_for_live_paper"] is True
    assert abs(sum(hmm["probabilities"].values()) - 1.0) < 1e-3

    # Active paper portfolio metrics
    pp = res["paper_portfolios"]
    assert pp["active_count"] == 1
    assert pp["total_pending_orders"] == 1
    p_item = pp["items"][0]
    assert p_item["latest_nav"] == 1.045
    assert p_item["daily_return_pct"] == 4.5
    assert p_item["max_drawdown_pct"] < 0
    assert p_item["pending_orders_count"] == 1

    # Graceful degradation when quant_lake does not exist
    missing_qcfg = QuantStudioConfig(
        qdc_root=tmp_path / "qdc_missing",
        quant_lake_root=tmp_path / "no_lake_here",
        market_db_path=market_db,
        app_db_path=app_db,
    )
    res_miss = get_quant_pulse(trade_date=days[-1], quant_config=missing_qcfg, market_db_path=market_db)
    assert res_miss["styles"]["status"] == "unavailable"
    assert res_miss["regime_hmm"]["status"] == "unavailable"
    assert res_miss["paper_portfolios"]["active_count"] == 1


def test_watchlist_crud_unique_constraint_and_qdc_enrichment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_db = tmp_path / "app.sqlite"
    market_db = tmp_path / "qdc_market.sqlite"
    days = _build_isolated_market_db(market_db)
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(market_db))
    init_db(include_legacy=False)

    # Seed frozen news hit for 600519
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO standard_object_v2 (
                object_id, kind, name, definition, identity_hash, identity_json, aliases_json, evidence_json, created_at, updated_at
            ) VALUES (
                'obj_mt', 'organization', '贵州茅台', '白酒龙头', 'ih_mt',
                '{"registry":"sse","registry_id":"600519","jurisdiction":"cn"}', '[]', '{}', ?, ?
            )
            """,
            (now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT INTO news_policy_raw_v2 (news_id, event_date, title, source_id, fetched_at)
            VALUES ('news_mt_1', ?, '贵州茅台三季报稳健增长', 'cls', ?)
            """,
            (days[-1], now_iso),
        )
        conn.execute(
            """
            INSERT INTO news_navigation_job_v2 (
                job_id, news_id, run_key, source_hash, packet_json, packet_hash,
                bindings_json, bindings_hash, contract_version, prompt, created_at, status
            ) VALUES ('job_mt', 'news_mt_1', 'rk_mt', 'sh', '{}', 'ph', '{}', 'bh', 'v1', 'p', 1.0, 'succeeded')
            """
        )
        conn.execute(
            """
            INSERT INTO news_navigation_pair_v2 (news_id, object_id, job_id, label)
            VALUES ('news_mt_1', 'obj_mt', 'job_mt', 'positive')
            """
        )
        conn.commit()
    finally:
        conn.close()

    # 1. Create via route + idempotent upsert update preserving item_id
    r1 = api_mod.workspace_watchlist_upsert(
        api_mod.WatchlistUpsertRequest(stock_code="600519.SH", group_name="核心关注", note="长期跟踪", pinned=False)
    )
    assert r1.ok is True and r1.data is not None
    assert r1.data["created"] is True
    item_id = r1.data["item"]["item_id"]
    assert r1.data["item"]["stock_code"] == "600519"
    assert r1.data["item"]["stock_name"] == "贵州茅台"

    r2 = upsert_watchlist_item(
        stock_code="600519",
        group_name="核心关注",
        note="更新备注",
        pinned=True,
        sort_order=1,
        market_db_path=market_db,
    )
    assert r2["created"] is False
    assert r2["item"]["item_id"] == item_id
    assert r2["item"]["note"] == "更新备注"
    assert r2["item"]["pinned"] is True

    # Add a stock not present in QDC market DB to verify null-missing enrichment (ADR-02)
    r3 = upsert_watchlist_item(
        stock_code="688999",
        group_name="观察备选",
        stock_name="缺失样例",
        market_db_path=market_db,
    )
    missing_item_id = r3["item"]["item_id"]

    # Verify DB-level UNIQUE(group_name, stock_code) constraint
    conn = get_conn()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO user_watchlist_item_v1 (
                    item_id, group_name, stock_code, created_at, updated_at
                ) VALUES ('dup_id', '核心关注', '600519', ?, ?)
                """,
                (now_iso, now_iso),
            )
    finally:
        conn.close()

    # 2. Read-only list & real-time enrichment
    listed = list_watchlist(trade_date=days[-1], market_db_path=market_db)
    assert listed["writes_performed"] is False
    assert listed["llm_calls"] == 0
    assert listed["formal_score_impact"] is False
    assert listed["total_count"] == 2
    assert [g["group_name"] for g in listed["groups"]] == ["核心关注", "观察备选"]

    mt = next(i for i in listed["items"] if i["stock_code"] == "600519")
    assert mt["close"] == 1610.0
    assert mt["pct_1d"] == 1.35
    assert mt["pct_5d"] is not None
    assert mt["main_net_amount"] == 1.25e8
    assert mt["fact_score"] is not None and mt["fact_score"] > 0
    assert mt["fact_rating"] in {"A", "B", "C", "D"}
    assert mt["news_hit_count_7d"] == 1
    assert mt["latest_news_title"] == "贵州茅台三季报稳健增长"

    miss = next(i for i in listed["items"] if i["stock_code"] == "688999")
    assert miss["close"] is None
    assert miss["pct_1d"] is None
    assert miss["pct_5d"] is None
    assert miss["fact_score"] is None
    assert miss["fact_rating"] is None
    assert miss["news_hit_count_7d"] == 0

    # Group filter
    grp_only = api_mod.workspace_watchlist(group_name="核心关注", trade_date=days[-1])
    assert grp_only.ok is True and grp_only.data is not None
    assert grp_only.data["total_count"] == 1

    # 3. Delete + 404 on deleting missing item
    del_resp = api_mod.workspace_watchlist_delete(missing_item_id)
    assert del_resp.ok is True and del_resp.data is not None
    assert del_resp.data["deleted"] is True

    with pytest.raises(HTTPException) as exc_info:
        api_mod.workspace_watchlist_delete(missing_item_id)
    assert exc_info.value.status_code == 404

    delete_watchlist_item(item_id)
    assert list_watchlist(trade_date=days[-1], market_db_path=market_db)["total_count"] == 0
