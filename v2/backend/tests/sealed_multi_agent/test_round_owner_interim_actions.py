"""A summary owner's progress or stall decision is not an applied round review."""
from contextlib import closing
import sqlite3

from app.api.research_team_round import _record_round_owner
from app.research_lab import team_dispatch, team_owner_work as owner, team_research_rounds as rounds
from test_team_summary_owner_work import opened, paid, progress
from test_team_owner_stall_domain import pause


def test_duplicate_owner_publication_reuses_original_predecessor(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, summary_packet = opened(db)
        project = summary_packet['project']
        publication = team_dispatch.require_primary_publication(db, 'p')
        source = publication['event']
        packet = owner.require_known_result(db, 'p', source['owner_work_id'],
                                            source['owner_step_binding'])['packet']
        _record_round_owner(db, 'p', project, packet)
        before = rounds.rounds(db, 'p', project)
        assert len(before) == 1
        _record_round_owner(db, 'p', project, packet)
        assert rounds.rounds(db, 'p', project) == before


def test_summary_pause_keeps_the_ready_round_unreviewed(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        work_id, _, packet = opened(db)
        project = packet['project']
        publication = team_dispatch.require_primary_publication(db, 'p')
        current = rounds.publish(db, 'p', project, publication['binding'])
        collects = {row['event']['task_id']: row['binding'] for row in team_dispatch._history(db, 'p')
            if row['event']['op'] == 'collect'}
        for task_id in current['task_ids']:
            rounds.collect(db, 'p', project, current['round_id'], task_id, collects[task_id])
        before = rounds.rounds(db, 'p', project)
        assert before[current['round_id']]['ready_binding'] is not None
        assert before[current['round_id']]['review'] is None
        rejected_progress = progress()
        rejected_progress['task_progress']['evidence_refs'] = ['not-issued']
        for _ in range(2):
            result = owner.receive(db, 'p', work_id, step_binding=packet['binding'],
                raw=rejected_progress, producer=paid(packet))
            assert result['state'] in ('rejected', 'no_progress')
            _record_round_owner(db, 'p', project, packet)
            packet = owner.prepare(db, 'p', work_id)
        state = owner.receive(db, 'p', work_id, step_binding=packet['binding'],
            raw=pause(packet), producer=paid(packet))
        assert state['state'] == 'paused'
        _record_round_owner(db, 'p', project, packet)
        assert rounds.rounds(db, 'p', project) == before
