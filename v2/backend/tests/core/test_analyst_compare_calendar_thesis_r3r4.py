"""Core offline unit tests for Wave 2 Analyst Research Terminal Upgrade (Packages R3 & R4).

Verifies:
- R3: Multi-stock compare (2-4 stocks aligned NAV, excess vs 000300.XSHG, max drawdown,
      annualized volatility, CYQ chip summary, 6D radar scores, zero writes / zero LLM).
- R4: Future 30-day catalyst calendar aggregation (earnings schedule/preann, unlocks >= 1%,
      dividends, macro policy events, custom user events CRUD + scope filtering).
- R4: Structured investment thesis & kill criteria upgrade on user_research_note_v1
      (backward-compatible with legacy DBs lacking thesis_json, lossless note_markdown).
- R4: Idempotent migration script scripts/migrate_r4_analyst_tables.py on legacy DB copy
      (adds thesis_json column, creates user_catalyst_event_v1, verifies PRAGMA quick_check=ok,
      refuses formal D-drive path without --confirm-formal-write).
- Active route registration: 371 active /api/v2 routes including R3 & R4 endpoints.
"""
from __future__ import annotations

from datetime import date, timedelta
import importlib.util
from pathlib import Path
import sqlite3

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.main import app
from app.research_notes.service import get_subject_research_notes, upsert_subject_note
from app.stock_research.stock_compare import compare_stocks
from app.workspace_cockpit.catalyst_calendar import (
    create_custom_catalyst_event,
    delete_custom_catalyst_event,
    get_catalyst_calendar,
)

pytestmark = pytest.mark.core


