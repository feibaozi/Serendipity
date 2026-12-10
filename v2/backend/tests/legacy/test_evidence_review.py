import unittest
from pathlib import Path

from app.research_lab.followup.evidence_review import review


DOCS = Path(__file__).resolve().parents[2] / 'docs'
E = '2026-11-20-bank-tech-research-case.md'
F = '2026-11-21-research-cases-bcdf.md'


def packet(project, version, entries):
    refs = {role: ref for role, (ref, _) in entries.items()}
    rows = {role: dict(project=project, version=version, ref=ref, value=value)
            for role, (ref, value) in entries.items()}
    return project, version, refs, rows


class ReviewTests(unittest.TestCase):
    def test_clarification_then_method_review(self):
        source = (DOCS / E).read_text(encoding='utf-8')
        self.assertIn('为什么你的标准只触发了7次', source)
        question = ('E:initial-review', '是否必须银行先动，还是观察同期此消彼长？')
        before = packet('topic1', 'original', {'question': question})
        self.assertEqual(review(*before)['action'], 'ask_user')
        answer = '并不一定有明确的先后'
        self.assertIn(answer, source)
        after = packet('topic1', 'revised', {'question': question, 'confirmed_answer': ('E:user', answer)})
        res = review(*after)
        self.assertEqual(res['action'], 'review_method')
        self.assertEqual(res['reason']['confirmed_answer'], answer)
        self.assertFalse(res['authorized_to_execute'])

    def test_gate_from_receipts(self):
        source = (DOCS / F).read_text(encoding='utf-8')
        for excerpt in ('不足 30 对', '不足 6 个交易日', '组成 21 对', '覆盖 10 个有配对交易日'):
            self.assertIn(excerpt, source)
        args = packet('topic2', 'frozen', {'minimum': ('F:freeze', {'pairs': 30, 'days': 6}),
                      'observed': ('F:receipt', {'pairs': 21, 'days': 10})})
        res = review(*args, required_units=('pairs', 'days'))
        self.assertEqual(res['action'], 'stop_insufficient_sample')
        self.assertFalse(res['reason']['pairs']['passed'])
        self.assertTrue(res['reason']['days']['passed'])
        self.assertFalse(res['question_resolved'])
        self.assertFalse(res['authorized_to_execute'])

    def test_block_bad_inputs(self):
        for key, value in [('project', 'other'), ('version', 'old'), ('ref', 'wrong'),
                           ('value', None), ('value', {}), ('value', {'days': None})]:
            with self.subTest(key=key, value=value):
                args = packet('p', 'v2', {'minimum': ('policy', {'days': 2}),
                              'observed': ('receipt', {'days': 2})})
                args[-1]['observed'][key] = value
                self.assertEqual(review(*args, required_units=('days',))['action'], 'review_inputs')

    def test_required_units_independent_of_receipt(self):
        args = packet('p', 'v', {'minimum': ('policy', {'days': 6}),
                      'observed': ('receipt', {'days': 10})})
        self.assertEqual(review(*args, required_units=('pairs', 'days'))['action'], 'review_inputs')
        self.assertEqual(review(*args, required_units=('days',))['action'], 'review_method')
        args[-1]['observed'] = None
        self.assertEqual(review(*args, required_units=('days',))['action'], 'review_inputs')
