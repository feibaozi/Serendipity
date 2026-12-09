"""Recover approved writes or refresh stale targets without choosing knowledge edits."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from uuid import uuid4

from scripts.obsidian_market.locking import serialized

from scripts.obsidian_market.delivery import TOKEN, atomic_json, digest, safe_path
from scripts.obsidian_market.maintenance import _pending_jobs
from scripts.obsidian_market.review import _load_review, _object_sha, _sources_valid, accept


def _token(value):
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        raise ValueError('recovery_identifier_invalid')
    return value


def _json(root, relative):
    return json.loads(safe_path(root, relative).read_text(encoding='utf-8'))


@serialized
def refresh_job(root, job_id):
    """Freeze current allowed pages for re-review; source/skill changes require other work."""
    _token(job_id)
    issues = []
    if job_id not in _pending_jobs(root, issues):
        raise ValueError('refresh_pending_job_required')
    job = _json(root, f'jobs/{job_id}.json')
    config = _json(root, 'zone.json')
    if config.get('zone') != 'market' or job.get('zone') != 'market':
        raise ValueError('refresh_zone_invalid')
    for field, directory in [('pages', 'pages'), ('skills', 'skills')]:
        paths = config.get(field)
        if (not isinstance(paths, list) or any(not isinstance(path, str)
                or not re.fullmatch(directory + r'/[^/\\]+\.md', path) for path in paths)
                or len(set(path.casefold() for path in paths)) != len(paths)):
            raise ValueError('refresh_whitelist_invalid')
    if set(job['pages']) != set(config['pages']) or set(job['skills']) != set(config['skills']):
        raise ValueError('refresh_scope_changed')
    for relative in ['zone.json', 'zone.md', *config['skills']]:
        current = safe_path(root, relative).read_text(encoding='utf-8')
        if digest(current) != job['hashes'].get(relative):
            raise ValueError('refresh_context_changed')
    inventory = {identity: sorted(Path(source['path']).name for source in job['sources'].values() if source['id'] == identity)
                 for identity in {source['id'] for source in job['sources'].values()}}
    if not _sources_valid(root, job['sources'], inventory):
        raise ValueError('refresh_source_changed')
    pages = {relative: safe_path(root, relative).read_text(encoding='utf-8') for relative in config['pages']}
    changed = [relative for relative in config['pages'] if pages[relative] != job['pages'][relative]]
    if not changed:
        return {'job_id': job_id, 'job_path': str(safe_path(root, f'jobs/{job_id}.json')),
                'replaces_job': job.get('replaces_job'), 'pages_changed': []}
    packet = {key: value for key, value in job.items() if key != 'job_id'}
    packet.update(pages=pages, hashes={**job['hashes'], **{path: digest(text) for path, text in pages.items()}},
                  replaces_job=job_id, refresh_reason='target_baseline_changed')
    refreshed_id = digest(json.dumps(packet, ensure_ascii=False, sort_keys=True))
    packet['job_id'] = refreshed_id
    destination = safe_path(root, f'jobs/{refreshed_id}.json')
    if destination.exists():
        if _json(root, f'jobs/{refreshed_id}.json') != packet:
            raise ValueError('refresh_job_collision')
        if refreshed_id not in _pending_jobs(root, []):
            raise ValueError('refreshed_job_already_completed')
    else:
        atomic_json(destination, packet)
    return {'job_id': refreshed_id, 'job_path': str(destination), 'replaces_job': job_id, 'pages_changed': changed}


def _page_versions(root, operations):
    result = {}
    for operation in operations:
        path = operation['path']
        page = safe_path(root, path)
        result[path] = {'sha256': hashlib.sha256(page.read_bytes()).hexdigest(), 'mtime_ns': page.stat().st_mtime_ns}
    return result


@serialized
def resume_approved(root, proposal_id):
    """Resume the exact operator-approved preview; new previews get no inherited grant."""
    _token(proposal_id)
    try:
        approval = _json(root, f'runtime/approvals/{proposal_id}.json')
    except FileNotFoundError:
        raise ValueError('recovery_approval_required') from None
    proposal, journal = _load_review(root, proposal_id)
    expected = _object_sha(proposal)
    if (approval.get('proposal_id') != proposal_id or approval.get('approved_by') != 'isolated_operator'
            or approval.get('proposal_sha256') != expected or journal.get('proposal_sha256') != expected):
        raise ValueError('recovery_approval_mismatch')
    selection = approval.get('selection')
    allowed = {operation['path'] for operation in proposal['operations']}
    if (not isinstance(selection, list) or any(not isinstance(path, str) for path in selection)
            or len(set(selection)) != len(selection) or not set(selection).issubset(allowed)):
        raise ValueError('recovery_selection_invalid')
    for path in selection:
        safe_path(root, path)
    before = _page_versions(root, proposal['operations'])
    outcome = accept(root, proposal_id, selection)
    after = _page_versions(root, proposal['operations'])
    relative = f'runtime/recoveries/{proposal_id}-{uuid4().hex[:8]}.json'
    destination = safe_path(root, relative)
    if destination.exists():
        raise ValueError('recovery_receipt_collision')
    record = {'time': datetime.now(timezone.utc).isoformat(), 'proposal_id': proposal_id,
              'approval_sha256': expected, 'selection': selection, 'result': outcome,
              'before': before, 'after': after, 'receipt_path': str(destination)}
    atomic_json(destination, record)
    return {key: record[key] for key in ('result', 'before', 'after', 'receipt_path')}
