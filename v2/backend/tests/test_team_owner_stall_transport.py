"""Paid owner-stall disposition is a same-owner action, never a research approval."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_dispatch as dispatch,team_owner_work as owner,project_closure
from app.research_lab.planning import seal
from test_team_lead_owner_transport import env,lead_start,initial_owner,accept,prepare


def progress(method):
    return dict(task_progress=dict(summary='已读合成资料，正在核立题与派工边界。',evidence_refs=['dataset'],
        unresolved='资料不能补出实际覆盖，仍须选择有用的工作路径。',next_action='continue',
        approach=method,decision_use='决定下一职责、应保留的限制或有据暂停。',wait_for=None))


def returned_no_progress(s,packet,raw,*,paid=True):
    ticket=owner.ticket(packet)
    s['outputs'].append(raw)
    actual=s['provider'].owner_work(packet,ticket) if paid else s['outputs'].pop(0)
    producer=dict(slot='owner_work',ticket=ticket,wire_hash=seal(s['provider']._messages(packet)))
    with closing(sqlite3.connect(s['path'])) as db,db:
        state=owner.receive(db,s['version'],s['wid'],step_binding=packet['binding'],raw=actual,producer=producer)
        assert state['state']=='no_progress',state
        known=owner.require_known_result(db,s['version'],s['wid'],packet['binding'])
        assert known['status']=='no_progress'
    return known


@pytest.fixture
def owner_stall(initial_owner):
    def create(*,paid_root=True):
        s=initial_owner
        a=progress('方法A：先整理现有资料可支持与未支持的判断。')
        accepted=accept(s,s['packet'],a)
        np_packet=prepare(s)
        known=returned_no_progress(s,np_packet,a,paid=paid_root)
        first=prepare(s)
        assert first['owner_work_id']==np_packet['owner_work_id']
        assert first['stage_origin']==np_packet['stage_origin']
        assert first['stall_context'] is not None
        with closing(sqlite3.connect(s['path'])) as db:
            state=dispatch.status(db,s['version'])
            assert state['phase']=='preparing' and state['tasks']=={}
        s.update(first=first,root_packet=np_packet,root_known=known,accepted_a=accepted)
        return s
    return create


def pause(packet):
    return dict(stall_disposition=dict(action='pause',reason='本人已尝试不同整理路径，当前保留具体缺口等待可核变化。',
        known=[dict(text='合成目录只能支持资料解释，实际覆盖仍未核。',refs=['dataset'])],
        gaps=['实际覆盖未知，不能把设计说明当观测。'],
        attempted_steps=[packet['stall_context']['source']['step_binding']],
        reopen_when='有可核新意见或足以改变当前选择的具体办法时复核。',wait_for=None,user_need=None))


def test_same_owner_paid_stall_uses_new_proposal_without_new_work_then_pauses(owner_stall):
    from app.research_lab import team_owner_stall as stall
    s=owner_stall()
    first=deepcopy(s['first'])
    b=progress('方法B：重新核对职责分解，比较继续协作和保留局限的用途。')
    receipt_b=accept(s,first,b)
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],receipt_b)
    b_repeat=prepare(s)
    known_b=returned_no_progress(s,b_repeat,b)
    c=prepare(s)
    assert c['owner_work_id']==first['owner_work_id']
    assert c['stall_context']['case_id']==first['stall_context']['case_id']
    assert c['stall_context']['source']==first['stall_context']['source']
    assert c['stall_context']['read_binding']!=first['stall_context']['read_binding']
    assert c['stall_context']['read_from']['result_binding']==known_b['result_binding']
    raw=pause(c)
    receipt=accept(s,c,raw)
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],receipt)
    with closing(sqlite3.connect(s['path'])) as db:
        disposition=stall.require_disposition(db,s['version'],s['wid'],c['binding'])
        assert set(disposition)=={'row','receipt','scope'} and disposition['receipt']==receipt
        assert disposition['scope']=={key:c[key] for key in ('materials','source_versions','input_origins')}
        state=owner.replay(db,s['version'],s['wid'])
        assert state['state']=='paused'
        assert owner.require_known_result(db,s['version'],s['wid'],s['root_packet']['binding'])==s['root_known']
        assert dispatch.status(db,s['version'])['tasks']=={}
    assert project_closure.status(s['root'],s['project'])['closed'] is False
    assert s['calls']==['owner_work']*5


def test_local_unpaid_np_cannot_authorize_stall_send(owner_stall):
    s=owner_stall(paid_root=False)
    before=list(s['calls'])
    s['outputs'].append(progress('方法B：请有能力的职责复核可用路径。'))
    with pytest.raises(ValueError):
        s['provider'].owner_work(s['first'],owner.ticket(s['first']))
    assert s['calls']==before


def test_unknown_stall_claim_keeps_original_case_read_and_ticket(owner_stall):
    s=owner_stall()
    original=deepcopy(s['first'])
    s['unknown']=True
    for _ in range(2):
        with pytest.raises(transport.research_team_round.RoleReceiptPending):
            s['provider'].owner_work(original,owner.ticket(original))
    assert prepare(s)==original
    assert s['calls']==['owner_work']*3


def test_locally_applied_unpaid_disposition_has_no_paid_completion(owner_stall):
    s=owner_stall()
    receipt=accept(s,s['first'],pause(s['first']),paid=False)
    before=list(s['calls'])
    with pytest.raises(ValueError):
        transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],receipt)
    assert s['calls']==before


def test_paid_due_wait_is_consumed_once_without_new_observation_or_clock_retrigger(owner_stall,monkeypatch):
    from datetime import datetime,timedelta,timezone
    from app.research_lab import team_owner_stall as stall
    class Clock(datetime):
        current=datetime.now(timezone.utc)
        @classmethod
        def now(cls,tz=None):
            return cls.current.astimezone(tz) if tz is not None else cls.current.replace(tzinfo=None)
    monkeypatch.setattr(owner,'datetime',Clock)
    monkeypatch.setattr(stall,'datetime',Clock)
    s=owner_stall()
    initial=deepcopy(s['first']['stall_context'])
    deadline=Clock.current+timedelta(minutes=10)
    waiting=progress('方法B：在本人已声明时点重核当前未决项，期间保留当前限制。')
    waiting['task_progress'].update(next_action='wait',wait_for=dict(kind='due',at=deadline.isoformat(),
        purpose='在该时点核是否已有足以改变当前选择的依据。'))
    declared=accept(s,s['first'],waiting)
    before=list(s['calls'])
    with closing(sqlite3.connect(s['path'])) as db:
        db.execute('BEGIN')
        assert owner.replay(db,s['version'],s['wid'])['state']=='waiting'
        assert owner.pending(db,s['version'],s['project'])==[]
        assert db.total_changes==0
    with pytest.raises(ValueError,match='no runnable next step'):
        prepare(s)
    assert s['calls']==before

    # The declared wait expires on the injected logical clock, without sleep or
    # changing any stored authorization/TTL. Repeated valid progress becomes NP.
    Clock.current=deadline+timedelta(seconds=1)
    repeated=prepare(s)
    np=returned_no_progress(s,repeated,waiting)
    resumed=prepare(s)
    context=resumed['stall_context']
    due=dict(step_binding=declared['step_binding'],result_binding=declared['result_binding'],
        wait_for=waiting['task_progress']['wait_for'])
    assert context['case_id']==initial['case_id'] and context['source']==initial['source']
    assert context['read_binding']!=initial['read_binding']
    assert context['read_from']['result_binding']==np['result_binding']
    assert context['basis']['due']==[due]
    # This actual paid call traverses the due origin proof. Its same content
    # creates a distinct known NP result, which must not make due fresh again.
    after=returned_no_progress(s,resumed,waiting)
    assert after['result_binding']!=np['result_binding']
    assert resumed['binding']!=repeated['binding']
    before=list(s['calls'])
    for advance in (1,2):
        Clock.current=deadline+timedelta(hours=advance)
        with closing(sqlite3.connect(s['path'])) as db:
            db.execute('BEGIN')
            assert owner.pending(db,s['version'],s['project'])==[]
            state=owner.replay(db,s['version'],s['wid'])
            assert state['state']=='no_progress' and state['stall']['case_id']==initial['case_id']
            assert len(state['stall']['reads'])==2
            assert len(state['steps'])==5 and db.total_changes==0
        with pytest.raises(ValueError,match='no runnable next step'):
            prepare(s)
    assert s['calls']==before==['owner_work']*5
