"""Bounded daily-Parquet inspection and explicit trusted registration, without LLMs."""
from collections import Counter
from datetime import date
import getpass
import json
import math
from pathlib import Path
import re
import shutil
from typing import Literal

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import Field,model_validator

from .assets import _file
from .dialogue import connection
from .planning import Contract,DatasetCapability,canonical,digest,seal
from .understanding_v2 import DataFacts
from .admission import registration_admission, calendar_ready, ASSOCIATION

MAX_BYTES=256*1024**2
MAX_ROWS=1_000_000
REQUIRED=['stock_code','trade_date','volume','close','adj_factor']


class SourceSemantics(Contract):
    source_label:str=Field(min_length=1,max_length=300)
    source_basis:str=Field(min_length=1,max_length=2000)
    confirmed:bool
    research_allowed:bool
    volume_unit:Literal['lot','share','unknown']
    adjustment:Literal['close_times_factor','unknown']
    available_time:Literal['source_verified','rule_inferred','unknown']
    availability_basis:str=Field(default='',max_length=2000)

    @model_validator(mode='after')
    def availability_needs_basis(self):
        if self.available_time!='unknown' and not self.availability_basis.strip():
            raise ValueError('availability basis required')
        return self


class RegistrationSpec(Contract):
    symbols:list[str]=Field(min_length=1,max_length=100)
    calendar:list[str]=Field(min_length=1,max_length=5000)
    calendar_basis:str=Field(min_length=1,max_length=2000)
    semantics:SourceSemantics

    @model_validator(mode='after')
    def canonical_coverage(self):
        if len(set(self.symbols))!=len(self.symbols) or any(not s or s.strip()!=s for s in self.symbols):
            raise ValueError('unique canonical symbols required')
        if self.calendar!=sorted(set(self.calendar)) or any(date.fromisoformat(d).isoformat()!=d for d in self.calendar):
            raise ValueError('sorted unique canonical calendar required')
        return self


def inspect_snapshot(path,spec):
    spec=RegistrationSpec.model_validate(spec);path=Path(path)
    if path.is_symlink() or not path.is_file() or path.suffix.lower()!='.parquet':raise ValueError('regular Parquet file required')
    size=path.stat().st_size
    if size>MAX_BYTES:raise ValueError('snapshot byte limit exceeded')
    before=digest(path);parquet=pq.ParquetFile(path);schema=parquet.schema_arrow;rows=parquet.metadata.num_rows
    if rows>MAX_ROWS:raise ValueError('snapshot row limit exceeded')
    numeric=[f.name for f in schema if pa.types.is_integer(f.type) or pa.types.is_floating(f.type)]
    missing=sorted(set(REQUIRED)-set(schema.names))
    unique_fields=len(set(schema.names))==len(schema.names)
    types=[n for n in REQUIRED if n in schema.names and
        (n not in numeric if n in ['volume','close','adj_factor'] else
         not (pa.types.is_string(schema.field(n).type) or pa.types.is_large_string(schema.field(n).type)))] if unique_fields else ['duplicate_column_names']
    report=dict(sha256=before,bytes=size,rows=rows,fields=schema.names,numeric_fields=numeric,
        missing_fields=missing,invalid_types=types,checks_complete=False,quality_ready=False,
        duplicate_keys=None,invalid_key_rows=None,invalid_dates=None,out_of_calendar_rows=None,
        invalid_numbers=None,actual_symbols=None,rows_per_symbol=None,missing_rows=None)
    if not missing and not types:
        seen=set();counts=Counter();symbols=set();calendar=set(spec.calendar)
        duplicates=bad_keys=bad_dates=outside=0;bad_numbers={n:0 for n in ['volume','close','adj_factor']}
        for batch in parquet.iter_batches(batch_size=8192,columns=REQUIRED):
            for r in batch.to_pylist():
                for name in bad_numbers:
                    try:valid=r[name] is not None and math.isfinite(r[name]) and r[name]>0
                    except (TypeError,ValueError,OverflowError):valid=False
                    if not valid:bad_numbers[name]+=1
                symbol,day=r['stock_code'],r['trade_date']
                if not symbol or symbol.strip()!=symbol or not day:bad_keys+=1;continue
                try:valid_date=date.fromisoformat(day).isoformat()==day
                except ValueError:valid_date=False
                if not valid_date:bad_dates+=1;continue
                symbols.add(symbol);counts[symbol]+=1
                if day not in calendar:outside+=1
                key=(symbol,day)
                if key in seen:duplicates+=1
                seen.add(key)
        missing_rows=sum((s,d) not in seen for s in spec.symbols for d in spec.calendar)
        report.update(checks_complete=True,duplicate_keys=duplicates,invalid_key_rows=bad_keys,invalid_dates=bad_dates,
            out_of_calendar_rows=outside,invalid_numbers=bad_numbers,actual_symbols=sorted(symbols),
            rows_per_symbol=dict(counts),missing_rows=missing_rows,
            quality_ready=bool(rows and not any([duplicates,bad_keys,bad_dates,outside,missing_rows,*bad_numbers.values()])
                and symbols==set(spec.symbols)))
    if digest(path)!=before:raise ValueError('snapshot changed during inspection')
    return report


