"""Incremental team notebook in the existing append-only round journal.

Internal trusted coordinator API, not a user/MCP write interface. Caller owns
the SQLite transaction; uniqueness of (subject, seq) is the final CAS.
"""
from copy import deepcopy
import json
import sqlite3

from .planning import canonical, seal
from .specialist_rounds import history, initialize
from .specialist_skills import ALLOWED

DYNAMIC_SOURCE_PREFIXES = ('peer:', 'tool:', 'prototype:', 'submission:')


def _subject(project):
    if not isinstance(project,str) or not project.strip():
        raise ValueError('missing project')
    return ['team-workspace', project]


def view(db, project):
    subject = seal(_subject(project))
    head = db.execute('SELECT binding FROM specialist_rounds WHERE subject=? ORDER BY seq DESC LIMIT 1',
                      (subject,)).fetchone()
    if head is None:
        return _view_rows([], project)
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='workspace_current_state'").fetchone():
        raise TaskNoteRepairRequired('workspace current state unavailable; explicit initialization required')
    row = db.execute('SELECT binding,document FROM workspace_current_state WHERE subject=?',
                     (subject,)).fetchone()
    if row is None or row[0] != head[0]:
        raise TaskNoteRepairRequired('workspace current state differs from latest applied event')
    return json.loads(row[1])


def initialize_current_state(db, project):
    """Explicit engineering initialization for a journal created before current views."""
    if not db.in_transaction:
        raise ValueError('current state initialization requires a write transaction')
    _initialize_submission_indexes(db)
    state = _view_rows(history(db, _subject(project)), project)
    if state['head'] is not None:
        _store_current_state(db, state)
    return state


def _initialize_submission_indexes(db):
    db.execute("CREATE INDEX IF NOT EXISTS workspace_submission_work ON specialist_rounds("
               "subject,json_extract(body,'$.event.id')) WHERE json_extract(body,'$.event.op')='work'")
    db.execute("CREATE INDEX IF NOT EXISTS workspace_submission_completion ON specialist_rounds("
               "subject,json_extract(body,'$.event.work_id')) "
               "WHERE json_extract(body,'$.event.op') IN ('collect','repair_success')")


def _store_current_state(db, state):
    db.execute('CREATE TABLE IF NOT EXISTS workspace_current_state ('
               'subject TEXT PRIMARY KEY,binding TEXT NOT NULL,document TEXT NOT NULL) WITHOUT ROWID')
    db.execute('INSERT INTO workspace_current_state(subject,binding,document) VALUES (?,?,?) '
               'ON CONFLICT(subject) DO UPDATE SET binding=excluded.binding,document=excluded.document',
               (seal(_subject(state['project'])),state['head'],
                json.dumps(state,ensure_ascii=False,separators=(',',':'))))


def view_at(db, project, binding):
    rows = history(db, _subject(project))
    matches = [index for index, row in enumerate(rows) if row['binding'] == binding]
    if len(matches) != 1:
        raise ValueError('workspace has no exact historical head')
    return _view_rows(rows[:matches[0]+1], project)


