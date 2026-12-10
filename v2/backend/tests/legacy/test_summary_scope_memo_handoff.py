"""One owner preparation shares ancestry proofs, but always rechecks current facts."""
from copy import deepcopy
import sqlite3
import pytest
from app.research_lab import team_owner_work as owner,team_summary_work as adapter,team_dispatch_summary as summary,team_stalled_work as stalled


def test_manifest_reads_each_subject_once_and_still_requires_ancestors(monkeypatch):
    subject = ['summary', 'v']
    rows = [dict(binding='a'), dict(binding='b')]
    calls = []

    def history(db, selected):
        calls.append(selected)
        return rows

    monkeypatch.setattr(summary.specialist_rounds, 'history', history)
    manifest = [dict(binding=row['binding'], subject=subject) for row in rows]
    assert summary._manifest_records(None, 'v', manifest) == {row['binding']: row for row in rows}
    assert calls == [subject]
    with pytest.raises(ValueError, match='omits an original-record ancestor'):
        summary._manifest_records(None, 'v', manifest[1:])


def test_owner_summary_forwards_the_existing_scope_and_visiting(monkeypatch):
    memo={};visiting=frozenset({'outer'})
    def require(db,version,origin,business,**kwargs):
        assert kwargs['scope_memo'] is memo and kwargs['visiting'] is visiting and kwargs['current'] is True
        return business
    monkeypatch.setattr(adapter,'require_business_request',require)
    business={'fixed':'business'}
    assert owner._require_business_request(None,'v',dict(stage='summary'),business,current=True,scope_memo=memo,visiting=visiting)==business


def setup_scope(monkeypatch):
    scope=dict(materials=dict(dataset='synthetic'),source_versions=dict(dataset='source-version'))
    item=dict(effective_origin='owner_work',source_binding='source',owner_result_binding='result',input_scope=deepcopy(scope))
    evidence=dict(materials={},lead_input_scope=None,items=[],peer_assistance=[],coordination_decisions=[],stalled_reviews=[item],peer_update_reviews=[],action_repairs=[])
    event=dict(evidence=evidence,provenance=dict(workspace_binding='workspace-head',records={}))
    monkeypatch.setattr(summary,'require_issued',lambda *_:dict(event=event))
    monkeypatch.setattr(summary.dispatch,'_history',lambda *_:[dict(event=dict(notebook='notebook'))])
    monkeypatch.setattr(summary.ws,'view_at',lambda *_:dict(sources=scope['materials'],source_versions=scope['source_versions']))
    monkeypatch.setattr(summary,'_manifest_records',lambda *_:{})
    return scope,item


def test_summary_scope_retains_same_memo_and_real_scope_comparison(monkeypatch):
    scope,item=setup_scope(monkeypatch);memo={};visiting=frozenset({'ancestor'});seen=[]
    def require(db,version,source,result,**kwargs):
        assert (source,result)==('source','result')
        assert kwargs['scope_memo'] is memo and kwargs['visiting'] is visiting
        seen.append(True);memo['fixed-proof']='verified'
        return dict(input_scope=scope)
    monkeypatch.setattr(stalled,'_require_owner_review',require)
    assert summary.input_scope(None,'v','issued',scope_memo=memo,visiting=visiting)==scope
    item['input_scope']=dict(materials=dict(foreign='not in scope'),source_versions=dict(foreign='v'))
    with pytest.raises(ValueError,match='complete owner input'):
        summary.input_scope(None,'v','issued',scope_memo=memo,visiting=visiting)
    assert seen==[True,True]


def test_current_readiness_is_checked_after_a_write_even_with_reused_history(monkeypatch):
    # Contract fixture: the historical body proof is warm, never current readiness.
    packet=dict(issued_binding='issued',project='p');memo={'fixed-history':'verified'}
    monkeypatch.setattr(adapter,'require_origin',lambda *_:None)
    monkeypatch.setattr(summary,'require_issued',lambda *_args,**_kwargs:dict(event={}))
    monkeypatch.setattr(adapter,'_body',lambda *_args,**kwargs:packet if kwargs['scope_memo'] is memo else pytest.fail('lost caller memo'))
    current=dict(eligible=False,evidence={})
    monkeypatch.setattr(summary,'facts',lambda *_:current)
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE changed(value)');db.execute('INSERT INTO changed VALUES (1)')
        assert db.total_changes==1
        with pytest.raises(ValueError,match='current and eligible'):
            adapter.require_business_request(db,'v',{},packet,current=True,scope_memo=memo)
