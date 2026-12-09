"""One offline lead round per project. Caller commits/rolls back the local DB."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from graphlib import TopologicalSorter
import json
import sqlite3
from typing import Literal

from pydantic import Field, field_validator, model_validator

from . import specialist_rounds, team_workspace as ws, team_workspace_roles as roles
from .admission import method_catalogue
from . import specialist_pilot
from .specialist_skills import prepare_skill_messages
from .planning import Contract, canonical, seal
from .team_role_delta import TARGET


class Assignment(Contract):
    task_id: str = Field(min_length=1)
    task_ref: str = Field(min_length=1)
    goal: str = Field(min_length=1)
    completion_criteria: str = Field(min_length=1)
    role: str
    assignment: str = Field(min_length=1)
    refs: list[str] = Field(min_length=1)
    depends_on: list[str]


class ReviewedAssignment(Assignment):
    review_dependencies: list[str] = Field(default_factory=list)

    @model_validator(mode='after')
    def review_subset(self):
        if len(set(self.review_dependencies)) != len(self.review_dependencies) or set(self.review_dependencies) - set(self.depends_on):
            raise ValueError('review dependencies must annotate actual graph edges')
        return self


def assignment_model(value):
    return ReviewedAssignment if 'review_dependencies' in value else Assignment


class FirstReply(Contract):
    initial_answer: str = Field(min_length=1)
    minimum_delivery: str = Field(min_length=1)
    assignments: list[Assignment] = Field(min_length=1)


class ReviewedFirstReply(FirstReply):
    assignments: list[ReviewedAssignment] = Field(min_length=1)


def parse_first_reply(value):
    model = ReviewedFirstReply if any('review_dependencies' in task for task in value['assignments']) else FirstReply
    return model.model_validate(value).model_dump()


class TaskDueWait(Contract):
    kind: Literal["due"]
    at: str = Field(min_length=1)
    purpose: str = Field(min_length=1)

    @field_validator("at")
    @classmethod
    def utc_time(cls, value):
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if stamp.tzinfo is None or stamp.utcoffset().total_seconds() != 0:
            raise ValueError("task wait requires an explicit UTC timestamp")
        return value

    @field_validator("purpose")
    @classmethod
    def useful_purpose(cls, value):
        if not value.strip():
            raise ValueError("task wait needs a concrete purpose")
        return value


class TaskPeerWait(Contract):
    kind: Literal["peer"]
    request_id: str = Field(min_length=1)

    @field_validator("request_id")
    @classmethod
    def existing_request(cls, value):
        if not value.strip():
            raise ValueError("peer wait requires an existing request")
        return value


class TaskPrototypeWait(Contract):
    kind: Literal['prototype_capability']
    catalogue_ref: str = Field(pattern=r'^tool:[a-f0-9]{64}$')
    operation: str = Field(pattern=r'^[a-z][a-z0-9_]{0,47}$')
    version: str = Field(pattern=r'^[a-zA-Z0-9][a-zA-Z0-9._-]{0,31}$')


TASK_PROGRESS_PROTOCOL = 'task_progress_v2'


class TaskProgress(Contract):
    summary: str = Field(min_length=1)
    evidence_refs: list[str]
    unresolved: str = Field(min_length=1)
    next_action: Literal["continue", "wait"]
    wait_for: TaskDueWait | TaskPeerWait | None = None

    @model_validator(mode="after")
    def useful_action(self):
        if not all(value.strip() for value in (self.summary, self.unresolved)):
            raise ValueError("task progress requires a concrete unresolved issue and approach")
        if (self.next_action == "wait") != (self.wait_for is not None):
            raise ValueError("only waiting progress requires a wait condition")
        if len(set(self.evidence_refs)) != len(self.evidence_refs):
            raise ValueError("duplicate task progress evidence")
        return self


class SpecialistProgress(TaskProgress):
    wait_for: TaskDueWait | TaskPeerWait | TaskPrototypeWait | None = None
    inbox_updates: dict[str, Literal['read', 'handled']] = Field(default_factory=dict, exclude_if=lambda items: not items)


def progress_model(progress_protocol=None, *, specialist=False):
    if progress_protocol not in (None, TASK_PROGRESS_PROTOCOL):
        raise ValueError('unknown task progress protocol')
    if progress_protocol is None:
        from . import team_assignment_history as historical
        return historical.SpecialistProgress if specialist else historical.TaskProgress
    return SpecialistProgress if specialist else TaskProgress


def parse_progress(value, *, progress_protocol=None, specialist=False):
    return progress_model(progress_protocol,specialist=specialist).model_validate(value).model_dump()


def authored_progress(value, assignment):
    """Complete only the judgment fields offered by this exact frozen dispatch."""
    if not isinstance(value, dict) or assignment.get('allow_note_changes') is not True:
        return value
    previous = assignment['progress']
    return {**{key: previous[key] for key in ('summary', 'unresolved', 'evidence_refs')}, **value}


@contextmanager
def _write(db):
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    db.execute("SAVEPOINT team_dispatch_write")
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK TO team_dispatch_write")
        raise
    finally:
        db.execute("RELEASE team_dispatch_write")


def _subject(project):
    if not isinstance(project, str) or not project.strip():
        raise ValueError("project required")
    return ["team_dispatch_v1", project]


def _history(db, project):
    subject = _subject(project)
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='specialist_rounds'").fetchone():
        return []
    return specialist_rounds.history(db, subject)


def _index_task_assignments(db):
    db.execute("CREATE INDEX IF NOT EXISTS team_dispatch_requests ON specialist_rounds("
               "subject,json_extract(body,'$.event.request.binding')) "
               "WHERE json_extract(body,'$.event.op')='dispatch'")
    db.execute("""CREATE INDEX IF NOT EXISTS team_task_note_dispatch
                      ON specialist_rounds(subject,json_extract(body,'$.event.op'),
                          json_extract(body,'$.event.task_id'),seq DESC)""")
    db.execute("""CREATE INDEX IF NOT EXISTS team_task_note_successor
                      ON specialist_rounds(subject,json_extract(body,'$.event.assignment.task_id'),seq DESC)
                      WHERE json_extract(body,'$.event.op') IN ('task_replaced','assistance_replaced')""")
    db.execute("""CREATE INDEX IF NOT EXISTS team_dispatch_coordination_decisions
                  ON specialist_rounds(subject,seq DESC)
                  WHERE json_extract(body,'$.event.op') IN
                    ('coordination_decision','coordination_repair_decision',
                     'coordination_continuation_decision','coordination_owner_decision')""")


def _append(db, project, rows, event):
    if (event['op'] in ('collect', 'repair_success') and event.get('work_id')
            and event.get('role') == 'data' and event.get('error') is None):
        from .team_task_data_facts import task_data_facts
        facts = task_data_facts(db, project, event['task_id'])
        event = dict(event, data_tool_counts=facts['counts'], data_batch_facts=facts['batches'])
    if event['op'] in ('prepare','dispatch','checkpoint','task_replaced','assistance_replaced'):
        _index_task_assignments(db)
    subject = _subject(project)
    body = dict(parent=rows[-1]["binding"] if rows else None, decision=dict(subject=subject), event=event)
    db.execute("INSERT INTO specialist_rounds(subject,seq,binding,body) VALUES (?,?,?,?)",
               (seal(subject), len(rows) + 1, seal(body), canonical(body)))
    _save_current(db, project, [*rows, dict(binding=seal(body), **body)])


class CurrentDispatchRequired(ValueError):
    """Current task facts need explicit engineering initialization or repair."""


def _save_current(db, project, rows):
    state = _state(rows)
    requests = {}
    for task_id in state['tasks']:
        sent = _sent(rows, task_id)
        if sent is not None:
            requests[task_id] = sent['request']
    document = json.dumps(dict(state=state, requests=requests), ensure_ascii=False)
    db.execute('CREATE TABLE IF NOT EXISTS dispatch_current ('
               'subject TEXT PRIMARY KEY, head TEXT NOT NULL, document TEXT NOT NULL, '
               'digest TEXT NOT NULL) WITHOUT ROWID')
    db.execute('INSERT INTO dispatch_current(subject,head,document,digest) VALUES (?,?,?,?) '
               'ON CONFLICT(subject) DO UPDATE SET head=excluded.head, '
               'document=excluded.document,digest=excluded.digest',
               (seal(_subject(project)), state['head'], document, seal(json.loads(document))))


def _record(db, subject, binding):
    row = db.execute('SELECT body FROM specialist_rounds WHERE subject=? AND binding=?',
                     (seal(subject), binding)).fetchone()
    if row is None:
        raise ValueError('exact journal original is missing')
    body = json.loads(row[0])
    if seal(body) != binding or body['decision']['subject'] != subject:
        raise ValueError('exact journal original is damaged')
    return dict(binding=binding, **body)


def _apply_dispatch(job, event, *, reconciled_dispatch):
    """One transition for both historical replay and current task reservation."""
    reconciliation = job.pop('transport_reconciliation', None)
    if reconciliation:
        if (reconciled_dispatch is None
                or event['request'].get('transport_reconciliation_binding') != reconciliation['binding']
                or event['source_versions'] != reconciled_dispatch['source_versions']
                or event['request']['manifest']['wire_hash'] == reconciled_dispatch['request']['manifest']['wire_hash']):
            raise ValueError('technical redispatch changed scope or reused the old wire')
    job.update(state='dispatched', binding=event['request']['binding'])


def _append_dispatch(db, project, current, event):
    """Reserve one ready task with the journal and current document in one CAS."""
    subject = _subject(project)
    latest = db.execute('SELECT seq,binding FROM specialist_rounds WHERE subject=? ORDER BY seq DESC LIMIT 1',
                        (seal(subject),)).fetchone()
    if latest is None or latest[1] != current['state']['head']:
        raise CurrentDispatchRequired('current dispatch differs from journal head')
    updated = deepcopy(current)
    job = updated['state']['tasks'][event['task_id']]
    if job['state'] != 'ready' or job['role'] != event['role'] or event['task_id'] in updated['requests']:
        raise ValueError('dispatch reservation requires an undispatched ready task')
    reconciliation = job.get('transport_reconciliation')
    previous = (_record(db, subject, reconciliation['event']['dispatch_binding'])['event']
                if reconciliation else None)
    _apply_dispatch(job, event, reconciled_dispatch=previous)
    body = dict(parent=latest[1], decision=dict(subject=subject), event=event)
    binding = seal(body)
    _index_task_assignments(db)
    db.execute('INSERT INTO specialist_rounds(subject,seq,binding,body) VALUES (?,?,?,?)',
               (seal(subject), latest[0] + 1, binding, canonical(body)))
    updated['state']['head'] = binding
    updated['requests'][event['task_id']] = deepcopy(event['request'])
    document = json.dumps(updated, ensure_ascii=False)
    changed = db.execute('UPDATE dispatch_current SET head=?,document=?,digest=? WHERE subject=? AND head=?',
        (binding, document, seal(updated), seal(subject), latest[1]))
    if changed.rowcount != 1:
        raise CurrentDispatchRequired('current dispatch changed during reservation')


def _applied_assignment_owner_packet(db, version, publication):
    """Locate the frozen author of an already applied current assignment."""
    from . import team_owner_work as owner, team_stalled_review as stalled
    event = publication['event']
    if event['op'] in ('task_replaced', 'assistance_replaced'):
        creator = event['creator']
        result = _record(db, stalled._subject(version, creator['source']), creator['owner_result_binding'])['event']
        if (result['op'] != 'owner_result' or result['source_binding'] != creator['source_binding']
                or result['decision'] != event['decision'] or result['producer'] != creator['producer']
                or result['input_scope_fingerprint'] != seal(event['input_scope'])):
            raise ValueError('current assignment differs from its applied owner result')
        work_id, step_binding = result['owner_work_id'], result['owner_step_binding']
    else:
        work_id, step_binding = event['owner_work_id'], event['owner_step_binding']
    subject = owner._subject(version, work_id)
    bindings = db.execute("SELECT binding FROM specialist_rounds WHERE subject=? "
        "AND json_extract(body,'$.event.op')='claim' "
        "AND json_extract(body,'$.event.packet.binding')=? LIMIT 2", (seal(subject), step_binding)).fetchall()
    if len(bindings) != 1:
        raise ValueError('current assignment has no exact frozen owner claim')
    packet = _record(db, subject, bindings[0][0])['event']['packet']
    if (packet['version'] != version or packet['owner_work_id'] != work_id
            or packet['binding'] != step_binding
            or packet['binding'] != seal({key: value for key, value in packet.items() if key != 'binding'})
            or seal([packet['project'], version, packet['stage_origin']]) != work_id):
        raise ValueError('current assignment owner claim identity changed')
    return packet


def initialize_current_state(db, project):
    """Explicit engineering operation for a pre-existing journal, never a normal-read fallback."""
    with _write(db):
        _index_task_assignments(db)
        _save_current(db, project, _history(db, project))
    return status(db, project)


def _current(db, project):
    subject = seal(_subject(project))
    try:
        row = db.execute('SELECT head,document,digest FROM dispatch_current WHERE subject=?',
                         (subject,)).fetchone()
    except sqlite3.OperationalError as error:
        if 'no such table: dispatch_current' not in str(error):
            raise
        raise CurrentDispatchRequired('current dispatch not initialized; explicit engineering initialization required') from error
    latest = db.execute('SELECT binding FROM specialist_rounds WHERE subject=? ORDER BY seq DESC LIMIT 1',
                        (subject,)).fetchone()
    if row is None or latest is None or row[0] != latest[0]:
        raise CurrentDispatchRequired('current dispatch differs from journal head')
    document = json.loads(row[1])
    if document['state']['head'] != row[0] or seal(document) != row[2]:
        raise CurrentDispatchRequired('current dispatch record is damaged')
    return document


def dispatch_record(db, project, task_id, request_binding):
    """Read one frozen request, including evidence from an earlier completed task."""
    rows = db.execute("SELECT binding,body FROM specialist_rounds WHERE subject=? "
                      "AND json_extract(body,'$.event.op')='dispatch' "
                      "AND json_extract(body,'$.event.request.binding')=? LIMIT 2",
                      (seal(_subject(project)),request_binding)).fetchall()
    if len(rows) != 1:
        raise ValueError('exact dispatch request missing or ambiguous')
    binding, raw = rows[0]
    body = json.loads(raw)
    sent = body['event']
    if (seal(body) != binding or body['decision']['subject'] != _subject(project)
            or sent['task_id'] != task_id or sent['request']['binding'] != request_binding):
        raise ValueError('exact dispatch differs from its frozen request')
    return deepcopy(sent)


def current_dispatch(db, project, task_id):
    """Locate the exact active dispatch without replaying the task's ancestry."""
    current = _current(db, project)
    job = current['state']['tasks'].get(task_id)
    request = current['requests'].get(task_id)
    if job is None or job['state'] != 'dispatched' or request is None:
        raise ValueError('task has no active dispatched request')
    row = db.execute("SELECT binding,body FROM specialist_rounds WHERE subject=? "
                     "AND json_extract(body,'$.event.op')='dispatch' "
                     "AND json_extract(body,'$.event.task_id')=? ORDER BY seq DESC LIMIT 1",
                     (seal(_subject(project)),task_id)).fetchone()
    if row is None:
        raise ValueError('current dispatch original missing')
    body = json.loads(row[1])
    sent = body['event']
    if (seal(body) != row[0] or body['decision']['subject'] != _subject(project)
            or sent['request'] != request or sent['role'] != job['role']):
        raise ValueError('current dispatch differs from its applied task')
    return deepcopy(sent)


def bootstrap(db,version,*,project,question,materials,lead_request_binding,authorization_binding):
    """Prepare an actual question container before any lead decision or primary exists."""
    if (not isinstance(project,str) or not project or not isinstance(question,str) or not question.strip()
            or not isinstance(materials,dict) or '_question' in materials
            or any(not isinstance(ref,str) or not ref.strip() or not isinstance(value,str) or not value.strip()
                   for ref,value in materials.items())
            or any(not isinstance(value,str) or len(value)!=64 or any(c not in '0123456789abcdef' for c in value)
                   for value in (lead_request_binding,authorization_binding))):
        raise ValueError('invalid actual lead preparation context')
    sources=dict(materials,_question=question)
    event=dict(op='prepare',project=project,question=question,material_hash=seal(sources),
        notebook='dispatch:'+seal(_subject(version)),lead_request_binding=lead_request_binding,
        authorization_binding=authorization_binding)
    with _write(db):
        specialist_rounds.initialize(db)
        from . import team_task_data_facts
        team_task_data_facts.initialize(db)
        rows=_history(db,version)
        if rows and rows[0]['event']!=event:
            raise ValueError('round already initialized with different inputs; legacy intake requires reconciliation')
        if not rows:
            ws.seed(db,event['notebook'],seal(event),question,sources,
                    dict(scope=dict(kind='confirmed',text=question,refs=['_question'])))
            _append(db,version,rows,event)
        return status(db,version)


def _lead_publication_inputs(db,version,owner_receipt,*,current):
    from . import team_owner_work as owner
    from app.api.research_metadata_jobs import compile_jobs

    rows=_history(db,version)
    if not rows or rows[0]['event']['op']!='prepare':
        raise ValueError('lead publication requires actual bootstrap preparation')
    first=rows[0]['event']
    receipt=owner.require_result(db,version,owner_receipt['owner_work_id'],owner_receipt['step_binding'])
    if receipt!=owner_receipt or receipt['output_kind']!='business_decision':
        raise ValueError('lead publication requires its exact accepted business receipt')
    known=owner.require_known_result(db,version,receipt['owner_work_id'],receipt['step_binding'])
    packet=known['packet']
    kind, normalized = owner._parse(packet, known['raw'])
    if (packet['project']!=first['project']
            or packet['stage_origin']!=dict(stage='lead',request_binding=first['lead_request_binding'])
            or packet['activation']!=dict(stage='lead',prepare_binding=rows[0]['binding'])
            or kind != 'business_decision' or normalized != receipt['value'] or known['producer']!=receipt['producer']
            or known['result_binding']!=receipt['result_binding']):
        raise ValueError('lead publication differs from its original question and owner result')
    owner.require_step(db,version,packet,current=current)
    scope=owner.require_input_scope(db,version,packet)
    first_reply=compile_jobs(first['question'],receipt['value'],review_version=version,allowed_refs=scope['materials'],
                             historical=not current and packet.get('dependency_protocol') is not None)
    required=set(scope['materials'])-{'_question'}
    if packet.get('task_material_protocol') is None and any(required-set(assignment['refs']) for assignment in first_reply['assignments']):
        raise ValueError('lead assignment must explicitly share its complete owner input scope')
    notebook=ws.view(db,first['notebook'])
    if current and any(notebook['sources'].get(ref)!=value or notebook['source_versions'].get(ref)!=scope['source_versions'][ref]
           for ref,value in scope['materials'].items()):
        raise ValueError('lead publication material scope changed')
    origin=dict(owner_work_id=receipt['owner_work_id'],owner_step_binding=receipt['step_binding'],
                owner_result_binding=receipt['result_binding'],producer=receipt['producer'],input_scope_fingerprint=seal(scope))
    return rows,first_reply,scope,origin,receipt


def _primary_material_fields(db, version, receipt, scope):
    from . import team_owner_work as owner, team_work_assignment as assignment
    packet = owner.require_known_result(db, version, receipt['owner_work_id'], receipt['step_binding'])['packet']
    protocol = packet.get('task_material_protocol')
    if protocol is None:
        return {}  # Preserve the exact historical issued publication.
    if protocol != assignment.TASK_MATERIAL_PROTOCOL or packet['stage_origin']['stage']!='lead':
        raise ValueError('primary publication requires its issued lead material protocol')
    return dict(task_material_protocol=protocol, input_scope=deepcopy(scope))


def _require_primary_publication(db,version,*,applying=False):
    rows=_history(db,version)
    publications=[row for row in rows if row['event']['op']=='primary_publication']
    if len(publications)!=1:
        raise ValueError('primary tasks have no unique actual publication')
    row,=publications
    event=row['event']
    from . import team_owner_work as owner
    receipt=owner.require_result(db,version,event['owner_work_id'],event['owner_step_binding'])
    _,first_reply,scope,origin,receipt=_lead_publication_inputs(db,version,receipt,current=False)
    expected=dict(op='primary_publication',prepare_binding=rows[0]['binding'],workspace_binding=event['workspace_binding'],
                  first_reply=first_reply,**origin, **_primary_material_fields(db,version,receipt,scope))
    if event!=expected:
        raise ValueError('primary publication differs from its exact compiled owner decision')
    workspace_rows=[entry for entry in specialist_rounds.history(db,ws._subject(rows[0]['event']['notebook']))
                    if entry['event']['op']=='publish_primary']
    protocol = event.get('task_material_protocol')
    expected_workspace=dict(op='publish_primary',owner_origin=origin,first_reply=first_reply,
                            source_scope=scope,items=ws._primary_items(first_reply,scope,task_material_protocol=protocol),
                            **(dict(task_material_protocol=protocol) if protocol else {}))
    if (len(workspace_rows)!=1 or workspace_rows[0]['binding']!=event['workspace_binding']
            or workspace_rows[0]['event']!=expected_workspace
            or _state(rows)['primary_publication']!=row):
        raise ValueError('primary publication has no exact workspace delivery and task items')
    application=dict(kind='business_decision',binding=row['binding'])
    if receipt['application']!=application:
        state=owner.replay(db,version,receipt['owner_work_id'])
        if (not applying or receipt['application'] is not None or state['state']!='applying'
                or state['claim']['binding']!=receipt['step_binding']):
            raise ValueError('primary publication has no actual accepted owner application')
    return row


def require_primary_publication(db,version):
    """Read the sole fully applied first decision; never create or repair it."""
    return _require_primary_publication(db,version)


def require_primary_origin(db,version,task_id):
    row=require_primary_publication(db,version)
    job=status(db,version)['tasks'].get(task_id)
    originals={assignment['task_id'] for assignment in row['event']['first_reply']['assignments']}
    if (job is None or job['kind']!='primary' or task_id not in originals
            or job['predecessor_task_id'] is not None):
        raise ValueError('task is not a native primary from this publication')
    return row


def publish_primary(db,version,owner_receipt):
    """Atomically publish a lead's compiled tasks; the caller records owner app."""
    with _write(db):
        rows=_history(db,version)
        previous=[row for row in rows if row['event']['op']=='primary_publication']
        if previous:
            row=require_primary_publication(db,version)
            if (row['event']['owner_work_id']!=owner_receipt['owner_work_id']
                    or row['event']['owner_step_binding']!=owner_receipt['step_binding']
                    or row['event']['owner_result_binding']!=owner_receipt['result_binding']):
                raise ValueError('conflicting second primary publication')
            return row['binding']
        if status(db,version)['phase']!='preparing':
            raise ValueError('primary tasks are already assigned')
        rows,first_reply,scope,origin,receipt=_lead_publication_inputs(db,version,owner_receipt,current=True)
        if receipt['application'] is not None:
            raise ValueError('lead business receipt already has another application')
        fields = _primary_material_fields(db,version,receipt,scope)
        workspace_binding=ws.publish_primary(db,rows[0]['event']['notebook'],owner_origin=origin,
                                            first_reply=first_reply,source_scope=scope,task_material_protocol=fields.get('task_material_protocol'))
        _append(db,version,rows,dict(op='primary_publication',prepare_binding=rows[0]['binding'],
                                    workspace_binding=workspace_binding,first_reply=first_reply,**origin,**fields))
        return _require_primary_publication(db,version,applying=True)['binding']


