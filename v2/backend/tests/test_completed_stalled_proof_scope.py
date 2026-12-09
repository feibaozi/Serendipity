"""Actual owner replacement history, reused only in one immutable proof scope."""
from copy import deepcopy
from contextlib import closing
import sqlite3
import pytest
from test_owner_successor_item_completion import replacement
from app.research_lab import team_dispatch as team,team_dispatch_summary as summary,specialist_rounds,team_stalled_work as stalled


@pytest.fixture
def frozen(replacement,tmp_path):
    s=replacement();s['db'].commit()
    path=tmp_path/'completed.sqlite'
    with closing(sqlite3.connect(path)) as dest:s['db'].backup(dest)
    return path,s['event']


def key(row):return ('completed_stalled_application','v',row['binding'])


def test_complete_success_reused_detached_across_both_callers(frozen,monkeypatch):
    path,row=frozen;actual=stalled._result;calls=[]
    def counted(*a,**k):calls.append(1);return actual(*a,**k)
    monkeypatch.setattr(stalled,'_result',counted)
    with specialist_rounds.read_snapshot(path) as db,summary.proof_scope(db):
        first=team._require_completed_stalled_application(db,'v',deepcopy(row))
        count=len(calls);assert count>0
        first['event']['decision']['reason']='caller mutation'
        assert team._require_completed_stalled_application(db,'v',deepcopy(row))==row
        assert team._require_stalled_owner_application(db,'v',deepcopy(row))==row
        assert len(calls)==count,'same fully completed application was re-proved'


def test_cached_original_and_visiting_still_checked(frozen):
    path,row=frozen
    with specialist_rounds.read_snapshot(path) as db,summary.proof_scope(db):
        team._require_completed_stalled_application(db,'v',row)
        changed=deepcopy(row);changed['event']['decision']['reason']='changed same binding'
        with pytest.raises(ValueError):team._require_completed_stalled_application(db,'v',changed)
        with pytest.raises(ValueError):team._require_stalled_owner_application(db,'v',changed)
        origin=row['event']['creator']
        _,actual=stalled._result(db,'v',origin['source_binding'],origin['owner_result_binding'],scope_memo={},visiting=frozenset())
        receipt=actual['receipt']
        real_keys=[('stalled_result','v',origin['source_binding'],origin['owner_result_binding']),
                   ('stalled_source','v',origin['source_binding']),
                   ('v',receipt['owner_work_id'],receipt['step_binding'])]
        for ancestor in real_keys:
            with pytest.raises(ValueError):team._require_completed_stalled_application(db,'v',row,visiting=frozenset({ancestor}))
            with pytest.raises(ValueError):team._require_stalled_owner_application(db,'v',row,visiting=frozenset({ancestor}))
        with pytest.raises(ValueError):team._require_completed_stalled_application(db,'other-version',row)


def test_writable_and_next_scope_have_no_new_shortcut(frozen,monkeypatch):
    path,row=frozen;actual=stalled._result;calls=[]
    def counted(*a,**k):calls.append(1);return actual(*a,**k)
    monkeypatch.setattr(stalled,'_result',counted)
    with closing(sqlite3.connect(path)) as db:
        db.execute('BEGIN')
        with summary.proof_scope(db):
            team._require_completed_stalled_application(db,'v',row);count=len(calls)
            team._require_completed_stalled_application(db,'v',row)
            assert len(calls)>count
    with specialist_rounds.read_snapshot(path) as db:
        with summary.proof_scope(db):team._require_completed_stalled_application(db,'v',row)
        count=len(calls)
        with summary.proof_scope(db):team._require_completed_stalled_application(db,'v',row)
        assert len(calls)>count


def test_actual_applying_owner_is_not_memoized(replacement,tmp_path,monkeypatch):
    actual=team._require_stalled_owner_application;captured=[]
    def capture(db,version,row,**kwargs):
        if not captured:captured.append((db.serialize(),deepcopy(row)))
        return actual(db,version,row,**kwargs)
    monkeypatch.setattr(team,'_require_stalled_owner_application',capture)
    replacement();assert captured
    path=tmp_path/'applying.sqlite';path.write_bytes(captured[0][0]);row=captured[0][1]
    with specialist_rounds.read_snapshot(path) as db,summary.proof_scope(db) as scope:
        assert actual(db,'v',row)==row
        with pytest.raises(ValueError,match='not fully applied'):
            team._require_completed_stalled_application(db,'v',row)
        assert key(row) not in scope['memo']


def test_nonempty_unrelated_ancestry_uses_the_original_chain(frozen,monkeypatch):
    path,row=frozen;actual=stalled._result;calls=[]
    def counted(*a,**k):calls.append(1);return actual(*a,**k)
    monkeypatch.setattr(stalled,'_result',counted)
    with specialist_rounds.read_snapshot(path) as db,summary.proof_scope(db):
        team._require_completed_stalled_application(db,'v',row)
        before=len(calls)
        assert team._require_completed_stalled_application(db,'v',row,visiting=frozenset({('unrelated-real-caller',)}))==row
        assert len(calls)>before
