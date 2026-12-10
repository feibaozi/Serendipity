import json

from app.db.connection import get_conn, init_db
from app.research.theme_review_context import build_theme_review_context


def _insert_event(conn, event_id: str, event_time: str, theme_id: str = "theme-a") -> None:
    conn.execute(
        """
        INSERT INTO research_event_v2
        (research_event_id, event_time, event_type, domain_id, theme_id,
         chain_node_id, universe_snapshot_id, scope_status, status, metadata_json, created_at)
        VALUES (?, ?, 'theme_push', 'demo', ?, 'node-a', 'u-1', 'resolved', 'active', ?, ?)
        """,
        (event_id, event_time, theme_id, '{"theme_name":"示例题材"}', event_time),
    )


def _insert_return(
    conn,
    event_id: str,
    horizon: int,
    calc_date: str,
    *,
    basket: float | None,
    benchmark: float | None,
    excess: float | None,
    status: str = "settled",
    detail: dict | None = None,
) -> None:
    detail_payload = detail or {}
    if status == "settled" and not detail_payload:
        detail_payload = {
            "benchmark": {"exit_trade_date": calc_date},
        }
    conn.execute(
        """
        INSERT INTO research_basket_return_v2
        (research_event_id, universe_snapshot_id, horizon_days, calc_date,
         basket_return_pct, benchmark_return_pct, excess_return_pct,
         max_drawdown_pct, status, detail_json, created_at)
        VALUES (?, 'u-1', ?, ?, ?, ?, ?, -2.0, ?, ?, ?)
        """,
        (
            event_id,
            horizon,
            calc_date,
            basket,
            benchmark,
            excess,
            status,
            json.dumps(detail_payload, ensure_ascii=False),
            calc_date,
        ),
    )


def _insert_basket(conn, event_id: str, stock_code: str, stock_name: str, weight: float = 0.5) -> None:
    conn.execute(
        """
        INSERT INTO research_basket_v2
        (research_event_id, stock_code, stock_name, weight, entry_trade_date,
         entry_price, selection_reason_json, created_at, universe_snapshot_id)
        VALUES (?, ?, ?, ?, '2026-08-01', 10.0, '{}', '2026-08-01', 'u-1')
        """,
        (event_id, stock_code, stock_name, weight),
    )


def _insert_signal(conn, stock_code: str, stock_name: str, *, event_date: str, action_label: str) -> None:
    conn.execute(
        """
        INSERT INTO trade_signal_snapshot_v2
        (snapshot_id, stock_code, stock_name, domain_id, theme_id, chain_node_id,
         score_type, score_version, score_schema_version, universe_snapshot_id,
         scope_status, snapshot_date, as_of, total_score, action_label,
         score_json, source_quality_json, created_at, updated_at)
        VALUES (?, ?, ?, 'demo', 'theme-a', 'node-a', 'trade_signal',
                'trade_signal_rule_v1', 'score_v2_protocol_v1', 'u-1', 'resolved',
                ?, ?, 72.5, ?, '{}', '{}', ?, ?)
        """,
        (
            f"signal-{stock_code}-{event_date}",
            stock_code,
            stock_name,
            event_date,
            f"{event_date}T16:00:00+08:00",
            action_label,
            event_date,
            event_date,
        ),
    )


def test_context_cuts_events_and_settlements_at_requested_date(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "theme_review_context.db")
    init_db()
    conn = get_conn()
    try:
        _insert_event(conn, "event-before", "2026-08-01T10:00:00+08:00")
        _insert_event(conn, "event-same-day", "2026-08-10T10:00:00+08:00")
        _insert_event(conn, "event-future", "2026-08-11T10:00:00+08:00")
        _insert_return(conn, "event-before", 5, "2026-08-06", basket=8.0, benchmark=3.0, excess=5.0)
        _insert_return(conn, "event-before", 10, "2026-08-10", basket=10.0, benchmark=4.0, excess=6.0)
        _insert_return(conn, "event-before", 20, "2026-08-11", basket=20.0, benchmark=5.0, excess=15.0)
        conn.commit()
    finally:
        conn.close()

    result = build_theme_review_context(
        domain_id="demo",
        theme_id="theme-a",
        before_trade_date="2026-08-10",
    )
    data = result["data"]

    assert data["status"] == "partial"
    assert data["event_count"] == 1
    assert data["source_event_ids"] == ["event-before"]
    assert data["horizons"]["5"]["average_excess_return_pct"] == 5.0
    assert data["horizons"]["10"]["average_excess_return_pct"] == 6.0
    assert data["horizons"]["20"]["status"] == "insufficient"
    assert data["policy"]["future_data_used"] is False


