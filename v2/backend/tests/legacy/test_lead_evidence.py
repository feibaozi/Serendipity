import json
import unittest
from pathlib import Path

from app.research_lab.lead_evidence import review, sources


class LeadEvidenceTest(unittest.TestCase):
    def setUp(self):
        audits = Path(__file__).resolve().parents[2] / 'docs/audits'
        def load(name):
            return json.loads((audits / ('2026-11-19-research-lab-' + name + '.json')).read_text('utf8'))
        self.r = load('28122-action-recorded')['record']
        self.e = load('28118-evidence-review')
        catalog = sources(self.r, self.e)
        self.version = catalog['version']
        self.ref = 'result.json#/groups'
        self.row = dict(finding='事件/对照数量分别为6/212、8/210、4/214', open_question='',
                        citations={self.ref:catalog['refs'][self.ref]['binding']})

    def project(self, *rows):
        return review(self.r, self.e, version=self.version, rows=rows)

    def test_partial_does_not_close_whole_question(self):
        question = '逐日来源覆盖、停复牌处理和事件时间重叠是否影响解释'
        result = self.project(self.row, dict(self.row, open_question=question),
                              dict(finding='', citations={}, open_question='历史可得性仍未知'))
        self.assertEqual([r['coverage'] for r in result['items']], ['supported','partial','unresolved'])
        self.assertEqual((result['action_status'], result['question_resolution']),
                         ('completed', 'insufficient_evidence'))
        self.assertEqual(result['remaining_question'], self.r['remaining_question'])

    def test_other_allowed_ref_is_not_interchangeable(self):
        for ref in ['result.json#/interval_pct', 'result.json#/missing']:
            with self.assertRaisesRegex(ValueError, 'citation'):
                self.project(dict(self.row, citations={ref:self.row['citations'][self.ref]}))

    def test_stale_result_and_foreign_review(self):
        self.e['existing_result']['groups'] = []
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.project(self.row)
        self.e['parent_request_hash'] = 'different'
        with self.assertRaisesRegex(ValueError, 'match'):
            self.project(self.row)
