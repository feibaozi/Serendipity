"""Bounded local data qualification reports counts, never values or research results."""
import json
from contextlib import closing
import sqlite3

import pandas as pd
import pytest

from app.research_lab import catalogue_profile as profile
from app.research_lab.planning import DatasetCapability, digest
from test_round_catalogue_discovery import env, initial_owner, lead_start


def register(e):
    path = e.ws.root/'profile.parquet'
    pd.DataFrame([
        dict(stock_code='X',trade_date='2026-01-02',close=123456.7),
        dict(stock_code='X',trade_date='2026-01-02',close=None),
        dict(stock_code='Y',trade_date='2026-01-05',close=876543.2),
    ]).to_parquet(path)
    e.f.register_dataset(DatasetCapability(dataset_id='profile_source',snapshot=path.name,sha256=digest(path),
        symbols=['X','Y'],calendar=['2026-01-02','2026-01-05'],available_time='unknown',
        volume_unit='unknown',adjustment='unknown',external_allowed=False))
    return dict(op='catalogue_profile',dataset_id='profile_source',symbol_field='stock_code',date_field='trade_date',
        fields=['close'],symbols=['X','Y','Z'],start='2026-01-02',end='2026-01-05')


def test_scanned_qualification_has_coverage_nulls_duplicates_and_no_raw_values(env):
    intent=register(env)
    result=profile.run(env.ws.root,intent)
    assert result['status']=='available' and result['scan_complete']
    assert result['rows_scanned']==3 and result['matching_rows']==3
    assert result['duplicate_key_rows']==1 and result['null_counts']['close']==1
    assert result['coverage']['X']['dates']==['2026-01-02']
    assert result['coverage']['Z']['dates']==[]
    assert result['semantics']['available_time']=='unknown'
    assert result['coverage_basis']=='selected_date_field_values'
    assert result['trading_calendar_coverage_verified'] is False
    wire=json.dumps(result)
    assert '123456.7' not in wire and '876543.2' not in wire
    assert str(env.ws.root) not in wire and 'profile.parquet' not in wire
    profile.verify(env.ws.root,result)


def test_resource_bound_is_honest_and_cannot_claim_complete(env,monkeypatch):
    intent=register(env)
    monkeypatch.setattr(profile,'MAX_ROWS',2)
    result=profile.run(env.ws.root,intent)
    assert not result['scan_complete'] and result['status']=='partial'
    assert result['rows_scanned']==2
    assert result['bounded_reason']=='row_limit'


def test_requested_scope_is_filtered_before_the_row_limit(env):
    intent=register(env)
    path=env.ws.root/'filtered.parquet'
    pd.DataFrame([dict(stock_code='Y',trade_date='2026-01-02',close=1.) for _ in range(10001)] + [
        dict(stock_code='X',trade_date='2026-01-05',close=2.)]).to_parquet(path)
    source=env.f._source('profile_source').model_dump()
    env.f.register_dataset(DatasetCapability.model_validate(dict(source,dataset_id='filtered_source',
        snapshot=path.name,sha256=digest(path))))
    result=profile.run(env.ws.root,dict(intent,dataset_id='filtered_source',symbols=['X']))
    assert result['scan_complete'] and result['matching_rows']==1
    assert result['coverage']['X']['dates']==['2026-01-05']
    assert result['rows_examined_in_storage'] is None
    assert result['scan_scope']=='requested_objects_and_dates'


def test_permission_version_and_snapshot_are_rechecked(env):
    intent=register(env)
    result=profile.run(env.ws.root,intent)
    source=env.f._source('profile_source').model_dump()
    env.f.register_dataset(DatasetCapability.model_validate(dict(source,research_allowed=False)))
    with pytest.raises(ValueError,match='permission'):
        profile.verify(env.ws.root,result)


def test_arbitrary_sql_fields_and_paths_cannot_be_submitted(env):
    intent=register(env)
    for extra in ({'sql':'select close from input'},{'path':'C:/private'},{'operation':'count_up_days'}):
        with pytest.raises(ValueError):profile.run(env.ws.root,dict(intent,**extra))


def test_snapshot_and_semantic_versions_cannot_be_reused_after_change(env):
    intent=register(env)
    result=profile.run(env.ws.root,intent)
    path=env.ws.root/'profile.parquet'
    with path.open('ab') as f:f.write(b'changed')
    with pytest.raises(ValueError,match='snapshot integrity'):
        profile.verify(env.ws.root,result)


def test_resource_byte_bound_prevents_large_row_group_decoding(env,monkeypatch):
    intent=register(env)
    monkeypatch.setattr(profile,'MAX_ROW_GROUP_BYTES',1)
    result=profile.run(env.ws.root,intent)
    assert result['status']=='partial' and not result['scan_complete']
    assert result['rows_scanned']==0 and result['bounded_reason']=='row_group_byte_limit'


def test_timestamp_is_not_automatically_converted_to_a_trading_date(env):
    intent=register(env)
    path=env.ws.root/'timestamp.parquet'
    pd.DataFrame([dict(stock_code='X',trade_date=pd.Timestamp('2026-01-02T00:30:00+08:00'),close=42.)]).to_parquet(path)
    source=env.f._source('profile_source').model_dump()
    env.f.register_dataset(DatasetCapability.model_validate(dict(source,dataset_id='timestamp_source',
        snapshot=path.name,sha256=digest(path))))
    with pytest.raises(ValueError,match='timestamp.*trading date'):
        profile.run(env.ws.root,dict(intent,dataset_id='timestamp_source'))


def test_batch_byte_limit_never_claims_complete_coverage(env,monkeypatch):
    intent=register(env)
    monkeypatch.setattr(profile,'MAX_BATCH_BYTES',1)
    result=profile.run(env.ws.root,intent)
    assert result['status']=='partial' and not result['scan_complete']
    assert result['rows_scanned']==0 and result['bounded_reason']=='batch_byte_limit'


def test_profile_is_declared_for_sdk_and_retained_at_normal_tool_boundary(initial_owner,env):
    from app.api import research_team_tools as tools
    from app.api.research_internal_check import operation_schema
    from app.research_lab import specialist_pilot
    from jsonschema import validate
    from test_round_catalogue_adoption import dispatch

    scene=initial_owner
    task,request=dispatch(scene)
    intent=register(env)
    validate(intent,operation_schema('catalogue_profile'))
    native=specialist_pilot.sdk_method_tool_contract()
    assert any(item.get('properties',{}).get('op',{}).get('const')=='catalogue_profile'
               for item in native['schema']['oneOf'])
    raw=dict(tool_request=intent)
    scene['outputs'].append(raw)
    assert scene['provider'].role('data',request)==raw
    args=(scene['root'],scene['project'],scene['version'],task['task_id'],request['binding'],scene['chain'],1,raw)
    result=tools.accept(*args,turn=0)
    assert result['status']=='available' and result['scan_complete']
    assert tools.accept(*args,turn=0)==result
    with closing(sqlite3.connect(scene['path'])) as db:
        history=tools.consumed_history(db,scene['version'],task['task_id'],request['binding'],0)
        assert len(history)==1
        receipt=tools.validate_source(db,scene['version'],history[0]['ref'])
        assert json.loads(receipt['value'])==result
        assert receipt['evidence_kind']=='availability_evidence'
    serialized=json.dumps(result)
    assert '123456.7' not in serialized and str(env.ws.root) not in serialized
    source=env.f._source('profile_source').model_dump()
    env.f.register_dataset(DatasetCapability.model_validate(dict(source,research_allowed=False)))
    with pytest.raises(ValueError,match='permission'):
        tools.accept(*args,turn=0)
