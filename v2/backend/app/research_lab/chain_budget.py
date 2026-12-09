"""Explicit research-chain limits. References existing receipts, never dispatches."""
import getpass
import json
import re
import time
import uuid
from typing import Literal

from pydantic import Field
from .dialogue import connection
from .planning import Contract, canonical, seal


class Limits(Contract):
    model_calls:int=Field(ge=0)
    tokens:int=Field(ge=0)
    cost_micros:int=Field(ge=0)
    compute_attempts:int=Field(ge=0)
    rounds:int=Field(ge=0)


class TeamObservationLimits(Contract):
    model_calls:None
    tokens:None
    cost_micros:None
    compute_attempts:int=Field(ge=0,strict=True)
    rounds:None


TEAM_OBSERVATION_LIMITS = dict(model_calls=None, tokens=None, cost_micros=None,
                               compute_attempts=0, rounds=None)
TEAM_MODEL_PURPOSES = ('precompute_team:', 'published_result_review_v1:')
RESEARCH_CONTINUATION_POLICY = 'research_continuation_v1'
TRIAL_DISPATCH_POLICY = RESEARCH_CONTINUATION_POLICY
SCOPED_TRIAL_DISPATCH_POLICIES = ('synthetic_trials_v2', 'synthetic_trials_v3', 'synthetic_trials_v4',
                                  'method_validation_v1', RESEARCH_CONTINUATION_POLICY)
TRIAL_DISPATCH_POLICIES = ('synthetic_trials_v1', *SCOPED_TRIAL_DISPATCH_POLICIES)


StopReason = Literal['user_stop','goal_answered','no_progress','data_missing','scope_changed',
                     'budget_exhausted','expired','unknown_consumption','budget_breach']
REASONS=set(StopReason.__args__)


def _binding(conn,project):
    row=conn.execute('SELECT owner,document FROM flow_sessions WHERE project_id=?',(project,)).fetchone()
    if row is None or row['owner']!=getpass.getuser():raise PermissionError('chain project ownership required')
    session=json.loads(row['document'])
    if session['dataset_id'] is None:
        return seal(dict(project_id=project, question=session['original_text'],
                         dataset_id=None, source=None))
    source=conn.execute('SELECT document FROM flow_sources WHERE dataset_id=?',(session['dataset_id'],)).fetchone()
    if source is None:raise ValueError('registered source required')
    return seal(dict(question=session['original_text'],dataset_id=session['dataset_id'],
                     source=json.loads(source['document'])))


def _document(conn,chain):
    row=conn.execute('SELECT document FROM research_chains WHERE chain_id=?',(chain,)).fetchone()
    if row is None:raise ValueError('chain missing')
    doc=json.loads(row['document'])
    if doc['owner']!=getpass.getuser():raise PermissionError('chain ownership required')
    return doc


def _usage(conn,chain):
    # Charges are authoritative in the original ledger; links have no copied fees.
    model=conn.execute("""SELECT count(*) n,COALESCE(sum(r.token_charge),0) t,
        COALESCE(sum(r.cost_charge),0) c FROM chain_model_links l JOIN model_receipts r
        ON l.grant_id=r.grant_id AND l.request_key=r.request_key WHERE l.chain_id=?""",(chain,)).fetchone()
    unknown=conn.execute("""SELECT r.result FROM chain_model_links l JOIN model_receipts r
        ON l.grant_id=r.grant_id AND l.request_key=r.request_key WHERE l.chain_id=?""",(chain,)).fetchall()
    return dict(model_calls=model['n'],tokens=model['t'],cost_micros=model['c'],
        compute_attempts=conn.execute('SELECT count(*) FROM chain_compute_links WHERE chain_id=?',(chain,)).fetchone()[0],
        compute_start_records=conn.execute("""SELECT count(*) FROM chain_compute_links l
            JOIN flow_v2_starts s ON l.approval_id=s.approval_id WHERE l.chain_id=?""",(chain,)).fetchone()[0],
        rounds=conn.execute("""SELECT count(DISTINCT round_number) FROM (
            SELECT round_number FROM chain_model_links WHERE chain_id=?
            UNION ALL SELECT round_number FROM chain_compute_links WHERE chain_id=?)""",(chain,chain)).fetchone()[0],
        unknown=any(r.get('status')=='unknown' or r.get('usage') is None or r.get('cost_micros') is None
                    for row in unknown for r in [json.loads(row['result'])]))


