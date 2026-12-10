from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app import db
from app.db.connection import get_conn, init_db
from app.main import app
from app.research.comparison import (
    build_research_comparison,
    build_research_comparison_matrix,
    build_research_domain_comparison,
    build_research_event_comparison,
    build_research_recognition_comparison,
    build_research_stability_summary,
)
from app.research.service import (
    build_research_event_explanation,
    build_research_observation_points,
    build_research_similar_cases,
)


def _seed_comparison_db() -> None:
    conn = get_conn()
    try:
        events = [
            ("event-a1", "2026-08-01T00:00:00+08:00", "demo", "theme-a", "题材 A"),
            ("event-a2", "2026-08-02T00:00:00+08:00", "demo", "theme-a", "题材 A"),
            ("event-b1", "2026-08-03T00:00:00+08:00", "demo", "theme-b", "题材 B"),
        ]
        for event_id, event_time, domain_id, theme_id, theme_name in events:
            metadata = {
                "theme_name": theme_name,
                "source_context": {
                    "theme_score": 50.0 if event_id == "event-a1" else 62.0 if event_id == "event-a2" else 30.0,
                    "theme_stage": "观察" if event_id == "event-a1" else "启动" if event_id == "event-a2" else "退潮",
                },
            }
            conn.execute(
                """
                INSERT INTO research_event_v2
                (research_event_id, event_time, event_type, domain_id, theme_id,
                 status, metadata_json, created_at)
                VALUES (?, ?, 'theme_push', ?, ?, 'active', ?, ?)
                """,
                (event_id, event_time, domain_id, theme_id, json.dumps(metadata), event_time),
            )
        conn.executemany(
            """
            INSERT INTO research_basket_return_v2
            (research_event_id, horizon_days, calc_date, basket_return_pct,
             benchmark_return_pct, excess_return_pct, max_drawdown_pct, status,
             detail_json, created_at)
            VALUES (?, 5, ?, ?, ?, ?, ?, ?, '{}', ?)
            """,
            [
                ("event-a1", "2026-08-10", 8.0, 3.0, 5.0, -2.0, "settled", "2026-08-10"),
                ("event-a2", "2026-08-10", None, None, None, None, "ongoing", "2026-08-10"),
                ("event-b1", "2026-08-10", -2.0, 1.0, -3.0, -4.0, "settled", "2026-08-10"),
            ],
        )
        for horizon, rows in (
            (
                10,
                [
                    ("event-a1", "2026-08-15", 10.0, 3.0, 7.0, -3.0, "settled", "2026-08-15"),
                ],
            ),
            (
                20,
                [
                    ("event-a1", "2026-08-25", 12.0, 3.0, 9.0, -4.0, "settled", "2026-08-25"),
                ],
            ),
        ):
            conn.executemany(
                """
                INSERT INTO research_basket_return_v2
                (research_event_id, horizon_days, calc_date, basket_return_pct,
                 benchmark_return_pct, excess_return_pct, max_drawdown_pct, status,
                 detail_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, '{}', ?)
                """,
                [(event_id, horizon, *values) for event_id, *values in rows],
            )
        conn.execute(
            """
            INSERT INTO trade_signal_review_v2
            (review_id, snapshot_id, stock_code, stock_name, domain_id, theme_id,
             score_version, review_version, snapshot_date, action_label, horizon_days,
             forward_return_pct, max_drawdown_pct, status, quality_status, detail_json,
             created_at, updated_at)
            VALUES ('review-a', 'snapshot-a', '000001', '测试一号', 'demo', 'theme-a',
                    'score-v2', 'review-v1', '2026-08-01', 'candidate', 5,
                    6.0, -1.0, 'settled', 'passed',
                    '{"benchmark_status":"passed","excess_return_pct":4.0,"outcome":"outperformed"}',
                    '2026-08-10', '2026-08-10')
            """
        )
        for horizon, review_id in ((10, "review-a-10"), (20, "review-a-20")):
            conn.execute(
                """
                INSERT INTO trade_signal_review_v2
                (review_id, snapshot_id, stock_code, stock_name, domain_id, theme_id,
                 score_version, review_version, snapshot_date, action_label, horizon_days,
                 forward_return_pct, max_drawdown_pct, status, quality_status, detail_json,
                 created_at, updated_at)
                    VALUES (?, ?, '000001', '测试一号', 'demo', 'theme-a',
                            'score-v2', 'review-v1', '2026-08-01', 'candidate', ?,
                            ?, -1.0, 'settled', 'passed',
                            ?,
                            '2026-08-10', '2026-08-10')
                    """,
                (
                    review_id,
                    f"snapshot-a-{horizon}",
                    horizon,
                    float(horizon),
                    json.dumps(
                        {
                            "benchmark_status": "passed",
                            "excess_return_pct": float(horizon - 1),
                            "outcome": "outperformed",
                        }
                    ),
                ),
            )
        conn.commit()
    finally:
        conn.close()