def _seen_peer_messages(rows,task_id,binding):
    sent = next((row['event'] for row in rows if row['event']['op']=='dispatch'
                 and row['event']['task_id']==task_id and row['event']['request']['binding']==binding),None)
    if sent is None:
        raise ValueError('submitted work has no exact dispatched message snapshot')
    return {request_id:[message['message_id'] for message in messages] for request_id,messages in
            json.loads(sent['task']['assignment'])['peer_messages'].items()}


def _mark_unseen_peer_messages(job,seen):
    unseen = {}
    for request_id,messages in job['peer_messages'].items():
        observed = set(seen.get(request_id,[]))
        pending = [message for message in messages if message['op'] in
            ('peer_reply','peer_failure','peer_repair_reply','peer_disposition','peer_reassignment') and message['message_id'] not in observed]
        if pending:
            unseen[request_id] = pending[-1]['message_id']
    job['peer_review_pending'] = unseen


def _matches_peer_revision_source(job,event):
    revision = job.get('peer_revision')
    if revision is None or revision['binding']!=event['revision_binding']:
        return False
    source = event['source']
    previous = revision['source']
    if source==previous:
        return True
    # The accepted domain packet proves the full Hold ancestry; journal replay
    # still requires the exact real revision and a concrete monotonic batch.
    return (event['reopen'] is not None
            and all(source[key]==previous[key] for key in ('task_id','old_work_id','request_binding'))
            and {(item['request_id'],item['message_id']) for item in previous['updates']}
                <= {(item['request_id'],item['message_id']) for item in source['updates']})


def _digest(value):
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)



def applicable_submission(job):
    return (job.get('state') == 'returned' and bool(job.get('work_id'))
        and not job.get('review_pending')
        and not (job.get('revision') and job.get('feedback_review', {}).get('outcome') != 'resolved')
        and not (job.get('peer_revision') and not job['peer_revision'].get('accepted_binding')))


def dependency_status(child, parent, parent_id):
    """One task graph; explicit new contracts distinguish delivery and review."""
    if 'review_dependencies' not in child:
        # Frozen historical task contracts retain their original interpretation.
        return ('blocked' if parent.get('review_pending') or parent.get('peer_review_pending')
                or parent.get('peer_revision') and not parent['peer_revision'].get('accepted_binding') else
                'waiting' if parent.get('revision') and parent['state'] == 'returned'
                    and parent.get('feedback_review', {}).get('outcome') != 'resolved' else parent['state'])
    if parent.get('state') in ('failed', 'blocked', 'stopped'):
        return parent['state']
    if not applicable_submission(parent):
        return 'waiting'
    if parent_id in child['review_dependencies']:
        review = parent.get('work_reviews', {}).get(parent['work_id'])
        if review is None or review['outcome'] != 'adopt':
            return 'waiting'
    return 'returned'


def dependency_bindings(job, tasks):
    result = {}
    for parent_id in job['depends_on']:
        parent = tasks[parent_id]
        reviewed = parent_id in job.get('review_dependencies', [])
        record = parent.get('work_reviews', {}).get(parent.get('work_id')) if reviewed else None
        result[parent_id] = dict(work_id=parent.get('work_id'), condition='reviewed' if reviewed else 'submitted',
                                 review_binding=record['binding'] if record else None)
    return result

def _state(rows):
    if not rows:
        raise ValueError("round not initialized")
    first = rows[0]["event"]
    if first['op']!='prepare':
        raise ValueError('dispatch has no actual preparation record')
    first_reply=None
    phase='preparing'
    primary_publication=None
    jobs = {}
    feedback = []
    coordinations = {}
    stalled_reviews = []
    task_order = list(jobs)
    successor_signatures = {}
    clarifications = set()
    review_evidence = set()
    reassessed_contexts = set()
    reassessed_method_capabilities = {}
    method_announcements = {}
    superseded_method_announcements = set()
    delivery_messages = set()
    for index, row in enumerate(rows[1:], start=1):
        e = row["event"]
        if e['op'] == 'technical_repair':
            from . import team_technical_repair
            team_technical_repair.validate(e)
            if (phase != 'primary_assigned' or e['project'] != first['project']
                    or e['review_version'] != rows[0]['decision']['subject'][1]
                    or e['task_id'] not in jobs or jobs[e['task_id']]['state'] != 'failed'
                    or jobs[e['task_id']]['binding'] != e['task_binding']):
                raise ValueError('technical repair requires its exact failed branch')
            continue
        if e['op'] == 'user_delivery_intent':
            keys = {'op', 'project', 'review_version', 'previous_summary_receipt', 'job_id', 'chain_id',
                    'round_number', 'owner', 'original_question', 'stage_minimum_delivery',
                    'source_message_id', 'source_kind', 'minimum_delivery', 'confirm_official_model',
                    'authorized_to_execute'}
            receipt, message = e.get('previous_summary_receipt'), e.get('source_message_id')
            if (phase != 'primary_assigned' or set(e) != keys
                    or message in delivery_messages or not _digest(receipt) or not _digest(message)
                    or not _digest(e.get('job_id')) or e['project'] != first['project']
                    or e['review_version'] != rows[0]['decision']['subject'][1]
                    or not isinstance(e['chain_id'], str) or len(e['chain_id']) != 32
                    or type(e['round_number']) is not int or e['round_number'] != 1
                    or e['job_id'] != seal([e['project'], e['review_version'], e['chain_id'], 1])
                    or not isinstance(e['owner'], str) or not e['owner'].strip()
                    or e['original_question'] != first['question']
                    or e['stage_minimum_delivery'] != first_reply['minimum_delivery']
                    or e['source_kind'] not in ('authenticated_owner_intent', 'manual_developer_transcription')
                    or not isinstance(e['minimum_delivery'], str) or not e['minimum_delivery'].strip()
                    or len(e['minimum_delivery']) > 2000 or e['confirm_official_model'] is not True
                    or e['authorized_to_execute'] is not False):
                raise ValueError('invalid or repeated user delivery intent')
            delivery_messages.add(message)
            continue
        if e['op'] == 'method_capability_reassessment':
            from . import team_method_capability_reassessment
            team_method_capability_reassessment.validate_event(
                e, rows[0]['event']['project'], rows[0]['decision']['subject'][1])
            receipt = e['previous_summary_receipt']
            predecessor = e.get('previous_announcement_binding')
            prior = method_announcements.get(predecessor)
            if (phase != 'primary_assigned'
                    or (receipt in reassessed_method_capabilities
                        and reassessed_method_capabilities[receipt] != predecessor)
                    or (predecessor is not None and (prior is None
                        or predecessor in superseded_method_announcements))):
                raise ValueError('invalid method capability reassessment')
            if prior is not None:
                if (any(e[key] != prior[key] for key in (
                        'project', 'review_version', 'job_id', 'chain_id', 'method_task_id',
                        'method_work_id', 'previous_catalogue_ref', 'previous_catalogue_hash'))
                        or any(e['release'][key] != prior['release'][key]
                               for key in ('operation', 'operator_version'))
                        or e['release'] == prior['release']):
                    raise ValueError('invalid method capability description upgrade')
                superseded_method_announcements.add(predecessor)
            reassessed_method_capabilities[receipt] = row['binding']
            method_announcements[row['binding']] = e
            continue
        if e['op'] == 'context_reassessment':
            receipt = e.get('previous_summary_receipt')
            keys = {'op', 'project', 'review_version', 'previous_summary_receipt', 'clarification_bindings',
                    'source_producer', 'paid_wire', 'reason', 'authorized_to_execute'}
            producer = e.get('source_producer', {})
            refs = e.get('clarification_bindings')
            if (phase != 'primary_assigned' or set(e) != keys or receipt in reassessed_contexts
                    or e['project'] != rows[0]['event']['project']
                    or e['review_version'] != rows[0]['decision']['subject'][1]
                    or not _digest(receipt) or not isinstance(refs, list) or not refs
                    or any(not _digest(ref) for ref in refs) or len(set(refs)) != len(refs)
                    or not isinstance(producer, dict) or set(producer) != {'slot', 'ticket', 'wire_hash'}
                    or producer['slot'] != 'owner_work' or not _digest(producer['ticket']) or not _digest(producer['wire_hash'])
                    or not isinstance(e.get('paid_wire'), list) or len(e['paid_wire']) != 2
                    or any(not isinstance(message, dict) or set(message) != {'role', 'content'}
                           or not isinstance(message['content'], str) for message in e['paid_wire'])
                    or [message['role'] for message in e['paid_wire']] != ['system', 'user']
                    or producer['wire_hash'] != seal(e['paid_wire'])
                    or e.get('reason') != 'confirmed_intent_omitted_from_paid_projection'
                    or e.get('authorized_to_execute') is not False):
                raise ValueError('invalid or repeated context reassessment')
            reassessed_contexts.add(receipt)
            continue
        if e['op'] == 'platform_capability_reassessment':
            from . import team_platform_capability_reassessment as capability
            if phase != 'primary_assigned':
                raise ValueError('platform capability requires published main tasks')
            capability.validate_event(e,rows[0]['event']['project'],rows[0]['decision']['subject'][1])
            earlier=[item for item in rows if item['binding']!=row['binding'] and item['event']['op']==e['op']
                     and item['event']['previous_summary_receipt']==e['previous_summary_receipt']
                     and capability.library_capabilities(item['event']['manifest'])==capability.library_capabilities(e['manifest'])]
            if earlier:raise ValueError('repeated platform capability reassessment')
            continue
        if e['op'] == 'user_clarification':
            binding = e['clarification_binding']
            if (phase != 'primary_assigned' or set(e) != {'op', 'clarification_binding'}
                    or not isinstance(binding, str) or len(binding) != 64 or binding in clarifications):
                raise ValueError('invalid or repeated user clarification')
            clarifications.add(binding)
            continue
        if e['op'] == 'internal_review_evidence':
            binding = e['review_binding']
            if (phase != 'primary_assigned' or set(e) != {'op', 'chain_id', 'summary_receipt', 'review_binding'}
                    or not all(isinstance(e[key], str) and e[key] for key in ('chain_id', 'summary_receipt', 'review_binding'))
                    or len(binding) != 64 or binding in review_evidence):
                raise ValueError('invalid or repeated internal review evidence')
            review_evidence.add(binding)
            continue
        if e['op']=='primary_publication':
            version=rows[0]['decision']['subject'][1]
            origin=dict(stage='lead',request_binding=first['lead_request_binding'])
            from .team_rejection import _producer
            if (phase!='preparing' or primary_publication is not None
                    or e['prepare_binding']!=rows[0]['binding']
                    or e['owner_work_id']!=seal([first['project'],version,origin])
                    or any(not isinstance(e[key],str) or len(e[key])!=64 for key in
                           ('workspace_binding','owner_step_binding','owner_result_binding','input_scope_fingerprint'))):
                raise ValueError('primary publication has no unique actual lead preparation')
            _producer(e['producer'],'owner_work',seal(['precompute_owner_step',first['project'],version,e['owner_work_id'],e['owner_step_binding']]))
            material_fields = {}
            if 'task_material_protocol' in e:
                from .team_work_assignment import TASK_MATERIAL_PROTOCOL
                if (e['task_material_protocol']!=TASK_MATERIAL_PROTOCOL
                        or set(e.get('input_scope',{}))!={'materials','source_versions','input_origins'}
                        or seal(e['input_scope'])!=e['input_scope_fingerprint']):
                    raise ValueError('primary publication changed its frozen material source')
                material_fields = dict(task_material_protocol=TASK_MATERIAL_PROTOCOL,
                    input_scope=deepcopy(e['input_scope']),scope_application=row['binding'])
            reply=parse_first_reply(e['first_reply'])
            if any(task['kind']=='primary' for task in jobs.values()) or len({a['task_id'] for a in reply['assignments']})!=len(reply['assignments']):
                raise ValueError('primary publication duplicates an actual task')
            for assignment in reply['assignments']:
                if assignment['task_id'] in jobs or assignment['role'] not in TARGET:
                    raise ValueError('primary publication conflicts with a registered helper or role')
                jobs[assignment['task_id']]=dict(assignment,kind='primary',state='waiting',parent_origin=None,
                    peer_requests={},peer_replies={},peer_messages={},predecessor_task_id=None,creator=None,
                    creator_application=None,successor_spec=None,**material_fields)
                task_order.append(assignment['task_id'])
            first_reply=reply
            phase='primary_assigned'
            primary_publication=row
            continue
        if e['op'] == 'work_reviewed':
            required = {'op','review_binding','owner_work_id','owner_step_binding','owner_result_binding','producer','items'}
            if set(e) != required or not e['review_binding'] or not e['items']:
                raise ValueError('work review scheduling effect requires its actual owner review')
            for choice in e['items']:
                reviewed = jobs.get(choice['task_id'])
                if (reviewed is None or reviewed.get('work_id') != choice['work_id'] or reviewed['role'] != choice['role']
                        or choice['outcome'] not in ('adopt','maintain','unresolved')
                        or reviewed['state'] != 'returned' and choice['outcome'] != 'unresolved'):
                    raise ValueError('work review effect differs from its exact submission')
                if choice['work_id'] is not None:
                    reviewed.setdefault('work_reviews', {})[choice['work_id']] = dict(binding=row['binding'],
                        review_binding=e['review_binding'],outcome=choice['outcome'])
            continue
        if e['op'] == 'task_review_coordination':
            from . import team_task_review
            team_task_review.replay_decision(jobs, task_order, e, row)
            continue
        if e['op'] in ('owner_work_assigned', 'owner_tasks_assigned'):
            from . import team_work_assignment
            team_work_assignment.replay(jobs, task_order, e, row, rows[0]['decision']['subject'][1])
            continue
        if e["op"] == "add_assistance":
            if e["task_id"] in jobs:
                raise ValueError("duplicate assistance task")
            jobs[e["task_id"]] = dict(e["assignment"], state="waiting", peer_requests={}, peer_replies={}, peer_messages={},
                                     predecessor_task_id=None, creator=None, creator_application=None, successor_spec=None)
            origin = e['assignment']['parent_origin']
            if origin['kind']=='owner_stage':
                if e['assignment']['parent_task_id'] is not None:
                    raise ValueError('owner assistance cannot have a fictitious parent task')
                task_order.append(e['task_id'])
                continue
            if origin['kind']!='task' or origin['task_id']!=e['assignment']['parent_task_id']:
                raise ValueError('assistance has no explicit actual parent origin')
            parent_id = e['assignment']['parent_task_id']
            root = parent_id
            while jobs[root]['kind'] == 'assistance' and jobs[root]['parent_origin']['kind']=='task':
                root = jobs[root]['parent_task_id']
            position = task_order.index(root) + 1
            while position < len(task_order) and jobs[task_order[position]]['kind'] == 'assistance':
                position += 1
            task_order.insert(position, e['task_id'])
            continue
        job = jobs[e["task_id"]]
        if e["op"] == "dispatch":
            reconciliation = job.get('transport_reconciliation')
            previous = (next(record['event'] for record in rows[:index]
                             if record['binding'] == reconciliation['event']['dispatch_binding'])
                        if reconciliation else None)
            _apply_dispatch(job, e, reconciled_dispatch=previous)
        elif e['op'] == 'engineering_transport_reopen':
            from .engineering_transport_reconciliation import validate_event
            if job['state'] != 'dispatched':
                raise ValueError('technical continuation requires an outstanding role')
            validate_event(rows[:index], e)
            job.update(state='ready', transport_reconciliation=dict(binding=row['binding'], event=e))
        elif e["op"] == "recover":
            if job["state"] != "failed" or job.get("recovered") or job["binding"] != e["binding"]:
                raise ValueError("invalid recovery event")
            if "unreserved" in e and e["unreserved"] != _unreserved_transport_proof(rows[:index], job):
                raise ValueError("unreserved recovery differs from its exact failed dispatch")
            job.update(state="dispatched", recovered=True, error=None)
        elif e["op"] == "recover_failed_send":
            if (e["role"] != "method" or job["state"] != "failed" or not job.get("recovered")
                    or job.get("recovered_failed_send") or job["binding"] != e["binding"]
                    or not e["receipt"]):
                raise ValueError("invalid failed-send recovery event")
            job.update(state="dispatched", recovered_failed_send=True, error=None)
        elif e["op"] == "collect":
            job.update(state="failed" if e["error"] is not None else "returned",
                       work_id=e["work_id"], reply=e["reply"], error=e["error"])
            if e['error'] is None:
                if e['seen_peer_messages']!=_seen_peer_messages(rows,e['task_id'],job['binding']):
                    raise ValueError('collected message snapshot differs from its exact dispatched input')
                _mark_unseen_peer_messages(job,e['seen_peer_messages'])
        elif e['op'] == 'repair_success':
            if (job['kind'] != 'primary' or job['state'] != 'failed' or job['binding'] != e['binding']
                    or job['role'] != e['role'] or not e['repair_binding'] or not e['work_id']
                    or e['error'] is not None or not e['origin_ticket']):
                raise ValueError('primary repair success has no exact failed task')
            job.update(state='returned', work_id=e['work_id'], reply=e['reply'], error=None,
                       repair_binding=e['repair_binding'])
            _mark_unseen_peer_messages(job,_seen_peer_messages(rows,e['task_id'],job['binding']))
        elif e['op'] == 'assistance_repair_success':
            if (job['kind'] != 'assistance' or job['state'] != 'failed' or job['binding'] != e['binding']
                    or job['role'] != e['role'] or not e['repair_binding'] or not e['work_id']
                    or e['error'] is not None or job['request_id'] != e['request_id']
                    or job['parent_task_id'] != e['parent_task_id']):
                raise ValueError('assistance repair success has no exact failed helper')
            job.update(state='returned', work_id=e['work_id'], reply=e['reply'], error=None,
                       repair_binding=e['repair_binding'])
            _mark_unseen_peer_messages(job,_seen_peer_messages(rows,e['task_id'],job['binding']))
        elif e['op'] in ('task_replaced','stalled_stop','assistance_replaced','assistance_stopped') and (
                e.get('creator',e).get('effective_origin')=='owner_work'):
            _replay_stalled_owner(jobs,task_order,successor_signatures,e,row,rows[0]['decision']['subject'][1])
            origin=e.get('creator',e)
            stalled_reviews.append(dict(task_kind=e['task_kind'],source=origin['source'],effective_origin='owner_work',
                source_binding=origin['source_binding'],owner_result_binding=origin['owner_result_binding'],
                decision=e['decision'],producer=origin['producer'],application_binding=row['binding']))
        elif e['op'] == 'assistance_replaced':
            version = rows[0]['decision']['subject'][1]
            creator, decision = e['creator'], e['decision']
            from .team_rejection import _producer
            if (set(creator) != {'source','claim_binding','repair_binding','producer'}
                    or set(creator['source']) != {'stage','request_binding','terminal_result_binding','terminal_status'}
                    or e['task_kind'] != 'assistance' or creator['source']['stage'] not in ('assistance','task_action')
                    or creator['source']['terminal_status'] not in ('hold','no_progress')):
                raise ValueError('assistance successor creator has no exact terminal helper source')
            repair = creator['repair_binding']
            if repair is not None and (not isinstance(repair,str) or len(repair)!=64 or repair==creator['claim_binding']):
                raise ValueError('assistance successor creator has an invalid repair identity')
            expected_ticket = (seal(['precompute_team_stalled_review',e['project'],version,creator['source'],creator['claim_binding']])
                if repair is None else seal(['precompute_team_repair',e['project'],version,'stalled_review',creator['claim_binding'],repair]))
            _producer(creator['producer'],'review_stalled' if repair is None else 'repair_stalled_review',expected_ticket)
            new_id = assistance_successor_identity(version, e['task_id'], creator['claim_binding'], creator['repair_binding'], decision)
            assignment, scope = _assistance_replacement_plan(jobs, e['task_id'], new_id, decision, e['peer_share_scope'])
            signature = _successor_signature(jobs, decision, e['source_versions'])
            ancestor = e['task_id']
            while ancestor is not None:
                if successor_signatures.get(ancestor) == signature:
                    raise ValueError('assistance replacement repeats an unchanged task contract in this lineage')
                ancestor = jobs[ancestor]['predecessor_task_id']
            failure = next((message for message in jobs[e['parent_task_id']]['peer_messages'].get(e['request_id'],[])
                            if message['op']=='peer_failure' and message['message_id']==e['failure_message_id']),None)
            if (job['binding'] != e['binding'] or e['assignment'] != assignment or scope != e['assignee_scope']
                    or job['request_id'] != e['request_id'] or job['parent_task_id'] != e['parent_task_id']
                    or failure is None or failure['assistance_task_id']!=e['task_id']
                    or job['kind'] != e['task_kind'] or new_id in jobs
                    or creator['source']['request_binding'] != seal(['precompute_team_task', e['project'], version, e['task_id'], e['binding']])):
                raise ValueError('assistance replacement differs from its exact failed assignee and task contract')
            job.update(state='stopped', replaced_by=new_id)
            jobs[new_id] = dict(assignment, state='waiting', peer_requests={}, peer_replies={}, peer_messages={},
                predecessor_task_id=e['task_id'], creator=creator, creator_application=row['binding'], successor_spec=decision['new_task'])
            successor_signatures[new_id] = signature
            task_order.insert(task_order.index(e['task_id']) + 1, new_id)
            stalled_reviews.append(dict(task_kind=e['task_kind'], source=creator['source'], claim_binding=creator['claim_binding'],
                repair_binding=creator['repair_binding'], decision=decision, producer=creator['producer'], application_binding=row['binding']))
        elif e['op'] == 'assistance_stopped':
            version = rows[0]['decision']['subject'][1]
            from .team_rejection import _producer
            source, repair = e['source'], e['repair_binding']
            expected_ticket = (seal(['precompute_team_stalled_review', e['project'], version, source, e['claim_binding']])
                               if repair is None else seal(['precompute_team_repair', e['project'], version,
                                   'stalled_review', e['claim_binding'], repair]))
            _producer(e['producer'], 'review_stalled' if repair is None else 'repair_stalled_review', expected_ticket)
            failure = next((message for message in jobs[e['parent_task_id']]['peer_messages'].get(e['request_id'], [])
                            if message['op'] == 'peer_failure' and message['message_id'] == e['failure_message_id']), None)
            if (job['kind'] != 'assistance' or job['state'] != 'failed' or job['binding'] != e['binding']
                    or job['request_id'] != e['request_id'] or job['parent_task_id'] != e['parent_task_id']
                    or e['task_kind'] != 'assistance' or source['stage'] not in ('assistance','task_action')
                    or source['terminal_status'] not in ('hold', 'no_progress')
                    or source['request_binding'] != seal(['precompute_team_task', e['project'], version, e['task_id'], e['binding']])
                    or e['decision']['action'] != 'stop_affected' or e['decision']['affected_task_ids'] != [e['task_id']]
                    or failure is None or failure['assistance_task_id'] != e['task_id']):
                raise ValueError('assistance stop differs from its exact failed helper and published failure')
            job['state'] = 'stopped'
            stalled_reviews.append(dict(e, application_binding=row['binding']))
        elif e['op'] == 'task_replaced':
            version = rows[0]['decision']['subject'][1]
            creator, decision = e['creator'], e['decision']
            from .team_rejection import _producer
            if (set(creator) != {'source', 'claim_binding', 'repair_binding', 'producer'}
                    or set(creator['source']) != {'stage', 'request_binding', 'terminal_result_binding', 'terminal_status'}
                    or e['task_kind'] != 'primary' or creator['source']['stage'] not in ('primary','task_action','method_format')
                    or creator['source']['terminal_status'] not in ('hold', 'no_progress')):
                raise ValueError('successor creator has no exact terminal primary source')
            repair = creator['repair_binding']
            if repair is not None and (not isinstance(repair, str) or len(repair) != 64 or repair == creator['claim_binding']):
                raise ValueError('successor creator has an invalid repair identity')
            expected_ticket = (seal(['precompute_team_stalled_review', e['project'], version, creator['source'], creator['claim_binding']])
                               if repair is None else seal(['precompute_team_repair', e['project'], version,
                                   'stalled_review', creator['claim_binding'], repair]))
            _producer(creator['producer'], 'review_stalled' if repair is None else 'repair_stalled_review', expected_ticket)
            new_id = successor_identity(version, e['task_id'], creator['claim_binding'], creator['repair_binding'], decision)
            assignment, redirects = _replacement_plan(jobs, task_order, e['task_id'], new_id, decision, e['source_versions'])
            signature = _successor_signature(jobs, decision, e['source_versions'])
            ancestor = e['task_id']
            while ancestor is not None:
                if successor_signatures.get(ancestor) == signature:
                    raise ValueError('replacement repeats an unchanged task contract in this lineage')
                ancestor = jobs[ancestor]['predecessor_task_id']
            if (job['binding'] != e['binding'] or e['assignment'] != assignment or e['redirects'] != redirects
                    or new_id in jobs or not e['item_binding']
                    or creator['source']['request_binding'] != seal(['precompute_team_task', e['project'], version, e['task_id'], e['binding']])):
                raise ValueError('task replacement differs from its exact source, assignment or dependency graph')
            job.update(state='stopped', replaced_by=new_id)
            successor_signatures[new_id] = signature
            jobs[new_id] = dict(assignment, kind='primary', state='waiting', peer_requests={}, peer_replies={}, peer_messages={},parent_origin=None,
                predecessor_task_id=e['task_id'], creator=creator, creator_application=row['binding'], successor_spec=decision['new_task'])
            task_order.insert(task_order.index(e['task_id']) + 1, new_id)
            for redirect in redirects:
                jobs[redirect['task_id']].update(depends_on=redirect['depends_on'], refs=redirect['refs'])
            stalled_reviews.append(dict(task_kind=e['task_kind'], source=creator['source'], claim_binding=creator['claim_binding'],
                repair_binding=creator['repair_binding'], decision=decision, producer=creator['producer'], application_binding=row['binding']))
        elif e['op'] == 'stalled_stop':
            source, decision, affected = e['source'], e['decision'], e['affected_task_ids']
            allowed = _stalled_targets(jobs, task_order, e['task_id'])
            version = rows[0]['decision']['subject'][1]
            repair_binding = e['repair_binding']
            if repair_binding is not None and (not isinstance(repair_binding, str) or len(repair_binding) != 64
                                               or repair_binding == e['claim_binding']):
                raise ValueError('stalled stop has an invalid effective repair identity')
            from .team_rejection import _producer
            expected_ticket = (seal(['precompute_team_stalled_review', e['project'], version, source, e['claim_binding']])
                               if repair_binding is None else seal(['precompute_team_repair', e['project'], version,
                                   'stalled_review', e['claim_binding'], repair_binding]))
            _producer(e['producer'], 'review_stalled' if repair_binding is None else 'repair_stalled_review', expected_ticket)
            if (set(source) != {'stage', 'request_binding', 'terminal_result_binding', 'terminal_status'}
                    or e['task_kind'] != 'primary' or source['stage'] not in ('primary','task_action','method_format')
                    or source['terminal_status'] not in ('hold', 'no_progress')
                    or source['request_binding'] != seal(['precompute_team_task', e['project'], version, e['task_id'], e['binding']])
                    or job['binding'] != e['binding'] or decision['action'] != 'stop_affected'
                    or not isinstance(decision['reason'], str) or not decision['reason'].strip()
                    or decision['affected_task_ids'] != affected or len(affected) != len(set(affected))
                    or e['task_id'] not in affected or set(affected) - set(allowed)
                    or not e['claim_binding'] or any(item['claim_binding'] == e['claim_binding'] for item in stalled_reviews)):
                raise ValueError('stalled stop differs from its exact failed branch and lead decision')
            for task_id in affected:
                jobs[task_id]['state'] = 'stopped'
            stalled_reviews.append(dict(e, application_binding=row['binding']))
        elif e['op'] == 'action_repair_begin':
            receipt = e['action_receipt']
            if receipt.get('origin_stage') is not None and (
                    receipt['origin_stage'] not in ('primary', 'assistance')
                    or receipt['origin_stage'] != job['kind']
                    or receipt['action_kind'] != 'task_progress'):
                raise ValueError('task continuation has no exact original author progress')
            if (job['state'] != 'failed' or job['binding'] != e['binding'] or job['role'] != e['role']
                    or receipt['task_id'] != e['task_id'] or receipt['origin_request_binding'] != e['binding']
                    or receipt['action_kind'] not in ('task_progress', 'ask_role', 'coordination_request') or not receipt['repair_binding']):
                raise ValueError('action repair has no exact failed original step')
            job.update(state='dispatched', error=None, reply=None, pending_action_receipt=receipt)
        elif e['op'] == 'coordination_request':
            from .team_coordination import CoordinationRequest
            request = CoordinationRequest.model_validate(e['request']).model_dump()
            version = rows[0]['decision']['subject'][1]
            if (job['state'] != 'dispatched' or job['binding'] != e['binding']
                    or e['case_id'] != seal([version, e['task_id'], e['binding'], request])
                    or set(request['related_task_ids']) - jobs.keys() or e['case_id'] in coordinations):
                raise ValueError('invalid original coordination request')
            if (e['action_receipt'] != job.get('pending_action_receipt')
                    or e['action_receipt'] is not None and e['action_receipt']['action_kind'] != 'coordination_request'):
                raise ValueError('coordination request differs from its actual repaired action receipt')
            coordinations[e['case_id']] = dict(request=e, decision=None)
            job.update(state='awaiting_coordination', coordination_case=e['case_id'])
            job.pop('pending_action_receipt', None)
        elif e['op'] in ('coordination_decision', 'coordination_rejected', 'coordination_repair_decision','coordination_continuation_decision','coordination_owner_decision'):
            from .team_coordination import apply_decision
            case = coordinations.get(e['case_id'])
            repair = e['op'] == 'coordination_repair_decision'
            continuation = e['op']=='coordination_continuation_decision'
            initial_owner = e['op']=='coordination_owner_decision'
            if (case is None or case['decision'] is not None
                    or (not repair and not continuation and case.get('rejected'))
                    or (repair and (not case.get('rejected') or not e.get('repair_binding')
                        or case['rejected']['claim_binding'] != e['claim_binding']))
                    or (continuation and (not case.get('rejected') or e['effective_origin']!='owner_continuation'
                        or case['rejected']['claim_binding']!=e['claim_binding']
                        or any(not e[key] for key in ('owner_work_id','owner_step_binding','continuation_binding',
                            'business_request_binding','input_scope_fingerprint','producer'))))
                    or (initial_owner and (case.get('rejected') or e['effective_origin'] != 'owner_work'
                        or any(not e[key] for key in ('owner_work_id','owner_step_binding','continuation_binding',
                            'business_request_binding','input_scope_fingerprint','producer'))))
                    or case['request']['task_id'] != e['task_id']
                    or (e['op'] != 'coordination_rejected' and (job['state'] != 'awaiting_coordination'
                        or job.get('coordination_case') != e['case_id']))
                    or not isinstance(e.get('claim_binding'),str) or len(e['claim_binding'])!=64
                    or any(char not in '0123456789abcdef' for char in e['claim_binding'])):
                raise ValueError('coordination decision has no pending original request')
            if e['op'] == 'coordination_rejected':
                case['rejected'] = e
            else:
                apply_decision(jobs, task_order, case['request'], e['decision'])
                case['decision'] = e
        elif e["op"] == "checkpoint":
            if job["state"] != "dispatched" or job["binding"] != e["binding"]:
                raise ValueError("checkpoint does not match the dispatched step")
            if e['action_receipt'] != job.get('pending_action_receipt'):
                raise ValueError('checkpoint differs from its actual repaired action receipt')
            condition = progress_model(e.get('progress_protocol'),specialist=True).model_validate(e['progress']).wait_for
            expected_basis = None
            if isinstance(condition, TaskPeerWait):
                if condition.request_id not in job["peer_requests"]:
                    raise ValueError("peer wait has no request in this task")
                expected_basis = dict(request_id=condition.request_id,
                    reply_binding=_seen_message(rows, e['task_id'], e['binding'], condition.request_id))
            elif isinstance(condition, TaskPrototypeWait):
                expected_basis = _prototype_wait_basis(condition, e['source_scope'])
            if e.get("wait_basis") != expected_basis:
                raise ValueError("peer wait basis differs from its checkpoint receipt")
            job.update(state="ready" if e["progress"]["next_action"] == "continue" else "waiting_input",
                       progress_binding=e["progress_binding"], progress=e["progress"],
                       source_scope=e["source_scope"])
            job.update(wait_basis=e.get("wait_basis"), waiting_peer=None)
            job.pop('pending_action_receipt', None)
        elif e["op"] == "ask_role":
            if job["binding"] != e["binding"] or job["state"] not in ("dispatched", "ready"):
                raise ValueError("peer request does not match the current task step")
            expected_receipt = job.get('pending_action_receipt')
            if e['continuation'] is not None:
                checkpoint = next((row['event'] for row in rows if row['event']['op'] == 'checkpoint'
                                   and row['event']['task_id'] == e['task_id'] and row['event']['binding'] == e['binding']), None)
                if checkpoint is None or checkpoint['progress'] != e['continuation']:
                    raise ValueError('peer continuation has no exact checkpoint')
                expected_receipt = checkpoint['action_receipt']
            if (e['action_receipt'] != expected_receipt
                    or e['action_receipt'] is not None and e['action_receipt']['action_kind'] != 'ask_role'):
                raise ValueError('peer request differs from its repaired action receipt')
            job["peer_requests"][e["request_id"]] = e
            job.update(state="ready" if e["continuation"] is not None else "waiting_input",
                       waiting_peer=e["request_id"] if e["continuation"] is None else None)
            job.pop('pending_action_receipt', None)
        elif e["op"] in ("peer_reply", "peer_failure", 'peer_repair_reply', 'peer_disposition', 'peer_reassignment'):
            if e["request_id"] not in job["peer_requests"]:
                raise ValueError("peer reply has no request in this task")
            messages = job['peer_messages'].setdefault(e['request_id'], [])
            if e['op'] == 'peer_reassignment':
                replacement = next((item['event'] for item in rows if item['binding']==e['replacement_binding']), None)
                if (replacement is None or replacement['op']!='assistance_replaced'
                        or replacement['task_id']!=e['old_helper_task_id'] or replacement['assignment']['task_id']!=e['new_helper_task_id']
                        or replacement['request_id']!=e['request_id'] or replacement['parent_task_id']!=e['task_id']
                        or replacement['creator']!=_stalled_origin_fields(e)
                        or replacement['decision']!=e['decision'] or e['reply'] is not None or e['ref'] is not None
                        or e['work_id'] is not None or e.get('effective_origin')!='owner_work' and e['source_binding'] is not None):
                    raise ValueError('peer reassignment has no exact actual owner replacement')
            if e['op'] == 'peer_disposition':
                stop = next((item['event'] for item in rows if item['binding'] == e['stop_binding']), None)
                if (stop is None or stop['op'] != 'assistance_stopped' or e['parent_task_id'] != e['task_id']
                        or stop['task_id'] != e['helper_task_id'] or stop['request_id'] != e['request_id']
                        or e['ref'] is not None or e.get('effective_origin')!='owner_work' and e['source_binding'] is not None or e['work_id'] is not None or e['reply'] is not None
                        or _stalled_origin_fields(stop)!=_stalled_origin_fields(e)
                        or any(stop[key] != e[key] for key in ('decision','failure_message_id','parent_task_id'))
                        or not any(message['op'] == 'peer_failure' and message['message_id'] == e['failure_message_id'] for message in messages)):
                    raise ValueError('peer disposition has no exact original helper stop and failure')
            if (not e['message_id'] or any(item['message_id'] == e['message_id'] for item in messages)
                    or (e['op'] == 'peer_repair_reply' and not any(item['op'] == 'peer_failure'
                        and item['message_id'] == e['repair_of_failure'] for item in messages))):
                raise ValueError('peer message has no unique original receipt or failure')
            messages.append(e)
            job["peer_replies"][e["request_id"]] = e
            if e['op'] in ('peer_reply', 'peer_failure', 'peer_repair_reply', 'peer_disposition', 'peer_reassignment') and job['state'] == 'returned':
                job.setdefault('peer_review_pending', {})[e['request_id']] = e['message_id']
            if job["state"] == "waiting_input" and job.get("waiting_peer") == e["request_id"]:
                job.update(state="ready", waiting_peer=None)
        elif e["op"] == "wake":
            if job["state"] != "waiting_input" or job["progress_binding"] != e["progress_binding"]:
                raise ValueError("wake does not match the waiting progress")
            condition = job["progress"]["wait_for"]
            if e["wait_for"] != condition or e["role"] != job["role"]:
                raise ValueError("wake condition differs from the waiting task")
            if condition["kind"] == "peer":
                request_id = condition["request_id"]
                reply = job["peer_replies"].get(request_id)
                if reply is None or request_id not in job["peer_requests"]:
                    raise ValueError("peer wake has no recorded reply")
                expected = dict(request_id=request_id, peer_reply_binding=reply['message_id'],
                                peer_source_binding=reply.get("source_binding"), peer_work_id=reply.get("work_id"))
                if any(e.get(key) != value for key, value in expected.items()):
                    raise ValueError("peer wake receipt differs from the recorded reply")
                if job["wait_basis"]["reply_binding"] == expected["peer_reply_binding"]:
                    raise ValueError("peer wake repeats the already seen message")
            elif {"peer_reply_binding", "peer_source_binding", "peer_work_id", "request_id"} & e.keys():
                raise ValueError("due wake cannot carry a peer receipt")
            expected_capability = (dict(operation=condition['operation'], version=condition['version'])
                                   if condition['kind'] == 'prototype_capability' else None)
            if e.get('prototype_capability') != expected_capability:
                raise ValueError('wake does not match the requested synthetic operation')
            job.update(state="ready", wake_binding=row["binding"])
            if expected_capability:
                job['wake_receipt'] = dict(kind='prototype_capability', **expected_capability,
                                           catalogue_ref=condition['catalogue_ref'], scope='synthetic_only')
            if "peer_reply_binding" in e:
                job["wake_receipt"] = {key: e[key] for key in
                    ("peer_reply_binding", "peer_source_binding", "peer_work_id", "request_id")}
        elif e["op"] == "feedback":
            feedback.append(e)
            if e["action"] in ("correct", "continue", "redispatch"):
                progress = {key: job[key] for key in ("progress_binding", "progress", "wake_binding", "kind",
                            "parent_task_id", "parent_origin", "request_id", "peer_requests", "peer_replies", 'peer_messages', 'peer_review_pending', "waiting_peer",
                            "wait_basis", "wake_receipt", "source_scope", 'predecessor_task_id', 'creator', 'creator_application', 'successor_spec',
                            'input_scope','scope_application','supplement_revision') if key in job}
                if 'task_material_protocol' in job:
                    progress.update({key:job[key] for key in ('task_material_protocol', 'owner_assignment',
                        'owner_assignment_signature') if key in job})
                job.clear()
                job.update(e["assignment"], state="waiting", revision=row["binding"],
                           revision_sources=e["source_binding"], **progress)
            else:
                job["review_pending"] = True
                for key in ("revision", "revision_sources", "feedback_review"):
                    job.pop(key, None)
        elif e['op'] == 'supplement_hold_recorded':
            if (set(e) != {'op','task_id','source_binding','owner_result_binding'}
                    or job['state'] != 'returned' or not e['source_binding'] or not e['owner_result_binding']):
                raise ValueError('supplement hold marker requires its actual returned task')
        elif e['op'] in ('supplement_revision_requested', 'supplement_maintained'):
            if (job['kind'] != 'primary' or job['state'] != 'returned'
                    or job.get('work_id') != e['prior_work']
                    or not e['source_binding'] or not e['owner_result_binding']
                    or e['decision']['action'] != ('request_revision' if e['op'] == 'supplement_revision_requested' else 'maintain')):
                raise ValueError('supplement decision does not match its actual original work')
            if e['op'] == 'supplement_revision_requested':
                job['supplement_revision'] = dict(binding=row['binding'], source_binding=e['source_binding'],
                    owner_result_binding=e['owner_result_binding'], prior_work=e['prior_work'],
                    previous_summary_receipt=e['previous_summary_receipt'], decision=e['decision'])
                job.update(state='waiting', work_id=None, reply=None, error=None, refs=list(e['decision']['refs']))
                for key in ('binding', 'repair_binding'):
                    job.pop(key, None)
        elif e['op'] == 'peer_revision_requested':
            source = e['source']
            initial = e['phase']=='initial' and e['new_work_id'] is None and job.get('work_id')==source['old_work_id'] and job.get('binding')==source['request_binding']
            targeted = (e['phase']=='targeted' and e['new_work_id'] is not None and job.get('work_id')==e['new_work_id']
                        and _matches_peer_revision_source(job,e)
                        and not job['peer_revision'].get('accepted_binding'))
            if (not (initial or targeted) or job['state']!='returned' or job['task_id']!=source['task_id']
                    or e['decision']['action']!='request_revision'
                    or not e['workspace_binding'] or not _peer_origin_fields(e)):
                raise ValueError('peer revision does not match its exact submitted task and owner request')
            job['peer_revision'] = dict(binding=row['binding'],source=source,**_peer_origin_fields(e),
                producer=e['producer'],decision=e['decision'],workspace_binding=e['workspace_binding'],
                reopen=e['reopen'],revision_binding=e['revision_binding'])
            job.update(state='waiting',work_id=None,reply=None,error=None,refs=list(e['decision']['refs']))
            job.pop('binding',None)
            job.pop('repair_binding',None)
        elif e['op'] in ('peer_updates_maintained','peer_revision_accepted'):
            source = e['source']
            if (source['task_id']!=e['task_id'] or job['state']!='returned' or e['workspace_binding'] is not None
                    or not _peer_origin_fields(e)):
                raise ValueError('peer acknowledgement has no exact submitted task')
            if e['op']=='peer_updates_maintained':
                if (e['phase']!='initial' or e['decision']['action']!='maintain' or e['new_work_id'] is not None
                        or job['work_id']!=source['old_work_id'] or job['binding']!=source['request_binding']):
                    raise ValueError('peer maintenance does not match its old work')
            else:
                revision = job.get('peer_revision')
                if (e['phase']!='targeted' or e['decision']['action']!='accept_revision' or revision is None
                        or not _matches_peer_revision_source(job,e) or job['work_id']!=e['new_work_id']
                        or e['new_work_id']==source['old_work_id'] or revision.get('accepted_binding')):
                    raise ValueError('peer acceptance does not match its actual new revision work')
                revision['accepted_binding'] = row['binding']
            for update in source['updates']:
                if job.get('peer_review_pending',{}).get(update['request_id'])==update['message_id']:
                    del job['peer_review_pending'][update['request_id']]
        elif e["op"] == "feedback_review":
            job["feedback_review"] = e
        elif e["op"] == "feedback_stop":
            job["feedback_stop"] = e
        else:
            raise ValueError("invalid dispatch event")
    for r in TopologicalSorter({r: a["depends_on"] for r, a in jobs.items()}).static_order():
        a = jobs[r]
        if a["state"] == "waiting":
            deps = []
            for k in a["depends_on"]:
                parent = jobs[k]
                deps.append(dependency_status(a, parent, k))
            if any(s in ("failed", "blocked", "stopped") for s in deps):
                a["state"] = "blocked"
            elif all(s == "returned" for s in deps):
                a["state"] = "ready"
    done = all(a["state"] in ("failed", "returned", "blocked", "stopped") for a in jobs.values())
    pending = any(a.get("review_pending") or (a.get("revision") and
                  a.get("feedback_review", {}).get("outcome") != "resolved") for a in jobs.values())
    terminal = "awaiting_feedback" if pending else "feedback_reviewed" if feedback else "awaiting_summary"
    return dict(state='awaiting_lead' if phase=='preparing' else terminal if done else "dispatching",
                tasks=jobs, head=rows[-1]["binding"],
                phase=phase,first_reply=first_reply,primary_publication=primary_publication,
                prepare_binding=rows[0]['binding'],question=first['question'],notebook=first["notebook"],
                coordinations=coordinations, task_order=task_order, stalled_reviews=stalled_reviews,
                **({"feedback": feedback} if feedback else {}), authorized_to_execute=False)


