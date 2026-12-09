"""Offline SQLite concurrency; no role provider, authorization or model calls."""
from contextlib import closing, contextmanager
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from hashlib import sha256
import stat
import sqlite3
import pytest

from app.research_lab import specialist_rounds as rounds
from app.research_lab.planning import canonical, seal


SUBJECT = ['snapshot-lock', 'v']


def _append(db, *, rowid=None):
    previous = rounds.history(db, SUBJECT)
    body = dict(parent=previous[-1]['binding'] if previous else None,
                decision=dict(subject=SUBJECT), event=dict(op='offline_marker', value=len(previous)))
    values = (seal(SUBJECT), len(previous) + 1, seal(body), canonical(body))
    if rowid is None:
        db.execute('INSERT INTO specialist_rounds VALUES (?,?,?,?)', values)
    else:
        db.execute('INSERT INTO specialist_rounds(rowid,subject,seq,binding,body) VALUES (?,?,?,?,?)',
                   (rowid, *values))


def _seed(path):
    with closing(sqlite3.connect(path)) as db, db:
        rounds.initialize(db)
        _append(db, rowid=7)
        _append(db, rowid=19)


def _write_while_reader_is_held(path):
    """The caller waits for the real commit attempt while retaining its reader."""
    entered = Event()
    finished = Event()
    outcome = {}

    def write():
        try:
            with closing(sqlite3.connect(path, timeout=0.2)) as db:
                db.execute('BEGIN IMMEDIATE')
                _append(db)
                entered.set()
                db.commit()
                outcome['committed'] = True
        except sqlite3.OperationalError as error:
            outcome['error'] = str(error)
            outcome['code'] = error.sqlite_errorcode
        finally:
            finished.set()

    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(write)
        assert entered.wait(5), 'writer did not reach its real commit boundary'
        assert finished.wait(5), 'writer did not finish its real commit attempt'
        task.result()
    return outcome


@contextmanager
def _legacy_reader(path):
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        yield db


def test_long_review_snapshot_does_not_block_writer(tmp_path):
    path = tmp_path / 'journal.sqlite'
    _seed(path)
    with rounds.read_snapshot(path) as snapshot:
        before = rounds.history(snapshot, SUBJECT)
        outcome = _write_while_reader_is_held(path)
        assert outcome == {'committed': True}, outcome
        assert rounds.history(snapshot, SUBJECT) == before
    with rounds.read_snapshot(path) as current:
        assert rounds.history(current, SUBJECT)[:2] == before
        assert len(rounds.history(current, SUBJECT)) == 3


def test_legacy_read_transaction_reproduces_real_sqlite_busy(tmp_path):
    path = tmp_path / 'journal.sqlite'
    _seed(path)
    with _legacy_reader(path) as reader:
        before = rounds.history(reader, SUBJECT)
        assert _write_while_reader_is_held(path) == {'error': 'database is locked', 'code': sqlite3.SQLITE_BUSY}
        assert rounds.history(reader, SUBJECT) == before


def test_snapshot_preserves_rowids_and_enforces_read_only_without_changing_source(tmp_path):
    path = tmp_path / 'journal.sqlite'
    _seed(path)
    before = sha256(path.read_bytes()).hexdigest()
    permissions = stat.S_IMODE(path.stat().st_mode)
    with closing(sqlite3.connect(path)) as source:
        journal_mode = source.execute('PRAGMA journal_mode').fetchone()[0]
        actual = source.execute('SELECT rowid,* FROM specialist_rounds ORDER BY rowid').fetchall()
    with rounds.read_snapshot(path) as snapshot:
        assert snapshot.in_transaction
        assert snapshot.execute('PRAGMA query_only').fetchone() == (1,)
        assert snapshot.execute('PRAGMA database_list').fetchone()[2] == ''
        assert snapshot.execute('SELECT rowid,* FROM specialist_rounds ORDER BY rowid').fetchall() == actual
        assert [row[0] for row in actual] == [7, 19]
        with pytest.raises(sqlite3.OperationalError, match='readonly'):
            _append(snapshot)
    assert sha256(path.read_bytes()).hexdigest() == before
    assert stat.S_IMODE(path.stat().st_mode) == permissions
    with closing(sqlite3.connect(path)) as source:
        assert source.execute('PRAGMA journal_mode').fetchone()[0] == journal_mode == 'delete'


def test_missing_read_source_is_not_created(tmp_path):
    path = tmp_path / 'missing.sqlite'
    with pytest.raises(sqlite3.OperationalError):
        with rounds.read_snapshot(path):
            pytest.fail('missing read source must not yield a snapshot')
    assert not path.exists()
