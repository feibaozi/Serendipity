import sqlite3
import pytest

from app.research_lab import specialist_rounds, team_dispatch, team_workspace
from app.research_lab.peer_material_wire_projection import assignment, _dependency
from app.research_lab.owner_review_opinion_projection import _summary_item
from app.research_lab.team_task_data_facts import initialize, task_data_facts, submitted_counts
from app.research_lab.planning import seal


def test_facts_use_accepted_results_from_one_data_assignment():
    db = sqlite3.connect(':memory:')
    specialist_rounds.initialize(db)
    initialize(db)
    version = 'fixture'
    notebook = 'dispatch:' + seal(team_dispatch._subject(version))
    for task, result in [
        ('data-a', dict(operation='library_qualify', status='available', matching_rows=0, scan_complete=True)),
        ('data-a', dict(operation='library_register', status='available')),
        ('data-a', dict(operation='catalogue_adopt', status='rejected')),
        ('data-b', dict(operation='catalogue_inspect', status='available')),
    ]:
        ref = 'tool:' + seal(result)
        team_workspace.add_tool_source(db, notebook, task_id=task, role='data', request_binding='request',
                                       turn=0, result_binding=seal(result), result=result, ref=ref,
                                       evidence_kind='test')
    facts = task_data_facts(db, version, 'data-a')
    assert facts['counts'] == dict(qualified_nonempty=0, registered=1, inspected=0, adopted=0)
    assert len(facts['receipts']) == 3
    assert facts['receipts'][0]['matching_rows'] == 0
    db.close()


def test_data_counts_in_new_role_wire_exclude_local_details():
    counts = dict(qualified_nonempty=1, registered=1, inspected=0, adopted=0)
    brief = dict(task_note_version=None, data_tool_counts=counts, progress_binding=None)
    assert assignment(brief, 'data')['data_tool_counts'] == counts
    for altered, role in [(brief, 'method'), (dict(brief, task_note_version='old'), 'data'),
                          (dict(brief, data_tool_counts=dict(counts, raw='private')), 'data'),
                          (dict(brief, data_tool_counts=dict(counts, registered=True)), 'data')]:
        with pytest.raises(ValueError):
            assignment(altered, role)


def test_owner_review_reads_counts_at_submission():
    with sqlite3.connect(':memory:') as db:
        specialist_rounds.initialize(db)
        initialize(db)
        version = 'fixed-review'
        notebook = 'dispatch:' + seal(team_dispatch._subject(version))
        for op in ('library_register', 'catalogue_inspect'):
            result = dict(operation=op, status='available', dataset_id='local-only')
            ref = 'tool:' + seal(result)
            team_workspace.add_tool_source(db, notebook, task_id='stage', role='data', request_binding='request',
                                           turn=0, result_binding=seal(result), result=result, ref=ref,
                                           evidence_kind='fixture')
            if op == 'library_register':
                registration_ref = ref
                team_dispatch._append(db, version, [], dict(op='collect', task_id='stage', role='data', work_id='work'))
        receipt, = team_dispatch._history(db, version)
        counts = receipt['event']['data_tool_counts']
        review = _summary_item(dict(task_id='stage', role='data', goal='dataset usable by recipient',
                                    state='returned', work_id='work', data_tool_counts=counts))
        assert review['data_tool_counts'] == dict(qualified_nonempty=0, registered=1, inspected=0, adopted=0)
        assert task_data_facts(db, version, 'stage')['counts']['inspected'] == 1
        frozen = submitted_counts(team_dispatch._history(db, version))['work']
        parent = dict(role='data', kind='primary', work_id='work', data_tool_counts=frozen,
                      reply=dict(observed='Registered local version.', refs=[registration_ref], limits=[]))
        assert _dependency('stage', parent)['data_tool_counts']['inspected'] == 0
        from app.research_lab.role_opinion_projection import _opinion
        assert _opinion('stage', parent, {registration_ref: 'Synthetic registration.'})['opinion']['data_tool_counts']['inspected'] == 0
        with pytest.raises(ValueError):
            _dependency('stage', dict(parent, role='method'))
