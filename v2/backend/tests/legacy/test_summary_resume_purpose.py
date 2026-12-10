"""A frozen stage resumption contract is distinct from the current whole goal."""
from app.research_lab import team_summary_work as summary


def test_fresh_work_preserves_stage_minimum_despite_new_whole_question_goal(monkeypatch):
    evidence=dict(first_reply=dict(minimum_delivery='original stage minimum'),user_delivery_intents=[dict(minimum_delivery='current whole-question goal')])
    fact=dict(task_id='task',work_id='work')
    monkeypatch.setattr(summary,'_evidence_state',lambda *_:([],dict(tasks=dict(task=dict(kind='primary',goal='assigned goal',completion_criteria='assigned criterion')))))
    expected=dict(minimum_delivery='original stage minimum',work_uses=[dict(kind='primary',task_id='task',work_id='work',goal='assigned goal',completion_criteria='assigned criterion')])
    assert summary._purpose(None,'v',evidence,[fact])==expected
    assert summary._purpose(None,'v',evidence,[fact],decisions=[dict(kind='stalled_review')])==expected


def test_new_decision_only_retains_the_existing_explicit_decision_resume_contract(monkeypatch):
    evidence=dict(first_reply=dict(minimum_delivery='stage'),user_delivery_intents=[dict(minimum_delivery='whole')])
    monkeypatch.setattr(summary,'_evidence_state',lambda *_:([],dict(tasks={})))
    decision=dict(kind='stalled_review',reference=dict(application='accepted'),decision=dict(action='stop_affected'))
    assert summary._purpose(None,'v',evidence,[],decisions=[decision])==dict(minimum_delivery='whole',work_uses=[],decision_uses=[decision])
    assert summary._purpose(None,'v',evidence,[])==dict(minimum_delivery='stage',work_uses=[])
