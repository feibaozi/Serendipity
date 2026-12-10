import json
import pytest

from fastapi.testclient import TestClient

from app.db.connection import get_conn, init_db
from app.main import app
from app.research.daily_brief import build_daily_research_brief


@pytest.fixture(autouse=True)
def current_domain_configuration(monkeypatch):
    from app.object_graph import service
    monkeypatch.setattr(service, "domain_context", lambda _: ([{"node_id": "theme-a"}, {"node_id": "node-a"}], "current-config"))


def _align_current_snapshots(conn):
    from app.scoring.market_environment import MARKET_ENVIRONMENT_SCORE_VERSION
    from app.scoring.context import StockEvaluationContext

    conn.execute("UPDATE market_environment_snapshot_v2 SET score_version=?", (MARKET_ENVIRONMENT_SCORE_VERSION,))
    conn.execute("UPDATE theme_stage_snapshot_v2 SET stage_version='theme_stage_rule_v2'")
    conn.execute("UPDATE chain_opportunity_snapshot_v2 SET score_version='chain_opportunity_rule_v2'")
    conn.execute("UPDATE trade_signal_snapshot_v2 SET score_version='trade_signal_rule_v2'")
    for table in ("theme_score_snapshot_v2", "theme_stage_snapshot_v2", "chain_opportunity_snapshot_v2"):
        conn.execute(f"UPDATE {table} SET source_quality_json=?", ('{"config_hash":"current-config"}',))
    for table in ("theme_score_snapshot_v2", "theme_stage_snapshot_v2", "chain_opportunity_snapshot_v2", "trade_signal_snapshot_v2"):
        conn.execute(f"UPDATE {table} SET universe_snapshot_id='u-prev' WHERE snapshot_date='2026-08-17'")
    for row in conn.execute("SELECT * FROM trade_signal_snapshot_v2").fetchall():
        score = json.loads(row["score_json"] or "{}")
        score["evaluation_context"] = StockEvaluationContext(
            row["stock_code"], "research_fit", "stock_alpha_rule_v1", row["as_of"], row["snapshot_date"],
            row["universe_snapshot_id"], row["domain_id"], row["chain_node_id"], "current-config").to_dict()
        conn.execute("UPDATE trade_signal_snapshot_v2 SET score_json=? WHERE snapshot_id=?",
                     (json.dumps(score), row["snapshot_id"]))


