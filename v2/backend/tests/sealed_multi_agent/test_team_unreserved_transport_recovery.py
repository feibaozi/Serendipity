"""Append-only recovery of an unreserved transport failure, using domain fixtures."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api import research_team_tools, research_role_transport, research_team_round
from app.research_lab import team_consultation as peer, team_dispatch as dispatch, team_owner_work as owner
from app.research_lab.planning import seal
from test_team_owner_helper_disposition_domain import prepared_disposition
from test_team_lead_owner_work import paid
from test_team_dispatched_role_resume import dispatched_role, env, initial_owner, lead_start, ledger


ERROR = "专员未成功返回（OperationalError），未重试。"
ANSWER = dict(status="supported", finding="原目录只支持身份说明。", refs=["catalog"])


@pytest.fixture
def replacement(tmp_path):
    with closing(sqlite3.connect(tmp_path / "review.sqlite")) as db, db:
        original, _, base, _, wid, packet, choice = prepared_disposition(db)
        state = owner.receive(db, "v", wid, step_binding=packet["binding"],
                              raw=dict(business_decision=choice), producer=paid(packet))
        assert state["state"] == "completed"
        request_id = base["request_id"]
        task_id = peer.view(db, "v", request_id)["active_task_id"]
        request = dispatch.dispatch(db, "v", task_id)
        yield db, original, request_id, task_id, request


@pytest.mark.parametrize('error', [ERROR, "专员未成功返回（ValueError），未重试。"])
def test_proved_unreserved_failure_reopens_once_and_accepts_a_normal_peer_answer(replacement, error):
    db, original, request_id, task_id, request = replacement
    state = dispatch.collect(db, "v", task_id, binding=request["binding"], error=error)
    failed_history = dispatch._history(db, "v")
    initial_request = peer.view(db, "v", request_id)
    diagnostic = initial_request["failure"]
    assert diagnostic["failure_code"] == "helper_transport_diagnostic"
    assert peer.recovered_transport_diagnostic(db, "v", request_id, diagnostic["message_id"]) is None
    with pytest.raises(ValueError, match="not proven unreserved"):
        dispatch.recover_once(db, "v", task_id, expected_head=state["head"], binding=request["binding"],
                              require_unreserved=lambda *_: False)
    assert dispatch._history(db, "v") == failed_history
    assert peer.view(db, "v", request_id) == initial_request
    proofs = []

    def verify(original_packet, proof):
        assert original_packet == request
        proofs.append(proof)
        assert proof == dict(protocol="unreserved_role_transport_v1", dispatch_binding=failed_history[-2]["binding"],
                             collect_binding=failed_history[-1]["binding"], request_binding=request["binding"],
                             ticket=research_role_transport.task_ticket("fixture", "v", request),
                             wire_hash=seal(research_team_tools.messages(request["role"], request)))
        return True  # Deliberate domain test double for the trusted ledger boundary.

    assert dispatch.recover_once(db, "v", task_id, expected_head=state["head"], binding=request["binding"],
                                 require_unreserved=verify) == request
    after = dispatch._history(db, "v")
    assert after[:-1] == failed_history
    assert after[-1]["event"] == dict(op="recover", task_id=task_id, binding=request["binding"], unreserved=proofs[0])
    tampered = deepcopy(after)
    tampered[-1]["event"]["unreserved"]["wire_hash"] = "0" * 64
    with pytest.raises(ValueError, match="exact failed dispatch"):
        dispatch._state(tampered)
    assert peer.recovered_transport_diagnostic(db, "v", request_id, diagnostic["message_id"]) == proofs[0]
    diagnostic_pointer = dict(request_id=request_id, message_id=diagnostic["message_id"])
    recorded_owner = owner.replay(db, "v", original)
    assert diagnostic_pointer in recorded_owner["peer_messages"]
    assert diagnostic_pointer not in owner._current_peer_messages(db, "v", recorded_owner)
    with pytest.raises(ValueError, match="not eligible"):
        dispatch.recover_once(db, "v", task_id, expected_head=after[-1]["binding"], binding=request["binding"],
                              require_unreserved=verify)
    completed = dispatch.collect(db, "v", task_id, binding=request["binding"], reply=ANSWER)
    assert completed["tasks"][task_id]["state"] == "returned"
    conversation = peer.view(db, "v", request_id)
    assert conversation["messages"][:-1] == initial_request["messages"]
    assert conversation["answer"]["op"] == "answer" and conversation["answer"]["reply"] == ANSWER
    assert conversation["answer"]["binding"] == request["binding"]
    recorded_owner = owner.replay(db, "v", original)
    assert dict(request_id=request_id, message_id=conversation["messages"][-1]["message_id"]) in (
        owner._current_peer_messages(db, "v", recorded_owner))
    assert peer.require_owner_message(db, "v", original, request_id, diagnostic["message_id"])["message"]["op"] == "failure"
    assert not peer.pending_owner_terminals(db, "v")
    assert len([row for row in dispatch._history(db, "v") if row["event"]["op"] == "dispatch"
                and row["event"]["task_id"] == task_id]) == 1


def test_business_rejection_cannot_use_unreserved_transport_recovery(replacement):
    db, _, request_id, task_id, request = replacement
    failed = dispatch.collect(db, "v", task_id, binding=request["binding"], error=ERROR, rejected_reply={"bad": True})

    def unexpected(*args):
        pytest.fail("unreserved ledger was consulted for a model business result")

    before = list(db.iterdump())
    with pytest.raises(ValueError, match="without a business result"):
        dispatch.recover_once(db, "v", task_id, expected_head=failed["head"], binding=request["binding"],
                              require_unreserved=unexpected)
    assert list(db.iterdump()) == before
    assert peer.view(db, "v", request_id)["failure"]["failure_code"] == "helper_reply_rejected"


def test_first_real_business_rejection_keeps_a_distinct_failure_after_recovery(replacement):
    db, _, request_id, task_id, request = replacement
    failed = dispatch.collect(db, "v", task_id, binding=request["binding"], error=ERROR)
    diagnostic = peer.view(db, "v", request_id)["failure"]
    dispatch.recover_once(db, "v", task_id, expected_head=failed["head"], binding=request["binding"],
                          require_unreserved=lambda *_: True)
    dispatch.collect(db, "v", task_id, binding=request["binding"], error="Role contract rejected",
                     rejected_reply={"bad": True})
    current = peer.view(db, "v", request_id)["failure"]
    assert current["failure_code"] == "helper_reply_rejected" and current != diagnostic
    assert peer.require_failure(db, "v", request_id, task_id, request["binding"]) == current
    assert peer.require_failure(db, "v", request_id, task_id, request["binding"],
                                message_id=diagnostic["message_id"]) == diagnostic


def test_normal_resume_first_sends_the_exact_task_after_unreserved_transport_failure(dispatched_role):
    scene = dispatched_role
    version, packet = scene['version'], scene['role_packet']
    task_id = scene['role_task_id']
    with closing(sqlite3.connect(scene['path'])) as db, db:
        dispatch.collect(db, version, task_id, binding=packet['binding'], error=ERROR)
        prefix = dispatch._history(db, version)
    original_ticket = research_role_transport.task_ticket(scene['project'], version, packet)
    assert all(item['request_key'] != original_ticket for item in ledger(scene)['model_receipts'])
    view = research_team_round.begin(scene['root'], scene['project'], version, scene['provider'], resume_existing=True)
    with closing(sqlite3.connect(scene['path'])) as db:
        history = dispatch._history(db, version)
        assert history[:len(prefix)] == prefix
        recovery, = [row['event'] for row in history if row['event']['op'] == 'recover']
        assert recovery['unreserved']['ticket'] == original_ticket
        assert dispatch.status(db, version)['tasks'][task_id]['state'] == 'returned'
    actual, = [item for item in ledger(scene)['model_receipts'] if item['request_key'] == original_ticket]
    assert actual and scene['resume_wires'][0] == research_team_tools.messages('data', packet)
    assert scene['resume_calls'] == ['data', 'owner_work'] and view['summary']
