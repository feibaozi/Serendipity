import json
import unittest
from pathlib import Path

from app.research_lab.confirmed_scope_round import first_round


class ConfirmedRoundTests(unittest.TestCase):
    def setUp(self):
        audits = Path(__file__).resolve().parents[2] / 'docs/audits'
        def saved(name):
            return json.loads((audits / f'{name}.json').read_text('utf8'))
        self.q = saved('2026-11-18-research-lab-28116-confirmed')
        self.r = saved('2026-11-19-research-lab-28122-action-recorded')['record']
        self.e = saved('2026-11-19-research-lab-28118-evidence-review')
        self.options = dict(context_hash=self.q['context_hash'], record_hash=self.r['record_hash'],
            reading_unit='每只股票的事件组与对照组汇总', selections={
                '已有汇总能描述什么':dict(delivery_quote='分股样本数与收益汇总',
                    finding='事件/对照数量分别为6/212、8/210、4/214，已有均值及分位数', open_question='',
                    refs=['result.json#/groups']),
                '仍不能判断什么':dict(delivery_quote='判断下一步应优先复核哪些覆盖或差异线索',
                    finding='', open_question=self.r['remaining_question'], refs=[])})

    def test_first_round(self):
        out = first_round(self.q,self.r,self.e,**self.options)
        for draft in out['drafts'].values():
            self.assertEqual(draft['original_text'],self.q['confirmation']['review']['question'])
            self.assertIsNone(draft['scope']['background_window'][0]['value'])
            self.assertIsNone(draft['scope']['result_window'][0]['value'])
        decision = out['decision']
        read, pending = decision['branches'].values()
        self.assertEqual(read['suggestion']['action'],'read_existing')
        self.assertEqual(read['claim']['refs'],['result.json#/groups'])
        self.assertEqual(pending['suggestion']['reason'],'method_not_reviewed')
        self.assertEqual(decision['remaining_question'],self.r['remaining_question'])
        self.assertFalse(decision['authorized_to_execute'])

    def test_old_question_and_changed_text_rejected(self):
        self.options['selections']['已有汇总能描述什么']['delivery_quote'] = self.q['confirmation']['review']['original_question']
        with self.assertRaisesRegex(ValueError,'outside'):
            first_round(self.q,self.r,self.e,**self.options)
        self.q['confirmation']['review']['question'] += '?'
        with self.assertRaisesRegex(ValueError,'changed'):
            first_round(self.q,self.r,self.e,**self.options)
