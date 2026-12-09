"""Research-round facts over existing publications and receipts; no role scheduler."""
from copy import deepcopy
import json

from . import specialist_rounds, team_dispatch as dispatch, team_owner_work as owner
from . import team_work_assignment as assignment
from . import team_dispatch_summary as summary
from .planning import canonical, seal


def _subject(version, project):
    return ["team-research-rounds", version, project]


def _append(db, subject, event):
    initialize_interruption_indexes(db)
    rows = specialist_rounds.history(db, subject)
    body = dict(parent=rows[-1]["binding"] if rows else None,
                decision=dict(subject=subject), event=event)
    binding = seal(body)
    db.execute("INSERT INTO specialist_rounds(subject,seq,binding,body) VALUES (?,?,?,?)",
               (seal(subject), len(rows) + 1, binding, canonical(body)))
    return binding


def initialize_interruption_indexes(db):
    """Maintain direct fact lookup at normal writes or explicit engineering initialization."""
    db.execute("CREATE INDEX IF NOT EXISTS research_round_publications ON specialist_rounds(subject,seq DESC) "
               "WHERE json_extract(body,'$.event.op')='publish'")
    db.execute("CREATE INDEX IF NOT EXISTS research_round_interruptions ON specialist_rounds("
               "subject,json_extract(body,'$.event.round_id')) "
               "WHERE json_extract(body,'$.event.op')='interruption'")


def latest_interruption(db, version, project):
    """Read the latest published round's applied interruption without replaying research decisions."""
    subject = _subject(version, project)
    publication = db.execute(
        "SELECT binding,body,seq FROM specialist_rounds WHERE subject=? "
        "AND json_extract(body,'$.event.op')='publish' ORDER BY seq DESC LIMIT 1",
        (seal(subject),)).fetchone()
    if publication is None:
        return None
    event = _exact_fact(publication, subject, 'publish')
    interrupted = db.execute(
        "SELECT binding,body,seq FROM specialist_rounds WHERE subject=? "
        "AND json_extract(body,'$.event.op')='interruption' "
        "AND json_extract(body,'$.event.round_id')=? LIMIT 2",
        (seal(subject), event['round_id'])).fetchall()
    if not interrupted:
        return None
    if len(interrupted) != 1 or interrupted[0][2] <= publication[2]:
        raise ValueError('round interruption lacks its exact preceding publication')
    interruption = _exact_fact(interrupted[0], subject, 'interruption')
    return dict(interruption, binding=interrupted[0][0])


def _exact_fact(row, subject, op):
    record = json.loads(row[1])
    if (seal(record) != row[0] or record['decision']['subject'] != subject
            or record['event']['op'] != op or not record['event'].get('round_id')):
        raise ValueError('research round fact differs from its registered original')
    return record['event']


