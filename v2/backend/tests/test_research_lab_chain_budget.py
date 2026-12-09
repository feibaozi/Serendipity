import getpass
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from test_research_lab_description_plan import desc
from test_research_lab_dialogue_u2 import ROUTE
from app.research_lab.chain_budget import ResearchChain, candidate_join_preview
from app.research_lab.model_access import ModelAccess
from app.research_lab.planning import seal


class FixedProtocol:
    protocol_id=purpose=prompt='chain_budget_fixed_test'
    packet_hash=staticmethod(seal)
    messages=staticmethod(lambda packet:[dict(role='user',content=json.dumps(packet))])
    parse_response=staticmethod(lambda content,packet:json.loads(content))


def context(desc,*,allow_unmetered_receipt=False,**changes):
    flow,project,_,_,_=desc
    manager=ResearchChain(flow.ws)
    limits=dict(model_calls=2,tokens=20000,cost_micros=100000,compute_attempts=1,rounds=2)
    limits.update(changes)
    chain=manager.create(project,limits,confirmed_by=getpass.getuser(),ttl_seconds=600,mode='simulation',
                         allow_unmetered_receipt=allow_unmetered_receipt)
    access=ModelAccess(flow.ws,ROUTE,protocol=FixedProtocol(),chain_id=chain,round_number=1)
    return flow,project,manager,chain,access


def grant(access,project,n):
    packet=dict(test_case=n)
    g=access.authorize(project,packet,approved_by=getpass.getuser(),max_calls=1,max_tokens=20000,
        max_cost_micros=100000,output_tokens=100)
    return g,packet


def answer(*args):
    return dict(content='{"fixed":true}',finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=5))


def test_chain_counts_original_ledger_once_and_stops_on_total(desc):
    flow,project,m,c,a=context(desc,model_calls=1)
    g,p=grant(a,project,1)
    r=a.invoke(g,p,'one',simulate=answer)
    assert r['status']=='returned'
    assert a.invoke(g,p,'one',simulate=lambda *x:pytest.fail('duplicate dispatch'))==r
    state=m.read(c)
    assert state['usage']['model_calls']==1 and state['usage']['cost_micros']==25
    before=flow.ws.db_path.read_bytes();assert m.read(c)==state
    assert before==flow.ws.db_path.read_bytes()
    g2,p2=grant(a,project,2)
    with pytest.raises(ValueError,match='budget_exhausted'):
        a.invoke(g2,p2,'two',simulate=lambda *x:pytest.fail('budget bypass'))
    assert not a.ledger(g2)
    assert m.read(c)['reason']=='budget_exhausted'
    with pytest.raises(ValueError):
        m.resume(c,expected_state_hash=m.read(c)['state_hash'],confirmed_by=getpass.getuser(),resolution='try again')


@pytest.mark.parametrize('first_status',['returned','unknown','rejected'])
def test_model_only_receipt_without_usage(desc,first_status):
    _,project,m,c,a=context(desc,compute_attempts=0,allow_unmetered_receipt=True)
    g,p=grant(a,project,1)

    def fixed(*args):
        if first_status=='unknown':
            raise TimeoutError()
        return dict(content='{"fixed":true}',finish_reason='stop' if first_status=='returned' else 'length')

    r=a.invoke(g,p,'one',simulate=fixed)
    state=m.read(c)
    assert r['status']==first_status and r['cost_micros'] is None and r['usage'] is None
    assert state['usage']['unknown'] and state['usage']['model_calls']==1
    assert state['usage']['cost_micros']==r['reserved_cost_micros']>0
    assert state['usage']['tokens']==r['reserved_tokens']
    assert a.invoke(g,p,'one',simulate=lambda *x:pytest.fail('duplicate dispatch'))==r
    g2,p2=grant(a,project,2)
    if first_status!='returned':
        assert state['state']=='stopped'
        with pytest.raises(ValueError,match='unknown_consumption'):
            a.invoke(g2,p2,'two',simulate=lambda *x:pytest.fail('failure cannot continue'))
        assert not a.ledger(g2)
    else:
        assert state['state']=='active'
        assert a.invoke(g2,p2,'two',simulate=answer)['status']=='returned'
        g3,p3=grant(a,project,3)
        with pytest.raises(ValueError,match='budget_exhausted'):
            a.invoke(g3,p3,'three',simulate=lambda *x:pytest.fail('count bypass'))


