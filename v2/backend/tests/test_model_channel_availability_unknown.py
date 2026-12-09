"""Only explicit account unavailability permits another account before model send."""
from contextlib import contextmanager
from types import SimpleNamespace
import sys
import httpx
import pytest
from app.news_policy import model_transport
from app.research_lab import model_channel
from test_research_lab_model_access import PACKET, ROUTE


@pytest.mark.parametrize('case',['network','bad_json','missing','wrong_shape','numeric','null','http_403','http_429','http_500','http_302'])
def test_ambiguous_balance_result_has_safe_unknown_type(monkeypatch,case):
    def get(*args,**kwargs):
        if case=='network': raise httpx.ConnectError('PRIVATE_NETWORK_AND_ACCOUNT_DETAILS')
        if case=='bad_json': return httpx.Response(200,content=b'PRIVATE_UNPARSED_CONTENT')
        if case=='missing': return httpx.Response(200,json={})
        if case=='wrong_shape': return httpx.Response(200,json=['PRIVATE_BALANCE'])
        if case=='numeric': return httpx.Response(200,json=dict(is_available=1))
        if case=='null': return httpx.Response(200,json=dict(is_available=None))
        return httpx.Response(int(case.removeprefix('http_')),json=dict(is_available=False))
    monkeypatch.setattr(httpx,'get',get)
    with pytest.raises(model_channel.AccountAvailabilityUnknown) as caught:
        model_channel.available_account('PRIVATE_FIXED_KEY')
    assert str(caught.value)=='DeepSeek account availability unknown'
    assert caught.value.__cause__ is None and 'PRIVATE' not in str(caught.value)


@pytest.mark.parametrize('status,available,expected',[(200,True,True),(200,False,False),(401,None,False)])
def test_only_explicit_balance_or_authentication_result_returns_bool(monkeypatch,status,available,expected):
    monkeypatch.setattr(httpx,'get',lambda *args,**kwargs:httpx.Response(status,json=dict(is_available=available)))
    assert model_channel.available_account('PRIVATE_FIXED_KEY') is expected


def setup_accounts(monkeypatch,availability,*,create_error=False):
    route=dict(ROUTE,key_env='DEEPSEEK_API_KEY',max_output=1000)
    observed=dict(leases=[],checked=[],before=[],creates=[],clients=[])
    keys=['PRIVATE_FIXED_ACCOUNT_1','PRIVATE_FIXED_ACCOUNT_2']
    @contextmanager
    def lease(*,timeout,excluded):
        selected=next(str(index) for index in range(2) if str(index) not in excluded)
        observed['leases'].append(selected)
        yield selected
    def pool(service,all_keys):
        assert service=='deepseek' and list(all_keys)==keys
        return SimpleNamespace(lease=lease)
    def get(url,*,headers,timeout,follow_redirects):
        index=keys.index(headers['Authorization'].removeprefix('Bearer '))
        observed['checked'].append(index)
        if availability=='unknown': raise httpx.ConnectError('PRIVATE_BALANCE_PRECHECK_ERROR')
        return httpx.Response(200,json=dict(is_available=availability=='available' or index==1))
    class Client:
        def __init__(self,**kwargs):
            observed['clients'].append((keys.index(kwargs['api_key']),kwargs['max_retries']))
            self.chat=SimpleNamespace(completions=SimpleNamespace(with_raw_response=SimpleNamespace(create=self.create)))
        def __enter__(self):return self
        def __exit__(self,*args):return None
        def create(self,**kwargs):
            observed['creates'].append('sent')
            if create_error:raise TimeoutError('fixed transport after send')
            value=SimpleNamespace(choices=[],model='deepseek-flash',usage=None)
            return SimpleNamespace(status_code=200,parse=lambda:value)
    monkeypatch.setitem(sys.modules,'openai',SimpleNamespace(OpenAI=Client))
    monkeypatch.setattr(model_channel,'configured_route',lambda:route)
    monkeypatch.setattr(model_transport,'settings',lambda:{'DEEPSEEK_API_KEY':keys[0],'DEEPSEEK_API_KEY_2':keys[1]})
    monkeypatch.setattr(model_transport,'account_pool',pool)
    monkeypatch.setattr(httpx,'get',get)
    return route,observed


@pytest.mark.parametrize('native',[False,True])
def test_unknown_precheck_does_not_lease_next_account_or_authorize_or_send(monkeypatch,native):
    route,seen=setup_accounts(monkeypatch,'unknown')
    with pytest.raises(model_channel.AccountAvailabilityUnknown):
        model_channel.send_once(route,PACKET,1000,before_send=lambda:seen['before'].append('authorized'),native_request=native)
    assert seen==dict(leases=['0'],checked=[0],before=[],creates=[],clients=[])


def test_explicit_false_checks_next_account_but_sent_exception_never_does(monkeypatch):
    route,seen=setup_accounts(monkeypatch,'first_false')
    model_channel.send_once(route,PACKET,1000,before_send=lambda:seen['before'].append('authorized'))
    assert seen==dict(leases=['0','1'],checked=[0,1],before=['authorized'],creates=['sent'],clients=[(1,0)])
    route,seen=setup_accounts(monkeypatch,'available',create_error=True)
    with pytest.raises(TimeoutError):
        model_channel.send_once(route,PACKET,1000,before_send=lambda:seen['before'].append('authorized'))
    assert seen==dict(leases=['0'],checked=[0],before=['authorized'],creates=['sent'],clients=[(0,0)])


def test_model_access_records_unknown_precheck_without_sending_or_rechecking_original_ticket(tmp_path,monkeypatch):
    from app.research_lab.model_access import ModelAccess
    from app.research_lab.planning import ResearchWorkspace
    route,seen=setup_accounts(monkeypatch,'unknown')
    workspace=ResearchWorkspace(tmp_path/'workspace')
    project=workspace.create_project()
    access=ModelAccess(workspace,route,live_enabled=True)
    grant=access.authorize(project,PACKET,approved_by='fixed-engineering-fixture',max_calls=1,
        max_tokens=100000,max_cost_micros=1000000,output_tokens=1000,live_authorized=True,external_allowed=True)
    original=access.invoke(grant,PACKET,'original-availability-precheck')
    assert original['status']=='unknown' and original['transport_phase']=='local_pre_send_rejected'
    assert original['error_type']=='AccountAvailabilityUnknown'
    assert original['http_status'] is None and original['usage'] is None and original['elapsed_ms'] is None
    assert seen==dict(leases=['0'],checked=[0],before=[],creates=[],clients=[])
    assert 'PRIVATE' not in str(original)
    assert access.invoke(grant,PACKET,'original-availability-precheck')==original
    assert seen==dict(leases=['0'],checked=[0],before=[],creates=[],clients=[])
    assert len(access.ledger(grant))==1
