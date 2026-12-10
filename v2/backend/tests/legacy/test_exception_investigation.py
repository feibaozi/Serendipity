from __future__ import annotations

from pathlib import Path

from app.data_history import exception_investigation
from app.data_history.exceptions import get_exception_case, upsert_source_no_observation_case
from app.db import connection
from app.db.connection import get_conn, init_db


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "investigation.db")


def _case() -> dict:
    return upsert_source_no_observation_case(
        object_type="stock_financial",
        object_key="002731",
        affected_periods=["2026-06-30"],
        scope={"as_of": "2026-09-07"},
    )


def test_public_evidence_is_persisted_and_review_state_is_updated(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    case = _case()

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "announcements": [
                    {
                        "announcementId": "a-1",
                        "announcementTitle": "2025年年度报告",
                        "announcementTime": "2026-04-20",
                        "adjunctUrl": "a-1.PDF",
                        "secName": "示例公司",
                    }
                ]
            }

    monkeypatch.setattr(exception_investigation.requests, "post", lambda *args, **kwargs: FakeResponse())
    monkeypatch.setattr(
        exception_investigation,
        "_review_with_llm",
        lambda current, source: {
            "status": "reviewed",
            "classification": "source_absence_explained",
            "next_action": "confirmed",
            "confidence": 0.82,
            "rationale": "官方公告已找到，源端缺口需要进一步核对。",
            "run_id": 17,
            "payload_hash": "hash-1",
        },
    )

    result = exception_investigation.investigate_exception_case(case["case_id"])

    assert result["review"]["status"] == "reviewed"
    assert result["case"]["resolution_state"] == "confirmed"
    assert result["case"]["evidence_ids"]
    assert result["case"]["llm_run_id"] == "17"
    init_db()
    conn = get_conn()
    try:
        count = conn.execute(
            "SELECT COUNT(*) AS count FROM raw_evidence_v2 WHERE evidence_type='public_exception_evidence'"
        ).fetchone()["count"]
    finally:
        conn.close()
    assert count == 1


def test_public_source_failure_goes_to_manual_review_without_fact_write(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    case = _case()

    def fail(*args, **kwargs):
        raise exception_investigation.requests.RequestException("CNINFO unavailable")

    monkeypatch.setattr(exception_investigation.requests, "post", fail)
    result = exception_investigation.investigate_exception_case(case["case_id"])

    assert result["review"]["status"] == "manual_review"
    assert result["source"]["reason"] == "public_source_unavailable"
    assert result["case"]["resolution_state"] == "manual_review"
    assert result["case"]["evidence_ids"] == []
    assert get_exception_case(case["case_id"])["availability_state"] == "not_observed"