def test_research_comparison_joins_event_and_signal_metrics(monkeypatch, tmp_path):
    monkeypatch.setattr(db.connection, "get_v2_db_path", lambda: tmp_path / "comparison.db")
    init_db()
    _seed_comparison_db()

    result = build_research_comparison(domain_id="demo", horizon_days=5)

    assert result["comparison_version"] == "research_comparison_rule_v1"
    assert result["event_count"] == 3
    assert result["signal_review_count"] == 1
    rows = {row["theme_id"]: row for row in result["rows"]}
    assert rows["theme-a"]["research"]["event_count"] == 2
    assert rows["theme-a"]["research"]["settled_event_count"] == 1
    assert rows["theme-a"]["research"]["status"] == "partial"
    assert rows["theme-a"]["signal"]["average_forward_return_pct"] == 6.0
    assert rows["theme-b"]["research"]["average_excess_return_pct"] == -3.0
    assert rows["theme-b"]["signal"] is None


def test_research_domain_comparison_ranks_only_domains_with_minimum_settled_events(monkeypatch, tmp_path):
    monkeypatch.setattr(db.connection, "get_v2_db_path", lambda: tmp_path / "domain_comparison.db")
    init_db()
    _seed_comparison_db()
    conn = get_conn()
    try:
        for event_id, event_time, excess in (
            ("event-c1", "2026-08-04T00:00:00+08:00", 4.0),
            ("event-c2", "2026-08-05T00:00:00+08:00", 6.0),
        ):
            metadata = json.dumps({"theme_name": "题材 C"})
            conn.execute(
                """
                INSERT INTO research_event_v2
                (research_event_id, event_time, event_type, domain_id, theme_id,
                 status, metadata_json, created_at)
                VALUES (?, ?, 'theme_push', 'demo-2', 'theme-c', 'active', ?, ?)
                """,
                (event_id, event_time, metadata, event_time),
            )
            conn.execute(
                """
                INSERT INTO research_basket_return_v2
                (research_event_id, horizon_days, calc_date, basket_return_pct,
                 benchmark_return_pct, excess_return_pct, max_drawdown_pct, status,
                 detail_json, created_at)
                VALUES (?, 5, '2026-08-10', ?, 1.0, ?, -1.0, 'settled', '{}', '2026-08-10')
                """,
                (event_id, excess + 1.0, excess),
            )
        conn.commit()
    finally:
        conn.close()

    result = build_research_domain_comparison(horizon_days=5)

    assert result["comparison_version"] == "research_domain_comparison_rule_v1"
    assert result["domain_count"] == 2
    assert result["comparable_domain_count"] == 2
    rows = {row["domain_id"]: row for row in result["rows"]}
    assert rows["demo"]["metrics"]["settled_event_count"] == 2
    assert rows["demo-2"]["metrics"]["average_excess_return_pct"] == 5.0
    assert rows["demo-2"]["best_event"]["research_event_id"] == "event-c2"
    assert result["conclusion"]["code"] == "highest_average_excess"
    assert result["conclusion"]["winner_domain_id"] == "demo-2"


def test_research_comparison_api_rejects_unsupported_horizon():
    response = TestClient(app).get("/api/v2/research/comparison?horizon_days=7")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is False
    assert "只支持" in payload["error"]


