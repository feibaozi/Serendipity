"""Author batch contracts, bounded current indexes and immutable action facts."""
import json
from typing import Literal
from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError
from .planning import Contract, canonical, seal
from . import specialist_rounds
from .library_qualification import Qualification, TimestampTransform, FieldName
from .catalogue_profile import Symbol, require_date_window

class Source(Contract):
    candidate_id: str = Field(pattern=r'^library_[a-f0-9]{64}$')
    symbol_field: FieldName
    date_field: FieldName
    fields: list[FieldName] = Field(min_length=1,max_length=16)
    timestamp_transform: TimestampTransform | None = None

class Window(Contract):
    start: str
    end: str
    @model_validator(mode='after')
    def bounded(self):
        require_date_window(self.start,self.end)
        return self

class Part(Window):
    label: str = Field(min_length=1,max_length=80,pattern=r'^[\w .-]+$')
    symbols: list[Symbol] = Field(min_length=1,max_length=64)

class Generation(Contract):
    kind: Literal['distinct_objects_in_window']
    start: str
    end: str
    group_size: int = Field(ge=1,le=64)
    order: Literal['binary_ascending']
    windows: list[Window] = Field(min_length=1,max_length=256)
    @model_validator(mode='after')
    def bounded(self):
        require_date_window(self.start,self.end)
        if len({(x.start,x.end) for x in self.windows})!=len(self.windows):
            raise ValueError('duplicate generation windows')
        return self

class Adoption(Contract):
    min_rows: int = Field(ge=1)
    max_duplicate_keys: int = Field(ge=0)
    max_nulls: dict[FieldName,int]
    reason: str = Field(min_length=1,max_length=600)

class Batch(Contract):
    op: Literal['library_batch']
    source: Source
    parts: list[Part] | None = Field(default=None,min_length=1,max_length=256)
    generation: Generation | None = None
    adoption: Adoption
    on_empty: Literal['skip','pause','stop']
    on_partial: Literal['skip','pause','stop']
    on_condition: Literal['skip','pause','stop']
    on_error: Literal['continue','pause','stop']
    @model_validator(mode='after')
    def validate_parts(self):
        from .team_alignment import IntentOpinion
        IntentOpinion.intent_value(self.adoption.reason)
        if (self.parts is None)==(self.generation is None):raise ValueError('choose parts or generation')
        if set(self.adoption.max_nulls)!=set(self.source.fields) or any(v<0 for v in self.adoption.max_nulls.values()):
            raise PydanticCustomError('batch_null_limits', 'library batch requires null limits for each selected field')
        from .library_qualification import NORMALIZED_DATE_FIELD
        if (len(set(self.source.fields))!=len(self.source.fields) or self.source.symbol_field==self.source.date_field
                or NORMALIZED_DATE_FIELD in [self.source.symbol_field,self.source.date_field,*self.source.fields]):
            raise ValueError('distinct source fields and explicit keys required')
        seen=set()
        for part in self.parts or ():
            key=part_identity(self.qualification(part))
            if key in seen:raise ValueError('library batch has duplicate normalized parts')
            seen.add(key)
        return self
    def qualification(self,part):
        return Qualification.model_validate(dict(op='library_qualify',**self.source.model_dump(mode='json'),
            **part.model_dump(exclude={'label'}))).model_dump(mode='json')

class Reuse(Contract):
    batch_ref: str = Field(pattern=r'^tool:[a-f0-9]{64}$')
    ordinal: int = Field(ge=0)
    target_ordinal: int = Field(ge=0)

