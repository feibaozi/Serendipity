"""Frozen context boundaries; original authority providers are explicit leaves."""
from copy import deepcopy
import pytest
from app.research_lab import team_research_context as context


@pytest.fixture
def sources(monkeypatch):
    rows = [dict(binding='head0', event=dict(op='prepare', project='p')),
            dict(binding='head1', event=dict(op='user_clarification', clarification_binding='answer')),
            dict(binding='head2', event=dict(op='user_delivery_intent', project='p'))]
    monkeypatch.setattr(context.dispatch, '_history', lambda db, version: deepcopy(rows))
    monkeypatch.setattr(context.clarifications, 'require_projection', lambda db,p,v,b:
        dict(ref='user_clarification:'+b, source_version=b, value='confirmed cross section'))
    monkeypatch.setattr(context.deliveries, 'require_record', lambda db,v,row:
        dict(binding=row['binding'], minimum_delivery='whole question deliverable',
             stage_minimum_delivery='lead stage checklist'))
    return rows


def test_frozen_prefix_survives_new_events_and_defensive_copy(sources):
    frozen = context.capture(None, 'p', 'v')
    assert frozen['clarifications'][0]['value']=='confirmed cross section'
    assert frozen['delivery_intents'][0]['minimum_delivery']=='whole question deliverable'
    sources.append(dict(binding='head3',event=dict(op='user_clarification',clarification_binding='later')))
    assert context.require_context(None,'p','v',frozen)==frozen
    assert len(context.capture(None,'p','v')['clarifications'])==2
    changed=deepcopy(frozen);changed['clarifications'][0]['value']='invented intent'
    with pytest.raises(ValueError):context.require_context(None,'p','v',changed)


def test_wrong_scope_prefix_and_missing_authority_fail(sources,monkeypatch):
    frozen=context.capture(None,'p','v')
    with pytest.raises(ValueError):context.require_context(None,'other','v',frozen)
    changed=deepcopy(frozen);changed['dispatch_binding']='absent'
    with pytest.raises(ValueError):context.require_context(None,'p','v',changed)
    def missing(*args):raise ValueError('unproven original answer')
    monkeypatch.setattr(context.clarifications,'require_projection',missing)
    with pytest.raises(ValueError):context.require_context(None,'p','v',frozen)


def test_authority_is_rechecked_when_root_is_supplied(sources,monkeypatch):
    frozen=context.capture(None,'p','v');calls=[]
    def authority(db,root,version,row,*,current):
        calls.append((root,current,row['binding']))
        return context.deliveries.require_record(db,version,row)
    monkeypatch.setattr(context.deliveries,'require_authority',authority)
    context.require_context(None,'p','v',frozen,root='root',current=True)
    assert calls==[('root',True,'head2')]
    def revoked(*args,**kw):raise ValueError('permission revoked')
    monkeypatch.setattr(context.deliveries,'require_authority',revoked)
    with pytest.raises(ValueError):context.require_context(None,'p','v',frozen,root='root',current=True)


def test_no_confirmed_source_adds_no_context(sources):
    sources[:]=sources[:1]
    assert context.capture(None,'p','v') is None