def test_research_comparison_matrix_classifies_multi_horizon_pattern(monkeypatch, tmp_path):
    monkeypatch.setattr(db.connection, "get_v2_db_path", lambda: tmp_path / "comparison_matrix.db")
    init_db()
    _seed_comparison_db()

    result = build_research_comparison_matrix(domain_id="demo")

    assert result["matrix_version"] == "research_comparison_matrix_rule_v1"
    assert result["horizons"] == [5, 10, 20]
    row = next(item for item in result["rows"] if item["theme_id"] == "theme-a")
    assert set(row["horizons"]) == {"5", "10", "20"}
    assert row["research_pattern"]["code"] == "trend_continuation"
    assert row["signal_pattern"]["code"] == "trend_continuation"
    assert row["combined_pattern"]["code"] == "trend_continuation"
    assert row["combined_pattern"]["quality_status"] == "partial"


def test_research_event_comparison_exposes_each_event_and_repeatability(monkeypatch, tmp_path):
    monkeypatch.setattr(db.connection, "get_v2_db_path", lambda: tmp_path / "event_comparison.db")
    init_db()
    _seed_comparison_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            UPDATE research_basket_return_v2
            SET basket_return_pct=-1.0, benchmark_return_pct=1.0,
                excess_return_pct=-2.0, max_drawdown_pct=-3.0,
                status='settled'
            WHERE research_event_id='event-a2' AND horizon_days=5
            """
        )
        conn.commit()
    finally:
        conn.close()

    result = build_research_event_comparison(domain_id="demo", theme_id="theme-a")

    assert result["comparison_version"] == "research_event_comparison_rule_v1"
    assert result["event_count"] == 2
    group = result["groups"][0]
    assert group["event_count"] == 2
    assert group["repeatability"]["code"] == "event_dispersion"
    assert group["horizon_summary"]["5"]["settled_event_count"] == 2
    assert group["horizon_summary"]["5"]["average_excess_return_pct"] == 1.5
    assert {item["research_event_id"] for item in group["events"]} == {"event-a1", "event-a2"}
    assert group["phase_summary"]["code"] == "stage_changed"
    assert group["phase_summary"]["stage_path"] == ["观察", "启动"]
    assert group["phase_summary"]["score_delta"] == 12.0
    assert group["phase_summary"]["post_transition_outcome"]["settled_event_count"] == 1
    assert group["phase_timeline"][1]["stage_transition_code"] == "changed"
    assert group["phase_timeline"][1]["days_since_previous"] == 1


def test_research_event_comparison_exposes_compact_decision_chain(monkeypatch, tmp_path):
    monkeypatch.setattr(db.connection, "get_v2_db_path", lambda: tmp_path / "event_decision_chain.db")
    init_db()
    _seed_comparison_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            UPDATE research_event_v2
            SET metadata_json=?
            WHERE research_event_id='event-a1'
            """,
            (json.dumps({
                "theme_name": "题材 A",
                "timeline": [{
                    "trade_date": "2026-08-01",
                    "industrial_logic_score": 72.4,
                    "market_confirmation_score": 64.5,
                    "stage_label": "启动",
                    "stage_score": 61.0,
                    "signals": [{"stock_code": "000001.SZ", "action_label": "candidate", "total_score": 83.0}],
                    "version_contract": {
                        "theme_score_version": "theme_mainline_dynamic_v2",
                        "theme_stage_version": "theme_stage_rule_v1",
                        "trade_signal_version": "trade_signal_rule_v1",
                    },
                }],
            }, ensure_ascii=False),),
        )
        conn.commit()
    finally:
        conn.close()

    result = build_research_event_comparison(domain_id="demo", theme_id="theme-a")
    event = next(item for item in result["groups"][0]["events"] if item["research_event_id"] == "event-a1")
    chain = event["decision_chain"]

    assert chain["version"] == "research_decision_chain_explanation_v1"
    assert chain["status"] == "complete"
    assert chain["available_count"] == 4
    assert chain["nodes"][0]["score"] == 72.4
    assert chain["nodes"][3]["value"] == "candidate"
    assert chain["nodes"][3]["source"]["stock_code"] == "000001.SZ"

    detail_chain = build_research_event_explanation("event-a1")["data"]["decision_chain"]
    assert chain["status"] == detail_chain["status"]
    assert chain["available_count"] == detail_chain["available_count"]
    assert chain["missing_nodes"] == detail_chain["missing_nodes"]