def _seed_daily_brief(conn) -> None:
    for day, scope in (("2026-08-17", "u-prev"), ("2026-08-18", "u-1")):
        conn.execute("INSERT INTO market_universe_snapshot_v2 "
                     "(snapshot_id,rule_id,rule_version,market,as_of_date,built_at,status,quality_status,state_quality_status) "
                     "VALUES (?,'BACKTEST_A','v1','A_SHARE',?,?,'completed','verified','verified')",
                     (scope, day, day + "T16:00:00+08:00"))
    for trade_date in ("2026-08-17", "2026-08-18"):
        conn.execute(
            """
            INSERT INTO trade_calendar_v2
            (trade_date, market, is_open, source_id, fetched_at, data_version,
             quality_status, raw_json)
            VALUES (?, 'CN_A_SHARE', 1, 'test/calendar', '2026-08-18T15:10:00+08:00',
                    'test', 'passed', '{}')
            """,
            (trade_date,),
        )
    conn.execute(
        """
        INSERT INTO market_environment_snapshot_v2
        (snapshot_id, trade_date, as_of, score_version, total_score, regime_label,
         quality_status, confidence, created_at, updated_at)
        VALUES ('env-1', '2026-08-18', '2026-08-18T15:10:00+08:00', 'market_v1',
                68.5, '风险偏好回升', 'passed', 92, '2026-08-18T15:10:00+08:00',
                '2026-08-18T15:10:00+08:00')
        """
    )
    conn.execute(
        """
        INSERT INTO market_breadth_daily_v2
        (trade_date, amount, amount_unit, up_count, down_count, limit_up_count,
         limit_down_count, broken_board_count, total_stock_count, source_id,
         fetched_at, quality_status)
        VALUES ('2026-08-18', 12500, '亿元', 3300, 1800, 76, 8, 21, 5400,
                'test/breadth', '2026-08-18T15:10:00+08:00', 'passed')
        """
    )
    conn.execute(
        """
        INSERT INTO theme_score_snapshot_v2
        (snapshot_id, domain_id, theme_id, theme_name, score_version,
         universe_snapshot_id, scope_status, snapshot_date, as_of, total_score,
         rating, created_at, updated_at)
        VALUES ('theme-prev-1', 'demo', 'theme-a', '示例题材', 'theme_mainline_dynamic_v3', 'u-1',
                'resolved', '2026-08-17', '2026-08-17T15:10:00+08:00', 66.0,
                'neutral', '2026-08-17T15:10:00+08:00', '2026-08-17T15:10:00+08:00')
        """
    )
    conn.execute(
        """
        INSERT INTO theme_score_snapshot_v2
        (snapshot_id, domain_id, theme_id, theme_name, score_version,
         universe_snapshot_id, scope_status, snapshot_date, as_of, total_score,
         rating, created_at, updated_at)
        VALUES ('theme-1', 'demo', 'theme-a', '示例题材', 'theme_mainline_dynamic_v3', 'u-1',
                'resolved', '2026-08-18', '2026-08-18T15:10:00+08:00', 72.0,
                'strong', '2026-08-18T15:10:00+08:00', '2026-08-18T15:10:00+08:00')
        """
    )
    conn.execute(
        """
        INSERT INTO theme_stage_snapshot_v2
        (stage_snapshot_id, domain_id, theme_id, theme_name, stage_version,
         score_version, universe_snapshot_id, scope_status, snapshot_date, as_of,
         stage_label, stage_score, confidence, created_at, updated_at)
        VALUES ('stage-prev-1', 'demo', 'theme-a', '示例题材', 'stage_v1', 'theme_mainline_dynamic_v3',
                'u-1', 'resolved', '2026-08-17', '2026-08-17T15:10:00+08:00',
                '观察', 62.0, 90, '2026-08-17T15:10:00+08:00',
                '2026-08-17T15:10:00+08:00')
        """
    )
    conn.execute(
        """
        INSERT INTO theme_stage_snapshot_v2
        (stage_snapshot_id, domain_id, theme_id, theme_name, stage_version,
         score_version, universe_snapshot_id, scope_status, snapshot_date, as_of,
         stage_label, stage_score, confidence, created_at, updated_at)
        VALUES ('stage-1', 'demo', 'theme-a', '示例题材', 'stage_v1', 'theme_mainline_dynamic_v3',
                'u-1', 'resolved', '2026-08-18', '2026-08-18T15:10:00+08:00',
                '发酵', 71.0, 90, '2026-08-18T15:10:00+08:00',
                '2026-08-18T15:10:00+08:00')
        """
    )
    conn.execute(
        """
        INSERT INTO chain_opportunity_snapshot_v2
        (snapshot_id, domain_id, node_id, node_name, layer, layer_name,
         score_version, universe_snapshot_id, scope_status, snapshot_date, as_of,
         total_score, rating, quality_status, created_at, updated_at)
        VALUES ('chain-prev-1', 'demo', 'node-a', '上游设备', 1, '一级子链',
                'chain_v1', 'u-1', 'resolved', '2026-08-17',
                '2026-08-17T15:10:00+08:00', 63.0, 'neutral', 'passed',
                '2026-08-17T15:10:00+08:00', '2026-08-17T15:10:00+08:00')
        """
    )
    conn.execute(
        """
        INSERT INTO chain_opportunity_snapshot_v2
        (snapshot_id, domain_id, node_id, node_name, layer, layer_name,
         score_version, universe_snapshot_id, scope_status, snapshot_date, as_of,
         total_score, rating, quality_status, created_at, updated_at)
        VALUES ('chain-1', 'demo', 'node-a', '上游设备', 1, '一级子链', 'chain_v1',
                'u-1', 'resolved', '2026-08-18', '2026-08-18T15:10:00+08:00',
                74.0, 'strong', 'passed', '2026-08-18T15:10:00+08:00',
                '2026-08-18T15:10:00+08:00')
        """
    )
    conn.execute(
        "UPDATE chain_opportunity_snapshot_v2 SET score_json=? WHERE snapshot_id='chain-1'",
        (json.dumps({
            "a_share_tickers": ["000001.SZ", "600000.SH"],
            "a_share_names": ["平安银行", "浦发银行"],
            "base_total_score": 70.0,
            "text_adjustment": {
                "status": "applied",
                "effective_adjustment": 4.0,
                "relation_count": 1,
                "snapshot_count": 1,
                "evidence_ids": ["ev-brief-catalyst"],
            },
        }, ensure_ascii=False),),
    )
    conn.execute(
        "UPDATE theme_score_snapshot_v2 SET score_json=? WHERE snapshot_id='theme-1'",
        (json.dumps({
            "base_total_score": 70.0,
            "text_adjustment": {
                "status": "applied",
                "effective_adjustment": 2.0,
                "relation_count": 1,
                "snapshot_count": 1,
                "evidence_ids": ["ev-brief-catalyst"],
            },
        }, ensure_ascii=False),),
    )
    signal_score = json.dumps(
        {
            "action_reason": "题材与个股信号共振",
            "quality": {"quality_status": "passed"},
            "linkage": {
                "theme_score_version": "theme_mainline_dynamic_v3",
                "theme_stage_version": "theme_stage_rule_v2",
                "status": "aligned",
            },
        },
        ensure_ascii=False,
    )
    for snapshot_id, stock_code, stock_name, score, action in (
        ("signal-1", "000001.SZ", "平安银行", 78.0, "candidate"),
        ("signal-2", "600000.SH", "浦发银行", 82.0, "track"),
    ):
        conn.execute(
            """
            INSERT INTO trade_signal_snapshot_v2
            (snapshot_id, stock_code, stock_name, domain_id, theme_id, chain_node_id,
             score_version, universe_snapshot_id, scope_status, snapshot_date, as_of,
             total_score, action_label, score_json, created_at, updated_at)
            VALUES (?, ?, ?, 'demo', 'theme-a', 'node-a', 'signal_v1', 'u-1',
                    'resolved', '2026-08-18', '2026-08-18T15:10:00+08:00', ?, ?, ?,
                    '2026-08-18T15:10:00+08:00', '2026-08-18T15:10:00+08:00')
            """,
            (snapshot_id, stock_code, stock_name, score, action, signal_score),
        )
    for snapshot_id, stock_code, stock_name, score, action in (
        ("signal-prev-1", "000001.SZ", "平安银行", 70.0, "track"),
        ("signal-prev-2", "000002.SZ", "万科A", 65.0, "research"),
    ):
        conn.execute(
            """
            INSERT INTO trade_signal_snapshot_v2
            (snapshot_id, stock_code, stock_name, domain_id, theme_id, chain_node_id,
             score_version, universe_snapshot_id, scope_status, snapshot_date, as_of,
             total_score, action_label, score_json, created_at, updated_at)
            VALUES (?, ?, ?, 'demo', 'theme-a', 'node-a', 'signal_v1', 'u-1',
                    'resolved', '2026-08-17', '2026-08-17T15:10:00+08:00', ?, ?, ?,
                    '2026-08-17T15:10:00+08:00', '2026-08-17T15:10:00+08:00')
            """,
            (snapshot_id, stock_code, stock_name, score, action, signal_score),
        )
    conn.execute(
        """
        INSERT INTO raw_evidence_v2
        (evidence_id, evidence_type, source_provider, fetched_at, created_at)
        VALUES ('ev-brief-catalyst', 'news', 'test/news',
                '2026-08-18T09:00:00+00:00', '2026-08-18T09:00:00+00:00')
        """
    )
    conn.execute(
        """
        INSERT INTO evidence_relation_v2
        (relation_id, evidence_id, target_type, target_id, relation_type, match_method,
         matched_terms_json, confidence, review_status, created_at)
        VALUES ('rel-brief-catalyst', 'ev-brief-catalyst', 'domain', 'demo', 'catalyst',
                'human', '[]', 1, 'confirmed', '2026-08-18T09:00:00+00:00')
        """
    )
    conn.execute(
        """
        INSERT INTO evidence_relation_review_event_v2
        (review_event_id, relation_id, review_status, effective_at, reviewer_kind, review_reason, created_at)
        VALUES ('rrev-brief-catalyst', 'rel-brief-catalyst', 'confirmed',
                '2026-08-18T09:00:00+00:00', 'human', 'fixture', '2026-08-18T09:00:00+00:00')
        """
    )
    conn.execute(
        """
        INSERT INTO evidence_relation_relevance_v2
        (relation_id, relevance_class, rule_version, reason_code, evaluated_at)
        VALUES ('rel-brief-catalyst', 'direct', 'relation_relevance_v1', 'fixture',
                '2026-08-18T09:00:00+00:00')
        """
    )
    conn.execute(
        """
        INSERT INTO catalyst_event_v2
        (event_id, news_id, event_date, event_time, as_of, published_at,
         event_type, direction, impact_scope, impact_score, freshness_score,
         confidence, domain_id, theme_id, chain_node_id, title, summary,
         source, source_id, features_json, quality_status, created_at, updated_at)
        VALUES ('cat-1', 'news-1', '2026-08-18', '2026-08-18T09:30:00+08:00',
                '2026-08-18T15:10:00+08:00', '2026-08-18T09:30:00+08:00',
                'policy', 'positive', 'theme', 83.0, 91.0, 88.0, 'demo',
                'theme-a', 'node-a', '示例催化', '政策催化摘要',
                 'test', 'test/news', ?, 'passed', '2026-08-18T15:10:00+08:00',
                '2026-08-18T15:10:00+08:00')
        """,
        (json.dumps({
            "formal_origin": "confirmed_evidence_relation_v1",
            "evidence_relation_id": "rel-brief-catalyst",
            "base_impact_score": 83.0,
        }),),
    )
    for review_id, snapshot_id, stock_code, stock_name, snapshot_date, horizon, forward_return, excess_return in (
        ("review-hist-1-5", "hist-signal-1", "000001.SZ", "平安银行", "2026-08-15", 5, 6.0, 4.0),
        ("review-hist-1-10", "hist-signal-1", "000001.SZ", "平安银行", "2026-08-15", 10, 8.0, 5.0),
        ("review-future-1-5", "future-signal-1", "000001.SZ", "平安银行", "2026-08-19", 5, 99.0, 98.0),
    ):
        conn.execute(
            """
            INSERT INTO trade_signal_review_v2
            (review_id, snapshot_id, stock_code, stock_name, domain_id, theme_id,
             chain_node_id, score_version, review_version, snapshot_date,
             action_label, horizon_days, forward_return_pct, max_drawdown_pct,
             status, quality_status, detail_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'demo', 'theme-a', 'node-a', 'signal_v1',
                    'review_v1', ?, 'candidate', ?, ?, -2.0, 'settled',
                    'passed', ?, '2026-08-18T15:10:00+08:00',
                    '2026-08-18T15:10:00+08:00')
            """,
            (
                review_id,
                snapshot_id,
                stock_code,
                stock_name,
                snapshot_date,
                horizon,
                forward_return,
                json.dumps(
                    {
                        "benchmark_status": "passed",
                        "excess_return_pct": excess_return,
                        "outcome": "outperformed",
                    },
                    ensure_ascii=False,
                ),
            ),
        )
    conn.execute(
        """
        INSERT INTO research_event_v2
        (research_event_id, event_time, event_type, domain_id, theme_id,
         chain_node_id, universe_snapshot_id, scope_status, status, metadata_json, created_at)
        VALUES ('research-1', '2026-08-18T10:00:00+08:00', 'theme_push', 'demo',
                'theme-a', 'node-a', 'u-1', 'resolved', 'active', '{}',
                '2026-08-18T10:00:00+08:00')
        """
    )
    _align_current_snapshots(conn)
    conn.commit()


