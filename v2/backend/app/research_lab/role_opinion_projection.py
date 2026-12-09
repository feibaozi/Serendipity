"""New method wires carry source-bound dependency opinions, never archived replies.

The local packet retains complete role replies for parser and lineage checks.
The transport independently proves the frozen task/work identities and materials.
"""
from copy import deepcopy
import json

from .planning import canonical, seal

VERSION = 'method_dependency_opinions_v1'

SYNTHETIC_AUTHORITY = (
    '\n本任务中的“禁止执行”约束正式研究计算。职责内、既有权限范围中的受控合成样例试跑、'
    '修订及同事协助可由方法专员自行推进，无需负责人逐次批准。'
    '正式方法注册目录与受控合成工具能力目录分别核对，正式目录无匹配项不能单独证明合成试跑不可行。'
    '由你选择验证办法和工具；实际受阻时据实报告尝试、具体能力缺项及接回条件。'
    '正式研究计算仍须真实用户批准具体计划并明确授权启动。'
)

# These are operational opinions needed by a method recipient. The selected
# values are copied verbatim, not rewritten into new research conclusions.
OPINION_FIELDS = {
    'custodian': ('disposition', 'unresolved_checks'),
    'observer': ('category', 'impact', 'disposition', 'recognition'),
    'clarification': ('reason', 'ambiguity'),
    'challenge': ('verdict', 'basis', 'reason'),
    'display': ('unit', 'denominator', 'caveat'),
    'method': ('disposition', 'reason', 'decision_use', 'method_blocked'),
}


def _opinion(task_id, parent, materials):
    if parent.get('opinion_scope') == 'published_submission_summary':
        refs = parent['evidence_refs']
        if (parent.get('source_task_id') != task_id or len(refs) != 1 or not refs[0].startswith('submission:')
                or refs[0] not in materials or parent['material_content_hashes'] != {refs[0]: seal(materials[refs[0]])}
                or parent.get('full_submission_included') is not False):
            raise ValueError('public method dependency differs from its exact submitted source')
        return deepcopy(parent)
    reply = parent['reply']
    if reply is None:
        return dict(role=parent['role'], kind=parent['kind'], source_task_id=task_id,
                    source_work_id=parent['work_id'], status='pending', opinion_scope='limitations_and_advice_excerpt', full_submission_included=False, evidence_refs=[],
                    material_content_hashes={}, opinion=None)
    refs = set(reply.get('refs', []))
    if parent['kind'] == 'assistance':
        opinion = dict(status=reply['status'], finding=reply['finding'])
    elif parent['role'] == 'data':
        from .specialist_pilot import DataReply
        parsed = DataReply.model_validate(reply).model_dump()
        refs.update(ref for limit in parsed['limits'] for ref in limit['refs'])
        opinion = dict(limitations=deepcopy(parsed['limits']))
        if 'data_tool_counts' in parent:
            from .team_task_data_facts import review_counts
            opinion['data_tool_counts'] = review_counts(parent['data_tool_counts'])
        if 'data_batch_facts' in parent:
            from .team_task_data_facts import review_batches
            opinion['data_batch_facts'] = review_batches(parent['data_batch_facts'])
            from .team_task_data_facts import FACT_BASIS
            opinion['data_fact_basis'] = FACT_BASIS
            if any(item['task_id'] != task_id for item in opinion['data_batch_facts']):
                raise ValueError('batch facts belong to another task')
    else:
        fields = OPINION_FIELDS[parent['role']]
        opinion = {field: deepcopy(reply[field]) for field in fields if field in reply}
        basis = reply.get('basis')
        if isinstance(basis, dict) and 'ref' in basis:
            refs.add(basis['ref'])
    if not refs <= set(materials):
        raise ValueError('dependency opinion cites outside the visible method materials')
    if not parent['work_id']:
        raise ValueError('returned dependency opinion has no work identity')
    return dict(role=parent['role'], kind=parent['kind'], source_task_id=task_id,
                source_work_id=parent['work_id'], status='returned', opinion_scope='limitations_and_advice_excerpt', full_submission_included=False, evidence_refs=sorted(refs),
                material_content_hashes={ref: seal(materials[ref]) for ref in sorted(refs)}, opinion=opinion)


def method_inputs(inputs):
    """Project the known method wire locations without changing its local packet."""
    projected = deepcopy(inputs)
    pending = inputs['pending_data']
    task = inputs['task']
    envelope = json.loads(task['minimum_delivery'])
    assignment = json.loads(envelope['assignment'])
    parents = assignment['pending_team_replies']
    expected_data = {key: value for key, value in parents.items()
                     if value['role'] == 'data' and value['kind'] == 'primary'}
    if pending != expected_data:
        raise ValueError('method data dependencies differ between the two frozen input locations')
    opinions = {key: _opinion(key, parent, task['materials']) for key, parent in parents.items()}
    projected.pop('pending_data')
    projected['dependency_opinions'] = {key: deepcopy(opinions[key]) for key in pending}
    projected['projection_version'] = VERSION
    assignment['pending_team_replies'] = opinions
    envelope['assignment'] = canonical(assignment)
    projected['task']['minimum_delivery'] = canonical(envelope)
    return projected


def repair_messages(packet):
    """Render a repair whose frozen origin explicitly names this wire protocol."""
    evidence = packet['evidence']
    if (evidence.get('outbound_protocol') != VERSION or evidence.get('role') != 'method'
            or evidence.get('kind') != 'primary' or packet.get('stage') not in ('primary', 'task_action')):
        raise ValueError('method repair wire requires its explicit dependency-opinion protocol')
    body = deepcopy({key: value for key, value in packet.items()
                     if key not in ('instruction', 'schema', 'wire_action_schema_only')})
    projected = body['evidence']
    reply_packet = projected['reply_packet']
    reply_packet['inputs'] = method_inputs(reply_packet['inputs'])
    reply_packet['instruction'] += SYNTHETIC_AUTHORITY
    projected['instruction'] += SYNTHETIC_AUTHORITY
    context_instruction = ''
    if 'confirmed_research_context' in projected:
        from .team_research_context import INSTRUCTION
        context_instruction = INSTRUCTION
        projected['instruction'] += INSTRUCTION
    body['projection_version'] = VERSION
    return [dict(role='system', content=packet['instruction'] + SYNTHETIC_AUTHORITY + context_instruction
                 + '\nJSON Schema: ' + canonical(packet['schema'])),
            dict(role='user', content=canonical(body))]
