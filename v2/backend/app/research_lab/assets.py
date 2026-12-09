"""Explicit immutable publication and read-only historical asset access."""
import getpass
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
from typing import Literal

from .execution import digest,read_attempt,write_json
from .planning import Contract,seal
from .admission import association_observation_refs

ROOT=Path(__file__).resolve().parents[4]
ASSET_ROOT=ROOT/'data/research_lab/assets'
WORKSPACE_ROOT=ROOT/'data/research_lab/workspace'
FILES=frozenset(['snapshot.parquet','result.json','samples.parquet','bundle.json','report.html',
    'provenance/attempt.json','provenance/source-manifest.json','provenance/source-resolved.json'])
PUBLIC_FILES={'report.html':'text/html; charset=utf-8','bundle.json':'application/json',
              'result.json':'application/json','samples.parquet':'application/octet-stream'}
ID=re.compile(r'lab_asset_[0-9a-f]{24}')


class AssetManifest(Contract):
    schema_version: Literal['research_history_asset_v1']
    asset_id: str
    kind: Literal['historical_reference']
    files: dict[str,str]


def _file(root,name):
    path=root/name
    if root.is_symlink() or path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('asset path outside scope or missing')
    if any(p.is_symlink() for p in path.parents if p!=root and p.is_relative_to(root)):
        raise ValueError('symlink in asset path')
    return path


def _identity(files):return 'lab_asset_'+seal(files)[:24]


def _verified(root,asset_id):
    root=Path(root)
    if not ID.fullmatch(asset_id):raise ValueError('invalid asset ID')
    directory=root/asset_id
    if root.is_symlink() or directory.is_symlink():raise ValueError('symlink asset root')
    if not directory.is_dir():raise FileNotFoundError('asset unavailable')
    manifest=AssetManifest.model_validate_json(_file(directory,'asset.json').read_bytes())
    if set(manifest.files)!=FILES or manifest.asset_id!=asset_id or _identity(manifest.files)!=asset_id:
        raise ValueError('asset identity or manifest integrity failure')
    contents={name:_file(directory,name).read_bytes() for name in FILES}
    if any(hashlib.sha256(contents[n]).hexdigest()!=h for n,h in manifest.files.items()):
        raise ValueError('asset content integrity failure')
    attempt=json.loads(contents['provenance/attempt.json'])
    source=json.loads(contents['provenance/source-manifest.json'])
    if attempt['status']!='succeeded' or attempt['mode']!='reuse_receipt' or source['status']!='succeeded':
        raise ValueError('successful historical provenance required')
    if attempt['source_manifest_sha256']!=manifest.files['provenance/source-manifest.json']:
        raise ValueError('historical source mismatch')
    for name in ['result.json','samples.parquet','bundle.json','report.html']:
        if attempt['artifacts'][name]!=manifest.files[name]:raise ValueError('report provenance mismatch')
    for name,dest in [('result.json','result.json'),('samples.parquet','samples.parquet'),
                      ('snapshot.parquet','snapshot.parquet'),('resolved.json','provenance/source-resolved.json')]:
        if source['artifacts'][name]!=manifest.files[dest]:raise ValueError('baseline provenance mismatch')
    return manifest,contents