def _stop(conn,doc,reason,detail):
    doc.update(state='stopped',reason=reason)
    event = dict(action='stop',reason=reason,detail=detail,at=time.time(),operator=getpass.getuser())
    if reason == 'user_stop':
        row = conn.execute('SELECT document FROM flow_sessions WHERE project_id=?', (doc['root_project'],)).fetchone()
        session = json.loads(row[0])
        from .intent_alignment import _validate
        current = [fact for fact in session.get('intent_confirmations', []) if fact['epoch'] == session['epoch']]
        for fact in current:
            _validate(fact)
        event['intent_binding'] = current[-1]['binding'] if current else None
    doc['history'].append(event)
    conn.execute('UPDATE research_chains SET document=? WHERE chain_id=?',(canonical(doc),doc['chain_id']))


def _model_records(conn,chain):
    rows=conn.execute("""SELECT l.grant_id,l.request_key,l.project_id,r.token_charge,r.cost_charge,r.result,
        json_extract(g.document,'$.purpose') AS purpose
        FROM chain_model_links l JOIN model_receipts r USING(grant_id,request_key)
        JOIN model_grants g USING(grant_id)
        WHERE l.chain_id=?""",(chain,))
    return {(r['grant_id'],r['request_key'],seal(result)):(r,result)
            for r in rows for result in [json.loads(r['result'])]}


def _model_blocked(conn,doc,used):
    if doc.get('team_authorization'):
        # The role transport keeps each attempt bound to its own durable ticket.
        return False
    recovery=doc.get('unknown_recovery')
    allow_missing=doc.get('allow_unmetered_receipt',False)
    if recovery is None and not allow_missing and not used['unknown']:return False
    records=_model_records(conn,doc['chain_id'])
    failures=set()
    if recovery is not None:
        failures.add(tuple(recovery['failed_receipt']))
        if tuple(recovery['successful_receipt']) not in records:return True
    if 'method_402_recovery' in doc:failures.add(tuple(doc['method_402_recovery']['receipt']))
    for failed in failures:
        if failed not in records:return True
        row,result=records[failed]
        if (row['token_charge'],row['cost_charge'])!=(result['reserved_tokens'],result['reserved_cost_micros']):return True
    for key,(row,r) in records.items():
        if key in failures:continue
        team = (row['purpose'] or '').startswith(('precompute_team:', 'published_result_review_v1:'))
        if (team and not r.get('budget_breach') and
                r['status']=='unknown' and (row['token_charge'],row['cost_charge']) ==
                (r['reserved_tokens'],r['reserved_cost_micros'])):
            # Reservations already charge the bounded chain. A team ticket's
            # in-flight/unknown state belongs to that ticket; its exact send
            # guard prevents replay without vetoing independent permitted work.
            continue
        if r['status']!='returned' or r.get('budget_breach'):return True
        if r.get('usage') is None and (not (allow_missing or team) or row['token_charge']!=r['reserved_tokens']):return True
        if r.get('cost_micros') is None and (not (allow_missing or team) or row['cost_charge']!=r['reserved_cost_micros']):return True
    return False


def _resume_blockers(conn,doc,used):
    blockers=[]
    if doc['state']!='stopped':blockers.append('not_stopped')
    if time.time()>=doc['expires_at']:blockers.append('expired')
    if used['unknown'] and _model_blocked(conn,doc,used):blockers.append('unknown_consumption')
    strong={'goal_answered','no_progress','budget_breach','scope_changed','budget_exhausted','expired'}
    if doc['reason'] in strong or any(h.get('reason') in strong for h in doc['history']):
        blockers.append('new_review_required')
    if any(r['binding']!=_binding(conn,r['project_id']) for r in conn.execute(
            'SELECT project_id,binding FROM chain_members WHERE chain_id=?',(doc['chain_id'],))):
        blockers.append('scope_changed')
    if not doc.get('team_authorization') and any(
            used[k]>=doc['limits'][k] for k in ('model_calls','tokens','cost_micros','compute_attempts')
            if (doc['limits'][k] or 0)>0):blockers.append('budget_exhausted')
    return blockers


