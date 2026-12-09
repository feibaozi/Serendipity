"""Reconcile actual user context changes against durable research rounds."""
from contextlib import closing
from pathlib import Path
import json
import sqlite3
import getpass

from . import dialogue, specialist_rounds, team_research_rounds
from .planning import seal


def intent_interruption(metadata, project, intent_text):
    """Read durable scope changes even before the first research round exists."""
    from .intent_alignment import _validate

    if not metadata.in_transaction:
        raise ValueError('interruption requires a consistent metadata transaction')
    if intent_text is None:
        return None
    intent = json.loads(intent_text)
    _validate(intent)
    row = metadata.execute('SELECT owner,document FROM flow_sessions WHERE project_id=?', (project,)).fetchone()
    if row is None:
        raise ValueError('actual project session required')
    session = json.loads(row[1])
    if (intent['project_id'] != project or intent['confirmed_by'] != row[0]
            or intent not in session.get('intent_confirmations', [])):
        raise ValueError('interruption differs from the actual intent confirmation')
    if session['epoch'] > intent['epoch']:
        return dict(reason='user_intent_changed', intent_binding=intent['binding'],
                    source_binding=intent['binding'], source_hash=seal(session),
                    original_epoch=intent['epoch'], current_epoch=session['epoch'])
    member = metadata.execute('SELECT chain_id FROM chain_members WHERE project_id=?', (project,)).fetchone()
    if member is None:
        return None
    row = metadata.execute('SELECT document FROM research_chains WHERE chain_id=?', (member[0],)).fetchone()
    chain = json.loads(row[0]) if row else None
    if chain is None or chain['root_project'] != project:
        raise ValueError('actual project chain required')
    stops = [item for item in chain['history'] if item['action'] == 'stop'
             and item['reason'] == 'user_stop' and item['operator'] == chain['owner']
             and item.get('intent_binding') == intent['binding']]
    if not stops:
        return None
    return dict(reason='user_stop', intent_binding=intent['binding'],
                source_binding=chain['chain_id'], source_hash=seal(stops[-1]))


def validate_owner_source(packet, source):
    """Validate the frozen provenance shape; writes also check actual metadata."""
    from .intent_alignment import _validate

    intent = json.loads(packet['materials']['intent_confirmation'])
    _validate(intent)
    common = {'reason', 'intent_binding', 'source_binding', 'source_hash'}
    expected = common | ({'original_epoch', 'current_epoch'} if source.get('reason') == 'user_intent_changed' else set())
    if (set(source) != expected or source.get('reason') not in ('user_stop', 'user_intent_changed')
            or intent['project_id'] != packet['project'] or source['intent_binding'] != intent['binding']
            or not isinstance(source['source_hash'], str) or len(source['source_hash']) != 64
            or set(source['source_hash']) - set('0123456789abcdef')):
        raise ValueError('owner interruption differs from its frozen confirmed intent')
    if source['reason'] == 'user_intent_changed' and (
            source['source_binding'] != intent['binding'] or source['original_epoch'] != intent['epoch']
            or type(source['current_epoch']) is not int or source['current_epoch'] <= intent['epoch']):
        raise ValueError('owner interruption requires a later actual user epoch')


