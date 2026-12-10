import json
import sqlite3
from pathlib import Path
import pytest

from app.data_history import news_lifecycle
from app.data_history.news import list_news_records, upsert_news_records
from app.data_history.news_archive import archive_news_records, list_news_archive_index, read_archived_news
from app.db import connection
from app.evidence.repository import create_evidence_relation, upsert_raw_evidence
from app.news_policy.matching_repository import claim_match, record_match


SCOPES = {
    "domain:solar_pv": [{"target_type": "domain", "target_id": "solar_pv"}],
    "market": [{"target_type": "market", "target_id": "CN_A_SHARE"}],
}


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    from app.domains import catalog
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "news-lifecycle.db")
    monkeypatch.setattr(catalog, 'get_project_root', lambda: tmp_path)
    config = tmp_path / 'config/domains/solar_pv.yaml'
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps({'domain': {'id': 'solar_pv', 'name': 'Fixture solar'},
                                 'chains': []}), encoding='utf-8')
    monkeypatch.setattr("app.news_policy.matching_queue.load_matching_scopes", lambda **_: SCOPES)
    monkeypatch.setattr(news_lifecycle, 'load_required_driver_ids', lambda _: [])


def _decision(news_id, target_type, target_id, *, result="no_relation", error=None, decided_at="2026-09-11T00:00:00+00:00"):
    return record_match(
        news_id=news_id, target_type=target_type, target_id=target_id, input_hash="fixture-input",
        text_level="summary", model="fixture", prompt_version="news_object_match_v1",
        schema_version="news_object_match_schema_v1", error=error,
        match_result=None if error else result, decided_at=None if error else decided_at,
    )


def _complete_negative(news_id):
    for objects in SCOPES.values():
        for obj in objects:
            _decision(news_id, obj["target_type"], obj["target_id"])


def _news(title: str, url: str) -> dict:
    return {
        "published_at": "2026-09-01T09:00:00+08:00",
        "event_date": "2026-08-31",
        "title": title,
        "summary": f"{title} 摘要",
        "content": f"{title} 正文内容",
        "url": url,
        "source": "fixture",
    }


def _candidate_relation(news_id: str, article: dict) -> str:
    evidence_id = upsert_raw_evidence(
        evidence_type="news_policy_article",
        source_id="fixture/news",
        title=article["title"],
        summary=article["summary"],
        published_at=article["published_at"],
        url=article["url"],
        llm_extract={"source_news_id": news_id},
    )
    conn = connection.get_conn()
    try:
        task = conn.execute(
            """
            INSERT INTO llm_task_run_v2
                (task_type, payload_hash, prompt_version, schema_version, status)
            VALUES ('news_candidate_linkage', ?, 'test_v1', 'test_v1', 'succeeded')
            """,
            (f"fixture:{news_id}",),
        )
        conn.commit()
        task_run_id = int(task.lastrowid)
    finally:
        conn.close()
    return create_evidence_relation(
        evidence_id=evidence_id,
        target_type="domain",
        target_id="solar_pv",
        relation_type="mentions",
        match_method="llm_proposal",
        matched_terms=[article["title"]],
        confidence=0.8,
        valid_from="2026-09-01",
        task_run_id=task_run_id,
    )["relation_id"]


