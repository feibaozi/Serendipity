"""Fixed decision probes test transaction/adoption mechanics, not model judgment."""
import copy
import hashlib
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
os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from scripts.obsidian_market.review import stage, accept


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


class AdoptionConcurrencyTests(unittest.TestCase):
    def setUp(self):
        self.root = PROJECT / '_tmp/obsidian-market-zone/20261129-concurrent/tests' / uuid.uuid4().hex[:8]
        for name in ('pages', 'skills', 'inbox', 'jobs'):
            (self.root / name).mkdir(parents=True, exist_ok=True)
        content = '# synthetic\n<!-- maintained:start -->old<!-- maintained:end -->\nhandwritten\n'
        self.files = {'zone.json': json.dumps({'zone': 'market', 'pages': ['pages/a.md'], 'skills': ['skills/input.md']}),
                      'zone.md': 'market only', 'skills/input.md': 'synthetic skill', 'pages/a.md': content,
                      'inbox/N--v1.md': 'synthetic input'}
        for path, text in self.files.items():
            (self.root / path).write_text(text, encoding='utf-8')
        job = {'job_id': 'j1', 'pages': {'pages/a.md': content},
               'sources': {'N@v1': {'id': 'N', 'version': 'v1', 'path': 'inbox/N--v1.md', 'file_sha256': digest('synthetic input')}},
               'hashes': {path: digest(text) for path, text in self.files.items()}}
        (self.root / 'jobs/j1.json').write_text(json.dumps(job), encoding='utf-8')
        self.decision = {'job_id': 'j1', 'patches': [{'path': 'pages/a.md', 'before': 'old', 'after': 'new',
                            'reason': 'synthetic independent decision', 'sources': ['N@v1'], 'fulltext_required': False}],
                         'no_change': [], 'retention': []}
        self.children = []

    def tearDown(self):
        for child in self.children:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)
        self.assertTrue(self.root.resolve().is_relative_to((PROJECT / '_tmp/obsidian-market-zone/20261129-concurrent/tests').resolve()))
        shutil.rmtree(self.root)

    def concurrent_accept(self, proposal_ids):
        body = """import json,sys,time
from pathlib import Path
from scripts.obsidian_market.review import accept
r=Path(sys.argv[1]); key=sys.argv[2]; p=sys.argv[3]
(r/('ready-'+key)).write_text('ready')
while not (r/'go').exists():time.sleep(.01)
try: result={'ok':True,'result':accept(r,p,['pages/a.md'])}
except ValueError as error: result={'ok':False,'error':str(error)}
(r/('result-'+key+'.json')).write_text(json.dumps(result))
"""
        for number, proposal_id in enumerate(proposal_ids):
            child = subprocess.Popen([sys.executable, '-c', body, str(self.root), str(number), proposal_id], cwd=PROJECT,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.children.append(child)
        end = time.monotonic() + 5
        while time.monotonic() < end and len(list(self.root.glob('ready-*'))) < 2:
            time.sleep(.01)
        self.assertEqual(2, len(list(self.root.glob('ready-*'))))
        (self.root / 'go').write_text('go')
        for child in self.children:
            stdout, stderr = child.communicate(timeout=5)
            self.assertEqual(0, child.returncode, stdout + stderr)
        return [json.loads((self.root / f'result-{n}.json').read_text()) for n in range(2)]

    def test_same_proposal_concurrent_accept_has_one_immutable_adoption(self):
        proposal = stage(self.root, self.decision)
        result = self.concurrent_accept([proposal['proposal_id']] * 2)
        self.assertTrue(all(item['ok'] and item['result']['status'] == 'accepted' for item in result))
        records = list((self.root / 'state/adoptions').glob('*.json'))
        self.assertEqual(1, len(records))
        adoption = json.loads(records[0].read_text())
        self.assertEqual(proposal['proposal_id'], adoption['proposal_id'])
        page = self.root / 'pages/a.md'
        before = page.stat().st_mtime_ns
        adoption_before = records[0].read_bytes()
        accept(self.root, proposal['proposal_id'], ['pages/a.md'])
        self.assertEqual(before, page.stat().st_mtime_ns)
        self.assertEqual(adoption_before, records[0].read_bytes())

    def test_different_proposals_same_job_only_one_can_adopt(self):
        first = stage(self.root, self.decision)
        other = copy.deepcopy(self.decision)
        other['patches'][0]['after'] = 'different'
        second = stage(self.root, other)
        result = self.concurrent_accept([first['proposal_id'], second['proposal_id']])
        self.assertEqual(1, sum(item['ok'] for item in result))
        self.assertIn('job_adoption_conflict', [item.get('error') for item in result])
        chosen = next(item['result']['proposal_id'] for item in result if item['ok'])
        self.assertEqual(chosen, json.loads((self.root / 'state/adoptions/j1.json').read_text())['proposal_id'])

    def test_partial_adoption_already_excludes_alternate_proposal(self):
        first = stage(self.root, self.decision)
        other = copy.deepcopy(self.decision)
        other['patches'][0]['after'] = 'alternate'
        second = stage(self.root, other)
        result = accept(self.root, first['proposal_id'], ['pages/a.md'], interrupt_after=1)
        self.assertEqual('interrupted', result['status'])
        with self.assertRaisesRegex(ValueError, 'job_adoption_conflict'):
            accept(self.root, second['proposal_id'], ['pages/a.md'])

    def test_alternate_reject_cannot_terminate_partially_adopted_job(self):
        from scripts.obsidian_market.review import reject
        first = stage(self.root, self.decision)
        other = copy.deepcopy(self.decision)
        other['patches'][0]['after'] = 'alternate'
        second = stage(self.root, other)
        accept(self.root, first['proposal_id'], ['pages/a.md'], interrupt_after=1)
        with self.assertRaisesRegex(ValueError, 'job_adoption_conflict'):
            reject(self.root, second['proposal_id'], 'not selected')
        self.assertFalse((self.root / 'state/completed_jobs/j1.json').exists())

    def test_completed_job_cannot_stage_new_proposal(self):
        first = stage(self.root, self.decision)
        accept(self.root, first['proposal_id'], ['pages/a.md'])
        other = copy.deepcopy(self.decision)
        other['patches'][0]['before'] = 'new'
        other['patches'][0]['after'] = 'overwrite'
        job = json.loads((self.root / 'jobs/j1.json').read_text())
        current = (self.root / 'pages/a.md').read_text()
        job['pages']['pages/a.md'] = current
        job['hashes']['pages/a.md'] = digest(current)
        (self.root / 'jobs/j1.json').write_text(json.dumps(job))
        with self.assertRaisesRegex(ValueError, 'job_already_completed'):
            stage(self.root, other)


if __name__ == '__main__':
    unittest.main(verbosity=2)
