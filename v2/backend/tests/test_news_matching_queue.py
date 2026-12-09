import pytest

from app.data_history.news import upsert_news_records
from app.db import connection
from app.news_policy import matching_queue
from app.news_policy.matching_repository import record_match


CUTOFF = "2026-09-30T18:00:00+08:00"
SCOPES = {"domain:a": [{"target_type": "domain", "target_id": "a"}]}


@pytest.fixture
def database(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "queue.db")


def _article(source="choice/news", number=0, seen="2026-09-01T10:00:00+08:00", published=None):
    return upsert_news_records(
        [{"title": f"Article {number}", "content": "retained source",
          "published_at": published or "2026-09-01T09:00:00+08:00",
          "url": f"https://example.test/{source}/{number}"}],
        source_id=source, fetched_at=seen,
    )["news_ids"][0]


def _decision(news_id, target_id="a", error=None):
    return record_match(news_id=news_id, target_type="domain", target_id=target_id,
                        input_hash="original", text_level="summary", model="fixture",
                        prompt_version="v1", schema_version="v1",
                        match_result=None if error else "no_relation",
                        decided_at=None if error else "2026-09-02T10:00:00+08:00", error=error)


def test_all_sources_and_old_articles_are_consumed_across_pages(database):
    ids = {_article(source, index) for index, source in enumerate(
        ["choice/news", "akshare/news", "datahubco/news", "tushare/news", "ifind/news"])}
    jobs = list(matching_queue.iter_matching_work(scopes=SCOPES, cutoff_at=CUTOFF, page_size=2))
    assert {job["article"]["news_id"] for job in jobs} == ids


def test_success_skipped_failure_retained_and_new_object_only_is_pending(database):
    first, failed = _article(number=1), _article(number=2)
    _decision(first)
    _decision(failed, error="provider unavailable")
    jobs = list(matching_queue.iter_matching_work(scopes=SCOPES, cutoff_at=CUTOFF))
    assert [job["article"]["news_id"] for job in jobs] == [failed]
    expanded = {**SCOPES, "domain:b": [{"target_type": "domain", "target_id": "b"}]}
    jobs = list(matching_queue.iter_matching_work(scopes=expanded, cutoff_at=CUTOFF))
    job = next(item for item in jobs if item["article"]["news_id"] == first)
    assert [obj["target_id"] for obj in job["pending_targets"]] == ["b"]


def test_shared_stock_is_not_duplicated_between_scopes(database):
    _article()
    stock = {"target_type": "stock", "target_id": "000001"}
    jobs = list(matching_queue.iter_matching_work(scopes={"a": [stock], "b": [stock]}, cutoff_at=CUTOFF))
    assert len(jobs[0]["pending_targets"]) == 1
    assert set(jobs[0]["pending_scopes"]) == {"a", "b"}


def test_fixed_cutoff_and_high_water_exclude_future_and_mid_run_inserts(database):
    retained = _article(number=1)
    _article(number=2, published="2026-09-30T18:00:01+08:00")
    _article(number=3, seen="2026-09-30T18:00:01+08:00")
    jobs = matching_queue.iter_matching_work(scopes=SCOPES, cutoff_at=CUTOFF, page_size=1)
    _article(number=4)
    assert [item["article"]["news_id"] for item in jobs] == [retained]


def test_collection_cutoff_does_not_backdate_or_exclude_newly_received_news(database):
    admitted = _article(number=1, published="2026-09-30T09:59:00+08:00", seen="2026-09-30T10:02:00+08:00")
    _article(number=2, published="2026-09-30T10:00:01+08:00", seen="2026-09-30T10:02:00+08:00")
    _article(number=3, published="2026-09-30T09:59:00+08:00", seen="2026-09-30T10:06:00+08:00")
    jobs = list(matching_queue.iter_matching_work(
        scopes=SCOPES, cutoff_at="2026-09-30T10:05:00+08:00", source_cutoff_at="2026-09-30T10:00:00+08:00",
    ))
    assert [job["article"]["news_id"] for job in jobs] == [admitted]
    assert jobs[0]["article"]["first_seen_at"] == "2026-09-30T10:02:00+08:00"
    assert jobs[0]["source_cutoff_at"] == "2026-09-30T10:00:00+08:00"


def test_matching_cutoffs_preserve_fractional_second_boundaries(database):
    admitted = _article(number=1, published="2026-09-30T10:00:00.100000+08:00",
                        seen="2026-09-30T10:02:00.200000+08:00")
    _article(number=2, published="2026-09-30T10:00:00.100001+08:00",
             seen="2026-09-30T10:02:00.200000+08:00")
    _article(number=3, published="2026-09-30T10:00:00.100000+08:00",
             seen="2026-09-30T10:02:00.200001+08:00")
    jobs = list(matching_queue.iter_matching_work(
        scopes=SCOPES, cutoff_at="2026-09-30T10:02:00.200000+08:00",
        source_cutoff_at="2026-09-30T10:00:00.100000+08:00",
    ))
    assert [job["article"]["news_id"] for job in jobs] == [admitted]


