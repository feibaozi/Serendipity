"""Fixed inputs verify coordination only, never autonomous knowledge judgment."""
import importlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import unittest
import uuid

sys.dont_write_bytecode = True
PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from scripts.obsidian_market.delivery import atomic_json, publish
from scripts.obsidian_market.maintenance import scan, complete_job
from scripts.obsidian_market.review import accept, _object_sha


class CoordinationTests(unittest.TestCase):
    def setUp(self):
        self.root = PROJECT / '_tmp/obsidian-market-zone/20261129-concurrent/tests' / uuid.uuid4().hex[:8]
        for directory in ('pages', 'skills', 'runtime/approvals'):
            (self.root / directory).mkdir(parents=True, exist_ok=True)
        self.pages = {'pages/asset.md': '# Asset\n<!-- maintained:start -->old asset<!-- maintained:end -->\nHand A\n',
                      'pages/chain.md': '# Chain\n<!-- maintained:start -->old chain<!-- maintained:end -->\nHand B\n'}
        for path, text in self.pages.items():
            (self.root / path).write_text(text, encoding='utf-8')
        atomic_json(self.root / 'zone.json', {'zone': 'market', 'pages': list(self.pages), 'skills': ['skills/input.md']})
        (self.root / 'skills/input.md').write_text('Synthetic market skill.', encoding='utf-8')
        (self.root / 'zone.md').write_text('Only synthetic market.', encoding='utf-8')
        publish(self.root, dict(id='D1', version='v1', kind='news', zone='market', title='Synthetic',
                               time='2026-11-29T00:00:00+00:00', body='Synthetic source', references=[],
                               status='succeeded', synthetic=True))
        scan(self.root)
        self.job_id = scan(self.root)['job_id']
        self.module = importlib.import_module('scripts.obsidian_market.coordination')
        self.decision = {'job_id': self.job_id, 'patches': [dict(path=path, before='old ' + name,
                          after='new ' + name, reason='Synthetic facts', sources=['D1@v1'], fulltext_required=False)
                          for path, name in [('pages/asset.md', 'asset'), ('pages/chain.md', 'chain')]],
                         'no_change': [], 'retention': []}
        self.children = []

    def tearDown(self):
        for child in self.children:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=5)
        if self.root.exists():
            shutil.rmtree(self.root)

    def spawn(self, mode, owner='A'):
        child = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), mode, str(self.root), owner, self.job_id],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding='utf-8',
                                 env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
        self.children.append(child)
        return child

    def wait_path(self, path):
        deadline = time.monotonic() + 10
        while not path.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(path.exists(), str(path))

    def register(self, *owners):
        for owner in owners:
            self.module.register_agent(self.root, owner)

    def test_two_native_processes_claim_same_job_only_one_owner(self):
        self.register('A', 'B')
        workers = [self.spawn('--claim-worker', owner) for owner in ('A', 'B')]
        for owner in ('A', 'B'):
            self.wait_path(self.root / f'runtime/ready-{owner}.json')
        atomic_json(self.root / 'runtime/go.json', {'go': True})
        results = []
        for worker in workers:
            stdout, stderr = worker.communicate(timeout=10)
            self.assertEqual(0, worker.returncode, stdout + stderr)
            results.append(json.loads(stdout))
        self.assertEqual(['busy', 'claimed'], sorted(result['status'] for result in results))
        winner = next(result for result in results if result['status'] == 'claimed')
        self.assertEqual(1, winner['fence'])
        self.assertEqual(winner, self.module.claim_job(self.root, self.job_id, winner['owner']))
        loser = 'B' if winner['owner'] == 'A' else 'A'
        self.assertEqual('busy', self.module.claim_job(self.root, self.job_id, loser)['status'])

    def test_stop_lifecycle_does_not_wait_for_zone_and_takeover_fences_old_owner(self):
        self.register('A', 'B')
        original = self.module.claim_job(self.root, self.job_id, 'A')
        holder = self.spawn('--hold-zone')
        self.wait_path(self.root / 'runtime/zone-held.json')
        started = time.monotonic()
        stopped = self.module.mark_agent_stopped(self.root, 'A', 'platform_interrupt_confirmed')
        self.assertLess(time.monotonic() - started, 1)
        self.assertEqual('stopped', stopped['status'])
        self.assertIsNone(holder.poll())
        atomic_json(self.root / 'runtime/release.json', {'release': True})
        holder.communicate(timeout=10)
        replacement = self.module.claim_job(self.root, self.job_id, 'B')
        self.assertEqual(2, replacement['fence'])
        with self.assertRaisesRegex(ValueError, 'stale_claim|agent_stopped'):
            self.module.stage_claimed(self.root, original, self.decision)
        with self.assertRaisesRegex(ValueError, 'agent_stopped'):
            self.module.register_agent(self.root, 'A')
        self.assertEqual(self.pages['pages/asset.md'], (self.root / 'pages/asset.md').read_text(encoding='utf-8'))

    def test_exact_approval_partial_resume_handwriting_and_new_review(self):
        self.register('A', 'B')
        first = self.module.claim_job(self.root, self.job_id, 'A')
        proposal = self.module.stage_claimed(self.root, first, self.decision)
        with self.assertRaisesRegex(ValueError, 'approval_required'):
            self.module.resume_claimed(self.root, first, proposal['proposal_id'])
        grant = {'proposal_id': proposal['proposal_id'], 'proposal_sha256': _object_sha(proposal),
                 'selection': list(self.pages), 'approved_by': 'isolated_operator'}
        atomic_json(self.root / f'runtime/approvals/{proposal["proposal_id"]}.json', grant)
        accept(self.root, proposal['proposal_id'], list(self.pages), interrupt_after=1)
        asset = self.root / 'pages/asset.md'
        asset_bytes, asset_mtime = asset.read_bytes(), asset.stat().st_mtime_ns
        chain = self.root / 'pages/chain.md'
        chain.write_text(chain.read_text(encoding='utf-8') + 'Later handwriting\n', encoding='utf-8')
        handwritten = chain.read_bytes()
        self.module.mark_agent_stopped(self.root, 'A', 'platform_interrupt_confirmed')
        second = self.module.claim_job(self.root, self.job_id, 'B')
        with self.assertRaisesRegex(ValueError, 'stale_claim|agent_stopped'):
            self.module.resume_claimed(self.root, first, proposal['proposal_id'])
        with self.assertRaisesRegex(ValueError, 'proposal_claim_required|proposal_claim_mismatch'):
            self.module.resume_claimed(self.root, second, proposal['proposal_id'])
        self.module.stage_claimed(self.root, second, self.decision)
        result = self.module.resume_claimed(self.root, second, proposal['proposal_id'])
        self.assertEqual('conflicted', result['result']['status'])
        self.assertEqual(asset_bytes, asset.read_bytes())
        self.assertEqual(asset_mtime, asset.stat().st_mtime_ns)
        self.assertEqual(handwritten, chain.read_bytes())
        refreshed = self.module.refresh_claimed(self.root, second)
        self.assertEqual(self.job_id, refreshed['refresh']['replaces_job'])
        token = refreshed['claim']
        self.assertEqual('claimed', token['status'])
        self.assertEqual(1, token['fence'])
        self.assertNotEqual(self.job_id, token['job_id'])
        new_decision = {'job_id': token['job_id'], 'patches': [self.decision['patches'][1]],
                        'no_change': [dict(path='pages/asset.md', reason='Already applied', sources=['D1@v1'])], 'retention': []}
        new_proposal = self.module.stage_claimed(self.root, token, new_decision)
        with self.assertRaisesRegex(ValueError, 'approval_required'):
            self.module.resume_claimed(self.root, token, new_proposal['proposal_id'])
        self.assertEqual(handwritten, chain.read_bytes())

    def test_paths_bad_tokens_terminal_and_idempotent_registration(self):
        self.register('A')
        original = self.module.register_agent(self.root, 'A')
        self.assertEqual('live', original['status'])
        token = self.module.claim_job(self.root, self.job_id, 'A')
        self.assertEqual(token, self.module.claim_job(self.root, self.job_id, 'A'))
        self.module.require_claim(self.root, token)
        for bad in ('../outside', 'A/B', ''):
            with self.assertRaises(ValueError):
                self.module.register_agent(self.root, bad)
        for changes in ({'owner': '../outside'}, {'fence': 0}, {'fence': True}, {'job_id': '../outside'}, {'status': 'busy'}):
            with self.assertRaises(ValueError):
                self.module.require_claim(self.root, {**token, **changes})
        with self.assertRaises(ValueError):
            self.module.stage_claimed(self.root, token, {**self.decision, 'job_id': 'different'})
        self.module.complete_claimed(self.root, token, 'rejected')
        self.assertEqual('terminal', self.module.claim_job(self.root, self.job_id, 'A')['status'])
        with self.assertRaises(ValueError):
            self.module.refresh_claimed(self.root, token)

    def test_claim_and_lifecycle_symlinks_are_rejected_before_read(self):
        self.register('A')
        claim = self.module.claim_job(self.root, self.job_id, 'A')
        outside = self.root / 'unreadable-marker.json'
        marker = 'SYNTHETIC_PRIVATE_COORDINATION_MARKER'
        outside.write_text(json.dumps({'marker': marker}), encoding='utf-8')
        claim_path = self.root / f'state/claims/{self.job_id}.json'
        claim_path.unlink()
        claim_path.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, 'reparse|symlink'):
            self.module.claim_job(self.root, self.job_id, 'A')
        claim_path.unlink()
        atomic_json(claim_path, claim)
        lifecycle = self.root / 'state/agents/A.json'
        lifecycle.unlink()
        lifecycle.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, 'reparse|symlink'):
            self.module.require_claim(self.root, claim)
        with self.assertRaisesRegex(ValueError, 'reparse|symlink'):
            self.module.mark_agent_stopped(self.root, 'A', 'platform_interrupt_confirmed')
        self.assertEqual({'marker': marker}, json.loads(outside.read_text(encoding='utf-8')))
        self.assertTrue(all(marker not in path.read_text(encoding='utf-8')
                            for path in (self.root / 'state/coordination-events').glob('*.json')))


def helper(mode, root, owner, job_id):
    from scripts.obsidian_market.coordination import claim_job
    from scripts.obsidian_market.locking import zone_lock
    root = Path(root)
    if mode == '--claim-worker':
        atomic_json(root / f'runtime/ready-{owner}.json', {'ready': True})
        deadline = time.monotonic() + 10
        while not (root / 'runtime/go.json').exists():
            if time.monotonic() >= deadline:
                raise TimeoutError('claim barrier')
            time.sleep(0.01)
        print(json.dumps(claim_job(root, job_id, owner)))
    else:
        with zone_lock(root):
            atomic_json(root / 'runtime/zone-held.json', {'held': True})
            deadline = time.monotonic() + 10
            while not (root / 'runtime/release.json').exists():
                if time.monotonic() >= deadline:
                    raise TimeoutError('release barrier')
                time.sleep(0.01)


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] in ('--claim-worker', '--hold-zone'):
        helper(*sys.argv[1:])
    else:
        unittest.main(verbosity=2)
