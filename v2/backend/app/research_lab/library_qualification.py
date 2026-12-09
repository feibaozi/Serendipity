"""Purpose-authorized library qualification and local generic snapshots."""
import getpass
import json
import os
from pathlib import Path
import uuid
from datetime import date, datetime, time, timezone
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import Field, field_validator, model_validator

from . import catalogue_profile, intraday_reads, library_metadata
from .execution import digest
from .planning import Contract, DatasetCapability, canonical, seal
from .understanding_v2 import DataFacts

MAX_FILES = 64
FieldName = Annotated[str,Field(min_length=1,max_length=128,pattern=r'^[\w\u3400-\u9fff]+$')]
NORMALIZED_DATE_FIELD = '__research_date'
LOCAL_AUTHORITY_REF = 'configured_source:qdc.local:read_only_research_qualification'


class TimestampTransform(Contract):
    kind: Literal['unix_epoch']
    unit: Literal['seconds','milliseconds','microseconds','nanoseconds']
    timezone: Literal['UTC','Asia/Shanghai']
    basis: str = Field(min_length=1,max_length=1000)

    @field_validator('basis')
    @classmethod
    def safe_basis(cls,value):
        from .library_metadata import _safe_text
        if _safe_text(value) is None:
            raise ValueError('timestamp transform basis must be safe local evidence text')
        return value


class Qualification(Contract):
    op: Literal['library_qualify']
    candidate_id: str = Field(pattern=r'^library_[a-f0-9]{64}$')
    symbol_field: FieldName
    date_field: FieldName
    fields: list[FieldName] = Field(min_length=1,max_length=16)
    symbols: list[catalogue_profile.Symbol] = Field(min_length=1,max_length=64)
    start: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')
    end: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')
    timestamp_transform: TimestampTransform | None = None

    @model_validator(mode='after')
    def bounded_scope(self):
        if NORMALIZED_DATE_FIELD in [self.symbol_field,self.date_field,*self.fields]:
            raise ValueError('reserved normalized date field cannot be selected from source')
        return catalogue_profile.Profile.bounded_scope(self)


def _directory(root):
    base = Path(root).resolve() / 'library_qualification'
    if base.is_symlink() or base.resolve() != base:
        raise ValueError('library storage outside workspace')
    return base


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / (uuid.uuid4().hex + '.tmp')
    with temporary.open('x',encoding='utf-8') as stream:
        stream.write(canonical(value))
    os.replace(temporary, path)


def admit(root, source_root=None, *, authority_ref=LOCAL_AUTHORITY_REF, denied_candidates=()):
    """Materialize the configured QDC read-only qualification grant in a project workspace."""
    from . import library_metadata
    source, _ = library_metadata._build_catalogue(source_root)
    if not authority_ref:
        raise ValueError('explicit library purpose authority and local namespace required')
    policy = dict(namespace=source['source_id'], root_id_hash=source['root_id_hash'], owner=getpass.getuser(),
        purpose='local_research_qualification', authority_ref=authority_ref,
        denied_candidates=sorted(set(denied_candidates)))
    policy_path=_directory(root)/'policy.json'
    if policy_path.exists():
        old=json.loads(policy_path.read_text(encoding='utf-8'))
        _remember_policy(root,old)
        if _policy_identity(old)!=_policy_identity(policy):
            # Derived registrations cannot outlive changed standing access.
            # Use the existing source administration boundary, not a second ACL.
            from . import dialogue
            from .flow_v2 import ResearchFlowV2
            from .planning import ResearchWorkspace
            from .model_channel import configured_route
            with dialogue.connection(root) as db:
                rows=db.execute("SELECT document FROM flow_sources WHERE dataset_id LIKE 'library_dataset_%'").fetchall()
            if rows:
                flow=ResearchFlowV2(ResearchWorkspace(root),configured_route())
                for row in rows:
                    source=DatasetCapability.model_validate_json(row['document'])
                    flow.register_dataset(source.model_copy(update={'research_allowed':False}))
    _remember_policy(root,policy)
    _write(policy_path, policy)
    return seal(policy)


