"""Frozen v1 rendering remains independent of the new outbound opinion encoder."""
from copy import deepcopy
import json

from app.api.research_role_transport import _Provider
from app.research_lab import owner_review_opinion_projection as current
from app.research_lab.owner_wire_v1_history import messages_v1
from test_owner_review_opinion_projection import sample


def test_historical_v1_is_frozen_while_new_wires_use_v2_and_opinions(monkeypatch):
    packet = sample()
    proposal = deepcopy(packet['work_resume_context']['works'][0]['work']['proposal'])
    proposal['private_old_raw'] = 'ARCHIVED_COMPLETE_REPLY'
    packet.update(instruction='Review the bound work.', schema={}, stage_origin=dict(stage='summary'),
        current_business_request=dict(stage='summary', evidence=dict(contract_continuations=[{}],
            owner_assignments=[dict(task_ids=['task'])], items=[dict(task_id='task', role='method',
                state='returned', work_id='work', goal='Review', completion_criteria='Explain limits',
                proposal='Candidate', reply=proposal)])))
    original = deepcopy(packet)
    old_wire = messages_v1(packet)
    new_wire = _Provider._messages(packet)
    old_body = json.loads(old_wire[1]['content'])
    new_body = json.loads(new_wire[1]['content'])
    assert old_body['outbound_projection_version'] == 'owner_role_review_opinions_v1'
    assert new_body['outbound_projection_version'] == 'owner_role_review_opinions_v2'
    assert old_body['current_business_request']['evidence']['items'][0]['reply'] == proposal
    assert 'reply' not in new_body['current_business_request']['evidence']['items'][0]
    assert 'ARCHIVED_COMPLETE_REPLY' not in new_wire[1]['content']
    def changed(*args):
        raise AssertionError('historical reader invoked the current opinion encoder')
    monkeypatch.setattr(current, 'review_opinion', changed)
    assert messages_v1(packet) == old_wire
    assert packet == original
