"""Isolated coordinator-to-v2 compiler bridge; no approval or execution switch."""
import json
import logging
from pathlib import Path
import sqlite3
import uuid
import pyarrow as pa
import pyarrow.parquet as pq

from .flow import ResearchFlow
from . import execution, result_review_handoff
from .planning import canonical,seal
from .understanding_v2 import DataFacts,Context,BUSINESS_TARGETS,compile_proposal
from .understanding_v2_channel import PROTOCOL
from .model_access import estimate


def execution_code_ref():
    return seal({p.name:execution.digest(p) for p in Path(__file__).parent.glob('*.py')})


def execution_budget():
    return dict(seconds=120,memory_bytes=2*1024**3,output_bytes=256*1024**2,
                threads=1,max_attempts=1,model_calls_allowed=0,external_payloads_allowed=False)


class ResearchFlowV2(ResearchFlow):
    def __init__(self,workspace,route,*,live_enabled=False):
        super().__init__(workspace,route,protocol=PROTOCOL,live_enabled=live_enabled)
        with workspace.connection() as conn:
            conn.executescript('''
                CREATE TABLE IF NOT EXISTS flow_v2_facts(dataset_id TEXT PRIMARY KEY, source_hash TEXT NOT NULL, document TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS flow_v2_plans(project_id TEXT NOT NULL, plan_hash TEXT NOT NULL, document TEXT NOT NULL,
                    PRIMARY KEY(project_id,plan_hash));
                CREATE TABLE IF NOT EXISTS flow_v2_approvals(approval_id TEXT PRIMARY KEY, project_id TEXT NOT NULL,
                    plan_hash TEXT NOT NULL, document TEXT NOT NULL, UNIQUE(project_id,plan_hash));
                CREATE TABLE IF NOT EXISTS flow_v2_starts(approval_id TEXT PRIMARY KEY, document TEXT NOT NULL);
            ''')
            conn.execute(result_review_handoff.TABLE)

    def understanding_preview(self,project,*,expected_epoch):
        session=self._session(project,expected_epoch)
        source=self._source(session['dataset_id']) if session['dataset_id'] is not None else None
        packet=self.packet(project);route=self.access.route
        output=route['max_output']
        tokens,cost=estimate(route,packet,output,build_messages=PROTOCOL.messages)
        preview=dict(project_id=project,epoch=expected_epoch,external_payload=packet,
            packet_hash=PROTOCOL.packet_hash(packet),route_hash=seal(route),prompt_hash=seal(PROTOCOL.prompt),
            source_hash=seal(source.model_dump() if source is not None else None),output_tokens=output,max_calls=1,
            reserved_tokens=tokens,reserved_cost_micros=cost,price_status='configured_estimate_not_invoice',
            currency='CNY',cost_unit='micro_CNY',ttl_seconds=3600,
            model=route['model'],endpoint=route['endpoint'],mode=route.get('extra_params',{}).get('thinking',{}),
            authorization_available=bool((source is None or source.research_allowed and source.external_allowed) and cost is not None and output>0))
        return dict(preview,preview_hash=seal(preview))

    def authorize_live_understanding(self,project,*,expected_epoch,preview_hash):
        with self._write():
            preview=self.understanding_preview(project,expected_epoch=expected_epoch)
            if preview['preview_hash']!=preview_hash or not preview['authorization_available']:
                raise ValueError('preview changed or external authorization unavailable')
            return self._authorize_understanding(project,expected_epoch=expected_epoch,
                max_tokens=preview['reserved_tokens'],max_cost_micros=preview['reserved_cost_micros'],
                output_tokens=preview['output_tokens'],live_authorized=True)

    def register_data_facts(self,facts):
        """Trusted local data-tool operation, not model/client output."""
        facts=DataFacts.model_validate(facts)
        source=self._source(facts.dataset_id)
        self._validate_data_facts(source,facts)
        with self._write(),self.ws.connection() as conn:
            conn.execute('INSERT INTO flow_v2_facts VALUES (?,?,?) ON CONFLICT(dataset_id) DO UPDATE SET source_hash=excluded.source_hash,document=excluded.document',
                         (facts.dataset_id,seal(source.model_dump()),canonical(facts.model_dump())))

    def _validate_data_facts(self,source,facts):
        path=self.ws._snapshot(source)
        schema=pq.read_schema(path)
        numeric=[f.name for f in schema if pa.types.is_integer(f.type) or pa.types.is_floating(f.type)]
        if facts.dataset_id!=source.dataset_id:raise ValueError('capability dataset mismatch')
        if set(facts.fields)!=set(schema.names) or set(facts.numeric_fields)!=set(numeric):raise ValueError('capability schema mismatch')
        if facts.calendar!=source.calendar or sorted(facts.symbols)!=sorted(source.symbols) or facts.research_allowed!=source.research_allowed or facts.available_time!=source.available_time:
            raise ValueError('capability directory mismatch')
        if facts.adjustment_verified and source.adjustment!='close_times_factor':raise ValueError('capability adjustment mismatch')

    def create_dataset_with_facts(self,source,facts):
        """Atomically create a role-selected source; never overwrite admin state."""
        from .planning import DatasetCapability
        source=DatasetCapability.model_validate(source)
        facts=DataFacts.model_validate(facts)
        with self._write(),self.ws.connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            current=conn.execute('SELECT document FROM flow_sources WHERE dataset_id=?',(source.dataset_id,)).fetchone()
            current_facts=conn.execute('SELECT source_hash,document FROM flow_v2_facts WHERE dataset_id=?',(source.dataset_id,)).fetchone()
            if current is not None or current_facts is not None:
                if (current is None or current_facts is None
                        or json.loads(current['document'])!=source.model_dump()
                        or current_facts['source_hash']!=seal(source.model_dump())
                        or json.loads(current_facts['document'])!=facts.model_dump()):
                    raise ValueError('dataset registration changed; administrator review required')
                self._validate_data_facts(source,facts)
                return
            self._validate_data_facts(source,facts)
            conn.execute('INSERT INTO flow_sources VALUES (?,?)',(source.dataset_id,canonical(source.model_dump())))
            conn.execute('INSERT INTO flow_v2_facts VALUES (?,?,?)',
                (facts.dataset_id,seal(source.model_dump()),canonical(facts.model_dump())))

    def _facts(self,project):
        return self._dataset_facts(self.read(project)['dataset_id'])

    def _dataset_facts(self,dataset_id):
        source=self._source(dataset_id)
        with self.ws.connection(readonly=True) as conn:
            row=conn.execute('SELECT * FROM flow_v2_facts WHERE dataset_id=?',(source.dataset_id,)).fetchone()
        if row is None or row['source_hash']!=seal(source.model_dump()):raise ValueError('capability registration stale or missing')
        self.ws._snapshot(source)
        return DataFacts.model_validate_json(row['document'])

    def packet(self,project):
        # Reuse ownership, directory filtering and previous-card projection.
        base=super().packet(project);session=self.read(project)
        facts=self._facts(project) if session['dataset_id'] is not None else None
        context=Context(turns=[{'turn_id':'t0','text':session['original_text']}]+[
            {'turn_id':'t'+str(i+1),'text':text} for i,text in enumerate(session['answers'])],
            required_turns=session.get('reply_targets',{}),epoch=session['epoch'])
        packet = dict(protocol_version='understanding_v2',original_text=base['original_text'],data_catalog=base['data_catalog'],
            capability_ref=seal(facts.model_dump()) if facts is not None else None,context=context.model_dump(),previous_understanding=None)
        prior = base['context']['previous_understanding']
        if prior is not None:
            packet['previous_questions'] = prior.get('issues', [])
        return packet

    def _grant_guard(self,grant):
        super()._grant_guard(grant)
        with self.ws.connection(readonly=True) as conn:
            row=conn.execute('SELECT packet FROM flow_grants WHERE grant_id=?',(grant['grant_id'],)).fetchone()
        packet=json.loads(row['packet'])
        session=self.read(grant['project_id'])
        actual=seal(self._facts(grant['project_id']).model_dump()) if session['dataset_id'] is not None else None
        if packet['capability_ref']!=actual:raise ValueError('capability changed')

    def answer(self,project,text,*,expected_epoch,targets):
        if not isinstance(text,str) or not text.strip() or len(text)>12000:raise ValueError('answer required')
        if not targets or len(set(targets))!=len(targets) or any(t not in BUSINESS_TARGETS for t in targets):raise ValueError('explicit reply targets required')
        with self._write():
            session=self._session(project,expected_epoch)
            session['answers'].append(text)
            links=dict(session.get('reply_targets',{}))
            links.update({t:'t'+str(len(session['answers'])) for t in targets})
            session.update(epoch=expected_epoch+1,status='clarifying',plan=None,reply_targets=links)
            self._save(session)
        return session

    def confirm_intent(self,project,*,expected_epoch,proposal_id,proposal_hash,minimum_delivery):
        from .intent_alignment import confirm
        return confirm(self,project,expected_epoch=expected_epoch,proposal_id=proposal_id,
                       proposal_hash=proposal_hash,minimum_delivery=minimum_delivery)

    def _candidate(self,project,proposal,epoch):
        session=self._session(project,epoch)
        with self.ws.connection(readonly=True) as conn:
            row=conn.execute('SELECT * FROM flow_proposals WHERE project_id=? AND proposal_id=?',(project,proposal)).fetchone()
        if row is None or row['epoch']!=epoch:raise ValueError('stale proposal')
        document=json.loads(row['document'])
        provenance=None
        from . import team_association_handoff as association
        from . import team_design_handoff as design
        role_plan=document.get('origin') in (association.ORIGIN,design.ORIGIN)
        if not role_plan and session['proposal_id']!=proposal:raise ValueError('proposal is not current')
        if document.get('origin')==design.ORIGIN:
            from .role_source_selection import resolve_document_source
            selected=resolve_document_source(self.ws.root,project,document)
            source,facts=selected['source'],selected['facts']
        else:
            source=self._source(session['dataset_id']);facts=self._dataset_facts(source.dataset_id)
        source_hash=seal(source.model_dump())
        if not source.research_allowed:raise ValueError('research permission denied')
        if document.get('origin') in (association.ORIGIN,design.ORIGIN):
            if row['source_hash']!=source_hash:raise ValueError('role plan source changed')
            origin = design if document['origin']==design.ORIGIN else association
            packet,provenance=origin.validate(self.ws.root,project,document)
            analysis_source_hash=source_hash
        elif document.get('origin')=='human_candidate_parameters_v1':
            from .followup.candidate_registration import validate_parameters
            if row['source_hash']!=source_hash:raise ValueError('human parameter source changed')
            packet,provenance=validate_parameters(self,project,document,session,source_hash,facts.model_dump())
            analysis_source_hash=source_hash
        elif document.get('origin')=='archived_description_receipt_v1':
            from .receipt_handoff import validate_handoff
            if row['source_hash']!=source_hash:raise ValueError('handoff source changed')
            packet,provenance=validate_handoff(document,session,source_hash,facts.model_dump(),self.owner)
            analysis_source_hash=source_hash
        elif document.get('origin') in {'local_fixed_description_v1','local_fixed_association_v1'}:
            from .manual_description import validate
            if row['source_hash']!=source_hash or source.external_allowed:raise ValueError('local description source changed')
            packet,provenance=validate(document,session,source_hash,facts.model_dump(),self.owner)
            analysis_source_hash=source_hash
        else:
            # Native live analyses were authorized with external_allowed=True.
            analysis_source_hash=seal(source.model_copy(update={'external_allowed':True}).model_dump())
            if row['source_hash']!=analysis_source_hash:raise ValueError('source changed')
            with self.ws.connection(readonly=True) as conn:
                grant=conn.execute('SELECT * FROM flow_grants WHERE grant_id=?',(document['grant_id'],)).fetchone()
                receipt=conn.execute('SELECT result FROM model_receipts WHERE grant_id=? AND request_key=?',
                    (document['grant_id'],document['request_key'])).fetchone()
            if grant is None or grant['project_id']!=project or grant['epoch']!=epoch or grant['source_hash']!=analysis_source_hash:
                raise ValueError('analysis source binding mismatch')
            result=json.loads(receipt['result']) if receipt else {}
            if result.get('status')!='returned' or result.get('understanding')!=document['understanding']:
                raise ValueError('successful analysis receipt required')
            packet=json.loads(grant['packet'])
        if packet['capability_ref']!=seal(facts.model_dump()):raise ValueError('capability changed')
        registered_table = (document.get('origin')==design.ORIGIN and provenance.get('registered_spec') is not None)
        if registered_table:
            from .registered_table_method import compile_plan
            compiled=compile_plan(provenance)
        else:
            compiled=compile_proposal(document['understanding'],packet['context'],facts.model_dump(),
                                      adopted_design=document.get('origin')==design.ORIGIN)
        compiler_hash=compiled.pop('plan_hash')
        if not registered_table and ('metric' in document['understanding'] or document.get('origin') in ('local_fixed_association_v1',association.ORIGIN,design.ORIGIN)):
            from .admission import ASSOCIATION,DESCRIPTION
            from .data_catalogue import read_method_admission
            method=DESCRIPTION if 'metric' in document['understanding'] else ASSOCIATION
            admission=read_method_admission(self.ws.root,source.dataset_id,method)
            if admission['source_ref']!=source_hash:raise ValueError('admission source changed')
            if provenance and 'registration_ref' in provenance and provenance['registration_ref']!=admission['registration_ref']:
                raise ValueError('handoff registration changed')
            compiled['method_admission']=admission
            if not admission['ready']:
                compiled.update(status='data_not_ready',execution_spec=None,method_binding=None)
                compiled['blockers'].extend(dict(layer='data',code=code,target='method_admission') for code in admission['blockers'])
        compiled.update(project_id=project,proposal_id=proposal,intent_proposal_id=session['proposal_id'],
            dataset_id=source.dataset_id,epoch=epoch,compiler_plan_hash=compiler_hash,
            source_hash=source_hash,analysis_source_hash=analysis_source_hash,capability_ref=packet['capability_ref'],
            execution_code_ref=execution_code_ref(),execution_budget=execution_budget())
        from .chain_budget import plan_binding
        membership=plan_binding(self.ws.root,project)
        if membership is not None:compiled['chain_budget_binding']=membership
        if provenance:compiled['understanding_provenance']=provenance
        from .followup.candidate_scope import validate
        scope_binding=validate(self.ws.root,project,document['understanding'])
        if scope_binding is not None:compiled['research_scope_binding']=scope_binding
        return dict(compiled,plan_hash=seal(compiled))

    def prepare_plan(self,project,proposal,*,expected_epoch):
        with self._write():
            session=self._session(project,expected_epoch)
            compiled=self._candidate(project,proposal,expected_epoch)
            with self.ws.connection() as conn:
                conn.execute('INSERT OR IGNORE INTO flow_v2_plans VALUES (?,?,?)',(project,compiled['plan_hash'],canonical(compiled)))
            same_approval=session['status']=='approved' and session['plan'] is not None and session['plan']['plan_hash']==compiled['plan_hash']
            session.update(status='approved' if same_approval else 'awaiting_confirmation' if compiled['status']=='ready_for_confirmation' else compiled['status'],
                plan=dict(plan_hash=compiled['plan_hash'],source_hash=compiled['source_hash'],compiler='v2'))
            self._save(session)
        return compiled

    def _current_plan(self,project):
        session=self.read(project)
        if session['plan'] is None:raise ValueError('current reviewed plan required')
        with self.ws.connection(readonly=True) as conn:
            row=conn.execute('SELECT document FROM flow_v2_plans WHERE project_id=? AND plan_hash=?',
                (project,session['plan']['plan_hash'])).fetchone()
        if row is None:raise ValueError('reviewed plan missing')
        plan=json.loads(row['document'])
        if seal({k:v for k,v in plan.items() if k!='plan_hash'})!=session['plan']['plan_hash']:
            raise ValueError('plan integrity failure')
        current=self._candidate(project,plan['proposal_id'],session['epoch'])
        if plan!=current:raise ValueError('plan, budget or execution code changed; new confirmation required')
        return session,plan

    def _approval_fields(self,project,plan):
        return dict(project_id=project,epoch=plan['epoch'],plan_hash=plan['plan_hash'],confirmed_by=self.owner,
            budget_hash=seal(plan['execution_budget']),model_calls_allowed=0,execution_started=False)

    def confirm_plan(self,project,plan_hash,*,expected_epoch):
        with self._write():
            self._session(project,expected_epoch)
            session,plan=self._current_plan(project)
            if plan_hash!=plan['plan_hash']:raise ValueError('plan hash mismatch')
            if plan['status']!='ready_for_confirmation':raise ValueError('plan not executable')
            with self.ws.connection() as conn:
                conn.execute('BEGIN IMMEDIATE')
                # Scope review is a separate writer; recheck under the DB lock.
                from .followup.candidate_scope import check_plan
                check_plan(self.ws.root,project,plan)
                row=conn.execute('SELECT document FROM flow_v2_approvals WHERE project_id=? AND plan_hash=?',
                    (project,plan_hash)).fetchone()
                if row:
                    approval=json.loads(row['document'])
                    if {k:v for k,v in approval.items() if k!='approval_id'}!=self._approval_fields(project,plan):
                        raise ValueError('approval integrity failure')
                else:
                    approval=dict(self._approval_fields(project,plan),approval_id=uuid.uuid4().hex)
                    conn.execute('INSERT INTO flow_v2_approvals VALUES (?,?,?,?)',
                        (approval['approval_id'],project,plan_hash,canonical(approval)))
            session['status']='approved';self._save(session)
        return approval

    def execution_contract(self,project,approval_id):
        session,plan=self._current_plan(project)
        with self.ws.connection(readonly=True) as conn:
            row=conn.execute('SELECT document FROM flow_v2_approvals WHERE project_id=? AND approval_id=?',
                (project,approval_id)).fetchone()
        if row is None:raise ValueError('explicit confirmation missing')
        approval=json.loads(row['document'])
        if approval.get('approval_id')!=approval_id or {k:v for k,v in approval.items() if k!='approval_id'}!=self._approval_fields(project,plan):
            raise ValueError('stale approval or integrity failure')
        return self._plan_contract(session,plan,approval_id)

    def _plan_contract(self,session,plan,approval_id):
        if plan['status']!='ready_for_confirmation':raise ValueError('plan not executable')
        source=self._source(plan['dataset_id'])
        contract=dict(entrypoint='app.research_lab.execution.execute',snapshot=str(self.ws._snapshot(source)),
            spec=plan['execution_spec'],root=str(self.ws.root/'runs'),timeout_seconds=plan['execution_budget']['seconds'],
            execution_budget=plan['execution_budget'],approval_id=approval_id,plan_hash=plan['plan_hash'],
            research_mode='retrospective',validation_status=plan['validation_status'],model_calls_allowed=0,execution_started=False)
        if 'method_admission' in plan or (plan['execution_spec'] or {}).get('method')=='registered_table_program_v1':
            contract['plan_binding']=execution.binding_for_plan(plan,approval_id)
        return contract

    def start(self,project,approval_id,*,chain_id=None,round_number=None,review_release=None):
        return self._start(project,approval_id,chain_id,round_number,scope_plan_hash=None,review_release=review_release)

    def _start(self,project,approval_id,chain_id,round_number,*,scope_plan_hash,review_release=None):
        from . import team_compute_authority as h3
        scoped=scope_plan_hash is not None
        # The existing local workspace lock spans validation through synchronous dispatch.
        with self._write():
            if not scoped:contract=self.execution_contract(project,approval_id)
            with self.ws.connection() as conn:
                conn.execute('BEGIN IMMEDIATE')
                from .project_closure import require_open
                require_open(conn,project)
                if scoped:
                    session,plan=self._current_plan(project)
                    grant=h3.require_grant(conn,project,approval_id,self.owner,self.ws.root)
                    if scope_plan_hash!=plan['plan_hash']:raise ValueError('stale requested plan')
                    contract=self._plan_contract(session,plan,approval_id)
                    expected_snapshot=self._source(plan['dataset_id']).sha256
                elif h3.has_grant(conn,project):
                    raise ValueError('topic requires scope authorization')
                from .followup.candidate_scope import check_plan,require_start_handoff,require_unattempted
                frozen=json.loads(conn.execute('SELECT document FROM flow_v2_plans WHERE project_id=? AND plan_hash=?',
                    (project,contract['plan_hash'])).fetchone()['document'])
                scope=check_plan(self.ws.root,project,frozen)
                from .chain_budget import require_binding,reserve_compute_in_transaction
                require_binding(conn,project,chain_id,round_number)
                if scope is not None:
                    require_start_handoff(conn,project,scope,chain_id,round_number)
                row=conn.execute('SELECT document FROM flow_v2_starts WHERE approval_id=?',(approval_id,)).fetchone()
                if row:
                    existing=json.loads(row['document'])
                    if existing.get('chain_id')!=chain_id or existing.get('round_number')!=round_number:
                        raise ValueError('start chain binding mismatch')
                    if scoped and (grant['consumed_plan']!=scope_plan_hash or existing.get('scope_grant')!=approval_id
                                   or existing['plan_hash']!=scope_plan_hash):
                        raise ValueError('scope consumption mismatch')
                    return existing
                if scoped:
                    h3.check_claim(self,conn,grant,session,plan,chain_id,round_number)
                if scope is not None:
                    require_unattempted(conn,project)
                if chain_id is not None:
                    reserve_compute_in_transaction(conn,chain_id,project,approval_id,round_number)
                record=dict(approval_id=approval_id,plan_hash=contract['plan_hash'],status='dispatching')
                if scoped:
                    h3.consume(conn,approval_id,scope_plan_hash)
                    record.update(scope_grant=approval_id,mode='isolated_local')
                if chain_id is not None:record.update(chain_id=chain_id,round_number=round_number)
                conn.execute('INSERT INTO flow_v2_starts VALUES (?,?)',(approval_id,canonical(record)))
            try:
                def bind_attempt(binding):
                    import re
                    if not re.fullmatch('[0-9a-f]{32}',binding['attempt_id']) or not re.fullmatch('[0-9a-f]{64}',binding['fingerprint']):
                        raise ValueError('invalid execution binding')
                    if set(binding['inputs'])!={'snapshot.parquet','resolved.json'} or not all(re.fullmatch('[0-9a-f]{64}',v) for v in binding['inputs'].values()):
                        raise ValueError('invalid execution input binding')
                    if scoped and binding['inputs']['snapshot.parquet'] != expected_snapshot:
                        raise ValueError('prepared snapshot differs from scoped source')
                    if chain_id is not None:
                        before_compute(self.ws.root,chain_id,project,round_number,approval_id=approval_id)
                    value={k:binding[k] for k in ['attempt_id','fingerprint','inputs']}
                    if 'attempt_binding' in record:raise ValueError('attempt already bound')
                    record['attempt_binding']=value
                    with self.ws.connection() as conn:
                        conn.execute('UPDATE flow_v2_starts SET document=? WHERE approval_id=?',(canonical(record),approval_id))
                from .chain_budget import check_binding
                check_binding(self.ws.root,project,chain_id,round_number)
                if scoped:
                    self._current_plan(project)
                if chain_id is not None:
                    from .chain_budget import before_compute
                    before_compute(self.ws.root,chain_id,project,round_number,approval_id=approval_id)
                receipt=execution.execute(contract['snapshot'],contract['spec'],contract['root'],
                    timeout_seconds=contract['timeout_seconds'],on_prepared=bind_attempt,
                    **({'plan_binding':contract['plan_binding']} if 'plan_binding' in contract else {}))
                if not isinstance(receipt,dict) or receipt.get('status') not in execution.TERMINAL:
                    raise ValueError('nonterminal execution receipt')
                if scoped and receipt['status']=='succeeded' and not record.get('attempt_binding'):
                    raise ValueError('scoped success requires a bound execution attempt')
                if record.get('attempt_binding') and {k:receipt.get(k) for k in ['attempt_id','fingerprint','inputs']}!=record['attempt_binding']:
                    raise ValueError('terminal receipt does not match bound attempt')
                record.update(status=receipt['status'],run_receipt=receipt)
            except Exception as error:
                record.update(status='failed',error_type=type(error).__name__)
            with self.ws.connection() as conn:
                if review_release is not None and not scoped and record['status']=='succeeded' and record.get('attempt_binding'):
                    release=dict(review_release,attempt=record['attempt_binding'])
                    record['result_review_release']=dict(document=release,digest=seal(release))
                terminal=('UPDATE flow_v2_starts SET document=? WHERE approval_id=?',(canonical(record),approval_id))
                conn.execute(*terminal)
                if record['status']=='succeeded' and record.get('attempt_binding'):
                    conn.execute('SAVEPOINT result_review_enqueue')
                    try:
                        result_review_handoff.enqueue(conn,project,record,enabled='result_review_release' in record)
                    except sqlite3.Error:
                        if conn.in_transaction:
                            conn.execute('ROLLBACK TO result_review_enqueue')
                        else:
                            # SQLite RAISE(ROLLBACK) also discards the terminal update.
                            conn.execute(*terminal)
                        logging.getLogger(__name__).exception('Result review enqueue failed')
                    else:
                        conn.execute('RELEASE result_review_enqueue')
        return record
