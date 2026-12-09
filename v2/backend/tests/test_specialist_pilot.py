import json
import sqlite3
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from app.research_lab.admission import method_catalogue
from app.research_lab.specialist_pilot import packet, handoff, finish


class SpecialistPilotTests(unittest.TestCase):
    def setUp(self):
        self.task = dict(question_version='frozen-1', question='两个行业是否在同一时段反向变化？',
                         minimum_delivery='区分可观察的共现与不能识别的来源',
                         materials={'source':'只有两个行业分别汇总的成交方向，无账户标识'})
        self.data = dict(observed='可比较两个汇总方向', refs=['source'], limits=[
            dict(kind='proxy', text='不能连接同一账户', refs=['source'], recheck=None)])
        self.methods = [m['method_id'] for m in method_catalogue()['items']]
        self.reply = dict(disposition='partial', reason='可描述方向但不能识别账户',
                          decision_use='只报告共现', method_id=None, pilot=None)

    def transfer(self):
        p = packet('data', self.task)
        return handoff(p,p['binding'],self.data,self.methods)

    def test_partial_and_stale(self):
        p = self.transfer()
        catalogue={m['method_id']:m for m in method_catalogue()['items']}
        for scope in p['inputs']['method_scope']:
            self.assertEqual(scope,{k:catalogue[scope['method_id']][k] for k in scope})
            self.assertIn('required_fields',scope)
            self.assertIn('sample_policy',scope)
        out = finish(p,p['binding'],self.reply)
        self.assertEqual(out['data'],self.data)
        self.assertFalse(out['authorized_to_execute'])
        old = p['binding']
        self.task['question_version'] = 'frozen-2'
        with self.assertRaises(ValueError):
            finish(self.transfer(),old,self.reply)
        with self.assertRaises(ValueError):
            finish(p,old,dict(self.reply,authorized_to_execute=True))

    def test_method_schema_agrees_with_receiver_on_action_fields(self):
        p = self.transfer()
        schema = Draft202012Validator(p['schema'])
        pilot = dict(unit='设施日', uncertainty='覆盖未知', stop='覆盖不足就停')
        mid = self.methods[0]
        archive = Path(__file__).resolve().parents[2]/'docs/audits/specialist-role-pilot/n2-max-output-stopped.sqlite'
        db = sqlite3.connect(archive.as_uri()+'?mode=ro', uri=True)
        try:
            row = db.execute("SELECT response FROM specialist_slots WHERE q='N2' AND step='method' AND state='rejected'").fetchone()
            original = json.loads(json.loads(row[0])['content'])
        finally:
            db.close()
        for reply, valid in [(original,False),(self.reply,True),
                (dict(self.reply,disposition='design',pilot=pilot,method_id=mid),True),
                (dict(self.reply,disposition='design',pilot=None,method_id=mid),False),
                (dict(self.reply,disposition='design',pilot=pilot,method_id='foreign'),False),
                (dict(self.reply,pilot=pilot),False)]:
            with self.subTest(reply=reply):
                self.assertEqual(schema.is_valid(reply),valid)
                if valid:
                    self.assertFalse(finish(p,p['binding'],reply)['authorized_to_execute'])
                else:
                    with self.assertRaises(ValueError):
                        finish(p,p['binding'],reply)

    def test_foreign_source_and_wait_without_recheck(self):
        p = self.transfer()
        with self.assertRaises(ValueError):
            finish(p,p['binding'],dict(self.reply,disposition='wait'))
        self.data['limits'][0]['refs'] = ['other']
        with self.assertRaises(ValueError):
            self.transfer()

    def test_intraday_evidence_need_schema_matches_receipt_validation(self):
        p = self.transfer()
        p = packet("method", dict(p["inputs"], intraday_recipe_review=True, delivery_contract={}))
        schema = Draft202012Validator(p["schema"])
        unchanged = dict(type="unchanged", affects=[], proposal="保持原交付", reason="只审设计")
        base = dict(self.reply, delivery_change=unchanged)
        need = dict(operation="minute_window", purpose="核对同窗两端是否都有有效读数")
        for reply, valid in [
            (dict(base, evidence_need=need), True),
            (dict(base, disposition="unsupported", evidence_need=None), True),
            (dict(base, disposition="unsupported", evidence_need=need), False),
            (dict(base, evidence_need=need, delivery_change=dict(
                unchanged, type="alternative_metric", affects=["pairing"])), False),
        ]:
            with self.subTest(reply=reply):
                self.assertEqual(schema.is_valid(reply), valid)
                if valid:
                    result = finish(p, p["binding"], reply)
                    self.assertFalse(result["authorized_to_execute"])
                    self.assertEqual(result["method"]["evidence_need"], reply["evidence_need"])
                else:
                    with self.assertRaises(ValueError):
                        finish(p, p["binding"], reply)

    def test_new_domain_wait_then_no_unsupported_pilot(self):
        self.task.update(question='停运前是否已有供水预警？', minimum_delivery='区分事前信号和事后登记',
                         materials={'source':'记录只有补录日，没有首次可见时刻'})
        self.data = dict(observed=None, refs=[], limits=[dict(kind='timing',text='首次可见时间未知',
                         refs=['source'],recheck='核对含首次可见时刻的版本日志')])
        p = self.transfer()
        out = finish(p,p['binding'],dict(self.reply,disposition='wait',reason='缺首次可见时点',
                     decision_use='版本日志到货后复核'))
        self.assertEqual(out['data']['limits'][0]['kind'],'timing')
        with self.assertRaises(ValueError):
            finish(p,p['binding'],dict(self.reply,disposition='design',method_id='unsupported',
                   pilot=dict(unit='设施日',uncertainty='公告先后',stop='无法确定先后就停')))
