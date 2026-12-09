"""Append-only reconciliation of a proven local SDK model send rejection."""
from copy import deepcopy
import getpass
import json

from .planning import ResearchWorkspace, canonical, seal
from .owner_transport_recovery import _local


def _require_local_source(result, evidence):
    if evidence.get('kind') != 'engineering_sdk_reserved_worker_exit_v1':
        return _local(result)
    fingerprint = evidence.get('artifact_sha256')
    if (result.get('status') != 'unknown' or result.get('mode') != 'live'
            or result.get('transport_phase') != 'reserved'
            or any(result.get(key) is not None for key in
                   ('http_status','elapsed_ms','content','request_id','usage','model','understanding','finish_reason'))
            or evidence.get('before_send_called') is not False
            or evidence.get('upstream_send_called') is not False
            or evidence.get('consumer_terminal') is not True
            or type(evidence.get('consumer_exit_code')) is not int
            or type(evidence.get('consumer_session_id')) is not int
            or evidence['consumer_session_id'] <= 0
            or not isinstance(fingerprint, str) or len(fingerprint) != 64
            or any(c not in '0123456789abcdef' for c in fingerprint)):
        raise ValueError('terminal worker and exact untransported reservation evidence required')


def _schema(db):
    db.execute('CREATE TABLE IF NOT EXISTS method_transport_recovery_sources '
        '(binding TEXT PRIMARY KEY, project TEXT NOT NULL, ticket TEXT NOT NULL, '
        'parent_grant TEXT NOT NULL UNIQUE, document TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS method_transport_recovery_bindings '
        '(source_binding TEXT PRIMARY KEY, grant_id TEXT NOT NULL UNIQUE)')


def _record(db, project, ticket, grant_id):
    rows = db.execute('SELECT l.chain_id,l.round_number,r.result,r.input_document,g.document,g.revoked '
        'FROM chain_model_links l JOIN model_grants g USING(grant_id) '
        'JOIN model_receipts r ON r.grant_id=l.grant_id AND r.request_key=l.request_key '
        'WHERE l.project_id=? AND l.request_key=? AND l.grant_id=?', (project,ticket,grant_id)).fetchall()
    if len(rows) != 1:
        raise ValueError('one exact SDK transport attempt required')
    chain, number, result, wire, grant, revoked = rows[0]
    result, wire, grant = map(json.loads, (result, wire, grant))
    purpose = 'precompute_team:method_harness'
    if (grant.get('project_id') != project or grant.get('chain_id') != chain
            or grant.get('grant_id') != grant_id or grant.get('round_number') != number or number != 1
            or grant.get('purpose') != purpose or grant.get('protocol_id') != purpose
            or grant.get('packet_hash') != seal(wire) or grant.get('external_allowed') is not True
            or grant.get('mode') != 'live' or result.get('request_key') != ticket):
        raise ValueError('misbound SDK transport attempt')
    return dict(link=(chain,grant_id,number),result=result,wire=wire,grant=grant,revoked=revoked)


def resolve(db, project, ticket, *, chain=None, wire=None, _excluding_grant=None):
    ids = {row[0] for row in db.execute('SELECT grant_id FROM chain_model_links '
        'WHERE project_id=? AND request_key=?', (project,ticket)) if row[0] != _excluding_grant}
    if not ids:
        return None
    sources = []
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='method_transport_recovery_sources'").fetchone():
        for binding, text in db.execute('SELECT binding,document FROM method_transport_recovery_sources '
                'WHERE project=? AND ticket=?', (project,ticket)):
            doc = json.loads(text)
            prior = _record(db,project,ticket,doc['parent_grant'])
            _require_local_source(prior['result'], doc['evidence'])
            if (seal(doc) != binding or doc['wire_hash'] != seal(prior['wire'])
                    or doc['result_hash'] != seal(prior['result']) or prior['revoked'] != 1
                    or doc['chain_id'] != prior['link'][0]):
                raise ValueError('invalid SDK local reconciliation evidence')
            child = db.execute('SELECT grant_id FROM method_transport_recovery_bindings '
                'WHERE source_binding=?', (binding,)).fetchone()
            sources.append((binding,doc,child[0] if child else None))
    roots = ids - {child for _,_,child in sources if child}
    if len(roots) != 1:
        raise ValueError('ambiguous SDK transport roots')
    current, visited, used, pending = next(iter(roots)), set(), set(), None
    while True:
        if current in visited:
            raise ValueError('SDK transport reconciliation cycle')
        visited.add(current)
        record = _record(db,project,ticket,current)
        matches = [item for item in sources if item[1]['parent_grant'] == current]
        if not matches:
            break
        if len(matches) != 1:
            raise ValueError('branched SDK transport reconciliation')
        binding, doc, child = matches[0]
        used.add(binding)
        if child is None:
            pending = binding
            break
        current = child
    if (visited != ids or len(used) != len(sources)
            or chain is not None and record['link'][0] != chain
            or wire is not None and record['wire'] != wire
            or any(doc['wire_hash'] != seal(record['wire']) for _,doc,_ in sources)):
        raise ValueError('SDK transport scope or ancestry changed')
    return dict(record,pending=pending)