def test_unknown_keeps_original_reservation_and_blocks_resume(desc):
    _,project,m,c,a=context(desc)
    g,p=grant(a,project,1)
    def timeout(*args):raise TimeoutError()
    result=a.invoke(g,p,'one',simulate=timeout)
    state=m.read(c)
    assert state['reason']=='unknown_consumption' and state['usage']['unknown']
    assert state['usage']['cost_micros']==result['reserved_cost_micros']
    assert result['cost_micros'] is None
    assert a.invoke(g,p,'one',simulate=lambda *x:pytest.fail('retry'))==result
    with pytest.raises(ValueError):
        m.resume(c,expected_state_hash=state['state_hash'],confirmed_by=getpass.getuser(),resolution='unconfirmed')


@pytest.mark.parametrize('next_result',['success','timeout','rejected','compute'])
def test_bound_recovery_keeps_original_unknown(desc,next_result):
    from app.research_lab.chain_budget import reserve_compute_in_transaction
    flow,project,m,c,a=context(desc,model_calls=4)
    g,p=grant(a,project,1)
    good=a.invoke(g,p,'lead',simulate=answer)
    h,q=grant(a,project,2)
    def timeout(*args):raise TimeoutError()
    bad=a.invoke(h,q,'data',simulate=timeout)
    before=m.read(c)
    args=dict(expected_state_hash=before['state_hash'],confirmed_by=getpass.getuser(),
              failed_receipt=(h,'data',seal(bad)),successful_receipt=(g,'lead',seal(good)))
    for change in (dict(expected_state_hash='stale'),dict(failed_receipt=(h,'data',seal(good))),
                   dict(successful_receipt=(h,'data',seal(bad))),dict(confirmed_by='wrong-owner')):
        with pytest.raises((ValueError,PermissionError)):
            m.recover_unknown_once(c,**{**args,**change})
        assert m.read(c)==before
    assert m.recover_unknown_once(c,**args)==m.read(c)['state_hash']
    state=m.read(c)
    assert state['limits']==dict(before['limits'],model_calls=5)
    assert state['expires_at']==state['history'][-1]['at']+3600
    assert state['usage']==before['usage'] and state['usage']['unknown']
    assert state['usage']['cost_micros']==good['cost_micros']+bad['reserved_cost_micros']
    assert state['usage']['tokens']==15+bad['reserved_tokens']
    assert a.ledger(h)==[bad] and bad['cost_micros'] is None
    if next_result=='compute':
        with flow.ws.connection() as conn,pytest.raises(ValueError,match='unknown_consumption'):
            conn.execute('BEGIN IMMEDIATE')
            reserve_compute_in_transaction(conn,c,project,'never-start',1)
        assert m.read(c)['usage']['compute_attempts']==0
        return
    if next_result=='success':
        for n in range(3):
            gn,pn=grant(a,project,n+3)
            assert a.invoke(gn,pn,'new',simulate=answer)['status']=='returned'
        assert m.read(c)['usage']['model_calls']==5
    else:
        gn,pn=grant(a,project,3)
        result=a.invoke(gn,pn,'new',simulate=timeout if next_result=='timeout' else
                        lambda *args:dict(answer(),finish_reason='length'))
        assert result['status']==('unknown' if next_result=='timeout' else 'rejected')
        assert m.read(c)['state']=='stopped'
    gn,pn=grant(a,project,7)
    with pytest.raises(ValueError):
        a.invoke(gn,pn,'blocked',simulate=lambda *args:pytest.fail('unexpected dispatch'))
    assert not a.ledger(gn) and m.read(c)['usage']['unknown'] and a.ledger(h)==[bad]
    with pytest.raises(ValueError):
        m.recover_unknown_once(c,**dict(args,expected_state_hash=m.read(c)['state_hash']))


