import json
from pathlib import Path

import pytest
import yaml

from app.data_history.news import upsert_news_records
from app.db import connection
from app.llm import task_store
from app.llm.task_router import LLMTask
from app.news_policy import matching_processor as processor
from app.news_policy.matching_repository import get_match


CUTOFF = "2026-09-30T18:00:00+08:00"
TARGET = {"target_type": "domain", "target_id": "a", "name": "Solar"}
SCOPES = {"domain:a": [TARGET]}


@pytest.mark.parametrize("wrap", [lambda text: text, lambda text: f"```json\n{text}\n```", lambda text: f"```\n{text}\n```"])
def test_json_presentation_does_not_change_decision_validation(wrap):
    payload = json.dumps({"decisions": [decision(result="direct")]})
    valid, errors = processor.validate_decisions(wrap(payload), targets=[TARGET], article_text="Solar")
    assert not errors
    assert valid[("domain", "a")]["quote"] == "Solar"


@pytest.mark.parametrize("output", [
    'Explanation\n```json\n{"decisions":[]}\n```',
    '{"target_type":"domain","target_id":"a","result":"direct"}',
])
def test_prose_and_single_decision_are_not_repaired(output):
    valid, errors = processor.validate_decisions(output, targets=[TARGET], article_text="Solar")
    assert not valid
    assert errors


def decision(target=TARGET, result="no_relation", **changes):
    item = {"target_type": target["target_type"], "target_id": target["target_id"], "result": result,
            "reason": "Explicit judgment", "quote": None, "relation_type": None, "confidence": 0.8}
    if result in {"direct", "indirect", "background"}:
        item.update(quote="Solar", relation_type="affected")
    return {**item, **changes}


@pytest.fixture
def runtime(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "processor.db")
    connection.init_db()
    calls = []
    answers = []

    class Router:
        def run_task(self, task):
            payload = json.loads(task.messages[1]["content"])
            calls.append(payload)
            output = answers.pop(0) if answers else {"decisions": [decision(obj) for obj in payload["targets"]]}
            run_id = task_store.insert_run(task, model="fixture", key_slot="fixture", status="running")
            if output == "timeout":
                task_store.update_run(run_id, status="failed", error_text="timeout")
                return {"status": "failed", "run_id": run_id, "error_category": "timeout"}
            if output == "rate_limited":
                return {"status": "failed", "run_id": run_id, "error_category": "rate_limited"}
            content = json.dumps(output)
            task_store.update_run(run_id, status="success", output_text=content)
            return {"status": "success", "content": content, "run_id": run_id, "model": "fixture"}

    monkeypatch.setattr(processor, "load_shared_router", lambda: (LLMTask, Router, None))
    return calls, answers


def article(number=0, source="choice/news", content="Solar news"):
    return upsert_news_records(
        [{"title": f"Article {number}", "content": content,
          "published_at": "2026-09-01T09:00:00+08:00", "url": f"https://example.test/{source}/{number}"}],
        source_id=source, fetched_at="2026-09-01T10:00:00+08:00")["news_ids"][0]


def test_explicit_negative_frozen_and_new_object_is_only_new_call(runtime):
    calls, _ = runtime
    identity = article()
    result = processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    assert result["status"] == "succeeded"
    first = get_match(identity, "domain", "a")
    assert first["match_result"] == "no_relation"
    # A historical cutoff does not falsify the actual time of judgment.
    assert first["decided_at"] > CUTOFF[:10]
    assert processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)["status"] == "succeeded"
    assert len(calls) == 1
    more = {**SCOPES, "domain:b": [{"target_type": "domain", "target_id": "b"}]}
    processor.process_matching_work(scopes=more, cutoff_at=CUTOFF)
    assert [obj["target_id"] for obj in calls[-1]["targets"]] == ["b"]
    assert get_match(identity, "domain", "a") == first


