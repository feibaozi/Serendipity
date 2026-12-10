import json
import pytest
from app.research_lab.planning import ResearchWorkspace
from app.research_lab.model_access import ModelAccess, packet_hash


ROUTE=dict(model='deepseek-flash', endpoint='https://api.deepseek.com/v1',max_output=2000,
           input_price='1',output_price='3',extra_params={'thinking':{'type':'enabled'}})
PACKET={'original_text':'测试灵感','data_catalog':{'fields':['volume','close'],'availability':'unknown'}}
CARD=dict(original_text='测试灵感',question='测试关联',purpose='association',symbols=['X'],signal='volume_ratio_20',
          outcome='adjusted_close_return_5',decision_time='after_close',research_mode='retrospective')


def fixture(tmp_path, **limits):
    ws=ResearchWorkspace(tmp_path/'lab');project=ws.create_project();access=ModelAccess(ws,ROUTE)
    grant=access.authorize(project,PACKET,approved_by='fixture-user',max_calls=1,max_tokens=10000,
                           max_cost_micros=100000,output_tokens=1000,**limits)
    return access,grant


def reply():return dict(content=json.dumps(CARD),finish_reason='stop',model='deepseek-flash',
    usage={'prompt_tokens':100,'completion_tokens':80},request_id='synthetic')


def test_explicit_grant_fixed_receipt_and_idempotency(tmp_path):
    a,g=fixture(tmp_path);calls=[]
    r=a.invoke(g,PACKET,'one',simulate=lambda *args:(calls.append(1) or reply()))
    assert r['status']=='returned' and r['cost_micros']==340 and r['mode']=='simulation'
    assert a.invoke(g,PACKET,'one',simulate=lambda *args:pytest.fail('duplicate'))==r
    assert calls==[1]


def test_live_disabled_without_sending(tmp_path):
    a,g=fixture(tmp_path)
    with pytest.raises(ValueError,match='live disabled'):a.invoke(g,PACKET,'one')
    assert a.ledger(g)==[]


def test_unknown_keeps_reservation_and_never_retries(tmp_path):
    a,g=fixture(tmp_path)
    def fail(*args):raise TimeoutError('secret response must not be logged')
    r=a.invoke(g,PACKET,'one',simulate=fail)
    assert r['status']=='unknown' and r['cost_micros'] is None
    assert r['http_status'] is None and r['elapsed_ms'] >= 0
    assert 'secret' not in json.dumps(r)
    assert a.invoke(g,PACKET,'one',simulate=lambda *args:pytest.fail('retry'))==r
    with pytest.raises(ValueError,match='budget'):a.invoke(g,PACKET,'two',simulate=lambda *a:reply())


@pytest.mark.parametrize("code,expected", [(429,429),(503,503),(True,None),(999,None),("secret",None)])
def test_transport_error_metadata_never_releases_reservation(tmp_path,monkeypatch,code,expected):
    access,grant=fixture(tmp_path)
    ticks=iter([100_000_000,123_999_999])
    monkeypatch.setattr('app.research_lab.model_access.monotonic_ns',lambda:next(ticks))
    def fail(*args):
        exc=RuntimeError("secret response body")
        exc.status_code=code
        raise exc
    receipt=access.invoke(grant,PACKET,'one',simulate=fail)
    assert receipt['http_status']==expected and receipt['elapsed_ms']==23
    assert receipt['status']=='unknown' and receipt['cost_micros'] is None
    assert 'secret' not in json.dumps(receipt)
    with access.workspace.connection(readonly=True) as db:
        charge=db.execute('SELECT cost_charge FROM model_receipts WHERE grant_id=?',(grant,)).fetchone()[0]
    assert charge==receipt['reserved_cost_micros']>0
    assert access.ledger(grant)==[receipt]
    assert access.invoke(grant,PACKET,'one',simulate=fail)==receipt