def project_status(root,project):
    """GET projection; never instantiate ResearchChain or initialize tables."""
    with connection(root) as conn:
        scope_hash=_binding(conn,project)
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='chain_members'").fetchone():
            return dict(chain=None,scope_hash=scope_hash)
        member=conn.execute('SELECT chain_id FROM chain_members WHERE project_id=?',(project,)).fetchone()
        if member is None:
            inherited=_inherited_chain(conn,project)
            return dict(chain=None,scope_hash=scope_hash,membership_required=inherited is not None,parent_chain_id=inherited)
        doc=_document(conn,member['chain_id']);used=_usage(conn,doc['chain_id'])
        review=None
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='chain_member_reviews'").fetchone():
            row=conn.execute('SELECT document FROM chain_member_reviews WHERE project_id=?',(project,)).fetchone()
            if row:review=json.loads(row['document'])
        effective='expired' if doc['state']=='active' and time.time()>=doc['expires_at'] else doc['state']
        return dict(scope_hash=scope_hash,membership_review=review,chain=dict(doc,usage=used,state_hash=seal(doc),
            effective_state=effective,resume_blockers=_resume_blockers(conn,doc,used),
            external_allowed=False,authorized_to_execute=False,
            dispatch_integration='explicit_binding_required'))


def plan_binding(root,project):
    with connection(root) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='chain_members'").fetchone():return None
        member=conn.execute('SELECT chain_id,binding FROM chain_members WHERE project_id=?',(project,)).fetchone()
        if member is None:return None
        doc=_document(conn,member['chain_id'])
        return dict(chain_id=doc['chain_id'],limits_hash=seal(doc['limits']),
                    expires_at=doc['expires_at'],mode=doc['mode'],member_binding=member['binding'])


def _join_preview(conn,chain,project):
    doc=_document(conn,chain)
    if doc['state']!='active' or time.time()>=doc['expires_at']:raise ValueError('active parent chain required')
    row=conn.execute('SELECT owner,document FROM next_plan_candidates WHERE project_id=?',(project,)).fetchone()
    if row is None or row['owner']!=doc['owner']:raise ValueError('owned candidate required')
    record=json.loads(row['document']);candidate=record['candidate']
    if candidate['candidate_hash']!=seal({k:v for k,v in candidate.items() if k!='candidate_hash'}):
        raise ValueError('candidate integrity failure')
    parent=candidate['parent']['project_id']
    member=conn.execute('SELECT binding FROM chain_members WHERE chain_id=? AND project_id=?',(chain,parent)).fetchone()
    if member is None or member['binding']!=_binding(conn,parent):
        raise ValueError('current direct parent membership required')
    scope=_binding(conn,project)
    session=json.loads(conn.execute('SELECT document FROM flow_sessions WHERE project_id=?',(project,)).fetchone()[0])
    source=json.loads(conn.execute('SELECT document FROM flow_sources WHERE dataset_id=?',(session['dataset_id'],)).fetchone()[0])
    if (session['dataset_id']!=record['dataset_id'] or seal(source)!=record['source_hash']
            or session['original_text']!=candidate['question'] or not source['research_allowed']):
        raise ValueError('candidate registration or source changed')
    used=_usage(conn,chain)
    if used['unknown'] and _model_blocked(conn,doc,used):raise ValueError('unknown chain consumption must be resolved first')
    preview=dict(chain_id=chain,project_id=project,parent_project_id=parent,
        candidate_hash=candidate['candidate_hash'],registration_hash=seal(record),scope_hash=scope,
        session_hash=seal({k:session[k] for k in ('epoch','answers','proposal_id','plan','status')}),
        chain_state_hash=seal(doc),limits=doc['limits'],usage=used,expires_at=doc['expires_at'],
        mode=doc['mode'],dataset_id=record['dataset_id'],source_hash=record['source_hash'],
        question=candidate['question'],requires_new_plan_confirmation=True,
        external_allowed=False,authorized_to_execute=False)
    return dict(preview,preview_hash=seal(preview))


def candidate_join_preview(root,chain,project):
    with connection(root) as conn:return _join_preview(conn,chain,project)


def _gate(conn,doc,project,round_number):
    if doc['state']!='active':return doc['reason']
    if time.time()>=doc['expires_at']:return 'expired'
    return _member_gate(conn,doc,project,round_number)


