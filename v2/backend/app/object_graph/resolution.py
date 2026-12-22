"""Grounded identity resolution, with owned attempts and atomic admission."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
import hashlib
import json
import re
from typing import Literal
import unicodedata
from uuid import uuid4

from pydantic import Field, ValidationError, model_validator

from app.db.connection import get_conn, init_db
from app.llm.prompts import get_prompt_contract
from app.llm.runtime import load_shared_router
from app.object_graph.identity import identity_fingerprint, normalize_identity
from app.object_graph.models import BindingDraft, EvidenceReference, Key, ObjectDraft, ResearchProfile, StrictModel, Text
from app.object_graph.repository import create_object_in_transaction, json_value, object_row
from app.object_graph.service import bind_in_transaction, domain_context, get_domain_binding_status, get_node_binding, node_context


TASK = 'object_identity_resolve_v1'
LEASE = timedelta(minutes=30)


class ResolutionRequest(StrictModel):
    domain_id: Key
    node_id: Key
    proposal: ObjectDraft
    research_profile: ResearchProfile
    confirm_paid_llm: bool = False


class NodeProposal(StrictModel):
    node_id: Key
    proposal: ObjectDraft
    research_profile: ResearchProfile


class DomainResolutionRequest(StrictModel):
    domain_id: Key
    nodes: list[NodeProposal] = Field(min_length=1, max_length=2000)
    confirm_paid_llm: bool = False

    @model_validator(mode='after')
    def unique_nodes(self):
        if len({node.node_id for node in self.nodes}) != len(self.nodes):
            raise ValueError('duplicate_node_proposal')
        return self


class IdentityAnswer(StrictModel):
    decision: Literal['same', 'new', 'ambiguous']
    candidate_ref: Key | None
    reason: Text
    evidence_refs: list[Key] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def selected_reference(self):
        if (self.decision == 'same') != (self.candidate_ref is not None):
            raise ValueError('only_same_requires_candidate_ref')
        if len(set(self.evidence_refs)) != len(self.evidence_refs):
            raise ValueError('duplicate_evidence_reference')
        return self


def _hash(value):
    return hashlib.sha256(json_value(value).encode('utf-8')).hexdigest()


def _normal(value):
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


def _catalog(conn, kind):
    return [object_row(row) for row in conn.execute(
        'SELECT * FROM standard_object_v2 WHERE kind=? ORDER BY object_id', (kind,))]


def prepare_resolution(request: ResolutionRequest):
    node, config_hash = node_context(request.domain_id, request.node_id)
    init_db()
    conn = get_conn()
    try:
        objects = _catalog(conn, request.proposal.kind)
    finally:
        conn.close()
    names = {_normal(name) for name in [request.proposal.name, *request.proposal.aliases]}

    def rank(obj):
        aliases = {_normal(name) for name in [obj['name'], *obj['aliases']]}
        exact = bool(names & aliases)
        similarity = SequenceMatcher(None, _normal(request.proposal.definition), _normal(obj['definition']), autojunk=False).ratio()
        return (-int(exact), -similarity, obj['object_id'])

    # Rank, never gate by lexical similarity. Until the facet index is connected,
    # every object of this declared kind remains visible; oversized packets fail
    # explicitly rather than silently dropping alternatives and declaring "new".
    candidates = [{'ref': f'C{i}', **obj} for i, obj in enumerate(sorted(objects, key=rank), 1)]
    evidence = {f'P{i}': ref.model_dump() for i, ref in enumerate(request.proposal.evidence, 1)}
    evidence['N1'] = {'source_kind': 'domain_config',
                      'source_ref': f'config/chains/{request.domain_id}.json#{request.node_id}',
                      'statement': f"{node['name']}: {node['description']}"}
    for candidate in candidates:
        for i, ref in enumerate(candidate['evidence'], 1):
            evidence[f"{candidate['ref']}E{i}"] = ref
    packet = {
        'domain_id': request.domain_id, 'node_id': request.node_id, 'config_hash': config_hash,
        'node': {'name': node['name'], 'description': node['description'], 'parent': node['parent']},
        'proposal': request.proposal.model_dump(), 'research_profile': request.research_profile.model_dump(),
        'candidates': candidates, 'evidence': evidence, 'candidate_search_complete': True,
        'catalog_hash': _hash(objects),
    }
    packet['input_hash'] = _hash([request.model_dump(), config_hash, get_prompt_contract(TASK).prompt_version])
    if len(json_value(packet)) > get_prompt_contract(TASK).max_text_chars:
        raise ValueError('identity_input_too_large_no_candidates_dropped')
    return packet


def _decoded(row):
    if row is None:
        return None
    result = dict(row)
    for key in ('request', 'answer'):
        result[key] = json.loads(result.pop(key + '_json'))
    result.pop('owner', None)
    return result


def get_resolution(resolution_id):
    init_db()
    conn = get_conn()
    try:
        return _decoded(conn.execute('SELECT * FROM object_identity_resolution_v2 WHERE resolution_id=?',
                                     (resolution_id,)).fetchone())
    finally:
        conn.close()


def _claim(packet):
    conn = get_conn()
    now, owner = datetime.now(timezone.utc), uuid4().hex
    try:
        conn.execute('BEGIN IMMEDIATE')
        positive = conn.execute("SELECT * FROM object_identity_resolution_v2 WHERE input_hash=? AND status='succeeded' ORDER BY finished_at DESC LIMIT 1",
                                (packet['input_hash'],)).fetchone()
        if positive:
            conn.commit()
            return False, dict(positive)
        if conn.execute('SELECT 1 FROM domain_node_binding_v2 WHERE domain_id=? AND node_id=? AND ended_at IS NULL',
                        (packet['domain_id'], packet['node_id'])).fetchone():
            raise ValueError('active_binding_conflict')
        row = conn.execute('SELECT * FROM object_identity_resolution_v2 WHERE input_hash=? AND catalog_hash=?',
                           (packet['input_hash'], packet['catalog_hash'])).fetchone()
        if row and (row['status'] in {'succeeded', 'ambiguous'} or
                    row['status'] == 'running' and datetime.fromisoformat(row['claimed_at']) > now - LEASE):
            conn.commit()
            return False, dict(row)
        if row:
            conn.execute("UPDATE object_identity_resolution_v2 SET status='running',owner=?,claimed_at=?,attempt_count=attempt_count+1,"
                         "finished_at=NULL,error='',answer_json='{}',raw_answer='',task_run_id=NULL,object_id=NULL WHERE resolution_id=?",
                         (owner, now.isoformat(), row['resolution_id']))
            resolution_id = row['resolution_id']
        else:
            resolution_id = 'resolution_' + uuid4().hex
            conn.execute('INSERT INTO object_identity_resolution_v2 '
                         '(resolution_id,domain_id,node_id,input_hash,catalog_hash,status,owner,claimed_at,request_json,answer_json,attempt_count) '
                         "VALUES (?,?,?,?,?,'running',?,?,?,'{}',1)",
                         (resolution_id, packet['domain_id'], packet['node_id'], packet['input_hash'], packet['catalog_hash'],
                          owner, now.isoformat(), json_value(packet)))
        saved = dict(conn.execute('SELECT * FROM object_identity_resolution_v2 WHERE resolution_id=?', (resolution_id,)).fetchone())
        conn.commit()
        return True, saved
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _run_model(packet, attempt):
    from app.llm.slot_health import record_task_result_slot_status

    contract = get_prompt_contract(TASK)
    Task, build_router, _ = load_shared_router()
    outward = dict(packet)
    outward['candidates'] = [{key: c[key] for key in ('ref', 'kind', 'name', 'definition', 'identity', 'aliases')}
                             for c in packet['candidates']]
    outward['attempt'] = attempt
    result = build_router().run_task(Task(
        task_type=TASK, messages=[{'role': 'system', 'content': contract.system_prompt},
                                 {'role': 'user', 'content': json_value(outward)}],
        temperature=contract.model['temperature'], max_tokens=contract.model['max_tokens'],
        prompt_version=contract.prompt_version, schema_version=contract.schema_version,
        metadata={'surface': 'object_graph_identity', 'response_format': {'type': 'json_object'}},
    ))
    record_task_result_slot_status(result, default_provider='deepseek')
    return result


def _unique_json(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate_json_key')
        result[key] = value
    return result


def _validate_answer(raw, packet):
    # Presentation-only normalization, matching existing V2 model consumers.
    # Never extract an object from prose, repair JSON, or change its fields.
    fenced = re.fullmatch(r'\s*```(?:json)?[ \t]*\r?\n(.*?)\r?\n```\s*', raw, flags=re.DOTALL | re.IGNORECASE)
    body = fenced.group(1) if fenced else raw
    answer = IdentityAnswer.model_validate(json.loads(body, object_pairs_hook=_unique_json))
    if set(answer.evidence_refs) - set(packet['evidence']):
        raise LookupError('reference_not_supplied')
    if answer.decision == 'same':
        candidate = next((c for c in packet['candidates'] if c['ref'] == answer.candidate_ref), None)
        if candidate is None:
            raise LookupError('candidate_not_supplied')
        proposed = normalize_identity(ObjectDraft.model_validate(packet['proposal']))
        old = candidate['identity']
        kind = candidate['kind']
        if kind == 'organization' and all(proposed[k] == old[k] for k in ('registry', 'jurisdiction')):
            if proposed['registry_id'] != old['registry_id']:
                raise LookupError('identity_conflict')
        if kind == 'financial_asset' and proposed != old:
            raise LookupError('identity_conflict')
    elif answer.decision == 'new':
        fingerprint = identity_fingerprint(ObjectDraft.model_validate(packet['proposal']))
        if any(c['identity_hash'] == fingerprint for c in packet['candidates']):
            raise LookupError('new_conflicts_with_registered_identity')
    return answer


def _finish(claim, *, status, answer=None, error='', raw='', run_id=None, object_id=None, conn=None):
    own = conn is None
    active = conn or get_conn()
    try:
        cursor = active.execute(
            'UPDATE object_identity_resolution_v2 SET status=?,answer_json=?,error=?,raw_answer=?,task_run_id=?,object_id=?,finished_at=? '
            "WHERE resolution_id=? AND owner=? AND status='running'",
            (status, json_value(answer or {}), error, raw, run_id, object_id, datetime.now(timezone.utc).isoformat(),
             claim['resolution_id'], claim['owner']),
        )
        if cursor.rowcount != 1:
            raise ValueError('resolution_owner_lost')
        if own:
            active.commit()
    finally:
        if own:
            active.close()


def _admit(request, packet, claim, answer, raw, run_id):
    _, current_hash = node_context(request.domain_id, request.node_id)
    if current_hash != packet['config_hash']:
        raise ValueError('configuration_changed')
    conn = get_conn()
    try:
        conn.execute('BEGIN IMMEDIATE')
        owner = conn.execute('SELECT owner,status FROM object_identity_resolution_v2 WHERE resolution_id=?', (claim['resolution_id'],)).fetchone()
        if owner is None or owner['owner'] != claim['owner'] or owner['status'] != 'running':
            raise ValueError('resolution_owner_lost')
        if _hash(_catalog(conn, request.proposal.kind)) != packet['catalog_hash']:
            raise ValueError('catalog_changed')
        if answer.decision == 'new':
            obj = create_object_in_transaction(conn, request.proposal)['object']
        else:
            chosen = next(c for c in packet['candidates'] if c['ref'] == answer.candidate_ref)
            canonical = ObjectDraft(kind=chosen['kind'], name=chosen['name'], definition=chosen['definition'],
                                    identity=chosen['identity'], aliases=[*request.proposal.aliases,
                                    *([request.proposal.name] if request.proposal.name != chosen['name'] else [])],
                                    evidence=request.proposal.evidence)
            obj = create_object_in_transaction(conn, canonical)['object']
        evidence = [EvidenceReference.model_validate(packet['evidence'][ref]) for ref in answer.evidence_refs]
        binding = BindingDraft(domain_id=request.domain_id, node_id=request.node_id, object_id=obj['object_id'],
                               research_profile=request.research_profile, reason=answer.reason, evidence=evidence)
        bind_in_transaction(conn, binding, packet['config_hash'])
        _finish(claim, status='succeeded', answer=answer.model_dump(), raw=raw, run_id=run_id, object_id=obj['object_id'], conn=conn)
        conn.commit()
        return obj['object_id']
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _reuse_success(request, claim):
    packet, answer = json.loads(claim['request_json']), json.loads(claim['answer_json'])
    if node_context(request.domain_id, request.node_id)[1] != packet['config_hash']:
        raise ValueError('configuration_changed')
    binding = BindingDraft(domain_id=request.domain_id, node_id=request.node_id, object_id=claim['object_id'],
                           research_profile=request.research_profile, reason=answer['reason'],
                           evidence=[EvidenceReference.model_validate(packet['evidence'][ref]) for ref in answer['evidence_refs']])
    conn = get_conn()
    try:
        conn.execute('BEGIN IMMEDIATE')
        bind_in_transaction(conn, binding, packet['config_hash'])
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {'status': 'bound', 'resolution_id': claim['resolution_id'], 'object_id': claim['object_id'], 'llm_calls': 0}


def _binding_proof(request, binding):
    from app.object_graph.manual import proof
    manual = proof(request, binding)
    if manual:
        return manual
    node, _ = node_context(request.domain_id, request.node_id)
    context = {key: node[key] for key in ('name', 'description', 'parent')}
    conn = get_conn()
    try:
        obj = object_row(conn.execute('SELECT * FROM standard_object_v2 WHERE object_id=?',
                                     (binding['object_id'],)).fetchone())
        rows = conn.execute("SELECT * FROM object_identity_resolution_v2 WHERE domain_id=? AND node_id=? "
            "AND object_id=? AND status='succeeded' ORDER BY finished_at DESC",
            (request.domain_id, request.node_id, binding['object_id'])).fetchall()
    finally:
        conn.close()
    if obj is None:
        return None
    for row in rows:
        try:
            packet, answer = json.loads(row['request_json']), IdentityAnswer.model_validate_json(row['answer_json'])
            if (packet['node'] != context or packet['proposal'] != request.proposal.model_dump()
                    or packet['research_profile'] != request.research_profile.model_dump()
                    or binding['research_profile'] != request.research_profile.model_dump()
                    or binding['reason'] != answer.reason
                    or binding['evidence'] != [EvidenceReference.model_validate(packet['evidence'][ref]).model_dump()
                                               for ref in answer.evidence_refs]):
                continue
            if answer.decision == 'new':
                original_hash = identity_fingerprint(ObjectDraft.model_validate(packet['proposal']))
            elif answer.decision == 'same':
                chosen = next(c for c in packet['candidates'] if c['ref'] == answer.candidate_ref)
                if chosen['object_id'] != binding['object_id']:
                    continue
                original_hash = chosen['identity_hash']
            else:
                continue
            if original_hash == obj['identity_hash']:
                return dict(row)
        except (KeyError, ValueError, TypeError, StopIteration):
            continue
    return None


def _renew_binding(request, binding, proof, config_hash):
    draft = BindingDraft(domain_id=request.domain_id, node_id=request.node_id, object_id=binding['object_id'],
        research_profile=request.research_profile, reason=binding['reason'], evidence=binding['evidence'])
    conn = get_conn()
    try:
        conn.execute('BEGIN IMMEDIATE')
        if node_context(request.domain_id, request.node_id)[1] != config_hash:
            raise ValueError('configuration_changed')
        # End the old version rather than changing the fingerprint of accepted history.
        ended = conn.execute('UPDATE domain_node_binding_v2 SET ended_at=? WHERE binding_id=? '
            'AND config_hash=? AND ended_at IS NULL',
            (datetime.now(timezone.utc).isoformat(), binding['binding_id'], binding['config_hash']))
        if ended.rowcount != 1:
            raise ValueError('active_binding_conflict')
        if _binding_proof(request, binding) is None:
            raise ValueError('active_binding_conflict')
        bind_in_transaction(conn, draft, config_hash)
        if node_context(request.domain_id, request.node_id)[1] != config_hash:
            raise ValueError('configuration_changed')
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {'status': 'bound', 'resolution_id': proof['resolution_id'], 'object_id': binding['object_id'],
            'llm_calls': 0, 'binding_refreshed': True}


def resolve_node(request: ResolutionRequest):
    existing = get_node_binding(request.domain_id, request.node_id)
    _, config_hash = node_context(request.domain_id, request.node_id)
    prior_hash = _hash([request.model_dump(), config_hash, get_prompt_contract(TASK).prompt_version])
    conn = get_conn()
    try:
        prior = conn.execute("SELECT * FROM object_identity_resolution_v2 WHERE input_hash=? AND status='succeeded' ORDER BY finished_at DESC LIMIT 1",
                             (prior_hash,)).fetchone()
        prior = dict(prior) if prior else None
    finally:
        conn.close()
    if existing['status'] == 'bound':
        if existing['binding']['research_profile'] != request.research_profile.model_dump():
            raise ValueError('active_binding_conflict')
        # A changed proposal is not an instruction to silently replace a view.
        # Semantic aliases previously accepted by this task have their own input
        # hash; manual bindings require the original registered identity.
        same_proof = (prior and prior['object_id'] == existing['object']['object_id']) or _binding_proof(request, existing['binding'])
        if not same_proof and identity_fingerprint(request.proposal) != existing['object']['identity_hash']:
            raise ValueError('active_binding_conflict')
        return {'status': 'bound', 'object_id': existing['object']['object_id'], 'llm_calls': 0,
                'resolution_id': None, 'already_bound': True}
    if existing['status'] == 'stale':
        proof = _binding_proof(request, existing['binding'])
        if proof is None:
            raise ValueError('active_binding_conflict')
        return _renew_binding(request, existing['binding'], proof, config_hash)
    if prior:
        return _reuse_success(request, prior)
    packet = prepare_resolution(request)
    claimed, claim = _claim(packet)
    if not claimed:
        cached = json.loads(claim['answer_json'])
        if claim['status'] == 'succeeded':
            # An explicit new initialization after unbinding may reuse the
            # accepted decision, but must actually recreate the view binding.
            return _reuse_success(request, claim)
        return {'status': 'bound' if claim['status'] == 'succeeded' else claim['status'],
                'resolution_id': claim['resolution_id'], 'object_id': claim['object_id'], 'llm_calls': 0,
                'reason': cached.get('reason')}
    calls, raw, run_id = 0, '', None
    try:
        answer = None
        for offset in range(2):
            calls += 1
            response = _run_model(packet, claim['attempt_count'] * 2 - 1 + offset)
            run_id = response.get('run_id')
            if response.get('status') != 'success':
                raise RuntimeError(str(response.get('error_category') or 'provider_failed'))
            if isinstance(run_id, bool) or not isinstance(run_id, int) or run_id <= 0:
                raise RuntimeError('model_run_missing')
            raw = response.get('content') or ''
            try:
                answer = _validate_answer(raw, packet)
                break
            except (ValidationError, json.JSONDecodeError, ValueError, TypeError):
                if offset:
                    raise RuntimeError('invalid_decision')
        if answer.decision == 'ambiguous':
            _finish(claim, status='ambiguous', answer=answer.model_dump(), raw=raw, run_id=run_id)
            return {'status': 'ambiguous', 'resolution_id': claim['resolution_id'], 'llm_calls': calls, 'reason': answer.reason}
        object_id = _admit(request, packet, claim, answer, raw, run_id)
        return {'status': 'bound', 'resolution_id': claim['resolution_id'], 'object_id': object_id, 'llm_calls': calls}
    except Exception as exc:
        # Do not expose provider exception messages or credentials in API errors.
        code = str(exc) if isinstance(exc, (ValueError, LookupError, RuntimeError)) else 'input_unavailable'
        allowed = {'configuration_changed', 'catalog_changed', 'identity_conflict', 'candidate_not_supplied',
                   'reference_not_supplied', 'new_conflicts_with_registered_identity', 'active_binding_conflict',
                   'invalid_decision', 'timeout', 'rate_limited', 'authentication_failed', 'no_eligible_slot',
                   'account_unavailable', 'model_run_missing', 'resolution_owner_lost'}
        error = code if code in allowed else 'resolution_failed'
        if error != 'resolution_owner_lost':
            _finish(claim, status='failed', error=error, raw=raw, run_id=run_id)
        return {'status': 'failed', 'resolution_id': claim['resolution_id'], 'llm_calls': calls, 'error': error}


def initialize_domain_objects(request: DomainResolutionRequest, *, expected_config_hash: str | None = None):
    nodes, fingerprint = domain_context(request.domain_id)
    if expected_config_hash is not None and fingerprint != expected_config_hash:
        raise ValueError('configuration_changed')
    valid_ids = {node['node_id'] for node in nodes}
    if any(node.node_id not in valid_ids for node in request.nodes):
        raise ValueError('research_node_not_found')
    results, stopped = [], False
    for node in request.nodes:
        if stopped:
            results.append({'node_id': node.node_id, 'status': 'pending', 'llm_calls': 0, 'reason': 'provider_not_ready'})
            continue
        if domain_context(request.domain_id)[1] != fingerprint:
            results.append({'node_id': node.node_id, 'status': 'pending', 'llm_calls': 0, 'reason': 'configuration_changed'})
            stopped = True
            continue
        try:
            result = resolve_node(ResolutionRequest(domain_id=request.domain_id, **node.model_dump()))
        except ValueError as exc:
            result = {'status': 'failed', 'error': str(exc), 'llm_calls': 0}
        results.append({'node_id': node.node_id, **result})
        stopped = result.get('error') in {'authentication_failed', 'account_unavailable', 'no_eligible_slot', 'rate_limited'}
    readiness = get_domain_binding_status(request.domain_id)
    return {'status': 'ready' if readiness['status'] == 'ready' else 'partial',
            'domain_id': request.domain_id, 'results': results, 'identity_readiness': readiness,
            'llm_calls': sum(item['llm_calls'] for item in results)}
