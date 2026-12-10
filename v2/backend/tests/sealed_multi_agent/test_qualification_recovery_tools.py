"""Same-action mutual exclusion and strict registration reconciliation."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from app.api import research_team_tools as tools, research_team_worker as worker
from app.research_lab import library_qualification as q, specialist_rounds
from test_library_metadata_tools import initial_owner, lead_start, prepare_data
from test_library_qualification import library, metadata, env


def original(s, library):
    _, source, _, intent, _ = library
    q.admit(s['root'], source, authority_ref='fixture:strict-recovery')
    task, packet = prepare_data(s)
    raw = dict(tool_request=intent)
    s['outputs'].append(raw)
    assert s['provider'].role('data', packet) == raw
    args = (s['root'], s['project'], s['version'], task['task_id'], packet['binding'], s['chain'], 1)
    return task, packet, raw, args


def test_same_action_busy_is_pending_and_publishes_one_result(initial_owner, library, monkeypatch):
    s = initial_owner
    task, packet, raw, args = original(s, library)
    entered, release = Event(), Event()
    scans = []
    scan = q._scan_file
    def counted_scan(*a, **kw):
        scans.append(1)
        return scan(*a, **kw)
    monkeypatch.setattr(q, '_scan_file', counted_scan)
    perform = tools._perform
    def held(*a, **kw):
        entered.set()
        assert release.wait(10)
        return perform(*a, **kw)
    monkeypatch.setattr(tools, '_perform', held)
    calls = list(s['calls'])
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(tools.accept, *args, raw, turn=0)
        assert entered.wait(10)
        try:
            with pytest.raises(worker.review.RoleReceiptPending, match='in progress'):
                tools.accept(*args, raw, turn=0)
        finally:
            release.set()
        result = running.result(timeout=10)
    assert result['status'] == 'available'
    assert tools.accept(*args, raw, turn=0) == result
    wrong_task = list(args)
    wrong_task[3] = 'unrelated-task'
    with pytest.raises(ValueError):
        tools.accept(*wrong_task, raw, turn=0)
    with specialist_rounds.read_snapshot(s['path']) as db:
        rows = specialist_rounds.history(db, ['role_local_tools', s['version'], 'data', packet['binding']])
        assert [row['event']['op'] for row in rows] == ['request', 'result']
    assert s['calls'] == calls
    assert len(scans) == 1


@pytest.mark.parametrize('change', ['revoked', 'facts', 'missing_facts'])
@pytest.mark.parametrize('completed', [False, True])
def test_registration_commit_without_tool_result_cannot_undo_admin_change(initial_owner, library, monkeypatch, change, completed):
    s = initial_owner
    task, packet, raw, args = original(s, library)
    qualified = tools.accept(*args, raw, turn=0)
    with specialist_rounds.read_snapshot(s['path']) as db:
        ref = tools.consumed_history(db, s['version'], task['task_id'], packet['binding'], 0)[0]['ref']
    raw = dict(tool_request=dict(op='library_register', qualification_ref=ref, reason='Use the qualified source.'))
    s['outputs'].append(raw)
    assert s['provider'].tool_turn('data', packet, 0, qualified) == raw
    register = q.register
    def after_commit(*a, **kw):
        register(*a, **kw)
        raise worker.review.RoleReceiptPending('Fixed committed registration without result')
    monkeypatch.setattr(q, 'register', after_commit)
    if completed:
        monkeypatch.setattr(q, 'register', register)
        assert tools.accept(*args, raw, turn=1)['status'] == 'available'
    else:
        with pytest.raises(worker.review.RoleReceiptPending):
            tools.accept(*args, raw, turn=1)
    monkeypatch.setattr(q, 'register', register)
    flow = library[0].f
    dataset_id = 'library_dataset_' + qualified['qualification_id']
    if change == 'revoked':
        source = flow._source(dataset_id)
        flow.register_dataset(source.model_copy(update={'research_allowed':False}))
    elif change == 'facts':
        flow.register_data_facts(flow._dataset_facts(dataset_id).model_copy(update={'quality_ready':False}))
    else:
        with flow.ws.connection() as db:
            db.execute('DELETE FROM flow_v2_facts WHERE dataset_id=?', (dataset_id,))
    def originals():
        with flow.ws.connection(readonly=True) as db:
            return {table:[tuple(row) for row in db.execute('SELECT * FROM '+table)]
                    for table in ('flow_sources', 'flow_v2_facts')}
    before, calls = originals(), list(s['calls'])
    if completed:
        with pytest.raises(ValueError, match='administrator review required'):
            tools.accept(*args, raw, turn=1)
    else:
        result = tools.accept(*args, raw, turn=1)
        assert result['status'] == 'rejected' and 'administrator review required' in result['reason']
    assert originals() == before and s['calls'] == calls