def test_research_stability_summary_calculates_horizon_gate_and_filters(monkeypatch, tmp_path):
    monkeypatch.setattr(db.connection, "get_v2_db_path", lambda: tmp_path / "stability_summary.db")
    init_db()
    _seed_comparison_db()
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE research_event_v2 SET chain_node_id='chain-a', metadata_json=? WHERE research_event_id IN ('event-a1', 'event-a2')",
            (json.dumps({"theme_name": "题材 A", "source_context": {"action_label": "candidate"}}),),
        )
        conn.executemany(
            """
            INSERT INTO research_basket_return_v2
            (research_event_id, horizon_days, calc_date, basket_return_pct,
             benchmark_return_pct, excess_return_pct, max_drawdown_pct, status,
             detail_json, created_at)
            VALUES (?, ?, ?, ?, 1.0, ?, -2.0, 'settled', '{}', ?)
            """,
            [
                ("event-a2", 5, "2026-08-11", 7.0, 6.0, "2026-08-11"),
                ("event-a2", 10, "2026-08-15", 7.0, 6.0, "2026-08-15"),
                ("event-a2", 20, "2026-08-25", 9.0, 8.0, "2026-08-25"),
            ],
        )
        conn.execute(
            "UPDATE research_basket_return_v2 SET status='settled' WHERE research_event_id='event-a1'"
        )
        conn.commit()
    finally:
        conn.close()

    result = build_research_stability_summary(
        domain_id="demo",
        theme_id="theme-a",
        chain_node_id="chain-a",
        action_label="candidate",
        start_date="2026-08-01",
        end_date="2026-08-05",
    )

    assert result["stability_version"] == "research_stability_summary_rule_v1"
    assert result["event_count"] == 2
    assert result["status"] == "observation"
    assert result["horizon_summary"]["5"]["settled_event_count"] == 2
    assert result["horizon_summary"]["5"]["status"] == "observation"
    assert result["horizon_summary"]["5"]["median_excess_return_pct"] == 5.5
    assert result["horizon_summary"]["5"]["best_event"]["research_event_id"] == "event-a2"
    assert sum(item["count"] for item in result["horizon_summary"]["5"]["excess_return_distribution"]) == 2
    assert result["horizon_summary"]["5"]["uncertainty_summary"]["sample_count"] == 2
    assert result["groups"][0]["horizons"]["5"]["uncertainty_summary"]["sample_count"] >= 1
    assert result["groups"][0]["theme_name"] == "题材 A"

    cutoff_result = build_research_stability_summary(
        domain_id="demo",
        theme_id="theme-a",
        as_of_date="2026-08-12",
    )
    assert cutoff_result["filters"]["as_of_date"] == "2026-08-12"
    assert cutoff_result["statistical_inference"]["as_of_date"] == "2026-08-12"
    assert cutoff_result["horizon_summary"]["10"]["settled_event_count"] == 0
    assert cutoff_result["statistical_inference"]["horizons"]["10"]["sample_count"] == 0


def test_research_stability_summary_exposes_decision_chain_coverage(monkeypatch, tmp_path):
    monkeypatch.setattr(db.connection, "get_v2_db_path", lambda: tmp_path / "decision_chain_coverage.db")
    init_db()
    _seed_comparison_db()
    conn = get_conn()
    try:
        complete_timeline = {
            "trade_date": "2026-08-01",
            "industrial_logic_score": 72.4,
            "market_confirmation_score": 64.5,
            "stage_label": "启动",
            "stage_score": 61.0,
            "signals": [{"stock_code": "000001.SZ", "action_label": "candidate", "total_score": 83.0}],
        }
        partial_timeline = {
            "trade_date": "2026-08-02",
            "industrial_logic_score": 68.0,
        }
        conn.execute(
            "UPDATE research_event_v2 SET metadata_json=? WHERE research_event_id='event-a1'",
            (json.dumps({"theme_name": "题材 A", "timeline": [complete_timeline]}),),
        )
        conn.execute(
            "UPDATE research_event_v2 SET metadata_json=? WHERE research_event_id='event-a2'",
            (json.dumps({"theme_name": "题材 A", "timeline": [partial_timeline]}),),
        )
        conn.commit()
    finally:
        conn.close()

    result = build_research_stability_summary(domain_id="demo", theme_id="theme-a")
    coverage = result["decision_chain_coverage"]
    nodes = {item["key"]: item for item in coverage["nodes"]}

    assert coverage["version"] == "research_decision_chain_coverage_v1"
    assert coverage["status"] == "partial"
    assert coverage["event_count"] == 2
    assert coverage["complete_event_count"] == 1
    assert coverage["partial_event_count"] == 1
    assert coverage["complete_coverage_pct"] == 50.0
    assert nodes["industrial_logic"]["available_event_count"] == 2
    assert nodes["market_confirmation"]["available_event_count"] == 1

    readiness = result["conclusion_readiness"]
    assert readiness["version"] == "research_conclusion_readiness_v1"
    assert readiness["status"] == "partial"
    assert readiness["event_count"] == 2
    assert readiness["decision_chain_complete_event_count"] == 1
    assert readiness["full_horizon_settled_event_count"] == 1
    assert readiness["ready_event_count"] == 1
    assert readiness["horizons"][0]["ready_event_count"] == 1

    complete_only = build_research_stability_summary(
        domain_id="demo",
        theme_id="theme-a",
        decision_chain_status="complete",
    )
    assert complete_only["event_count"] == 1
    assert complete_only["filters"]["decision_chain_status"] == "complete"
    assert complete_only["decision_chain_coverage"]["event_count"] == 1
    assert complete_only["conclusion_readiness"]["status"] == "ready"
    assert complete_only["conclusion_readiness"]["ready_event_count"] == 1

    with pytest.raises(ValueError, match="决策证据状态"):
        build_research_stability_summary(domain_id="demo", decision_chain_status="unknown")