def rounds(db, version, project, *, dispatch_prefix=None):
    result = {}
    visible = None if dispatch_prefix is None else set(dispatch_prefix)
    for row in specialist_rounds.history(db, _subject(version, project)):
        event = row["event"]
        identity = event["round_id"]
        if visible is not None:
            if event['op'] in ('publish','attach_assignment') and event['publication_binding'] not in visible:continue
            if event['op']=='slot_disposition' and event['application_binding'] not in visible:continue
            if event['op'] in ('reply','late_reply') and event['collect_binding'] not in visible:continue
            if identity not in result and event['op']!='publish':continue
        if event["op"] == "publish":
            if identity in result:
                raise ValueError("duplicate round publication")
            if 'review_connection' in event:
                connection=event['review_connection'];previous=result.get(event['previous_round'])
                if (previous is None or connection.get('protocol')!='applied_round_assignment_connection_v1'
                        or previous['review'] is None or previous['review']['phase']!='applied'
                        or connection.get('round_review_binding')!=previous['review']['binding']
                        or connection.get('ready_binding')!=previous['ready_binding']
                        or connection.get('work_set_hash')!=seal({task:reply['work_id'] for task,reply in previous['replies'].items()})
                        or connection.get('assignment_application_binding')!=event['publication_binding']):
                    raise ValueError('successor has no exact frozen review connection')
            result[identity] = dict(event, publication_record=row["binding"],
                                    replies={}, late_replies={}, late_owner_replies={},
                                    ready_binding=None, review=None, interruption=None,
                                    published_task_ids=list(event["task_ids"]), slot_dispositions=[], assignment_attachments=[],
                                    stopped_slots={}, resolution_ready=False, resolution_review=None)
        elif identity not in result:
            raise ValueError("round fact precedes its publication")
        elif event['op']=='attach_assignment':
            current=result[identity]
            _require_attached_assignment(db,version,project,event)
            _require_attachment_order(db,version,current,event['publication_binding'])
            _require_attachable_round(result,current)
            used=_used_round_tasks(result)
            if (event['publication_binding']==current['publication_binding']
                    or any(event['publication_binding']==item['publication_binding'] for value in result.values()
                           for item in value['assignment_attachments'])
                    or len(event['task_ids'])!=len(set(event['task_ids'])) or set(event['task_ids']) & used):
                raise ValueError('attached assignment repeats an existing publication or main-task slot')
            current['task_ids'].extend(event['task_ids'])
            current['assignment_attachments'].append(dict(event,binding=row['binding']))
        elif event['op']=='slot_disposition':
            current=result[identity]
            _require_slot_event(db,version,project,event)
            task=event['task_id']
            if (current['interruption'] or current['ready_binding'] or current['review']
                    or current['resolution_review'] or task not in current['task_ids']
                    or task in current['replies'] or task in current['late_replies']
                    or task in current['stopped_slots']):
                raise ValueError('slot disposition requires an unresolved active main-task slot')
            replacement=event['replacement_task_id']
            if replacement is not None:
                if replacement in current['task_ids']:
                    raise ValueError('replacement duplicates another current main-task slot')
                current['task_ids'][current['task_ids'].index(task)]=replacement
            else:
                current['stopped_slots'][task]=dict(event,binding=row['binding'])
            current['slot_dispositions'].append(dict(event,binding=row['binding']))
        elif event["op"] in ("reply", "late_reply"):
            current = result[identity]
            late = event["op"] == "late_reply"
            if (late != (current['interruption'] is not None)
                    or event["task_id"] not in current["task_ids"]
                    or event["task_id"] in current["replies"] or event['task_id'] in current['late_replies']
                    or event["task_id"] in current["stopped_slots"]):
                raise ValueError("invalid or duplicate formal reply")
            current['late_replies' if late else 'replies'][event["task_id"]] = dict(event, binding=row["binding"])
        elif event['op'] == 'late_owner_reply':
            current = result[identity]
            if not current['interruption'] or event['step_binding'] in current['late_owner_replies']:
                raise ValueError('late owner reply requires a unique interrupted step')
            current['late_owner_replies'][event['step_binding']] = dict(event, binding=row['binding'])
        elif event["op"] == "ready":
            current = result[identity]
            if visible is not None and set(current['replies'])!=set(current['task_ids']):continue
            if current['interruption'] or current['stopped_slots'] or current["ready_binding"] or set(current["replies"]) != set(current["task_ids"]):
                raise ValueError("round readiness requires its exact formal reply set")
            current["ready_binding"] = row["binding"]
        elif event['op']=='resolution_review':
            current=result[identity]
            resolution_ready=(bool(current['stopped_slots']) and all(task in current['replies'] or task in current['stopped_slots'] for task in current['task_ids']))
            if visible is not None and not resolution_ready:continue
            if current['interruption'] or current['ready_binding'] or current['review'] or not resolution_ready:
                raise ValueError('resolution review requires actual stopped slots and all remaining formal replies')
            current['resolution_review']=dict(event,binding=row['binding'])
        elif event["op"] == "review":
            current = result[identity]
            if visible is not None and not current['ready_binding']:continue
            if current['interruption'] or not current["ready_binding"]:
                raise ValueError("round review precedes complete receipts")
            current["review"] = dict(event, binding=row["binding"])
        elif event['op'] == 'interruption':
            current = result[identity]
            missing = [task for task in current['task_ids'] if task not in current['replies']]
            if (current['interruption'] is not None or event['unreceived_task_ids'] != missing
                    or current['review'] and current['review']['phase'] == 'applied'):
                raise ValueError('invalid round interruption')
            current['interruption'] = dict(event, binding=row['binding'])
        else:
            raise ValueError("unknown research round event")
    for current in result.values():
        current['unreceived_task_ids'] = [task for task in current['task_ids'] if task not in current['replies']]
        current['resolution_ready'] = (not current['interruption'] and bool(current['stopped_slots']) and all(task in current['replies'] or task in current['stopped_slots'] for task in current['task_ids']))
    return deepcopy(result)



