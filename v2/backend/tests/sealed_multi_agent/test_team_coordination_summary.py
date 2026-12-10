"""The final lead review retains and checks its earlier coordination decisions."""
from contextlib import closing
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary
from test_team_coordination import setup, open_case, coordination, decide


def complete(db, ids):
    for task_id in (ids['b'], ids['a'], ids['c']):
        packet = dispatch.dispatch(db, 'v', task_id)
        dispatch.collect(db, 'v', task_id, binding=packet['binding'],
                         reply=dict(observed='The approved directory describes the scope.', refs=['catalog'], limits=[]))


def test_summary_retains_exact_request_claim_and_lead_dependency_decision():
    with closing(sqlite3.connect(':memory:')) as db, db:
        ids, packet = setup(db)
        case, claim = open_case(db, ids, packet)
        raw = decide(dependencies=[dict(task_id=ids['a'], depends_on=[ids['b']])])
        coordination().receive(db, 'v', case['case_id'], binding=claim['binding'], raw=raw)
        complete(db, ids)
        record, = summary.preview(db, 'v')['coordination_decisions']
        assert record['case_id'] == case['case_id']
        assert record['claim_binding'] == claim['binding'] and record['decision'] == raw
        assert record['request']['task_id'] == ids['a']
        assert record['request']['request']['related_task_ids'] == [ids['b']]


def test_summary_rejects_dispatch_decision_bound_to_another_claim(monkeypatch):
    with closing(sqlite3.connect(':memory:')) as db, db:
        ids, packet = setup(db)
        case, claim = open_case(db, ids, packet)
        append = dispatch._append

        def wrong_claim(db, version, rows, event):
            if event['op'] == 'coordination_decision':
                event = dict(event, claim_binding='wrong-coordination-claim')
            return append(db, version, rows, event)

        monkeypatch.setattr(dispatch, '_append', wrong_claim)
        coordination().receive(db, 'v', case['case_id'], binding=claim['binding'],
                               raw=decide(dependencies=[dict(task_id=ids['a'], depends_on=[ids['b']])]))
        complete(db, ids)
        with pytest.raises(ValueError, match='coordination'):
            summary.preview(db, 'v')
