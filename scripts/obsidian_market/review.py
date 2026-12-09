"""Isolated, file-only review and conditional writes; never chooses knowledge targets."""
import argparse
import difflib
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import stat
import uuid

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.obsidian_market.locking import serialized

if __name__ == '__main__':
    from maintenance import complete_job
else:
    from scripts.obsidian_market.maintenance import complete_job


START = '<!-- maintained:start -->'
END = '<!-- maintained:end -->'


def _sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _object_sha(value):
    return _sha(json.dumps(value, sort_keys=True, ensure_ascii=False))


def _safe(root, relative):
    root = Path(root).absolute()
    relative = Path(relative)
    if relative.is_absolute() or '..' in relative.parts or ':' in str(relative):
        raise ValueError('path_outside_zone')
    target = root / relative
    for part in [root, *root.parents, *list(target.parents)[:len(relative.parts)], target]:
        if part.exists() or part.is_symlink():
            info = part.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
                raise ValueError('symlink_or_reparse_blocked')
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError('path_outside_zone')
    return target


def _read(root, relative):
    return _safe(root, relative).read_text(encoding='utf-8')


def _json(root, relative):
    return json.loads(_read(root, relative))


def _write(root, relative, text):
    target = _safe(root, relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = _safe(root, str(relative) + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with temporary.open('w', encoding='utf-8', newline='\n') as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        _safe(root, relative)
        os.replace(temporary, target)
    finally:
        if temporary.exists():
            temporary.unlink()


def _write_json(root, relative, value):
    _write(root, relative, json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def _token(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_.-]+', value) or value in ('.', '..'):
        raise ValueError('invalid_identifier')
    return value


def _config(root):
    config = _json(root, 'zone.json')
    if config['zone'] != 'market':
        raise ValueError('wrong_zone')
    for path in config['pages']:
        if not path.startswith('pages/') or not path.endswith('.md'):
            raise ValueError('invalid_page_allowlist')
        _safe(root, path)
    return config


def _identities(root, sources):
    """New versions of a cited identity invalidate old review without opening them."""
    inbox = _safe(root, 'inbox')
    identities = sorted({_token(source['id']) for source in sources.values()})
    return {identity: sorted(p.name for p in inbox.iterdir() if p.name.startswith(identity + '--') and p.suffix == '.md')
            for identity in identities}


def _sources_valid(root, sources, inventory):
    if _identities(root, sources) != inventory:
        return False
    for source in sources.values():
        if not source['path'].startswith('inbox/') or Path(source['path']).parent.as_posix() != 'inbox':
            raise ValueError('invalid_source_path')
        if _sha(_read(root, source['path'])) != source['file_sha256']:
            return False
    return True


def _context_valid(root, hashes):
    for relative, fingerprint in hashes.items():
        try:
            if _sha(_read(root, relative)) != fingerprint:
                return False
        except OSError:
            return False
    return True


@serialized
def stage(root, decisions):
    """Validate a model's decisions against its frozen job; store preview only."""
    config = _config(root)
    job_id = _token(decisions['job_id'])
    job = _json(root, f'jobs/{job_id}.json')
    context_hashes = {relative: fingerprint for relative, fingerprint in job['hashes'].items()
                      if relative in ('zone.json', 'zone.md') or relative.startswith('skills/')}
    if not _context_valid(root, context_hashes):
        raise ValueError('context_version_changed')
    proposal_id = 'p-' + _sha(json.dumps(decisions, sort_keys=True, ensure_ascii=False))[:32]
    proposal_path = f'proposals/{proposal_id}.json'
    journal_path = f'state/reviews/{proposal_id}.json'
    existing_proposal = None
    if _safe(root, proposal_path).exists() and _safe(root, journal_path).exists():
        proposal, journal = _load_review(root, proposal_id)
        return {**proposal, 'status': journal['status']}
    if _safe(root, f'state/completed_jobs/{job_id}.json').exists():
        raise ValueError('job_already_completed')
    if _safe(root, proposal_path).exists():
        # Crash after immutable preview publication, before its initial journal.
        # Reconstruct from the original decision/job, never trust this orphan alone.
        existing_proposal = _json(root, proposal_path)
    sources = job['sources']
    inventory = {identity: sorted(Path(source['path']).name for source in sources.values() if source['id'] == identity)
                 for identity in {source['id'] for source in sources.values()}}
    if not _sources_valid(root, sources, inventory):
        raise ValueError('source_version_changed')
    operations, seen = [], set()
    for item in decisions.get('patches', []) + decisions.get('no_change', []):
        path = item['path']
        if path not in config['pages'] or path not in job['pages'] or path in seen:
            raise ValueError('target_not_allowed_or_duplicate')
        seen.add(path)
        if not isinstance(item.get('reason'), str) or not item['reason'].strip():
            raise ValueError('reason_required')
        if any(key not in sources for key in item.get('sources', [])):
            raise ValueError('unknown_source')
        original = _read(root, path)
        if original != job['pages'][path] or _sha(original) != job['hashes'][path]:
            raise ValueError('target_version_changed')
    for patch in decisions.get('patches', []):
        path = patch['path']
        original = _read(root, path)
        if original != job['pages'][path] or _sha(original) != job['hashes'][path]:
            raise ValueError('target_version_changed')
        if not patch.get('sources'):
            raise ValueError('patch_citation_required')
        if original.count(START) != 1 or original.count(END) != 1 or original.index(END) < original.index(START):
            raise ValueError('maintenance_markers_required')
        begin, finish = original.index(START) + len(START), original.index(END)
        if original[begin:finish] != patch['before'] or START in patch['after'] or END in patch['after']:
            raise ValueError('maintenance_section_mismatch')
        updated = original[:begin] + patch['after'] + original[finish:]
        operations.append({**patch, 'before_text': original, 'after_text': updated,
                           'before_sha256': _sha(original), 'after_sha256': _sha(updated),
                           'diff': ''.join(difflib.unified_diff(original.splitlines(True), updated.splitlines(True), fromfile=path, tofile=path))})
    proposal = {'proposal_id': proposal_id, 'job_id': job_id, 'status': 'previewed', 'operations': operations,
                'no_change': decisions.get('no_change', []), 'retention': decisions.get('retention', []),
                'sources': sources, 'source_inventory': inventory, 'context_hashes': context_hashes}
    if existing_proposal is not None:
        if existing_proposal != proposal:
            raise ValueError('proposal_changed')
    else:
        _write_json(root, proposal_path, proposal)
    _write_json(root, journal_path, {'proposal_id': proposal_id, 'proposal_sha256': _object_sha(proposal),
                                   'status': 'previewed', 'operations': {op['path']: 'pending' for op in operations}})
    _write(root, f'proposals/{proposal_id}.md', '# 隔离审阅提案\n\n' + '\n\n'.join(
        f"## {op['path']}\n\n{op['reason']}\n\n```diff\n{op['diff']}\n```" for op in operations)
        + '\n\n## 不改与原件建议\n\n```json\n' + json.dumps({'no_change': proposal['no_change'], 'retention': proposal['retention']}, ensure_ascii=False, indent=2) + '\n```\n')
    return proposal


def _load_review(root, proposal_id):
    _config(root)
    _token(proposal_id)
    proposal = _json(root, f'proposals/{proposal_id}.json')
    journal = _json(root, f'state/reviews/{proposal_id}.json')
    if _object_sha(proposal) != journal['proposal_sha256']:
        raise ValueError('proposal_changed')
    config = _config(root)
    if any(op['path'] not in config['pages'] for op in proposal['operations']):
        raise ValueError('target_no_longer_allowed')
    return proposal, journal


def _adoption(root, proposal, create=False):
    """One immutable proposal owns each job's write transaction, including partial writes."""
    relative = f'state/adoptions/{_token(proposal["job_id"])}.json'
    expected = {'job_id': proposal['job_id'], 'proposal_id': proposal['proposal_id'],
                'proposal_sha256': _object_sha(proposal)}
    path = _safe(root, relative)
    if path.exists():
        if _json(root, relative) != expected:
            raise ValueError('job_adoption_conflict')
    elif create:
        _write_json(root, relative, expected)


@serialized
def accept(root, proposal_id, selection, interrupt_after=None):
    """Test operator approves selected pages; retries reconcile each file independently."""
    proposal, journal = _load_review(root, proposal_id)
    _adoption(root, proposal)
    if journal['status'] in ('rejected', 'accepted'):
        # Repair the completion receipt if a process died after its terminal journal write.
        complete_job(root, proposal['job_id'], journal['status'])
        return journal
    if journal['status'] == 'rolled_back':
        return journal
    if _safe(root, f'state/completed_jobs/{proposal["job_id"]}.json').exists():
        raise ValueError('job_already_completed')
    allowed = {op['path'] for op in proposal['operations']}
    if not set(selection).issubset(allowed):
        raise ValueError('selection_not_in_proposal')
    if not _context_valid(root, proposal['context_hashes']):
        journal['status'] = 'context_conflict'
        _write_json(root, f'state/reviews/{proposal_id}.json', journal)
        return journal
    if not _sources_valid(root, proposal['sources'], proposal['source_inventory']):
        journal['status'] = 'source_conflict'
        _write_json(root, f'state/reviews/{proposal_id}.json', journal)
        return journal
    _adoption(root, proposal, create=True)
    completed = 0
    for operation in proposal['operations']:
        path = operation['path']
        if path not in selection:
            continue
        current_sha = _sha(_read(root, path))
        previous = journal['operations'][path]
        if current_sha == operation['after_sha256'] and previous in ('writing', 'applied'):
            journal['operations'][path] = 'applied'
        elif previous == 'applied' or current_sha != operation['before_sha256']:
            journal['operations'][path] = 'conflict'
        else:
            journal['operations'][path] = 'writing'
            journal['status'] = 'applying'
            _write_json(root, f'state/reviews/{proposal_id}.json', journal)
            # Recheck after journaling, before replacing any target.
            if _sha(_read(root, path)) != operation['before_sha256']:
                journal['operations'][path] = 'conflict'
            else:
                _write(root, path, operation['after_text'])
                journal['operations'][path] = 'applied'
                completed += 1
        _write_json(root, f'state/reviews/{proposal_id}.json', journal)
        if interrupt_after is not None and completed >= interrupt_after:
            journal['status'] = 'interrupted'
            _write_json(root, f'state/reviews/{proposal_id}.json', journal)
            return journal
    states = set(journal['operations'].values())
    journal['status'] = 'accepted' if states <= {'applied'} else 'conflicted' if 'conflict' in states else 'partial'
    _write_json(root, f'state/reviews/{proposal_id}.json', journal)
    if journal['status'] == 'accepted':
        complete_job(root, proposal['job_id'], 'accepted')
    return journal


@serialized
def reject(root, proposal_id, reason):
    proposal, journal = _load_review(root, proposal_id)
    _adoption(root, proposal)
    if any(state in ('applied', 'writing') for state in journal['operations'].values()):
        raise ValueError('cannot_reject_applied_proposal')
    if not reason.strip():
        raise ValueError('rejection_reason_required')
    journal.update(status='rejected', reason=reason)
    _write_json(root, f'state/reviews/{proposal_id}.json', journal)
    complete_job(root, proposal['job_id'], 'rejected')
    return journal


@serialized
def rollback(root, proposal_id):
    proposal, journal = _load_review(root, proposal_id)
    _adoption(root, proposal)
    for operation in proposal['operations']:
        path = operation['path']
        if journal['operations'][path] not in ('applied', 'writing', 'rolling_back'):
            continue
        current_sha = _sha(_read(root, path))
        if current_sha == operation['before_sha256']:
            journal['operations'][path] = 'rolled_back'
        elif current_sha != operation['after_sha256']:
            journal['operations'][path] = 'rollback_conflict'
        else:
            journal['operations'][path] = 'rolling_back'
            _write_json(root, f'state/reviews/{proposal_id}.json', journal)
            _write(root, path, operation['before_text'])
            journal['operations'][path] = 'rolled_back'
    journal['status'] = 'rollback_conflicted' if 'rollback_conflict' in journal['operations'].values() else 'rolled_back'
    _write_json(root, f'state/reviews/{proposal_id}.json', journal)
    return journal


def retention_preview(items):
    """Pure advice. Knowledge acceptance conveys no permission to remove originals."""
    result = []
    for item in items:
        action, consequence = 'retain', '保留原件；本函数不执行处置。'
        if item.get('fulltext_required') is True:
            action = 'retain_fulltext'
        elif item.get('retained_copy') is True:
            if item.get('same_version_content') is True and item.get('no_annotations') is True:
                action, consequence = 'propose_duplicate_cleanup', '仅建议清重复件；可读保留版和独有附件仍须复核。'
            else:
                action = 'pending_duplicate_verification'
        elif not item.get('deadline'):
            action = 'pending_deadline'
        elif item.get('fulltext_required') is not False:
            action, consequence = 'pending_dependency_verification', '全文依赖尚未核实，保留待核。'
        elif date.fromisoformat(item['deadline']) <= date.fromisoformat(item['today']):
            action, consequence = 'propose_last_original_cleanup', '仅建议另行审阅；最后全文将不可得，须留出处、要义并移除失效链接。'
        result.append({**item, 'action': action, 'consequence': consequence, 'write_performed': False})
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('action', choices=('stage', 'accept', 'reject', 'rollback'))
    parser.add_argument('value', help='decisions JSON path for stage; proposal ID otherwise')
    parser.add_argument('--select', nargs='*', default=[])
    parser.add_argument('--reason', default='隔离测试操作者拒绝')
    args = parser.parse_args()
    if args.action == 'stage':
        # Explicit operator-supplied decision file, constrained to this isolated root.
        result = stage(args.root, _json(args.root, args.value))
    elif args.action == 'accept':
        result = accept(args.root, args.value, args.select)
    elif args.action == 'reject':
        result = reject(args.root, args.value, args.reason)
    else:
        result = rollback(args.root, args.value)
    print(json.dumps(result, ensure_ascii=False, indent=2))