def _policy_identity(policy):
    # Candidate denies are checked live; they are not a project-wide grant change.
    return {k:v for k,v in policy.items() if k != 'denied_candidates'}


def _policy_evidence_path(root,reference):
    if not isinstance(reference,str) or len(reference)!=64 or any(c not in '0123456789abcdef' for c in reference):
        raise ValueError('library policy evidence reference invalid')
    base=_directory(root)/'policies';path=base/(reference+'.json')
    if base.is_symlink() or base.resolve()!=base or path.is_symlink() or path.resolve().parent!=base:
        raise ValueError('library policy evidence outside workspace')
    return path


def _remember_policy(root,policy):
    path=_policy_evidence_path(root,seal(policy))
    if path.exists():
        if json.loads(path.read_text(encoding='utf-8'))!=policy:
            raise ValueError('library policy evidence integrity changed')
        return
    _write(path,policy)


def _require_policy_identity(root,reference,current):
    # The current document itself resolves its exact hash. Other references must
    # exist as immutable original evidence; reads never backfill missing history.
    path=_directory(root)/'policy.json' if seal(current)==reference else _policy_evidence_path(root,reference)
    if path.is_symlink() or not path.is_file():raise ValueError('library policy evidence missing; explicit reconciliation required')
    original=json.loads(path.read_text(encoding='utf-8'))
    if seal(original)!=reference:raise ValueError('library policy evidence integrity changed')
    if _policy_identity(original)!=_policy_identity(current):raise ValueError('library source purpose permission changed')


def _policy(root, candidate):
    from . import library_metadata
    path=_directory(root)/'policy.json'
    if not path.exists():
        if candidate is None:
            raise PermissionError('library purpose authorization unavailable')
        admit(root,authority_ref=LOCAL_AUTHORITY_REF)
    policy = json.loads(path.read_text(encoding='utf-8'))
    if policy['owner'] != getpass.getuser() or policy['purpose'] != 'local_research_qualification':
        raise PermissionError('library purpose authorization unavailable')
    if candidate in policy['denied_candidates']:
        raise PermissionError('library candidate access denied')
    if candidate is None:
        marker = library_metadata._root_marker(library_metadata._source_root())
        if policy['namespace'] != 'qdc.local' or policy['root_id_hash'] != seal(marker['root_id']):
            raise PermissionError('library source authorization changed')
        return policy
    source, items = library_metadata._build_catalogue()
    if (policy['namespace'] != source['source_id'] or policy['root_id_hash'] != source['root_id_hash']
            or candidate not in {item['candidate_id'] for item in items}):
        raise PermissionError('library source version or candidate authorization changed')
    return policy


def _project_access(root, db, scope):
    budget = intraday_reads.chain_budget
    project, chain = scope['project'], scope['chain']
    intraday_reads.project_closure.require_open(db, project)
    budget.require_binding(db, project, chain, scope['round_number'])
    doc = budget._document(db, chain)
    if (doc['state'] != 'active' or doc['owner'] != getpass.getuser()
            or not doc.get('team_authorization') or not scope.get('review_version')
            or budget._member_gate(db, doc, project, scope['round_number'])):
        raise PermissionError('current project team authorization required')
    return dict(project=project, chain=chain, review_version=scope['review_version'],
                project_binding=budget._binding(db, project), owner=doc['owner'],
                team_authorization=doc['team_authorization'], policy_ref=seal(_policy(root, None)),
                purpose='qdc_local_read_qualification_adoption')


def _grant_path(root, scope):
    return _directory(root) / ('access-' + seal([scope['project'], scope['chain'], scope['review_version']]) + '.json')


def authorize_project_reads(root, scope, *, authority_ref):
    """Record explicit local read authority for this project and review only."""
    if not isinstance(authority_ref, str) or not authority_ref.strip():
        raise ValueError('explicit local authority reference required')
    with intraday_reads.chain_budget.connection(root) as db:
        access = _project_access(root, db, scope)
    path = _grant_path(root, scope)
    _write(path, dict(access=access, authority_ref=authority_ref))
    return seal(access)


