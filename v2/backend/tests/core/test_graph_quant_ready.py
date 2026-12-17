"""Core tests for SOP 19 Packages K0 + K1 (Graph Pre-Pruning, Purity Weights & Typed Edges).

Strictly isolated on tmp_path SQLite databases, zero writes to formal stores, llm_calls == 0.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from fastapi import HTTPException

from app.api.object_graph import (
    EdgeRoleClassifyRequest,
    classify_edge_roles_endpoint,
    read_diffusion_matrix,
    router as object_graph_router,
)
from app.backtests.basket_resolver import _collect_domain_stock_codes
from app.db.connection import get_conn, get_project_root, init_db
from app.domains.catalog import flatten_chain_nodes, load_domain_chain
from app.domains.chain_heatmap import get_domain_chain_market_heatmap
from app.domains.editor_service import diff_domain_config_draft, get_domain_config_raw
from app.llm.prompts import get_prompt_contract
from app.llm.task_router import V2LLMTaskRouter
from app.main import create_app
from app.news_policy.traversal import digest
from app.object_graph.catalog_service import get_object_panorama
from app.object_graph.edge_enrichment import (
    build_diffusion_matrix,
    classify_edge_heuristic,
    classify_network_edges,
)
from app.object_graph.network import NetworkEdge
from app.object_graph.relations import RelationExtraction, propose_relations
from app.platform_data.market_store import SCHEMA as MARKET_SCHEMA
from app.shared.llm.task_router import LLMTask

pytestmark = pytest.mark.core


def _fake_profile(oid: str, name: str, claim_id: str, kind: str = "product_technology") -> dict[str, Any]:
    return {
        "identity": {
            "object_id": oid,
            "kind": kind,
            "name": name,
            "definition": f"{name}定义",
            "identity": {},
            "aliases": [],
            "evidence": ["test"],
        },
        "claims": [
            {
                "claim_id": claim_id,
                "aspect": "supply",
                "stance": "affirmed",
                "text": f"{name}供给核心声明",
                "sources": [{"source_kind": "test", "source_ref": f"src_{claim_id}", "observed_at": "2026-12-01"}],
            }
        ],
        "source_status": {f"src_{claim_id}": {"status": "active"}},
    }


def test_propose_relations_pre_pruning_and_no_negative_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_db = tmp_path / "app_prune.sqlite"
    monkeypatch.setenv("SERENDIPITY_V2_DB_PATH", str(app_db))
    init_db()

    profiles = {
        "obj_a": _fake_profile("obj_a", "对象A", "ca"),
        "obj_b": _fake_profile("obj_b", "对象B", "cb"),
        "obj_c": _fake_profile("obj_c", "对象C", "cc"),
        "obj_d": _fake_profile("obj_d", "对象D", "cd"),
        "obj_e": _fake_profile("obj_e", "对象E", "ce"),
    }
    nodes = [{"id": oid, "terminal": False} for oid in profiles]
    domain_members = {
        "obj_a": {"dom_1"},
        "obj_b": {"dom_1"},  # same domain as obj_a -> must keep even with orthogonal vectors
        "obj_c": {"dom_2"},  # cross-domain, high cosine -> must keep
        "obj_d": {"dom_2"},  # cross-domain, low cosine -> must prune without writing cache
        "obj_e": {"dom_3"},  # cross-domain, missing vector -> must conservatively keep
    }
    object_vectors = {
        "obj_a": np.array([[1.0, 0.0, 0.0]], dtype=np.float32),
        "obj_b": np.array([[0.0, 1.0, 0.0]], dtype=np.float32),
        "obj_c": np.array([[0.8, 0.6, 0.0]], dtype=np.float32),  # cos(a, c) = 0.8 >= 0.50
        "obj_d": np.array([[0.0, 0.0, 1.0]], dtype=np.float32),  # cos(a, d) = 0.0 < 0.50
        # obj_e intentionally omitted to test missing-vector conservative fallback
    }

    seen_pairs: list[tuple[str, str]] = []

    def _fake_extract(packet: dict[str, Any]):
        for p in packet["allowed_pairs"]:
            seen_pairs.append(tuple(p))
        return RelationExtraction(edges=[], note="mock"), 0, None

    monkeypatch.setattr("app.object_graph.relations._extract", _fake_extract)

    res = propose_relations(
        profiles,
        nodes,
        domain_members=domain_members,
        object_vectors=object_vectors,
        cross_domain_min_cosine=0.50,
    )
    assert res["status"] == "passed"
    assert res["llm_calls"] == 0
    stats = res["pruning_stats"]
    assert stats["threshold"] == 0.50
    # (a, b) and (c, d) are same-domain -> 2
    assert stats["same_domain_kept"] == 2
    assert ("obj_a", "obj_b") in seen_pairs
    assert ("obj_c", "obj_d") in seen_pairs
    # (a, c) has cos 0.8 >= 0.50 -> kept; (b, c) has cos 0.6 >= 0.50 -> kept
    assert ("obj_a", "obj_c") in seen_pairs
    assert ("obj_b", "obj_c") in seen_pairs
    assert stats["cross_domain_kept"] == 2
    # (a, d) and (b, d) have cos 0.0 < 0.50 -> pruned
    assert ("obj_a", "obj_d") not in seen_pairs
    assert ("obj_b", "obj_d") not in seen_pairs
    assert stats["cross_domain_pruned"] == 2
    # Pairs involving obj_e (missing vector) -> all 4 conservatively kept
    assert stats["missing_vector_kept"] == 4
    assert ("obj_a", "obj_e") in seen_pairs

    # Pruned pairs must NOT be written into object_relation_build_v2
    conn = get_conn()
    try:
        cached_cnt = conn.execute("SELECT COUNT(*) FROM object_relation_build_v2").fetchone()[0]
        assert cached_cnt == 0
    finally:
        conn.close()


def test_stock_weights_diff_weighted_heatmap_and_universe_filter(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_db = tmp_path / "app_weights.sqlite"
    mkt_db = tmp_path / "mkt_weights.sqlite"
    monkeypatch.setenv("SERENDIPITY_V2_DB_PATH", str(app_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB_PATH", str(mkt_db))
    init_db()

    raw_cfg = get_domain_config_raw("ai_server")
    chain_obj = json.loads(raw_cfg["chain_json"])
    target_layer = chain_obj["layers"][-1]
    target_node = next(n for n in target_layer["nodes"] if len(n.get("a_share_tickers") or []) >= 2)
    c1, c2 = str(target_node["a_share_tickers"][0]), str(target_node["a_share_tickers"][1])
    target_node["stock_weights"] = {
        c1: {"tier": "core", "weight": 1.0, "basis": "主营占比>70%"},
        c2: {"tier": "concept", "weight": 0.2, "basis": "纯概念蹭热点"},
    }

    # 1. Diff detects weight_changes without breaking reusable bindings
    diff = diff_domain_config_draft(
        "ai_server",
        raw_cfg["domain_yaml"],
        json.dumps(chain_obj, ensure_ascii=False),
    )
    assert diff["llm_calls"] == 0
    assert diff["summary"]["weight_changes_count"] >= 1
    assert any(w["code6"] == c2 and w["after_tier"] == "concept" and w["after_weight"] == 0.2 for w in diff["weight_changes"])

    # 2. Build isolated market DB where c1 rises +10% and c2 falls -10%
    conn = sqlite3.connect(str(mkt_db))
    conn.executescript(MARKET_SCHEMA)
    days = ["2026-12-10", "2026-12-11"]
    for idx, dom in enumerate(("identity_calendar", "stock_daily", "valuation_mainflow"), start=1):
        conn.execute(
            "INSERT INTO dataset_publication (id, domain, batch_key, fingerprint, manifest_json, source_min_day, source_max_day, inserted, revised, unchanged) VALUES (?, ?, ?, ?, '{}', ?, ?, 2, 0, 0)",
            (idx, dom, f"b_{dom}", f"fp_{dom}", days[0], days[-1]),
        )
    for code6, close0, close1, mf1 in [(c1, 100.0, 110.0, 100_000_000.0), (c2, 100.0, 90.0, -100_000_000.0)]:
        mkt = "SH" if code6.startswith("6") else "SZ"
        inst = f"{code6}.{'XSHG' if mkt == 'SH' else 'XSHE'}"
        conn.execute(
            "INSERT INTO instrument_identity (instrument_id, publication_id, code6, market, name, listing_date, status, is_a_share) VALUES (?, 1, ?, ?, ?, '2020-01-01', 'active', 1)",
            (inst, code6, mkt, f"股{code6}"),
        )
        conn.execute(
            "INSERT INTO stock_daily (instrument_id, trade_day, publication_id, open, high, low, close, volume_shares, amount_yuan) VALUES (?, ?, 2, ?, ?, ?, ?, 1000, 10000000)",
            (inst, days[0], close0, close0, close0, close0),
        )
        conn.execute(
            "INSERT INTO stock_daily (instrument_id, trade_day, publication_id, open, high, low, close, volume_shares, amount_yuan) VALUES (?, ?, 2, ?, ?, ?, ?, 1000, 10000000)",
            (inst, days[1], close1, close1, close1, close1),
        )
        conn.execute(
            "INSERT INTO stock_mainflow_daily (instrument_id, trade_day, publication_id, main_net_amount, main_net_ratio) VALUES (?, ?, 3, ?, 5.0)",
            (inst, days[1], mf1),
        )
    conn.commit()
    conn.close()

    # Monkeypatch load_domain_chain & domain_context to use the modified in-memory chain with stock_weights
    nodes_mod = flatten_chain_nodes(chain_obj)
    monkeypatch.setattr("app.domains.chain_heatmap.load_domain_chain", lambda d: chain_obj)
    monkeypatch.setattr("app.domains.chain_heatmap.domain_context", lambda d: (nodes_mod, "test_hash_k0"))
    monkeypatch.setattr("app.domains.catalog.load_domain_chain", lambda d: chain_obj)

    hm = get_domain_chain_market_heatmap("ai_server", store_path=mkt_db)
    hm_node = next(n for n in hm["nodes"] if n["node_id"] == target_node["id"])
    # Equal-weight median of (+10%, -10%) = 0.0; purity-weighted mean = (10*1.0 + (-10)*0.2)/1.2 = +6.67%
    assert hm_node["pct_1d_median"] == 0.0
    assert hm_node["weighted_pct_1d"] == pytest.approx(6.67, abs=0.05)
    assert hm_node["weighted_net_inflow_1d"] == pytest.approx(80_000_000.0, abs=1.0)
    assert hm_node["weighted_pct_20d"] is None  # ADR-02: missing returns None, never 0

    # min_exposure_weight=0.5 filters out c2 (0.2)
    filtered_codes = _collect_domain_stock_codes("ai_server", theme_id=target_node["id"], min_exposure_weight=0.5)
    assert c1 in filtered_codes
    assert c2 not in filtered_codes


def test_network_edge_compatibility_classify_roles_gate_and_diffusion_matrix(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_db = tmp_path / "app_k1.sqlite"
    monkeypatch.setenv("SERENDIPITY_V2_DB_PATH", str(app_db))
    init_db()

    # 1. NetworkEdge backward compatibility (historical rev=3 without role_type/polarity/lag)
    legacy_edge = NetworkEdge.model_validate(
        {
            "id": "edge_legacy_1",
            "source": "obj_1",
            "target": "obj_2",
            "kind": "horizontal",
            "mechanism": "需求拉动出货放量",
            "condition": "产能配合",
            "evidence_refs": [{"object_id": "obj_1", "claim_id": "c1"}],
        }
    )
    assert legacy_edge.role_type is None
    assert legacy_edge.polarity is None
    assert legacy_edge.lag is None
    assert "role_type" not in legacy_edge.model_dump(exclude_none=True)

    # 2. Heuristic classifier checks
    assert classify_edge_heuristic({"kind": "company", "mechanism": "主营业务"})["role_type"] == "company_exposure"
    assert classify_edge_heuristic({"kind": "horizontal", "mechanism": "AI算力需求拉动光模块放量"})["role_type"] == "demand_pull"
    assert classify_edge_heuristic({"kind": "horizontal", "mechanism": "铜价上涨挤压下游毛利成本"})["role_type"] == "cost_input"
    assert classify_edge_heuristic({"kind": "horizontal", "mechanism": "光互联技术替代传统铜缆"})["role_type"] == "substitute"
    assert classify_edge_heuristic({"kind": "horizontal", "mechanism": "CoWoS封装产能瓶颈紧缺"})["role_type"] == "bottleneck"

    # 3. Seed isolated published snapshot for classify-roles & diffusion-matrix
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    p1 = _fake_profile("obj_1", "算力芯片", "c1")
    p2 = _fake_profile("obj_2", "光模块", "c2")
    p1_hash, p2_hash = digest(p1), digest(p2)
    net_payload = {
        "graph": {
            "profiles": [{"id": "obj_1", "terminal": False}, {"id": "obj_2", "terminal": False}],
            "edges": [
                {
                    "id": "edge_1_2",
                    "source": "obj_1",
                    "target": "obj_2",
                    "kind": "horizontal",
                    "mechanism": "算力芯片放量拉动高速光模块需求",
                    "condition": "机柜互联速率升级",
                    "evidence_refs": [{"object_id": "obj_1", "claim_id": "c1"}, {"object_id": "obj_2", "claim_id": "c2"}],
                }
            ],
        },
        "profile_versions": {
            "obj_1": {"version": 1, "profile_hash": p1_hash},
            "obj_2": {"version": 1, "profile_hash": p2_hash},
        },
        "bindings": [],
    }
    net_id = digest(net_payload)
    conn = get_conn()
    try:
        for oid, name, ih in [("obj_1", "算力芯片", "ih1"), ("obj_2", "光模块", "ih2")]:
            conn.execute(
                "INSERT INTO standard_object_v2 (object_id, kind, name, definition, identity_hash, identity_json, aliases_json, evidence_json, created_at, updated_at) VALUES (?, 'product_technology', ?, 'def', ?, '{}', '[]', '[]', ?, ?)",
                (oid, name, ih, now_iso, now_iso),
            )
        conn.execute(
            "INSERT INTO object_profile_snapshot_v2 (object_id, version, profile_hash, content_json, created_at) VALUES ('obj_1', 1, ?, ?, ?)",
            (p1_hash, json.dumps(p1, ensure_ascii=False), now_iso),
        )
        conn.execute(
            "INSERT INTO object_profile_snapshot_v2 (object_id, version, profile_hash, content_json, created_at) VALUES ('obj_2', 1, ?, ?, ?)",
            (p2_hash, json.dumps(p2, ensure_ascii=False), now_iso),
        )
        conn.execute(
            "INSERT INTO matching_network_snapshot_v2 (network_id, payload_json, created_at) VALUES (?, ?, ?)",
            (net_id, json.dumps(net_payload, ensure_ascii=False), now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    # mode='llm' without confirm_paid_llm=True must return HTTP 403
    with pytest.raises(HTTPException) as exc_403:
        classify_edge_roles_endpoint(EdgeRoleClassifyRequest(mode="llm", confirm_paid_llm=False, dry_run=True))
    assert exc_403.value.status_code == 403

    # mode='heuristic', dry_run=True must succeed with llm_calls=0
    heur = classify_network_edges(mode="heuristic", dry_run=True)
    assert heur["llm_calls"] == 0
    assert heur["published"] is False
    assert heur["classified_count"] == 1
    assert heur["role_distribution"]["demand_pull"] == 1

    # diffusion-matrix is strictly read-only with llm_calls=0
    dm = read_diffusion_matrix(domain_id=None, min_exposure_weight=None)
    assert dm["llm_calls"] == 0
    assert dm["summary"]["node_count"] == 2
    assert dm["summary"]["edge_count"] == 1
    assert dm["summary"]["company_exposure_count"] > 0

    # object panorama exposes role_type/polarity/lag keys on neighbors
    pano = get_object_panorama("obj_1")
    assert pano["llm_calls"] == 0
    assert len(pano["relations"]["downstream"]) == 1
    assert "role_type" in pano["relations"]["downstream"][0]
    assert "polarity" in pano["relations"]["downstream"][0]
    assert "lag" in pano["relations"]["downstream"][0]


def test_k1_prompt_contract_routing_and_316_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    contract = get_prompt_contract("object_edge_role_classify_v1")
    assert contract.task_type == "object_edge_role_classify_v1"

    cfg_path = get_project_root() / "config" / "llm_routing.yaml"
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    r_default = next(r for r in raw["routing"] if r.get("rule_id") == "r_default")
    assert r_default["overrides"]["object_edge_role_classify_v1"]["llm_chain"] == [
        {"model": "deepseek-flash", "priority": 1}
    ]
    ds_slot = next(s for s in raw["llm_runtime"]["key_slots"] if s["slot_id"] == "deepseek_flash")
    assert "object_edge_role_classify_v1" in ds_slot["task_types"]
    assert raw["llm_runtime"]["task_preferences"]["object_edge_role_classify_v1"]["preferred_slots"] == ["deepseek_flash"]

    router = object.__new__(V2LLMTaskRouter)
    assert router._allow_gateway_fallback(LLMTask(task_type="object_edge_role_classify_v1", messages=[])) is False

    monkeypatch.setenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", "0")
    app = create_app()
    v2_routes = [r for r in app.routes if getattr(r, "path", "").startswith("/api/v2")]
    assert len(object_graph_router.routes) == 26
    assert len(v2_routes) == 320
