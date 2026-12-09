"""Method capability is an owner contract; material selection bounds only evidence."""
import json

import pytest

from app.research_lab import specialist_pilot as pilot, method_validation as validation
from app.research_lab.planning import canonical
from test_team_work_assignment_contract import contract


def task(delivery):
    _,_,scope=contract()
    value=validation.method_task_contract(delivery,scope['materials'])
    return dict(role='method',assignment=canonical(dict(method_task_contract=value,
        assignment=canonical(dict(method_delivery=delivery)))))


def inputs(delivery):
    value=validation.task_contract(task(delivery))
    return dict(task=dict(question_version='task-version',question='Original question',minimum_delivery='Owner task instructions',
                         materials={'_question':'Original question'}),
        data=dict(observed=None,refs=[],limits=[]),data_binding=None,methods=[],method_scope=[],
        delivery_contract=dict(text='Task goal and completion criteria.',source='lead_proposed'),
        method_task_contract=value,role_design_refs=[])


@pytest.mark.parametrize('delivery',['candidate','validated_method'])
def test_method_schema_keeps_capability_without_dataset_and_gains_only_actual_lookup_evidence(delivery):
    initial=inputs(delivery)
    packet=pilot.packet('method',initial)
    assert issubclass(pilot._method_reply(initial),pilot.ValidatedMethodReply)
    assert packet['schema']['$defs']['ResearchDesign']['properties']['evidence_refs']['items'] is False
    assert 'research_design' in packet['schema']['oneOf'][0]['properties']
    assert any('tool_request' in option.get('properties',{}) for option in packet['schema']['oneOf'])
    alias='tool:'+'a'*64
    initial['task']['materials'][alias]=canonical(dict(operation='material_lookup',status='available',value='Synthetic metadata'))
    initial['role_design_refs']=[alias]
    after=pilot.packet('method',initial)
    assert after['schema']['$defs']['ResearchDesign']['properties']['evidence_refs']['items']['enum']==[alias]
    assert initial['method_task_contract']['formal_execution_authorized'] is False


def test_task_contract_refuses_delivery_change_and_accepts_same_author_feedback_wrapping():
    original=task('validated_method')
    assigned=json.loads(original['assignment'])
    assigned['assignment']=canonical(dict(original=assigned['assignment'],feedback='Recheck current evidence.'))
    revised=dict(original,assignment=canonical(assigned))
    assert validation.task_contract(revised)==validation.task_contract(original)
    assigned['method_task_contract']['method_delivery']='candidate'
    with pytest.raises(ValueError,match='assigning owner delivery'):
        validation.task_contract(dict(original,assignment=canonical(assigned)))


def test_dataset_omission_cannot_bypass_actual_validation_or_attempts(monkeypatch):
    from app.research_lab import team_dispatch
    from app.api import research_team_tools
    sent=dict(role='method',request=dict(kind='primary',binding='sent'),task=dict(task('validated_method'),materials={'_question':'Question'}))
    monkeypatch.setattr(team_dispatch,'_history',lambda *args:[])
    monkeypatch.setattr(team_dispatch,'_sent',lambda *args:sent)
    monkeypatch.setattr(research_team_tools,'consumed_sources',lambda *args:{})
    with pytest.raises(validation.MethodEvidenceError,match='method_trial_required'):
        validation.require_recommendation(None,'v','task',dict(disposition='design',validation=None))
    with pytest.raises(validation.MethodEvidenceError,match='method_attempts_required'):
        validation.require_recommendation(None,'v','task',dict(disposition='partial'))


def test_candidate_claimed_validation_cannot_skip_trial_verification(monkeypatch):
    from app.research_lab import team_dispatch
    from app.api import research_team_tools
    sent=dict(role='method',request=dict(kind='primary',binding='sent'),task=dict(task('candidate'),materials={'_question':'Question'}))
    monkeypatch.setattr(team_dispatch,'_history',lambda *args:[])
    monkeypatch.setattr(team_dispatch,'_sent',lambda *args:sent)
    monkeypatch.setattr(research_team_tools,'consumed_sources',lambda *args:{})
    validation.require_recommendation(None,'v','task',dict(disposition='design',validation=None))
    design=dict(evidence_refs=['tool:'+'c'*64],steps=['Define the method.'],output='Scoped candidate.',stop='Missing evidence.',execution=None)
    with pytest.raises(validation.MethodEvidenceError,match='method_version_mismatch'):
        validation.require_recommendation(None,'v','task',dict(disposition='design',research_design=design,
            validation=dict(method_version='b'*64,trial_ref='prototype:'+'c'*64,finding='Unverified claim.')))

from contextlib import closing
import sqlite3
from test_team_task_material_scope import initial_owner, lead_start, env
from test_team_lead_owner_transport import accept


def test_first_paid_lead_method_dispatch_freezes_same_contract(initial_owner):
    from app.research_lab import team_dispatch
    s=initial_owner
    accept(s,s['packet'],dict(business_decision=dict(initial_answer='Design from synthetic metadata.',
        minimum_delivery='Scoped candidate design.',assignments=[dict(task_ref='first-method',role='method',
        goal='Design the assigned method.',completion_criteria='Cite selected metadata and limits.',
        refs=['dataset'],depends_on=[],method_delivery='candidate')])))
    with closing(sqlite3.connect(s['path'])) as db,db:
        job,=team_dispatch.status(db,s['version'])['tasks'].values()
        team_dispatch.dispatch(db,s['version'],job['task_id'])
        sent=team_dispatch._sent(team_dispatch._history(db,s['version']),job['task_id'])
        frozen=validation.task_contract(sent['task'])
        assert frozen==validation.owner_task_contract(db,s['version'],job['task_id'])
        assert sent['method_packet']['inputs']['method_task_contract']==frozen
        assert 'research_design' in sent['method_packet']['schema']['oneOf'][0]['properties']
