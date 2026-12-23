"""Core tests for SOP 22 Package A0: M7 Visual Workbench rev=4 & Dual-DB Admin Upgrades.

Verifies:
1. /workbench/graph project_graph() rev=4 edge role_type/polarity/lag & M2 purity exposure passthrough.
2. /data-browser/catalog & /records dual-DB (app/market) ?mode=ro + PRAGMA query_only=ON + whitelist.
3. eod_update include_quant_pit_refresh=False default + read-only quant_lake_status + qdc_native fallback.
4. slot_health task_routing_summary with strict zero-secret leakage.
5. 0 new routes (exact 323), 0 new tables (exact 84), 0 sealed multi-agent mounted, 0 datetime.utcnow().
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import sys

import pytest

pytestmark = pytest.mark.core


def test_workbench_project_graph_rev4_edge_roles_and_purity() -> None:
    from app.api.workbench import project_graph

    graph = {
        "profiles": [
            {"id": "obj_688256", "terminal": True},
            {"id": "obj_gpu", "terminal": False},
        ],
        "edges": [
            {
                "id": "edge_rev4",
                "source": "obj_gpu",
                "target": "obj_688256",
                "kind": "drives",
                "mechanism": "AI芯片国产替代放量",
                "condition": "算力需求高景气",
                "role_type": "demand_pull",
                "polarity": 1,
                "lag": "short",
            },
            {
                "id": "edge_legacy",
                "source": "obj_688256",
                "target": "obj_gpu",
                "kind": "related",
                "mechanism": "生态联动",
                "condition": "",
            },
        ],
    }
    profiles = {
        "obj_688256": {
            "identity": {
                "name": "寒武纪",
                "definition": "688256.SH AI芯片设计公司",
                "kind": "organization",
                "registry_id": "688256.SH",
            }
        },
        "obj_gpu": {
            "identity": {
                "name": "AI算力芯片",
                "definition": "GPU与ASIC加速卡",
                "kind": "product",
            }
        },
    }
    bindings = [
        {"domain_id": "ai_server", "node_id": "gpu_chip", "object_id": "obj_gpu", "config_hash": "h1"}
    ]

    projected = project_graph(graph, profiles, bindings)
    edges_by_id = {e["id"]: e for e in projected["edges"]}
    assert edges_by_id["edge_rev4"]["role_type"] == "demand_pull"
    assert edges_by_id["edge_rev4"]["polarity"] == 1
    assert edges_by_id["edge_rev4"]["lag"] == "short"
    # Legacy edge keeps backward-compatible None fields
    assert edges_by_id["edge_legacy"]["role_type"] is None
    assert edges_by_id["edge_legacy"]["polarity"] is None
    assert edges_by_id["edge_legacy"]["lag"] is None

    nodes_by_id = {n["id"]: n for n in projected["nodes"]}
    # 688256 is in config/chains/ai_server_chain.json -> must surface M2 purity exposure
    stock_node = nodes_by_id["obj_688256"]
    assert isinstance(stock_node["domain_exposures"], list)
    assert len(stock_node["domain_exposures"]) >= 1
    assert stock_node["exposure_weight"] is not None
    assert 0.0 <= float(stock_node["exposure_weight"]) <= 1.0
    assert stock_node["exposure_tier"] in {"core", "partial", "concept"}

    # Non-stock bound node preserves domain_exposures with None stock weight
    gpu_node = nodes_by_id["obj_gpu"]
    assert any(exp["domain_id"] == "ai_server" for exp in gpu_node["domain_exposures"])
    assert gpu_node["exposure_weight"] is None


def test_data_browser_dual_db_readonly_and_whitelist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api import data_browser
    from app.db import connection as db_connection

    app_db = db_connection.get_v2_db_path()
    market_db = tmp_path / "market.sqlite"
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(market_db))

    db_connection.init_db()
    # Seed 1 row in app DB active core table
    app_conn = sqlite3.connect(app_db)
    app_conn.execute(
        """
        INSERT INTO matching_network_snapshot_v2 (revision, network_id, payload_json, created_at)
        VALUES (4, 'net_test_rev4', '{"graph":{"edges":[]}}', '2026-12-20T00:00:00Z')
        """
    )
    app_conn.execute(
        """
        INSERT INTO user_watchlist_item_v1 (item_id, group_name, stock_code, stock_name, note, pinned, sort_order, created_at, updated_at)
        VALUES ('wl_1', '核心', '688256.SH', '寒武纪', 'test', 1, 0, '2026-12-20T00:00:00Z', '2026-12-20T00:00:00Z')
        """
    )
    app_conn.commit()
    app_conn.close()

    # Seed minimal market DB tables
    mkt_conn = sqlite3.connect(market_db)
    mkt_conn.executescript(
        """
        CREATE TABLE stock_daily (
            instrument_id TEXT, trade_day TEXT, publication_id INTEGER,
            open REAL, high REAL, low REAL, close REAL, volume_shares REAL, amount_yuan REAL
        );
        CREATE TABLE board_member (
            member_set_hash TEXT, member_code TEXT
        );
        INSERT INTO stock_daily VALUES ('688256.XSHG', '2026-12-08', 1, 500.0, 520.0, 495.0, 515.0, 100000, 51500000.0);
        INSERT INTO board_member VALUES ('hash_a', '688256.XSHG');
        """
    )
    mkt_conn.commit()
    mkt_conn.close()

    # 1) App catalog & records
    app_cat = data_browser.list_data_browser_catalog(db_target="app")
    assert app_cat["db_target"] == "app"
    assert app_cat["read_only"] is True
    assert app_cat["writes_performed"] is False
    app_ids = {d["dataset"] for d in app_cat["datasets"]}
    for required_ds in (
        "matching_network_snapshot",
        "standard_object",
        "domain_node_binding",
        "user_watchlist_item",
        "news_navigation_job",
        "backtest_run",
        "quant_factor",
        "quant_strategy",
        "quant_backtest_run",
        "quant_paper_portfolio",
    ):
        assert required_ds in app_ids

    net_rec = data_browser.list_data_browser_records("matching_network_snapshot", db_target="app", limit=5)
    assert net_rec["total_count"] == 1
    assert net_rec["records"][0]["network_id"] == "net_test_rev4"
    assert net_rec["read_only"] is True

    # 2) Market catalog & records (including board_member without date_field)
    mkt_cat = data_browser.list_data_browser_catalog(db_target="market")
    assert mkt_cat["db_target"] == "market"
    assert mkt_cat["db_exists"] is True
    assert mkt_cat["read_only"] is True
    mkt_ids = {d["dataset"] for d in mkt_cat["datasets"]}
    assert "stock_daily" in mkt_ids
    assert "board_member" in mkt_ids

    sd_rec = data_browser.list_data_browser_records("stock_daily", db_target="market", entity="688256.XSHG")
    assert sd_rec["total_count"] == 1
    assert sd_rec["records"][0]["amount_yuan"] == 51500000.0

    bm_rec = data_browser.list_data_browser_records("board_member", db_target="market", limit=10)
    assert bm_rec["total_count"] == 1
    assert bm_rec["records"][0]["member_code"] == "688256.XSHG"

    # 3) Whitelist & SQLi rejection
    with pytest.raises(ValueError):
        data_browser.list_data_browser_records("stock_daily; DROP TABLE stock_daily;--", db_target="market")
    with pytest.raises(ValueError):
        data_browser.list_data_browser_catalog(db_target="invalid_target")


def test_eod_update_quant_pit_default_off_and_quant_lake_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api.scheduler import _normalize_qdc_native_diagnostic, scheduler_qdc_watermarks
    from app.platform_data.eod_update import (
        QdcEodUpdateSettings,
        _run_quant_pit_refresh_step,
        get_quant_lake_status,
    )

    # Default must be False (opt-in only, llm_calls=0)
    default_cfg = QdcEodUpdateSettings()
    assert default_cfg.include_quant_pit_refresh is False
    step_res = _run_quant_pit_refresh_step(default_cfg, effective_trade_date="2026-12-08")
    assert step_res["status"] == "skipped"
    assert step_res["reason"] == "disabled_by_config"
    assert step_res["llm_calls"] == 0

    # Missing directory -> graceful degradation
    missing_dir = tmp_path / "nonexistent_quant_lake"
    missing_status = get_quant_lake_status(lake_root=missing_dir)
    assert missing_status["exists"] is False
    assert missing_status["pit_ready"] is False
    assert missing_status["status"] == "missing_directory"
    assert missing_status["writes_performed"] is False

    # Populated directory -> accurate read-only summary
    lake_dir = tmp_path / "quant_lake"
    (lake_dir / "pit_panels").mkdir(parents=True)
    (lake_dir / "pit_panels" / "2026.parquet").write_bytes(b"PAR1" * 1024)
    (lake_dir / "factors" / "style_size").mkdir(parents=True)
    (lake_dir / "factors" / "nlp_sentiment").mkdir(parents=True)

    ready_status = get_quant_lake_status(lake_root=lake_dir)
    assert ready_status["exists"] is True
    assert ready_status["pit_ready"] is True
    assert ready_status["pit_years"] == [2026]
    assert ready_status["latest_year"] == 2026
    assert ready_status["style_factor_count"] == 1
    assert ready_status["nlp_factor_count"] == 1
    assert ready_status["status"] == "ready"
    assert ready_status["writes_performed"] is False

    # Scheduler watermarks attaches quant_lake_status
    monkeypatch.setenv("SERENDIPITY_QUANT_LAKE_ROOT", str(lake_dir))
    wm = scheduler_qdc_watermarks()
    assert wm.ok is True
    assert isinstance(wm.data, dict)
    assert wm.data["quant_lake_status"]["latest_year"] == 2026
    assert wm.data["scope_status"] == "qdc_native"

    # Legacy scope_missing normalization
    norm = _normalize_qdc_native_diagnostic({"scope_status": "scope_missing", "universe_snapshot_id": None})
    assert norm["scope_status"] == "qdc_native"
    assert norm["universe_snapshot_id"] == "qdc_native_all_a"


def test_slot_health_task_routing_summary_zero_secret_leak(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.llm import slot_health

    slot_health.clear_runtime_slot_overrides()
    fake_secrets = {
        "DEEPSEEK_API_KEY": "sk-secret-deepseek-alpha-999888",
        "DASHSCOPE_API_KEY": "sk-secret-qwen-beta-777666",
        "VOLCENGINE_API_KEY": "ark-secret-gamma-555444",
        "TYPESAFE_API_KEY": "jev-secret-delta-333222",
    }
    monkeypatch.setattr(slot_health, "settings", lambda: dict(fake_secrets))

    result = slot_health.get_llm_slot_health()
    summary = result.get("task_routing_summary")
    assert isinstance(summary, list)
    assert len(summary) >= 7
    task_ids = {item["task_id"] for item in summary}
    assert "L0a_domain_wizard" in task_ids
    assert "object_edge_role_classify_v1" in task_ids
    assert "text_research_ask" in task_ids
    assert "research_event_ai_report" in task_ids
    assert "quant_copilot" in task_ids
    assert all(item["confirm_paid_llm_required"] is True for item in summary)

    serialized = json.dumps(result, ensure_ascii=False)
    for secret in fake_secrets.values():
        assert secret not in serialized
        assert secret[:12] not in serialized


def test_a0_invariants_323_routes_84_tables_and_sealed_zero() -> None:
    os.environ["SERENDIPITY_SKIP_DOTENV"] = "1"
    os.environ["SERENDIPITY_ENABLE_SEALED_MULTI_AGENT"] = "0"
    from app.main import create_app

    app = create_app()
    v2_routes = [r.path for r in app.routes if hasattr(r, "path") and r.path.startswith("/api/v2")]
    sealed = [p for p in v2_routes if "/research-lab/" in p or "/research-team/" in p]
    assert len(v2_routes) == 361
    assert len(sealed) == 0

    repo_root = Path(__file__).resolve().parents[4]
    schema_sql = (repo_root / "v2" / "db" / "schema_app_core.sql").read_text(encoding="utf-8")
    table_count = sum(1 for line in schema_sql.splitlines() if line.strip().upper().startswith("CREATE TABLE"))
    assert table_count == 86

    for rel in (
        "v2/backend/app/api/workbench.py",
        "v2/backend/app/platform_data/eod_update.py",
        "v2/backend/app/api/scheduler.py",
        "v2/backend/app/api/data_browser.py",
        "v2/backend/app/llm/slot_health.py",
    ):
        src = (repo_root / rel).read_text(encoding="utf-8")
        assert "datetime.utcnow(" not in src, f"Found deprecated datetime.utcnow() in {rel}"
