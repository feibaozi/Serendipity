"""First-success news interpretation; caller supplies connection and optional executor."""
from __future__ import annotations

import json
import time
from uuid import uuid4
from app.news_policy import GENERATION_LEASE_SECONDS

from app.news_policy.event_profile import (PROMPT, VERSION, SCHEMA_VERSION, make_material,
                                          make_request, validate_raw, validation_feedback)
from app.news_policy.market_drivers import published_instant
from app.news_policy.traversal import digest, encoded


def _record(row):
    if row is None:
        return None
    record = dict(row)
    for field, target in (('material_json','material'), ('request_json','request'),
                          ('history_json','history'), ('profile_json','profile')):
        value = record.pop(field)
        record[target] = json.loads(value) if value is not None else None
    return record


def get_profile(conn, news_id, *, as_of=None):
    row = conn.execute('SELECT * FROM news_event_profile_v2 WHERE news_id=?', (news_id,)).fetchone()
    if as_of is not None:
        if as_of.tzinfo is None:
            raise ValueError('timezone_aware_cutoff_required')
        if row is None or row['status'] != 'succeeded' or row['decided_at'] > as_of.timestamp():
            return None
        if published_instant(json.loads(row['material_json'])['published_at']) > as_of:
            return None
    return _record(row)


from app.shared.llm.observation import observed, attempt, transition


