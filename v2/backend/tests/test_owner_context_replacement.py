"""A new user message retires only a summary claim with no reserved ticket."""
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_owner_work as owner, team_user_delivery_intent as intent


@pytest.mark.parametrize('reservation', [None, 'receipt', 'link'])
def test_new_context_keeps_reserved_originals_and_retires_only_unreserved(tmp_path, monkeypatch, reservation):
    state = dict(project='project', owner_work_id='owner', state='claimed', ticket='ticket',
        stage_origin=dict(stage='summary'), claim=dict(binding='step', question='question', current_business_request=dict(
            previous_summary_receipt='summary', evidence=dict(user_delivery_intents=[dict(binding='old')]))))
    original = deepcopy(state)
    source = dict(binding='new', event=dict(op='user_delivery_intent', project='project'))
    monkeypatch.setattr(owner, 'records', lambda *args: [deepcopy(state)])
    monkeypatch.setattr(owner.team, '_history', lambda *args: [source])
    monkeypatch.setattr(intent, '_validate', lambda *args: dict(previous_summary_receipt='summary',
        review_version='version', original_question='question'))
    events = []
    monkeypatch.setattr(owner, '_append', lambda *args: events.append(args[-1]))
    with sqlite3.connect(tmp_path / 'metadata.sqlite') as ledger:
        ledger.execute('CREATE TABLE model_receipts(request_key,result)')
        ledger.execute('CREATE TABLE chain_model_links(request_key)')
        if reservation == 'receipt':
            ledger.execute("INSERT INTO model_receipts VALUES ('ticket','unknown')")
        elif reservation == 'link':
            ledger.execute("INSERT INTO chain_model_links VALUES ('ticket')")
        before = ledger.total_changes
        result = owner.replace_unreserved_summary_context(None, ledger, 'version', 'project', 'new')
        assert ledger.total_changes == before
        assert result == (['owner'] if reservation is None else [])
    assert state == original
    assert events == ([dict(op='context_superseded', step_binding='step', source_binding='new')]
                      if reservation is None else [])


def test_context_replacement_refuses_message_already_in_the_claim(monkeypatch):
    state = dict(project='project', stage_origin=dict(stage='summary'), claim=dict(binding='step', question='question',
        current_business_request=dict(previous_summary_receipt='summary',
            evidence=dict(user_delivery_intents=[dict(binding='new')]))))
    source = dict(binding='new', event=dict(op='user_delivery_intent', project='project'))
    monkeypatch.setattr(owner.team, '_history', lambda *args: [source])
    monkeypatch.setattr(intent, '_validate', lambda *args: dict(previous_summary_receipt='summary',
        review_version='version', original_question='question'))
    with pytest.raises(ValueError, match='new message'):
        owner._require_context_replacement(None, 'version', state,
            dict(op='context_superseded', step_binding='step', source_binding='new'))


@pytest.mark.parametrize('stage', ['current', 'superseded'])
def test_summary_current_writer_excludes_superseded_episodes(monkeypatch, stage):
    from app.research_lab import team_summary_work as summary
    current = dict(stage='summary', request_binding='current')
    retired = dict(stage='summary', request_binding='retired')
    origin = current if stage == 'current' else retired
    packet = dict(project='project', issued_binding='issued', materials={}, source_versions={})
    issued = dict(event=dict(evidence=dict(value='facts')))
    monkeypatch.setattr(summary, 'require_origin', lambda *args: None)
    monkeypatch.setattr(summary.summary, 'require_issued', lambda *args, **kwargs: issued)
    monkeypatch.setattr(summary, '_body', lambda *args, **kwargs: packet)
    monkeypatch.setattr(summary.summary, 'facts', lambda *args: dict(eligible=True, evidence=dict(value='facts')))
    monkeypatch.setattr(summary, '_owners', lambda *args: [
        dict(state='superseded', stage_origin=retired, project='project'),
        dict(state='claimed', stage_origin=current, project='project')])
    monkeypatch.setattr(summary.dispatch, 'status', lambda *args: dict(notebook='notebook'))
    monkeypatch.setattr(summary.dispatch.ws, 'view', lambda *args: dict(sources={}, source_versions={}))
    if stage == 'current':
        assert summary.require_business_request(None, 'version', origin, packet, current=True) == packet
    else:
        with pytest.raises(ValueError, match='no longer active'):
            summary.require_business_request(None, 'version', origin, packet, current=True)
