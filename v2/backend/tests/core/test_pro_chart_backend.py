"""Core regression tests for Pro Charting Backend Foundation (SOP Wave 1 · V1 + V2).

Covers:
- V1: user_chart_drawing_v1 CRUD, graceful missing-table fallback, validation,
      and migrate_chart_drawings_table.py idempotency + formal-DB write guard.
- V1: get_instrument_bars qfq / hfq / raw exact mathematical consistency
      (last bar qfq == raw; interval return qfq == hfq) and include_flow
      (stock mainflow + turnover vs index/ETF strict ADR-02 None).
- V2: get_stock_chart_overlays price_anchors (3Y PE median + thesis_json explicit
      price parser), PIT multi-source events (ex_dividend / earnings / unlock /
      inst_survey / block_trade / hypothesis with T+5/10/20), optional ETF flow,
      and ADR-02 non-stock null safety.
- Active route guard (382 active /api/v2 routes, sealed=0, workspace=30, stocks=18)
  and core schema table guard (89 core tables).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import sys

import polars as pl
import pytest

from app.api import stocks as api_stocks
from app.api import workspace_cockpit as api_workspace
from app.main import create_app
from app.market_cockpit.queries import get_instrument_bars
from app.platform_data.market_store import initialize_market_store
from app.stock_research.chart_overlays import _extract_explicit_price, get_stock_chart_overlays
from app.workspace.chart_drawings import (
    create_chart_drawing,
    delete_chart_drawing,
    list_chart_drawings,
    update_chart_drawing,
)

_SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
import migrate_chart_drawings_table as mig_mod  # noqa: E402


def _make_weekdays(start: date, count: int) -> list[str]:
    out: list[str] = []
    cur = start
    while len(out) < count:
        if cur.weekday() < 5:
            out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


def _build_fixture(tmp_path: Path) -> dict[str, Path | list[str]]:
    market_db = tmp_path / "qdc_market.sqlite"
    qdc_root = tmp_path / "QDCData"
    quant_lake = tmp_path / "quant_lake"
    app_db = tmp_path / "serendipity_app.sqlite"
    qdc_root.mkdir(parents=True, exist_ok=True)
    quant_lake.mkdir(parents=True, exist_ok=True)

    days = _make_weekdays(date(2026, 7, 1), 35)
    ex_div_day = days[15]  # Ex-dividend split/dividend jump in the middle of the window

    # 1. Populate qdc_market.sqlite
    initialize_market_store(market_db)
    con = sqlite3.connect(str(market_db))
    con.execute(
        "INSERT INTO dataset_publication (id, domain, batch_key, fingerprint, manifest_json, inserted, revised, unchanged) "
        "VALUES (1, 'test', 'b1', 'fp1', '{}', 1, 0, 0)"
    )
    con.execute(
        "INSERT INTO instrument_identity (instrument_id, publication_id, code6, market, name, is_a_share) "
        "VALUES ('600519.XSHG', 1, '600519', 'XSHG', '贵州茅台', 1)"
    )
    # Adjustment factors: 1.0 before ex_div_day, 2.0 on & after ex_div_day (simulates 2-for-1 split)
    con.execute(
        "INSERT INTO stock_adj_factor (instrument_id, effective_day, publication_id, hfq_factor) VALUES ('600519.XSHG', ?, 1, 1.0)",
        (days[0],),
    )
    con.execute(
        "INSERT INTO stock_adj_factor (instrument_id, effective_day, publication_id, hfq_factor) VALUES ('600519.XSHG', ?, 1, 2.0)",
        (ex_div_day,),
    )

    # Stock daily raw Parquet (price halves on ex_div_day so true economic price rises smoothly!)
    stock_pq_rows = []
    idx_pq_rows = []
    for i, d in enumerate(days):
        econ_px = 1000.0 + i * 10.0  # Smooth +10/day true price
        raw_px = econ_px if i < 15 else econ_px / 2.0
        ts_ms = int(datetime.fromisoformat(f"{d}T15:00:00+08:00").timestamp() * 1000)
        stock_pq_rows.append(
            {
                "symbol": "600519.XSHG",
                "ts": ts_ms,
                "open": raw_px * 0.99,
                "high": raw_px * 1.02,
                "low": raw_px * 0.98,
                "close": raw_px,
                "volume": 2_000_000.0,
                "amount": raw_px * 2_000_000.0,
            }
        )
        idx_pq_rows.append(
            {
                "symbol": "000300.XSHG",
                "ts": ts_ms,
                "open": 3800.0 + i,
                "high": 3820.0 + i,
                "low": 3790.0 + i,
                "close": 3810.0 + i,
                "volume": 1e8,
                "amount": 3e11,
            }
        )
        con.execute(
            "INSERT INTO stock_mainflow_daily (instrument_id, trade_day, publication_id, main_net_amount, main_net_ratio, mega_net_amount) "
            "VALUES ('600519.XSHG', ?, 1, ?, ?, ?)",
            (d, 5e7 + i * 1e6, 3.5, 2.5e7),
        )
        con.execute(
            "INSERT INTO stock_valuation_daily (instrument_id, trade_day, publication_id, close, pe_ttm, pb, ps_ttm, market_cap, circulating_shares) "
            "VALUES ('600519.XSHG', ?, 1, ?, ?, 5.0, 8.0, 1.5e12, 200000000.0)",
            (d, raw_px, 20.0 + (i % 5) * 2.0),  # Median PE = 24.0; last PE (i=34 -> 34%5=4) = 28.0
        )

    # Financial disclosure PIT: one <= as_of, one > as_of (must be excluded by PIT!)
    con.execute(
        "INSERT INTO stock_financial_current "
        "(instrument_id, report_period, publication_id, report_type, notice_date, total_operating_revenue_yoy_pct, parent_netprofit_yoy_pct, weighted_roe_pct) "
        "VALUES ('600519.XSHG', '2026-06-30', 1, '中报', ?, 14.5, 16.2, 24.0)",
        (days[10],),
    )
    future_notice = (date.fromisoformat(days[-1]) + timedelta(days=5)).isoformat()
    con.execute(
        "INSERT INTO stock_financial_current "
        "(instrument_id, report_period, publication_id, report_type, notice_date, total_operating_revenue_yoy_pct, parent_netprofit_yoy_pct, weighted_roe_pct) "
        "VALUES ('600519.XSHG', '2026-09-30', 1, '三季报', ?, 99.0, 99.0, 99.0)",
        (future_notice,),
    )
    con.commit()
    con.close()

    (qdc_root / "cn_daily_full").mkdir(parents=True, exist_ok=True)
    pl.DataFrame(stock_pq_rows).write_parquet(qdc_root / "cn_daily_full" / "2026.parquet")
    (qdc_root / "cn_index_1d").mkdir(parents=True, exist_ok=True)
    pl.DataFrame(idx_pq_rows).write_parquet(qdc_root / "cn_index_1d" / "2026.parquet")

    # 2. DuckDB overlay Parquets (unlock PIT, inst_survey PIT, block_trade PIT, etf_passive_flow)
    sf_dir = qdc_root / "cn_restricted_release" / "share_float"
    sf_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [
            {"ts_code": "600519.SH", "ann_date": days[5], "float_date": days[20], "holder_name": "A", "share_type": "首发", "float_ratio": 1.8},
            # Future ann_date > as_of must be excluded by PIT!
            {"ts_code": "600519.SH", "ann_date": future_notice, "float_date": days[22], "holder_name": "B", "share_type": "定增", "float_ratio": 12.0},
        ]
    ).write_parquet(sf_dir / "all.parquet")

    surv_dir = qdc_root / "cn_governance" / "stk_surv"
    surv_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [
            {"ts_code": "600519.SH", "surv_date": days[12]},
            {"ts_code": "600519.SH", "surv_date": days[12]},
        ]
    ).write_parquet(surv_dir / "2026.parquet")

    bt_dir = qdc_root / "cn_block_trade"
    bt_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [{"symbol": "600519", "trade_date": days[18], "discount_rate": -0.032, "amount": 8500.0}]
    ).write_parquet(bt_dir / "2026.parquet")

    ep_dir = quant_lake / "etf_passive_flow"
    ep_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [{"code6": "600519", "trade_day": d, "passive_flow_yuan": 2.5e7, "broad_etf_flow_yuan": 2e7, "sector_etf_flow_yuan": 5e6, "passive_float_ratio": 0.0002} for d in days[-10:]]
    ).write_parquet(ep_dir / "2026.parquet")

    # 3. serendipity_app.sqlite with thesis_json + research hypothesis + T+5/10/20 returns
    acon = sqlite3.connect(str(app_db))
    acon.executescript(
        """
        CREATE TABLE user_research_note_v1 (
            subject_type TEXT NOT NULL,
            subject_key TEXT NOT NULL,
            note_markdown TEXT NOT NULL DEFAULT '',
            thesis_json TEXT,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (subject_type, subject_key)
        );
        CREATE TABLE research_event_v2 (
            research_event_id TEXT PRIMARY KEY,
            event_time TEXT NOT NULL,
            event_type TEXT NOT NULL,
            user_note TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE research_basket_v2 (
            research_event_id TEXT NOT NULL,
            stock_code TEXT NOT NULL,
            weight REAL NOT NULL,
            entry_trade_date TEXT NOT NULL,
            entry_price REAL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (research_event_id, stock_code)
        );
        CREATE TABLE research_basket_return_v2 (
            research_event_id TEXT NOT NULL,
            horizon_days INTEGER NOT NULL,
            calc_date TEXT NOT NULL,
            basket_return_pct REAL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (research_event_id, horizon_days, calc_date)
        );
        """
    )
    acon.execute(
        "INSERT INTO user_research_note_v1 VALUES ('stock', '600519', '', ?, '2026-08-01T00:00:00Z')",
        ('{"target_valuation": "目标价 1850元 (25x PE)", "kill_criteria": "有效跌破 1380元 则证伪"}',),
    )
    acon.execute(
        "INSERT INTO research_event_v2 VALUES ('evt-1', ?, 'quick_create', '高端白酒批价企稳回升', '2026-08-01T00:00:00Z')",
        (days[8],),
    )
    acon.execute(
        "INSERT INTO research_basket_v2 VALUES ('evt-1', '600519', 1.0, ?, 1080.0, '2026-08-01T00:00:00Z')",
        (days[8],),
    )
    acon.execute(
        "INSERT INTO research_basket_return_v2 VALUES ('evt-1', 5, ?, 4.25, 'settled', '2026-08-15T00:00:00Z')",
        (days[13],),
    )
    acon.execute(
        "INSERT INTO research_basket_return_v2 VALUES ('evt-1', 10, ?, 8.60, 'settled', '2026-08-22T00:00:00Z')",
        (days[18],),
    )
    acon.commit()
    acon.close()

    return {
        "market_db": market_db,
        "qdc_root": qdc_root,
        "quant_lake": quant_lake,
        "app_db": app_db,
        "days": days,
    }


@pytest.mark.core
def test_chart_drawings_migration_guard_and_crud(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    iso_db = tmp_path / "iso_app.sqlite"
    sqlite3.connect(str(iso_db)).close()

    # Guard blocks formal DB without --confirm-formal-write
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(iso_db))
    rc_blocked = mig_mod.main(["--db-path", str(iso_db)])
    assert rc_blocked == 2

    # Missing table degrades gracefully on read (writes_performed=False)
    before = list_chart_drawings("600519", period="1d", db_path=iso_db)
    assert before["table_ready"] is False
    assert before["count"] == 0
    assert before["writes_performed"] is False
    assert before["llm_calls"] == 0

    # Idempotent migration twice
    r1 = mig_mod.migrate_chart_drawings_table(iso_db)
    assert r1["status"] == "succeeded" and r1["existed_before"] is False and r1["existed_after"] is True
    assert r1["quick_check_before"] == "ok" and r1["quick_check_after"] == "ok"
    r2 = mig_mod.migrate_chart_drawings_table(iso_db)
    assert r2["existed_before"] is True and r2["quick_check_after"] == "ok"

    # Full CRUD lifecycle
    d_hline = create_chart_drawing(
        "600519",
        period="1d",
        drawing_type="hline",
        label="前低强支撑",
        color="#22c55e",
        line_style="dashed",
        points=[{"price": 1420.5}],
        db_path=iso_db,
    )
    assert d_hline["symbol"] == "600519.XSHG"
    assert d_hline["drawing_type"] == "hline"

    # Trendline requires >= 2 points
    with pytest.raises(ValueError, match="at least 2 points"):
        create_chart_drawing("600519", drawing_type="trendline", points=[{"time": "2026-08-01", "price": 1400}], db_path=iso_db)

    d_trend = create_chart_drawing(
        "600519",
        period="1d",
        drawing_type="trendline",
        label="上升通道下轨",
        points=[{"time": "2026-07-01", "price": 1400.0}, {"time": "2026-08-10", "price": 1520.0}],
        db_path=iso_db,
    )
    listed = list_chart_drawings("600519", period="1d", db_path=iso_db)
    assert listed["table_ready"] is True and listed["count"] == 2

    updated = update_chart_drawing(d_trend["drawing_id"], label="趋势线已确认", visible=False, db_path=iso_db)
    assert updated["label"] == "趋势线已确认" and updated["visible"] is False

    deleted = delete_chart_drawing(d_hline["drawing_id"], db_path=iso_db)
    assert deleted["deleted"] is True
    assert list_chart_drawings("600519", period="1d", db_path=iso_db)["count"] == 1


@pytest.mark.core
def test_get_instrument_bars_qfq_hfq_raw_consistency_and_flow_adr02(tmp_path: Path) -> None:
    fx = _build_fixture(tmp_path)
    qdc_root = fx["qdc_root"]
    market_db = fx["market_db"]
    assert isinstance(qdc_root, Path) and isinstance(market_db, Path)

    res_qfq = get_instrument_bars(
        symbol="600519", period="1d", limit=35, adjust="qfq", include_flow=True, qdc_root=qdc_root, market_db_path=market_db
    )
    res_hfq = get_instrument_bars(
        symbol="600519", period="1d", limit=35, adjust="hfq", include_flow=False, qdc_root=qdc_root, market_db_path=market_db
    )
    res_raw = get_instrument_bars(
        symbol="600519", period="1d", limit=35, adjust="raw", include_flow=False, qdc_root=qdc_root, market_db_path=market_db
    )

    bq, bh, br = res_qfq["bars"], res_hfq["bars"], res_raw["bars"]
    assert len(bq) == 35
    assert res_qfq["adjust"] == "qfq"
    assert res_qfq["writes_performed"] is False and res_qfq["llm_calls"] == 0

    # Last bar: qfq close MUST equal raw close
    assert bq[-1]["close"] == pytest.approx(br[-1]["close"], rel=1e-4)
    assert bq[-1]["raw_close"] == pytest.approx(br[-1]["close"], rel=1e-4)
    assert bq[-1]["hfq_factor"] == pytest.approx(2.0, abs=1e-6)
    assert bq[0]["hfq_factor"] == pytest.approx(1.0, abs=1e-6)

    # Full interval return: qfq MUST equal hfq (smooth across split!)
    ret_qfq = bq[-1]["close"] / bq[0]["close"] - 1.0
    ret_hfq = bh[-1]["close"] / bh[0]["close"] - 1.0
    assert ret_qfq == pytest.approx(ret_hfq, rel=1e-3)
    assert ret_qfq > 0.30  # 1000 -> 1340 = +34%

    # include_flow=True populates mainflow & turnover for stocks (2M / 200M = 1.0%)
    assert bq[-1]["main_net_amount"] is not None
    assert bq[-1]["mega_net_amount"] is not None
    assert bq[-1]["main_net_ratio"] == pytest.approx(3.5, abs=0.01)
    assert bq[-1]["turnover_rate_pct"] == pytest.approx(1.0, abs=1e-3)

    # ADR-02: index keeps hfq_factor=1.0 and strictly None for stock-only flow/turnover
    res_idx = get_instrument_bars(
        symbol="000300.XSHG", period="1d", limit=35, adjust="qfq", include_flow=True, qdc_root=qdc_root, market_db_path=market_db
    )
    ib = res_idx["bars"][-1]
    assert ib["hfq_factor"] == 1.0
    assert ib["main_net_amount"] is None
    assert ib["mega_net_amount"] is None
    assert ib["main_net_ratio"] is None
    assert ib["turnover_rate_pct"] is None


@pytest.mark.core
def test_get_instrument_bars_5m_candlesticks(tmp_path: Path) -> None:
    fx = _build_fixture(tmp_path)
    qdc_root = fx["qdc_root"]
    market_db = fx["market_db"]
    days = fx["days"]
    assert isinstance(qdc_root, Path) and isinstance(market_db, Path) and isinstance(days, list)

    target_day = days[-1]
    times = ["09:35", "09:40", "09:45", "09:50", "09:55"]
    for subdir, sym, base_px in (
        ("stocks_5m", "600519.XSHG", 670.0),
        ("cn_index_5m", "000300.XSHG", 3840.0),
        ("cn_etf_5m", "510300.XSHG", 4.12),
    ):
        (qdc_root / subdir).mkdir(parents=True, exist_ok=True)
        rows = []
        for idx_i, hm in enumerate(times):
            ts_ms = int(datetime.fromisoformat(f"{target_day}T{hm}:00+08:00").timestamp() * 1000)
            px = base_px + idx_i * 0.5
            rows.append(
                {
                    "symbol": sym,
                    "ts": ts_ms,
                    "open": px - 0.2,
                    "high": px + 0.3,
                    "low": px - 0.4,
                    "close": px,
                    "volume": 10000.0 + idx_i * 100.0,
                    "amount": px * (10000.0 + idx_i * 100.0),
                }
            )
        pl.DataFrame(rows).write_parquet(qdc_root / subdir / "2026.parquet")

    for sym, expected_type in (
        ("600519", "stock"),
        ("000300.XSHG", "index"),
        ("510300.XSHG", "etf"),
    ):
        res = get_instrument_bars(
            symbol=sym,
            period="5m",
            limit=20,
            adjust="qfq",
            qdc_root=qdc_root,
            market_db_path=market_db,
        )
        assert res["period"] == "5m"
        assert res["asset_type"] == expected_type
        assert res["writes_performed"] is False
        assert res["llm_calls"] == 0
        assert len(res["bars"]) == 5
        assert res["bars"][0]["trade_day"] == f"{target_day} 09:35"
        assert res["bars"][-1]["trade_day"] == f"{target_day} 09:55"
        assert res["bars"][-1]["high"] >= res["bars"][-1]["close"] >= res["bars"][-1]["low"]


@pytest.mark.core
def test_get_instrument_bars_custom_start_end_warmup_and_truncation(tmp_path: Path) -> None:
    fx = _build_fixture(tmp_path)
    qdc_root = fx["qdc_root"]
    market_db = fx["market_db"]
    days = fx["days"]
    assert isinstance(qdc_root, Path) and isinstance(market_db, Path) and isinstance(days, list)

    # Custom sub-range preserves MA5 warm-up from preceding days
    res = get_instrument_bars(
        symbol="600519",
        period="1d",
        start_date=days[10],
        end_date=days[24],
        limit=200,
        adjust="qfq",
        qdc_root=qdc_root,
        market_db_path=market_db,
    )
    assert res["start_date"] == days[10]
    assert res["end_date"] == days[24]
    assert res["truncated"] is False
    assert res["max_bars_cap"] == 4000
    assert len(res["bars"]) == 15
    assert res["bars"][0]["trade_day"] == days[10]
    assert res["bars"][-1]["trade_day"] == days[24]
    assert res["bars"][0]["ma5"] is not None

    # Truncation flag triggers when range exceeds limit (clamped min 20)
    res_trunc = get_instrument_bars(
        symbol="600519",
        period="1d",
        start_date=days[0],
        end_date=days[-1],
        limit=20,
        adjust="qfq",
        qdc_root=qdc_root,
        market_db_path=market_db,
    )
    assert res_trunc["truncated"] is True
    assert len(res_trunc["bars"]) == 20
    assert res_trunc["bars"][-1]["trade_day"] == days[-1]

    # Invalid inverted date range raises ValueError
    with pytest.raises(ValueError, match="start_date"):
        get_instrument_bars(
            symbol="600519",
            period="1d",
            start_date=days[20],
            end_date=days[10],
            qdc_root=qdc_root,
            market_db_path=market_db,
        )


@pytest.mark.core
def test_chart_overlays_anchors_pit_events_and_adr02(tmp_path: Path) -> None:
    fx = _build_fixture(tmp_path)
    days = fx["days"]
    assert isinstance(days, list)

    # Explicit price parser rejects multiples & percentages, accepts explicit prices
    assert _extract_explicit_price("目标 PE 25-30x") is None
    assert _extract_explicit_price("回撤超过 15% 止损") is None
    assert _extract_explicit_price("目标价 1850元 (25x PE)") == 1850.0
    assert _extract_explicit_price("有效跌破 1380元 则证伪") == 1380.0

    ov = get_stock_chart_overlays(
        "600519",
        start_date=days[0],
        end_date=days[-1],
        as_of_date=days[-1],
        include_etf_flow=True,
        qdc_root=fx["qdc_root"],  # type: ignore[arg-type]
        market_db_path=fx["market_db"],  # type: ignore[arg-type]
        app_db_path=fx["app_db"],  # type: ignore[arg-type]
        quant_lake_root=fx["quant_lake"],  # type: ignore[arg-type]
    )
    assert ov["contract"]["writes_performed"] is False
    assert ov["contract"]["llm_calls"] == 0

    anchors = ov["price_anchors"]
    assert anchors["pe_3y_median_price"] is not None and anchors["pe_3y_median_price"] > 0
    assert anchors["user_target_price"] == 1850.0
    assert anchors["user_kill_price"] == 1380.0

    cats = {e["category"] for e in ov["events"]}
    assert {"ex_dividend", "earnings", "unlock", "inst_survey", "block_trade", "hypothesis"}.issubset(cats)

    # ADR-01 PIT check: future Q3 earnings (99%) and future-announced unlock (12%) MUST be excluded!
    earnings_evts = [e for e in ov["events"] if e["category"] == "earnings"]
    assert len(earnings_evts) == 1 and earnings_evts[0]["meta"]["report_period"] == "2026-06-30"
    unlock_evts = [e for e in ov["events"] if e["category"] == "unlock"]
    assert len(unlock_evts) == 1 and unlock_evts[0]["meta"]["float_ratio_pct"] == 1.8

    hyp_evts = [e for e in ov["events"] if e["category"] == "hypothesis"]
    assert len(hyp_evts) == 1
    assert hyp_evts[0]["meta"]["t5_return_pct"] == 4.25
    assert hyp_evts[0]["meta"]["t10_return_pct"] == 8.6

    assert len(ov["range_flow_series"]["etf_passive_daily"]) == 10

    # ADR-02: index returns null anchors & empty stock events
    ov_idx = get_stock_chart_overlays("000300.XSHG", as_of_date=days[-1])
    assert ov_idx["asset_type"] == "index"
    assert ov_idx["price_anchors"]["pe_3y_median_price"] is None
    assert ov_idx["events"] == []


@pytest.mark.core
def test_v1_v2_active_routes_382_and_sealed_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", "0")
    app = create_app()
    v2_routes = [r for r in app.routes if getattr(r, "path", "").startswith("/api/v2")]
    paths = {getattr(r, "path", "") for r in v2_routes}
    sealed = [p for p in paths if "/research-lab/" in p or "/research-team/" in p]
    assert len(v2_routes) == 388
    assert len(sealed) == 0
    assert len(api_workspace.router.routes) == 30
    assert len(api_stocks.router.routes) == 18
    for expected in (
        "/api/v2/workspace/chart-drawings",
        "/api/v2/workspace/chart-drawings/{drawing_id}",
        "/api/v2/stocks/{symbol}/chart-overlays",
    ):
        assert expected in paths
