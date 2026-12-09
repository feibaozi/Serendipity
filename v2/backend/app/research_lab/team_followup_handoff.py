"""Public local-only pointers to actual followup receipts. No execution queue."""
from contextlib import closing
from copy import deepcopy
import getpass
import json
import logging
from pathlib import Path
import re
import sqlite3

from . import project_closure, specialist_rounds, team_dispatch_summary as summary, team_disposition
from .planning import canonical, seal


_KIND='local_followup'
_SUBJECT='team_local_followup_handoff'
_PERMISSION=dict(local_only=True,external_allowed=False,authorized_to_execute=False)


def _path(root,version):
    if not isinstance(version,str) or re.fullmatch('[a-f0-9]{64}',version) is None:
        raise ValueError('exact historical review version required')
    root=Path(root)
    path=root/('team-review-'+version+'.sqlite')
    if root.is_symlink() or path.is_symlink() or not path.is_file():
        raise FileNotFoundError('historical review journal unavailable')
    return path.resolve()


def _owned(root,project):
    path=Path(root)/'metadata.sqlite'
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError('local project unavailable')
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        project_closure._owner(db,project)
        return bool(project_closure._exists(db,'project_closures') and db.execute(
            'SELECT 1 FROM project_closures WHERE project_id=?',(project,)).fetchone())


def _subject(project,version,wake):
    return [_SUBJECT,project,version,wake]


def handoff_id(project,version,wake):
    """Stable local source identity, including before maintenance captures it."""
    return seal(_subject(project,version,wake))


def _consent(binding):
    base={'project','owner','scope','branch','ref','resume','value_hash','preview_hash'}
    extra=set(binding)-base
    allowed={'allow_local_lead','local_successor_rounds','allow_local_challenge'}
    if not base<=set(binding) or extra-allowed or set(binding['scope'])!={'expected_version','expected_summary','expected_decision'}:
        raise ValueError('local handoff has no exact original inbox binding')
    if ('allow_local_lead' in binding and binding['allow_local_lead'] is not True
            or 'local_successor_rounds' in binding and (type(binding['local_successor_rounds']) is not int or binding['local_successor_rounds']!=1)
            or 'allow_local_challenge' in binding and binding['allow_local_challenge'] is not True):
        raise ValueError('local handoff consent is not a frozen inbox variant')
    lead=binding.get('allow_local_lead') is True
    rounds=binding.get('local_successor_rounds',0)
    challenge=binding.get('allow_local_challenge') is True
    if rounds and not lead or challenge and rounds!=1:
        raise ValueError('local handoff has inconsistent original consent')
    return dict(allow_local_review=True,allow_local_lead=lead,local_successor_rounds=rounds,
        allow_local_challenge=challenge,**_PERMISSION)


def _returned(db,ticket,packet,model):
    rows=specialist_rounds.history(db,['team_followup',ticket])
    if not rows:
        return None
    operations=[row['event']['op'] for row in rows]
    valid=['ready','prepared','claimed','returned']
    if operations!=valid[:len(operations)] or len(operations)>len(valid):
        raise ValueError('local followup stage has an invalid receipt sequence')
    if operations[-1]!='returned':
        return None
    if (packet['external_allowed'] is not False or packet['authorized_to_execute'] is not False
            or any(set(row['event'])!={'op'} for row in rows[:-1]) or set(rows[-1]['event'])!={'op','reply'}):
        raise ValueError('local followup stage changed its original boundary')
    raw=rows[-1]['event']['reply']
    parsed=model.model_validate(raw).model_dump(exclude_none=True)
    if parsed!=raw or not parsed['reason'].strip():
        raise ValueError('local followup has no exact typed actual reply')
    return dict(ticket=ticket,receipt=rows[-1]['binding'],**parsed)


