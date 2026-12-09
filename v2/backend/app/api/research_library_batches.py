"""Adapt explicit library batches to existing local tools and team job coordinators."""
from contextlib import closing, contextmanager
from contextvars import ContextVar
import sqlite3
from app.research_lab import library_batch as batches, library_metadata, library_qualification as q
from app.research_lab import intraday_reads, team_dispatch
from app.research_lab.planning import seal
from . import research_team_round as review

_defer_inline=ContextVar("batch_stage_already_advanced",default=False)

@contextmanager
def defer_inline_stage():
    token=_defer_inline.set(True)
    try:yield
    finally:_defer_inline.reset(token)


def _source_identity(spec):
    detail=library_metadata.discover(spec['source']['candidate_id'])
    return dict(catalogue_version=detail['catalogue_version'],item_hash=seal(detail['item']))


def _advance(root,db,batch_id):
    from app.research_lab import library_batch_metrics
    measured={}
    try:
        with library_batch_metrics.capture(measured):return _advance_once(root,db,batch_id)
    except OSError as error:
        raise review.RoleReceiptPending('original library batch action requires reconciliation') from error
    finally:
        if measured.get('stage'):
            with db,team_dispatch._write(db):
                batches._append(db,batch_id,dict(op='batch_stage_io',metrics=measured))


def _advance_once(root,db,batch_id):
    from . import research_team_tools as tools
    current=batches.plan(db,batch_id)
    context=current['context'];scope=context['scope'];parent=context['action']
    if review.context(root,scope['project'])[2]!=scope['review_version']:
        raise ValueError('library batch review no longer current')
    if tools._target(db,scope['review_version'],parent['task_id'],parent['request_binding'])!=context['subject']:
        raise ValueError('library batch original task changed')
    if current['generation'] and not current['generation']['complete'] and (current['control']=='active' or current['generation'].get('reading_group') is not None):
        from app.research_lab import library_batch_selection, library_batch_metrics
        library_batch_metrics.action('generation')
        try:
            if _source_identity(current['spec'])!=current['source_identity']:
                raise ValueError('library batch source version changed')
            return library_batch_selection.advance(root,db,batch_id)
        except (PermissionError,ValueError,FileNotFoundError) as error:
            with db,team_dispatch._write(db):
                current=batches.plan(db,batch_id)
                partial=isinstance(error,library_batch_selection.Partial)
                if current['control']=='active':
                    current['control']='active' if partial and current['spec']['on_partial']=='skip' else 'paused'
                current['generation']['reading_group']=None
                if partial and current['spec']['on_partial']=='skip':
                    current['generation']['complete']=True;current['generation']['phase']='partial'
                current['generation']['issue']=error.code if partial else 'generation_permission_or_source_not_current'
                batches._save_plan(db,current,dict(op='generation_blocked',code=current['generation']['issue']))
            return True
    with db,team_dispatch._write(db):
        action=batches.next_action(db,batch_id)
    if action is None:return False
    from app.research_lab import library_batch_metrics
    library_batch_metrics.action(action['stage'],action['action_id'])
    p=action['plan'];context=p['context'];scope=context['scope'];parent=context['action']
    # Identity is always checked against the current dispatch, never a caller task hint.
    if review.context(root,scope['project'])[2]!=scope['review_version']:
        raise ValueError('library batch review no longer current')
    if tools._target(db,scope['review_version'],parent['task_id'],parent['request_binding'])!=context['subject']:
        raise ValueError('library batch original task changed')
    try:
        with intraday_reads.chain_budget.connection(root) as ledger:
            q.check_local_read(root,ledger,scope)
        if _source_identity(p['spec'])!=p['source_identity']:
            raise ValueError('library batch source version changed')
        for receipt in batches.successful_receipts(db,action['part']):
            tools.require_current_result(root,scope,receipt['result'])
        stage_action=dict(parent,action_id=action['action_id'])
        history=[dict(binding=r['binding'],event=dict(op='result',result=r['result'])) for r in batches.successful_receipts(db,action['part'])]
        result=tools._perform(root,scope,context['subject'][2],dict(intent=action['intent'],purpose='Execute author selected batch stage'),(),{},tool_history=history,action=stage_action)
    except review.RoleReceiptPending:
        raise
    except PermissionError:
        result=dict(status='rejected',code='local_research_permission_unavailable')
    except (ValueError,FileNotFoundError) as error:
        # Reuse the ordinary tool's exact allowlisted diagnostics; never echo arbitrary errors.
        reason=str(error)
        code=tools.QUALIFICATION_DIAGNOSTICS.get(reason) or tools.KEY_DIAGNOSTIC_ERRORS.get(reason)
        result=dict(status='rejected',code=code or 'source_or_registration_not_current')
    except OSError:
        # An uncertain local write is reconciled using its same durable child request.
        raise review.RoleReceiptPending('original batch stage requires reconciliation')
    with db,team_dispatch._write(db):
        batches.record_result(db,batch_id,action,result)
    return True


