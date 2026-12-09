"""Applied rejection outcomes survive later signature improvements unchanged."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_rejection as rejection
from test_role_repair_continuation import setup


def archived_result(db, *, change=None):
    _, _, _, origin, claim, producer = setup(db, 'primary')
    family = rejection.replay(db, 'v', 'primary', origin['origin_ticket'])
    original = family['rejections'][0]
    # A formerly collapsed oneOf shape was classified before the new projector existed.
    raw = dict(observed=None, refs=[], limits=[])
    assert rejection._signature(original['raw'], original['errors'], stage='primary', origin=origin) != (
        rejection._signature(raw, original['errors'], stage='primary', origin=origin))
    event = dict(op='result', claim_binding=claim['binding'], raw=raw, producer=producer,
                 status='no_progress', errors=deepcopy(original['errors']))
    if change == 'cause':
        event['errors']['issues'] = [dict(path=['observed'], rule='schema_validation')]
    elif change == 'claim':
        event['claim_binding'] = 'f' * 64
    rows = rejection.history(db, 'v', 'primary', origin['origin_ticket'])
    rejection._append(db, 'v', 'primary', origin['origin_ticket'], rows, event)
    return origin, claim, event


def test_frozen_no_progress_uses_its_recorded_rejection_basis(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        origin, claim, event = archived_result(db)
        def no_reclassification(*args, **kwargs):
            raise AssertionError('sealed result was reclassified by a newer signature')
        monkeypatch.setattr(rejection, '_signature', no_reclassification)
        family = rejection.replay(db, 'v', 'primary', origin['origin_ticket'])
        assert family['status'] == 'no_progress'
        assert family['origin'] == origin and family['claim'] == claim
        assert family['result']['raw'] == event['raw']


@pytest.mark.parametrize('change', ['cause', 'claim', 'seal'])
def test_frozen_result_still_requires_its_original_cause_claim_and_seal(tmp_path, change):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        origin, _, _ = archived_result(db, change=change)
        if change == 'seal':
            row = db.execute('SELECT binding,body FROM specialist_rounds ORDER BY rowid DESC LIMIT 1').fetchone()
            body = json.loads(row[1])
            body['event']['raw']['observed'] = 'Changed after sealing.'
            db.execute('UPDATE specialist_rounds SET body=? WHERE binding=?', (json.dumps(body), row[0]))
        with pytest.raises(ValueError):
            rejection.replay(db, 'v', 'primary', origin['origin_ticket'])


def test_new_oneof_rejections_are_classified_on_write_and_round_trip(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        domain, task, _, origin, claim, producer = setup(db, 'primary')
        bad = dict(observed=123, refs=['catalog'], limits=[])
        domain.receive(db, 'v', task, packet=claim, raw=bad, producer=producer)
        family = rejection.replay(db, 'v', 'primary', origin['origin_ticket'])
        assert family['status'] == 'rejected'
        next_claim = rejection.prepare(db, 'v', 'primary', origin['origin_ticket'], base_request=origin, project='fixture')
        producer = dict(producer, ticket=rejection.ticket('fixture', next_claim))
        domain.receive(db, 'v', task, packet=next_claim, raw=bad, producer=producer)
        family = rejection.replay(db, 'v', 'primary', origin['origin_ticket'])
        assert family['status'] == 'no_progress'


def test_frozen_diagnostic_order_is_not_a_new_rejection_cause(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, _, origin, claim, producer = setup(db, 'primary')
        issues = [dict(path=['observed'], rule='schema_validation'), dict(path=['refs'], rule='schema_validation')]
        family = rejection.replay(db, 'v', 'primary', origin['origin_ticket'])
        first = rejection.receive(db, 'v', 'primary', origin['origin_ticket'], binding=claim['binding'],
            raw=dict(observed=123, refs=[]), producer=producer, status='rejected',
            errors=dict(allowed_refs=family['rejections'][0]['errors']['allowed_refs'], issues=issues))
        assert first['status'] == 'rejected'
        second = rejection.prepare(db, 'v', 'primary', origin['origin_ticket'], base_request=origin, project='fixture')
        result = rejection.receive(db, 'v', 'primary', origin['origin_ticket'], binding=second['binding'],
            raw=dict(observed=456, refs=[]), producer=dict(producer, ticket=rejection.ticket('fixture', second)),
            status='rejected', errors=dict(first['result']['errors'], issues=list(reversed(issues))))
        assert result['status'] == 'no_progress'
        assert rejection.replay(db, 'v', 'primary', origin['origin_ticket'])['status'] == 'no_progress'