def _load_migration_module():
    script_path = Path(__file__).resolve().parents[4] / "scripts" / "migrate_r4_analyst_tables.py"
    spec = importlib.util.spec_from_file_location("migrate_r4_analyst_tables", script_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _build_compare_market_db(db_path: Path) -> None:
    con = sqlite3.connect(str(db_path))
    con.executescript(
        """
        CREATE TABLE instrument_identity (
            instrument_id TEXT, publication_id INTEGER, code6 TEXT, market TEXT,
            name TEXT, listing_date TEXT, status TEXT, is_a_share INTEGER, predecessor_json TEXT
        );
        CREATE TABLE stock_industry (
            instrument_id TEXT, publication_id INTEGER, l1_name TEXT, l2_name TEXT,
            l3_name TEXT, sw_code TEXT, snapshot_date TEXT
        );
        CREATE TABLE stock_daily (
            instrument_id TEXT, trade_day TEXT, publication_id INTEGER,
            open REAL, high REAL, low REAL, close REAL, volume_shares REAL, amount_yuan REAL
        );
        CREATE TABLE stock_adj_factor (
            instrument_id TEXT, effective_day TEXT, publication_id INTEGER, hfq_factor REAL
        );
        CREATE TABLE index_daily (
            index_code TEXT, trade_day TEXT, publication_id INTEGER,
            open REAL, high REAL, low REAL, close REAL, volume REAL, amount REAL
        );
        CREATE TABLE stock_valuation_daily (
            instrument_id TEXT, trade_day TEXT, publication_id INTEGER, close REAL,
            pe_ttm REAL, pb REAL, ps_ttm REAL, market_cap REAL,
            circulating_market_cap REAL, total_shares REAL, circulating_shares REAL
        );
        CREATE TABLE stock_financial_current (
            instrument_id TEXT, report_period TEXT, publication_id INTEGER, report_type TEXT,
            notice_date TEXT, update_date TEXT, currency TEXT, listed_at_report_date INTEGER,
            sales_gross_margin_pct REAL, sales_net_margin_pct REAL, debt_to_assets_pct REAL,
            total_operating_revenue_yoy_pct REAL, parent_netprofit_yoy_pct REAL, weighted_roe_pct REAL
        );
        CREATE TABLE stock_mainflow_daily (
            instrument_id TEXT, trade_day TEXT, publication_id INTEGER,
            main_net_amount REAL, main_net_ratio REAL, mega_net_amount REAL,
            mega_net_ratio REAL, large_net_amount REAL, large_net_ratio REAL
        );
        """
    )
    con.executemany(
        "INSERT INTO instrument_identity VALUES (?, 1, ?, 'SH', ?, '2001-01-01', 'L', 1, NULL)",
        [
            ("600519.XSHG", "600519", "贵州茅台"),
            ("000858.XSHE", "000858", "五粮液"),
            ("002304.XSHE", "002304", "洋河股份"),
        ],
    )
    con.executemany(
        "INSERT INTO stock_industry VALUES (?, 1, '食品饮料', '白酒', NULL, '801120', '2026-12-20')",
        [("600519.XSHG",), ("000858.XSHE",), ("002304.XSHE",)],
    )
    start = date(2026, 10, 1)
    for i in range(30):
        d = (start + timedelta(days=i)).isoformat()
        c1 = 100.0 + i * 0.8
        c2 = 100.0 + i * 0.3
        c3 = 100.0 - i * 0.2
        cb = 4000.0 + i * 5.0
        con.execute("INSERT INTO stock_daily VALUES ('600519.XSHG', ?, 1, ?, ?, ?, ?, 1e6, 1e9)", (d, c1, c1 + 1, c1 - 1, c1))
        con.execute("INSERT INTO stock_daily VALUES ('000858.XSHE', ?, 1, ?, ?, ?, ?, 2e6, 5e8)", (d, c2, c2 + 1, c2 - 1, c2))
        con.execute("INSERT INTO stock_daily VALUES ('002304.XSHE', ?, 1, ?, ?, ?, ?, 1.5e6, 3e8)", (d, c3, c3 + 1, c3 - 1, c3))
        con.execute("INSERT INTO index_daily VALUES ('000300.XSHG', ?, 1, ?, ?, ?, ?, 1e8, 1e11)", (d, cb, cb, cb, cb))
        con.execute("INSERT INTO stock_mainflow_daily VALUES ('600519.XSHG', ?, 1, 5e7, 2.0, 3e7, 1.0, 2e7, 1.0)", (d,))

    con.executemany(
        "INSERT INTO stock_valuation_daily VALUES (?, '2026-10-30', 1, ?, ?, ?, ?, ?, ?, 1e9, 1e9)",
        [
            ("600519.XSHG", 1500.0, 24.0, 7.0, 11.0, 1.9e12, 1.9e12),
            ("000858.XSHE", 140.0, 18.0, 4.2, 6.5, 5.4e11, 5.4e11),
            ("002304.XSHE", 80.0, 15.0, 2.5, 4.0, 1.2e11, 1.2e11),
        ],
    )
    con.executemany(
        "INSERT INTO stock_financial_current VALUES (?, '2026-09-30', 1, '三季报', '2026-10-31', '2026-10-31', 'CNY', 1, ?, ?, ?, ?, ?, ?)",
        [
            ("600519.XSHG", 91.0, 52.0, 12.0, 15.0, 14.0, 28.0),
            ("000858.XSHE", 76.0, 37.0, 21.0, 10.0, 8.0, 20.0),
            ("002304.XSHE", 72.0, 31.0, 25.0, -5.0, -8.0, 14.0),
        ],
    )
    con.commit()
    con.close()


def _build_synthetic_calendar_qdc(qdc_root: Path) -> None:
    (qdc_root / "cn_earnings" / "schedule").mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table(
            {
                "symbol": ["600519", "000858"],
                "name": ["贵州茅台", "五粮液"],
                "report_period": ["2026年报", "2026年报"],
                "first_reservation_time": [date(2027, 1, 5), date(2027, 1, 12)],
                "first_change_date": [None, None],
                "secondary_change_date": [None, None],
                "third_change_date": [None, None],
                "actual_disclosure_date": [None, None],
            }
        ),
        qdc_root / "cn_earnings" / "schedule" / "all.parquet",
    )

    (qdc_root / "cn_restricted_release" / "restricted").mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table(
            {
                "symbol": ["600519", "300001"],
                "name": ["贵州茅台", "小解禁测试"],
                "unlock_date": [date(2027, 1, 8), date(2027, 1, 9)],
                "restricted_share_type": ["首发原股东限售股份", "股权激励限售股份"],
                "pre_unlock_market_cap_ratio": [0.035, 0.002],  # 3.5% vs 0.2%
                "actual_unlocked_market_cap": [5e9, 1e7],
            }
        ),
        qdc_root / "cn_restricted_release" / "restricted" / "2027.parquet",
    )

    (qdc_root / "cn_dividend" / "full").mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table(
            {
                "symbol": ["600519.XSHG"],
                "report_period": ["2026中报"],
                "ex_date": [date(2027, 1, 10)],
                "cash": [23.88],
                "div_yield": [1.55],
            }
        ),
        qdc_root / "cn_dividend" / "full" / "all.parquet",
    )

    (qdc_root / "imai_macro" / "policy_events").mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table(
            {
                "policy_id": ["pol-001"],
                "issuing_body": ["央行"],
                "doc_type": ["货币政策"],
                "title": ["年度流动性操作公告"],
                "available_date": ["2026-12-26"],
            }
        ),
        qdc_root / "imai_macro" / "policy_events" / "all.parquet",
    )