def _view_rows(rows, project):
    s = dict(project=project, head=None, seq=0, items={}, sources={}, work={}, decisions={},
             source_versions={}, decision_receipts={}, user_refs={}, progress={}, peer_revisions={},primary_publication=None,
             owner_successor_items={})
    dependencies={}
    item_additions={}
    for row in rows:
        e = row['event']
        op = e['op']
        if op=='seed':
            s.update(version=e['version'],question=e['question'],sources=e['sources'],items=e['items'])
            s['source_versions'].update(dict.fromkeys(e['sources'],row['binding']))
            for item in e['items'].values():
                if item['kind']=='confirmed': s['user_refs'].update(dict.fromkeys(item['refs'],row['binding']))
        elif op=='work':
            s['work'][e['id']]=e
        elif op=='progress':
            s['progress'][e['target']]=dict(e,binding=row['binding'])
        elif op=='add_item':
            s['items'][e['target']] = e['item']
            item_additions[e['target']]=row
        elif op=='owner_successor_item_completed':
            target=e['target'];original=item_additions.get(target)
            expected={'op','target','task_id','replacement_binding','original_item_binding','previous_item_hash','item'}
            from .team_work_assignment import TASK_MATERIAL_PROTOCOL
            item=e['item']
            if (set(e)!=expected or target!='task/'+e['task_id'] or original is None
                    or original['binding']!=e['original_item_binding']
                    or target in s['owner_successor_items']
                    or s['items'][target]!=original['event']['item']
                    or seal(s['items'][target])!=e['previous_item_hash']
                    or any(work['target']==target for work in s['work'].values())
                    or not isinstance(e['replacement_binding'],str) or len(e['replacement_binding'])!=64
                    or item!=owner_successor_item(original['event']['item']['text'],original['event']['item']['refs'],
                        original['event']['input_scope'],task_material_protocol=TASK_MATERIAL_PROTOCOL)):
                raise ValueError('owner successor item completion changed its exact original assignment')
            s['items'][target]=deepcopy(item)
            s['owner_successor_items'][target]=dict(binding=row['binding'],event=deepcopy(e))
        elif op=='publish_primary':
            if (s['primary_publication'] is not None or 'delivery' in s['items']
                    or e['items']!=_primary_items(e['first_reply'],e['source_scope'],task_material_protocol=e.get('task_material_protocol'))
                    or set(e['items']) & set(s['items'])
                    or any(s['sources'].get(ref)!=value or s['source_versions'].get(ref)!=e['source_scope']['source_versions'][ref]
                           for ref,value in e['source_scope']['materials'].items())):
                raise ValueError('workspace publication differs from its real first items or source scope')
            s['items'].update(e['items'])
            s['primary_publication']=dict(binding=row['binding'],event=e)
        elif op=='peer_revision_requested':
            reviewed = e['reviewed_work']['work_id']
            if ((e['revision_binding'] is None and reviewed != e['source']['old_work_id'])
                    or e['source']['task_id'] != e['task_id']
                    or e['target'] != 'task/'+e['task_id'] or e['decision']['action']!='request_revision'
                    or e['source']['old_work_id'] not in s['work'] or reviewed not in s['work']
                    or s['work'][reviewed]['target'] != e['target']):
                raise ValueError('peer revision workspace event has no exact old work')
            s['peer_revisions'][e['target']] = dict(e,binding=row['binding'])
        elif op in ('peer_source', 'tool_source', 'supplement_source', 'contract_source', 'submitted_source'):
            _apply_registered_source(s, e, row['binding'])
        elif op=='decision':
            s['decisions'][e['work_id']]=e
            s['decision_receipts'][e['work_id']]=row['binding']
            if e['outcome']=='adopt':
                w=s['work'][e['work_id']]
                item=s['items'][w['target']]
                refs=e['evidence_refs'] if 'evidence_refs' in e else sorted(set(item['refs'])|set(w['refs']))
                item.update(text=e['text'],refs=refs,
                            kind=e['kind'],revision=row['binding'],needs_review=False)
                if 'scope_refs' in e: item['scope_refs']=e['scope_refs']
                p=w['packet']
                parents=set(p['context'])
                up=p['upstream']
                while up:
                    ancestor=s['work'][up['id']]
                    parents.add(ancestor['target'])
                    parents.update(ancestor['packet']['context'])
                    up=ancestor['packet']['upstream']
                dependencies[w['target']]=(set(p['materials']),parents-{w['target']})
                _invalidate(s,dependencies,{w['target']},row['binding'],keep=w['target'])
        elif op=='source':
            s['sources'][e['ref']]=e['value']
            s['source_versions'][e['ref']]=row['binding']
            if 'affected' in e:
                affected = set(e['affected'])
            else:
                affected={k for k,i in s['items'].items() if e['ref'] in i['refs']}
                affected.update(k for k,(refs,_) in dependencies.items() if e['ref'] in refs)
            _invalidate(s,dependencies,affected,row['binding'])
        elif op=='attach_source':
            s['sources'][e['ref']]=e['value']
            s['source_versions'][e['ref']]=row['binding']
            for key in e['targets']:
                item=s['items'][key]
                item['refs']=sorted(set(item['refs'])|{e['ref']})
            _invalidate(s,dependencies,set(e['targets']),row['binding'])
        elif op=='clarification':
            s['sources'][e['ref']]=e['answer']
            s['user_refs'][e['ref']]=row['binding']
            s['source_versions'][e['ref']]=row['binding']
            s['items'][e['target']].update(text=e['answer'],revision=row['binding'],refs=[e['ref']])
            _invalidate(s,dependencies,{e['target'],*e['affected']},row['binding'],keep=e['target'])
        else:
            raise ValueError('unknown notebook event')
        s.update(seq=s['seq']+1,head=row['binding'])
    return s


def _invalidate(s, dependencies, affected, revision, *, keep=None):
    pending=list(affected)
    while pending:
        parent=pending.pop()
        for key,(_,parents) in dependencies.items():
            if parent in parents and key not in affected:
                affected.add(key)
                pending.append(key)
    for key in affected:
        if key!=keep and s['items'][key]['kind']!='confirmed':
            s['items'][key].update(needs_review=True,revision=revision)


def _append(db, s, e):
    subject=_subject(s['project'])
    if e['op'] == 'submitted_source':
        latest = db.execute('SELECT binding,seq FROM specialist_rounds WHERE subject=? ORDER BY seq DESC LIMIT 1',
                            (seal(subject),)).fetchone()
        if latest != (s['head'], s['seq']):
            raise ValueError('stale workspace source publication')
    body=dict(parent=s['head'],decision=dict(subject=subject),event=e)
    h=seal(body)
    db.execute('INSERT INTO specialist_rounds(subject,seq,binding,body) VALUES (?,?,?,?)',
               (seal(subject),s['seq']+1,h,canonical(body)))
    if e['op'] == 'submitted_source':
        current = deepcopy(s)
        _apply_registered_source(current, e, h)
        current.update(seq=s['seq']+1, head=h)
    else:
        current = _view_rows(history(db, subject), s['project'])
    _store_current_state(db, current)
    return h


