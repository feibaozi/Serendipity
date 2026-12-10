import json
from pathlib import Path
import sqlite3
import unittest

from app.research_lab.specialist_batch import STEPS
from app.research_lab.specialist_blind import AXES, finalize, prepare


class BlindTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        path=Path(__file__).resolve().parents[2]/'docs/audits/specialist-role-pilot/tasks.json'
        self.task=json.loads(path.read_text('utf8'))['03']
        self.db.execute('CREATE TABLE specialist_slots(q,step,binding,state,response,micros)')
        for step in STEPS:
            raw=dict(next_step='read',reason='读取已有描述',open_question=None,refs=['source'],
                     decision_use='先核覆盖',pilot=None)
            self.db.execute('INSERT INTO specialist_slots VALUES (?,?,?,?,?,?)',('03',step,step,'accepted',
                            json.dumps(dict(content=json.dumps(raw),request_id=step)),10))
        self.db.commit()

    def test_hidden_order_locked_before_reveal(self):
        view=prepare(self.db,'03',self.task)
        self.assertEqual(view,prepare(self.db,'03',self.task))
        self.assertEqual(set(view),{'task','panel_hash','answers'})
        self.assertNotIn('request_id',json.dumps(view))
        scores={k:{a:dict(status='na',basis='固定回执只检协议') for a in AXES} for k in ('A','B')}
        with self.assertRaises(ValueError):
            finalize(self.db,'03',self.task,view['panel_hash'],{'A':scores['A']})
        out=finalize(self.db,'03',self.task,view['panel_hash'],scores)
        self.assertEqual(set(out['arms'].values()),{'solo','team'})
        self.assertEqual(out['estimated_cost_micros'],dict(solo=10,team=30))
        scores['A']['source_time']['status']='fail'
        with self.assertRaisesRegex(ValueError,'locked'):
            finalize(self.db,'03',self.task,view['panel_hash'],scores)

    def test_reject_incomplete_or_changed_sources(self):
        prepare(self.db,'03',self.task)
        with self.db:
            self.db.execute("UPDATE specialist_slots SET micros=50 WHERE step='data'")
        with self.assertRaisesRegex(ValueError,'changed'):
            prepare(self.db,'03',self.task)
        with self.db:
            self.db.execute("UPDATE specialist_slots SET state='unknown' WHERE step='data'")
        with self.assertRaisesRegex(ValueError,'complete'):
            prepare(self.db,'03',self.task)

    def test_specialist_evidence_only_after_locked_grades(self):
        with self.db:
            for role in ('data','method'):
                self.db.execute("UPDATE specialist_slots SET response=? WHERE step=?",
                                (json.dumps(dict(content=json.dumps({'note':role+'-private'}))),role))
            raw=json.loads(self.db.execute("SELECT response FROM specialist_slots WHERE step='team'").fetchone()[0])
            answer=json.loads(raw['content'])
            answer['next_step']='wait'
            raw['content']=json.dumps(answer)
            self.db.execute("UPDATE specialist_slots SET response=? WHERE step='team'",(json.dumps(raw),))
        panel=prepare(self.db,'03',self.task)
        self.assertNotIn('-private',json.dumps(panel))
        grades={k:{a:dict(status='na',basis='fixture') for a in AXES} for k in ('A','B')}
        review=finalize(self.db,'03',self.task,panel['panel_hash'],grades)
        self.assertEqual(review['next_steps'],{'solo':'read','team':'wait'})
        self.assertEqual(review['specialist_answers']['data']['note'],'data-private')
