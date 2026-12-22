"""Explicit user identity decisions; no identity model is called here."""
import json
from typing import Literal
from pydantic import model_validator

from app.db.connection import get_conn
from app.object_graph.creation import NodeIdentityInput
from app.object_graph.models import Key, StrictModel, BindingDraft
from app.object_graph.profiles import digest, now
from app.object_graph.repository import object_row, binding_row, create_object_in_transaction, json_value
from app.object_graph.identity import identity_fingerprint, normalize_identity
from app.object_graph.service import node_context, domain_context, get_domain_binding_status, bind_in_transaction


class Decision(StrictModel):
    domain_id: Key
    node_id: Key
    config_hash: Key
    expected_binding_id: Key | None
    action: Literal['reuse', 'new', 'structural_group']
    object_id: Key | None
    confirm: bool

    @model_validator(mode='after')
    def selected(self):
        if not self.confirm:
            raise ValueError('explicit_confirmation_required')
        if (self.action == 'reuse') != (self.object_id is not None):
            raise ValueError('only_reuse_requires_object_id')
        return self


def saved_request(domain_id, node_id):
    from app.object_graph.resolution import ResolutionRequest
    node, fingerprint = node_context(domain_id, node_id)
    value = NodeIdentityInput.model_validate(node['raw_node']['object_identity'])
    if value.role != 'object' or value.proposal is None:
        raise ValueError('object_definition_required')
    if node['description'] != value.proposal.definition:
        raise ValueError('node_definition_conflict')
    proposal = value.proposal.object_draft([{'source_kind':'domain_config',
        'source_ref':f'config/chains/{domain_id}.json#{node_id}', 'statement':value.proposal.definition}])
    return ResolutionRequest(domain_id=domain_id, node_id=node_id, proposal=proposal,
                             research_profile=value.research_profile), fingerprint


def proof(request, binding):
    _, fingerprint = node_context(request.domain_id, request.node_id)
    expected = digest([request.model_dump(), fingerprint, binding['object_id']])
    for evidence in binding['evidence']:
        if evidence['source_kind'] != 'user_confirmation':
            continue
        try:
            body = json.loads(evidence['statement'])
        except ValueError:
            continue
        if isinstance(body, dict) and body.get('manual_identity_decision') == expected:
            return {'resolution_id': None, 'manual': True}
    return None


def review(domain_id):
    state = get_domain_binding_status(domain_id)
    _, fingerprint = domain_context(domain_id)
    conn = get_conn()
    try:
        items = []
        for node in state['nodes']:
            if node['status'] in {'bound', 'structural_null'}:
                continue
            raw, _ = node_context(domain_id, node['node_id'])
            identity = NodeIdentityInput.model_validate(raw['raw_node']['object_identity'])
            binding = conn.execute('SELECT binding_id FROM domain_node_binding_v2 '
                'WHERE domain_id=? AND node_id=? AND ended_at IS NULL', (domain_id,node['node_id'])).fetchone()
            candidates = [] if identity.proposal is None else [
                {k: obj[k] for k in ('object_id','name','definition','identity')}
                for row in conn.execute('SELECT * FROM standard_object_v2 WHERE kind=? ORDER BY name,object_id',
                                        (identity.proposal.kind,)) for obj in [object_row(row)]]
            items.append({**node, 'definition': identity.proposal.definition if identity.proposal else '',
                'reason': identity.unresolved_reason, 'candidates':candidates,
                'can_decide':identity.proposal is not None,
                'expected_binding_id':binding['binding_id'] if binding else None})
        return {'domain_id':domain_id,'config_hash':fingerprint,'items':items}
    finally:
        conn.close()


