from contextlib import closing
from contextvars import copy_context
import sqlite3

import pytest

from app.research_lab import specialist_rounds as journal
from app.research_lab.planning import canonical, seal


SUBJECT = ['role', 'task']


def append(db, seq, parent):
    value = dict(parent=parent, decision=dict(subject=SUBJECT), event=dict(sequence=seq))
    binding = seal(value)
    db.execute('INSERT INTO specialist_rounds VALUES (?,?,?,?)', (seal(SUBJECT), seq, binding, canonical(value)))
    return binding


def scans_of(db):
    statements = []
    db.set_trace_callback(lambda statement: statements.append(statement) if
        statement.startswith('SELECT binding,body FROM specialist_rounds') else None)
    return statements


def test_repeated_reads_detach_objects_and_rollback_drops_dirty_results():
    with closing(sqlite3.connect(':memory:')) as db:
        journal.initialize(db)
        head = append(db, 1, None)
        scans = scans_of(db)
        with journal.transaction_history_scope(db):
            first = journal.history(db, SUBJECT)
            first[0]['event']['sequence'] = 'private mutation'
            with journal.transaction_history_scope(db):
                assert journal.history(db, SUBJECT)[0]['event']['sequence'] == 1
            assert len(scans) == 1
            db.execute('SAVEPOINT nested_write')
            append(db, 2, head)
            assert len(journal.history(db, SUBJECT)) == 2
            changes_before_rollback = db.total_changes
            db.execute('ROLLBACK TO nested_write')
            assert db.total_changes == changes_before_rollback
            assert len(journal.history(db, SUBJECT)) == 1
            db.execute('RELEASE nested_write')


def test_scopes_belong_to_one_connection_and_one_transaction(tmp_path):
    path = tmp_path/'journal.sqlite'
    with closing(sqlite3.connect(path)) as a, closing(sqlite3.connect(path)) as b:
        journal.initialize(a)
        append(a, 1, None)
        a.commit()
        scans_a, scans_b = scans_of(a), scans_of(b)
        with pytest.raises(ValueError, match='existing transaction'):
            with journal.transaction_history_scope(a):
                pass
        a.execute('BEGIN')
        with journal.transaction_history_scope(a):
            journal.history(a, SUBJECT)
            inherited = copy_context()
            b.execute('BEGIN')
            with journal.transaction_history_scope(b):
                journal.history(b, SUBJECT)
                journal.history(b, SUBJECT)
            b.commit()
            journal.history(a, SUBJECT)
        a.commit()
        a.execute('BEGIN')
        inherited.run(journal.history, a, SUBJECT)
        with journal.transaction_history_scope(a):
            journal.history(a, SUBJECT)
            journal.history(a, SUBJECT)
        assert (len(scans_a), len(scans_b)) == (3, 1)


def test_rollback_of_an_earlier_row_repair_rechecks_integrity_with_unchanged_head():
    with closing(sqlite3.connect(':memory:')) as db:
        journal.initialize(db)
        head = append(db, 1, None)
        append(db, 2, head)
        original, = db.execute('SELECT body FROM specialist_rounds WHERE seq=1').fetchone()
        corrupt = original.replace('"sequence":1', '"sequence":7')
        assert corrupt != original
        db.execute('UPDATE specialist_rounds SET body=? WHERE seq=1', (corrupt,))
        with journal.transaction_history_scope(db):
            with pytest.raises(ValueError, match='invalid round history'):
                journal.history(db, SUBJECT)
            db.execute('SAVEPOINT repair')
            db.execute('UPDATE specialist_rounds SET body=? WHERE seq=1', (original,))
            assert len(journal.history(db, SUBJECT)) == 2
            db.execute('ROLLBACK TO repair')
            with pytest.raises(ValueError, match='invalid round history'):
                journal.history(db, SUBJECT)
            db.execute('RELEASE repair')


@pytest.mark.parametrize('end', ['commit', 'rollback'])
def test_premature_end_of_transaction_cannot_finish_successfully(end):
    with closing(sqlite3.connect(':memory:')) as db:
        db.execute('BEGIN')
        with pytest.raises(ValueError, match='snapshot changed'):
            with journal.transaction_history_scope(db):
                getattr(db, end)()
                db.execute('BEGIN')
