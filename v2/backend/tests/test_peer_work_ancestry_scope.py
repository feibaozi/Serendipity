"""Keep one paid-ancestry proof scope across a successor's returned work."""
import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_peer_update_review


def test_returned_work_passes_its_ancestry_and_memos_to_successor_proof(monkeypatch):
    owner_memo = {}
    scope_memo = {}
    visiting = frozenset({('summary_issued', 'actual-issued-version')})

    class ReachedSuccessor(Exception):
        pass

    monkeypatch.setattr(team_peer_update_review, 'work_record', lambda *args: dict(
        work=dict(raw=dict(receipt=dict(raw=dict(disposition='design')))),
        sent=dict(event=dict(role='method'))))

    def successor(db, root, project, version, chain, task_id, **scope):
        assert (project, version, chain, task_id) == ('project', 'version', 'chain', 'task')
        assert scope['visiting'] is visiting
        assert scope['owner_memo'] is owner_memo
        assert scope['scope_memo'] is scope_memo
        raise ReachedSuccessor

    monkeypatch.setattr(transport, '_verify_successor_origin', successor)
    with pytest.raises(ReachedSuccessor):
        transport._peer_update_work_proof(
            None, 'root', 'project', 'version', 'chain', 'task', 'work',
            visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