def test_missing_benchmark_is_partial_and_not_zero(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "theme_review_missing_benchmark.db")
    init_db()
    conn = get_conn()
    try:
        _insert_event(conn, "event-no-benchmark", "2026-08-01T10:00:00+08:00")
        _insert_return(
            conn,
            "event-no-benchmark",
            5,
            "2026-08-06",
            basket=8.0,
            benchmark=None,
            excess=None,
        )
        conn.commit()
    finally:
        conn.close()

    data = build_theme_review_context(
        domain_id="demo",
        theme_id="theme-a",
        before_trade_date="2026-08-10",
    )["data"]
    horizon = data["horizons"]["5"]

    assert data["status"] == "insufficient"
    assert horizon["status"] == "partial"
    assert horizon["average_basket_return_pct"] == 8.0
    assert horizon["average_benchmark_return_pct"] is None
    assert horizon["average_excess_return_pct"] is None
    assert horizon["benchmark_win_rate_pct"] is None
    assert horizon["conclusion_robustness"]["status"] == "insufficient_data"


def test_context_exposes_stock_attribution_and_event_day_signals(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "theme_review_attribution.db")
    init_db()
    conn = get_conn()
    try:
        _insert_event(conn, "event-attribution", "2026-08-01T10:00:00+08:00")
        _insert_basket(conn, "event-attribution", "000001", "示例一", 0.5)
        _insert_basket(conn, "event-attribution", "000002", "示例二", 0.5)
        _insert_signal(conn, "000001", "示例一", event_date="2026-08-01", action_label="track")
        detail = {
            "curve": [{"day_index": 5, "trade_date": "2026-08-08"}],
            "attribution": {
                "stocks": [
                    {"stock_code": "000001", "stock_name": "示例一", "weight": 0.5, "return_pct": 10.0, "contribution_pct": 5.0},
                    {"stock_code": "000002", "stock_name": "示例二", "weight": 0.5, "return_pct": 2.0, "contribution_pct": 1.0},
                ],
                "top_contributors": [
                    {"stock_code": "000001", "stock_name": "示例一", "weight": 0.5, "return_pct": 10.0, "contribution_pct": 5.0},
                ],
                "top_drags": [],
                "top1_abs_concentration_pct": 83.33,
            }
        }
        _insert_return(
            conn,
            "event-attribution",
            5,
            "2026-08-08",
            basket=6.0,
            benchmark=2.0,
            excess=4.0,
            detail=detail,
        )
        conn.commit()
    finally:
        conn.close()

    event = build_theme_review_context(
        domain_id="demo",
        theme_id="theme-a",
        before_trade_date="2026-08-10",
    )["data"]["events"][0]

    attribution = event["horizons"]["5"]["attribution"]
    assert attribution["status"] == "available"
    assert attribution["coverage_pct"] == 100.0
    assert attribution["top_contributors"][0]["stock_code"] == "000001"
    assert attribution["top1_abs_concentration_pct"] == 83.33
    assert event["action_signal"]["status"] == "partial"
    assert event["action_signal"]["coverage_pct"] == 50.0
    assert event["action_signal"]["action_label_counts"] == {"track": 1}
    assert event["action_signal"]["signals"][0]["stock_code"] == "000001"


def test_settlement_cutoff_uses_trade_date_when_result_written_later(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "theme_review_delayed_write.db")
    init_db()
    conn = get_conn()
    try:
        _insert_event(conn, "event-delayed-write", "2026-08-14T10:00:00+08:00")
        _insert_basket(conn, "event-delayed-write", "000636", "示例股票", 1.0)
        detail = {
            "curve": [{"day_index": 5, "trade_date": "2026-08-21"}],
            "stocks": [{"stock_code": "000636", "exit_trade_date": "2026-08-21"}],
            "benchmark": {"exit_trade_date": "2026-08-21"},
            "attribution": {
                "stocks": [{"stock_code": "000636", "contribution_pct": 4.0}],
            },
        }
        _insert_return(
            conn,
            "event-delayed-write",
            5,
            "2026-08-27",
            basket=4.0,
            benchmark=1.0,
            excess=3.0,
            detail=detail,
        )
        conn.commit()
    finally:
        conn.close()

    horizon = build_theme_review_context(
        domain_id="demo",
        theme_id="theme-a",
        before_trade_date="2026-08-21",
    )["data"]["horizons"]["5"]

    assert horizon["status"] == "available"
    assert horizon["settled_event_count"] == 1
    assert horizon["average_excess_return_pct"] == 3.0
    assert build_theme_review_context(
        domain_id="demo",
        theme_id="theme-a",
        before_trade_date="2026-08-20",
    )["data"]["horizons"]["5"]["status"] == "insufficient"
