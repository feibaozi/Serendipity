"""Append-only same-scope authorization for precompute team model calls."""
from hashlib import sha256
import getpass
import json
from math import isfinite
from pathlib import Path
import time

from . import chain_budget, project_closure
from .planning import canonical, seal

PROTOCOL = 'team_model_authorization_v1'
PURPOSE_PREFIX = 'precompute_team:'
OFFICIAL_ENDPOINT = 'https://api.deepseek.com/v1'


def _destination(route):
    model, endpoint = route.get('model'), route.get('endpoint')
    if not isinstance(model, str) or not model.strip() or endpoint not in (OFFICIAL_ENDPOINT, OFFICIAL_ENDPOINT+'/'):
        raise ValueError('official DeepSeek destination required')
    return dict(model=model, endpoint=OFFICIAL_ENDPOINT)


def _scope(conn, chain, project, *, current):
    doc = chain_budget._document(conn, chain)
    member = conn.execute('SELECT binding FROM chain_members WHERE chain_id=? AND project_id=?',
                          (chain, project)).fetchone()
    if (member is None or doc['root_project'] != project or doc['mode'] != 'live'
            or not doc.get('team_authorization')):
        raise ValueError('model authorization requires the original live team project')
    chain_budget.TeamObservationLimits.model_validate(doc['limits'])
    root_scope = member['binding']
    if current:
        project_closure.require_open(conn, project)
        if chain_budget._binding(conn, project) != root_scope:
            raise ValueError('model authorization scope changed')
        if doc['state'] != 'active' and not (
                doc['state'] == 'stopped' and doc.get('reason') == 'expired'
                and time.time() >= doc['expires_at']):
            raise ValueError('original team chain stopped')
    return doc, dict(chain=chain, project=project, owner=doc['owner'], root_scope=root_scope,
                     original_authorization=doc['team_authorization'])


def _require_review(conn, project, review_version):
    from app.api.research_team_round import context

    database = next((name for _, label, name in conn.execute('PRAGMA database_list') if label == 'main'), '')
    if not database or context(Path(database).parent, project)[2] != review_version:
        raise ValueError('model authorization review changed')


def _ensure_table(conn):
    if not conn.in_transaction:
        raise ValueError('model authorization writes require an existing transaction')
    conn.execute(
        'CREATE TABLE IF NOT EXISTS team_model_authorizations('
        'chain_id TEXT NOT NULL, binding TEXT PRIMARY KEY, event TEXT NOT NULL)'
    )


def _table_exists(conn):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='team_model_authorizations'"
    ).fetchone() is not None


def _read_row(chain, binding, raw):
    event = json.loads(raw)
    if event['scope']['chain'] != chain or event['protocol'] != PROTOCOL or seal(event) != binding:
        raise ValueError('model authorization record is invalid')
    return dict(binding=binding, event=event)


def _records(conn, chain, op):
    if not _table_exists(conn):
        return []
    return [_read_row(chain, binding, raw) for binding, raw in conn.execute(
        "SELECT binding,event FROM team_model_authorizations WHERE chain_id=? "
        "AND json_extract(event,'$.op')=? ORDER BY rowid", (chain, op))]


def _record(conn, chain, binding, op):
    if _table_exists(conn):
        row = conn.execute(
            'SELECT event FROM team_model_authorizations WHERE chain_id=? AND binding=?',
            (chain, binding)).fetchone()
        if row is not None:
            result = _read_row(chain, binding, row[0])
            if result['event']['op'] == op:
                return result
    raise ValueError(f'model authorization {op} record required')


def _append(conn, op, scope, **facts):
    _ensure_table(conn)
    event = dict(protocol=PROTOCOL, op=op, scope=scope, **facts)
    binding = seal(event)
    conn.execute('INSERT INTO team_model_authorizations VALUES (?,?,?) ON CONFLICT(binding) DO NOTHING',
                 (scope['chain'], binding, canonical(event)))
    return _record(conn, scope['chain'], binding, op)


def _consent(scope, destination, mode, until, review_version):
    return dict(mode=mode, model_purpose='team_research', project=scope['project'],
                review_version=review_version, root_scope=scope['root_scope'], user_valid_until=until,
                formal_compute=False, **destination)