def _source(db,root,project,version,wake):
    from app.api import research_team_inbox as inbox,research_team_followup as follow
    _owned(root,project)
    matches=inbox._read(root,'wake=? AND project=? AND owner=?',(wake,project,getpass.getuser()))
    if len(matches)!=1:
        raise ValueError('local handoff has no exact original owned wake')
    record=matches[0]
    binding=json.loads(record['binding'])
    if seal(binding)!=wake or binding['project']!=project or binding['owner']!=record['owner']:
        raise ValueError('local handoff wake differs from its frozen source')
    consent=_consent(binding)
    scope=binding['scope']
    if scope['expected_version']!=version:
        raise ValueError('local handoff source belongs to another review version')
    saved_row=summary._saved(db,version,receipt=scope['expected_summary'])
    if saved_row is None:
        raise ValueError('local handoff original summary is missing')
    summary.require_owner_summary(db,version,saved_row['binding'])
    saved=dict(receipt=saved_row['binding'],**saved_row['event'])
    decisions=specialist_rounds.history(db,['team_disposition',project,version,saved['receipt']])
    if (len(decisions)!=1 or decisions[0]['binding']!=scope['expected_decision']
            or decisions[0]['event']!=team_disposition.summary_decision(project,version,saved)):
        raise ValueError('local handoff disposition differs from its actual saved summary')
    items={item['task_id']:item for item in saved['evidence']['items']}
    task=items.get(binding['branch'])
    gates=decisions[0]['event']['gates'].get(binding['branch'],{})
    resumes=specialist_rounds.history(db,['team_branch_resume',scope['expected_decision'],binding['branch']])
    if task is None or not task['work_id'] or len(resumes) not in (1,2):
        raise ValueError('local handoff requires the exact original branch supplement')
    original=resumes[0]['event']
    expected=dict(branch=binding['branch'],project=project,version=version,decision=scope['expected_decision'],
        prior_work=task['work_id'],ref=binding['ref'],value=original['value'],
        content_hash=team_disposition._content(original['value']),recheck=gates.get(binding['ref']),authorized_to_execute=False)
    if (resumes[0]['binding']!=binding['resume'] or original!=expected or binding['ref'] not in gates
            or len(resumes)==2 and resumes[1]['event']!=dict(op='consume',resume=binding['resume'])
            or seal(original['value'])!=binding['value_hash']):
        raise ValueError('local handoff supplement changed its task, content or consumption')
    from .team_peer_update_review import work_record
    actual=work_record(db,version,task['task_id'],task['work_id'])
    if actual['work']['role']!=task['role'] or actual['work']['raw']['receipt']['raw']!=task['reply']:
        raise ValueError('local handoff original work differs from its actual task receipt')
    works=list(follow._work(db,saved,project,version,scope['expected_decision']))
    work=next((item for item in works if item['packet']['branch']==binding['branch'] and item['packet']['resume']==binding['resume']),None)
    if work is None or work['ticket']!=seal(['local_team_followup',work['packet']]):
        raise ValueError('local handoff specialist ticket has no exact source packet')
    specialist=_returned(db,work['ticket'],work['packet'],follow.Review)
    if specialist is None:
        return None
    if len(resumes)!=2:
        raise ValueError('returned local handoff did not consume its exact supplement')
    if specialist['ref']!=binding['ref']:
        raise ValueError('local handoff specialist addressed another supplement')
    local_lead=work['lead']
    lead=None
    if local_lead is not None:
        if local_lead['ticket']!=seal(['local_team_followup_lead',local_lead['packet']]):
            raise ValueError('local handoff lead ticket has no exact original packet')
        lead=_returned(db,local_lead['ticket'],local_lead['packet'],follow.LeadReview)
        if lead is not None and (not consent['allow_local_lead'] or lead['specialist_receipt']!=specialist['receipt']):
            raise ValueError('local lead reply is outside its actual consent or specialist receipt')
    successor=_successor(db,work,binding,consent) if lead is not None else None
    pointer=lambda value: {key:value[key] for key in ('ticket','receipt')} if value is not None else None
    event=dict(op='capture',source_kind=_KIND,handoff_id=seal(_subject(project,version,wake)),
        project_id=project,review_version=version,wake=wake,summary_receipt=saved['receipt'],
        disposition_binding=scope['expected_decision'],task_id=task['task_id'],role=task['role'],
        prior_work=task['work_id'],resume=binding['resume'],ref=binding['ref'],value_hash=binding['value_hash'],
        specialist=pointer(specialist),lead=pointer(lead),successor=successor['pointers'] if successor else None,consent=consent)
    return dict(event=event,specialist=specialist,lead=lead,successor=successor['view'] if successor else None,
        packet=work['packet'],binding=binding)


