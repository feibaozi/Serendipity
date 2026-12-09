"""Local material IDs -> saved preview -> explicit registration. No model work."""
from contextlib import contextmanager
import getpass
import json
from pathlib import Path
from pydantic import Field
from .assets import _file
from .dialogue import connection
from .planning import Contract,canonical,seal
from . import data_registration as registration
from .data_catalogue import read_preview,read_capability,_check_preview
from .admission import registration_admission

MATERIAL_PATTERN=r'^material_[0-9a-f]{64}$'


class Material(Contract):
    material_id:str=Field(pattern=MATERIAL_PATTERN)
    label:str=Field(min_length=1,max_length=300)
    sha256:str=Field(pattern=r'^[0-9a-f]{64}$')
    bytes:int=Field(gt=0,le=registration.MAX_BYTES)
    symbols:list[str]
    calendar:list[str]
    calendar_basis:str


def _material(root,material_id):
    import re
    if not re.fullmatch(MATERIAL_PATTERN,material_id):raise ValueError('invalid material ID')
    name='materials/'+material_id+'/'
    meta=_file(Path(root),name+'material.json')
    if meta.stat().st_size>256*1024:raise ValueError('material manifest too large')
    m=Material.model_validate_json(meta.read_bytes()).model_dump()
    if m['material_id']!=material_id or 'material_'+seal({k:v for k,v in m.items() if k!='material_id'})!=material_id:
        raise ValueError('material binding changed')
    path=_file(Path(root),name+'data.parquet')
    if path.stat().st_size!=m['bytes']:raise ValueError('material size changed')
    return m,path


def materials(root):
    root=Path(root)
    if not (root/'metadata.sqlite').exists():return dict(initialized=False,items=[])
    with connection(root) as c:c.execute('SELECT dataset_id FROM flow_sources LIMIT 0')
    folder=root/'materials'
    if folder.is_symlink():raise ValueError('linked material directory')
    items=[dict(_material(root,p.name)[0],current_file_checked=False) for p in sorted(folder.iterdir())] if folder.exists() else []
    return dict(initialized=True,items=items)


def _spec(m,semantics):
    return registration.RegistrationSpec(**{k:m[k] for k in ['symbols','calendar','calendar_basis']},semantics=semantics).model_dump()


def _source_record(root,dataset_id):
    p=registration.read_registration(root,dataset_id)
    path=_file(Path(root),'registrations/'+dataset_id+'.json')
    record=json.loads(path.read_bytes())
    return p,dict(dataset_id=dataset_id,confirmed_by=record['confirmed_by'],manifest_sha256=registration.digest(path))


def _same_scope(m,p):
    return m['sha256']==p['program']['sha256'] and all(m[k]==p['spec'][k] for k in ['symbols','calendar','calendar_basis'])


def source_confirmations(root,material_id):
    m,_=_material(root,material_id)
    with connection(root) as c:c.execute('SELECT dataset_id FROM flow_sources LIMIT 0')
    folder=Path(root)/'registrations'
    if folder.is_symlink():raise ValueError('linked registrations directory')
    items=[]
    for path in sorted(folder.glob('*.json')):
        p,ref=_source_record(root,path.stem)
        if (ref['confirmed_by']==getpass.getuser() and registration_admission(p['program'],p['spec'])['ready'] and
            p['spec']['semantics']['confirmed'] and _same_scope(m,p)):
            items.append(dict(ref,semantics=p['spec']['semantics']))
    return dict(items=items)


def _reuse(root,m,dataset_id):
    p,ref=_source_record(root,dataset_id)
    if ref['confirmed_by']!=getpass.getuser():raise PermissionError('source confirmed by a different operator')
    if not registration_admission(p['program'],p['spec'])['ready'] or not p['spec']['semantics']['confirmed'] or not _same_scope(m,p):
        raise ValueError('source confirmation not reusable')
    return p['spec']['semantics'],ref


@contextmanager
def _locked(root):
    with connection(root) as c:c.execute('SELECT dataset_id FROM flow_sources LIMIT 0')
    path=Path(root)/'material-registration.lock'
    with path.open('x') as f:f.write(getpass.getuser())
    try:yield
    finally:path.unlink()


def _save(root,folder,name,value):
    directory=Path(root)/folder
    if directory.is_symlink():raise ValueError('linked registration directory')
    directory.mkdir(exist_ok=True)
    path=directory/(name+'.json');text=canonical(value)
    if path.exists():
        if _file(Path(root),folder+'/'+name+'.json').read_text(encoding='utf-8')!=text:raise ValueError('saved preview conflict')
    else:
        with path.open('x',encoding='utf-8') as f:f.write(text)


def preview(root,material_id,semantics=None,*,reuse_source_dataset_id=None):
    if (semantics is None)==(reuse_source_dataset_id is None):raise ValueError('choose manual declaration or confirmed source')
    with _locked(root):
        m,path=_material(root,material_id);ref=None
        if reuse_source_dataset_id is not None:semantics,ref=_reuse(root,m,reuse_source_dataset_id)
        spec=_spec(m,semantics)
        p=registration.prepare_registration(path,spec)
        if p['program']['sha256']!=m['sha256']:raise ValueError('material content changed')
        _save(root,'registration_previews',p['preview_hash'],p)
        binding=dict(material_id=material_id,preview_hash=p['preview_hash'],owner=getpass.getuser(),spec=spec)
        if ref is not None:binding['source_reuse']=ref
        request_hash=seal(binding)
        _save(root,'registration_requests',request_hash,dict(binding,binding_hash=request_hash))
        return dict(material_id=material_id,preview_hash=p['preview_hash'],can_confirm=registration_admission(p['program'],p['spec'])['ready'],
            detail=read_preview(root,p['preview_hash']),source_reuse=ref,request_hash=request_hash)


def confirm(flow,material_id,preview_hash,request_hash):
    import re
    if not re.fullmatch('[0-9a-f]{64}',preview_hash):raise ValueError('invalid preview hash')
    if not re.fullmatch('[0-9a-f]{64}',request_hash):raise ValueError('invalid request hash')
    root=flow.ws.root
    with _locked(root):
        p=_check_preview(json.loads(_file(root,'registration_previews/'+preview_hash+'.json').read_bytes()))
        binding=json.loads(_file(root,'registration_requests/'+request_hash+'.json').read_bytes())
        if binding['owner']!=getpass.getuser():raise PermissionError('preview belongs to another operator')
        if (binding['binding_hash']!=request_hash or binding['binding_hash']!=seal({k:v for k,v in binding.items() if k!='binding_hash'}) or
            binding['material_id']!=material_id or binding['preview_hash']!=preview_hash or
            p['preview_hash']!=preview_hash or binding['spec']!=p['spec']):raise ValueError('preview binding changed')
        m,path=_material(root,material_id)
        if _spec(m,p['spec']['semantics'])!=p['spec'] or m['sha256']!=p['program']['sha256']:
            raise ValueError('material declaration changed')
        if binding.get('source_reuse') is not None:
            sem,ref=_reuse(root,m,binding['source_reuse']['dataset_id'])
            if ref!=binding['source_reuse'] or sem!=p['spec']['semantics']:raise ValueError('source confirmation changed')
        if not registration_admission(p['program'],p['spec'])['ready']:raise ValueError('data or source not ready')
        saved=registration.register_snapshot(flow,path,p['spec'],expected_preview_hash=preview_hash,confirm_registration=True)
        return read_capability(root,saved['dataset_id'])
