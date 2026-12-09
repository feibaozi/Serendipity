"""Append sourced claims to immutable, optimistic-versioned object profiles."""

from datetime import datetime, timezone
import hashlib
import json
from typing import Literal
import unicodedata

from pydantic import Field, field_validator, model_validator

from app.db.connection import get_conn, init_db
from app.object_graph.models import EvidenceReference, Key, StrictModel, Text
from app.object_graph.repository import json_value, object_row
from app.object_graph.service import get_node_binding, node_context


def digest(value):
    return hashlib.sha256(json_value(value).encode('utf-8')).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


class ProfileSource(EvidenceReference):
    observed_at: Text

    @field_validator('observed_at')
    @classmethod
    def aware_timestamp(cls, value):
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError('source_observation_requires_timezone')
        if parsed > datetime.now(timezone.utc):
            raise ValueError('source_observation_in_future')
        return parsed.astimezone(timezone.utc).isoformat()


ClaimAspect = Literal['business', 'product', 'use_case', 'upstream', 'downstream',
                      'demand_driver', 'cost_driver', 'boundary', 'unknown']


class ClaimDraft(StrictModel):
    aspect: ClaimAspect
    predicate: Key
    value: Text
    scope: Text
    conditions: list[Text] = Field(default_factory=list, max_length=100)
    stance: Literal['affirmed', 'denied', 'unknown']
    exclusive: bool = False
    sources: list[ProfileSource] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def unknown_is_not_an_assertion(self):
        if self.aspect == 'unknown' and self.stance != 'unknown':
            raise ValueError('unknown_aspect_requires_unknown_stance')
        return self


class SourceChange(StrictModel):
    source_ref: Text
    status: Literal['active', 'retracted']
    reason: Text


class ProfileUpdate(StrictModel):
    expected_version: int = Field(ge=0)
    domain_id: Key | None = None
    node_id: Key | None = None
    claims: list[ClaimDraft] = Field(default_factory=list, max_length=2000)
    source_changes: list[SourceChange] = Field(default_factory=list, max_length=2000)

    @model_validator(mode='after')
    def paired_origin(self):
        if (self.domain_id is None) != (self.node_id is None):
            raise ValueError('domain_and_node_required_together')
        refs = [item.source_ref for item in self.source_changes]
        if len(refs) != len(set(refs)):
            raise ValueError('duplicate_source_change')
        return self


def _normalized(value):
    if isinstance(value, str):
        return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())
    if isinstance(value, list):
        return sorted(set(_normalized(item) for item in value))
    if isinstance(value, dict):
        return {key: _normalized(item) for key, item in value.items()}
    return value


def _claim_body(claim):
    return claim.model_dump(exclude={'sources'})


def _decode(row):
    if row is None:
        return None
    result = dict(row)
    result['content'] = json.loads(result.pop('content_json'))
    return result


def get_profile(object_id, version=None):
    conn = get_conn()
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='object_profile_snapshot_v2'").fetchone():
            return None
        sql = 'SELECT * FROM object_profile_snapshot_v2 WHERE object_id=?'
        params = [object_id]
        if version is not None:
            sql += ' AND version=?'
            params.append(version)
        return _decode(conn.execute(sql + ' ORDER BY version DESC LIMIT 1', params).fetchone())
    finally:
        conn.close()


def _merge_claims(object_id, content, drafts):
    claims = {item['claim_id']: item for item in content['claims']}
    for draft in drafts:
        body = _claim_body(draft)
        claim_id = 'claim_' + digest([object_id, _normalized(body)])
        claim = claims.setdefault(claim_id, {'claim_id': claim_id, **body, 'sources': []})
        sources = {digest({k: v for k, v in s.items() if k != 'observed_at'}): s for s in claim['sources']}
        for source in draft.sources:
            data = source.model_dump()
            key = digest({k: v for k, v in data.items() if k != 'observed_at'})
            if key not in sources or data['observed_at'] < sources[key]['observed_at']:
                sources[key] = data
        claim['sources'] = sorted(sources.values(), key=json_value)
    content['claims'] = sorted(claims.values(), key=lambda c: c['claim_id'])


