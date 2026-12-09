"""Non-terminal owner review of exact visible submissions, without a final decision."""
from copy import deepcopy
from types import SimpleNamespace

from pydantic import Field

from . import specialist_rounds, team_dispatch as dispatch, team_dispatch_summary as summary
from .planning import Contract, seal


class ReviewWork(Contract):
    items: list[summary.Item] = Field(min_length=1)
    reason: summary.Text


def parse(packet, raw):
    business = packet['current_business_request']
    if business['stage'] not in ('summary', 'task_review') or business['stage'] == 'summary' and packet.get('assignment_context') is None:
        raise ValueError('work review requires a current authorized summary owner')
    evidence = business['evidence']
    bound = summary.bind_summary(evidence, raw, summary.SUMMARY_BINDING_PROTOCOL
                                 if business['stage'] == 'task_review' else packet.get('summary_binding_protocol'))
    value = ReviewWork.model_validate(bound)
    ids = [item.task_id for item in value.items]
    if len(ids) != len(set(ids)):
        raise ValueError('work review requires unique task submissions')
    visible = {item['task_id']: item for item in evidence['items']}
    for choice in value.items:
        item = visible.get(choice.task_id)
        if item is None or choice.role != item['role'] or choice.work_id != item['work_id']:
            raise ValueError('work review needs its exact visible task submission')
        if item['state'] != 'returned' and choice.outcome != 'unresolved':
            raise ValueError('failed or blocked work requires unresolved review')
    summary._checked_delivery(evidence, SimpleNamespace(exit_request=None), {item.task_id: item for item in value.items})
    return value.model_dump()


def _subject(version):
    return ['team-work-review', version]


def _event(packet, receipt):
    return dict(op='work_review_applied', owner_work_id=receipt['owner_work_id'],
        owner_step_binding=receipt['step_binding'], owner_result_binding=receipt['result_binding'],
        business_request_binding=packet['business_request_binding'], producer=receipt['producer'],
        review=parse(packet, receipt['value']))


def _actual(db, version, receipt):
    from . import team_owner_work as owner
    actual = owner.require_result(db, version, receipt['owner_work_id'], receipt['step_binding'])
    if actual != receipt or actual['output_kind'] != 'review_work':
        raise ValueError('work review requires its actual accepted owner result')
    known = owner.require_known_result(db, version, receipt['owner_work_id'], receipt['step_binding'])
    packet = known['packet']
    owner.require_step(db, version, packet, current=False)
    return packet



def _scheduling_effect(receipt, binding):
    return dict(op='work_reviewed', review_binding=binding, owner_work_id=receipt['owner_work_id'],
        owner_step_binding=receipt['step_binding'], owner_result_binding=receipt['result_binding'],
        producer=receipt['producer'], items=[{key: item[key] for key in ('task_id','work_id','role','outcome')}
                                           for item in receipt['value']['items']])


def _require_effect(db, version, receipt, binding):
    rows = [row for row in dispatch._history(db, version) if row['event']['op'] == 'work_reviewed'
            and row['event']['review_binding'] == binding]
    if len(rows) != 1 or rows[0]['event'] != _scheduling_effect(receipt, binding):
        raise ValueError('work review has no exact scheduling effect')
    return rows[0]

def apply(db, version, receipt):
    from . import team_disposition, team_owner_work as owner
    with dispatch._write(db):
        packet = _actual(db, version, receipt)
        owner.require_step(db, version, packet, current=True)
        rows = specialist_rounds.history(db, _subject(version))
        event = _event(packet, receipt)
        found = [row for row in rows if row['event']['owner_result_binding'] == receipt['result_binding']]
        if found:
            if len(found) != 1 or found[0]['event'] != event:
                raise ValueError('conflicting review application')
            _require_effect(db, version, receipt, found[0]['binding'])
            return found[0]['binding']
        binding = team_disposition._append(db, _subject(version), rows, event)
        dispatch._append(db, version, dispatch._history(db, version), _scheduling_effect(receipt, binding))
        return binding


def require_application(db, version, receipt, binding):
    packet = _actual(db, version, receipt)
    rows = [row for row in specialist_rounds.history(db, _subject(version)) if row['binding'] == binding]
    if len(rows) != 1 or rows[0]['event'] != _event(packet, receipt):
        raise ValueError('work review has no exact applied result')
    _require_effect(db, version, receipt, binding)
    return deepcopy(rows[0])


def require_dependency_review(db, version, task_id, work_id, binding):
    """Prove a scheduling marker through the exact applied paid owner review."""
    from . import team_owner_work as owner
    rows = [row for row in dispatch._history(db, version) if row['binding'] == binding
            and row['event']['op'] == 'work_reviewed']
    if len(rows) != 1:
        raise ValueError('dependency review has no unique scheduling effect')
    event = rows[0]['event']
    receipt = owner.require_result(db, version, event['owner_work_id'], event['owner_step_binding'])
    if receipt['application'] != dict(kind='review_work', binding=event['review_binding']):
        raise ValueError('dependency review has no applied owner receipt')
    require_application(db, version, receipt, event['review_binding'])
    if not any(item['task_id'] == task_id and item['work_id'] == work_id and item['outcome'] == 'adopt'
               for item in event['items']):
        raise ValueError('dependency review does not adopt the exact submission')
    return deepcopy(rows[0])
