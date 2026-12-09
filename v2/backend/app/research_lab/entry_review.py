"""Read-only entry and reviewed coverage for a single explicit question and source."""
from typing import Literal

from . import lead_evidence, lead_round, scope_route
from .planning import Contract, seal
from .run_results import read_result


class Source(Contract):
    project_id: str
    approval_id: str
    attempt_id: str
    fingerprint: str


class Judgment(Contract):
    binding: str
    unit: str
    covered: str
    remaining: str
    basis: Literal['report', 'checked_detail', 'none']
    refs: list[str]
    needs_new_calculation: bool | None


def prepare(root, project, mode, question, *, selected=None, reference=None, reader=read_result):
    """project comes from the entry context; reference is an explicit evidence choice."""
    if not project.strip() or not question.strip() or mode not in ('followup','independent'):
        raise ValueError('project, question and entry mode required')
    if selected is not None and reference is not None:
        raise ValueError('select one evidence source per review')
    choice = selected if selected is not None else reference
    result = None
    if choice is not None:
        source = Source.model_validate(choice)
        if selected is not None and (source.project_id != project or mode != 'followup'):
            raise ValueError('selected run is not the current follow-up')
        if not all(v.strip() for v in source.model_dump().values()):
            raise ValueError('incomplete run selection')
        result = reader(root, source.project_id, source.approval_id)
        if any(result['provenance'].get(k) != v for k,v in source.model_dump().items()):
            raise ValueError('selected evidence changed')
    body = dict(project=project, mode=mode, question=question, result=result,
                source_kind='reference' if reference is not None else 'current' if selected is not None else None)
    return dict(**body,binding=seal(body))


def route(current, raw):
    """Caller passes a freshly prepared entry. A human owns the coverage judgment."""
    j = Judgment.model_validate(raw)
    if (j.binding != current['binding'] or seal({k:v for k,v in current.items() if k!='binding'}) != j.binding
            or not j.unit.strip()):
        raise ValueError('stale review or missing observation unit')
    result = current['result']
    covered, remaining = bool(j.covered.strip()), bool(j.remaining.strip())
    if ((not covered and not remaining) or covered != bool(j.refs) or covered != (j.basis!='none')
            or (not remaining and j.needs_new_calculation is not False)):
        raise ValueError('inconsistent answer boundary')
    for ref in j.refs:
        if j.basis == 'report':
            ok = result and ref.startswith('result.json#/') and result['result'].get(ref.removeprefix('result.json#/')) is not None
        else:
            ok = result and ref == 'samples.parquet' and result['provenance']['artifacts'].get(ref)
        if not ok:
            raise ValueError('reference outside selected evidence')
    draft = dict(scope={'minimum_delivery':[dict(value=current['question'],origin='user_explicit')]},
                 clarification=None, entry_binding=j.binding, assessment=j.model_dump())
    branch = current['project']
    binding = scope_route.route_binding(branch,draft,result)
    decision = scope_route.preview(branch,draft,dict(binding=binding,coverage=dict(
        status='partial' if covered and remaining else 'full' if covered else 'none',
        covered=j.covered, remaining=j.remaining, refs=j.refs)),result=result)
    return dict(project=branch, question=current['question'], evidence_source=current['source_kind'],
                provenance=result['provenance'] if result else None, review=j.model_dump(), route=decision)


def round_branch(key, current, raw, record, evidence, worksheet):
    """Bind one entry judgment to an existing same-project evidence review, never create one."""
    checked = route(current, raw)
    j = checked['review']
    draft = worksheet['draft']
    result = current['result']
    if (not key or not result or current['project'] != record['project_id']
            or draft['original_text'] != current['question']
            or result['provenance'] != evidence['evidence_provenance']
            or result['result'] != evidence['existing_result']):
        raise ValueError('entry and reviewed round do not match')
    catalog = lead_evidence.sources(record, evidence)
    if any(ref not in catalog['refs'] for ref in j['refs']):
        raise ValueError('reference not supported by reviewed action')
    row = dict(finding=j['covered'], open_question=j['remaining'],
               citations={ref:catalog['refs'][ref]['binding'] for ref in j['refs']})
    version = catalog['version']
    lead_evidence.review(record, evidence, version=version, rows=[row])
    definitions = dict(draft['definitions'])
    for field in ('unit', 'needs_new_calculation'):
        definitions['entry_review.' + field] = dict(origin='lead_review', value=j[field])
    w = dict(worksheet, draft=dict(draft, definitions=definitions))
    return dict(worksheet=w, version=version, row=row,
                binding=lead_round.branch_binding(key,w,version,row))
