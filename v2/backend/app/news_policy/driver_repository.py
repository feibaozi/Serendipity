"""Explicit-connection storage for immutable shared market explanations."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import time
from uuid import uuid4
from app.news_policy import GENERATION_LEASE_SECONDS

from app.news_policy.market_drivers import published_instant, validate_answer
from app.object_graph.identity import identity_fingerprint
from app.object_graph.models import ObjectDraft


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _hash(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


def get_reading(conn, news_id, driver_object_id):
    row = conn.execute('SELECT * FROM market_driver_reading_v2 WHERE news_id=? AND driver_object_id=?',
                       (news_id, driver_object_id)).fetchone()
    return dict(row) if row else None


def validate_news_source(conn, news, now):
    row = conn.execute('SELECT title,summary,content,published_at,source_id,raw_json FROM news_policy_raw_v2 WHERE news_id=?',
                       (news['news_id'],)).fetchone()
    if row is None:
        raise ValueError('retained_source_required')
    effective_published = row['published_at']
    if not effective_published and str(row['source_id'] or '').startswith('qdc/') and row['raw_json']:
        try:
            avail = json.loads(row['raw_json']).get('available_date')
            if isinstance(avail, str) and len(avail.strip()) == 10:
                effective_published = avail.strip()
        except (ValueError, TypeError):
            effective_published = None
    if not effective_published:
        raise ValueError('retained_source_required')
    available = {row['title'], row['summary'], row['content']} - {None, ''}
    if any(value not in available for value in news['spans'].values()):
        raise ValueError('source_span_not_exact')
    publication = published_instant(news['published_at']).timestamp()
    if publication != published_instant(effective_published).timestamp() or publication > now:
        raise ValueError('source_time_invalid')
    return publication


def validate_packet_source(conn, packet, now):
    publication = validate_news_source(conn, packet['news'], now)
    validate_driver_identity(conn, packet['driver'])
    return publication


def validate_driver_identity(conn, driver):
    target = conn.execute('SELECT identity_hash FROM standard_object_v2 WHERE object_id=?',
                          (driver['object_id'],)).fetchone()
    draft = ObjectDraft.model_validate(driver['profile']['object'])
    if target is None or target['identity_hash'] != identity_fingerprint(draft):
        raise ValueError('canonical_driver_identity_mismatch')


def enqueue(conn, packet, *, now=None):
    """Persist a proposal before execution; a queued proposal is not a judgment."""
    now = time.time() if now is None else now
    conn.execute('BEGIN IMMEDIATE')
    try:
        news_id, oid = packet['news']['news_id'], packet['driver']['object_id']
        row = get_reading(conn, news_id, oid)
        if row is None:
            publication = validate_packet_source(conn, packet, now)
            conn.execute('''INSERT INTO market_driver_reading_v2
                (reading_id,news_id,driver_object_id,driver_key,status,input_hash,input_json,created_at,published_at)
                VALUES (?,?,?,?,?,?,?,?,?)''',
                ('driver_reading_' + _hash([news_id, oid])[:24], news_id, oid,
                 packet['driver']['profile']['key'], 'queued', _hash(packet), _json(packet), now, publication))
        conn.commit()
        return get_reading(conn, news_id, oid)
    except Exception:
        conn.rollback()
        raise


def claim(conn, packet, *, now=None):
    now = time.time() if now is None else now
    news_id, oid = packet['news']['news_id'], packet['driver']['object_id']
    conn.execute('BEGIN IMMEDIATE')
    try:
        row = get_reading(conn, news_id, oid)
        if row and (row['status'] == 'succeeded' or row['attempt_count'] >= 3 or
                    (row['status'] == 'running' and row['lease_until'] > now)):
            conn.commit()
            return None
        publication = validate_packet_source(conn, packet, now)
        reading_id = 'driver_reading_' + _hash([news_id, oid])[:24]
        if row is None:
            conn.execute('''INSERT INTO market_driver_reading_v2
                (reading_id,news_id,driver_object_id,driver_key,status,input_hash,input_json,created_at,published_at)
                VALUES (?,?,?,?,?,?,?,?,?)''',
                (reading_id, news_id, oid, packet['driver']['profile']['key'], 'queued',
                 _hash(packet), _json(packet), now, publication))
            row = get_reading(conn, news_id, oid)
        history = json.loads(row['history_json'])
        if row['status'] == 'running':
            history[-1].update(status='expired', error='lease_expired')
        owner = uuid4().hex
        history.append({'owner': owner, 'started_at': now, 'input_hash': _hash(packet), 'status': 'running'})
        conn.execute('''UPDATE market_driver_reading_v2 SET status='running',owner=?,lease_until=?,
            input_hash=?,input_json=?,attempt_count=attempt_count+1,history_json=?,error=NULL
            WHERE reading_id=?''',
            (owner, now + GENERATION_LEASE_SECONDS, _hash(packet), _json(packet), _json(history), row['reading_id']))
        conn.commit()
        return owner
    except Exception:
        conn.rollback()
        raise


def finish(conn, packet, owner, *, raw=None, error=None, model, now=None, execution=None):
    if (raw is None) == (error is None):
        raise ValueError('exactly_one_raw_answer_or_error')
    now = time.time() if now is None else now
    conn.execute('BEGIN IMMEDIATE')
    failure = None
    try:
        row = get_reading(conn, packet['news']['news_id'], packet['driver']['object_id'])
        if not row or row['status'] != 'running' or row['owner'] != owner or row['lease_until'] <= now:
            raise ValueError('claim_not_owned')
        if row['input_hash'] != _hash(packet):
            raise ValueError('claimed_input_changed')
        answer = None
        if raw is not None:
            try:
                answer = validate_answer(raw, packet).model_dump()
            except (ValueError, TypeError) as exc:
                failure, error = exc, type(exc).__name__ + ': ' + str(exc)[:500]
        status = 'succeeded' if answer is not None else 'failed'
        history = json.loads(row['history_json'])
        history[-1].update(status=status, finished_at=now, model=model, error=error, raw_answer=raw)
        if execution is not None: history[-1]['execution'] = execution
        conn.execute('''UPDATE market_driver_reading_v2 SET status=?,owner=NULL,lease_until=NULL,
            raw_answer=?,answer_json=?,model=?,error=?,decided_at=?,history_json=? WHERE reading_id=?''',
            (status, raw, _json(answer) if answer is not None else None, model, error,
             now if answer is not None else None, _json(history), row['reading_id']))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    if failure is not None:
        raise failure


def _cutoff(as_of):
    if as_of.tzinfo is None:
        raise ValueError('timezone_aware_cutoff_required')
    return as_of.timestamp()


def list_impacts(conn, *, market, as_of):
    if market not in {'CN_A', 'US_EQUITY', 'GLOBAL_EQUITY'}:
        raise ValueError('unknown_market')
    cutoff = _cutoff(as_of)
    rows = conn.execute('''SELECT * FROM market_driver_reading_v2 WHERE status='succeeded'
        AND published_at<=? AND decided_at<=? ORDER BY published_at DESC,reading_id''', (cutoff, cutoff))
    result = []
    for row in rows:
        answer, packet = json.loads(row['answer_json']), json.loads(row['input_json'])
        for index, impact in enumerate(answer['impacts']):
            if market not in impact['markets']:
                continue
            result.append({**impact, 'impact_id': row['reading_id'] + ':' + str(index),
                'news_id': row['news_id'], 'driver_object_id': row['driver_object_id'],
                'driver_name': packet['driver']['profile']['object']['name'],
                'driver_key': packet['driver']['profile']['key'],
                'published_at': packet['news']['published_at'],
                'decided_at': datetime.fromtimestamp(row['decided_at'], timezone.utc).isoformat(),
                'limitations': answer['limitations'],
                'citations': {ref: packet['news']['spans'][ref] for ref in impact['news_refs']}})
    return result


def protected_news_ids(conn, *, as_of):
    """Shared-use and unresolved-task protection consumed by lifecycle cleanup."""
    cutoff = _cutoff(as_of)
    rows = conn.execute('SELECT * FROM market_driver_reading_v2')
    return {row['news_id'] for row in rows if row['created_at'] > cutoff or row['status'] != 'succeeded' or
            row['decided_at'] > cutoff or
            json.loads(row['answer_json'])['impacts']}


def referenced_news_ids(conn, *, as_of):
    cutoff = _cutoff(as_of)
    rows = conn.execute('''SELECT news_id,answer_json FROM market_driver_reading_v2
        WHERE status='succeeded' AND published_at<=? AND decided_at<=?''', (cutoff, cutoff))
    return {row['news_id'] for row in rows if json.loads(row['answer_json'])['impacts']}