def test_daily_research_brief_aggregates_existing_decision_facts(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "daily_brief.db")
    init_db()
    conn = get_conn()
    try:
        _seed_daily_brief(conn)
        conn.execute(
            """
            INSERT INTO trade_signal_snapshot_v2
            (snapshot_id, stock_code, stock_name, domain_id, theme_id, chain_node_id,
             score_version, universe_snapshot_id, scope_status, snapshot_date, as_of,
             total_score, action_label, score_json, source_quality_json, created_at, updated_at)
            VALUES ('signal-latest', '000001.SZ', '平安银行', 'demo', 'theme-a', 'node-a',
                    'signal_v1', 'u-1', 'resolved', '2026-08-18',
                    '2026-08-18T16:00:00+08:00', 51.0, 'candidate', ?, ?,
                    '2026-08-18T16:00:00+08:00', '2026-08-18T16:00:00+08:00')
            """,
            (
                json.dumps(
                    {
                        "action_reason": "最新动作信号",
                        "text_adjustments": {
                            "alpha": {
                                "status": "applied",
                                "effective_adjustment": 1.5,
                                "relation_count": 1,
                                "snapshot_count": 3,
                                "evidence_ids": ["ev-brief-catalyst"],
                            },
                        },
                        "linkage": {
                            "theme_score_version": "theme_mainline_dynamic_v3",
                            "theme_stage_version": "theme_stage_rule_v2",
                            "status": "aligned",
                        },
                    },
                    ensure_ascii=False,
                ),
                json.dumps({"quality_status": "passed"}, ensure_ascii=False),
            ),
        )
        conn.execute(
            """
            INSERT INTO trade_signal_snapshot_v2
            (snapshot_id, stock_code, stock_name, domain_id, theme_id, chain_node_id,
             score_version, universe_snapshot_id, scope_status, snapshot_date, as_of,
             total_score, action_label, score_json, source_quality_json, created_at, updated_at)
            VALUES ('signal-unlisted-theme', '600000.SH', '浦发银行', 'demo', 'theme-b', 'node-a',
                    'signal_v1', 'u-2', 'resolved', '2026-08-18',
                    '2026-08-18T16:01:00+08:00', 99.0, 'candidate', ?, ?,
                    '2026-08-18T16:01:00+08:00', '2026-08-18T16:01:00+08:00')
            """,
            (
                json.dumps(
                    {
                        "action_reason": "不应进入当前题材集合",
                        "linkage": {
                            "theme_score_version": "theme_mainline_dynamic_v3",
                            "theme_stage_version": "theme_stage_rule_v2",
                            "status": "aligned",
                        },
                    },
                    ensure_ascii=False,
                ),
                json.dumps({"quality_status": "passed"}, ensure_ascii=False),
            ),
        )
        conn.execute(
            """
            INSERT INTO research_event_v2
            (research_event_id, event_time, event_type, domain_id, theme_id,
             chain_node_id, universe_snapshot_id, scope_status, status, metadata_json, created_at)
            VALUES ('research-history-1', '2026-08-10T10:00:00+08:00', 'theme_push', 'demo',
                    'theme-a', 'node-a', 'u-1', 'resolved', 'active',
                    '{"theme_name":"示例题材"}', '2026-08-10T10:00:00+08:00')
            """
        )
        for horizon, basket_return, benchmark_return, excess_return in (
            (5, 8.0, 3.0, 5.0),
            (10, 10.0, 4.0, 6.0),
            (20, 14.0, 5.0, 9.0),
        ):
            conn.execute(
                """
                INSERT INTO research_basket_return_v2
                (research_event_id, universe_snapshot_id, horizon_days, calc_date,
                 basket_return_pct, benchmark_return_pct, excess_return_pct,
                 max_drawdown_pct, status, detail_json, created_at)
                VALUES ('research-history-1', 'u-1', ?, '2026-08-17', ?, ?, ?, -2.0,
                        'settled', ?, '2026-08-17T16:00:00+08:00')
                """,
                (
                    horizon,
                    basket_return,
                    benchmark_return,
                    excess_return,
                    json.dumps({"benchmark": {"exit_trade_date": "2026-08-17"}}),
                ),
            )
        conn.commit()
    finally:
        conn.close()

    monkeypatch.setattr(
        "app.research.daily_brief.get_theme_detail",
        lambda **kwargs: {
            "ok": True,
            "data": {
                "theme": {
                    "fact_score_summary": {
                        "score_version": "stock_fact_rule_v2",
                        "trade_date": "2026-08-18",
                        "status": "passed",
                        "mapped_count": 2,
                        "sample_count": 2,
                        "sample_limit": 5,
                        "scored_count": 2,
                        "complete_coverage_count": 2,
                        "average_score": 64.2,
                        "median_score": 64.2,
                        "min_score": 60.1,
                        "max_score": 68.3,
                        "scores": [
                            {"stock_code": "000001.SZ", "stock_name": "示例股份", "total_score": 68.3},
                            {"stock_code": "600000.SH", "stock_name": "示例银行", "total_score": 60.1},
                        ],
                        "reason": "test",
                    }
                }
            },
        },
    )
    monkeypatch.setattr(
        "app.research.daily_brief.build_fact_score_summary",
        lambda stocks, **kwargs: {
            "score_version": "stock_fact_rule_v2",
            "trade_date": kwargs["fact_date"],
            "status": "passed",
            "mapped_count": kwargs["mapped_count"],
            "sample_count": len(stocks),
            "sample_limit": 5,
            "scored_count": len(stocks),
            "complete_coverage_count": len(stocks),
            "average_score": 65.0,
            "median_score": 65.0,
            "min_score": 60.0,
            "max_score": 70.0,
            "scores": [],
            "reason": kwargs["reason"],
        },
    )

    conn = get_conn()
    _align_current_snapshots(conn)
    conn.commit()
    conn.close()
    result = build_daily_research_brief(domain_id="demo", limit=1)

    assert result["ok"] is True
    data = result["data"]
    assert data["trade_date"] == "2026-08-18"
    assert data["status"] == "passed"
    assert data["market"]["environment"]["regime_label"] == "风险偏好回升"
    assert data["domain"]["top_themes"][0]["stage_label"] == "发酵"
    assert data["domain"]["top_themes"][0]["base_total_score"] == 70.0
    assert data["domain"]["text_impact"]["status"] == "partial"
    assert data["domain"]["text_impact"]["object_count"] == 0
    assert "effective_adjustment" not in data["domain"]["text_impact"]
    assert data["domain"]["text_impact"]["policy"]["formal_score_adjustment"] is False
    feedback = data["domain"]["top_themes"][0]["research_feedback"]
    assert feedback["status"] == "observed"
    assert feedback["event_count"] == 1
    assert feedback["before_trade_date"] == "2026-08-18"
    assert feedback["horizons"]["5"]["average_excess_return_pct"] == 5.0
    assert feedback["horizons"]["20"]["settled_event_count"] == 1
    assert data["domain"]["top_opportunities"][0]["node_name"] == "上游设备"
    assert data["domain"]["action_counts"] == {"candidate": 1, "track": 1}
    assert data["domain"]["signal_count"] == 2
    assert len(data["priority_signals"]) == 1
    assert data["priority_signals"][0]["stock_code"] == "000001.SZ"
    assert data["priority_signals"][0]["snapshot_id"] == "signal-latest"
    assert data["priority_signals"][0]["quality_status"] == "passed"
    assert data["research_events"][0]["research_event_id"] == "research-1"
    assert data["research_events"][0]["review_summary"]["version"] == "research_review_summary_v1"
    assert data["research_events"][0]["review_summary"]["status"] == "created"
    assert data["research_events"][0]["review_summary"]["horizons"][0]["status"] == "missing"
    assert data["research_events"][0]["review_summary"]["conclusion_readiness"]["status"] == "partial"
    assert data["research_events"][0]["review_summary"]["conclusion_readiness"]["missing_horizons"] == [5, 10, 20]
    assert data["research_events"][0]["observation_status"] == "insufficient"
    assert len(data["research_events"][0]["observation_points"]) == 3
    assert data["follow_up_observations"]["as_of_date"] == "2026-08-18"
    assert data["follow_up_observations"]["status"] == "insufficient"
    assert data["comparison"]["status"] == "comparable"
    assert data["comparison"]["previous_trade_date"] == "2026-08-17"
    assert data["comparison"]["theme_changes"]["score_up"][0]["theme_id"] == "theme-a"
    assert data["comparison"]["theme_changes"]["stage_changed"][0]["previous_stage_label"] == "观察"
    assert data["comparison"]["opportunity_changes"]["score_up"][0]["node_id"] == "node-a"
    assert data["comparison"]["signal_changes"]["upgraded"][0]["stock_code"] == "000001.SZ"
    assert data["comparison"]["signal_changes"]["new"][0]["stock_code"] == "600000.SH"
    assert data["comparison"]["signal_changes"]["exited"][0]["stock_code"] == "000002.SZ"
    assert data["comparison"]["catalysts"][0]["event_id"] == "cat-1"
    assert data["review_hint"]["status"] == "observed"
    assert data["review_hint"]["scope"]["before_trade_date"] == "2026-08-18"
    assert data["review_hint"]["scope"]["theme_ids"] == ["theme-a"]
    assert data["review_hint"]["scope"]["action_labels"] == ["candidate", "track"]
    assert data["review_hint"]["source_date_range"]["max_snapshot_date"] == "2026-08-15"
    assert data["review_hint"]["horizon_metrics"][0]["average_forward_return_pct"] == 6.0
    assert data["review_hint"]["horizon_metrics"][0]["average_excess_return_pct"] == 4.0
    assert data["explanation"]["explanation_version"] == "daily_research_brief_explanation_rule_v1"
    assert data["explanation"]["verdict"]["code"] == "watch"
    assert data["explanation"]["summary"]
    driver_ids = {item["driver_id"] for item in data["explanation"]["drivers"]}
    assert "market_environment" in driver_ids
    assert "top_theme" in driver_ids
    assert "priority_signal" in driver_ids
    assert "review_history" in driver_ids
    top_theme_driver = next(item for item in data["explanation"]["drivers"] if item["driver_id"] == "top_theme")
    assert top_theme_driver["evidence_refs"][0]["source_id"] == "theme-1"
    assert top_theme_driver["evidence_refs"][0]["fields"]["total_score"] == 72.0
    assert top_theme_driver["evidence_refs"][1]["source_id"] == "stage-1"
    assert top_theme_driver["fact_score_summary"]["median_score"] == 64.2
    assert top_theme_driver["evidence_refs"][2]["source_table"] == "stock_fact_rule_v2"
    assert top_theme_driver["evidence_refs"][2]["fields"]["complete_coverage_count"] == 2
    chain_driver = next(item for item in data["explanation"]["drivers"] if item["driver_id"] == "top_chain_opportunity")
    assert chain_driver["fact_score_summary"]["trade_date"] == "2026-08-18"
    assert chain_driver["fact_score_summary"]["mapped_count"] == 2
    assert chain_driver["evidence_refs"][1]["source_id"] == "demo:node-a:2026-08-18"
    environment_driver = next(item for item in data["explanation"]["drivers"] if item["driver_id"] == "market_environment")
    assert environment_driver["evidence_refs"][0]["source_id"] == "env-1"
    assert data["explanation"]["actions"][0]["target_type"] == "theme"
    assert {item["action_id"] for item in data["explanation"]["actions"]} >= {
        "open_top_theme",
        "open_priority_signal",
        "open_signal_review",
    }
    assert data["writes_performed"] is False


