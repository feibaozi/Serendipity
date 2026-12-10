from __future__ import annotations

import json
from pathlib import Path

from app.db import connection
from app.db.connection import get_conn, init_db
from app.market_discovery.candidate_chain_builder import build_candidate_chain
from app.market_discovery.candidate_validation import validate_candidate_payload
from app.market_discovery.candidates import calculate_joint_candidate_draft, create_candidate_from_snapshot
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID
from app.market_discovery.snapshots import get_sector_anomaly_snapshot, persist_sector_anomaly_snapshot


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "candidate-chain.db")
    init_db()


def _insert_source_facts() -> None:
    conn = get_conn()
    try:
        stock_rows = [
            (f"{index:06d}", f"测试公司{index}", "test/master", "2026-09-01")
            for index in range(1, 21)
        ]
        conn.executemany(
            """
            INSERT INTO stock_basic_v2
                (stock_code, stock_name, source_id, fetched_at, data_version, quality_status)
            VALUES (?, ?, ?, ?, 'test', 'passed')
            """,
            stock_rows,
        )
        membership_rows = [
            ("concept:BK001", "concept", "BK001", f"{index:06d}", "2026-08-21", "test/membership", "2026-09-01")
            for index in range(1, 21)
        ]
        conn.executemany(
            """
            INSERT INTO sector_membership_v2
                (sector_id, sector_type, sector_code, stock_code, as_of_date,
                 is_member, source_id, fetched_at, data_version, quality_status)
            VALUES (?, ?, ?, ?, ?, 1, ?, ?, 'test', 'passed')
            """,
            membership_rows,
        )
        conn.commit()
    finally:
        conn.close()


