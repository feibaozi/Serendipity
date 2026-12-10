"""A completed whole-round review and its later assignment are separate actions."""
from contextlib import closing
from copy import deepcopy
import sqlite3,json
import pytest
from app.research_lab import team_owner_work as owner,team_summary_work as summaries
from app.research_lab import team_dispatch as dispatch,team_research_rounds as research
from test_team_research_rounds import complete_one
from test_team_lead_owner_work import paid
from test_team_dispatch_summary import answer
from app.api.research_team_round import lead_request
from app.research_lab.team_work_assignment import RESEARCH_CONTINUATION_POLICY,ASSIGNMENT_EVENT
from app.research_lab.planning import seal


def published(db):
    question='Check the synthetic evidence scope.'
    materials=dict(catalog='Approved synthetic summary.',dataset=json.dumps(dict(dispatch_policy=RESEARCH_CONTINUATION_POLICY)))
    bare=lead_request(question,materials,'v')
    dispatch.bootstrap(db,'v',project='fixture',question=question,materials=materials,
        lead_request_binding=seal(bare),authorization_binding=seal(['fixture-authorization']))
    first=dispatch._history(db,'v')[0]
    work=owner.ensure(db,'v','fixture',dict(stage='lead',request_binding=seal(bare)),dict(stage='lead',prepare_binding=first['binding']))
    packet=owner.prepare(db,'v',work)
    owner.receive(db,'v',work,step_binding=packet['binding'],raw=dict(business_decision=dict(initial_answer='Inspect scope.',
        minimum_delivery='A supported scope statement.',assignments=[dict(task_ref=name,role='data',goal='Inspect scope.',
            completion_criteria='Preserve limitations.',refs=sorted(packet['materials']),depends_on=[],method_delivery=None)
            for name in ('one','two')])),producer=paid(packet))
    publication=dispatch.require_primary_publication(db,'v')
    return publication,research.publish(db,'v','fixture',publication['binding'])


def split_actions(db, *, reviewed=True,partial=False):
    _,current=published(db)
    for task in current['task_ids']:
        current=research.collect(db,'v','fixture',current['round_id'],task,complete_one(db,task))
    episode=summaries.select_episode(db,'v','fixture')
    work=owner.ensure(db,'v','fixture',episode['stage_origin'],episode['activation'])
    review_packet=owner.prepare(db,'v',work)
    items=answer(review_packet['current_business_request']['evidence'])['items']
    owner.receive(db,'v',work,step_binding=review_packet['binding'],raw=dict(review_work=dict(
        items=items[:1] if partial else items,reason='Review the selected original submissions.')),
        producer=paid(review_packet))
    if reviewed:current=research.record_review(db,'v','fixture',current['round_id'],work,review_packet['binding'])
    packet=owner.prepare(db,'v',work)
    owner.receive(db,'v',work,step_binding=packet['binding'],raw=dict(assign_work=dict(
        reason='Use the accepted scope review for the next independent check.',continuation=None,tasks=[dict(
            task_ref='next',role='data',goal='Check the remaining independent scope.',completion_criteria='Report a supported scope boundary.',
            refs=sorted(packet['materials']),depends_on=[],method_delivery=None)])),producer=paid(packet))
    publication=next(row for row in reversed(dispatch._history(db,'v')) if row['event']['op']==ASSIGNMENT_EVENT)
    return current,review_packet,packet,publication


