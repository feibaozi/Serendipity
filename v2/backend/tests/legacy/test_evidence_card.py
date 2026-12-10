"""Isolated §39 integration: real card, handoff panel and read-only SQLite reader."""
import sqlite3
from uuid import uuid4
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from app.research_lab.followup import decision_card as dc
from app.research_lab.followup import step_handoff as sh
from test_evidence_review import DOCS, E, F, packet


class CardIntegration(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = DOCS.parents[1] / '_tmp' / 'lab-lifecycle' / ('card-' + uuid4().hex)
        self.root.mkdir(parents=True)
        self.addCleanup(self.root.rmdir)
        self.db = self.root / 'metadata.sqlite'
        self.addCleanup(self.db.unlink, missing_ok=True)
        conn = sqlite3.connect(self.db)
        conn.execute('create table marker (id integer)')
        conn.close()
        self.original = self.db.read_bytes()

    def tearDown(self):
        self.assertEqual(self.db.read_bytes(), self.original)
        self.assertEqual(list(self.root.iterdir()), [self.db])

    def sources(self, version, question=None):
        original = version == 'original:h'
        h = dict(handoff_hash='h', original_question='原问题', provenance={'attempt_id': 'attempt'})
        context = dict(handoff_hash='h', review=None if original else dict(context_hash=version, question='同期观察'),
                       valid=True, supported=True)
        targets = [] if not question else [dict(current=True, target_hash='target', action_key='key',
                   receipt_hash='receipt', action_index=0, action=dict(kind='clarify', reason='需澄清',
                   decision_use='method', target_question=question))]
        s = dict(actions=[dict(action_key='key', question=question, kind='clarify', blockers=[],
                 recommendation='wait_for_user') for t in targets], input_hash='inputs:'+version,
                 decision_hash='suggestion', handoff_hash='h', context_hash=context['review'] and version,
                 decision='wait_for_user' if targets else 'stop_no_pending_actions',
                 round_stop_preview=not targets, research_problem_solved=False, unresolved_questions=[], budget={})
        for module, name, value in [(dc,'read_handoff',h),(dc.proposal_context,'status',context),
                (dc.action_history,'panel',dict(entries=[],targets=targets)),(dc.round_preview,'read_preview',s),
                (sh,'read_preview',s),(sh,'targets',targets),(sh.scope_review,'status',dict(review=None,valid=True)),
                (sh.scope_review,'gate',dict(can_handoff=True,blockers=[]))]:
            self.stack.enter_context(patch.object(module, name, return_value=value))

    def projection(self, v, entries, **extra):
        _, _, refs, rows = packet('p', v, entries)
        return dict(binding=dict(project='p', approval='a', attempt='attempt', version=v, input_hash='inputs:'+v),
                    references=refs, records=rows, **extra)

    def read(self, p):
        return dc.read_evidence_card(self.root, 'p', 'a', p)

    def test_question_changes(self):
        source = (DOCS / E).read_text(encoding='utf-8')
        q = '是否必须银行先动，还是观察同期此消彼长？'
        answer = '并不一定有明确的先后'
        self.assertIn(answer, source)
        v = 'original:h'
        self.sources(v, q)
        old = self.projection(v, {'question':('E:initial-review',q)}, target_hash='target')
        first = self.read(old)
        self.assertEqual(first['evidence_handoff_option'], dict(target_hash='target',
                         decision_hash=first['handoff_decision_hash']))
        self.assertNotEqual(first['handoff_decision_hash'], first['suggestion_hash'])
        self.sources('revised')
        stale = self.read(old)
        self.assertEqual(stale['evidence_assessment']['action'], 'review_inputs')
        self.assertIsNone(stale['evidence_handoff_option'])
        current = self.projection('revised', {'question':('E:initial-review',q),
                                  'confirmed_answer':('E:user',answer)})
        self.assertEqual(self.read(current)['evidence_assessment']['action'], 'review_method')
        self.assertIsNone(self.read(current)['evidence_handoff_option'])

    def test_insufficient_not_empty_todo(self):
        source = (DOCS / F).read_text(encoding='utf-8')
        for excerpt in ('不足 30 对','不足 6 个交易日','组成 21 对','覆盖 10 个有配对交易日'):
            self.assertIn(excerpt, source)
        self.sources('rev')
        p = self.projection('rev', {'minimum':('F:freeze',{'pairs':30,'days':6}),
                            'observed':('F:receipt',{'pairs':21,'days':10})}, required_units=('pairs','days'))
        card = self.read(p)
        self.assertEqual(self.read(p), card)
        self.assertEqual(card['decision'], 'stop_no_pending_actions')
        a = card['evidence_assessment']
        self.assertEqual(a['action'], 'stop_insufficient_sample')
        self.assertEqual(a['reason']['pairs'], dict(minimum=30,observed=21,passed=False))
        self.assertEqual(a['reason']['days'], dict(minimum=6,observed=10,passed=True))
        self.assertFalse(a['question_resolved'] or card['authorized_to_execute'])
        self.assertIsNone(card['evidence_handoff_option'])