def _successor(db,work,binding,consent):
    from app.api import research_team_successor as successor
    lead=work['lead']
    rows=specialist_rounds.history(db,['team_successor',lead['receipt']])
    if not rows:
        return None
    if (lead['reply']['next_step']!='targeted_review'
            or rows[0]['event']['parent']!=lead['receipt'] or rows[0]['event']['branch']!=binding['branch']):
        raise ValueError('local successor is outside its exact original consent')
    if len(rows)<3 or rows[2]['event']['op']!='returned':
        return None
    if consent['local_successor_rounds']!=1:
        raise ValueError('returned local successor has no original execution consent')
    _successor_origin(work,rows,successor)
    rows=rows[:5] if len(rows)==5 and rows[4]['event']['op']=='returned' else rows[:3]
    # Completed successor stages need their independent original packet chain.
    if len(rows)>1 and rows[1]['event'].get('stage')=='independent_challenge':
        return _challenge(db,work,rows,consent)
    return _targeted(db,work,rows,successor)


def _successor_origin(work,rows,successor):
    p,lead=work['packet'],work['lead']
    target=successor.Target.model_validate(lead['reply']['target']).model_dump()
    evidence=dict(version=p['version'],summary=p['summary'],parent_decision=p['decision'],
        branch_work={key:item['work_id'] for key,item in lead['packet']['branches'].items()},resume=p['resume'],
        material_hash=seal(p['value']),specialist_receipt=work['receipt'])
    no_progress=((target['basis']=='conflict' and work['reply']['outcome']=='maintain')
        or successor._norm(target['prior_quote'])==successor._norm(target['supplement_quote'])
        or successor._norm(target['if_confirmed'])==successor._norm(target['if_refuted'])
        or successor._norm(target['check']) in {successor._norm(text) for text in [p['assignment'],*p['recheck']]})
    if (target['prior_work']!=p['prior_work'] or not any(target['prior_quote'] in text for text in successor._texts(p['prior_reply']))
            or target['supplement_quote'] not in p['value'] or rows[0]['event']!=dict(parent=lead['receipt'],branch=p['branch'],
                evidence=evidence,evidence_version=seal(evidence),target=target,stop_reason='no_progress' if no_progress else None)):
        raise ValueError('local successor root differs from its actual typed lead proposal')


def _targeted(db,work,rows,successor):
    if [row['event'].get('op','origin') for row in rows]!=['origin','claim','returned'][:len(rows)] and len(rows)!=5:
        raise ValueError('local targeted successor has an invalid stage chain')
    first=rows[0]['event']
    target=successor.Target.model_validate(first['target']).model_dump()
    p,lead=work['packet'],work['lead']
    if (target!=lead['reply']['target'] or target['prior_work']!=p['prior_work']
            or not any(target['prior_quote'] in text for text in successor._texts(p['prior_reply']))
            or target['supplement_quote'] not in p['value']):
        raise ValueError('local successor target differs from its actual sources')
    evidence=dict(version=p['version'],summary=p['summary'],parent_decision=p['decision'],
        branch_work={key:item['work_id'] for key,item in lead['packet']['branches'].items()},resume=p['resume'],
        material_hash=seal(p['value']),specialist_receipt=work['receipt'])
    no_progress=((target['basis']=='conflict' and work['reply']['outcome']=='maintain')
        or successor._norm(target['prior_quote'])==successor._norm(target['supplement_quote'])
        or successor._norm(target['if_confirmed'])==successor._norm(target['if_refuted'])
        or successor._norm(target['check']) in {successor._norm(text) for text in [p['assignment'],*p['recheck']]})
    if first!=dict(parent=lead['receipt'],branch=p['branch'],evidence=evidence,evidence_version=seal(evidence),
        target=target,stop_reason='no_progress' if no_progress else None) or no_progress:
        raise ValueError('local successor origin differs from the actual bound proposal')
    packet=dict(project=p['project'],version=p['version'],question=p['question'],role=p['role'],
        minimum_delivery=lead['packet']['minimum_delivery'],affected_branch=p['branch'],affected_role=p['role'],
        parent_receipt=lead['receipt'],decision=rows[0]['binding'],evidence_version=first['evidence_version'],target=target,
        external_allowed=False,authorized_to_execute=False,stage='targeted_review',prior_work=p['prior_work'],prior_reply=p['prior_reply'],
        ref=p['ref'],value=p['value'],prior_review=work['reply'])
    if rows[1]['event']!=dict(op='claim',role=p['role'],packet_hash=seal(packet)):
        raise ValueError('local successor specialist claim has a different actual packet')
    finding=successor.Finding.model_validate(rows[2]['event']['reply']).model_dump()
    if rows[2]['event']!=dict(op='returned',ticket=rows[1]['binding'],reply=finding) or finding['ticket']!=rows[1]['binding']:
        raise ValueError('local successor finding cites a different actual claim')
    branch=dict(finding,receipt=rows[2]['binding'])
    result=None
    if len(rows)==5:
        packet=dict(project=p['project'],version=p['version'],question=p['question'],role='lead',
            minimum_delivery=lead['packet']['minimum_delivery'],affected_branch=p['branch'],affected_role=p['role'],
            parent_receipt=lead['receipt'],decision=rows[0]['binding'],evidence_version=seal([first['evidence_version'],rows[2]['binding']]),
            target=target,external_allowed=False,authorized_to_execute=False,stage='targeted_review',
            parent_evidence=lead['packet'],parent_reply=lead['reply'],specialist_receipt=rows[2]['binding'],specialist_reply=finding)
        if rows[3]['event']!=dict(op='claim',role='lead',packet_hash=seal(packet)):
            raise ValueError('local successor lead claim has a different actual packet')
        reply=successor.Disposition.model_validate(rows[4]['event']['reply']).model_dump()
        if (reply['specialist_receipt']!=rows[2]['binding'] or rows[4]['event']!=dict(op='returned',ticket=rows[3]['binding'],reply=reply,evidence_version=packet['evidence_version'])):
            raise ValueError('local successor disposition cites a different actual finding')
        result=dict(ticket=rows[3]['binding'],receipt=rows[4]['binding'],**reply)
    return dict(pointers=dict(kind='targeted_review',specialist=dict(ticket=branch['ticket'],receipt=branch['receipt']),
        lead={key:result[key] for key in ('ticket','receipt')} if result else None),view=dict(kind='targeted_review',
            receipt=result['receipt'] if result else branch['receipt'],specialist=branch,lead=result))