def start_or_result(root,db,*,scope,subject,action,spec):
    # Parent accept already owns this action lock; every child is serialized under it.
    spec=batches.Batch.model_validate(spec)
    existing=None
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='library_batches'").fetchone():
        if db.execute('SELECT 1 FROM library_batches WHERE batch_id=?',(action['action_id'],)).fetchone():
            existing=batches.plan(db,action['action_id'])
    identity=existing['source_identity'] if existing else _source_identity(spec.model_dump(mode='json'))
    with db,team_dispatch._write(db):
        batch_id=batches.start(db,context=dict(scope=scope,subject=subject,action=action),
            parent_request_binding=action['action_id'],spec=spec,source_identity=identity)
    result=batches.summary(db,batch_id)
    if result['status']!='pending':
        with db,team_dispatch._write(db):return batches.publish(db,batch_id,action['action_id'])
    if not _defer_inline.get():
        _advance(root,db,batch_id)
    result=batches.summary(db,batch_id)
    if result['status']=='pending':
        raise review.RoleReceiptPending('local library batch pending')
    with db,team_dispatch._write(db):return batches.publish(db,batch_id,action['action_id'])


def advance_job_batches(root,job):
    """One bounded local stage in a pre-existing, exclusively claimed team job."""
    from .research_team_worker import _consumer_lock
    _,_,version,path=review.context(root,job['project_id'])
    if version!=job['review_version'] or not path.exists():return False
    with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db:
        if not batches.index_available(db):return False
        ids=batches.plan_ids(db,version,job=job)
        for batch_id in ids:
            try:
                p=batches.plan(db,batch_id)
            except batches.RepairRequired as error:
                from .research_team_worker import _record_wake_diagnostic
                _record_wake_diagnostic(root,job,'library_batch:'+batch_id,error)
                continue
            if (p['context']['scope']['project']!=job['project_id']
                    or p['context']['scope']['chain']!=job['chain_id']
                    or p['context']['scope']['round_number']!=job['round_number']):continue
            if batches.summary(db,batch_id)['status']!='pending':continue
            with _consumer_lock(root,'team-tool-action-'+batch_id+'.sqlite') as acquired:
                if not acquired:continue
                return _advance(root,db,batch_id)
    return False


def require_current_result(root,scope,result):
    """Authenticate a safe historical summary; it conveys no current data access."""
    if result.get('status') in ('rejected','unknown','missing'):return
    project=result['project_id']
    if scope.get('project',project)!=project:
        raise ValueError('library batch belongs to another project')
    _,_,version,path=review.context(root,project)
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        p=batches.plan(db,result['batch_id'])
        original=p['context']['scope']
        if version!=original['review_version'] or any(scope[k]!=original[k] for k in ('project','chain','round_number','review_version') if k in scope):
            raise ValueError('library batch research scope changed')
        batches.verify_publication(db,result)
        # The public result contains only execution counts and safe diagnostics.
        # Reusing a child qualification/registration/inspection still goes through
        # the ordinary current guards in _advance and the corresponding data tool.


