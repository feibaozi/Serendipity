"""Proof reuse stays within an owned snapshot and never shares mutable records."""
import sqlite3

import pytest

from app.research_lab import specialist_rounds as rounds
from app.research_lab.planning import canonical, seal


def append(db, subject, parent=None, *, event=None):
    body = dict(parent=parent, decision=dict(subject=subject), event=event or dict(op='fixture'))
    binding = seal(body)
    seq = db.execute('select count(*) from specialist_rounds').fetchone()[0] + 1
    db.execute('insert into specialist_rounds values (?,?,?,?)', (seal(subject), seq, binding, canonical(body)))
    return binding


def test_snapshot_reuse_is_detached_and_not_shared_with_later_snapshot(tmp_path):
    path = tmp_path / 'journal.sqlite'
    subject = ['project', 'review']
    with sqlite3.connect(path) as db:
        rounds.initialize(db)
        first = append(db, subject)
    with rounds.read_snapshot(path) as snapshot:
        queries = []
        snapshot.set_trace_callback(queries.append)
        original = rounds.history(snapshot, subject)
        original[0]['event']['op'] = 'caller edit'
        assert rounds.history(snapshot, subject)[0]['event']['op'] == 'fixture'
        assert len([q for q in queries if q.startswith('SELECT binding,body')]) == 1
        with sqlite3.connect(path) as db:
            append(db, subject, first)
        assert len(rounds.history(snapshot, subject)) == 1
    with rounds.read_snapshot(path) as later:
        assert len(rounds.history(later, subject)) == 2


def test_writable_transaction_always_reads_current_journal_and_rejects_tamper():
    subject = ['project', 'review']
    with sqlite3.connect(':memory:') as db:
        rounds.initialize(db)
        first = append(db, subject)
        assert len(rounds.history(db, subject)) == 1
        append(db, subject, first)
        assert len(rounds.history(db, subject)) == 2
        db.execute("update specialist_rounds set body=? where seq=1", (canonical(dict(
            parent=None, decision=dict(subject=subject), event=dict(op='tampered'))),))
        with pytest.raises(ValueError, match='invalid round history'):
            rounds.history(db, subject)


def test_owned_history_hit_detaches_nested_json_without_recursive_deepcopy(tmp_path,monkeypatch):
    path=tmp_path/'journal.sqlite'
    subject=['project','review']
    event=dict(op='fixture',nested=[dict(text='中文',values=[None,True,False,2**64,1.25])])
    with sqlite3.connect(path) as db:
        rounds.initialize(db)
        append(db,subject,event=event)
    with rounds.read_snapshot(path) as snapshot:
        first=rounds.history(snapshot,subject)
        def forbidden(*args,**kwargs):
            raise AssertionError('An owned history cache hit must not recursively deepcopy its entire journal')
        monkeypatch.setattr(rounds,'deepcopy',forbidden,raising=False)
        second=rounds.history(snapshot,subject)
        assert first==second
        first[0]['event']['nested'][0]['values'].append('caller edit')
        second[0]['event']['nested'][0]['text']='another caller edit'
        assert rounds.history(snapshot,subject)[0]['event']==event
