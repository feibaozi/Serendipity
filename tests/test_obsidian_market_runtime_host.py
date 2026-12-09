"""Native host lifetime mechanics only; no autonomous semantic claims."""
import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import unittest
from uuid import uuid4

sys.dont_write_bytecode = True
os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding='utf-8')


class RuntimeHostTests(unittest.TestCase):
    def setUp(self):
        self.task = PROJECT / '_tmp/obsidian-market-zone/20261129-host-restart/tests' / uuid4().hex[:8]
        self.root = self.task / 'run'
        write(self.root / 'jobs/pending.json', {'job_id': 'pending'})
        write(self.root / 'runtime/approvals/p1.json', {'proposal_id': 'p1', 'proposal_sha256': '0' * 64,
                                                     'selection': [], 'approved_by': 'isolated_operator'})
        self.approval = (self.root / 'runtime/approvals/p1.json').read_bytes()
        self.job = (self.root / 'jobs/pending.json').read_bytes()
        self.module = importlib.import_module('scripts.obsidian_market.runtime_host')
        self.children = []

    def tearDown(self):
        for child in getattr(self, 'children', []):
            if child.poll() is None:
                child.kill()
            child.communicate(timeout=5)
        if self.task.exists():
            shutil.rmtree(self.task)

    def launch(self, script=None):
        command = ([sys.executable, '-m', 'scripts.obsidian_market.runtime_host', str(self.root),
                    '--max-seconds', '15', '--poll-interval', '.02'] if script is None
                   else [sys.executable, str(script), str(self.root)])
        child = subprocess.Popen(command, cwd=PROJECT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 text=True, encoding='utf-8')
        self.children.append(child)
        return child

    def wait_epoch(self, epoch, timeout=6):
        deadline = time.monotonic() + timeout
        path = self.root / 'host-runtime/current.json'
        while time.monotonic() < deadline:
            if path.exists():
                current = load(path)
                if current['epoch'] == epoch and current['status'] == 'running':
                    return current
            time.sleep(.02)
        self.fail('expected host epoch did not become running')

    def stop(self, child, epoch):
        from scripts.obsidian_market.delivery import atomic_json
        atomic_json(self.root / 'host-runtime/stop.json', {'epoch': epoch})
        out, err = child.communicate(timeout=5)
        self.assertEqual(0, child.returncode, out + err)
        return load(self.root / 'host-runtime/current.json')

    def test_hard_kill_restart_retires_old_cohort_preserves_pending_and_approval(self):
        first = self.launch()
        old = self.wait_epoch(1)
        first.kill()
        first.communicate(timeout=5)
        self.assertEqual('live', load(self.root / 'state/agents/host_epoch1_a.json')['status'])
        second = self.launch()
        new = self.wait_epoch(2)
        self.assertNotEqual(old['pid'], new['pid'])
        self.assertEqual(['pending'], new['pending_jobs'])
        self.assertEqual(hashlib.sha256(self.approval).hexdigest(), new['approval_hashes']['runtime/approvals/p1.json'])
        self.assertEqual(set(old['owners']), set(new['recovered_owners']))
        for owner in old['owners']:
            self.assertEqual('stopped', load(self.root / 'state/agents' / (owner + '.json'))['status'])
        self.assertEqual(self.approval, (self.root / 'runtime/approvals/p1.json').read_bytes())
        self.assertEqual(self.job, (self.root / 'jobs/pending.json').read_bytes())
        self.stop(second, 2)

    def test_second_host_cannot_reconcile_or_advance_epoch_while_first_holds_lease(self):
        first = self.launch()
        old = self.wait_epoch(1)
        second = self.launch()
        time.sleep(.45)
        self.assertIsNone(second.poll())
        self.assertEqual(1, load(self.root / 'state/runtime-host/epoch.json')['epoch'])
        self.assertEqual(old['pid'], load(self.root / 'host-runtime/current.json')['pid'])
        self.assertTrue(all(load(self.root / 'state/agents' / (o + '.json'))['status'] == 'live' for o in old['owners']))
        first.kill()
        first.communicate(timeout=5)
        self.wait_epoch(2)
        self.stop(second, 2)

    def test_boot_crash_after_one_registration_does_not_reuse_epoch_or_identity(self):
        script = self.task / 'crash.py'
        script.write_text("import os,sys\nfrom pathlib import Path\nsys.path.insert(0," + repr(str(PROJECT)) + ")\n"
                          "from scripts.obsidian_market import runtime_host as h\noriginal=h.register_agent\n"
                          "def fail(root, owner):\n original(root,owner)\n os._exit(87)\n"
                          "h.register_agent=fail\nh.run_host(Path(sys.argv[1]),15,.02)\n", encoding='utf-8')
        first = self.launch(script)
        out, err = first.communicate(timeout=6)
        self.assertEqual(87, first.returncode, out + err)
        self.assertTrue((self.root / 'state/runtime-host/boots/1.json').exists())
        self.assertTrue((self.root / 'state/agents/host_epoch1_a.json').exists())
        self.assertFalse((self.root / 'state/agents/host_epoch1_b.json').exists())
        second = self.launch()
        current = self.wait_epoch(2)
        self.assertEqual(['host_epoch2_a', 'host_epoch2_b'], current['owners'])
        self.assertEqual('stopped', load(self.root / 'state/agents/host_epoch1_a.json')['status'])
        self.assertEqual(2, load(self.root / 'state/runtime-host/epoch.json')['epoch'])
        self.stop(second, 2)

    def test_normal_stop_closes_cohort_and_next_host_gets_new_lifetime(self):
        first = self.launch()
        current = self.wait_epoch(1)
        from scripts.obsidian_market.maintenance import complete_job
        complete_job(self.root, 'pending', 'rejected')
        final = self.stop(first, 1)
        self.assertEqual('finished', final['status'])
        self.assertEqual([], final['pending_jobs'])
        for owner in current['owners']:
            self.assertEqual('stopped', load(self.root / 'state/agents' / (owner + '.json'))['status'])
        second = self.launch()
        second_state = self.wait_epoch(2)
        self.assertEqual([], second_state['recovered_owners'])
        self.stop(second, 2)

    def test_approval_symlink_is_blocked_before_read_and_no_private_marker_logged(self):
        target = self.task / 'outside.json'
        target.write_text('{"private":"SYNTHETIC_PRIVATE_MARKER"}', encoding='utf-8')
        (self.root / 'runtime/approvals/p1.json').unlink()
        (self.root / 'runtime/approvals/p1.json').symlink_to(target)
        with self.assertRaises(ValueError):
            self.module.run_host(self.root, .2, .01)
        all_logs = ''.join(p.read_text(encoding='utf-8') for p in (self.root / 'host-runtime').rglob('*.json'))
        self.assertNotIn('SYNTHETIC_PRIVATE_MARKER', all_logs)


if __name__ == '__main__':
    unittest.main(verbosity=2)