class Control(Contract):
    op: Literal['library_batch_control']
    batch_ref: str = Field(pattern=r'^tool:[a-f0-9]{64}$')
    action: Literal['pause','cancel','resume','replace']
    reason: str = Field(min_length=1,max_length=600)
    retry_parts: list[int] = Field(default_factory=list,max_length=256)
    replacement: Batch | None = None
    reuse_parts: list[Reuse] = Field(default_factory=list,max_length=256)
    @model_validator(mode='after')
    def business(self):
        from .team_alignment import IntentOpinion
        IntentOpinion.intent_value(self.reason)
        if (self.action=='replace')!=(self.replacement is not None):raise ValueError('replacement required only for replace')
        if self.action!='replace' and self.reuse_parts:raise ValueError('reuse requires replacement')
        if self.action!='resume' and self.retry_parts:raise ValueError('retry requires resume')
        if any(x<0 for x in self.retry_parts) or len(set(self.retry_parts))!=len(self.retry_parts):raise ValueError('invalid retry parts')
        return self

STAGES=('qualification','register','inspect','adopt')
NAMES=dict(zip(STAGES,('qualified','registered','inspected','adopted')))
class RepairRequired(ValueError):code='repair_required'

def initialize(db):
    specialist_rounds.initialize(db)
    db.execute('CREATE TABLE IF NOT EXISTS library_batches(batch_id TEXT PRIMARY KEY, review_version TEXT NOT NULL, task_id TEXT NOT NULL, document TEXT NOT NULL, binding TEXT NOT NULL)')
    db.execute('CREATE INDEX IF NOT EXISTS library_batch_task ON library_batches(review_version,task_id)')
    db.execute("CREATE INDEX IF NOT EXISTS library_batch_plan_task ON specialist_rounds(json_extract(body,'$.event.current.context.scope.review_version'),json_extract(body,'$.event.current.context.action.task_id')) WHERE seq=1 AND json_extract(body,'$.decision.subject[0]')='library_batch'")
    db.execute('CREATE TABLE IF NOT EXISTS library_batch_parts(batch_id TEXT NOT NULL, ordinal INTEGER NOT NULL, state TEXT NOT NULL, document TEXT NOT NULL, binding TEXT NOT NULL, PRIMARY KEY(batch_id,ordinal))')
    db.execute('CREATE INDEX IF NOT EXISTS library_batch_ready ON library_batch_parts(batch_id,state,ordinal)')
    db.execute("CREATE INDEX IF NOT EXISTS library_batch_issues ON library_batch_parts(batch_id,CASE WHEN state IN ('paused','stopped','blocked') THEN 0 WHEN state='skipped' THEN 1 ELSE 2 END,ordinal)")
    db.execute("CREATE INDEX IF NOT EXISTS library_batch_pending ON library_batch_parts(batch_id,ordinal) WHERE json_extract(document,'$.pending') IS NOT NULL")
    db.execute("CREATE INDEX IF NOT EXISTS library_batch_part_heads ON specialist_rounds(subject,json_extract(body,'$.event.current.ordinal'),seq) WHERE json_extract(body,'$.event.current.ordinal') IS NOT NULL")
    db.execute("CREATE INDEX IF NOT EXISTS library_batch_action_results ON specialist_rounds(json_extract(body,'$.event.action_id')) WHERE json_extract(body,'$.event.op')='stage_result'")
    db.execute('CREATE TABLE IF NOT EXISTS library_batch_publications(result_hash TEXT PRIMARY KEY, batch_id TEXT NOT NULL, document TEXT NOT NULL, binding TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS library_batch_status(batch_id TEXT PRIMARY KEY,document TEXT NOT NULL,binding TEXT NOT NULL)')
    db.execute("CREATE INDEX IF NOT EXISTS library_batch_status_heads ON specialist_rounds(subject,seq) WHERE json_extract(body,'$.event.op')='batch_status'")
    db.execute('CREATE TABLE IF NOT EXISTS library_batch_handles(handle_id TEXT PRIMARY KEY, batch_id TEXT NOT NULL, result TEXT)')

