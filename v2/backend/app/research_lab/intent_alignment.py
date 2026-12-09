"""User confirmation of a displayed understanding and minimum delivery."""
from datetime import datetime, timezone
import getpass
import json

from . import dialogue
from .planning import canonical, seal


def _proposal(db, session):
    row = db.execute('SELECT epoch,document FROM flow_proposals WHERE project_id=? AND proposal_id=?',
                     (session['project_id'], session['proposal_id'])).fetchone()
    if row is None or row['epoch'] != session['epoch']:
        return None
    return dict(proposal_id=session['proposal_id'], proposal_hash=seal(json.loads(row['document'])))


def read(root, project):
    with dialogue.connection(root) as db:
        db.execute('BEGIN')
        row = db.execute('SELECT owner,document FROM flow_sessions WHERE project_id=?', (project,)).fetchone()
        if row is None:
            raise FileNotFoundError(project)
        if row['owner'] != getpass.getuser():
            raise PermissionError('project owner required')
        session = json.loads(row['document'])
        proposal = _proposal(db, session)
    confirmations = session.get('intent_confirmations', [])
    for fact in confirmations:
        _validate(fact)
    current = next((fact for fact in reversed(confirmations)
                    if proposal is not None and fact['epoch'] == session['epoch']
                    and fact['original_text'] == session['original_text']
                    and fact['proposal_id'] == proposal['proposal_id']
                    and fact['proposal_hash'] == proposal['proposal_hash']), None)
    return dict(project_id=project, epoch=session['epoch'], original_text=session['original_text'],
                proposal=proposal, confirmation=current, confirmed=current is not None)


def _validate(fact):
    fields = {'project_id', 'epoch', 'original_text', 'proposal_id', 'proposal_hash',
              'minimum_delivery', 'minimum_delivery_origin', 'confirmed_by', 'confirmed_at', 'binding'}
    if (not isinstance(fact, dict) or set(fact) != fields
            or fact['minimum_delivery_origin'] != 'user_confirmed'
            or seal({key: value for key, value in fact.items() if key != 'binding'}) != fact['binding']):
        raise ValueError('intent confirmation integrity failure')


def confirm(flow, project, *, expected_epoch, proposal_id, proposal_hash, minimum_delivery):
    if not isinstance(minimum_delivery, str) or not minimum_delivery.strip() or len(minimum_delivery) > 2000:
        raise ValueError('concrete minimum delivery required')
    with flow._write(), flow.ws.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT owner,document FROM flow_sessions WHERE project_id=?', (project,)).fetchone()
        if row is None or row['owner'] != flow.owner:
            raise PermissionError('project owner required')
        session = json.loads(row['document'])
        actual = _proposal(db, session)
        if (session['epoch'] != expected_epoch or actual is None
                or actual != dict(proposal_id=proposal_id, proposal_hash=proposal_hash)):
            raise ValueError('current displayed understanding required')
        value = dict(project_id=project, epoch=expected_epoch, original_text=session['original_text'],
                     proposal_id=proposal_id, proposal_hash=proposal_hash,
                     minimum_delivery=minimum_delivery, minimum_delivery_origin='user_confirmed',
                     confirmed_by=flow.owner)
        confirmations = session.setdefault('intent_confirmations', [])
        for fact in confirmations:
            _validate(fact)
        prior = next((item for item in confirmations if item['epoch'] == expected_epoch
                      and item['proposal_id'] == proposal_id), None)
        if prior is not None:
            if any(prior.get(key) != val for key, val in value.items()):
                raise ValueError('intent already confirmed with different content')
            return prior
        fact = dict(value, confirmed_at=datetime.now(timezone.utc).isoformat())
        fact['binding'] = seal(fact)
        confirmations.append(fact)
        db.execute('UPDATE flow_sessions SET document=? WHERE project_id=?', (canonical(session), project))
        return fact


def research_projection(root, project, confirmation):
    """Project the current user-confirmed definitions, never clarification evidence."""
    from .team_alignment import IntentOpinion
    from .understanding_v2 import parse_proposal

    with dialogue.connection(root) as db:
        db.execute('BEGIN')
        row = db.execute('SELECT owner,document FROM flow_sessions WHERE project_id=?', (project,)).fetchone()
        if row is None:
            raise FileNotFoundError(project)
        if row['owner'] != getpass.getuser():
            raise PermissionError('project owner required')
        session = json.loads(row['document'])
        facts = session.get('intent_confirmations', [])
        for fact in facts:
            _validate(fact)
        proposal = _proposal(db, session)
        if (not isinstance(confirmation, dict) or confirmation not in facts or proposal is None
                or confirmation['project_id'] != project or confirmation['epoch'] != session['epoch']
                or confirmation['original_text'] != session['original_text']
                or confirmation['confirmed_by'] != row['owner']
                or any(confirmation[key] != value for key, value in proposal.items())):
            raise ValueError('current intent confirmation required')
        document = json.loads(db.execute(
            'SELECT document FROM flow_proposals WHERE project_id=? AND proposal_id=?',
            (project, proposal['proposal_id'])).fetchone()['document'])
    understanding = parse_proposal(document['understanding'])
    if understanding.original_text != session['original_text']:
        raise ValueError('confirmed understanding original text changed')
    names = ('population', 'metric') if hasattr(understanding, 'metric') else (
        'population', 'signal', 'outcome', 'decision_time')
    definitions = {}
    for name in names:
        slot = getattr(understanding, name).model_dump()
        definitions[name] = dict(origin=slot['origin'], value=slot['value'])
    result = dict(origin='user_confirmed_understanding', project_id=project, epoch=session['epoch'],
                  confirmation_binding=confirmation['binding'], **proposal,
                  minimum_delivery=confirmation['minimum_delivery'],
                  narrative=dict(purpose=understanding.narrative.purpose,
                                 requested_mode=understanding.narrative.requested_mode),
                  definitions=definitions, issues=[issue.model_dump() for issue in understanding.issues],
                  research_observations=False, execution_authorized=False)

    def check(value, field):
        if isinstance(value, str):
            try:
                IntentOpinion.intent_value(value)
            except ValueError as error:
                raise ValueError('unsafe research intent: ' + field) from error
        elif isinstance(value, dict):
            for key, item in value.items():
                check(item, field + '.' + key)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                check(item, field + '.' + str(index))

    for field in ('minimum_delivery', 'definitions', 'issues'):
        check(result[field], field)
    return canonical(result)
