"""Constructed T03 contract fixtures, not edits to the model receipt."""
import unittest

from app.research_lab.team_review import validate_summary


class Boundaries(unittest.TestCase):
    def setUp(self):
        q='平常一箱怎么样、倒霉的那几箱怎么样都想看。'
        self.task=dict(question_version='fixture',question=q,minimum_delivery='比较箱级分布',
                       materials={'brief':q,'logs':'每箱破损片数与检查片数；判级说明未提供'})
        d=dict(outcome='unresolved',reason='缺判级说明',refs=['logs'],contribution='先核查定义')
        denom=dict(ref='logs',quote='检查片数')
        opts=[dict(label=label,basis=dict(ref='brief',quote=quote),measure='ratio',denominator=denom,delivery=output)
              for label,quote,output in [('中心','平常一箱','箱级中位数'),('尾部','倒霉的那几箱','上尾箱级比例')]]
        self.row=dict(aspect='outcome',quote=q,readings=opts,treatment='report_separately',
                      reason='反映同一量的不同位置',question=None)
        self.raw=dict(dispositions=dict(data=d,method=dict(d,outcome='maintain')),
                      lead=dict(next_step='wait',reason='核实前暂停',refs=['logs'],open_question='两期判级能否对应仍未知'),
                      verify_roles=['data'],interpretations=[self.row])

    def test_no_user_question_still_pending(self):
        self.assertEqual(validate_summary(self.task,self.raw)['user_questions'],[])
        self.raw['lead']['open_question']=None
        with self.assertRaisesRegex(ValueError,'unresolved statement'):validate_summary(self.task,self.raw)

    def test_question_cannot_replace_pending(self):
        self.row.update(treatment='ask_user',question='首页只能选一个时选哪种？')
        self.raw['lead']['next_step']='ask'
        self.assertEqual(validate_summary(self.task,self.raw)['user_questions'],[self.row['question']])
        self.raw['lead']['open_question']=self.row['question']
        with self.assertRaisesRegex(ValueError,'unresolved statement'):validate_summary(self.task,self.raw)

    def test_unsupported_denominator_or_reading(self):
        opt=self.row['readings'][0]
        for field in ('basis','denominator'):
            with self.subTest(field=field):
                old=opt[field]
                opt[field]=dict(ref='logs',quote='应有片数')
                with self.assertRaisesRegex(ValueError,'unsupported'):validate_summary(self.task,self.raw)
                opt[field]=old
        opt['denominator']=None
        with self.assertRaisesRegex(ValueError,'sourced denominator'):validate_summary(self.task,self.raw)

    def test_same_delivery_is_not_an_alternative(self):
        a,b=self.row['readings']
        b['delivery']=a['delivery']
        with self.assertRaisesRegex(ValueError,'distinct delivery'):validate_summary(self.task,self.raw)
