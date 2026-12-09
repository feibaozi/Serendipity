"""Read-only checks of explicit candidate files and public pilot evidence."""
from pathlib import Path
import hashlib,json,re

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[3]
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def checked(relative):
    path=(PROJECT/relative).resolve()
    if not path.is_relative_to(PROJECT):
        raise ValueError('Path outside project')
    if any(part.casefold()=='private' for part in path.parts):
        raise ValueError('Private path forbidden')
    return path
manifest=json.loads((HERE/'manifest.json').read_text('utf8'))
for group in ('files','evidence'):
    for item in manifest[group]:
        assert sha(checked(item['path']))==item['sha256'],item['path']
links=0
for item in manifest['files']:
    path=checked(item['path'])
    if path.suffix!='.md':
        continue
    for target in re.findall(r'\]\(([^)]+)\)',path.read_text('utf8')):
        if target.startswith(('https://','http://','#')):
            continue
        relative=target.strip('<>').split('#')[0]
        destination=(path.parent/relative).resolve()
        assert destination.is_relative_to(PROJECT),target
        assert not any(p.casefold()=='private' for p in destination.parts),target
        assert destination.exists(),(path,target)
        links+=1
pilot=PROJECT/'v2/docs/audits/2026-12-03-pdf-clipper'
root=pilot/'PDF剪藏试点'
delivery=json.loads((pilot/'交付清单.json').read_text('utf8'))
assert sha(root/delivery['folder']/'原件.pdf')==delivery['pdf_sha256']
assert sha(root/delivery['folder']/'WebClipper导出.md')==delivery['clipper_sha256']
assert (HERE/'skills/input/SKILL.md').read_bytes()==(root/'分区/Serendipity/skills/input/SKILL.md').read_bytes()
manual=PROJECT/'v2/docs/audits/2026-12-03-clipper-manual'
handoff=json.loads((manual/'接手核验.json').read_text('utf8'))
assert handoff['passed'] and handoff['input_count']==handoff['completed_count']==6
assert handoff['remaining']==0
program=json.loads((manual/'程序核验.json').read_text('utf8'))
manual_root=checked(str(Path(program['root']).relative_to(PROJECT)))
assert (HERE/'skills/input/SKILL.md').read_bytes()==(manual_root/'分区/Serendipity/skills/input/SKILL.md').read_bytes()
for relative,expected in program['fixed_files'].items():
    assert sha(manual_root/relative)==expected,relative
daily=PROJECT/'v2/docs/audits/2026-12-03-clipper-real-correction'
day_handoff=json.loads((daily/'接手核验.json').read_text('utf8'))
assert day_handoff['passed'] and day_handoff['inputs']==day_handoff['completed']==3
day_program=json.loads((daily/'程序核验.json').read_text('utf8'))
day_root=checked(str(Path(day_program['root']).relative_to(PROJECT)))
assert (HERE/'skills/input/SKILL.md').read_bytes()==(day_root/'分区/Serendipity/skills/input/SKILL.md').read_bytes()
for relative,expected in day_program['fixed_files'].items():
    assert sha(day_root/relative)==expected,relative