def publish_history(baseline,report,root=ASSET_ROOT):
    """Trusted explicit administration only. No HTTP write route exists."""
    baseline,report,root=Path(baseline),Path(report),Path(root)
    manifest=json.loads(_file(baseline,'manifest.json').read_bytes())
    if manifest['status']!='succeeded':raise ValueError('baseline not successful')
    for name,h in manifest['artifacts'].items():
        if digest(_file(baseline,name))!=h:raise ValueError('baseline integrity failure')
    attempt=read_attempt(report)
    if attempt['mode']!='reuse_receipt' or attempt['source_manifest_sha256']!=digest(baseline/'manifest.json'):
        raise ValueError('historical source mismatch')
    if digest(_file(report,'source-manifest.json'))!=digest(baseline/'manifest.json') or digest(_file(report,'source-resolved.json'))!=digest(baseline/'resolved.json'):
        raise ValueError('source copies inconsistent')
    sources={n:_file(report/'published',n) for n in ['result.json','samples.parquet','bundle.json','report.html']}
    sources.update({'snapshot.parquet':_file(baseline,'snapshot.parquet'),
        'provenance/attempt.json':_file(report,'attempt.json'),
        'provenance/source-manifest.json':_file(report,'source-manifest.json'),
        'provenance/source-resolved.json':_file(report,'source-resolved.json')})
    hashes={n:digest(p) for n,p in sources.items()}
    asset_id=_identity(hashes)
    if root.is_symlink():raise ValueError('symlink publication root')
    if (root/asset_id).exists():return _verified(root,asset_id)[0].model_dump()
    staging=ROOT/'_tmp/research-lab/asset-publication'
    if not staging.resolve().is_relative_to(ROOT.resolve()):raise ValueError('staging outside workspace')
    staging.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=staging,prefix='publish-') as temp:
        stage=Path(temp)/asset_id;stage.mkdir()
        for name,source in sources.items():
            target=stage/name;target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(source,target)
            if digest(target)!=hashes[name] or digest(source)!=hashes[name]:raise ValueError('source changed during copy')
        doc=AssetManifest(schema_version='research_history_asset_v1',asset_id=asset_id,kind='historical_reference',files=hashes)
        write_json(stage/'asset.json',doc.model_dump())
        _verified(Path(temp),asset_id)
        root.mkdir(parents=True,exist_ok=True)
        stage.rename(root/asset_id)
    return doc.model_dump()


def read_asset(root,asset_id):
    manifest,content=_verified(root,asset_id)
    resolved=json.loads(content['provenance/source-resolved.json'])
    attempt=json.loads(content['provenance/attempt.json'])
    bundle=json.loads(content['bundle.json'])
    return dict(asset_id=asset_id,kind=manifest.kind,bundle=bundle,
        metric_observation_refs=association_observation_refs(manifest.files,definition_refs=resolved.get('metric_definition_refs')),
        dataset=dict(symbols=resolved['symbols'],start=resolved['calendar'][0],end=resolved['calendar'][-1],
            calendar_count=len(resolved['calendar']),snapshot_sha256=manifest.files['snapshot.parquet'],
            method=resolved['method'],lookback=resolved['lookback'],threshold=resolved['threshold'],horizon=resolved['horizon']),
        provenance=dict(files=manifest.files,source_attempt_id=attempt['attempt_id'],
            source_mode=attempt['mode'],reporting_sha256=attempt.get('reporting_sha256')))


def list_assets(root=ASSET_ROOT):
    root=Path(root)
    if root.is_symlink():raise ValueError('symlink asset root')
    if not root.exists():return dict(initialized=False,items=[])
    items=[]
    for path in sorted(root.iterdir()):
        if ID.fullmatch(path.name):
            item=read_asset(root,path.name)
            items.append(dict(asset_id=item['asset_id'],kind=item['kind'],dataset=item['dataset'],
                conclusion_type=item['bundle']['conclusion_type'],sample_count=item['bundle']['sample_count']))
    return dict(initialized=True,items=items)


def artifact_bytes(root,asset_id,name):
    if name not in PUBLIC_FILES:raise ValueError('artifact not public')
    _,contents=_verified(root,asset_id)
    return contents[name],PUBLIC_FILES[name]


def read_projects(root=WORKSPACE_ROOT):
    root=Path(root);db=root/'metadata.sqlite'
    if root.is_symlink() or db.is_symlink():raise ValueError('symlink workspace')
    if not db.is_file():return dict(initialized=False,items=[])
    with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as conn:
        conn.execute('PRAGMA query_only=ON')
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='flow_sessions'").fetchone():
            return dict(initialized=False,items=[])
        rows=conn.execute('SELECT document FROM flow_sessions WHERE owner=? ORDER BY project_id LIMIT 100',
            (getpass.getuser(),)).fetchall()
    items=[]
    for row in rows:
        s=json.loads(row[0]);items.append(dict(project_id=s['project_id'],original_text=s['original_text'],
            status=s['status'],epoch=s['epoch'],plan_available=s.get('plan') is not None))
    return dict(initialized=True,items=items)
