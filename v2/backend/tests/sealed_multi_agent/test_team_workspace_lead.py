import sqlite3
import unittest
from copy import deepcopy

from app.research_lab import team_workspace as ws, team_workspace_lead as lead


class LeadDiff(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        ws.initialize(self.db)
        items={k:dict(kind=kind,text=k,refs=['source']) for k,kind in
               [('scope','confirmed'),('definition','open'),('other','finding')]}
        ws.seed(self.db,'x','v','question',{'source':'source excerpt'},items)
        self.ids=[]
        for role,target in [('data','definition'),('method','scope')]:
            p=ws.task(self.db,'x',role,target,['source'],'check',context=['scope'])
            w=ws.submit(self.db,p,{'claim':target},proposal='proposed '+target,refs=['source'])
            self.ids.append(w['id'])
        self.preview=lead.packet(self.db,'x',self.ids)
        self.raw=dict(binding=self.preview['binding'],decisions={self.ids[0]:dict(outcome='adopt',
                reason='source supports',text='verified',kind='finding'),
                self.ids[1]:dict(outcome='reject',reason='not requested')})

    def test_commit_only_lead_changes(self):
        prev=ws.view(self.db,'x')
        head=lead.apply(self.db,self.preview,self.raw)
        count=self.db.total_changes
        reading=lead.reading(self.db,'x')
        self.assertEqual(reading['head'],head)
        self.assertEqual([r['decision']['outcome'] for r in reading['entries']],['adopt','reject'])
        self.assertEqual(reading['items']['scope'],prev['items']['scope'])
        self.assertEqual(reading['items']['other'],prev['items']['other'])
        self.assertEqual(reading['items']['definition']['text'],'verified')
        self.assertEqual(self.db.total_changes,count)

    def test_partial_lead_commit_is_rolled_back(self):
        self.raw['decisions'][self.ids[1]].update(outcome='adopt',text='new user decision')
        with self.assertRaises(ValueError):lead.apply(self.db,self.preview,self.raw)
        self.assertEqual(ws.view(self.db,'x')['head'],self.preview['parent'])
        self.assertFalse(ws.view(self.db,'x')['decisions'])

    def test_exact_replay_after_later_history_and_conflicting_replays(self):
        receipt=lead.apply(self.db,self.preview,self.raw)
        later=ws.clarify(self.db,'x',parent=receipt,target='scope',answer='later scope',
                         ref='answer',affected=['definition'])
        count=self.db.total_changes
        self.assertEqual(lead.apply(self.db,self.preview,self.raw),receipt)
        for variant in ('reason','prefix','parent','preview'):
            review,raw=deepcopy(self.preview),deepcopy(self.raw)
            if variant=='reason':
                raw['decisions'][self.ids[0]]['reason']='different'
            elif variant=='prefix':
                review['changes'].pop()
                del raw['decisions'][self.ids[1]]
            elif variant=='parent':
                review['parent']=later
            else:
                review['changes'][0]['proposal']='not the preview'
            review['binding']=raw['binding']=lead.seal({k:v for k,v in review.items() if k!='binding'})
            with self.assertRaises(ValueError):
                lead.apply(self.db,review,raw)
        self.assertEqual(self.db.total_changes,count)
        self.assertEqual(ws.view(self.db,'x')['head'],later)

    def test_issue_is_forwarded_and_bound_to_replay(self):
        wid=self.ids[1]
        self.raw['decisions'][wid].update(outcome='defer',issue='missing_evidence')
        receipt=lead.apply(self.db,self.preview,self.raw)
        self.assertEqual(ws.view(self.db,'x')['decisions'][wid]['issue'],'missing_evidence')
        count=self.db.total_changes
        self.assertEqual(lead.apply(self.db,self.preview,self.raw),receipt)
        for issue in ('fact_conflict','method_disagreement','user_choice',None):
            changed=deepcopy(self.raw)
            if issue is None:
                del changed['decisions'][wid]['issue']
            else:
                changed['decisions'][wid]['issue']=issue
            with self.assertRaises(ValueError):
                lead.apply(self.db,self.preview,changed)
        self.assertEqual(self.db.total_changes,count)

    def test_group_receipt_failure_rolls_back_decisions_and_allows_retry(self):
        self.db.execute("""CREATE TEMP TRIGGER fail_receipt BEFORE INSERT ON specialist_rounds
            WHEN json_extract(NEW.body,'$.event.preview') IS NOT NULL
            BEGIN SELECT RAISE(ABORT,'receipt failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            lead.apply(self.db,self.preview,self.raw)
        self.assertEqual(lead.packet(self.db,'x',self.ids),self.preview)
        self.db.execute('DROP TRIGGER fail_receipt')
        receipt=lead.apply(self.db,self.preview,self.raw)
        self.assertEqual(lead.apply(self.db,self.preview,self.raw),receipt)

    def test_change_flags_follow_source_versions_context_and_prerequisite(self):
        items={k:dict(kind='finding',text=k,refs=[ref]) for k,ref in
               [('prior','a'),('target','b'),('context','c')]}
        ws.seed(self.db,'y','1','q',dict(a='A',b='B',c='C'),items)
        def work(target,refs,**kwargs):
            p=ws.task(self.db,'y','data',target,refs,'check',**kwargs)
            return ws.submit(self.db,p,{},refs=refs,proposal='proposal')['id']
        prior=work('prior',['a'])
        head=ws.decide(self.db,'y',parent=ws.view(self.db,'y')['head'],work_id=prior,
                       outcome='maintain',reason='supported')
        wid=work('target',['a','b','c'],after=prior,context=['context'])
        def flags():
            row=lead.packet(self.db,'y',[wid])['changes'][0]
            return tuple(row[k] for k in ('source_changed','context_changed','upstream_changed'))
        def change(ref,value):
            ws.correct_source(self.db,'y',parent=ws.view(self.db,'y')['head'],ref=ref,value=value,reason='edit')
        self.assertEqual(flags(),(False,False,False))
        change('b','different')
        change('b','B')
        self.assertEqual(flags(),(True,False,False))
        change('c','new context input')
        self.assertEqual(flags(),(True,True,False))
        change('a','new upstream input')
        self.assertEqual(flags(),(True,True,True))
