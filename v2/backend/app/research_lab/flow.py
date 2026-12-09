"""Local single-user coordinator. Public actions never accept identity or permissions."""
from contextlib import closing, contextmanager
import errno
import getpass
import json
import sqlite3
import uuid

from .model_access import ModelAccess
from .planning import DatasetCapability, UnderstandingCard, canonical, seal


class ResearchFlow:
    def __init__(self, workspace, route, *, protocol=None, live_enabled=False):
        self.ws=workspace
        self.owner=getpass.getuser()
        if not self.owner:raise ValueError('local operator unavailable')
        with workspace.connection() as conn:
            conn.executescript('''
                CREATE TABLE IF NOT EXISTS flow_sources(dataset_id TEXT PRIMARY KEY, document TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS flow_sessions(project_id TEXT PRIMARY KEY, owner TEXT NOT NULL, document TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS flow_grants(grant_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, epoch INTEGER NOT NULL, source_hash TEXT NOT NULL, packet TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS flow_proposals(proposal_id TEXT PRIMARY KEY, project_id TEXT NOT NULL,
                    epoch INTEGER NOT NULL, source_hash TEXT NOT NULL, document TEXT NOT NULL,
                    UNIQUE(project_id,document));
            ''')
        self.access=ModelAccess(workspace,route,guard=self._grant_guard,protocol=protocol,live_enabled=live_enabled)

    @contextmanager
    def _write(self):
        # Separate from metadata transactions; process exit releases the mutex.
        lock=self.ws.root/'flow-write.sqlite'
        with closing(sqlite3.connect(lock,timeout=0)) as db:
            try:
                db.execute('BEGIN IMMEDIATE')
            except sqlite3.OperationalError as exc:
                if exc.sqlite_errorcode==sqlite3.SQLITE_BUSY:
                    raise FileExistsError(errno.EEXIST,'flow write busy',str(lock)) from exc
                raise
            yield

    def register_dataset(self, data):
        """Trusted local data-administration operation, not a client/model command."""
        data=DatasetCapability.model_validate(data.model_dump() if isinstance(data,DatasetCapability) else data)
        self.ws._snapshot(data)
        with self._write(), self.ws.connection() as conn:
            old=conn.execute('SELECT document FROM flow_sources WHERE dataset_id=?',(data.dataset_id,)).fetchone()
            if old:
                previous=json.loads(old['document'])
                if (previous['snapshot'],previous['sha256'])!=(data.snapshot,data.sha256):
                    raise ValueError('snapshot identity is immutable; use a new dataset_id')
            conn.execute('INSERT INTO flow_sources VALUES (?,?) ON CONFLICT(dataset_id) DO UPDATE SET document=excluded.document',
                         (data.dataset_id,canonical(data.model_dump())))

    def _source(self, dataset_id):
        if dataset_id is None:
            raise ValueError('project has no selected research source')
        with self.ws.connection(readonly=True) as conn:
            row=conn.execute('SELECT document FROM flow_sources WHERE dataset_id=?',(dataset_id,)).fetchone()
        if row is None:raise ValueError('source not registered')
        return DatasetCapability.model_validate_json(row['document'])

    def _save(self, session):
        with self.ws.connection() as conn:
            conn.execute('UPDATE flow_sessions SET document=? WHERE project_id=?',
                         (canonical(session),session['project_id']))

    def create(self, original_text, dataset_id=None):
        if not isinstance(original_text,str) or not original_text.strip() or len(original_text)>12000:
            raise ValueError('original text required')
        if dataset_id is not None:
            self._source(dataset_id)
        with self._write():
            project=self.ws.create_project()
            session=dict(project_id=project,original_text=original_text,dataset_id=dataset_id,
                         epoch=0,answers=[],status='clarifying',proposal_id=None,plan=None)
            with self.ws.connection() as conn:
                conn.execute('INSERT INTO flow_sessions VALUES (?,?,?)',(project,self.owner,canonical(session)))
        return project

    def read(self, project):
        with self.ws.connection(readonly=True) as conn:
            row=conn.execute('SELECT * FROM flow_sessions WHERE project_id=?',(project,)).fetchone()
        if row is None:raise KeyError(project)
        if row['owner']!=self.owner:raise PermissionError('local operator does not own project')
        return json.loads(row['document'])

    def _session(self, project, epoch):
        session=self.read(project)
        if session['epoch']!=epoch:raise ValueError('stale dialogue epoch')
        return session

    def answer(self, project, text, *, expected_epoch):
        if not isinstance(text,str) or not text.strip() or len(text)>12000:raise ValueError('answer required')
        with self._write():
            session=self._session(project,expected_epoch)
            session['answers'].append(text)
            session.update(epoch=expected_epoch+1,status='clarifying',plan=None)
            self._save(session)
        return session

    def packet(self, project):
        import pyarrow.parquet as pq
        session=self.read(project)
        previous=None
        if session['proposal_id']:
            with self.ws.connection(readonly=True) as conn:
                row=conn.execute('SELECT document FROM flow_proposals WHERE proposal_id=?',(session['proposal_id'],)).fetchone()
                previous=json.loads(row['document'])['understanding']
        catalog = None
        if session['dataset_id'] is not None:
            data = self._source(session['dataset_id'])
            path = self.ws._snapshot(data)
            catalog = dict(
            fields=pq.read_schema(path).names,availability=data.available_time,
            units=dict(volume=data.volume_unit,adjustment=data.adjustment),
            coverage=dict(symbols=data.symbols,start=data.calendar[0],end=data.calendar[-1]),
            limitations=['Directory metadata is not a row-quality or effect certification'])
        return dict(original_text=session['original_text'],data_catalog=catalog,
            context=dict(answers=session['answers'],previous_understanding=previous))

    def authorize_understanding(self, project, *, expected_epoch, max_tokens, max_cost_micros, output_tokens):
        with self._write():
            grant=self._authorize_understanding(project,expected_epoch=expected_epoch,max_tokens=max_tokens,
                max_cost_micros=max_cost_micros,output_tokens=output_tokens)
        return grant

    def _authorize_understanding(self,project,*,expected_epoch,max_tokens,max_cost_micros,output_tokens,live_authorized=False):
        session=self._session(project,expected_epoch)
        data = self._source(session['dataset_id']) if session['dataset_id'] is not None else None
        if data is not None and (not data.research_allowed or not data.external_allowed):
            raise ValueError('source external permission denied')
        if live_authorized and not self.access.live_enabled:raise ValueError('live disabled')
        packet=self.packet(project)
        grant=self.access.authorize(project,packet,approved_by=self.owner,max_calls=1,
            max_tokens=max_tokens,max_cost_micros=max_cost_micros,output_tokens=output_tokens,
            live_authorized=live_authorized,external_allowed=data.external_allowed if data is not None else True)
        with self.ws.connection() as conn:
            conn.execute('INSERT INTO flow_grants VALUES (?,?,?,?,?)',(grant,project,expected_epoch,seal(data.model_dump() if data is not None else None),canonical(packet)))
        return grant

    def _grant_guard(self, grant):
        with self.ws.connection(readonly=True) as conn:
            row=conn.execute('SELECT * FROM flow_grants WHERE grant_id=?',(grant['grant_id'],)).fetchone()
        if row is None or row['project_id']!=grant['project_id']:raise ValueError('grant has no flow binding')
        session=self._session(grant['project_id'],row['epoch'])
        if session['dataset_id'] is None:
            if row['source_hash'] != seal(None) or json.loads(row['packet'])['data_catalog'] is not None:
                raise ValueError('source permission or version changed')
            return
        source=self._source(session['dataset_id'])
        if not source.research_allowed or not source.external_allowed or seal(source.model_dump())!=row['source_hash']:
            raise ValueError('source permission or version changed')
        self.ws._snapshot(source)

    def request_understanding(self, project, grant, request_key, *, simulate=None):
        session=self.read(project)
        with self.ws.connection(readonly=True) as conn:
            binding=conn.execute('SELECT * FROM flow_grants WHERE grant_id=?',(grant,)).fetchone()
        if binding is None or binding['project_id']!=project:raise ValueError('grant belongs to another project')
        result=self.access.invoke(grant,json.loads(binding['packet']),request_key,simulate=simulate)
        if result['status']!='returned':return result
        with self._write():
            self._session(project,session['epoch'])
            with self.ws.connection(readonly=True) as conn:
                binding=conn.execute('SELECT * FROM flow_grants WHERE grant_id=?',(grant,)).fetchone()
            self._grant_guard(dict(grant_id=grant,project_id=project))
            document=dict(grant_id=grant,request_key=request_key,understanding=result['understanding'])
            with self.ws.connection() as conn:
                old=conn.execute('SELECT proposal_id FROM flow_proposals WHERE project_id=? AND document=?',(project,canonical(document))).fetchone()
                proposal=old['proposal_id'] if old else uuid.uuid4().hex
                if old is None:
                    conn.execute('INSERT INTO flow_proposals VALUES (?,?,?,?,?)',(proposal,project,session['epoch'],binding['source_hash'],canonical(document)))
            if old:return dict(result,proposal_id=proposal)
            session.update(status='proposal_ready',proposal_id=proposal,plan=None)
            self._save(session)
        return dict(result,proposal_id=proposal)

    def prepare_plan(self, project, proposal, *, expected_epoch):
        with self._write():
            session=self._session(project,expected_epoch)
            with self.ws.connection(readonly=True) as conn:
                row=conn.execute('SELECT * FROM flow_proposals WHERE project_id=? AND proposal_id=?',(project,proposal)).fetchone()
            if row is None or row['epoch']!=expected_epoch:raise ValueError('stale proposal')
            data=self._source(session['dataset_id'])
            if seal(data.model_dump())!=row['source_hash']:raise ValueError('source changed')
            if session['proposal_id']==proposal and session['plan'] is not None:
                return self.ws.read_plan(project,session['plan']['revision'])
            card=UnderstandingCard.model_validate(json.loads(row['document'])['understanding'])
            plan=self.ws.propose(project,card,data,expected_revision=self.ws.read_project(project)['revision'])
            session.update(status='awaiting_confirmation',proposal_id=proposal,
                           plan=dict(revision=plan['revision'],plan_hash=plan['plan_hash'],source_hash=row['source_hash']))
            self._save(session)
        return plan

    def confirm_plan(self, project, plan_hash, *, expected_epoch, accept_proxy=False):
        with self._write():
            session=self._session(project,expected_epoch);plan=session['plan']
            if plan is None:raise ValueError('reviewed draft required')
            if plan_hash!=plan['plan_hash']:raise ValueError('plan hash mismatch')
            if seal(self._source(session['dataset_id']).model_dump())!=plan['source_hash']:raise ValueError('source permission or version changed')
            approval=self.ws.confirm(project,plan['revision'],plan_hash,confirmed_by=self.owner,accept_proxy=accept_proxy)
            session.update(status='approved')
            self._save(session)
        return approval

    def execution_contract(self, project, approval_id):
        session=self.read(project)
        if session['status']!='approved' or session['plan'] is None:
            raise ValueError('stale or unapproved dialogue')
        data=self._source(session['dataset_id'])
        if seal(data.model_dump())!=session['plan']['source_hash']:raise ValueError('source permission or version changed')
        contract=self.ws.execution_contract(project,approval_id)
        if contract['plan_hash']!=session['plan']['plan_hash']:raise ValueError('stale plan')
        return contract
