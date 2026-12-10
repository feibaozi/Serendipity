"""Offline operator decisions, not an automatic semantic classifier."""
import hashlib
import json
import sqlite3
import unittest
from pathlib import Path

from app.research_lab import lead_evidence, lead_round, specialist_advice as advice
from app.research_lab import specialist_pilot as pilot, specialist_rounds as rounds
from app.research_lab.planning import seal
from app.research_lab.specialist_skills import prepare_skill_messages


class DispatchFour(unittest.TestCase):
    def test_frozen_cases(self):
        raw = (Path(__file__).resolve().parents[2] / 'docs/audits/specialist-role-pilot'
               / 'dispatch-four-lead.json').read_bytes().replace(b'\r\n', b'\n')
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         '090078666a593c3bdbdfabc4b991274708779210f637f0cf923de9e6e91fc314')
        for c in json.loads(raw):
            with self.subTest(case=c['id']):
                self.check_case(c)

    def check_case(self,c):
        key = c['id']
        ref = 'result.json#/source'
        r = dict(project_id='synthetic',approval_id=key,action_key='review',
                 request_hash='request',handoff_hash='handoff',status='completed',
                 action={'kind':'review_evidence'},note=c['finding'],remaining_question=c['open'],
                 question_resolution='unresolved',evidence_refs=[ref])
        r['record_hash'] = seal(r)
        result = {'source':c['source']}
        e = dict(evidence_provenance=dict(project_id='synthetic',approval_id=key,attempt_id=key,
                 artifacts={'result.json':seal(result)}),existing_result=result,
                 parent_request_hash='request',handoff_hash='handoff')
        cat = lead_evidence.sources(r,e)
        ask = c['axis']=='intent'
        w = dict(draft=dict(original_text=c['question'],definitions={},
                 clarification=c['question'] if ask else None,
                 scope={'minimum_delivery':[dict(origin='user_explicit',value=c['question'])]}))
        row = dict(finding=c['finding'],open_question=c['open'],
                   citations={ref:cat['refs'][ref]['binding']})
        b = dict(worksheet=w,row=row,version=cat['version'],
                 binding=lead_round.branch_binding(key,w,cat['version'],row))
        task = rounds.branch_task(r,e,key,b)
        # Both the axis and the two conditional decisions were reviewed before replies.
        different = len({step for _,step in c['alternatives']}) > 1
        role = c['axis'] if different and c['axis'] in ('data','method') else None
        self.assertEqual(role,c['role'])
        notes = []
        next_step, reason, unresolved = c['initial'], c['source'], c['open']
        if role == 'data':
            packet = pilot.packet(role,task)
            reply = dict(observed='显示的是到站标签',refs=[ref],limits=[dict(kind='timing',
                         text='夜间回填，不代表到站时已可见',refs=[ref],recheck='取得首次可见时间')])
            next_step, reason = 'wait','来源字典注明夜间回填，等待首次可见时间。'
        elif role == 'method':
            # Operator-verified input, not a hidden second specialist request.
            fact = dict(observed=c['finding'],refs=[ref],limits=[dict(kind='missing',
                        text=c['open'],refs=[ref],recheck='取得权重定义')])
            packet = pilot.packet(role,dict(task=task,data=fact,data_binding=seal([task,fact]),
                                            methods=[],method_scope=[]))
            reply = dict(disposition='wait',reason='仅有汇总，不能确定权重。',
                         decision_use='定义到货再决定能否直接阅读。',method_id=None,pilot=None)
            reason = '表头未注明权重，维持等待；不把未注明当作按订单加权。'
        if role:
            skills = ['K2' if role=='data' else 'K3']
            req = prepare_skill_messages(packet,skills)
            notes.append(dict(branch=key,packet=packet,skills=skills,raw=reply,verdict='accepted',
                              reason=reason,sent_messages=req['messages'],request_binding=req['binding']))
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        rounds.initialize(db)
        receipt = rounds.record(db,r,e,{key:b},parent=None,assignments=notes)
        self.assertEqual([n['role'] for n in receipt['notes']], [role] if role else [])
        if role:
            self.assertEqual(receipt['notes'][0]['reason'],reason)
            self.assertEqual(receipt['notes'][0]['reply_hash'],seal(reply))
        if ask:
            self.assertEqual(receipt['decision']['branches'][key]['suggestion']['action'],'ask_user')
        p = advice.prepare('lead',task)
        final = advice.assess(p,p['binding'],dict(next_step=next_step,reason=reason,
                              open_question=unresolved,refs=[ref]))
        self.assertEqual(final['suggestion']['next_step'],
                         {'caption':'read','timestamp':'wait','weight':'wait','intent':'ask'}[key])
        self.assertEqual(final['suggestion']['open_question'],receipt['decision']['remaining_question'])
        self.assertFalse(final['authorized_to_execute'])
