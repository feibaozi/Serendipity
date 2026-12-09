"""Single-packet grants with explicit optional research-chain binding."""
import json
import sqlite3
import time
import uuid

from ..model_access import ModelAccess
from ..model_channel import send_once
from . import proposals


class _Protocol:
    protocol_id = purpose = 'followup_proposal_only_v1'
    prompt = protocol_id

    @staticmethod
    def packet_hash(packet):
        return proposals.seal(packet)

    @staticmethod
    def messages(packet):
        return packet['messages']

    @staticmethod
    def parse_response(content, packet):
        return proposals.Reply.model_validate_json(content).model_dump()

    @staticmethod
    def send(route, packet, output_tokens, *, before_send):
        return send_once(route, packet, output_tokens, before_send=before_send,
                         build_messages=_Protocol.messages)


class FixedProposalDispatch:
    def __init__(self, workspace, project, approval_id, *, chain_id=None, round_number=None):
        self.workspace, self.project, self.approval_id = workspace, project, approval_id
        self.access = ModelAccess(workspace, proposals.configured_route(), protocol=_Protocol(),
                                  guard=self._guard,chain_id=chain_id,round_number=round_number)
        # ModelAccess reservations are unique per grant. Prevent a second grant
        # from opening another reservation for the very same reviewed packet.
        with workspace.connection() as conn:
            conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_fixture_proposal_grant
                ON model_grants(json_extract(document,'$.packet_hash'))
                WHERE json_extract(document,'$.protocol_id')='followup_proposal_only_v1'
                  AND json_extract(document,'$.mode')='simulation'""")

    def _current(self):
        request = proposals.preview(self.workspace.root, self.project, self.approval_id)
        if request['route_hash'] != proposals.seal(self.access.route):
            raise ValueError('route changed')
        return request

    def _guard(self, grant):
        if (grant['project_id'] != self.project or grant['mode'] != 'simulation'
                or grant['external_allowed'] or grant['packet_hash'] != proposals.seal(self._current())):
            raise ValueError('proposal grant no longer matches preview')

    def authorize(self, reviewed_hash, operator, *, ttl_seconds=600):
        request = self._current()
        if request['request_hash'] != reviewed_hash:
            raise ValueError('preview changed')
        try:
            return self.access.authorize(self.project, request, approved_by=operator, max_calls=1,
                max_tokens=request['reserved_tokens'], max_cost_micros=request['budget_ceiling_micros'],
                output_tokens=request['output_tokens'], ttl_seconds=ttl_seconds)
        except sqlite3.IntegrityError as error:
            raise ValueError('packet already granted') from error

    def simulate(self, grant_id, operator, transport):
        request = self._current()
        with self.workspace.connection(readonly=True) as conn:
            row = conn.execute('SELECT document FROM model_grants WHERE grant_id=?', (grant_id,)).fetchone()
        if row is None:
            raise ValueError('authorization missing')
        grant = json.loads(row['document'])
        if operator != grant['approved_by']:
            raise ValueError('operator mismatch')

        def fixed_transport(route, packet, output):
            self.access._before_send(grant)
            return transport(packet['messages'], output)

        receipt = self.access.invoke(grant_id, request, request['request_hash'], simulate=fixed_transport)
        if receipt['status'] == 'returned' and not receipt['budget_breach']:
            proposals.record_fixed_receipt(self.workspace, self.project, self.approval_id,
                                           request, receipt['content'])
        return receipt


class LiveProposalDispatch(FixedProposalDispatch):
    """Explicit packet-scoped export permission; not enabled by formal routes."""
    def __init__(self, workspace, project, approval_id, *, live_enabled=False,chain_id=None,round_number=None):
        super().__init__(workspace, project, approval_id,chain_id=chain_id,round_number=round_number)
        self.access.live_enabled = live_enabled
        with workspace.connection() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS proposal_export_permits (
                    permit_id TEXT PRIMARY KEY, packet_hash TEXT UNIQUE NOT NULL,
                    operator TEXT NOT NULL, expires_at REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0);
                CREATE UNIQUE INDEX IF NOT EXISTS one_live_proposal_grant
                ON model_grants(json_extract(document,'$.packet_hash'))
                WHERE json_extract(document,'$.protocol_id')='followup_proposal_only_v1'
                  AND json_extract(document,'$.mode')='live';
                CREATE TABLE IF NOT EXISTS proposal_permit_chains (
                    permit_id TEXT PRIMARY KEY, chain_id TEXT NOT NULL, round_number INTEGER NOT NULL);
            """)

    def permit_export(self, reviewed_hash, operator, *, ttl_seconds=600):
        from ..chain_budget import check_binding,before_send
        check_binding(self.workspace.root,self.project,self.access.chain_id,self.access.round_number)
        if self.access.chain_id is not None:
            before_send(self.workspace.root,self.access.chain_id,self.project,self.access.round_number)
        request = self._current()
        if request['request_hash'] != reviewed_hash or not operator.strip():
            raise ValueError('explicit packet review required')
        if type(ttl_seconds) is not int or not 0 < ttl_seconds <= 3600:
            raise ValueError('invalid export permission duration')
        permit = uuid.uuid4().hex
        with self.workspace.connection() as conn:
            conn.execute('INSERT INTO proposal_export_permits VALUES (?,?,?,?,0)',
                         (permit, proposals.seal(request), operator, time.time()+ttl_seconds))
            if self.access.chain_id is not None:
                conn.execute('INSERT INTO proposal_permit_chains VALUES (?,?,?)',
                             (permit,self.access.chain_id,self.access.round_number))
        return permit

    def revoke_export(self, permit_id):
        with self.workspace.connection() as conn:
            if conn.execute('UPDATE proposal_export_permits SET revoked=1 WHERE permit_id=?',
                            (permit_id,)).rowcount != 1:
                raise ValueError('export permission missing')

    def _check_export(self, request, operator, permit_id=None):
        from ..chain_budget import check_binding,before_send
        check_binding(self.workspace.root,self.project,self.access.chain_id,self.access.round_number)
        if self.access.chain_id is not None:
            before_send(self.workspace.root,self.access.chain_id,self.project,self.access.round_number)
        with self.workspace.connection(readonly=True) as conn:
            row = conn.execute('SELECT * FROM proposal_export_permits WHERE packet_hash=?',
                               (proposals.seal(request),)).fetchone()
            binding=conn.execute('SELECT chain_id,round_number FROM proposal_permit_chains WHERE permit_id=?',
                                (row['permit_id'],)).fetchone() if row else None
        if (row is None or row['operator'] != operator or row['revoked']
                or time.time() >= row['expires_at'] or permit_id is not None and row['permit_id'] != permit_id):
            raise ValueError('export permission missing, expired or revoked')
        if ((binding is None and self.access.chain_id is not None)
                or binding is not None and (binding['chain_id']!=self.access.chain_id or binding['round_number']!=self.access.round_number)):
            raise ValueError('export permission chain binding mismatch')

    def _guard(self, grant):
        request = self._current()
        if (grant['project_id'] != self.project or grant['mode'] != 'live'
                or not grant['external_allowed'] or grant['packet_hash'] != proposals.seal(request)):
            raise ValueError('proposal grant no longer matches preview')
        self._check_export(request, grant['approved_by'])

    def authorize_live(self, reviewed_hash, operator, permit_id):
        request = self._current()
        if request['request_hash'] != reviewed_hash:
            raise ValueError('preview changed')
        self._check_export(request, operator, permit_id)
        try:
            return self.access.authorize(self.project, request, approved_by=operator, max_calls=1,
                max_tokens=request['reserved_tokens'], max_cost_micros=request['budget_ceiling_micros'],
                output_tokens=request['output_tokens'], ttl_seconds=600,
                live_authorized=True, external_allowed=True)
        except sqlite3.IntegrityError as error:
            raise ValueError('packet already granted') from error

    def send(self, grant_id, operator):
        request = self._current()
        with self.workspace.connection(readonly=True) as conn:
            row = conn.execute('SELECT document FROM model_grants WHERE grant_id=?', (grant_id,)).fetchone()
        if row is None or json.loads(row['document'])['approved_by'] != operator:
            raise ValueError('operator mismatch or authorization missing')
        receipt = self.access.invoke(grant_id, request, request['request_hash'])
        proposals.record_live_receipt(self.workspace, self.project, self.approval_id, request, grant_id, receipt)
        return receipt

    def simulate(self, *args, **kwargs):
        raise ValueError('live and fixed transports must remain separate')
