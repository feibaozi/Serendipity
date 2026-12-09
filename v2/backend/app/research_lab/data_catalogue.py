"""Read saved dataset metadata and previews; never inspect or register data."""
import json
from pathlib import Path
import re

from .assets import _file
from .data_registration import RegistrationSpec,read_registration
from .dialogue import connection
from .planning import DatasetCapability,seal
from .understanding_v2 import DataFacts
from .admission import project_admissions
from .admission import assess_method,DESCRIPTION


def _check_preview(p):
    if seal({k:v for k,v in p.items() if k!='preview_hash'})!=p['preview_hash']:
        raise ValueError('preview integrity failure')
    spec=RegistrationSpec.model_validate(p['spec']);source=DatasetCapability.model_validate(p['source'])
    facts=DataFacts.model_validate(p['facts'])
    expected='dataset_'+seal(dict(sha256=p['program']['sha256'],spec=spec.model_dump()))
    if (p['dataset_id']!=expected or source.dataset_id!=expected or facts.dataset_id!=expected or
        source.sha256!=p['program']['sha256'] or source.external_allowed):raise ValueError('preview binding failure')
    return p


def _source_view(source):return {k:v for k,v in source.items() if k!='snapshot'}


def _project(source,facts,p,*,kind,registered,facts_state,current_file_checked):
    status=p['status'] if p else 'registration_incomplete' if facts_state=='missing' else 'not_assessed'
    return dict(**project_admissions(source,facts,p),kind=kind,registered=registered,dataset_id=source['dataset_id'],status=status,source=_source_view(source),
        facts=facts,facts_state=facts_state,diagnostics=p['program'] if p else None,
        diagnostics_state='recorded' if p else 'missing',semantics=p['spec']['semantics'] if p else None,
        calendar_basis=p['spec']['calendar_basis'] if p else None,
        semantics_origin=p['semantics_origin'] if p else None,pending_confirmations=p['pending_confirmations'] if p else [],
        warnings=p['warnings'] if p else [],current_file_checked=current_file_checked,can_register=False,
        preview=dict(preview_hash=p['preview_hash'],dataset_id=p['dataset_id'],snapshot_sha256=source['sha256'],
            source_hash=seal(source),facts_hash=seal(facts),status=p['status']) if p else None)


def read_capability(root,dataset_id):
    if not re.fullmatch('[A-Za-z0-9_-]{1,200}',dataset_id):raise ValueError('invalid dataset ID')
    with connection(root) as c:
        row=c.execute('SELECT document FROM flow_sources WHERE dataset_id=?',(dataset_id,)).fetchone()
        fact=c.execute('SELECT source_hash,document FROM flow_v2_facts WHERE dataset_id=?',(dataset_id,)).fetchone()
    if row is None:raise FileNotFoundError('dataset unavailable')
    source=DatasetCapability.model_validate_json(row['document']).model_dump()
    facts=DataFacts.model_validate_json(fact['document']).model_dump() if fact else None
    if source['dataset_id']!=dataset_id or facts is not None and facts['dataset_id']!=dataset_id:
        raise ValueError('dataset identity mismatch')
    facts_state='missing' if fact is None else 'current' if fact['source_hash']==seal(source) else 'stale'
    path=Path(root)/'registrations'/(dataset_id+'.json')
    p=_check_preview(read_registration(root,dataset_id)) if path.exists() else None
    return _project(source,facts,p,kind='registered_dataset',registered=True,facts_state=facts_state,
        current_file_checked=p is not None)


def read_description_admission(root,dataset_id):
    return read_method_admission(root,dataset_id,DESCRIPTION)


def read_method_admission(root,dataset_id,method):
    """Freeze saved trusted registration, never inspect/repair it during planning or GET."""
    p=read_registration(root,dataset_id)
    if p['program'] is None:raise ValueError('method requires complete trusted registration')
    record=_file(Path(root),'registrations/'+dataset_id+'.json')
    import hashlib
    admission=assess_method(method,p['source'],p['facts'],p['program'],p['spec'])
    admission['registration_ref']=hashlib.sha256(record.read_bytes()).hexdigest()
    admission['admission_hash']=seal({k:v for k,v in admission.items() if k!='admission_hash'})
    return admission


def read_preview(root,preview_hash):
    if not re.fullmatch('[0-9a-f]{64}',preview_hash):raise ValueError('invalid preview hash')
    with connection(root) as c:
        p=_check_preview(json.loads(_file(Path(root),'registration_previews/'+preview_hash+'.json').read_bytes()))
        if p['preview_hash']!=preview_hash:raise ValueError('preview filename mismatch')
        exists=c.execute('SELECT 1 FROM flow_sources WHERE dataset_id=?',(p['dataset_id'],)).fetchone() is not None
    return _project(p['source'],p['facts'],p,kind='saved_preview',registered=exists,facts_state='preview_only',current_file_checked=False)


def _summary(d):
    source=d['source'];semantics=d['semantics']
    return dict(dataset_id=d['dataset_id'],source_label=semantics['source_label'] if semantics else None,
        symbols=source['symbols'],start=source['calendar'][0],end=source['calendar'][-1],calendar_count=len(source['calendar']),
        status=d['status'],diagnostics_state=d['diagnostics_state'],facts_state=d['facts_state'],
        research_allowed=source['research_allowed'],external_allowed=source['external_allowed'],
        preview_hash=d['preview']['preview_hash'] if d['preview'] else None,registered=d['registered'])


def list_catalogue(root):
    root=Path(root)
    if not (root/'metadata.sqlite').exists():return dict(initialized=False,items=[],previews=[])
    with connection(root) as c:ids=[r['dataset_id'] for r in c.execute('SELECT dataset_id FROM flow_sources ORDER BY dataset_id')]
    items=[_summary(read_capability(root,i)) for i in ids]
    previews=[];folder=root/'registration_previews'
    if folder.is_symlink():raise ValueError('symlink preview directory')
    if folder.is_dir():
        previews=[_summary(read_preview(root,p.stem)) for p in sorted(folder.glob('*.json'))]
    return dict(initialized=True,items=items,previews=previews)