def _apply_registered_source(state, event, binding):
    state['sources'][event['ref']] = event['value']
    state['source_versions'][event['ref']] = binding


def _initialize_task_notes(db):
    db.execute("""CREATE TABLE IF NOT EXISTS workspace_note_heads (
                  subject TEXT NOT NULL, task TEXT NOT NULL, role TEXT NOT NULL, binding TEXT NOT NULL,
                  repaired_from_checkpoint TEXT, PRIMARY KEY(subject,task,role)) WITHOUT ROWID""")


class TaskNoteRepairRequired(ValueError):
    """The authorized task cannot currently locate its verified note."""


def current_task_note(db, notebook, *, task_id, role, expected_binding):
    """Ordinary reads never repair the journal or scan all prior notes."""
    subject = _subject(notebook)
    key = (seal(subject), task_id, role)
    try:
        row = db.execute("""SELECT h.binding,r.body FROM workspace_note_heads h
                            LEFT JOIN specialist_rounds r ON r.binding=h.binding AND r.subject=h.subject
                            WHERE h.subject=? AND h.task=? AND h.role=?""",key).fetchone()
    except sqlite3.OperationalError as error:
        if 'no such table: workspace_note_heads' not in str(error):
            raise
        raise TaskNoteRepairRequired('task notes unavailable; targeted repair required') from error
    if row is None and expected_binding is None:
        return None
    if row is None or row[0] != expected_binding or row[1] is None:
        raise TaskNoteRepairRequired('task note differs from accepted checkpoint')
    binding, body = row
    return _verified_note(subject, task_id, role, binding, body)


def _verified_note(subject, task_id, role, binding, body):
    try:
        record = json.loads(body)
    except (ValueError,TypeError) as error:
        raise TaskNoteRepairRequired('invalid task note original') from error
    if seal(record) != binding:
        raise TaskNoteRepairRequired('invalid task note original')
    event = record['event']
    if (record['decision']['subject'] != subject
            or event['op'] != 'progress' or event['task_id'] != task_id or event['role'] != role
            or event['target'] != 'task/' + task_id):
        raise TaskNoteRepairRequired('invalid task note provenance')
    versions = dict(event['source_versions'])
    versions.update({ref: source['version'] for ref, source in event['source_scope'].items()})
    return dict(binding=binding, previous_progress=event['previous_progress'],
                request_binding=event['request_binding'], progress=event['progress'],
                evidence_versions={ref: versions[ref] for ref in event['progress']['evidence_refs']})


def repair_task_note(db, notebook, *, task_id, role, expected_binding):
    """Restore one derived head from its accepted author's lineage, inside the caller's write transaction."""
    if not db.in_transaction:
        raise ValueError('task note repair requires a write transaction')
    subject = _subject(notebook)
    key = (seal(subject), task_id, role)
    # Verify the accepted lineage by exact bindings, including author and evidence.
    # The caller obtained expected_binding from the current dispatch checkpoint.
    binding = expected_binding
    seen = set()
    while binding:
        row = db.execute('SELECT body FROM specialist_rounds WHERE binding=? AND subject=?',
                         (binding,key[0])).fetchone()
        if not row or binding in seen:
            raise TaskNoteRepairRequired('task note original missing or lineage cyclic')
        note = _verified_note(subject, task_id, role, binding, row[0])
        seen.add(binding)
        binding = note['previous_progress']
    if not notebook.startswith('dispatch:'):
        raise TaskNoteRepairRequired('no independent dispatch notebook for repair')
    dispatch_subject = notebook.removeprefix('dispatch:')
    checkpoint = db.execute("""SELECT binding,body FROM specialist_rounds
                               WHERE subject=? AND json_extract(body,'$.event.op')='checkpoint'
                               AND json_extract(body,'$.event.task_id') IS ? ORDER BY seq DESC LIMIT 1""",
                            (dispatch_subject,task_id)).fetchone()
    if checkpoint:
        record = json.loads(checkpoint[1])
        event = record['event']
        if (seal(record) != checkpoint[0] or seal(record['decision']['subject']) != dispatch_subject
                or event['role'] != role or event['progress_binding'] != expected_binding):
            raise TaskNoteRepairRequired('task note differs from accepted checkpoint')
    elif expected_binding is not None:
        raise TaskNoteRepairRequired('task has no accepted checkpoint')
    _initialize_task_notes(db)
    if expected_binding is None:
        db.execute('DELETE FROM workspace_note_heads WHERE subject=? AND task=? AND role=?', key)
    else:
        db.execute("""INSERT INTO workspace_note_heads(subject,task,role,binding,repaired_from_checkpoint)
                      VALUES (?,?,?,?,?) ON CONFLICT(subject,task,role) DO UPDATE SET
                      binding=excluded.binding,repaired_from_checkpoint=excluded.repaired_from_checkpoint
                      WHERE workspace_note_heads.binding != excluded.binding""",
                   (*key, expected_binding, checkpoint[0]))
    return current_task_note(db,notebook,task_id=task_id,role=role,expected_binding=expected_binding)


