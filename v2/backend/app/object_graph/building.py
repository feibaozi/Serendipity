"""Extract once from given config materials, then resume profile/index work."""

from datetime import datetime, timedelta, timezone
import json
import re
from typing import Literal
from uuid import uuid4

from pydantic import Field, ValidationError

from app.db.connection import get_conn, init_db
from app.llm.prompts import get_prompt_contract
from app.llm.runtime import load_shared_router
from app.object_graph.models import Key, StrictModel, Text
from app.object_graph.profiles import ClaimAspect, ClaimDraft, ProfileUpdate, digest, get_profile, now, update_profile
from app.object_graph.repository import json_value
from app.object_graph.service import domain_context, get_node_binding, is_structural_group, node_context
from app.object_graph.views import has_business_claims, index_profile, profile_coverage


TASK = 'object_profile_extract_v1'
PREDICATES = {'business': 'business_activity', 'product': 'product_scope', 'use_case': 'application',
              'upstream': 'input_dependency', 'downstream': 'customer_group', 'demand_driver': 'demand_driver',
              'cost_driver': 'cost_driver', 'boundary': 'applicability_limit', 'unknown': 'information_gap'}


class ExtractedClaim(StrictModel):
    aspect: ClaimAspect
    value: Text
    scope: Text
    conditions: list[Text] = Field(max_length=100)
    stance: Literal['affirmed', 'denied', 'unknown']
    evidence_refs: list[Key] = Field(min_length=1, max_length=100)


class Extraction(StrictModel):
    claims: list[ExtractedClaim] = Field(max_length=2000)
    note: str = Field(max_length=8000)


def _prepare(domain_id, node_id, expected_hash):
    node, config_hash = node_context(domain_id, node_id)
    if expected_hash is not None and config_hash != expected_hash:
        raise ValueError('configuration_changed')
    state = get_node_binding(domain_id, node_id)
    if state['status'] != 'bound':
        raise ValueError('profile_identity_not_ready')
    raw = node['raw_node']
    identity = raw.get('object_identity') or {}
    materials = [(node['description'], f'config/chains/{domain_id}.json#{node_id}/description')]
    proposal = identity.get('proposal') or {}
    if proposal.get('definition'):
        materials.append((proposal['definition'], f'config/chains/{domain_id}.json#{node_id}/object_identity/proposal/definition'))
    for i, text in enumerate(identity.get('profile_materials') or []):
        if not isinstance(text, str):
            raise ValueError('invalid_profile_material')
        materials.append((text, f'config/chains/{domain_id}.json#{node_id}/object_identity/profile_materials/{i}'))
    segments = {}
    for text, ref in materials:
        for part in re.split(r'(?<=[。！？!?；;\n])', text):
            if part.strip():
                segments[f'S{len(segments) + 1}'] = {'text': part.strip(), 'source_ref': ref, 'source_kind': 'domain_config'}
    if not segments:
        raise ValueError('profile_materials_missing')
    obj = state['object']
    packet = {'identity': {k: obj[k] for k in ('object_id', 'kind', 'name', 'definition', 'identity')},
              'segments': segments, 'observed_at': now()}
    contract = get_prompt_contract(TASK)
    if len(json_value(packet)) > contract.max_text_chars:
        raise ValueError('profile_material_budget_exceeded_no_truncation')
    content = {k: packet[k] for k in ('identity', 'segments')}
    input_hash = digest([content, contract.prompt_version, contract.schema_version])
    return packet, input_hash, config_hash, state['binding']['binding_id']


def _claim(packet, input_hash):
    init_db()
    conn = get_conn()
    owner, stamp = uuid4().hex, now()
    try:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('SELECT * FROM object_profile_build_v2 WHERE object_id=? AND input_hash=?',
                           (packet['identity']['object_id'], input_hash)).fetchone()
        if row and row['status'] == 'running' and datetime.fromisoformat(row['claimed_at']) > datetime.now(timezone.utc) - timedelta(minutes=30):
            conn.commit()
            return None, dict(row)
        if row:
            build_id = row['build_id']
            conn.execute("UPDATE object_profile_build_v2 SET status='running',owner=?,claimed_at=?,finished_at=NULL,error='' WHERE build_id=?",
                         (owner, stamp, build_id))
        else:
            build_id = 'profile_build_' + uuid4().hex
            conn.execute('INSERT INTO object_profile_build_v2 (build_id,object_id,input_hash,request_json,owner,claimed_at,status) '
                         "VALUES (?,?,?,?,?,?,'running')", (build_id, packet['identity']['object_id'], input_hash, json_value(packet), owner, stamp))
        saved = dict(conn.execute('SELECT * FROM object_profile_build_v2 WHERE build_id=?', (build_id,)).fetchone())
        conn.commit()
        return owner, saved
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _save(build_id, owner, **fields):
    conn = get_conn()
    try:
        assignments = ','.join(key + '=?' for key in fields)
        updated = conn.execute(f'UPDATE object_profile_build_v2 SET {assignments} WHERE build_id=? AND owner=? AND status=\'running\'',
                               [*fields.values(), build_id, owner])
        if updated.rowcount != 1:
            raise ValueError('profile_build_owner_lost')
        conn.commit()
    finally:
        conn.close()


