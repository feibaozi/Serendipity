import unittest

from app.research_lab.planning import seal
from app.research_lab.team_review import review_actions, summary_binding


class Owners(unittest.TestCase):
    def setUp(self):
        self.q = 'Which queue recovered?'
        d = dict(outcome='unresolved',reason='coverage unknown',refs=['inventory'],contribution='check source')
        self.r = dict(state='reviewed',project='queue',question_version=seal(self.q),binding='round',
                      dispositions={'method':d,'data':d},lead=dict(next_step='ask',open_question='Check coverage'))
        self.b = summary_binding(self.r)

    def project(self, roles=(), rows=()):
        return review_actions(self.r,self.q,binding=self.b,verify_roles=roles,interpretations=rows)

    def test_internal_request_is_not_user_question(self):
        self.assertTrue(self.project()['unattributed_ask'])
        out = self.project(['method','data'])
        self.assertEqual([x['owner'] for x in out['internal_checks']],['method','data'])
        self.assertEqual(out['user_questions'],[])
        self.assertEqual(out['original_open_question'],'Check coverage')

    def test_only_explicit_choice_can_be_asked(self):
        row = dict(aspect='reference',quote='recovered',readings=['at opening','at prior peak'],
                   reason='only one baseline requested',treatment='ask_user',question='Which baseline?')
        self.assertEqual(self.project(['data'],[row])['user_questions'],['Which baseline?'])
        for treatment in ('report_separately','defer'):
            result=self.project(rows=[dict(row,treatment=treatment,question=None)])
            self.assertEqual(result['user_questions'],[])
            self.assertEqual(result['interpretations'][0]['readings'],row['readings'])
        for bad in (dict(row,quote='absent'),dict(row,question=None),dict(row,readings=['same','same'])):
            with self.assertRaises(ValueError): self.project(rows=[bad])

    def test_changed_summary_is_not_reused(self):
        self.r['lead']['open_question']='different'
        with self.assertRaises(ValueError): self.project()
