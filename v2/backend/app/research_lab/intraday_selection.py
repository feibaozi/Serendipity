"""Attach operator-selected footer facts to one question version, not to a compute plan."""
import json

from . import dialogue, project_closure
from .intraday_catalogue import preview
from .planning import canonical, seal


def select(root, project, selections):
    if not 1 <= len(selections) <= 8 or len(set(selections)) != len(selections):
        raise ValueError("select one to eight distinct table partitions")
    session = dialogue.read_dialogue(root, project)
    epoch = session["epoch"]
    facts = [preview(table, partition) for table, partition in sorted(selections)]
    doc = canonical(dict(scope="frozen_footer_only", research_rows_included=False,
                         execution_authorized=False, partitions=facts))
    with project_closure._transaction(root) as db:
        project_closure.require_open(db, project)
        if dialogue.read_dialogue(root, project)["epoch"] != epoch:
            raise ValueError("question version changed")
        db.execute("CREATE TABLE IF NOT EXISTS intraday_selections(project TEXT, epoch INTEGER, facts TEXT NOT NULL,"
                   "PRIMARY KEY(project,epoch))")
        db.execute("INSERT OR IGNORE INTO intraday_selections VALUES(?,?,?)", (project, epoch, doc))
        if projection(db, project, epoch) != doc:
            raise ValueError("different directory already selected for this question version")
    return seal(json.loads(doc))


def projection(db, project, epoch):
    if project_closure._exists(db, "intraday_selections"):
        row = db.execute("SELECT facts FROM intraday_selections WHERE project=? AND epoch=?", (project, epoch)).fetchone()
        if row:
            return row[0]
