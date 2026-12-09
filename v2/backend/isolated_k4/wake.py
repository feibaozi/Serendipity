"""Isolated local successor driver. Not imported by the app, H4, or any HTTP route."""
from contextlib import closing, contextmanager
import getpass
import json
from pathlib import Path
import sqlite3

from pydantic import StrictBool, model_validator

from app.api import research_team_actions as actions, research_team_challenge as k4
from app.api import research_team_followup as follow, research_team_inbox as inbox
from app.research_lab.planning import canonical, seal


class Supplement(inbox.Supplement):
    allow_local_challenge: StrictBool

    @model_validator(mode='after')
    def local_pair(self):
        if self.local_successor_rounds or (self.allow_local_challenge and not self.allow_local_lead):
            raise ValueError('choose one isolated challenge pair, not an additional ordinary successor')
        return self


def create(root):
    """Exclusive creation. An existing project root cannot be enrolled."""
    root = Path(root)
    root.mkdir(exist_ok=False)
    with closing(sqlite3.connect(root/'k4-local.sqlite')) as db, db:
        db.execute('CREATE TABLE identity(root TEXT PRIMARY KEY, owner TEXT NOT NULL)')
        db.execute('INSERT INTO identity VALUES (?,?)', (str(root.resolve()), getpass.getuser()))
        db.execute('''CREATE TABLE jobs(id TEXT PRIMARY KEY, document TEXT NOT NULL, state TEXT NOT NULL,
                     wake TEXT, ticket TEXT, receipt TEXT)''')
    return root


