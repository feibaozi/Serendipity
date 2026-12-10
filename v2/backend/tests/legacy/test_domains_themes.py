from fastapi.testclient import TestClient

from app.main import app
import pytest
from app.themes import service as theme_service
from app.themes.service import build_theme_dynamic_context, compute_bottleneck_score, compute_industrial_logic_score, compute_theme_mainline_score, get_theme_detail, list_domain_themes


@pytest.fixture(autouse=True)
def offline_news_feed(monkeypatch):
    from app.news_policy import service
    from app.object_graph import service as graph_service
    monkeypatch.setattr(graph_service, "domain_context", lambda _: ([{"node_id": "leaf"}], "test-config"))

    monkeypatch.setattr(service, "build_news_policy_feed", lambda **_: {
        "ok": True, "data": {"articles": []}, "error": None,
    })


SAMPLE_CHAIN = {
    "chain_id": "demo",
    "chain_name": "Demo Chain",
    "layers": [
        {"layer": 0, "name": "root", "nodes": [{"id": "root", "name": "Root", "children": ["sub"]}]},
        {"layer": 1, "name": "sub", "nodes": [{"id": "sub", "name": "Sub", "parent": "root", "children": ["leaf"]}]},
        {
            "layer": 2,
            "name": "leaf",
            "nodes": [
                {
                    "id": "leaf",
                    "name": "Leaf Theme",
                    "parent": "sub",
                    "a_share_tickers": ["000001", "600519"],
                    "stocks": {"a_share": ["平安银行", "贵州茅台"]},
                    "supply_data": {
                        "supply_gap_pct": 20,
                        "expansion_cycle_months": 24,
                        "price_change_6m": 10,
                        "domestic_substitution_rate": 30,
                        "supplier_concentration": 60,
                        "sanctions_risk": True,
                    },
                }
            ],
        },
    ],
}


def test_compute_bottleneck_score_returns_explanation():
    result = compute_bottleneck_score(
        {
            "supply_gap_pct": 20,
            "expansion_cycle_months": 24,
            "price_change_6m": 10,
            "domestic_substitution_rate": 30,
            "supplier_concentration": "high",
            "sanctions_risk": True,
        }
    )

    assert result["score_version"] == "bottleneck_rule_score_v0"
    assert result["score_schema_version"] == "score_v2_protocol_v1"
    assert result["score_type"] == "theme_bottleneck"
    assert result["total_score"] > 0
    assert len(result["factors"]) == 6
    assert result["formula"]
    assert result["factors"][0]["source_field"] == "supply_gap_pct"
    assert "contribution_pct" in result["factors"][0]


def test_reference_only_industrial_logic_uses_neutral_non_applicable_inputs():
    result = compute_industrial_logic_score(
        {
            "mapping_scope": "overseas_reference",
            "key_suppliers": ["参考供应商"],
            "international_mapping": ["监管登记"],
            "a_share_tickers": [],
            "supply_data": {},
        }
    )

    assert result["quality_status"] == "passed"
    assert result["missing_items"] == []
    assert set(result["source_quality"]["reference_neutral_factors"]) == {
        "supply_gap",
        "expansion_cycle",
        "localization_gap",
        "supplier_concentration",
        "sanctions_risk",
        "mapping_breadth",
    }


def test_a_share_industrial_logic_uses_mapping_proxy_for_optional_supplier_fields():
    result = compute_industrial_logic_score(
        {
            "mapping_scope": "a_share",
            "a_share_tickers": ["000001", "600000"],
            "supply_data": {
                "supply_gap_pct": 20,
                "expansion_cycle_months": 24,
                "domestic_substitution_rate": 30,
            },
        }
    )

    assert result["quality_status"] == "passed"
    assert result["missing_items"] == []
    assert result["source_quality"]["proxy_factor_ids"] == ["supplier_visibility"]
    assert set(result["source_quality"]["neutral_factor_ids"]) == {
        "supplier_concentration",
        "sanctions_risk",
    }


