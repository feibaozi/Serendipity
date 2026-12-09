"""Targeted recovery tests; these fixed decisions do not prove Agent judgment."""
import importlib
import json
from pathlib import Path
import shutil
import sys
import unittest
import uuid

sys.dont_write_bytecode = True
PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from scripts.obsidian_market.delivery import atomic_json, digest, publish
from scripts.obsidian_market.maintenance import scan, complete_job
from scripts.obsidian_market.review import stage, accept, _object_sha


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.root = PROJECT / '_tmp/obsidian-market-zone/20261129-agent-restart/tests' / uuid.uuid4().hex[:8]
        self.root.mkdir(parents=True)
        for relative in ('pages', 'skills', 'runtime/approvals'):
            (self.root / relative).mkdir(parents=True)
        self.pages = {'pages/asset.md': '# Asset\n<!-- maintained:start -->old asset<!-- maintained:end -->\n## Handwritten\nKeep A\n',
                      'pages/chain.md': '# Chain\n<!-- maintained:start -->old chain<!-- maintained:end -->\n## Handwritten\nKeep B\n'}
        for relative, text in self.pages.items():
            (self.root / relative).write_text(text, encoding='utf-8')
        atomic_json(self.root / 'zone.json', {'zone': 'market', 'pages': list(self.pages), 'skills': ['skills/input.md']})
        (self.root / 'zone.md').write_text('Only synthetic market.', encoding='utf-8')
        (self.root / 'skills/input.md').write_text('Facts differ from opinions.', encoding='utf-8')
        publish(self.root, dict(id='N1', version='v1', kind='news', zone='market', title='Synthetic',
                 time='2026-11-28T00:00:00+00:00', body='Synthetic source', references=[], status='succeeded', synthetic=True))
        scan(self.root)
        self.job_id = scan(self.root)['job_id']
        self.module = importlib.import_module('scripts.obsidian_market.recovery')
        self.decision = {'job_id': self.job_id, 'patches': [dict(path=p, before='old ' + ('asset' if 'asset' in p else 'chain'),
                         after='new ' + ('asset' if 'asset' in p else 'chain'), reason='Synthetic change',
                         sources=['N1@v1'], fulltext_required=True) for p in self.pages], 'no_change': [], 'retention': []}

    def tearDown(self):
        if self.root.exists():
            shutil.rmtree(self.root)

    def approve(self, proposal):
        atomic_json(self.root / f'runtime/approvals/{proposal["proposal_id"]}.json',
                    {'proposal_id': proposal['proposal_id'], 'proposal_sha256': _object_sha(proposal),
                     'selection': list(self.pages), 'approved_by': 'isolated_operator'})

    def test_resume_requires_matching_exact_approval_and_rejects_path(self):
        proposal = stage(self.root, self.decision)
        with self.assertRaises(ValueError):
            self.module.resume_approved(self.root, proposal['proposal_id'])
        self.approve(proposal)
        grant_path = self.root / f'runtime/approvals/{proposal["proposal_id"]}.json'
        grant = json.loads(grant_path.read_text(encoding='utf-8'))
        grant['proposal_sha256'] = '0' * 64
        atomic_json(grant_path, grant)
        with self.assertRaises(ValueError):
            self.module.resume_approved(self.root, proposal['proposal_id'])
        grant['proposal_sha256'] = _object_sha(proposal)
        grant['selection'] = ['../outside.md']
        atomic_json(grant_path, grant)
        with self.assertRaises(ValueError):
            self.module.resume_approved(self.root, proposal['proposal_id'])
        with self.assertRaises(ValueError):
            self.module.resume_approved(self.root, '../outside')
        self.assertEqual(self.pages['pages/asset.md'], (self.root / 'pages/asset.md').read_text(encoding='utf-8'))

    def test_partial_resume_preserves_applied_mtime_and_later_handwriting(self):
        proposal = stage(self.root, self.decision)
        self.approve(proposal)
        accept(self.root, proposal['proposal_id'], list(self.pages), interrupt_after=1)
        first = self.root / 'pages/asset.md'
        second = self.root / 'pages/chain.md'
        original_mtime = first.stat().st_mtime_ns
        first_bytes = first.read_bytes()
        second.write_text(second.read_text(encoding='utf-8') + 'Later handwriting\n', encoding='utf-8')
        second_bytes = second.read_bytes()
        result = self.module.resume_approved(self.root, proposal['proposal_id'])
        self.assertEqual('conflicted', result['result']['status'])
        self.assertEqual('applied', result['result']['operations']['pages/asset.md'])
        self.assertEqual('conflict', result['result']['operations']['pages/chain.md'])
        self.assertEqual(original_mtime, first.stat().st_mtime_ns)
        self.assertEqual(first_bytes, first.read_bytes())
        self.assertEqual(second_bytes, second.read_bytes())
        self.assertEqual(result['before']['pages/asset.md'], result['after']['pages/asset.md'])
        self.assertTrue(Path(result['receipt_path']).is_file())
        repeated = self.module.resume_approved(self.root, proposal['proposal_id'])
        self.assertNotEqual(result['receipt_path'], repeated['receipt_path'])
        self.assertTrue(Path(result['receipt_path']).is_file())

    def test_refresh_current_baseline_has_lineage_is_idempotent_and_needs_new_approval(self):
        unchanged = self.module.refresh_job(self.root, self.job_id)
        self.assertEqual(self.job_id, unchanged['job_id'])
        page = self.root / 'pages/chain.md'
        page.write_text(page.read_text(encoding='utf-8') + 'Later handwriting\n', encoding='utf-8')
        current = page.read_text(encoding='utf-8')
        fresh = self.module.refresh_job(self.root, self.job_id)
        self.assertNotEqual(self.job_id, fresh['job_id'])
        self.assertEqual(self.job_id, fresh['replaces_job'])
        self.assertEqual(['pages/chain.md'], fresh['pages_changed'])
        job = json.loads(Path(fresh['job_path']).read_text(encoding='utf-8'))
        self.assertEqual(current, job['pages']['pages/chain.md'])
        self.assertEqual(digest(current), job['hashes']['pages/chain.md'])
        self.assertEqual(fresh['job_id'], self.module.refresh_job(self.root, self.job_id)['job_id'])
        self.assertFalse((self.root / f'state/completed_jobs/{self.job_id}.json').exists())
        refreshed_decision = {**self.decision, 'job_id': fresh['job_id']}
        proposal = stage(self.root, refreshed_decision)
        with self.assertRaises(ValueError):
            self.module.resume_approved(self.root, proposal['proposal_id'])
        self.assertEqual(current, page.read_text(encoding='utf-8'))

    def test_refresh_source_change_new_version_or_rules_change_rejected(self):
        source = self.root / 'inbox/N1--v1.md'
        original = source.read_bytes()
        source.write_text('tampered', encoding='utf-8')
        with self.assertRaises(ValueError):
            self.module.refresh_job(self.root, self.job_id)
        source.write_bytes(original)
        new_source = dict(id='N1', version='v2', kind='news', zone='market', title='Synthetic correction',
                          time='2026-11-29T00:00:00+00:00', body='Changed source', references=[], status='succeeded', synthetic=True)
        publish(self.root, new_source)
        with self.assertRaises(ValueError):
            self.module.refresh_job(self.root, self.job_id)
        (self.root / 'inbox/N1--v2.md').unlink()
        for relative in ('zone.md', 'skills/input.md', 'zone.json'):
            with self.subTest(relative=relative):
                path = self.root / relative
                original = path.read_bytes()
                path.write_bytes(original + b' ')
                with self.assertRaises(ValueError):
                    self.module.refresh_job(self.root, self.job_id)
                path.write_bytes(original)

    def test_completed_job_not_reissued_and_traversal_not_read(self):
        complete_job(self.root, self.job_id, 'accepted')
        with self.assertRaises(ValueError):
            self.module.refresh_job(self.root, self.job_id)
        with self.assertRaises(ValueError):
            self.module.refresh_job(self.root, '../outside')

    def test_source_and_approval_symlinks_blocked_before_read(self):
        source = self.root / 'inbox/N1--v1.md'
        target = self.root / 'synthetic-private-marker.md'
        target.write_text('SYNTHETIC_PRIVATE_DO_NOT_READ', encoding='utf-8')
        original = source.read_bytes()
        source.unlink()
        source.symlink_to(target)
        with self.assertRaises(ValueError):
            self.module.refresh_job(self.root, self.job_id)
        source.unlink()
        source.write_bytes(original)
        proposal = stage(self.root, self.decision)
        approval = self.root / f'runtime/approvals/{proposal["proposal_id"]}.json'
        approval.symlink_to(target)
        with self.assertRaises(ValueError):
            self.module.resume_approved(self.root, proposal['proposal_id'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
