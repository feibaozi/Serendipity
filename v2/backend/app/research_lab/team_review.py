"""Explicit one-round review. No default transport, retries, writes or execution."""
from concurrent.futures import ThreadPoolExecutor
import json
from time import monotonic
from typing import Literal

from pydantic import Field

from . import specialist_advice as advice, specialist_pilot as pilot
from .planning import Contract, seal
from .specialist_skills import prepare_skill_messages, read_skill_reply


class Usage(Contract):
    # Null means unavailable, never zero by inference.
    tokens: int | None = Field(ge=0)
    cost_cny: float | None = Field(ge=0, allow_inf_nan=False)


class Disposition(Contract):
    outcome: Literal['adopt','maintain','unresolved']
    reason: advice.Note
    refs: list[str] = Field(min_length=1)
    contribution: advice.Note


class Interpretation(Contract):
    aspect: Literal['outcome','reference','intent']
    quote: advice.Note
    readings: list[advice.Note] = Field(min_length=2)
    treatment: Literal['report_separately','defer','ask_user']
    reason: advice.Note
    question: advice.Note | None = None


class TeamDispositions(Contract):
    data: Disposition
    method: Disposition


class SourceSpan(Contract):
    ref: advice.Note
    quote: advice.Note


class Reading(Contract):
    label: advice.Note
    basis: SourceSpan
    measure: Literal['ratio','other']
    denominator: SourceSpan | None
    delivery: advice.Note


class SummaryInterpretation(Interpretation):
    readings: list[Reading] = Field(min_length=2)


class SummaryLead(advice.Lead):
    open_question: advice.Note | None = Field(description='研究未决陈述，不是要发送给用户的话。仍有内部核实则必填。')


class Summary(Contract):
    dispositions: TeamDispositions
    lead: SummaryLead
    verify_roles: list[Literal['data','method']]
    interpretations: list[SummaryInterpretation]


def summary_messages(context):
    payload = dict(task=context['task'], initial_step=context['initial_step'],
                   opinions={k:v['raw'] for k,v in context['replies'].items()})
    prompt = ('你是研究负责人，只汇总，不执行。对照初判写有出处的贡献、处置和未决，refs 只用 materials 键。'
              '用户点名的条件优先回答，团队新增的视角作为补充；若调换主次，说明理由。'
              'verify_roles 只列仍须核实的内部角色，在相应 disposition 说明具体核实事项：来源、时间、覆盖归数据，'
              '比较、分母、方法能力归方法，不让用户证明内部事实。interpretations 逐项保留会影响交付的原话歧义，'
              'quote 须逐字来自用户问题，readings 列不同解释。能并列就分别命名；暂不影响决定则暂留；'
              '只有确须用户选择才问一句具体问题。非 ask_user 的 question 为 null。lead.next_step=ask 只表示确有用户问题，'
              '不能把内部核实混在给用户的问题里。区分已观察事实、尚缺的对应关系和已证实的冲突；'
              '缺证明时可暂停使用，但不能据此断言两者相同或不相容。总判断不得比引用证据或逐项处置更强。'
              '备选读法须回答同一用户目标；可换统计表达，不得偷换被观测的量或把伴随变量当作结果。'
              'lead.open_question 保留研究未决陈述；即使无需问用户，有内部核实或 unresolved 也不得填 null。'
              '真正发给用户的问题只取 ask_user 行的 question。每个 reading 以材料键和原文短引绑定依据，'
              '比例的 denominator 逐字引用实际分母，不适用填 null；没出处就不提为备选。delivery 写该读法具体交付什么。'
              '用户已明确要的不同结果并列写入处置或总判断，不当作意图歧义；同一结果的等价写法只在相应说明中解释一次。'
              '仅在定义与适用条件相同仍给出同一结果时认定等价，不因样本碰巧相等而合并。'
              '资料版本映射待核归内部角色，不作用户读法。open_question 仅留新增证据可能改变的判断；'
              '已从定义或已有材料确定的能力与限制写 reason，不再反问。没有实质备选则 interpretations 为空。'
              '用户明确排除的事项不列，不为填表扩指标或设阈值。仅返回符合此 Schema 的 JSON：')
    return [dict(role='system',content=prompt+json.dumps(Summary.model_json_schema(),ensure_ascii=False)),
            dict(role='user',content=json.dumps(payload,ensure_ascii=False))]


def summary_binding(receipt):
    return seal([receipt[k] for k in ('project','question_version','binding','lead','dispositions')])


def review_actions(receipt, original_question, *, binding, verify_roles, interpretations):
    """Read-only operator review; a model's coarse 'ask' is not a dispatch instruction."""
    if (receipt['state'] != 'reviewed' or summary_binding(receipt) != binding
            or receipt['question_version'] != seal(original_question)):
        raise ValueError('summary or question changed')
    internal = []
    if len(set(verify_roles)) != len(verify_roles) or set(verify_roles)-{'data','method'}:
        raise ValueError('invalid verification owners')
    for role in verify_roles:
        item = Disposition.model_validate(receipt['dispositions'][role])
        internal.append(dict(owner=role, basis=item.reason, review=item.contribution, refs=item.refs))
    ambiguities, questions = _interpretations(original_question, interpretations)
    return dict(summary_binding=binding,internal_checks=internal,user_questions=questions,
                interpretations=ambiguities,original_open_question=receipt['lead']['open_question'],
                unattributed_ask=receipt['lead']['next_step']=='ask' and not (internal or ambiguities),
                authorized_to_execute=False)


