"""Private H3 authority. Executable grants are issued only for a new synthetic fixture."""
import getpass
import json
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Literal

from .chain_budget import ResearchChain, plan_binding
from .flow_v2 import ResearchFlowV2, execution_budget
from .followup.bounded_scope import ResearchScope
from .followup.candidate_scope import require_unattempted
from .followup.scope_state import budget_state
from .planning import Contract, ResearchWorkspace, canonical, seal
from .team_compute_scope import InitialComputeScope


class LocalExecutionConsent(Contract):
    action: Literal['execute']
    scope: ResearchScope


class _IsolatedComputeWorkspace(ABC):
    """Private acceptance workspace. Only tests implement the trusted synthetic writer."""
    @abstractmethod
    def _write_fixture(self, stream):
        """Generate fresh input on this stream and return its registration specification."""

    def __init__(self, directory, route):
        from .data_registration import prepare_registration, register_snapshot
        directory = Path(directory)
        directory.mkdir(exist_ok=False)
        self.flow = ResearchFlowV2(ResearchWorkspace(directory/'workspace'), route)
        source = directory/'fixture.parquet'
        with source.open('xb') as stream:
            spec = self._write_fixture(stream)
        preview = prepare_registration(source, spec)
        register_snapshot(self.flow, source, spec, expected_preview_hash=preview['preview_hash'], confirm_registration=True)
        self.dataset = preview['dataset_id']
        self.source_hash = seal(self.flow._source(self.dataset).model_dump())
        self.identity = uuid.uuid4().hex
        with self.flow.ws.connection() as conn:
            conn.execute('CREATE TABLE h3_fixture (identity TEXT PRIMARY KEY, root TEXT, dataset TEXT, source_hash TEXT)')
            conn.execute('INSERT INTO h3_fixture VALUES (?,?,?,?)', (self.identity, str(self.flow.ws.root.resolve()),
                                                                      self.dataset, self.source_hash))

    def create_topic(self, question, authorization, *, confirmed_by, ttl_seconds):
        consent = LocalExecutionConsent.model_validate(authorization)
        return _create_topic(self.flow, question, self.dataset, consent.scope, confirmed_by, ttl_seconds,
                             fixture=self, consent=consent)


def create_simulation_topic(flow, question, dataset, scope, *, confirmed_by, ttl_seconds):
    return _create_topic(flow, question, dataset, scope, confirmed_by, ttl_seconds)


def _create_topic(flow, question, dataset, scope, confirmed_by, ttl_seconds, *, fixture=None, consent=None):
    """Trusted local operator boundary. No input project ID or old approval."""
    if not confirmed_by or confirmed_by != getpass.getuser() or flow.owner != confirmed_by:
        raise PermissionError('explicit local operator required')
    policy = ResearchScope.model_validate(scope).model_dump()
    if consent is not None and (not isinstance(fixture, _IsolatedComputeWorkspace) or fixture.flow is not flow
            or fixture.dataset != dataset or fixture.source_hash != policy['source_hash']
            or consent.action != 'execute' or consent.scope.model_dump() != policy):
        raise ValueError('execute consent outside bound synthetic fixture')
    if (policy['question_hash'] != seal(question)
            or policy['source_hash'] != seal(flow._source(dataset).model_dump())):
        raise ValueError('initial scope binding mismatch')
    project = flow.create(question, dataset)
    chain = ResearchChain(flow.ws).create(project, dict(model_calls=0, tokens=0, cost_micros=0,
        compute_attempts=1, rounds=1), confirmed_by=confirmed_by, ttl_seconds=ttl_seconds,
        mode='live' if consent is not None else 'simulation')
    grant_id = uuid.uuid4().hex if consent is not None else 'h3-' + uuid.uuid4().hex
    with flow._write(), flow.ws.connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        session = flow._session(project, 0)
        if session['status'] != 'clarifying' or session['proposal_id'] or session['plan']:
            raise ValueError('initial topic required')
        binding = plan_binding(flow.ws.root, project)
        if binding['chain_id'] != chain or policy['source_hash'] != seal(flow._source(dataset).model_dump()):
            raise ValueError('initial source or chain changed')
        doc = dict(project_id=project, grant_id=grant_id, owner=confirmed_by, epoch=0,
                   scope=policy, chain_binding=binding, execution_budget=execution_budget())
        if consent is not None:
            doc.update(action=consent.action, fixture=fixture.identity, dataset=dataset)
            _require_fixture(conn, doc, flow.ws.root)
        conn.execute('''CREATE TABLE IF NOT EXISTS team_compute_grants (
            project_id TEXT PRIMARY KEY, grant_id TEXT UNIQUE NOT NULL, document TEXT NOT NULL,
            digest TEXT NOT NULL, consumed_plan TEXT)''')
        conn.execute('INSERT INTO team_compute_grants VALUES (?,?,?,?,NULL)',
                     (project, grant_id, canonical(doc), seal(doc)))
    return project, chain, grant_id


def has_grant(conn, project):
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE name='team_compute_grants'").fetchone()
                and conn.execute('SELECT 1 FROM team_compute_grants WHERE project_id=?', (project,)).fetchone())


def _require_fixture(conn, doc, root):
    if not conn.execute('SELECT 1 FROM h3_fixture WHERE identity=? AND root=? AND dataset=? AND source_hash=?',
                        (doc['fixture'], str(root.resolve()), doc['dataset'], doc['scope']['source_hash'])).fetchone():
        raise ValueError('isolated workspace binding changed')


def require_grant(conn, project, grant_id, owner, root):
    if not has_grant(conn, project):
        raise ValueError('initial topic grant missing')
    row = conn.execute('SELECT * FROM team_compute_grants WHERE project_id=? AND grant_id=?',
                       (project, grant_id)).fetchone()
    if row is None:
        raise ValueError('scope grant mismatch')
    doc = json.loads(row['document'])
    if (seal(doc) != row['digest'] or doc['project_id'] != project or doc['grant_id'] != grant_id
            or doc['owner'] != owner or owner != getpass.getuser() or doc.get('action') != 'execute'
            or doc['chain_binding']['mode'] != 'live'):
        raise ValueError('scope grant binding changed')
    _require_fixture(conn, doc, root)
    return dict(doc, consumed_plan=row['consumed_plan'])


def check_claim(flow, conn, grant, session, plan, chain, round_number):
    if grant['consumed_plan'] is not None or chain != grant['chain_binding']['chain_id']:
        raise ValueError('grant consumed or chain mismatch')
    project = grant['project_id']
    require_unattempted(conn, project)
    # BEGIN IMMEDIATE excludes competing writers while the original read-only
    # projections and compiler inspect this same workspace.
    guard = InitialComputeScope(**{k: grant[k] for k in
        ('project_id', 'epoch', 'scope', 'chain_binding', 'execution_budget')})
    guard.claim(plan['plan_hash'], current_plan=plan, original_text=session['original_text'],
                budget=budget_state(flow.ws.root, project), round_number=round_number, attempt_state='none')


def consume(conn, grant_id, plan_hash):
    changed = conn.execute('UPDATE team_compute_grants SET consumed_plan=? '
                           'WHERE grant_id=? AND consumed_plan IS NULL', (plan_hash, grant_id))
    if changed.rowcount != 1:
        raise ValueError('scope already consumed')