def _author_result(db,scope,subject,action,ref):
    from . import research_team_tools as tools
    event=tools.validate_source(db,scope['review_version'],ref)
    if (event['task_id']!=action['task_id'] or event['request_binding']!=action['request_binding']
            or event['role']!=subject[2]):raise ValueError('library batch control belongs to another task')
    result=__import__('json').loads(event['value'])
    if result.get('operation') not in ('library_batch','library_batch_control'):raise ValueError('batch control requires a public batch result')
    batches.verify_publication(db,result)
    p=batches.plan(db,result['batch_id'])
    if (p['context']['scope']!=scope or p['context']['subject']!=subject
            or p['context']['action']['task_id']!=action['task_id']):raise ValueError('library batch control scope changed')
    return result


def control_or_result(root,db,*,scope,subject,action,spec):
    from . import research_team_tools as tools
    intent=batches.Control.model_validate(spec)
    saved=db.execute('SELECT batch_id,result FROM library_batch_handles WHERE handle_id=?',(action['action_id'],)).fetchone()
    prepared=[];identity=None;original=None
    if not saved:
        original=_author_result(db,scope,subject,action,intent.batch_ref)
        if intent.action=='replace':
            # Fingerprints and actual data-authority checks happen outside the team write lock.
            replacement=intent.replacement;identity=_source_identity(replacement.model_dump(mode='json'))
            if intent.reuse_parts and replacement.parts is None:raise ValueError('library batch generated replacement reuse requires explicit target parts')
            targets=set()
            for choice in intent.reuse_parts:
                if choice.target_ordinal in targets or choice.target_ordinal>=len(replacement.parts):raise ValueError('library batch reuse target invalid')
                targets.add(choice.target_ordinal)
                source=_author_result(db,scope,subject,action,choice.batch_ref)
                old=batches.part(db,source['batch_id'],choice.ordinal)
                wanted=batches.part_identity(replacement.qualification(replacement.parts[choice.target_ordinal]))
                if old['state']!='completed' or old['identity']!=wanted:raise ValueError('library batch reuse requires an exact complete whole part')
                if batches.plan(db,source['batch_id'])['source_identity']!=identity:raise ValueError('library batch reuse source changed')
                receipts=batches.successful_receipts(db,old)
                for item in receipts:tools.require_current_result(root,scope,item['result'])
                qualified=next(r['result'] for r in receipts if r['stage']=='qualification')
                if batches.condition_issue(qualified,replacement.adoption.model_dump()):raise ValueError('library batch reuse conditions not met')
                prepared.append((choice,source['batch_id'],old))
    with db,team_dispatch._write(db):
        row=db.execute('SELECT batch_id,result FROM library_batch_handles WHERE handle_id=?',(action['action_id'],)).fetchone()
        if row:
            batch_id=row[0]
            if row[1] is not None:return __import__('json').loads(row[1])
        else:
            batch_id=original['batch_id']
            if batches.state_hash(db,batch_id)!=original['state_hash']:
                db.execute('INSERT INTO library_batch_handles VALUES(?,?,NULL)',(action['action_id'],batch_id))
                current=batches.summary(db,batch_id)
                fresh=dict(current,operation='library_batch_control',status='conflict',code='batch_state_changed',
                    previous_status=original['status'],current_status=current['status'],reason='Review the current execution and control facts before another business decision.')
                return batches.publish_snapshot(db,batch_id,action['action_id'],fresh)
            if intent.action=='replace':
                new_id=batches.start(db,context=dict(scope=scope,subject=subject,action=action),parent_request_binding=action['action_id'],
                    spec=intent.replacement,source_identity=identity)
                for choice,source_batch,old in prepared:
                    current=batches.part(db,source_batch,choice.ordinal)
                    if current!=old:raise ValueError('library batch reuse facts changed')
                    new=batches.part(db,new_id,choice.target_ordinal)
                    new['successful_stages']=dict(old['successful_stages']);new['state']='completed';new['reused']=True;new['matching_rows']=old['matching_rows']
                    batches._save_part(db,new_id,new,dict(op='explicit_reuse',source_batch=source_batch,source_ordinal=choice.ordinal,request_id=action['action_id']))
                batches.control(db,batch_id,expected_state=original['state_hash'],action='replace',reason=intent.reason,request_id=action['action_id'])
                batch_id=new_id
            else:
                batches.control(db,batch_id,expected_state=original['state_hash'],action=intent.action,reason=intent.reason,request_id=action['action_id'],retry_parts=intent.retry_parts)
                db.execute('INSERT INTO library_batch_handles VALUES(?,?,NULL)',(action['action_id'],batch_id))
    result=batches.summary(db,batch_id)
    if result['status']=='pending' and not _defer_inline.get():
        if batch_id==action['action_id']:_advance(root,db,batch_id)
        else:
            from .research_team_worker import _consumer_lock
            with _consumer_lock(root,'team-tool-action-'+batch_id+'.sqlite') as acquired:
                if acquired:_advance(root,db,batch_id)
    with db,team_dispatch._write(db):result=batches.publish(db,batch_id,action['action_id'],operation='library_batch_control')
    if result['status']=='pending':raise review.RoleReceiptPending('local controlled library batch pending')
    return result


