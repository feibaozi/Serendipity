"""A diagnostic about key formats in a bounded manifest partition, never a data qualification."""
from collections import Counter
from hashlib import sha256
from itertools import groupby
from typing import Literal

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import Field, model_validator

from . import catalogue_profile, library_metadata, library_qualification as library
from .planning import Contract, seal


class KeyDiagnostics(Contract):
    op: Literal['library_key_diagnostics']
    candidate_id: str = Field(pattern=r'^library_[a-f0-9]{64}$')
    symbol_field: library.FieldName
    date_field: library.FieldName
    start: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')
    end: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')

    @model_validator(mode='after')
    def bounded_keys(self):
        catalogue_profile.require_date_window(self.start, self.end)
        if self.symbol_field == self.date_field or library.NORMALIZED_DATE_FIELD in (self.symbol_field,self.date_field):
            raise ValueError('two distinct source key columns required')
        return self


def _category(char):
    if '0' <= char <= '9':
        return 'digit'
    if 'A' <= char <= 'Z':
        return 'upper'
    if 'a' <= char <= 'z':
        return 'lower'
    return {'.':'dot', '-':'dash', '_':'underscore'}.get(char, 'other')


def _shape(value):
    if value is None:
        return 'null'
    if type(value) is int:
        return 'integer:' + str(len(str(abs(value))))
    if not isinstance(value, str):
        return 'other_type'
    if not value or len(value)>64:
        return 'empty' if not value else 'over_64_chars'
    parts = [name+':'+str(sum(1 for _ in group)) for name,group in groupby(map(_category,value))]
    return '/'.join(parts) if len(parts)<=8 else 'mixed_shape'


def _type(dtype):
    if pa.types.is_integer(dtype) or pa.types.is_string(dtype) or pa.types.is_large_string(dtype):
        return str(dtype)
    if pa.types.is_date(dtype):
        return 'date'
    if pa.types.is_timestamp(dtype):
        return 'timestamp'
    if pa.types.is_binary(dtype) or pa.types.is_large_binary(dtype):
        return 'binary'
    return 'other'


def _current(root, spec, scope):
    library._gate(root, scope)
    metadata = library_metadata.discover(spec.candidate_id)
    policy = library._policy(root, spec.candidate_id)
    item = metadata['item']
    if not {spec.symbol_field,spec.date_field} <= {field['name'] for field in item['fields']}:
        raise ValueError('selected fields are outside library metadata fields')
    try:
        files = library._files(policy,item,spec)
    except FileNotFoundError as error:
        if error.args != ('no manifest partitions cover the requested scope',):
            raise
        files = []
    return seal(policy),metadata['catalogue_version'],files


def _identity(files):
    result=[]
    for path,part in files:
        st=path.stat()
        result.append((part['sha256'],st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns))
    return result


