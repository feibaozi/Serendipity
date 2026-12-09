"""The exact tested design visible to one rejected method final."""
from copy import deepcopy

from .planning import seal


PROTOCOL = 'method_repair_tested_trials_v1'
INSTRUCTION = (
    '\n本次 tested_trials 列出本任务实际试跑采用的设计、版本和产物。'
    '引用其中某项作为 validation 时，将该项 method_version 和 trial_ref 原样填写，'
    'research_design 保持该项 method_design，结果解释与局限写入 validation.finding、reason 或 refs。'
    '若你决定改变受试设计，输出 task_progress 继续同一任务，以新设计补做试跑，'
    '再基于新产物提交。自行选择保留原设计、继续试验或据实上报受阻。'
)


def build(db, version, origin):
    """Read only the tool turn that actually produced this rejected final."""
    from app.api import research_team_tools as tools
    from .specialist_pilot import ResearchDesign
    from .team_rejection import allows_task_continuation

    producer = origin.get('origin_producer', {})
    if (origin.get('role') != 'method' or origin.get('kind') != 'primary'
            or not allows_task_continuation(origin) or producer.get('slot') != 'tool_method'):
        return None
    history = tools.consumed_history(
        db, version, origin['task_id'], origin['request_binding'], producer['tool_turn'])
    trials = []
    for item in history:
        intent, result = item['request']['intent'], item['result']
        if (result.get('operation') != 'prototype_run' or result.get('status') != 'matched'
                or result.get('actual_output') is None or not result.get('execution')
                or intent.get('method_design') is None):
            continue
        design = ResearchDesign.model_validate(intent['method_design']).model_dump()
        if (design != intent['method_design'] or item['ref'] not in origin['source_scope']
                or set(design['evidence_refs']) - set(origin['materials'])):
            raise ValueError('method repair trial differs from its frozen source scope')
        trials.append(dict(trial_ref=item['ref'], method_version=seal(design), method_design=design))
    if not trials:
        return None
    return dict(protocol=PROTOCOL, task_id=origin['task_id'], request_binding=origin['request_binding'],
                source_tool_turn=producer['tool_turn'], tested_trials=trials)


def apply(body, context):
    """Add an explicitly frozen claim projection while preserving the origin."""
    if context is None:
        return body
    if (context.get('protocol') != PROTOCOL or not context.get('tested_trials')
            or 'method_trial_context' in body):
        raise ValueError('invalid method repair trial context')
    result = deepcopy(body)
    result['method_trial_context'] = deepcopy(context)
    result['instruction'] += INSTRUCTION
    return result