def _member_gate(conn,doc,project,round_number):
    member=conn.execute('SELECT binding FROM chain_members WHERE chain_id=? AND project_id=?',
                        (doc['chain_id'],project)).fetchone()
    if member is None or member['binding']!=_binding(conn,project):return 'scope_changed'
    rounds=doc['limits']['rounds']
    if type(round_number) is not int or round_number<1 or (rounds is not None and round_number>rounds):
        return 'budget_exhausted'
    return None


def require_binding(conn,project,chain,round_number):
    table=conn.execute("SELECT 1 FROM sqlite_master WHERE name='chain_members'").fetchone()
    member=conn.execute('SELECT chain_id FROM chain_members WHERE project_id=?',(project,)).fetchone() if table else None
    if member is None:
        if table and _inherited_chain(conn,project):
            raise ValueError('candidate must explicitly join its parent research chain')
        if chain is not None or round_number is not None:raise ValueError('project is not a chain member')
    elif member['chain_id']!=chain or type(round_number) is not int:
        raise ValueError('binding mismatch: explicit project chain and round required')


def _inherited_chain(conn,project):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='next_plan_candidates'").fetchone():return None
    seen=set()
    while project not in seen:
        seen.add(project)
        row=conn.execute('SELECT document FROM next_plan_candidates WHERE project_id=?',(project,)).fetchone()
        if row is None:return None
        project=json.loads(row['document'])['candidate']['parent']['project_id']
        member=conn.execute('SELECT chain_id FROM chain_members WHERE project_id=?',(project,)).fetchone()
        if member:return member['chain_id']
    raise ValueError('candidate lineage cycle')


def check_binding(root,project,chain,round_number):
    with connection(root) as conn:require_binding(conn,project,chain,round_number)


def _require_team_compute_approval(conn, project, approval_id):
    row = conn.execute('SELECT document FROM flow_v2_approvals WHERE project_id=? AND approval_id=?',
                       (project, approval_id)).fetchone()
    session_row = conn.execute('SELECT owner,document FROM flow_sessions WHERE project_id=?', (project,)).fetchone()
    if row is None or session_row is None:
        raise ValueError('current user-approved compute plan required')
    approval = json.loads(row['document'])
    session = json.loads(session_row['document'])
    plan_row = conn.execute('SELECT document FROM flow_v2_plans WHERE project_id=? AND plan_hash=?',
                            (project, approval.get('plan_hash'))).fetchone()
    if plan_row is None:
        raise ValueError('approved compute plan missing')
    plan = json.loads(plan_row['document'])
    expected = dict(approval_id=approval_id, project_id=project, epoch=plan['epoch'], plan_hash=plan['plan_hash'],
                    confirmed_by=session_row['owner'], budget_hash=seal(plan['execution_budget']),
                    model_calls_allowed=0, execution_started=False)
    if (approval != expected or seal({key:value for key,value in plan.items() if key != 'plan_hash'}) != plan['plan_hash']
            or session['epoch'] != plan['epoch'] or (session.get('plan') or {}).get('plan_hash') != plan['plan_hash']
            or plan['project_id'] != project or plan['status'] != 'ready_for_confirmation'):
        raise ValueError('compute approval changed or no longer current')
    source_row = conn.execute('SELECT document FROM flow_sources WHERE dataset_id=?', (plan['dataset_id'],)).fetchone()
    facts_row = conn.execute('SELECT source_hash,document FROM flow_v2_facts WHERE dataset_id=?', (plan['dataset_id'],)).fetchone()
    if source_row is None or facts_row is None:
        raise ValueError('approved compute source missing')
    source = json.loads(source_row['document'])
    if (source.get('research_allowed') is not True or seal(source) != plan['source_hash']
            or facts_row['source_hash'] != plan['source_hash']
            or seal(json.loads(facts_row['document'])) != plan['capability_ref']):
        raise ValueError('approved compute source permission or facts changed')