def update_profile(object_id: str, request: ProfileUpdate, *, build_claim: tuple[str, str] | None = None):
    binding, config_hash = None, None
    if request.domain_id is not None:
        state = get_node_binding(request.domain_id, request.node_id)
        if state['status'] != 'bound' or state['object']['object_id'] != object_id:
            raise ValueError('profile_origin_not_bound_to_object')
        binding = state['binding']
        config_hash = node_context(request.domain_id, request.node_id)[1]
    init_db()
    conn = get_conn()
    try:
        conn.execute('BEGIN IMMEDIATE')
        if build_claim is not None:
            row = conn.execute('SELECT 1 FROM object_profile_build_v2 WHERE build_id=? AND owner=? AND status=\'running\'', build_claim).fetchone()
            if row is None:
                raise ValueError('profile_build_owner_lost')
        obj = object_row(conn.execute('SELECT * FROM standard_object_v2 WHERE object_id=?', (object_id,)).fetchone())
        if obj is None:
            raise LookupError('standard_object_not_found')
        previous = _decode(conn.execute('SELECT * FROM object_profile_snapshot_v2 WHERE object_id=? ORDER BY version DESC LIMIT 1', (object_id,)).fetchone())
        version = previous['version'] if previous else 0
        if request.expected_version != version:
            raise ValueError('profile_version_conflict')
        content = previous['content'] if previous else {'claims': [], 'research_views': [], 'source_status': {}}
        content['identity'] = {key: obj[key] for key in ('object_id', 'kind', 'name', 'definition', 'identity', 'aliases', 'evidence')}
        if binding is not None:
            row = conn.execute('SELECT * FROM domain_node_binding_v2 WHERE binding_id=? AND ended_at IS NULL', (binding['binding_id'],)).fetchone()
            if row is None or row['config_hash'] != config_hash or node_context(request.domain_id, request.node_id)[1] != config_hash:
                raise ValueError('profile_origin_changed')
            view = {key: binding[key] for key in ('binding_id', 'domain_id', 'node_id', 'config_hash', 'research_profile')}
            views = {v['binding_id']: v for v in content['research_views']
                     if (v['domain_id'], v['node_id']) != (request.domain_id, request.node_id)}
            views[view['binding_id']] = view
            content['research_views'] = sorted(views.values(), key=lambda v: v['binding_id'])
        _merge_claims(object_id, content, request.claims)
        available_refs = {s['source_ref'] for c in content['claims'] for s in c['sources']}
        for change in request.source_changes:
            if change.source_ref not in available_refs:
                raise ValueError('profile_source_not_found')
            data = change.model_dump(exclude={'source_ref'})
            if content['source_status'].get(change.source_ref, {}).get('status') != change.status:
                content['source_status'][change.source_ref] = {**data, 'changed_at': now()}
        # View construction is part of admission, not a later best-effort write.
        from app.object_graph.views import retrieval_facets, profile_conflicts
        retrieval_facets(content)
        profile_conflicts(content)
        fingerprint = digest(content)
        created = not (previous and previous['profile_hash'] == fingerprint)
        if created:
            conn.execute('INSERT INTO object_profile_snapshot_v2 VALUES (?,?,?,?,?)',
                         (object_id, version + 1, fingerprint, json_value(content), now()))
            saved = _decode(conn.execute('SELECT * FROM object_profile_snapshot_v2 WHERE object_id=? AND version=?', (object_id, version + 1)).fetchone())
        else:
            saved = previous
        if build_claim is not None:
            conn.execute('UPDATE object_profile_build_v2 SET profile_version=? WHERE build_id=? AND owner=?',
                         (saved['version'], *build_claim))
        conn.commit()
        return {'created': created, 'profile': saved}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
