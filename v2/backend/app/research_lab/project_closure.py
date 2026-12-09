"""Local project closure. No exports, workspace initialization or recovery writes."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import getpass
import json
from pathlib import Path
import re
import sqlite3
import stat
from uuid import uuid4

from .planning import canonical, seal


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _check_slot(slot):
    try:
        info = slot.lstat()
    except FileNotFoundError:
        return
    _check(stat.S_ISDIR(info.st_mode) and not
           (getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT),
           'invalid mutation directory')


def _exists(conn, table):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def _owner(conn, project):
    row = conn.execute('SELECT owner,document FROM flow_sessions WHERE project_id=?', (project,)).fetchone()
    if row is None:
        raise FileNotFoundError('project unavailable')
    if row[0] != getpass.getuser():
        raise PermissionError('local project owner required')
    _check(json.loads(row[1])['project_id'] == project, 'project binding mismatch')


@contextmanager
def _transaction(root):
    root = Path(root)
    db = root / 'metadata.sqlite'
    _check(not root.is_symlink() and not db.is_symlink(), 'symlink workspace')
    if not db.is_file():
        raise FileNotFoundError('research workspace unavailable')
    with closing(sqlite3.connect(db.resolve().as_uri() + '?mode=rw', uri=True)) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        yield conn


def require_open(conn, project):
    """Call inside the same reserved writer transaction as a direct start."""
    _owner(conn, project)
    if _exists(conn, 'project_closures'):
        _check(not conn.execute('SELECT 1 FROM project_closures WHERE project_id=?', (project,)).fetchone(),
               'project already closed')


@contextmanager
def project_write(root, project):
    slot = _slot(root, project)
    token = slot / uuid4().hex
    with _transaction(root) as conn:
        require_open(conn, project)
        _check_slot(slot)
        slot.mkdir(mode=0o700, exist_ok=True)
        token.touch(mode=0o600, exist_ok=False)
    # SQLite serializes slot transitions with confirm, not the business request.
    # A dead writer leaves its token; never expire or reclaim another writer.
    try:
        yield
    finally:
        with _transaction(root):
            _check_slot(slot)
            token.unlink()
            if not any(slot.iterdir()):
                slot.rmdir()


def _normalize(exclusions):
    _check(type(exclusions) is list, 'exclusions list required')
    choices = {}
    for item in exclusions:
        _check(type(item) is dict and set(item) == {'approval_id', 'kind', 'reason'}, 'invalid exclusion fields')
        aid, kind, reason = item['approval_id'], item['kind'], item['reason']
        _check(isinstance(aid, str) and aid and aid not in choices, 'invalid or duplicate approval')
        _check(kind in ('duplicate', 'outside') and isinstance(reason, str) and reason.strip(),
               'explicit exclusion kind and reason required')
        reason = reason.strip()
        # Match the UI's outcomeOnly rule; a concrete scope or duplication reason is still allowed.
        _check(not re.fullmatch(r'(?:仅|只)?(?:因为?)?(?:结果)?(?:反例|阴性(?:结果)?|不显著|无统计学意义|负结果)[。.!！\s]*',
                                reason), 'outcome alone is not an exclusion reason')
        choices[aid] = dict(approval_id=aid, kind=kind, reason=reason)
    return [choices[k] for k in sorted(choices)]


def _slot(root, project):
    return Path(root) / ('.project-mutations-' + seal(project))


def _active(root, project):
    try:
        _slot(root, project).lstat()
    except FileNotFoundError:
        return False
    return True


def _exit_evidence(root, project, binding):
    from app.api import research_team_round, research_team_worker
    from . import specialist_rounds, team_dispatch_summary, team_disposition
    question, materials, version, path = research_team_round.context(root, project)
    _check(version == binding['review_version'] and path.is_file(), 'changed exit review version')
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        saved = team_dispatch_summary.status(db, version)
        _check(saved['state'] == 'summarized' and saved['receipt'] == binding['summary_receipt'],
               'current committed summary required')
        packet = team_dispatch_summary.preview(db, version)
        _check(packet == saved['evidence'] and packet['question'] == question and packet['materials'] == dict(materials, _question=question)
               and all(i['state'] == 'returned' for i in packet['items']), 'incomplete or changed role evidence')
        decision = team_disposition.summary_decision(project, version, saved)
        _check(decision['action'] == 'exit_brief' and decision['scope'] == 'minimum_delivery'
               and decision['delivery_status'] == 'blocked', 'critical exit brief required')
        response = team_dispatch_summary.summary_contract(saved['evidence']).model_validate(
            {k:v for k,v in saved['summary'].items() if k != 'exit_brief'})
        verified = team_dispatch_summary._checked_delivery(packet, response, {i.task_id:i for i in response.items})
        _check(verified is not None and verified == decision['exit_brief'], 'unverified exit brief')
        rows = specialist_rounds.history(db, ['team_disposition', project, version, saved['receipt']])
        _check(len(rows) == 1 and rows[0]['event'] == decision and rows[0]['binding'] == binding['decision_binding'],
               'current recorded disposition required')
        _check(not any(specialist_rounds.history(db, ['team_branch_resume', binding['decision_binding'], branch])
                       for branch in decision['gates']), 'exit brief superseded by supplement')
    pending = any(j.state in ('queued', 'running', 'waiting', 'needs_reconciliation')
                  for j in research_team_worker.jobs(root, project))
    return decision['exit_brief'], pending


def _review(root, project, manifest_hash, choices, exit_review=None):
    from .closure_manifest import read_manifest
    manifest = read_manifest(root, project)
    _check(manifest['project_id'] == project and manifest['manifest_hash'] == manifest_hash,
           'manifest changed; review again')
    runs = manifest['runs']
    eligible = {r['approval_id'] for r in runs if r['disposition'] == 'include' and not r['blockers']}
    _check(all(e['approval_id'] in eligible for e in choices), 'cannot exclude unknown, historical or blocked run')
    blockers = list(manifest['blockers'])
    decision = dict(project_id=project, manifest_hash=manifest_hash, exclusions=choices)
    if exit_review is not None:
        _check(not runs and not choices, 'early closure only before any started run')
        brief, pending = _exit_evidence(root, project, exit_review)
        decision.update(exit_review=exit_review, exit_brief=brief)
        if pending:
            blockers.append('team_work_outstanding')
    elif not runs:
        blockers.append('no_started_runs')
    _check(manifest['run_count'] == len(runs), 'incomplete manifest')
    return manifest, dict(decision, preview_hash=seal(decision), can_close=not blockers, blockers=blockers)


def preview(root, project, manifest_hash, exclusions, exit_review=None):
    from .dialogue import connection
    choices = _normalize(exclusions)
    with connection(root) as conn:
        version = conn.execute('PRAGMA data_version').fetchone()[0]
        require_open(conn, project)
        _, review = _review(root, project, manifest_hash, choices, exit_review)
        if _active(root, project):
            review['blockers'].append('project_mutation_active')
            review['can_close'] = False
        _check(conn.execute('PRAGMA data_version').fetchone()[0] == version, 'project changed; review again')
        return review


def _status(conn, project):
    result = dict(project_id=project, closed=False, manifest=None, receipt=None)
    if not _exists(conn, 'project_closures'):
        return result
    row = conn.execute('SELECT manifest,receipt FROM project_closures WHERE project_id=?', (project,)).fetchone()
    if row is None:
        return result
    manifest, receipt = map(json.loads, row)
    decision = {k: receipt[k] for k in ('project_id', 'manifest_hash', 'exclusions')}
    if 'exit_review' in receipt:
        decision.update(exit_review=receipt['exit_review'], exit_brief=receipt['exit_brief'])
    _check(receipt['project_id'] == manifest['project_id'] == project
           and receipt['manifest_hash'] == manifest['manifest_hash'] == seal(
               {k: v for k, v in manifest.items() if k != 'manifest_hash'})
           and receipt['preview_hash'] == seal(decision)
           and receipt['receipt_hash'] == seal({k: v for k, v in receipt.items() if k != 'receipt_hash'}),
           'invalid frozen closure')
    return dict(result, closed=True, manifest=manifest, receipt=receipt)


def status(root, project):
    from .dialogue import connection
    with connection(root) as conn:
        conn.execute('BEGIN')
        _owner(conn, project)
        return _status(conn, project)


def confirm(root, project, manifest_hash, exclusions, preview_hash, confirm_close, exit_review=None):
    _check(confirm_close is True, 'explicit closure confirmation required')
    choices = _normalize(exclusions)
    with _transaction(root) as conn:
        _owner(conn, project)
        previous = _status(conn, project)
        if previous['closed']:
            receipt = previous['receipt']
            _check((manifest_hash, choices, preview_hash, exit_review) ==
                   (receipt['manifest_hash'], receipt['exclusions'], receipt['preview_hash'], receipt.get('exit_review')),
                   'different closure already recorded')
            return previous
        _check(not _active(root, project), 'project mutation active')
        manifest, review = _review(root, project, manifest_hash, choices, exit_review)
        _check(review['can_close'] and review['preview_hash'] == preview_hash, 'blocked or stale closure preview')
        receipt = dict(project_id=project, epoch=manifest['epoch'], manifest_hash=manifest_hash,
                       preview_hash=preview_hash, exclusions=choices, operator=getpass.getuser(),
                       at=datetime.now(timezone.utc).isoformat())
        if exit_review is not None:
            receipt.update(exit_review=exit_review, exit_brief=review['exit_brief'])
        receipt['receipt_hash'] = seal(receipt)
        conn.execute('''CREATE TABLE IF NOT EXISTS project_closures (
            project_id TEXT PRIMARY KEY, manifest TEXT NOT NULL, receipt TEXT NOT NULL)''')
        conn.execute('INSERT INTO project_closures VALUES (?,?,?)', (project, canonical(manifest), canonical(receipt)))
        return _status(conn, project)