def test_v2_score_overrides_are_applied_and_explained():
    node = SAMPLE_CHAIN["layers"][2]["nodes"][0]
    overrides = {
        "bottleneck_v2": {
            "supply_gap": 0.50,
            "expansion_cycle": 0.15,
            "price_signal": 0.15,
            "substitution_gap": 0.10,
            "concentration": 0.05,
            "sanctions_risk": 0.05,
        },
        "mainline_components_v3": {
            "industrial_logic": 0.60,
            "market_confirmation": 0.40,
        },
    }

    bottleneck = compute_bottleneck_score(node["supply_data"], overrides)
    mainline = compute_theme_mainline_score(node, bottleneck, scoring_overrides=overrides)

    assert bottleneck["source_quality"]["weight_source"] == "domain_config"
    assert bottleneck["source_quality"]["weight_section"] == "bottleneck_v2"
    assert bottleneck["weights"]["supply_gap"] == 0.5
    assert mainline["source_quality"]["weight_source"] == "domain_config"
    assert mainline["weights"]["industrial_logic"] == 0.6
    assert sum(mainline["weights"].values()) == 1.0


def test_compute_theme_mainline_score_uses_score_protocol():
    node = SAMPLE_CHAIN["layers"][2]["nodes"][0]
    bottleneck = compute_bottleneck_score(node["supply_data"])

    result = compute_theme_mainline_score(node, bottleneck)

    assert result["score_version"] == "theme_mainline_dynamic_v3"
    assert result["score_schema_version"] == "score_v2_protocol_v1"
    assert result["score_type"] == "theme_mainline"
    assert result["total_score"] > 0
    assert len(result["factors"]) == 2
    assert result["factors"][0]["factor_id"] == "industrial_logic"
    assert result["factors"][1]["source_field"] == "components.market_confirmation.total_score"
    assert result["components"]["market_confirmation"]["quality_status"] == "partial"


def test_list_domain_themes_from_chain(monkeypatch):
    monkeypatch.setattr(theme_service, "load_domain_chain", lambda domain_id: SAMPLE_CHAIN)

    result = list_domain_themes("demo", stock_limit=1)

    assert result["ok"] is True
    assert result["data"]["theme_count"] == 1
    theme = result["data"]["themes"][0]
    assert theme["theme_id"] == "leaf"
    assert theme["stocks"] == [{"stock_code": "000001", "stock_name": "平安银行"}]
    assert theme["mainline_score"]["score_type"] == "theme_mainline"
    assert theme["mainline_score"]["total_score"] > 0
    assert theme["bottleneck_score"]["total_score"] > 0


def test_get_theme_detail_can_include_stock_scores(monkeypatch):
    monkeypatch.setattr(theme_service, "load_domain_chain", lambda domain_id: SAMPLE_CHAIN)

    result = get_theme_detail(
        "demo",
        "leaf",
        include_stock_scores=True,
        score_reader=lambda symbol: {"ok": True, "data": {"score": {"total_score": 70, "symbol": symbol}}, "error": None},
    )

    assert result["ok"] is True
    assert result["data"]["parent_path"][0]["node_id"] == "root"
    assert result["data"]["stock_scores"][0]["score"]["total_score"] == 70


def test_get_theme_detail_fact_score_summary_is_opt_in(monkeypatch):
    monkeypatch.setattr(theme_service, "load_domain_chain", lambda domain_id: SAMPLE_CHAIN)
    monkeypatch.setattr(
        theme_service,
        "get_fact_coverage_summary",
        lambda **kwargs: {
            "trade_date": "2026-08-21",
            "status": "passed",
            "stock_count": 2,
            "total_mapped_count": 2,
            "complete_stock_count": 2,
            "coverage_pct": 100,
            "truncated": False,
            "layers": [],
            "incomplete_layers": [],
            "source_policy": "test",
        },
    )
    monkeypatch.setattr(theme_service, "build_stock_profile", lambda **kwargs: {"ok": True, "data": {}, "error": None})
    monkeypatch.setattr(theme_service, "get_fact_evidence", lambda **kwargs: {"trade_date": "2026-08-21", "facts": {}})
    monkeypatch.setattr(
        theme_service,
        "compute_stock_fact_score",
        lambda profile, facts: {
            "total_score": 70,
            "rating": "观察",
            "quality_status": "passed",
            "missing_items": [],
            "source_quality": {
                "fact_coverage": {
                    "status": "passed",
                    "trade_date": "2026-08-21",
                    "complete_stock_count": 1,
                }
            },
        },
    )

    result = get_theme_detail("demo", "leaf", stock_limit=2, include_fact_scores=True)

    summary = result["data"]["theme"]["fact_score_summary"]
    assert result["data"]["fact_scores_requested"] is True
    assert summary["status"] == "passed"
    assert summary["scored_count"] == 2
    assert summary["median_score"] == 70
    assert summary["complete_coverage_count"] == 2


