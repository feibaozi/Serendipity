"""Exercise bounded key-shape reads through a data specialist's issued task."""
from copy import deepcopy
from contextlib import closing
import hashlib
import json
import sqlite3

import pytest

from app.api import research_team_tools as tools, research_role_transport as transport, research_team_round as review
from app.research_lab import library_key_diagnostics as diagnostic, library_qualification as qualification
from app.research_lab import owner_review_opinion_projection, specialist_pilot as pilot, specialist_rounds
from test_library_key_diagnostics import source
from test_library_qualification import library, metadata
from test_library_metadata_tools import initial_owner, lead_start, env, prepare_data


def test_role_receives_only_key_shape_and_can_stop_on_original_task(initial_owner,library,monkeypatch):
    s=initial_owner
    wires=[]
    send=transport.model_channel.send_once
    def capture(route,messages,*args,**kwargs):
        wires.append(deepcopy(messages))
        return send(route,messages,*args,**kwargs)
    monkeypatch.setattr(transport.model_channel,'send_once',capture)
    root,directory,path,_,intent=source(library)
    qualification.admit(root,directory,authority_ref='fixture:read-only-library')
    original=hashlib.sha256(path.read_bytes()).hexdigest()
    task,packet=prepare_data(s)
    from app.research_lab import team_dispatch, team_research_rounds
    with closing(sqlite3.connect(s['path'])) as db,db:
        publication=team_dispatch.require_primary_publication(db,s['version'])
        team_research_rounds.publish(db,s['version'],s['project'],publication['binding'])
    task_id=task['task_id']
    assert intent['op'] in packet['tool_instructions']
    args=(root,s['project'],s['version'],task_id,packet['binding'],s['chain'],1)
    raw={'tool_request':{'op':'library_metadata'}}
    s['outputs'].append(raw)
    assert s['provider'].role('data',packet)==raw
    metadata=tools.accept(*args,raw,turn=0)
    candidate=next(row['candidate_id'] for row in metadata['items'] if row['logical_key']=='alpha')
    raw={'tool_request':dict(intent,candidate_id=candidate)}
    s['outputs'].append(raw)
    assert s['provider'].tool_turn('data',packet,0,metadata)==raw
    performed,reads=[],[]
    perform,sample=tools._perform,diagnostic._sample
    def counted_perform(*args,**kwargs):
        performed.append(1)
        return perform(*args,**kwargs)
    def counted_read(path,spec,result):
        value=sample(path,spec,result)
        reads.append((spec.symbol_field,spec.date_field,result['sampled_rows']))
        return value
    with monkeypatch.context() as patch:
        patch.setattr(tools,'_perform',counted_perform)
        patch.setattr(diagnostic,'_sample',counted_read)
        result=tools.accept(*args,raw,turn=1)
        assert len(performed)==1 and reads==[('symbol','d',3)]
        assert result['sampled_rows']==3 and result['format_confirmed'] is False,result
        assert result['integer_digit_widths']=={'13':3}
        prior_calls=s['calls'].copy()
        assert tools.accept(*args,raw,turn=1)==result
        assert len(performed)==1 and s['calls']==prior_calls
        assert reads==[('symbol','d',3)]*2
    with specialist_rounds.read_snapshot(s['path']) as db:
        saved=tools.consumed_history(db,s['version'],task_id,packet['binding'],1)
        assert len(saved)==2 # metadata and the single diagnostic receipt
        source_ref=saved[-1]['ref']
        assert saved[-1]['result']==result
    stopped=dict(observed=None,refs=[],limits=[dict(kind='missing',refs=[source_ref],
        text='Key width alone cannot establish the timestamp unit.',recheck='Provide the source unit definition.')])
    s['outputs'].append(stopped)
    assert s['provider'].tool_turn('data',packet,1,result)==stopped
    wire=json.dumps(wires[-1],ensure_ascii=False)
    assert 'key_sample_observed' in wire and 'integer_digit_widths' in wire
    forbidden_values=('005511.ZXCV','lower_token','PRIVATE_MARKER',str(directory),str(path), '1750000000001')
    assert all(item not in wire for item in forbidden_values)
    owner=owner_review_opinion_projection._material(source_ref,json.dumps(result))
    assert owner['sampled_rows']==3 and owner['integer_digit_widths']==[{'width':13,'count':3}]
    assert owner['symbol_shapes']==[{'shape':key,'count':count} for key,count in result['symbol_shapes'].items()]
    assert owner['partition_sample']==result['partition_sample']
    assert owner['sample_scope']==result['sample_scope'] and owner['rows_filtered_by_requested_window'] is False
    assert 'scope' not in owner and 'policy_ref' not in owner and 'diagnostic_id' not in owner
    assert all(item not in json.dumps(owner) for item in forbidden_values)
    producer=transport.confirm_tool_completion(root,s['project'],s['version'],s['chain'],packet,1,stopped)
    with closing(sqlite3.connect(s['path'])) as db:
        review._receive_project_role(db,root,s['project'],s['version'],'data',packet,stopped,producer=producer)
        assert team_dispatch.status(db,s['version'])['tasks'][task_id]['state']=='returned'
    with pytest.raises(ValueError,match='scope changed'):
        tools.require_current_result(root,dict(project='another-project'),result)
    qualification.admit(root,directory,authority_ref='fixture:read-only-library',denied_candidates=[candidate])
    with pytest.raises(PermissionError):
        tools.require_current_result(root,result['scope'],result)
    assert hashlib.sha256(path.read_bytes()).hexdigest()==original


def test_pre_diagnostics_frozen_task_keeps_its_original_tool_menu(initial_owner,monkeypatch):
    s=initial_owner
    old=tuple(op for op in pilot.CATALOGUE_OPERATIONS if op!='library_key_diagnostics')
    with monkeypatch.context() as patch:
        patch.setattr(pilot,'CATALOGUE_OPERATIONS',old)
        patch.setattr(tools,'CATALOGUE_OPS',set(old))
        task,packet=prepare_data(s)
        first={'tool_request':{'op':'catalogue_discover'}}
        s['outputs'].append(first)
        assert s['provider'].role('data',packet)==first
        args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
        result=tools.accept(*args,first,turn=0)
        raw=dict(tool_request=dict(op='library_key_diagnostics',candidate_id='library_'+'a'*64,
            symbol_field='symbol',date_field='day',start='2026-02-01',end='2026-02-02'))
        s['outputs'].append(raw)
        assert s['provider'].tool_turn('data',packet,0,result)==raw
    calls,wire=list(s['calls']),deepcopy(s['wires'])
    assert s['provider'].tool_turn('data',packet,0,result)==raw
    rejected=tools.accept(*args,raw,turn=1)
    assert rejected['code']=='operation_outside_issued_contract'
    assert s['calls']==calls and s['wires']==wire
