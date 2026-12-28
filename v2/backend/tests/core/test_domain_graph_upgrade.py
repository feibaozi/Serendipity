"""Core tests for SOP 18 Packages G0 + G1 (Domain Config, Global Object Graph & Chain Upgrade).

Strictly isolated on tmp_path SQLite databases, zero writes to formal stores, llm_calls == 0.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from fastapi import HTTPException

from app.api.domains import (
    DomainInitializationRequest,
    DomainWizardChatRequest,
    domain_config_chat,
    router as domains_router,
    start_domain_initialization,
)
from app.api.object_graph import router as object_graph_router
from app.db.connection import get_conn, get_project_root, init_db
from app.domains.catalog import flatten_chain_nodes, load_domain_chain
from app.domains.chain_heatmap import get_domain_chain_market_heatmap
from app.domains.editor_service import (
    diff_domain_config_draft,
    get_domain_config_raw,
    get_eastmoney_seed_stocks,
)
from app.llm.slot_health import (
    clear_runtime_slot_overrides,
    get_llm_slot_health,
    record_task_result_slot_status,
)
from app.llm.task_router import V2LLMTaskRouter
from app.main import create_app
from app.news_policy.traversal import digest
from app.object_graph.catalog_service import get_object_panorama, list_object_catalog
from app.object_graph.service import domain_context
from app.platform_data.eod_update import run_qdc_eod_update
from app.platform_data.market_store import SCHEMA as MARKET_SCHEMA
from app.shared.llm.llm_gateway import LLMGateway
from app.shared.llm.task_router import LLMTask
from app.themes.configuration import (
    QDC_NATIVE_SCOPE_STATUS,
    QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
)
from app.themes.opportunities import list_chain_opportunity_snapshots
from app.themes.qdc_snapshot_refresh import refresh_domain_snapshots
from app.themes.snapshots import list_theme_score_snapshots
from app.themes.stages import list_theme_stage_snapshots

pytestmark = pytest.mark.core


def _build_isolated_market_db(tmp_path: Path, *, sample_codes: list[str], num_days: int = 24) -> Path:
    db_path = tmp_path / "qdc_market_test.sqlite"
    conn = sqlite3.connect(str(db_path))
    conn.executescript(MARKET_SCHEMA)

    base_day = date(2026, 10, 1)
    trade_days: list[str] = []
    cur = base_day
    while len(trade_days) < num_days:
        if cur.weekday() < 5:
            trade_days.append(cur.isoformat())
        cur += timedelta(days=1)

    for idx, dom in enumerate(
        ("identity_calendar", "stock_daily", "valuation_mainflow", "board_industry"),
        start=1,
    ):
        conn.execute(
            """
            INSERT INTO dataset_publication
            (id, domain, batch_key, fingerprint, manifest_json, source_min_day, source_max_day, inserted, revised, unchanged)
            VALUES (?, ?, ?, ?, '{}', ?, ?, 10, 0, 0)
            """,
            (idx, dom, f"batch_{dom}_1", f"fp_{dom}", trade_days[0], trade_days[-1]),
        )

    for idx, code6 in enumerate(sample_codes):
        market = "SH" if code6.startswith("6") else "SZ"
        suffix = "XSHG" if market == "SH" else "XSHE"
        inst_id = f"{code6}.{suffix}"
        conn.execute(
            """
            INSERT INTO instrument_identity
            (instrument_id, publication_id, code6, market, name, listing_date, status, is_a_share)
            VALUES (?, 1, ?, ?, ?, '2020-01-02', 'active', 1)
            """,
            (inst_id, code6, market, f"测试股{idx + 1}"),
        )
        base_price = 20.0 + idx * 5.0
        for d_idx, tday in enumerate(trade_days):
            close_val = round(base_price * (1.0 + 0.008 * d_idx + (0.003 * (idx % 3))), 4)
            conn.execute(
                """
                INSERT INTO stock_daily
                (instrument_id, trade_day, publication_id, open, high, low, close, volume_shares, amount_yuan)
                VALUES (?, ?, 2, ?, ?, ?, ?, 1000000.0, ?)
                """,
                (inst_id, tday, close_val * 0.99, close_val * 1.02, close_val * 0.98, close_val, 50_000_000.0 + idx * 10_000_000.0),
            )
            # Leave last stock without mainflow to test ADR-02 partial handling
            if idx < len(sample_codes) - 1:
                conn.execute(
                    """
                    INSERT INTO stock_mainflow_daily
                    (instrument_id, trade_day, publication_id, main_net_amount, main_net_ratio)
                    VALUES (?, ?, 3, ?, ?)
                    """,
                    (inst_id, tday, 12_000_000.0 * (1 if idx % 2 == 0 else -0.5), 3.5 if idx % 2 == 0 else -1.5),
                )

    # Seed Eastmoney board BK0475 with first 2 sample codes
    latest_day = trade_days[-1]
    conn.execute(
        """
        INSERT INTO board_directory (system, board_code, trade_day, publication_id, name, classification, directory_pct)
        VALUES ('eastmoney', 'BK0475', ?, 4, '算力服务器测试板块', 'concept', 2.35)
        """,
        (latest_day,),
    )
    conn.execute(
        """
        INSERT INTO board_member_set
        (system, board_code, trade_day, publication_id, member_set_hash, observed_member_count, expected_member_count)
        VALUES ('eastmoney', 'BK0475', ?, 4, 'hash_bk0475_v1', 2, NULL)
        """,
        (latest_day,),
    )
    for code6 in sample_codes[:2]:
        conn.execute(
            "INSERT INTO board_member (member_set_hash, member_code) VALUES ('hash_bk0475_v1', ?)",
            (code6,),
        )

    conn.commit()
    conn.close()
    return db_path


def _sample_ai_server_codes(limit: int = 4) -> list[str]:
    chain = load_domain_chain("ai_server")
    codes: list[str] = []
    for node in flatten_chain_nodes(chain):
        for code in node.get("a_share_tickers") or []:
            c = str(code).strip()
            if c and c not in codes:
                codes.append(c)
            if len(codes) >= limit:
                return codes
    return codes


def test_deepseek_single_slot_routing_no_fallback() -> None:
    cfg_path = get_project_root() / "config" / "llm_routing.yaml"
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))

    r_default = next(r for r in raw["routing"] if r.get("rule_id") == "r_default")
    overrides = r_default["overrides"]
    target_tasks = [
        "L0a_domain_wizard",
        "object_identity_resolve_v1",
        "object_profile_extract_v1",
        "object_relation_proposal_v1",
    ]
    for task_id in [*target_tasks, "L0a"]:
        chain = overrides[task_id]["llm_chain"]
        assert len(chain) == 1, f"{task_id} must be single-slot without fallback"
        assert chain[0]["model"] == "deepseek-flash"

    key_slots = {s["slot_id"]: s for s in raw["llm_runtime"]["key_slots"]}
    ds_task_types = set(key_slots["deepseek_flash"]["task_types"])
    for task_id in target_tasks:
        assert task_id in ds_task_types

    prefs = raw["llm_runtime"]["task_preferences"]
    for task_id in target_tasks:
        assert prefs[task_id]["preferred_slots"] == ["deepseek_flash"]

    router = object.__new__(V2LLMTaskRouter)
    for task_id in target_tasks:
        assert router._allow_gateway_fallback(LLMTask(task_type=task_id, messages=[])) is False


def test_deepseek_slot_health_and_402_key_rotation(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_runtime_slot_overrides()
    try:
        record_task_result_slot_status({"key_slot": "deepseek_flash", "status": "error", "error_category": "rate_limited"})
        health = get_llm_slot_health()
        ds1 = next(s for s in health["slots"] if s["provider"] == "deepseek" and s["slot_index"] == 1)
        assert ds1["health_status"] in {"rate_limited_429", "unverified"}

        # Test 402 auto-rotation from slot #1 -> slot #2 in LLMGateway._request_openai_response
        clear_runtime_slot_overrides()
        monkeypatch.setenv("DEEPSEEK_API_KEY", "dummy-key-slot-1")
        monkeypatch.setenv("DEEPSEEK_API_KEY_2", "dummy-key-slot-2")

        gw = LLMGateway(config_path=str(get_project_root() / "config" / "llm_routing.yaml"))
        monkeypatch.setattr(gw, "_load_project_env", lambda: None)
        monkeypatch.setattr(
            gw,
            "_env_value",
            lambda key, default="": {"DEEPSEEK_API_KEY": "dummy-key-slot-1", "DEEPSEEK_API_KEY_2": "dummy-key-slot-2"}.get(key, default),
        )

        seen_keys: list[str] = []

        class _FakeCompletions:
            def __init__(self, api_key: str) -> None:
                self.api_key = api_key

            def create(self, **kwargs: Any) -> Any:
                seen_keys.append(self.api_key)
                if self.api_key == "dummy-key-slot-1":
                    err = RuntimeError("HTTP 402 Insufficient Balance")
                    err.status_code = 402
                    raise err
                return SimpleNamespace(
                    model="deepseek-chat",
                    choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content='{"ok": true}'))],
                    usage=None,
                    _request_id="req_test_2",
                )

        class _FakeOpenAI:
            def __init__(self, **opts: Any) -> None:
                self.chat = SimpleNamespace(completions=_FakeCompletions(opts["api_key"]))

            def __enter__(self) -> "_FakeOpenAI":
                return self

            def __exit__(self, *args: Any) -> None:
                return None

        import openai

        monkeypatch.setattr(openai, "OpenAI", _FakeOpenAI)
        receipt = gw._request_openai_response(
            "deepseek-flash",
            [{"role": "user", "content": "ping"}],
            0.1,
            task_id="L0a_domain_wizard",
        )
        assert receipt["http_status"] == 200
        assert receipt["deepseek_slot_index"] == 2
        assert seen_keys == ["dummy-key-slot-1", "dummy-key-slot-2"]

        monkeypatch.setattr(
            "app.llm.slot_health.settings",
            lambda: {"DEEPSEEK_API_KEY": "dummy-key-slot-1", "DEEPSEEK_API_KEY_2": "dummy-key-slot-2"},
        )
        health_after = get_llm_slot_health()
        serialized = json.dumps(health_after, ensure_ascii=False)
        assert "dummy-key-slot-1" not in serialized
        assert "dummy-key-slot-2" not in serialized
        slot_map = {(s["provider"], s["slot_index"]): s["health_status"] for s in health_after["slots"]}
        assert slot_map[("deepseek", 1)] == "quota_exhausted_402"
        assert slot_map[("deepseek", 2)] == "healthy"
    finally:
        clear_runtime_slot_overrides()


def test_confirm_paid_llm_gate_blocks_with_403(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"wizard": 0, "init": 0}
    monkeypatch.setattr(
        "app.api.domains.run_domain_wizard_chat",
        lambda **kwargs: called.__setitem__("wizard", called["wizard"] + 1),
    )
    monkeypatch.setattr(
        "app.api.domains.create_daily_run",
        lambda **kwargs: called.__setitem__("init", called["init"] + 1),
    )

    with pytest.raises(HTTPException) as exc_chat:
        domain_config_chat(DomainWizardChatRequest(user_message="请帮我生成算力领域"))
    assert exc_chat.value.status_code == 403
    assert called["wizard"] == 0

    from fastapi import BackgroundTasks

    with pytest.raises(HTTPException) as exc_init:
        start_domain_initialization("ai_server", DomainInitializationRequest(), BackgroundTasks())
    assert exc_init.value.status_code == 403
    assert called["init"] == 0


def test_domain_wizard_accepts_long_history_and_identity_repair_prompt() -> None:
    from app.api.domains import DomainWizardMessage
    from app.api.llm import PreviewMessage, ThemePreviewChatRequest
    from app.domains.wizard import MAX_MESSAGE_CHARS, _build_chain_quality_repair_request, _normalize_history

    long_assistant_draft = "```yaml\ndomain:\n  id: data_security_quantum\n```\n" + ("x" * 70000)
    req = DomainWizardChatRequest(
        user_message="请帮我修复缺失的 object_identity",
        conversation_history=[
            DomainWizardMessage(role="user", content="帮我做数据安全与量子安全领域"),
            DomainWizardMessage(role="assistant", content=long_assistant_draft),
        ],
        confirm_paid_llm=True,
    )
    assert len(req.conversation_history) == 2
    normalized = _normalize_history([m.model_dump() for m in req.conversation_history])
    assert len(normalized) == 2
    assert len(normalized[1]["content"]) <= MAX_MESSAGE_CHARS

    # Theme preview chat also accepts long assistant replies without 422
    preview_req = ThemePreviewChatRequest(
        domain_id="data_security_quantum",
        theme_id="ds_root",
        user_message="继续展开分析",
        conversation_history=[PreviewMessage(role="assistant", content="y" * 20000)],
    )
    assert len(preview_req.conversation_history) == 1

    repair_prompt = _build_chain_quality_repair_request(
        '{"chain_id":"data_security_quantum","layers":[]}',
        "data_security_quantum",
        [{"code": "OBJECT_IDENTITY_INPUT_INVALID", "message": "missing object_identity", "detail": "ds_root"}],
    )
    assert "OBJECT_IDENTITY_INPUT_INVALID" in repair_prompt
    assert "object_identity" in repair_prompt
    assert "stock_profiles" in repair_prompt

    from app.object_graph.creation import has_business_materials

    assert has_business_materials(["【资料缺口】本轮生成未提供该公司自身业务、产品与适用条件的公开资料；待服务端公开资料补充。"]) is False
    assert has_business_materials(["公司主营商用密码芯片与安全模组研发销售，应用于金融与政务信息安全领域。"]) is True


def test_qdc_snapshot_refresh_and_plan_a_decoupling_idempotent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_db = tmp_path / "app_test.sqlite"
    sample_codes = _sample_ai_server_codes(limit=4)
    assert len(sample_codes) >= 3
    market_db = _build_isolated_market_db(tmp_path, sample_codes=sample_codes, num_days=14)

    monkeypatch.setenv("SERENDIPITY_V2_DB_PATH", str(app_db))
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(market_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB_PATH", str(market_db))
    init_db()

    # Confirm legacy market_universe_snapshot_v2 is empty / absent
    conn = get_conn()
    try:
        has_legacy = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_universe_snapshot_v2'"
        ).fetchone()
        if has_legacy:
            assert conn.execute("SELECT COUNT(*) FROM market_universe_snapshot_v2").fetchone()[0] == 0
    finally:
        conn.close()

    res1 = refresh_domain_snapshots("ai_server", lookback_days=10, store_path=market_db)
    assert res1["status"] == "succeeded"
    assert res1["llm_calls"] == 0
    assert res1["universe_snapshot_id"] == QDC_NATIVE_UNIVERSE_SNAPSHOT_ID
    assert res1["scope_status"] == QDC_NATIVE_SCOPE_STATUS
    assert len(res1["trade_dates"]) == 10
    assert res1["theme_score_count"] == res1["node_count"] * 10
    assert res1["theme_stage_count"] == res1["node_count"] * 10
    assert res1["stage_ready_count"] > 0  # exited warmup across 10 trading days (>= 7 calendar days)
    assert res1["chain_opportunity_count"] == res1["node_count"] * 10

    def _counts() -> tuple[int, int, int]:
        c = get_conn()
        try:
            return (
                c.execute("SELECT COUNT(*) FROM theme_score_snapshot_v2").fetchone()[0],
                c.execute("SELECT COUNT(*) FROM theme_stage_snapshot_v2").fetchone()[0],
                c.execute("SELECT COUNT(*) FROM chain_opportunity_snapshot_v2").fetchone()[0],
            )
        finally:
            c.close()

    counts_1 = _counts()
    # Second identical run must be 100% idempotent with zero duplicate rows
    res2 = refresh_domain_snapshots("ai_server", lookback_days=10, store_path=market_db)
    assert res2["status"] == "succeeded"
    assert _counts() == counts_1

    # Plan A read-back without passing universe_snapshot_id
    nodes, _ = domain_context("ai_server")
    first_node_id = str(nodes[0]["node_id"])

    score_hist = list_theme_score_snapshots("ai_server", first_node_id, universe_snapshot_id=None)
    assert score_hist["universe_snapshot_id"] == QDC_NATIVE_UNIVERSE_SNAPSHOT_ID
    assert score_hist["scope_status"] == QDC_NATIVE_SCOPE_STATUS
    assert score_hist["snapshot_count"] == 10

    stage_hist = list_theme_stage_snapshots("ai_server", first_node_id, universe_snapshot_id=None)
    assert stage_hist["universe_snapshot_id"] == QDC_NATIVE_UNIVERSE_SNAPSHOT_ID
    assert stage_hist["scope_status"] == QDC_NATIVE_SCOPE_STATUS
    assert stage_hist["snapshot_count"] == 10
    assert stage_hist["latest"]["source_quality"]["quality_state"] != "warmup"

    opp_hist = list_chain_opportunity_snapshots("ai_server", first_node_id, universe_snapshot_id=None)
    assert opp_hist["universe_snapshot_id"] == QDC_NATIVE_UNIVERSE_SNAPSHOT_ID
    assert opp_hist["scope_status"] == QDC_NATIVE_SCOPE_STATUS
    assert opp_hist["snapshot_count"] == 10


def test_eod_update_includes_domain_snapshots_zero_llm(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_db = tmp_path / "app_eod.sqlite"
    sample_codes = _sample_ai_server_codes(limit=3)
    market_db = _build_isolated_market_db(tmp_path, sample_codes=sample_codes, num_days=5)

    monkeypatch.setenv("SERENDIPITY_V2_DB_PATH", str(app_db))
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(market_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB_PATH", str(market_db))
    init_db()

    monkeypatch.setattr(
        "app.platform_data.eod_update.run_qdc_platform_sync",
        lambda cfg: {
            "status": "succeeded",
            "domains_requested": ["stock_daily"],
            "failed_domains": [],
            "total_inserted": 0,
            "total_revised": 0,
            "total_unchanged": 10,
            "elapsed_seconds": 0.01,
        },
    )
    monkeypatch.setattr(
        "app.platform_data.eod_update.get_qdc_watermarks_overview",
        lambda store_path=None: {
            "configured": True,
            "store_exists": True,
            "writes_performed": False,
            "latest_trade_day": "2026-10-07",
            "ready_count": 9,
            "domain_count": 9,
            "paused_count": 0,
            "total_row_count": 100,
            "domain_list": [],
        },
    )

    out = run_qdc_eod_update(
        {
            "qdc_eod": {
                "store_path": str(market_db),
                "include_news_import": False,
                "include_brief_check": False,
                "include_domain_snapshots": True,
                "include_cockpit_sync": False,
            }
        }
    )
    assert out["llm_calls"] == 0
    step = out["steps"]["domain_snapshots"]
    assert step["llm_calls"] == 0
    assert step["status"] == "succeeded"
    assert step["universe_snapshot_id"] == QDC_NATIVE_UNIVERSE_SNAPSHOT_ID
    assert step["theme_score_count"] > 0


def test_g1_chain_heatmap_catalog_panorama_editor_and_seed_stocks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_db = tmp_path / "app_g1.sqlite"
    sample_codes = _sample_ai_server_codes(limit=4)
    market_db = _build_isolated_market_db(tmp_path, sample_codes=sample_codes, num_days=24)

    monkeypatch.setenv("SERENDIPITY_V2_DB_PATH", str(app_db))
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(market_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB_PATH", str(market_db))
    init_db()

    # Seed isolated object graph + binding + profile + card + network + recent news
    from app.object_graph.service import is_structural_group

    nodes, cfg_hash = domain_context("ai_server")
    bound_node = next(
        n
        for n in nodes
        if any(c in sample_codes for c in (n.get("a_share_tickers") or []))
        and not is_structural_group((n.get("raw_node") or {}).get("object_identity"))
    )
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    obj1_id = "obj_gpu_chip_test"
    obj2_id = "obj_server_oem_test"
    profile1_content = {
        "identity": {
            "object_id": obj1_id,
            "kind": "product_technology",
            "name": "AI训练芯片",
            "definition": "用于大模型训练的高算力加速芯片",
            "identity": {"code6": sample_codes[0]},
            "aliases": ["GPU芯片"],
            "evidence": ["test"],
        },
        "claims": [{"claim_id": "c1", "aspect": "supply", "stance": "affirmed", "text": "供给偏紧"}],
        "sources": [{"source_id": "s1", "source_kind": "test", "active": True}],
    }
    profile2_content = {
        "identity": {
            "object_id": obj2_id,
            "kind": "industry_segment",
            "name": "AI服务器整机",
            "definition": "面向数据中心的AI服务器制造环节",
            "identity": {},
            "aliases": ["算力整机"],
            "evidence": ["test"],
        },
        "claims": [{"claim_id": "c2", "aspect": "demand", "stance": "affirmed", "text": "算力需求高增"}],
        "sources": [{"source_id": "s2", "source_kind": "test", "active": True}],
    }
    p1_hash = digest(profile1_content)
    p2_hash = digest(profile2_content)
    network_payload = {
        "graph": {
            "profiles": [{"id": obj1_id, "terminal": False}, {"id": obj2_id, "terminal": False}],
            "edges": [
                {
                    "id": "edge_1_2",
                    "source": obj1_id,
                    "target": obj2_id,
                    "kind": "horizontal",
                    "mechanism": "芯片放量带动服务器出货",
                    "condition": "机柜功耗与液冷配套同步到位",
                    "evidence_refs": [
                        {"object_id": obj1_id, "claim_id": "c1"},
                        {"object_id": obj2_id, "claim_id": "c2"},
                    ],
                }
            ],
        },
        "profile_versions": {
            obj1_id: {"version": 1, "profile_hash": p1_hash},
            obj2_id: {"version": 1, "profile_hash": p2_hash},
        },
        "bindings": [],
    }
    net_id = digest(network_payload)

    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO standard_object_v2
            (object_id, kind, name, definition, identity_hash, identity_json, aliases_json, evidence_json, created_at, updated_at)
            VALUES (?, 'product_technology', 'AI训练芯片', '用于大模型训练的高算力加速芯片', 'ih_1', ?, '["GPU芯片"]', '["test"]', ?, ?)
            """,
            (obj1_id, json.dumps({"code6": sample_codes[0]}), now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT INTO standard_object_v2
            (object_id, kind, name, definition, identity_hash, identity_json, aliases_json, evidence_json, created_at, updated_at)
            VALUES (?, 'industry_segment', 'AI服务器整机', '面向数据中心的AI服务器制造环节', 'ih_2', '{}', '["算力整机"]', '["test"]', ?, ?)
            """,
            (obj2_id, now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT INTO domain_node_binding_v2
            (binding_id, domain_id, node_id, object_id, config_hash, research_profile_json, reason, evidence_json, created_at)
            VALUES ('bind_1', 'ai_server', ?, ?, ?, '{"focus":"supply"}', 'core_node', '[]', ?)
            """,
            (bound_node["node_id"], obj1_id, cfg_hash, now_iso),
        )
        conn.execute(
            "INSERT INTO object_profile_snapshot_v2 (object_id, version, profile_hash, content_json, created_at) VALUES (?, 1, ?, ?, ?)",
            (obj1_id, p1_hash, json.dumps(profile1_content, ensure_ascii=False), now_iso),
        )
        conn.execute(
            "INSERT INTO object_profile_snapshot_v2 (object_id, version, profile_hash, content_json, created_at) VALUES (?, 1, ?, ?, ?)",
            (obj2_id, p2_hash, json.dumps(profile2_content, ensure_ascii=False), now_iso),
        )
        conn.execute(
            """
            INSERT INTO object_navigation_card_v2
            (card_key, object_id, profile_version, content_hash, contract_version, status, owner, claimed_at, raw_answer)
            VALUES ('card_1', ?, 1, 'ch_1', 'v1', 'succeeded', 'test', ?, ?)
            """,
            (obj1_id, now_iso, json.dumps({"summary": "AI训练芯片核心供给紧缺简卡"}, ensure_ascii=False)),
        )
        conn.execute(
            "INSERT INTO matching_network_snapshot_v2 (network_id, payload_json, created_at) VALUES (?, ?, ?)",
            (net_id, json.dumps(network_payload, ensure_ascii=False), now_iso),
        )
        conn.execute(
            """
            INSERT INTO news_policy_raw_v2
            (news_id, published_at, event_date, title, summary, content, source, source_id, fetched_at)
            VALUES ('news_1', ?, ?, 'AI芯片产能扩张加速', '头部厂商上调资本开支', '正文', 'cls', 'cls', ?)
            """,
            (now_iso, now_iso[:10], now_iso),
        )
        conn.execute(
            """
            INSERT INTO news_navigation_job_v2
            (job_id, news_id, run_key, source_hash, packet_json, packet_hash, bindings_json, bindings_hash,
             contract_version, prompt, created_at, status)
            VALUES ('job_1', 'news_1', 'rk1', 'sh1', '{}', 'ph1', '[]', 'bh1', 'v1', 'p', 1.0, 'succeeded')
            """
        )
        conn.execute(
            "INSERT INTO news_navigation_pair_v2 (news_id, object_id, job_id, label) VALUES ('news_1', ?, 'job_1', 'direct')",
            (obj1_id,),
        )
        conn.commit()
    finally:
        conn.close()

    # 1. Chain market heatmap
    heatmap = get_domain_chain_market_heatmap("ai_server", store_path=market_db)
    assert heatmap["llm_calls"] == 0
    assert heatmap["config_hash"] == cfg_hash
    assert len(heatmap["layers"]) >= 2
    bound_hm_node = next(n for n in heatmap["nodes"] if n["node_id"] == bound_node["node_id"])
    assert bound_hm_node["object_id"] == obj1_id
    assert bound_hm_node["valid_count"] >= 1
    assert bound_hm_node["pct_1d_median"] is not None
    assert bound_hm_node["pct_5d_median"] is not None
    assert bound_hm_node["pct_20d_median"] is not None
    assert len(bound_hm_node["top_leaders"]) <= 3
    # Uncovered nodes must honestly report None (never 0-filled)
    uncovered = [n for n in heatmap["nodes"] if n["valid_count"] == 0 and n["mapped_count"] > 0]
    if uncovered:
        assert uncovered[0]["pct_1d_median"] is None
        assert uncovered[0]["main_net_1d_yuan"] is None

    # 2. Global object catalog & panorama
    catalog = list_object_catalog(kind="product_technology", domain_id="ai_server", q="GPU", has_recent_news=True)
    assert catalog["llm_calls"] == 0
    assert catalog["total"] == 1
    item = catalog["items"][0]
    assert item["object_id"] == obj1_id
    assert item["relation_degree"] == 1
    assert item["recent_news_7d_count"] == 1
    assert "AI训练芯片" in item["card_summary"]

    pano = get_object_panorama(obj1_id, store_path=market_db)
    assert pano["llm_calls"] == 0
    assert pano["profile"]["version"] == 1
    assert pano["card"]["summary"] == "AI训练芯片核心供给紧缺简卡"
    assert len(pano["bindings"]) == 1
    assert len(pano["relations"]["downstream"]) == 1
    assert pano["relations"]["downstream"][0]["object_id"] == obj2_id
    assert pano["relations"]["downstream"][0]["mechanism"] == "芯片放量带动服务器出货"
    assert len(pano["associated_stocks"]) >= 1
    assert pano["associated_stocks"][0]["latest_close"] is not None
    assert len(pano["recent_news"]) == 1

    # 3. Config raw + structured diff + Eastmoney seed stocks
    raw_cfg = get_domain_config_raw("ai_server")
    assert raw_cfg["llm_calls"] == 0
    assert raw_cfg["config_hash"] == cfg_hash
    assert len(raw_cfg["layers"]) >= 2

    draft_chain = json.loads(raw_cfg["chain_json"])
    draft_chain["layers"][-1]["nodes"].append(
        {
            "id": "new_test_node_g1",
            "name": "新增测试细分环节",
            "parent": draft_chain["layers"][1]["nodes"][0]["id"],
            "mapping_scope": "a_share",
            "stocks": {"a_share": ["测试股1"]},
            "a_share_tickers": [sample_codes[0]],
        }
    )
    diff = diff_domain_config_draft("ai_server", raw_cfg["domain_yaml"], json.dumps(draft_chain, ensure_ascii=False))
    assert diff["llm_calls"] == 0
    assert diff["is_new_domain"] is False
    assert diff["summary"]["nodes_added_count"] == 1
    assert diff["summary"]["reusable_bindings_count"] == 1
    assert diff["summary"]["incremental_objects_needed_count"] >= 1

    seeds = get_eastmoney_seed_stocks(["BK0475"], store_path=market_db)
    assert seeds["llm_calls"] == 0
    assert seeds["expected_member_count"] is None
    assert seeds["member_ranking_ready"] is False
    assert seeds["stock_count"] == 2
    assert seeds["stocks"][0]["latest_close"] is not None
    assert seeds["stocks"][0]["pct_1d"] is not None
    with pytest.raises(ValueError):
        get_eastmoney_seed_stocks(["BK0001", "BK0002", "BK0003", "BK0004"], store_path=market_db)


