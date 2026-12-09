"""Durable candidates emitted by normal workflows, judged by a mature Agent."""
import argparse
import json
import re
from pathlib import Path

from . import selection, vault
from .delivery import validate_material
from .locking import zone_lock


def fingerprint(value):
    return vault.sha(json.dumps(value, ensure_ascii=False, sort_keys=True))


def enqueue(root, material, *, source_materials=None, workflow_context=None):
    root = selection.isolated_root(root)
    if not selection.source_enabled(root, material.get('kind')):
        raise ValueError('source_scope_disabled')
    sources = source_materials or []
    for item in [material, *sources]:
        validate_material(item)
    core = dict(policy_version=selection.POLICY_VERSION, material=material,
                source_materials=sources, focus=vault.load(root, 'selection-focus.json')['focus'])
    identity = fingerprint(core)
    path = 'state/selection-candidates/' + identity + '.json'
    with zone_lock(root, name='selection_queue'):
        duplicate = vault.safe_path(root, path).exists()
        if not duplicate:
            packet = dict(core, workflow_context=workflow_context or {})
            vault.atomic_json(vault.safe_path(root, path), dict(candidate_id=identity,
                packet=packet, snapshot_sha256=fingerprint(packet)))
        else:
            candidate(root, identity)
        latest = vault.safe_path(root, 'state/selection-results/' + identity + '.json')
        result = json.loads(latest.read_text(encoding='utf-8')) if latest.exists() else None
    return dict(status=result['outcome'] if result else 'queued', candidate_id=identity,
                path=path, duplicate=duplicate, result=result)


def candidate(root, identity):
    if not re.fullmatch('[0-9a-f]{64}', identity):
        raise ValueError('invalid_candidate_id')
    value = vault.load(root, 'state/selection-candidates/' + identity + '.json')
    packet = value['packet']
    core = {k:packet[k] for k in ('policy_version','material','source_materials','focus')}
    if (value['candidate_id'] != identity or fingerprint(core) != identity
            or fingerprint(packet) != value['snapshot_sha256']):
        raise ValueError('candidate_snapshot_changed')
    return packet


def pending(root):
    root = selection.isolated_root(root)
    directory = vault.safe_path(root, 'state/selection-candidates')
    if not directory.exists():
        return []
    rows = []
    for path in sorted(directory.glob('*.json')):
        identity = path.stem
        try:
            packet = candidate(root, identity)
            latest = vault.safe_path(root, 'state/selection-results/' + identity + '.json')
            result = json.loads(latest.read_text(encoding='utf-8')) if latest.exists() else None
        except (ValueError, KeyError, OSError) as error:
            rows.append(dict(candidate_id=identity, packet=None,
                             result=dict(outcome='hold', reason='candidate_snapshot_invalid', error=str(error))))
            continue
        if result is None or result['outcome'] == 'hold':
            rows.append(dict(candidate_id=identity, packet=packet, result=result))
    return rows


def submit(root, identity, judgment):
    root = selection.isolated_root(root)
    with zone_lock(root, name='selection_queue'):
        packet = candidate(root, identity)
        result = selection.screen(root, dict(packet, judgment=judgment))
        vault.atomic_json(vault.safe_path(root, 'state/selection-results/' + identity + '.json'), result)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    listing = commands.add_parser('pending')
    listing.add_argument('root', type=Path)
    sending = commands.add_parser('submit')
    sending.add_argument('root', type=Path)
    sending.add_argument('candidate_id')
    sending.add_argument('judgment', type=Path)
    args = parser.parse_args()
    if args.command == 'pending':
        result = pending(args.root)
    else:
        result = submit(args.root, args.candidate_id,
                        json.loads(args.judgment.read_text(encoding='utf-8')))
    print(json.dumps(result, ensure_ascii=False, indent=2))
