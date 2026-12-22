"""Incremental pair proposals with durable extraction reuse and claim admission."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4
import numpy as np

from pydantic import Field

from app.db.connection import get_conn
from app.llm.prompts import get_prompt_contract
from app.llm.runtime import load_shared_router
from app.news_policy.screening_store import _transaction
from app.object_graph.models import StrictModel
from app.object_graph.network import NetworkEdge, validate_edge
from app.object_graph.profiles import digest, now
from app.object_graph.repository import json_value
from app.object_graph.views import active_sources


CONTRACT = 'object_relation_proposal_v1'
MAX_PAIRS_PER_BATCH = 16
MAX_RELATION_WORKERS = 16
VALIDATION_ERRORS = {'relation_pair_not_allowed', 'relation_terminal_mismatch',
    'network_edge_reference_invalid', 'network_edge_two_endpoint_support_required', 'network_vertical_kind_mismatch'}


class RelationProposal(StrictModel):
    source: NetworkEdge.model_fields['source'].rebuild_annotation()
    target: NetworkEdge.model_fields['target'].rebuild_annotation()
    kind: NetworkEdge.model_fields['kind'].rebuild_annotation()
    mechanism: NetworkEdge.model_fields['mechanism'].rebuild_annotation()
    condition: NetworkEdge.model_fields['condition'].rebuild_annotation()
    evidence_refs: NetworkEdge.model_fields['evidence_refs'].rebuild_annotation() = Field(min_length=1)


class RelationExtraction(StrictModel):
    edges: list[RelationProposal] = Field(max_length=2000)
    note: str = Field(max_length=8000)


def _run_model(packet):
    from app.llm.slot_health import record_task_result_slot_status

    route = get_prompt_contract(CONTRACT)
    if len(json_value(packet)) > route.max_text_chars:
        raise ValueError('relation_material_budget_exceeded')
    Task, build_router, _ = load_shared_router()
    result = build_router().run_task(Task(task_type=route.task_type,
        messages=[{'role': 'system', 'content': route.system_prompt}, {'role': 'user', 'content': json_value(packet)}],
        temperature=route.model['temperature'], max_tokens=route.model['max_tokens'],
        prompt_version=route.prompt_version, schema_version=route.schema_version,
        metadata={'surface': 'object_relation_build', 'response_format': {'type': 'json_object'}}))
    record_task_result_slot_status(result, default_provider='deepseek')
    return result


def _key(packet):
    route = get_prompt_contract(CONTRACT)
    return digest([route.prompt_version, route.schema_version, route.system_prompt, packet])


def _reserve(packet):
    key, owner = _key(packet), uuid4().hex
    conn = get_conn()
    try:
        with _transaction(conn):
            row = conn.execute('SELECT * FROM object_relation_build_v2 WHERE input_hash=?', (key,)).fetchone()
            if row and row['answer_json'] is not None:
                return key, None, dict(row)
            if row and row['status'] == 'running' and datetime.fromisoformat(row['claimed_at']) > datetime.now(timezone.utc) - timedelta(minutes=30):
                return key, None, dict(row)
            conn.execute("INSERT INTO object_relation_build_v2(input_hash,request_json,owner,claimed_at,status) "
                         "VALUES (?,?,?,?,'running') ON CONFLICT(input_hash) DO UPDATE SET "
                         "owner=excluded.owner,claimed_at=excluded.claimed_at,status='running',error=''",
                         (key, json_value(packet), owner, now()))
            return key, owner, None
    finally:
        conn.close()


def _save(key, owner, packet, *, answer=None, raw='', run_id=None, error=''):
    conn = get_conn()
    try:
        with _transaction(conn):
            cursor = conn.execute('UPDATE object_relation_build_v2 SET answer_json=?,raw_answer=?,task_run_id=?,status=?,error=? '
                "WHERE input_hash=? AND owner=? AND status='running'",
                (json_value(answer.model_dump()) if answer is not None else None, raw, run_id,
                 'failed' if error else 'succeeded', error, key, owner))
            if cursor.rowcount != 1:
                raise ValueError('relation_build_owner_lost')
            if answer is not None:
                for pair in packet['allowed_pairs']:
                    request = _pair_packet(pair, packet['fingerprints'])
                    edges = [edge for edge in answer.edges if sorted((edge.source, edge.target)) == pair]
                    value = RelationExtraction(edges=edges, note=answer.note)
                    conn.execute('INSERT INTO object_relation_build_v2 '
                        '(input_hash,request_json,answer_json,task_run_id,owner,claimed_at,status) '
                        "VALUES (?,?,?,?,?,?,'succeeded') ON CONFLICT(input_hash) DO NOTHING",
                        (_key(request), json_value(request), json_value(value.model_dump()), run_id, owner, now()))
    finally:
        conn.close()


def _extract(packet):
    key, owner, saved = _reserve(packet)
    if owner is None:
        if saved['answer_json'] is not None:
            return RelationExtraction.model_validate_json(saved['answer_json']), 0, None
        return None, 0, 'relation_build_running'
    calls, raw, run_id, validation_error = 0, '', None, None
    try:
        for attempt in range(2):
            calls += 1
            outward = {**packet, 'request_id': f'{owner}:{attempt}'}
            if validation_error is not None:
                outward['validation_error'] = validation_error
            response = _run_model(outward)
            if response.get('status') != 'success':
                raise RuntimeError(response.get('error_category') or 'relation_provider_failed')
            run_id = response.get('run_id')
            if type(run_id) is not int or run_id <= 0:
                raise ValueError('relation_model_run_missing')
            raw = response.get('content') or ''
            try:
                answer = _bind_terminal_routes(RelationExtraction.model_validate_json(raw), packet)
                _admit(answer, packet)
                break
            except ValueError as exc:
                code = str(exc) if str(exc) in VALIDATION_ERRORS else 'relation_extraction_invalid'
                if attempt:
                    raise ValueError(code) from exc
                validation_error = {'code': code, 'expected_output_schema': get_prompt_contract(CONTRACT).output_schema,
                    'instruction': 'Return one complete corrected answer under the unchanged contract. Use only '
                    'allowed_supporting_evidence_refs for BOTH endpoints; obey allowed pairs, kinds and terminal '
                    'directions. Do not invent or remove supplied material, force a relation, or weaken admission.'}
        _save(key, owner, packet, answer=answer, raw=raw, run_id=run_id)
        return answer, calls, None
    except Exception as exc:
        code = str(exc) if str(exc) in VALIDATION_ERRORS | {
            'relation_build_owner_lost', 'relation_extraction_invalid', 'relation_material_budget_exceeded',
            'relation_model_run_missing', 'authentication_failed', 'rate_limited', 'no_eligible_slot',
            'account_unavailable', 'timeout'} else 'relation_provider_failed'
        if code != 'relation_build_owner_lost':
            _save(key, owner, packet, raw=raw, run_id=run_id, error=code)
        return None, calls, code


def _bind_terminal_routes(answer, packet):
    terminals = {node['id']: node['terminal'] for node in packet['nodes']}
    # The company kind routes an otherwise justified business edge to its terminal.
    return answer.model_copy(update={'edges': [
        edge.model_copy(update={'kind': 'company'})
        if edge.kind == 'horizontal' and terminals.get(edge.source) is False
        and terminals.get(edge.target) is True else edge
        for edge in answer.edges
    ]})


def _admit(answer, packet):
    allowed = {tuple(pair) for pair in packet['allowed_pairs']}
    terminals = {node['id']: node['terminal'] for node in packet['nodes']}
    for proposal in answer.edges:
        edge = proposal.model_dump()
        if tuple(sorted((edge['source'], edge['target']))) not in allowed:
            raise ValueError('relation_pair_not_allowed')
        validate_edge(edge, packet['profiles'])
        if terminals[edge['source']] or (edge['kind'] == 'company') != terminals[edge['target']]:
            raise ValueError('relation_terminal_mismatch')


def _pair_packet(pair, fingerprints):
    return {'pair': list(pair), 'fingerprints': {oid: fingerprints[oid] for oid in pair}}


def _accepted(fingerprints):
    conn = get_conn()
    try:
        rows = conn.execute("SELECT * FROM object_relation_build_v2 WHERE status='succeeded' "
                            "AND json_type(request_json,'$.pair')='array'").fetchall()
    finally:
        conn.close()
    accepted = {}
    for row in rows:
        packet = json.loads(row['request_json'])
        pair = tuple(packet['pair'])
        if any(fingerprints.get(oid) != packet['fingerprints'][oid] for oid in pair):
            continue
        if row['input_hash'] != _key(packet):
            raise ValueError('relation_cache_changed')
        accepted[pair] = RelationExtraction.model_validate_json(row['answer_json'])
    return accepted


def _supporting_refs(profile):
    return [claim['claim_id'] for claim in profile['claims']
            if claim['stance'] == 'affirmed' and claim['aspect'] not in {'boundary', 'unknown'}
            and active_sources(profile, claim)]


def _packet(pairs, profiles, terminals, fingerprints):
    ids = sorted({oid for pair in pairs for oid in pair})
    return {'profiles': {oid: profiles[oid] for oid in ids}, 'allowed_pairs': [list(pair) for pair in pairs],
            'nodes': [{'id': oid, 'terminal': terminals[oid]} for oid in ids],
            'fingerprints': {oid: fingerprints[oid] for oid in ids},
            'allowed_supporting_evidence_refs': {oid: _supporting_refs(profiles[oid]) for oid in ids}}


def _normalize_vector_matrix(raw_vecs):
    if raw_vecs is None:
        return None
    arr = np.asarray(raw_vecs, dtype=np.float32)
    if arr.size == 0:
        return None
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    if arr.ndim != 2 or arr.shape[1] == 0:
        return None
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    valid = (norms[:, 0] > 1e-8) & np.isfinite(norms[:, 0])
    if not np.any(valid):
        return None
    arr = arr[valid] / norms[valid]
    return arr


def propose_relations(
    profiles,
    nodes,
    *,
    domain_members=None,
    object_vectors=None,
    cross_domain_min_cosine=0.50,
    max_workers=MAX_RELATION_WORKERS,
):
    terminals = {node['id']: node['terminal'] for node in nodes}
    profiles = {oid: {key: value[key] for key in ('identity', 'claims', 'source_status')}
                for oid, value in sorted(profiles.items())}
    fingerprints = {oid: digest([profile, terminals[oid]]) for oid, profile in profiles.items()}
    accepted = _accepted(fingerprints)
    edges, diagnostics, calls = {}, [], 0
    pruning_enabled = domain_members is not None or object_vectors is not None
    normalized_members = {
        str(oid): {str(d) for d in (domains or ()) if str(d).strip()}
        for oid, domains in (domain_members or {}).items()
    }
    normalized_vectors = {
        str(oid): mat
        for oid, raw_v in (object_vectors or {}).items()
        if (mat := _normalize_vector_matrix(raw_v)) is not None
    }
    pruning_stats = {
        'same_domain_kept': 0,
        'cross_domain_kept': 0,
        'cross_domain_pruned': 0,
        'missing_vector_kept': 0,
        'threshold': float(cross_domain_min_cosine),
    }

    def collect(answer):
        for proposal in answer.edges:
            edge = proposal.model_dump()
            edge['evidence_refs'] = sorted(edge['evidence_refs'], key=json_value)
            edge['id'] = 'edge_' + digest(edge)
            edges[edge['id']] = edge

    for pair, answer in accepted.items():
        _admit(answer, _packet([pair], profiles, terminals, fingerprints))
        collect(answer)
    eligible = [oid for oid, profile in profiles.items() if _supporting_refs(profile)]
    limit = get_prompt_contract(CONTRACT).max_text_chars
    pending, pending_ids = [], set()
    base_size = len(json_value(_packet([], profiles, terminals, fingerprints))) + 128
    pending_size = base_size

    def added_size(pair):
        size = len(json_value(list(pair))) + bool(pending)
        count = len(pending_ids)
        for oid in pair:
            if oid not in pending_ids:
                size += (2 * len(json_value(oid)) + 2 + len(json_value(profiles[oid]))
                         + len(json_value(fingerprints[oid]))
                         + len(json_value({'id': oid, 'terminal': terminals[oid]})) + (3 if count else 0))
                size += len(json_value(oid)) + 1 + len(json_value(_supporting_refs(profiles[oid]))) + bool(count)
                count += 1
        return size

    batches = []

    def queue_batch():
        nonlocal pending, pending_ids, pending_size
        if not pending:
            return
        batches.append(_packet(pending, profiles, terminals, fingerprints))
        pending, pending_ids, pending_size = [], set(), base_size

    for i, left in enumerate(eligible):
        for right in eligible[i + 1:]:
            pair = (left, right)
            if pair in accepted or (terminals[left] and terminals[right]):
                continue
            if pruning_enabled:
                left_domains = normalized_members.get(left, set())
                right_domains = normalized_members.get(right, set())
                if left_domains & right_domains:
                    pruning_stats['same_domain_kept'] += 1
                else:
                    v_left = normalized_vectors.get(left)
                    v_right = normalized_vectors.get(right)
                    if v_left is None or v_right is None:
                        pruning_stats['missing_vector_kept'] += 1
                    else:
                        max_cos = float((v_left @ v_right.T).max())
                        if max_cos < float(cross_domain_min_cosine):
                            pruning_stats['cross_domain_pruned'] += 1
                            continue
                        pruning_stats['cross_domain_kept'] += 1
            size = added_size(pair)
            if len(pending) >= MAX_PAIRS_PER_BATCH or pending_size + size > limit:
                queue_batch()
                size = added_size(pair)
                if pending_size + size > limit:
                    diagnostics.append({'stage': 'relations', 'code': 'relation_material_budget_exceeded', 'objects': list(pair)})
                    continue
            pending.append(pair)
            pending_ids.update(pair)
            pending_size += size
    queue_batch()

    worker_count = max(1, min(int(max_workers or 1), len(batches))) if batches else 1
    if worker_count <= 1:
        for packet in batches:
            answer, count, error = _extract(packet)
            calls += count
            if error:
                diagnostics.append({'stage': 'relations', 'code': error})
            else:
                _admit(answer, packet)
                collect(answer)
    else:
        with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix='obj-rel') as pool:
            futures = {pool.submit(_extract, packet): packet for packet in batches}
            for fut in as_completed(futures):
                packet = futures[fut]
                answer, count, error = fut.result()
                calls += count
                if error:
                    diagnostics.append({'stage': 'relations', 'code': error})
                else:
                    _admit(answer, packet)
                    collect(answer)
    return {
        'status': 'partial' if diagnostics else 'passed',
        'edges': sorted(edges.values(), key=lambda e: e['id']),
        'llm_calls': calls,
        'diagnostics': diagnostics,
        'pruning_stats': pruning_stats,
    }
