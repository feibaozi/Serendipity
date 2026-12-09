"""Bounded local host lifetime and durable restart reconciliation, without inference."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4

from scripts.obsidian_market.coordination import mark_agent_stopped, register_agent
from scripts.obsidian_market.delivery import TOKEN, atomic_json, safe_path
from scripts.obsidian_market.locking import zone_lock
from scripts.obsidian_market.maintenance import _pending_jobs


def _now():
    return datetime.now(timezone.utc).isoformat()


def _json(root, relative):
    return json.loads(safe_path(root, relative).read_text(encoding='utf-8'))


def _write(root, relative, value):
    atomic_json(safe_path(root, relative), value)


def _event(root, event, **fields):
    _write(root, f'host-runtime/events/{uuid4().hex}.json', {'time': _now(), 'event': event, **fields})


def _reserve_boot(root):
    path = safe_path(root, 'state/runtime-host/epoch.json')
    previous = _json(root, 'state/runtime-host/epoch.json')['epoch'] if path.exists() else 0
    if not isinstance(previous, int) or isinstance(previous, bool) or previous < 0:
        raise ValueError('host_epoch_invalid')
    epoch = previous + 1
    _write(root, 'state/runtime-host/epoch.json', {'epoch': epoch})
    boot = {'epoch': epoch, 'owners': [f'host_epoch{epoch}_a', f'host_epoch{epoch}_b'],
            'host_pid': os.getpid(), 'phase': 'boot_intent', 'created_at': _now()}
    destination = safe_path(root, f'state/runtime-host/boots/{epoch}.json')
    if destination.exists():
        raise ValueError('host_boot_intent_already_exists')
    _write(root, f'state/runtime-host/boots/{epoch}.json', boot)
    return boot


def _reconcile(root, current):
    recovered = []
    directory = safe_path(root, 'state/runtime-host/boots')
    for path in sorted(directory.glob('*.json'), key=lambda p: int(p.stem) if p.stem.isdigit() else -1):
        if not path.stem.isdigit():
            raise ValueError('host_boot_filename_invalid')
        prior = _json(root, f'state/runtime-host/boots/{path.name}')
        if prior.get('epoch') != int(path.stem):
            raise ValueError('host_boot_identity_invalid')
        if prior['epoch'] >= current['epoch']:
            continue
        if safe_path(root, f'state/runtime-host/ends/{prior["epoch"]}.json').exists():
            continue
        owners = prior.get('owners')
        if (not isinstance(owners, list) or len(owners) != 2 or len(set(owners)) != 2
                or any(not isinstance(o, str) or not TOKEN.fullmatch(o) for o in owners)):
            raise ValueError('host_boot_owners_invalid')
        for owner in owners:
            if safe_path(root, f'state/agents/{owner}.json').exists():
                mark_agent_stopped(root, owner, f'previous host lease released; recovered by epoch {current["epoch"]}')
                recovered.append(owner)
        _event(root, 'unclean_boot_reconciled', previous_epoch=prior['epoch'], epoch=current['epoch'], owners=owners)
    return sorted(set(recovered))


def _snapshot(root):
    with zone_lock(root):
        issues = []
        pending = _pending_jobs(root, issues)
        approvals = {}
        directory = safe_path(root, 'runtime/approvals')
        if directory.exists():
            for path in sorted(directory.glob('*.json')):
                relative = 'runtime/approvals/' + path.name
                allowed = safe_path(root, relative)
                content = allowed.read_bytes()
                approval = json.loads(content.decode('utf-8'))
                if not isinstance(approval, dict) or approval.get('proposal_id') != path.stem:
                    raise ValueError('host_approval_record_invalid')
                approvals[relative] = hashlib.sha256(content).hexdigest()
        return {'pending_jobs': pending, 'pending_issues': issues, 'approval_hashes': approvals}


def _close_owners(root, boot, reason):
    for owner in boot['owners']:
        if safe_path(root, f'state/agents/{owner}.json').exists():
            mark_agent_stopped(root, owner, reason)


def run_host(root, max_seconds=900, poll_interval=.2):
    """Hold an OS lifetime lease; only its successor can retire previous cohorts."""
    root = Path(root).absolute()
    if max_seconds <= 0 or poll_interval <= 0:
        raise ValueError('host_positive_runtime_limits_required')
    # Acquiring this lock, not a PID probe or timeout, proves the old host no longer owns the lease.
    with zone_lock(root, name='runtime_host'):
        boot = _reserve_boot(root)
        current = {'status': 'booting', 'epoch': boot['epoch'], 'pid': os.getpid(), 'owners': boot['owners'],
                   'started_at': _now(), 'lifetime_lock_acquired': True}
        started = time.monotonic()
        try:
            current['recovered_owners'] = _reconcile(root, boot)
            for owner in boot['owners']:
                register_agent(root, owner)
            current.update(_snapshot(root), status='running')
            _write(root, 'host-runtime/current.json', current)
            _event(root, 'host_running', **current)
            while True:
                stop = safe_path(root, 'host-runtime/stop.json')
                if stop.exists() and _json(root, 'host-runtime/stop.json').get('epoch') == boot['epoch']:
                    current.update(status='finished', reason='requested_stop')
                    break
                if time.monotonic() - started >= max_seconds:
                    current.update(status='expired', reason='deadline_exceeded')
                    break
                time.sleep(poll_interval)
        except BaseException as error:
            current.update(status='failed', error_type=type(error).__name__)
            raise
        finally:
            # Hard process termination cannot execute this path; its immutable boot intent remains open.
            _close_owners(root, boot, f'host epoch {boot["epoch"]} {current["status"]}')
            if current['status'] in {'finished', 'expired'}:
                current.update(_snapshot(root))
            current.update(finished_at=_now(), elapsed_seconds=round(time.monotonic() - started, 3))
            _write(root, f'state/runtime-host/ends/{boot["epoch"]}.json', current)
            _write(root, 'host-runtime/current.json', current)
            _event(root, 'host_closed', **current)
        return current


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--max-seconds', type=float, default=900)
    parser.add_argument('--poll-interval', type=float, default=.2)
    options = parser.parse_args()
    result = run_host(options.root, options.max_seconds, options.poll_interval)
    print(json.dumps(result, ensure_ascii=True), flush=True)
    sys.exit(0 if result['status'] == 'finished' else 2)
