"""Precompute transport for trusted research_team_round packets; no route installation."""
import getpass
import json
import sqlite3
import time
from pathlib import Path
from contextlib import closing
from copy import deepcopy
from dataclasses import dataclass

from app.api import research_team_round
from app.research_lab import chain_budget, dialogue, model_channel, project_closure, team_dispatch, team_dispatch_summary
from app.research_lab import specialist_rounds, team_consultation as consultation
from app.research_lab.model_access import ModelAccess, estimate
from app.research_lab.planning import ResearchWorkspace, canonical, seal


@dataclass(frozen=True, slots=True)
class _RoleRepairProjection:
    packet: dict
    sent: dict
    failure: dict
    origin_messages: list
    consumed_sources: dict
    parent_rejection: dict
    origin_protocol: str
    tool_sources: tuple


@dataclass(frozen=True, slots=True)
class _NativeMethodProjection:
    wire_projection: dict
    repair: _RoleRepairProjection | None
    issued_row: dict
    tool_start: int | None


class _ReservationProjectionChanged(Exception):
    """A local database changed after projection, before reserving a ticket."""


class RoleReplyFormatRejected(ValueError):
    """An exact paid role or owner response returned malformed JSON."""

    def __init__(self, ticket, content):
        self.ticket = ticket
        self.content = content
        self.content_hash = seal(content)
        super().__init__('original paid role response returned malformed JSON')


def _require_repair_json(slot, ticket, result):
    object_slot = slot in (set(team_dispatch.TARGET) | {'owner_work'}
                          | {'tool_' + role for role in team_dispatch.TARGET})
    if (not object_slot and slot not in (
                    {'repair_' + role for role in team_dispatch.TARGET})
            or result.get('status') != 'rejected'
            or result.get('transport_phase') != 'provider_returned'
            or result.get('finish_reason') != 'stop'
            or result.get('error_type') not in ('JSONDecodeError', 'ValueError')
            or result.get('budget_breach') is not False
            or not isinstance(result.get('content'), str)):
        return
    try:
        value = json.loads(result['content'])
    except json.JSONDecodeError:
        if result['error_type'] == 'JSONDecodeError':
            raise RoleReplyFormatRejected(ticket, result['content']) from None
    else:
        if (object_slot
                and result['error_type'] == 'ValueError' and not isinstance(value, dict)):
            raise RoleReplyFormatRejected(ticket, result['content'])


def verified_format_rejection(root, project, slot, ticket, messages, chain):
    """Prove an original paid format outcome without copying its raw content."""
    try:
        _known_reply(root, project, slot, ticket, chain, expected_wire_hash=seal(messages))
    except RoleReplyFormatRejected as original:
        if original.ticket != ticket:
            raise ValueError('format rejection belongs to another original ticket') from None
        value = dict(ticket=ticket, content_hash=original.content_hash, wire_hash=seal(messages))
        if slot in {'repair_' + role for role in team_dispatch.TARGET}:
            value['protocol'] = 'role_repair_format_rejection_v1'
        else:
            value.update(protocol='paid_role_format_rejection_v1', slot=slot)
        return dict(provider_format_rejection=value)
    raise ValueError('format rejection has no exact malformed paid original')


def require_format_rejection(root, project, slot, ticket, messages, chain, diagnostic):
    """Verify a diagnostic against its frozen wire and immutable paid ledger."""
    expected = verified_format_rejection(root, project, slot, ticket, messages, chain)
    if diagnostic != expected:
        raise ValueError('format rejection differs from its original paid content')
    return expected


class _Wire:
    def __init__(self, slot, messages):
        self.protocol_id = self.purpose = "precompute_team:" + slot
        self.bound = seal(messages)
        self.prompt = messages[0]["content"]

    def packet_hash(self, packet):
        if seal(packet) != self.bound:
            raise ValueError("team messages changed")
        return self.bound

    def messages(self, packet):
        self.packet_hash(packet)
        return packet

    def parse_response(self, content, packet):
        self.packet_hash(packet)
        value = json.loads(content)
        if not isinstance(value, dict):
            raise ValueError("team reply must be a JSON object")
        return value

    def send(self, route, packet, output, *, before_send):
        return model_channel.send_once(route, packet, output, before_send=before_send,
                                       build_messages=self.messages)


def _scope(root, project):
    if project_closure.status(root, project)["closed"]:
        raise ValueError("project closed")
    context = research_team_round.context(root, project)
    if set(context[1]) - {"dataset", "description_spec", "intraday_catalogue", "alignment", "intent_confirmation", "research_intent", "team_capabilities", "research_input"}:
        raise ValueError("materials outside team release")
    return context


def _capacity(root, project, tokens, cost, *, recovery=None, review_version=None, route=None):
    status = chain_budget.project_status(root, project)
    chain = status["chain"]
    consent = None
    if chain and review_version is not None and chain.get('team_authorization'):
        from app.research_lab import team_model_authorization

        with dialogue.connection(root) as db:
            consent = team_model_authorization.current_model_consent(
                db, chain['chain_id'], project, review_version, route=route or model_channel.configured_route())
    if (not chain or chain["mode"] != "live" or (chain["effective_state"] != "active" and consent is None)
            or chain.get("unknown_recovery") != recovery
            or "scope_changed" in chain["resume_blockers"] or chain["limits"]["rounds"] == 0):
        raise ValueError("current live team chain required")
    from app.research_lab.team_round_interruptions import intent_interruption
    with dialogue.connection(root) as metadata:
        metadata.execute('BEGIN')
        row = metadata.execute('SELECT document FROM flow_sessions WHERE project_id=?', (project,)).fetchone()
        session = json.loads(row[0])
        intent = next((fact for fact in reversed(session.get('intent_confirmations', []))
                       if fact['epoch'] == session['epoch'] and fact['original_text'] == session['original_text']), None)
        if intent is not None and intent_interruption(metadata, project, canonical(intent)) is not None:
            raise ValueError('research intent interrupted; a new confirmed intent is required')
    if review_version is not None:
        review_path = Path(root) / ('team-review-' + review_version + '.sqlite')
        if review_path.is_symlink():
            raise ValueError('unexpected review journal')
        if review_path.is_file():
            from app.research_lab import team_research_rounds
            with closing(sqlite3.connect(review_path.resolve().as_uri() + '?mode=ro', uri=True)) as journal:
                journal.execute('BEGIN')
                if journal.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
                    if team_research_rounds.latest_interruption(journal, review_version, project) is not None:
                        raise ValueError('research round interrupted; a new confirmed round is required')
    if chain.get("team_authorization"):
        if chain["root_project"] != project:
            raise ValueError("team authorization is limited to its original project")
        return dict(chain, model_consent=consent['binding']) if consent else chain
    with dialogue.connection(root) as db:
        if chain_budget._model_blocked(db, chain, chain["usage"]):
            raise ValueError("unresolved team chain consumption")
    for key, need in (("model_calls", 1), ("tokens", tokens), ("cost_micros", cost)):
        if need is None or chain["usage"][key] + need > chain["limits"][key]:
            raise ValueError("insufficient team chain budget")
    return chain


class LegacyLeadIntakePending(ValueError):
    """Local reconciliation gate; a contract change never permits an old initial reask."""

    def __init__(self, records):
        self.records = tuple(records)
        self.tickets = tuple(item['ticket'] for item in records)
        if any(item['status'] == 'unknown' for item in records):
            self.reason = 'legacy_lead_unknown'
        elif any(item['intake'] == 'unmatched' for item in records):
            self.reason = 'legacy_lead_intake_unmatched'
        else:
            self.reason = 'legacy_lead_already_intaken'
        super().__init__(self.reason)


