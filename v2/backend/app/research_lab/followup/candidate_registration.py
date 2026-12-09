"""Trusted local candidate registration and explicitly sourced human parameters."""
import json
from datetime import datetime, timezone

from ..planning import canonical, seal
from ..understanding_v2 import compile_proposal, parse_proposal

ORIGIN = 'human_candidate_parameters_v1'


def register(flow, candidate, *, expected_hash, dataset_id, expected_source_hash):
    body = {k:v for k,v in candidate.items() if k != 'candidate_hash'}
    if candidate['candidate_hash'] != expected_hash or seal(body) != expected_hash:
        raise ValueError('candidate changed')
    if (candidate['authorized_to_execute'] or candidate['approval_id'] is not None
            or candidate['execution_spec'] is not None or any(candidate['budget'].values())):
        raise ValueError('candidate must have no execution rights')
    if candidate['semantic_review']['accepted_by'] != flow.owner:
        raise PermissionError('candidate reviewer mismatch')
    source = flow._source(dataset_id)
    if seal(source.model_dump()) != expected_source_hash or not source.research_allowed:
        raise ValueError('selected source changed or not allowed')
    # Identity follows business intent, not reviewer or parameter revision.
    project = seal(dict(candidate_key=candidate['candidate_key'], owner=flow.owner))[:32]
    session = dict(project_id=project, original_text=candidate['question'], dataset_id=dataset_id,
                   epoch=0, answers=[], status='clarifying', proposal_id=None, plan=None)
    record = dict(candidate=candidate, dataset_id=dataset_id, source_hash=expected_source_hash)
    with flow._write(), flow.ws.connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS next_plan_candidates (
            project_id TEXT PRIMARY KEY, owner TEXT NOT NULL, document TEXT NOT NULL)""")
        old = conn.execute('SELECT * FROM next_plan_candidates WHERE project_id=?',(project,)).fetchone()
        if old:
            if old['owner'] != flow.owner or json.loads(old['document']) != record:
                raise ValueError('registered candidate changed; explicit new review required')
        else:
            conn.execute('INSERT INTO projects VALUES (?,0)',(project,))
            conn.execute('INSERT INTO flow_sessions VALUES (?,?,?)',(project,flow.owner,canonical(session)))
            conn.execute('INSERT INTO next_plan_candidates VALUES (?,?,?)',(project,flow.owner,canonical(record)))
    return dict(project_id=project, candidate_hash=expected_hash)


def _registration(flow, project):
    with flow.ws.connection(readonly=True) as conn:
        row = conn.execute('SELECT * FROM next_plan_candidates WHERE project_id=?',(project,)).fetchone()
    if row is None or row['owner'] != flow.owner:
        raise PermissionError('candidate ownership required')
    return json.loads(row['document'])


def select_source(flow, project, *, expected_epoch, dataset_id, expected_source_hash, expected_preview_hash):
    """Explicit new source review invalidates parameters, plan and current approval."""
    with flow._write():
        from .candidate_portal import source_change_preview
        preview=source_change_preview(flow.ws.root,project,dataset_id,expected_epoch)
        if preview['preview_hash']!=expected_preview_hash:
            raise ValueError('source change preview changed')
        session=flow._session(project,expected_epoch)
        record=_registration(flow,project)
        source=flow._source(dataset_id)
        if seal(source.model_dump())!=expected_source_hash or not source.research_allowed:
            raise ValueError('selected source changed or not allowed')
        event=dict(project_id=project,epoch_before=expected_epoch,epoch_after=expected_epoch+1,
            changed_by=flow.owner,changed_at=datetime.now(timezone.utc).isoformat(),
            preview=preview,previous_session=session.copy(),previous_registration=record.copy(),
            approved=False,execution_started=False)
        record.update(dataset_id=dataset_id,source_hash=expected_source_hash)
        session.update(dataset_id=dataset_id,epoch=expected_epoch+1,answers=[],reply_targets={},
                       status='clarifying',proposal_id=None,plan=None)
        with flow.ws.connection() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS candidate_source_changes (
                project_id TEXT NOT NULL, epoch INTEGER NOT NULL, document TEXT NOT NULL,
                PRIMARY KEY(project_id,epoch))""")
            conn.execute('INSERT INTO candidate_source_changes VALUES (?,?,?)',
                         (project,session['epoch'],canonical(event)))
            conn.execute('UPDATE next_plan_candidates SET document=? WHERE project_id=?',
                         (canonical(record),project))
            conn.execute('UPDATE flow_sessions SET document=? WHERE project_id=?',
                         (canonical(session),project))
    return dict(project_id=project,epoch=session['epoch'],approved=False,execution_started=False)


