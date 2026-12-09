"""Append-only, local observations about a verified run."""
from contextlib import closing
from datetime import datetime, timezone
import getpass
import json
from pathlib import Path
import sqlite3
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator

from ..dialogue import connection
from ..planning import Contract, canonical, seal
from . import action_history, proposal_context, read_handoff


class Binding(Contract):
    project_id: str
    approval_id: str
    attempt_id: str
    version_key: str


Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Observation(Contract):
    binding: Binding
    category: Literal['counterexample', 'design_gap', 'confirmed_defect']
    expected: Note
    observed: Note
    impact: Note
    disposition: Note
    recognition: Note
    evidence_refs: list[str] = Field(min_length=1, max_length=64)
    protected_refs: list[str] = Field(max_length=64)
    corrects_hash: str | None = Field(pattern=r'^[0-9a-f]{64}$')
    confirm_record: Literal[True]

    @field_validator('confirm_record', mode='before')
    @classmethod
    def explicit_confirmation(cls, value):
        if value is not True:
            raise ValueError('explicit confirmation required')
        return value

    @field_validator('evidence_refs', 'protected_refs')
    @classmethod
    def normalize_refs(cls, refs):
        return sorted({ref.strip() for ref in refs})


def _panel(conn, root, project, approval):
    args = root, project, approval
    handoff = read_handoff(*args)
    context = proposal_context.status(*args)
    if context['handoff_hash'] != handoff['handoff_hash']:
        raise ValueError('handoff changed')
    review = context['review']
    binding = dict(project_id=project, approval_id=approval, attempt_id=handoff['provenance']['attempt_id'],
                   version_key=review['context_hash'] if review else 'original:' + handoff['handoff_hash'])
    refs = set(handoff['evidence']['refs'])
    refs.update(t['receipt_hash'] for t in action_history.targets(*args) if t['current'])
    entries = []
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_process_observations'").fetchone():
        for record_hash, raw in conn.execute(
                'SELECT record_hash, document FROM research_process_observations '
                'WHERE project_id=? AND approval_id=? ORDER BY rowid', (project, approval)):
            entry = json.loads(raw)
            if (entry['record_hash'] != record_hash or seal({k: v for k, v in entry.items() if k != 'record_hash'}) != record_hash
                    or entry['binding']['project_id'] != project or entry['binding']['approval_id'] != approval):
                raise ValueError('observation integrity failure')
            entries.append(entry)
    return dict(binding=binding, allowed_refs=sorted(refs), entries=entries,
                can_record=bool(refs) and (review is None or context['valid']))


def _database(root):
    db = Path(root) / 'metadata.sqlite'
    if db.parent.is_symlink() or db.is_symlink():
        raise ValueError('symlink workspace')
    return db


def panel(root, project, approval):
    empty = dict(binding=dict(project_id=project, approval_id=approval, attempt_id='', version_key=''),
                 allowed_refs=[], entries=[], can_record=False)
    if not _database(root).exists():
        return empty
    with connection(root) as conn:
        version = conn.execute('PRAGMA data_version').fetchone()[0]
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone():
            return empty
        result = _panel(conn, root, project, approval)
        if conn.execute('PRAGMA data_version').fetchone()[0] != version:
            raise ValueError('observation inputs changed; read again')
        return result


def record(root, project, approval, body, operator):
    if operator != getpass.getuser():
        raise PermissionError('local operator required')
    intent = Observation.model_validate(body).model_dump()
    uri = _database(root).resolve().as_uri() + '?mode=rw'
    with closing(sqlite3.connect(uri, uri=True)) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        result = _panel(conn, root, project, approval)
        if not result['can_record'] or intent['binding'] != result['binding']:
            raise ValueError('observation binding is not current')
        evidence = set(intent['evidence_refs'])
        if not evidence.issubset(result['allowed_refs']) or not set(intent['protected_refs']).issubset(evidence):
            raise ValueError('existing run references required')
        current = [e for e in result['entries'] if e['binding'] == intent['binding']]
        if any(all(e[k] == v for k, v in intent.items()) for e in current):
            return result
        parent = intent['corrects_hash']
        if parent is not None and (not any(e['record_hash'] == parent for e in current)
                                   or any(e['corrects_hash'] == parent for e in current)):
            raise ValueError('correction requires an uncorrected observation with the same binding')
        entry = dict(intent, operator=operator, at=datetime.now(timezone.utc).isoformat())
        entry['record_hash'] = seal(entry)
        conn.execute('''CREATE TABLE IF NOT EXISTS research_process_observations (
            record_hash TEXT PRIMARY KEY, project_id TEXT NOT NULL, approval_id TEXT NOT NULL, document TEXT NOT NULL)''')
        conn.execute('INSERT INTO research_process_observations VALUES (?,?,?,?)',
                     (entry['record_hash'], project, approval, canonical(entry)))
        result['entries'].append(entry)
        return result