@pytest.mark.parametrize('limit',['cost_micros','tokens'])
def test_recovery_cannot_spend_the_retained_reservation(desc,limit):
    from app.research_lab.model_access import estimate
    tokens,cost=estimate(ROUTE,dict(test_case=2),100,build_messages=FixedProtocol.messages)
    cap={'tokens':tokens+16,'cost_micros':cost+26}[limit]
    _,project,m,c,a=context(desc,model_calls=4,**{limit:cap})
    g,p=grant(a,project,1)
    good=a.invoke(g,p,'one',simulate=answer)
    h,q=grant(a,project,2)
    def timeout(*args):raise TimeoutError()
    bad=a.invoke(h,q,'two',simulate=timeout)
    m.recover_unknown_once(c,expected_state_hash=m.read(c)['state_hash'],confirmed_by=getpass.getuser(),
                           failed_receipt=(h,'two',seal(bad)),successful_receipt=(g,'one',seal(good)))
    gn,pn=grant(a,project,3)
    with pytest.raises(ValueError,match='budget_exhausted'):
        a.invoke(gn,pn,'three',simulate=lambda *args:pytest.fail('budget bypass'))
    assert m.read(c)['usage'][limit]==cap-1 and not a.ledger(gn)


def test_pending_parallel_reservation_cannot_overspend(desc):
    _,project,m,c,a=context(desc)
    g,p=grant(a,project,1);g2,p2=grant(a,project,2)
    def pending(*args):
        with ThreadPoolExecutor(1) as pool:
            future=pool.submit(a.invoke,g2,p2,'two',simulate=lambda *x:pytest.fail('second dispatch'))
            with pytest.raises(ValueError,match='unknown_consumption'):future.result(timeout=5)
        return answer()
    a.invoke(g,p,'one',simulate=pending)
    assert not a.ledger(g2)
    assert m.read(c)['usage']['model_calls']==1


def test_manual_stop_and_resume_preserve_limits_usage_and_history(desc):
    _,project,m,c,a=context(desc)
    g,p=grant(a,project,1);a.invoke(g,p,'one',simulate=answer)
    original=m.read(c)
    m.stop(c,'user_stop','Pause by explicit user action')
    stopped=m.read(c)
    with pytest.raises(ValueError):
        m.resume(c,expected_state_hash='stale',confirmed_by=getpass.getuser(),resolution='resume')
    m.resume(c,expected_state_hash=stopped['state_hash'],confirmed_by=getpass.getuser(),resolution='user confirmed continuation')
    resumed=m.read(c)
    assert resumed['limits']==original['limits'] and resumed['usage']==original['usage']
    assert resumed['expires_at']==original['expires_at'] and len(resumed['history'])==2
    assert not resumed['authorized_to_execute'] and not resumed['external_allowed']


@pytest.mark.parametrize('reason',['goal_answered','no_progress'])
def test_terminal_research_stop_is_not_routine_resume(desc,reason):
    _,_,m,c,_=context(desc)
    m.stop(c,reason,'fixed decision evidence')
    with pytest.raises(ValueError):
        m.stop(c,'user_stop','cannot downgrade original stop')
    with pytest.raises(ValueError):
        m.resume(c,expected_state_hash=m.read(c)['state_hash'],confirmed_by=getpass.getuser(),resolution='more rounds')


def test_changed_source_and_round_limit_stop_before_dispatch(desc):
    flow,project,m,c,a=context(desc)
    session=flow.read(project);source=flow._source(session['dataset_id'])
    flow.register_dataset(source.model_copy(update={'volume_unit':'share'}))
    g,p=grant(a,project,1)
    with pytest.raises(ValueError,match='scope_changed'):
        a.invoke(g,p,'one',simulate=lambda *x:pytest.fail('scope bypass'))
    assert m.read(c)['reason']=='scope_changed' and not a.ledger(g)


def test_compute_reservation_needs_original_approval_and_never_starts(desc):
    flow,project,pid,_,_=desc
    m=ResearchChain(flow.ws)
    c=m.create(project,dict(model_calls=0,tokens=0,cost_micros=0,compute_attempts=1,rounds=1),
               confirmed_by=getpass.getuser(),ttl_seconds=600,mode='simulation')
    with pytest.raises(ValueError):
        m.reserve_compute(flow,c,project,'missing',1)
    plan=flow.prepare_plan(project,pid,expected_epoch=0)
    approval=flow.confirm_plan(project,plan['plan_hash'],expected_epoch=0)
    r=m.reserve_compute(flow,c,project,approval['approval_id'],1)
    assert not r['execution_started'] and m.reserve_compute(flow,c,project,approval['approval_id'],1)==r
    assert m.read(c)['usage']['compute_attempts']==1
    with flow.ws.connection(readonly=True) as conn:
        assert conn.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0