def _uninterrupted_confirmations(metadata, project):
    """Prove only a metadata no-op; uncertainty must use normal provenance proof."""
    from . import chain_budget
    from .intent_alignment import _validate
    if not metadata.in_transaction:
        raise ValueError('interruption requires a consistent metadata transaction')
    try:
        row=metadata.execute('SELECT owner,document FROM flow_sessions WHERE project_id=?',(project,)).fetchone()
        if row is None or row[0]!=getpass.getuser():return None
        session=json.loads(row[1]);facts=session.get('intent_confirmations')
        if (session.get('project_id')!=project or type(session.get('epoch')) is not int
                or not isinstance(facts,list) or not facts):return None
        by_binding={}
        for fact in facts:
            _validate(fact)
            if (fact['project_id']!=project or fact['confirmed_by']!=row[0]
                    or type(fact['epoch']) is not int or fact['epoch']!=session['epoch']
                    or fact['original_text']!=session['original_text'] or fact['binding'] in by_binding):return None
            by_binding[fact['binding']]=fact
        members=metadata.execute('SELECT chain_id,binding FROM chain_members WHERE project_id=?',(project,)).fetchall()
        if len(members)!=1:return None
        chain=chain_budget._document(metadata,members[0][0])
        if (chain.get('chain_id')!=members[0][0] or chain.get('root_project')!=project
                or chain['owner']!=row[0] or members[0][1]!=chain_budget._binding(metadata,project)
                or not isinstance(chain.get('history'),list)):return None
        for event in chain['history']:
            if not isinstance(event,dict) or not isinstance(event.get('action'),str):return None
            if event['action']=='stop' and (not isinstance(event.get('reason'),str) or event['reason']=='user_stop'):
                return None
        # Same exact integrity/ownership/membership check as the write path.
        if any(intent_interruption(metadata,project,json.dumps(fact)) is not None for fact in facts):return None
        return by_binding
    except (ValueError,KeyError,TypeError,PermissionError,sqlite3.Error):
        return None


def _journal_confirmations_current(path, project, version, confirmations):
    """Cheap reference check: deleted old confirmations cannot become a no-op.

    Read only the intent references from actual owner claims, not full owner
    lineage or row payloads. Invalid/missing references leave the original
    diagnostic path responsible for deciding what is wrong.
    """
    from .intent_alignment import _validate
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():return False
            rows=db.execute("SELECT DISTINCT json_extract(body,'$.event.packet.project','$.event.packet.version',"
                "'$.event.packet.materials.intent_confirmation') FROM specialist_rounds "
                "WHERE json_extract(body,'$.event.op')='claim' "
                "AND json_type(body,'$.event.packet.current_business_request')='object'").fetchall()
        if not rows:return False
        for row in rows:
            actual_project,actual_version,text=json.loads(row[0])
            if (actual_project,actual_version)!=(project,version) or not isinstance(text,str):return False
            fact=json.loads(text);_validate(fact)
            if confirmations.get(fact['binding'])!=fact:return False
        return True
    except (ValueError,KeyError,TypeError,sqlite3.Error):
        return False


def reconcile(root, project):
    from app.api.research_team_worker import jobs

    changed = False
    with dialogue.connection(root) as metadata:
        metadata.execute('BEGIN')
        confirmations=_uninterrupted_confirmations(metadata,project)
        for job in jobs(root, project):
            version = job.review_version
            path = Path(root) / ('team-review-' + version + '.sqlite')
            if path.is_symlink():
                raise ValueError('unexpected review journal')
            if not path.is_file():
                continue
            if confirmations is not None and _journal_confirmations_current(path,project,version,confirmations):
                continue
            # Prove a real change on an owned copy. A no-op scan must neither
            # reserve the live writer nor retain a live DELETE-mode reader
            # while reconstructing the publication's owner provenance.
            with specialist_rounds.read_snapshot(path) as snapshot:
                if not snapshot.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
                    continue
                saved = list(team_research_rounds.rounds(snapshot, version, project).values())
                if not saved:
                    continue
                current = saved[-1]
                if current['interruption'] is not None or current['review'] and current['review']['phase'] == 'applied':
                    continue
                publication, _ = team_research_rounds._publication(snapshot, version, project, current['publication_binding'])
                source = publication['event']
                known = team_research_rounds.owner.require_known_result(snapshot, version,
                    source['owner_work_id'], source['owner_step_binding'])
                if intent_interruption(metadata, project, known['packet']['materials'].get('intent_confirmation')) is None:
                    continue
            with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=rw', uri=True, timeout=0)) as db:
                if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
                    continue
                subject = seal(team_research_rounds._subject(version, project))
                if not db.execute('SELECT 1 FROM specialist_rounds WHERE subject=? LIMIT 1', (subject,)).fetchone():
                    continue
                try:
                    with db:
                        before = db.total_changes
                        team_research_rounds.record_interruption(db, version, project, metadata=metadata)
                        changed = db.total_changes != before or changed
                except sqlite3.OperationalError as error:
                    if error.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                        raise
                    # The maintenance pass retries when the current writer releases its transaction.
    return changed
