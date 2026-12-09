"""Read-only project inventory. A manifest fingerprint is not a closure receipt."""
from collections import Counter
import getpass
import json
import re
import sqlite3

from . import chain_budget, dialogue, run_results
from .followup import action_history, decision_card, process_observations, proposal_context, proposals, read_handoff
from .planning import seal


INVALID = (ValueError, KeyError, IndexError, TypeError, AttributeError, OSError, sqlite3.DatabaseError)


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _hash(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def _observations(root, project, run):
    args = root, project, run['approval_id']
    with dialogue.connection(root) as conn:
        rows = conn.execute('SELECT record_hash, CAST(document AS BLOB) FROM research_process_observations '
                            'WHERE project_id=? AND approval_id=? ORDER BY rowid', args[1:]).fetchall() if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_process_observations'").fetchone() else []
    # Fingerprint even malformed bytes, without returning their keys or contents.
    run['observation_ledger_hash'] = seal(sorted(seal([key, raw.hex()]) for key, raw in rows))
    handoff = read_handoff(*args)
    context = proposal_context.status(*args)
    source = handoff['handoff_hash']
    _require(context['handoff_hash'] == source and handoff['provenance']['attempt_id'] == run['attempt_id'],
             'observation source mismatch')
    binding = dict(project_id=project, approval_id=run['approval_id'], attempt_id=run['attempt_id'],
                   version_key=context['review']['context_hash'] if context['review'] else 'original:' + source)
    if run.get('question_version'):
        _require(run['question_version']['version_key'] == binding['version_key'], 'observation version mismatch')
    allowed = set(handoff['evidence']['refs'])
    allowed.update(t['receipt_hash'] for t in action_history.targets(*args) if t['current'])
    candidates = []
    damaged = False
    for key, raw in rows:
        try:
            entry = json.loads(raw)
            _require(key == entry['record_hash'] == seal({k: v for k, v in entry.items() if k != 'record_hash'}),
                     'invalid observation digest')
            body = {k: v for k, v in entry.items() if k not in ('operator', 'at', 'record_hash')}
            process_observations.Observation.model_validate(body)
            _require(all(entry['binding'][k] == binding[k] for k in ('project_id', 'approval_id', 'attempt_id')),
                     'foreign observation')
            candidates.append(entry)
        except INVALID:
            damaged = True
    versions = {binding['version_key']}
    historical = {}
    if any(e['binding']['version_key'] not in versions for e in candidates):
        versions.add('original:' + source)
        with dialogue.connection(root) as conn:
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='proposal_context_reviews'").fetchone():
                for key, raw in conn.execute('SELECT context_hash,document FROM proposal_context_reviews '
                                             'WHERE project_id=? AND approval_id=?', args[1:]):
                    review = json.loads(raw)
                    unsigned = {k: v for k, v in review.items() if k not in ('context_hash', 'confirmed_by')}
                    if (key == review['context_hash'] == seal(unsigned) and review['handoff_hash'] == source
                            and all(review[k] == binding[k] for k in ('project_id', 'approval_id'))):
                        versions.add(key)
        for receipt in proposals._read_receipts(*args):
            request = receipt['request']
            if (receipt['origin'] == 'live_channel' and receipt['status'] == 'validated'
                    and request['attempt_id'] == binding['attempt_id'] and request['handoff_hash'] == source):
                historical[seal(receipt)] = request.get('context_hash') or 'original:' + source
    entries, corrected, protected = {}, set(), set()
    for entry in candidates:
        key, parent, bound = entry['record_hash'], entry['corrects_hash'], entry['binding']
        refs, evidence = set(entry['protected_refs']), set(entry['evidence_refs'])
        resolvable = allowed if bound == binding else (
            {r for r in allowed if not _hash(r)}
            | {r for r, version in historical.items() if version == bound['version_key']})
        if (bound['version_key'] not in versions or not evidence or not refs <= evidence <= resolvable
                or (parent is not None and (parent not in entries or parent in corrected
                                            or entries[parent]['binding'] != bound))):
            damaged = True
            continue
        if parent is not None:
            corrected.add(parent)
        protected.update(refs)
        entries[key] = entry
    if damaged:
        run['blockers'].append('observation_chain_or_protection_unverified')
    if entries or not damaged:
        run['observations'] = dict(entries=[entries[k] for k in sorted(entries)],
                                   effective_hashes=sorted(entries.keys() - corrected), protected_refs=sorted(protected))


def _success(root, project, run):
    approval = run['approval_id']
    args = root, project, approval
    identity = dict(project_id=project, approval_id=approval, attempt_id=run['attempt_id'])
    try:
        detail = run_results.read_result(*args)
        p = detail['provenance']
        _require(all(p[k] == v for k, v in identity.items()) and p['plan_hash'] == run['plan_hash'],
                 'result binding mismatch')
        artifacts = p['artifacts']
        _require(artifacts and all(_hash(v) for v in artifacts.values())
                 and all(_hash(p[k]) for k in ('plan_hash', 'source_hash', 'snapshot_sha256')),
                 'missing evidence digest')
        for ref in detail['metric_observation_refs']:
            _require(artifacts[ref['artifact_name']] == ref['artifact_sha256'], 'metric evidence mismatch')
        run.update(evidence=artifacts, provenance=p, dataset=detail['dataset'],
                   limitations=detail['bundle']['limitations'], metric_observation_refs=detail['metric_observation_refs'],
                   disposition='include', reason='verified_result')
    except INVALID:
        run['blockers'].append('unverified_result')
        return
    try:
        card = decision_card.read_card(*args)
        q = card['question_version']
        _require(all(card[k] == v for k, v in identity.items()) and q['state'] in ('original', 'confirmed')
                 and q['version_key'] and q['original_question'] and q['question'], 'invalid question version')
        _require(isinstance(card['unresolved_questions'], list) and type(card['research_problem_solved']) is bool,
                 'unresolved state unknown')
        run.update(question_version=q, unresolved_questions=card['unresolved_questions'],
                   research_problem_solved=card['research_problem_solved'], decision_card=card)
        if card['budget']['unknown'] is not False:
            run['blockers'].append('unknown_consumption')
    except INVALID:
        run['blockers'].append('question_or_review_unverified')
    try:
        _observations(root, project, run)
    except INVALID:
        run['blockers'].append('observation_chain_or_protection_unverified')


def _run(root, project, row):
    aid = row['approval_id']
    run = dict(approval_id=aid, attempt_id=None, status='unknown', disposition='history', evidence=None,
               unresolved_questions=None, blockers=[], reason='unverified_start', plan_hash=row['plan_hash'])
    try:
        start = json.loads(row['start'])
        approval, plan = json.loads(row['approval']), json.loads(row['plan'])
        _require(approval['project_id'] == plan['project_id'] == start.get('project_id', project) == project,
                 'conflicting project ownership')
        run['status'] = start['status']
        bound, receipt = start.get('attempt_binding', {}), start.get('run_receipt', {})
        attempt = receipt.get('attempt_id') or bound.get('attempt_id')
        _require(attempt is None or (isinstance(attempt, str) and re.fullmatch('[0-9a-f]{32}', attempt)),
                 'invalid attempt identifier')
        run.update(attempt_id=attempt, start_hash=seal(start))
        plan_hash = row['plan_hash']
        _require(plan['project_id'] == project and plan_hash == plan['plan_hash']
                 == seal({k: v for k, v in plan.items() if k != 'plan_hash'}), 'plan mismatch')
        _require(approval == dict(project_id=project, approval_id=aid, confirmed_by=getpass.getuser(),
                                  plan_hash=plan_hash, budget_hash=seal(plan['execution_budget']),
                                  epoch=plan['epoch'], model_calls_allowed=0, execution_started=False)
                 and start['approval_id'] == aid and start['plan_hash'] == plan_hash
                 and start.get('project_id', project) == project, 'start mismatch')
        _require(not receipt or (receipt['status'] == start['status'] and receipt['attempt_id']
                                 and all(receipt[k] == v for k, v in bound.items())), 'attempt mismatch')
        if start['status'] == 'succeeded':
            _require(run['attempt_id'], 'successful start missing attempt')
            _success(root, project, run)
        elif start['status'] in ('cancelled', 'failed'):
            run['reason'] = start.get('error_type') or start['status']
            if bound and not receipt:
                run['blockers'].append('bound_attempt_without_terminal_receipt')
        else:
            run['reason'] = 'nonterminal_or_unknown_start'
            run['blockers'].append(run['reason'])
    except INVALID:
        run['blockers'].append('start_binding_unverified')
    return run


def _inventory(conn, root, project):
    session = dialogue.read_dialogue(root, project)
    _require(session['project_id'] == project, 'session binding mismatch')
    blockers = []
    # An orphan has no trustworthy project owner. Never expose its document
    # under an inferred project, but do not attest a complete inventory either.
    if conn.execute('''SELECT EXISTS(SELECT 1 FROM flow_v2_starts s LEFT JOIN flow_v2_approvals a
                       USING(approval_id) WHERE a.approval_id IS NULL)''').fetchone()[0]:
        blockers.append('unattributed_start')
    if conn.execute('''SELECT EXISTS(SELECT 1 FROM flow_v2_starts s JOIN flow_v2_approvals a USING(approval_id)
                       LEFT JOIN flow_v2_plans p ON p.plan_hash=a.plan_hash
                       WHERE a.project_id<>? AND (
                         CASE WHEN json_valid(a.document) THEN json_extract(a.document,'$.project_id') END=?
                         OR CASE WHEN json_valid(s.document) THEN json_extract(s.document,'$.project_id') END=?
                         OR p.project_id=?
                         OR CASE WHEN json_valid(p.document) THEN json_extract(p.document,'$.project_id') END=?))''',
                    (project,) * 5).fetchone()[0]:
        blockers.append('unattributed_start')
    rows = conn.execute('''SELECT s.approval_id, s.document AS start, a.plan_hash,
               a.document AS approval, p.document AS plan
        FROM flow_v2_starts s JOIN flow_v2_approvals a USING(approval_id)
        LEFT JOIN flow_v2_plans p ON p.project_id=a.project_id AND p.plan_hash=a.plan_hash
        WHERE a.project_id=? ORDER BY s.approval_id''', (project,))
    runs = [_run(root, project, row) for row in rows]
    count = conn.execute('''SELECT count(*) FROM flow_v2_starts WHERE approval_id IN
                        (SELECT approval_id FROM flow_v2_approvals WHERE project_id=?)''', (project,)).fetchone()[0]
    if len(runs) != count:
        blockers.append('start_count_mismatch')
    attempts = Counter(r['attempt_id'] for r in runs if r['attempt_id'])
    for r in runs:
        if attempts[r['attempt_id']] > 1:
            r['blockers'].append('duplicate_attempt')
        blockers.extend(r['approval_id'] + ':' + b for b in r['blockers'])
        r['review_hash'] = seal(r)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    try:
        chain = chain_budget.project_status(root, project)
        if chain['chain'] and (chain['chain']['usage']['unknown'] or chain['chain']['reason'] == 'unknown_consumption'):
            blockers.append('unknown_consumption')
        if 'chain_compute_links' in tables and conn.execute('''SELECT EXISTS(SELECT 1 FROM chain_compute_links l
                LEFT JOIN flow_v2_approvals a ON a.approval_id=l.approval_id AND a.project_id=l.project_id
                LEFT JOIN flow_v2_starts s ON s.approval_id=a.approval_id
                WHERE l.project_id=? AND s.approval_id IS NULL)''', (project,)).fetchone()[0]:
            blockers.append('unreconciled_compute_reservation')
        if 'chain_model_links' in tables and conn.execute('''SELECT EXISTS(SELECT 1 FROM chain_model_links l
                LEFT JOIN model_receipts r USING(grant_id,request_key)
                LEFT JOIN model_grants g ON g.grant_id=l.grant_id AND json_extract(g.document,'$.project_id')=l.project_id
                WHERE l.project_id=? AND (r.grant_id IS NULL OR g.grant_id IS NULL))''', (project,)).fetchone()[0]:
            blockers.append('unreconciled_model_reservation')
        if 'model_receipts' in tables:
            receipts = conn.execute('''SELECT r.result FROM model_receipts r JOIN model_grants g USING(grant_id)
                WHERE json_extract(g.document,'$.project_id')=?''', (project,))
            for row in receipts:
                receipt = json.loads(row[0])
                if receipt['status'] == 'unknown' or receipt.get('usage') is None:
                    blockers.append('unknown_consumption')
                    break
    except INVALID:
        chain = None
        blockers.append('consumption_unverified')
    return dict(schema_version='closure_manifest_v1', project_id=project, epoch=session['epoch'],
                original_question=session['original_text'], scope_hash=chain['scope_hash'] if chain else None,
                run_count=count, runs=runs, blockers=sorted(set(blockers)))


def read_manifest(root, project):
    # Pin the ledger snapshot. Existing verifiers open their own read-only
    # connections; reject their combined projection if any writer committed.
    with dialogue.connection(root) as conn:
        version = conn.execute('PRAGMA data_version').fetchone()[0]
        conn.execute('BEGIN')
        manifest = _inventory(conn, root, project)
        conn.rollback()
        _require(conn.execute('PRAGMA data_version').fetchone()[0] == version,
                 'manifest inputs changed; read again')
    return dict(manifest, manifest_hash=seal(manifest))
