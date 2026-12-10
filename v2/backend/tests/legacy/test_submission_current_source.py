"""Current public evidence reads use registered facts and current recipients."""
import json
import sqlite3
from copy import deepcopy

import pytest

from app.research_lab import team_dispatch as dispatch, team_submission_source as sources
from app.research_lab import team_workspace as workspace
from app.research_lab.planning import seal
from team_primary_fixture import current_primary
from test_team_dispatch import inputs, DATA


@pytest.fixture
def unpublished():
    with sqlite3.connect(':memory:') as db:
        ids = current_primary(db, 'current', **inputs())['task_ids']
        packet = dispatch.dispatch(db, 'current', ids['data'])
        dispatch.collect(db, 'current', ids['data'], binding=packet['binding'], reply=DATA)
        yield db, ids


@pytest.fixture
def published(unpublished):
    db, ids = unpublished
    yield db, ids, sources.publish(db, 'current', ids['method'], ids['data'])


def test_first_publication_uses_current_facts_and_three_exact_originals(unpublished, monkeypatch):
    from app.research_lab import team_peer_update_review as review
    db, ids = unpublished
    def forbidden(*args, **kwargs):
        raise AssertionError('first public submission replayed unrelated history')
    with monkeypatch.context() as guarded:
        guarded.setattr(dispatch, '_history', forbidden)
        guarded.setattr(dispatch, '_state', forbidden)
        guarded.setattr(workspace, 'history', forbidden)
        guarded.setattr(review, 'work_record', forbidden)
        current_read = sources.require_source
        def require_current(*args, **kwargs):
            assert kwargs.get('current') is True
            return current_read(*args, **kwargs)
        guarded.setattr(sources, 'require_source', require_current)
        source = sources.publish(db, 'current', ids['method'], ids['data'])
        assert source['event']['source_task_id'] == ids['data']
        guarded.setattr(sources, '_origin', forbidden)
        assert sources.publish(db, 'current', ids['method'], ids['data']) == source
    notebook = dispatch.status(db, 'current')['notebook']
    assert workspace.view(db, notebook) == workspace._view_rows(workspace.history(db, workspace._subject(notebook)), notebook)


@pytest.mark.parametrize('record', ['work', 'completion', 'dispatch'])
def test_first_publication_checks_actual_author_originals(unpublished, record):
    db, ids = unpublished
    notebook = dispatch.status(db, 'current')['notebook']
    op = {'work': 'work', 'completion': 'collect', 'dispatch': 'dispatch'}[record]
    subject = workspace._subject(notebook) if record == 'work' else dispatch._subject('current')
    row = db.execute("SELECT binding,body FROM specialist_rounds WHERE subject=? "
        "AND json_extract(body,'$.event.op')=? ORDER BY seq DESC LIMIT 1", (seal(subject), op)).fetchone()
    body = json.loads(row[1])
    body['event']['unexpected_changed_original'] = True
    db.execute('UPDATE specialist_rounds SET body=? WHERE binding=?', (json.dumps(body), row[0]))
    with pytest.raises(ValueError, match='original record changed'):
        sources.publish(db, 'current', ids['method'], ids['data'])
    assert not any(ref.startswith('submission:') for ref in workspace.view(db, notebook)['sources'])


def test_source_event_and_current_view_roll_back_together(unpublished, monkeypatch):
    db, ids = unpublished
    notebook = dispatch.status(db, 'current')['notebook']
    before = workspace.view(db, notebook)
    count = db.execute('SELECT count(*) FROM specialist_rounds').fetchone()[0]
    def failed_store(*args):
        raise RuntimeError('Fixed failure before current source view storage.')
    monkeypatch.setattr(workspace, '_store_current_state', failed_store)
    with pytest.raises(RuntimeError):
        sources.publish(db, 'current', ids['method'], ids['data'])
    assert db.execute('SELECT count(*) FROM specialist_rounds').fetchone()[0] == count
    assert workspace.view(db, notebook) == before


def test_current_public_source_does_not_replay_or_reprove(published, monkeypatch):
    db, ids, source = published
    def forbidden(*args, **kwargs):
        raise AssertionError('current public read traversed historical provenance')
    monkeypatch.setattr(dispatch, '_history', forbidden)
    monkeypatch.setattr(dispatch, '_state', forbidden)
    monkeypatch.setattr(workspace, 'history', forbidden)
    monkeypatch.setattr(sources, '_origin', forbidden)
    ref = source['event']['ref']
    assert sources.require_source(db, 'current', ref, recipient_task_id=ids['method'], current=True) == source
    with pytest.raises(ValueError, match='outside this task audience'):
        sources.require_source(db, 'current', ref, recipient_task_id=ids['display'], current=True)