def _stalled_application(db,version,project,receipt):
    from . import team_stalled_work as stalled
    actual_receipt=owner.require_result(db,version,receipt['owner_work_id'],receipt['step_binding'])
    if actual_receipt!=receipt or receipt['output_kind']!='business_decision' or receipt['application'] is None:
        raise ValueError('round disposition requires a fully applied actual owner receipt')
    known=owner.require_known_result(db,version,receipt['owner_work_id'],receipt['step_binding'])
    packet=known['packet']
    if packet['project']!=project or packet['stage_origin']['stage']!='stalled_review':
        raise ValueError('round disposition belongs to another project or owner stage')
    source_binding=packet['activation']['source_binding']
    result_binding=receipt['application']['binding']
    actual=stalled.require_owner_review(db,version,source_binding,result_binding)
    if actual['receipt']!=receipt:
        raise ValueError('round disposition differs from its actual stalled owner receipt')
    application=actual['application']
    if application['kind'] not in ('task_replaced','stalled_stop'):
        return None
    rows=[row for row in dispatch._history(db,version) if row['binding']==application['binding']]
    if len(rows)!=1 or rows[0]['event']['op']!=application['kind']:
        raise ValueError('round disposition lost its actual task application')
    row,=rows
    if row['event']['task_kind']!='primary' or row['event']['project']!=project:
        raise ValueError('round slot requires an actual primary disposition')
    return dict(actual=actual,row=row,source_binding=source_binding,owner_result_binding=result_binding)


def _slot_event(round_id,receipt,proof,task_id):
    application=proof['row']['event']
    if application['op']=='task_replaced':
        if task_id!=application['task_id']:raise ValueError('replacement changes another slot')
        replacement=application['assignment']['task_id']
    else:
        if task_id not in application['affected_task_ids']:raise ValueError('stop changes an unrelated slot')
        replacement=None
    return dict(op='slot_disposition',round_id=round_id,task_id=task_id,replacement_task_id=replacement,
        application_binding=proof['row']['binding'],source_binding=proof['source_binding'],
        owner_result_binding=proof['owner_result_binding'],owner_work_id=receipt['owner_work_id'],
        step_binding=receipt['step_binding'])


def _require_slot_event(db,version,project,event):
    receipt=owner.require_result(db,version,event['owner_work_id'],event['step_binding'])
    proof=_stalled_application(db,version,project,receipt)
    if proof is None or event!=_slot_event(event['round_id'],receipt,proof,event['task_id']):
        raise ValueError('round slot disposition differs from its actual applied owner decision')
    return proof


def record_stalled_disposition(db,version,project,receipt):
    """Index only an already completed primary owner application; never invent a reply."""
    with dispatch._write(db):
        proof=_stalled_application(db,version,project,receipt)
        if proof is None:return None
        saved=list(rounds(db,version,project).values())
        if not saved:return None
        current=saved[-1]
        application=proof['row']['event']
        targets=([application['task_id']] if application['op']=='task_replaced' else application['affected_task_ids'])
        for task_id in targets:
            prior=[event for event in current['slot_dispositions'] if event['task_id']==task_id
                and event['application_binding']==proof['row']['binding']]
            event=_slot_event(current['round_id'],receipt,proof,task_id)
            if prior:
                if len(prior)!=1 or any(prior[0][key]!=value for key,value in event.items()):
                    raise ValueError('conflicting round slot disposition')
                continue
            if task_id not in current['task_ids']:
                continue
            if (current['interruption'] or current['ready_binding'] or current['review']
                    or current['resolution_review'] or task_id in current['replies']
                    or task_id in current['late_replies'] or task_id in current['stopped_slots']):
                raise ValueError('only an unresolved main-task slot can be disposed')
            _append(db,_subject(version,project),event)
            current=rounds(db,version,project)[current['round_id']]
        return current

