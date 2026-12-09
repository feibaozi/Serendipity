"""Single frozen Web Clipper delivery. All public actions use one isolated target."""
import argparse
import json
import os
import uuid
from pathlib import Path

from . import clipper, vault
from .delivery import restrict_writes, safe_path
from .locking import zone_lock

PROJECT = clipper.PROJECT
CONTROL = PROJECT / 'v2/docs/audits/2026-12-03-clipper-write-permit'
ROOT = CONTROL / '隔离库'
PLAN = PROJECT / 'v2/docs/releases/2026-12-03-web-clipper-candidate/formal-plan.json'
STATE = 'permit.json'


def exact(relative, allowed):
    if relative not in allowed or 'private' in relative.replace('\\', '/').casefold().split('/'):
        raise ValueError('outside_exact_write_list')
    return vault.safe_path(ROOT, relative)


def prepare(plan):
    inputs = {}
    for relative, expected in plan['project_input_sha256'].items():
        path = clipper.public_file(PROJECT / relative)
        if clipper.digest(path.read_bytes()) != expected:
            raise ValueError('input_changed')
        inputs[path] = expected
    request_path, = (p for p in inputs if p.suffix == '.json')
    request = json.loads(request_path.read_bytes())
    for key in ('clip_file', 'pdf_file'):
        if Path(request[key]) not in inputs:
            raise ValueError('unbound_input')
    folder, files, material = clipper.prepare(ROOT, request)
    actual = {folder + '/' + name: clipper.digest(data) for name, data in files.items()}
    if actual != plan['immutable_new_or_reuse']:
        raise ValueError('archive_differs_from_plan')
    entry = '入口区/Serendipity/' + material['id'] + '--' + material['version'] + '.md'
    if entry != plan['entry'] or vault.sha(vault.material_text(material)) != plan['source_and_entry_sha256']:
        raise ValueError('entry_differs_from_plan')
    return folder, files, material, 'state/clipper-imports/' + inputs[request_path] + '.json'


def sync_file(path, data):
    with path.open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def commit_bundle(plan, grant, folder, files):
    allowed = plan['immutable_new_or_reuse']
    final = exact(folder + '/材料.json', allowed).parent
    if not final.exists():
        stage_rel = str(Path(folder).parent.as_posix()) + '/.stage-' + grant['nonce']
        stage = exact(stage_rel, {stage_rel})
        stage.mkdir(parents=True, exist_ok=True)
        if stage.stat().st_dev != final.parent.stat().st_dev:
            raise ValueError('different_volume')
        if any(p.name not in files for p in stage.iterdir()):
            raise ValueError('unexpected_stage_member')
        for name, data in files.items():
            target = exact(stage_rel + '/' + name, {stage_rel + '/' + n for n in files})
            if target.exists():
                old = target.read_bytes()
                if old == data:
                    continue
                if not data.startswith(old):
                    raise ValueError('staging_collision')
                target.unlink()  # Partial file inside this grant's staging directory.
            sync_file(target, data)
        stage.rename(final)
    for name, data in files.items():
        if exact(folder + '/' + name, allowed).read_bytes() != data:
            raise ValueError('immutable_archive_mismatch')


def execute(action):
    # This lock belongs to the isolated controller, outside the delivery vault.
    with zone_lock(CONTROL):
        state = safe_path(CONTROL, STATE)
        fingerprint = clipper.digest(PLAN.read_bytes())
        plan = json.loads(PLAN.read_bytes())
        if action == 'open':
            if state.exists():
                raise ValueError('permit_already_issued')
            prepare(plan)
            grant = dict(phase='open', root=str(ROOT), plan=fingerprint, nonce=uuid.uuid4().hex)
            vault.atomic_json(state, grant)
            return grant
        if not state.exists():
            raise ValueError('permit_missing')
        grant = json.loads(state.read_bytes())
        if grant['phase'] != 'open' or grant['root'] != str(ROOT) or grant['plan'] != fingerprint:
            raise ValueError('permit_closed_or_changed')
        if action == 'commit':
            folder, files, material, receipt = prepare(plan)
            allowed = [plan['entry'], 'state/locks/zone.lock', receipt]
            if not set(allowed[1:]).issubset(plan['state_write']):
                raise ValueError('state_not_approved')
            config = vault.config(ROOT)
            if len(config) != 1 or config[0]['input'] != '入口区/Serendipity':
                raise ValueError('unexpected_zone')
            with restrict_writes(ROOT, allowed), zone_lock(ROOT):
                commit_bundle(plan, grant, folder, files)
                delivery = vault.publish(ROOT, material)
                vault.atomic_json(exact(receipt, allowed), dict(delivery=delivery, archive=folder, status='delivered'))
            grant['delivery'] = delivery
        elif action != 'close':
            raise ValueError('unknown_action')
        grant['phase'] = 'closed'
        vault.atomic_json(state, grant)
        return grant


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['open', 'commit', 'close'])
    print(json.dumps(execute(parser.parse_args().action), ensure_ascii=False))
