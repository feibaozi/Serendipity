import json

import pytest

from app.api.research_team_local_reviewer import _contract
from app.research_lab import team_alignment as alignment
from test_research_lab_data_registration import commit, e


QUESTION = "银行与科技的同窗比较，需要先核对哪些口径？"
PRIVATE = "PRIVATE_LOCAL_ALIGNMENT_918"


@pytest.fixture
def aligned(e):
    project = e.f.create(QUESTION, commit(e)["dataset_id"])
    e.f.answer(project, "采用同窗比较；" + PRIVATE, expected_epoch=0, targets=["narrative.purpose"])
    materials = dict(dataset="Synthetic catalogue of two price series.")
    return e, project, materials


def reply(packet, *, quote="同窗比较", source="_question", include=True):
    return dict(supplement=dict(binding=packet["scope_binding"], details=dict(observation_unit=[
        dict(origin="user_explicit", value="同窗比较", evidence=[dict(turn_id="t1", quote="同窗比较")],
             rationale="Only local rationale " + PRIVATE)]), ambiguities=[]),
        projections=[dict(detail_role="observation_unit", detail_index=0,
                          source_ref=source, approved_quote=quote)] if include else [])


def test_local_lead_reads_answer_but_outbound_projection_only_has_approved_quotes(aligned):
    e, project, materials = aligned
    initial = alignment.enqueue(e.ws.root, project, materials)
    seen = []

    def local(role, ticket, packet):
        seen.append(ticket)
        assert role == "lead" and PRIVATE in json.dumps(packet, ensure_ascii=False)
        schema, fixed, messages = _contract(role, ticket, packet)
        assert schema is alignment.AlignmentReply and not fixed
        assert "t1" in str(messages)
        return reply(packet)

    assert alignment.consume(e.ws.root, project, materials, local)
    saved = alignment.status(e.ws.root, project, materials)
    assert saved["state"] == "returned" and PRIVATE in json.dumps(saved["raw"], ensure_ascii=False)
    projected = alignment.projection(e.ws.root, project, materials)
    assert "同窗比较" in projected and PRIVATE not in projected
    assert "evidence" not in projected and "rationale" not in projected
    assert alignment.projection(e.ws.root, project, materials | {"_question": QUESTION}) == projected
    assert alignment.enqueue(e.ws.root, project, materials)["ticket"] == initial["ticket"]
    assert not alignment.consume(e.ws.root, project, materials, local)
    assert len(seen) == 1


@pytest.mark.parametrize("change", ["private_quote", "foreign_source", "wrong_binding", "wrong_detail", "bad_turn"])
def test_wrong_or_private_projection_is_rejected_and_raw_stays_local(aligned, change):
    e, project, materials = aligned
    alignment.enqueue(e.ws.root, project, materials)

    def local(role, ticket, packet):
        raw = reply(packet)
        if change == "private_quote":
            raw["projections"][0]["approved_quote"] = PRIVATE
        elif change == "foreign_source":
            raw["projections"][0]["source_ref"] = "answers"
        elif change == "wrong_binding":
            raw["supplement"]["binding"] = "wrong"
        elif change == "wrong_detail":
            raw["projections"][0]["detail_index"] = 1
        else:
            raw["supplement"]["details"]["observation_unit"][0]["evidence"][0]["turn_id"] = "t0"
        return raw

    assert alignment.consume(e.ws.root, project, materials, local)
    assert alignment.status(e.ws.root, project, materials)["state"] == "rejected"
    assert alignment.projection(e.ws.root, project, materials) is None


def test_unprojectable_local_detail_remains_local_without_permission_inference(aligned):
    e, project, materials = aligned
    alignment.enqueue(e.ws.root, project, materials)
    assert alignment.consume(e.ws.root, project, materials, lambda role, ticket, packet: reply(packet, include=False))
    saved = alignment.status(e.ws.root, project, materials)
    assert saved["state"] == "returned" and saved["unprojected"]
    assert saved["authorized_to_execute"] is False and alignment.projection(e.ws.root, project, materials) is None