def seed(db,project,version,question,sources,items):
    s=view(db,project)
    if not version or not question.strip() or not items:
        raise ValueError('incomplete seed')
    for key,item in items.items():
        if (not key or set(item)!={'kind','text','refs'} or item['kind'] not in ('confirmed','finding','open')
                or not item['text'].strip() or not item['refs'] or set(item['refs'])-sources.keys()):
            raise ValueError('invalid initial item')
    _initialize_task_notes(db)
    _initialize_submission_indexes(db)
    event=dict(op='seed',version=version,question=question,sources=sources,items=items)
    if s['head']:
        first=history(db,_subject(project))[0]
        if first['event']==event: return first['binding']
        raise ValueError('cannot reseed project')
    return _append(db,s,event)


def add_assistance_item(db, project, task_id, request_id, text):
    s = view(db, project)
    target = 'task/' + task_id
    event = dict(op='add_item', target=target, task_id=task_id, request_id=request_id,
                 item=dict(kind='open', text=text, refs=['_question']))
    if target in s['items']:
        raise ValueError('assistance task target already exists')
    return _append(db, s, event)


def _primary_items(first_reply,source_scope,*,task_material_protocol=None):
    if task_material_protocol is not None:
        from .team_work_assignment import TASK_MATERIAL_PROTOCOL
        if task_material_protocol != TASK_MATERIAL_PROTOCOL:
            raise ValueError('invalid primary task material protocol')
    items=dict(delivery=dict(kind='open',text=first_reply['minimum_delivery'],refs=sorted(source_scope['materials'])))
    for assignment in first_reply['assignments']:
        target='task/'+assignment['task_id']
        if target in items:
            raise ValueError('duplicate primary workspace target')
        items[target]=dict(kind='open',text=assignment['assignment'],refs=list(assignment['refs']),
            **(dict(task_material_protocol=task_material_protocol,scope_refs=sorted(set(assignment['refs'])|{'_question'})) if task_material_protocol else {}))
    return items


def publish_primary(db,notebook,*,owner_origin,first_reply,source_scope,task_material_protocol=None):
    """Publish the actual lead delivery and primary items without reseeding."""
    if (set(owner_origin)!={'owner_work_id','owner_step_binding','owner_result_binding','producer','input_scope_fingerprint'}
            or set(source_scope)!={'materials','source_versions','input_origins'}
            or owner_origin['input_scope_fingerprint']!=seal(source_scope)):
        raise ValueError('workspace publication lacks its exact owner origin and complete scope')
    s=view(db,notebook)
    event=dict(op='publish_primary',owner_origin=deepcopy(owner_origin),first_reply=deepcopy(first_reply),
               source_scope=deepcopy(source_scope),items=_primary_items(first_reply,source_scope,task_material_protocol=task_material_protocol),
               **(dict(task_material_protocol=task_material_protocol) if task_material_protocol else {}))
    existing=s['primary_publication']
    if existing is not None:
        if existing['event']!=event:
            raise ValueError('conflicting workspace primary publication')
        return existing['binding']
    if ('delivery' in s['items'] or set(event['items']) & s['items'].keys()
            or any(s['sources'].get(ref)!=value or s['source_versions'].get(ref)!=source_scope['source_versions'][ref]
                   for ref,value in source_scope['materials'].items())):
        raise ValueError('workspace publication has conflicting items or changed sources')
    return _append(db,s,event)


def add_successor_item(db, project, task_id, predecessor_task_id, creator, text):
    s = view(db, project)
    target = 'task/' + task_id
    if target in s['items'] or 'task/' + predecessor_task_id not in s['items']:
        raise ValueError('successor workspace target requires its unique predecessor')
    return _append(db, s, dict(op='add_item', target=target, task_id=task_id,
        predecessor_task_id=predecessor_task_id, creator=creator,
        item=dict(kind='open', text=text, refs=['_question'])))


def owner_successor_item(text,refs,input_scope,*,task_material_protocol):
    from .team_work_assignment import TASK_MATERIAL_PROTOCOL
    if task_material_protocol not in (None,TASK_MATERIAL_PROTOCOL):
        raise ValueError('unknown owner successor item material protocol')
    return dict(kind='open',text=text,refs=list(refs),
        scope_refs=sorted(set(refs)|{'_question'}) if task_material_protocol else sorted(input_scope['materials']),
        **(dict(task_material_protocol=task_material_protocol) if task_material_protocol else {}))


