"""Explicit local question review; never an export or execution permission."""
import json

from ..dialogue import connection
from ..planning import canonical, seal
from . import read_handoff


def prepare(root, project, approval_id, question):
    if not isinstance(question, str) or not question.strip() or len(question) > 2000:
        raise ValueError('explicit follow-up question required')
    handoff = read_handoff(root, project, approval_id)
    evidence = handoff['evidence']
    if evidence['existing_view'] != 'stock_event_groups':
        raise ValueError('aggregate projection not supported for this view')
    groups = evidence['groups']
    symbols = sorted({row['stock_code'] for row in groups})
    mapping = {symbol: f'S{index + 1}' for index, symbol in enumerate(symbols)}
    fields = ('event', 'n', 'mean_pct', 'median_pct', 'q25_pct', 'q75_pct')
    projection = dict(
        existing_view=evidence['existing_view'], sample_count=evidence['sample_count'],
        validation_status=evidence['validation_status'],
        conclusion_type=handoff['conclusion_type'],
        limitations=handoff['limitations'],
        findings=[{k: finding[k] for k in ('value', 'unit', 'interval')}
                  for finding in evidence['findings']],
        definition={k: handoff['scope'][k] for k in ('lookback', 'threshold', 'horizon')},
        groups=[dict(subject=mapping[row['stock_code']], **{k: row[k] for k in fields}) for row in groups],
        units='Returns are percentages; differences of returns are percentage points.',
        boundary='Exploratory retrospective aggregates only. No between-subject significance, '
                 'causal attribution, exclusion of explanations, or tradability is established.',
    )
    document = dict(schema_version='research_proposal_context_v1', project_id=project,
        approval_id=approval_id, handoff_hash=handoff['handoff_hash'], question=question.strip(),
        original_question=handoff['original_question'], limitations=handoff['limitations'],
        projection=projection, subject_mapping=mapping,
        external_allowed=False, authorized_to_execute=False)
    return dict(document, context_hash=seal(document))


def confirm(workspace, project, approval_id, question, *, expected_hash, operator, confirmed,
            expected_previous_hash=None):
    import getpass
    if confirmed is not True or operator != getpass.getuser():
        raise ValueError('explicit local operator confirmation required')
    document = prepare(workspace.root, project, approval_id, question)
    if document['context_hash'] != expected_hash:
        raise ValueError('context changed')
    with workspace.connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('''CREATE TABLE IF NOT EXISTS proposal_context_reviews (
            context_hash TEXT PRIMARY KEY, project_id TEXT NOT NULL,
            approval_id TEXT NOT NULL, document TEXT NOT NULL)''')
        # Reconfirming the current review is idempotent. Re-selecting an older
        # revision requires a new question, not silent history replacement.
        prior = conn.execute('SELECT context_hash FROM proposal_context_reviews '
            'WHERE project_id=? AND approval_id=? ORDER BY rowid DESC LIMIT 1',
            (project, approval_id)).fetchone()
        if prior and prior['context_hash'] == expected_hash:
            return document
        if (prior['context_hash'] if prior else None) != expected_previous_hash:
            raise ValueError('another review changed the current context')
        if conn.execute('SELECT 1 FROM proposal_context_reviews WHERE context_hash=?',
                        (expected_hash,)).fetchone():
            raise ValueError('historical context cannot replace current review')
        conn.execute('INSERT INTO proposal_context_reviews VALUES (?,?,?,?)',
                     (expected_hash, project, approval_id,
                      canonical(dict(document, confirmed_by=operator))))
    return document


def status(root, project, approval_id):
    handoff = read_handoff(root, project, approval_id)
    with connection(root) as conn:
        exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                              "AND name='proposal_context_reviews'").fetchone()
        row = conn.execute('SELECT document FROM proposal_context_reviews '
            'WHERE project_id=? AND approval_id=? ORDER BY rowid DESC LIMIT 1',
            (project, approval_id)).fetchone() if exists else None
    document = json.loads(row['document']) if row else None
    if document:
        unsigned = {k: v for k, v in document.items() if k not in ('context_hash', 'confirmed_by')}
        if seal(unsigned) != document['context_hash']:
            raise ValueError('review integrity failure')
    return dict(supported=handoff['evidence']['existing_view'] == 'stock_event_groups',
                review=document, valid=bool(document and document['handoff_hash'] == handoff['handoff_hash']),
                handoff_hash=handoff['handoff_hash'], external_allowed=False,
                authorized_to_execute=False)


def current(root, project, approval_id, handoff):
    with connection(root) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                            "AND name='proposal_context_reviews'").fetchone():
            return None
        row = conn.execute('SELECT document FROM proposal_context_reviews '
            'WHERE project_id=? AND approval_id=? ORDER BY rowid DESC LIMIT 1',
            (project, approval_id)).fetchone()
    if row is None:
        return None
    document = json.loads(row['document'])
    unsigned = {k: v for k, v in document.items() if k not in ('context_hash', 'confirmed_by')}
    if seal(unsigned) != document['context_hash'] or document['handoff_hash'] != handoff['handoff_hash']:
        raise ValueError('reviewed context or source changed')
    return document
