from contextlib import closing
import sqlite3
import pytest
from app.research_lab import specialist_rounds


def test_rollback_journal_reproduces_reader_blocking_commit(tmp_path):
    path=tmp_path/'review.sqlite'
    with closing(sqlite3.connect(path,timeout=.02)) as writer:
        writer.execute('create table evidence (value text)')
        writer.execute("insert into evidence values ('original')");writer.commit()
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as reader:
            reader.execute('begin');assert reader.execute('select * from evidence').fetchall()==[('original',)]
            writer.execute("insert into evidence values ('returned')")
            with pytest.raises(sqlite3.OperationalError,match='locked'):
                writer.commit()
            writer.rollback()


def test_explicit_journal_writer_does_not_wait_for_a_long_reader(tmp_path):
    path=tmp_path/'review.sqlite'
    with closing(specialist_rounds.connect_writer(path)) as writer:
        assert writer.execute('pragma journal_mode').fetchone()[0]=='wal'
        assert writer.execute('pragma synchronous').fetchone()[0]==2
        writer.execute('create table evidence (value text)')
        writer.execute("insert into evidence values ('original')");writer.commit()
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as reader:
            reader.execute('pragma query_only=on');reader.execute('begin')
            assert reader.execute('select * from evidence').fetchall()==[('original',)]
            writer.execute("insert into evidence values ('returned')");writer.commit()
            assert reader.execute('select * from evidence').fetchall()==[('original',)]
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as latest:
                assert latest.execute('select * from evidence').fetchall()==[('original',),('returned',)]
    with closing(specialist_rounds.connect_writer(path)) as reopened:
        assert reopened.execute('select count(*) from evidence').fetchone()[0]==2


def test_read_snapshot_does_not_change_archived_journal_mode(tmp_path):
    path=tmp_path/'archived.sqlite'
    with sqlite3.connect(path) as db:
        db.execute('create table evidence (value text)')
        db.execute("insert into evidence values ('archived')")
    with specialist_rounds.read_snapshot(path) as copied:
        assert copied.execute('select * from evidence').fetchall()==[('archived',)]
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        assert db.execute('pragma journal_mode').fetchone()[0]=='delete'