def prepare_registration(path,spec):
    spec=RegistrationSpec.model_validate(spec);program=inspect_snapshot(path,spec.model_dump());s=spec.semantics
    pending=[]
    if not s.confirmed:pending.append('source_semantics_not_confirmed')
    if s.volume_unit=='unknown':pending.append('volume_unit_unknown')
    if s.adjustment=='unknown':pending.append('adjustment_unknown')
    warnings=['historical_availability_unknown_retrospective_only'] if s.available_time=='unknown' else []
    ready=registration_admission(program,spec.model_dump())['ready']
    status=('data_not_ready' if not program['quality_ready'] else 'needs_confirmation' if pending else
        'research_not_allowed' if not s.research_allowed else 'ready_for_registration')
    dataset_id='dataset_'+seal(dict(sha256=program['sha256'],spec=spec.model_dump()))
    source=DatasetCapability(dataset_id=dataset_id,snapshot='snapshots/'+program['sha256']+'.parquet',sha256=program['sha256'],
        symbols=spec.symbols,calendar=spec.calendar,available_time=s.available_time,availability_basis=s.availability_basis,
        research_allowed=s.confirmed and s.research_allowed,external_allowed=False,volume_unit=s.volume_unit,adjustment=s.adjustment)
    facts=DataFacts(dataset_id=dataset_id,version='registration:'+dataset_id,research_allowed=source.research_allowed,
        fields=program['fields'],numeric_fields=program['numeric_fields'],calendar=spec.calendar,symbols=spec.symbols,
        available_time=s.available_time,adjustment_verified=s.confirmed and s.adjustment=='close_times_factor',
        quality_ready=ready and calendar_ready(ASSOCIATION,spec.calendar))
    preview=dict(dataset_id=dataset_id,spec=spec.model_dump(),program=program,source=source.model_dump(),facts=facts.model_dump(),
        status=status,pending_confirmations=pending,warnings=warnings,semantics_origin='operator_declaration_not_program_proof')
    return dict(preview,preview_hash=seal(preview))


def read_registration(root,dataset_id):
    if not re.fullmatch('dataset_[0-9a-f]{64}',dataset_id):raise ValueError('invalid dataset ID')
    with connection(root) as c:
        source=c.execute('SELECT document FROM flow_sources WHERE dataset_id=?',(dataset_id,)).fetchone()
        facts=c.execute('SELECT source_hash,document FROM flow_v2_facts WHERE dataset_id=?',(dataset_id,)).fetchone()
    if source is None:raise FileNotFoundError('dataset not registered')
    path=Path(root)/'registrations'/(dataset_id+'.json')
    if not path.exists():return dict(dataset_id=dataset_id,status='registration_incomplete',program=None)
    record=json.loads(_file(Path(root),'registrations/'+dataset_id+'.json').read_bytes());p=record['registration']
    if p['dataset_id']!=dataset_id or seal({k:v for k,v in p.items() if k!='preview_hash'})!=p['preview_hash']:
        raise ValueError('registration manifest integrity failure')
    if (json.loads(source['document'])!=p['source'] or facts is None or facts['source_hash']!=seal(p['source']) or
        json.loads(facts['document'])!=p['facts']):raise ValueError('registration record mismatch')
    if digest(_file(Path(root),p['source']['snapshot']))!=p['source']['sha256']:raise ValueError('snapshot integrity failure')
    return p


def register_snapshot(flow,path,spec,*,expected_preview_hash,confirm_registration):
    if confirm_registration is not True:raise ValueError('explicit registration confirmation required')
    p=prepare_registration(path,spec)
    if p['preview_hash']!=expected_preview_hash:raise ValueError('registration preview changed')
    root=flow.ws.root;manifest=root/'registrations'/(p['dataset_id']+'.json')
    if manifest.exists():
        old=read_registration(root,p['dataset_id'])
        if old!=p:raise ValueError('existing registration conflicts')
        return old
    for name in ['snapshots','registrations']:
        target=root/name
        if target.is_symlink():raise ValueError('symlink registration directory')
        target.mkdir(exist_ok=True)
    destination=root/p['source']['snapshot']
    if destination.exists():
        if destination.is_symlink() or digest(destination)!=p['source']['sha256']:raise ValueError('existing snapshot conflicts')
    else:
        created=False
        try:
            with destination.open('xb') as output:
                created=True
                with Path(path).open('rb') as source:shutil.copyfileobj(source,output)
            if digest(destination)!=p['source']['sha256'] or digest(Path(path))!=p['source']['sha256']:
                raise ValueError('snapshot changed during copy')
        except Exception:
            if created:destination.unlink(missing_ok=True)
            raise
    flow.register_dataset(p['source']);flow.register_data_facts(p['facts'])
    record=dict(registration=p,confirmed_by=getpass.getuser())
    with manifest.open('x',encoding='utf-8') as output:output.write(canonical(record))
    return read_registration(root,p['dataset_id'])
