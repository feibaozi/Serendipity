"""One GET must describe review and authorization from the same metadata snapshot."""
import json

from app.api import research_lab, research_run_review, research_result_transport
from app.research_lab.planning import ResearchWorkspace


def test_review_and_authorization_share_snapshot_during_commit(tmp_path, monkeypatch):
    workspace = ResearchWorkspace(tmp_path / 'workspace')
    project = workspace.create_project()
    connections = []

    def read_view(root, project_id, approval, *, snapshot):
        connections.append(snapshot)
        value = snapshot.execute('SELECT revision FROM projects WHERE project_id=?', (project_id,)).fetchone()[0]
        with workspace.connection() as writer:
            writer.execute('UPDATE projects SET revision=1 WHERE project_id=?', (project_id,))
        return dict(state=value)

    def read_authorization(root, project_id, approval, *, snapshot):
        connections.append(snapshot)
        value = snapshot.execute('SELECT revision FROM projects WHERE project_id=?', (project_id,)).fetchone()[0]
        return dict(handoff_state=value)

    monkeypatch.setattr(research_lab, 'WORKSPACE_ROOT', workspace.root)
    monkeypatch.setattr(research_run_review, 'read', read_view)
    monkeypatch.setattr(research_result_transport, 'published_result_review_authorization', read_authorization)
    response = research_lab.team_result_review(project, 'a' * 32)
    value = json.loads(response.body)
    assert connections[0] is connections[1]
    assert value['state'] == value['authorization']['handoff_state'] == 0
    with workspace.connection(readonly=True) as current:
        assert current.execute('SELECT revision FROM projects WHERE project_id=?', (project,)).fetchone()[0] == 1