def _record_source_and_consent(conn, scope, source_kind, source_facts, consent):
    source_identity = seal(dict(source_kind=source_kind, source_facts=source_facts, consent=consent))
    prior = next((row for row in _records(conn, scope['chain'], 'source')
                  if row['event']['source_identity'] == source_identity), None)
    source = prior or _append(conn, 'source', scope, source_kind=source_kind, source_facts=source_facts,
                              source_identity=source_identity, recorded_at=time.time(), consent=consent)
    return _append(conn, 'consent', scope, source=source['binding'], consent=consent)


def record_owner_consent(conn, chain, project, *, request, route):
    """Called by the authenticated chain-create coordinator in its own writer."""
    doc, scope = _scope(conn, chain, project, current=True)
    if (doc['team_authorization'] != seal(dict(action='team_deepseek_observation', project=project, request=request))
            or request['confirm_limits'] is not True or request['scope_hash'] != scope['root_scope']):
        raise ValueError('original authenticated model consent request required')
    mode = request.get('team_model_duration')
    if mode is None:
        mode = 'bounded'
    if mode not in ('bounded', 'continuous_same_scope'):
        raise ValueError('explicit model consent duration required')
    until = request.get('model_user_valid_until')
    if mode == 'continuous_same_scope' and 'model_user_valid_until' not in request:
        raise ValueError('explicit model consent deadline required')
    if until is not None and (type(until) not in (float, int) or not isfinite(until)):
        raise ValueError('invalid model consent deadline')
    if mode == 'bounded':
        until = doc['expires_at'] if until is None else min(until, doc['expires_at'])
    consent = _consent(scope, _destination(route), mode, until, None)
    return _record_source_and_consent(conn, scope, 'authenticated_owner_request', dict(request=request), consent)


def record_standing_consent(conn, chain, project, review_version, *, evidence_bytes, evidence_sha256,
                           reviewed_consent, route):
    """Internal trusted intake for an expressly reviewed manual transcription.

    The caller authenticates the instruction outside this module and supplies its
    exact source artifact and typed interpretation. A digest checks the original's
    integrity and is never used as proof of the speaker's identity.
    """
    _, scope = _scope(conn, chain, project, current=True)
    _require_review(conn, project, review_version)
    consent = _consent(scope, _destination(route), 'continuous_same_scope', None, review_version)
    if canonical(consent) != canonical(reviewed_consent):
        raise ValueError('reviewed standing model consent scope does not match')
    try:
        original = evidence_bytes.decode('utf-8')
        evidence = json.loads(original)
        objective = evidence.get('objective')
        if (sha256(evidence_bytes).hexdigest() != evidence_sha256
                or evidence.get('kind') != 'user_goal_instruction_evidence'
                or not isinstance(evidence.get('thread_id'), str) or not evidence['thread_id'].strip()
                or not isinstance(objective, str) or not objective.strip()
                or evidence.get('objective_sha256') != sha256(objective.encode()).hexdigest()
                or any(evidence.get(flag) is not False for flag in ('effective_grant', 'ui_approval', 'external_material'))):
            raise ValueError
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError('reviewed model consent evidence does not match') from exc
    source = dict(evidence_document=original, evidence_sha256=evidence_sha256, recorded_by=getpass.getuser())
    return _record_source_and_consent(conn, scope, 'manual_developer_transcription', source, consent)


def _require_consent(conn, scope, binding, *, current):
    receipt = _record(conn, scope['chain'], binding, 'consent')['event']
    source = _record(conn, scope['chain'], receipt['source'], 'source')['event']
    if receipt['scope'] != scope or source['scope'] != scope or source['consent'] != receipt['consent']:
        raise ValueError('model consent scope or source changed')
    if source['source_identity'] != seal({key: source[key] for key in ('source_kind', 'source_facts', 'consent')}):
        raise ValueError('model consent source identity changed')
    if current and any(row['event']['consent_binding'] == binding
                       for row in _records(conn, scope['chain'], 'revocation')):
        raise ValueError('model consent revoked')
    return receipt['consent']


