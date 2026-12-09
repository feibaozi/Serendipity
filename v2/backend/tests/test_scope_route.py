import unittest

from app.research_lab.admission import DESCRIPTION
from app.research_lab.planning import seal
from app.research_lab.question_scope import draft
from app.research_lab.scope_route import preview, route_binding
from test_question_scope import inputs, explicit


class ScopeRouteTests(unittest.TestCase):
    def setUp(self):
        self.draft = draft(*inputs('先看已有分布，再考虑新窗口',
                                   {'minimum_delivery':[explicit('先看已有分布')]}))
        self.spec = dict(symbols=['S1'],calendar=['fixture-session'])
        self.admission = dict(method_id=DESCRIPTION, source_ref='registered-source',
                              scope_ref=seal(self.spec), ready=True, blockers=[],
                              warnings=['valid_observations_not_computed'])
        self.compiled = dict(method_binding=DESCRIPTION, status='ready_for_confirmation',
                             blockers=[], execution_spec=self.spec)
        self.result = dict(provenance=dict(attempt_id='verified-run'),result=dict(groups=[]))
        self.coverage = dict(status='none',covered='',remaining='新窗口分布',refs=[])
        self.review = dict(coverage=self.coverage,method_id=DESCRIPTION, source_ref='registered-source',
                           recheck={},pilot=dict(uncertainty='新窗有多少可用观察',unit='股票日',
                                                 stop='覆盖无法核实时停止'))
        self.bind()

    def bind(self):
        self.admission['admission_hash'] = seal({k:v for k,v in self.admission.items() if k!='admission_hash'})
        self.review['binding'] = route_binding('main',self.draft,self.result,self.compiled,self.admission)

    def read(self):
        r = preview('main', self.draft,self.review,result=self.result,compiled=self.compiled,admission=self.admission)
        self.assertFalse(r['authorized_to_execute'])
        return r

    def test_changed_supplement_and_clarification(self):
        self.assertEqual(self.read()['action'],'prepare_pilot')
        self.draft['scope']['minimum_delivery'][0]['value']='改看另一时间窗'
        self.assertEqual(self.read()['reason'],'source_or_scope_changed')
        self.draft['clarification']=dict(impact='minimum_delivery',question='先看哪个窗口？')
        self.bind()
        self.assertEqual(self.read()['action'],'ask_user')

    def test_old_result_then_partial(self):
        self.coverage.update(status='full',covered='原分股汇总',remaining='',refs=['result.json#/groups'])
        self.assertEqual(self.read()['action'],'read_existing')
        self.coverage.update(status='partial',remaining='覆盖是否充分')
        self.review['method_id']='not-in-catalogue'
        r=self.read()
        self.assertEqual((r['action'],r['readable']['scope'],r['remaining']),
                         ('blocked','原分股汇总','覆盖是否充分'))
        self.coverage['refs']=['result.json#/missing']
        self.assertIsNone(self.read()['readable'])

    def test_unreviewed_deliverable(self):
        self.draft['scope']['minimum_delivery']=[dict(origin='unresolved',value=None)]
        self.bind()
        self.assertEqual(self.read()['reason'],'minimum_delivery_unreviewed')

    def test_wait_only_for_bound_identified_gap(self):
        self.admission.update(ready=False,blockers=['missing_metric_fields'])
        self.compiled.update(status='data_not_ready',method_binding=None,execution_spec=None,
                             blockers=[dict(layer='data',code='missing_metric_fields')])
        self.bind()
        self.assertEqual(self.read()['action'],'review_inputs')
        self.review['recheck']['missing_metric_fields']='目标快照补齐成交量字段并通过类型核验'
        self.assertEqual(self.read()['action'],'wait_for_material')
        self.review['source_ref']='different'
        self.assertEqual(self.read()['action'],'review_inputs')
        self.review['source_ref']='registered-source'
        self.compiled['blockers'].append(dict(layer='method',code='parameters_outside_method_contract'))
        self.bind()
        self.assertEqual(self.read()['action'],'blocked')

    def test_permission_and_population(self):
        self.compiled['execution_spec']=dict(self.spec,symbols=['other'])
        self.bind()
        self.assertEqual(self.read()['action'],'review_inputs')
        self.admission.update(ready=False,blockers=['research_not_allowed'])
        self.bind()
        self.assertEqual(self.read()['reason'],'research_permission_missing')