def test_late_duplicate_source_only_matches_new_objects(runtime):
    calls, _ = runtime
    identity = article(source="datahubco/news")
    processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    frozen = get_match(identity, "domain", "a")
    assert article(source="tushare_relay/news") == identity
    processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    assert len(calls) == 1
    new = {"target_type": "domain", "target_id": "b", "name": "New object"}
    processor.process_matching_work(scopes={**SCOPES, "new": [new]}, cutoff_at=CUTOFF)
    assert len(calls) == 2
    assert calls[-1]["targets"] == [new]
    assert get_match(identity, "domain", "a") == frozen


def test_duplicate_sources_share_relation_interpretation_and_score(runtime, monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.domains import catalog
    from app.evidence import interpretation, formal_text_input

    calls, answers = runtime
    monkeypatch.setattr(catalog, "load_domain_config", lambda identity: {"domain": {"name": "Solar"}})
    identity = article(source="datahubco/news")
    assert article(source="tushare_relay/news") == identity
    def cutoff():
        return datetime.now(ZoneInfo("Asia/Shanghai")).isoformat()

    as_of = cutoff()[:10]
    answers.append({"decisions": [decision(result="direct", confidence=0.95)]})
    result = processor.process_matching_work(scopes=SCOPES, cutoff_at=cutoff())
    assert result["counts"]["auto_confirmed_count"] == 1
    relation_id = get_match(identity, "domain", "a")["relation_id"]
    interpretation_calls = []

    class Router:
        def run_task(self, task):
            interpretation_calls.append(task)
            payload = {
                "confirmed_facts": [], "mechanism_hypotheses": [], "unknowns_and_risks": [], "effects": [],
                "features": {"relevance": 0.9, "novelty": 0.6, "credibility": 0.8, "impact_scope": "domain",
                             "persistence": 0.5, "direction": "positive", "transmission_stage": "demand",
                             "evidence_quality": "medium", "time_horizon": "short"},
                "confidence": 0.8, "uncertainty": 0.2,
            }
            return {"status": "success", "content": json.dumps(payload), "run_id": None}

    monkeypatch.setattr(interpretation, "load_shared_router", lambda: (LLMTask, Router, None))
    first = interpretation.interpret_confirmed_relation(relation_id, as_of=as_of, cutoff_at=cutoff())
    assert first["status"] == "generated"
    score = formal_text_input.build_text_formal_input(
        as_of=as_of, target_type="domain", target_id="a", cutoff_at=cutoff())
    assert score["status"] == "ready" and score["relation_count"] == 1
    assert article(source="ifind/news") == identity
    processor.process_matching_work(scopes=SCOPES, cutoff_at=cutoff())
    again = interpretation.interpret_confirmed_relation(relation_id, as_of=as_of, cutoff_at=cutoff())
    repeated = formal_text_input.build_text_formal_input(
        as_of=as_of, target_type="domain", target_id="a", cutoff_at=cutoff())
    assert first["snapshot_id"] == again["snapshot_id"]
    assert repeated["score"] == score["score"]
    assert repeated["relation_count"] == 1
    assert len(calls) == len(interpretation_calls) == 1
    conn = connection.get_conn()
    assert conn.execute("SELECT COUNT(*) FROM news_policy_raw_v2").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM news_source_observation_v2").fetchone()[0] == 3
    assert conn.execute("SELECT COUNT(*) FROM text_interpretation_snapshot_v2").fetchone()[0] == 1
    conn.close()


def test_missing_answer_not_negative_and_valid_other_answer_survives(runtime):
    _, answers = runtime
    identity = article()
    second = {"target_type": "domain", "target_id": "b"}
    answers.append({"decisions": [decision()]})
    scopes = {"domain:a": [TARGET, second]}
    result = processor.process_matching_work(scopes=scopes, cutoff_at=CUTOFF)
    assert result["status"] == "partial"
    assert get_match(identity, "domain", "a")["processing_status"] == "succeeded"
    missing = get_match(identity, "domain", "b")
    assert missing["processing_status"] == "failed" and missing["match_result"] is None
    assert processor.process_matching_work(scopes=scopes, cutoff_at=CUTOFF)["status"] == "succeeded"


def test_provider_failure_recovers_without_freezing_or_reusing_invalid_payload(runtime):
    calls, answers = runtime
    identity = article()
    answers.append("timeout")
    assert processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)["status"] == "partial"
    assert get_match(identity, "domain", "a")["match_result"] is None
    assert processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)["status"] == "succeeded"
    assert calls[0]["attempt"][0]["number"] == 1
    assert calls[1]["attempt"][0]["number"] == 2