def _publication(db, version, project, binding):
    rows = dispatch._history(db, version)
    if not rows or rows[0]["event"]["project"] != project:
        raise ValueError("round requires the actual project and version")
    matches = [row for row in rows if row["binding"] == binding]
    if len(matches) != 1:
        raise ValueError("actual task publication required")
    row = matches[0]
    event = row["event"]
    if event["op"] == "primary_publication":
        verified = dispatch.require_primary_publication(db, version)
        members = event["first_reply"]["assignments"]
    elif event["op"] == assignment.ASSIGNMENT_EVENT:
        receipt = owner.require_result(db, version, event["owner_work_id"], event["owner_step_binding"])
        if receipt["application"] != dict(kind="assign_work", binding=binding):
            raise ValueError("round publication requires an applied owner decision")
        verified = assignment.require_application(db, version, receipt, binding)
        members = event["assignments"]
    else:
        raise ValueError("event is not a primary task publication")
    if verified != row or not members:
        raise ValueError("publication has no exact main-task set")
    return row, [task["task_id"] for task in members]


def _round_input(db, version, project, current, packet):
    evidence=packet['current_business_request'].get('evidence',{})
    observed={item['task_id']:item.get('work_id') for item in evidence.get('items',[]) if item.get('state')=='returned'}
    if (packet['project']!=project or packet['version']!=version
            or evidence.get('question')!=dispatch._history(db,version)[0]['event']['question']
            or set(current['replies'])!=set(current['task_ids'])
            or any(observed.get(task)!=reply['work_id'] for task,reply in current['replies'].items())):
        raise ValueError('successor decision requires the exact complete previous round')


def _application(db, version, receipt):
    application=receipt.get('application')
    if application is None:raise ValueError('successor requires its previous round applied decision')
    if receipt['output_kind']=='assign_work':
        assignment.require_application(db,version,receipt,application['binding'])
    elif receipt['output_kind']=='business_decision':
        from . import team_dispatch_summary as summary
        saved=summary.require_owner_summary(db,version,application['binding'])
        if (saved['event']['owner_work_id'],saved['event']['owner_step_binding'])!=(receipt['owner_work_id'],receipt['step_binding']):
            raise ValueError('round decision differs from its actual summary application')
    elif receipt['output_kind']=='review_work':
        from . import team_work_review
        team_work_review.require_application(db,version,receipt,application['binding'])
    else:raise ValueError('successor requires an applied round review decision')
    return dict(owner_work_id=receipt['owner_work_id'],step_binding=receipt['step_binding'],
        result_binding=receipt['result_binding'],application=deepcopy(application))


def _review_covers(current, receipt):
    choices={item['task_id']:item['work_id'] for item in receipt['value'].get('items',[])}
    return all(choices.get(task)==reply['work_id'] for task,reply in current['replies'].items())


def _review_ancestor(db, version, project, current, packet, target):
    """Follow actual prior-owner applications or frozen summary predecessors."""
    from . import team_dispatch_summary as summary
    summaries=set();path=[]
    while True:
        _round_input(db,version,project,current,packet)
        if ((packet['owner_work_id'],packet['binding'])==(target['owner_work_id'],target['step_binding'])
                or any(origin==dict(kind='owner_step',owner_work_id=target['owner_work_id'],
                    step_binding=target['step_binding'],result_binding=target['result_binding'])
                       for origin in packet['input_origins'])):
            return path
        previous=packet['current_business_request'].get('previous_summary_receipt')
        if previous is None or previous in summaries:
            raise ValueError('successor assignment has no exact applied-review ancestry')
        summaries.add(previous)
        saved=summary.require_owner_summary(db,version,previous)
        source=saved['event']
        known=owner.require_known_result(db,version,source['owner_work_id'],source['owner_step_binding'])
        receipt=owner.require_result(db,version,source['owner_work_id'],source['owner_step_binding'])
        if receipt['application']!=dict(kind='business_decision',binding=previous):
            raise ValueError('summary predecessor lacks its actual owner application')
        path.append(previous)
        packet=known['packet']


