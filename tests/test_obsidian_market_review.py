import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import unittest
import uuid


ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / '_tmp/obsidian-market-zone/20261129/review-tests'


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.work = BASE / uuid.uuid4().hex
        self.assertTrue(self.work.resolve().is_relative_to((ROOT / '_tmp/obsidian-market-zone/20261129').resolve()))
        if self.work.exists():
            shutil.rmtree(self.work)
        self.work.mkdir(parents=True)
        spec = importlib.util.spec_from_file_location('market_review', ROOT / 'scripts/obsidian_market/review.py')
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        for name in ('pages', 'jobs', 'inbox', 'skills'):
            (self.work / name).mkdir()
        zone_text = json.dumps({'zone': 'market', 'pages': ['pages/asset.md', 'pages/chain.md'], 'skills': ['skills/input.md']})
        (self.work / 'zone.json').write_text(zone_text)
        (self.work / 'zone.md').write_text('Synthetic zone rules')
        (self.work / 'skills/input.md').write_text('Synthetic input skill')
        self.pages = {'pages/asset.md': '# Asset\n<!-- maintained:start -->old asset<!-- maintained:end -->\n## 手写\n保留 A\n',
                      'pages/chain.md': '# Chain\n<!-- maintained:start -->old chain<!-- maintained:end -->\n## 手写\n保留 B\n'}
        for path, text in self.pages.items():
            (self.work / path).write_text(text, encoding='utf-8')
        self.source = 'synthetic source v1'
        (self.work / 'inbox/N1--v1.md').write_text(self.source)
        self.job = {'job_id': 'j1', 'pages': self.pages, 'sources': {'N1@v1': {'id': 'N1', 'version': 'v1', 'path': 'inbox/N1--v1.md', 'file_sha256': sha(self.source)}},
                    'hashes': {p: sha(t) for p, t in self.pages.items()}}
        self.job['hashes']['inbox/N1--v1.md'] = sha(self.source)
        self.job['hashes'].update({'zone.json': sha(zone_text), 'zone.md': sha('Synthetic zone rules'),
                                   'skills/input.md': sha('Synthetic input skill')})
        (self.work / 'jobs/j1.json').write_text(json.dumps(self.job))
        self.decisions = {'job_id': 'j1', 'patches': [{'path': path, 'before': 'old ' + ('asset' if 'asset' in path else 'chain'),
                       'after': 'new ' + ('asset' if 'asset' in path else 'chain'), 'reason': 'new evidence', 'sources': ['N1@v1'], 'fulltext_required': True} for path in self.pages],
                       'no_change': [], 'retention': []}

    def tearDown(self):
        self.assertTrue(self.work.resolve().is_relative_to((ROOT / '_tmp/obsidian-market-zone/20261129').resolve()))
        if self.work.exists():
            shutil.rmtree(self.work)

    def test_stage_diff_and_partial_resume_preserve_handwriting(self):
        proposal = self.module.stage(self.work, self.decisions)
        self.assertIn('old asset', proposal['operations'][0]['diff'])
        self.assertIn('new asset', proposal['operations'][0]['diff'])
        result = self.module.accept(self.work, proposal['proposal_id'], list(self.pages), interrupt_after=1)
        self.assertEqual(result['status'], 'interrupted')
        self.assertFalse((self.work / 'state/completed_jobs/j1.json').exists())
        first = (self.work / 'pages/asset.md').read_bytes()
        result = self.module.accept(self.work, proposal['proposal_id'], list(self.pages))
        self.assertEqual(result['status'], 'accepted')
        self.assertEqual(json.loads((self.work / 'state/completed_jobs/j1.json').read_text())['outcome'], 'accepted')
        (self.work / 'state/completed_jobs/j1.json').unlink()
        self.module.accept(self.work, proposal['proposal_id'], list(self.pages))
        self.assertTrue((self.work / 'state/completed_jobs/j1.json').exists())
        self.assertEqual(first, (self.work / 'pages/asset.md').read_bytes())
        self.assertIn('保留 B', (self.work / 'pages/chain.md').read_text(encoding='utf-8'))

    def test_hand_edit_blocks_only_pending_page_and_rollback(self):
        proposal = self.module.stage(self.work, self.decisions)
        self.module.accept(self.work, proposal['proposal_id'], list(self.pages), interrupt_after=1)
        page = self.work / 'pages/chain.md'
        page.write_text(page.read_text(encoding='utf-8') + 'later handwriting', encoding='utf-8')
        result = self.module.accept(self.work, proposal['proposal_id'], list(self.pages))
        self.assertEqual(result['operations']['pages/chain.md'], 'conflict')
        self.assertFalse((self.work / 'state/completed_jobs/j1.json').exists())
        first = self.work / 'pages/asset.md'
        first.write_text(first.read_text(encoding='utf-8') + 'later A', encoding='utf-8')
        result = self.module.rollback(self.work, proposal['proposal_id'])
        self.assertEqual(result['operations']['pages/asset.md'], 'rollback_conflict')
        self.assertIn('later A', first.read_text(encoding='utf-8'))

    def test_crash_after_write_before_journal_update_recovers(self):
        proposal = self.module.stage(self.work, self.decisions)
        op = proposal['operations'][0]
        (self.work / op['path']).write_text(op['after_text'], encoding='utf-8')
        journal_path = self.work / 'state/reviews' / (proposal['proposal_id'] + '.json')
        journal = json.loads(journal_path.read_text())
        journal['operations'][op['path']] = 'writing'
        journal_path.write_text(json.dumps(journal))
        result = self.module.accept(self.work, proposal['proposal_id'], [op['path']])
        self.assertEqual(result['operations'][op['path']], 'applied')

    def test_rejection_persists_and_invalid_paths_block(self):
        proposal = self.module.stage(self.work, self.decisions)
        self.module.reject(self.work, proposal['proposal_id'], 'test rejection')
        self.assertEqual(json.loads((self.work / 'state/completed_jobs/j1.json').read_text())['outcome'], 'rejected')
        self.assertEqual(self.module.stage(self.work, self.decisions)['status'], 'rejected')
        self.assertEqual(self.module.accept(self.work, proposal['proposal_id'], list(self.pages))['status'], 'rejected')
        self.decisions['patches'][0]['path'] = '../outside.md'
        with self.assertRaises(ValueError):
            self.module.stage(self.work, self.decisions)

    def test_source_change_and_new_correction_invalidate(self):
        proposal = self.module.stage(self.work, self.decisions)
        from scripts.obsidian_market.delivery import publish
        publish(self.work, {'id': 'N1', 'version': 'v2', 'kind': 'news', 'zone': 'market', 'title': 'Correction',
                      'time': '2026-11-29T12:00:00+08:00', 'body': 'Synthetic corrected source',
                      'references': [], 'status': 'succeeded', 'synthetic': True})
        result = self.module.accept(self.work, proposal['proposal_id'], list(self.pages))
        self.assertEqual(result['status'], 'source_conflict')
        self.assertEqual((self.work / 'pages/asset.md').read_text(encoding='utf-8'), self.pages['pages/asset.md'])

    def test_changed_source_before_stage_and_missing_citation_rejected(self):
        self.decisions['patches'][0]['sources'] = []
        with self.assertRaises(ValueError):
            self.module.stage(self.work, self.decisions)

    def test_selection_outside_proposal_rejected_before_read(self):
        proposal = self.module.stage(self.work, self.decisions)
        with self.assertRaisesRegex(ValueError, 'selection_not_in_proposal'):
            self.module.accept(self.work, proposal['proposal_id'], ['../outside.md'])

    def test_retention_never_cleans_fulltext_or_without_deadline(self):
        result = self.module.retention_preview([
            {'key': 'N1@v1', 'fulltext_required': True, 'deadline': '2026-11-01', 'today': '2026-11-29'},
            {'key': 'B1@v1', 'fulltext_required': False, 'deadline': None, 'today': '2026-11-29'},
            {'key': 'B2@v1', 'fulltext_required': False, 'deadline': '2026-11-01', 'today': '2026-11-29'},
            {'key': 'B3@v1', 'retained_copy': True, 'same_version_content': True, 'no_annotations': False},
            {'key': 'B4@v1', 'retained_copy': True, 'same_version_content': True, 'no_annotations': True},
        ])
        self.assertEqual([row['action'] for row in result], ['retain_fulltext', 'pending_deadline', 'propose_last_original_cleanup', 'pending_duplicate_verification', 'propose_duplicate_cleanup'])
        self.assertIn('最后全文将不可得', result[2]['consequence'])

    def test_changed_source_before_stage_is_rejected(self):
        self.decisions['patches'][0]['sources'] = ['N1@v1']
        (self.work / 'inbox/N1--v1.md').write_text('tampered')
        with self.assertRaises(ValueError):
            self.module.stage(self.work, self.decisions)

    def test_proposal_tampering_rejected(self):
        proposal = self.module.stage(self.work, self.decisions)
        path = self.work / 'proposals' / (proposal['proposal_id'] + '.json')
        data = json.loads(path.read_text(encoding='utf-8'))
        data['operations'][0]['after_text'] = 'tampered'
        path.write_text(json.dumps(data), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'proposal_changed'):
            self.module.accept(self.work, proposal['proposal_id'], list(self.pages))

    def test_new_version_after_job_before_stage_rejected(self):
        from scripts.obsidian_market.delivery import publish
        publish(self.work, {'id': 'N1', 'version': 'v2', 'kind': 'news', 'zone': 'market', 'title': 'Correction',
                      'time': '2026-11-29T12:00:00+08:00', 'body': 'Synthetic corrected source',
                      'references': [], 'status': 'succeeded', 'synthetic': True})
        with self.assertRaisesRegex(ValueError, 'source_version_changed'):
            self.module.stage(self.work, self.decisions)

    def test_symlink_blocked_before_read(self):
        target = self.work / 'outside'
        target.mkdir()
        link = self.work / 'linked'
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError as exc:
            self.skipTest('OS denies creating test symlink: ' + type(exc).__name__)
        with self.assertRaisesRegex(ValueError, 'symlink_or_reparse_blocked'):
            self.module._read(self.work, 'linked/secret.md')

    def test_rollback_recovers_both_crash_windows(self):
        proposal = self.module.stage(self.work, self.decisions)
        self.module.accept(self.work, proposal['proposal_id'], list(self.pages))
        journal_path = self.work / 'state/reviews' / (proposal['proposal_id'] + '.json')
        journal = json.loads(journal_path.read_text())
        for operation in proposal['operations']:
            journal['operations'][operation['path']] = 'rolling_back'
        # Asset has not yet restored; chain restored, process died before journal update.
        chain = proposal['operations'][1]
        (self.work / chain['path']).write_text(chain['before_text'], encoding='utf-8')
        journal_path.write_text(json.dumps(journal))
        result = self.module.rollback(self.work, proposal['proposal_id'])
        self.assertEqual(result['status'], 'rolled_back')
        self.assertEqual(set(result['operations'].values()), {'rolled_back'})
        for path, original in self.pages.items():
            self.assertEqual((self.work / path).read_text(encoding='utf-8'), original)

    def test_rollback_recovery_preserves_handwriting(self):
        proposal = self.module.stage(self.work, self.decisions)
        self.module.accept(self.work, proposal['proposal_id'], list(self.pages))
        journal_path = self.work / 'state/reviews' / (proposal['proposal_id'] + '.json')
        journal = json.loads(journal_path.read_text())
        journal['operations']['pages/asset.md'] = 'rolling_back'
        journal_path.write_text(json.dumps(journal))
        asset = self.work / 'pages/asset.md'
        changed = asset.read_text(encoding='utf-8') + 'later hand edit'
        asset.write_text(changed, encoding='utf-8')
        result = self.module.rollback(self.work, proposal['proposal_id'])
        self.assertEqual(result['status'], 'rollback_conflicted')
        self.assertEqual(result['operations']['pages/asset.md'], 'rollback_conflict')
        self.assertEqual(asset.read_text(encoding='utf-8'), changed)

    def test_context_changed_before_stage_rejected(self):
        for relative in ('zone.json', 'zone.md', 'skills/input.md'):
            with self.subTest(relative=relative):
                path = self.work / relative
                original = path.read_text(encoding='utf-8')
                path.write_text(original + (' ' if relative.endswith('.json') else ' amended'), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'context_version_changed'):
                    self.module.stage(self.work, self.decisions)
                path.write_text(original, encoding='utf-8')

    def test_context_changed_after_stage_blocks_accept(self):
        proposal = self.module.stage(self.work, self.decisions)
        for relative in ('zone.json', 'zone.md', 'skills/input.md'):
            with self.subTest(relative=relative):
                path = self.work / relative
                original = path.read_text(encoding='utf-8')
                path.write_text(original + (' ' if relative.endswith('.json') else ' amended'), encoding='utf-8')
                result = self.module.accept(self.work, proposal['proposal_id'], list(self.pages))
                self.assertEqual(result['status'], 'context_conflict')
                for target, before in self.pages.items():
                    self.assertEqual((self.work / target).read_text(encoding='utf-8'), before)
                path.write_text(original, encoding='utf-8')

    def test_stage_recovers_proposal_before_journal_crash(self):
        proposal = self.module.stage(self.work, self.decisions)
        proposal_path = self.work / 'proposals' / (proposal['proposal_id'] + '.json')
        journal_path = self.work / 'state/reviews' / (proposal['proposal_id'] + '.json')
        proposal_bytes = proposal_path.read_bytes()
        journal_path.unlink()
        recovered = self.module.stage(self.work, self.decisions)
        self.assertEqual(recovered, proposal)
        self.assertEqual(proposal_path.read_bytes(), proposal_bytes)
        self.assertEqual(set(json.loads(journal_path.read_text())['operations'].values()), {'pending'})
        self.assertFalse((self.work / 'state/completed_jobs/j1.json').exists())

    def test_stage_missing_journal_rejects_tampered_proposal(self):
        proposal = self.module.stage(self.work, self.decisions)
        proposal_path = self.work / 'proposals' / (proposal['proposal_id'] + '.json')
        journal_path = self.work / 'state/reviews' / (proposal['proposal_id'] + '.json')
        journal_path.unlink()
        changed = json.loads(proposal_path.read_text(encoding='utf-8'))
        changed['operations'][0]['reason'] = 'unreviewed injected reason'
        proposal_path.write_text(json.dumps(changed), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'proposal_changed'):
            self.module.stage(self.work, self.decisions)
        self.assertFalse(journal_path.exists())

    def test_stage_missing_journal_rechecks_target_and_source(self):
        proposal = self.module.stage(self.work, self.decisions)
        journal_path = self.work / 'state/reviews' / (proposal['proposal_id'] + '.json')
        journal_path.unlink()
        for relative, expected in [('pages/asset.md', 'target_version_changed'),
                                   ('inbox/N1--v1.md', 'source_version_changed'),
                                   ('zone.md', 'context_version_changed')]:
            with self.subTest(relative=relative):
                path = self.work / relative
                original = path.read_text(encoding='utf-8')
                path.write_text(original + 'changed', encoding='utf-8')
                with self.assertRaisesRegex(ValueError, expected):
                    self.module.stage(self.work, self.decisions)
                self.assertFalse(journal_path.exists())
                path.write_text(original, encoding='utf-8')


if __name__ == '__main__':
    unittest.main()