def test_payload_route_revision_and_revoke_are_bound(tmp_path):
    a,g=fixture(tmp_path)
    with pytest.raises(ValueError,match='payload'):a.invoke(g,dict(PACKET,original_text='new'), 'one',simulate=lambda *a:reply())
    a.route=dict(ROUTE,endpoint='https://other.example/v1')
    with pytest.raises(ValueError,match='route'):a.invoke(g,PACKET,'one',simulate=lambda *a:reply())
    a.route=ROUTE;a.revoke(g)
    with pytest.raises(ValueError,match='revoked'):a.invoke(g,PACKET,'one',simulate=lambda *a:reply())


def test_missing_usage_not_zero_and_invalid_answer_still_charged(tmp_path):
    a,g=fixture(tmp_path)
    r=reply();r['content']='not json'
    result=a.invoke(g,PACKET,'one',simulate=lambda *args:r)
    assert result['status']=='rejected' and result['cost_micros']==340
    b,h=fixture(tmp_path/'second');r=reply();r.update(usage=None,http_status=200)
    result=b.invoke(h,PACKET,'one',simulate=lambda *args:r)
    assert result['http_status']==200 and result['cost_micros'] is None and result['reserved_tokens']>0


def test_no_model_self_authorization_and_budget_before_dispatch(tmp_path):
    ws=ResearchWorkspace(tmp_path/'lab');p=ws.create_project();a=ModelAccess(ws,ROUTE)
    with pytest.raises(ValueError,match='budget'):
        a.authorize(p,PACKET,approved_by='user',max_calls=1,max_tokens=1,max_cost_micros=1,output_tokens=1000)
    with pytest.raises(ValueError,match='confirmation'):
        a.authorize(p,PACKET,approved_by='',max_calls=1,max_tokens=10000,max_cost_micros=100000,output_tokens=1000)


def test_raw_paths_or_data_not_in_packet_allowlist(tmp_path):
    ws=ResearchWorkspace(tmp_path/'lab');p=ws.create_project();a=ModelAccess(ws,ROUTE)
    with pytest.raises(ValueError,match='packet'):
        a.authorize(p,dict(PACKET,snapshot='C:/db'),approved_by='u',max_calls=1,max_tokens=10000,max_cost_micros=100000,output_tokens=1000)


def test_simulation_grant_never_authorizes_live(tmp_path,monkeypatch):
    a,g=fixture(tmp_path);a.live_enabled=True
    monkeypatch.setattr('app.research_lab.model_access.send_once',lambda *args:pytest.fail('live send forbidden'))
    with pytest.raises(ValueError,match='mode mismatch'):a.invoke(g,PACKET,'one')
    assert a.ledger(g)==[]