def status(db, project):
    return _current(db, project)['state']


def record_user_clarification(db, version, clarification_binding):
    """Attach a verified user clarification without rewriting any role work."""
    from . import team_dispatch_summary, team_user_clarification

    with _write(db):
        rows = _history(db, version)
        event = dict(op='user_clarification', clarification_binding=clarification_binding)
        existing = next((row for row in rows if row['event'] == event), None)
        if existing:
            return existing['binding']
        record = team_user_clarification.evidence(db, rows[0]['event']['project'], version, clarification_binding)
        saved = team_dispatch_summary._saved(db, version)
        if (saved is None or saved['binding'] != record['summary_receipt']
                or _state(rows)['state'] != 'awaiting_summary'):
            raise ValueError('clarification requires its current completed summary')
        _append(db, version, rows, event)
        return _history(db, version)[-1]['binding']


def peer_update_message_scope(db,version,task_id,message):
    """Bind one safe peer business message to its actual local source scope."""
    from . import team_consultation as consultation

    state = status(db,version)
    job = state['tasks'][task_id]
    if message not in job['peer_messages'].get(message['request_id'],[]):
        raise ValueError('peer update is not an actual message of this task')
    request_id = message['request_id']
    if message['op'] in ('peer_reply','peer_repair_reply'):
        request = consultation.view(db,version,request_id)
        answer = request['answer'] if request else None
        if (answer is None or answer['message_id']!=message['message_id']
                or answer['task_id']!=message['assistance_task_id'] or answer['work_id']!=message['work_id']
                or answer['reply']!=message['reply']):
            raise ValueError('peer update differs from its actual answering work')
        return consultation.answer_scope(db,version,request_id)
    if message['op']=='peer_failure':
        request = consultation.view(db,version,request_id)
        failure = next((item for item in request['messages'] if item['op']=='failure' and item['message_id']==message['message_id']),None) if request else None
        if failure is None or failure['task_id']!=message['assistance_task_id']:
            raise ValueError('peer update failure has no exact assignee message')
        consultation.require_failure(db,version,request_id,failure['task_id'],failure['binding'])
        sent = next((row['event'] for row in _history(db,version) if row['event']['op']=='dispatch'
                     and row['event']['task_id']==failure['task_id'] and row['event']['request']['binding']==failure['binding']),None)
        if sent is None:
            raise ValueError('peer update failure has no exact sent request')
        materials,versions,_ = consultation.origin_scope(db,version,sent)
        return dict(materials=materials,source_versions=versions)
    if message['op']=='peer_disposition':
        actual = consultation.require_disposition(db,version,request_id,message['message_id'])
    elif message['op']=='peer_reassignment':
        actual = consultation.require_reassignment(db,version,request_id,message['message_id'])
    else:
        raise ValueError('unsupported peer update business message')
    if actual['parent_task_id']!=task_id:
        raise ValueError('peer update belongs to another parent task')
    return actual['source_scope']