@pytest.mark.parametrize('target,changes', [
    ('data', dict(state='stopped')),
    ('data', dict(work_id='replacement')),
    ('data', dict(review_pending=True)),
    ('method', dict(state='stopped')),
])
def test_current_invalidation_rejects_published_source(published, target, changes):
    db, ids, source = published
    # Inject the platform's current decision fact to isolate consumption-time checks.
    row = db.execute('SELECT document FROM dispatch_current').fetchone()
    document = json.loads(row[0])
    document['state']['tasks'][ids[target]].update(changes)
    db.execute('UPDATE dispatch_current SET document=?,digest=?', (json.dumps(document), seal(document)))
    with pytest.raises(ValueError, match='no longer current'):
        sources.require_source(db, 'current', source['event']['ref'],
                               recipient_task_id=ids['method'], current=True)


def test_tampered_registration_is_rejected(published):
    db, ids, source = published
    row = db.execute('SELECT body FROM specialist_rounds WHERE binding=?', (source['binding'],)).fetchone()
    original = json.loads(row[0])
    original['event']['value'] = 'changed public summary'
    db.execute('UPDATE specialist_rounds SET body=? WHERE binding=?',
               (json.dumps(original), source['binding']))
    with pytest.raises(ValueError, match='original record changed'):
        sources.require_source(db, 'current', source['event']['ref'],
                               recipient_task_id=ids['method'], current=True)


def test_publication_queries_use_exact_record_indexes(unpublished):
    db, ids = unpublished
    notebook = dispatch.status(db, 'current')['notebook']
    work_id = dispatch.status(db, 'current')['tasks'][ids['data']]['work_id']
    queries = [
        ("SELECT binding FROM specialist_rounds WHERE subject=? AND json_extract(body,'$.event.op')='work' "
         "AND json_extract(body,'$.event.id')=? LIMIT 2", (seal(workspace._subject(notebook)), work_id),
         'workspace_submission_work'),
        ("SELECT binding,seq FROM specialist_rounds WHERE subject=? "
         "AND json_extract(body,'$.event.op') IN ('collect','repair_success') "
         "AND json_extract(body,'$.event.work_id')=? LIMIT 2", (seal(dispatch._subject('current')), work_id),
         'workspace_submission_completion'),
    ]
    for query, args, index in queries:
        plan = db.execute('EXPLAIN QUERY PLAN ' + query, args).fetchall()
        assert any(index in row[3] and 'SEARCH' in row[3] for row in plan), plan


def test_irrelevant_workspace_history_does_not_add_publication_queries(unpublished):
    db, ids = unpublished
    db.commit()
    with sqlite3.connect(':memory:') as longer:
        db.backup(longer)
        notebook = dispatch.status(longer, 'current')['notebook']
        for index in range(16):
            workspace.add_assistance_item(longer, notebook, 'unrelated-' + str(index), seal(index), 'Unrelated work.')
        results, queries, originals = [], [], []
        read = sources._row
        for connection in (db, longer):
            statements, returned = [], []
            connection.set_trace_callback(statements.append)
            with pytest.MonkeyPatch.context() as patch:
                def exact_original(db, subject, binding):
                    returned.append((subject, binding))
                    return read(db, subject, binding)
                patch.setattr(sources, '_row', exact_original)
                results.append(sources.publish(connection, 'current', ids['method'], ids['data']))
            connection.set_trace_callback(None)
            queries.append(sum(sql.lstrip().upper().startswith('SELECT') for sql in statements))
            originals.append(returned)
        assert results[0]['event'] == results[1]['event']
        assert queries[0] == queries[1]
        assert originals[0][:3] == originals[1][:3]
        assert len(originals[0]) == len(originals[1]) == 4


def test_single_source_append_keeps_existing_head_cas(published):
    db, _, source = published
    notebook = dispatch.status(db, 'current')['notebook']
    stale = workspace.view(db, notebook)
    workspace.add_assistance_item(db, notebook, 'independent-work', seal('independent'), 'Independent task.')
    current = workspace.view(db, notebook)
    with pytest.raises(ValueError, match='stale workspace source publication'):
        with dispatch._write(db):
            workspace._append(db, stale, deepcopy(source['event']))
    assert workspace.view(db, notebook) == current