def test_three_failures_stop_automatic_attempts(runtime):
    calls, answers = runtime
    article()
    answers.extend(["timeout"] * 3)
    for _ in range(3):
        processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    result = processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    assert len(calls) == 3 and result["status"] == "partial"
    assert result["counts"]["retry_exhausted_count"] == 1


def test_all_sources_and_more_than_twenty_articles_are_exhausted(runtime):
    calls, _ = runtime
    for number in range(23):
        article(number, source=["choice/news", "tushare/news", "ifind/news"][number % 3])
    result = processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    assert result["status"] == "succeeded" and len(calls) == 23




def test_terminal_provider_error_stops_without_claiming_remaining_work_done(runtime):
    calls, answers = runtime
    article(1)
    second = article(2)
    answers.append("rate_limited")
    result = processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    assert result["status"] == "partial" and len(calls) == 1
    assert get_match(second, "domain", "a") is None


def test_associated_decision_persists_real_candidate_and_freezes(runtime, monkeypatch):
    calls, answers = runtime
    from app.domains import catalog
    monkeypatch.setattr(catalog, "load_domain_config", lambda identity: {"domain": {"name": "Solar"}})
    identity = article()
    answers.append({"decisions": [decision(result="direct")]})
    result = processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    assert result["status"] == "succeeded"
    saved = get_match(identity, "domain", "a")
    conn = connection.get_conn()
    row = conn.execute("SELECT * FROM evidence_relation_v2 WHERE relation_id=?", (saved["relation_id"],)).fetchone()
    conn.close()
    assert row["review_status"] == "candidate" and row["match_method"] == "llm_proposal"
    processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    assert len(calls) == 1


def test_multiple_object_relations_reuse_one_source_pointer(runtime, monkeypatch):
    from app.domains import catalog

    _, answers = runtime
    monkeypatch.setattr(catalog, "load_domain_config", lambda identity: {"domain": {"name": "Solar"}})
    article(content="Solar full body stays in news facts")
    second = {"target_type": "domain", "target_id": "b", "name": "Solar"}
    answers.append({"decisions": [decision(result="direct"), decision(second, result="indirect")]})
    result = processor.process_matching_work(scopes={"domain:a": [TARGET], "domain:b": [second]}, cutoff_at=CUTOFF)
    assert result["status"] == "succeeded"
    conn = connection.get_conn()
    try:
        rows = conn.execute("SELECT evidence_id FROM evidence_relation_v2").fetchall()
        evidence = conn.execute("SELECT llm_extract_json FROM raw_evidence_v2").fetchall()
        assert len(rows) == 2 and rows[0]["evidence_id"] == rows[1]["evidence_id"]
        assert len(evidence) == 1
        assert "full body stays" not in evidence[0]["llm_extract_json"]
    finally:
        conn.close()


def test_qualified_node_and_theme_resolve_only_in_owning_domain(runtime, monkeypatch):
    _, answers = runtime
    from app.domains import catalog
    monkeypatch.setattr(catalog, "load_domain_chain", lambda identity: {"domain": identity})
    monkeypatch.setattr(catalog, "flatten_chain_nodes", lambda chain: [
        {"node_id": "same", "name": "Solar" if chain["domain"] == "a" else "Oil", "layer": 2}])
    article()
    targets = [{"target_type": kind, "target_id": "a/same"} for kind in ("chain_node", "theme")]
    answers.append({"decisions": [decision(target, result="direct") for target in targets]})
    assert processor.process_matching_work(scopes={"domain:a": targets}, cutoff_at=CUTOFF)["status"] == "succeeded"