def pending_peer_updates(db,version):
    rows = _history(db,version)
    state = _state(rows)
    notebook = ws.view(db,state['notebook'])
    acknowledgements = {}
    for row in rows:
        event = row['event']
        if event['op'] not in ('peer_updates_maintained','peer_revision_accepted'):
            continue
        _require_peer_update_row(db,version,row)
        reviewed_work = event['new_work_id'] if event['op']=='peer_revision_accepted' else event['source']['old_work_id']
        key = (event['task_id'],reviewed_work)
        acknowledgements.setdefault(key,set()).update((item['request_id'],item['message_id']) for item in event['source']['updates'])
    pending = []
    for task_id,job in state['tasks'].items():
        if job['state']!='returned':
            continue
        revision = job.get('peer_revision')
        if revision and not revision.get('accepted_binding'):
            pending.append(revision['source'])
            continue
        work = notebook['work'][job['work_id']]
        frozen = json.loads(work['packet']['assignment'])['peer_messages']
        seen = {(rid,message['message_id']) for rid,messages in frozen.items() for message in messages}
        seen |= acknowledgements.get((task_id,job['work_id']),set())
        updates = []
        for row in rows:
            event = row['event']
            if (event.get('task_id')==task_id and event['op'] in ('peer_reply','peer_failure','peer_repair_reply','peer_disposition','peer_reassignment')
                    and (event['request_id'],event['message_id']) not in seen):
                peer_update_message_scope(db,version,task_id,event)
                updates.append(dict(request_id=event['request_id'],message_id=event['message_id']))
        if updates:
            pending.append(dict(task_id=task_id,old_work_id=job['work_id'],request_binding=job['binding'],updates=updates))
    return pending


def _peer_origin_fields(value):
    if value.get('effective_origin')=='owner_work':
        if any(key in value for key in ('claim_binding','repair_binding')):
            raise ValueError('owner peer origin cannot impersonate an old claim')
        return {key:value[key] for key in ('effective_origin','source_binding','owner_result_binding')}
    return dict(claim_binding=value.get('claim_binding',value.get('packet',{}).get('binding')),repair_binding=value['repair_binding'])


def _require_peer_update_row(db,version,row,*,scope_memo=None,visiting=frozenset()):
    from . import team_peer_update_review as review

    event = row['event']
    scope_memo={} if scope_memo is None else scope_memo
    record = review.result_for_event(db,version,event,scope_memo=scope_memo,visiting=visiting)
    packet = record['packet']
    base = record['effective_base']
    if record.get('effective_origin')=='owner_work':
        review._require_owner_source(db,version,record['source_binding'],memo=scope_memo,visiting=visiting)
    else:
        review.require_claim(db,version,packet,current=False)
    if record.get('repair_binding') is not None:
        review.require_repair_base(db,version,base,current=False)
    elif record.get('effective_origin')!='owner_work' and base!=packet:
        raise ValueError('ordinary peer update application changed its frozen owner packet')
    actions = {'peer_updates_maintained':'maintain','peer_revision_requested':'request_revision','peer_revision_accepted':'accept_revision'}
    if (event['op'] not in actions or event['task_id']!=packet['source']['task_id']
            or event['source']!=packet['source'] or event['phase']!=packet['phase']
            or event['new_work_id']!=packet['new_work_id'] or event['decision']!=record['decision']
            or event['reopen']!=packet['reopen'] or event['revision_binding']!=packet['revision_binding']
            or _peer_origin_fields(event)!=_peer_origin_fields(record)
            or event['producer']!=record['producer'] or event['decision']['action']!=actions[event['op']]
            or record['application']!=dict(kind=event['op'],binding=row['binding'])):
        raise ValueError('peer update application differs from its exact accepted owner result')
    if event['op']=='peer_revision_requested':
        notebook = ws.view(db,_state(_history(db,version))['notebook'])
        entries = specialist_rounds.history(db,ws._subject(notebook['project']))
        entry = next((item for item in entries if item['binding']==event['workspace_binding']),None)
        expected = dict(op='peer_revision_requested',task_id=event['task_id'],target='task/'+event['task_id'],
            source=event['source'],**_peer_origin_fields(record),producer=event['producer'],
            reopen=packet['reopen'],revision_binding=packet['revision_binding'],
            decision=event['decision'],reviewed_work=base['old_work'] if packet['phase']=='initial' else base['new_work'],source_versions=base['source_versions'])
        if entry is None or entry['event']!=expected:
            raise ValueError('peer revision has no exact frozen workspace request')
    elif event['workspace_binding'] is not None:
        raise ValueError('peer acknowledgement cannot claim a new workspace request')
    if event['op']=='peer_revision_accepted':
        revision = review._require_revision_source(db,version,packet,packet['revision_binding'],scope_memo=scope_memo,visiting=visiting)
        state = _state(_history(db,version))
        work = ws.view(db,state['notebook'])['work'].get(event['new_work_id'])
        actual = json.loads(work['packet']['assignment'])['peer_revision'] if work else None
        if (actual is None or actual['binding']!=revision['binding'] or actual['source']!=revision['event']['source']
                or work['target']!='task/'+event['task_id']):
            raise ValueError('peer acknowledgement has no actual reviewed revision work')
    return row


def require_peer_revision(db,version,task_id,revision_binding):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_peer_revision(db,version,task_id,revision_binding,scope_memo={},visiting=frozenset())


def _require_peer_revision(db,version,task_id,revision_binding,*,scope_memo,visiting):
    rows = [row for row in _history(db,version) if row['binding']==revision_binding
            and row['event']['op']=='peer_revision_requested' and row['event']['task_id']==task_id]
    if len(rows)!=1:
        raise ValueError('peer revision has no unique actual owner request')
    return _require_peer_update_row(db,version,rows[0],scope_memo=scope_memo,visiting=visiting)


def require_peer_update_application(db,version,packet,decision,producer):
    from . import team_peer_update_review as review

    rows = [row for row in _history(db,version) if row['event']['op'] in
            ('peer_updates_maintained','peer_revision_requested','peer_revision_accepted')
            and row['event'].get('effective_origin')!='owner_work'
            and row['event']['claim_binding']==packet['binding']]
    if len(rows)!=1 or rows[0]['event']['decision']!=decision or rows[0]['event']['producer']!=producer:
        raise ValueError('peer update has no unique actual owner application')
    record = review.require_result(db,version,packet['source'],packet['binding'])
    if record['packet']!=packet:
        raise ValueError('peer update application differs from its complete frozen owner packet')
    return _require_peer_update_row(db,version,rows[0])


def _apply_peer_update(db,version,packet,decision,producer,action,operation):
    from . import team_peer_update_review as review
    from .team_dispatch_summary import _saved

    with _write(db):
        record = review.require_result(db,version,packet['source'],packet['binding'])
        if record['packet']!=packet or record['decision']!=decision or record['producer']!=producer or decision['action']!=action:
            raise ValueError('peer update requires its exact accepted owner decision')
        previous = [row for row in _history(db,version) if row['event']['op']==operation
                    and row['event']['claim_binding']==packet['binding']]
        if previous:
            return require_peer_update_application(db,version,packet,decision,producer)['binding']
        if _saved(db,version) is not None:
            raise ValueError('peer update cannot reopen an existing summary')
        review.require_claim(db,version,packet,current=True)
        base = record['effective_base']
        if record['repair_binding'] is not None:
            review.require_repair_base(db,version,base,current=True)
        elif base!=packet:
            raise ValueError('ordinary peer update application changed its frozen owner packet')
        state = _state(_history(db,version))
        source = packet['source']
        task_id = source['task_id']
        job = state['tasks'][task_id]
        if job['state']!='returned':
            raise ValueError('peer update requires an actual submitted work')
        if packet['phase']=='initial':
            if job['work_id']!=source['old_work_id'] or job['binding']!=source['request_binding']:
                raise ValueError('peer update old work has changed')
        elif packet['phase']=='targeted':
            if job['work_id']!=packet['new_work_id'] or packet['new_work_id']==source['old_work_id']:
                raise ValueError('peer update revision work has changed')
            review.require_revision_source(db,version,packet,packet['revision_binding'])
        else:
            raise ValueError('unsupported peer update phase')
        workspace_binding = None
        if action=='request_revision':
            if job['kind']=='assistance':
                from . import team_consultation
                request = team_consultation.view(db,version,job['request_id'])
                if request is not None and request['answer'] is not None:
                    raise ValueError('peer revision requires an explicit replacement contract for an already published helper answer')
            affected = {task_id}
            for key in TopologicalSorter({key:task['depends_on'] for key,task in state['tasks'].items()}).static_order():
                if affected.intersection(state['tasks'][key]['depends_on']):
                    affected.add(key)
            if any(state['tasks'][key]['state'] in ('dispatched','returned') for key in affected-{task_id}):
                raise ValueError('peer revision conflicts with an in-flight or submitted dependent task')
            notebook = ws.view(db,state['notebook'])
            refs = set(decision['refs'])|{'_question'}
            if set(base['materials'])-refs or refs-notebook['sources'].keys():
                raise ValueError('peer revision must explicitly cover its complete owner input scope')
            for update in source['updates']:
                message = next(message for message in job['peer_messages'][update['request_id']]
                               if message['message_id']==update['message_id'])
                if message.get('ref') and message['ref'] not in decision['refs']:
                    raise ValueError('peer revision must explicitly cite the actual new peer source')
            _dependency_peer_refs(db,version,dict(job,refs=decision['refs']),state,notebook)
            workspace_binding = ws.record_peer_revision(db,state['notebook'],task_id=task_id,source=source,
                claim_binding=packet['binding'],repair_binding=record['repair_binding'],producer=producer,decision=decision,
                reviewed_work=base['old_work'] if packet['phase']=='initial' else base['new_work'],
                source_versions=base['source_versions'],reopen=packet['reopen'],revision_binding=packet['revision_binding'])
        event = dict(op=operation,task_id=task_id,source=source,phase=packet['phase'],claim_binding=packet['binding'],
            repair_binding=record['repair_binding'],producer=producer,decision=decision,new_work_id=packet['new_work_id'],workspace_binding=workspace_binding,
            reopen=packet['reopen'],revision_binding=packet['revision_binding'])
        _append(db,version,_history(db,version),event)
        _state(_history(db,version))
        return _history(db,version)[-1]['binding']


def apply_peer_owner(db,version,source_binding,owner_result_binding):
    from . import team_peer_update_review as review
    from .team_dispatch_summary import _saved

    with _write(db):
        from . import team_peer_update_work as adapter
        _, value=adapter._result(db,version,source_binding,owner_result_binding,scope_memo={},visiting=frozenset())
        packet=value['source_snapshot']['event']['packet']
        decision,producer=value['decision'],value['producer']
        action=decision['action']
        operation={'maintain':'peer_updates_maintained','request_revision':'peer_revision_requested','accept_revision':'peer_revision_accepted'}[action]
        if value['receipt']['application'] is not None or value['application'] is not None:
            raise ValueError('peer owner decision is already applied')
        review.require_owner_source(db,version,source_binding,current=True)
        base=dict(packet,materials=value['input_scope']['materials'],source_versions=value['input_scope']['source_versions'])
        origin=dict(effective_origin='owner_work',source_binding=source_binding,owner_result_binding=owner_result_binding)
        state = _state(_history(db,version))
        source = packet['source']
        task_id = source['task_id']
        job = state['tasks'][task_id]
        if job['state']!='returned':
            raise ValueError('peer update requires an actual submitted work')
        if packet['phase']=='initial':
            if job['work_id']!=source['old_work_id'] or job['binding']!=source['request_binding']:
                raise ValueError('peer update old work has changed')
        elif packet['phase']=='targeted':
            if job['work_id']!=packet['new_work_id'] or packet['new_work_id']==source['old_work_id']:
                raise ValueError('peer update revision work has changed')
            review.require_revision_source(db,version,packet,packet['revision_binding'])
        else:
            raise ValueError('unsupported peer update phase')
        workspace_binding = None
        if action=='request_revision':
            if job['kind']=='assistance':
                from . import team_consultation
                request = team_consultation.view(db,version,job['request_id'])
                if request is not None and request['answer'] is not None:
                    raise ValueError('peer revision requires an explicit replacement contract for an already published helper answer')
            affected = {task_id}
            for key in TopologicalSorter({key:task['depends_on'] for key,task in state['tasks'].items()}).static_order():
                if affected.intersection(state['tasks'][key]['depends_on']):
                    affected.add(key)
            if any(state['tasks'][key]['state'] in ('dispatched','returned') for key in affected-{task_id}):
                raise ValueError('peer revision conflicts with an in-flight or submitted dependent task')
            notebook = ws.view(db,state['notebook'])
            refs = set(decision['refs'])|{'_question'}
            if set(base['materials'])-refs or refs-notebook['sources'].keys():
                raise ValueError('peer revision must explicitly cover its complete owner input scope')
            for update in source['updates']:
                message = next(message for message in job['peer_messages'][update['request_id']]
                               if message['message_id']==update['message_id'])
                if message.get('ref') and message['ref'] not in decision['refs']:
                    raise ValueError('peer revision must explicitly cite the actual new peer source')
            _dependency_peer_refs(db,version,dict(job,refs=decision['refs']),state,notebook)
            workspace_binding = ws.record_peer_revision(db,state['notebook'],task_id=task_id,source=source,
                **origin,producer=producer,decision=decision,
                reviewed_work=base['old_work'] if packet['phase']=='initial' else base['new_work'],
                source_versions=base['source_versions'],reopen=packet['reopen'],revision_binding=packet['revision_binding'])
        event = dict(op=operation,task_id=task_id,source=source,phase=packet['phase'],**origin,producer=producer,decision=decision,new_work_id=packet['new_work_id'],workspace_binding=workspace_binding,
            reopen=packet['reopen'],revision_binding=packet['revision_binding'])
        _append(db,version,_history(db,version),event)
        _state(_history(db,version))
        return dict(kind=operation,binding=_history(db,version)[-1]['binding'])


def apply_supplement_owner(db, version, source_binding, result_binding):
    from .team_supplement_dispatch import apply_owner
    return apply_owner(db, version, source_binding, result_binding)


def _require_supplement_update_row(db, version, row, *, scope_memo=None, visiting=frozenset()):
    from .team_supplement_dispatch import require_update
    return require_update(db, version, row, scope_memo=scope_memo, visiting=visiting)


def ack_peer_updates(db,version,packet,decision,producer):
    return _apply_peer_update(db,version,packet,decision,producer,'maintain','peer_updates_maintained')


def request_peer_revision(db,version,packet,decision,producer):
    return _apply_peer_update(db,version,packet,decision,producer,'request_revision','peer_revision_requested')


def accept_peer_revision(db,version,packet,decision,producer):
    return _apply_peer_update(db,version,packet,decision,producer,'accept_revision','peer_revision_accepted')


def _stalled_targets(tasks, task_order, task_id):
    origin = tasks.get(task_id)
    if origin is None or origin['kind'] != 'primary' or origin['state'] != 'failed' or not origin.get('binding'):
        raise ValueError('stalled stop requires its exact failed primary task')
    affected = {task_id}
    while True:
        additional = {key for key, task in tasks.items() if key not in affected
                      and task['kind'] == 'primary' and task['state'] in ('waiting', 'ready', 'blocked')
                      and not task.get('binding') and set(task['depends_on']) & affected}
        if not additional:
            return [key for key in task_order if key in affected]
        affected.update(additional)


def stalled_targets(db, version, task_id):
    """The original failed task and only its genuinely blocked, never sent descendants."""
    state = status(db, version)
    return _stalled_targets(state['tasks'], state['task_order'], task_id)


def _stalled_effective(db, version, review):
    from . import team_rejection as rejection, team_stalled_review as stalled

    if review is None or review['status'] != 'accepted' or review['effective_raw'] != review['decision']:
        raise ValueError('stalled stop requires its actual accepted effective decision')
    if review['repair_binding'] is None:
        if review['raw'] != review['effective_raw'] or review['producer'] != review['effective_producer']:
            raise ValueError('ordinary stalled decision differs from its original receipt')
    else:
        family = rejection.replay(db, version, 'stalled_review', review['claim']['binding'])
        if (family is None or family['status'] != 'accepted' or family['claim']['binding'] != review['repair_binding']
                or family['result']['raw'] != review['effective_raw'] or family['result']['producer'] != review['effective_producer']):
            raise ValueError('stalled repaired decision has no exact accepted producing family')
        stalled.require_repair_base(db, version, family['claim']['evidence'], current=False)
    return review


def successor_identity(version, predecessor_task_id, claim_binding, repair_binding, decision):
    return seal(['team_task_successor', version, predecessor_task_id, claim_binding, repair_binding, decision])


def _stalled_family(db, version, packet, task_kind):
    from . import team_stalled_review as stalled

    family = stalled._family(db, version, packet['source'])
    if packet['task_kind'] != task_kind or family['origin']['kind'] != task_kind:
        raise ValueError('stalled task kind differs from its actual rejection origin')
    return family


def assistance_successor_identity(version, predecessor_task_id, claim_binding, repair_binding, decision):
    return seal(['team_assistance_successor', version, predecessor_task_id, claim_binding, repair_binding, decision])


def _assistance_replacement_plan(tasks, old_id, new_id, decision, share):
    old = tasks.get(old_id)
    if (old is None or old['kind']!='assistance' or old['state']!='failed' or not old.get('binding')
            or decision['action']!='replace_task' or decision['redirects']):
        raise ValueError('assistance replacement requires its exact failed helper and no primary redirects')
    chosen = decision['new_task']
    from .team_stalled_review import MethodDecision, MethodSuccessorTask, decision_contract
    method_contract = decision_contract(dict(materials=share['materials'])) is MethodDecision
    expected_fields = {'role','goal','completion_criteria','refs','depends_on','approach','decision_use'}
    if method_contract:
        MethodSuccessorTask.model_validate(chosen)
        expected_fields.add('method_delivery')
    if (set(chosen)!=expected_fields
            or chosen['role'] not in TARGET or any(not isinstance(chosen[key],str) or not chosen[key].strip()
                for key in ('goal','completion_criteria','approach','decision_use'))
            or not chosen['refs'] or len(chosen['refs'])!=len(set(chosen['refs']))
            or set(chosen['refs'])-set(share['materials']) or old_id in chosen['depends_on'] or new_id in chosen['depends_on']
            or len(chosen['depends_on'])!=len(set(chosen['depends_on']))
            or any(key not in tasks or tasks[key]['kind']!='primary' or tasks[key]['state']=='stopped' for key in chosen['depends_on'])):
        raise ValueError('assistance successor exceeds its registered role, shared input scope or primary prerequisites')
    if any(set(tasks[key]['refs'])-{'_question'}-set(chosen['refs']) for key in chosen['depends_on']):
        raise ValueError('assistance successor prerequisites exceed its complete shared material scope')
    graph = {key:list(task['depends_on']) for key,task in tasks.items()}
    graph[new_id] = list(chosen['depends_on'])
    for key, job in tasks.items():
        if job['state']!='waiting_input':
            continue
        waiting = job.get('waiting_peer')
        condition = job.get('progress',{}).get('wait_for')
        if waiting is None and condition is not None and condition['kind']=='peer':
            waiting = condition['request_id']
        if waiting is None:
            continue
        request = job['peer_requests'][waiting]
        latest = next((message['new_helper_task_id'] for message in reversed(job['peer_messages'].get(waiting,[]))
                       if message['op']=='peer_reassignment'), request['assistance_task_id'])
        graph[key].append(new_id if waiting==old['request_id'] else latest)
    tuple(TopologicalSorter(graph).static_order())
    assignment = dict(task_id=new_id, task_ref='peer-successor/'+new_id, role=chosen['role'], goal=chosen['goal'],
        completion_criteria=chosen['completion_criteria'], assignment=canonical(dict(chosen,reason=decision['reason'])),
        refs=list(chosen['refs']), depends_on=list(chosen['depends_on']), kind='assistance',
        request_id=old['request_id'], parent_task_id=old['parent_task_id'],parent_origin=old['parent_origin'])
    refs = set(chosen['refs'])|{'_question'}
    return assignment, dict(materials={ref:share['materials'][ref] for ref in refs},
                            source_versions={ref:share['source_versions'][ref] for ref in refs})


def _owner_wait_protocol(event):
    legacy={'assignee_scope','assignment','binding','creator','decision','failure_message_id','input_scope','item_binding',
        'op','parent_origin','parent_task_id','peer_share_scope','project','request_id','source_versions','task_id','task_kind','terminal_message_id'}
    if set(event)==legacy:return False
    if set(event)!=legacy|{'wait_protocol','checked_owner_prefixes'} or event['wait_protocol']!='owner_helper_wait_v1':
        raise ValueError('owner helper replacement has no exact persisted wait protocol')
    if not isinstance(event['checked_owner_prefixes'],list) or any(not isinstance(item,dict)
            or set(item)!={'owner_work_id','journal_prefix_binding'} for item in event['checked_owner_prefixes']):
        raise ValueError('owner helper replacement has malformed checked owner prefixes')
    return True


def _wait_owner_origins(state):
    origins={}
    for job in state['tasks'].values():
        if job['kind']!='assistance' or job['parent_origin']['kind']!='owner_stage':continue
        parent=job['parent_origin'];key=parent['owner_work_id']
        if key in origins and origins[key]!=parent['stage_origin']:
            raise ValueError('owner wait relation changed its actual stage identity')
        origins[key]=parent['stage_origin']
    return origins


def _checked_owner_wait_views(db,version,rows,checked):
    from . import team_owner_work as owner,team_owner_stall as stall,team_consultation as peer
    state=_state(rows);origins=_wait_owner_origins(state)
    if (len(checked)!=len(origins) or [item['owner_work_id'] for item in checked]!=sorted(origins)):
        raise ValueError('checked prefixes omit or duplicate a related actual owner')
    result=[]
    for item in checked:
        key=item['owner_work_id'];history=owner.history(db,version,key)
        matches=[i for i,row in enumerate(history) if row['binding']==item['journal_prefix_binding']]
        if len(matches)!=1:raise ValueError('owner wait has no exact actual journal prefix')
        index=matches[0]
        snapshot,_=stall._at(db,version,key,before_row=history[index+1]['binding'] if index+1<len(history) else None)
        if snapshot['stage_origin']!=origins[key]:raise ValueError('owner wait prefix changed its actual stage')
        for job in state['tasks'].values():
            parent=job.get('parent_origin')
            if not parent or parent.get('owner_work_id')!=key:continue
            ask=next((step for step in snapshot['steps'] if step['packet']['binding']==parent['step_binding']),None)
            request=peer.view(db,version,job['request_id'])
            if (ask is None or ask['receipt'] is None or ask['receipt']['output_kind']!='ask_role'
                    or ask['receipt']['application']!=dict(kind='ask_role',binding=request['request_binding'])):
                raise ValueError('checked owner prefix precedes its real applied helper ask')
        applied=[step['receipt'] for step in snapshot['steps'] if step['status']=='accepted'
                 and step['receipt'] is not None and step['receipt']['application'] is not None]
        if not applied:raise ValueError('checked owner prefix has no actual applied known action')
        result.append(dict(item,last_applied=deepcopy(applied[-1])))
    return result


def _require_saved_owner_wait_order(db,version,row):
    """Historical app only: a real later receipt cannot justify its earlier wait graph."""
    from . import team_owner_work as owner
    if not db.in_transaction:raise ValueError('saved owner wait proof requires an existing database snapshot')
    if not _owner_wait_protocol(row['event']):return
    actual=db.execute('SELECT rowid FROM specialist_rounds WHERE binding=? AND subject=?',
        (row['binding'],seal(_subject(version)))).fetchone()
    if actual is None:raise ValueError('saved owner wait has no actual replacement application')
    for item in row['event']['checked_owner_prefixes']:
        prefix=db.execute('SELECT rowid FROM specialist_rounds WHERE binding=? AND subject=?',
            (item['journal_prefix_binding'],seal(owner._subject(version,item['owner_work_id'])))).fetchone()
        if prefix is None:raise ValueError('saved owner wait has no actual owned journal prefix')
        if prefix[0]>=actual[0]:raise ValueError('checked owner prefix is after the replacement application')


