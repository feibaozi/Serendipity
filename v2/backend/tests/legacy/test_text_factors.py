import json
import sqlite3
import pytest


def _mixed_sample(tmp_path, monkeypatch, *, positive_horizon="short", negative_horizon="short"):
    _setup_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute("DELETE FROM text_interpretation_snapshot_v2 WHERE snapshot_id <> 'snap_current'")
    payload = json.loads(conn.execute("SELECT feature_json FROM text_interpretation_snapshot_v2 WHERE snapshot_id='snap_current'").fetchone()[0])
    payload["features"]["direction"] = "mixed"
    payload["effects"] = [{"direction": direction, "mechanism": direction, "statement": direction + " impact",
        "time_horizon": horizon, "confidence": 1.0, "uncertainty": 0.0, "impact_strength": 0.75,
        "quote": "Solar",
        "evidence_ids": ["ev_current"], "hypothesis": True}
        for direction, horizon in (("positive", positive_horizon), ("negative", negative_horizon))]
    conn.execute("UPDATE text_interpretation_snapshot_v2 SET direction='mixed',feature_json=? WHERE snapshot_id='snap_current'", (json.dumps(payload),))
    conn.commit()
    conn.close()
    return payload


def test_mixed_preserves_two_pressures_and_single_event_budget(tmp_path, monkeypatch):
    _mixed_sample(tmp_path, monkeypatch)
    item = calculate_text_evidence_scores(as_of="2026-09-10", target_type="domain", target_id="solar_pv")["items"][0]
    assert item["positive_pressure"] > 0 and item["negative_pressure"] > 0
    assert item["net_pressure"] == 0 and item["conflict_ratio"] == 1
    assert item["directional_state"] == "balanced_conflict"
    assert item["unresolved_direction_count"] == 0
    assert item["event_count"] == 1 and item["snapshot_count"] == 1
    component = item["components"][0]
    assert item["gross_pressure"] == pytest.approx(component["base_strength"] * component["uncertainty_adjustment"], abs=1e-6)


def test_mixed_effects_decay_separately_without_reinterpreting(tmp_path, monkeypatch):
    _mixed_sample(tmp_path, monkeypatch, negative_horizon="long")
    first = calculate_text_evidence_scores(as_of="2026-09-10", target_type="domain", target_id="solar_pv")["items"][0]
    later = calculate_text_evidence_scores(as_of="2026-09-17", target_type="domain", target_id="solar_pv")["items"][0]
    assert later["positive_pressure"] == pytest.approx(first["positive_pressure"] / 2, abs=1e-6)
    assert later["negative_pressure"] == pytest.approx(first["negative_pressure"] * 0.5 ** (7 / 60), abs=1e-6)
    assert later["net_pressure"] < 0
    assert later["source_snapshot_ids"] == first["source_snapshot_ids"]


def test_mixed_uses_strength_not_effect_count_and_summary_shares_pressures(tmp_path, monkeypatch):
    from app.evidence.impact_summary import build_text_impact_summary

    payload = _mixed_sample(tmp_path, monkeypatch)
    payload["effects"][1]["impact_strength"] = 0.25
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute("UPDATE text_interpretation_snapshot_v2 SET feature_json=? WHERE snapshot_id='snap_current'", (json.dumps(payload),))
    conn.commit()
    conn.close()
    item = calculate_text_evidence_scores(as_of="2026-09-10", target_type="domain", target_id="solar_pv")["items"][0]
    assert item["positive_pressure"] == pytest.approx(3 * item["negative_pressure"], abs=1e-6)
    summary = build_text_impact_summary(as_of="2026-09-10", target_type="domain", target_id="solar_pv")
    assert len(summary["supporting_evidence"]) == 1
    assert len(summary["constraining_evidence"]) == 1
    assert summary["supporting_evidence"][0]["relation_id"] == summary["constraining_evidence"][0]["relation_id"]
    assert summary["headline"]["positive_pressure"] == item["positive_pressure"]


@pytest.mark.parametrize("change", ["missing", "one_side", "wrong_reference", "bad_confidence", "duplicate", "missing_strength"])
def test_mixed_effect_validation_and_duplicate_budget(tmp_path, monkeypatch, change):
    payload = _mixed_sample(tmp_path, monkeypatch)
    original = calculate_text_evidence_scores(as_of="2026-09-10", target_type="domain", target_id="solar_pv")["items"][0]
    if change == "missing":
        payload.pop("effects")
    elif change == "one_side":
        payload["effects"].pop()
    elif change == "wrong_reference":
        payload["effects"][0]["evidence_ids"] = ["other"]
    elif change == "bad_confidence":
        payload["effects"][0]["confidence"] = True
    elif change == "missing_strength":
        payload["effects"][0].pop("impact_strength")
    else:
        payload["effects"].append(dict(payload["effects"][0]))
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute("UPDATE text_interpretation_snapshot_v2 SET feature_json=? WHERE snapshot_id='snap_current'", (json.dumps(payload),))
    conn.commit()
    conn.close()
    item = calculate_text_evidence_scores(as_of="2026-09-10", target_type="domain", target_id="solar_pv")["items"][0]
    if change == "duplicate":
        assert item["gross_pressure"] == original["gross_pressure"]
    else:
        assert item["unresolved_direction_count"] == 1
        assert item["quality_status"] == "partial"
        assert "mixed_directional_effects" in item["missing_inputs"]
        assert item["gross_pressure"] == 0


from app.evidence.text_factors import list_text_factor_preview
from app.evidence.text_scores import (
    calculate_text_evidence_scores,
)