def test_atomic_reservation_blocks_parallel_overspend(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    a,g=fixture(tmp_path);entered=Event();release=Event()
    def blocked(*args):
        entered.set();assert release.wait(10);return reply()
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(a.invoke,g,PACKET,'one',simulate=blocked)
        assert entered.wait(10)
        try:
            with pytest.raises(ValueError,match='budget'):
                a.invoke(g,PACKET,'two',simulate=lambda *args:pytest.fail('overspend'))
            assert a.invoke(g,PACKET,'one',simulate=lambda *args:pytest.fail('duplicate'))['status']=='unknown'
        finally:release.set()
        assert first.result()['status']=='returned'


def test_missing_prices_allow_only_explicit_token_budget(tmp_path):
    ws=ResearchWorkspace(tmp_path/'lab');p=ws.create_project();a=ModelAccess(ws,dict(ROUTE,input_price=None))
    with pytest.raises(ValueError,match='price unknown'):
        a.authorize(p,PACKET,approved_by='user',max_calls=1,max_tokens=10000,max_cost_micros=100000,output_tokens=1000)
    g=a.authorize(p,PACKET,approved_by='user',max_calls=1,max_tokens=10000,max_cost_micros=None,output_tokens=1000)
    r=a.invoke(g,PACKET,'one',simulate=lambda *args:reply())
    assert r['cost_micros'] is None


def test_usage_over_reservation_revokes_future_sends(tmp_path):
    a,g=fixture(tmp_path)
    r=reply();r['usage']={'prompt_tokens':999999,'completion_tokens':1}
    assert a.invoke(g,PACKET,'one',simulate=lambda *args:r)['budget_breach']
    with pytest.raises(ValueError,match='revoked'):a.invoke(g,PACKET,'two',simulate=lambda *args:reply())


def test_expired_or_stale_grant_blocks_before_send(tmp_path,monkeypatch):
    a,g=fixture(tmp_path)
    with a.workspace.connection() as c:
        c.execute('UPDATE projects SET revision=1')
    with pytest.raises(ValueError,match='stale'):a.invoke(g,PACKET,'one',simulate=lambda *args:reply())
    with a.workspace.connection() as c:c.execute('UPDATE projects SET revision=0')
    monkeypatch.setattr('app.research_lab.model_access.time.time',lambda:10**15)
    with pytest.raises(ValueError,match='expired'):a.invoke(g,PACKET,'one',simulate=lambda *args:reply())


def test_existing_channel_with_fake_sdk_no_router_or_real_network(monkeypatch):
    import sys
    from contextlib import contextmanager
    from types import SimpleNamespace
    from app.research_lab import model_channel
    from app.news_policy import model_transport
    captured={};order=[]
    route=dict(ROUTE,key_env='DEEPSEEK_API_KEY',max_output=1000)
    @contextmanager
    def lease(**kw):yield '0' if '0' not in kw['excluded'] else '1'
    class Client:
        def __init__(self,**kw):
            captured['client']=kw
            self.chat=SimpleNamespace(completions=SimpleNamespace(with_raw_response=SimpleNamespace(create=self.create)))
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def create(self,**kw):
            order.append('http');captured['body']=kw
            response=SimpleNamespace(choices=[SimpleNamespace(finish_reason='stop',message=SimpleNamespace(content=json.dumps(CARD)))],
                model='deepseek-flash',usage=None,_request_id='fake')
            return SimpleNamespace(status_code=201,parse=lambda:response)
    monkeypatch.setitem(sys.modules,'openai',SimpleNamespace(OpenAI=Client))
    monkeypatch.setattr(model_channel,'configured_route',lambda:route)
    monkeypatch.setattr(model_transport,'settings',lambda:{'DEEPSEEK_API_KEY':'unavailable','DEEPSEEK_API_KEY_2':'available'})
    checked=[]
    monkeypatch.setattr(model_channel,'available_account',lambda key:checked.append(key) or key=='available')
    monkeypatch.setattr(model_transport,'account_pool',lambda *args:SimpleNamespace(lease=lease))
    result=model_channel.send_once(route,PACKET,1000,before_send=lambda:order.append('authorize'))
    assert result['http_status']==201 and result['request_id']=='fake' and order==['authorize','http']
    assert checked==['unavailable','available'] and captured['client']['api_key']=='available'
    monkeypatch.setattr(model_channel,'available_account',lambda key:False)
    with pytest.raises(ValueError,match="no verified available"):
        model_channel.send_once(route,PACKET,1000,before_send=lambda:pytest.fail("both unavailable"))
    assert captured['client']['max_retries']==0 and captured['body']['max_tokens']==1000
    assert captured['body']['extra_body']==ROUTE['extra_params']


def test_queued_authorization_is_rechecked_after_revocation(tmp_path):
    a,g=fixture(tmp_path)
    with a.workspace.connection(readonly=True) as c:
        grant=json.loads(c.execute('SELECT document FROM model_grants WHERE grant_id=?',(g,)).fetchone()[0])
    a._before_send(grant)
    a.revoke(g)
    with pytest.raises(ValueError,match='while queued'):a._before_send(grant)