def handle_wake_token(db,handle_id):
    row=db.execute('SELECT batch_id FROM library_batch_handles WHERE handle_id=?',(handle_id,)).fetchone()
    return batches.wake_token(db,row[0]) if row else seal(['library_batch_control_start',handle_id])


def _user_batch(root,db,project,batch_id,owner):
    from . import research_team_tools as tools
    p=batches.plan(db,batch_id);scope=p['context']['scope'];action=p['context']['action']
    if scope['project']!=project or review.context(root,project)[2]!=scope['review_version']:raise ValueError('library batch project changed')
    if tools._target(db,scope['review_version'],action['task_id'],action['request_binding'])!=p['context']['subject']:raise ValueError('library batch task changed')
    with intraday_reads.chain_budget.connection(root) as ledger:
        budget=intraday_reads.chain_budget
        budget.require_binding(ledger,project,scope['chain'],scope['round_number'])
        chain=budget._document(ledger,scope['chain'])
        if chain['owner']!=owner or not chain.get('team_authorization'):raise PermissionError('research chain owner required')
    return p


def user_status(root,project,batch_id):
    import getpass
    path=review.context(root,project)[3]
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        _user_batch(root,db,project,batch_id,getpass.getuser())
        return batches.summary(db,batch_id)


def user_control(root,project,batch_id,body,*,owner):
    path=review.context(root,project)[3]
    with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db,db,team_dispatch._write(db):
        p=_user_batch(root,db,project,batch_id,owner)
        if p['context']['scope']['review_version']!=body['review_version'] or p['context']['action']['task_id']!=body['task_id'] or p['version']!=body['expected_version']:
            raise ValueError('library batch user control scope changed')
        db.execute('CREATE TABLE IF NOT EXISTS library_batch_user_controls(batch_id TEXT NOT NULL,request_id TEXT NOT NULL,body_hash TEXT NOT NULL,result TEXT NOT NULL,PRIMARY KEY(batch_id,request_id))')
        saved=db.execute('SELECT body_hash,result FROM library_batch_user_controls WHERE batch_id=? AND request_id=?',(batch_id,body['request_id'])).fetchone()
        if saved:
            if saved[0]!=seal(body):raise ValueError('library batch control request identity changed')
            return __import__('json').loads(saved[1])
        batches.control(db,batch_id,expected_state=body['state_hash'],action=body['action'],reason=body['reason'],request_id=body['request_id'])
        result=batches.summary(db,batch_id)
        batches._append(db,batch_id,dict(op='user_control',owner=owner,body=body,result=result))
        db.execute('INSERT INTO library_batch_user_controls VALUES(?,?,?,?)',(batch_id,body['request_id'],seal(body),__import__('json').dumps(result)))
        return result
