"""Original paid owner messages survive corrected outgoing fact projections."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_summary_work as work
from app.research_lab.planning import canonical, seal
from test_team_lead_owner_transport import initial_owner, accept
from test_team_lead_start_transport import lead_start
from test_research_lab_dialogue_u2 import env


@pytest.mark.parametrize('projection', [work.outbound_contract_business,
    work.outbound_assignment_business, work.outbound_supplement_business])
def test_summary_reductions_keep_confirmed_intent_without_archived_replies(projection):
    evidence = dict(items=[dict(task_id='old', role='data', state='returned', work_id='old-work',
        goal='Inventory', completion_criteria='Report gaps', proposal='Inventory limitation',
        reply=dict(private_old_raw='DO_NOT_RETRANSMIT'))],
        contract_continuations=[dict(permission_binding='contract')],
        owner_assignments=[dict(task_ids=[])], supplement_reviews=[dict(new_work_id=None)],
        user_clarifications=[dict(binding='original-answer', summary_receipt='original-summary',
            kind='user_research_clarification', question='Which comparison?', answer='Same-time cross section.')],
        context_reassessments=[dict(binding='technical-recheck', previous_summary_receipt='latest-summary',
            clarification_bindings=['original-answer'], reason='confirmed_intent_omitted_from_paid_projection')])
    business = dict(stage='summary', evidence=evidence)
    before = deepcopy(business)
    result = projection(business)
    for key in ('user_clarifications', 'context_reassessments'):
        assert result['evidence'][key] == evidence[key]
    assert 'reply' not in result['evidence']['items'][0]
    assert 'DO_NOT_RETRANSMIT' not in canonical(result)
    result['evidence']['user_clarifications'][0]['answer'] = 'Caller mutation'
    assert business == before


@pytest.mark.parametrize('projection', [work.outbound_contract_business,
    work.outbound_assignment_business, work.outbound_supplement_business])
def test_historical_assignment_does_not_forward_complete_method_reply(projection):
    reply = dict(disposition='design', reason='Check the controlled sample.', decision_use='Review scope.',
                 research_design=dict(summary='Candidate design'), method_blocked=None, validation=None,
                 private_old_raw='DO_NOT_RETRANSMIT')
    business = dict(stage='summary', evidence=dict(items=[dict(task_id='method', role='method',
        state='returned', work_id='work', goal='Design', completion_criteria='Show evidence',
        proposal='Candidate design', reply=reply)], contract_continuations=[],
        owner_assignments=[dict(task_ids=['method'])], supplement_reviews=[dict(new_work_id='work')]))
    before = deepcopy(business)
    projected = projection(business)['evidence']['items'][0]
    assert 'reply' not in projected
    assert 'DO_NOT_RETRANSMIT' not in canonical(projected)
    assert projected['source_reply_hash'] == seal(reply)
    assert projected['review_opinion']['candidate_design'] == reply['research_design']
    assert business == before


def paid_owner(initial_owner):
    s = initial_owner
    packet = s['packet']
    progress = dict(summary='Review the returned source.', evidence_refs=['dataset'],
        unresolved='Coverage remains unknown.', next_action='continue', wait_for=None)
    ticket = transport.owner_work_ticket(s['project'], s['version'], packet)
    raw = dict(task_progress=progress)
    accept(s, packet, raw)
    return s, packet, ticket, raw


def test_paid_owner_uses_immutable_wire_after_encoder_changes(initial_owner, monkeypatch):
    s, packet, ticket, raw = paid_owner(initial_owner)
    original = transport._Provider._messages

    def new_encoder(projected):
        wire = original(projected)
        if 'owner_work_id' in projected:
            body = json.loads(wire[1]['content'])
            body['new_outbound_fact'] = 'A corrected future projection.'
            wire = [wire[0], dict(role='user', content=canonical(body))]
        return wire

    monkeypatch.setattr(transport._Provider, '_messages', staticmethod(new_encoder))
    assert s['provider'].known_owner_work(packet, ticket) == raw
    with closing(sqlite3.connect(s['path'])) as db:
        db.execute('BEGIN')
        projected = transport._owner_work_projection(db, s['root'], s['project'], s['version'],
            s['chain'], packet, ticket, for_send=False)
    assert set(projected) == {'messages'}
    assert 'new_outbound_fact' not in projected['messages'][1]['content']


@pytest.mark.parametrize('fault', ['wire_without_hash', 'wire_and_grant_resealed',
    'business_content_resealed', 'wrong_ticket', 'wrong_claim'])
def test_paid_owner_rejects_changed_ledger_or_claim(initial_owner, fault):
    s, packet, ticket, raw = paid_owner(initial_owner)
    if fault in ('wire_without_hash', 'wire_and_grant_resealed', 'business_content_resealed'):
        with s['workspace'].connection() as db:
            grant_id, wire_text, grant_text = db.execute('SELECT r.grant_id,r.input_document,g.document '
                'FROM model_receipts r JOIN model_grants g USING(grant_id) WHERE r.request_key=?', (ticket,)).fetchone()
            wire, grant = json.loads(wire_text), json.loads(grant_text)
            body = json.loads(wire[1]['content'])
            if fault == 'business_content_resealed':
                body['current_business_request']['question'] = 'Forged topic with the old binding'
            else:
                body['current_business_request']['binding'] = 'f' * 64
            wire[1]['content'] = canonical(body)
            db.execute('UPDATE model_receipts SET input_document=? WHERE request_key=?', (canonical(wire), ticket))
            if fault != 'wire_without_hash':
                grant['packet_hash'] = seal(wire)
                db.execute('UPDATE model_grants SET document=? WHERE grant_id=?', (canonical(grant), grant_id))
    elif fault == 'wrong_ticket':
        ticket = 'f' * 64
    else:
        packet = dict(packet, binding='f' * 64)
    with pytest.raises(ValueError):
        s['provider'].known_owner_work(packet, ticket)


def test_repeated_confirmed_question_diagnostic_returns_to_original_owner():
    from app.research_lab.team_confirmed_intent import ConfirmedIntentRejected
    assert work.safe_errors({}, {}, ConfirmedIntentRejected()) == [dict(
        path=['business_decision', 'next_step'], rule='unanswered_adopted_question_required')]


def test_unrelated_exception_cannot_supply_arbitrary_repair_rules(monkeypatch):
    error = ValueError('ordinary contract failure')
    error.issues = [dict(path=['fabricated'], rule='fabricated_permission')]
    monkeypatch.setattr(work.rejection, 'safe_errors', lambda *args: dict(
        issues=[dict(path=['items'], rule='ordinary_contract_rule')]))
    assert work.safe_errors(dict(current_business_request=dict(evidence={})), {}, error) == [dict(
        path=['business_decision', 'items'], rule='ordinary_contract_rule')]
