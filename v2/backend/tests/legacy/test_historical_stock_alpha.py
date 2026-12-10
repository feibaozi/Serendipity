from pathlib import Path
import sys

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db import connection
from app.db.connection import get_conn, init_db
from app.data_history.exceptions import upsert_individual_boundary_case
from app.themes import historical_stock_alpha as backfill


CHAIN = {
    "chain_id": "demo",
    "layers": [
        {"layer": 0, "nodes": [{"id": "root", "name": "Root", "children": ["theme"]}]},
        {
            "layer": 2,
            "nodes": [
                {
                    "id": "theme",
                    "name": "Theme",
                    "parent": "root",
                    "a_share_tickers": ["000001"],
                    "stocks": {"a_share": ["平安银行"]},
                }
            ],
        },
    ],
}


def _prepare(monkeypatch, tmp_path: Path, *, missing_daily: bool = False):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "historical_alpha.db")
    monkeypatch.setattr(backfill, "load_domain_chain", lambda domain_id: CHAIN)
    monkeypatch.setattr(backfill, "get_domain_history_metadata", lambda domain_id: {
        "blocking_reasons": [],
        "effective_from": "2026-07-01",
        "config_version": "domain_config_test_v1",
        "chain_version": "chain_config_test_v1",
    })
    dates = [f"2026-07-{day:02d}" for day in range(1, 21)]
    monkeypatch.setattr(backfill, "get_open_trade_dates", lambda start, end, market: dates)
    monkeypatch.setattr(backfill, "resolve_universe_scope", lambda snapshot_id: {
        "status": "resolved",
        "universe_snapshot_id": snapshot_id,
        "snapshot": {"snapshot_id": snapshot_id},
        "is_strict": True,
    })
    from app.object_graph import service
    from app.stock_research import evaluation
    from app.domains.catalog import flatten_chain_nodes
    context = lambda domain: (flatten_chain_nodes(CHAIN), "fixture")
    monkeypatch.setattr(backfill, "domain_context", context)
    monkeypatch.setattr(service, "domain_context", context)
    monkeypatch.setattr(evaluation, "domain_context", context)
    init_db()
    conn = get_conn()
    try:
        conn.execute("INSERT INTO stock_basic_v2 (stock_code,stock_name,list_date,source_id,fetched_at) VALUES ('000001','Bank','1991-01-01','fixture','2026-07-20')")
        conn.execute("INSERT INTO market_universe_snapshot_v2 (snapshot_id,rule_id,rule_version,market,as_of_date,built_at,status,quality_status,state_quality_status) VALUES ('scope-1','BACKTEST_A','v1','A_SHARE','2026-07-20','2026-07-20','completed','verified','verified')")
        for day in dates:
            conn.execute("INSERT INTO trade_calendar_v2 (trade_date,market,is_open,source_id,fetched_at) VALUES (?,'CN_A_SHARE',1,'fixture','2026-07-20')", (day,))
        conn.execute(
            """
            INSERT INTO market_universe_member_v2
            (snapshot_id, entity_id, stock_code, is_included, is_tradable,
             eligibility_status, quality_status, state_quality_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("scope-1", "stock:000001.SZ", "000001", 1, 1, "eligible", "passed", "verified"),
        )
        if not missing_daily:
            for index, trade_date in enumerate(dates):
                conn.execute(
                    """INSERT INTO stock_daily_v2
                       (trade_date, stock_code, stock_name, close, pct_change, amount,
                        source_id, fetched_at, quality_status)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (trade_date, "000001", "平安银行", 10 + index / 10, 1.0, 1000000, "tushare/daily", f"{trade_date}T16:00:00Z", "verified"),
                )
        conn.execute(
            """INSERT INTO stock_financial_v2
               (report_period, stock_code, stock_name, announce_date, debt_to_assets,
                netprofit_yoy, source_id, fetched_at, quality_status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            ("2026-03-31", "000001", "平安银行", "2026-04-30", 40.0, 20.0, "tushare/fina_indicator", "2026-05-01T00:00:00Z", "verified"),
        )
        conn.commit()
    finally:
        conn.close()


def test_historical_stock_alpha_is_date_bounded_and_idempotent(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path)

    first = backfill.run_historical_stock_alpha_backfill(
        trade_date="2026-07-20",
        domain_id="demo",
        universe_snapshot_id="scope-1",
        persist=True,
    )
    second = backfill.run_historical_stock_alpha_backfill(
        trade_date="2026-07-20",
        domain_id="demo",
        universe_snapshot_id="scope-1",
        persist=True,
    )

    assert first["strict_ready"] is True
    assert first["writes_performed"] is True
    assert first["written_count"] == 1
    assert second["written_count"] == 1
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT snapshot_date, universe_snapshot_id, score_version, as_of FROM stock_score_snapshot_v2"
        ).fetchone()
        assert dict(row) == {
            "snapshot_date": "2026-07-20",
            "universe_snapshot_id": "scope-1",
            "score_version": "stock_alpha_rule_v1",
            "as_of": "2026-07-20T15:59:59+00:00",
        }
        assert conn.execute("SELECT COUNT(*) FROM stock_score_snapshot_v2").fetchone()[0] == 1
    finally:
        conn.close()


def test_historical_stock_alpha_blocks_missing_daily_input(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path, missing_daily=True)

    result = backfill.inspect_historical_stock_alpha_backfill(
        trade_date="2026-07-20",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["strict_ready"] is False
    assert "stock_daily_lookback_incomplete" in result["blocking_reasons"]
    assert result["writes_performed"] is False


def test_historical_stock_alpha_accepts_explicit_suspension_carry_forward(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path)
    conn = get_conn()
    try:
        conn.execute(
            "DELETE FROM stock_daily_v2 WHERE stock_code=? AND trade_date=?",
            ("000001", "2026-07-20"),
        )
        conn.execute(
            """INSERT INTO stock_daily_v2
               (trade_date, stock_code, stock_name, close, source_id, fetched_at, quality_status)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                "2026-07-20",
                "000001",
                "平安银行",
                11.9,
                "derived/suspension_carry_forward_v1",
                "2026-07-20T16:00:00Z",
                "verified",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    result, profiles, _ = backfill._prepare(
        trade_date="2026-07-20",
        domain_id="demo",
        universe_snapshot_id="scope-1",
        lookback_sessions=20,
    )

    assert result["strict_ready"] is True
    profile = profiles["000001"]
    assert "suspension_carry_forward" in profile["quality_flags"]
    assert "derived/suspension_carry_forward_v1" in profile["source_summary"][0]["source_ids"]


def test_historical_stock_alpha_excludes_confirmed_financial_boundary(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path)
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE stock_financial_v2 SET netprofit_yoy=NULL, debt_to_assets=NULL "
            "WHERE stock_code=? AND report_period=?",
            ("000001", "2026-03-31"),
        )
        conn.commit()
    finally:
        conn.close()
    upsert_individual_boundary_case(
        object_type="stock_financial",
        object_key="000001",
        report_periods=["2026-03-31"],
        fields=["netprofit_yoy", "debt_to_assets"],
        evidence={"verification": "fallback_chain_exhausted"},
    )

    result = backfill.inspect_historical_stock_alpha_backfill(
        trade_date="2026-07-20",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["strict_ready"] is True
    assert result["blocking_reasons"] == []
    assert result["excluded_boundary_stock_codes"] == ["000001"]
    assert result["score_stock_count"] == 0
    assert result["layers"][3]["status"] == "passed"
    assert result["layers"][4]["expected_count"] == 0