@pytest.mark.parametrize("source_cutoff", ["2026-09-30T18:00:01+08:00", "2026-09-30"])
def test_source_cutoff_must_be_aware_and_not_after_processing_cutoff(database, source_cutoff):
    with pytest.raises(ValueError, match="source_cutoff_at"):
        matching_queue.iter_matching_work(scopes=SCOPES, cutoff_at=CUTOFF, source_cutoff_at=source_cutoff)


def test_scope_record_does_not_hide_objects_without_individual_decisions(database):
    news_id = _article()
    conn = connection.get_conn()
    conn.execute("INSERT INTO news_match_scope_v2 VALUES (?,?,'old','[]','completed','fixture','v1',?,NULL)",
                 (news_id, "domain:a", "2026-09-01T12:00:00+08:00"))
    conn.commit()
    conn.close()
    jobs = list(matching_queue.iter_matching_work(scopes=SCOPES, cutoff_at=CUTOFF))
    assert jobs[0]["article"]["news_id"] == news_id


def test_same_local_nodes_in_different_domains_keep_distinct_identities(database, monkeypatch):
    monkeypatch.setattr(matching_queue, "list_domains", lambda: [{"domain_id": "a"}, {"domain_id": "b"}])
    monkeypatch.setattr(matching_queue, "load_domain_config", lambda identity: {"name": identity})
    monkeypatch.setattr(matching_queue, "load_domain_chain", lambda identity: {})
    monkeypatch.setattr(matching_queue, "flatten_chain_nodes", lambda chain: [
        {"node_id": "same", "name": "Same", "layer": 2, "a_share_tickers": ["000001"]}])
    scopes = matching_queue.load_matching_scopes()
    assert scopes["domain:a"][1]["target_id"] == "a/same"
    assert scopes["domain:b"][1]["target_id"] == "b/same"
    assert scopes["domain:a"][2]["target_type"] == "theme"
    assert scopes["market"][0]["target_type"] == "market"
    _article()
    assert len(list(matching_queue.iter_matching_work(scopes=scopes, cutoff_at=CUTOFF))) == 1


@pytest.mark.parametrize("changes", [{"page_size": 0}, {"cutoff_at": "2026-09-30"}])
def test_invalid_queue_boundary_is_rejected(database, changes):
    with pytest.raises(ValueError):
        matching_queue.iter_matching_work(**{ "scopes": SCOPES, "cutoff_at": CUTOFF, **changes})


def test_queue_has_no_five_thousand_article_total_limit(database):
    connection.init_db()
    conn = connection.get_conn()
    conn.executemany(
        "INSERT INTO news_policy_raw_v2(news_id,source_id,published_at,fetched_at) VALUES (?, 'fixture/news', ?, ?)",
        [(f"bulk-{index}", "2026-09-01T09:00:00+08:00", "2026-09-01T10:00:00+08:00")
         for index in range(5001)],
    )
    conn.executemany(
        "INSERT INTO news_intake_state_v2(news_id,source_id,first_seen_at,lifecycle_status) "
        "VALUES (?, 'fixture/news', ?, 'active')",
        [(f"bulk-{index}", "2026-09-01T10:00:00+08:00") for index in range(5001)],
    )
    conn.commit()
    conn.close()
    assert sum(1 for _ in matching_queue.iter_matching_work(
        scopes=SCOPES, cutoff_at=CUTOFF, page_size=137)) == 5001


def test_scope_objects_are_fixed_when_iteration_is_created(database):
    _article()
    objects = [{"target_type": "domain", "target_id": "a"}]
    jobs = matching_queue.iter_matching_work(scopes={"a": objects}, cutoff_at=CUTOFF)
    objects[0]["target_id"] = "b"
    assert list(jobs)[0]["pending_targets"][0]["target_id"] == "a"


def test_watched_symbols_use_registered_stock_identity(database, monkeypatch):
    monkeypatch.setattr(matching_queue, "list_domains", lambda: [])
    connection.init_db()
    conn = connection.get_conn()
    conn.execute(
        "INSERT INTO stock_basic_v2(stock_code,stock_name,ts_code,source_id,fetched_at) "
        "VALUES ('000001','Registered bank','000001.SZ','fixture','2026-09-01')",
    )
    conn.commit()
    conn.close()
    scopes = matching_queue.load_matching_scopes(watched_symbols=["000001.SZ", "000001"])
    assert [item["target_id"] for item in scopes["watched_stocks"]] == ["000001"]
    with pytest.raises(ValueError, match="stock registry"):
        matching_queue.load_matching_scopes(watched_symbols=["unregistered"])


def test_existing_article_relation_does_not_exclude_new_target(database):
    from app.evidence.repository import create_evidence_relation, upsert_raw_evidence

    news_id = _article()
    evidence_id = upsert_raw_evidence(
        evidence_type="news_policy_article", source_id="choice/news", title="Existing relation",
        published_at="2026-09-01T09:00:00+08:00", llm_extract={"source_news_id": news_id},
    )
    create_evidence_relation(evidence_id=evidence_id, target_type="domain", target_id="solar_pv",
                             relation_type="mentions", match_method="rule", matched_terms=["solar"],
                             confidence=0.8, valid_from="2026-09-01")
    jobs = list(matching_queue.iter_matching_work(scopes=SCOPES, cutoff_at=CUTOFF))
    assert jobs[0]["article"]["news_id"] == news_id
    assert jobs[0]["pending_targets"][0]["target_id"] == "a"