def _append(db,batch_id,event):
    subject=['library_batch',batch_id]
    tail=db.execute('SELECT seq,binding FROM specialist_rounds WHERE subject=? ORDER BY seq DESC LIMIT 1',(seal(subject),)).fetchone()
    body=dict(parent=tail[1] if tail else None,decision=dict(subject=subject),event=event);binding=seal(body)
    db.execute('INSERT INTO specialist_rounds VALUES(?,?,?,?)',(seal(subject),tail[0]+1 if tail else 1,binding,canonical(body)))
    return binding

def _checked(db,document,binding):
    row=db.execute('SELECT body FROM specialist_rounds WHERE binding=?',(binding,)).fetchone()
    if row is None or seal(json.loads(row[0]))!=binding or json.loads(row[0])['event'].get('current')!=json.loads(document):
        raise RepairRequired('library batch current index requires explicit reconciliation')
    return json.loads(document)

def plan(db,batch_id):
    row=db.execute('SELECT document,binding FROM library_batches WHERE batch_id=?',(batch_id,)).fetchone()
    if row is None:raise RepairRequired('library batch current index missing; explicit reconciliation required')
    p=_checked(db,*row)
    latest=db.execute("SELECT binding FROM specialist_rounds WHERE subject=? AND json_extract(body,'$.event.current.batch_id')=? ORDER BY seq DESC LIMIT 1",(seal(['library_batch',batch_id]),batch_id)).fetchone()
    if latest is None or latest[0]!=row[1]:raise RepairRequired('library batch stale plan index requires explicit reconciliation')
    return p

def _status(db,batch_id):
    row=db.execute('SELECT document,binding FROM library_batch_status WHERE batch_id=?',(batch_id,)).fetchone()
    if row is None:raise RepairRequired('library batch status index missing')
    value=_checked(db,*row)
    latest=db.execute("SELECT binding FROM specialist_rounds WHERE subject=? AND json_extract(body,'$.event.op')='batch_status' ORDER BY seq DESC LIMIT 1",(seal(['library_batch',batch_id]),)).fetchone()
    if latest is None or latest[0]!=row[1]:raise RepairRequired('library batch stale status index')
    return value

def _save_status(db,batch_id,status):
    status['revision']+=1
    binding=_append(db,batch_id,dict(op='batch_status',current=status))
    db.execute('INSERT OR REPLACE INTO library_batch_status VALUES(?,?,?)',(batch_id,canonical(status),binding))

def _save_plan(db,p,event):
    binding=_append(db,p['batch_id'],dict(event,current=p))
    db.execute('INSERT OR REPLACE INTO library_batches VALUES(?,?,?,?,?)',(p['batch_id'],p['context']['scope']['review_version'],p['context']['action']['task_id'],canonical(p),binding))
    _save_status(db,p['batch_id'],_status(db,p['batch_id']))

def part(db,batch_id,ordinal):
    row=db.execute('SELECT state,document,binding FROM library_batch_parts WHERE batch_id=? AND ordinal=?',(batch_id,ordinal)).fetchone()
    if row is None:raise RepairRequired('library batch part index requires explicit reconciliation')
    value=_checked(db,row[1],row[2])
    latest=db.execute("SELECT binding FROM specialist_rounds WHERE subject=? AND json_extract(body,'$.event.current.ordinal')=? ORDER BY seq DESC LIMIT 1",(seal(['library_batch',batch_id]),ordinal)).fetchone()
    if latest is None or latest[0]!=row[2] or row[0]!=value['state'] or value['ordinal']!=ordinal:
        raise RepairRequired('library batch current part index requires explicit reconciliation')
    return value

def parts(db,batch_id):
    p=plan(db,batch_id)
    rows=db.execute('SELECT ordinal FROM library_batch_parts WHERE batch_id=? ORDER BY ordinal',(batch_id,))
    result=[part(db,batch_id,row[0]) for row in rows]
    if len(result)!=p['part_count']:raise RepairRequired('library batch part index requires explicit reconciliation')
    return result

