"""Pure claim-level projection over trusted review and result receipts."""
from .planning import seal


def sources(record, evidence):
    provenance = evidence['evidence_provenance']
    if (record['record_hash'] != seal({k: v for k, v in record.items() if k != 'record_hash'})
            or record['project_id'] != provenance['project_id']
            or record['approval_id'] != provenance['approval_id']
            or record['request_hash'] != evidence['parent_request_hash']
            or record['handoff_hash'] != evidence['handoff_hash']
            or record['status'] != 'completed' or record['action']['kind'] != 'review_evidence'):
        raise ValueError('review and evidence do not match')
    version = seal([record['record_hash'], provenance['attempt_id'],
                    provenance['artifacts']['result.json'], evidence['existing_result']])
    refs = {}
    for ref in record['evidence_refs']:
        name, sep, field = ref.partition('#/')
        if name == 'result.json' and sep and field in evidence['existing_result']:
            value = evidence['existing_result'][field]
            if value is not None:
                refs[ref] = dict(value=value, binding=seal([version, ref, value]))
    return dict(version=version, refs=refs)


def review(record, evidence, *, version, rows):
    """The lead selects verbatim findings and open points; never infer entailment."""
    current = sources(record, evidence)
    if version != current['version']:
        raise ValueError('sources changed; review again')
    items = []
    for row in rows:
        finding, question, citations = row['finding'], row['open_question'], row['citations']
        if (not (finding or question) or bool(finding) != bool(citations)
                or (finding and (not finding.strip() or finding not in record['note']))
                or (question and (not question.strip() or question not in record['remaining_question']))):
            raise ValueError('review excerpt missing or unbound')
        for ref, binding in citations.items():
            if ref not in current['refs'] or binding != current['refs'][ref]['binding']:
                raise ValueError('citation not bound to reviewed field')
        items.append(dict(finding=finding, open_question=question, refs=list(citations),
                          coverage=('partial' if question else 'supported') if finding else 'unresolved'))
    return dict(version=version, items=items, remaining_question=record['remaining_question'],
                question_resolution=record['question_resolution'], action_status=record['status'],
                scientific_validation=False, authorized_to_execute=False)
