"""Domain-only request identity after two dispatches of the same task packet."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_peer_update_review as review
from team_primary_fixture import current_primary
from test_team_dispatch import inputs, sample_reply


def method_dispatch(db):
    current_primary(db, 'p', **inputs())
    state = dispatch.status(db, 'p')
    data, = [key for key, job in state['tasks'].items() if job['role'] == 'data']
    data_request = dispatch.dispatch(db, 'p', data)
    dispatch.collect(db, 'p', data, binding=data_request['binding'], reply=sample_reply('data'))
    method, = [key for key, job in dispatch.status(db, 'p')['tasks'].items() if job['role'] == 'method']
    request = dispatch.dispatch(db, 'p', method)
    return method, request


def test_work_selects_its_actual_request_when_task_packet_is_shared(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db:
        task, request = method_dispatch(db)
        rows = dispatch._history(db, 'p')
        actual = rows[-1]
        # Frozen domain fixture for an older request of this same task packet.
        # No claim of transport, a supplier result, or a machine no-send proof.
        old = deepcopy(actual['event'])
        old['request']['binding'] = 'older-request-binding'
        db.execute('DELETE FROM specialist_rounds WHERE binding=?', (actual['binding'],))
        dispatch._append(db, 'p', rows[:-1], old)
        dispatch._append(db, 'p', dispatch._history(db, 'p'), actual['event'])
        dispatch.collect(db, 'p', task, binding=request['binding'], reply=sample_reply('method'))
        work = dispatch.status(db, 'p')['tasks'][task]['work_id']
        record = review.work_record(db, 'p', task, work)
        assert record['sent']['event']['request'] == request
        assert record['completion']['event']['binding'] == request['binding']
        assert len([row for row in dispatch._history(db, 'p') if row['event']['op'] == 'dispatch'
                    and row['event']['task_id'] == task]) == 2
        # A forged completion cannot nominate an absent request of the same task.
        rows = dispatch._history(db, 'p')
        completion = rows[-1]
        changed = deepcopy(completion['event'])
        changed['binding'] = 'absent-request-binding'
        db.execute('DELETE FROM specialist_rounds WHERE binding=?', (completion['binding'],))
        dispatch._append(db, 'p', rows[:-1], changed)
        with pytest.raises(ValueError, match='producing task step'):
            review.work_record(db, 'p', task, work)


def test_original_work_still_selects_original_request_after_later_dispatch(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db:
        task, request = method_dispatch(db)
        original = deepcopy(dispatch._history(db, 'p')[-1]['event'])
        dispatch.collect(db, 'p', task, binding=request['binding'], reply=sample_reply('method'))
        work = dispatch.status(db, 'p')['tasks'][task]['work_id']
        original['request']['binding'] = 'later-request-binding'
        dispatch._append(db, 'p', dispatch._history(db, 'p'), original)
        record = review.work_record(db, 'p', task, work)
        assert record['sent']['event']['request'] == request
