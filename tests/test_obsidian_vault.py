import json
from pathlib import Path
import shutil
import unittest
import uuid
from scripts.obsidian_market import vault


class VaultTests(unittest.TestCase):
    def setUp(self):
        self.root = Path('_tmp/vault-tests') / uuid.uuid4().hex
        self.root.mkdir(parents=True)
        self.zone = {'name':'Serendipity','input':'入口区/Serendipity','content':'分区/Serendipity','pages':['长期页/asset.md','长期页/chain.md'],'skills':[]}
        vault.atomic_json(self.root/'vault.json', {'zones':[self.zone]})
        self.asset = '分区/Serendipity/长期页/asset.md'
        self.chain = '分区/Serendipity/长期页/chain.md'
        for p, flag in [(self.asset,False),(self.chain,True)]:
            vault.write(self.root,p,'---\n更新需审核: '+str(flag).lower()+'\n---\n<!-- maintained:start -->\n旧判断\n<!-- maintained:end -->\n用户手写\n')
        self.material = {'id':'N1','version':'v1','kind':'news','zone':'market','title':'合成公告','time':'2026-11-29T12:00:00+08:00','body':'合成正文','references':[],'status':'succeeded','synthetic':True,'collected':True,'retention':'permanent'}

    def tearDown(self):
        resolved=self.root.resolve()
        assert resolved.is_relative_to(Path('_tmp/vault-tests').resolve())
        shutil.rmtree('\\\\?\\'+str(resolved))

    def decision(self,batch,paths):
        return {'batch_id':batch['batch_id'],'item_id':batch['items'][0]['item_id'],'outcome':'updated','reason':'原件支持更新','patches':[{'path':p,'before':'\n旧判断\n','after':'\n新判断\n','reason':'阶段变化'} for p in paths]}

    def test_publish_frozen_inventory_stable_sources_and_ignore_unregistered(self):
        first=vault.publish(self.root,self.material)
        self.assertFalse(first['duplicate'])
        self.assertTrue(vault.publish(self.root,self.material)['duplicate'])
        vault.write(self.root,'入口区/散件.md','秘密')
        vault.write(self.root,'入口区/其他/原件.md','秘密')
        batch=vault.begin(self.root)
        self.assertEqual(len(batch['items']),1)
        source=batch['items'][0]['source']
        self.assertEqual(vault.parse(vault.read(self.root,source))['retention'],'permanent')
        vault.publish(self.root,{**self.material,'id':'N2'})
        self.assertEqual(vault.begin(self.root)['batch_id'],batch['batch_id'])
        self.assertEqual(len(vault.begin(self.root)['items']),1)

    def test_direct_write_review_and_retry(self):
        vault.publish(self.root,self.material)
        batch=vault.begin(self.root)
        decision=self.decision(batch,[self.asset,self.chain])
        result=vault.decide(self.root,decision)
        self.assertEqual(result['operations'][self.asset],'applied')
        self.assertEqual(result['operations'][self.chain],'awaiting_review')
        self.assertIn('用户手写',vault.read(self.root,self.asset))
        self.assertIn('旧判断',vault.read(self.root,self.chain))
        mtime=(self.root/self.asset).stat().st_mtime_ns
        self.assertEqual(vault.decide(self.root,decision),result)
        vault.review(self.root,result['proposal'],'accept')
        self.assertIn('新判断',vault.read(self.root,self.chain))
        vault.review(self.root,result['proposal'],'accept')
        self.assertEqual((self.root/self.asset).stat().st_mtime_ns,mtime)
        self.assertEqual(vault.begin(self.root)['items'],[])

    def test_handwriting_conflict_and_reject(self):
        vault.publish(self.root,self.material)
        result=vault.decide(self.root,self.decision(vault.begin(self.root),[self.chain]))
        text=vault.read(self.root,self.chain)+'新增手写\n'
        vault.write(self.root,self.chain,text)
        journal=vault.review(self.root,result['proposal'],'accept')
        self.assertEqual(journal['operations'][self.chain],'conflict')
        self.assertEqual(vault.read(self.root,self.chain),text)

    def test_reject_and_interrupted_result_recovery(self):
        vault.publish(self.root,self.material)
        batch=vault.begin(self.root)
        decision=self.decision(batch,[self.asset,self.chain])
        result=vault.decide(self.root,decision)
        # Reproduce process death after page/journal, before terminal item receipt.
        (self.root/('state/vault-items/'+decision['item_id']+'.json')).unlink()
        mtime=(self.root/self.asset).stat().st_mtime_ns
        resumed=vault.decide(self.root,decision)
        self.assertEqual((self.root/self.asset).stat().st_mtime_ns,mtime)
        rejected=vault.review(self.root,resumed['proposal'],'reject')
        self.assertEqual(rejected['status'],'rejected')
        self.assertIn('旧判断',vault.read(self.root,self.chain))
        self.assertEqual(vault.inspect(self.root,batch['batch_id'])['results'][decision['item_id']]['status'],'rejected')
        vault.publish(self.root,{**self.material,'id':'N2'})
        self.assertEqual(len(vault.begin(self.root)['items']),1)

    def test_frozen_source_change_blocks_decision_and_approval(self):
        vault.publish(self.root,self.material)
        batch=vault.begin(self.root)
        item=batch['items'][0]
        original=vault.read(self.root,item['source'])
        vault.write(self.root,item['source'],original.replace('合成正文','伪造正文'))
        with self.assertRaisesRegex(ValueError,'frozen_source_changed'):
            vault.decide(self.root,self.decision(batch,[self.asset]))
        vault.write(self.root,item['source'],original)
        result=vault.decide(self.root,self.decision(batch,[self.chain]))
        vault.write(self.root,item['source'],original.replace('合成正文','再次伪造'))
        with self.assertRaisesRegex(ValueError,'frozen_source_changed'):
            vault.review(self.root,result['proposal'],'accept')
        self.assertIn('旧判断',vault.read(self.root,self.chain))

    def test_conflicted_refresh_requires_new_approval(self):
        vault.publish(self.root,self.material)
        batch=vault.begin(self.root)
        result=vault.decide(self.root,self.decision(batch,[self.chain]))
        original_proposal=vault.read(self.root,result['proposal'])
        current=vault.read(self.root,self.chain).replace('旧判断','手写修正判断')
        vault.write(self.root,self.chain,current)
        old=vault.review(self.root,result['proposal'],'accept')
        self.assertEqual(old['status'],'conflicted')
        new=self.decision(batch,[self.chain])
        new['replaces_proposal']=result['proposal']
        new['patches'][0]['before']='\n手写修正判断\n'
        new['patches'][0]['after']='\n保留修正并增加出处\n'
        fresh=vault.decide(self.root,new)
        self.assertEqual(fresh['status'],'awaiting_review')
        self.assertEqual(vault.read(self.root,self.chain),current)
        self.assertEqual(vault.read(self.root,result['proposal']),original_proposal)
        self.assertEqual(vault.decide(self.root,new),fresh)
        accepted=vault.review(self.root,fresh['proposal'],'accept')
        self.assertEqual(accepted['status'],'completed')
        self.assertIn('用户手写',vault.read(self.root,self.chain))

    def test_long_path_publication(self):
        import os
        longroot=self.root / ('a'*40) / ('b'*40)
        longroot.mkdir(parents=True)
        vault.atomic_json(longroot/'vault.json',{'zones':[self.zone]})
        material={**self.material,'id':'research_'+('c'*24),'version':'d'*64}
        result=vault.publish(longroot,material)
        self.assertGreater(len(str((longroot/result['path']).absolute())),260)
        self.assertEqual(vault.parse(vault.read(longroot,result['path']))['body'],material['body'])
        self.assertTrue(vault.publish(longroot,material)['duplicate'])

    def test_crlf_and_mixed_handwriting_bytes_preserved(self):
        raw=('---\r\n更新需审核: false\r\n---\r\n'+vault.START+'\r\n旧判断\r\n'+vault.END+'\r\n用户手写\n混合换行\r\n').encode('utf-8')
        (self.root/self.asset).write_bytes(raw)
        vault.publish(self.root,self.material)
        result=vault.decide(self.root,self.decision(vault.begin(self.root),[self.asset]))
        changed=(self.root/self.asset).read_bytes()
        self.assertEqual(changed.split(vault.START.encode())[0],raw.split(vault.START.encode())[0])
        self.assertEqual(changed.split(vault.END.encode())[1],raw.split(vault.END.encode())[1])
        self.assertIn('新判断\r\n'.encode(),changed)
        self.assertEqual(result['status'],'completed')

    def test_version_and_path_rejected(self):
        vault.publish(self.root,self.material)
        with self.assertRaises(ValueError):vault.publish(self.root,{**self.material,'body':'different'})
        decision=self.decision(vault.begin(self.root),['../outside.md'])
        with self.assertRaises(ValueError):vault.decide(self.root,decision)


if __name__=='__main__':unittest.main()