def test_answer_changed_during_local_review_preserves_stale_raw_and_excludes_projection(aligned):
    e, project, materials = aligned
    issued = alignment.enqueue(e.ws.root, project, materials)

    def local(role, ticket, packet):
        e.f.answer(project, "仍需核对口径。", expected_epoch=1, targets=["narrative.purpose"])
        return reply(packet)

    assert alignment.consume(e.ws.root, project, materials, local)
    with alignment.dialogue.connection(e.ws.root) as db:
        saved = alignment._rows(db, project, issued["ticket"])[-1]["event"]
    assert saved["op"] == "rejected" and saved["reason"] == "local_alignment_context_changed"
    assert PRIVATE in json.dumps(saved["raw"])
    assert alignment.projection(e.ws.root, project, materials) is None


def test_unavailable_or_unknown_local_review_never_bounces_to_cloud(aligned):
    e, project, materials = aligned
    alignment.enqueue(e.ws.root, project, materials)
    assert not alignment.consume(e.ws.root, project, materials, None)
    assert alignment.status(e.ws.root, project, materials)["state"] == "pending"
    calls = []

    def uncertain(role, ticket, packet):
        calls.append(ticket)
        raise TimeoutError("Local transport is unknown.")

    with pytest.raises(TimeoutError):
        alignment.consume(e.ws.root, project, materials, uncertain)
    assert alignment.status(e.ws.root, project, materials)["state"] == "needs_reconciliation"
    assert not alignment.consume(e.ws.root, project, materials, uncertain)
    assert len(calls) == 1


def interpreted_reply(packet, value, *, content_kind="research_intent", origin="lead_interpretation"):
    return dict(supplement=dict(binding=packet["scope_binding"], details=dict(minimum_delivery=[
        dict(origin="suggested", value=value,
             evidence=[dict(turn_id="t1", quote="同窗比较")],
             rationale="Local lead interpretation, including " + PRIVATE)]), ambiguities=[]),
        projections=[dict(detail_role="minimum_delivery", detail_index=0, origin=origin,
                          content_kind=content_kind, normalized_value=value)], local_only=[])


@pytest.mark.parametrize("value", ["比较后1、5、20日的差异。", "比较后1,5,20日的差异。",
                                   "分别比较1.5倍、2倍与3倍阈值。", "区分09:30–10:00与10:00–收盘窗口。"])
def test_new_intent_opinion_can_express_windows_beyond_approved_quote_vocabulary(aligned, value):
    e, project, materials = aligned
    assert value not in QUESTION and value not in materials["dataset"]
    alignment.enqueue(e.ws.root, project, materials)
    assert alignment.consume(e.ws.root, project, materials, lambda role, ticket, packet: interpreted_reply(packet, value))
    saved = alignment.status(e.ws.root, project, materials)
    assert saved["state"] == "returned"
    projected = json.loads(alignment.projection(e.ws.root, project, materials))
    opinion, = projected["excerpts"]
    assert opinion == dict(detail_role="minimum_delivery", origin="lead_interpretation",
                           content_kind="research_intent", normalized_value=value)
    assert projected["partial"] is False and not projected["pending_targets"]
    assert PRIVATE not in json.dumps(projected) and "user_confirmed" not in json.dumps(projected)


@pytest.mark.parametrize("value,kind", [
    ("C:\\private\\quotes.csv", "research_intent"),
    ("/home/private/quotes.csv", "research_intent"),
    ("https://private.example/quotes.csv", "research_intent"),
    ("[1.1, 1.2, 1.3]", "research_intent"),
    ('{"close": [1, 2, 3]}', "research_intent"),
    ("1.1,1.2,1.3", "research_intent"),
    ("日期,收盘\n2026-11-27,10.5", "research_intent"),
    ("日期\t价格\n2026-11-27\t10.5", "research_intent"),
    ("已经观察到显著上涨。", "observation_data"),
    ("私有成交明细。", "private_material"),
    ("增加一个未获准数据源。", "scope_change"),
])
def test_paths_rows_arrays_and_non_intent_categories_stay_out_of_opinion_projection(aligned, value, kind):
    e, project, materials = aligned
    alignment.enqueue(e.ws.root, project, materials)
    alignment.consume(e.ws.root, project, materials,
                      lambda role, ticket, packet: interpreted_reply(packet, value, content_kind=kind))
    assert alignment.status(e.ws.root, project, materials)["state"] == "rejected"
    assert alignment.projection(e.ws.root, project, materials) is None