def check_local_read(root, db, scope):
    path = _grant_path(root, scope)
    if path.exists():
        record = json.loads(path.read_text(encoding='utf-8'))
        current=_project_access(root,db,scope)
        if not record.get('authority_ref') or {k:v for k,v in record['access'].items() if k!='policy_ref'}!={k:v for k,v in current.items() if k!='policy_ref'}:
            raise PermissionError('library project authorization changed')
        _require_policy_identity(root,record['access']['policy_ref'],_policy(root,None))
        return
    intraday_reads._check(db, scope['project'], scope['chain'], scope['round_number'])


def _gate(root, scope):
    with intraday_reads.chain_budget.connection(root) as db:
        check_local_read(root, db, scope)


def _files(policy, item, spec):
    from datetime import date
    from . import library_metadata
    source, current_items = library_metadata._build_catalogue()
    if source['source_id'] != policy['namespace'] or source['root_id_hash'] != policy['root_id_hash']:
        raise PermissionError('library source authorization changed')
    current = next((entry for entry in current_items if entry['candidate_id'] == item['candidate_id']), None)
    if current is not None:
        current = {key: value for key, value in current.items() if key != '_search'}
    if current is None or current != item:
        raise ValueError('library candidate metadata changed')
    base = library_metadata._source_root()
    requested_start, requested_end = date.fromisoformat(spec.start), date.fromisoformat(spec.end)
    selected = []
    for part in item['partitions']:
        if part['date_range_known']:
            part_start, part_end = date.fromisoformat(part['date_min']), date.fromisoformat(part['date_max'])
            if part_end < requested_start or part_start > requested_end:
                continue
        relative = Path(*part['partition'].split('/'))
        path = base / item['dataset_folder'] / relative
        if (path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(base)
                or path.stat().st_size != part['bytes']):
            raise ValueError('library source partition differs from its .sku manifest')
        selected.append((path, part))
    if not selected:
        raise FileNotFoundError('no manifest partitions cover the requested scope')
    if len(selected) > MAX_FILES:
        raise ValueError('library candidate exceeds bounded partition scope')
    return selected


def _identity(files):
    identities = []
    for path, part in files:
        actual = digest(path)
        from . import library_batch_metrics
        library_batch_metrics.verify(path,path.stat().st_size)
        if actual != part['sha256']:
            raise ValueError('library source changed: partition digest differs from manifest')
        identities.append(dict(partition=part['partition'], bytes=path.stat().st_size,
                               sha256=actual, manifest_sha256=part['sha256']))
    return identities