def test_daily_research_brief_marks_missing_domain_inputs(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "daily_brief_missing.db")
    init_db()

    result = build_daily_research_brief(
        trade_date="20260818",
        domain_id="missing-domain",
    )

    assert result["data"]["trade_date"] == "2026-08-18"
    assert result["data"]["status"] == "blocked"
    codes = {item["code"] for item in result["data"]["risk_flags"]}
    assert "market_environment_missing" in codes
    assert "theme_score_missing" in codes
    assert "trade_signal_missing" in codes
    assert result["data"]["explanation"]["verdict"]["code"] == "blocked"
    assert result["data"]["explanation"]["actions"][0]["action_id"] == "fix_blocking_inputs"
    assert result["data"]["explanation"]["risk_notes"]


def test_daily_brief_reads_explicit_published_board_observations(monkeypatch, tmp_path):
    from app.db import connection
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'board-brief.db')
    expected = [{'system': 'eastmoney', 'board_code': 'BK0145.DC',
                 'publication_id': 1, 'pct_change': 3.21,
                 'directory_pct_change': -1.46, 'member_ranking_ready': False}]
    dates = []

    def reader(*, trade_date):
        dates.append(trade_date)
        return expected

    result = build_daily_research_brief(trade_date='2026-11-04', published_board_reader=reader)
    assert dates == ['2026-11-04']
    assert result['data']['market']['sector_observations'] == expected
    assert result['data']['market']['sector_observations_status'] == 'observed'
    assert result['data']['market']['sector_observations_unavailable_reason'] is None
    assert result['data']['writes_performed'] is False