def test_private_side_detail_can_remain_local_while_needed_intent_is_projected(aligned):
    e, project, materials = aligned
    alignment.enqueue(e.ws.root, project, materials)

    def local(role, ticket, packet):
        raw = interpreted_reply(packet, "按多个窗口比较并说明限制。")
        raw["supplement"]["details"]["observation_unit"] = [
            dict(origin="suggested", value="Private evidence " + PRIVATE,
                 evidence=[dict(turn_id="t1", quote="同窗比较")], rationale="Local unresolved evidence.")]
        raw["local_only"] = [dict(detail_role="observation_unit", detail_index=0,
                                   classification="private_material", reason="Keep this evidence local " + PRIVATE)]
        return raw

    alignment.consume(e.ws.root, project, materials, local)
    saved = alignment.status(e.ws.root, project, materials)
    assert PRIVATE in json.dumps(saved["raw"])
    projected = json.loads(alignment.projection(e.ws.root, project, materials))
    assert projected["partial"] is True
    assert projected["pending_targets"] == [dict(detail_role="observation_unit", classification="private_material")]
    assert PRIVATE not in json.dumps(projected) and "reason" not in json.dumps(projected)


def test_opinion_requires_matching_lead_detail_and_cannot_project_local_only_detail(aligned):
    e, project, materials = aligned
    alignment.enqueue(e.ws.root, project, materials)

    def local(role, ticket, packet):
        raw = interpreted_reply(packet, "比较多个窗口。")
        raw["supplement"]["details"]["minimum_delivery"][0]["value"] = "另一个解释。"
        return raw

    alignment.consume(e.ws.root, project, materials, local)
    assert alignment.status(e.ws.root, project, materials)["state"] == "rejected"


def test_unresolved_alignment_ambiguity_is_visible_without_its_private_question(aligned):
    e, project, materials = aligned
    alignment.enqueue(e.ws.root, project, materials)

    def local(role, ticket, packet):
        raw = interpreted_reply(packet, "先按同窗现象说明限制。")
        raw["supplement"]["ambiguities"] = [
            dict(target="observation_unit", impact="observation_unit",
                 question="Private interpretation remains unclear " + PRIVATE,
                 difference="Two units would change the comparison.")]
        return raw

    alignment.consume(e.ws.root, project, materials, local)
    projected = json.loads(alignment.projection(e.ws.root, project, materials))
    assert projected["partial"] is True
    assert projected["pending_targets"] == [dict(detail_role="observation_unit", classification="unresolved")]
    assert PRIVATE not in json.dumps(projected)


def test_older_detail_does_not_silently_complete_a_new_required_answer(aligned):
    e, project, materials = aligned
    e.f.answer(project, "仅描述现象，不做交易检验。" + PRIVATE,
               expected_epoch=1, targets=["narrative.requested_mode"])
    alignment.enqueue(e.ws.root, project, materials)
    alignment.consume(e.ws.root, project, materials,
                      lambda role, ticket, packet: interpreted_reply(packet, "先做同窗比较。"))
    saved = alignment.status(e.ws.root, project, materials)
    assert any(item.get("turn_id") == "t2" for item in saved["unprojected"])
    projected = json.loads(alignment.projection(e.ws.root, project, materials))
    assert projected["partial"] is True
    assert projected["pending_targets"] == [dict(classification="unresolved")]
    assert "t2" not in json.dumps(projected) and PRIVATE not in json.dumps(projected)
    assert projected["excerpts"][0]["normalized_value"] == "先做同窗比较。"