def _insert_choice_membership_facts() -> None:
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO choice_sector_membership_v2
                (sector_id, sector_type, sector_code, stock_code, as_of_date,
                 is_member, source_id, source_run_id, fetched_at, data_version, quality_status, raw_json)
            VALUES (?, ?, ?, ?, ?, 1, ?, 'test-run', ?, 'test', 'verified', '{}')
            """,
            [
                (
                    "choice:concept:BK001",
                    "concept",
                    "BK001",
                    f"{index:06d}",
                    "2026-08-21",
                    CHOICE_SECTOR_SOURCE_ID,
                    "2026-09-01",
                )
                for index in range(1, 21)
            ],
        )
        conn.commit()
    finally:
        conn.close()


def test_candidate_builder_creates_standard_scaffold_with_authoritative_pairs(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _insert_source_facts()
    _insert_choice_membership_facts()

    result = build_candidate_chain(
        candidate_id="mdc-test-candidate",
        candidate_name="BK001 反向候选",
        trigger_date="2026-08-21",
        source_sectors=[{"sector_type": "concept", "sector_code": "BK001", "sector_name": "测试板块"}],
        domain_matches=[],
        related_stock_codes=[],
    )

    chain = result["proposed_chain"]
    layers = chain["layers"]
    details = [node for layer in layers if layer["layer"] >= 2 for node in layer["nodes"]]
    mapped = details[0]
    assert chain["chain_id"] == "reverse_mdc_test_candidate"
    assert chain["root_product"] == "BK001 反向候选"
    assert chain["schema_version"] == "domain_chain_v2"
    assert [len(layer["nodes"]) for layer in layers] == [1, 5, 20]
    assert all(node["mapping_scope"] == "a_share" for node in details)
    assert len(mapped["a_share_tickers"]) == 20
    assert mapped["stocks"]["a_share"][0] == "测试公司1"
    assert len(mapped["stocks"]["a_share"]) == len(mapped["a_share_tickers"])
    assert result["chain_generation"]["source_member_named_count"] == 20
    assert result["formal_readiness"]["passed"] is False
    assert "SUPPLY_DATA_COVERAGE_LOW" in result["formal_readiness"]["blocking_reasons"]


def test_candidate_builder_uses_choice_membership_when_source_is_explicit(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _insert_source_facts()
    _insert_choice_membership_facts()

    result = build_candidate_chain(
        candidate_id="mdc-choice-candidate",
        candidate_name="BK001 Choice 候选",
        trigger_date="2026-08-21",
        source_sectors=[
            {
                "sector_type": "concept",
                "sector_code": "BK001",
                "sector_name": "测试板块",
                "sector_source_id": CHOICE_SECTOR_SOURCE_ID,
            }
        ],
        domain_matches=[],
        related_stock_codes=[],
    )

    details = [node for layer in result["proposed_chain"]["layers"] if layer["layer"] >= 2 for node in layer["nodes"]]
    assert result["chain_generation"]["sector_source_id"] == CHOICE_SECTOR_SOURCE_ID
    assert result["chain_generation"]["source_member_count"] == 20
    assert result["proposed_chain"]["sector_source_id"] == CHOICE_SECTOR_SOURCE_ID
    assert result["chain_generation"]["source_refs"][0]["table"] == "choice_sector_membership_v2"
    assert details[0]["mapping_source"] == "choice_sector_membership_v2+stock_basic_v2"
    assert len(details[0]["a_share_tickers"]) == len(details[0]["stocks"]["a_share"]) == 20


def test_choice_snapshot_keeps_source_when_candidate_is_created(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _insert_source_facts()
    _insert_choice_membership_facts()
    snapshot = {
        "trade_date": "2026-08-21",
        "sector_id": "choice:concept:BK001",
        "sector_type": "concept",
        "sector_code": "BK001",
        "sector_name": "测试板块",
        "sector_source_id": CHOICE_SECTOR_SOURCE_ID,
        "profile_id": "market_confirmation",
        "anomaly_score": 72.0,
        "capital_score": 68.0,
        "cause_confidence": 65.0,
        "quality_status": "partial",
        "source_refs": [],
        "attribution": {"domain_matches": [], "evidence": [], "missing_items": []},
        "attribution_input_summary": {"target_member_count": 20},
        "future_data_used": False,
    }
    stored = persist_sector_anomaly_snapshot(
        snapshot,
        sector_id="choice:concept:BK001",
        sector_source_id=CHOICE_SECTOR_SOURCE_ID,
    )
    decoded_snapshot = get_sector_anomaly_snapshot(stored["snapshot_id"])

    result = create_candidate_from_snapshot(stored["snapshot_id"])

    assert decoded_snapshot["sector_source_id"] == CHOICE_SECTOR_SOURCE_ID
    assert result["status"] == "draft"
    assert result["sector_source_id"] == CHOICE_SECTOR_SOURCE_ID
    assert result["chain_generation"]["sector_source_id"] == CHOICE_SECTOR_SOURCE_ID
    assert result["chain_generation"]["source_refs"][0]["table"] == "choice_sector_membership_v2"


def test_candidate_builder_rejects_unsupported_sector_source(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)

    try:
        build_candidate_chain(
            candidate_id="mdc-unsupported-source",
            candidate_name="不支持来源候选",
            trigger_date="2026-08-21",
            source_sectors=[
                {
                    "sector_type": "concept",
                    "sector_code": "BK001",
                    "sector_source_id": "unknown/source",
                }
            ],
            domain_matches=[],
            related_stock_codes=[],
        )
    except ValueError as exc:
        assert str(exc) == "Unsupported sector_source_id: unknown/source"
    else:
        raise AssertionError("unsupported sector source should be rejected")


def test_joint_candidate_blocks_mixed_sector_sources(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    common = {
        "trade_date": "2026-08-21",
        "profile_id": "market_confirmation",
        "universe_snapshot_id": "market_all_v1",
        "anomaly_score": 72.0,
        "capital_score": 68.0,
        "cause_confidence": 65.0,
        "quality_status": "partial",
        "components": {
            "attribution": {"domain_matches": [], "evidence": [], "missing_items": []},
            "attribution_input_summary": {"target_member_count": 0},
        },
        "future_data_used": False,
    }
    snapshots = [
        {
            **common,
            "snapshot_id": "snapshot-choice",
            "sector_id": "choice:concept:BK001",
            "sector_type": "concept",
            "sector_code": "BK001",
            "sector_name": "Choice 板块",
            "sector_source_id": CHOICE_SECTOR_SOURCE_ID,
        },
        {
            **common,
            "snapshot_id": "snapshot-legacy",
            "sector_id": "legacy:concept:BK002",
            "sector_type": "concept",
            "sector_code": "BK002",
            "sector_name": "旧口径板块",
        },
    ]

    result = calculate_joint_candidate_draft(snapshots)

    assert result["status"] == "blocked"
    assert "source_snapshot_sector_source_mismatch" in result["blocking_reasons"]


def test_candidate_generation_persists_chain_and_never_emits_free_form_mapping_scope(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    snapshot = {
        "trade_date": "2026-08-21",
        "sector_id": "sector-1",
        "sector_type": "concept",
        "sector_code": "BK001",
        "sector_name": "测试板块",
        "profile_id": "market_confirmation",
        "anomaly_score": 72.0,
        "capital_score": 68.0,
        "cause_confidence": 65.0,
        "quality_status": "partial",
        "source_refs": [],
        "attribution": {"domain_matches": [], "evidence": [], "missing_items": []},
        "attribution_input_summary": {"target_member_count": 20},
        "future_data_used": False,
    }
    stored = persist_sector_anomaly_snapshot(snapshot, sector_id="sector-1")
    result = create_candidate_from_snapshot(stored["snapshot_id"])
    candidate = result["candidate"]
    details = [node for layer in candidate["proposed_chain"]["layers"] if layer["layer"] >= 2 for node in layer["nodes"]]

    assert result["status"] == "draft"
    assert candidate["proposed_chain"]["layers"]
    assert all(node["mapping_scope"] in {"a_share", "overseas_reference", "non_a_share_reference"} for node in details)
    validation = validate_candidate_payload(result, candidate)
    assert validation["status"] == "passed"
    assert json.dumps(candidate, ensure_ascii=False).find("industry:") == -1


def test_candidate_validation_rejects_query_text_as_mapping_scope(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    snapshot = {
        "trade_date": "2026-08-21",
        "sector_id": "sector-2",
        "sector_type": "industry",
        "sector_code": "881175.TI",
        "sector_name": "测试行业",
        "profile_id": "market_confirmation",
        "anomaly_score": 72.0,
        "capital_score": 68.0,
        "cause_confidence": 65.0,
        "quality_status": "partial",
        "source_refs": [],
        "attribution": {"domain_matches": [], "evidence": [], "missing_items": []},
        "attribution_input_summary": {"target_member_count": 0},
        "future_data_used": False,
    }
    stored = persist_sector_anomaly_snapshot(snapshot, sector_id="sector-2")
    result = create_candidate_from_snapshot(stored["snapshot_id"])
    malformed = json.loads(json.dumps(result["candidate"], ensure_ascii=False))
    details = [node for layer in malformed["proposed_chain"]["layers"] if layer["layer"] >= 2 for node in layer["nodes"]]
    details[0]["mapping_scope"] = "industry:881175.TI member stocks"

    validation = validate_candidate_payload(result, malformed)

    assert validation["status"] == "blocked"
    assert any(item["code"] == "mapping_scope_invalid" for item in validation["errors"])