def test_research_stability_summary_excludes_historical_reconstructed_samples(monkeypatch, tmp_path):
    monkeypatch.setattr(db.connection, "get_v2_db_path", lambda: tmp_path / "stability_sample_policy.db")
    init_db()
    _seed_comparison_db()
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE research_event_v2 SET metadata_json=? WHERE research_event_id='event-a1'",
            (json.dumps({
                "theme_name": "题材 A",
                "sample_mode": "historical_backfill",
                "event_origin": "historical_reconstructed",
            }),),
        )
        conn.commit()
    finally:
        conn.close()

    result = build_research_stability_summary(domain_id="demo")

    assert result["event_count"] == 2
    assert result["sample_policy"]["included_origin"] == "live_observed"
    assert result["sample_policy"]["excluded_event_count"] == 1
    assert result["filters"]["sample_origin"] == "live_observed"
    assert all(
        event["sample_origin"] != "historical_reconstructed"
        for group in result["groups"]
        for event in group["events"]
    )


def test_research_recognition_comparison_separates_first_signal_and_lagged(monkeypatch, tmp_path):
    monkeypatch.setattr(db.connection, "get_v2_db_path", lambda: tmp_path / "recognition_comparison.db")
    init_db()
    _seed_comparison_db()
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE research_event_v2 SET metadata_json=? WHERE research_event_id='event-a1'",
            (json.dumps({
                "theme_name": "题材 A",
                "sample_mode": "historical_backfill",
                "historical_recognition_mode": "first_signal",
                "historical_lag_days": 0,
            }),),
        )
        conn.execute(
            "UPDATE research_event_v2 SET metadata_json=? WHERE research_event_id='event-a2'",
            (json.dumps({
                "theme_name": "题材 A",
                "sample_mode": "historical_backfill",
                "historical_recognition_mode": "lagged",
                "historical_lag_days": 2,
            }),),
        )
        conn.execute(
            "UPDATE research_basket_return_v2 SET status='settled', basket_return_pct=4.0, benchmark_return_pct=1.0, excess_return_pct=3.0 WHERE research_event_id='event-a2' AND horizon_days=5"
        )
        conn.commit()
    finally:
        conn.close()

    result = build_research_recognition_comparison(domain_id="demo")

    assert result["comparison_version"] == "research_recognition_comparison_rule_v1"
    assert result["event_count"] == 3
    modes = {item["mode"]: item for item in result["modes"]}
    assert modes["first_signal"]["event_count"] == 1
    assert modes["lagged"]["event_count"] == 1
    assert modes["unclassified"]["event_count"] == 1
    assert modes["lagged"]["average_lag_days"] == 2.0
    assert modes["first_signal"]["horizons"]["5"]["average_excess_return_pct"] == 5.0
    assert modes["lagged"]["horizons"]["5"]["average_excess_return_pct"] == 3.0
    assert result["conclusions"]["5"]["status"] == "partial"
    assert result["conclusions"]["5"]["average_excess_delta_pct"] == -2.0