def test_old_and_new_details_can_address_their_own_turn_without_reciting_latest_everywhere(aligned):
    e, project, materials = aligned
    e.f.answer(project, "仅描述现象，不做交易检验。" + PRIVATE,
               expected_epoch=1, targets=["narrative.requested_mode"])
    alignment.enqueue(e.ws.root, project, materials)

    def local(role, ticket, packet):
        raw = interpreted_reply(packet, "先做同窗比较。")
        raw["supplement"]["details"]["minimum_delivery"].append(
            dict(origin="suggested", value="仅交付现象与限制。",
                 evidence=[dict(turn_id="t2", quote="仅描述现象")], rationale="The latest requested scope."))
        raw["projections"].append(dict(detail_role="minimum_delivery", detail_index=1,
                                       origin="lead_interpretation", content_kind="research_intent",
                                       normalized_value="仅交付现象与限制。"))
        return raw

    alignment.consume(e.ws.root, project, materials, local)
    projected = json.loads(alignment.projection(e.ws.root, project, materials))
    assert projected["partial"] is False and projected["pending_targets"] == []
    assert len(projected["excerpts"]) == 2


def test_closed_project_keeps_alignment_readable_and_denies_new_local_execution(aligned):
    e, project, materials = aligned
    alignment.enqueue(e.ws.root, project, materials)
    alignment.consume(e.ws.root, project, materials, lambda role, ticket, packet: reply(packet))
    saved = alignment.status(e.ws.root, project, materials)
    # A fixed, hash-consistent closure record exercises the local write guard.
    # This fixture is not an end-user project closure.
    manifest = dict(project_id=project, epoch=1)
    manifest["manifest_hash"] = alignment.seal(manifest)
    decision = dict(project_id=project, manifest_hash=manifest["manifest_hash"], exclusions=[])
    receipt = dict(decision, preview_hash=alignment.seal(decision))
    receipt["receipt_hash"] = alignment.seal(receipt)
    with alignment.project_closure._transaction(e.ws.root) as db:
        db.execute("CREATE TABLE project_closures (project_id TEXT PRIMARY KEY,manifest TEXT,receipt TEXT)")
        db.execute("INSERT INTO project_closures VALUES (?,?,?)",
                   (project, json.dumps(manifest), json.dumps(receipt)))
    assert alignment.project_closure.status(e.ws.root, project)["closed"] is True
    assert alignment.status(e.ws.root, project, materials) == saved
    assert alignment.projection(e.ws.root, project, materials) is not None
    with pytest.raises(ValueError, match="closed"):
        alignment.enqueue(e.ws.root, project, materials)
    with pytest.raises(ValueError, match="closed"):
        alignment.consume(e.ws.root, project, materials, lambda *args: pytest.fail("Closed project called reviewer."))


def test_closure_during_local_callback_archives_original_raw_as_rejected(aligned, monkeypatch):
    e, project, materials = aligned
    alignment.enqueue(e.ws.root, project, materials)
    original_checked = alignment._checked

    def must_not_validate(*args):
        pytest.fail("Closed alignment attempted to validate or publish new intent.")

    def local(role, ticket, packet):
        manifest = dict(project_id=project, epoch=1)
        manifest["manifest_hash"] = alignment.seal(manifest)
        decision = dict(project_id=project, manifest_hash=manifest["manifest_hash"], exclusions=[])
        receipt = dict(decision, preview_hash=alignment.seal(decision))
        receipt["receipt_hash"] = alignment.seal(receipt)
        with alignment.project_closure._transaction(e.ws.root) as db:
            db.execute("CREATE TABLE project_closures (project_id TEXT PRIMARY KEY,manifest TEXT,receipt TEXT)")
            db.execute("INSERT INTO project_closures VALUES (?,?,?)",
                       (project, json.dumps(manifest), json.dumps(receipt)))
        monkeypatch.setattr(alignment, "_checked", must_not_validate)
        return reply(packet)

    assert alignment.consume(e.ws.root, project, materials, local)
    saved = alignment.status(e.ws.root, project, materials)
    assert saved["state"] == "rejected" and saved["reason"] == "local_alignment_project_closed"
    assert PRIVATE in json.dumps(saved["raw"]) and alignment.projection(e.ws.root, project, materials) is None
    with pytest.raises(ValueError, match="closed"):
        alignment.consume(e.ws.root, project, materials, lambda *args: pytest.fail("Closed review was repeated."))
    monkeypatch.setattr(alignment, "_checked", original_checked)