def test_fact_score_summary_excludes_individual_financial_boundary(monkeypatch):
    monkeypatch.setattr(
        theme_service,
        "_fact_score_row",
        lambda stock, fact_date: {
            "stock_code": stock["stock_code"],
            "stock_name": stock.get("stock_name"),
            "ok": True,
            "status": "excluded" if stock["stock_code"] == "000001" else "scored",
            "total_score": None if stock["stock_code"] == "000001" else 72,
            "quality_status": "individual_boundary" if stock["stock_code"] == "000001" else "passed",
            "fact_coverage": {} if stock["stock_code"] == "000001" else {"status": "passed"},
            "boundary_cells": [{"report_period": "2026-06-30", "field": "netprofit_yoy"}]
            if stock["stock_code"] == "000001" else [],
        },
    )

    summary = theme_service.build_fact_score_summary(
        [{"stock_code": "000001", "stock_name": "边界个股"}, {"stock_code": "600519", "stock_name": "正常个股"}],
        mapped_count=2,
        fact_date="2026-08-21",
    )

    assert summary["status"] == "passed"
    assert summary["sample_count"] == 2
    assert summary["eligible_sample_count"] == 1
    assert summary["scored_count"] == 1
    assert summary["excluded_boundary_count"] == 1
    assert summary["excluded_boundary_stock_codes"] == ["000001"]


def test_domain_api_endpoints(monkeypatch):
    from app.api import domains as api_domains

    monkeypatch.setattr(api_domains, "list_domains", lambda: [{"domain_id": "demo", "name": "Demo"}])
    monkeypatch.setattr(
        api_domains,
        "build_domain_overview",
        lambda domain_id, theme_limit=10: {"ok": True, "data": {"domain_id": domain_id, "theme_limit": theme_limit}, "error": None},
    )
    monkeypatch.setattr(
        api_domains,
        "list_domain_themes",
        lambda domain_id, stock_limit=8: {"ok": True, "data": {"domain_id": domain_id, "stock_limit": stock_limit}, "error": None},
    )
    monkeypatch.setattr(
        api_domains,
        "get_theme_detail",
        lambda domain_id, theme_id, stock_limit=5, include_stock_scores=False: {
            "ok": True,
            "data": {"domain_id": domain_id, "theme_id": theme_id, "include_stock_scores": include_stock_scores},
            "error": None,
        },
    )
    client = TestClient(app)

    assert client.get("/api/v2/domains").json()["data"][0]["domain_id"] == "demo"
    assert client.get("/api/v2/domains/demo/overview?theme_limit=3").json()["data"]["theme_limit"] == 3
    assert client.get("/api/v2/domains/demo/themes?stock_limit=2").json()["data"]["stock_limit"] == 2
    detail = client.get("/api/v2/domains/demo/themes/leaf?include_stock_scores=true").json()
    assert detail["data"]["include_stock_scores"] is True



def test_persist_theme_bottleneck_evidence_roundtrip(monkeypatch, tmp_path):
    from app.db import connection
    from app.evidence.repository import latest_theme_bottleneck_evidence, persist_theme_bottleneck_evidence

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "serendipity_v2_theme_test.db")
    monkeypatch.setattr(theme_service, "load_domain_chain", lambda domain_id: SAMPLE_CHAIN)
    theme = get_theme_detail("demo", "leaf", stock_limit=2).get("data", {}).get("theme")

    saved = persist_theme_bottleneck_evidence("demo", theme)
    latest = latest_theme_bottleneck_evidence("demo", "leaf")

    assert saved["score_record_key"].startswith("bottleneck_rule_score_v0:demo:leaf:")
    assert saved["evidence_count"] == 6
    assert saved["link_count"] == 6
    assert latest is not None
    assert latest["score_table"] == "theme_bottleneck_score_v2"
    assert latest["evidence"][0]["related_themes"] == ["leaf"]
    assert latest["evidence"][0]["llm_extract"]["source_field"]
    assert latest["explanation"]["score_table_label"] == "题材瓶颈评分"
    assert latest["explanation"]["contribution_total"] > 0


