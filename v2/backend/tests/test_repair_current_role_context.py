"""New repair presentations are concise; recorded claims retain their exact wire."""
import json
import sqlite3

import pytest

from app.api.research_role_transport import _Provider
from app.research_lab import team_action_repair as action, team_consultation as peer
from app.research_lab import team_dispatch as dispatch, team_rejection as rejection
from team_primary_fixture import current_primary
from test_team_dispatch import inputs


def test_declared_opinions_are_cleaned_and_research_materials_remain_intact():
    value=dict(role_inputs=dict(data_opinion=dict(source_reply_hash='old-reply',
        evidence_refs=['submission:w'],opinion=dict(observed='Coverage checked.'))),
        materials={'submission:w':json.dumps(dict(source_work_id='w',source_reply_hash='old-reply',
            opinion=dict(observed='Coverage checked.'))),
            'dataset':json.dumps(dict(source_reply_hash='research-field',values=[1,2]))},
        confirmed_research_context=dict(clarifications=[dict(binding='old-note',question='Which market?',
            answer='Both.')],delivery_intents=[]))
    frozen=json.dumps(value)
    current=rejection._current_role_context(value)
    assert 'source_reply_hash' not in current['role_inputs']['data_opinion']
    assert current['role_inputs']['data_opinion']['evidence_refs']==['submission:w']
    shared=json.loads(current['materials']['submission:w'])
    assert 'source_work_id' not in shared and shared['opinion']['observed']=='Coverage checked.'
    assert current['materials']['dataset']==value['materials']['dataset']
    assert current['confirmed_research_context']['clarifications']==[dict(question='Which market?',answer='Both.')]
    assert json.dumps(value)==frozen


def test_saved_repair_context_is_concise_and_not_rerendered(monkeypatch):
    with sqlite3.connect(':memory:') as db:
        task_id = current_primary(db, 'v', **inputs())['task_ids']['data']
        request = dispatch.dispatch(db, 'v', task_id)
        bad = dict(ask_role=dict(role='custodian', question='Check the coverage.',
            decision_use='Decide the next check.', refs=['unowned'], continuation=None))
        with pytest.raises(ValueError) as failed:
            peer.submit_task(db, 'v', request['binding'], bad['ask_role'])
        dispatch.collect(db, 'v', task_id, binding=request['binding'],
                         error='Invalid ask reference', rejected_reply=bad)
        base = action.base(db, 'v', task_id, project='local-domain-fixture')
        rejection.record(db, 'v', 'task_action', base['origin_ticket'], raw=bad, origin=base,
            errors=rejection.safe_action_errors(base, bad, failed.value),
            producer={key: base['origin_producer'][key] for key in ('slot', 'ticket', 'wire_hash')})
        claim = rejection.prepare(db, 'v', 'task_action', base['origin_ticket'],
                                  base_request=base, project='local-domain-fixture')
        context = json.loads(_Provider._messages(claim)[1]['content'])
        assert set(context) == {'current', 'problems'}
        current = context['current']
        assert current['action_kind'] == 'ask_role'
        assert current['materials']['catalog'] == 'A synthetic catalogue.'
        assignment = json.loads(current['role_inputs']['minimum_delivery'])
        while 'assignment' in assignment:
            assignment = json.loads(assignment['assignment'])
        assert assignment['task_id'] == task_id
        assert assignment['goal'] == 'Check data'
        assert 'scope_application' not in assignment
        assert 'input_scope_fingerprint' not in assignment
        assert 'creator_application' not in assignment
        assert 'progress_binding' not in assignment
        assert 'wake_binding' not in assignment
        assert 'catalog' in context['problems']['allowed_refs']
        assert 'unowned' not in context['problems']['allowed_refs']
        before = rejection.history(db, 'v', 'task_action', base['origin_ticket'])
        def forbidden(*args, **kwargs):
            raise AssertionError('a stored role presentation was rerendered')
        monkeypatch.setattr(rejection, '_current_role_context', forbidden)
        assert rejection.require_current_claim(db, 'v', 'task_action', base['origin_ticket'], claim, base) == claim
        assert rejection.prepare(db, 'v', 'task_action', base['origin_ticket'],
            base_request=base, project='local-domain-fixture') == claim
        assert rejection.history(db, 'v', 'task_action', base['origin_ticket']) == before
