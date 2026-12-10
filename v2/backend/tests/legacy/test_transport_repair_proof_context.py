"""The same owned proof context survives paid repair and tool provenance branches."""
from pathlib import Path
from types import SimpleNamespace
from copy import deepcopy
import pytest
from app.api import research_role_transport as t,research_team_tools as tools
from app.research_lab import team_peer_update_review as review
from app.research_lab.planning import seal


def context():
    return dict(visiting=frozenset({'ancestor'}), owner_memo={'owner':object()}, scope_memo={'scope':object()})


def test_peer_repair_keeps_original_proof_context(monkeypatch):
    ctx=context();seen=[]
    sent=dict(role='method',request=dict(binding='original'))
    producer=dict(slot='repair_method',ticket='ticket',wire_hash='wire')
    work=dict(raw=dict(receipt=dict(raw={'design':'own'}),producer=producer))
    monkeypatch.setattr(review,'work_record',lambda *a:dict(work=work,sent=dict(event=sent)))
    monkeypatch.setattr(review,'work_scope',lambda *a:dict(materials={}))
    monkeypatch.setattr(t.team_dispatch,'status',lambda *a:dict(tasks={'task':dict(kind='primary')}))
    for name in ('_verify_successor_origin','_verify_parent_dispositions','_verify_peer_revision_origin','_require_tool_scope'):
        monkeypatch.setattr(t,name,lambda *a,**kw:None)
    monkeypatch.setattr(t,'_verify_role_repair_completion',lambda *a,**kw:seen.append(kw))
    t._peer_update_work_proof(None,None,'project','version','chain','task','work',**ctx)
    assert seen==[ctx]
    assert seen[0]['owner_memo'] is ctx['owner_memo']
    assert seen[0]['scope_memo'] is ctx['scope_memo']


def test_original_rejection_proof_preserves_context_and_exact_paid_wire(monkeypatch):
    ctx=context();seen=[];messages=[dict(role='user',content='original')];raw={'design':'own'}
    producer=dict(slot='method',ticket='original',wire_hash=seal(messages))
    base=dict(role='method',origin_ticket='original',origin_producer=producer)
    rejection=dict(binding='rejection',producer=producer,claim_binding=None,raw=raw)
    def origin(*a,**kw):
        seen.append(kw)
        return {},dict(rejected_reply=raw),messages
    monkeypatch.setattr(t,'_role_origin',origin)
    monkeypatch.setattr(t,'_known_reply',lambda *a, **kw:raw)
    t._verify_rejection_producer(None,None,'project','version','chain',{},rejection,base,
        stage='primary',request_binding='original',**ctx)
    assert seen==[dict(stage='primary',**ctx)]
    bad=deepcopy(rejection);bad['producer']['wire_hash']='wrong'
    with pytest.raises(ValueError,match='retained original'):
        t._verify_rejection_producer(None,None,'project','version','chain',{},bad,base,
            stage='primary',request_binding='original',**ctx)


def test_tool_provenance_preserves_context_and_rejects_wrong_paid_output(monkeypatch):
    ctx=context();seen=[];request=dict(task_id='task',binding='request')
    sent=dict(task_id='task',role='method',request=request,source_versions={},task=dict(materials={}))
    monkeypatch.setattr(t,'_scope',lambda *a:(None,None,'version',Path('unused')))
    monkeypatch.setattr(t.team_dispatch,'_history',lambda *a:[dict(event=sent|dict(op='dispatch'))])
    monkeypatch.setattr(t.team_dispatch,'status',lambda *a:dict(tasks={'task':dict(kind='primary')},notebook='notebook'))
    monkeypatch.setattr(t.team_dispatch.ws,'view',lambda *a:dict(source_versions={}))
    for name in ('_verify_parent_dispositions','_verify_peer_revision_origin','_verify_successor_origin','_require_tool_scope'):
        monkeypatch.setattr(t,name,lambda *a,**kw:seen.append(kw))
    monkeypatch.setattr(tools,'consumed_sources',lambda *a:{})
    monkeypatch.setattr(tools,'consumed_history',lambda *a:[])
    monkeypatch.setattr(tools,'completion_packet',lambda *a:{})
    monkeypatch.setattr(tools,'messages',lambda *a,**kw:[dict(role='user',content='original')])
    monkeypatch.setattr(t,'_known_reply',lambda *a, **kw:{'actual':'output'})
    result=t._confirm_tool_completion(SimpleNamespace(in_transaction=True),None,'project','version','chain',request,0,{'actual':'output'},**ctx)
    assert result['slot']=='tool_method'
    assert seen==[ctx]*4
    with pytest.raises(ValueError,match='actual confirmed'):
        t._confirm_tool_completion(SimpleNamespace(in_transaction=True),None,'project','version','chain',request,0,{'invented':'output'},**ctx)