def _challenge(db,work,rows,consent):
    if not consent['allow_local_challenge']:
        raise ValueError('local challenge has no original permission')
    from app.api import research_team_challenge as challenge
    from . import team_dispatch as dispatch,team_workspace as ws,team_workspace_roles as roles
    from .specialist_skills import prepare_skill_messages,read_skill_reply
    if len(rows) not in (3,5) or [row['event'].get('op','origin') for row in rows]!=['origin','claim','returned','claim','returned'][:len(rows)]:
        raise ValueError('local challenge successor has an invalid stage chain')
    p,lead=work['packet'],work['lead']
    records=specialist_rounds.history(db,['team_k4_challenge',p['project'],p['version'],lead['receipt']])
    if len(records) not in (3,4) or [row['event'].get('op','origin') for row in records]!=['origin','claimed','reviewed','disposed'][:len(records)]:
        raise ValueError('local challenge has no exact actual work and review')
    ticket=records[0]['binding']
    origin=records[0]['event']
    if (origin['parent']!=lead['receipt'] or origin['branch']!=p['branch'] or origin['prior_work']!=p['prior_work']
            or rows[1]['event']['challenge_ticket']!=ticket):
        raise ValueError('local challenge belongs to another actual parent work')
    sent=dispatch._sent(dispatch._history(db,p['version']),p['branch'])
    documents={'source:'+key:value for key,value in sent['task']['materials'].items() if key!='_question'}
    documents.update(supplement=p['value'],prior_reply=canonical(p['prior_reply']))
    claim,observation=[challenge.Passage.model_validate(origin[key]) for key in ('claim','observation')]
    for passage in (claim,observation):
        text=documents.get(passage.ref)
        if text is None or seal(text)!=passage.digest or not text.startswith(passage.quote,passage.start):
            raise ValueError('local challenge passage has no exact actual source')
    if (claim.kind!='claim' or observation.kind!='observation' or observation.ref=='prior_reply'
            or claim.origin==observation.origin or claim.comparison!=observation.comparison
            or challenge._norm(claim.quote)==challenge._norm(observation.quote) or challenge._norm(claim.value)==challenge._norm(observation.value)
            or observation.ref=='supplement' and p['ref']=='user_answer'
            or claim.digest==observation.digest and claim.start<observation.start+len(observation.quote)
                and observation.start<claim.start+len(claim.quote)):
        raise ValueError('local challenge does not have independent original evidence')
    task,request=records[1]['event']['task'],records[1]['event']['request']
    packet,_=roles._packet(db,task,(),None)
    actual_request=dict(prepare_skill_messages(packet,('K4',)),external_allowed=False,authorized_to_execute=False)
    if (request!=actual_request or task['project']!='k4:'+ticket or task['role']!='challenge'
            or rows[1]['event']!=dict(op='claim',role='challenge',stage='independent_challenge',challenge_ticket=ticket,
                packet_hash=seal(dict(stage='independent_challenge',**request)))):
        raise ValueError('local challenge claim differs from its actual local wire')
    notebook=ws.view(db,'k4:'+ticket)
    works=[value for value in notebook['work'].values() if value['packet']==task]
    if len(works)!=1:
        raise ValueError('local challenge has no unique original workspace work')
    actual=works[0]
    raw=actual['raw']['receipt']['raw']
    parsed=challenge.Challenge.model_validate(raw)
    read_skill_reply(packet,('K4',),reserved_binding=request['binding'],sent_messages=request['messages'],raw=raw)
    review=records[2]['event']['review']
    if (records[2]['event']['hash']!=seal(raw) or parsed.verdict!=records[2]['event']['verdict']
            or parsed.claim_ref!='claim' or parsed.quote!=claim.quote
            or parsed.basis and (parsed.basis.ref!='observation' or parsed.basis.quote!=observation.quote)
            or review['project']!='k4:'+ticket or review['binding']!=seal({key:value for key,value in review.items() if key!='binding'})
            or len(review['changes'])!=1 or review['changes'][0]['work_id']!=actual['id']
            or rows[2]['event']!=dict(op='returned',review_binding=review['binding'])):
        raise ValueError('local challenge return differs from its original role receipt')
    branch=dict(ticket=rows[1]['binding'],receipt=rows[2]['binding'],work_id=actual['id'],verdict=parsed.verdict)
    result=None
    if len(rows)==5:
        if len(records)!=4:
            raise ValueError('local challenge disposition has no original workspace application')
        packet=dict(stage='independent_disposition',review=review,external_allowed=False,authorized_to_execute=False)
        if rows[3]['event']!=dict(op='claim',role='lead',stage='independent_disposition',challenge_ticket=ticket,packet_hash=seal(packet)):
            raise ValueError('local challenge lead claim differs from its actual review')
        original=records[3]['event']['result']
        decisions=specialist_rounds.history(db,ws._subject('k4:'+ticket))
        applied=next((row for row in decisions if row['binding']==original['receipt']),None)
        if (applied is None or applied['event']['op']!='decision' or applied['event']['work_id']!=actual['id']
                or applied['event']['outcome']!=original['outcome'] or original['verdict']!=parsed.verdict
                or original['parent']!=lead['receipt'] or original['prior_work']!=p['prior_work']
                or original['quote']!=claim.quote or original['external_allowed'] is not False or original['authorized_to_execute'] is not False
                or rows[4]['event']!=dict(op='returned',reply=dict(original,specialist_receipt=records[2]['binding']),
                    evidence_version=seal([rows[0]['event']['evidence_version'],records[2]['binding']]))):
            raise ValueError('local challenge final disposition differs from its actual decision receipt')
        groups=specialist_rounds.history(db,['team-workspace-lead','k4:'+ticket,review['parent']])
        if len(groups)!=1 or groups[0]['event']['preview']!=seal(review) or groups[0]['event']['receipt']!=applied['binding']:
            raise ValueError('local challenge decision is not paired with its actual review group')
        result=dict(rows[4]['event']['reply'])
        result['decision_receipt']=result.pop('receipt')
        result.update(ticket=rows[3]['binding'],receipt=rows[4]['binding'])
    return dict(pointers=dict(kind='independent_challenge',specialist={key:branch[key] for key in ('ticket','receipt')},
        lead={key:result[key] for key in ('ticket','receipt')} if result else None),view=dict(kind='independent_challenge',
            receipt=result['receipt'] if result else branch['receipt'],specialist=branch,lead=result))


