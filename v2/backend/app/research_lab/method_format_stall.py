"""Read a terminal SDK format stall from its actual task and paid protocol facts.

This is a distinct source adapter, not a fabricated primary rejection family.
It never repairs JSON, rewrites a receipt, or counts a failure as a formal reply.
"""
from pathlib import Path
import json

from . import dialogue, method_harness_transport as protocol, method_transport_recovery
from . import specialist_rounds, team_dispatch as dispatch
from .planning import seal


STAGE = 'method_format'


def _root(db):
    path = getattr(db, 'source_path', None)
    if path is None:
        path = next((name for _, label, name in db.execute('PRAGMA database_list')
                     if label == 'main'), None)
    if not path:
        raise ValueError('SDK stall proof requires its persisted workspace')
    return Path(path).resolve().parent


def _node(issued):
    # Protocol step and format feedback are transport-attempt context. All task,
    # transcript, tool contract, projection and repair inputs remain exact.
    return seal(dict(initial_messages=issued['initial_messages'], context={
        key: value for key, value in issued['context'].items()
        if key not in ('step', 'format_feedback')}))


def _subject_rows(db, version, task_id, binding):
    subjects = []
    for body, in db.execute('SELECT body FROM specialist_rounds WHERE seq=1 ORDER BY rowid'):
        subject = json.loads(body)['decision']['subject']
        if (len(subject) == 6 and subject[0] == protocol.PROTOCOL
                and subject[2] == version and subject[4:] == [task_id, binding]):
            subjects.append(subject)
    if len(subjects) != 1:
        raise ValueError('SDK stall requires one exact original task protocol')
    subject, = subjects
    return subject, specialist_rounds.history(db, subject)


def _position(db, binding):
    row = db.execute('SELECT rowid FROM specialist_rounds WHERE binding=?', (binding,)).fetchone()
    if row is None:
        raise ValueError('SDK stall source record is missing')
    return row[0]


def _verified(db, version, sent):
    from app.api.research_role_transport import _method_format_code

    packet = sent['request']
    subject, rows = _subject_rows(db, version, sent['task_id'], packet['binding'])
    _, project, actual_version, chain, task_id, binding = subject
    if (actual_version != version or packet['task_id'] != task_id
            or sent['task']['role'] != 'method' or packet.get('kind') != 'primary'):
        raise ValueError('SDK stall belongs to another task or review')
    if not rows or rows[-1]['event']['op'] != 'failure':
        raise ValueError('SDK task has no terminal format failure')
    requests, terminal, failures = {}, set(), []
    with dialogue.connection(_root(db)) as ledger:
        for row in rows:
            event = row['event']
            step = event['step']
            if event['op'] == 'request':
                if step != len(requests) or step and step - 1 not in terminal:
                    raise ValueError('SDK stall protocol has an unresolved model step')
                issued = event['request']
                context = issued['context']
                if (any(context.get(key) != value for key, value in dict(
                        protocol=protocol.PROTOCOL, project=project, review_version=version,
                        chain=chain, task_id=task_id, task_binding=binding, step=step).items())
                        or issued['ticket'] != seal([protocol.PROTOCOL, project, version,
                                                    task_id, binding, step])
                        or issued['wire_hash'] != seal(protocol.wire_packet(issued))):
                    raise ValueError('SDK stall request identity changed')
                requests[step] = issued
                continue
            if event['op'] not in ('response', 'failure') or step not in requests or step in terminal:
                raise ValueError('SDK stall protocol has an invalid terminal record')
            terminal.add(step)
            issued = requests[step]
            attempt = method_transport_recovery.resolve(ledger, project, issued['ticket'],
                chain=chain, wire=protocol.wire_packet(issued))
            if attempt is None or attempt.get('pending') is not None:
                raise ValueError('SDK stall lacks its reconciled original paid receipt')
            result = attempt['result']
            if event['op'] == 'failure':
                if (event['ticket'] != issued['ticket'] or event['receipt_hash'] != seal(result)
                        or event['code'] not in ('invalid_json', 'invalid_envelope')
                        or event['code'] != _method_format_code(result, issued)):
                    raise ValueError('SDK stall diagnosis differs from its original receipt')
                failures.append((row, _node(issued), event['code']))
            else:
                if result.get('status') != 'returned':
                    raise ValueError('SDK response has no successful original receipt')
                raw = dict(content=result.get('content'), tool_calls=result.get('tool_calls') or [])
                if issued['context'].get('reply_protocol') != protocol.NATIVE_REPLY_PROTOCOL:
                    raw = json.loads(result['content'])
                if event['raw'] != raw:
                    raise ValueError('SDK response changed from its original paid value')
    last = failures[-1]
    repeated = [row for row, node, code in failures if (node, code) == last[1:]]
    if len(repeated) < 2 or rows[-1]['binding'] != last[0]['binding']:
        raise ValueError('SDK stall requires repeated diagnosis at the same unchanged node')
    return project, chain, last[0], repeated, [row for row, _, _ in failures]