def test_applied_review_then_separate_assignment_publishes_once_without_rewriting_review(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        current,review_packet,packet,publication=split_actions(db)
        original=deepcopy(current)
        successor=research.publish(db,'v','fixture',publication['binding'],previous_round=current['round_id'])
        assert successor['previous_round']==current['round_id']
        assert successor['task_ids']==[item['task_id'] for item in publication['event']['assignments']]
        assert research.rounds(db,'v','fixture')[current['round_id']]==original
        assert research.publish(db,'v','fixture',publication['binding'],previous_round=current['round_id'])==successor


def test_separate_assignment_cannot_skip_the_durable_applied_round_review(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        current,_,_,publication=split_actions(db,reviewed=False)
        with pytest.raises(ValueError,match='applied decision'):
            research.publish(db,'v','fixture',publication['binding'],previous_round=current['round_id'])
        assert len(research.rounds(db,'v','fixture'))==1


def test_applied_partial_business_review_is_not_recorded_as_whole_round_application(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        current,_,_,publication=split_actions(db,partial=True)
        assert current['review'] is None
        records=research.specialist_rounds.history(db,research._subject('v','fixture'))
        assert not [row for row in records if row['event']['op']=='review']
        with pytest.raises(ValueError,match='applied decision'):
            research.publish(db,'v','fixture',publication['binding'],previous_round=current['round_id'])
        assert len(research.rounds(db,'v','fixture'))==1


def test_partial_business_review_can_be_followed_by_a_complete_review(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,current=published(db)
        for task in current['task_ids']:
            current=research.collect(db,'v','fixture',current['round_id'],task,complete_one(db,task))
        episode=summaries.select_episode(db,'v','fixture')
        work=owner.ensure(db,'v','fixture',episode['stage_origin'],episode['activation'])
        partial=owner.prepare(db,'v',work)
        items=answer(partial['current_business_request']['evidence'])['items']
        owner.receive(db,'v',work,step_binding=partial['binding'],raw=dict(review_work=dict(items=items[:1],reason='Inspect one local issue.')),producer=paid(partial))
        assert owner.require_result(db,'v',work,partial['binding'])['application']['kind']=='review_work'
        assert research.record_review(db,'v','fixture',current['round_id'],work,partial['binding'])['review'] is None
        complete=owner.prepare(db,'v',work)
        owner.receive(db,'v',work,step_binding=complete['binding'],raw=dict(review_work=dict(items=items,reason='Now review the complete round.')),producer=paid(complete))
        result=research.record_review(db,'v','fixture',current['round_id'],work,complete['binding'])
        assert result['review']['phase']=='applied' and result['review']['step_binding']==complete['binding']
        assert owner.require_result(db,'v',work,partial['binding'])['application']['kind']=='review_work'


def test_historical_applied_partial_round_fact_remains_readable_without_rewriting(tmp_path,monkeypatch):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,current=published(db)
        for task in current['task_ids']:
            current=research.collect(db,'v','fixture',current['round_id'],task,complete_one(db,task))
        episode=summaries.select_episode(db,'v','fixture')
        work=owner.ensure(db,'v','fixture',episode['stage_origin'],episode['activation'])
        packet=owner.prepare(db,'v',work)
        items=answer(packet['current_business_request']['evidence'])['items'][:1]
        owner.receive(db,'v',work,step_binding=packet['binding'],raw=dict(review_work=dict(items=items,reason='An old local-only review.')),producer=paid(packet))
        # Emulate only the retired write criterion before sealing the original.
        with monkeypatch.context() as patch:
            patch.setattr(research,'_review_covers',lambda current,receipt:True)
            original=research.record_review(db,'v','fixture',current['round_id'],work,packet['binding'])
        assert original['review']['phase']=='applied'
        rows=db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid').fetchall()
        assert research.rounds(db,'v','fixture')[current['round_id']]==original
        assert research.record_review(db,'v','fixture',current['round_id'],work,packet['binding'])==original
        assert db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid').fetchall()==rows


@pytest.mark.parametrize('scope',['no_predecessor','other_round','other_project','other_version'])
def test_successor_cannot_cross_its_actual_round_project_or_version(tmp_path,scope):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        current,_,_,publication=split_actions(db)
        project='wrong' if scope=='other_project' else 'fixture'
        version='wrong' if scope=='other_version' else 'v'
        previous=None if scope=='no_predecessor' else 'f'*64 if scope=='other_round' else current['round_id']
        with pytest.raises(ValueError):research.publish(db,version,project,publication['binding'],previous_round=previous)
        assert len(research.rounds(db,'v','fixture'))==1
