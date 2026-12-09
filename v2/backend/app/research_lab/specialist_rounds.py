"""Append-only offline record of an explicit lead round. Caller owns the transaction."""
import json
import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

from . import lead_evidence, lead_round
from .planning import canonical, seal


class _ReadSnapshot(sqlite3.Connection):
    """An owned query-only journal view with transaction-local proof storage."""


_history_scope = ContextVar('journal_history_scope', default=None)


@contextmanager
def transaction_history_scope(db):
    """Reuse verified journals only within this caller-owned transaction."""
    if not db.in_transaction:
        raise ValueError('journal reuse requires an existing transaction')
    active = _history_scope.get()
    if active is not None and active['db'] is db:
        yield
        return
    scope = dict(db=db, changes=db.total_changes, history={})
    savepoint = f"journal_history_{id(scope):x}"
    db.execute('SAVEPOINT ' + savepoint)
    token = _history_scope.set(scope)
    try:
        yield
    finally:
        _history_scope.reset(token)
        scope['db'] = None
        scope['history'].clear()
        try:
            db.execute('RELEASE SAVEPOINT ' + savepoint)
        except sqlite3.OperationalError as error:
            raise ValueError('journal snapshot changed during reuse') from error


def connect_writer(path):
    """Open an explicit application journal writer with concurrent readers."""
    path=Path(path)
    if path.is_symlink():
        raise ValueError('journal writer cannot follow a symlink')
    db=sqlite3.connect(path)
    try:
        if db.execute('PRAGMA journal_mode').fetchone()[0]!='wal':
            if db.execute('PRAGMA journal_mode=WAL').fetchone()[0]!='wal':
                raise ValueError('research journal requires WAL journaling')
        db.execute('PRAGMA synchronous=FULL')
        return db
    except BaseException:
        db.close()
        raise


@contextmanager
def journal_read_transaction(path):
    """Read a panel from a single SQLite snapshot without copying unrelated pages."""
    path = Path(path).resolve()
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, factory=_ReadSnapshot)) as db:
        db.source_path = path
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        db.proofs = {}
        try:
            yield db
        finally:
            db.proofs.clear()
            db.rollback()


@contextmanager
def read_snapshot(path):
    """Materialize one owned read view before running a potentially long proof."""
    with closing(sqlite3.connect(':memory:', factory=_ReadSnapshot)) as snapshot:
        snapshot.source_path = Path(path).resolve()
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)) as source:
            source.backup(snapshot)
        snapshot.execute('PRAGMA query_only=ON')
        snapshot.execute('BEGIN')
        snapshot.proofs = {}
        try:
            yield snapshot
        finally:
            snapshot.proofs.clear()
            snapshot.rollback()


def initialize(db):
    db.execute('CREATE TABLE IF NOT EXISTS specialist_rounds (subject TEXT NOT NULL, '
               'seq INTEGER NOT NULL, binding TEXT UNIQUE NOT NULL, body TEXT NOT NULL, '
               'PRIMARY KEY(subject,seq))')
    db.execute("""CREATE INDEX IF NOT EXISTS specialist_subject_heads ON specialist_rounds(
        json_extract(body,'$.decision.subject[0]'),json_extract(body,'$.decision.subject[1]'),
        json_extract(body,'$.decision.subject[2]')) WHERE seq=1""")


def subject_heads(db, family, scope, subscope=None):
    """Find the original records for one journal namespace in publication order."""
    query = """SELECT body FROM specialist_rounds WHERE seq=1
        AND json_extract(body,'$.decision.subject[0]')=?
        AND json_extract(body,'$.decision.subject[1]')=?"""
    params = [family, scope]
    if subscope is not None:
        query += " AND json_extract(body,'$.decision.subject[2]')=?"
        params.append(subscope)
    return (json.loads(body) for body, in db.execute(query + ' ORDER BY rowid', params))


@lru_cache(maxsize=2048)
def _verify_record(body, binding):
    """Cache only successful content-bound seals, never parsed journal objects."""
    if seal(json.loads(body)) != binding:
        raise ValueError('invalid round history')


