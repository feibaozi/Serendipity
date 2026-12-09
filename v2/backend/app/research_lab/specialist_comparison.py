"""Offline paired-lead experiment. No scorer labels, dispatch or file access."""
from . import specialist_advice as advice
from . import specialist_pilot as pilot
from .planning import seal


class ComparedLead(advice.Lead):
    decision_use: advice.Note
    pilot: pilot.Pilot | None


def review_key(p, raw):
    return seal([p['binding'],raw])


def reviewed_method(base, expected, data_reply, methods, *, verdict, reviewed_key):
    """Experiment operator records a semantic check before constructing the next send."""
    if verdict != 'pass' or reviewed_key != review_key(base,data_reply):
        raise ValueError('current independent semantic pass required')
    return pilot.handoff(base,expected,data_reply,methods)


def lead_packet(task, methods, *, reviewed=None):
    """For the team arm only, revalidate both raw replies against this exact task."""
    base = pilot.packet('data', task)
    annotations = None
    if reviewed is not None:
        data_binding, data_raw, data_pass, method_binding, method_raw, method_pass = reviewed
        method = reviewed_method(base,data_binding,data_raw,methods,**data_pass)
        checked = pilot.finish(method, method_binding, method_raw)
        if method_pass != dict(verdict='pass',reviewed_key=review_key(method,method_raw)):
            raise ValueError('method advice lacks independent semantic pass')
        annotations = dict(data=checked['data'], method=checked['method'])
    p = advice.prepare('lead', task)
    body = dict(role='lead', instruction=p['instruction']+'\n两种结果如何改变你的决定？仅在建议设计时填写小批单位、不确定性和停止条件。', schema=ComparedLead.model_json_schema(),
                inputs=dict(task=p['inputs'], methods=methods, method_scope=pilot.method_scope(methods),
                            specialist_advice=annotations))
    return dict(body,binding=seal(body))


def read_lead(p, expected, raw):
    if p['binding'] != expected or seal({k:v for k,v in p.items() if k!='binding'}) != expected:
        raise ValueError('lead comparison packet changed')
    base = advice.prepare('lead',p['inputs']['task'])
    reply = ComparedLead.model_validate(raw)
    if (reply.pilot is not None) != (reply.next_step == 'request_design'):
        raise ValueError('pilot does not match lead decision')
    out = advice.assess(base,base['binding'],reply.model_dump(exclude={'decision_use','pilot'}))
    return dict(out,binding=expected,suggestion=reply.model_dump())


def messages(p):
    """Wire projections exclude reviewer files and local binding fingerprints."""
    import json
    def dump(x):
        return json.dumps(x,ensure_ascii=False,separators=(',',':'))
    inputs = dict(p['inputs'])
    inputs.pop('data_binding',None)
    return [dict(role='system', content=p['instruction']+'\n严格按 JSON Schema 只返回一个 JSON 对象：'+dump(p['schema'])),
            dict(role='user',content=dump(inputs))]


def lead_probe_messages(p):
    """Separate diagnostic wire contract; do not change the closed S4 batch."""
    import copy
    if p['role'] != 'lead':
        raise ValueError('lead probe only')
    q = copy.deepcopy(p)
    keys = list(q['inputs']['task']['materials'])
    if not keys:
        raise ValueError('no citable materials')
    q['schema']['properties']['refs']['items']['enum'] = keys
    q['instruction'] += ('\nrefs 使用 materials 的原始键名，不添加字段路径，不引用方法名。'
                         '区分没有计算结果与没有计算所需材料：前者本身不是用户意图歧义。'
                         '根据可用方法和输入判断是否值得准备设计；不把待计算输出作为要求用户补交的输入。')
    return messages(q)
