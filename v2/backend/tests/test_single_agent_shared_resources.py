from pathlib import Path
import pytest
from app.research_lab.single_agent_cache import ToolResults


def test_two_sessions_share_only_complete_successful_cache(tmp_path):
    calls=[]
    first,second=ToolResults(tmp_path/'shared'),ToolResults(tmp_path/'shared')
    compute=lambda: calls.append(1) or {'matching_rows':7,'scan_complete':True}
    first.invoke('coverage',{'symbols':['X']},'source1',lambda:None,compute)
    assert second.invoke('coverage',{'symbols':['X']},'source1',lambda:None,compute)['reused']
    second.invoke('coverage',{'symbols':['X']},'source2',lambda:None,compute)
    second.invoke('coverage',{'symbols':['Y']},'source2',lambda:None,compute)
    assert len(calls)==3
    for status in ['failed','platform_error','source_unavailable','unknown']:
        for _ in range(2):
            second.invoke('coverage',{'failure':status},'source',lambda:None,
                lambda: calls.append(status) or {'status':status})
    assert len(calls)==11


def test_library_is_a_normal_shared_directory_separate_from_cache(tmp_path,monkeypatch):
    from app.research_lab import single_agent_shared as shared
    monkeypatch.setattr(shared,'ROOT',tmp_path/'shared')
    library=shared.library()
    assert (library/'data-notes').is_dir() and (library/'methods').is_dir()
    assert not shared.cache().is_relative_to(library)
    (library/'data-notes'/'experience.md').write_text('known range only',encoding='utf-8')
    assert (shared.library()/'data-notes'/'experience.md').read_text(encoding='utf-8')=='known range only'


def test_normal_tools_share_catalogue_and_keep_current_index_usable(tmp_path,monkeypatch):
    import json,sqlite3
    from types import SimpleNamespace
    from app.research_lab import single_agent as agent,single_agent_shared as shared
    monkeypatch.setattr(shared,'ROOT',tmp_path/'shared')
    source=tmp_path/'source';(source/'.qdc').mkdir(parents=True)
    (source/'.qdc/marker.json').write_text('{}')
    (source/'数据字典.json').write_text('{}')
    (source/'rows.parquet').write_bytes(b'fixture')
    candidate='library_'+'a'*64
    item=dict(candidate_id=candidate,table_label='metric',fields=[{'name':'value'}],dataset_folder='.',
              partitions=[{'partition':'rows.parquet','bytes':7}])
    discoveries=[];reads=[]
    monkeypatch.setattr(agent.library_metadata,'_source_root',lambda:source)
    def discover(*a,index_root,**kw):
        discoveries.append(1);index_root.mkdir(parents=True,exist_ok=True)
        with sqlite3.connect(index_root/'qdc_catalogue.sqlite') as db:
            db.execute('CREATE TABLE catalogue_items(candidate_id TEXT,item_json TEXT)')
            db.execute('INSERT INTO catalogue_items VALUES (?,?)',(candidate,json.dumps(item)))
        return dict(status='available',item=item)
    monkeypatch.setattr(agent.library_metadata,'discover',discover)
    monkeypatch.setattr(agent.single_agent_tools,'coverage',lambda *a: reads.append(1) or dict(matching_rows=7,scan_complete=True))
    one=tmp_path/'one';two=tmp_path/'two';one.mkdir();two.mkdir()
    first={t.name:t for t in agent.research_tools(one,SimpleNamespace())}
    second={t.name:t for t in agent.research_tools(two,SimpleNamespace())}
    first['catalogue'].invoke({'candidate_id':candidate})
    assert second['catalogue'].invoke({'candidate_id':candidate})['metadata_reused']
    assert len(discoveries)==1
    args=dict(candidate_id=candidate,symbol_field='code',date_field='date',start='2026-01-01',end='2026-01-31')
    first['check_coverage'].invoke(args)
    assert second['check_coverage'].invoke(args)['reused']
    assert len(reads)==1
    stat=(source/'rows.parquet').stat()
    import os
    os.utime(source/'rows.parquet',ns=(stat.st_atime_ns,stat.st_mtime_ns+1000000))
    second['check_coverage'].invoke(args)
    assert len(reads)==2
    monkeypatch.setattr(agent,'READER_VERSION','changed reader implementation')
    second['catalogue'].invoke({'candidate_id':candidate})
    assert len(discoveries)==2