def add_owner_successor_item(db,project,task_id,predecessor_task_id,creator,text,refs,input_scope,*,task_material_protocol):
    s=view(db,project);target='task/'+task_id
    if (target in s['items'] or 'task/'+predecessor_task_id not in s['items']
            or set(input_scope)!={'materials','source_versions','input_origins'}
            or any(s['sources'].get(ref)!=value or s['source_versions'].get(ref)!=input_scope['source_versions'][ref]
                   for ref,value in input_scope['materials'].items())):
        raise ValueError('owner successor workspace item has no actual complete input scope')
    return _append(db,s,dict(op='add_item',target=target,task_id=task_id,predecessor_task_id=predecessor_task_id,
        creator=creator,input_scope=deepcopy(input_scope),item=owner_successor_item(text,refs,input_scope,
            task_material_protocol=task_material_protocol)))


def complete_owner_successor_item(db,project,task_id,*,replacement_binding,original_item_binding,original_item,item):
    """Publish a proved application's current representation; retain its original."""
    s=view(db,project);target='task/'+task_id
    event=dict(op='owner_successor_item_completed',target=target,task_id=task_id,
        replacement_binding=replacement_binding,original_item_binding=original_item_binding,
        previous_item_hash=seal(original_item),item=deepcopy(item))
    from .team_work_assignment import TASK_MATERIAL_PROTOCOL
    if (item!=owner_successor_item(original_item['text'],original_item['refs'],{},task_material_protocol=TASK_MATERIAL_PROTOCOL)
            or set(item['scope_refs'])-s['sources'].keys()
            or any(work['target']==target for work in s['work'].values())):
        raise ValueError('owner successor completion changed its assignment or already has role work')
    prior=s['owner_successor_items'].get(target)
    if prior is not None:
        if prior['event']!=event or s['items'].get(target)!=item:
            raise ValueError('conflicting owner successor item completion')
        return prior['binding']
    if s['items'].get(target)!=original_item:
        raise ValueError('owner successor item was edited or already has role work')
    if original_item==item:
        return original_item_binding
    return _append(db,s,event)


def add_peer_source(db, project, *, parent_task_id, parent_origin, request_id, task_id, work_id, reply):
    s = view(db, project)
    ref = 'peer:' + request_id
    event = dict(op='peer_source', ref=ref, request_id=request_id, parent_task_id=parent_task_id,parent_origin=parent_origin,
                 task_id=task_id, work_id=work_id, value=canonical(reply))
    if ref in s['sources']:
        raise ValueError('peer reply source already exists')
    return ref, _append(db, s, event)


def record_peer_revision(db,project,*,task_id,source,producer,decision,reviewed_work,source_versions,reopen,revision_binding,**origin):
    if set(origin) not in ({'claim_binding','repair_binding'},{'effective_origin','source_binding','owner_result_binding'}):
        raise ValueError('peer revision requires an explicit exact business origin')
    if 'effective_origin' in origin and origin['effective_origin']!='owner_work':
        raise ValueError('peer revision has an unknown business producer origin')
    s = view(db,project)
    prior = s['work'].get(source['old_work_id'])
    current = s['work'].get(reviewed_work['work_id'])
    if (prior is None or prior['target']!='task/'+task_id or current is None or current['target']!=prior['target']
            or revision_binding is None and reviewed_work['work_id']!=prior['id']
            or source['task_id']!=task_id or decision['action']!='request_revision'
            or set(decision['refs'])-s['sources'].keys()
            or any(s['source_versions'].get(ref)!=version for ref,version in source_versions.items())):
        raise ValueError('peer revision workspace input differs from its exact original work and scope')
    event = dict(op='peer_revision_requested',task_id=task_id,target='task/'+task_id,source=source,
        **origin,producer=producer,decision=decision,reviewed_work=reviewed_work,source_versions=source_versions,
        reopen=reopen,revision_binding=revision_binding)
    return _append(db,s,event)


def add_tool_source(db, project, *, task_id, role, request_binding, turn, result_binding, result, ref, evidence_kind):
    """Register only the safe receipt already committed to this task's tool journal."""
    s = view(db, project)
    event = dict(op='tool_source', ref=ref, task_id=task_id, role=role,
                 request_binding=request_binding, turn=turn, result_binding=result_binding,
                 value=canonical(result), evidence_kind=evidence_kind)
    if ref in s['sources']:
        raise ValueError('tool result source already exists')
    return ref, _append(db, s, event)


def _current_inputs(s,p):
    return (all(s['source_versions'][k]==v for k,v in p['material_versions'].items())
            and all(s['items'][k]==v for k,v in p['context'].items())
            and p.get('progress')==s['progress'].get(p['target']))


def _item_visible(item,refs):
    return set(item['refs'])<=refs and set(item.get('scope_refs',()))<=refs


def _visible(p,refs):
    # Free text can draw on any visible material, not just the citations returned.
    return (set(p['materials'])<=refs and _item_visible(p['item'],refs)
            and all(_item_visible(item,refs) for item in p['context'].values()))