def test_active_route_counts_and_sealed_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", "0")
    app = create_app()
    v2_routes = [
        r for r in app.routes
        if getattr(r, "path", "").startswith("/api/v2")
    ]
    assert len(domains_router.routes) == 24
    assert len(object_graph_router.routes) == 26
    assert len(v2_routes) == 388
    assert not any("/research-lab" in getattr(r, "path", "") for r in v2_routes)


def test_domain_wizard_chat_thinking_budget_and_boundary_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.domains import wizard as wizard_mod
    from app.object_graph.creation import IDENTITY_GENERATION_RULES

    captured_tasks: list[Any] = []

    class _DummyTask:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs

    class _DummyRouter:
        def run_task(self, task: _DummyTask) -> dict[str, Any]:
            captured_tasks.append(task.kwargs)
            return {
                "status": "success",
                "content": "我们可以先把商业航天的边界限定在运载火箭、卫星制造与地面测控。",
                "model": "deepseek-flash",
                "key_slot": "deepseek_flash",
                "selection_reason": "preferred_slot",
            }

    monkeypatch.setattr(
        wizard_mod,
        "load_shared_router",
        lambda: (_DummyTask, lambda: _DummyRouter(), lambda cat: cat),
    )

    # 1. Pure boundary discussion should NOT prepend IDENTITY_GENERATION_RULES and MUST use 32768 max_tokens
    res_discuss = wizard_mod.run_domain_wizard_chat("我想研究商业航天，先讨论一下研究边界和子行业")
    assert res_discuss["ok"] is True
    assert captured_tasks[-1]["max_tokens"] == 32768
    assert not any(
        IDENTITY_GENERATION_RULES in str(m.get("content") or "")
        for m in captured_tasks[-1]["messages"]
    )

    # 2. Explicit draft generation request MUST include IDENTITY_GENERATION_RULES and 32768 max_tokens
    res_gen = wizard_mod.run_domain_wizard_chat("请帮我生成完整配置草稿")
    assert res_gen["ok"] is True
    assert captured_tasks[-1]["max_tokens"] == 32768
    assert any(
        IDENTITY_GENERATION_RULES in str(m.get("content") or "")
        for m in captured_tasks[-1]["messages"]
    )


