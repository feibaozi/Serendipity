"""Repeated journal reads retain fresh data and context checks without repeating SHA work."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import specialist_rounds as rounds
from app.research_lab.planning import canonical, seal


def journal(db):
    rounds.initialize(db)
    subject = ['integrity-cache-fixture', 'v']
    parent = None
    records = []
    for seq in range(1, 3):
        body = dict(parent=parent, decision=dict(subject=subject), event=dict(value=seq, nested=dict(refs=['catalog'])))
        binding = seal(body)
        db.execute('INSERT INTO specialist_rounds VALUES (?,?,?,?)', (seal(subject), seq, binding, canonical(body)))
        records.append(dict(binding=binding, **body))
        parent = binding
    return subject, records


def test_repeated_read_does_not_repeat_complete_record_seal_work(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db:
        subject, expected = journal(db)
        rounds.history(db, subject)
        rounds._verify_record.cache_clear()
        actual_seal = rounds.seal
        body_calls = []
        def counted(value):
            if isinstance(value, dict):
                body_calls.append(canonical(value))
            return actual_seal(value)
        monkeypatch.setattr(rounds, 'seal', counted)
        assert rounds.history(db, subject) == expected
        first = len(body_calls)
        assert first == len(expected)
        for _ in range(4):
            assert rounds.history(db, subject) == expected
        assert len(body_calls) == first


def test_changed_body_with_same_binding_is_rejected_each_time(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db:
        subject, expected = journal(db)
        rounds.history(db, subject)
        changed = {key: deepcopy(value) for key, value in expected[1].items() if key != 'binding'}
        changed['event']['value'] = 'tampered body while retaining the old binding'
        db.execute('UPDATE specialist_rounds SET body=? WHERE seq=2', (canonical(changed),))
        real = rounds.seal
        failed_calls = []
        def counted(value):
            if isinstance(value, dict) and value == changed:
                failed_calls.append(value)
            return real(value)
        monkeypatch.setattr(rounds, 'seal', counted)
        for _ in range(2):
            with pytest.raises(ValueError, match='invalid round history'):
                rounds.history(db, subject)
        assert len(failed_calls) == 2


@pytest.mark.parametrize('changed_context', ['subject', 'parent'])
def test_cached_valid_record_still_checks_its_current_subject_and_parent(tmp_path, changed_context):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db:
        subject, _ = journal(db)
        rounds.history(db, subject)
        if changed_context == 'subject':
            subject = ['different requested subject', 'v']
            db.execute('UPDATE specialist_rounds SET subject=?', (seal(subject),))
        else:
            db.execute('DELETE FROM specialist_rounds WHERE seq=1')
        with pytest.raises(ValueError, match='invalid round history'):
            rounds.history(db, subject)


def test_mutating_returned_record_cannot_pollute_the_next_fresh_json_read(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db:
        subject, expected = journal(db)
        first = rounds.history(db, subject)
        first[0]['event']['nested']['refs'].append('caller-only mutation')
        first[0]['decision']['subject'][0] = 'caller modified subject'
        first[1]['parent'] = None
        assert rounds.history(db, subject) == expected
