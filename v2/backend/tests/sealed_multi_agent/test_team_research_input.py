"""Same-topic inputs preserve terminal jobs and grant no transport or calculation."""
from types import SimpleNamespace
import pytest
from app.api import research_team_round as review, research_team_worker as worker
from app.research_lab import team_research_input as inputs
from test_research_lab_dialogue_u2 import env


def test_new_input_changes_review_without_changing_question_or_intent(env,monkeypatch):
    project=env.f.create('Keep this original question.')
    before=env.f.read(project)
    version=review.context(env.ws.root,project)[2]
    jobs=[SimpleNamespace(state='completed')]
    monkeypatch.setattr(worker,'jobs',lambda *a:jobs)
    args=dict(expected_version=version,source_message_id='a'*64,text='The main library is now available; continue this question.',
        confirm_official_model=True,source_kind='manual_developer_transcription')
    first=inputs.submit(env.ws.root,project,**args)
    assert inputs.submit(env.ws.root,project,**args)==first
    question,materials,new_version,path=review.context(env.ws.root,project)
    assert question==before['original_text'] and new_version!=version
    assert not path.exists() and not first['authorized_to_execute']
    assert env.f.read(project)==before and jobs[0].state=='completed'
    assert 'research_input' in materials
    with pytest.raises(ValueError,match='conflicting'):
        inputs.submit(env.ws.root,project,**dict(args,text='Different input.'))
    with pytest.raises(ValueError,match='changed'):
        inputs.submit(env.ws.root,project,**dict(args,source_message_id='b'*64))


def test_new_input_requires_finished_work_and_safe_text(env,monkeypatch):
    project=env.f.create('Original question.')
    version=review.context(env.ws.root,project)[2]
    monkeypatch.setattr(worker,'jobs',lambda *a:[SimpleNamespace(state='waiting')])
    args=dict(expected_version=version,source_message_id='a'*64,text='Continue the same question.',
        confirm_official_model=True,source_kind='manual_developer_transcription')
    with pytest.raises(ValueError,match='terminal'):
        inputs.submit(env.ws.root,project,**args)
    assert inputs.projection(env.ws.root,project)=={}
    with pytest.raises(ValueError):
        inputs.submit(env.ws.root,project,**dict(args,text='Read C:/private/data.csv'))
