"""Observe local callback phases using an inert official-protocol sender."""
from copy import deepcopy
from contextlib import contextmanager
import json
import sqlite3
import pytest

from app.research_lab.model_access import ModelAccess, UnderstandingProtocol
from app.research_lab.planning import ResearchWorkspace, canonical
from test_research_lab_model_access import CARD, PACKET, ROUTE, reply


def access_with_sender(tmp_path, sender, *, guard=None, simulation=False):
    class Protocol(UnderstandingProtocol):
        send = staticmethod(sender)

    workspace = ResearchWorkspace(tmp_path / 'workspace')
    project = workspace.create_project()
    access = ModelAccess(workspace, ROUTE, live_enabled=True, protocol=Protocol(), guard=guard,
        reservation_guard=lambda *_: None)
    grant = access.authorize(project, PACKET, approved_by='engineering-fixture', max_calls=2,
        max_tokens=1000000, max_cost_micros=10000000, output_tokens=ROUTE['max_output'],
        live_authorized=not simulation, external_allowed=not simulation)
    return access, grant


@pytest.mark.parametrize('failure', ['wrapper', 'guard', 'after_callback', None])
def test_live_callback_phases_are_durable_and_failures_do_not_retry(tmp_path, failure):
    phases = []
    network = []

    def current_phase():
        return access.ledger(grant)[0]['transport_phase']

    def guard(_):
        phases.append(current_phase())
        if failure == 'guard':
            raise ValueError('PRIVATE_GUARD_INPUT')

    def sender(route, packet, output, *, before_send):
        assert current_phase() == 'reserved'
        if failure == 'wrapper':
            raise ValueError('PRIVATE_WRAPPER_INPUT')
        before_send()
        assert current_phase() == 'transport_authorized'
        network.append('inert_network_boundary')
        if failure == 'after_callback':
            raise TimeoutError('PRIVATE_PROVIDER_INPUT')
        return reply()

    access, grant = access_with_sender(tmp_path, sender, guard=guard)
    result = access.invoke(grant, PACKET, 'original')
    assert access.ledger(grant) == [result]
    assert 'PRIVATE_' not in canonical(result)
    if failure in ('wrapper', 'guard'):
        assert result['status'] == 'unknown'
        assert result['transport_phase'] == 'local_pre_send_rejected'
        assert result['elapsed_ms'] is None
        assert network == []
    elif failure == 'after_callback':
        assert result['status'] == 'unknown'
        assert result['transport_phase'] == 'transport_authorized'
        assert result['elapsed_ms'] >= 0
    else:
        assert result['status'] == 'returned'
        assert result['transport_phase'] == 'provider_returned'
        assert all(result['understanding'][key] == value for key, value in CARD.items())
    assert phases == ([] if failure == 'wrapper' else ['pre_send_check'])
    before = deepcopy(network)
    assert access.invoke(grant, PACKET, 'original') == result
    assert network == before


def test_simulation_has_explicit_separate_phases(tmp_path):
    access, grant = access_with_sender(tmp_path,
        lambda *args, **kwargs: pytest.fail('simulation must not use the live sender'), simulation=True)

    def simulate(*args):
        assert access.ledger(grant)[0]['transport_phase'] == 'simulation_started'
        return reply()

    result = access.invoke(grant, PACKET, 'simulation', simulate=simulate)
    assert result['mode'] == 'simulation'
    assert result['transport_phase'] == 'simulation_returned'


def test_existing_unknown_without_phase_remains_exactly_as_recorded(tmp_path):
    calls = []

    def sender(*args, **kwargs):
        calls.append('wrapper')
        raise ValueError('inert local denial')

    access, grant = access_with_sender(tmp_path, sender)
    result = access.invoke(grant, PACKET, 'original')
    result.pop('transport_phase')
    with access.workspace.connection() as db:
        db.execute('UPDATE model_receipts SET result=? WHERE grant_id=? AND request_key=?',
            (canonical(result), grant, 'original'))
    assert access.invoke(grant, PACKET, 'original') == result
    assert access.ledger(grant) == [result]
    assert calls == ['wrapper']


def test_cancelled_guard_retains_pre_send_phase_without_authorizing_transport(tmp_path):
    class Cancelled(BaseException):
        pass

    def guard(_):
        raise Cancelled()

    def sender(route, packet, output, *, before_send):
        before_send()
        pytest.fail('guard cancellation cannot reach transport')

    access, grant = access_with_sender(tmp_path, sender, guard=guard)
    with pytest.raises(Cancelled):
        access.invoke(grant, PACKET, 'original')
    saved, = access.ledger(grant)
    assert saved['status'] == 'unknown'
    assert saved['transport_phase'] == 'pre_send_check'
    assert access.invoke(grant, PACKET, 'original') == saved


@pytest.mark.parametrize('failed_phase', ['transport_authorized', 'provider_returned'])
def test_phase_write_failure_cannot_authorize_send_or_hide_a_returned_provider(tmp_path, monkeypatch, failed_phase):
    network = []

    def sender(route, packet, output, *, before_send):
        before_send()
        network.append('inert_network_boundary')
        return reply()

    access, grant = access_with_sender(tmp_path, sender)
    original_connection = access.workspace.connection
    failed = []

    class Connection:
        def __init__(self, db):
            self.db = db

        def __getattr__(self, name):
            return getattr(self.db, name)

        def execute(self, sql, parameters=()):
            if (sql.startswith('UPDATE model_receipts SET result=') and not failed
                    and json.loads(parameters[0])['transport_phase'] == failed_phase):
                failed.append(failed_phase)
                raise sqlite3.OperationalError('PRIVATE_STORAGE_ERROR')
            return self.db.execute(sql, parameters)

    @contextmanager
    def connection(*args, **kwargs):
        with original_connection(*args, **kwargs) as db:
            yield Connection(db)

    monkeypatch.setattr(access.workspace, 'connection', connection)
    result = access.invoke(grant, PACKET, 'original')
    assert failed == [failed_phase]
    assert result['status'] == 'unknown'
    assert 'PRIVATE_' not in canonical(result)
    if failed_phase == 'transport_authorized':
        assert network == []
        assert result['transport_phase'] == 'local_pre_send_rejected'
    else:
        assert network == ['inert_network_boundary']
        assert result['transport_phase'] == 'provider_returned'
    assert access.invoke(grant, PACKET, 'original') == result
