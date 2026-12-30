"""Core regression tests for Wave 2 Package SV1 (04 Stock Investment Validation Backend).

Covers:
1. Static backtest weight modes: ``equal``, ``custom`` (auto-normalized, 6-digit/suffixed keys),
   and ``market_cap`` (read-only qdc_market.sqlite circulating_market_cap + ADR-02 fallback to equal).
2. Per-stock attribution & risk breakdown: ``contribution_pct`` identity
   (``sum(contribution_pct) ≈ gross_return_pct``), ``stock_max_drawdown_pct``,
   ``excess_vs_benchmark_pct``, ``top_contributor``, ``worst_detractor``,
   ``positive_stock_count`` / ``total_stock_count``, and ``get_static_backtest`` persistence parity.
3. Three-source basket resolver: ``watchlist_group`` (filtered & all) and ``research_event``
   (restores recorded symbols, weights, entry_date, title, user_note).
4. Strictly read-only ``GET /api/v2/backtests/hypothesis-review``:
   T+5 / T+20 / T+60 settlement, ADR-02 pending ``None`` (never zero-filled),
   mistake tagging, payoff ratio, ``writes_performed=False``, ``llm_calls=0``.
5. Route & schema guards: active ``/api/v2`` routes == 397, ``sealed == 0``, core tables == 89.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.api import backtests as api_backtests
from app.backtests.basket_resolver import resolve_backtest_basket
from app.backtests.hypothesis_review import get_hypothesis_review
from app.backtests.static_executor import execute_static_backtest, get_static_backtest
from app.db import connection as db_connection
from app.db.connection import get_conn, init_db
from app.main import create_app
from app.platform_data.market_store import initialize_market_store

pytestmark = pytest.mark.core


def _build_sv1_market_fixture(
    db_path: Path,
    *,
    n_days: int = 75,
    missing_cap_code6: str | None = None,
) -> list[str]:
    """Create an isolated qdc_market.sqlite with 75 open trade days & 3 distinct stocks."""
    initialize_market_store(db_path)
    days: list[str] = []
    cur = date(2026, 7, 1)
    while len(days) < n_days:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur += timedelta(days=1)

    conn = sqlite3.connect(str(db_path))
    try:
        pub_ids: dict[str, int] = {}
        for dom in (
            "identity_calendar",
            "reference_events",
            "stock_daily",
            "index_daily",
            "valuation_daily",
            "mainflow_daily",
            "financial_current",
            "limit_status",
        ):
            cur_p = conn.execute(
                """
                INSERT INTO dataset_publication(
                    domain, batch_key, fingerprint, manifest_json,
                    source_min_day, source_max_day, inserted, revised, unchanged
                ) VALUES (?, ?, ?, '{}', ?, ?, 100, 0, 0)
                """,
                (dom, f"sv1-{dom}-1", f"fp-sv1-{dom}", days[0], days[-1]),
            )
            pub_ids[dom] = int(cur_p.lastrowid)

        for idx, d in enumerate(days):
            prev_d = days[idx - 1] if idx > 0 else None
            next_d = days[idx + 1] if idx + 1 < len(days) else None
            conn.execute(
                """
                INSERT INTO trade_calendar
                (publication_id, exchange, trade_day, is_open, pretrade_day, nexttrade_day, confirmed)
                VALUES (?, 'SSE', ?, 1, ?, ?, 1)
                """,
                (pub_ids["identity_calendar"], d, prev_d, next_d),
            )
            bm_close = round(4000.0 * (1.0 + 0.001 * idx), 4)
            conn.execute(
                """
                INSERT INTO index_daily
                (publication_id, index_code, trade_day, open, high, low, close, volume, amount)
                VALUES (?, '000300.XSHG', ?, ?, ?, ?, ?, 1000000, 5000000000)
                """,
                (pub_ids["index_daily"], d, bm_close, bm_close * 1.005, bm_close * 0.995, bm_close),
            )

        # 3 stocks:
        # 600519: strong steady uptrend with a known dip around day 10..12
        # 300308: moderate uptrend
        # 000001: downtrend (negative contributor / mistake test)
        stocks = [
            ("600519.XSHG", "600519", "贵州茅台", "SH", 100.0, 2000e8),
            ("300308.XSHE", "300308", "中际旭创", "SZ", 100.0, 1000e8),
            ("000001.XSHE", "000001", "平安银行", "SZ", 100.0, 500e8),
        ]
        for iid, c6, name, mkt, base_px, circ_cap in stocks:
            conn.execute(
                """
                INSERT INTO instrument_identity
                (publication_id, instrument_id, code6, market, name, listing_date, status, is_a_share)
                VALUES (?, ?, ?, ?, ?, '2015-01-01', 'active', 1)
                """,
                (pub_ids["identity_calendar"], iid, c6, mkt, name),
            )
            conn.execute(
                """
                INSERT INTO stock_adj_factor(publication_id, instrument_id, effective_day, hfq_factor)
                VALUES (?, ?, '1900-01-01', 1.5)
                """,
                (pub_ids["reference_events"], iid),
            )
            conn.execute(
                """
                INSERT INTO stock_financial_current
                (publication_id, instrument_id, report_period, report_type, notice_date, update_date,
                 currency, listed_at_report_date, weighted_roe_pct, sales_gross_margin_pct,
                 sales_net_margin_pct, debt_to_assets_pct, total_operating_revenue_yoy_pct,
                 parent_netprofit_yoy_pct)
                VALUES (?, ?, '2026-06-30', 'H1', '2026-07-01', '2026-07-01',
                        'CNY', 1, 20.0, 60.0, 25.0, 28.0, 18.0, 22.0)
                """,
                (pub_ids["financial_current"], iid),
            )
            for idx, d in enumerate(days):
                if c6 == "600519":
                    # Rises to 120 by day 5, dips to 96 on day 8 (-20% drawdown from 120), then climbs steadily
                    if idx <= 5:
                        px = base_px + 4.0 * idx
                    elif idx <= 8:
                        px = 120.0 - 8.0 * (idx - 5)  # 112, 104, 96
                    else:
                        px = 96.0 + 1.5 * (idx - 8)
                elif c6 == "300308":
                    px = base_px * (1.0 + 0.004 * idx)
                else:
                    px = max(20.0, base_px * (1.0 - 0.005 * idx))
                px = round(px, 4)
                conn.execute(
                    """
                    INSERT INTO stock_daily
                    (publication_id, instrument_id, trade_day, open, high, low, close, volume_shares, amount_yuan)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 1000000, ?)
                    """,
                    (pub_ids["stock_daily"], iid, d, px, px * 1.01, px * 0.99, px, px * 1000000),
                )
                cap_val = None if (missing_cap_code6 == c6) else circ_cap
                conn.execute(
                    """
                    INSERT INTO stock_valuation_daily
                    (publication_id, instrument_id, trade_day, close, pe_ttm, pb, ps_ttm,
                     market_cap, circulating_market_cap, total_shares, circulating_shares)
                    VALUES (?, ?, ?, ?, 20.0, 3.0, 4.0, ?, ?, 1000000000, 1000000000)
                    """,
                    (pub_ids["valuation_daily"], iid, d, px, cap_val, cap_val),
                )
                conn.execute(
                    """
                    INSERT INTO stock_mainflow_daily
                    (publication_id, instrument_id, trade_day, main_net_amount, main_net_ratio,
                     mega_net_amount, mega_net_ratio, large_net_amount, large_net_ratio)
                    VALUES (?, ?, ?, 50000000, 3.5, 30000000, 2.0, 20000000, 1.5)
                    """,
                    (pub_ids["mainflow_daily"], iid, d),
                )
        conn.commit()
    finally:
        conn.close()
    return days


def _setup_isolated_dbs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, missing_cap_code6: str | None = None) -> tuple[Path, Path, list[str]]:
    app_db = tmp_path / "serendipity_app.sqlite"
    market_db = tmp_path / "qdc_market.sqlite"
    days = _build_sv1_market_fixture(market_db, n_days=75, missing_cap_code6=missing_cap_code6)
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(market_db))
    init_db()
    return app_db, market_db, days


def test_sv1_weight_modes_and_contribution_identity(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _, _, days = _setup_isolated_dbs(monkeypatch, tmp_path)
    entry_day = days[0]
    exit_day = days[25]
    symbols = ["600519", "300308", "000001"]

    # 1. Equal weight
    eq_res = execute_static_backtest(
        symbols=symbols,
        entry_date=entry_day,
        end_date=exit_day,
        weight_mode="equal",
    )
    assert eq_res["ok"] is True
    eq_data = eq_res["data"]
    eq_summary = eq_data["summary"]
    assert eq_summary["weight_mode"] == "equal"
    assert eq_summary["effective_weight_mode"] == "equal"
    assert eq_summary["total_stock_count"] == 3
    assert eq_summary["positive_stock_count"] == 2
    assert eq_summary["top_contributor"]["stock_code"] in {"600519", "600519.XSHG"}
    assert eq_summary["worst_detractor"]["stock_code"] in {"000001", "000001.XSHE"}

    # Identity: sum(contribution_pct) ≈ gross_return_pct
    contrib_sum = sum(float(c["contribution_pct"]) for c in eq_summary["stock_contributions"])
    assert abs(contrib_sum - float(eq_summary["gross_return_pct"])) < 0.05

    # Verify known ~20% intra-period drawdown on 600519 (peak 120 -> trough 96 = -20%)
    pos_600519 = next(p for p in eq_data["positions"] if "600519" in str(p["stock_code"]))
    assert pos_600519["stock_max_drawdown_pct"] is not None
    assert abs(float(pos_600519["stock_max_drawdown_pct"]) - (-20.0)) < 0.1
    assert pos_600519["excess_vs_benchmark_pct"] is not None

    # Verify persisted get_static_backtest parity
    loaded = get_static_backtest(eq_data["run_id"])
    assert loaded is not None
    loaded_600519 = next(p for p in loaded["positions"] if "600519" in str(p["stock_code"]))
    assert loaded_600519["contribution_pct"] == pos_600519["contribution_pct"]
    assert loaded_600519["stock_max_drawdown_pct"] == pos_600519["stock_max_drawdown_pct"]

    # 2. Custom weights (raw percentages 70 / 20 / 10 -> normalized 0.7 / 0.2 / 0.1)
    custom_res = execute_static_backtest(
        symbols=symbols,
        entry_date=entry_day,
        end_date=exit_day,
        weight_mode="custom",
        custom_weights={"600519": 70.0, "300308": 20.0, "000001": 10.0},
    )
    assert custom_res["ok"] is True
    c_data = custom_res["data"]
    c_summary = c_data["summary"]
    assert c_summary["weight_mode"] == "custom"
    assert c_summary["effective_weight_mode"] == "custom"
    w_map = {str(p["stock_code"])[:6]: round(float(p["weight"]), 4) for p in c_data["positions"]}
    assert w_map == {"600519": 0.7, "300308": 0.2, "000001": 0.1}
    c_contrib_sum = sum(float(c["contribution_pct"]) for c in c_summary["stock_contributions"])
    assert abs(c_contrib_sum - float(c_summary["gross_return_pct"])) < 0.05
    # Heavy weight on winner 600519 must outperform equal weight
    assert float(c_summary["gross_return_pct"]) > float(eq_summary["gross_return_pct"])

    # 3. Market-cap weighting (2000 : 1000 : 500 -> 4/7, 2/7, 1/7)
    mc_res = execute_static_backtest(
        symbols=symbols,
        entry_date=entry_day,
        end_date=exit_day,
        weight_mode="market_cap",
    )
    assert mc_res["ok"] is True
    mc_data = mc_res["data"]
    assert mc_data["summary"]["effective_weight_mode"] == "market_cap"
    assert mc_data["provenance"]["weight_resolution"]["fallback_to_equal"] is False
    mc_w = {str(p["stock_code"])[:6]: float(p["weight"]) for p in mc_data["positions"]}
    assert abs(mc_w["600519"] - 2000.0 / 3500.0) < 1e-4
    assert abs(mc_w["300308"] - 1000.0 / 3500.0) < 1e-4
    assert abs(mc_w["000001"] - 500.0 / 3500.0) < 1e-4


def test_sv1_market_cap_missing_falls_back_to_equal_adr02(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _, _, days = _setup_isolated_dbs(monkeypatch, tmp_path, missing_cap_code6="300308")
    res = execute_static_backtest(
        symbols=["600519", "300308", "000001"],
        entry_date=days[0],
        end_date=days[20],
        weight_mode="market_cap",
    )
    assert res["ok"] is True
    prov = res["data"]["provenance"]["weight_resolution"]
    assert prov["requested_weight_mode"] == "market_cap"
    assert prov["effective_weight_mode"] == "equal"
    assert prov["fallback_to_equal"] is True
    assert "300308" in ",".join(prov["missing_market_cap_symbols"])
    for p in res["data"]["positions"]:
        assert abs(float(p["weight"]) - (1.0 / 3.0)) < 1e-5


def test_sv1_resolve_basket_watchlist_and_research_event(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _, _, days = _setup_isolated_dbs(monkeypatch, tmp_path)
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO user_watchlist_item_v1
            (item_id, group_name, stock_code, stock_name, note, pinned, sort_order, created_at, updated_at)
            VALUES
              ('wl-1', 'AI算力', '300308', '中际旭创', '光模块龙头', 1, 1, ?, ?),
              ('wl-2', 'AI算力', '600519', '贵州茅台', '底仓压舱', 0, 2, ?, ?),
              ('wl-3', '金融防守', '000001', '平安银行', '高股息观察', 0, 3, ?, ?)
            """,
            (now_iso, now_iso, now_iso, now_iso, now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT INTO research_event_v2
            (research_event_id, event_time, event_type, domain_id, theme_id, user_note, status, metadata_json, created_at)
            VALUES ('rev-sv1-01', ?, 'stock_quick_hypothesis', 'ai_compute', 'optical', '光模块景气度上行', 'active', ?, ?)
            """,
            (f"{days[5]}T09:00:00Z", json.dumps({"title": "光模块与白酒双核假设"}, ensure_ascii=False), now_iso),
        )
        conn.execute(
            """
            INSERT INTO research_basket_v2
            (research_event_id, stock_code, stock_name, weight, entry_trade_date, entry_price, created_at)
            VALUES
              ('rev-sv1-01', '300308', '中际旭创', 0.7, ?, 102.0, ?),
              ('rev-sv1-01', '600519', '贵州茅台', 0.3, ?, 120.0, ?)
            """,
            (days[5], now_iso, days[5], now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    # 1. Watchlist group filtered
    wl_res = resolve_backtest_basket(source_type="watchlist_group", watchlist_group="AI算力")
    assert wl_res["symbols"] == ["300308", "600519"]
    assert wl_res["suggested_entry_date"] is not None
    assert len(wl_res["items"]) == 2
    assert wl_res["items"][0]["group_name"] == "AI算力"
    assert wl_res["items"][0]["note"] == "光模块龙头"

    # 2. Watchlist all groups
    wl_all = resolve_backtest_basket(source_type="watchlist_group")
    assert wl_all["symbols"] == ["300308", "600519", "000001"]

    # 3. Research event basket with weights and entry_date
    ev_res = resolve_backtest_basket(source_type="research_event", research_event_id="rev-sv1-01")
    assert ev_res["symbols"] == ["300308", "600519"]
    assert ev_res["entry_date"] == days[5]
    assert ev_res["suggested_entry_date"] == days[5]
    assert ev_res["title"] == "光模块与白酒双核假设"
    assert ev_res["user_note"] == "光模块景气度上行"
    assert abs(float(ev_res["weights"]["300308"]) - 0.7) < 1e-4
    assert abs(float(ev_res["weights"]["600519"]) - 0.3) < 1e-4


def test_sv1_hypothesis_review_readonly_settlement_and_adr02(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    app_db, _, days = _setup_isolated_dbs(monkeypatch, tmp_path)
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    try:
        # Hypothesis 1 (days[0]): old enough to settle T+5, T+20, AND T+60 (winner)
        conn.execute(
            """
            INSERT INTO research_event_v2
            (research_event_id, event_time, event_type, domain_id, theme_id, user_note, status, metadata_json, created_at)
            VALUES ('rev-win-60', ?, 'stock_quick_hypothesis', 'ai_compute', 'optical', '景气周期', 'active', ?, ?)
            """,
            (f"{days[0]}T09:00:00Z", json.dumps({"title": "中际旭创长周期假设"}, ensure_ascii=False), now_iso),
        )
        conn.execute(
            """
            INSERT INTO research_basket_v2
            (research_event_id, stock_code, stock_name, weight, entry_trade_date, created_at)
            VALUES ('rev-win-60', '300308', '中际旭创', 1.0, ?, ?)
            """,
            (days[0], now_iso),
        )

        # Hypothesis 2 (days[40]): settles T+5 and T+20, but T+60 is PENDING (40 + 60 = 100 >= 75) -> loser / mistake
        conn.execute(
            """
            INSERT INTO research_event_v2
            (research_event_id, event_time, event_type, domain_id, theme_id, user_note, status, metadata_json, created_at)
            VALUES ('rev-loss-20', ?, 'stock_quick_hypothesis', 'finance', 'bank', '银行反转假设', 'active', ?, ?)
            """,
            (f"{days[40]}T09:00:00Z", json.dumps({"title": "平安银行反弹假设"}, ensure_ascii=False), now_iso),
        )
        conn.execute(
            """
            INSERT INTO research_basket_v2
            (research_event_id, stock_code, stock_name, weight, entry_trade_date, created_at)
            VALUES ('rev-loss-20', '000001', '平安银行', 1.0, ?, ?)
            """,
            (days[40], now_iso),
        )

        # Hypothesis 3 (days[-2]): too recent -> ALL horizons T+5/20/60 PENDING (None, never 0)
        conn.execute(
            """
            INSERT INTO research_event_v2
            (research_event_id, event_time, event_type, domain_id, theme_id, user_note, status, metadata_json, created_at)
            VALUES ('rev-pending-all', ?, 'stock_quick_hypothesis', 'ai_compute', 'chip', '刚建仓观察', 'active', ?, ?)
            """,
            (f"{days[-2]}T09:00:00Z", json.dumps({"title": "茅台最新观察假设"}, ensure_ascii=False), now_iso),
        )
        conn.execute(
            """
            INSERT INTO research_basket_v2
            (research_event_id, stock_code, stock_name, weight, entry_trade_date, created_at)
            VALUES ('rev-pending-all', '600519', '贵州茅台', 1.0, ?, ?)
            """,
            (days[-2], now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    active_app_db = db_connection.get_v2_db_path()
    before_mtime = active_app_db.stat().st_mtime_ns
    resp = api_backtests.backtest_hypothesis_review(benchmark_code="000300.XSHG", limit=50, domain_id=None)
    after_mtime = active_app_db.stat().st_mtime_ns

    assert resp.ok is True
    assert resp.data is not None
    data = resp.data
    assert data["writes_performed"] is False
    assert data["llm_calls"] == 0
    assert before_mtime == after_mtime
    assert data["total_hypotheses"] == 3

    by_id = {it["research_event_id"]: it for it in data["items"]}
    # Winner across T+5/20/60
    h_win = by_id["rev-win-60"]
    assert h_win["horizons"]["5"]["status"] == "settled"
    assert h_win["horizons"]["20"]["status"] == "settled"
    assert h_win["horizons"]["60"]["status"] == "settled"
    assert h_win["horizons"]["60"]["return_pct"] > 0
    assert h_win["horizons"]["60"]["excess_return_pct"] > 0
    assert h_win["is_mistake"] is False

    # Loser / Mistake: T+5 & T+20 settled, T+60 pending (ADR-02 None)
    h_loss = by_id["rev-loss-20"]
    assert h_loss["horizons"]["5"]["status"] == "settled"
    assert h_loss["horizons"]["20"]["status"] == "settled"
    assert h_loss["horizons"]["20"]["return_pct"] < 0
    assert h_loss["horizons"]["60"]["status"] == "pending"
    assert h_loss["horizons"]["60"]["return_pct"] is None
    assert h_loss["horizons"]["60"]["excess_return_pct"] is None
    assert h_loss["is_mistake"] is True

    # All-pending recent hypothesis (ADR-02 None across all 3 windows)
    h_pend = by_id["rev-pending-all"]
    for hk in ("5", "20", "60"):
        assert h_pend["horizons"][hk]["status"] == "pending"
        assert h_pend["horizons"][hk]["return_pct"] is None
        assert h_pend["horizons"][hk]["benchmark_return_pct"] is None
        assert h_pend["horizons"][hk]["excess_return_pct"] is None

    # Horizon summaries
    s20 = data["summary_by_horizon"]["20"]
    assert s20["settled_count"] == 2
    assert s20["pending_count"] == 1
    assert s20["win_rate_pct"] == 50.0
    assert s20["beat_benchmark_rate_pct"] == 50.0
    assert s20["mistake_count"] == 1
    assert s20["payoff_ratio"] is not None and s20["payoff_ratio"] > 0

    s60 = data["summary_by_horizon"]["60"]
    assert s60["settled_count"] == 1
    assert s60["pending_count"] == 2
    assert s60["win_rate_pct"] == 100.0
    # Zero losing samples at T+60 -> payoff_ratio MUST be None per ADR-02
    assert s60["payoff_ratio"] is None

    # Also verify direct service call returns identical schema
    direct = get_hypothesis_review(benchmark_code="000300.XSHG")
    assert direct["total_hypotheses"] == 3


def test_sv1_route_and_schema_guards() -> None:
    app = create_app()
    v2_routes = [
        (r.path, sorted(r.methods or []))
        for r in app.routes
        if getattr(r, "path", "").startswith("/api/v2")
    ]
    assert len(v2_routes) == 397
    assert any(
        path == "/api/v2/backtests/hypothesis-review" and "GET" in methods
        for path, methods in v2_routes
    )
    sealed_routes = [
        path for path, _ in v2_routes if "research-lab" in path or "multi-agent" in path
    ]
    assert len(sealed_routes) == 0

    # Verify core schema table count remains strictly 89
    schema_sql = (
        Path(__file__).resolve().parents[3] / "db" / "schema_app_core.sql"
    ).read_text(encoding="utf-8")
    table_count = sum(
        1 for line in schema_sql.splitlines() if line.strip().upper().startswith("CREATE TABLE")
    )
    assert table_count == 89
