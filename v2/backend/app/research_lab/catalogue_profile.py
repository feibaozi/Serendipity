"""Bounded local snapshot qualification without returning observations."""
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Annotated, Literal

import pyarrow.parquet as pq
import pyarrow as pa
import pyarrow.dataset as ds
from pydantic import Field, model_validator

from . import data_catalogue, dialogue
from .planning import Contract, DatasetCapability, ResearchWorkspace, seal

MAX_ROWS = 10000
MAX_BATCH_BYTES = 8 * 1024 * 1024
MAX_ROW_GROUP_BYTES = 64 * 1024 * 1024
Name = Annotated[str, Field(pattern=r'^[A-Za-z_][A-Za-z0-9_]{0,63}$')]
Symbol = Annotated[str, Field(pattern=r'^[A-Za-z0-9_.-]{1,64}$')]


def require_date_window(start, end):
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if last < first or (last - first).days > 366:
        raise ValueError('distinct fields and objects with a bounded date interval required')


class Profile(Contract):
    op: Literal['catalogue_profile']
    dataset_id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,200}$')
    symbol_field: Name
    date_field: Name
    fields: list[Name] = Field(min_length=1,max_length=16)
    symbols: list[Symbol] = Field(min_length=1,max_length=64)
    start: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')
    end: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')

    @model_validator(mode='after')
    def bounded_scope(self):
        require_date_window(self.start, self.end)
        if (len(set(self.fields))!=len(self.fields) or len(set(self.symbols))!=len(self.symbols)
                or self.symbol_field==self.date_field):
            raise ValueError('distinct fields and objects with a bounded date interval required')
        return self


def _source(root,dataset_id):
    detail=data_catalogue.read_capability(root,dataset_id)
    if detail['source']['research_allowed'] is not True:
        raise ValueError('local research permission required')
    with dialogue.connection(root) as db:
        row=db.execute('SELECT document FROM flow_sources WHERE dataset_id=?',(dataset_id,)).fetchone()
    source=DatasetCapability.model_validate_json(row['document'])
    if {k:v for k,v in source.model_dump().items() if k!='snapshot'} != detail['source']:
        raise ValueError('registered source changed during profile')
    local=SimpleNamespace(root=Path(root).resolve())
    path=ResearchWorkspace._snapshot(local,source)
    identity=dict(dataset_id=dataset_id,source_version=seal(detail['source']),
        facts_version=seal(detail['facts']) if detail['facts'] else None,snapshot_sha256=source.sha256)
    return path,detail,identity


def verify(root,result):
    _,_,current=_source(root,result['dataset_id'])
    if any(result[key]!=value for key,value in current.items()):
        raise ValueError('profile source version or permission changed')


def _day(value):
    if isinstance(value,datetime):
        return None
    if isinstance(value,date):
        return value
    if isinstance(value,str):
        if len(value)!=10 or value[4]!='-' or value[7]!='-':
            return None
        try:return date.fromisoformat(value)
        except ValueError:return None
    return None


def symbol_values(schema, field, symbols):
    """Adapt logical object IDs to storage types before Arrow row-group pruning."""
    kind = schema.field(field).type
    if pa.types.is_string(kind) or pa.types.is_large_string(kind):
        return pa.array(symbols, type=kind)
    if pa.types.is_integer(kind):
        try:
            values = [int(value) for value in symbols]
            if any(str(value) != original for value, original in zip(values, symbols)):
                raise ValueError('noncanonical integer')
            return pa.array(values, type=kind)
        except (ValueError, OverflowError, pa.ArrowException):
            raise ValueError('symbol values do not match the integer storage type') from None
    raise ValueError('symbol storage type must be string or integer')


