"""Task-local delivery and explicit author acknowledgements from committed journal events."""
import json

from .planning import seal

MESSAGES = ('peer_reply', 'peer_repair_reply', 'peer_failure', 'peer_disposition', 'peer_reassignment')
REPLACEMENTS = ('task_replaced', 'assistance_replaced')

def _events(db, subject, task_id, operations):
    placeholders = ','.join('?' for _ in operations)
    query = f"""SELECT seq,binding,body FROM specialist_rounds
                WHERE subject=? AND json_extract(body,'$.event.op') IN ({placeholders})
                  AND json_extract(body,'$.event.task_id') IS ? ORDER BY seq"""
    for seq,binding,raw in db.execute(query,(subject,*operations,task_id)):
        body=json.loads(raw)
        if seal(body)!=binding or seal(body['decision']['subject'])!=subject:
            raise ValueError('invalid inbox journal entry')
        yield seq,body['event']

def for_task(db, version, task_id, role):
    """Return notices addressed to this task. Old request links never change owner."""
    from .team_dispatch import _subject

    subject=seal(_subject(version))
    origins=[(task_id,0)]
    current=task_id
    seen={current}
    # Follow explicit replacement only. A reply predating replacement belongs to
    # the original task alone. No private work or reply values are forwarded.
    while True:
        row=db.execute("""SELECT seq,binding,body FROM specialist_rounds
                          WHERE subject=? AND json_extract(body,'$.event.assignment.task_id') IS ?
                            AND json_extract(body,'$.event.op') IN ('task_replaced','assistance_replaced')
                          ORDER BY seq DESC LIMIT 1""",(subject,current)).fetchone()
        if row is None:break
        seq,binding,raw=row
        body=json.loads(raw)
        if seal(body)!=binding or seal(body['decision']['subject'])!=subject:
            raise ValueError('invalid replacement journal entry')
        event=body['event']
        if current==task_id and event['assignment']['role']!=role:
            raise ValueError('inbox replacement belongs to another role')
        current=event['task_id']
        if current in seen:raise ValueError('cyclic inbox replacement')
        seen.add(current)
        origins.append((current,max(seq,origins[-1][1])))
    notices={}
    replaced_at=next((seq for seq,_ in _events(db,subject,task_id,REPLACEMENTS)),None) if len(origins)>1 else None
    for origin,minimum in origins:
        for seq,event in _events(db,subject,origin,MESSAGES):
            if seq<=minimum:
                continue
            if origin!=task_id and (not event.get('ref') or not event.get('source_binding')
                                    or (replaced_at is not None and seq>=replaced_at)):
                continue
            message=event['message_id']
            notices[message]=dict(message_id=message,request_id=event['request_id'],origin_task_id=origin,
                recipient_task_id=task_id,kind=event['op'],source_ref=event.get('ref') if origin==task_id else None,state='unread')
    if notices:
        for _,event in _events(db,subject,task_id,('checkpoint',)):
            for message,state in event['progress'].get('inbox_updates',{}).items():
                if message in notices:notices[message]['state']=state
    return list(notices.values())

def validate_updates(updates, allowed, notices):
    states={row['message_id']:row['state'] for row in notices}
    for message,status in updates.items():
        if message not in allowed or message not in states or status not in ('read','handled'):
            raise ValueError('inbox acknowledgement outside current delivered messages')
        if states[message]=='handled' and status=='read':
            raise ValueError('handled message cannot return to read')
