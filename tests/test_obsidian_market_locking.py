"""Native process probes for the isolated zone transaction lock."""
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


class ZoneLockTests(unittest.TestCase):
    def setUp(self):
        self.root = PROJECT / '_tmp/obsidian-market-zone/20261129-concurrent/tests' / uuid.uuid4().hex[:8]
        self.root.mkdir(parents=True)
        self.children = []

    def tearDown(self):
        for child in self.children:
            if child.poll() is None:
                child.kill()
            child.communicate(timeout=5)
        self.assertTrue(self.root.resolve().is_relative_to((PROJECT / '_tmp/obsidian-market-zone/20261129-concurrent/tests').resolve()))
        shutil.rmtree(self.root)

    def launch(self, body, *arguments):
        child = subprocess.Popen([sys.executable, '-c', body, str(self.root), *arguments], cwd=PROJECT,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.children.append(child)
        return child

    def until(self, predicate, seconds=5):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if predicate():
                return
            time.sleep(.02)
        self.fail('native process checkpoint not reached')

    def test_nested_zone_transactions_are_reentrant_and_bad_names_block(self):
        from scripts.obsidian_market.locking import zone_lock, serialized
        @serialized
        def inner(root):
            with zone_lock(root):
                return 7
        with zone_lock(self.root):
            self.assertEqual(7, inner(self.root))
            with zone_lock(self.root, name='lifecycle'):
                pass
        for name in ('../escape', '/outside', 'C:/outside', ''):
            with self.assertRaises(ValueError):
                with zone_lock(self.root, name=name):
                    self.fail('invalid lock entered')

    def test_second_process_waits_and_dead_holder_releases_os_lock(self):
        holder = self.launch("from pathlib import Path\nimport sys,time\nfrom scripts.obsidian_market.locking import zone_lock\nr=Path(sys.argv[1])\nwith zone_lock(r):\n (r/'held').write_text('held')\n time.sleep(30)\n")
        self.until(lambda: (self.root / 'held').exists() or holder.poll() is not None)
        self.assertIsNone(holder.poll(), holder.communicate() if holder.poll() is not None else '')
        waiter = self.launch("from pathlib import Path\nimport sys\nfrom scripts.obsidian_market.locking import zone_lock\nr=Path(sys.argv[1])\n(r/'waiting').write_text('waiting')\nwith zone_lock(r):\n (r/'entered').write_text('entered')\n")
        self.until(lambda: (self.root / 'waiting').exists())
        time.sleep(.15)
        self.assertFalse((self.root / 'entered').exists())
        # A lifecycle notification must still be writable while zone is held.
        from scripts.obsidian_market.locking import zone_lock
        with zone_lock(self.root, name='lifecycle'):
            (self.root / 'revoked').write_text('revoked')
        holder.kill()
        holder.wait(timeout=5)
        stdout, stderr = waiter.communicate(timeout=5)
        self.assertEqual(0, waiter.returncode, stdout + stderr)
        self.assertTrue((self.root / 'entered').exists())

    def test_equivalent_root_paths_share_one_reentrant_registry(self):
        (self.root / 'child').mkdir()
        child = self.launch("from pathlib import Path\nimport sys\nfrom scripts.obsidian_market.locking import zone_lock\nr=Path(sys.argv[1])\nwith zone_lock(r):\n with zone_lock(r/'child'/'..'):\n  (r/'alias-entered').write_text('ok')\n")
        try:
            stdout, stderr = child.communicate(timeout=1)
        except subprocess.TimeoutExpired:
            self.fail('equivalent roots deadlocked in the same thread')
        self.assertEqual(0, child.returncode, stdout + stderr)
        self.assertTrue((self.root / 'alias-entered').exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