def _save_part(db,batch_id,value,event):
    old=db.execute('SELECT document,binding FROM library_batch_parts WHERE batch_id=? AND ordinal=?',(batch_id,value['ordinal'])).fetchone()
    status=_status(db,batch_id)
    if old:
        previous=_checked(db,*old)
        status['states'][previous['state']]-=1
        status['pending_count']-=int(previous['pending'] is not None)
        for stage in previous['successful_stages']:status['counts'][NAMES[stage]]-=1
    else:status['part_count']+=1
    status['states'][value['state']]=status['states'].get(value['state'],0)+1
    status['pending_count']+=int(value['pending'] is not None)
    for stage in value['successful_stages']:status['counts'][NAMES[stage]]+=1
    binding=_append(db,batch_id,dict(event,current=value))
    db.execute('INSERT OR REPLACE INTO library_batch_parts VALUES(?,?,?,?,?)',(batch_id,value['ordinal'],value['state'],canonical(value),binding))
    _save_status(db,batch_id,status)
    return binding

def new_part(db,p,spec,*,origin=None):
    ordinal=p['part_count'];intent=Batch.model_validate(p['spec']).qualification(Part.model_validate(spec))
    _save_part(db,p['batch_id'],dict(ordinal=ordinal,state='ready',intent=intent,identity=part_identity(intent),
        successful_stages={},pending=None,failure=None,issue=None,attempt_count=0,reused=False,matching_rows=None,origin=origin),dict(op='part_planned'))
    p['part_count']+=1

def part_identity(intent):
    return seal(dict(intent,symbols=sorted(set(intent['symbols']))))

def start(db,*,context,parent_request_binding,spec: Batch,source_identity):
    spec=spec.model_dump(mode='json');batch_id=parent_request_binding;initialize(db)
    row=db.execute('SELECT 1 FROM library_batches WHERE batch_id=?',(batch_id,)).fetchone()
    if row:
        p=plan(db,batch_id)
        if any(p[k]!=v for k,v in dict(context=context,spec=spec,source_identity=source_identity).items()):raise ValueError('library batch original request changed')
        return batch_id
    if db.execute('SELECT 1 FROM specialist_rounds WHERE subject=? LIMIT 1',(seal(['library_batch',batch_id]),)).fetchone():
        raise RepairRequired('library batch current index missing; explicit reconciliation required')
    p=dict(batch_id=batch_id,context=context,spec=spec,source_identity=source_identity,
        version=seal(dict(spec=spec,source_identity=source_identity,context=context)),control='active',part_count=0,generation=None)
    # The immutable first plan must remain seq=1 for the task index.
    initial=dict(revision=0,counts=dict.fromkeys(NAMES.values(),0),states={},pending_count=0,part_count=0)
    binding=_append(db,batch_id,dict(op='plan',current=p))
    db.execute('INSERT INTO library_batches VALUES(?,?,?,?,?)',(batch_id,context['scope']['review_version'],context['action']['task_id'],canonical(p),binding))
    _save_status(db,batch_id,initial)
    _save_plan(db,p,dict(op='plan'))
    if spec['parts']:
        for item in spec['parts']:new_part(db,p,item)
    else:
        p['generation']=dict(phase='scan',file=0,row_group=0,cursor=None,window=0,complete=False,
            rows_decoded=0,decode_bytes=0,verification_bytes=0,verification_count=0,invalid_keys=0,elapsed_seconds=0.)
    _save_plan(db,p,dict(op='plan_ready'))
    db.execute('INSERT INTO library_batch_handles VALUES(?,?,NULL)',(batch_id,batch_id))
    return batch_id

def receipt(db,binding):
    row=db.execute('SELECT body FROM specialist_rounds WHERE binding=?',(binding,)).fetchone()
    if row is None or seal(json.loads(row[0]))!=binding:raise RepairRequired('library batch action result requires reconciliation')
    event=json.loads(row[0])['event']
    if event.get('op')!='stage_result':raise RepairRequired('library batch invalid result pointer')
    return dict(action_id=event['action_id'],binding=binding,stage=event['stage'],result=event['result'])