def test_legacy_first_seen_backfill_uses_earliest_archive_once(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    connection.init_db()
    conn = connection.get_conn()
    conn.execute(
        "INSERT INTO news_policy_raw_v2(news_id, source_id, fetched_at) VALUES (?, ?, ?)",
        ("legacy-news", "fixture/news", "2026-09-12T10:00:00+08:00"),
    )
    conn.execute(
        """
        INSERT INTO news_archive_index_v2
            (archive_id, news_id, content_hash, archive_uri, archived_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        ("archive-1", "legacy-news", "hash-1", "archive.jsonl.gz", "2026-09-10T02:00:00+00:00"),
    )
    conn.commit()
    conn.close()

    connection.init_db()
    conn = connection.get_conn()
    first_seen = conn.execute(
        "SELECT first_seen_at FROM news_intake_state_v2 WHERE news_id='legacy-news'"
    ).fetchone()[0]
    conn.execute(
        "UPDATE news_archive_index_v2 SET archived_at='2026-09-09T02:00:00+00:00' "
        "WHERE archive_id='archive-1'"
    )
    conn.commit()
    conn.close()

    connection.init_db()
    conn = connection.get_conn()
    unchanged = conn.execute(
        "SELECT first_seen_at FROM news_intake_state_v2 WHERE news_id='legacy-news'"
    ).fetchone()[0]
    conn.close()

    assert first_seen == "2026-09-10T10:00:00+08:00"
    assert unchanged == first_seen


def test_lifecycle_archives_matched_but_never_deletes_without_complete_scope(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    matched_old = _news("旧已拒绝关系", "https://example.test/old")
    matched_current = _news("仍待审核关系", "https://example.test/current")
    unmatched = _news("尚未匹配", "https://example.test/unmatched")
    old_id = upsert_news_records(
        [matched_old], source_id="fixture/news", fetched_at="2026-09-01T11:00:00+08:00"
    )["news_ids"][0]
    current_id = upsert_news_records(
        [matched_current], source_id="fixture/news", fetched_at="2026-09-10T11:00:00+08:00"
    )["news_ids"][0]
    unmatched_id = upsert_news_records(
        [unmatched], source_id="fixture/news", fetched_at="2026-09-20T11:00:00+08:00"
    )["news_ids"][0]

    old_relation = _candidate_relation(old_id, matched_old)
    _candidate_relation(current_id, matched_current)
    first_archive = archive_news_records(
        news_ids=[old_id, current_id], archive_root=tmp_path / "archive"
    )
    assert first_archive["archived_count"] == 2

    conn = sqlite3.connect(tmp_path / "news-lifecycle.db")
    conn.execute(
        "UPDATE evidence_relation_v2 SET review_status='rejected' WHERE relation_id=?",
        (old_relation,),
    )
    conn.commit()
    conn.close()

    unmatched_rows = news_lifecycle.list_recent_unmatched_news_records(
        as_of="2026-09-25", source_id="fixture/news"
    )
    assert [row["news_id"] for row in unmatched_rows] == [unmatched_id]

    result = news_lifecycle.finalize_news_intake_lifecycle(
        as_of="2026-09-25",
        archive_root=tmp_path / "archive",
        cutoff_at="2026-09-25T18:00:00+08:00",
    )

    assert result["status"] == "succeeded"
    assert result["expired_count"] == 0
    assert result["cleanup_status"] == "succeeded"
    assert result["cleanup_reason"] == "all_required_channels_negative_and_no_references"
    assert list_news_records(source_id="fixture/news", limit=20)
    remaining_ids = {row["news_id"] for row in list_news_records(source_id="fixture/news", limit=20)}
    assert old_id in remaining_ids
    assert current_id in remaining_ids
    assert unmatched_id in remaining_ids
    assert len(list_news_archive_index(news_id=old_id)) == 1
    assert len(list_news_archive_index(news_id=current_id)) == 1
    archived = read_archived_news(news_id=current_id, archive_root=tmp_path / "archive")
    assert archived["status"] == "ready"
    assert archived["records"][0]["record"]["content"] == matched_current["content"]

    conn = sqlite3.connect(tmp_path / "news-lifecycle.db")
    state = conn.execute(
        "SELECT lifecycle_status, content_hash FROM news_intake_state_v2 WHERE news_id=?",
        (old_id,),
    ).fetchone()
    evidence = conn.execute(
        "SELECT title, summary, url, llm_extract_json FROM raw_evidence_v2 "
        "WHERE evidence_type='news_policy_article' AND json_extract(llm_extract_json, '$.source_news_id')=?",
        (old_id,),
    ).fetchone()
    matched_terms = conn.execute(
        "SELECT matched_terms_json FROM evidence_relation_v2 WHERE relation_id=?",
        (old_relation,),
    ).fetchone()[0]
    conn.close()

    assert state[0] == "active"
    assert evidence[0:3] == (matched_old["title"], matched_old["summary"], matched_old["url"])
    assert json.loads(evidence[3])["source_news_id"] == old_id
    assert json.loads(matched_terms) == [matched_old["title"]]

    replay = upsert_news_records(
        [matched_old], source_id="fixture/news", fetched_at="2026-09-25T12:00:00+08:00"
    )
    assert replay["expired_duplicate_count"] == 0
    assert old_id in {row["news_id"] for row in list_news_records(source_id="fixture/news", limit=20)}


def test_fourteen_days_is_not_proof_of_completed_matching(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    row = _news("14天边界", "https://example.test/retention-boundary")
    row["published_at"] = "2026-09-10T12:00:00+08:00"
    news_id = upsert_news_records(
        [row], source_id="fixture/news", fetched_at="2026-09-10T12:00:00+08:00"
    )["news_ids"][0]

    before = news_lifecycle.finalize_news_intake_lifecycle(
        as_of="2026-09-24",
        archive_root=tmp_path / "archive",
        cutoff_at="2026-09-24T11:59:59+08:00",
    )
    assert before["expired_count"] == 0

    at_boundary = news_lifecycle.finalize_news_intake_lifecycle(
        as_of="2026-09-24",
        archive_root=tmp_path / "archive",
        cutoff_at="2026-09-24T12:00:00+08:00",
    )
    assert at_boundary["expired_count"] == 0
    conn = sqlite3.connect(tmp_path / "news-lifecycle.db")
    state = conn.execute(
        "SELECT lifecycle_status, expired_at FROM news_intake_state_v2 WHERE news_id=?",
        (news_id,),
    ).fetchone()
    conn.close()
    assert state == ("active", None)


def test_complete_negative_expires_exactly_at_fourteen_days_and_stays_expired(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    article = _news("明确无关", "https://example.test/negative")
    identity = upsert_news_records([article], source_id="fixture/news",
                                  fetched_at="2026-09-10T12:00:00+08:00")["news_ids"][0]
    _complete_negative(identity)
    before = news_lifecycle.finalize_news_intake_lifecycle(
        as_of="2026-09-24", cutoff_at="2026-09-24T11:59:59+08:00", archive_root=tmp_path / "archive")
    assert before["expired_count"] == 0
    first = news_lifecycle.finalize_news_intake_lifecycle(
        as_of="2026-09-24", cutoff_at="2026-09-24T12:00:00+08:00", archive_root=tmp_path / "archive")
    assert first["expired_count"] == 1
    assert list_news_records(source_id="fixture/news") == []
    conn = connection.get_conn()
    assert conn.execute("SELECT lifecycle_status,content_hash FROM news_intake_state_v2 WHERE news_id=?",
                        (identity,)).fetchone()[0] == "expired"
    assert conn.execute("SELECT COUNT(*) FROM news_object_match_v2 WHERE news_id=?", (identity,)).fetchone()[0] == 2
    conn.close()
    second = news_lifecycle.finalize_news_intake_lifecycle(
        as_of="2026-09-25", cutoff_at="2026-09-25T12:00:00+08:00", archive_root=tmp_path / "archive")
    assert second["expired_count"] == 0
    replay = upsert_news_records([article], source_id="fixture/news", fetched_at="2026-09-25T13:00:00+08:00")
    assert replay["expired_duplicate_count"] == 1
    with pytest.raises(ValueError, match="not retained"):
        claim_match(news_id=identity, target_type="stock", target_id="600000", owner="late-worker",
                    input_hash="hash", text_level="summary", prompt_version="v1", schema_version="v1")


@pytest.mark.parametrize("state", ["missing", "failed", "insufficient_text", "running"])
def test_incomplete_or_uncertain_matching_never_expires(monkeypatch, tmp_path, state):
    _use_temp_db(monkeypatch, tmp_path)
    identity = upsert_news_records([_news(state, f"https://example.test/{state}")], source_id="fixture/news",
                                  fetched_at="2026-09-01T12:00:00+08:00")["news_ids"][0]
    _decision(identity, "domain", "solar_pv")
    if state in {"failed", "insufficient_text"}:
        _decision(identity, "market", "CN_A_SHARE", result="insufficient_text",
                  error="temporary_failure" if state == "failed" else None)
    elif state == "running":
        claim_match(news_id=identity, target_type="market", target_id="CN_A_SHARE", owner="worker",
                    input_hash="hash", text_level="summary", prompt_version="v1", schema_version="v1")
    result = news_lifecycle.finalize_news_intake_lifecycle(
        as_of="2026-09-25", cutoff_at="2026-09-25T12:00:00+08:00", archive_root=tmp_path / "archive")
    assert result["expired_count"] == 0
    assert result["retained_due_to_gate_count"] == 1


@pytest.mark.parametrize("late_field", ["first_seen", "decision", "publication"])
def test_cleanup_preserves_exact_cutoffs_before_deletion(monkeypatch, tmp_path, late_field):
    _use_temp_db(monkeypatch, tmp_path)
    article = _news("Boundary", "https://example.test/boundary")
    if late_field == "publication":
        article["published_at"] = "2026-09-25T12:00:00.000001+08:00"
    identity = upsert_news_records([article], source_id="fixture/news",
                                  fetched_at="2026-09-11T12:00:00.000001+08:00" if late_field == "first_seen"
                                  else "2026-09-01T12:00:00+08:00")["news_ids"][0]
    _complete_negative(identity)
    if late_field == "decision":
        conn = connection.get_conn()
        conn.execute("UPDATE news_object_match_v2 SET decided_at=? WHERE news_id=?",
                     ("2026-09-25T12:00:00.000001+08:00", identity))
        conn.commit()
        conn.close()
    result = news_lifecycle.finalize_news_intake_lifecycle(
        as_of="2026-09-25", cutoff_at="2026-09-25T12:00:00+08:00",
        source_cutoff_at="2026-09-25T12:00:00+08:00", scopes=SCOPES, archive_root=tmp_path / "archive",
    )
    assert result["status"] == "succeeded" and result["expired_count"] == 0
    later = news_lifecycle.finalize_news_intake_lifecycle(
        as_of="2026-09-25", cutoff_at="2026-09-25T12:00:00.000002+08:00",
        source_cutoff_at="2026-09-25T12:00:00.000002+08:00", scopes=SCOPES, archive_root=tmp_path / "archive",
    )
    assert later["expired_count"] == 1


def test_new_object_requires_supplementary_match_even_after_old_scope_completed(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    identity = upsert_news_records([_news("新增对象", "https://example.test/new-object")], source_id="fixture/news",
                                  fetched_at="2026-09-01T12:00:00+08:00")["news_ids"][0]
    _complete_negative(identity)
    expanded = {**SCOPES, "new": [{"target_type": "domain", "target_id": "new_domain"}]}
    kept = news_lifecycle.finalize_news_intake_lifecycle(
        as_of="2026-09-25", cutoff_at="2026-09-25T12:00:00+08:00", scopes=expanded, archive_root=tmp_path / "archive")
    assert kept["expired_count"] == 0
    _decision(identity, "domain", "new_domain")
    done = news_lifecycle.finalize_news_intake_lifecycle(
        as_of="2026-09-25", cutoff_at="2026-09-25T12:00:00+08:00", scopes=expanded, archive_root=tmp_path / "archive")
    assert done["expired_count"] == 1


@pytest.mark.parametrize("reference", ["evidence", "archive"])
def test_reference_preserves_article_even_when_all_current_matches_negative(monkeypatch, tmp_path, reference):
    _use_temp_db(monkeypatch, tmp_path)
    article = _news(reference, f"https://example.test/reference-{reference}")
    identity = upsert_news_records([article], source_id="fixture/news",
                                  fetched_at="2026-09-01T12:00:00+08:00")["news_ids"][0]
    _complete_negative(identity)
    if reference == "archive":
        conn = connection.get_conn()
        conn.execute("INSERT INTO news_archive_index_v2 "
                     "(archive_id,news_id,content_hash,archive_uri,archived_at) VALUES (?,?,?,?,?)",
                     ("retained-archive", identity, "hash", "retained.jsonl.gz", "2026-09-02T00:00:00+00:00"))
        conn.commit()
        conn.close()
    else:
        _candidate_relation(identity, article)
    result = news_lifecycle.finalize_news_intake_lifecycle(
        as_of="2026-09-25", cutoff_at="2026-09-25T12:00:00+08:00", archive_root=tmp_path / "archive")
    assert result["expired_count"] == 0
    assert list_news_records(source_id="fixture/news")


def test_expiration_rolls_back_raw_deletion_if_state_write_fails(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    identity = upsert_news_records([_news("事务失败", "https://example.test/rollback")], source_id="fixture/news",
                                  fetched_at="2026-09-01T12:00:00+08:00")["news_ids"][0]
    _complete_negative(identity)
    conn = connection.get_conn()
    conn.execute("CREATE TRIGGER prevent_expiration BEFORE UPDATE ON news_intake_state_v2 "
                 "WHEN NEW.lifecycle_status='expired' BEGIN SELECT RAISE(ABORT,'fixture-write-failed'); END")
    conn.commit()
    conn.close()
    result = news_lifecycle.finalize_news_intake_lifecycle(
        as_of="2026-09-25", cutoff_at="2026-09-25T12:00:00+08:00", archive_root=tmp_path / "archive")
    assert result["status"] == "partial"
    assert result["cleanup_error_count"] == 1
    assert list_news_records(source_id="fixture/news")
    conn = connection.get_conn()
    assert conn.execute("SELECT lifecycle_status FROM news_intake_state_v2 WHERE news_id=?",
                        (identity,)).fetchone()[0] == "active"
    conn.close()


def test_future_decision_cannot_authorize_historical_expiration(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    identity = upsert_news_records([_news("未来判断", "https://example.test/future-decision")], source_id="fixture/news",
                                  fetched_at="2026-09-01T12:00:00+08:00")["news_ids"][0]
    _decision(identity, "domain", "solar_pv")
    _decision(identity, "market", "CN_A_SHARE", decided_at="2026-09-26T00:00:00+00:00")
    result = news_lifecycle.finalize_news_intake_lifecycle(
        as_of="2026-09-25", cutoff_at="2026-09-25T12:00:00+08:00", archive_root=tmp_path / "archive")
    assert result["expired_count"] == 0


def test_unmatched_pool_uses_exact_fourteen_day_observation_window(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    exact_boundary = _news("正好十四天", "https://example.test/exact-14-days")
    beyond_boundary = _news("超过十四天一秒", "https://example.test/over-14-days")
    exact_id = upsert_news_records(
        [exact_boundary],
        source_id="fixture/news",
        fetched_at="2026-09-10T23:59:59+08:00",
    )["news_ids"][0]
    upsert_news_records(
        [beyond_boundary],
        source_id="fixture/news",
        fetched_at="2026-09-10T23:59:58+08:00",
    )

    rows = news_lifecycle.list_recent_unmatched_news_records(
        as_of="2026-09-24",
        source_id="fixture/news",
    )

    assert [row["news_id"] for row in rows] == [exact_id]


def test_refetch_does_not_extend_first_seen_retention(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    row = _news("重抓不延长", "https://example.test/immutable-first-seen")
    first = upsert_news_records(
        [row], source_id="fixture/news", fetched_at="2026-09-10T09:00:00+08:00"
    )
    news_id = first["news_ids"][0]
    conn = sqlite3.connect(tmp_path / "news-lifecycle.db")
    initial = conn.execute(
        "SELECT first_seen_at FROM news_intake_state_v2 WHERE news_id=?", (news_id,)
    ).fetchone()[0]
    conn.close()

    upsert_news_records(
        [row], source_id="fixture/news", fetched_at="2026-09-20T15:00:00+08:00"
    )
    conn = sqlite3.connect(tmp_path / "news-lifecycle.db")
    repeated = conn.execute(
        "SELECT first_seen_at FROM news_intake_state_v2 WHERE news_id=?", (news_id,)
    ).fetchone()[0]
    conn.close()

    assert repeated == initial == "2026-09-10T09:00:00+08:00"
