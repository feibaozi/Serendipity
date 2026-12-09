"""Operator-attested technical continuation of one locally unsent role request.

The operator establishes the historical no-send fact. Replay reports are local
supporting evidence, not an automatic proof that a past network send was absent.
This record grants no model, data, or computation permission.
"""
import getpass
import json

from .planning import seal


PROTOCOL = 'method_dependency_opinions_v1'
OP = 'engineering_transport_reopen'


def _attestation(value):
    fields = {'kind', 'operator', 'confirmed_historical_local_rejection', 'original_ticket',
              'wire_hash', 'wrapper_sha256', 'proof_report_hash', 'original_sender_calls',
              'before_send_calls', 'observed_send_boundary', 'explanation'}
    if (not isinstance(value, dict) or set(value) != fields
            or value['kind'] != 'engineering_operator_attestation'
            or not isinstance(value['operator'], str) or not value['operator'].strip()
            or value['confirmed_historical_local_rejection'] is not True
            or value['observed_send_boundary'] is not False
            or any(type(value[key]) is not int or value[key] != 0
                   for key in ('original_sender_calls', 'before_send_calls'))
            or not isinstance(value['explanation'], str) or not value['explanation'].strip()
            or len(value['explanation']) > 2000):
        raise ValueError('explicit operator attestation of historical non-send is required')
    for key in ('original_ticket', 'wire_hash', 'wrapper_sha256', 'proof_report_hash'):
        if (not isinstance(value[key], str) or len(value[key]) != 64
                or any(char not in '0123456789abcdef' for char in value[key])):
            raise ValueError('operator evidence must use exact content fingerprints')


def validate_event(rows, event):
    """Replay only the recorded exact local continuation, never infer no-send."""
    from . import team_dispatch as dispatch
    keys = {'op', 'project', 'review_version', 'task_id', 'dispatch_binding', 'request_binding',
            'original_ticket', 'grant_id', 'chain_id', 'input_hash', 'result_hash',
            'source_versions', 'attestation', 'outbound_protocol', 'authorized_to_execute',
            'model_permission_granted', 'material_permission_granted'}
    if not isinstance(event, dict) or set(event) != keys or event['op'] != OP:
        raise ValueError('invalid engineering transport reconciliation event')
    _attestation(event['attestation'])
    sent = dispatch._sent(rows, event['task_id'])
    matching = [row for row in rows if row['binding'] == event['dispatch_binding']]
    if (len(matching) != 1 or matching[0]['event'] != sent or sent is None
            or event['review_version'] != rows[0]['decision']['subject'][1]
            or event['project'] != rows[0]['event']['project']
            or event['request_binding'] != sent['request']['binding']
            or event['source_versions'] != sent['source_versions']
            or event['outbound_protocol'] != PROTOCOL
            or event['original_ticket'] != seal(['precompute_team_task', event['project'],
                event['review_version'], event['task_id'], event['request_binding']])
            or event['attestation']['original_ticket'] != event['original_ticket']
            or event['attestation']['wire_hash'] != event['input_hash']
            or any(event[key] is not False for key in ('authorized_to_execute',
                'model_permission_granted', 'material_permission_granted'))):
        raise ValueError('engineering continuation differs from its actual original dispatch')
    if any(row['event']['op'] == OP and row['event']['original_ticket'] == event['original_ticket'] for row in rows):
        raise ValueError('original transport already has a technical continuation')


def _original_transport(ledger, project, original_ticket, grant_id, attestation, sent):
    links = ledger.execute('SELECT chain_id,grant_id,round_number FROM chain_model_links '
        'WHERE project_id=? AND request_key=?', (project, original_ticket)).fetchall()
    receipts = ledger.execute('SELECT r.grant_id,r.input_document,r.result,g.document '
        'FROM model_receipts r JOIN model_grants g USING(grant_id) '
        'WHERE r.request_key=?', (original_ticket,)).fetchall()
    if len(links) != 1 or len(receipts) != 1:
        raise ValueError('one exact linked original transport receipt required')
    chain, linked_grant, round_number = links[0]
    receipt_grant, wire_text, result_text, grant_text = receipts[0]
    wire, result, grant = map(json.loads, (wire_text, result_text, grant_text))
    from app.api.research_team_tools import messages
    expected_wire = messages(sent['role'], sent['request'])
    purpose = 'precompute_team:' + sent['role']
    if (linked_grant != grant_id or receipt_grant != grant_id or round_number != 1
            or grant['grant_id'] != grant_id or grant['project_id'] != project
            or grant['chain_id'] != chain or grant['round_number'] != 1
            or grant['purpose'] != purpose or grant['protocol_id'] != purpose
            or grant['mode'] != 'live' or grant['external_allowed'] is not True
            or wire != expected_wire or grant.get('prompt_hash') != seal(expected_wire[0]['content'])
            or grant['packet_hash'] != seal(wire) or seal(wire) != attestation['wire_hash']
            or result['request_key'] != original_ticket or result['mode'] != 'live'
            or result['status'] != 'unknown' or result.get('error_type') != 'ValueError'
            or result.get('http_status') is not None or result.get('elapsed_ms') is not None
            or ('transport_phase' in result and result['transport_phase'] != 'local_pre_send_rejected')
            or any(result.get(key) is not None for key in
                   ('content', 'model', 'request_id', 'usage', 'understanding', 'finish_reason'))):
        raise ValueError('original receipt is outside the attested local rejection')
    return chain, wire, result


