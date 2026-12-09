import json
import unittest
from pathlib import Path

from app.research_lab.lead_draft import prepare


ARCHIVE = Path(__file__).resolve().parents[2] / 'docs/audits/2026-11-18-research-lab-description-live'


def saved(name):
    return tuple(json.loads((ARCHIVE / f'{name}-{suffix}.json').read_text(encoding='utf8'))
                 for suffix in ('packet', 'result', 'attempt'))


class LeadDraftTests(unittest.TestCase):
    def test_no_reasking_or_silent_confirmation(self):
        data = saved('D01')
        base = prepare(*data)
        self.assertEqual(base['lead_candidates'],[])
        self.assertTrue(base['program_checks'])
        self.assertIn('minimum_delivery',base['unresolved_roles'])
        source = next(q for q in base['source_quotes'] if '分位数' in q['quote'])
        evidence = dict(turn_id=source['turn_id'],quote=source['quote'])
        reviewed = prepare(*data,edits=dict(revision=base['revision'],details=dict(
            minimum_delivery=[dict(origin='user_explicit',value=evidence['quote'],evidence=[evidence])],
            observation_unit=[dict(origin='suggested',value='股票日',rationale='分股汇总的底层观察')])) )
        self.assertNotIn('minimum_delivery',reviewed['unresolved_roles'])
        self.assertEqual(reviewed['draft']['scope']['observation_unit'][0]['origin'],'suggested')
        self.assertIsNone(reviewed['draft']['clarification'])

    def test_material_choice_expires_after_reply(self):
        data = saved('D02')
        first = prepare(*data)
        [candidate] = first['lead_candidates']
        self.assertEqual(candidate['target'],'metric')
        self.assertIsNone(first['draft']['clarification'])
        edits = dict(revision=first['revision'], ambiguities=[dict(
            target='minimum_delivery', impact='minimum_delivery', question=candidate['question'],
            alternative='以历史中位数而非均值为基准', difference='改变每个量比读数及分布')])
        reviewed = prepare(*data, edits=edits)
        self.assertEqual(reviewed['draft']['clarification']['question'],candidate['question'])
        after = saved('D02-F')
        with self.assertRaisesRegex(ValueError,'belong'):
            prepare(after[0],data[1],after[2])
        with self.assertRaisesRegex(ValueError,'current response'):
            prepare(*after,edits=edits)
        fresh = prepare(*after)
        self.assertEqual(fresh['lead_candidates'],[])
        self.assertIsNone(fresh['draft']['clarification'])
        self.assertTrue(any(e['turn_id']=='t1' and e['source']=='metric' for e in fresh['source_quotes']))
