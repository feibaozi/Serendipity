import unittest
from threading import Barrier

from app.research_lab.team_review import review


class TeamReviewTests(unittest.TestCase):
    def run_team(self, dependent, *, accept=True, bad=False):
        task = dict(question_version='q1',question='不同班次的典型等待如何比较？',
                    minimum_delivery='判断现表可回答的范围',materials={'log':'入队时间事后补录','table':'只列各班均值'})
        rendezvous = Barrier(2, timeout=4)
        calls = []
        def invoke(role,req):
            calls.append(role)
            if not dependent:
                rendezvous.wait()
            if role=='data':
                raw = dict(observed='事后补录',refs=['log'],limits=[dict(kind='timing',
                           text='可见时间未知',refs=['log'],recheck='补首次可见记录')])
            else:
                self.assertEqual('可见时间未知' in req['messages'][1]['content'],dependent)
                raw = dict(disposition='partial',reason='可读均值，不能读分布',
                           decision_use='限定交付',method_id=None,pilot=None)
            return dict(binding=req['binding'],raw=raw,usage=dict(tokens=None,cost_cny=None))
        def summarize(s):
            return dict(binding='wrong' if bad else s['binding'],verify_roles=['data'],interpretations=[],lead=dict(next_step='read',
                        reason='只读均值',refs=['table'],open_question='可见时间与分布未知'),
                        dispositions=dict(data=dict(outcome='unresolved',refs=['log'],reason='无时间证据',
                        contribution='定位时点限制'),method=dict(outcome='adopt',refs=['table'],
                        reason='只有均值',contribution='收窄到已有汇总')))
        out = review(task,project='synthetic',data_question='核对时点',method_question='核对分布',
                     initial_step='考虑比较分布',depends_on_data=dependent,methods=[],invoke=invoke,
                     check_data=lambda _:accept,summarize=summarize)
        return calls,out

    def test_parallel_and_serial(self):
        for dep in (False,True):
            with self.subTest(dependent=dep):
                calls,out=self.run_team(dep)
                self.assertEqual(sorted(calls),['data','method'])
                if dep:
                    self.assertEqual(calls,['data','method'])
                self.assertEqual(out['state'],'reviewed')
                self.assertFalse(out['authorized_to_execute'])
                self.assertIsNone(out['replies']['method']['usage']['cost_cny'])
                self.assertGreaterEqual(out['seconds'],max(v['seconds'] for v in out['replies'].values()))

    def test_unaccepted_data_stops_method(self):
        calls,out=self.run_team(True,accept=False)
        self.assertEqual(calls,['data'])
        self.assertEqual(out['state'],'await_data_review')

    def test_stale_summary_rejected(self):
        with self.assertRaisesRegex(ValueError,'this round'):
            self.run_team(True,bad=True)
