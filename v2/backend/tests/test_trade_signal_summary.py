import json

from fastapi.testclient import TestClient

from app import db
from app.db.connection import get_conn, init_db
from app.main import app
from app.signals.action_review import list_trade_signal_review_cohorts, summarize_trade_signal_reviews


def _insert_review(
    *,
    snapshot_id: str,
    stock_code: str,
    stock_name: str,
    domain_id: str,
    theme_id: str,
    action_label: str,
    snapshot_date: str = "2026-08-01",
    horizon_days: int,
    status: str,
    forward_return_pct: float | None,
    max_drawdown_pct: float | None,
    detail: dict,
) -> None:
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO trade_signal_review_v2 (
                review_id, snapshot_id, stock_code, stock_name, domain_id, theme_id,
                score_version, review_version, snapshot_date, action_label, horizon_days,
                forward_return_pct, max_drawdown_pct, status, quality_status, detail_json,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"review-{snapshot_id}-{horizon_days}",
                snapshot_id,
                stock_code,
                stock_name,
                domain_id,
                theme_id,
                "trade_signal_rule_v1",
                "trade_signal_review_rule_v1",
                snapshot_date,
                action_label,
                horizon_days,
                forward_return_pct,
                max_drawdown_pct,
                status,
                "passed",
                json.dumps(detail, ensure_ascii=False),
                "2026-08-15T00:00:00+00:00",
                "2026-08-15T00:00:00+00:00",
            ),
        )
        conn.commit()
    finally:
        conn.close()


def test_trade_signal_summary_aggregates_settled_and_benchmark_metrics(monkeypatch, tmp_path):
    monkeypatch.setattr(db.connection, "get_v2_db_path", lambda: tmp_path / "summary.db")
    init_db()
    _insert_review(
        snapshot_id="snapshot-1",
        stock_code="000001",
        stock_name="测试一号",
        domain_id="demo",
        theme_id="theme-a",
        action_label="candidate",
        horizon_days=5,
        status="settled",
        forward_return_pct=5.0,
        max_drawdown_pct=-1.0,
        detail={"benchmark_status": "passed", "excess_return_pct": 4.0, "outcome": "outperformed"},
    )
    _insert_review(
        snapshot_id="snapshot-2",
        stock_code="000002",
        stock_name="测试二号",
        domain_id="demo",
        theme_id="theme-b",
        action_label="track",
        snapshot_date="2026-08-02",
        horizon_days=5,
        status="ongoing",
        forward_return_pct=None,
        max_drawdown_pct=None,
        detail={},
    )
    _insert_review(
        snapshot_id="snapshot-3",
        stock_code="000003",
        stock_name="测试三号",
        domain_id="other",
        theme_id="theme-c",
        action_label="candidate",
        horizon_days=5,
        status="settled",
        forward_return_pct=-2.0,
        max_drawdown_pct=-3.0,
        detail={"benchmark_status": "passed", "excess_return_pct": -3.0, "outcome": "underperformed"},
    )
    _insert_review(
        snapshot_id="snapshot-1",
        stock_code="000001",
        stock_name="测试一号",
        domain_id="demo",
        theme_id="theme-a",
        action_label="candidate",
        horizon_days=10,
        status="settled",
        forward_return_pct=8.0,
        max_drawdown_pct=-2.0,
        detail={"benchmark_status": "unavailable"},
    )

    result = summarize_trade_signal_reviews()

    horizon = result["by_horizon"]["5"]
    assert horizon["overall"]["review_count"] == 3
    assert horizon["overall"]["snapshot_count"] == 3
    assert horizon["overall"]["settled_count"] == 2
    assert horizon["overall"]["coverage_pct"] == 66.6667
    assert horizon["overall"]["average_forward_return_pct"] == 1.5
    assert horizon["overall"]["average_excess_return_pct"] == 0.5
    assert horizon["overall"]["benchmark_win_rate_pct"] == 50.0
    assert {row["key"] for row in horizon["by_domain"]} == {"demo", "other"}
    assert {row["key"] for row in horizon["by_theme"]} == {"demo/theme-a", "demo/theme-b", "other/theme-c"}
    assert horizon["by_stock"][0]["label"] == "测试一号"
    assert result["by_horizon"]["10"]["overall"]["review_count"] == 1

    filtered = summarize_trade_signal_reviews(domain_id="demo", horizon_days=5)
    assert filtered["review_row_count"] == 2
    assert filtered["by_horizon"]["5"]["overall"]["settled_count"] == 1

    dated = summarize_trade_signal_reviews(domain_id="demo", snapshot_date="2026-08-01", horizon_days=5)
    assert dated["review_row_count"] == 1
    assert dated["filters"]["snapshot_date"] == "2026-08-01"