def _successor_connection(db, version, project, previous, publication):
    review=previous['review']
    if review is None or review['phase']!='applied':
        raise ValueError('successor requires its previous round applied decision')
    known=owner.require_known_result(db,version,review['owner_work_id'],review['step_binding'])
    if known['result_binding']!=review['result_binding']:
        raise ValueError('round review differs from its actual owner result')
    _round_input(db,version,project,previous,known['packet'])
    reviewed=owner.require_result(db,version,review['owner_work_id'],review['step_binding'])
    if reviewed['output_kind']!='assign_work' and not _review_covers(previous,reviewed):
        raise ValueError('successor requires an exact complete previous round review')
    target=_application(db,version,reviewed)
    source=publication['event']
    assigned=owner.require_result(db,version,source['owner_work_id'],source['owner_step_binding'])
    if assigned['application']!=dict(kind='assign_work',binding=publication['binding']):
        raise ValueError('successor has no exact applied assignment')
    assignment_packet=owner.require_known_result(db,version,source['owner_work_id'],source['owner_step_binding'])['packet']
    ancestry=_review_ancestor(db,version,project,previous,assignment_packet,target)
    grouped=None
    from . import team_work_review
    review_rows={row['binding']:row for row in specialist_rounds.history(db,team_work_review._subject(version))}
    for opinion in reversed(assignment_packet.get('prior_reviews',[])):
        row=review_rows.get(opinion['binding'])
        if row is None:raise ValueError('separate review lacks its actual application')
        event=row['event']
        receipt=owner.require_result(db,version,event['owner_work_id'],event['owner_step_binding'])
        actual=team_work_review.require_application(db,version,receipt,row['binding'])
        if opinion!=dict(binding=row['binding'],review=actual['event']['review']):
            raise ValueError('separate review differs from its frozen owner opinion')
        if not _review_covers(previous,receipt):continue
        grouped_known=owner.require_known_result(db,version,event['owner_work_id'],event['owner_step_binding'])
        _round_input(db,version,project,previous,grouped_known['packet'])
        if dict(kind='owner_step',owner_work_id=event['owner_work_id'],step_binding=event['owner_step_binding'],
                result_binding=receipt['result_binding']) not in assignment_packet['input_origins']:
            raise ValueError('grouped review is not an actual predecessor of this assignment')
        grouped=_application(db,version,receipt)
        break
    return dict(protocol='applied_round_assignment_connection_v1',round_review_binding=review['binding'],
        ready_binding=previous['ready_binding'],work_set_hash=seal({task:reply['work_id'] for task,reply in previous['replies'].items()}),
        round_review_application=target,summary_ancestry=ancestry,grouped_review_application=grouped,
        assignment_result_binding=assigned['result_binding'],assignment_application_binding=publication['binding'])


def publish(db, version, project, publication_binding, *, previous_round=None):
    """Derive fixed membership only from a fully applied actual publication."""
    with dispatch._write(db), summary.proof_scope(db):
        publication, members = _publication(db, version, project, publication_binding)
        identity = seal([project, version, publication_binding])
        saved = rounds(db, version, project)
        event = dict(op="publish", round_id=identity, publication_binding=publication_binding,
                     task_ids=members, previous_round=previous_round)
        if identity in saved:
            if any((saved[identity]["published_task_ids"] if key=="task_ids" else saved[identity][key]) != value for key, value in event.items()):
                raise ValueError("conflicting research round publication")
            if 'review_connection' in saved[identity]:
                expected=_successor_connection(db,version,project,saved[previous_round],publication)
                if saved[identity]['review_connection']!=expected:
                    raise ValueError('successor review connection differs from its frozen applications')
            return saved[identity]
        if saved:
            previous = saved.get(previous_round)
            if previous is None or previous != list(saved.values())[-1]:
                raise ValueError("successor requires the latest research round")
            if previous['interruption'] is not None:
                raise ValueError('interrupted round requires new alignment')
            event['review_connection']=_successor_connection(db,version,project,previous,publication)
        elif previous_round is not None:
            raise ValueError("first round has no predecessor")
        _append(db, _subject(version, project), event)
        return rounds(db, version, project)[identity]



def _used_round_tasks(saved):
    used=set()
    for value in saved.values():
        used.update(value['published_task_ids']);used.update(value['task_ids'])
        for event in value['slot_dispositions']:
            used.add(event['task_id'])
            if event['replacement_task_id'] is not None:used.add(event['replacement_task_id'])
        for event in value['assignment_attachments']:used.update(event['task_ids'])
    return used


def _attachable(current):
    return not (current['ready_binding'] or current['review'] or current['interruption']
        or current['stopped_slots'] or current['resolution_ready'] or current['resolution_review'])


