import json
from pathlib import Path
import sqlite3
import unittest

from app.research_lab.specialist_batch import METHODS, reserve, settle
from app.research_lab.specialist_comparison import lead_packet
from app.research_lab.specialist_pilot import packet


class BatchTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        src=Path(__file__).resolve().parents[2]/'docs/audits/specialist-role-pilot/tasks.json'
        self.task=json.loads(src.read_text('utf8'))['03']
        self.solo=lead_packet(self.task,list(METHODS))
        self.data=packet('data',self.task)
        self.route=dict(model='deepseek-flash',endpoint='https://api.deepseek.com/v1',
                        input_price='2',output_price='8',max_output=16384,extra_params={'thinking':{'type':'enabled'}})

    def take(self,step,p):
        return reserve(self.db,'03',step,p,self.route)

    def test_duplicate_or_unknown_stops(self):
        hold=self.take('solo',self.solo)
        self.assertTrue(hold['send'])
        with self.assertRaises(ValueError):
            self.take('data',self.data)

        with self.assertRaises(ValueError):
            self.take('solo',self.solo)
        receipt=dict(content='fixed',usage=None)
        self.assertEqual(settle(self.db,'03','solo',self.solo['binding'],response=receipt,accepted=True),'unknown')
        self.assertEqual(self.db.execute('SELECT micros FROM specialist_slots').fetchone()[0],hold['estimated_micros'])
        with self.assertRaises(ValueError):
            self.take('data',self.data)

    def test_model_maximum_does_not_expand_old_budget(self):
        self.route['max_output']=393216
        with self.assertRaisesRegex(ValueError,'budget'):
            self.take('solo',self.solo)
        hold=reserve(self.db,'03','solo',self.solo,self.route,budget_micros=3250000)
        self.assertGreater(hold['estimated_micros'],393216*8)
        self.assertEqual(settle(self.db,'03','solo',self.solo['binding'],
                                response={'usage':dict(prompt_tokens=100,completion_tokens=9000)},accepted=True),'accepted')

    def test_success_reuse_and_changed_task_denied(self):
        with self.assertRaises(ValueError):
            self.take('solo',lead_packet(dict(self.task,minimum_delivery='changed'),list(METHODS)))
        with self.assertRaises(ValueError):
            self.take('solo',lead_packet(self.task,[]))
        self.take('solo',self.solo)
        receipt=dict(content='fixed',usage=dict(prompt_tokens=55,completion_tokens=10))
        self.assertEqual(settle(self.db,'03','solo',self.solo['binding'],response=receipt,accepted=True),'accepted')
        self.assertEqual(self.take('solo',self.solo),dict(send=False,receipt=receipt))
        self.assertTrue(self.take('data',self.data)['send'])
        self.assertEqual(settle(self.db,'03','data',self.data['binding'],response=receipt,accepted=False),'rejected')
        self.assertEqual(self.db.execute('SELECT sum(micros) FROM specialist_slots').fetchone()[0],380)
