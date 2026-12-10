import sqlite3
import unittest

from app.research_lab import entry_review, specialist_rounds as rounds
from app.research_lab.planning import seal


class EntryRoundTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        rounds.initialize(self.db)
        self.values = {'counts': 8, 'duration': 3}
        self.question = '如何阅读两项汇总？'
        self.findings = {'counts': '有计数汇总', 'duration': '有时长汇总'}
        self.record = dict(project_id='fixture', approval_id='approval', action_key='review',
                           request_hash='request', handoff_hash='handoff', status='completed',
                           action={'kind':'review_evidence'}, note='有计数汇总；有时长汇总',
                           remaining_question='代表性未知', question_resolution='unresolved',
                           evidence_refs=['result.json#/'+k for k in self.values])
        self.record['record_hash'] = seal(self.record)
        self.subject = ['fixture','approval','review']

    def inputs(self, clarified=False):
        h = seal(self.values)
        p = dict(project_id='fixture',approval_id='approval',attempt_id='attempt',fingerprint=h)
        prov = dict(p, artifacts={'result.json':h})
        evidence = dict(existing_result=dict(self.values), evidence_provenance=prov,
                        parent_request_hash='request',handoff_hash='handoff')
        entry = entry_review.prepare(None,'fixture','followup',self.question,selected=p,
                                     reader=lambda *_: dict(provenance=prov,result=dict(self.values)))
        branches = {}
        for key, finding in self.findings.items():
            unit = '按批' if key == 'counts' and clarified else '按条'
            raw = dict(binding=entry['binding'],unit=unit,covered=finding,remaining='代表性未知',
                       basis='report',refs=['result.json#/'+key],needs_new_calculation=None)
            draft = dict(original_text=self.question,definitions={},
                         clarification='按批还是按条？' if key == 'counts' and not clarified else None,
                         scope={'minimum_delivery':[dict(value=finding,origin='user_explicit')]})
            branches[key] = entry_review.round_branch(key,entry,raw,self.record,evidence,dict(draft=draft))
        return evidence, branches

    def submit(self, parent=None, clarified=False):
        evidence, branches = self.inputs(clarified)
        return rounds.record(self.db,self.record,evidence,branches,parent=parent,assignments=[])

    def test_clarification_correction_and_no_change(self):
        a = self.submit()
        self.assertEqual(a['decision']['branches']['counts']['suggestion']['action'],'ask_user')
        self.values['duration'] += 1
        b = self.submit(a['binding'])
        def changed(r):
            return [k for k,v in r['decision']['branches'].items() if v['reviewed_again']]
        self.assertEqual(changed(b),['duration'])
        self.assertIsNone(b['decision']['branches']['counts']['suggestion'])
        self.values['counts'] += 1
        c = self.submit(b['binding'])
        self.assertEqual(changed(c),['counts'])
        self.assertIsNone(c['decision']['branches']['counts']['suggestion'])
        d = self.submit(c['binding'],True)
        self.assertEqual(changed(d),['counts'])
        self.assertNotEqual(d['decision']['branches']['counts']['suggestion']['action'],'ask_user')
        with self.assertRaisesRegex(ValueError,'no substantive change'):
            self.submit(d['binding'],True)
        history = rounds.history(self.db,self.subject)
        self.assertEqual(len(history),4)
        self.assertEqual(history[-1]['binding'],d['binding'])
        self.assertEqual(d['decision']['remaining_question'],'代表性未知')
        self.assertFalse(d['decision']['authorized_to_execute'])

    def test_other_run_rejected_before_record(self):
        evidence, _ = self.inputs()
        p = dict(project_id='fixture',approval_id='approval',attempt_id='other',fingerprint='other')
        e = entry_review.prepare(None,'fixture','followup',self.question,selected=p,
                                 reader=lambda *_:dict(provenance=p,result=self.values))
        raw = dict(binding=e['binding'],unit='按条',covered='有计数汇总',remaining='',
                   refs=['result.json#/counts'],basis='report',needs_new_calculation=False)
        with self.assertRaisesRegex(ValueError,'do not match'):
            entry_review.round_branch('counts',e,raw,self.record,evidence,{'draft':{'original_text':self.question}})
        self.assertEqual(rounds.history(self.db,self.subject),[])