def family(db, version, source):
    """Return a verified terminal source view, also for historical stop/replace replay."""
    if (not isinstance(source, dict) or set(source) != {
            'stage', 'request_binding', 'terminal_result_binding', 'terminal_status'}
            or source['stage'] != STAGE or source['terminal_status'] != 'no_progress'):
        raise ValueError('invalid SDK format terminal source')
    rows = dispatch._history(db, version)
    if not rows:
        raise ValueError('SDK stall has no original dispatch')
    project = rows[0]['event']['project']
    matches = [row['event'] for row in rows if row['event']['op'] == 'dispatch'
        and seal(['precompute_team_task', project, version, row['event']['task_id'],
                  row['event']['request']['binding']]) == source['request_binding']]
    if len(matches) != 1:
        raise ValueError('SDK stall has no unique original task ticket')
    sent, = matches
    task = sent['task']
    actual_project, chain, failure, repeated, all_failures = _verified(db, version, sent)
    if actual_project != project or failure['binding'] != source['terminal_result_binding']:
        raise ValueError('SDK stall terminal identity changed')
    collects = [row for row in rows if row['event']['op'] == 'collect'
        and row['event']['task_id'] == sent['task_id']
        and row['event'].get('binding') == sent['request']['binding']
        and row['event'].get('error') is not None and row['event'].get('work_id') is None
        and row['event'].get('reply') is None]
    if len(collects) != 1 or _position(db, collects[0]['binding']) <= _position(db, failure['binding']):
        raise ValueError('SDK stall has no exact subsequent failed-task collection')
    from app.api import research_team_tools as tools
    scope = tools.consumed_sources(db, version, sent['task_id'], sent['request']['binding'])
    origin = dict(project=project, task_id=sent['task_id'], role='method', kind='primary',
        request_binding=sent['request']['binding'],
        materials=dict(task['materials'], **{ref: item['value'] for ref, item in scope.items()}),
        source_versions=dict(sent['source_versions'], **{ref: item['version'] for ref, item in scope.items()}))
    return dict(stage=STAGE, status='no_progress', origin=origin,
        result=dict(binding=failure['binding']),
        sdk_context=dict(project=project,version=version,chain=chain,packet=sent['request'],failures=all_failures),
        safe_errors=dict(code=failure['event']['code'], task_kind='primary',
            instruction='Repeated SDK format failures at the same task input and tool contract; research capability is not exhausted.',
            failure_refs=[row['binding'] for row in repeated],
            receipt_hashes=[row['event']['receipt_hash'] for row in repeated],
            tickets=[row['event']['ticket'] for row in repeated]))


def pending_sources(db, version):
    """Discover only failed method primaries with exact terminal SDK evidence."""
    rows = dispatch._history(db, version)
    if not rows:
        return []
    state, result = dispatch.status(db, version), []
    project = rows[0]['event']['project']
    for task in state['tasks'].values():
        if task['role'] != 'method' or task['kind'] != 'primary' or task['state'] != 'failed':
            continue
        sent = dispatch._sent(rows, task['task_id'])
        if sent is None or task.get('binding') != sent['request']['binding']:
            continue
        # Other failures remain the responsibility of their own source adapters.
        subjects = []
        for body, in db.execute('SELECT body FROM specialist_rounds WHERE seq=1 ORDER BY rowid'):
            subject = json.loads(body)['decision']['subject']
            if (len(subject) == 6 and subject[0] == protocol.PROTOCOL and subject[2] == version
                    and subject[4:] == [task['task_id'], task['binding']]):
                subjects.append(subject)
        if not subjects:
            continue
        if len(subjects) != 1:
            raise ValueError('ambiguous SDK format stall task protocol')
        history = specialist_rounds.history(db, subjects[0])
        if not history or history[-1]['event']['op'] != 'failure':
            continue
        requests = {row['event']['step']: row['event']['request'] for row in history
                    if row['event']['op'] == 'request'}
        final = history[-1]['event']
        if final['step'] not in requests:
            raise ValueError('SDK terminal failure has no original request')
        final_node = _node(requests[final['step']])
        matching = [row for row in history if row['event']['op'] == 'failure'
                    and row['event']['code'] == final['code']
                    and row['event']['step'] in requests
                    and _node(requests[row['event']['step']]) == final_node]
        if len(matching) < 2:
            continue
        source = dict(stage=STAGE, request_binding=seal(['precompute_team_task', project,
            version, task['task_id'], task['binding']]),
            terminal_result_binding=history[-1]['binding'], terminal_status='no_progress')
        family(db, version, source)
        result.append(source)
    return result