def test_qualified_candidate_queries_do_not_mix_same_local_ids(runtime, monkeypatch):
    from app.domains import catalog
    from app.evidence.repository import list_evidence_relations

    _, answers = runtime
    monkeypatch.setattr(catalog, "load_domain_chain", lambda identity: {"domain": identity})
    monkeypatch.setattr(catalog, "flatten_chain_nodes", lambda chain: [
        {"node_id": "same", "name": "Solar" if chain["domain"] == "a" else "Oil", "layer": 2}])
    article(content="Solar and Oil have separate facts")
    scopes = {f"domain:{domain}": [{"target_type": kind, "target_id": f"{domain}/same"}
                                   for kind in ("chain_node", "theme")] for domain in ("a", "b")}
    answers.append({"decisions": [decision(target, result="direct", quote="Solar" if domain == "a" else "Oil")
                                  for domain in ("a", "b") for target in scopes[f"domain:{domain}"]]})
    assert processor.process_matching_work(scopes=scopes, cutoff_at=CUTOFF)["status"] == "succeeded"
    for kind in ("chain_node", "theme"):
        for domain in ("a", "b"):
            result = list_evidence_relations(target_type=kind, target_id=f"{domain}/same", review_status="candidate")
            assert result["total_count"] == 1
            assert result["relations"][0]["target_id"] == f"{domain}/same"
        assert list_evidence_relations(target_type=kind, target_id="same")["total_count"] == 0


def test_market_candidate_and_more_than_one_technical_object_batch(runtime):
    calls, answers = runtime
    identity = article()
    targets = [{"target_type": "domain", "target_id": f"d{number}"} for number in range(20)]
    market = {"target_type": "market", "target_id": "CN_A_SHARE"}
    answers.extend([{"decisions": [decision(target) for target in targets] + [decision(market, result="needs_detail")]},
                    {"decisions": [decision(market, result="background")]}])
    result = processor.process_matching_work(scopes={"all": targets + [market]}, cutoff_at=CUTOFF)
    assert result["status"] == "succeeded" and len(calls) == 2
    assert get_match(identity, "market", "CN_A_SHARE")["relation_id"]


def test_large_negative_batch_reduces_calls_and_new_child_is_not_inherited(runtime):
    calls, _ = runtime
    identity = article()
    nodes = [{"target_type": "chain_node", "target_id": f"a/n{i}"} for i in range(39)]
    scopes = {"domain:a": [TARGET, *nodes]}
    result = processor.process_matching_work(scopes=scopes, cutoff_at=CUTOFF)
    assert result["status"] == "succeeded" and len(calls) == 1
    assert calls[0]["phase"] == "screen"
    assert result["counts"]["screened_negative_count"] == 40
    first = get_match(identity, "domain", "a")
    assert all(get_match(identity, "chain_node", node["target_id"])["match_result"] == "no_relation" for node in nodes)
    processor.process_matching_work(scopes=scopes, cutoff_at=CUTOFF)
    assert len(calls) == 1
    scopes["domain:a"].append({"target_type": "chain_node", "target_id": "a/new"})
    processor.process_matching_work(scopes=scopes, cutoff_at=CUTOFF)
    assert len(calls) == 2 and calls[-1]["targets"] == [scopes["domain:a"][-1]]
    assert calls[-1]["domain_context"] == [TARGET]
    assert get_match(identity, "domain", "a") == first