def _historical(db,root,project,version,binding):
    matches=[]
    for text, in db.execute('SELECT body FROM specialist_rounds WHERE binding=?',(binding,)):
        body=json.loads(text)
        subject=body['decision']['subject']
        if len(subject)==4 and subject[:3]==[_SUBJECT,project,version]:
            matches=[row for row in specialist_rounds.history(db,subject) if row['binding']==binding]
    if len(matches)!=1:
        raise ValueError('local handoff has no exact historical capture')
    row=matches[0]
    source=_source(db,root,project,version,row['event']['wake'])
    if source is None:
        raise ValueError('local handoff has no completed actual local receipt')
    # Later permitted stages may have completed; each older capture keeps its own exact pointers.
    event=deepcopy(source['event'])
    for stage in ('lead','successor'):
        if row['event'][stage] is None:
            event[stage]=None
            source[stage]=None
    if row['event']['successor'] is not None and row['event']['successor']['lead'] is None:
        event['successor']['lead']=None
        source['successor']['lead']=None
        source['successor']['receipt']=source['successor']['specialist']['receipt']
    if row['event']!=event:
        raise ValueError('local handoff capture differs from its original source or consent')
    source['event']=event
    return dict(row=row,source=source)


def require_handoff(root,project,version,binding):
    _owned(root,project)
    with closing(sqlite3.connect(_path(root,version).as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        return _historical(db,root,project,version,binding)


def _current(db,root,project,version,receipt):
    from app.api.research_team_round import context
    try:
        if _owned(root,project) or context(root,project)[2]!=version:
            return False
        saved=summary.status(db,version)
        return saved['state']=='summarized' and saved['receipt']==receipt
    except (ValueError,KeyError,TypeError,FileNotFoundError,PermissionError):
        return False


def project_view(db,root,project,version):
    """Read on the caller's review snapshot; this is never an external model input."""
    _owned(root,project)
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
        return []
    subjects=[]
    for body in specialist_rounds.subject_heads(db, _SUBJECT, project, version):
        subject=body['decision']['subject']
        if len(subject)==4:
            subjects.append(subject)
    result=[]
    for subject in subjects:
        raw=db.execute('SELECT binding,body FROM specialist_rounds WHERE subject=? ORDER BY seq DESC LIMIT 1',(seal(subject),)).fetchone()
        binding,text=raw
        body=json.loads(text)
        if seal(body)!=binding or body['decision']['subject']!=subject:
            continue  # Unverifiable namespace data cannot establish even a public identity.
        base=dict(binding=binding,handoff_id=seal(subject),project_id=project,review_version=version,
            source_kind=_KIND,permission=deepcopy(_PERMISSION),effective_summary=False,source_current=False)
        try:
            verified=_historical(db,root,project,version,binding)
        except (ValueError,KeyError,IndexError,TypeError,FileNotFoundError,PermissionError,sqlite3.Error):
            result.append(dict(base,state='unverified',reason='source_unverified'))
            continue
        event,source=verified['row']['event'],verified['source']
        result.append(dict(base,state='verified',wake=event['wake'],summary_receipt=event['summary_receipt'],
            task_id=event['task_id'],role=event['role'],specialist=source['specialist'],lead=source['lead'],successor=source['successor'],
            source_current=_current(db,root,project,version,event['summary_receipt'])))
    return result


def view(root,project,version):
    _owned(root,project)
    with closing(sqlite3.connect(_path(root,version).as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        return project_view(db,root,project,version)


def reconcile(root):
    """Append source pointers only; never call a reviewer or create another queue."""
    from app.api import research_team_inbox as inbox
    changed=False
    for wake in inbox._read(root,'owner=? ORDER BY rowid',(getpass.getuser(),)):
        try:
            binding=json.loads(wake['binding'])
            project,version=wake['project'],binding['scope']['expected_version']
            if _owned(root,project):
                continue
            with closing(sqlite3.connect(_path(root,version))) as db:
                db.execute('BEGIN IMMEDIATE')
                with project_closure._transaction(root) as meta:
                    project_closure.require_open(meta,project)
                    source=_source(db,root,project,version,wake['wake'])
                    if source is None:
                        continue
                    subject=_subject(project,version,wake['wake'])
                    rows=specialist_rounds.history(db,subject)
                    if not rows or rows[-1]['event']!=source['event']:
                        team_disposition._append(db,subject,rows,source['event'])
                        db.commit()
                        changed=True
        except (ValueError,KeyError,IndexError,TypeError,FileNotFoundError,PermissionError,sqlite3.Error):
            logging.getLogger(__name__).warning('Local followup handoff source could not be verified')
    return changed
