"""Summary must prove a helper final even if its parent never made a model call to read it."""
from contextlib import closing
import sqlite3

import pytest

from app.api import research_team_round as rounds
from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary
from test_team_assistance_reassignment_transport import env, helper_stalled, reassigned, scenario
from test_team_dispatch import sample_reply


@pytest.mark.parametrize('paid', [False, True])
def test_summary_peer_final_is_proved_independently_of_parent_consumption(reassigned, paid):
    s = reassigned()
    with closing(sqlite3.connect(s['path'])) as db, db:
        helper = dispatch.dispatch(db, s['version'], s['successor']['task_id'])
    raw = (s['provider'].role('challenge', helper) if paid else
           dict(status='supported', finding='LOCAL_FINAL_WITHOUT_PAID_TICKET', refs=['dataset']))
    with closing(sqlite3.connect(s['path'])) as db, db:
        dispatch.collect(db, s['version'], helper['task_id'], binding=helper['binding'], reply=raw)
        parent = dispatch.dispatch(db, s['version'], s['parent'])
        # Local terminal assembly only: the parent has made no model call to consume peer:.
        # This does not claim a real parent hand-in, and must not replace normal API acceptance.
        dispatch.collect(db, s['version'], parent['task_id'], binding=parent['binding'],
                         reply=sample_reply('data', 'dataset'))
        packet = summary.preview(db, s['version'])
        peer_item, = [item for item in packet['peer_assistance'] if item['state'] == 'returned']
        assert peer_item['task_id'] == helper['task_id'] and peer_item['reply'] == raw
    before = list(s['calls'])
    if paid:
        rounds.verify_summary_tools(s['root'], s['project'], s['version'], s['chain'], packet)
    else:
        with pytest.raises(ValueError, match='peer answer lacks its exact paid final reply'):
            rounds.verify_summary_tools(s['root'], s['project'], s['version'], s['chain'], packet)
    assert s['calls'] == before
