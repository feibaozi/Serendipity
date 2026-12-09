"""Single approved AKShare trial. No background service or persistent enable switch."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

from . import preparation, selection_queue, vault
from .delivery import restrict_writes, validate_material

PROJECT = Path(__file__).resolve().parents[2]
BATCH = PROJECT / 'v2/docs/audits/2026-12-01-s5-akshare-trial'
ROOT = Path('D:/个人知识库')
SOURCE = 'akshare_news/news_cctv'
DAY = '2026-11-30'
LIMIT = 20
ALLOWED = (
    '入口区/Serendipity/', '分区/Serendipity/来源/',
    '分区/Serendipity/审核/', '分区/Serendipity/维护记录/',
    'state/locks/zone.lock', 'state/vault-active.json',
    'state/vault-batches/', 'state/vault-items/', 'state/vault-proposals/',
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def store(state):
    vault.atomic_json(BATCH / 'trial-state.json', state)


def state_in(phases):
    state = json.loads((BATCH / 'trial-state.json').read_text(encoding='utf-8'))
    if (state['phase'] not in phases or state['source'] != SOURCE or state['day'] != DAY
            or state['limit'] != LIMIT or state['target'] != str(ROOT)):
        raise ValueError('trial_closed_or_scope_mismatch')
    return state


def validate_response(value):
    data = value.get('data') or {}
    rows = data.get('records') or []
    if (not value.get('ok') or data.get('source_status') != 'ready'
            or data.get('truncated') or data.get('next_cursor')
            or not isinstance(rows, list) or not rows or len(rows) > LIMIT
            or data.get('source_id') != SOURCE
            or data.get('requested_window') != {'start_date': DAY, 'end_date': DAY}):
        raise ValueError('incomplete_empty_or_over_limit_response')
    for row in rows:
        if not isinstance(row, dict) or str(row.get('published_at') or '')[:10] != DAY:
            raise ValueError('wrong_publication_day')
    return rows


def prepare(response, *, approved=False):
    if not approved:
        raise ValueError('explicit_trial_execution_required')
    if (BATCH / 'trial-state.json').exists():
        raise ValueError('trial_already_created')
    rows = validate_response(response)
    preflight = preparation.check_library(ROOT)
    if list((ROOT / '入口区/Serendipity').glob('*.md')) or (ROOT / 'state/vault-active.json').exists():
        raise ValueError('existing_inventory_requires_reconciliation')
    BATCH.mkdir(parents=True, exist_ok=True)
    stage = BATCH / 'screening'
    shutil.copytree(PROJECT / 'v2/docs/releases/2026-11-29-personal-knowledge-candidate/vault', stage)
    vault.atomic_json(stage / 'selection-focus.json', vault.load(ROOT, 'selection-focus.json'))
    baseline = {}
    for page in preflight['pages']:
        relative = page['path']
        baseline[relative] = digest(ROOT / relative)
        # Copy current bytes; do not install candidate content over the live library.
        (stage / relative).write_bytes((ROOT / relative).read_bytes())
    vault.atomic_json(BATCH / 'source-response.json', response)
    candidates = []
    for row in rows:
        # Use the normal fact normalizer in memory, without calling its database writer.
        from app.data_history.news import normalize_news_record
        article = normalize_news_record(row, source_id=SOURCE, data_version='limited_S5_20261130')
        value = preparation.prepare_article(article, {
            'targeted': {'status': 'not_run_in_this_manual_trial'},
            'shared': {'status': 'not_run_in_this_manual_trial'}})
        if value['status'] != 'ready_for_agent_screening':
            raise ValueError('incomplete_article_requires_review')
        material = value['material']
        validate_material(material)
        packet = selection_queue.enqueue(stage, material, workflow_context={
            'trigger': 'approved_limited_S5', 'source_id': SOURCE, 'day': DAY})
        candidates.append(packet['candidate_id'])
    state = dict(phase='screening', source=SOURCE, day=DAY, limit=LIMIT,
                 target=str(ROOT), candidates=candidates, baseline=baseline,
                 source_response_sha256=digest(BATCH / 'source-response.json'),
                 published=[], allowed_writes=list(ALLOWED), enabled=True)
    store(state)
    return state


def publish(*, approved=False):
    if not approved:
        raise ValueError('explicit_trial_execution_required')
    state = state_in({'screening', 'publishing'})
    if digest(BATCH / 'source-response.json') != state['source_response_sha256']:
        raise ValueError('frozen_source_changed')
    validate_response(json.loads((BATCH / 'source-response.json').read_text(encoding='utf-8')))
    stage = BATCH / 'screening'
    if selection_queue.pending(stage):
        raise ValueError('screening_not_complete')
    materials = []
    for identity in state['candidates']:
        packet = selection_queue.candidate(stage, identity)
        result = vault.load(stage, 'state/selection-results/' + identity + '.json')
        material = packet['material']
        if (material['synthetic'] is not False or material['kind'] != 'news'
                or material['metadata']['source_id'] != SOURCE or material['time'] != DAY):
            raise ValueError('material_outside_approved_scope')
        if result['outcome'] == 'deliver':
            text = vault.material_text(material)
            for receipt in result['deliveries']:
                if vault.read(stage, receipt['path']) != text:
                    raise ValueError('screened_original_changed')
            if len(result['deliveries']) != 1:
                raise ValueError('one_original_per_admission_required')
            materials.append(material)
        elif result['outcome'] != 'skip':
            raise ValueError('unresolved_candidate')
    preparation.check_library(ROOT)
    if any(digest(ROOT / p) != h for p, h in state['baseline'].items()):
        raise ValueError('live_baseline_changed_reconcile_before_publish')
    state['phase'] = 'publishing'
    store(state)
    for material in materials:
        with restrict_writes(ROOT, ALLOWED):
            receipt = vault.publish(ROOT, material)
        if not any(x['path'] == receipt['path'] for x in state['published']):
            state['published'].append(receipt)
        store(state)
    state['phase'] = 'published'
    store(state)
    return state


def maintain(command, decision=None, *, approved=False):
    if not approved:
        raise ValueError('explicit_trial_execution_required')
    state = state_in({'published', 'maintaining'})
    expected = {x['path'] for x in state['published']}
    actual = {p.relative_to(ROOT).as_posix() for p in (ROOT / '入口区/Serendipity').glob('*.md')}
    if actual != expected:
        raise ValueError('inventory_changed_outside_approved_batch')
    with restrict_writes(ROOT, ALLOWED):
        if command == 'begin':
            value = vault.begin(ROOT)
        elif command == 'decide':
            batch = vault.inspect(ROOT, decision['batch_id'])
            if any(x['input'] not in expected for x in batch['items']):
                raise ValueError('batch_contains_unapproved_input')
            value = vault.decide(ROOT, decision)
        else:
            raise ValueError('unsupported_trial_action')
    state['phase'] = 'maintaining'
    store(state)
    return value


def close():
    state = state_in({'screening', 'publishing', 'published', 'maintaining'})
    state['phase'] = 'closed'
    state['enabled'] = False
    state['pages_unchanged'] = all(digest(ROOT / p) == h for p, h in state['baseline'].items())
    store(state)
    return state


if __name__ == '__main__':
    sys.path.insert(0, str(PROJECT / 'v2/backend'))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['prepare', 'publish', 'begin', 'decide', 'close', 'status'])
    parser.add_argument('--execute-approved-batch', action='store_true')
    parser.add_argument('--file', type=Path)
    args = parser.parse_args()
    if args.command == 'prepare':
        value = prepare(json.loads(args.file.read_text(encoding='utf-8')), approved=args.execute_approved_batch)
    elif args.command == 'publish':
        value = publish(approved=args.execute_approved_batch)
    elif args.command in {'begin', 'decide'}:
        decision = json.loads(args.file.read_text(encoding='utf-8')) if args.file else None
        value = maintain(args.command, decision, approved=args.execute_approved_batch)
    elif args.command == 'close':
        value = close()
    else:
        value = json.loads((BATCH / 'trial-state.json').read_text(encoding='utf-8'))
    print(json.dumps(value, ensure_ascii=False, indent=2))
