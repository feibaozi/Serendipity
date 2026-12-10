"""Small, separate observation store; readers never initialize it."""
import json
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
import threading
from copy import deepcopy
from app.news_policy.live_topology import topology
from uuid import uuid4

TRANSITION_LIMIT = 1024
ISSUE_LIMIT = 4096


def activity_record(previous,key,stage,state,fields):
    now=time.time()
    record={**previous,'activity_id':key,'stage':stage,'state':state,'updated_at':now,**fields}
    if state in ('queued','waiting','waiting_rate'):
        record.setdefault('first_wait_at',now)
    if state=='running':
        record.setdefault('started_at',now)
    if state in ('returned','released','succeeded','failed','interrupted'):
        record['finished_at']=now
    return record


class ArticleObserver:
    """Opt-in article observer. Returned means worker returned, not business success."""
    def __init__(self, path, batch_id, articles, *, resume=False):
        self.path,self.batch_id=path,batch_id
        self.rows={a['news_id']:{**a,'state':'queued'} for a in articles}
        self.lock=threading.Lock()
        self.slots={}
        self.health={'write_failures':0,'dropped_updates':0}
        self.batch_activities={}
        self.resources={}
        self.sources=None
        self.transitions=[]
        self.issues={}
        self.sequence=0
        if resume and Path(path).exists():
            try:
                with closing(sqlite3.connect(Path(path).as_uri()+'?mode=ro', uri=True, timeout=.1)) as conn:
                    saved=conn.execute('SELECT payload FROM snapshots WHERE batch_id=?',(batch_id,)).fetchone()
                if saved:
                    payload=json.loads(saved[0])
                    self.rows={a['news_id']:a for a in payload['articles']}
                    self.batch_activities=payload['batch_activities']
                    self.health=payload['health']
                    saved_topology=payload.get('topology',{})
                    self.resources=saved_topology.get('resources',{})
                    for value in self.resources.values():
                        value['registration_status']='previous_observation'
                    self.sources=saved_topology.get('collection',{}).get('sources')
                    observation=payload.get('transitions') or {}
                    self.transitions=observation.get('events',[])[-TRANSITION_LIMIT:]
                    self.sequence=observation.get('last_sequence',0)
                    self.issues={i['key']:i for i in observation.get('issues',[])[:ISSUE_LIMIT]}
            except (OSError,sqlite3.Error,ValueError,KeyError,TypeError):
                self.health['dropped_updates']+=1
        self.stop=threading.Event()
        self.thread=threading.Thread(target=self._write,daemon=True,name='news-observation')
        self.thread.start()

    def _write(self):
        while True:
            with self.lock:
                rows=[{**r,'activities':dict(r.get('activities',{}))} for r in self.rows.values()]
                health=dict(self.health)
                batch=dict(self.batch_activities)
                graph=topology(deepcopy(self.resources),self.sources,recorded=True)
                transitions=self._transitions()
            if not publish(self.path,self.batch_id,rows,health,batch,graph,transitions):
                with self.lock:self.health['write_failures']+=1
            if self.stop.wait(.5):
                with self.lock:
                    rows=[{**r,'activities':dict(r.get('activities',{}))} for r in self.rows.values()]
                    health=dict(self.health)
                    batch=dict(self.batch_activities)
                    graph=topology(deepcopy(self.resources),self.sources,recorded=True)
                    transitions=self._transitions()
                publish(self.path,self.batch_id,rows,health,batch,graph,transitions)
                return

    def close(self):
        with self.lock:
            for activity in self.batch_activities.values():
                if activity['state'] in ('running','waiting'):
                    activity['state']='interrupted'
            for row in self.rows.values():
                if row['state'] in ('queued','running'):
                    row['state']='interrupted'
        self.stop.set()
        self.thread.join(timeout=1)

    def title(self,news_id,title):
        with self.lock:
            if news_id in self.rows:self.rows[news_id]['title']=str(title)[:160]

    def _transitions(self):
        return {'contract':'news_transitions_v1','last_sequence':self.sequence,
                'first_sequence':self.transitions[0]['sequence'] if self.transitions else None,
                'events':deepcopy(self.transitions),'issues':deepcopy(list(self.issues.values())),
                'scope':'observed_batch_only_not_complete_history'}

    def transition(self,news_id,kind,*,stage,work_key,attempt_id,scope,**fields):
        if kind not in {'attempt_started','retry','fallback','hold','resolved'} or scope not in {'branch','article','batch'}:
            raise ValueError('invalid_transition')
        if not all(isinstance(v,str) and v for v in (stage,work_key,attempt_id)):
            raise ValueError('transition_identity_required')
        # No error text, input materials, credentials or arbitrary metadata in this stream.
        allowed=('activity_id','previous_attempt_id','next_attempt_id','from_provider','to_provider','reason_code')
        safe={k:v[:200] for k,v in fields.items() if k in allowed and isinstance(v,str)}
        key=json.dumps([news_id,stage,work_key,scope],ensure_ascii=False)
        with self.lock:
            issue=self.issues.get(key)
            if kind=='resolved' and (not issue or issue['attempt_id']!=attempt_id):
                return
            if kind=='hold' and issue and issue['attempt_id']==attempt_id and issue['state']=='held':
                return
            if kind=='attempt_started' and issue and issue['attempt_id']!=attempt_id:
                kind='resume'
                safe['previous_attempt_id']=issue['attempt_id']
            self.sequence+=1
            event=dict(event_id=uuid4().hex,sequence=self.sequence,at=time.time(),news_id=news_id,
                       stage=stage,work_key=work_key,attempt_id=attempt_id,scope=scope,kind=kind,**safe)
            if issue:
                event['issue_id']=issue['issue_id']
            if kind=='hold':
                if not issue and len(self.issues)>=ISSUE_LIMIT:
                    self.health['dropped_updates']+=1
                    return
                event['issue_id']=event['event_id']
                self.issues[key]=dict(key=key,issue_id=event['issue_id'],news_id=news_id,stage=stage,
                    work_key=work_key,scope=scope,attempt_id=attempt_id,state='held',reason_code=safe.get('reason_code'))
            elif kind=='resume':
                issue.update(state='recovering',attempt_id=attempt_id)
            elif kind=='resolved':
                del self.issues[key]
            elif kind=='retry' and issue:
                issue['attempt_id']=safe.get('next_attempt_id',attempt_id)
            self.transitions.append(event)
            if len(self.transitions)>TRANSITION_LIMIT:
                self.transitions.pop(0)
                self.health['transition_events_evicted']=self.health.get('transition_events_evicted',0)+1

    def register_resource(self,pool_id, *, stage=None, **metadata):
        # Only whitelisted, non-secret metadata from execution owners may be persisted.
        allowed=('kind','provider','role','capacity','accounts','max_pending_per_article','configured_enabled')
        item={key:deepcopy(metadata[key]) for key in allowed if key in metadata}
        if 'accounts' in item:
            item['accounts']=[{k:a[k] for k in ('account_alias','capacity','requests_per_second','tokens_per_second','requests_per_minute') if k in a}
                              for a in item['accounts']]
        item.update(capacity_status='known' if item.get('capacity') is not None else 'unknown',
                    availability='not_checked',scope='process_instance',registration_status='current_execution')
        with self.lock:
            if pool_id not in self.resources and len(self.resources)>=128:
                self.health['dropped_updates']+=1
                return
            old=self.resources.get(pool_id,{})
            item['stages']=sorted(set(old.get('stages',[]))|({stage} if stage else set()))
            self.resources[pool_id]={**old,**item}

    def register_sources(self,sources):
        with self.lock:
            self.sources=list(dict.fromkeys(sources))

    def activity(self,news_id,key,stage,state,**fields):
        with self.lock:
            if news_id is None:
                if key not in self.batch_activities and len(self.batch_activities)>=128:
                    self.health['dropped_updates']+=1
                    return
                self.batch_activities[key]=activity_record(self.batch_activities.get(key,{}),key,stage,state,fields)
                return
            if news_id not in self.rows:
                if len(self.rows)>=2000:
                    self.health['dropped_updates']+=1
                    return
                self.rows[news_id]={'news_id':news_id,'title':news_id,'state':'queued'}
            row=self.rows[news_id]
            activities=row.setdefault('activities',{})
            if key not in activities and len(activities)>=128:
                finished=next((k for k,v in activities.items() if v['state'] in ('returned','failed','released','succeeded')),None)
                if finished is None:
                    row['observation_limited']=True
                    self.health['dropped_updates']+=1
                    return
                del activities[finished]
            activities[key]=activity_record(activities.get(key,{}),key,stage,state,fields)

    def __call__(self, news_id, state, worker):
        with self.lock:
            if news_id not in self.rows:
                if len(self.rows)>=2000:
                    self.health['dropped_updates']+=1
                    return
                self.rows[news_id]={'news_id':news_id,'title':news_id}
            row=self.rows[news_id]
            if state=='running':
                self.slots.setdefault(worker,len(self.slots)+1)
                row['slot']=self.slots[worker]
            row['state']=state


