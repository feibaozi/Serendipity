import json
import sqlite3
import unittest
from contextlib import closing

from app.research_lab import specialist_trial as t
from app.research_lab import specialist_trial_grades as blind


class TrialTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        t.setup(self.db)
        self.case=json.loads(t.CASE.read_text('utf8'))
        self.route=dict(max_output=393216,input_price='2',output_price='8')

    def step(self,send):
        return t.advance(self.db,self.case,self.route,send)

    def test_full_transport_and_review_gates(self):
        def fake(_,pkt,out,**kwargs):
            if pkt['role']=='lead':
                raw=dict(next_step='stop',reason='仅描述记录',open_question=None,
                         refs=['report'],decision_use='复核口径',pilot=None)
            elif pkt['role']=='data':
                raw=dict(observed='可读旧表',refs=['report'],limits=[])
            else:
                raw=dict(disposition='partial',reason='只能读旧表',decision_use='未决保留',
                         method_id=None,pilot=None)
            return dict(content=json.dumps(raw),usage=dict(prompt_tokens=80,completion_tokens=30),finish_reason='stop')
        for step in t.ORDER:
            res=self.step(fake)
            self.assertEqual(res['step'],step)
            if res['state']=='review':
                with self.assertRaises(ValueError):
                    self.step(fake)
                with self.assertRaises(ValueError):
                    t.review(self.db,step,'stale','accept','test')
                t.review(self.db,step,res['review_hash'],'accept','fixed')
            else:
                self.assertEqual(res['state'],'accepted')
        self.assertFalse(self.step(fake)['sent'])
        panel=blind.prepare(self.db)
        self.assertEqual(panel,blind.prepare(self.db))
        self.assertEqual(set(panel),{'answers','panel_hash'})
        self.assertTrue(all(len(v)==3 for v in panel['answers'].values()))
        grades={label:{axis:dict(score=0,quote='仅描述记录',reason='合成依据')
                       for axis in blind.AXES} for label in ('A','B')}
        with self.assertRaises(ValueError):
            blind.lock(self.db,'stale',grades)
        grades['B']['stop']['quote']='不存在的原句'
        with self.assertRaises(ValueError):
            blind.lock(self.db,panel['panel_hash'],grades)
        grades['B']['stop']['quote']='仅描述记录'
        self.assertEqual(set(blind.lock(self.db,panel['panel_hash'],grades).values()),{'solo','team'})
        grades['A']['meaning']['score']=1
        with self.assertRaises(ValueError):
            blind.lock(self.db,panel['panel_hash'],grades)

    def test_archived_incomplete_case_cannot_be_graded(self):
        archive=t.CASE.with_name('l01-stopped.sqlite')
        with closing(sqlite3.connect(archive.as_uri()+'?mode=ro',uri=True)) as original:
            original.backup(self.db)
        with self.assertRaisesRegex(ValueError,'complete accepted'):
            blind.prepare(self.db)
        self.assertFalse(self.db.execute("select name from sqlite_master where name='trajectory_grade'").fetchone())

    def test_unknown_cost_blocks_future_transport(self):
        def fail(*args,**kwargs):
            raise TimeoutError()
        self.assertEqual(self.step(fail)['state'],'unknown')
        with self.assertRaises(ValueError):
            self.step(fail)

    def test_no_reservation_above_budget(self):
        self.route['output_price']='99'
        with self.assertRaises(ValueError):
            self.step(lambda *a:self.fail('unexpected send'))
        self.assertEqual(self.db.execute('select count(*) from slots').fetchone()[0],0)
