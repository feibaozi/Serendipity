"""Prepare a version-bound prompt for an offline advisory task; never dispatch it."""
from .planning import seal
from . import specialist_advice as advice
from . import specialist_pilot as pilot
from .specialist_comparison import lead_probe_messages, messages, read_lead


SKILLS = {
    'K1': '把主周期、背景窗、结果窗、观察单位和最低交付分开。区别用户明确、建议与未知。'
          '只有两种合理读法会改变研究方向、单位或最低交付时才提一个关键问题；用户回答后只重审受影响部分。',
    'K2': '以判断当时可见的资料核对身份、字段、粒度、单位、时点和覆盖。目录、到货、可用不是同一状态。'
          '区分未随本次消息发送与本地未登记或缺字段；没有缺失证据，不要求补交原始行。'
          '历史可得时点未知限制按当时可知的研究；对明确的事后描述或关联，先作为限制保留，不单独阻断计划。'
          '逐分支保留已核材料；给出缺口、出处及足以再审的到货事实。代理量不证明原机制。',
    'K3': '按有出处的结论逐项审阅旧结果。比对观察单位、入选池与可知时点、对照、窗口与权重。'
          '结果窗不等于收益起点；比较收益时明确起算价和终点价，无法从依据确定就保持未决。'
          '写清可直接交付什么、不能回答什么。即使缺另一分支，也不扣下可用证据。'
          '每项补充只绑定它能改变的研究决定，不替用户引入业务处置。'
          '分清能直接阅读的结果与能另算结果的原始输入；若两者是替代路径，不要求同时补齐。'
          '核实原来源不等于另做新比较，新材料不改旧设计。',
    'K4': '把原句与原件出处对齐，区分已支持、仅部分支持、未知。反例影响哪句话就只收窄哪句话；'
          '自述限制不是独立异议。没有足以改变结论的依据可不提出异议，保留不能回答的部分。',
    'K5': '先说明小批的两种结果各改变哪个决定，再看冻结的扩样和停止条件。未达条件只报告支持不足；'
          '不换对象、不降低门槛。本轮可停不等于问题已解决；只有新证据或范围变化才建议再审。',
}

# These are permissions to include instructions, not permissions to act.
ALLOWED = {
    'lead': tuple(SKILLS), 'method': ('K3', 'K5'), 'data': ('K2', 'K3', 'K5'),
    'clarification': ('K1',), 'challenge': ('K4',), 'display': ('K4',),
    'observer': (), 'custodian': (),
}


def prepare_skill_messages(packet, selected=()):
    """Keep the original reply contract; bind the exact wire messages separately."""
    binding = packet['binding']
    if seal({k: v for k, v in packet.items() if k != 'binding'}) != binding:
        raise ValueError('source packet changed')
    ids = tuple(selected)
    if len(set(ids)) != len(ids) or not set(ids) <= set(ALLOWED[packet['role']]):
        raise ValueError('invalid skill selection')
    comparative = packet['role'] == 'lead' and 'specialist_advice' in packet['inputs']
    if comparative:
        wire = lead_probe_messages(packet)
    else:
        wire = messages(packet)
    if packet.get('confirmed_research_context') is not None:
        import json
        from .planning import canonical
        body = json.loads(wire[1]['content'])
        body['confirmed_research_context'] = packet['confirmed_research_context']
        wire[1]['content'] = canonical(body)
    if packet['role'] == 'method' and 'pending_data' in packet['inputs']:
        import json
        from .role_opinion_projection import method_inputs, SYNTHETIC_AUTHORITY
        from .planning import canonical
        wire[1]['content'] = canonical(method_inputs(json.loads(wire[1]['content'])))
        wire[0]['content'] += SYNTHETIC_AUTHORITY
    for key in ids:
        wire[0]['content'] += '\n' + key + '：' + SKILLS[key]
    manifest = dict(source_binding=binding, skills=list(ids), wire_hash=seal(wire))
    if packet.get('trial_binding_protocol') is not None:
        if packet['trial_binding_protocol'] != pilot.TRIAL_BINDING_PROTOCOL:
            raise ValueError('unknown trial binding protocol')
        manifest['trial_binding_protocol'] = packet['trial_binding_protocol']
    if packet.get('peer_request_protocol') is not None:
        from .team_consultation import require_protocol
        manifest['peer_request_protocol'] = require_protocol(packet['peer_request_protocol'])
    return dict(messages=wire, manifest=manifest, binding=seal(manifest))


def require_skill_request(packet, selected, *, reserved_binding, sent_messages):
    """Validate the frozen wire and source contract without re-rendering either."""
    binding = packet['binding']
    if seal({key:value for key,value in packet.items() if key != 'binding'}) != binding:
        raise ValueError('source packet changed')
    ids = tuple(selected)
    if len(set(ids)) != len(ids) or not set(ids) <= set(ALLOWED[packet['role']]):
        raise ValueError('invalid skill selection')
    manifest = dict(source_binding=binding, skills=list(ids), wire_hash=seal(sent_messages))
    if packet.get('trial_binding_protocol') is not None:
        if packet['trial_binding_protocol'] != pilot.TRIAL_BINDING_PROTOCOL:
            raise ValueError('unknown trial binding protocol')
        manifest['trial_binding_protocol'] = packet['trial_binding_protocol']
    if packet.get('peer_request_protocol') is not None:
        from .team_consultation import require_protocol
        manifest['peer_request_protocol'] = require_protocol(packet['peer_request_protocol'])
    if seal(manifest) != reserved_binding:
        raise ValueError('reply does not match the reserved wire request')


def read_skill_reply(packet, selected, *, reserved_binding, sent_messages, raw, methods=()):
    """Caller supplies the pre-send reservation and locally captured transport inputs."""
    require_skill_request(packet, selected, reserved_binding=reserved_binding, sent_messages=sent_messages)
    result = read_role_result(packet, raw, methods=methods)
    return dict(request_binding=reserved_binding, reply_hash=seal(raw), result=result)


def read_role_result(packet, raw, *, methods=(), issued_packet=None):
    """Apply the role's existing parser after transport provenance has been verified."""
    role, original = packet['role'], packet['binding']
    if issued_packet is not None:
        pilot.require_issued_packet(packet, role, original, issued_packet)
    if role == 'data':
        result = pilot.handoff(packet, original, raw, list(methods), issued_packet=issued_packet)
    elif role == 'method':
        result = pilot.finish(packet, original, raw, issued_packet=issued_packet)
    elif role == 'lead' and 'specialist_advice' in packet['inputs']:
        result = read_lead(packet, original, raw)
    else:
        result = advice.assess(packet, original, raw, issued_packet=issued_packet)
    if issued_packet is not None:
        from .team_consultation import require_issued_reply
        require_issued_reply(issued_packet['schema'], raw)
    return result
