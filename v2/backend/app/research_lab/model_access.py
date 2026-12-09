"""Research-only grants, reservations and receipts. Live calls disabled by default."""
from decimal import Decimal, ROUND_CEILING
import json
import time
import uuid

from .planning import canonical, seal, UnderstandingCard
from .model_channel import PROMPT, messages, safe_http_status, send_once
from time import monotonic_ns
from .native_method_channel import NativeMethodProtocol

DEFAULT_MODEL_GRANT_TTL = 3600


class ReservationAlreadyClaimed(ValueError):
    """Another sender owns this receipt's external-send boundary."""


def packet_hash(packet):
    if not {'original_text','data_catalog'}.issubset(packet) or set(packet)-{'original_text','data_catalog','context'} or not isinstance(packet['original_text'],str):
        raise ValueError('packet fields outside allowlist')
    if 'context' in packet:
        context=packet['context']
        if not isinstance(context,dict) or set(context)!={'answers','previous_understanding'}:
            raise ValueError('packet context outside allowlist')
        if not isinstance(context['answers'],list) or any(not isinstance(x,str) for x in context['answers']):
            raise ValueError('packet answers must be text')
        if context['previous_understanding'] is not None:
            UnderstandingCard.model_validate(context['previous_understanding'])
    catalog = packet['data_catalog']
    if not isinstance(catalog,dict) or set(catalog)-{'fields','availability','units','coverage','limitations'}:
        raise ValueError('packet catalog outside allowlist')
    # This is a bound on text transport, not a permission to upload raw tables.
    if len(canonical(packet).encode()) > 32000: raise ValueError('packet too large')
    return seal(packet)


def estimate(route, packet, output, *, build_messages=messages):
    input_bound = len(canonical(build_messages(packet)).encode()) + 1024
    prices = [route.get('input_price'),route.get('output_price')]
    if any(v is None for v in prices):return input_bound+output,None
    rates = [Decimal(v) for v in prices]
    if any(not r.is_finite() or r<0 for r in rates): raise ValueError('invalid price quote')
    micros = int((input_bound*rates[0]+output*rates[1]).to_integral_value(rounding=ROUND_CEILING))
    return input_bound+output,micros


class UnderstandingProtocol:
    protocol_id='understanding_v1'
    purpose='understanding_card_only'
    packet_hash=staticmethod(packet_hash)
    messages=staticmethod(messages)

    @property
    def prompt(self):return PROMPT

    @staticmethod
    def parse_response(content, packet):
        card=UnderstandingCard.model_validate_json(content)
        if card.original_text!=packet['original_text']:raise ValueError('original text altered')
        return card.model_dump()

    @staticmethod
    def send(route,packet,output_tokens,*,before_send):
        return send_once(route,packet,output_tokens,before_send=before_send)