def reopen(db, ledger, version, *, project, task_id, expected_head, original_ticket,
           grant_id, attestation, outbound_protocol=PROTOCOL):
    """Append one operator-attested reopen; caller owns journal/ledger transactions."""
    from . import team_dispatch as dispatch
    _attestation(attestation)
    if attestation['operator'] != getpass.getuser():
        raise ValueError('attestation must identify the current local operator')
    with dispatch._write(db):
        rows = dispatch._history(db, version)
        previous = [row for row in rows if row['event']['op'] == OP
                    and row['event']['original_ticket'] == original_ticket]
        if previous:
            row, = previous
            event = row['event']
            if ((event['project'], event['task_id'], event['grant_id'], event['attestation'], event['outbound_protocol'])
                    != (project, task_id, grant_id, attestation, outbound_protocol)):
                raise ValueError('conflicting technical continuation for the original ticket')
            return require_record(db, ledger, version, row['binding'])['binding']
        state = dispatch._state(rows)
        job = state['tasks'].get(task_id)
        if state['head'] != expected_head or job is None or job['state'] != 'dispatched':
            raise ValueError('current outstanding dispatched role required')
        sent = dispatch._sent(rows, task_id)
        if sent is None or sent['role'] != 'method':
            raise ValueError('reviewed dependency-opinion protocol requires its method dispatch')
        dispatch_row, = [row for row in rows if row['event'] == sent]
        chain, wire, result = _original_transport(ledger, project, original_ticket, grant_id, attestation, sent)
        event = dict(op=OP, project=project, review_version=version, task_id=task_id,
            dispatch_binding=dispatch_row['binding'], request_binding=sent['request']['binding'],
            original_ticket=original_ticket, grant_id=grant_id, chain_id=chain,
            input_hash=seal(wire), result_hash=seal(result), source_versions=sent['source_versions'],
            attestation=attestation, outbound_protocol=outbound_protocol,
            authorized_to_execute=False, model_permission_granted=False, material_permission_granted=False)
        validate_event(rows, event)
        dispatch.roles._require_current(db, sent['task'])
        dispatch._append(db, version, rows, event)
        return dispatch._history(db, version)[-1]['binding']


def require_record(db, ledger, version, binding):
    """Recheck the actual source record and its original ledger, without permission grants."""
    from . import team_dispatch as dispatch
    rows = dispatch._history(db, version)
    matches = [index for index, row in enumerate(rows) if row['binding'] == binding]
    if len(matches) != 1:
        raise ValueError('actual engineering continuation source required')
    index, = matches
    row = rows[index]
    event = row['event']
    validate_event(rows[:index], event)
    sent = dispatch._sent(rows[:index], event['task_id'])
    chain, wire, result = _original_transport(ledger, event['project'], event['original_ticket'],
        event['grant_id'], event['attestation'], sent)
    if (event['chain_id'] != chain or event['input_hash'] != seal(wire)
            or event['result_hash'] != seal(result)):
        raise ValueError('original ledger differs from the recorded technical continuation')
    return row


def submit(root, project, *, review_version, task_id, expected_head, original_ticket, grant_id, attestation):
    """Record a local owner's technical reconciliation through the original review."""
    from contextlib import closing
    import sqlite3
    from app.api import research_team_round as review, research_team_worker as worker
    from . import dialogue, project_closure, team_model_authorization
    dialogue.read_dialogue(root, project)
    if project_closure.status(root, project)['closed']:
        raise ValueError('project is closed')
    _, _, actual_version, path = review.context(root, project)
    if actual_version != review_version or not path.is_file() or path.is_symlink():
        raise ValueError('current original research review required')
    with closing(sqlite3.connect(path)) as db, db, dialogue.connection(root) as ledger:
        db.execute('BEGIN IMMEDIATE')
        ledger.execute('BEGIN')
        links = ledger.execute('SELECT chain_id FROM chain_model_links WHERE project_id=? AND request_key=?',
            (project, original_ticket)).fetchall()
        if len(links) != 1:
            raise ValueError('one original chain link required')
        chain, = links[0]
        doc, _ = team_model_authorization._scope(ledger, chain, project, current=True)
        jobs = worker._rows(root, 'project_id=? AND review_version=?', (project, review_version))
        if (doc['owner'] != getpass.getuser() or len(jobs) != 1
                or jobs[0]['chain_id'] != chain or jobs[0]['round_number'] != 1):
            raise ValueError('current local owner and original research job required')
        binding = reopen(db, ledger, review_version, project=project, task_id=task_id,
            expected_head=expected_head, original_ticket=original_ticket, grant_id=grant_id,
            attestation=attestation)
        require_record(db, ledger, review_version, binding)
        return dict(binding=binding, state='recorded', authorized_to_execute=False)