def test_screen_uncertainty_is_deeply_decided_not_frozen(runtime):
    calls, answers = runtime
    identity = article()
    targets = [{"target_type": "domain", "target_id": f"d{i}"} for i in range(21)]
    answers.extend([
        {"decisions": [decision(target, result="needs_detail") for target in targets]},
        {"decisions": [decision(target, result="insufficient_text") for target in targets[:20]]},
        {"decisions": [decision(target) for target in targets[20:]]},
    ])
    result = processor.process_matching_work(scopes={"all": targets}, cutoff_at=CUTOFF)
    assert result["status"] == "succeeded"
    assert [call["phase"] for call in calls] == ["screen", "detail", "detail"]
    for index, target in enumerate(targets):
        saved = get_match(identity, "domain", target["target_id"])
        assert saved["attempt_count"] == 1
        assert saved["match_result"] == ("insufficient_text" if index < 20 else "no_relation")
        assert saved["task_id"] != "1"


def test_screen_missing_answer_remains_failed_while_other_negatives_freeze(runtime):
    calls, answers = runtime
    identity = article()
    targets = [{"target_type": "domain", "target_id": f"d{i}"} for i in range(21)]
    answers.append({"decisions": [decision(target) for target in targets[:-1]]})
    result = processor.process_matching_work(scopes={"all": targets}, cutoff_at=CUTOFF)
    assert result["status"] == "partial"
    missing = get_match(identity, "domain", "d20")
    assert missing["processing_status"] == "failed" and missing["match_result"] is None
    processor.process_matching_work(scopes={"all": targets}, cutoff_at=CUTOFF)
    assert len(calls) == 2 and calls[-1]["targets"] == [targets[-1]]


def test_screen_detail_provider_failure_releases_owned_targets(runtime):
    calls, answers = runtime
    identity = article()
    targets = [{"target_type": "domain", "target_id": f"d{i}"} for i in range(21)]
    answers.extend([{"decisions": [decision(target, result="needs_detail") for target in targets]}, "rate_limited"])
    result = processor.process_matching_work(scopes={"all": targets}, cutoff_at=CUTOFF)
    assert result["status"] == "partial" and len(calls) == 2
    assert result["batch_stop_reason"] == "rate_limited"
    assert all(get_match(identity, "domain", target["target_id"])["processing_status"] == "failed" for target in targets)


def test_screen_related_object_uses_deep_provenance_and_reuses_source(runtime, monkeypatch):
    from app.domains import catalog

    calls, answers = runtime
    monkeypatch.setattr(catalog, "load_domain_config", lambda identity: {"domain": {"name": "Solar"}})
    identity = article()
    targets = [{"target_type": "domain", "target_id": f"d{i}", "name": "Solar"} for i in range(21)]
    answers.extend([
        {"decisions": [decision(target) for target in targets[:-1]] + [decision(targets[-1], result="needs_detail")]},
        {"decisions": [decision(targets[-1], result="direct")]},
    ])
    result = processor.process_matching_work(scopes={"all": targets}, cutoff_at=CUTOFF)
    assert result["status"] == "succeeded" and len(calls) == 2
    saved = get_match(identity, "domain", "d20")
    conn = connection.get_conn()
    try:
        relation = conn.execute("SELECT task_run_id FROM evidence_relation_v2 WHERE relation_id=?",
                                (saved["relation_id"],)).fetchone()
        assert str(relation["task_run_id"]) == saved["task_id"]
        assert saved["task_id"] != get_match(identity, "domain", "d0")["task_id"]
        assert conn.execute("SELECT COUNT(*) FROM raw_evidence_v2").fetchone()[0] == 1
    finally:
        conn.close()
    processor.process_matching_work(scopes={"all": targets}, cutoff_at=CUTOFF)
    assert len(calls) == 2


@pytest.mark.parametrize("result,screening,truncated,error", [
    ("direct", True, False, "decision_shape_invalid"),
    ("needs_detail", False, False, "decision_shape_invalid"),
    ("no_relation", True, True, "negative_on_truncated_text"),
])
def test_screen_and_detail_result_boundaries(result, screening, truncated, error):
    valid, errors = processor.validate_decisions(json.dumps({"decisions": [decision(result=result)]}),
        targets=[TARGET], article_text="Solar", truncated=truncated, screening=screening)
    assert not valid and errors[("domain", "a")] == error


