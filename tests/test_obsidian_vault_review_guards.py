"""Regression cases for review identity and property enforcement."""
import copy
import unittest
from tests import test_obsidian_vault as fixtures
from scripts.obsidian_market import vault


class ReviewGuardTests(unittest.TestCase):
    setUp = fixtures.VaultTests.setUp
    tearDown = fixtures.VaultTests.tearDown
    decision = fixtures.VaultTests.decision

    def test_modified_orphan_cannot_resume_write(self):
        vault.publish(self.root, self.material)
        decision = self.decision(vault.begin(self.root), [self.chain])
        result = vault.decide(self.root, decision)
        proposal = vault.load(self.root, result['proposal'])
        proposal['operations'][0]['path'] = 'README.md'
        vault.atomic_json(vault.safe_path(self.root, result['proposal']), proposal)
        vault.safe_path(self.root, 'state/vault-items/' + decision['item_id'] + '.json').unlink()
        with self.assertRaisesRegex(ValueError, 'proposal_operations_changed'):
            vault.decide(self.root, decision)
    def test_non_boolean_protection_rejected(self):
        for value in ['"true"', '1', 'null', '[]']:
            with self.assertRaisesRegex(ValueError, 'review_property_invalid'):
                vault.protected('---\n更新需审核: ' + value + '\n---\ntext')

    def test_modified_operations_rejected(self):
        vault.publish(self.root, self.material)
        result = vault.decide(self.root, self.decision(vault.begin(self.root), [self.chain]))
        proposal = vault.load(self.root, result['proposal'])
        for mutation in ['path', 'after']:
            changed = copy.deepcopy(proposal)
            changed['operations'][0][mutation] = 'README.md' if mutation == 'path' else 'forged body'
            vault.atomic_json(vault.safe_path(self.root, result['proposal']), changed)
            with self.assertRaisesRegex(ValueError, 'proposal_operations_changed'):
                vault.review(self.root, result['proposal'], 'accept')
        self.assertIn('旧判断', vault.read(self.root, self.chain))

    def test_old_review_cannot_overwrite_refreshed_result(self):
        vault.publish(self.root, self.material)
        batch = vault.begin(self.root)
        decision = self.decision(batch, [self.chain])
        old = vault.decide(self.root, decision)
        vault.write(self.root, self.chain, vault.read(self.root, self.chain) + '手写\n')
        vault.review(self.root, old['proposal'], 'accept')
        fresh = {**decision, 'replaces_proposal': old['proposal']}
        result = vault.decide(self.root, fresh)
        with self.assertRaisesRegex(ValueError, 'proposal_superseded'):
            vault.review(self.root, old['proposal'], 'accept')
        self.assertEqual(vault.inspect(self.root, batch['batch_id'])['results'][decision['item_id']], result)