@contextmanager
def _db(root, *, write=False):
    path = Path(root)/'k4-local.sqlite'
    if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
        raise ValueError('isolated workspace required')
    with closing(sqlite3.connect(path.resolve().as_uri() + ('?mode=rw' if write else '?mode=ro'), uri=True)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        if not db.execute('SELECT 1 FROM identity WHERE root=? AND owner=?',
                          (str(path.parent.resolve()), getpass.getuser())).fetchone():
            raise ValueError('wrong isolated workspace or owner')
        yield db


def submit(root, project, body):
    """Freeze intake and explicit consent once. A tick resumes even before inbox submission."""
    body = Supplement.model_validate(body.model_dump() if isinstance(body, Supplement) else body)
    doc = canonical(dict(project=project, owner=getpass.getuser(), body=body.model_dump()))
    key = seal([project, body.expected_version, body.expected_summary, body.expected_decision, body.branch])
    with _db(root, write=True) as db:
        prior = db.execute('SELECT document FROM jobs WHERE id=?',(key,)).fetchone()
        if prior:
            if prior[0] != doc:
                raise ValueError('material or consent differs from original request')
            return key
        # Commit consent before releasing the review-journal lock. A prior
        # ordinary resume/wake can never become a new isolated authorization.
        with actions._current(root, project, body.expected_version, body.expected_summary) as (journal,saved):
            if any(w['packet']['branch']==body.branch for w in
                   follow._work(journal,saved,project,body.expected_version,body.expected_decision)):
                raise ValueError('existing supplement cannot acquire isolated consent')
            db.execute("INSERT INTO jobs(id,document,state) VALUES (?,?,'intake')", (key,doc))
            db.commit()
    return key


def status(root, job):
    with _db(root) as db:
        row = db.execute('SELECT state,wake,ticket,receipt FROM jobs WHERE id=?',(job,)).fetchone()
        return dict(row) if row else None


def _move(root, row, new, *, wake=None, ticket=None, receipt=None):
    with _db(root, write=True) as db:
        return db.execute('UPDATE jobs SET state=?,wake=COALESCE(?,wake),ticket=COALESCE(?,ticket),'
                          'receipt=COALESCE(?,receipt) WHERE id=? AND state=?',
                          (new,wake,ticket,receipt,row['id'],row['state'])).rowcount == 1


def _tick(root, row, reviewer, index_reader):
    doc = json.loads(row['document'])
    project, body = doc['project'], Supplement.model_validate(doc['body'])
    scope = body.model_dump(include={'expected_version','expected_summary','expected_decision'})
    if (doc['owner'] != getpass.getuser() or
            row['id'] != seal([project,body.expected_version,body.expected_summary,body.expected_decision,body.branch])):
        raise ValueError('invalid isolated intake')
    args = (root, project)
    if row['state'] == 'intake':
        frozen = inbox.Supplement.model_validate(body.model_dump(exclude={'allow_local_challenge'}))
        result = inbox.submit(*args, frozen)
        return _move(root, row, 'parent' if result['wake'] else 'unchanged', wake=result['wake'])
    wakes = inbox._read(root, 'wake=? AND owner=? AND project=?',(row['wake'],doc['owner'],project))
    if len(wakes) != 1:
        raise ValueError('missing isolated wake')
    wake = wakes[0]
    binding = json.loads(wake['binding'])
    if (seal(binding) != wake['wake'] or binding['scope'] != scope or binding['branch'] != body.branch
            or binding['project'] != project or binding['owner'] != doc['owner'] or binding.get('local_successor_rounds')):
        raise ValueError('misbound inbox wake')
    if wake['state'] == 'pending':
        return inbox.consume_wake(root, local_review=reviewer)
    if wake['state'] == 'claimed':
        return False
    if wake['state'] != 'returned':
        return _move(root, row, 'blocked')
    if not body.allow_local_challenge:
        return _move(root, row, 'parent_only')
    work, = [w for w in follow.next_work(*args, **scope) if w['packet']['resume'] == binding['resume']]
    packet, lead = work['packet'], work['lead']
    if (packet['branch'] != body.branch or binding['value_hash'] != seal(packet['value'])
            or binding.get('allow_local_lead') is not True or not lead or not lead['receipt']):
        raise ValueError('missing bound lead receipt')
    if binding['preview_hash'] and inbox._dataset(root, project, binding['preview_hash']) != packet['value']:
        raise ValueError('registered evidence changed')
    if lead['reply']['next_step'] != 'targeted_review':
        return _move(root, row, 'parent_only')
    target = lead['reply']['target']
    proposed = lead['successor']
    if proposed['parent'] != lead['receipt'] or proposed['branch'] != body.branch:
        raise ValueError('misbound successor')
    if (k4._norm(target['if_confirmed']) == k4._norm(target['if_refuted']) or
            k4._norm(target['check']) in {k4._norm(s) for s in [packet['assignment'], *packet['recheck']]}):
        return _move(root, row, 'held')
    scope.update(parent_receipt=lead['receipt'])
    if row['state'] == 'parent':
        if not callable(index_reader):
            return False
        index = k4.Index.model_validate(index_reader(lead['receipt'], packet))
        def locate(quote):
            matches = [key for key, point in index.passages.items() if point.quote == quote]
            if len(matches) != 1:
                raise ValueError('unverified or ambiguous successor quote')
            return matches[0]
        result = k4.register(*args, **scope, verified=index, target=dict(prior_work=target['prior_work'],
            claim=locate(target['prior_quote']), observation=locate(target['supplement_quote']), impact=target['if_confirmed']))
        return _move(root, row, 'challenge' if result['ticket'] else 'held', ticket=result['ticket'])
    bound = dict(**scope, ticket=row['ticket'])
    with k4._current(*args, **scope) as (db, _, subject):
        rows = k4._rows(db, subject, row['ticket'])
    if len(rows) == 4:
        return _move(root, row, 'returned', receipt=rows[3]['event']['result']['receipt'])
    if len(rows) == 3:
        if row['state'] == 'lead_claimed' or not _move(root, row, 'lead_claimed'):
            return False
        review = rows[2]['event']['review']
        raw = reviewer('lead', review['binding'], dict(stage='independent_disposition',review=review,
                        external_allowed=False,authorized_to_execute=False))
        k4.dispose(*args, **bound, choice=raw)
        return True
    if len(rows) == 2:  # No known receipt. Do not invoke again.
        return _move(root, row, 'challenge_claimed') if row['state']=='challenge' else False
    release = k4.authorize_local(*args, **bound, confirmed_by=doc['owner'])
    claim = k4.claim_local(*args, **bound, authorized_ticket=release)
    if not claim:
        return False
    request = claim['request']
    raw = reviewer('challenge',row['ticket'],dict(stage='independent_challenge',**request))
    k4.collect(*args, **bound, binding=request['binding'], raw=raw)
    return True


def tick(root, *, local_review, challenge_index=None):
    """One local worker tick. Unknown claims never block other jobs or trigger resends."""
    if not callable(local_review):
        return False
    with _db(root) as db:
        jobs = db.execute("SELECT * FROM jobs WHERE state NOT IN ('returned','parent_only','held','unchanged','blocked') "
                          "ORDER BY rowid").fetchall()
    for row in jobs:
        try:
            if _tick(root, row, local_review, challenge_index):
                return True
        except (ValueError, PermissionError, FileNotFoundError):
            return _move(root, row, 'blocked')
    return False
