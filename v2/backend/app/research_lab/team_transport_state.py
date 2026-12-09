"""Read-only transport observations over the existing exact-attempt resolvers.

These observations grant no permission and do not replace paid-response or
business validation. Original unknown tickets remain reserved until reconciled.
"""
import json
import sqlite3

from . import dialogue, owner_transport_recovery as owner, method_transport_recovery as method


def _state(channel, ticket, state, rule, responsible, resume_when, *, grant_id=None, pending_source=None):
    return dict(state=state, channel=channel, ticket=ticket, grant_id=grant_id, pending_source=pending_source,
                responsible=responsible, rule=rule, resume_when=resume_when)


def _known_envelope(result, wire, channel):
    if (result.get('status') != 'returned' or result.get('budget_breach') is not False
            or not isinstance(result.get('understanding'), dict)):
        return False
    try:
        expected = (dict(content=result.get('content'), tool_calls=result.get('tool_calls') or [])
                    if channel == 'method_harness' and isinstance(wire, dict)
                    else json.loads(result['content']))
    except (KeyError, TypeError, ValueError):
        return False
    return expected == result['understanding']


def classify(db, project, ticket, *, channel, chain=None, wire=None):
    """Classify one original ticket without probing, reserving, or sending.

    known_reply means the existing known-response envelope is available;
    receipt_available means a terminal paid response needs its original format
    diagnostic. Neither state asserts a valid research or role answer.
    """
    grant_id = None
    if channel not in ('owner_work', 'method_harness'):
        return _state(channel, ticket, 'invalid_binding', 'transport_channel_invalid', 'platform',
                      'repair_transport_binding')
    try:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        attempt = ((owner if channel == 'owner_work' else method).resolve(db, project, ticket, chain=chain, wire=wire)
                   if 'chain_model_links' in tables else None)
        if attempt is None:
            orphan = ('model_receipts' in tables and db.execute(
                'SELECT 1 FROM model_receipts WHERE request_key=? LIMIT 1', (ticket,)).fetchone())
            if orphan:
                return _state(channel, ticket, 'invalid_binding', 'transport_receipt_unlinked', 'platform',
                              'reconcile_original_binding')
            return _state(channel, ticket, 'unreserved', 'transport_unreserved', 'original_role',
                          'normal_send_permission_check')
        grant_id = attempt['grant']['grant_id']
        result = attempt['result']
        if result.get('mode') != 'live':
            raise ValueError('transport mode mismatch')
        if attempt.get('pending') is not None:
            # resolve already checked the actual append-only source and ancestry.
            return _state(channel, ticket, 'recovery_ready', 'transport_verified_recovery_source', 'original_role',
                          'same_ticket_current_permission_check', grant_id=grant_id,
                          pending_source=attempt['pending'])
        if _known_envelope(result, attempt['wire'], channel):
            return _state(channel, ticket, 'known_reply', 'transport_saved_reply_available', 'original_role',
                          'receive_original_paid_response', grant_id=grant_id)
        if result.get('status') in ('returned', 'rejected'):
            return _state(channel, ticket, 'receipt_available', 'transport_paid_response_needs_diagnosis', 'original_role',
                          'diagnose_original_paid_response', grant_id=grant_id)
        try:
            owner._local(result)
        except ValueError:
            return _state(channel, ticket, 'awaiting_original_receipt', 'transport_original_outcome_unknown',
                          'transport_reconciliation', 'reconcile_original_ticket', grant_id=grant_id)
        return _state(channel, ticket, 'proven_local_rejection_needs_recovery',
                      'transport_proven_local_rejection', 'platform', 'record_verified_local_recovery', grant_id=grant_id)
    except (ValueError, KeyError, TypeError, IndexError, sqlite3.Error):
        return _state(channel, ticket, 'invalid_binding', 'transport_binding_unproven', 'platform',
                      'reconcile_original_binding', grant_id=grant_id)


def project_status(root, project):
    """Observe current project ledger tickets; never include response or material data."""
    dialogue.read_dialogue(root, project)
    with dialogue.connection(root) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'chain_model_links', 'model_grants'}.issubset(tables):
            return []
        entries = db.execute('''SELECT l.request_key,l.chain_id,l.grant_id,g.document
            FROM chain_model_links l LEFT JOIN model_grants g ON g.grant_id=l.grant_id
            WHERE l.project_id=? ORDER BY l.rowid''', (project,)).fetchall()
        observed, seen = [], set()
        channels = {'precompute_team:owner_work': 'owner_work', 'precompute_team:method_harness': 'method_harness'}
        for ticket, chain, grant, text in entries:
            try:
                document = json.loads(text)
                channel = channels.get(document.get('purpose')) or channels.get(document.get('protocol_id'))
                if channel is None:
                    continue
            except (ValueError, TypeError, AttributeError):
                key = (ticket, chain, 'invalid')
                if key not in seen:
                    observed.append(_state(None, ticket, 'invalid_binding', 'transport_grant_unreadable', 'platform',
                                           'reconcile_original_binding', grant_id=grant))
                    seen.add(key)
                continue
            key = (ticket, chain, channel)
            if key not in seen:
                observed.append(classify(db, project, ticket, channel=channel, chain=chain))
                seen.add(key)
        return observed