class ModelAccess:
    def __init__(self, workspace, route, *, live_enabled=False, guard=None, reservation_guard=None, reservation_writer=None, protocol=None,
                 chain_id=None, round_number=None):
        if route['model'] != 'deepseek-flash' or route['endpoint'].rstrip('/') != 'https://api.deepseek.com/v1':
            raise ValueError('unsupported route')
        self.workspace,self.route,self.live_enabled=workspace,dict(route),live_enabled
        self.guard=guard
        self.reservation_guard=reservation_guard
        self.reservation_writer=reservation_writer
        if (chain_id is None)!=(round_number is None):raise ValueError('chain and round must be bound together')
        self.chain_id,self.round_number=chain_id,round_number
        self.protocol=protocol if protocol is not None else UnderstandingProtocol()
        with workspace.connection() as conn:
            conn.executescript('''
                CREATE TABLE IF NOT EXISTS model_grants(grant_id TEXT PRIMARY KEY, document TEXT NOT NULL, revoked INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS model_receipts(grant_id TEXT NOT NULL, request_key TEXT NOT NULL,
                    token_charge INTEGER NOT NULL, cost_charge INTEGER NOT NULL, input_document TEXT NOT NULL,
                    result TEXT NOT NULL, PRIMARY KEY(grant_id,request_key));
            ''')

    def authorize(self, project_id, packet, *, approved_by, max_calls, max_tokens, max_cost_micros, output_tokens,
                  ttl_seconds=DEFAULT_MODEL_GRANT_TTL, live_authorized=False, external_allowed=False,
                  model_authorization_binding=None, review_version=None):
        from .chain_budget import TEAM_MODEL_PURPOSES, check_binding, project_status, require_model_grant_version
        from .team_model_authorization import PROTOCOL as MODEL_AUTHORIZATION_PROTOCOL, PURPOSE_PREFIX

        check_binding(self.workspace.root,project_id,self.chain_id,self.round_number)
        if (model_authorization_binding is None) != (review_version is None):
            raise ValueError('model authorization version and review must be bound together')
        precompute = self.protocol.purpose.startswith(PURPOSE_PREFIX)
        if model_authorization_binding is not None and not precompute:
            raise ValueError('typed model authorization purpose is limited to the precompute team')
        observation = output_tokens is None
        if observation and model_authorization_binding is None:
            chain = project_status(self.workspace.root,project_id)['chain']
            if (not chain or not chain.get('team_authorization') or chain['root_project']!=project_id
                    or not self.protocol.purpose.startswith(TEAM_MODEL_PURPOSES) or not live_authorized
                    or max_tokens is not None or max_cost_micros is not None or max_calls!=1):
                raise ValueError('observational ticket requires model-only team authorization')
        if not approved_by.strip(): raise ValueError('explicit confirmation required')
        if live_authorized and not external_allowed:raise ValueError('external permission required')
        positive = (max_calls,ttl_seconds) if observation else (max_calls,max_tokens,output_tokens,ttl_seconds)
        if any(type(x) is not int or x<=0 for x in positive) or ttl_seconds>86400:
            raise ValueError('invalid budget')
        if max_cost_micros is not None and (type(max_cost_micros) is not int or max_cost_micros<0): raise ValueError('invalid budget')
        if not observation and output_tokens>self.route['max_output']: raise ValueError('output budget exceeds channel')
        if live_authorized and not observation and output_tokens!=self.route['max_output']:
            raise ValueError('review the full model output budget')
        hashed=self.protocol.packet_hash(packet)
        tokens,cost=estimate(self.route,packet,output_tokens or 0,build_messages=self.protocol.messages)
        if (max_tokens is not None and tokens>max_tokens) or (max_cost_micros is not None and (cost is None or cost>max_cost_micros)):
            raise ValueError('budget insufficient or price unknown')
        grant=dict(grant_id=uuid.uuid4().hex,project_id=project_id,
            revision=self.workspace.read_project(project_id)['revision'],packet_hash=hashed,
            route_hash=seal(self.route),prompt_hash=seal(self.protocol.prompt),approved_by=approved_by,
            max_calls=max_calls,max_tokens=max_tokens,max_cost_micros=max_cost_micros,output_tokens=output_tokens,
            reserve_tokens=tokens,reserve_cost_micros=cost,expires_at=time.time()+ttl_seconds,
            mode='live' if live_authorized else 'simulation',external_allowed=external_allowed,
            protocol_id=self.protocol.protocol_id,purpose=self.protocol.purpose,price_status='configured_estimate_not_invoice')
        if self.chain_id is not None:
            grant.update(chain_id=self.chain_id,round_number=self.round_number)
        if model_authorization_binding is not None:
            grant.update(authorization_protocol=MODEL_AUTHORIZATION_PROTOCOL,
                         model_authorization_binding=model_authorization_binding, review_version=review_version,
                         model_destination=dict(model=self.route['model'], endpoint=self.route['endpoint'].rstrip('/')))
        with self.workspace.connection() as conn:
            if precompute:
                conn.execute('BEGIN IMMEDIATE')
                version = require_model_grant_version(conn, self.chain_id, grant, self.round_number)
                if version is not None:
                    grant['expires_at'] = min(grant['expires_at'], version['event']['expires_at'])
            conn.execute('INSERT INTO model_grants(grant_id,document) VALUES (?,?)',(grant['grant_id'],canonical(grant)))
        return grant['grant_id']

    def revoke(self, grant_id):
        with self.workspace.connection() as conn:
            if conn.execute('UPDATE model_grants SET revoked=1 WHERE grant_id=?',(grant_id,)).rowcount!=1:raise KeyError(grant_id)

    def ledger(self, grant_id):
        with self.workspace.connection(readonly=True) as conn:
            return [json.loads(r['result']) for r in conn.execute('SELECT result FROM model_receipts WHERE grant_id=? ORDER BY request_key',(grant_id,))]

    def _before_send(self, grant):
        from .chain_budget import before_send, check_binding
        check_binding(self.workspace.root,grant['project_id'],self.chain_id,self.round_number)
        if grant.get('chain_id')!=self.chain_id or grant.get('round_number')!=self.round_number:
            raise ValueError('chain grant binding mismatch')
        versioned = 'authorization_protocol' in grant
        if versioned and self.chain_id is None:
            raise ValueError('typed model authorization requires an original chain')
        if self.chain_id is not None and not versioned:
            before_send(self.workspace.root,self.chain_id,grant['project_id'],self.round_number,grant=grant)
        if self.guard is not None:self.guard(grant)
        if grant['purpose']!=self.protocol.purpose or seal(self.route)!=grant['route_hash'] or seal(self.protocol.prompt)!=grant['prompt_hash']:
            raise ValueError('route or prompt changed while queued')
        with self.workspace.connection(readonly=True) as conn:
            row=conn.execute('SELECT revoked FROM model_grants WHERE grant_id=?',(grant['grant_id'],)).fetchone()
            revision=conn.execute('SELECT revision FROM projects WHERE project_id=?',(grant['project_id'],)).fetchone()
            if row is None or row['revoked'] or time.time()>grant['expires_at'] or revision is None or revision['revision']!=grant['revision']:
                raise ValueError('authorization changed while queued')
        if versioned:
            # Team projection can take time. Check its permission again after
            # that work and immediately before the provider's network boundary.
            before_send(self.workspace.root,self.chain_id,grant['project_id'],self.round_number,grant=grant)

    def invoke(self, grant_id, packet, request_key, *, simulate=None):
        packet=json.loads(canonical(packet))
        if simulate is None and not self.live_enabled: raise ValueError('live disabled')
        payload=self.protocol.packet_hash(packet)
        mode='simulation' if simulate is not None else 'live'
        with self.workspace.connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            row=conn.execute('SELECT * FROM model_grants WHERE grant_id=?',(grant_id,)).fetchone()
            if row is None: raise ValueError('authorization missing')
            grant=json.loads(row['document'])
            from .chain_budget import require_binding
            require_binding(conn,grant['project_id'],self.chain_id,self.round_number)
            if grant.get('chain_id')!=self.chain_id or grant.get('round_number')!=self.round_number:
                raise ValueError('chain grant binding mismatch')
            if self.chain_id is None and 'authorization_protocol' in grant:
                raise ValueError('typed model authorization requires an original chain')
            if grant['purpose']!=self.protocol.purpose:raise ValueError('protocol mismatch')
            if self.reservation_guard is not None:
                self.reservation_guard(conn, grant)
            elif self.guard is not None:
                self.guard(grant)
            if grant['mode']!=mode:raise ValueError('grant mode mismatch')
            if payload!=grant['packet_hash']:raise ValueError('payload not approved')
            if seal(self.route)!=grant['route_hash'] or seal(self.protocol.prompt)!=grant['prompt_hash']:raise ValueError('route or prompt changed')
            existing=conn.execute('SELECT result FROM model_receipts WHERE grant_id=? AND request_key=?',(grant_id,request_key)).fetchone()
            if existing:
                old=json.loads(existing['result'])
                if old['mode']!=mode:raise ValueError('simulation/live receipt mismatch')
                return old
            if row['revoked']:raise ValueError('authorization revoked')
            if mode=='live' and grant['output_tokens'] not in (None,self.route['max_output']):
                raise ValueError('output limit changed; review a new budget before sending')
            if time.time()>grant['expires_at']:raise ValueError('authorization expired')
            current=conn.execute('SELECT revision FROM projects WHERE project_id=?',(grant['project_id'],)).fetchone()
            if current is None or current['revision']!=grant['revision']:raise ValueError('stale project revision')
            used=conn.execute('SELECT count(*) n,COALESCE(sum(token_charge),0) t,COALESCE(sum(cost_charge),0) c FROM model_receipts WHERE grant_id=?',(grant_id,)).fetchone()
            reserve_cost=grant['reserve_cost_micros'] or 0
            if (used['n']>=grant['max_calls'] or
                    (grant['max_tokens'] is not None and used['t']+grant['reserve_tokens']>grant['max_tokens']) or
                    (grant['max_cost_micros'] is not None and used['c']+reserve_cost>grant['max_cost_micros'])):
                raise ValueError('budget exhausted')
            result=dict(request_key=request_key,mode=mode,status='unknown',transport_phase='reserved',cost_micros=None,
                reserved_tokens=grant['reserve_tokens'],reserved_cost_micros=grant['reserve_cost_micros'],
                usage=None,price_status=grant['price_status'],http_status=None,elapsed_ms=None)
            if self.chain_id is not None:
                from .chain_budget import reserve_model
                reserve_model(conn,self.chain_id,grant,request_key,self.round_number)
            # Commit before dispatch. Crash/timeout cannot release or silently retry this reservation.
            conn.execute('INSERT INTO model_receipts VALUES (?,?,?,?,?,?)',
                (grant_id,request_key,grant['reserve_tokens'],reserve_cost,canonical(packet),canonical(result)))
            if self.reservation_writer is not None:
                self.reservation_writer(conn, grant)
        return self._send_reserved(grant,packet,request_key,result,simulate)

    def resume_owner_reservation(self, grant_id, packet, request_key):
        """Use an existing exact live owner reservation; never reserve a second call."""
        if not self.live_enabled or self.guard is None or self.chain_id is None or self.protocol.purpose!='precompute_team:owner_work':
            raise ValueError('guarded live owner transport required')
        packet=json.loads(canonical(packet))
        with self.workspace.connection(readonly=True) as db:
            row=db.execute("""SELECT g.document,g.revoked,r.input_document,r.result FROM model_grants g
                              JOIN model_receipts r USING(grant_id) WHERE grant_id=? AND request_key=?""",
                           (grant_id,request_key)).fetchone()
            if row is None or row[1]:raise ValueError('original active owner reservation required')
            grant,stored,result=map(json.loads,(row[0],row[2],row[3]))
            if (stored!=packet or grant['packet_hash']!=self.protocol.packet_hash(packet)
                    or grant['mode']!='live' or grant['purpose']!=self.protocol.purpose
                    or result['status']!='unknown' or result['transport_phase']!='reserved'
                    or any(result.get(k) is not None for k in ('http_status','elapsed_ms','content','request_id','usage'))):
                raise ValueError('only the exact never-authorized owner reservation can be claimed')
        self._before_send(grant)
        return self._send_reserved(grant,packet,request_key,result,None)

    def _send_reserved(self, grant, packet, request_key, result, simulate):
        grant_id=grant['grant_id']
        reserve_cost=grant['reserve_cost_micros'] or 0
        token_charge,cost_charge=grant['reserve_tokens'],reserve_cost
        started=None
        stored_result=canonical(result)

        def record_phase(phase):
            nonlocal stored_result
            result['transport_phase'] = phase
            encoded=canonical(result)
            with self.workspace.connection() as conn:
                updated = conn.execute('UPDATE model_receipts SET result=? WHERE grant_id=? AND request_key=? AND result=?',
                    (encoded, grant_id, request_key, stored_result))
                if updated.rowcount != 1:
                    raise ReservationAlreadyClaimed('model receipt already advanced')
            stored_result=encoded

        def before_transport():
            nonlocal started
            if started is not None:raise ValueError('transport already authorized')
            record_phase('pre_send_check')
            self._before_send(grant)
            # The sender may proceed after this callback returns. A failure
            # after this point must retain unknown transport status.
            record_phase('transport_authorized')
            started=monotonic_ns()
        try:
            if self.chain_id is not None and simulate is not None:
                from .chain_budget import before_send
                before_send(self.workspace.root,self.chain_id,grant['project_id'],self.round_number)
            if simulate is not None:
                record_phase('simulation_started')
                started=monotonic_ns()
            try:
                reply=simulate(self.route,packet,grant['output_tokens']) if simulate is not None else self.protocol.send(
                    self.route,packet,grant['output_tokens'],before_send=before_transport)
                record_phase('simulation_returned' if simulate is not None else 'provider_returned')
            except Exception as error:
                if started is not None:
                    result['http_status']=safe_http_status(getattr(error,'status_code',None))
                raise
            finally:
                if started is not None:
                    result['elapsed_ms']=(monotonic_ns()-started)//1_000_000
            result['http_status']=safe_http_status(reply.get('http_status'))
            result.update(model=reply.get('model'),request_id=reply.get('request_id'),content=reply.get('content'),
                          finish_reason=reply.get('finish_reason'),status='rejected')
            native_method = isinstance(self.protocol, NativeMethodProtocol)
            if native_method:
                result.update(provider_message=reply.get('provider_message'),tool_calls=reply.get('tool_calls'))
            usage=reply.get('usage')
            if isinstance(usage,dict) and all(type(usage.get(k)) is int and usage[k]>=0 for k in ('prompt_tokens','completion_tokens')):
                token_charge=usage['prompt_tokens']+usage['completion_tokens'];result['usage']=usage
                prices=[self.route.get('input_price'),self.route.get('output_price')]
                if all(v is not None for v in prices):
                    cost_charge=int((Decimal(prices[0])*usage['prompt_tokens']+Decimal(prices[1])*usage['completion_tokens']).to_integral_value(rounding=ROUND_CEILING))
                    result['cost_micros']=cost_charge
            if native_method:
                result.update(status='returned',understanding=self.protocol.parse_response(reply,packet))
            elif reply.get('finish_reason')=='stop' and isinstance(reply.get('content'),str):
                result.update(status='returned',understanding=self.protocol.parse_response(reply['content'],packet))
        except ReservationAlreadyClaimed:
            raise
        except Exception as error:
            # Never persist error messages/URLs: provider exceptions may echo credentials or input.
            result['error_type']=type(error).__name__
            if (simulate is None and started is None
                    and result['transport_phase'] != 'provider_returned'):
                result['transport_phase'] = 'local_pre_send_rejected'
        breach=grant['output_tokens'] is not None and (token_charge>grant['reserve_tokens'] or
                cost_charge>reserve_cost and grant['reserve_cost_micros'] is not None)
        result.update(budget_breach=bool(breach))
        with self.workspace.connection() as conn:
            written=conn.execute('UPDATE model_receipts SET token_charge=?,cost_charge=?,result=? WHERE grant_id=? AND request_key=? AND result=?',
                         (token_charge,cost_charge,canonical(result),grant_id,request_key,stored_result))
            if written.rowcount!=1:raise ReservationAlreadyClaimed('model receipt already advanced')
            if breach:conn.execute('UPDATE model_grants SET revoked=1 WHERE grant_id=?',(grant_id,))
            if self.chain_id is not None:
                from .chain_budget import settle
                settle(conn,self.chain_id,result)
        return result
