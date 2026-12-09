"""Only an applied successor of unfinished post-summary work inherits repair."""
from copy import deepcopy
import pytest
from app.research_lab import team_stalled_work as stalled,team_work_assignment as owner,team_supplement_dispatch as supplement,team_dispatch_summary as summary


def setup(monkeypatch):
    application=dict(binding='replace',event=dict(op='task_replaced',task_kind='primary',task_id='parent',creator=dict(effective_origin='owner_work',source_binding='source',owner_result_binding='result')))
    sent=dict(binding='sent',event=dict(op='dispatch',task_id='child',request=dict(binding='request')))
    rows=[dict(binding='saved-head',event=dict(op='prepare')),application,sent]
    jobs=dict(child=dict(kind='primary',binding='request',predecessor_task_id='parent',scope_application='replace',creator_application='replace'))
    saved=dict(binding='saved',event=dict(evidence=dict(round_head='saved-head',items=[],peer_assistance=[])))
    monkeypatch.setattr(stalled.team,'_history',lambda *_:rows)
    monkeypatch.setattr(stalled.team,'_state',lambda *_:dict(tasks=jobs))
    checked=[]
    def require(*args):checked.append(args[-1]);return application
    monkeypatch.setattr(stalled.team,'require_successor',require)
    monkeypatch.setattr(summary,'_saved',lambda *_:saved)
    monkeypatch.setattr(summary,'require_owner_summary',lambda *_:saved)
    monkeypatch.setattr(stalled,'require_owner_review',lambda *_:dict(application=dict(kind='task_replaced',binding='replace'),source_snapshot=dict(event=dict(packet=dict(source='original')))))
    monkeypatch.setattr(stalled.review,'_family',lambda *_:dict(origin=dict(kind='primary',task_id='parent',request_binding='parent-request')))
    monkeypatch.setattr(owner,'continues_current_summary',lambda _db,_v,task,binding:(task,binding)==('parent','parent-request'))
    monkeypatch.setattr(supplement,'continues_current_summary',lambda *_:False)
    return rows,jobs,saved,checked


def test_actual_applied_successor_keeps_exact_dispatch_and_parent(monkeypatch):
    rows,jobs,saved,checked=setup(monkeypatch)
    assert stalled.continues_current_summary(None,'v','child','request')
    assert checked==['child']
    assert not stalled.continues_current_summary(None,'v','child','other-request')
    assert not stalled.continues_current_summary(None,'v','other-task','request')


@pytest.mark.parametrize('change',['finalized','before-saved','scope','unaccepted','foreign-parent','finalized-parent'])
def test_replacement_event_alone_never_reopens_finalized_or_foreign_work(monkeypatch,change):
    rows,jobs,saved,checked=setup(monkeypatch)
    if change=='finalized':saved['event']['evidence']['items']=[dict(task_id='child')]
    elif change=='before-saved':rows[:]=[rows[1],rows[0],rows[2]]
    elif change=='scope':jobs['child']['scope_application']='other'
    elif change=='unaccepted':
        monkeypatch.setattr(stalled.team,'require_successor',lambda *_:(_ for _ in ()).throw(ValueError('no accepted application')))
        with pytest.raises(ValueError):stalled.continues_current_summary(None,'v','child','request')
        return
    elif change=='foreign-parent':
        monkeypatch.setattr(stalled.review,'_family',lambda *_:dict(origin=dict(kind='primary',task_id='other',request_binding='parent-request')))
    else:monkeypatch.setattr(owner,'continues_current_summary',lambda *_:False)
    assert not stalled.continues_current_summary(None,'v','child','request')