def _work_sources_current(s, work):
    return all(s['sources'].get(ref) == source['value']
               and s['source_versions'].get(ref) == source['version']
               for ref, source in work.get('source_scope', {}).items())


def _upstream(s,wid,refs):
    first=None
    while wid:
        w=s['work'].get(wid)
        d=s['decisions'].get(wid)
        if not w or not d or d['outcome'] not in ('adopt','maintain') or w['status']!='ok':
            raise ValueError('unapproved prerequisite')
        p=w['packet']
        item=s['items'][w['target']]
        receipt=s['decision_receipts'][wid]
        current=item.get('revision')==receipt if d['outcome']=='adopt' else item==p['item']
        if (not current or item.get('needs_review') or not _current_inputs(s,p) or not _visible(p,refs)
                or not set(w.get('source_scope', {})) <= refs or not _work_sources_current(s, w)):
            raise ValueError('stale or out-of-scope prerequisite')
        if first is None:
            first=dict(id=wid,decision=receipt,proposal=item['text'],reason=d['reason'])
        wid=p['upstream']['id'] if p['upstream'] else None
    return first


def _upstream_changed(s, packet):
    up = packet['upstream']
    if not up:
        return False
    try:
        return _upstream(s, up['id'], set(packet['materials'])) != up
    except ValueError:
        return True


def task(db,project,role,target,refs,assignment,*,after=None,context=()):
    return _task(view(db,project),role,target,refs,assignment,after,context)


def _task(s,role,target,refs,assignment,after,context):
    if isinstance(refs,str) or isinstance(context,str):
        raise ValueError('expected reference and context collections')
    visible=set(refs)
    context=set(context)
    minimal = s['items'].get(target, {}).get('task_material_protocol') is not None
    if minimal:
        from .team_work_assignment import TASK_MATERIAL_PROTOCOL
        assigned = json.loads(assignment)
        if (s['items'][target]['task_material_protocol'] != TASK_MATERIAL_PROTOCOL
                or assigned.get('task_material_protocol') != TASK_MATERIAL_PROTOCOL):
            raise ValueError('task brief has no exact material protocol')
    elif (role=='method' and target!='delivery' and 'delivery' in s['items']
          and _item_visible(s['items']['delivery'], visible)):
        context.add('delivery')
    if (role=='lead' or role not in ALLOWED or target not in s['items'] or not assignment.strip()
            or not visible or visible-s['sources'].keys()):
        raise ValueError('invalid assignment')
    if context-s['items'].keys(): raise ValueError('missing public context')
    if any(not _item_visible(s['items'][k],visible) for k in context|{target}):
        raise ValueError('item references outside visible materials')
    if any(s['items'][k].get('needs_review') for k in context):
        raise ValueError('stale public context')
    upstream=_upstream(s,after,visible)
    last=next((w for w in reversed(s['work'].values()) if w['role']==role and w['target']==target),None)
    previous=[]
    if (last and _visible(last['packet'],visible) and set(last.get('source_scope', {})) <= visible
            and set(last['packet']['context'])<=context
            and last['packet']['upstream']==upstream):
        prior=last['packet']
        corrected=sorted(k for k,v in prior['material_versions'].items() if s['source_versions'][k]!=v)
        if corrected:
            previous.append(dict(id=last['id'],status=last['status'],stale=True,corrected_refs=corrected))
        elif _current_inputs(s,prior):
            previous.append(dict(id=last['id'],status=last['status'],proposal=last['proposal'],
                                 disposition=s['decisions'].get(last['id'],{}).get('outcome')))
    packet=dict(project=s['project'],version=s['version'],question=s['question'],role=role,target=target,
                item=s['items'][target],materials={k:s['sources'][k] for k in sorted(visible)},
                material_versions={k:s['source_versions'][k] for k in visible},
                assignment=assignment,upstream=upstream,
                context={k:s['items'][k] for k in sorted(context)},progress=s['progress'].get(target),
                peer_revision=s['peer_revisions'].get(target))
    key=seal(packet)
    existing=next((w['id'] for w in s['work'].values() if w['packet']['task_key']==key),None)
    packet.update(task_key=key,previous=previous,existing_work_id=existing)
    return dict(packet,binding=seal(packet))


def record_progress(db,project,task_id,task,*,request_binding,progress,source_versions,source_scope,action_receipt=None):
    """Append a task checkpoint's content inside the caller's dispatch transaction."""
    s=view(db,project)
    if (task['target']!='task/'+task_id or not _current_inputs(s,task)
            or source_versions!=task['material_versions']):
        raise ValueError('stale task progress inputs')
    _initialize_task_notes(db)
    previous=s['progress'].get(task['target'])
    event=dict(op='progress',task_id=task_id,role=task['role'],target=task['target'],
               request_binding=request_binding,previous_progress=previous['binding'] if previous else None,
               source_versions=source_versions,source_scope=source_scope,progress=progress,action_receipt=action_receipt)
    key = (seal(_subject(project)), task_id, task['role'])
    binding = _append(db,s,event)
    if previous:
        updated = db.execute("""UPDATE workspace_note_heads SET binding=?,repaired_from_checkpoint=NULL
                                WHERE subject=? AND task=? AND role=? AND binding=?""",
                             (binding,*key,previous['binding']))
        if updated.rowcount != 1:
            raise TaskNoteRepairRequired('task note differs from accepted checkpoint')
    else:
        db.execute('INSERT INTO workspace_note_heads(subject,task,role,binding) VALUES (?,?,?,?)',
                   (*key,binding))
    return binding