def _require_attachable_round(saved,current):
    opened=[value for value in saved.values() if _attachable(value)]
    if len(opened)!=1 or opened[0]['round_id']!=current['round_id'] or current['round_id']!=list(saved)[-1]:
        raise ValueError('assignment attachment requires the unique latest unresolved round')


def _require_attachment_order(db,version,current,publication_binding):
    rows=dispatch._history(db,version)
    positions={row['binding']:index for index,row in enumerate(rows)}
    if positions[publication_binding]<=positions[current['publication_binding']]:
        raise ValueError('supplementary assignment must follow its actual current round publication')


def _require_attached_assignment(db,version,project,event):
    publication,members=_publication(db,version,project,event['publication_binding'])
    if publication['event']['op']!=assignment.ASSIGNMENT_EVENT:
        raise ValueError('only a fully applied explicit owner assignment may supplement a round')
    expected=dict(op='attach_assignment',round_id=event['round_id'],publication_binding=publication['binding'],task_ids=members)
    if event!=expected:
        raise ValueError('attached main-task set differs from its actual owner assignment')
    return publication


def attach_assignment(db,version,project,round_id,publication_binding):
    """Append actual owner-assigned main tasks to an unfinished round, never a new review."""
    with dispatch._write(db),summary.proof_scope(db):
        publication,members=_publication(db,version,project,publication_binding)
        event=dict(op='attach_assignment',round_id=round_id,publication_binding=publication_binding,task_ids=members)
        _require_attached_assignment(db,version,project,event)
        saved=rounds(db,version,project)
        if round_id not in saved:raise ValueError('assignment attachment has no actual target round')
        current=saved[round_id]
        prior=[item for item in current['assignment_attachments'] if item['publication_binding']==publication_binding]
        if prior:
            if len(prior)!=1 or any(prior[0][key]!=value for key,value in event.items()):
                raise ValueError('conflicting assignment attachment')
            return current
        _require_attachment_order(db,version,current,publication_binding)
        _require_attachable_round(saved,current)
        used=_used_round_tasks(saved)
        if publication_binding==current['publication_binding'] or set(members)&used or len(members)!=len(set(members)):
            raise ValueError('attached assignment duplicates an existing main-task slot')
        if any(publication_binding==value['publication_binding'] or any(publication_binding==item['publication_binding']
                for item in value['assignment_attachments']) for value in saved.values()):
            raise ValueError('assignment publication already belongs to a research round')
        _append(db,_subject(version,project),event)
        return rounds(db,version,project)[round_id]

def collect(db, version, project, round_id, task_id, collect_binding):
    """Bind one existing successful main-task collect and atomically note readiness."""
    with dispatch._write(db):
        current = rounds(db, version, project)[round_id]
        _publication(db, version, project, current["publication_binding"])
        if task_id not in current["task_ids"]:
            raise ValueError("reply is outside the fixed round")
        rows = dispatch._history(db, version)
        matches = [row for row in rows if row["binding"] == collect_binding]
        if len(matches) != 1:
            raise ValueError("actual formal collect required")
        actual = matches[0]["event"]
        if (actual["op"] not in ("collect", "repair_success") or actual["task_id"] != task_id
                or actual.get("error") is not None or not actual.get("work_id")
                or not isinstance(actual.get("reply"), dict)):
            raise ValueError("progress, assistance and technical failures are not main replies")
        state = dispatch.status(db, version)
        task = state["tasks"][task_id]
        if task["kind"] != "primary" or task.get("work_id") != actual["work_id"]:
            raise ValueError("formal collect differs from its actual main-task result")
        prior = current['replies'].get(task_id) or current['late_replies'].get(task_id)
        operation = prior['op'] if prior else 'late_reply' if current['interruption'] else 'reply'
        event = dict(op=operation, round_id=round_id, task_id=task_id,
                     collect_binding=collect_binding, work_id=actual["work_id"],
                     reply_hash=seal(actual["reply"]))
        if prior is not None:
            if any(prior[key] != value for key, value in event.items()):
                raise ValueError("formal reply already exists; append a correction")
            return current
        _append(db, _subject(version, project), event)
        if operation == 'reply' and not current['stopped_slots'] and set(current["replies"]) | {task_id} == set(current["task_ids"]):
            _append(db, _subject(version, project), dict(op="ready", round_id=round_id))
        return rounds(db, version, project)[round_id]


