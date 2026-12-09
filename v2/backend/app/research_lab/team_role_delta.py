"""Project one verified specialist reply into a proposed work-record change."""
from copy import deepcopy

from .specialist_skills import read_skill_reply


TARGET = {
    'data': 'data_evidence',
    'method': 'method_design',
    'clarification': 'question_interpretation',
    'challenge': 'claim_review',
    'display': 'evidence_display',
    'observer': 'process_observation',
    'custodian': 'asset_review',
}


def adoption(delta, *, scope_refs=()):
    """Render a validated role reply for review. Only an observation can be a finding."""
    role, p = delta['role'], delta['proposal']
    category = 'advice'
    if role == 'data':
        lines = []
        if p['observed'] is not None:
            if not p['refs']:
                raise ValueError('observation requires cited evidence')
            category = 'observation'
            lines.append(p['observed'])
        for limit in p['limits']:
            line = '资料局限：' + limit['text'] + '（依据：' + '、'.join(limit['refs']) + '）'
            if limit['recheck']:
                line += '；再审条件：' + limit['recheck']
            lines.append(line)
        text = '\n'.join(lines)
    elif role == 'method':
        step = dict(partial='部分回答', clarify='澄清', wait='等待材料', unsupported='方法不适用',
                    stop='停止本轮', design='准备设计')[p['disposition']]
        text = f"方法建议：{step}。理由：{p['reason']}；决策用途：{p['decision_use']}"
        if p['pilot']:
            trial = p['pilot']
            text += f"；候选方法：{p['method_id']}；待核：{trial['uncertainty']}；单位：{trial['unit']}；停止条件：{trial['stop']}"
        if p.get('method_blocked'):
            blocked = p['method_blocked']
            text += f"；方法受阻：{blocked['unresolved']}；请求负责人决定：{blocked['decision_needed']}"
        if p.get('validation'):
            text += f"；样例验证说明：{p['validation']['finding']}"
    elif role == 'clarification':
        text = '澄清建议：' + p['reason']
        if p['ambiguity']:
            a = p['ambiguity']
            text += '；读法：' + ' / '.join(a['readings']) + '；边界例：' + a['boundary_example'] + '；待问：' + a['question']
    elif role == 'display':
        text = f"展示建议：{p['form']}；限制：{p['caveat']}"
        if p['unit']:
            text += '；观察单位：' + p['unit']
        if p['denominator']:
            text += '；分母：' + p['denominator']
    elif role == 'challenge':
        text = f"复核意见（{p['verdict']}）：针对「{p['quote']}」，{p['reason']}"
        if p['basis']:
            text += f"；依据（{p['basis']['ref']}）：「{p['basis']['quote']}」"
    elif role == 'observer':
        text = f"过程观察草案：预期「{p['expected']}」，实际「{p['observed']}」；影响：{p['impact']}；处置：{p['disposition']}；识别：{p['recognition']}"
    elif role == 'custodian':
        text = f"资产建议（{p['asset_ref']}）：{p['disposition']}；理由：{p['reason']}"
        if p['unresolved_checks']:
            text += '；待核：' + '；'.join(p['unresolved_checks'])
    else:
        raise ValueError('specialist reply required')
    return dict(category=category, evidence_refs=sorted(set(delta['basis'])),
                scope_refs=sorted(set(scope_refs)), independent_text=text)


def role_delta(packet, selected, *, receipt, sent_messages):
    """Use the captured binding/raw/hash receipt and wire, never a model-selected target."""
    role = packet['role']
    if role not in TARGET:
        raise ValueError('specialist reply required')
    checked = read_skill_reply(packet, selected, reserved_binding=receipt['binding'],
                               sent_messages=sent_messages, raw=receipt['raw'])
    if checked['reply_hash'] != receipt['hash']:
        raise ValueError('reply hash mismatch')
    return project_result(packet, checked['result'], request_binding=checked['request_binding'],
                          reply_hash=checked['reply_hash'])


def project_result(packet, result, *, request_binding, reply_hash):
    """Project a parsed role result without inventing a manifest for another wire."""
    role = packet['role']
    if role not in TARGET:
        raise ValueError('specialist reply required')
    task = packet['inputs']['task'] if role == 'method' else packet['inputs']
    if role in ('data', 'method'):
        data = result['inputs']['data'] if role == 'data' else result['data']
        proposal = data if role == 'data' else result['method']
        refs = [*data['refs'], *(ref for limit in data['limits'] for ref in limit['refs'])]
        if role == 'method' and proposal.get('validation'):
            refs.append(proposal['validation']['trial_ref'])
        if role == 'method' and proposal.get('method_blocked'):
            refs.extend(proposal['method_blocked']['evidence_refs'])
        if role == 'method' and packet['inputs'].get('method_task_contract') is not None:
            from .method_validation import require_contract
            require_contract(packet['inputs']['method_task_contract'])
            if proposal.get('research_design') is not None:
                refs.extend(proposal['research_design']['evidence_refs'])
    else:
        proposal = result['suggestion']
        refs = proposal['refs']
    if not set(refs) <= task['materials'].keys():
        raise ValueError('basis outside task materials')
    delivery = {}
    if role == 'method' and 'delivery_contract' in packet['inputs']:
        delivery = dict(delivery_contract=deepcopy(packet['inputs']['delivery_contract']),
                        delivery_change=deepcopy(proposal['delivery_change']))
    return dict(**delivery, role=role, target=TARGET[role], question_version=task['question_version'],
                basis=list(dict.fromkeys(refs)), proposal=deepcopy(proposal),
                source_binding=packet['binding'], request_binding=request_binding,
                reply_hash=reply_hash, authorized_to_execute=False)