def submit(db,packet,raw,*,refs,proposal,status='ok',source_scope=None):
    s=view(db,packet['project'])
    source_scope = {} if source_scope is None else source_scope
    if (not isinstance(source_scope, dict) or any(not ref.startswith(('tool:', 'prototype:')) or not isinstance(source, dict)
            or set(source) != {'value', 'version'} or s['sources'].get(ref) != source['value']
            or s['source_versions'].get(ref) != source['version'] for ref, source in source_scope.items())):
        raise ValueError('invalid or stale work source scope')
    if packet['binding']!=seal({k:v for k,v in packet.items() if k!='binding'}):
        raise ValueError('changed assignment')
    if (status not in ('ok','failed') or not proposal.strip() or not refs
            or set(refs)-(packet['materials'].keys() | source_scope.keys())):
        raise ValueError('invalid work receipt')
    e=dict(op='work',role=packet['role'],target=packet['target'],packet=packet,raw=raw,
           refs=sorted(set(refs)),proposal=proposal,status=status,source_scope=source_scope)
    wid=seal(e)
    if wid in s['work']:return s['work'][wid]
    up=packet['upstream']
    now=_task(s,packet['role'],packet['target'],packet['materials'],packet['assignment'],
              up['id'] if up else None,packet['context'])
    if now!=packet:raise ValueError('stale assignment')
    # Prior receipt metadata is a reading aid, not itself new evidence.
    if now['existing_work_id']:
        w=s['work'][now['existing_work_id']]
        if all(w[k]==e[k] for k in ('raw','proposal','refs','status')):return w
        raise ValueError('no substantive change to assignment')
    e['id']=wid
    _append(db,s,e)
    return e


def work_basis(w):
    """Read the coordinator's sealed projection, never infer evidence from free text."""
    raw=w['raw']
    if not isinstance(raw,dict) or raw.get('schema')!='team_role_work_v1':
        return dict(category='manual',evidence_refs=[],scope_refs=[],independent_text=None)
    b=raw.get('adoption')
    p=raw.get('proposal')
    if (not isinstance(b,dict) or set(b)!={'category','evidence_refs','scope_refs','independent_text'}
            or raw.get('role')!=w['role'] or raw.get('question_version')!=w['packet']['binding']
            or not isinstance(p,dict)):
        raise ValueError('invalid verified role projection')
    for field,source in [('evidence_refs','basis'),('scope_refs','human_basis_refs')]:
        refs=b[field]
        if (not isinstance(refs,list) or not all(isinstance(k,str) for k in refs)
                or not isinstance(raw.get(source),list) or set(refs)!=set(raw[source])
                or not set(refs)<=set(w['refs'])):
            raise ValueError('invalid verified role references')
    observed=w['role']=='data' and isinstance(p.get('observed'),str) and p['observed'].strip() and p.get('refs')
    if (b['category']!=('observation' if observed else 'advice')
            or (observed and not set(p['refs'])<=set(b['evidence_refs']))
            or (b['independent_text'] is not None and b['independent_text']!=w['proposal'])):
        raise ValueError('inconsistent verified role projection')
    return dict(b,evidence_refs=list(b['evidence_refs']),scope_refs=list(b['scope_refs']))


def _legacy_role_work(w):
    raw=w['raw']
    receipt=raw.get('receipt') if isinstance(raw,dict) else None
    return (isinstance(receipt,dict) and {'source_binding','request_binding','reply_hash','wire_hash',
                                     'basis','proposal'}<=raw.keys()
            and raw.get('role')==w['role'] and raw.get('question_version')==w['packet']['binding']
            and receipt.get('binding')==raw['request_binding'] and 'raw' in receipt
            and receipt.get('hash')==raw['reply_hash']==seal(receipt['raw']))


def delivery_review(w):
    raw=w['raw']
    if (w['role']!='method' or not isinstance(raw,dict) or raw.get('schema')!='team_role_work_v1'
            or 'delivery_change' not in raw):
        return {}
    work_basis(w)
    return dict(delivery_contract=raw['delivery_contract'], delivery_change=raw['delivery_change'])