def test_daily_brief_degrades_when_published_board_date_outside_range(monkeypatch, tmp_path):
    from app.db import connection
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'board-brief-out-of-range.db')

    def out_of_range_reader(*, trade_date):
        raise ValueError('Observation outside published board dates')

    result = build_daily_research_brief(trade_date='2026-11-05', published_board_reader=out_of_range_reader)
    assert result['ok'] is True
    assert result['error'] is None
    assert result['data']['trade_date'] == '2026-11-05'
    assert result['data']['market']['sector_observations'] is None
    assert result['data']['market']['sector_observations_status'] == 'unavailable'
    assert result['data']['market']['sector_observations_unavailable_reason'] == 'Observation outside published board dates'
    assert result['data']['writes_performed'] is False


def test_daily_research_brief_exposes_mapped_overseas_context_without_scoring(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "daily_brief_overseas.db")
    init_db()
    conn = get_conn()
    try:
        _seed_daily_brief(conn)
        conn.execute(
            """
            INSERT INTO overseas_fact_context_link_v2
            (link_id,trade_date,series_id,series_name,source_id,target_type,target_id,
             relation_type,mapping_rule_id,confidence,metric_version,quality_status,
             evidence_json,linked_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                "ofcl-demo-dgs10",
                "2026-08-17",
                "DGS10",
                "美国10年期国债收益率",
                "fred/DGS10",
                "domain",
                "demo",
                "supports",
                "demo_dgs10",
                0.8,
                "overseas_fact_metrics_v1",
                "passed",
                json.dumps(
                    {
                        "rationale": "测试领域将利率作为运营估值上下文。",
                        "metric_fields": {"change_1d_pct": -1.25, "trend_label": "下行"},
                    },
                    ensure_ascii=False,
                ),
                "2026-08-17T18:00:00+08:00",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    result = build_daily_research_brief(trade_date="2026-08-18", domain_id="demo", limit=3)

    data = result["data"]
    assert data["status"] == "passed"
    assert data["overseas_context"]["status"] == "available"
    assert data["overseas_context"]["latest_observation_date"] == "2026-08-17"
    assert data["overseas_context"]["policy"]["formal_score_impact"] is False
    assert data["overseas_context"]["policy"]["action_signal_impact"] is False
    overseas_driver = next(item for item in data["explanation"]["drivers"] if item["driver_id"] == "overseas_context")
    assert overseas_driver["value_label"] == "1日 -1.25% · 下行"
    assert overseas_driver["evidence_refs"][0]["source_table"] == "overseas_fact_context_link_v2"
    assert "overseas_fact_context_link_v2" in data["source_tables"]


def test_daily_research_brief_does_not_fake_changes_without_previous_domain_snapshot(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "daily_brief_no_previous.db")
    init_db()
    conn = get_conn()
    try:
        _seed_daily_brief(conn)
        conn.execute("DELETE FROM theme_score_snapshot_v2 WHERE snapshot_date='2026-08-17'")
        conn.execute("DELETE FROM theme_stage_snapshot_v2 WHERE snapshot_date='2026-08-17'")
        conn.execute("DELETE FROM chain_opportunity_snapshot_v2 WHERE snapshot_date='2026-08-17'")
        conn.execute("DELETE FROM trade_signal_snapshot_v2 WHERE snapshot_date='2026-08-17'")
        conn.commit()
    finally:
        conn.close()

    result = build_daily_research_brief(domain_id="demo", limit=3)
    comparison = result["data"]["comparison"]

    assert comparison["status"] == "unavailable"
    assert comparison["previous_trade_date"] == "2026-08-17"
    assert comparison["unavailable_reason"] == "previous_domain_snapshot_missing"


def test_daily_brief_reads_canonical_text_results_not_old_scores(monkeypatch, tmp_path):
    from app.db import connection
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "brief_canonical.db")
    init_db()
    conn = get_conn()
    try:
        _seed_daily_brief(conn)
        conn.commit()
    finally:
        conn.close()
    result = build_daily_research_brief(trade_date="2026-08-18", domain_id="demo", limit=1)
    summary = result["data"]["domain"]["text_impact"]
    assert summary["version"] == "daily_brief_standard_impacts_v1"
    assert summary["policy"]["formal_score_adjustment"] is False
    assert summary["policy"]["cross_object_aggregation"] is False
    assert summary["shared"]["market"] == "CN_A"
    assert "text_evidence_score_snapshot_v1" not in result["data"]["source_tables"]
    assert "news_navigation_pair_v2" in result["data"]["source_tables"]
    assert result["data"]["writes_performed"] is False


def test_daily_research_brief_api(monkeypatch):
    from app.api import research as api_research

    monkeypatch.setattr(
        api_research,
        "build_daily_research_brief",
        lambda **kwargs: {
            "ok": True,
            "data": {"trade_date": kwargs["trade_date"], "domain_id": kwargs["domain_id"]},
            "error": None,
        },
    )

    response = TestClient(app).get(
        "/api/v2/research/daily-brief?trade_date=2026-08-18&domain_id=demo&limit=5"
    )

    assert response.status_code == 200
    assert response.json()["data"] == {"trade_date": "2026-08-18", "domain_id": "demo"}