review=json.loads((day_root/'分区/Serendipity/维护记录/只读复核-98ff4f87594148779af06feb51ab106c.json').read_text('utf8'))
assert review['results']['items_checked']==review['results']['items_passed']==3
assert review['boundary']['current_scope_compliant']
positive=PROJECT/'v2/docs/audits/2026-12-03-clipper-positive'
acceptance=json.loads((positive/'开发验收.json').read_text('utf8'))
assert acceptance['passed'] and acceptance['awaiting_review'] and not acceptance['accepted']
positive_root=positive/'隔离工作库'
assert (HERE/'skills/input/SKILL.md').read_bytes()==(positive_root/'分区/Serendipity/skills/input/SKILL.md').read_bytes()
baseline=json.loads((positive/'冻结基线.json').read_text('utf8'))
adoption=PROJECT/'v2/docs/audits/2026-12-03-copper-adoption'
adopted=json.loads((adoption/'采纳核验.json').read_text('utf8'))
grant=json.loads((adoption/'授权与基准.json').read_text('utf8'))
approved=json.loads((positive_root/adopted['proposal']).read_text('utf8'))
assert adopted['passed'] and adopted['accepted'] and adopted['exact_proposed_after']
assert grant['proposal']==adopted['proposal']
assert grant['proposal_sha256']==sha(positive_root/adopted['proposal'])
assert len(approved['operations'])==1
op=approved['operations'][0]
assert op['path']=='分区/Serendipity/长期页/资产/铜.md'
# The frozen Windows page used CRLF; proposal text is normalized to LF.
assert hashlib.sha256(op['before'].replace('\n','\r\n').encode('utf8')).hexdigest()==grant['before_sha256']
assert grant['before_sha256']==baseline['pages']['长期页/资产/铜.md']['sha256']
jump=PROJECT/'v2/docs/audits/2026-12-03-pdf-page-jump'
link_fix=json.loads((jump/'链接修复.json').read_text('utf8'))
assert link_fix['path']==op['path'] and link_fix['before_sha256']==adopted['after_sha256']
assert link_fix['only_destination_changed']
assert (positive_root/op['path']).read_text('utf8')==op['after'].replace(link_fix['old'],link_fix['new'])
assert sha(positive_root/op['path'])==link_fix['after_sha256']
assert json.loads((jump/'定向核验.json').read_text('utf8'))['passed']
assert json.loads((jump/'界面核验.json').read_text('utf8'))['passed']
post_ui=json.loads((adoption/'界面后核验.json').read_text('utf8'))
assert post_ui['passed'] and post_ui['after_sha256']==adopted['after_sha256']
for relative,record in baseline['pages'].items():
    if '分区/Serendipity/'+relative==op['path']:
        assert '<!-- maintained:start -->' in op['before'] and '<!-- maintained:end -->' in op['after']
        assert op['before'].partition('<!-- maintained:start -->')[0]==op['after'].partition('<!-- maintained:start -->')[0]
        assert op['before'].partition('<!-- maintained:end -->')[2]==op['after'].partition('<!-- maintained:end -->')[2]
        history=op['before'].partition('## 历史判断留存（隔离基线预置）')[2].partition('<!-- maintained:end -->')[0]
        assert history and history in op['after']
        assert adopted['handwritten_and_history_preserved']
    else:
        assert sha(positive_root/'分区/Serendipity'/relative)==record['sha256']
for relative,expected in baseline['source_files'].items():
    assert sha(positive_root/relative)==expected
path_record=json.loads((positive_root/'分区/Serendipity/维护记录/4335f152838c48dd9a33e0b34f5b7206-路径执行记录.json').read_text('utf8'))
assert all(not item['recursive'] and item['path']=='入口区/Serendipity' for item in path_record['direct_enumeration'])
assert all('private' not in path.replace('\\','/').lower().split('/') for path in path_record['direct_read_paths'])
semantics=json.loads((positive/'语义复核.json').read_text('utf8'))
assert semantics['passed']
source_review=PROJECT/'v2/docs/audits/2026-12-03-copper-source-review'
final=json.loads((source_review/'最终核验.json').read_text('utf8'))
assert final['passed'] and final['status']=='awaiting_review' and not final['accepted']
assert final['inventory']=='pending_verification' and final['price']=='cross_published_numeric_match'
proposal=json.loads((positive_root/final['current_proposal']).read_text('utf8'))
item_path=positive_root/'state/vault-items'/(proposal['decision']['item_id']+'.json')
current=json.loads(item_path.read_text('utf8'))
assert adopted['proposal']==final['current_proposal']
assert current['proposal']==final['current_proposal'] and current['status']=='completed'
assert all(state=='applied' for state in current['operations'].values())
assert json.loads((adoption/'界面核验.json').read_text('utf8'))['passed']
assert json.loads((source_review/'守卫核验.json').read_text('utf8'))['passed']
for entry in json.loads((source_review/'补充原件清单.json').read_text('utf8')):
    assert sha(checked(entry['path']))==entry['sha256']
result=dict(passed=True,candidate_files=len(manifest['files']),evidence_files=len(manifest['evidence']),local_links=links,skill_synced=True,pdf_and_export_preserved=True,formal_deployed=False,manual_import_handoff_verified=True,daily_real_correction_verified=True,initial_maintenance_path_compliance=False,readonly_review_path_compliance=True,historical_pending_proposal_verified=True,isolated_adoption_verified=True,positive_path_record_verified=True,current_source_review_verified=True,inventory_pending=True,price_publication_value_matched=True,historical_pdf_initial_jump_exact=False,pdf_initial_jump_exact=True,pdf_original_manually_located=False)
(HERE/'verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),'utf8')
print(json.dumps(result,ensure_ascii=False))
