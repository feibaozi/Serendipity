import json
from copy import deepcopy

import pytest

from app.research_lab.followup.candidates import _compile, preview_candidate
from app.research_lab.followup import candidates
from app.research_lab.planning import seal


def material(actions):
    handoff = dict(handoff_hash='h', evidence=dict(existing_view='stock_volume_distribution'),
        provenance=dict(attempt_id='a', source_hash='source', snapshot_sha256='snapshot'))
    receipt = dict(status='validated', origin='fixed_fixture',
        request=dict(project_id='p',approval_id='old-approval',attempt_id='a',
                     handoff_hash='h',request_hash='request'),
        raw_response=json.dumps(dict(proposals=actions,decision_reason='Bounded next step.')))
    return handoff,receipt


def action(kind='new_experiment',**kw):
    return dict(kind=kind,target_question='Compare the event with later returns.',
                reason='This was not answered by a distribution report.',
                decision_use='Continue only after parameters and permission are confirmed.',**kw)


def test_candidate_preserves_intent_without_inheriting_plan_or_permissions():
    h,r=material([action(method_id='daily_volume_association_v1')])
    before=deepcopy((h,r))
    result=_compile(h,r,0,reviewed_by='reviewer')
    c=result['candidate']
    assert c['parent']['run_locator']=='old-approval'
    assert c['approval_id'] is None and c['execution_spec'] is None
    assert not c['authorized_to_execute'] and not c['external_allowed']
    assert set(c['budget'].values())=={0}
    assert c['question']==json.loads(r['raw_response'])['proposals'][0]['target_question']
    assert c['candidate_hash']==seal({k:v for k,v in c.items() if k!='candidate_hash'})
    assert (h,r)==before
    duplicate=_compile(h,r,0,reviewed_by='another reviewer',seen_candidates=[c['candidate_key']])
    assert duplicate['status']=='stop_duplicate_candidate'


@pytest.mark.parametrize('actions,index,status',[
    ([],None,'stop_no_proposals'),
    ([action(kind='clarify')],0,'clarification_required'),
    ([action(kind='review_evidence',evidence_view='stock_volume_distribution')],0,'review_existing_evidence'),
    ([action(method_id='unknown')],0,'stop_unsupported_method'),
])
def test_non_experiments_and_stops_never_create_plans(actions,index,status):
    h,r=material(actions)
    result=_compile(h,r,index,reviewed_by='reviewer')
    assert result['status']==status and result['candidate'] is None
    assert not result['authorized_to_execute']


@pytest.mark.parametrize('failure',['review','source','attempt','rejected','permission_injection'])
def test_rejects_unreviewed_stale_or_injected_input(failure):
    h,r=material([action(method_id='daily_metric_description_v1')])
    reviewer='reviewer'
    if failure=='review':reviewer=''
    elif failure=='source':h['handoff_hash']='changed'
    elif failure=='attempt':h['provenance']['attempt_id']='changed'
    elif failure=='rejected':r['status']='rejected_format'
    else:
        raw=json.loads(r['raw_response']);raw['proposals'][0]['approval_id']='old'
        r['raw_response']=json.dumps(raw)
    with pytest.raises(ValueError):
        _compile(h,r,0,reviewed_by=reviewer)


def test_production_reader_refuses_fixture_and_is_pure(monkeypatch):
    h,r=material([action(method_id='daily_metric_description_v1')])
    monkeypatch.setattr(candidates,'read_handoff',lambda *args:h)
    monkeypatch.setattr(candidates,'read_receipts',lambda *args:[r])
    with pytest.raises(ValueError,match='real receipt'):
        preview_candidate(None,'p','old-approval','request',0,expected_handoff_hash='h',reviewed_by='r')
    r['origin']='live_channel'
    assert preview_candidate(None,'p','old-approval','request',0,expected_handoff_hash='h',
        reviewed_by='r')['candidate']['source_kind']=='live_channel'


def test_wrong_evidence_cannot_become_a_review_or_plan():
    h,r=material([action(kind='review_evidence',evidence_view='stock_event_groups')])
    with pytest.raises(ValueError,match='view unavailable'):
        _compile(h,r,0,reviewed_by='reviewer')
