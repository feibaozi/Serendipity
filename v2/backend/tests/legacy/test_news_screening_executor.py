from copy import deepcopy
from importlib import import_module
import json
from threading import Barrier

import pytest

from app.db import connection
from app.news_policy.screening_store import run_screening, ScreeningStore
from test_screening_store import world, recall


def module():
    return import_module('app.news_policy.screening_executor')


def test_packet_observation_is_propagated_to_io_thread(world):
    from app.shared.llm.observation import bind,send
    class Sink:
        def __init__(self):self.events=[]
        def activity(self,*a,**k):self.events.append((a,k))
    sink=Sink();client=Client();original=client.post
    client.post=lambda body:send(original,body)
    conn=connection.get_conn()
    try:
        with bind(sink,'fixture-news'):
            result=run_screening(conn,network=world,recall=recall(world),batch_executor=module().JevScreening(Index(),client=client))
        assert result['status']=='complete'
        http=[(a,k) for a,k in sink.events if a[2]=='http']
        assert http and all(a[0]=='fixture-news' and k['call_ref'].startswith('jev_call_') for a,k in http)
        assert all(k['operations'] and k['task_count']>0 for _,k in http)
        assert any('entry' in k['operations'] for _,k in http)
        assert any('horizontal' in k['operations'] or 'vertical' in k['operations'] for _,k in http)
        for a,k in http:
            assert k['parent_activity_id']==k['call_ref']
            assert k['worker_slot']>=1 and k['worker_pool_id']
        packets=[(a,k) for a,k in sink.events if a[2]=='screening_packet']
        for a,k in packets:
            assert any(w[1]==k['parent_activity_id'] and w[2]=='worker' for w,_ in sink.events)
    finally:conn.close()


class Index:
    index_hash = 'fixture'
    def __init__(self): self.events = []
    def recall(self, material, profile, **kwargs):
        self.events.append([event['event_id'] for event in profile['events']])
        return {'retrieval_status':'complete', 'candidates':{}}


class Client:
    def __init__(self): self.calls = []
    def post(self, body):
        self.calls.append(deepcopy(body))
        return {'body':{'model':'jev-fixture', 'answers':{
            label:{'type':'choice','choice':'include','confidence':.5} for label in body['questions']}},
            'execution':{'provider':'fixture', 'attempts':[]}}


def test_all_propagation_rounds_use_local_channels_and_preserve_success(world):
    conn = connection.get_conn()
    client, index = Client(), Index()
    try:
        executor = module().JevScreening(index, client=client)
        result = run_screening(conn, network=world, recall=recall(world), batch_executor=executor)
        assert result['status'] == 'complete' and result['candidates'] == ['a','b']
        assert len(client.calls) == 2
        for body in client.calls:
            state = json.loads(body['state'])
            assert state['local_evidence']
            for view in state['local_views'].values():
                assert set(view['channels']) == {'name','business','vector_raw','vector_event'}
                assert all(channel['status']=='no_hit' for channel in view['channels'].values())
        assert index.events == [['e0']]
        before = '\n'.join(conn.iterdump())
        assert run_screening(conn, network=world, recall=recall(world), batch_executor=executor) == result
        assert len(client.calls) == 2 and '\n'.join(conn.iterdump()) == before
    finally:
        conn.close()


def test_invalid_jev_answer_remains_pending_and_is_not_retried_in_same_run(world):
    client = Client()
    def bad(body):
        client.calls.append(body)
        return {'body':{'model':'fixture','answers':{}}, 'execution':{}}
    client.post = bad
    conn = connection.get_conn()
    try:
        result = run_screening(conn, network=world, recall=recall(world),
                               batch_executor=module().JevScreening(Index(), client=client))
        assert result['status'] == 'pending' and len(client.calls) == 1
        assert conn.execute('SELECT status FROM news_screening_task_v2').fetchone()[0] == 'failed'
        assert conn.execute('SELECT status FROM news_screening_call_v2').fetchone()[0] == 'failed'
    finally:
        conn.close()