def reserve_compute_in_transaction(conn,chain,project,approval_id,round_number):
    """Original plan validation precedes this; reservation and start row share a transaction."""
    require_binding(conn,project,chain,round_number)
    doc=_document(conn,chain)
    if doc.get('team_authorization'):
        _require_team_compute_approval(conn, project, approval_id)
    reason=_gate(conn,doc,project,round_number)
    used=_usage(conn,chain)
    if not reason and ('unknown_recovery' in doc or used['unknown'] and _model_blocked(conn,doc,used)):reason='unknown_consumption'
    prior=conn.execute('SELECT * FROM chain_compute_links WHERE approval_id=?',(approval_id,)).fetchone()
    if prior and (prior['chain_id']!=chain or prior['project_id']!=project or prior['round_number']!=round_number):
        raise ValueError('compute reservation binding mismatch')
    if not reason and not prior and not doc.get('team_authorization') and _usage(conn,chain)['compute_attempts']+1>doc['limits']['compute_attempts']:
        reason='budget_exhausted'
    if reason:
        if doc['state']=='active':_stop(conn,doc,reason,'compute reservation refused')
        conn.commit()
        raise ValueError('research chain stopped: '+reason)
    if not prior:
        conn.execute('INSERT INTO chain_compute_links VALUES (?,?,?,?)',(chain,approval_id,project,round_number))


def require_model_grant_version(conn, chain, grant, round_number, *, current=True):
    """Validate typed team permission without changing an original chain or grant."""
    from . import team_model_authorization as authorization

    fields = {'authorization_protocol', 'model_authorization_binding', 'review_version', 'model_destination'}
    present = fields & grant.keys()
    purpose = grant.get('purpose') or ''
    if not present:
        if (current and chain is not None and purpose.startswith(authorization.PURPOSE_PREFIX)
                and authorization._records(conn, chain, 'consent')):
            raise ValueError('current model authorization version required for the precompute team')
        return None
    if (present != fields or grant['authorization_protocol'] != authorization.PROTOCOL
            or not purpose.startswith(authorization.PURPOSE_PREFIX)):
        raise ValueError('typed model authorization purpose or version mismatch')
    if (grant.get('chain_id') != chain or grant.get('round_number') != round_number
            or grant.get('mode') != 'live' or grant.get('external_allowed') is not True
            or type(grant.get('max_calls')) is not int or grant['max_calls'] != 1
            or any(field not in grant or grant[field] is not None
                   for field in ('max_tokens', 'max_cost_micros', 'output_tokens'))):
        raise ValueError('typed model authorization requires a single bound live model ticket')
    version = authorization.require_model_version(conn, chain, grant['project_id'], grant['review_version'],
        round_number, grant['model_authorization_binding'], purpose=purpose, route=grant['model_destination'], current=current)
    if grant.get('approved_by') != version['event']['scope']['owner']:
        raise ValueError('typed model authorization requires the original owner')
    if not current:
        _validate_model_grant_expiry(grant, version)
    return version


def _validate_model_grant_expiry(grant, version):
    if grant['expires_at'] > version['event']['expires_at']:
        raise ValueError('model grant cannot outlive its version')


def model_capacity_reason(conn, chain, grant, round_number):
    """Read-only admission check; the transactional reservation is still authoritative."""
    doc = _document(conn, chain)
    if grant['mode'] != doc['mode']:
        raise ValueError('chain mode mismatch')
    version = require_model_grant_version(conn, chain, grant, round_number)
    if version is not None:
        _validate_model_grant_expiry(grant, version)
        return None
    reason = _gate(conn, doc, grant['project_id'], round_number)
    if doc.get('team_authorization'):
        if (grant['project_id'] != doc['root_project'] or
                not (grant.get('purpose') or '').startswith(TEAM_MODEL_PURPOSES)):
            return 'scope_changed'
        return reason
    used = _usage(conn, chain)
    if not reason and 'method_402_recovery' in doc:
        expected = {4:'section49_p4:method',5:'section49_p4:summary'}.get(used['model_calls'])
        if grant.get('purpose') != expected:
            raise ValueError('not the authorized continuation stage')
    limits = doc['limits']
    blocked = _model_blocked(conn, doc, used)
    if not reason and (blocked or used['model_calls']+1 > limits['model_calls']
            or used['tokens']+grant['reserve_tokens'] > limits['tokens']
            or grant['reserve_cost_micros'] is None
            or used['cost_micros']+grant['reserve_cost_micros'] > limits['cost_micros']):
        return 'unknown_consumption' if blocked else 'budget_exhausted'
    return reason


