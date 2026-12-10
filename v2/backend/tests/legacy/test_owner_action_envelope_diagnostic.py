from copy import deepcopy

from app.research_lab import team_owner_work


def packet():
    return dict(stage_origin=dict(stage='summary'), materials={}, schema={},
                current_business_request=dict(evidence={}, previous_summary_receipt=None),
                project='project', question='question', source_versions={})


def test_single_action_with_request_metadata_points_to_extra_root_fields():
    raw = dict(business_decision={}, project='project', question='question',
               review_version='review', previous_summary_receipt='old', source_versions={})
    before = deepcopy(raw)
    result = team_owner_work._safe_errors(packet(), raw, ValueError())
    assert result == dict(issues=[
        dict(path=['previous_summary_receipt'], rule='schema_validation'),
        dict(path=['project'], rule='schema_validation'),
        dict(path=['question'], rule='schema_validation'),
        dict(path=['unknown_field'], rule='schema_validation'),
        dict(path=['source_versions'], rule='schema_validation'),
    ])
    assert raw == before


def test_multiple_actions_and_arbitrary_extra_key_never_echo_untrusted_key():
    result = team_owner_work._safe_errors(packet(), dict(business_decision={}, task_progress={},
                                                        sensitive_arbitrary_name='secret'), ValueError())
    assert result == dict(issues=[
        dict(path=['business_decision'], rule='schema_validation'),
        dict(path=['unknown_field'], rule='schema_validation'),
        dict(path=['task_progress'], rule='schema_validation'),
    ])
