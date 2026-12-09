"""Explicit offline incremental patrol; no database, model provider, or scheduler."""
import json
from pathlib import Path
import re
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.obsidian_market.locking import serialized

try:
    from .delivery import SourceError, TOKEN, atomic_json, digest, read_material_text, safe_path
except ImportError:
    from delivery import SourceError, TOKEN, atomic_json, digest, read_material_text, safe_path


def _read(root, relative):
    return safe_path(root, relative).read_text(encoding='utf-8')


@serialized
def complete_job(root, job_id, outcome):
    """Record an explicit terminal decision; partial/conflicted work stays pending."""
    if (not isinstance(job_id, str) or not TOKEN.fullmatch(job_id)
            or outcome not in {'accepted', 'rejected', 'superseded'}):
        raise ValueError('job_completion_invalid')
    job = json.loads(_read(root, f'jobs/{job_id}.json'))
    if not isinstance(job, dict) or job.get('job_id') != job_id:
        raise ValueError('job_identity_invalid')
    path = safe_path(root, f'state/completed_jobs/{job_id}.json')
    record = {'job_id': job_id, 'outcome': outcome}
    if path.exists() and json.loads(path.read_text(encoding='utf-8')) != record:
        raise ValueError('job_already_completed')
    atomic_json(path, record)
    return record


def _pending_jobs(root, issues):
    directory = safe_path(root, 'jobs')
    if not directory.exists():
        return []
    pending = []
    for entry in sorted(directory.iterdir(), key=lambda path: path.name):
        if entry.suffix != '.json':
            continue
        relative = 'jobs/' + entry.name
        try:
            path = safe_path(root, relative)
            if not path.is_file() or not TOKEN.fullmatch(entry.stem):
                raise ValueError('job_identity_invalid')
            job = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(job, dict) or job.get('job_id') != entry.stem:
                raise ValueError('job_identity_invalid')
            pending.append(entry.stem)
            completion_path = safe_path(root, f'state/completed_jobs/{entry.stem}.json')
            completion = (json.loads(completion_path.read_text(encoding='utf-8'))
                          if completion_path.exists() else None)
            if (isinstance(completion, dict) and completion.get('job_id') == entry.stem
                    and completion.get('outcome') in {'accepted', 'rejected', 'superseded'}):
                pending.pop()
        except (ValueError, OSError, KeyError, TypeError):
            issues.append({'path_digest': digest(relative), 'reason': 'job_record_invalid'})
    return pending


@serialized
def scan(root):
    root = Path(root).absolute()
    config_text = _read(root, 'zone.json')
    config = json.loads(config_text)
    if config['zone'] != 'market':
        raise ValueError('only_market_zone_enabled')
    for field, directory in [('pages', 'pages'), ('skills', 'skills')]:
        paths = config.get(field)
        if (not isinstance(paths, list) or any(not isinstance(path, str)
                or not re.fullmatch(directory + r'/[^/\\]+\.md', path) for path in paths)
                or len({path.casefold() for path in paths}) != len(paths)):
            raise ValueError('zone_path_whitelist_invalid')
    pages = {relative: _read(root, relative) for relative in config['pages']}
    skills = {relative: _read(root, relative) for relative in config['skills']}
    rules = _read(root, 'zone.md')
    state_path = safe_path(root, 'state/scan.json')
    state = json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else {
        'observed': {}, 'identities': {}, 'issued': {}, 'missing': {}}
    inbox = safe_path(root, 'inbox')
    inbox.mkdir(parents=True, exist_ok=True)
    observed, sources, issues, collisions = {}, {}, [], set()
    for entry in sorted(inbox.iterdir(), key=lambda path: path.name):
        if entry.suffix not in {'.md', '.part'}:
            continue
        relative = 'inbox/' + entry.name
        try:
            path = safe_path(root, relative)
            if not path.is_file():
                continue
            if entry.suffix == '.part':
                issues.append({'path_digest': digest(relative), 'reason': 'source_incomplete'})
                continue
            text = path.read_text(encoding='utf-8')
            fingerprint = digest(text)
            item = read_material_text(text)
            if item['zone'] != config['zone'] or item['kind'] == 'tool':
                issues.append({'path_digest': digest(relative), 'reason': 'wrong_zone_or_kind'})
                continue
            observed[relative] = fingerprint
            if state['observed'].get(relative) != fingerprint:
                issues.append({'path_digest': digest(relative), 'reason': 'awaiting_stability'})
                continue
            key = item['id'] + '@' + item['version']
            if ((key in state['identities'] and state['identities'][key] != fingerprint)
                    or (key in sources and sources[key]['file_sha256'] != fingerprint)):
                collisions.add(key)
                issues.append({'path_digest': digest(relative), 'reason': 'version_collision'})
                continue
            item.update(path=relative, file_sha256=fingerprint)
            sources.setdefault(key, item)
        except (ValueError, OSError, KeyError, TypeError) as error:
            reason = error.code if isinstance(error, SourceError) else 'source_invalid'
            issues.append({'path_digest': digest(relative), 'reason': reason})
    for key in collisions:
        sources.pop(key, None)
    missing, incremental, signatures = {}, [], {}
    for key, item in sorted(sources.items()):
        absent = sorted(reference['id'] + '@' + reference['version']
                        for reference in item['references']
                        if reference['id'] + '@' + reference['version'] not in sources)
        if absent:
            missing[key] = absent
        signature = digest(json.dumps([item['file_sha256'], absent], sort_keys=True))
        signatures[key] = signature
        if state['issued'].get(key) != signature:
            incremental.append(key)
    result = {'job_id': None, 'job_path': None, 'incremental': incremental,
              'missing_references': missing, 'issues': issues}
    if incremental:
        hashes = {relative: digest(text) for relative, text in {**pages, **skills,
                  'zone.json': config_text, 'zone.md': rules}.items()}
        hashes.update({item['path']: item['file_sha256'] for item in sources.values()})
        packet = {'zone': config['zone'], 'incremental': incremental, 'sources': sources,
                  'pages': pages, 'skills': skills, 'hashes': hashes, 'zone_rules': rules,
                  'missing_references': missing}
        job_id = digest(json.dumps(packet, ensure_ascii=False, sort_keys=True))
        packet['job_id'] = job_id
        job_path = safe_path(root, f'jobs/{job_id}.json')
        atomic_json(job_path, packet)
        result.update(job_id=job_id, job_path=str(job_path))
        for key in incremental:
            state['issued'][key] = signatures[key]
    state.update(observed=observed, missing=missing)
    state['identities'].update({key: item['file_sha256'] for key, item in sources.items()})
    atomic_json(state_path, state)
    result['pending_jobs'] = _pending_jobs(root, issues)
    return result


if __name__ == '__main__':
    print(json.dumps(scan(sys.argv[1]), ensure_ascii=False, indent=2))
