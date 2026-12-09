"""Immutable same-topic user input creates a new review, never reopens a finished job."""
import json
from . import dialogue, project_closure
from .planning import canonical, seal
from .team_user_clarification import _safe_text


def projection(root, project):
    with dialogue.connection(root) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='team_research_inputs'").fetchone():
            return {}
        row=db.execute('SELECT document,binding FROM team_research_inputs WHERE project=? ORDER BY rowid DESC LIMIT 1',(project,)).fetchone()
    if row is None:return {}
    event=json.loads(row[0])
    if seal(event)!=row[1] or event['project']!=project or event['authorized_to_execute'] is not False:
        raise ValueError('research input binding mismatch')
    return dict(research_input=canonical(event))


def submit(root, project, *, expected_version, source_message_id, text, confirm_official_model, source_kind):
    from app.api import research_team_round as review, research_team_worker as worker
    if confirm_official_model is not True:raise ValueError('official model use confirmation required')
    if source_kind not in ('authenticated_owner_input','manual_developer_transcription'):
        raise ValueError('unknown research input author')
    text=_safe_text(text)
    event=dict(project=project,previous_review=expected_version,source_message_id=source_message_id,
        source_kind=source_kind,text=text,authorized_to_execute=False)
    binding=seal(event)
    dialogue.read_dialogue(root,project)
    with project_closure._transaction(root) as db:
        project_closure.require_open(db,project)
        db.execute('CREATE TABLE IF NOT EXISTS team_research_inputs (project TEXT NOT NULL, source_message_id TEXT NOT NULL, binding TEXT NOT NULL, document TEXT NOT NULL, PRIMARY KEY(project,source_message_id))')
        old=db.execute('SELECT binding FROM team_research_inputs WHERE project=? AND source_message_id=?',(project,source_message_id)).fetchone()
        if old:
            if old[0]!=binding:raise ValueError('conflicting research input')
            return dict(binding=binding,state='recorded',authorized_to_execute=False)
        if review.context(root,project)[2]!=expected_version:raise ValueError('research review changed')
        jobs=worker.jobs(root,project)
        if not jobs or any(job.state!='completed' for job in jobs):
            raise ValueError('all previous research jobs must be terminal before a new input')
        for raw, in db.execute("SELECT result FROM model_receipts WHERE grant_id IN (SELECT grant_id FROM model_grants WHERE json_extract(document,'$.project_id')=?)",(project,)):
            result=json.loads(raw)
            if result.get('status')=='unknown' and result.get('transport_phase')!='reserved':
                raise ValueError('original sent ticket requires reconciliation')
        db.execute('INSERT INTO team_research_inputs VALUES (?,?,?,?)',(project,source_message_id,binding,canonical(event)))
    return dict(binding=binding,state='recorded',authorized_to_execute=False)


def completed_versions(root,project):
    """A new user input permits new work, never bypasses an unknown old receipt."""
    if not projection(root,project):return set()
    from app.api import research_team_worker as worker
    jobs=worker.jobs(root,project)
    return {job.review_version for job in jobs if job.state=='completed'}