def test_invalid_quote_is_failed_in_database_not_scope_completion(runtime):
    _, answers = runtime
    identity = article()
    answers.append({"decisions": [decision(result="direct", quote="fabricated")]})
    result = processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    saved = get_match(identity, "domain", "a")
    assert result["status"] == "partial" and saved["last_error"] == "quote_invalid"
    assert saved["relation_id"] is None and saved["decided_at"] is None
    conn = connection.get_conn()
    assert conn.execute("SELECT COUNT(*) FROM news_match_scope_v2").fetchone()[0] == 0
    conn.close()


def test_insufficient_text_is_not_repeated_daily(runtime):
    calls, answers = runtime
    identity = article()
    answers.append({"decisions": [decision(result="insufficient_text")]})
    processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    assert len(calls) == 1 and get_match(identity, "domain", "a")["match_result"] == "insufficient_text"


@pytest.mark.parametrize("result", ["direct", "indirect"])
def test_grounded_impact_confirmation_and_single_interpretation_pipeline(runtime, monkeypatch, result):
    from datetime import date
    from app.domains import catalog
    from app.evidence import interpretation
    from app.evidence.repository import get_evidence_relation_context
    from app.evidence.text_scores import calculate_text_evidence_scores

    calls, answers = runtime
    monkeypatch.setattr(catalog, "load_domain_config", lambda identity: {"domain": {"name": "Solar"}})
    identity = article(content="Solar demand rises")
    answers.append({"decisions": [decision(result=result, confidence=0.95, quote="Solar demand rises")]})
    matched = processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    assert matched["counts"]["auto_confirmed_count"] == 1
    relation_id = get_match(identity, "domain", "a")["relation_id"]
    context = get_evidence_relation_context(relation_id)
    assert context["relation"]["review_status"] == "confirmed"
    assert context["relation"]["relevance"]["relevance_class"] == result
    assert context["relation"]["formal_eligible"] is True
    conn = connection.get_conn()
    assert "idx_news_object_match_relation" in {row[1] for row in conn.execute("PRAGMA index_list(news_object_match_v2)")}
    reviews = conn.execute("SELECT * FROM evidence_relation_review_event_v2 WHERE relation_id=? AND review_status='confirmed'",
                           (relation_id,)).fetchall()
    assert len(reviews) == 1 and reviews[0]["reviewer_kind"] == "system"
    conn.close()
    processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    assert len(calls) == 1

    interpretation_calls = []
    payload = {"confirmed_facts": [{"quote": "Solar demand rises", "evidence_ids": [context["evidence"]["evidence_id"]]}],
               "mechanism_hypotheses": [], "unknowns_and_risks": [], "effects": [],
               "features": {"relevance": 0.9, "novelty": 0.8, "credibility": 0.9,
                            "persistence": 0.8, "direction": "positive", "transmission_stage": "demand",
                            "evidence_quality": "high", "time_horizon": "short", "impact_scope": "domain"},
               "confidence": 0.9, "uncertainty": 0.1}

    class InterpretRouter:
        def run_task(self, task):
            interpretation_calls.append(task)
            return {"status": "success", "content": json.dumps(payload), "run_id": None}

    monkeypatch.setattr(interpretation, "load_shared_router", lambda: (LLMTask, InterpretRouter, None))
    today = date.today().isoformat()
    assert interpretation.materialize_missing_confirmed_interpretations(as_of=CUTOFF[:10])["generated_count"] == 0
    first = interpretation.materialize_missing_confirmed_interpretations(as_of=today)
    assert first["generated_count"] == 1, first
    assert interpretation.materialize_missing_confirmed_interpretations(as_of=today)["generated_count"] == 0
    assert len(interpretation_calls) == 1
    scores = calculate_text_evidence_scores(as_of=today, target_type="domain", target_id="a")
    assert scores["eligible_snapshot_count"] == 1
    assert scores["items"][0]["components"][0]["time_decay"] < 1
    assert scores["read_only"] is True




