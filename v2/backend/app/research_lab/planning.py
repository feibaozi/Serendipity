"""Offline L1b contracts and independent research state, not an LLM client."""
from contextlib import contextmanager
from datetime import date
import hashlib
import json
from pathlib import Path
import sqlite3
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .execution import FIXED, digest, validate_spec
from .admission import calendar_ready, ASSOCIATION


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class UnderstandingCard(Contract):
    original_text: str = Field(min_length=1, max_length=12000)
    question: str = Field(min_length=1, max_length=2000)
    purpose: Literal['description', 'association', 'prediction', 'trading', 'causal']
    symbols: list[str] = Field(min_length=1, max_length=100)
    signal: str = Field(min_length=1, max_length=200)
    outcome: str = Field(min_length=1, max_length=200)
    decision_time: str = Field(min_length=1, max_length=200)
    research_mode: Literal['retrospective', 'historical_prediction']
    mechanism_hypothesis: str = ''
    alternative_explanations: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)


class DatasetCapability(Contract):
    """Registered by local data tooling, never accepted as model attestation."""
    dataset_id: str = Field(min_length=1)
    snapshot: str = Field(min_length=1)
    sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    symbols: list[str] = Field(min_length=1)
    calendar: list[str] = Field(min_length=1)
    available_time: Literal['source_verified', 'rule_inferred', 'unknown']
    availability_basis: str = ''
    research_allowed: bool = True
    external_allowed: bool = False
    volume_unit: Literal['lot', 'share', 'unknown']
    adjustment: Literal['close_times_factor', 'unknown']


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def seal(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class ResearchWorkspace:
    """Construction is explicit initialization. Read methods never repair state."""
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path = self.root/'metadata.sqlite'
        if self.db_path.is_symlink():
            raise ValueError('metadata outside workspace scope')
        with self.connection() as conn:
            if conn.execute('PRAGMA journal_mode').fetchone()[0] != 'wal':
                if conn.execute('PRAGMA journal_mode=WAL').fetchone()[0] != 'wal':
                    raise ValueError('research metadata requires WAL journaling')
            conn.executescript('''
                CREATE TABLE IF NOT EXISTS projects(project_id TEXT PRIMARY KEY, revision INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS revisions(project_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    plan_hash TEXT NOT NULL, document TEXT NOT NULL, PRIMARY KEY(project_id,revision));
                CREATE TABLE IF NOT EXISTS confirmations(project_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    approval_id TEXT NOT NULL UNIQUE, document TEXT NOT NULL, PRIMARY KEY(project_id,revision));
            ''')

    @contextmanager
    def connection(self, readonly=False):
        conn = sqlite3.connect(self.db_path.as_uri()+'?mode=ro', uri=True) if readonly else sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        if readonly: conn.execute('PRAGMA query_only=ON')
        else: conn.execute('PRAGMA synchronous=FULL')
        try:
            with conn: yield conn
        finally:
            conn.close()

    def create_project(self):
        project_id = uuid.uuid4().hex
        with self.connection() as conn:
            conn.execute('INSERT INTO projects VALUES (?,0)', (project_id,))
        return project_id

    def read_project(self, project_id):
        with self.connection(readonly=True) as conn:
            row = conn.execute('SELECT * FROM projects WHERE project_id=?', (project_id,)).fetchone()
            if row is None: raise KeyError(project_id)
            return dict(row)

    def _snapshot(self, data):
        relative = Path(data.snapshot)
        path = (self.root/relative).resolve()
        if relative.is_absolute() or not path.is_relative_to(self.root) or not path.is_file() or path.suffix != '.parquet':
            raise ValueError('snapshot outside scope or unavailable')
        if digest(path) != data.sha256:
            raise ValueError('snapshot integrity failure')
        return path

    def read_plan(self, project_id, revision=None):
        with self.connection(readonly=True) as conn:
            if revision is None:
                row = conn.execute('SELECT revision FROM projects WHERE project_id=?', (project_id,)).fetchone()
                if row is None: raise KeyError(project_id)
                revision = row['revision']
            row = conn.execute('SELECT * FROM revisions WHERE project_id=? AND revision=?', (project_id,revision)).fetchone()
            if row is None: raise KeyError((project_id,revision))
            document = json.loads(row['document'])
            if seal(document) != row['plan_hash']: raise ValueError('plan integrity failure')
            return dict(document, plan_hash=row['plan_hash'])

    def _review(self, card, data):
        import pyarrow as pa
        import pyarrow.parquet as pq
        path = self._snapshot(data)
        reasons = []; proxy = []
        metadata = pq.ParquetFile(path)
        schema = metadata.schema_arrow
        names = set(schema.names)
        required = {'stock_code','trade_date','volume','close','adj_factor'}
        if not required.issubset(names): reasons.append('missing_fields:'+','.join(sorted(required-names)))
        for name in ('volume','close','adj_factor'):
            if name in names and not (pa.types.is_integer(schema.field(name).type) or pa.types.is_floating(schema.field(name).type)):
                reasons.append('nonnumeric_field:'+name)
        if metadata.metadata.num_rows == 0: reasons.append('empty_snapshot')
        if not data.research_allowed: reasons.append('research_not_authorized')
        if card.open_questions: reasons.append('unresolved_questions')
        if card.purpose != 'association': reasons.append('unsupported_purpose')
        if (card.signal, card.outcome, card.decision_time) != ('volume_ratio_20','adjusted_close_return_5','after_close'):
            reasons.append('unsupported_method_contract')
        if len(set(card.symbols)) != len(card.symbols) or sorted(card.symbols) != sorted(data.symbols):
            reasons.append('population_requires_explicit_snapshot_projection')
        if data.adjustment != 'close_times_factor': reasons.append('unverified_adjustment')
        if data.volume_unit == 'unknown': reasons.append('unverified_volume_unit')
        if not calendar_ready(ASSOCIATION,data.calendar):
            reasons.append('insufficient_or_invalid_calendar')
        for day in data.calendar:
            if date.fromisoformat(day).isoformat() != day: raise ValueError('noncanonical date')
        if data.available_time != 'unknown' and not data.availability_basis.strip():
            reasons.append('availability_basis_missing')
        # This executor only establishes retrospective association, irrespective of data richness.
        if card.research_mode == 'historical_prediction': proxy.append('retrospective_association_only')
        return dict(status='unsupported' if reasons else 'proxy' if proxy else 'exact',
            blocking_reasons=reasons, substitutions=proxy,
            checks={'schema_fields': sorted(names), 'snapshot_hash': data.sha256,
                    'physical_row_count': metadata.metadata.num_rows,
                    'historical_availability': data.available_time, 'row_quality': 'checked_by_L1a_at_execution'},
            effective_mode='retrospective', validation_status='exploratory')

    def propose(self, project_id, card, data, *, expected_revision):
        # Revalidate even model_copy() inputs; fixed receipts have no execution authority.
        card = UnderstandingCard.model_validate(card.model_dump() if isinstance(card, BaseModel) else card)
        data = DatasetCapability.model_validate(data.model_dump() if isinstance(data, BaseModel) else data)
        capability = self._review(card, data)
        spec = dict(FIXED, symbols=card.symbols, calendar=data.calendar,
                    availability=data.available_time+'; retrospective only')
        validate_spec(spec)
        document = dict(schema_version='research_plan_v1', project_id=project_id, revision=expected_revision+1,
            understanding=card.model_dump(), dataset=data.model_dump(), capability=capability,
            plan=dict(spec=spec, purpose='association', research_mode='retrospective',
                      primary_metric='equal_weight_mean_difference_percentage_point',
                      limits=dict(seconds=120, memory_bytes=2*1024**3, output_bytes=256*1024**2, threads=1),
                      model_calls_allowed=0, external_payloads_allowed=False,
                      scope='fixed baseline only; no variable search or automatic execution'))
        plan_hash = seal(document)
        with self.connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            row = conn.execute('SELECT revision FROM projects WHERE project_id=?', (project_id,)).fetchone()
            if row is None: raise KeyError(project_id)
            if row['revision'] != expected_revision: raise ValueError('stale revision')
            if expected_revision:
                previous = conn.execute('SELECT document FROM revisions WHERE project_id=? AND revision=1', (project_id,)).fetchone()
                if json.loads(previous['document'])['understanding']['original_text'] != card.original_text:
                    raise ValueError('original user statement is immutable; use a new project')
            conn.execute('INSERT INTO revisions VALUES (?,?,?,?)', (project_id, expected_revision+1, plan_hash, canonical(document)))
            conn.execute('UPDATE projects SET revision=? WHERE project_id=?', (expected_revision+1, project_id))
        return dict(document, plan_hash=plan_hash)

    def _current(self, conn, project_id, revision):
        row = conn.execute('SELECT revision FROM projects WHERE project_id=?', (project_id,)).fetchone()
        if row is None: raise KeyError(project_id)
        if row['revision'] != revision: raise ValueError('stale revision; new confirmation required')
        stored = conn.execute('SELECT * FROM revisions WHERE project_id=? AND revision=?', (project_id, revision)).fetchone()
        document = json.loads(stored['document'])
        if seal(document) != stored['plan_hash']: raise ValueError('plan integrity failure')
        return document, stored['plan_hash']

    def confirm(self, project_id, revision, plan_hash, *, confirmed_by, accept_proxy=False):
        if not confirmed_by.strip(): raise ValueError('explicit confirmer required')
        with self.connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            document, stored_hash = self._current(conn, project_id, revision)
            if plan_hash != stored_hash: raise ValueError('plan hash mismatch')
            capability = document['capability']
            if capability['status'] == 'unsupported': raise ValueError('plan not executable')
            if capability['status'] == 'proxy' and not accept_proxy: raise ValueError('explicit proxy consent required')
            self._snapshot(DatasetCapability.model_validate(document['dataset']))
            previous = conn.execute('SELECT document FROM confirmations WHERE project_id=? AND revision=?', (project_id,revision)).fetchone()
            if previous: return json.loads(previous['document'])
            approval = dict(approval_id=uuid.uuid4().hex, project_id=project_id, revision=revision,
                            plan_hash=plan_hash, confirmed_by=confirmed_by, proxy_accepted=accept_proxy,
                            model_calls_allowed=0, execution_started=False)
            conn.execute('INSERT INTO confirmations VALUES (?,?,?,?)', (project_id, revision, approval['approval_id'], canonical(approval)))
            return approval

    def execution_contract(self, project_id, approval_id):
        with self.connection(readonly=True) as conn:
            row = conn.execute('SELECT * FROM confirmations WHERE project_id=? AND approval_id=?', (project_id,approval_id)).fetchone()
            if row is None: raise ValueError('explicit confirmation missing')
            document, plan_hash = self._current(conn, project_id, row['revision'])
            approval = json.loads(row['document'])
            if approval['plan_hash'] != plan_hash: raise ValueError('approval hash mismatch')
            data = DatasetCapability.model_validate(document['dataset'])
            path = self._snapshot(data)
            return dict(entrypoint='app.research_lab.execution.execute', snapshot=str(path),
                spec=document['plan']['spec'], root=str(self.root/'runs'),
                research_mode='retrospective', validation_status='exploratory',
                model_calls_allowed=0, approval_id=approval_id, plan_hash=plan_hash,
                execution_started=False)