def _run_model(packet):
    from app.llm.slot_health import record_task_result_slot_status

    contract = get_prompt_contract(TASK)
    Task, build_router, _ = load_shared_router()
    result = build_router().run_task(Task(task_type=TASK,
        messages=[{'role': 'system', 'content': contract.system_prompt},
                  {'role': 'user', 'content': json_value({k: packet[k] for k in ('identity', 'segments', 'request_id')})}],
        temperature=contract.model['temperature'], max_tokens=contract.model['max_tokens'],
        prompt_version=contract.prompt_version, schema_version=contract.schema_version,
        metadata={'surface': 'object_profile_build', 'response_format': {'type': 'json_object'}}))
    record_task_result_slot_status(result, default_provider='deepseek')
    return result


def _parse(raw, packet):
    def unique(pairs):
        data = {}
        for key, value in pairs:
            if key in data:
                raise ValueError('duplicate_json_key')
            data[key] = value
        return data
    fenced = re.fullmatch(r'\s*```(?:json)?[ \t]*\r?\n(.*?)\r?\n```\s*', raw, re.DOTALL | re.IGNORECASE)
    answer = Extraction.model_validate(json.loads(fenced.group(1) if fenced else raw, object_pairs_hook=unique))
    for claim in answer.claims:
        if set(claim.evidence_refs) - set(packet['segments']):
            raise LookupError('profile_reference_not_supplied')
        if len(set(claim.evidence_refs)) != len(claim.evidence_refs):
            raise ValueError('duplicate_profile_reference')
        if claim.aspect == 'unknown' and claim.stance != 'unknown':
            raise ValueError('unknown_aspect_requires_unknown_stance')
    return answer


def _current(domain_id, node_id, config_hash, binding_id):
    if node_context(domain_id, node_id)[1] != config_hash:
        raise ValueError('configuration_changed')
    state = get_node_binding(domain_id, node_id)
    if state['status'] != 'bound' or state['binding']['binding_id'] != binding_id:
        raise ValueError('profile_origin_changed')


def _drafts(answer, packet):
    drafts = []
    for extracted in answer.claims:
        sources = [{'source_kind': packet['segments'][ref]['source_kind'],
                    'source_ref': packet['segments'][ref]['source_ref'],
                    'statement': packet['segments'][ref]['text'], 'observed_at': packet['observed_at']}
                   for ref in extracted.evidence_refs]
        drafts.append(ClaimDraft(**extracted.model_dump(exclude={'evidence_refs'}),
                                 predicate=PREDICATES[extracted.aspect], sources=sources))
    return drafts


def _previous_materials(object_id, exclude_build_id):
    conn = get_conn()
    try:
        rows = conn.execute('SELECT * FROM object_profile_build_v2 WHERE object_id=? AND build_id!=? AND answer_json!=\'{}\'',
                            (object_id, exclude_build_id)).fetchall()
    finally:
        conn.close()
    known, pending = set(), []
    for row in rows:
        packet = json.loads(row['request_json'])
        known.update(digest(segment) for segment in packet['segments'].values())
        if row['profile_version'] is None and row['status'] != 'running':
            pending.extend(_drafts(Extraction.model_validate(json.loads(row['answer_json'])), packet))
    return known, pending


def build_node_profile(domain_id, node_id, *, expected_config_hash=None):
    packet, input_hash, config_hash, binding_id = _prepare(domain_id, node_id, expected_config_hash)
    return build_prepared_profile(packet, input_hash,
        check_current=lambda: _current(domain_id, node_id, config_hash, binding_id),
        domain_id=domain_id, node_id=node_id)