def test_research_event_comparison_api_returns_groups(monkeypatch):
    from app.api import research as api_research

    monkeypatch.setattr(
        api_research,
        "build_research_event_comparison",
        lambda **kwargs: {"comparison_version": "test", "filters": kwargs, "horizons": [5, 10, 20], "event_count": 0, "group_count": 0, "groups": []},
    )
    response = TestClient(app).get("/api/v2/research/event-comparison?domain_id=demo&theme_id=theme-a")

    assert response.status_code == 200
    assert response.json()["data"]["group_count"] == 0


def test_research_recognition_comparison_api_returns_modes(monkeypatch):
    from app.api import research as api_research

    monkeypatch.setattr(
        api_research,
        "build_research_recognition_comparison",
        lambda **kwargs: {"comparison_version": "test-recognition", "filters": kwargs, "event_count": 0, "modes": [], "conclusions": {}},
    )
    response = TestClient(app).get("/api/v2/research/recognition-comparison?domain_id=demo")

    assert response.status_code == 200
    assert response.json()["data"]["comparison_version"] == "test-recognition"


def test_research_stability_summary_api_passes_filters(monkeypatch):
    from app.api import research as api_research

    monkeypatch.setattr(
        api_research,
        "build_research_stability_summary",
        lambda **kwargs: {"stability_version": "test-stability", "filters": kwargs, "status": "insufficient", "groups": []},
    )
    response = TestClient(app).get(
        "/api/v2/research/stability-summary?domain_id=demo&chain_node_id=chain-a&decision_chain_status=partial&start_date=2026-08-01&end_date=2026-08-05&as_of_date=2026-08-12"
    )

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["stability_version"] == "test-stability"
    assert payload["filters"]["chain_node_id"] == "chain-a"
    assert payload["filters"]["decision_chain_status"] == "partial"
    assert payload["filters"]["start_date"] == "2026-08-01"
    assert payload["filters"]["as_of_date"] == "2026-08-12"


def test_research_similar_cases_ranks_structural_matches(monkeypatch, tmp_path):
    monkeypatch.setattr(db.connection, "get_v2_db_path", lambda: tmp_path / "similar_cases.db")
    init_db()
    _seed_comparison_db()
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE research_event_v2 SET chain_node_id='chain-a' WHERE research_event_id IN ('event-a1', 'event-a2')"
        )
        conn.executemany(
            """
            INSERT INTO research_basket_v2
            (research_event_id, stock_code, stock_name, weight, entry_trade_date, selection_reason_json, created_at)
            VALUES (?, ?, ?, 1.0, '2026-08-01', '{}', '2026-08-01')
            """,
            [
                ('event-a1', '000001', '测试一号'),
                ('event-a2', '000001', '测试一号'),
            ],
        )
        conn.commit()
    finally:
        conn.close()

    result = build_research_similar_cases('event-a1')['data']

    assert result['version'] == 'research_similar_cases_rule_v1'
    assert result['target']['research_event_id'] == 'event-a1'
    assert result['cases'][0]['research_event_id'] == 'event-a2'
    assert result['cases'][0]['similarity_score'] == 100.0
    assert {item['code'] for item in result['cases'][0]['match_reasons']} == {
        'same_domain', 'same_theme', 'same_chain_node', 'same_event_type', 'basket_overlap',
    }
    assert result['cases'][0]['horizon_summary']['5']['excess_return_pct'] is None


def test_research_similar_cases_api_returns_policy(monkeypatch):
    from app.api import research as api_research

    monkeypatch.setattr(
        api_research,
        'build_research_similar_cases',
        lambda *args, **kwargs: {
            'ok': True,
            'data': {
                'version': 'test-similar',
                'target': {'research_event_id': args[0]},
                'cases': [],
                'comparison_policy': {},
            },
            'error': None,
        },
    )
    response = TestClient(app).get('/api/v2/research/events/event-a1/similar-cases?limit=3')

    assert response.status_code == 200
    assert response.json()['data']['version'] == 'test-similar'
    assert response.json()['data']['target']['research_event_id'] == 'event-a1'