def bind(db, project, ticket, grant, wire):
    current = resolve(db,project,ticket,wire=wire,_excluding_grant=grant['grant_id'])
    if current is None:
        return
    if current['pending'] is None:
        raise ValueError('SDK transport has no unused local reconciliation')
    child = _record(db,project,ticket,grant['grant_id'])
    if (child['grant'] != grant or child['wire'] != wire or child['revoked'] != 0
            or child['link'][0] != current['link'][0] or child['result'].get('transport_phase') != 'reserved'
            or grant.get('route_hash') != current['grant'].get('route_hash')):
        raise ValueError('SDK transport successor changed scope')
    db.execute('INSERT INTO method_transport_recovery_bindings VALUES (?,?)', (current['pending'],grant['grant_id']))


def require_send(db, project, ticket, grant_id, wire):
    current = resolve(db,project,ticket,wire=wire)
    if current is not None and current['link'][1] != grant_id and current['pending'] is None:
        raise ValueError('SDK transport already attempted')


def continued_grants(db, project, ticket, *, chain, wire):
    """Only a fully proved recovery chain can release an original reservation."""
    current = resolve(db, project, ticket, chain=chain, wire=wire)
    if current is None:
        return set()
    grants = {row[0] for row in db.execute(
        'SELECT grant_id FROM chain_model_links WHERE project_id=? AND request_key=?', (project, ticket))}
    if current['pending'] is None:
        grants.discard(current['link'][1])
    return grants


def submit(root, project, *, review_version, chain, packet, step, original_grant, reason, provider, evidence):
    """Record engineering evidence only; normal provider rechecks every send permission."""
    from app.api import research_team_round as review
    from . import dialogue, method_harness_transport as protocol, specialist_rounds
    if not isinstance(reason,str) or not reason.strip() or len(reason) > 2000:
        raise ValueError('engineering diagnosis required')
    if (not isinstance(evidence,dict) or evidence.get('before_send_called') is not False
            or evidence.get('upstream_send_called') is not False
            or not isinstance(evidence.get('diagnosis'),str) or not evidence['diagnosis'].strip()
            or not isinstance(evidence.get('artifact_sha256'),str) or len(evidence['artifact_sha256']) != 64
            or any(c not in '0123456789abcdef' for c in evidence['artifact_sha256'])):
        raise ValueError('explicit local non-send diagnosis and artifact fingerprint required')
    _, _, version, path = review.context(root,project)
    if version != review_version or provider.chain != chain or provider.project != project:
        raise ValueError('current same-task SDK authority required')
    with specialist_rounds.read_snapshot(path) as db:
        issued = protocol.require_request(db,project,version,chain,packet,step)
    request = dict(packet=deepcopy(packet),step=step)
    projected = provider._projected('method_harness',request,issued['ticket'])
    wire = provider._messages(projected)
    if wire != protocol.wire_packet(issued):
        raise ValueError('SDK frozen request changed')
    with ResearchWorkspace(root).connection() as db:
        db.execute('BEGIN IMMEDIATE')
        _schema(db)
        current = resolve(db,project,issued['ticket'],chain=chain,wire=wire)
        if current is None or current['link'][1] != original_grant or current['revoked'] != 1:
            raise ValueError('exact revoked local SDK attempt required')
        _require_local_source(current['result'], evidence)
        doc = dict(project=project,version=version,chain_id=chain,ticket=issued['ticket'],
            task_id=packet['task_id'],task_binding=packet['binding'],step=step,parent_grant=original_grant,
            wire_hash=seal(wire),result_hash=seal(current['result']),operator=getpass.getuser(),reason=reason,
            evidence=deepcopy(evidence))
        binding = seal(doc)
        if current['pending'] is not None:
            if current['pending'] != binding:
                raise ValueError('conflicting SDK reconciliation')
        else:
            db.execute('INSERT INTO method_transport_recovery_sources VALUES (?,?,?,?,?)',
                (binding,project,issued['ticket'],original_grant,canonical(doc)))
        return dict(binding=binding,state='recorded',authorized_to_execute=False)
