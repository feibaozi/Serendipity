import json
import unittest

from app.research_lab.specialist_comparison import lead_packet, messages, read_lead, review_key, reviewed_method
from app.research_lab.specialist_pilot import handoff, packet


class ComparisonTests(unittest.TestCase):
    def test_equal_inputs_except_validated_advice(self):
        task = dict(question='是否能识别订单？',question_version='v1',minimum_delivery='说明可见边界',
                    materials={'a':'仅有每日汇总，无订单键'})
        methods = ['daily_metric_description_v1']
        d = packet('data', task)
        dr = dict(observed='可见日汇总',refs=['a'],limits=[dict(kind='proxy',refs=['a'],
                  text='无法识别订单',recheck=None)])
        m = handoff(d,d['binding'],dr,methods)
        mr = dict(disposition='partial',reason='缺订单身份',decision_use='仅交付汇总',pilot=None,method_id=None)
        def approved(p,r):
            return dict(verdict='pass',reviewed_key=review_key(p,r))
        reviews = d['binding'], dr, approved(d,dr), m['binding'], mr, approved(m,mr)
        solo = lead_packet(task,methods)
        team = lead_packet(task,methods,reviewed=reviews)
        s,t = messages(solo),messages(team)
        self.assertEqual(s[0],t[0])
        si,ti = json.loads(s[1]['content']),json.loads(t[1]['content'])
        self.assertEqual(ti.pop('specialist_advice'),dict(data=dr,method=mr))
        self.assertIsNone(si.pop('specialist_advice'))
        self.assertEqual(si,ti)
        reply=dict(next_step='stop',reason='汇总不能识别订单',open_question='订单去向未知',refs=['a'],
                   decision_use='不根据汇总推定身份',pilot=None)
        self.assertFalse(read_lead(team,team['binding'],reply)['authorized_to_execute'])
        with self.assertRaises(ValueError):
            read_lead(team,solo['binding'],reply)
        with self.assertRaises(ValueError):
            lead_packet(dict(task,question_version='v2'),methods,reviewed=reviews)
        with self.assertRaises(ValueError):
            lead_packet(task,[],reviewed=reviews)
        with self.assertRaises(ValueError):
            reviewed_method(d,d['binding'],dict(dr,observed='可以识别订单'),methods,**approved(d,dr))
        with self.assertRaises(ValueError):
            reviewed_method(d,d['binding'],dr,methods,verdict='fail',reviewed_key=review_key(d,dr))
