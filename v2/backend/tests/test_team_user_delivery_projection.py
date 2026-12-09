"""Clarified topics preserve both delivery contracts without contract upgrades."""
from copy import deepcopy

from app.research_lab.team_summary_work import outbound_clarification_business


def test_clarified_topic_projects_latest_user_target_and_preserves_old_stage():
    source = dict(binding='intent-source', previous_summary_receipt='prior',
        minimum_delivery='Continue to a concrete reviewable plan.',
        source_kind='authenticated_owner_intent', source_message_id='user-message',
        question='Original topic', stage_minimum_delivery='Old design-only stage')
    business = dict(stage='summary', project='project', review_version='review',
        episode_binding='episode', issued_binding='issued', previous_summary_receipt='prior',
        question='Original topic', minimum_delivery=source['minimum_delivery'],
        question_minimum_delivery=dict(binding=source['binding'], text=source['minimum_delivery']),
        stage_minimum_delivery=source['stage_minimum_delivery'], materials={}, source_versions={},
        schema={}, instruction='Review the same topic with its confirmed intent.',
        binding='business', previous_design=None, evidence=dict(items=[], peer_assistance=[],
            user_clarifications=[dict(binding='answer', question='Which comparison?', answer='Cross section.')],
            user_delivery_intents=[source]))
    original = deepcopy(business)
    projected = outbound_clarification_business(business)
    assert projected['minimum_delivery'] == source['minimum_delivery']
    assert projected['question_minimum_delivery'] == dict(binding='intent-source', text=source['minimum_delivery'])
    assert projected['stage_minimum_delivery'] == 'Old design-only stage'
    assert projected['question'] == 'Original topic'
    assert projected['evidence']['user_delivery_intents'] == [source]
    projected['question_minimum_delivery']['text'] = 'Caller mutation'
    projected['evidence']['user_delivery_intents'][0]['minimum_delivery'] = 'Caller mutation'
    assert business == original
