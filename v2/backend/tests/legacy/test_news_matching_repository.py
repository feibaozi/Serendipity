import json

import pytest

from app.data_history.news import upsert_news_records
from app.db import connection
from app.news_policy import matching_repository
from app.news_policy.matching_repository import claim_match, complete_scope, get_match, record_match


@pytest.fixture
def article(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "matching.db")
    return upsert_news_records(
        [{"title": "Retained article", "published_at": "2026-09-01T09:00:00+08:00",
          "content": "Evidence", "url": "https://example.test/matching"}],
        source_id="fixture/news", fetched_at="2026-09-01T10:00:00+08:00",
    )["news_ids"][0]


def _record(news_id, target_id="solar_pv", **changes):
    values = dict(news_id=news_id, target_type="domain", target_id=target_id,
                  input_hash="original", text_level="summary", model="fixture",
                  prompt_version="v1", schema_version="v1", match_result="no_relation",
                  decided_at="2026-09-01T11:00:00+08:00")
    values.update(changes)
    return record_match(**values)


def test_successful_negative_decision_is_frozen_across_dates_and_models(article):
    first = _record(article)
    again = _record(article, input_hash="changed", model="other", prompt_version="v2",
                    match_result="insufficient_text", decided_at="2026-09-02T11:00:00+08:00")
    assert first == again
    assert again["attempt_count"] == 1


def test_failure_can_succeed_and_later_failure_cannot_override_success(article):
    failed = _record(article, match_result=None, decided_at=None, error="provider unavailable")
    assert failed["processing_status"] == "failed"
    succeeded = _record(article)
    assert succeeded["attempt_count"] == 2
    again = _record(article, match_result=None, decided_at=None, error="later error")
    assert again == succeeded


def test_new_target_does_not_replace_existing_decision(article):
    first = _record(article)
    _record(article, target_id="ai_hardware")
    assert get_match(article, "domain", "solar_pv") == {key: value for key, value in first.items() if key != "auto_confirmed"}
    assert get_match(article, "domain", "ai_hardware")["processing_status"] == "succeeded"


def test_scope_rejects_missing_or_failed_targets_and_accepts_complete_set(article):
    _record(article)
    targets = [("domain", "solar_pv"), ("domain", "ai_hardware")]
    kwargs = dict(news_id=article, scope_id="domains", targets=targets,
                  screening_method="explicit_object_decisions", screening_version="v1")
    with pytest.raises(ValueError, match="without a successful"):
        complete_scope(**kwargs)
    _record(article, target_id="ai_hardware", match_result=None, decided_at=None, error="timeout")
    with pytest.raises(ValueError, match="without a successful"):
        complete_scope(**kwargs)
    _record(article, target_id="ai_hardware")
    completed = complete_scope(**kwargs)
    assert completed["screening_status"] == "completed"
    assert len(json.loads(completed["covered_target_ids_json"])) == 2
    expanded = targets + [("domain", "new_domain")]
    with pytest.raises(ValueError, match="without a successful"):
        complete_scope(**{**kwargs, "targets": expanded})


@pytest.mark.parametrize("changes", [
    {"match_result": None}, {"match_result": "invalid"},
    {"decided_at": "2026-09-01T10:00:00"}, {"target_type": "unknown"},
    {"input_hash": ""}, {"relation_id": "unrelated"},
    {"match_result": "direct", "relation_id": None},
])
def test_invalid_decision_does_not_become_coverage(article, changes):
    with pytest.raises(ValueError):
        _record(article, **changes)
    assert get_match(article, "domain", "solar_pv") is None


def test_insufficient_text_is_a_frozen_judgment_not_a_provider_failure(article):
    first = _record(article, match_result="insufficient_text")
    assert first["processing_status"] == "succeeded"
    assert _record(article) == first


def _claim(news_id, owner="worker-a", target_id="solar_pv"):
    return claim_match(news_id=news_id, target_type="domain", target_id=target_id,
                       owner=owner, input_hash="payload", text_level="summary",
                       prompt_version="v1", schema_version="v1")


def test_claim_blocks_second_worker_and_commit_counts_one_attempt(article):
    first = _claim(article)
    assert first["claimed"] and first["match"]["processing_status"] == "running"
    assert _claim(article, "worker-b")["reason"] == "in_progress"
    with pytest.raises(ValueError, match="no longer owned"):
        _record(article, claim_owner="worker-b")
    saved = _record(article, claim_owner="worker-a")
    assert saved["attempt_count"] == 1
    assert _claim(article, "worker-b")["reason"] == "already_succeeded"


def test_expired_claim_is_recovered_and_previous_worker_cannot_commit(article, monkeypatch):
    from datetime import datetime, timedelta, timezone

    clock = datetime(2026, 10, 7, 10, tzinfo=timezone.utc)
    monkeypatch.setattr(matching_repository, "_now", lambda: clock)
    _claim(article)
    clock += timedelta(seconds=matching_repository.CLAIM_LEASE_SECONDS)
    recovered = _claim(article, "worker-b")
    assert recovered["claimed"] and recovered["match"]["attempt_count"] == 2
    with pytest.raises(ValueError, match="no longer owned"):
        _record(article, claim_owner="worker-a")
    assert _record(article, claim_owner="worker-b")["attempt_count"] == 2


def test_failed_owned_attempt_can_retry_but_only_three_claims(article):
    for number in range(3):
        owner = f"worker-{number}"
        assert _claim(article, owner)["claimed"]
        saved = _record(article, claim_owner=owner, match_result=None, decided_at=None, error="timeout")
        assert saved["attempt_count"] == number + 1
    assert _claim(article, "worker-next")["reason"] == "retry_exhausted"


def test_direct_import_does_not_overwrite_running_claim(article):
    first = _claim(article)["match"]
    with pytest.raises(ValueError, match="requires its owner"):
        _record(article)
    assert get_match(article, "domain", "solar_pv") == first


def test_different_objects_can_be_claimed_independently(article):
    assert _claim(article)["claimed"]
    assert _claim(article, "worker-b", target_id="other")["claimed"]


def test_atomic_claim_serializes_real_threaded_workers(article, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    # Initialize once before racing, so the test exercises reservation SQL,
    # not repeated schema bootstrap.
    monkeypatch.setattr(matching_repository, "init_db", lambda: None)
    barrier = Barrier(2)

    def request(owner):
        barrier.wait(timeout=5)
        return _claim(article, owner)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(request, owner) for owner in ("a", "b")]
        results = [future.result(timeout=10) for future in futures]
    assert sum(result["claimed"] for result in results) == 1
    assert get_match(article, "domain", "solar_pv")["attempt_count"] == 1


def test_three_interrupted_workers_are_failed_not_permanently_running(article, monkeypatch):
    from datetime import datetime, timedelta, timezone

    clock = datetime(2026, 10, 7, 10, tzinfo=timezone.utc)
    monkeypatch.setattr(matching_repository, "_now", lambda: clock)
    for number in range(3):
        assert _claim(article, f"worker-{number}")["claimed"]
        clock += timedelta(seconds=matching_repository.CLAIM_LEASE_SECONDS)
    result = _claim(article, "next-worker")
    assert result["reason"] == "retry_exhausted"
    assert result["match"]["processing_status"] == "failed"
    assert result["match"]["last_error"] == "interrupted_worker_retry_exhausted"
    assert result["match"]["attempt_count"] == 3
    assert result["changed"] is True
    assert _claim(article, "next-worker")["changed"] is False
