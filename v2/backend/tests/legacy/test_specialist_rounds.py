import sqlite3
import unittest

from test_lead_round import RoundTests as _Fixture
from app.research_lab import specialist_rounds as rounds
from app.research_lab.planning import seal
from app.research_lab.specialist_advice import prepare
from app.research_lab.specialist_skills import prepare_skill_messages


class HistoryTests(unittest.TestCase):
    def test_review_is_append_only_and_not_authority(self):
        fixture = _Fixture()
        fixture.setUp()
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        rounds.initialize(db)
        branches = fixture.branch_fixture({'question':'要看哪种汇总？'})
        subject = [fixture.record[k] for k in ('project_id','approval_id','action_key')]
        b = branches['counts']
        task = rounds.branch_task(fixture.record,fixture.evidence,'counts',b)
        self.assertIn('result.json#/groups',task['materials'])
        self.assertNotIn('result.json#/interval_pct',task['materials'])
        packet = prepare('clarification',task)
        req = prepare_skill_messages(packet,['K1'])
        note = dict(branch='counts',packet=packet,skills=['K1'],request_binding=req['binding'],
                    sent_messages=req['messages'],raw=dict(refs=['review.finding'],reason='无歧义',ambiguity=None),
                    verdict='rejected',reason='仍有两种不同交付')
        def write(parent, notes):
            return rounds.record(db, fixture.record, fixture.evidence, branches,
                                 parent=parent,assignments=notes)
        forged = prepare('clarification',dict(task,materials=dict(task['materials'],other='无来源')))
        forged_req = prepare_skill_messages(forged,['K1'])
        with self.assertRaises(ValueError):
            write(None,[dict(note,packet=forged,sent_messages=forged_req['messages'],
                             request_binding=forged_req['binding'])])
        first = write(None,[note])
        self.assertEqual(first['decision']['branches']['counts']['suggestion']['action'],'ask_user')
        with self.assertRaises(ValueError):
            write(None,[])
        with self.assertRaises(ValueError):
            write(first['binding'],[])
        branches = fixture.branch_fixture()
        with self.assertRaises(ValueError):
            write(first['binding'],[note])
        second = write(first['binding'],[])
        self.assertFalse(second['decision']['branches']['interval']['reviewed_again'])
        self.assertFalse(second['decision']['authorized_to_execute'])
        history = rounds.history(db,subject)
        self.assertEqual(len(history),2)
        self.assertEqual(history[0]['notes'][0]['verdict'],'rejected')
        self.assertEqual(history[1]['parent'],first['binding'])