def successful_receipts(db,value):
    return [receipt(db,value['successful_stages'][s]) for s in STAGES if s in value['successful_stages']]

def next_action(db,batch_id):
    p=plan(db,batch_id)
    if db.execute('SELECT count(*) FROM library_batch_parts WHERE batch_id=?',(batch_id,)).fetchone()[0]!=p['part_count']:
        raise RepairRequired('library batch part index requires explicit reconciliation')
    # A claimed action is reconciled before a stop becomes terminal.
    row=db.execute("SELECT ordinal FROM library_batch_parts WHERE batch_id=? AND json_extract(document,'$.pending') IS NOT NULL ORDER BY ordinal LIMIT 1",(batch_id,)).fetchone()
    if row:
        value=part(db,batch_id,row[0]);return dict(plan=p,part=value,**value['pending'])
    if p['control']!='active':return None
    if db.execute("SELECT 1 FROM library_batch_parts WHERE batch_id=? AND state IN ('paused','stopped') LIMIT 1",(batch_id,)).fetchone():return None
    row=db.execute("SELECT ordinal FROM library_batch_parts WHERE batch_id=? AND state='ready' ORDER BY ordinal LIMIT 1",(batch_id,)).fetchone()
    if row is None:return None
    value=part(db,batch_id,row[0]);stage=next(s for s in STAGES if s not in value['successful_stages'])
    prior={r['stage']:r for r in successful_receipts(db,value)};spec=p['spec']
    if stage=='qualification':intent=value['intent']
    elif stage=='register':intent=dict(op='library_register',qualification_ref='tool:'+prior['qualification']['binding'],reason=spec['adoption']['reason'])
    elif stage=='inspect':intent=dict(op='catalogue_inspect',dataset_id=prior['register']['result']['dataset_id'])
    else:intent=dict(op='catalogue_adopt',inspect_refs=['tool:'+prior['inspect']['binding']],reason=spec['adoption']['reason'])
    binding=_append(db,batch_id,dict(op='stage_request',ordinal=value['ordinal'],stage=stage,intent=intent))
    value['pending']=dict(stage=stage,intent=intent,action_id=binding)
    _save_part(db,batch_id,value,dict(op='stage_claim',action_id=binding))
    return dict(plan=p,part=value,**value['pending'])

def condition_issue(result,adoption):
    return (result['matching_rows']<adoption['min_rows'] or result['duplicate_key_rows']>adoption['max_duplicate_keys']
        or any(result['null_counts'][f]>n for f,n in adoption['max_nulls'].items()))

def record_result(db,batch_id,action,result):
    p=plan(db,batch_id);value=part(db,batch_id,action['part']['ordinal'])
    existing=db.execute("SELECT binding FROM specialist_rounds WHERE json_extract(body,'$.event.op')='stage_result' AND json_extract(body,'$.event.action_id')=?",(action['action_id'],)).fetchone()
    if existing:
        if receipt(db,existing[0])['result']!=result:raise ValueError('library batch conflicting original action result')
        return
    if value['pending']!=dict(stage=action['stage'],intent=action['intent'],action_id=action['action_id']):raise ValueError('library batch stage claim changed')
    binding=_append(db,batch_id,dict(op='stage_result',ordinal=value['ordinal'],stage=action['stage'],action_id=action['action_id'],result=result))
    value['attempt_count']+=1;value['pending']=None
    spec=p['spec'];policy=None;issue=None;success=result.get('status')=='available'
    if result.get('status') not in ('available','partial'):policy=spec['on_error'];issue=result.get('code','stage_unavailable')
    elif action['stage']=='qualification':
        success=success and result['scan_complete']
        if not result['scan_complete']:policy=spec['on_partial'];issue='partial_scan'
        elif not result['matching_rows']:policy=spec['on_empty'];issue='empty_part'
        elif condition_issue(result,spec['adoption']):policy=spec['on_condition'];issue='adoption_condition_unmet'
    if success:value['successful_stages'][action['stage']]=binding
    if action['stage']=='qualification':value['matching_rows']=result.get('matching_rows')
    value['failure']=binding if policy else None;value['issue']=issue
    value['state']=({'continue':'blocked','skip':'skipped','pause':'paused','stop':'stopped'}[policy] if policy else ('completed' if len(value['successful_stages'])==4 else 'ready'))
    _save_part(db,batch_id,value,dict(op='stage_applied',action_id=action['action_id']))

