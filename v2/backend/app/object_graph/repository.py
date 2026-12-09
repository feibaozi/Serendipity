from __future__ import annotations

from datetime import datetime, timezone
import json
from uuid import uuid4

from app.db.connection import get_conn, init_db
from app.object_graph.identity import identity_fingerprint, normalize_identity
from app.object_graph.models import ObjectDraft


def json_value(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def object_row(row):
    if row is None:
        return None
    result = dict(row)
    for name in ('identity', 'aliases', 'evidence'):
        result[name] = json.loads(result.pop(name + '_json'))
    return result


def binding_row(row):
    if row is None:
        return None
    result = dict(row)
    for name in ('research_profile', 'evidence'):
        result[name] = json.loads(result.pop(name + '_json'))
    return result


def get_object(object_id: str):
    init_db()
    conn = get_conn()
    try:
        return object_row(conn.execute('SELECT * FROM standard_object_v2 WHERE object_id=?', (object_id,)).fetchone())
    finally:
        conn.close()


def create_object(draft: ObjectDraft):
    init_db()
    conn = get_conn()
    try:
        conn.execute('BEGIN IMMEDIATE')
        result = create_object_in_transaction(conn, draft)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def create_object_in_transaction(conn, draft: ObjectDraft):
    """Caller owns transaction so object, binding and resolution commit together."""
    fingerprint = identity_fingerprint(draft)
    existing = conn.execute('SELECT * FROM standard_object_v2 WHERE identity_hash=?', (fingerprint,)).fetchone()
    if existing:
        aliases = list(dict.fromkeys(json.loads(existing['aliases_json']) + draft.aliases
                                    + ([draft.name] if draft.name != existing['name'] else [])))
        evidence = {json_value(item): item for item in json.loads(existing['evidence_json'])}
        for item in draft.evidence:
            body = item.model_dump()
            evidence.setdefault(json_value(body), body)
        aliases_json, evidence_json = json_value(aliases), json_value(list(evidence.values()))
        if aliases_json != existing['aliases_json'] or evidence_json != existing['evidence_json']:
            conn.execute('UPDATE standard_object_v2 SET aliases_json=?,evidence_json=?,updated_at=? WHERE object_id=?',
                         (aliases_json, evidence_json, datetime.now(timezone.utc).isoformat(), existing['object_id']))
            existing = conn.execute('SELECT * FROM standard_object_v2 WHERE object_id=?', (existing['object_id'],)).fetchone()
        return {'created': False, 'object': object_row(existing)}
    object_id = 'obj_' + uuid4().hex
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        'INSERT INTO standard_object_v2 '
        '(object_id,kind,name,definition,identity_hash,identity_json,aliases_json,evidence_json,created_at,updated_at) '
        'VALUES (?,?,?,?,?,?,?,?,?,?)',
        (object_id, draft.kind, draft.name, draft.definition, fingerprint,
         json_value(normalize_identity(draft)), json_value(list(dict.fromkeys(draft.aliases))),
         json_value([item.model_dump() for item in draft.evidence]), now, now),
    )
    return {'created': True, 'object': object_row(conn.execute(
        'SELECT * FROM standard_object_v2 WHERE object_id=?', (object_id,)).fetchone())}
