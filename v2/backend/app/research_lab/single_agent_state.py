"""Current execution and delivery facts shared by the model and local UI."""
import json
from .single_agent_execution import current_review, plan_current


def current_state(directory):
    state = dict(phase='research', reviewed=False, delivered=False, closed=False)
    plan_path = directory / 'plan.json'
    if not plan_path.exists():
        return state
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    identity = plan['plan_id']
    if not plan_current(directory, plan):
        state.update(phase='plan_outdated', plan_id=identity)
        return state
    state.update(plan_id=identity, phase='awaiting_approval')
    execution_path = directory / ('execution-' + identity + '.json')
    if not execution_path.exists():
        return state
    execution = json.loads(execution_path.read_text(encoding='utf-8'))
    state.update(phase=execution['state'], approved=execution.get('approved', execution['state'] == 'succeeded'))
    if execution['state'] != 'succeeded':
        return state
    proof = current_review(directory)
    state['phase'] = 'awaiting_review'
    if proof is None:
        return state
    state.update(phase='awaiting_delivery', reviewed=True,
                 review={key: proof[key] for key in ('checks', 'passed', 'calendar_verified')})
    answer_path = directory / 'current.json'
    if answer_path.exists():
        answer = json.loads(answer_path.read_text(encoding='utf-8'))
        if answer.get('delivered_execution') == proof['binding']:
            state.update(phase='delivered', delivered=True)
    return state
