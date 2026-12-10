from copy import deepcopy
import pytest
from app.research_lab import team_platform_capability_reassessment as capability


def manifest():
    return dict(role_operations=dict(data=['library_metadata','library_qualify','library_register','other']),
        operation_hashes={op:'a'*64 for op in [*capability.LIBRARY_OPS,'other']},
        library_research=dict(protocol='library_research_purpose_v1',purpose_status='installed',policy_ref='b'*64))


def test_only_real_library_contract_changes_affect_the_reassessment_identity():
    before=manifest();unrelated=deepcopy(before)
    unrelated['operation_hashes']['other']='c'*64
    unrelated['role_operations']['method']=['new_tool']
    assert capability.library_capabilities(before)==capability.library_capabilities(unrelated)
    changed=deepcopy(before);changed['operation_hashes']['library_qualify']='c'*64
    assert capability.library_capabilities(before)!=capability.library_capabilities(changed)
    changed=deepcopy(before);changed['library_research']['policy_ref']='c'*64
    assert capability.library_capabilities(before)!=capability.library_capabilities(changed)


@pytest.mark.parametrize('change',[dict(authorized_to_execute=True),dict(extra='grant'),dict(owner_step_binding='invalid')])
def test_declaration_rejects_authorization_or_unbound_identity(change):
    event=dict(op=capability.OP,protocol=capability.PROTOCOL,project='project',review_version='version',
        previous_summary_receipt='a'*64,owner_work_id='b'*64,owner_step_binding='c'*64,
        previous_manifest_hash='d'*64,manifest=manifest(),authorized_to_execute=False)
    capability.validate_event(event,'project','version')
    with pytest.raises(ValueError):capability.validate_event(event|change,'project','version')