def test_chain_grant_cannot_be_reused_by_unbound_or_other_round_access(desc):
    flow,project,m,c,a=context(desc)
    g,p=grant(a,project,1)
    for access in (ModelAccess(flow.ws,ROUTE,protocol=FixedProtocol()),
                   ModelAccess(flow.ws,ROUTE,protocol=FixedProtocol(),chain_id=c,round_number=2)):
        with pytest.raises(ValueError,match='binding mismatch'):
            access.invoke(g,p,'one',simulate=lambda *x:pytest.fail('chain bypass'))
    assert not a.ledger(g)
    assert a.invoke(g,p,'one',simulate=answer)['status']=='returned'


@pytest.mark.parametrize('failure',['round','expiry'])
def test_round_and_expiry_persist_stops_without_transport(desc,failure):
    _,project,m,c,a=context(desc,rounds=1)
    if failure=='round':
        a.round_number=2
    g,p=grant(a,project,1)
    if failure=='expiry':
        with m.ws.connection() as conn:
            row=conn.execute('SELECT document FROM research_chains WHERE chain_id=?',(c,)).fetchone()
            document=json.loads(row['document']);document['expires_at']=0
            conn.execute('UPDATE research_chains SET document=? WHERE chain_id=?',(json.dumps(document),c))
    with pytest.raises(ValueError):
        a.invoke(g,p,'one',simulate=lambda *x:pytest.fail('dispatch after stop'))
    assert m.read(c)['reason']==('expired' if failure=='expiry' else 'budget_exhausted')
    assert not a.ledger(g)


@pytest.mark.parametrize('limit',['tokens','cost_micros'])
def test_original_model_reservation_must_fit_chain(desc,limit):
    _,project,m,c,a=context(desc,**{limit:1})
    g,p=grant(a,project,1)
    with pytest.raises(ValueError,match='budget_exhausted'):
        a.invoke(g,p,'one',simulate=lambda *x:pytest.fail('reservation overflow'))
    assert not a.ledger(g)
    assert m.read(c)['usage']['model_calls']==0


def test_child_candidate_joins_same_budget_without_reset(desc):
    from test_research_lab_candidate_registration import setup_candidate
    flow,child,_,_,_,parent=setup_candidate(desc)
    m=ResearchChain(flow.ws)
    limits=dict(model_calls=1,tokens=20000,cost_micros=100000,compute_attempts=1,rounds=1)
    c=m.create(parent,limits,confirmed_by=getpass.getuser(),ttl_seconds=600,mode='simulation')
    with flow.ws.connection(readonly=True) as conn:
        candidate=json.loads(conn.execute('SELECT document FROM next_plan_candidates WHERE project_id=?',(child,)).fetchone()[0])
    review=candidate_join_preview(flow.ws.root,c,child)
    m.attach_candidate(c,child,expected_candidate_hash=candidate['candidate']['candidate_hash'],
        expected_preview_hash=review['preview_hash'],confirmed_by=getpass.getuser())
    a=ModelAccess(flow.ws,ROUTE,protocol=FixedProtocol(),chain_id=c,round_number=1)
    g,p=grant(a,child,1);a.invoke(g,p,'child',simulate=answer)
    g2,p2=grant(a,parent,2)
    with pytest.raises(ValueError,match='budget_exhausted'):
        a.invoke(g2,p2,'parent',simulate=lambda *x:pytest.fail('child reset budget'))
    assert m.read(c)['usage']['model_calls']==1


@pytest.mark.parametrize('case',['missing_usage','overrun'])
def test_missing_accounting_or_overrun_stops_without_releasing_charge(desc,case):
    _,project,m,c,a=context(desc)
    g,p=grant(a,project,1)
    reply=dict(content='{"fixed":true}',finish_reason='stop')
    if case=='overrun':reply['usage']=dict(prompt_tokens=30000,completion_tokens=100)
    result=a.invoke(g,p,'one',simulate=lambda *x:reply)
    state=m.read(c)
    assert state['reason']==('budget_breach' if case=='overrun' else 'unknown_consumption')
    assert state['usage']['model_calls']==1
    if case=='missing_usage':
        assert result['cost_micros'] is None and state['usage']['cost_micros']==result['reserved_cost_micros']
    else:
        assert result['budget_breach'] and state['usage']['tokens']==30100
