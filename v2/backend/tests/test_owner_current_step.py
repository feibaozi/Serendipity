"""Sending an owner claim checks current work without re-proving its ancestry."""
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_owner_work as owner, team_dispatch as dispatch
from app.research_lab.planning import seal
from team_primary_fixture import prepare_lead
from test_team_dispatch import inputs


def test_current_lead_claim_uses_no_input_or_activation_replay(monkeypatch):
    with sqlite3.connect(':memory:') as db:
        data = inputs()
        claim = prepare_lead(db, 'current', question=data['question'], materials=data['materials'])
        def forbidden(*args, **kwargs):
            raise AssertionError('current owner sender re-proved historical input ancestry')
        monkeypatch.setattr(owner, '_require_step', forbidden)
        monkeypatch.setattr(owner, '_require_input_scope', forbidden)
        monkeypatch.setattr(owner, 'require_activation', forbidden)
        assert owner.require_current_step(db, 'current', claim['packet']) == claim['packet']
        changed = deepcopy(claim['packet'])
        changed['activation']['prepare_binding'] = 'foreign'
        changed['binding'] = seal({key: value for key, value in changed.items() if key != 'binding'})
        with pytest.raises(ValueError, match='exact current outstanding claim'):
            owner.require_current_step(db, 'current', changed)


def test_completed_owner_claim_cannot_send_again():
    with sqlite3.connect(':memory:') as db:
        data = inputs()
        claim = prepare_lead(db, 'current', question=data['question'], materials=data['materials'])
        result = owner.receive(db, 'current', claim['owner_work_id'],
            step_binding=claim['packet']['binding'], raw=dict(business_decision=data['decision']),
            producer=claim['producer'])
        assert result['state'] == 'completed'
        with pytest.raises(ValueError, match='exact current outstanding claim'):
            owner.require_current_step(db, 'current', claim['packet'])


def test_current_lead_preparation_change_is_rejected(monkeypatch):
    with sqlite3.connect(':memory:') as db:
        data = inputs()
        claim = prepare_lead(db, 'current', question=data['question'], materials=data['materials'])
        state = dispatch.status(db, 'current')
        state['phase'] = 'primary_assigned'
        monkeypatch.setattr(dispatch, 'status', lambda *args: state)
        with pytest.raises(ValueError, match='current preparation'):
            owner.require_current_step(db, 'current', claim['packet'])


def test_schema_is_checked_at_claim_creation_and_not_on_read(monkeypatch):
    from jsonschema import Draft202012Validator, SchemaError
    with sqlite3.connect(':memory:') as db:
        data=inputs()
        claim=prepare_lead(db,'current',question=data['question'],materials=data['materials'])
        invalid=deepcopy(claim['packet'])
        invalid['schema']={'type':'unsupported-type'}
        invalid['binding']=seal({key:value for key,value in invalid.items() if key!='binding'})
        with pytest.raises(SchemaError):
            owner._append(db,'current',claim['owner_work_id'],
                dict(op='claim',packet=invalid,ticket=owner.ticket(invalid)))
        def forbidden(*args,**kwargs):
            raise AssertionError('reading an issued claim repeated schema meta-validation')
        monkeypatch.setattr(Draft202012Validator,'check_schema',forbidden)
        assert owner.require_current_step(db,'current',claim['packet'])==claim['packet']
        assert owner.require_step(db,'current',claim['packet'],current=False)==claim['packet']


def test_owner_progress_does_not_rebuild_research_rounds(monkeypatch):
    from app.api import research_team_round as controller
    from app.research_lab import team_research_rounds
    with sqlite3.connect(':memory:') as db:
        data=inputs()
        claim=prepare_lead(db,'current',question=data['question'],materials=data['materials'])
        owner.receive(db,'current',claim['owner_work_id'],step_binding=claim['packet']['binding'],
            raw=dict(task_progress=dict(summary='Checked scope.',evidence_refs=['catalog'],
                unresolved='Need evidence.',next_action='continue',wait_for=None)),producer=claim['producer'])
        def forbidden(*args,**kwargs):
            raise AssertionError('ordinary owner progress rebuilt every research round')
        monkeypatch.setattr(team_research_rounds,'rounds',forbidden)
        controller._record_round_owner(db,'current',claim['packet']['project'],claim['packet'])