@pytest.mark.parametrize("changes", [
    {"result": "background", "confidence": 0.99},
    {"result": "direct", "confidence": 0.84},
    {"result": "indirect", "confidence": 0.99, "quote": "demand rises"},
])
def test_unqualified_confirmation_stays_a_candidate(runtime, monkeypatch, changes):
    from app.domains import catalog
    from app.evidence.repository import get_evidence_relation_context

    _, answers = runtime
    monkeypatch.setattr(catalog, "load_domain_config", lambda identity: {"domain": {"name": "Solar"}})
    identity = article(content="Solar demand rises")
    answers.append({"decisions": [decision(**changes)]})
    result = processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    assert result["counts"]["candidate_relation_count"] == 1
    context = get_evidence_relation_context(get_match(identity, "domain", "a")["relation_id"])
    assert context["relation"]["review_status"] == "candidate"
    if changes["result"] == "background":
        assert context["relation"]["formal_eligible"] is False


def test_automatic_confirmation_audit_failure_rolls_back_relation_and_success(runtime, monkeypatch):
    from app.domains import catalog
    from app.evidence import repository
    import sqlite3

    _, answers = runtime
    monkeypatch.setattr(catalog, "load_domain_config", lambda identity: {"domain": {"name": "Solar"}})
    identity = article()
    answers.append({"decisions": [decision(result="direct", confidence=0.95)]})
    original = repository._append_review_event

    def fail_confirmation(conn, **kwargs):
        if kwargs["review_status"] == "confirmed":
            raise sqlite3.OperationalError("audit write failed")
        return original(conn, **kwargs)

    monkeypatch.setattr(repository, "_append_review_event", fail_confirmation)
    assert processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)["status"] == "partial"
    saved = get_match(identity, "domain", "a")
    assert saved["processing_status"] == "failed" and saved["relation_id"] is None
    conn = connection.get_conn()
    assert conn.execute("SELECT COUNT(*) FROM evidence_relation_v2").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM evidence_relation_review_event_v2").fetchone()[0] == 0
    conn.close()


@pytest.mark.parametrize("changes", [
    {"text_level": "title"}, {"truncated": True}, {"published_at": None},
])
def test_automatic_confirmation_requires_usable_dated_text(changes):
    from app.news_policy.confirmation import confirmation_reason
    values = {"text_level": "summary", "truncated": False, "published_at": "2026-09-01"}
    assert confirmation_reason(decision(result="direct", confidence=0.99), TARGET,
                               **{**values, **changes}) is None


@pytest.mark.parametrize("payload,reason", [
    ({"decisions": []}, "target_missing"),
    ({"relations": []}, "decisions_shape_invalid"),
    ({"decisions": [decision(), decision()]}, "target_duplicated"),
    ({"decisions": [decision(target_id="unknown")]}, "target_invalid"),
    ({"decisions": [decision(result="direct", quote="invented")]}, "quote_invalid"),
    ({"decisions": [decision(confidence=float("nan"))]}, "confidence_invalid"),
    ({"decisions": [decision(confidence=True)]}, "confidence_invalid"),
])
def test_invalid_output_never_becomes_coverage(payload, reason):
    valid, errors = processor.validate_decisions(json.dumps(payload), targets=[TARGET], article_text="Solar")
    assert not valid and errors[("domain", "a")] == reason


def test_truncated_source_cannot_support_global_no_relation():
    valid, errors = processor.validate_decisions(json.dumps({"decisions": [decision()]}),
                                                targets=[TARGET], article_text="Solar", truncated=True)
    assert not valid and errors[("domain", "a")] == "negative_on_truncated_text"