def state_hash(db,batch_id):
    p=plan(db,batch_id);status=_status(db,batch_id)
    return seal(dict(version=p['version'],revision=status['revision']))

def control(db,batch_id,*,expected_state,action,reason,request_id,retry_parts=()):
    p=plan(db,batch_id)
    if state_hash(db,batch_id)!=expected_state:raise ValueError('library batch control state changed; review current differences')
    if p['control'] in ('cancelled','replaced'):raise ValueError('library batch is terminal')
    if action=='resume':
        if p['generation'] and p['generation'].get('issue'):raise ValueError('library batch generation requires replacement design')
        failures=[row[0] for row in db.execute("SELECT ordinal FROM library_batch_parts WHERE batch_id=? AND state IN ('paused','stopped','blocked','skipped')",(batch_id,))]
        if set(retry_parts)-set(failures):raise ValueError('retry part is not a current failed part')
        if any(part(db,batch_id,i)['state'] in ('paused','stopped') for i in failures if i not in retry_parts):
            raise ValueError('author must explicitly decide failed parts')
        for i in retry_parts:
            value=part(db,batch_id,i)
            if value['failure'] is None:raise ValueError('retry has no original failure')
            failed=receipt(db,value['failure'])
            if failed['stage'] in value['successful_stages']:raise ValueError('successful conditions require replacement design')
            value['state']='ready';value['issue']=None;value['failure']=None
            _save_part(db,batch_id,value,dict(op='author_retry',failed_action_id=failed['action_id'],request_id=request_id))
        p['control']='active'
    else:p['control']={'pause':'paused','cancel':'cancelled','replace':'replaced'}[action]
    _save_plan(db,p,dict(op='control',action=action,reason=reason,request_id=request_id))

def part_page(db,batch_id,*,after=-1,limit=32,issues_first=False):
    if type(limit) is not int or not 1<=limit<=32:raise ValueError('invalid batch page limit')
    order="CASE WHEN state IN ('paused','stopped','blocked') THEN 0 WHEN state='skipped' THEN 1 ELSE 2 END,ordinal" if issues_first else 'ordinal'
    rows=db.execute('SELECT ordinal FROM library_batch_parts WHERE batch_id=? AND ordinal>? ORDER BY '+order+' LIMIT ?',
        (batch_id,after,limit+1)).fetchall()
    items=[]
    for row in rows[:limit]:
        value=part(db,batch_id,row[0])
        items.append(dict(ordinal=value['ordinal'],status=value['state'],issue=value['issue'],
            completed_stages=[s for s in STAGES if s in value['successful_stages']],matching_rows=value['matching_rows'],reused=value['reused']))
    return items,len(rows)>limit