def current_model_consent(conn, chain, project, review_version, *, route):
    """Return the latest applicable authenticated consent, without issuing a lease."""
    records = _records(conn, chain, 'consent')
    if not records:
        return None
    _, scope = _scope(conn, chain, project, current=True)
    _require_review(conn, project, review_version)
    row = records[-1]
    consent = _require_consent(conn, scope, row['binding'], current=True)
    if consent['review_version'] not in (None, review_version) or any(
            version['event']['consent_binding'] == row['binding']
            and version['event']['review_version'] != review_version
            for version in _records(conn, chain, 'version')):
        raise ValueError('model consent belongs to a different review')
    if consent['user_valid_until'] is not None and consent['user_valid_until'] <= time.time():
        raise ValueError('model consent deadline passed')
    if any(consent[key] != value for key, value in _destination(route).items()):
        raise ValueError('model authorization destination changed')
    return row


def latest_model_version(conn, chain, project, review_version, round_number):
    """Look up the review's last issued version without asserting present permission."""
    return next((row for row in reversed(_records(conn, chain, 'version'))
                 if row['event']['scope']['project'] == project and row['event']['review_version'] == review_version
                 and row['event']['round_number'] == round_number), None)


def issue_model_version(conn, chain, project, review_version, round_number, *, consent_binding,
                        expected_previous_binding, technical_ttl, job_id=None):
    """Issue a fresh lease for a new grant, bounded by the user's deadline."""
    if type(round_number) is not int or round_number != 1 or type(technical_ttl) is not int or technical_ttl <= 0:
        raise ValueError('model authorization requires the original team round and lease')
    _, scope = _scope(conn, chain, project, current=True)
    _require_review(conn, project, review_version)
    consent = _require_consent(conn, scope, consent_binding, current=True)
    issued = _records(conn, chain, 'version')
    if consent['review_version'] not in (None, review_version) or any(
            row['event']['consent_binding'] == consent_binding and row['event']['review_version'] != review_version
            for row in issued):
        raise ValueError('model consent belongs to a different review')
    now, until = time.time(), consent['user_valid_until']
    if until is not None and until <= now:
        raise ValueError('model consent deadline passed')
    previous = next((row for row in reversed(issued)
                     if row['event']['review_version'] == review_version and row['event']['round_number'] == round_number), None)
    previous_binding = previous['binding'] if previous else None
    if previous_binding != expected_previous_binding:
        raise ValueError('model authorization head changed')
    expiry = now + technical_ttl
    if until is not None:
        expiry = min(expiry, until)
    return _append(conn, 'version', scope, review_version=review_version, round_number=round_number,
                   consent_binding=consent_binding, previous_binding=previous_binding, issued_at=now,
                   expires_at=expiry, job_id=job_id)


def require_model_version(conn, chain, project, review_version, round_number, binding, *, purpose, route, current):
    """Verify the exact version of a current send or a historical receipt."""
    if not isinstance(purpose, str) or not purpose.startswith(PURPOSE_PREFIX) or purpose == PURPOSE_PREFIX:
        raise ValueError('model authorization purpose is limited to the precompute team')
    if type(round_number) is not int or round_number != 1:
        raise ValueError('model authorization belongs to the original team round')
    destination = _destination(route)
    _, scope = _scope(conn, chain, project, current=current)
    row = _record(conn, chain, binding, 'version')
    event = row['event']
    if event['scope'] != scope or event['review_version'] != review_version or event['round_number'] != round_number:
        raise ValueError('model authorization review, scope or round changed')
    consent = _require_consent(conn, scope, event['consent_binding'], current=current)
    if any(consent[key] != value for key, value in destination.items()):
        raise ValueError('model authorization destination changed')
    if current:
        _require_review(conn, project, review_version)
        if event['expires_at'] <= time.time():
            raise ValueError('model authorization version expired')
    return row


def revoke_model_consent(conn, chain, project, *, consent_binding):
    """Persist withdrawal without altering any issued version or receipt."""
    _, scope = _scope(conn, chain, project, current=False)
    _require_consent(conn, scope, consent_binding, current=False)
    prior = next((row for row in _records(conn, chain, 'revocation')
                  if row['event']['consent_binding'] == consent_binding), None)
    return prior or _append(conn, 'revocation', scope, consent_binding=consent_binding, revoked_at=time.time())
