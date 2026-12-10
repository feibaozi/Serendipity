"""A user stop cannot disappear while round reconciliation waits for its writer."""
from contextlib import closing
import getpass
import sqlite3

from app.research_lab.chain_budget import ResearchChain, project_status
from test_research_lab_dialogue_u2 import env
from test_round_interruption import published, interrupt, stop


def test_resume_before_reconciliation_keeps_the_original_round_interrupted(env, tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        project, chain, current = published(env, db)
        stop(env, chain)
        stopped = project_status(env.ws.root, project)['chain']
        ResearchChain(env.ws).resume(chain, expected_state_hash=stopped['state_hash'],
            confirmed_by=getpass.getuser(), resolution='Transport may resume; the old research round stays stopped.')
        assert project_status(env.ws.root, project)['chain']['effective_state'] == 'active'
        reconciled = interrupt(env, db, project)
        assert reconciled['interruption'] is not None
        assert reconciled['interruption']['reason'] == 'user_stop'
        assert reconciled['unreceived_task_ids'] == current['task_ids']
        assert interrupt(env, db, project) == reconciled
