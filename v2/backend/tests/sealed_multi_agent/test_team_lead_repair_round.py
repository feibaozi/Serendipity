"""A lead rejection journal is not a durable task dispatch."""
import sqlite3

from app.api import research_team_round as review
from app.research_lab import specialist_rounds


def test_journal_without_dispatch_does_not_invent_a_first_receipt():
    with sqlite3.connect(':memory:') as db:
        specialist_rounds.initialize(db)
        assert review._saved(db, 'current-version') is None