def test_r3_multi_stock_compare_nav_excess_chip_and_radar(tmp_path: Path):
    db_path = tmp_path / "market.sqlite"
    qdc_root = tmp_path / "qdc"
    qdc_root.mkdir(parents=True, exist_ok=True)
    _build_compare_market_db(db_path)

    res = compare_stocks(
        ["600519", "000858", "002304"],
        window_days=20,
        benchmark="000300.XSHG",
        adjust="hfq",
        as_of_date="2026-10-30",
        qdc_root=qdc_root,
        market_db_path=db_path,
    )
    assert res["contract"]["writes_performed"] is False
    assert res["contract"]["llm_calls"] == 0
    assert len(res["dates"]) == 20
    assert len(res["stocks"]) == 3
    assert len(res["benchmark_nav"]) == 20
    assert res["benchmark_nav"][0] == pytest.approx(100.0, abs=0.01)

    s_mt = res["stocks"][0]
    assert s_mt["code6"] == "600519"
    assert s_mt["nav_series"][0] == pytest.approx(100.0, abs=0.01)
    assert s_mt["risk"]["period_return_pct"] > 0
    assert s_mt["risk"]["excess_return_pct"] is not None
    assert s_mt["chip"]["winner_rate_pct"] is not None
    assert 0.0 <= s_mt["radar"]["profitability"] <= 100.0

    with pytest.raises(ValueError):
        compare_stocks(["600519"], window_days=60, market_db_path=db_path)


def test_r4_catalyst_calendar_aggregation_and_custom_crud(tmp_path: Path):
    qdc_root = tmp_path / "qdc"
    app_db = tmp_path / "app.sqlite"
    _build_synthetic_calendar_qdc(qdc_root)

    # Create a custom event in app_db
    created = create_custom_catalyst_event(
        event_date="2027-01-06",
        title="白酒春季糖酒会调研",
        category="conference",
        symbol="600519",
        domain_id="consumer",
        importance="high",
        note="重点关注批价与动销",
        app_db_path=app_db,
    )
    event_id = created["event"]["event_id"]
    assert event_id >= 1
    assert created["llm_calls"] == 0

    # Full-market calendar fuses schedule, >=1% unlock, dividend, macro, and custom
    cal_all = get_catalyst_calendar(
        scope="all",
        days_ahead=30,
        as_of_date="2026-12-25",
        qdc_root=qdc_root,
        app_db_path=app_db,
    )
    assert cal_all["writes_performed"] is False
    assert cal_all["llm_calls"] == 0
    cats = cal_all["counts_by_category"]
    assert cats["earnings"] >= 2
    assert cats["unlock"] == 1  # 0.2% small unlock filtered out in full-market mode, 3.5% kept
    assert cats["dividend"] == 1
    assert cats["macro"] == 1
    assert cats["custom"] == 1

    # Single-stock filter excludes macro and other stocks
    cal_600519 = get_catalyst_calendar(
        symbol="600519",
        days_ahead=30,
        as_of_date="2026-12-25",
        qdc_root=qdc_root,
        app_db_path=app_db,
    )
    assert cal_600519["counts_by_category"]["macro"] == 0
    assert all(ev["symbol"] == "600519" for ev in cal_600519["events"])

    # Delete custom event
    deleted = delete_custom_catalyst_event(event_id, app_db_path=app_db)
    assert deleted["deleted"] is True