def test_research_similar_cases_as_of_date_excludes_future_events_and_settlements(monkeypatch, tmp_path):
    monkeypatch.setattr(db.connection, "get_v2_db_path", lambda: tmp_path / "similar_cases_as_of.db")
    init_db()
    _seed_comparison_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO research_event_v2
            (research_event_id, event_time, event_type, domain_id, theme_id,
             status, metadata_json, created_at)
            VALUES ('event-future', '2026-08-04T00:00:00+08:00', 'theme_push',
                    'demo', 'theme-a', 'active', '{"theme_name":"题材 A"}',
                    '2026-08-04T00:00:00+08:00')
            """
        )
        conn.execute(
            """
            INSERT INTO research_basket_return_v2
            (research_event_id, horizon_days, calc_date, basket_return_pct,
             benchmark_return_pct, excess_return_pct, max_drawdown_pct, status,
             detail_json, created_at)
            VALUES ('event-future', 5, '2026-08-05', 10.0, 1.0, 9.0, -1.0,
                    'settled', '{}', '2026-08-05')
            """
        )
        conn.commit()
    finally:
        conn.close()

    result = build_research_similar_cases('event-a1', as_of_date='2026-08-03')['data']

    case_ids = {item['research_event_id'] for item in result['cases']}
    assert 'event-future' not in case_ids
    event_a2 = next(item for item in result['cases'] if item['research_event_id'] == 'event-a2')
    assert event_a2['horizon_summary']['5']['status'] == 'missing'
    assert result['comparison_policy']['as_of_date'] == '2026-08-03'


def test_research_observation_points_only_use_settled_similar_cases(monkeypatch, tmp_path):
    monkeypatch.setattr(db.connection, "get_v2_db_path", lambda: tmp_path / "observation_points.db")
    init_db()
    _seed_comparison_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            UPDATE research_basket_return_v2
            SET basket_return_pct=8.0, benchmark_return_pct=1.0,
                excess_return_pct=7.0, max_drawdown_pct=-2.0, status='settled'
            WHERE research_event_id='event-a2' AND horizon_days=5
            """
        )
        conn.execute(
            """
            UPDATE research_basket_return_v2
            SET basket_return_pct=0.0, benchmark_return_pct=1.0,
                excess_return_pct=-1.0, max_drawdown_pct=-4.0, status='settled'
            WHERE research_event_id='event-b1' AND horizon_days=5
            """
        )
        conn.commit()
    finally:
        conn.close()

    result = build_research_observation_points('event-a1')['data']

    t5 = next(point for point in result['points'] if point['horizon_days'] == 5)
    t10 = next(point for point in result['points'] if point['horizon_days'] == 10)
    assert result['version'] == 'research_observation_points_rule_v1'
    assert result['status'] == 'partial'
    assert t5['status'] == 'positive'
    assert t5['observed']['settled_case_count'] == 2
    assert t5['observed']['average_excess_return_pct'] == 3.0
    assert t5['observed']['win_rate_pct'] == 50.0
    assert t10['status'] == 'insufficient'
    assert t10['observed']['settled_case_count'] == 0


def test_research_observation_points_api_returns_rule(monkeypatch):
    from app.api import research as api_research

    monkeypatch.setattr(
        api_research,
        'build_research_observation_points',
        lambda *args, **kwargs: {
            'ok': True,
            'data': {'version': 'test-observation', 'points': [], 'status': 'insufficient'},
            'error': None,
        },
    )
    response = TestClient(app).get('/api/v2/research/events/event-a1/observation-points?limit=3')

    assert response.status_code == 200
    assert response.json()['data']['version'] == 'test-observation'


def test_research_domain_comparison_api_returns_rollup(monkeypatch):
    from app.api import research as api_research

    monkeypatch.setattr(
        api_research,
        "build_research_domain_comparison",
        lambda **kwargs: {
            "comparison_version": "test-domain",
            "filters": kwargs,
            "horizon_days": 5,
            "domain_count": 0,
            "comparable_domain_count": 0,
            "overall": {},
            "conclusion": {"code": "insufficient_data"},
            "rows": [],
        },
    )
    response = TestClient(app).get("/api/v2/research/domain-comparison?horizon_days=5")

    assert response.status_code == 200
    assert response.json()["data"]["comparison_version"] == "test-domain"