def test_theme_evidence_api_endpoints(monkeypatch):
    from app.api import domains as api_domains

    sample_theme = {
        "theme_id": "leaf",
        "theme_name": "Leaf Theme",
        "stocks": [{"stock_code": "000001", "stock_name": "平安银行"}],
        "supply_data": {"supply_gap_pct": 20},
        "bottleneck_score": compute_bottleneck_score({"supply_gap_pct": 20}),
    }
    monkeypatch.setattr(
        api_domains,
        "get_theme_detail",
        lambda domain_id, theme_id, stock_limit=20, include_stock_scores=False: {"ok": True, "data": {"theme": sample_theme}, "error": None},
    )
    monkeypatch.setattr(
        api_domains,
        "persist_theme_bottleneck_evidence",
        lambda domain_id, theme: {"score_record_key": f"bottleneck_rule_score_v0:{domain_id}:{theme['theme_id']}:2026-08-01", "evidence_count": 6, "link_count": 6, "evidence_ids": ["ev_demo"]},
    )
    monkeypatch.setattr(
        api_domains,
        "latest_theme_bottleneck_evidence",
        lambda domain_id, theme_id: {"score_table": "theme_bottleneck_score_v2", "score_record_key": f"bottleneck_rule_score_v0:{domain_id}:{theme_id}:2026-08-01", "evidence": []},
    )
    client = TestClient(app)

    post_response = client.post("/api/v2/domains/demo/themes/leaf/evidence")
    get_response = client.get("/api/v2/domains/demo/themes/leaf/evidence")

    assert post_response.status_code == 200
    assert post_response.json()["data"]["evidence"]["evidence_count"] == 6
    assert get_response.status_code == 200
    assert get_response.json()["data"]["score_table"] == "theme_bottleneck_score_v2"


def test_dynamic_mainline_score_adds_market_and_news_evidence():
    node = dict(SAMPLE_CHAIN["layers"][2]["nodes"][0])
    node["node_id"] = "leaf"
    stock_scores = [
        {
            "ok": True,
            "score": {
                "total_score": 78,
                "factors": [
                    {"factor_id": "trend_momentum", "raw_value": {"return_20d": 12}},
                    {"factor_id": "capital_flow_balance", "score": 68},
                    {"factor_id": "fact_quality", "score": 92},
                ],
            },
            "profile": {
                "source_summary": [{"ok": True, "source_id": "tushare/daily", "latest_date": "2026-08-01"}]
            },
        },
        {
            "ok": True,
            "score": {
                "total_score": 62,
                "factors": [
                    {"factor_id": "trend_momentum", "raw_value": {"return_20d": -3}},
                    {"factor_id": "capital_flow_balance", "score": 42},
                    {"factor_id": "fact_quality", "score": 84},
                ],
            },
            "profile": {
                "source_summary": [{"ok": True, "source_id": "tushare/daily", "latest_date": "2026-08-01"}]
            },
        },
    ]
    context = build_theme_dynamic_context(
        "demo",
        node,
        stock_scores,
        news_feed_reader=lambda **kwargs: {
            "ok": True,
            "data": {
                "feed_at": "2026-08-01T10:00:00+00:00",
                "articles": [{"title": "Leaf Theme policy update", "summary": "", "related_themes": ["leaf"], "matched_terms": ["Leaf Theme"]}],
                "source_summary": [{"ok": True, "source_id": "akshare_news/news_cctv", "latest_date": "2026-08-01"}],
            },
        },
    )
    result = compute_theme_mainline_score(node, compute_bottleneck_score(node["supply_data"]), context)

    assert result["score_version"] == "theme_mainline_dynamic_v3"
    assert result["formula"] == "产业链逻辑分×45% + 市场验证分×55%"
    assert {item["factor_id"] for item in result["factors"]} == {"industrial_logic", "market_confirmation"}
    assert result["components"]["industrial_logic"]["score_version"] == "theme_industrial_logic_v1"
    assert result["components"]["market_confirmation"]["score_version"] == "theme_market_confirmation_v2"
    assert len(result["components"]["industrial_logic"]["factors"]) == 7
    assert len(result["components"]["market_confirmation"]["factors"]) == 4
    assert "产业链逻辑分当前为" in result["components"]["industrial_logic"]["analysis"]
    assert "市场验证分当前为" in result["components"]["market_confirmation"]["analysis"]
    assert result["source_quality"]["evidence_count"] == 2
    assert result["as_of"].startswith("2026-08-01")