def publish(path, batch_id, articles, health=None, batch_activities=None, graph=None, transitions=None):
    """Explicit observer boundary. Failure must never affect business work."""
    try:
        if len(articles) > 2000:
            return False
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=.05)) as conn, conn:
            conn.execute('CREATE TABLE IF NOT EXISTS snapshots(batch_id TEXT PRIMARY KEY, updated REAL, payload TEXT)')
            conn.execute('INSERT OR REPLACE INTO snapshots VALUES(?,?,?)',
                         (batch_id, time.time(), json.dumps({'articles':articles,'health':health or {},'batch_activities':batch_activities or {},'topology':graph or topology(),'transitions':transitions}, ensure_ascii=False)))
            conn.execute('DELETE FROM snapshots WHERE batch_id NOT IN (SELECT batch_id FROM snapshots ORDER BY updated DESC LIMIT 8)')
        return True
    except (OSError, sqlite3.Error, TypeError, ValueError):
        return False


def read_snapshot(path, now=None):
    path = Path(path)
    if not path.exists():
        return {'status':'idle','articles':[], 'topology':topology(), 'writes_performed':False}
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=.1)) as conn:
        conn.execute('PRAGMA query_only=ON')
        row = conn.execute('SELECT batch_id,updated,payload FROM snapshots ORDER BY updated DESC LIMIT 1').fetchone()
    if row is None:
        return {'status':'idle','articles':[], 'topology':topology(), 'writes_performed':False}
    payload=json.loads(row[2])
    if not isinstance(payload,dict) or not isinstance(payload.get('articles'),list) or not isinstance(payload.get('batch_activities'),dict) or not isinstance(payload.get('health'),dict):
        raise ValueError('observation_snapshot_schema_invalid')
    articles=payload['articles']
    batch=payload['batch_activities']
    active=any(a['state'] in ('queued','running') for a in articles) or any(a['state']=='running' for a in batch.values())
    stale=active and (time.time() if now is None else now)-row[1]>15
    interrupted=any(a['state']=='interrupted' for a in [*articles,*batch.values()])
    awaiting=any(a['state']=='collected' for a in articles) and not any(a['stage']=='processing_batch' for a in batch.values())
    return dict(status='stale' if stale else 'active' if active else 'interrupted' if interrupted else 'awaiting_processing' if awaiting else 'finished',
                batch_id=row[0],updated_at=row[1],articles=articles,health=payload['health'],batch_activities=batch,
                topology=payload.get('topology',topology()),transitions=payload.get('transitions'),writes_performed=False)


@contextmanager
def observe_batch(path, batch_id, stage):
    """Observe one existing sequential task, retaining only this batch's recorded states."""
    from app.shared.llm.observation import bind, phase
    observer=None
    try:
        observer=ArticleObserver(path,batch_id,[],resume=True)
    except Exception:
        pass
    try:
        with bind(observer,None),phase(stage):
            yield observer
    finally:
        if observer is not None:
            try:
                observer.close()
            except Exception:
                pass
