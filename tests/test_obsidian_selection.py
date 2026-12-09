"""Regression checks for evidence admission and recoverable dependency delivery."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.obsidian_market import selection, vault


PROJECT = Path(__file__).resolve().parents[1]


def material(identity='N1', kind='news', refs=None):
    return dict(id=identity, version='v1', kind=kind, zone='market', title=identity,
                time='2026-11-29T12:00:00+08:00', body='项目正式商业投产，利用率20%，尚未达产。',
                references=refs or [], status='succeeded', synthetic=True,
                metadata={'source_id':'synthetic/issuer'})


class SelectionTest(unittest.TestCase):
    def setUp(self):
        self.parent = PROJECT / '_tmp/knowledge-selection'
        self.parent.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=self.parent)
        self.root = Path(self.temporary.name)
        self.focus = [{'id':'chip','kind':'topic','scope':'半导体项目阶段'}]
        vault.atomic_json(self.root/'selection-focus.json', {'focus':self.focus})
        vault.atomic_json(self.root/'vault.json', {'zones':[dict(name='Serendipity',
            input='入口区/Serendipity',content='分区/Serendipity',pages=[],skills=[])]})

    def tearDown(self):
        assert self.root.resolve().is_relative_to(self.parent.resolve())
        self.temporary.cleanup()

    def packet(self, item=None):
        item = item or material()
        return dict(policy_version=selection.POLICY_VERSION,focus=self.focus,material=item,
                    source_materials=[],judgment=dict(status='valuable',focus_ids=['chip'],
                    value_kind='stage_change',reason='主体进入商业投产阶段，仍未达产。',
                    evidence=[dict(start=0,end=8,quote=item['body'][:8])]))

    def test_queue_freezes_event_then_requires_judgment(self):
        from scripts.obsidian_market import selection_queue as queue
        packet=self.packet()
        first=queue.enqueue(self.root,packet['material'],workflow_context={'trigger':'normal_news'})
        self.assertEqual(first['status'],'queued')
        self.assertFalse((self.root/'入口区').exists())
        again=queue.enqueue(self.root,packet['material'],workflow_context={'trigger':'cached_news'})
        self.assertEqual(first['candidate_id'],again['candidate_id'])
        self.assertTrue(again['duplicate'])
        pending=queue.pending(self.root)
        self.assertEqual(pending[0]['packet']['workflow_context']['trigger'],'normal_news')
        result=queue.submit(self.root,first['candidate_id'],packet['judgment'])
        self.assertEqual(result['outcome'],'deliver')
        self.assertEqual(queue.pending(self.root),[])

    def test_queue_corruption_does_not_hide_independent_work(self):
        from scripts.obsidian_market import selection_queue as queue
        first=queue.enqueue(self.root,material('A'))
        second=queue.enqueue(self.root,material('B'))
        path=self.root/first['path']
        value=json.loads(path.read_text(encoding='utf-8'))
        value['packet']['material']['body']='改写冻结正文'
        path.write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
        rows=queue.pending(self.root)
        self.assertEqual(len(rows),2)
        broken=next(row for row in rows if row['candidate_id']==first['candidate_id'])
        self.assertIsNone(broken['packet'])
        self.assertEqual(broken['result']['reason'],'candidate_snapshot_invalid')
        with self.assertRaisesRegex(ValueError,'candidate_snapshot_changed'):
            queue.submit(self.root,first['candidate_id'],self.packet()['judgment'])
        self.assertEqual(queue.submit(self.root,second['candidate_id'],self.packet()['judgment'])['outcome'],'deliver')

    def test_queue_research_keeps_frozen_original_and_independent_files(self):
        from scripts.obsidian_market import selection_queue as queue
        source=material('BASIS')
        packet=self.packet(material('R1','research',[{'id':'BASIS','version':'v1'}]))
        packet['judgment']['value_kind']='new_mechanism'
        first=queue.enqueue(self.root,packet['material'],source_materials=[source])
        source['version']='v2';source['body']='当前数据库后来版本'
        self.assertEqual(queue.submit(self.root,first['candidate_id'],packet['judgment'])['outcome'],'deliver')
        stored=selection.existing(self.root,{'id':'BASIS','version':'v1'})
        self.assertEqual(stored['body'],material('BASIS')['body'])
        self.assertIsNone(selection.existing(self.root,{'id':'BASIS','version':'v2'}))

    def test_news_scope_value_and_quote(self):
        packet=self.packet()
        result=selection.screen(self.root,packet)
        self.assertEqual(result['outcome'],'deliver')
        self.assertFalse(result['deliveries'][0]['duplicate'])
        replay=selection.screen(self.root,packet)
        self.assertTrue(replay['deliveries'][0]['duplicate'])
        for status, outcome in [('no_value','skip'),('insufficient','hold')]:
            changed=deepcopy(packet)
            changed['judgment']['status']=status
            self.assertEqual(selection.screen(self.root,changed)['outcome'],outcome)
        bad=deepcopy(packet)
        bad['judgment']['evidence'][0]['quote']='原文不存在'
        self.assertEqual(selection.screen(self.root,bad)['reason'],'quote_not_in_material')
        bad=deepcopy(packet)
        bad['judgment']['evidence']=[dict(start=0,end=1000,quote=bad['material']['body'])]
        self.assertEqual(selection.screen(self.root,bad)['reason'],'quote_not_in_material')

    def test_enabled_topic_without_core_page_and_unknown(self):
        packet=self.packet()
        packet['material']['metadata']['navigation']='unknown'
        self.assertEqual(selection.screen(self.root,packet)['outcome'],'deliver')
        packet['judgment']['focus_ids']=[]
        self.assertEqual(selection.screen(self.root,packet)['reason'],'outside_enabled_focus')
        packet['material']['metadata']['collected']=True
        self.assertEqual(selection.screen(self.root,packet)['reason'],'explicit_collection')
        ledger=list((self.root/'state/selection-collections').glob('*.json'))
        self.assertEqual(json.loads(ledger[0].read_text(encoding='utf-8'))['retention'],'permanent')
        self.assertEqual(len(list((self.root/'入口区/Serendipity').glob('*.md'))),1)
        packet['material']['metadata']['text_kind']='summary'
        self.assertEqual(selection.screen(self.root,packet)['reason'],'collected_full_text_required')

    def test_research_exact_source_late_and_two_answers(self):
        source=material('BASIS')
        research=material('R1','research',[{'id':'BASIS','version':'v1'}])
        packet=self.packet(research)
        packet['judgment']['value_kind']='new_mechanism'
        newer=deepcopy(source);newer['version']='v2';newer['body']='后来版本'
        packet['source_materials']=[newer]
        self.assertEqual(selection.screen(self.root,packet)['reason'],'exact_research_source_missing')
        self.assertFalse((self.root/'入口区').exists())
        packet['source_materials']=[source,newer]
        result=selection.screen(self.root,packet)
        self.assertEqual(result['outcome'],'deliver')
        self.assertEqual(result['dependencies'][0]['version'],'v1')
        packet['material']['id']='R2'
        self.assertEqual(selection.screen(self.root,packet)['outcome'],'deliver')
        self.assertEqual(len(list((self.root/'入口区/Serendipity').glob('*.md'))),3)
        self.assertIsNone(selection.existing(self.root,{'id':'BASIS','version':'v2'}))

    def test_source_set_is_validated_before_publication(self):
        research=material('R1','research',[{'id':'A','version':'v1'},{'id':'B','version':'v1'}])
        packet=self.packet(research);packet['judgment']['value_kind']='evidence_comparison'
        packet['source_materials']=[material('A')]
        self.assertEqual(selection.screen(self.root,packet)['outcome'],'hold')
        self.assertFalse((self.root/'入口区').exists())

    def test_partial_write_retry_and_original_collision(self):
        packet=self.packet(material('R1','research',[{'id':'BASIS','version':'v1'}]))
        packet['judgment']['value_kind']='new_mechanism'
        packet['source_materials']=[material('BASIS')]
        publish=vault.publish
        def interrupted(root,item):
            if item['kind']=='research':
                raise OSError('synthetic interruption after basis publication')
            return publish(root,item)
        with patch.object(vault,'publish',side_effect=interrupted):
            result=selection.screen(self.root,packet)
        self.assertEqual(result['outcome'],'hold')
        self.assertEqual(len(result['dependencies']),1)
        self.assertEqual(selection.screen(self.root,packet)['outcome'],'deliver')
        self.assertEqual(len(list((self.root/'入口区/Serendipity').glob('*.md'))),2)
        packet['source_materials'][0]['body']='同版被篡改'
        self.assertEqual(selection.screen(self.root,packet)['error'],'source_version_collision')

    def test_notices_follow_history_after_focus_change(self):
        source=material()
        vault.publish(self.root,source)
        original=vault.read(self.root,'入口区/Serendipity/N1--v1.md')
        for notice_type in ['correction','withdrawal']:
            notice=material(notice_type,'notice',[{'id':'N1','version':'v1'}])
            notice['metadata']['notice_type']=notice_type
            packet=self.packet(notice);packet['judgment']['focus_ids']=[]
            packet['judgment']['value_kind']='correction'
            result=selection.screen(self.root,packet)
            self.assertEqual(result['reason'],'follow_previously_delivered_version')
        self.assertEqual(vault.read(self.root,'入口区/Serendipity/N1--v1.md'),original)
        packet['material']['metadata'].pop('source_id')
        self.assertEqual(selection.screen(self.root,packet)['outcome'],'hold')

    def test_failed_unversioned_and_forbidden_roots(self):
        packet=self.packet(material('R1','research'))
        packet['judgment']['value_kind']='meaningful_boundary'
        self.assertEqual(selection.screen(self.root,packet)['reason'],'research_source_version_required')
        for status in ['failed','running']:
            packet['material']['status']=status
            self.assertEqual(selection.screen(self.root,packet)['outcome'],'skip')
        with self.assertRaisesRegex(ValueError,'synthetic_isolation_required'):
            selection.screen(Path('D:/个人知识库'),packet)
        packet['material']['synthetic']=False
        with self.assertRaisesRegex(ValueError,'synthetic_material_required'):
            selection.screen(self.root,packet)


if __name__ == '__main__':
    unittest.main()
