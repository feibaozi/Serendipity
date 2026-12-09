"""Same-ticket continuations of ordinary roles proven to have failed before send."""
from copy import deepcopy
import getpass
import json

from .planning import ResearchWorkspace, canonical, seal

KIND = 'role_local_transport_recovery_v1'
ROLES = ('data', 'display', 'clarification', 'challenge', 'observer', 'custodian')


def supports(slot):
    return slot in ROLES or slot in tuple(prefix + role for role in ROLES for prefix in ('tool_', 'repair_'))


def _schema(db):
    db.execute('CREATE TABLE IF NOT EXISTS role_transport_recoveries('
               'binding TEXT PRIMARY KEY,project TEXT NOT NULL,ticket TEXT NOT NULL,'
               'parent_grant TEXT NOT NULL UNIQUE,request_id TEXT NOT NULL,document TEXT NOT NULL,'
               'UNIQUE(project,request_id))')
    db.execute('CREATE TABLE IF NOT EXISTS role_transport_recovery_attempts('
               'source_binding TEXT PRIMARY KEY,grant_id TEXT NOT NULL UNIQUE)')


def _exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name='role_transport_recoveries'").fetchone() is not None


def _local(result):
    if (result.get('status') != 'unknown' or result.get('mode') != 'live'
            or result.get('transport_phase') != 'local_pre_send_rejected'
            or result.get('error_type') != 'NoVerifiedAvailableAccount'
            or any(result.get(key) is not None for key in
                   ('http_status', 'elapsed_ms', 'usage', 'content', 'request_id', 'model', 'understanding', 'finish_reason'))):
        raise ValueError('ordinary role recovery requires a proven account rejection before send')


def _record(db, project, ticket, grant_id, slot):
    links = db.execute('SELECT chain_id,grant_id,round_number FROM chain_model_links '
                       'WHERE project_id=? AND request_key=? AND grant_id=?', (project, ticket, grant_id)).fetchall()
    rows = db.execute('SELECT r.result,r.input_document,g.document,g.revoked FROM model_receipts r '
                      'JOIN model_grants g USING(grant_id) WHERE r.request_key=? AND r.grant_id=?',
                      (ticket, grant_id)).fetchall()
    if len(links) != 1 or len(rows) != 1 or not supports(slot):
        raise ValueError('one exact linked ordinary role attempt required')
    result, wire, grant = map(json.loads, rows[0][:3])
    chain, actual, number = links[0]
    purpose = 'precompute_team:' + slot
    if (grant.get('grant_id') != actual or grant.get('project_id') != project or grant.get('chain_id') != chain
            or grant.get('round_number') != number or number != 1 or grant.get('purpose') != purpose
            or grant.get('protocol_id') != purpose or grant.get('mode') != 'live'
            or grant.get('external_allowed') is not True or grant.get('packet_hash') != seal(wire)
            or result.get('request_key') != ticket or result.get('mode') != 'live'):
        raise ValueError('ordinary role transport attempt is misbound')
    return dict(link=(chain, actual, number), result=result, wire=wire, grant=grant, revoked=rows[0][3])


def _source(db, binding, doc):
    if seal(doc) != binding or doc.get('kind') != KIND:
        raise ValueError('invalid ordinary role recovery source')
    previous = _record(db, doc['project'], doc['ticket'], doc['parent_grant'], doc['slot'])
    _local(previous['result'])
    health = doc['health']
    if (previous['revoked'] != 1 or previous['link'][0] != doc['chain_id']
            or seal(previous['result']) != doc['result_hash'] or seal(previous['grant']) != doc['grant_hash']
            or seal(previous['wire']) != doc['wire_hash'] or previous['grant']['route_hash'] != doc['route_hash']
            or health.get('route_hash') != doc['route_hash']
            or health.get('probed_after_result_hash') != doc['result_hash']
            or type(health.get('checked_at_ns')) is not int
            or not isinstance(health.get('accounts'), list)
            or not any(item.get('http_status') == 200 and item.get('is_available') is True
                       for item in health['accounts'])
            or not doc['operator'] or not doc['reason'].strip()):
        raise ValueError('unproven ordinary role recovery or account restoration')
    return previous


