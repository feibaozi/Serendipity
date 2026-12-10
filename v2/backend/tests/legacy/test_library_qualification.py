"""Generic library qualification uses bounded real synthetic Parquet reads."""
import hashlib
import json
from pathlib import Path
import getpass
import pytest

import pyarrow as pa
import pyarrow.parquet as pq

from app.research_lab import catalogue_profile
from test_library_metadata import metadata
from test_research_lab_dialogue_u2 import env


_action_number = 0


def _qualify(root, intent, scope):
    """Each direct-domain test call represents a distinct persisted request."""
    global _action_number
    from app.research_lab import library_qualification as q
    from app.research_lab.planning import seal
    _action_number += 1
    action = dict(action_id=seal(['qualification-test', _action_number]), project=scope['project'],
        task_id='fixture-task', review_version=scope['review_version'], request_binding=scope['work_binding'],
        chain=scope['chain'], turn=_action_number)
    return q.qualify(root, intent, scope, action=action)


def test_shared_scan_filters_and_prunes_without_inventing_trading_dates(tmp_path):
    path = tmp_path / 'synthetic.parquet'
    pq.write_table(pa.Table.from_pylist([
        dict(symbol='Y', d='2026-01-01', value=123., private='NOT_SELECTED'),
        dict(symbol='X', d='2026-02-01', value=7., private='NOT_SELECTED'),
        dict(symbol='X', d='2026-02-02', value=9., private='NOT_SELECTED')]), path, row_group_size=1)
    query = catalogue_profile.Profile(op='catalogue_profile', dataset_id='candidate', symbol_field='symbol',
        date_field='d', fields=['value'], symbols=['X'], start='2026-02-01', end='2026-02-02')
    result, snapshot = catalogue_profile.scan(path, query, retain_rows=True)
    assert snapshot.column_names == ['symbol', 'd', 'value'] and snapshot.num_rows == 2
    assert result['scan_complete'] and result['matching_rows'] == 2
    assert result['trading_calendar_coverage_verified'] is False
    assert result['rows_examined_in_storage'] is None
    assert 'NOT_SELECTED' not in json.dumps(result) and '123' not in json.dumps(result)


@pytest.fixture
def library(env, metadata, tmp_path, monkeypatch):
    from app.research_lab import library_metadata, library_qualification as q
    from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
    source = tmp_path / 'local-library'
    folder = source / 'alpha/full'
    folder.mkdir(parents=True)
    path = folder / 'part.parquet'
    pq.write_table(pa.Table.from_pylist([
        dict(symbol='Y', d='2026-01-01', value=123., private='DO_NOT_EXPORT'),
        dict(symbol='X', d='2026-02-01', value=777.25, private='DO_NOT_EXPORT'),
        dict(symbol='X', d='2026-02-02', value=999.75, private='DO_NOT_EXPORT')]), path, row_group_size=1)
    (source / '.qdc').mkdir(parents=True)
    (source / '.qdc' / 'marker.json').write_text(json.dumps({'root_id':'qualification-qdc','format':'parquet'}),encoding='utf-8')
    dictionary={'数据集':[{'文件夹':'alpha','中文名':'甲目录','分组':'合成','周期':'日','表':[{'子文件夹':'full','中文':'甲表','字段':[
        {'字段':'symbol','类型':'VARCHAR','说明':'标的代码'},{'字段':'d','类型':'VARCHAR','说明':'日期'},
        {'字段':'value','类型':'DOUBLE','说明':'测试值'}]}]}]}
    (source / '数据字典.json').write_text(json.dumps(dictionary,ensure_ascii=False),encoding='utf-8')
    sku={'sku':'alpha','parts':{'full/part.parquet':dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        bytes=path.stat().st_size,date_min='2026-01-01',date_max='2026-02-02')}}
    (source / 'alpha' / '.sku.json').write_text(json.dumps(sku),encoding='utf-8')
    monkeypatch.setattr(library_metadata,'DEFAULT_SOURCE_ROOT',source)
    monkeypatch.setattr(library_metadata,'INDEX_PATH',tmp_path/'app-data'/'qdc_catalogue.sqlite')
    project = env.f.create(env.p['original_text'])
    chain = ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='a' * 64, role_design=True)
    candidate = next(item for item in library_metadata.discover()['items'] if item['logical_key'] == 'alpha')
    intent = dict(op='library_qualify', candidate_id=candidate['candidate_id'], symbol_field='symbol', date_field='d',
        fields=['value'], symbols=['X'], start='2026-02-01', end='2026-02-02')
    scope = dict(project=project, chain=chain, round_number=1, review_version='fixed-version', work_binding='fixed-request')
    return env, source, path, intent, scope


