"""Dispatch replay permits distinct user messages for one reviewed stage."""
from contextlib import closing
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch
from app.research_lab.planning import seal
from test_team_role_receipt_boundaries import prepare_data
from test_team_task_material_scope import initial_owner, lead_start, env


def test_same_summary_distinct_messages_replay_but_duplicate_source_is_rejected(initial_owner):
    s = initial_owner
    prepare_data(s)
    with closing(sqlite3.connect(s['path'])) as db, db:
        before = dispatch.status(db, s['version'])
        rows = dispatch._history(db, s['version'])
        first_reply = next(row['event']['first_reply'] for row in rows if 'first_reply' in row['event'])
        event = dict(op='user_delivery_intent', project=s['project'], review_version=s['version'],
            previous_summary_receipt='b' * 64, job_id=seal([s['project'], s['version'], s['provider'].chain, 1]),
            chain_id=s['provider'].chain, round_number=1, owner='owner',
            original_question=rows[0]['event']['question'], stage_minimum_delivery=first_reply['minimum_delivery'],
            source_message_id='c' * 64, source_kind='manual_developer_transcription',
            minimum_delivery='Review the original question.', confirm_official_model=True, authorized_to_execute=False)
        dispatch._append(db, s['version'], rows, event)
        later = dict(event, source_message_id='d' * 64, minimum_delivery='Also consider regional venues.')
        dispatch._append(db, s['version'], dispatch._history(db, s['version']), later)
        actual = dispatch.status(db, s['version'])
        assert actual['tasks'] == before['tasks']
        assert actual['phase'] == before['phase']
        dispatch._append(db, s['version'], dispatch._history(db, s['version']), later)
        with pytest.raises(ValueError, match='repeated user delivery intent'):
            dispatch.status(db, s['version'])
