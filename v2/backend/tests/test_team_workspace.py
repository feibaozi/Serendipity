import sqlite3
import unittest

from app.research_lab import team_workspace as ws


class Notebook(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        ws.initialize(self.db)
        self.p='fixture'
        items={k: dict(kind=t,text=v,refs=[k]) for k,t,v in (
            ('brief','confirmed','Two results'),('east','open','Unknown mapping'),
            ('west','open','Unknown coverage'))}
        ws.seed(self.db,self.p,'v1','How?',{'brief':'Two results','east':'E0','west':'W0'},items)

    def task(self, role='data',target='east',refs=None,**kw):
        return ws.task(self.db,self.p,role,target,[target] if refs is None else refs,'review',**kw)

    def submit(self,p,**kw):
        return ws.submit(self.db,p,{'note':'observed'},refs=[p['target']],proposal='local proposal',**kw)

    def state(self):
        return ws.view(self.db,self.p)

    def decide(self,w,outcome,**kw):
        return ws.decide(self.db,self.p,parent=self.state()['head'],work_id=w['id'],outcome=outcome,
                         reason='checked locally',**kw)

    def test_independent_and_sequential(self):
        east=self.task()
        west=self.task('method','west')
        w=self.submit(east)
        with self.assertRaises(ValueError):self.task('method',after=w['id'])
        self.submit(west)
        self.decide(w,'adopt',text='mapping checked',kind='finding')
        p=self.task('method',after=w['id'])
        self.assertEqual(p['upstream']['id'],w['id'])
        self.assertEqual(p['item']['text'],'mapping checked')
        self.assertEqual(self.task()['previous'][0]['disposition'],'adopt')
        self.assertEqual(self.submit(east),w)
        self.assertEqual(self.state()['seq'],4)

    def test_source_change_targets_and_stale_submissions(self):
        e,w=self.task(),self.task('method','west')
        h=self.state()['head']
        ws.correct_source(self.db,self.p,parent=h,ref='east',value='E1',reason='new version')
        self.assertTrue(self.state()['items']['east']['needs_review'])
        self.assertNotIn('needs_review',self.state()['items']['west'])
        with self.assertRaises(ValueError):self.submit(e)
        self.submit(w)
        self.assertEqual(self.task()['materials'],{'east':'E1'})

    def test_user_clarification_and_protected_scope(self):
        w=self.submit(self.task(target='brief'))
        with self.assertRaises(ValueError):self.decide(w,'adopt',text='private opinion')
        self.decide(w,'reject')
        with self.assertRaises(ValueError):self.task(context=['brief'])
        p=self.task(context=['brief'],refs=['east','brief'])
        h=self.state()['head']
        args=dict(parent=h,target='brief',answer='Two results by room',ref='turn2',affected=['east'])
        new=ws.clarify(self.db,self.p,**args)
        self.assertEqual(new,ws.clarify(self.db,self.p,**args))
        with self.assertRaises(ValueError):self.submit(p)
        self.assertNotIn('needs_review',self.state()['items']['west'])
        self.assertEqual(self.state()['question'],'How?')

    def test_partial_failure_and_noop(self):
        p=self.task()
        failed=self.submit(p,status='failed')
        with self.assertRaises(ValueError):self.decide(failed,'adopt',text='not evidence')
        self.decide(failed,'defer')
        old=self.state()['head']
        self.assertEqual(self.submit(self.task(),status='failed')['id'],failed['id'])
        self.assertEqual(self.state()['head'],old)
        self.assertEqual(self.state()['items']['east']['kind'],'open')

    def test_attach_new_source_only_to_explicit_targets(self):
        west=self.submit(self.task(target='west',context=['east'],refs=['west','east']))
        self.decide(west,'adopt',text='reviewed with east context')
        before=self.state()
        args=dict(parent=before['head'],ref='E1',value='additional observation',targets=['east'],reason='arrived')
        for overrides in (dict(ref='east'),dict(targets=['east','brief']),dict(targets=[]),
                          dict(targets=['missing']),dict(parent='stale')):
            with self.assertRaises(ValueError):ws.attach_source(self.db,self.p,**(args|overrides))
        self.assertEqual(self.state(),before)
        receipt=ws.attach_source(self.db,self.p,**args)
        attached=self.state()
        self.assertEqual(attached['sources'],before['sources']|{'E1':args['value']})
        self.assertEqual(attached['items']['east'],before['items']['east']|
                         dict(refs=['E1','east'],needs_review=True,revision=receipt))
        self.assertEqual(attached['items']['west'],before['items']['west']|
                         dict(needs_review=True,revision=receipt))
        self.assertEqual(attached['items']['brief'],before['items']['brief'])
        with self.assertRaises(ValueError):self.task()
        self.task(refs=['east','E1'])
        self.submit(self.task(target='brief'))
        later=self.state()
        self.assertEqual(ws.attach_source(self.db,self.p,**args),receipt)
        with self.assertRaises(ValueError):
            ws.attach_source(self.db,self.p,**(args|dict(parent=later['head'],value='conflict')))
        self.assertEqual(self.state(),later)