def _setup_db(tmp_path, monkeypatch):
    db_path = tmp_path / "text-factors.db"

    def connect():
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        return conn

    conn = connect()
    conn.executescript(
        """
        CREATE TABLE evidence_relation_v2 (
            relation_id TEXT PRIMARY KEY,
            review_status TEXT NOT NULL,
            target_type TEXT NOT NULL DEFAULT 'domain',
            target_id TEXT NOT NULL DEFAULT 'solar_pv',
            evidence_id TEXT NOT NULL DEFAULT 'ev_default',
            match_method TEXT NOT NULL DEFAULT 'rule',
            confidence REAL NOT NULL DEFAULT 0.0,
            valid_from TEXT,
            created_at TEXT NOT NULL DEFAULT '2026-09-10'
        );
        CREATE TABLE news_object_match_v2 (
            relation_id TEXT, match_result TEXT, processing_status TEXT, decided_at TEXT, schema_version TEXT
        );
        CREATE TABLE evidence_relation_relevance_v2 (
            relation_id TEXT PRIMARY KEY,
            relevance_class TEXT NOT NULL,
            rule_version TEXT NOT NULL,
            reason_code TEXT NOT NULL,
            evidence_terms_json TEXT NOT NULL DEFAULT '[]',
            evaluated_at TEXT NOT NULL
        );
        CREATE TABLE evidence_relation_review_event_v2 (
            review_event_id TEXT PRIMARY KEY,
            relation_id TEXT NOT NULL,
            review_status TEXT NOT NULL,
            effective_at TEXT NOT NULL,
            reviewer_kind TEXT NOT NULL,
            review_reason TEXT NOT NULL DEFAULT '',
            replacement_relation_id TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TRIGGER fixture_direct_relation_relevance
        AFTER INSERT ON evidence_relation_v2
        WHEN NEW.review_status = 'confirmed'
        BEGIN
            INSERT OR REPLACE INTO evidence_relation_relevance_v2
            (relation_id, relevance_class, rule_version, reason_code, evidence_terms_json, evaluated_at)
            VALUES (NEW.relation_id, 'direct', 'relation_relevance_v1', 'fixture_direct', '[]', '2026-09-10T00:00:00+00:00');
        END;
        CREATE TABLE text_interpretation_snapshot_v2 (
            snapshot_id TEXT PRIMARY KEY,
            relation_id TEXT NOT NULL,
            evidence_id TEXT NOT NULL,
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            as_of TEXT,
            event_date TEXT,
            feature_json TEXT NOT NULL,
            confidence REAL NOT NULL,
            uncertainty REAL NOT NULL,
            direction TEXT NOT NULL,
            transmission_stage TEXT NOT NULL,
            evidence_quality TEXT NOT NULL,
            review_status TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            schema_version TEXT NOT NULL,
            status TEXT NOT NULL,
            source_evidence_ids_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE trade_calendar_v2 (
            trade_date TEXT NOT NULL,
            market TEXT NOT NULL,
            is_open INTEGER NOT NULL,
            source_id TEXT NOT NULL,
            fetched_at TEXT NOT NULL,
            data_version TEXT NOT NULL,
            quality_status TEXT NOT NULL,
            raw_json TEXT NOT NULL,
            UNIQUE (trade_date, market, source_id)
        );
        CREATE TABLE raw_evidence_v2 (
            evidence_id TEXT PRIMARY KEY,
            evidence_type TEXT,
            published_at TEXT,
            fetched_at TEXT,
            llm_extract_json TEXT NOT NULL DEFAULT '{}'
        );
        CREATE TABLE news_policy_raw_v2 (
            news_id TEXT PRIMARY KEY,
            published_at TEXT,
            fetched_at TEXT
        );
        CREATE TABLE news_intake_state_v2 (
            news_id TEXT PRIMARY KEY,
            first_seen_at TEXT NOT NULL,
            lifecycle_status TEXT NOT NULL,
            expired_at TEXT
        );
        """
    )
    conn.executemany(
        "INSERT INTO evidence_relation_v2 (relation_id, review_status) VALUES (?, ?)",
        [
            ("rel_confirmed", "confirmed"),
            ("rel_candidate", "candidate"),
            ("rel_llm_confirmed", "confirmed"),
        ],
    )
    conn.executemany(
        """INSERT INTO evidence_relation_review_event_v2
        (review_event_id, relation_id, review_status, effective_at, reviewer_kind, created_at)
        VALUES (?, ?, ?, ?, 'test', ?)""",
        [
            ("review_confirmed_candidate", "rel_confirmed", "candidate", "2026-09-09T08:00:00+00:00", "2026-09-09T08:00:00+00:00"),
            ("review_confirmed_yes", "rel_confirmed", "confirmed", "2026-09-09T09:00:00+00:00", "2026-09-09T09:00:00+00:00"),
            ("review_candidate", "rel_candidate", "candidate", "2026-09-09T08:00:00+00:00", "2026-09-09T08:00:00+00:00"),
            ("review_llm_candidate", "rel_llm_confirmed", "candidate", "2026-09-09T08:00:00+00:00", "2026-09-09T08:00:00+00:00"),
            ("review_llm_confirmed", "rel_llm_confirmed", "confirmed", "2026-09-09T09:00:00+00:00", "2026-09-09T09:00:00+00:00"),
        ],
    )
    conn.executemany(
        "INSERT INTO trade_calendar_v2 VALUES (?, 'CN_A_SHARE', 1, 'test/calendar', '2026-09-10', 'test', 'verified', '{}')",
        [("2026-09-10",), ("2026-09-11",)],
    )
    conn.execute(
        "UPDATE evidence_relation_v2 SET target_id='ai_hardware', evidence_id='ev_llm', match_method='llm_proposal' WHERE relation_id='rel_llm_confirmed'"
    )
    payload = {
        "features": {
            "relevance": 0.8,
            "novelty": 0.6,
            "credibility": 0.9,
            "persistence": 0.4,
            "impact_scope": "domain",
            "direction": "positive",
            "transmission_stage": "demand",
            "evidence_quality": "high",
            "time_horizon": "short",
        },
        "confidence": 0.7,
        "uncertainty": 0.2,
    }
    rows = [
        (
            "snap_current",
            "rel_confirmed",
            "ev_current",
            "2026-09-10",
            "2026-09-10",
            "2026-09-10T10:00:00",
        ),
        (
            "snap_future",
            "rel_confirmed",
            "ev_future",
            "2026-09-11",
            "2026-09-11",
            "2026-09-11T10:00:00",
        ),
        (
            "snap_temporal_invalid",
            "rel_confirmed",
            "ev_temporal_invalid",
            "2026-09-10",
            "2026-09-11",
            "2026-09-10T11:00:00",
        ),
        (
            "snap_candidate",
            "rel_candidate",
            "ev_candidate",
            "2026-09-10",
            "2026-09-10",
            "2026-09-10T10:00:00",
        ),
    ]
    for snapshot_id, relation_id, evidence_id, as_of, event_date, created_at in rows:
        conn.execute(
            """INSERT INTO text_interpretation_snapshot_v2 VALUES
            (?, ?, ?, 'domain', 'solar_pv', ?, ?, ?, 0.7, 0.2,
             'positive', 'demand', 'high', 'unreviewed',
             'impact_mechanism_v2', 'impact_mechanism_schema_v2', 'generated', ?, ?)""",
            (
                snapshot_id,
                relation_id,
                evidence_id,
                as_of,
                event_date,
                json.dumps(payload),
                json.dumps([evidence_id]),
                created_at,
            ),
        )
    news_sources = [
        ("ev_current", "news_current", "2026-09-10", "2026-09-10"),
        ("ev_future", "news_future", "2026-09-11", "2026-09-11"),
        ("ev_temporal_invalid", "news_future_event", "2026-09-10", "2026-09-10"),
    ]
    for evidence_id, news_id, published_at, first_seen_at in news_sources:
        conn.execute(
            "INSERT INTO raw_evidence_v2 VALUES (?, 'news_policy_article', ?, ?, ?)",
            (
                evidence_id,
                published_at,
                f"{first_seen_at}T12:00:00",
                json.dumps({"source_news_id": news_id}),
            ),
        )
        conn.execute(
            "INSERT INTO news_policy_raw_v2 VALUES (?, ?, ?)",
            (news_id, published_at, f"{first_seen_at}T12:00:00"),
        )
        conn.execute(
            "INSERT INTO news_intake_state_v2 VALUES (?, ?, 'active', NULL)",
            (news_id, f"{first_seen_at}T12:00:00"),
        )
    conn.execute("UPDATE evidence_relation_v2 SET evidence_id='ev_current' WHERE relation_id='rel_confirmed'")
    conn.execute(
        "INSERT INTO news_object_match_v2 SELECT r.relation_id, 'direct', 'succeeded', "
        "e.published_at, 'news_object_match_schema_v1' FROM evidence_relation_v2 r "
        "JOIN raw_evidence_v2 e ON e.evidence_id=r.evidence_id "
        "WHERE e.evidence_type='news_policy_article'"
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr("app.evidence.text_factors.get_conn", connect)
    monkeypatch.setattr("app.evidence.text_factors.init_db", lambda: None)


    monkeypatch.setattr("app.evidence.text_scores.get_conn", connect)
    monkeypatch.setattr("app.evidence.text_scores.init_db", lambda: None)


@pytest.mark.parametrize("late_field", ["interpretation", "match", "first_seen", "review"])
def test_factor_preview_and_score_share_exact_visibility(tmp_path, monkeypatch, late_field):
    _setup_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute("DELETE FROM text_interpretation_snapshot_v2 WHERE snapshot_id='snap_temporal_invalid'")
    updates = {
        "interpretation": "UPDATE text_interpretation_snapshot_v2 SET created_at=? WHERE snapshot_id='snap_current'",
        "match": "UPDATE news_object_match_v2 SET decided_at=? WHERE relation_id='rel_confirmed'",
        "first_seen": "UPDATE news_intake_state_v2 SET first_seen_at=? WHERE news_id='news_current'",
        "review": "UPDATE evidence_relation_review_event_v2 SET created_at=? WHERE review_event_id='review_confirmed_yes'",
    }
    conn.execute(updates[late_field], ("2026-09-10T12:00:00.000001+00:00",))
    conn.commit()
    conn.close()
    for cutoff, count in (("2026-09-10T12:00:00+00:00", 0), ("2026-09-10T12:00:00.000002+00:00", 1)):
        preview = list_text_factor_preview(as_of="2026-09-10", target_id="solar_pv", cutoff_at=cutoff, limit=1)
        score = calculate_text_evidence_scores(as_of="2026-09-10", target_id="solar_pv", cutoff_at=cutoff)
        assert preview["total"] == score["eligible_snapshot_count"] == count
        assert len(preview["items"]) == count


def test_text_factor_preview_is_confirmed_and_as_of_bounded(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)

    result = list_text_factor_preview(target_type="domain", target_id="solar_pv", as_of="2026-09-10")

    assert result["score_input_status"] == "preview_only"
    assert result["formal_score_impact"] is False
    assert [item["snapshot_id"] for item in result["items"]] == ["snap_current"]
    assert result["items"][0]["factor_vector"]["relevance"] == 0.8
    assert result["items"][0]["factor_vector"]["evidence_quality_value"] == 1.0
    assert result["aggregates"][0]["snapshot_count"] == 1


def test_database_score_consumes_grounded_event_groups_and_preserves_both_sources(tmp_path, monkeypatch):
    from app.evidence.event_identity import grounded_event_identity

    _setup_db(tmp_path, monkeypatch)
    quote = "甲公司于2026年9月1日签订10亿元订单。"
    identity = grounded_event_identity(dict(
        subject="甲公司", event_date="2026年9月1日", material_fact="签订10亿元订单", quote=quote,
    ), quote)
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    payload = json.loads(conn.execute(
        "SELECT feature_json FROM text_interpretation_snapshot_v2 WHERE snapshot_id='snap_current'"
    ).fetchone()[0])
    payload["event_identity"] = identity
    conn.execute("UPDATE text_interpretation_snapshot_v2 SET feature_json=? WHERE snapshot_id='snap_current'",
                 (json.dumps(payload),))
    conn.execute("INSERT INTO raw_evidence_v2 SELECT 'ev_reprint', evidence_type, published_at, fetched_at, "
                 "'{\"source_news_id\":\"news_reprint\"}' FROM raw_evidence_v2 WHERE evidence_id='ev_current'")
    conn.execute("INSERT INTO news_policy_raw_v2 SELECT 'news_reprint', published_at, fetched_at "
                 "FROM news_policy_raw_v2 WHERE news_id='news_current'")
    conn.execute("INSERT INTO news_intake_state_v2 SELECT 'news_reprint', first_seen_at, lifecycle_status, expired_at "
                 "FROM news_intake_state_v2 WHERE news_id='news_current'")
    conn.execute("INSERT INTO evidence_relation_v2 (relation_id, review_status, evidence_id) "
                 "VALUES ('rel_reprint', 'confirmed', 'ev_reprint')")
    conn.execute("INSERT INTO news_object_match_v2 SELECT 'rel_reprint', match_result, processing_status, decided_at, "
                 "schema_version FROM news_object_match_v2 WHERE relation_id='rel_confirmed'")
    conn.execute("INSERT INTO evidence_relation_review_event_v2 SELECT 'review_reprint', 'rel_reprint', "
                 "review_status, effective_at, reviewer_kind, review_reason, replacement_relation_id, created_at "
                 "FROM evidence_relation_review_event_v2 WHERE review_event_id='review_confirmed_yes'")
    conn.execute("INSERT INTO text_interpretation_snapshot_v2 SELECT 'snap_reprint', 'rel_reprint', 'ev_reprint', "
                 "target_type, target_id, as_of, event_date, feature_json, confidence, uncertainty, direction, "
                 "transmission_stage, evidence_quality, review_status, prompt_version, schema_version, status, "
                 "'[\"ev_reprint\"]', '2026-09-10T12:00:00' FROM text_interpretation_snapshot_v2 "
                 "WHERE snapshot_id='snap_current'")
    conn.commit()
    conn.close()
    item = calculate_text_evidence_scores(as_of="2026-09-10", target_id="solar_pv")["items"][0]
    assert item["event_count"] == 1
    assert item["snapshot_count"] == 2
    assert item["duplicate_component_count"] == 1
    assert item["evidence_ids"] == ["ev_current", "ev_reprint"]
    assert next(row for row in item["components"] if row["relation_id"] == "rel_reprint")["counted_in_score"] is False


def test_text_factor_preview_uses_historical_review_state_without_current_state_fallback(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute(
        """UPDATE evidence_relation_review_event_v2
        SET effective_at='2026-09-11T09:00:00+00:00', created_at='2026-09-11T09:00:00+00:00'
        WHERE review_event_id='review_confirmed_yes'"""
    )
    conn.commit()
    conn.close()

    before_confirmation = list_text_factor_preview(
        target_type="domain", target_id="solar_pv", as_of="2026-09-10"
    )
    after_confirmation = list_text_factor_preview(
        target_type="domain", target_id="solar_pv", as_of="2026-09-11"
    )

    assert before_confirmation["items"] == []
    assert [item["snapshot_id"] for item in after_confirmation["items"]] == ["snap_current"]


def test_published_future_event_is_visible_but_future_publication_is_not(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute(
        "UPDATE text_interpretation_snapshot_v2 SET event_date='2026-09-20' WHERE snapshot_id='snap_current'"
    )
    conn.execute(
        """INSERT INTO evidence_relation_v2
        (relation_id, review_status, target_id, evidence_id, match_method, confidence)
        VALUES ('rel_future_pub', 'confirmed', 'solar_pv', 'ev_future_pub', 'rule', 0.0)"""
    )
    conn.execute(
        """INSERT INTO evidence_relation_review_event_v2
        (review_event_id, relation_id, review_status, effective_at, reviewer_kind, created_at)
        VALUES ('review_future_pub', 'rel_future_pub', 'confirmed',
                '2026-09-09T09:00:00+00:00', 'test', '2026-09-09T09:00:00+00:00')"""
    )
    conn.execute(
        """INSERT INTO text_interpretation_snapshot_v2 VALUES
        ('snap_future_pub', 'rel_future_pub', 'ev_future_pub', 'domain', 'solar_pv',
         '2026-09-10', '2026-09-01', ?, 0.7, 0.2, 'positive', 'demand', 'high',
         'unreviewed', 'impact_mechanism_v2', 'impact_mechanism_schema_v2',
         'generated', ?, '2026-09-10T10:02:00')""",
        (json.dumps({"features": {"direction": "positive"}}), json.dumps(["ev_future_pub"])),
    )
    conn.execute(
        "INSERT INTO raw_evidence_v2 VALUES ('ev_future_pub', 'news_policy_article', '2026-09-11', '2026-09-10T12:00:00', ?) ",
        (json.dumps({"source_news_id": "news_future_pub"}),),
    )
    conn.execute(
        "INSERT INTO news_policy_raw_v2 VALUES ('news_future_pub', '2026-09-11', '2026-09-10T12:00:00')"
    )
    conn.execute(
        "INSERT INTO news_intake_state_v2 VALUES ('news_future_pub', '2026-09-10T12:00:00', 'active', NULL)"
    )
    conn.commit()
    conn.close()

    result = list_text_factor_preview(target_type="domain", target_id="solar_pv", as_of="2026-09-10")
    score = calculate_text_evidence_scores(as_of="2026-09-10", target_type="domain", target_id="solar_pv")

    assert [item["snapshot_id"] for item in result["items"]] == ["snap_current"]
    assert score["eligible_snapshot_count"] == 1


def test_text_factor_queries_reject_future_observation_cutoffs(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)

    import pytest

    with pytest.raises(ValueError, match="as_of cannot be in the future"):
        list_text_factor_preview(target_type="domain", target_id="solar_pv", as_of="2099-01-01")

    with pytest.raises(ValueError, match="as_of cannot be in the future"):
        calculate_text_evidence_scores(
            target_type="domain",
            target_id="solar_pv",
            as_of="2099-01-01",
        )




def test_text_evidence_score_is_as_of_bounded_and_explainable(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)

    result = calculate_text_evidence_scores(
        as_of="2026-09-10",
        target_type="domain",
        target_id="solar_pv",
    )

    assert result["score_version"] == "text_evidence_score_v6"
    assert result["formal_score_impact"] is False
    assert result["read_only"] is True
    assert result["eligible_snapshot_count"] == 1
    assert len(result["items"]) == 1
    item = result["items"][0]
    assert item["source_snapshot_ids"] == ["snap_current"]
    assert item["score"] > 50
    assert item["quality_status"] == "complete"
    assert item["components"][0]["time_decay"] == 1.0


@pytest.mark.parametrize("late_field", ["interpretation", "relation", "match", "first_seen", "evidence", "review_created"])
def test_text_score_excludes_conclusions_not_yet_available_at_exact_cutoff(tmp_path, monkeypatch, late_field):
    _setup_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute("DELETE FROM text_interpretation_snapshot_v2 WHERE snapshot_id='snap_temporal_invalid'")
    conn.commit()
    conn.close()
    baseline = calculate_text_evidence_scores(
        as_of="2026-09-10", target_id="solar_pv", cutoff_at="2026-09-10T12:00:00+00:00",
    )
    assert baseline["eligible_snapshot_count"] == 1
    updates = {
        "interpretation": "UPDATE text_interpretation_snapshot_v2 SET created_at=? WHERE snapshot_id='snap_current'",
        "relation": "UPDATE evidence_relation_v2 SET created_at=? WHERE relation_id='rel_confirmed'",
        "match": "UPDATE news_object_match_v2 SET decided_at=? WHERE relation_id='rel_confirmed'",
        "first_seen": "UPDATE news_intake_state_v2 SET first_seen_at=? WHERE news_id='news_current'",
        "evidence": "UPDATE raw_evidence_v2 SET fetched_at=? WHERE evidence_id='ev_current'",
        "review_created": "UPDATE evidence_relation_review_event_v2 SET created_at=? WHERE review_event_id='review_confirmed_yes'",
    }
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute(updates[late_field], ("2026-09-10T12:00:00.000001+00:00",))
    conn.commit()
    conn.close()
    blocked = calculate_text_evidence_scores(
        as_of="2026-09-10", target_id="solar_pv", cutoff_at="2026-09-10T12:00:00+00:00",
    )
    assert blocked["eligible_snapshot_count"] == 0
    later = calculate_text_evidence_scores(
        as_of="2026-09-10", target_id="solar_pv", cutoff_at="2026-09-10T12:00:00.000002+00:00",
    )
    assert later["eligible_snapshot_count"] == 1


def test_text_score_keeps_prior_review_when_same_second_revision_is_later(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute(
        "INSERT INTO evidence_relation_review_event_v2 VALUES "
        "('later-rejection','rel_confirmed','rejected',?,'test','',NULL,?)",
        ("2026-09-10T12:00:00.000001+00:00", "2026-09-10T12:00:00.000001+00:00"),
    )
    conn.commit()
    conn.close()
    before = calculate_text_evidence_scores(as_of="2026-09-10", target_id="solar_pv",
                                           cutoff_at="2026-09-10T12:00:00+00:00")
    after = calculate_text_evidence_scores(as_of="2026-09-10", target_id="solar_pv",
                                          cutoff_at="2026-09-10T12:00:00.000002+00:00")
    assert before["eligible_snapshot_count"] == 1
    assert after["eligible_snapshot_count"] == 0


def test_text_score_uses_fixed_publication_cutoff_and_later_processing_time(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute("UPDATE news_policy_raw_v2 SET published_at='2026-09-10T10:00:00.000001+08:00' WHERE news_id='news_current'")
    conn.commit()
    conn.close()
    result = calculate_text_evidence_scores(
        as_of="2026-09-10", target_id="solar_pv", cutoff_at="2026-09-10T12:00:00+00:00",
        source_cutoff_at="2026-09-10T10:00:00+08:00",
    )
    assert result["eligible_snapshot_count"] == 0


@pytest.mark.parametrize("cutoff,source", [
    ("2026-09-10", None),
    ("2026-09-11T00:00:00+08:00", None),
    ("2026-09-10T10:00:00+08:00", "2026-09-10T11:00:00+08:00"),
])
def test_text_score_rejects_invalid_temporal_boundaries(tmp_path, monkeypatch, cutoff, source):
    with pytest.raises(ValueError, match="cutoff"):
        calculate_text_evidence_scores(as_of="2026-09-10", cutoff_at=cutoff, source_cutoff_at=source)


def test_text_score_preserves_read_before_same_day_expiry(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute("UPDATE news_intake_state_v2 SET lifecycle_status='expired', expired_at=? WHERE news_id='news_current'",
                 ("2026-09-10T12:00:00.000001+00:00",))
    conn.commit()
    conn.close()
    before = calculate_text_evidence_scores(as_of="2026-09-10", target_id="solar_pv",
                                           cutoff_at="2026-09-10T12:00:00+00:00")
    after = calculate_text_evidence_scores(as_of="2026-09-10", target_id="solar_pv",
                                          cutoff_at="2026-09-10T12:00:00.000001+00:00")
    assert before["eligible_snapshot_count"] == 1
    assert after["eligible_snapshot_count"] == 0


def test_text_score_excludes_relations_without_review_history(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute("DELETE FROM evidence_relation_review_event_v2 WHERE relation_id='rel_confirmed'")
    conn.commit()
    conn.close()

    result = calculate_text_evidence_scores(
        as_of="2026-09-10",
        target_type="domain",
        target_id="solar_pv",
    )

    assert result["eligible_snapshot_count"] == 0
    assert result["items"] == []
    assert result["rule"]["factor_weights"]["relevance"] == 0.25


def test_expired_raw_news_keeps_only_pre_expiry_historical_score(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute(
        "DELETE FROM text_interpretation_snapshot_v2 WHERE snapshot_id IN ('snap_future', 'snap_temporal_invalid')"
    )
    conn.execute(
        "UPDATE news_intake_state_v2 SET lifecycle_status='expired', expired_at='2026-09-11T10:00:00+08:00' "
        "WHERE news_id='news_current'"
    )
    conn.execute("DELETE FROM news_policy_raw_v2 WHERE news_id='news_current'")
    conn.commit()
    conn.close()

    before_expiry = calculate_text_evidence_scores(
        as_of="2026-09-10", target_type="domain", target_id="solar_pv"
    )
    on_expiry_date = calculate_text_evidence_scores(
        as_of="2026-09-11", target_type="domain", target_id="solar_pv"
    )

    assert before_expiry["eligible_snapshot_count"] == 1
    assert before_expiry["items"][0]["components"][0]["evidence_id"] == "ev_current"
    assert on_expiry_date["eligible_snapshot_count"] == 0


def test_score_decay_falls_back_to_first_seen_when_published_at_is_missing(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute("UPDATE raw_evidence_v2 SET published_at=NULL WHERE evidence_id='ev_current'")
    conn.execute("UPDATE news_policy_raw_v2 SET published_at=NULL WHERE news_id='news_current'")
    conn.commit()
    conn.close()

    result = calculate_text_evidence_scores(
        as_of="2026-09-11", target_type="domain", target_id="solar_pv"
    )

    component = result["items"][0]["components"][0]
    assert component["decay_anchor_date"] == "2026-09-10"
    assert component["decay_anchor_source"] == "first_seen_at"
    assert component["days_since_anchor"] == 1


def test_text_evidence_score_reuses_one_anchor_snapshot_for_later_as_of(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute(
        "UPDATE text_interpretation_snapshot_v2 SET as_of='2099-01-01', event_date='2099-01-01' WHERE snapshot_id='snap_future'"
    )
    conn.execute(
        "UPDATE text_interpretation_snapshot_v2 SET event_date='2026-09-01' WHERE snapshot_id='snap_current'"
    )
    conn.commit()
    conn.close()

    result = calculate_text_evidence_scores(
        as_of="2026-09-11",
        target_type="domain",
        target_id="solar_pv",
    )

    assert result["eligible_snapshot_count"] == 1
    component = result["items"][0]["components"][0]
    assert component["snapshot_id"] == "snap_current"
    assert component["decay_anchor_date"] == "2026-09-10"
    assert component["days_since_anchor"] == 1
    assert component["decay_half_life_days"] == 7
    assert 0.90 < component["time_decay"] < 1.0


@pytest.mark.parametrize("direction", ["positive", "negative"])
def test_single_evidence_pressure_halves_after_its_half_life(tmp_path, monkeypatch, direction):
    _setup_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute("UPDATE text_interpretation_snapshot_v2 SET as_of='2099-01-01' WHERE snapshot_id <> 'snap_current'")
    payload = json.loads(conn.execute("SELECT feature_json FROM text_interpretation_snapshot_v2 WHERE snapshot_id='snap_current'").fetchone()[0])
    payload["features"]["direction"] = direction
    conn.execute("UPDATE text_interpretation_snapshot_v2 SET direction=?, feature_json=? WHERE snapshot_id='snap_current'",
                 (direction, json.dumps(payload)))
    conn.commit()
    conn.close()
    first = calculate_text_evidence_scores(as_of="2026-09-10", target_type="domain", target_id="solar_pv")["items"][0]
    later = calculate_text_evidence_scores(as_of="2026-09-17", target_type="domain", target_id="solar_pv")["items"][0]
    pressure = f"{direction}_pressure"
    assert first[pressure] > 0
    assert later[pressure] == pytest.approx(first[pressure] / 2, abs=1e-6)
    assert abs(later["score"] - 50) == pytest.approx(abs(first["score"] - 50) / 2, abs=1e-4)
    assert later["source_snapshot_ids"] == first["source_snapshot_ids"]


def test_text_evidence_score_keeps_opposite_directions_as_conflict(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute(
        """INSERT INTO evidence_relation_v2
        (relation_id, review_status, target_id, evidence_id, match_method, confidence)
        VALUES ('rel_negative', 'confirmed', 'solar_pv', 'ev_negative', 'rule', 0.0)"""
    )
    conn.execute(
        """INSERT INTO evidence_relation_review_event_v2
        (review_event_id, relation_id, review_status, effective_at, reviewer_kind, created_at)
        VALUES ('review_negative', 'rel_negative', 'confirmed',
                '2026-09-09T09:00:00+00:00', 'test', '2026-09-09T09:00:00+00:00')"""
    )
    negative_payload = {
        "features": {
            "relevance": 0.8,
            "novelty": 0.6,
            "credibility": 0.9,
            "persistence": 0.4,
            "impact_scope": "domain",
            "direction": "negative",
            "transmission_stage": "supply",
            "evidence_quality": "high",
            "time_horizon": "short",
        },
        "confidence": 0.7,
        "uncertainty": 0.2,
    }
    conn.execute(
        """INSERT INTO text_interpretation_snapshot_v2 VALUES
        ('snap_negative', 'rel_negative', 'ev_negative', 'domain', 'solar_pv',
         '2026-09-10', '2026-09-10', ?, 0.7, 0.2,
         'negative', 'supply', 'high', 'unreviewed',
         'impact_mechanism_v2', 'impact_mechanism_schema_v2', 'generated', ?, '2026-09-10T10:01:00')""",
        (json.dumps(negative_payload), json.dumps(["ev_negative"])),
    )
    conn.commit()
    conn.close()

    result = calculate_text_evidence_scores(
        as_of="2026-09-10",
        target_type="domain",
        target_id="solar_pv",
    )

    item = result["items"][0]
    assert item["direction_distribution"] == {"positive": 1, "negative": 1}
    limited = calculate_text_evidence_scores(as_of="2026-09-10", target_type="domain", target_id="solar_pv", limit=1)
    assert limited["items"][0] == item
    assert limited["eligible_snapshot_count"] == 2
    assert item["positive_pressure"] > 0
    assert item["negative_pressure"] > 0
    assert item["gross_pressure"] > 0
    assert item["net_pressure"] == 0
    assert item["score"] == 50
    assert item["conflict_ratio"] == 1
    assert item["directional_state"] == "balanced_conflict"
    assert item["unresolved_direction_count"] == 0
    assert len(item["components"]) == 2
    assert {component["evidence_id"] for component in item["components"]} == {"ev_current", "ev_negative"}


def test_text_impact_summary_groups_object_directions_without_recounting_effects(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    positive_payload = json.loads(
        conn.execute(
            "SELECT feature_json FROM text_interpretation_snapshot_v2 WHERE snapshot_id='snap_current'"
        ).fetchone()[0]
    )
    positive_payload["effects"] = [
        {
            "direction": "positive",
            "mechanism": "需求传导",
            "statement": "需求改善可能提升订单",
            "transmission_stage": "demand",
            "impact_scope": "domain",
            "time_horizon": "short",
            "confidence": 0.7,
            "uncertainty": 0.2,
            "evidence_ids": ["ev_current"],
        },
        {
            "direction": "negative",
            "mechanism": "成本压力",
            "statement": "原料价格上涨可能压缩利润",
            "transmission_stage": "supply",
            "impact_scope": "domain",
            "time_horizon": "medium",
            "confidence": 0.6,
            "uncertainty": 0.3,
            "evidence_ids": ["ev_current"],
        },
    ]
    conn.execute(
        "UPDATE text_interpretation_snapshot_v2 SET feature_json=? WHERE snapshot_id='snap_current'",
        (json.dumps(positive_payload),),
    )
    conn.execute(
        """INSERT INTO evidence_relation_v2
        (relation_id, review_status, target_id, evidence_id, match_method, confidence)
        VALUES ('rel_negative', 'confirmed', 'solar_pv', 'ev_negative', 'rule', 0.0)"""
    )
    conn.execute(
        """INSERT INTO evidence_relation_review_event_v2
        (review_event_id, relation_id, review_status, effective_at, reviewer_kind, created_at)
        VALUES ('review_negative_summary', 'rel_negative', 'confirmed',
                '2026-09-09T09:00:00+00:00', 'test', '2026-09-09T09:00:00+00:00')"""
    )
    negative_payload = dict(positive_payload)
    negative_payload["features"] = dict(negative_payload["features"])
    negative_payload["features"]["direction"] = "negative"
    negative_payload["effects"] = [
        {
            "direction": "negative",
            "mechanism": "供给约束",
            "statement": "供给收缩可能抬升成本",
            "transmission_stage": "supply",
            "impact_scope": "domain",
            "time_horizon": "medium",
            "confidence": 0.7,
            "uncertainty": 0.2,
            "evidence_ids": ["ev_negative"],
        }
    ]
    conn.execute(
        """INSERT INTO text_interpretation_snapshot_v2 VALUES
        ('snap_negative', 'rel_negative', 'ev_negative', 'domain', 'solar_pv',
         '2026-09-10', '2026-09-10', ?, 0.7, 0.2, 'negative', 'supply', 'high',
         'unreviewed', 'impact_mechanism_v2', 'impact_mechanism_schema_v2',
         'generated', ?, '2026-09-10T10:01:00')""",
        (json.dumps(negative_payload), json.dumps(["ev_negative"])),
    )
    conn.commit()
    conn.close()

    from app.evidence import impact_summary, text_factors

    monkeypatch.setattr(impact_summary, "get_conn", text_factors.get_conn)
    monkeypatch.setattr(impact_summary, "init_db", lambda: None)
    formal_calls = []
    original_formal_input = impact_summary.build_text_formal_input

    def tracked_formal_input(**kwargs):
        formal_calls.append(kwargs)
        return original_formal_input(**kwargs)

    monkeypatch.setattr(impact_summary, "build_text_formal_input", tracked_formal_input)
    result = impact_summary.build_text_impact_summary(
        as_of="2026-09-10",
        target_type="domain",
        target_id="solar_pv",
    )

    assert result["summary_version"] == "text_impact_summary_v1"
    assert formal_calls == [{
        "as_of": "2026-09-10",
        "target_type": "domain",
        "target_id": "solar_pv",
        "limit": 5000,
    }]
    assert result["input_contract_version"] == "text_formal_input_v2"
    assert result["input_propagation_mode"] == "deterministic_anchor_decay"
    assert result["input_llm_calls"] == 0
    assert result["input_formal_score_impact"] is False
    assert result["formal_score_impact"] is False
    assert len(result["supporting_evidence"]) == 1
    assert len(result["constraining_evidence"]) == 1
    assert result["headline"]["directional_state"] == "balanced_conflict"
    assert result["mechanism_distribution"] == {"demand": 1, "supply": 2}
    assert len(result["supporting_evidence"][0]["mechanisms"]) == 2






def test_text_factor_preview_excludes_legacy_schema_and_missing_as_of(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute(
        "UPDATE text_interpretation_snapshot_v2 SET schema_version='impact_mechanism_schema_v1' "
        "WHERE snapshot_id IN ('snap_current', 'snap_temporal_invalid')"
    )
    conn.execute("UPDATE text_interpretation_snapshot_v2 SET as_of=NULL WHERE snapshot_id='snap_future'")
    conn.commit()
    conn.close()

    result = list_text_factor_preview(target_type="domain", target_id="solar_pv")

    assert result["items"] == []
    assert result["total"] == 0



def test_text_factor_comparison_distinguishes_keyword_and_semantic_paths(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)

    from app.evidence.text_factors import compare_text_factor_coverage

    result = compare_text_factor_coverage(as_of="2026-09-10")
    rows = {(item["target_type"], item["target_id"]): item for item in result["items"]}

    assert result["read_only"] is True
    assert result["formal_score_impact"] is False
    assert rows[("domain", "solar_pv")]["assessment"] == "keyword_only"
    assert rows[("domain", "ai_hardware")]["assessment"] == "semantic_increment"
    assert rows[("domain", "ai_hardware")]["llm_relation_count"] == 1


def test_text_factor_comparison_counts_interpreted_relations_once(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)

    conn = sqlite3.connect(tmp_path / "text-factors.db")
    conn.execute(
        """
        INSERT INTO text_interpretation_snapshot_v2 VALUES
        (?, ?, ?, 'domain', 'ai_hardware', ?, ?, ?, 0.7, 0.2,
         'positive', 'demand', 'high', 'unreviewed',
         'impact_mechanism_v2', 'impact_mechanism_schema_v2', 'generated', ?, ?)
        """,
        (
            "snap_llm_retry",
            "rel_llm_confirmed",
            "ev_llm_retry",
            "2026-09-10",
            "2026-09-10",
            json.dumps({"features": {"relevance": 0.7}}),
            json.dumps(["ev_llm_retry"]),
            "2026-09-10T11:00:00",
        ),
    )
    conn.execute(
        """
        INSERT INTO text_interpretation_snapshot_v2 VALUES
        (?, ?, ?, 'domain', 'ai_hardware', ?, ?, ?, 0.7, 0.2,
         'positive', 'demand', 'high', 'unreviewed',
         'impact_mechanism_v2', 'impact_mechanism_schema_v2', 'generated', ?, ?)
        """,
        (
            "snap_llm_retry_2",
            "rel_llm_confirmed",
            "ev_llm_retry_2",
            "2026-09-10",
            "2026-09-10",
            json.dumps({"features": {"relevance": 0.6}}),
            json.dumps(["ev_llm_retry_2"]),
            "2026-09-10T12:00:00",
        ),
    )
    conn.commit()
    conn.close()

    from app.evidence.text_factors import compare_text_factor_coverage

    result = compare_text_factor_coverage(as_of="2026-09-10")
    ai_hardware = next(item for item in result["items"] if item["target_id"] == "ai_hardware")
    assert ai_hardware["llm_relation_count"] == 1
    assert ai_hardware["interpretation_count"] == 1