def test_qualification_to_trusted_generic_registration_without_fake_daily_columns(library):
    from app.research_lab import library_qualification as q
    e, source, path, intent, scope = library
    checked = _qualify(e.ws.root, intent, scope)
    assert checked['scan_complete'] and checked['matching_rows'] == 2
    policy=json.loads((q._directory(e.ws.root)/'policy.json').read_text(encoding='utf-8'))
    assert policy['authority_ref']==q.LOCAL_AUTHORITY_REF and 'source_root' not in policy
    assert checked['trading_calendar_coverage_verified'] is False
    assert all(x not in json.dumps(checked) for x in [str(source), '777.25', '999.75', 'DO_NOT_EXPORT'])
    registered = q.register(e.f, checked, scope)
    assert registered['operation'] == 'library_register'
    actual = e.f._source(registered['dataset_id'])
    facts = e.f._dataset_facts(actual.dataset_id)
    assert facts.fields == ['symbol', 'd', 'value', '__research_date']
    assert actual.volume_unit == actual.adjustment == actual.available_time == 'unknown'
    assert actual.external_allowed is False
    assert pq.read_table(e.ws.root / actual.snapshot).num_rows == 2
    assert q.register(e.f, checked, scope) == registered
    with e.ws.connection(readonly=True) as db:
        for name in ('flow_v2_plans', 'flow_v2_approvals', 'flow_v2_starts'):
            assert db.execute('SELECT count(*) FROM ' + name).fetchone()[0] == 0


def test_partial_cannot_register_and_wrong_scope_or_changed_source_is_rejected(library, monkeypatch):
    from app.research_lab import library_qualification as q
    e, source, path, intent, scope = library
    monkeypatch.setattr(catalogue_profile, 'MAX_ROWS', 1)
    checked = _qualify(e.ws.root, intent, scope)
    assert not checked['scan_complete'] and checked['status'] == 'partial'
    with pytest.raises(ValueError, match='complete'):
        q.register(e.f, checked, scope)
    monkeypatch.setattr(catalogue_profile, 'MAX_ROWS', 10000)
    checked = _qualify(e.ws.root, intent, scope)
    with pytest.raises(ValueError, match='scope'):
        q.register(e.f, checked, dict(scope, project='foreign'))
    pq.write_table(pa.Table.from_pylist([dict(symbol='X', d='2026-02-01', value=1.)]), path)
    with pytest.raises(ValueError, match='source changed'):
        q.register(e.f, checked, scope)