def _interpretations(original_question, interpretations):
    ambiguities, questions = [], []
    for row in interpretations:
        i = Interpretation.model_validate(row)
        if (i.quote not in original_question or len({s.strip() for s in i.readings}) != len(i.readings)
                or (i.treatment == 'ask_user') != bool(i.question)):
            raise ValueError('unbound or incomplete interpretation')
        ambiguities.append(i.model_dump())
        if i.question:
            questions.append(i.question)
    return ambiguities, questions


def review(task, *, project, data_question, method_question, initial_step,
           depends_on_data, methods, invoke, check_data, summarize):
    """Lead owns the split and summary. invoke returns a bound advisory reply only."""
    task = pilot.DataTask.model_validate(task).model_dump()
    if not all(s.strip() for s in (project,data_question,method_question,initial_step)):
        raise ValueError('explicit owner, assignments and initial decision required')
    identity = seal([project,task,data_question,method_question,initial_step,depends_on_data,methods])
    def subtask(question):
        return dict(task,question=task['question']+'\n本轮分工：'+question,question_version=seal([identity,question]))

    data = pilot.packet('data',subtask(data_question))
    def perform(p,skill):
        req = prepare_skill_messages(p,[skill])
        start = monotonic()
        reply = invoke(p['role'],req)
        receipt = read_skill_reply(p,[skill],reserved_binding=reply['binding'],
                                   sent_messages=req['messages'],raw=reply['raw'],methods=methods)
        usage = Usage.model_validate(reply['usage'])
        return dict(binding=receipt['request_binding'],raw=reply['raw'],hash=receipt['reply_hash'],
                    seconds=monotonic()-start,usage=usage.model_dump())

    def method_packet(facts, binding):
        return pilot.packet('method',dict(task=subtask(method_question),data=facts,data_binding=binding,
                            methods=methods,method_scope=pilot.method_scope(methods)))

    start = monotonic()
    if depends_on_data:
        d = perform(data,'K2')
        if check_data(d) is not True:
            return dict(state='await_data_review',binding=identity,replies={'data':d},
                        authorized_to_execute=False)
        m = perform(method_packet(d['raw'],d['hash']),'K3')
    else:
        # Method sees the original sources, not an invented upstream finding.
        independent = method_packet(dict(observed=None,refs=[],limits=[]),None)
        with ThreadPoolExecutor(max_workers=2) as pool:
            df = pool.submit(perform,data,'K2')
            mf = pool.submit(perform,independent,'K3')
            d,m = df.result(),mf.result()
    replies = dict(data=d,method=m)
    binding = seal([identity,d['binding'],d['hash'],m['binding'],m['hash']])
    raw = summarize(dict(binding=binding,task=task,initial_step=initial_step,replies=replies))
    if raw['binding'] != binding:
        raise ValueError('summary must cover this round and both replies')
    return dict(validate_summary(task,{k:v for k,v in raw.items() if k!='binding'}),
                state='reviewed',binding=binding,project=project,question_version=task['question_version'],
                initial_step=initial_step,replies=replies,seconds=monotonic()-start,authorized_to_execute=False)


def validate_summary(task, raw):
    raw = Summary.model_validate(raw).model_dump()
    roles = raw['verify_roles']
    ambiguities = raw['interpretations']
    for row in ambiguities:
        options = row['readings']
        for option in options:
            if (option['measure']=='ratio') != (option['denominator'] is not None):
                raise ValueError('ratio requires a sourced denominator')
            for span in (option['basis'],option['denominator']):
                if span is not None and span['quote'] not in task['materials'].get(span['ref'],''):
                    raise ValueError('unsupported reading or denominator')
        if len({o['delivery'].strip() for o in options}) != len(options):
            raise ValueError('no distinct delivery')
    _, questions = _interpretations(task['question'],[
        dict(row,readings=[o['label'] for o in row['readings']]) for row in ambiguities])
    if len(roles)!=len(set(roles)) or (raw['lead']['next_step']=='ask') != bool(questions):
        raise ValueError('duplicate owner or user request without user choice')
    decisions = {k:Disposition.model_validate(v).model_dump() for k,v in raw['dispositions'].items()}
    if any(set(v['refs'])-task['materials'].keys() for v in decisions.values()):
        raise ValueError('disposition cites unknown source')
    lead = advice.prepare('lead',task)
    final = advice.assess(lead,lead['binding'],raw['lead'])
    if roles or any(v['outcome']=='unresolved' for v in decisions.values()):
        pending = final['suggestion']['open_question']
        if not pending or pending.strip() in {q.strip() for q in questions}:
            raise ValueError('internal review requires its own unresolved statement')
    return dict(dispositions=decisions,lead=final['suggestion'],verify_roles=roles,
                interpretations=ambiguities,user_questions=questions)
