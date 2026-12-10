import json
import sqlite3

import pytest

from app.research_lab import team_workspace as ws, team_workspace_roles as roles
from app.research_lab.planning import seal


@pytest.fixture
def db():
    conn = sqlite3.connect(':memory:')
    ws.initialize(conn)
    for kind in ('confirmed', 'open', 'finding'):
        ws.seed(conn, kind, 'v', 'Question', {'brief': 'Scope', 'spec': 'Delivery'}, {
            'scope': dict(kind='confirmed', text='Scope', refs=['brief']),
            'delivery': dict(kind=kind, text='Report distribution', refs=['spec']),
        })
    yield conn
    conn.close()


def task(db, kind='open', context=('delivery',)):
    return ws.task(db, kind, 'method', 'scope', ['brief', 'spec'], 'Review', context=context)


def submit(db, t, wire, **fields):
    raw = dict(disposition='partial', reason='Limited data', decision_use='Describe',
               method_id=None, pilot=None, **fields)
    return roles.submit(db, t, basis_item='scope', sent_messages=wire['messages'],
                        receipt=dict(binding=wire['binding'], raw=raw, hash=seal(raw)))


@pytest.mark.parametrize('kind,source', [('confirmed', 'user_confirmed'), ('open', 'lead_proposed')])
@pytest.mark.parametrize('change_type,affects', [
    ('unchanged', []), ('calculation_fix', ['selection', 'pairing', 'outcome']),
    ('alternative_metric', ['outcome']),
    ('calculation_fix', ['time_window']), ('alternative_metric', ['observation_unit']),
])
def test_wire_to_verified_work(db, kind, source, change_type, affects):
    t = task(db, kind)
    wire = roles.prepare(db, t, basis_item='scope')
    system, user = wire['messages']
    schema = json.loads(system['content'].split('JSON 对象：')[-1])
    contract = dict(text='Report distribution', source=source)
    assert 'delivery_change' in schema['required']
    assert json.loads(user['content'])['delivery_contract'] == contract
    assert user['content'].count(contract['text']) == 1
    change = dict(type=change_type, affects=affects, proposal='Describe', reason='Scope')
    work = submit(db, t, wire, delivery_change=change)
    stored = ws.view(db, kind)['work'][work['id']]['raw']
    assert stored['delivery_contract'] == contract
    assert stored['delivery_change'] == stored['receipt']['raw']['delivery_change'] == change


CHANGE = dict(type='unchanged', affects=[], proposal='Describe', reason='Scope')


@pytest.mark.parametrize('fields', [
    {}, {'delivery_change': dict(CHANGE, type='other')},
    {'delivery_change': dict(CHANGE, affects=['outcome'])},
    {'delivery_change': dict(CHANGE, type='alternative_metric')},
    {'delivery_change': dict(CHANGE, type='calculation_fix')},
    {'delivery_change': dict(CHANGE, type='calculation_fix', affects=['time_window', 'time_window'])},
    {'delivery_change': dict(CHANGE, affects=['other'])}, {'delivery_change': {'type': 'unchanged'}},
    {'delivery_change': CHANGE, 'delivery_contract': {'source': 'user_confirmed', 'text': 'forged'}},
])
def test_reject_invalid_reply(db, fields):
    t = task(db)
    wire = roles.prepare(db, t, basis_item='scope')
    with pytest.raises(ValueError):
        submit(db, t, wire, **fields)
    assert not ws.view(db, 'open')['work']


def test_missing_wrong_kind_and_stale_binding(db):
    ws.seed(db, 'missing', 'v', 'Question', {'brief': 'Scope', 'spec': 'Delivery'},
            {'scope': dict(kind='confirmed', text='Scope', refs=['brief'])})
    for t in (task(db, 'missing', context=()), task(db, 'finding')):
        with pytest.raises(ValueError, match='delivery'):
            roles.prepare(db, t)
    t = task(db)
    wire = roles.prepare(db, t, basis_item='scope')
    with pytest.raises(ValueError):
        submit(db, task(db, 'confirmed'), wire, delivery_change=CHANGE)
    ws.correct_source(db, 'open', parent=ws.view(db, 'open')['head'],
                      ref='spec', value='New delivery', reason='Correction')
    with pytest.raises(ValueError, match='stale'):
        roles.prepare(db, t)
    with pytest.raises(ValueError, match='stale'):
        submit(db, t, wire, delivery_change=CHANGE)
    assert not ws.view(db, 'open')['work'] and not ws.view(db, 'confirmed')['work']