def test_same_size_partition_change_rejected_before_scan(library, monkeypatch):
    from app.research_lab import library_qualification as q
    e, _, path, intent, scope = library
    data = bytearray(path.read_bytes())
    data[len(data) // 2] ^= 1
    path.write_bytes(data)
    monkeypatch.setattr(q, '_scan_file', lambda *a, **kw: pytest.fail('unexpected scan'))
    with pytest.raises(ValueError, match='digest differs'):
        _qualify(e.ws.root, intent, scope)


def test_expired_chain_allows_only_explicit_review_local_reads(library, monkeypatch):
    from app.research_lab import library_qualification as q
    from app.research_lab import intraday_reads
    e, source, path, intent, scope = library
    q.admit(e.ws.root, source)
    with e.ws.connection() as db:
        doc = intraday_reads.chain_budget._document(db, scope['chain'])
        doc['expires_at'] = 1
        db.execute('UPDATE research_chains SET document=? WHERE chain_id=?', (json.dumps(doc),scope['chain']))
    with pytest.raises(intraday_reads.ResearchChainExpired):
        _qualify(e.ws.root, intent, scope)
    q.authorize_project_reads(e.ws.root, scope, authority_ref='test:read-only')
    assert _qualify(e.ws.root, intent, scope)['matching_rows'] == 2
    with pytest.raises(intraday_reads.ResearchChainExpired):
        _qualify(e.ws.root, intent, dict(scope,review_version='another-review'))
    with e.ws.connection() as db:
        with pytest.raises(intraday_reads.ResearchChainExpired):
            intraday_reads._check(db, scope['project'], scope['chain'], 1)
    q.admit(e.ws.root, source, denied_candidates=[intent['candidate_id']])
    with pytest.raises(PermissionError):
        _qualify(e.ws.root, intent, scope)


def test_namespace_denial_and_unknown_fields_never_read_or_register(library):
    from app.research_lab import library_qualification as q
    e, source, path, intent, scope = library
    with pytest.raises(ValueError, match='metadata fields'):
        _qualify(e.ws.root, dict(intent, fields=['private']), scope)
    q.admit(e.ws.root, source, authority_ref='current-goal:source-access-denial', denied_candidates=[intent['candidate_id']])
    with pytest.raises(PermissionError, match='denied'):
        _qualify(e.ws.root, intent, scope)


def test_registered_library_source_loses_permission_when_standing_access_changes(library):
    from app.research_lab import library_qualification as q
    from app.api import research_team_tools as tools
    e,source,path,intent,scope=library
    checked=_qualify(e.ws.root,intent,scope)
    registered=q.register(e.f,checked,scope)
    inspection=tools._catalogue_inspect(e.ws.root,registered['dataset_id'])
    q.admit(e.ws.root,source,authority_ref='current-goal:source-access-denial',denied_candidates=[intent['candidate_id']])
    assert e.f._source(registered['dataset_id']).research_allowed is False
    with pytest.raises((ValueError,PermissionError),match='denied|permission'):
        tools.require_current_result(e.ws.root,{},inspection)
    from app.research_lab.role_source_selection import _registered_source
    with pytest.raises(PermissionError,match='denied'):
        _registered_source(e.ws.root,registered['dataset_id'])


def test_multiple_files_date_keys_and_unicode_columns_have_complete_bounded_scope(library,monkeypatch):
    from datetime import date
    from app.research_lab import library_qualification as q
    e,source,path,intent,scope=library
    for index,day in enumerate([date(2026,2,1),date(2026,2,2)]):
        pq.write_table(pa.Table.from_pylist([dict(symbol='X',d=day,value=1.,经营活动现金流量=2.)]),
            path if index==0 else path.with_name('part2.parquet'))
    parts={}
    for name,day in [('full/part.parquet','2026-02-01'),('full/part2.parquet','2026-02-02')]:
        part=source/'alpha'/Path(*name.split('/'))
        parts[name]=dict(sha256=hashlib.sha256(part.read_bytes()).hexdigest(),bytes=part.stat().st_size,
            date_min=day,date_max=day)
    (source/'alpha'/'.sku.json').write_text(json.dumps({'sku':'alpha','parts':parts}),encoding='utf-8')
    dictionary_path=source/'数据字典.json'
    dictionary=json.loads(dictionary_path.read_text(encoding='utf-8'))
    dictionary['数据集'][0]['表'][0]['字段'].append({'字段':'经营活动现金流量','类型':'DOUBLE','说明':'现金流字段'})
    dictionary_path.write_text(json.dumps(dictionary,ensure_ascii=False),encoding='utf-8')
    from app.research_lab import library_metadata
    candidate=next(i for i in library_metadata.discover()['items'] if i['logical_key']=='alpha')
    intent=dict(intent,candidate_id=candidate['candidate_id'])
    intent=dict(intent,fields=['经营活动现金流量'])
    checked=_qualify(e.ws.root,intent,scope)
    assert checked['scan_complete'] and checked['matching_rows']==2 and checked['files_scanned']==2
    assert checked['trading_calendar_coverage_verified'] is False
    registered=q.register(e.f,checked,scope)
    from app.api import research_team_tools as tools
    inspection=tools._catalogue_inspect(e.ws.root,registered['dataset_id'])
    assert [c['name'] for c in inspection['actual_snapshot']['columns']]==['symbol','d','经营活动现金流量','__research_date']
    monkeypatch.setattr(catalogue_profile,'MAX_ROWS',1)
    partial=_qualify(e.ws.root,intent,scope)
    assert not partial['scan_complete'] and partial['rows_scanned']==1
    with pytest.raises(ValueError,match='complete'):
        q.register(e.f,partial,scope)


def test_integer_timestamp_requires_typed_transform_and_projects_local_date(library):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.research_lab import library_metadata, library_qualification as q
    e,source,path,intent,scope=library
    rows=[]
    for symbol,day,value in [('X','2026-02-01',7.),('X','2026-02-02',9.),('Y','2026-02-01',100.)]:
        stamp=int(datetime.fromisoformat(day+'T09:30:00').replace(tzinfo=ZoneInfo('Asia/Shanghai')).timestamp()*1000)
        rows.append(dict(symbol=symbol,ts=stamp,value=value,private='NO_EXPORT'))
    pq.write_table(pa.Table.from_pylist(rows),path,row_group_size=1)
    dictionary_path=source/'数据字典.json'
    dictionary=json.loads(dictionary_path.read_text(encoding='utf-8'))
    dictionary['数据集'][0]['表'][0]['字段'].append({'字段':'ts','类型':'BIGINT','说明':'时间戳'})
    dictionary_path.write_text(json.dumps(dictionary,ensure_ascii=False),encoding='utf-8')
    sku_path=source/'alpha'/'.sku.json'
    sku=json.loads(sku_path.read_text(encoding='utf-8'))
    sku['parts']['full/part.parquet'].update(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        bytes=path.stat().st_size,date_min='2026-02-01',date_max='2026-02-02')
    sku_path.write_text(json.dumps(sku),encoding='utf-8')
    candidate=next(i for i in library_metadata.discover()['items'] if i['logical_key']=='alpha')
    request=dict(intent,candidate_id=candidate['candidate_id'],date_field='ts')
    with pytest.raises(ValueError,match='explicit unit and timezone'):
        _qualify(e.ws.root,request,scope)
    transform=dict(kind='unix_epoch',unit='milliseconds',timezone='Asia/Shanghai',
        basis='Selected an explicit epoch unit and local timezone for a bounded date-key qualification.')
    checked=_qualify(e.ws.root,dict(request,timestamp_transform=transform),scope)
    assert checked['scan_complete'] and checked['coverage']['X']['dates']==['2026-02-01','2026-02-02']
    assert checked['normalized_date_field']=='__research_date'
    assert checked['timestamp_transform']==transform and checked['formal_execution_authorized'] is False
    assert 'NO_EXPORT' not in json.dumps(checked) and str(rows[0]['ts']) not in json.dumps(checked)
    registered=q.register(e.f,checked,scope)
    snapshot=q._directory(e.ws.root)/(checked['qualification_id']+'.parquet')
    schema=pq.read_schema(snapshot)
    assert schema.field('__research_date').type==pa.date32()


@pytest.mark.parametrize('change',['revoked','semantics','facts'])
def test_same_registration_never_overwrites_administrator_source_or_facts(library,change):
    from app.research_lab import library_qualification as q
    e,source,path,intent,scope=library
    checked=_qualify(e.ws.root,intent,scope)
    registered=q.register(e.f,checked,scope)
    dataset_id=registered['dataset_id']
    current=e.f._source(dataset_id)
    if change=='revoked':
        e.f.register_dataset(current.model_copy(update={'research_allowed':False}))
    elif change=='semantics':
        e.f.register_dataset(current.model_copy(update={'available_time':'source_verified','availability_basis':'Administrator verified source timing.'}))
    else:
        facts=e.f._dataset_facts(dataset_id)
        e.f.register_data_facts(facts.model_copy(update={'quality_ready':False}))
    def originals():
        with e.ws.connection(readonly=True) as db:
            return [tuple(db.execute('SELECT * FROM '+table+' WHERE dataset_id=?',(dataset_id,)).fetchone())
                for table in ('flow_sources','flow_v2_facts')]
    before=originals()
    with pytest.raises(ValueError,match='library registration changed'):
        q.register(e.f,checked,scope)
    assert originals()==before