def resolve(db, project, ticket, *, slot, chain=None, wire=None, excluding_grant=None):
    links = db.execute('SELECT grant_id FROM chain_model_links WHERE project_id=? AND request_key=?',
                       (project, ticket)).fetchall()
    ids = {row[0] for row in links if row[0] != excluding_grant}
    if not ids:
        return None
    if len(ids) != len([row for row in links if row[0] != excluding_grant]):
        raise ValueError('duplicate ordinary role attempt links')
    sources = []
    if _exists(db):
        for binding, text in db.execute('SELECT binding,document FROM role_transport_recoveries '
                                        'WHERE project=? AND ticket=?', (project, ticket)):
            doc = json.loads(text)
            if doc['slot'] != slot:
                raise ValueError('ordinary role recovery channel changed')
            _source(db, binding, doc)
            child = db.execute('SELECT grant_id FROM role_transport_recovery_attempts '
                               'WHERE source_binding=?', (binding,)).fetchone()
            sources.append((binding, doc, child[0] if child else None))
    roots = ids - {child for _, _, child in sources if child is not None}
    if len(roots) != 1:
        raise ValueError('ambiguous ordinary role original attempt')
    current = next(iter(roots))
    visited, used, pending = set(), set(), None
    while True:
        if current in visited:
            raise ValueError('ordinary role recovery cycle')
        visited.add(current)
        record = _record(db, project, ticket, current, slot)
        following = [entry for entry in sources if entry[1]['parent_grant'] == current]
        if len(following) > 1:
            raise ValueError('ordinary role recovery fork')
        if not following:
            break
        binding, doc, child = following[0]
        used.add(binding)
        if child is None:
            pending = binding
            break
        current = child
    if visited != ids or len(used) != len(sources):
        raise ValueError('unexplained ordinary role attempt')
    if (chain is not None and record['link'][0] != chain or wire is not None and record['wire'] != wire
            or any(doc['wire_hash'] != seal(record['wire']) or doc['route_hash'] != record['grant']['route_hash']
                   for _, doc, _ in sources)):
        raise ValueError('ordinary role recovery scope changed')
    return dict(record, pending=pending)


def require_send(db, project, ticket, grant_id, wire, slot):
    current = resolve(db, project, ticket, slot=slot, wire=wire)
    if current is not None and current['grant']['grant_id'] != grant_id and current['pending'] is None:
        raise ValueError('ordinary role slot already attempted without recovery')


def bind(db, project, ticket, grant, wire, slot):
    parent = resolve(db, project, ticket, slot=slot, wire=wire, excluding_grant=grant['grant_id'])
    if parent is None:
        return
    if parent['pending'] is None:
        raise ValueError('ordinary role attempt has no unused recovery source')
    child = _record(db, project, ticket, grant['grant_id'], slot)
    if (child['grant'] != grant or child['wire'] != wire or child['link'][0] != parent['link'][0]
            or child['revoked'] != 0 or child['grant']['route_hash'] != parent['grant']['route_hash']
            or child['result']['status'] != 'unknown' or child['result']['transport_phase'] != 'reserved'):
        raise ValueError('fresh ordinary role reservation changed scope')
    db.execute('INSERT INTO role_transport_recovery_attempts VALUES (?,?)', (parent['pending'], grant['grant_id']))


def continued_grants(db, project, ticket, *, slot, chain, wire):
    current = resolve(db, project, ticket, slot=slot, chain=chain, wire=wire)
    if current is None or not _exists(db):
        return set()
    return {row[0] for row in db.execute('SELECT parent_grant FROM role_transport_recoveries '
                                       'WHERE project=? AND ticket=?', (project, ticket))}


def pending_sources(root, project, version, job_id):
    from . import dialogue
    with dialogue.connection(root) as db:
        if not _exists(db):
            return []
        result = []
        for binding, text in db.execute('SELECT binding,document FROM role_transport_recoveries WHERE project=?', (project,)):
            doc = json.loads(text)
            if doc['version'] == version and doc['job_id'] == job_id:
                current = resolve(db, project, doc['ticket'], slot=doc['slot'], chain=doc['chain_id'])
                if current['pending'] == binding:
                    result.append(binding)
        return result