def validate_parameters(flow, project, document, session, source_hash, facts):
    record = _registration(flow,project)
    if (document['origin'] != ORIGIN or document['confirmed_by'] != flow.owner
            or document['candidate_hash'] != record['candidate']['candidate_hash']
            or record['dataset_id'] != session['dataset_id'] or record['source_hash'] != source_hash
            or document['source_hash'] != source_hash or document['capability_ref'] != seal(facts)
            or document['epoch'] != session['epoch']
            or document['context'] != flow.packet(project)['context']):
        raise ValueError('human parameters, context or source changed')
    parsed = parse_proposal(document['understanding'])
    if parsed.original_text != session['original_text'] or parsed.method_candidate != record['candidate']['method_candidate']:
        raise ValueError('candidate intent or method changed')
    compile_proposal(parsed.model_dump(), document['context'], facts)
    from .candidate_scope import validate
    scope_binding=validate(flow.ws.root,project,document['understanding'])
    if scope_binding is None or document['scope_binding']!=scope_binding:
        raise ValueError('parameter scope confirmation changed')
    packet = dict(capability_ref=document['capability_ref'], context=document['context'])
    return packet, dict(origin=ORIGIN,candidate_hash=document['candidate_hash'],
                        human_parameters_hash=seal(document),confirmed_by=flow.owner,scope_binding=scope_binding)


def submit_parameters(flow, project, *, expected_epoch, expected_source_hash, expected_scope_hash, user_text, understanding):
    if not isinstance(user_text,str) or not user_text.strip() or len(user_text)>12000:
        raise ValueError('explicit human parameter text required')
    parsed = parse_proposal(understanding)
    with flow._write():
        session = flow._session(project, expected_epoch)
        record = _registration(flow,project)
        source = flow._source(session['dataset_id'])
        if seal(source.model_dump()) != expected_source_hash or expected_source_hash != record['source_hash']:
            raise ValueError('source changed; new source review required')
        if parsed.original_text != session['original_text'] or parsed.method_candidate != record['candidate']['method_candidate']:
            raise ValueError('candidate intent or method changed')
        facts = flow._facts(project).model_dump()
        # Construct the next human turn server-side, never accept a forged context.
        answers = session['answers']+[user_text]
        context = dict(turns=[dict(turn_id='t0',text=session['original_text'])]+[
            dict(turn_id='t'+str(i+1),text=t) for i,t in enumerate(answers)],
            required_turns={k:'t'+str(len(answers)) for k in (
                ('population','metric','narrative.purpose','narrative.requested_mode') if 'metric' in understanding
                else ('population','signal','outcome','decision_time','narrative.purpose','narrative.requested_mode'))},
            epoch=expected_epoch+1)
        # Existing compiler checks quote bindings and leaves unsupported choices blocked.
        compiled = compile_proposal(parsed.model_dump(),context,facts)
        from .candidate_scope import validate
        scope_binding=validate(flow.ws.root,project,parsed.model_dump())
        if scope_binding is None or scope_binding['scope_record_hash']!=expected_scope_hash:
            raise ValueError('scope changed; review parameters again')
        document = dict(origin=ORIGIN,understanding=parsed.model_dump(),context=context,
            epoch=expected_epoch+1,source_hash=expected_source_hash,capability_ref=seal(facts),
            candidate_hash=record['candidate']['candidate_hash'],confirmed_by=flow.owner,scope_binding=scope_binding)
        proposal = seal(dict(project=project,document=document))[:32]
        session.update(answers=answers,epoch=expected_epoch+1,reply_targets=context['required_turns'],
                       status='proposal_ready',proposal_id=proposal,plan=None)
        with flow.ws.connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            if validate(flow.ws.root,project,parsed.model_dump())!=scope_binding:
                raise ValueError('scope changed during parameter submission')
            conn.execute('INSERT INTO flow_proposals VALUES (?,?,?,?,?)',
                         (proposal,project,session['epoch'],expected_source_hash,canonical(document)))
            conn.execute('UPDATE flow_sessions SET document=? WHERE project_id=?',
                         (canonical(session),project))
        return dict(proposal_id=proposal,epoch=session['epoch'],compiler_status=compiled['status'],
                    approved=False,execution_started=False)
