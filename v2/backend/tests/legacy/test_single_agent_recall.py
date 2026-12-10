import json
import os
import sqlite3
from app.research_lab import single_agent as agent


def test_recall_checks_current_source_before_returning_details(tmp_path, monkeypatch):
    source = tmp_path / 'source'
    (source / '.qdc').mkdir(parents=True)
    (source / '.qdc/marker.json').write_text('{}')
    (source / '数据字典.json').write_text('{}')
    monkeypatch.setattr(agent.library_metadata, '_source_root', lambda: source)
    monkeypatch.setattr(agent.library_metadata, 'discover', lambda *a,**kw: dict(
        items=[{'candidate_id':'example'}],page={},catalogue_version='v'))
    directory = tmp_path / 'session'
    tools = {t.name:t for t in agent.research_tools(directory)}
    output = tools['catalogue'].invoke({})
    assert tools['recall'].invoke({'reference': output['reference']})['items']
    (source / '数据字典.json').write_text('{"changed":true}')
    assert tools['recall'].invoke({'reference': output['reference']})['status'] == 'stale'
    def denied():
        raise PermissionError('Read revoked')
    monkeypatch.setattr(agent.library_metadata, '_source_root', denied)
    assert tools['recall'].invoke({'reference': output['reference']})['status'] == 'source_unavailable'


def test_real_coverage_wrapper_invalidates_modified_partition(tmp_path, monkeypatch):
    source = tmp_path / 'source'
    (source / '.qdc').mkdir(parents=True)
    (source / '.qdc/marker.json').write_text('{}')
    (source / '数据字典.json').write_text('{}')
    (source / 'dataset').mkdir()
    partition = source / 'dataset/part.parquet'
    partition.write_bytes(b'synthetic')
    directory = tmp_path / 'session'
    (directory / 'index').mkdir(parents=True)
    candidate = 'library_'+'a'*64
    item = dict(dataset_folder='dataset',
        partitions=[dict(partition='part.parquet',bytes=partition.stat().st_size)])
    with sqlite3.connect(directory / 'index/qdc_catalogue.sqlite') as db:
        db.execute('CREATE TABLE catalogue_items(candidate_id TEXT,item_json TEXT)')
        db.execute('INSERT INTO catalogue_items VALUES (?,?)',(candidate,json.dumps(item)))
    monkeypatch.setattr(agent.library_metadata, '_source_root', lambda: source)
    executions = []
    def read(*a,**kw):
        executions.append(1)
        return dict(scan_complete=True, matching_rows=2)
    monkeypatch.setattr(agent.single_agent_tools, 'coverage',read)
    tool = next(t for t in agent.research_tools(directory) if t.name=='check_coverage')
    args=dict(candidate_id=candidate,symbol_field='symbol',date_field='date',
              symbols=['X'],start='2026-03-01',end='2026-03-31')
    tool.invoke(args)
    assert tool.invoke(args)['reused']
    assert len(executions)==1
    stat = partition.stat()
    os.utime(partition, ns=(stat.st_atime_ns,stat.st_mtime_ns+1_000_000_000))
    tool.invoke(args)
    assert len(executions)==2
