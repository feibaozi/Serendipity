import json
import unittest
from pathlib import Path

from app.research_lab.lead_evidence import sources
from app.research_lab.lead_round import branch_binding, decide


class RoundTests(unittest.TestCase):
    def setUp(self):
        audits = Path(__file__).resolve().parents[2] / 'docs/audits'
        def load(name):
            return json.loads((audits / ('2026-11-19-research-lab-' + name + '.json')).read_text('utf8'))
        self.record = load('28122-action-recorded')['record']
        self.evidence = load('28118-evidence-review')

    def branch_fixture(self, question=None):
        cat = sources(self.record, self.evidence)
        branches = {}
        for key, field, finding in [('counts','groups','已有均值及分位数'),
                                    ('interval','interval_pct','区间约[-2.3592,1.9745]个百分点')]:
            ref = 'result.json#/' + field
            draft = dict(original_text='复核现有汇总', definitions={}, clarification=question if key=='counts' else None,
                         scope={'minimum_delivery':[dict(value=None if key=='counts' and question else finding,
                                                         origin='unresolved' if key=='counts' and question else 'user_explicit')]})
            row = dict(finding=finding, open_question='', citations={ref:cat['refs'][ref]['binding']})
            w = dict(draft=draft)
            branches[key] = dict(worksheet=w, version=cat['version'], row=row,
                                 binding=branch_binding(key,w,cat['version'],row))
        return branches

    def run_round(self, question=None, previous=None):
        return decide(self.record, self.evidence, self.branch_fixture(question), previous=previous)

    def test_clarification_then_quiet_stop(self):
        first = self.run_round({'question':'要看哪种汇总？'})
        self.assertEqual(first['branches']['counts']['suggestion']['action'], 'ask_user')
        unchanged = self.run_round({'question':'要看哪种汇总？'}, first)
        self.assertTrue(unchanged['can_stop_this_round'])
        self.assertIsNone(unchanged['branches']['counts']['suggestion'])
        second = self.run_round(previous=first)
        self.assertEqual(second['branches']['counts']['suggestion']['action'], 'read_existing')
        self.assertFalse(second['branches']['interval']['reviewed_again'])
        third = self.run_round(previous=second)
        self.assertTrue(third['can_stop_this_round'])
        self.assertEqual(third['remaining_question'], self.record['remaining_question'])
        self.assertFalse(third['authorized_to_execute'])

    def test_changed_cited_value_only_and_no_repeat_question(self):
        q = {'question':'要看哪种汇总？'}
        first = self.run_round(q)
        # Isolated next receipt, not a correction to any official artifact.
        self.evidence['existing_result']['groups'][0]['n'] += 1
        second = self.run_round(q, first)
        self.assertTrue(second['branches']['counts']['reviewed_again'])
        self.assertIsNone(second['branches']['counts']['suggestion'])
        self.assertFalse(second['branches']['interval']['reviewed_again'])
