import unittest
from unittest.mock import Mock

from app.research_lab.entry_review import prepare, route


class EntryReviewTests(unittest.TestCase):
    def setUp(self):
        self.src=dict(project_id='prior',approval_id='approved-old',attempt_id='run',fingerprint='fp')
        self.reader=Mock(return_value=dict(provenance=dict(**self.src,artifacts={'samples.parquet':'detail-hash'}),
                                           result={'count':3,'absent':None}))

    def entry(self, project, mode, text='问题', **kw):
        return prepare(None,project,mode,text,reader=self.reader,**kw)

    def judgment(self,e,**kw):
        return dict(dict(binding=e['binding'],unit='设备日',covered='',remaining='仍未判明',
                         refs=[],basis='none',needs_new_calculation=None),**kw)

    def test_independent_does_not_read_history_even_for_identical_words(self):
        a=self.entry('new','independent')
        b=self.entry('other','independent')
        self.reader.assert_not_called()
        out=route(a,self.judgment(a))
        self.assertFalse(out['route']['authorized_to_execute'])
        with self.assertRaises(ValueError):
            route(b,self.judgment(a))

    def test_wrong_followup_or_changed_run_rejected(self):
        with self.assertRaises(ValueError):
            self.entry('new','followup',selected=self.src)
        self.reader.assert_not_called()
        with self.assertRaises(ValueError):
            self.entry('prior','followup',selected=dict(self.src,attempt_id='other'))
        a=self.entry('prior','followup',selected=self.src)
        b=self.entry('prior','followup','下一问',selected=self.src)
        with self.assertRaises(ValueError):
            route(b,self.judgment(a))

    def test_reference_does_not_transfer_ownership_or_authority(self):
        e=self.entry('new','independent',reference=self.src)
        self.reader.assert_called_once_with(None,'prior','approved-old')
        j=self.judgment(e,covered='报告有三项',remaining='',refs=['result.json#/count'],
                        basis='report',needs_new_calculation=False)
        out=route(e,j)
        self.assertEqual((out['project'],out['route']['branch'],out['provenance']['project_id']),('new','new','prior'))
        self.assertEqual(out['route']['action'],'read_existing')
        self.assertFalse(out['route']['authorized_to_execute'])
        for ref in ('result.json#/absent','result.json#/unknown','samples.parquet'):
            with self.assertRaises(ValueError):
                route(e,dict(j,refs=[ref]))

    def test_reviewed_detail_does_not_become_published_finding_or_compute_permission(self):
        e=self.entry('prior','followup',selected=self.src)
        j=self.judgment(e,covered='明细已核对',refs=['samples.parquet'],basis='checked_detail',
                        needs_new_calculation=True)
        out=route(e,j)
        self.assertEqual(out['route']['readable']['refs'],['samples.parquet'])
        self.assertEqual(out['route']['remaining'],j['remaining'])
        self.assertTrue(out['review']['needs_new_calculation'])
        self.assertEqual(out['route']['action'],'review_inputs')
        self.assertFalse(out['route']['authorized_to_execute'])
        with self.assertRaises(ValueError):
            route(e,dict(j,remaining=''))
