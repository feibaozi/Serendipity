"""Bounded confirmed context for newly issued work, separate from its old scope.

The dispatch prefix freezes which existing user decisions were available. No raw
role response, new material permission, or formal execution approval is carried.
"""
from copy import deepcopy
import json

from . import team_dispatch as dispatch, team_user_clarification as clarifications
from . import team_user_delivery_intent as deliveries

PROTOCOL = 'confirmed_research_context_v1'
INSTRUCTION = (
    '\nconfirmed_research_context是本题既有、已核来源的用户确认与整题交付意图；'
    '不是新的研究材料或计算许可。已确认事项不能再写成尚待用户确认。'
    'minimum_delivery与delivery_contract仍标明原负责人阶段合同，不能冒充用户最终交付目标；'
    'delivery_intents.minimum_delivery另列用户整题要求，阶段完成不等于整题完成。'
    '该上下文不扩充当前回件Schema或evidence_refs可选键；按原Schema修订，'
    '如现任务不能满足整题要求，说明差距并由负责人决定后续任务。'
)


def _build(db, project, version, dispatch_binding=None, *, root=None, current=False):
    rows = dispatch._history(db, version)
    if not rows or rows[0]['event'].get('project') != project:
        raise ValueError('research context requires its exact topic and review')
    if dispatch_binding is not None:
        positions = [i for i, row in enumerate(rows) if row['binding'] == dispatch_binding]
        if len(positions) != 1:
            raise ValueError('research context requires its exact frozen dispatch prefix')
        rows = rows[:positions[0] + 1]
    answers = []
    intents = []
    seen = set()
    for row in rows:
        event = row['event']
        if event.get('op') == 'user_clarification':
            binding = event['clarification_binding']
            if binding not in seen:
                answers.append(clarifications.require_projection(db, project, version, binding))
                seen.add(binding)
        elif event.get('op') == 'user_delivery_intent':
            item = (deliveries.require_authority(db, root, version, row, current=current)
                    if root is not None else deliveries.require_record(db, version, row))
            intents.append(item)
    if not answers and not intents:
        return None
    return dict(protocol=PROTOCOL, project=project, version=version,
                dispatch_binding=rows[-1]['binding'], clarifications=answers,
                delivery_intents=intents, authorized_to_execute=False)


def capture(db, project, version):
    """Only new work issuance selects the current, already attached decisions."""
    return deepcopy(_build(db, project, version))


def require_context(db, project, version, context, *, root=None, current=False):
    """Historical work proves its frozen prefix; current sends also prove authority."""
    if (not isinstance(context, dict) or context.get('protocol') != PROTOCOL
            or context.get('project') != project or context.get('version') != version):
        raise ValueError('confirmed research context belongs to another protocol or topic')
    expected = _build(db, project, version, context['dispatch_binding'], root=root, current=current)
    if context != expected:
        raise ValueError('confirmed research context differs from its original sources')
    return deepcopy(expected)


def require_task_context(db, root, project, version, sent, *, current):
    """A role can carry only the context frozen by its actual assigning owner."""
    from . import team_owner_work as owner, team_work_assignment as assignment

    frozen = json.loads(sent['task']['assignment'])
    context = frozen.get('confirmed_research_context')
    if context is None:
        return
    if frozen.get('assignment_scope_protocol') != assignment.SCOPE_PROTOCOL:
        raise ValueError('role research context has no actual owner assignment')
    source = dispatch.require_input_scope(db, version, sent['task_id'], request_binding=sent['request']['binding'])
    if source is None:
        raise ValueError('role research context has no frozen assigning source')
    event = source['row']['event']
    packet = owner.require_known_result(db, version, event['owner_work_id'], event['owner_step_binding'])['packet']
    if (assignment.scope_protocol(packet) != assignment.SCOPE_PROTOCOL
            and packet.get('task_material_protocol') != assignment.TASK_MATERIAL_PROTOCOL) or context != packet.get('confirmed_research_context'):
        raise ValueError('role research context differs from its assigning owner')
    require_context(db, project, version, context, root=root, current=current)