def test_saved_valid_response_recovers_commit_interruption_without_new_request(world, monkeypatch):
    graph = deepcopy(world.graph)
    graph['edges'] = []
    from app.news_policy.traversal import Network
    net = Network(graph, world.profiles, world.source, world.events)
    conn = connection.get_conn()
    client = Client()
    original = ScreeningStore.finish
    def interrupt(*args, **kwargs): raise RuntimeError('fixture commit interruption')
    monkeypatch.setattr(ScreeningStore, 'finish', interrupt)
    try:
        with pytest.raises(RuntimeError):
            run_screening(conn, network=net, recall=recall(net),
                          batch_executor=module().JevScreening(Index(), client=client))
        monkeypatch.setattr(ScreeningStore, 'finish', original)
        conn.execute('UPDATE news_screening_task_v2 SET lease_until=0')
        conn.commit()
        result = run_screening(conn, network=net, recall=recall(net),
                              batch_executor=module().JevScreening(Index(), client=client))
        assert result['status'] == 'complete' and len(client.calls) == 1
    finally:
        conn.close()


def test_partial_local_retrieval_cannot_generate_a_semantic_exclusion(world):
    index, client = Index(), Client()
    index.recall = lambda *a, **kw:{'retrieval_status':'partial', 'candidates':{}}
    conn = connection.get_conn()
    try:
        with pytest.raises(ValueError, match='incomplete_local_channels'):
            run_screening(conn, network=world, recall=recall(world),
                          batch_executor=module().JevScreening(index, client=client))
        assert not client.calls
        assert conn.execute("SELECT COUNT(*) FROM news_screening_task_v2 WHERE status='success'").fetchone()[0] == 0
    finally:
        conn.close()


def test_requests_are_split_losslessly_and_http_can_run_concurrently(world):
    from app.news_policy.traversal import Network
    ids = [f'node{i}' for i in range(33)]
    profiles = {oid:{'object_id':oid,'identity':{'name':oid},'claims':[]} for oid in ids}
    net = Network({'profiles':[{'id':oid,'terminal':False} for oid in ids], 'edges':[]},
                  profiles,world.source,world.events)
    conn = connection.get_conn()
    client, barrier = Client(), Barrier(2)
    original = client.post
    def concurrent(body):
        barrier.wait(timeout=10)
        return original(body)
    client.post = concurrent
    try:
        result = run_screening(conn,network=net,recall=recall(net,entries=ids),
                               batch_executor=module().JevScreening(Index(),client=client))
        assert result['status']=='complete' and len(result['candidates'])==33
        assert len(client.calls)==2
        assert sum(len(body['questions']) for body in client.calls)==33
        assert all(len(body['questions'])<=32 and module().RateGate.estimate(body)<=module().CONTEXT_BUDGET
                   for body in client.calls)
        assert conn.execute('SELECT COUNT(*) FROM news_screening_call_v2').fetchone()[0]==2
    finally:
        conn.close()


def test_oversized_single_task_is_not_truncated_or_sent(world):
    from app.news_policy.traversal import Network
    profiles = deepcopy(world.profiles)
    profiles['a']['identity']['definition'] = 'x'*200000
    net = Network(world.graph,profiles,world.source,world.events)
    conn = connection.get_conn()
    client = Client()
    try:
        result = run_screening(conn,network=net,recall=recall(net),
                               batch_executor=module().JevScreening(Index(),client=client))
        assert result['status']=='pending' and not client.calls
        assert 'capacity' in conn.execute('SELECT error FROM news_screening_task_v2').fetchone()[0]
    finally:
        conn.close()


