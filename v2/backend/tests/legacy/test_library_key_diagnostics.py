"""Key diagnostics use only the bounded synthetic fixture; a format never grants adoption."""
import hashlib
import json
import os

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.research_lab import catalogue_profile, library_key_diagnostics as diagnostics
from app.research_lab import library_metadata, library_qualification as qualification
from test_library_qualification import library, metadata, env


def source(library):
    e,root,path,_,scope=library
    table=pa.table(dict(symbol=['005511.ZXCV','006622.ZXCV','lower_token'],
                        d=[1750000000001,1750000000002,1750000000003],
                        value=[14.,15.,16.],private=['PRIVATE_MARKER']*3))
    pq.write_table(table,path,compression='NONE')
    sku_path=root/'alpha'/'.sku.json'
    sku=json.loads(sku_path.read_text(encoding='utf8'))
    sku['parts']['full/part.parquet'].update(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                                             bytes=path.stat().st_size)
    sku_path.write_text(json.dumps(sku),encoding='utf8')
    item=next(i for i in library_metadata.discover()['items'] if i['logical_key']=='alpha')
    request=dict(op='library_key_diagnostics',candidate_id=item['candidate_id'],symbol_field='symbol',
                 date_field='d',start='2026-02-01',end='2026-02-02')
    return e.ws.root,root,path,scope,request


def test_sample_confirms_only_physical_shape_and_size_and_never_exports_keys(library,monkeypatch):
    root,_,path,scope,req=source(library)
    original=hashlib.sha256(path.read_bytes()).hexdigest()
    controlled=pq.ParquetFile.iter_batches
    columns=[]
    def watched(self,*args,**kwargs):
        columns.append(kwargs['columns'])
        return controlled(self,*args,**kwargs)
    monkeypatch.setattr(pq.ParquetFile,'iter_batches',watched)
    result=diagnostics.diagnose(root,req,scope)
    assert columns==[['symbol','d']]
    assert result['sampled_rows']==3 and result['physical_rows']==3
    assert result['integer_digit_widths']=={'13':3}
    assert result['symbol_shapes']=={'digit:6/dot:1/upper:4':2,'lower:5/underscore:1/lower:5':1}
    assert result['timestamp_unit']=='unknown' and not result['format_confirmed']
    assert result['partition_sample']['declared_start']=='2026-01-01'
    assert result['external_allowed'] is result['formal_execution_authorized'] is False
    assert 'qualification_id' not in result
    text=json.dumps(result)
    assert all(x not in text for x in ['005511','006622','ZXCV','lower_token','PRIVATE_MARKER','17500000000',str(path),'part.parquet'])
    assert diagnostics.verify(root,result,scope) is None
    assert original==hashlib.sha256(path.read_bytes()).hexdigest()


def test_diagnostic_rechecks_scope_changed_sample_and_denial(library):
    root,src,path,scope,req=source(library)
    result=diagnostics.diagnose(root,req,scope)
    with pytest.raises(ValueError,match='scope'):diagnostics.verify(root,result,dict(scope,work_binding='wrong'))
    with pytest.raises(ValueError,match='receipt changed'):diagnostics.verify(root,dict(result,sampled_rows=20000),scope)
    st=path.stat()
    # Same length and timestamp, even the same shape. The bounded private sample fingerprint must change.
    raw=path.read_bytes()
    assert b'005511.ZXCV' in raw
    path.write_bytes(raw.replace(b'005511.ZXCV',b'009911.ZXCV'))
    os.utime(path,ns=(st.st_atime_ns,st.st_mtime_ns))
    with pytest.raises(ValueError,match='source or receipt changed'):diagnostics.verify(root,result,scope)
    qualification.admit(root,src,denied_candidates=[req['candidate_id']])
    with pytest.raises(PermissionError):diagnostics.diagnose(root,req,scope)


def test_partition_window_budget_and_non_key_guards(library,monkeypatch):
    root,_,_,scope,req=source(library)
    result=diagnostics.diagnose(root,dict(req,start='2025-01-01',end='2025-01-02'),scope)
    assert result['code']=='manifest_window_uncovered' and result['sampled_rows']==0
    with pytest.raises(ValueError):diagnostics.diagnose(root,dict(req,date_field='private'),scope)
    with pytest.raises(ValueError):diagnostics.diagnose(root,dict(req,end='2030-12-31'),scope)
    with pytest.raises(ValueError):diagnostics.diagnose(root,dict(req,date_field='symbol'),scope)
    monkeypatch.setattr(catalogue_profile,'MAX_ROW_GROUP_BYTES',1)
    result=diagnostics.diagnose(root,req,scope)
    assert result['bounded_reason']=='row_group_byte_limit' and result['sampled_rows']==0
    assert result['physical_rows']==3 and result['status']=='partial'


def test_empty_unknown_and_declared_windows_keep_separate_meanings(library):
    root,src,path,scope,req=source(library)
    empty=pa.table(dict(symbol=pa.array([],type=pa.string()), d=pa.array([],type=pa.int64())))
    pq.write_table(empty,path)
    sku_path=src/'alpha'/'.sku.json'
    sku=json.loads(sku_path.read_text(encoding='utf8'))
    part=sku['parts']['full/part.parquet']
    part.update(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),bytes=path.stat().st_size)
    sku_path.write_text(json.dumps(sku),encoding='utf8')
    def request():
        item=next(i for i in library_metadata.discover()['items'] if i['logical_key']=='alpha')
        return dict(req,candidate_id=item['candidate_id'])
    result=diagnostics.diagnose(root,request(),scope)
    assert result['code']=='sample_partition_empty' and result['physical_rows']==0
    assert 'matching_rows' not in result and result['rows_filtered_by_requested_window'] is False
    del part['date_min']
    sku_path.write_text(json.dumps(sku),encoding='utf8')
    result=diagnostics.diagnose(root,request(),scope)
    assert result['code']=='manifest_window_unknown' and result['status']=='partial'
    assert result['physical_rows'] is None and result['partition_sample'] is None