def _convert_node_to_structural_group(domain_id: str, node_id: str, expected_config_hash: str) -> dict:
    from app.db.connection import get_project_root

    node, fingerprint = node_context(domain_id, node_id)
    if fingerprint != expected_config_hash:
        raise ValueError('configuration_changed')
    raw_ident = node['raw_node'].get('object_identity')
    if not isinstance(raw_ident, dict) or raw_ident.get('proposal') is not None:
        raise ValueError('structural_group_conversion_requires_null_proposal')
    chain_path = get_project_root() / 'config' / 'chains' / f'{domain_id}.json'
    if not chain_path.exists():
        raise FileNotFoundError(f'chain_config_not_found:{domain_id}')
    chain_data = json.loads(chain_path.read_text(encoding='utf-8'))
    updated = False
    for layer in chain_data.get('layers') or []:
        if not isinstance(layer, dict):
            continue
        for item in layer.get('nodes') or []:
            if isinstance(item, dict) and str(item.get('id') or '') == node_id:
                ident = item.get('object_identity')
                if isinstance(ident, dict):
                    ident['role'] = 'structural_group'
                    updated = True
                    break
        if updated:
            break
    if not updated:
        raise ValueError(f'node_not_found_in_chain:{node_id}')
    chain_path.write_text(json.dumps(chain_data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    _, new_fingerprint = domain_context(domain_id)
    return {
        'created': True,
        'converted_to_structural_group': True,
        'node_id': node_id,
        'config_hash': new_fingerprint,
        'llm_calls': 0,
    }


def decide(payload: Decision):
    if payload.action == 'structural_group':
        return _convert_node_to_structural_group(payload.domain_id, payload.node_id, payload.config_hash)
    request, fingerprint = saved_request(payload.domain_id, payload.node_id)
    if fingerprint != payload.config_hash:
        raise ValueError('configuration_changed')
    conn = get_conn()
    try:
        conn.execute('BEGIN IMMEDIATE')
        current = conn.execute('SELECT * FROM domain_node_binding_v2 '
            'WHERE domain_id=? AND node_id=? AND ended_at IS NULL', (payload.domain_id,payload.node_id)).fetchone()
        current_id = current['binding_id'] if current else None
        if current_id != payload.expected_binding_id:
            if current and ((payload.action=='reuse' and current['object_id']==payload.object_id)
                            or (payload.action=='new' and conn.execute(
                                'SELECT identity_hash FROM standard_object_v2 WHERE object_id=?',
                                (current['object_id'],)).fetchone()['identity_hash']==identity_fingerprint(request.proposal))):
                bound = binding_row(current)
                if proof(request,bound):
                    conn.rollback()
                    return {'binding':bound,'created':False,'llm_calls':0}
            raise ValueError('binding_changed')
        if payload.action == 'reuse':
            obj = object_row(conn.execute('SELECT * FROM standard_object_v2 WHERE object_id=?',(payload.object_id,)).fetchone())
            if obj is None or obj['kind'] != request.proposal.kind:
                raise ValueError('candidate_kind_mismatch')
            if obj['kind'] not in {'industry_segment','product_technology'} and obj['identity'] != normalize_identity(request.proposal):
                raise ValueError('registered_identity_conflict')
        else:
            existing = conn.execute('SELECT 1 FROM standard_object_v2 WHERE identity_hash=?',
                                    (identity_fingerprint(request.proposal),)).fetchone()
            if existing:
                raise ValueError('object_already_registered_choose_reuse')
            obj = create_object_in_transaction(conn,request.proposal)['object']
        if current and current['config_hash']==fingerprint:
            raise ValueError('current_binding_already_decided')
        if current:
            conn.execute('UPDATE domain_node_binding_v2 SET ended_at=? WHERE binding_id=?',(now(),current_id))
        evidence = [*request.proposal.evidence, {'source_kind':'user_confirmation',
            'source_ref':f'config/chains/{payload.domain_id}.json#{payload.node_id}',
            'statement':json_value({'manual_identity_decision':digest([request.model_dump(),fingerprint,obj['object_id']]),
                                    'action':payload.action})}]
        result = bind_in_transaction(conn,BindingDraft(domain_id=payload.domain_id,node_id=payload.node_id,
            object_id=obj['object_id'],research_profile=request.research_profile,
            reason='Explicit identity choice: '+payload.action,evidence=evidence),fingerprint)
        if node_context(payload.domain_id,payload.node_id)[1] != fingerprint:
            raise ValueError('configuration_changed')
        conn.commit()
        return {**result,'llm_calls':0}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