def build_prepared_profile(packet, input_hash, *, check_current, domain_id=None, node_id=None):
    """One extraction lifecycle for bound nodes and strictly identified stocks."""
    owner, row = _claim(packet, input_hash)
    if owner is None:
        return {'status': 'partial', 'node_id': node_id, 'build_id': row['build_id'], 'reason': 'profile_build_running', 'llm_calls': 0}
    # Reuse the original observation time and accepted extraction, not today's.
    source_packet = json.loads(row['request_json'])
    calls, raw, run_id = 0, '', None
    try:
        known, pending = _previous_materials(packet['identity']['object_id'], row['build_id'])
        if row['answer_json'] != '{}':
            answer = Extraction.model_validate(json.loads(row['answer_json']))
        else:
            outward = {**source_packet, 'segments': {key: segment for key, segment in source_packet['segments'].items()
                                                    if digest(segment) not in known}}
            if not outward['segments']:
                answer = Extraction(claims=[], note='Given materials already have frozen extractions; no new model interpretation.')
            else:
                for attempt in range(2):
                    calls += 1
                    response = _run_model({**outward, 'request_id': f'{owner}:{attempt + 1}'})
                    if response.get('status') != 'success':
                        raise RuntimeError(str(response.get('error_category') or 'profile_provider_failed'))
                    run_id = response.get('run_id')
                    if isinstance(run_id, bool) or not isinstance(run_id, int) or run_id <= 0:
                        raise RuntimeError('profile_model_run_missing')
                    raw = response.get('content') or ''
                    try:
                        answer = _parse(raw, outward)
                        break
                    except (ValidationError, ValueError, TypeError):
                        if attempt:
                            raise ValueError('profile_extraction_invalid')
            _save(row['build_id'], owner, answer_json=json_value(answer.model_dump()), raw_answer=raw, task_run_id=run_id)
        check_current()
        obj_id = packet['identity']['object_id']
        previous = get_profile(obj_id)
        if previous and any(previous['content']['identity'][key] != value for key, value in packet['identity'].items()):
            raise ValueError('profile_identity_changed')
        claims = [*pending, *_drafts(answer, source_packet)]
        known_business = previous and has_business_claims(previous['content'])
        new_business = any(claim.stance == 'affirmed' and claim.aspect not in {'boundary', 'unknown'} for claim in claims)
        if not known_business and not new_business:
            raise ValueError('profile_business_materials_insufficient')
        if row['profile_version'] is not None:
            if previous is None or previous['version'] < row['profile_version']:
                raise ValueError('profile_version_conflict')
            # Refresh identity and the current research binding without replaying claims.
            profile = update_profile(obj_id, ProfileUpdate(expected_version=previous['version'],
                                     domain_id=domain_id, node_id=node_id),
                                     build_claim=(row['build_id'], owner))['profile']
        else:
            profile = update_profile(obj_id, ProfileUpdate(expected_version=previous['version'] if previous else 0,
                                     domain_id=domain_id, node_id=node_id, claims=claims),
                                     build_claim=(row['build_id'], owner))['profile']
        indexed = index_profile(obj_id, version=profile['version'])
        check_current()
        _save(row['build_id'], owner, status='succeeded', finished_at=now())
        from app.object_graph.cards import ensure_card
        card = ensure_card(obj_id)
        if card['status'] != 'passed':
            return {'status': 'partial', 'node_id': node_id, 'object_id': obj_id,
                    'build_id': row['build_id'], 'profile_version': profile['version'],
                    'llm_calls': calls + card['llm_calls'], 'error': 'navigation_card_not_ready', 'card': card}
        return {'status': 'passed', 'node_id': node_id, 'object_id': obj_id, 'build_id': row['build_id'],
                'profile_version': profile['version'], 'llm_calls': calls + card['llm_calls'], 'claims': len(claims), 'card': card,
                'encoded': indexed['encoded'], 'coverage': profile_coverage(profile['content']),
                'note': answer.note, 'source_verification': 'provided_materials_only'}
    except Exception as exc:
        allowed = {'configuration_changed', 'profile_origin_changed', 'profile_version_conflict',
                   'profile_reference_not_supplied', 'profile_extraction_invalid', 'profile_model_run_missing',
                   'authentication_failed', 'no_eligible_slot', 'rate_limited', 'account_unavailable', 'timeout',
                   'profile_business_materials_insufficient'}
        code = str(exc) if str(exc) in allowed else 'profile_build_failed'
        if str(exc) != 'profile_build_owner_lost':
            extra = {'raw_answer': raw, 'task_run_id': run_id} if row['answer_json'] == '{}' and raw else {}
            _save(row['build_id'], owner, status='failed', finished_at=now(), error=code, **extra)
        return {'status': 'partial', 'node_id': node_id, 'build_id': row['build_id'], 'llm_calls': calls, 'error': code}


def build_domain_profiles(domain_id, *, expected_config_hash=None, max_workers: int = 16):
    from concurrent.futures import ThreadPoolExecutor

    nodes, config_hash = domain_context(domain_id)
    if expected_config_hash is not None and expected_config_hash != config_hash:
        raise ValueError('configuration_changed')

    def _build_one(node):
        identity = node['raw_node'].get('object_identity')
        if is_structural_group(identity):
            return {'node_id': node['node_id'], 'status': 'passed', 'skipped': True,
                    'reason': 'explicit_structural_null', 'llm_calls': 0}
        try:
            result = build_node_profile(domain_id, node['node_id'], expected_config_hash=config_hash)
        except (ValueError, FileNotFoundError) as exc:
            result = {'status': 'partial', 'llm_calls': 0, 'error': str(exc)}
        return {'node_id': node['node_id'], **result}

    worker_count = max(1, min(int(max_workers or 1), len(nodes))) if nodes else 1
    if worker_count <= 1:
        results = [_build_one(node) for node in nodes]
    else:
        with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix='obj-prof') as pool:
            results = list(pool.map(_build_one, nodes))
    return {'domain_id': domain_id, 'status': 'passed' if results and all(r['status'] == 'passed' for r in results) else 'partial',
            'results': results, 'llm_calls': sum(r['llm_calls'] for r in results)}