def test_dynamic_mainline_score_does_not_apply_retired_text_adjustment():
    node = dict(SAMPLE_CHAIN["layers"][2]["nodes"][0])
    node["node_id"] = "leaf"
    context = {
        "context_version": "theme_dynamic_context_v2",
        "as_of": "2026-09-10T16:00:00+08:00",
        "fact_date": "2026-09-10",
        "stock_score_quality": {"available": True, "median_score": 70, "source_summary": []},
        "stock_momentum_breadth": {"available": True, "positive_pct": 60, "source_summary": []},
        "stock_capital_flow": {"available": True, "average_score": 60, "source_summary": []},
        "fact_quality": {"available": True, "coverage_pct": 90, "source_summary": []},
        "catalyst_signal": {"available": True, "score": 65, "event_count": 1, "source_summary": []},
        "text_formal_input": {
            "input_contract_version": "text_formal_input_v2",
            "status": "ready",
            "quality_status": "complete",
            "net_pressure": 0.4,
            "conflict_ratio": 0.25,
            "relation_count": 2,
            "snapshot_count": 5,
            "evidence_ids": ["ev_1"],
            "propagation_mode": "deterministic_anchor_decay",
        },
    }
    baseline_context = dict(context)
    baseline_context["text_formal_input"] = {"status": "empty"}
    baseline = compute_theme_mainline_score(node, compute_bottleneck_score(node["supply_data"]), baseline_context)
    result = compute_theme_mainline_score(node, compute_bottleneck_score(node["supply_data"]), context)

    assert result["total_score"] == baseline["total_score"]
    assert result["factors"] == baseline["factors"]
    assert "text_adjustment" not in result
    assert "base_total_score" not in result


def test_market_confirmation_is_not_applicable_when_all_mapped_stocks_are_untradable():
    node = dict(SAMPLE_CHAIN["layers"][2]["nodes"][0])
    context = {
        "context_version": "theme_dynamic_context_v2",
        "as_of": "2026-08-01T16:00:00+08:00",
        "fact_date": "2026-08-01",
        "stock_market_eligibility": {
            "status": "not_applicable",
            "reason": "all_mapped_stocks_not_tradable",
            "mapped_stock_count": 2,
            "tradable_stock_count": 0,
        },
        "stock_score_quality": {"available": False},
        "stock_momentum_breadth": {"available": False},
        "stock_capital_flow": {"available": False},
        "fact_quality": {"available": False},
        "catalyst_signal": {"available": False, "event_count": 0},
        "news_policy_heat": {"relevant_count": 0},
    }

    result = compute_theme_mainline_score(
        node,
        compute_bottleneck_score(node["supply_data"]),
        context,
    )
    market = result["components"]["market_confirmation"]

    assert market["quality_status"] == "passed"
    assert market["missing_items"] == []
    assert market["source_quality"]["stock_market_eligibility"]["status"] == "not_applicable"
    assert set(market["source_quality"]["not_applicable_factor_ids"]) == {
        "stock_score_quality",
        "stock_momentum_breadth",
        "capital_flow_confirmation",
        "fact_quality",
    }


