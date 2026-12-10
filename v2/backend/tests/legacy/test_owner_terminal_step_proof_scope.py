"""Complete-step memo boundaries; the original journal is checked by the isolated probe."""
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_owner_work as owner, team_dispatch_summary as summary


@pytest.fixture
def case(monkeypatch):
    business = dict(binding='business')
    body = dict(owner_work_id='owner', activation={}, current_business_request=business,
                business_request_binding='business', materials=dict(catalog='source'), schema={},
                stage_origin=dict(stage='lead'))
    packet = dict(body, binding=owner.seal(body))
    step = dict(packet=deepcopy(packet), status='accepted', result_binding='result',
                receipt=dict(application=dict(kind='business_decision', binding='application')))
    state = dict(steps=[step], activation={}, stage_origin=dict(stage='lead'), state='completed', claim=None)
    calls = dict(replay=0, inputs=0, current=0)
    permission = dict(allowed=True)

    def replay(*args):
        calls['replay'] += 1
        return deepcopy(state)

    def inputs(db, version, actual, **kwargs):
        calls['inputs'] += 1
        if actual['materials']['catalog'] != db.execute('select value from evidence').fetchone()[0]:
            raise ValueError('changed original source')

    def current(*args, **kwargs):
        assert kwargs['current'] is True
        calls['current'] += 1
        if not permission['allowed']:
            raise PermissionError('current permission withdrawn')

    monkeypatch.setattr(owner, 'replay', replay)
    monkeypatch.setattr(owner, '_schema', lambda *args, **kwargs: {})
    monkeypatch.setattr(owner, 'require_activation', lambda *args: None)
    monkeypatch.setattr(owner, '_require_input_scope', inputs)
    monkeypatch.setattr(owner, '_require_business_request', current)
    with sqlite3.connect(':memory:') as db:
        db.execute('create table evidence (value text)')
        db.execute("insert into evidence values ('source')")
        db.commit()
        db.execute('BEGIN')
        yield db, packet, state, calls, permission


def test_complete_step_reuses_same_scope_detaches_return_and_rejects_packet_and_cycle(case):
    db, packet, _, calls, _ = case
    with summary.proof_scope(db):
        first = owner.require_step(db, 'v', packet, current=False)
        first['materials']['catalog'] = 'caller mutation'
        assert owner.require_step(db, 'v', packet, current=False) == packet
        assert calls['replay'] == calls['inputs'] == 1
        forged = deepcopy(packet)
        forged['materials']['catalog'] = 'forged same binding'
        with pytest.raises(ValueError, match='exact saved packet'):
            owner.require_step(db, 'v', forged, current=False)
        identity = ('v', packet['owner_work_id'], packet['binding'])
        with pytest.raises(ValueError, match='cyclic owner input ancestry'):
            owner._require_step(db, 'v', packet, current=False, scope_memo={}, visiting={identity})
        with pytest.raises(ValueError, match='outstanding or applying'):
            owner.require_step(db, 'v', packet, current=True)
        assert calls['replay'] == calls['inputs'] == 2
    with summary.proof_scope(db):
        owner.require_step(db, 'v', packet, current=False)
    assert calls['replay'] == calls['inputs'] == 3


@pytest.mark.parametrize('status', ['rejected', 'no_progress'])
def test_other_terminal_outcomes_share_only_successfully_proved_steps(case, status):
    db, packet, state, calls, _ = case
    state['steps'][0].update(status=status, receipt=None)
    with summary.proof_scope(db):
        for _ in range(2):
            owner.require_step(db, 'v', packet, current=False)
    assert calls['replay'] == calls['inputs'] == 1


@pytest.mark.parametrize('state_name', ['claimed', 'applying'])
def test_incomplete_steps_never_cache_and_current_admission_stays_live(case, state_name):
    db, packet, state, calls, permission = case
    state.update(state=state_name, claim=deepcopy(packet))
    if state_name == 'claimed':
        state['steps'][0].update(status='claimed', result_binding=None, receipt=None)
    else:
        state['steps'][0]['receipt']['application'] = None
    with summary.proof_scope(db) as scope:
        for _ in range(2):
            owner.require_step(db, 'v', packet, current=False)
        owner.require_step(db, 'v', packet, current=True)
        permission['allowed'] = False
        with pytest.raises(PermissionError, match='current permission withdrawn'):
            owner.require_step(db, 'v', packet, current=True)
        assert not any(key[0] == 'owner_step_complete' for key in scope['memo'])
    assert calls['replay'] == calls['inputs'] == 4
    assert calls['current'] == 2


def test_write_invalidates_success_and_failed_proofs_are_not_retained(case):
    db, packet, _, calls, _ = case
    with summary.proof_scope(db):
        owner.require_step(db, 'v', packet, current=False)
        db.execute("update evidence set value='changed source'")
        for _ in range(2):
            with pytest.raises(ValueError, match='changed original source'):
                owner.require_step(db, 'v', packet, current=False)
        db.execute("update evidence set value='source'")
        assert owner.require_step(db, 'v', packet, current=False) == packet
    assert calls['replay'] == calls['inputs'] == 4


@pytest.mark.parametrize('damage', ['commit', 'rollback', 'savepoint'])
def test_owner_step_transaction_identity_damage_rejects_success(case, monkeypatch, damage):
    db, packet, _, _, _ = case

    def damage_transaction(*args):
        if damage == 'savepoint':
            db.execute('RELEASE SAVEPOINT ' + summary._summary_proof_call.get()['savepoint'])
        else:
            getattr(db, damage)()
            db.execute('BEGIN')

    monkeypatch.setattr(owner, 'require_activation', damage_transaction)
    with pytest.raises(ValueError, match='snapshot changed'):
        with summary.proof_scope(db) as scope:
            owner.require_step(db, 'v', packet, current=False)
    assert scope['memo'] == {}