@observed('source')
def ensure_profile(conn, *, news_id, executor=None):
    source = conn.execute('SELECT * FROM news_policy_raw_v2 WHERE news_id=?', (news_id,)).fetchone()
    if source is None:
        return {'status':'source_not_retained', 'record':None}
    material = make_material(dict(source))
    if published_instant(material['published_at']).timestamp() > time.time():
        return {'status':'source_not_available','record':None}
    input_hash = digest(material)
    owner = None
    conn.execute('BEGIN IMMEDIATE')
    try:
        row = conn.execute('SELECT * FROM news_event_profile_v2 WHERE news_id=?', (news_id,)).fetchone()
        if row is not None and row['input_hash'] != input_hash:
            conn.commit()
            return {'status':'source_changed', 'record':_record(row)}
        now = time.time()
        if row is None:
            conn.execute('''INSERT INTO news_event_profile_v2
                (news_id,input_hash,material_json,request_json,prompt_version,schema_version,prompt_text,status,created_at)
                VALUES (?,?,?,?,?,?,?,'queued',?)''',
                (news_id,input_hash,encoded(material),encoded(make_request(material)),VERSION,SCHEMA_VERSION,PROMPT,now))
            row = conn.execute('SELECT * FROM news_event_profile_v2 WHERE news_id=?', (news_id,)).fetchone()
        if row['status'] == 'succeeded' or executor is None or row['attempt_count'] >= 3 or (
                row['status'] == 'running' and row['lease_until'] > now):
            conn.commit()
            return {'status':row['status'], 'record':_record(row)}
        history = json.loads(row['history_json'])
        if row['status'] == 'running':
            history[-1].update(status='expired', error='lease_expired')
        owner = uuid4().hex
        history.append({'owner':owner,'started_at':now,'status':'running'})
        conn.execute('''UPDATE news_event_profile_v2 SET status='running',owner=?,lease_until=?,
            attempt_count=attempt_count+1,history_json=?,error=NULL WHERE news_id=?''',
            (owner,now+GENERATION_LEASE_SECONDS,encoded(history),news_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    raw, model, profile, error, execution = None, 'executor_failure', None, None, None
    obs=dict(stage='source',work_key=input_hash,scope='article')
    attempt_id=owner+':0'
    try:
        task = {'prompt': row['prompt_text'], 'packet': json.loads(row['request_json'])}
        for correction in range(2):
            raw, model, execution = None, 'executor_failure', None
            attempt_id=owner+':'+str(correction)
            with attempt('source',input_hash,attempt_id,scope='article'):
                reply = executor(task)
            execution = reply.get('execution')
            raw_value, model_value = reply['raw'], reply['model']
            raw = raw_value if isinstance(raw_value, str) else encoded(raw_value)
            if not isinstance(raw_value, str) or not isinstance(model_value, str) or not model_value.strip():
                raise ValueError('source_executor_reply_invalid')
            model = model_value
            try:
                profile = validate_raw(material, raw)
                break
            except ValueError as invalid:
                if correction:
                    raise
                feedback = validation_feedback(material, raw, invalid)
                # Persist the rejected response before another call; keep the original lease and total call cap.
                conn.execute('BEGIN IMMEDIATE')
                try:
                    current = conn.execute('SELECT * FROM news_event_profile_v2 WHERE news_id=?', (news_id,)).fetchone()
                    now = time.time()
                    if not current or current['status'] != 'running' or current['owner'] != owner or current['lease_until'] <= now:
                        conn.commit()
                        return {'status': 'claim_not_owned', 'record': _record(current)}
                    latest = conn.execute('SELECT * FROM news_policy_raw_v2 WHERE news_id=?', (news_id,)).fetchone()
                    try:
                        unchanged = latest is not None and digest(make_material(dict(latest))) == input_hash
                    except ValueError:
                        unchanged = False
                    if not unchanged or current['attempt_count'] >= 3:
                        conn.commit()
                        raise invalid
                    history = json.loads(current['history_json'])
                    history[-1].update(status='failed', finished_at=now, raw_answer=raw, model=model,
                                       error=type(invalid).__name__ + ': ' + str(invalid)[:500])
                    if execution is not None:
                        history[-1]['execution'] = execution
                    history.append({'owner': owner, 'started_at': now, 'status': 'running',
                                    'validation_feedback': feedback})
                    conn.execute('UPDATE news_event_profile_v2 SET attempt_count=attempt_count+1,history_json=? WHERE news_id=?',
                                 (encoded(history), news_id))
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
                transition('retry',**obs,attempt_id=attempt_id,previous_attempt_id=attempt_id,
                           next_attempt_id=owner+':1',reason_code='protocol_validation_failed')
                task = {**task, 'validation_feedback': feedback}
    except Exception as exc:
        execution = getattr(exc,'execution',execution)
        error = type(exc).__name__ + ': ' + str(exc)[:500]
    conn.execute('BEGIN IMMEDIATE')
    try:
        current = conn.execute('SELECT * FROM news_event_profile_v2 WHERE news_id=?', (news_id,)).fetchone()
        finished = time.time()
        if not current or current['status'] != 'running' or current['owner'] != owner or current['lease_until'] <= finished:
            conn.commit()
            return {'status':'claim_not_owned','record':_record(current)}
        # The source may be corrected while the provider is working; do not freeze stale input.
        latest = conn.execute('SELECT * FROM news_policy_raw_v2 WHERE news_id=?', (news_id,)).fetchone()
        try:
            unchanged = latest is not None and digest(make_material(dict(latest))) == input_hash
        except ValueError:
            unchanged = False
        if not unchanged:
            error, profile = 'source_changed_during_interpretation', None
        status = 'succeeded' if profile is not None else 'failed'
        history = json.loads(current['history_json'])
        history[-1].update(status=status,finished_at=finished,raw_answer=raw,model=model,error=error)
        if execution is not None: history[-1]['execution'] = execution
        conn.execute('''UPDATE news_event_profile_v2 SET status=?,owner=NULL,lease_until=NULL,
            raw_answer=?,profile_json=?,model=?,error=?,decided_at=?,history_json=? WHERE news_id=?''',
            (status,raw,encoded(profile) if profile is not None else None,model,error,
             finished if profile is not None else None,encoded(history),news_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    transition('resolved' if status=='succeeded' else 'hold',**obs,attempt_id=attempt_id,
               reason_code='source_attempt_failed' if status!='succeeded' else 'source_succeeded')
    return {'status':status,'record':get_profile(conn, news_id)}


def pending_news_ids(conn, *, as_of):
    if as_of.tzinfo is None:
        raise ValueError('timezone_aware_cutoff_required')
    cutoff = as_of.timestamp()
    result = set()
    for row in conn.execute('SELECT * FROM news_event_profile_v2 WHERE created_at<=?', (cutoff,)):
        pending = row['status'] != 'succeeded' or row['decided_at'] > cutoff
        latest = conn.execute('SELECT * FROM news_policy_raw_v2 WHERE news_id=?', (row['news_id'],)).fetchone()
        try:
            changed = latest is not None and digest(make_material(dict(latest))) != row['input_hash']
        except ValueError:
            changed = True
        if pending or changed:
            result.add(row['news_id'])
    return result