def _epoch_boundary(day, transform):
    multiplier = dict(seconds=1, milliseconds=1000, microseconds=1_000_000, nanoseconds=1_000_000_000)[transform.unit]
    local = datetime.combine(day, time.min, tzinfo=ZoneInfo(transform.timezone))
    delta = local.astimezone(timezone.utc) - datetime(1970,1,1,tzinfo=timezone.utc)
    seconds = delta.days * 86400 + delta.seconds
    return seconds * multiplier + delta.microseconds * (multiplier // 1_000_000)


def _epoch_date(value, transform):
    multiplier = dict(seconds=1, milliseconds=1000, microseconds=1_000_000, nanoseconds=1_000_000_000)[transform.unit]
    return datetime.fromtimestamp(int(value) / multiplier, tz=timezone.utc).astimezone(ZoneInfo(transform.timezone)).date()


def _scan_epoch(path, spec, *, row_limit):
    import pyarrow.dataset as ds
    from . import catalogue_profile
    start,end=date.fromisoformat(spec.start),date.fromisoformat(spec.end)
    transform=spec.timestamp_transform
    if transform is None:
        raise ValueError('integer date keys require an explicit unit and timezone transform')
    columns=list(dict.fromkeys([spec.symbol_field,spec.date_field,*spec.fields]))
    scanned=matching=duplicates=invalid_keys=0
    nulls=dict.fromkeys(columns,0);coverage={symbol:set() for symbol in spec.symbols};seen=set();retained=[];reason=None
    lower=_epoch_boundary(start,transform);upper=_epoch_boundary(end.fromordinal(end.toordinal()+1),transform)
    with pq.ParquetFile(path) as parquet:
        schema=parquet.schema_arrow
        if set(columns)-set(schema.names):
            raise ValueError('selected profile field is absent from registered snapshot')
        date_type=schema.field(spec.date_field).type
        if not pa.types.is_integer(date_type):
            raise ValueError('explicit unix transform requires an integer date key')
        predicate=(ds.field(spec.symbol_field).isin(catalogue_profile.symbol_values(schema, spec.symbol_field, spec.symbols))
            & (ds.field(spec.date_field)>=lower) & (ds.field(spec.date_field)<upper))
        dataset=ds.dataset(path,format='parquet')
        for fragment in dataset.get_fragments(filter=predicate):
            for selected in fragment.split_by_row_group(filter=predicate):
                selected_bytes=0
                for info in selected.row_groups:
                    group=parquet.metadata.row_group(info.id)
                    selected_bytes+=sum(group.column(i).total_uncompressed_size for i in range(group.num_columns)
                        if group.column(i).path_in_schema in columns)
                if selected_bytes>catalogue_profile.MAX_ROW_GROUP_BYTES:
                    reason='row_group_byte_limit';break
                scanner=selected.scanner(schema=schema,columns=columns,filter=predicate,batch_size=512,use_threads=False)
                for batch in scanner.to_batches():
                    from . import library_batch_metrics
                    library_batch_metrics.decode(batch)
                    if batch.nbytes>catalogue_profile.MAX_BATCH_BYTES:
                        reason='batch_byte_limit';break
                    for row in batch.to_pylist():
                        if scanned>=min(catalogue_profile.MAX_ROWS,row_limit):
                            reason='row_limit';break
                        scanned+=1
                        raw_symbol=row[spec.symbol_field]
                        symbol=str(raw_symbol) if raw_symbol is not None else None
                        try:day=_epoch_date(row[spec.date_field],transform) if row[spec.date_field] is not None else None
                        except (OverflowError, OSError, TypeError, ValueError):day=None
                        if not isinstance(symbol,str) or day is None or not start<=day<=end:
                            invalid_keys+=1;continue
                        matching+=1;key=(symbol,day)
                        duplicates+=int(key in seen);seen.add(key);coverage[symbol].add(day.isoformat())
                        retained.append(row)
                        for field in columns:nulls[field]+=int(row[field] is None)
                    if reason:break
                if reason:break
            if reason:break
        output_schema=pa.schema([schema.field(name) for name in columns])
        total=parquet.metadata.num_rows
    result=dict(scan_complete=reason is None,bounded_reason=reason,snapshot_rows=total,rows_scanned=scanned,
        matching_rows=matching,invalid_key_rows=invalid_keys,scan_scope='requested_objects_and_dates',
        rows_examined_in_storage=None,rows_scanned_basis='rows_returned_by_scope_filter',
        invalid_key_scope='filtered_rows_only',null_counts=nulls,null_count_scope='matching_rows_only',
        duplicate_key_rows=duplicates,duplicate_key_fields=[spec.symbol_field,NORMALIZED_DATE_FIELD],
        coverage={symbol:dict(dates=sorted(days),date_count=len(days)) for symbol,days in coverage.items()},
        verification_scope='local_data_qualification_only',observed_coverage_checked=True,
        coverage_basis='explicit_timestamp_transform_date_values',trading_calendar_coverage_verified=False)
    return result,pa.Table.from_pylist(retained,schema=output_schema)


def _scan_file(path,spec,*,row_limit):
    schema=pq.read_schema(path)
    date_type=schema.field(spec.date_field).type
    if pa.types.is_integer(date_type):
        return _scan_epoch(path,spec,row_limit=row_limit)
    if spec.timestamp_transform is not None:
        raise ValueError('timestamp transform supplied for a noninteger date key')
    return catalogue_profile.scan(path,spec,retain_rows=True,row_limit=row_limit)


def _with_normalized_date(table,spec):
    if NORMALIZED_DATE_FIELD in table.column_names:
        raise ValueError('reserved normalized date field already exists in source')
    values=table[spec.date_field].to_pylist()
    if spec.timestamp_transform is not None:
        days=[_epoch_date(value,spec.timestamp_transform) if value is not None else None for value in values]
    else:
        days=[catalogue_profile._day(value) for value in values]
    return table.append_column(NORMALIZED_DATE_FIELD,pa.array(days,type=pa.date32()))


def _action_paths(root, action):
    if not isinstance(action, dict):
        raise ValueError('library action context required')
    key = action.get('action_id')
    if not isinstance(key, str) or len(key) != 64 or any(c not in '0123456789abcdef' for c in key):
        raise ValueError('library action identity invalid')
    base = _directory(root) / 'actions'
    paths = base / (key + '.json'), base / (key + '.parquet')
    if (base.is_symlink() or base.resolve() != base
            or any(path.is_symlink() or path.resolve().parent != base for path in paths)):
        raise ValueError('library action storage outside workspace')
    return paths


def _publish(root, record, staged):
    key = record['result']['qualification_id']
    base = _directory(root)
    snapshot, original = base / (key + '.parquet'), base / (key + '.json')
    if (any(path.is_symlink() or path.resolve().parent != base for path in (snapshot,original))
            or staged.is_symlink() or staged.resolve().parent != base/'actions'):
        raise ValueError('library qualification storage outside workspace')
    if original.exists() and json.loads(original.read_text(encoding='utf-8')) != record:
        raise ValueError('library qualification original conflicts with action')
    if snapshot.exists():
        if digest(snapshot) != record['snapshot_sha256']:
            raise ValueError('library qualified snapshot changed')
    else:
        if not staged.is_file() or digest(staged) != record['snapshot_sha256']:
            raise ValueError('library action staged snapshot missing or changed')
        os.replace(staged, snapshot)
    if not original.exists():
        _write(original, record)
    if staged.exists():
        if digest(staged) != record['snapshot_sha256']:
            raise ValueError('library action staged snapshot changed')
        staged.unlink()
    return record['result']


def qualify(root, intent, scope, *, action):
    if intent.get('op') != 'library_qualify':
        raise ValueError('library qualification operation required')
    spec = Qualification.model_validate(intent)
    manifest_path, staged = _action_paths(root, action)
    if (set(action) != {'action_id','project','task_id','review_version','request_binding','chain','turn'}
            or any(action[name] != scope[field] for name,field in (
                ('project','project'),('review_version','review_version'),('chain','chain'),('request_binding','work_binding')))
            or not isinstance(action['task_id'], str) or not action['task_id']
            or type(action['turn']) is not int or action['turn'] < 0):
        raise ValueError('library action context differs from request scope')
    context = dict(action=action, intent_hash=seal(intent), scope=scope)
    if manifest_path.is_symlink() or staged.is_symlink():
        raise ValueError('library action storage outside workspace')
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        content = {k:v for k,v in manifest.items() if k != 'manifest_hash'}
        if (manifest.get('manifest_hash') != seal(content) or manifest.get('context') != context
                or manifest.get('staged_snapshot') != staged.name):
            raise ValueError('library action manifest integrity or scope changed')
        record = manifest['record']
        if record['result']['request'] != intent:
            raise ValueError('library action request changed')
        _verify_record(root, record['result'], scope, record)
        return _publish(root, record, staged)
    _gate(root, scope)
    metadata = library_metadata.discover(intent['candidate_id'])
    item = metadata['item']
    policy = _policy(root, intent['candidate_id'])
    columns = list(dict.fromkeys([spec.symbol_field, spec.date_field, *spec.fields]))
    if set(columns) - {field['name'] for field in item['fields']}:
        raise ValueError('selected fields are outside library metadata fields')
    files = _files(policy,item,spec)
    identity = _identity(files)
    checked, tables = [], []
    for path, _ in files:
        remaining = catalogue_profile.MAX_ROWS - sum(c['rows_scanned'] for c in checked)
        result, table = _scan_file(path,spec,row_limit=max(0,remaining))
        checked.append(result)
        tables.append(table)
        if not result['scan_complete']:
            break
    if identity != _identity(files):
        raise ValueError('library source changed during qualification')
    table = _with_normalized_date(pa.concat_tables(tables),spec)
    complete = len(checked) == len(files) and all(c['scan_complete'] for c in checked)
    keys = [(row[spec.symbol_field], row[NORMALIZED_DATE_FIELD].isoformat()) for row in table.to_pylist()]
    coverage = {symbol:sorted({day for obj,day in keys if obj == symbol}) for symbol in spec.symbols}
    safe = dict(operation='library_qualify',status='available' if complete else 'partial',
        candidate_id=intent['candidate_id'],catalogue_version=metadata['catalogue_version'],
        policy_ref=seal(policy),request=intent,scope=scope,scan_complete=complete,
        bounded_reason=next((c['bounded_reason'] for c in checked if c['bounded_reason']),None),
        files_scanned=len(checked),files_selected=len(files),rows_scanned=sum(c['rows_scanned'] for c in checked),
        rows_examined_in_storage=None,scan_scope='requested_objects_and_dates',
        matching_rows=table.num_rows,invalid_key_rows=sum(c['invalid_key_rows'] for c in checked),
        duplicate_key_rows=len(keys)-len(set(keys)),
        null_counts={col:sum(c['null_counts'][col] for c in checked) for col in columns},
        coverage={s:dict(dates=d,date_count=len(d)) for s,d in coverage.items()},
        normalized_date_field=NORMALIZED_DATE_FIELD,timestamp_transform=spec.timestamp_transform.model_dump(mode='json') if spec.timestamp_transform else None,
        observed_coverage_checked=True,trading_calendar_coverage_verified=False,
        coverage_basis='selected_date_field_values',semantics=dict(available_time='unknown',volume_unit='unknown',adjustment='unknown'),
        formal_execution_authorized=False,external_allowed=False)
    key = seal(dict(result=safe,source=identity))
    safe['qualification_id'] = key
    staged.parent.mkdir(parents=True, exist_ok=True)
    temporary = staged.parent / (uuid.uuid4().hex + '.tmp')
    sink = temporary.open('xb')
    try:
        with sink:
            pq.write_table(table, sink)
        _action_paths(root, action)
        os.replace(temporary, staged)
    finally:
        temporary.unlink(missing_ok=True)
    record=dict(result=safe,source=identity,snapshot_sha256=digest(staged))
    manifest=dict(context=context,record=record,staged_snapshot=staged.name)
    _write(manifest_path, dict(manifest,manifest_hash=seal(manifest)))
    return _publish(root, record, staged)


def _verify_record(root,result,scope,record):
    key=result['qualification_id']
    if len(key)!=64 or any(c not in '0123456789abcdef' for c in key):
        raise ValueError('invalid library qualification identity')
    if record['result']!=result or result['scope']!=scope:
        raise ValueError('library qualification scope or receipt changed')
    original={k:v for k,v in result.items() if k!='qualification_id'}
    if seal(dict(result=original,source=record['source']))!=key:
        raise ValueError('library qualification receipt integrity changed')
    _gate(root,scope)
    try:
        metadata=library_metadata.discover(result['candidate_id'])
    except (FileNotFoundError, ValueError) as error:
        raise ValueError('library source changed since qualification') from error
    policy=_policy(root,result['candidate_id'])
    spec=Qualification.model_validate(result['request'])
    columns={spec.symbol_field,spec.date_field,*spec.fields}
    if columns - {field['name'] for field in metadata['item']['fields']}:
        raise ValueError('selected fields are outside library metadata fields')
    _require_policy_identity(root,result['policy_ref'],policy)
    if (metadata['catalogue_version']!=result['catalogue_version']
            or _identity(_files(policy,metadata['item'],Qualification.model_validate(result['request'])))!=record['source']):
        raise ValueError('library source changed since qualification')
    return record


def verify(root,result,scope):
    key=result['qualification_id']
    if len(key)!=64 or any(c not in '0123456789abcdef' for c in key):
        raise ValueError('invalid library qualification identity')
    record=json.loads((_directory(root)/(key+'.json')).read_text(encoding='utf-8'))
    _verify_record(root,result,scope,record)
    if digest(_directory(root)/(key+'.parquet'))!=record['snapshot_sha256']:
        raise ValueError('library qualified snapshot changed')
    return record


def _registration(root,result,scope):
    record=verify(root,result,scope)
    if not result['scan_complete'] or not result['matching_rows']:
        raise ValueError('complete nonempty qualification required for registration')
    key=result['qualification_id']
    dataset_id='library_dataset_'+key
    path=_directory(root)/(key+'.parquet')
    schema=pq.read_schema(path)
    transform=result['timestamp_transform']
    basis=('Qualified local key dates only; no exchange calendar, source availability time, units or adjustment verification.')
    if transform:
        basis=(f"Date key {result['request']['date_field']} was projected by unix_epoch/{transform['unit']} "
            f"in {transform['timezone']}; role basis recorded, not independently verified. {transform['basis']}")
    source=DatasetCapability(dataset_id=dataset_id,snapshot=str(path.relative_to(root)),
        sha256=record['snapshot_sha256'],symbols=sorted(s for s,c in result['coverage'].items() if c['dates']),
        calendar=sorted({d for c in result['coverage'].values() for d in c['dates']}),
        available_time='unknown',volume_unit='unknown',adjustment='unknown',research_allowed=True,external_allowed=False,
        availability_basis=basis)
    facts=DataFacts(dataset_id=dataset_id,version=key,research_allowed=True,
        fields=schema.names,numeric_fields=[f.name for f in schema if pa.types.is_integer(f.type) or pa.types.is_floating(f.type)],
        calendar=source.calendar,symbols=source.symbols,available_time='unknown',adjustment_verified=False,quality_ready=None)
    return source,facts


def register(flow,result,scope):
    source,facts=_registration(flow.ws.root,result,scope)
    try:
        flow.create_dataset_with_facts(source,facts)
    except ValueError as error:
        if str(error).startswith('dataset registration changed'):
            raise ValueError('library registration changed; administrator review required') from error
        raise
    return dict(operation='library_register',status='available',dataset_id=source.dataset_id,
        candidate_id=result['candidate_id'],qualification_id=result['qualification_id'],source_hash=seal(source.model_dump()),
        snapshot_sha256=source.sha256,research_allowed=True,external_allowed=False,formal_execution_authorized=False)


def verify_registration(root,receipt,scope):
    """A completed tool receipt cannot restore missing or administratively changed metadata."""
    key=receipt['qualification_id']
    if len(key)!=64 or any(c not in '0123456789abcdef' for c in key):
        raise ValueError('invalid library qualification identity')
    original=json.loads((_directory(root)/(key+'.json')).read_text(encoding='utf-8'))['result']
    if any(scope[name]!=original['scope'][name] for name in ('project','chain','round_number','review_version') if name in scope):
        raise ValueError('library registration research scope changed')
    source,facts=_registration(root,original,original['scope'])
    from . import dialogue
    with dialogue.connection(root) as db:
        current=db.execute('SELECT document FROM flow_sources WHERE dataset_id=?',(source.dataset_id,)).fetchone()
        current_facts=db.execute('SELECT source_hash,document FROM flow_v2_facts WHERE dataset_id=?',(source.dataset_id,)).fetchone()
    if (receipt['dataset_id']!=source.dataset_id or receipt['source_hash']!=seal(source.model_dump())
            or current is None or current_facts is None
            or json.loads(current['document'])!=source.model_dump()
            or current_facts['source_hash']!=seal(source.model_dump())
            or json.loads(current_facts['document'])!=facts.model_dump()):
        raise ValueError('library registration changed; administrator review required')


def verify_registered(root,dataset_id):
    """Recheck standing source access independently of the old transport lease."""
    prefix='library_dataset_'
    if not dataset_id.startswith(prefix):
        return
    key=dataset_id[len(prefix):]
    if len(key)!=64 or any(c not in '0123456789abcdef' for c in key):
        raise ValueError('invalid library registered identity')
    record=json.loads((_directory(root)/(key+'.json')).read_text(encoding='utf-8'))
    result=record['result']
    if seal(dict(result={k:v for k,v in result.items() if k!='qualification_id'},source=record['source']))!=key:
        raise ValueError('library registration provenance changed')
    policy=_policy(root,result['candidate_id'])
    _require_policy_identity(root,result['policy_ref'],policy)
    if digest(_directory(root)/(key+'.parquet'))!=record['snapshot_sha256']:
        raise ValueError('library registered snapshot changed')