def _check_owner_wait_graph(db,version,rows,event):
    if not _owner_wait_protocol(event):return []
    from . import team_consultation as peer
    state=_state(rows);tasks=state['tasks'];new_id=event['assignment']['task_id']
    views=_checked_owner_wait_views(db,version,rows,event['checked_owner_prefixes'])
    graph={key:list(job['depends_on']) for key,job in tasks.items()}
    graph[new_id]=list(event['decision']['new_task']['depends_on'])
    origins=_wait_owner_origins(state)
    for item in views:
        key=item['owner_work_id'];node=('owner',key);graph[node]=[]
        receipt=item['last_applied'];kind=receipt['output_kind'];value=receipt['value'];rid=None
        if kind=='ask_role' and value['continuation'] is None:
            parent=dict(kind='owner_stage',owner_work_id=key,step_binding=receipt['step_binding'],stage_origin=origins[key])
            rid=seal([version,parent,value])
        elif kind in ('task_progress','stall_disposition'):
            condition=value.get('wait_for')
            if condition and condition['kind']=='peer':rid=condition['request_id']
        if rid is not None:
            request=peer.view(db,version,rid)
            if request is None or request['parent_origin']['owner_work_id']!=key:
                raise ValueError('owner wait has no exact real owned peer request')
            active=[job for job in tasks.values() if job['kind']=='assistance' and job['request_id']==rid and job['state']!='stopped']
            if len(active)>1:raise ValueError('owner wait has multiple active actual assignees')
            if active and active[0]['state']!='returned':
                graph[node]=[new_id if rid==event['request_id'] else active[0]['task_id']]
        origin=origins[key]
        if origin['stage']=='coordination':
            actual=[row for row in rows if row['event']['op']=='coordination_request' and row['event']['case_id']==origin['case_id']]
            if len(actual)!=1 or actual[0]['binding']!=origin['request_binding']:
                raise ValueError('owner wait coordination has no exact frozen request')
            for task_id,job in tasks.items():
                if job['state']=='awaiting_coordination' and job.get('coordination_case')==origin['case_id']:
                    graph[task_id].append(node)
    for task_id,job in tasks.items():
        if job['state']!='waiting_input':continue
        rid=job.get('waiting_peer');condition=job.get('progress',{}).get('wait_for')
        if rid is None and condition and condition['kind']=='peer':rid=condition['request_id']
        if rid is None:continue
        targets=[key for key,value in tasks.items() if value['kind']=='assistance' and value['request_id']==rid and value['state']!='stopped']
        if targets:graph[task_id].append(new_id if rid==event['request_id'] else targets[-1])
    tuple(TopologicalSorter(graph).static_order())
    return views


def require_owner_wait_prefixes(db,version,application_binding):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        rows=_history(db,version)
        matches=[row for row in rows if row['binding']==application_binding and row['event']['op']=='assistance_replaced']
        if len(matches)!=1:raise ValueError('owner wait proof has no exact replacement application')
        row=_require_completed_stalled_application(db,version,matches[0])
        if row['event'].get('parent_origin',{}).get('kind')!='owner_stage':return []
        return _check_owner_wait_graph(db,version,rows[:rows.index(row)],row['event'])


def require_current_owner_wait_prefixes(db,version,application_binding):
    """Fresh send gate, including genuine older ready successors; never rewrites them."""
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        rows=_history(db,version)
        matches=[row for row in rows if row['binding']==application_binding and row['event']['op']=='assistance_replaced']
        if len(matches)!=1:raise ValueError('current owner wait has no actual replacement application')
        row=_require_completed_stalled_application(db,version,matches[0])
        if row['event'].get('parent_origin',{}).get('kind')!='owner_stage':return []
        state=_state(rows)
        event=dict(row['event'],wait_protocol='owner_helper_wait_v1',checked_owner_prefixes=[
            dict(owner_work_id=key,journal_prefix_binding=owner.history(db,version,key)[-1]['binding'])
            for key in sorted(_wait_owner_origins(state))])
        return _check_owner_wait_graph(db,version,rows,event)


def _successor_signature(tasks, decision, source_versions):
    chosen = dict(decision['new_task'], refs=sorted(decision['new_task']['refs']),
                  depends_on=sorted(decision['new_task']['depends_on']))
    redirects = sorted([dict(task_id=item['task_id'], refs=sorted(item['refs'])) for item in decision['redirects']],
                       key=lambda item: item['task_id'])
    refs = set(chosen['refs']) | {ref for item in decision['redirects'] for ref in item['refs']}
    prerequisites = {key: {name: tasks[key].get(name) for name in ('binding', 'work_id', 'progress_binding')}
                     for key in chosen['depends_on']}
    return seal([chosen, redirects, {ref: source_versions[ref] for ref in sorted(refs)}, prerequisites])


def _replacement_plan(tasks, task_order, old_id, new_id, decision, source_versions):
    _stalled_targets(tasks, task_order, old_id)
    if decision['action'] != 'replace_task':
        raise ValueError('replacement requires an explicit complete lead task decision')
    chosen = decision['new_task']
    from .team_stalled_review import MethodSuccessorTask
    original_contract = json.loads(tasks[old_id]['assignment'])
    method_contract = isinstance(original_contract, dict) and 'method_delivery' in original_contract
    expected_fields = {'role', 'goal', 'completion_criteria', 'refs', 'depends_on', 'approach', 'decision_use'}
    if method_contract:
        MethodSuccessorTask.model_validate(chosen)
        expected_fields.add('method_delivery')
    if (set(chosen) != expected_fields
            or chosen['role'] not in TARGET or any(not isinstance(chosen[key], str) or not chosen[key].strip()
                for key in ('goal', 'completion_criteria'))
            or not chosen['refs'] or len(chosen['refs']) != len(set(chosen['refs']))
            or set(chosen['refs']) - set(source_versions) or len(chosen['depends_on']) != len(set(chosen['depends_on']))
            or old_id in chosen['depends_on'] or new_id in chosen['depends_on']
            or any(key not in tasks or tasks[key]['kind'] != 'primary' or tasks[key]['state'] == 'stopped'
                   for key in chosen['depends_on'])):
        raise ValueError('replacement task has invalid role, material scope or primary prerequisites')
    scoped = 'task_material_protocol' in tasks[old_id]
    if not scoped and any(set(tasks[key]['refs']) - {'_question'} - set(chosen['refs']) for key in chosen['depends_on']):
        raise ValueError('replacement prerequisites exceed its complete static material scope')
    assignment = dict(task_id=new_id, task_ref='successor/' + new_id, role=chosen['role'], goal=chosen['goal'],
        completion_criteria=chosen['completion_criteria'], assignment=canonical(dict({k:v for k,v in chosen.items()
            if k not in ('approach','decision_use') or v is not None},reason=decision['reason'])),
        refs=list(chosen['refs']), depends_on=list(chosen['depends_on']))
    redirects, seen = [], set()
    for requested in decision['redirects']:
        key, refs = requested['task_id'], requested['refs']
        job = tasks.get(key)
        if (key in seen or job is None or job['kind'] != 'primary' or job['state'] not in ('waiting', 'blocked')
                or job.get('binding') is not None or old_id not in job['depends_on']
                or not refs or len(refs) != len(set(refs)) or set(refs) - set(source_versions)):
            raise ValueError('redirect requires one actual blocked and never dispatched primary dependent')
        parents = [new_id if parent == old_id else parent for parent in job['depends_on']]
        if not scoped and (set(chosen['refs']) - {'_question'} - set(refs) or any(
                set(tasks[parent]['refs']) - {'_question'} - set(refs) for parent in parents if parent != new_id)):
            raise ValueError('redirect must explicitly cover the complete successor and other prerequisite scopes')
        redirects.append(dict(task_id=key, old_binding=job.get('binding'), old_depends_on=list(job['depends_on']),
                              old_refs=list(job['refs']), depends_on=parents, refs=list(refs)))
        seen.add(key)
    graph = {key: list(job['depends_on']) for key, job in tasks.items()}
    graph[new_id] = assignment['depends_on']
    for redirect in redirects:
        graph[redirect['task_id']] = redirect['depends_on']
    tuple(TopologicalSorter(graph).static_order())
    return assignment, redirects


def _owner_successor_id(version,old_id,origin,decision):
    return seal(['team_stalled_owner_successor',version,old_id,origin['source_binding'],origin['owner_result_binding'],decision])


def _stalled_owner_origin(value):
    keys={'effective_origin','source','source_binding','owner_result_binding','producer'}
    if set(value)!=keys or value['effective_origin']!='owner_work' or value['producer'].get('slot')!='owner_work':
        raise ValueError('stalled creator is not an explicit actual owner origin')
    return value


def _stalled_origin_fields(value):
    keys=('effective_origin','source','source_binding','owner_result_binding','producer') if value.get('effective_origin')=='owner_work' else ('source','claim_binding','repair_binding','producer')
    return {key:value[key] for key in keys}


def _replay_stalled_owner(jobs,task_order,signatures,event,row,version):
    origin=_stalled_owner_origin(event.get('creator', {k:event[k] for k in ('effective_origin','source','source_binding','owner_result_binding','producer') if k in event}))
    job=jobs[event['task_id']];source=origin['source'];decision=event['decision'];scope=event['input_scope']
    if (job['state']!='failed' or job['binding']!=event['binding'] or job['kind']!=event['task_kind']
            or source['request_binding']!=seal(['precompute_team_task',event['project'],version,event['task_id'],event['binding']])
            or set(scope)!={'materials','source_versions','input_origins'} or set(scope['materials'])!=set(scope['source_versions'])
            or event['source_versions']!=scope['source_versions']):
        raise ValueError('stalled owner application changed its real failed source or complete scope')
    if job['kind']=='assistance' and job['parent_origin']['kind']=='owner_stage':
        if event.get('parent_origin')!=job['parent_origin'] or not isinstance(event.get('terminal_message_id'),str):
            raise ValueError('owner helper disposition changed its actual owner parent')
        if event['op']=='assistance_replaced':_owner_wait_protocol(event)
    if event['op'] in ('task_replaced','assistance_replaced'):
        new_id=_owner_successor_id(version,event['task_id'],origin,decision)
        if event['op']=='task_replaced':
            assignment,redirects=_replacement_plan(jobs,task_order,event['task_id'],new_id,decision,scope['source_versions'])
            if redirects!=event['redirects']:raise ValueError('owner successor redirects differ from its actual graph')
        else:
            assignment,assignee=_assistance_replacement_plan(jobs,event['task_id'],new_id,decision,event['peer_share_scope'])
            redirects=[]
            if assignee!=event['assignee_scope']:raise ValueError('owner helper successor changed its shared assignment scope')
        if assignment!=event['assignment'] or new_id in jobs:
            raise ValueError('owner successor assignment differs from its actual decision')
        signature=_successor_signature(jobs,decision,scope['source_versions'])
        ancestor=event['task_id']
        while ancestor is not None:
            if signatures.get(ancestor)==signature:raise ValueError('owner replacement repeats an unchanged task contract')
            ancestor=jobs[ancestor]['predecessor_task_id']
        job.update(state='stopped',replaced_by=new_id)
        from .team_work_assignment import TASK_MATERIAL_PROTOCOL,enabled
        jobs[new_id]=dict(assignment,**(dict(task_material_protocol=TASK_MATERIAL_PROTOCOL) if enabled(scope['materials']) else {}),kind=event['task_kind'],state='waiting',peer_requests={},peer_replies={},peer_messages={},
            parent_origin=assignment.get('parent_origin'),predecessor_task_id=event['task_id'],creator=origin,
            creator_application=row['binding'],successor_spec=decision['new_task'],input_scope=deepcopy(scope),scope_application=row['binding'])
        task_order.insert(task_order.index(event['task_id'])+1,new_id);signatures[new_id]=signature
        for redirect in redirects:
            jobs[redirect['task_id']].update(depends_on=redirect['depends_on'],refs=redirect['refs'],input_scope=deepcopy(scope),scope_application=row['binding'])
    else:
        allowed=_stalled_targets(jobs,task_order,event['task_id']) if job['kind']=='primary' else [event['task_id']]
        if (decision['action']!='stop_affected' or event['task_id'] not in decision['affected_task_ids']
                or set(decision['affected_task_ids'])-set(allowed)):
            raise ValueError('owner stop exceeds its actual affected tasks')
        for key in decision['affected_task_ids']:jobs[key]['state']='stopped'


def _completed_stalled_proofs(db, version, row, visiting):
    """Use the existing call memo only for an owned immutable read view."""
    from . import team_dispatch_summary as summary

    key = ('completed_stalled_application', version, row['binding'])
    if visiting:
        # The original chain owns several distinct ancestry keys. Preserve all
        # of its checks instead of guessing which incoming ancestors it uses.
        return None, key
    scope = summary._summary_proof_call.get()
    if (not isinstance(db, specialist_rounds._ReadSnapshot) or not db.in_transaction
            or scope is None or scope['db'] is not db
            or db.execute('PRAGMA query_only').fetchone()[0] != 1):
        return None, key
    if scope['changes'] != db.total_changes:
        scope['memo'].clear()
        scope['changes'] = db.total_changes
    proofs = scope['memo']
    if key in proofs and proofs[key] != row:
        raise ValueError('cached completed stalled application differs from its exact original')
    return proofs, key


def _require_stalled_owner_application(db,version,row,*,scope_memo=None,visiting=frozenset()):
    proofs, key = _completed_stalled_proofs(db, version, row, visiting)
    if proofs is not None and key in proofs:
        return deepcopy(proofs[key])
    from . import team_stalled_work as adapter,team_stalled_review as stalled,team_consultation as consultation
    scope_memo={} if scope_memo is None else scope_memo
    event=row['event'];origin=_stalled_owner_origin(event.get('creator', {k:event[k] for k in ('effective_origin','source','source_binding','owner_result_binding','producer') if k in event}))
    _,actual=adapter._result(db,version,origin['source_binding'],origin['owner_result_binding'],scope_memo=scope_memo,visiting=visiting)
    if (origin['source']!=actual['source_snapshot']['event']['packet']['source'] or origin['producer']!=actual['producer']
            or event['decision']!=actual['decision'] or event['input_scope']!=actual['input_scope']
            or actual['application']!=dict(kind={'assistance_stopped':'assistance_stop'}.get(event['op'],event['op']),binding=row['binding'])):
        raise ValueError('stalled owner application differs from its actual owner result and full input')
    family=stalled._family(db,version,origin['source']);failed=family['origin']
    if event['task_id']!=failed['task_id'] or event['binding']!=failed['request_binding'] or event['task_kind']!=failed['kind']:
        raise ValueError('stalled owner application changed its exact original failed task')
    if event['task_kind']=='assistance':
        failure=consultation.require_failure(db,version,failed['request_id'],failed['task_id'],failed['request_binding'])
        if (event['request_id']!=failed['request_id'] or event['parent_task_id']!=failed['parent_task_id']
                or event['failure_message_id']!=failure['message_id']):
            raise ValueError('owner helper application changed its exact request or failed assignee')
        request=consultation.view(db,version,event['request_id'])
        key='replacement_binding' if event['op']=='assistance_replaced' else 'stop_binding'
        messages=[message for message in request['messages'] if message.get(key)==row['binding']]
        if len(messages)!=1:raise ValueError('owner helper application lost its actual parent control message')
        message,=messages
        shared={key:actual['input_scope'][key] for key in ('materials','source_versions')}
        if event['op']=='assistance_replaced':
            expected=consultation.reassignment_event(event,row['binding'],shared);mirror=consultation.reassignment_mirror
        else:
            expected=dict(op='disposition',request_id=event['request_id'],helper_task_id=event['task_id'],parent_task_id=event['parent_task_id'],
                **_stalled_origin_fields(event),failure_message_id=event['failure_message_id'],decision=event['decision'],stop_binding=row['binding'],source_scope=shared)
            if 'parent_origin' in event:
                expected.update(parent_origin=event['parent_origin'],terminal_message_id=event['terminal_message_id'])
            mirror=consultation._disposition_mirror
        mirrors=[r for r in _history(db,version) if r['event'].get('message_id')==message['message_id']]
        owner_parent=request['parent_origin']['kind']=='owner_stage'
        if owner_parent:
            context=actual['source_snapshot']['event']['packet']['peer_context']
            if (event.get('parent_origin')!=request['parent_origin'] or event.get('terminal_message_id')!=context['terminal']['message_id']):
                raise ValueError('owner helper application changed its actual terminal parent source')
        mirror_valid=(not mirrors if owner_parent else len(mirrors)==1 and mirrors[0]['event']==mirror(message))
        if ({k:v for k,v in message.items() if k!='message_id'}!=expected or not mirror_valid):
            raise ValueError('owner helper control message changed its exact origin or source visibility')
    rows=_history(db,version)
    prefix=_state(rows[:rows.index(row)])
    if event['op']=='assistance_replaced' and event.get('parent_origin',{}).get('kind')=='owner_stage':
        _require_saved_owner_wait_order(db,version,row)
        _check_owner_wait_graph(db,version,rows[:rows.index(row)],event)
    jobs=deepcopy(prefix['tasks']);order=list(prefix['task_order'])
    _replay_stalled_owner(jobs,order,{},event,row,version)
    if event['op'] in ('task_replaced','assistance_replaced'):
        entries=specialist_rounds.history(db,ws._subject(prefix['notebook']))
        item=next((entry for entry in entries if entry['binding']==event['item_binding']),None)
        target=event['assignment']['task_id']
        item_protocol=item['event']['item'].get('task_material_protocol') if item is not None else None
        if item_protocol is not None and item_protocol!=jobs[target].get('task_material_protocol'):
            raise ValueError('owner successor item changed its actual material protocol')
        expected=dict(op='add_item',target='task/'+target,task_id=target,predecessor_task_id=event['task_id'],creator=origin,
            input_scope=event['input_scope'],item=ws.owner_successor_item(event['assignment']['goal'],event['assignment']['refs'],
                event['input_scope'],task_material_protocol=item_protocol))
        if item is None or item['event']!=expected:raise ValueError('owner successor lost its exact workspace scope and goal')
    return row


def _complete_owner_successor_item(db,version,task_id,rows,state):
    """Finish only this actual accepted owner's undispatched item representation."""
    from .team_work_assignment import TASK_MATERIAL_PROTOCOL
    job=state['tasks'][task_id]
    if (job.get('creator') or {}).get('effective_origin')!='owner_work' or 'task_material_protocol' not in job:
        return None
    if job['task_material_protocol']!=TASK_MATERIAL_PROTOCOL:
        raise ValueError('owner successor has an unknown material protocol')
    applications=[row for row in rows if row['binding']==job['creator_application']]
    if len(applications)!=1:
        raise ValueError('owner successor has no exact creator application')
    application=applications[0];event=application['event']
    if (event['op'] not in ('task_replaced','assistance_replaced') or event['assignment']['task_id']!=task_id
            or any(job[key]!=event['assignment'][key] for key in event['assignment'])
            or job.get('binding') is not None or job['state']!='ready'):
        raise ValueError('owner successor completion differs from its undispatched assignment')
    _applied_assignment_owner_packet(db, version, application)
    notebook=state['notebook']
    original_row=db.execute('SELECT body FROM specialist_rounds WHERE subject=? AND binding=?',
        (seal(ws._subject(notebook)),event['item_binding'])).fetchone()
    if original_row is None:
        raise ValueError('owner successor completion has no exact original item')
    body=json.loads(original_row[0])
    if seal(body)!=event['item_binding']:
        raise ValueError('owner successor completion original item hash changed')
    original=body['event']['item']
    desired=ws.owner_successor_item(event['assignment']['goal'],event['assignment']['refs'],event['input_scope'],
        task_material_protocol=TASK_MATERIAL_PROTOCOL)
    return ws.complete_owner_successor_item(db,notebook,task_id,replacement_binding=application['binding'],
        original_item_binding=event['item_binding'],original_item=original,item=desired)


def apply_stalled_owner(db,version,source_binding,result_binding):
    from . import team_stalled_work as adapter,team_stalled_review as stalled,team_consultation as consultation
    from . import team_owner_work as owner
    with _write(db):
        _,actual=adapter._result(db,version,source_binding,result_binding,scope_memo={},visiting=frozenset())
        receipt=actual['receipt'];scope=actual['input_scope'];decision=actual['decision']
        owner_state=owner.replay(db,version,receipt['owner_work_id'])
        owner_packet=next(item['packet'] for item in owner_state['steps'] if item['packet']['binding']==receipt['step_binding'])
        base=owner_packet['current_business_request']
        stalled._require_editable(db,version,base,stalled._family(db,version,base['source']))
        stalled.require_decision(dict(base,materials=scope['materials'],source_versions=scope['source_versions']),decision)
        family=stalled._family(db,version,base['source']);old=family['origin']['task_id']
        rows=_history(db,version);state=_state(rows)
        origin=dict(effective_origin='owner_work',source=base['source'],source_binding=source_binding,owner_result_binding=result_binding,producer=actual['producer'])
        event=dict(task_kind=base['task_kind'],project=base['project'],task_id=old,binding=family['origin']['request_binding'],
            decision=decision,input_scope=scope,source_versions=scope['source_versions'])
        if decision['action']=='replace_task':
            new_id=_owner_successor_id(version,old,origin,decision)
            if base['task_kind']=='primary':
                assignment,redirects=_replacement_plan(state['tasks'],state['task_order'],old,new_id,decision,scope['source_versions'])
                event.update(op='task_replaced',redirects=redirects)
            else:
                assignment,shared=_assistance_replacement_plan(state['tasks'],old,new_id,decision,base['peer_share_scope'])
                context=base['peer_context']
                event.update(op='assistance_replaced',peer_share_scope=base['peer_share_scope'],assignee_scope=shared,
                    request_id=context['request_id'],parent_task_id=family['origin']['parent_task_id'],failure_message_id=context['failure_message_id'])
            item_binding=ws.add_owner_successor_item(db,state['notebook'],new_id,old,origin,assignment['goal'],assignment['refs'],scope,
                task_material_protocol=owner_packet.get('task_material_protocol'))
            event.update(creator=origin,assignment=assignment,item_binding=item_binding)
        else:
            event.update(op='stalled_stop' if base['task_kind']=='primary' else 'assistance_stopped',**origin,affected_task_ids=decision['affected_task_ids'])
            if base['task_kind']=='assistance':
                context=base['peer_context'];event.update(request_id=context['request_id'],parent_task_id=family['origin']['parent_task_id'],failure_message_id=context['failure_message_id'])
        if base['task_kind']=='assistance' and base['peer_context'].get('protocol')=='owner_helper_parent_v1':
            context=base['peer_context']
            event.update(parent_origin=context['parent_origin'],terminal_message_id=context['terminal']['message_id'])
            if event['op']=='assistance_replaced':
                event.update(wait_protocol='owner_helper_wait_v1',checked_owner_prefixes=[
                    dict(owner_work_id=key,journal_prefix_binding=owner.history(db,version,key)[-1]['binding'])
                    for key in sorted(_wait_owner_origins(state))])
                _check_owner_wait_graph(db,version,rows,event)
        _append(db,version,rows,event);binding=_history(db,version)[-1]['binding'];_state(_history(db,version))
        if base['task_kind']=='assistance':
            publish=consultation.publish_reassignment if decision['action']=='replace_task' else consultation.publish_disposition
            publish(db,version,binding,dict(materials=scope['materials'],source_versions=scope['source_versions']))
        return dict(kind='assistance_stop' if event['op']=='assistance_stopped' else event['op'],binding=binding)


