"""Same-topic intent sources and exact-text retries; no model transport.

Owner-summary and metadata authority providers are stubbed in these component
checks. The journal, transactions, source seals, and new intake are real.
"""
from contextlib import closing, contextmanager
from copy import deepcopy
import json
import sqlite3
from types import SimpleNamespace

import pytest

from app.research_lab import team_user_delivery_intent as intent
from app.research_lab import specialist_rounds
from app.research_lab.planning import seal


@pytest.fixture
def source(tmp_path, monkeypatch):
    from app.api import research_team_actions as actions, research_team_round as review, research_team_worker as worker
    project, version, receipt, chain = 'project', 'a' * 64, 'b' * 64, 'c' * 32
    path = tmp_path / 'review.sqlite'
    with sqlite3.connect(path) as db, db:
        specialist_rounds.initialize(db)
        intent.dispatch._append(db, version, [], dict(op='prepare', project=project))
        head = intent.dispatch._history(db, version)[0]['binding']
    saved = dict(binding=receipt, event=dict(evidence=dict(round_head=head, question='Original research question',
        first_reply=dict(minimum_delivery='Lead design stage'))))
    state = dict(saved={receipt: saved}, current=receipt)
    job = SimpleNamespace(job_id=seal([project, version, chain, 1]), chain_id=chain, review_version=version,
        round_number=1, state='completed', stage='plan', decision=dict(summary_receipt=receipt, action='round_stopped'),
        plan=None)
    monkeypatch.setattr(intent.dialogue, 'read_dialogue', lambda *args: {})
    monkeypatch.setattr(intent.project_closure, 'status', lambda *args: dict(closed=False))
    monkeypatch.setattr(review, 'context', lambda *args: ('Original research question', {}, version, path))
    monkeypatch.setattr(intent.getpass, 'getuser', lambda: 'owner')
    monkeypatch.setattr(worker, 'jobs', lambda *args: [job])
    monkeypatch.setattr(worker, '_rows', lambda *args: [dict(chain_id=job.chain_id, round_number=job.round_number)])
    monkeypatch.setattr(intent.authorization, '_scope', lambda *args, **kwargs:
        (dict(owner='owner'), dict(root_scope='d' * 64, original_authorization='e' * 64)))

    def stored(db, actual_version, receipt=None):
        assert actual_version == version
        return state['saved'].get(receipt or state['current'])

    def require_summary(db, actual_version, actual_receipt):
        value = stored(db, actual_version, actual_receipt)
        if value is None:
            raise ValueError('unknown summary')
        return value

    monkeypatch.setattr(intent.summaries, '_saved', stored)
    monkeypatch.setattr(intent.summaries, 'require_owner_summary', require_summary)
    metadata = tmp_path / 'metadata.sqlite'
    with sqlite3.connect(metadata) as db:
        db.execute('CREATE TABLE chain_model_links(project_id,chain_id,grant_id,request_key)')
        db.execute('CREATE TABLE model_receipts(grant_id,request_key,result)')

    @contextmanager
    def metadata_connection(*args):
        with closing(sqlite3.connect(metadata)) as db:
            yield db

    @contextmanager
    def current(root, actual_project, actual_version, actual_receipt, *, allow_pending_context=False):
        if (actual_project, actual_version, actual_receipt) != (project, version, state['current']):
            raise ValueError('current summary required')
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            yield db, dict(receipt=actual_receipt, evidence=state['saved'][actual_receipt]['event']['evidence'])

    monkeypatch.setattr(intent.dialogue, 'connection', metadata_connection)
    monkeypatch.setattr(actions, '_current', current)
    payload = dict(expected_version=version, expected_summary=receipt, source_message_id='f' * 64,
        minimum_delivery='Continue to a concrete reviewable plan; formal computation remains unapproved.',
        confirm_official_model=True, source_kind='manual_developer_transcription')
    return SimpleNamespace(root=tmp_path, project=project, version=version, receipt=receipt, chain=chain,
        path=path, metadata=metadata, saved=state, job=job, payload=payload)


def submit(s, **changes):
    return intent.submit(s.root, s.project, **dict(s.payload, **changes))


def rows(s):
    with closing(sqlite3.connect(s.path)) as db:
        return intent.dispatch._history(db, s.version)


def test_intake_keeps_topic_and_stage_separate_and_does_not_grant_computation(source):
    result = submit(source)
    assert result['state'] == 'recorded' and result['authorized_to_execute'] is False
    row = rows(source)[-1]
    event = row['event']
    assert event['original_question'] == 'Original research question'
    assert event['stage_minimum_delivery'] == 'Lead design stage'
    assert event['minimum_delivery'] == source.payload['minimum_delivery']
    with closing(sqlite3.connect(source.path)) as db:
        safe = intent.require_record(db, source.version, row)
        assert intent.pending(db, source.version) == [safe]
    assert set(safe) == {'binding', 'previous_summary_receipt', 'minimum_delivery',
        'source_kind', 'source_message_id', 'question', 'stage_minimum_delivery'}
    assert 'owner' not in safe


def test_exact_retry_and_new_message_same_text_do_not_append(source):
    first = submit(source)
    before = rows(source)
    assert submit(source) == first
    same = submit(source, source_message_id='0' * 64)
    assert same == dict(first, state='unchanged')
    assert rows(source) == before
    with pytest.raises(ValueError, match='conflicting'):
        submit(source, minimum_delivery='A conflicting meaning for the same message.')
    assert rows(source) == before
    later = submit(source, source_message_id='0' * 64, minimum_delivery='Also consider the market as a whole.')
    assert later['state'] == 'recorded' and later['binding'] != first['binding']
    assert rows(source)[:-1] == before
    with closing(sqlite3.connect(source.path)) as db:
        pending = intent.pending(db, source.version)
    assert [item['minimum_delivery'] for item in pending] == [
        source.payload['minimum_delivery'], 'Also consider the market as a whole.']
    assert submit(source) == first