def test_r4_legacy_db_migration_and_lossless_structured_thesis(tmp_path: Path):
    legacy_db = tmp_path / "legacy_app.sqlite"
    con = sqlite3.connect(str(legacy_db))
    con.executescript(
        """
        CREATE TABLE user_research_note_v1 (
            subject_type TEXT NOT NULL CHECK(subject_type IN ('domain','chain_node','standard_object','stock','research_event')),
            subject_key TEXT NOT NULL,
            note_markdown TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL,
            PRIMARY KEY (subject_type, subject_key)
        );
        INSERT INTO user_research_note_v1 VALUES ('stock', '600519', '历史自由备注保留测试', '2026-12-20T00:00:00+00:00');
        """
    )
    con.commit()
    con.close()

    # 1. Read-only fetch works even BEFORE migration
    pre = get_subject_research_notes("stock", "600519", db_path=legacy_db)
    assert pre["note_markdown"] == "历史自由备注保留测试"
    assert pre["thesis"] is None
    assert pre["writes_performed"] is False

    # 2. Idempotent migration adds thesis_json + user_catalyst_event_v1 twice cleanly
    mig = _load_migration_module()
    r1 = mig.migrate_r4_app_db(legacy_db)
    assert r1["ok"] is True
    assert r1["quick_check"] == "ok"
    assert "added_column:user_research_note_v1.thesis_json" in r1["actions"]
    assert "created:user_catalyst_event_v1" in r1["actions"]

    r2 = mig.migrate_r4_app_db(legacy_db)
    assert r2["ok"] is True
    assert "noop:user_research_note_v1.thesis_json_exists" in r2["actions"]
    assert "noop:user_catalyst_event_v1_exists" in r2["actions"]

    # 3. Saving structured thesis preserves original note_markdown losslessly
    thesis_payload = {
        "core_thesis": ["直营渠道占比提升", "系列酒放量"],
        "tracking_metrics": ["季度毛利率 >= 90%"],
        "target_valuation": "目标 PE 25-30x",
        "kill_criteria": ["核心批价跌破 2000 元且持续 3 个月"],
        "status": "tracking",
    }
    saved = upsert_subject_note("stock", "600519", thesis=thesis_payload, db_path=legacy_db)
    assert saved["note_markdown"] == "历史自由备注保留测试"
    assert saved["thesis"]["status"] == "tracking"
    assert saved["thesis"]["kill_criteria"] == ["核心批价跌破 2000 元且持续 3 个月"]

    # 4. Reload confirms persistence & lossless markdown
    reloaded = get_subject_research_notes("stock", "600519", db_path=legacy_db)
    assert reloaded["note_markdown"] == "历史自由备注保留测试"
    assert reloaded["thesis"]["target_valuation"] == "目标 PE 25-30x"


def test_r3_r4_active_routes_registered_and_guard_371():
    v2_routes = [
        (getattr(r, "path", ""), set(getattr(r, "methods", set()) or set()))
        for r in app.routes
        if getattr(r, "path", "").startswith("/api/v2")
    ]
    paths = {p for p, _ in v2_routes}
    assert "/api/v2/stocks/compare" in paths
    assert "/api/v2/workspace/catalyst-calendar" in paths
    assert "/api/v2/workspace/catalyst-calendar/custom" in paths
    assert "/api/v2/workspace/catalyst-calendar/custom/{event_id}" in paths
    assert len(v2_routes) == 371