def require_input_scope(db,version,task_id,*,request_binding=None):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_input_scope(db,version,task_id,request_binding=request_binding,scope_memo={},visiting=frozenset())


def _require_input_scope(db,version,task_id,*,request_binding=None,scope_memo,visiting):
    rows=_history(db,version)
    if request_binding is not None:
        matches=[i for i,row in enumerate(rows) if row['event']['op']=='dispatch' and row['event']['task_id']==task_id and row['event']['request']['binding']==request_binding]
        if len(matches)!=1:raise ValueError('scope origin has no exact sent task prefix')
        rows=rows[:matches[0]+1]
    job=_state(rows)['tasks'][task_id]
    if 'input_scope' not in job:return None
    matches=[row for row in rows if row['binding']==job['scope_application']]
    if len(matches)!=1:raise ValueError('task scope has no actual owner application')
    if matches[0]['event']['op']=='primary_publication':
        row = require_primary_origin(db, version, task_id)
        if row['binding']!=matches[0]['binding'] or job['input_scope']!=row['event'].get('input_scope'):
            raise ValueError('primary task lost its exact owner input scope')
        return dict(row=row,scope=deepcopy(job['input_scope']))
    if matches[0]['event']['op'] in ('owner_work_assigned', 'owner_tasks_assigned'):
        from . import team_work_assignment
        actual = team_work_assignment.require_task(db, version, task_id, matches[0]['binding'])
        if job['input_scope'] != actual['scope']:
            raise ValueError('assigned task lost its exact owner input scope')
        return actual
    row=_require_completed_stalled_application(db,version,matches[0],scope_memo=scope_memo,visiting=visiting)
    targets={row['event']['assignment']['task_id']}|{item['task_id'] for item in row['event'].get('redirects',[])}
    if task_id not in targets or job['input_scope']!=row['event']['input_scope']:
        raise ValueError('task full scope differs from its exact owner-assigned target')
    return dict(row=row,scope=deepcopy(job['input_scope']))


def _require_completed_stalled_application(db,version,row,*,scope_memo=None,visiting=frozenset()):
    from . import team_stalled_work as adapter
    proofs, key = _completed_stalled_proofs(db, version, row, visiting)
    if proofs is not None and key in proofs:
        return deepcopy(proofs[key])
    changes = db.total_changes
    scope_memo={} if scope_memo is None else scope_memo
    _require_stalled_owner_application(db,version,row,scope_memo=scope_memo,visiting=visiting)
    origin=row['event'].get('creator',row['event'])
    _,actual=adapter._result(db,version,origin['source_binding'],origin['owner_result_binding'],scope_memo=scope_memo,visiting=visiting)
    if actual['receipt']['application']!=dict(kind='business_decision',binding=origin['owner_result_binding']):
        raise ValueError('stalled owner business application is not fully applied')
    if proofs is not None:
        if not db.in_transaction or db.total_changes != changes:
            proofs.clear()
            raise ValueError('completed stalled proof snapshot changed during verification')
        proofs[key] = deepcopy(row)
    return deepcopy(row)


def require_successor(db, version, task_id):
    """Read one exact creator/application; paid model proof stays in transport."""
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_successor(db,version,task_id)


def _require_successor(db, version, task_id):
    from . import team_stalled_review as stalled

    rows = _history(db, version)
    matches = [row for row in rows if row['event']['op'] == 'task_replaced' and row['event']['assignment']['task_id'] == task_id]
    if len(matches) != 1:
        raise ValueError('successor requires its unique actual replacement application')
    row, = matches
    event, state = row['event'], _state(rows)
    creator = event['creator']
    if creator.get('effective_origin')=='owner_work':
        _require_completed_stalled_application(db,version,row)
        job=state['tasks'][task_id]
        if (job['creator']!=creator or job['creator_application']!=row['binding'] or job['predecessor_task_id']!=event['task_id']
                or job['successor_spec']!=event['decision']['new_task'] or job['input_scope']!=event['input_scope']):
            raise ValueError('owner successor differs from its actual immutable creator and full input')
        return row
    review = _stalled_effective(db, version, stalled.replay(db, version, creator['source']))
    if (review['claim']['binding'] != creator['claim_binding'] or review['repair_binding'] != creator['repair_binding']
            or review['effective_producer'] != creator['producer'] or review['effective_raw'] != event['decision']
            or review['application'] != dict(kind='task_replaced', binding=row['binding'])
            or state['tasks'][task_id]['predecessor_task_id'] != event['task_id']
            or state['tasks'][task_id]['creator'] != creator or state['tasks'][task_id]['creator_application'] != row['binding']):
        raise ValueError('successor differs from its effective lead creator and accepted application')
    if creator['repair_binding'] is None:
        base = stalled.require_claim(db, version, review['claim'], current=False)
    else:
        from . import team_rejection
        correction = team_rejection.replay(db, version, 'stalled_review', creator['claim_binding'])
        base = stalled.require_repair_base(db, version, correction['claim']['evidence'], current=False)
    if event['task_kind'] != base['task_kind'] or base['task_kind'] != 'primary':
        raise ValueError('primary successor differs from its actual owner task kind')
    prefix = _state(rows[:rows.index(row)])
    assignment, redirects = _replacement_plan(prefix['tasks'], prefix['task_order'], event['task_id'], task_id,
                                              event['decision'], base['source_versions'])
    notebook_rows = specialist_rounds.history(db, ws._subject(state['notebook']))
    item = next((item for item in notebook_rows if item['binding'] == event['item_binding']), None)
    if (event['assignment'] != assignment or event['redirects'] != redirects or event['source_versions'] != base['source_versions']
            or item is None or item['event'] != dict(op='add_item', target='task/' + task_id, task_id=task_id,
                predecessor_task_id=event['task_id'], creator=creator,
                item=dict(kind='open', text=assignment['goal'], refs=['_question']))):
        raise ValueError('successor assignment, redirect or workspace item differs from its actual lead contract')
    return row


def replace_stalled(db, version, packet, decision, producer):
    from . import team_rejection as rejection, team_stalled_review as stalled
    from .team_dispatch_summary import _saved

    with _write(db):
        rows = _history(db, version)
        review = _stalled_effective(db, version, stalled.replay(db, version, packet['source']))
        if review['claim'] != packet or review['effective_raw'] != decision or review['effective_producer'] != producer:
            raise ValueError('replacement requires the actual accepted effective lead decision')
        previous = next((row for row in rows if row['event']['op'] == 'task_replaced'
                         and row['event']['creator']['claim_binding'] == packet['binding']), None)
        if previous is not None:
            if previous['event']['decision'] != decision or previous['event']['creator']['producer'] != producer:
                raise ValueError('conflicting replacement for the same effective lead claim')
            require_successor(db, version, previous['event']['assignment']['task_id'])
            return previous['binding']
        if _saved(db, version) is not None:
            raise ValueError('summarized task cannot be replaced')
        if review['repair_binding'] is None:
            base = stalled.require_claim(db, version, packet, current=True)
        else:
            correction = rejection.replay(db, version, 'stalled_review', packet['binding'])
            base = stalled.require_repair_base(db, version, correction['claim']['evidence'], current=True)
        family = _stalled_family(db, version, base, 'primary')
        old_id = family['origin']['task_id']
        state = _state(rows)
        if state['tasks'][old_id]['binding'] != family['origin']['request_binding']:
            raise ValueError('replacement source no longer identifies the failed task step')
        new_id = successor_identity(version, old_id, packet['binding'], review['repair_binding'], decision)
        assignment, redirects = _replacement_plan(state['tasks'], state['task_order'], old_id, new_id, decision, base['source_versions'])
        creator = dict(source=packet['source'], claim_binding=packet['binding'], repair_binding=review['repair_binding'], producer=producer)
        item_binding = ws.add_successor_item(db, state['notebook'], new_id, old_id, creator, assignment['goal'])
        _append(db, version, rows, dict(op='task_replaced', task_kind='primary', project=packet['project'], task_id=old_id,
            binding=family['origin']['request_binding'], creator=creator, decision=decision, assignment=assignment,
            redirects=redirects, item_binding=item_binding, source_versions=base['source_versions']))
        _state(_history(db, version))
        return _history(db, version)[-1]['binding']


def stop_stalled(db, version, packet, decision, producer):
    """Apply only an accepted lead review of this exact terminal primary rejection."""
    from . import team_rejection as rejection, team_stalled_review as stalled
    from .team_dispatch_summary import _saved

    with _write(db):
        rows = _history(db, version)
        previous = next((row for row in rows if row['event']['op'] == 'stalled_stop'
                         and row['event']['claim_binding'] == packet['binding']), None)
        review = _stalled_effective(db, version, stalled.replay(db, version, packet['source']))
        if (review['claim'] != packet or review['decision'] != decision
                or review['effective_raw'] != decision or review['effective_producer'] != producer):
            raise ValueError('stalled stop requires its actual accepted lead review')
        if review['repair_binding'] is None:
            stalled.require_claim(db, version, packet, current=previous is None)
        else:
            correction = rejection.replay(db, version, 'stalled_review', packet['binding'])
            stalled.require_repair_base(db, version, correction['claim']['evidence'], current=previous is None)
        source = packet['source']
        family = _stalled_family(db, version, packet, 'primary')
        if (family is None or family['status'] != source['terminal_status']
                or family['status'] not in ('hold', 'no_progress')
                or family['result']['binding'] != source['terminal_result_binding']
                or family['origin']['kind'] != 'primary'):
            raise ValueError('stalled stop has no exact terminal primary rejection')
        origin = family['origin']
        task_id = origin['task_id']
        event = dict(op='stalled_stop', task_kind='primary', project=packet['project'], task_id=task_id, binding=origin['request_binding'],
                     source=dict(source), claim_binding=packet['binding'], producer=dict(producer),
                     repair_binding=review['repair_binding'], decision=dict(decision), affected_task_ids=list(decision['affected_task_ids']))
        if previous is not None:
            if previous['event'] != event:
                raise ValueError('conflicting stalled stop for the original lead claim')
            return previous['binding']
        if _saved(db, version) is not None:
            raise ValueError('summarized task cannot be stopped by a late stalled review')
        state = _state(rows)
        allowed = stalled_targets(db, version, task_id)
        if (state['tasks'][task_id]['binding'] != origin['request_binding']
                or decision['action'] != 'stop_affected' or task_id not in decision['affected_task_ids']
                or set(decision['affected_task_ids']) - set(allowed)):
            raise ValueError('stalled stop would change an unrelated, dispatched or returned task')
        _append(db, version, rows, event)
        _state(_history(db, version))  # Validate the same historical branch guard before committing.
        return _history(db, version)[-1]['binding']


def stop_stalled_assistance(db, version, packet, decision, producer):
    from . import team_rejection as rejection, team_stalled_review as stalled, team_consultation as consultation
    from .team_dispatch_summary import _saved

    with _write(db):
        rows = _history(db, version)
        review = _stalled_effective(db, version, stalled.replay(db, version, packet['source']))
        if review['claim'] != packet or review['effective_raw'] != decision or review['effective_producer'] != producer:
            raise ValueError('assistance stop requires its actual accepted effective owner review')
        previous = next((row for row in rows if row['event']['op'] == 'assistance_stopped'
                         and row['event']['claim_binding'] == packet['binding']), None)
        if previous is not None:
            messages = consultation.view(db, version, previous['event']['request_id'])['messages']
            actual = next((message for message in messages if message['op'] == 'disposition'
                           and message['stop_binding'] == previous['binding']), None)
            if actual is None:
                raise ValueError('applied assistance stop has no disposition message')
            consultation.require_disposition(db, version, actual['request_id'], actual['message_id'])
            return previous['binding']
        if _saved(db, version) is not None:
            raise ValueError('summarized helper cannot be newly stopped')
        if review['repair_binding'] is None:
            base = stalled.require_claim(db, version, packet, current=True)
        else:
            correction = rejection.replay(db, version, 'stalled_review', packet['binding'])
            base = stalled.require_repair_base(db, version, correction['claim']['evidence'], current=True)
        source = packet['source']
        family = _stalled_family(db, version, base, 'assistance')
        if (family is None or family['status'] != source['terminal_status']
                or family['result']['binding'] != source['terminal_result_binding'] or family['origin']['kind'] != 'assistance'):
            raise ValueError('assistance stop requires its exact terminal helper family')
        origin = family['origin']
        state = _state(rows)
        job = state['tasks'][origin['task_id']]
        if (job['state'] != 'failed' or job['binding'] != origin['request_binding']
                or decision['action'] != 'stop_affected' or decision['affected_task_ids'] != [origin['task_id']]):
            raise ValueError('assistance stop may stop only the exact failed helper')
        failure = consultation.require_failure(db,version,origin['request_id'],origin['task_id'],origin['request_binding'])
        event = dict(op='assistance_stopped', task_kind='assistance', project=packet['project'], task_id=origin['task_id'], binding=origin['request_binding'],
            request_id=origin['request_id'], parent_task_id=origin['parent_task_id'], failure_message_id=failure['message_id'],
            source=source, claim_binding=packet['binding'], repair_binding=review['repair_binding'], producer=producer, decision=decision)
        _append(db, version, rows, event)
        stop_binding = _history(db, version)[-1]['binding']
        _state(_history(db, version))
        consultation.publish_disposition(db, version, stop_binding,
            dict(materials=base['materials'], source_versions=base['source_versions']))
        return stop_binding


def replace_stalled_assistance(db, version, packet, decision, producer):
    from . import team_rejection as rejection, team_stalled_review as stalled, team_consultation as consultation
    from .team_dispatch_summary import _saved

    with _write(db):
        rows = _history(db, version)
        review = _stalled_effective(db, version, stalled.replay(db, version, packet['source']))
        if review['claim']!=packet or review['effective_raw']!=decision or review['effective_producer']!=producer:
            raise ValueError('assistance replacement requires its actual accepted owner decision')
        previous = next((row for row in rows if row['event']['op']=='assistance_replaced'
                         and row['event']['creator']['claim_binding']==packet['binding']),None)
        if previous is not None:
            require_assistance_successor(db,version,previous['event']['assignment']['task_id'])
            return previous['binding']
        if _saved(db,version) is not None:
            raise ValueError('summarized assistance cannot be replaced')
        if review['repair_binding'] is None:
            base = stalled.require_claim(db,version,packet,current=True)
        else:
            correction = rejection.replay(db,version,'stalled_review',packet['binding'])
            base = stalled.require_repair_base(db,version,correction['claim']['evidence'],current=True)
        stalled.require_decision(base,decision)
        family = _stalled_family(db,version,base,'assistance')
        origin = family['origin']
        consultation.require_assignee(db,version,origin['request_id'],origin['task_id'],current=True)
        request = consultation.view(db,version,origin['request_id'])
        state = _state(rows)
        notebook = ws.view(db,state['notebook'])
        if request['answer'] is not None or 'peer:'+origin['request_id'] in notebook['sources']:
            raise ValueError('a request with an effective peer answer cannot be reassigned')
        new_id = assistance_successor_identity(version,origin['task_id'],packet['binding'],review['repair_binding'],decision)
        assignment,scope = _assistance_replacement_plan(state['tasks'],origin['task_id'],new_id,decision,base['peer_share_scope'])
        creator = dict(source=packet['source'],claim_binding=packet['binding'],repair_binding=review['repair_binding'],producer=producer)
        item_binding = ws.add_successor_item(db,state['notebook'],new_id,origin['task_id'],creator,assignment['goal'])
        failure = consultation.require_failure(db,version,origin['request_id'],origin['task_id'],origin['request_binding'])
        _append(db,version,rows,dict(op='assistance_replaced',task_kind='assistance',project=packet['project'],task_id=origin['task_id'],binding=origin['request_binding'],
            request_id=origin['request_id'],parent_task_id=origin['parent_task_id'],failure_message_id=failure['message_id'],
            creator=creator,decision=decision,assignment=assignment,item_binding=item_binding,source_versions=base['source_versions'],
            peer_share_scope=base['peer_share_scope'],assignee_scope=scope))
        replacement_binding = _history(db,version)[-1]['binding']
        _state(_history(db,version))
        consultation.publish_reassignment(db,version,replacement_binding,
            dict(materials=base['materials'],source_versions=base['source_versions']))
        return replacement_binding


def require_assistance_successor(db,version,task_id):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_assistance_successor(db,version,task_id)


def _require_assistance_successor(db,version,task_id):
    from . import team_consultation as consultation, team_stalled_review as stalled, team_rejection as rejection

    rows = _history(db,version)
    matches = [row for row in rows if row['event']['op']=='assistance_replaced' and row['event']['assignment']['task_id']==task_id]
    if len(matches)!=1:
        raise ValueError('assistance successor has no unique actual replacement')
    row, = matches
    event = row['event']
    creator = event['creator']
    if creator.get('effective_origin')=='owner_work':
        return _require_completed_stalled_application(db,version,row)
    state = _state(rows)
    job = state['tasks'][task_id]
    if (job['predecessor_task_id']!=event['task_id'] or job['creator']!=creator
            or job['creator_application']!=row['binding'] or job['successor_spec']!=event['decision']['new_task']):
        raise ValueError('assistance successor has no exact immutable task lineage')
    review = _stalled_effective(db,version,stalled.replay(db,version,creator['source']))
    if (review['claim']['binding']!=creator['claim_binding'] or review['repair_binding']!=creator['repair_binding']
            or review['effective_producer']!=creator['producer'] or review['effective_raw']!=event['decision']
            or review['application']!=dict(kind='assistance_replaced',binding=row['binding'])):
        raise ValueError('assistance successor differs from its actual accepted owner application')
    if creator['repair_binding'] is None:
        base = stalled.require_claim(db,version,review['claim'],current=False)
    else:
        correction = rejection.replay(db,version,'stalled_review',creator['claim_binding'])
        base = stalled.require_repair_base(db,version,correction['claim']['evidence'],current=False)
    if event['task_kind'] != base['task_kind'] or base['task_kind'] != 'assistance':
        raise ValueError('assistance successor differs from its actual owner task kind')
    prefix = _state(rows[:rows.index(row)])
    assignment,scope = _assistance_replacement_plan(prefix['tasks'],event['task_id'],task_id,event['decision'],base['peer_share_scope'])
    items = specialist_rounds.history(db,ws._subject(prefix['notebook']))
    item = next((item for item in items if item['binding']==event['item_binding']),None)
    expected_item = dict(op='add_item',target='task/'+task_id,task_id=task_id,predecessor_task_id=event['task_id'],
        creator=creator,item=dict(kind='open',text=assignment['goal'],refs=['_question']))
    request = consultation.view(db,version,event['request_id'])
    messages = [message for message in request['messages'] if message['op']=='reassignment' and message['replacement_binding']==row['binding']]
    expected_message = consultation.reassignment_event(event,row['binding'],dict(materials=base['materials'],source_versions=base['source_versions']))
    context = base['peer_context']
    if (event['task_id']!=context['helper_task_id'] or event['request_id']!=context['request_id']
            or event['parent_task_id']!=context['parent_task_id'] or event['failure_message_id']!=context['failure_message_id']
            or event['project']!=base['project']
            or event['assignment']!=assignment or event['assignee_scope']!=scope or event['peer_share_scope']!=base['peer_share_scope']
            or event['source_versions']!=base['source_versions'] or item is None or item['event']!=expected_item
            or len(messages)!=1 or {key:value for key,value in messages[0].items() if key!='message_id'}!=expected_message):
        raise ValueError('assistance successor differs from its registered task, scope or original request')
    mirrors = [record for record in rows if record['event']['op']=='peer_reassignment' and record['event']['message_id']==messages[0]['message_id']]
    if len(mirrors)!=1 or mirrors[0]['event']!=consultation.reassignment_mirror(messages[0]):
        raise ValueError('assistance successor has no exact parent reassignment mirror')
    return row


def _sent(rows, task_id):
    for row in reversed(rows):
        event = row["event"]
        if event.get("task_id") != task_id:
            continue
        if event["op"] == "dispatch":
            return event
        if event["op"] in ("checkpoint", "ask_role", "coordination_request", 'peer_revision_requested', 'supplement_revision_requested', 'engineering_transport_reopen'):
            break
        if event["op"] == "feedback" and event["action"] in ("correct", "continue", "redispatch"):
            break
    return None


def _seen_message(rows, task_id, binding, request_id):
    sent = next((row['event'] for row in rows if row['event']['op'] == 'dispatch'
                 and row['event']['task_id'] == task_id and row['event']['request']['binding'] == binding), None)
    if sent is None:
        raise ValueError('peer wait has no exact dispatched input')
    reply = json.loads(sent['task']['assignment'])['peer_replies'].get(request_id)
    return reply['message_id'] if reply is not None else None


def _prototype_wait_basis(condition, sources):
    source = sources.get(condition.catalogue_ref)
    if source is None:
        raise RoleContractRejected('prototype wait requires a catalogue received by this exact task step')
    catalogue = json.loads(source['value'])
    if (catalogue.get('operation') != 'prototype_capabilities' or catalogue.get('sample_scope') != 'synthetic_only'
            or catalogue.get('formal_execution_authorized') is not False
            or not isinstance(catalogue.get('operators'), list)):
        raise RoleContractRejected('prototype wait requires an actual synthetic capability catalogue')
    if any(item['operation'] == condition.operation and item['version'] == condition.version
           for item in catalogue['operators']):
        raise RoleContractRejected('the requested synthetic operation is already present')
    return dict(catalogue_ref=condition.catalogue_ref, source_version=source['version'])


def checkpoint(db, project, task_id, *, binding, progress, action_receipt=None):
    """Atomically store a role's progress and the next state of its current task."""
    with _write(db):
        rows = _history(db, project)
        from .team_execution_errors import PlatformExecutionBlocked
        try:
            state = _state(rows)
            matches = [row['event'] for row in rows if row['event']['op']=='dispatch'
                       and row['event']['task_id']==task_id and row['event']['request']['binding']==binding]
            if len(matches)!=1:
                raise ValueError('progress receipt has no exact original dispatch')
            sent = matches[0]
            assignment = json.loads(sent['task']['assignment'])
            authored_input = progress
            progress = authored_progress(progress, assignment)
            partial = (isinstance(authored_input, dict) and assignment.get('allow_note_changes') is True
                       and not {'summary', 'unresolved', 'evidence_refs'} <= authored_input.keys())
            previous = next((row['event'] for row in rows if row['event']['op']=='checkpoint'
                             and row['event']['task_id']==task_id and row['event']['binding']==binding),None)
            if previous is not None:
                prior = parse_progress(progress,progress_protocol=previous.get('progress_protocol'),specialist=True)
                if (previous['progress']!=prior or previous['action_receipt']!=action_receipt
                        or ('authored_changes' in previous) != partial
                        or (partial and previous['authored_changes'] != authored_input)):
                    raise ValueError('conflicting task progress for the same request')
                return state
            job = state['tasks'].get(task_id)
            if not job or job['state']!='dispatched' or job.get('binding')!=binding:
                raise ValueError('unbound current task progress request')
            if action_receipt!=job.get('pending_action_receipt'):
                raise ValueError('progress action receipt has no exact repair begin')
            roles._require_current(db,sent['task'])
            protocol = json.loads(sent['task']['assignment']).get('progress_protocol')
            if protocol != TASK_PROGRESS_PROTOCOL:
                raise ValueError('historical progress contract is read-only')
            from ..api import research_team_tools as tools
            source_scope = tools.consumed_sources(db, project, task_id, binding)
        except Exception as error:
            raise PlatformExecutionBlocked('role_receipt_binding_invalid') from error
        progress = parse_progress(progress,progress_protocol=protocol,specialist=True)
        if progress.get('inbox_updates'):
            from . import team_note_inbox
            allowed = json.loads(sent['task']['assignment']).get('task_inbox_v1', {})
            try:
                team_note_inbox.validate_updates(progress['inbox_updates'], allowed,
                    team_note_inbox.for_task(db, project, task_id, job['role']))
            except ValueError as error:
                raise RoleContractRejected(str(error)) from error
        if set(progress["evidence_refs"]) - (set(sent["task"]["materials"]) | set(source_scope)):
            raise RoleContractRejected("task progress evidence outside assigned materials")
        condition = progress["wait_for"]
        wait_basis = None
        if condition is not None and condition["kind"] == "peer":
            request_id = condition["request_id"]
            if request_id not in job["peer_requests"]:
                raise RoleContractRejected("peer wait is outside this task's existing requests")
            wait_basis = dict(request_id=request_id,
                              reply_binding=_seen_message(rows, task_id, binding, request_id))
        elif condition is not None and condition['kind'] == 'prototype_capability':
            if condition['catalogue_ref'] not in progress['evidence_refs']:
                raise RoleContractRejected('prototype wait must cite its capability catalogue')
            wait_basis = _prototype_wait_basis(TaskPrototypeWait.model_validate(condition), source_scope)
        if job.get("progress") == progress and (wait_basis is None or wait_basis == job.get('wait_basis')):
            raise RoleContractRejected("repeated task progress without changed evidence or approach")
        progress_binding = ws.record_progress(db, state["notebook"], task_id, sent["task"],
            request_binding=binding, progress=progress, source_versions=sent["source_versions"],
            source_scope=source_scope, action_receipt=action_receipt)
        event = dict(op="checkpoint", task_id=task_id, role=job["role"], binding=binding, progress_protocol=protocol,
                     progress_binding=progress_binding, progress=progress, wait_basis=wait_basis,
                     source_scope=source_scope, action_receipt=action_receipt)
        if partial:
            event['authored_changes'] = authored_input
        _append(db, project, rows, event)
        return status(db, project)