def test_group_context_budget_is_separate_from_per_second_rate_budget(monkeypatch):
    executor = module().JevScreening(Index(),client=Client())
    # Each additional item adds 10k estimated tokens; the old 80k rate gate
    # allowed a 40k context which exceeds the provider's 32k per-question limit.
    monkeypatch.setattr(executor,'_body',lambda items:{'state':'x'*(20000*len(items))})
    items = [(str(i),{'operation':'entry'}, {}) for i in range(4)]
    groups = list(executor._groups(items))
    assert [len(group) for group in groups] == [2,2]
    assert [item for group in groups for item in group] == items


def test_single_task_over_context_limit_is_pending_without_external_call(world):
    from app.news_policy.traversal import Network
    profiles = deepcopy(world.profiles)
    profiles['a']['identity']['definition'] = 'x'*70000
    net = Network(world.graph,profiles,world.source,world.events)
    conn = connection.get_conn()
    client = Client()
    try:
        result = run_screening(conn,network=net,recall=recall(net),
                               batch_executor=module().JevScreening(Index(),client=client))
        assert result['status']=='pending' and not client.calls
        assert 'context_capacity' in conn.execute('SELECT error FROM news_screening_task_v2').fetchone()[0]
    finally:
        conn.close()


def second_network(conn, world):
    from app.data_history.news import upsert_news_records
    from app.news_policy.event_profile_store import ensure_profile
    from app.news_policy.event_profile import traversal_source, traversal_events
    from app.news_policy.traversal import Network
    from test_news_pipeline import source_reply
    nid = upsert_news_records([{'title': 'Second article', 'summary': 'An event occurred.',
        'published_at': '2026-09-02T09:00:00+08:00'}], source_id='fixture')['news_ids'][0]
    saved = ensure_profile(conn, news_id=nid, executor=source_reply)['record']
    return Network(world.graph, world.profiles, traversal_source(saved['material']), traversal_events(saved['profile']))


@pytest.mark.parametrize('failure', ['timeout', 'invalid_response', 'credit_then_timeout'])
def test_local_failure_does_not_halt_another_article_or_repeat_same_article(world, failure):
    from app.news_policy.model_transport import ModelTransportError
    client = Client()
    good = client.post
    def post(body):
        if not client.calls:
            client.calls.append(deepcopy(body))
            if failure in {'timeout', 'credit_then_timeout'}:
                attempts = ([{'http_status': 403, 'credit_exhausted': True, 'key_slot': 1}]
                            if failure == 'credit_then_timeout' else [])
                raise ModelTransportError('typesafe_official', attempts + [{'error_type': 'ReadTimeout', 'key_slot': 2}])
            return {'body': {'answers': {}}, 'execution': {}}
        return good(body)
    client.post = post
    conn = connection.get_conn()
    try:
        executor = module().JevScreening(Index(), client=client)
        assert run_screening(conn, network=world, recall=recall(world), batch_executor=executor)['status'] == 'pending'
        other = second_network(conn, world)
        assert run_screening(conn, network=other, recall=recall(other), batch_executor=executor)['status'] == 'complete'
        count = len(client.calls)
        run_screening(conn, network=world, recall=recall(world), batch_executor=executor)
        run_screening(conn, network=other, recall=recall(other), batch_executor=executor)
        assert len(client.calls) == count == 3
        assert executor.halted is False
    finally:
        conn.close()


@pytest.mark.parametrize('attempt', [{'http_status': 401}, {'http_status': 403}, {'error_type': 'all_keys_exhausted'}])
def test_service_failure_still_halts_external_screening(world, attempt):
    from app.news_policy.model_transport import ModelTransportError
    client = Client()
    def post(body):
        client.calls.append(body)
        raise ModelTransportError('typesafe_official', [attempt])
    client.post = post
    conn = connection.get_conn()
    try:
        executor = module().JevScreening(Index(), client=client)
        run_screening(conn, network=world, recall=recall(world), batch_executor=executor)
        other = second_network(conn, world)
        run_screening(conn, network=other, recall=recall(other), batch_executor=executor)
        assert len(client.calls) == 1
        assert executor.halted is True
    finally:
        conn.close()
