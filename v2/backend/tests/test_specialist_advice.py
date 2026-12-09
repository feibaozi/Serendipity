import json
import unittest
from pathlib import Path

from app.research_lab.admission import DESCRIPTION
from app.research_lab.specialist_pilot import packet, handoff, finish
from app.research_lab.specialist_advice import ROLES, prepare, assess
from app.research_lab.team_rejection import _primary_signature, safe_primary_errors


class AdvisoryTests(unittest.TestCase):
    task = dict(question_version='v1', question='两列记录代表同一订单吗？', minimum_delivery='辨别身份',
                materials={'report':'两列数量各自上升。','evidence':'没有订单关联键。'})

    def test_roles_produce_only_cited_suggestions(self):
        replies = dict(
            lead=dict(next_step='stop',reason='额外同类记录不能连接订单',open_question='身份未知'),
            clarification=dict(reason='用户已要求辨别身份，缺少关联键是材料限制，不必再问用户',ambiguity=None),
            display=dict(form='text',unit='订单汇总',denominator=None,caveat='无配对记录'),
            challenge=dict(claim_ref='report',quote='两列数量各自上升',verdict='no_supported_objection',basis=None,reason='原句没有断言身份'),
            observer=dict(category='design_gap',expected='需要身份键',observed='仅有汇总',impact='不可识别',
                          disposition='未解决',recognition='先核粒度'),
            custodian=dict(asset_ref='report',disposition='retain',reason='仍被引用',unresolved_checks=[]))
        self.assertEqual(set(replies),set(ROLES))
        for role, fields in replies.items():
            with self.subTest(role=role):
                p = prepare(role,self.task)
                reply = dict(fields,refs=['report','evidence'])
                out = assess(p,p['binding'],reply)
                self.assertFalse(out['authorized_to_execute'])
                self.assertEqual(out['suggestion'],reply)
                for change in [dict(refs=['other']),dict(confirm_record=True)]:
                    with self.assertRaises(ValueError):
                        assess(p,p['binding'],dict(reply,**change))
                with self.assertRaises(ValueError):
                    assess(p,'obsolete',reply)
        p = prepare('challenge',self.task)
        with self.assertRaisesRegex(ValueError,'statement'):
            assess(p,p['binding'],dict(replies['challenge'],refs=['report'],quote='同一订单'))

    def test_objection_requires_traceable_basis_not_a_separate_document(self):
        task=dict(self.task,materials={'report':'所有班次均已观测。周末班次未采集。','note':'无需估算。'})
        p=prepare('challenge',task)
        raw=dict(refs=['report'],claim_ref='report',quote='所有班次均已观测',verdict='narrow',
                 reason='仅能表述已观测的班次',basis={'ref':'report','quote':'周末班次未采集'})
        self.assertFalse(assess(p,p['binding'],raw)['authorized_to_execute'])
        for basis in [None,{'ref':'note','quote':'无需估算'},{'ref':'report','quote':'班次取消'}]:
            with self.assertRaises(ValueError):
                assess(p,p['binding'],dict(raw,basis=basis))
        self.assertIsNone(assess(p,p['binding'],dict(raw,verdict='unknown',basis=None))['suggestion']['basis'])

    def test_challenge_repair_identifies_the_unbound_excerpt(self):
        packet = prepare('challenge', self.task)
        origin = dict(schema=packet['schema'], materials=self.task['materials'], role='challenge', kind='primary')
        raw = dict(refs=['report', 'evidence'], claim_ref='report', quote='两列数量各自上升',
                   verdict='narrow', reason='先保留缺少关联键的限制',
                   basis=dict(ref='evidence', quote='没有订单关联键'))
        changes = (
            (dict(quote='两列数量都在上升'), ['quote']),
            (dict(basis=dict(ref='evidence', quote='没有关联键')), ['basis', 'quote']),
            (dict(basis=None), ['basis']),
        )
        for change, path in changes:
            with self.subTest(path=path):
                rejected = dict(raw, **change)
                with self.assertRaises(ValueError) as failure:
                    assess(packet, packet['binding'], rejected)
                self.assertEqual(safe_primary_errors(origin, rejected, failure.exception),
                                 dict(issues=[dict(path=path, rule='challenge_citation')],
                                      allowed_refs=['evidence', 'report']))
        errors = dict(issues=[dict(path=['quote'], rule='challenge_citation')], allowed_refs=['evidence', 'report'])
        rejected = dict(raw, quote='两列数量都在上升')
        retry = dict(rejected, quote='数量分别增加', verdict='withdraw', basis=None)
        self.assertEqual(_primary_signature(rejected, errors, origin), _primary_signature(retry, errors, origin))
        self.assertNotEqual(_primary_signature(rejected, errors, origin),
                            _primary_signature(dict(retry, claim_ref='evidence'), errors, origin))

    def test_frozen_tasks_and_supported_design(self):
        path = Path(__file__).resolve().parents[2] / 'docs/audits/specialist-role-pilot/tasks.json'
        tasks = json.loads(path.read_text('utf8'))
        self.assertEqual(len(tasks),6)
        packets = {k:packet('data',v) for k,v in tasks.items()}
        p = packets['03']
        transfer = handoff(p,p['binding'],dict(observed='可描述分股日成交量',refs=['source'],
                           limits=[dict(kind='quality',text='有效数尚未计算',refs=['bounds'],recheck=None)]),[DESCRIPTION])
        out = finish(transfer,transfer['binding'],dict(disposition='design',method_id=DESCRIPTION,
                     pilot=dict(unit='股票日，按股汇总，非独立市场时期',uncertainty='有效覆盖是否足够描述',
                                stop='前窗不足或分母无效则排除，无有效观察只交覆盖'),
                     reason='只需量比分布，不用未来收益',decision_use='有效则列分布，否则只报覆盖'))
        self.assertEqual(out['data']['limits'][0]['refs'],['bounds'])
        self.assertFalse(out['authorized_to_execute'])

    def test_auxiliary_wire_lists_only_current_material_keys(self):
        from jsonschema import Draft202012Validator
        task=dict(self.task,materials={'note':'两种时刻均已登记。'})
        p=prepare('clarification',task)
        validator=Draft202012Validator(p['schema'])
        raw=dict(reason='两种时间戳均有记录',ambiguity=None,refs=['materials.note'])
        self.assertFalse(validator.is_valid(raw))
        self.assertTrue(validator.is_valid(dict(raw,refs=['note'])))
        challenge=prepare('challenge',task)['schema']
        self.assertEqual(challenge['oneOf'][0]['properties']['claim_ref']['enum'],['note'])
        self.assertEqual(challenge['$defs']['EvidenceExcerpt']['properties']['ref']['enum'],['note'])

    def test_missing_observation_unit_is_valid_for_text_only(self):
        from jsonschema import Draft202012Validator
        p=prepare('display',self.task)
        validator=Draft202012Validator(p['schema'])
        raw=dict(refs=['report'],form='text',unit=None,denominator=None,caveat='没有观测表')
        self.assertTrue(validator.is_valid(raw))
        self.assertIsNone(assess(p,p['binding'],raw)['suggestion']['unit'])
        chart=dict(raw,form='distribution')
        self.assertFalse(validator.is_valid(chart))
        with self.assertRaises(ValueError):
            assess(p,p['binding'],chart)

    def test_material_ambiguity_and_resolved_followup(self):
        task=dict(question_version='q1',question='一段拥堵算几次？',minimum_delivery='先确定计数单位',
                  materials={'user':'我说的频率可能是拥堵日，也可能是一段连续拥堵。'})
        p=prepare('clarification',task)
        split=dict(readings=['逐日计数','按连续段计数'],boundary_example='连续三天拥堵，是记三次还是一次？',
                   question='比较不同月份时您要按天还是按连续段计数？')
        answer=dict(reason='两种分母会改变频率',ambiguity=split,refs=['user'])
        self.assertEqual(assess(p,p['binding'],answer)['suggestion']['ambiguity'],split)
        for invalid in [dict(split,readings=['一天','一天']),dict(split,boundary_example='')]:
            with self.assertRaises(ValueError):
                assess(p,p['binding'],dict(answer,ambiguity=invalid))
        fresh=prepare('clarification',dict(task,question_version='q2',
                      materials={**task['materials'],'reply':'按连续拥堵段，只记一次。'}))
        with self.assertRaises(ValueError):
            assess(fresh,p['binding'],answer)
        resolved=dict(reason='补充已确认按段计数',ambiguity=None,refs=['reply'])
        self.assertEqual(assess(fresh,fresh['binding'],resolved)['suggestion'],resolved)