def _sample(path, spec, result):
    """Hash the bounded batch privately for later proof, returning aggregates only."""
    with path.open('rb') as stream:
        stream.seek(-8,2)
        footer=stream.read(8)
        if footer[4:] != b'PAR1':
            raise ValueError('invalid diagnostic parquet footer')
        if int.from_bytes(footer[:4],'little') > catalogue_profile.MAX_BATCH_BYTES:
            result['bounded_reason']='footer_byte_limit'
            return None
        with pq.ParquetFile(stream,pre_buffer=False) as pf:
            result['physical_rows']=pf.metadata.num_rows
            keys=[spec.symbol_field,spec.date_field]
            if not set(keys)<=set(pf.schema_arrow.names):
                raise ValueError('selected profile field is absent from registered snapshot')
            types=[_type(pf.schema_arrow.field(key).type) for key in keys]
            result['symbol_type'],result['date_type']=types
            if 'other' in types:
                result['bounded_reason']='unsupported_key_type'
                return None
            for i in range(pf.num_row_groups):
                group=pf.metadata.row_group(i)
                if not group.num_rows:
                    continue
                size=sum(group.column(c).total_uncompressed_size for c in range(group.num_columns)
                         if group.column(c).path_in_schema in keys)
                if size>catalogue_profile.MAX_ROW_GROUP_BYTES:
                    result['bounded_reason']='row_group_byte_limit'
                    return None
                batch=next(pf.iter_batches(batch_size=min(4096,catalogue_profile.MAX_ROWS),
                                           row_groups=[i],columns=keys,use_threads=False),None)
                if batch is None:
                    return None
                if batch.nbytes>catalogue_profile.MAX_BATCH_BYTES:
                    result['bounded_reason']='batch_byte_limit'
                    return None
                result['sampled_rows']=batch.num_rows
                symbols=batch.column(batch.schema.get_field_index(spec.symbol_field)).to_pylist()
                dates=batch.column(batch.schema.get_field_index(spec.date_field)).to_pylist()
                shapes=Counter(map(_shape,symbols))
                reported=dict(shapes.most_common(16))
                if len(shapes)>len(reported):
                    reported['other_shapes']=sum(shapes.values())-sum(reported.values())
                result['symbol_shapes']=reported
                result['integer_digit_widths']=dict(Counter(str(len(str(abs(n)))) for n in dates if type(n)is int))
                if batch.num_rows < pf.metadata.num_rows:
                    result['bounded_reason']='one_key_batch'
                return sha256(batch.serialize()).hexdigest()
    return None


def _inspect(root, spec, scope):
    policy,version,files=_current(root,spec,scope)
    before=_identity(files)
    eligible=[(n,path,part) for n,(path,part) in enumerate(files,1) if part['date_range_known']]
    result=dict(operation=spec.op,candidate_id=spec.candidate_id,catalogue_version=version,
        policy_ref=policy,scope=scope,request=spec.model_dump(),manifest_partitions=len(files),
        partition_sample=None,physical_rows=None,sampled_rows=0,symbol_type=None,date_type=None,
        symbol_shapes={},integer_digit_widths={},bounded_reason=None,format_confirmed=False,
        sample_scope='manifest_overlapping_partition_key_columns',rows_filtered_by_requested_window=False,
        full_partition_digest_verified=False,
        timestamp_unit='unknown',formal_execution_authorized=False,external_allowed=False)
    sample_hash=None
    if eligible:
        n,path,part=eligible[0]
        result['partition_sample']=dict(ordinal=n,declared_start=part['date_min'],declared_end=part['date_max'])
        sample_hash=_sample(path,spec,result)
        result['partition_sample'].update(physical_rows=result['physical_rows'],sampled_rows=result['sampled_rows'])
        if len(files)>1 and result['bounded_reason'] is None:
            result['bounded_reason']='one_manifest_partition'
        if result['sampled_rows']:
            code='key_sample_observed'
        elif result['physical_rows']==0:
            code='sample_partition_empty'
        else:
            code='key_format_unconfirmed'
    else:
        code='manifest_window_uncovered' if not files else 'manifest_window_unknown'
        if files:
            result['bounded_reason']='manifest_dates_unknown'
    result['code']=code
    result['status']='partial' if result['bounded_reason'] or code=='manifest_window_unknown' else 'available'
    new_policy,new_version,again=_current(root,spec,scope)
    if (new_policy,new_version,_identity(again))!=(policy,version,before):
        raise ValueError('library source changed during key diagnostics')
    identity=seal(dict(result=result,source=before,batch=sample_hash))
    result['diagnostic_id']=identity
    return result


def diagnose(root,intent,scope):
    spec=KeyDiagnostics.model_validate(intent)
    try:
        return _inspect(root,spec,scope)
    except (pa.ArrowException,OSError) as error:
        if isinstance(error, PermissionError):
            if error.filename is not None:
                raise PermissionError('library key diagnostic source access denied') from error
            raise
        raise ValueError('library key diagnostic source unavailable') from error


def verify(root,result,scope):
    if result.get('scope')!=scope:
        raise ValueError('library key diagnostic scope changed')
    if diagnose(root,result['request'],scope)!=result:
        raise ValueError('library key diagnostic source or receipt changed')
