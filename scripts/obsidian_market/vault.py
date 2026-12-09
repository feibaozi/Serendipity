"""File tools for a README-led maintenance session with centralized inputs."""
import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import uuid

import yaml

from .delivery import safe_path as checked_path, validate_material, check_write
from .locking import serialized

START = '<!-- maintained:start -->'
END = '<!-- maintained:end -->'


def safe_path(root, relative):
    path = checked_path(root, relative)
    if os.name == 'nt' and not str(path).startswith('\\\\?\\'):
        return Path('\\\\?\\' + str(path))
    return path


def atomic_json(path, value):
    path = Path(path)
    check_write(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / (uuid.uuid4().hex + '.part')
    try:
        with temporary.open('x', encoding='utf-8', newline='\n') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def read(root, relative):
    return safe_path(root, relative).read_text(encoding='utf-8')


def load(root, relative):
    return json.loads(read(root, relative))


def write(root, relative, text):
    path = safe_path(root, relative)
    check_write(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / (uuid.uuid4().hex + '.part')
    try:
        with temporary.open('x', encoding='utf-8', newline='\n') as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def config(root):
    zones = load(root, 'vault.json')['zones']
    for zone in zones:
        if zone['input'] != '入口区/' + zone['name'] or zone['content'] != '分区/' + zone['name']:
            raise ValueError('zone_mapping_invalid')
        for path in [zone['input'], zone['content'], *[zone['content'] + '/' + p for p in zone['pages'] + zone['skills']]]:
            safe_path(root, path)
    if len({z['name'] for z in zones}) != len(zones):
        raise ValueError('duplicate_zone')
    return zones


def material_text(material):
    validate_material(material)
    metadata = {key: value for key, value in material.items() if key != 'body'}
    return '<!-- vault-source ' + json.dumps(metadata, ensure_ascii=False, sort_keys=True) + ' -->\n' + material['body'] + '\n<!-- complete -->\n'


def parse(text):
    header, _, body = text.partition('\n')
    if not header.startswith('<!-- vault-source ') or not header.endswith(' -->') or not body.endswith('\n<!-- complete -->\n'):
        raise ValueError('source_incomplete')
    material = json.loads(header[len('<!-- vault-source '):-4])
    material['body'] = body[:-len('\n<!-- complete -->\n')]
    validate_material(material)
    return material


@serialized
def publish(root, material):
    zone = next(z for z in config(root) if z['name'] == 'Serendipity')
    if material['zone'] != 'market':
        raise ValueError('wrong_zone')
    text = material_text(material)
    relative = zone['input'] + '/' + material['id'] + '--' + material['version'] + '.md'
    path = safe_path(root, relative)
    duplicate = path.exists()
    if duplicate and read(root, relative) != text:
        raise ValueError('version_collision')
    if not duplicate:
        write(root, relative, text)
    return {'path': relative, 'sha256': sha(text), 'duplicate': duplicate}


@serialized
def begin(root):
    # An interrupted batch is resumed before a fresh inventory is taken.
    active = safe_path(root, 'state/vault-active.json')
    if active.exists():
        prior = load(root, 'state/vault-active.json')['batch_id']
        if not load(root, 'state/vault-batches/' + prior + '.json').get('finished'):
            return inspect(root, prior)
    items = []
    for zone in config(root):
        directory = safe_path(root, zone['input'])
        if not directory.exists():
            continue
        for entry in sorted(directory.iterdir()):
            if entry.suffix != '.md':
                continue
            relative = zone['input'] + '/' + entry.name
            text = read(root, relative)
            key = sha(relative + '\n' + text)
            if safe_path(root, 'state/vault-items/' + key + '.json').exists():
                continue
            try:
                material = parse(text)
                if material['zone'] != 'market':
                    raise ValueError('wrong_zone')
                stable = zone['content'] + '/来源/' + entry.name
                existing = safe_path(root, stable)
                if existing.exists() and read(root, stable) != text:
                    raise ValueError('source_version_collision')
                if not existing.exists():
                    write(root, stable, text)
                items.append({'item_id': key, 'zone': zone['name'], 'input': relative, 'source': stable, 'material': material})
            except (ValueError, KeyError) as error:
                items.append({'item_id': key, 'zone': zone['name'], 'input': relative, 'error': str(error)})
    batch_id = uuid.uuid4().hex
    batch = {'batch_id': batch_id, 'items': items, 'finished': not items}
    atomic_json(safe_path(root, 'state/vault-batches/' + batch_id + '.json'), batch)
    atomic_json(active, {'batch_id': batch_id})
    return inspect(root, batch_id)


def inspect(root, batch_id):
    batch = load(root, 'state/vault-batches/' + batch_id + '.json')
    batch['results'] = {}
    for item in batch['items']:
        path = 'state/vault-items/' + item['item_id'] + '.json'
        if safe_path(root, path).exists():
            batch['results'][item['item_id']] = load(root, path)
    batch['zones'] = config(root)
    return batch


def reader_indexes(root, zone):
    """Keep Obsidian folder navigation backed by actual Markdown pages."""
    for folder, title in [('来源', '版本原件'), ('审核', '维护差异'), ('维护记录', '本轮回执')]:
        relative = zone['content'] + '/' + folder
        directory = safe_path(root, relative)
        directory.mkdir(parents=True, exist_ok=True)
        entries = sorted(p for p in directory.glob('*.md') if p.name != '索引.md' and not (folder == '审核' and p.name == '待审清单.md'))
        lines = []
        pending = []
        for entry in entries:
            status = ''
            if folder == '审核' and entry.with_suffix('.json').exists():
                proposal = load(root, relative + '/' + entry.with_suffix('.json').name)
                result_path = 'state/vault-items/' + proposal['decision']['item_id'] + '.json'
                if safe_path(root, result_path).exists():
                    result = load(root, result_path)
                    current = result['proposal'] == relative + '/' + entry.with_suffix('.json').name
                    status = ' · ' + (result['status'] if current else 'superseded')
                    if current and result['status'] == 'awaiting_review':
                        pending.append(relative + '/' + entry.name)
            lines.append(f'- [{entry.stem}]({entry.name}){status}')
        if folder == '审核':
            if safe_path(root, '维护规范/视图/待我审核.base').is_file():
                write(root, '维护规范/视图/待我审核.base', pending_base(pending))
                write(root, relative + '/待审清单.md', '# 待审清单\n\n' + '\n'.join(
                    f'- [{Path(p).stem}]({Path(p).name})' for p in pending) + '\n')
        links = '\n'.join(lines)
        if folder == '维护记录':
            for entry in sorted(directory.glob('*.json')):
                if len(entry.stem) != 32:
                    continue
                record = load(root, relative + '/' + entry.name)
                links += '\n\n## 批次 ' + entry.stem + '\n'
                for result in record.get('results', {}).values():
                    links += '\n- ' + result['status'] + ' · ' + result['reason']
        write(root, relative + '/索引.md', '# ' + title + '\n\n' + links + '\n')


def pending_base(paths):
    return yaml.safe_dump({'filters': {'or': ['file.path == ' + json.dumps(p, ensure_ascii=False) for p in paths] or ['false']},
                           'views': [{'type': 'table', 'name': '待审差异', 'order': ['file.name']}]},
                          allow_unicode=True, sort_keys=False)


def protected(text):
    if not text.startswith('---\n'):
        return False
    _, separator, tail = text[4:].partition('\n---\n')
    if not separator:
        raise ValueError('frontmatter_invalid')
    metadata = yaml.safe_load(text[4:].split('\n---\n', 1)[0]) or {}
    if not isinstance(metadata, dict):
        raise ValueError('frontmatter_invalid')
    value = metadata.get('更新需审核', False)
    if not isinstance(value, bool):
        raise ValueError('review_property_invalid')
    return value


def write_page(root, path, after):
    # Preserve every byte outside the permitted maintenance span, including mixed newlines.
    original = safe_path(root, path).read_bytes().decode('utf-8')
    prefix, _, rest = original.partition(START)
    old_section, _, suffix = rest.partition(END)
    new_section = after.partition(START)[2].partition(END)[0]
    if '\r\n' in old_section:
        new_section = new_section.replace('\r\n', '\n').replace('\n', '\r\n')
    write(root, path, prefix + START + new_section + END + suffix)


def verify_source(root, item):
    if 'source' in item and sha(item['input'] + '\n' + read(root, item['source'])) != item['item_id']:
        raise ValueError('frozen_source_changed')


def validate_operations(root, proposal):
    decision = proposal['decision']
    if proposal['proposal_id'] != sha(json.dumps(decision, sort_keys=True, ensure_ascii=False)):
        raise ValueError('proposal_identity_changed')
    batch = load(root, 'state/vault-batches/' + decision['batch_id'] + '.json')
    item = next(i for i in batch['items'] if i['item_id'] == decision['item_id'])
    zone = next(z for z in config(root) if z['name'] == item['zone'])
    patches = decision.get('patches', [])
    if len(patches) != len(proposal['operations']):
        raise ValueError('proposal_operations_changed')
    for patch, operation in zip(patches, proposal['operations']):
        before = operation['before']
        if (patch['path'] not in [zone['content'] + '/' + p for p in zone['pages']]
                or operation['path'] != patch['path']
                or before.count(START) != 1 or before.count(END) != 1
                or operation['before_sha256'] != sha(before)):
            raise ValueError('proposal_operations_changed')
        prefix, _, rest = before.partition(START)
        section, _, suffix = rest.partition(END)
        if (section != patch['before']
                or operation['after'] != prefix + START + patch['after'] + END + suffix
                or operation['reason'] != patch['reason']):
            raise ValueError('proposal_operations_changed')


def apply_proposal(root, proposal, approved=False):
    validate_operations(root, proposal)
    decision = proposal['decision']
    batch = load(root, 'state/vault-batches/' + decision['batch_id'] + '.json')
    item = next(i for i in batch['items'] if i['item_id'] == decision['item_id'])
    verify_source(root, item)
    journal_path = 'state/vault-proposals/' + proposal['proposal_id'] + '.json'
    journal = load(root, journal_path) if safe_path(root, journal_path).exists() else {'operations': {}}
    for op in proposal['operations']:
        path = op['path']
        current = read(root, path)
        if journal['operations'].get(path) == 'applied':
            continue
        # A durable write intent permits recognition of a write interrupted before journal completion.
        if journal['operations'].get(path) == 'writing' and sha(current) == sha(op['after']):
            journal['operations'][path] = 'applied'
        elif sha(current) != op['before_sha256']:
            journal['operations'][path] = 'conflict'
        elif protected(current) and not approved:
            journal['operations'][path] = 'awaiting_review'
        else:
            journal['operations'][path] = 'writing'
            atomic_json(safe_path(root, journal_path), journal)
            write_page(root, path, op['after'])
            journal['operations'][path] = 'applied'
        atomic_json(safe_path(root, journal_path), journal)
    return journal


@serialized
def decide(root, decision):
    batch = load(root, 'state/vault-batches/' + decision['batch_id'] + '.json')
    item = next(i for i in batch['items'] if i['item_id'] == decision['item_id'])
    result_path = 'state/vault-items/' + item['item_id'] + '.json'
    if safe_path(root, result_path).exists():
        previous = load(root, result_path)
        if load(root, previous['proposal'])['decision'] == decision:
            return previous
        replaces = decision.get('replaces_proposal')
        if not replaces:
            return previous
        if previous['status'] not in {'conflicted', 'awaiting_review'} or previous['proposal'] != replaces:
            raise ValueError('refresh_requires_current_pending_or_conflict')
        if (previous['status'] == 'awaiting_review'
                and set(previous['operations'].values()) != {'awaiting_review'}):
            raise ValueError('pending_revision_requires_unapplied_operations')
        if (previous['status'] == 'awaiting_review'
                and safe_path(root, 'state/vault-reviews/' + Path(replaces).stem + '.json').exists()):
            raise ValueError('pending_revision_already_reviewed')
    elif decision.get('replaces_proposal'):
        raise ValueError('refresh_requires_current_conflict')
    if not decision.get('reason') or decision.get('outcome') not in {'updated', 'no_change', 'insufficient', 'invalid'}:
        raise ValueError('disposition_required')
    verify_source(root, item)
    if 'error' in item and decision.get('patches'):
        raise ValueError('invalid_source_cannot_patch')
    zone = next(z for z in config(root) if z['name'] == item['zone'])
    proposal_id = sha(json.dumps(decision, sort_keys=True, ensure_ascii=False))
    proposal_path = zone['content'] + '/审核/' + proposal_id + '.json'
    existing = load(root, proposal_path) if safe_path(root, proposal_path).exists() else None
    operations = existing['operations'] if existing else []
    for patch in ([] if existing else decision.get('patches', [])):
        path = patch['path']
        if path not in [zone['content'] + '/' + p for p in zone['pages']]:
            raise ValueError('target_not_authorized')
        current = read(root, path)
        if current.count(START) != 1 or current.count(END) != 1:
            raise ValueError('maintenance_markers_invalid')
        prefix, _, remainder = current.partition(START)
        before, _, suffix = remainder.partition(END)
        if before != patch['before']:
            raise ValueError('target_version_changed')
        if not patch.get('reason'):
            raise ValueError('patch_reason_required')
        after = prefix + START + patch['after'] + END + suffix
        operations.append({'path': path, 'before_sha256': sha(current), 'before': current, 'after': after, 'reason': patch['reason']})
    if len({o['path'] for o in operations}) != len(operations):
        raise ValueError('duplicate_target')
    proposal_id = sha(json.dumps(decision, sort_keys=True, ensure_ascii=False))
    proposal = {'proposal_id': proposal_id, 'decision': decision, 'source': item.get('source'), 'operations': operations}
    proposal_path = zone['content'] + '/审核/' + proposal_id + '.json'
    if safe_path(root, proposal_path).exists() and load(root, proposal_path) != proposal:
        raise ValueError('proposal_collision')
    atomic_json(safe_path(root, proposal_path), proposal)
    diff = '\n'.join(''.join(difflib.unified_diff(o['before'].splitlines(True), o['after'].splitlines(True), fromfile=o['path'], tofile=o['path'])) for o in operations)
    write(root, zone['content'] + '/审核/' + proposal_id + '.md', '# 维护差异\n\n' + decision['reason'] + '\n\n```diff\n' + diff + '\n```\n')
    journal = apply_proposal(root, proposal)
    statuses = set(journal['operations'].values())
    status = 'conflicted' if 'conflict' in statuses else ('awaiting_review' if 'awaiting_review' in statuses else 'completed')
    result = {'item_id': item['item_id'], 'proposal': proposal_path, 'outcome': decision['outcome'], 'status': status, 'reason': decision['reason'], **journal}
    atomic_json(safe_path(root, result_path), result)
    batch['finished'] = all(safe_path(root, 'state/vault-items/' + i['item_id'] + '.json').exists() for i in batch['items'])
    atomic_json(safe_path(root, 'state/vault-batches/' + batch['batch_id'] + '.json'), batch)
    atomic_json(safe_path(root, zone['content'] + '/维护记录/' + batch['batch_id'] + '.json'), inspect(root, batch['batch_id']))
    reader_indexes(root, zone)
    return result


@serialized
def review(root, proposal_path, action):
    proposal = load(root, proposal_path)
    identifier = proposal['proposal_id']
    decision = proposal['decision']
    if identifier != sha(json.dumps(decision, sort_keys=True, ensure_ascii=False)):
        raise ValueError('proposal_identity_changed')
    batch = load(root, 'state/vault-batches/' + decision['batch_id'] + '.json')
    item = next(i for i in batch['items'] if i['item_id'] == decision['item_id'])
    zone = next(z for z in config(root) if z['name'] == item['zone'])
    if proposal_path != zone['content'] + '/审核/' + identifier + '.json':
        raise ValueError('proposal_path_invalid')
    result_path = 'state/vault-items/' + item['item_id'] + '.json'
    current_result = load(root, result_path)
    if current_result['proposal'] != proposal_path:
        raise ValueError('proposal_superseded')
    validate_operations(root, proposal)
    grant = 'state/vault-reviews/' + identifier + '.json'
    record = {'action': action, 'proposal_sha256': sha(read(root, proposal_path))}
    if safe_path(root, grant).exists() and load(root, grant) != record:
        raise ValueError('review_already_recorded')
    if action not in {'accept', 'reject'}:
        raise ValueError('invalid_action')
    atomic_json(safe_path(root, grant), record)
    if action == 'accept':
        journal = apply_proposal(root, proposal, approved=True)
        status = 'conflicted' if 'conflict' in journal['operations'].values() else 'completed'
    else:
        journal_path = 'state/vault-proposals/' + identifier + '.json'
        journal = load(root, journal_path)
        journal['operations'] = {path: ('applied' if state == 'applied' else 'rejected') for path, state in journal['operations'].items()}
        atomic_json(safe_path(root, journal_path), journal)
        status = 'rejected'
    result_path = 'state/vault-items/' + proposal['decision']['item_id'] + '.json'
    result = load(root, result_path)
    result.update(journal)
    result['status'] = status
    atomic_json(safe_path(root, result_path), result)
    zone = next(z for z in config(root) if proposal_path.startswith(z['content'] + '/审核/'))
    batch_id = proposal['decision']['batch_id']
    atomic_json(safe_path(root, zone['content'] + '/维护记录/' + batch_id + '.json'), inspect(root, batch_id))
    reader_indexes(root, zone)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['publish', 'begin', 'inspect', 'decide', 'refresh', 'review'])
    parser.add_argument('root')
    parser.add_argument('argument', nargs='?')
    parser.add_argument('action', nargs='?')
    args = parser.parse_args()
    if args.command == 'publish': result = publish(args.root, json.loads(Path(args.argument).read_text(encoding='utf-8-sig')))
    elif args.command == 'begin': result = begin(args.root)
    elif args.command == 'inspect': result = inspect(args.root, args.argument)
    elif args.command in {'decide', 'refresh'}: result = decide(args.root, json.loads(Path(args.argument).read_text(encoding='utf-8-sig')))
    else: result = review(args.root, args.argument, args.action)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