def scan(path,spec,*,retain_rows=False,row_limit=None):
    """Bounded shared qualification; retained observations never leave local tools."""
    start,end=date.fromisoformat(spec.start),date.fromisoformat(spec.end)
    columns=list(dict.fromkeys([spec.symbol_field,spec.date_field,*spec.fields]))
    scanned=matching=duplicates=invalid_keys=0
    nulls=dict.fromkeys(columns,0)
    coverage={symbol:set() for symbol in spec.symbols}
    seen=set()
    reason=None
    retained=[]
    with pq.ParquetFile(path) as parquet:
        if set(columns)-set(parquet.schema_arrow.names):
            raise ValueError('selected profile field is absent from registered snapshot')
        if any(parquet.schema_arrow.field(name).type.num_fields for name in columns):
            raise ValueError('qualification requires scalar snapshot fields')
        date_type=parquet.schema_arrow.field(spec.date_field).type
        if pa.types.is_timestamp(date_type):
            raise ValueError('timestamp values cannot automatically establish a trading date')
        if not (pa.types.is_string(date_type) or pa.types.is_large_string(date_type)
                or pa.types.is_date32(date_type) or pa.types.is_date64(date_type)):
            raise ValueError('qualification requires an explicit ISO date or date-typed key')
        date_values=(spec.start,spec.end) if pa.types.is_string(date_type) or pa.types.is_large_string(date_type) else (start,end)
        predicate=(ds.field(spec.symbol_field).isin(symbol_values(parquet.schema_arrow, spec.symbol_field, spec.symbols))
                   & (ds.field(spec.date_field)>=pa.scalar(date_values[0],type=date_type))
                   & (ds.field(spec.date_field)<=pa.scalar(date_values[1],type=date_type)))
        total=parquet.metadata.num_rows
        fragments=ds.dataset(path,format='parquet').get_fragments(filter=predicate)
        for fragment in fragments:
            for selected in fragment.split_by_row_group(filter=predicate):
                selected_bytes=0
                for info in selected.row_groups:
                    group=parquet.metadata.row_group(info.id)
                    selected_bytes+=sum(group.column(i).total_uncompressed_size for i in range(group.num_columns)
                                        if group.column(i).path_in_schema in columns)
                if selected_bytes>MAX_ROW_GROUP_BYTES:
                    reason='row_group_byte_limit'
                    break
                scanner=selected.scanner(schema=parquet.schema_arrow,columns=columns,filter=predicate,
                                         batch_size=512,use_threads=False)
                for batch in scanner.to_batches():
                    from . import library_batch_metrics
                    library_batch_metrics.decode(batch)
                    if batch.nbytes>MAX_BATCH_BYTES:
                        reason='batch_byte_limit'
                        break
                    for row in batch.to_pylist():
                        if scanned >= (MAX_ROWS if row_limit is None else min(MAX_ROWS,row_limit)):
                            reason='row_limit'
                            break
                        scanned+=1
                        raw_symbol=row[spec.symbol_field]
                        symbol=str(raw_symbol) if raw_symbol is not None else None
                        day=_day(row[spec.date_field])
                        if not isinstance(symbol,str) or day is None:
                            invalid_keys+=1
                            continue
                        matching+=1
                        key=(symbol,day)
                        duplicates+=int(key in seen)
                        seen.add(key)
                        coverage[symbol].add(day.isoformat())
                        if retain_rows:retained.append(row)
                        for field in columns:
                            nulls[field]+=int(row[field] is None)
                    if reason:break
                if reason:break
            if reason:break
        output_schema=pa.schema([parquet.schema_arrow.field(name) for name in columns])
    complete=reason is None
    result=dict(scan_complete=complete,bounded_reason=reason,
        snapshot_rows=total,rows_scanned=scanned,matching_rows=matching,invalid_key_rows=invalid_keys,
        scan_scope='requested_objects_and_dates',rows_examined_in_storage=None,
        rows_scanned_basis='rows_returned_by_scope_filter',invalid_key_scope='filtered_rows_only',
        null_counts=nulls,null_count_scope='matching_rows_only',duplicate_key_rows=duplicates,
        duplicate_key_fields=[spec.symbol_field,spec.date_field],
        coverage={symbol:dict(dates=sorted(days),date_count=len(days)) for symbol,days in coverage.items()},
        verification_scope='local_data_qualification_only',observed_coverage_checked=True,
        coverage_basis='selected_date_field_values',trading_calendar_coverage_verified=False)
    return result,pa.Table.from_pylist(retained,schema=output_schema) if retain_rows else None


def run(root,intent):
    spec=Profile.model_validate(intent)
    path,detail,identity=_source(root,spec.dataset_id)
    checked,_=scan(path,spec)
    result=dict(operation='catalogue_profile',status='available' if checked['scan_complete'] else 'partial',**identity,
        request=spec.model_dump(mode='json'),**checked,
        semantics={key:detail['source'][key] for key in ('available_time','adjustment','volume_unit')},
        semantics_origin='registered_source_metadata',semantics_verified_against_observations=False,
        research_allowed=True,external_allowed=detail['source']['external_allowed'],formal_execution_authorized=False)
    verify(root,result)
    return result