def summary(db,batch_id):
    p=plan(db,batch_id);stats=_status(db,batch_id);states=stats['states']
    if db.execute('SELECT count(*) FROM library_batch_parts WHERE batch_id=?',(batch_id,)).fetchone()[0]!=p['part_count']:
        raise RepairRequired('library batch part index requires explicit reconciliation')
    pending=stats['pending_count']>0 or bool(p['generation'] and p['generation'].get('reading_group') is not None)
    state='pending' if pending or states.get('ready',0) or (p['generation'] and not p['generation']['complete']) else 'completed'
    if not pending:
        if p['control'] in ('cancelled','replaced'):state=p['control']
        elif p['control']=='paused' or states.get('paused',0) or states.get('stopped',0):state='needs_author'
        elif state=='completed' and (states.get('completed',0)!=stats['part_count'] or (p['generation'] and p['generation'].get('issue'))):state='partial'
    items,more=part_page(db,batch_id,issues_first=True)
    result=dict(operation='library_batch',batch_id=batch_id,version=p['version'],state_hash=state_hash(db,batch_id),status=state,
        counts=stats['counts'],parts=items,part_count=stats['part_count'],parts_has_more=more,parts_order='issues_first_then_ordinal',
        qualification_count_basis='complete_qualification_actions_including_empty',project_id=p['context']['scope']['project'],task_id=p['context']['action']['task_id'],
        row_count_basis='per_part_raw_matching_rows_not_deduplicated',formal_execution_authorized=False)
    if p['generation']:result['generation']={k:v for k,v in p['generation'].items() if k not in ('cursor','file','row_group','window','reading_group')}
    return result

def publish(db,batch_id,handle_id,*,operation='library_batch'):
    row=db.execute('SELECT result FROM library_batch_handles WHERE handle_id=?',(handle_id,)).fetchone()
    if row is None:raise RepairRequired('library batch result handle missing')
    if row[0] is not None:return json.loads(row[0])
    result=dict(summary(db,batch_id),operation=operation)
    if result['status']=='pending':return result
    return publish_snapshot(db,batch_id,handle_id,result)

def publish_snapshot(db,batch_id,handle_id,result):
    binding=_append(db,batch_id,dict(op='published',result=result))
    db.execute('INSERT OR IGNORE INTO library_batch_publications VALUES(?,?,?,?)',(seal(result),batch_id,canonical(result),binding))
    db.execute('UPDATE library_batch_handles SET result=? WHERE handle_id=?',(canonical(result),handle_id))
    return result

def verify_publication(db,result):
    row=db.execute('SELECT document,binding FROM library_batch_publications WHERE result_hash=?',(seal(result),)).fetchone()
    if row is None or json.loads(row[0])!=result:raise ValueError('library batch result differs from original facts')
    event=db.execute('SELECT body FROM specialist_rounds WHERE binding=?',(row[1],)).fetchone()
    if event is None or seal(json.loads(event[0]))!=row[1] or json.loads(event[0])['event'].get('result')!=result:
        raise RepairRequired('library batch published result requires reconciliation')

def wake_token(db,batch_id):return state_hash(db,batch_id)

def index_available(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='library_batches'").fetchone():return True
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='specialist_rounds'").fetchone() and db.execute("SELECT 1 FROM specialist_rounds WHERE seq=1 AND json_extract(body,'$.decision.subject[0]')='library_batch' LIMIT 1").fetchone():raise RepairRequired('library batch current index requires explicit reconciliation')
    return False

def plan_ids(db,version,*,task_id=None,job=None):
    query="SELECT json_extract(body,'$.event.current.batch_id') FROM specialist_rounds WHERE seq=1 AND json_extract(body,'$.decision.subject[0]')='library_batch' AND json_extract(body,'$.event.current.context.scope.review_version')=?"
    params=[version]
    if task_id is not None:query+=" AND json_extract(body,'$.event.current.context.action.task_id')=?";params.append(task_id)
    if job is not None:
        for field,key in (('project','project_id'),('chain','chain_id'),('round_number','round_number')):
            query+=" AND json_extract(body,'$.event.current.context.scope."+field+"')=?";params.append(job[key])
    return [row[0] for row in db.execute(query+' ORDER BY rowid',params)]

def task_summaries(db,version,task_id):
    if not index_available(db):return []
    return [summary(db,batch_id) for batch_id in plan_ids(db,version,task_id=task_id)]
