import threading
import pytest
import app
from app.shared.llm.observation import bind,send,capacity,CapacityObserver,packet
from app.shared.llm.key_pool import KeySlot
from app.news_policy.live_snapshot import ArticleObserver,read_snapshot


class Sink:
    def __init__(self):self.events=[]
    def activity(self,*args,**kwargs):self.events.append((args,kwargs))


def test_keyslot_rate_and_http_failure_release():
    sink=Sink();slot=KeySlot('fixture','fixture',max_concurrency=1)
    with bind(sink,'news'):
        assert slot.acquire(.1)
        try:
            slot.wait_for_rate_window()
            def http():
                assert sink.events[-1][0][2:]==('http','running')
                raise ValueError('fixture')
            with pytest.raises(ValueError):send(http)
        finally:slot.release()
    states=[a[3] for a,_ in sink.events]
    assert states==['waiting','running','waiting_rate','running','running','failed','released']
    assert slot.active_count==0 and slot._observation.occupied==set()
    assert all(k['account_alias']=='fixture' and k['request_slot']==1 for a,k in sink.events if a[2]=='http')


def test_ark_existing_semaphore_and_packet_context():
    sink=Sink();sem=threading.BoundedSemaphore(1);obs=CapacityObserver('ark')
    with bind(sink,'article'):
        token=packet.set({'call_ref':'call-fixture','operations':['horizontal'],'task_count':2})
        try:
            with pytest.raises(RuntimeError):
                with capacity(sem,obs):
                    assert not sem.acquire(False)
                    send(lambda:(_ for _ in ()).throw(RuntimeError('fixture')))
        finally:packet.reset(token)
    assert sem.acquire(False)
    sem.release()
    assert all(k['call_ref']=='call-fixture' for _,k in sink.events)
    assert all(k['account_alias']=='ark' and k['request_slot']==1 for a,k in sink.events if a[2]=='http')
    assert not obs.occupied


def test_health_and_broken_observer_do_not_change_result(tmp_path):
    class Broken:
        def activity(self,*a,**k):raise RuntimeError('observation only')
    with bind(Broken(),'n'):
        assert send(lambda:42)==42
    path=tmp_path/'obs'
    observer=ArticleObserver(path,'batch',[])
    for i in range(130):observer.activity('n',str(i),'http','running')
    observer.close()
    result=read_snapshot(path)
    assert result['health']['dropped_updates']==2
    assert len(result['articles'][0]['activities'])==128
