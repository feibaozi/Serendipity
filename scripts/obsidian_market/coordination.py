"""Durable cooperative ownership and fencing; knowledge edits remain Agent decisions."""
from datetime import datetime, timezone
import json
from uuid import uuid4

from scripts.obsidian_market.delivery import TOKEN, atomic_json, safe_path
from scripts.obsidian_market.locking import zone_lock
from scripts.obsidian_market.maintenance import _pending_jobs, complete_job, scan
from scripts.obsidian_market.recovery import refresh_job, resume_approved
from scripts.obsidian_market.review import stage


def _token(value):
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        raise ValueError('coordination_identifier_invalid')
    return value


def _json(root, relative):
    return json.loads(safe_path(root, relative).read_text(encoding='utf-8'))


def _event(root, event, **fields):
    value = {'time': datetime.now(timezone.utc).isoformat(), 'event': event, **fields}
    atomic_json(safe_path(root, f'state/coordination-events/{uuid4().hex}.json'), value)


def _agent(root, owner):
    _token(owner)
    with zone_lock(root, name='lifecycle'):
        value = _json(root, f'state/agents/{owner}.json')
        if value.get('owner') != owner or value.get('status') not in {'live', 'stopped'}:
            raise ValueError('agent_lifecycle_invalid')
        return value


def _live(root, owner):
    value = _agent(root, owner)
    if value['status'] != 'live':
        raise ValueError('agent_stopped')
    return value


def register_agent(root, owner):
    """One owner identity has one lifetime. A restart must use a new identity."""
    _token(owner)
    with zone_lock(root, name='lifecycle'):
        path = safe_path(root, f'state/agents/{owner}.json')
        if path.exists():
            return _live(root, owner)
        value = {'owner': owner, 'status': 'live'}
        atomic_json(path, value)
        _event(root, 'agent_registered', owner=owner)
        return value


def mark_agent_stopped(root, owner, reason):
    """Runtime-only cancellation notification; never waits for the zone write lock."""
    _token(owner)
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError('stop_reason_required')
    with zone_lock(root, name='lifecycle'):
        current = _agent(root, owner)
        if current['status'] == 'stopped':
            return current
        value = {'owner': owner, 'status': 'stopped', 'reason': reason}
        atomic_json(safe_path(root, f'state/agents/{owner}.json'), value)
        _event(root, 'agent_stopped', owner=owner, reason=reason)
        return value


def claim_job(root, job_id, owner):
    """Only a live owner or an explicit stopped-owner takeover can hold a task."""
    _token(job_id)
    _token(owner)
    with zone_lock(root):
        _live(root, owner)
        job = _json(root, f'jobs/{job_id}.json')
        if job.get('job_id') != job_id:
            raise ValueError('claim_job_identity_invalid')
        path = safe_path(root, f'state/claims/{job_id}.json')
        current = _json(root, f'state/claims/{job_id}.json') if path.exists() else None
        if job_id not in _pending_jobs(root, []):
            return {'status': 'terminal', 'job_id': job_id,
                    'owner': current['owner'] if current else None, 'fence': current['fence'] if current else None}
        if current is not None:
            _validate_claim(current)
            if current['job_id'] != job_id:
                raise ValueError('claim_job_identity_invalid')
            if current['owner'] == owner:
                return current
            if _agent(root, current['owner'])['status'] == 'live':
                _event(root, 'claim_busy', job_id=job_id, owner=current['owner'], contender=owner, fence=current['fence'])
                return {**current, 'status': 'busy', 'contender': owner}
        value = {'status': 'claimed', 'job_id': job_id, 'owner': owner,
                 'fence': current['fence'] + 1 if current else 1}
        atomic_json(path, value)
        _event(root, 'claim_acquired' if current is None else 'claim_taken_over', **{k: v for k, v in value.items() if k != 'status'})
        return value


def _validate_claim(token):
    if not isinstance(token, dict) or token.get('status') != 'claimed':
        raise ValueError('stale_claim')
    _token(token.get('job_id'))
    _token(token.get('owner'))
    fence = token.get('fence')
    if not isinstance(fence, int) or isinstance(fence, bool) or fence < 1:
        raise ValueError('stale_claim')


def _require_claim(root, token):
    _validate_claim(token)
    _live(root, token['owner'])
    current = _json(root, f'state/claims/{token["job_id"]}.json')
    _validate_claim(current)
    if any(current[field] != token[field] for field in ('job_id', 'owner', 'fence')):
        raise ValueError('stale_claim')
    return current


def require_claim(root, token):
    with zone_lock(root):
        return _require_claim(root, token)


def scan_agent(root, owner):
    with zone_lock(root):
        _live(root, owner)
        return scan(root)


def stage_claimed(root, token, decisions):
    with zone_lock(root):
        _require_claim(root, token)
        if not isinstance(decisions, dict) or decisions.get('job_id') != token['job_id']:
            raise ValueError('claim_decision_job_mismatch')
        proposal = stage(root, decisions)
        _require_claim(root, token)
        atomic_json(safe_path(root, f'state/proposal_claims/{proposal["proposal_id"]}.json'),
                    {**token, 'proposal_id': proposal['proposal_id']})
        _event(root, 'proposal_bound', proposal_id=proposal['proposal_id'], job_id=token['job_id'], owner=token['owner'], fence=token['fence'])
        return proposal


def resume_claimed(root, token, proposal_id):
    _token(proposal_id)
    with zone_lock(root):
        _require_claim(root, token)
        binding_path = safe_path(root, f'state/proposal_claims/{proposal_id}.json')
        if not binding_path.exists():
            raise ValueError('proposal_claim_required')
        binding = _json(root, f'state/proposal_claims/{proposal_id}.json')
        if (binding.get('proposal_id') != proposal_id
                or any(binding.get(field) != token[field] for field in ('job_id', 'owner', 'fence'))):
            raise ValueError('proposal_claim_mismatch')
        proposal = _json(root, f'proposals/{proposal_id}.json')
        if proposal.get('job_id') != token['job_id']:
            raise ValueError('claim_proposal_job_mismatch')
        result = resume_approved(root, proposal_id)
        _event(root, 'approved_resume', proposal_id=proposal_id, job_id=token['job_id'], owner=token['owner'], fence=token['fence'], result=result['result']['status'])
        return result


def refresh_claimed(root, token):
    with zone_lock(root):
        _require_claim(root, token)
        refresh = refresh_job(root, token['job_id'])
        _require_claim(root, token)
        claim = claim_job(root, refresh['job_id'], token['owner'])
        _event(root, 'job_refreshed', job_id=token['job_id'], refreshed_job_id=refresh['job_id'], owner=token['owner'], fence=token['fence'])
        return {'refresh': refresh, 'claim': claim}


def complete_claimed(root, token, outcome):
    with zone_lock(root):
        _require_claim(root, token)
        result = complete_job(root, token['job_id'], outcome)
        _event(root, 'job_completed', job_id=token['job_id'], owner=token['owner'], fence=token['fence'], outcome=outcome)
        return result