def test_domain_object_graph_complete_auto_refreshes_qdc_snapshots_zero_llm(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.object_graph import workflow as og_workflow
    from app.scheduler.legacy_tasks import _run_domain_object_graph_complete

    app_db = tmp_path / "app_auto_snap.sqlite"
    sample_codes = _sample_ai_server_codes(limit=4)
    market_db = _build_isolated_market_db(tmp_path, sample_codes=sample_codes, num_days=10)

    monkeypatch.setenv("SERENDIPITY_V2_DB_PATH", str(app_db))
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(market_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB_PATH", str(market_db))
    init_db()

    # 1. Partial graph completion MUST NOT trigger QDC snapshot refresh
    monkeypatch.setattr(
        og_workflow,
        "complete_domain_graph",
        lambda domain_id, expected_config_hash=None: {
            "status": "partial",
            "domain_id": domain_id,
            "llm_calls": 0,
            "diagnostics": [{"stage": "relations", "code": "account_unavailable"}],
        },
    )
    partial_res = _run_domain_object_graph_complete(
        {"theme_domain_ids": ["ai_server"], "object_identity_config_hash": "hash-pin"}
    )
    assert partial_res["status"] == "partial"
    assert "qdc_snapshot_refresh" not in partial_res

    # 2. Passed graph completion MUST auto-run 0-LLM QDC snapshot refresh so theme_hot & bottleneck_runtime become ready
    monkeypatch.setattr(
        og_workflow,
        "complete_domain_graph",
        lambda domain_id, expected_config_hash=None: {
            "status": "passed",
            "domain_id": domain_id,
            "network_id": "net-test-1",
            "llm_calls": 0,
        },
    )
    passed_res = _run_domain_object_graph_complete(
        {"theme_domain_ids": ["ai_server"], "object_identity_config_hash": "hash-pin"}
    )
    assert passed_res["status"] == "passed"
    assert passed_res["network_id"] == "net-test-1"
    snap = passed_res["qdc_snapshot_refresh"]
    assert snap["status"] == "succeeded"
    assert snap["llm_calls"] == 0
    assert snap["days_refreshed"] == 10
    assert snap["theme_score_count"] > 0
    assert snap["chain_opportunity_count"] > 0

    conn = get_conn()
    try:
        assert conn.execute(
            "SELECT COUNT(*) FROM theme_score_snapshot_v2 WHERE domain_id='ai_server'"
        ).fetchone()[0] > 0
        assert conn.execute(
            "SELECT COUNT(*) FROM chain_opportunity_snapshot_v2 WHERE domain_id='ai_server'"
        ).fetchone()[0] > 0
    finally:
        conn.close()