def test_new_task_has_prompt_and_actual_provider_slot_permissions():
    from app.llm.prompts import bind_task_contract
    assert bind_task_contract(LLMTask(task_type="news_object_match_v1", messages=[])).schema_version == "news_object_match_schema_v2"
    config = yaml.safe_load((Path(__file__).resolve().parents[3] / "config/llm_routing.yaml").read_text(encoding="utf-8"))
    assert all("news_object_match_v1" in rule["tasks"] for rule in config["routing"])
    slots = {slot["slot_id"]: slot for slot in config["llm_runtime"]["key_slots"]}
    assert all("news_object_match_v1" in slots[identity]["task_types"] for identity in ("agnes_primary", "deepseek_flash", "glm_batch"))


def test_overlapping_processors_do_not_call_llm_twice(runtime, monkeypatch):
    calls, _ = runtime
    identity = article()
    Task, Router, _ = processor.load_shared_router()
    nested_results = []

    class OverlappingRouter:
        def run_task(self, task):
            nested_results.append(processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF))
            return Router().run_task(task)

    monkeypatch.setattr(processor, "load_shared_router", lambda: (Task, OverlappingRouter, None))
    result = processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    assert result["status"] == "succeeded" and len(calls) == 1
    assert nested_results[0]["status"] == "partial"
    assert nested_results[0]["counts"]["in_progress_count"] == 1
    assert get_match(identity, "domain", "a")["attempt_count"] == 1


def test_lost_claim_does_not_write_an_orphan_relation(runtime, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.domains import catalog
    from app.news_policy import matching_repository

    _, answers = runtime
    monkeypatch.setattr(catalog, "load_domain_config", lambda identity: {"domain": {"name": "Solar"}})
    identity = article()
    clock = datetime(2026, 10, 7, 10, tzinfo=timezone.utc)
    monkeypatch.setattr(matching_repository, "_now", lambda: clock)
    Task, Router, _ = processor.load_shared_router()
    answers.append({"decisions": [decision(result="direct")]})

    class LateRouter:
        def run_task(self, task):
            nonlocal clock
            clock += timedelta(seconds=matching_repository.CLAIM_LEASE_SECONDS)
            matching_repository.claim_match(
                news_id=identity, target_type="domain", target_id="a", owner="new-worker",
                input_hash="new-payload", text_level="full_text", prompt_version="v1", schema_version="v1")
            return Router().run_task(task)

    monkeypatch.setattr(processor, "load_shared_router", lambda: (Task, LateRouter, None))
    result = processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    assert result["status"] == "partial" and result["counts"]["claim_lost_count"] == 1
    assert get_match(identity, "domain", "a")["task_id"] == "new-worker"
    conn = connection.get_conn()
    assert conn.execute("SELECT COUNT(*) FROM evidence_relation_v2").fetchone()[0] == 0
    conn.close()


def test_failed_match_commit_rolls_back_relation_and_review_event(runtime, monkeypatch):
    _, answers = runtime
    from app.domains import catalog
    monkeypatch.setattr(catalog, "load_domain_config", lambda identity: {"domain": {"name": "Solar"}})
    identity = article()
    conn = connection.get_conn()
    conn.execute("""CREATE TRIGGER reject_match_success BEFORE UPDATE ON news_object_match_v2
                    WHEN NEW.processing_status='succeeded'
                    BEGIN SELECT RAISE(ABORT, 'simulated commit failure'); END""")
    conn.commit()
    conn.close()
    answers.append({"decisions": [decision(result="direct")]})
    result = processor.process_matching_work(scopes=SCOPES, cutoff_at=CUTOFF)
    assert result["status"] == "partial"
    assert get_match(identity, "domain", "a")["processing_status"] == "failed"
    conn = connection.get_conn()
    assert conn.execute("SELECT COUNT(*) FROM evidence_relation_v2").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM evidence_relation_review_event_v2").fetchone()[0] == 0
    conn.close()
