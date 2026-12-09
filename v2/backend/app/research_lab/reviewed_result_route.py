"""Internal read adapter for an explicitly reviewed partial-coverage split."""
from .dialogue import connection
from .followup import action_history, proposal_context
from .run_results import read_result
from .scope_route import preview, route_binding


def read_partial_route(root, project, approval, *, context_hash, record_hash, covered_quote, refs):
    """Caller supplies a reviewed excerpt/reference selection, never inferred from prose."""
    args = root, project, approval
    with connection(root) as observer:
        version = observer.execute('PRAGMA data_version').fetchone()[0]
        context = proposal_context.status(*args)
        question = context['review']
        if not context['valid'] or not question or question['context_hash'] != context_hash:
            raise ValueError('confirmed question changed')
        result = read_result(*args)
        history = action_history.panel(*args)
        if observer.execute('PRAGMA data_version').fetchone()[0] != version:
            raise ValueError('review sources changed during read')

    records = [r for r in history['entries'] if r['record_hash'] == record_hash]
    if len(records) != 1:
        raise ValueError('review record missing')
    record = records[0]
    targets = [t for t in history['targets'] if t['current'] and t['context_hash'] == context_hash
               and t['receipt_hash'] == record['receipt_hash'] and t['action_index'] == record['action_index']
               and t['action_key'] == record['action_key']]
    latest = next((r for r in reversed(history['entries']) if r['action_key'] == record['action_key']), None)
    if (len(targets) != 1 or record != latest or record['context_hash'] != context_hash
            or record['handoff_hash'] != context['handoff_hash'] or record['status'] != 'completed'
            or record['question_resolution'] != 'insufficient_evidence'):
        raise ValueError('partial review is not current')
    if (not covered_quote.strip() or covered_quote not in question['question']
            or not refs or not set(refs) <= set(record['evidence_refs']) & set(targets[0]['evidence_refs'])
            or not record['remaining_question'].strip()):
        raise ValueError('coverage split missing or unbound')
    # A confirmed follow-up is not a new understanding Turn. Project only the
    # existing question and its provenance into the fields consumed by preview.
    branch = record['action_key']
    source = dict(project=project, approval=approval, attempt=result['provenance']['attempt_id'],
                  context_hash=context_hash, record_hash=record_hash)
    draft = dict(scope={'minimum_delivery':[dict(origin='user_explicit', value=question['question'],
                                                 source=source)]}, clarification=None)
    route = preview(branch, draft, dict(binding=route_binding(branch,draft,result),
                    coverage=dict(status='partial',covered=covered_quote,remaining=record['remaining_question'],
                                  refs=refs)), result=result)
    return dict(source=source, question=question['question'], human_note=record['note'], route=route)
