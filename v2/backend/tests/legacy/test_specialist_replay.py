import json
import unittest
from pathlib import Path

from app.research_lab.specialist_replay import reveal


class RevealTests(unittest.TestCase):
    def test_materials_are_cumulative_but_never_look_ahead(self):
        path = Path(__file__).resolve().parents[2]/'docs/audits/specialist-role-pilot/long-task-01.json'
        case = json.loads(path.read_text('utf8'))
        prior = []
        for index in range(3):
            task = reveal(case,index,prior)
            self.assertEqual(set(task['materials']) - {'previous_advice'},
                             set().union(*(r['add'] for r in case['rounds'][:index+1])))
            self.assertNotIn('reviewer_only',json.dumps(task))
            prior.append(dict(next_step='ask', open_question='口径？', reason='定义不一'))
        with self.assertRaises(ValueError):
            reveal(case,2,[])
