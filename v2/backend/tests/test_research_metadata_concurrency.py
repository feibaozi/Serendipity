"""Metadata commits must progress while a status reader holds its snapshot."""
from concurrent.futures import ThreadPoolExecutor

from app.research_lab.planning import ResearchWorkspace


def test_status_snapshot_does_not_block_committed_role_work(tmp_path):
    workspace = ResearchWorkspace(tmp_path / 'workspace')
    project = workspace.create_project()
    with workspace.connection(readonly=True) as reader:
        assert reader.execute('PRAGMA journal_mode').fetchone()[0] == 'wal'
        reader.execute('BEGIN')
        assert reader.execute('SELECT revision FROM projects WHERE project_id=?', (project,)).fetchone()[0] == 0

        def commit():
            with workspace.connection() as writer:
                assert writer.execute('PRAGMA synchronous').fetchone()[0] == 2
                writer.execute('BEGIN IMMEDIATE')
                writer.execute('UPDATE projects SET revision=1 WHERE project_id=?', (project,))

        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(commit).result(timeout=3)
        # The existing snapshot stays coherent; a nested fresh reader sees the commit.
        assert reader.execute('SELECT revision FROM projects WHERE project_id=?', (project,)).fetchone()[0] == 0
        with workspace.connection(readonly=True) as current:
            assert current.execute('SELECT revision FROM projects WHERE project_id=?', (project,)).fetchone()[0] == 1