def wake_ready(db, project, *, now=None):
    """Wake a reached wait condition once; never reissue a dispatched step."""
    now = datetime.now(timezone.utc) if now is None else now
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise ValueError("wake checks require a timezone-aware current time")
    changed = False
    with _write(db):
        for task_id, job in status(db, project)["tasks"].items():
            if job["state"] != "waiting_input":
                continue
            if job.get("waiting_peer"):
                continue
            condition = job["progress"]["wait_for"]
            event = dict(op="wake", task_id=task_id, role=job["role"],
                         progress_binding=job["progress_binding"], wait_for=condition)
            if condition["kind"] == "peer":
                request_id = TaskPeerWait.model_validate(condition).request_id
                reply = job["peer_replies"].get(request_id)
                if reply is None:
                    continue
                if (request_id not in job["peer_requests"] or reply["op"] not in ("peer_reply", "peer_failure", 'peer_repair_reply', 'peer_disposition', 'peer_reassignment')
                        or job["wait_basis"]["request_id"] != request_id):
                    raise ValueError("peer wait has no bound reply")
                reply_binding = reply['message_id']
                if job["wait_basis"]["reply_binding"] == reply_binding:
                    continue
                event.update(request_id=request_id, peer_reply_binding=reply_binding,
                             peer_source_binding=reply.get("source_binding"), peer_work_id=reply.get("work_id"))
            elif condition['kind'] == 'prototype_capability':
                from . import prototype

                operation, version = condition['operation'], condition['version']
                if (operation, version) not in prototype.supported_operations():
                    continue
                from ..api import research_team_tools as tools

                try:
                    sources = tools.consumed_sources(db, project, task_id, job['binding'])
                    basis = _prototype_wait_basis(TaskPrototypeWait.model_validate(condition), sources)
                except (ValueError, KeyError, TypeError):
                    continue
                if basis != job['wait_basis']:
                    continue
                event['prototype_capability'] = dict(operation=operation, version=version)
            else:
                due = TaskDueWait.model_validate(condition)
                if datetime.fromisoformat(due.at.replace("Z", "+00:00")) > now:
                    continue
            rows = _history(db, project)
            _append(db, project, rows, event)
            changed = True
    return changed


def feedback(db, project, task_id, *, expected_head, binding, issue, kind, note,
             evidence_ref=None, adjudication=None, capacity_reason=None):
    """Record a trusted coordinator decision, not a model reply or send authorization."""
    from .team_dispatch_summary import _saved
    if kind not in ("format", "progress", "delivery_changed") or not issue.strip() or not note.strip():
        raise ValueError("invalid feedback")
    with _write(db):
        rows = _history(db, project)
        state = _state(rows)
        prior = [e for e in state.get("feedback", ()) if (e["task_id"], e["issue"]) == (task_id, issue)]
        workspace = ws.view(db, state["notebook"])
        version = workspace["source_versions"].get(evidence_ref)
        identity = seal([task_id, binding, issue, kind, evidence_ref, version, adjudication, capacity_reason])
        previous = next((e for e in prior if e["identity"] == identity), None)
        if previous:
            return previous
        job = state["tasks"].get(task_id)
        if (state["head"] != expected_head or not job or job.get("binding") != binding
                or job["state"] not in ("failed", "returned") or _saved(db, project) is not None):
            raise ValueError("stale or unbound feedback")
        sent = _sent(rows, task_id)
        refs = set(job["refs"])
        content_hash = seal(workspace["sources"].get(evidence_ref))
        changed = (evidence_ref in refs - {"_question"} and version
                   and version != sent["source_versions"].get(evidence_ref)
                   and not any(seal(row["event"]["task"]["materials"].get(evidence_ref)) == content_hash
                               for row in rows if row["event"]["op"] == "dispatch"
                               and row["event"]["task_id"] == task_id)
                   and all(e["evidence_hash"] != content_hash for e in prior))
        action = "adjudicate"
        if kind == "delivery_changed":
            action = "replan"
        elif kind == "format" and job["state"] == "failed" and not any(e["action"] == "correct" for e in prior):
            if all(workspace["source_versions"][ref] == v for ref, v in sent["source_versions"].items()):
                action = "correct"
        elif kind == "progress" and changed:
            action = "continue"
        if adjudication is not None:
            if (not prior or prior[-1]["action"] not in ("adjudicate", "replan")
                    or adjudication != prior[-1]["identity"] or not changed or kind != "progress"):
                raise ValueError("redispatch requires current adjudication and changed evidence")
            action = "redispatch"
        affected = {task_id}
        for key in TopologicalSorter({r: a["depends_on"] for r, a in state["tasks"].items()}).static_order():
            if affected.intersection(state["tasks"][key]["depends_on"]):
                affected.add(key)
        if action in ("correct", "continue", "redispatch"):
            if any(state["tasks"][r]["state"] in ("returned", "dispatched") for r in affected - {task_id}):
                action = "replan"
            elif capacity_reason:
                action = "hold_resources"
        assignment = {k: job[k] for k in ("task_id", "task_ref", "role", "goal", "completion_criteria", "assignment", "refs", "depends_on")}
        if 'review_dependencies' in job:
            assignment['review_dependencies'] = list(job['review_dependencies'])
        original = job['assignment']
        assignment["assignment"] = canonical(dict(original=original, feedback=note, issue=issue))
        event = dict(op="feedback", task_id=task_id, role=job["role"], issue=issue, identity=identity, action=action,
                     evidence_version=version if changed else None, affected=sorted(affected),
                     evidence_hash=content_hash if changed else None,
                     source_binding={r: workspace["source_versions"][r] for r in refs | {"_question"}},
                     capacity_reason=capacity_reason, note=note, assignment=assignment,
                     prior_binding=binding, rejection_reason=job.get("error"))
        _append(db, project, rows, event)
        return event


def review_revision(db, project, task_id, *, revision, binding, work_id, issue, outcome, reason):
    """Persist a targeted lead review without approving a plan or adopting other branches."""
    if outcome not in ("resolved", "unresolved") or not isinstance(reason, str) or not reason.strip():
        raise ValueError("invalid revision review")
    event = dict(op="feedback_review", task_id=task_id, revision=revision, binding=binding,
                 work_id=work_id, issue=issue, outcome=outcome, reason=reason)
    with _write(db):
        rows = _history(db, project)
        state = _state(rows)
        job = state["tasks"].get(task_id, {})
        workspace = ws.view(db, state["notebook"])
        source = next((r["event"] for r in rows if r["binding"] == revision), None)
        if (not source or source["op"] != "feedback" or source["issue"] != issue or
                job.get("revision") != revision or job.get("binding") != binding or
                job.get("state") != "returned" or not work_id or job.get("work_id") != work_id or
                any(workspace["source_versions"].get(ref) != version
                    for ref, version in job["revision_sources"].items())):
            raise ValueError("stale or unbound revision review")
        prior = job.get("feedback_review")
        if prior:
            if prior != event:
                raise ValueError("conflicting revision review")
            return prior
        _append(db, project, rows, event)
        return event


def stop_feedback(db, project, task_id, *, identifier, reason, reopen_when=None, source_binding=None):
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("feedback stop requires a reason")
    with _write(db):
        rows = _history(db, project)
        state = _state(rows)
        if source_binding is not None:
            sources = ws.view(db, state["notebook"])["source_versions"]
            if any(sources.get(ref) != version for ref, version in source_binding.items()):
                raise ValueError("feedback stop source changed")
        last = next((e for e in reversed(state.get("feedback", ())) if e["task_id"] == task_id), None)
        if not last or last["identity"] != identifier:
            raise ValueError("stale feedback stop")
        completed = [dict(task_id=r, work_id=job["work_id"]) for r, job in state["tasks"].items()
                     if r not in last["affected"] and job["state"] == "returned" and job.get("work_id")]
        event = dict(op="feedback_stop", task_id=task_id, feedback=identifier, issue=last["issue"], reason=reason,
                     completed=completed, unresolved=last["affected"],
                     reopen_when=reopen_when or "Review again only after relevant evidence or authority changes.")
        prior = state["tasks"][task_id].get("feedback_stop")
        if prior and prior != event:
            raise ValueError("conflicting feedback stop")
        if not prior:
            _append(db, project, rows, event)
        return event


def _reply_references(value):
    if isinstance(value, dict):
        refs = set()
        for key, child in value.items():
            if key in ("refs", "evidence_refs") and isinstance(child, list):
                refs.update(item for item in child if isinstance(item, str))
            else:
                refs.update(_reply_references(child))
        return refs
    if isinstance(value, list):
        refs = set()
        for item in value:
            refs.update(_reply_references(item))
        return refs
    return set()


def _dependency_peer_refs(db, project, assignment, state, notebook, *, allow_pending=False, context_scope=None):
    """Restore own sources and inherit cited sources from exact prerequisite work."""
    from . import team_consultation
    from ..api import research_team_tools as tools

    inherited = set()
    allowed = set(assignment["refs"]) | {"_question"}
    if 'task_material_protocol' not in assignment:
        allowed.update(assignment.get('input_scope',{}).get('materials',{}))
    else:
        from . import team_work_assignment
        if context_scope is None:
            context_scope = team_work_assignment.selected_scope(db, project, assignment['task_id'])['scope']
        allowed.update(team_work_assignment.platform_context_refs(context_scope))
    subject = _subject(project)
    issued = {}

    def task_dispatches(task_id):
        if task_id not in issued:
            events = []
            for binding, raw in db.execute(
                    "SELECT binding,body FROM specialist_rounds WHERE subject=? "
                    "AND json_extract(body,'$.event.op')='dispatch' "
                    "AND json_extract(body,'$.event.task_id')=? ORDER BY seq",
                    (seal(subject), task_id)):
                body = json.loads(raw)
                if seal(body) != binding or body['decision']['subject'] != subject:
                    raise ValueError('dependency dispatch original is damaged')
                events.append(body['event'])
            issued[task_id] = events
        return issued[task_id]

    own_dispatches = task_dispatches(assignment['task_id'])

    def require_snapshot(values, versions, visiting):
        if {ref for ref in values if not ref.startswith(ws.DYNAMIC_SOURCE_PREFIXES)} - allowed:
            raise ValueError("dependency evidence is outside assigned material scope")
        if any(versions.get(ref) != notebook["source_versions"].get(ref) for ref in values):
            raise ValueError("dependency evidence version changed or was not visible")
        if any(value != notebook["sources"].get(ref) for ref, value in values.items()):
            raise ValueError("dependency evidence content changed")
        for ref in values:
            if ref.startswith(ws.DYNAMIC_SOURCE_PREFIXES):
                include(ref, values, versions, visiting, inherit=False)

    def include(ref, values, versions, visiting, *, inherit=True):
        if ref not in values or versions.get(ref) != notebook["source_versions"].get(ref):
            raise ValueError("dependency evidence version changed or was not visible")
        if values[ref] != notebook["sources"].get(ref):
            raise ValueError("dependency evidence content changed")
        if not ref.startswith(ws.DYNAMIC_SOURCE_PREFIXES):
            if ref not in allowed:
                raise ValueError("dependency evidence is outside assigned material scope")
            return
        if ref in visiting:
            raise ValueError("cyclic dependency dynamic evidence")
        if ref.startswith('submission:'):
            from . import team_submission_source
            team_submission_source.require_source(db, project, ref, recipient_task_id=assignment['task_id'], current=True)
            if inherit:
                inherited.add(ref)
            return
        if ref.startswith(("tool:", "prototype:")):
            source = tools.validate_source(db, project, ref)
            origin = dispatch_record(db, project, source['task_id'], source['request_binding'])
            if source["value"] != values[ref]:
                raise ValueError("dependency tool source has no exact original request")
            require_snapshot(origin["task"]["materials"], origin["source_versions"], visiting | {ref})
            if inherit:
                inherited.add(ref)
            return
        record = team_consultation.view(db, project, ref.removeprefix("peer:"))
        if not record or not record["answer"] or canonical(record["answer"]["reply"]) != values[ref]:
            raise ValueError("dependency peer source is not its bound assistance reply")
        actual = team_consultation.answer_scope(db, project, ref.removeprefix('peer:'))
        reply_materials, reply_versions = actual['materials'], actual['source_versions']
        require_snapshot(reply_materials, reply_versions, visiting | {ref})
        if inherit:
            inherited.add(ref)
        for basis in record["answer"]["reply"]["refs"]:
            include(basis, reply_materials, reply_versions, visiting | {ref}, inherit=inherit)

    # Only this task's actually consumed tool continuations are restored. Other
    # task sources remain private unless cited by a bound peer/prerequisite.
    for sent in own_dispatches:
        sources = tools.consumed_sources(db, project, assignment["task_id"], sent["request"]["binding"])
        for ref, source in sources.items():
            include(ref, {ref: source["value"]}, {ref: source["version"]}, set())
    for reply in assignment["peer_replies"].values():
        if reply.get("ref"):
            ref = reply["ref"]
            include(ref, notebook["sources"], notebook["source_versions"], set())

    for parent_id in assignment["depends_on"]:
        parent = state["tasks"][parent_id]
        from . import team_submission_source as submissions
        public_ref = submissions.reference(parent['work_id']) if parent.get('work_id') else None
        uses_public = not own_dispatches or any(public_ref in event['task']['materials'] for event in own_dispatches)
        if uses_public and public_ref in notebook['sources']:
            submissions.require_source(db, project, public_ref, recipient_task_id=assignment['task_id'], current=True)
            inherited.add(public_ref)
            continue
        if allow_pending and parent['state'] != 'returned':
            if set(parent['refs']) - {'_question'} - allowed:
                raise ValueError('dependency evidence is outside assigned material scope')
            for origin in task_dispatches(parent_id):
                require_snapshot(origin['task']['materials'], origin['source_versions'], set())
            progress = notebook['progress'].get('task/' + parent_id)
            if progress:
                values = {ref: notebook['sources'][ref] for ref in progress['source_versions']}
                versions = dict(progress['source_versions'])
                for ref, source in progress['source_scope'].items():
                    values[ref], versions[ref] = source['value'], source['version']
                require_snapshot(values, versions, set())
            source_subject = ws._subject(notebook['project'])
            for binding, raw in db.execute(
                    "SELECT binding,body FROM specialist_rounds WHERE subject=? "
                    "AND json_extract(body,'$.event.op')='tool_source' "
                    "AND json_extract(body,'$.event.task_id')=? ORDER BY seq",
                    (seal(source_subject), parent_id)):
                body = json.loads(raw)
                if seal(body) != binding or body['decision']['subject'] != source_subject:
                    raise ValueError('dependency source original is damaged')
                source = body['event']
                include(source['ref'], {source['ref']: source['value']},
                        {source['ref']: binding}, set(), inherit=False)
            for reply in parent['peer_replies'].values():
                if reply.get('ref'):
                    ref = reply['ref']
                    include(ref, {ref: notebook['sources'][ref]}, {ref: notebook['source_versions'][ref]},
                            set(), inherit=False)
            continue
        work = notebook["work"].get(parent.get("work_id"))
        if (parent["state"] != "returned" or work is None or work["target"] != "task/" + parent_id
                or work["raw"]["reply_hash"] != seal(parent["reply"])):
            raise ValueError("dependency does not identify its exact submitted work")
        snapshot = work["packet"]
        source_scope = work.get("source_scope", {})
        values = dict(snapshot["materials"], **{ref: source["value"] for ref, source in source_scope.items()})
        versions = dict(snapshot["material_versions"], **{ref: source["version"] for ref, source in source_scope.items()})
        # The forwarded prose could draw on every visible input, even when its
        # returned reference list is smaller. Validate the whole input scope.
        require_snapshot(values, versions, set())
        for ref in _reply_references(parent["reply"]):
            include(ref, values, versions, set())
    return inherited


def coordination_reason_projection(db,version,event,materials,source_versions):
    """Owner prose travels only with visibility of its complete actual input."""
    from . import team_owner_work as owner

    receipt = owner.require_result(db,version,event['owner_work_id'],event['owner_step_binding'])
    state = owner.replay(db,version,event['owner_work_id'])
    packet = next(step['packet'] for step in state['steps'] if step['packet']['binding']==event['owner_step_binding'])
    scope = owner.require_input_scope(db,version,packet)
    fingerprint = seal(dict(materials=scope['materials'],source_versions=scope['source_versions']))
    if (receipt['result_binding']!=event['continuation_binding'] or receipt['producer']!=event['producer']
            or receipt['output_kind']!='business_decision' or receipt['value']!=event['decision']
            or packet['business_request_binding']!=event['business_request_binding']
            or fingerprint!=event['input_scope_fingerprint']):
        raise ValueError('owner coordination reason differs from its actual step and complete scope')
    visible = all(materials.get(ref)==value and source_versions.get(ref)==scope['source_versions'][ref]
                  for ref,value in scope['materials'].items())
    value = dict(owner_work_id=event['owner_work_id'],owner_step_binding=event['owner_step_binding'],
        continuation_binding=event['continuation_binding'],business_request_binding=event['business_request_binding'],
        scope_fingerprint=fingerprint,reason_visibility='visible' if visible else 'outside_task_scope')
    if visible:
        value['reason']=event['decision']['reason']
    return value