def test_theme_detail_dynamic_score_is_opt_in(monkeypatch):
    monkeypatch.setattr(theme_service, "load_domain_chain", lambda domain_id: SAMPLE_CHAIN)
    monkeypatch.setattr(
        theme_service,
        "build_theme_dynamic_context",
        lambda domain_id, node, stock_scores, **kwargs: {
            "context_version": "theme_dynamic_context_v2",
            "as_of": "2026-08-01T10:00:00+00:00",
            "fact_date": "2026-08-01",
            "catalyst_signal": {"available": True, "score": 72, "event_count": 1, "source_summary": []},
            "stock_momentum_breadth": {"available": True, "positive_pct": 50, "source_summary": []},
            "stock_score_quality": {"available": True, "median_score": 70, "source_summary": []},
            "stock_capital_flow": {"available": True, "average_score": 60, "source_summary": []},
            "fact_quality": {"available": True, "coverage_pct": 90, "source_summary": []},
        },
    )
    result = get_theme_detail(
        "demo",
        "leaf",
        include_dynamic_score=True,
        score_reader=lambda symbol: {
            "ok": True,
            "data": {
                "score": {"total_score": 70, "factors": [{"factor_id": "momentum_20d", "raw_value": 5}]},
                "profile": {},
            },
            "error": None,
        },
    )

    assert result["data"]["dynamic_score_requested"] is True
    assert result["data"]["theme"]["mainline_score"]["score_version"] == "theme_mainline_dynamic_v3"
    assert result["data"]["theme"]["industrial_logic_score"]["score_version"] == "theme_industrial_logic_v1"
    assert result["data"]["theme"]["market_confirmation_score"]["score_version"] == "theme_market_confirmation_v2"


def test_domain_api_can_request_dynamic_score(monkeypatch):
    from app.api import domains as api_domains

    monkeypatch.setattr(
        api_domains,
        "get_theme_detail",
        lambda **kwargs: {"ok": True, "data": kwargs, "error": None},
    )
    client = TestClient(app)
    response = client.get("/api/v2/domains/demo/themes/leaf?include_dynamic_score=true")

    assert response.status_code == 200
    assert response.json()["data"]["include_dynamic_score"] is True


def test_domain_api_can_request_fact_scores(monkeypatch):
    from app.api import domains as api_domains

    monkeypatch.setattr(
        api_domains,
        "get_theme_detail",
        lambda **kwargs: {"ok": True, "data": kwargs, "error": None},
    )
    client = TestClient(app)
    response = client.get("/api/v2/domains/demo/themes/leaf?include_fact_scores=true")

    assert response.status_code == 200
    assert response.json()["data"]["include_fact_scores"] is True


def test_theme_score_snapshot_api_roundtrip(monkeypatch, tmp_path):
    from app.api import domains as api_domains
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "theme_snapshot_api.db")
    sample_theme = {
        "theme_id": "leaf",
        "theme_name": "Leaf Theme",
        "mainline_score": compute_theme_mainline_score(
            SAMPLE_CHAIN["layers"][2]["nodes"][0],
            compute_bottleneck_score(SAMPLE_CHAIN["layers"][2]["nodes"][0]["supply_data"]),
            {
                "as_of": "2026-08-02T10:00:00+00:00",
                "context_version": "theme_dynamic_context_v2",
                "fact_date": "2026-08-02",
                "news_policy_heat": {"available": True, "relevant_count": 3, "source_summary": []},
                "stock_momentum_breadth": {"available": True, "positive_pct": 50, "source_summary": []},
                "stock_score_quality": {"available": True, "median_score": 70, "source_summary": []},
                "stock_capital_flow": {"available": True, "average_score": 60, "source_summary": []},
                "fact_quality": {"available": True, "coverage_pct": 90, "source_summary": []},
                "catalyst_signal": {"available": True, "score": 72, "event_count": 1, "source_summary": []},
            },
        ),
    }
    sample_theme["mainline_score"]["source_quality"]["config_hash"] = "test-config"
    monkeypatch.setattr(
        api_domains,
        "get_theme_detail",
        lambda **kwargs: {"ok": True, "data": {"theme": sample_theme}, "error": None},
    )
    client = TestClient(app)

    post_response = client.post("/api/v2/domains/demo/themes/leaf/score-snapshots")
    history_response = client.get("/api/v2/domains/demo/themes/leaf/score-snapshots")

    assert post_response.status_code == 200
    assert post_response.json()["data"]["snapshot"]["score_version"] == "theme_mainline_dynamic_v3"
    assert post_response.json()["data"]["history"]["snapshot_count"] == 1
    assert history_response.status_code == 200
    assert history_response.json()["data"]["snapshots"][0]["total_score"] > 0