def advance_summary(s):
    previous = rows(s)[-1]['binding']
    newer = '1' * 64
    saved = deepcopy(s.saved['saved'][s.receipt])
    saved['binding'] = newer
    saved['event']['evidence']['round_head'] = previous
    s.saved['saved'][newer] = saved
    s.saved['current'] = newer
    s.job.decision['summary_receipt'] = newer
    return newer


def test_additional_context_during_running_begin_keeps_original_job(source):
    first = submit(source)
    source.job.state = 'running'
    source.job.stage = 'begin'
    source.job.decision = None
    before = deepcopy(vars(source.job))
    result = submit(source, source_message_id='4' * 64,
        minimum_delivery='Individual stocks and the whole market, across regional venues.')
    assert result['state'] == 'recorded' and result['binding'] != first['binding']
    assert vars(source.job) == before
    with closing(sqlite3.connect(source.path)) as db:
        assert len(intent.pending(db, source.version)) == 2


def test_consumed_same_intent_does_not_spin_but_new_authenticated_provenance_can_enter(source):
    first = submit(source)
    newer = advance_summary(source)
    before = rows(source)
    assert submit(source) == first  # Exact old payload remains historically readable.
    same = submit(source, expected_summary=newer, source_message_id='2' * 64)
    assert same == dict(first, state='unchanged')
    assert rows(source) == before
    authenticated = submit(source, expected_summary=newer, source_message_id='3' * 64,
        source_kind='authenticated_owner_intent')
    assert authenticated['state'] == 'recorded' and authenticated['binding'] != first['binding']
    assert len(rows(source)) == len(before) + 1


@pytest.mark.parametrize('changes', [dict(confirm_official_model=False), dict(confirm_official_model=1),
    dict(minimum_delivery=''), dict(minimum_delivery='x' * 2001), dict(minimum_delivery='C:\\private\\series.csv'),
    dict(minimum_delivery='{"old_raw_reply":true}'), dict(minimum_delivery='[1,2,3]'),
    dict(source_message_id='not-a-digest'), dict(source_kind='anonymous')])
def test_missing_permission_or_unreviewed_content_never_appends(source, changes):
    before = rows(source)
    with pytest.raises(ValueError):
        submit(source, **changes)
    assert rows(source) == before


@pytest.mark.parametrize('fault', ['project', 'review_version', 'job_id', 'original_question',
    'stage_minimum_delivery', 'confirm_official_model', 'authorized_to_execute', 'round_number'])
def test_resealed_source_with_changed_scope_or_permission_is_rejected(source, fault):
    submit(source)
    with closing(sqlite3.connect(source.path)) as db:
        original = intent.dispatch._history(db, source.version)
    forged = deepcopy(original[-1])
    if fault == 'confirm_official_model':
        forged['event'][fault] = 1
    elif fault == 'authorized_to_execute':
        forged['event'][fault] = 0
    elif fault == 'round_number':
        forged['event'][fault] = True
    else:
        forged['event'][fault] = '0' * 64 if fault in ('job_id', 'review_version') else 'changed'
    with closing(sqlite3.connect(source.path)) as db, db:
        # Rebuild only this isolated journal tail, retaining a valid append-only seal.
        db.execute('DELETE FROM specialist_rounds WHERE binding=?', (original[-1]['binding'],))
        intent.dispatch._append(db, source.version, original[:-1], forged['event'])
        row = intent.dispatch._history(db, source.version)[-1]
        with pytest.raises(ValueError):
            intent.require_record(db, source.version, row)


def test_unregistered_row_binding_and_future_summary_head_are_rejected(source):
    submit(source)
    row = rows(source)[-1]
    with closing(sqlite3.connect(source.path)) as db:
        with pytest.raises(ValueError, match='actual dispatch'):
            intent.require_record(db, source.version, dict(row, binding='0' * 64))
        source.saved['saved'][source.receipt]['event']['evidence']['round_head'] = row['binding']
        with pytest.raises(ValueError, match='must follow'):
            intent.require_record(db, source.version, row)


def test_formal_plan_blocks_intake_but_unrelated_unknown_receipt_is_preserved(source):
    source.job.plan = dict(kind='formal_plan')
    with pytest.raises(ValueError, match='formal pending plan'):
        submit(source)
    source.job.plan = None
    with sqlite3.connect(source.metadata) as db:
        db.execute('INSERT INTO chain_model_links VALUES (?,?,?,?)', (source.project, source.chain, 'g', 't'))
        db.execute('INSERT INTO model_receipts VALUES (?,?,?)', ('g', 't', json.dumps(dict(status='unknown'))))
    before = source.metadata.read_bytes()
    original_job = deepcopy(vars(source.job))
    result = submit(source)
    assert result['state'] == 'recorded' and result['authorized_to_execute'] is False
    assert source.metadata.read_bytes() == before
    assert vars(source.job) == original_job
    assert len(rows(source)) == 2
    with sqlite3.connect(source.metadata) as db:
        raw, = db.execute('SELECT result FROM model_receipts WHERE request_key=?', ('t',)).fetchone()
        assert json.loads(raw) == dict(status='unknown')
