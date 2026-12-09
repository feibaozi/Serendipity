"""New method contracts retain the author's explicit design evidence in submissions."""
import pytest

from app.research_lab import team_role_delta as delta
from app.research_lab.method_validation import METHOD_TASK_PROTOCOL


def design_case(ref='tool:'+'a'*64):
    packet=dict(role='method',binding='packet',inputs=dict(
        method_task_contract=dict(protocol=METHOD_TASK_PROTOCOL,method_delivery='candidate',design_allowed=True,
                                  formal_execution_authorized=False),
        task=dict(question_version='question',materials={ref:'Authorized lookup material.'})))
    result=dict(data=dict(refs=[],limits=[]),method=dict(research_design=dict(evidence_refs=[ref])))
    return packet,result,ref


def test_independent_candidate_design_keeps_its_explicit_material_basis_only_for_new_contract():
    packet,result,ref=design_case()
    projected=delta.project_result(packet,result,request_binding='request',reply_hash='reply')
    assert projected['basis']==[ref]
    assert projected['proposal']==result['method']
    assert projected['authorized_to_execute'] is False
    del packet['inputs']['method_task_contract']
    old=delta.project_result(packet,result,request_binding='request',reply_hash='reply')
    assert old['basis']==[]  # Historical frozen contract keeps its original projection.


def test_independent_design_cannot_project_evidence_outside_actual_task_materials():
    packet,result,_=design_case()
    result['method']['research_design']['evidence_refs']=['tool:'+'b'*64]
    with pytest.raises(ValueError,match='basis outside task materials'):
        delta.project_result(packet,result,request_binding='request',reply_hash='reply')
