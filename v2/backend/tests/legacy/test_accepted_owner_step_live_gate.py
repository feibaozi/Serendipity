"""A hot historical owner receipt cannot grant a stopped chain another send."""
import pytest

from app.api import research_role_transport as transport
from app.research_lab import specialist_rounds, team_owner_work as owner
from app.research_lab.chain_budget import ResearchChain
from test_assistance_tool_format_repair import _repaired_successor, lead_start
from test_team_task_material_scope import env, initial_owner


def test_applied_owner_history_hot_then_user_stop_still_blocks_normal_send(initial_owner, monkeypatch):
    state, successor = _repaired_successor(initial_owner, monkeypatch)
    with state['workspace'].connection(readonly=True) as metadata:
        before = metadata.execute('SELECT (SELECT count(*) FROM model_grants), '
                                  '(SELECT count(*) FROM model_receipts)').fetchone()
    with specialist_rounds.read_snapshot(state['path']) as db:
        applied = [step for record in owner.records(db, state['version'])
                   for step in record['steps'] if step.get('status') == 'accepted']
        packet = applied[0]['packet']
        args = (db, state['root'], state['project'], state['version'], state['chain'],
                packet['owner_work_id'], packet['binding'])
        first = transport._owner_step_paid(*args)
        memo = transport._owner_history_memo(db, state['root'], None)
        assert any(key[0] == 'accepted_owner_step' for key in memo)
        ResearchChain(state['workspace']).stop(state['chain'], 'user_stop', 'Independent current permission withdrawal')
        assert transport._owner_step_paid(*args) == first
        def forbidden(*a, **kw):
            raise AssertionError('Stopped chain cannot send')
        monkeypatch.setattr(transport.model_channel, 'send_once', forbidden)
        with pytest.raises(ValueError, match='current live team chain required|chain.*stopped|user_stop|permission'):
            state['provider'].role('challenge', successor)
    with state['workspace'].connection(readonly=True) as metadata:
        after = metadata.execute('SELECT (SELECT count(*) FROM model_grants), '
                                 '(SELECT count(*) FROM model_receipts)').fetchone()
    assert before == after