def record_late_owner_reply(db, version, project, owner_work_id, step_binding):
    """Index the actual archived owner original without creating a review result."""
    with dispatch._write(db):
        return _record_late_owner_reply(db, version, project, owner_work_id, step_binding)


def _record_late_owner_reply(db, version, project, owner_work_id, step_binding):
    state = owner.replay(db, version, owner_work_id)
    if state is None or state['project'] != project or state['state'] != 'interrupted':
        raise ValueError('actual interrupted owner receipt required')
    step = state['steps'][-1]
    if step['packet']['binding'] != step_binding:
        raise ValueError('late owner reply differs from its original step')
    disposition = state['interruption']
    if disposition['round_id'] is None:
        return None
    current = rounds(db, version, project)[disposition['round_id']]
    event = dict(op='late_owner_reply', round_id=current['round_id'], owner_work_id=owner_work_id,
                 step_binding=step_binding, ticket=step['ticket'], raw_hash=seal(step['raw']),
                 archive_binding=step['result_binding'])
    prior = current['late_owner_replies'].get(step_binding)
    if prior is not None:
        if any(prior[key] != value for key, value in event.items()):
            raise ValueError('conflicting late owner reply')
        return current
    _append(db, _subject(version, project), event)
    return rounds(db, version, project)[current['round_id']]


def record_review(db, version, project, round_id, owner_work_id, step_binding):
    """Read actual owner status; no caller-supplied acceptance or application."""
    with dispatch._write(db):
        current = rounds(db, version, project)[round_id]
        if current['interruption'] is not None:
            raise ValueError('interrupted round cannot apply a review')
        resolution = current['resolution_ready'] and current['ready_binding'] is None
        if current["ready_binding"] is None and not resolution:
            raise ValueError("all main replies are required before review")
        known = owner.require_known_result(db, version, owner_work_id, step_binding)
        packet = known["packet"]
        if resolution:
            raw=known['raw']
            value=raw.get('business_decision') if isinstance(raw,dict) else None
            if (packet['stage_origin']['stage']!='summary' or not isinstance(value,dict)
                    or value.get('next_step') not in ('ask_user','wait_material','stop_round')):
                raise ValueError('incomplete round cannot publish a plan or new assignment')
        owner.require_step(db, version, packet, current=False)
        items = packet["current_business_request"].get("evidence", {}).get("items", [])
        observed = {(item["task_id"], item.get("work_id")) for item in items
                    if not resolution or item.get('state')=='returned'}
        if resolution:
            scope=packet['current_business_request'].get('evidence',{}).get('review_scope',{})
            if (scope.get('mode')!='incomplete_resolution' or scope.get('round_id')!=round_id
                    or set(scope.get('stopped_task_ids',[]))!=set(current['stopped_slots'])
                    or {item['task_id'] for item in items}!=set(current['task_ids'])
                    or any(item.get('work_id') is not None or item.get('state')!='stopped'
                           for item in items if item['task_id'] in current['stopped_slots'])):
                raise ValueError('resolution must preserve exact stopped slots without invented work')
        evidence = packet['current_business_request'].get('evidence', {})
        if evidence.get('review_scope') and (
                evidence['review_scope']['round_id'] != round_id or
                observed != {(task, reply['work_id']) for task, reply in current['replies'].items()}):
            raise ValueError('owner decision must review exactly its current published round')
        if packet["project"] != project or not all(
                (task_id, reply["work_id"]) in observed for task_id, reply in current["replies"].items()):
            raise ValueError("owner decision did not review the exact complete round")
        phase = "returned"
        if known["status"] == "accepted":
            phase = "accepted"
            receipt = owner.require_result(db, version, owner_work_id, step_binding)
            application = receipt["application"]
            if application is not None:
                if receipt["output_kind"] == "assign_work":
                    assignment.require_application(db, version, receipt, application["binding"])
                elif receipt["output_kind"] == "business_decision" and packet["stage_origin"]["stage"] == "summary":
                    from . import team_dispatch_summary as summary
                    summary.require_owner_summary(db, version, application["binding"])
                elif receipt["output_kind"] == "review_work":
                    from . import team_work_review
                    team_work_review.require_application(db, version, receipt, application["binding"])
                    # The local review is valid business work, but reviewing a
                    # subset does not finish the whole research round. Keep its
                    # owner application and leave this round ready for full review.
                    if not _review_covers(current,receipt):
                        return current
                else:
                    raise ValueError("owner application is not a round review decision")
                phase = "applied"
        event = dict(op="resolution_review" if resolution else "review", round_id=round_id, owner_work_id=owner_work_id,
                     step_binding=step_binding, result_binding=known["result_binding"], phase=phase)
        prior = current["resolution_review"] if resolution else current["review"]
        if prior:
            if all(prior[key] == value for key, value in event.items()):
                return current
            if prior["phase"] == "applied" or prior["owner_work_id"] != owner_work_id:
                raise ValueError("applied round review is immutable")
            if prior["step_binding"] != step_binding:
                state = owner.replay(db, version, owner_work_id)
                steps = [step["packet"]["binding"] for step in state["steps"]]
                if steps.index(step_binding) <= steps.index(prior["step_binding"]):
                    raise ValueError("review repair must continue the same owner action")
        phases = ["returned", "accepted", "applied"]
        start = (phases.index(prior["phase"]) + 1
                 if prior and prior["step_binding"] == step_binding else 0)
        target = phases.index(phase)
        if start > target:
            raise ValueError("round review cannot regress its actual status")
        for next_phase in phases[start:target + 1]:
            _append(db, _subject(version, project), dict(event, phase=next_phase))
        return rounds(db, version, project)[round_id]