def history(db, subject):
    # Reuse verified JSON only inside this owned, immutable read view. Decode a
    # detached copy in C: callers may edit prefixes/projections, while repeatedly
    # walking the entire cached journal with Python deepcopy is prohibitively slow.
    key = ('round_history', seal(subject), db.total_changes)
    proofs = db.proofs if isinstance(db, _ReadSnapshot) and db.in_transaction else None
    active = _history_scope.get()
    if proofs is None and active is not None and active['db'] is db and db.in_transaction:
        # total_changes counts attempted writes, including rolled-back ones.
        # After the first write, a later ROLLBACK TO cannot be detected by that
        # counter. Keep caching only the original, unmodified transaction view.
        if active['changes'] == db.total_changes:
            proofs = active['history']
        else:
            active['history'].clear()
    if proofs is not None and key in proofs:
        return json.loads(proofs[key])
    rows = db.execute('SELECT binding,body FROM specialist_rounds WHERE subject=? ORDER BY seq',
                      (seal(subject),))
    result = []
    parent = None
    for binding, body in rows:
        data = json.loads(body)
        if data['decision']['subject'] != subject or data['parent'] != parent:
            raise ValueError('invalid round history')
        _verify_record(body, binding)
        result.append(dict(binding=binding, **data))
        parent = binding
    if proofs is not None:
        proofs[key] = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    return result


def branch_task(record, evidence, key, branch):
    """Build a local-only packet from the reviewed branch, never from caller prose."""
    catalog = lead_evidence.sources(record, evidence)
    version, row, worksheet = branch['version'], branch['row'], branch['worksheet']
    if branch['binding'] != lead_round.branch_binding(key, worksheet, version, row):
        raise ValueError('changed source branch')
    lead_evidence.review(record, evidence, version=version, rows=[row])
    draft = worksheet['draft']
    materials = {ref: canonical(catalog['refs'][ref]['value']) for ref in row['citations']}
    if row['finding']:
        materials['review.finding'] = row['finding']
    if row['open_question']:
        materials['review.open_question'] = row['open_question']
    if draft['clarification']:
        materials['scope.clarification'] = canonical(draft['clarification'])
    subject = [record[k] for k in ('project_id','approval_id','action_key')]
    return dict(question_version=seal([subject,key,branch['binding'],version]),
                question=draft['original_text'],
                minimum_delivery=canonical(draft['scope']['minimum_delivery']), materials=materials)


def record(db, record, evidence, branches, *, parent, assignments):
    """Assignments are operator-reviewed notes, never inputs that override a decision."""
    subject = [record['project_id'], record['approval_id'], record['action_key']]
    prior = history(db, subject)
    if parent != (prior[-1]['binding'] if prior else None):
        raise ValueError('round already recorded or stale')
    decision = lead_round.decide(record, evidence, branches,
                                 previous=prior[-1]['decision'] if prior else None)
    notes = []
    seen = set()
    for a in assignments:
        key, p = a['branch'], a['packet']
        item = decision['branches'][key]
        # Dispatch must bind to the specific reviewed branch, not just its display name.
        task = p['inputs'].get('task', p['inputs'])
        if task != branch_task(record,evidence,key,branches[key]) or not item['reviewed_again']:
            raise ValueError('stale specialist assignment')
        from .specialist_skills import prepare_skill_messages, read_skill_reply
        req = prepare_skill_messages(p, a['skills'])
        receipt = read_skill_reply(p, a['skills'], reserved_binding=a['request_binding'],
                                   sent_messages=a['sent_messages'], raw=a['raw'],
                                   methods=a.get('methods', ()))
        if (req['binding'] in seen or a['verdict'] not in ('accepted','rejected')
                or not a['reason'].strip()):
            raise ValueError('missing or duplicate operator review')
        seen.add(req['binding'])
        notes.append(dict(branch=key, role=p['role'], manifest=req['manifest'], packet=p,
                          reviewed_judgment=item['judgment_hash'], selected_step=item['suggestion'],
                          wire=a['sent_messages'], raw=a['raw'], reply_hash=receipt['reply_hash'], request_binding=req['binding'],
                          verdict=a['verdict'], reason=a['reason']))
    if prior and not any(x['reviewed_again'] for x in decision['branches'].values()):
        raise ValueError('no substantive change; retain previous round')
    body = dict(parent=parent, branches=branches, decision=decision, notes=notes)
    binding = seal(body)
    db.execute('INSERT INTO specialist_rounds VALUES (?,?,?,?)',
               (seal(subject),len(prior)+1,binding,canonical(body)))
    return dict(binding=binding, **body)
