"""A repair execution fault keeps local cause and the original pending claim."""
from contextlib import closing
import sqlite3
import pytest

from app.api import research_team_round as rounds, research_role_transport as transport
from app.research_lab import team_rejection as rejection, team_primary_repair as primary, team_dispatch as dispatch, team_owner_work as owner, intent_alignment
from app.research_lab.planning import seal
from app.research_lab.team_execution_errors import PlatformExecutionBlocked
from test_assistance_tool_format_repair import lead_start
from test_team_lead_owner_transport import initial_owner, env
from test_team_role_receipt_boundaries import call


@pytest.mark.parametrize('wrapped', [False, True])
def test_repair_execution_fault_logs_original_cause_without_exposing_it(initial_owner, monkeypatch, caplog, wrapped):
    s = initial_owner
    minimum_delivery = intent_alignment.read(s['root'], s['project'])['confirmation']['minimum_delivery']
    assigned = dict(business_decision=dict(initial_answer='Check metadata limits.', minimum_delivery=minimum_delivery,
        assignments=[dict(task_ref='data', role='data', goal='Read metadata.', completion_criteria='Cite metadata.',
                          refs=sorted(s['materials']), depends_on=[])]))
    ticket = transport.owner_work_ticket(s['project'], s['version'], s['packet'])
    s['outputs'].append(assigned)
    actual = s['provider'].owner_work(s['packet'], ticket)
    producer = dict(slot='owner_work', ticket=ticket, wire_hash=seal(s['provider']._messages(s['packet'])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        state = owner.receive(db, s['version'], s['wid'], step_binding=s['packet']['binding'], raw=actual, producer=producer)
        assert state['state'] not in ('rejected', 'no_progress'), state['steps'][-1].get('safe_errors')
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, s['version'])['tasks'].values()
        request = dispatch.dispatch(db, s['version'], task['task_id'])
    raw = call(s, request, dict(unexpected='Fixed malformed original.'))
    with closing(sqlite3.connect(s['path'])) as db, db:
        rounds._receive_project_role(db, s['root'], s['project'], s['version'], 'data', request, raw)
        base = primary.base(db, s['version'], task['task_id'], project=s['project'])
        packet = rejection.prepare(db, s['version'], 'primary', base['origin_ticket'], base_request=base, project=s['project'])
    marker = 'LOCAL_ONLY_REPAIR_CAUSE'

    def fail(*args, **kwargs):
        if wrapped:
            try:
                raise RuntimeError(marker)
            except RuntimeError as error:
                raise PlatformExecutionBlocked('role_execution_failed') from error
        raise RuntimeError(marker)

    monkeypatch.setattr(s['provider'], 'repair_role', fail)
    result = rounds.begin(s['root'], s['project'], s['version'], s['provider'], resume_existing=True)
    assert result['execution_errors'][task['task_id']] == PlatformExecutionBlocked('role_execution_failed').diagnostic()
    assert marker not in str(result)
    record, = [record for record in caplog.records if record.exc_info]
    error = record.exc_info[1]
    assert marker in str(error.__cause__ if wrapped else error)
    assert task['task_id'] in record.getMessage()
    assert packet['binding'] in record.getMessage()
    assert 'repair_role' in record.getMessage()
    with closing(sqlite3.connect(s['path'])) as db:
        family = rejection.replay(db, s['version'], 'primary', packet['request_binding'])
        assert family['status'] == 'claimed' and family['claim'] == packet
    assert s['calls'] == ['owner_work', 'data']