def test_trade_signal_summary_api_returns_static_aggregation(monkeypatch):
    from app.api import signals as api_signals

    monkeypatch.setattr(
        api_signals,
        "summarize_trade_signal_reviews",
        lambda **kwargs: {
            "summary_version": "trade_signal_summary_rule_v1",
            "filters": kwargs,
            "horizon_days": [5],
            "review_row_count": 0,
            "benchmark": {"status": "unavailable", "compared_row_count": 0},
            "by_horizon": {"5": {"overall": {}, "by_action": [], "by_domain": [], "by_theme": [], "by_stock": []}},
        },
    )

    response = TestClient(app).get("/api/v2/signals/review-summary?domain_id=demo&snapshot_date=2026-08-01&horizon_days=5")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["summary_version"] == "trade_signal_summary_rule_v1"
    assert payload["data"]["filters"]["domain_id"] == "demo"
    assert payload["data"]["filters"]["snapshot_date"] == "2026-08-01"


def test_trade_signal_review_cohort_keeps_unsettled_cash_and_reports_contributors(monkeypatch, tmp_path):
    monkeypatch.setattr(db.connection, "get_v2_db_path", lambda: tmp_path / "cohort.db")
    init_db()
    _insert_review(
        snapshot_id="snapshot-1",
        stock_code="000001",
        stock_name="测试一号",
        domain_id="demo",
        theme_id="theme-a",
        action_label="candidate",
        horizon_days=5,
        status="settled",
        forward_return_pct=10.0,
        max_drawdown_pct=-2.0,
        detail={"benchmark": {"benchmark_status": "passed", "benchmark_return_pct": 2.0}},
    )
    _insert_review(
        snapshot_id="snapshot-2",
        stock_code="000002",
        stock_name="测试二号",
        domain_id="demo",
        theme_id="theme-a",
        action_label="candidate",
        horizon_days=5,
        status="ongoing",
        forward_return_pct=None,
        max_drawdown_pct=None,
        detail={},
    )

    result = list_trade_signal_review_cohorts(domain_id="demo", horizon_days=5)

    assert result["cohort_count"] == 1
    cohort = result["cohorts"][0]
    assert cohort["member_count"] == 2
    assert cohort["settled_count"] == 1
    assert cohort["status"] == "partial"
    assert cohort["portfolio_return_pct"] == 5.0
    assert cohort["benchmark_return_pct"] == 2.0
    assert cohort["excess_return_pct"] == 3.0
    assert cohort["top_contributors"][0]["stock_code"] == "000001"
    assert cohort["top_contributors"][0]["contribution_pct_points"] == 5.0


def test_trade_signal_review_cohort_api_returns_payload(monkeypatch):
    from app.api import signals as api_signals

    monkeypatch.setattr(
        api_signals,
        "list_trade_signal_review_cohorts",
        lambda **kwargs: {
            "cohort_version": "trade_signal_cohort_review_rule_v1",
            "filters": kwargs,
            "horizon_days": [5],
            "review_row_count": 0,
            "cohort_count": 0,
            "cohorts": [],
        },
    )

    response = TestClient(app).get("/api/v2/signals/review-cohorts?domain_id=demo&snapshot_date=2026-08-01&horizon_days=5")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["cohort_version"] == "trade_signal_cohort_review_rule_v1"
    assert payload["data"]["filters"]["snapshot_date"] == "2026-08-01"