def reserve_model(conn,chain,grant,request_key,round_number):
    """Called inside ModelAccess's BEGIN IMMEDIATE, before its receipt insertion."""
    doc=_document(conn,chain)
    if grant['mode']!=doc['mode']:raise ValueError('chain mode mismatch')
    if 'unknown_recovery' in doc and grant['project_id']!=doc['root_project']:
        raise ValueError('recovery is limited to the original project')
    reason=model_capacity_reason(conn,chain,grant,round_number)
    if reason:
        if doc['state']=='active':_stop(conn,doc,reason,'model reservation refused')
        conn.commit()  # Persist the stop, with no new receipt or link.
        raise ValueError('research chain stopped: '+reason)
    conn.execute('INSERT INTO chain_model_links VALUES (?,?,?,?,?)',
                 (chain,grant['grant_id'],request_key,grant['project_id'],round_number))


def before_send(root,chain,project,round_number,*,grant=None):
    with connection(root) as conn:
        if grant is not None:
            if grant['project_id'] != project:
                raise ValueError('model grant project changed')
            version = require_model_grant_version(conn, chain, grant, round_number)
            if version is not None:
                _validate_model_grant_expiry(grant, version)
                return
        doc=_document(conn,chain)
        if _gate(conn,doc,project,round_number):raise ValueError('chain no longer permits dispatch')


def before_compute(root,chain,project,round_number,*,approval_id=None):
    with connection(root) as conn:
        doc=_document(conn,chain)
        used=_usage(conn,chain)
        if (doc['mode']!='live' or 'unknown_recovery' in doc or _gate(conn,doc,project,round_number)
                or (used['unknown'] and _model_blocked(conn,doc,used))):
            raise ValueError('chain no longer permits compute dispatch')
        if doc.get('team_authorization'):
            _require_team_compute_approval(conn, project, approval_id)
        if doc.get('team_authorization') and not conn.execute('''
            SELECT 1 FROM chain_compute_links l JOIN flow_v2_starts s USING(approval_id)
            JOIN flow_v2_approvals a USING(approval_id)
            WHERE l.approval_id=? AND l.chain_id=? AND l.project_id=? AND l.round_number=?
              AND a.project_id=l.project_id AND json_extract(s.document,'$.status')='dispatching'
              AND json_extract(s.document,'$.plan_hash')=a.plan_hash''',
            (approval_id,chain,project,round_number)).fetchone():
            raise ValueError('bound explicitly started compute approval required')


def settle(conn,chain,result):
    doc=_document(conn,chain)
    if doc.get('team_authorization'):
        return
    used=_usage(conn,chain)
    if result.get('budget_breach') or any(used[k]>doc['limits'][k] for k in ('model_calls','tokens','cost_micros')):
        _stop(conn,doc,'budget_breach','original ledger exceeds reservation or chain limit')
    elif _model_blocked(conn,doc,used):
        _stop(conn,doc,'unknown_consumption','retain original reservation; no automatic retry')


