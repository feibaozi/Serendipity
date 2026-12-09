"""Build the read-only approval preview using project snapshots and pinned inputs."""
from pathlib import Path, PureWindowsPath
import difflib, hashlib, json, sys
C=Path(__file__).resolve().parent
P=C.parents[3]
sys.path.insert(0,str(P))
from scripts.obsidian_market import clipper, vault
A=P/'v2/docs/audits/2026-12-03-clipper-deployment-plan'
A.mkdir(exist_ok=True)
old=C.parent/'2026-11-29-personal-knowledge-candidate/vault'
zone='分区/Serendipity/'
read=lambda f:json.loads(f.read_text('utf8'))
def put(f,v): f.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n','utf8')
sha=lambda b:hashlib.sha256(b).hexdigest()
req=P/'v2/docs/audits/2026-12-03-clipper-manual/最终公开输入/PDF.json'
q=read(req)
folder,files,m=clipper.prepare(A/'预检',q)
entry='入口区/Serendipity/'+m['id']+'--'+m['version']+'.md'
item=vault.sha(entry+'\n'+vault.material_text(m))
z=read(old/'vault.json')['zones'][0]
add={zone+'README.md':'手动收藏公开新闻和 PDF 的步骤见 [[维护规范/网页和PDF收藏]]。根入口为 [[入口区/Serendipity]]。',zone+'skills/input/SKILL.md':'手动收藏件按 [[维护规范/网页和PDF收藏]] 接手。核对固定剪藏、附件、发表日期和捕获范围。同版复用，来源更正另建版本并关联旧版。先核原句，再自主判断。四份重点正文的新差异提交用户审核。'}
patch=[]; baseline={}
for name,line in add.items():
    f=old/name; prior=f.read_text('utf8')
    baseline[name]=sha(f.read_bytes())
    patch.extend(difflib.unified_diff(prior.splitlines(True),(prior.rstrip()+'\n\n'+line+'\n').splitlines(True),'a/'+name,'b/'+name))
guide='维护规范/网页和PDF收藏.md'
patch.extend(difflib.unified_diff([], (C/'日常收藏.md').read_text('utf-8-sig').splitlines(True),'/dev/null','b/'+guide))
(C/'部署差异.patch').write_text(''.join(patch),'utf8')
pages=[zone+x for x in z['pages']]
docs=['README.md','AGENTS.md','vault.json',zone+'README.md','维护规范/一轮维护.md','维护规范/工具用法.md']+[zone+x for x in z['skills']]+pages
fixed={folder+'/'+name:sha(data) for name,data in files.items()}
source=zone+'来源/'+entry.split('/')[-1]
record=dict(root='D:/个人知识库',enabled=False,schedule=False,limit=dict(news=1,pdf=1),project_input_sha256={str(f.relative_to(P)):sha(f.read_bytes()) for f in [req,Path(q['clip_file']),Path(q['pdf_file'])]},read_exact=docs,deploy_once=[*add,guide],historical_baseline_sha256=baseline,immutable_new_or_reuse=fixed,entry=entry,source_copy=source,source_and_entry_sha256=sha(vault.material_text(m).encode()),state_write=['state/locks/zone.lock','state/clipper-imports/'+sha(req.read_bytes())+'.json','state/vault-active.json','state/vault-items/'+item+'.json'],index_write=[zone+d+'/索引.md' for d in ['来源','审核','维护记录']]+[zone+'审核/待审清单.md','维护规范/视图/待我审核.base'],bound_write=['state/vault-batches/{batch}.json',zone+'维护记录/{batch}.json',zone+'审核/{proposal}.json',zone+'审核/{proposal}.md','state/vault-proposals/{proposal}.json'],bindings={'batch':'本次唯一32位小写十六进制批次号','proposal':'本次决定内容的64位SHA-256，生成后锁定；不预选资料或结论'},read_dependencies='仅只读预检列出的直属入口及对应item状态、既有活动批次、由现有审核JSON指向的item状态、已登记核心页引用的本区公开固定来源。逐条冻结实际文件路径。所有写目标允许读取以核基准与复投。',direct_inventory=['入口区/Serendipity',zone+'来源',zone+'审核',zone+'维护记录'],atomic_temporary='仅绑定本批目标父目录的唯一暂存名，登记后独占创建，提交后释放',denied='非清单路径、private及后代、链接/重解析点、路径逃逸、删除已有资料；四核心正文及批准记录不授写')
put(C/'formal-plan.json',record)
paths=record['deploy_once']+list(fixed)+[entry,source]+record['state_write']+record['index_write']+record['bound_write']
for path in paths+docs:
    w=PureWindowsPath(path); assert not w.drive and not w.root and not {'..','private'}.intersection(s.casefold() for s in w.parts)
assert len(fixed)==4 and len(pages)==4 and set(pages).isdisjoint(paths)
pilot=read(P/'v2/docs/audits/2026-12-03-pdf-clipper/交付清单.json')
assert sha(files['原件.pdf'])==pilot['pdf_sha256'] and sha(files['原始剪藏.md'])==pilot['clipper_sha256']
assert all((old/s).is_file() for s in docs)
put(A/'核验.json',dict(passed=True,opened_target=False,prepared_only=True,archive_files=4,entry_count=1,protected_pages_read_only=pages,input_fingerprints_match=True,historical_diff_targets=3,plan_sha256=sha((C/'formal-plan.json').read_bytes()),patch_sha256=sha((C/'部署差异.patch').read_bytes())))