def submit(root, project, job_id, *, review_version, slot, packet, original_ticket, original_grant,
           request_id, reason, factory):
    from app.api import research_team_worker as worker, research_team_round as review, research_role_transport as transport
    from . import dialogue, project_closure, specialist_rounds, team_dispatch
    from .owner_transport_recovery import _probe_accounts

    if not supports(slot) or not isinstance(reason, str) or not reason.strip() or len(reason) > 2000:
        raise ValueError('ordinary role and engineering recovery basis required')
    if not isinstance(request_id, str) or len(request_id) != 64 or any(c not in '0123456789abcdef' for c in request_id):
        raise ValueError('exact recovery request identity required')
    dialogue.read_dialogue(root, project)
    if project_closure.status(root, project)['closed']:
        raise ValueError('project is closed')
    _, _, version, path = review.context(root, project)
    if review_version != version:
        raise ValueError('current original review required')
    jobs = worker._rows(root, 'job_id=? AND project_id=? AND review_version=?', (job_id, project, version))
    if len(jobs) != 1:
        raise ValueError('one original job required')
    job = jobs[0]
    chain = worker._binding(root, job)
    if chain['owner'] != getpass.getuser():
        raise PermissionError('current local project owner required')
    provider = factory(confirm_external=True, review_version=version)
    if provider is None or provider.chain != chain['chain_id'] or provider.owner != chain['owner']:
        raise ValueError('current same-chain permission required')
    packet = deepcopy(packet)
    if slot in ROLES:
        original = packet
        ticket = transport.task_ticket(project, version, packet)
        role = slot
    elif slot.startswith('tool_'):
        original = packet['packet']
        role = slot[5:]
        ticket = seal(['precompute_team_tool', project, version, role, original['binding'], packet['turn']])
    else:
        original = dict(task_id=packet['evidence']['task_id'], binding=packet['evidence']['request_binding'])
        role = slot[7:]
        ticket = transport.role_repair_ticket(project, version, packet)
    if ticket != original_ticket:
        raise ValueError('recovery ticket differs from its original role step')
    identity = dict(project=project, version=version, job_id=job_id, chain_id=chain['chain_id'], slot=slot,
                    task_id=original['task_id'], request_binding=original['binding'], packet_hash=seal(packet),
                    ticket=ticket, parent_grant=original_grant, request_id=request_id,
                    operator=getpass.getuser(), reason=reason)
    with dialogue.connection(root) as db:
        if _exists(db):
            prior = db.execute('SELECT binding,document FROM role_transport_recoveries '
                               'WHERE project=? AND request_id=?', (project, request_id)).fetchone()
            if prior is not None:
                doc = json.loads(prior[1])
                if any(doc.get(key) != value for key, value in identity.items()):
                    raise ValueError('conflicting ordinary role recovery request')
                resolve(db, project, ticket, slot=slot, chain=chain['chain_id'])
                return dict(binding=prior[0], state='recorded', authorized_to_execute=False)
    provider._require_current_writer(slot, packet)
    claim = None if slot in ROLES else ticket
    wire = provider._messages(provider._projected(slot, packet, claim=claim))
    with dialogue.connection(root) as db:
        previous = resolve(db, project, ticket, slot=slot, chain=chain['chain_id'], wire=wire)
        if previous is None or previous['grant']['grant_id'] != original_grant or previous['revoked'] != 1 or previous['pending'] is not None:
            raise ValueError('exact final revoked ordinary role attempt required')
        _local(previous['result'])
    if job['state'] != 'needs_reconciliation':
        raise ValueError('original reconciliation job required')
    with specialist_rounds.read_snapshot(path) as db:
        task = team_dispatch.status(db, version)['tasks'].get(original['task_id'])
        if (task is None or task['role'] != role or task.get('binding') != original['binding']
                or task['state'] not in ('dispatched', 'failed')):
            raise ValueError('original outstanding role task required')
    result_hash = seal(previous['result'])
    health = _probe_accounts(provider.route)
    if not any(item['http_status'] == 200 and item['is_available'] is True for item in health['accounts']):
        return dict(state='accounts_unavailable', authorized_to_execute=False)
    health['probed_after_result_hash'] = result_hash
    doc = dict(identity, kind=KIND, wire_hash=seal(wire), route_hash=seal(provider.route),
               result_hash=result_hash, grant_hash=seal(previous['grant']), health=health)
    # Revalidate the frozen projection after probing before committing any recovery.
    provider._require_current_writer(slot, packet)
    if provider._messages(provider._projected(slot, packet, claim=claim)) != wire:
        raise ValueError('ordinary role scope changed during account check')
    with ResearchWorkspace(root).connection() as db:
        db.execute('BEGIN IMMEDIATE')
        _schema(db)
        current = resolve(db, project, ticket, slot=slot, chain=chain['chain_id'], wire=wire)
        if current is None or current['grant']['grant_id'] != original_grant or current['pending'] is not None:
            raise ValueError('ordinary role recovery was already claimed')
        binding = seal(doc)
        _source(db, binding, doc)
        db.execute('INSERT INTO role_transport_recoveries VALUES (?,?,?,?,?,?)',
                   (binding, project, ticket, original_grant, request_id, canonical(doc)))
    return dict(binding=binding, state='recorded', authorized_to_execute=False)
