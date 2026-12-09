from concurrent.futures import ThreadPoolExecutor
import json
from types import SimpleNamespace

import pytest

from isolated_k4 import wake
from app.research_lab import execution, model_channel
from app.research_lab.planning import ResearchWorkspace, canonical, seal
from app.research_lab.flow_v2 import ResearchFlowV2
from test_research_lab_dialogue_u2 import ROUTE
from test_research_lab_data_registration import snapshot
from test_research_team_followup import setup_task
import test_research_team_actions as original


@pytest.mark.parametrize('case', ['complete','old_consent','same_meaning','lost_challenge','lost_lead',
                                  'after_challenge_receipt','after_lead_receipt','missing_index','concurrent','prior_wake'])
def test_isolated_worker_from_one_intake(tmp_path, monkeypatch, case):
    root = wake.create(tmp_path/'new')
    with pytest.raises(FileExistsError):
        wake.create(root)
    ws = ResearchWorkspace(root)
    e = SimpleNamespace(ws=ws,f=ResearchFlowV2(ws,ROUTE),path=snapshot(tmp_path/'local.parquet'),tmp=tmp_path)
    def forbidden(*a, **kw):
        pytest.fail('external transport or compute')
    monkeypatch.setattr(model_channel,'send_once',forbidden)
    monkeypatch.setattr(execution,'execute',forbidden)
    old = original.sample_reply
    quote = 'Volume is expressed in shares.' if case!='same_meaning' else 'Volume is counted in lots.'
    observation = '"volume_unit":"lot"'
    def sample(role, ref):
        raw = old(role,ref)
        if role=='data':
            raw.update(observed=quote,refs=[ref])
        return raw
    monkeypatch.setattr(original,'sample_reply',sample)
    (_,project), scope, _, _ = setup_task(e,'wait_material')
    option = wake.inbox.dataset_option(root,project,scope['expected_version'],scope['expected_summary'],
                                       scope['expected_decision'],'data')
    body = wake.Supplement(**scope,branch='data',material=dict(ref='dataset',preview_hash=option['preview_hash']),
                           allow_local_review=True,allow_local_lead=True,allow_local_challenge=case!='old_consent')
    if case=='prior_wake':
        old = wake.inbox.Supplement.model_validate(body.model_dump(exclude={'allow_local_challenge'}))
        wake.inbox.submit(root,project,old)
        with pytest.raises(ValueError,match='existing supplement'):
            wake.submit(root,project,body)
        assert not wake.tick(root,local_review=forbidden)
        return
    job = wake.submit(root,project,body)
    assert wake.submit(root,project,body)==job
    with pytest.raises(ValueError,match='consent'):
        wake.submit(root,project,body.model_copy(update={'allow_local_challenge':not body.allow_local_challenge}))
    trace = []
    def reviewer(role,ticket,p):
        trace.append(role)
        assert not p['external_allowed'] and not p['authorized_to_execute']
        if role=='data':
            return dict(outcome='maintain',reason='Keep original reading.',ref='dataset')
        if role=='challenge':
            if case=='lost_challenge': raise TimeoutError()
            return dict(claim_ref='claim',quote=quote,refs=['claim','observation'],verdict='narrow',
                        basis=dict(ref='observation',quote=observation),reason='The registered unit is lots.')
        if p.get('stage')=='independent_disposition':
            if case=='lost_lead': raise TimeoutError()
            review = p['review']
            return dict(binding=review['binding'],work_id=review['changes'][0]['work_id'],outcome='adopt',
                        reason='Correct the registered unit for this assertion only.')
        return dict(specialist_receipt=p['specialist_receipt'],outcome='maintain',next_step='targeted_review',
                    reason='Check the unit independently.',target=dict(basis='conflict',
                    prior_work=p['branches']['data']['work_id'],prior_quote=quote,supplement_quote=observation,
                    check='Compare the registered unit.',if_confirmed='Narrow unit assertion.',if_refuted='Keep unit.'))
    def index(parent,p):
        def mark(ref,doc,q,kind,origin,value):
            return dict(ref=ref,digest=seal(doc),start=doc.index(q),quote=q,kind=kind,origin=origin,
                        comparison='registered-unit',value=value)
        assert json.loads(p['value'])['semantics']['volume_unit']=='lot'
        return dict(parent=parent,passages=dict(
            claim=mark('prior_reply',canonical(p['prior_reply']),quote,'claim','specialist','lot' if case=='same_meaning' else 'share'),
            unit=mark('supplement',p['value'],observation,'observation','registration','lot')))
    def tick():
        return wake.tick(root,local_review=reviewer,challenge_index=None if case=='missing_index' else index)
    assert not wake.tick(root,local_review=None,challenge_index=index)
    assert tick() and tick()   # durable intake, then the real branch/lead inbox consumer
    assert trace==['data','lead']
    if case.startswith('after_'):
        name = 'collect' if case=='after_challenge_receipt' else 'dispose'
        commit = getattr(wake.k4,name)
        def interrupted(*a,**kw):
            commit(*a,**kw)
            raise InterruptedError()
        with monkeypatch.context() as patch:
            patch.setattr(wake.k4,name,interrupted)
            with pytest.raises(InterruptedError):
                while tick(): pass
    if case.startswith('lost_'):
        with pytest.raises(TimeoutError):
            while tick(): pass
    if case=='concurrent':
        with ThreadPoolExecutor(2) as pool:
            for _ in range(7):
                list(pool.map(lambda _:tick(),range(2)))
    for _ in range(8):
        if not tick(): break
    assert not tick()
    state = wake.status(root,job)
    expected = {'old_consent':('parent_only',[]),'same_meaning':('held',[]),'missing_index':('parent',[]),
                'lost_challenge':('challenge_claimed',['challenge']),'lost_lead':('lead_claimed',['challenge','lead'])}
    terminal, extra = expected.get(case,('returned',['challenge','lead']))
    assert state['state']==terminal and trace==['data','lead',*extra]
    assert bool(state['receipt']) == (terminal=='returned')
    with ws.connection(readonly=True) as db:
        for table in ('model_receipts','flow_v2_plans','flow_v2_starts'):
            assert db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]==0
