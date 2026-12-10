"""One graph distinguishes delivery from review and invalidates revised versions."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import team_dispatch as dispatch, team_owner_work as owner, team_task_review
from app.research_lab import team_workspace as workspace, team_work_review
from test_team_lead_owner_transport import initial_owner, accept, env, lead_start
from test_team_dispatch import sample_reply


def test_review_annotation_is_subset_of_existing_graph_not_a_second_dependency_graph():
    raw = dict(initial_answer='Synthetic scope.', minimum_delivery='Cited scope.', assignments=[
        dict(task_ref='parent', role='data', goal='Read metadata.', completion_criteria='Cite metadata.',
             refs=['dataset'], depends_on=[], review_dependencies=[]),
        dict(task_ref='child', role='observer', goal='Review scope.', completion_criteria='State limits.',
             refs=['dataset'], depends_on=['parent'], review_dependencies=['parent'])])
    result = compile_jobs('Original question', raw, review_version='v', allowed_refs={'dataset':'synthetic'})
    parent, child = result['assignments']
    assert child['depends_on'] == child['review_dependencies'] == [parent['task_id']]
    raw['assignments'][1]['review_dependencies'] = ['other']
    with pytest.raises(ValueError):
        compile_jobs('Original question', raw, review_version='v', allowed_refs={'dataset':'synthetic'})


def test_ordinary_and_review_edges_reject_invalidated_or_wrong_version_work():
    parent = dict(state='returned', work_id='actual-current', peer_review_pending={'request':'new-opinion'})
    ordinary = dict(review_dependencies=[])
    audited = dict(review_dependencies=['parent'])
    assert dispatch.dependency_status(ordinary, parent, 'parent') == 'returned'
    assert dispatch.dependency_status(audited, parent, 'parent') == 'waiting'
    parent['work_reviews'] = {'actual-older':dict(outcome='adopt',binding='old-review')}
    assert dispatch.dependency_status(audited, parent, 'parent') == 'waiting'
    parent['work_reviews']['actual-current'] = dict(outcome='adopt',binding='current-review')
    assert dispatch.dependency_status(audited, parent, 'parent') == 'returned'
    parent['review_pending'] = True
    assert dispatch.dependency_status(ordinary, parent, 'parent') == 'waiting'
    assert dispatch.dependency_status(audited, parent, 'parent') == 'waiting'


def test_real_task_revised_submission_needs_new_review_and_preserves_old_work(initial_owner):
    """Local lifecycle operations use real saved work; fixed provider supplies owner reviews."""
    s = initial_owner
    tasks = [dict(task_ref=ref, role=role, goal='Preserve synthetic metadata limits.',
        completion_criteria='Cite the metadata and its limitations.', refs=sorted(s['packet']['materials']),
        depends_on=[] if ref=='parent' else ['parent'],
        review_dependencies=['parent'] if ref=='audited' else [])
        for ref, role in [('parent','data'),('ordinary','observer'),('audited','custodian')]]
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Check metadata only.',
        minimum_delivery='Scoped synthetic evidence.', assignments=tasks)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        state = dispatch.status(db, s['version'])
        ids = {job['task_ref']: key for key,job in state['tasks'].items()}
        sent = dispatch.dispatch(db, s['version'], ids['parent'])
    raw = sample_reply('data','dataset')
    s['outputs'].append(raw)
    assert s['provider'].role('data',sent) == raw
    with closing(sqlite3.connect(s['path'])) as db, db:
        dispatch.collect(db, s['version'], ids['parent'], binding=sent['binding'], reply=raw)
        state = dispatch.status(db, s['version'])
        old_work = state['tasks'][ids['parent']]['work_id']
        assert state['tasks'][ids['ordinary']]['state'] == 'ready'
        assert state['tasks'][ids['audited']]['state'] == 'waiting'
        episode = team_task_review.select_episode(db, s['version'], s['project'])
        s['wid'] = owner.ensure(db,s['version'],s['project'],episode['stage_origin'],episode['activation'])
        packet = owner.prepare(db, s['version'], s['wid'])
    accept(s, packet, dict(review_work=dict(items=[dict(task_id=ids['parent'],outcome='adopt',
        reason='Supports the assigned metadata question.',basis='Actual returned synthetic metadata.')],
        reason='Review this exact submission.')))
    with closing(sqlite3.connect(s['path'])) as db, db:
        rows = dispatch._history(db, s['version'])
        old_effect = deepcopy(next(row for row in reversed(rows) if row['event']['op']=='work_reviewed'))
        assert dispatch.status(db,s['version'])['tasks'][ids['audited']]['state']=='ready'
        note = workspace.view(db, dispatch.status(db,s['version'])['notebook'])
        workspace.correct_source(db, note['project'], parent=note['head'], ref='dataset',
                                 value=note['sources']['dataset']+'\nAdditional fixed engineering metadata.',
                                 reason='Changed fixed synthetic evidence for the revision test.')
        # Reconfirm the now-stale public delivery through its existing local
        # work/decision interface. This is explicitly an engineering fixture,
        # not a research result or a real user approval.
        delivery_task = workspace.task(db,note['project'],'observer','delivery',sorted(note['sources']),
            'Engineering fixture: retain the scoped delivery after source revision.',context=['scope'])
        confirmation = workspace.submit(db,delivery_task,dict(engineering_fixture=True),refs=['dataset'],
            proposal=note['items']['delivery']['text'])
        current_note=workspace.view(db,note['project'])
        workspace.decide(db,note['project'],parent=current_note['head'],work_id=confirmation['id'],
            outcome='adopt',reason='Engineering confirmation of the unchanged scope.',
            text=note['items']['delivery']['text'],kind='open')
        state = dispatch.status(db,s['version'])
        feedback = dispatch.feedback(db,s['version'],ids['parent'],expected_head=state['head'],binding=sent['binding'],
            issue='updated-source',kind='progress',note='Recheck the newly saved metadata.',evidence_ref='dataset')
        assert feedback['action']=='continue'
        state=dispatch.status(db,s['version'])
        assert state['tasks'][ids['ordinary']]['state']!='ready'
        revised = dispatch.dispatch(db,s['version'],ids['parent'])
        raw=sample_reply('data','dataset');raw.update(observed='Revised synthetic metadata result.',refs=['dataset'])
        dispatch.collect(db,s['version'],ids['parent'],binding=revised['binding'],reply=raw)
        state=dispatch.status(db,s['version']);new_work=state['tasks'][ids['parent']]['work_id']
        assert old_work != new_work
        stored = workspace.view(db,state['notebook'])['work']
        assert old_work in stored and new_work in stored
        # The revised result remains inapplicable until its actual revision review.
        assert state['tasks'][ids['ordinary']]['state']!='ready'
        dispatch.review_revision(db,s['version'],ids['parent'],revision=state['tasks'][ids['parent']]['revision'],
            binding=revised['binding'],work_id=new_work,issue='updated-source',outcome='resolved',
            reason='The revised result uses the current synthetic source.')
        state=dispatch.status(db,s['version'])
        assert state['tasks'][ids['ordinary']]['state']=='ready'
        assert state['tasks'][ids['audited']]['state']=='waiting'
        with pytest.raises(ValueError,match='exact submission'):
            dispatch._state(dispatch._history(db,s['version'])+[old_effect])
        with pytest.raises(ValueError):
            team_work_review.require_dependency_review(db,s['version'],ids['parent'],new_work,old_effect['binding'])


@pytest.mark.parametrize('remaining', [[], ['keep']])
def test_owner_removing_dependency_removes_its_review_gate_without_changing_other_edges(remaining):
    from app.research_lab import team_coordination
    jobs = {key: dict(state='waiting', refs=['dataset'], depends_on=[], review_dependencies=[])
            for key in ['child', 'removed', 'keep', 'independent']}
    jobs['child'].update(depends_on=['removed', 'keep'], review_dependencies=['removed', 'keep'])
    before = deepcopy(jobs['independent'])
    request = dict(task_id='child', request=dict(related_task_ids=['removed', 'keep']))
    decision = dict(action='revise_dependencies', reason='This task no longer needs the removed branch.',
                    dependencies=[dict(task_id='child', depends_on=remaining)], task_order=[], stopped_task_ids=[])
    team_coordination.apply_decision(jobs, list(jobs), request, decision)
    assert jobs['child']['depends_on'] == remaining
    assert jobs['child']['review_dependencies'] == remaining
    assert jobs['independent'] == before
    # An explicitly removed gate must not keep an otherwise satisfied child waiting.
    if remaining:
        parent = dict(state='returned', work_id='kept-work', work_reviews={
            'kept-work': dict(outcome='adopt', binding='kept-review')})
        assert dispatch.dependency_status(jobs['child'], parent, 'keep') == 'returned'