def record_interruption(db, version, project, *, metadata):
    """Record changed intent or user stop from actual metadata in a read snapshot."""
    if not metadata.in_transaction:
        raise ValueError('interruption requires a consistent metadata transaction')
    with dispatch._write(db):
        subject = _subject(version, project)
        latest = db.execute("SELECT binding,body,seq FROM specialist_rounds WHERE subject=? "
            "AND json_extract(body,'$.event.op')='publish' ORDER BY seq DESC LIMIT 1",
            (seal(subject),)).fetchone()
        if latest is None:
            return None
        publication = _exact_fact(latest, subject, 'publish')
        if latest_interruption(db, version, project) is None:
            review = db.execute("SELECT binding,body,seq FROM specialist_rounds WHERE subject=? "
                "AND json_extract(body,'$.event.op')='review' "
                "AND json_extract(body,'$.event.round_id')=? ORDER BY seq DESC LIMIT 1",
                (seal(subject), publication['round_id'])).fetchone()
            if review is not None:
                if review[2] <= latest[2]:
                    raise ValueError('round review precedes its publication')
                if _exact_fact(review, subject, 'review')['phase'] == 'applied':
                    return None
            original = db.execute('SELECT body FROM specialist_rounds WHERE subject=? AND binding=?',
                (seal(dispatch._subject(version)), publication['publication_binding'])).fetchone()
            if original is None:
                raise ValueError('round has no exact applied task publication')
            record = json.loads(original[0])
            if (seal(record) != publication['publication_binding']
                    or record['decision']['subject'] != dispatch._subject(version)):
                raise ValueError('round task publication original changed')
            source = record['event']
            if source['op'] not in ('primary_publication', assignment.ASSIGNMENT_EVENT):
                raise ValueError('round original is not a task publication')
            known = owner.require_known_result(db, version, source['owner_work_id'], source['owner_step_binding'])
            packet = known['packet']
            if packet['project'] != project or packet['version'] != version:
                raise ValueError('round owner packet belongs to another project or version')
            from .team_round_interruptions import intent_interruption
            if intent_interruption(metadata, project, packet['materials'].get('intent_confirmation')) is None:
                return None
        saved = list(rounds(db, version, project).values())
        if not saved:
            return None
        current = saved[-1]
        if current['interruption'] is not None or current['review'] and current['review']['phase'] == 'applied':
            return current
        publication, _ = _publication(db, version, project, current['publication_binding'])
        source = publication['event']
        known = owner.require_known_result(db, version, source['owner_work_id'], source['owner_step_binding'])
        packet = known['packet']
        from .team_round_interruptions import intent_interruption
        evidence = intent_interruption(metadata, project, packet['materials'].get('intent_confirmation'))
        if evidence is None:
            return current
        _append(db, _subject(version, project), dict(op='interruption', round_id=current['round_id'],
            unreceived_task_ids=current['unreceived_task_ids'], **evidence))
        return rounds(db, version, project)[current['round_id']]

