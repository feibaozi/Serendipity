import json
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch
import uuid

MODULE_DIR = Path(__file__).resolve().parents[1] / 'scripts' / 'obsidian_market'
sys.path.insert(0, str(MODULE_DIR))
from delivery import publish, read_material, safe_path
from maintenance import scan


def material(identity='N1', version='v1', kind='news', **changes):
    item = dict(id=identity, version=version, kind=kind, zone='market', title='合成资料',
                time='2026-11-20T10:00:00+08:00', body='合成正文。', references=[],
                status='succeeded', synthetic=True)
    item.update(changes)
    return item


class DeliveryScanTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parents[1] / '_tmp/obsidian-market-zone/20261129/delivery-tests' / uuid.uuid4().hex
        self.root.mkdir(parents=True)
        (self.root / 'zone.json').write_text(json.dumps(dict(zone='market', pages=['pages/asset.md'], skills=['skills/input.md'])), encoding='utf-8')
        (self.root / 'pages').mkdir()
        (self.root / 'pages/asset.md').write_text('# 合成资产\n未见阶段变化。', encoding='utf-8')
        (self.root / 'skills').mkdir()
        (self.root / 'skills/input.md').write_text('区别披露与意见。', encoding='utf-8')
        (self.root / 'zone.md').write_text('只处理本区。', encoding='utf-8')

    def tearDown(self):
        shutil.rmtree(self.root)

    def ready(self):
        scan(self.root)
        return scan(self.root)

    def test_three_independent_files_and_idempotent_redelivery(self):
        items = [material(), material('R1', kind='research', references=[dict(id='N1', version='v1')]),
                 material('R2', kind='research', references=[dict(id='N1', version='v1')])]
        paths = [publish(self.root, item) for item in items]
        self.assertEqual(3, len(list((self.root / 'inbox').glob('*.md'))))
        for item, path in zip(items, paths):
            self.assertEqual(path, publish(self.root, item))
            self.assertEqual(item['body'], read_material(path)['body'])
        self.assertEqual(3, len(self.ready()['incremental']))
        self.assertIsNone(scan(self.root)['job_id'])

    def test_collision_correction_different_reporting_and_partial_failure(self):
        publish(self.root, material())
        with self.assertRaises(ValueError):
            publish(self.root, material(body='不同正文'))
        with self.assertRaises(ValueError):
            publish(self.root, material('R1', kind='research', status='running'))
        publish(self.root, material(version='v2', body='更正正文'))
        publish(self.root, material('N2'))
        self.assertEqual(3, len(self.ready()['incremental']))

    def test_partial_stability_duplicate_and_output_not_scanned(self):
        path = publish(self.root, material())
        complete = path.read_text(encoding='utf-8')
        path.write_text(complete.replace('<!-- complete -->', ''), encoding='utf-8')
        self.assertEqual([], self.ready()['incremental'])
        path.write_text(complete, encoding='utf-8')
        self.assertEqual([], scan(self.root)['incremental'])
        result = scan(self.root)
        self.assertEqual(['N1@v1'], result['incremental'])
        shutil.copyfile(path, path.with_name('renamed.md'))
        (self.root / 'pages/fake.md').write_text(complete, encoding='utf-8')
        self.assertIsNone(self.ready()['job_id'])

    def test_wrong_zone_tool_and_malformed_do_not_block_market(self):
        publish(self.root, material('T1', kind='tool'))
        publish(self.root, material('X1', zone='tools'))
        publish(self.root, material())
        (self.root / 'inbox/bad.md').write_text('broken', encoding='utf-8')
        result = self.ready()
        self.assertEqual(['N1@v1'], result['incremental'])
        self.assertGreaterEqual(len(result['issues']), 3)
        job = json.loads(Path(result['job_path']).read_text(encoding='utf-8'))
        self.assertEqual(['N1@v1'], list(job['sources']))
        self.assertEqual(['skills/input.md'], list(job['skills']))

    def test_late_reference_requeues_dependent_only_once(self):
        publish(self.root, material('R1', kind='research', references=[dict(id='N1', version='v1')]))
        result = self.ready()
        self.assertEqual(['N1@v1'], result['missing_references']['R1@v1'])
        self.assertIsNone(scan(self.root)['job_id'])
        publish(self.root, material())
        result = self.ready()
        self.assertEqual(['N1@v1', 'R1@v1'], result['incremental'])
        self.assertEqual({}, result['missing_references'])
        self.assertIsNone(scan(self.root)['job_id'])

    def test_same_version_mutation_is_not_a_new_task(self):
        path = publish(self.root, material())
        self.ready()
        other = self.root / 'other'
        replacement = publish(other, material(body='被替换的同版正文'))
        path.write_bytes(replacement.read_bytes())
        result = self.ready()
        self.assertIsNone(result['job_id'])
        self.assertTrue(any(item['reason'] == 'version_collision' for item in result['issues']))

    def test_traversal_rejected_before_read(self):
        for relative in ['../outside.md', '/outside.md', 'C:/outside.md', 'pages/../outside.md']:
            with self.assertRaises(ValueError):
                safe_path(self.root, relative)
        config = json.loads((self.root / 'zone.json').read_text(encoding='utf-8'))
        config['pages'] = ['../outside.md']
        (self.root / 'zone.json').write_text(json.dumps(config), encoding='utf-8')
        with self.assertRaises(ValueError):
            scan(self.root)

    def test_non_object_metadata_and_bad_digest_are_isolated(self):
        publish(self.root, material())
        (self.root / 'inbox/scalar.md').write_text('<!-- market-source [] -->\nbody\n<!-- complete -->\n', encoding='utf-8')
        path = publish(self.root, material('N2'))
        path.write_text(path.read_text(encoding='utf-8').replace('合成正文。', '篡改正文。'), encoding='utf-8')
        result = self.ready()
        self.assertEqual(['N1@v1'], result['incremental'])
        self.assertTrue(any(item['reason'] == 'source_metadata_invalid' for item in result['issues']))
        self.assertTrue(any(item['reason'] == 'source_body_changed' for item in result['issues']))

    def test_reparse_ancestor_of_root_is_rejected_before_read(self):
        import delivery
        ancestor = self.root.parent
        original = delivery._reparse
        with patch('delivery._reparse', side_effect=lambda path: path == ancestor or original(path)):
            with self.assertRaisesRegex(ValueError, 'reparse_path_forbidden'):
                safe_path(self.root, 'zone.json')

    def test_zone_config_cannot_reclassify_input_as_pages_or_skills(self):
        path = publish(self.root, material())
        for field in ('pages', 'skills'):
            config = dict(zone='market', pages=['pages/asset.md'], skills=['skills/input.md'])
            config[field] = ['inbox/' + path.name]
            (self.root / 'zone.json').write_text(json.dumps(config), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'zone_path_whitelist_invalid'):
                scan(self.root)

    def test_source_fingerprint_and_body_use_one_snapshot(self):
        path = publish(self.root, material())
        scan(self.root)
        original = Path.read_text
        source_reads = []
        def read_once(target, *args, **kwargs):
            if target == path:
                source_reads.append(target)
            return original(target, *args, **kwargs)
        with patch.object(Path, 'read_text', new=read_once):
            result = scan(self.root)
        self.assertEqual(['N1@v1'], result['incremental'])
        self.assertEqual(1, len(source_reads))

    def test_rejected_source_logs_are_opaque_and_exception_text_is_not_copied(self):
        path = publish(self.root, material())
        marker = 'PRIVATE_MARKER_8F2'
        raw = path.read_text(encoding='utf-8').replace('2026-11-20T10:00:00+08:00', marker)
        path.unlink()
        (self.root / 'inbox' / (marker + '.md')).write_text(raw, encoding='utf-8')
        publish(self.root, material('WRONG', zone='tools', title=marker))
        result = self.ready()
        serialized = json.dumps(result)
        self.assertNotIn(marker, serialized)
        self.assertTrue(all(set(issue) == {'path_digest', 'reason'} for issue in result['issues']))

    def test_pending_job_recovered_after_restart_and_explicitly_completed(self):
        from maintenance import complete_job
        publish(self.root, material())
        first = self.ready()
        resumed = scan(self.root)
        self.assertIsNone(resumed['job_id'])
        self.assertEqual([first['job_id']], resumed['pending_jobs'])
        complete_job(self.root, first['job_id'], 'accepted')
        self.assertEqual([], scan(self.root)['pending_jobs'])
        with self.assertRaises(ValueError):
            complete_job(self.root, first['job_id'], 'running')
        with self.assertRaises(ValueError):
            complete_job(self.root, '../escape', 'accepted')
        record = json.loads((self.root / 'state/completed_jobs' / (first['job_id'] + '.json')).read_text(encoding='utf-8'))
        self.assertEqual('accepted', record['outcome'])

    def test_job_persisted_before_state_failure_is_recovered(self):
        import maintenance
        publish(self.root, material())
        scan(self.root)
        original = maintenance.atomic_json
        def fail_state(path, value):
            if path.name == 'scan.json':
                raise OSError('injected_state_failure')
            return original(path, value)
        with patch('maintenance.atomic_json', side_effect=fail_state):
            with self.assertRaises(OSError):
                scan(self.root)
        result = scan(self.root)
        self.assertEqual([result['job_id']], result['pending_jobs'])
        self.assertEqual(1, len(list((self.root / 'jobs').glob('*.json'))))

    def test_corrupt_completion_does_not_hide_pending_job(self):
        from maintenance import complete_job
        publish(self.root, material())
        first = self.ready()
        complete_job(self.root, first['job_id'], 'accepted')
        completion = self.root / 'state/completed_jobs' / (first['job_id'] + '.json')
        completion.write_text('corrupt', encoding='utf-8')
        self.assertEqual([first['job_id']], scan(self.root)['pending_jobs'])


if __name__ == '__main__':
    unittest.main()