def decide(db,project,*,parent,work_id,outcome,reason,text=None,kind=None,issue=None,delivery_decision=None):
    s=view(db,project)
    w=s['work'].get(work_id)
    if not w or not isinstance(reason,str) or not reason.strip() or outcome not in ('adopt','maintain','reject','defer'):
        raise ValueError('invalid decision')
    item=s['items'][w['target']]
    e=dict(op='decision',work_id=work_id,outcome=outcome,reason=reason,text=text,
           kind=(kind or w['packet']['item']['kind']) if outcome=='adopt' else None)
    review=delivery_review(w)
    if delivery_decision is not None:
        if not review or delivery_decision not in ('keep_original','side_by_side','ask_user'):
            raise ValueError('explicit delivery_decision required for a delivery difference')
        if outcome=='adopt':
            raise ValueError('delivery_decision is metadata only; cannot adopt an alternative as current')
        e['delivery_decision']=delivery_decision
    if issue is not None:
        if issue not in ('fact_conflict','method_disagreement','user_choice','missing_evidence'):
            raise ValueError('invalid decision issue')
        e['issue']=issue
    if s['decisions'].get(work_id)==e:return s['decision_receipts'][work_id]
    if outcome=='adopt':
        basis=work_basis(w)
        if basis['category']!='manual':
            expected='finding' if basis['category']=='observation' else 'open'
            if not text or text!=basis['independent_text'] or kind not in (None,expected):
                raise ValueError('cannot rewrite or reclassify verified role adoption')
            e['kind']=expected
            e.update(evidence_refs=basis['evidence_refs'],scope_refs=basis['scope_refs'])
        elif _legacy_role_work(w):
            raise ValueError('verified role work lacks an adoption projection')
        if s['decisions'].get(work_id)==e:return s['decision_receipts'][work_id]
    if parent!=s['head'] or work_id in s['decisions']:raise ValueError('stale review')
    p=w['packet']
    current=(item==p['item'] and _current_inputs(s,p) and not _upstream_changed(s,p)
             and _work_sources_current(s,w))
    # A stale reject/defer archives the work; it cannot sign a delivery choice.
    if (review and review['delivery_change']['type']=='alternative_metric' and delivery_decision is None
            and (current or outcome not in ('reject','defer'))):
        raise ValueError('explicit delivery_decision required for a delivery difference')
    if outcome in ('adopt','maintain') or delivery_decision is not None:
        if w['status']!='ok' or not current:
            raise ValueError('failed or stale review')
    if outcome=='adopt':
        if item['kind']=='confirmed' or e['kind'] not in ('finding','open') or not text or not text.strip():
            raise ValueError('cannot adopt protected, failed or stale input')
    elif outcome=='maintain' and item.get('needs_review'):
        raise ValueError('cannot maintain an unverified item')
    elif text is not None or kind is not None:
        raise ValueError('non-adoption cannot edit public item')
    return _append(db,s,e)


def correct_source(db,project,*,parent,ref,value,reason):
    s=view(db,project)
    if ref not in s['sources'] or not reason.strip():raise ValueError('invalid source correction')
    if s['sources'][ref]==value:return s['source_versions'][ref]
    if ref in s['user_refs']:
        raise ValueError('user confirmation requires an explicit clarification')
    if parent!=s['head']:raise ValueError('stale source edit')
    # Bind direct consumers at correction time. Merely offering a source in a
    # task's material directory does not make it evidence for its public item.
    affected = sorted(key for key, item in s['items'].items()
                      if ref in item['refs'] or ref in item.get('scope_refs', ()))
    return _append(db,s,dict(op='source',ref=ref,value=value,reason=reason,affected=affected))


def attach_source(db,project,*,parent,ref,value,targets,reason):
    """Register new evidence for explicitly named review items, without replacing prior evidence."""
    s=view(db,project)
    if (not isinstance(ref,str) or not ref.strip() or value is None
            or not isinstance(reason,str) or not reason.strip()
            or not isinstance(targets,(list,tuple,set,frozenset)) or not targets
            or any(not isinstance(k,str) or s['items'].get(k,{}).get('kind') not in ('open','finding')
                   for k in targets)):
        raise ValueError('invalid source attachment')
    e=dict(op='attach_source',ref=ref,value=value,targets=sorted(set(targets)),reason=reason)
    if ref in s['sources']:
        for row in history(db,_subject(project)):
            if canonical(row['event'])==canonical(e):return row['binding']
        raise ValueError('source already registered')
    if parent!=s['head']:raise ValueError('stale source attachment')
    return _append(db,s,e)


def clarify(db,project,*,parent,target,answer,ref,affected):
    """Explicit trusted user receipt; never a role tool. Preserve original question."""
    s=view(db,project)
    if (s['items'].get(target,{}).get('kind')!='confirmed' or not ref.strip() or not answer.strip()
            or any(s['items'].get(k,{}).get('kind') not in ('open','finding') for k in affected)):
        raise ValueError('invalid user clarification')
    e=dict(op='clarification',target=target,ref=ref,answer=answer,affected=sorted(set(affected)))
    if ref in s['sources']:
        for row in history(db,_subject(project)):
            if row['event']==e:return row['binding']
        raise ValueError('conflicting clarification receipt')
    if parent!=s['head']:raise ValueError('stale clarification')
    return _append(db,s,e)