def dispatch(db, project, task_id):
    """Reserve one durable packet. Retry returns the same packet, not a new attempt."""
    from . import team_dispatch_summary
    with _write(db), team_dispatch_summary.proof_scope(db):
        current = _current(db, project)
        if task_id in current['requests']:
            return current['requests'][task_id]
        state = current['state']
        a = state["tasks"].get(task_id)
        if not a or a["state"] != "ready":
            raise ValueError("role not ready")
        if any(dependency_status(a, state['tasks'][parent_id], parent_id) != 'returned'
               for parent_id in a['depends_on']):
            raise ValueError('task dependency is no longer ready')
        role = a["role"]
        notebook = state["notebook"]
        s = ws.view(db, notebook)
        if a.get("revision"):
            if any(s["source_versions"].get(ref) != version for ref, version in a["revision_sources"].items()):
                raise ValueError("revised assignment evidence changed")
        elif 'task_material_protocol' not in a:
            from .team_supplement_dispatch import registered_refs
            supplements = registered_refs(db, project)
            from . import team_contract_continuation
            contracts = {item['ref'] for item in team_contract_continuation.summary_records(db, project)}
            preparation = _record(db, _subject(project), state['prepare_binding'])['event']
            if seal({key: value for key, value in s["sources"].items()
                     if not key.startswith(ws.DYNAMIC_SOURCE_PREFIXES) and key not in supplements | contracts}) != preparation['material_hash']:
                raise ValueError("round materials changed")
        parents = {k: {f: state["tasks"][k][f] for f in ("role", 'kind', "work_id", "reply")} for k in a["depends_on"]}
        data_parents = [p for p in parents.values() if p['role'] == 'data' and p['kind'] == 'primary' and p['work_id']]
        if data_parents:
            from .team_task_data_facts import submitted_counts, submitted_batches
            for parent in data_parents:
                bindings = db.execute("SELECT binding FROM specialist_rounds WHERE subject=? "
                    "AND json_extract(body,'$.event.op') IN ('collect','repair_success') "
                    "AND json_extract(body,'$.event.work_id')=? LIMIT 2",
                    (seal(_subject(project)), parent['work_id'])).fetchall()
                if len(bindings) != 1:
                    raise ValueError('data parent has no exact submitted execution facts')
                completion = _record(db, _subject(project), bindings[0][0])
                counts = submitted_counts([completion])
                batches = submitted_batches([completion])
                if parent['work_id'] in counts:
                    parent['data_tool_counts'] = counts[parent['work_id']]
                if parent['work_id'] in batches:
                    parent['data_batch_facts'] = batches[parent['work_id']]
        coordination_decisions = []
        selected_coordination = None
        coordination = db.execute("""SELECT binding FROM specialist_rounds WHERE subject=?
            AND json_extract(body,'$.event.op') IN
              ('coordination_decision','coordination_repair_decision',
               'coordination_continuation_decision','coordination_owner_decision')
            AND (json_extract(body,'$.event.task_id')=?
              OR EXISTS(SELECT 1 FROM json_each(json_extract(body,'$.event.decision.dependencies')) AS d
                        WHERE json_extract(d.value,'$.task_id')=?)
              OR EXISTS(SELECT 1 FROM json_each(json_extract(body,'$.event.decision.task_order')) AS t WHERE t.value=?)
              OR EXISTS(SELECT 1 FROM json_each(json_extract(body,'$.event.decision.stopped_task_ids')) AS s WHERE s.value=?))
            ORDER BY seq DESC LIMIT 1""", (seal(_subject(project)), task_id, task_id, task_id, task_id)).fetchone()
        if coordination is not None:
            event = _record(db, _subject(project), coordination[0])['event']
            decision = event['decision']
            affected = ({entry['task_id'] for entry in decision['dependencies']}
                        | set(decision['task_order']) | set(decision['stopped_task_ids']) | {event['task_id']})
            if task_id in affected:
                coordination_decisions.append(dict(case_id=event['case_id'], claim_binding=event['claim_binding'],
                    action=decision['action'], reason=decision['reason'], depends_on=a['depends_on'],
                    priority=state['task_order'].index(task_id)))
                if event['op'] == 'coordination_repair_decision':
                    coordination_decisions[-1]['repair_binding'] = event['repair_binding']
                if event['op'] in ('coordination_continuation_decision','coordination_owner_decision'):
                    selected_coordination = event
                    coordination_decisions[-1].pop('reason')
        assigned_scope = None
        if 'input_scope' in a:
            if 'task_material_protocol' in a:
                publication = _record(db, _subject(project), a['scope_application'])
                if publication['event'].get('input_scope') != a['input_scope']:
                    raise ValueError('current assignment differs from its applied material scope')
                assigned_scope = dict(row=publication, scope=deepcopy(a['input_scope']))
            else:
                assigned_scope = require_input_scope(db, project, task_id)
        selected_scope = None
        if assigned_scope is not None:
            scope=assigned_scope['scope']
            if 'task_material_protocol' in a:
                from . import team_work_assignment
                if a['task_material_protocol'] != team_work_assignment.TASK_MATERIAL_PROTOCOL:
                    raise ValueError('selected materials require their issued task protocol')
                selected = set(a['refs']) | {'_question'} | team_work_assignment.platform_context_refs(scope)
                if not selected <= scope['materials'].keys():
                    raise ValueError('selected materials exceed the applied owner scope')
                scope = dict(materials={ref: scope['materials'][ref] for ref in sorted(selected)},
                    source_versions={ref: scope['source_versions'][ref] for ref in sorted(selected)},
                    input_origins=deepcopy(scope['input_origins']))
                if a.get('revision_sources'):
                    for ref in set(a['refs']) | {'_question'}:
                        source_version = a['revision_sources'].get(ref)
                        if source_version is None or s['source_versions'].get(ref) != source_version:
                            raise ValueError('selected material revision differs from its current workspace source')
                        scope['materials'][ref], scope['source_versions'][ref] = s['sources'][ref], source_version
            if any(s['sources'].get(ref)!=value or s['source_versions'].get(ref)!=scope['source_versions'][ref]
                   for ref,value in scope['materials'].items()):
                raise ValueError('owner assigned task input scope changed')
            selected_scope = scope
        if 'task_material_protocol' in a:
            from . import team_submission_source as submissions
            for parent_id in a['depends_on']:
                if state['tasks'][parent_id]['kind'] == 'primary':
                    source = submissions.publish(db, project, task_id, parent_id)
                    parents[parent_id] = submissions.envelope(source)
            s = ws.view(db, notebook)
        peer_refs = {reply["ref"] for reply in a["peer_replies"].values() if reply.get("ref")}
        peer_refs |= _dependency_peer_refs(db, project, a, state, s, context_scope=selected_scope)
        visible_refs = set(a['refs']) | peer_refs | {'_question'}
        if selected_scope is not None:
            scope = selected_scope
            visible_refs.update(scope['materials'])
        supplement_revision = None
        if a.get('supplement_revision'):
            from .team_supplement_dispatch import require_revision
            revision = require_revision(db, project, task_id, a['supplement_revision']['binding'])
            scope = revision['event']['input_scope']
            if any(s['sources'].get(ref) != value or s['source_versions'].get(ref) != scope['source_versions'][ref]
                   for ref, value in scope['materials'].items()):
                raise ValueError('supplement revision input scope changed')
            visible_refs.update(scope['materials'])
            supplement_revision = deepcopy(a['supplement_revision'])
        if selected_coordination is not None:
            coordination_decisions[-1].update(coordination_reason_projection(db,project,selected_coordination,
                {ref:s['sources'][ref] for ref in visible_refs},{ref:s['source_versions'][ref] for ref in visible_refs}))
        from . import team_consultation
        peer_messages, peer_replies = team_consultation.project_peer_messages(db, project, task_id,
            {ref: s['sources'][ref] for ref in visible_refs}, {ref: s['source_versions'][ref] for ref in visible_refs})
        peer_revision = None
        if a.get('peer_revision'):
            revision = require_peer_revision(db,project,task_id,a['peer_revision']['binding'])
            prior = s['peer_revisions']['task/'+task_id]
            if revision['event']['workspace_binding']!=prior['binding']:
                raise ValueError('peer revision has no exact workspace request')
            peer_revision = dict(a['peer_revision'],prior_submission=prior['reviewed_work'])
        confirmed_assignment = {}
        if a.get('owner_assignment') is not None or 'task_material_protocol' in a:
            from . import team_work_assignment, team_owner_work, team_research_context
            publication = assigned_scope['row']['event']
            if 'task_material_protocol' in a:
                author = _applied_assignment_owner_packet(db, project, assigned_scope['row'])
            else:
                author = team_owner_work.require_known_result(db, project, publication['owner_work_id'], publication['owner_step_binding'])['packet']
            if (team_work_assignment.scope_protocol(author) == team_work_assignment.SCOPE_PROTOCOL
                    or author.get('task_material_protocol')==team_work_assignment.TASK_MATERIAL_PROTOCOL) and author.get('confirmed_research_context') is not None:
                confirmed = author['confirmed_research_context']
                if (confirmed.get('protocol') != team_research_context.PROTOCOL
                        or confirmed.get('project') != author['project'] or confirmed.get('version') != project):
                    raise ValueError('applied owner research context belongs to another topic')
                confirmed_assignment = dict(assignment_scope_protocol=team_work_assignment.SCOPE_PROTOCOL,
                    confirmed_research_context=deepcopy(confirmed))
        from .team_consultation import PEER_PROTOCOL
        method_contract = {}
        if role == 'method' and a['kind']=='primary':
            from .method_validation import owner_task_contract, method_task_contract
            if 'task_material_protocol' in a:
                delivery = json.loads(a['assignment']).get('method_delivery')
                capability = (method_task_contract(delivery, a['input_scope']['materials'])
                              if delivery is not None else None)
            else:
                capability = owner_task_contract(db, project, task_id)
            if capability is not None:
                method_contract = dict(method_task_contract=capability)
        note = ws.current_task_note(db, notebook, task_id=task_id, role=role,
                                    expected_binding=a.get('progress_binding'))
        progress = note['progress'] if note else None
        if progress != a.get('progress'):
            raise ValueError('author note differs from dispatch checkpoint')
        note_fields = dict(task_note_version=note['binding'] if note else None)
        if note and all(ref in visible_refs and s['source_versions'].get(ref) == source_version
                        for ref, source_version in note['evidence_versions'].items()):
            note_fields['allow_note_changes'] = True
        if role == 'data':
            from .team_task_data_facts import task_data_facts, FACT_BASIS
            facts = task_data_facts(db, project, task_id)
            note_fields['data_tool_counts'] = facts['counts']
            note_fields['data_batch_facts'] = facts['batches']
            note_fields['data_fact_basis'] = FACT_BASIS
        from . import team_note_inbox
        inbox = team_note_inbox.for_task(db, project, task_id, role)
        if inbox:
            note_fields['task_inbox_v1'] = {entry['message_id']:entry['state'] for entry in inbox}
        assignment = canonical(dict(task_id=task_id, goal=a["goal"], completion_criteria=a["completion_criteria"], progress_protocol=TASK_PROGRESS_PROTOCOL,
                                    **note_fields,
                                    **method_contract,
                                    **(dict(task_material_protocol=a['task_material_protocol'],
                                           platform_context_refs=sorted(team_work_assignment.platform_context_refs(selected_scope)),
                                           authorized_material_refs=sorted(a['input_scope']['materials']),
                                           material_access='任务附件用于理解原题和交付；附件refs不是数据库使用许可或来源白名单。可自行发现并选用已授权库，实际读取由工具核权限；作者选择结论证据，仍遵守原题和交付中的明确研究约束。')
                                       if 'task_material_protocol' in a else {}),
                                    trial_binding_protocol=specialist_pilot.TRIAL_BINDING_PROTOCOL,
                                    peer_request_protocol=PEER_PROTOCOL,
                                    **confirmed_assignment,
                                    **(dict(supplement_revision=supplement_revision) if supplement_revision else {}),
                                    **(dict(scope_application=a['scope_application'],input_scope_fingerprint=seal(a['input_scope'])) if 'input_scope' in a else {}),
                                    predecessor_task_id=a['predecessor_task_id'], creator_application=a['creator_application'],
                                    successor_spec=a['successor_spec'],
                                    kind=a["kind"], request_id=a.get("request_id"), parent_task_id=a.get('parent_task_id'),parent_origin=a['parent_origin'],
                                    assignment=a["assignment"], pending_team_replies=parents,
                                    peer_revision=peer_revision,
                                    peer_requests=a["peer_requests"], peer_replies=peer_replies, peer_messages=peer_messages,
                                    progress_binding=a.get("progress_binding"), progress=progress,
                                    wake_binding=a.get("wake_binding"), wake_receipt=a.get("wake_receipt"),
                                    coordination_decisions=coordination_decisions,
                                    **(dict(dependency_bindings=dependency_bindings(a,state['tasks'])) if 'review_dependencies' in a else {}),
                                    team_tasks=[{key: state['tasks'][current][key]
                                                 for key in ('task_id', 'role', 'goal', 'state')}
                                                for current in state['task_order']]))
        context = ([] if 'task_material_protocol' in a else
                   ['scope'] if state['phase']=='preparing' else ['scope','delivery'])
        if a['kind'] == 'assistance':
            context = [key for key in context if ws._item_visible(s['items'][key], visible_refs)]
        application_rows = ([assigned_scope['row']] if assigned_scope is not None else [])
        _complete_owner_successor_item(db,project,task_id,application_rows,state)
        task = ws.task(db, notebook, role, "task/" + task_id, visible_refs,
                       assignment, context=context)
        frozen = {}
        if a["kind"] == "assistance":
            from . import team_consultation
            consultation_record = team_consultation.view(db, project, a["request_id"])
            packet = specialist_pilot.peer_packet(role, dict(question_version=task["binding"], question=task["question"],
                minimum_delivery=canonical(dict(assignment=assignment, peer_request=consultation_record["request"])),
                materials=task["materials"]), trial_binding_protocol=roles.trial_protocol(task), peer_request_protocol=roles.peer_protocol(task),progress_protocol=TASK_PROGRESS_PROTOCOL)
            packet = json.loads(canonical(packet))
            selected = {"data": ("K2",), "method": ("K3",), "clarification": ("K1",),
                        "challenge": ("K4",), "display": ("K4",)}.get(role, ())
            request = dict(prepare_skill_messages(packet, selected), external_allowed=False, authorized_to_execute=False)
            frozen = dict(peer_packet=packet)
        elif role == "method":
            methods = [m["method_id"] for m in method_catalogue()["items"]]
            base, scope_refs = roles._packet(db, task, methods, "scope" if "scope" in task["context"] else None)
            # Pending work can disclose recheck conditions; it is not an adopted finding.
            pending_data = {key: parent for key, parent in parents.items() if parent["role"] == "data" and parent['kind'] == 'primary'}
            method_inputs = dict(base["inputs"], catalogue_is_admission=False, pending_data=pending_data)
            if 'dataset' in a['refs'] and json.loads(s['sources']['dataset']).get('role_design') is True:
                method_inputs['role_design_refs'] = sorted(set(task['materials']) - {'_question'})
            if "intraday_catalogue" in a["refs"]:
                directory = json.loads(s["sources"]["intraday_catalogue"])
                if any(r.get("reading_contract", {}).get("read_operation") == "minute_window"
                       for r in directory["partitions"]):
                    method_inputs["intraday_recipe_review"] = True
            packet = specialist_pilot.packet(role, method_inputs, trial_binding_protocol=roles.trial_protocol(task),
                confirmed_research_context=base.get('confirmed_research_context'), peer_request_protocol=roles.peer_protocol(task),progress_protocol=TASK_PROGRESS_PROTOCOL)
            # Wire JSON preserves object order; use the journal's order before sealing the wire.
            packet = json.loads(canonical(packet))
            request = dict(prepare_skill_messages(packet, ("K3",)), external_allowed=False, authorized_to_execute=False)
            frozen = dict(method_packet=packet, scope_refs=scope_refs)
        else:
            request = roles.prepare(db, task, ("K2",) if role == "data" else ())
        if "binding" not in request:
            raise ValueError("unexpected pre-existing role work")
        from .peer_material_wire_projection import inputs as public_inputs
        from .team_rejection import _current_role_context
        visible = public_inputs(json.loads(request['messages'][1]['content']), role=role,
            source_inputs=packet['inputs'] if role == 'method' else None)
        visible = _current_role_context(dict(role_inputs=visible))['role_inputs']
        request['messages'][1]['content'] = canonical(visible)
        request['manifest']['wire_hash'] = seal(request['messages'])
        request['binding'] = seal(request['manifest'])
        request.update(task_id=task_id, role=role, kind=a["kind"])
        request['peer_material_wire_protocol'] = 'peer_material_opinions_v1'
        from ..api import research_team_tools as tools
        request['tool_receipt_wire_protocol'] = tools.TOOL_RECEIPT_WIRE_PROTOCOL
        request['tool_instructions'] = tools.freeze_instructions(role, request)
        if role == 'data' and a['kind'] == 'primary':
            from .data_reference_purposes import capture
            request['reference_purposes'] = capture(db, project, task['materials'], notebook=s)
        reconciliation = a.get('transport_reconciliation')
        if reconciliation:
            event = reconciliation['event']
            old = _record(db, _subject(project), event['dispatch_binding'])['event']
            if request['manifest']['wire_hash'] == old['request']['manifest']['wire_hash']:
                raise ValueError('technical continuation requires a changed reviewed wire protocol')
            request['transport_reconciliation_binding'] = reconciliation['binding']
        _append_dispatch(db, project, current, dict(op="dispatch", task_id=task_id, role=role, task=task, request=request,
                                      source_versions={ref: s["source_versions"][ref] for ref in task["materials"]},
                                      **frozen))
        return request


UNRESERVED_TRANSPORT_ERROR = "专员未成功返回（OperationalError），未重试。"
LOCAL_SCOPE_TRANSPORT_ERROR = "专员未成功返回（ValueError），未重试。"


def _unreserved_transport_proof(rows, job):
    from ..api import research_team_tools as tools
    from ..api.research_role_transport import task_ticket

    task_id, role, binding = (job[key] for key in ("task_id", "role", "binding"))
    dispatches = [row for row in rows if row["event"]["op"] == "dispatch"
                  and row["event"]["task_id"] == task_id and row["event"]["request"]["binding"] == binding]
    failures = [row for row in rows if row["event"]["op"] == "collect"
                and row["event"]["task_id"] == task_id and row["event"]["binding"] == binding]
    if len(dispatches) != 1 or len(failures) != 1:
        raise ValueError("unreserved recovery requires the exact dispatch and first failure")
    sent, failure = dispatches[0], failures[0]
    failed = failure["event"]
    if (sent["event"] != _sent(rows, task_id) or rows.index(sent) >= rows.index(failure)
            or set(failed) != {"op", "task_id", "role", "binding", "reply", "error", "work_id", "seen_peer_messages"}
            or failed["role"] != role or failed["error"] not in (
                UNRESERVED_TRANSPORT_ERROR, LOCAL_SCOPE_TRANSPORT_ERROR)
            or job["error"] != failed["error"] or any(failed[key] is not None
                for key in ("reply", "work_id", "seen_peer_messages"))):
        raise ValueError("unreserved recovery requires a transport failure without a business result")
    request = sent["event"]["request"]
    if request["role"] != role or request["task_id"] != task_id:
        raise ValueError("unreserved recovery differs from the dispatched role")
    project = rows[0]["event"]["project"]
    version = rows[0]["decision"]["subject"][1]
    return dict(protocol="unreserved_role_transport_v1", dispatch_binding=sent["binding"],
                collect_binding=failure["binding"], request_binding=binding,
                ticket=task_ticket(project, version, request), wire_hash=seal(tools.messages(role, request)))


def recover_once(db, project, task_id, *, expected_head, binding, require_unreserved=None):
    """Claim a failed role once, without rebuilding or sending its request."""
    from .team_dispatch_summary import _saved
    with _write(db):
        rows = _history(db, project)
        state = _state(rows)
        if state["head"] != expected_head:
            raise ValueError("round head changed")
        job = state["tasks"].get(task_id)
        if not job or job["state"] != "failed" or job.get("recovered"):
            raise ValueError("role not eligible for recovery")
        request = _sent(rows, task_id)["request"]
        if request["binding"] != binding:
            raise ValueError("unbound recovery request")
        if _saved(db, project) is not None:
            raise ValueError("round already summarized")
        event = dict(op="recover", task_id=task_id, binding=binding)
        if require_unreserved is not None:
            proof = _unreserved_transport_proof(rows, job)
            sent = _sent(rows, task_id)
            roles._require_current(db, sent["task"])
            if job["kind"] == "assistance":
                from . import team_consultation
                team_consultation.require_assignee(db, project, job["request_id"], task_id)
            if require_unreserved(deepcopy(request), deepcopy(proof)) is not True:
                raise ValueError("original role ticket is not proven unreserved")
            event["unreserved"] = proof
        _append(db, project, rows, event)
        return request


from .team_execution_errors import RoleContractRejected


class ObservationBasisRejected(RoleContractRejected):
    def __init__(self, refs):
        message = 'observations cite evidence that supports limits or design only'
        if {'_question', 'alignment'} & set(refs):
            message = 'research intent is not observational evidence'
        elif any(ref.startswith('peer:') for ref in refs):
            message = 'research intent relayed by a peer is not observational evidence'
        super().__init__(message)
        self.refs = frozenset(refs)


def require_observation_basis(db, project, task_id, reply):
    """The same provenance boundary applies to original finals and their repairs."""
    job = status(db, project)['tasks'][task_id]
    if job['role'] != 'data' or not isinstance(reply, dict) or reply.get('observed') is None:
        return
    refs = reply.get('refs')
    if not isinstance(refs, list) or not all(isinstance(ref, str) for ref in refs):
        return  # The role parser reports malformed reference fields.
    notebook = ws.view(db, status(db, project)['notebook'])
    invalid = ({'_question', 'alignment'} & set(refs)) | (set(refs)-notebook['sources'].keys())
    if job['kind'] == 'primary':
        from .team_consultation import has_material_basis

        invalid.update(ref for ref in refs if ref not in invalid and not has_material_basis(db, project, ref))
    if invalid:
        raise ObservationBasisRejected(invalid)


def collect(db, project, task_id, *, binding, reply=None, error=None, rejected_reply=None, producer=None, receipt_kind=None):
    from .team_execution_errors import PlatformExecutionBlocked
    from .method_validation import MethodEvidenceError
    try:
        return _collect(db, project, task_id, binding=binding, reply=reply, error=error,
                        rejected_reply=rejected_reply, producer=producer, receipt_kind=receipt_kind)
    except (PlatformExecutionBlocked, RoleContractRejected, MethodEvidenceError):
        raise
    except Exception as failure:
        raise PlatformExecutionBlocked('role_receipt_binding_invalid') from failure


def _collect(db, project, task_id, *, binding, reply=None, error=None, rejected_reply=None, producer=None, receipt_kind=None):
    """Accept one bound fixed-schema reply or explicit failure. Never synthesize or retry it."""
    if (reply is None) == (error is None) or (error is not None and
            (not isinstance(error, str) or not error.strip() or len(error) > 2000)) or (
            rejected_reply is not None and (error is None or not isinstance(rejected_reply, dict))):
        raise ValueError("provide a reply or an explicit error")
    if receipt_kind is not None:
        shapes = {'provider_format': {'provider_format_rejection'}, 'repeated_tool_intent': {'tool_request'}}
        if error is None or not isinstance(rejected_reply, dict) or shapes.get(receipt_kind) != set(rejected_reply):
            raise ValueError('invalid role rejection receipt identity')
        if receipt_kind == 'repeated_tool_intent':
            from app.api.research_team_tools import require_repeated_tool
            require_repeated_tool(db, project, task_id, binding, rejected_reply, producer)
    with _write(db):
        rows = _history(db, project)
        state = _state(rows)
        sent = _sent(rows, task_id)
        if not sent or sent["request"]["binding"] != binding:
            raise ValueError("unbound role receipt")
        job = state["tasks"][task_id]
        role = job["role"]
        if job["state"] != "dispatched":
            if canonical([job["reply"], job["error"]]) != canonical([reply, error]):
                raise ValueError("conflicting receipt")
            if error is not None:
                previous = next((row['event'] for row in reversed(rows) if row['event']['op'] == 'collect'
                                 and row['event']['task_id'] == task_id), None)
                if previous and (previous.get('rejected_reply') != rejected_reply
                                 or previous.get('rejected_producer') != producer
                                 or previous.get('receipt_kind') != receipt_kind):
                    raise ValueError('conflicting rejected reply or producing receipt')
            return state
        roles._require_current(db, sent['task'])
        work_id = None
        if error is None:
            if not isinstance(reply, dict):
                raise RoleContractRejected('role response must be a JSON object')
            require_observation_basis(db, project, task_id, reply)
            from .method_validation import require_recommendation
            from pydantic import ValidationError
            try:
                require_recommendation(db, project, task_id, reply)
            except ValidationError as invalid:
                raise RoleContractRejected('method response violates its issued contract') from invalid
            receipt = dict(binding=binding, raw=reply, hash=seal(reply))
            messages = sent["request"]["messages"]
            selected = sent["request"]["manifest"]["skills"]
            from ..api import research_team_tools as tools
            source_scope = tools.consumed_sources(db, project, task_id, binding)
            if isinstance(producer, dict) and producer.get('slot') == 'method_harness':
                from . import method_harness_transport as harness
                harness.require_producer(producer)
                if role != 'method' or producer['source_scope'] != source_scope:
                    raise ValueError('method SDK producer differs from exact consumed sources')
                packet = harness.reply_packet(db, project, sent)
                work = roles.submit_tool(db, sent['task'], packet, sent.get('scope_refs', []),
                    receipt=receipt, producer=producer, issued_packet=packet,
                    basis_item='scope' if job['kind'] == 'primary' else None)
            elif source_scope:
                if (not isinstance(producer, dict)
                        or set(producer) != {"slot", "ticket", "wire_hash", "tool_turn", "source_scope"}
                        or producer["slot"] != "tool_" + role or producer["source_scope"] != source_scope):
                    raise ValueError("tool completion requires its actual producing receipt and exact source scope")
                packet = tools.completion_packet(db, project, sent, producer["tool_turn"])
                work = roles.submit_tool(db, sent["task"], packet, sent.get("scope_refs", []),
                    receipt=receipt, producer=producer, issued_packet=packet,
                    basis_item="scope" if role == "method" and job["kind"] == "primary" else None)
            elif producer is not None:
                raise ValueError("tool producer has no consumed evidence for this request")
            elif job["kind"] == "assistance":
                work = roles.submit_peer(db, sent["task"], sent["peer_packet"], selected,
                                         receipt=receipt, sent_messages=messages, issued_dispatch=sent)
            elif role == "method":
                if "method_packet" not in sent:
                    raise ValueError("dispatch lacks a frozen method catalogue")
                roles._require_current(db, sent["task"])
                work = roles._submit_packet(db, sent["task"], sent["method_packet"], sent["scope_refs"],
                                            selected, receipt, messages, "scope", issued_dispatch=sent)
            else:
                work = roles.submit(db, sent["task"], selected, receipt=receipt, sent_messages=messages, issued_dispatch=sent)
            work_id = work["id"]
        messages_seen = ({request_id:[message['message_id'] for message in messages] for request_id,messages in
                          json.loads(sent['task']['assignment'])['peer_messages'].items()} if work_id is not None else None)
        event = dict(op="collect", task_id=task_id, role=role, binding=binding, reply=reply, error=error, work_id=work_id,
                     seen_peer_messages=messages_seen)
        if rejected_reply is not None:
            event.update(rejected_reply=rejected_reply, rejected_producer=producer, binding=binding)
        if receipt_kind is not None:
            event['receipt_kind'] = receipt_kind
        _append(db, project, rows, event)
        if job["kind"] == "assistance" and error is None:
            from . import team_consultation
            team_consultation.publish_answer(db, project, task_id)
        elif job["kind"] == "assistance":
            from . import team_consultation
            team_consultation.publish_failure(db, project, task_id)
        return status(db, project)
