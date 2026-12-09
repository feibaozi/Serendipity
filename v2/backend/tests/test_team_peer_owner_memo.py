"""Per-snapshot peer domain proof reuse; no actual provider/billing assertions."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_peer_update_review as review, team_peer_update_work as adapter
from app.research_lab import team_owner_work as owner, team_workspace as workspace, team_dispatch as dispatch
from test_team_peer_owner_work import source
from test_team_lead_owner_work import paid


def applying(db):
    _,_,actual=source(db)
    selected=adapter.select_episode(db,'v','fixture',actual)
    wid=owner.ensure(db,'v','fixture',selected['stage_origin'],selected['activation'])
    packet=owner.prepare(db,'v',wid)
    raw=dict(business_decision=dict(action='hold',reason='等待可核新证据。',reopen_when='实际新同事意见。'))
    # Stop at the real accepted-result boundary, before the final application.
    owner._append(db,'v',wid,dict(op='result',step_binding=packet['binding'],raw=raw,producer=paid(packet),status='accepted'))
    receipt=owner.require_result(db,'v',wid,packet['binding'])
    result_binding=adapter.receive_continuation(db,'v',receipt)
    return packet,result_binding,receipt


def completed(db):
    packet,result_binding,receipt=applying(db)
    owner.record_application(db,'v',packet['owner_work_id'],step_binding=packet['binding'],
                             application=dict(kind='business_decision',binding=result_binding))
    return packet,result_binding


def test_success_reuses_exact_sources_and_steps_but_returns_independent_copies(tmp_path,monkeypatch):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        packet,result_binding=completed(db)
        memo={};body_calls=[];step_calls=[]
        body=review._body;parts=owner._input_parts
        def counted_body(*args,**kwargs):
            body_calls.append(args[2]);return body(*args,**kwargs)
        def counted_parts(*args,**kwargs):
            step_calls.append(args[2]['owner_work_id']);return parts(*args,**kwargs)
        monkeypatch.setattr(review,'_body',counted_body);monkeypatch.setattr(owner,'_input_parts',counted_parts)
        kwargs=dict(scope_memo=memo,visiting=frozenset())
        actual=adapter._require_owner_review(db,'v',packet['activation']['source_binding'],result_binding,**kwargs)
        expected=deepcopy(actual)
        actual['input_scope']['materials']['catalog']='Caller mutation.'
        again=adapter._require_owner_review(db,'v',packet['activation']['source_binding'],result_binding,**kwargs)
        assert again==expected and len(body_calls)==1 and len(step_calls)==1
        key=('peer_result','v',packet['activation']['source_binding'],result_binding)
        with pytest.raises(ValueError,match='cyclic peer result'):
            adapter._result(db,'v',packet['activation']['source_binding'],result_binding,scope_memo=memo,visiting={key})
        skey=('peer_source','v',packet['activation']['source_binding'])
        with pytest.raises(ValueError,match='cyclic peer source'):
            review._require_owner_source(db,'v',packet['activation']['source_binding'],memo=memo,visiting={skey})


def test_applying_result_does_not_become_a_cached_complete_review(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        packet,result_binding,_=applying(db)
        memo={};source_binding=packet['activation']['source_binding']
        _,value=adapter._result(db,'v',source_binding,result_binding,scope_memo=memo,visiting=frozenset())
        assert value['receipt']['application'] is None
        assert ('peer_result','v',source_binding,result_binding) not in memo
        with pytest.raises(ValueError,match='not fully applied'):
            adapter.require_owner_review(db,'v',source_binding,result_binding)


def test_cached_source_is_not_current_permission_and_public_calls_start_fresh(tmp_path,monkeypatch):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        packet,result_binding=completed(db)
        scope_memo={};origin=packet['stage_origin'];business=packet['current_business_request']
        adapter._require_business_request(db,'v',origin,business,current=True,scope_memo=scope_memo,visiting=frozenset())
        notebook=workspace.view(db,dispatch.status(db,'v')['notebook'])
        workspace.correct_source(db,notebook['project'],parent=notebook['head'],ref='catalog',value='Changed root.',reason='Current guard proof.')
        with pytest.raises(ValueError,match='current input source changed'):
            adapter._require_business_request(db,'v',origin,business,current=True,scope_memo=scope_memo,visiting=frozenset())
        calls=[];original=review._body
        def rebuilt(*args,**kwargs):
            calls.append(True);return original(*args,**kwargs)
        monkeypatch.setattr(review,'_body',rebuilt)
        assert adapter.require_owner_review(db,'v',packet['activation']['source_binding'],result_binding)
        assert adapter.require_owner_review(db,'v',packet['activation']['source_binding'],result_binding)
        assert len(calls)==2


def test_cached_exact_source_or_packet_cannot_be_replaced_and_failures_are_not_cached(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        packet,result_binding=completed(db)
        source_binding=packet['activation']['source_binding'];memo={}
        source_row=review._require_owner_source(db,'v',source_binding,memo=memo,visiting=frozenset())
        memo[('peer_source','v',source_binding)]['event']['packet']['question']='Changed cached identity.'
        with pytest.raises(ValueError,match='exact persisted original'):
            review._require_owner_source(db,'v',source_binding,memo=memo,visiting=frozenset())
        fresh={}
        with pytest.raises(ValueError):
            review._require_owner_source(db,'v','missing',memo=fresh,visiting=frozenset())
        assert fresh=={}
        correct=review._require_owner_source(db,'v',source_binding,memo=fresh,visiting=frozenset())
        assert correct==source_row
        altered=deepcopy(packet['current_business_request']);altered['question']='Changed same binding.'
        with pytest.raises(ValueError,match='exact actual source snapshot'):
            adapter._require_business_request(db,'v',packet['stage_origin'],altered,current=False,scope_memo=fresh,visiting=frozenset())


def test_private_memos_require_an_existing_snapshot(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db:
        with pytest.raises(ValueError,match='existing database snapshot'):
            review._require_owner_source(db,'v','missing',memo={},visiting=frozenset())
        with pytest.raises(ValueError,match='existing database snapshot'):
            adapter._result(db,'v','missing','missing',scope_memo={},visiting=frozenset())