class ResearchChain:
    def __init__(self,workspace):
        self.ws=workspace
        with workspace.connection() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS research_chains(chain_id TEXT PRIMARY KEY,document TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS chain_members(chain_id TEXT NOT NULL,project_id TEXT NOT NULL,binding TEXT NOT NULL,
                    PRIMARY KEY(chain_id,project_id),UNIQUE(project_id));
                CREATE TABLE IF NOT EXISTS chain_model_links(chain_id TEXT NOT NULL,grant_id TEXT NOT NULL,
                    request_key TEXT NOT NULL,project_id TEXT NOT NULL,round_number INTEGER NOT NULL,
                    PRIMARY KEY(grant_id,request_key));
                CREATE TABLE IF NOT EXISTS chain_compute_links(chain_id TEXT NOT NULL,approval_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,round_number INTEGER NOT NULL);
            """)

    def create(self,project,limits,*,confirmed_by,ttl_seconds,mode,expected_binding=None,
               allow_unmetered_receipt=False,team_authorization=None,role_design=False,
               owner_model_request=None,model_route=None):
        if team_authorization is None:
            limits=Limits.model_validate(limits).model_dump()
        else:
            if (not isinstance(team_authorization,str) or not re.fullmatch(r'[a-f0-9]{64}',team_authorization)
                    or mode!='live'):
                raise ValueError('bound live team authorization required')
            limits=TeamObservationLimits.model_validate(limits).model_dump()
        if mode not in ('simulation','live') or confirmed_by!=getpass.getuser() or type(ttl_seconds) is not int or not 0<ttl_seconds<=86400:
            raise ValueError('explicit bounded chain confirmation required')
        if type(allow_unmetered_receipt) is not bool or (allow_unmetered_receipt and limits['compute_attempts']):
            raise ValueError('unmetered receipt policy is limited to model-only chains')
        chain=uuid.uuid4().hex
        with self.ws.connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            binding=_binding(conn,project)
            if _inherited_chain(conn,project):
                raise ValueError('candidate must join parent chain, not create fresh limits')
            if expected_binding is not None and binding!=expected_binding:
                raise ValueError('chain scope changed')
            doc=dict(chain_id=chain,root_project=project,owner=confirmed_by,limits=limits,mode=mode,
                expires_at=time.time()+ttl_seconds,state='active',reason=None,history=[])
            if allow_unmetered_receipt:
                doc['allow_unmetered_receipt']=True
            if team_authorization is not None:
                doc['team_authorization']=team_authorization
                if role_design:
                    from .prototype import supported_operations

                    doc['role_design']=True
                    doc['dispatch_policy']=TRIAL_DISPATCH_POLICY
                    doc['synthetic_tools'] = [dict(operation=name, version=version)
                                              for name, version in sorted(supported_operations())]
            conn.execute('INSERT INTO research_chains VALUES (?,?)',(chain,canonical(doc)))
            conn.execute('INSERT INTO chain_members VALUES (?,?,?)',(chain,project,binding))
            if owner_model_request is not None:
                from .team_model_authorization import record_owner_consent

                record_owner_consent(conn, chain, project, request=owner_model_request, route=model_route)
        return chain

    def attach_candidate(self,chain,project,*,expected_candidate_hash,expected_preview_hash,confirmed_by):
        with self.ws.connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            doc=_document(conn,chain)
            if confirmed_by!=doc['owner']:raise PermissionError('explicit local membership confirmation required')
            member=conn.execute('SELECT * FROM chain_members WHERE project_id=?',(project,)).fetchone()
            if member:
                table=conn.execute("SELECT 1 FROM sqlite_master WHERE name='chain_member_reviews'").fetchone()
                prior=conn.execute('SELECT document FROM chain_member_reviews WHERE project_id=?',(project,)).fetchone() if table else None
                review=json.loads(prior['document']) if prior else None
                if (review is None or member['chain_id']!=chain or review['preview']['preview_hash']!=expected_preview_hash
                        or review['preview']['candidate_hash']!=expected_candidate_hash or member['binding']!=_binding(conn,project)):
                    raise ValueError('existing membership differs from reviewed request')
                return review
            preview=_join_preview(conn,chain,project)
            if preview['candidate_hash']!=expected_candidate_hash or preview['preview_hash']!=expected_preview_hash:
                raise ValueError('membership preview changed')
            review=dict(preview=preview,confirmed_by=confirmed_by,confirmed_at=time.time(),
                        approved=False,execution_started=False)
            conn.execute("""CREATE TABLE IF NOT EXISTS chain_member_reviews (
                project_id TEXT PRIMARY KEY,document TEXT NOT NULL)""")
            conn.execute('INSERT INTO chain_members VALUES (?,?,?)',(chain,project,preview['scope_hash']))
            conn.execute('INSERT INTO chain_member_reviews VALUES (?,?)',(project,canonical(review)))
            return review

    def reserve_compute(self,flow,chain,project,approval_id,round_number):
        # Validate the original current plan/approval, but never call start/execute.
        if flow.ws.root!=self.ws.root:raise ValueError('workspace mismatch')
        with flow._write():
            flow.execution_contract(project,approval_id)
            with self.ws.connection() as conn:
                conn.execute('BEGIN IMMEDIATE')
                reserve_compute_in_transaction(conn,chain,project,approval_id,round_number)
        return dict(reserved=True,execution_started=False)

    def read(self,chain):
        with self.ws.connection(readonly=True) as conn:
            doc=_document(conn,chain)
            effective='expired' if doc['state']=='active' and time.time()>=doc['expires_at'] else doc['state']
            return dict(doc,usage=_usage(conn,chain),state_hash=seal(doc),effective_state=effective,external_allowed=False,
                        authorized_to_execute=False)

    def stop(self,chain,reason,detail,*,expected_state_hash=None):
        if reason not in REASONS or not isinstance(detail,str) or not detail.strip():
            raise ValueError('explicit stop reason required')
        with self.ws.connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            doc=_document(conn,chain)
            if expected_state_hash is not None and seal(doc)!=expected_state_hash:
                raise ValueError('chain state changed')
            if doc['state']=='stopped':
                if doc['reason']!=reason:raise ValueError('cannot relabel a persisted stop')
                return
            _stop(conn,doc,reason,detail)

    def recover_unknown_once(self,chain,*,expected_state_hash,failed_receipt,successful_receipt,confirmed_by,
                             allow_unmetered_receipt=False):
        """Receipt refs are (grant_id, request_key, seal(original result)). No grant or dispatch."""
        with self.ws.connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            doc=_document(conn,chain)
            if confirmed_by!=doc['owner']:raise PermissionError('explicit local recovery confirmation required')
            if type(allow_unmetered_receipt) is not bool or (allow_unmetered_receipt and doc['limits']['compute_attempts']):
                raise ValueError('unmetered receipt policy is limited to model-only chains')
            if (seal(doc)!=expected_state_hash or 'unknown_recovery' in doc or doc['state']!='stopped'
                or doc['reason']!='unknown_consumption' or doc['limits']['model_calls']!=4
                or any(h.get('reason') not in (None,'unknown_consumption','user_stop','data_missing') for h in doc['history'])):
                raise ValueError('chain not eligible for one-time recovery')
            records=_model_records(conn,chain)
            refs=(failed_receipt,successful_receipt)
            if (any(not isinstance(ref,(tuple,list)) or len(ref)!=3 or not all(isinstance(v,str) for v in ref)
                    for ref in refs) or len(records)!=2 or set(records)!={tuple(ref) for ref in refs}):
                raise ValueError('original receipt bindings required')
            row,failed=records[tuple(failed_receipt)]
            success=records[tuple(successful_receipt)][1]
            if (failed['status']!='unknown' or not failed.get('error_type') or failed.get('usage') is not None
                or failed.get('cost_micros') is not None or failed.get('reserved_cost_micros') is None
                or any(r.get('budget_breach') or rec['project_id']!=doc['root_project'] for rec,r in records.values())
                or (row['token_charge'],row['cost_charge'])!=(failed['reserved_tokens'],failed['reserved_cost_micros'])
                or success['status']!='returned' or success.get('usage') is None or success.get('cost_micros') is None):
                raise ValueError('settled failure and successful receipt required')
            used=_usage(conn,chain)
            if (used['compute_attempts'] or any(used[k]>=doc['limits'][k] for k in ('tokens','cost_micros'))
                or any(r['binding']!=_binding(conn,r['project_id']) for r in conn.execute(
                    'SELECT project_id,binding FROM chain_members WHERE chain_id=?',(chain,)))):
                raise ValueError('scope or remaining budget prevents recovery')
            now=time.time()
            doc['unknown_recovery']=dict(expected_state_hash=expected_state_hash,failed_receipt=list(failed_receipt),
                successful_receipt=list(successful_receipt))
            doc['history'].append(dict(action='recover_unknown_once',at=now,operator=confirmed_by,
                previous_expiry=doc['expires_at'],previous_call_limit=4))
            doc['limits']['model_calls']=5
            if allow_unmetered_receipt:
                doc['allow_unmetered_receipt']=True
            doc.update(state='active',reason=None,expires_at=now+3600)
            conn.execute('UPDATE research_chains SET document=? WHERE chain_id=?',(canonical(doc),chain))
            return seal(doc)

    def resume(self,chain,*,expected_state_hash,confirmed_by,resolution):
        with self.ws.connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            doc=_document(conn,chain)
            used=_usage(conn,chain)
            if (confirmed_by!=doc['owner'] or seal(doc)!=expected_state_hash or doc['state']!='stopped'
                or not isinstance(resolution,str) or not resolution.strip()
                or _resume_blockers(conn,doc,used)):
                raise ValueError('chain cannot resume without new review or reconciliation')
            doc.update(state='active',reason=None)
            doc['history'].append(dict(action='resume',resolution=resolution,operator=confirmed_by,at=time.time()))
            conn.execute('UPDATE research_chains SET document=? WHERE chain_id=?',(canonical(doc),chain))
