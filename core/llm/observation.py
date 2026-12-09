"""Optional, bounded observation. Never schedules or retries business work."""
from contextvars import ContextVar
from contextlib import contextmanager
from functools import wraps
from uuid import uuid4
import threading

current = ContextVar('news_observation', default=None)
parent_stage = ContextVar('news_observation_stage',default=None)
parent_activity = ContextVar('news_observation_activity',default=None)
packet = ContextVar('news_observation_packet',default={})
resource = ContextVar('news_observation_resource',default={})
attempt_context = ContextVar('news_observation_attempt', default={})


def transition(kind, *, stage=None, work_key=None, attempt_id=None, scope=None, **fields):
    """Explicit decisions only; observation must never change execution."""
    context = current.get()
    if context and context[0] is not None:
        try:
            identity = {**attempt_context.get(), **{k: v for k, v in
                dict(stage=stage, work_key=work_key, attempt_id=attempt_id, scope=scope).items() if v is not None}}
            context[0].transition(context[1], kind, **identity,
                activity_id=parent_activity.get(), **fields)
        except Exception:
            pass


@contextmanager
def attempt(stage, work_key, attempt_id, *, scope='branch'):
    token = attempt_context.set(dict(stage=stage, work_key=work_key, attempt_id=attempt_id, scope=scope))
    transition('attempt_started')
    try:
        yield
    finally:
        attempt_context.reset(token)


@contextmanager
def bind(observer, news_id):
    token=current.set((observer,news_id))
    try:
        yield
    finally:
        current.reset(token)


def emit(activity_id, stage, state, **fields):
    context=current.get()
    if context:
        try:
            context[0].activity(context[1],activity_id,stage,state,**{
                'parent_stage':parent_stage.get(),'parent_activity_id':parent_activity.get(),
                **resource.get(),**packet.get(),
                **{k:v for k,v in attempt_context.get().items() if k != 'stage'},**fields})
        except Exception:
            pass


@contextmanager
def phase(stage, *, activity_id=None, **fields):
    key=activity_id or uuid4().hex
    owner=parent_activity.get()
    owner_stage=parent_stage.get()
    emit(key,stage,'running',**fields)
    token=parent_stage.set(stage)
    activity_token=parent_activity.set(key)
    try:
        yield key
    except BaseException:
        emit(key,stage,'failed',parent_activity_id=owner,parent_stage=owner_stage,**fields)
        raise
    else:
        emit(key,stage,'returned',parent_activity_id=owner,parent_stage=owner_stage,**fields)
    finally:
        parent_activity.reset(activity_token)
        parent_stage.reset(token)


def observed(stage):
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args,**kwargs):
            with phase(stage):
                return fn(*args,**kwargs)
        return wrapped
    return decorate


def send(fn,*args,**kwargs):
    # Invocation boundary only: SDK may perform internal transport retries.
    with phase('http'):
        return fn(*args,**kwargs)


class CapacityObserver:
    def __init__(self,alias,capacity=None, *, provider=None,configured_enabled=None,requests_per_minute=None):
        self.alias=alias
        self.capacity=capacity
        self.provider=provider
        self.configured_enabled=configured_enabled
        self.requests_per_minute=requests_per_minute
        self.id=uuid4().hex
        self.lock=threading.Lock()
        self.occupied=set()
        self.local=threading.local()

    def waiting(self):
        self.register()
        key=uuid4().hex
        self.local.key=key
        emit(key,'account','waiting',pool_id=self.id,account_alias=self.alias)

    def acquired(self,ok):
        key=self.local.key
        if not ok:
            emit(key,'account','failed',pool_id=self.id,account_alias=self.alias)
            return
        with self.lock:
            slot=1
            while slot in self.occupied:slot+=1
            self.occupied.add(slot)
        self.local.slot=slot
        self.local.token=resource.set({**resource.get(),'pool_id':self.id,'account_alias':self.alias,'request_slot':slot,'lease_id':key})
        self.state('running')

    def state(self,state):
        if not hasattr(self.local,'slot'):return
        emit(self.local.key,'account',state,pool_id=self.id,account_alias=self.alias,request_slot=self.local.slot)

    def released(self):
        if not hasattr(self.local,'slot'):return
        with self.lock:self.occupied.discard(self.local.slot)
        self.state('released')
        resource.reset(self.local.token)
        del self.local.slot

    def register(self):
        register_resource(self.id,kind='account_pool',provider=self.provider,
            accounts=[{'account_alias':self.alias,'capacity':self.capacity,'requests_per_minute':self.requests_per_minute}],
            capacity=self.capacity,configured_enabled=self.configured_enabled)


def register_resource(pool_id, **metadata):
    context=current.get()
    if context:
        try:
            context[0].register_resource(pool_id,stage=parent_stage.get(),**metadata)
        except Exception:
            pass


def register_sources(sources):
    context=current.get()
    if context:
        try:
            context[0].register_sources(sources)
        except Exception:
            pass


class WorkerPoolObserver:
    """Observe existing executor threads; never acquire capacity or submit work."""
    def __init__(self,role,capacity):
        self.id=uuid4().hex
        self.role,self.capacity=role,capacity
        self.lock=threading.Lock()
        self.threads={}

    def register(self):
        register_resource(self.id,kind='worker_pool',role=self.role,capacity=self.capacity)

    def queued(self,key):
        self.register()
        emit(key,'worker','queued',worker_pool_id=self.id,worker_role=self.role)

    def run(self,key,fn,*args):
        with self.lock:
            name=threading.current_thread().name
            self.threads.setdefault(name,len(self.threads)+1)
            slot=self.threads[name]
        owner=parent_activity.get()
        fields={'worker_pool_id':self.id,'worker_role':self.role,'worker_slot':slot}
        emit(key,'worker','running',**fields)
        token=parent_activity.set(key)
        resource_token=resource.set({**resource.get(),**fields})
        try:
            result=fn(*args)
        except BaseException:
            emit(key,'worker','failed',parent_activity_id=owner,**fields)
            raise
        else:
            emit(key,'worker','returned',parent_activity_id=owner,**fields)
            return result
        finally:
            resource.reset(resource_token)
            parent_activity.reset(token)


@contextmanager
def capacity(semaphore,observer):
    observer.waiting()
    semaphore.acquire()
    observer.acquired(True)
    try:yield
    finally:
        semaphore.release()
        observer.released()
