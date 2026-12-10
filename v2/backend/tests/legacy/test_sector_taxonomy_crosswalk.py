from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.db import connection
from app.db.connection import init_db
from app.market_universe.sector_crosswalk import (
    get_sector_taxonomy_crosswalk_overview,
    import_sector_taxonomy_crosswalk,
    list_sector_taxonomy_crosswalk,
    validate_sector_taxonomy_crosswalk,
)


def _record() -> dict[str, object]:
    return {
        "from_source_id": "tushare/ths_index",
        "from_sector_type": "industry",
        "from_sector_code": "884001.TI",
        "from_sector_name": "测试行业",
        "to_source_id": "tushare/index_member_all",
        "to_sector_type": "industry",
        "to_sector_code": "801010.SI",
        "to_sector_name": "申万农林牧渔",
        "relation_type": "partial",
        "confidence": "medium",
        "evidence": {
            "evidence_ref": "manual-review/test-001",
            "review_note": "仅用于页面导航，不代表分类等价",
        },
    }


def test_crosswalk_requires_evidence_and_rejects_concepts():
    missing_evidence = dict(_record())
    missing_evidence.pop("evidence")
    concept = dict(_record(), from_sector_type="concept")

    report = validate_sector_taxonomy_crosswalk([missing_evidence, concept])

    assert report["status"] == "blocked"
    assert report["valid_count"] == 0
    assert report["invalid_count"] == 2


def test_crosswalk_is_persisted_as_display_only(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "crosswalk.db")
    init_db()

    report = import_sector_taxonomy_crosswalk([_record()], dry_run=False)

    assert report["status"] == "passed"
    assert report["writes_performed"] is True
    assert report["written_count"] == 1

    overview = get_sector_taxonomy_crosswalk_overview()
    assert overview["stored_count"] == 1
    assert overview["evidence_complete_count"] == 1
    assert overview["display_only_count"] == 1
    assert overview["strict_eligible_count"] == 0
    assert overview["display_only"] is True
    assert overview["crosswalks"][0]["strict_eligible"] is False
    assert overview["crosswalks"][0]["from_taxonomy"] == "ths"
    assert overview["crosswalks"][0]["to_taxonomy"] == "shenwan"
    assert list_sector_taxonomy_crosswalk(from_sector_code="884001.TI")[0]["relation_type"] == "partial"


def test_crosswalk_api_returns_source_contract_when_empty(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "crosswalk-api.db")
    init_db()

    response = TestClient(app).get("/api/v2/universe/sectors/crosswalk")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["stored_count"] == 0
    assert payload["data"]["evidence_complete_count"] == 0
    assert payload["data"]["display_only_count"] == 0
    assert {item["taxonomy"] for item in payload["data"]["source_contract"]} == {"shenwan", "ths"}