def _legacy_lead_records(root, project, *, current_version=None):
    """Inspect original ledger and exact intake links; never reinterpret or adopt old results."""
    purposes = {'precompute_team:lead', 'precompute_team:repair_lead', 'precompute_team:cycle'}
    with dialogue.connection(root) as ledger:
        if not ledger.execute("SELECT 1 FROM sqlite_master WHERE name='model_grants'").fetchone():
            return []
        rows = ledger.execute('SELECT g.grant_id,g.document,r.request_key,r.result,r.input_document FROM model_grants g '
                              'LEFT JOIN model_receipts r USING(grant_id) ORDER BY g.rowid').fetchall()
    from app.research_lab.team_research_input import completed_versions
    completed_reviews = completed_versions(root,project)
    result = []
    for grant_id, grant_text, ticket, result_text, wire_text in rows:
        grant = json.loads(grant_text)
        if grant.get('project_id') != project:
            continue
        receipt = json.loads(result_text) if result_text is not None else None
        version = None
        if grant.get('purpose') == 'precompute_team:owner_work' and receipt is not None:
            item = dict(ticket=ticket, purpose=grant['purpose'], status=receipt['status'], intake='unmatched')
            try:
                wire = json.loads(wire_text)
                body = json.loads(wire[1]['content'])
                if body['stage_origin']['stage'] != 'lead':
                    continue
                version = body['version']
                if (not isinstance(version, str) or len(version) != 64
                        or any(c not in '0123456789abcdef' for c in version)
                        or body['project'] != project or grant['packet_hash'] != seal(wire)
                        or grant['protocol_id'] != grant['purpose'] or receipt['request_key'] != ticket):
                    raise ValueError('initial owner wire differs from its original grant or ticket')
                from pathlib import Path
                path = Path(root) / ('team-review-' + version + '.sqlite')
                if not path.is_file() or path.is_symlink():
                    raise ValueError('initial owner has no original claim journal')
                with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
                    db.execute('PRAGMA query_only=ON')
                    db.execute('BEGIN')
                    entries = specialist_rounds.history(db, ['team-owner-work', version, body['owner_work_id']])
                claims = [row['event'] for row in entries if row['event']['op'] == 'claim'
                          and row['event'].get('ticket') == ticket
                          and row['event'].get('packet', {}).get('binding') == body['binding']]
                if len(claims) != 1:
                    raise ValueError('initial owner has no unique exact original claim')
                packet = claims[0]['packet']
                if (packet['binding'] != seal({key:value for key,value in packet.items() if key != 'binding'})
                        or packet['project'] != project or packet['version'] != version
                        or packet['owner_work_id'] != body['owner_work_id']
                        or packet['stage_origin']['stage'] != 'lead'
                        or ticket != seal(['precompute_owner_step', project, version, packet['owner_work_id'], packet['binding']])
                        or _Provider._messages(packet) != wire):
                    raise ValueError('initial owner projection differs from its original claim')
                # The current journal's own original claim remains usable; a
                # different contract must still reconcile that original ticket.
                if version == current_version:
                    continue
                if receipt['status'] == 'returned':
                    producer = dict(slot='owner_work', ticket=ticket, wire_hash=seal(wire))
                    matches = [row['event'] for row in entries if row['event']['op'] == 'result'
                               and row['event'].get('step_binding') == packet['binding']
                               and row['event'].get('raw') == receipt['understanding']
                               and row['event'].get('producer') == producer]
                    if len(matches) == 1:
                        item['intake'] = 'exact_owner_result'
            except (ValueError, KeyError, TypeError, IndexError, sqlite3.Error):
                item['intake'] = 'unmatched'
            if not (item['status']=='returned' and item['intake']=='exact_owner_result' and version in completed_reviews):
                result.append(item)
            continue
        if grant.get('purpose') not in purposes:
            continue
        item = dict(ticket=ticket or 'grant:' + grant_id, purpose=grant['purpose'],
                    status=receipt['status'] if receipt else 'unattempted_grant', intake='unmatched')
        if receipt is not None and receipt['status'] == 'returned':
            try:
                wire = json.loads(wire_text)
                body = json.loads(wire[1]['content'])
                version = body.get('review_version', body.get('version'))
                if not isinstance(version, str) or len(version) != 64 or any(c not in '0123456789abcdef' for c in version):
                    raise ValueError('legacy request lacks a concrete review identity')
                from pathlib import Path
                path = Path(root) / ('team-review-' + version + '.sqlite')
                if path.is_file() and not path.is_symlink():
                    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
                        db.execute('PRAGMA query_only=ON')
                        db.execute('BEGIN')
                        entries = specialist_rounds.history(db, ['team_dispatch_v1', version]) if db.execute(
                            "SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone() else []
                        starts = [row['event'] for row in entries if row['event']['op'] == 'start']
                        if (len(starts) == 1 and starts[0]['first_reply'] == receipt['understanding']
                                and starts[0]['question'] == body['question']
                                and starts[0]['material_hash'] == seal(dict(body['materials'], _question=body['question']))):
                            item['intake'] = 'exact_raw_start'
                        if item['intake'] == 'unmatched' and db.execute(
                                "SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
                            for text, in db.execute('SELECT body FROM specialist_rounds ORDER BY rowid'):
                                event = json.loads(text)['event']
                                producer = event.get('producer')
                                if isinstance(producer, dict) and producer.get('ticket') == ticket and event.get('raw') == receipt['understanding']:
                                    item['intake'] = 'exact_retained_receipt'
                                    break
            except (ValueError, KeyError, TypeError, IndexError, sqlite3.Error):
                # An unmatchable old format is a pending local case, never permission for another first call.
                item['intake'] = 'unmatched'
        if not (item['status']=='returned' and item['intake']!='unmatched' and version in completed_reviews):
            result.append(item)
    return result


class TeamModelAuthorizationRequired(ValueError):
    """The start has no model authorization for this project."""


def lead_start_context(root, project, version, chain):
    """Read the current authorized original question; do not bootstrap, authorize or send."""
    question, materials, current, _ = _scope(root, project)
    if current != version:
        raise ValueError('lead start is outside the current review')
    from app.research_lab import intent_alignment
    confirmed = intent_alignment.read(root, project)['confirmation']
    if confirmed is None or materials.get('intent_confirmation') != canonical(confirmed):
        raise ValueError('confirm the current research intent and minimum delivery before primary assignment')
    authorization = _capacity(root, project, 0, 0, review_version=version)
    if authorization['chain_id'] != chain:
        raise ValueError('lead start no longer matches its original chain')
    if not authorization.get('team_authorization') or authorization['root_project'] != project:
        raise TeamModelAuthorizationRequired('current project team authorization required for lead start')
    legacy = _legacy_lead_records(root, project, current_version=version)
    if legacy:
        raise LegacyLeadIntakePending(legacy)
    binding = seal(research_team_round.lead_request(question, materials, version))
    return dict(question=question, materials=materials, review_version=version, lead_request_binding=binding,
        authorization_binding=seal(dict(chain_id=chain, team_authorization=authorization['team_authorization'],
            root_project=project, review_version=version, lead_request_binding=binding)))


class LegacySummaryIntakePending(ValueError):
    """Unreconciled original summary tickets cannot authorize a new owner episode."""

    def __init__(self, records):
        self.records = tuple(records)
        self.tickets = tuple(item['ticket'] for item in records)
        self.reason = ('legacy_summary_unknown' if any(item['status'] == 'unknown' for item in records)
                       else 'legacy_summary_intake_unmatched')
        super().__init__(self.reason)


def require_summary_start(root, project, version, chain):
    """Read current permission and old summary intake; never capture, grant or send."""
    _, _, current, _ = _scope(root, project)
    if current != version:
        raise ValueError('summary owner is outside the current review')
    pending = []
    with dialogue.connection(root) as ledger:
        rows = ledger.execute('SELECT g.document,r.request_key,r.result,r.input_document FROM model_grants g '
                              'LEFT JOIN model_receipts r USING(grant_id) ORDER BY g.rowid').fetchall() if ledger.execute(
                                  "SELECT 1 FROM sqlite_master WHERE name='model_grants'").fetchone() else []
    for grant_text, ticket, result_text, wire_text in rows:
        grant = json.loads(grant_text)
        if grant.get('project_id') != project or grant.get('purpose') not in ('precompute_team:summary', 'precompute_team:repair_summary'):
            continue
        result = json.loads(result_text) if result_text is not None else None
        item = dict(ticket=ticket or 'grant:' + grant['grant_id'], purpose=grant['purpose'],
                    status=result['status'] if result else 'unattempted_grant', intake='unmatched')
        if result is not None and result['status'] == 'returned':
            try:
                wire = json.loads(wire_text)
                body = json.loads(wire[1]['content'])
                repair = grant['purpose'] == 'precompute_team:repair_summary'
                original_version = body['version'] if repair else body['evidence']['project']
                evidence_binding = body['request_binding'] if repair else body['evidence']['binding']
                expected_ticket = (seal(['precompute_team_repair', project, original_version, 'summary', evidence_binding, body['binding']])
                                   if repair else seal(['precompute_team', project, original_version, 'summary']))
                if (not isinstance(original_version, str) or len(original_version) != 64
                        or any(c not in '0123456789abcdef' for c in original_version)
                        or grant['packet_hash'] != seal(wire) or grant['protocol_id'] != grant['purpose']
                        or ticket != expected_ticket or result['request_key'] != ticket):
                    raise ValueError('original summary wire differs from its actual ticket')
                from pathlib import Path
                path = Path(root) / ('team-review-' + original_version + '.sqlite')
                if path.is_file() and not path.is_symlink():
                    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
                        db.execute('PRAGMA query_only=ON')
                        db.execute('BEGIN')
                        entries = specialist_rounds.history(db, ['team_dispatch_summary_v1', original_version]) if db.execute(
                            "SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone() else []
                        matches = [row for row in entries if row['event'].get('binding') == evidence_binding
                                   and row['event'].get('summary') == result['understanding']
                                   and (row['event'].get('repair_binding') == body['binding'] if repair
                                        else row['event'].get('repair_binding') is None)]
                        if len(matches) == 1:
                            item['intake'] = 'exact_summary_result'
            except (ValueError, KeyError, TypeError, IndexError, sqlite3.Error):
                item['intake'] = 'unmatched'
        if item['intake'] == 'unmatched':
            pending.append(item)
    if pending:
        raise LegacySummaryIntakePending(pending)
    authorization = _capacity(root, project, 0, 0, review_version=version)
    if (authorization['chain_id'] != chain or not authorization.get('team_authorization')
            or authorization['root_project'] != project):
        raise ValueError('current project team authorization required for summary owner')


def team_provider(root, project, *, confirm_external=False, review_version=None):
    """Probe without release; POST opts into one version of start OR summary."""
    try:
        _, _, version, _ = _scope(root, project)
        if confirm_external is True and review_version != version:
            return None
        route = model_channel.configured_route()
        minimum = estimate(route, [], route["max_output"], build_messages=list)
        chain = _capacity(root, project, *minimum, review_version=version, route=route)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
        return None
    return _Provider(root, project, version, chain["chain_id"], chain["owner"], route,
                     confirm_external is True)




def task_ticket(project, version, packet):
    return seal(["precompute_team_task", project, version, packet["task_id"], packet["binding"]])


def _role_ticket_unreserved(db, project, role, ticket, wire_hash):
    # A receipt or a link can survive partial or inconsistent accounting.
    if (db.execute('SELECT 1 FROM chain_model_links WHERE request_key=?', (ticket,)).fetchone()
            or db.execute('SELECT 1 FROM model_receipts WHERE request_key=?', (ticket,)).fetchone()):
        return False
    for grant_id, document in db.execute('SELECT grant_id,document FROM model_grants'):
        grant = json.loads(document)
        if (grant['project_id'] != project or grant['purpose'] != 'precompute_team:' + role
                or grant['packet_hash'] != wire_hash):
            continue
        if (db.execute('SELECT 1 FROM chain_model_links WHERE grant_id=?', (grant_id,)).fetchone()
                or db.execute('SELECT 1 FROM model_receipts WHERE grant_id=?', (grant_id,)).fetchone()):
            return False
    # ModelAccess persists both reservation records before transport.
    return True


def _verify_unreserved_role_recovery(db, project, version, request, proof):
    from . import research_team_tools as tools

    role = request['role']
    if role not in team_dispatch.TARGET:
        raise ValueError('role recovery is outside the team')
    ticket = task_ticket(project, version, request)
    wire_hash = seal(tools.messages(role, request))
    if (proof['protocol'] != 'unreserved_role_transport_v1' or proof['request_binding'] != request['binding']
            or proof['ticket'] != ticket or proof['wire_hash'] != wire_hash):
        raise ValueError('role recovery proof differs from the original request')
    return _role_ticket_unreserved(db, project, role, ticket, wire_hash)


def coordination_ticket(project, version, packet):
    return seal(["precompute_team_coordination", project, version, packet["case_id"], packet["binding"]])


def owner_work_ticket(project, version, packet):
    from app.research_lab import team_owner_work
    if packet['project'] != project or packet['version'] != version:
        raise ValueError('owner step ticket belongs to another project or review')
    return team_owner_work.ticket(packet)


def _require_frozen_claim(db, subject, packet, ticket):
    rows = db.execute("SELECT binding,body FROM specialist_rounds WHERE subject=? "
                      "AND json_extract(body,'$.event.op')='claim' "
                      "AND json_extract(body,'$.event.ticket')=? LIMIT 2",
                      (seal(subject),ticket)).fetchall()
    if len(rows) != 1:
        raise ValueError('exact original model claim missing or ambiguous')
    binding, raw = rows[0]
    body = json.loads(raw)
    if (seal(body) != binding or body['decision']['subject'] != subject
            or body['event'] != dict(op='claim',packet=packet,ticket=ticket)):
        raise ValueError('model claim differs from its exact frozen packet')


def _summary_issued_paid(db, root, project, version, chain, issued_binding, *, visiting=frozenset(),
                         owner_memo=None, scope_memo=None):
    """Prove every actual producer represented by one immutable issued snapshot."""
    from app.research_lab import team_owner_work
    owner_memo = {} if owner_memo is None else owner_memo
    scope_memo = {} if scope_memo is None else scope_memo
    if not db.in_transaction:
        raise ValueError('summary paid proof requires its current review snapshot')
    identity = ('summary_issued', issued_binding)
    if identity in visiting:
        raise ValueError('cyclic summary snapshot paid ancestry')
    key = ('summary_issued', id(db), project, version, chain, issued_binding)
    if key in owner_memo:
        return deepcopy(owner_memo[key])
    visiting = visiting | {identity}
    issued = team_dispatch_summary.require_issued(db, version, issued_binding, current=False)
    evidence = issued['event']['evidence']
    publication = team_dispatch.require_primary_publication(db, version)
    event = publication['event']
    receipt = team_owner_work.require_result(db, version, event['owner_work_id'], event['owner_step_binding'])
    if evidence['primary_publication'] != publication or evidence['lead_owner_receipt'] != receipt:
        raise ValueError('summary snapshot has no exact actual initial owner publication')
    _verify_owner_work_completion(db, root, project, version, chain, receipt,
                                  visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    works = set()
    for item in [*evidence['items'], *evidence['peer_assistance']]:
        if item.get('work_id') is not None and (item['task_id'], item['work_id']) not in works:
            _peer_update_work_proof(db, root, project, version, chain, item['task_id'], item['work_id'],
                                    visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
            works.add((item['task_id'], item['work_id']))
    rows = team_dispatch._history(db, version)
    prefix_end = next(index for index, row in enumerate(rows)
                      if row['binding'] == issued['event']['provenance']['dispatch_binding'])
    rows = rows[:prefix_end+1]
    # A failed local diagnostic is not a model opinion; a retained business raw is.
    for row in rows:
        failure = row['event']
        if failure['op'] != 'collect' or not isinstance(failure.get('rejected_reply'), dict):
            continue
        sent = next((entry['event'] for entry in rows if entry['event']['op'] == 'dispatch'
                     and entry['event']['task_id'] == failure['task_id']
                     and entry['event']['request']['binding'] == failure['binding']), None)
        if sent is None:
            raise ValueError('summary failure has no exact dispatched original')
        request, role = sent['request'], sent['role']
        _verify_successor_origin(db, root, project, version, chain, failure['task_id'],
                                 visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        if request['kind'] == 'assistance':
            task = team_dispatch.status(db, version)['tasks'][failure['task_id']]
            verify_peer_origin(db, root, project, version, chain, task, current=False, visiting=visiting,
                               owner_memo=owner_memo, scope_memo=scope_memo)
        producer = failure.get('rejected_producer')
        if failure.get('receipt_kind') == 'provider_format':
            if isinstance(producer, dict) and producer.get('slot') == 'tool_' + role:
                _confirm_tool_format_rejection(db, root, project, version, chain, request,
                    producer['tool_turn'], failure['rejected_reply'], producer=producer,
                    visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
            else:
                from .research_team_tools import messages
                wire = messages(role, request)
                ticket = task_ticket(project, version, request)
                if producer != dict(slot=role, ticket=ticket, wire_hash=seal(wire)):
                    raise ValueError('summary format rejection differs from its original paid producer')
                require_format_rejection(root, project, role, ticket, wire, chain, failure['rejected_reply'])
        elif producer is None:
            from .research_team_tools import messages
            if _known_reply(root, project, role, task_ticket(project, version, request), chain) != failure['rejected_reply']:
                raise ValueError('summary rejected business raw has no actual paid ordinary ticket')
        elif producer['slot'] == 'method_harness':
            if _confirm_method_harness_completion(db, root, project, version, chain, request, producer['sdk_step'], failure['rejected_reply'],
                    visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo) != producer:
                raise ValueError('summary rejected SDK reply differs from its actual producer')
        elif producer['slot'] == 'tool_' + role:
            if _confirm_tool_completion(db, root, project, version, chain, request, producer['tool_turn'], failure['rejected_reply'],
                                        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo) != producer:
                raise ValueError('summary rejected tool raw has no exact actual paid ticket')
        else:
            raise ValueError('summary rejected business raw has an unsupported producer')
    for item in evidence['peer_assistance']:
        task = team_dispatch.status(db, version)['tasks'][item['task_id']]
        verify_peer_origin(db, root, project, version, chain, task, current=False, visiting=visiting,
                           owner_memo=owner_memo, scope_memo=scope_memo)
        parent = item['parent_origin']
        for message in item['messages']:
            if parent['kind'] == 'owner_stage':
                _owner_helper_message_paid(db, root, project, version, chain, parent['owner_work_id'],
                    dict(kind='peer_message', request_id=item['request_id'], message_id=message['message_id']), visiting,
                    owner_memo=owner_memo, scope_memo=scope_memo)
            else:
                mirrors = [row['event'] for row in rows if row['event'].get('message_id') == message['message_id']
                           and row['event']['op'] in ('peer_reply', 'peer_repair_reply', 'peer_failure', 'peer_disposition', 'peer_reassignment')]
                if len(mirrors) != 1:
                    raise ValueError('summary colleague opinion has no exact actual task mirror')
                _peer_update_message_proof(db, root, project, version, chain,
                    dict(request_id=item['request_id'], message_id=message['message_id'], message=mirrors[0],
                         source_scope=team_dispatch.peer_update_message_scope(db, version, mirrors[0]['task_id'], mirrors[0])))
    for action in evidence['action_repairs']:
        _verify_action_repair_completion(db, root, project, version, chain, action['receipt'], action['value'])
    for record in evidence['stalled_reviews']:
        _verify_stalled_review_completion(db,root,project,version,chain,record,
            visiting=visiting,owner_memo=owner_memo,scope_memo=scope_memo)
    for record in evidence['peer_update_reviews']:
        verify_peer_update_completion(root, project, version, chain, record)
    for record in evidence.get('owner_assignments', []):
        _verify_owner_work_completion(db, root, project, version, chain, record['receipt'],
            visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    for record in evidence.get('supplement_reviews', []):
        actual = _supplement_owner_paid_result(db, root, project, version, chain,
            record['source_binding'], record['owner_result_binding'], visiting=visiting,
            owner_memo=owner_memo, scope_memo=scope_memo)
        source = actual['source_snapshot']['event']['packet']
        if any(record[key] != value for key, value in dict(
                previous_summary_receipt=source['previous_summary_receipt'],
                decision=actual['decision'], application=actual['application'],
                task_id=source['task_id'], prior_work=source['prior_work']).items()):
            raise ValueError('summary supplement differs from its exact paid owner application')
        if record['new_work_id'] is not None:
            original = team_dispatch_summary.require_issued(db, version, issued_binding, current=False)
            matching = [item for item in original['event']['evidence']['items']
                        if item['task_id'] == source['task_id'] and item['work_id'] == record['new_work_id']]
            if len(matching) != 1 or actual['decision']['action'] != 'request_revision':
                raise ValueError('summary supplement names another actual revised work')
    for decision in evidence['coordination_decisions']:
        if decision['owner_receipt'] is not None:
            _verify_owner_work_completion(db, root, project, version, chain, decision['owner_receipt'],
                                          visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        else:
            from app.research_lab import team_coordination
            record = team_coordination.replay(db, version, decision['case_id'])
            if record['claim']['binding'] != decision['claim_binding'] or record['effective_raw'] != decision['decision']:
                raise ValueError('summary coordination opinion differs from its exact actual recorded decision')
            verify_coordination_completion(root, project, version, chain, record['claim'], decision['decision'])
    scope = team_dispatch_summary.input_scope(db, version, issued_binding)
    _require_tool_scope(db, root, project, version, chain, scope['materials'], visiting=visiting,
                        owner_memo=owner_memo, scope_memo=scope_memo)
    owner_memo[key] = deepcopy(issued)
    return issued


def _owner_activation_proof(db, root, project, version, chain, packet, *, for_send=False, visiting=frozenset(), owner_memo, scope_memo):
    from app.research_lab import team_coordination, team_rejection, team_owner_work

    origin, activation = packet['stage_origin'], packet['activation']
    if origin['stage'] == 'lead':
        from app.research_lab import team_lead_work
        row = team_lead_work.require_origin(db, version, origin, activation)
        if for_send:
            context = lead_start_context(root, project, version, chain)
        else:
            business = team_lead_work.require_business_request(db, version, origin,
                packet['current_business_request'], current=False)
            authorization = chain_budget.project_status(root, project)['chain']
            if (not authorization or authorization['chain_id'] != chain
                    or not authorization.get('team_authorization') or authorization['root_project'] != project):
                raise ValueError('historical lead differs from its original project team authorization')
            binding = business['lead_request_binding']
            context = dict(question=business['question'],
                materials={key:value for key,value in business['materials'].items() if key != '_question'},
                lead_request_binding=binding,authorization_binding=seal(dict(chain_id=chain,
                    team_authorization=authorization['team_authorization'],root_project=project,
                    review_version=version,lead_request_binding=binding)))
        event = row['event']
        if (event['project'] != project or event['question'] != context['question']
                or event['material_hash'] != seal(dict(context['materials'], _question=context['question']))
                or event['lead_request_binding'] != context['lead_request_binding']
                or event['authorization_binding'] != context['authorization_binding']
                or packet['terminal_context'] is not None):
            raise ValueError('lead owner activation differs from its actual question and current team authorization')
        return
    if origin['stage'] == 'task_review':
        from app.research_lab import team_task_review
        source = team_task_review.require_origin(db, version, origin, activation)
        if packet['terminal_context'] is not None:
            raise ValueError('task review cannot claim a coordination terminal')
        if source['event']['packet']['project'] != project:
            raise ValueError('task review belongs to another project')
        return _summary_issued_paid(db, root, project, version, chain,
            source['event']['packet']['issued_binding'], visiting=visiting,
            owner_memo=owner_memo, scope_memo=scope_memo)
    if origin['stage'] == 'summary':
        from app.research_lab import team_summary_work
        if for_send:
            require_summary_start(root, project, version, chain)
        initial = team_summary_work.require_origin(db, version, origin, activation)
        if packet['terminal_context'] is not None:
            raise ValueError('summary owner cannot claim a coordination terminal')
        return _summary_issued_paid(db, root, project, version, chain, initial['binding'],
                                    visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    if origin['stage'] == 'peer_update_review':
        from app.research_lab import team_peer_update_work
        source = team_peer_update_work._require_origin(db, version, origin, activation,
            scope_memo=scope_memo, visiting=visiting)
        if packet['terminal_context'] is not None:
            raise ValueError('peer owner cannot claim a coordination terminal')
        _peer_owner_source_paid(db, root, project, version, chain, source['binding'],
                                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        return
    if origin['stage'] == 'supplement_review':
        from app.research_lab import team_supplement_work
        source = team_supplement_work._require_origin(db, version, origin, activation,
            scope_memo=scope_memo, visiting=visiting)
        if packet['terminal_context'] is not None:
            raise ValueError('supplement owner cannot claim a coordination terminal')
        _supplement_owner_source_paid(db, root, project, version, chain, source['binding'],
            for_send=for_send, visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        return
    if origin['stage'] == 'stalled_review':
        from app.research_lab import team_stalled_work
        source = team_stalled_work._require_origin(db, version, origin, activation,
            scope_memo=scope_memo, visiting=visiting)
        if packet['terminal_context'] is not None:
            raise ValueError('stalled owner cannot claim a coordination terminal')
        _stalled_owner_source_paid(db, root, project, version, chain, source['binding'],
            for_send=for_send, visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        _stalled_business_inputs_paid(db, root, project, version, chain, packet['current_business_request'],
            visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        return
    if origin['stage'] != 'coordination' or activation['stage'] != 'coordination':
        raise ValueError('owner work has no supported actual business origin')
    case = team_coordination.replay(db, version, origin['case_id'])
    if (case['request_binding'] != origin['request_binding'] or case['claim'] is None
            or case['claim']['binding'] != activation['request_binding']):
        raise ValueError('owner work differs from its original coordination request')
    if activation.get('entry') == 'initial':
        team_owner_work.require_activation(db, version, origin, activation)
        if packet['terminal_context'] is not None:
            raise ValueError('initial coordination cannot claim a terminal rejection')
        _verify_coordination_origin(db, root, project, version, chain, case)
        return
    family = team_rejection.replay(db, version, 'coordination', activation['request_binding'])
    result = family['result'] if family else None
    if (result is None or result['binding'] != activation['terminal_result_binding']
            or result['status'] != activation['terminal_status'] or result['status'] not in ('hold', 'no_progress')):
        raise ValueError('owner activation has no exact known business terminal')
    claims = [item for item in family['claims'] if item['packet']['binding'] == result['claim_binding']]
    if len(claims) != 1:
        raise ValueError('owner terminal has no exact original repair claim')
    claim = claims[0]
    projected = _coordination_repair_projection(db, root, project, version, chain,
                                               claim['packet'], claim['ticket'], for_send=False)
    producer = dict(slot='repair_coordination', ticket=claim['ticket'], wire_hash=seal(_Provider._messages(projected)))
    if (result['producer'] != producer or
            _known_reply(root, project, producer['slot'], producer['ticket'], chain, expected_wire_hash=producer['wire_hash']) != result['raw']):
        raise ValueError('owner activation lacks its actual paid terminal reply')
    terminal = team_owner_work.require_terminal_input(db, version, origin, activation)
    opinion = None
    if result['status'] == 'hold':
        hold = team_rejection.Hold.model_validate(result['raw']).model_dump()
        opinion = {key: hold[key] for key in ('reason', 'reopen_when')}
    if (packet['terminal_context'] != terminal['terminal_context']
            or packet['terminal_context']['status'] != result['status']
            or packet['terminal_context']['hold_opinion'] != opinion
            or packet['terminal_context']['safe_errors'] != family['rejections'][-1]['errors']):
        raise ValueError('owner terminal context differs from its actual paid opinion and safe rejection')
    if any(packet['materials'].get(ref) != value or packet['source_versions'].get(ref) != terminal['source_versions'][ref]
           for ref, value in terminal['materials'].items()):
        raise ValueError('owner context omits its complete actual terminal input scope')
    for work in activation['works']:
        _peer_update_work_proof(db, root, project, version, chain, work['task_id'], work['work_id'],
                                owner_memo=owner_memo, scope_memo=scope_memo)


def _owner_history_memo(db, root, provided):
    """Share immutable paid history only inside an owned proof view or write scope."""
    key = ('paid_owner_history', str(Path(root).resolve()), db.total_changes)
    if (isinstance(db, specialist_rounds._ReadSnapshot) and db.in_transaction
            and db.execute('PRAGMA query_only').fetchone()[0] == 1):
        active = team_dispatch_summary._summary_proof_call.get()
        if (getattr(db, '_metadata_proof_dependencies', False)
                and (active is None or active['db'] is not db)):
            # Outside a proof, metadata is checked immediately. A prior
            # call's paid shortcut must not hide that check.
            return {}
        return db.proofs.setdefault(key, {})
    scope = team_dispatch_summary._summary_proof_call.get()
    if scope is not None and scope['db'] is db and db.in_transaction:
        # A fresh dictionary after every write prevents a supplied old memo
        # from carrying a proof across journal changes in the same operation.
        return scope.setdefault('paid_owner_memos', {}).setdefault(key, {})
    return {} if provided is None else provided


def _owner_known_step_paid(db, root, project, version, chain, owner_work_id, step_binding, *, visiting=frozenset(),
                          owner_memo=None, scope_memo=None):
    from app.research_lab import team_owner_work

    owner_memo = _owner_history_memo(db, root, owner_memo)
    scope_memo = {} if scope_memo is None else scope_memo
    if not db.in_transaction:
        raise ValueError('owner paid proof requires its current review snapshot')
    if ('owner_step', owner_work_id, step_binding) in visiting:
        raise ValueError('cyclic owner step input ancestry')
    key = (project, version, chain, owner_work_id, step_binding)
    if key in owner_memo:
        return deepcopy(owner_memo[key])
    known = team_owner_work.require_known_result(db, version, owner_work_id, step_binding)
    format_diagnostic = known.get('format_diagnostic')
    expected_keys = {'packet', 'status', 'raw', 'producer', 'result_binding', 'safe_errors'}
    if 'format_diagnostic' in known:
        expected_keys.add('format_diagnostic')
    if (set(known) != expected_keys
            or known['status'] not in ('accepted', 'rejected', 'no_progress')
            or known['packet']['owner_work_id'] != owner_work_id or known['packet']['binding'] != step_binding):
        raise ValueError('owner known result differs from its exact original step')
    packet = known['packet']
    ticket = owner_work_ticket(project, version, packet)
    projected = _owner_work_projection(db, root, project, version, chain, packet, ticket,
                                       for_send=False, visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    producer = dict(slot='owner_work', ticket=ticket, wire_hash=seal(_Provider._messages(projected)))
    if known['producer'] != producer:
        raise ValueError('owner known result lacks its exact actual paid reply')
    if 'format_diagnostic' in known:
        if known['raw'] is not None or known['status'] not in ('rejected', 'no_progress'):
            raise ValueError('format receipt cannot substitute an owner research answer')
        require_format_rejection(root, project, 'owner_work', ticket,
            _Provider._messages(projected), chain, format_diagnostic)
    elif _known_reply(root, project, 'owner_work', ticket, chain, expected_wire_hash=known['producer']['wire_hash']) != known['raw']:
        raise ValueError('owner known result lacks its exact actual paid reply')
    # Only immutable returned terminal proof is shared inside this review snapshot.
    # ModelAccess uses a separate ledger connection; no cross-database snapshot is claimed.
    applied = known['status'] != 'accepted' or team_owner_work.require_result(
        db, version, owner_work_id, step_binding)['application'] is not None
    if applied:
        owner_memo[key] = deepcopy(known)
    return known


def _owner_step_paid(db, root, project, version, chain, owner_work_id, step_binding, *, visiting=frozenset(),
                    owner_memo=None, scope_memo=None):
    from app.research_lab import team_owner_work

    if ('owner_step', owner_work_id, step_binding) in visiting:
        raise ValueError('cyclic owner step input ancestry')
    scope = team_dispatch_summary._summary_proof_call.get()
    owned = (db.in_transaction and (
        isinstance(db, specialist_rounds._ReadSnapshot)
        and db.execute('PRAGMA query_only').fetchone()[0] == 1
        or scope is not None and scope['db'] is db))
    memo = _owner_history_memo(db, root, owner_memo) if owned else None
    key = ('accepted_owner_step', str(Path(root).resolve()), project, version, chain,
           owner_work_id, step_binding)
    if memo is not None and key in memo:
        return deepcopy(memo[key])
    known = _owner_known_step_paid(db, root, project, version, chain, owner_work_id, step_binding, visiting=visiting,
                                  owner_memo=owner_memo, scope_memo=scope_memo)
    receipt = team_owner_work.require_result(db, version, owner_work_id, step_binding)
    kind, value = team_owner_work._parse(known['packet'], known['raw'])
    if (set(receipt) != {'owner_work_id', 'step_binding', 'context_binding', 'producer', 'result_binding', 'output_kind', 'value', 'application'}
            or known['status'] != 'accepted' or known['safe_errors'] is not None
            or receipt['owner_work_id'] != owner_work_id or receipt['step_binding'] != step_binding
            or receipt['context_binding'] != known['packet']['context_binding'] or receipt['result_binding'] != known['result_binding']
            or receipt['producer'] != known['producer'] or receipt['output_kind'] != kind or receipt['value'] != value):
        raise ValueError('owner accepted receipt differs from its exact actual paid known result')
    packet = known['packet']
    if memo is not None and receipt['application'] is not None:
        memo[key] = deepcopy((packet, receipt))
    return packet, receipt


def _owner_helper_message_paid(db, root, project, version, chain, owner_work_id, origin, visiting, *, owner_memo, scope_memo):
    actual = consultation.require_owner_message(db, version, owner_work_id, origin['request_id'], origin['message_id'])
    message = actual['message']
    request = consultation.view(db, version, origin['request_id'])
    if actual['owner_step_binding'] != request['parent_origin']['step_binding']:
        raise ValueError('owner helper message differs from its original question step')
    if actual.get('kind') == 'owner_control':
        _owner_control_paid(db, root, project, version, chain, owner_work_id, actual,
            visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        return
    job = team_dispatch.status(db, version)['tasks'][message['task_id']]
    verify_peer_origin(db, root, project, version, chain, job, current=False, visiting=visiting,
                       owner_memo=owner_memo, scope_memo=scope_memo)
    if message['op'] in ('answer', 'repair_answer'):
        _verify_peer_answer(db, root, project, version, chain, request,
            visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    elif message['op'] == 'repair_terminal':
        actual_terminal = consultation.require_repair_terminal(db, version, origin['request_id'], origin['message_id'])
        terminal, claim, result = (actual_terminal[key] for key in ('message','claim','result'))
        family_pointer = terminal['family']
        from app.research_lab import team_rejection
        family = team_rejection.replay(db, version, family_pointer['stage'], family_pointer['request_binding'])
        if (terminal['parent_origin'] != request['parent_origin'] or terminal['request_id'] != request['request_id']
                or terminal['task_id'] != job['task_id'] or family is None or family['result'] != result
                or terminal['status'] not in ('hold','no_progress') or result['status'] != terminal['status']
                or terminal['result_binding'] != result['binding'] or terminal['claim_binding'] != claim['binding']
                or terminal['producer'] != result['producer']
                or family['origin']['request_binding'] != terminal['binding']
                or family['origin']['request_id'] != terminal['request_id']):
            raise ValueError('owner helper terminal differs from its exact original family and parent')
        original = dict(binding=result['binding'],raw=result['raw'],producer=result['producer'],
                        claim_binding=result['claim_binding'],errors=result.get('errors'))
        _verify_rejection_producer(db, root, project, version, chain, family, original, family['origin'],
            stage=family_pointer['stage'],request_binding=family_pointer['request_binding'])
        if actual_terminal['source_scope'] != actual['source_scope']:
            raise ValueError('owner helper terminal omits its complete actual repair input scope')
    elif message['op'] == 'failure':
        from . import research_team_tools as tools
        failure = consultation.require_failure(db, version, origin['request_id'], message['task_id'],
                                               message['binding'], message_id=origin['message_id'])
        rows = team_dispatch._history(db, version)
        sent = next((row['event'] for row in rows if row['event']['op'] == 'dispatch'
                     and row['event']['task_id'] == message['task_id']
                     and row['event']['request']['binding'] == message['binding']), None)
        rejected = next((row['event'] for row in rows if row['event']['op'] == 'collect'
                         and row['event']['task_id'] == message['task_id']
                         and row['event'].get('binding') == message['binding']
                         and row['event'].get('error') == failure['error']
                         and isinstance(row['event'].get('rejected_reply'), dict)), None)
        if sent is None or rejected is None or not isinstance(rejected.get('rejected_reply'), dict):
            raise ValueError('owner helper diagnostic lacks a confirmed original business reply')
        raw, producer = rejected['rejected_reply'], rejected['rejected_producer']
        role, packet = sent['role'], sent['request']
        if producer is None:
            wire = tools.messages(role, packet)
            if _known_reply(root, project, role, task_ticket(project, version, packet), chain) != raw:
                raise ValueError('owner helper diagnostic lacks its actual paid ordinary reply')
        elif producer['slot'] == 'method_harness':
            if _confirm_method_harness_completion(db, root, project, version, chain, packet, producer['sdk_step'], raw) != producer:
                raise ValueError('owner helper diagnostic differs from actual SDK producer')
        elif producer['slot'] == 'tool_' + role:
            if rejected.get('receipt_kind') == 'provider_format':
                _confirm_tool_format_rejection(db, root, project, version, chain, packet,
                    producer['tool_turn'], raw, producer=producer,
                    visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
            elif _confirm_tool_completion(db, root, project, version, chain, packet, producer['tool_turn'], raw) != producer:
                raise ValueError('owner helper diagnostic differs from its actual paid tool reply')
        else:
            raise ValueError('owner helper diagnostic has an unsupported actual producer')
    else:
        raise ValueError('owner input has an unsupported actual helper message')
    _require_tool_scope(db, root, project, version, chain, actual['source_scope']['materials'], visiting=visiting,
                        owner_memo=owner_memo, scope_memo=scope_memo)


def _owner_control_paid(db, root, project, version, chain, owner_work_id, actual, *, visiting, owner_memo, scope_memo):
    """Prove hidden producer inputs locally without granting them to the receiver."""
    if (set(actual) != {'request_id','message_id','owner_step_binding','message','source_scope',
                        'kind','parent_origin','producer_scope','proof'}
            or actual['source_scope'] != dict(materials={},source_versions={})):
        raise ValueError('owner control must preserve its exact local proof and empty receiving scope')
    message = actual['message']
    if message['op'] == 'disposition':
        helper_id = message['helper_task_id']
        application = dict(kind='assistance_stop',binding=message['stop_binding'])
    elif message['op'] == 'reassignment':
        helper_id = message['old_helper_task_id']
        application = dict(kind='assistance_replaced',binding=message['replacement_binding'])
    else:
        raise ValueError('owner control has an unsupported actual business operation')
    request = consultation.view(db, version, actual['request_id'])
    parent = request['parent_origin']
    if (parent != actual['parent_origin'] or parent != message['parent_origin'] or parent['kind'] != 'owner_stage'
            or parent['owner_work_id'] != owner_work_id or actual['owner_step_binding'] != parent['step_binding']
            or message['request_id'] != actual['request_id'] or message['message_id'] != actual['message_id']):
        raise ValueError('owner control belongs to another actual requesting owner or message')
    job = team_dispatch.status(db, version)['tasks'][helper_id]
    verify_peer_origin(db, root, project, version, chain, job, current=False, visiting=visiting,
                       owner_memo=owner_memo, scope_memo=scope_memo)
    proof = _stalled_owner_paid_result(db, root, project, version, chain,
        message['source_binding'],message['owner_result_binding'],visiting=visiting,
        owner_memo=owner_memo,scope_memo=scope_memo)
    context = proof['source_snapshot']['event']['packet']['peer_context']
    if (actual['proof'] != proof or actual['producer_scope'] != proof['input_scope']
            or context['protocol'] != 'owner_helper_parent_v1' or context['parent_origin'] != parent
            or context['request_id'] != actual['request_id'] or context['helper_task_id'] != helper_id
            or context['terminal']['message_id'] != message['terminal_message_id']
            or message['source'] != proof['source_snapshot']['event']['packet']['source']
            or message['decision'] != proof['decision'] or message['producer'] != proof['producer']
            or proof['application'] != application):
        raise ValueError('owner control differs from its complete actual paid producer and dispatch application')
    resolution = consultation.require_terminal_resolution(db,version,actual['request_id'],message['terminal_message_id'])
    if resolution != dict(source_binding=message['source_binding'],owner_result_binding=message['owner_result_binding'],
                          application=application,control_message_id=actual['message_id']):
        raise ValueError('owner control lacks its exact completed terminal resolution and owner notification')
    _require_tool_scope(db,root,project,version,chain,actual['producer_scope']['materials'],visiting=visiting,
                        owner_memo=owner_memo,scope_memo=scope_memo)


def _owner_stall_input_paid(db, root, project, version, chain, packet, origin, *, visiting, owner_memo, scope_memo):
    from app.research_lab import team_owner_stall as stall, team_owner_work as owner
    from app.research_lab import team_peer_update_review as works

    context = stall._require_context(db, version, packet, scope_memo=scope_memo, visiting=visiting)
    if context is None:
        raise ValueError('owner stall input has no actual matter context')
    expected = dict(kind='owner_stall', **context['source'], case_id=context['case_id'], read_binding=context['read_binding'])
    if origin != expected or origin['owner_work_id'] != packet['owner_work_id']:
        raise ValueError('owner stall input differs from its exact matter and original no-progress result')

    def require_scope(scope):
        if any(packet['materials'].get(ref) != value or packet['source_versions'].get(ref) != scope['source_versions'][ref]
               for ref, value in scope['materials'].items()):
            raise ValueError('owner stall omits its complete actual input source scope')

    source = context['source']
    original = _owner_known_step_paid(db, root, project, version, chain, source['owner_work_id'], source['step_binding'],
        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    if original['status'] != 'no_progress' or original['result_binding'] != source['result_binding']:
        raise ValueError('owner stall lacks its exact actual paid root no-progress result')
    pointer = context['read_from']
    previous = _owner_known_step_paid(db, root, project, version, chain, packet['owner_work_id'], pointer['step_binding'],
        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    if (previous['result_binding'] != pointer['result_binding'] or previous['status'] != pointer['status']
            or previous['safe_errors'] != pointer['safe_errors']):
        raise ValueError('owner stall read differs from its exact actual known result')
    for known in (original, previous):
        if known['packet']['stage_origin'] != packet['stage_origin']:
            raise ValueError('owner stall cannot change its original business stage')
        require_scope(owner._require_input_scope(db, version, known['packet'], memo=scope_memo, visiting=frozenset()))
    for proposal in context['basis']['proposals']:
        prior_packet, receipt = _owner_step_paid(db, root, project, version, chain,
            packet['owner_work_id'], proposal['step_binding'], visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        if (receipt['output_kind'] not in ('task_progress', 'ask_role') or receipt['application'] is None
                or proposal != dict(step_binding=receipt['step_binding'], result_binding=receipt['result_binding'],
                    output_kind=receipt['output_kind'], application_binding=receipt['application']['binding'],
                    content_fingerprint=seal([receipt['output_kind'], receipt['value']]))):
            raise ValueError('owner stall proposal lacks its exact accepted applied paid content')
        _verify_owner_work_completion(db, root, project, version, chain, receipt,
            visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        require_scope(owner._require_input_scope(db, version, prior_packet, memo=scope_memo, visiting=frozenset()))
    for message in context['basis']['messages']:
        _owner_helper_message_paid(db, root, project, version, chain, packet['owner_work_id'],
            dict(kind='peer_message', **message), visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        require_scope(consultation.require_owner_message(db, version, packet['owner_work_id'],
            message['request_id'], message['message_id'])['source_scope'])
    for fact in context['basis']['works']:
        actual = works.work_record(db, version, fact['task_id'], fact['work_id'])
        if actual['completion']['binding'] != fact['completion_binding']:
            raise ValueError('owner stall work differs from its exact actual completion')
        _peer_update_work_proof(db, root, project, version, chain, fact['task_id'], fact['work_id'],
            visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        require_scope(works.work_scope(db, version, fact['work_id']))
    for due in context['basis']['due']:
        _, receipt = _owner_step_paid(db, root, project, version, chain, packet['owner_work_id'], due['step_binding'],
            visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        value = (receipt['value'] if receipt['output_kind'] in ('task_progress', 'stall_disposition') else
                 receipt['value']['continuation'] if receipt['output_kind'] == 'ask_role' else None)
        if (receipt['application'] is None or receipt['result_binding'] != due['result_binding']
                or value is None or value.get('wait_for') != due['wait_for'] or due['wait_for']['kind'] != 'due'):
            raise ValueError('owner stall due basis lacks its exact applied waiting declaration')
        _verify_owner_work_completion(db, root, project, version, chain, receipt,
            visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    return context


def _owner_work_projection(db, root, project, version, chain, packet, ticket, *, for_send, visiting=frozenset(),
                          owner_memo=None, scope_memo=None):
    from app.research_lab import team_owner_work, team_peer_update_review as work_records

    owner_memo = {} if owner_memo is None else owner_memo
    scope_memo = {} if scope_memo is None else scope_memo
    authorization = chain_budget.project_status(root, project)['chain']
    if (not authorization or authorization['chain_id'] != chain or not authorization.get('team_authorization')
            or authorization['root_project'] != project):
        raise ValueError('current project team authorization required for owner work')
    if (packet['project'] != project or packet['version'] != version
            or ticket != owner_work_ticket(project, version, packet)):
        raise ValueError('owner step differs from its actual project, review or ticket')
    if for_send:
        team_owner_work.require_current_step(db, version, packet)
        state = team_dispatch.status(db, version)
        notebook = team_dispatch.ws.view(db, state['notebook'])
        for ref, value in packet['materials'].items():
            if ref in notebook['sources'] and (notebook['sources'][ref] != value
                    or notebook['source_versions'][ref] != packet['source_versions'][ref]):
                raise ValueError('owner current material changed')
        _require_current_registered_materials(db, root, project, version, chain, packet['materials'])
        wire = _immutable_owner_messages(db, root, project, version, chain, packet, ticket)
        return dict(messages=wire if wire is not None else _Provider._messages(packet))
    identity = ('owner_step', packet['owner_work_id'], packet['binding'])
    if identity in visiting:
        raise ValueError('cyclic owner step input ancestry')
    visiting = visiting | {identity}
    team_owner_work._require_step(db, version, packet, current=for_send, scope_memo=scope_memo, visiting=frozenset())
    if 'confirmed_research_context' in packet:
        from app.research_lab import team_research_context
        team_research_context.require_context(db, project, version, packet['confirmed_research_context'],
                                              root=root, current=for_send)
    scope = team_owner_work._require_input_scope(db, version, packet, memo=scope_memo, visiting=frozenset())
    if scope != {key: packet[key] for key in ('materials', 'source_versions', 'input_origins')}:
        raise ValueError('owner wire differs from its complete actual input scope')
    activation_issued = _owner_activation_proof(db, root, project, version, chain, packet, for_send=for_send,
                                                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    if packet['stage_origin']['stage'] == 'summary':
        business = packet['current_business_request']
        issued = activation_issued
        if issued['binding'] != business['issued_binding']:
            issued = _summary_issued_paid(db, root, project, version, chain, business['issued_binding'], visiting=visiting,
                                         owner_memo=owner_memo, scope_memo=scope_memo)
        if issued['event']['evidence'] != business['evidence']:
            raise ValueError('summary owner wire differs from its actual issued business evidence')
        if for_send and business['evidence'].get('platform_capability_reassessments'):
            from app.research_lab import team_platform_capability_reassessment
            history = {row['binding']: row for row in team_dispatch._history(db, version)}
            for marker in business['evidence']['platform_capability_reassessments']:
                if marker['previous_summary_receipt'] != business['previous_summary_receipt']:
                    continue
                actual = history.get(marker['binding'])
                if actual is None or team_platform_capability_reassessment.require_authority(
                        db, root, project, version, actual, current=True) != marker:
                    raise ValueError('platform capability differs from the current declared purpose')
        if for_send and business['evidence'].get('method_capability_reassessments'):
            from app.research_lab import team_method_capability_reassessment
            history = {row['binding']: row for row in team_dispatch._history(db, version)}
            for marker in business['evidence']['method_capability_reassessments']:
                if marker['previous_summary_receipt'] != business['previous_summary_receipt']:
                    continue
                actual = history.get(marker['binding'])
                if actual is None or team_method_capability_reassessment.require_authority(
                        db, root, project, version, actual, current=True) != marker:
                    raise ValueError('method capability differs from its current original authority')
        if for_send and business['evidence'].get('technical_repairs'):
            from app.research_lab import team_technical_repair
            history = {row['binding']: row for row in team_dispatch._history(db, version)}
            for marker in business['evidence']['technical_repairs']:
                if marker['previous_summary_receipt'] != business['previous_summary_receipt']:
                    continue
                actual = history.get(marker['binding'])
                if actual is None or team_technical_repair.require_authority(
                        db, root, project, version, actual, current=True) != marker:
                    raise ValueError('technical repair differs from its current original evidence')
        if business['evidence'].get('user_delivery_intents'):
            from app.research_lab import team_user_delivery_intent
            history = team_dispatch._history(db, version)
            for intent in business['evidence']['user_delivery_intents']:
                rows = [row for row in history if row['binding'] == intent['binding']]
                if len(rows) != 1 or team_user_delivery_intent.require_authority(
                        db, root, version, rows[0]) != intent:
                    raise ValueError('owner delivery intent differs from its actual original authority')
        if for_send and business['evidence'].get('internal_reviews'):
            from .research_internal_check import summary_evidence

            reader = _Provider(root, project, version, chain, getpass.getuser(), None, True)
            for evidence in business['evidence']['internal_reviews']:
                if evidence['summary_receipt'] != business['previous_summary_receipt']:
                    continue
                actual = summary_evidence(db, project, version, chain, evidence['summary_receipt'], evidence['binding'],
                    recover=lambda reviewed: reader.internal_review(reviewed, recover_only=True))
                if actual != evidence:
                    raise ValueError('summary owner input differs from the confirmed targeted review')
        previous = business['previous_summary_receipt']
        if previous is not None:
            saved = team_dispatch_summary.require_owner_summary(db, version, previous)
            event = saved['event']
            if event['owner_work_id'] == packet['owner_work_id']:
                raise ValueError('summary episode cannot use its own completed result as prior input')
            receipt = team_owner_work.require_result(db, version, event['owner_work_id'], event['owner_step_binding'])
            _verify_owner_work_completion(db, root, project, version, chain, receipt, visiting=visiting,
                                          owner_memo=owner_memo, scope_memo=scope_memo)
    prior_requests = []
    rejected_inputs = []
    no_progress_inputs = []
    stall_inputs = []
    related_facts = team_owner_work.related_work_facts(db, version, packet['current_business_request'])
    expected_related = [dict(kind='related_work', **{key: fact[key] for key in ('task_id', 'work_id', 'completion_binding')})
                        for fact in related_facts]
    related_inputs = []
    for origin in packet['input_origins']:
        if origin['kind'] == 'business_request':
            if origin['binding'] != packet['business_request_binding']:
                raise ValueError('owner input names another business request')
        elif origin['kind'] == 'owner_step':
            _, receipt = _owner_step_paid(db, root, project, version, chain,
                origin['owner_work_id'], origin['step_binding'], visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
            if receipt['result_binding'] != origin['result_binding']:
                raise ValueError('owner prior progress names another actual result')
            if receipt['output_kind'] == 'review_work':
                _verify_owner_work_completion(db, root, project, version, chain, receipt,
                    visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
            if receipt['output_kind'] == 'ask_role':
                prior_requests.append(dict(step_binding=receipt['step_binding'], ask_role=receipt['value']))
        elif origin['kind'] == 'peer_message':
            _owner_helper_message_paid(db, root, project, version, chain, packet['owner_work_id'], origin, visiting,
                                       owner_memo=owner_memo, scope_memo=scope_memo)
        elif origin['kind'] == 'terminal_result':
            expected = dict(kind='terminal_result', stage='coordination', request_binding=packet['activation']['request_binding'],
                            terminal_result_binding=packet['activation']['terminal_result_binding'])
            if origin != expected:
                raise ValueError('owner context names another original terminal input')
        elif origin['kind'] == 'owner_rejection':
            if origin['owner_work_id'] != packet['owner_work_id']:
                raise ValueError('owner correction names another owner workspace')
            known = _owner_known_step_paid(db, root, project, version, chain,
                origin['owner_work_id'], origin['step_binding'], visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
            if known['status'] != 'rejected' or known['result_binding'] != origin['result_binding']:
                raise ValueError('owner correction requires its exact known rejected result')
            state = team_owner_work.replay(db, version, packet['owner_work_id'])
            current = next(index for index, step in enumerate(state['steps']) if step['packet'] == packet)
            if (current == 0 or state['steps'][current-1]['packet'] != known['packet']
                    or state['steps'][current-1]['result_binding'] != known['result_binding']
                    or packet['parent_step_binding'] != known['result_binding']):
                raise ValueError('owner correction does not follow its immediately preceding rejected result')
            rejected_inputs.append(dict(step_binding=origin['step_binding'], result_binding=known['result_binding'],
                                        safe_errors=known['safe_errors']))
        elif origin['kind'] == 'owner_contract_update':
            if (set(origin) != {'kind', 'owner_work_id', 'step_binding', 'result_binding', 'capability'}
                    or origin['owner_work_id'] != packet['owner_work_id']):
                raise ValueError('owner contract update names another owner workspace')
            rows = [row for row in team_owner_work.history(db, version, packet['owner_work_id'])
                    if row['binding'] == origin['result_binding']]
            state = team_owner_work.replay(db, version, packet['owner_work_id'])
            prior = next((step for step in state['steps']
                          if step['packet']['binding'] == origin['step_binding']), None)
            if (len(rows) != 1 or prior is None or prior['status'] != 'contract_superseded'
                    or prior['result_binding'] != origin['result_binding']):
                raise ValueError('owner contract update lacks its actual unreserved replacement')
            event = rows[0]['event']
            if (event['op'] != 'contract_superseded' or event['step_binding'] != origin['step_binding']
                    or event['ticket'] != team_owner_work.ticket(prior['packet'])
                    or event['capability'] != origin['capability']):
                raise ValueError('owner contract update differs from its actual original claim')
            if 'local_reservation' in event:
                from app.research_lab import owner_contract_reconciliation
                with dialogue.connection(root) as ledger:
                    owner_contract_reconciliation.require_record(ledger, project, prior['packet'], event['local_reservation'])
            original_scope = team_owner_work._require_input_scope(
                db, version, prior['packet'], memo=scope_memo, visiting=frozenset())
            if (seal(original_scope) != event['input_scope_fingerprint']
                    or any(packet['materials'].get(ref) != value
                        or packet['source_versions'].get(ref) != original_scope['source_versions'][ref]
                        for ref, value in original_scope['materials'].items())):
                raise ValueError('owner contract update changed its original input scope')
        elif origin['kind'] == 'related_work':
            if origin not in expected_related:
                raise ValueError('owner input names another actual related-work completion')
            actual = work_records.work_record(db, version, origin['task_id'], origin['work_id'])
            if actual['completion']['binding'] != origin['completion_binding']:
                raise ValueError('owner related work has no exact actual completion event')
            actual_scope = work_records.work_scope(db, version, origin['work_id'])
            if any(packet['materials'].get(ref) != value or packet['source_versions'].get(ref) != actual_scope['source_versions'][ref]
                   for ref, value in actual_scope['materials'].items()):
                raise ValueError('owner context omits the complete actual related-work input scope')
            _peer_update_work_proof(db, root, project, version, chain, origin['task_id'], origin['work_id'],
                                    owner_memo=owner_memo, scope_memo=scope_memo)
            related_inputs.append(origin)
        elif origin['kind'] == 'owner_stall':
            stall_inputs.append(_owner_stall_input_paid(db, root, project, version, chain, packet, origin,
                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo))
        elif origin['kind'] == 'owner_no_progress':
            if origin['owner_work_id'] != packet['owner_work_id']:
                raise ValueError('owner work resumption names another owner workspace')
            known = _owner_known_step_paid(db, root, project, version, chain,
                origin['owner_work_id'], origin['step_binding'], visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
            if known['status'] != 'no_progress' or known['result_binding'] != origin['result_binding']:
                raise ValueError('owner work resumption requires its exact paid no-progress result')
            state = team_owner_work.replay(db, version, packet['owner_work_id'])
            current = next(index for index, step in enumerate(state['steps']) if step['packet'] == packet)
            if (current == 0 or state['steps'][current-1]['packet'] != known['packet']
                    or state['steps'][current-1]['result_binding'] != known['result_binding']
                    or packet['parent_step_binding'] != known['result_binding']):
                raise ValueError('owner work resumption does not follow its immediate known no-progress result')
            business = packet['current_business_request']
            decisions=[]
            if packet['stage_origin']['stage'] == 'summary':
                from app.research_lab import team_summary_work
                def summary_facts(source):
                    issued = team_dispatch_summary.require_issued(db, version, source['issued_binding'], current=False)
                    if issued['event']['evidence'] != source['evidence']:
                        raise ValueError('summary resume work collection differs from its exact issued snapshot')
                    facts = team_summary_work.returned_work_facts(db, version, source['evidence'])
                    expected = [(item['task_id'], item['work_id']) for item in
                                [*source['evidence']['items'], *source['evidence']['peer_assistance']]
                                if item['state'] == 'returned' and item['work_id'] is not None]
                    if [(fact['task_id'], fact['work_id']) for fact in facts] != expected:
                        raise ValueError('summary resume omits or adds an actual returned work')
                    for fact in facts:
                        original = work_records.work_record(db, version, fact['task_id'], fact['work_id'])
                        projection = work_records.work_projection(db, version, fact['task_id'], fact['work_id'])
                        if (original['completion']['binding'] != fact['completion_binding'] or projection['role'] != fact['role']
                                or fact['work'] != {key:value for key,value in projection.items() if key != 'source_scope'}):
                            raise ValueError('summary resume fact differs from its actual completion and submission')
                    return facts
                old_facts = summary_facts(known['packet']['current_business_request'])
                current_facts = summary_facts(business)
                seen = {(fact['task_id'], fact['work_id'], fact['completion_binding']) for fact in old_facts}
                fresh = [fact for fact in current_facts
                         if (fact['task_id'], fact['work_id'], fact['completion_binding']) not in seen]
                for fact in fresh:
                    actual_scope = work_records.work_scope(db, version, fact['work_id'])
                    if any(packet['materials'].get(ref) != value or packet['source_versions'].get(ref) != actual_scope['source_versions'][ref]
                           for ref,value in actual_scope['materials'].items()):
                        raise ValueError('summary resume omits its new work complete actual input scope')
                    _peer_update_work_proof(db, root, project, version, chain, fact['task_id'], fact['work_id'],
                                            visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
                decisions=team_summary_work.fresh_decision_facts(known['packet']['current_business_request']['evidence'],business['evidence']) if not fresh else []
                capability = team_summary_work.contract_capability(
                    known['packet']['current_business_request'], business['evidence'], target=business)
                if capability is not None:
                    decisions.append(capability)
                capability = team_summary_work.platform_capability_change(
                    known['packet'], packet.get('platform_capabilities'))
                if capability is not None:
                    decisions.append(capability)
                purpose=team_summary_work._purpose(db,version,business['evidence'],fresh,decisions=decisions)
            else:
                seen = {(task['task_id'], task['returned']['work_id']) for task in known['packet']['current_business_request']['tasks']
                        if task['returned'] is not None}
                fresh = [fact for fact in related_facts if (fact['task_id'], fact['work_id']) not in seen]
                purpose = {key: business['request'][key] for key in ('requirement', 'impact')}
            if not fresh and not decisions:
                raise ValueError('owner work resumption has no actual new related-work or accepted-decision difference')
            no_progress_inputs.append({'from': dict(step_binding=origin['step_binding'], result_binding=known['result_binding'],
                status='no_progress', safe_errors=known['safe_errors']), 'works': fresh,
                'purpose': purpose})
        else:
            raise ValueError('owner input has an unsupported actual origin')
    expected_repair = rejected_inputs[0] if len(rejected_inputs) == 1 else None
    if (len(rejected_inputs) > 1 or packet['repair_context'] != expected_repair):
        raise ValueError('owner repair context differs from its immediate actual paid rejection')
    expected_resume = no_progress_inputs[0] if len(no_progress_inputs) == 1 else None
    if (len(no_progress_inputs) > 1 or packet['work_resume_context'] != expected_resume or related_inputs != expected_related):
        raise ValueError('owner work resume context differs from its exact paid terminal and new related works')
    if len(stall_inputs) > 1 or packet.get('stall_context') != (stall_inputs[0] if stall_inputs else None):
        raise ValueError('owner stall context differs from its exact actual paid input origin')
    if packet['prior_requests'] != prior_requests:
        raise ValueError('owner context differs from its actual paid previous questions and decision uses')
    _require_tool_scope(db, root, project, version, chain, scope['materials'], visiting=visiting,
                        owner_memo=owner_memo, scope_memo=scope_memo)
    # A paid slot keeps its original wire even when its outbound encoder evolves.
    # All current-source and permission proofs above still run before this read.
    wire = _immutable_owner_messages(db, root, project, version, chain, packet, ticket)
    if wire is not None:
        return dict(messages=wire)
    # Keep the projection shape identical before and after reservation; the send
    # guard compares this exact view again once the original receipt exists.
    return dict(messages=_Provider._messages(packet))


def _immutable_owner_messages(db, root, project, version, chain, packet, ticket):
    """Read the exact ledger wire after the caller has proved the original step.

    Historical sends are facts, not inputs to the latest outbound encoder. This
    reader never supplies a wire to a new send or bypasses source/ancestry proof.
    """
    from app.research_lab import team_owner_work
    claims = specialist_rounds.history(db, ['team-owner-work', version, packet['owner_work_id']])
    exact = [row['event'] for row in claims if row['event'].get('op') == 'claim'
        and row['event'].get('ticket') == ticket]
    if len(exact) != 1 or exact[0] != dict(op='claim', packet=packet, ticket=ticket):
        raise ValueError('immutable owner wire requires its exact original journal claim')
    if (packet['project'], packet['version'], team_owner_work.ticket(packet)) != (project, version, ticket):
        raise ValueError('immutable owner wire differs from its original ticket')
    with dialogue.connection(root) as ledger:
        from app.research_lab import owner_transport_recovery
        attempt=owner_transport_recovery.resolve(ledger,project,ticket,chain=chain)
        if attempt is None:
            return None
        chain_id,grant_id,round_number=attempt['link']
        result,wire,grant=attempt['result'],attempt['wire'],attempt['grant']
        chain_budget.require_model_grant_version(ledger, chain, grant, 1, current=False)
    if (not isinstance(wire, list) or len(wire) != 2
            or any(not isinstance(message, dict) for message in wire)
            or [message.get('role') for message in wire] != ['system', 'user']
            or any(set(message) != {'role', 'content'} or not isinstance(message['content'], str) for message in wire)):
        raise ValueError('immutable owner wire has an invalid message envelope')
    expected_system = packet['instruction'] + '\nJSON Schema: ' + canonical(packet['schema'])
    body = json.loads(wire[1]['content'])
    from app.research_lab.owner_review_opinion_projection import VERSION as owner_review_version
    declared = body.get('outbound_projection_version')
    if declared in ('owner_role_review_opinions_v1', owner_review_version,
                    'owner_summary_opinions_v1', 'owner_assistance_opinions_v1'):
        if declared == 'owner_role_review_opinions_v1':
            from app.research_lab.owner_wire_v1_history import messages_v1
            expected_wire = messages_v1(packet)
        else:
            expected_wire = _Provider._messages(packet)
        if wire != expected_wire:
            raise ValueError('immutable owner review wire differs from its explicit opinion protocol')
        producer = dict(slot='owner_work', ticket=ticket, wire_hash=seal(wire))
        results = [row['event'] for row in claims if row['event'].get('op') in ('result', 'revalidated_result')
            and row['event'].get('step_binding') == packet['binding']]
        if any(row.get('producer') != producer for row in results):
            raise ValueError('immutable owner review wire differs from its recorded producer')
        return deepcopy(wire)
    original = {key: value for key, value in packet.items()
        if key not in ('instruction', 'schema', 'wire_action_schema_only', 'current_business_request')}
    if (not isinstance(body, dict) or wire[0]['content'] != expected_system
            or {key: value for key, value in body.items() if key != 'current_business_request'} != original):
        raise ValueError('immutable owner wire differs from its actual claimed packet')
    business = body.get('current_business_request')
    source = packet['current_business_request']
    if (not isinstance(business, dict) or business.get('binding') != source['binding']
            or business.get('stage', packet['stage_origin']['stage'])
                != source.get('stage', packet['stage_origin']['stage'])):
        raise ValueError('immutable owner wire names another actual business request')
    producer = dict(slot='owner_work', ticket=ticket, wire_hash=seal(wire))
    results = [row['event'] for row in claims if row['event'].get('op') in ('result', 'revalidated_result')
        and row['event'].get('step_binding') == packet['binding']]
    if any(row.get('producer') != producer for row in results):
        raise ValueError('immutable owner wire differs from its recorded producer')
    return deepcopy(wire)


def _verify_owner_work_completion(db, root, project, version, chain, receipt, *, visiting=frozenset(), owner_memo=None, scope_memo=None):
    scope = team_dispatch_summary._summary_proof_call.get()
    owned = (db.in_transaction and (
        isinstance(db, specialist_rounds._ReadSnapshot)
        and db.execute('PRAGMA query_only').fetchone()[0] == 1
        or scope is not None and scope['db'] is db))
    if not owned:
        return _verify_owner_work_completion_uncached(db, root, project, version, chain, receipt,
            visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    memo = _owner_history_memo(db, root, owner_memo)
    key = ('applied_owner_completion', project, version, chain, seal(receipt))
    if key in memo:
        return
    _verify_owner_work_completion_uncached(db, root, project, version, chain, receipt,
        visiting=visiting, owner_memo=memo, scope_memo=scope_memo)
    memo[key] = True


def _verify_owner_work_completion_uncached(db, root, project, version, chain, receipt, *, visiting=frozenset(), owner_memo=None, scope_memo=None):
    from app.research_lab import team_coordination, team_owner_work

    owner_memo = {} if owner_memo is None else owner_memo
    scope_memo = {} if scope_memo is None else scope_memo
    packet, actual = _owner_step_paid(db, root, project, version, chain,
                                     receipt['owner_work_id'], receipt['step_binding'], visiting=visiting,
                                     owner_memo=owner_memo, scope_memo=scope_memo)
    if actual != receipt or actual['application'] is None:
        raise ValueError('owner completion differs from its exact actual applied result')
    application, kind = receipt['application'], receipt['output_kind']
    if application['kind'] != kind:
        raise ValueError('owner completion has another action application')
    if kind == 'task_progress':
        if application['binding'] != receipt['result_binding']:
            raise ValueError('owner progress has no exact saved result application')
    elif kind == 'ask_role':
        origin = dict(kind='owner_stage', owner_work_id=receipt['owner_work_id'],
                      step_binding=receipt['step_binding'], stage_origin=packet['stage_origin'])
        request_id = seal([version, origin, receipt['value']])
        request = consultation.view(db, version, request_id)
        if (request is None or request['request_binding'] != application['binding']
                or request['parent_origin'] != origin or request['request'] != receipt['value']
                or request['materials'] != packet['materials'] or request['material_versions'] != packet['source_versions']):
            raise ValueError('owner AskRole has no exact actual consultation application')
        consultation.require_assignee(db, version, request_id, request['task_id'], current=False)
    elif kind == 'assign_work':
        from app.research_lab import team_work_assignment
        team_work_assignment.require_application(db, version, receipt, application['binding'])
    elif kind == 'review_work':
        from app.research_lab import team_work_review
        team_work_review.require_application(db, version, receipt, application['binding'])
    elif kind == 'stall_disposition':
        from app.research_lab import team_owner_stall as stall
        actual = stall._require_disposition(db, version, receipt['owner_work_id'], receipt['step_binding'],
            scope_memo=scope_memo, visiting=visiting)
        scope = team_owner_work._require_input_scope(db, version, packet, memo=scope_memo, visiting=frozenset())
        if (actual['receipt'] != receipt or actual['scope'] != scope or actual['row']['binding'] != application['binding']
                or actual['row']['event']['owner_result_binding'] != receipt['result_binding']
                or actual['row']['event']['value'] != receipt['value']):
            raise ValueError('owner stall disposition differs from its exact paid full-scope application')
        for step_binding in receipt['value']['attempted_steps']:
            _owner_known_step_paid(db, root, project, version, chain, receipt['owner_work_id'], step_binding,
                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    elif kind == 'business_decision':
        if packet['stage_origin']['stage'] == 'task_review':
            from app.research_lab import team_task_review
            team_task_review.require_decision_application(db, version, receipt, application['binding'])
            return
        if packet['stage_origin']['stage'] == 'supplement_review':
            from app.research_lab import team_supplement_work
            actual = team_supplement_work._require_owner_review(db, version,
                packet['activation']['source_binding'], application['binding'],
                scope_memo=scope_memo, visiting=visiting)
            scope = team_owner_work._require_input_scope(db, version, packet, memo=scope_memo, visiting=frozenset())
            if (actual['receipt'] != receipt or actual['producer'] != receipt['producer']
                    or actual['decision'] != receipt['value'] or actual['input_scope'] != scope
                    or actual['effective_origin'] != 'owner_work'
                    or actual['result_binding'] != application['binding']
                    or actual['source_snapshot']['binding'] != packet['current_business_request']['source_binding']):
                raise ValueError('supplement owner result differs from its exact paid full-scope application')
            return
        if packet['stage_origin']['stage'] == 'stalled_review':
            actual = _stalled_owner_paid_result(db, root, project, version, chain,
                packet['activation']['source_binding'], application['binding'],
                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
            if actual['receipt'] != receipt:
                raise ValueError('stalled owner application differs from its exact paid receipt')
            return
        if packet['stage_origin']['stage'] == 'peer_update_review':
            from app.research_lab import team_peer_update_work
            actual = team_peer_update_work._require_owner_review(db, version,
                packet['activation']['source_binding'], application['binding'],
                scope_memo=scope_memo, visiting=visiting)
            scope = team_owner_work._require_input_scope(db, version, packet, memo=scope_memo, visiting=frozenset())
            if (actual['receipt'] != receipt or actual['producer'] != receipt['producer']
                    or actual['decision'] != receipt['value'] or actual['input_scope'] != scope
                    or actual['effective_origin'] != 'owner_work'
                    or actual['result_binding'] != application['binding']
                    or actual['source_snapshot']['binding'] != packet['current_business_request']['source_binding']):
                raise ValueError('peer owner result differs from its exact paid full-scope business application')
            return
        if packet['stage_origin']['stage'] == 'summary':
            saved = team_dispatch_summary._saved(db, version, receipt=application['binding'])
            if saved is None:
                raise ValueError('summary owner result has no exact saved business application')
            team_dispatch_summary.require_owner_summary(db, version, saved['binding'])
            event = saved['event']
            scope = team_owner_work._require_input_scope(db, version, packet, memo=scope_memo, visiting=frozenset())
            expected = dict(owner_work_id=receipt['owner_work_id'], owner_step_binding=receipt['step_binding'],
                owner_result_binding=receipt['result_binding'], producer=receipt['producer'],
                input_scope_fingerprint=seal(scope), input_scope=scope,
                issued_binding=packet['current_business_request']['issued_binding'],
                previous_summary_receipt=packet['current_business_request']['previous_summary_receipt'])
            if any(event.get(key) != value for key,value in expected.items()):
                raise ValueError('summary owner result differs from its exact actual saved full-scope application')
            return
        if packet['stage_origin']['stage'] == 'lead':
            row = team_dispatch.require_primary_publication(db, version)
            event = row['event']
            scope = team_owner_work._require_input_scope(db, version, packet, memo=scope_memo, visiting=frozenset())
            from .research_metadata_jobs import compile_jobs
            compiled = compile_jobs(packet['question'], receipt['value'], review_version=version,
                allowed_refs=scope['materials'], historical=bool(packet.get('dependency_protocol'))
                and 'intent_confirmation' not in packet['materials'])
            if (application['binding'] != row['binding'] or event['owner_work_id'] != receipt['owner_work_id']
                    or event['owner_step_binding'] != receipt['step_binding']
                    or event['owner_result_binding'] != receipt['result_binding']
                    or event['producer'] != receipt['producer'] or event['first_reply'] != compiled
                    or event['input_scope_fingerprint'] != seal(scope)
                    or event['prepare_binding'] != packet['activation']['prepare_binding']):
                raise ValueError('lead owner result differs from its exact paid primary publication')
            return
        case = team_coordination.replay(db, version, packet['stage_origin']['case_id'])
        initial = packet['activation'].get('entry') == 'initial'
        decision_op = 'coordination_owner_decision' if initial else 'coordination_continuation_decision'
        effective_origin = 'owner_work' if initial else 'owner_continuation'
        effects = [item for item in case['continuations'] if item['owner_step_binding'] == receipt['step_binding']]
        rows = [row for row in team_dispatch._history(db, version) if row['binding'] == application['binding']
                and row['event']['op'] == decision_op]
        scope = team_owner_work._require_input_scope(db, version, packet, memo=scope_memo, visiting=frozenset())
        expected = dict(owner_work_id=receipt['owner_work_id'], owner_step_binding=receipt['step_binding'],
            continuation_binding=receipt['result_binding'], business_request_binding=packet['business_request_binding'],
            input_scope_fingerprint=seal({key: scope[key] for key in ('materials', 'source_versions')}),
            decision=receipt['value'], producer=receipt['producer'], effective_origin=effective_origin)
        if (len(effects) != 1 or len(rows) != 1
                or any(effects[0][key] != value or rows[0]['event'][key] != value for key, value in expected.items())
                or effects[0]['original_claim_binding'] != case['claim']['binding']
                or rows[0]['event']['claim_binding'] != case['claim']['binding']
                or rows[0]['event']['case_id'] != case['case_id']
                or case['effective_origin'] != effective_origin or case['effective_raw'] != receipt['value']
                or case['effective_producer'] != receipt['producer'] or case['continuation_binding'] != receipt['result_binding']):
            raise ValueError('owner business result differs from its exact actual full-scope application')
    else:
        raise ValueError('owner completion has an unsupported action')


def known_role_completion(db, root, project, version, chain, packet):
    """Read a completed original role reply; never resume tools or call a model."""
    from . import research_team_tools as tools, research_team_round as review

    role = packet['role']
    if role == 'method' and review._has_method_sdk(root, project, version, packet):
        return review.known_method_sdk_completion(root, project, version, chain, packet)
    raw = _known_reply(root, project, role, task_ticket(project, version, packet), chain)
    producer = None
    if isinstance(raw, dict) and set(raw) == {'tool_request'}:
        history = specialist_rounds.history(db, ['role_local_tools', version, role, packet['binding']])
        if not history or len(history) % 2:
            return None
        turn = len(history) // 2 - 1
        producer, messages = _tool_completion_source(db, root, project, version, chain, packet, turn)
        raw = _known_reply(root, project, producer['slot'], producer['ticket'], chain, expected_wire_hash=producer['wire_hash'])
        if raw is not None and _confirm_tool_completion(db, root, project, version, chain, packet, turn, raw) != producer:
            raise ValueError('role completion differs from its actual tool producer')
    if raw is None or not isinstance(raw, dict) or any(
            key in raw for key in ('tool_request', 'ask_role', 'task_progress', 'coordination_request')):
        return None
    return raw, producer


def interrupted_owner_receipt(db, root, project, version, packet):
    """Read only the exact paid original of a user-interrupted research round."""
    from app.research_lab import team_owner_work, team_research_rounds, owner_transport_recovery
    from app.research_lab.team_round_interruptions import intent_interruption

    state = team_owner_work.replay(db, version, packet['owner_work_id'])
    if state is None or state['state'] not in ('claimed', 'interrupted') or state['claim'] != packet:
        return None
    source = None
    if state['state'] == 'interrupted':
        source = state['context_interruption']
    elif team_research_rounds.latest_interruption(db, version, project) is None:
        with dialogue.connection(root) as metadata:
            metadata.execute('BEGIN')
            source = intent_interruption(metadata, project, packet['materials'].get('intent_confirmation'))
        if source is None:
            return None
    saved = list(team_research_rounds.rounds(db, version, project).values())
    current = saved[-1] if saved and saved[-1]['interruption'] else None
    ticket = team_owner_work.ticket(packet)
    with dialogue.connection(root) as ledger:
        attempt = owner_transport_recovery.resolve(ledger, project, ticket)
    if attempt is None:
        return None
    if attempt['result'].get('status') != 'returned':
        return None
    chain = attempt['link'][0]
    projected = _owner_work_projection(db, root, project, version, chain, packet, ticket, for_send=False)
    wire = _Provider._messages(projected)
    raw = _known_reply(root, project, 'owner_work', ticket, chain, expected_wire_hash=seal(attempt['wire']))
    if raw is None:
        return None
    if state['state'] == 'interrupted':
        disposition = state['interruption']
    else:
        disposition = dict(round_id=current['round_id'] if current else None,
            interruption_binding=current['interruption']['binding'] if current else seal(source),
            ticket=ticket, chain_id=chain, grant_id=attempt['grant']['grant_id'],
            wire_hash=seal(wire), result_hash=seal(attempt['result']), raw_hash=seal(raw))
    if (disposition['grant_id'] != attempt['grant']['grant_id'] or disposition['chain_id'] != chain
            or disposition['ticket'] != ticket or disposition['wire_hash'] != seal(wire)
            or disposition['result_hash'] != seal(attempt['result']) or disposition['raw_hash'] != seal(raw)):
        raise ValueError('interrupted owner original transport record changed')
    return raw, disposition, source


def superseded_owner_disposition(db, root, project, version, packet, raw):
    """Verify a paid late coordination reply without applying its obsolete decision."""
    from app.research_lab import team_coordination, team_owner_work, owner_transport_recovery

    if packet['stage_origin']['stage'] != 'coordination':
        return None
    case = team_coordination.replay(db, version, packet['stage_origin']['case_id'])
    if not case['superseded']:
        return None
    ticket = team_owner_work.ticket(packet)
    with dialogue.connection(root) as ledger:
        attempt = owner_transport_recovery.resolve(ledger, project, ticket)
    if attempt is None:
        raise ValueError('superseded owner reply lacks its original transport attempt')
    chain = attempt['link'][0]
    projected = _owner_work_projection(db, root, project, version, chain, packet, ticket, for_send=False)
    wire = _Provider._messages(projected)
    if _known_reply(root, project, 'owner_work', ticket, chain, expected_wire_hash=seal(attempt['wire'])) != raw:
        raise ValueError('superseded owner reply differs from its exact paid response')
    requester = case['request']['task_id']
    superseding = None
    for row in reversed(team_dispatch._history(db, version)):
        event = row['event']
        if event['op'] not in ('coordination_owner_decision', 'coordination_continuation_decision',
                                'coordination_decision', 'coordination_repair_decision'):
            continue
        decision = event['decision']
        affected = ({item['task_id'] for item in decision['dependencies']}
                    | set(decision['task_order']) | set(decision['stopped_task_ids']) | {event['task_id']})
        if event['case_id'] != case['case_id'] and requester in affected:
            superseding = row
            break
    if superseding is None:
        raise ValueError('superseded owner reply needs the actual replacing decision')
    event = superseding['event']
    if 'owner_work_id' in event:
        receipt = team_owner_work.require_result(db, version, event['owner_work_id'], event['owner_step_binding'])
        _verify_owner_work_completion(db, root, project, version, chain, receipt)
    else:
        replacement = team_coordination.replay(db, version, event['case_id'])
        verify_coordination_completion(root, project, version, chain, replacement['claim'], replacement['effective_raw'])
    return dict(ticket=ticket, chain_id=chain, grant_id=attempt['grant']['grant_id'], wire_hash=seal(wire),
        result_hash=seal(attempt['result']), case_id=case['case_id'],
        requester_state=team_dispatch.status(db, version)['tasks'][requester]['state'],
        superseded_reason=case['superseded_reason'], superseding_binding=superseding['binding'])


def verify_owner_work_completion(root, project, version, chain, receipt):
    """Prove one applied owner result from its actual original paid wire, without sends."""
    _, _, current, path = _scope(root, project)
    if current != version:
        raise ValueError('owner completion is outside the current review')
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        _verify_owner_work_completion(db, root, project, version, chain, receipt)


def verify_summary_completion(root, project, version, chain, saved_receipt):
    """Read a real saved summary and prove its own actual owner ticket; never send."""
    _, _, current, path = _scope(root, project)
    if current != version:
        raise ValueError('summary completion is outside the current review')
    from app.research_lab import team_owner_work
    with specialist_rounds.read_snapshot(path) as db, team_dispatch_summary.proof_scope(db):
        saved = team_dispatch_summary.require_owner_summary(db, version, saved_receipt)
        event = saved['event']
        receipt = team_owner_work.require_result(db, version, event['owner_work_id'], event['owner_step_binding'])
        _verify_owner_work_completion(db, root, project, version, chain, receipt)


def coordination_repair_ticket(project, version, packet):
    return seal(["precompute_team_repair", project, version, packet["stage"],
                 packet["request_binding"], packet["binding"]])


def role_repair_ticket(project, version, packet):
    return seal(["precompute_team_repair", project, version, packet["stage"],
                 packet["request_binding"], packet["binding"]])


def stalled_review_ticket(project, version, packet):
    return seal(['precompute_team_stalled_review', project, version, packet['source'], packet['binding']])


def stalled_review_repair_ticket(project, version, packet):
    return seal(['precompute_team_repair', project, version, 'stalled_review', packet['request_binding'], packet['binding']])


def peer_update_review_ticket(project, version, packet):
    return seal(['precompute_peer_update_review', project, version, packet['phase'], packet['source'],
                 packet['new_work_id'], packet['binding']])


def peer_update_repair_ticket(project, version, packet):
    return seal(['precompute_team_repair', project, version, 'peer_update_review', packet['request_binding'], packet['binding']])


def _require_tool_scope(db, root, project, version, chain, materials, *, visiting=frozenset(),
                        owner_memo=None, scope_memo=None):
    from . import research_team_tools as tools

    owner_memo = {} if owner_memo is None else owner_memo
    scope_memo = {} if scope_memo is None else scope_memo
    tool_sources = []
    for ref, value in materials.items():
        if ref.startswith('submission:'):
            from app.research_lab import team_submission_source
            source = team_submission_source.require_source(db, version, ref)
            if source['event']['value'] != value:
                raise ValueError('public submission differs from its exact published version')
        if ref == 'work_contract':
            from app.research_lab import team_contract_continuation
            source = team_contract_continuation.require_registered_source(db, version)
            permission = team_contract_continuation.require_authority(db, root, project, version,
                source['permission_binding'])
            if source['value'] != value or permission['event']['scope']['chain_id'] != chain:
                raise ValueError('work contract differs from its actual same-scope permission')
            from app.research_lab import team_owner_work
            prior = team_dispatch_summary.require_owner_summary(db, version, source['previous_summary_receipt'])['event']
            receipt = team_owner_work.require_result(db, version, prior['owner_work_id'], prior['owner_step_binding'])
            _verify_owner_work_completion(db, root, project, version, chain, receipt,
                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        if ref.startswith('supplement/'):
            from app.research_lab import team_supplement_dispatch
            source = team_supplement_dispatch.require_registered_source(db, version, ref)
            if source['value'] != value:
                raise ValueError('supplement material differs from its exact approved source')
            _supplement_owner_source_paid(db, root, project, version, chain, source['source_binding'],
                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        if ref.startswith('peer:'):
            if ref in visiting:
                raise ValueError('cyclic peer material provenance')
            request = consultation.view(db, version, ref.removeprefix('peer:'))
            if request is None or request['answer'] is None or canonical(request['answer']['reply']) != value:
                raise ValueError('peer material differs from its actual answering submission')
            scope = consultation.answer_scope(db, version, request['request_id'])
            task_id = request['answer']['task_id']
            identity = ('assistance', task_id, request['answer']['binding'])
            if identity in visiting:
                raise ValueError('cyclic peer answering identity')
            job = team_dispatch.status(db, version)['tasks'][task_id]
            verify_peer_origin(db, root, project, version, chain, job, current=False,
                               visiting=visiting | {ref, identity}, owner_memo=owner_memo, scope_memo=scope_memo)
            _verify_peer_answer(db, root, project, version, chain, request,
                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
            _require_tool_scope(db, root, project, version, chain, scope['materials'],
                                visiting=visiting | {ref, identity}, owner_memo=owner_memo, scope_memo=scope_memo)
        if ref.startswith(('tool:', 'prototype:')):
            proof = tools._prove_source(db, version, ref)
            source = proof.event
            if source['value'] != value:
                raise ValueError('role tool evidence differs from the registered source')
            result = json.loads(source['value'])
            if proof.lookup is not None:
                tools._require_current_source(db, root, version,
                    dict(project=project, chain=chain, round_number=1, review_version=version), proof)
            else:
                _require_current_tool_result(db, root, project, version, chain, result)
            tool_sources.append(proof)
    return tuple(tool_sources)


def _require_current_task_materials(db, root, project, version, chain, sent):
    """Check registered inputs and current use rights for an applied assignment."""
    state = team_dispatch.status(db, version)
    job = state['tasks'][sent['task_id']]
    for parent_id in job['depends_on']:
        if team_dispatch.dependency_status(job, state['tasks'][parent_id], parent_id) != 'returned':
            raise ValueError('current task dependency is no longer ready')
    assigned = json.loads(sent['task']['assignment'])
    if ('dependency_bindings' in assigned
            and assigned['dependency_bindings'] != team_dispatch.dependency_bindings(job, state['tasks'])):
        raise ValueError('current task dependency version changed')
    materials = sent['task']['materials']
    team_dispatch.roles._require_current(db, sent['task'])
    _require_current_registered_materials(db, root, project, version, chain, materials,
        recipient_task_id=sent['task_id'])


def _require_current_registered_materials(db, root, project, version, chain, materials, *, recipient_task_id=None):
    from . import research_team_tools as tools
    scope = dict(project=project, chain=chain, round_number=1, review_version=version)
    tool_sources = []
    for ref, value in materials.items():
        if ref.startswith('submission:'):
            from app.research_lab import team_submission_source
            source = team_submission_source.require_source(db, version, ref,
                recipient_task_id=recipient_task_id, current=True)
            if source['event']['value'] != value:
                raise ValueError('current public submission changed')
        elif ref.startswith('peer:'):
            reply = consultation.view(db, version, ref.removeprefix('peer:'))
            if reply is None or reply['answer'] is None or canonical(reply['answer']['reply']) != value:
                raise ValueError('current peer material changed')
        elif ref == 'work_contract':
            from app.research_lab import team_contract_continuation
            source = team_contract_continuation.require_registered_source(db, version)
            permission = team_contract_continuation.require_authority(db, root, project, version,
                source['permission_binding'])
            if source['value'] != value or permission['event']['scope']['chain_id'] != chain:
                raise ValueError('current work contract permission changed')
        elif ref.startswith(('tool:', 'prototype:')):
            proof = tools._prove_source(db, version, ref)
            if proof.event['value'] != value:
                raise ValueError('current tool evidence changed')
            if proof.lookup is not None:
                tools._require_current_source(db, root, version, scope, proof)
            else:
                _require_current_tool_result(db, root, project, version, chain, json.loads(value))
            tool_sources.append(proof)
    return tuple(tool_sources)


def _frozen_role_receipt_wire(root, project, slot, ticket, chain, wire_hash):
    """Locate original input by its paid identity, without running today's renderer."""
    with dialogue.connection(root) as ledger:
        row = ledger.execute(
            "SELECT r.input_document FROM model_receipts r JOIN model_grants g USING(grant_id) "
            "JOIN chain_model_links l ON l.grant_id=r.grant_id AND l.request_key=r.request_key "
            "WHERE l.project_id=? AND l.chain_id=? AND r.request_key=? "
            "AND json_extract(g.document,'$.purpose')=? "
            "AND json_extract(g.document,'$.packet_hash')=? LIMIT 1",
            (project,chain,ticket,'precompute_team:'+slot,wire_hash)).fetchone()
    if row is None:
        raise ValueError('original role receipt input is unavailable')
    wire = json.loads(row[0])
    if seal(wire) != wire_hash:
        raise ValueError('original role receipt input changed')
    return wire


def _require_frozen_role_reply(root, project, chain, producer, raw, *, format_diagnostic=False):
    wire = _frozen_role_receipt_wire(root,project,producer['slot'],producer['ticket'],chain,producer['wire_hash'])
    if format_diagnostic or isinstance(raw,dict) and set(raw)=={'provider_format_rejection'}:
        require_format_rejection(root,project,producer['slot'],producer['ticket'],wire,chain,raw)
    elif _known_reply(root,project,producer['slot'],producer['ticket'],chain,
                      expected_wire_hash=producer['wire_hash']) != raw:
        raise ValueError('role rejection differs from its exact paid response')
    return wire


def _repair_application_record(db, subject, binding):
    row = db.execute('SELECT body FROM specialist_rounds WHERE subject=? AND binding=?',
                     (seal(subject),binding)).fetchone()
    if row is None:
        raise ValueError('repair application has no exact registered original')
    body = json.loads(row[0])
    if seal(body)!=binding or body['decision']['subject']!=subject:
        raise ValueError('repair application original changed')
    return body['event']


def _require_frozen_repair_contract(sent, base, project, version):
    scope = base['source_scope']
    if (base.get('project')!=project or base.get('version')!=version
            or base['task_id']!=sent['task_id'] or base['role']!=sent['role']
            or base['kind']!=sent['request']['kind']
            or base['request_binding']!=sent['request']['binding']
            or base['origin_ticket']!=task_ticket(project,version,sent['request'])
            or base['materials']!=dict(sent['task']['materials'],**{ref:value['value'] for ref,value in scope.items()})
            or base['source_versions']!=dict(sent['source_versions'],**{ref:value['version'] for ref,value in scope.items()})):
        raise ValueError('repair contract differs from its exact original task and source scope')
    packet = base['reply_packet']
    inputs = packet['inputs'].get('task',packet['inputs'])
    if (packet['role']!=sent['role'] or inputs['question_version']!=sent['task']['binding']
            or inputs['question']!=sent['task']['question'] or inputs['materials']!=base['materials']
            or seal({key:value for key,value in packet.items() if key!='binding'})!=packet['binding']):
        raise ValueError('repair parser differs from its frozen original task and material domain')


def _require_repair_checkpoint(db, version, sent, base, receipt, binding, progress_binding, progress, authored):
    checkpoint = _repair_application_record(db,team_dispatch._subject(version),binding)
    notebook = team_dispatch.status(db,version)['notebook']
    note = _repair_application_record(db,team_dispatch.ws._subject(notebook),progress_binding)
    if (checkpoint['op']!='checkpoint' or checkpoint.get('action_receipt')!=receipt
            or checkpoint['task_id']!=receipt['task_id'] or checkpoint['role']!=sent['role']
            or checkpoint['binding']!=receipt['origin_request_binding'] or checkpoint['progress']!=progress
            or checkpoint['progress_binding']!=progress_binding or checkpoint['source_scope']!=base['source_scope']
            or 'authored_changes' in checkpoint and checkpoint['authored_changes']!=authored
            or note['op']!='progress' or note.get('action_receipt')!=receipt or note['progress']!=progress
            or note['task_id']!=receipt['task_id'] or note['role']!=sent['role']
            or note['request_binding']!=receipt['origin_request_binding'] or note['target']!='task/'+receipt['task_id']
            or note['source_scope']!=base['source_scope'] or note['source_versions']!=sent['source_versions']):
        raise ValueError('repaired action differs from its exact applied checkpoint')
    return checkpoint


def _require_current_role_repair_state(db, version, evidence, state, sent):
    """Check current work and the exact last applied summary, without proving old decisions."""
    from app.research_lab import team_owner_work
    job = state['tasks'].get(evidence['task_id'])
    if (job is None or job['state']!='failed' or job.get('binding')!=evidence['request_binding']
            or job['role']!=evidence['role'] or job['kind']!=evidence['kind']):
        raise ValueError('role repair is no longer awaiting its original failed step')
    for parent_id in job['depends_on']:
        if team_dispatch.dependency_status(job,state['tasks'][parent_id],parent_id)!='returned':
            raise ValueError('role repair dependency is no longer ready')
    assigned = json.loads(sent['task']['assignment'])
    if ('dependency_bindings' in assigned
            and assigned['dependency_bindings']!=team_dispatch.dependency_bindings(job,state['tasks'])):
        raise ValueError('role repair dependency version changed')
    team_dispatch.roles._require_current(db,sent['task'])
    notebook = team_dispatch.ws.view(db,state['notebook'])
    if any(notebook['sources'].get(ref)!=value or notebook['source_versions'].get(ref)!=sent['source_versions'][ref]
           for ref,value in sent['task']['materials'].items()):
        raise ValueError('role repair original task materials changed')
    if evidence['kind']=='assistance':
        request = consultation.view(db,version,job['request_id'])
        if (request is None or request['active_task_id']!=job['task_id']
                or evidence['request_id']!=job['request_id']
                or evidence['parent_task_id']!=job['parent_task_id']
                or request['parent_origin']!=job['parent_origin']):
            raise ValueError('role repair helper is no longer the active assignee')
        parent = job['parent_origin']
        if parent['kind']=='owner_stage':
            owner = team_owner_work.replay(db,version,parent['owner_work_id'])
            if (owner is None or owner['project']!=evidence['project']
                    or owner['stage_origin']!=parent['stage_origin']
                    or owner['state'] in ('completed','superseded','interrupted')):
                raise ValueError('role repair helper no longer has an active owner recipient')
    row = db.execute('SELECT binding,body FROM specialist_rounds WHERE subject=? ORDER BY seq DESC LIMIT 1',
                     (seal(team_dispatch_summary._subject(version)),)).fetchone()
    if row is None:
        return
    summary = json.loads(row[1])
    if seal(summary)!=row[0] or summary['decision']['subject']!=team_dispatch_summary._subject(version):
        raise ValueError('role repair summary original changed')
    event = summary['event']
    subject = team_owner_work._subject(version,event['owner_work_id'])
    applied = db.execute("SELECT binding,body FROM specialist_rounds WHERE subject=? "
                         "AND json_extract(body,'$.event.op')='application' "
                         "AND json_extract(body,'$.event.step_binding')=? LIMIT 2",
                         (seal(subject),event['owner_step_binding'])).fetchall()
    if len(applied)!=1:
        raise ValueError('role repair summary has no exact applied owner review')
    application = json.loads(applied[0][1])
    if (seal(application)!=applied[0][0] or application['decision']['subject']!=subject
            or application['event']['application']!=dict(kind='business_decision',binding=row[0])):
        raise ValueError('role repair summary differs from its applied owner review')
    scope = seal(team_dispatch._subject(version))
    reviewed = db.execute('SELECT seq FROM specialist_rounds WHERE subject=? AND binding=?',
                          (scope,event['evidence']['round_head'])).fetchone()
    original = db.execute("SELECT seq FROM specialist_rounds WHERE subject=? "
                          "AND json_extract(body,'$.event.op')='dispatch' "
                          "AND json_extract(body,'$.event.task_id')=? "
                          "AND json_extract(body,'$.event.request.binding')=? LIMIT 2",
                          (scope,evidence['task_id'],evidence['request_binding'])).fetchall()
    if reviewed is None or len(original)!=1 or original[0][0]<=reviewed[0]:
        raise ValueError('reviewed role step is no longer awaiting repair')


def _require_current_tool_result(db, root, project, version, chain, result):
    from . import research_team_tools as tools
    proof = team_dispatch_summary._summary_proof_call.get()
    if (result.get('operation') == 'library_metadata' and result.get('status') == 'available'
            and isinstance(db, specialist_rounds._ReadSnapshot)):
        db._metadata_proof_dependencies = True
    if (result.get('operation') == 'library_metadata' and result.get('status') == 'available'
            and proof is not None and proof['db'] is db and db.in_transaction):
        from app.research_lab import library_metadata
        source_root = library_metadata._source_root()
        key = ('library_metadata', str(Path(root).resolve()), str(source_root),
               project, version, chain, seal(result))
        proof['metadata_results'].setdefault(key, (source_root, deepcopy(result)))
        return
    tools.require_current_result(root, dict(project=project, chain=chain,
        round_number=1, review_version=version), result)


def _verify_peer_answer(db, root, project, version, chain, request, *, visiting=frozenset(),
                        owner_memo=None, scope_memo=None):
    """A registered peer work item cannot substitute for its actual paid final reply."""
    from . import research_team_tools as tools

    owner_memo = _owner_history_memo(db, root, owner_memo)
    scope_memo = {} if scope_memo is None else scope_memo
    answer = request['answer']
    identity = ('assistance', answer['task_id'], answer['binding'])
    if 'peer:' + request['request_id'] in visiting or identity in visiting:
        raise ValueError('cyclic peer answering provenance')
    proof_scope = team_dispatch_summary._summary_proof_call.get()
    owned = (db.in_transaction and (
        isinstance(db, specialist_rounds._ReadSnapshot) and db.execute('PRAGMA query_only').fetchone()[0] == 1
        or proof_scope is not None and proof_scope['db'] is db))
    completed_key = ('completed_peer_answer', str(Path(root).resolve()), project, version, chain, seal(request))
    if owned and owner_memo.get(completed_key) is True:
        return
    rows = team_dispatch._history(db, version)
    sent = next((row['event'] for row in rows if row['event']['op'] == 'dispatch'
                 and row['event']['task_id'] == answer['task_id']
                 and row['event']['request']['binding'] == answer['binding']), None)
    notebook = team_dispatch.ws.view(db, team_dispatch.status(db, version)['notebook'])
    work = notebook['work'].get(answer['work_id'])
    if (sent is None or sent['request']['kind'] != 'assistance' or work is None
            or work['packet'] != sent['task'] or work['raw']['receipt']['raw'] != answer['reply']):
        raise ValueError('peer answer has no exact actual producing task and work')
    _verify_helper_action_origin(db, root, project, version, chain, sent,
        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    _verify_peer_revision_origin(db, root, project, version, chain, sent,
        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    producer = work['raw'].get('producer')
    role, packet = sent['role'], sent['request']
    if producer is None:
        messages = tools.messages(role, packet)
        if _known_reply(root, project, role, task_ticket(project, version, packet), chain) != answer['reply']:
            raise ValueError('peer answer lacks its exact paid final reply')
    elif producer['slot'] == 'method_harness':
        if _confirm_method_harness_completion(db, root, project, version, chain, packet, producer['sdk_step'], answer['reply'],
                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo) != producer:
            raise ValueError('peer answer differs from actual SDK producer')
    elif producer['slot'] == 'tool_' + role:
        if _confirm_tool_completion(db, root, project, version, chain, packet, producer['tool_turn'], answer['reply'],
                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo) != producer:
            raise ValueError('peer answer differs from its exact paid tool final reply')
    elif producer['slot'] == 'repair_' + role or producer['slot'] == 'repair_method_sdk' and role == 'method':
        _verify_role_repair_completion(db, root, project, version, chain, answer['task_id'], answer['binding'], answer['reply'], producer,
            visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    else:
        raise ValueError('peer answer has an unsupported actual producer')
    if owned:
        owner_memo[completed_key] = True


def verify_peer_origin(db, root, project, version, chain, task, *, current=False, visiting=frozenset(),
                       owner_memo=None, scope_memo=None):
    owner_memo = {} if owner_memo is None else owner_memo
    scope_memo = {} if scope_memo is None else scope_memo
    request = consultation.view(db, version, task["request_id"])
    if request is None:
        raise ValueError("assistance has no exact peer request")
    assignee = consultation.require_assignee(db, version, task['request_id'], task['task_id'], current=current)
    if (assignee['task_id'] != task['task_id'] or assignee['request_id'] != task['request_id']
            or assignee['parent_task_id'] != task['parent_task_id']):
        raise ValueError('assistance differs from its exact request assignee')
    if assignee['origin_kind'] == 'request':
        if (request['task_id'] != task['task_id'] or assignee['origin_binding'] != request['request_binding']
                or assignee['creator'] is not None or assignee['application_binding'] is not None):
            raise ValueError('initial assistance differs from its actual original ask registration')
    elif assignee['origin_kind'] == 'owner_reassignment':
        if (assignee['creator'] != task['creator'] or assignee['application_binding'] != task['creator_application']):
            raise ValueError('reassigned assistance differs from its exact owner registration')
        _verify_successor_origin(db, root, project, version, chain, task['task_id'])
        if current and task['parent_origin']['kind'] == 'owner_stage':
            _verify_current_owner_helper_wait(db,root,project,version,chain,task['task_id'],
                visiting=visiting,owner_memo=owner_memo,scope_memo=scope_memo)
    else:
        raise ValueError('assistance assignee has an unsupported origin')
    parent = request['parent_origin']
    if parent != task['parent_origin'] or assignee['parent_origin'] != parent:
        raise ValueError('assistance differs from its explicit requesting origin')
    if parent['kind'] == 'owner_stage':
        packet, receipt = _owner_step_paid(db, root, project, version, chain,
            parent['owner_work_id'], parent['step_binding'], visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        if (request['parent_task_id'] is not None or request['parent_binding'] != parent['step_binding']
                or parent['stage_origin'] != packet['stage_origin'] or receipt['output_kind'] != 'ask_role'
                or receipt['value'] != request['request']
                or receipt['application'] != dict(kind='ask_role', binding=request['request_binding'])
                or packet['materials'] != request['materials']
                or packet['source_versions'] != request['material_versions']
                or request['origin_tool_turn'] is not None or request['action_receipt'] is not None):
            raise ValueError('owner assistance differs from its exact actual paid AskRole and full scope')
        _require_tool_scope(db, root, project, version, chain, request['materials'], visiting=visiting,
                            owner_memo=owner_memo, scope_memo=scope_memo)
        return
    if parent != dict(kind='task', task_id=request['parent_task_id'], parent_binding=request['parent_binding']):
        raise ValueError('peer task origin differs from its actual parent step')
    rows = team_dispatch._history(db, version)
    sent = next((row["event"] for row in rows if row["event"]["op"] == "dispatch"
                 and row["event"]["task_id"] == request["parent_task_id"]
                 and row["event"]["request"]["binding"] == request["parent_binding"]), None)
    if sent is None:
        raise ValueError("peer origin differs from its frozen parent scope")
    _verify_parent_dispositions(db, root, project, version, chain, sent, owner_memo=owner_memo, scope_memo=scope_memo)
    _verify_peer_revision_origin(db, root, project, version, chain, sent)
    expected_materials, expected_versions, tool_turn = consultation.origin_scope(
        db, version, sent, tool_turn=request['origin_tool_turn'])
    if (expected_materials != request['materials'] or expected_versions != request['material_versions']
            or tool_turn != request['origin_tool_turn']):
        raise ValueError('peer origin differs from its actual consumed tool scope')
    state = team_dispatch._state(rows)
    notebook = team_dispatch.ws.view(db, state["notebook"])
    if any(notebook["source_versions"].get(ref) != version_ref
           for ref, version_ref in request["material_versions"].items()):
        raise ValueError("peer origin material version changed")
    packet, role = sent["request"], sent["role"]
    messages = packet["messages"]
    from . import research_team_tools as tools
    _require_tool_scope(db, root, project, version, chain, expected_materials, visiting=visiting,
                        owner_memo=owner_memo, scope_memo=scope_memo)
    if request['action_receipt'] is not None:
        receipt = request['action_receipt']
        if (receipt['action_kind'] != 'ask_role' or receipt['task_id'] != request['parent_task_id']
                or receipt['origin_request_binding'] != request['parent_binding']):
            raise ValueError('repaired peer request differs from its actual parent action')
        _verify_action_repair_completion(db, root, project, version, chain, receipt, request['request'])
        return
    local_tools = role in team_dispatch.TARGET
    if local_tools:
        messages = tools.messages(role, packet)
    raw = _known_reply(root, project, role, task_ticket(project, version, packet), chain)
    expected = {"ask_role": request["request"]}
    protocol = team_dispatch.roles.peer_protocol(sent['task'])
    progress_protocol = json.loads(sent['task']['assignment']).get('progress_protocol')
    sdk_producer = _method_harness_action_producer(db, root, project, version, chain, sent, expected,
        normalize=lambda value: consultation.normalize_reply(value, expected_materials, protocol, progress_protocol=progress_protocol))
    if sdk_producer is not None:
        if sdk_producer['source_scope'] != tools.consumed_sources(db, version, packet['task_id'], packet['binding'], request['origin_tool_turn']):
            raise ValueError('peer SDK request differs from exact consumed evidence')
        return
    if request['origin_tool_turn'] is None and consultation.normalize_reply(raw, expected_materials, protocol, progress_protocol=progress_protocol) == expected:
        return
    if local_tools and request['origin_tool_turn'] is not None:
        turn = request['origin_tool_turn']
        consumed = tools.consumed_history(db, version, packet["task_id"], packet["binding"], turn)
        messages = tools.messages(role, packet, consumed,
                                  reply_packet=tools.completion_packet(db, version, sent, turn))
        ticket = seal(["precompute_team_tool", project, version, role, packet["binding"], turn])
        tool_raw = _known_reply(root, project, "tool_" + role, ticket, chain)
        if consultation.normalize_reply(tool_raw, expected_materials, protocol, progress_protocol=progress_protocol) == expected:
            return
    raise ValueError("peer request lacks its actual bound model reply")


def _verify_coordination_origin(db, root, project, version, chain, record):
    """Prove who requested coordination without broadening that role's visible scope."""
    request = record["request"]
    sent = next((row["event"] for row in team_dispatch._history(db, version)
                 if row["event"]["op"] == "dispatch" and row["event"]["task_id"] == request["task_id"]
                 and row["event"]["request"]["binding"] == request["binding"]), None)
    if sent is None:
        raise ValueError("coordination origin has no exact original role request")
    _verify_parent_dispositions(db, root, project, version, chain, sent)
    _verify_peer_revision_origin(db, root, project, version, chain, sent)
    materials, versions, turn = consultation.origin_scope(
        db, version, sent, tool_turn=request["origin_tool_turn"])
    if (materials != request["materials"] or versions != request["source_versions"]
            or turn != request["origin_tool_turn"]):
        raise ValueError("coordination origin differs from its actual consumed source scope")
    notebook = team_dispatch.ws.view(db, team_dispatch.status(db, version)["notebook"])
    if any(notebook["sources"].get(ref) != value or notebook["source_versions"].get(ref) != versions[ref]
           for ref, value in materials.items()):
        raise ValueError("coordination original source changed")
    _require_tool_scope(db, root, project, version, chain, materials)
    if request['action_receipt'] is not None:
        receipt = request['action_receipt']
        if (receipt['action_kind'] != 'coordination_request' or receipt['task_id'] != request['task_id']
                or receipt['origin_request_binding'] != request['binding']):
            raise ValueError('repaired coordination request differs from its original task action')
        _verify_action_repair_completion(db, root, project, version, chain, receipt, request['request'])
        return
    role, packet = sent["role"], sent["request"]
    expected = {"coordination_request": request["request"]}
    from . import research_team_tools as tools
    sdk_producer = _method_harness_action_producer(db, root, project, version, chain, sent, expected)
    if sdk_producer is not None:
        if sdk_producer['source_scope'] != tools.consumed_sources(db, version, sent['task_id'], packet['binding'], turn):
            raise ValueError('coordination SDK request differs from exact consumed evidence')
        return
    if turn is not None:
        producer = _confirm_tool_completion(db, root, project, version, chain, packet, turn, expected)
        if producer["source_scope"] != tools.consumed_sources(db, version, sent["task_id"], packet["binding"], turn):
            raise ValueError("coordination tool origin differs from its paid producer")
    else:
        messages = (tools.messages(role, packet) if role in team_dispatch.TARGET else packet["messages"])
        if _known_reply(root, project, role, task_ticket(project, version, packet), chain) != expected:
            raise ValueError("coordination request lacks its actual bound model reply")


def _coordination_projection(db, root, project, version, chain_id, packet, ticket, *, statuses, for_send=True):
    from app.research_lab import team_coordination

    chain = chain_budget.project_status(root, project)["chain"]
    if (not chain or chain["chain_id"] != chain_id or not chain.get("team_authorization")
            or chain["root_project"] != project):
        raise ValueError("current project team authorization required for coordination")
    if packet.get("version") != version or ticket != coordination_ticket(project, version, packet):
        raise ValueError("coordination ticket differs from its project, version or claim")
    record = team_coordination.replay(db, version, packet["case_id"])
    if record["status"] not in statuses or record["claim"] != packet:
        raise ValueError("coordination has no exact frozen claim in the required state")
    request, requester = record["request"], packet["requester"]
    if (packet["origin_request_binding"] != record["request_binding"]
            or requester["task_id"] != request["task_id"] or requester["binding"] != request["binding"]):
        raise ValueError("coordination claim differs from its original requester")
    team_coordination.require_current_claim(db, version, packet, current=for_send)
    _verify_coordination_origin(db, root, project, version, chain_id, record)
    _require_tool_scope(db, root, project, version, chain_id, packet["materials"])
    for task in packet["tasks"]:
        _require_tool_scope(db, root, project, version, chain_id,
                            {ref: source["value"] for ref, source in task["source_scope"].items()})
    return packet


def verify_coordination_completion(root, project, version, chain, packet, raw):
    """Verify an applied lead decision's exact paid receipt; never authorize or send."""
    from app.research_lab import team_coordination

    _, _, current, path = _scope(root, project)
    if current != version:
        raise ValueError("coordination completion is outside the current review")
    ticket = coordination_ticket(project, version, packet)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        projected = _coordination_projection(db, root, project, version, chain, packet, ticket,
                                             statuses=("applied",), for_send=False)
        record = team_coordination.replay(db, version, packet["case_id"])
        if record['effective_origin'] in ('owner_continuation', 'owner_work'):
            from app.research_lab import team_owner_work
            effects = record['continuations']
            if len(effects) != 1:
                raise ValueError('coordination has no unique actual owner continuation')
            receipt = team_owner_work.require_result(db, version, effects[0]['owner_work_id'], effects[0]['owner_step_binding'])
            if record['effective_raw'] != raw or receipt['value'] != raw:
                raise ValueError('coordination differs from its actual owner continuation reply')
            _verify_owner_work_completion(db, root, project, version, chain, receipt)
        elif record["repair_binding"] is None:
            if (record["raw"] != raw or
                    _known_reply(root, project, "coordination", ticket, chain) != raw):
                raise ValueError("coordination completion lacks its exact paid original reply")
        else:
            from app.research_lab import team_rejection

            family = team_rejection.replay(db, version, "coordination", packet["binding"])
            matches = [item for item in family["claims"] if item["packet"]["binding"] == record["repair_binding"]] if family else []
            if len(matches) != 1:
                raise ValueError("effective coordination has no exact repair claim")
            repair = matches[0]
            results = [row["event"] for row in team_rejection.history(db, version, "coordination", packet["binding"])
                       if row["event"]["op"] == "result" and row["event"]["claim_binding"] == record["repair_binding"]]
            expected_producer = dict(slot="repair_coordination", ticket=repair["ticket"],
                                     wire_hash=seal(_Provider._messages(repair["packet"])))
            if (len(results) != 1 or results[0]["status"] != "accepted" or results[0]["raw"] != raw
                    or record["effective_raw"] != raw or record["decision"] != raw
                    or results[0]["producer"] != expected_producer or record["effective_producer"] != expected_producer):
                raise ValueError("effective coordination differs from its accepted repair producer")
            projected = _coordination_repair_projection(db, root, project, version, chain,
                                                         repair["packet"], repair["ticket"], for_send=False)
            if _known_reply(root, project, "repair_coordination", repair["ticket"], chain, expected_wire_hash=expected_producer['wire_hash']) != raw:
                raise ValueError("coordination repair completion lacks its exact paid original reply")


def _verify_rejection_producer(db, root, project, version, chain, record, rejection, base_request, *, stage, request_binding, visiting=frozenset(), owner_memo=None, scope_memo=None):
    """Check local rejected raw against its paid wire; never project that raw outward."""
    from app.research_lab import team_rejection

    seen = set()
    while True:
        if rejection["binding"] in seen:
            raise ValueError("cyclic repair ancestry")
        seen.add(rejection["binding"])
        producer = rejection["producer"]
        slot, ticket = producer["slot"], producer["ticket"]
        ancestor = None
        role_stage = stage in ("primary", "assistance", "task_action")
        origin_slot = (base_request["origin_producer"]["slot"] if role_stage else
                       'review_stalled' if stage == 'stalled_review' else
                       'review_peer_update' if stage == 'peer_update_review' else stage)
        repair_slot = "repair_" + (base_request["role"] if role_stage else stage)
        if slot == origin_slot:
            original = base_request
            original_ticket = seal(["precompute_team", project, version, stage])
            if stage == "coordination":
                from app.research_lab import team_coordination

                case = team_coordination.replay(db, version, base_request["case_id"])
                original = case["claim"]
                if (original is None or original["binding"] != request_binding
                        or base_request["original_claim_binding"] != request_binding or rejection["raw"] != case["raw"]):
                    raise ValueError("coordination rejection differs from its original case")
                _verify_coordination_origin(db, root, project, version, chain, case)
                original_ticket = coordination_ticket(project, version, original)
            elif stage == 'stalled_review':
                from app.research_lab import team_stalled_review

                saved = team_stalled_review.replay(db, version, base_request['source'])
                original = saved['claim']
                if (original is None or original['binding'] != request_binding
                        or base_request['original_claim_binding'] != request_binding or saved['raw'] != rejection['raw']):
                    raise ValueError('stalled rejection differs from its original lead review')
                original_ticket = stalled_review_ticket(project, version, original)
                _stalled_review_projection(db, root, project, version, chain, original, original_ticket)
            elif stage == 'peer_update_review':
                from app.research_lab import team_peer_update_review as peer_updates

                owner = peer_updates.replay(db, version, base_request['source'])
                originals = [item['packet'] for item in owner['claims'] if item['packet']['binding'] == request_binding]
                results = [item for item in owner['results'] if item['claim_binding'] == request_binding]
                if (len(originals) != 1 or len(results) != 1 or base_request['original_claim_binding'] != request_binding
                        or results[0]['raw'] != rejection['raw'] or results[0]['producer'] != producer):
                    raise ValueError('peer update rejection differs from its exact original phase receipt')
                original = originals[0]
                original_ticket = peer_update_review_ticket(project, version, original)
                _peer_update_projection(db, root, project, version, chain, original, original_ticket)
            elif role_stage:
                original, failure, messages, _, _ = _role_origin(db, root, project, version, chain, base_request, stage=stage, visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
                original_ticket = base_request["origin_producer"]["ticket"]
                if (request_binding != base_request["origin_ticket"] or failure["rejected_reply"] != rejection["raw"]
                        or producer != {key: base_request["origin_producer"][key] for key in ("slot", "ticket", "wire_hash")}):
                    raise ValueError("role rejection differs from its retained original final")
            if rejection["claim_binding"] is not None or ticket != original_ticket:
                raise ValueError("rejection has no exact original producer")
            if not role_stage:
                messages = _Provider._messages(original)
        elif slot == repair_slot or slot == 'repair_method_sdk' and stage == 'primary' and base_request['role'] == 'method':
            matches = [item["packet"] for item in record["claims"] if item["ticket"] == ticket
                       and item["packet"]["binding"] == rejection["claim_binding"]]
            if len(matches) != 1:
                raise ValueError("repair rejection has no exact parent claim")
            parent = matches[0]
            if (parent["project"] != project or parent["version"] != version or parent["stage"] != stage
                    or parent["request_binding"] != request_binding or ticket != team_rejection.ticket(project, parent)):
                raise ValueError("repair parent differs from its actual reviewed request")
            ancestors = [item for item in record["rejections"] if item["binding"] == parent["rejection_binding"]]
            if len(ancestors) != 1 or parent["parent_claim_binding"] != ancestors[0]["claim_binding"]:
                raise ValueError("repair parent rejection is not bound")
            parent_base = parent["evidence"] if stage in ("coordination", "primary", "assistance", "task_action", "stalled_review", 'peer_update_review') else base_request
            team_rejection.require_current_claim(db, version, stage, request_binding, parent, base_request=parent_base)
            if stage == "coordination":
                from app.research_lab import team_coordination

                if parent_base["case_id"] != base_request["case_id"]:
                    raise ValueError("coordination repair ancestor belongs to another case")
                team_coordination.require_repair_base(db, version, parent_base, current=False)
            elif stage == 'stalled_review':
                from app.research_lab import team_stalled_review
                if (parent_base['source'] != base_request['source']
                        or parent_base['original_claim_binding'] != base_request['original_claim_binding']):
                    raise ValueError('stalled repair ancestor belongs to another original review')
                team_stalled_review.require_repair_base(db, version, parent_base, current=False)
            elif stage == 'peer_update_review':
                from app.research_lab import team_peer_update_review as peer_updates
                if any(parent_base[key] != base_request[key] for key in ('source','phase','new_work_id','original_claim_binding')):
                    raise ValueError('peer update repair ancestor belongs to another phase or work')
                peer_updates.require_repair_base(db, version, parent_base, current=False)
            elif role_stage:
                if any(parent_base[key] != base_request[key] for key in
                       ("task_id", "role", "origin_ticket", "request_binding", "origin_producer", "source_scope")):
                    raise ValueError("role repair ancestor belongs to another task step")
                if stage == "task_action":
                    from app.research_lab import team_action_repair as role_repair
                elif stage == "primary":
                    from app.research_lab import team_primary_repair as role_repair
                else:
                    from app.research_lab import team_assistance_repair as role_repair
                role_repair.require_base(db, version, parent_base, current=False)
            ancestor = ancestors[0]
            messages = _Provider._messages(parent)
        else:
            raise ValueError("rejection belongs to an unsupported producer slot")
        if slot == 'repair_method_sdk':
            sent = next((row['event'] for row in team_dispatch._history(db, version)
                if row['event']['op'] == 'dispatch' and row['event']['task_id'] == base_request['task_id']
                and row['event']['request']['binding'] == base_request['request_binding']), None)
            if sent is None:
                raise ValueError('Deep Agents repair rejection has no original dispatched task')
            actual = _confirm_method_harness_repair_completion(db, root, project, version, chain,
                sent['request'], parent, None, rejection['raw'])
            if actual != producer:
                raise ValueError('Deep Agents repair rejection differs from its exact paid response')
            return
        if slot == 'method_harness' and role_stage:
            actual = _confirm_method_harness_completion(db, root, project, version, chain, original['request'],
                base_request['origin_producer']['sdk_step'], rejection['raw'], visiting=visiting,
                owner_memo=owner_memo, scope_memo=scope_memo)
            if {key: actual[key] for key in ('slot', 'ticket', 'wire_hash')} != producer:
                raise ValueError('method rejection differs from its exact native SDK response')
            return
        if producer["wire_hash"] != seal(messages):
            raise ValueError("rejection differs from its original paid wire")
        diagnostic = rejection['raw']
        if (role_stage and slot == origin_slot
                and slot in set(team_dispatch.TARGET) | {'tool_' + role for role in team_dispatch.TARGET}
                and failure.get('receipt_kind') == 'provider_format'):
            if slot.startswith('tool_'):
                full_producer = base_request['origin_producer']
                _confirm_tool_format_rejection(db, root, project, version, chain, original['request'],
                    full_producer['tool_turn'], diagnostic, producer=full_producer,
                    visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
            else:
                require_format_rejection(root, project, slot, ticket, messages, chain, diagnostic)
        elif (role_stage and slot == repair_slot and isinstance(diagnostic, dict)
                and set(diagnostic) == {'provider_format_rejection'}):
            require_format_rejection(root, project, slot, ticket, messages, chain, diagnostic)
        elif slot == 'method_harness' and role_stage:
            envelope = _known_reply(root, project, slot, ticket, chain)
            if not isinstance(envelope, dict) or json.loads(envelope.get('content', 'null')) != diagnostic:
                raise ValueError('SDK rejection lacks its actual paid final reply')
        elif _known_reply(root, project, slot, ticket, chain) != diagnostic:
            raise ValueError("rejection lacks its actual paid original reply")
        if ancestor is None:
            return
        rejection = ancestor


def _coordination_repair_projection(db, root, project, version, chain_id, packet, ticket, *, for_send):
    from app.research_lab import team_coordination, team_rejection

    chain = chain_budget.project_status(root, project)["chain"]
    if (not chain or chain["chain_id"] != chain_id or not chain.get("team_authorization")
            or chain["root_project"] != project):
        raise ValueError("current project team authorization required for coordination repair")
    if (packet.get("project") != project or packet.get("version") != version or packet.get("stage") != "coordination"
            or ticket != coordination_repair_ticket(project, version, packet)):
        raise ValueError("coordination repair ticket differs from its project, version or claim")
    base = packet["evidence"]
    case = team_coordination.replay(db, version, base["case_id"])
    if (case["claim"] is None or base["original_claim_binding"] != case["claim"]["binding"]
            or packet["request_binding"] != case["claim"]["binding"]):
        raise ValueError("coordination repair differs from its original case claim")
    record = team_rejection.replay(db, version, "coordination", packet["request_binding"])
    claims = [item for item in record["claims"] if item["packet"] == packet and item["ticket"] == ticket] if record else []
    if len(claims) != 1:
        raise ValueError("coordination repair has no exact frozen claim")
    if for_send and (record["status"] != "claimed" or record["claim"] != packet or record["claim_ticket"] != ticket):
        raise ValueError("coordination repair has no outstanding claimed send")
    team_rejection.require_current_claim(db, version, "coordination", packet["request_binding"], packet, base_request=base)
    team_coordination.require_repair_base(db, version, base, current=for_send)
    rejections = [item for item in record["rejections"] if item["binding"] == packet["rejection_binding"]]
    if len(rejections) != 1 or packet["parent_claim_binding"] != rejections[0]["claim_binding"]:
        raise ValueError("coordination repair has no exact parent rejection")
    _verify_rejection_producer(db, root, project, version, chain_id, record, rejections[0], base,
                               stage="coordination", request_binding=packet["request_binding"])
    _require_tool_scope(db, root, project, version, chain_id, base["materials"])
    for task in base["tasks"]:
        _require_tool_scope(db, root, project, version, chain_id,
                            {ref: source["value"] for ref, source in task["source_scope"].items()})
    return packet


def _peer_update_work_proof(db, root, project, version, chain, task_id, work_id, *, visiting=frozenset(), owner_memo=None, scope_memo=None):
    from app.research_lab import team_peer_update_review as review

    original = review.work_record(db, version, task_id, work_id)
    owner_memo = _owner_history_memo(db, root, owner_memo)
    scope_memo = {} if scope_memo is None else scope_memo
    identity = ('completed_work', task_id, work_id)
    if identity in visiting:
        raise ValueError('cyclic completed work provenance')
    proof_scope = team_dispatch_summary._summary_proof_call.get()
    owned = (db.in_transaction and (
        isinstance(db, specialist_rounds._ReadSnapshot) and db.execute('PRAGMA query_only').fetchone()[0] == 1
        or proof_scope is not None and proof_scope['db'] is db))
    key = ('completed_work_history', str(Path(root).resolve()), project, version, chain, seal(original))
    if not owned or owner_memo.get(key) is not True:
        _peer_update_work_history(db, root, project, version, chain, task_id, original,
            visiting=visiting | {identity}, owner_memo=owner_memo, scope_memo=scope_memo)
        if owned:
            owner_memo[key] = True
    _require_tool_scope(db, root, project, version, chain, review.work_scope(db, version, work_id)['materials'], visiting=visiting,
                        owner_memo=owner_memo, scope_memo=scope_memo)


def _peer_update_work_history(db, root, project, version, chain, task_id, original, *, visiting, owner_memo, scope_memo):
    """Verify the immutable producer of one work item within its owned view."""
    from . import research_team_tools as tools

    work, sent = original['work'], original['sent']['event']
    raw = work['raw']['receipt']['raw']
    _verify_successor_origin(db, root, project, version, chain, task_id, visiting=visiting,
                             owner_memo=owner_memo, scope_memo=scope_memo)
    _verify_parent_dispositions(db, root, project, version, chain, sent, owner_memo=owner_memo, scope_memo=scope_memo)
    _verify_peer_revision_origin(db, root, project, version, chain, sent, visiting=visiting,
                                 owner_memo=owner_memo, scope_memo=scope_memo)
    job = team_dispatch.status(db, version)['tasks'][task_id]
    if job['kind'] == 'assistance':
        verify_peer_origin(db, root, project, version, chain, job, current=False, visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    producer = work['raw'].get('producer')
    if producer is None:
        messages = tools.messages(sent['role'], sent['request'])
        if _known_reply(root, project, sent['role'], task_ticket(project, version, sent['request']), chain) != raw:
            raise ValueError('peer update work lacks its exact paid ordinary reply')
    elif producer['slot'] == 'method_harness':
        if _confirm_method_harness_completion(db, root, project, version, chain, sent['request'], producer['sdk_step'], raw,
                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo) != producer:
            raise ValueError('work differs from its actual SDK producer')
    elif producer['slot'] == 'tool_' + sent['role']:
        if _confirm_tool_completion(db, root, project, version, chain, sent['request'], producer['tool_turn'], raw, visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo) != producer:
            raise ValueError('peer update work differs from its exact paid tool reply')
    elif producer['slot'] == 'repair_' + sent['role'] or producer['slot'] == 'repair_method_sdk' and sent['role'] == 'method':
        _verify_role_repair_completion(db, root, project, version, chain, task_id, sent['request']['binding'], raw, producer, visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    else:
        raise ValueError('peer update work has an unsupported actual producer')
def _peer_update_message_proof(db, root, project, version, chain, selected):
    message = selected['message']
    request_id, message_id = selected['request_id'], selected['message_id']
    request = consultation.view(db, version, request_id)
    actual = next((item for item in request['messages'] if item['message_id'] == message_id), None) if request else None
    if actual is None:
        raise ValueError('peer update has no exact actual colleague message')
    if message['op'] in ('peer_reply', 'peer_repair_reply'):
        _peer_update_work_proof(db, root, project, version, chain, message['assistance_task_id'], message['work_id'])
    elif message['op'] == 'peer_failure':
        from app.research_lab import team_rejection

        consultation.require_failure(db, version, request_id, actual['task_id'], actual['binding'])
        rows = team_dispatch._history(db, version)
        sent = next((row['event'] for row in rows if row['event']['op'] == 'dispatch'
                     and row['event']['task_id'] == actual['task_id'] and row['event']['request']['binding'] == actual['binding']), None)
        rejected = next((row['event'] for row in rows if row['event']['op'] == 'collect'
                         and row['event']['task_id'] == actual['task_id'] and row['event'].get('binding') == actual['binding']), None)
        if sent is None or rejected is None or not isinstance(rejected.get('rejected_reply'), dict):
            raise ValueError('peer update failure lacks a confirmed business reply')
        raw = rejected['rejected_reply']
        stage = 'task_action' if set(raw) in ({'task_progress'}, {'ask_role'}, {'coordination_request'}) else 'assistance'
        family_ticket = task_ticket(project, version, sent['request'])
        family = team_rejection.replay(db, version, stage, family_ticket)
        origins = [item for item in family['rejections'] if item['claim_binding'] is None and item['raw'] == raw] if family else []
        if len(origins) != 1:
            raise ValueError('peer update failure has no exact paid business rejection origin')
        _verify_rejection_producer(db, root, project, version, chain, family, origins[0], family['origin'],
                                   stage=stage, request_binding=family_ticket)
    elif message['op'] in ('peer_disposition', 'peer_reassignment'):
        if message['op'] == 'peer_disposition':
            actual = consultation.require_disposition(db, version, request_id, message_id)
            application = dict(kind='assistance_stop', binding=actual['stop_binding'])
        else:
            actual = consultation.require_reassignment(db, version, request_id, message_id)
            application = dict(kind='assistance_replaced', binding=actual['replacement_binding'])
        verify_stalled_review_completion(root, project, version, chain,
            _stalled_message_record(db,version,actual,application))
    else:
        raise ValueError('peer update has an unsupported colleague message kind')
    _require_tool_scope(db, root, project, version, chain, selected['source_scope']['materials'])


def _peer_owner_paid_result(db, root, project, version, chain, source_binding, result_binding, *,
                            visiting=frozenset(), owner_memo=None, scope_memo=None):
    from app.research_lab import team_peer_update_work

    owner_memo = {} if owner_memo is None else owner_memo
    scope_memo = {} if scope_memo is None else scope_memo
    actual = team_peer_update_work._require_owner_review(db, version, source_binding, result_binding,
        scope_memo=scope_memo, visiting=visiting)
    _verify_owner_work_completion(db, root, project, version, chain, actual['receipt'],
                                  visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    if (actual['effective_origin'] != 'owner_work' or actual['result_binding'] != result_binding
            or actual['source_snapshot']['binding'] != source_binding
            or actual['decision'] != actual['receipt']['value'] or actual['producer'] != actual['receipt']['producer']):
        raise ValueError('peer decision has no exact actual paid owner result')
    return actual


def _peer_revision_paid_result(db, root, project, version, chain, event, *, visiting=frozenset(),
                               owner_memo=None, scope_memo=None):
    if event.get('effective_origin') == 'owner_work':
        if any(key in event for key in ('claim_binding', 'repair_binding')):
            raise ValueError('peer owner application cannot impersonate a legacy review claim')
        return _peer_owner_paid_result(db, root, project, version, chain,
            event['source_binding'], event['owner_result_binding'], visiting=visiting,
            owner_memo=owner_memo, scope_memo=scope_memo)
    return _peer_update_paid_result(db, root, project, version, chain, event['source'], event['claim_binding'])


def _supplement_owner_source_paid(db, root, project, version, chain, source_binding, *,
                                  for_send=False, visiting=frozenset(), owner_memo=None, scope_memo=None):
    from app.research_lab import team_supplement_review, team_supplement, team_supplement_dispatch
    from . import research_team_worker
    owner_memo = {} if owner_memo is None else owner_memo
    scope_memo = {} if scope_memo is None else scope_memo
    identity = ('supplement_owner_source', source_binding)
    if identity in visiting:
        raise ValueError('cyclic supplement owner source ancestry')
    source = team_supplement_review.require_source(db, project, version, source_binding, current=for_send)
    packet = source['event']['packet']
    permission = team_supplement.require_permission(db, project, version, packet['permission'])['event']['document']
    authorization = chain_budget.project_status(root, project)['chain']
    runtime_jobs = [job for job in research_team_worker.jobs(root, project) if job.review_version == version]
    if (not authorization or authorization['chain_id'] != chain or not authorization.get('team_authorization')
            or authorization['root_project'] != project or len(runtime_jobs) != 1):
        raise ValueError('supplement source has no exact original team runtime authorization')
    job, = runtime_jobs
    if ((packet['project'], packet['review_version'], packet['job_id'], packet['chain_id'], packet['round_number'])
            != (project, version, job.job_id, chain, job.round_number)
            or permission['reviewed_by'] != authorization['owner']):
        raise ValueError('supplement source changed its actual runtime job or owner')
    if for_send:
        research_team_worker._binding(root, job.model_dump())
        if project_closure.status(root, project)['closed']:
            raise ValueError('supplement project is closed')
    registered = team_supplement_dispatch.require_registered_source(db, version, packet['supplement_ref'])
    if registered['source_binding'] != source_binding:
        raise ValueError('supplement source has another workspace registration')
    key = ('supplement_source_paid', project, version, chain, source_binding)
    if key in owner_memo:
        if owner_memo[key] != source:
            raise ValueError('cached supplement source differs from its immutable original')
        return source
    visiting = visiting | {identity}
    previous = team_dispatch_summary.require_owner_summary(db, version, packet['previous_summary_receipt'])
    event = previous['event']
    from app.research_lab import team_owner_work
    receipt = team_owner_work.require_result(db, version, event['owner_work_id'], event['owner_step_binding'])
    _verify_owner_work_completion(db, root, project, version, chain, receipt,
        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    _peer_update_work_proof(db, root, project, version, chain, packet['task_id'], packet['prior_work'],
        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    _require_tool_scope(db, root, project, version, chain,
        {ref: value for ref, value in packet['materials'].items() if ref != packet['supplement_ref']},
        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    owner_memo[key] = deepcopy(source)
    return source


def _supplement_owner_paid_result(db, root, project, version, chain, source_binding, result_binding, *,
                                 visiting=frozenset(), owner_memo=None, scope_memo=None):
    from app.research_lab import team_supplement_work, team_owner_work
    owner_memo = {} if owner_memo is None else owner_memo
    scope_memo = {} if scope_memo is None else scope_memo
    actual = team_supplement_work._require_owner_review(db, version, source_binding, result_binding,
        scope_memo=scope_memo, visiting=frozenset())
    packet, receipt = _owner_step_paid(db, root, project, version, chain,
        actual['receipt']['owner_work_id'], actual['receipt']['step_binding'],
        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    scope = team_owner_work._require_input_scope(db, version, packet, memo=scope_memo, visiting=frozenset())
    if (actual['receipt'] != receipt or actual['decision'] != receipt['value']
            or actual['producer'] != receipt['producer'] or actual['input_scope'] != scope
            or actual['source_snapshot']['binding'] != source_binding or actual['result_binding'] != result_binding
            or packet['activation'] != dict(stage='supplement_review', source_binding=source_binding)
            or receipt['output_kind'] != 'business_decision'
            or receipt['application'] != dict(kind='business_decision', binding=result_binding)):
        raise ValueError('supplement business differs from its exact paid full-scope owner result')
    return actual


def _verify_supplement_revision_origin(db, root, project, version, chain, sent, *, visiting=frozenset(),
                                     owner_memo=None, scope_memo=None):
    from app.research_lab import team_supplement_dispatch
    revision = json.loads(sent['task']['assignment']).get('supplement_revision')
    if revision is None:
        return
    row = team_supplement_dispatch.require_revision(db, version, sent['task_id'], revision['binding'])
    event = row['event']
    actual = _supplement_owner_paid_result(db, root, project, version, chain,
        event['source_binding'], event['owner_result_binding'], visiting=visiting,
        owner_memo=owner_memo, scope_memo=scope_memo)
    expected = dict(binding=row['binding'], source_binding=event['source_binding'],
        owner_result_binding=event['owner_result_binding'], prior_work=event['prior_work'],
        previous_summary_receipt=event['previous_summary_receipt'], decision=event['decision'])
    scope = actual['input_scope']
    if (revision != expected or sent['task']['target'] != 'task/' + sent['task_id']
            or actual['decision']['action'] != 'request_revision'
            or any(sent['task']['materials'].get(ref) != value
                   or sent['source_versions'].get(ref) != scope['source_versions'][ref]
                   for ref, value in scope['materials'].items())):
        raise ValueError('role supplement revision differs from its exact paid owner request and complete input')


def _peer_owner_source_paid(db, root, project, version, chain, source_binding, *,
                           visiting=frozenset(), owner_memo=None, scope_memo=None):
    from app.research_lab import team_peer_update_review as review

    owner_memo = {} if owner_memo is None else owner_memo
    scope_memo = {} if scope_memo is None else scope_memo
    identity = ('peer_owner_source', source_binding)
    if identity in visiting:
        raise ValueError('cyclic peer owner source ancestry')
    visiting = visiting | {identity}
    row = review._require_owner_source(db, version, source_binding, memo=scope_memo, visiting=visiting)
    packet = row['event']['packet']
    if packet['project'] != project or packet['version'] != version:
        raise ValueError('peer owner source belongs to another project or version')
    source = packet['source']
    _peer_update_work_proof(db, root, project, version, chain, source['task_id'], source['old_work_id'],
                            visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    for selected in review.message_records(db, version, source, dispatch_binding=packet['dispatch_binding']):
        _peer_update_message_proof(db, root, project, version, chain, selected)
    if packet['reopen'] is not None:
        held = _peer_hold_paid_proof(db, root, project, version, chain, packet['reopen']['from'], visiting)
        if packet['held_decision'] != held['decision']:
            raise ValueError('peer owner reopen omits its actual paid Hold opinion')
    elif packet['held_decision'] is not None:
        raise ValueError('ordinary peer owner source cannot claim a Hold opinion')
    if packet['phase'] == 'targeted':
        revision = review._require_revision_source(db, version, packet, packet['revision_binding'],
            scope_memo=scope_memo, visiting=visiting)
        requested = _peer_revision_paid_result(db, root, project, version, chain, revision['event'],
            visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        if requested['decision']['action'] != 'request_revision' or packet['revision_decision'] != requested['decision']:
            raise ValueError('targeted peer owner omits its actual paid revision requirements')
        inputs = requested['input_scope'] if requested.get('effective_origin') == 'owner_work' else requested['effective_base']
        if any(packet['materials'].get(ref) != value or packet['source_versions'].get(ref) != inputs['source_versions'][ref]
               for ref, value in inputs['materials'].items()):
            raise ValueError('targeted peer owner omits the full actual revision request input scope')
        _peer_update_work_proof(db, root, project, version, chain, source['task_id'], packet['new_work_id'],
                                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    elif packet['revision_decision'] is not None:
        raise ValueError('initial peer owner cannot claim a prior revision requirement')
    _require_tool_scope(db, root, project, version, chain, packet['materials'],
                        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    return row


def _peer_hold_paid_proof(db, root, project, version, chain, locator, visiting):
    from app.research_lab import team_peer_update_review as review, team_rejection

    held = review.require_hold(db, version, locator)
    if held.get('effective_origin') == 'owner_work':
        actual = _peer_owner_paid_result(db, root, project, version, chain,
            held['source_binding'], held['owner_result_binding'], visiting=visiting)
        if actual['decision']['action'] != 'hold' or actual['decision'] != held['decision'] or actual['producer'] != held['producer']:
            raise ValueError('peer reopen lacks its exact actual paid owner Hold')
        return held
    parent = held['packet']
    if parent['binding'] in visiting:
        raise ValueError('cyclic peer review reopening ancestry')
    if held['repair_binding'] is None:
        saved = review.replay(db, version, parent['source'])
        results = [item for item in saved['results'] if item['claim_binding'] == parent['binding']
                   and item['result_binding'] == held['hold_result_binding']]
        if (len(results) != 1 or results[0]['status'] != 'hold' or results[0]['producer'] != held['producer']
                or held['effective_base'] != parent):
            raise ValueError('peer reopen has no exact original held owner result')
        raw = results[0]['raw']
        ticket = peer_update_review_ticket(project, version, parent)
        projected = _peer_update_projection(db, root, project, version, chain, parent, ticket, visiting=visiting)
        slot = 'review_peer_update'
    else:
        family = team_rejection.replay(db, version, 'peer_update_review', parent['binding'])
        claims = [item for item in family['claims'] if item['packet']['binding'] == held['repair_binding']] if family else []
        results = [row for row in team_rejection.history(db, version, 'peer_update_review', parent['binding'])
                   if row['binding'] == held['hold_result_binding'] and row['event']['op'] == 'result']
        if (len(claims) != 1 or len(results) != 1 or results[0]['event']['status'] != 'hold'
                or results[0]['event']['claim_binding'] != held['repair_binding']
                or results[0]['event']['producer'] != held['producer'] or held['effective_base'] != claims[0]['packet']['evidence']):
            raise ValueError('peer reopen has no exact actual repair Hold result')
        raw = results[0]['event']['raw']
        ticket = claims[0]['ticket']
        projected = _peer_update_repair_projection(db, root, project, version, chain, claims[0]['packet'], ticket)
        # Repair ancestry proves the original rejected wire too; its safe base
        # keeps the original packet's reopening parent, never a later head.
        if parent['reopen'] is not None:
            _peer_hold_paid_proof(db, root, project, version, chain, parent['reopen']['from'], visiting | {parent['binding']})
        slot = 'repair_peer_update_review'
    if (raw.get('action') != 'hold' or held['producer'] != dict(slot=slot, ticket=ticket, wire_hash=seal(_Provider._messages(projected)))
            or _known_reply(root, project, slot, ticket, chain, expected_wire_hash=held['producer']['wire_hash']) != raw):
        raise ValueError('peer reopen Hold lacks its exact paid owner reply')
    return held


def _peer_update_projection(db, root, project, version, chain_id, packet, ticket, *, visiting=frozenset()):
    from app.research_lab import team_peer_update_review as review

    chain = chain_budget.project_status(root, project)['chain']
    if (not chain or chain['chain_id'] != chain_id or not chain.get('team_authorization') or chain['root_project'] != project):
        raise ValueError('current project team authorization required for peer update review')
    if (packet.get('project') != project or packet.get('version') != version or packet.get('phase') not in ('initial', 'targeted')
            or ticket != peer_update_review_ticket(project, version, packet) or ticket != review.ticket(packet)):
        raise ValueError('peer update review differs from its exact phase, source or ticket')
    if packet['binding'] in visiting:
        raise ValueError('cyclic peer review reopening ancestry')
    visiting = visiting | {packet['binding']}
    review.require_claim(db, version, packet, current=False)
    record = review.replay(db, version, packet['source'])
    if record is None or not any(item['packet'] == packet and item['ticket'] == ticket for item in record['claims']):
        raise ValueError('peer update review has no exact persisted claim')
    source = packet['source']
    _peer_update_work_proof(db, root, project, version, chain_id, source['task_id'], source['old_work_id'])
    for selected in review.message_records(db, version, source, dispatch_binding=packet['dispatch_binding']):
        _peer_update_message_proof(db, root, project, version, chain_id, selected)
    if packet['reopen'] is not None:
        reopened = packet['reopen']
        facts = reopened['facts']['updates']
        old_ids = {(item['request_id'], item['message_id']) for item in reopened['from']['source']['updates']}
        new_ids = {(item['request_id'], item['message_id']) for item in facts}
        if (not facts or len(new_ids) != len(facts) or old_ids & new_ids
                or old_ids | new_ids != {(item['request_id'], item['message_id']) for item in source['updates']}
                or reopened['facts']['binding'] != seal(['peer_hold_new_messages', version, reopened['from'], facts])):
            raise ValueError('peer reopen facts are not a strict actual new message batch')
        held = _peer_hold_paid_proof(db, root, project, version, chain_id, reopened['from'], visiting)
        if packet['held_decision'] != held['decision']:
            raise ValueError('peer reopen input differs from its exact retained Hold opinion')
    elif packet['held_decision'] is not None:
        raise ValueError('ordinary peer update cannot claim a preceding Hold opinion')
    if packet['phase'] == 'targeted':
        revision = review.require_revision_source(db, version, packet, packet['revision_binding'])
        requested = _peer_update_paid_result(db, root, project, version, chain_id,
                                             revision['event']['source'], revision['event']['claim_binding'])
        if requested['decision']['action'] != 'request_revision' or packet['revision_decision'] != requested['decision']:
            raise ValueError('targeted review differs from its exact paid revision request')
        inputs = requested['effective_base']
        if any(packet['materials'].get(ref) != value or packet['source_versions'].get(ref) != inputs['source_versions'][ref]
               for ref, value in inputs['materials'].items()):
            raise ValueError('targeted review omits its complete original revision request input scope')
        _peer_update_work_proof(db, root, project, version, chain_id, source['task_id'], packet['new_work_id'])
    elif packet['revision_decision'] is not None:
        raise ValueError('initial peer review cannot claim an earlier revision request')
    _require_tool_scope(db, root, project, version, chain_id, packet['materials'])
    return packet


def _peer_update_repair_projection(db, root, project, version, chain, packet, ticket):
    from app.research_lab import team_peer_update_review as review, team_rejection

    authorization = chain_budget.project_status(root, project)['chain']
    if (not authorization or authorization['chain_id'] != chain or not authorization.get('team_authorization')
            or authorization['root_project'] != project):
        raise ValueError('current project team authorization required for peer update repair')
    if (packet.get('project') != project or packet.get('version') != version or packet.get('stage') != 'peer_update_review'
            or ticket != peer_update_repair_ticket(project, version, packet)):
        raise ValueError('peer update repair differs from its exact project, phase or ticket')
    base = packet['evidence']
    if packet['request_binding'] != base['original_claim_binding']:
        raise ValueError('peer update repair belongs to another original phase claim')
    family = team_rejection.replay(db, version, 'peer_update_review', packet['request_binding'])
    claims = [item for item in family['claims'] if item['packet'] == packet and item['ticket'] == ticket] if family else []
    if len(claims) != 1:
        raise ValueError('peer update repair has no exact persisted historical claim')
    team_rejection.require_current_claim(db, version, 'peer_update_review', packet['request_binding'], packet, base_request=base)
    review.require_repair_base(db, version, base, current=False)
    rejections = [item for item in family['rejections'] if item['binding'] == packet['rejection_binding']]
    if len(rejections) != 1 or packet['parent_claim_binding'] != rejections[0]['claim_binding']:
        raise ValueError('peer update repair has no exact parent rejection')
    _verify_rejection_producer(db, root, project, version, chain, family, rejections[0], base,
                               stage='peer_update_review', request_binding=packet['request_binding'])
    _require_tool_scope(db, root, project, version, chain, base['materials'])
    return packet


def _peer_update_paid_result(db, root, project, version, chain, source, claim_binding):
    from app.research_lab import team_peer_update_review as review

    accepted = review.require_result(db, version, source, claim_binding)
    record = review.replay(db, version, source)
    results = [item for item in record['results'] if item['claim_binding'] == claim_binding]
    if (len(results) != 1 or results[0]['packet'] != accepted['packet'] or results[0]['decision'] != accepted['decision']
            or results[0]['effective_producer'] != accepted['producer'] or results[0]['repair_binding'] != accepted['repair_binding']
            or results[0]['application'] != accepted['application']):
        raise ValueError('peer update has no exact accepted owner result')
    packet, producer = accepted['packet'], accepted['producer']
    if accepted['repair_binding'] is None:
        if (results[0]['status'] != 'accepted' or results[0]['producer'] != producer
                or results[0]['effective_raw'] != results[0]['raw'] or accepted['effective_base'] != packet):
            raise ValueError('ordinary peer update result differs from its original receipt')
        ticket = peer_update_review_ticket(project, version, packet)
        projected = _peer_update_projection(db, root, project, version, chain, packet, ticket)
        slot = 'review_peer_update'
    else:
        from app.research_lab import team_rejection

        family = team_rejection.replay(db, version, 'peer_update_review', claim_binding)
        claims = [item for item in family['claims'] if item['packet']['binding'] == accepted['repair_binding']] if family else []
        if len(claims) != 1:
            raise ValueError('effective peer update has no exact saved repair claim')
        repair = claims[0]['packet']
        repaired = [row['event'] for row in team_rejection.history(db, version, 'peer_update_review', claim_binding)
                    if row['event']['op'] == 'result' and row['event']['claim_binding'] == repair['binding']]
        if (len(repaired) != 1 or repaired[0]['status'] != 'accepted' or repaired[0]['raw'] != results[0]['effective_raw']
                or repaired[0]['producer'] != producer or accepted['effective_base'] != repair['evidence']):
            raise ValueError('effective peer update differs from its exact accepted repair result')
        ticket = claims[0]['ticket']
        projected = _peer_update_repair_projection(db, root, project, version, chain, repair, ticket)
        slot = 'repair_peer_update_review'
    if (producer != dict(slot=slot, ticket=ticket, wire_hash=seal(_Provider._messages(projected)))
            or _known_reply(root, project, slot, ticket, chain, expected_wire_hash=producer['wire_hash']) != results[0]['effective_raw']):
        raise ValueError('peer update decision lacks its exact paid owner reply')
    return accepted


def verify_peer_update_completion(root, project, version, chain, record):
    """Prove one exact initial/targeted acknowledgement; never prepare, authorize or send."""
    _, _, current, path = _scope(root, project)
    if current != version or not path.is_file():
        raise ValueError('peer update completion is outside the current open review')
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        if record.get('effective_origin') == 'owner_work':
            actual = _peer_owner_paid_result(db, root, project, version, chain,
                record['source_binding'], record['owner_result_binding'])
            packet = actual['source_snapshot']['event']['packet']
            if (any(key in record for key in ('claim_binding', 'repair_binding'))
                    or actual['application'] is None or record['source'] != packet['source']
                    or any(record[key] != packet[key] for key in ('phase', 'new_work_id', 'reopen', 'revision_binding'))
                    or record['decision'] != actual['decision'] or record['producer'] != actual['producer']
                    or record['application'] != actual['application'] or record['input_scope'] != actual['input_scope']):
                raise ValueError('peer completion differs from its exact paid owner business application')
            return
        accepted = _peer_update_paid_result(db, root, project, version, chain, record['source'], record['claim_binding'])
        packet = accepted['packet']
        application = team_dispatch.require_peer_update_application(db, version, packet, accepted['decision'], accepted['producer'])
        if (record['phase'] != packet['phase'] or record['new_work_id'] != packet['new_work_id']
                or record['reopen'] != packet['reopen'] or record['revision_binding'] != packet['revision_binding']
                or record['repair_binding'] != accepted['repair_binding']
                or record['decision'] != accepted['decision'] or record['producer'] != accepted['producer']
                or record['application'] != accepted['application']
                or record['application']['binding'] != application['binding']):
            raise ValueError('peer update completion differs from its exact paid owner application')


def _verify_owner_assigned_origin(db, root, project, version, chain, sent, *, visiting=frozenset(),
                                 owner_memo=None, scope_memo=None):
    """Prove selected task materials against the actual paid owner's publication."""
    from app.research_lab import team_work_assignment, method_validation
    encoded = json.loads(sent['task']['assignment'])
    application = encoded.get('scope_application')
    if application is None:
        return
    rows = [row for row in team_dispatch._history(db, version) if row['binding'] == application]
    if len(rows) != 1 or rows[0]['event']['op'] not in (
            'owner_work_assigned', 'owner_tasks_assigned', 'primary_publication'):
        return  # Separately proven stalled scope retains its own authority.
    if rows[0]['event']['op'] == 'primary_publication':
        actual = team_dispatch._require_input_scope(db, version, sent['task_id'],
            request_binding=sent['request']['binding'], scope_memo={} if scope_memo is None else scope_memo,
            visiting=visiting)
        if actual is None:
            raise ValueError('primary task lost its issued owner material scope')
    else:
        actual = team_work_assignment.require_task(db, version, sent['task_id'], application)
    event = actual['row']['event']
    _, receipt = _owner_step_paid(db, root, project, version, chain, event['owner_work_id'], event['owner_step_binding'],
        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    _verify_owner_work_completion(db, root, project, version, chain, receipt,
        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    scope = actual['scope']
    protocol = event.get('task_material_protocol')
    if protocol is not None:
        if encoded.get('task_material_protocol') != protocol:
            raise ValueError('assigned role lost its issued material projection protocol')
        if 'method_task_contract' in encoded:
            expected_contract = method_validation.owner_task_contract(db, version, sent['task_id'])
            if encoded['method_task_contract'] != expected_contract:
                raise ValueError('assigned method capability differs from its paid owner task contract')
        selected = team_work_assignment.selected_scope(db, version, sent['task_id'], application,
            request_binding=sent['request']['binding'], scope_memo=scope_memo, visiting=visiting)
        scope = selected['scope']
    kind = 'business_decision' if event['op'] == 'primary_publication' else 'assign_work'
    if (receipt['application'] != dict(kind=kind, binding=application)
            or receipt['result_binding'] != event['owner_result_binding']
            or any(sent['task']['materials'].get(ref) != value
                   or sent['source_versions'].get(ref) != scope['source_versions'][ref]
                   for ref,value in scope['materials'].items())):
        raise ValueError('assigned role differs from its paid owner request and selected task materials')


def _verify_peer_revision_origin(db, root, project, version, chain, sent, *, visiting=frozenset(),
                                  owner_memo=None, scope_memo=None):
    _verify_owner_assigned_origin(db, root, project, version, chain, sent, visiting=visiting,
        owner_memo=owner_memo, scope_memo=scope_memo)
    _verify_supplement_revision_origin(db, root, project, version, chain, sent, visiting=visiting,
        owner_memo=owner_memo, scope_memo=scope_memo)
    revision = json.loads(sent['task']['assignment'])['peer_revision']
    if revision is None:
        return
    owner_memo = {} if owner_memo is None else owner_memo
    scope_memo = {} if scope_memo is None else scope_memo
    row = team_dispatch._require_peer_revision(db, version, sent['task_id'], revision['binding'],
        scope_memo=scope_memo, visiting=visiting)
    event = row['event']
    if event.get('effective_origin') == 'owner_work':
        accepted = _peer_revision_paid_result(db, root, project, version, chain, event,
            visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        base = accepted['source_snapshot']['event']['packet']
        expected = dict(binding=row['binding'], source=event['source'],
            effective_origin='owner_work',source_binding=event['source_binding'],owner_result_binding=event['owner_result_binding'],
            producer=event['producer'],decision=event['decision'],workspace_binding=event['workspace_binding'],
            reopen=event['reopen'],revision_binding=event['revision_binding'],
            prior_submission=base['old_work'] if event['phase']=='initial' else base['new_work'])
        if revision != expected:
            raise ValueError('role revision differs from its exact paid owner work request and reviewed submission')
        return
    accepted = _peer_update_paid_result(db, root, project, version, chain, event['source'], event['claim_binding'])
    expected = dict(binding=row['binding'], source=event['source'], claim_binding=event['claim_binding'],
                    producer=event['producer'], decision=event['decision'], workspace_binding=event['workspace_binding'],
                    repair_binding=accepted['repair_binding'],
                    reopen=event['reopen'], revision_binding=event['revision_binding'],
                    prior_submission=accepted['effective_base']['old_work'] if event['phase'] == 'initial'
                    else accepted['effective_base']['new_work'])
    if revision != expected:
        raise ValueError('role revision differs from its exact paid owner request and prior submission')


def _stalled_business_inputs_paid(db, root, project, version, chain, packet, *, visiting, owner_memo, scope_memo):
    """Prove opinions actually visible at this immutable business prefix."""
    from . import research_team_tools as tools
    rows = team_dispatch._history(db, version)
    for task in packet['tasks']:
        _require_tool_scope(db, root, project, version, chain,
            {ref: item['value'] for ref, item in task['source_scope'].items()},
            visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        if task['returned'] is not None:
            _peer_update_work_proof(db, root, project, version, chain, task['task_id'], task['returned']['work_id'],
                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        if task['progress'] is None:
            continue
        progress = task['progress']
        notebook_id = team_dispatch.status(db, version)['notebook']
        saved = next((row['event'] for row in team_dispatch.ws.history(db, team_dispatch.ws._subject(notebook_id))
                      if row['binding'] == progress['progress_binding']), None)
        if saved is None or saved['op'] != 'progress' or saved['task_id'] != task['task_id']:
            raise ValueError('stalled progress has no exact original workspace record')
        checkpoint = next((row['event'] for row in rows if row['event']['op'] == 'checkpoint'
                           and row['event']['task_id'] == task['task_id']
                           and row['event']['binding'] == saved['request_binding']
                           and row['event']['progress'] == saved['progress']), None)
        sent = next((row['event'] for row in rows if row['event']['op'] == 'dispatch'
                     and row['event']['task_id'] == task['task_id']
                     and row['event']['request']['binding'] == saved['request_binding']), None)
        if checkpoint is None or sent is None or saved.get('action_receipt') != checkpoint.get('action_receipt'):
            raise ValueError('stalled progress lacks its actual checkpoint and original request')
        expected = dict(task_progress=checkpoint.get('authored_changes',saved['progress']))
        if checkpoint.get('action_receipt') is not None:
            _verify_action_repair_completion(db, root, project, version, chain, checkpoint['action_receipt'], saved['progress'], visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        elif (sdk_producer := _method_harness_action_producer(db, root, project, version, chain, sent, expected,
                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)) is not None:
            if sdk_producer['source_scope'] != checkpoint['source_scope']:
                raise ValueError('stalled SDK progress differs from its exact consumed sources')
        elif checkpoint['source_scope']:
            sources = [tools.validate_source(db, version, ref) for ref in checkpoint['source_scope']]
            if any(item['task_id'] != task['task_id'] or item['request_binding'] != saved['request_binding'] for item in sources):
                raise ValueError('stalled progress tool scope belongs to another exact role step')
            turn = max(item['turn'] for item in sources)
            actual = _confirm_tool_completion(db, root, project, version, chain, sent['request'], turn, expected, visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
            if actual['source_scope'] != checkpoint['source_scope']:
                raise ValueError('stalled progress differs from its actual consumed tool scope')
        else:
            actual = _known_reply(root, project, sent['role'], task_ticket(project, version, sent['request']),
                                  chain)
            if not isinstance(actual,dict) or set(actual)!={'task_progress'}:
                raise ValueError('stalled progress lacks its actual paid role reply')
            assignment=json.loads(sent['task']['assignment'])
            if 'authored_changes' in checkpoint and actual != expected:
                raise ValueError('progress change differs from the paid role reply')
            normalized=team_dispatch.parse_progress(team_dispatch.authored_progress(actual['task_progress'],assignment),
                progress_protocol=assignment.get('progress_protocol'),specialist=True)
            if normalized!=saved['progress']:
                raise ValueError('stalled progress lacks its actual paid role reply')
    _require_tool_scope(db, root, project, version, chain, packet['materials'],
                        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)


def _verify_method_format_terminal(db,root,project,version,chain,family):
    from app.research_lab import method_harness_transport as protocol,method_transport_recovery
    context=family['sdk_context']
    if (context['project'],context['version'],context['chain'])!=(project,version,chain):
        raise ValueError('SDK terminal belongs to another original task chain')
    for row in context['failures']:
        event=row['event']
        issued=protocol.require_request(db,project,version,chain,context['packet'],event['step'])
        with dialogue.connection(root) as ledger:
            attempt=method_transport_recovery.resolve(ledger,project,issued['ticket'],chain=chain,wire=protocol.wire_packet(issued))
        if (attempt is None or event['ticket']!=issued['ticket'] or event['receipt_hash']!=seal(attempt['result'])
                or event['code']!=_method_format_code(attempt['result'],issued)):
            raise ValueError('SDK terminal lacks its exact paid failure receipt')


def _stalled_owner_source_paid(db, root, project, version, chain, source_binding, *, for_send=False,
                              visiting=frozenset(), owner_memo=None, scope_memo=None):
    from app.research_lab import team_stalled_review as stalled, team_rejection as rejection
    row = stalled.require_owner_source(db, version, source_binding)
    packet, debt = row['event']['packet'], row['event']['legacy_debt']
    source = packet['source']
    family = stalled._family(db, version, source)
    terminal = family['result']
    if packet['project'] != project or packet['task_kind'] != family['origin']['kind']:
        raise ValueError('stalled owner source differs from its actual project and task kind')
    if source['stage']=='method_format':
        _verify_method_format_terminal(db,root,project,version,chain,family)
    else:
        if source['stage'] == 'task_action':
            from app.research_lab import team_action_repair as domain
        elif source['stage'] == 'assistance':
            from app.research_lab import team_assistance_repair as domain
        else:
            from app.research_lab import team_primary_repair as domain
        domain.require_base(db, version, family['origin'], current=False)
        if packet['project'] != project or packet['task_kind'] != family['origin']['kind']:
            raise ValueError('stalled owner source differs from its actual project and task kind')
        original = dict(binding=terminal['binding'], raw=terminal['raw'], producer=terminal['producer'],
                        claim_binding=terminal['claim_binding'], errors=terminal.get('errors'))
        _verify_rejection_producer(db, root, project, version, chain, family, original, family['origin'],
                                   stage=source['stage'], request_binding=source['request_binding'])
    if family['origin']['kind'] == 'assistance':
        _stalled_owner_parent_paid(db,root,project,version,chain,packet,family,
            visiting=visiting,owner_memo=owner_memo,scope_memo=scope_memo)
    legacy = stalled.replay(db, version, source)
    for item in debt:
        if item['model_status'] == 'unattempted':
            continue
        if item['model_status'] not in ('returned', 'rejected'):
            raise ValueError('stalled source contains unresolved legacy transport')
        if item['kind'] == 'review':
            old = legacy['claim']
            projected = _stalled_review_projection(db, root, project, version, chain, old, item['ticket'])
            slot = 'review_stalled'
        else:
            repairs = rejection.replay(db, version, 'stalled_review', legacy['claim']['binding'])
            old = next(claim['packet'] for claim in repairs['claims'] if claim['packet']['binding'] == item['claim_binding'])
            projected = _stalled_review_repair_projection(db, root, project, version, chain, old, item['ticket'])
            slot = 'repair_stalled_review'
        actual = _known_reply(root, project, slot, item['ticket'], chain)
        if item['model_status'] == 'returned' and actual is None:
            raise ValueError('stalled legacy debt lacks its exact original paid reply')
    if for_send:
        gate = _legacy_stalled_handoff(db, root, project, version, source)
        if gate['pending'] or gate['settled'] or gate['legacy_debt'] != debt:
            raise ValueError('stalled owner cannot bypass unresolved or changed legacy transport')
    _stalled_business_inputs_paid(db, root, project, version, chain, packet,
        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    return row


def _stalled_owner_parent_paid(db,root,project,version,chain,packet,family,*,visiting,owner_memo,scope_memo):
    from app.research_lab import team_owner_work as owner
    origin=family['origin']
    parent=consultation.require_parent_origin(db,version,origin['task_id'],origin['request_binding'])
    if parent['kind'] != 'owner_stage':
        return
    context=packet['peer_context']
    if (set(context) != {'protocol','request_id','helper_task_id','parent_origin','parent_ask','failure_message_id','terminal'}
            or context['protocol'] != 'owner_helper_parent_v1' or context['parent_origin'] != parent
            or context['request_id'] != origin['request_id'] or context['helper_task_id'] != origin['task_id']):
        raise ValueError('stalled helper differs from its exact actual requesting owner context')
    ask_packet,receipt=_owner_step_paid(db,root,project,version,chain,parent['owner_work_id'],parent['step_binding'],
        visiting=visiting,owner_memo=owner_memo,scope_memo=scope_memo)
    if (receipt['output_kind'] != 'ask_role' or ask_packet['stage_origin'] != parent['stage_origin']
            or context['parent_ask'] != dict(step_binding=parent['step_binding'],result_binding=receipt['result_binding'],
                application_binding=receipt['application']['binding'],ask_role=receipt['value'])):
        raise ValueError('stalled helper parent question lacks its exact actual paid AskRole and application')
    terminal=consultation.require_repair_terminal(db,version,context['request_id'],context['terminal']['message_id'])
    message=terminal['message']
    expected={key:message[key] for key in ('message_id','family','claim_binding','result_binding','status','producer','hold_opinion','safe_errors')}
    failure=consultation.require_failure(db,version,origin['request_id'],origin['task_id'],origin['request_binding'])
    if (context['terminal'] != expected or context['failure_message_id'] != failure['message_id']
            or message['parent_origin'] != parent or message['task_id'] != origin['task_id']
            or message['binding'] != origin['request_binding'] or message['result_binding'] != packet['source']['terminal_result_binding']
            or message['status'] != packet['source']['terminal_status']
            or message['family'] != {key:packet['source'][key] for key in ('stage','request_binding')}):
        raise ValueError('stalled helper source differs from its actual paid terminal and original failure')
    parent_scope=owner._require_input_scope(db,version,ask_packet,memo=scope_memo,visiting=frozenset())
    for scope in (parent_scope,terminal['source_scope']):
        if any(packet['materials'].get(ref) != value or packet['source_versions'].get(ref) != scope['source_versions'][ref]
               for ref,value in scope['materials'].items()):
            raise ValueError('stalled helper source omits the full actual parent Ask or terminal input scope')


def _stalled_owner_paid_result(db, root, project, version, chain, source_binding, result_binding, *,
                              visiting=frozenset(), owner_memo=None, scope_memo=None):
    from app.research_lab import team_stalled_work as stage, team_owner_work as owner
    owner_memo = _owner_history_memo(db,root,owner_memo)
    scope_memo = {} if scope_memo is None else scope_memo
    actual = stage._require_owner_review(db, version, source_binding, result_binding,
                                         scope_memo=scope_memo, visiting=frozenset())
    packet, receipt = _owner_step_paid(db, root, project, version, chain,
        actual['receipt']['owner_work_id'], actual['receipt']['step_binding'],
        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    scope = owner._require_input_scope(db, version, packet, memo=scope_memo, visiting=frozenset())
    if (actual['receipt'] != receipt or actual['decision'] != receipt['value']
            or actual['producer'] != receipt['producer'] or actual['input_scope'] != scope
            or actual['effective_origin'] != 'owner_work' or actual['result_binding'] != result_binding
            or actual['source_snapshot']['binding'] != source_binding
            or packet['activation'] != dict(stage='stalled_review', source_binding=source_binding)
            or receipt['output_kind'] != 'business_decision'
            or receipt['application'] != dict(kind='business_decision', binding=result_binding)):
        raise ValueError('stalled business application differs from its exact paid full-scope owner result')
    applied = next(row for row in team_dispatch._history(db,version) if row['binding']==actual['application']['binding'])
    if (applied['event']['op']=='assistance_replaced'
            and applied['event'].get('parent_origin',{}).get('kind')=='owner_stage'):
        points=team_dispatch.require_owner_wait_prefixes(db,version,applied['binding'])
        _owner_wait_prefixes_paid(db,root,project,version,chain,points,
            visiting=visiting,owner_memo=owner_memo,scope_memo=scope_memo)
    return actual


def _owner_wait_prefixes_paid(db,root,project,version,chain,points,*,visiting,owner_memo,scope_memo):
    """Waiting and released continue actions both require their actual paid receipt."""
    from app.research_lab import team_owner_work as owner
    seen=set()
    for point in points:
        if set(point)!={'owner_work_id','journal_prefix_binding','last_applied'} or point['owner_work_id'] in seen:
            raise ValueError('owner wait proof has an invalid or repeated actual prefix')
        seen.add(point['owner_work_id'])
        receipt=point['last_applied']
        rows=owner.history(db,version,point['owner_work_id'])
        matches=[index for index,row in enumerate(rows) if row['binding']==point['journal_prefix_binding']]
        if len(matches)!=1 or receipt['owner_work_id']!=point['owner_work_id'] or receipt['application'] is None:
            raise ValueError('owner wait action has no exact applied historical prefix')
        prefix=rows[:matches[0]+1]
        if (not any(row['binding']==receipt['result_binding'] and row['event']['op']=='result'
                    and row['event']['step_binding']==receipt['step_binding'] for row in prefix)
                or not any(row['event']['op']=='application' and row['event']['step_binding']==receipt['step_binding']
                           and row['event']['application']==receipt['application'] for row in prefix)):
            raise ValueError('owner wait release is not actually applied within its saved prefix')
        _,actual=_owner_step_paid(db,root,project,version,chain,point['owner_work_id'],receipt['step_binding'],
            visiting=visiting,owner_memo=owner_memo,scope_memo=scope_memo)
        if actual!=receipt:
            raise ValueError('owner wait release differs from its exact actual paid receipt')
        _verify_owner_work_completion(db,root,project,version,chain,receipt,
            visiting=visiting,owner_memo=owner_memo,scope_memo=scope_memo)


def _verify_current_owner_helper_wait(db,root,project,version,chain,task_id,*,visiting=frozenset(),owner_memo=None,scope_memo=None):
    # This fresh, read-only check is separate from the closed historical event.
    # It also admits a legitimate old ready assignee without rewriting its row.
    row=team_dispatch.require_assistance_successor(db,version,task_id)
    points=team_dispatch.require_current_owner_wait_prefixes(db,version,row['binding'])
    _owner_wait_prefixes_paid(db,root,project,version,chain,points,
        visiting=visiting,owner_memo={} if owner_memo is None else owner_memo,
        scope_memo={} if scope_memo is None else scope_memo)


def _legacy_stalled_handoff(db, root, project, version, source):
    """Facts for this source only; never send, clear a claim, or reserve a grant."""
    from app.research_lab import team_stalled_review as stalled, team_rejection as rejection

    source = stalled._source(source)
    saved = stalled.replay(db, version, source)
    debt, pending, specs = [], [], []
    if saved is not None:
        claim = saved['claim']
        if claim['project'] != project or claim['version'] != version:
            raise ValueError('legacy stalled claim belongs to another project or review')
        rows = stalled._history(db, version, source)
        result = next((row for row in rows if row['event']['op'] in ('accepted', 'rejected')), None)
        specs.append(dict(kind='review', subject=stalled._subject(version, source), packet=claim,
            slot='review_stalled', ticket=stalled.ticket(claim), result=result))
        family = rejection.replay(db, version, 'stalled_review', claim['binding'])
        if family is not None:
            history = rejection.history(db, version, 'stalled_review', claim['binding'])
            for item in family['claims']:
                packet = item['packet']
                result = next((row for row in history if row['event']['op'] == 'result'
                               and row['event']['claim_binding'] == packet['binding']), None)
                specs.append(dict(kind='repair', subject=['team_rejection_v1', version, 'stalled_review', claim['binding']],
                    packet=packet, slot='repair_stalled_review', ticket=item['ticket'], result=result))
    with dialogue.connection(root) as ledger:
        ledger.execute('BEGIN')
        grants = ([(json.loads(row['document']), bool(row['revoked'])) for row in
                   ledger.execute('SELECT document,revoked FROM model_grants')]
                  if ledger.execute("SELECT 1 FROM sqlite_master WHERE name='model_grants'").fetchone() else [])
        receipts = (ledger.execute('SELECT grant_id,request_key,result,input_document FROM model_receipts').fetchall()
                    if ledger.execute("SELECT 1 FROM sqlite_master WHERE name='model_receipts'").fetchone() else [])
        links = (ledger.execute('SELECT request_key,chain_id,grant_id FROM chain_model_links WHERE project_id=?', (project,)).fetchall()
                 if ledger.execute("SELECT 1 FROM sqlite_master WHERE name='chain_model_links'").fetchone() else [])
    expected_tickets = {item['ticket'] for item in specs}

    def block(item, reason):
        value = dict(slot=item['slot'], ticket=item['ticket'], claim_binding=item['packet']['binding'], reason=reason)
        if value not in pending:
            pending.append(value)

    for item in specs:
        packet, result = item['packet'], item['result']
        event = result['event'] if result is not None else None
        status = (event['status'] if item['kind'] == 'repair' else event['op']) if event else 'claimed'
        wire = _Provider._messages(packet)
        wire_hash = seal(wire)
        purpose = 'precompute_team:' + item['slot']
        active_grants = []
        for grant, revoked in grants:
            if (grant['project_id'] != project or grant['purpose'] != purpose or grant['packet_hash'] != wire_hash
                    or revoked or grant['expires_at'] <= time.time()):
                continue
            used = [json.loads(row['result']) for row in receipts if row['grant_id'] == grant['grant_id']]
            # ModelAccess counts persisted attempts against this exact grant.
            # A settled one-call grant cannot send again while revoke() waits.
            exhausted = (type(grant['max_calls']) is int and len(used) >= grant['max_calls']
                         and all(result['status'] in ('returned', 'rejected') for result in used))
            if not exhausted:
                active_grants.append(grant)
        if active_grants:
            block(item, 'active_grant')
        attempted = [row for row in receipts if row['request_key'] == item['ticket']]
        matching_links = [row for row in links if row['request_key'] == item['ticket']]
        model_status = 'unattempted'
        if event is not None and event['producer'] != dict(slot=item['slot'], ticket=item['ticket'], wire_hash=wire_hash):
            block(item, 'local_producer_differs_from_original_wire')
        if len(attempted) > 1 or len(matching_links) > 1:
            raise ValueError('legacy stalled ticket has ambiguous original receipts')
        if matching_links and not attempted:
            block(item, 'linked_receipt_missing')
        if attempted:
            actual = json.loads(attempted[0]['result'])
            model_status = actual['status']
            if model_status not in ('unknown', 'returned', 'rejected'):
                raise ValueError('legacy stalled model receipt has an invalid status')
            if len(matching_links) != 1 or matching_links[0]['grant_id'] != attempted[0]['grant_id']:
                block(item, 'receipt_link_missing')
            elif model_status == 'unknown':
                block(item, 'original_receipt_unknown')
            elif model_status == 'returned':
                raw = _known_reply(root, project, item['slot'], item['ticket'], matching_links[0]['chain_id'])
                if raw is None:
                    block(item, 'returned_receipt_not_usable')
                elif event is None:
                    block(item, 'returned_unintaken')
                elif event['raw'] != raw:
                    block(item, 'local_result_differs_from_paid_reply')
            elif event is not None:
                block(item, 'local_result_has_no_returned_reply')
        elif event is not None:
            block(item, 'local_result_unpaid')
        debt.append(dict(kind=item['kind'], subject=item['subject'], claim_binding=packet['binding'], ticket=item['ticket'],
            status=status, result_binding=result['binding'] if result else None, model_status=model_status,
            safe_errors=(event.get('errors') if item['kind'] == 'repair' else event.get('safe_errors')) if event else None,
            hold_opinion=(rejection.Hold.model_validate(event['raw']).model_dump(exclude={'hold'})
                          if event is not None and status == 'hold' else None)))
    # Normal writers persist a claim before granting. A retained actual receipt
    # without that claim is not an unattempted source and cannot be bypassed.
    grant_by_id = {grant['grant_id']: grant for grant, _ in grants}
    for receipt in receipts:
        grant = grant_by_id.get(receipt['grant_id'])
        if (grant is None or grant['project_id'] != project or receipt['request_key'] in expected_tickets
                or grant['purpose'] not in ('precompute_team:review_stalled', 'precompute_team:repair_stalled_review')):
            continue
        wire = json.loads(receipt['input_document'])
        body = json.loads(wire[1]['content'])
        origin = body['evidence'] if grant['purpose'].endswith(':repair_stalled_review') else body
        if origin.get('source') == source and origin.get('version') == version:
            pending.append(dict(slot=grant['purpose'].split(':', 1)[1], ticket=receipt['request_key'],
                claim_binding=body['binding'], reason='original_claim_missing'))
    settled = False
    if saved is not None and saved['status'] == 'accepted':
        application = saved['application']
        rows = team_dispatch._history(db, version)
        applied = next((row for row in rows if application is not None and row['binding'] == application['binding']), None)
        kinds = {'stalled_stop':'stalled_stop', 'task_replaced':'task_replaced',
                 'assistance_stop':'assistance_stopped', 'assistance_replaced':'assistance_replaced'}
        if (application is None or applied is None or kinds.get(application['kind']) != applied['event']['op']
                or applied['event']['decision'] != saved['decision']):
            block(specs[-1], 'legacy_application_incomplete')
        elif application['kind'] in ('task_replaced', 'assistance_replaced'):
            require = team_dispatch.require_successor if application['kind'] == 'task_replaced' else team_dispatch.require_assistance_successor
            if require(db, version, applied['event']['assignment']['task_id']) != applied:
                block(specs[-1], 'legacy_application_differs')
        else:
            event = applied['event']
            if (event['source'] != source or event['claim_binding'] != saved['claim']['binding']
                    or event['repair_binding'] != saved['repair_binding'] or event['producer'] != saved['effective_producer']):
                block(specs[-1], 'legacy_application_differs')
        settled = not pending
    return dict(legacy_debt=debt, pending=pending, settled=settled)


def _stalled_review_projection(db, root, project, version, chain_id, packet, ticket):
    """Reconstruct an archived original wire; never grant a new send."""
    from app.research_lab import team_rejection, team_stalled_review

    chain = chain_budget.project_status(root, project)['chain']
    if (not chain or chain['chain_id'] != chain_id or not chain.get('team_authorization')
            or chain['root_project'] != project):
        raise ValueError('current project team authorization required for stalled review')
    if (packet.get('project') != project or packet.get('version') != version
            or packet.get('origin_kind') != 'stalled_rejection'
            or ticket != stalled_review_ticket(project, version, packet) or ticket != team_stalled_review.ticket(packet)):
        raise ValueError('stalled review differs from its exact project, source or ticket')
    source = packet['source']
    if (set(source) != {'stage', 'request_binding', 'terminal_result_binding', 'terminal_status'}
            or source['stage'] not in ('primary', 'assistance', 'task_action') or source['terminal_status'] not in ('hold', 'no_progress')):
        raise ValueError('unsupported stalled business source')
    team_stalled_review.require_claim(db, version, packet, current=False)
    record = team_stalled_review.replay(db, version, source)
    if record is None or record['claim'] != packet or record['ticket'] != ticket:
        raise ValueError('stalled review has no exact persisted claim')
    family = team_rejection.replay(db, version, source['stage'], source['request_binding'])
    terminal = family['result'] if family else None
    if (terminal is None or family['status'] != source['terminal_status']
            or terminal['status'] != source['terminal_status'] or terminal['binding'] != source['terminal_result_binding']
            or packet['task_kind'] != family['origin']['kind']):
        raise ValueError('stalled review does not originate from its exact retained business terminal')
    if source['stage'] == 'task_action':
        from app.research_lab import team_action_repair as origin_domain
    elif source['stage'] == 'assistance':
        from app.research_lab import team_assistance_repair as origin_domain
    else:
        from app.research_lab import team_primary_repair as origin_domain
    origin_domain.require_base(db, version, family['origin'], current=False)
    original = dict(binding=terminal['binding'], raw=terminal['raw'], producer=terminal['producer'],
                    claim_binding=terminal['claim_binding'], errors=terminal.get('errors'))
    _verify_rejection_producer(db, root, project, version, chain_id, family, original, family['origin'],
                               stage=source['stage'], request_binding=source['request_binding'])
    _require_tool_scope(db, root, project, version, chain_id, packet['materials'])
    for task in packet['tasks']:
        _require_tool_scope(db, root, project, version, chain_id,
                            {ref: item['value'] for ref, item in task['source_scope'].items()})
    return packet


def _stalled_review_repair_projection(db, root, project, version, chain_id, packet, ticket):
    """Reconstruct an archived repair wire; never grant a new send."""
    from app.research_lab import team_rejection, team_stalled_review

    chain = chain_budget.project_status(root, project)['chain']
    if (not chain or chain['chain_id'] != chain_id or not chain.get('team_authorization')
            or chain['root_project'] != project):
        raise ValueError('current project team authorization required for stalled repair')
    if (packet.get('project') != project or packet.get('version') != version or packet.get('stage') != 'stalled_review'
            or ticket != stalled_review_repair_ticket(project, version, packet)):
        raise ValueError('stalled repair ticket differs from its exact project, version or family')
    base = packet['evidence']
    original = team_stalled_review.replay(db, version, base['source'])
    if (original is None or original['claim']['binding'] != base['original_claim_binding']
            or packet['request_binding'] != base['original_claim_binding']
            or base['task_kind'] != original['claim']['task_kind']):
        raise ValueError('stalled repair belongs to another original lead claim')
    family = team_rejection.replay(db, version, 'stalled_review', packet['request_binding'])
    claims = [item for item in family['claims'] if item['packet'] == packet and item['ticket'] == ticket] if family else []
    if len(claims) != 1:
        raise ValueError('stalled repair has no exact persisted claim')
    team_rejection.require_current_claim(db, version, 'stalled_review', packet['request_binding'], packet, base_request=base)
    team_stalled_review.require_repair_base(db, version, base, current=False)
    rejections = [item for item in family['rejections'] if item['binding'] == packet['rejection_binding']]
    if len(rejections) != 1 or packet['parent_claim_binding'] != rejections[0]['claim_binding']:
        raise ValueError('stalled repair has no exact rejected parent')
    _verify_rejection_producer(db, root, project, version, chain_id, family, rejections[0], base,
                               stage='stalled_review', request_binding=packet['request_binding'])
    _require_tool_scope(db, root, project, version, chain_id, base['materials'])
    for task in base['tasks']:
        _require_tool_scope(db, root, project, version, chain_id,
                            {ref: item['value'] for ref, item in task['source_scope'].items()})
    return packet


def verify_stalled_review_completion(root, project, version, chain, record):
    """Prove an accepted stalled decision under the current open-review guard."""
    _, _, current, path = _scope(root, project)
    if current != version or not path.is_file():
        raise ValueError('stalled completion is outside the current open review')
    with specialist_rounds.read_snapshot(path) as db:
        return _verify_stalled_review_completion(db,root,project,version,chain,record)


def _verify_stalled_review_completion(db,root,project,version,chain,record,*,
                                      visiting=frozenset(),owner_memo=None,scope_memo=None):
    """Complete proof in the caller's existing owned view; no current checks cached."""
    from app.research_lab import team_stalled_review
    owner_memo=_owner_history_memo(db,root,owner_memo)
    scope_memo={} if scope_memo is None else scope_memo
    if record.get('effective_origin') == 'owner_work':
        actual = _stalled_owner_paid_result(db, root, project, version, chain,
            record['source_binding'], record['owner_result_binding'],
            visiting=visiting,owner_memo=owner_memo,scope_memo=scope_memo)
        snapshot = actual['source_snapshot']['event']['packet']
        expected = dict(source=snapshot['source'],task_kind=snapshot['task_kind'],effective_origin='owner_work',
            source_binding=actual['source_snapshot']['binding'],owner_result_binding=actual['result_binding'],
            decision=actual['decision'],producer=actual['producer'],application=actual['application'],input_scope=actual['input_scope'])
        if record != expected:
            raise ValueError('stalled summary differs from its exact actual paid owner application')
        return
    saved = team_stalled_review.replay(db, version, record['source'])
    if (saved is None or saved['status'] != 'accepted' or saved['claim']['binding'] != record['claim_binding']
            or record.get('task_kind') != saved['claim']['task_kind']
            or saved['decision'] != record['decision'] or saved['effective_raw'] != record['decision']
            or saved['effective_producer'] != record['producer'] or saved['repair_binding'] != record['repair_binding']
            or saved['application'] != record['application']
            or saved['application'] is None):
        raise ValueError('stalled decision differs from its accepted application')
    if record['repair_binding'] is None:
        packet, ticket = saved['claim'], saved['ticket']
        producer = dict(slot='review_stalled', ticket=ticket, wire_hash=seal(_Provider._messages(packet)))
        projected = _stalled_review_projection(db, root, project, version, chain, packet, ticket)
        expected_raw = saved['raw']
    else:
        from app.research_lab import team_rejection
        family = team_rejection.replay(db, version, 'stalled_review', saved['claim']['binding'])
        claims = [item for item in family['claims'] if item['packet']['binding'] == record['repair_binding']] if family else []
        if len(claims) != 1:
            raise ValueError('stalled completion has no exact effective repair claim')
        packet, ticket = claims[0]['packet'], claims[0]['ticket']
        producer = dict(slot='repair_stalled_review', ticket=ticket, wire_hash=seal(_Provider._messages(packet)))
        results = [row['event'] for row in team_rejection.history(db, version, 'stalled_review', saved['claim']['binding'])
                   if row['event']['op'] == 'result' and row['event']['claim_binding'] == packet['binding']]
        if (len(results) != 1 or results[0]['status'] != 'accepted' or results[0]['raw'] != saved['effective_raw']
                or results[0]['producer'] != producer):
            raise ValueError('stalled effective decision differs from its accepted repair result')
        projected = _stalled_review_repair_projection(db, root, project, version, chain, packet, ticket)
        expected_raw = saved['effective_raw']
    if saved['effective_producer'] != producer:
        raise ValueError('stalled completion differs from its actual producing wire')
    application = saved['application']
    applied_row = next((row for row in team_dispatch._history(db, version)
                        if row['binding'] == application['binding']), None)
    if applied_row is None:
        raise ValueError('stalled completion has no persisted task application')
    applied = applied_row['event']
    if saved['claim']['task_kind'] == 'assistance':
        request_id = saved['claim']['peer_context']['request_id']
        request = consultation.view(db, version, request_id)
        if saved['decision']['action'] == 'replace_task':
            creator = dict(source=record['source'], claim_binding=saved['claim']['binding'],
                           repair_binding=record['repair_binding'], producer=producer)
            if (application['kind'] != 'assistance_replaced' or applied['op'] != 'assistance_replaced'
                    or applied['project'] != project or applied['creator'] != creator or applied['decision'] != saved['decision']
                    or team_dispatch.require_assistance_successor(db, version, applied['assignment']['task_id']) != applied_row):
                raise ValueError('assistance stalled completion differs from its exact reassignment application')
            messages = [message for message in request['messages'] if message['op'] == 'reassignment'
                        and message['replacement_binding'] == application['binding']]
            if len(messages) != 1:
                raise ValueError('assistance reassignment has no unique exact parent message')
            message = consultation.require_reassignment(db, version, request_id, messages[0]['message_id'])
            if (message['claim_binding'] != saved['claim']['binding'] or message['repair_binding'] != record['repair_binding']
                    or message['producer'] != producer or message['decision'] != saved['decision']
                    or message['source'] != record['source'] or message['new_helper_task_id'] != applied['assignment']['task_id']):
                raise ValueError('assistance reassignment message differs from its exact paid lead application')
        elif (saved['decision']['action'] != 'stop_affected' or application['kind'] != 'assistance_stop'
                or applied['op'] != 'assistance_stopped' or applied['project'] != project
                or applied['source'] != record['source'] or applied['claim_binding'] != saved['claim']['binding']
                or applied['repair_binding'] != record['repair_binding'] or applied['producer'] != producer
                or applied['decision'] != saved['decision']):
            raise ValueError('assistance stalled completion differs from its exact stop application')
        else:
            messages = [message for message in request['messages'] if message['op'] == 'disposition'
                        and message['stop_binding'] == application['binding']]
            if len(messages) != 1:
                raise ValueError('assistance stop has no unique exact parent disposition')
            message = consultation.require_disposition(db, version, request_id, messages[0]['message_id'])
            if (message['claim_binding'] != saved['claim']['binding'] or message['repair_binding'] != record['repair_binding']
                    or message['producer'] != producer or message['decision'] != saved['decision']
                    or message['source'] != record['source']):
                raise ValueError('assistance disposition differs from its exact paid lead application')
    elif saved['claim']['task_kind'] != 'primary':
        raise ValueError('stalled completion has an unsupported actual task kind')
    elif saved['decision']['action'] == 'stop_affected':
        if (application['kind'] != 'stalled_stop' or applied['op'] != 'stalled_stop'
                or applied['project'] != project or applied['source'] != record['source']
                or applied['claim_binding'] != saved['claim']['binding'] or applied['repair_binding'] != record['repair_binding']
                or applied['producer'] != producer or applied['decision'] != saved['decision']
                or applied['affected_task_ids'] != saved['decision']['affected_task_ids']):
            raise ValueError('stalled completion differs from its exact stop application')
    elif saved['decision']['action'] == 'replace_task':
        creator = dict(source=record['source'], claim_binding=saved['claim']['binding'],
                       repair_binding=record['repair_binding'], producer=producer)
        if (application['kind'] != 'task_replaced' or applied['op'] != 'task_replaced'
                or applied['project'] != project or applied['creator'] != creator or applied['decision'] != saved['decision']
                or team_dispatch.require_successor(db, version, applied['assignment']['task_id']) != applied_row):
            raise ValueError('stalled completion differs from its exact successor application')
    else:
        raise ValueError('stalled completion has an unsupported application action')
    if _known_reply(root, project, producer['slot'], ticket, chain, expected_wire_hash=producer['wire_hash']) != expected_raw:
        raise ValueError('stalled completion lacks its exact paid original reply')


def _verify_successor_origin(db, root, project, version, chain, task_id, *, visiting=frozenset(), owner_memo=None, scope_memo=None):
    """A locally registered primary task cannot authorize its own model sends."""
    from app.research_lab import team_stalled_review

    job = team_dispatch.status(db, version)['tasks'][task_id]
    if job['predecessor_task_id'] is None:
        if job['creator'] is not None or job['creator_application'] is not None:
            raise ValueError('original task has an inconsistent successor creator')
        if job['kind'] == 'primary':
            from app.research_lab import team_owner_work
            if job.get('owner_assignment') is not None:
                from app.research_lab import team_work_assignment
                publication = team_work_assignment.require_task(db, version, task_id,
                    job['owner_assignment'])['row']
            else:
                publication = team_dispatch.require_primary_origin(db, version, task_id)
            event = publication['event']
            receipt = team_owner_work.require_result(db, version, event['owner_work_id'], event['owner_step_binding'])
            _verify_owner_work_completion(db, root, project, version, chain, receipt,
                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        return
    if job['kind'] == 'assistance':
        row = team_dispatch.require_assistance_successor(db, version, task_id)
        application_kind = 'assistance_replaced'
    elif job['kind'] == 'primary':
        row = team_dispatch.require_successor(db, version, task_id)
        application_kind = 'task_replaced'
    else:
        raise ValueError('successor has an unsupported task kind')
    creator = row['event']['creator']
    if (job['creator'] != creator or job['creator_application'] != row['binding']
            or row['event']['assignment']['task_id'] != task_id):
        raise ValueError('successor differs from its actual creator application')
    if creator.get('effective_origin') == 'owner_work':
        actual = _stalled_owner_paid_result(db, root, project, version, chain,
            creator['source_binding'], creator['owner_result_binding'], visiting=visiting,
            owner_memo=owner_memo, scope_memo=scope_memo)
        if (creator != dict(effective_origin='owner_work',source=actual['source_snapshot']['event']['packet']['source'],
                source_binding=actual['source_snapshot']['binding'],owner_result_binding=actual['result_binding'],producer=actual['producer'])
                or actual['application'] != dict(kind=application_kind,binding=row['binding'])):
            raise ValueError('successor has no exact actual paid owner creator')
        return
    saved = team_stalled_review.replay(db, version, creator['source'])
    if (saved is None or saved['claim']['binding'] != creator['claim_binding']
            or saved['repair_binding'] != creator['repair_binding'] or saved['effective_producer'] != creator['producer']
            or saved['application'] != dict(kind=application_kind, binding=row['binding'])):
        raise ValueError('successor has no exact accepted lead creator')
    proof = dict(source=creator['source'], task_kind=job['kind'], claim_binding=creator['claim_binding'], repair_binding=creator['repair_binding'],
                 decision=saved['decision'], producer=creator['producer'], application=saved['application'])
    verify_stalled_review_completion(root, project, version, chain, proof)


def _stalled_message_record(db, version, message, application):
    if message.get('effective_origin') == 'owner_work':
        from app.research_lab import team_stalled_work
        actual = team_stalled_work.require_owner_review(db,version,message['source_binding'],message['owner_result_binding'])
        return dict(source=message['source'],task_kind='assistance',effective_origin='owner_work',
            source_binding=message['source_binding'],owner_result_binding=message['owner_result_binding'],
            decision=message['decision'],producer=message['producer'],application=application,input_scope=actual['input_scope'])
    return dict(source=message['source'],task_kind='assistance',claim_binding=message['claim_binding'],
                repair_binding=message['repair_binding'],decision=message['decision'],producer=message['producer'],application=application)


def _verify_parent_dispositions(db, root, project, version, chain, sent, *, for_send=False,
                                visiting=frozenset(), owner_memo=None, scope_memo=None):
    """Prove only the owner messages actually frozen into this parent's wire."""
    if for_send:
        from app.research_lab import team_submission_source
        team_submission_source.require_current_materials(db, version, sent['task_id'], sent['task']['materials'])
    reconciliation = sent['request'].get('transport_reconciliation_binding')
    if reconciliation is not None:
        from app.research_lab import engineering_transport_reconciliation
        with dialogue.connection(root) as ledger:
            ledger.execute('BEGIN')
            source = engineering_transport_reconciliation.require_record(db, ledger, version, reconciliation)
        event = source['event']
        if (event['project'] != project or event['chain_id'] != chain
                or event['task_id'] != sent['task_id']
                or event['request_binding'] == sent['request']['binding']
                or event['source_versions'] != sent['source_versions']):
            raise ValueError('role continuation differs from its reconciled original transport')
    assignment = json.loads(sent['task']['assignment'])
    _verify_helper_action_origin(db, root, project, version, chain, sent,
        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    scope_memo = {} if scope_memo is None else scope_memo
    full = team_dispatch._require_input_scope(db, version, sent['task_id'],
        request_binding=sent['request']['binding'], scope_memo=scope_memo, visiting=visiting)
    if full is not None:
        event = full['row']['event']
        if event['op'] in ('owner_work_assigned', 'owner_tasks_assigned', 'primary_publication'):
            _verify_owner_assigned_origin(db, root, project, version, chain, sent,
                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        else:
            creator = event['creator']
            actual = _stalled_owner_paid_result(db, root, project, version, chain,
                creator['source_binding'], creator['owner_result_binding'],visiting=visiting,owner_memo=owner_memo,scope_memo=scope_memo)
            if (full['scope'] != actual['input_scope']
                    or actual['application']['binding'] != full['row']['binding']
                    or creator['producer'] != actual['producer']):
                raise ValueError('role input scope lacks its exact paid owner assignment application')
        # The complete paid owner input proves assignment authority. It does not
        # require forwarding that entire input to each independently scoped task.
        from app.research_lab import team_work_assignment
        material_protocol = assignment.get('task_material_protocol')
        selected = full
        if material_protocol is not None:
            if material_protocol != team_work_assignment.TASK_MATERIAL_PROTOCOL:
                raise ValueError('role task has an unknown material projection protocol')
            selected = team_work_assignment.selected_scope(db, version, sent['task_id'],
                request_binding=sent['request']['binding'], scope_memo=scope_memo, visiting=visiting)
            if selected is None or selected['row']['binding'] != full['row']['binding']:
                raise ValueError('role task material projection lost its assignment application')
        if (assignment['scope_application'] != full['row']['binding']
                or assignment['input_scope_fingerprint'] != seal(full['scope'])
                or any(sent['task']['materials'].get(ref) != value
                       or sent['source_versions'].get(ref) != selected['scope']['source_versions'][ref]
                       for ref,value in selected['scope']['materials'].items())):
            raise ValueError('role input scope lacks its exact paid owner assignment application')
        if material_protocol is not None:
            from app.research_lab.team_workspace import DYNAMIC_SOURCE_PREFIXES
            ordinary = {ref for ref in sent['task']['materials']
                        if not ref.startswith(DYNAMIC_SOURCE_PREFIXES)}
            if ordinary - set(selected['scope']['materials']):
                raise ValueError('role wire includes material outside its assigned task projection')
    rows = team_dispatch._history(db, version)
    positions = [index for index, row in enumerate(rows) if row['event']['op'] == 'dispatch'
                 and row['event']['task_id'] == sent['task_id'] and row['event']['request']['binding'] == sent['request']['binding']]
    if len(positions) != 1 or rows[positions[0]]['event'] != sent:
        raise ValueError('owner opinions have no exact frozen recipient dispatch')
    prior = rows[:positions[0]]
    dependency_claims = assignment.get('dependency_bindings')
    if dependency_claims is not None:
        prefix_state = team_dispatch._state(prior)
        target = prefix_state['tasks'][sent['task_id']]
        expected_dependencies = team_dispatch.dependency_bindings(target, prefix_state['tasks'])
        if dependency_claims != expected_dependencies:
            raise ValueError('role dependency bindings differ from their exact dispatch prefix')
        from app.research_lab import team_work_review, team_owner_work
        for parent_id, dependency in dependency_claims.items():
            if dependency['condition'] != 'reviewed':
                continue
            proof = team_work_review.require_dependency_review(db, version, parent_id,
                dependency['work_id'], dependency['review_binding'])
            event = proof['event']
            receipt = team_owner_work.require_result(db, version, event['owner_work_id'], event['owner_step_binding'])
            _verify_owner_work_completion(db, root, project, version, chain, receipt,
                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    selected = None
    for row in reversed(prior):
        event = row['event']
        if event['op'] not in ('coordination_decision', 'coordination_repair_decision', 'coordination_continuation_decision', 'coordination_owner_decision'):
            continue
        decision = event['decision']
        affected = ({item['task_id'] for item in decision['dependencies']} | set(decision['task_order'])
                    | set(decision['stopped_task_ids']) | {event['task_id']})
        if sent['task_id'] in affected:
            selected = event
            break
    if selected is not None and selected['op'] in ('coordination_continuation_decision', 'coordination_owner_decision'):
        from app.research_lab import team_owner_work
        prefix = team_dispatch._state(prior)
        expected = dict(case_id=selected['case_id'], claim_binding=selected['claim_binding'], action=selected['decision']['action'],
                        depends_on=prefix['tasks'][sent['task_id']]['depends_on'], priority=prefix['task_order'].index(sent['task_id']))
        expected.update(team_dispatch.coordination_reason_projection(db, version, selected, sent['task']['materials'], sent['source_versions']))
        if assignment['coordination_decisions'] != [expected]:
            raise ValueError('recipient owner opinion differs from its exact frozen scope projection')
        receipt = team_owner_work.require_result(db, version, selected['owner_work_id'], selected['owner_step_binding'])
        _verify_owner_work_completion(db, root, project, version, chain, receipt, visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    elif any('owner_step_binding' in value for value in assignment['coordination_decisions']):
        raise ValueError('recipient names an owner opinion outside its actual decision lineage')
    for request_id, messages in assignment['peer_messages'].items():
        for projected in messages:
            if projected['op'] not in ('peer_disposition', 'peer_reassignment'):
                continue
            if projected['op'] == 'peer_disposition':
                message = consultation.require_disposition(db, version, request_id, projected['message_id'])
                projection = consultation.disposition_projection
                application = dict(kind='assistance_stop', binding=message['stop_binding'])
            else:
                message = consultation.require_reassignment(db, version, request_id, projected['message_id'])
                projection = consultation.reassignment_projection
                application = dict(kind='assistance_replaced', binding=message['replacement_binding'])
            if (message['parent_task_id'] != sent['task_id']
                    or projected != projection(
                        message, sent['task']['materials'], sent['source_versions'])):
                raise ValueError('parent disposition differs from its exact frozen material projection')
            proof = _stalled_message_record(db,version,message,application)
            verify_stalled_review_completion(root, project, version, chain, proof)


def _verify_helper_action_origin(db, root, project, version, chain, sent, *, visiting=frozenset(),
                                 owner_memo=None, scope_memo=None):
    """A final ordinary ticket cannot launder an unpaid intermediate action repair."""
    if sent['request']['kind'] != 'assistance':
        return
    actual = consultation.require_repaired_action(db, version, sent['task_id'], sent['request']['binding'])
    if actual is None:
        return
    receipt = actual['receipt']
    request = consultation.view(db, version, json.loads(sent['task']['assignment'])['request_id'])
    failure = consultation.require_failure(db, version, request['request_id'], sent['task_id'], receipt['origin_request_binding'])
    if receipt['task_id'] != sent['task_id'] or failure['message_id'] != actual['failure_message_id']:
        raise ValueError('helper continuation differs from its actual failed action and repair application')
    _verify_action_repair_completion(db, root, project, version, chain, receipt, actual['value'],
        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)


def _role_origin(db, root, project, version, chain, base, *, stage, for_send=False, visiting=frozenset(), owner_memo=None, scope_memo=None):
    from . import research_team_tools as tools
    from app.research_lab import team_rejection

    if for_send:
        state = team_dispatch.status(db,version)
        sent = team_dispatch.dispatch_record(db,version,base['task_id'],base['request_binding'])
        if (base.get('project')!=project or base.get('version')!=version
                or base.get('kind') not in ('primary','assistance')
                or sent['request']['kind']!=base['kind'] or sent['role']!=base.get('role')
                or base['origin_ticket']!=task_ticket(project,version,sent['request'])):
            raise ValueError('role repair has no exact original task and role request')
        _require_current_role_repair_state(db,version,base,state,sent)
        family = team_rejection.replay(db,version,stage,base['origin_ticket'])
        if family is None or family['origin']!=base:
            raise ValueError('role repair has no exact saved origin')
        parent = state['tasks'][base['task_id']].get('parent_origin')
        if (family['origin_protocol']==team_rejection.ROLE_ORIGIN_V2 and
                (base.get('protocol')!=family['origin_protocol'] or base.get('parent_origin')!=parent)):
            raise ValueError('role repair parent differs from its applied current task')
        rows = db.execute("SELECT binding,body FROM specialist_rounds WHERE subject=? "
            "AND json_extract(body,'$.event.op')='collect' "
            "AND json_extract(body,'$.event.task_id')=? "
            "AND json_extract(body,'$.event.binding')=? "
            "AND json_extract(body,'$.event.error') IS NOT NULL LIMIT 2",
            (seal(team_dispatch._subject(version)),base['task_id'],base['request_binding'])).fetchall()
        if len(rows)!=1:
            raise ValueError('role repair has no unique retained original rejection')
        original = json.loads(rows[0][1])
        failure = original['event']
        if (seal(original)!=rows[0][0] or original['decision']['subject']!=team_dispatch._subject(version)
                or not isinstance(failure.get('rejected_reply'),dict) or failure.get('work_id') is not None):
            raise ValueError('role repair original rejection changed')
        consumed = tools.consumed_sources(db,version,base['task_id'],base['request_binding'])
        if base['source_scope']!=consumed:
            raise ValueError('role repair scope differs from its actual consumed evidence')
        _require_frozen_repair_contract(sent,base,project,version)
        sources = _require_current_registered_materials(db,root,project,version,chain,base['materials'],
                                                       recipient_task_id=base['task_id'])
        producer = base['origin_producer']
        if producer.get('slot')=='method_harness':
            from app.research_lab import method_harness_transport as harness
            harness.require_producer(producer,project=project,version=version,
                                     task_id=sent['task_id'],binding=sent['request']['binding'])
            if (failure.get('rejected_producer')!=producer or
                    _confirm_method_harness_completion(db,root,project,version,chain,sent['request'],
                        producer['sdk_step'],failure['rejected_reply'])!=producer):
                raise ValueError('role repair SDK rejection differs from its actual paid step')
            messages = harness.require_request(db,project,version,chain,sent['request'],producer['sdk_step'])['messages']
        else:
            role = sent['role']
            expected = (dict(slot='tool_'+role,
                ticket=seal(['precompute_team_tool',project,version,role,sent['request']['binding'],producer.get('tool_turn')]),
                wire_hash=producer.get('wire_hash'),tool_turn=producer.get('tool_turn'),source_scope=consumed)
                if consumed else dict(slot=role,ticket=base['origin_ticket'],wire_hash=producer.get('wire_hash')))
            if (producer!=expected or consumed and (type(producer['tool_turn']) is not int or producer['tool_turn']<0)
                    or failure.get('rejected_producer') not in (None,producer)):
                raise ValueError('role repair rejection has a different original producer')
            messages = _require_frozen_role_reply(root,project,chain,producer,failure['rejected_reply'],
                format_diagnostic=failure.get('receipt_kind')=='provider_format')
        return sent,failure,messages,consumed,sources

    rows = team_dispatch._history(db, version)
    sent = next((row["event"] for row in rows if row["event"]["op"] == "dispatch"
                 and row["event"]["task_id"] == base["task_id"]
                 and row["event"]["request"]["binding"] == base["request_binding"]), None)
    kind = base.get("kind")
    if (sent is None or base.get("project") != project or base.get("version") != version
            or kind not in ("primary", "assistance") or sent["request"]["kind"] != kind
            or base["role"] != sent["role"] or sent["role"] not in team_dispatch.TARGET
            or base["origin_ticket"] != task_ticket(project, version, sent["request"])):
        raise ValueError("role repair has no exact original task and role request")
    failures = [row["event"] for row in rows if row["event"]["op"] == "collect"
                and row["event"]["task_id"] == base["task_id"]
                and row["event"].get("binding") == base["request_binding"]
                and row["event"].get("error") is not None and isinstance(row["event"].get("rejected_reply"), dict)]
    if len(failures) != 1:
        raise ValueError("role repair has no unique retained rejected final")
    family = team_rejection.replay(db, version, stage, base['origin_ticket'])
    if family is None or family['origin'] != base:
        raise ValueError('role repair has no exact recorded origin protocol')
    protocol = family['origin_protocol']
    parent = consultation.require_parent_origin(db, version, base['task_id'], base['request_binding'])
    if protocol == 'team_role_origin_v2':
        if base['protocol'] != protocol:
            raise ValueError('role repair base differs from its recorded origin protocol')
        if kind == 'assistance':
            if base['parent_origin'] != parent:
                raise ValueError('role repair differs from its exact task or owner parent')
        elif parent is not None or 'parent_origin' in base or 'parent_task_id' in base:
            raise ValueError('primary role repair cannot claim a parent')
    elif protocol != 'team_role_origin_v1' or (kind == 'assistance' and parent['kind'] != 'task'):
        raise ValueError('role repair has an unsupported actual origin protocol')
    _verify_parent_dispositions(db, root, project, version, chain, sent, for_send=for_send,
                                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    _verify_peer_revision_origin(db, root, project, version, chain, sent, visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    _verify_successor_origin(db, root, project, version, chain, base['task_id'], visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    if kind == "assistance":
        job = team_dispatch.status(db, version)["tasks"][base["task_id"]]
        if base["request_id"] != job["request_id"] or base["parent_task_id"] != job["parent_task_id"]:
            raise ValueError("assistance repair belongs to another parent request")
        verify_peer_origin(db, root, project, version, chain, job, current=False, visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    tool_sources = _require_tool_scope(db, root, project, version, chain, base["materials"], visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    role, request = sent["role"], sent["request"]
    source_scope = tools.consumed_sources(db, version, base["task_id"], base["request_binding"])
    if base["source_scope"] != source_scope:
        raise ValueError("role repair source scope differs from its actual consumed tool evidence")
    if (base["materials"] != dict(sent["task"]["materials"], **{ref: value["value"] for ref, value in source_scope.items()})
            or base["source_versions"] != dict(sent["source_versions"], **{ref: value["version"] for ref, value in source_scope.items()})):
        raise ValueError("role repair material scope differs from its exact original and tool sources")
    if base['origin_producer'].get('slot') == 'method_harness':
        from app.research_lab import method_harness_transport as harness
        origin = base['origin_producer']
        if (failures[0].get('rejected_producer') != origin
                or _confirm_method_harness_completion(db, root, project, version, chain, request,
                    origin['sdk_step'], failures[0]['rejected_reply'], visiting=visiting,
                    owner_memo=owner_memo, scope_memo=scope_memo) != origin):
            raise ValueError('role repair SDK final differs from its actual paid producer')
        if harness.reply_packet(db, version, sent) != base['reply_packet']:
            raise ValueError('role repair SDK parser differs from its actual evidence')
        messages = harness.require_request(db, project, version, chain, request, origin['sdk_step'])['messages']
    elif source_scope:
        origin = base["origin_producer"]
        if (set(origin) != {"slot", "ticket", "wire_hash", "tool_turn", "source_scope"}
                or origin["slot"] != "tool_" + role or origin["source_scope"] != source_scope
                or failures[0].get("rejected_producer") != origin):
            raise ValueError("role repair has no retained exact tool final producer")
        if failures[0].get('receipt_kind') == 'provider_format':
            actual = _confirm_tool_format_rejection(db, root, project, version, chain, request,
                origin['tool_turn'], failures[0]['rejected_reply'], producer=origin,
                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        else:
            actual = _confirm_tool_completion(db, root, project, version, chain, request,
                origin['tool_turn'], failures[0]['rejected_reply'], visiting=visiting,
                owner_memo=owner_memo, scope_memo=scope_memo)
        if actual != origin:
            raise ValueError("role repair tool final differs from its actual paid producer")
        reply_packet = tools.completion_packet(db, version, sent, origin["tool_turn"])
        if reply_packet != base["reply_packet"]:
            raise ValueError("role repair tool parser differs from its actual consumed evidence")
        history = tools.consumed_history(db, version, sent["task_id"], request["binding"], origin["tool_turn"])
        messages = tools.messages(role, request, history, reply_packet=reply_packet)
    else:
        messages = tools.messages(role, request) if role in team_dispatch.TARGET else request["messages"]
        if base["origin_producer"] != dict(slot=role, ticket=base["origin_ticket"], wire_hash=seal(messages)):
            raise ValueError("role repair ordinary final producer differs from its exact wire")
        if failures[0].get('receipt_kind') == 'provider_format':
            if failures[0].get('rejected_producer') != base['origin_producer']:
                raise ValueError('role format rejection differs from its retained original producer')
            require_format_rejection(root, project, role, base['origin_ticket'], messages, chain,
                                     failures[0]['rejected_reply'])
    return sent, failures[0], messages, source_scope, tool_sources


def _role_repair_projection(db, root, project, version, chain_id, role, packet, ticket, *, for_send, visiting=frozenset(), owner_memo=None, scope_memo=None):
    from app.research_lab import team_rejection, team_owner_work

    with team_owner_work._read_snapshot(db), team_dispatch_summary.proof_scope(db):

        stage = packet.get("stage")
        if stage == "primary":
            from app.research_lab import team_primary_repair as role_repair
        elif stage == "assistance":
            from app.research_lab import team_assistance_repair as role_repair
        elif stage == "task_action":
            from app.research_lab import team_action_repair as role_repair
        else:
            raise ValueError("role repair stage is not an ordinary task final")

        chain = chain_budget.project_status(root, project)["chain"]
        if (not chain or chain["chain_id"] != chain_id or not chain.get("team_authorization")
                or chain["root_project"] != project):
            raise ValueError("current project team authorization required for primary repair")
        if (role not in team_dispatch.TARGET or packet.get("project") != project or packet.get("version") != version
                or ticket != role_repair_ticket(project, version, packet)):
            raise ValueError("primary repair ticket differs from its project, version or role")
        base = packet["evidence"]
        if for_send:
            _,_,current,_ = _scope(root,project)
            if current!=version:
                raise ValueError('role repair is outside the current topic version')
        elif 'confirmed_research_context' in base:
            from app.research_lab import team_research_context
            team_research_context.require_context(db, project, version, base['confirmed_research_context'],
                                                  root=root, current=for_send)
        kind_matches = (base.get("kind") in ("primary", "assistance") and base.get("action_kind") in ("task_progress", "ask_role", "coordination_request")
                        if stage == "task_action" else base.get("kind") == stage)
        if base.get("role") != role or not kind_matches or packet["request_binding"] != base.get("origin_ticket"):
            raise ValueError("primary repair belongs to another role or original ticket")
        record = team_rejection.replay(db, version, stage, base["origin_ticket"])
        matches = [item for item in record["claims"] if item["packet"] == packet and item["ticket"] == ticket] if record else []
        if len(matches) != 1 or record["origin"] != base:
            raise ValueError("primary repair has no exact frozen original claim")
        if for_send and (record["status"] != "claimed" or record["claim"] != packet or record["claim_ticket"] != ticket):
            raise ValueError("primary repair has no outstanding claimed send")
        sent, failure, messages, consumed, tool_sources = _role_origin(
            db, root, project, version, chain_id, base, stage=stage, for_send=for_send,
            visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
        team_rejection.require_current_claim(db, version, stage, base["origin_ticket"], packet, base_request=base)
        if not for_send:
            role_repair.require_base(db, version, base, current=False)
        rejections = [item for item in record["rejections"] if item["binding"] == packet["rejection_binding"]]
        if len(rejections) != 1 or packet["parent_claim_binding"] != rejections[0]["claim_binding"]:
            raise ValueError("primary repair has no exact parent rejection")
        if for_send:
            rejected = rejections[0]
            producer = rejected['producer']
            if rejected['claim_binding'] is None:
                original = {key:base['origin_producer'][key] for key in ('slot','ticket','wire_hash')}
                if producer!=original or rejected['raw']!=failure['rejected_reply']:
                    raise ValueError('role repair rejection differs from its original paid failure')
            else:
                previous = [item['packet'] for item in record['claims']
                            if item['packet']['binding']==rejected['claim_binding']]
                if len(previous)!=1 or producer['ticket']!=team_rejection.ticket(project,previous[0]):
                    raise ValueError('role repair rejection has no exact directly preceding claim')
                if producer['slot']=='repair_method_sdk':
                    if (role!='method' or _confirm_method_harness_repair_completion(db,root,project,version,chain_id,
                            sent['request'],previous[0],None,rejected['raw'])!=producer):
                        raise ValueError('role repair rejection differs from its actual SDK step')
                elif producer['slot']=='repair_'+role:
                    _require_frozen_role_reply(root,project,chain_id,producer,rejected['raw'])
                else:
                    raise ValueError('role repair rejection has another producing role')
        else:
            _verify_rejection_producer(db, root, project, version, chain_id, record, rejections[0], base,
                                       stage=stage, request_binding=base["origin_ticket"], visiting=visiting,
                                       owner_memo=owner_memo, scope_memo=scope_memo)
        projected = _RoleRepairProjection(
            deepcopy(packet), deepcopy(sent), deepcopy(failure),
            deepcopy(messages), deepcopy(consumed), deepcopy(rejections[0]),
            record['origin_protocol'], deepcopy(tool_sources))
    return projected


def verify_role_repair_completion(root, project, version, chain, task_id, origin_binding, raw, producer):
    """Prove accepted role work in one owned read view, without sending."""
    _, _, current, path = _scope(root, project)
    if current != version or not path.is_file():
        raise ValueError("primary repair completion is outside the current open review")
    with specialist_rounds.read_snapshot(path) as db:
        return _verify_role_repair_completion(db, root, project, version, chain, task_id, origin_binding, raw, producer)


def _verify_role_repair_completion(db, root, project, version, chain, task_id, origin_binding, raw, producer, *, visiting=frozenset(), owner_memo=None, scope_memo=None):
    from app.research_lab import team_rejection
    if not db.in_transaction:
        raise ValueError('role completion proof requires its existing review snapshot')
    _, _, current, path = _scope(root, project)
    if current != version or not path.is_file():
        raise ValueError("primary repair completion is outside the current open review")
    sent = team_dispatch.dispatch_record(db,version,task_id,origin_binding)
    role = sent["role"]
    stage = sent["request"]["kind"]
    if stage not in ("primary", "assistance"):
        raise ValueError("completion is not an ordinary task final")
    sdk_repair = stage == 'primary' and role == 'method' and isinstance(producer, dict) \
        and producer.get('slot') == 'repair_method_sdk'
    if (not isinstance(producer, dict) or set(producer) != {"slot", "ticket", "wire_hash"}
            or producer["slot"] != "repair_" + role and not sdk_repair):
        raise ValueError("primary completion has no exact repair producer")
    origin_ticket = task_ticket(project, version, sent["request"])
    record = team_rejection.replay(db, version, stage, origin_ticket)
    claims = [item for item in record["claims"] if item["ticket"] == producer["ticket"]] if record else []
    if len(claims) != 1:
        raise ValueError("primary completion has no exact saved repair claim")
    claim = claims[0]["packet"]
    results = [row["event"] for row in team_rejection.history(db, version, stage, origin_ticket)
               if row["event"]["op"] == "result" and row["event"]["claim_binding"] == claim["binding"]]
    if (len(results) != 1 or results[0]["status"] != "accepted" or results[0]["raw"] != raw
            or results[0]["producer"] != producer):
        raise ValueError("primary completion differs from its accepted repair receipt")
    base = claim['evidence']
    if record['origin']!=base or claim['stage']!=stage:
        raise ValueError('primary repair completion has another original contract')
    _require_frozen_claim(db,team_rejection._subject(version,stage,origin_ticket),claim,producer['ticket'])
    _require_frozen_repair_contract(sent,base,project,version)
    if stage=='assistance':
        consultation.require_issued_reply(base['reply_packet']['schema'],raw)
        answer = team_dispatch.roles._read_peer_answer(raw)
        if set(answer['refs'])-base['materials'].keys():
            raise ValueError('primary repair peer reply exceeds its original material domain')
    else:
        team_dispatch.roles._read_model_result(base['reply_packet'],raw,issued_packet=base['reply_packet'])
    completions = db.execute("SELECT binding,body FROM specialist_rounds WHERE subject=? "
        "AND json_extract(body,'$.event.op')=? AND json_extract(body,'$.event.task_id')=? "
        "AND json_extract(body,'$.event.repair_binding')=? LIMIT 2",
        (seal(team_dispatch._subject(version)),'assistance_repair_success' if stage=='assistance' else 'repair_success',
         task_id,claim['binding'])).fetchall()
    if len(completions)!=1:
        raise ValueError('primary repair completion has no exact applied role work')
    completion = _repair_application_record(db,team_dispatch._subject(version),completions[0][0])
    if (completion['binding']!=origin_binding or completion['reply']!=raw or completion['producer']!=producer
            or completion.get('error') is not None or not completion.get('work_id')):
        raise ValueError('primary repair completion differs from its applied role work')
    notebook = team_dispatch.status(db,version)['notebook']
    works = db.execute("SELECT binding FROM specialist_rounds WHERE subject=? "
        "AND json_extract(body,'$.event.op')='work' AND json_extract(body,'$.event.id')=? LIMIT 2",
        (seal(team_dispatch.ws._subject(notebook)),completion['work_id'])).fetchall()
    if len(works)!=1:
        raise ValueError('primary repair completion has no exact workspace work')
    work = _repair_application_record(db,team_dispatch.ws._subject(notebook),works[0][0])
    if (work['role']!=role or work['packet']!=sent['task'] or work['raw']['producer']!=producer
            or work['raw']['wire_hash']!=producer['wire_hash']
            or work['raw']['receipt']!=dict(binding=claim['binding'],raw=raw,hash=seal(raw))):
        raise ValueError('primary repair completion differs from its accepted workspace receipt')
    if sdk_repair:
        actual = _confirm_method_harness_repair_completion(db, root, project, version, chain,
            sent['request'], claim, None, raw)
        if actual != producer:
            raise ValueError("primary repair completion lacks its exact paid Deep Agents response")
    else:
        _require_frozen_role_reply(root,project,chain,producer,raw)


def verify_action_repair_completion(root, project, version, chain, receipt, value):
    """Prove a repaired action in one owned read view, without sending."""
    _, _, _, path = _scope(root, project)
    with specialist_rounds.read_snapshot(path) as db:
        return _verify_action_repair_completion(db, root, project, version, chain, receipt, value)


def _verify_action_repair_completion(db, root, project, version, chain, receipt, value, *, visiting=frozenset(), owner_memo=None, scope_memo=None):
    """Verify an applied repaired action from its frozen claim and exact records."""
    from app.research_lab import team_rejection, team_action_repair

    if not db.in_transaction:
        raise ValueError('action completion proof requires its existing review snapshot')
    _,_,current,path = _scope(root,project)
    if (current!=version or not path.is_file() or not isinstance(receipt,dict)
            or set(receipt) not in (
                {'task_id','action_kind','origin_request_binding','origin_ticket','repair_binding','producer'},
                {'task_id','action_kind','origin_request_binding','origin_ticket','repair_binding','producer','origin_stage'})
            or receipt['action_kind'] not in ('task_progress','ask_role','coordination_request')):
        raise ValueError('action completion is outside its original role contract')
    sent = team_dispatch.dispatch_record(db,version,receipt['task_id'],receipt['origin_request_binding'])
    if task_ticket(project,version,sent['request'])!=receipt['origin_ticket']:
        raise ValueError('action completion has another original task')
    producer = receipt['producer']
    role = sent['role']
    sdk_repair = role=='method' and receipt.get('origin_stage')=='primary' and isinstance(producer,dict) and producer.get('slot')=='repair_method_sdk'
    if (not isinstance(producer,dict) or set(producer)!={'slot','ticket','wire_hash'}
            or producer['slot']!='repair_'+role and not sdk_repair):
        raise ValueError('action completion has another producing role')
    family = team_action_repair.action_family(db,version,receipt)
    claims = [item for item in family['claims'] if item['packet']['binding']==receipt['repair_binding']
              and item['ticket']==producer['ticket']] if family else []
    if len(claims)!=1:
        raise ValueError('action completion has no exact saved repair claim')
    claim = claims[0]['packet']
    base = claim['evidence']
    stage = receipt.get('origin_stage','task_action')
    if family['origin']!=base:
        raise ValueError('action completion has another frozen origin')
    _require_frozen_claim(db,team_rejection._subject(version,stage,receipt['origin_ticket']),claim,producer['ticket'])
    _require_frozen_repair_contract(sent,base,project,version)
    history = team_rejection.history(db,version,stage,receipt['origin_ticket'])
    results = [row['event'] for row in history if row['event']['op']=='result'
               and row['event']['claim_binding']==claim['binding']]
    if len(results)!=1 or results[0]['status']!='accepted' or results[0]['producer']!=producer:
        raise ValueError('action completion has no exact accepted result')
    raw = results[0]['raw']
    consultation.require_issued_reply(claim['schema'],raw)
    effective = consultation.normalize_reply(raw,base['materials'],base['reply_packet'].get('peer_request_protocol'),
        progress_protocol=base['reply_packet'].get('progress_protocol'))
    if receipt['action_kind']=='task_progress':
        value = team_action_repair.proven_progress(base,raw['task_progress'],value)
        effective = {'task_progress':value}
    if effective!={receipt['action_kind']:value}:
        raise ValueError('action differs from its accepted authored result')
    if sdk_repair:
        actual = _confirm_method_harness_repair_completion(db,root,project,version,chain,sent['request'],claim,None,raw)
        if actual!=producer:
            raise ValueError('action completion has no exact paid SDK step')
    else:
        _require_frozen_role_reply(root,project,chain,producer,raw)
    applications = [row['event']['application'] for row in history if row['event']['op']=='application'
                    and row['event']['claim_binding']==claim['binding']]
    if len(applications)!=1:
        raise ValueError('action completion has no unique applied record')
    applied = applications[0]
    if receipt['action_kind']=='task_progress':
        if applied['kind']!='checkpoint':
            raise ValueError('progress action has another application kind')
        _require_repair_checkpoint(db,version,sent,base,receipt,applied['binding'],applied['progress_binding'],value,raw['task_progress'])
    elif receipt['action_kind']=='ask_role':
        request = consultation.view(db,version,applied['request_id'])
        outgoing = _repair_application_record(db,team_dispatch._subject(version),applied['dispatch_binding'])
        additions = db.execute("SELECT binding FROM specialist_rounds WHERE subject=? "
            "AND json_extract(body,'$.event.op')='add_assistance' AND json_extract(body,'$.event.task_id')=? LIMIT 2",
            (seal(team_dispatch._subject(version)),applied['assistance_task_id'])).fetchall()
        if len(additions)!=1:
            raise ValueError('repaired ask has no unique generated assistance task')
        added = _repair_application_record(db,team_dispatch._subject(version),additions[0][0])['assignment']
        shared = sorted(set(value['refs']) | ({'_question'} & base['materials'].keys()))
        if (applied['kind']!='ask_role' or request is None or request['request_binding']!=applied['binding']
                or request['parent_task_id']!=receipt['task_id'] or request['parent_binding']!=receipt['origin_request_binding']
                or request['task_id']!=applied['assistance_task_id'] or request['request']!=value
                or request['action_receipt']!=receipt or request['materials']!=base['materials']
                or request['material_versions']!=base['source_versions'] or outgoing['op']!='ask_role'
                or outgoing['action_receipt']!=receipt or outgoing['task_id']!=receipt['task_id']
                or outgoing['binding']!=receipt['origin_request_binding'] or outgoing['request_id']!=applied['request_id']
                or outgoing['assistance_task_id']!=applied['assistance_task_id'] or outgoing['continuation']!=value['continuation']
                or added['request_id']!=applied['request_id'] or added['parent_task_id']!=receipt['task_id']
                or added['kind']!='assistance' or added['task_id']!=seal([applied['request_id'],'assistance'])
                or added['role']!=value['role'] or added['goal']!=value['question']
                or added['completion_criteria']!=value['decision_use'] or added['refs']!=shared or added['depends_on']!=[]):
            raise ValueError('repaired ask differs from its actual scoped application')
        if value['continuation'] is None:
            if applied['checkpoint_binding'] is not None or applied['progress_binding'] is not None:
                raise ValueError('ask without continuation cannot claim a checkpoint')
        else:
            _require_repair_checkpoint(db,version,sent,base,receipt,applied['checkpoint_binding'],
                applied['progress_binding'],value['continuation'],value['continuation'])
    else:
        outgoing = _repair_application_record(db,team_dispatch._subject(version),applied['binding'])
        notebook = team_dispatch.status(db,version)['notebook']
        turns = []
        for ref,source in base['source_scope'].items():
            registered = _repair_application_record(db,team_dispatch.ws._subject(notebook),source['version'])
            if (registered['op']!='tool_source' or registered['ref']!=ref or registered['value']!=source['value']
                    or registered['task_id']!=receipt['task_id']
                    or registered['request_binding']!=receipt['origin_request_binding']):
                raise ValueError('coordination action has another frozen tool source')
            turns.append(registered['turn'])
        turn = max(turns,default=None)
        if (applied['kind']!='coordination_request' or outgoing['op']!='coordination_request'
                or applied['case_id']!=seal([version,receipt['task_id'],receipt['origin_request_binding'],value])
                or outgoing['case_id']!=applied['case_id'] or outgoing['task_id']!=receipt['task_id']
                or outgoing['binding']!=receipt['origin_request_binding'] or outgoing['request']!=value
                or outgoing['action_receipt']!=receipt or outgoing['materials']!=base['materials']
                or outgoing['source_versions']!=base['source_versions'] or outgoing['origin_tool_turn']!=turn):
            raise ValueError('coordination action differs from its actual request and scope')



def confirm_tool_completion(root, project, version, chain, base_packet, turn, raw):
    """Verify a paid tool producer in an owned read view, without sending."""
    _, _, current, path = _scope(root, project)
    if current != version or type(turn) is not int or turn < 0:
        raise ValueError('tool completion is outside the current review')
    with specialist_rounds.read_snapshot(path) as db, team_dispatch_summary.proof_scope(db):
        return _confirm_tool_completion(db, root, project, version, chain, base_packet, turn, raw)


def _tool_completion_source(db, root, project, version, chain, base_packet, turn, *, visiting=frozenset(), owner_memo=None, scope_memo=None):
    """Build the exact original tool producer from its consumed journal once."""
    from . import research_team_tools as tools
    if not db.in_transaction:
        raise ValueError('tool completion proof requires its existing review snapshot')
    _, _, current, path = _scope(root, project)
    if current != version or type(turn) is not int or turn < 0:
        raise ValueError('tool completion is outside the current review')
    rows = team_dispatch._history(db, version)
    sent = next((row['event'] for row in rows if row['event']['op'] == 'dispatch'
                 and row['event']['task_id'] == base_packet['task_id']
                 and row['event']['request'] == base_packet), None)
    if sent is None or sent['role'] not in tools.ALLOWED:
        raise ValueError('tool completion has no exact original role request')
    _verify_parent_dispositions(db, root, project, version, chain, sent, visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    _verify_peer_revision_origin(db, root, project, version, chain, sent, visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    _verify_successor_origin(db, root, project, version, chain, base_packet['task_id'], visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    job = team_dispatch.status(db, version)['tasks'][base_packet['task_id']]
    if job['kind'] == 'assistance':
        verify_peer_origin(db, root, project, version, chain, job, current=False, visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    notebook = team_dispatch.ws.view(db, team_dispatch.status(db, version)['notebook'])
    if any(notebook['source_versions'].get(ref) != value for ref, value in sent['source_versions'].items()):
        raise ValueError('tool completion original material version changed')
    scope = tools.consumed_sources(db, version, sent['task_id'], base_packet['binding'], turn)
    material_values = dict(sent['task']['materials'], **{ref: value['value'] for ref, value in scope.items()})
    _require_tool_scope(db, root, project, version, chain, material_values, visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    consumed = tools.consumed_history(db, version, sent['task_id'], base_packet['binding'], turn)
    reply_packet = tools.completion_packet(db, version, sent, turn)
    messages = tools.messages(sent['role'], base_packet, consumed, reply_packet=reply_packet)
    ticket = seal(['precompute_team_tool', project, version, sent['role'], base_packet['binding'], turn])
    slot = 'tool_' + sent['role']
    return dict(slot=slot, ticket=ticket, wire_hash=seal(messages), tool_turn=turn, source_scope=scope), messages


def _confirm_tool_completion(db, root, project, version, chain, base_packet, turn, raw, *, visiting=frozenset(), owner_memo=None, scope_memo=None):
    producer, messages = _tool_completion_source(db, root, project, version, chain, base_packet, turn,
        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    if _known_reply(root, project, producer['slot'], producer['ticket'], chain, expected_wire_hash=producer['wire_hash']) != raw:
        raise ValueError('tool completion lacks its actual confirmed producer reply')
    return producer


def _confirm_tool_format_rejection(db, root, project, version, chain, base_packet, turn, diagnostic,
                                    *, producer=None, visiting=frozenset(), owner_memo=None, scope_memo=None):
    actual, messages = _tool_completion_source(db, root, project, version, chain, base_packet, turn,
        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
    if producer is not None and producer != actual:
        raise ValueError('tool format rejection differs from its complete original producer')
    require_format_rejection(root, project, actual['slot'], actual['ticket'], messages, chain, diagnostic)
    return actual


def confirm_tool_format_rejection(root, project, version, chain, packet, turn, diagnostic):
    """Read-only proof of a paid tool format rejection for its normal intake."""
    _, _, current, path = _scope(root, project)
    if current != version:
        raise ValueError('tool format rejection is outside current review')
    with specialist_rounds.read_snapshot(path) as db, team_dispatch_summary.proof_scope(db):
        return _confirm_tool_format_rejection(db, root, project, version, chain, packet, turn, diagnostic)




def confirm_method_harness_completion(root, project, version, chain, packet, step, raw):
    _, _, current, path = _scope(root, project)
    if current != version:
        raise ValueError('method SDK completion is outside current review')
    with specialist_rounds.read_snapshot(path) as db:
        return _confirm_method_harness_completion(db, root, project, version, chain, packet, step, raw)


def confirm_method_harness_repair_completion(root, project, version, chain, packet, claim, step, raw):
    """Bind a repaired method final to the same task checkpoint and exact repair claim."""
    _, _, current, path = _scope(root, project)
    if current != version or not path.is_file():
        raise ValueError('method SDK repair is outside the current open review')
    with specialist_rounds.read_snapshot(path) as db:
        return _confirm_method_harness_repair_completion(
            db, root, project, version, chain, packet, claim, step, raw)


def _confirm_method_harness_repair_completion(db, root, project, version, chain, packet, claim, step, raw):
    from app.research_lab import method_harness_transport as protocol, team_rejection

    if not db.in_transaction or step is not None and (type(step) is not int or step < 0):
        raise ValueError('method SDK repair completion requires its exact current snapshot')
    if (claim.get('stage') != 'primary' or claim['evidence'].get('role') != 'method'
            or claim['evidence'].get('task_id') != packet['task_id']
            or claim['evidence'].get('request_binding') != packet['binding']):
        raise ValueError('method SDK repair completion differs from its original task')
    origin_ticket = task_ticket(project, version, packet)
    family = team_rejection.replay(db, version, 'primary', origin_ticket)
    claims = [item for item in family['claims'] if item['packet'] == claim
              and item['ticket'] == team_rejection.ticket(project, claim)] if family else []
    if len(claims) != 1:
        raise ValueError('method SDK repair completion has no exact saved repair claim')
    repair = protocol.repair_context(project, claim)
    matches = []
    for row in protocol.history(db, project, version, chain, packet):
        event = row['event']
        if event['op'] != 'response' or step is not None and event['step'] != step:
            continue
        issued = protocol.require_request(db, project, version, chain, packet, event['step'])
        if issued['context'].get('repair') != repair:
            continue
        actual = _known_reply(root, project, 'method_harness', issued['ticket'],
            chain, expected_wire_hash=issued['wire_hash'])
        if actual != event['raw']:
            raise ValueError('method SDK repair final differs from its exact paid response')
        if actual.get('tool_calls') != []:
            continue
        try:
            value = json.loads(actual['content'])
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError('method SDK repair final is not task JSON') from exc
        if value == raw:
            matches.append((event['step'], issued))
    if len(matches) != 1:
        raise ValueError('method SDK repair final has no unique paid response for its claim')
    matched_step, issued = matches[0]
    return dict(slot='repair_method_sdk', ticket=team_rejection.ticket(project, claim),
                wire_hash=seal([issued['ticket'], issued['wire_hash'], matched_step]))


def _method_harness_action_producer(db, root, project, version, chain, sent, expected, *, normalize=None,
                                    visiting=frozenset(), owner_memo=None, scope_memo=None):
    """Find the exact new-protocol paid step behind an immutable typed action."""
    from app.research_lab import method_harness_transport as harness
    if sent['role'] != 'method':
        return None
    matches = []
    for row in harness.history(db, project, version, chain, sent['request']):
        event = row['event']
        if event['op'] != 'response' or event['raw'].get('tool_calls') != []:
            continue
        try:
            raw = json.loads(event['raw']['content'])
            value = normalize(raw) if normalize else raw
        except (ValueError, TypeError, KeyError):
            continue
        if value == expected:
            matches.append((event['step'], raw))
    if len(matches) > 1:
        raise ValueError('method SDK action has multiple paid producing steps')
    if not matches:
        return None
    step, raw = matches[0]
    return _confirm_method_harness_completion(db, root, project, version, chain, sent['request'], step, raw,
        visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)


def _original_method_task_messages(db, project, version, chain, packet, projection_version):
    from app.research_lab import method_harness_transport as protocol
    original = protocol.require_request(db, project, version, chain, packet, 0)
    if original.get('context', {}).get('repair') is not None:
        raise ValueError('method repair base is not the original task projection')
    return protocol.task_messages(original['initial_messages'], projection_version=projection_version)


def _method_stage_start(root, project, version, packet):
    path = research_team_round._method_sdk_path(root, project, version, packet)
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        row, = db.execute('SELECT tool_start FROM method_stage').fetchall()
    return row[0]


def _method_format_code(result, issued):
    from app.research_lab import method_harness_transport as protocol
    if issued['context'].get('reply_protocol') == protocol.NATIVE_REPLY_PROTOCOL:
        if (result.get('status') not in ('returned', 'rejected')
                or result.get('transport_phase') != 'provider_returned'
                or result.get('finish_reason') not in ('stop', 'tool_calls') or result.get('budget_breach') is True):
            return None
        try:
            response = protocol.response_value(
                issued, dict(content=result.get('content'), tool_calls=result.get('tool_calls') or []))
        except json.JSONDecodeError:
            return 'invalid_json'
        except (ValueError, TypeError, KeyError):
            return 'invalid_envelope'
        if not response['tool_calls']:
            try:
                final = json.loads(response['content'])
            except json.JSONDecodeError:
                return 'invalid_json'
            if not isinstance(final, dict):
                return 'invalid_envelope'
        return None
    if (result.get('status') not in ('returned', 'rejected')
            or result.get('transport_phase') != 'provider_returned'
            or result.get('finish_reason') != 'stop' or result.get('budget_breach') is True
            or not isinstance(result.get('content'), str)):
        return None
    try:
        value = json.loads(result['content'])
    except json.JSONDecodeError:
        return 'invalid_json' if result.get('error_type') == 'JSONDecodeError' else None
    from app.research_lab.method_harness_transport import normalize_reply
    try:
        normalize_reply(value, issued['context']['tools'], reply_protocol=issued['context'].get('reply_protocol'))
    except (ValueError, TypeError, KeyError):
        return 'invalid_envelope'
    return None


def _confirm_method_harness_completion(db, root, project, version, chain, packet, step, raw,
                                      *, visiting=frozenset(), owner_memo=None, scope_memo=None):
    from app.research_lab import method_harness_transport as protocol
    from . import research_team_tools as tools
    if not db.in_transaction or type(step) is not int or step < 0:
        raise ValueError('method SDK completion requires its existing snapshot')
    sent = team_dispatch.dispatch_record(db, version, packet['task_id'], packet['binding'])
    if sent['request'] != packet or sent['role'] != 'method':
        raise ValueError('method SDK completion has no exact method dispatch')
    scope = tools.consumed_sources(db, version, packet['task_id'], packet['binding'])
    issued = protocol.require_request(db, project, version, chain, packet, step)
    protocol.issued_schema_layout(issued['initial_messages'], issued,
        project=project, version=version, chain=chain, packet=packet, step=step)
    envelope = _known_reply(root, project, 'method_harness', issued['ticket'], chain, expected_wire_hash=issued['wire_hash'])
    if not isinstance(envelope, dict) or envelope.get('tool_calls') != []:
        raise ValueError('method SDK final reply lacks a completed paid model step')
    try:
        final = json.loads(envelope['content'])
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError('method SDK final reply is not task JSON') from exc
    if final != raw:
        raise ValueError('method SDK final reply differs from its actual paid response')
    return dict(slot='method_harness', ticket=issued['ticket'], wire_hash=issued['wire_hash'],
                sdk_step=step, source_scope=scope)


def _known_reply(root, project, slot, ticket, chain=None, *, expected_wire_hash=None):
    from app.research_lab import role_transport_recovery
    with dialogue.connection(root) as ledger:
        if not ledger.execute("SELECT 1 FROM sqlite_master WHERE name='chain_model_links'").fetchone():
            return None
        if slot in ('owner_work', 'method_harness') or role_transport_recovery.supports(slot):
            if slot == 'owner_work':
                from app.research_lab import owner_transport_recovery as recovery
            elif slot == 'method_harness':
                from app.research_lab import method_transport_recovery as recovery
            else:
                recovery = role_transport_recovery
            attempt = (recovery.resolve(ledger,project,ticket,slot=slot,chain=chain)
                       if recovery is role_transport_recovery else recovery.resolve(ledger,project,ticket,chain=chain))
            if attempt is None: return None
            chain_id,grant_id,round_number=attempt['link']
            result,wire,grant=attempt['result'],attempt['wire'],attempt['grant']
        else:
            link = ledger.execute("SELECT chain_id, grant_id, round_number FROM chain_model_links "
                                  "WHERE project_id=? AND request_key=?", (project, ticket)).fetchall()
            if not link:
                return None
            if len(link) != 1:
                raise ValueError("ambiguous model receipt")
            chain_id, grant_id, round_number = link[0]
            row = ledger.execute("SELECT r.result, r.input_document, g.document FROM model_receipts r "
                                 "JOIN model_grants g USING(grant_id) WHERE grant_id=? AND request_key=?",
                                 (grant_id, ticket)).fetchone()
            if row is None:
                raise ValueError("linked model receipt missing")
            result, wire, grant = map(json.loads, row)
        chain_budget.require_model_grant_version(ledger, chain_id, grant, round_number, current=False)
    purpose = "precompute_team:" + slot
    if (grant["packet_hash"] != seal(wire) or grant["project_id"] != project
            or expected_wire_hash is not None and grant['packet_hash'] != expected_wire_hash
            or grant["purpose"] != purpose or grant["protocol_id"] != purpose or grant["grant_id"] != grant_id
            or grant["chain_id"] != chain_id or (chain is not None and chain != chain_id)
            or grant["round_number"] != round_number or round_number != 1 or grant["mode"] != "live"
            or grant["external_allowed"] is not True or result["request_key"] != ticket or result["mode"] != "live"):
        raise ValueError("misbound model receipt")
    _require_repair_json(slot, ticket, result)
    if result["status"] in ("unknown", "rejected") or result.get("budget_breach") is True:
        return None
    native = slot == 'method_harness' and isinstance(wire, dict)
    expected = (dict(content=result.get('content'), tool_calls=result.get('tool_calls') or [])
        if native else json.loads(result['content']))
    if (result["status"] != "returned" or result["budget_breach"] is not False
            or not isinstance(result["understanding"], dict) or expected != result["understanding"]):
        raise ValueError("conflicting model receipt")
    return result["understanding"]




class _Provider:
    def __init__(self, root, project, version, chain, owner, route, released):
        self.root, self.project, self.version = root, project, version
        self.chain, self.owner, self.route = chain, owner, route
        self.released = released

    def role(self, role, packet):
        if role not in team_dispatch.TARGET or packet["role"] != role:
            raise ValueError("unknown precompute role")
        known = self.known_reply(role, task_ticket(self.project, self.version, packet), packet)
        if known is not None:
            return known
        return self._call(role, packet)

    def known_owner_work(self, packet, ticket):
        """Read a frozen owner step's original receipt without issuing another grant."""
        if (packet.get('project') != self.project or packet.get('version') != self.version
                or ticket != owner_work_ticket(self.project, self.version, packet)):
            raise ValueError('owner receipt ticket differs from its exact packet')
        _, _, version, path = _scope(self.root, self.project)
        if version != self.version or not path.is_file():
            raise ValueError('owner work is outside the current open review')
        with dialogue.connection(self.root) as ledger:
            linked = ledger.execute(
                'SELECT 1 FROM chain_model_links WHERE project_id=? AND request_key=? LIMIT 1',
                (self.project, ticket)).fetchone()
        if linked is None:
            return None
        from app.research_lab import team_owner_work
        with specialist_rounds.journal_read_transaction(path) as db:
            _require_frozen_claim(db,team_owner_work._subject(version,packet['owner_work_id']),packet,ticket)
        return _known_reply(self.root, self.project, 'owner_work', ticket, self.chain)

    def owner_work(self, packet, ticket):
        known = self.known_owner_work(packet, ticket)
        if known is not None:
            return known
        with dialogue.connection(self.root) as db:
            from app.research_lab import team_transport_state
            status = team_transport_state.classify(db, self.project, ticket, channel='owner_work', chain=self.chain)
        if status['state'] == 'invalid_binding':
            raise ValueError('owner transport binding is not proven')
        if status['state'] not in ('unreserved', 'recovery_ready'):
            raise research_team_round.RoleReceiptPending('original owner work receipt pending; do not resend')
        return self._call('owner_work', packet, claim=ticket)

    def resume_reserved_owner(self, packet, ticket, *, grant_id, reviewed_wire_hash):
        """Operator-only first send after the original worker exited before before_send."""
        from app.research_lab.runtime import require_runtime
        require_runtime()
        from app.research_lab import owner_transport_recovery
        if not self.released or ticket!=owner_work_ticket(self.project,self.version,packet):
            raise ValueError('original authorized owner step required')
        self._require_current_writer('owner_work',packet)
        projected=self._projected('owner_work',packet,ticket)
        messages=self._messages(projected)
        if seal(messages)!=reviewed_wire_hash:
            raise ValueError('reviewed owner materials changed')
        def guard(grant):
            if (grant['grant_id']!=grant_id or model_channel.configured_route()!=self.route
                    or self._messages(self._projected('owner_work',packet,ticket))!=messages):
                raise ValueError('reserved owner scope changed')
            with dialogue.connection(self.root) as db:
                original=owner_transport_recovery.resolve(db,self.project,ticket,wire=messages,chain=self.chain)
                if original is None or original['grant']['grant_id']!=grant_id or original['pending'] is not None:
                    raise ValueError('owner reservation is no longer current')
        access=ModelAccess(ResearchWorkspace(self.root),self.route,guard=guard,protocol=_Wire('owner_work',messages),
                           live_enabled=True,chain_id=self.chain,round_number=1)
        result=access.resume_owner_reservation(grant_id,messages,ticket)
        access.revoke(grant_id)
        _require_repair_json('owner_work',ticket,result)
        if result['status']!='returned' or result['budget_breach']:
            raise research_team_round.RoleReceiptPending('original owner outcome requires reconciliation')
        return result['understanding']

    def known_coordination(self, packet, ticket):
        """Read one exact coordination receipt without reserving a grant or sending."""
        _, _, version, path = _scope(self.root, self.project)
        if version != self.version or not path.is_file():
            raise ValueError("coordination receipt is outside the current open review")
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("BEGIN")
            projected = _coordination_projection(db, self.root, self.project, version, self.chain, packet, ticket,
                                                 statuses=("claimed", "rejected", "applied"), for_send=False)
        return _known_reply(self.root, self.project, "coordination", ticket, self.chain)

    def known_coordination_repair(self, packet, ticket):
        """Read a frozen original ticket within the current open review, after task progress too."""
        _, _, version, path = _scope(self.root, self.project)
        if version != self.version or not path.is_file():
            raise ValueError("coordination repair is outside the current open review")
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("BEGIN")
            projected = _coordination_repair_projection(db, self.root, self.project, version, self.chain,
                                                         packet, ticket, for_send=False)
        return _known_reply(self.root, self.project, "repair_coordination", ticket, self.chain)

    def known_peer_update(self, packet, ticket):
        """Read an exact initial or targeted owner receipt without reserving or sending."""
        _, _, version, path = _scope(self.root, self.project)
        if version != self.version or not path.is_file():
            raise ValueError('peer update receipt is outside the current open review')
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('BEGIN')
            projected = _peer_update_projection(db, self.root, self.project, version, self.chain, packet, ticket)
        return _known_reply(self.root, self.project, 'review_peer_update', ticket, self.chain)

    def known_peer_update_repair(self, packet, ticket):
        """Read the exact repair receipt; the original owner reader keeps its original raw."""
        _, _, version, path = _scope(self.root, self.project)
        if version != self.version or not path.is_file():
            raise ValueError('peer update repair receipt is outside the current open review')
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('BEGIN')
            projected = _peer_update_repair_projection(db, self.root, self.project, version, self.chain, packet, ticket)
        return _known_reply(self.root, self.project, 'repair_peer_update_review', ticket, self.chain)

    def legacy_stalled_handoff(self, source):
        """Read scoped legacy debt; this is not a permission or a send claim."""
        _, _, version, path = _scope(self.root, self.project)
        if version != self.version or not path.is_file():
            raise ValueError('stalled handoff is outside the current open review')
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            return _legacy_stalled_handoff(db, self.root, self.project, version, source)

    def known_stalled_review(self, packet, ticket):
        """Read the original frozen lead review, including after its decision was applied."""
        _, _, version, path = _scope(self.root, self.project)
        if version != self.version or not path.is_file():
            raise ValueError('stalled review is outside the current open review')
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('BEGIN')
            projected = _stalled_review_projection(db, self.root, self.project, version, self.chain,
                                                    packet, ticket)
        return _known_reply(self.root, self.project, 'review_stalled', ticket, self.chain)

    def known_stalled_review_repair(self, packet, ticket):
        """Read an exact paid lead revision without reserving or sending."""
        _, _, version, path = _scope(self.root, self.project)
        if version != self.version or not path.is_file():
            raise ValueError('stalled repair is outside the current open review')
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('BEGIN')
            projected = _stalled_review_repair_projection(db, self.root, self.project, version, self.chain,
                                                           packet, ticket)
        return _known_reply(self.root, self.project, 'repair_stalled_review', ticket, self.chain)

    def known_role_repair(self, role, packet, ticket):
        """Read a paid role repair's frozen wire, including after task success."""
        _, _, version, path = _scope(self.root, self.project)
        if version != self.version or not path.is_file():
            raise ValueError("primary repair is outside the current open review")
        from app.research_lab import team_rejection
        if (role not in team_dispatch.TARGET or packet['version'] != version
                or packet['stage'] not in ('primary','assistance','task_action')
                or packet['evidence']['role'] != role
                or ticket != team_rejection.ticket(self.project,packet)):
            raise ValueError('repair receipt differs from its exact task claim')
        with specialist_rounds.journal_read_transaction(path) as db:
            _require_frozen_claim(db,team_rejection._subject(version,packet['stage'],packet['request_binding']),packet,ticket)
        return _known_reply(self.root, self.project, "repair_" + role, ticket, self.chain)

    def role_repair_unreserved(self, role, packet, ticket):
        """Prove an exact claimed repair has no prior transport reservation."""
        if role not in team_dispatch.TARGET or ticket != role_repair_ticket(self.project, self.version, packet):
            raise ValueError("misbound role repair ticket")
        _, _, version, path = _scope(self.root, self.project)
        if version != self.version or not path.is_file():
            raise ValueError("primary repair is outside the current open review")
        with specialist_rounds.read_snapshot(path) as db, team_dispatch_summary.proof_scope(db):
            projected = _role_repair_projection(db, self.root, self.project, version, self.chain,
                role, packet, ticket, for_send=True)
        wire_hash = seal(self._messages(projected))
        with dialogue.connection(self.root) as db:
            if not all(db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone()
                       for table in ("chain_model_links", "model_receipts", "model_grants")):
                return False
            db.execute("BEGIN")
            return _role_ticket_unreserved(db, self.project, "repair_" + role, ticket, wire_hash)

    def _ordinary_recovery_ready(self, slot, packet, ticket):
        from app.research_lab import role_transport_recovery
        if not role_transport_recovery.supports(slot):
            return False
        self._require_current_writer(slot, packet)
        claim = None if slot in role_transport_recovery.ROLES else ticket
        wire = self._messages(self._projected(slot, packet, claim=claim))
        with dialogue.connection(self.root) as db:
            current = role_transport_recovery.resolve(db,self.project,ticket,slot=slot,chain=self.chain,wire=wire)
        return current is not None and current['pending'] is not None

    def repair_role(self, role, packet, ticket):
        known = self.known_role_repair(role, packet, ticket)
        if known is not None:
            return known
        with dialogue.connection(self.root) as db:
            rows = (db.execute("SELECT r.result FROM chain_model_links l JOIN model_receipts r "
                               "ON r.grant_id=l.grant_id AND r.request_key=l.request_key "
                               "WHERE l.project_id=? AND l.request_key=?", (self.project, ticket)).fetchall()
                    if db.execute("SELECT 1 FROM sqlite_master WHERE name='chain_model_links'").fetchone() else [])
        if (any(json.loads(row[0])["status"] == "unknown" for row in rows)
                and not self._ordinary_recovery_ready('repair_' + role,packet,ticket)):
            raise research_team_round.RoleReceiptPending("original " + packet["stage"] + " repair receipt pending; do not resend")
        return self._call("repair_" + role, packet, claim=ticket)

    def tool_turn(self, role, packet, turn, result):
        from . import research_team_tools
        if role not in research_team_tools.ALLOWED:
            raise ValueError("unknown tool role")
        ticket = seal(["precompute_team_tool", self.project, self.version, role, packet["binding"], turn])
        with dialogue.connection(self.root) as db:
            rows = (db.execute('SELECT r.result FROM chain_model_links l JOIN model_receipts r '
                               'ON r.grant_id=l.grant_id AND r.request_key=l.request_key '
                               'WHERE l.project_id=? AND l.request_key=?', (self.project, ticket)).fetchall()
                    if db.execute("SELECT 1 FROM sqlite_master WHERE name='chain_model_links'").fetchone() else [])
        if rows:
            known = self.known_tool_reply(role, packet, turn, result)
            if known is not None:
                return known
            if (any(json.loads(row[0])['status'] == 'unknown' for row in rows)
                    and not self._ordinary_recovery_ready('tool_' + role,dict(packet=packet,turn=turn,result=result),ticket)):
                raise research_team_round.RoleReceiptPending('original tool receipt pending; do not resend')
        # _call checks the projection and the original ticket again before reservation.
        return self._call('tool_' + role, dict(packet=packet, turn=turn, result=result), claim=ticket)

    def method_harness_call(self, packet, step, transcript, tool_schemas, *, verify_workspace_result,
                            repair_claim=None):
        """Send a new SDK step through the same scoped official model channel."""
        from app.research_lab import method_harness_transport as protocol
        from app.research_lab import team_rejection
        from . import research_team_tools as tools
        _, _, _, path = _scope(self.root, self.project)
        repair = None
        prepared_initial = None
        if repair_claim is not None:
            if (repair_claim['stage'] != 'primary'
                    or repair_claim['evidence']['role'] != 'method'
                    or repair_claim['evidence']['task_id'] != packet['task_id']
                    or repair_claim['evidence']['request_binding'] != packet['binding']):
                raise ValueError('Deep Agents repair differs from its original method task')
            ticket = team_rejection.ticket(self.project, repair_claim)
            with specialist_rounds.read_snapshot(path) as db:
                projected = _role_repair_projection(db, self.root, self.project, self.version, self.chain,
                    'method', repair_claim, ticket, for_send=True)
                repair = protocol.repair_context(self.project, projected.packet)
                prior_tools = specialist_rounds.history(db, ['role_local_tools', self.version, 'method', packet['binding']])
                if len(prior_tools) // 2 <= self._method_stage_start(packet):
                    prepared_initial = _original_method_task_messages(
                        db, self.project, self.version, self.chain, packet, protocol.TASK_PROJECTION)
        with specialist_rounds.read_snapshot(path) as db:
            reserved = [row['event']['request'] for row in protocol.history(
                db, self.project, self.version, self.chain, packet)
                if row['event']['op'] == 'request' and row['event']['step'] == step]
        if reserved:
            if reserved[0].get('context', {}).get('repair') != repair:
                raise ValueError('reserved method SDK request differs from its current repair context')
            self._method_format_rejection(packet, step, reserved[0])
        with specialist_rounds.read_snapshot(path) as db:
            tool_rows = specialist_rounds.history(db, ['role_local_tools', self.version, 'method', packet['binding']])
            if len(tool_rows) % 2:
                raise ValueError('method SDK model step has unfinished research execution')
            start = self._method_stage_start(packet)
            tool_turn = len(tool_rows) // 2 - 1 if len(tool_rows) // 2 > start else None
            if repair_claim is not None and tool_turn is None:
                if prepared_initial is None:
                    raise ValueError('method SDK stage changed after its full repair proof')
                initial = prepared_initial
            else:
                initial = self._method_harness_messages(packet, tool_turn, repair_claim=repair_claim)
            previous = protocol.history(db, self.project, self.version, self.chain, packet)
            responses = []
            failures = []
            for row in previous:
                event = row['event']
                if event['op'] == 'failure':
                    issued_failure = protocol.require_request(db, self.project, self.version, self.chain, packet, event['step'])
                    from app.research_lab import method_transport_recovery
                    with dialogue.connection(self.root) as ledger:
                        attempt = method_transport_recovery.resolve(ledger, self.project, issued_failure['ticket'],
                            chain=self.chain, wire=protocol.wire_packet(issued_failure))
                    if (attempt is None or event['ticket'] != issued_failure['ticket']
                            or event['receipt_hash'] != seal(attempt['result'])
                            or event['code'] != _method_format_code(attempt['result'], issued_failure)):
                        raise ValueError('method SDK format failure lacks its original receipt')
                    failures.append(event['code'])
                    continue
                if event['op'] != 'response':
                    continue
                issued = protocol.require_request(db, self.project, self.version, self.chain, packet, event['step'])
                actual = _known_reply(self.root, self.project, 'method_harness', issued['ticket'], self.chain, expected_wire_hash=issued['wire_hash'])
                if actual != event['raw']:
                    raise ValueError('method SDK history differs from its actual paid response')
                responses.append(protocol.response_value(issued, actual))

            def verify_model(entry):
                value = dict(content=entry.get('content', ''), tool_calls=entry.get('tool_calls', []))
                if value not in responses:
                    raise ValueError('method SDK assistant message has no actual paid source')

            def verify_tool(call, entry):
                if call['name'] in protocol.LOCAL_TOOLS:
                    verify_workspace_result(call, entry)
                    return
                content = entry['content']
                if isinstance(content, str):
                    content = json.loads(content)
                tool_rows = specialist_rounds.history(db, ['role_local_tools', self.version, 'method', packet['binding']])
                if not tool_rows or len(tool_rows) % 2:
                    raise ValueError('method SDK research tool has no completed execution')
                consumed = tools.consumed_history(db, self.version, packet['task_id'], packet['binding'], len(tool_rows) // 2 - 1)[start:]
                original_intents = {tool_rows[i + 1]['binding']: tool_rows[i]['event'].get(
                    'input_intent', tool_rows[i]['event']['request']['intent']) for i in range(0, len(tool_rows), 2)}
                candidates = [item for item in consumed if (
                    original_intents[item['result_binding']] == call['args'].get('request')
                    and (item['result'] == content or (
                        isinstance(content, dict) and content.get('source_ref') == item['ref']
                        and content.get('local_tool_receipt') == item['result'])))]
                if len(candidates) != 1:
                    raise ValueError('method SDK research result differs from actual execution')
                scope = dict(project=self.project, chain=self.chain, round_number=1, review_version=self.version)
                source = (next((proof for proof in projected.tool_sources
                                if proof.event['ref'] == candidates[0]['ref']), None)
                          if repair_claim is not None else None)
                if source is None:
                    tools.require_current_result(self.root, scope, candidates[0]['result'])
                else:
                    if (source.event['result_binding'] != candidates[0]['result_binding']
                            or source.event['value'] != canonical(candidates[0]['result'])):
                        raise ValueError('method SDK tool proof differs from its actual transcript result')
                    result = tools._require_current_source(db, self.root, self.version, scope, source)
                    if result is not None:
                        _require_current_tool_result(db, self.root, self.project, self.version, self.chain, result)

            issued = reserved[0] if reserved else protocol.request(project=self.project, version=self.version, chain=self.chain,
                packet=packet, step=step, initial_messages=initial, tools=tool_schemas,
                max_output=self.route['max_output'],
                transcript=transcript, verify_model=verify_model, verify_tool=verify_tool, tool_turn=tool_turn,
                failures=failures, repair_context=repair)
            if issued.get('context', {}).get('repair') != repair:
                raise ValueError('method SDK request lost its exact repair claim')
        with closing(sqlite3.connect(path)) as db:
            db.execute('BEGIN IMMEDIATE')
            protocol.record(db, self.project, self.version, self.chain, packet,
                            dict(op='request', step=step, request=issued))
            db.commit()
        request = dict(packet=packet, step=step)
        known = _known_reply(self.root, self.project, 'method_harness', issued['ticket'], self.chain, expected_wire_hash=issued['wire_hash'])
        self._method_format_rejection(packet, step, issued)
        if known is None:
            with dialogue.connection(self.root) as db:
                from app.research_lab import team_transport_state
                status = team_transport_state.classify(db, self.project, issued['ticket'], channel='method_harness',
                    chain=self.chain, wire=protocol.wire_packet(issued))
            if status['state'] == 'invalid_binding':
                raise ValueError('method SDK transport binding is not proven')
            if status['state'] not in ('unreserved', 'recovery_ready'):
                raise research_team_round.RoleReceiptPending('original method SDK receipt pending; do not resend')
            known = self._call('method_harness', request, claim=issued['ticket'])
            self._method_format_rejection(packet, step, issued)
        normalized = protocol.response_value(issued, known)
        with closing(sqlite3.connect(path)) as db:
            db.execute('BEGIN IMMEDIATE')
            protocol.record(db, self.project, self.version, self.chain, packet,
                            dict(op='response', step=step, raw=known))
            db.commit()
        return normalized

    def _method_format_rejection(self, packet, step, issued):
        from app.research_lab import method_harness_transport as protocol, method_transport_recovery
        with dialogue.connection(self.root) as ledger:
            attempt = method_transport_recovery.resolve(ledger, self.project, issued['ticket'],
                chain=self.chain, wire=protocol.wire_packet(issued))
        if attempt is None:
            return
        code = _method_format_code(attempt['result'], issued)
        if code is None:
            return
        _, _, _, path = _scope(self.root, self.project)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            protocol.record(db, self.project, self.version, self.chain, packet,
                dict(op='failure', step=step, code=code, ticket=issued['ticket'],
                    receipt_hash=seal(attempt['result'])))
        raise research_team_round.MethodFormatRejected(code)

    def _method_stage_start(self, packet):
        return _method_stage_start(self.root, self.project, self.version, packet)

    def _method_harness_messages(self, packet, tool_turn, *, projection_version=4, repair_claim=None):
        """Reuse the actual guarded tool projection with its exact consumed prefix."""
        from app.research_lab import method_harness_transport as protocol
        if tool_turn is None:
            if repair_claim is None:
                base = self._messages(self._projected('method', packet))
            else:
                from app.research_lab import team_rejection
                _, _, _, path = _scope(self.root, self.project)
                ticket = team_rejection.ticket(self.project, repair_claim)
                with specialist_rounds.read_snapshot(path) as db:
                    _role_repair_projection(db, self.root, self.project, self.version, self.chain,
                        'method', repair_claim, ticket, for_send=True)
                    return _original_method_task_messages(
                        db, self.project, self.version, self.chain, packet, projection_version)
            return protocol.task_messages(base, projection_version=projection_version)
        from . import research_team_tools as tools
        _, _, _, path = _scope(self.root, self.project)
        with specialist_rounds.read_snapshot(path) as db, team_dispatch_summary.proof_scope(db):
            start = self._method_stage_start(packet)
            history = tools.consumed_history(db, self.version, packet['task_id'], packet['binding'], tool_turn)[start:]
            if not history:
                raise ValueError('method SDK continuation has no current-stage tool result')
            for item in history:
                proof = tools._prove_source(db, self.version, item['ref'])
                if proof.lookup is not None:
                    tools._require_current_source(db, self.root, self.version,
                        dict(project=self.project, chain=self.chain, round_number=1, review_version=self.version), proof)
                else:
                    _require_current_tool_result(db, self.root, self.project, self.version, self.chain, item['result'])
            sent = team_dispatch._sent(team_dispatch._history(db, self.version), packet['task_id'])
            reply = tools.completion_packet(db, self.version, sent, tool_turn, start_turn=start)
        messages = tools.messages('method', packet, history, reply_packet=reply)
        return protocol.task_messages(messages[:2] if projection_version >= 4 else messages,
            projection_version=projection_version)

    def known_tool_reply(self, role, packet, turn, result):
        """Read the exact completed tool continuation receipt without reserving or sending."""
        from . import research_team_tools as tools
        if role not in tools.ALLOWED or packet['role'] != role or type(turn) is not int or turn < 0:
            raise ValueError("unknown tool role")
        ticket = seal(["precompute_team_tool", self.project, self.version, role, packet["binding"], turn])
        slot = "tool_" + role
        _, _, version, path = _scope(self.root,self.project)
        if version != self.version:
            raise ValueError('tool receipt is outside the current review')
        with specialist_rounds.journal_read_transaction(path) as db:
            sent = team_dispatch.dispatch_record(db,version,packet['task_id'],packet['binding'])
            if sent['request'] != packet or sent['role'] != role:
                raise ValueError('tool receipt differs from its original task')
            subject = ['role_local_tools',version,role,packet['binding']]
            row = db.execute('SELECT binding,body FROM specialist_rounds WHERE subject=? AND seq=?',
                             (seal(subject),2*(turn+1))).fetchone()
            if row is None:
                raise ValueError('tool receipt has no exact local result')
            body = json.loads(row[1])
            if (seal(body) != row[0] or body['decision']['subject'] != subject
                    or body['event']['op'] != 'result' or body['event']['result'] != result):
                raise ValueError('tool receipt result differs from its frozen turn')
        return _known_reply(self.root, self.project, slot, ticket, self.chain)

    def internal_check(self, request, *, recover_only=False):
        ticket = seal(["precompute_internal_check", self.project, self.version, self.chain, request["binding"]])
        projected = self._projected("internal_check", request, ticket)
        known = _known_reply(self.root, self.project, "internal_check", ticket,
                             self.chain)
        if known is not None or recover_only:
            return known
        return self._call("internal_check", request, claim=ticket)

    def internal_review(self, packet, *, recover_only=False):
        slot = "internal_review_repair" if packet.get("repair") else "internal_review"
        ticket = seal(["precompute_" + slot, self.project, self.version, self.chain, packet["evidence_ref"]])
        projected = self._projected(slot, packet, ticket)
        known = _known_reply(self.root, self.project, slot, ticket,
                             self.chain)
        if known is not None or recover_only:
            return known
        return self._call(slot, packet, claim=ticket)

    def internal_recipe(self, slot, packet, ticket, *, recover_only=False):
        if slot not in ("internal_recipe", "internal_recipe_review"):
            raise ValueError("unauthorised targeted method slot")
        projected = self._projected(slot, packet, ticket)
        known = _known_reply(self.root, self.project, slot, ticket, self.chain)
        if known is not None or recover_only:
            return known
        return self._call(slot, packet, claim=ticket)

    def role_unattempted(self, role, ticket, packet):
        """Classify an exact dispatched role ticket without reserving or sending."""
        if role not in team_dispatch.TARGET or ticket != self._slot_ticket(role, packet):
            raise ValueError('misbound team slot ticket')
        messages = self._messages(self._projected(role, packet))
        with dialogue.connection(self.root) as db:
            db.execute('BEGIN')
            return _role_ticket_unreserved(db, self.project, role, ticket, seal(messages))

    def role_recovery_ready(self, role, ticket, packet):
        if role not in team_dispatch.TARGET or ticket != self._slot_ticket(role, packet):
            raise ValueError('misbound team recovery ticket')
        return self._ordinary_recovery_ready(role,packet,ticket)

    def known_reply(self, slot, ticket, packet):
        """Read a successful exact-slot receipt, or None. Never reserve or send."""
        if slot not in team_dispatch.TARGET or ticket != self._slot_ticket(slot, packet):
            raise ValueError("misbound team slot ticket")
        _, _, version, path = _scope(self.root, self.project)
        if version != self.version:
            raise ValueError('known role reply is outside the current review')
        with specialist_rounds.journal_read_transaction(path) as db:
            sent = team_dispatch.dispatch_record(db,version,packet['task_id'],packet['binding'])
            if sent is None or sent['request'] != packet or sent['role'] != slot:
                raise ValueError('known role reply differs from its exact recorded request')
        return _known_reply(self.root, self.project, slot, ticket, self.chain)

    def _slot_ticket(self, slot, packet=None):
        if slot in team_dispatch.TARGET:
            if packet is None or packet["role"] != slot:
                raise ValueError("bound role task required")
            return task_ticket(self.project, self.version, packet)
        return seal(["precompute_team", self.project, self.version, slot])

    def _projected(self, slot, packet, claim=None):
        """A platform-built send projection cannot reject a research answer."""
        current = (slot in team_dispatch.TARGET or slot in ('owner_work', 'method_harness')
                   or slot in {'repair_' + role for role in team_dispatch.TARGET}
                   or slot.startswith('tool_') and slot.removeprefix('tool_') in team_dispatch.TARGET)
        if not current:
            return self._build_projection(slot, packet, claim)
        try:
            return self._build_projection(slot, packet, claim)
        except (research_team_round.RoleReceiptPending, TeamModelAuthorizationRequired,
                LegacyLeadIntakePending, LegacySummaryIntakePending, RoleReplyFormatRejected):
            raise
        except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as error:
            from app.research_lab.team_execution_errors import PlatformExecutionBlocked
            code = 'owner_step_binding_invalid' if slot == 'owner_work' else 'role_preflight_invalid'
            raise PlatformExecutionBlocked(code) from error

    def _build_projection(self, slot, packet, claim=None):
        if slot == 'method_harness':
            from app.research_lab import method_harness_transport as protocol
            from app.research_lab import team_rejection
            if not self.released:
                raise ValueError('explicit release for this action required')
            _, _, version, path = _scope(self.root, self.project)
            if version != self.version:
                raise ValueError('team transport scope changed')
            projected_claim = None
            with specialist_rounds.journal_read_transaction(path) as db, team_dispatch_summary.proof_scope(db):
                request_ticket = claim
                repair_claim = None
                issued = protocol.require_request(db, self.project, self.version, self.chain,
                                                  packet['packet'], packet['step'])
                issued_rows = [row for row in protocol.history(db, self.project, self.version, self.chain, packet['packet'])
                               if row['event']['op'] == 'request' and row['event']['step'] == packet['step']
                               and row['event']['request'] == issued]
                if len(issued_rows) != 1:
                    raise ValueError('method SDK request has no exact original row')
                issued_row = deepcopy(issued_rows[0])
                repair = issued['context'].get('repair')
                if repair is not None:
                    family = team_rejection.replay(db, self.version, 'primary',
                        task_ticket(self.project, self.version, packet['packet']))
                    repair_claim = family['claim'] if family else None
                    if (repair_claim is None or repair_claim['binding'] != repair['claim_binding']
                            or team_rejection.ticket(self.project, repair_claim) != repair['claim_ticket']):
                        raise ValueError('method SDK repair request has no current exact claim')
                    projected_claim = _role_repair_projection(db, self.root, self.project, self.version,
                        self.chain, 'method', repair_claim, repair['claim_ticket'], for_send=True)
                    if protocol.repair_context(self.project, projected_claim.packet) != repair:
                        raise ValueError('method SDK repair request differs from current safe feedback')
                else:
                    sent = team_dispatch.current_dispatch(db, self.version, packet['packet']['task_id'])
                    if sent['request'] != packet['packet'] or sent['role'] != 'method':
                        raise ValueError('method SDK task differs from current dispatch')
                    _require_current_task_materials(db, self.root, self.project, self.version, self.chain, sent)
                tool_start = None
                if issued['context']['tool_turn'] is not None:
                    from . import research_team_tools as tools
                    tool_start = self._method_stage_start(packet['packet'])
                    history = tools.consumed_history(db, self.version, packet['packet']['task_id'],
                        packet['packet']['binding'], issued['context']['tool_turn'])[tool_start:]
                    if not history:
                        raise ValueError('method SDK continuation has no current-stage tool result')
                    for item in history:
                        proof = tools._prove_source(db, self.version, item['ref'])
                        if proof.lookup is not None:
                            tools._require_current_source(db, self.root, self.version,
                                dict(project=self.project, chain=self.chain, round_number=1,
                                     review_version=self.version), proof)
                        else:
                            _require_current_tool_result(db, self.root, self.project, self.version,
                                self.chain, item['result'])
            # The issued wire is immutable. Rendering changes apply to new requests.
            initial = deepcopy(issued['initial_messages'])
            initial = protocol.issued_schema_layout(initial, issued, project=self.project, version=self.version,
                chain=self.chain, packet=packet['packet'], step=packet['step'])
            if (request_ticket != issued['ticket'] or issued.get('initial_messages', issued['messages'][:-1]) != initial):
                raise ValueError('method SDK frozen task projection changed')
            wire_projection = (dict(native_payload=issued['native_payload']) if 'native_payload' in issued
                               else dict(messages=issued['messages']))
            return _NativeMethodProjection(wire_projection, projected_claim, issued_row, tool_start)
        if slot in ('lead', 'repair_lead', 'cycle', 'summary', 'repair_summary',
                    'review_peer_update', 'repair_peer_update_review', 'review_stalled', 'repair_stalled_review'):
            raise ValueError('legacy stage controllers cannot send under the owner work contract')
        if not self.released:
            raise ValueError("explicit release for this action required")
        question, materials, version, path = _scope(self.root, self.project)
        if version != self.version:
            raise ValueError("team transport scope changed")
        with specialist_rounds.journal_read_transaction(path) as db, team_dispatch_summary.proof_scope(db):
            owner_memo, scope_memo = _owner_history_memo(db, self.root, None), {}
            if slot == 'owner_work':
                return _owner_work_projection(db, self.root, self.project, version, self.chain,
                                               packet, claim, for_send=True, owner_memo=owner_memo, scope_memo=scope_memo)
            if slot == "repair_coordination":
                return _coordination_repair_projection(db, self.root, self.project, version, self.chain,
                                                        packet, claim, for_send=True)
            if slot.startswith("repair_") and slot.removeprefix("repair_") in team_dispatch.TARGET:
                return _role_repair_projection(db, self.root, self.project, version, self.chain,
                                                   slot.removeprefix("repair_"), packet, claim, for_send=True)
            if slot == "coordination":
                return _coordination_projection(db, self.root, self.project, version, self.chain, packet, claim,
                                                statuses=("claimed",))
            if slot in ("internal_recipe", "internal_recipe_review"):
                from . import research_internal_recipe as targeted

                subject = ["team_internal_check", self.project, version, self.chain, packet["binding"]]
                history = specialist_rounds.history(db, subject)
                reviewing = slot == "internal_recipe_review"
                stage = "recipe_review_claim" if reviewing else "recipe_claim"
                if (len(history) != (5 if reviewing else 3)
                        or history[1]["binding"] != packet["result_binding"]
                        or history[-1]["event"] != dict(op=stage, packet=packet, ticket=claim)
                        or claim != seal([subject, slot, packet])):
                    raise ValueError("targeted method has no bound claim")
                result = history[1]["event"]["result"]
                request = history[0]["event"]["request"]
                current = targeted.evidence(db, self.root, self.project, version, self.chain, request, result)
                if current != packet["evidence"]:
                    raise ValueError("targeted method inputs changed")
                action = ("Review the candidate and select only its exact preview_hash as recipe_ref, or null."
                          if reviewing else "Design a descriptive preview using the new verified receipt. "
                          "Select supplied receipt references only and return recipe=null if insufficient.")
                schema = targeted.Selection if reviewing else targeted.Proposal
                if reviewing and packet["candidate"]["preview"] is None:
                    schema = targeted.GapDecision
                    action = ("Decide how to handle the method specialist's evidence gap. Keep the original question. "
                              "Continue only if a different scoped window check could change the decision. "
                              "Describe the unresolved issue, different approach and decision impact; let the data role choose parameters. "
                              "If material is required or the branch should stop, explain why and state a reopen condition.")
                return dict(messages=[
                    dict(role="system", content=action + " Do not request execution or infer results. "
                         "Return one JSON object: " + canonical(schema.model_json_schema())),
                    dict(role="user", content=canonical(dict(question=question, purpose=request["purpose"], **packet)))])
            if slot in ("internal_review", "internal_review_repair"):
                repair = slot == "internal_review_repair"
                subject = ["team_internal_check", self.project, version, self.chain, packet["binding"]]
                history = specialist_rounds.history(db, subject)
                ticket = seal(["precompute_" + slot, self.project, version, self.chain, packet["evidence_ref"]])
                index = 3 if repair else 2
                event = "review_repair_claim" if repair else "review_claim"
                if (claim != ticket or len(history) <= index or history[1]["binding"] != packet["evidence_ref"]
                        or history[index]["event"] != dict(op=event, packet=packet)):
                    raise ValueError("targeted review has no current journal claim")
                from . import research_internal_check
                research_internal_check._current_result(self.root, self.project, version, self.chain, packet["result"])
                if repair:
                    schema = research_internal_check.TargetedReview.model_json_schema()
                    schema["properties"]["evidence_ref"]["const"] = packet["evidence_ref"]
                    result = {k: v for k, v in packet["result"].items() if k not in ("result_ref", "quote_hash", "content_hash")}
                    return dict(messages=[
                        dict(role="system", content="The evidence reference used the local tool receipt identifier. "
                             "Submit your own review bound to the supplied evidence_ref. Decide only what this check supports; "
                             "no execution, no inference beyond the checked scope. Use only remaining_operations to continue. "
                             "Return one JSON object: " + canonical(schema)),
                        dict(role="user", content=canonical(dict(question=question, purpose=history[0]["event"]["request"]["purpose"],
                            evidence_ref=packet["evidence_ref"], result=result, remaining_operations=packet["remaining_operations"])))])
                return dict(messages=[
                    dict(role="system", content="Review only the newly bound check; keep the original question intact. "
                         "A name match does not verify quote coverage, and no check approves a plan or computes a result. "
                         "Select continue_internal only with a usable new receipt and pick next_operation from "
                         "remaining_operations. If none remain, do not request another check. "
                         "Otherwise use wait_material or stop_round. Reply in JSON to this schema: "
                         + canonical(research_internal_check.TargetedReview.model_json_schema())),
                    dict(role="user", content=canonical(dict(question=question,
                        purpose=history[0]["event"]["request"]["purpose"],
                        evidence_ref=packet["evidence_ref"], result=packet["result"],
                        remaining_operations=packet["remaining_operations"])))])
            if slot == "internal_check":
                from . import research_internal_check
                binding = packet["binding"]
                subject = ["team_internal_check", self.project, version, self.chain, binding]
                history = specialist_rounds.history(db, subject)
                ticket = seal(["precompute_internal_check", self.project, version, self.chain, binding])
                if (claim != ticket or len(history) != 1 or history[0]["event"] !=
                        dict(op="claim", request=packet) or "intraday_catalogue" not in materials):
                    raise ValueError("internal check has no current journal claim")
                operation = packet["operation"]
                instruction = ("Return one flat JSON object matching the schema, without an intent wrapper. "
                    "Choose the smallest useful check from the selected directory. Dates YYYY-MM-DD and "
                    "times HH:MM Asia/Shanghai. Use bound_source_evidence for the already checked window; "
                    "a native code and a quote symbol are not automatically equivalent. "
                    "Do not guess source identifiers; if evidence is insufficient "
                    "use defer rather than guessing. Do not request raw rows, new data sources or compute. "
                    "JSON Schema: " + canonical(research_internal_check.response_schema(operation)))
                evidence = dict(bound_source_evidence=research_internal_check.bound_source_evidence(
                    db, self.root, self.project, version, self.chain, packet))
                if "parent_check" in packet:
                    result = research_internal_check.successor_evidence(db, self.project, version, self.chain, packet)
                    research_internal_check._current_result(self.root, self.project, version, self.chain, result)
                    evidence["prior_check_result"] = result
                    if "followup" in packet:
                        evidence["followup"] = packet["followup"]
                return dict(messages=[
                    dict(role="system", content=instruction),
                    dict(role="user", content=canonical(dict(question=question, purpose=packet["purpose"],
                        minimum_endpoints=packet.get("minimum_endpoints"),
                        directory=json.loads(materials["intraday_catalogue"]),
                        registered_calendar=json.loads(materials["dataset"]).get("registered_calendar", []),
                        **evidence)))])
            if slot.startswith("tool_") and slot.removeprefix("tool_") in team_dispatch.TARGET:
                from . import research_team_tools as tools
                role = slot.removeprefix("tool_")
                rows = team_dispatch._history(db, version)
                task = team_dispatch._state(rows)["tasks"][packet["packet"]["task_id"]]
                if task["state"] != "dispatched" or task["role"] != role:
                    raise ValueError("tool continuation is not on the current task step")
                _verify_successor_origin(db, self.root, self.project, version, self.chain, task['task_id'],
                    owner_memo=owner_memo, scope_memo=scope_memo)
                if task['kind'] == 'assistance':
                    verify_peer_origin(db, self.root, self.project, version, self.chain, task, current=True,
                                       owner_memo=owner_memo, scope_memo=scope_memo)
                sent = team_dispatch._sent(rows, packet["packet"]["task_id"])
                _verify_parent_dispositions(db, self.root, self.project, version, self.chain, sent,
                                             for_send=True, owner_memo=owner_memo, scope_memo=scope_memo)
                _verify_peer_revision_origin(db, self.root, self.project, version, self.chain, sent,
                    owner_memo=owner_memo, scope_memo=scope_memo)
                expected = sent["request"]
                from app.research_lab import team_research_context
                team_research_context.require_task_context(db, self.root, self.project, version, sent, current=True)
                turn = packet["turn"]
                expected_ticket = seal(["precompute_team_tool", self.project, version, role, expected["binding"], turn])
                if packet["packet"] != expected or claim != expected_ticket:
                    raise ValueError("tool follow-up outside released team scope")
                _require_tool_scope(db, self.root, self.project, version, self.chain,
                    team_dispatch._sent(rows, expected['task_id'])['task']['materials'],
                    owner_memo=owner_memo, scope_memo=scope_memo)
                history = tools.consumed_history(db, version, expected["task_id"], expected["binding"], turn)
                if history[-1]['result'] != packet["result"]:
                    raise ValueError("tool result differs from journal")
                for item in history:
                    tools.validate_source(db, version, item['ref'])
                    tools.require_current_result(self.root, dict(project=self.project, chain=self.chain,
                        round_number=1, review_version=version), item['result'])
                return dict(messages=tools.messages(role, expected, history,
                    reply_packet=tools.completion_packet(db, version, sent, turn)))
            if claim is not None:
                raise ValueError("unrecognized role action claim")
            task_id = packet["task_id"]
            dispatched = team_dispatch.current_dispatch(db, version, task_id)
            if dispatched['role'] != slot:
                raise ValueError("role not dispatched")
            _require_current_task_materials(db, self.root, self.project, version, self.chain, dispatched)
            expected = dispatched["request"]
        if expected != packet:
            raise ValueError("team packet differs from journal")
        if slot in team_dispatch.TARGET:
            from . import research_team_tools as tools
            return dict(messages=tools.messages(slot, expected, source_packet=dispatched.get('method_packet')))
        return expected

    @staticmethod
    def _messages(projected):
        if isinstance(projected, _NativeMethodProjection):
            projected = projected.wire_projection
        elif isinstance(projected, _RoleRepairProjection):
            projected = projected.packet
        if 'native_payload' in projected:
            return projected['native_payload']
        if 'role_context' in projected:
            context = deepcopy(projected['role_context'])
            if projected.get('method_trial_context'):
                context['tested_trials'] = deepcopy(projected['method_trial_context']['tested_trials'])
            guidance = ('完成当前任务。按 problems 修正当前交件，研究判断和参数由你决定。'
                '平台已处理回件归属，无需追查或说明历史回复。证据不足可说明缺口并上报。')
            if context['current'].get('action_kind'):
                guidance += ('当前修订动作是 ' + context['current']['action_kind'] + '。'
                    '按所附契约提交该动作的完整修订，或提交含 hold、reason、reopen_when 的受阻说明。')
            return [dict(role='system', content=guidance + '\nJSON Schema: ' + canonical(projected['schema'])),
                    dict(role='user', content=canonical(context))]
        evidence = projected.get('evidence', {})
        if 'peer_material_wire_protocol' in evidence:
            from app.research_lab.peer_material_wire_projection import repair_messages
            return repair_messages(projected)
        if evidence.get('outbound_protocol') == 'method_dependency_opinions_v1':
            from app.research_lab.role_opinion_projection import repair_messages
            return repair_messages(projected)
        business = projected.get('current_business_request', {})
        if 'owner_summary_wire_protocol' in projected or 'owner_assistance_wire_protocol' in projected:
            if projected['stage_origin']['stage'] == 'summary':
                from app.research_lab.owner_review_opinion_projection import project_summary
                if projected.get('owner_summary_wire_protocol') != 'owner_summary_opinions_v1' or 'owner_assistance_wire_protocol' in projected:
                    raise ValueError('invalid summary wire protocol')
                view = project_summary(projected)
            else:
                from app.research_lab.owner_assistance_wire_projection import project
                if projected.get('owner_assistance_wire_protocol') != 'owner_assistance_opinions_v1' or 'owner_summary_wire_protocol' in projected:
                    raise ValueError('invalid assistance wire protocol')
                view = project(projected)
            return [
                dict(role='system', content=view['instruction'] + '\nJSON Schema: ' + canonical(view['schema'])),
                dict(role='user', content=canonical({k: v for k, v in view.items() if k not in ('instruction', 'schema')})),
            ]
        if (projected.get('stage_origin', {}).get('stage') == 'lead'
                and projected.get('task_material_protocol') is not None
                and projected.get('wire_action_schema_only')):
            # The owner action schema is authoritative. Keep the original
            # bootstrap instructions/schema local instead of sending two
            # contradictory task material contracts.
            projected = dict(projected, current_business_request={
                key:value for key,value in business.items() if key not in ('instruction','schema')})
            business = projected['current_business_request']
        if business.get('stage') == 'summary' and business.get('evidence', {}).get('contract_continuations'):
            from app.research_lab.team_summary_work import outbound_contract_business
            reviewed_business = outbound_contract_business(business)
            if projected.get('wire_action_schema_only'):
                del reviewed_business['schema']
            projected = dict(projected, current_business_request=reviewed_business)
        elif business.get('stage') == 'summary' and business.get('evidence', {}).get('owner_assignments'):
            from app.research_lab.team_summary_work import outbound_assignment_business
            reviewed_business = outbound_assignment_business(business)
            if projected.get('wire_action_schema_only'):
                del reviewed_business['schema']
            projected = dict(projected, current_business_request=reviewed_business)
        elif business.get('stage') == 'summary' and business.get('evidence', {}).get('supplement_reviews'):
            from app.research_lab.team_summary_work import outbound_supplement_business
            reviewed_business = outbound_supplement_business(business)
            if projected.get('wire_action_schema_only'):
                del reviewed_business['schema']
            projected = dict(projected, current_business_request=reviewed_business)
        elif business.get('stage') == 'summary' and any(business.get('evidence', {}).get(key)
                for key in ('user_clarifications', 'internal_reviews')):
            from app.research_lab.team_summary_work import outbound_clarification_business

            reviewed_business = outbound_clarification_business(business)
            if projected.get('wire_action_schema_only'):
                del reviewed_business['schema']
            projected = dict(projected, current_business_request=reviewed_business)
        if 'owner_work_id' in projected and 'messages' not in projected:
            from app.research_lab.owner_review_opinion_projection import project
            projected = project(projected)
        return projected["messages"] if "messages" in projected else [
            dict(role="system", content=projected["instruction"] + "\nJSON Schema: " + canonical(projected["schema"])),
            dict(role="user", content=canonical({k: v for k, v in projected.items()
                                                if k not in ("instruction", "schema", "wire_action_schema_only")}))]

    def _require_current_writer(self, slot, packet):
        """Check mechanical declarations only for a genuinely new send."""
        from app.research_lab import team_work_assignment, specialist_pilot, team_owner_work
        from app.research_lab.team_execution_errors import PlatformExecutionBlocked

        def require(condition):
            if not condition:
                raise PlatformExecutionBlocked('owner_step_binding_invalid' if slot == 'owner_work'
                                               else 'role_preflight_invalid')

        require(slot not in ('coordination', 'repair_coordination', 'method', 'tool_method'))
        if slot == 'owner_work':
            require(packet.get('progress_protocol') == team_dispatch.TASK_PROGRESS_PROTOCOL
                    and packet.get('peer_request_protocol') == consultation.PEER_PROTOCOL)
            stage = packet['stage_origin']['stage']
            require(stage != 'task_review' and 'dependency_protocol' not in packet)
            if stage != 'summary':
                require(packet.get('owner_assistance_wire_protocol') == 'owner_assistance_opinions_v1')
            if stage == 'summary':
                require(packet.get('owner_summary_wire_protocol') == 'owner_summary_opinions_v1'
                        and packet.get('summary_binding_protocol') == team_dispatch_summary.SUMMARY_BINDING_PROTOCOL
                        and packet['current_business_request'].get('user_request_protocol')
                            == team_dispatch_summary.USER_REQUEST_PROTOCOL)
            if stage == 'lead' and team_work_assignment.enabled(packet['materials']):
                require(packet.get('task_material_protocol') == team_work_assignment.TASK_MATERIAL_PROTOCOL)
            if stage in team_work_assignment.ASSIGNMENT_STAGES and team_work_assignment.enabled(packet['materials']):
                require(packet.get('assignment_scope_protocol') == team_work_assignment.SCOPE_PROTOCOL
                        and packet.get('task_material_protocol') == team_work_assignment.TASK_MATERIAL_PROTOCOL
                        and packet.get('assignment_action_protocol') == team_work_assignment.ASSIGNMENT_ACTION_PROTOCOL)
            return
        if slot == 'method_harness' or slot.startswith('tool_') and slot[5:] in team_dispatch.TARGET:
            original = packet['packet']
            task_id, binding = original['task_id'], original['binding']
            role = 'method' if slot == 'method_harness' else slot[5:]
        elif slot.startswith('repair_') and slot[7:] in team_dispatch.TARGET:
            original = None
            task_id, binding = packet['evidence']['task_id'], packet['evidence']['request_binding']
            role = slot[7:]
        elif slot in team_dispatch.TARGET:
            original = packet
            task_id, binding = packet['task_id'], packet['binding']
            role = slot
        else:
            return  # Internal checks have their own frozen authority contract.
        _, _, version, path = _scope(self.root, self.project)
        require(version == self.version)
        with specialist_rounds.journal_read_transaction(path) as db:
            sent = team_dispatch.dispatch_record(db, version, task_id, binding)
            task = team_dispatch.status(db, version)['tasks'].get(task_id)
        require(sent is not None and sent['role'] == role and (original is None or sent['request'] == original))
        require(sent['request'].get('peer_material_wire_protocol') == 'peer_material_opinions_v1')
        if slot.startswith('repair_') and original is None:
            require(packet['evidence'].get('peer_material_wire_protocol') == 'peer_material_opinions_v1')
        assignment = json.loads(sent['task']['assignment'])
        require(assignment.get('progress_protocol') == team_dispatch.TASK_PROGRESS_PROTOCOL
                and assignment.get('peer_request_protocol') == consultation.PEER_PROTOCOL
                and assignment.get('trial_binding_protocol') == specialist_pilot.TRIAL_BINDING_PROTOCOL)
        require(task is not None and assignment.get('kind') == task['kind'])
        if task['kind'] == 'assistance':
            require(assignment.get('request_id') == task['request_id']
                    and assignment.get('parent_origin') == task['parent_origin'])
        elif team_work_assignment.enabled(sent['task']['materials']):
            require(assignment.get('task_material_protocol') == team_work_assignment.TASK_MATERIAL_PROTOCOL)

    def _call(self, slot, packet, *, claim=None):
        from app.research_lab import role_transport_recovery
        if slot in ('coordination', 'repair_coordination', 'method', 'tool_method'):
            self._require_current_writer(slot, packet)
        projected = self._projected(slot, packet, claim)
        if isinstance(projected, _NativeMethodProjection):
            public_projection = projected.wire_projection
        elif isinstance(projected, _RoleRepairProjection):
            public_projection = projected.packet
        else:
            public_projection = projected
        native_repair = (projected.repair if isinstance(projected, _NativeMethodProjection)
                         and 'native_payload' in projected.wire_projection else None)
        if (native_repair is not None and (native_repair.packet['stage'] != 'primary'
                or native_repair.packet['evidence']['role'] != 'method'
                or native_repair.packet['evidence']['origin_producer']['slot'] != 'method_harness')):
            native_repair = None
        original_projection = deepcopy(projected) if native_repair is not None else None
        original_call_packet = deepcopy(packet) if native_repair is not None else None
        messages = self._messages(projected)
        ticket = claim or self._slot_ticket(slot, packet)
        known = _known_reply(self.root, self.project, slot, ticket, self.chain)
        if known is not None:
            return known
        with dialogue.connection(self.root) as ledger:
            attempts = (ledger.execute('SELECT r.result,l.grant_id FROM chain_model_links l JOIN model_receipts r '
                'ON r.grant_id=l.grant_id AND r.request_key=l.request_key '
                'WHERE l.project_id=? AND l.request_key=?', (self.project, ticket)).fetchall()
                if ledger.execute("SELECT 1 FROM sqlite_master WHERE name='chain_model_links'").fetchone() else [])
            continued = set()
            if slot == 'method_harness' and attempts:
                from app.research_lab import method_transport_recovery
                continued = method_transport_recovery.continued_grants(
                    ledger, self.project, ticket, chain=self.chain, wire=messages)
            elif role_transport_recovery.supports(slot) and attempts:
                continued = role_transport_recovery.continued_grants(
                    ledger, self.project, ticket, slot=slot, chain=self.chain, wire=messages)
        for row in attempts:
            result = json.loads(row[0])
            if (result['status'] == 'unknown' and not (slot in ('owner_work', 'method_harness')
                    and result.get('transport_phase') == 'local_pre_send_rejected') and row[1] not in continued):
                raise research_team_round.RoleReceiptPending('original paid outcome unknown; do not resend')
        from app.research_lab.runtime import require_runtime
        require_runtime()
        self._require_current_writer(slot, packet)
        if slot == 'method_harness':
            from app.research_lab.native_method_channel import NativeMethodProtocol
            if not isinstance(messages, dict):
                raise ValueError('historical SDK envelope transport is audit only')
            wire = NativeMethodProtocol(messages)
        else:
            wire = _Wire(slot, messages)
        output = self.route["max_output"]
        tokens, cost = estimate(self.route, messages, output, build_messages=wire.messages)

        def require_current_route():
            if model_channel.configured_route() != self.route:
                raise ValueError("team transport scope changed")

        def require_current_native_repair():
            from . import research_team_tools as tools
            from app.research_lab import team_rejection
            from app.research_lab import method_harness_transport as protocol, team_submission_source

            if projected != original_projection or packet != original_call_packet:
                raise ValueError('local repair proof or its frozen payload changed')
            _, _, version, path = _scope(self.root, self.project)
            if version != self.version:
                raise ValueError('team transport scope changed')
            base = native_repair.packet['evidence']
            chain = chain_budget.project_status(self.root, self.project)['chain']
            if (not chain or chain['chain_id'] != self.chain or not chain.get('team_authorization')
                    or chain['root_project'] != self.project):
                raise ValueError('current project team authorization required for primary repair')
            with specialist_rounds.read_snapshot(path) as db, team_dispatch_summary.proof_scope(db):
                state = team_dispatch.status(db,version)
                sent = team_dispatch.dispatch_record(db,version,base['task_id'],base['request_binding'])
                failures = db.execute("SELECT binding,body FROM specialist_rounds WHERE subject=? "
                    "AND json_extract(body,'$.event.op')='collect' "
                    "AND json_extract(body,'$.event.task_id')=? "
                    "AND json_extract(body,'$.event.binding')=? "
                    "AND json_extract(body,'$.event.error') IS NOT NULL LIMIT 2",
                    (seal(team_dispatch._subject(version)),base['task_id'],base['request_binding'])).fetchall()
                if len(failures)!=1:
                    raise ValueError('repair original failed receipt is missing or ambiguous')
                failure = json.loads(failures[0][1])
                if (seal(failure)!=failures[0][0] or failure['decision']['subject']!=team_dispatch._subject(version)
                        or sent!=native_repair.sent or failure['event']!=native_repair.failure):
                    raise ValueError('repair original dispatch or failed receipt changed')
                _require_current_role_repair_state(db,version,base,state,sent)
                family = team_rejection.replay(db, version, 'primary', base['origin_ticket'])
                saved = [item for item in family['claims'] if item['packet'] == native_repair.packet
                         and item['ticket'] == projected.issued_row['event']['request']['context']['repair']['claim_ticket']] if family else []
                if (len(saved) != 1 or family['origin'] != base
                        or family['origin_protocol'] != native_repair.origin_protocol
                        or family['status'] != 'claimed' or family['claim'] != native_repair.packet
                        or family['claim_ticket'] != saved[0]['ticket']
                        or [item for item in family['rejections'] if item['binding'] == native_repair.packet['rejection_binding']]
                        != [native_repair.parent_rejection]):
                    raise ValueError('primary repair has no outstanding exact original claim')
                issued_rows = [row for row in protocol.history(db, self.project, version, self.chain, packet['packet'])
                               if row['event']['op'] == 'request' and row['event']['step'] == packet['step']]
                if issued_rows != [projected.issued_row]:
                    raise ValueError('method SDK original issued request changed')
                issued = projected.issued_row['event']['request']
                if claim != issued['ticket']:
                    raise ValueError('method SDK original ticket changed')
                journal = specialist_rounds.history(db, ['role_local_tools', version, 'method', base['request_binding']])
                if len(journal) % 2:
                    raise ValueError('tool source is still unreconciled')
                consumed = tools.consumed_history(db, version, base['task_id'], base['request_binding'],
                    len(journal) // 2 - 1) if journal else []
                notebook = team_dispatch.ws.view(db, state['notebook'])
                actual_scope = {item['ref']: dict(value=canonical(item['result']),
                    version=notebook['source_versions'].get(item['ref'])) for item in consumed}
                if actual_scope != native_repair.consumed_sources:
                    raise ValueError('role repair consumed tool source scope changed')
                team_submission_source.require_current_materials(db, version, base['task_id'], sent['task']['materials'])
                scope = dict(project=self.project, chain=self.chain, round_number=1, review_version=version)
                for source in native_repair.tool_sources:
                    result = tools._require_current_source(db, self.root, version, scope, source)
                    if result is not None:
                        _require_current_tool_result(db, self.root, self.project, version, self.chain, result)
                residual = {ref: value for ref, value in base['materials'].items()
                            if ref == 'work_contract' or ref.startswith(('peer:', 'supplement/'))}
                _require_current_registered_materials(db,self.root,self.project,version,self.chain,residual,
                                                       recipient_task_id=base['task_id'])
                if issued['context']['tool_turn'] is not None:
                    if self._method_stage_start(packet['packet']) != projected.tool_start:
                        raise ValueError('method SDK tool stage changed')

        def require_current_projection():
            self._require_current_writer(slot, packet)
            if native_repair is not None:
                try:
                    require_current_native_repair()
                except (research_team_round.RoleReceiptPending, TeamModelAuthorizationRequired,
                        LegacyLeadIntakePending, LegacySummaryIntakePending, RoleReplyFormatRejected):
                    raise
                except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as error:
                    from app.research_lab.team_execution_errors import PlatformExecutionBlocked
                    raise PlatformExecutionBlocked('role_preflight_invalid') from error
                require_current_route()
                return
            current = self._projected(slot, packet, claim)
            if isinstance(current, _NativeMethodProjection):
                current_public = current.wire_projection
            elif isinstance(current, _RoleRepairProjection):
                current_public = current.packet
            else:
                current_public = current
            if current_public != public_projection:
                raise ValueError("team projection changed before send")
            require_current_route()

        def require_original_ticket(db, grant):
            if role_transport_recovery.supports(slot):
                role_transport_recovery.require_send(db,self.project,ticket,grant['grant_id'],messages,slot)
                return
            if slot in ('owner_work', 'method_harness'):
                if slot == 'owner_work':
                    from app.research_lab import owner_transport_recovery as recovery
                else:
                    from app.research_lab import method_transport_recovery as recovery
                recovery.require_send(db,self.project,ticket,grant['grant_id'],messages)
                return
            if db.execute("SELECT 1 FROM chain_model_links WHERE project_id=? AND request_key=? AND grant_id!=?",
                          (self.project, ticket, grant["grant_id"])).fetchone():
                raise ValueError("team slot already attempted")

        def guard(grant):
            require_current_projection()
            with dialogue.connection(self.root) as db:
                require_original_ticket(db, grant)

        self._require_current_writer(slot, packet)
        require_current_route()
        with dialogue.connection(self.root) as db:
            require_original_ticket(db, {"grant_id": ""})
        chain = _capacity(self.root, self.project, tokens, cost,
                          recovery=getattr(self, "confirmed_recovery", None),
                          review_version=self.version, route=self.route)
        if chain["chain_id"] != self.chain:
            raise ValueError("team chain changed")
        workspace = ResearchWorkspace(self.root)
        authorization = {}
        if chain.get('model_consent'):
            from app.research_lab import team_model_authorization
            from app.research_lab.model_access import DEFAULT_MODEL_GRANT_TTL

            with workspace.connection() as db:
                db.execute('BEGIN IMMEDIATE')
                previous = team_model_authorization.latest_model_version(
                    db, self.chain, self.project, self.version, 1)
                issued = team_model_authorization.issue_model_version(
                    db, self.chain, self.project, self.version, 1, consent_binding=chain['model_consent'],
                    expected_previous_binding=previous['binding'] if previous else None,
                    technical_ttl=DEFAULT_MODEL_GRANT_TTL)
            authorization = dict(model_authorization_binding=issued['binding'], review_version=self.version)
        _, _, _, review_path = _scope(self.root, self.project)
        with workspace.connection(readonly=True) as metadata, closing(sqlite3.connect(
                review_path.as_uri() + '?mode=ro', uri=True)) as review_reader:
            def versions():
                return tuple(db.execute('PRAGMA data_version').fetchone()[0] for db in (metadata, review_reader))

            def reservation_guard(db, grant):
                self._require_current_writer(slot, packet)
                require_original_ticket(db, grant)
                if versions() != validated_versions:
                    raise _ReservationProjectionChanged

            def reservation_writer(db, grant):
                if role_transport_recovery.supports(slot):
                    role_transport_recovery.bind(db,self.project,ticket,grant,messages,slot)
                    return
                if slot in ('owner_work', 'method_harness'):
                    if slot == 'owner_work':
                        from app.research_lab import owner_transport_recovery as recovery
                    else:
                        from app.research_lab import method_transport_recovery as recovery
                    recovery.bind(db,self.project,ticket,grant,messages)

            access = ModelAccess(workspace, self.route, guard=guard, reservation_guard=reservation_guard,
                                 reservation_writer=reservation_writer if slot in ('owner_work', 'method_harness') or role_transport_recovery.supports(slot) else None,
                                 protocol=wire, live_enabled=True, chain_id=self.chain, round_number=1)
            if chain.get("team_authorization"):
                output = tokens = cost = None
            grant = access.authorize(self.project, messages, approved_by=self.owner, max_calls=1,
                                     max_tokens=tokens, max_cost_micros=cost, output_tokens=output,
                                     live_authorized=True, external_allowed=True, **authorization)
            try:
                # Read complete provenance outside the metadata writer. Under
                # that writer, require the same database versions and ticket.
                # Repeat only before reservation when a commit changed them.
                while True:
                    validated_versions = versions()
                    require_current_projection()
                    try:
                        result = access.invoke(grant, messages, ticket)
                    except _ReservationProjectionChanged:
                        continue
                    break
            finally:
                access.revoke(grant)
        if result["status"] == "unknown":
            raise research_team_round.RoleReceiptPending("team receipt unsuccessful; original ticket pending")
        _require_repair_json(slot, ticket, result)
        if slot == 'method_harness':
            from app.research_lab import method_harness_transport as protocol
            with specialist_rounds.read_snapshot(review_path) as db:
                issued = protocol.require_request(db, self.project, self.version, self.chain,
                    packet['packet'], packet['step'])
            self._method_format_rejection(packet['packet'], packet['step'], issued)
        if result["status"] != "returned" or result["budget_breach"]:
            raise ValueError("team receipt unsuccessful; no retry")
        return result["understanding"]
